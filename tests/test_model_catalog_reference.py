"""Model-free contract for the advisory model catalogue."""
from pathlib import Path
import json
import runpy
import subprocess
import tempfile
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
RESOLVER = ROOT / "scripts/resolve-agents-mode.py"


class OfflineModelListResponse:
    """Synthetic SDK shape: a missing cursor defaults to None unless unset fields are omitted."""
    def __init__(self, payload):
        self.payload = payload

    def model_dump(self, *, mode, by_alias, exclude_unset=False):
        if mode != "json" or by_alias is not True:
            raise AssertionError("Use the SDK wire representation")
        return self.payload if exclude_unset else {"nextCursor": None, **self.payload}


class ModelCatalogueTests(unittest.TestCase):
    def describe(self, *extra, role="computational-scientist", task="critical-design"):
        result = subprocess.run([
            sys.executable, "-B", str(RESOLVER), "--provider", "codex", "--repo-root", str(ROOT),
            "--host-controls", "explicit", "--task-class", task, "--role", role,
            "--ordinary-native-action", "describe", "--json", *extra,
        ], capture_output=True, check=True, encoding="utf-8")
        return json.loads(result.stdout)

    def test_default_is_a_fallback_and_catalogue_does_not_reorder_it_first(self):
        description = self.describe()
        self.assertEqual(description["defaultProfile"], "astra-high")
        self.assertIn("fallback, not a priority", description["decisionGuidance"])
        self.assertIn("justify", description["decisionGuidance"])
        self.assertIn("breadth that affects acceptance", description["decisionGuidance"])
        self.assertIn("cost per accepted result", description["decisionGuidance"])
        rows = description["modelCatalog"]
        self.assertEqual([row["model"] for row in rows],
                         list(dict.fromkeys(row["model"] for row in description["options"])))
        for row in rows:
            self.assertFalse({"relativePrice", "referencePrice", "recommendedProfile", "profiles",
                              "tiersByProfile"} & row.keys())

    def test_catalogue_never_adds_host_filtered_models(self):
        description = self.describe("--reported-model", "gpt-6.2-sol")
        self.assertEqual([row["model"] for row in description["modelCatalog"]], ["gpt-6.2-sol"])
        self.assertIsNone(description["defaultInvocation"])

    def test_capture_codex_model_list_preserves_pairs_across_page_boundaries(self):
        capture = runpy.run_path(str(RESOLVER))["capture_codex_model_list"]
        rows = [
            {"model": name, "id": "catalogue-" + name, "hidden": False,
             "supportedReasoningEfforts": [{"reasoningEffort": effort}]}
            for name, effort in (("gpt-6.2-sol", "xhigh"), ("gpt-6.3-astra", "high"),
                                 ("future-model", "medium"))
        ]
        for cut in range(len(rows) + 1):
            with self.subTest(cut=cut):
                pages = [{"data": rows[:cut], "nextCursor": "opaque / +="},
                         {"data": rows[cut:], "nextCursor": None}]
                calls = []

                def request(method, params):
                    calls.append((method, params))
                    return OfflineModelListResponse(pages[len(calls) - 1])

                result = capture(request, model_provider="selected", max_pages=2)
                base = {"includeHidden": False, "modelProvider": "selected"}
                self.assertEqual(calls, [("model/list", base),
                                         ("model/list", {**base, "cursor": "opaque / +="})])
                self.assertEqual(result, {"pages": [{"requestCursor": None, "result": pages[0]},
                                                    {"requestCursor": "opaque / +=", "result": pages[1]}]})
        with tempfile.TemporaryDirectory() as td:
            report = Path(td) / "synthetic-model-list.json"
            report.write_text(json.dumps(result), encoding="utf-8")
            description = self.describe("--host-model-list-json", str(report))
            pairs = {(row["model"], row["effort"], row["hostCapability"]) for row in description["options"]}
            self.assertEqual(pairs, {("gpt-6.3-astra", "high", "reported"), ("gpt-6.2-sol", "xhigh", "reported")})
            self.assertIsNone(description.get("invocation"))

    def test_capture_codex_model_list_stops_without_partial_or_defaulted_evidence(self):
        capture = runpy.run_path(str(RESOLVER))["capture_codex_model_list"]
        row = {"model": "future", "hidden": False, "supportedReasoningEfforts": [{"reasoningEffort": "high"}]}
        first = {"data": [row], "nextCursor": "opaque"}
        last = {"data": [], "nextCursor": None}
        for failure in ({"data": []}, {**last, "nextCursor": "opaque"},
                        {**last, "data": [row]}, {**last, "data": [{**row, "model": "x", "hidden": True}]},
                        {"models": [{"slug": "cache"}]}, TimeoutError("private provider details")):
            with self.subTest(failure=failure):
                calls = []

                def request(method, params):
                    calls.append((method, params))
                    if len(calls) == 1:
                        return OfflineModelListResponse(first)
                    if isinstance(failure, Exception):
                        raise failure
                    return OfflineModelListResponse(failure)

                with self.assertRaisesRegex(ValueError, "model/list") as caught:
                    capture(request, max_pages=3)
                self.assertNotIn("private", str(caught.exception))
                self.assertEqual(calls, [("model/list", {"includeHidden": False}),
                                         ("model/list", {"includeHidden": False, "cursor": "opaque"})])

    def test_capture_codex_model_list_accepts_terminal_empty_but_not_raw_or_interrupted(self):
        capture = runpy.run_path(str(RESOLVER))["capture_codex_model_list"]
        terminal = {"data": [], "nextCursor": None}
        result = capture(lambda *_: OfflineModelListResponse(terminal), max_pages=1)
        self.assertEqual(result, {"pages": [{"requestCursor": None, "result": terminal}]})
        with self.assertRaisesRegex(ValueError, "model/list"):
            capture(lambda *_: terminal, max_pages=1)

        def interrupted(*_):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            capture(interrupted, max_pages=1)

    def test_hidden_later_page_refuses_entire_stdin_without_echo(self):
        marker = "SYNTHETIC-HIDDEN-ROW"
        efforts = [{"reasoningEffort": "high"}]
        first = {"model": "gpt-6.2-sol", "hidden": False, "supportedReasoningEfforts": efforts}
        last = {"model": "gpt-6.3-astra", "id": marker, "hidden": True, "supportedReasoningEfforts": efforts}
        inventory = {"pages": [
            {"requestCursor": None, "result": {"data": [first], "nextCursor": "page-2"}},
            {"requestCursor": "page-2", "result": {"data": [last], "nextCursor": None}},
        ]}
        result = subprocess.run([
            sys.executable, "-I", "-B", str(RESOLVER), "--provider", "codex", "--repo-root", str(ROOT),
            "--project-root", str(ROOT), "--home", str(ROOT), "--host-controls", "explicit",
            "--task-class", "critical-design", "--role", "computational-scientist",
            "--ordinary-native-action", "describe", "--json", "--host-model-list-json", "-",
        ], input=json.dumps(inventory), cwd=ROOT, capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("complete Codex model/list", result.stderr)
        self.assertNotIn(marker, result.stderr)

    def test_capture_codex_model_list_respects_owner_bounds(self):
        capture = runpy.run_path(str(RESOLVER))["capture_codex_model_list"]
        calls = []

        def request(method, params):
            calls.append((method, params))
            return OfflineModelListResponse({"data": [], "nextCursor": str(len(calls))})

        for params in ({"max_pages": 0}, {"max_pages": True}, {"max_pages": 1, "model_provider": " "}):
            with self.assertRaisesRegex(ValueError, "model/list"):
                capture(request, **params)
        self.assertEqual(calls, [])
        with self.assertRaisesRegex(ValueError, "incomplete model/list"):
            capture(request, max_pages=2)
        self.assertEqual(len(calls), 2)

    def test_app_server_model_list_preserves_exact_pairs_and_declines_partial_pages(self):
        rows = [
            {"model": "gpt-6.2-astra", "id": "catalog-id-not-launch-name",
             "supportedReasoningEfforts": [{"reasoningEffort": "high", "description": "High"}]},
            {"model": "gpt-6.2-sol", "id": "other-catalog-id",
             "supportedReasoningEfforts": [{"reasoningEffort": "xhigh", "description": "Extra high"}]},
        ]
        with tempfile.TemporaryDirectory() as td:
            report = Path(td) / "model-list.json"
            first = {"requestCursor": None, "result": {"data": rows[:1], "nextCursor": "p2"}}
            second = {"requestCursor": "p2", "result": {"data": rows[1:], "nextCursor": None}}
            for pages in ([first, second], [{"requestCursor": None, "result": {"data": rows, "nextCursor": None}}]):
                report.write_text(json.dumps({"pages": pages}), encoding="utf-8")
                description = self.describe("--host-model-list-json", str(report))
                options = {(row["model"], row["effort"], row["hostCapability"]) for row in description["options"]}
                self.assertEqual(options, {("gpt-6.2-astra", "high", "reported"), ("gpt-6.2-sol", "xhigh", "reported")})
            for pages in ([first], [second], [first, {**second, "requestCursor": "gap"}],
                          [{"requestCursor": None, "result": {"data": rows}}],
                          [first, {**second, "result": {"data": rows[1:]}}],
                          [first, {**second, "result": {"data": rows[1:], "nextCursor": "p2"}}],
                          [{"requestCursor": None, "result": {"data": rows + [rows[0]], "nextCursor": None}}],
                          [{"requestCursor": None, "result": {"data": [{"model": "gpt-6.2-sol",
                                                                       "supportedReasoningEfforts": [{}]}],
                                                             "nextCursor": None}}]):
                report.write_text(json.dumps({"pages": pages}), encoding="utf-8")
                with self.assertRaises(subprocess.CalledProcessError) as raised:
                    self.describe("--host-model-list-json", str(report))
                self.assertIn("complete Codex model/list", raised.exception.stderr)
            # A bare terminal response carries no proof of a first request.
            report.write_text(json.dumps(second["result"]), encoding="utf-8")
            with self.assertRaises(subprocess.CalledProcessError):
                self.describe("--host-model-list-json", str(report))


    def test_host_inventory_via_stdin_reaches_the_critical_selector_without_a_file(self):
        model = "gpt-6.3-astra"
        rows = [{"model": model, "supportedReasoningEfforts": [{"reasoningEffort": "high"}]}]
        inventory = json.dumps({"pages": [{"requestCursor": None, "result": {"data": rows, "nextCursor": None}}]})
        checkpoint = {"checkpoint": "plan", "artifactSha256": "a" * 64, "risks": ["cross-owner"],
                      "materialDissent": False}
        args = [sys.executable, "-B", str(RESOLVER), "--provider", "codex", "--repo-root", str(ROOT),
                "--host-controls", "explicit", "--critical-checkpoint-json", json.dumps(checkpoint),
                "--ordinary-native-action", "resolve", "--json", "--caller-rationale", "offline",
                "--approved-scope-json", '{"read":true}', "--host-model-list-json", "-", "--user-approved-launch"]
        result = subprocess.run(args, input=inventory, capture_output=True, encoding="utf-8", check=True)
        self.assertEqual(json.loads(result.stdout)["invocation"]["model"], model)
        conflict = subprocess.run([*args, "--worker-skill-id", "other"], input=inventory,
                                  capture_output=True, encoding="utf-8")
        self.assertEqual(conflict.returncode, 2)
        self.assertIn("stdin", conflict.stderr)

    def test_model_list_visibility_survives_import(self):
        resolver = runpy.run_path(str(RESOLVER))
        read = resolver["_read_codex_model_list"]
        capture = resolver["capture_codex_model_list"]
        row = {"model": "example", "supportedReasoningEfforts": [{"reasoningEffort": "high"}]}
        # Reduced imports may omit visibility. Typed captures may not.
        cases = [({}, True, False), ({"hidden": False}, True, True)]
        cases.extend(({"hidden": value}, False, False) for value in (True, None, 0, "false"))
        with tempfile.TemporaryDirectory() as td:
            report = Path(td) / "model-list.json"
            for visibility, allow_import, allow_capture in cases:
                result = {"data": [{**row, **visibility}], "nextCursor": None}
                pages = {"pages": [{"requestCursor": None, "result": result}]}

                def request(*_, payload=result):
                    return OfflineModelListResponse(payload)

                with self.subTest(source="import", visibility=visibility):
                    report.write_text(json.dumps(pages), encoding="utf-8")
                    if allow_import:
                        self.assertEqual(read(report), {"example": ["high"]})
                    else:
                        with self.assertRaisesRegex(ValueError, "model/list picker visibility"):
                            read(report)
                with self.subTest(source="capture", visibility=visibility):
                    if allow_capture:
                        self.assertEqual(capture(request, max_pages=1), pages)
                    else:
                        with self.assertRaisesRegex(ValueError, "model/list picker visibility"):
                            capture(request, max_pages=1)

    def test_app_server_model_list_rejects_ambiguous_properties(self):
        with tempfile.TemporaryDirectory() as td:
            report = Path(td) / "model-list.json"
            report.write_text(
                '{"pages":[{"requestCursor":null,"result":{"data":[{"model":"gpt-6.2-sol",'
                '"model":"gpt-6.3-astra","supportedReasoningEfforts":[{"reasoningEffort":"max"}]}],"nextCursor":null}}]}',
                encoding="utf-8",
            )
            with self.assertRaises(subprocess.CalledProcessError) as raised:
                self.describe("--host-model-list-json", str(report))
            self.assertIn("complete Codex model/list", raised.exception.stderr)

    def test_app_server_model_list_malformed_depth_is_a_typed_refusal(self):
        with tempfile.TemporaryDirectory() as td:
            report = Path(td) / "model-list.json"
            report.write_text("[" * 10000 + "0" + "]" * 10000, encoding="utf-8")
            with self.assertRaises(subprocess.CalledProcessError) as raised:
                self.describe("--host-model-list-json", str(report))
            self.assertIn("complete Codex model/list", raised.exception.stderr)
            self.assertNotIn("Traceback", raised.exception.stderr)

    def test_benchmark_uses_one_cost_unit_per_allowed_effort(self):
        efforts = {"gpt-6.2-astra": ["high"], "gpt-6.2-sol": ["medium", "high"],
                   "gpt-6-luna": ["high"], "gpt-6.3-astra": ["medium"]}
        rows = [{"model": model, "supportedReasoningEfforts": [{"reasoningEffort": e} for e in supported]}
                for model, supported in efforts.items()]
        with tempfile.TemporaryDirectory() as td:
            report = Path(td) / "catalog.json"
            def publish_reports(reported):
                report.write_text(json.dumps({"pages": [{"requestCursor": None,
                    "result": {"data": reported, "nextCursor": None}}]}), encoding="utf-8")
            publish_reports(rows)
            description = self.describe("--host-model-list-json", str(report), role="frontend-engineer", task="engineering")
            self.assertNotIn("taskFitHints", description)
            for role in ("platform-engineer", "toolchain-engineer", "worker", "backend-engineer", "data-engineer"):
                result = self.describe("--host-model-list-json", str(report), role=role, task="engineering")
                self.assertEqual((result["defaultModel"], result["defaultEffort"]), ("gpt-6.2-sol", "high"))
                self.assertEqual(len(result["taskFitHints"]), 1)
                advice = result["taskFitHints"][0]
                self.assertEqual((advice["status"], advice["model"], advice["effort"], advice["metric"]),
                                 ("advisory", "gpt-6.3-astra", "medium", "terminal"))
                self.assertNotIn("invocation", advice)
            build_hints = runpy.run_path(str(RESOLVER))["_advisory_task_fit"]
            measured_policy = json.loads((ROOT / "shared/role-routing-policy.v1.json").read_bytes())
            result["configurationProvenance"]["genericProfileCompatibility"]["astra-medium"] = "unacquired"
            unsafe = build_hints(measured_policy, "engineering", "data-engineer", result)[0]
            self.assertEqual(unsafe["reason"], "current-controls-preserved")
            self.assertNotIn("model", unsafe)
            result["configurationProvenance"]["genericProfileCompatibility"]["astra-medium"] = "compatible"
            next(o for o in result["options"] if o["profile"] == "astra-medium")["effort"] = "high"
            drifted = build_hints(measured_policy, "engineering", "data-engineer", result)[0]
            self.assertEqual(drifted["reason"], "exact-profile-evidence-missing")
            self.assertNotIn("model", drifted)
            publish_reports([row for row in rows if row["model"] != "gpt-6.3-astra"])
            unsupported = self.describe("--host-model-list-json", str(report),
                                        role="platform-engineer", task="engineering")["taskFitHints"][0]
            self.assertEqual(unsupported["status"], "not-supported")
            self.assertNotIn("model", unsupported)
        basis = description["modelCatalogBenchmark"]
        snapshot = json.loads((ROOT / "shared/role-routing-policy.v1.json").read_bytes())[
            "modelReference"]["benchmarkSnapshot"]
        baseline = snapshot["costBaseline"]
        model_data = snapshot["models"]["codex"]
        divisor = model_data[baseline["model"]]["efforts"][baseline["effort"]]["costUsdPerTask"]
        self.assertEqual(basis["baseline"], baseline)
        self.assertEqual(basis["observedDate"], snapshot["observedDate"])
        self.assertEqual(basis["billingMode"], "api-benchmark")
        self.assertEqual(basis["methodology"], snapshot["methodology"])
        self.assertEqual(basis["taskMeasures"], snapshot["taskMeasures"])
        self.assertEqual(description["defaultProfile"], "frontier-high")
        rows = {row["model"]: row for row in description["modelCatalog"]}
        for option in description["options"]:
            model, profile, effort = (option[k] for k in ("model", "profile", "effort"))
            point = model_data.get(model, {}).get("efforts", {}).get(effort)
            measured = rows[model].get("benchmarkByProfile", {})
            if point is None:
                self.assertNotIn(profile, measured)
            else:
                self.assertEqual(measured[profile], {
                    "score": point["score"],
                    "costUnits": round(point["costUsdPerTask"] / divisor, 4),
                    "minutes": point["minutesPerTask"],
                    "taskScores": point["taskScores"],
                })
                self.assertEqual(rows[model]["benchmarkSourceUrl"], model_data[model]["sourceUrl"])
        for row in rows.values():
            eligible = {option["profile"] for option in description["options"] if option["model"] == row["model"]}
            self.assertLessEqual(set(row.get("benchmarkByProfile", {})), eligible)
        self.assertNotIn("costUsdPerTask", json.dumps(description))

    def test_comparison_does_not_authorize_unapproved_astra_or_remove_reason(self):
        common = [
            sys.executable, "-B", str(RESOLVER), "--provider", "codex", "--repo-root", str(ROOT),
            "--host-controls", "explicit", "--task-class", "critical-design", "--role", "computational-scientist",
            "--ordinary-native-action", "resolve", "--json", "--caller-rationale", "Review scientific evidence.",
            "--approved-scope-json", '{"read":true}',
        ]
        for model, effort, stable_id in (
            ("gpt-6.2-astra", "high", None),
            ("gpt-6.2-sol", "xhigh", "E_ORDINARY_NATIVE_PREFERENCE_DEVIATION_REASON_REQUIRED"),
        ):
            with self.subTest(model=model):
                result = subprocess.run(
                    [*common, "--requested-model", model, "--requested-effort", effort],
                    capture_output=True, check=True, encoding="utf-8",
                )
                reply = json.loads(result.stdout)
                self.assertEqual(reply["status"], "denied")
                self.assertNotIn("invocation", reply)
                self.assertNotIn("modelCatalog", reply)
                if stable_id is not None:
                    self.assertEqual(reply["stableId"], stable_id)

    def test_missing_or_invalid_benchmark_is_not_a_zero_or_inferred_profile(self):
        mod = runpy.run_path(str(RESOLVER))
        policy = json.loads((ROOT / "shared/role-routing-policy.v1.json").read_text(encoding="utf-8"))
        build = mod["_advisory_model_catalog"]
        options = [{"model": "gpt-6.2-sol", "profile": "frontier-medium", "effort": "medium"}]
        self.assertIsNone(build(policy, "other", options)[1])
        options[0]["effort"] = "unknown"
        self.assertIsNone(build(policy, "codex", options)[1])
        options[0]["effort"] = "medium"
        points = policy["modelReference"]["benchmarkSnapshot"]["models"]["codex"]["gpt-6.2-sol"]["efforts"]
        saved_minutes = points["medium"]["minutesPerTask"]
        points["medium"]["minutesPerTask"] = True
        self.assertIsNone(build(policy, "codex", options)[1])
        points["medium"]["minutesPerTask"] = saved_minutes
        points["medium"]["taskScores"] = {"terminal": True, "unregistered": 100}
        self.assertNotIn("taskScores", build(policy, "codex", options)[0][0]
                         ["benchmarkByProfile"]["frontier-medium"])
        snapshot = policy["modelReference"]["benchmarkSnapshot"]
        baseline = snapshot["costBaseline"]
        alternate = {"provider": "codex", "model": "next-generation-fixture", "effort": "standard-reasoning"}
        snapshot["models"]["codex"][alternate["model"]] = {
            "efforts": {alternate["effort"]: {"costUsdPerTask": 2.0}},
        }
        snapshot["costBaseline"] = alternate
        expected = round(points["medium"]["costUsdPerTask"] / 2.0, 4)
        rows, basis = build(policy, "codex", options)
        self.assertIsNotNone(basis, "a new measured reference tuple needs no resolver edit")
        self.assertEqual(basis["baseline"], alternate)
        self.assertEqual(rows[0]["benchmarkByProfile"]["frontier-medium"]["costUnits"], expected)
        snapshot["costBaseline"] = {**alternate, "provider": "another-provider"}
        self.assertIsNone(build(policy, "codex", options)[1])
        snapshot["costBaseline"] = {**alternate, "effort": "unmeasured"}
        self.assertIsNone(build(policy, "codex", options)[1])
        snapshot["costBaseline"] = {**baseline, "extra": "not in the compact contract"}
        self.assertIsNone(build(policy, "codex", options)[1])
        snapshot["costBaseline"] = baseline
        points["high"]["costUsdPerTask"] = 0
        rows, basis = build(policy, "codex", options)
        self.assertIsNone(basis)
        self.assertNotIn("benchmarkByProfile", rows[0])


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _module_loading_support import load_module
from _native_role_fixture import with_exact_role_pin

ROOT = Path(__file__).resolve().parents[1]
RESOLVER = ROOT / "scripts/resolve-agents-mode.py"
BASE, CURRENT, NEXT, LATER = ("gpt-6.2-astra", "gpt-6.3-astra", "gpt-6.4-astra", "gpt-6.11-astra")
GRANT = {"taskClass": "critical-design", "scope": "fixture", "approvalReference": "synthetic"}


class NativeModelVersionAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.resolver = load_module(RESOLVER, "native_version_admission_fixture")
        workspace = tempfile.TemporaryDirectory(prefix="orche-model-versions-")
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.roles = self.root / "src.codex/agents"
        shutil.copytree(ROOT / "src.codex/agents", self.roles)
        self.policy = json.loads((ROOT / "shared/role-routing-policy.v1.json").read_bytes())
        self.manifest = json.loads((self.roles / "orchestrarium-role-manifest.json").read_bytes())
        (self.root / "shared").mkdir()

    def source(self, edges):
        self.policy["codexModelUpgrades"] = edges
        payload = json.dumps(self.policy).encode("utf-8")
        self.manifest["policySha256"] = hashlib.sha256(payload).hexdigest()
        (self.root / "shared/role-routing-policy.v1.json").write_bytes(payload)
        (self.roles / "orchestrarium-role-manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")

    def describe(self, pairs=None, *, model_version=None):
        host = {"explicitModelControl": True, "explicitReasoningEffortControl": True}
        if pairs is not None:
            host["reportedModelEfforts"] = pairs
        return self.resolver.describe_ordinary_native_role_options(
            "algorithm-scientist", "critical-design", host, repo_root=self.root, model_version=model_version,
        )

    def resolve(self, desc, *, scope=None, **options):
        return self.resolver.resolve_ordinary_native_dispatch(
            desc, caller_rationale="offline fixture", approved_execution_scope={"read": True} if scope is None else scope,
            **options,
        )

    def test_caller_limits_apply_to_effective_pair_and_task_separately(self):
        self.source({BASE: CURRENT, CURRENT: NEXT})
        host = {"explicitModelControl": True, "explicitReasoningEffortControl": True}
        engineering = self.resolver.describe_ordinary_native_role_options(
            "backend-engineer", "engineering", host, repo_root=self.root,
        )
        self.assertEqual(self.resolve(engineering)["status"], "resolved")
        for scope in ({"readOnly": True}, {"write": False}, {"readOnly": "false"}, {"write": 1},
                      {"routingConstraints": {}}, {"routingConstraints": None},
                      {"routingConstraints": {"requiredEffort": []}},
                      {"routingConstraints": {"requiredModelTier": "unknown"}},
                      {"routingConstraints": {"requiredEffort": "high", "other": True}}):
            with self.subTest(scope=scope):
                denied = self.resolve(engineering, scope=scope, user_approved_launch=True)
                self.assertEqual(denied["status"], "denied")
                self.assertNotIn("invocation", denied)
        scope = {"readOnly": True, "routingConstraints": {"requiredModelTier": "apex", "requiredEffort": "xhigh"}}
        desc = self.describe({BASE: ["high", "xhigh"], NEXT: ["high", "xhigh"], "gpt-6.2-sol": ["xhigh"]})
        for model, effort, reason in ((None, None, "effort-below-floor"),
                                      (BASE, "high", "effort-below-floor"),
                                      ("gpt-6.2-sol", "xhigh", "model-tier-below-floor")):
            with self.subTest(model=model, effort=effort):
                denied = self.resolve(desc, scope=scope, requested_model=model, requested_effort=effort,
                                      user_approved_launch=True, preference_deviation_reason="Bounded test.")
                self.assertEqual(denied["configurationDiagnostic"]["reason"], reason)
                self.assertEqual(denied["fallback"], "none")
                self.assertNotIn("invocation", denied)
        selected = self.resolve(desc, scope=scope, requested_model=BASE, requested_effort="xhigh",
                                preference_deviation_reason="Use this exact predecessor and effort.")
        self.assertEqual(selected["invocation"]["model"], BASE)
        self.assertEqual(selected["approvedExecutionScope"], scope)
        engineering["mutationClass"] = "read-only"
        denied = self.resolve(engineering, scope={"readOnly": True})
        self.assertEqual(denied["configurationDiagnostic"]["reason"], "task-binding-changed")
        self.assertNotIn("invocation", denied)

    def test_dispatch_rejects_changed_discovery_even_without_caller_limits(self):
        self.source({BASE: CURRENT, CURRENT: NEXT})
        desc = self.describe({CURRENT: ["high", "xhigh"]})
        default = next(option for option in desc["options"] if option["profile"] == desc["defaultProfile"])
        self.assertEqual(self.resolve(desc)["status"], "resolved")
        for target, field, value in (
            (desc, "role", "analyst"),
            (desc, "taskClass", "review"),
            (desc, "mutationClass", "bounded-write"),
            (desc, "defaultProfile", "astra-xhigh"),
            (desc["profession"], "instructions", "Changed instructions."),
            (desc["profession"], "skill", "$analyst"),
            (default, "modelTier", "frontier"),
        ):
            with self.subTest(field=field), mock.patch.dict(target, {field: value}):
                denied = self.resolve(desc, preference_deviation_reason="Choose another effort.")
                self.assertEqual(denied["stableId"], "E_ORDINARY_NATIVE_SELECTION_INVALID")
                self.assertNotIn("invocation", denied)
        del default["modelTier"]
        self.assertEqual(self.resolve(desc, scope={"readOnly": True})["status"], "denied")
        for report in (dict(desc), {"status": "available"}):
            denied = self.resolve(report)
            self.assertEqual(denied["status"], "denied")
            self.assertNotIn("invocation", denied)

    @unittest.skipUnless(os.environ.get("ORCHE_TEST_DISPATCHER"), "requires the source-built native dispatcher")
    def test_read_only_preview_agrees_with_bound_profiles(self):
        binary = Path(os.environ["ORCHE_TEST_DISPATCHER"])
        self.assertTrue(binary.is_absolute() and binary.is_file())
        self.source({BASE: CURRENT, CURRENT: NEXT})
        host = {"explicitModelControl": True, "explicitReasoningEffortControl": True}

        def preview(*args):
            return subprocess.run([binary, "preview-read-only", *args], stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=10)

        for role, task in (("algorithm-scientist", "critical-design"), ("backend-engineer", "engineering")):
            desc = self.resolver.describe_ordinary_native_role_options(role, task, host, repo_root=self.root)
            for model in (CURRENT, "gpt-6.2-sol"):
                result = self.resolve(desc, scope={"readOnly": True}, requested_model=model,
                                      requested_effort="xhigh", preference_deviation_reason="Offline comparison.")
                for output, needs in (("conversation", "none conversation"),
                                      ("document-review", "read-selected-material source-references"),
                                      ("inspection", "read-scoped-state observations")):
                    with self.subTest(role=role, model=model, output=output):
                        run = preview(output, desc["mutationClass"])
                        actual = (run.returncode, run.stdout, run.stderr)
                        if task == "engineering":
                            self.assertNotIn("invocation", result)
                            reason = result["configurationDiagnostic"]["reason"]
                            self.assertEqual(reason, "read-only-scope")
                            self.assertEqual(actual, (2, "", reason + "\n"))
                        else:
                            self.assertEqual(result["invocation"]["model"], model)
                            self.assertEqual(actual, (0, needs + "\n", ""))
        for args in ((), ("inspection",), ("inspection", "read-only", "extra")):
            run = preview(*args)
            self.assertEqual((run.returncode, run.stdout), (2, ""))

    @unittest.skipUnless(os.environ.get("ORCHE_TEST_DISPATCHER"), "requires the source-built native dispatcher")
    def test_route_preview_reads_the_resolved_pair_without_exporting_an_invocation(self):
        binary = Path(os.environ["ORCHE_TEST_DISPATCHER"])
        self.assertTrue(binary.is_absolute() and binary.is_file())
        task, role = "critical-design", "algorithm-scientist"
        self.source({BASE: CURRENT, CURRENT: NEXT})
        desc = self.describe({CURRENT: ["xhigh"], NEXT: ["high", "xhigh"], "gpt-6.2-sol": ["xhigh"]})

        def preview(data, output="inspection", *flags):
            return subprocess.run([binary, "preview-route", output, task, role, *flags], input=data,
                                  capture_output=True, text=True, timeout=10)

        default = self.resolve(desc, scope={"readOnly": True})
        self.assertEqual((default["requestedModel"], default["requestedEffort"]), (None, None))
        self.assertEqual(json.loads(preview(json.dumps(default)).stdout)["model"], NEXT)

        # CURRENT is an explicit compatibility choice even though NEXT is available.
        for model, scope in ((CURRENT, {"readOnly": True}), ("gpt-6.2-sol", {"write": False})):
            result = self.resolve(desc, scope=scope, requested_model=model, requested_effort="xhigh",
                                  preference_deviation_reason="Private caller rationale.")
            run = preview(json.dumps(result))
            self.assertEqual((run.returncode, run.stderr), (0, ""))
            self.assertEqual(json.loads(run.stdout), {
                "schemaVersion": 1, "status": "preview-only", "output": "inspection",
                "role": role, "taskClass": task, "profile": result["resolvedProfile"],
                "model": model, "modelTier": result["modelTier"], "effort": "xhigh",
                "effect": "read-scoped-state", "evidence": "observations", "hostCapability": "reported",
            })

        def rejected(data, reason, output="inspection"):
            run = preview(data, output)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (2, "", reason + "\n"))

        # Limits stay with the caller. A valid higher effort is not a changed floor.
        limits = {"requiredModelTier": "apex", "requiredEffort": "high"}
        bound = self.resolve(desc, scope={"readOnly": True, "routingConstraints": limits},
                             requested_model=CURRENT, requested_effort="xhigh",
                             preference_deviation_reason="Keep this version.")
        encoded = json.dumps(bound)
        for invalid in (None, {}, [], {"requiredEffort": False}, {"requiredModelTier": None},
                        {"requiredEffort": " "}, {**limits, "other": True}):
            changed = dict(bound, approvedExecutionScope={"readOnly": True, "routingConstraints": invalid})
            rejected(json.dumps(changed), "invalid-resolution")
        duplicate = '"requiredEffort": '
        rejected(encoded.replace(duplicate, duplicate + '"high", ' + duplicate, 1), "invalid-resolution")
        flag = "--expected-routing-constraints-json"
        expected = json.dumps(limits, sort_keys=True)
        report = preview(encoded, "inspection", flag, expected)
        self.assertEqual((report.returncode, report.stdout), (0, preview(encoded).stdout))
        self.assertEqual(json.loads(report.stdout)["effort"], "xhigh")
        for scope in ({"readOnly": True}, {"readOnly": True, "routingConstraints": {"requiredEffort": "high"}},
                      {"readOnly": True, "routingConstraints": {**limits, "requiredEffort": "xhigh"}}):
            run = preview(json.dumps(dict(bound, approvedExecutionScope=scope)), "inspection", flag, expected)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (2, "", "routing-constraints-mismatch\n"))
        for flags in ((flag,), (flag, "{}"), (flag, expected, flag, expected)):
            run = preview(encoded, "inspection", *flags)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (2, "", "invalid-routing-constraints\n"))

        for field, value, error in (
            ("schemaVersion", 2, "unverified-resolution"),
            ("status", "denied", "unverified-resolution"),
            ("role", "analyst", "task-binding-changed"),
            ("taskClass", "review", "task-binding-changed"),
            ("selectionCurrentness", "unacquired", "unverified-resolution"),
            ("fallback", "automatic", "invocation-mismatch"),
            ("approvedExecutionScope", [True], "invalid-resolution"),
            ("invocation", [result["resolvedModel"], "xhigh", result["profession"]["skill"]], "invalid-resolution"),
            ("profession", dict(result["profession"], skill="$analyst"), "invocation-mismatch"),
            ("profession", dict(result["profession"], instructionsSha256="0" * 64), "invocation-mismatch"),
            ("approvedExecutionScope", {"read": True}, "read-only-scope-required"),
            ("approvedExecutionScope", {"readOnly": True, "write": True}, "read-only-scope-required"),
            ("approvedExecutionScope", {"readOnly": True, "write": None}, "invalid-resolution"),
            ("resolvedModel", CURRENT, "invocation-mismatch"),
            ("requestedModel", CURRENT, "request-mismatch"),
            ("requestedEffort", "high", "request-mismatch"),
            ("requestedEffort", None, "request-mismatch"),
        ):
            with self.subTest(field=field, value=value):
                rejected(json.dumps({**result, field: value}), error)
        provenance = result["configurationProvenance"]
        profile = result["resolvedProfile"]
        for field, value in (
            ("genericCarrier", "unacquired"),
            ("genericProfileCompatibility", {"unrelated": "compatible"}),
            ("genericProfileCompatibility", {profile: "conflict"}),
            ("genericProfileCompatibility", {profile: "unacquired"}),
        ):
            with self.subTest(provenance=field, value=value):
                changed = dict(result, configurationProvenance={**provenance, field: value})
                rejected(json.dumps(changed), "profile-mismatch")
        # A conflict for a different profile must not veto the selected one.
        mixed = dict(provenance, genericProfileCompatibility={profile: "compatible", "unrelated": "conflict"})
        encoded = json.dumps(dict(result, configurationProvenance=mixed))
        self.assertEqual(preview(encoded).returncode, 0)
        key = json.dumps(profile) + ": "
        rejected(encoded.replace(key, key + '"conflict", ' + key, 1), "invalid-resolution")
        incomplete = dict(default)
        del incomplete["requestedModel"]
        rejected(json.dumps(incomplete), "invalid-resolution")
        # The resolver accepts caller metadata, but only the checked launch fields
        # belong inside the invocation. A second selector must not pass unnoticed.
        for field, value in (("agentType", "analyst"), ("agent_type", "analyst"), ("fallback", "automatic")):
            with self.subTest(extra_invocation_field=field):
                changed = dict(result, invocation={**result["invocation"], field: value})
                rejected(json.dumps(changed), "invalid-resolution")
        for field, value in (("reasoningEffort", "medium"), ("mode", "named-agent"),
                             ("omitAgentType", False), ("forkTurns", "all"),
                             ("promptPreamble", ""), ("promptPreamble", "Other instructions")):
            with self.subTest(invocation_field=field):
                changed = copy.deepcopy(result)
                changed["invocation"][field] = value
                rejected(json.dumps(changed), "invocation-mismatch")
        absent = copy.deepcopy(result)
        del absent["invocation"]["promptPreamble"]
        rejected(json.dumps(absent), "invalid-resolution")
        data = json.dumps(result)
        rejected(data, "write-required", "code-change")
        rejected(data.replace('"write": false', '"write": true, "write": false'), "invalid-resolution")
        rejected(data + " " * 65536, "resolution-too-large")
        rejected(data + data, "invalid-resolution")

        # The resolver may append a task skill. Check the exact UTF-8 body as well as its label.
        task, role = "exploration", "analyst"
        analyst = self.resolver.describe_ordinary_native_role_options(
            role, task, {"explicitModelControl": True, "explicitReasoningEffortControl": True},
            repo_root=self.root,
        )
        route = self.resolve(analyst, scope={"readOnly": True})
        skills = self.root / "src.codex/skills"
        self.resolver._apply_native_task_action(route, "diagnose-defect", skills)
        self.assertEqual(route["taskContext"]["status"], "unavailable")
        self.assertEqual(preview(json.dumps(route)).returncode, 0)
        skill = skills / "bug-hunting/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_bytes("Private fixture \u2014 observe only.\r\n".encode())
        self.resolver._apply_native_task_action(route, "diagnose-defect", skills)
        self.assertEqual(route["taskContext"]["status"], "attached")
        run = preview(json.dumps(route))
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        self.assertNotIn("Private fixture", run.stdout)
        rejected(json.dumps(dict(route, taskContext={"status": "unavailable", "skill": "bug-hunting"})),
                 "invocation-mismatch")
        route["invocation"]["promptPreamble"] += "!"
        rejected(json.dumps(route), "invocation-mismatch")

    @unittest.skipUnless(os.environ.get("ORCHE_TEST_DISPATCHER"), "requires the source-built native dispatcher")
    def test_route_preview_checks_required_skill_against_the_callers_selector(self):
        binary = Path(os.environ["ORCHE_TEST_DISPATCHER"])
        self.assertTrue(binary.is_absolute() and binary.is_file())
        self.source({BASE: CURRENT, CURRENT: NEXT})
        resolve = self._unobserved_cli()
        choice = {"id": "private-id", "source": "private-source", "required": True}
        selected = json.dumps(choice)
        flag = "--worker-skill-selection-json"
        row = dict(id=choice["id"], source=choice["source"], name="private-name",
                   available=True, description="private-description")
        flags = ["--ordinary-native-action", "resolve", "--role", "analyst", "--task-class", "exploration",
                 "--approved-scope-json", '{"readOnly":true}', "--caller-rationale", "Offline fixture."]
        route = resolve([*flags, flag, selected], json.dumps([row]))
        self.assertEqual(route["status"], "resolved")

        def preview(data, *options):
            return subprocess.run([binary, "preview-route", "inspection", "exploration", "analyst", *options],
                                  input=data, capture_output=True, text=True, timeout=10)

        def refused(data, *options):
            run = preview(data, *options)
            self.assertEqual((run.returncode, run.stdout), (2, ""))
            self.assertNotIn("private-", run.stderr)

        raw = json.dumps(route)
        plain = preview(raw)
        checked = preview(raw, flag, selected)
        self.assertEqual((checked.returncode, checked.stderr), (0, ""))
        self.assertEqual(checked.stdout, plain.stdout)
        self.assertNotIn("private-", checked.stdout)
        # A matching invocation cannot override a retained resolver refusal.
        refused(json.dumps(dict(route, stableId="E_ORDINARY_NATIVE_REQUIRED_SKILL_UNCONFIRMED")),
                flag, selected)
        refused(json.dumps(dict(route, configurationDiagnostic={"stage": "caller-scope",
                                                                 "reason": "read-only-scope"})))
        for field, value in (("id", "other"), ("source", "other"), ("required", False), ("name", " ")):
            edited = copy.deepcopy(route)
            edited["invocation"]["taskSkill"][field] = value
            refused(json.dumps(edited), flag, selected)
        removed = copy.deepcopy(route)
        del removed["invocation"]["taskSkill"]
        refused(json.dumps(removed), flag, selected)
        refused(raw.replace('"taskSkill":', '"taskSkill": null, "taskSkill":'), flag, selected)
        refused(raw.replace('"source":', '"source": "other", "source":'), flag, selected)
        refused(json.dumps(dict(route, taskSkillStatus="absent")), flag, selected)
        refused(json.dumps(dict(route, taskSkillSelection=choice)), flag, selected)
        refused(raw, flag, json.dumps(dict(choice, required=False)))
        refused(raw, flag, selected.replace('"id":', '"id": "other", "id":'))
        refused(raw, flag, selected, flag, selected)
        refused(raw, flag)
        # Missing data and a legacy optional choice must not satisfy the required selector.
        for args in ([], ["--worker-skill-id", choice["id"]]):
            ordinary = json.dumps(resolve([*flags, *args], json.dumps([row])))
            self.assertEqual(preview(ordinary).returncode, 0)
            refused(ordinary, flag, selected)
        # Even without a separate selector a resolved route cannot report a
        # required lookup failure. Optional failures remain previewable.
        optional = json.dumps(dict(choice, required=False))
        missing = resolve([*flags, flag, optional], "[]")
        self.assertEqual(missing["taskSkillStatus"], "absent")
        self.assertEqual(preview(json.dumps(missing)).returncode, 0)
        refused(json.dumps(dict(missing, taskSkillSelection=choice)))
        refused(json.dumps(dict(route, taskSkillStatus="unavailable")))
        refused(json.dumps(dict(route, taskContext={"status": "unavailable", "skill": "other"})))
        invalid = copy.deepcopy(route)
        invalid["invocation"]["taskSkill"]["source"] = " "
        refused(json.dumps(invalid))
        legacy = resolve([*flags, "--worker-skill-id", choice["id"]], "[]")
        self.assertEqual(preview(json.dumps(legacy)).returncode, 0)
        for catalog in ([], [row, row]):
            denied = resolve([*flags, flag, selected], json.dumps(catalog))
            self.assertEqual(denied["stableId"], "E_ORDINARY_NATIVE_REQUIRED_SKILL_UNCONFIRMED")
            refused(json.dumps(denied), flag, selected)

    def test_skill_only_task_default_survives_model_and_effort_selection(self):
        role = "performance-reviewer"
        skill = Path("src.codex/skills") / role
        shutil.copytree(ROOT / skill, self.root / skill)
        self.policy["skillOnlyRoles"][role]["taskDefaultProfiles"] = {"review": "frontier-xhigh"}
        self.source(self.policy["codexModelUpgrades"])
        desc = self.resolver.describe_ordinary_native_role_options(
            role, "review", {"explicitModelControl": True, "explicitReasoningEffortControl": True},
            repo_root=self.root,
        )
        default = self.resolve(desc)
        self.assertEqual((default["resolvedProfile"], default["resolvedEffort"]), ("frontier-xhigh", "xhigh"))
        self.assertEqual(desc["mutationClass"], "read-only")
        explicit = self.resolve(desc, requested_model=default["resolvedModel"], requested_effort="high",
                                preference_deviation_reason="Separate permitted effort for this review")
        self.assertEqual(explicit["resolvedProfile"], "frontier-high")
        self.assertEqual(explicit["approvedExecutionScope"], {"read": True})

    def test_mechanical_dispatch_refuses_inconsistent_task_rights(self):
        for task, role, mutation in (
            ("mechanical-read", "mechanical-scout", "read_only"),
            ("micro", "mechanical-scout", "bounded-write"),
            ("mechanical", "mechanical-worker", "read-only"),
            ("mechanical", "mechanical-scout", "bounded-write"),
        ):
            with self.subTest(task=task, role=role, mutation=mutation):
                with (
                    mock.patch.dict(self.policy["taskClasses"][task], mutationClass=mutation),
                    mock.patch.dict(self.policy["taskRoleEligibility"], {task: [role]}),
                ):
                    self.source(self.policy["codexModelUpgrades"])
                result = self.resolver.resolve_role_dispatch(task, role, "enabled", repo_root=self.root)
                self.assertEqual(result["stableId"], "E_ROLE_POLICY_INVALID")
                self.assertIsNone(result["sandbox"])
                self.assertNotIn("executionContract", result)

    def test_policy_can_admit_chain_without_a_second_code_allowlist(self):
        self.source({BASE: CURRENT, CURRENT: NEXT, NEXT: LATER})
        all_pairs = {model: ["high"] for model in (CURRENT, LATER, BASE, NEXT)}
        for pairs in (all_pairs, dict(reversed(tuple(all_pairs.items())))):
            with self.subTest(pairs=pairs):
                desc = self.describe(pairs)
                self.assertEqual(desc["defaultModel"], LATER)
                for model in (BASE, CURRENT, NEXT, LATER):
                    with self.subTest(model=model):
                        selected = self.resolve(desc, requested_model=model, requested_effort="high",
                                                preference_deviation_reason="exact offline choice",
                                                astra_task_authorization={**GRANT, "model": model})
                        self.assertEqual(selected["status"], "resolved", selected)
                        self.assertEqual(selected["invocation"]["model"], model)

    def test_filter_higher_admitted_generation_before_preference(self):
        self.source({BASE: CURRENT, CURRENT: NEXT, NEXT: LATER})
        pairs = {BASE: ["high"], CURRENT: ["high"], NEXT: ["high"],
                 LATER: ["max"], "gpt-8-unknown": ["high"]}
        desc = self.describe(pairs)
        latest = self.describe(pairs, model_version="latest")
        approved = self.resolve(latest, astra_task_authorization={**GRANT, "model": NEXT})
        self.assertEqual(approved["invocation"]["model"], NEXT)
        self.assertEqual(approved["invocation"]["reasoningEffort"], "high")
        stale = self.resolve(latest, requested_model=CURRENT, requested_effort="high",
                             preference_deviation_reason="Exact older request",
                             astra_task_authorization={**GRANT, "model": CURRENT})
        self.assertEqual(stale["status"], "denied")
        self.assertNotIn("invocation", stale)
        ordinary = self.resolve(latest)
        self.assertEqual(ordinary["invocation"]["model"], NEXT)
        self.assertIsNone(ordinary["astraTaskAuthorization"])
        self.assertEqual(desc["defaultModel"], NEXT)
        prior_scope = {**GRANT, "model": CURRENT}
        carried = self.resolve(desc, astra_task_authorization=prior_scope)
        self.assertEqual(carried["status"], "denied")
        self.assertNotIn("invocation", carried)
        self.assertEqual(carried["configurationDiagnostic"]["reason"], "astra-task-authorization-mismatch")
        self.assertEqual(carried["fallback"], "none")
        unobserved = self.describe()
        self.assertIsNone(unobserved.get("defaultInvocation"))
        self.assertNotIn("invocation", self.resolve(unobserved, requested_model=NEXT, requested_effort="high",
                                                  user_approved_launch=True,
                                                  preference_deviation_reason="No future pair was observed."))
        missing = self.describe({"gpt-8-astra": ["high"]})
        self.assertEqual(missing["status"], "denied")
        self.assertEqual(missing["configurationDiagnostic"]["reason"], "newer-model-not-admitted")

    def test_visible_newer_unadmitted_pair_is_not_a_silent_older_default(self):
        self.source({BASE: CURRENT})
        reports = {CURRENT: ["high", "max"], NEXT: ["high", "max"]}
        for pairs in (reports, dict(reversed(tuple(reports.items())))):
            for version in (None, "latest"):
                with self.subTest(pairs=pairs, version=version):
                    desc = self.describe(pairs, model_version=version)
                    self.assertIsNone(desc["defaultModel"])
                    self.assertIsNone(desc["defaultInvocation"])
                    denied = self.resolve(desc, user_approved_max=True)
                    expected = {"stage": "host-profile-discovery", "reason": "newer-model-not-admitted",
                                "observedModel": NEXT, "effort": "high"}
                    self.assertEqual(denied["configurationDiagnostic"], expected)
                    self.assertNotIn("invocation", denied)
                    unknown = self.resolve(desc, requested_model=NEXT, requested_effort="high",
                                           user_approved_launch=True)
                    self.assertNotIn("invocation", unknown)
        desc = self.describe(reports)
        deliberate = self.resolve(desc, requested_model=CURRENT, requested_effort="high",
                                  astra_task_authorization={**GRANT, "model": CURRENT})
        self.assertEqual(deliberate["invocation"]["model"], CURRENT)
        wrong_grant = self.resolve(desc, requested_model=CURRENT, requested_effort="high", astra_task_authorization=GRANT)
        self.assertNotIn("invocation", wrong_grant)
        max_args = dict(requested_model=CURRENT, requested_effort="max",
                        preference_deviation_reason="exact older Max choice")
        self.assertNotIn("invocation", self.resolve(desc, **max_args))
        self.assertEqual(self.resolve(desc, **max_args, user_approved_max=True)["invocation"]["model"], CURRENT)
        other_effort = self.describe({CURRENT: ["high"], NEXT: ["max"]})
        self.assertEqual(self.resolve(other_effort)["invocation"]["model"], CURRENT)
        self.source({BASE: CURRENT, CURRENT: NEXT})
        admitted = self.describe(reports, model_version="latest")
        self.assertEqual(self.resolve(admitted)["invocation"]["model"], NEXT)
        # An older supplier may know a model globally but lack the route's
        # authored successor binding. It still is not a latest-compatible default.
        self._unobserved_legacy_fixture({})
        self.source({})
        legacy = self.describe({BASE: ["high"], CURRENT: ["high"]})
        self.assertEqual(legacy["defaultSelectionDiagnostic"]["observedModel"], CURRENT)
        self.assertIsNone(legacy["defaultInvocation"])
        self.assertEqual(self.resolve(legacy, requested_model=BASE, requested_effort="high",
                                      astra_task_authorization=GRANT)["invocation"]["model"], BASE)

    def test_adding_successor_edge_keeps_an_observed_predecessor(self):
        self.source({BASE: CURRENT, CURRENT: NEXT})
        for pairs in ({BASE: ["high"]}, {BASE: ["high"], NEXT: ["max"]}):
            with self.subTest(pairs=pairs):
                desc = self.describe(pairs)
                chosen = self.resolve(desc, astra_task_authorization=GRANT)
                self.assertEqual((chosen["status"], chosen.get("resolvedModel")), ("resolved", BASE))

    def test_preserve_configured_intermediate_exact_pin(self):
        self.source({BASE: CURRENT, CURRENT: NEXT})
        role = self.roles / "algorithm-scientist.toml"
        original = role.read_bytes()
        for pin in (BASE, CURRENT):
            with self.subTest(pin=pin):
                replacement = with_exact_role_pin(original, pin)
                role.write_bytes(replacement + b"\n# Preserve literal configuration.\n")
                for pairs in (None, {BASE: ["high"], CURRENT: ["high"], NEXT: ["high"]}):
                    desc = self.describe(pairs)
                    self.assertEqual(desc["configurationProvenance"]["selectedControlSource"], "role-configuration")
                    selected = self.resolve(desc, astra_task_authorization={**GRANT, "model": pin})
                    self.assertEqual(selected["status"], "resolved", selected)
                    self.assertEqual(selected["invocation"]["model"], pin)
                latest = self.describe({pin: ["high"], NEXT: ["high"]}, model_version="latest")
                self.assertEqual(self.resolve(latest, user_approved_launch=True)["invocation"]["model"], pin)
                under = self.resolve(latest, scope={"routingConstraints": {"requiredEffort": "xhigh"}})
                self.assertEqual(under["configurationDiagnostic"]["reason"], "effort-below-floor")
                self.assertNotIn("invocation", under)
                denied = self.resolve(self.describe({NEXT: ["high"]}), user_approved_launch=True)
                self.assertEqual(denied["status"], "denied")
                self.assertNotIn("invocation", denied)

    def test_dispatch_rechecks_role_after_launch_qualification(self):
        self.source({BASE: CURRENT, CURRENT: NEXT})
        desc = self.describe({CURRENT: ["high", "xhigh"]})
        role = self.roles / "algorithm-scientist.toml"
        policy = self.resolver._load_model_launch_policy()
        qualify = policy.qualify_launch

        def drift(*args, **kwargs):
            result = qualify(*args, **kwargs)
            self.assertIsNone(result)
            role.write_bytes(role.read_bytes() + b"\n")
            return result

        with mock.patch.object(self.resolver, "_load_model_launch_policy", return_value=policy), \
                mock.patch.object(policy, "qualify_launch", side_effect=drift):
            result = self.resolve(desc)
        self.assertEqual(result["status"], "denied")
        self.assertEqual(result["configurationDiagnostic"]["stage"], "snapshot-drift")
        self.assertNotIn("invocation", result)

    def test_cli_rechecks_skills_after_loading_context(self):
        self.source({BASE: CURRENT, CURRENT: NEXT})
        self._unobserved_cli()
        script = self.root / "scripts/resolve-agents-mode.py"
        skill = self.root / "src.codex/skills/analyst/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("Original guidance", encoding="utf-8")
        argv = [str(script), "--repo-root", str(self.root), "--provider", "codex",
                "--host-controls", "explicit", "--json", "--ordinary-native-action", "resolve",
                "--role", "analyst", "--task-class", "exploration", "--approved-scope-json",
                '{"readOnly":true}', "--caller-rationale", "Offline fixture."]

        def check(flags, name, effect):
            output = io.StringIO()
            with mock.patch.object(self.resolver, "__file__", str(script)), mock.patch.object(sys, "argv", argv + flags), \
                    mock.patch.object(self.resolver, name, side_effect=effect) as read, \
                    mock.patch.object(sys, "stdout", output):
                self.assertEqual(self.resolver.main(), 0)
            read.assert_called_once()
            result = json.loads(output.getvalue())
            self.assertEqual(result["configurationDiagnostic"]["stage"], "snapshot-drift")
            self.assertNotIn("invocation", result)

        def change_profession():
            skill.write_text("Modified guidance", encoding="utf-8")
            return []

        check(["--worker-skill-id", "offline"], "_read_skill_catalog_stdin", change_profession)
        context = self.root / "src.codex/skills/bug-hunting/SKILL.md"
        context.parent.mkdir()
        context.write_text("Original context", encoding="utf-8")
        attach = self.resolver._apply_native_task_action

        def change_context(*args):
            snapshot = attach(*args)
            context.write_text("Modified context", encoding="utf-8")
            return snapshot

        check(["--task-action", "diagnose-defect"], "_apply_native_task_action", change_context)

    def test_resolve_does_not_load_a_distinct_companion_snapshot(self):
        self.source({BASE: CURRENT, CURRENT: NEXT})
        desc = self.describe({NEXT: ["high"]})
        grant = {**GRANT, "model": NEXT}
        accepted = self.resolve(desc, astra_task_authorization=grant)
        self.assertEqual(accepted["invocation"]["model"], NEXT)
        original_loader = self.resolver._load_model_launch_policy
        original_snapshot = self.resolver._native_snapshot
        selected_path = original_loader()._selected_file_snapshot[0]

        def alternate(path):
            payload, snapshot = original_snapshot(path)
            if snapshot[0] == selected_path:
                snapshot = (self.root / "other-policy.py", snapshot[1], snapshot[2])
            return payload, snapshot

        def reload_with_distinct_snapshot(*args, **kwargs):
            # Snapshot data only: retain the original physical file and bytes.
            with mock.patch.object(self.resolver, "_native_snapshot", side_effect=alternate):
                return original_loader(*args, **kwargs)

        with mock.patch.object(self.resolver, "_load_model_launch_policy", side_effect=reload_with_distinct_snapshot):
            with mock.patch.object(self.resolver, "exec", wraps=exec, create=True) as execute:
                rejected = self.resolve(desc, astra_task_authorization=grant)
        self.assertEqual(rejected["status"], "denied", rejected["status"])
        self.assertEqual(rejected["configurationDiagnostic"]["reason"], "selected-companion-unavailable")
        execute.assert_not_called()

    def _unobserved_legacy_fixture(self, field):
        profile = self.policy["profiles"]["astra-high"]
        profile["codexModel"] = BASE
        role = self.roles / "algorithm-scientist.toml"
        template = with_exact_role_pin(role.read_bytes(), BASE)
        role.write_bytes(template)
        self.manifest["roles"]["algorithm-scientist"]["sha256"] = hashlib.sha256(template).hexdigest()
        self.policy["codexUnobservedPreferences"] = field
        self.source({BASE: CURRENT, CURRENT: NEXT})
        return role

    def test_declared_unobserved_preference_is_advisory_only(self):
        self._unobserved_legacy_fixture({"astra-high": CURRENT})
        description = self.describe()
        self.assertEqual((description["defaultModel"], description["defaultEffort"]), (None, "high"))
        self.assertIsNone(description["defaultInvocation"])
        self.assertEqual(description["unobservedPreference"], {
            "profile": "astra-high", "model": CURRENT, "effort": "high", "hostCapability": "capability-unknown",
        })
        option = next(o for o in description["options"] if o["profile"] == "astra-high")
        self.assertEqual((option["model"], option["hostCapability"]), (BASE, "capability-unknown"))
        self.assertIn("not a fallback", description["decisionGuidance"])
        for request in ({}, {"requested_model": CURRENT, "requested_effort": "high"}):
            with self.subTest(request=request):
                decision = self.resolve(description, user_approved_launch=True, **request)
                self.assertEqual(decision["status"], "denied", decision)
                self.assertNotIn("invocation", decision)
                self.assertEqual(decision["configurationDiagnostic"]["reason"], "unobserved-preference-only")
        legacy = self.resolve(description, requested_model=BASE, requested_effort="high",
                              astra_task_authorization=GRANT)
        self.assertEqual(legacy["invocation"]["model"], BASE)
        self.assertEqual(legacy["hostCapability"], "capability-unknown")

    def test_declared_unobserved_preference_does_not_change_known_pairs_or_literal_pins(self):
        role = self._unobserved_legacy_fixture({"astra-high": CURRENT})
        for pairs, expected in (({BASE: ["high"]}, BASE),
                                ({BASE: ["high"], CURRENT: ["high"]}, CURRENT),
                                ({CURRENT: ["high"]}, CURRENT),
                                ({BASE: ["high"], NEXT: ["high"]}, NEXT)):
            with self.subTest(pairs=pairs):
                desc = self.describe(pairs)
                self.assertEqual(desc["defaultModel"], expected)
                self.assertEqual(desc["defaultInvocation"]["model"], expected)
                self.assertNotIn("unobservedPreference", desc)
                preferences = self.policy.pop("codexUnobservedPreferences")
                self.source({BASE: CURRENT, CURRENT: NEXT})
                self.assertEqual(dict(desc), dict(self.describe(pairs)))
                self.policy["codexUnobservedPreferences"] = preferences
                self.source({BASE: CURRENT, CURRENT: NEXT})
        self.assertEqual(self.describe({})["status"], "denied")
        flat = self.resolver.describe_ordinary_native_role_options(
            "algorithm-scientist", "critical-design",
            {"explicitModelControl": True, "explicitReasoningEffortControl": True,
             "reportedModels": [BASE, CURRENT], "reportedEfforts": ["high"]},
            repo_root=self.root,
        )
        self.assertIsNone(flat["defaultModel"])
        self.assertNotIn("unobservedPreference", flat)
        carrier = self.roles / "default.toml"
        original = carrier.read_bytes()
        carrier.write_bytes(f'model = "{BASE}"\nmodel_reasoning_effort = "high"\n'.encode() + original)
        carrier_description = self.describe()
        self.assertEqual(carrier_description["defaultModel"], BASE)
        self.assertNotIn("unobservedPreference", carrier_description)
        self.assertEqual(self.resolve(carrier_description, astra_task_authorization=GRANT)["invocation"]["model"], BASE)
        carrier.write_bytes(original)
        role.write_bytes(role.read_bytes() + b"\n# Synthetic literal role pin.\n")
        for pairs in (None, {BASE: ["high"], CURRENT: ["high"]}):
            desc = self.describe(pairs)
            self.assertEqual(desc["defaultModel"], BASE)
            self.assertEqual(desc["configurationProvenance"]["selectedControlSource"], "role-configuration")
            admitted = self.resolve(desc, astra_task_authorization=GRANT)
            self.assertEqual(admitted["invocation"]["model"], BASE)
        denied = self.resolve(self.describe({CURRENT: ["high"]}), user_approved_launch=True)
        self.assertEqual(denied["status"], "denied")
        self.assertNotIn("invocation", denied)

    def test_malformed_declared_unobserved_preference_is_not_ignored(self):
        for field in (None, [], {"not-a-profile": CURRENT}, {"astra-high": ["other"]},
                      {"astra-high": BASE}, {"astra-high": "gpt-6.2-sol"},
                      {"astra-high": "gpt-99-astra"}):
            with self.subTest(field=field):
                self._unobserved_legacy_fixture(field)
                try:
                    policy, _ = self.resolver.load_role_policy(self.root)
                except ValueError as exc:
                    self.fail(f"Generic policy readers must not interpret native preference: {exc}")
                self.assertEqual(policy["codexUnobservedPreferences"], field)
                desc = self.describe({BASE: ["high"], CURRENT: ["high"]})
                self.assertEqual(desc["status"], "denied", desc.get("status"))
                self.assertEqual(desc["configurationDiagnostic"]["reason"], "invalid-unobserved-model-preference")
                self.assertNotIn("invocation", desc)
        self._unobserved_legacy_fixture({"astra-high": CURRENT})
        self.policy["effortOrder"].insert(0, "low")
        self.policy["profiles"]["astra-high"]["effort"] = "low"
        self.source({BASE: CURRENT, CURRENT: NEXT})
        forbidden = self.describe()
        self.assertEqual(forbidden["status"], "denied")
        self.assertEqual(forbidden["configurationDiagnostic"]["reason"], "invalid-unobserved-model-preference")

    def _unobserved_cli(self):
        for member in ("scripts/resolve-agents-mode.py", "scripts/model_routing/launch_policy.py"):
            target = self.root / member
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT / member).read_bytes())

        script = self.root / "scripts/resolve-agents-mode.py"
        quick = [sys.executable, "-I", "-B", "-S", str(script), "--repo-root", str(self.root),
                 "--provider", "codex", "--host-controls", "explicit", "--json"]

        def call(flags, input_data=None):
            state = subprocess.run([*quick, *flags], cwd=self.root, input=input_data, text=True,
                                   encoding="utf-8", capture_output=True, timeout=10, check=True)
            return json.loads(state.stdout)
        return call

    def test_model_list_resolution_keeps_unavailable_profile_diagnostic(self):
        self.source({BASE: CURRENT, CURRENT: NEXT})
        call = self._unobserved_cli()
        flags = ["--ordinary-native-action", "resolve", "--task-class", "critical-design",
                 "--role", "algorithm-scientist", "--host-model-list-json", "-",
                 "--caller-rationale", "Offline only.", "--approved-scope-json", '{"read":true}',
                 "--astra-task-authorization-json", json.dumps({**GRANT, "model": NEXT})]

        def resolve(model):
            row = {"model": model, "hidden": False, "supportedReasoningEfforts": [{"reasoningEffort": "high"}]}
            return call(flags, json.dumps({"pages": [{"requestCursor": None,
                                                     "result": {"data": [row], "nextCursor": None}}]}))

        denied = resolve(LATER)  # Visible successor outside the admitted chain.
        self.assertEqual((denied["status"], denied["fallback"]), ("denied", "none"))
        self.assertNotIn("invocation", denied)
        self.assertEqual(denied.get("configurationDiagnostic"),
                         {"stage": "host-profile-discovery", "reason": "newer-model-not-admitted",
                          "observedModel": LATER, "effort": "high"})
        self.assertEqual((denied["role"], denied["taskClass"]), ("algorithm-scientist", "critical-design"))
        resolved = resolve(NEXT)
        self.assertEqual((resolved["status"], resolved["invocation"]["model"], resolved["hostCapability"]),
                         ("resolved", NEXT, "reported"))

    def _stock_plan_checkpoint(self):
        self.source({BASE: CURRENT, CURRENT: NEXT})
        call = self._unobserved_cli()
        facts = {"checkpoint": "plan", "artifactSha256": "a" * 64,
                 "risks": ["cross-owner"], "materialDissent": False}
        flags = ["--ordinary-native-action", "resolve", "--critical-checkpoint-json", json.dumps(facts),
                 "--caller-rationale", "Offline fixture.", "--approved-scope-json", '{"readOnly":true}',
                 "--user-approved-launch"]
        row = {"model": NEXT, "supportedReasoningEfforts": [{"reasoningEffort": "high"}]}
        catalog = {"pages": [{"requestCursor": None, "result": {"data": [row], "nextCursor": None}}]}
        return call, flags, catalog

    def test_stock_checkpoint_does_not_promote_an_unobserved_profile_to_an_explicit_choice(self):
        call, flags, catalog = self._stock_plan_checkpoint()
        self.assertNotIn("invocation", call(flags).keys())
        observed = call([*flags, "--host-model-list-json", "-"], json.dumps(catalog))
        self.assertEqual((observed["invocation"]["model"], observed["hostCapability"]), (NEXT, "reported"))
        catalog["pages"][0]["result"]["data"].append(
            {"model": LATER, "supportedReasoningEfforts": [{"reasoningEffort": "high"}]})
        pending = call([*flags, "--host-model-list-json", "-"], json.dumps(catalog))
        self.assertNotIn("invocation", pending)
        self.assertEqual(pending["configurationDiagnostic"]["reason"], "newer-model-not-admitted")

    def test_cli_rechecks_model_list_after_waiting_for_worker_skills(self):
        call, flags, catalog = self._stock_plan_checkpoint()
        capture = self.root / "models.json"
        flags += ["--host-model-list-json", str(capture), "--worker-skill-id", "optional"]
        script = self.root / "scripts/resolve-agents-mode.py"
        argv = [str(script), "--repo-root", str(self.root), "--provider", "codex",
                "--host-controls", "explicit", "--json", *flags]

        def read_skills():
            if change == "withdraw":
                capture.write_text('{"pages":[{"requestCursor":null,"result":{"data":[],"nextCursor":null}}]}',
                                   encoding="utf-8")
            elif change == "replace":
                replacement = self.root / "replacement.json"
                shutil.copy2(capture, replacement)
                replacement.replace(capture)
            else:
                capture.rename(self.root / "moved.json")
            return []

        for change in ("withdraw", "replace", "move"):
            capture.write_text(json.dumps(catalog), encoding="utf-8")
            output = io.StringIO()
            with self.subTest(change=change), mock.patch.object(self.resolver, "__file__", str(script)), \
                    mock.patch.object(sys, "argv", argv), mock.patch.object(sys, "stdout", output), \
                    mock.patch.object(self.resolver, "_read_skill_catalog_stdin", side_effect=read_skills) as read:
                self.assertEqual(self.resolver.main(), 0)
                read.assert_called_once()
                result = json.loads(output.getvalue())
                self.assertEqual((result["status"], result["fallback"]), ("denied", "none"))
                self.assertEqual(result["configurationDiagnostic"]["stage"], "snapshot-drift")
                self.assertNotIn("invocation", result)

        capture.write_text(json.dumps(catalog), encoding="utf-8")
        self.assertEqual(call(flags, "[]")["invocation"]["model"], NEXT)

    @unittest.skipUnless(os.environ.get("ORCHE_TEST_DISPATCHER"), "requires the source-built native dispatcher")
    def test_route_preview_binds_critical_checkpoint_to_the_selected_profile(self):
        binary = Path(os.environ["ORCHE_TEST_DISPATCHER"])
        self.assertTrue(binary.is_absolute() and binary.is_file())
        call, flags, catalog = self._stock_plan_checkpoint()
        route = call([*flags, "--host-model-list-json", "-"], json.dumps(catalog))
        checkpoint = route["criticalCheckpoint"]

        def preview(*options, record=None, **changes):
            if record is None:
                record = route
            return subprocess.run([binary, "preview-route", "inspection", record["taskClass"], record["role"], *options],
                                  input=json.dumps({**record, **changes}), capture_output=True, text=True, timeout=10)

        run = preview()
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        self.assertEqual(json.loads(run.stdout)["model"], NEXT)
        self.assertNotIn("artifactSha256", run.stdout)
        self.assertNotIn(checkpoint["artifactSha256"], run.stdout)
        flag = "--expected-checkpoint-json"
        expected = {"checkpoint": "plan", "artifactSha256": "a" * 64, "requestedProfile": "astra-high"}
        original = json.dumps(expected)
        checked = preview(flag, original)
        self.assertEqual((checked.returncode, checked.stdout, checked.stderr), (0, run.stdout, ""))

        def refused(reason, *options, **changes):
            result = preview(*options, **changes)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (2, "", reason + "\n"))

        # A replacement can be internally consistent or remove the checkpoint altogether.
        replaced = dict(checkpoint, artifactSha256="b" * 64, key="plan:" + "b" * 64)
        self.assertEqual(preview(criticalCheckpoint=replaced).returncode, 0)
        refused("checkpoint-mismatch", flag, original, criticalCheckpoint=replaced)
        refused("checkpoint-mismatch", flag, original,
                record={k: v for k, v in route.items() if k != "criticalCheckpoint"})
        for changed in (dict(expected, checkpoint="audit"), dict(expected, requestedProfile="astra-xhigh")):
            refused("checkpoint-mismatch", flag, json.dumps(changed))
        for invalid in (json.dumps(list(expected.values())), json.dumps(dict(expected, extra=True)),
                        '{"checkpoint":"audit",' + original[1:]):
            refused("invalid-checkpoint-selection", flag, invalid)
        refused("invalid-checkpoint-selection", flag, original, flag, original)
        refused("invalid-checkpoint-selection", flag)
        skill = ("--worker-skill-selection-json", '{"id":"id","source":"source","required":true}')
        refused("required-skill-mismatch", flag, original, *skill)
        refused("required-skill-mismatch", *skill, flag, original)
        # A matching profile and digest cannot turn an independent check into authorship.
        self.assertEqual(checkpoint["assignment"], "independent-review")
        for changed in (dict(checkpoint, assignment="producer"), dict(checkpoint, formulationKind="algorithm"),
                        dict(checkpoint, formulationKind=None),
                        {k: v for k, v in checkpoint.items() if k != "assignment"}):
            refused("invalid-resolution", flag, original, criticalCheckpoint=changed)
        # A review needs actual grounds, even when its stage, digest and role agree.
        for field in ("risks", "materialDissent", "complexityFactors"):
            refused("invalid-resolution", flag, original,
                    criticalCheckpoint={k: v for k, v in checkpoint.items() if k != field})
        for risks in ([], ["broad-surface"], ["unknown"], ["cross-owner", "cross-owner"]):
            refused("invalid-resolution", flag, original, criticalCheckpoint=dict(checkpoint, risks=risks))
        # Matching the outer selection is insufficient if the stage forbids that binding.
        for binding in ({"role": "analyst"}, {"taskClass": "review"}):
            rebound = dict(route, **binding, criticalCheckpoint=dict(checkpoint, **binding))
            refused("invalid-resolution", flag, original, record=rebound)
        for changes, reason in (
            ({"criticalCheckpoint": dict(checkpoint, artifactSha256="b" * 64)}, "invalid-resolution"),
            ({"criticalCheckpoint": dict(checkpoint, checkpoint="delivery")}, "invalid-resolution"),
            ({"criticalCheckpoint": dict(checkpoint, artifactSha256="A" * 64, key="plan:" + "A" * 64)},
             "invalid-resolution"),
            ({"criticalCheckpoint": {k: v for k, v in checkpoint.items() if k != "key"}}, "invalid-resolution"),
            ({"criticalCheckpoint": dict(checkpoint, taskClass="review")}, "task-binding-changed"),
            ({"criticalCheckpoint": dict(checkpoint, role="analyst")}, "task-binding-changed"),
            ({"criticalCheckpoint": dict(checkpoint, requestedProfile="astra-xhigh")}, "profile-mismatch"),
            ({"criticalCheckpoint": None}, "invalid-resolution"),
            ({"requestedModel": None, "requestedEffort": None}, "request-mismatch"),
        ):
            with self.subTest(changes=changes):
                run = preview(**changes)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (2, "", reason + "\n"))

        index = flags.index("--critical-checkpoint-json") + 1
        facts = json.loads(flags[index])
        catalog["pages"][0]["result"]["data"][0]["supportedReasoningEfforts"].append({"reasoningEffort": "xhigh"})
        for escalation in ({"materialDissent": True}, {"complexityFactors": ["coupled-contracts"]}):
            refused("profile-mismatch", flag, original, criticalCheckpoint=dict(checkpoint, **escalation))
            flags[index] = json.dumps(dict(facts, **escalation))
            escalated = call([*flags, "--host-model-list-json", "-"], json.dumps(catalog))
            high = json.dumps(dict(expected, requestedProfile="astra-xhigh"))
            self.assertEqual(preview(flag, high, record=escalated).returncode, 0)
            refused("profile-mismatch", flag, high, record=escalated,
                    criticalCheckpoint=dict(checkpoint, requestedProfile="astra-xhigh"))
            for factors in (["unknown"], ["coupled-contracts", "coupled-contracts"]):
                refused("invalid-resolution", flag, high, record=escalated,
                        criticalCheckpoint=dict(escalated["criticalCheckpoint"], complexityFactors=factors))
        for stage in ("diagnosis", "delivery", "audit"):
            risks = ["cross-owner", "broad-surface"] if stage == "audit" else facts["risks"]
            flags[index] = json.dumps(dict(facts, checkpoint=stage, risks=risks))
            review = call([*flags, "--host-model-list-json", "-"], json.dumps(catalog))
            self.assertEqual(preview(flag, json.dumps(dict(expected, checkpoint=stage)), record=review).returncode, 0)

        # Both producer roles are legitimate, but swapping their formulation kinds is not.
        original = json.dumps(dict(expected, checkpoint="formulation"))
        for kind, role, other in (("algorithm", "algorithm-scientist", "mathematical-physical-model"),
                                  ("mathematical-physical-model", "computational-scientist", "algorithm")):
            flags[index] = json.dumps(dict(facts, checkpoint="formulation", formulationKind=kind))
            producer = call([*flags, "--host-model-list-json", "-"], json.dumps(catalog))
            checkpoint = producer["criticalCheckpoint"]
            self.assertEqual((producer["role"], checkpoint["assignment"]), (role, "producer"))
            self.assertEqual(preview(flag, original, record=producer).returncode, 0)
            self.assertEqual(preview(flag, original, record=producer,
                                     criticalCheckpoint=dict(checkpoint, risks=[])).returncode, 0)
            for changed in (dict(checkpoint, materialDissent=True),
                            dict(checkpoint, assignment="independent-review"), dict(checkpoint, formulationKind="other"),
                            dict(checkpoint, formulationKind=other),
                            {k: v for k, v in checkpoint.items() if k != "formulationKind"}):
                refused("invalid-resolution", flag, original, record=producer, criticalCheckpoint=changed)

    def test_unobserved_preference_blocks_implicit_critical_selection_in_cli(self):
        self._unobserved_legacy_fixture({"astra-high": CURRENT})
        call = self._unobserved_cli()
        critical = {"checkpoint": "formulation", "formulationKind": "algorithm", "artifactSha256": "a" * 64,
                    "risks": [], "materialDissent": False}
        cert = ["--ordinary-native-action", "resolve", "--critical-checkpoint-json", json.dumps(critical),
                "--caller-rationale", "Offline fixture only.", "--approved-scope-json", '{"read":true}',
                "--user-approved-launch"]

        display = call(["--ordinary-native-action", "describe", "--task-class", "critical-design",
                        "--role", "algorithm-scientist"])
        self.assertEqual(display["unobservedPreference"]["model"], CURRENT)
        denied = call(cert)
        self.assertEqual(denied["status"], "denied", denied.get("status"))
        self.assertEqual(denied["configurationDiagnostic"]["reason"], "unobserved-preference-only")
        self.assertNotIn("invocation", denied)
        catalog = {"pages": [{"requestCursor": None, "result": {"data": [
            {"model": CURRENT, "supportedReasoningEfforts": [{"reasoningEffort": "high"}]}
        ], "nextCursor": None}}]}
        held = call([*cert, "--model-version", "latest"])
        self.assertEqual(held["configurationDiagnostic"]["reason"], "exact-model-efforts-required")
        self.assertNotIn("invocation", held)
        resolved = call([*cert, "--model-version", "latest", "--host-model-list-json", "-"], json.dumps(catalog))
        self.assertEqual((resolved["status"], resolved["invocation"]["model"], resolved["hostCapability"]),
                         ("resolved", CURRENT, "reported"))

    def test_unobserved_preference_blocks_nonfactory_checkpoint_fallback_in_cli(self):
        self._unobserved_legacy_fixture({"astra-high": CURRENT})
        call = self._unobserved_cli()
        approval_args = ["--caller-rationale", "Offline fixture only.", "--approved-scope-json", '{"read":true}']
        for checkpoint, task in (("diagnosis", "review"), ("plan", "critical-design")):
            with self.subTest(checkpoint=checkpoint):
                facts = {"checkpoint": checkpoint, "artifactSha256": "a" * 64,
                         "risks": ["cross-owner"], "materialDissent": False}
                request = ["--critical-checkpoint-json", json.dumps(facts)]
                older_grant = json.dumps({**GRANT, "taskClass": task})
                unobserved = call(["--ordinary-native-action", "resolve", *request, *approval_args,
                                   "--astra-task-authorization-json", older_grant])
                self.assertEqual(unobserved["status"], "denied", unobserved.get("status"))
                self.assertEqual(unobserved["configurationDiagnostic"]["reason"], "unobserved-preference-only")
                self.assertNotIn("invocation", unobserved)
                display = call(["--ordinary-native-action", "describe", *request])
                self.assertEqual(display["defaultProfile"], "frontier-xhigh")
                self.assertIsNone(display["defaultInvocation"])
                self.assertEqual(display["unobservedPreference"], {
                    "profile": "astra-high", "model": CURRENT, "effort": "high", "hostCapability": "capability-unknown",
                })
                eligible = next(row for row in display["options"] if row["profile"] == "astra-high")
                self.assertEqual(eligible["model"], BASE)

                for model, grant in ((BASE, older_grant), (CURRENT, json.dumps({**GRANT, "taskClass": task, "model": CURRENT}))):
                    catalog = {"pages": [{"requestCursor": None, "result": {"data": [
                        {"model": model, "supportedReasoningEfforts": [{"reasoningEffort": "high"}]}
                    ], "nextCursor": None}}]}
                    resolved = call(["--ordinary-native-action", "resolve", *request, *approval_args,
                                     "--astra-task-authorization-json", grant, "--host-model-list-json", "-"],
                                    json.dumps(catalog))
                    self.assertEqual((resolved["status"], resolved["invocation"]["model"], resolved["hostCapability"]),
                                     ("resolved", model, "reported"))

        deliberate_old = call(["--ordinary-native-action", "resolve", "--role", "architecture-reviewer",
            "--task-class", "review", "--requested-model", BASE, "--requested-effort", "high",
            "--preference-deviation-reason", "Deliberate exact older selection.", *approval_args,
            "--astra-task-authorization-json", json.dumps({**GRANT, "taskClass": "review"})])
        self.assertEqual((deliberate_old["status"], deliberate_old["invocation"]["model"]),
                         ("resolved", BASE))

    def test_current_stock_anchor_cannot_declare_itself_unobserved_successor(self):
        self.policy["codexUnobservedPreferences"] = {"astra-high": CURRENT}
        self.source({BASE: CURRENT})
        desc = self.describe({CURRENT: ["high"]})
        self.assertEqual(desc["status"], "denied")
        self.assertEqual(desc["configurationDiagnostic"]["reason"], "invalid-unobserved-model-preference")

    def test_reject_ambiguous_or_non_successor_policy_edges(self):
        for edges in (
            {BASE: CURRENT, CURRENT: BASE},
            {BASE: CURRENT, "gpt-6.1-astra": NEXT},
            {BASE: NEXT, CURRENT: LATER},
            {BASE: NEXT, CURRENT: NEXT},
            {BASE: "gpt-6.4-sol"},
        ):
            with self.subTest(edges=edges):
                self.source(edges)
                r = self.describe({BASE: ["high"], CURRENT: ["high"], NEXT: ["high"]})
                self.assertEqual(r["status"], "denied")
                self.assertNotIn("invocation", r)

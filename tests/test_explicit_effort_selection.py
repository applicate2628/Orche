from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from _native_role_fixture import with_exact_role_pin
from scripts import production_installer as installer

ROOT = Path(__file__).resolve().parents[1]
SOURCE_SKILLS = ROOT / "src.codex" / "skills"
spec = importlib.util.spec_from_file_location("explicit_effort_resolver", ROOT / "scripts/resolve-agents-mode.py")
resolver = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = resolver
spec.loader.exec_module(resolver)
HOST = {"explicitModelControl": True, "explicitReasoningEffortControl": True}
SCOPE = {"read": True}
CHOICE_REASON = "Compare the requested profile on this bounded, independently checked task."


class ExplicitSelectionTests(unittest.TestCase):
    def describe(self, role="qa-engineer", task="review", host=HOST):
        result = resolver.describe_ordinary_native_role_options(role, task, host, repo_root=ROOT)
        self.assertEqual(result["status"], "available", result)
        return result

    def select(self, desc, model=None, effort=None, rationale="routine", **kwargs):
        return resolver.resolve_ordinary_native_dispatch(desc, requested_model=model,
            requested_effort=effort, caller_rationale=rationale, approved_execution_scope=SCOPE, **kwargs)

    def test_exact_prior_pair_requires_unmodified_pair_and_tree(self):
        fixture = ROOT / "tests/fixtures/native-luna-policy-priors/ordinary-escalation-previous"
        with tempfile.TemporaryDirectory() as directory:
            installed, current = (Path(directory) / name for name in ("installed", "current"))
            installed.mkdir()
            (current / "shared").mkdir(parents=True)
            (current / "retained").write_bytes(b"same unrelated content")
            names = ("role-routing-policy.v1.json", "orchestrarium-role-manifest.json")
            (current / "shared" / names[0]).write_bytes((ROOT / "shared" / names[0]).read_bytes())
            (current / "shared" / names[1]).write_bytes((ROOT / "src.codex/agents" / names[1]).read_bytes())
            stage = SimpleNamespace(path=current, digest=installer._tree_sha256(current, ignore_runtime_cache=True))
            with self.subTest(installed="empty"):
                self.assertEqual(installer._exact_stock_native_role_contract_prior_pair(installed, stage), ())
            (installed / "shared").mkdir()
            (installed / "retained").write_bytes(b"same unrelated content")
            (installed / "shared" / names[0]).write_bytes((fixture / names[0]).read_bytes())
            with self.subTest(installed="incomplete pair"):
                self.assertEqual(installer._exact_stock_native_role_contract_prior_pair(installed, stage), ())
            (installed / "shared" / names[1]).write_bytes((fixture / names[1]).read_bytes())
            expected = installer._STOCK_NATIVE_ROLE_CONTRACT_PRIOR_PAIRS[-2]
            self.assertEqual(installer._exact_stock_native_role_contract_prior_pair(installed, stage), expected)
            (installed / "shared" / names[0]).write_bytes((fixture / names[0]).read_bytes() + b" ")
            self.assertEqual(installer._exact_stock_native_role_contract_prior_pair(installed, stage), ())
            (installed / "shared" / names[0]).write_bytes((fixture / names[0]).read_bytes())
            (installed / "retained").write_bytes(b"custom unrelated content")
            self.assertEqual(installer._exact_stock_native_role_contract_prior_pair(installed, stage), ())

    def test_admitted_ordinary_escalations_are_explicit_and_do_not_fallback(self):
        policy = json.loads((ROOT / "shared/role-routing-policy.v1.json").read_text())
        roles = {**policy["roles"], **policy["skillOnlyRoles"]}
        for task, names in policy["taskRoleEligibility"].items():
            admissible = set(policy["taskClasses"][task].get("admissibleProfiles", ()))
            for role in names:
                if role in ("mechanical-scout", "mechanical-worker"):
                    continue
                allowed = set(roles[role]["allowedProfiles"]) & admissible
                if not any(p.startswith("terra-6.1-") for p in allowed):
                    continue
                description = self.describe(role, task)
                for profile in ("frontier-high", "frontier-xhigh"):
                    if profile not in admissible:
                        continue
                    self.assertIn(profile, allowed, (role, task))
                    effort = policy["profiles"][profile]["effort"]
                    result = self.select(description, "gpt-6.2-sol", effort,
                                         preference_deviation_reason=CHOICE_REASON)
                    self.assertEqual((result["status"], result["resolvedModel"], result["resolvedEffort"], result["fallback"]),
                                     ("resolved", "gpt-6.2-sol", effort, "none"), (role, task, result))
                    self.assertEqual(result["invocation"]["mode"], "generic-explicit-profile")
                if "luna-high" in allowed:
                    self.assertIn("terra-6.1-high", allowed, (role, task))
                    for profile in ("terra-6.1-medium", "terra-6.1-high"):
                        if profile not in allowed:
                            continue
                        result = self.select(description, "gpt-6.1-terra", policy["profiles"][profile]["effort"],
                                             preference_deviation_reason=CHOICE_REASON)
                        self.assertEqual((result["status"], result["fallback"]), ("resolved", "none"), (role, task, result))
        desc = self.describe("backend-engineer", "engineering")
        for model, effort in (("gpt-6-astra", "high"), ("gpt-6.1-sol", "high"),
                              ("gpt-6.2-astra", "high"), ("gpt-6.1-terra", "max"),
                              ("gpt-unknown", "high")):
            result = self.select(desc, model, effort, preference_deviation_reason=CHOICE_REASON)
            self.assertEqual((result["status"], result["fallback"]), ("denied", "none"))
        for task, role in (("mechanical-read", "mechanical-scout"), ("mechanical", "mechanical-worker")):
            decision = resolver.resolve_role_dispatch(task, role, "disabled", repo_root=ROOT)
            self.assertEqual((decision["status"], decision["fallback"]), ("unavailable", "none"))
        ordinary = self.describe("backend-engineer", "engineering")
        self.assertEqual(self.select(ordinary, "gpt-6.1-terra", "high",
                                    preference_deviation_reason=CHOICE_REASON)["status"], "resolved")

    def test_exact_host_astra_preference_is_effort_specific_not_a_new_grant(self):
        old, new = "gpt-6.2-astra", "gpt-6.3-astra"
        host = {**HOST, "reportedModelEfforts": {new: ["high", "max"], old: ["high", "xhigh"]}}
        desc = self.describe("computational-scientist", "critical-design", host)
        self.assertEqual(desc["defaultModel"], new)
        self.assertEqual(desc["defaultInvocation"]["model"], new)
        self.assertEqual([(o["model"], o["effort"]) for o in desc["options"]],
                         [(new, "high"), (old, "xhigh"), (new, "max")])
        rows = {row["model"]: row for row in desc["modelCatalog"]}
        self.assertEqual(set(rows[new]["benchmarkByProfile"]), {"astra-high", "astra-max"})
        self.assertEqual(set(rows[old]["benchmarkByProfile"]), {"astra-xhigh"})
        self.assertIn("terminal", rows[new]["benchmarkByProfile"]["astra-high"]["taskScores"])
        grant = {"taskClass": "critical-design", "scope": "verify mesh", "approvalReference": "user-task"}
        plain = self.select(desc)
        self.assertEqual(plain["resolvedModel"], new)
        self.assertIsNone(plain["astraTaskAuthorization"])
        carried = self.select(desc, astra_task_authorization=grant)
        self.assertEqual(carried["status"], "denied")
        self.assertNotIn("invocation", carried)
        self.assertEqual(carried["configurationDiagnostic"]["reason"], "astra-task-authorization-mismatch")
        matching_grant = dict(grant, model=new)
        admitted = self.select(desc, astra_task_authorization=matching_grant)
        self.assertEqual(admitted["resolvedModel"], new)
        self.assertEqual(admitted["astraTaskAuthorization"], matching_grant)
        self.assertEqual(self.select(desc, user_approved_launch=True)["resolvedModel"], new)
        reason = {"preference_deviation_reason": CHOICE_REASON}
        self.assertEqual(self.select(desc, old, "xhigh", astra_task_authorization=grant, **reason)["resolvedModel"], old)
        self.assertEqual(self.select(desc, old, "xhigh", **reason)["resolvedModel"], old)
        kwargs = dict(astra_task_authorization=matching_grant, **reason)
        self.assertEqual(self.select(desc, new, "max", **kwargs)["status"], "denied")
        self.assertEqual(self.select(desc, new, "xhigh", user_approved_launch=True, **kwargs)["status"], "denied")
        decision = self.select(desc, new, "max", user_approved_max=True, **kwargs)
        self.assertEqual((decision["resolvedModel"], decision["resolvedEffort"]), (new, "max"))
        self.assertEqual(decision["invocation"]["model"], new)

    def test_astra_compatibility_is_not_a_silent_alias_or_flattened_promotion(self):
        old, new = "gpt-6.2-astra", "gpt-6.3-astra"
        for inventory in ({}, {"reportedModels": [old, new], "reportedEfforts": ["high", "max"]}):
            with self.subTest(inventory=inventory):
                desc = resolver.describe_ordinary_native_role_options(
                    "computational-scientist", "critical-design", {**HOST, **inventory}, repo_root=ROOT)
                grant = {"model": new, "taskClass": "critical-design", "scope": "fixture", "approvalReference": "prior"}
                for approval in ({"user_approved_launch": True}, {"astra_task_authorization": grant}):
                    decision = self.select(desc, **approval)
                    self.assertNotIn("invocation", decision.keys())
                self.assertIsNone(desc.get("defaultInvocation"))
                self.assertNotIn("invocation", self.select(desc, old, "high", user_approved_launch=True).keys())
        desc = self.describe("computational-scientist", "critical-design",
                             {**HOST, "reportedModelEfforts": {old: ["high", "max"]}})
        self.assertEqual(self.select(desc, user_approved_launch=True)["resolvedModel"], old)
        self.assertEqual(self.select(desc, new, "high", user_approved_launch=True)["status"], "denied")
        only_max = self.describe("computational-scientist", "critical-design",
                                 {**HOST, "reportedModelEfforts": {new: ["max"]}})
        self.assertIsNone(only_max["defaultInvocation"])
        self.assertEqual(self.select(only_max, user_approved_launch=True)["status"], "denied")
        self.assertEqual(self.select(only_max, new, "max", user_approved_max=True,
                                     preference_deviation_reason=CHOICE_REASON)["resolvedModel"], new)

    def test_explicit_compatibility_model_needs_the_reported_pair(self):
        old, new = "gpt-6.2-astra", "gpt-6.3-astra"
        host = {**HOST, "reportedModelEfforts": {old: ["high"], new: ["high", "max"]}}
        desc = self.describe("algorithm-scientist", "critical-design", host)
        self.assertEqual(self.select(desc, user_approved_launch=True)["resolvedModel"], new)
        chosen = self.select(desc, old, "high", preference_deviation_reason=CHOICE_REASON)
        self.assertEqual(chosen["resolvedModel"], old)
        self.assertEqual(chosen["invocation"]["model"], old)
        self.assertEqual(chosen["preferenceDeviation"]["preferredModel"], new)
        self.assertEqual(self.select(desc, old, "max", user_approved_max=True,
                                     preference_deviation_reason=CHOICE_REASON)["status"], "denied")

    def test_unavailable_host_preference_still_requires_deviation_reason(self):
        for model, effort in (("gpt-6.2-sol", "xhigh"), ("gpt-6.3-astra", "max")):
            host = {**HOST, "reportedModelEfforts": {model: [effort]}}
            desc = self.describe("algorithm-scientist", "critical-design", host)
            self.assertIsNone(desc["defaultInvocation"])
            held = self.select(desc, model, effort, user_approved_max=True)
            self.assertEqual(held["stableId"], "E_ORDINARY_NATIVE_PREFERENCE_DEVIATION_REASON_REQUIRED")
            self.assertNotIn("invocation", held)
            selected = self.select(desc, model, effort, user_approved_max=True, preference_deviation_reason=CHOICE_REASON)
            self.assertEqual(selected["resolvedModel"], model)
            self.assertEqual(selected["preferenceDeviation"]["reason"], CHOICE_REASON)

    def test_astra_upgrade_does_not_admit_an_unrecognized_family_alias(self):
        policy = json.loads((ROOT / "shared/role-routing-policy.v1.json").read_bytes())
        for alternate in ("gpt-6.2-sol", "unlisted-astra"):
            policy["codexModelUpgrades"]["gpt-6.2-astra"] = alternate
            with self.assertRaisesRegex(ValueError, "E_ROLE_POLICY_INVALID"):
                resolver.load_role_policy(ROOT, source_bytes=json.dumps(policy).encode())

    def test_configured_astra_generation_stays_pinned_or_reports_a_conflict(self):
        old, new = "gpt-6.2-astra", "gpt-6.3-astra"
        role = "computational-scientist"
        with tempfile.TemporaryDirectory() as temporary:
            roles = Path(temporary) / "agents"
            shutil.copytree(ROOT / "src.codex/agents", roles)
            path = roles / (role + ".toml")
            factory = path.read_bytes()
            carrier = roles / "default.toml"
            stock = carrier.read_bytes()

            def discover(models):
                observed = {m: ["high"] for m in models}
                observed["gpt-6.2-sol"] = ["xhigh"]
                return resolver._describe_ordinary_native_role_options_in_layout(
                    role, "critical-design", {**HOST, "reportedModelEfforts": observed},
                    repo_root=ROOT, skills_root=SOURCE_SKILLS,
                    manifest_path=roles / "orchestrarium-role-manifest.json", role_root=roles)

            for pinned, other in ((old, new), (new, old)):
                with self.subTest(pinned=pinned):
                    configured = with_exact_role_pin(factory, pinned)
                    configured += b"\n# Keep the configured model.\n"
                    path.write_bytes(configured)
                    carrier.write_bytes(stock)
                    both = discover([old, new])
                    self.assertEqual(both["defaultInvocation"]["model"], pinned)
                    self.assertEqual(self.select(both, user_approved_launch=True)["resolvedModel"], pinned)
                    override = self.select(both, "gpt-6.2-sol", "xhigh", preference_deviation_reason=CHOICE_REASON)
                    self.assertEqual(override["status"], "denied", override)
                    self.assertEqual(override["configurationDiagnostic"]["reason"], "requested-tuple-overridden")
                    unavailable = self.select(discover([other]), user_approved_launch=True)
                    self.assertEqual(unavailable["status"], "denied")
                    self.assertNotIn("invocation", unavailable)
                    self.assertEqual(path.read_bytes(), configured)

                    carrier.write_bytes(f'model = "{other}"\nmodel_reasoning_effort = "high"\n'.encode() + stock)
                    conflict = discover([old, new])
                    denied = self.select(conflict, user_approved_launch=True)
                    self.assertEqual(denied["configurationDiagnostic"]["stage"], "configured-carrier-conflict")
                    self.assertEqual(denied["configurationDiagnostic"]["reason"], "requested-tuple-overridden")
                    self.assertEqual(conflict["defaultModel"], pinned)
                    self.assertIsNone(conflict["defaultInvocation"])

    def test_legacy_host_lists_do_not_confirm_cross_product(self):
        described = self.describe(host={**HOST,
            "reportedModels": ["gpt-6.1-terra", "gpt-6.2-sol"], "reportedEfforts": ["high", "xhigh"]})
        options = {(row["model"], row["effort"]): row["hostCapability"] for row in described["options"]}
        self.assertEqual(options["gpt-6.1-terra", "xhigh"], "capability-unknown")

    def test_host_exact_pairs_filter_absence_without_authorizing_a_launch(self):
        described = self.describe(host={**HOST, "reportedModelEfforts": {
            "gpt-6.1-terra": ["high"], "gpt-6.2-sol": ["xhigh"], "gpt-6.2-astra": ["high"],
        }})
        options = {(row["model"], row["effort"]): row["hostCapability"] for row in described["options"]}
        self.assertEqual(options["gpt-6.1-terra", "high"], "reported")
        self.assertEqual(options["gpt-6.2-sol", "xhigh"], "reported")
        self.assertNotIn(("gpt-6.1-terra", "xhigh"), options)
        self.assertEqual(self.select(described, "gpt-6.1-terra", "xhigh",
                                     preference_deviation_reason=CHOICE_REASON)["status"], "denied")
        self.assertEqual(options["gpt-6.2-astra", "high"], "reported")
        chosen = self.select(described, "gpt-6.2-astra", "high",
                             preference_deviation_reason=CHOICE_REASON)
        self.assertEqual(chosen["resolvedModel"], "gpt-6.2-astra")
        self.assertEqual(chosen["resolvedEffort"], "high")
        self.assertIsNone(chosen["astraTaskAuthorization"])

    def test_omitted_choice_uses_recommendation_and_partial_pair_is_denied(self):
        desc = self.describe()
        for rationale in ("routine", "complex, select extra high"):
            result = self.select(desc, rationale=rationale)
            self.assertEqual((result["resolvedModel"], result["resolvedEffort"]),
                             (desc["defaultModel"], desc["defaultEffort"]))
            self.assertEqual(result["invocation"]["mode"], "generic-explicit-profile")
            for model, effort in (("gpt-6.1-terra", None), (None, "high")):
                result = self.select(desc, model, effort, rationale)
                self.assertEqual(result["status"], "denied")
        legacy = json.loads(json.dumps(desc))
        self.assertEqual(self.select(legacy)["status"], "denied")
        self.assertEqual(self.select(legacy, "gpt-6.1-terra", "high")["status"], "denied")

    def test_exact_choices_controls_floors_and_approval(self):
        desc = self.describe()
        missing_reason = self.select(desc, "gpt-6.1-terra", "xhigh")
        self.assertEqual(missing_reason["stableId"], "E_ORDINARY_NATIVE_PREFERENCE_DEVIATION_REASON_REQUIRED")
        for effort in ("high", "xhigh"):
            result = self.select(desc, "gpt-6.1-terra", effort,
                                 preference_deviation_reason=CHOICE_REASON)
            self.assertEqual((result["resolvedModel"], result["resolvedEffort"]), ("gpt-6.1-terra", effort))
            self.assertEqual(result["invocation"]["mode"], "generic-explicit-profile")
        self.assertEqual(self.select(desc, "gpt-6.1-terra", "low")["status"], "denied")
        self.assertEqual(self.select(desc, "gpt-6-luna", "medium")["status"], "denied")
        no_controls = self.describe(host={"explicitModelControl": False, "explicitReasoningEffortControl": False})
        self.assertEqual(self.select(no_controls, "gpt-6.1-terra", "high")["stableId"], "E_ORDINARY_NATIVE_CONTROLS_UNAVAILABLE")
        filtered = self.describe(host={**HOST, "reportedModels": ["gpt-6.2-sol"], "reportedEfforts": ["high"]})
        self.assertEqual(self.select(filtered, "gpt-6.1-terra", "high")["status"], "denied")
        ordinary = self.select(desc, "gpt-6.3-astra", "high", preference_deviation_reason=CHOICE_REASON)
        self.assertEqual(ordinary["status"], "resolved", ordinary)
        for model, effort in (("gpt-6.3-astra", "max"), ("gpt-6.1-terra", "max")):
            denied = self.select(desc, model, effort, preference_deviation_reason=CHOICE_REASON)
            self.assertEqual(denied["status"], "denied")
            self.assertEqual(denied["configurationDiagnostic"]["reason"], "individual-launch-approval-required")
            self.assertEqual(self.select(desc, model, effort, user_approved_launch=True,
                                        preference_deviation_reason=CHOICE_REASON)["status"], "resolved")
        science = self.describe("scientific-software-engineer", "engineering")
        self.assertEqual(science["defaultModel"], "gpt-6.2-sol")
        self.assertEqual(self.select(science, "gpt-6.2-sol", "high")["status"], "resolved")
        engineering = self.describe("backend-engineer", "engineering")
        self.assertEqual(self.select(engineering, "gpt-6-luna", "high",
                                    preference_deviation_reason=CHOICE_REASON)["status"], "resolved")

    def test_configured_carrier_and_role_tuples_are_complete_and_binding(self):
        with tempfile.TemporaryDirectory(prefix="ordinary-controls-") as directory:
            roles = Path(directory)
            for name in ("default.toml", "backend-engineer.toml"):
                shutil.copy2(ROOT / "src.codex/agents" / name, roles / name)
            carrier_path = roles / "default.toml"
            role_path = roles / "backend-engineer.toml"
            carrier_base, role_base = carrier_path.read_bytes(), role_path.read_bytes()
            self.assertIn(b'model = "gpt-6.2-sol"\n', role_base)
            self.assertIn(b'model_reasoning_effort = "high"\n', role_base)
            manifest = ROOT / "src.codex/agents/orchestrarium-role-manifest.json"

            def describe():
                result = resolver._describe_ordinary_native_role_options_in_layout(
                    "backend-engineer", "engineering", HOST, repo_root=ROOT, skills_root=SOURCE_SKILLS,
                    manifest_path=manifest, role_root=roles)
                self.assertEqual(result["status"], "available", result)
                return result

            for controls, expected in (
                (b"", "resolved"),
                (b'model = "gpt-6.2-sol"\n', "denied"),
                (b'model_reasoning_effort = "high"\n', "denied"),
                (b'model = "gpt-6.2-sol"\nmodel_reasoning_effort = "high"\n', "resolved"),
                (b'model = "gpt-6.1-terra"\nmodel_reasoning_effort = "medium"\n', "denied"),
                (b'model = "gpt-6.1-sol"\nmodel_reasoning_effort = "high"\n', "denied"),
            ):
                with self.subTest(carrier=controls):
                    carrier_path.write_bytes(controls + carrier_base)
                    desc = describe()
                    latest = resolver._describe_ordinary_native_role_options_in_layout(
                        "backend-engineer", "engineering", {**HOST, "reportedModelEfforts": {"gpt-6.2-sol": ["high"]}},
                        repo_root=ROOT, skills_root=SOURCE_SKILLS,
                        manifest_path=manifest, role_root=roles, model_version="latest")
                    self.assertEqual(self.select(latest)["status"], expected)
                    self.assertEqual(latest["defaultInvocation"] is not None, expected == "resolved")
                    for model, effort in ((None, None), ("gpt-6.2-sol", "high")):
                        result = self.select(desc, model, effort)
                        self.assertEqual(result["status"], expected, result)
                        if expected == "denied":
                            self.assertEqual(result["configurationDiagnostic"]["stage"], "configured-carrier-conflict")
                        if controls and (b"model =" not in controls or b"model_reasoning_effort =" not in controls):
                            self.assertEqual(result["configurationDiagnostic"]["reason"], "incomplete-configured-tuple")
                            self.assertEqual(desc["configurationProvenance"]["genericProfileCompatibility"]["frontier-high"], "conflict")
                        elif expected == "denied":
                            self.assertEqual(result["configurationDiagnostic"]["reason"], "requested-tuple-overridden")

            carrier_path.write_bytes(carrier_base)
            for missing in (b'model = "gpt-6.2-sol"\n', b'model_reasoning_effort = "high"\n'):
                with self.subTest(role_missing=missing):
                    role_path.write_bytes(role_base.replace(missing, b"", 1))
                    desc = describe()
                    for model, effort in ((None, None), ("gpt-6.2-sol", "high")):
                        result = self.select(desc, model, effort)
                        self.assertEqual(result["status"], "denied", result)
                        self.assertEqual(result["configurationDiagnostic"]["stage"], "inherited-control-unresolved")

            role_path.write_bytes(role_base.replace(b'model_reasoning_effort = "high"', b'model_reasoning_effort = "xhigh"', 1))
            desc = describe()
            self.assertEqual(self.select(desc)["resolvedEffort"], "xhigh")
            self.assertEqual(self.select(desc, "gpt-6.2-sol", "xhigh")["status"], "resolved")
            overridden = self.select(desc, "gpt-6.2-sol", "high", preference_deviation_reason=CHOICE_REASON)
            self.assertEqual(overridden["status"], "denied")
            self.assertEqual(overridden["configurationDiagnostic"]["stage"], "configured-profile-policy")
            self.assertEqual(overridden["configurationDiagnostic"]["reason"], "requested-tuple-overridden")
            role_path.write_bytes(role_base.replace(b'model_reasoning_effort = "high"', b'model_reasoning_effort = "low"', 1))
            desc = describe()
            for model, effort in ((None, None), ("gpt-6.2-sol", "high")):
                result = self.select(desc, model, effort)
                self.assertEqual(result["status"], "denied", result)
                self.assertEqual(result["configurationDiagnostic"]["reason"], "configured-tuple-not-admitted")

    def test_role_with_no_controls_uses_task_default_and_allows_explicit_choices(self):
        with tempfile.TemporaryDirectory(prefix="ordinary-zero-controls-") as directory:
            roles = Path(directory)
            shutil.copy2(ROOT / "src.codex/agents/default.toml", roles / "default.toml")
            manifest = ROOT / "src.codex/agents/orchestrarium-role-manifest.json"
            for role, task, expected in (
                ("backend-engineer", "engineering", ("gpt-6.2-sol", "high")),
                ("worker", "recovery", ("gpt-6.2-sol", "high")),
            ):
                with self.subTest(role=role, task=task):
                    content = (ROOT / "src.codex/agents" / (role + ".toml")).read_bytes()
                    for control in (b'model = "gpt-6.2-sol"\n', b'model_reasoning_effort = "high"\n'):
                        self.assertIn(control, content)
                        content = content.replace(control, b"", 1)
                    (roles / (role + ".toml")).write_bytes(content)
                    desc = resolver._describe_ordinary_native_role_options_in_layout(
                        role, task, HOST, repo_root=ROOT, skills_root=SOURCE_SKILLS,
                        manifest_path=manifest, role_root=roles)
                    self.assertEqual(desc["status"], "available", desc)
                    self.assertIsNone(desc["defaultConfigurationError"])
                    default = self.select(desc)
                    self.assertEqual((default["resolvedModel"], default["resolvedEffort"]), expected)
                    for model, effort in (("gpt-6.1-terra", "medium"), ("gpt-6.2-sol", "high")):
                        self.assertEqual(self.select(desc, model, effort,
                                                    preference_deviation_reason=CHOICE_REASON)["status"], "resolved")

    @staticmethod
    def _installed_scripts(root):
        scripts = root / ".agents/skills/lead/scripts"
        shared = scripts.parent / "shared"
        scripts.mkdir(parents=True)
        shared.mkdir()
        for name in ("resolve-agents-mode.py", "linked_runtime_subroots.py"):
            shutil.copy2(ROOT / "scripts" / name, scripts / name)
        shutil.copytree(ROOT / "scripts/model_routing", scripts / "model_routing", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(ROOT / "shared/role-routing-policy.v1.json", shared)
        shutil.copy2(ROOT / "src.codex/agents/orchestrarium-role-manifest.json", shared)
        shutil.copytree(ROOT / "src.codex/agents", root / ".codex/agents")
        (scripts.parent / "src.codex" / "agents").mkdir(parents=True)
        return scripts

    @staticmethod
    def _directory_alias(link, target):
        if os.name == "nt":
            subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                           check=True, capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            link.symlink_to(target, target_is_directory=True)

    def test_installed_python_native_roles_and_skill_only_carrier(self):
        host = {**HOST, "reportedAgentTypes": ["analyst", "qa-engineer", "default"],
                "reportedModelEfforts": {"gpt-6.1-terra": ["high"], "gpt-6.2-sol": ["high"],
                                         "gpt-6.3-astra": ["xhigh"]}}
        with tempfile.TemporaryDirectory() as tmp:
            home, project = Path(tmp) / "home", Path(tmp) / "project"
            project.mkdir()
            for root in (home, project):
                scripts = self._installed_scripts(root)
                skill = scripts.parent.parent / "toolchain-engineer"
                skill.mkdir()
                shutil.copy2(SOURCE_SKILLS / "toolchain-engineer" / "SKILL.md", skill)
                qa_skill = scripts.parent.parent / "qa-engineer" / "SKILL.md"
                qa_skill.parent.mkdir()
                shutil.copy2(SOURCE_SKILLS / "qa-engineer" / "SKILL.md", qa_skill)
                decoy = scripts.parent / "src.codex" / "skills" / skill.name / "SKILL.md"
                decoy.parent.mkdir(parents=True)
                decoy.write_bytes(b"# Unrelated layout fixture only\n")
                custom_role = "Review2_Tool-Check"
                custom_skill = scripts.parent.parent / custom_role
                custom_skill.mkdir()
                custom_body = b"# Ordinary custom profession fixture\n"
                (custom_skill / "SKILL.md").write_bytes(custom_body)
                roles = root / ".codex/agents"
                if root == home:
                    backing = roles.rename(home / "roles-target")
                    self._directory_alias(roles, backing)
                    skills = scripts.parent.parent
                    skill_backing = skills.rename(home / "skills-target")
                    self._directory_alias(skills, skill_backing)
                resolver_file = scripts / "resolve-agents-mode.py"
                if root == home:
                    resolver_file = resolver_file.resolve(strict=True)
                spec = importlib.util.spec_from_file_location("installed_resolver", resolver_file)
                installed = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(installed)
                metadata, snapshot, current = installed._profession_skill_metadata(
                    scripts.parent.parent, custom_role, "Fixture instructions", required=True)
                self.assertEqual(metadata["skill"], f"${custom_role}")
                self.assertEqual(snapshot[2], hashlib.sha256(custom_body).hexdigest())
                current()

                def resolve(desc, model, effort="high"):
                    return installed.resolve_ordinary_native_dispatch(
                        desc, requested_model=model, requested_effort=effort,
                        caller_rationale="bounded check", approved_execution_scope=SCOPE)

                with patch.object(Path, "home", return_value=home), patch.object(Path, "cwd", return_value=project):
                    for role, task, model in (("analyst", "exploration", "gpt-6.1-terra"),
                                              ("qa-engineer", "review", "gpt-6.1-terra"),
                                              ("toolchain-engineer", "engineering", "gpt-6.2-sol")):
                        with self.subTest(layout=root.name, role=role):
                            desc = installed.describe_ordinary_native_role_options(role, task, host)
                            self.assertEqual(desc["status"], "available", desc.get("configurationDiagnostic"))
                            decision = resolve(desc, model)
                            self.assertEqual(decision["status"], "resolved", decision.get("configurationDiagnostic"))
                            self.assertEqual((decision["resolvedModel"], decision["resolvedEffort"]), (model, "high"))
                            self.assertEqual(resolve(desc, model, "xhigh")["status"], "denied")
                            if role == "toolchain-engineer":
                                skill_file = skill / "SKILL.md"
                                selected = [item for item in desc.snapshots if item[0] == skill_file]
                                self.assertEqual(len(selected), 1)
                                self.assertEqual(selected[0][2], desc["profession"]["skillSha256"])
                                read_snapshot = installed._native_snapshot

                                def mismatched_snapshot(path):
                                    if path == skill_file:
                                        payload = b"different in-memory skill bytes"
                                        return payload, (path, selected[0][1], hashlib.sha256(payload).hexdigest())
                                    return read_snapshot(path)

                                with patch.object(installed, "_native_snapshot", side_effect=mismatched_snapshot):
                                    with self.assertRaises(installed.NativeRoleContractError) as stale_skill:
                                        desc.assert_current()
                                self.assertEqual(
                                    (stale_skill.exception.stage, stale_skill.exception.reason),
                                    ("snapshot-drift", "input-changed"),
                                )

                                associate = installed._package_association

                                def changed_profession_directory(path):
                                    current = associate(path)
                                    if path == skill:
                                        return (current[0], current[1] + 1, *current[2:])
                                    return current

                                with patch.object(installed, "_package_association", side_effect=changed_profession_directory):
                                    changed = resolve(desc, model)
                                self.assertEqual((changed["status"], changed["fallback"]), ("denied", "none"))
                                self.assertEqual(changed.get("configurationDiagnostic"),
                                                 {"stage": "snapshot-drift", "reason": "input-changed"})

                                ordinary_file = installed._ordinary_file
                                with patch.object(installed, "_ordinary_file", side_effect=(
                                    lambda path: path != skill_file and ordinary_file(path)
                                )):
                                    missing = installed.describe_ordinary_native_role_options(role, task, host)
                                self.assertEqual((missing["status"], missing["fallback"]), ("denied", "none"))
                    describe = installed.describe_ordinary_native_role_options
                    with self.subTest(layout=root.name, failure="optional-native-skill-read"):
                        original_read = Path.read_bytes

                        def read_bytes(path):
                            if path == qa_skill:
                                raise FileNotFoundError("optional skill disappeared after discovery")
                            return original_read(path)

                        with patch.object(Path, "read_bytes", read_bytes):
                            denied = describe("qa-engineer", "review", host)
                        self.assertEqual((denied["status"], denied["fallback"]), ("denied", "none"))
                        self.assertEqual(denied["configurationDiagnostic"],
                                         {"stage": "profession-skill", "reason": "selected-skill-unavailable"})
                        self.assertNotIn("defaultInvocation", denied)
                        self.assertNotIn("invocation", denied)
                    if root == home:
                        shadow = Path(tmp) / "shadow"
                        shadow.mkdir()
                        self._directory_alias(shadow / ".agents", home / ".agents")
                        with patch.object(Path, "cwd", return_value=shadow):
                            ambiguous = describe("analyst", "exploration", host)
                        self.assertEqual((ambiguous["status"], ambiguous["fallback"]), ("denied", "none"))
                        self.assertEqual(ambiguous["configurationDiagnostic"]["stage"], "selected-root")
                    stale = describe("toolchain-engineer", "engineering", host)
                    (roles / "default.toml").write_text("invalid TOML")
                    self.assertEqual(resolve(stale, "gpt-6.2-sol")["status"], "denied")
                    refused = resolve(describe("toolchain-engineer", "engineering", host), "gpt-6.2-sol")
                    self.assertEqual((refused["status"], refused["fallback"]), ("denied", "none"))

    def test_implicit_layout_handles_unusable_discovery_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            project, home = base / "project", base / "home"
            candidate = project.joinpath(*resolver._CODEX_ROLE_RESOLVER_SUBPATH)
            original_resolve = Path.resolve

            def resolve_path(path, strict=False):
                if strict and path == candidate:
                    raise RuntimeError("symlink loop")
                return original_resolve(path, strict=strict)

            with self.subTest(discovery="unrelated installed alias"), patch.object(Path, "resolve", resolve_path):
                self.assertEqual(
                    resolver._source_layout_root(
                        ROOT / "scripts/resolve-agents-mode.py", ROOT, project_root=project, home=home
                    ),
                    ROOT,
                )

            with self.subTest(discovery="missing cwd"), patch.object(Path, "cwd", side_effect=FileNotFoundError):
                description = resolver.describe_ordinary_native_role_options("analyst", "exploration", HOST)
                self.assertEqual(description["status"], "denied")
                self.assertEqual(description["configurationDiagnostic"]["reason"], "invalid-installed-layout")

    def test_installed_cli_foreign_home_and_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp); home = base / "home"; project = base / "project"; foreign = base / "foreign"
            project.mkdir(); foreign.mkdir()
            scripts = self._installed_scripts(home)
            role = home / ".codex/agents/qa-engineer.toml"
            role.write_text(role.read_text().replace('model_reasoning_effort = "high"', 'model_reasoning_effort = "xhigh"'))
            common = [sys.executable, "-B", str(scripts / "resolve-agents-mode.py"), "--provider", "codex", "--project-root", str(project), "--home", str(home), "--task-class", "review", "--role", "qa-engineer", "--host-controls", "explicit", "--json"]
            def call(*args):
                run = subprocess.run(common + list(args), cwd=foreign, capture_output=True, text=True, timeout=30)
                self.assertEqual(run.returncode, 0, run.stderr)
                return json.loads(run.stdout)
            desc = call("--ordinary-native-action", "describe")
            latest = ("--model-version", "latest")
            flat = call("--ordinary-native-action", "describe", *latest,
                        "--reported-model", "gpt-6.1-terra", "--reported-effort", "xhigh")
            self.assertEqual(flat["configurationDiagnostic"]["reason"], "exact-model-efforts-required")
            self.assertNotIn("defaultInvocation", flat)
            self.assertEqual((desc["defaultModel"], desc["defaultEffort"]), ("gpt-6.1-terra", "xhigh"))
            args = ("--ordinary-native-action", "resolve", "--caller-rationale", "chosen explicitly", "--approved-scope-json", '{"read":true}')
            default = call(*args)
            held = call(*args, *latest)
            self.assertEqual(held["status"], "denied")
            self.assertNotIn("invocation", held)
            self.assertEqual((default["resolvedModel"], default["resolvedEffort"]), ("gpt-6.1-terra", "xhigh"))
            self.assertEqual(default["invocation"]["mode"], "generic-explicit-profile")
            selected = call(*args, "--requested-model", desc["defaultModel"], "--requested-effort", desc["defaultEffort"])
            self.assertEqual((selected["resolvedModel"], selected["resolvedEffort"]), ("gpt-6.1-terra", "xhigh"))
            carrier = home / ".codex/agents/default.toml"
            carrier.write_text('model = "gpt-6.1-sol"\n' + carrier.read_text())
            conflict = call(*args, "--requested-model", desc["defaultModel"], "--requested-effort", desc["defaultEffort"])
            self.assertEqual(conflict["configurationDiagnostic"]["stage"], "configured-carrier-conflict")
            self.assertEqual(conflict["fallback"], "none")
            skills = scripts.parent.parent
            backing = skills.rename(home / "skills-target")
            self._directory_alias(skills, backing)
            common[2] = str((scripts / "resolve-agents-mode.py").resolve(strict=True))
            physical = call("--ordinary-native-action", "describe")
            self.assertEqual((physical["defaultModel"], physical["defaultEffort"]), ("gpt-6.1-terra", "xhigh"))


if __name__ == "__main__":
    unittest.main()

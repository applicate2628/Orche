from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path

from _module_loading_support import load_module

ROOT = Path(__file__).resolve().parents[1]
OLD, CURRENT = "gpt-6.2-astra", "gpt-6.3-astra"
ROLES = ("algorithm-scientist", "computational-scientist")
AUTH = {"taskClass": "critical-design", "scope": "native science fixture", "approvalReference": "synthetic"}


class AstraStockDefaultsTests(unittest.TestCase):
    def setUp(self):
        self.resolver = load_module(ROOT / "scripts/resolve-agents-mode.py", "astra_stock_default_fixture")

    def describe(self, role, observations=None, root=ROOT):
        return self.resolver.describe_ordinary_native_role_options(role, "critical-design", {
            "explicitModelControl": True, "explicitReasoningEffortControl": True, **(observations or {}),
        }, repo_root=root)

    def resolve(self, desc, **kwargs):
        return self.resolver.resolve_ordinary_native_dispatch(
            desc, caller_rationale="synthetic fixture", approved_execution_scope={"read": True}, **kwargs,
        )

    @staticmethod
    def historical_role(raw: bytes, model: str) -> bytes:
        # Rebuild only exact pre-unbinding factory TOML root controls, not user pins.
        start = b"sandbox_mode ="
        assert raw.count(start) == 1
        line = b"\r\n" if b"\r\n" in raw else b"\n"
        return raw.replace(start, b'model = "' + model.encode() + b'"' + line
                           + b'model_reasoning_effort = "high"' + line + start)

    def test_versioned_factory_roles_inherit_without_shipping_a_concrete_default(self):
        agents = ROOT / "src.codex/agents"
        raw_policy = (ROOT / "shared/role-routing-policy.v1.json").read_bytes()
        policy = json.loads(raw_policy)
        manifest = json.loads((agents / "orchestrarium-role-manifest.json").read_bytes())
        self.assertEqual(manifest["policySha256"], hashlib.sha256(raw_policy).hexdigest())
        for name in ("medium", "high", "xhigh", "max"):
            with self.subTest(profile=name):
                self.assertEqual(policy["profiles"][f"astra-{name}"]["effort"], name)
        for role in ROLES:
            with self.subTest(role=role):
                raw_role = (agents / f"{role}.toml").read_bytes()
                self.assertEqual(manifest["roles"][role]["sha256"], hashlib.sha256(raw_role).hexdigest())
                fields = tomllib.loads(raw_role.decode("utf-8"))
                self.assertFalse({"model", "model_reasoning_effort"} & fields.keys())
                host = {"reportedModelEfforts": {OLD: ["high"], CURRENT: ["high"]}}
                desc = self.describe(role, host)
                self.assertEqual(desc["defaultModel"], CURRENT)
                self.assertEqual(desc["options"][0]["hostCapability"], "reported")

    def test_unbound_factory_profile_depends_on_admitted_family_not_history_edges(self):
        installer = load_module(ROOT / "scripts/production_installer.py", "astra_source_profiles_fixture")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            agents = root / "src.codex/agents"
            shutil.copytree(ROOT / "src.codex/agents", agents)
            policy_path = root / "shared/role-routing-policy.v1.json"
            policy_path.parent.mkdir()
            model_policy = "scripts/model_routing/launch_policy.py"
            (root / model_policy).parent.mkdir(parents=True)
            shutil.copyfile(ROOT / model_policy, root / model_policy)
            manifest_path = agents / "orchestrarium-role-manifest.json"
            original_policy = json.loads((ROOT / "shared/role-routing-policy.v1.json").read_bytes())
            original_manifest = json.loads(manifest_path.read_bytes())
            def verify(*, model=CURRENT, alter_role=None, schema=2):
                policy = json.loads(json.dumps(original_policy))
                policy["codexModelUpgrades"] = {}
                policy["profiles"]["astra-high"]["codexModel"] = model
                policy_bytes = json.dumps(policy).encode()
                policy_path.write_bytes(policy_bytes)
                manifest = json.loads(json.dumps(original_manifest))
                manifest["policySha256"] = hashlib.sha256(policy_bytes).hexdigest()
                manifest["schemaVersion"] = schema
                if schema == 1:
                    for record in manifest["roles"].values():
                        record.pop("developerInstructionsSha256")
                if alter_role is not None:
                    name, change = alter_role
                    path = agents / (name + ".toml")
                    changed = change((ROOT / "src.codex/agents" / path.name).read_bytes())
                    path.write_bytes(changed)
                    manifest["roles"][name]["sha256"] = hashlib.sha256(changed).hexdigest()
                manifest_path.write_bytes(json.dumps(manifest).encode())
                try:
                    return installer._source_codex_role_manifest(root, agents)
                finally:
                    if alter_role is not None:
                        shutil.copyfile(ROOT / "src.codex/agents" / path.name, path)
            self.assertEqual(verify()["schemaVersion"], 2)
            for kwargs in (
                {"model": "gpt-999-astra"},
                {"schema": 1},
                {"alter_role": (ROLES[0], lambda b: b.replace(b"sandbox_mode =", b'model = "' + CURRENT.encode() + b'"\n' + b"sandbox_mode ="))},
                {"alter_role": ("mechanical-scout", lambda b: b"".join(line for line in b.splitlines(keepends=True)
                    if not line.startswith((b"model = ", b"model_reasoning_effort = "))))},
            ):
                with self.subTest(kwargs=kwargs), self.assertRaisesRegex(ValueError, "factory profile"):
                    verify(**kwargs)

    def test_exact_older_host_or_explicit_older_request_keeps_prior_owner(self):
        role = ROLES[0]
        old = {"reportedModelEfforts": {OLD: ["high"]}}
        both = {"reportedModelEfforts": {OLD: ["high"], CURRENT: ["high"]}}
        desc = self.describe(role, old)
        self.assertEqual(desc["defaultModel"], OLD)
        resolved = self.resolve(desc, astra_task_authorization=AUTH)
        self.assertEqual(resolved["invocation"]["model"], OLD)
        desc = self.describe(role, both)
        self.assertEqual(desc["defaultModel"], CURRENT)
        legacy = self.resolve(desc, astra_task_authorization=AUTH)
        self.assertEqual(legacy["status"], "denied")
        self.assertNotIn("invocation", legacy)
        self.assertEqual(legacy["configurationDiagnostic"]["reason"], "astra-task-authorization-mismatch")
        ordinary = self.resolve(desc)
        self.assertEqual(ordinary["invocation"]["model"], CURRENT)
        self.assertIsNone(ordinary["astraTaskAuthorization"])
        current = self.resolve(desc, astra_task_authorization={**AUTH, "model": CURRENT})
        self.assertEqual(current["invocation"]["model"], CURRENT)
        explicit = self.resolve(desc, requested_model=OLD, requested_effort="high",
                                preference_deviation_reason="authorized exact older tuple",
                                astra_task_authorization=AUTH)
        self.assertEqual(explicit["invocation"]["model"], OLD)
        unpaired = self.describe(role, {"reportedModels": [OLD], "reportedEfforts": ["high"]})
        self.assertEqual(unpaired["status"], "denied")

    def test_full_upgrade_migrates_only_exact_factory_scientists(self):
        installer = load_module(ROOT / "scripts/production_installer.py", "astra_migration_fixture")
        stock = ROOT / "src.codex/agents"
        prior = ROOT / "shared/selected-lead-role-projection"
        pair = tuple((Path("shared") / name, hashlib.sha256((prior / name).read_bytes()).hexdigest())
                     for name in ("role-routing-policy.v1.json", "orchestrarium-role-manifest.json"))
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            lead = work / ".agents/skills/lead"
            (lead / "shared").mkdir(parents=True)
            for relative, _ in pair:
                shutil.copyfile(prior / relative.name, lead / relative)
            receipt = lead.parent / installer._LEAD_RECEIPT_NAME
            receipt.write_bytes(installer._lead_receipt_bytes(installer._tree_sha256(lead)))
            canonical = installer._preflight_canonical_skills(
                ROOT / "src.codex/skills", lead.parent, root=ROOT, global_install=True, dry_run=True)
            try:
                self.assertFalse(installer._native_role_factory_pair(canonical, lead, global_install=False))
                observed = installer._native_role_factory_pair(canonical, lead, global_install=True)
                self.assertEqual(observed, pair)
                owned = {f".agents/skills/lead/{key.as_posix()}": digest for key, digest in pair}
                owned[receipt.relative_to(work).as_posix()] = hashlib.sha256(receipt.read_bytes()).hexdigest()
                installer._assert_astra_factory_ownership(canonical.lead_receipt, owned, observed)
                for key in owned:
                    with self.assertRaisesRegex(ValueError, "E_PROVIDER_RECEIPT_DRIFT"):
                        installer._assert_astra_factory_ownership(canonical.lead_receipt, {**owned, key: "0" * 64}, observed)
            finally:
                installer._discard_canonical_skills_plan(canonical)
            target = work / ".codex/agents"
            target.mkdir(parents=True)
            before = {}
            for role in ROLES:
                path = target / f"{role}.toml"
                before[role] = self.historical_role((stock / path.name).read_bytes(), OLD)
                path.write_bytes(before[role])

            def plan(previous):
                return installer._preflight_codex_native_roles(
                    ROOT, stock, target, target.parent / "config.toml", prior_factory_pair=previous)

            wrong = (pair[0], (pair[1][0], "0" * 64))
            for item in plan(wrong).role_files:
                if item.relative_path.stem in ROLES:
                    self.assertIsNone(item.accepted_prior)
                    self.assertEqual(item.payload, before[item.relative_path.stem])

            approved = plan(observed)
            updates = {row.relative_path.stem for row in approved.role_files if row.accepted_prior}
            self.assertEqual(updates, set(ROLES))
            pinned = before[ROLES[0]] + b"\n# explicit pin\n"
            (target / f"{ROLES[0]}.toml").write_bytes(pinned)
            edited = plan(observed)
            rows = {row.relative_path.stem: row for row in edited.role_files}
            self.assertIsNone(rows[ROLES[0]].accepted_prior)
            self.assertEqual(rows[ROLES[0]].payload, pinned)
            self.assertIsNotNone(rows[ROLES[1]].accepted_prior)
            with installer._InstallTransaction([target], enabled=True) as transaction:
                owner = installer._CreateOnlyMutablePath(target.parent, transaction, dry_run=False)
                installer._install_codex_native_roles(ROOT, stock, target, owner, plan=edited)
                transaction.commit()
            self.assertEqual((target / f"{ROLES[0]}.toml").read_bytes(), pinned)
            fresh = f"{ROLES[1]}.toml"
            self.assertEqual((target / fresh).read_bytes(), (stock / fresh).read_bytes())

    def test_unbinding_requires_the_exact_previous_joint_factory(self):
        installer = load_module(ROOT / "scripts/production_installer.py", "astra_prior_binding_fixture")
        stock = ROOT / "src.codex/agents"
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "agents"
            target.mkdir()
            name = ROLES[0]
            fresh = (stock / (name + ".toml")).read_bytes()
            old = self.historical_role(fresh, CURRENT)
            manifest_text = (stock / "orchestrarium-role-manifest.json").read_bytes()
            for role in ROLES:
                new_role = (stock / (role + ".toml")).read_bytes()
                manifest_text = manifest_text.replace(hashlib.sha256(new_role).hexdigest().encode(),
                    hashlib.sha256(self.historical_role(new_role, CURRENT)).hexdigest().encode())
            source_policy = (ROOT / "shared/role-routing-policy.v1.json").read_bytes()
            pair = ((Path("shared/role-routing-policy.v1.json"), hashlib.sha256(source_policy).hexdigest()),
                    (Path("shared/orchestrarium-role-manifest.json"), hashlib.sha256(manifest_text).hexdigest()))
            def classify(payload, prior):
                (target / (name + ".toml")).write_bytes(payload)
                plan = installer._preflight_codex_native_roles(
                    ROOT, stock, target, target.parent / "config.toml", prior_factory_pair=prior)
                return next(item for item in plan.role_files if item.relative_path.stem == name)
            for payload, prior, should_update in ((old, pair, True), (old, (), False),
                    (old + b"# explicit\n", pair, False),
                    (self.historical_role(fresh, OLD), pair, False)):
                with self.subTest(prior=bool(prior), expected=should_update):
                    item = classify(payload, prior)
                    self.assertEqual(item.payload, fresh if should_update else payload)
                    self.assertEqual(item.accepted_prior is not None, should_update)

    def test_installer_preserves_existing_older_role_and_router_honors_its_pin(self):
        installer = load_module(ROOT / "scripts/production_installer.py", "astra_stock_installer_fixture")
        with tempfile.TemporaryDirectory(prefix="orche-astra-stock-default-") as folder:
            work = Path(folder)
            stock = ROOT / "src.codex/agents"
            target = work / "installed" / "agents"
            target.mkdir(parents=True)
            role = ROLES[0]
            old_path = target / f"{role}.toml"
            default = (stock / old_path.name).read_bytes()
            old = self.historical_role(default, OLD)
            old_path.write_bytes(old)
            saved = old_path.read_bytes()
            plan = installer._preflight_codex_native_roles(ROOT, stock, target, target.parent / "config.toml")
            row = {r.relative_path.stem: r for r in plan.role_files}
            self.assertTrue(row[role].configured)
            self.assertEqual(row[role].payload, saved)
            self.assertEqual(old_path.read_bytes(), saved)
            self.assertNotIn("model", tomllib.loads(row[ROLES[1]].payload.decode("utf-8")))
            fixture = work / "source"
            agents = fixture / "src.codex/agents"
            shutil.copytree(stock, agents)
            (agents / old_path.name).write_bytes(saved)
            (fixture / "shared").mkdir()
            shutil.copyfile(ROOT / "shared/role-routing-policy.v1.json", fixture / "shared/role-routing-policy.v1.json")
            unknown = self.describe(role, root=fixture)
            self.assertEqual(unknown["defaultModel"], OLD)
            self.assertEqual(unknown["configurationProvenance"]["selectedControlSource"], "role-configuration")
            exact = next(o for o in unknown["options"] if (o["model"], o["effort"]) == (OLD, "high"))
            self.assertEqual(exact["hostCapability"], "capability-unknown")
            both = {"reportedModelEfforts": {OLD: ["high"], CURRENT: ["high"]}}
            resolved = self.resolve(self.describe(role, both, fixture), astra_task_authorization=AUTH)
            self.assertEqual(resolved["invocation"]["model"], OLD)
            only_current = self.describe(role, {"reportedModelEfforts": {CURRENT: ["high"]}}, fixture)
            denied = self.resolve(only_current, user_approved_launch=True)
            self.assertEqual(denied["status"], "denied")
            self.assertNotIn("invocation", denied)

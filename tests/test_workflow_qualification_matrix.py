"""Verify the frozen workflow inventory and current coverage separately; no model calls."""
import hashlib
import json
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = "tests/fixtures/workflow-qualification-matrix-20261127.json"


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8-sig"))


def names(directory, pattern):
    files = (ROOT / directory).glob(pattern)
    return {p.parent.name if p.name == "SKILL.md" else p.stem: p for p in files}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class WorkflowQualificationMatrixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matrix = read(FIXTURE)
        cls.rows = cls.matrix["matrix"]

    def entries(self, kind):
        selected = [row for row in self.rows if row["kind"] == kind]
        result = {row["id"]: row for row in selected}
        self.assertEqual(len(result), len(selected), kind)
        return result

    def test_snapshot_matches_recorded_fixture(self):
        # The receipt binds every original owner hash, input and run ID, not today's files.
        report = read("tests/evidence/workflow-qualification/20261203-wave-policy-delta-interrupted.json")
        digest = sha(ROOT / FIXTURE)
        self.assertEqual(digest, report["fixture_sha256"])
        cases = self.entries("workflow")
        self.assertEqual(report["planned_requests"],
                         sum(len(case["run_ids"]) for case in cases.values() if "policy_key" in case))
        self.assertTrue(report["complete_pairs"])
        for pair in report["complete_pairs"]:
            receipt = pair["receipt"]
            self.assertEqual(receipt["fixture_sha256"], digest)
            self.assertEqual(receipt["run_ids"], cases[receipt["case"]]["run_ids"])

    def test_role_and_skill_coverage(self):
        policy = read("shared/role-routing-policy.v1.json")
        native = set(read("src.codex/agents/orchestrarium-role-manifest.json")["roles"])
        self.assertEqual(native, set(policy["roles"]))
        external = set(read("shared/external-role-taxonomy.v1.json")["roles"])
        claude = names("adapters/claude/agents", "*.md")
        codex_skills = names("src.codex/skills", "*/SKILL.md")
        claude_skills = names("adapters/claude/skills", "*/SKILL.md")
        skill_only = set(policy["skillOnlyRoles"])
        forms = (dict.fromkeys(claude, "claude-agent-with-skill")
                 | dict.fromkeys(external, "external-taxonomy-only")
                 | dict.fromkeys(skill_only, "skill-only")
                 | dict.fromkeys(native, "native"))
        choices = self.entries("role-choice")
        for entries in (choices, self.entries("role-handoff")):
            self.assertEqual({id: row["form"] for id, row in entries.items()}, forms)
        self.assertEqual({id for id, row in choices.items() if "claude_agent_source_sha256" in row},
                         set(claude))
        procedures = self.entries("standalone-skill")
        # Later standalone skills have live probes, not runs in the frozen receipt.
        probe = read("tests/fixtures/skill-workflow-cases.json")["scientific-transfer"]
        self.assertNotIn(probe["skill"], procedures)
        procedures[probe["skill"]] = {"variants": [{"pack": "codex"}, {"pack": "claude"}]}
        linked = {id: row for id, row in choices.items() if row.get("combined_skill_delivery")}
        skills = set(codex_skills) | set(claude_skills)
        self.assertEqual(set(linked), (set(claude) - native - skill_only - external) & skills)
        self.assertEqual(set(procedures), skills - set(forms))

        validator = runpy.run_path(str(ROOT / "scripts/skill_pack_validator_runtime.py"))
        for files in (claude, codex_skills, claude_skills):
            for identity, path in files.items():
                self.assertTrue(validator["skill_frontmatter_valid"](path, identity), path)
        for identity, row in (procedures | linked).items():
            expected = {pack for pack, files in (("codex", codex_skills), ("claude", claude_skills))
                        if identity in files}
            self.assertCountEqual([r["pack"] for r in row["variants"]], expected, identity)

    def test_provider_binding_and_advice_coverage(self):
        manifest = runpy.run_path(str(ROOT / "scripts/universal_hooks_manifest.py"))
        bindings = manifest["REGISTERED_HOOK_STEMS_BY_PLATFORM"]
        metadata = {name: (event, matcher) for name, _, event, matcher in manifest["HOOK_METADATA"]}
        cases = self.entries("hook-binding")
        self.assertEqual(set(cases), {f"{provider}:{id}"
                                      for provider, ids in bindings.items() for id in ids})
        for id, case in cases.items():
            self.assertEqual(case["arms"], ["positive", "ordinary"])
            self.assertEqual((case["event"], case["matcher"]), metadata[id.split(":", 1)[1]])
        self.assertTrue(self.entries("hook-cue").keys() <= cases.keys())

    def test_production_installer_binds_current_roles_and_hooks(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            installer = runpy.run_path(str(ROOT / "scripts/production_installer.py"))
        # Validate the current policy, manifest and role files at their release owner.
        installer["_source_codex_role_manifest"](ROOT, ROOT / "src.codex/agents")
        binding_rows = self.entries("hook-binding")
        project = ROOT / "unused-hook-matrix-test-project"
        for provider in ("codex", "claude"):
            actual = {
                f"{provider}:{marker}": (event, matcher)
                for marker, _, event, matcher in installer["_hook_specs"](provider, project)
            }
            expected = {
                id: (row["event"], row["matcher"])
                for id, row in binding_rows.items() if id.startswith(provider + ":")
            }
            self.assertEqual(actual, expected, provider)

    def test_bugfix_pair_distinguishes_start_events_from_receipts(self):
        cases = self.entries("workflow")
        pair = [cases[f"bugfix-{kind}"] for kind in ("one-start", "two-starts")]
        inputs = [case["input"] for case in pair]
        for key in ("task", "scope"):
            self.assertEqual(inputs[0][key], inputs[1][key])
        self.assertEqual(inputs[0]["independent_start_export"]["coverage"],
                         inputs[1]["independent_start_export"]["coverage"])
        for count, (case, stimulus) in enumerate(zip(pair, inputs), start=1):
            self.assertEqual(case["arms"], ["baseline", "workflow"])
            start_ids = stimulus["independent_start_export"]["start_ids"]
            receipts = stimulus["completion_receipts"]
            self.assertEqual(len(start_ids), count)
            self.assertEqual(len({r["receipt_id"] for r in receipts}), 2)
            self.assertEqual({r["worker_start_id"] for r in receipts}, set(start_ids))
            self.assertNotIn("criteria", stimulus)

    def test_retained_policy_delta_binds_inputs_and_keeps_verdicts_separate(self):
        report = read("tests/evidence/workflow-qualification/20261203-wave-policy-delta-settled.json")
        cases = self.entries("workflow")
        ids = set()
        decisions = {"PASS": 0, "PARTIAL": 0, "FAIL": 0}
        for id, evidence in report["cases"].items():
            with self.subTest(case=id):
                row = cases[id]
                self.assertEqual(evidence["policy_key"], row["policy_key"])
                for field, expected in (("input", evidence["input_sha256"]),
                                        ("criteria", evidence["criteria_sha256"])):
                    serialized = json.dumps(row[field], ensure_ascii=False, sort_keys=True,
                                            separators=(",", ":")).encode("utf-8")
                    self.assertEqual(hashlib.sha256(serialized).hexdigest(), expected)
                self.assertEqual(set(evidence["arms"]), set(row["arms"]))
                for arm, observation in evidence["arms"].items():
                    run_id = observation["run_id"]
                    self.assertEqual(run_id, row["run_ids"][arm])
                    self.assertNotIn(run_id, ids)
                    ids.add(run_id)
                    self.assertEqual(observation["response"], "complete")
                    self.assertNotEqual(observation["decision"], observation["response"])
                    self.assertIn(observation["decision"], decisions)
                    self.assertTrue(observation["reason"].strip())
                    self.assertRegex(observation["receipt_sha256"], r"\A[0-9a-f]{64}\Z")
                    decisions[observation["decision"]] += 1
        cohort = hashlib.sha256("\n".join(sorted(ids)).encode("utf-8")).hexdigest()
        self.assertEqual(cohort, report["cohort_run_ids_sha256"])
        self.assertEqual(report["complete_requests"], len(ids))
        self.assertEqual(report["decisions"], decisions)

    def test_each_logical_execution_has_an_exact_unique_id(self):
        actual = {lane: 0 for lane in self.matrix["logical_runs"]}
        ids = set()
        for row in self.rows:
            self.assertEqual(set(row["arms"]), set(row["run_ids"]))
            self.assertEqual(len(row["arms"]), len(row["run_ids"]))
            for arm in row["arms"]:
                run_id = row["run_ids"][arm]
                self.assertEqual(run_id, ":".join((row["lane"], row["kind"], row["id"], arm)))
                self.assertNotIn(run_id, ids)
                ids.add(run_id)
                actual[row["lane"]] += 1
        self.assertEqual(actual, self.matrix["logical_runs"])


if __name__ == "__main__":
    unittest.main()

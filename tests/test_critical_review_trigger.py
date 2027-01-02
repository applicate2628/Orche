"""Offline coverage of the production native review selector."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
RESOLVER = ROOT / "scripts" / "resolve-agents-mode.py"
DIGEST = "a" * 64


class CriticalReviewTriggerTests(unittest.TestCase):
    def select(self, checkpoint="plan", risks=("cross-owner",), dissent=False,
               approved=False, available=True, digest=DIGEST, extra=(), host="explicit",
               complexity=None, formulation=None, action="resolve", scope_json='{"readOnly":true}',
               checkpoint_json=None):
        facts = dict(checkpoint=checkpoint, artifactSha256=digest, risks=list(risks),
                     materialDissent=dissent)
        if formulation is not None:
            facts["formulationKind"] = formulation
        if complexity is not None:
            facts["complexityFactors"] = complexity
        command = [sys.executable, "-B", str(RESOLVER), "--provider", "codex",
                   "--ordinary-native-action", action, "--critical-checkpoint-json",
                   json.dumps(facts) if checkpoint_json is None else checkpoint_json, "--json", "--host-controls", host,
                   "--host-model-list-json", "-", "--caller-rationale", "offline fixture",
                   "--approved-scope-json", scope_json]
        models = ["gpt-6.2-sol"]
        if available:
            models.append("gpt-6.3-astra")
        rows = [{"model": model, "supportedReasoningEfforts": [{"reasoningEffort": e} for e in ("high", "xhigh")]}
                for model in models]
        inventory = {"pages": [{"requestCursor": None, "result": {"data": rows, "nextCursor": None}}]}
        if approved:  # Synthetic consent flag; this test never invokes a model.
            command.append("--user-approved-launch")
        return subprocess.run(command + list(extra), cwd=ROOT, capture_output=True,
                              input=json.dumps(inventory), text=True, timeout=20)

    def result(self, **kw):
        p = self.select(**kw)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_ordinary_has_no_additional_review(self):
        decision = self.result(risks=())
        self.assertEqual(decision["status"], "no-critical-checkpoint")
        self.assertNotIn("invocation", decision)

    def test_checkpoint_evidence_cannot_be_replaced_or_silently_repaired(self):
        ordinary = json.dumps(dict(checkpoint="plan", artifactSha256=DIGEST,
                                   risks=["cross-owner"], materialDissent=False))
        for raw, extra in (
            ('{"materialDissent":true,' + ordinary[1:], ()),
            (None, ("--critical-checkpoint-json", ordinary)),
            ("null", ()),
            (ordinary[:-1], ()),
            ("[" * 4096 + "]" * 4096, ()),
        ):
            with self.subTest(case=raw and raw[:40]):
                failed = self.select(dissent=True, approved=True, checkpoint_json=raw, extra=extra)
                self.assertEqual((failed.returncode, failed.stdout), (2, ""))
                self.assertNotIn("Traceback", failed.stderr)
                self.assertNotIn(DIGEST, failed.stderr)

    def test_checkpoints_and_exact_profile(self):
        for checkpoint, task in (("diagnosis", "review"), ("plan", "critical-design"), ("delivery", "review")):
            with self.subTest(checkpoint=checkpoint):
                decision = self.result(checkpoint=checkpoint, approved=True)
                self.assertEqual(decision["status"], "resolved", decision)
                self.assertEqual((decision["taskClass"], decision["role"]),
                                 (task, "architecture-reviewer"))
                self.assertEqual(decision["resolvedProfile"], "astra-high")
                self.assertTrue(decision["invocation"]["omitAgentType"])
                self.assertEqual(decision["criticalCheckpoint"]["artifactSha256"], DIGEST)

    def test_multiple_risks_coalesce_and_snapshot_identity_changes(self):
        a = self.result(approved=True)
        b = self.result(approved=True, risks=("costly-failure", "shared-contract", "cross-owner"))
        c = self.result(approved=True, digest="b" * 64)
        self.assertEqual(a["criticalCheckpoint"]["key"], b["criticalCheckpoint"]["key"])
        self.assertNotEqual(a["criticalCheckpoint"]["key"], c["criticalCheckpoint"]["key"])

    def test_checkpoint_cannot_relax_or_overwrite_the_callers_effort_floor(self):
        scope = {"readOnly": True, "routingConstraints": {"requiredEffort": "xhigh"}}
        denied = self.result(approved=True, scope_json=json.dumps(scope))
        self.assertEqual(denied["configurationDiagnostic"]["reason"], "effort-below-floor")
        self.assertNotIn("invocation", denied)
        allowed = self.result(approved=True, complexity=["method-uncertainty"], scope_json=json.dumps(scope))
        self.assertEqual(allowed["invocation"]["reasoningEffort"], "xhigh")
        self.assertEqual(allowed["approvedExecutionScope"], scope)
        duplicate = self.select(scope_json='{"routingConstraints":{"requiredEffort":"xhigh","requiredEffort":"high"}}')
        self.assertEqual(duplicate.returncode, 2)
        self.assertNotIn("invocation", duplicate.stdout)
        replaced = self.select(scope_json=json.dumps(scope), extra=("--approved-scope-json", '{"readOnly":true}'))
        self.assertEqual(replaced.returncode, 2)
        self.assertNotIn("invocation", replaced.stdout)

    def test_science_formulation_selects_a_distinct_author_role(self):
        for kind, role in (("mathematical-physical-model", "computational-scientist"),
                           ("algorithm", "algorithm-scientist")):
            with self.subTest(kind=kind):
                decision = self.result(checkpoint="formulation", formulation=kind, risks=())
                self.assertEqual(decision["status"], "resolved", decision)
                self.assertEqual((decision["taskClass"], decision["role"]),
                                 ("critical-design", role))
                self.assertEqual(decision["resolvedProfile"], "astra-high")
                self.assertEqual(decision["criticalCheckpoint"]["assignment"], "producer")
                self.assertEqual(decision["invocation"]["reasoningEffort"], "high")
                self.assertEqual(decision["approvedExecutionScope"], {"readOnly": True})
                denied = self.result(checkpoint="formulation", formulation=kind, risks=(),
                                     approved=True, scope_json="{}")
                self.assertEqual(denied["status"], "denied")
                self.assertNotIn("invocation", denied)

    def test_complex_science_formulation_selects_extra_without_first_attempt(self):
        a = self.result(checkpoint="formulation", formulation="algorithm",
                        complexity=["method-uncertainty"], risks=(), approved=True)
        self.assertEqual(a["resolvedProfile"], "astra-xhigh")

    def test_formulation_evidence_does_not_replace_independent_review(self):
        for kw in ({"checkpoint": "formulation"}, {"formulation": "algorithm"},
                   {"checkpoint": "formulation", "formulation": "other"}):
            with self.subTest(kw=kw):
                p = self.select(**kw)
                self.assertEqual(p.returncode, 2)
                self.assertIn("invalid critical checkpoint evidence", p.stderr)
        b = self.result(checkpoint="delivery", approved=True)
        self.assertEqual(b["criticalCheckpoint"]["assignment"], "independent-review")

    def test_audit_does_not_require_delivery_or_multiple_owners(self):
        decision = self.result(checkpoint="audit", risks=("broad-surface",), approved=True)
        self.assertEqual(decision["taskClass"], "review")
        self.assertEqual(decision["role"], "architecture-reviewer")
        self.assertEqual(decision["resolvedProfile"], "astra-high")
        self.assertEqual(decision["criticalCheckpoint"]["assignment"], "independent-review")
        self.assertEqual(self.result(checkpoint="audit", risks=())["status"], "no-critical-checkpoint")
        self.assertEqual(self.select(checkpoint="plan", risks=("broad-surface",)).returncode, 2)

    def test_dissent_selects_extra_high(self):
        described = self.result(checkpoint="delivery", dissent=True, action="describe")
        self.assertEqual(described["status"], "available")
        self.assertEqual(described["criticalCheckpoint"]["requestedProfile"], "astra-xhigh")
        self.assertTrue(any(row["profile"] == "astra-xhigh" for row in described["options"]))
        self.assertIsNone(described["defaultInvocation"])
        self.assertEqual(self.result(checkpoint="delivery", dissent=True, approved=True)["resolvedProfile"],
                         "astra-xhigh")

    def test_high_complexity_selects_extra_high_directly_at_each_checkpoint(self):
        for checkpoint in ("diagnosis", "plan", "delivery"):
            with self.subTest(checkpoint=checkpoint):
                direct = self.result(checkpoint=checkpoint, complexity=["coupled-contracts"])
                self.assertEqual(direct["status"], "resolved", direct)
                self.assertEqual(direct["resolvedProfile"], "astra-xhigh")
                self.assertEqual(direct["criticalCheckpoint"]["complexityFactors"], ["coupled-contracts"])
                self.assertEqual(direct["invocation"]["reasoningEffort"], "xhigh")
                self.assertEqual(direct["invocation"]["model"], "gpt-6.3-astra")
                self.assertIsNone(direct["astraTaskAuthorization"])

    def test_complexity_does_not_create_risk_or_accept_untyped_evidence(self):
        for kw in ({"risks": (), "complexity": ["coupled-contracts"]}, {"complexity": "yes"}, {"complexity": ["arbitrary"]}):
            with self.subTest(kw=kw):
                failed = self.select(**kw)
                self.assertEqual(failed.returncode, 2)
                self.assertIn("invalid critical checkpoint evidence", failed.stderr)

    def test_unavailable_or_unapproved_never_downgrades(self):
        wrong_task = {"taskClass": "review", "model": "gpt-6.3-astra",
                      "scope": "review only", "approvalReference": "offline fixture"}
        invalid = "E_ORDINARY_NATIVE_SELECTION_INVALID"
        for kw, code, reason in (
            ({"extra": ("--astra-task-authorization-json", json.dumps(wrong_task))},
             invalid, "astra-task-authorization-mismatch"),
            ({"available": False}, invalid, "required-profile-unavailable"),
            ({"host": "unavailable"}, "E_ORDINARY_NATIVE_CONTROLS_UNAVAILABLE", None),
        ):
            with self.subTest(kw=kw):
                decision = self.result(approved=True, **kw)
                self.assertEqual(decision["status"], "denied", decision)
                self.assertEqual(decision["stableId"], code)
                if reason:
                    self.assertEqual(decision["configurationDiagnostic"]["reason"], reason)
                self.assertEqual(decision["fallback"], "none")
                self.assertNotIn("invocation", decision)

    def test_conflicting_task_authorization_is_not_replaced(self):
        flag = "--astra-task-authorization-json"
        grant = dict(taskClass="critical-design", model="gpt-6.3-astra", scope="offline", approvalReference="fixture")
        valid = json.dumps(grant)
        self.assertEqual(self.result(extra=(flag, valid))["astraTaskAuthorization"], grant)
        for extra in ((flag, json.dumps(dict(grant, taskClass="review")), flag, valid),
                      (flag, '{"taskClass":"review",' + valid[1:]), (flag, "null")):
            failed = self.select(extra=extra)
            self.assertEqual((failed.returncode, failed.stdout), (2, ""))
            self.assertNotIn("approvalReference", failed.stderr)

    def test_invalid_facts_and_override_are_errors(self):
        for kw in ({"digest": "wrong"}, {"risks": ("random",)}, {"dissent": True, "risks": ()},
                   {"extra": ("--requested-model", "gpt-6.2-sol", "--requested-effort", "high")}):
            with self.subTest(kw=kw):
                self.assertEqual(self.select(**kw).returncode, 2)


if __name__ == "__main__":
    unittest.main()

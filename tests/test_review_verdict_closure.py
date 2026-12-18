"""REVISE-closure discipline (decision 2026-07-16-review-verdict-closure, minimal slice).

Falsifiers accumulated across the 12-round design loop. The centerpiece is the REPLAY test:
this session's real precedent (reviewer returned REVISE; author fixed findings; mechanical
validator went green; author closed the gate himself) must FAIL mechanically until a valid
re-verification closer is appended.
"""

from __future__ import annotations

import importlib.util
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "validate_work_item_state", ROOT / "scripts" / "validate-work-item-state.py"
)
vws = importlib.util.module_from_spec(_SPEC)
sys.modules["validate_work_item_state"] = vws
_SPEC.loader.exec_module(vws)

STATUS_MD = """# Status

## Current state
open

## Active agents
- none

## Completed agents
- none

## Next action
n/a
"""


def _event(run_id: str, **over) -> dict:
    base = {
        "schemaVersion": 2,
        "runId": run_id,
        "workItem": "fixture-item",
        "role": "architecture-reviewer",
        "executionRole": "external-reviewer",
        "status": "completed",
        "gate": "none",
        "scope": ["fixture"],
        "startedAt": "2026-07-16T10:00:00Z",
        "updatedAt": "2026-07-16T10:00:00Z",
    }
    base.update(over)
    return base


def test_c3_target_profession_is_required_before_role_matching() -> None:
    target = _event("missing-profession-target", gate="REVISE", status="revise")
    closer = _event(
        "concrete-profession-closer", role="qa-engineer", executionRole="internal",
        gate="PASS", closesRunIds=[target["runId"]],
    )
    validity = (
        vws.LedgerEventValidityV1(False, vws.LedgerAuthorityV1(False, False, True, False, False)),
        vws.LedgerEventValidityV1(True, vws.LedgerAuthorityV1(False, False, False, True, False)),
    )
    for role in (None, "", " \t"):
        candidate_target = dict(target)
        candidate_closer = dict(closer)
        if role is None:
            candidate_target.pop("role")
        else:
            candidate_target["role"] = role
            candidate_closer["assignedRole"] = role
        errors = []
        open_revise, _ = vws._validate_closure_authority(
            vws._runtime_rows_from_events([candidate_target, candidate_closer]),
            errors, validity=validity,
        )
        assert any("C3-authority-fail" in error for error in errors), (role, errors)
        assert [event["runId"] for event in open_revise] == ["missing-profession-target"]

    errors = []
    open_revise, _ = vws._validate_closure_authority(
        vws._runtime_rows_from_events([
            target, {**closer, "assignedRole": "architecture-reviewer"},
        ]), errors, validity=validity,
    )
    assert errors == []
    assert open_revise == []


class ClosureFixture(unittest.TestCase):
    def _write(self, events: list[dict]) -> Path:
        import json

        root = Path(tempfile.mkdtemp())
        td = root / "work-items" / "active" / "fixture-item"
        td.mkdir(parents=True)
        (td / "status.md").write_text(STATUS_MD, encoding="utf-8")
        # PASS-gate events require their artifact to exist inside the work item.
        (td / "design.md").write_text("fixture artifact\n", encoding="utf-8")
        (td / "a.md").write_text("fixture artifact\n", encoding="utf-8")
        (td / "b.md").write_text("fixture artifact\n", encoding="utf-8")
        with (td / "agent-runs.jsonl").open("w", encoding="utf-8") as fh:
            for e in events:
                fh.write(json.dumps(e) + "\n")
        return td

    def _validate(self, events: list[dict], strict: bool = True) -> list[str]:
        item = self._write(events)
        return vws.validate_work_item(item, strict_revise=strict)

    # ---------- THE REPLAY (acceptance case 3) ----------

    def test_replay_precedent_fails_until_valid_closer(self) -> None:
        revise = _event(
            "run-00000001-revise",
            gate="REVISE",
            status="revise",
            artifact="design.md",
            lane="architecture-deep",
            effort="xhigh",
            provider="codex",
            findingClass="correctness",
        )
        # Author fixed the findings; the mechanical validator is green; a validator-run
        # PASS event WITHOUT a closure relation must NOT discharge the obligation.
        validator_green = _event(
            "run-00000002-qagreen",
            gate="PASS",
            role="qa-engineer",
            executionRole="internal",
            artifact="agent-runs.jsonl",
            evidence=[{"kind": "command", "ref": "validate-skill-pack.sh = PASS"}],
        )
        errors = self._validate([revise, validator_green])
        self.assertTrue(any("open REVISE obligation" in e for e in errors), errors)

        # A QA PASS naming the runId still fails: even with matching artifact/lane it has
        # no authority over the architecture angle (C3). (With a mismatched artifact it
        # fails even earlier on the artifact rule — also verified, defense in depth.)
        qa_close = dict(
            validator_green,
            runId="run-00000003-qaclose",
            closesRunIds=["run-00000001-revise"],
            artifact="design.md",
            lane="architecture-deep",
        )
        errors = self._validate([revise, qa_close])
        self.assertTrue(any("(C3)" in e and "authority" in e for e in errors), errors)
        qa_wrong_artifact = dict(qa_close, runId="run-00000003b-wrongart", artifact="agent-runs.jsonl")
        errors = self._validate([revise, qa_wrong_artifact])
        self.assertTrue(any("artifact" in e and "(C3)" in e for e in errors), errors)

        # The SAME angle re-verifying with an explicit closure relation discharges it.
        real_close = _event(
            "run-00000004-reclose",
            gate="PASS",
            artifact="design.md",
            lane="architecture-deep",
            effort="xhigh",
            provider="codex",
            closesRunIds=["run-00000001-revise"],
            evidence=[{"kind": "review", "ref": ".scratch/codex-prompts/re-review.out"}],
        )
        errors = self._validate([revise, real_close])
        self.assertEqual(errors, [], errors)

    # ---------- closure relation rules ----------

    def test_c1_forward_reference_fails(self) -> None:
        closer = _event(
            "run-00000010-closer",
            gate="PASS",
            artifact="design.md",
            closesRunIds=["run-00000011-later"],
            evidence=[{"kind": "review", "ref": "x"}],
        )
        revise = _event("run-00000011-later", gate="REVISE", status="revise", artifact="design.md")
        errors = self._validate([closer, revise])
        self.assertTrue(any("(C1)" in e for e in errors), errors)

    def test_c2_non_revise_target_fails(self) -> None:
        plain = _event("run-00000020-plain", gate="advisory")
        closer = _event(
            "run-00000021-closer",
            gate="PASS",
            artifact="design.md",
            closesRunIds=["run-00000020-plain"],
            evidence=[{"kind": "review", "ref": "x"}],
        )
        errors = self._validate([plain, closer])
        self.assertTrue(any("(C2)" in e for e in errors), errors)

    def test_c2_double_discharge_fails(self) -> None:
        revise = _event("run-00000030-revise", gate="REVISE", status="revise", artifact="a.md")
        c1 = _event(
            "run-00000031-c1", gate="PASS", artifact="a.md",
            closesRunIds=["run-00000030-revise"], evidence=[{"kind": "review", "ref": "x"}],
        )
        c2 = _event(
            "run-00000032-c2", gate="PASS", artifact="a.md",
            closesRunIds=["run-00000030-revise"], evidence=[{"kind": "review", "ref": "x"}],
        )
        errors = self._validate([revise, c1, c2])
        self.assertTrue(any("already discharged" in e for e in errors), errors)

    def test_c3_artifact_and_lane_mismatch_fail(self) -> None:
        revise = _event(
            "run-00000040-revise", gate="REVISE", status="revise",
            artifact="a.md", lane="architecture-deep",
        )
        wrong_artifact = _event(
            "run-00000041-wart", gate="PASS", artifact="b.md", lane="architecture-deep",
            closesRunIds=["run-00000040-revise"], evidence=[{"kind": "review", "ref": "x"}],
        )
        errors = self._validate([revise, wrong_artifact])
        self.assertTrue(any("artifact" in e and "(C3)" in e for e in errors), errors)

        wrong_lane = _event(
            "run-00000042-wlane", gate="PASS", artifact="a.md", lane="security-adversarial",
            closesRunIds=["run-00000040-revise"], evidence=[{"kind": "review", "ref": "x"}],
        )
        errors = self._validate([revise, wrong_lane])
        self.assertTrue(any("lane" in e and "(C3)" in e for e in errors), errors)

    def test_c3_descriptive_cross_run_effort_is_not_authority(self) -> None:
        revise = _event(
            "run-00000050-revise", gate="REVISE", status="revise",
            artifact="a.md", effort="xhigh", provider="codex",
        )
        weak = _event(
            "run-00000051-weak", gate="PASS", artifact="a.md", effort="high", provider="codex",
            closesRunIds=["run-00000050-revise"], evidence=[{"kind": "review", "ref": "x"}],
        )
        errors = self._validate([revise, weak])
        self.assertEqual(errors, [])

    def test_c3_lead_main_requires_truthful_qa_reviewed_role(self) -> None:
        target = _event(
            "run-lead-main-revise", role="lead", executionRole="main",
            gate="REVISE", status="revise", artifact="design.md",
            lane="qa", effort="medium", provider="codex",
        )
        closer = _event(
            "run-qa-lead-closer", role="qa-engineer", executionRole="internal",
            gate="PASS", artifact="design.md", lane="qa", effort="medium",
            provider="codex", reviewedRole="lead",
            closesRunIds=[target["runId"]],
            evidence=[{"kind": "review", "ref": "qa re-verification"}],
        )
        self.assertEqual(self._validate([target, closer]), [])
        for changes in (
            {"reviewedRole": None},
            {"assignedRole": "lead", "reviewedRole": None},
            {"assignedRole": "lead"},
            {"role": "lead", "executionRole": "main"},
            {"role": "architecture-reviewer"},
        ):
            candidate = {**closer, **changes}
            if candidate.get("reviewedRole") is None:
                candidate.pop("reviewedRole", None)
            errors = self._validate([target, candidate])
            self.assertTrue(any("C3-reviewed-role-fail" in error for error in errors), errors)

    # ---------- typed waiver ----------

    def test_waiver_shape_and_protected_boundary(self) -> None:
        revise = _event(
            "run-00000060-revise", gate="REVISE", status="revise",
            artifact="a.md", findingClass="publication-safety",
        )
        waiver = _event(
            "run-00000061-waiver", gate="WAIVED:user", status="completed",
            closesRunIds=["run-00000060-revise"],
            evidence=[{"kind": "manual-check", "ref": "operator said: ship run-00000060-revise and run-00000062-rev2 with known issue"}],
        )
        errors = self._validate([revise, waiver])
        self.assertTrue(any("(C5)" in e for e in errors), errors)  # protected class -> non-waivable

        ordinary = dict(revise, runId="run-00000062-rev2", findingClass="correctness")
        waiver2 = dict(waiver, runId="run-00000063-waiv2", closesRunIds=["run-00000062-rev2"])
        errors = self._validate([ordinary, waiver2])
        self.assertEqual(errors, [], errors)  # legitimate operator waiver needs no reviewer role

        bad_status = dict(waiver2, runId="run-00000064-bad", status="cancelled")
        errors = self._validate([ordinary, bad_status])
        self.assertTrue(any("WAIVED:user requires completed status" in e for e in errors), errors)

        no_evidence = dict(waiver2, runId="run-00000065-noev")
        no_evidence.pop("evidence")
        errors = self._validate([ordinary, no_evidence])
        self.assertTrue(any("manual-check" in e for e in errors), errors)

    def test_security_reviewer_waiver_discharges_unclassified_finding(self) -> None:
        revise = _event(
            "run-00000066-unclassified",
            gate="REVISE",
            status="revise",
            artifact="a.md",
        )
        waiver = _event(
            "run-00000067-secwaive",
            role="security-reviewer",
            executionRole="external-reviewer",
            gate="WAIVED:security-reviewer",
            status="completed",
            artifact="a.md",
            closesRunIds=["run-00000066-unclassified"],
            evidence=[{
                "kind": "manual-check",
                "ref": "security-reviewer waives run-00000066-unclassified",
            }],
        )

        errors = self._validate([revise, waiver])

        self.assertEqual(errors, [], errors)

    def test_security_reviewer_waiver_accepts_assigned_role_authority(self) -> None:
        revise = _event(
            "run-00000068-protected",
            gate="REVISE",
            status="revise",
            artifact="a.md",
            findingClass="security",
        )
        waiver = _event(
            "run-00000069-secwaive",
            role="external-reviewer",
            assignedRole="security-reviewer",
            executionRole="external-reviewer",
            gate="WAIVED:security-reviewer",
            status="completed",
            artifact="a.md",
            closesRunIds=["run-00000068-protected"],
            evidence=[{
                "kind": "manual-check",
                "ref": "security-reviewer waives run-00000068-protected",
            }],
        )

        errors = self._validate([revise, waiver])

        self.assertEqual(errors, [], errors)

    def test_security_reviewer_waiver_rejects_classified_non_protected_targets(self) -> None:
        for suffix, finding_class in (
            ("correctness", "correctness"),
            ("performance", "performance"),
            ("other", "other"),
        ):
            with self.subTest(finding_class=finding_class):
                target_id = f"run-secscope-{suffix}"
                revise = _event(
                    target_id,
                    gate="REVISE",
                    status="revise",
                    artifact="a.md",
                    findingClass=finding_class,
                )
                waiver = _event(
                    f"run-secwaive-{suffix}",
                    role="security-reviewer",
                    executionRole="internal",
                    gate="WAIVED:security-reviewer",
                    status="completed",
                    artifact="a.md",
                    closesRunIds=[target_id],
                    evidence=[{
                        "kind": "manual-check",
                        "ref": f"security-reviewer waives {target_id}",
                    }],
                )

                errors = self._validate([revise, waiver])

                self.assertTrue(
                    any(
                        "WAIVED:security-reviewer" in error
                        and "findingClass" in error
                        for error in errors
                    ),
                    errors,
                )
                self.assertTrue(
                    any(target_id in error and "open REVISE obligation" in error for error in errors),
                    errors,
                )

    def test_security_reviewer_waiver_rejects_main_execution_role(self) -> None:
        target_id = "run-seclane-main-target"
        revise = _event(
            target_id,
            gate="REVISE",
            status="revise",
            artifact="a.md",
            findingClass="security",
        )
        waiver = _event(
            "run-seclane-main-waiver",
            role="security-reviewer",
            executionRole="main",
            gate="WAIVED:security-reviewer",
            status="completed",
            artifact="a.md",
            closesRunIds=[target_id],
            evidence=[{
                "kind": "manual-check",
                "ref": f"security-reviewer waives {target_id}",
            }],
        )

        errors = self._validate([revise, waiver])

        self.assertTrue(
            any(
                "WAIVED:security-reviewer" in error
                and "executionRole" in error
                and "reviewer-side" in error
                for error in errors
            ),
            errors,
        )
        self.assertTrue(
            any(target_id in error and "open REVISE obligation" in error for error in errors),
            errors,
        )

    def test_security_reviewer_waiver_rejects_consultant_execution_role(self) -> None:
        target_id = "run-seclane-consultant-target"
        revise = _event(
            target_id,
            gate="REVISE",
            status="revise",
            artifact="a.md",
            findingClass="publication-safety",
        )
        waiver = _event(
            "run-seclane-consultant-waiver",
            role="external-reviewer",
            assignedRole="security-reviewer",
            executionRole="consultant",
            gate="WAIVED:security-reviewer",
            status="completed",
            artifact="a.md",
            closesRunIds=[target_id],
            evidence=[{
                "kind": "manual-check",
                "ref": f"security-reviewer waives {target_id}",
            }],
        )

        errors = self._validate([revise, waiver])

        self.assertTrue(
            any(
                "WAIVED:security-reviewer" in error
                and "executionRole" in error
                and "reviewer-side" in error
                for error in errors
            ),
            errors,
        )
        self.assertTrue(
            any(target_id in error and "open REVISE obligation" in error for error in errors),
            errors,
        )

    def test_security_reviewer_waiver_requires_existing_artifact(self) -> None:
        for suffix, artifact in (
            ("omitted", None),
            ("empty", ""),
            ("missing", "missing-security-waiver-artifact.md"),
        ):
            with self.subTest(artifact=artifact):
                target_id = f"run-secartifact-{suffix}-target"
                revise = _event(
                    target_id,
                    gate="REVISE",
                    status="revise",
                    artifact="a.md",
                    findingClass="security",
                )
                waiver_fields = {
                    "role": "security-reviewer",
                    "executionRole": "internal",
                    "gate": "WAIVED:security-reviewer",
                    "status": "completed",
                    "closesRunIds": [target_id],
                    "evidence": [{
                        "kind": "manual-check",
                        "ref": f"security-reviewer waives {target_id}",
                    }],
                }
                if artifact is not None:
                    waiver_fields["artifact"] = artifact
                waiver = _event(f"run-secartifact-{suffix}-waiver", **waiver_fields)

                errors = self._validate([revise, waiver])

                self.assertTrue(
                    any(
                        "WAIVED:security-reviewer" in error
                        and "artifact" in error
                        for error in errors
                    ),
                    errors,
                )
                self.assertTrue(
                    any(target_id in error and "open REVISE obligation" in error for error in errors),
                    errors,
                )

    def test_security_reviewer_waiver_accepts_internal_reviewer_for_protected_and_unclassified_targets(self) -> None:
        for suffix, finding_class in (
            ("publication", "publication-safety"),
            ("security", "security"),
            ("unclassified", None),
        ):
            with self.subTest(finding_class=finding_class):
                target_id = f"run-secinternal-{suffix}-target"
                revise_fields = {
                    "gate": "REVISE",
                    "status": "revise",
                    "artifact": "a.md",
                }
                if finding_class is not None:
                    revise_fields["findingClass"] = finding_class
                revise = _event(target_id, **revise_fields)
                waiver = _event(
                    f"run-secinternal-{suffix}-waiver",
                    role="security-reviewer",
                    executionRole="internal",
                    gate="WAIVED:security-reviewer",
                    status="completed",
                    artifact="a.md",
                    closesRunIds=[target_id],
                    evidence=[{
                        "kind": "manual-check",
                        "ref": f"security-reviewer waives {target_id}",
                    }],
                )

                errors = self._validate([revise, waiver])

                self.assertEqual(errors, [], errors)

    def test_security_reviewer_waiver_rejects_non_security_role(self) -> None:
        revise = _event(
            "run-0000006a-protected",
            gate="REVISE",
            status="revise",
            artifact="a.md",
            findingClass="publication-safety",
        )
        waiver = _event(
            "run-0000006b-badwaive",
            role="architecture-reviewer",
            assignedRole="architecture-reviewer",
            gate="WAIVED:security-reviewer",
            status="completed",
            closesRunIds=["run-0000006a-protected"],
            evidence=[{
                "kind": "manual-check",
                "ref": "architecture-reviewer waives run-0000006a-protected",
            }],
        )

        errors = self._validate([revise, waiver])

        self.assertTrue(
            any("WAIVED:security-reviewer" in e and "authority" in e for e in errors),
            errors,
        )
        self.assertTrue(
            any(
                "run-0000006a-protected" in e and "open REVISE obligation" in e
                for e in errors
            ),
            errors,
        )

    def test_security_reviewer_waiver_general_invalidity_keeps_target_open(self) -> None:
        target_id = "run-prefix-target-revise"
        revise = _event(
            target_id,
            gate="REVISE",
            status="revise",
            artifact="a.md",
            lane="security-adversarial",
            findingClass="security",
        )
        base_waiver = _event(
            "run-prefix-base-waiver",
            role="security-reviewer",
            executionRole="internal",
            gate="WAIVED:security-reviewer",
            status="completed",
            artifact="a.md",
            closesRunIds=[target_id],
            evidence=[{
                "kind": "manual-check",
                "ref": f"security-reviewer waives {target_id}",
            }],
        )
        expected_open = (
            "open REVISE obligation: run-prefix-target-revise "
            "(lane='security-adversarial', artifact='a.md') — closes only on "
            "re-verification PASS (closesRunIds) or a typed disposition, never on "
            "author belief or validator green"
        )
        cases = (
            (
                "scope empty",
                "run-prefix-scope-waiver",
                {"scope": []},
                "run-prefix-scope-waiver: scope must be a non-empty list",
            ),
            (
                "schemaVersion 99",
                "run-prefix-schema-waiver",
                {"schemaVersion": 99},
                "run-prefix-schema-waiver: schemaVersion must be 1 or 2",
            ),
            (
                "evidence[2].extra",
                "run-prefix-evidence-waiver",
                {
                    "evidence": [
                        {
                            "kind": "manual-check",
                            "ref": f"security-reviewer waives {target_id}",
                        },
                        {
                            "kind": "review",
                            "ref": "security-reviewer evidence review",
                            "extra": "invalid",
                        },
                    ],
                },
                "run-prefix-evidence-waiver: evidence[2] has unexpected field: extra",
            ),
        )

        for case, run_id, overrides, expected_error in cases:
            with self.subTest(case=case):
                waiver = dict(base_waiver, runId=run_id, **overrides)

                errors = self._validate([revise, waiver])

                self.assertIn(expected_error, errors)
                self.assertIn(expected_open, errors)

    def test_security_reviewer_waiver_mixed_target_set_is_atomic(self) -> None:
        protected_id = "run-atomic-protected-target"
        correctness_id = "run-atomic-correctness-target"
        protected = _event(
            protected_id,
            gate="REVISE",
            status="revise",
            artifact="a.md",
            lane="security-protected",
            findingClass="security",
        )
        correctness = _event(
            correctness_id,
            gate="REVISE",
            status="revise",
            artifact="design.md",
            lane="correctness-nonprotected",
            findingClass="correctness",
        )
        expected_protected_open = (
            "open REVISE obligation: run-atomic-protected-target "
            "(lane='security-protected', artifact='a.md') — closes only on "
            "re-verification PASS (closesRunIds) or a typed disposition, never on "
            "author belief or validator green"
        )
        expected_correctness_open = (
            "open REVISE obligation: run-atomic-correctness-target "
            "(lane='correctness-nonprotected', artifact='design.md') — closes only on "
            "re-verification PASS (closesRunIds) or a typed disposition, never on "
            "author belief or validator green"
        )

        for order_name, target_order in (
            ("protected-first", [protected_id, correctness_id]),
            ("correctness-first", [correctness_id, protected_id]),
        ):
            with self.subTest(order=order_name):
                waiver_id = f"run-atomic-{order_name}-waiver"
                waiver = _event(
                    waiver_id,
                    role="security-reviewer",
                    executionRole="internal",
                    gate="WAIVED:security-reviewer",
                    status="completed",
                    artifact="a.md",
                    closesRunIds=target_order,
                    evidence=[{
                        "kind": "manual-check",
                        "ref": (
                            f"security-reviewer waives {protected_id} and "
                            f"{correctness_id}"
                        ),
                    }],
                )
                telemetry: dict[str, int] = {}

                errors = vws.validate_work_item(
                    self._write([protected, correctness, waiver]),
                    telemetry=telemetry,
                )

                self.assertIn(
                    f"{waiver_id}: WAIVED:security-reviewer findingClass dimension "
                    f"cannot discharge {correctness_id}: classified non-protected "
                    "findingClass 'correctness'",
                    errors,
                )
                self.assertIn(expected_protected_open, errors)
                self.assertIn(expected_correctness_open, errors)
                self.assertEqual(telemetry.get("closure-accepted", 0), 0, telemetry)

    def test_security_reviewer_waiver_duplicate_target_identity_is_atomic(self) -> None:
        target_id = "run-atomic-duplicate-target"
        protected = _event(
            target_id,
            gate="REVISE",
            status="revise",
            artifact="a.md",
            lane="duplicate-protected-position",
            findingClass="security",
        )
        correctness = _event(
            target_id,
            gate="REVISE",
            status="revise",
            artifact="design.md",
            lane="duplicate-correctness-position",
            findingClass="correctness",
        )
        waiver_id = "run-atomic-duplicate-waiver"
        waiver = _event(
            waiver_id,
            role="security-reviewer",
            executionRole="internal",
            gate="WAIVED:security-reviewer",
            status="completed",
            artifact="a.md",
            closesRunIds=[target_id],
            evidence=[{
                "kind": "manual-check",
                "ref": f"security-reviewer waives {target_id}",
            }],
        )
        telemetry: dict[str, int] = {}

        errors = vws.validate_work_item(
            self._write([protected, correctness, waiver]),
            telemetry=telemetry,
        )

        self.assertIn(f"duplicate runId: {target_id}", errors)
        self.assertIn(
            f"{waiver_id}: WAIVED:security-reviewer target identity dimension "
            f"requires exactly one ledger event for {target_id}; found 2",
            errors,
        )
        # A nonunique identity is denied before it can enter the typed
        # revise-target authority set. The duplicate and exact waiver target-count
        # diagnostics remain fail-closed; inventing two open-authority positions
        # would contradict the five-axis reader contract.
        self.assertFalse(
            any(
                error.startswith(
                    "open REVISE obligation: run-atomic-duplicate-target"
                )
                for error in errors
            ),
            errors,
        )
        self.assertEqual(telemetry.get("closure-accepted", 0), 0, telemetry)

    # ---------- lifecycle ----------

    def test_lifecycle_terminal_rules(self) -> None:
        launch = _event("run-00000070-launch", eventKind="launch", status="running")
        term = _event(
            "run-00000071-term", eventKind="terminal", launchRunId="run-00000070-launch",
            status="blocked", gate="none",
        )
        errors = self._validate([launch, term], strict=False)
        self.assertEqual(errors, [], errors)

        dangling = dict(term, runId="run-00000072-dang", launchRunId="run-00000099-nope")
        errors = self._validate([launch, dangling], strict=False)
        self.assertTrue(any("does not reference an earlier event" in e for e in errors), errors)

        dup = dict(term, runId="run-00000073-dup")
        errors = self._validate([launch, term, dup], strict=False)
        self.assertTrue(any("duplicate terminal" in e for e in errors), errors)

        no_launch_field = _event("run-00000074-nolaunch", eventKind="terminal", status="blocked")
        errors = self._validate([no_launch_field], strict=False)
        self.assertTrue(any("requires launchRunId" in e for e in errors), errors)

    # ---------- Terra impl-review falsifiers (round: implementation diff) ----------

    def test_author_side_closer_fails(self) -> None:
        # The founding failure mode itself: the AUTHOR (executionRole main) closing
        # a reviewer's REVISE. C3 requires a reviewer-side closer.
        revise = _event("run-00000100-revise", gate="REVISE", status="revise", artifact="a.md")
        author_close = _event(
            "run-00000101-author", gate="PASS", artifact="a.md",
            executionRole="main",
            closesRunIds=["run-00000100-revise"], evidence=[{"kind": "review", "ref": "x"}],
        )
        errors = self._validate([revise, author_close])
        self.assertTrue(any("reviewer-side" in e and "(C3)" in e for e in errors), errors)

    def test_optional_cross_run_effort_may_be_omitted(self) -> None:
        revise = _event(
            "run-00000110-revise", gate="REVISE", status="revise",
            artifact="a.md", effort="xhigh", provider="codex",
        )
        no_effort = _event(
            "run-00000111-noeff", gate="PASS", artifact="a.md", provider="codex",
            closesRunIds=["run-00000110-revise"], evidence=[{"kind": "review", "ref": "x"}],
        )
        errors = self._validate([revise, no_effort])
        self.assertEqual(errors, [])

    def test_unclassified_finding_is_not_user_waivable(self) -> None:
        revise = _event("run-00000120-revise", gate="REVISE", status="revise", artifact="a.md")
        waiver = _event(
            "run-00000121-waiver", gate="WAIVED:user", status="completed",
            closesRunIds=["run-00000120-revise"],
            evidence=[{"kind": "manual-check", "ref": "operator authorized run-00000120-revise"}],
        )
        errors = self._validate([revise, waiver])
        self.assertTrue(any("unclassified" in e and "(C5)" in e for e in errors), errors)

    def test_unsettled_launch_blocks_strict_mode(self) -> None:
        launch = _event("run-00000130-launch", eventKind="launch", status="running")
        errors = self._validate([launch], strict=True)
        self.assertTrue(any("unsettled launch" in e for e in errors), errors)
        errors = self._validate([launch], strict=False)
        self.assertEqual(errors, [], errors)

    def test_waiver_evidence_must_name_targets(self) -> None:
        # Sol impl-gate: unrelated authorization text is not authority — the
        # manual-check ref must NAME the exact runIds it waives.
        revise = _event("run-00000150-revise", gate="REVISE", status="revise",
                        artifact="a.md", findingClass="correctness")
        unbound = _event(
            "run-00000151-unbound", gate="WAIVED:user", status="completed",
            closesRunIds=["run-00000150-revise"],
            evidence=[{"kind": "manual-check", "ref": "unrelated checklist completed"}],
        )
        errors = self._validate([revise, unbound])
        self.assertTrue(any("target-bound" in e for e in errors), errors)

    def test_waiver_evidence_prefix_collision_fails(self) -> None:
        # Sol impl-gate r2: evidence naming run-X-extra must not authorize run-X.
        revise = _event("run-00000160-target", gate="REVISE", status="revise",
                        artifact="a.md", findingClass="correctness")
        prefixy = _event(
            "run-00000161-prefix", gate="WAIVED:user", status="completed",
            closesRunIds=["run-00000160-target"],
            evidence=[{"kind": "manual-check", "ref": "operator waives run-00000160-target-extra only"}],
        )
        errors = self._validate([revise, prefixy])
        self.assertTrue(any("target-bound" in e for e in errors), errors)

    def test_advisory_roles_cannot_close(self) -> None:
        # consultant is advisory-only (governance); brigade is a dispatch surface.
        revise = _event("run-00000140-revise", gate="REVISE", status="revise", artifact="a.md")
        for exec_role in ("consultant", "external-brigade", "main"):
            closer = _event(
                f"run-00000141-{exec_role[:6]}", gate="PASS", artifact="a.md",
                executionRole=exec_role,
                closesRunIds=["run-00000140-revise"], evidence=[{"kind": "review", "ref": "x"}],
            )
            errors = self._validate([revise, closer])
            self.assertTrue(
                any("reviewer-side" in e and "(C3)" in e for e in errors),
                (exec_role, errors),
            )

    # ---------- schema epoch ----------

    def test_v2_fields_on_v1_event_fail(self) -> None:
        v1 = _event("run-00000080-v1", schemaVersion=1, lane="architecture-deep")
        errors = self._validate([v1], strict=False)
        self.assertTrue(any("requires schemaVersion 2" in e for e in errors), errors)

    def test_v1_revise_does_not_trip_strict_mode(self) -> None:
        # Pre-existing v1 ledgers migrate by hand (fable minimal-slice gate); strict
        # open-REVISE applies to v2 events only.
        v1_revise = _event("run-00000090-v1rev", schemaVersion=1, gate="REVISE", status="revise")
        errors = self._validate([v1_revise], strict=True)
        self.assertEqual(errors, [], errors)


if __name__ == "__main__":
    unittest.main()


class ArtifactResolutionFixture(unittest.TestCase):
    """A review's artifact is usually a REPOSITORY file, not a copy inside the item.

    Live incident (2026-07-17): an adversarial reviewer returned `GATE: PASS` for
    `scripts/maintenance/cleanup.py`; the wrapper's terminal append was REJECTED with
    `artifact does not exist: scripts/maintenance/cleanup.py` because the validator
    resolved the artifact only against the work-item directory. The verdict was dropped
    and the obligation stayed open — the machinery silently refused to record the very
    event it exists to demand.
    """

    def _repo(self) -> tuple[Path, Path]:
        """A realistic layout: <root>/work-items/active/<item> plus a repo file."""
        import json

        root = Path(tempfile.mkdtemp())
        item = root / "work-items" / "active" / "2026-07-17-fixture"
        item.mkdir(parents=True)
        (item / "status.md").write_text(STATUS_MD, encoding="utf-8")
        (item / "design.md").write_text("work-item-local artifact\n", encoding="utf-8")
        engine = root / "scripts" / "maintenance" / "cleanup.py"
        engine.parent.mkdir(parents=True)
        engine.write_text("# repository artifact under review\n", encoding="utf-8")
        return root, item

    def _write_events(self, item: Path, events: list[dict]) -> None:
        import json

        with (item / "agent-runs.jsonl").open("w", encoding="utf-8") as fh:
            for e in events:
                fh.write(json.dumps(e) + "\n")

    def test_pass_closer_on_a_repository_artifact_is_recordable(self) -> None:
        root, item = self._repo()
        revise = _event(
            "run-repoart-revise",
            gate="REVISE",
            status="revise",
            artifact="scripts/maintenance/cleanup.py",
            lane="impl-adversarial",
            effort="high",
            provider="codex",
            findingClass="correctness",
        )
        closer = _event(
            "run-repoart-pass",
            gate="PASS",
            artifact="scripts/maintenance/cleanup.py",
            lane="impl-adversarial",
            effort="high",
            provider="codex",
            closesRunIds=["run-repoart-revise"],
            evidence=[{"kind": "review", "ref": ".scratch/x.out"}],
        )
        self._write_events(item, [revise, closer])

        errors = vws.validate_work_item(item)

        self.assertEqual(errors, [], f"repo-root artifact must resolve: {errors}")

    def test_work_item_local_artifact_still_resolves(self) -> None:
        root, item = self._repo()
        closer = _event(
            "run-localart-pass",
            gate="PASS",
            artifact="design.md",
            lane="architecture-deep",
            effort="xhigh",
            provider="codex",
            evidence=[{"kind": "review", "ref": ".scratch/x.out"}],
        )
        self._write_events(item, [closer])

        errors = vws.validate_work_item(item)

        self.assertEqual(errors, [], f"work-item-local artifact must still resolve: {errors}")

    def test_missing_artifact_still_fails(self) -> None:
        root, item = self._repo()
        closer = _event(
            "run-noart-pass",
            gate="PASS",
            artifact="scripts/maintenance/does-not-exist.py",
            lane="impl-adversarial",
            effort="high",
            provider="codex",
            evidence=[{"kind": "review", "ref": ".scratch/x.out"}],
        )
        self._write_events(item, [closer])

        errors = vws.validate_work_item(item)

        self.assertTrue(
            any("artifact does not exist" in e for e in errors),
            f"a genuinely missing artifact must still fail: {errors}",
        )

    def test_artifact_escaping_both_roots_fails(self) -> None:
        root, item = self._repo()
        closer = _event(
            "run-escape-pass",
            gate="PASS",
            artifact="../../../../etc/passwd",
            lane="impl-adversarial",
            effort="high",
            provider="codex",
            evidence=[{"kind": "review", "ref": ".scratch/x.out"}],
        )
        self._write_events(item, [closer])

        errors = vws.validate_work_item(item)

        self.assertTrue(errors, "an artifact escaping the repository must fail")


# Recovery guards. Each expectation is literal and kills a distinct mutation in
# the typed recovery reducer: target selection, digest binding, whole-event
# invalidation, raw identity, lifecycle reopening, or per-event fatality.
def _recovery(run_id: str, target: dict, target_line: bytes, **over: object) -> dict:
    event = _event(
        run_id,
        role="lead",
        executionRole="main",
        status="completed",
        gate="none",
        scope=["ledger-recovery:closure-invalidation"],
        eventKind="closure-invalidation",
        invalidatesRunId=target["runId"],
        invalidatesEventSha256=hashlib.sha256(target_line).hexdigest(),
        evidence=[{"kind": "manual-check", "ref": f"{target['runId']} {hashlib.sha256(target_line).hexdigest()}"}],
    )
    event.update(over)
    return event


def _recovery_errors(events: list[dict]) -> tuple[list[str], dict[str, int]]:
    root = Path(tempfile.mkdtemp())
    item = root / "work-items" / "active" / "fixture-item"
    item.mkdir(parents=True)
    (item / "status.md").write_text(STATUS_MD, encoding="utf-8")
    (item / "design.md").write_text("fixture artifact\n", encoding="utf-8")
    lines = [json.dumps(event, ensure_ascii=False, separators=(",", ":")).encode("utf-8") for event in events]
    (item / "agent-runs.jsonl").write_bytes(b"\n".join(lines) + b"\n")
    telemetry: dict[str, int] = {}
    return vws.validate_work_item(item, telemetry=telemetry), telemetry


def _invalid_author_closer(target_id: str, run_id: str = "run-invalid-author-closer") -> dict:
    return _event(
        run_id,
        gate="PASS",
        role="architecture-reviewer",
        executionRole="main",
        artifact="design.md",
        lane="architecture",
        effort="high",
        provider="codex",
        closesRunIds=[target_id],
        evidence=[{"kind": "review", "ref": "author self-close"}],
    )


def _revise(run_id: str = "run-recovery-revise") -> dict:
    return _event(run_id, gate="REVISE", status="revise", artifact="design.md", lane="architecture", effort="high", provider="codex", findingClass="correctness")


def test_closure_recovery_preserves_existing_c1_c5_matrix() -> None:
    target = _revise()
    bad = _invalid_author_closer(target["runId"])
    bad_line = json.dumps(bad, ensure_ascii=False, separators=(",", ":")).encode()
    recovery = _recovery("run-recovery-control-01", bad, bad_line)
    independent = _event("run-independent-c1", gate="PASS", artifact="design.md", closesRunIds=["run-missing-target"], evidence=[{"kind": "review", "ref": "x"}])
    errors, _ = _recovery_errors([target, bad, recovery, independent])
    assert any("run-missing-target" in error and "(C1)" in error for error in errors), errors
    assert not any(bad["runId"] in error and "(C3)" in error for error in errors), errors


def test_closure_recovery_does_not_reuse_run_id() -> None:
    target = _revise()
    bad = _invalid_author_closer(target["runId"])
    line = json.dumps(bad, ensure_ascii=False, separators=(",", ":")).encode()
    recovery = _recovery("run-recovery-control-02", bad, line)
    duplicate = dict(_event(bad["runId"].upper()), gate="none")
    errors, telemetry = _recovery_errors([target, bad, recovery, duplicate])
    assert any("duplicate runId" in error for error in errors), errors
    assert telemetry.get("recovery-accepted") == 1, telemetry


def test_closure_recovery_preserves_scratch_ownership_checks(tmp_path, capsys) -> None:
    import pytest

    target = _revise()
    bad = _invalid_author_closer(target["runId"])
    line = json.dumps(bad, ensure_ascii=False, separators=(",", ":")).encode()
    recovery = _recovery("run-recovery-control-03", bad, line)
    launch = _event("run-scratch-launch", eventKind="launch", status="running")
    terminal = _event("run-scratch-bad", eventKind="terminal", launchRunId=launch["runId"],
                      gate="PASS", artifact="design.md", evidence=[{"kind": "review", "ref": "x"}])
    item = tmp_path / "work-items" / "active" / "fixture-item"
    item.mkdir(parents=True)
    (item / "status.md").write_text(STATUS_MD, encoding="utf-8")
    (item / "design.md").write_text("fixture artifact\n", encoding="utf-8")
    ledger = item / "agent-runs.jsonl"
    proof_entry = {
        "entryId": "report", "path": f".scratch/work-items/{item.name}/{terminal['runId']}/report",
        "disposition": "delete", "reason": "test evidence", "canonicalPointer": "design.md",
        "proof": {"kind": []},
    }
    shape_error = "scratchEvidence must be a non-empty bounded list"
    cases = [(value, shape_error) for value in ("not-a-list", None, 17, [])]
    cases.append(([proof_entry], "scratchEvidence[1].proof has invalid kind"))
    lifecycle = vws.load_lifecycle_owner()

    def snapshot():
        return {path: path.read_bytes() if path.is_file() else None for path in tmp_path.rglob("*")}

    for entries, diagnostic in cases:
        malformed = dict(terminal, scratchEvidence=entries)
        raw = "".join(json.dumps(row, separators=(",", ":")) + "\n"
                      for row in (target, bad, recovery, launch, malformed)).encode("utf-8")
        ledger.write_bytes(raw)
        before = snapshot()
        assert vws.main(["--work-item", str(item), "--obligations-json", "--telemetry"]) == 1
        payload = json.loads(capsys.readouterr().out)
        assert payload["result"] == "FAIL"
        assert payload["ledgerSha256"] == hashlib.sha256(raw).hexdigest()
        assert any(f"{terminal['runId']}: {diagnostic}" in value for value in payload["diagnostics"])
        assert [row["runId"] for row in payload["obligations"]["openLaunches"]] == [launch["runId"]]
        assert payload["telemetry"].get("recovery-accepted") == 1, payload["telemetry"]
        if not isinstance(entries, list):
            with pytest.raises(lifecycle.LifecycleError, match="scratchEvidence") as failure:
                lifecycle._scratch_entries_from_events(item, [malformed])
            assert failure.value.failure_id == "WI-LEDGER-UNSETTLED"
        if entries is None:
            with pytest.raises(lifecycle.LifecycleError, match="scratchEvidence") as failure:
                lifecycle._release_event_binding(item, terminal["runId"], "report")
            assert failure.value.failure_id == "WI-SCRATCH-RELEASE-IDENTITY"
        assert snapshot() == before
    before = snapshot()
    claim = dict(terminal, scratchEvidence=[dict(proof_entry, proof={"kind": "git-object-set"})])
    del claim["runId"]
    bad_container = dict(terminal, scratchEvidence="not-a-list")
    for invalid_owner in (claim, dict(claim, runId=None), dict(claim, runId="not namespace safe")):
        with pytest.raises(lifecycle.LifecycleError, match="scratchEvidence owner runId is not namespace-safe") as failure:
            lifecycle._scratch_entries_from_events(item, [invalid_owner, bad_container])
        assert failure.value.failure_id == "WI-LEDGER-UNSETTLED"
    assert lifecycle._scratch_entries_from_events(item, [terminal, {}, {"scratchEvidence": []}]) == []
    assert snapshot() == before


def test_closure_recovery_reopens_launch_until_replacement_terminal() -> None:
    launch = _event("run-recovery-launch", eventKind="launch", status="running")
    ordinary = _event("run-non-revise-target")
    terminal = _event("run-invalid-terminal", eventKind="terminal", launchRunId=launch["runId"], gate="PASS", artifact="design.md", closesRunIds=[ordinary["runId"]], evidence=[{"kind": "review", "ref": "x"}])
    line = json.dumps(terminal, ensure_ascii=False, separators=(",", ":")).encode()
    recovery = _recovery("run-recovery-control-04", terminal, line)
    errors, telemetry = _recovery_errors([launch, ordinary, terminal, recovery])
    assert any("unsettled launch" in error for error in errors), errors
    assert telemetry.get("recovery-reopened-launch") == 1, telemetry


def test_closure_recovery_invalidates_complete_mixed_target_attempt() -> None:
    first, second = _revise("run-mixed-revise-one"), _revise("run-mixed-revise-two")
    ordinary = _event("run-mixed-ordinary")
    closer = _event("run-mixed-closer", gate="PASS", artifact="design.md", lane="architecture", effort="high", provider="codex", closesRunIds=[first["runId"], ordinary["runId"]], evidence=[{"kind": "review", "ref": "x"}])
    line = json.dumps(closer, ensure_ascii=False, separators=(",", ":")).encode()
    recovery = _recovery("run-recovery-control-05", closer, line)
    errors, _ = _recovery_errors([first, second, ordinary, closer, recovery])
    assert sum("open REVISE obligation" in error for error in errors) == 2, errors


def test_closure_recovery_rejects_inline_sufficient_model_ranking_shape() -> None:
    target = _invalid_author_closer(_revise()["runId"])
    target["findingClass"] = "inline-sufficient"
    line = json.dumps(target, ensure_ascii=False, separators=(",", ":")).encode()
    recovery = _recovery("run-recovery-control-06", target, line)
    errors, _ = _recovery_errors([_revise(), target, recovery])
    assert any("ledger-recovery:target-per-event-invalid" in error for error in errors), errors


def test_closure_recovery_rejects_target_identity_digest_and_topology_attacks() -> None:
    target = _revise()
    bad = _invalid_author_closer(target["runId"])
    line = json.dumps(bad, ensure_ascii=False, separators=(",", ":")).encode()
    recovery = _recovery(
        "run-recovery-control-07",
        bad,
        line,
        invalidatesEventSha256="0" * 64,
        evidence=[{"kind": "manual-check", "ref": f"{bad['runId']} {'0' * 64}"}],
    )
    errors, _ = _recovery_errors([target, bad, recovery])
    assert any("ledger-recovery:target-digest-mismatch" in error for error in errors), errors


def test_closure_recovery_rejects_valid_closure_target() -> None:
    target = _revise()
    closer = _event("run-valid-review-closer", gate="PASS", artifact="design.md", lane="architecture", effort="high", provider="codex", closesRunIds=[target["runId"]], evidence=[{"kind": "review", "ref": "x"}])
    line = json.dumps(closer, ensure_ascii=False, separators=(",", ":")).encode()
    recovery = _recovery("run-recovery-control-08", closer, line)
    errors, _ = _recovery_errors([target, closer, recovery])
    assert any("ledger-recovery:target-authoritative" in error for error in errors), errors


def test_closure_recovery_recovers_synthetic_c3_only_via_authorized_replacement() -> None:
    target = _revise()
    bad = _invalid_author_closer(target["runId"])
    line = json.dumps(bad, ensure_ascii=False, separators=(",", ":")).encode()
    recovery = _recovery("run-recovery-control-09", bad, line)
    replacement = _event("run-authorized-replacement", gate="PASS", artifact="design.md", lane="architecture", effort="high", provider="codex", closesRunIds=[target["runId"]], evidence=[{"kind": "review", "ref": "independent re-review"}])
    errors, telemetry = _recovery_errors([target, bad, recovery, replacement])
    assert errors == [], errors
    assert telemetry.get("recovery-accepted") == 1, telemetry


def test_closure_recovery_preserves_c5() -> None:
    protected = _event("run-protected-revise", gate="REVISE", status="revise", artifact="design.md", findingClass="security")
    waiver = _event("run-invalid-user-waiver", role="lead", executionRole="main", gate="WAIVED:user", status="completed", closesRunIds=[protected["runId"]], evidence=[{"kind": "manual-check", "ref": f"user authorizes {protected['runId']}"}])
    line = json.dumps(waiver, ensure_ascii=False, separators=(",", ":")).encode()
    recovery = _recovery("run-recovery-control-10", waiver, line)
    second_waiver = dict(waiver, runId="run-invalid-user-waiver-two")
    errors, telemetry = _recovery_errors([protected, waiver, recovery, second_waiver])
    assert any("(C5)" in error for error in errors), errors
    assert telemetry.get("recovery-accepted") == 1, telemetry


def test_closure_recovery_rejects_per_event_invalid_targets() -> None:
    target = _revise()
    bad = _invalid_author_closer(target["runId"])
    del bad["evidence"]
    line = json.dumps(bad, ensure_ascii=False, separators=(",", ":")).encode()
    recovery = _recovery("run-recovery-control-11", bad, line)
    errors, _ = _recovery_errors([target, bad, recovery])
    assert any("ledger-recovery:target-per-event-invalid" in error for error in errors), errors

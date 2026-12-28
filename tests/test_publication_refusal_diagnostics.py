"""Closed scanner diagnostics; real gate imports, no Git push or fixture tree."""
import asyncio
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
OWNER = ROOT / "scripts/universal-hooks/scripts/check-git-push-gate.py"


def load_owner(path=OWNER):
    sys.path.insert(0, str(path.parent))
    try:
        spec = importlib.util.spec_from_file_location(f"refusal_diagnostic_{path.stem}", path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.pop(0)


class TestRefusalDiagnostics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gate = load_owner()

    def test_selection_cleanup_reports_prior_closed_id_without_raw_details(self):
        scanner = load_owner(OWNER.with_name("check-publication-safety.py"))
        g = self.gate
        for prior_id in ("PS-MSG-FRAME", "PS-MSG-READ-TIMEOUT"):
            with self.subTest(prior_id=prior_id):
                refusal = scanner._selection_reap_refusal(
                    scanner._refusal(prior_id, "private fixture details"))
                self.assertEqual((refusal.failure_id, refusal.phase), ("PS-MSG-REAP", "cleanup"))
                output = f"publication-safety: refusing id={refusal.failure_id} reason={refusal.reason} phase={refusal.phase}"
                exc = g._ScannerRefusalDenied("PGG-SCAN-REFUSAL", output)
                self.assertEqual(exc.failure_id, "PGG-SCAN-REFUSAL")
                self.assertEqual(g._format_scanner_refusal(exc),
                    f" Scanner diagnostic: id=PS-MSG-REAP. Initial scanner failure: id={prior_id}.")
                self.assertNotIn("private", output)
        self.assertEqual(scanner._selection_reap_refusal(None).reason, "selection-child")
        for phase, reason in (("cleanup", "selection-child-after-ps-msg-unknown"),
                              ("cleanup", "selection-child-after-ps-msg-frame-private"),
                              ("reader", "selection-child-after-ps-msg-frame")):
            with self.subTest(phase=phase, reason=reason):
                exc = g._ScannerRefusalDenied("PGG-SCAN-REFUSAL",
                    f"publication-safety: refusing id=PS-MSG-REAP reason={reason} phase={phase}")
                self.assertEqual(g._format_scanner_refusal(exc), " Scanner diagnostic: id=PS-MSG-REAP.")

    def test_failed_selection_and_failed_settlement_are_reported_together(self):
        scanner = load_owner(OWNER.with_name("check-publication-safety.py"))

        async def select(with_input, settled):
            child = SimpleNamespace(stdout=SimpleNamespace(read=mock.AsyncMock(return_value=b"line too long")),
                                    stdin=object(), returncode=0)
            settle = mock.AsyncMock(return_value=settled)
            with mock.patch.object(scanner, "_create_owned_async_process",
                                   mock.AsyncMock(return_value=(child, None, None))), \
                 mock.patch.object(scanner, "_feed_selection_input", mock.AsyncMock()), \
                 mock.patch.object(scanner, "_settle_owned_async_process", settle):
                result = await scanner._read_git_lines_bounded(
                    ("fixture",), byte_cap=None, line_cap=4,
                    deadline=asyncio.get_running_loop().time() + 5,
                    accepted_codes=frozenset({0}), input_bytes=b"fixture" if with_input else None)
            settle.assert_awaited_once()
            return result

        for with_input in (False, True):
            with self.subTest(with_input=with_input):
                both = asyncio.run(select(with_input, False))
                self.assertEqual((both.failure_id, both.phase, both.reason),
                    ("PS-MSG-REAP", "cleanup", "selection-child-after-ps-msg-frame"))
                first_only = asyncio.run(select(with_input, True))
                self.assertEqual(first_only.failure_id, "PS-MSG-FRAME")


    def test_owned_selection_timeout_preserves_boundary_and_settlement(self):
        scanner = load_owner(OWNER.with_name("check-publication-safety.py"))
        gate = self.gate

        async def select(stage, child_settled, input_settled, with_input):
            output = mock.AsyncMock(return_value=b"row\n" if stage == "unknown" else b"")
            if stage == "output":
                output.side_effect = asyncio.TimeoutError
            elif stage == "success":
                output.side_effect = (b"row\n", b"")
            child = SimpleNamespace(stdout=SimpleNamespace(read=output), stdin=object(), returncode=0)
            feed = mock.AsyncMock(side_effect=asyncio.TimeoutError if stage == "input" else None)
            wait = mock.AsyncMock(side_effect=asyncio.TimeoutError if stage == "exit" else None)
            settle = mock.AsyncMock(return_value=child_settled)
            input_join = mock.AsyncMock(return_value=input_settled)
            on_line = (lambda _row: scanner._refusal("PS-MSG-READ-TIMEOUT", "deadline")
                       ) if stage == "unknown" else None
            with mock.patch.object(scanner, "_create_owned_async_process",
                                   mock.AsyncMock(return_value=(child, None, None))), \
                 mock.patch.object(scanner, "_feed_selection_input", feed), \
                 mock.patch.object(scanner, "_wait_owned_async_direct", wait), \
                 mock.patch.object(scanner, "_settle_owned_async_process", settle), \
                 mock.patch.object(scanner, "_settle_selection_input", input_join):
                refusal = await scanner._read_git_lines_bounded(
                    ("inert-selection",), byte_cap=None, line_cap=64,
                    deadline=asyncio.get_running_loop().time() + 5,
                    accepted_codes=frozenset({0}),
                    input_bytes=b"fixture" if with_input else None, on_line=on_line)
            settle.assert_awaited_once()
            input_join.assert_awaited_once()
            return refusal

        for stage, child, input_joined, with_input, phase_text, input_text in (
            ("output", True, True, False, "Selection output phase", "not required"),
            ("exit", False, True, False, "Selection direct-child exit phase", "not required"),
            ("input", True, False, True, "Selection input completion phase", "unconfirmed"),
            ("input", True, True, True, "Selection input completion phase", "confirmed"),
            ("output", False, False, True, "Selection output phase", "unconfirmed"),
        ):
            with self.subTest(stage=stage, child=child, input_joined=input_joined, with_input=with_input):
                result = asyncio.run(select(stage, child, input_joined, with_input))
                settled = child and input_joined
                self.assertEqual(
                    (result.failure_id, result.phase),
                    ("PS-MSG-READ-TIMEOUT", "reader") if settled else ("PS-MSG-REAP", "cleanup"))
                stdout, wire, rc = scanner._format_outcome(
                    scanner.ScanOutcome("refusal", "range", refusal=result))
                self.assertEqual((stdout, rc), ("", 2))
                detail = gate._format_scanner_refusal(gate._ScannerRefusalDenied("PGG-SCAN-REFUSAL", wire))
                self.assertIn(phase_text, detail)
                self.assertIn("Owned child settlement: " + ("confirmed" if child else "unconfirmed") + ".", detail)
                self.assertIn("Input settlement: " + input_text + ".", detail)
                if not settled:
                    self.assertIn("Initial scanner failure: id=PS-MSG-READ-TIMEOUT.", detail)

        self.assertEqual(asyncio.run(select("success", True, True, False)), (0, (b"row",)))

        # A timeout supplied by another owner must not be relabelled as a
        # selection phase just because the current selection child settled.
        unknown = asyncio.run(select("unknown", True, True, False))
        self.assertEqual(unknown, scanner._refusal("PS-MSG-READ-TIMEOUT", "deadline"))
        _, wire, _ = scanner._format_outcome(scanner.ScanOutcome("refusal", "range", refusal=unknown))
        self.assertIn("stage is not known", gate._format_scanner_refusal(
            gate._ScannerRefusalDenied("PGG-SCAN-REFUSAL", wire)))

        for failure_id, reason, phase in (
            ("PS-MSG-READ-TIMEOUT", "selection-output-child-unconfirmed-input-not-required", "reader"),
            ("PS-MSG-READ-TIMEOUT", "selection-input-child-settled-input-not-required", "reader"),
            ("PS-MSG-REAP", "selection-exit-child-settled-input-settled-after-ps-msg-read-timeout", "cleanup"),
            ("PS-MSG-READ-TIMEOUT", "selection-private-token-child-settled-input-settled", "reader"),
        ):
            denied = gate._ScannerRefusalDenied("PGG-SCAN-REFUSAL",
                f"publication-safety: refusing id={failure_id} reason={reason} phase={phase}")
            self.assertEqual(denied.detail, "")

    def test_unbound_remote_distinguishes_client_refusal_from_missing_permission(self):
        gate = self.gate
        envelope = gate.PreflightResult(
            "DEFER", "PFP-DENY-KNOWN", "RENDER_DENY",
            failure_id="PGG-REMOTE-EXECUTION-UNBOUND",
        )
        with (
            mock.patch.object(gate, "evaluate_heavy") as heavy,
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            gate.compose_gate_result(envelope)
        heavy.assert_not_called()
        hook = json.loads(out.getvalue())["hookSpecificOutput"]
        self.assertEqual(hook["permissionDecision"], "deny")
        reason = hook["permissionDecisionReason"]
        self.assertTrue(reason.startswith("PGG-REMOTE-EXECUTION-UNBOUND:"))
        self.assertIn("Orche client preflight stopped this invocation before Git", reason)
        self.assertIn("current transport-dependent rule", reason)
        self.assertIn("this invocation did not send a push", reason)
        self.assertIn("Content check: not run for this invocation.", reason)
        self.assertIn("Target-local pre-push callback: not run for this invocation.", reason)
        self.assertIn("Git transfer: not started.", reason)
        self.assertIn("not a connection test or a Git error", reason)
        self.assertIn("not evidence of a missing target-session permission", reason)
        self.assertIn("Tool-platform permissions are separate and are not assessed by this result.", reason)
        self.assertIn("target-local pre-push checks remain mandatory", reason)
        self.assertIn("neither authorize a send nor supply the fresh V3/V4 receipts", reason)
        self.assertNotIn("Target-session admission: not verified", reason)
        self.assertNotIn("an already admitted session on the selected target", reason)

    def test_field_orders_and_line_endings(self):
        g = self.gate
        for identifier in g._ScannerRefusalDenied._IDS:
            for fields in ("reason=deadline phase=reader", "phase=reader reason=deadline"):
                for ending in ("", "\n", "\r\n"):
                    with self.subTest(identifier=identifier, fields=fields, ending=ending):
                        exc = g._ScannerRefusalDenied("PGG-SCAN-REFUSAL",
                            f"publication-safety: refusing id={identifier} {fields}{ending}")
                        self.assertEqual(exc.failure_id, "PGG-SCAN-REFUSAL")
                        guidance = (
                            " The history check did not complete within its time budget; the stage is not known."
                            if identifier == "PS-MSG-READ-TIMEOUT" else ""
                        )
                        self.assertEqual(g._format_scanner_refusal(exc),
                            f" Scanner diagnostic: id={identifier}.{guidance}")

    def test_range_refusal_explains_verified_failure_without_exposing_raw_input(self):
        g = self.gate
        for reason, remedy in (
            ("remote-binding", "configured push destination"),
            ("remote-ref-type", "receiver ref types and peeled tags"),
            ("object-format", "repository object format"),
            ("graft-overlay", "ordinary complete Git history"),
            ("source", "exact local source commit"),
            ("selection-child", "local Git history read"),
            ("tag-destination-exists", "tag destination and receiver state"),
        ):
            for ordering in (f"phase=selection reason={reason}", f"reason={reason} phase=selection"):
                with self.subTest(reason=reason, ordering=ordering):
                    exc = g._ScannerRefusalDenied("PGG-SCAN-REFUSAL",
                        f"publication-safety: refusing id=PS-MSG-RANGE {ordering}")
                    self.assertEqual(exc.failure_id, "PGG-SCAN-REFUSAL")
                    self.assertIn(f"Range reason: {reason}.", g._format_scanner_refusal(exc))
                    self.assertIn(remedy, g._format_scanner_refusal(exc))
        for fields in ("phase=selection reason=uncatalogued-private-token",
                       "phase=reader reason=remote-binding"):
            exc = g._ScannerRefusalDenied("PGG-SCAN-REFUSAL",
                f"publication-safety: refusing id=PS-MSG-RANGE {fields}")
            self.assertEqual(g._format_scanner_refusal(exc), " Scanner diagnostic: id=PS-MSG-RANGE.")

    def test_long_line_refusal_explains_incomplete_scan_without_widening_details(self):
        g = self.gate
        for phase, expected in (
            ("limit", " A historical line exceeds the scanner's current size limit."
                      " The content check is incomplete; this is not a leak finding."),
            ("reader", ""),
        ):
            with self.subTest(phase=phase):
                exc = g._ScannerRefusalDenied("PGG-SCAN-REFUSAL",
                    f"publication-safety: refusing id=PS-MSG-LIMIT phase={phase} reason=line-bytes")
                self.assertEqual(exc.failure_id, "PGG-SCAN-REFUSAL")
                self.assertEqual(g._format_scanner_refusal(exc),
                                 " Scanner diagnostic: id=PS-MSG-LIMIT." + expected)

    def test_redaction_and_unknown_ids(self):
        g = self.gate
        line = "publication-safety: refusing id=PS-MSG-LIMIT reason=limit phase=reader"
        for text in ("", line + "\nprivate", "private\n" + line, line + "\n" + line,
                     line + "\n\n", line + "\r", line + "\x00",
                     line.replace("PS-MSG-LIMIT", "PS-UNKNOWN"),
                     line.replace("reason=limit", "reason=/private/path"),
                     line.replace("phase=reader", "reason=reader"),
                     line.replace("reason=limit", "phase=limit"),
                     line + " extra=private"):
            with self.subTest(text=text):
                exc = g._ScannerRefusalDenied("PGG-SCAN-REFUSAL", text)
                self.assertEqual(g._format_scanner_refusal(exc), "")
                self.assertNotIn("private", repr(exc.__dict__))
        self.assertEqual(g._format_scanner_refusal(g.PrRouteDenied("PGG-SCAN-REFUSAL")), "")

    def test_correlated_refusal_keeps_failure_and_id(self):
        g = self.gate
        good = b"publication-safety: refusing id=PS-MSG-READ-TIMEOUT reason=deadline phase=reader\r\n"
        findings = (b"PS-FINDING-COMMIT-MESSAGE kind=commit-message field=message line=3 class=machine-path\n"
                    b"PS-FINDING-CONTENT kind=history-blob line=5 class=generic-secret\n"
                    b"PS-FINDING-CONTENT kind=private_kind line=6 class=private_class\n"
                    b"publication-safety scan found potential tracked-content leak markers\n")
        for route, prefix in (("generic", "PGG"), ("strict", "PRG")):
            for code, output, expected in ((2, good, "PS-MSG-READ-TIMEOUT"),
                    (2, good + b"private", None), (1, b"", None),
                    (1, findings, None), (1, findings + b"private", None)):
                with self.subTest(route=route, code=code, expected=expected):
                    binding = g.PushScanBinding(route, "origin", "refs/heads/main", "1" * 40, "1" * 40)
                    interpreter = g._interpreter_identity()
                    root = g.PathComponentIdentity(".", "directory", (1,))
                    closure = g.CanonicalSourceClosure(g.SOURCE_LAYOUTS[0], root, (root,), (),
                        "a" * 64, (2,), "b" * 64, interpreter,
                        g.RootLocatorIdentity("gate.py", ".", "directory", (1,), None, ".", (1,), "gate.py", (2,)))
                    pending = g.PendingScanInvocation("invocation", "attempt", binding, closure,
                        interpreter, ("python", "-I"), object(), created_tick=time.monotonic(),
                        authorization_deadline=time.monotonic() + 10)
                    supervisor = g.ChildSupervisor(SimpleNamespace(pid=41), attempt_seconds=0.01)
                    tick = time.monotonic()
                    streams = tuple(g.GateTransportObservation(name, "owned", True, None, tick)
                        for name in ("stdin", "stdout", "stderr"))
                    certificate = g.GateSettlementCertificate(supervisor.supervisor_id, 41, code,
                        streams, (), (), 1, tick + 1e-6)
                    settlement = g.GateSettlement(g.GateSettlementState.SETTLED, certificate, True)
                    pending.child_identity = 41
                    pending.supervisor = supervisor
                    pending.settlement = settlement
                    pending.state = g.PendingState.SETTLED
                    launched = g.LaunchedScanInvocation(pending, 41, supervisor, pending.invocation_id,
                        pending.attempt_id, binding, pending.exact_argv, pending.result_slot)
                    record = g.TrustedExecutionRecord(pending, launched, pending.result_slot, True,
                        code, b"", output, settlement, closure, interpreter, "trusted")
                    with self.assertRaises(g.PrRouteDenied) as raised:
                        pending.correlate_and_consume_once(launched, (record,), closure, interpreter,
                            binding, certificate.verified_at_monotonic_tick + 1e-4)
                    exc = raised.exception
                    self.assertEqual(exc.failure_id, prefix + ("-SCAN-REFUSAL" if code == 2 else "-SCAN-FINDING"))
                    self.assertEqual(getattr(exc, "scanner_id", None), expected)
                    if code == 2:
                        self.assertIsInstance(exc, g._ScannerRefusalDenied)
                    self.assertEqual(pending.state, g.PendingState.FAILED)
                    self.assertIsNone(pending.consumption_id)
                    if code == 1:
                        sample = (
                            " Scanner finding sample: commit-message machine-path=1; history-blob other=1; other-object other=1."
                            if output == findings else "")
                        expected = sample + (
                            " This aggregate diagnostic does not establish the full finding count, prior review "
                            "disposition, decision application in this attempt, or the operation (preview or send). "
                            "Keep the candidate and refusal receipt. Consult any existing scoped review and that receipt "
                            "with the authorized publication review owner; if there is no review, request a confidential "
                            "scoped disposition. This diagnostic cannot identify a safe correction or establish a transfer outcome."
                        )
                        detail = g._format_scanner_refusal(exc)
                        self.assertEqual(detail, expected)
                        self.assertNotIn("generic-secret", detail)
                        self.assertNotIn("private", detail)
                        self.assertNotIn("generic-secret", repr(exc.__dict__))
                    self.assertNotIn("private", repr(exc.__dict__))

    def test_native_and_tool_surfaces_still_deny(self):
        g = self.gate
        refusal = g._ScannerRefusalDenied("PGG-SCAN-REFUSAL",
            "publication-safety: refusing id=PS-INPUT-REFUSAL phase=input reason=unexpected\r\n")
        finding = g._ScannerFindingDenied("PGG-SCAN-FINDING", "")
        finding.sample = (("history-blob", "other", 32),)
        cases = (
            (refusal, ("Scanner diagnostic: id=PS-INPUT-REFUSAL.",)),
            (finding, ("Scanner finding sample: history-blob other=32.",
                       "does not establish the full finding count",
                       "prior review disposition, decision application in this attempt",
                       "or the operation (preview or send)",
                       "Consult any existing scoped review",
                       "if there is no review, request a confidential scoped disposition.",
                       "or establish a transfer outcome.")),
        )
        for exc, fragments in cases:
            with self.subTest(failure=exc.failure_id):
                errors = io.StringIO()
                with mock.patch.object(g, "_normalize_repository_workdir", side_effect=exc), contextlib.redirect_stderr(errors):
                    self.assertEqual(g._native_pre_push_main(["origin", "destination"]), 2)
                output = io.StringIO()
                preflight = SimpleNamespace(outcome="DEFER", continuation="EVALUATE_HEAVY",
                                            failure_id=None, workdir_diagnostic=None)
                with mock.patch.object(g, "validate_preflight_result", return_value=preflight), mock.patch.object(g, "evaluate_heavy", side_effect=exc), contextlib.redirect_stdout(output):
                    self.assertEqual(g.compose_gate_result(preflight), 0)
                decision = json.loads(output.getvalue())["hookSpecificOutput"]
                self.assertEqual(decision["permissionDecision"], "deny")
                for reason in (errors.getvalue(), decision["permissionDecisionReason"]):
                    self.assertIn(exc.failure_id, reason)
                    for fragment in fragments:
                        self.assertIn(fragment, reason)
                self.assertNotIn("unexpected", output.getvalue() + errors.getvalue())


if __name__ == "__main__":
    unittest.main()

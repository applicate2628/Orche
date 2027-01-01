"""Synthetic managed-owner state only; never authenticates or starts a child."""
from contextlib import contextmanager, nullcontext
from dataclasses import replace
import hashlib
import os
import tempfile
from pathlib import Path
import time
import unittest
from unittest.mock import Mock, patch

from scripts.process_supervision import managed_review_controller as review
from scripts.process_supervision import process_runner as pr


def digest(data):
    return hashlib.sha256(data).hexdigest()


class SyntheticOwner:
    """Test-only replacement for the unauthorised-in-source managed startup."""
    def __init__(self):
        self.runner = pr.ProcessRunnerV1()
        self.payload = b'benign synthetic assembly request'
        root = Path.cwd() / 'synthetic-managed-release'
        self.binding = review.ReviewInvocationBinding(
            purpose='assemble-review', host_generation='synthetic-host',
            session_generation='synthetic-session', attempt_id='synthetic-attempt',
            release='synthetic-release', source_commit='1' * 40,
            source_tree='2' * 40, candidate_id='3' * 64,
            seal_sha256='4' * 64, build_record_sha256='5' * 64,
            notices_sha256='6' * 64, capture_sha256='7' * 64,
            request_sha256=digest(self.payload), runtime_root=root,
            executable=pr.ExecutableBindingV1(
                str(root / 'native' / 'orche-native.exe'), 10, '8' * 64),
            parser_contract=pr.accept_windows_parser_contract(
                family='msvcrt-v1', domain='wide-utf16-v1', codec='msvcrt-v1',
                origin='installed-integration', basis='synthetic test-only'),
            deadline_monotonic=time.monotonic() + 60,
        )
        self.current = self.binding
        self.verification = review.OperatorVerification.VERIFIED
        self.claim = None
        self.settlement = None
        self.claim_scope = False
        self.started = 0
        self.prepared = Mock()
        self.prepared.used = False
        self.prepared.executable_owner.identity_sha256 = 'a' * 64
        self.prepared.lifecycle.token.sha256 = 'c' * 64
        self.prepare = Mock(return_value=self.prepared)
        self.run = Mock(side_effect=self.run_inert)
        self.claim_allowed = True
        self.drift_after_consent = False
        self.revoke_at_launch = False
        self.uncertain_result = False
        self.wrong_result_binding = False
        self.receipt_matches = True
        self.consent_calls = 0

    @contextmanager
    def hold_selected_review(self):
        yield self.binding if self.claim is None else None

    def current_review_binding(self, claim=None):
        if claim is not None and (claim is not self.claim or self.settlement is not None):
            return None
        return self.current

    def verify_local_operator(self, binding):
        self.consent_calls += 1
        assert binding == self.binding
        if self.drift_after_consent:
            self.current = replace(binding, source_commit='9' * 40)
        return self.verification

    def claim_invocation(self, binding):
        if not self.claim_allowed or self.claim is not None or binding != self.current:
            return None
        self.claim = object()
        return self.claim

    @contextmanager
    def hold_claim_for_launch(self, claim):
        assert not self.claim_scope
        self.claim_scope = True
        try:
            yield self.current_review_binding(claim)
        finally:
            self.claim_scope = False

    def settle_invocation(self, claim, settlement):
        assert claim is self.claim
        self.settlement = settlement
        return settlement if self.receipt_matches else None

    def run_inert(self, request, *, prepared_native_launch):
        assert prepared_native_launch is self.prepared
        assert request.argv == (self.binding.executable.path, 'assemble-review')
        assert request.stdin_bytes == self.payload
        assert request.environment == ()
        assert request.diagnostic_port is None
        if self.revoke_at_launch:
            self.current = None
        with pr._managed_review_launch_scope(request):
            assert self.claim_scope
            self.started += 1
            self.prepared.used = True
        data = b'synthetic inert result'
        request.capture_sink_binding.write('stdout', data)
        request.capture_sink_binding.close()
        def stream(value):
            return pr.StreamObservationV1(len(value), len(value), False, b'', b'',
                                          digest(value), digest(value))
        return pr.ProcessResultV1(
            1, pr.SETTLED_EVENT_ID, 'success', 'completed', None,
            self.binding.executable.path, 'a' * 64, pr._json_argv_sha256(request.argv), 2, 0,
            False, False, 0.1,
            pr.StdinObservationV1(len(self.payload), len(self.payload), True),
            stream(data), stream(b''),
            pr.TreeObservationV1('windows-job-v1', True,
                                 'AMBIGUOUS' if self.uncertain_result else 'EMPTY',
                                 not self.uncertain_result, True, True, True),
            not self.uncertain_result, False, (),
            run_token_sha256=('d' if self.wrong_result_binding else 'c') * 64,
            policy_id=request.policy_id,
        )

    def execute(self):
        with patch.object(self.runner, 'prepare_native_windows_launch', self.prepare), \
                patch.object(self.runner, 'run', self.run):
            return review._run_managed_review_once(self, self.payload)


class TestManagedReviewController(unittest.TestCase):
    def test_one_frozen_invocation_requires_real_owner_scope_and_readback(self):
        owner = SyntheticOwner()
        result = owner.execute()
        self.assertEqual((result.exit_code, result.stdout, result.stderr),
                         (0, b'synthetic inert result', b''))
        self.assertEqual(owner.started, 1)
        self.assertEqual(owner.settlement.state, 'settled')
        self.assertEqual(owner.settlement.stdout_sha256, digest(result.stdout))
        self.assertEqual(owner.consent_calls, 1)
        with self.assertRaises(review.ManagedReviewError):
            owner.execute()
        self.assertEqual(owner.started, 1)
        self.assertEqual(owner.consent_calls, 1)

    def test_missing_owner_wrong_intent_and_input_never_prepare(self):
        with self.assertRaises(review.ManagedReviewError):
            review._run_managed_review_once(None, b'benign')
        for change in ({'purpose': 'other'}, {'request_sha256': 'f' * 64},
                       {'deadline_monotonic': time.monotonic() - 1}):
            owner = SyntheticOwner()
            owner.binding = replace(owner.binding, **change)
            owner.current = owner.binding
            with self.subTest(change=change), self.assertRaises(review.ManagedReviewError):
                owner.execute()
            owner.prepare.assert_not_called()
            owner.run.assert_not_called()

    def test_nonverified_or_drift_or_no_durable_claim_no_effect(self):
        cases = (review.OperatorVerification.CANCELLED,
                 review.OperatorVerification.UNAVAILABLE,
                 review.OperatorVerification.FAILED, 0, True, 'Verified')
        for verification in cases:
            owner = SyntheticOwner()
            owner.verification = verification
            with self.subTest(verification=verification), self.assertRaises(review.ManagedReviewError):
                owner.execute()
            owner.run.assert_not_called()
            owner.prepared.close.assert_called_once()
            self.assertIsNone(owner.claim)
        for attr in ('drift_after_consent', 'claim_allowed'):
            owner = SyntheticOwner()
            setattr(owner, attr, attr == 'drift_after_consent')
            with self.subTest(attr=attr), self.assertRaises(review.ManagedReviewError):
                owner.execute()
            owner.run.assert_not_called()
            owner.prepared.close.assert_called_once()
        owner = SyntheticOwner()
        owner.claim_invocation = Mock(return_value=False)
        with self.assertRaises(review.ManagedReviewError):
            owner.execute()
        owner.run.assert_not_called()
        owner.prepared.close.assert_called_once()

    def test_revoked_before_native_create_never_starts(self):
        owner = SyntheticOwner()
        owner.revoke_at_launch = True
        with self.assertRaises(review.ManagedReviewError):
            owner.execute()
        self.assertEqual(owner.started, 0)
        self.assertEqual(owner.settlement.state, 'uncertain')
        with self.assertRaises(review.ManagedReviewError):
            owner.execute()
        self.assertEqual(owner.started, 0)

    def test_unclean_and_unconfirmed_settlement_never_return_or_replay(self):
        for attr in ('uncertain_result', 'wrong_result_binding', 'receipt_matches'):
            owner = SyntheticOwner()
            setattr(owner, attr, attr != 'receipt_matches')
            with self.subTest(attr=attr), self.assertRaises(review.ManagedReviewError):
                owner.execute()
            self.assertEqual(owner.started, 1)
            with self.assertRaises(review.ManagedReviewError):
                owner.execute()
            self.assertEqual(owner.started, 1)

    @unittest.skipUnless(os.name == 'nt', 'native Windows owner admission, no child')
    def test_actual_windows_backend_holds_claim_and_rejects_late_resume(self):
        boundaries = ('revoked', 'create-cancel', 'create-deadline',
                      'resume-cancel', 'resume-deadline', 'resume-gap-cancel',
                      'resume-gap-deadline')
        for boundary in boundaries:
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory(
                    dir=Path.cwd() / '.scratch') as tmp:
                root = Path(tmp)
                (root / 'native').mkdir()
                image = root / 'native' / 'orche-native.exe'
                image.write_bytes(b'not an executable; no process may start')
                owner = SyntheticOwner()
                owner.binding = replace(owner.binding, runtime_root=root,
                    executable=pr.ExecutableBindingV1(
                        str(image), image.stat().st_size, digest(image.read_bytes())))
                owner.current = owner.binding
                api = pr._WindowsKernelV1()
                owner.runner = pr.ProcessRunnerV1(windows_api=api)
                reached, blocked, created, resumed, prepared = [], [], [], [], []
                prepare = owner.runner.prepare_native_windows_launch

                def capture_prepared(**kwargs):
                    item = prepare(**kwargs)
                    prepared.append(item)
                    return item

                @contextmanager
                def lease(claim):
                    if boundary == 'revoked':
                        owner.current = None
                    owner.claim_scope = True
                    try:
                        yield owner.current_review_binding(claim)
                    finally:
                        owner.claim_scope = False

                def inert_launch(*, create_gate, before_resume, **kwargs):
                    reached.append(owner.claim_scope)
                    lifecycle = prepared[0].lifecycle
                    # Real ProcessRunner admission; only these two fake effects
                    # stand in for native creation and resume. No OS child.
                    def create():
                        created.append(True)
                        return True

                    def effect(callback, *, expire=False):
                        clock = (patch.object(pr.time, 'monotonic',
                                              return_value=owner.binding.deadline_monotonic - 1)
                                 if expire else nullcontext())
                        with clock:
                            try:
                                callback()
                            except pr.ProcessSupervisionError as error:
                                blocked.append(error.failure_id)
                                raise

                    if boundary == 'create-cancel':
                        lifecycle.request_cancel()
                    effect(lambda: create_gate(create), expire=boundary == 'create-deadline')
                    if boundary.startswith('create-'):
                        raise AssertionError('cancelled/expired creation reached fake effect')
                    if boundary == 'resume-cancel':
                        lifecycle.request_cancel()
                    effect(before_resume, expire=boundary == 'resume-deadline')
                    if boundary == 'resume-gap-cancel':
                        lifecycle.request_cancel()

                    def resume():
                        scope = kwargs.get('_resume_scope')
                        with scope() if scope is not None else nullcontext():
                            resumed.append(True)

                    effect(resume, expire=boundary == 'resume-gap-deadline')
                    raise AssertionError('cancelled/expired resume reached fake effect')

                owner.hold_claim_for_launch = lease
                forbidden = Mock(side_effect=AssertionError('no real process in this test'))
                with (patch.object(api.k32, 'CreateProcessW', forbidden),
                      patch.object(pr.subprocess, 'Popen', forbidden),
                      patch.object(owner.runner, 'prepare_native_windows_launch', capture_prepared),
                      patch.object(pr._WINDOWS_JOB.WindowsJobOwnerV1, 'launch', inert_launch)):
                    try:
                        with self.assertRaises(review.ManagedReviewError):
                            review._run_managed_review_once(owner, owner.payload)
                    finally:
                        owner.runner.close()
                self.assertEqual(reached, [] if boundary == 'revoked' else [True])
                self.assertEqual(created, [] if boundary.startswith('create-') or boundary == 'revoked' else [True])
                self.assertEqual(resumed, [])
                expected = ([] if boundary == 'revoked' else
                            ['PSV1-CANCELLED'] if boundary.endswith('cancel') else ['PSV1-DEADLINE'])
                self.assertEqual(blocked, expected)
                forbidden.assert_not_called()
                self.assertEqual(owner.settlement.state, 'uncertain')

    def test_typed_review_request_without_preparation_refused(self):
        owner = SyntheticOwner()
        owner.execute()
        managed = owner.run.call_args.args[0]
        result = owner.runner.run(managed)
        self.assertEqual(result.failure_id, 'PSV1-ARGV-ATTESTATION')
        self.assertEqual(owner.started, 1)
        ordinary = pr.ProcessRequestV1(
            managed.schema_version, managed.argv, managed.resolved_executable,
            managed.cwd, managed.environment, managed.stdin_bytes,
            managed.deadline_monotonic, managed.capture_policy,
            owner.runner.mint_memory_capture_sink(), managed.settle_policy)
        with pr._managed_review_launch_scope(ordinary):
            self.assertFalse(owner.claim_scope)
        result = owner.runner.run(ordinary)
        self.assertEqual(result.failure_id, 'PSV1-REQUEST-INVALID')
        self.assertEqual(owner.started, 1)


if __name__ == '__main__':
    unittest.main()

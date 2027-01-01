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
        self.selected_scope = False
        self.historical_read_scope = False
        self.last_read = None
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
        if self.claim is not None:
            yield None
            return
        assert not self.selected_scope
        self.selected_scope = True
        try:
            yield self.binding
        finally:
            self.selected_scope = False

    @contextmanager
    def hold_historical_read(self):
        # Fixture-only independently admitted historical read context. The
        # selected binding alone never admits this context.
        assert not self.selected_scope and not self.historical_read_scope
        self.historical_read_scope = True
        try:
            yield
        finally:
            self.historical_read_scope = False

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
        assert claim is self.claim and self.settlement is None
        self.settlement = settlement
        return settlement if self.receipt_matches else None

    def read_invocation_settlement(self, binding):
        if (not (self.selected_scope or self.historical_read_scope)
                or binding != self.binding
                or (self.selected_scope and self.current != binding)
                or self.settlement is None or self.settlement.state != 'settled'):
            return None
        # Distinct immutable receiving object, not the write acknowledgement.
        self.last_read = replace(self.settlement,
                                 observation=replace(self.settlement.observation))
        return self.last_read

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
        data = getattr(self, 'output', b'synthetic inert result')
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
        self.assertEqual(owner.settlement.binding, owner.binding)
        self.assertEqual(owner.settlement.stdout_sha256, digest(result.stdout))
        self.assertIs(result, owner.last_read.observation)
        self.assertIsNot(result, owner.settlement.observation)
        self.assertNotIn('synthetic inert result', repr(owner.settlement))
        self.assertNotIn('synthetic inert result', repr(result))
        self.assertEqual(owner.consent_calls, 1)
        with self.assertRaises(review.ManagedReviewError):
            owner.execute()
        self.assertEqual(owner.started, 1)
        self.assertEqual(owner.consent_calls, 1)

    def test_settled_bytes_require_exact_owner_readback_before_return(self):
        # The fixture is an inert owner contract test, not a real journal or
        # an independent review result. Metadata echo alone is insufficient.
        for mode in ('missing', 'partial', 'uncertain', 'prepared',
                     'wrong-binding', 'wrong-bytes', 'wrong-digest',
                     'wrong-token', 'wrong-exit-type', 'lost-current'):
            with self.subTest(mode=mode):
                owner = SyntheticOwner()
                owner.claim_invocation = Mock(wraps=owner.claim_invocation)
                owner.settle_invocation = Mock(wraps=owner.settle_invocation)
                admitted_read = owner.read_invocation_settlement

                def readback(binding):
                    assert binding == owner.binding
                    receipt = admitted_read(binding)
                    assert receipt is not None
                    if mode == 'missing':
                        return None
                    if mode == 'partial':
                        return replace(receipt, observation=None)
                    if mode in ('uncertain', 'prepared'):
                        return replace(receipt, state=mode)
                    if mode == 'wrong-binding':
                        return replace(receipt, binding=replace(
                            receipt.binding, source_commit='9' * 40))
                    if mode == 'wrong-digest':
                        return replace(receipt, stdout_sha256='0' * 64)
                    if mode == 'wrong-token':
                        return replace(receipt, run_token_sha256='0' * 64)
                    if mode == 'wrong-exit-type':
                        return replace(receipt, observation=replace(
                            receipt.observation, exit_code=False))
                    if mode == 'lost-current':
                        owner.current = None
                        return receipt
                    return replace(receipt, observation=replace(
                        receipt.observation, stdout=b'changed inert bytes'))

                owner.read_invocation_settlement = Mock(side_effect=readback)
                forbidden = Mock(side_effect=AssertionError('no real process'))
                with patch.object(pr.subprocess, 'Popen', forbidden):
                    failure = None
                    try:
                        owner.execute()
                    except review.ManagedReviewError as error:
                        failure = error
                    self.assertEqual(owner.started, 1)
                    owner.claim_invocation.assert_called_once_with(owner.binding)
                    owner.settle_invocation.assert_called_once()
                    self.assertEqual(owner.consent_calls, 1)
                    forbidden.assert_not_called()
                    self.assertIsNotNone(failure, 'metadata echo returned an observation')
                    self.assertRegex(str(failure), 'managed-review-reconciliation-required')
                    owner.read_invocation_settlement.assert_called_once_with(
                        owner.binding)
                    with self.assertRaises(review.ManagedReviewError):
                        owner.execute()
                    self.assertEqual(owner.started, 1)
                    owner.claim_invocation.assert_called_once()
                    owner.settle_invocation.assert_called_once()
                    self.assertEqual(owner.run.call_count, 1)
                    self.assertEqual(owner.consent_calls, 1)
                    owner.read_invocation_settlement.assert_called_once()
                    forbidden.assert_not_called()

    def test_synthetic_owner_settled_before_caller_readback_loss(self):
        # Only the existing synthetic owner is used. The settlement remains
        # owner state when the caller loses its readback; no new claim is made.
        owner = SyntheticOwner()
        owner.claim_invocation = Mock(wraps=owner.claim_invocation)
        owner.settle_invocation = Mock(wraps=owner.settle_invocation)
        reads = []
        admitted_read = owner.read_invocation_settlement

        def readback(binding):
            assert binding == owner.binding
            reads.append(binding)
            receipt = admitted_read(binding)
            assert receipt is not None
            if len(reads) == 1:
                raise RuntimeError('synthetic caller lost before readback')
            return replace(receipt, observation=replace(receipt.observation))

        owner.read_invocation_settlement = Mock(side_effect=readback)
        forbidden = Mock(side_effect=AssertionError('no real process'))
        with patch.object(pr.subprocess, 'Popen', forbidden):
            failure = None
            try:
                owner.execute()
            except review.ManagedReviewError as error:
                failure = error
            self.assertEqual(owner.started, 1)
            owner.claim_invocation.assert_called_once()
            owner.settle_invocation.assert_called_once()
            self.assertEqual(owner.run.call_count, 1)
            self.assertEqual(owner.consent_calls, 1)
            forbidden.assert_not_called()
            self.assertEqual(owner.settlement.state, 'settled')
            self.assertIsNotNone(failure, 'caller readback loss was ignored')
            self.assertRegex(str(failure), 'managed-review-reconciliation-required')
            self.assertEqual(owner.settlement.binding, owner.binding)
            self.assertIsNone(admitted_read(owner.binding))
            # A separate synthetic owner-admitted read can recover the same
            # previous bytes after the historical launch deadline, not launch.
            with owner.hold_historical_read(), patch.object(
                    review.time, 'monotonic', return_value=owner.binding.deadline_monotonic + 1):
                first = owner.read_invocation_settlement(owner.binding)
                second = owner.read_invocation_settlement(owner.binding)
            self.assertEqual(first, second)
            self.assertEqual(first.binding, owner.binding)
            self.assertEqual(first.observation, review.ReviewAssemblyObservation(
                0, b'synthetic inert result', b''))
            self.assertEqual(first.stdout_sha256, digest(first.observation.stdout))
            self.assertEqual(first.stderr_sha256, digest(first.observation.stderr))
            self.assertEqual(len(reads), 3)
            with self.assertRaises(review.ManagedReviewError):
                owner.execute()
            self.assertEqual(owner.started, 1)
            owner.claim_invocation.assert_called_once()
            owner.settle_invocation.assert_called_once()
            self.assertEqual(owner.run.call_count, 1)
            self.assertEqual(owner.consent_calls, 1)
            self.assertEqual(len(reads), 3)
            forbidden.assert_not_called()

    def test_write_entry_loss_and_not_started_never_read_or_replay(self):
        for mode in ('write-entry-loss', 'not-started'):
            with self.subTest(mode=mode):
                owner = SyntheticOwner()
                original_claim = owner.claim_invocation
                def claim(binding):
                    result = original_claim(binding)
                    if mode == 'not-started':
                        owner.current = None
                    return result
                owner.claim_invocation = Mock(side_effect=claim)
                owner.settle_invocation = (Mock(side_effect=RuntimeError('synthetic write loss'))
                    if mode == 'write-entry-loss' else Mock(wraps=owner.settle_invocation))
                owner.read_invocation_settlement = Mock(wraps=owner.read_invocation_settlement)
                forbidden = Mock(side_effect=AssertionError('no real process'))
                with patch.object(pr.subprocess, 'Popen', forbidden):
                    with self.assertRaisesRegex(review.ManagedReviewError, 'reconciliation-required'):
                        owner.execute()
                    with self.assertRaises(review.ManagedReviewError):
                        owner.execute()
                self.assertEqual(owner.started, int(mode == 'write-entry-loss'))
                self.assertEqual(owner.run.call_count, int(mode == 'write-entry-loss'))
                self.assertEqual(owner.consent_calls, 1)
                owner.claim_invocation.assert_called_once()
                owner.settle_invocation.assert_called_once()
                owner.read_invocation_settlement.assert_not_called()
                forbidden.assert_not_called()
                if mode == 'not-started':
                    self.assertEqual(owner.settlement.state, 'not-started')
                    self.assertEqual(owner.settlement.binding, owner.binding)
                    self.assertTrue(all(value is None for value in (
                        owner.settlement.observation, owner.settlement.exit_code,
                        owner.settlement.stdout_sha256, owner.settlement.stderr_sha256,
                        owner.settlement.run_token_sha256)))
                else:
                    self.assertIsNone(owner.settlement)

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
            owner.read_invocation_settlement = Mock(wraps=owner.read_invocation_settlement)
            with self.subTest(verification=verification), self.assertRaises(review.ManagedReviewError):
                owner.execute()
            owner.read_invocation_settlement.assert_not_called()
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
            owner.read_invocation_settlement = Mock(wraps=owner.read_invocation_settlement)
            with self.subTest(attr=attr), self.assertRaises(review.ManagedReviewError):
                owner.execute()
            self.assertEqual(owner.started, 1)
            with self.assertRaises(review.ManagedReviewError):
                owner.execute()
            self.assertEqual(owner.started, 1)
            owner.read_invocation_settlement.assert_not_called()
            if attr != 'receipt_matches':
                self.assertEqual(owner.settlement.state, 'uncertain')
                self.assertIsNone(owner.settlement.observation)
                self.assertIsNone(owner.settlement.run_token_sha256)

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
                owner.read_invocation_settlement = Mock(wraps=owner.read_invocation_settlement)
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
                self.assertIsNone(owner.settlement.observation)
                owner.read_invocation_settlement.assert_not_called()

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


def _managed_handoff_fixture(tmp_path):
    """Actual scanner identity and existing owner controller; no Git capture or child."""
    import base64
    import importlib.util
    import json
    import sys
    from scripts.maintenance import private_review

    root = Path(__file__).resolve().parents[1]
    source = root / 'scripts/universal-hooks/scripts/check-publication-safety.py'
    spec = importlib.util.spec_from_file_location('_managed_handoff_scanner', source)
    scanner = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {spec.name: scanner}):
        spec.loader.exec_module(scanner)
    policy = scanner._load_review_policy_module()
    directory = tmp_path / 'inert-repository'
    directory.mkdir()
    gitdir = directory / '.git'
    gitdir.mkdir()

    def native_directory(path):
        st = path.lstat()
        encoded = (str(path).encode('utf-16-le', errors='surrogatepass')
                   if os.name == 'nt' else os.fsencode(path))
        return dict(pathEncoding='windows-utf16le' if os.name == 'nt' else 'posix-bytes',
                    pathBase64=base64.b64encode(encoded).decode('ascii'),
                    device=str(st.st_dev), inode=str(st.st_ino))

    repository = dict(kind='native-worktree-v1', objectFormat='sha1',
                      commonGit=native_directory(gitdir), worktreeGit=native_directory(gitdir),
                      worktreeRoot=native_directory(directory))
    raw = ("/".join(("C:", "Use" + "rs", "inert-managed-fixture", "sample.txt")) + "\n").encode("ascii")
    packet = scanner.build_review_packet([(raw, b'sample.txt', '100644')],
        repository=repository, modes=['range-blob-text'],
        range_scope={'kind': 'exact-commits', 'commits': ['1' * 40]}, policy_module=policy)
    oid = scanner._git_object_oid('sha1', 'blob', raw)
    material = dict(status='reviewable', packet=packet, unsupported=[],
                    content={oid: dict(rawBase64=base64.b64encode(raw).decode('ascii'),
                                       sha256=digest(raw))})
    identity = scanner._private_capture_material(material, policy)
    decisions = [dict(id=row['id'], verdict='approve', reason='inert caf\u00e9')
                 for row in packet['occurrences']]
    wire = json.dumps(dict(packetId=packet['packetId'], decisions=decisions,
                           removalCondition='fixture expires'),
                      ensure_ascii=False, separators=(',', ':')).encode()
    request = private_review._request(packet['packetId'],
        policy.C({k: v for k, v in packet.items() if k != 'packetId'}).decode('ascii'),
        len(decisions), [wire.decode('utf-8')])
    owner = SyntheticOwner()
    owner.payload = request
    owner.output = wire
    owner.binding = replace(owner.binding,
        capture_sha256=digest(policy.C(identity)), request_sha256=digest(request))
    owner.current = owner.binding
    session = Mock()
    session.admitted_local.return_value = True
    session.review_window.side_effect = AssertionError('no reviewer launch')
    receiver = Mock(side_effect=lambda packet_id, data: (
        data, 'synthetic-independent-receiving', 'synthetic-independent-artifact'))
    observe = Mock(wraps=owner.read_invocation_settlement)
    owner.read_invocation_settlement = observe
    return private_review, scanner, material, request, wire, owner, session, receiver, observe


def test_managed_review_handoff_preclaims_then_reads_exact_compact_result(tmp_path):
    private_review, scanner, material, request, wire, owner, session, receiver, observe = (
        _managed_handoff_fixture(tmp_path))
    assert private_review.managed_review_capture_sha256(scanner, material) == owner.binding.capture_sha256
    forbidden = Mock(side_effect=AssertionError('no actual child or direct assembler'))
    with patch.object(pr.subprocess, 'Popen', forbidden):
        callback = private_review.managed_review_receiver(scanner, managed_owner=owner,
            material=material, request=request, session=session, receive_result=receiver)
        assert owner.claim is None and owner.started == owner.consent_calls == 0
        observe.assert_not_called()
        receiver.assert_not_called()
        assert owner.execute().stdout == wire
        assert len(wire) and not wire.endswith(b'\n') and b'\xc3\xa9' in wire
        with owner.hold_historical_read(), patch.object(
                review.time, 'monotonic', return_value=owner.binding.deadline_monotonic + 1):
            returned = callback(material)
            assert callback(material) == returned
        assert returned == (wire, 'synthetic-independent-receiving', 'synthetic-independent-artifact')
        receiver.assert_called_once_with(material['packet']['packetId'], wire)
        assert observe.call_count == 2  # stock current readback + one separately admitted historical read
        assert owner.started == owner.consent_calls == 1
        session.review_window.assert_not_called()
        forbidden.assert_not_called()


def test_managed_review_handoff_refuses_wrong_original_binding_and_postclaim(tmp_path):
    import json
    import pytest
    for mode in ('capture-mismatch', 'request-mismatch', 'postclaim'):
        fixture_dir = tmp_path / mode
        fixture_dir.mkdir()
        private_review, scanner, material, request, wire, owner, session, receiver, observe = (
            _managed_handoff_fixture(fixture_dir))
        if mode == 'capture-mismatch':
            owner.binding = replace(owner.binding, capture_sha256='0' * 64)
        elif mode == 'request-mismatch':
            body = json.loads(request)
            body['packetId'] = '0' * 64
            request = json.dumps(body, ensure_ascii=False, separators=(',', ':')).encode()
            owner.payload = request
            owner.binding = replace(owner.binding, request_sha256=digest(request))
        owner.current = owner.binding
        forbidden = Mock(side_effect=AssertionError('no real child'))
        with patch.object(pr.subprocess, 'Popen', forbidden):
            if mode == 'postclaim':
                assert owner.execute().stdout == wire
            with pytest.raises(ValueError, match='private-review-binding'):
                private_review.managed_review_receiver(scanner, managed_owner=owner,
                    material=material, request=request, session=session, receive_result=receiver)
            assert owner.started == int(mode == 'postclaim')
            assert observe.call_count == int(mode == 'postclaim')
            receiver.assert_not_called()
            forbidden.assert_not_called()


def test_managed_review_handoff_one_admitted_read_or_reconciliation(tmp_path):
    import json
    import pytest
    from asyncio import CancelledError

    for mode in ('unadmitted-read', 'wrong-packet', 'partial-output', 'changed-during-read',
                 'receiving-cancelled', 'wrong-receipt'):
        fixture_dir = tmp_path / mode
        fixture_dir.mkdir()
        private_review, scanner, material, request, wire, owner, session, receiver, observe = (
            _managed_handoff_fixture(fixture_dir))
        callback = private_review.managed_review_receiver(scanner, managed_owner=owner,
            material=material, request=request, session=session, receive_result=receiver)
        if mode in ('wrong-packet', 'partial-output'):
            output = json.loads(wire)
            if mode == 'wrong-packet':
                output['packetId'] = '0' * 64
            else:
                output['decisions'] = []
            owner.output = json.dumps(output, ensure_ascii=False, separators=(',', ':')).encode()
        forbidden = Mock(side_effect=AssertionError('no actual child'))
        with patch.object(pr.subprocess, 'Popen', forbidden):
            assert owner.execute().stdout == owner.output
            if mode == 'changed-during-read':
                def changed(binding):
                    result = observe(binding)
                    material['unsupported'].append('changed')
                    return result
                owner.read_invocation_settlement = changed
            elif mode == 'receiving-cancelled':
                receiver.side_effect = CancelledError('private fixture')
            elif mode == 'wrong-receipt':
                receiver.side_effect = lambda _, data: (data + b'\n', 'inert-run', 'inert-artifact')
            scope = nullcontext() if mode == 'unadmitted-read' else owner.hold_historical_read()
            with scope, pytest.raises(ValueError, match='private-review-reconciliation-required'):
                callback(material)
            material['unsupported'].clear()
            with owner.hold_historical_read(), pytest.raises(
                    ValueError, match='private-review-reconciliation-required'):
                callback(material)
            assert observe.call_count == 2 and owner.started == owner.consent_calls == 1
            assert receiver.call_count == int(mode in ('receiving-cancelled', 'wrong-receipt'))
            session.review_window.assert_not_called()
            forbidden.assert_not_called()


def test_managed_review_handoff_refusal_before_read_is_not_replay(tmp_path):
    import pytest
    private_review, scanner, material, request, wire, owner, session, receiver, observe = (
        _managed_handoff_fixture(tmp_path))
    callback = private_review.managed_review_receiver(scanner, managed_owner=owner,
        material=material, request=request, session=session, receive_result=receiver)
    forbidden = Mock(side_effect=AssertionError('no actual child'))
    with patch.object(pr.subprocess, 'Popen', forbidden):
        assert owner.execute().stdout == wire
        session.admitted_local.return_value = False
        with owner.hold_historical_read(), pytest.raises(ValueError, match='private-review-unavailable'):
            callback(material)
        assert observe.call_count == 1 and receiver.call_count == 0
        session.admitted_local.return_value = True
        with owner.hold_historical_read():
            assert callback(material)[0] == wire
        assert observe.call_count == 2 and receiver.call_count == 1
        forbidden.assert_not_called()


def test_managed_review_handoff_unchanged_scanner_consumes_receiving_tuple(tmp_path):
    private_review, scanner, material, request, wire, owner, session, receiver, observe = (
        _managed_handoff_fixture(tmp_path))
    callback = private_review.managed_review_receiver(scanner, managed_owner=owner,
        material=material, request=request, session=session, receive_result=receiver)
    policy = scanner._load_review_policy_module()
    origin = object()
    # Only the separate outer custody and final policy owners are synthetic.
    # Exercise the actual, unchanged scanner callback and coverage boundary.
    witness = dict(status='identity-matched', publicationAuthority=False)
    custody = scanner.PrivateReviewCustody(material=material)
    preview = Mock(return_value=dict(kind='preview', effect='not-applied', resourcesSettled=True))
    forbidden = Mock(side_effect=AssertionError('no actual child, capture or external git'))
    with patch.object(pr.subprocess, 'Popen', forbidden):
        assert owner.execute().stdout == wire
        with (owner.hold_historical_read(),
              patch.object(scanner, 'prepare_private_history_capture', forbidden),
              patch.object(scanner, 'read_private_history_capture', return_value=witness) as read,
              patch.object(scanner, '_load_review_policy_module', return_value=policy),
              patch.object(policy, 'resolve_trusted_origin', return_value=origin),
              patch.object(policy, 'finalize_received_review', preview)):
            result = scanner.preview_private_history_review(
                tmp_path, tmp_path, '1' * 40, '2' * 40, '3' * 32,
                remote='inert', destination='main', source='candidate',
                custody=custody, receive=callback)
        assert result == dict(status='preview', effect='not-applied', publicationAuthority=False,
                              occurrences=len(material['packet']['occurrences']), rejected=0)
        assert read.call_count == 2
        preview.assert_called_once_with(origin, material['packet'], wire,
            receiving_reference='synthetic-independent-receiving',
            review_artifact_reference='synthetic-independent-artifact', apply=False)
        receiver.assert_called_once_with(material['packet']['packetId'], wire)
        assert observe.call_count == 2
        forbidden.assert_not_called()


def test_managed_review_handoff_refuses_changed_historical_record_and_session(tmp_path):
    import pytest
    for mode in ('binding', 'digest', 'token', 'exit-type', 'session-revoked'):
        fixture_dir = tmp_path / mode
        fixture_dir.mkdir()
        private_review, scanner, material, request, wire, owner, session, receiver, observe = (
            _managed_handoff_fixture(fixture_dir))
        callback = private_review.managed_review_receiver(scanner, managed_owner=owner,
            material=material, request=request, session=session, receive_result=receiver)
        forbidden = Mock(side_effect=AssertionError('no actual child'))
        with patch.object(pr.subprocess, 'Popen', forbidden):
            assert owner.execute().stdout == wire
            def drift(binding):
                actual = observe(binding)
                assert actual is not None
                if mode == 'binding':
                    return replace(actual, binding=replace(actual.binding, source_commit='9' * 40))
                if mode == 'digest':
                    return replace(actual, stdout_sha256='0' * 64)
                if mode == 'token':
                    return replace(actual, run_token_sha256='not-digest')
                if mode == 'exit-type':
                    return replace(actual, observation=replace(actual.observation, exit_code=False))
                session.admitted_local.return_value = False
                return actual
            owner.read_invocation_settlement = drift
            with owner.hold_historical_read(), pytest.raises(
                    ValueError, match='private-review-reconciliation-required'):
                callback(material)
            session.admitted_local.return_value = True
            with owner.hold_historical_read(), pytest.raises(
                    ValueError, match='private-review-reconciliation-required'):
                callback(material)
            assert observe.call_count == 2 and owner.started == 1
            receiver.assert_not_called()
            forbidden.assert_not_called()

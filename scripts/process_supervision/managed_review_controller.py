"""One fixed assembly invocation inside the independently authenticated managed host.

This module is not a startup, deployment or authentication mechanism. Only the
protected resident composition may supply the owner below; no request decoder,
retention record, preview button or process-local value can establish that
authority. The real installed host, durable claim owner and OS verification
adapter must be qualified separately. There is deliberately no public CLI.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum, auto
import hashlib
import math
from pathlib import Path
import re
import time
from typing import ContextManager, Protocol

from . import process_runner as pr


class OperatorVerification(Enum):
    """Terminal result of the host's OS verifier, not a grant or wire token."""
    VERIFIED = auto()
    CANCELLED = auto()
    UNAVAILABLE = auto()
    FAILED = auto()


@dataclass(frozen=True, repr=False)
class ReviewInvocationBinding:
    """Exact selected operation and current resource from the managed owner."""
    purpose: str
    host_generation: str
    session_generation: str
    attempt_id: str
    release: str
    source_commit: str
    source_tree: str
    candidate_id: str
    seal_sha256: str
    build_record_sha256: str
    notices_sha256: str
    capture_sha256: str
    request_sha256: str
    runtime_root: Path
    executable: pr.ExecutableBindingV1
    parser_contract: pr.WindowsParserContractV1
    deadline_monotonic: float


@dataclass(frozen=True, repr=False)
class ReviewSettlement:
    attempt_id: str
    request_sha256: str
    state: str
    exit_code: int | None = None
    stdout_sha256: str | None = None
    stderr_sha256: str | None = None
    run_token_sha256: str | None = None


@dataclass(frozen=True, repr=False)
class ReviewAssemblyObservation:
    """Process observation only; E/D still verifies content and receives it."""
    exit_code: int
    stdout: bytes
    stderr: bytes


class _ManagedReviewOwner(Protocol):
    """Trusted resident composition contract; never a packet-decoded interface.

    The actual independently authenticated host owns the installed resources,
    local session, OS verifier, and durable attempt journal. It holds the
    selected resource without blocking revocation while awaiting confirmation.
    hold_selected_review refuses an already claimed/settled/unknown attempt.
    claim_invocation atomically persists a fresh pending claim before effects
    and returns its opaque resident-owner object (never a wire identifier);
    current_review_binding(claim) reads back its exact still-current binding.
    hold_claim_for_launch serializes the pending claim, owner admission,
    current resource/session and revocation through create/assign/resume;
    it cannot suppress an exception. Settlement is durable exact readback,
    not an authorization, and unavailable/uncertain claims are not replayed.
    No concrete implementation of that external startup/journal is supplied
    by this source module.
    """
    runner: pr.ProcessRunnerV1

    def hold_selected_review(self) -> ContextManager[ReviewInvocationBinding | None]: ...
    def current_review_binding(self, claim: object | None = None) -> ReviewInvocationBinding | None: ...
    def verify_local_operator(self, binding: ReviewInvocationBinding) -> OperatorVerification: ...
    def claim_invocation(self, binding: ReviewInvocationBinding) -> object | None: ...
    def hold_claim_for_launch(self, claim: object) -> ContextManager[ReviewInvocationBinding | None]: ...
    def settle_invocation(self, claim: object, settlement: ReviewSettlement) -> ReviewSettlement | None: ...


class ManagedReviewError(ValueError):
    """Closed non-secret refusal or reconciliation result."""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _digest(value, length=64):
    return type(value) is str and re.fullmatch(r'[0-9a-f]{%d}' % length, value) is not None


def _selected_binding(binding, payload):
    if (type(binding) is not ReviewInvocationBinding
            or binding.purpose != 'assemble-review'
            or any(type(value) is not str or not value or any(ord(c) < 32 for c in value)
                   for value in (binding.host_generation, binding.session_generation,
                                 binding.attempt_id, binding.release))
            or not _digest(binding.source_commit, 40) or not _digest(binding.source_tree, 40)
            or any(not _digest(value) for value in (
                binding.candidate_id, binding.seal_sha256, binding.build_record_sha256,
                binding.notices_sha256, binding.capture_sha256, binding.request_sha256))
            or type(payload) is not bytes or not 0 < len(payload) <= 1024 * 1024
            or binding.request_sha256 != _sha(payload)
            or not isinstance(binding.runtime_root, Path) or not binding.runtime_root.is_absolute()
            or type(binding.executable) is not pr.ExecutableBindingV1
            or not _digest(binding.executable.sha256)
            or type(binding.executable.size) is not int or binding.executable.size <= 0
            or type(binding.executable.path) is not str
            or Path(binding.executable.path) != binding.runtime_root / 'native' / 'orche-native.exe'
            or type(binding.parser_contract) is not pr.WindowsParserContractV1
            or type(binding.deadline_monotonic) not in (float, int)
            or not math.isfinite(binding.deadline_monotonic)
            or time.monotonic() >= binding.deadline_monotonic):
        raise ManagedReviewError('managed-review-binding-unavailable')
    return binding


def _current(owner, binding, claim=None):
    try:
        observed = owner.current_review_binding(claim)
        return (time.monotonic() < binding.deadline_monotonic
                and type(observed) is ReviewInvocationBinding and observed == binding)
    except Exception:
        return False


def _settlement(binding, state, result=None, stdout=None, stderr=None):
    return ReviewSettlement(
        binding.attempt_id, binding.request_sha256, state,
        None if result is None else result.target_exit_code,
        None if stdout is None else _sha(stdout),
        None if stderr is None else _sha(stderr),
        None if result is None else result.run_token_sha256,
    )


def _record(owner, claim, settlement):
    try:
        observed = owner.settle_invocation(claim, settlement)
        return type(observed) is ReviewSettlement and observed == settlement
    except Exception:
        return False


def _settled_observation(result, sink, request, prepared):
    if (type(result) is not pr.ProcessResultV1
            or result.outcome not in ('success', 'child-failure')
            or result.resolved_executable != str(request.resolved_executable)
            or result.executable_identity_sha256 != prepared.executable_owner.identity_sha256
            or result.argv_sha256 != pr._json_argv_sha256(request.argv) or result.argv_count != 2
            or result.policy_id != request.policy_id
            or not _digest(result.run_token_sha256)
            or result.run_token_sha256 != prepared.lifecycle.token.sha256
            or type(result.target_exit_code) is not int
            or not 0 <= result.target_exit_code <= 0xffffffff
            or (result.outcome == 'success') != (result.target_exit_code == 0)
            or result.failure_id is not None or result.timed_out or result.cancelled
            or not result.resources_closed or result.inheritance_poisoned
            or result.cleanup_uncertain or result.cleanup_issues
            or not result.tree.ownership_confirmed or not result.tree.tree_empty
            or result.tree.settlement_state != 'EMPTY'
            or not result.tree.direct_reaped or not result.tree.primary_thread_closed
            or not result.tree.job_handle_closed
            or not result.stdin.complete or result.stdin.expected_bytes != len(request.stdin_bytes)
            or result.stdin.written_bytes != len(request.stdin_bytes)):
        return None
    stdout, stderr = sink.bytes_for('stdout'), sink.bytes_for('stderr')
    for data, observed in ((stdout, result.stdout), (stderr, result.stderr)):
        if (observed.truncated or observed.observed_bytes != len(data)
                or observed.persisted_bytes != len(data) or observed.digest != _sha(data)
                or observed.sink_reference != _sha(data)):
            return None
    return ReviewAssemblyObservation(result.target_exit_code, stdout, stderr)


def _run_managed_review_once(owner: _ManagedReviewOwner | None, payload: bytes) -> ReviewAssemblyObservation:
    """Consume one frozen invocation, never a multi-window or reusable grant.

    Startup authority must already exist in the protected resident process;
    the owner and its leases are not obtained from the input or this module.
    """
    if owner is None or type(getattr(owner, 'runner', None)) is not pr.ProcessRunnerV1:
        raise ManagedReviewError('managed-review-owner-unavailable')
    runner = owner.runner
    try:
        with owner.hold_selected_review() as selected:
            binding = _selected_binding(selected, payload)
            if not _current(owner, binding):
                raise ManagedReviewError('managed-review-binding-unavailable')
            executable = Path(binding.executable.path)
            argv = (str(executable), 'assemble-review')
            prepared = runner.prepare_native_windows_launch(
                argv=argv, deadline_monotonic=binding.deadline_monotonic,
                parser_contract=binding.parser_contract,
                expected_executable_binding=binding.executable,
            )
            try:
                if (not _current(owner, binding)
                        or owner.verify_local_operator(binding) is not OperatorVerification.VERIFIED
                        or not _current(owner, binding)):
                    raise ManagedReviewError('managed-review-not-confirmed')
                claim = owner.claim_invocation(binding)
                if claim is None or isinstance(claim, (str, bytes, bool, int, float)):
                    raise ManagedReviewError('managed-review-claim-unavailable')
                # Claim is already durable; interruption from now on must not
                # be interpreted as permission to repeat the invocation.
                attempted = False
                try:
                    if not _current(owner, binding, claim):
                        raise ManagedReviewError('managed-review-claim-unavailable')

                    execution_deadline = min(binding.deadline_monotonic, time.monotonic() + 20)

                    @contextmanager
                    def owner_launch_scope():
                        with owner.hold_claim_for_launch(claim) as admitted:
                            # The actual managed owner serializes revocation
                            # with native creation, assignment and resume.
                            if (type(admitted) is not ReviewInvocationBinding or admitted != binding
                                    or time.monotonic() >= execution_deadline):
                                raise pr.ProcessSupervisionError('PSV1-CANCELLED', 'cancellation')
                            yield

                    sink = runner.mint_memory_capture_sink()
                    request = pr._ManagedReviewAssemblyRequestV1(
                        1, argv, executable, str(executable.parent), (), payload,
                        binding.deadline_monotonic,
                        pr.CapturePolicyV1('managed-review-assemble-v1', 2 * 1024 * 1024, 0, 0, 64 * 1024),
                        sink, pr.SettlePolicyV1(5.0),
                        cancellation_probe=lambda: (
                            time.monotonic() >= execution_deadline or not _current(owner, binding, claim)),
                        windows_argv_profile_id='native-parser-contract-v1',
                        policy_id='managed-review-assemble-v1',
                        expected_executable_binding=binding.executable,
                        windows_parser_contract=binding.parser_contract,
                        owner_launch_scope=owner_launch_scope,
                        launch_deadline_monotonic=execution_deadline,
                    )
                    attempted = True
                    result = runner.run(request, prepared_native_launch=prepared)
                    observed = _settled_observation(result, sink, request, prepared)
                    if observed is None or not _current(owner, binding, claim):
                        raise ManagedReviewError('managed-review-reconciliation-required')
                except BaseException:
                    _record(owner, claim, _settlement(binding, 'uncertain' if attempted else 'not-started'))
                    raise ManagedReviewError('managed-review-reconciliation-required') from None
                receipt = _settlement(binding, 'settled', result, observed.stdout, observed.stderr)
                if not _record(owner, claim, receipt) or not _current(owner, binding):
                    raise ManagedReviewError('managed-review-reconciliation-required')
                return observed
            finally:
                if not prepared.used:
                    prepared.close()
    except ManagedReviewError:
        raise
    except Exception:
        raise ManagedReviewError('managed-review-owner-unavailable') from None

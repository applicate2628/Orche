"""Source-only callback for one confidential, local history review preview.

Root supplies a trusted scanner, its qualified native dispatcher, an admitted
local session and the independent receiving owner. The session owns local
execution, no logging or fallback, context checks, deadlines and cancellation.
No provider, transport, model or authority can be selected by the packet.
"""
from __future__ import annotations

from asyncio import CancelledError
import hashlib
import json
from pathlib import Path
import subprocess
from threading import Lock


def _request(packet_id, body, size, windows):
    # Input limit of orche-native assemble-review, including JSON escaping.
    request = json.dumps(dict(packetId=packet_id, packetBody=body, windowSize=size,
                              windows=windows), ensure_ascii=False, separators=(",", ":")).encode()
    if len(request) > 1024 * 1024:
        raise ValueError("review-too-large")
    return request


def _assemble(dispatcher, request, stop, total):
    result = subprocess.run(
        [str(dispatcher), "assemble-review"], input=request, capture_output=True,
        cwd=dispatcher.parent, timeout=20,
    )
    if stop < total:
        if (result.returncode != 3 or result.stdout or
                result.stderr.strip() != f"incomplete-review verified={stop}".encode()):
            raise ValueError("unverified-review-prefix")
        return None
    if result.returncode != 0 or result.stderr or not result.stdout:
        raise ValueError("unverified-review-result")
    return result.stdout


def local_review_receiver(scanner, *, dispatcher: Path, session, receive_result, window_size=12):
    """Bind before commissioning. Reuse this callback and the same custody on retry.

    The prequalified session checks local admission for this packet before each
    window. review_window receives the complete private material in process and
    the half-open occurrence interval. Return the original assistant text.
    Root's receive_result(packet_id, assembled_bytes) returns the actual
    independent reviewer bytes and both references, never a model self-report.
    """
    if (type(window_size) is not int or window_size < 1 or not dispatcher.is_absolute()
            or not dispatcher.is_file() or not callable(receive_result)
            or not callable(getattr(session, "admitted_local", None))
            or not callable(getattr(session, "review_window", None))):
        raise ValueError("private-review-binding")
    policy = scanner._load_review_policy_module()
    lock = Lock()
    bound = None
    original = None
    windows = []
    result = None
    pending = False
    received = None

    def receive(material):
        if not lock.acquire(blocking=False):
            raise ValueError("private-review-busy")
        try:
            return review_once(material)
        except (CancelledError, SystemExit):
            raise ValueError("private-review-interrupted") from None
        finally:
            lock.release()

    def require_original_capture():
        if scanner._private_capture_material(bound, policy) != original:
            raise ValueError("private-review-drift")

    def require_admission(packet_id, start, stop):
        if session.admitted_local(packet_id, start, stop) is not True:
            raise ValueError("private-review-unavailable")
        # Admission can yield control to a session that retained the capture.
        # Check again before sending any window or commissioning receipt.
        require_original_capture()

    def review_once(material):
        nonlocal bound, original, result, pending, received
        identity = scanner._private_capture_material(material, policy)
        packet_id = identity["packetId"]
        packet = material["packet"]
        if bound is not None and (bound is not material or identity != original):
            raise ValueError("private-review-drift")
        if pending:
            raise ValueError("private-review-reconciliation-required")
        if received is not None:
            return received
        body = policy.C({k: v for k, v in packet.items() if k != "packetId"}).decode("ascii")
        total = identity["occurrences"]
        if total < 1:
            raise ValueError("empty-review")
        bound, original = material, identity
        _request(packet_id, body, window_size, windows)
        for start in range(len(windows) * window_size, total, window_size):
            stop = min(start + window_size, total)
            require_admission(packet_id, start, stop)
            # Once a request may have left, do not infer that a timeout,
            # cancellation or unverified response is safe to repeat.
            pending = True
            reply = session.review_window(material, start, stop)
            if type(reply) is not str:
                raise ValueError("original-review-text-required")
            request = _request(packet_id, body, window_size, [*windows, reply])
            result = _assemble(dispatcher, request, stop, total)
            require_original_capture()
            windows.append(reply)
            pending = False
        if result is None:
            raise ValueError("private-review-unavailable")
        require_admission(packet_id, 0, total)
        pending = True
        review, receiving, artifact = receive_result(packet_id, result)
        if type(review) is not bytes or review != result:
            raise ValueError("private-review-receipt-mismatch")
        # Do not cache a receipt if custody changed while the owner was
        # receiving it. Restoring the bytes cannot settle an uncertain call.
        require_original_capture()
        received = review, receiving, artifact
        pending = False
        return received

    return receive


def _managed_capture_digest(policy, identity):
    return hashlib.sha256(policy.C(identity)).hexdigest()


def managed_review_capture_sha256(scanner, material):
    """Exact correlation for the original owner binding, never admission."""
    policy = scanner._load_review_policy_module()
    identity = scanner._private_capture_material(material, policy)
    return _managed_capture_digest(policy, identity)


def _require_complete_managed_request(policy, material, identity, request):
    # Only the existing complete original request form is understood here.
    # Its exact bytes must already belong to the selected managed invocation.
    body = policy.C({k: v for k, v in material["packet"].items() if k != "packetId"}).decode("ascii")
    try:
        if type(request) is not bytes or not 0 < len(request) <= 1024 * 1024:
            raise ValueError
        decoded = json.loads(request.decode("utf-8"))
        if (type(decoded) is not dict
                or set(decoded) != {"packetId", "packetBody", "windowSize", "windows"}
                or decoded["packetId"] != identity["packetId"] or decoded["packetBody"] != body):
            raise ValueError
        size, windows = decoded["windowSize"], decoded["windows"]
        if (type(size) is not int or size < 1 or type(windows) is not list
                or len(windows) != (identity["occurrences"] + size - 1) // size
                or any(type(window) is not str for window in windows)
                or _request(identity["packetId"], body, size, windows) != request):
            raise ValueError
    except (UnicodeError, TypeError, ValueError, RecursionError):
        raise ValueError("private-review-binding") from None


def _require_complete_managed_result(policy, material, identity, raw):
    # Source correspondence before giving the exact original bytes to the
    # independent receiver. The final scanner/policy still owns acceptance.
    try:
        if not raw.startswith(b"{") or not raw.endswith(b"}"):
            raise ValueError
        decoded = policy._materialize(json.loads(raw.decode("utf-8", errors="strict"),
            object_pairs_hook=policy._JSONObject, parse_int=policy._IntegerToken,
            parse_float=policy._FloatToken, parse_constant=policy._FloatToken))
        if (type(decoded) is not dict
                or set(decoded) != {"packetId", "decisions", "removalCondition"}
                or decoded["packetId"] != identity["packetId"]
                or type(decoded["decisions"]) is not list
                or len(decoded["decisions"]) != identity["occurrences"]
                or type(decoded["removalCondition"]) is not str
                or not decoded["removalCondition"].strip()):
            raise ValueError
        for actual, expected in zip(decoded["decisions"], material["packet"]["occurrences"]):
            if (type(actual) is not dict or set(actual) != {"id", "verdict", "reason"}
                    or actual["id"] != expected["id"]
                    or actual["verdict"] not in ("approve", "reject")
                    or type(actual["reason"]) is not str or not actual["reason"].strip()):
                raise ValueError
    except (UnicodeError, TypeError, ValueError, RecursionError):
        raise ValueError("unverified-review-result") from None


def managed_review_receiver(scanner, *, managed_owner, material, request, session, receive_result):
    """Prebind one original capture before claim; consume its owner-retained result.

    Root must already hold the authentic local session, independent receiver
    and managed owner. The frozen capture hash must have been selected by
    that owner from managed_review_capture_sha256 before the first effect.
    No launch, claim, journal or historical read admission is supplied here.
    Invoke the returned callback only in the owner's independently admitted
    read context, through the existing private scanner preview.
    """
    from scripts.process_supervision import managed_review_controller as controller

    if (managed_owner is None or type(getattr(managed_owner, "runner", None)) is not controller.pr.ProcessRunnerV1
            or not callable(getattr(managed_owner, "read_invocation_settlement", None))
            or not callable(getattr(session, "admitted_local", None)) or not callable(receive_result)):
        raise ValueError("private-review-binding")
    policy = scanner._load_review_policy_module()
    try:
        identity = scanner._private_capture_material(material, policy)
        capture_sha = _managed_capture_digest(policy, identity)
        _require_complete_managed_request(policy, material, identity, request)
    except Exception:
        raise ValueError("private-review-binding") from None
    packet_id, total = identity["packetId"], identity["occurrences"]

    def require_original(value):
        try:
            if value is not material or scanner._private_capture_material(material, policy) != identity:
                raise ValueError
        except Exception:
            raise ValueError("private-review-drift") from None

    def require_admission():
        if session.admitted_local(packet_id, 0, total) is not True:
            raise ValueError("private-review-unavailable")
        require_original(material)

    # This stock lease refuses a claimed/settled/unknown invocation. An old
    # record with a matching digest cannot be retroactively enrolled.
    binding = None
    try:
        with managed_owner.hold_selected_review() as selected:
            observed = controller._selected_binding(selected, request)
            if observed.capture_sha256 != capture_sha or not controller._current(managed_owner, observed):
                raise ValueError
            require_admission()
            if not controller._current(managed_owner, observed):
                raise ValueError
            binding = observed
    except (Exception, CancelledError, SystemExit):
        raise ValueError("private-review-binding") from None
    if binding is None:
        raise ValueError("private-review-binding")

    lock = Lock()
    pending = False
    received = None

    def receive(value):
        nonlocal pending, received
        if not lock.acquire(blocking=False):
            raise ValueError("private-review-busy")
        try:
            require_original(value)
            if pending:
                raise ValueError("private-review-reconciliation-required")
            if received is not None:
                return received
            # A refusal before actual owner read makes no uncertain operation.
            require_admission()
            pending = True
            try:
                receipt = managed_owner.read_invocation_settlement(binding)
                observation = controller._qualified_settled_observation(receipt, binding)
                if (observation is None or observation.exit_code != 0
                        or observation.stderr or not observation.stdout):
                    raise ValueError("unverified-review-result")
                raw = observation.stdout
                require_original(material)
                _require_complete_managed_result(policy, material, identity, raw)
                require_admission()
                review, receiving, artifact = receive_result(packet_id, raw)
                if (type(review) is not bytes or review != raw
                        or type(receiving) is not str or not receiving.strip()
                        or type(artifact) is not str or not artifact.strip()):
                    raise ValueError("private-review-receipt-mismatch")
                require_admission()
            except (Exception, CancelledError, SystemExit):
                # One owner read/receiver call may have occurred. Never replay
                # it implicitly, rebind the capture or replace the settlement.
                raise ValueError("private-review-reconciliation-required") from None
            received = review, receiving, artifact
            pending = False
            return received
        except (CancelledError, SystemExit):
            raise ValueError("private-review-interrupted") from None
        finally:
            lock.release()

    return receive

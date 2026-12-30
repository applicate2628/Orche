"""Source-only callback for one confidential, local history review preview.

Root supplies a trusted scanner, its qualified native dispatcher, an admitted
local session and the independent receiving owner. The session owns local
execution, no logging or fallback, context checks, deadlines and cancellation.
No provider, transport, model or authority can be selected by the packet.
"""
from __future__ import annotations

from asyncio import CancelledError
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

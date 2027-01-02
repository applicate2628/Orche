#!/usr/bin/env python3
"""Bounded, consumer-neutral process supervision.

The reusable surface returns typed results and never terminates its caller.
The command-line entry point is deliberately nonauthorizing and accepts only a
private, capability-bound ProcessRequestFileV1 bundle.
"""

from __future__ import annotations

import argparse
import ctypes
import dataclasses
import errno
import hashlib
import hmac
import importlib.util
import json
import math
import os
import re
import secrets
import shlex
import stat
import struct
import subprocess
import sys
import threading
import time
import weakref
from collections import deque
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, ContextManager, Iterable, Mapping, Protocol, Sequence


SCHEMA_VERSION = 1
SETTLED_EVENT_ID = "process.supervision.settled.v1"
REQUEST_SCHEMA = "orchestrarium.process-request.v1"
REQUEST_MAGIC = b"OPSRQV1\0"
CAPABILITY_MAGIC = b"OPCAPV1\0"
MAX_ARGV_COUNT = 1024
MAX_ARG_BYTES = 32 * 1024
MAX_ARGV_BYTES = 128 * 1024
MAX_ENVIRONMENT_NAME_BYTES = 128
MAX_ENVIRONMENT_VALUE_BYTES = 64 * 1024
MAX_ENVIRONMENT_BYTES = 128 * 1024
MAX_STDIN_BYTES = 16 * 1024 * 1024
# Concurrent complete-line backlog, distinct from provider receipt/event limits.
MAX_DIALOGUE_PENDING_LINES = 4096
MAX_JSON_HEADER_BYTES = 512 * 1024
MAX_REQUEST_BUNDLE_BYTES = 17_301_556
MAX_WINDOWS_COMMAND_LINE_UNITS = 32_766
MAX_WINDOWS_ENVIRONMENT_UNITS = 32_767
MAX_PATH_BYTES = 32 * 1024
MAX_REGISTRY_TOKEN_BYTES = 128
MAX_CAPTURE_BYTES = 256 * 1024 * 1024
ENGINE_POLL_INTERVAL_SECONDS = 0.05
RUNNER_CLOSE_TIMEOUT_SECONDS = 5.0
MAX_IO_WORKERS = 3
MAX_RUN_COUNTER = (1 << 64) - 1

FAILURE_IDS = frozenset(
    {
        "PSV1-REQUEST-INVALID",
        "PSV1-EXECUTABLE-UNRESOLVED",
        "PSV1-ARGV-CODEC-UNSUPPORTED",
        "PSV1-ARGV-ATTESTATION",
        "PSV1-HANDLE-INHERITANCE",
        "PSV1-INHERITANCE-POISONED",
        "PSV1-ATTRIBUTE-LIST",
        "PSV1-PROCESS-CREATE",
        "PSV1-TREE-VERIFICATION",
        "PSV1-PROCESS-RESUME",
        "PSV1-JOB-TERMINATE",
        "PSV1-STDIN-SHORT-WRITE",
        "PSV1-STDIN-BROKEN-PIPE",
        "PSV1-KIMI-ACP-PROTOCOL",
        "PSV1-GROK-ACP-PROTOCOL",
        "PSV1-CODEX-STAGE-PROTOCOL",
        "PSV1-SDK-WORKER-PROTOCOL",
    "PSV1-SDK-WORKER-AUTHORITY",
    "PSV1-SDK-WORKER-QUIET-PROBE-UNAVAILABLE",
        "PSV1-CAPTURE-LIMIT",
        "PSV1-CAPTURE-IO",
        "PSV1-DEADLINE",
        "PSV1-DEADLINE-COMPOSITION",
        "PSV1-CANCELLED",
        "PSV1-TREE-SETTLEMENT",
        "PSV1-POSIX-ORACLE-UNAVAILABLE",
        "PSV1-WORKER-LIMIT",
        "PSV1-RUNNER-CLOSED",
        "PSV1-RUNNER-CLOSE-INCOMPLETE",
        "PSV1-CLI-CLAIM",
        "PSV1-CLI-CAPABILITY",
        "PSV1-CLI-PRIVATE-DIRECTORY-UNAVAILABLE",
        "PSV1-DESCRIPTOR-OWNERSHIP",
        "PSV1-RESOURCE-CLOSE",
        "PSV1-INTERNAL",
    }
)
TERMINAL_STAGES = frozenset(
    {
        "request-validation",
        "handle-preparation",
        "process-create",
        "tree-verification",
        "process-resume",
        "stdin-delivery",
        "execution",
        "capture-limit",
        "deadline",
        "cancellation",
        "tree-settlement",
        "resource-cleanup",
        "completed",
    }
)
_LOWER_HEX_32 = re.compile(r"[0-9a-f]{32}\Z")
_LOWER_HEX_64 = re.compile(r"[0-9a-f]{64}\Z")
_WINDOWS_SHELL_HOSTS = frozenset(
    {"cmd.exe", "powershell.exe", "pwsh.exe", "wscript.exe", "cscript.exe"}
)
_POSIX_SHELL_HOSTS = frozenset({"sh", "bash", "dash", "zsh", "fish", "ksh", "csh"})
_WINDOWS_ARGV_PROFILES = frozenset(
    {
        "python-hook-health-v1",
        "python-validator-json-echo-v1",
        "git-rev-parse-sq-quote-v1",
        "repository-transfer-git-v1",
    }
)


class KimiWindowsProfileV1:
    """The sole owner of the bounded Windows Kimi ACP argv grammar."""

    profile_id = "kimi-acp-one-shot-v1"
    probe_profile_id = "kimi-metadata-probe-v2"
    model = "kimi-code/k3"

    @classmethod
    def build_args(cls) -> list[str]:
        return ["acp"]


class CodexStageProfileV1:
    """A dedicated stdio endpoint. No listen address, shell or caller-supplied argv."""
    protocol_id = "codex-staged-review-v1"
    args = ("app-server",)


class GrokAcpProfileV1:
    """Dormant dialogue grammar; native parser attestation remains mandatory."""

    protocol_id = "grok-acp-one-shot-v1"

    @staticmethod
    def build_argv(executable: Path, model: str) -> tuple[str, ...]:
        if not isinstance(model, str) or not model or model.startswith("-") or any(ord(c) < 32 for c in model):
            raise ValueError("invalid Grok model")
        return (str(executable), "--no-auto-update", "agent", "--no-leader", "--model", model, "stdio")


class SdkWorkerWindowsProfileV1:
    """One isolated worker image; never a caller-selected script or module."""

    profile_id = "python-sdk-worker-v1"
    metadata_probe_id = "python-sdk-worker-metadata-v1"

    @staticmethod
    def build_argv() -> tuple[str, ...]:
        worker = Path(__file__).resolve().parents[1] / "sdk_execution" / "worker.py"
        executable = os.path.abspath(sys.executable)
        if os.name == "nt":
            origin = _WINDOWS_PYTHON_ORIGIN
            if origin is None or not is_current_python_image(origin[0]):
                raise ProcessSupervisionError("PSV1-EXECUTABLE-UNRESOLVED", "request-validation")
            executable = str(origin[0])
        return (executable, "-B", "-I", "-u", str(worker))

    @classmethod
    def build_metadata_probe_argv(cls) -> tuple[str, ...]:
        return (*cls.build_argv(), "--probe-copilot-byok-sdk")


_WINDOWS_ARGV_PROFILES = _WINDOWS_ARGV_PROFILES | frozenset(
    {KimiWindowsProfileV1.profile_id, KimiWindowsProfileV1.probe_profile_id,
     SdkWorkerWindowsProfileV1.profile_id, "native-parser-contract-v1"}
)


def _is_kimi_executable_profile(profile_id: str | None) -> bool:
    return profile_id in {
        KimiWindowsProfileV1.profile_id,
        KimiWindowsProfileV1.probe_profile_id,
    }
_WINDOWS_INTERNAL_PROBE_CAPTURE_BYTES = 64 * 1024
_WINDOWS_ARGV_PROBE_CANARIES = (
    "",
    "plain",
    "two words",
    'quote"inside',
    'backslashes\\before"quote',
    "C:\\path with space\\",
    "Москва-测试",
)
_PYTHON_ARGV_ECHO_HELPER = (
    "import json,sys;"
    "sys.stdout.buffer.write(json.dumps(sys.argv[1:],ensure_ascii=False,"
    "separators=(',',':')).encode('utf-8'))"
)


class ProcessSupervisionError(ValueError):
    """Typed operational error carrying only stable public discriminators."""

    def __init__(self, failure_id: str, terminal_stage: str):
        if failure_id not in FAILURE_IDS:
            failure_id = "PSV1-INTERNAL"
        if terminal_stage not in TERMINAL_STAGES:
            terminal_stage = "execution"
        self.failure_id = failure_id
        self.terminal_stage = terminal_stage
        super().__init__(f"{failure_id}:{terminal_stage}")


class _WindowsArgvProbeFailure(ProcessSupervisionError):
    def __init__(self, result: ProcessResultV1) -> None:
        self.result = result
        super().__init__(
            result.failure_id or "PSV1-ARGV-ATTESTATION",
            result.terminal_stage,
        )


@dataclass(frozen=True)
class EnvironmentRowV1:
    name: str
    value: str


@dataclass(frozen=True)
class CapturePolicyV1:
    policy_id: str
    aggregate_persisted_limit: int
    prefix_limit_per_stream: int
    tail_limit_per_stream: int
    chunk_size: int


@dataclass(frozen=True)
class RepositoryTransferCapturePolicyV1(CapturePolicyV1):
    per_stream_persisted_limit: int


@dataclass(frozen=True)
class SettlePolicyV1:
    timeout_seconds: float


_WINDOWS_ARGV_ADMISSION_SEAL = object()
_WINDOWS_ARGV_CHILD_EVIDENCE_SEAL = object()
_WINDOWS_PARSER_CONTRACT_SEAL = object()
_WINDOWS_INTERNAL_PROBE_ADMISSION_SEAL = object()


@dataclass(frozen=True)
class WindowsParserContractV1:
    """A trusted composition owner's declared parser premise, not child observation."""

    schema_version: int
    family: str
    domain: str
    codec: str
    basis: str
    origin: str
    _seal: object = field(repr=False, compare=False)


def accept_windows_parser_contract(
    *, family: str, domain: str, codec: str, basis: str, origin: str
) -> WindowsParserContractV1:
    """Called by trusted installed integration/operator composition, never request decoding."""
    contract = WindowsParserContractV1(
        1, family, domain, codec, basis, origin, _WINDOWS_PARSER_CONTRACT_SEAL
    )
    _validate_windows_parser_contract(contract)
    return contract


def _validate_windows_parser_contract(contract: object) -> None:
    if contract is None:
        raise ProcessSupervisionError("PSV1-ARGV-CODEC-UNSUPPORTED", "request-validation")
    if (
        type(contract) is not WindowsParserContractV1
        or contract._seal is not _WINDOWS_PARSER_CONTRACT_SEAL
        or contract.schema_version != 1
        or (contract.family, contract.domain, contract.codec)
        != ("msvcrt-v1", "wide-utf16-v1", "msvcrt-v1")
        or not isinstance(contract.origin, str)
        or contract.origin not in {"installed-integration", "accepted-operator"}
        or not isinstance(contract.basis, str)
        or not contract.basis.strip()
    ):
        raise ProcessSupervisionError("PSV1-ARGV-ATTESTATION", "request-validation")
    try:
        if len(contract.basis.encode("utf-8")) > 512:
            raise ProcessSupervisionError("PSV1-ARGV-ATTESTATION", "request-validation")
    except UnicodeError as exc:
        raise ProcessSupervisionError("PSV1-ARGV-ATTESTATION", "request-validation") from exc


def _parser_contract_sha256(contract: WindowsParserContractV1) -> str:
    encoded = json.dumps(
        (contract.schema_version, contract.family, contract.domain,
         contract.codec, contract.basis, contract.origin),
        ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class WindowsArgvAdmissionV1:
    schema_version: int
    run_token_sha256: str
    profile_id: str
    codec: str
    resolved_executable_identity: str
    resolved_executable_version: str
    actual_argv_sha256: str
    actual_argv_shape_sha256: str
    probe_kind: str
    probe_requested_argv_sha256: str | None
    probe_observed_argv_sha256: str | None
    expires_at_monotonic: float
    status: str
    _seal: object = field(repr=False, compare=False)
    _child_evidence_seal: object | None = field(repr=False, compare=False)
    prompt_file_canonical: str | None = None
    prompt_file_identity: str | None = None
    prompt_file_sha256: str | None = None
    executable_binding: "ExecutableBindingV1 | None" = None
    parser_contract_sha256: str | None = None


@dataclass(frozen=True)
class ExecutableBindingV1:
    """Immutable evidence for the exact object admitted to OS process creation."""

    path: str
    size: int
    sha256: str
    device: int = 0
    inode: int = 0
    mode: int = 0
    mtime_ns: int = 0


def _expected_executable_binding_matches(
    expected: object, live: ExecutableBindingV1
) -> bool:
    """Compare a caller-supplied binding with the live OS-object evidence."""

    if type(expected) is not ExecutableBindingV1:
        return False
    try:
        expected_path = Path(expected.path)
        return (
            expected_path.is_absolute()
            and os.path.normcase(os.path.abspath(expected_path))
            == os.path.normcase(live.path)
            and expected.size == live.size
            and hmac.compare_digest(expected.sha256, live.sha256)
        )
    except (OSError, TypeError, ValueError):
        return False


@dataclass(frozen=True)
class WindowsInternalProbeAdmissionV1:
    schema_version: int
    run_token_sha256: str
    profile_id: str
    purpose: str
    request_sha256: str
    resolved_executable_identity: str
    expires_at_monotonic: float
    _seal: object = field(repr=False, compare=False)


class CancellationProbeV1(Protocol):
    def __call__(self) -> bool: ...


class DiagnosticPortV1(Protocol):
    """Optional observer; no launch, cancellation or settlement authority."""

    def emit(self, event_id: str, fields: Mapping[str, object]) -> None: ...


def _emit_optional_diagnostic(
    port: DiagnosticPortV1, event_id: str, fields: Mapping[str, object],
) -> None:
    # A diagnostic outage is not a process failure. Preserve explicit
    # interruptions and keep actual owner checks outside this observer call.
    try:
        port.emit(event_id, fields)
    except Exception:
        pass


class CaptureSinkV1(Protocol):
    def write(self, stream: str, data: bytes) -> int: ...

    def close(self) -> None: ...

    def reference_digest(self, stream: str) -> str | None: ...


class BoundedMemoryCaptureSinkV1:
    """Bounded in-memory sink intended for tests and small composition roots."""

    def __init__(self) -> None:
        self._streams = {"stdout": bytearray(), "stderr": bytearray()}
        self._closed = False
        self._lock = threading.Lock()
        self._minted_by: weakref.ReferenceType[ProcessRunnerV1] | None = None
        self._minted_binding: weakref.ReferenceType[CaptureSinkBindingV1] | None = None
        self._prepared_claimed = False

    def _claim_prepared_association(self, runner: "ProcessRunnerV1", binding: "CaptureSinkBindingV1") -> bool:
        with self._lock:
            if (
                self._minted_by is None or self._minted_by() is not runner
                or self._minted_binding is None or self._minted_binding() is not binding
                or self._prepared_claimed or self._closed or any(self._streams.values())
            ):
                return False
            self._prepared_claimed = True
            return True

    def _matches_settled_capture(self, result: "ProcessResultV1") -> bool:
        with self._lock:
            return self._prepared_claimed and self._closed and all(
                not observed.truncated
                and observed.observed_bytes == observed.persisted_bytes == len(self._streams[name])
                and observed.digest == observed.sink_reference
                == hashlib.sha256(self._streams[name]).hexdigest()
                for name, observed in (("stdout", result.stdout), ("stderr", result.stderr))
            )

    def write(self, stream: str, data: bytes) -> int:
        with self._lock:
            if self._closed or stream not in self._streams:
                raise OSError("sink unavailable")
            self._streams[stream].extend(data)
            return len(data)

    def close(self) -> None:
        with self._lock:
            self._closed = True

    def bytes_for(self, stream: str) -> bytes:
        with self._lock:
            return bytes(self._streams[stream])

    def reference_digest(self, stream: str) -> str | None:
        with self._lock:
            return hashlib.sha256(bytes(self._streams[stream])).hexdigest()


HOOK_HEALTH_STDERR_LIMIT_BYTES = 4097


class HookHealthSpoolCaptureSinkV1:
    """Exact hook-health sink: unbounded stdout spool plus bounded stderr wire."""

    def __init__(self, stdout_spool: Any) -> None:
        self._stdout_spool = stdout_spool
        self._stderr = bytearray()
        self._digests = {
            "stdout": hashlib.sha256(),
            "stderr": hashlib.sha256(),
        }
        self._closed = False
        self._lock = threading.Lock()
        self._file_lock = threading.Lock()
        self._file_users = 0
        self._abandoned = False
        self._disposer: Callable[[], None] | None = None
        self._disposal_done: threading.Event | None = None
        self._disposal_failed = False
        self._capability: HookHealthCapabilityV1 | None = None

    def _bind_capability(
        self, capability: "HookHealthCapabilityV1", seal: object
    ) -> None:
        if seal is not _HOOK_HEALTH_CAPABILITY_SEAL or self._capability is not None:
            raise ProcessSupervisionError(
                "PSV1-REQUEST-INVALID", "request-validation"
            )
        self._capability = capability

    def _begin_file_use(self) -> bool:
        with self._lock:
            if self._abandoned or self._closed:
                return False
            self._file_users += 1
            return True

    def _end_file_use(self) -> None:
        with self._lock:
            self._file_users -= 1
            if self._file_users or self._disposer is None:
                return
            disposer, self._disposer = self._disposer, None
            done = self._disposal_done
        assert done is not None
        try:
            disposer()
        except Exception:
            with self._lock:
                self._disposal_failed = True
        finally:
            done.set()

    def defer_stdout_disposal(self, disposer: Callable[[], None]) -> bool:
        """Give an active file user the sole right to dispose of abandoned output."""
        with self._lock:
            if self._abandoned:
                return True
            self._abandoned = True
            if not self._file_users:
                return False
            self._disposer = disposer
            self._disposal_done = threading.Event()
            return True

    def write(self, stream: str, data: bytes) -> int:
        if not self._begin_file_use():
            raise OSError("sink unavailable")
        try:
            return self._write_admitted(stream, data)
        finally:
            self._end_file_use()

    def _write_admitted(self, stream: str, data: bytes) -> int:
        capability = self._capability
        if capability is None:
            raise OSError("hook-health capability unavailable")
        capability.verify_sink(self, require_consumed=True)
        if stream == "stdout":
            with self._file_lock:
                with self._lock:
                    if self._closed:
                        raise OSError("sink unavailable")
                written = self._stdout_spool.write(data)
                if written != len(data):
                    raise OSError("short stdout spool write")
                with self._lock:
                    self._digests[stream].update(data)
                return written
        with self._lock:
            if self._closed or stream != "stderr":
                raise OSError("sink unavailable")
            if len(self._stderr) + len(data) > HOOK_HEALTH_STDERR_LIMIT_BYTES:
                raise OSError("stderr probe exceeded sink contract")
            self._stderr.extend(data)
            self._digests[stream].update(data)
            return len(data)

    def close(self) -> None:
        with self._file_lock:
            if self._begin_file_use():
                try:
                    self._stdout_spool.flush()
                    with self._lock:
                        self._closed = True
                finally:
                    self._end_file_use()
        with self._lock:
            done = self._disposal_done
        if done is not None:
            done.wait()
            with self._lock:
                if self._disposal_failed:
                    raise OSError("hook-health output disposal failed")

    def bytes_for(self, stream: str) -> bytes:
        with self._lock:
            if stream != "stderr":
                raise ValueError("hook-health stdout is spool-backed")
            return bytes(self._stderr)

    def reference_digest(self, stream: str) -> str | None:
        with self._lock:
            return self._digests[stream].hexdigest()


_SINK_BINDING_SEAL = object()
_HOOK_HEALTH_CAPABILITY_SEAL = object()


def _hook_spool_identity(spool: Any) -> tuple[object, ...]:
    descriptor = spool.fileno()
    metadata = os.fstat(descriptor)
    if not stat.S_ISREG(metadata.st_mode):
        raise ProcessSupervisionError(
            "PSV1-REQUEST-INVALID", "request-validation"
        )
    return (
        os.path.normcase(os.path.abspath(os.fspath(spool.name))),
        descriptor,
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_mode,
        getattr(metadata, "st_file_attributes", 0),
    )


class HookHealthCapabilityV1:
    """One-use exact-request authority for the hook-health spool corridor."""

    def __init__(
        self,
        request_sha256: str,
        sink: HookHealthSpoolCaptureSinkV1,
        spool_identity: tuple[object, ...],
        seal: object,
    ) -> None:
        if seal is not _HOOK_HEALTH_CAPABILITY_SEAL:
            raise ProcessSupervisionError(
                "PSV1-REQUEST-INVALID", "request-validation"
            )
        self._request_sha256 = request_sha256
        self._sink = sink
        self._spool_identity = spool_identity
        self._consumed = False
        self._lock = threading.Lock()

    @property
    def consumed(self) -> bool:
        with self._lock:
            return self._consumed

    def consume(
        self,
        request: "ProcessRequestV1",
        executable_identity_sha256: str | None = None,
    ) -> None:
        actual = _hook_health_request_sha256(
            request, executable_identity_sha256
        )
        binding = request.capture_sink_binding
        if (
            type(binding) is not CaptureSinkBindingV1
            or binding._sink is not self._sink
            or _hook_spool_identity(self._sink._stdout_spool)
            != self._spool_identity
        ):
            raise ProcessSupervisionError(
                "PSV1-REQUEST-INVALID", "request-validation"
            )
        with self._lock:
            if self._consumed or not hmac.compare_digest(
                self._request_sha256, actual
            ):
                raise ProcessSupervisionError(
                    "PSV1-REQUEST-INVALID", "request-validation"
                )
            self._consumed = True

    def verify_sink(
        self,
        sink: HookHealthSpoolCaptureSinkV1,
        *,
        require_consumed: bool,
    ) -> None:
        with self._lock:
            valid = sink is self._sink and (self._consumed or not require_consumed)
        if not valid or _hook_spool_identity(sink._stdout_spool) != self._spool_identity:
            raise OSError("hook-health sink capability mismatch")


@dataclass(frozen=True)
class CaptureSinkBindingV1:
    _sink_id: str
    _sink: BoundedMemoryCaptureSinkV1 | HookHealthSpoolCaptureSinkV1
    _seal: object
    _hook_health_capability: HookHealthCapabilityV1 | None = None

    def write(self, stream: str, data: bytes) -> int:
        return self._sink.write(stream, data)

    def close(self) -> None:
        self._sink.close()

    def defer_hook_health_disposal(self, disposer: Callable[[], None]) -> bool:
        return (
            type(self._sink) is HookHealthSpoolCaptureSinkV1
            and self._sink.defer_stdout_disposal(disposer)
        )

    def bytes_for(self, stream: str) -> bytes:
        return self._sink.bytes_for(stream)

    def reference_digest(self, stream: str) -> str | None:
        return self._sink.reference_digest(stream)


MemoryCaptureSinkV1 = BoundedMemoryCaptureSinkV1


@dataclass(frozen=True)
class CwdIdentityV1:
    device: int
    inode: int
    mode: int
    owner: str
    attributes: int


@dataclass(frozen=True)
class ValidatedCwdV1:
    canonical_absolute: str
    identity: CwdIdentityV1
    executable_identity_sha256: str


@dataclass(frozen=True)
class ProcessRequestV1:
    schema_version: int
    argv: tuple[str, ...]
    resolved_executable: Path
    cwd: str
    environment: tuple[EnvironmentRowV1, ...]
    stdin_bytes: bytes | None
    deadline_monotonic: float
    capture_policy: CapturePolicyV1
    capture_sink_binding: CaptureSinkBindingV1
    settle_policy: SettlePolicyV1
    cancellation_probe: CancellationProbeV1 | None = None
    diagnostic_port: DiagnosticPortV1 | None = None
    windows_argv_profile_id: str | None = None
    request_id: str | None = None
    policy_id: str | None = None
    expected_executable_binding: ExecutableBindingV1 | None = None
    windows_parser_contract: WindowsParserContractV1 | None = None
    collect_windows_job_measurement: bool = field(default=False, kw_only=True)


def _prepared_invocation_request_sha256(request: ProcessRequestV1) -> str:
    if (
        type(request) is not ProcessRequestV1
        or type(request.capture_policy) is not CapturePolicyV1
        or type(request.settle_policy) is not SettlePolicyV1
        or type(request.argv) is not tuple
        or any(type(arg) is not str for arg in request.argv)
        or type(request.environment) is not tuple
        or any(type(row) is not EnvironmentRowV1 or type(row.name) is not str
               or type(row.value) is not str for row in request.environment)
        or type(request.cwd) is not str
        or type(request.stdin_bytes) not in {bytes, type(None)}
        or type(request.windows_parser_contract) is not WindowsParserContractV1
        or type(request.expected_executable_binding) not in {ExecutableBindingV1, type(None)}
    ):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    # Bind the actual admitted immutable fields without retaining environment,
    # stdin, or argv contents. Collaborator and sink identity are local facts.
    payload = (
        request.schema_version, request.argv, os.fspath(request.resolved_executable),
        request.cwd, tuple((row.name, row.value) for row in request.environment),
        None if request.stdin_bytes is None else hashlib.sha256(request.stdin_bytes).hexdigest(),
        request.deadline_monotonic, dataclasses.astuple(request.capture_policy),
        dataclasses.astuple(request.settle_policy), id(request.cancellation_probe),
        id(request.diagnostic_port), request.windows_argv_profile_id,
        request.request_id, request.policy_id, request.collect_windows_job_measurement,
        None if request.expected_executable_binding is None
        else dataclasses.astuple(request.expected_executable_binding),
        _parser_contract_sha256(request.windows_parser_contract),
    )
    try:
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as exc:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation") from exc
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class SdkWorkerProcessRequestV1(ProcessRequestV1):
    """SDK buffers share the existing Job's explicit committed-memory budget."""

    job_memory_limit_bytes: int = field(kw_only=True)


@dataclass(frozen=True)
class _ManagedReviewAssemblyRequestV1(ProcessRequestV1):
    """Private resident-controller request; the type is not owner authority."""

    owner_launch_scope: Callable[[], ContextManager[None]] = field(kw_only=True, repr=False, compare=False)
    launch_deadline_monotonic: float = field(kw_only=True)

    def __repr__(self) -> str:
        return "<managed review assembly request>"


def _managed_review_launch_scope(request: ProcessRequestV1):
    # Only the private fixed-operation composition supplies a real held owner
    # scope. Ordinary requests and the wire decoder never acquire this variant.
    if type(request) is _ManagedReviewAssemblyRequestV1:
        return request.owner_launch_scope()
    return nullcontext()


@dataclass(frozen=True)
class ProcessDialogueV1:
    protocol_id: str
    handler: Callable[["ProcessDialogueChannelV1"], None]
    continue_after_stdout_capture_limit: bool = False


def _hook_script_binding(path: Path) -> dict[str, object]:
    resolved = path.resolve(strict=True)
    metadata = resolved.stat()
    content = resolved.read_bytes()
    return {
        "path": os.path.normcase(str(resolved)),
        "device": metadata.st_dev,
        "inode": metadata.st_ino,
        "mode": metadata.st_mode,
        "attributes": getattr(metadata, "st_file_attributes", 0),
        "size": metadata.st_size,
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def _hook_health_request_sha256(
    request: ProcessRequestV1,
    executable_identity_sha256: str | None = None,
) -> str:
    if len(request.argv) < 2:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    payload = {
        "schemaVersion": request.schema_version,
        "argv": list(request.argv),
        "resolvedExecutableIdentity": (
            executable_identity_sha256
            if executable_identity_sha256 is not None
            else resolve_executable_identity(request.resolved_executable)
        ),
        "cwd": os.path.abspath(request.cwd),
        "environment": [
            {"name": row.name, "value": row.value} for row in request.environment
        ],
        "stdin": request.stdin_bytes,
        "deadlineMonotonicHex": request.deadline_monotonic.hex(),
        "capturePolicy": dataclasses.asdict(request.capture_policy),
        "settlePolicy": dataclasses.asdict(request.settle_policy),
        "windowsArgvProfileId": request.windows_argv_profile_id,
        "requestId": request.request_id,
        "policyId": request.policy_id,
        "hookScript": _hook_script_binding(Path(request.argv[1])),
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class StdinObservationV1:
    expected_bytes: int
    written_bytes: int
    complete: bool


@dataclass(frozen=True)
class StreamObservationV1:
    observed_bytes: int
    persisted_bytes: int
    truncated: bool
    prefix_bytes: bytes
    tail_bytes: bytes
    digest: str
    sink_reference: str | None


@dataclass(frozen=True)
class TreeObservationV1:
    backend: str
    ownership_confirmed: bool
    settlement_state: str
    tree_empty: bool
    direct_reaped: bool
    primary_thread_closed: bool
    job_handle_closed: bool


class TreeSettlementCauseV1(str, Enum):
    """First Windows-owned tree-settlement decision, not a cleanup finding."""

    READER_DRAIN_DEADLINE = "reader-drain-deadline"
    JOB_CLOSURE_INCOMPLETE = "job-closure-incomplete"
    JOB_REQUIRED_TERMINATION = "job-required-termination"
    FINAL_SETTLEMENT_AMBIGUOUS = "final-settlement-ambiguous"


@dataclass(frozen=True)
class WindowsJobMeasurementV1:
    """Known final whole-Job accounting; CPU uses 100 ns ticks, memory uses bytes."""

    user_time_100ns: int
    kernel_time_100ns: int
    peak_job_memory_bytes: int


@dataclass(frozen=True)
class ProcessResultV1:
    schema_version: int
    event_id: str
    outcome: str
    terminal_stage: str
    failure_id: str | None
    resolved_executable: str
    executable_identity_sha256: str
    argv_sha256: str
    argv_count: int
    target_exit_code: int | None
    timed_out: bool
    cancelled: bool
    duration_seconds: float
    stdin: StdinObservationV1
    stdout: StreamObservationV1
    stderr: StreamObservationV1
    tree: TreeObservationV1
    resources_closed: bool
    inheritance_poisoned: bool
    cleanup_issues: tuple[str, ...]
    run_token_sha256: str = ""
    private_artifact_retained: bool = False
    cleanup_uncertain: bool = False
    request_sha256: str | None = None
    policy_id: str | None = None
    tree_settlement_first_cause: TreeSettlementCauseV1 | None = field(
        default=None, kw_only=True
    )
    # In-process optional observation, deliberately outside the stable wire receipt.
    windows_job_measurement: WindowsJobMeasurementV1 | None = field(default=None, kw_only=True)


def _prepared_invocation_result_sha256(result: ProcessResultV1) -> str:
    def private_bytes(value: object) -> dict[str, object]:
        if type(value) is not bytes:
            raise TypeError("unsupported prepared result field")
        return {"bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()}
    return hashlib.sha256(json.dumps(
        dataclasses.asdict(result), sort_keys=True, separators=(",", ":"),
        default=private_bytes,
    ).encode("utf-8")).hexdigest()


@dataclass(frozen=True, repr=False)
class _PreparedSettledAssociationV1:
    request: weakref.ReferenceType[ProcessRequestV1]
    sink: weakref.ReferenceType[CaptureSinkBindingV1]
    memory: weakref.ReferenceType[BoundedMemoryCaptureSinkV1]
    result: weakref.ReferenceType[ProcessResultV1]
    request_sha256: str
    result_sha256: str
    cwd: ValidatedCwdV1


@dataclass(frozen=True)
class FinalizerObservationV1:
    state: str
    resources_closed: bool
    cleanup_issues: tuple[str, ...]


@dataclass(frozen=True)
class RunTokenV1:
    runner_nonce: bytes
    counter: int

    def __post_init__(self) -> None:
        if len(self.runner_nonce) != 16 or not 1 <= self.counter <= MAX_RUN_COUNTER:
            raise ValueError("invalid run token")

    @property
    def sha256(self) -> str:
        return hashlib.sha256(
            self.runner_nonce + self.counter.to_bytes(8, "big")
        ).hexdigest()


@dataclass(frozen=True)
class RunnerCloseResultV1:
    outcome: str
    failure_id: str | None
    settled_run_token_sha256: tuple[str, ...]
    unsettled_run_token_sha256: tuple[str, ...]


@dataclass
class _LifecycleResourceV1:
    name: str
    action: Callable[[float], None]
    state: str = "OWNED"
    fd_worker: tuple[str, threading.Thread] | None = None
    deferred: bool = False
    finished_at: float | None = None


class RunLifecycleV1:
    """Sole per-run cancellation, worker, resource, and finalization owner."""

    def __init__(self, run_id: RunTokenV1, *, native_preparation: bool = False) -> None:
        self.token = run_id
        self._cancel = threading.Event()
        self._cancel_requested_at: float | None = None
        self._settled = threading.Event()
        self._condition = threading.Condition(threading.RLock())
        self._resources: list[_LifecycleResourceV1] = []
        self._workers: set[str] = set()
        self._state = "not-started"
        self._native_preparation_phase = "preparing" if native_preparation else None
        self._native_preparation: PreparedNativeWindowsLaunchV1 | None = None
        self._native_settled_association: _PreparedSettledAssociationV1 | None = None
        self._observation = FinalizerObservationV1("not-started", False, ())

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    @property
    def worker_count(self) -> int:
        with self._condition:
            return len(self._workers)

    @property
    def has_unsettled_custody(self) -> bool:
        with self._condition:
            return bool(self._workers) or any(
                resource.state != "CLOSED" for resource in self._resources
            )

    @property
    def resource_count(self) -> int:
        with self._condition:
            return len(self._resources)

    @property
    def resource_names(self) -> tuple[str, ...]:
        with self._condition:
            return tuple(resource.name for resource in self._resources)

    def has_resource(self, name: str) -> bool:
        with self._condition:
            return any(resource.name == name for resource in self._resources)

    def resource_state(self, name: str) -> str:
        with self._condition:
            resource = next(item for item in self._resources if item.name == name)
            return resource.state

    @property
    def observation(self) -> FinalizerObservationV1:
        with self._condition:
            return self._observation

    def request_cancel(self) -> None:
        with self._condition:
            if self._cancel_requested_at is None:
                self._cancel_requested_at = time.monotonic()
            self._cancel.set()
            self._condition.notify_all()

    def cancelled_before(self, deadline: float) -> bool:
        with self._condition:
            return (
                self._cancel_requested_at is not None
                and self._cancel_requested_at < deadline
            )

    @contextmanager
    def _managed_review_effect_scope(self, deadline: float):
        """Linearize recorded cancellation with one native creation or resume."""
        # Do not hold the lifecycle condition across suspended creation and
        # job/pipe preparation as a whole. Cancellation in that interval must
        # remain observable at the separate resume effect.
        with self._condition:
            if self._cancel_requested_at is not None and self._cancel_requested_at < deadline:
                raise ProcessSupervisionError("PSV1-CANCELLED", "cancellation")
            if self.cancelled or time.monotonic() >= deadline:
                raise ProcessSupervisionError("PSV1-DEADLINE", "deadline")
            yield

    @property
    def native_preparation_used(self) -> bool:
        with self._condition:
            return self._native_preparation_phase != "idle" or self._settled.is_set()

    def finish_native_preparation(self, prepared: "PreparedNativeWindowsLaunchV1") -> None:
        with self._condition:
            if self._native_preparation_phase != "preparing":
                raise ProcessSupervisionError("PSV1-INTERNAL", "request-validation")
            if self.cancelled:
                raise ProcessSupervisionError("PSV1-CANCELLED", "cancellation")
            self._native_preparation = prepared
            self._native_preparation_phase = "idle"
            self._condition.notify_all()

    def consume_native_preparation(self, prepared: "PreparedNativeWindowsLaunchV1") -> bool:
        with self._condition:
            if (self._native_preparation is not prepared
                or self._native_preparation_phase != "idle" or self._state != "not-started"):
                return False
            if self.cancelled:
                raise ProcessSupervisionError("PSV1-CANCELLED", "cancellation")
            self._native_preparation_phase = "running"
            return True

    def finalize_idle_preparation(
        self, deadline: float, *, wait_preparing: bool = True
    ) -> FinalizerObservationV1 | None:
        with self._condition:
            while self._native_preparation_phase == "preparing" and not self._settled.is_set():
                if not wait_preparing:
                    return None
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._condition.wait(remaining)
            if self._native_preparation_phase == "idle":
                self._native_preparation_phase = "closing"
            elif self._native_preparation_phase != "closing":
                return None
        return self.finalize_once(deadline)

    def register_worker(
        self, name: str, *, resource_name: str | None = None,
        thread: threading.Thread | None = None,
    ) -> None:
        with self._condition:
            if self._state != "not-started" or name in self._workers:
                raise ProcessSupervisionError("PSV1-WORKER-LIMIT", "execution")
            if len(self._workers) >= MAX_IO_WORKERS:
                raise ProcessSupervisionError("PSV1-WORKER-LIMIT", "execution")
            if resource_name is not None or thread is not None:
                resource = next(
                    (entry for entry in self._resources if entry.name == resource_name), None
                )
                if (resource is None or thread is None
                    or resource.state != "FD_OWNED" or resource.fd_worker is not None):
                    raise ProcessSupervisionError("PSV1-DESCRIPTOR-OWNERSHIP", "resource-cleanup")
                resource.fd_worker = (name, thread)
            self._workers.add(name)

    def release_worker(self, name: str) -> None:
        with self._condition:
            self._workers.discard(name)
            for resource in self._resources:
                if resource.fd_worker is not None and resource.fd_worker[0] == name:
                    resource.fd_worker = None
            self._observe_custody_change()

    def _observe_custody_change(self) -> None:
        # Update current custody, not the terminal result already returned.
        if self._state == "incomplete" and not self.has_unsettled_custody:
            self._settled.set()
        self._condition.notify_all()

    def register_resource(
        self, name: str, action: Callable[[float], None], *, deferred: bool = False,
    ) -> None:
        with self._condition:
            if self._state != "not-started" or any(
                resource.name == name for resource in self._resources
            ):
                raise ProcessSupervisionError("PSV1-INTERNAL", "resource-cleanup")
            self._resources.append(_LifecycleResourceV1(name, action, deferred=deferred))

    def transfer_resource(
        self,
        name: str,
        action: Callable[[float], None],
        *,
        state: str,
    ) -> None:
        if state not in {"HANDLE_OWNED", "FD_OWNED", "OWNED"}:
            raise ProcessSupervisionError("PSV1-INTERNAL", "resource-cleanup")
        with self._condition:
            resource = next(item for item in self._resources if item.name == name)
            if resource.state not in {"OWNED", "HANDLE_OWNED"}:
                raise ProcessSupervisionError("PSV1-DESCRIPTOR-OWNERSHIP", "resource-cleanup")
            resource.action = action
            resource.state = state

    def mark_resource_uncertain(self, name: str) -> None:
        with self._condition:
            resource = next(item for item in self._resources if item.name == name)
            resource.state = "CLOSE_UNCERTAIN"
            issues = (*self._observation.cleanup_issues, "PSV1-DESCRIPTOR-OWNERSHIP")
            self._observation = FinalizerObservationV1(
                self._observation.state, False, tuple(dict.fromkeys(issues))
            )

    def close_resource(
        self, name: str, deadline: float, *, worker_finally: bool = False,
    ) -> bool:
        with self._condition:
            resource = next(
                (item for item in reversed(self._resources) if item.name == name),
                None,
            )
            if resource is None or resource.state == "CLOSED":
                return True
            if resource.fd_worker is not None and not (
                worker_finally and resource.fd_worker[1] is threading.current_thread()
            ):
                return False
            if resource.state == "CLOSING":
                return self._wait_for_close(resource, deadline)
            if resource.state == "CLOSE_UNCERTAIN":
                return False
            resource.state = "CLOSING"
        if not resource.deferred:
            return self._perform_resource_close(resource, deadline)
        try:
            threading.Thread(
                target=self._perform_resource_close, args=(resource, deadline),
                name="orche-resource-close", daemon=True,
            ).start()
        except RuntimeError:
            self._complete_resource_close(resource, False)
            return False
        with self._condition:
            return self._wait_for_close(resource, deadline)

    def _wait_for_close(self, resource: _LifecycleResourceV1, deadline: float) -> bool:
        while resource.state == "CLOSING":
            remaining = deadline - time.monotonic()
            # Deferred cleanup still owns its file after the waiter stops.
            if remaining <= 0 or (resource.deferred and self.cancelled):
                return False
            self._condition.wait(remaining)
        return resource.state == "CLOSED"

    def _perform_resource_close(self, resource: _LifecycleResourceV1, deadline: float) -> bool:
        try:
            resource.action(max(0.0, deadline - time.monotonic()))
        except BaseException:
            self._complete_resource_close(resource, False)
            return False
        self._complete_resource_close(resource, True)
        return True

    def _complete_resource_close(self, resource: _LifecycleResourceV1, complete: bool) -> None:
        finished_at = time.monotonic()
        with self._condition:
            resource.finished_at = finished_at
            resource.state = "CLOSED" if complete else "CLOSE_UNCERTAIN"
            if not complete:
                issues = (*self._observation.cleanup_issues, "PSV1-RESOURCE-CLOSE")
                self._observation = FinalizerObservationV1(
                    self._observation.state, False, tuple(dict.fromkeys(issues)),
                )
            self._observe_custody_change()

    def resource_finished_by(self, name: str, deadline: float) -> bool:
        with self._condition:
            return any(
                resource.name == name and resource.finished_at is not None
                and resource.finished_at < deadline
                for resource in self._resources
            )

    def finalize_once(
        self, deadline: float, *, deferred_deadline: float | None = None,
    ) -> FinalizerObservationV1:
        with self._condition:
            if self._state in {"complete", "incomplete"}:
                return self._observation
            if self._state == "running":
                while self._state == "running" and time.monotonic() < deadline:
                    self._condition.wait(max(0.0, deadline - time.monotonic()))
                return self._observation
            self._state = "running"
            if self._native_preparation_phase is not None:
                self._native_preparation_phase = "closing"
                self._condition.notify_all()
        issues = list(self._observation.cleanup_issues)
        for resource in tuple(reversed(self._resources)):
            if resource.state == "CLOSED":
                continue
            if resource.state == "CLOSE_UNCERTAIN":
                issues.append("PSV1-DESCRIPTOR-OWNERSHIP")
                continue
            cutoff = deadline
            if resource.deferred and deferred_deadline is not None:
                cutoff = deferred_deadline
            if not resource.deferred and time.monotonic() >= cutoff:
                issues.append("PSV1-RUNNER-CLOSE-INCOMPLETE")
                continue
            if not self.close_resource(resource.name, cutoff):
                issues.append("PSV1-RESOURCE-CLOSE")
        with self._condition:
            issues.extend(self._observation.cleanup_issues)
            if self._workers or any(resource.state != "CLOSED" for resource in self._resources):
                issues.append("PSV1-RUNNER-CLOSE-INCOMPLETE")
            complete = not issues
            self._state = "complete" if complete else "incomplete"
            self._observation = FinalizerObservationV1(
                self._state,
                complete,
                tuple(dict.fromkeys(issues)),
            )
            self._condition.notify_all()
            return self._observation

    def mark_settled(self) -> None:
        self._settled.set()
        with self._condition:
            self._condition.notify_all()

    def wait_settled(self, deadline: float) -> bool:
        return self._settled.wait(max(0.0, deadline - time.monotonic()))


class FinalizerV1:
    """One-shot reverse-order cleanup owner."""

    def __init__(self, actions: Iterable[Callable[[], None]] = ()) -> None:
        self._lifecycle = RunLifecycleV1(RunTokenV1(b"\0" * 16, 1))
        for index, action in enumerate(actions):
            self._lifecycle.register_resource(
                f"compat-{index}", lambda _remaining, action=action: action()
            )

    @property
    def observation(self) -> FinalizerObservationV1:
        return self._lifecycle.observation

    def finalize_once(self) -> FinalizerObservationV1:
        return self._lifecycle.finalize_once(time.monotonic() + 5.0)




class _StreamAccumulatorV1:
    def __init__(self, prefix_limit: int, tail_limit: int) -> None:
        self.observed = 0
        self.persisted = 0
        self.truncated = False
        self.prefix = bytearray()
        self.tail = bytearray()
        self.digest = hashlib.sha256()
        self.prefix_limit = prefix_limit
        self.tail_limit = tail_limit

    def observe(self, data: bytes) -> None:
        self.observed += len(data)

    def persist(self, data: bytes) -> None:
        if not data:
            return
        self.persisted += len(data)
        self.digest.update(data)
        needed = max(0, self.prefix_limit - len(self.prefix))
        if needed:
            self.prefix.extend(data[:needed])
        if self.tail_limit:
            if len(data) >= self.tail_limit:
                self.tail[:] = data[-self.tail_limit :]
            else:
                overflow = max(0, len(self.tail) + len(data) - self.tail_limit)
                if overflow:
                    del self.tail[:overflow]
                self.tail.extend(data)


class BoundedCaptureV1:
    """Thread-safe aggregate bounded capture with per-stream diagnostics."""

    def __init__(self, policy: CapturePolicyV1, sink: CaptureSinkV1 | None = None) -> None:
        validate_capture_policy(policy)
        self.policy = policy
        self.sink = sink
        self._streams = {
            name: _StreamAccumulatorV1(
                policy.prefix_limit_per_stream, policy.tail_limit_per_stream
            )
            for name in ("stdout", "stderr")
        }
        self._persisted = 0
        # Monitoring signals must remain observable while a sink write is blocked.
        self._limit_crossed = threading.Event()
        self._io_failed = threading.Event()
        self._lock = threading.Lock()
        self._spool_stdout_lock = threading.Lock()

    @property
    def limit_crossed(self) -> bool:
        return self._limit_crossed.is_set()

    @property
    def io_failed(self) -> bool:
        return self._io_failed.is_set()

    @property
    def is_hook_health_spool(self) -> bool:
        return (
            type(self.sink) is CaptureSinkBindingV1
            and self.sink._sink_id == "hook-health-spool-v1"
            and self.sink._hook_health_capability is not None
            and self.sink._hook_health_capability.consumed
        )

    def feed(self, stream: str, data: bytes) -> None:
        if stream not in self._streams or not isinstance(data, bytes):
            raise ProcessSupervisionError("PSV1-CAPTURE-IO", "execution")
        if stream == "stdout" and self.is_hook_health_spool:
            # Serialize the spool writes, not observations or stderr capture.
            assert self.sink is not None
            with self._spool_stdout_lock:
                target = self._streams[stream]
                with self._lock:
                    target.observe(data)
                if data:
                    try:
                        if self.sink.write(stream, data) != len(data):
                            raise OSError("short capture sink write")
                    except BaseException:
                        self._io_failed.set()
                        return
                    with self._lock:
                        target.persist(data)
            return
        with self._lock:
            target = self._streams[stream]
            target.observe(data)
            remaining = self.policy.aggregate_persisted_limit - self._persisted
            per_stream_limit = getattr(
                self.policy, "per_stream_persisted_limit", None
            )
            if per_stream_limit is not None:
                remaining = min(remaining, per_stream_limit - target.persisted)
            accepted = data[: max(0, remaining)]
            if accepted:
                try:
                    if self.sink is not None:
                        written = self.sink.write(stream, accepted)
                        if written != len(accepted):
                            raise OSError("short capture sink write")
                except BaseException:
                    self._io_failed.set()
                    return
                target.persist(accepted)
                self._persisted += len(accepted)
            if len(accepted) != len(data):
                target.truncated = True
                self._limit_crossed.set()

    def snapshot(self) -> dict[str, StreamObservationV1]:
        with self._lock:
            return {
                name: StreamObservationV1(
                    observed_bytes=item.observed,
                    persisted_bytes=item.persisted,
                    truncated=item.truncated,
                    prefix_bytes=bytes(item.prefix),
                    tail_bytes=bytes(item.tail),
                    digest=item.digest.hexdigest(),
                    sink_reference=(
                        self.sink.reference_digest(name)
                        if self.sink is not None and not (
                            name == "stdout" and self.is_hook_health_spool
                            and item.observed != item.persisted
                        )
                        else None
                    ),
                )
                for name, item in self._streams.items()
            }


def write_all_bytes(data: bytes, write: Callable[[memoryview], int]) -> int:
    """Deliver every byte or raise a stable short-write/broken-pipe failure."""

    view = memoryview(data)
    offset = 0
    while offset < len(view):
        try:
            written = write(view[offset:])
        except (BrokenPipeError, ConnectionResetError, OSError) as exc:
            if isinstance(exc, OSError) and exc.errno not in {
                None,
                errno.EPIPE,
                errno.ECONNRESET,
                errno.EBADF,
            }:
                raise
            raise ProcessSupervisionError(
                "PSV1-STDIN-BROKEN-PIPE", "stdin-delivery"
            ) from exc
        if not isinstance(written, int) or written <= 0:
            raise ProcessSupervisionError(
                "PSV1-STDIN-SHORT-WRITE", "stdin-delivery"
            )
        offset += written
    return offset


def serialize_msvcrt_argv(argv: Sequence[str]) -> str:
    return subprocess.list2cmdline(tuple(argv))


def _windows_argv_roundtrip(argv: Sequence[str]) -> tuple[str, ...]:
    if os.name != "nt":
        raise ProcessSupervisionError("PSV1-ARGV-ATTESTATION", "request-validation")
    from ctypes import wintypes

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    command_line_to_argv = shell32.CommandLineToArgvW
    command_line_to_argv.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    command_line_to_argv.restype = ctypes.POINTER(wintypes.LPWSTR)
    local_free = kernel32.LocalFree
    local_free.argtypes = [ctypes.c_void_p]
    local_free.restype = ctypes.c_void_p
    count = ctypes.c_int()
    parsed = command_line_to_argv(serialize_msvcrt_argv(argv), ctypes.byref(count))
    if not parsed:
        raise ProcessSupervisionError("PSV1-ARGV-ATTESTATION", "request-validation")
    try:
        return tuple(parsed[index] for index in range(count.value))
    finally:
        local_free(parsed)


def _json_argv_sha256(argv: Sequence[str]) -> str:
    return hashlib.sha256(
        json.dumps(list(argv), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _is_reparse(metadata: os.stat_result) -> bool:
    return bool(getattr(metadata, "st_file_attributes", 0) & 0x400)


def _windows_owner_attributed(owner: bytes, user: bytes, default_owner: bytes | None,
                              groups: tuple[tuple[bytes, int], ...] | None) -> bool:
    """Accept the process user or its exact Windows-permitted default owner.

    TOKEN_OWNER group semantics require SE_GROUP_OWNER and not DENY_ONLY.
    This is owner attribution, not an exclusive-user DACL or sandbox claim.
    """
    if owner == user:
        return True
    return owner == default_owner and groups is not None and any(
        sid == owner and attributes & 0x8 and not attributes & 0x10
        for sid, attributes in groups
    )


def _windows_owner_digest(path: Path) -> str:
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_named = advapi32.GetNamedSecurityInfoW
    get_named.argtypes = [
        wintypes.LPWSTR,
        ctypes.c_int,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    get_named.restype = wintypes.DWORD
    open_process_identity = advapi32.OpenProcessToken
    open_process_identity.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    open_process_identity.restype = wintypes.BOOL
    read_process_identity = advapi32.GetTokenInformation
    read_process_identity.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    read_process_identity.restype = wintypes.BOOL
    valid_sid = advapi32.IsValidSid
    valid_sid.argtypes = [ctypes.c_void_p]
    valid_sid.restype = wintypes.BOOL
    sid_length = advapi32.GetLengthSid
    sid_length.argtypes = [ctypes.c_void_p]
    sid_length.restype = wintypes.DWORD
    close = kernel32.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    local_free = kernel32.LocalFree
    local_free.argtypes = [ctypes.c_void_p]
    local_free.restype = ctypes.c_void_p
    owner_sid = ctypes.c_void_p()
    descriptor = ctypes.c_void_p()
    status = get_named(str(path), 1, 1, ctypes.byref(owner_sid), None, None, None, ctypes.byref(descriptor))
    if status != 0 or not owner_sid.value:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    token = wintypes.HANDLE()
    try:
        if not open_process_identity(
            kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)
        ):
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        def token_information(kind: int, minimum: int):
            needed = wintypes.DWORD()
            read_process_identity(token, kind, None, 0, ctypes.byref(needed))
            if needed.value < minimum:
                raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
            buffer = ctypes.create_string_buffer(needed.value)
            capacity = len(buffer)
            if (not read_process_identity(token, kind, buffer, capacity, ctypes.byref(needed))
                    or not minimum <= needed.value <= capacity):
                raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
            return buffer, needed.value

        def sid_bytes(pointer):
            if not pointer or not valid_sid(pointer):
                raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
            length = sid_length(pointer)
            if not length:
                raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
            return ctypes.string_at(pointer, length)

        # Keep returned buffers alive while their embedded SID pointers are read.
        user_buffer, _ = token_information(1, ctypes.sizeof(ctypes.c_void_p))  # TokenUser
        actual_owner = sid_bytes(owner_sid)
        user = sid_bytes(ctypes.cast(user_buffer, ctypes.POINTER(ctypes.c_void_p))[0])
        default_owner = None
        groups = None
        if actual_owner != user:
            owner_buffer, _ = token_information(4, ctypes.sizeof(ctypes.c_void_p))  # TokenOwner
            default_owner = sid_bytes(ctypes.cast(owner_buffer, ctypes.POINTER(ctypes.c_void_p))[0])
            if actual_owner != default_owner:
                raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")

            class SidAndAttributes(ctypes.Structure):
                _fields_ = [("sid", ctypes.c_void_p), ("attributes", wintypes.DWORD)]

            class TokenGroups(ctypes.Structure):
                _fields_ = [("count", wintypes.DWORD), ("groups", SidAndAttributes * 1)]

            offset = TokenGroups.groups.offset
            group_buffer, returned = token_information(2, offset)  # TokenGroups
            count = ctypes.cast(group_buffer, ctypes.POINTER(wintypes.DWORD))[0]
            if count > (returned - offset) // ctypes.sizeof(SidAndAttributes):
                raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
            rows = (SidAndAttributes * count).from_buffer(group_buffer, offset)
            groups = tuple((sid_bytes(row.sid), row.attributes) for row in rows)
        if not _windows_owner_attributed(actual_owner, user, default_owner, groups):
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        return hashlib.sha256(actual_owner).hexdigest()
    finally:
        if token:
            close(token)
        if descriptor:
            local_free(descriptor)


def bind_cwd_identity(path: str) -> CwdIdentityV1:
    try:
        if not isinstance(path, str):
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        path_text = path
        if "\0" in path_text or len(path_text.encode("utf-8")) > MAX_PATH_BYTES:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        absolute = Path(os.path.abspath(path))
        if not absolute.is_absolute():
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        chain = tuple(reversed((absolute, *absolute.parents)))
        for component in chain:
            metadata = component.lstat()
            if stat.S_ISLNK(metadata.st_mode) or _is_reparse(metadata):
                raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        metadata = absolute.stat()
        if not stat.S_ISDIR(metadata.st_mode):
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        if os.name == "nt":
            owner = _windows_owner_digest(absolute)
        else:
            if metadata.st_uid != os.geteuid() or metadata.st_mode & 0o022:
                raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
            owner = str(metadata.st_uid)
        return CwdIdentityV1(
            metadata.st_dev,
            metadata.st_ino,
            metadata.st_mode,
            owner,
            getattr(metadata, "st_file_attributes", 0),
        )
    except ProcessSupervisionError:
        raise
    except (OSError, ValueError, UnicodeError) as exc:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation") from exc


def _python_origin() -> tuple[Path, int, int] | None:
    """Resolve only the host interpreter. Never follow a request's candidate here."""
    try:
        source = Path(sys.executable)
        if not source.is_absolute():
            return None
        leaf = source.lstat()
        if not stat.S_ISREG(leaf.st_mode) or _is_reparse(leaf):
            return None
        image = source.resolve(strict=True)
        info = image.lstat()
        if (not stat.S_ISREG(info.st_mode) or _is_reparse(info)
                or not info.st_ino or not os.path.samestat(leaf, info)):
            return None
        return image, info.st_dev, info.st_ino
    except (OSError, RuntimeError, ValueError):
        return None


# A version-manager directory can be redirected while this runner is alive.
_WINDOWS_PYTHON_ORIGIN = _python_origin() if os.name == "nt" else None


def _bound_python_image(executable: Path, device: int, inode: int) -> bool:
    """After acquisition compare the held object, never resolve a path again."""
    if os.name != "nt":
        return os.path.normcase(str(executable)) == os.path.normcase(os.path.abspath(sys.executable))
    return (executable, device, inode) == _WINDOWS_PYTHON_ORIGIN


def is_current_python_image(executable: Path) -> bool:
    """Require the canonical spelling and the original interpreter's file identity."""
    if os.name != "nt":
        return executable.resolve() == Path(sys.executable).resolve()
    origin = _WINDOWS_PYTHON_ORIGIN
    return origin is not None and executable == origin[0] and _python_origin() == origin


def _stream_executable_binding(path: Path) -> tuple[str, str]:
    try:
        absolute = Path(path)
        if not absolute.is_absolute():
            raise OSError("not absolute")
        metadata = absolute.stat()
        leaf = absolute.lstat()
        if (
            not stat.S_ISREG(metadata.st_mode)
            or stat.S_ISLNK(leaf.st_mode)
            or _is_reparse(leaf)
        ):
            raise OSError("not ordinary executable")
        digest = hashlib.sha256()
        with absolute.open("rb") as stream:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
        digest.update(struct.pack(">QQ", metadata.st_size, metadata.st_mtime_ns & ((1 << 64) - 1)))
        identity = digest.hexdigest()
        if is_current_python_image(absolute):
            version_source = (
                f"python:{sys.version_info.major}.{sys.version_info.minor}."
                f"{sys.version_info.micro}:{identity}"
            )
        else:
            version_source = f"native:{identity}"
        version = hashlib.sha256(version_source.encode("ascii")).hexdigest()
        return identity, version
    except (OSError, ValueError, OverflowError, UnicodeError) as exc:
        raise ProcessSupervisionError(
            "PSV1-EXECUTABLE-UNRESOLVED", "request-validation"
        ) from exc


def resolve_executable_identity(path: Path) -> str:
    return _stream_executable_binding(path)[0]


def resolve_executable_version(path: Path) -> str:
    return _stream_executable_binding(path)[1]


def _argv_shape_sha256(argv: Sequence[str]) -> str:
    shapes: list[tuple[str, ...]] = []
    for index, item in enumerate(argv):
        classes: list[str] = ["argv0" if index == 0 else "argument"]
        if not item:
            classes.append("empty")
        if any(character.isspace() for character in item):
            classes.append("whitespace")
        if '"' in item:
            classes.append("quote")
        if '\\"' in item:
            classes.append("backslash-before-quote")
        if item.endswith("\\"):
            classes.append("trailing-backslash")
        if any(ord(character) > 127 for character in item):
            classes.append("non-ascii")
        if "/" in item or "\\" in item or (len(item) >= 2 and item[1] == ":"):
            classes.append("path-like")
        shapes.append(tuple(classes))
    encoded = json.dumps(shapes, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _probe_environment_rows(
    rows: Sequence[EnvironmentRowV1],
) -> tuple[EnvironmentRowV1, ...]:
    allowed = {
        "LANG", "LC_ALL", "PATH", "PATHEXT", "PYTHONIOENCODING",
        "SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "WINDIR",
    }
    return tuple(
        sorted(
            (row for row in rows if row.name.upper() in allowed),
            key=lambda row: row.name.casefold(),
        )
    )


def _internal_probe_request_sha256(
    request: ProcessRequestV1,
    profile_id: str,
    purpose: str,
    executable_identity_sha256: str | None = None,
) -> str:
    payload = {
        "schemaVersion": request.schema_version,
        "profileId": profile_id,
        "purpose": purpose,
        "argv": list(request.argv),
        "resolvedExecutableIdentity": (
            executable_identity_sha256
            if executable_identity_sha256 is not None
            else resolve_executable_identity(request.resolved_executable)
        ),
        "cwd": request.cwd,
        "environment": [
            {"name": row.name, "value": row.value} for row in request.environment
        ],
        "stdin": None if request.stdin_bytes is None else "present",
        "deadlineMonotonicHex": request.deadline_monotonic.hex(),
        "capturePolicy": dataclasses.asdict(request.capture_policy),
        "settlePolicy": dataclasses.asdict(request.settle_policy),
        "windowsArgvProfileId": request.windows_argv_profile_id,
    }
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class WindowsArgvAdmissionOwnerV1:
    """Runner-owned issuer and consumer of same-run Windows argv evidence."""

    def __init__(
        self,
        seal: object,
        run_internal_probe: Callable[
            [RunLifecycleV1, ProcessRequestV1, WindowsInternalProbeAdmissionV1],
            ProcessResultV1,
        ],
    ) -> None:
        if seal is not _WINDOWS_ARGV_ADMISSION_SEAL:
            raise ProcessSupervisionError(
                "PSV1-ARGV-ATTESTATION", "request-validation"
            )
        self._seal = seal
        self._run_internal_probe = run_internal_probe
        self._consumed_run_tokens: set[str] = set()
        self._consumed_internal: set[tuple[str, str]] = set()
        self._lock = threading.Lock()

    def _probe_request(
        self,
        lifecycle: RunLifecycleV1,
        cwd: str,
        environment: tuple[EnvironmentRowV1, ...],
        deadline_monotonic: float,
        executable: Path,
        profile_id: str,
        purpose: str,
        argv: tuple[str, ...],
        executable_identity_sha256: str,
        cancellation_probe: CancellationProbeV1 | None = None,
    ) -> tuple[ProcessRequestV1, WindowsInternalProbeAdmissionV1]:
        if lifecycle.cancelled or deadline_monotonic <= time.monotonic():
            raise ProcessSupervisionError("PSV1-DEADLINE", "deadline")
        sink = CaptureSinkBindingV1(
            "bounded-memory-v1", BoundedMemoryCaptureSinkV1(), _SINK_BINDING_SEAL
        )
        remaining = max(0.001, deadline_monotonic - time.monotonic())
        probe_request = ProcessRequestV1(
            schema_version=1,
            argv=argv,
            resolved_executable=executable,
            cwd=cwd,
            environment=_probe_environment_rows(environment),
            stdin_bytes=None,
            deadline_monotonic=deadline_monotonic,
            capture_policy=CapturePolicyV1(
                "windows-internal-argv-probe-v1",
                _WINDOWS_INTERNAL_PROBE_CAPTURE_BYTES,
                _WINDOWS_INTERNAL_PROBE_CAPTURE_BYTES,
                0,
                16 * 1024,
            ),
            capture_sink_binding=sink,
            settle_policy=SettlePolicyV1(min(5.0, remaining)),
            cancellation_probe=cancellation_probe,
            windows_argv_profile_id=None,
        )
        admission = WindowsInternalProbeAdmissionV1(
            1,
            lifecycle.token.sha256,
            profile_id,
            purpose,
            _internal_probe_request_sha256(
                probe_request,
                profile_id,
                purpose,
                executable_identity_sha256,
            ),
            executable_identity_sha256,
            deadline_monotonic,
            _WINDOWS_INTERNAL_PROBE_ADMISSION_SEAL,
        )
        return probe_request, admission

    def _execute_probe(
        self,
        lifecycle: RunLifecycleV1,
        probe_request: ProcessRequestV1,
        admission: WindowsInternalProbeAdmissionV1,
    ) -> bytes:
        result = self._run_internal_probe(lifecycle, probe_request, admission)
        if (
            result.failure_id is not None
            or result.outcome != "success"
            or result.target_exit_code != 0
            or not result.tree.tree_empty
            or not result.resources_closed
            or result.cleanup_uncertain
            or result.stdout.truncated
            or result.stderr.truncated
        ):
            raise _WindowsArgvProbeFailure(result)
        if time.monotonic() >= probe_request.deadline_monotonic:
            raise ProcessSupervisionError("PSV1-DEADLINE", "deadline")
        return probe_request.capture_sink_binding.bytes_for("stdout")

    def _python_probe(
        self,
        lifecycle: RunLifecycleV1,
        request: ProcessRequestV1,
        executable: Path,
        executable_launch_owner: "_ExecutableLaunchOwnerV1",
    ) -> tuple[str, str, str]:
        binding = executable_launch_owner.binding
        if binding is None or not _bound_python_image(executable, binding.device, binding.inode):
            raise ProcessSupervisionError(
                "PSV1-ARGV-ATTESTATION", "request-validation"
            )
        probe = (
            str(executable),
            "-I",
            "-B",
            "-c",
            _PYTHON_ARGV_ECHO_HELPER,
            *_WINDOWS_ARGV_PROBE_CANARIES,
        )
        if len(serialize_msvcrt_argv(probe).encode("utf-16-le")) // 2 > MAX_WINDOWS_COMMAND_LINE_UNITS:
            raise ProcessSupervisionError(
                "PSV1-ARGV-ATTESTATION", "request-validation"
            )
        probe_request, admission = self._probe_request(
            cwd=request.cwd,
            environment=request.environment,
            deadline_monotonic=request.deadline_monotonic,
            lifecycle=lifecycle,
            executable=executable,
            profile_id="python-validator-json-echo-v1",
            purpose="python-json-argv-echo-v1",
            argv=probe,
            executable_identity_sha256=executable_launch_owner.identity_sha256,
        )
        try:
            stdout = self._execute_probe(lifecycle, probe_request, admission)
        except BaseException:
            lifecycle.close_resource(
                executable_launch_owner.resource_name,
                time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS,
            )
            raise
        try:
            observed_tail = json.loads(stdout.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProcessSupervisionError(
                "PSV1-ARGV-ATTESTATION", "request-validation"
            ) from exc
        if (
            not isinstance(observed_tail, list)
            or not all(isinstance(item, str) for item in observed_tail)
        ):
            raise ProcessSupervisionError(
                "PSV1-ARGV-ATTESTATION", "request-validation"
            )
        requested_argv = (request.argv[0], *_WINDOWS_ARGV_PROBE_CANARIES)
        observed = (request.argv[0], *observed_tail)
        return (
            "python-json-argv-echo-v1",
            _json_argv_sha256(requested_argv),
            _json_argv_sha256(observed),
        )

    def _git_probe(
        self,
        lifecycle: RunLifecycleV1,
        request: ProcessRequestV1,
        executable: Path,
        executable_launch_owner: "_ExecutableLaunchOwnerV1",
    ) -> tuple[str, str, str]:
        if executable.name.casefold() not in {"git", "git.exe"}:
            raise ProcessSupervisionError(
                "PSV1-ARGV-ATTESTATION", "request-validation"
            )
        probe = (
            str(executable),
            "rev-parse",
            "--sq-quote",
            "--",
            *_WINDOWS_ARGV_PROBE_CANARIES,
        )
        if len(serialize_msvcrt_argv(probe).encode("utf-16-le")) // 2 > MAX_WINDOWS_COMMAND_LINE_UNITS:
            raise ProcessSupervisionError(
                "PSV1-ARGV-ATTESTATION", "request-validation"
            )
        probe_request, admission = self._probe_request(
            cwd=request.cwd,
            environment=request.environment,
            deadline_monotonic=request.deadline_monotonic,
            lifecycle=lifecycle,
            executable=executable,
            profile_id="git-rev-parse-sq-quote-v1",
            purpose="git-rev-parse-sq-quote-v1",
            argv=probe,
            executable_identity_sha256=executable_launch_owner.identity_sha256,
        )
        try:
            stdout = self._execute_probe(lifecycle, probe_request, admission)
        except BaseException:
            lifecycle.close_resource(
                executable_launch_owner.resource_name,
                time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS,
            )
            raise
        try:
            parsed = tuple(shlex.split(stdout.decode("utf-8"), posix=True))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ProcessSupervisionError(
                "PSV1-ARGV-ATTESTATION", "request-validation"
            ) from exc
        if not parsed or parsed[0] != "--":
            raise ProcessSupervisionError(
                "PSV1-ARGV-ATTESTATION", "request-validation"
            )
        requested_argv = (request.argv[0], *_WINDOWS_ARGV_PROBE_CANARIES)
        observed = (request.argv[0], *parsed[1:])
        return (
            "git-rev-parse-sq-quote-v1",
            _json_argv_sha256(requested_argv),
            _json_argv_sha256(observed),
        )

    def admit(
        self,
        lifecycle: RunLifecycleV1,
        request: ProcessRequestV1,
        executable_launch_owner: "_ExecutableLaunchOwnerV1",
    ) -> WindowsArgvAdmissionV1:
        profile_id = request.windows_argv_profile_id
        if profile_id not in _WINDOWS_ARGV_PROFILES:
            raise ProcessSupervisionError(
                "PSV1-ARGV-CODEC-UNSUPPORTED", "request-validation"
            )
        executable = Path(request.resolved_executable)
        launch_owner = executable_launch_owner
        prompt_binding: tuple[str, str, str] | None = None
        executable_binding: ExecutableBindingV1 | None = None
        contract = request.windows_parser_contract
        if profile_id == "native-parser-contract-v1":
            _validate_windows_parser_contract(contract)
            executable_binding = launch_owner.binding
            if executable_binding is None or launch_owner._closed or (
                request.expected_executable_binding is not None
                and not _expected_executable_binding_matches(
                    request.expected_executable_binding, executable_binding
                )
            ):
                raise ProcessSupervisionError(
                    "PSV1-EXECUTABLE-UNRESOLVED", "request-validation"
                )
            identity = launch_owner.identity_sha256
            version = launch_owner.version_sha256
        elif _is_kimi_executable_profile(profile_id):
            executable_binding = launch_owner.binding
            if executable_binding is None or (
                request.expected_executable_binding is not None
                and not _expected_executable_binding_matches(
                    request.expected_executable_binding, executable_binding
                )
            ):
                raise ProcessSupervisionError(
                    "PSV1-EXECUTABLE-UNRESOLVED", "request-validation"
                )
            identity = executable_binding.sha256
            version = hashlib.sha256(
                f"kimi-release:{executable_binding.size}:{identity}".encode("ascii")
            ).hexdigest()
        else:
            identity = launch_owner.identity_sha256
            version = launch_owner.version_sha256
        if profile_id == "native-parser-contract-v1":
            probe_kind = "parser-contract-v1"
            requested = observed = None
        elif profile_id == "python-hook-health-v1":
            binding = launch_owner.binding
            if (
                binding is None
                or not _bound_python_image(executable, binding.device, binding.inode)
                or len(request.argv) < 2
                or not Path(request.argv[1]).is_absolute()
                or Path(request.argv[1]).name != "check-hook-health.py"
                or not Path(request.argv[1]).is_file()
            ):
                raise ProcessSupervisionError(
                    "PSV1-ARGV-CODEC-UNSUPPORTED", "request-validation"
                )
            probe_kind, requested, observed = self._python_probe(
                lifecycle, request, executable, launch_owner
            )
        elif profile_id == "python-validator-json-echo-v1":
            probe_kind, requested, observed = self._python_probe(
                lifecycle, request, executable, launch_owner
            )
        elif profile_id == SdkWorkerWindowsProfileV1.profile_id:
            if request.argv != SdkWorkerWindowsProfileV1.build_argv():
                raise ProcessSupervisionError(
                    "PSV1-ARGV-CODEC-UNSUPPORTED", "request-validation"
                )
            probe_kind, requested, observed = self._python_probe(
                lifecycle, request, executable, launch_owner
            )
        elif profile_id == "git-rev-parse-sq-quote-v1":
            probe_kind, requested, observed = self._git_probe(
                lifecycle, request, executable, launch_owner
            )
        elif profile_id == "repository-transfer-git-v1":
            probe_kind, requested, observed = self._git_probe(
                lifecycle, request, executable, launch_owner
            )
        elif profile_id == KimiWindowsProfileV1.profile_id:
            if (
                request.argv != (str(executable), "acp")
                or _windows_argv_roundtrip(request.argv) != request.argv
            ):
                raise ProcessSupervisionError(
                    "PSV1-ARGV-ATTESTATION", "request-validation"
                )
            probe_kind = "kimi-acp-one-shot-v1"
            requested = observed = _json_argv_sha256(request.argv)
        elif profile_id == KimiWindowsProfileV1.probe_profile_id:
            if (
                request.argv not in {
                    (str(executable), "--version"),
                    (str(executable), "--help"),
                }
                or _windows_argv_roundtrip(request.argv) != request.argv
            ):
                raise ProcessSupervisionError(
                    "PSV1-ARGV-ATTESTATION", "request-validation"
                )
            probe_kind = "kimi-metadata-probe-v2"
            requested = observed = _json_argv_sha256(request.argv)
        else:
            raise ProcessSupervisionError(
                "PSV1-ARGV-CODEC-UNSUPPORTED", "request-validation"
            )
        if profile_id != "native-parser-contract-v1" and not hmac.compare_digest(requested, observed):
            raise ProcessSupervisionError(
                "PSV1-ARGV-ATTESTATION", "request-validation"
            )
        expires = request.deadline_monotonic
        return WindowsArgvAdmissionV1(
            1,
            lifecycle.token.sha256,
            profile_id,
            "msvcrt-v1",
            identity,
            version,
            _json_argv_sha256(request.argv),
            _argv_shape_sha256(request.argv),
            probe_kind,
            requested,
            observed,
            expires,
            "pass",
            _WINDOWS_ARGV_ADMISSION_SEAL,
            None if profile_id == "native-parser-contract-v1" else _WINDOWS_ARGV_CHILD_EVIDENCE_SEAL,
            *(prompt_binding or (None, None, None)),
            executable_binding,
            _parser_contract_sha256(contract) if profile_id == "native-parser-contract-v1" else None,
        )

    def consume(
        self,
        lifecycle: RunLifecycleV1,
        request: ProcessRequestV1,
        admission: WindowsArgvAdmissionV1,
        launch_owner: "_ExecutableLaunchOwnerV1",
    ) -> None:
        if type(admission) is not WindowsArgvAdmissionV1:
            raise ProcessSupervisionError("PSV1-ARGV-ATTESTATION", "request-validation")
        executable = Path(request.resolved_executable)
        if (
            launch_owner._closed
            or os.path.normcase(str(launch_owner.path))
            != os.path.normcase(os.path.abspath(executable))
        ):
            raise ProcessSupervisionError(
                "PSV1-ARGV-ATTESTATION", "request-validation"
            )
        generic = admission.profile_id == "native-parser-contract-v1"
        if generic:
            _validate_windows_parser_contract(request.windows_parser_contract)
        executable_binding = (
            launch_owner.binding if generic or _is_kimi_executable_profile(admission.profile_id) else None
        )
        if executable_binding is not None:
            if generic:
                identity = launch_owner.identity_sha256
                version = launch_owner.version_sha256
            else:
                identity = executable_binding.sha256
                version = hashlib.sha256(
                    f"kimi-release:{executable_binding.size}:{identity}".encode("ascii")
                ).hexdigest()
        else:
            identity = launch_owner.identity_sha256
            version = launch_owner.version_sha256
        prompt_binding = (None, None, None)
        valid = (
            type(admission) is WindowsArgvAdmissionV1
            and admission._seal is _WINDOWS_ARGV_ADMISSION_SEAL
            and (
                (generic and admission._child_evidence_seal is None)
                or (not generic and admission._child_evidence_seal is _WINDOWS_ARGV_CHILD_EVIDENCE_SEAL)
            )
            and admission.schema_version == 1
            and admission.run_token_sha256 == lifecycle.token.sha256
            and admission.profile_id == request.windows_argv_profile_id
            and admission.codec == "msvcrt-v1"
            and admission.resolved_executable_identity == identity
            and admission.resolved_executable_version == version
            and admission.executable_binding == executable_binding
            and (
                request.expected_executable_binding is None
                or (
                    executable_binding is not None
                    and _expected_executable_binding_matches(
                        request.expected_executable_binding, executable_binding
                    )
                )
            )
            and admission.actual_argv_sha256 == _json_argv_sha256(request.argv)
            and admission.actual_argv_shape_sha256 == _argv_shape_sha256(request.argv)
            and (
                (generic and admission.probe_kind == "parser-contract-v1"
                 and admission.probe_requested_argv_sha256 is None
                 and admission.probe_observed_argv_sha256 is None
                 and request.windows_parser_contract is not None
                 and admission.parser_contract_sha256
                 == _parser_contract_sha256(request.windows_parser_contract))
                or (not generic and request.windows_parser_contract is None
                    and admission.parser_contract_sha256 is None
                    and isinstance(admission.probe_requested_argv_sha256, str)
                    and isinstance(admission.probe_observed_argv_sha256, str)
                    and _LOWER_HEX_64.fullmatch(admission.probe_requested_argv_sha256)
                    and _LOWER_HEX_64.fullmatch(admission.probe_observed_argv_sha256)
                    and admission.probe_requested_argv_sha256
                    == admission.probe_observed_argv_sha256)
            )
            and admission.status == "pass"
            and (
                admission.prompt_file_canonical,
                admission.prompt_file_identity,
                admission.prompt_file_sha256,
            )
            == prompt_binding
        )
        if not valid:
            raise ProcessSupervisionError(
                "PSV1-ARGV-ATTESTATION", "request-validation"
            )
        if admission.expires_at_monotonic < time.monotonic():
            raise ProcessSupervisionError("PSV1-DEADLINE", "deadline")
        with self._lock:
            if admission.run_token_sha256 in self._consumed_run_tokens:
                raise ProcessSupervisionError(
                    "PSV1-ARGV-ATTESTATION", "request-validation"
                )
            self._consumed_run_tokens.add(admission.run_token_sha256)

    def _has_consumed(self, lifecycle: RunLifecycleV1) -> bool:
        with self._lock:
            return lifecycle.token.sha256 in self._consumed_run_tokens

    def _consume_internal(
        self,
        lifecycle: RunLifecycleV1,
        request: ProcessRequestV1,
        admission: WindowsInternalProbeAdmissionV1,
        executable_launch_owner: "_ExecutableLaunchOwnerV1",
    ) -> None:
        valid_profiles = {
            "python-validator-json-echo-v1": "python-json-argv-echo-v1",
            "git-rev-parse-sq-quote-v1": "git-rev-parse-sq-quote-v1",
            SdkWorkerWindowsProfileV1.metadata_probe_id: SdkWorkerWindowsProfileV1.metadata_probe_id,
        }
        valid = (
            type(admission) is WindowsInternalProbeAdmissionV1
            and admission._seal is _WINDOWS_INTERNAL_PROBE_ADMISSION_SEAL
            and admission.schema_version == 1
            and admission.run_token_sha256 == lifecycle.token.sha256
            and valid_profiles.get(admission.profile_id) == admission.purpose
            and (
                admission.profile_id != SdkWorkerWindowsProfileV1.metadata_probe_id
                or request.argv == SdkWorkerWindowsProfileV1.build_metadata_probe_argv()
            )
            and admission.request_sha256
            == _internal_probe_request_sha256(
                request,
                admission.profile_id,
                admission.purpose,
                executable_launch_owner.identity_sha256,
            )
            and admission.resolved_executable_identity
            == executable_launch_owner.identity_sha256
            and not executable_launch_owner._closed
            and admission.expires_at_monotonic == request.deadline_monotonic
            and admission.expires_at_monotonic > time.monotonic()
            and request.stdin_bytes is None
            and request.windows_argv_profile_id is None
        )
        if not valid:
            raise ProcessSupervisionError(
                "PSV1-ARGV-CODEC-UNSUPPORTED", "request-validation"
            )
        key = (admission.run_token_sha256, admission.purpose)
        with self._lock:
            if key in self._consumed_internal:
                raise ProcessSupervisionError(
                    "PSV1-ARGV-CODEC-UNSUPPORTED", "request-validation"
                )
            self._consumed_internal.add(key)


class WindowsCreateOwnerV1:
    """The sole Windows process-create seam; admission is consumed first."""

    def __init__(
        self,
        admission_owner: WindowsArgvAdmissionOwnerV1,
        request: ProcessRequestV1,
        create_process: Callable[[], object],
        executable_launch_owner: "_ExecutableLaunchOwnerV1",
    ) -> None:
        self._admission_owner = admission_owner
        self._request = request
        self._create_process = create_process
        self._executable_launch_owner = executable_launch_owner

    def create_internal_probe(
        self,
        lifecycle: RunLifecycleV1,
        admission: WindowsInternalProbeAdmissionV1,
        executable_launch_owner: "_ExecutableLaunchOwnerV1",
    ) -> object:
        self._admission_owner._consume_internal(
            lifecycle, self._request, admission, executable_launch_owner
        )
        return self._create_process()

    def create_task(
        self,
        lifecycle: RunLifecycleV1,
        request: ProcessRequestV1,
        admission: WindowsArgvAdmissionV1,
    ) -> object:
        self._admission_owner.consume(
            lifecycle,
            request,
            admission,
            self._executable_launch_owner,
        )
        if type(request) is _ManagedReviewAssemblyRequestV1:
            with lifecycle._managed_review_effect_scope(request.launch_deadline_monotonic):
                return self._create_process()
        return self._create_process()


def validate_capture_policy(policy: CapturePolicyV1) -> None:
    token = policy.policy_id
    transfer_limit = getattr(policy, "per_stream_persisted_limit", None)
    if (
        not isinstance(token, str)
        or not token
        or len(token.encode("ascii", "ignore")) != len(token)
        or len(token) > MAX_REGISTRY_TOKEN_BYTES
        or not 0 <= policy.aggregate_persisted_limit <= MAX_CAPTURE_BYTES
        or not 0 <= policy.prefix_limit_per_stream <= policy.aggregate_persisted_limit
        or not 0 <= policy.tail_limit_per_stream <= policy.aggregate_persisted_limit
        or not 1 <= policy.chunk_size <= 64 * 1024
        or (
            isinstance(policy, RepositoryTransferCapturePolicyV1)
            and (
                not isinstance(transfer_limit, int)
                or not 0 < transfer_limit <= policy.aggregate_persisted_limit
                or policy.prefix_limit_per_stream != transfer_limit
                or policy.tail_limit_per_stream != 0
            )
        )
    ):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")


def hook_health_capture_policy() -> CapturePolicyV1:
    return CapturePolicyV1(
        "hook-health-spool-v1",
        HOOK_HEALTH_STDERR_LIMIT_BYTES,
        0,
        0,
        64 * 1024,
    )


def _validate_environment(
    rows: tuple[EnvironmentRowV1, ...],
    windows_api: _WindowsKernelV1 | None = None,
) -> None:
    # A nonempty name, '=' and row NUL cost at least three UTF-8 bytes.
    if type(rows) is not tuple or len(rows) > MAX_ENVIRONMENT_BYTES // 3:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    seen: set[str] = set()
    items: list[tuple[str, str]] = []
    total = 0
    for row in rows:
        if (
            not isinstance(row, EnvironmentRowV1)
            or not isinstance(row.name, str)
            or not isinstance(row.value, str)
            or len(row.name) > MAX_ENVIRONMENT_NAME_BYTES
            or len(row.value) > MAX_ENVIRONMENT_VALUE_BYTES
            or not row.name
            or "\0" in row.name
            or "=" in row.name
            or "\0" in row.value
        ):
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        try:
            name_bytes = row.name.encode("utf-8")
            value_bytes = row.value.encode("utf-8")
            if os.name != "nt":
                os.fsencode(row.name)
                os.fsencode(row.value)
        except UnicodeError as exc:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation") from exc
        if (
            len(name_bytes) > MAX_ENVIRONMENT_NAME_BYTES
            or len(value_bytes) > MAX_ENVIRONMENT_VALUE_BYTES
        ):
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        total += len(name_bytes) + 1 + len(value_bytes) + 1
        if total > MAX_ENVIRONMENT_BYTES:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        if os.name == "nt":
            items.append((row.name, row.value))
        else:
            if row.name in seen:
                raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
            seen.add(row.name)
    if os.name == "nt":
        try:
            if windows_api is None:
                raise ProcessSupervisionError("PSV1-EXECUTABLE-UNRESOLVED", "request-validation")
            block, duplicates = windows_api.serialize_environment(items)
        except ProcessSupervisionError:
            raise
        except (AttributeError, OSError, ValueError, TypeError, _WINDOWS_JOB.WindowsJobError) as exc:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation") from exc
        if duplicates:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        if len(block.encode("utf-16-le")) // 2 > MAX_WINDOWS_ENVIRONMENT_UNITS:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")


def _validate_request_shape_before_executable_acquisition(
    request: ProcessRequestV1,
) -> None:
    if not isinstance(request, ProcessRequestV1) or request.schema_version != 1:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    managed_review_policy = (
        request.policy_id == "managed-review-assemble-v1"
        or getattr(request.capture_policy, "policy_id", None) == "managed-review-assemble-v1"
    )
    if managed_review_policy != (type(request) is _ManagedReviewAssemblyRequestV1):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    if type(request) is _ManagedReviewAssemblyRequestV1 and (
        request.argv != (str(request.resolved_executable), "assemble-review")
        or request.resolved_executable.name.casefold() != "orche-native.exe"
        or Path(request.cwd) != request.resolved_executable.parent
        or request.environment != ()
        or type(request.stdin_bytes) is not bytes
        or not 0 < len(request.stdin_bytes) <= 1024 * 1024
        or request.windows_argv_profile_id != "native-parser-contract-v1"
        or request.policy_id != "managed-review-assemble-v1"
        or request.capture_policy.policy_id != "managed-review-assemble-v1"
        or request.capture_policy.prefix_limit_per_stream != 0
        or request.capture_policy.tail_limit_per_stream != 0
        or request.diagnostic_port is not None
        or request.cancellation_probe is None
        or type(request.expected_executable_binding) is not ExecutableBindingV1
        or not callable(request.owner_launch_scope)
        or type(request.launch_deadline_monotonic) not in (int, float)
        or not math.isfinite(request.launch_deadline_monotonic)
        or request.launch_deadline_monotonic > request.deadline_monotonic
    ):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    sdk_profile = request.windows_argv_profile_id == SdkWorkerWindowsProfileV1.profile_id
    if sdk_profile != (type(request) is SdkWorkerProcessRequestV1):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    if sdk_profile:
        try:
            if request.job_memory_limit_bytes is None:
                raise ValueError("SDK worker memory budget is required")
            _WINDOWS_JOB.validate_job_memory_limit(request.job_memory_limit_bytes)
        except (ValueError, _WINDOWS_JOB.WindowsJobError) as exc:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation") from exc
    if request.windows_argv_profile_id == "native-parser-contract-v1" and type(request.argv) is not tuple:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    if not 1 <= len(request.argv) <= MAX_ARGV_COUNT:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    aggregate = 0
    for item in request.argv:
        if not isinstance(item, str) or "\0" in item:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        try:
            encoded = item.encode("utf-8")
        except UnicodeError as exc:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation") from exc
        if len(encoded) > MAX_ARG_BYTES:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        aggregate += len(encoded) + 1
    if aggregate > MAX_ARGV_BYTES:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")


def validate_process_request(
    request: ProcessRequestV1,
    executable_launch_owner: "_ExecutableLaunchOwnerV1 | None" = None,
    *,
    argv_executable_prevalidated: bool = False,
) -> ValidatedCwdV1:
    _validate_request_shape_before_executable_acquisition(request)
    executable = Path(request.resolved_executable)
    if not executable.is_absolute():
        raise ProcessSupervisionError("PSV1-EXECUTABLE-UNRESOLVED", "request-validation")
    try:
        argv_executable = Path(request.argv[0])
        if (
            not argv_executable.is_absolute()
            or (
                not argv_executable_prevalidated
                and argv_executable.resolve() != executable.resolve()
            )
            or (
                executable_launch_owner is not None
                and os.path.normcase(str(executable_launch_owner.path))
                != os.path.normcase(os.path.abspath(executable))
            )
        ):
            raise ProcessSupervisionError("PSV1-EXECUTABLE-UNRESOLVED", "request-validation")
    except (OSError, ValueError) as exc:
        raise ProcessSupervisionError("PSV1-EXECUTABLE-UNRESOLVED", "request-validation") from exc
    expected_binding = request.expected_executable_binding
    if expected_binding is not None and (
        not (_is_kimi_executable_profile(request.windows_argv_profile_id)
             or request.windows_argv_profile_id == "native-parser-contract-v1")
        or executable_launch_owner is None
        or not _expected_executable_binding_matches(
            expected_binding, executable_launch_owner.binding
        )
    ):
        raise ProcessSupervisionError(
            "PSV1-EXECUTABLE-UNRESOLVED", "request-validation"
        )
    executable_identity = (
        executable_launch_owner.identity_sha256
        if executable_launch_owner is not None
        else resolve_executable_identity(executable)
    )
    suffix = executable.suffix.casefold()
    basename = executable.name.casefold()
    if os.name == "nt":
        if suffix in {".bat", ".cmd", ".ps1", ".sh"} or basename in _WINDOWS_SHELL_HOSTS:
            raise ProcessSupervisionError("PSV1-ARGV-CODEC-UNSUPPORTED", "request-validation")
        if request.windows_argv_profile_id not in _WINDOWS_ARGV_PROFILES:
            raise ProcessSupervisionError("PSV1-ARGV-CODEC-UNSUPPORTED", "request-validation")
        if request.windows_argv_profile_id == "native-parser-contract-v1":
            _validate_windows_parser_contract(request.windows_parser_contract)
            if executable_launch_owner is None or executable_launch_owner.binding is None:
                raise ProcessSupervisionError("PSV1-EXECUTABLE-UNRESOLVED", "request-validation")
        elif request.windows_parser_contract is not None:
            raise ProcessSupervisionError("PSV1-ARGV-ATTESTATION", "request-validation")
        try:
            command = serialize_msvcrt_argv(request.argv)
            command_units = len(command.encode("utf-16-le")) // 2
        except UnicodeError as exc:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation") from exc
        if command_units > MAX_WINDOWS_COMMAND_LINE_UNITS:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    elif basename in _POSIX_SHELL_HOSTS:
        raise ProcessSupervisionError("PSV1-ARGV-CODEC-UNSUPPORTED", "request-validation")
    windows_api = None
    if os.name == "nt":
        try:
            windows_api = (
                _WindowsKernelV1()
                if executable_launch_owner is None
                else executable_launch_owner.windows_api
            )
            if windows_api is None:
                raise ProcessSupervisionError("PSV1-EXECUTABLE-UNRESOLVED", "request-validation")
        except (AttributeError, OSError, _WINDOWS_JOB.WindowsJobError) as exc:
            raise ProcessSupervisionError("PSV1-EXECUTABLE-UNRESOLVED", "request-validation") from exc
    _validate_environment(request.environment, windows_api)
    if request.stdin_bytes is not None and (
        not isinstance(request.stdin_bytes, bytes) or len(request.stdin_bytes) > MAX_STDIN_BYTES
    ):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    if not isinstance(request.deadline_monotonic, (int, float)) or not math.isfinite(request.deadline_monotonic):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    if request.deadline_monotonic <= time.monotonic():
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    validate_capture_policy(request.capture_policy)
    binding = request.capture_sink_binding
    memory_binding = (
        type(binding) is CaptureSinkBindingV1
        and getattr(binding, "_seal", None) is _SINK_BINDING_SEAL
        and getattr(binding, "_sink_id", None) == "bounded-memory-v1"
        and type(getattr(binding, "_sink", None)) is BoundedMemoryCaptureSinkV1
    )
    hook_binding = (
        type(binding) is CaptureSinkBindingV1
        and getattr(binding, "_seal", None) is _SINK_BINDING_SEAL
        and getattr(binding, "_sink_id", None) == "hook-health-spool-v1"
        and type(getattr(binding, "_sink", None)) is HookHealthSpoolCaptureSinkV1
        and request.capture_policy == hook_health_capture_policy()
        and type(getattr(binding, "_hook_health_capability", None))
        is HookHealthCapabilityV1
    )
    if hook_binding:
        binding._hook_health_capability.consume(
            request,
            (
                executable_launch_owner.identity_sha256
                if executable_launch_owner is not None
                else None
            ),
        )
    if not memory_binding and not hook_binding:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    if (
        not isinstance(request.settle_policy, SettlePolicyV1)
        or not 0 < request.settle_policy.timeout_seconds <= 5.0
    ):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    if not isinstance(request.cwd, str):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    canonical = os.path.abspath(request.cwd)
    cwd_identity = bind_cwd_identity(canonical)
    return ValidatedCwdV1(canonical, cwd_identity, executable_identity)


def _empty_stream() -> StreamObservationV1:
    return StreamObservationV1(0, 0, False, b"", b"", hashlib.sha256().hexdigest(), None)


def _failure_request_projection(
    request: object,
) -> tuple[tuple[str, ...], str, bytes, str | None]:
    def bounded_utf8(value: str, limit: int) -> bytes | None:
        try:
            encoded = str.encode(value, "utf-8")
        except UnicodeError:
            return None
        return encoded if len(encoded) <= limit else None

    argv: tuple[str, ...] = ()
    executable = ""
    stdin_bytes = b""
    policy_id: str | None = None
    if type(request) is not ProcessRequestV1:
        return argv, executable, stdin_bytes, policy_id

    fields = object.__getattribute__(request, "__dict__")
    raw_argv = fields.get("argv")
    if type(raw_argv) is tuple and len(raw_argv) <= MAX_ARGV_COUNT:
        aggregate = 0
        candidate: list[str] = []
        for item in raw_argv:
            if type(item) is not str or "\0" in item:
                break
            encoded = bounded_utf8(item, MAX_ARG_BYTES)
            if encoded is None:
                break
            aggregate += len(encoded) + 1
            if aggregate > MAX_ARGV_BYTES:
                break
            candidate.append(item)
        else:
            argv = tuple(candidate)

    raw_executable = fields.get("resolved_executable")
    if type(raw_executable) is type(Path()):
        candidate_executable = str(raw_executable)
        if bounded_utf8(candidate_executable, MAX_ARG_BYTES) is not None:
            executable = candidate_executable

    raw_stdin = fields.get("stdin_bytes")
    if type(raw_stdin) is bytes and len(raw_stdin) <= MAX_STDIN_BYTES:
        stdin_bytes = raw_stdin

    raw_policy = fields.get("capture_policy")
    if type(raw_policy) in {CapturePolicyV1, RepositoryTransferCapturePolicyV1}:
        raw_policy_id = object.__getattribute__(raw_policy, "__dict__").get(
            "policy_id"
        )
        if (
            type(raw_policy_id) is str
            and raw_policy_id
            and raw_policy_id.isascii()
            and len(raw_policy_id) <= MAX_REGISTRY_TOKEN_BYTES
        ):
            policy_id = raw_policy_id
    return argv, executable, stdin_bytes, policy_id


def _request_failure(
    request: object,
    error: ProcessSupervisionError,
    started: float,
    *,
    executable_identity_sha256: str | None = None,
) -> ProcessResultV1:
    argv, executable, stdin_bytes, policy_id = _failure_request_projection(request)
    executable_identity = executable_identity_sha256
    if executable_identity is None:
        executable_identity = hashlib.sha256(b"").hexdigest()
    tree = (
        TreeObservationV1("none", False, "AMBIGUOUS", False, True, True, True)
        if error.failure_id == "PSV1-POSIX-ORACLE-UNAVAILABLE"
        else TreeObservationV1("none", False, "EMPTY", True, True, True, True)
    )
    return ProcessResultV1(
        1,
        SETTLED_EVENT_ID,
        "supervisor-failure",
        error.terminal_stage,
        error.failure_id,
        executable,
        executable_identity,
        _json_argv_sha256(argv),
        len(argv),
        None,
        error.failure_id == "PSV1-DEADLINE"
        and error.terminal_stage == "deadline",
        False,
        max(0.0, time.monotonic() - started),
        StdinObservationV1(len(stdin_bytes), 0, not stdin_bytes),
        _empty_stream(),
        _empty_stream(),
        tree,
        True,
        False,
        (),
        policy_id=policy_id,
    )


def _load_windows_job_module() -> Any:
    module_name = "_orchestrarium_windows_job_v1"
    existing = sys.modules.get(module_name)
    if existing is not None:
        return existing
    module_path = Path(__file__).resolve().parent / "windows_job.py"
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Windows Job owner unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    if module.windows_job_module_contract_v1() != (
        module.WINDOWS_JOB_MODULE_CONTRACT_V1,
        module.WindowsJobOwnerV1,
        module.WindowsJobError,
    ):
        sys.modules.pop(module_name, None)
        raise RuntimeError("Windows Job owner contract mismatch")
    return module


_WINDOWS_JOB = _load_windows_job_module()
WindowsInheritanceCoordinatorV1 = _WINDOWS_JOB.WindowsInheritanceCoordinatorV1


if os.name == "nt":
    from ctypes import wintypes
    STARTUPINFOW = _WINDOWS_JOB.STARTUPINFOW
    STARTUPINFOEXW = _WINDOWS_JOB.STARTUPINFOEXW
    PROCESS_INFORMATION = _WINDOWS_JOB.PROCESS_INFORMATION
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION = _WINDOWS_JOB.JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    JOBOBJECT_BASIC_ACCOUNTING_INFORMATION = _WINDOWS_JOB.JOBOBJECT_BASIC_ACCOUNTING_INFORMATION

    class BY_HANDLE_FILE_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("dwFileAttributes", wintypes.DWORD),
            ("ftCreationTime", wintypes.FILETIME),
            ("ftLastAccessTime", wintypes.FILETIME),
            ("ftLastWriteTime", wintypes.FILETIME),
            ("dwVolumeSerialNumber", wintypes.DWORD),
            ("nFileSizeHigh", wintypes.DWORD),
            ("nFileSizeLow", wintypes.DWORD),
            ("nNumberOfLinks", wintypes.DWORD),
            ("nFileIndexHigh", wintypes.DWORD),
            ("nFileIndexLow", wintypes.DWORD),
        ]



def windows_abi_layout() -> dict[str, int]:
    if os.name != "nt":
        raise ProcessSupervisionError("PSV1-ATTRIBUTE-LIST", "handle-preparation")
    return {
        "pointerBits": ctypes.sizeof(ctypes.c_void_p) * 8,
        "startupInfoSize": ctypes.sizeof(STARTUPINFOW),
        "startupInfoExSize": ctypes.sizeof(STARTUPINFOEXW),
        "processInformationSize": ctypes.sizeof(PROCESS_INFORMATION),
        "jobExtendedLimitSize": ctypes.sizeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION),
    }


class _WindowsKernelV1(_WINDOWS_JOB.WindowsKernelV1):
    """Add executable-path identity operations to the shared Job kernel ABI."""

    def _bind(self) -> None:
        super()._bind()
        k = self.k32
        k.GetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.POINTER(BY_HANDLE_FILE_INFORMATION)]
        k.GetFileInformationByHandle.restype = wintypes.BOOL

    def open_guarded_path(self, path: Path, *, directory: bool) -> int:
        desired = self.FILE_READ_ATTRIBUTES if directory else self.GENERIC_READ
        share = self.FILE_SHARE_READ | (self.FILE_SHARE_WRITE if directory else 0)
        flags = self.FILE_FLAG_OPEN_REPARSE_POINT | (
            self.FILE_FLAG_BACKUP_SEMANTICS if directory else self.FILE_ATTRIBUTE_NORMAL
        )
        handle = self.k32.CreateFileW(
            str(path), desired, share, None, self.OPEN_EXISTING, flags, None
        )
        if not handle or handle == self.INVALID_HANDLE_VALUE:
            raise ctypes.WinError(ctypes.get_last_error())
        return int(handle)

    def guarded_path_information(self, handle: int) -> "BY_HANDLE_FILE_INFORMATION":
        info = BY_HANDLE_FILE_INFORMATION()
        if not self.k32.GetFileInformationByHandle(handle, ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        return info


def _stream_open_executable_binding(
    path: Path, descriptor: int
) -> tuple[ExecutableBindingV1, str, str]:
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise OSError("not ordinary executable")
        os.lseek(descriptor, 0, os.SEEK_SET)
        content_digest = hashlib.sha256()
        identity_digest = hashlib.sha256()
        while True:
            chunk = os.read(descriptor, 1024 * 1024)
            if not chunk:
                break
            content_digest.update(chunk)
            identity_digest.update(chunk)
        after = os.fstat(descriptor)
        before_key = (
            before.st_dev,
            before.st_ino,
            before.st_mode,
            before.st_size,
            before.st_mtime_ns,
        )
        after_key = (
            after.st_dev,
            after.st_ino,
            after.st_mode,
            after.st_size,
            after.st_mtime_ns,
        )
        if before_key != after_key:
            raise OSError("executable changed while hashing")
        identity_digest.update(
            struct.pack(
                ">QQ",
                before.st_size & ((1 << 64) - 1),
                before.st_mtime_ns & ((1 << 64) - 1),
            )
        )
        identity = identity_digest.hexdigest()
        absolute = Path(path)
        if _bound_python_image(absolute, before.st_dev, before.st_ino):
            version_source = (
                f"python:{sys.version_info.major}.{sys.version_info.minor}."
                f"{sys.version_info.micro}:{identity}"
            )
        else:
            version_source = f"native:{identity}"
        binding = ExecutableBindingV1(
            str(absolute),
            before.st_size,
            content_digest.hexdigest(),
            before.st_dev,
            before.st_ino,
            before.st_mode,
            before.st_mtime_ns,
        )
        return binding, identity, hashlib.sha256(version_source.encode("ascii")).hexdigest()
    except (OSError, ValueError, OverflowError, UnicodeError) as exc:
        raise ProcessSupervisionError(
            "PSV1-EXECUTABLE-UNRESOLVED", "request-validation"
        ) from exc


class _ExecutableLaunchOwnerV1:
    """Own the admitted executable object and every guard until OS creation."""

    def __init__(
        self,
        *,
        path: Path,
        resource_name: str,
        descriptor: int = -1,
        parent_handles: tuple[int, ...] = (),
        windows_api: _WindowsKernelV1 | None = None,
        binding: ExecutableBindingV1 | None = None,
        identity_sha256: str = "",
        version_sha256: str = "",
    ) -> None:
        self.path = path
        self.descriptor = descriptor
        self.parent_handles = list(parent_handles)
        self.leaf_handle: int | None = None
        self.windows_api = windows_api
        self.binding = binding
        self.identity_sha256 = identity_sha256
        self.version_sha256 = version_sha256
        self.resource_name = resource_name
        self._closed = False
        self._lock = threading.Lock()

    def close(self, _remaining: float = 0.0) -> None:
        with self._lock:
            if self._closed:
                return
            errors: list[BaseException] = []
            if self.descriptor >= 0:
                descriptor = self.descriptor
                self.descriptor = -1
                try:
                    os.close(descriptor)
                except BaseException as exc:
                    errors.append(exc)
            if self.windows_api is not None:
                if self.leaf_handle is not None:
                    if self.windows_api.close(self.leaf_handle):
                        self.leaf_handle = None
                    else:
                        errors.append(OSError("CloseHandle failed"))
                for index in range(len(self.parent_handles) - 1, -1, -1):
                    handle = self.parent_handles[index]
                    if self.windows_api.close(handle):
                        self.parent_handles.pop(index)
                    else:
                        errors.append(OSError("CloseHandle failed"))
            self._closed = (
                self.descriptor < 0
                and self.leaf_handle is None
                and not self.parent_handles
            )
            if errors:
                raise OSError("executable launch owner cleanup failed") from errors[0]


@dataclass(frozen=True)
class PreparedNativeWindowsLaunchV1:
    """One held executable/lifecycle from capability preflight through final creation."""

    runner: "ProcessRunnerV1"
    lifecycle: RunLifecycleV1
    executable_owner: _ExecutableLaunchOwnerV1
    argv: tuple[str, ...]
    deadline_monotonic: float
    parser_contract: WindowsParserContractV1
    expected_executable_binding: ExecutableBindingV1 | None
    _associate_settled_result: bool = field(default=False, repr=False, compare=False)

    def _settled_invocation_cwd(
        self, request: ProcessRequestV1, sink: CaptureSinkBindingV1,
        result: ProcessResultV1 | None,
    ) -> ValidatedCwdV1 | None:
        """Historical same-owner correspondence only; never launch or issuer authority."""
        with self.lifecycle._condition:
            association = self.lifecycle._native_settled_association
            if (
                self.lifecycle._native_preparation is not self
                or not self.lifecycle._settled.is_set()
                or association is None or result is None
                or association.request() is not request or association.sink() is not sink
                or association.result() is not result
                or request.capture_sink_binding is not sink
                or association.memory() is not sink._sink
            ):
                return None
        try:
            if (
                _prepared_invocation_request_sha256(request) != association.request_sha256
                or _prepared_invocation_result_sha256(result) != association.result_sha256
                or not sink._sink._matches_settled_capture(result)
            ):
                return None
        except (ProcessSupervisionError, TypeError, ValueError, OSError):
            return None
        return association.cwd

    @property
    def used(self) -> bool:
        return self.lifecycle.native_preparation_used

    def close(self) -> None:
        observation = self.lifecycle.finalize_idle_preparation(
            time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS
        )
        if observation is None:
            return
        if not observation.resources_closed:
            raise ProcessSupervisionError("PSV1-RESOURCE-CLOSE", "resource-cleanup")
        self.runner._release_lifecycle(self.lifecycle)


def _acquire_executable_launch_owner(
    path: Path,
    lifecycle: RunLifecycleV1,
    *,
    windows_api: _WindowsKernelV1 | None = None,
    resource_name: str = "executable-launch:task",
) -> _ExecutableLaunchOwnerV1:
    absolute = Path(os.path.abspath(path))
    if not Path(path).is_absolute() or os.path.normcase(str(absolute)) != os.path.normcase(
        str(path)
    ):
        raise ProcessSupervisionError(
            "PSV1-EXECUTABLE-UNRESOLVED", "request-validation"
        )
    owner = _ExecutableLaunchOwnerV1(
        path=absolute,
        resource_name=resource_name,
        windows_api=windows_api,
    )
    lifecycle.register_resource(resource_name, owner.close)
    try:
        if os.name == "nt":
            import msvcrt

            api = windows_api if windows_api is not None else _WindowsKernelV1()
            owner.windows_api = api
            for component in reversed((absolute.parent, *absolute.parent.parents)):
                metadata = component.lstat()
                if stat.S_ISLNK(metadata.st_mode) or _is_reparse(metadata):
                    raise OSError("executable parent reparse")
                handle = api.open_guarded_path(component, directory=True)
                owner.parent_handles.append(handle)
                info = api.guarded_path_information(handle)
                if (
                    not info.dwFileAttributes & api.FILE_ATTRIBUTE_DIRECTORY
                    or info.dwFileAttributes & api.FILE_ATTRIBUTE_REPARSE_POINT
                ):
                    raise OSError("executable parent identity")
            leaf = absolute.lstat()
            if stat.S_ISLNK(leaf.st_mode) or _is_reparse(leaf):
                raise OSError("executable reparse")
            owner.leaf_handle = api.open_guarded_path(absolute, directory=False)
            info = api.guarded_path_information(owner.leaf_handle)
            if (
                info.dwFileAttributes & api.FILE_ATTRIBUTE_DIRECTORY
                or info.dwFileAttributes & api.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                raise OSError("executable identity")
            descriptor = msvcrt.open_osfhandle(
                owner.leaf_handle, os.O_RDONLY | getattr(os, "O_BINARY", 0)
            )
            owner.descriptor = descriptor
            owner.leaf_handle = None
        else:
            raise ProcessSupervisionError(
                "PSV1-POSIX-ORACLE-UNAVAILABLE", "request-validation"
            )
        binding, identity, version = _stream_open_executable_binding(
            absolute, owner.descriptor
        )
        owner.binding = binding
        owner.identity_sha256 = identity
        owner.version_sha256 = version
        return owner
    except BaseException as exc:
        if isinstance(exc, ProcessSupervisionError):
            raise
        if isinstance(exc, (OSError, ValueError, OverflowError, UnicodeError)):
            raise ProcessSupervisionError(
                "PSV1-EXECUTABLE-UNRESOLVED", "request-validation"
            ) from exc
        raise


def _environment_mapping(request: ProcessRequestV1) -> dict[str, str]:
    return {row.name: row.value for row in request.environment}


def _dialogue_failure_id(protocol_id: str) -> str:
    if protocol_id == CodexStageProfileV1.protocol_id:
        return "PSV1-CODEX-STAGE-PROTOCOL"
    if protocol_id == GrokAcpProfileV1.protocol_id:
        return "PSV1-GROK-ACP-PROTOCOL"
    return (
        "PSV1-SDK-WORKER-PROTOCOL"
        if protocol_id == SdkWorkerWindowsProfileV1.profile_id
        else "PSV1-KIMI-ACP-PROTOCOL"
    )


class DialogueReadStoppedV1(Exception):
    """Local consumer shutdown, not provider EOF or process settlement."""


def _convert_windows_handle_to_fd(
    handle: int,
    flags: int,
    lifecycle: RunLifecycleV1,
    resource_name: str,
    *,
    converter: Callable[[int, int], int] | None = None,
    handle_closer: Callable[[int], bool] | None = None,
) -> int:
    if converter is None:
        import msvcrt

        converter = msvcrt.open_osfhandle
    if handle_closer is None:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle_closer = lambda value: bool(kernel32.CloseHandle(value))

    def close_handle(_remaining: float) -> None:
        if not handle_closer(handle):
            raise OSError("CloseHandle failed")

    if not lifecycle.has_resource(resource_name):
        lifecycle.register_resource(resource_name, close_handle)
    try:
        descriptor = converter(handle, flags)
    except OSError as exc:
        try:
            handle_closer(handle)
        finally:
            lifecycle.mark_resource_uncertain(resource_name)
        raise ProcessSupervisionError(
            "PSV1-DESCRIPTOR-OWNERSHIP", "handle-preparation"
        ) from exc
    try:
        lifecycle.transfer_resource(
            resource_name,
            lambda _remaining: os.close(descriptor),
            state="FD_OWNED",
        )
    except BaseException:
        lifecycle.mark_resource_uncertain(resource_name)
        raise
    return descriptor


class _DialogueLineRouterV1:
    def __init__(self, failure_id: str = "PSV1-KIMI-ACP-PROTOCOL") -> None:
        self.failure_id = failure_id
        self._condition = threading.Condition()
        self._buffer = bytearray()
        self._lines: deque[bytes] = deque()
        self._queued_bytes = 0
        self._eof = False
        self._failed = False
        self._reads_stopped = False

    def check_peer(self) -> None:
        with self._condition:
            if self._eof or self._failed or self._reads_stopped:
                raise ProcessSupervisionError(self.failure_id, "stdin-delivery")

    def stop_reads(self) -> None:
        with self._condition:
            self._reads_stopped = True
            self._condition.notify_all()
            if self._failed:
                raise ProcessSupervisionError(self.failure_id, "stdin-delivery")

    def feed(self, data: bytes) -> None:
        with self._condition:
            if self._failed or self._reads_stopped:
                return
            retained_bytes = self._queued_bytes + len(self._buffer)
            if len(data) > MAX_STDIN_BYTES - retained_bytes:
                self._failed = True
                self._condition.notify_all()
                return
            if data.count(b"\n") > MAX_DIALOGUE_PENDING_LINES - len(self._lines):
                self._buffer.clear()
                self._failed = True
                self._condition.notify_all()
                return
            search_from = len(self._buffer)
            self._buffer.extend(data)
            while not self._failed:
                newline = self._buffer.find(b"\n", search_from)
                if newline < 0:
                    break
                line = bytes(self._buffer[: newline + 1])
                self._lines.append(line)
                self._queued_bytes += len(line)
                del self._buffer[: newline + 1]
                search_from = 0
            self._condition.notify_all()

    def finish(self, *, failed: bool = False) -> None:
        with self._condition:
            self._failed = self._failed or failed or bool(self._buffer)
            self._eof = True
            self._condition.notify_all()

    def read_line(
        self,
        deadline: float,
        cancellation_requested: Callable[[], bool],
    ) -> bytes:
        with self._condition:
            while True:
                if self._failed:
                    raise ProcessSupervisionError(
                        self.failure_id, "stdin-delivery"
                    )
                if self._reads_stopped:
                    raise DialogueReadStoppedV1("dialogue reader stopped locally")
                if self._lines:
                    line = self._lines.popleft()
                    self._queued_bytes -= len(line)
                    return line
                if self._eof:
                    raise EOFError("ACP stdout closed")
                if cancellation_requested():
                    raise ProcessSupervisionError("PSV1-CANCELLED", "cancellation")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ProcessSupervisionError("PSV1-DEADLINE", "deadline")
                self._condition.wait(min(ENGINE_POLL_INTERVAL_SECONDS, remaining))


class ProcessDialogueChannelV1:
    def __init__(
        self,
        stdin_fd: int,
        lines: _DialogueLineRouterV1,
        lifecycle: RunLifecycleV1,
        deadline: float,
        cancellation_probe: CancellationProbeV1 | None,
    ) -> None:
        self._stdin_fd = stdin_fd
        self._lines = lines
        self._lifecycle = lifecycle
        self._deadline = deadline
        self._cancellation_probe = cancellation_probe
        self._cleanup_mode = False
        self._cleanup_end: float | None = None
        self._cleanup_span: float | None = None
        self.written_bytes = 0

    def cancellation_requested(self) -> bool:
        if self._cleanup_mode:
            return False
        return self._lifecycle.cancelled or bool(
            self._cancellation_probe is not None and self._cancellation_probe()
        )

    def check_active(self) -> None:
        """Apply the dialogue stop conditions to work between pipe operations."""
        if self.cancellation_requested():
            raise ProcessSupervisionError("PSV1-CANCELLED", "cancellation")
        if time.monotonic() >= self._deadline:
            raise ProcessSupervisionError("PSV1-DEADLINE", "deadline")
        self._lines.check_peer()

    def stop_reads(self) -> None:
        """Wake this dialogue consumer only; capture and descriptor owners continue."""
        self._lines.stop_reads()

    def begin_cleanup(self) -> None:
        if self._cleanup_mode:
            return
        self._cleanup_span = RUNNER_CLOSE_TIMEOUT_SECONDS
        self._cleanup_end = time.monotonic() + self._cleanup_span
        self._deadline = self._cleanup_end
        self._cleanup_mode = True

    def write_line(
        self, payload: bytes, *, reserve_cleanup_fraction: float = 0.0
    ) -> int:
        if self.cancellation_requested():
            raise ProcessSupervisionError("PSV1-CANCELLED", "cancellation")
        if (
            isinstance(reserve_cleanup_fraction, bool)
            or not isinstance(reserve_cleanup_fraction, (int, float))
            or not 0.0 <= reserve_cleanup_fraction <= 1.0
            or reserve_cleanup_fraction
            and (self._cleanup_end is None or self._cleanup_span is None)
        ):
            raise ProcessSupervisionError(self._lines.failure_id, "stdin-delivery")
        deadline = (
            self._cleanup_end - self._cleanup_span * reserve_cleanup_fraction
            if reserve_cleanup_fraction
            else self._deadline
        )
        if (
            not isinstance(payload, bytes)
            or not payload
            or len(payload) > MAX_STDIN_BYTES
            or len(payload) > MAX_STDIN_BYTES - self.written_bytes
            or not payload.endswith(b"\n")
            or b"\n" in payload[:-1]
            or time.monotonic() >= deadline
        ):
            raise ProcessSupervisionError(
                self._lines.failure_id, "stdin-delivery"
        )
        written = write_all_bytes(payload, lambda view: os.write(self._stdin_fd, view))
        self.written_bytes += written
        return written

    def read_line(self, *, reserve_cleanup_fraction: float = 0.0) -> bytes:
        if (
            isinstance(reserve_cleanup_fraction, bool)
            or not isinstance(reserve_cleanup_fraction, (int, float))
            or not 0.0 <= reserve_cleanup_fraction <= 1.0
            or reserve_cleanup_fraction
            and (self._cleanup_end is None or self._cleanup_span is None)
        ):
            raise ProcessSupervisionError(self._lines.failure_id, "stdin-delivery")
        deadline = (
            self._cleanup_end - self._cleanup_span * reserve_cleanup_fraction
            if reserve_cleanup_fraction
            else self._deadline
        )
        return self._lines.read_line(
            deadline,
            self.cancellation_requested,
        )


def _dialogue_fd(
    fd: int,
    dialogue: ProcessDialogueV1,
    lines: _DialogueLineRouterV1,
    observation: dict[str, object],
    issues: list[str],
    lifecycle: RunLifecycleV1,
    resource_name: str,
    deadline: float,
    cancellation_probe: CancellationProbeV1 | None,
) -> None:
    channel: ProcessDialogueChannelV1 | None = None
    try:
        channel = ProcessDialogueChannelV1(
            fd, lines, lifecycle, deadline, cancellation_probe
        )
        dialogue.handler(channel)
        observation.update(
            expected=channel.written_bytes,
            written=channel.written_bytes,
            complete=True,
        )
    except ProcessSupervisionError as exc:
        observation.update(
            failure=exc.failure_id,
            written=channel.written_bytes if channel is not None else 0,
            complete=False,
        )
    except BaseException:
        observation.update(
            failure=_dialogue_failure_id(dialogue.protocol_id),
            written=channel.written_bytes if channel is not None else 0,
            complete=False,
        )
    finally:
        if not lifecycle.close_resource(
            resource_name, time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS,
            worker_finally=True,
        ):
            issues.append("PSV1-DESCRIPTOR-OWNERSHIP")


def _reader_fd(
    fd: int,
    stream: str,
    capture: BoundedCaptureV1,
    chunk_size: int,
    issues: list[str],
    lifecycle: RunLifecycleV1 | None = None,
    resource_name: str | None = None,
    dialogue_lines: _DialogueLineRouterV1 | None = None,
) -> None:
    try:
        while True:
            data = os.read(fd, chunk_size)
            if not data:
                return
            capture.feed(stream, data)
            if dialogue_lines is not None:
                dialogue_lines.feed(data)
    except BaseException:
        issues.append("PSV1-CAPTURE-IO")
        if dialogue_lines is not None:
            dialogue_lines.finish(failed=True)
    finally:
        if dialogue_lines is not None:
            dialogue_lines.finish()
        if lifecycle is not None and resource_name is not None:
            if not lifecycle.close_resource(
                resource_name, time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS,
                worker_finally=True,
            ):
                issues.append("PSV1-DESCRIPTOR-OWNERSHIP")
        else:
            try:
                os.close(fd)
            except OSError:
                issues.append("PSV1-RESOURCE-CLOSE")


def _writer_fd(
    fd: int,
    payload: bytes,
    observation: dict[str, object],
    issues: list[str],
    lifecycle: RunLifecycleV1 | None = None,
    resource_name: str | None = None,
) -> None:
    accepted = 0

    def counted_write(view: memoryview) -> int:
        nonlocal accepted
        count = os.write(fd, view)
        if isinstance(count, int) and 0 < count <= len(view):
            accepted += count
        return count

    try:
        written = write_all_bytes(payload, counted_write)
        observation.update(written=written, complete=True)
    except ProcessSupervisionError as exc:
        observation.update(failure=exc.failure_id, written=accepted, complete=False)
    except BaseException:
        observation.update(failure="PSV1-STDIN-BROKEN-PIPE", written=accepted, complete=False)
    finally:
        if lifecycle is not None and resource_name is not None:
            if not lifecycle.close_resource(
                resource_name, time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS,
                worker_finally=True,
            ):
                issues.append("PSV1-DESCRIPTOR-OWNERSHIP")
        else:
            try:
                os.close(fd)
            except OSError:
                issues.append("PSV1-RESOURCE-CLOSE")


def _result_from_parts(
    request: ProcessRequestV1,
    started: float,
    *,
    executable_identity_sha256: str,
    backend: str,
    capture: BoundedCaptureV1,
    stdin_state: Mapping[str, object],
    exit_code: int | None,
    failure_id: str | None,
    stage: str,
    timed_out: bool,
    cancelled: bool,
    ownership_confirmed: bool,
    settlement_state: str,
    direct_reaped: bool,
    primary_thread_closed: bool,
    job_handle_closed: bool,
    resources_closed: bool,
    poisoned: bool,
    cleanup_issues: Sequence[str],
    capture_limit_is_failure: bool = True,
    tree_settlement_first_cause: TreeSettlementCauseV1 | None = None,
    windows_job_measurement: WindowsJobMeasurementV1 | None = None,
) -> ProcessResultV1:
    streams = capture.snapshot()
    if failure_id is None and capture_limit_is_failure and (
        capture.limit_crossed or any(stream.truncated for stream in streams.values())
    ):
        failure_id = "PSV1-CAPTURE-LIMIT"
        stage = "capture-limit"
    if failure_id:
        outcome = "supervisor-failure"
    elif exit_code == 0:
        outcome = "success"
    else:
        outcome = "child-failure"
    if cleanup_issues and outcome == "success":
        outcome = "supervisor-failure"
        failure_id = "PSV1-RESOURCE-CLOSE"
        stage = "resource-cleanup"
    # Capture is part of hook-health success. The execution deadline leaves
    # a distinct settlement reserve; neither can be renewed by a late sink.
    finished = time.monotonic()
    if (
        outcome == "success"
        and backend == "windows-job-v1"
        and capture.is_hook_health_spool
        and finished >= request.deadline_monotonic + request.settle_policy.timeout_seconds
    ):
        outcome, failure_id, stage = "supervisor-failure", "PSV1-DEADLINE", "deadline"
        timed_out = True
    return ProcessResultV1(
        1,
        SETTLED_EVENT_ID,
        outcome,
        stage,
        failure_id,
        os.fspath(request.resolved_executable),
        executable_identity_sha256,
        _json_argv_sha256(request.argv),
        len(request.argv),
        exit_code,
        timed_out,
        cancelled,
        max(0.0, finished - started),
        StdinObservationV1(
            int(stdin_state.get("expected", len(request.stdin_bytes or b""))),
            int(stdin_state.get("written", 0)),
            bool(stdin_state.get("complete", not request.stdin_bytes)),
        ),
        streams["stdout"],
        streams["stderr"],
        TreeObservationV1(
            backend,
            ownership_confirmed,
            settlement_state,
            settlement_state == "EMPTY",
            direct_reaped,
            primary_thread_closed,
            job_handle_closed,
        ),
        resources_closed,
        poisoned,
        tuple(cleanup_issues),
        policy_id=request.capture_policy.policy_id,
        tree_settlement_first_cause=tree_settlement_first_cause,
        windows_job_measurement=windows_job_measurement,
    )


class _WindowsBackendV1:
    def __init__(
        self,
        coordinator: WindowsInheritanceCoordinatorV1,
        admission_owner: WindowsArgvAdmissionOwnerV1,
        api: _WindowsKernelV1 | None = None,
    ) -> None:
        self.coordinator = coordinator
        self.admission_owner = admission_owner
        self.api = api if api is not None else _WindowsKernelV1()
        self.grace_diagnostic: dict[str, object] | None = None

    def run(
        self,
        request: ProcessRequestV1,
        lifecycle: RunLifecycleV1,
        validated_cwd: ValidatedCwdV1,
        executable_launch_owner: "_ExecutableLaunchOwnerV1",
        admission: WindowsArgvAdmissionV1 | None = None,
        internal_probe_admission: WindowsInternalProbeAdmissionV1 | None = None,
        dialogue: ProcessDialogueV1 | None = None,
    ) -> ProcessResultV1:
        import msvcrt

        if (admission is None) == (internal_probe_admission is None):
            raise ProcessSupervisionError(
                "PSV1-ARGV-CODEC-UNSUPPORTED", "request-validation"
            )
        internal_probe = internal_probe_admission is not None
        job_helper = _WINDOWS_JOB
        quiet_probe = (
            internal_probe_admission is not None
            and internal_probe_admission.profile_id == SdkWorkerWindowsProfileV1.metadata_probe_id
        )
        if quiet_probe and getattr(job_helper.WindowsJobOwnerV1, "supports_no_console_v1", None) is not True:
            raise ProcessSupervisionError(
                "PSV1-SDK-WORKER-QUIET-PROBE-UNAVAILABLE", "request-validation"
            )
        handle_prefix = "windows-probe-handle:" if internal_probe else "windows-handle:"
        backend_resource_name = (
            "windows-probe-backend" if internal_probe else "windows-backend"
        )
        worker_prefix = "windows-probe-worker:" if internal_probe else ""

        def phase_deadline(now: float | None = None) -> float:
            current = time.monotonic() if now is None else now
            deadline = current + request.settle_policy.timeout_seconds
            return min(deadline, request.deadline_monotonic) if internal_probe else deadline

        cleanup_cutoff: float | None = None

        def final_cleanup_deadline() -> float:
            nonlocal cleanup_cutoff
            if cleanup_cutoff is None:
                cleanup_cutoff = phase_deadline()
            return cleanup_cutoff

        started = time.monotonic()
        k = self.api.k32
        handles: dict[str, int | None] = {name: None for name in (
            "stdin_child", "stdin_parent", "stdout_child", "stdout_parent",
            "stderr_child", "stderr_parent", "job", "process", "thread",
        )}
        capture = BoundedCaptureV1(
            request.capture_policy, request.capture_sink_binding
        )
        issues: list[str] = []
        stdin_state: dict[str, object] = {
            "written": 0,
            "complete": not request.stdin_bytes and dialogue is None,
        }
        failure_id: str | None = None
        stage = "completed"
        timed_out = False
        cancelled = False
        ownership_confirmed = False
        direct_reaped = False
        primary_thread_closed = False
        job_handle_closed = False
        job_closure_recorded = False
        settlement = "AMBIGUOUS"
        exit_code: int | None = None
        reader_threads: list[threading.Thread] = []
        writer_thread: threading.Thread | None = None
        launch_custody = job_helper.WindowsJobLaunchCustodyV1()
        launch_handoff_complete = False
        job_process: Any | None = None
        helper: Any | None = None

        tree_settlement_first_cause: TreeSettlementCauseV1 | None = None
        windows_job_measurement: WindowsJobMeasurementV1 | None = None
        measure_job = request.collect_windows_job_measurement is True and not internal_probe

        def record_tree_failure(cause: TreeSettlementCauseV1) -> None:
            nonlocal failure_id, stage, tree_settlement_first_cause
            if failure_id is None:
                failure_id, stage = "PSV1-TREE-SETTLEMENT", "tree-settlement"
                if tree_settlement_first_cause is None:
                    tree_settlement_first_cause = cause

        def record_cancellation() -> None:
            nonlocal failure_id, stage, cancelled
            failure_id, stage, cancelled = "PSV1-CANCELLED", "cancellation", True

        def observe_execution_stop(now: float) -> bool:
            nonlocal failure_id, stage, timed_out
            if failure_id is not None:
                return False
            deadline = request.deadline_monotonic
            owner_cancelled = dialogue is None and lifecycle.cancelled
            if dialogue is None and (
                (owner_cancelled and lifecycle.cancelled_before(deadline))
                # The independent external probe has no timestamp.
                or (request.cancellation_probe is not None and request.cancellation_probe())
            ):
                record_cancellation()
            elif owner_cancelled or now >= deadline:
                # A late owner timestamp proves expiry even if now was sampled earlier.
                failure_id, stage, timed_out = "PSV1-DEADLINE", "deadline", True
            return failure_id is not None

        def record_job_closure(closure: Any) -> None:
            nonlocal direct_reaped, exit_code, settlement, job_handle_closed
            nonlocal primary_thread_closed, job_closure_recorded, windows_job_measurement
            job_closure_recorded = True
            direct_reaped = closure.direct_reaped
            if exit_code is None:
                exit_code = closure.direct_exit_code
            settlement = "EMPTY" if closure.active_zero else "AMBIGUOUS"
            job_handle_closed = closure.job_handle_closed
            primary_thread_closed = closure.primary_thread_closed
            if measure_job and closure.active_zero and closure.direct_reaped:
                observed = getattr(closure, "final_measurement", None)
                if (
                    type(observed) is tuple and len(observed) == 3
                    and all(type(value) is int and value >= 0 for value in observed)
                ):
                    windows_job_measurement = WindowsJobMeasurementV1(*observed)
            if closure.issues:
                issues.extend(closure.issues)
            if closure.stop_termination_failed:
                record_job_termination_failure()
            elif not closure.complete:
                record_tree_failure(TreeSettlementCauseV1.JOB_CLOSURE_INCOMPLETE)
            elif closure.job_terminated:
                record_tree_failure(TreeSettlementCauseV1.JOB_REQUIRED_TERMINATION)

        def receive_failed_job_owner(exc: BaseException) -> bool:
            nonlocal job_process
            pending = getattr(exc, "windows_job_pending_owner", None)
            if pending is None:
                return False
            # Keep the creator in this lifecycle, but do not retry an uncertain close.
            job_process = pending
            lifecycle.mark_resource_uncertain(backend_resource_name)
            issues.append("PSV1-RESOURCE-CLOSE")
            return True

        def register_handle(name: str, handle: int) -> None:
            handles[name] = handle
            resource_name = f"{handle_prefix}{name}"

            def close_owned_handle(_remaining: float) -> None:
                current = handles.get(name)
                if current is None:
                    return
                if job_process is not None:
                    closed = job_process._close_handle(name)
                else:
                    closed = self.api.close(current)
                handles[name] = None
                if not closed:
                    raise OSError("CloseHandle failed")

            lifecycle.register_resource(resource_name, close_owned_handle)

        def close_handle(name: str, deadline: float | None = None) -> None:
            nonlocal primary_thread_closed, job_handle_closed
            resource_name = f"{handle_prefix}{name}"
            if lifecycle.has_resource(resource_name):
                if not lifecycle.close_resource(
                    resource_name,
                    time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS
                    if deadline is None else deadline,
                ):
                    issues.append("PSV1-DESCRIPTOR-OWNERSHIP")
            if job_closure_recorded or name not in ("thread", "job"):
                return
            closed = (
                job_process.handle_closed(name) if job_process is not None else (
                    not lifecycle.has_resource(resource_name)
                    or lifecycle.resource_state(resource_name) == "CLOSED"
                )
            )
            if name == "thread":
                primary_thread_closed = closed
            else:
                job_handle_closed = closed

        def terminate_job() -> bool:
            if job_process is not None:
                return job_process.terminate_job()
            return True

        def record_job_termination_failure() -> None:
            nonlocal failure_id, stage, settlement
            failure_id = "PSV1-JOB-TERMINATE"
            stage = "tree-settlement"
            settlement = "AMBIGUOUS"

        def last_close_after_terminate_failure() -> None:
            record_job_termination_failure()
            if job_process is not None:
                job_process._close_handle("job")

        def start_worker(
            name: str, resource_name: str, target: Callable[..., None], args: tuple[Any, ...],
        ) -> threading.Thread:
            worker_name = f"{worker_prefix}{name}"

            def run_worker() -> None:
                try:
                    target(*args)
                finally:
                    lifecycle.release_worker(worker_name)

            thread = threading.Thread(target=run_worker, daemon=True)
            lifecycle.register_worker(worker_name, resource_name=resource_name, thread=thread)
            try:
                thread.start()
            except RuntimeError:
                lifecycle.release_worker(worker_name)
                raise
            return thread

        def cleanup_windows_backend(remaining: float) -> None:
            nonlocal job_process
            # The caller-owned slot survives interruption before launch returns.
            if job_process is None:
                job_process = launch_custody.owner
            before = len(issues)
            deadline = min(final_cleanup_deadline(), time.monotonic() + remaining)
            threads = (*reader_threads, *((writer_thread,) if writer_thread else ()))
            for thread in threads:
                thread.join(max(0.0, deadline - time.monotonic()))
                if thread.is_alive():
                    issues.append("PSV1-RESOURCE-CLOSE")
            if job_process is not None:
                closure = job_process.settle(deadline, terminate=True)
                if not launch_handoff_complete and launch_custody.owner is job_process:
                    record_job_closure(closure)
                    if not closure.complete and not closure.issues:
                        issues.append("PSV1-TREE-SETTLEMENT")
                elif not closure.complete:
                    issues.extend(closure.issues or ("PSV1-TREE-SETTLEMENT",))
            for name in (
                "thread",
                "process",
                "stdin_child",
                "stdin_parent",
                "stdout_child",
                "stdout_parent",
                "stderr_child",
                "stderr_parent",
            ):
                close_handle(name, deadline)
            close_handle("job", deadline)
            if len(issues) != before:
                raise OSError("windows backend cleanup incomplete")

        lifecycle.register_resource(backend_resource_name, cleanup_windows_backend)

        try:
            if self.coordinator.poisoned:
                raise ProcessSupervisionError("PSV1-INHERITANCE-POISONED", "handle-preparation")
            helper = job_helper

            def admitted_create(create_once: Callable[[], bool]) -> bool:
                create_owner = WindowsCreateOwnerV1(
                    self.admission_owner, request, create_once, executable_launch_owner
                )
                created = (
                    create_owner.create_internal_probe(
                        lifecycle, internal_probe_admission, executable_launch_owner
                    )
                    if internal_probe_admission is not None
                    else create_owner.create_task(lifecycle, request, admission)
                )
                if created and not lifecycle.close_resource(
                    executable_launch_owner.resource_name,
                    time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS,
                ):
                    raise ProcessSupervisionError("PSV1-RESOURCE-CLOSE", "resource-cleanup")
                return bool(created)

            def before_resume() -> None:
                # Fail early before custody transfer; the separate scope at
                # ResumeThread still closes the callback-to-native-effect gap.
                if type(request) is _ManagedReviewAssemblyRequestV1:
                    with lifecycle._managed_review_effect_scope(request.launch_deadline_monotonic):
                        pass
                if request.diagnostic_port is not None:
                    _emit_optional_diagnostic(
                        request.diagnostic_port,
                        "process.supervision.windows.job-verified.v1",
                        {"ownershipConfirmed": True},
                    )

            # The managed owner holds its actual durable claim through native create,
            # job assignment and resume. Existing launch custody handles interruption.
            with _managed_review_launch_scope(request):
                job_process = helper.WindowsJobOwnerV1.launch(
                    custody=launch_custody,
                    executable=str(request.resolved_executable),
                    argv=request.argv,
                    cwd=validated_cwd.canonical_absolute,
                    environment=_environment_mapping(request),
                    create_gate=admitted_create,
                    before_resume=before_resume,
                    coordinator=self.coordinator,
                    api=self.api,
                    job_memory_limit_bytes=(
                        request.job_memory_limit_bytes
                        if type(request) is SdkWorkerProcessRequestV1 else None
                    ),
                    **({"no_console": True} if quiet_probe else {}),
                    **({"_resume_scope": lambda: lifecycle._managed_review_effect_scope(
                        request.launch_deadline_monotonic)}
                       if type(request) is _ManagedReviewAssemblyRequestV1 else {}),
                )
            handles = job_process._handles
            ownership_confirmed = True
            for name in handles:
                register_handle(name, handles[name])
            launch_handoff_complete = True
            primary_thread_closed = handles["thread"] is None
            def take_parent(name: str) -> tuple[int, str]:
                resource_name = f"{handle_prefix}{name}_parent"
                descriptor = getattr(job_process, f"take_{name}_fd")()
                if descriptor is None:
                    raise ProcessSupervisionError("PSV1-DESCRIPTOR-OWNERSHIP", "handle-preparation")
                try:
                    lifecycle.transfer_resource(
                        resource_name,
                        lambda _remaining, fd=descriptor: os.close(fd),
                        state="FD_OWNED",
                    )
                except BaseException:
                    try:
                        os.close(descriptor)
                    except OSError as close_error:
                        lifecycle.mark_resource_uncertain(resource_name)
                        raise ProcessSupervisionError(
                            "PSV1-DESCRIPTOR-OWNERSHIP", "resource-cleanup"
                        ) from close_error
                    raise
                return descriptor, resource_name

            stdin_fd, stdin_resource = take_parent("stdin")
            stdout_fd, stdout_resource = take_parent("stdout")
            stderr_fd, stderr_resource = take_parent("stderr")
            dialogue_lines = (
                _DialogueLineRouterV1(_dialogue_failure_id(dialogue.protocol_id))
                if dialogue is not None else None
            )
            for fd, name, resource_name in (
                (stdout_fd, "stdout", stdout_resource),
                (stderr_fd, "stderr", stderr_resource),
            ):
                thread = start_worker(
                    name, resource_name, _reader_fd,
                    (
                        fd,
                        name,
                        capture,
                        request.capture_policy.chunk_size,
                        issues,
                        lifecycle,
                        resource_name,
                        dialogue_lines if name == "stdout" else None,
                    ),
                )
                reader_threads.append(thread)
            writer_thread = start_worker(
                "stdin", stdin_resource, _dialogue_fd if dialogue is not None else _writer_fd,
                (
                    (
                        stdin_fd,
                        dialogue,
                        dialogue_lines,
                        stdin_state,
                        issues,
                        lifecycle,
                        stdin_resource,
                        request.deadline_monotonic,
                        request.cancellation_probe,
                    )
                    if dialogue is not None
                    else (
                        stdin_fd,
                        request.stdin_bytes or b"",
                        stdin_state,
                        issues,
                        lifecycle,
                        stdin_resource,
                    )
                ),
            )
            settle_deadline: float | None = None
            while True:
                wait = k.WaitForSingleObject(
                    handles["process"],
                    max(1, int(ENGINE_POLL_INTERVAL_SECONDS * 1000)),
                )
                now = time.monotonic()
                wait_failed = wait == self.api.INFINITE
                if wait_failed:
                    failure_id, stage = "PSV1-INTERNAL", "execution"
                elif capture.limit_crossed and not (
                    dialogue is not None
                    and dialogue.continue_after_stdout_capture_limit
                    and capture.snapshot()["stdout"].truncated
                    and not capture.snapshot()["stderr"].truncated
                ):
                    failure_id, stage = "PSV1-CAPTURE-LIMIT", "capture-limit"
                elif capture.io_failed or "PSV1-CAPTURE-IO" in issues:
                    failure_id, stage = "PSV1-CAPTURE-IO", "execution"
                elif stdin_state.get("failure"):
                    failure_id = str(stdin_state["failure"])
                    if failure_id == "PSV1-CANCELLED":
                        stage, cancelled = "cancellation", True
                    elif failure_id == "PSV1-DEADLINE":
                        stage, timed_out = "deadline", True
                    else:
                        stage = "stdin-delivery"
                else:
                    observe_execution_stop(now)
                if failure_id:
                    if not terminate_job():
                        last_close_after_terminate_failure()
                        break
                if wait_failed:
                    break
                if wait == self.api.WAIT_OBJECT_0:
                    direct_reaped = True
                    pending_reader = next(
                        (thread for thread in reader_threads if thread.is_alive()), None
                    )
                    if pending_reader is None:
                        break
                    if settle_deadline is None:
                        settle_deadline = phase_deadline(now)
                    elif now >= settle_deadline:
                        record_tree_failure(TreeSettlementCauseV1.READER_DRAIN_DEADLINE)
                        if not terminate_job():
                            last_close_after_terminate_failure()
                            break
                    if not failure_id:
                        # A signaled process handle returns immediately; wait on
                        # the pending reader instead, without delaying cancellation.
                        pending_reader.join(max(0.0, min(
                            ENGINE_POLL_INTERVAL_SECONDS,
                            min(settle_deadline, request.deadline_monotonic) - time.monotonic(),
                        )))
                if failure_id and k.WaitForSingleObject(handles["process"], 0) == self.api.WAIT_OBJECT_0:
                    direct_reaped = True
                    break
            deadline = final_cleanup_deadline()
            if job_process is not None:
                try:
                    exit_code = job_process.wait(deadline)
                except helper.WindowsJobError:
                    # The authoritative settlement retries and records this failure.
                    pass
                if exit_code is not None:
                    direct_reaped = True
            for thread in reader_threads:
                thread.join(max(0.0, deadline - time.monotonic()))
            if writer_thread is not None:
                writer_thread.join(max(0.0, deadline - time.monotonic()))
            readers_finished = not any(thread.is_alive() for thread in reader_threads)
            if not readers_finished or (writer_thread and writer_thread.is_alive()):
                issues.append("PSV1-RESOURCE-CLOSE")
            if job_process is not None:
                entered = None
                if request.diagnostic_port is not None and not internal_probe:
                    # The loaded helper may predate this optional diagnostic.
                    enable_grace = getattr(job_process, "enable_grace_observation", None)
                    if callable(enable_grace):
                        enable_grace()
                        entered = time.monotonic()
                if measure_job:
                    # Old cached helpers still settle normally without this receipt.
                    enable_measurement = getattr(job_process, "enable_final_measurement", None)
                    if callable(enable_measurement):
                        enable_measurement()
                exit_observed = direct_reaped
                record_job_closure(job_process.settle(
                    deadline,
                    stop_requested=lambda: observe_execution_stop(time.monotonic()),
                ))
                if entered is not None and job_process.grace_observation is not None:
                    observed, active = job_process.grace_observation
                    self.grace_diagnostic = {
                        "runTokenSha256": lifecycle.token.sha256,
                        "activeProcesses": active,
                        "directExitObservedAtEntry": exit_observed,
                        "readersFinishedAtEntry": readers_finished,
                        "cleanupAtEntryMs": max(0.0, deadline - entered) * 1000,
                        "cleanupRemainingMs": max(0.0, deadline - observed) * 1000,
                        "executionRemainingMs": max(0.0, request.deadline_monotonic - observed) * 1000,
                    }
        except ProcessSupervisionError as exc:
            if failure_id is None:
                failure_id, stage = exc.failure_id, exc.terminal_stage
            if (
                exc.failure_id == "PSV1-DEADLINE"
                and exc.terminal_stage == "deadline"
            ):
                timed_out = True
            pending = receive_failed_job_owner(exc)
            closure = getattr(exc, "windows_job_closure", None)
            if closure is not None:
                record_job_closure(closure)
            elif not pending and not launch_handoff_complete and launch_custody.owner is not None:
                lifecycle.close_resource(backend_resource_name, final_cleanup_deadline())
            elif job_process is not None and not pending:
                record_job_closure(job_process.settle(final_cleanup_deadline(), terminate=True))
        except BaseException as exc:
            pending = receive_failed_job_owner(exc)
            if helper is not None and isinstance(exc, helper.WindowsJobError):
                mapping = {
                    "WJOB-STDIO": "PSV1-HANDLE-INHERITANCE",
                    "WJOB-INHERITANCE": "PSV1-HANDLE-INHERITANCE",
                    "WJOB-INHERITANCE-POISONED": "PSV1-INHERITANCE-POISONED",
                    "WJOB-PROCESS-CREATE": "PSV1-PROCESS-CREATE",
                    "WJOB-MEMBERSHIP": "PSV1-TREE-VERIFICATION",
                    "WJOB-JOB-BOUNDARY": "PSV1-TREE-VERIFICATION",
                    "WJOB-RESUME": "PSV1-PROCESS-RESUME",
                    "WJOB-JOB-TERMINATE": "PSV1-JOB-TERMINATE",
                    "WJOB-HANDLE-CLOSE": "PSV1-RESOURCE-CLOSE",
                }
                failure_id = mapping.get(exc.failure_id, "PSV1-ATTRIBUTE-LIST")
                stage = exc.stage if exc.stage in TERMINAL_STAGES else "handle-preparation"
                closure = getattr(exc, "windows_job_closure", None)
                if closure is not None:
                    record_job_closure(closure)
            else:
                if not pending and not launch_handoff_complete and launch_custody.owner is not None:
                    # Retain an uncertain close in the existing lifecycle without
                    # replacing the interruption or retrying an ambiguous effect.
                    lifecycle.close_resource(backend_resource_name, final_cleanup_deadline())
                elif job_process is not None and not pending:
                    job_process.settle(final_cleanup_deadline(), terminate=True)
                raise
        if internal_probe:
            if not lifecycle.close_resource(backend_resource_name, final_cleanup_deadline()):
                issues.append("PSV1-RESOURCE-CLOSE")
            finalization = lifecycle.observation
        else:
            spool_cutoff = (
                request.deadline_monotonic + request.settle_policy.timeout_seconds
                if capture.is_hook_health_spool else None
            )
            native_cutoff = final_cleanup_deadline()
            finalization = lifecycle.finalize_once(
                native_cutoff,
                deferred_deadline=(
                    spool_cutoff if failure_id is None or spool_cutoff is None
                    else min(spool_cutoff, native_cutoff)
                ),
            )
            if failure_id is None and spool_cutoff is not None:
                if (
                    time.monotonic() >= spool_cutoff
                    and not lifecycle.resource_finished_by("capture-sink", spool_cutoff)
                    and not lifecycle.cancelled_before(spool_cutoff)
                ):
                    failure_id, stage, timed_out = "PSV1-DEADLINE", "deadline", True
                elif lifecycle.cancelled:
                    record_cancellation()
        issues.extend(finalization.cleanup_issues)
        resources_closed = not any(handles.values()) and not issues
        if settlement == "AMBIGUOUS" and direct_reaped and ownership_confirmed:
            record_tree_failure(TreeSettlementCauseV1.FINAL_SETTLEMENT_AMBIGUOUS)
        final_streams = capture.snapshot()
        continued_stdout_capture_limit = (
            dialogue is not None
            and dialogue.continue_after_stdout_capture_limit
            and final_streams["stdout"].truncated
            and not final_streams["stderr"].truncated
        )
        return _result_from_parts(
            request, started,
            executable_identity_sha256=validated_cwd.executable_identity_sha256,
            backend="windows-job-v1", capture=capture,
            stdin_state=stdin_state, exit_code=exit_code, failure_id=failure_id,
            stage=stage, timed_out=timed_out, cancelled=cancelled,
            ownership_confirmed=ownership_confirmed, settlement_state=settlement,
            direct_reaped=direct_reaped, primary_thread_closed=primary_thread_closed,
            job_handle_closed=job_handle_closed, resources_closed=resources_closed,
            poisoned=self.coordinator.poisoned, cleanup_issues=issues,
            capture_limit_is_failure=not continued_stdout_capture_limit,
            tree_settlement_first_cause=tree_settlement_first_cause,
            windows_job_measurement=windows_job_measurement,
        )


def _linux_proc_identity(pid: int) -> tuple[int, int, int]:
    raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
    close = raw.rfind(")")
    fields = raw[close + 2 :].split()
    return int(fields[2]), int(fields[3]), int(fields[19])




class ProcessRunnerV1:
    """Composition-root-owned runner with one Windows inheritance coordinator."""

    def __init__(
        self,
        *,
        backend_factory: Callable[..., Callable[[ProcessRequestV1], ProcessResultV1]] | None = None,
        windows_api: _WindowsKernelV1 | None = None,
    ) -> None:
        self.windows_inheritance_coordinator = WindowsInheritanceCoordinatorV1()
        self.windows_argv_admission_owner = WindowsArgvAdmissionOwnerV1(
            _WINDOWS_ARGV_ADMISSION_SEAL,
            self._run_internal_windows_probe,
        )
        self._backend_factory = backend_factory
        self._windows_api = windows_api
        self._closed = False
        self._runner_nonce = secrets.token_bytes(16)
        self._next_counter = 0
        self._active: dict[RunTokenV1, RunLifecycleV1] = {}
        self._consumed_request_ids: set[str] = set()
        self._lock = threading.Lock()

    def __enter__(self) -> "ProcessRunnerV1":
        return self

    def mint_memory_capture_sink(self) -> CaptureSinkBindingV1:
        memory = BoundedMemoryCaptureSinkV1()
        binding = CaptureSinkBindingV1("bounded-memory-v1", memory, _SINK_BINDING_SEAL)
        memory._minted_by = weakref.ref(self)
        memory._minted_binding = weakref.ref(binding)
        return binding

    def build_repository_transfer_git_request(
        self,
        *,
        argv: tuple[str, ...],
        resolved_executable: Path,
        cwd: str,
        environment: tuple[EnvironmentRowV1, ...],
        deadline_seconds: float = 60.0,
        capture_limit_bytes: int,
        stdin_bytes: bytes | None = None,
    ) -> tuple[ProcessRequestV1, CaptureSinkBindingV1]:
        """Build the sealed request used by the repository-transfer Git adapter."""

        executable = Path(resolved_executable)
        canonical_cwd = os.path.abspath(cwd)
        try:
            if (
                executable.name.casefold() not in {"git", "git.exe"}
                or not executable.is_absolute()
                or not argv
                or Path(argv[0]).resolve(strict=True) != executable.resolve(strict=True)
                or Path(os.path.realpath(canonical_cwd)) != Path(canonical_cwd)
                or not Path(canonical_cwd).is_dir()
                or not isinstance(deadline_seconds, (int, float))
                or not 0 < deadline_seconds <= 60.0
                or not isinstance(capture_limit_bytes, int)
                or not 0 < capture_limit_bytes <= MAX_CAPTURE_BYTES // 2
                or (
                    stdin_bytes is not None
                    and (
                        type(stdin_bytes) is not bytes
                        or len(stdin_bytes) > MAX_STDIN_BYTES
                    )
                )
            ):
                raise ProcessSupervisionError(
                    "PSV1-REQUEST-INVALID", "request-validation"
                )
            bind_cwd_identity(canonical_cwd)
        except ProcessSupervisionError:
            raise
        except (OSError, RuntimeError, ValueError) as exc:
            raise ProcessSupervisionError(
                "PSV1-REQUEST-INVALID", "request-validation"
            ) from exc
        sink = self.mint_memory_capture_sink()
        request = ProcessRequestV1(
            schema_version=1,
            argv=argv,
            resolved_executable=executable,
            cwd=canonical_cwd,
            environment=environment,
            stdin_bytes=stdin_bytes,
            deadline_monotonic=time.monotonic() + float(deadline_seconds),
            capture_policy=RepositoryTransferCapturePolicyV1(
                "repository-transfer-git-v1",
                capture_limit_bytes * 2,
                capture_limit_bytes,
                0,
                64 * 1024,
                capture_limit_bytes,
            ),
            capture_sink_binding=sink,
            settle_policy=SettlePolicyV1(5.0),
            windows_argv_profile_id=(
                "repository-transfer-git-v1" if os.name == "nt" else None
            ),
            policy_id="repository-transfer-git-v1",
        )
        return request, sink

    def build_hook_health_request(
        self,
        *,
        argv: tuple[str, ...],
        resolved_executable: Path,
        cwd: str,
        environment: tuple[EnvironmentRowV1, ...],
        deadline_monotonic: float,
        settle_timeout_seconds: float,
        stdout_spool: Any,
        trusted_script: Path,
    ) -> ProcessRequestV1:
        if len(argv) < 2:
            raise ProcessSupervisionError(
                "PSV1-REQUEST-INVALID", "request-validation"
            )
        candidate_binding = _hook_script_binding(Path(argv[1]))
        trusted_binding = _hook_script_binding(trusted_script)
        if not hmac.compare_digest(
            str(candidate_binding["sha256"]), str(trusted_binding["sha256"])
        ):
            raise ProcessSupervisionError(
                "PSV1-REQUEST-INVALID", "request-validation"
            )
        binding = CaptureSinkBindingV1(
            "hook-health-spool-v1",
            HookHealthSpoolCaptureSinkV1(stdout_spool),
            _SINK_BINDING_SEAL,
        )
        request = ProcessRequestV1(
            schema_version=1,
            argv=argv,
            resolved_executable=resolved_executable,
            cwd=cwd,
            environment=environment,
            stdin_bytes=None,
            deadline_monotonic=deadline_monotonic,
            capture_policy=hook_health_capture_policy(),
            capture_sink_binding=binding,
            settle_policy=SettlePolicyV1(settle_timeout_seconds),
            windows_argv_profile_id=(
                "python-hook-health-v1" if os.name == "nt" else None
            ),
            policy_id="hook-health-v1",
        )
        sink = binding._sink
        assert type(sink) is HookHealthSpoolCaptureSinkV1
        capability = HookHealthCapabilityV1(
            _hook_health_request_sha256(request),
            sink,
            _hook_spool_identity(stdout_spool),
            _HOOK_HEALTH_CAPABILITY_SEAL,
        )
        sink._bind_capability(capability, _HOOK_HEALTH_CAPABILITY_SEAL)
        binding = dataclasses.replace(
            binding, _hook_health_capability=capability
        )
        return dataclasses.replace(request, capture_sink_binding=binding)

    def _probe_sdk_worker_import_metadata(
        self, *, environment: tuple[EnvironmentRowV1, ...], deadline_monotonic: float,
        cancellation_probe: CancellationProbeV1,
    ) -> bytes:
        """Run only the fixed metadata probe with the existing noncredential child environment."""
        argv = SdkWorkerWindowsProfileV1.build_metadata_probe_argv()
        executable = Path(argv[0])
        profile = SdkWorkerWindowsProfileV1.metadata_probe_id
        lifecycle = self._begin_lifecycle()
        try:
            request, admission = self.windows_argv_admission_owner._probe_request(
                lifecycle=lifecycle, cwd=str(Path(argv[-2]).parent), environment=environment,
                deadline_monotonic=deadline_monotonic, executable=executable,
                profile_id=profile, purpose=profile, argv=argv,
                executable_identity_sha256=resolve_executable_identity(executable),
                cancellation_probe=cancellation_probe,
            )
            observed = self.windows_argv_admission_owner._execute_probe(lifecycle, request, admission)
        finally:
            settled = lifecycle.finalize_once(time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS)
            self._release_lifecycle(lifecycle)
        if not settled.resources_closed:
            raise ProcessSupervisionError("PSV1-RESOURCE-CLOSE", "resource-cleanup")
        return observed

    def _run_internal_windows_probe(
        self,
        lifecycle: RunLifecycleV1,
        request: ProcessRequestV1,
        admission: WindowsInternalProbeAdmissionV1,
    ) -> ProcessResultV1:
        if os.name != "nt":
            raise ProcessSupervisionError(
                "PSV1-ARGV-CODEC-UNSUPPORTED", "request-validation"
            )
        sink_resource = "windows-probe-capture-sink"
        lifecycle.register_resource(
            sink_resource,
            lambda _remaining: request.capture_sink_binding.close(),
        )
        executable_launch_owner = _acquire_executable_launch_owner(
            request.resolved_executable,
            lifecycle,
            windows_api=self._windows_api,
            resource_name=(
                f"executable-launch:probe:{admission.purpose}"
            ),
        )
        canonical = os.path.abspath(request.cwd)
        validated_cwd = ValidatedCwdV1(
            canonical,
            bind_cwd_identity(canonical),
            executable_launch_owner.identity_sha256,
        )
        result = _WindowsBackendV1(
            self.windows_inheritance_coordinator,
            self.windows_argv_admission_owner,
            executable_launch_owner.windows_api,
        ).run(
            request,
            lifecycle,
            validated_cwd,
            executable_launch_owner,
            internal_probe_admission=admission,
        )
        sink_closed = lifecycle.close_resource(
            sink_resource, request.deadline_monotonic
        )
        probe_resources_closed = all(
            lifecycle.resource_state(name) == "CLOSED"
            for name in lifecycle.resource_names
            if name.startswith("windows-probe-")
        )
        return dataclasses.replace(
            result,
            resources_closed=(
                result.resources_closed and sink_closed and probe_resources_closed
            ),
            cleanup_uncertain=(
                result.cleanup_uncertain
                or not sink_closed
                or not probe_resources_closed
            ),
        )

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _begin_lifecycle(self, *, native_preparation: bool = False) -> RunLifecycleV1:
        with self._lock:
            if self._closed or self._next_counter >= MAX_RUN_COUNTER:
                self._closed = True
                raise ProcessSupervisionError("PSV1-RUNNER-CLOSED", "request-validation")
            self._next_counter += 1
            run_id = RunTokenV1(self._runner_nonce, self._next_counter)
            lifecycle = RunLifecycleV1(run_id, native_preparation=native_preparation)
            self._active[run_id] = lifecycle
            return lifecycle

    def prepare_native_windows_launch(
        self,
        *,
        argv: tuple[str, ...],
        deadline_monotonic: float,
        parser_contract: WindowsParserContractV1,
        expected_executable_binding: ExecutableBindingV1 | None = None,
        _associate_settled_result: bool = False,
    ) -> PreparedNativeWindowsLaunchV1:
        """Validate capability before prompt access, retaining the same opened image."""
        if type(_associate_settled_result) is not bool:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        _validate_windows_parser_contract(parser_contract)
        if os.name != "nt" or type(argv) is not tuple or not argv:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        lifecycle = self._begin_lifecycle(native_preparation=True)
        try:
            request = ProcessRequestV1(
                1, argv, Path(argv[0]), os.getcwd(), (), None,
                deadline_monotonic,
                CapturePolicyV1("native-parser-preflight-v1", 1, 0, 0, 1),
                self.mint_memory_capture_sink(), SettlePolicyV1(5.0),
                windows_argv_profile_id="native-parser-contract-v1",
                expected_executable_binding=expected_executable_binding,
                windows_parser_contract=parser_contract,
            )
            _validate_request_shape_before_executable_acquisition(request)
            owner = _acquire_executable_launch_owner(
                request.resolved_executable, lifecycle, windows_api=self._windows_api
            )
            validate_process_request(request, owner, argv_executable_prevalidated=True)
            prepared = PreparedNativeWindowsLaunchV1(
                self, lifecycle, owner, argv, deadline_monotonic,
                parser_contract, expected_executable_binding, _associate_settled_result,
            )
            lifecycle.finish_native_preparation(prepared)
            return prepared
        except BaseException:
            observation = lifecycle.finalize_once(
                time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS
            )
            self._release_lifecycle(lifecycle)
            if not observation.resources_closed:
                raise ProcessSupervisionError(
                    "PSV1-RESOURCE-CLOSE", "resource-cleanup"
                )
            raise

    def _release_lifecycle(self, lifecycle: RunLifecycleV1) -> None:
        if lifecycle.has_unsettled_custody:
            return
        lifecycle.mark_settled()
        with self._lock:
            self._active.pop(lifecycle.token, None)

    def close(self) -> RunnerCloseResultV1:
        deadline = time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS
        with self._lock:
            self._closed = True
            active = tuple(self._active.values())
        for lifecycle in active:
            lifecycle.request_cancel()
        settled: list[str] = []
        unsettled: list[str] = []
        for lifecycle in active:
            observation = lifecycle.finalize_idle_preparation(deadline, wait_preparing=False)
            if observation is not None and observation.resources_closed:
                self._release_lifecycle(lifecycle)
        for lifecycle in active:
            if lifecycle.observation.state == "incomplete":
                if lifecycle.has_unsettled_custody:
                    unsettled.append(lifecycle.token.sha256)
                else:
                    self._release_lifecycle(lifecycle)
                    settled.append(lifecycle.token.sha256)
                continue
            observation = lifecycle.finalize_idle_preparation(deadline)
            if observation is not None and observation.resources_closed:
                self._release_lifecycle(lifecycle)
            if lifecycle.wait_settled(deadline):
                self._release_lifecycle(lifecycle)
                settled.append(lifecycle.token.sha256)
                continue
            lifecycle.finalize_once(deadline)
            if lifecycle.wait_settled(deadline):
                self._release_lifecycle(lifecycle)
                settled.append(lifecycle.token.sha256)
            else:
                unsettled.append(lifecycle.token.sha256)
        return RunnerCloseResultV1(
            "closed" if not unsettled else "failed-unsettled",
            None if not unsettled else "PSV1-RUNNER-CLOSE-INCOMPLETE",
            tuple(settled),
            tuple(unsettled),
        )

    def run(
        self,
        request: ProcessRequestV1,
        *,
        lifecycle: RunLifecycleV1 | None = None,
        dialogue: ProcessDialogueV1 | None = None,
        prepared_native_launch: PreparedNativeWindowsLaunchV1 | None = None,
    ) -> ProcessResultV1:
        started = time.monotonic()
        if type(request) is _ManagedReviewAssemblyRequestV1 and (
            prepared_native_launch is None or dialogue is not None or lifecycle is not None
        ):
            return _request_failure(
                request, ProcessSupervisionError("PSV1-ARGV-ATTESTATION", "request-validation"), started
            )
        if prepared_native_launch is not None:
            if (type(prepared_native_launch) is not PreparedNativeWindowsLaunchV1
                or prepared_native_launch.runner is not self
                or prepared_native_launch.used
                or (prepared_native_launch._associate_settled_result and lifecycle is not None)):
                return _request_failure(
                    request,
                    ProcessSupervisionError("PSV1-ARGV-ATTESTATION", "request-validation"),
                    started,
                )
        owned_lifecycle = (
            prepared_native_launch.lifecycle if prepared_native_launch is not None else lifecycle
        )
        if owned_lifecycle is None:
            try:
                owned_lifecycle = self._begin_lifecycle()
            except ProcessSupervisionError as exc:
                return _request_failure(request, exc, started)
        validated_cwd: ValidatedCwdV1 | None = None
        executable_launch_owner: _ExecutableLaunchOwnerV1 | None = None
        association_request_sha256: str | None = None
        association_sink: CaptureSinkBindingV1 | None = None
        association_memory: BoundedMemoryCaptureSinkV1 | None = None
        try:
            if prepared_native_launch is not None:
                if not owned_lifecycle.consume_native_preparation(prepared_native_launch):
                    return _request_failure(
                        request,
                        ProcessSupervisionError("PSV1-ARGV-ATTESTATION", "request-validation"),
                        started,
                    )
            if not isinstance(request, ProcessRequestV1):
                raise ProcessSupervisionError(
                    "PSV1-REQUEST-INVALID", "request-validation"
                )
            _validate_request_shape_before_executable_acquisition(request)
            if dialogue is not None and (
                type(dialogue) is not ProcessDialogueV1
                or dialogue.protocol_id not in {
                    GrokAcpProfileV1.protocol_id,
                    CodexStageProfileV1.protocol_id,
                    KimiWindowsProfileV1.profile_id,
                    SdkWorkerWindowsProfileV1.profile_id,
                }
                or not callable(dialogue.handler)
                or type(dialogue.continue_after_stdout_capture_limit) is not bool
                or request.windows_argv_profile_id != (
                    "native-parser-contract-v1" if dialogue.protocol_id in (
                        GrokAcpProfileV1.protocol_id, CodexStageProfileV1.protocol_id)
                    else dialogue.protocol_id
                )
                or request.stdin_bytes is not None
                or (dialogue.protocol_id in {SdkWorkerWindowsProfileV1.profile_id, GrokAcpProfileV1.protocol_id}
                    and dialogue.continue_after_stdout_capture_limit)
            ):
                raise ProcessSupervisionError(
                    "PSV1-REQUEST-INVALID", "request-validation"
                )
            if dialogue is not None and dialogue.protocol_id == CodexStageProfileV1.protocol_id:
                _validate_windows_parser_contract(request.windows_parser_contract)
                if (request.argv != (str(request.resolved_executable), *CodexStageProfileV1.args)
                        or dialogue.continue_after_stdout_capture_limit
                        or type(request.expected_executable_binding) is not ExecutableBindingV1):
                    raise ProcessSupervisionError("PSV1-ARGV-ATTESTATION", "request-validation")
            if dialogue is not None and dialogue.protocol_id == GrokAcpProfileV1.protocol_id:
                _validate_windows_parser_contract(request.windows_parser_contract)
                if (len(request.argv) != 7
                    or request.argv != GrokAcpProfileV1.build_argv(request.resolved_executable, request.argv[5])
                    or type(request.expected_executable_binding) is not ExecutableBindingV1):
                    raise ProcessSupervisionError("PSV1-ARGV-ATTESTATION", "request-validation")
            if (
                dialogue is None
                and request.windows_argv_profile_id in {
                    KimiWindowsProfileV1.profile_id,
                    SdkWorkerWindowsProfileV1.profile_id,
                }
            ):
                raise ProcessSupervisionError(
                    "PSV1-REQUEST-INVALID", "request-validation"
                )
            if os.name != "nt":
                raise ProcessSupervisionError(
                    "PSV1-POSIX-ORACLE-UNAVAILABLE", "request-validation"
                )
            try:
                argv_executable = Path(request.argv[0])
                request_executable = Path(request.resolved_executable)
                if (
                    not argv_executable.is_absolute()
                    or not request_executable.is_absolute()
                    or os.path.normcase(os.path.abspath(argv_executable))
                    != os.path.normcase(os.path.abspath(request_executable))
                ):
                    raise ProcessSupervisionError(
                        "PSV1-EXECUTABLE-UNRESOLVED", "request-validation"
                    )
            except (IndexError, OSError, ValueError) as exc:
                raise ProcessSupervisionError(
                    "PSV1-EXECUTABLE-UNRESOLVED", "request-validation"
                ) from exc
            if prepared_native_launch is not None:
                if (
                    request.argv != prepared_native_launch.argv
                    or request.deadline_monotonic != prepared_native_launch.deadline_monotonic
                    or request.windows_parser_contract != prepared_native_launch.parser_contract
                    or request.expected_executable_binding
                    != prepared_native_launch.expected_executable_binding
                    or request.windows_argv_profile_id != "native-parser-contract-v1"
                    or os.path.normcase(os.path.abspath(request.resolved_executable))
                    != os.path.normcase(str(prepared_native_launch.executable_owner.path))
                ):
                    raise ProcessSupervisionError("PSV1-ARGV-ATTESTATION", "request-validation")
                executable_launch_owner = prepared_native_launch.executable_owner
            else:
                executable_launch_owner = _acquire_executable_launch_owner(
                    request.resolved_executable,
                    owned_lifecycle,
                    windows_api=self._windows_api,
                )
            if prepared_native_launch is not None and prepared_native_launch._associate_settled_result:
                if dialogue is not None or self._backend_factory is not None:
                    raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
                association_request_sha256 = _prepared_invocation_request_sha256(request)
                association_sink = request.capture_sink_binding
                # Refuse unsupported opt-in sinks before the stock validator
                # could consume a different sink's existing capability.
                if (
                    type(association_sink) is not CaptureSinkBindingV1
                    or type(association_sink._sink) is not BoundedMemoryCaptureSinkV1
                ):
                    raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
                association_memory = association_sink._sink
            validated_cwd = validate_process_request(
                request,
                executable_launch_owner,
                argv_executable_prevalidated=True,
            )
            if association_memory is not None and not association_memory._claim_prepared_association(
                self, association_sink
            ):
                raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
            if os.name == "nt":
                admission = self.windows_argv_admission_owner.admit(
                    owned_lifecycle, request, executable_launch_owner
                )
            else:
                admission = None
        except _WindowsArgvProbeFailure as exc:
            observation = owned_lifecycle.finalize_once(
                time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS
                if prepared_native_launch is not None else min(
                    request.deadline_monotonic,
                    time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS,
                )
            )
            result = dataclasses.replace(
                exc.result,
                executable_identity_sha256=(
                    validated_cwd.executable_identity_sha256
                    if validated_cwd is not None
                    else exc.result.executable_identity_sha256
                ),
                run_token_sha256=owned_lifecycle.token.sha256,
                cleanup_issues=tuple(
                    dict.fromkeys(
                        (*exc.result.cleanup_issues, *observation.cleanup_issues)
                    )
                ),
                resources_closed=(
                    exc.result.resources_closed and observation.resources_closed
                ),
                cleanup_uncertain=(
                    exc.result.cleanup_uncertain or not observation.resources_closed
                ),
            )
            self._release_lifecycle(owned_lifecycle)
            return result
        except ProcessSupervisionError as exc:
            result = _request_failure(
                request,
                exc,
                started,
                executable_identity_sha256=(
                    validated_cwd.executable_identity_sha256
                    if validated_cwd is not None
                    else None
                ),
            )
            if exc.failure_id == "PSV1-CANCELLED":
                result = dataclasses.replace(result, cancelled=True)
            observation = owned_lifecycle.finalize_once(
                time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS
            )
            result = dataclasses.replace(
                result,
                cleanup_issues=tuple(
                    dict.fromkeys(
                        (*result.cleanup_issues, *observation.cleanup_issues)
                    )
                ),
                resources_closed=(
                    result.resources_closed and observation.resources_closed
                ),
                cleanup_uncertain=(
                    result.cleanup_uncertain or not observation.resources_closed
                ),
            )
            self._release_lifecycle(owned_lifecycle)
            return dataclasses.replace(
                result, run_token_sha256=owned_lifecycle.token.sha256
            )
        except BaseException:
            owned_lifecycle.finalize_once(time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS)
            self._release_lifecycle(owned_lifecycle)
            raise
        duplicate_request_id = False
        with self._lock:
            if request.request_id is not None:
                if request.request_id in self._consumed_request_ids:
                    duplicate_request_id = True
                else:
                    self._consumed_request_ids.add(request.request_id)
        if duplicate_request_id:
            result = _request_failure(
                request,
                ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation"),
                started,
                executable_identity_sha256=validated_cwd.executable_identity_sha256,
            )
            observation = owned_lifecycle.finalize_once(
                time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS
            )
            self._release_lifecycle(owned_lifecycle)
            return dataclasses.replace(
                result, run_token_sha256=owned_lifecycle.token.sha256,
                resources_closed=result.resources_closed and observation.resources_closed,
                cleanup_uncertain=result.cleanup_uncertain or not observation.resources_closed,
                cleanup_issues=tuple(dict.fromkeys((*result.cleanup_issues, *observation.cleanup_issues))),
            )
        capture_registration_error: ProcessSupervisionError | None = None
        try:
            owned_lifecycle.register_resource(
                "capture-sink",
                lambda _remaining: request.capture_sink_binding.close(),
                deferred=(
                    os.name == "nt"
                    and request.capture_sink_binding._hook_health_capability is not None
                ),
            )
        except ProcessSupervisionError as exc:
            if association_memory is not None:
                capture_registration_error = exc
        windows_backend = None
        try:
            if capture_registration_error is not None:
                # No backend effect with an opted-in sink missing lifecycle custody.
                raise capture_registration_error
            if (
                bind_cwd_identity(validated_cwd.canonical_absolute)
                != validated_cwd.identity
            ):
                raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
            if self._backend_factory is not None:
                if dialogue is not None:
                    raise ProcessSupervisionError(
                        "PSV1-REQUEST-INVALID", "request-validation"
                    )
                backend = self._backend_factory(self, owned_lifecycle)
                assert executable_launch_owner is not None
                result = backend(
                    request,
                    owned_lifecycle,
                    validated_cwd,
                    executable_launch_owner,
                )
            else:
                assert admission is not None
                assert executable_launch_owner is not None
                windows_backend = _WindowsBackendV1(
                    self.windows_inheritance_coordinator,
                    self.windows_argv_admission_owner,
                    executable_launch_owner.windows_api,
                )
                result = windows_backend.run(
                    request,
                    owned_lifecycle,
                    validated_cwd,
                    executable_launch_owner,
                    admission,
                    dialogue=dialogue,
                )
        except ProcessSupervisionError as exc:
            result = _request_failure(
                request,
                exc,
                started,
                executable_identity_sha256=validated_cwd.executable_identity_sha256,
            )
            if exc.failure_id == "PSV1-CANCELLED":
                result = dataclasses.replace(result, cancelled=True)
        except (OSError, TimeoutError, subprocess.TimeoutExpired):
            result = _request_failure(
                request,
                ProcessSupervisionError("PSV1-INTERNAL", "execution"),
                started,
                executable_identity_sha256=validated_cwd.executable_identity_sha256,
            )
        except BaseException:
            owned_lifecycle.finalize_once(
                time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS
            )
            self._release_lifecycle(owned_lifecycle)
            raise
        observation = owned_lifecycle.finalize_once(
            time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS
        )
        if observation.cleanup_issues and result.outcome == "success":
            result = dataclasses.replace(
                result,
                outcome="supervisor-failure",
                terminal_stage="resource-cleanup",
                failure_id="PSV1-RESOURCE-CLOSE",
                resources_closed=False,
                cleanup_issues=observation.cleanup_issues,
            )
        result = dataclasses.replace(
            result,
            run_token_sha256=owned_lifecycle.token.sha256,
            cleanup_issues=tuple(
                dict.fromkeys((*result.cleanup_issues, *observation.cleanup_issues))
            ),
            resources_closed=result.resources_closed and observation.resources_closed,
            cleanup_uncertain=(
                result.cleanup_uncertain or not observation.resources_closed
            ),
        )
        self._release_lifecycle(owned_lifecycle)
        if (
            association_request_sha256 is not None and association_sink is not None
            and association_memory is not None and windows_backend is not None
            and prepared_native_launch is not None
            and self.windows_argv_admission_owner._has_consumed(owned_lifecycle)
            and type(result) is ProcessResultV1 and result.schema_version == SCHEMA_VERSION
            and result.event_id == SETTLED_EVENT_ID
            and result.policy_id == request.capture_policy.policy_id
            and not result.private_artifact_retained
            and result.outcome == "success" and type(result.target_exit_code) is int
            and result.target_exit_code == 0 and result.failure_id is None
            and result.resources_closed and not result.cleanup_uncertain
            and not result.cleanup_issues and not result.inheritance_poisoned
            and not result.timed_out and not result.cancelled
            and result.tree.backend == "windows-job-v1"
            and result.tree.ownership_confirmed and result.tree.settlement_state == "EMPTY"
            and result.tree.tree_empty and result.tree.direct_reaped
            and result.tree.primary_thread_closed and result.tree.job_handle_closed
            and result.tree_settlement_first_cause is None
            and result.run_token_sha256 == owned_lifecycle.token.sha256
            and result.executable_identity_sha256 == validated_cwd.executable_identity_sha256
            and result.resolved_executable == os.fspath(request.resolved_executable)
            and result.argv_sha256 == _json_argv_sha256(request.argv)
            and result.argv_count == len(request.argv)
            and result.stdin.complete
            and result.stdin.expected_bytes == result.stdin.written_bytes == len(request.stdin_bytes or b"")
            and request.capture_sink_binding is association_sink
            and association_sink._sink is association_memory
        ):
            try:
                if (
                    _prepared_invocation_request_sha256(request) == association_request_sha256
                    and association_memory._matches_settled_capture(result)
                ):
                    association = _PreparedSettledAssociationV1(
                        weakref.ref(request), weakref.ref(association_sink),
                        weakref.ref(association_memory), weakref.ref(result),
                        association_request_sha256, _prepared_invocation_result_sha256(result),
                        validated_cwd,
                    )
                    with owned_lifecycle._condition:
                        if (
                            owned_lifecycle._native_preparation is prepared_native_launch
                            and owned_lifecycle._settled.is_set()
                            and owned_lifecycle._observation.resources_closed
                            and owned_lifecycle._native_settled_association is None
                            and owned_lifecycle.has_resource("capture-sink")
                            and owned_lifecycle.resource_state("capture-sink") == "CLOSED"
                        ):
                            owned_lifecycle._native_settled_association = association
            except (ProcessSupervisionError, TypeError, ValueError, OSError):
                # A missing correspondence is not an invitation to replay or
                # to modify an actual terminal result.
                pass
        if (windows_backend is not None and windows_backend.grace_diagnostic is not None
                and request.diagnostic_port is not None):
            # Cleanup has already run; diagnostics remain nonauthoritative.
            _emit_optional_diagnostic(
                request.diagnostic_port,
                "process.supervision.windows.job-grace.v1", windows_backend.grace_diagnostic,
            )
        return result


_SAFE_KEYS = frozenset(
    {
        "schemaVersion", "eventId", "outcome", "terminalStage", "failureId",
        "executableIdentitySha256", "argvSha256", "argvCount", "targetExitCode",
        "timedOut", "cancelled", "durationMilliseconds", "stdinExpectedBytes",
        "stdinWrittenBytes", "stdinComplete", "stdoutObservedBytes",
        "stdoutPersistedBytes", "stdoutTruncated", "stdoutSha256",
        "stderrObservedBytes", "stderrPersistedBytes", "stderrTruncated",
        "stderrSha256", "treeBackend", "ownershipConfirmed", "settlementState",
        "treeEmpty", "directReaped", "primaryThreadClosed", "jobHandleClosed",
        "resourcesClosed", "inheritancePoisoned", "cleanupIssueIds",
        "cleanupIssueCount", "runTokenSha256", "privateArtifactRetained",
        "cleanupUncertain", "requestSha256", "policyId", "authorizing",
        "closesRunIds", "terminalClass",
    }
)


def _safe_token(value: str | None) -> str | None:
    if value is None:
        return None
    if (
        not isinstance(value, str)
        or len(value) > MAX_REGISTRY_TOKEN_BYTES
        or any(ord(char) < 0x20 or ord(char) > 0x7E for char in value)
    ):
        raise ProcessSupervisionError("PSV1-INTERNAL", "resource-cleanup")
    return value


def safe_serialize_result(result: ProcessResultV1) -> dict[str, object]:
    if not isinstance(result, ProcessResultV1):
        raise ProcessSupervisionError("PSV1-INTERNAL", "resource-cleanup")
    payload: dict[str, object] = {
        "schemaVersion": result.schema_version,
        "eventId": _safe_token(result.event_id),
        "outcome": _safe_token(result.outcome),
        "terminalStage": _safe_token(result.terminal_stage),
        "failureId": _safe_token(result.failure_id),
        "executableIdentitySha256": result.executable_identity_sha256,
        "argvSha256": result.argv_sha256,
        "argvCount": result.argv_count,
        "targetExitCode": result.target_exit_code,
        "timedOut": result.timed_out,
        "cancelled": result.cancelled,
        "durationMilliseconds": max(0, round(result.duration_seconds * 1000)),
        "stdinExpectedBytes": result.stdin.expected_bytes,
        "stdinWrittenBytes": result.stdin.written_bytes,
        "stdinComplete": result.stdin.complete,
        "stdoutObservedBytes": result.stdout.observed_bytes,
        "stdoutPersistedBytes": result.stdout.persisted_bytes,
        "stdoutTruncated": result.stdout.truncated,
        "stdoutSha256": result.stdout.digest,
        "stderrObservedBytes": result.stderr.observed_bytes,
        "stderrPersistedBytes": result.stderr.persisted_bytes,
        "stderrTruncated": result.stderr.truncated,
        "stderrSha256": result.stderr.digest,
        "treeBackend": _safe_token(result.tree.backend),
        "ownershipConfirmed": result.tree.ownership_confirmed,
        "settlementState": _safe_token(result.tree.settlement_state),
        "treeEmpty": result.tree.tree_empty,
        "directReaped": result.tree.direct_reaped,
        "primaryThreadClosed": result.tree.primary_thread_closed,
        "jobHandleClosed": result.tree.job_handle_closed,
        "resourcesClosed": result.resources_closed,
        "inheritancePoisoned": result.inheritance_poisoned,
        "cleanupIssueIds": [_safe_token(item) for item in result.cleanup_issues],
        "cleanupIssueCount": len(result.cleanup_issues),
        "runTokenSha256": result.run_token_sha256,
        "privateArtifactRetained": result.private_artifact_retained,
        "cleanupUncertain": result.cleanup_uncertain,
        "requestSha256": result.request_sha256,
        "policyId": _safe_token(result.policy_id),
        "authorizing": False,
        "closesRunIds": [],
        "terminalClass": "process-observation-nonauthorizing",
    }
    if set(payload) != _SAFE_KEYS:
        raise ProcessSupervisionError("PSV1-INTERNAL", "resource-cleanup")
    return payload


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        result[key] = value
    return result


@dataclass(frozen=True)
class DecodedRequestBundleV1:
    header: dict[str, Any]
    stdin_bytes: bytes
    request_sha256: str


@dataclass(frozen=True)
class CapabilityBindingV1:
    nonce: bytes
    claim_directory_identity_sha256: str


def encode_capability_binding(
    nonce: bytes, claim_directory_identity_sha256: str
) -> bytes:
    if (
        len(nonce) != 32
        or not _LOWER_HEX_64.fullmatch(claim_directory_identity_sha256)
    ):
        raise ProcessSupervisionError(
            "PSV1-CLI-CAPABILITY", "request-validation"
        )
    header = json.dumps(
        {
            "schemaVersion": 1,
            "platform": "posix-private-directory-v1",
            "claimDirectoryIdentitySha256": claim_directory_identity_sha256,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    body = CAPABILITY_MAGIC + struct.pack(">I", len(header)) + header + nonce
    return body + hashlib.sha256(body).digest()


def decode_capability_binding(
    payload: bytes, *, platform: str
) -> CapabilityBindingV1:
    if platform != "posix":
        raise ProcessSupervisionError(
            "PSV1-CLI-PRIVATE-DIRECTORY-UNAVAILABLE", "request-validation"
        )
    if len(payload) < 8 + 4 + 2 + 32 + 32 or payload[:8] != CAPABILITY_MAGIC:
        raise ProcessSupervisionError(
            "PSV1-CLI-CAPABILITY", "request-validation"
        )
    header_size = struct.unpack(">I", payload[8:12])[0]
    digest_offset = 12 + header_size + 32
    if header_size > 1024 or digest_offset + 32 != len(payload):
        raise ProcessSupervisionError(
            "PSV1-CLI-CAPABILITY", "request-validation"
        )
    if not hmac.compare_digest(
        hashlib.sha256(payload[:digest_offset]).digest(), payload[digest_offset:]
    ):
        raise ProcessSupervisionError(
            "PSV1-CLI-CAPABILITY", "request-validation"
        )
    try:
        header = json.loads(
            payload[12 : 12 + header_size].decode("utf-8"),
            object_pairs_hook=_strict_object,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ProcessSupervisionError) as exc:
        raise ProcessSupervisionError(
            "PSV1-CLI-CAPABILITY", "request-validation"
        ) from exc
    expected_platform = "posix-private-directory-v1"
    if not isinstance(header, dict) or set(header) != {
        "schemaVersion",
        "platform",
        "claimDirectoryIdentitySha256",
    }:
        raise ProcessSupervisionError(
            "PSV1-CLI-CAPABILITY", "request-validation"
        )
    directory_digest = header.get("claimDirectoryIdentitySha256")
    if (
        header.get("schemaVersion") != 1
        or header.get("platform") != expected_platform
        or not isinstance(directory_digest, str)
        or not _LOWER_HEX_64.fullmatch(directory_digest)
    ):
        raise ProcessSupervisionError(
            "PSV1-CLI-CAPABILITY", "request-validation"
        )
    return CapabilityBindingV1(
        payload[12 + header_size : digest_offset], directory_digest
    )


@dataclass(frozen=True)
class ClaimedRequestV1:
    claimed_path: Path
    descriptor: int
    expected_size: int
    claim_directory_identity_sha256: str


def claim_directory_identity_sha256(path: str) -> str:
    if not isinstance(path, str):
        raise ProcessSupervisionError("PSV1-CLI-CLAIM", "request-validation")
    canonical = os.path.abspath(path)
    identity = bind_cwd_identity(canonical)
    if os.name != "nt" and stat.S_IMODE(os.stat(canonical).st_mode) != 0o700:
        raise ProcessSupervisionError("PSV1-CLI-CLAIM", "request-validation")
    payload = json.dumps(
        {
            "canonical": canonical,
            "device": identity.device,
            "inode": identity.inode,
            "mode": identity.mode,
            "owner": identity.owner,
            "attributes": identity.attributes,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def capability_binding_sha256(nonce: bytes, directory_digest: str) -> str:
    if len(nonce) != 32 or not _LOWER_HEX_64.fullmatch(directory_digest):
        raise ProcessSupervisionError("PSV1-CLI-CAPABILITY", "request-validation")
    return hashlib.sha256(nonce + bytes.fromhex(directory_digest)).hexdigest()


def validate_claim_directory_binding(
    declared_digest: str,
    observed_digest: str,
    capability_digest: str,
    nonce: bytes,
) -> bool:
    return (
        isinstance(declared_digest, str)
        and isinstance(observed_digest, str)
        and hmac.compare_digest(declared_digest, observed_digest)
        and hmac.compare_digest(
            capability_binding_sha256(nonce, observed_digest), capability_digest
        )
    )


def decode_request_bundle(bundle: bytes) -> DecodedRequestBundleV1:
    if not isinstance(bundle, bytes) or len(bundle) > MAX_REQUEST_BUNDLE_BYTES or len(bundle) < 52:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    if bundle[:8] != REQUEST_MAGIC:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    header_size = struct.unpack(">I", bundle[8:12])[0]
    if header_size > MAX_JSON_HEADER_BYTES:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    stdin_size_offset = 12 + header_size
    if stdin_size_offset + 8 + 32 > len(bundle):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    stdin_size = struct.unpack(">Q", bundle[stdin_size_offset : stdin_size_offset + 8])[0]
    if stdin_size > MAX_STDIN_BYTES:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    digest_offset = stdin_size_offset + 8 + stdin_size
    if digest_offset + 32 != len(bundle):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    expected = hashlib.sha256(bundle[:digest_offset]).digest()
    if not hmac.compare_digest(expected, bundle[digest_offset:]):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    try:
        header = json.loads(
            bundle[12:stdin_size_offset].decode("utf-8"),
            object_pairs_hook=_strict_object,
            parse_constant=lambda _value: (_ for _ in ()).throw(ValueError()),
        )
    except ProcessSupervisionError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation") from exc
    if not isinstance(header, dict):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    return DecodedRequestBundleV1(
        header,
        bundle[stdin_size_offset + 8 : digest_offset],
        hashlib.sha256(bundle).hexdigest(),
    )


def encode_request_bundle(header: Mapping[str, object], stdin_bytes: bytes) -> bytes:
    try:
        encoded = json.dumps(header, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as exc:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation") from exc
    if len(encoded) > MAX_JSON_HEADER_BYTES or len(stdin_bytes) > MAX_STDIN_BYTES:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    body = REQUEST_MAGIC + struct.pack(">I", len(encoded)) + encoded + struct.pack(">Q", len(stdin_bytes)) + stdin_bytes
    return body + hashlib.sha256(body).digest()


_HEADER_KEYS = frozenset(
    {
        "schema", "requestId", "parentPid", "parentStartMarker",
        "capabilitySha256", "argv", "windowsArgvProfileId", "cwd",
        "environment", "stdinSha256",
        "policyId", "deadlineMilliseconds", "nonAuthorizing",
        "claimDirectoryIdentitySha256",
    }
)


def get_process_start_marker(pid: int) -> str:
    if not isinstance(pid, int) or pid <= 0:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    if os.name != "nt":
        try:
            _pgid, _sid, start = _linux_proc_identity(pid)
            return str(start)
        except (OSError, ValueError, IndexError) as exc:
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation") from exc
    from ctypes import wintypes

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.GetProcessTimes.argtypes = [wintypes.HANDLE, ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME)]
    k32.GetProcessTimes.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = k32.OpenProcess(0x0400, False, pid)
    if not handle:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    try:
        creation, exit_time, kernel, user = FILETIME(), FILETIME(), FILETIME(), FILETIME()
        if not k32.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exit_time), ctypes.byref(kernel), ctypes.byref(user)):
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        return str((creation.dwHighDateTime << 32) | creation.dwLowDateTime)
    finally:
        k32.CloseHandle(handle)


def _decode_cli_cwd(value: object) -> str:
    if not isinstance(value, str):
        raise ProcessSupervisionError(
            "PSV1-REQUEST-INVALID", "request-validation"
        )
    return value


def _cli_capture_policy() -> CapturePolicyV1:
    return CapturePolicyV1(
        "cli-bounded-v1", 1024 * 1024, 64 * 1024, 128 * 1024, 64 * 1024,
    )


def _header_to_request(
    decoded: DecodedRequestBundleV1,
    capability: CapabilityBindingV1,
    claim_directory_digest: str,
    owner: ProcessRunnerV1,
) -> ProcessRequestV1:
    header = decoded.header
    if set(header) != _HEADER_KEYS or header.get("schema") != REQUEST_SCHEMA:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    request_id = header.get("requestId")
    capability_digest = header.get("capabilitySha256")
    stdin_digest = header.get("stdinSha256")
    deadline_ms = header.get("deadlineMilliseconds")
    if (
        not isinstance(request_id, str) or not _LOWER_HEX_32.fullmatch(request_id)
        or not isinstance(capability_digest, str) or not _LOWER_HEX_64.fullmatch(capability_digest)
        or not validate_claim_directory_binding(
            str(header.get("claimDirectoryIdentitySha256")),
            claim_directory_digest,
            capability_digest,
            capability.nonce,
        )
        or not isinstance(stdin_digest, str) or not _LOWER_HEX_64.fullmatch(stdin_digest)
        or not hmac.compare_digest(hashlib.sha256(decoded.stdin_bytes).hexdigest(), stdin_digest)
        or header.get("policyId") != "cli-bounded-v1"
        or header.get("nonAuthorizing") is not True
        or isinstance(deadline_ms, bool) or not isinstance(deadline_ms, int)
        or not 1 <= deadline_ms <= 86_400_000
        or header.get("parentPid") != os.getppid()
        or header.get("parentStartMarker") != get_process_start_marker(os.getppid())
    ):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    argv = header.get("argv")
    environment = header.get("environment")
    if not isinstance(argv, list) or not all(isinstance(item, str) for item in argv):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    if not isinstance(environment, list):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    rows: list[EnvironmentRowV1] = []
    for row in environment:
        if not isinstance(row, dict) or set(row) != {"name", "value"} or not isinstance(row["name"], str) or not isinstance(row["value"], str):
            raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
        rows.append(EnvironmentRowV1(row["name"], row["value"]))
    resolved = Path(argv[0]) if argv else Path()
    return ProcessRequestV1(
        1, tuple(argv), resolved, _decode_cli_cwd(header.get("cwd")), tuple(rows),
        decoded.stdin_bytes, time.monotonic() + deadline_ms / 1000.0,
        _cli_capture_policy(), owner.mint_memory_capture_sink(), SettlePolicyV1(5.0),
        windows_argv_profile_id=header.get("windowsArgvProfileId"),
        request_id=request_id, policy_id="cli-bounded-v1",
    )


def _read_capability(
    handle_number: int, lifecycle: RunLifecycleV1
) -> CapabilityBindingV1:
    if handle_number < 0:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    if os.name == "nt":
        import msvcrt
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        def close_handle(_remaining: float) -> None:
            if not kernel32.CloseHandle(handle_number):
                raise ctypes.WinError(ctypes.get_last_error())

        lifecycle.register_resource("cli-capability", close_handle)
        try:
            fd = msvcrt.open_osfhandle(
                handle_number, os.O_RDONLY | os.O_BINARY
            )
        except OSError as exc:
            raise ProcessSupervisionError(
                "PSV1-CLI-CAPABILITY", "request-validation"
            ) from exc
        lifecycle.transfer_resource(
            "cli-capability",
            lambda _remaining: os.close(fd),
            state="FD_OWNED",
        )
    else:
        fd = handle_number
        lifecycle.register_resource(
            "cli-capability", lambda _remaining: os.close(fd)
        )
        lifecycle.transfer_resource(
            "cli-capability",
            lambda _remaining: os.close(fd),
            state="FD_OWNED",
        )
    chunks = []
    remaining = 2049
    try:
        while remaining:
            chunk = os.read(fd, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
    except OSError as exc:
        raise ProcessSupervisionError(
            "PSV1-CLI-CAPABILITY", "request-validation"
        ) from exc
    value = b"".join(chunks)
    if not lifecycle.close_resource("cli-capability", time.monotonic() + 1.0):
        raise ProcessSupervisionError(
            "PSV1-CLI-CAPABILITY", "request-validation"
        )
    return decode_capability_binding(
        value, platform="windows" if os.name == "nt" else "posix"
    )


def _open_claim_descriptor(path: Path) -> int:
    if os.name != "nt":
        return os.open(
            path,
            os.O_RDONLY
            | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0),
        )
    import msvcrt
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    create_file.restype = wintypes.HANDLE
    handle = create_file(
        str(path),
        0x80000000,
        0x00000001 | 0x00000002 | 0x00000004,
        None,
        3,
        0x00000080 | 0x00200000,
        None,
    )
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel32.CloseHandle(handle)
        raise


def _validate_posix_private_metadata(
    directory_metadata: object,
    request_metadata: object,
    effective_uid: int,
) -> None:
    if (
        getattr(directory_metadata, "st_uid", None) != effective_uid
        or not stat.S_ISDIR(getattr(directory_metadata, "st_mode", 0))
        or stat.S_IMODE(getattr(directory_metadata, "st_mode", 0)) != 0o700
        or getattr(request_metadata, "st_uid", None) != effective_uid
        or not stat.S_ISREG(getattr(request_metadata, "st_mode", 0))
        or stat.S_IMODE(getattr(request_metadata, "st_mode", 0)) != 0o600
    ):
        raise ProcessSupervisionError("PSV1-CLI-CLAIM", "request-validation")


def _claim_request_file(
    path: Path,
    lifecycle: RunLifecycleV1,
    *,
    fault_stage: str | None = None,
) -> ClaimedRequestV1:
    path = Path(path)
    parent = bind_cwd_identity(str(path.parent))

    def fault(stage: str) -> None:
        if fault_stage == stage:
            raise ProcessSupervisionError("PSV1-CLI-CLAIM", "request-validation")

    descriptor = -1
    claimed = path.with_name(f".{path.name}.claimed-{os.getpid()}")
    directory_digest = claim_directory_identity_sha256(str(path.parent))

    def cleanup_paths(_remaining: float) -> None:
        failures = []
        for candidate in (claimed, path):
            try:
                candidate.unlink(missing_ok=True)
            except OSError:
                failures.append(candidate)
        if failures:
            raise OSError("private request cleanup")

    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode) or _is_reparse(before):
            raise ProcessSupervisionError("PSV1-CLI-CLAIM", "request-validation")
        if os.name != "nt":
            _validate_posix_private_metadata(
                path.parent.stat(), before, os.geteuid()
            )
        descriptor = _open_claim_descriptor(path)
        lifecycle.register_resource("cli-request-paths", cleanup_paths)
        lifecycle.register_resource(
            "cli-request-descriptor",
            lambda _remaining: os.close(descriptor),
        )
        fault("after-open")
        opened = os.fstat(descriptor)
        fault("after-first-fstat")
        if (
            not stat.S_ISREG(opened.st_mode)
            or (before.st_dev, before.st_ino, before.st_mode, before.st_size)
            != (opened.st_dev, opened.st_ino, opened.st_mode, opened.st_size)
            or opened.st_size > MAX_REQUEST_BUNDLE_BYTES
        ):
            raise ProcessSupervisionError("PSV1-CLI-CLAIM", "request-validation")
        fault("after-register")
        os.replace(path, claimed)
        fault("after-rename")
        if bind_cwd_identity(str(claimed.parent)) != parent:
            raise ProcessSupervisionError("PSV1-CLI-CLAIM", "request-validation")
        after = os.fstat(descriptor)
        fault("after-second-fstat")
        if (
            (opened.st_dev, opened.st_ino, opened.st_mode, opened.st_size)
            != (after.st_dev, after.st_ino, after.st_mode, after.st_size)
        ):
            raise ProcessSupervisionError("PSV1-CLI-CLAIM", "request-validation")
        return ClaimedRequestV1(
            claimed, descriptor, opened.st_size, directory_digest
        )
    except ProcessSupervisionError:
        raise
    except OSError as exc:
        raise ProcessSupervisionError("PSV1-CLI-CLAIM", "request-validation") from exc


def _read_claimed_request(
    claim: ClaimedRequestV1,
    *,
    fault_stage: str | None = None,
) -> bytes:
    chunks: list[bytes] = []
    remaining = MAX_REQUEST_BUNDLE_BYTES + 1
    try:
        while remaining:
            chunk = os.read(claim.descriptor, min(64 * 1024, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
            if fault_stage == "during-read":
                raise ProcessSupervisionError(
                    "PSV1-CLI-CLAIM", "request-validation"
                )
        if fault_stage == "after-eof":
            raise ProcessSupervisionError("PSV1-CLI-CLAIM", "request-validation")
        payload = b"".join(chunks)
        if (
            len(payload) != claim.expected_size
            or len(payload) > MAX_REQUEST_BUNDLE_BYTES
        ):
            raise ProcessSupervisionError("PSV1-CLI-CLAIM", "request-validation")
        return payload
    except ProcessSupervisionError:
        raise
    except OSError as exc:
        raise ProcessSupervisionError("PSV1-CLI-CLAIM", "request-validation") from exc


def _safe_cli_failure(
    error: ProcessSupervisionError,
    observation: FinalizerObservationV1 | None = None,
    *,
    private_artifact_retained: bool = False,
) -> dict[str, object]:
    issues = observation.cleanup_issues if observation is not None else ()
    cleanup_uncertain = (
        observation is None
        or not observation.resources_closed
        or private_artifact_retained
    )
    return {
        "schemaVersion": 1,
        "eventId": SETTLED_EVENT_ID,
        "outcome": "supervisor-failure",
        "terminalStage": error.terminal_stage,
        "failureId": error.failure_id,
        "resourcesClosed": not cleanup_uncertain,
        "cleanupUncertain": cleanup_uncertain,
        "privateArtifactRetained": private_artifact_retained,
        "cleanupIssueIds": list(issues),
        "cleanupIssueCount": len(issues),
        "authorizing": False,
        "closesRunIds": [],
        "terminalClass": "process-observation-nonauthorizing",
    }


def _consume_request_id(
    directory: Path,
    request_id: str,
    request_sha256: str,
    lifecycle: RunLifecycleV1,
) -> None:
    """Create one private non-secret tombstone so a copied bundle cannot replay."""

    if not _LOWER_HEX_32.fullmatch(request_id) or not _LOWER_HEX_64.fullmatch(request_sha256):
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation")
    tombstone = directory / f".process-request-consumed-{request_id}"
    state = {"committed": False}

    def cleanup_uncommitted(_remaining: float) -> None:
        if not state["committed"]:
            tombstone.unlink(missing_ok=True)

    lifecycle.register_resource("cli-tombstone-uncommitted", cleanup_uncommitted)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    try:
        descriptor = os.open(tombstone, flags, 0o600)
    except FileExistsError as exc:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation") from exc
    except OSError as exc:
        raise ProcessSupervisionError("PSV1-REQUEST-INVALID", "request-validation") from exc
    lifecycle.register_resource(
        "cli-tombstone-descriptor", lambda _remaining: os.close(descriptor)
    )
    write_all_bytes(
        request_sha256.encode("ascii"), lambda view: os.write(descriptor, view)
    )
    if not lifecycle.close_resource(
        "cli-tombstone-descriptor", time.monotonic() + 1.0
    ):
        raise ProcessSupervisionError(
            "PSV1-RESOURCE-CLOSE", "resource-cleanup"
        )
    state["committed"] = True


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request-file", type=Path, required=True)
    parser.add_argument("--capability-handle", type=int, required=True)
    args = parser.parse_args(argv)
    if os.name == "nt":
        error = ProcessSupervisionError(
            "PSV1-CLI-PRIVATE-DIRECTORY-UNAVAILABLE",
            "request-validation",
        )
        observation = FinalizerObservationV1("complete", True, ())
        print(
            json.dumps(
                _safe_cli_failure(error, observation),
                sort_keys=True,
                separators=(",", ":"),
            )
        )
        return 2
    owner = ProcessRunnerV1()
    lifecycle: RunLifecycleV1 | None = None
    handed_to_run = False
    try:
        lifecycle = owner._begin_lifecycle()
        claim = _claim_request_file(args.request_file, lifecycle)
        capability = _read_capability(args.capability_handle, lifecycle)
        if not hmac.compare_digest(
            capability.claim_directory_identity_sha256,
            claim.claim_directory_identity_sha256,
        ):
            raise ProcessSupervisionError(
                "PSV1-CLI-CAPABILITY", "request-validation"
            )
        payload = _read_claimed_request(claim)
        decoded = decode_request_bundle(payload)
        request = _header_to_request(
            decoded,
            capability,
            claim.claim_directory_identity_sha256,
            owner,
        )
        assert request.request_id is not None
        _consume_request_id(
            claim.claimed_path.parent,
            request.request_id,
            decoded.request_sha256,
            lifecycle,
        )
        handed_to_run = True
        result = owner.run(request, lifecycle=lifecycle)
        result = dataclasses.replace(result, request_sha256=decoded.request_sha256)
        print(json.dumps(safe_serialize_result(result), sort_keys=True, separators=(",", ":")))
        return 0 if result.outcome in {"success", "child-failure"} else 1
    except (ProcessSupervisionError, OSError) as raw:
        exc = (
            raw
            if isinstance(raw, ProcessSupervisionError)
            else ProcessSupervisionError("PSV1-CLI-CLAIM", "request-validation")
        )
        observation = None
        if lifecycle is not None and not handed_to_run:
            observation = lifecycle.finalize_once(
                time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS
            )
            owner._release_lifecycle(lifecycle)
        retained = args.request_file.exists() or any(
            args.request_file.parent.glob(f".{args.request_file.name}.claimed-*")
        )
        print(
            json.dumps(
                _safe_cli_failure(
                    exc,
                    observation,
                    private_artifact_retained=retained,
                ),
                sort_keys=True,
                separators=(",", ":"),
            )
        )
        return 2
    except BaseException:
        if lifecycle is not None and not handed_to_run:
            lifecycle.finalize_once(time.monotonic() + RUNNER_CLOSE_TIMEOUT_SECONDS)
            owner._release_lifecycle(lifecycle)
        raise


__all__ = [
    "BoundedCaptureV1",
    "BoundedMemoryCaptureSinkV1",
    "CapabilityBindingV1",
    "CapturePolicyV1",
    "CaptureSinkBindingV1",
    "ClaimedRequestV1",
    "CwdIdentityV1",
    "DecodedRequestBundleV1",
    "EnvironmentRowV1",
    "FinalizerV1",
    "HOOK_HEALTH_STDERR_LIMIT_BYTES",
    "HookHealthSpoolCaptureSinkV1",
    "MemoryCaptureSinkV1",
    "ProcessRequestV1",
    "ProcessResultV1",
    "TreeSettlementCauseV1",
    "ProcessRunnerV1",
    "ProcessSupervisionError",
    "RepositoryTransferCapturePolicyV1",
    "SettlePolicyV1",
    "RunLifecycleV1",
    "RunnerCloseResultV1",
    "RunTokenV1",
    "WindowsArgvAdmissionOwnerV1",
    "WindowsArgvAdmissionV1",
    "KimiWindowsProfileV1",
    "CodexStageProfileV1",
    "GrokAcpProfileV1",
    "SdkWorkerWindowsProfileV1",
    "SdkWorkerProcessRequestV1",
    "WindowsCreateOwnerV1",
    "WindowsInheritanceCoordinatorV1",
    "ValidatedCwdV1",
    "bind_cwd_identity",
    "capability_binding_sha256",
    "claim_directory_identity_sha256",
    "decode_request_bundle",
    "decode_capability_binding",
    "encode_capability_binding",
    "encode_request_bundle",
    "get_process_start_marker",
    "hook_health_capture_policy",
    "resolve_executable_identity",
    "resolve_executable_version",
    "safe_serialize_result",
    "serialize_msvcrt_argv",
    "validate_process_request",
    "validate_claim_directory_binding",
    "windows_abi_layout",
    "write_all_bytes",
]


if __name__ == "__main__":
    raise SystemExit(main())

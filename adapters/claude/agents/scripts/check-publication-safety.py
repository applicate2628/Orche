#!/usr/bin/env python3
"""Fail-closed publication-safety scanner for tracked, range, and path inputs."""
from __future__ import annotations

import argparse
import asyncio
import base64
from collections import Counter, OrderedDict, deque
from copy import deepcopy
from enum import Enum
from functools import lru_cache
import codecs
import hashlib
from itertools import chain, groupby, islice, tee, zip_longest
import importlib.util
from io import BytesIO, UnsupportedOperation
import json
import math
import operator
import os
import re
import secrets
import shutil
import sqlite3
import stat
import tempfile
from contextlib import AbstractContextManager, ExitStack, asynccontextmanager, closing, contextmanager, nullcontext
import subprocess
import sys
import threading
import time
import struct
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, AsyncIterator, BinaryIO, Callable, Iterable, Iterator
from urllib.parse import quote

if TYPE_CHECKING:
    import zipfile

_GIT_EXECUTABLE = globals().get("__injected_git_executable__", "git")


_POSIX_PROCESS_GROUP_CONTRACT_V1 = "orchestrarium.posix-process-group.module.v1"


def _valid_posix_process_group_module(module: object) -> bool:
    try:
        marker = getattr(module, "POSIX_PROCESS_GROUP_MODULE_CONTRACT_V1")
        contract = getattr(module, "posix_process_group_module_contract_v1")
        owner_type = getattr(module, "PosixProcessGroupOwnerV1")
        error_type = getattr(module, "PosixProcessGroupError")
        returned = contract()
    except BaseException:
        return False
    return (
        marker == _POSIX_PROCESS_GROUP_CONTRACT_V1
        and returned == (marker, owner_type, error_type)
        and isinstance(owner_type, type)
        and isinstance(error_type, type)
        and issubclass(error_type, RuntimeError)
    )


def _load_posix_process_group_module():
    module_name = "_orchestrarium_posix_process_group_v1"
    injected = globals().get("__injected_posix_process_group_module__")
    if injected is not None:
        if (
            getattr(injected, "__name__", None) != module_name
            or getattr(injected, "__file__", None)
            != "<closure>/process_supervision/posix_process_group.py"
            or sys.modules.get(module_name) is not injected
            or tuple(getattr(injected, "__all__", ()))
            != (
                "PosixProcessGroupClosureV1",
                "PosixProcessGroupError",
                "PosixProcessGroupOwnerV1",
            )
            or not _valid_posix_process_group_module(injected)
        ):
            raise RuntimeError("POSIX process-group injected contract mismatch")
        return injected
    script = Path(__file__).resolve()
    candidates = [
        script.parent / "process_supervision" / "posix_process_group.py"
    ]
    if (
        script.parent.name == "scripts"
        and script.parent.parent.name == "universal-hooks"
    ):
        candidates.append(
            script.parents[2]
            / "process_supervision"
            / "posix_process_group.py"
        )
    elif (
        script.parents[0].name == "scripts"
        and script.parents[1].name == "lead"
        and script.parents[2].name == "skills"
        and script.parents[3].name == "src.codex"
    ):
        candidates.append(
            script.parents[4]
            / "scripts"
            / "process_supervision"
            / "posix_process_group.py"
        )
    elif (
        script.parents[0].name == "scripts"
        and script.parents[1].name == "agents"
        and script.parents[2].name == "claude"
        and script.parents[3].name == "adapters"
    ):
        candidates.append(
            script.parents[4]
            / "scripts"
            / "process_supervision"
            / "posix_process_group.py"
        )
    available = tuple(path for path in candidates if path.is_file())
    if len(available) != 1:
        raise RuntimeError("POSIX process-group helper unavailable or ambiguous")
    existing = sys.modules.get(module_name)
    if existing is not None:
        if not _valid_posix_process_group_module(existing):
            raise RuntimeError("POSIX process-group helper identity mismatch")
        return existing
    spec = importlib.util.spec_from_file_location(module_name, available[0])
    if spec is None or spec.loader is None:
        raise RuntimeError("POSIX process-group helper unavailable or ambiguous")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    if not _valid_posix_process_group_module(module):
        sys.modules.pop(module_name, None)
        raise RuntimeError("POSIX process-group helper identity mismatch")
    return module


_POSIX_PROCESS_GROUP = _load_posix_process_group_module()
PosixProcessGroupError = _POSIX_PROCESS_GROUP.PosixProcessGroupError
PosixProcessGroupOwnerV1 = _POSIX_PROCESS_GROUP.PosixProcessGroupOwnerV1


def _load_windows_job_module():
    module_name = "_orchestrarium_windows_job_v1"
    injected = globals().get("__injected_windows_job_module__")
    if injected is not None:
        if (
            getattr(injected, "__name__", None) != module_name
            or getattr(injected, "__file__", None)
            != "<closure>/process_supervision/windows_job.py"
            or sys.modules.get(module_name) is not injected
        ):
            raise RuntimeError("Windows Job injected contract mismatch")
        module = injected
    else:
        script = Path(__file__)
        if str(script).startswith("<closure>/"):
            raise RuntimeError("Windows Job held module unavailable")
        script = script.resolve()
        candidates = [script.parent / "process_supervision" / "windows_job.py"]
        if script.parent.name == "scripts" and script.parent.parent.name == "universal-hooks":
            candidates.append(script.parents[2] / "process_supervision" / "windows_job.py")
        elif (
            script.parents[0].name == "scripts"
            and script.parents[1].name == "lead"
            and script.parents[2].name == "skills"
            and script.parents[3].name == "src.codex"
        ):
            candidates.append(script.parents[4] / "scripts" / "process_supervision" / "windows_job.py")
        elif (
            script.parents[0].name == "scripts"
            and script.parents[1].name == "agents"
            and script.parents[2].name == "claude"
            and script.parents[3].name == "adapters"
        ):
            candidates.append(script.parents[4] / "scripts" / "process_supervision" / "windows_job.py")
        available = tuple(path for path in candidates if path.is_file())
        if len(available) != 1:
            raise RuntimeError("Windows Job helper unavailable or ambiguous")
        existing = sys.modules.get(module_name)
        if existing is not None:
            module = existing
        else:
            spec = importlib.util.spec_from_file_location(module_name, available[0])
            if spec is None or spec.loader is None:
                raise RuntimeError("Windows Job helper unavailable or ambiguous")
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            try:
                spec.loader.exec_module(module)
            except BaseException:
                sys.modules.pop(module_name, None)
                raise
    try:
        marker = module.WINDOWS_JOB_MODULE_CONTRACT_V1
        owner_type = module.WindowsJobOwnerV1
        error_type = module.WindowsJobError
        contract = module.windows_job_module_contract_v1()
    except (AttributeError, TypeError):
        raise RuntimeError("Windows Job module contract mismatch") from None
    if (
        marker != "orchestrarium.windows-job.module.v1"
        or contract != (marker, owner_type, error_type)
        or not isinstance(owner_type, type)
        or not isinstance(error_type, type)
        or not issubclass(error_type, RuntimeError)
    ):
        raise RuntimeError("Windows Job module contract mismatch")
    return module


if os.name == "nt":
    _WINDOWS_JOB = _load_windows_job_module()
    WindowsJobOwnerV1 = _WINDOWS_JOB.WindowsJobOwnerV1
    WindowsJobError = _WINDOWS_JOB.WindowsJobError
    _WINDOWS_JOB_COORDINATOR = _WINDOWS_JOB.WindowsInheritanceCoordinatorV1()
else:
    class WindowsJobError(RuntimeError):
        """Non-Windows type placeholder for platform-neutral exception clauses."""


_SCANNER_EXEMPT_PATHS = frozenset({
    "scripts/universal-hooks/scripts/check-publication-safety.py",
    "src.codex/skills/lead/scripts/check-publication-safety.py",
    "adapters/claude/agents/scripts/check-publication-safety.py",
})
# Selected Git history retains the pre-relocation scanner owner. This grants
# only its existing catalog-line treatment, never a current runtime source.
_HISTORICAL_SCANNER_SOURCE_PATHS = frozenset({
    "src.claude/agents/scripts/check-publication-safety.py",
})
_SIMPLE_RULES = (
    (True, re.compile(r"AKIA[0-9A-Z]{16}")),
    (True, re.compile(r"ghp_[A-Za-z0-9]{36}")),
    (True, re.compile(r"sk-[A-Za-z0-9]{20,}")),
    (True, re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    (True, re.compile(r"ANTHROPIC_[A-Z_]*(?:KEY|TOKEN)[^A-Za-z0-9_]?\s*[:=]")),
    (True, re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]+")),
    (True, re.compile(r"BEGIN RSA PRIVATE KEY")),
    (True, re.compile(r"BEGIN OPENSSH PRIVATE KEY")),
    (True, re.compile(r"BEGIN PRIVATE KEY")),
    (False, re.compile(r"private_key")),
    (False, re.compile(r"secret_key")),
    (True, re.compile(r"/private/var/folders/")),
    (True, re.compile(r"/var/folders/")),
    (False, re.compile(r"^Human:\s*")),
    (False, re.compile(r"^Assistant:\s*")),
    (False, re.compile(r"^\$\s+")),
    (False, re.compile(r"^>>>\s+")),
    (False, re.compile(r"\[[0-9]{2}:[0-9]{2}:[0-9]{2}\]")),
)
_BINARY_ASCII_RUN = re.compile(rb"[\x09\x20-\x7e]+")
_IDENTIFIER_PREFIX = re.compile(
    r"[A-Za-z_][A-Za-z0-9_]*(?:(?:::|[-._:/\\])[A-Za-z_][A-Za-z0-9_]*)*(?:::|[-._:/\\])?$"
)
def _identifier_prefix_match(prefix: str) -> re.Match[str] | None:
    """Find the anchored identifier suffix without retrying every start offset.

    The suffix grammar is identifier (separator identifier)* separator?, with
    ASCII identifier starts and one-character separators or a double colon.
    Walk that grammar backwards once, then use the original regex at the one
    proved start to preserve its Match object and offsets. Python's dollar
    anchor also accepts the position immediately before one final newline.
    """
    end = len(prefix) - int(prefix.endswith("\n"))
    separators = "-.:/\\"
    if end and prefix[end - 1] in separators:
        end -= 1
        if prefix[end] == ":" and end and prefix[end - 1] == ":":
            end -= 1
    candidate = None
    while end:
        component_end = end
        while end and (prefix[end - 1] == "_" or "a" <= prefix[end - 1] <= "z"
                       or "A" <= prefix[end - 1] <= "Z" or "0" <= prefix[end - 1] <= "9"):
            end -= 1
        start = end
        while start < component_end and "0" <= prefix[start] <= "9":
            start += 1
        if start == component_end:
            break
        candidate = start
        if start != end or not end or prefix[end - 1] not in separators:
            break
        end -= 1
        if prefix[end] == ":" and end and prefix[end - 1] == ":":
            end -= 1
    return _IDENTIFIER_PREFIX.match(prefix, candidate) if candidate is not None else None


_VALUE = r"[A-Za-z0-9_./+=-]"
_DIGIT_SHAPE = rf"(?:{_VALUE}{{5,}}[0-9]{_VALUE}*|{_VALUE}*[0-9]{_VALUE}{{5,}})"
_QUOTED = rf"""["'`!@#$%^&*?|](?:{_VALUE}{{12,}}|{_DIGIT_SHAPE})["'`!@#$%^&*?|]"""
_BARE = rf"(?:[A-Za-z0-9_+/=-]{{5,}}[0-9][A-Za-z0-9_+/=-]*|[A-Za-z0-9_+/=-]*[0-9][A-Za-z0-9_+/=-]{{5,}})"
_CALLABLE_RHS = re.compile(
    r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*\s*\("
)
_PUBLIC_TOKEN_AUTH_CUE = "AUTH"
_PUBLIC_TOKEN_CREDENTIAL_CUES = (
    _PUBLIC_TOKEN_AUTH_CUE, "ACCESS", "API", "BEARER", "REFRESH", "SESSION", "OAUTH", "JWT",
    "CREDENTIAL", "SECRET", "IDENTITY", "CSRF", "PASSWORD",
)
_PUBLIC_TOKEN_ANNOTATED_LEXICAL_IDENTIFIERS = frozenset(
    {"accessibilitytoken", "authorshiptoken", "capitaltoken", "rapidtoken"}
)
_PUBLIC_TOKEN_LOWER_CREDENTIAL_STEMS = tuple(
    sorted(
        {
            *(cue.lower() for cue in _PUBLIC_TOKEN_CREDENTIAL_CUES),
            "authentication",
            "authorization",
            "authorisation",
        },
        key=lambda value: (-len(value), value),
    )
)
_PUBLIC_TOKEN_LOWER_CREDENTIAL_PREFIX_PATTERN = "|".join(
    re.escape(stem)
    for stem in _PUBLIC_TOKEN_LOWER_CREDENTIAL_STEMS
)
_PUBLIC_TOKEN_LOWER_CREDENTIAL_SUFFIX_PATTERN = "|".join(
    re.escape(stem) for stem in _PUBLIC_TOKEN_LOWER_CREDENTIAL_STEMS
)
_CONCATENATED_CREDENTIAL_TOKEN = re.compile(
    rf"(?<![A-Za-z0-9])(?P<credential_token_identifier>(?i:"
    rf"(?:(?:{_PUBLIC_TOKEN_LOWER_CREDENTIAL_PREFIX_PATTERN})[a-z0-9]*|"
    rf"[a-z0-9]*(?:{_PUBLIC_TOKEN_LOWER_CREDENTIAL_SUFFIX_PATTERN}))token))"
    rf"\s*[:=]\s*(?P<rhs_value>{_QUOTED}|{_BARE})"
)
_KEYWORDS = (
    ("password", r"password", "Password", "PASSWORD"),
    ("secret", r"secret", "Secret", "SECRET"),
    ("token", r"token", "Token", "TOKEN"),
    ("api-key", r"api[_-]?key", "ApiKey", "APIKEY"),
)
_VALUE_RULES = (("token", _CONCATENATED_CREDENTIAL_TOKEN),) + tuple(
    (
        family,
        re.compile(
            rf"(?:(?<![A-Za-z])(?i:{keyword})|(?<=[a-z]){title}|"
            rf"(?<=[A-Z]){title}|(?<=[A-Za-z]){upper})"
            rf"\s*[:=]\s*(?P<rhs_value>{_QUOTED}|{_BARE})",
        ),
    )
    for family, keyword, title, upper in _KEYWORDS
)
_VALUE_PATTERNS = tuple(pattern for _family, pattern in _VALUE_RULES)
_IDENTIFIER_COMPONENT = re.compile(
    r"[A-Z]+(?=[A-Z][a-z]|[0-9]|$)|[A-Z]?[a-z]+|[A-Z]+|[0-9]+"
)
_PUBLIC_TOKEN_ANNOTATION_SUFFIX = re.compile(
    r"[ \t,;)\]}]+(?:# orchestrarium:public-token|// orchestrarium:public-token)[ \t]*$"
)
_SCANNER_REGEX_CATALOG_LINE = re.compile(
    r"""(?P<binary_rule>\((?:True|False),\s*)?re\.compile\([rubfRUBF]*(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')\)(?(binary_rule)\)),?"""
)

_MAX_COMMITS = 10_000
_MAX_OBJECTS = 100_000
_MAX_BLOBS = 50_000
_MAX_PATH_BYTES = 4_096
_MAX_MESSAGE_BYTES = 1_048_576
_MAX_COMMIT_TREE_BYTES = 1_048_576
_TREE_CACHE_BYTES = 64 * 1_048_576
_MAX_BLOB_BYTES = 64 * 1_048_576
_MAX_REVIEW_CAPTURE_BYTES = 64 * 1_048_576
# Blob payloads are not retained across acquisition: the per-object reader
# bound limits resident payload memory, while aggregate_bytes remains evidence.
_MAX_PARENT_GRAPH_BYTES = 16 * 1_048_576
_MAX_FINDINGS = 32
_READ_CHUNK_BYTES = 64 * 1_024
def _publication_scan_budget_seconds() -> float:
    """Bound time without verified work; never change scan coverage."""
    value = os.environ.get("ORCHE_PUBLICATION_SCAN_SECONDS")
    if value is None:
        return 240.0
    if not re.fullmatch(r"[1-9][0-9]{2,3}", value) or not 240 <= int(value) <= 3600:
        raise ValueError("invalid publication scan budget (expected 240..3600 seconds)")
    return float(value)


_SCAN_DEADLINE_SECONDS = _publication_scan_budget_seconds()
_MAX_TREE_FRONTIER = _MAX_OBJECTS
_TREE_FRONTIER_PAGE = 32
_MAX_TREE_CACHE_ENTRIES = _MAX_OBJECTS
# Budget base refnames and optional tag peels within the parent-graph byte cap.
_MAX_REMOTE_REFS = _MAX_PARENT_GRAPH_BYTES // (2 * _MAX_PATH_BYTES)
_RECEIPT_DOMAIN = b"publication-safety-range-receipt-v3"
_OBJECT_REQUEST_TIMEOUT_SECONDS = 5.0
OBJECT_REAP_ATTEMPT_SECONDS = 3.0
_PROCESS_TREE_CLEANUP_SECONDS = 3.0
OBJECT_REAP_MAX_ATTEMPTS = 2
_SCANNER_REFUSAL_IDS = frozenset({
    "PS-MSG-RANGE",
    "PS-MSG-READ",
    "PS-MSG-SPAWN",
    "PS-MSG-READ-TIMEOUT",
    "PS-MSG-REAP",
    "PS-MSG-FRAME",
    "PS-MSG-DECODE",
    "PS-MSG-LIMIT",
    "PS-MSG-COVERAGE",
    "PS-MSG-TIP-CHANGED",
})
_REFUSAL_PHASES = {
    "PS-MSG-RANGE": "selection",
    "PS-MSG-READ": "reader",
    "PS-MSG-SPAWN": "reader",
    "PS-MSG-READ-TIMEOUT": "reader",
    "PS-MSG-REAP": "cleanup",
    "PS-MSG-FRAME": "frame",
    "PS-MSG-DECODE": "decode",
    "PS-MSG-LIMIT": "limit",
    "PS-MSG-COVERAGE": "coverage",
    "PS-MSG-TIP-CHANGED": "binding",
    "PS-INPUT-REFUSAL": "input",
}


@dataclass(frozen=True)
class GitObjectFormat:
    name: str
    hex_length: int
    raw_length: int
    oid_re: re.Pattern[str]

    def matches(self, value: str) -> bool:
        return self.oid_re.fullmatch(value) is not None

    def list_byte_cap(self, count_cap: int) -> int:
        return count_cap * (self.hex_length + 1)


_SHA1_OBJECT_FORMAT = GitObjectFormat(
    "sha1", 40, 20, re.compile(r"[0-9a-f]{40}")
)
_SHA256_OBJECT_FORMAT = GitObjectFormat(
    "sha256", 64, 32, re.compile(r"[0-9a-f]{64}")
)
_SUPPORTED_OBJECT_FORMATS = {
    value.name: value for value in (_SHA1_OBJECT_FORMAT, _SHA256_OBJECT_FORMAT)
}


def _git_object_oid(algorithm: str, object_type: str, raw: bytes) -> str:
    """Hash the canonical Git frame without copying its already-owned payload."""
    header = f"{object_type} {len(raw)}\0".encode("ascii")
    digest = hashlib.new(algorithm, header)
    digest.update(raw)
    return digest.hexdigest()


@dataclass(frozen=True)
class RangeRequest:
    remote: str
    destination: str
    source: str


@dataclass(frozen=True)
class RemoteRefTip:
    refname: bytes
    oid: str
    peeled_oid: str | None = None


@dataclass(frozen=True)
class RangeSelection:
    remote: str
    destination: str
    source: str
    tip: str
    expected_oids: tuple[str, ...] | _SealedRangeCommits
    object_oids: tuple[str, ...] | _IndexedObjectSelection = ()
    object_format: GitObjectFormat = _SHA1_OBJECT_FORMAT
    destination_oid: str | None = None
    expected_parents: tuple[tuple[str, tuple[str, ...]], ...] = ()
    destination_endpoint_sha256: str | None = None
    indexed_parent_graph: bool = False
    prior_receiver_roots: tuple[str, ...] = ()


@dataclass(frozen=True)
class NativePushUpdate:
    local_ref: bytes
    local_oid: str
    remote_ref: bytes
    remote_oid: str


@dataclass(frozen=True)
class NativePushRequest:
    object_format: GitObjectFormat
    repository_observation: dict
    endpoint: str
    endpoint_identity: str
    input_sha256: str
    update_set_sha256: str
    selection_sha256: str
    repository_observation_sha256: str
    updates: tuple[NativePushUpdate, ...]
    receiver_inventory: bool = False
    receiver_scope: object | None = None


@dataclass(frozen=True)
class _IndexedObjectSelection:
    """Binding to the native scan's ordered, exclusive index; not coverage proof."""
    count: int
    order: str

    def __len__(self) -> int:
        return self.count


@dataclass(frozen=True)
class NativePushSelection:
    request: NativePushRequest
    expected_oids: tuple[str, ...] | _SealedRows
    object_oids: tuple[str, ...] | _IndexedObjectSelection
    object_format: GitObjectFormat
    roots: tuple[str, ...]
    expected_parents: tuple[tuple[str, tuple[str, ...]], ...] = ()
    tag_receiver_inventory: tuple[RemoteRefTip, ...] | None = None
    indexed_parent_graph: bool = False
    prior_receiver_roots: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScanSubject:
    kind: str
    locator: str
    raw: bytes


@dataclass(frozen=True)
class StagedEntry:
    status: str
    source_path: str | None
    destination_path: str


@dataclass(frozen=True)
class Finding:
    failure_id: str
    subject_kind: str
    locator: str
    line: int
    detector_class: str
    display_locator: str | None = None
    staged_index: int | None = None
    history_object: tuple[str, str] | None = None


@dataclass(frozen=True)
class Refusal:
    failure_id: str
    phase: str
    reason: str


def _refusal(failure_id: str, reason: str, *, phase: str | None = None) -> Refusal:
    return Refusal(failure_id, phase or _REFUSAL_PHASES.get(failure_id, "input"), reason)


def _with_initial_refusal(finalization: Refusal, prior: Refusal | None) -> Refusal:
    """Keep cleanup authoritative; expose only the first closed diagnostic ID."""
    if finalization.failure_id != "PS-MSG-REAP" or prior is None:
        return finalization
    initial_id = prior.failure_id
    if initial_id == "PS-MSG-REAP":
        _, separator, first = prior.reason.rpartition("-after-")
        if separator and first.upper() in _SCANNER_REFUSAL_IDS:
            initial_id = first.upper()
    if initial_id not in _SCANNER_REFUSAL_IDS or initial_id == "PS-MSG-REAP":
        return finalization
    return replace(finalization, reason=f"{finalization.reason}-after-{initial_id.lower()}")


def _review_failure_reason(exc: BaseException) -> str | None:
    message = exc.args[0] if exc.args and isinstance(exc.args[0], str) else ""
    for reason in ("review-policy", "review-evaluation", "review-receiving"):
        if message == reason or message.startswith(reason + "-"):
            return reason
    return None


@dataclass(frozen=True)
class ObjectReadSuccess:
    requested_oid: str
    returned_oid: str
    object_type: str
    raw: bytes


@dataclass(frozen=True)
class ObjectClassification:
    requested_name: str
    returned_oid: str | None
    object_type: str | None


@dataclass(frozen=True)
class CoverageProof:
    expected_oids: tuple[str, ...]
    requested_oids: tuple[str, ...]
    acquired_oids: tuple[str, ...]
    scanned_message_oids: tuple[str, ...]
    expected_counter: tuple[tuple[str, int], ...]
    requested_counter: tuple[tuple[str, int], ...]
    acquired_counter: tuple[tuple[str, int], ...]
    scanned_counter: tuple[tuple[str, int], ...]
    expected_count: int
    requested_count: int
    acquired_count: int
    scanned_count: int
    coverage_digest: str


@dataclass(frozen=True)
class _ReceiptCoverage:
    """In-process evidence from the live index, never accepted from a report."""
    expected_count: int
    selection_set: str
    coverage_digest: str
    selection_order: str


def _coverage_digest(scanned: Iterable[str]) -> str:
    digest = hashlib.sha256(b"publication-safety-coverage-v1\0")
    for position, oid in enumerate(scanned):
        if position:
            digest.update(b"\0")
        digest.update(oid.encode("ascii"))
    return digest.hexdigest()


class CoverageEvent(str, Enum):
    REQUESTED = "requested"
    ACQUIRED = "acquired"
    SCANNED = "scanned"


class _ScanInactivity:
    """Scanner-owned quiet deadline; expired work cannot revive it."""
    def __init__(self, initial_deadline: float, interval: float, *, clock=None, warn=False) -> None:
        self._deadline = initial_deadline
        self.interval = interval
        self.clock = clock or time.monotonic
        self._warn_at = initial_deadline if warn else None

    def remaining(self) -> float:
        return self._deadline - self.clock()

    def observe_unit(self) -> float | None:
        now = self.clock()
        if now >= self._deadline:
            return None
        self._deadline = now + self.interval
        if self._warn_at is not None and now >= self._warn_at:
            self._warn_at = None
            try:
                print("publication-safety: scan is taking longer than usual; verified work continues",
                      file=sys.stderr)
            except OSError:
                pass  # An unavailable advisory channel cannot veto verified work.
        return now


def _new_scan_budget(seconds: float, *, warn: bool = False) -> _ScanInactivity:
    return _ScanInactivity(time.monotonic() + seconds, seconds, warn=warn)


def _observe_scan_unit(deadline) -> None:
    if isinstance(deadline, _ScanInactivity):
        deadline.observe_unit()


class _VerifiedWorkPhase:
    """Report accepted semantic units, never a heartbeat or a receipt."""
    def __init__(self, name: str, *, enabled: bool = True, budget=None) -> None:
        self._name = name
        self._emit = globals().get("__injected_verified_completion__") if enabled else None
        self._budget = budget if isinstance(budget, _ScanInactivity) and enabled else None
        self._count = 0
        self._reported = 0
        self._last_report_at = None

    def step(self) -> None:
        if self._emit is None and self._budget is None:
            return
        accepted_at = self._budget.observe_unit() if self._budget is not None else None
        if self._budget is not None and accepted_at is None:
            return
        self._count += 1
        due = (self._budget is not None and accepted_at is not None
               and self._last_report_at is not None
               and accepted_at - self._last_report_at >= self._budget.interval / 4)
        if self._count == 1 or self._count % 128 == 0 or due:
            self.finish()

    def observed(self, store):
        if self._emit is None and self._budget is None:
            return store

        def add(*args):
            accepted = store(*args)
            if accepted:
                self.step()
            return accepted

        return add

    def finish(self) -> None:
        if (self._emit is not None and self._count > self._reported
                and (self._budget is None or self._budget.remaining() > 0)):
            self._emit(self._name, self._count)
            self._reported = self._count
            if self._budget is not None:
                self._last_report_at = self._budget.clock()


class CoverageRecorder:
    """Single live owner of object-message multiplicity evidence."""

    def __init__(
        self,
        expected_oids: Iterable[str] | _IndexedObjectSelection | _SealedRangeCommits,
        observer: Callable[[CoverageEvent, str], None] | None = None,
        fault_port: "CoverageFaultPort | None" = None,
        *,
        allow_empty: bool = False,
        history_index: "_HistoryIndex | None" = None,
        receipt_coverage: str | None = None,
    ) -> None:
        if isinstance(expected_oids, _IndexedObjectSelection):
            if history_index is None or receipt_coverage != "objects":
                raise ValueError("indexed object selection requires compact native coverage")
            self.expected_oids = expected_oids
        elif isinstance(expected_oids, _SealedRangeCommits):
            if history_index is None or receipt_coverage != "commits":
                raise ValueError("indexed commit selection requires compact coverage")
            self.expected_oids = expected_oids
        else:
            self.expected_oids = tuple(expected_oids)
        self._receipt_coverage = receipt_coverage
        self._history_index = history_index
        self._events = {event: [] for event in CoverageEvent} if history_index is None else None
        self._observer = observer
        self._fault_port = fault_port
        self._allow_empty = allow_empty

    @property
    def compact_native_receipt(self) -> bool:
        return self._history_index is not None and self._receipt_coverage == "objects"

    def record(self, event: CoverageEvent, oid: str) -> None:
        rows = ((event, oid),) if self._fault_port is None else self._fault_port.transform(event, oid)
        for observed_event, observed_oid in rows:
            if self._history_index is None:
                self._events[observed_event].append(observed_oid)
            else:
                self._history_index.record_coverage(observed_event, observed_oid)
            if self._observer is not None:
                self._observer(observed_event, observed_oid)

    def proof(self) -> CoverageProof | _ReceiptCoverage | Refusal:
        if self._receipt_coverage and self._history_index is not None:
            return self._history_index.seal_receipt_coverage(
                self.expected_oids, commits=self._receipt_coverage == "commits",
            )

        def events(stage: CoverageEvent) -> Iterable[str]:
            if self._history_index is None:
                return self._events[stage]
            return self._history_index.coverage_events(stage)

        return _build_coverage_proof(
            self.expected_oids, events(CoverageEvent.REQUESTED),
            events(CoverageEvent.ACQUIRED), events(CoverageEvent.SCANNED),
            allow_empty=self._allow_empty,
        )


class ReaderState(str, Enum):
    CREATED = "created"
    ACTIVE = "active"
    FINALIZING = "finalizing"
    REAP_PENDING = "reap-pending"
    REAPED = "reaped"
    SPAWN_FAILED = "spawn-failed"


@dataclass(frozen=True)
class CoverageFaultPort:
    """Test-only event transformer; production composition never supplies one."""

    transform_event: Callable[[CoverageEvent, str], Iterable[tuple[CoverageEvent, str]]]

    def transform(self, event: CoverageEvent, oid: str) -> tuple[tuple[CoverageEvent, str], ...]:
        return tuple(self.transform_event(event, oid))


@dataclass(frozen=True)
class TransportObservation:
    ownership: str
    terminal_fact: str
    observed: bool
    failure_phase: str | None
    observed_at_monotonic_tick: float


@dataclass(frozen=True)
class ChildObservation:
    identity: str
    return_code: int | None
    terminal_observed: bool
    observed_at_monotonic_tick: float


@dataclass(frozen=True)
class FinalizerObservation:
    task_identity: str
    completion_observed: bool
    cancelled: bool
    exception_observed: bool
    observed_at_monotonic_tick: float


@dataclass(frozen=True)
class ReaderReapCertificate:
    session_id: str
    attempts_used: int
    owned_child_identity: str
    owned_finalizer_identity: str
    child: ChildObservation
    stdin: TransportObservation
    stdout: TransportObservation
    finalizer: FinalizerObservation
    cleanup_errors: tuple[str, ...]
    verified_at_monotonic_tick: float
    terminal_state: ReaderState

    @property
    def returncode(self) -> int | None:
        return self.child.return_code

    @property
    def complete(self) -> bool:
        participant_ticks = (
            self.child.observed_at_monotonic_tick,
            self.stdin.observed_at_monotonic_tick,
            self.stdout.observed_at_monotonic_tick,
            self.finalizer.observed_at_monotonic_tick,
        )
        return (
            self.terminal_state is ReaderState.REAPED
            and 1 <= self.attempts_used <= OBJECT_REAP_MAX_ATTEMPTS
            and self.child.identity == self.owned_child_identity
            and self.child.return_code is not None
            and self.child.terminal_observed
            and self.stdin.ownership == "owned"
            and self.stdin.terminal_fact == "input-closed"
            and self.stdin.observed
            and self.stdout.ownership == "owned"
            and self.stdout.terminal_fact == "output-eof"
            and self.stdout.observed
            and self.finalizer.task_identity == self.owned_finalizer_identity
            and self.finalizer.completion_observed
            and not self.finalizer.cancelled
            and not self.finalizer.exception_observed
            and not self.cleanup_errors
            and self.verified_at_monotonic_tick > max(participant_ticks)
        )


ReapCertificate = ReaderReapCertificate


@dataclass(frozen=True)
class DecodedMessage:
    text: str


@dataclass(frozen=True)
class CommitRecord:
    root_tree: str
    parents: tuple[str, ...]
    message: DecodedMessage


@dataclass(frozen=True)
class TreeEntry:
    kind: str
    name: bytes
    oid: str
    mode: str = ""


@dataclass(frozen=True)
class RangeReceiptV3:
    commits: int
    commit_set: str
    objects: int
    object_set: str
    blobs: int
    blob_set: str
    blob_bytes: int
    text: int
    binary: int
    subjects: int
    subject_set: str
    paths: int
    path_set: str
    remote: str
    destination: str
    source: str
    tip: str


@dataclass(frozen=True)
class _SealedRows:
    count: int
    digest: str

    def __len__(self) -> int:
        return self.count


@dataclass(frozen=True)
class _SealedRangeCommits(_SealedRows):
    order: str


@dataclass(frozen=True)
class _SealedOids(_SealedRows):
    singleton: str | None


@dataclass(frozen=True)
class HistoryProof:
    commit_ids: tuple[str, ...] | _SealedRows
    object_ids: tuple[str, ...] | _SealedOids
    blob_ids: tuple[str, ...] | _SealedOids
    blob_bytes: int
    text_blobs: int
    binary_blobs: int
    subjects: _SealedRows | tuple[tuple[str, bytes, str], ...]
    paths: _SealedRows | tuple[tuple[str, bytes], ...]
    commit_set: str
    object_set: str
    blob_set: str
    subject_set: str
    path_set: str
    tag_ids: tuple[str, ...] | _SealedOids = ()
    direct_tag_commit: str | None = None


@dataclass(frozen=True)
class ScanOutcome:
    kind: str
    mode: str
    file_count: int = 0
    findings: tuple[Finding, ...] = ()
    refusal: Refusal | None = None
    selection: RangeSelection | None = None
    coverage: CoverageProof | _ReceiptCoverage | None = None
    reap_certificate: ReaderReapCertificate | None = None
    history: HistoryProof | None = None
    review: "ReviewedEvidence | None" = None
    native_selection: NativePushSelection | None = None


@dataclass(frozen=True)
class ReviewedEvidence:
    snapshot_id: str
    used_decisions: tuple[tuple[str, str], ...]
    applied: int
    applied_set: str
    used_token: str


def _run_git(
    args: list[str],
    *,
    text: bool = False,
    timeout: float | None = None,
    owned: bool = False,
) -> subprocess.CompletedProcess:
    if owned:
        return _run_owned_process(
            [_GIT_EXECUTABLE, *args], text=text, timeout=timeout
        )
    return subprocess.run(
        [_GIT_EXECUTABLE, *args],
        capture_output=True,
        text=text,
        encoding="utf-8" if text else None,
        errors="replace" if text else None,
        timeout=timeout,
    )


def _windows_job_argv(argv: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    executable = shutil.which(argv[0])
    if executable is None or not os.path.isabs(executable):
        raise OSError("owned executable is unavailable")
    return (executable, *argv[1:])


# A failed close cannot be retried safely. The scanner CLI retains the exact
# owners until exit, independently of its error conversion paths.
_WINDOWS_PENDING_LAUNCH_OWNERS: list[object] = []


def _launch_windows_scanner_job(**kwargs):
    try:
        return WindowsJobOwnerV1.launch(**kwargs)
    except BaseException as exc:
        pending = getattr(exc, "windows_job_pending_owner", None)
        if pending is not None:
            _WINDOWS_PENDING_LAUNCH_OWNERS.append(pending)
        raise


def _run_windows_owned_process(
    argv: list[str], *, text: bool, timeout: float | None,
    env: dict[str, str] | None,
) -> subprocess.CompletedProcess:
    if timeout is None or timeout < 0:
        raise ValueError("Windows owned process requires a finite timeout")
    resolved = _windows_job_argv(argv)
    job = _launch_windows_scanner_job(
        executable=resolved[0], argv=resolved, cwd=os.getcwd(),
        environment=env, stdin="null", stdout="pipe", stderr="pipe",
        coordinator=_WINDOWS_JOB_COORDINATOR,
    )
    streams: list[object] = []
    workers: list[threading.Thread] = []
    chunks: dict[str, list[bytes]] = {"stdout": [], "stderr": []}
    read_errors: list[BaseException] = []
    settled = False
    cleanup_deadline: float | None = None
    primary: BaseException | None = None
    try:
        for name in ("stdout", "stderr"):
            fd = getattr(job, f"take_{name}_fd")()
            if fd is None:
                raise RuntimeError("owned Job output pipe unavailable")
            stream = None
            try:
                stream = os.fdopen(fd, "rb", buffering=0)
                streams.append(stream)
            except BaseException:
                if stream is None:
                    os.close(fd)
                else:
                    stream.close()
                raise

            def drain(source=stream, target=name):
                try:
                    while data := source.read(_READ_CHUNK_BYTES):
                        chunks[target].append(data)
                except BaseException as exc:
                    read_errors.append(exc)

            worker = threading.Thread(target=drain, name=f"publication-{name}")
            worker.start()
            workers.append(worker)
        deadline = time.monotonic() + timeout
        exit_code = job.wait(deadline)
        expired = exit_code is None
        cleanup_deadline = time.monotonic() + _PROCESS_TREE_CLEANUP_SECONDS
        closure = job.settle(cleanup_deadline, terminate=True)
        settled = True
        for worker in workers:
            worker.join(max(0.0, cleanup_deadline - time.monotonic()))
        if not closure.complete or any(worker.is_alive() for worker in workers) or read_errors:
            raise RuntimeError("owned Job did not settle")
        stdout = b"".join(chunks["stdout"])
        stderr = b"".join(chunks["stderr"])
        if text:
            stdout = stdout.decode("utf-8", "replace")
            stderr = stderr.decode("utf-8", "replace")
        if expired:
            raise subprocess.TimeoutExpired(argv, timeout, output=stdout, stderr=stderr)
        return subprocess.CompletedProcess(argv, exit_code, stdout, stderr)
    except BaseException as exc:
        primary = exc
        raise
    finally:
        if cleanup_deadline is None:
            cleanup_deadline = time.monotonic() + _PROCESS_TREE_CLEANUP_SECONDS
        cleanup_failed = False
        if not settled:
            try:
                cleanup_failed = not job.settle(cleanup_deadline, terminate=True).complete
            except Exception:
                cleanup_failed = True
        # An incomplete Job or one failed close cannot skip the other owners.
        for stream in streams:
            try:
                stream.close()
            except Exception:
                cleanup_failed = True
        for worker in workers:
            try:
                worker.join(max(0.0, cleanup_deadline - time.monotonic()))
                if worker.is_alive():
                    cleanup_failed = True
            except Exception:
                cleanup_failed = True
        if cleanup_failed:
            if primary is None:
                raise RuntimeError("owned Job cleanup incomplete")
            primary.add_note("owned Job cleanup incomplete")


def _run_owned_process(
    argv: list[str],
    *,
    text: bool = False,
    timeout: float | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    """Run a bounded process and settle its whole owned tree on timeout."""
    if os.name == "nt":
        return _run_windows_owned_process(argv, text=text, timeout=timeout, env=env)
    process_group_owner: PosixProcessGroupOwnerV1 | None = None
    try:
        process_group_owner = PosixProcessGroupOwnerV1.acquire()
        process_kwargs = process_group_owner.popen_kwargs
        process = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=text,
            encoding="utf-8" if text else None,
            errors="replace" if text else None,
            env=env,
            **process_kwargs,
        )
        process_group_owner.bind_process_group(process.pid)
    except BaseException:
        if process_group_owner is not None:
            try:
                process_group_owner.close()
            except PosixProcessGroupError:
                pass
        raise
    expired: subprocess.TimeoutExpired | None = None
    pending_error: BaseException | None = None
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        expired = exc
        stdout, stderr = None, None
    except BaseException as exc:
        pending_error = exc
        stdout, stderr = None, None
    cleanup_deadline = time.monotonic() + _PROCESS_TREE_CLEANUP_SECONDS
    try:
        closure = process_group_owner.settle(
            _PROCESS_TREE_CLEANUP_SECONDS,
            direct_process=process,
        )
        group_settled = closure.complete
    except PosixProcessGroupError:
        group_settled = False
    if group_settled:
        try:
            remaining = max(0.0, cleanup_deadline - time.monotonic())
            stdout, stderr = process.communicate(timeout=remaining)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            group_settled = False
    if not group_settled:
        raise RuntimeError("owned process group did not settle")
    if pending_error is not None:
        raise pending_error
    if expired is not None:
        raise subprocess.TimeoutExpired(
            expired.cmd, expired.timeout, output=stdout, stderr=stderr
        ) from None
    return subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)


def _range_git_argv(*args: str) -> tuple[str, ...]:
    """Build a replacement-disabled Git command for pushed-object inspection."""
    return (_GIT_EXECUTABLE, "--no-replace-objects", *args)


def _run_range_git(
    args: list[str], *, text: bool = False, timeout: float | None = None
) -> subprocess.CompletedProcess:
    return _run_git(
        ["--no-replace-objects", *args],
        text=text,
        timeout=timeout,
        owned=True,
    )


async def _await_owned_task(task):
    """Keep ownership until the task settles, retaining the first cancellation."""
    cancelled: asyncio.CancelledError | None = None
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError as exc:
            if cancelled is None:
                cancelled = exc
    return task.result(), cancelled


async def _acquire_posix_process_group_owner() -> PosixProcessGroupOwnerV1:
    task = asyncio.create_task(
        asyncio.to_thread(PosixProcessGroupOwnerV1.acquire)
    )
    owner, cancelled = await _await_owned_task(task)
    if cancelled is None:
        return owner
    # Cancelling a to_thread future cannot stop acquisition or close. Keep
    # their results owned even if the caller cancels cleanup again.
    close_task = asyncio.create_task(asyncio.to_thread(owner.close))
    await _await_owned_task(close_task)
    raise cancelled


class _AsyncioDirectProcessObservation:
    """Passive thread-safe observation of asyncio's exclusive direct-child reap."""

    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self._process = process
        self._terminal = threading.Event()
        self._returncode: int | None = None
        self._task = asyncio.create_task(self._observe())

    async def _observe(self) -> int:
        # asyncio owns waitpid. Its Process.wait() can also wait for pipe
        # disconnection, which the process-group owner may need to cause.
        while (returncode := self._process.returncode) is None:
            await asyncio.sleep(0.01)
        self._returncode = returncode
        self._terminal.set()
        return returncode

    @property
    def task(self) -> asyncio.Task[int]:
        return self._task

    def poll(self) -> int | None:
        return self._returncode if self._terminal.is_set() else None

    def wait(self, timeout: float | None = None) -> int:
        if not self._terminal.wait(timeout):
            raise subprocess.TimeoutExpired(("asyncio-direct-child",), timeout)
        assert self._returncode is not None
        return self._returncode


class _WindowsAsyncPipeReader:
    """Bounded thread-to-StreamReader bridge for a native anonymous pipe."""

    def __init__(self, fd: int, loop: asyncio.AbstractEventLoop) -> None:
        self.fd = fd
        self.loop = loop
        self.reader = asyncio.StreamReader(limit=_READ_CHUNK_BYTES)
        self.reader.set_transport(self)
        self._can_read = threading.Event()
        self._can_read.set()
        self._closed = False
        self._fd_closed = False
        self._ack_lock = threading.Lock()
        self._pending_ack: threading.Event | None = None
        self._thread = threading.Thread(target=self._pump, name="publication-pipe-read")
        self._thread.start()

    def pause_reading(self) -> None:
        self._can_read.clear()

    def resume_reading(self) -> None:
        self._can_read.set()

    def _deliver(self, data: bytes | None, error: OSError | None,
                 acknowledged: threading.Event) -> None:
        try:
            if self._closed:
                return
            if error is not None:
                self.reader.set_exception(error)
            elif data:
                self.reader.feed_data(data)
            else:
                self.reader.feed_eof()
        finally:
            acknowledged.set()

    def _pump(self) -> None:
        while not self._closed:
            self._can_read.wait()
            if self._closed:
                break
            try:
                data, error = os.read(self.fd, _READ_CHUNK_BYTES), None
            except OSError as exc:
                data, error = None, exc
            acknowledged = threading.Event()
            with self._ack_lock:
                if self._closed:
                    break
                self._pending_ack = acknowledged
            try:
                self.loop.call_soon_threadsafe(self._deliver, data, error, acknowledged)
            except RuntimeError:
                with self._ack_lock:
                    self._pending_ack = None
                break
            acknowledged.wait()
            with self._ack_lock:
                if self._pending_ack is acknowledged:
                    self._pending_ack = None
            if not data:
                break

    def close(self, deadline: float) -> bool:
        with self._ack_lock:
            self._closed = True
            pending_ack = self._pending_ack
        if pending_ack is not None:
            pending_ack.set()
        self._can_read.set()
        self._thread.join(max(0.0, deadline - time.monotonic()))
        if not self._fd_closed:
            try:
                os.close(self.fd)
            except OSError:
                return False
            self._fd_closed = True
        return not self._thread.is_alive()


class _WindowsAsyncPipeWriter:
    def __init__(self, fd: int) -> None:
        self.fd = fd
        self._pending: bytes | None = None
        self._task: asyncio.Task[None] | None = None
        self._closed = False
        self._fd_closed = False

    def write(self, data: bytes) -> None:
        if self._closed or self._pending is not None or (
            self._task is not None and not self._task.done()
        ):
            raise OSError("owned Job input pipe is unavailable")
        self._pending = bytes(data)

    def _write_all(self, data: bytes) -> None:
        view = memoryview(data)
        while view:
            written = os.write(self.fd, view)
            if written <= 0:
                raise OSError("owned Job input pipe short write")
            view = view[written:]

    async def drain(self) -> None:
        if self._pending is not None:
            data, self._pending = self._pending, None
            self._task = asyncio.create_task(asyncio.to_thread(self._write_all, data))
        if self._task is not None:
            await asyncio.shield(self._task)

    def close(self) -> None:
        self._closed = True
        self._pending = None

    def is_closing(self) -> bool:
        return self._closed

    async def wait_closed(self) -> None:
        try:
            if self._task is not None:
                await asyncio.shield(self._task)
        finally:
            if not self._fd_closed and (
                self._task is None or self._task.done()
            ):
                os.close(self.fd)
                self._fd_closed = True


class _WindowsOwnedAsyncProcess:
    """Async byte-pipe view of one creation-time Job-owned process."""

    def __init__(self, job, bridges: list[_WindowsAsyncPipeReader],
                 stdin, stdout, stderr) -> None:
        self.job = job
        self.pid = job.pid
        self.stdin = stdin
        self.stdout = stdout
        self.stderr = stderr
        self._bridges = bridges

    @property
    def returncode(self) -> int | None:
        return self.job.poll()

    async def wait(self) -> int:
        while True:
            code = self.job.poll()
            if code is not None:
                return code
            await asyncio.sleep(0.01)

    def terminate(self) -> None:
        if not self.job.terminate_job():
            raise WindowsJobError("WJOB-JOB-TERMINATE", "settlement")

    def kill(self) -> None:
        self.terminate()

    async def close_io(self, deadline: float | None = None) -> bool:
        if deadline is None:
            deadline = time.monotonic() + _PROCESS_TREE_CLEANUP_SECONDS
        closed = True
        if self.stdin is not None:
            self.stdin.close()
            try:
                await asyncio.wait_for(
                    self.stdin.wait_closed(),
                    timeout=max(0.001, deadline - time.monotonic()),
                )
            except (OSError, asyncio.TimeoutError):
                closed = False
        for bridge in self._bridges:
            if not bridge.close(deadline):
                closed = False
        return closed


async def _create_windows_owned_async_process(argv: tuple[str, ...], **kwargs):
    resolved = _windows_job_argv(argv)
    modes = {}
    for name in ("stdin", "stdout", "stderr"):
        value = kwargs.get(name, asyncio.subprocess.DEVNULL)
        if value == asyncio.subprocess.PIPE:
            modes[name] = "pipe"
        elif value == asyncio.subprocess.DEVNULL:
            modes[name] = "null"
        else:
            raise ValueError("unsupported owned Job stream policy")
    job = _launch_windows_scanner_job(
        executable=resolved[0], argv=resolved, cwd=kwargs.get("cwd", os.getcwd()),
        environment=kwargs.get("env"), coordinator=_WINDOWS_JOB_COORDINATOR,
        **modes,
    )
    loop = asyncio.get_running_loop()
    bridges: list[_WindowsAsyncPipeReader] = []
    pending_bridge: _WindowsAsyncPipeReader | None = None
    stdin = stdout = stderr = None
    try:
        for name in ("stdout", "stderr"):
            if modes[name] == "null":
                continue
            fd = getattr(job, f"take_{name}_fd")()
            if fd is None:
                raise RuntimeError("owned Job output pipe unavailable")
            try:
                bridge = _WindowsAsyncPipeReader(fd, loop)
            except BaseException:
                os.close(fd)
                raise
            pending_bridge = bridge
            bridges.append(bridge)
            pending_bridge = None
            if name == "stdout":
                stdout = bridge.reader
            else:
                stderr = bridge.reader
        if modes["stdin"] == "pipe":
            fd = job.take_stdin_fd()
            if fd is None:
                raise RuntimeError("owned Job input pipe unavailable")
            try:
                stdin = _WindowsAsyncPipeWriter(fd)
            except BaseException:
                os.close(fd)
                raise
        return _WindowsOwnedAsyncProcess(job, bridges, stdin, stdout, stderr)
    except BaseException:
        job.close()
        if stdin is not None:
            stdin.close()
            await stdin.wait_closed()
        if pending_bridge is not None:
            pending_bridge.close(time.monotonic() + _PROCESS_TREE_CLEANUP_SECONDS)
        for bridge in bridges:
            bridge.close(time.monotonic() + _PROCESS_TREE_CLEANUP_SECONDS)
        raise


async def _create_owned_async_process(
    argv: tuple[str, ...],
    **kwargs,
) -> tuple[
    asyncio.subprocess.Process | _WindowsOwnedAsyncProcess,
    PosixProcessGroupOwnerV1 | None,
    _AsyncioDirectProcessObservation | None,
]:
    if os.name == "nt":
        process = await _create_windows_owned_async_process(argv, **kwargs)
        return process, None, None
    process_group_owner: PosixProcessGroupOwnerV1 | None = None
    direct_observation: _AsyncioDirectProcessObservation | None = None
    process_group_owner = await _acquire_posix_process_group_owner()
    process_kwargs = process_group_owner.popen_kwargs
    try:
        creation = asyncio.create_task(asyncio.create_subprocess_exec(
            *argv, **kwargs, **process_kwargs
        ))
        process, cancelled = await _await_owned_task(creation)
        process_group_owner.bind_process_group(process.pid)
        direct_observation = _AsyncioDirectProcessObservation(process)
    except BaseException:
        if process_group_owner is not None:
            try:
                close_task = asyncio.create_task(asyncio.to_thread(process_group_owner.close))
                await _await_owned_task(close_task)
            except PosixProcessGroupError:
                pass
        raise
    if cancelled is not None:
        settled, _ = await _await_owned_task(asyncio.create_task(_settle_owned_async_process(
            process, process_group_owner, direct_observation,
            drain_readers=(process.stdout, process.stderr),
        )))
        if not settled:
            raise RuntimeError("cancelled subprocess creation did not settle")
        raise cancelled
    return process, process_group_owner, direct_observation


@asynccontextmanager
async def _owned_matcher_exchange(verified_argv: tuple[str] | tuple[str, str], wire_factory, rules, deadline):
    """Use the same process and pipe owner as Git selection and acquisition."""
    process, owner, observation = await _create_owned_async_process(
        verified_argv,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        if process.stdin is None or process.stdout is None:
            raise ValueError("matcher pipes unavailable")
        exchange = wire_factory(process.stdout, process.stdin, rules)
        yield exchange
        process.stdin.close()
        finish_by = _deadline_snapshot(deadline, asyncio.get_running_loop().time)
        async with asyncio.timeout_at(finish_by):
            await process.stdin.wait_closed()
            if not await exchange.eof(finish_by):
                raise ValueError("unexpected matcher output after last batch")
            if await _wait_owned_async_direct(
                process, observation, max(0.0, finish_by - asyncio.get_running_loop().time()),
            ) != 0:
                raise ValueError("matcher did not exit successfully")
    finally:
        if not await _settle_owned_async_process(process, owner, observation):
            raise ValueError("matcher process did not settle")


async def _drain_owned_async_reader(
    reader: asyncio.StreamReader | None,
    deadline: float,
) -> bool:
    if reader is None:
        return True
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            chunk = await asyncio.wait_for(
                reader.read(_READ_CHUNK_BYTES), timeout=remaining
            )
            if not chunk:
                return True
    except (asyncio.TimeoutError, OSError, ValueError):
        return False


async def _wait_owned_async_direct(
    process: asyncio.subprocess.Process,
    direct_observation: _AsyncioDirectProcessObservation | None,
    timeout: float,
) -> int:
    if os.name == "nt":
        return await asyncio.wait_for(process.wait(), timeout=timeout)
    if direct_observation is None:
        raise RuntimeError("POSIX direct-process observation is unavailable")
    return await asyncio.wait_for(
        asyncio.shield(direct_observation.task), timeout=timeout
    )


async def _settle_owned_async_process(
    process: asyncio.subprocess.Process | _WindowsOwnedAsyncProcess,
    process_group_owner: PosixProcessGroupOwnerV1 | None,
    direct_observation: _AsyncioDirectProcessObservation | None,
    timeout_seconds: float = _PROCESS_TREE_CLEANUP_SECONDS,
    *,
    drain_readers: tuple[asyncio.StreamReader | None, ...] = (),
    close_io: bool = True,
) -> bool:
    cleanup_deadline = time.monotonic() + timeout_seconds
    if os.name == "nt":
        if not isinstance(process, _WindowsOwnedAsyncProcess):
            return False
        try:
            closure = process.job.settle(cleanup_deadline, terminate=True)
        except WindowsJobError:
            process.job.close()
            closure = None

        async def finish_io() -> bool:
            drained = True
            try:
                for reader in drain_readers:
                    if not await _drain_owned_async_reader(reader, cleanup_deadline):
                        drained = False
            finally:
                io_closed = await process.close_io(cleanup_deadline) if close_io else True
            return bool(
                closure is not None and closure.complete
                and closure.direct_exit_code == process.returncode
                and drained and io_closed
            )

        finish_task = asyncio.create_task(finish_io())
        try:
            complete, cancelled = await _await_owned_task(finish_task)
        except asyncio.CancelledError:
            if finish_task.cancelled():
                return False
            raise
        if cancelled is not None:
            raise cancelled
        return complete

    if process_group_owner is None or direct_observation is None:
        return False
    remaining = max(0.000001, cleanup_deadline - time.monotonic())

    async def finish_posix() -> bool:
        try:
            closure = await asyncio.to_thread(
                process_group_owner.settle,
                remaining,
                direct_process=direct_observation,
            )
        except PosixProcessGroupError:
            return False
        drained = True
        for reader in drain_readers:
            if not await _drain_owned_async_reader(reader, cleanup_deadline):
                drained = False
        observed_returncode = direct_observation.poll()
        return (
            closure.complete
            and closure.lock_released
            and observed_returncode is not None
            and process.returncode == observed_returncode
            and direct_observation.task.done()
            and drained
        )

    complete, cancelled = await _await_owned_task(asyncio.create_task(finish_posix()))
    if cancelled is not None:
        raise cancelled
    return complete


def _repo_root() -> Path:
    proc = _run_git(["rev-parse", "--show-toplevel"], text=True)
    if proc.returncode:
        raise RuntimeError("not inside a git repository")
    return Path(proc.stdout.strip())


def _manual_path_finder(script: Path):
    """Compose the canonical classifier for direct diagnostic invocation only.

    The authoritative gate child injects the already-captured callable and never
    reaches this filesystem path.
    """
    module_path = script.parent.parent / "hooks" / "check-machine-local-path.py"
    namespace = {"__name__": "_publication_path_owner", "__file__": str(module_path)}
    try:
        source = module_path.read_bytes()
        exec(compile(source, str(module_path), "exec"), namespace)
        finder = namespace["find_machine_paths"]
    except (OSError, KeyError, TypeError, SyntaxError) as exc:
        raise RuntimeError("cannot compose path owner") from exc
    if not callable(finder):
        raise RuntimeError("cannot compose path owner")
    finder._review_occurrences = namespace.get("find_machine_path_occurrences")
    finder._review_source_sha256 = hashlib.sha256(source).hexdigest()
    return finder


def _path_finder(script: Path):
    injected = globals().get("__injected_find_machine_paths__")
    return injected if callable(injected) else _manual_path_finder(script)


def _intentional_scanner_line(line: str) -> bool:
    stripped = line.strip()
    return (
        not stripped
        or stripped.startswith("#")
        or _SCANNER_REGEX_CATALOG_LINE.fullmatch(stripped) is not None
    )


def _safe_locator(path: str, subject_kind: str) -> str:
    value = Path(path).name if subject_kind == "path-blob" else path
    return "".join(
        char if 32 <= ord(char) < 127 else f"\\x{ord(char):02x}"
        for char in value.replace("\\", "/")
    )


@dataclass(frozen=True)
class _TextObservation:
    line: str
    line_number: int
    line_start: int
    family: str | None
    leaf_index: int
    pattern: re.Pattern[str]
    match: re.Match[str]

    @property
    def diagnostic_class(self) -> str:
        return (
            f"simple-{self.leaf_index + 1}"
            if self.family is None else f"value-{self.family}"
        )


_TEXT_LINE_FRAME_CHARS = 256 * 1024


def _text_lines(text: str) -> Iterator[tuple[int, int, str]]:
    """Yield complete logical lines with their original character coordinates."""
    size = len(text)
    frame_start = line_start = 0
    number = 1
    while frame_start < size:
        # Bound only the temporary splitlines list, not the logical line width.
        frame_end = min(frame_start + _TEXT_LINE_FRAME_CHARS, size)
        if frame_end < size and text.startswith("\r\n", frame_end - 1):
            frame_end += 1
        segment_start = frame_start
        for line in text[frame_start:frame_end].splitlines():
            line_end = segment_start + len(line)
            if line_end == frame_end:
                # The last fragment has no terminator. Keep its original offset
                # rather than retaining or joining fragments of a long line.
                del line
                break
            if line_start != segment_start:
                line = text[line_start:line_end]
            yield number, line_start, line
            number += 1
            separator_width = 2 if text.startswith("\r\n", line_end) else 1
            segment_start = line_start = line_end + separator_width
        frame_start = frame_end
    if line_start < size:
        yield number, line_start, text[line_start:]


def _select_text_rows(rows, path: str, subject_kind: str):
    source_path = path.replace("\\", "/")
    scanner = _is_source_text_subject(subject_kind) and (
        source_path in _SCANNER_EXEMPT_PATHS
        or (subject_kind in {"history-blob", "git-object-blob"}
            and source_path in _HISTORICAL_SCANNER_SOURCE_PATHS)
    )
    for row in rows:
        if not scanner or not _intentional_scanner_line(row[-1]):
            yield row


def _selected_text_lines(text: str, path: str, subject_kind: str) -> Iterator[tuple[int, int, str]]:
    return _select_text_rows(_text_lines(text), path, subject_kind)


_TEXT_LINE_ENDINGS = "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029"


class _BoundedTextRefusal(ValueError):
    """A bounded text consumer did not complete its original-record framing."""


def _staged_text_records(chunks, errors, *, max_record_bytes=None, max_records=None,
                         validate_decoded=None):
    """Yield one complete original logical line at a time, never detector slices.

    Character offsets follow Python's decoded text. Byte offsets exist only
    after a strict UTF-8 decode; replacement text cannot witness raw authority.
    Optional bounds refuse a whole record, rather than matching a partial line.
    Existing history consumers retain their ordinary unbounded framing defaults.
    """
    if max_record_bytes is not None and errors != "strict":
        raise _BoundedTextRefusal("strict-record-bytes-required")
    decoder = codecs.getincrementaldecoder("utf-8")(errors)

    def decoded():
        for chunk in chunks:
            text = decoder.decode(chunk)
            if validate_decoded is not None:
                validate_decoded(text)
            yield text
        text = decoder.decode(b"", final=True)
        if validate_decoded is not None:
            validate_decoded(text)
        yield text

    number, start_char = 1, 0
    start_byte = 0 if errors == "strict" else None
    parts = []
    line_chars = line_bytes = 0
    trailing_cr = False
    for text in decoded():
        if not text:
            continue
        if trailing_cr and text.startswith("\n"):
            text = text[1:]
            start_char += 1
            if start_byte is not None:
                start_byte += 1
        trailing_cr = text.endswith("\r")
        for frame in text.splitlines(keepends=True):
            width = 2 if frame.endswith("\r\n") else int(frame[-1] in _TEXT_LINE_ENDINGS)
            body = frame[:-width] if width else frame
            if body:
                if start_byte is not None:
                    line_bytes += len(body.encode("utf-8"))
                    if max_record_bytes is not None and line_bytes > max_record_bytes:
                        raise _BoundedTextRefusal("record-byte-limit")
                parts.append(body)
                line_chars += len(body)
            if width:
                if max_records is not None and number > max_records:
                    raise _BoundedTextRefusal("record-count-limit")
                yield number, start_char, start_byte, "".join(parts)
                number += 1
                start_char += line_chars + width
                if start_byte is not None:
                    start_byte += line_bytes + len(frame[-width:].encode("utf-8"))
                line_chars = line_bytes = 0
                parts.clear()
    if parts:
        if max_records is not None and number > max_records:
            raise _BoundedTextRefusal("record-count-limit")
        yield number, start_char, start_byte, "".join(parts)


def _staged_binary_runs(chunks):
    """Preserve bytes.splitlines and whole printable-run framing."""
    number = 1
    parts = []
    trailing_cr = False
    for chunk in chunks:
        if not chunk:
            continue
        if trailing_cr and chunk.startswith(b"\n"):
            chunk = chunk[1:]
        trailing_cr = chunk.endswith(b"\r")
        end = 0
        # A gap breaks the printable subject. Only its physical separators
        # advance the binary line number, including CRLF across read blocks.
        for piece in _BINARY_ASCII_RUN.finditer(chunk):
            if piece.start() > end:
                if parts:
                    yield number, b"".join(parts).decode("ascii")
                    parts.clear()
                gap = chunk[end:piece.start()]
                number += gap.count(b"\r") + gap.count(b"\n") - gap.count(b"\r\n")
            parts.append(piece[0])
            end = piece.end()
        if end < len(chunk):
            if parts:
                yield number, b"".join(parts).decode("ascii")
                parts.clear()
            gap = chunk[end:]
            number += gap.count(b"\r") + gap.count(b"\n") - gap.count(b"\r\n")
    if parts:
        yield number, b"".join(parts).decode("ascii")


@dataclass(frozen=True, slots=True)
class _StagedHistoryBlob:
    """Verified, read-only blob source, borrowed only by this path classifier."""
    stage: object
    deadline: float | _ScanInactivity

    def __len__(self):
        return self.stage.size

    def _check_deadline(self):
        if _time_left(self.deadline, asyncio.get_running_loop().time) <= 0:
            raise TimeoutError("staged-blob-analysis")

    def chunks(self):
        total = 0
        with self.stage.open_view() as view:
            while True:
                self._check_deadline()
                chunk = view.read(_READ_CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > len(self):
                    raise _HistoryProcessRefusal(_refusal("PS-MSG-COVERAGE", "staged-blob-size"))
                yield chunk
        if total != len(self):
            raise _HistoryProcessRefusal(_refusal("PS-MSG-COVERAGE", "staged-blob-size"))

    def text_records(self, errors):
        with closing(self.chunks()) as chunks:
            yield from _staged_text_records(chunks, errors)

    def binary_runs(self):
        with closing(self.chunks()) as chunks:
            yield from _staged_binary_runs(chunks)

    def region(self, start: int, end: int):
        # Bounds are checked by the shared _byte_region owner.
        if start == 0 and end == len(self):
            return self.stage.content_sha256.hex()
        digest = hashlib.sha256()
        with self.stage.open_view() as view:
            view.seek(start)
            while start < end:
                self._check_deadline()
                chunk = view.read(min(end - start, _READ_CHUNK_BYTES))
                if not chunk:
                    raise _HistoryProcessRefusal(_refusal("PS-MSG-COVERAGE", "staged-blob-size"))
                digest.update(chunk)
                start += len(chunk)
        return digest.hexdigest()


def _blob_text_lines(raw, path, subject_kind, *, errors="replace"):
    if isinstance(raw, _StagedHistoryBlob):
        records = _select_text_rows(raw.text_records(errors), path, subject_kind)
        return ((number, offset, line) for number, offset, _byte, line in records)
    return _selected_text_lines(raw.decode("utf-8", errors), path, subject_kind)


def _matching_starts(pattern: re.Pattern[str], line: str) -> Iterator[re.Match[str]]:
    position = 0
    while position <= len(line):
        match = pattern.search(line, position)
        if match is None:
            return
        if match.end() <= match.start():
            raise RuntimeError("review-evaluation-zero-width")
        yield match
        position = match.start() + 1


def _line_observations(
    line: str,
    line_number: int,
    line_start: int,
    subject_kind: str,
    *,
    binary: bool = False,
    raw_matches: Iterable[tuple[int, re.Match[str]]] | None = None,
) -> Iterator[_TextObservation]:
    if raw_matches is None:
        raw_matches = _python_rule_matches(line, binary=binary)
    simple_count = len(_SIMPLE_RULES)
    for key, match in raw_matches:
        if key < simple_count:
            _, pattern = _SIMPLE_RULES[key]
            yield _TextObservation(line, line_number, line_start, None, key, pattern, match)
            continue
        index = key - simple_count
        family, pattern = _VALUE_RULES[index]
        # Callable syntax is meaningful in blob text. Retain the legacy
        # commit-message contract without granting it to new metadata.
        if (_is_source_text_subject(subject_kind) or subject_kind == "commit-message") and _is_callable_rhs(line, match):
            continue
        if binary:
            if _is_public_key_token_match(line, family, match):
                continue
        elif _is_annotated_public_token_match(line, family, match, subject_kind):
            continue
        yield _TextObservation(line, line_number, line_start, family, index, pattern, match)


def _python_rule_matches(line: str, *, binary: bool) -> Iterator[tuple[int, re.Match[str]]]:
    for index, (binary_rule, pattern) in enumerate(_SIMPLE_RULES):
        if not binary or binary_rule:
            for match in _matching_starts(pattern, line):
                yield index, match
    for index, (_, pattern) in enumerate(_VALUE_RULES, len(_SIMPLE_RULES)):
        for match in _matching_starts(pattern, line):
            yield index, match


def _assignment_coordinates(observation: _TextObservation) -> tuple[int, ...] | None:
    """Reconstruct only the actual regex assignment, without parsing a language."""
    match, line = observation.match, observation.line
    if observation.family is None:
        return None
    rhs_start, rhs_end = match.span("rhs_value")
    separator_end = rhs_start
    while separator_end > match.start() and line[separator_end - 1].isspace():
        separator_end -= 1
    separator_start = separator_end - 1
    if separator_start < match.start() or line[separator_start] not in {":", "="}:
        return None
    identifier_end = separator_start
    while identifier_end > match.start() and line[identifier_end - 1].isspace():
        identifier_end -= 1
    prefix = _identifier_prefix_match(line[:match.start()])
    identifier_start = prefix.start() if prefix is not None else match.start()
    if identifier_end <= identifier_start:
        return None
    return identifier_start, identifier_end, separator_start, separator_end, rhs_start, rhs_end


def _observation_key(observation: _TextObservation) -> tuple:
    assignment = _assignment_coordinates(observation)
    if observation.family is None:
        return ("simple", observation.leaf_index, observation.match.span())
    if assignment is not None:
        return ("value", observation.family, assignment)
    # An unproved assignment must remain an independent unresolved observation.
    return ("unproved", observation.leaf_index, observation.match.span())


def _build_detector_catalog(digest: Callable[[str, object], str]) -> tuple[tuple[dict, ...], dict]:
    definitions: list[dict] = []
    leaf_lookup: dict[tuple[str, int], tuple[dict, str]] = {}
    for index, (_binary, pattern) in enumerate(_SIMPLE_RULES):
        leaf = {"pattern": pattern.pattern, "flags": pattern.flags}
        leaf_id = "simple-" + digest("orchestrarium.publication-review.detector-leaf.v1", leaf)
        definition = {
            "schemaVersion": 1, "ruleId": leaf_id,
            "normalFormId": "nf-simple-match-v1", "domain": "blob-text-v1",
            "engine": "python-re-matching-starts-v1", "coordinate": "utf8-original-bytes-v1",
            "equivalence": "exact-match-v1", "leaves": [{"leafId": leaf_id, **leaf}],
            "exclusions": ["scanner-self-v1"],
        }
        detector = {"ruleId": leaf_id, "meaningSha256": digest("orchestrarium.publication-review.detector.v1", definition)}
        definitions.append(definition)
        leaf_lookup[("simple", index)] = (detector, leaf_id)
    for family in sorted({family for family, _pattern in _VALUE_RULES}):
        leaves: list[dict] = []
        indices: list[tuple[int, str]] = []
        for index, (actual_family, pattern) in enumerate(_VALUE_RULES):
            if actual_family != family:
                continue
            leaf = {"pattern": pattern.pattern, "flags": pattern.flags}
            leaf_id = "leaf-" + digest("orchestrarium.publication-review.detector-leaf.v1", leaf)
            leaves.append({"leafId": leaf_id, **leaf})
            indices.append((index, leaf_id))
        definition = {
            "schemaVersion": 1, "ruleId": f"value-{family}-v1",
            "normalFormId": "nf-value-assignment-v1", "domain": "blob-text-v1",
            "engine": "python-re-matching-starts-v1", "coordinate": "utf8-original-bytes-v1",
            "equivalence": "exact-assignment-v1", "leaves": sorted(leaves, key=lambda row: row["leafId"]),
            "exclusions": ["callable-rhs-v1", "public-token-v1", "scanner-self-v1"],
        }
        detector = {"ruleId": definition["ruleId"], "meaningSha256": digest("orchestrarium.publication-review.detector.v1", definition)}
        definitions.append(definition)
        for index, leaf_id in indices:
            leaf_lookup[("value", index)] = (detector, leaf_id)
    return tuple(sorted(definitions, key=lambda row: row["ruleId"])), leaf_lookup


class _SparseUtf8ByteBoundaries:
    """Original UTF-8 offsets with one byte position per scalar block."""

    _BLOCK = 4096

    def __init__(self, text: str) -> None:
        self._text = text
        self._offsets = [0]
        for start in range(0, len(text), self._BLOCK):
            chunk = text[start:start + self._BLOCK]
            self._offsets.append(self._offsets[-1] + len(chunk.encode("utf-8")))

    def __getitem__(self, index: int) -> int:
        if not 0 <= index <= len(self._text):
            raise IndexError(index)
        block, offset = divmod(index, self._BLOCK)
        if offset == 0:
            return self._offsets[block]
        start = block * self._BLOCK
        return self._offsets[block] + len(self._text[start:index].encode("utf-8"))


def _original_byte_boundaries(raw: bytes) -> tuple[str, tuple[int, ...]]:
    text = raw.decode("utf-8", "strict")
    if text.encode("utf-8", "strict") != raw:
        raise ValueError("review-evaluation-byte-map")
    boundaries = [0]
    for scalar in text:
        boundaries.append(boundaries[-1] + len(scalar.encode("utf-8", "strict")))
    if boundaries[-1] != len(raw):
        raise ValueError("review-evaluation-byte-map")
    return text, tuple(boundaries)


def _byte_region(raw: bytes, start: int, end: int) -> dict:
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(raw):
        raise ValueError("review-evaluation-region")
    digest = raw.region(start, end) if isinstance(raw, _StagedHistoryBlob) else hashlib.sha256(raw[start:end]).hexdigest()
    return {"startByte": start, "endByteExclusive": end, "sha256": digest}


class _CleanLineAnalysis:
    """Exact negative lexical results from only the preceding payload.

    This is not review authority: candidate-bearing lines, byte coordinates,
    machine paths and per-commit authorization are always evaluated normally.
    Retention is bounded by two admitted payloads during a transition, rather
    than by repository history. The captured detector callable and subject kind
    bind reuse; path-specific filtering remains outside this cache.
    """

    def __init__(self):
        self.context = None
        self.lines: set[str] = set()


def _ordered_review_candidates(rows, canonical):
    return tuple(sorted(rows, key=lambda row: (
        row["candidate"]["startByte"] if row["candidate"] is not None else -1,
        row["candidate"]["endByteExclusive"] if row["candidate"] is not None else -1,
        row["detector"]["ruleId"], canonical(row["candidate"]),
    )))

def _review_rows_from_groups(groups, leaves, digest, region_for_line):
    result: list[dict] = []
    for observations in groups:
        first = observations[0]
        detector, _leaf_id = leaves[("simple" if first.family is None else "value", first.leaf_index)]

        region = region_for_line(first.line_start)

        assignment = None
        if first.family is None:
            start, end = first.match.span()
            normal_form = "nf-simple-match-v1"
        else:
            coordinates = _assignment_coordinates(first)
            if coordinates is None:
                # Detection remains visible; no missing witness can be credited.
                result.append({"detector": detector, "candidate": None,
                               "line": first.line_number, "detectorClass": first.diagnostic_class})
                continue
            identifier_start, identifier_end, separator_start, separator_end, start, end = coordinates
            assignment = {"identifier": region(identifier_start, identifier_end),
                          "delimiter": region(separator_start, separator_end), "rhs": region(start, end)}
            normal_form = "nf-value-assignment-v1"
        candidate_region = region(start, end)
        contributors: list[dict] = []
        for observation in observations:
            _detector, leaf_id = leaves[("simple" if observation.family is None else "value", observation.leaf_index)]
            contributor = {"leafId": leaf_id, "fullMatch": region(*observation.match.span())}
            if contributor not in contributors:
                contributors.append(contributor)
        contributors.sort(key=lambda row: (row["leafId"], row["fullMatch"]["startByte"],
                                          row["fullMatch"]["endByteExclusive"], row["fullMatch"]["sha256"]))
        candidate = {"normalFormId": normal_form, **candidate_region,
                     "assignment": assignment, "contributors": contributors}
        candidate["occurrenceSha256"] = digest("orchestrarium.publication-review.occurrence.v1", {"detector": detector, **candidate})
        result.append({"detector": detector, "candidate": candidate,
                       "line": first.line_number, "detectorClass": first.diagnostic_class})
    return result

def _staged_line_region(raw, start_byte, line):
    byte_map = range(len(line) + 1) if line.isascii() else _SparseUtf8ByteBoundaries(line)

    def region(start, end):
        return _byte_region(raw, start_byte + byte_map[start], start_byte + byte_map[end])

    return region


def _analyze_review_candidates(
    raw: bytes,
    path: str,
    *,
    subject_kind: str,
    digest: Callable[[str, object], str],
    canonical: Callable[[object], bytes],
    clean_lines: _CleanLineAnalysis | None = None,
) -> tuple[dict, ...]:
    if isinstance(raw, _StagedHistoryBlob):
        _definitions, leaves = _build_detector_catalog(digest)
        result = []
        with closing(raw.text_records("strict")) as records:
            for number, line_start, start_byte, line in _select_text_rows(records, path, subject_kind):
                groups = {}
                for observation in _line_observations(line, number, line_start, subject_kind):
                    groups.setdefault(_observation_key(observation), []).append(observation)
                if groups:
                    region = _staged_line_region(raw, start_byte, line)
                    result.extend(_review_rows_from_groups(groups.values(), leaves, digest, lambda _: region))
        # Complete strict UTF-8 decoding precedes any application of these candidates.
        return _ordered_review_candidates(result, canonical)
    # Validate UTF-8 before detection, but only allocate byte coordinates when
    # an observation needs a candidate witness. Clean text has no byte regions.
    text = raw.decode("utf-8", "strict")
    _definitions, leaves = _build_detector_catalog(digest)
    groups: dict[tuple, list[_TextObservation]] = {}
    context = (subject_kind, _line_observations)
    previous = clean_lines.lines if clean_lines is not None and clean_lines.context == context else set()
    current: set[str] = set()
    for line_number, line_start, line in _selected_text_lines(text, path, subject_kind):
        if line in previous or line in current:
            current.add(line)
            continue
        observed = False
        for observation in _line_observations(line, line_number, line_start, subject_kind):
            observed = True
            groups.setdefault((line_start, _observation_key(observation)), []).append(observation)
        if not observed:
            current.add(line)
    if clean_lines is not None:
        clean_lines.context, clean_lines.lines = context, current
    if not groups:
        return ()
    _text, boundaries = _original_byte_boundaries(raw)

    def region_for_line(line_start):
        return lambda start, end: _byte_region(raw, boundaries[line_start + start], boundaries[line_start + end])

    return _ordered_review_candidates(
        _review_rows_from_groups(groups.values(), leaves, digest, region_for_line), canonical,
    )


def _project_analyzed_review_candidate(
    raw: bytes, detector: dict, review_region: dict, rows: tuple[dict, ...],
) -> dict:
    if not isinstance(review_region, dict) or set(review_region) != {"startByte", "endByteExclusive", "sha256"}:
        raise ValueError("review-evaluation-region")
    if _byte_region(raw, review_region["startByte"], review_region["endByteExclusive"]) != review_region:
        raise ValueError("review-evaluation-region")
    selected: list[dict] = []
    for row in rows:
        if row["detector"] != detector:
            continue
        candidate = row["candidate"]
        if candidate is None:
            raise ValueError("review-evaluation-unproved")
        intervals = [(item["fullMatch"]["startByte"], item["fullMatch"]["endByteExclusive"])
                     for item in candidate["contributors"]]
        contained = all(review_region["startByte"] <= start < end <= review_region["endByteExclusive"]
                        for start, end in intervals)
        intersects = any(start < review_region["endByteExclusive"] and end > review_region["startByte"]
                         for start, end in intervals)
        if intersects and not contained:
            raise ValueError("review-evaluation-straddling")
        if contained:
            selected.append(candidate)
    if len(selected) != 1:
        raise ValueError("review-evaluation-unique-candidate")
    return selected[0]


def _load_review_policy_module():
    module_name = "_orchestrarium_publication_review_policy_v1"
    injection_names = (
        "__injected_review_policy_module__", "__injected_review_policy_snapshot__",
        "__injected_review_repository_observation__", "__injected_review_execution__",
    )
    present = tuple(name in globals() for name in injection_names)
    if any(present):
        if not all(present):
            raise RuntimeError("review-policy-injection")
        module = globals()[injection_names[0]]
        if (
            globals()[injection_names[3]] != "gate-captured-v1"
            or getattr(module, "__name__", None) != module_name
            or getattr(module, "__file__", None) != "<closure>/publication_review_policy.py"
            or sys.modules.get(module_name) is not module
            or getattr(module, "POLICY_MODULE_CONTRACT_ID", None)
            != "orchestrarium.publication-review-policy.module.v1"
        ):
            raise RuntimeError("review-policy-injection")
        return module
    if str(__file__).startswith("<closure>/"):
        raise RuntimeError("review-policy-injection")
    path = Path(__file__).resolve().with_name("publication_review_policy.py")
    existing = sys.modules.get(module_name)
    if existing is not None:
        if (
            getattr(existing, "__file__", None) != str(path)
            or getattr(existing, "POLICY_MODULE_CONTRACT_ID", None)
            != "orchestrarium.publication-review-policy.module.v1"
        ):
            raise RuntimeError("review-policy-module")
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("review-policy-module")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
        if getattr(module, "POLICY_MODULE_CONTRACT_ID", None) != "orchestrarium.publication-review-policy.module.v1":
            raise RuntimeError("review-policy-module")
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    return module


def _machine_path_review_definition(finder, policy_module) -> dict | None:
    """Meaning comes from the captured classifier, never from a policy record."""
    source_sha = getattr(finder, "_review_source_sha256", None)
    if (not callable(getattr(finder, "_review_occurrences", None))
        or type(source_sha) is not str or re.fullmatch(r"[0-9a-f]{64}", source_sha) is None):
        return None
    definition = {
        "schemaVersion": 1, "ruleId": "machine-path-prefix-v1",
        "normalFormId": "nf-machine-path-match-v1", "domain": "blob-text-v1",
        "coordinate": "utf8-original-bytes-v1", "equivalence": "exact-occurrence-v1",
        "classifierSourceSha256": source_sha,
        "engine": "canonical-path-owner-occurrences-v1",
    }
    return {"definition": definition, "detector": {
        "ruleId": definition["ruleId"],
        "meaningSha256": policy_module.H("orchestrarium.publication-review.detector.v1", definition),
    }}


def _machine_path_review_rows(raw: bytes, path: str, subject_kind: str, finder, policy_module,
                              machine_path_lines: frozenset[int] | None = None) -> tuple[dict, ...] | None:
    owner = _machine_path_review_definition(finder, policy_module)
    if owner is None:
        return None
    if isinstance(raw, _StagedHistoryBlob):
        records = _select_text_rows(raw.text_records("strict"), path, subject_kind)
    else:
        text = raw.decode("utf-8", "strict")
        records = ((number, offset, None, line) for number, offset, line
                   in _selected_text_lines(text, path, subject_kind))
    boundaries = None
    rows = []
    with closing(records):
        for number, offset, start_byte, line in records:
            if machine_path_lines is not None and number not in machine_path_lines:
                continue
            spans = finder._review_occurrences(line)
            if type(spans) is not tuple or spans != tuple(sorted(set(spans))):
                raise RuntimeError("review-path-witness")
            for span in spans:
                if (type(span) is not tuple or len(span) != 2 or any(type(x) is not int for x in span)
                    or not 0 <= span[0] < span[1] <= len(line)):
                    raise RuntimeError("review-path-witness")
            # Classifier stays the coverage owner. A disagreement cannot grant credit.
            if set(finder(line)) != {line[a:b] for a,b in spans}:
                raise RuntimeError("review-path-witness")
            if not spans:
                continue
            if start_byte is not None:
                locate = _staged_line_region(raw, start_byte, line)
            else:
                if boundaries is None:
                    _, boundaries = _original_byte_boundaries(raw)
                locate = lambda start, end: _byte_region(raw, boundaries[offset+start], boundaries[offset+end])
            for start, end in spans:
                region = locate(start, end)
                candidate = {"normalFormId": "nf-machine-path-match-v1", **region,
                             "assignment": None,
                             "contributors": [{"leafId": "machine-path-prefix-v1", "fullMatch": region}]}
                candidate["occurrenceSha256"] = policy_module.H(
                    "orchestrarium.publication-review.occurrence.v1", {"detector": owner["detector"], **candidate})
                rows.append({"detector": owner["detector"], "candidate": candidate,
                             "line": number, "detectorClass": "machine-path"})
    return tuple(rows)


def detector_definitions(policy_module, *, find_machine_paths=None) -> dict[str, dict]:
    definitions, _leaves = _build_detector_catalog(policy_module.H)
    result = {definition["ruleId"]: {
        "detector": {"ruleId": definition["ruleId"], "meaningSha256": policy_module.H("orchestrarium.publication-review.detector.v1", definition)},
        "definition": definition,
    } for definition in definitions}
    finder = find_machine_paths if find_machine_paths is not None else _path_finder(Path(__file__))
    path_owner = _machine_path_review_definition(finder, policy_module)
    if path_owner is not None:
        result[path_owner["detector"]["ruleId"]] = path_owner
    return result


def resolve_review_detector(diagnostic_class: str, *, policy_module) -> dict:
    if diagnostic_class == "machine-path":
        owner = detector_definitions(policy_module).get("machine-path-prefix-v1")
        if owner is None:
            raise ValueError("unknown-detector")
        return owner["detector"]
    _definitions, leaves = _build_detector_catalog(policy_module.H)
    for index in range(len(_SIMPLE_RULES)):
        if diagnostic_class == f"simple-{index + 1}":
            return leaves[("simple", index)][0]
    for index, (family, _pattern) in enumerate(_VALUE_RULES):
        if diagnostic_class == f"value-{family}":
            return leaves[("value", index)][0]
    raise ValueError("unknown-detector")


def analyze_review_candidates(raw: bytes, path: bytes, *, subject_kind: str, policy_module,
                              clean_lines: _CleanLineAnalysis | None = None,
                              find_machine_paths=None, machine_path_lines=None) -> dict:
    if not isinstance(raw, bytes):
        return {"complete": False, "candidates": (), "unresolved": (),
                "refusal": _refusal("PS-INPUT-REFUSAL", "review-evaluation")}
    return _analyze_blob_review(raw, path, subject_kind=subject_kind, policy_module=policy_module,
        clean_lines=clean_lines, find_machine_paths=find_machine_paths, machine_path_lines=machine_path_lines)


def _analyze_blob_review(raw, path, *, subject_kind, policy_module, clean_lines=None,
                         find_machine_paths=None, machine_path_lines=None):
    if not isinstance(path, bytes) or not path or b"\0" in path:
        return {"complete": False, "candidates": (), "unresolved": (),
                "refusal": _refusal("PS-INPUT-REFUSAL", "review-evaluation")}
    decoded_path = path.decode("utf-8", "surrogateescape")
    try:
        rows = _analyze_review_candidates(raw, decoded_path, subject_kind=subject_kind,
            digest=policy_module.H, canonical=policy_module.C, clean_lines=clean_lines)
        finder = find_machine_paths if find_machine_paths is not None else _path_finder(Path(__file__))
        path_rows = _machine_path_review_rows(raw, decoded_path, subject_kind, finder, policy_module, machine_path_lines)
        if path_rows is not None:
            rows = (*rows, *path_rows)
    except UnicodeError:
        return {"complete": True, "candidates": (), "unresolved": tuple(_blob_content_hits(
            raw, decoded_path, lambda _line: (), subject_kind=subject_kind,
        )), "refusal": None}
    except (ValueError, RuntimeError):
        return {"complete": False, "candidates": (), "unresolved": (),
                "refusal": _refusal("PS-INPUT-REFUSAL", "review-evaluation")}
    candidates = tuple(row for row in rows if row["candidate"] is not None)
    unresolved = tuple(Finding(
        "PS-FINDING-COMMIT-MESSAGE" if subject_kind == "commit-message" else "PS-FINDING-CONTENT",
        subject_kind, _safe_locator(decoded_path, subject_kind), row["line"], row["detectorClass"],
    ) for row in rows if row["candidate"] is None)
    return {"complete": True, "candidates": candidates, "unresolved": unresolved, "refusal": None, "pathsRepresented": path_rows is not None}


def build_review_occurrences(raw: bytes, path: bytes, *, object_format: str,
                             git_mode: str, policy_module,
                             machine_path_lines=None) -> tuple[dict, ...]:
    """Generate review input from captured blob bytes, never grant exceptions.

    The owner supplies bytes from its captured Git object. Identity and byte
    coordinates are generated here, not transcribed by the reviewer. Full-blob
    context deliberately makes this an exact-content decision.
    """
    if not isinstance(raw, bytes):
        raise ValueError("incomplete-review-candidates")
    return _build_blob_review_occurrences(raw, path, object_format=object_format, git_mode=git_mode,
        policy_module=policy_module, machine_path_lines=machine_path_lines)


def _review_packet(occurrences, repository, modes, range_scope, policy_module):
    occurrences = sorted(occurrences, key=lambda row: row["id"])
    ids = [row["id"] for row in occurrences]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("empty-or-duplicate-review-candidates")
    body = {"repository": repository, "modes": modes, "rangeScope": range_scope,
            "occurrences": occurrences}
    body = json.loads(policy_module.C(body))
    return dict(body, packetId=policy_module.candidate_packet_id(body))


def build_review_packet(subjects, *, repository: dict, modes: list[str],
                        range_scope: dict | None, policy_module) -> dict:
    """Build one review assignment from the scan owner's captured blob inputs.

    Subjects are (raw bytes, raw Git path, Git mode) triples from the selected
    scan, not reviewer-supplied replacement occurrences. Scope is supplied by
    that same scan owner; packet identity binds it for the returned decisions.
    """
    occurrences = []
    for raw, path, git_mode in subjects:
        occurrences.extend(build_review_occurrences(raw, path,
            object_format=repository["objectFormat"], git_mode=git_mode,
            policy_module=policy_module))
    return _review_packet(occurrences, repository, modes, range_scope, policy_module)


def capture_staged_review() -> dict:
    """Capture a private reviewer assignment from the current repository index.

    Root must deliver this evidence privately to the real commissioned reviewer.
    This read-only API neither approves findings nor prints potentially secret
    content. It is staged-only, not a native-push/range capture or clean receipt.
    """
    root = _repo_root()
    if Path.cwd().resolve() != root.resolve():
        raise ValueError("staged-review-requires-repository-root")
    policy = _load_review_policy_module()
    deadline = time.monotonic() + _SCAN_DEADLINE_SECONDS
    observed, _ = _capture_review_repository(policy, root, deadline)
    if observed["status"] != "captured":
        raise ValueError("staged-review-repository-unavailable")
    bindings = {}
    paths, blobs, lines = _tracked_files(review_bindings=bindings)
    occurrences, unsupported, content = [], [], {}
    for path in paths:
        git_mode, blob_oid, raw_path = bindings[path]
        raw = blobs[path]
        locator = base64.b64encode(raw_path).decode("ascii")
        if _filename_findings(path, "tracked-blob"):
            unsupported.append({"rawPathBase64": locator, "reason": "filename-finding"})
        if git_mode not in ("100644", "100755") or _is_binary(raw):
            unsupported.append({"rawPathBase64": locator, "reason": "unsupported-review-subject"})
            continue
        try:
            rows = build_review_occurrences(raw, raw_path,
                object_format=observed["repository"]["objectFormat"], git_mode=git_mode,
                policy_module=policy, machine_path_lines=lines[path])
        except ValueError:
            unsupported.append({"rawPathBase64": locator, "reason": "incomplete-review-candidates"})
            continue
        if any(row["blobOid"] != blob_oid for row in rows):
            raise ValueError("staged-review-object-mismatch")
        occurrences.extend(rows)
        if rows:
            content[blob_oid] = {"rawBase64": base64.b64encode(raw).decode("ascii"),
                                "sha256": hashlib.sha256(raw).hexdigest()}
    current = {}
    current_paths, current_blobs, current_lines = _tracked_files(review_bindings=current)
    again, _ = _capture_review_repository(policy, root, deadline)
    if (current_paths != paths or current_blobs != blobs or current_lines != lines
            or current != bindings or again != observed):
        raise ValueError("staged-review-drift")
    packet = (_review_packet(occurrences, observed["repository"],
              ["staged-blob-text"], None, policy) if occurrences else None)
    return {"status": "unsupported" if unsupported else "reviewable" if packet else "no-candidates",
            "packet": packet, "content": content, "unsupported": unsupported}


def _build_blob_review_occurrences(raw, path, *, object_format, git_mode, policy_module,
                                   machine_path_lines=None):
    if object_format not in ("sha1", "sha256") or git_mode not in ("100644", "100755"):
        raise ValueError("unsupported-review-subject")
    analyze = _analyze_blob_review if isinstance(raw, _StagedHistoryBlob) else analyze_review_candidates
    analysis = analyze(raw, path, subject_kind="tracked-blob",
                       policy_module=policy_module, machine_path_lines=machine_path_lines)
    if not analysis["complete"] or analysis["refusal"] is not None or analysis["unresolved"]:
        raise ValueError("incomplete-review-candidates")
    candidates = analysis["candidates"]
    if not candidates:
        return ()
    byte_count = len(raw)
    if isinstance(raw, _StagedHistoryBlob):
        blob_sha256 = raw.stage.content_sha256.hex()
        blob_oid = raw.stage.returned_oid
    else:
        blob_sha256 = hashlib.sha256(raw).hexdigest()
        blob_oid = _git_object_oid(object_format, "blob", raw)
    occurrences = []
    for row in candidates:
        candidate = row["candidate"]
        body = {
            "rawPathBase64": base64.b64encode(path).decode("ascii"),
            "blobOid": blob_oid,
            "blobSha256": blob_sha256,
            "blobByteCount": byte_count,
            "gitMode": git_mode,
            "detector": row["detector"],
            "candidate": candidate,
            "reviewRegion": _byte_region(raw,
                min(item["fullMatch"]["startByte"] for item in candidate["contributors"]),
                max(item["fullMatch"]["endByteExclusive"] for item in candidate["contributors"])),
            "contexts": [{"id": "complete-blob", "region": {
                "startByte": 0, "endByteExclusive": byte_count, "sha256": blob_sha256,
            }}],
        }
        occurrence_id = policy_module.review_candidate_id(body)
        occurrences.append(dict(body, id=occurrence_id))
    return tuple(sorted(occurrences, key=lambda row: row["id"]))


class _HistoryReviewCapture:
    """Private bounded evidence sink, never an authorization or receipt owner."""
    def __init__(self, policy):
        self.policy = policy
        self.occurrences = {}
        self.content = {}
        self.unsupported = set()
        self.byte_count = 0
        self.metadata_bytes = 0
        self.limit_hit = False

    def metadata(self, text, kind, finder):
        if _content_hits(text, "review-metadata", finder, subject_kind=kind, max_findings=1):
            self.unsupported.add(kind)

    def observe(self, raw, path, blob_oid, owners, object_format, *, binary):
        if _filename_findings(path.decode("utf-8", "surrogateescape"), "history-blob"):
            self.unsupported.add("filename-finding")
        modes = set()
        for _owner, mode, is_commit in owners:
            if not is_commit or mode not in ("100644", "100755"):
                self.unsupported.add("non-commit-or-nonordinary-subject")
            else:
                modes.add(mode)
        if binary:
            # Content findings are handled by the binary detector below.
            # A binary object can never enter a text review packet.
            return
        for mode in sorted(modes):
            try:
                build = _build_blob_review_occurrences if isinstance(raw, _StagedHistoryBlob) else build_review_occurrences
                rows = build(raw, path, object_format=object_format, git_mode=mode, policy_module=self.policy)
            except ValueError:
                self.unsupported.add("incomplete-review-candidates")
                continue
            if any(row["blobOid"] != blob_oid for row in rows):
                raise ValueError("history-review-object-mismatch")
            if rows and blob_oid not in self.content:
                if self.byte_count + len(raw) > _MAX_REVIEW_CAPTURE_BYTES:
                    self.limit_hit = True
                    raise ValueError("history-review-capture-budget")
                self.byte_count += len(raw)
                content = b"".join(raw.chunks()) if isinstance(raw, _StagedHistoryBlob) else raw
                self.content[blob_oid] = {"rawBase64": base64.b64encode(content).decode("ascii"),
                                         "sha256": hashlib.sha256(content).hexdigest()}
            for row in rows:
                if row["id"] not in self.occurrences:
                    self.metadata_bytes += len(self.policy.C(row))
                    if self.metadata_bytes > _MAX_REVIEW_CAPTURE_BYTES:
                        self.limit_hit = True
                        raise ValueError("history-review-capture-budget")
                    self.occurrences[row["id"]] = row


def capture_history_review(remote=None, destination=None, *, source_revision=None,
                           native_payload=None, _capture_witness=None) -> dict:
    """Capture through existing range/native traversal; no model or policy write.

    Native input must come from the existing native selection owner. Returning
    private content is not proof of receiving, approval, or transfer authority.
    """
    native = native_payload is not None
    if ((native and (remote is not None or destination is not None or source_revision is not None))
            or (not native and (not remote or not destination))):
        raise ValueError("history-review-selection")
    root = _repo_root()
    if Path.cwd().resolve() != root.resolve():
        raise ValueError("history-review-requires-repository-root")
    policy = _load_review_policy_module()
    deadline = _new_scan_budget(_SCAN_DEADLINE_SECONDS)
    observed, _ = _capture_review_repository(policy, root, deadline)
    if observed["status"] != "captured":
        raise ValueError("history-review-repository-unavailable")
    capture = _HistoryReviewCapture(policy)
    finder = _path_finder(Path(__file__))
    if native:
        outcome = _scan_native_push(native_payload, finder, review_capture=capture,
                                   work_budget=deadline)
    else:
        outcome = _scan_range(remote, destination, finder, source_revision=source_revision,
                             review_capture=capture, work_budget=deadline)
    again, _ = _capture_review_repository(policy, root, deadline)
    if (outcome.kind not in ("clean", "findings") or outcome.history is None
            or outcome.coverage is None or again != observed):
        return {"status": "refused", "packet": None, "content": {},
                "unsupported": ["history-review-capture-budget" if capture.limit_hit
                                else "history-capture-unqualified"]}
    commits = sorted(outcome.history.commit_ids)
    if not commits and capture.occurrences:
        raise ValueError("history-review-commit-scope")
    packet = (_review_packet(list(capture.occurrences.values()), observed["repository"],
              ["range-blob-text"], {"kind": "exact-commits", "commits": commits}, policy)
              if capture.occurrences else None)
    result = {"status": "unsupported" if capture.unsupported else "reviewable" if packet else "no-candidates",
              "packet": packet, "content": capture.content, "unsupported": sorted(capture.unsupported)}
    if _capture_witness is not None and not native:
        _capture_witness(result, outcome, observed, policy, deadline)
    return result


def project_review_candidate(raw: bytes, path: bytes, detector: dict, review_region: dict, *, policy_module) -> dict:
    definitions = detector_definitions(policy_module)
    if not isinstance(detector, dict) or definitions.get(detector.get("ruleId"), {}).get("detector") != detector:
        return {"status": "unrepresented", "candidate": None, "reason": "unknown-detector"}
    try:
        _original_byte_boundaries(raw)
    except (UnicodeError, ValueError):
        return {"status": "unavailable", "candidate": None, "reason": "unproved-byte-map"}
    analysis = analyze_review_candidates(raw, path, subject_kind="tracked-blob", policy_module=policy_module)
    if not analysis["complete"] or analysis["refusal"] is not None:
        return {"status": "unavailable", "candidate": None, "reason": "incomplete-evaluation"}
    if analysis["unresolved"]:
        return {"status": "unavailable", "candidate": None, "reason": "unproved-byte-map"}
    try:
        candidate = _project_analyzed_review_candidate(raw, detector, review_region, analysis["candidates"])
    except (ValueError, KeyError, TypeError) as exc:
        reason = {
            "review-evaluation-region": "invalid-region",
            "review-evaluation-straddling": "no-candidate",
            "review-evaluation-unique-candidate": "multiple-candidates",
        }.get(str(exc), "incomplete-evaluation")
        if reason == "multiple-candidates":
            count = sum(row["detector"] == detector and all(
                review_region["startByte"] <= item["fullMatch"]["startByte"] < item["fullMatch"]["endByteExclusive"] <= review_region["endByteExclusive"]
                for item in row["candidate"]["contributors"]
            ) for row in analysis["candidates"])
            reason = "no-candidate" if count == 0 else "multiple-candidates"
        return {"status": "ambiguous" if reason == "multiple-candidates" else "unrepresented", "candidate": None, "reason": reason}
    return {"status": "bound", "candidate": candidate, "reason": "none"}


def _capture_review_repository(policy_module, selected_root: Path, deadline: float) -> tuple[dict, tuple]:
    try:
        plan = policy_module.repository_query_plan(selected_root)
    except Exception as exc:
        # Missing metadata grants no credit; it is not an ordinary-clean veto.
        # Retain the actual failed acquisition beside the other caller outcomes.
        return {"status": "unavailable", "repository": None, "diagnostic": "metadata-unavailable"}, (exc,)
    rows = []
    for query in plan.queries:
        try:
            result = _run_range_git(list(query.git_args), text=False, timeout=_remaining_seconds(deadline))
        except BaseException as exc:
            failure = (
                "timeout" if isinstance(exc, (subprocess.TimeoutExpired, TimeoutError))
                else "cancelled" if isinstance(exc, (KeyboardInterrupt, asyncio.CancelledError))
                else "execution-error"
            )
            rows.append(policy_module.RepositoryQueryResultV1(
                query.key, query.git_args, None,
                getattr(exc, "stdout", None), getattr(exc, "stderr", None), False, None, failure,
            ))
            if not isinstance(exc, Exception):
                raise
            break
        raw_complete = isinstance(result.stdout, bytes) and isinstance(result.stderr, bytes)
        rows.append(policy_module.RepositoryQueryResultV1(
            query.key, query.git_args, result.returncode, result.stdout, result.stderr,
            raw_complete, True, None if raw_complete else "incomplete-capture",
        ))
        if not raw_complete or result.returncode != 0:
            break
    try:
        observation = policy_module.repository_from_query_results(plan, tuple(rows))
    except Exception as exc:
        return {"status": "unavailable", "repository": None, "diagnostic": "metadata-unavailable"}, (*rows, exc)
    return observation, tuple(rows)


class ReviewEvaluation:
    """One run's matching and application evidence; policy and Git IO stay outside."""

    def __init__(self, *, policy_module, policy_read, repository_observation: dict, execution: str):
        if execution not in {"standalone-v1", "gate-captured-v1"}:
            raise RuntimeError("review-policy-execution")
        self._initialize(policy_module, policy_read.snapshot, repository_observation, execution, expected=policy_read)

    @classmethod
    def _from_captured_snapshot(cls, *, policy_module, snapshot, repository_observation: dict):
        evaluation = cls.__new__(cls)
        evaluation._initialize(policy_module, snapshot, repository_observation, "gate-captured-v1")
        return evaluation

    def _initialize(self, policy_module, snapshot, repository_observation, execution, *, expected=None):
        # The decoder is the sole source of evaluation state. A separate
        # caller-supplied read is an assertion to compare, never authority.
        decoded = policy_module.decode_policy_snapshot(snapshot)
        if expected is not None and (
            decoded.snapshot_id != expected.snapshot_id or decoded.usable_records != expected.usable_records
        ):
            raise RuntimeError("review-policy-snapshot")
        self.policy = policy_module
        self.read = decoded
        self.repository_observation = deepcopy(repository_observation)
        self._origin_outside_repository: bool | None = None
        self._repository_fingerprint: tuple[dict, str] | None = None
        self.execution = execution
        self.unresolved = 0
        self._analysis: tuple[tuple, dict] | None = None
        self._machine_path_analysis = None
        self._clean_line_analysis = _CleanLineAnalysis()
        self._applications: list[tuple[dict, dict, dict, dict]] = []
        self._applied_keys: set[tuple] = set()

    @property
    def repository(self) -> dict | None:
        observation = self.repository_observation
        if not isinstance(observation, dict) or set(observation) != {"status", "repository", "diagnostic"}:
            raise RuntimeError("review-policy-repository")
        if observation["status"] == "captured" and observation["diagnostic"] == "none" and isinstance(observation["repository"], dict):
            return observation["repository"]
        if observation in (
            {"status": "not-requested", "repository": None, "diagnostic": "not-needed"},
            {"status": "unavailable", "repository": None, "diagnostic": "metadata-unavailable"},
            {"status": "unavailable", "repository": None, "diagnostic": "unprovable-native-identity"},
        ):
            return None
        raise RuntimeError("review-policy-repository")

    def _subject_repository_fingerprint(self, repository: dict) -> str:
        # The evaluation owns one captured repository snapshot. Compare a
        # detached copy of its verified string-valued identity fields before
        # reuse, so in-place drift cannot reuse an old fingerprint.
        cached = self._repository_fingerprint
        if cached is None or cached[0] != repository:
            snapshot = deepcopy(repository)
            fingerprint = self.policy.H("orchestrarium.publication-review.repository.v1", snapshot)
            cached = (snapshot, fingerprint)
            self._repository_fingerprint = cached
        return cached[1]

    def _authority(self, raw: bytes, subject: dict, row: dict, analysis: dict) -> tuple[dict, dict] | None:
        repository = self.repository
        if repository is None:
            return None
        # The capture is owned by this evaluation. Its origin proof is independent
        # of the subject; matching and final live authority checks are not cached.
        if self._origin_outside_repository is None:
            self._origin_outside_repository = self.policy.origin_is_outside_repository(
                self.read.snapshot, repository,
            )
        if not self._origin_outside_repository:
            return None
        choices = []
        for record in self.read.usable_records:
            if record["repository"] != repository or subject["mode"] not in record["modes"]:
                continue
            if subject["mode"] == "range-blob-text":
                scope = record["rangeScope"]
                if scope is None or (scope["kind"] == "exact-commits" and subject["commitOid"] not in scope["commits"]):
                    continue
            for occurrence in record["occurrences"]:
                if any(occurrence[key] != subject[key] for key in (
                    "rawPathBase64", "blobOid", "blobSha256", "blobByteCount", "gitMode",
                )) or occurrence["detector"] != row["detector"] or occurrence["candidate"] != row["candidate"]:
                    continue
                if any(_byte_region(raw, context["region"]["startByte"], context["region"]["endByteExclusive"]) != context["region"]
                       for context in occurrence["contexts"]):
                    continue
                try:
                    projected = _project_analyzed_review_candidate(raw, occurrence["detector"], occurrence["reviewRegion"], analysis["candidates"])
                except (ValueError, TypeError, KeyError):
                    continue
                if projected != occurrence["candidate"]:
                    continue
                choices.append((record["id"], occurrence["id"], record["recordSha256"], record, occurrence))
        if not choices:
            return None
        selected = min(choices, key=lambda choice: choice[:3])
        return selected[3], selected[4]

    def scan_text_subject(
        self, raw: bytes, path: str, find_machine_paths, *, subject_kind: str,
        mode: str, commit_oid: str | None, raw_path: bytes, blob_oid: str, git_mode: str,
        machine_path_lines: frozenset[int] | None = None, display_locator: str | None = None,
        staged_index: int | None = None,
    ) -> list[Finding]:
        if not self.read.usable_records or self.repository is None:
            findings = _blob_content_hits(raw, path, find_machine_paths,
                subject_kind=subject_kind, machine_path_lines=machine_path_lines,
                display_locator=display_locator, staged_index=staged_index)
            self.unresolved += len(findings)
            return findings
        staged = isinstance(raw, _StagedHistoryBlob)
        blob_digest = raw.stage.content_sha256 if staged else hashlib.sha256(raw).digest()
        content_key = (raw_path, blob_oid, git_mode, subject_kind, blob_digest)
        key = (*content_key, machine_path_lines, id(find_machine_paths))
        cached = self._analysis
        if cached is None or cached[0] != key:
            analyze = _analyze_blob_review if staged else analyze_review_candidates
            analysis = analyze(
                raw, raw_path, subject_kind=subject_kind, policy_module=self.policy,
                clean_lines=self._clean_line_analysis, find_machine_paths=find_machine_paths,
                machine_path_lines=machine_path_lines,
            )
            # Path-ordered traversal visits related owners together. This is
            # derived lexical work, never permission or application evidence.
            self._analysis = (key, analysis)
        else:
            analysis = cached[1]
        if not analysis["complete"] or analysis["refusal"] is not None:
            raise RuntimeError("review-evaluation")
        repository = self.repository
        subject = {
            "repositorySha256": self._subject_repository_fingerprint(repository) if repository is not None else "",
            "mode": mode, "commitOid": commit_oid,
            "rawPathBase64": base64.b64encode(raw_path).decode("ascii"), "blobOid": blob_oid,
            "blobSha256": blob_digest.hex(), "blobByteCount": len(raw), "gitMode": git_mode,
        }
        findings = [replace(finding, display_locator=display_locator, staged_index=staged_index)
                    for finding in analysis["unresolved"]]
        locator = _safe_locator(path, subject_kind)
        for row in analysis["candidates"]:
            selected = self._authority(raw, subject, row, analysis) if git_mode in {"100644", "100755"} else None
            if selected is None:
                findings.append(Finding("PS-FINDING-CONTENT", subject_kind, locator, row["line"], row["detectorClass"], display_locator, staged_index))
                continue
            record, occurrence = selected
            binding = {"decisionId": record["id"], "occurrenceId": occurrence["id"],
                       "detector": occurrence["detector"], "reviewRegion": occurrence["reviewRegion"],
                       "candidate": occurrence["candidate"], "contexts": occurrence["contexts"],
                       "modes": record["modes"], "rangeScope": record["rangeScope"],
                       "repositorySha256": subject["repositorySha256"]}
            application = {"subject": subject, "occurrenceSha256": row["candidate"]["occurrenceSha256"],
                           "bindingSha256": self.policy.H("orchestrarium.publication-review.binding.v1", binding),
                           "decisionId": record["id"], "recordSha256": record["recordSha256"], "occurrenceId": occurrence["id"]}
            applied_key = (self.policy.C(subject), self.policy.C(row["detector"]), self.policy.C(row["candidate"]))
            if applied_key in self._applied_keys:
                raise RuntimeError("review-evaluation-duplicate")
            self._applied_keys.add(applied_key)
            self._applications.append((subject, row["candidate"], row["detector"], application))
        if not analysis.get("pathsRepresented", False):
            # The classifier is pure for one captured scan. Retain only one
            # payload/path's matching line numbers, never its bytes or a verdict.
            # Commit authorization and occurrence accounting above remain per subject.
            cached = self._machine_path_analysis
            if cached is None or cached[0] != (content_key, path) or cached[1] is not find_machine_paths:
                numbers = tuple(number for number, _offset, line in
                                _blob_text_lines(raw, path, subject_kind)
                                if find_machine_paths(line))
                cached = ((content_key, path), find_machine_paths, numbers)
                self._machine_path_analysis = cached
            for number in cached[2]:
                if machine_path_lines is None or number in machine_path_lines:
                    findings.append(Finding("PS-FINDING-CONTENT", subject_kind, locator, number, "machine-path", display_locator, staged_index))
        self.unresolved += len(findings)
        return findings

    def evidence(self) -> ReviewedEvidence | None:
        if not self._applications:
            return None
        if self.unresolved:
            raise RuntimeError("review-evaluation-unresolved")
        applications = sorted(self._applications, key=lambda item: (
            item[0]["mode"], item[0]["commitOid"] or "", base64.b64decode(item[0]["rawPathBase64"], validate=True),
            item[0]["blobOid"], item[0]["gitMode"], item[1]["startByte"], item[1]["endByteExclusive"],
            item[2]["ruleId"], self.policy.C(item[1]),
        ))
        digest = self.policy.applied_set_digest(
            row for _subject, _candidate, _detector, row in applications
        )
        used = set()
        for _subject, _candidate, _detector, row in applications:
            used.add((row["decisionId"], row["recordSha256"]))
        ordered_used = tuple(sorted(used))
        token = base64.b64encode(self.policy.C([list(row) for row in ordered_used])).decode("ascii")
        return ReviewedEvidence(self.read.snapshot_id, ordered_used, len(applications), digest, token)


def _prepare_review_evaluation(selected_root: Path, deadline: float, *, need_repository: bool = True):
    policy = _load_review_policy_module()
    exchanges = []
    captured = globals().get("__injected_review_execution__") == "gate-captured-v1"
    if captured:
        evaluation = ReviewEvaluation._from_captured_snapshot(
            policy_module=policy, snapshot=globals()["__injected_review_policy_snapshot__"],
            repository_observation=globals()["__injected_review_repository_observation__"],
        )
    else:
        policy_read = policy.read_policy_snapshot(policy.resolve_trusted_origin(), selected_root)
        observation = {"status": "not-requested", "repository": None, "diagnostic": "not-needed"}
        if policy_read.usable_records and need_repository:
            observation, exchange = _capture_review_repository(policy, selected_root, deadline)
            exchanges.append(exchange)
        evaluation = ReviewEvaluation(policy_module=policy, policy_read=policy_read,
                                      repository_observation=observation, execution="standalone-v1")
    # Force validation even when lexical evaluation subsequently has no candidates.
    evaluation.repository
    return evaluation, exchanges


def _finalize_review_evaluation(
    outcome: ScanOutcome, evaluation: ReviewEvaluation, selected_root: Path,
    deadline: float, selection_recheck: Callable[[], bool], exchanges: list,
) -> ScanOutcome:
    if outcome.kind != "clean":
        return outcome
    if evaluation.unresolved:
        return replace(outcome, kind="refusal", refusal=_refusal("PS-INPUT-REFUSAL", "review-evaluation"))
    evidence = evaluation.evidence()
    if evidence is None:
        return outcome
    if evaluation.execution == "standalone-v1":
        if not selection_recheck():
            return replace(outcome, kind="refusal", refusal=_refusal("PS-INPUT-REFUSAL", "review-receiving"))
        observation, exchange = _capture_review_repository(evaluation.policy, selected_root, deadline)
        exchanges.append(exchange)
        if observation["status"] != "captured":
            return replace(outcome, kind="refusal", refusal=_refusal("PS-INPUT-REFUSAL", "review-receiving"))
        finalization = evaluation.policy.verify_used(
            evaluation.read.snapshot, observation["repository"], [list(row) for row in evidence.used_decisions],
        )
        expected_repository = evaluation.policy.H("orchestrarium.publication-review.repository.v1", evaluation.repository)
        if (
            not isinstance(finalization, dict)
            or set(finalization) != {"inputSnapshotId", "usedList", "currentSnapshotId", "repositorySha256", "status", "reason", "resourcesSettled"}
            or finalization["status"] != "valid" or finalization["reason"] != "none"
            or finalization["resourcesSettled"] is not True
            or finalization["inputSnapshotId"] != evidence.snapshot_id
            or finalization["usedList"] != [list(row) for row in evidence.used_decisions]
            or finalization["repositorySha256"] != expected_repository
            or not isinstance(finalization["currentSnapshotId"], str)
            or re.fullmatch(r"[0-9a-f]{64}", finalization["currentSnapshotId"]) is None
        ):
            return replace(outcome, kind="refusal", refusal=_refusal("PS-INPUT-REFUSAL", "review-receiving"))
    return replace(outcome, review=evidence)


def _content_hits(
    text: str,
    path: str,
    find_machine_paths,
    *,
    subject_kind: str = "tracked-blob",
    max_findings: int | None = None,
    machine_path_lines: frozenset[int] | None = None,
    display_locator: str | None = None,
    staged_index: int | None = None,
) -> list[Finding]:
    rows = ((*line, None) for line in _selected_text_lines(text, path, subject_kind))
    return _text_findings(rows, path, find_machine_paths, subject_kind, max_findings,
                          machine_path_lines, display_locator, staged_index)


def _blob_content_hits(raw, path, finder, *, subject_kind, max_findings=None,
                       machine_path_lines=None, display_locator=None, staged_index=None):
    if not isinstance(raw, _StagedHistoryBlob):
        return _content_hits(raw.decode("utf-8", "replace"), path, finder, subject_kind=subject_kind,
                             max_findings=max_findings, machine_path_lines=machine_path_lines,
                             display_locator=display_locator, staged_index=staged_index)
    rows = ((*line, None) for line in _blob_text_lines(raw, path, subject_kind))
    return _text_findings(rows, path, finder, subject_kind, max_findings,
                          machine_path_lines, display_locator, staged_index)


def _text_findings(rows, path, find_machine_paths, subject_kind, max_findings=None,
                   machine_path_lines=None, display_locator=None, staged_index=None):
    findings: list[Finding] = []
    locator = _safe_locator(path, subject_kind)
    for line_number, line_start, line, raw_matches in rows:
        seen: set[tuple] = set()
        for observation in _line_observations(line, line_number, line_start, subject_kind,
                                              raw_matches=raw_matches):
            key = _observation_key(observation)
            if key in seen:
                continue
            seen.add(key)
            if max_findings is None or len(findings) < max_findings:
                findings.append(Finding(
                    "PS-FINDING-COMMIT-MESSAGE" if subject_kind == "commit-message" else "PS-FINDING-CONTENT",
                    subject_kind, locator, line_number, observation.diagnostic_class,
                    display_locator, staged_index,
                ))
        if (
            (machine_path_lines is None or line_number in machine_path_lines)
            and find_machine_paths(line)
        ):
            if max_findings is not None and len(findings) >= max_findings:
                continue
            findings.append(Finding(
                "PS-FINDING-COMMIT-MESSAGE" if subject_kind == "commit-message" else "PS-FINDING-CONTENT",
                subject_kind,
                locator,
                line_number,
                "machine-path",
                display_locator,
                staged_index,
            ))
    return findings


def _is_binary(raw: bytes) -> bool:
    return b"\0" in raw


def _is_callable_rhs(line: str, match: re.Match[str]) -> bool:
    return _CALLABLE_RHS.match(line, match.start("rhs_value")) is not None


def _is_public_token_credential_identifier(line: str, match: re.Match[str]) -> bool:
    credential_identifier = match.groupdict().get("credential_token_identifier")
    prefix = _identifier_prefix_match(line[:match.start()])
    identifier_suffix = (
        credential_identifier
        if credential_identifier is not None
        else line[match.start():match.start() + len("token")]
    )
    identifier = (prefix.group(0) if prefix is not None else "") + identifier_suffix
    components = tuple(
        component_match.group(0).upper()
        for component_match in _IDENTIFIER_COMPONENT.finditer(identifier)
    )
    public_lexical_start = next(
        (
            index
            for index in range(len(components))
            if "".join(components[index:]).casefold()
            in _PUBLIC_TOKEN_ANNOTATED_LEXICAL_IDENTIFIERS
        ),
        None,
    )
    credential_components = (
        components if public_lexical_start is None else components[:public_lexical_start]
    )
    has_credential_cue = (
        credential_identifier is not None
        and credential_identifier.casefold()
        not in _PUBLIC_TOKEN_ANNOTATED_LEXICAL_IDENTIFIERS
    ) or any(
        component in _PUBLIC_TOKEN_CREDENTIAL_CUES
        or component.startswith(_PUBLIC_TOKEN_AUTH_CUE)
        for component in credential_components
    )
    return has_credential_cue


def _is_source_text_subject(subject_kind: str) -> bool:
    # Closed acquisition-owner discriminants for actual blob bodies. Metadata
    # and future unknown subjects retain ordinary detection, never source grants.
    return subject_kind in {"tracked-blob", "path-blob", "history-blob", "git-object-blob"}


def _is_annotated_public_token_match(
    line: str,
    family: str,
    match: re.Match[str],
    subject_kind: str,
) -> bool:
    if family != "token" or not _is_source_text_subject(subject_kind):
        return False
    if _is_public_token_credential_identifier(line, match):
        return False
    rhs = match.group("rhs_value")
    if len(rhs) < 2 or rhs[0] not in {"'", '"'} or rhs[-1] != rhs[0]:
        return False
    annotation_match = _PUBLIC_TOKEN_ANNOTATION_SUFFIX.fullmatch(
        line[match.end("rhs_value"):]
    )
    return annotation_match is not None


def _is_public_key_token_match(line: str, family: str, match: re.Match[str]) -> bool:
    if family != "token":
        return False
    prefix = _identifier_prefix_match(line[:match.start()])
    identifier = (prefix.group(0) if prefix is not None else "") + line[
        match.start():match.start() + len("Token")
    ]
    return identifier == "publicKeyToken"


def _binary_runs(raw: bytes | _StagedHistoryBlob):
    if isinstance(raw, _StagedHistoryBlob):
        yield from raw.binary_runs()
        return
    for number, raw_line in enumerate(raw.splitlines(), 1):
        for run in _BINARY_ASCII_RUN.findall(raw_line):
            yield number, run.decode("ascii")


def _binary_lexical_classes(line: str, raw_matches=None) -> tuple[str, ...]:
    classes: list[str] = []
    seen: set[tuple] = set()
    for observation in _line_observations(
        line, 0, 0, "history-blob", binary=True, raw_matches=raw_matches,
    ):
        key = _observation_key(observation)
        if key not in seen:
            seen.add(key)
            classes.append(observation.diagnostic_class)
    return tuple(classes)


def _binary_findings(rows, path, find_machine_paths, max_findings):
    findings: list[Finding] = []
    locator = _safe_locator(path, "history-blob")
    for number, line, classes in rows:
        for diagnostic_class in classes:
            if max_findings is None or len(findings) < max_findings:
                findings.append(Finding(
                    "PS-FINDING-CONTENT", "history-blob", locator, number, diagnostic_class,
                ))
        if find_machine_paths(line) and (
            max_findings is None or len(findings) < max_findings
        ):
            findings.append(Finding(
                "PS-FINDING-CONTENT", "history-blob", locator, number, "machine-path",
            ))
    return findings


_SHORT_BINARY_LEXICAL_CHARS = 64


def _binary_content_hits(
    raw: bytes, path: str, find_machine_paths, *, max_findings: int | None = None,
) -> list[Finding]:
    # The cache changes work, not the occurrence inventory.
    short_run_classes = lru_cache(maxsize=4096)(_binary_lexical_classes)
    return _binary_findings(
        ((number, line, (short_run_classes if len(line) <= _SHORT_BINARY_LEXICAL_CHARS else _binary_lexical_classes)(line))
         for number, line in _binary_runs(raw)),
        path, find_machine_paths, max_findings,
    )


# An accelerator scheduling unit, never a detector input limit.
_MATCHER_BATCH_CHARS = 2 * 1024 * 1024


def _matcher_batches(rows):
    batch = []
    size = 0
    for row in rows:
        batch.append(row)
        size += len(row[-1])
        if len(batch) >= 8192 or size >= _MATCHER_BATCH_CHARS:
            yield batch
            batch, size = [], 0
    if batch:
        yield batch


async def _binary_content_hits_with_matcher(
    raw, path, find_machine_paths, matcher, deadline, *, max_findings=None,
):
    findings = []
    for batch in _matcher_batches(_binary_runs(raw)):
        # Deduplicate only short lexical inputs within the existing bounded
        # batch. Expand them before classifying each original occurrence.
        inputs = []
        short_positions = {}
        positions = []
        for _, line in batch:
            position = len(inputs)
            if len(line) <= _SHORT_BINARY_LEXICAL_CHARS:
                position = short_positions.setdefault(line, position)
            if position == len(inputs):
                inputs.append((line, True))
            positions.append(position)
        captures = await matcher.match(inputs, _deadline_snapshot(deadline, asyncio.get_running_loop().time))
        classes = [
            _binary_lexical_classes(line, matches)
            for (line, _), matches in zip(inputs, captures, strict=True)
        ]
        room = None if max_findings is None else max(0, max_findings - len(findings))
        findings.extend(_binary_findings(
            ((number, line, classes[position])
             for (number, line), position in zip(batch, positions, strict=True)),
            path, find_machine_paths, room,
        ))
    return findings


# This window bounds retained inputs; it is not a limit on an accepted scan.
# Give small rows enough room to reach the retained matcher fan-out threshold.
_TEXT_OWNER_WINDOW_BYTES = 256 * 1024
_TEXT_OWNER_WINDOW_PATHS = 512


async def _ordered_text_owner_findings(
    owners, find_machine_paths, matcher, deadline, *, max_findings=None,
):
    """Match bounded frames and keep path policy and display order at each owner."""
    kind = "history-blob"
    findings = [[] for _ in owners]
    rows = (
        (owner, *row)
        for owner, (raw, path, _) in enumerate(owners)
        for row in _blob_text_lines(raw, path, kind)
    )
    room = max_findings
    for batch in _matcher_batches(rows):
        captures = await matcher.match(
            tuple((row[-1], False) for row in batch),
            _deadline_snapshot(deadline, asyncio.get_running_loop().time),
        )
        for owner, group in groupby(zip(batch, captures, strict=True), key=lambda item: item[0][0]):
            _, path, machine_path_lines = owners[owner]
            selected = _text_findings(
                ((*row[1:], matches) for row, matches in group),
                path, find_machine_paths, kind, room, machine_path_lines,
            )
            findings[owner].extend(selected)
            if room is not None:
                room -= len(selected)
    return findings


async def _text_content_hits_with_matcher(
    raw, path, find_machine_paths, matcher, deadline, *, max_findings=None, machine_path_lines=None,
):
    findings, = await _ordered_text_owner_findings(
        [(raw, path, machine_path_lines)], find_machine_paths, matcher, deadline,
        max_findings=max_findings,
    )
    return findings



_STAGED_HUNK_HEADER = re.compile(
    rb"^@@ -([0-9]+)(?:,([0-9]+))? \+([0-9]+)(?:,([0-9]+))? @@(?: .*)?$"
)
_STAGED_OID = re.compile(rb"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_STAGED_INDEX_ENTRY = re.compile(
    rb"(?P<mode>[0-7]{6}) (?P<oid>[0-9a-f]{40}|[0-9a-f]{64}) 0\t(?P<path>.*)\0",
    re.DOTALL,
)


def _parse_staged_entries(raw: bytes) -> tuple[StagedEntry, ...]:
    if not raw:
        return ()
    if not raw.endswith(b"\0"):
        raise RuntimeError("malformed staged name-status output")
    fields = raw[:-1].split(b"\0")
    entries: list[StagedEntry] = []
    destinations: set[str] = set()
    index = 0

    def take_path() -> str:
        nonlocal index
        if index >= len(fields) or not fields[index]:
            raise RuntimeError("malformed staged name-status output")
        value = fields[index].decode("utf-8", "surrogateescape")
        index += 1
        return value

    while index < len(fields):
        try:
            status = fields[index].decode("ascii", "strict")
        except UnicodeDecodeError as exc:
            raise RuntimeError("malformed staged name-status output") from exc
        index += 1
        if not status:
            raise RuntimeError("malformed staged name-status output")
        code = status[0]
        source_path: str | None = None
        if code in {"R", "C"}:
            score = status[1:]
            if not score.isdigit() or len(score) > 3 or int(score) > 100:
                raise RuntimeError("malformed staged rename/copy status")
            source_path = take_path()
            destination_path = take_path()
        elif code in {"A", "M", "T"} and len(status) == 1:
            destination_path = take_path()
        elif code in {"U", "X", "B"}:
            raise RuntimeError("unsupported staged status")
        else:
            raise RuntimeError("malformed staged name-status output")
        if destination_path in destinations:
            raise RuntimeError("ambiguous staged destination")
        destinations.add(destination_path)
        entries.append(StagedEntry(status, source_path, destination_path))
    return tuple(entries)


def _staged_blob_oid(revision: str) -> str:
    proc = _run_git(
        ["rev-parse", "--verify", "--end-of-options", revision],
        timeout=30,
    )
    value = proc.stdout.strip()
    if proc.returncode or _STAGED_OID.fullmatch(value) is None:
        raise RuntimeError("could not resolve staged blob")
    return value.decode("ascii")


def _staged_index_binding(path: str) -> tuple[str, str, bytes]:
    proc = _run_git(["ls-files", "--stage", "-z", "--", path], timeout=30)
    match = _STAGED_INDEX_ENTRY.fullmatch(proc.stdout)
    if (
        proc.returncode
        or match is None
        or match.group("path").decode("utf-8", "surrogateescape") != path
    ):
        raise RuntimeError("could not resolve staged index entry")
    mode = match.group("mode").decode("ascii")
    if mode not in {"100644", "100755", "120000", "160000"}:
        raise RuntimeError("unsupported staged mode")
    return mode, match.group("oid").decode("ascii"), match.group("path")


def _staged_index_entry(path: str) -> tuple[str, str]:
    mode, oid, _raw_path = _staged_index_binding(path)
    return mode, oid


def _staged_post_image(oid: str) -> bytes:
    proc = _run_git(["cat-file", "blob", oid], timeout=30)
    if proc.returncode:
        raise RuntimeError("could not read staged post-image")
    return proc.stdout


def _staged_added_line_numbers(old_oid: str, new_oid: str) -> frozenset[int]:
    if old_oid == new_oid:
        return frozenset()
    proc = _run_git(
        [
            "diff", "--text", "--unified=0", "--no-color", "--no-ext-diff",
            "--no-textconv", old_oid, new_oid,
        ],
        timeout=30,
    )
    if proc.returncode:
        raise RuntimeError("could not diff staged blobs")

    added: set[int] = set()
    old_remaining: int | None = None
    new_remaining: int | None = None
    new_line = 0
    saw_hunk = False

    def finish_hunk() -> None:
        if old_remaining not in {None, 0} or new_remaining not in {None, 0}:
            raise RuntimeError("malformed staged blob diff")

    for raw_line in proc.stdout.splitlines():
        if raw_line.startswith(b"@@"):
            finish_hunk()
            match = _STAGED_HUNK_HEADER.fullmatch(raw_line)
            if match is None:
                raise RuntimeError("malformed staged blob diff")
            old_remaining = int(match.group(2) or b"1")
            new_line = int(match.group(3))
            new_remaining = int(match.group(4) or b"1")
            saw_hunk = True
            continue
        if old_remaining is None or new_remaining is None:
            continue
        if raw_line == b"\\ No newline at end of file":
            continue
        prefix = raw_line[:1]
        if prefix == b"-" and old_remaining > 0:
            old_remaining -= 1
        elif prefix == b"+" and new_remaining > 0:
            if new_line < 1:
                raise RuntimeError("malformed staged blob diff")
            added.add(new_line)
            new_line += 1
            new_remaining -= 1
        elif prefix == b" " and old_remaining > 0 and new_remaining > 0:
            old_remaining -= 1
            new_line += 1
            new_remaining -= 1
        else:
            raise RuntimeError("malformed staged blob diff")
    finish_hunk()
    if not saw_hunk:
        raise RuntimeError("ambiguous staged blob diff")
    return frozenset(added)


def _git_text_line_count(raw: bytes) -> int:
    return raw.count(b"\n") + int(bool(raw) and not raw.endswith(b"\n"))


def _tracked_files(*, review_bindings: dict[str, tuple[str, str, bytes]] | None = None) -> tuple[
    list[str],
    dict[str, bytes],
    dict[str, frozenset[int] | None],
]:
    names = _run_git(
        [
            "diff", "--cached", "--name-status", "-z", "--find-renames",
            "--diff-filter=ACMRTUXB", "--",
        ],
        timeout=30,
    )
    if names.returncode:
        raise RuntimeError("could not enumerate staged tracked files")
    entries = _parse_staged_entries(names.stdout)
    paths = [entry.destination_path for entry in entries]
    blobs: dict[str, bytes] = {}
    machine_path_lines: dict[str, frozenset[int] | None] = {}
    for entry in entries:
        path = entry.destination_path
        binding = _staged_index_binding(path)
        new_mode, new_oid, _raw_path = binding
        if review_bindings is not None:
            review_bindings[path] = binding
        if new_mode == "160000":
            blobs[path] = b""
            machine_path_lines[path] = frozenset()
            continue
        raw = _staged_post_image(new_oid)
        blobs[path] = raw
        code = entry.status[0]
        if code in {"A", "C", "T"}:
            # A retyped entry has no same-kind blob baseline (e.g. a gitlink).
            machine_path_lines[path] = None
            continue
        old_path = entry.source_path if code == "R" else path
        if old_path is None:
            raise RuntimeError("missing staged source path")
        old_oid = _staged_blob_oid(f"HEAD:{old_path}")
        if code == "R" and entry.status == "R100" and old_oid != new_oid:
            raise RuntimeError("ambiguous pure rename")
        if _is_binary(raw):
            machine_path_lines[path] = frozenset()
            continue
        selected = _staged_added_line_numbers(old_oid, new_oid)
        git_line_count = _git_text_line_count(raw)
        if any(line_number > git_line_count for line_number in selected):
            raise RuntimeError("staged line outside post-image")
        text_line_count = len(raw.decode("utf-8", "replace").splitlines())
        # Without identical coordinates, a Git hunk cannot narrow text findings.
        machine_path_lines[path] = selected if git_line_count == text_line_count else None
    return paths, blobs, machine_path_lines


def _length_frame(value: bytes) -> bytes:
    return len(value).to_bytes(8, "big") + value


def _digest_frames(domain: bytes, rows: Iterable[bytes]) -> str:
    digest = hashlib.sha256(_length_frame(_RECEIPT_DOMAIN) + _length_frame(domain))
    for row in rows:
        digest.update(_length_frame(row))
    return digest.hexdigest()


def _commit_set_digest(commit_ids: Iterable[str]) -> str:
    return _digest_frames(
        b"commit-set",
        (value.lower().encode("ascii") for value in commit_ids),
    )


def _oid_set_digest(domain: bytes, object_ids: Iterable[str]) -> str:
    return _digest_frames(
        domain,
        (value.lower().encode("ascii") for value in sorted(object_ids)),
    )


def _seal_sorted_oids(domain: bytes, values: Iterable[str]) -> _SealedOids:
    count = 0
    singleton = None

    def rows():
        nonlocal count, singleton
        for oid in values:
            count += 1
            singleton = oid if count == 1 else None
            yield oid.lower().encode("ascii")

    digest = _digest_frames(domain, rows())
    return _SealedOids(count, digest, singleton)


def _native_json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def _native_update_documents(updates: tuple[NativePushUpdate, ...]) -> list[dict[str, str]]:
    return [{"localRefBase64": base64.b64encode(row.local_ref).decode("ascii"), "localOid": row.local_oid,
             "remoteRefBase64": base64.b64encode(row.remote_ref).decode("ascii"), "remoteOid": row.remote_oid}
            for row in updates]


def _native_push_request(payload: object) -> NativePushRequest | Refusal:
    """Decode actual callback data from the qualified agent command normal form.

    The submitting owner rejects LF in actual explicit refspec operands.
    Local source bytes are opaque; object authority comes from the local OID.
    """
    fields = {"version", "objectFormat", "repositoryObservation", "endpoint", "endpointIdentity", "inputSha256", "wireBase64"}
    if (type(payload) is not dict or set(payload) not in (fields, fields | {"receiverInventory"})
        or type(payload.get("receiverInventory", False)) is not bool
        or type(payload["version"]) is not int or payload["version"] != 1):
        return _refusal("PS-INPUT-REFUSAL", "native-selection")
    object_format = _SUPPORTED_OBJECT_FORMATS.get(payload["objectFormat"]) if isinstance(payload["objectFormat"], str) else None
    observation, endpoint = payload["repositoryObservation"], payload["endpoint"]
    if (
        object_format is None
        or type(observation) is not dict or set(observation) != {"status", "repository", "diagnostic"}
        or observation["status"] != "captured" or observation["diagnostic"] != "none"
        or type(observation["repository"]) is not dict
        or not isinstance(endpoint, str) or not endpoint or "\0" in endpoint
        or not isinstance(payload["wireBase64"], str)
        or not isinstance(payload["inputSha256"], str) or re.fullmatch(r"[0-9a-f]{64}", payload["inputSha256"]) is None
    ):
        return _refusal("PS-INPUT-REFUSAL", "native-selection")
    try:
        endpoint_identity = "sha256:" + hashlib.sha256(_native_json_bytes(endpoint)).hexdigest()
        if payload["endpointIdentity"] != endpoint_identity:
            return _refusal("PS-INPUT-REFUSAL", "native-endpoint")
        wire = base64.b64decode(payload["wireBase64"], validate=True)
        if base64.b64encode(wire).decode("ascii") != payload["wireBase64"]:
            return _refusal("PS-INPUT-REFUSAL", "native-wire")
        if wire and not wire.endswith(b"\n"):
            return _refusal("PS-INPUT-REFUSAL", "native-wire-truncated")
        decoded: list[NativePushUpdate] = []
        raw_rows: list[bytes] = []
        destinations: set[bytes] = set()
        zero = "0" * object_format.hex_length
        for line in wire.split(b"\n")[:-1]:
            pieces = line.rsplit(b" ", 3)
            if len(pieces) != 4:
                return _refusal("PS-INPUT-REFUSAL", "native-wire")
            local_ref, raw_local_oid, remote_ref, raw_remote_oid = pieces
            local_oid, remote_oid = raw_local_oid.decode("ascii"), raw_remote_oid.decode("ascii")
            if not local_ref or b"\0" in local_ref or not _valid_remote_refname(remote_ref):
                return _refusal("PS-INPUT-REFUSAL", "native-ref")
            if any(not isinstance(oid, str) or not object_format.matches(oid) for oid in (local_oid, remote_oid)):
                return _refusal("PS-INPUT-REFUSAL", "native-oid")
            if (local_oid == zero and local_ref != b"(delete)") or remote_ref in destinations:
                return _refusal("PS-INPUT-REFUSAL", "native-update")
            destinations.add(remote_ref)
            decoded.append(NativePushUpdate(local_ref, local_oid, remote_ref, remote_oid))
            raw_rows.append(b" ".join((local_ref, local_oid.encode("ascii"), remote_ref, remote_oid.encode("ascii"))) + b"\n")
        if b"".join(raw_rows) != wire or hashlib.sha256(wire).hexdigest() != payload["inputSha256"]:
            return _refusal("PS-INPUT-REFUSAL", "native-input-digest")
        update_set = hashlib.sha256(_native_json_bytes(_native_update_documents(tuple(decoded)))).hexdigest()
        return NativePushRequest(object_format, json.loads(_native_json_bytes(observation)), endpoint, endpoint_identity,
                                 payload["inputSha256"], update_set,
                                 hashlib.sha256(_native_json_bytes(payload)).hexdigest(),
                                 hashlib.sha256(_native_json_bytes(observation)).hexdigest(), tuple(decoded),
                                 payload.get("receiverInventory", False))
    except (ValueError, TypeError, UnicodeError):
        return _refusal("PS-INPUT-REFUSAL", "native-selection")


def _time_left(deadline, clock=None) -> float:
    return deadline.remaining() if isinstance(deadline, _ScanInactivity) else deadline - (clock or time.monotonic)()


def _deadline_snapshot(deadline, clock=None) -> float:
    return ((clock or time.monotonic)() + deadline.remaining()
            if isinstance(deadline, _ScanInactivity) else deadline)


def _loop_scan_deadline(deadline):
    if isinstance(deadline, _ScanInactivity):
        return deadline
    return asyncio.get_running_loop().time() + _remaining_seconds(deadline)


def _remaining_seconds(deadline) -> float:
    remaining = _time_left(deadline)
    if remaining <= 0:
        raise subprocess.TimeoutExpired("publication-safety-range", 0)
    return remaining


def _detect_git_object_format(timeout: float | None = None) -> GitObjectFormat:
    proc = _run_range_git(
        ["rev-parse", "--show-object-format"], text=True, timeout=timeout
    )
    rows = proc.stdout.splitlines()
    if proc.returncode or len(rows) != 1:
        raise ValueError("object-format")
    try:
        return _SUPPORTED_OBJECT_FORMATS[rows[0]]
    except KeyError as exc:
        raise ValueError("object-format") from exc


def _resolve_commit(
    revision: str,
    timeout: float | None = None,
    *,
    object_format: GitObjectFormat = _SHA1_OBJECT_FORMAT,
) -> str:
    if not revision:
        raise ValueError("revision")
    proc = _run_range_git(
        [
            "rev-parse", "--verify", "--end-of-options",
            f"{revision}^{{commit}}",
        ],
        text=True,
        timeout=timeout,
    )
    if proc.returncode:
        raise ValueError("revision")
    rows = proc.stdout.splitlines()
    if len(rows) != 1:
        raise ValueError("revision")
    oid = rows[0].lower()
    if not object_format.matches(oid):
        raise ValueError("revision")
    return oid


def _graft_overlay_present(timeout: float | None = None) -> bool:
    proc = _run_range_git(
        ["rev-parse", "--git-path", "info/grafts"], text=True, timeout=timeout
    )
    rows = proc.stdout.splitlines()
    if proc.returncode or len(rows) != 1 or not rows[0]:
        raise ValueError("graft-path")
    graft_path = Path(rows[0])
    try:
        with graft_path.open("rb") as stream:
            return bool(stream.read(1))
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise ValueError("graft-path") from exc


async def _feed_selection_input(stream, data: bytes, deadline: float) -> None:
    try:
        for offset in range(0, len(data), _READ_CHUNK_BYTES):
            stream.write(data[offset:offset + _READ_CHUNK_BYTES])
            remaining = _time_left(deadline, asyncio.get_running_loop().time)
            if remaining <= 0:
                raise asyncio.TimeoutError
            await asyncio.wait_for(stream.drain(), remaining)
    finally:
        stream.close()
        wait_closed = getattr(stream, "wait_closed", None)
        if callable(wait_closed):
            await wait_closed()


async def _finish_selection_input(task, deadline: float, *, cancel: bool) -> Refusal | None:
    if task is None:
        return None
    refusal = None
    try:
        if cancel:
            task.cancel()
        else:
            remaining = _time_left(deadline, asyncio.get_running_loop().time)
            if remaining <= 0:
                raise asyncio.TimeoutError
            await asyncio.wait_for(asyncio.shield(task), remaining)
    except asyncio.TimeoutError:
        refusal = _refusal("PS-MSG-READ-TIMEOUT", "selection-input")
    except asyncio.CancelledError:
        refusal = None if cancel else _refusal("PS-MSG-READ", "cancelled")
    except Exception:
        refusal = _refusal("PS-MSG-READ", "selection-input")
    finally:
        if not task.done():
            task.cancel()
    return refusal


async def _settle_selection_input(task, deadline: float) -> bool:
    """Join input only after its owned child is settled and can no longer block it."""
    if task is None:
        return True
    try:
        if not task.done():
            remaining = _time_left(deadline, asyncio.get_running_loop().time)
            if remaining <= 0:
                return False
            await asyncio.wait_for(asyncio.shield(task), remaining)
    except asyncio.CancelledError:
        if not task.done():
            return False
    except asyncio.TimeoutError:
        return False
    except Exception:
        # Input failure is already the primary nonauthorizing result; joining
        # a terminal failed task still proves its resource was settled.
        if not task.done():
            return False
    await asyncio.gather(task, return_exceptions=True)
    return task.done()


def _selection_reap_refusal(prior: Refusal | None) -> Refusal:
    return _with_initial_refusal(_refusal("PS-MSG-REAP", "selection-child"), prior)


async def _read_git_lines_bounded(
    argv: tuple[str, ...],
    *,
    byte_cap: int | None,
    line_cap: int,
    deadline: float,
    accepted_codes: frozenset[int],
    env: dict[str, str] | None = None,
    input_bytes: bytes | None = None,
    on_line: Callable[[bytes], Refusal | None] | None = None,
    on_raw_chunk: Callable[[bytes], None] | None = None,
    frame_reason: str = 'selection-line',
    byte_reason: str = 'selection-bytes',
) -> tuple[int, tuple[bytes, ...]] | Refusal:
    if on_raw_chunk is not None and on_line is not None:
        raise ValueError("raw Git output cannot request line framing")
    process_group_owner: PosixProcessGroupOwnerV1 | None = None
    direct_observation: _AsyncioDirectProcessObservation | None = None
    try:
        (
            process,
            process_group_owner,
            direct_observation,
        ) = await _create_owned_async_process(
            argv,
            stdin=asyncio.subprocess.DEVNULL if input_bytes is None else asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
        )
    except (OSError, subprocess.SubprocessError, WindowsJobError):
        return _refusal("PS-MSG-SPAWN", "selection")
    if process.stdout is None or (input_bytes is not None and process.stdin is None):
        if not await _settle_owned_async_process(
            process, process_group_owner, direct_observation
        ):
            return _refusal("PS-MSG-REAP", "selection-child")
        return _refusal("PS-MSG-READ", "selection-pipe")

    rows: list[bytes] = []
    pending = bytearray()
    total_bytes = 0
    refusal: Refusal | None = None
    timeout_boundary = None
    input_task = None if input_bytes is None else asyncio.create_task(_feed_selection_input(process.stdin, input_bytes, deadline))
    try:
        while refusal is None:
            remaining = _time_left(deadline, asyncio.get_running_loop().time)
            if remaining <= 0:
                timeout_boundary = "output"
                refusal = _refusal("PS-MSG-READ-TIMEOUT", "deadline")
                break
            try:
                chunk = await asyncio.wait_for(
                    process.stdout.read(_READ_CHUNK_BYTES), timeout=remaining
                )
            except asyncio.TimeoutError:
                timeout_boundary = "output"
                refusal = _refusal("PS-MSG-READ-TIMEOUT", "deadline")
                break
            if not chunk:
                break
            if byte_cap is not None:
                total_bytes += len(chunk)
                if total_bytes > byte_cap:
                    refusal = _refusal("PS-MSG-LIMIT", byte_reason)
                    break
            if on_raw_chunk is not None:
                on_raw_chunk(chunk)
                continue
            pending.extend(chunk)
            while refusal is None:
                newline = pending.find(b"\n")
                if newline < 0:
                    if len(pending) > line_cap:
                        refusal = _refusal("PS-MSG-FRAME", frame_reason)
                    break
                raw = bytes(pending[:newline])
                del pending[:newline + 1]
                if len(raw) > line_cap:
                    refusal = _refusal("PS-MSG-FRAME", frame_reason)
                else:
                    if on_line is None:
                        rows.append(raw)
                    else:
                        refusal = on_line(raw)
        if refusal is None and pending:
            if len(pending) > line_cap:
                refusal = _refusal("PS-MSG-FRAME", frame_reason)
            else:
                if on_line is None:
                    rows.append(bytes(pending))
                else:
                    refusal = on_line(bytes(pending))
    except asyncio.CancelledError:
        refusal = _refusal("PS-MSG-READ", "cancelled")
    except Exception:
        refusal = _refusal("PS-MSG-READ", "selection")

    input_refusal = await _finish_selection_input(input_task, deadline, cancel=refusal is not None)
    if refusal is None:
        refusal = input_refusal
        if refusal is not None and refusal.failure_id == "PS-MSG-READ-TIMEOUT":
            timeout_boundary = "input"
    if refusal is None:
        remaining = _time_left(deadline, asyncio.get_running_loop().time)
        if remaining <= 0:
            timeout_boundary = "exit"
            refusal = _refusal("PS-MSG-READ-TIMEOUT", "deadline")
        else:
            try:
                await _wait_owned_async_direct(
                    process, direct_observation, remaining
                )
            except asyncio.TimeoutError:
                timeout_boundary = "exit"
                refusal = _refusal("PS-MSG-READ-TIMEOUT", "deadline")
            except asyncio.CancelledError:
                refusal = _refusal("PS-MSG-READ", "cancelled")
            except Exception:
                refusal = _refusal("PS-MSG-READ", "selection-wait")

    async def finish_selection() -> tuple[bool, bool]:
        cleanup_deadline = asyncio.get_running_loop().time() + _PROCESS_TREE_CLEANUP_SECONDS
        child_settled = await _settle_owned_async_process(
            process,
            process_group_owner,
            direct_observation,
            drain_readers=(process.stdout,),
        )
        input_settled = await _settle_selection_input(input_task, cleanup_deadline)
        return child_settled, input_settled

    (child_settled, input_settled), cancelled = await _await_owned_task(asyncio.create_task(finish_selection()))
    settled = child_settled and input_settled
    if timeout_boundary is not None and refusal is not None:
        # Only this owner's observed timeout boundary may carry these facts.
        # A failed settlement is unconfirmed, not proof of a running child.
        child_state = "settled" if child_settled else "unconfirmed"
        input_state = ("settled" if input_task is not None else "not-required") if input_settled else "unconfirmed"
        reason = f"selection-{timeout_boundary}-child-{child_state}-input-{input_state}"
        if settled:
            return replace(refusal, reason=reason)
        return _with_initial_refusal(_refusal("PS-MSG-REAP", reason), refusal)
    if not settled:
        return _selection_reap_refusal(refusal)
    if cancelled is not None and refusal is None:
        refusal = _refusal("PS-MSG-READ", "cancelled")
    if refusal is not None:
        return refusal
    if process.returncode not in accepted_codes:
        return _refusal("PS-MSG-RANGE", "selection-child")
    return process.returncode, tuple(rows)


def _destination_ref(destination: str) -> str:
    return destination if destination.startswith("refs/") else f"refs/heads/{destination}"


_REMOTE_PROBE_ALIAS_PREFIX = "publication-safety-probe://"
_REMOTE_PROBE_NONCE_BYTES = 32
_REMOTE_PROBE_NONCE_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def _remote_probe_binding(
    push_destination: str, *, no_redirect: bool = False,
) -> tuple[str, dict[str, str]] | Refusal:
    try:
        nonce = secrets.token_hex(_REMOTE_PROBE_NONCE_BYTES)
        if not isinstance(nonce, str) or not _REMOTE_PROBE_NONCE_PATTERN.fullmatch(nonce):
            return _refusal("PS-MSG-RANGE", "remote-binding")
        remote_alias = _REMOTE_PROBE_ALIAS_PREFIX + nonce
        child_env = os.environ.copy()
        raw_count = child_env.get("GIT_CONFIG_COUNT")
        if raw_count is None:
            config_count = 0
        elif not re.fullmatch(r"(?:0|[1-9][0-9]{0,3})", raw_count):
            return _refusal("PS-MSG-RANGE", "remote-binding")
        else:
            config_count = int(raw_count, 10)
        if config_count > 1024:
            return _refusal("PS-MSG-RANGE", "remote-binding")
        for index in range(config_count):
            if (
                f"GIT_CONFIG_KEY_{index}" not in child_env
                or f"GIT_CONFIG_VALUE_{index}" not in child_env
            ):
                return _refusal("PS-MSG-RANGE", "remote-binding")
        if (
            f"GIT_CONFIG_KEY_{config_count}" in child_env
            or f"GIT_CONFIG_VALUE_{config_count}" in child_env
        ):
            return _refusal("PS-MSG-RANGE", "remote-binding")
        child_env.update({
            "GIT_CONFIG_COUNT": str(config_count + 1),
            f"GIT_CONFIG_KEY_{config_count}": f"url.{push_destination}.insteadOf",
            f"GIT_CONFIG_VALUE_{config_count}": remote_alias,
        })
        if no_redirect:
            child_env.update({
                "GIT_CONFIG_COUNT": str(config_count + 2),
                f"GIT_CONFIG_KEY_{config_count + 1}": f"http.{push_destination}.followRedirects",
                f"GIT_CONFIG_VALUE_{config_count + 1}": "false",
            })
    except Exception:
        return _refusal("PS-MSG-RANGE", "remote-binding")
    return remote_alias, child_env


async def _unique_push_destination(
    remote: str, *, deadline: float
) -> str | Refusal:
    result = await _read_git_lines_bounded(
        _range_git_argv("remote", "get-url", "--push", "--all", remote),
        byte_cap=(2 * _MAX_PATH_BYTES) + 2,
        line_cap=_MAX_PATH_BYTES,
        deadline=deadline,
        accepted_codes=frozenset({0}),
    )
    if isinstance(result, Refusal):
        return result
    _returncode, rows = result
    if len(rows) != 1 or not rows[0]:
        return _refusal("PS-MSG-RANGE", "push-destination")
    try:
        return rows[0].decode("utf-8", "strict")
    except UnicodeDecodeError:
        return _refusal("PS-MSG-RANGE", "push-destination")


async def _remote_destination_oid(
    push_destination: str,
    destination: str,
    *,
    deadline: float,
    object_format: GitObjectFormat,
) -> str | None | Refusal:
    destination_ref = _destination_ref(destination)
    try:
        encoded_ref = destination_ref.encode("utf-8", "strict")
    except UnicodeError:
        return _refusal("PS-MSG-RANGE", "destination-ref")
    if len(encoded_ref) > _MAX_PATH_BYTES:
        return _refusal("PS-MSG-LIMIT", "destination-ref")
    line_cap = object_format.hex_length + 1 + len(encoded_ref)
    binding = _remote_probe_binding(push_destination)
    if isinstance(binding, Refusal):
        return binding
    remote_alias, child_env = binding
    result = await _read_git_lines_bounded(
        _range_git_argv(
            "ls-remote", "--refs", "--exit-code", remote_alias, destination_ref
        ),
        byte_cap=line_cap + 1,
        line_cap=line_cap,
        deadline=deadline,
        accepted_codes=frozenset({0, 2}),
        env=child_env,
    )
    if isinstance(result, Refusal):
        return result
    returncode, rows = result
    if returncode == 2 and not rows:
        return None
    if returncode != 0 or len(rows) != 1:
        return _refusal("PS-MSG-RANGE", "destination-remote")
    parts = rows[0].split(b"\t")
    if len(parts) != 2 or parts[1] != encoded_ref:
        return _refusal("PS-MSG-FRAME", "destination-remote")
    try:
        oid = parts[0].decode("ascii").lower()
    except UnicodeDecodeError:
        return _refusal("PS-MSG-FRAME", "destination-remote")
    if not object_format.matches(oid):
        return _refusal("PS-MSG-FRAME", "destination-remote")
    return oid


def _parse_remote_ref_tip_oids(
    rows: tuple[bytes, ...], object_format: GitObjectFormat
) -> tuple[RemoteRefTip, ...] | Refusal:
    if len(rows) > 2 * _MAX_REMOTE_REFS:
        return _refusal("PS-MSG-LIMIT", "remote-ref-count")
    line_cap = object_format.hex_length + 1 + _MAX_PATH_BYTES + len(b"^{}")
    refs: dict[bytes, str] = {}
    peeled_refs: dict[bytes, str] = {}
    for raw in rows:
        if len(raw) > line_cap:
            return _refusal("PS-MSG-FRAME", "remote-ref")
        parts = raw.split(b"\t")
        if len(parts) != 2:
            return _refusal("PS-MSG-FRAME", "remote-ref")
        raw_oid, raw_ref = parts
        is_peeled = raw_ref.endswith(b"^{}")
        base_ref = raw_ref[:-3] if is_peeled else raw_ref
        if is_peeled and not base_ref.startswith(b"refs/tags/"):
            return _refusal("PS-MSG-FRAME", "remote-ref")
        if not _valid_remote_refname(base_ref):
            return _refusal("PS-MSG-FRAME", "remote-ref")
        try:
            oid = raw_oid.decode("ascii").lower()
        except UnicodeDecodeError:
            return _refusal("PS-MSG-FRAME", "remote-ref")
        destination = peeled_refs if is_peeled else refs
        if not object_format.matches(oid) or base_ref in destination:
            return _refusal("PS-MSG-FRAME", "remote-ref")
        destination[base_ref] = oid
    if len(refs) > _MAX_REMOTE_REFS:
        return _refusal("PS-MSG-LIMIT", "remote-ref-count")
    if any(refname not in refs for refname in peeled_refs):
        return _refusal("PS-MSG-FRAME", "remote-ref")
    return tuple(
        RemoteRefTip(refname, oid, peeled_refs.get(refname))
        for refname, oid in refs.items()
    )


def _valid_remote_refname(raw_ref: bytes) -> bool:
    if (
        not raw_ref.startswith(b"refs/")
        or len(raw_ref) > _MAX_PATH_BYTES
        or raw_ref.endswith((b"/", b"."))
        or b".." in raw_ref
        or b"@{" in raw_ref
    ):
        return False
    components = raw_ref.split(b"/")
    if any(
        not component or component.startswith(b".") or component.endswith(b".lock")
        for component in components
    ):
        return False
    forbidden = b" ~^:?*[\\"
    return all(byte >= 0x20 and byte != 0x7F and byte not in forbidden for byte in raw_ref)


async def _remote_ref_tip_oids(
    push_destination: str,
    *,
    deadline: float,
    object_format: GitObjectFormat,
    no_redirect: bool = False,
) -> tuple[RemoteRefTip, ...] | Refusal:
    base_line_cap = object_format.hex_length + 1 + _MAX_PATH_BYTES
    peeled_line_cap = base_line_cap + len(b"^{}")
    binding = _remote_probe_binding(push_destination, no_redirect=no_redirect)
    if isinstance(binding, Refusal):
        return binding
    remote_alias, child_env = binding
    result = await _read_git_lines_bounded(
        _range_git_argv("ls-remote", remote_alias, "refs/*"),
        byte_cap=_MAX_REMOTE_REFS * (base_line_cap + peeled_line_cap + 2),
        line_cap=peeled_line_cap,
        deadline=deadline,
        accepted_codes=frozenset({0}),
        env=child_env,
    )
    if isinstance(result, Refusal):
        return result
    _returncode, rows = result
    return _parse_remote_ref_tip_oids(rows, object_format)


async def _local_remote_commit_tip_oids(
    remote_tip_oids: tuple[RemoteRefTip, ...],
    *,
    deadline: float,
    object_format: GitObjectFormat,
    include_object_roots: bool = False,
) -> tuple[str, ...] | Refusal:
    reader = _AsyncGitObjectReader(
        argv=_range_git_argv("cat-file", "--batch-check")
    )
    pending: tuple[str, ...] | Refusal | None = None
    commits: list[str] = []
    seen_commits: set[str] = set()
    progress = _VerifiedWorkPhase("receiver-roots", budget=deadline)
    try:
        start_refusal = await reader.start()
        if start_refusal is not None:
            pending = start_refusal
        else:
            for remote_ref in remote_tip_oids:
                classified = await reader.classify(
                    remote_ref.oid,
                    object_format=object_format,
                    scan_deadline=deadline,
                )
                if isinstance(classified, Refusal):
                    pending = classified
                    break
                if include_object_roots:
                    if classified.returned_oid is not None and remote_ref.peeled_oid is not None:
                        if classified.object_type != "tag":
                            pending = _refusal("PS-MSG-RANGE", "remote-ref-type")
                            break
                        peeled = await reader.classify(
                            f"{remote_ref.oid}^{{}}", object_format=object_format,
                            require_identity=False, scan_deadline=deadline,
                        )
                        if isinstance(peeled, Refusal):
                            pending = peeled
                            break
                        if peeled.returned_oid != remote_ref.peeled_oid:
                            pending = _refusal("PS-MSG-RANGE", "remote-ref-type")
                            break
                    if classified.returned_oid is None and remote_ref.peeled_oid is not None:
                        classified = await reader.classify(remote_ref.peeled_oid, object_format=object_format, scan_deadline=deadline)
                        if isinstance(classified, Refusal):
                            pending = classified
                            break
                    if classified.returned_oid is None:
                        continue
                    commit_oid = classified.returned_oid
                elif classified.returned_oid is None:
                    if remote_ref.peeled_oid is None:
                        # Neither the remote ref object nor an authoritative
                        # peel can name a locally available commit exclusion.
                        continue
                    peeled = await reader.classify(
                        remote_ref.peeled_oid,
                        object_format=object_format,
                        scan_deadline=deadline,
                    )
                    if isinstance(peeled, Refusal):
                        pending = peeled
                        break
                    if peeled.returned_oid is None:
                        continue
                    if peeled.object_type != "commit":
                        pending = _refusal("PS-MSG-RANGE", "remote-ref-type")
                        break
                    commit_oid = peeled.returned_oid
                elif classified.object_type == "commit":
                    if remote_ref.peeled_oid is not None:
                        pending = _refusal("PS-MSG-RANGE", "remote-ref-type")
                        break
                    commit_oid = classified.returned_oid
                elif classified.object_type == "tag":
                    peeled = await reader.classify(
                        f"{remote_ref.oid}^{{commit}}",
                        object_format=object_format,
                        require_identity=False,
                        scan_deadline=deadline,
                    )
                    if isinstance(peeled, Refusal):
                        pending = peeled
                        break
                    if peeled.returned_oid is None or peeled.object_type != "commit":
                        pending = _refusal("PS-MSG-RANGE", "remote-ref-type")
                        break
                    if (
                        remote_ref.peeled_oid is not None
                        and peeled.returned_oid != remote_ref.peeled_oid
                    ):
                        pending = _refusal("PS-MSG-RANGE", "remote-ref-type")
                        break
                    commit_oid = peeled.returned_oid
                else:
                    pending = _refusal("PS-MSG-RANGE", "remote-ref-type")
                    break
                if commit_oid not in seen_commits:
                    seen_commits.add(commit_oid)
                    commits.append(commit_oid)
                    progress.step()
            if pending is None:
                progress.finish()
                pending = tuple(commits)
    except asyncio.CancelledError:
        pending = _refusal("PS-MSG-READ", "cancelled")
    except Exception:
        pending = _refusal("PS-MSG-READ", "unexpected")

    finalization = await _finalize_reader(reader)
    if (
        finalization is not None
        and finalization.failure_id == "PS-MSG-REAP"
        and reader.state is ReaderState.REAP_PENDING
    ):
        finalization = await _finalize_reader(reader)
    if finalization is not None:
        return finalization
    certificate = reader.reap_certificate
    if certificate is None or not certificate.complete:
        return _refusal("PS-MSG-REAP", "certificate")
    if pending is None:
        return _refusal("PS-MSG-READ", "unexpected")
    return pending


async def _read_parent_graph_bounded(
    argv: tuple[str, ...],
    *,
    deadline: float,
    object_format: GitObjectFormat,
    input_bytes: bytes | None = None,
    store_row: Callable[[str, tuple[str, ...]], bool] | None = None,
    indexed_only: bool = False,
) -> tuple[tuple[str, tuple[str, ...]], ...] | Refusal:
    parsed: list[tuple[str, tuple[str, ...]]] = []
    seen: set[str] = set()
    count = 0

    def consume(row: bytes) -> Refusal | None:
        nonlocal count
        # The indexed route has no extra commit-only ceiling. Its exact
        # object inventory already bounds how many commits can be admitted.
        if store_row is None and count >= _MAX_COMMITS:
            return _refusal("PS-MSG-LIMIT", "count")
        fields = row.split(b" ")
        if not fields or any(len(field) != object_format.hex_length for field in fields):
            return _refusal("PS-MSG-FRAME", "parent-graph")
        try:
            values = tuple(field.decode("ascii").lower() for field in fields)
        except UnicodeDecodeError:
            return _refusal("PS-MSG-FRAME", "parent-graph")
        if any(not object_format.matches(value) for value in values):
            return _refusal("PS-MSG-FRAME", "parent-graph")
        oid, parents = values[0], values[1:]
        if store_row is not None:
            if not store_row(oid, parents):
                return _refusal("PS-MSG-FRAME", "parent-graph")
        else:
            if oid in seen:
                return _refusal("PS-MSG-FRAME", "parent-graph")
            seen.add(oid)
            parsed.append((oid, parents))
        count += 1
        if store_row is None:
            _observe_scan_unit(deadline)
        return None

    result = await _read_git_lines_bounded(
        argv,
        # Indexed-only captures do not retain a second graph in memory.
        # A record's caller-supplied frame boundary is still enforced.
        byte_cap=None if indexed_only and store_row is not None else _MAX_PARENT_GRAPH_BYTES,
        line_cap=_MAX_COMMIT_TREE_BYTES,
        deadline=deadline,
        accepted_codes=frozenset({0}),
        on_line=consume,
        **({"input_bytes": input_bytes} if input_bytes is not None else {}),
    )
    if isinstance(result, Refusal):
        return result
    return tuple(parsed)


def _resolve_head(timeout: float | None = None) -> str:
    object_format = _detect_git_object_format(timeout)
    return _resolve_commit("HEAD", timeout, object_format=object_format)


async def _read_git_oid_lines_bounded(
    argv: tuple[str, ...],
    *,
    count_cap: int | None,
    byte_cap: int | None,
    deadline: float,
    object_format: GitObjectFormat = _SHA1_OBJECT_FORMAT,
    input_bytes: bytes | None = None,
    store_row: Callable[[str], bool] | None = None,
) -> tuple[str, ...] | Refusal:
    rows: list[str] = []
    seen: set[str] = set()
    count = 0

    def accept(raw: bytes) -> Refusal | None:
        nonlocal count
        if len(raw) != object_format.hex_length:
            return _refusal("PS-MSG-FRAME", "oid")
        try:
            oid = raw.decode("ascii").lower()
        except UnicodeDecodeError:
            return _refusal("PS-MSG-FRAME", "oid")
        if not object_format.matches(oid) or oid in seen:
            return _refusal("PS-MSG-FRAME", "oid")
        if store_row is not None:
            if not store_row(oid):
                return _refusal("PS-MSG-FRAME", "oid")
        if count_cap is not None and count >= count_cap:
            return _refusal("PS-MSG-LIMIT", "count")
        if store_row is None:
            seen.add(oid)
            rows.append(oid)
            _observe_scan_unit(deadline)
        count += 1
        return None

    result = await _read_git_lines_bounded(
        argv,
        byte_cap=byte_cap,
        line_cap=object_format.hex_length,
        deadline=deadline,
        accepted_codes=frozenset({0}),
        input_bytes=input_bytes,
        on_line=accept,
        frame_reason="oid",
        byte_reason="bytes",
    )
    if isinstance(result, Refusal):
        return result
    return tuple(rows)



def _range_request(
    remote: str, destination: str, source: str | None
) -> RangeRequest | Refusal:
    if not destination:
        return _refusal("PS-MSG-RANGE", "destination")
    effective_source = destination if source is None else source
    if not effective_source:
        return _refusal("PS-MSG-RANGE", "source")
    return RangeRequest(remote, destination, effective_source)


def _revision_stdin(roots: tuple[str, ...], exclusions: tuple[str, ...]) -> bytes:
    """Frame already verified object IDs for the owned, bounded Git stdin feeder."""
    positive = b"".join(oid.encode("ascii") + b"\n" for oid in roots)
    return positive + b"".join(b"^" + oid.encode("ascii") + b"\n" for oid in exclusions)


async def _range_selection(
    request: RangeRequest,
    deadline: float | _ScanInactivity | None = None,
    *,
    history_index: "_HistoryIndex | None" = None,
    compact_graph: bool = False,
) -> RangeSelection | Refusal:
    deadline = deadline if deadline is not None else _new_scan_budget(_SCAN_DEADLINE_SECONDS)
    native_payload = globals().get("__injected_native_push__")
    if native_payload is not None:
        native = _native_push_request(native_payload)
        if isinstance(native, Refusal):
            return native
        if history_index is not None:
            return await _native_commit_range_selection(
                request, native, deadline, history_index, compact_graph=compact_graph,
            )
        with _open_history_index(deadline) as index:
            return await _native_commit_range_selection(request, native, deadline, index)
    try:
        remotes = _run_range_git(
            ["remote"], text=True, timeout=_remaining_seconds(deadline)
        )
    except subprocess.TimeoutExpired:
        return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
    configured = [line for line in remotes.stdout.splitlines() if line]
    if remotes.returncode or request.remote not in configured:
        return _refusal("PS-MSG-RANGE", "remote")
    try:
        object_format = _detect_git_object_format(_remaining_seconds(deadline))
    except subprocess.TimeoutExpired:
        return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
    except (OSError, ValueError):
        return _refusal("PS-MSG-RANGE", "object-format")
    try:
        if _graft_overlay_present(_remaining_seconds(deadline)):
            return _refusal("PS-MSG-RANGE", "graft-overlay")
    except subprocess.TimeoutExpired:
        return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
    except (OSError, ValueError):
        return _refusal("PS-MSG-RANGE", "graft-overlay")
    try:
        tip = _resolve_commit(
            request.source,
            _remaining_seconds(deadline),
            object_format=object_format,
        )
    except subprocess.TimeoutExpired:
        return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
    except (OSError, ValueError):
        return _refusal("PS-MSG-RANGE", "destination")
    try:
        _remaining_seconds(deadline)
        loop_deadline = _loop_scan_deadline(deadline)
    except subprocess.TimeoutExpired:
        return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
    push_destination = await _unique_push_destination(
        request.remote, deadline=loop_deadline
    )
    if isinstance(push_destination, Refusal):
        return push_destination
    destination_oid = await _remote_destination_oid(
        push_destination,
        request.destination,
        deadline=loop_deadline,
        object_format=object_format,
    )
    if isinstance(destination_oid, Refusal):
        return destination_oid
    if destination_oid is None:
        remote_tip_oids = await _remote_ref_tip_oids(
            push_destination,
            deadline=loop_deadline,
            object_format=object_format,
        )
        if isinstance(remote_tip_oids, Refusal):
            return remote_tip_oids
        local_commit_tips = await _local_remote_commit_tip_oids(
            remote_tip_oids,
            deadline=loop_deadline,
            object_format=object_format,
        )
        if isinstance(local_commit_tips, Refusal):
            return local_commit_tips
        exclusions = local_commit_tips
    else:
        exclusions = (destination_oid,)
    revisions = _revision_stdin((tip,), exclusions)
    parent_graph = await _read_parent_graph_bounded(
        _range_git_argv("rev-list", "--parents", "--topo-order", "--stdin"),
        deadline=loop_deadline,
        object_format=object_format,
        input_bytes=revisions,
    )
    if isinstance(parent_graph, Refusal):
        return parent_graph
    commit_ids = tuple(oid for oid, _parents in parent_graph)
    object_ids = await _read_git_oid_lines_bounded(
        _range_git_argv("rev-list", "--objects", "--no-object-names", "--stdin"),
        count_cap=_MAX_OBJECTS,
        byte_cap=object_format.list_byte_cap(_MAX_OBJECTS),
        deadline=loop_deadline,
        object_format=object_format,
        input_bytes=revisions,
    )
    if isinstance(object_ids, Refusal):
        return object_ids
    if commit_ids and not object_ids:
        return _refusal("PS-MSG-COVERAGE", "objects")
    object_set = frozenset(object_ids)
    if any(oid not in object_set for oid in commit_ids):
        return _refusal("PS-MSG-COVERAGE", "commit-object-set")
    return RangeSelection(
        remote=request.remote,
        destination=request.destination,
        source=request.source,
        tip=tip,
        expected_oids=commit_ids,
        object_oids=object_ids,
        object_format=object_format,
        destination_oid=destination_oid,
        expected_parents=parent_graph,
        destination_endpoint_sha256=hashlib.sha256(_native_json_bytes(push_destination)).hexdigest(),
        prior_receiver_roots=exclusions,
    )


def _native_new_same_name_tag(request: NativePushRequest) -> NativePushUpdate | None:
    if not request.receiver_inventory or len(request.updates) != 1:
        return None
    row = request.updates[0]
    zero = "0" * request.object_format.hex_length
    if (row.remote_oid == zero and row.local_oid != zero
            and row.remote_ref.startswith(b"refs/tags/") and row.local_ref == row.remote_ref):
        return row
    return None


async def _native_prior_receiver_roots(
    request: NativePushRequest, deadline: float,
    *, inventory: tuple[RemoteRefTip, ...] | None = None,
) -> tuple[str, ...] | Refusal:
    """Use actual old roots, plus inventory only for a qualified same receiver.

    Prior disclosure is content-addressed; deleting a remote ref afterwards
    cannot make that already disclosed content a new disclosure. This does not
    claim to predict Git's physical pack transfer.
    """
    zero = "0" * request.object_format.hex_length
    prior = tuple(RemoteRefTip(row.remote_ref, row.remote_oid)
                  for row in request.updates if row.remote_oid != zero)
    loop_deadline = _loop_scan_deadline(deadline)
    if request.receiver_scope is not None:
        if request.receiver_inventory or inventory is not None:
            return _refusal("PS-INPUT-REFUSAL", "receiver-scope")
        # The held target-local owner alone supplies its qualified prior roots.
        prior += tuple(RemoteRefTip(b"", oid) for oid in request.receiver_scope.excluded_roots)
    if request.receiver_inventory and inventory is None:
        inventory = await _remote_ref_tip_oids(
            request.endpoint, deadline=loop_deadline, object_format=request.object_format,
            no_redirect=True,
        )
        if isinstance(inventory, Refusal):
            return inventory
    if inventory is not None:
        prior += inventory
    return await _local_remote_commit_tip_oids(
        prior, deadline=loop_deadline, object_format=request.object_format,
        include_object_roots=True,
    )


async def _subtract_receiver_object_intersection(index, prior_roots, object_format, deadline):
    """Git's negative revision walk may retain shared old trees and blobs.

    Compare candidate IDs against positive, qualified receiver reachability
    before binding coverage. Stream object metadata, never old blob contents.
    """
    if not prior_roots or not index.has_object_candidates():
        return None
    tick = _loop_scan_deadline(deadline)
    progress = _VerifiedWorkPhase("receiver-objects", budget=deadline)
    result = await _read_git_oid_lines_bounded(
        _range_git_argv("rev-list", "--objects", "--no-object-names", "--use-bitmap-index", "--stdin"),
        count_cap=None, byte_cap=None, deadline=tick, object_format=object_format,
        input_bytes=_revision_stdin(prior_roots, ()), store_row=progress.observed(index.mark_receiver_object),
    )
    if isinstance(result, Refusal):
        return result
    index.subtract_marked_receiver_objects()
    progress.finish()
    return None


async def _native_push_selection(
    request: NativePushRequest, deadline: float, roots: tuple[str, ...],
    index: "_HistoryIndex | None",
    *, compact_graph: bool = False,
) -> NativePushSelection | Refusal:
    try:
        if _detect_git_object_format(_remaining_seconds(deadline)) != request.object_format:
            return _refusal("PS-MSG-RANGE", "object-format")
        if _graft_overlay_present(_remaining_seconds(deadline)):
            return _refusal("PS-MSG-RANGE", "graft-overlay")
    except subprocess.TimeoutExpired:
        return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
    except (OSError, ValueError):
        return _refusal("PS-MSG-RANGE", "native-repository")
    if not roots:
        return NativePushSelection(request, (), (), request.object_format, ())
    if index is None:
        return _refusal("PS-MSG-READ", "coverage-storage")
    loop = asyncio.get_running_loop()
    loop_deadline = _loop_scan_deadline(deadline)
    candidate = _native_new_same_name_tag(request)
    inventory = None
    if candidate is not None:
        inventory = await _remote_ref_tip_oids(
            request.endpoint, deadline=loop_deadline, object_format=request.object_format,
            no_redirect=True,
        )
        if isinstance(inventory, Refusal):
            return inventory
        if any(tip.refname == candidate.remote_ref for tip in inventory):
            return _refusal("PS-MSG-RANGE", "tag-destination-exists")
    exclusions = await _native_prior_receiver_roots(request, deadline, inventory=inventory)
    if isinstance(exclusions, Refusal):
        return exclusions
    revisions = _revision_stdin(roots, exclusions)
    commit_progress = _VerifiedWorkPhase("commits", budget=deadline)
    parent_graph = await _read_parent_graph_bounded(
        _range_git_argv("rev-list", "--parents", "--topo-order", "--stdin"),
        deadline=loop_deadline, object_format=request.object_format, input_bytes=revisions,
        store_row=commit_progress.observed(index.add_selected_commit),
        indexed_only=compact_graph,
    )
    if isinstance(parent_graph, Refusal):
        return parent_graph
    commit_progress.finish()
    object_progress = _VerifiedWorkPhase("objects", budget=deadline)
    objects = await _read_git_oid_lines_bounded(
        _range_git_argv("rev-list", "--objects", "--no-object-names", "--stdin"),
        count_cap=None if compact_graph or exclusions else _MAX_OBJECTS,
        byte_cap=None if compact_graph or exclusions else request.object_format.list_byte_cap(_MAX_OBJECTS),
        deadline=loop_deadline, object_format=request.object_format, input_bytes=revisions,
        store_row=object_progress.observed(index.add_selected_object),
    )
    if isinstance(objects, Refusal):
        return objects
    object_progress.finish()
    receiver = await _subtract_receiver_object_intersection(index, exclusions, request.object_format, deadline)
    if isinstance(receiver, Refusal):
        return receiver
    if not compact_graph and not index.object_selection_within_limit():
        return _refusal("PS-MSG-LIMIT", "count")
    if not index.selected_commits_covered():
        return _refusal("PS-MSG-COVERAGE", "commit-object-set")
    parent_graph = () if compact_graph else tuple(index.selected_commits())
    objects = index.bind_object_selection() if compact_graph else tuple(index.selected_objects())
    commits = index.bind_commit_selection() if compact_graph else tuple(oid for oid, _parents in parent_graph)
    tag_inventory = None
    if inventory is not None and not commits and len(objects) == len(roots):
        ordered_objects = index.selected_objects() if isinstance(objects, _IndexedObjectSelection) else objects
        if all(oid == root for oid, root in zip_longest(ordered_objects, roots)):
            tag_inventory = inventory
    return NativePushSelection(request, commits, objects, request.object_format, roots, parent_graph,
                               tag_inventory, indexed_parent_graph=compact_graph,
                               prior_receiver_roots=exclusions)


async def _native_commit_range_selection(
    primary: RangeRequest, request: NativePushRequest, deadline: float, index: "_HistoryIndex",
    *, compact_graph: bool = False,
) -> RangeSelection | Refusal:
    """Union newly disclosed actual update graphs for this receiver.

    Unknown roots remain included. Unqualified transports cannot use a
    nominal server's inventory as evidence about a custom receiver.
    """
    object_format = request.object_format
    if _detect_git_object_format(_remaining_seconds(deadline)) != object_format or _graft_overlay_present(_remaining_seconds(deadline)):
        return _refusal("PS-MSG-RANGE", "native-repository")
    zero = "0" * object_format.hex_length
    selected_primary = None
    prior_roots = await _native_prior_receiver_roots(request, deadline)
    if isinstance(prior_roots, Refusal):
        return prior_roots
    progress = _VerifiedWorkPhase("range-selection", budget=deadline)
    for stream, row in enumerate(request.updates, start=1):
        if row.local_oid == zero:
            continue
        try:
            tip = _resolve_commit(row.local_oid, _remaining_seconds(deadline), object_format=object_format)
        except ValueError:
            # Trees and blobs have no V3 commit graph; V4 scans their roots.
            continue
        if selected_primary is None:
            selected_primary = (os.fsdecode(row.remote_ref), tip)
        # Tip resolution must not spend the quiet window and still start Git.
        _remaining_seconds(deadline)
        loop_deadline = _loop_scan_deadline(deadline)
        revisions = _revision_stdin((tip,), prior_roots)
        graph = await _read_parent_graph_bounded(
            _range_git_argv("rev-list", "--parents", "--topo-order", "--stdin"),
            deadline=loop_deadline, object_format=object_format, input_bytes=revisions,
            store_row=progress.observed(lambda oid, parents: index.add_selected_commit(oid, parents, stream=stream)),
            indexed_only=compact_graph,
        )
        if isinstance(graph, Refusal):
            return graph
        selected_objects = await _read_git_oid_lines_bounded(
            _range_git_argv("rev-list", "--objects", "--no-object-names", "--stdin"),
            count_cap=None if compact_graph or prior_roots else _MAX_OBJECTS,
            byte_cap=None if compact_graph or prior_roots else object_format.list_byte_cap(_MAX_OBJECTS),
            deadline=loop_deadline, object_format=object_format, input_bytes=revisions,
            store_row=progress.observed(lambda oid: index.add_selected_object(oid, stream=stream)),
        )
        if isinstance(selected_objects, Refusal):
            return selected_objects
    progress.finish()
    if selected_primary != (primary.destination, primary.source):
        return _refusal("PS-MSG-RANGE", "native-primary")
    receiver = await _subtract_receiver_object_intersection(index, prior_roots, object_format, deadline)
    if isinstance(receiver, Refusal):
        return receiver
    if not compact_graph and not index.object_selection_within_limit():
        return _refusal("PS-MSG-LIMIT", "count")
    if not index.selected_commits_covered():
        return _refusal("PS-MSG-COVERAGE", "commit-object-set")
    parents = () if compact_graph else tuple(index.selected_commits())
    commits = index.bind_range_commit_selection() if compact_graph else tuple(oid for oid, _ in parents)
    objects = (index.bind_object_selection(sorted_ids=True) if compact_graph
               else tuple(index.selected_objects(sorted_ids=True)))
    return RangeSelection(primary.remote, primary.destination, primary.source,
        primary.source, commits, objects,
        object_format, expected_parents=parents, indexed_parent_graph=compact_graph,
        prior_receiver_roots=prior_roots)


def _parse_batch_header(
    header: bytes, expected_oid: str, expected_type: str
) -> int | Refusal:
    parsed = _parse_batch_frame_header(header, expected_oid, expected_type)
    return parsed if isinstance(parsed, Refusal) else parsed[1]


def _parse_batch_frame_header(
    header: bytes, expected_oid: str, expected_type: str | None
) -> tuple[str, int] | Refusal:
    expected = expected_oid.encode("ascii")
    if header == expected + b" missing":
        return _refusal("PS-MSG-READ", "missing")
    parts = header.split(b" ")
    if len(parts) != 3:
        return _refusal("PS-MSG-FRAME", "header")
    raw_oid, raw_type, raw_length = parts
    if raw_oid != expected:
        return _refusal("PS-MSG-FRAME", "identity")
    try:
        object_type = raw_type.decode("ascii")
    except UnicodeDecodeError:
        return _refusal("PS-MSG-FRAME", "type")
    if object_type not in {"commit", "tree", "blob", "tag"}:
        return _refusal("PS-MSG-FRAME", "type")
    if expected_type is not None and object_type != expected_type:
        return _refusal("PS-MSG-FRAME", "identity")
    try:
        length = int(raw_length)
    except ValueError:
        return _refusal("PS-MSG-FRAME", "length")
    if length < 0:
        return _refusal("PS-MSG-FRAME", "length")
    return object_type, length


def _parse_batch_check_frame(
    header: bytes,
    requested_name: str,
    object_format: GitObjectFormat,
    *,
    require_identity: bool,
) -> ObjectClassification | Refusal:
    try:
        requested = requested_name.encode("ascii")
    except UnicodeEncodeError:
        return _refusal("PS-MSG-FRAME", "batch-check-request")
    if header == requested + b" missing":
        return ObjectClassification(requested_name, None, None)
    parts = header.split(b" ")
    if len(parts) != 3:
        return _refusal("PS-MSG-FRAME", "batch-check-header")
    raw_oid, raw_type, raw_length = parts
    try:
        returned_oid = raw_oid.decode("ascii").lower()
        object_type = raw_type.decode("ascii")
        length = int(raw_length)
    except (UnicodeDecodeError, ValueError):
        return _refusal("PS-MSG-FRAME", "batch-check-header")
    if (
        not object_format.matches(returned_oid)
        or object_type not in {"commit", "tree", "blob", "tag"}
        or length < 0
    ):
        return _refusal("PS-MSG-FRAME", "batch-check-header")
    if require_identity and returned_oid != requested_name:
        return _refusal("PS-MSG-FRAME", "batch-check-identity")
    return ObjectClassification(requested_name, returned_oid, object_type)


@dataclass(frozen=True)
class _ReaderFinalizerResult:
    refusal: Refusal | None
    child: ChildObservation
    stdin: TransportObservation
    stdout: TransportObservation
    cleanup_errors: tuple[str, ...]


_GIT_CONTENT_BATCH = 64


@dataclass(frozen=True)
class _VerifiedBlobInventory:
    """Evidence for graph inventory only; not path classification or push permission."""
    returned_oid: str
    size: int
    content_sha256: bytes
    binary: bool
    object_type = "blob"

@dataclass(frozen=True)
class _VerifiedTreeInventory:
    """One complete frame, admitted to the scan-owned index after its digest."""
    returned_oid: str
    size: int
    count: int
    db: sqlite3.Connection
    object_type = "tree"

    def __reversed__(self) -> Iterator[TreeEntry]:
        remaining = self.count
        for ordinal, kind, name, oid, mode in self.db.execute(
            "SELECT ordinal, kind, name, object, mode FROM verified_tree_entry "
            "WHERE tree=? ORDER BY ordinal DESC", (self.returned_oid,),
        ):
            remaining -= 1
            if remaining != ordinal:
                raise sqlite3.DatabaseError("streamed tree order")
            yield TreeEntry(kind, name, oid, mode)
        if remaining:
            raise sqlite3.DatabaseError("streamed tree cardinality")


class _BlobStageStorageError(OSError):
    """An owned stage failed; do not misreport it as an interrupted Git child."""

def _stage_storage(call, *args):
    try:
        return call(*args)
    except (OSError, ValueError) as exc:
        raise _BlobStageStorageError from exc

def _open_private_blob_stage(root: Path) -> BinaryIO:
    # The caller owns the admission of an existing private, stable local
    # scratch root. Path syntax is not that admission; never select a fallback.
    if not root.is_absolute() or root == root.parent:
        raise ValueError("expected an admitted scratch directory")
    if os.name != "nt":
        file = tempfile.TemporaryFile(mode="w+b", buffering=0, dir=root)
        try:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 0:
                raise OSError("scratch cannot provide anonymous staging")
        except BaseException:
            file.close()
            raise
        return file

    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    final_name = kernel.GetFinalPathNameByHandleW
    final_name.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    final_name.restype = wintypes.DWORD

    access = 0x80000000 | 0x40000000 | 0x00010000  # GENERIC_READ | GENERIC_WRITE | DELETE
    flags = 0x04000000 | 0x00200000 | 0x80  # DELETE_ON_CLOSE | OPEN_REPARSE_POINT | NORMAL
    leaf = root / ("orche-raw-" + secrets.token_hex(16))
    handle = create(str(leaf), access, 0, None, 1, flags, None)  # exclusive, CREATE_NEW
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        # VOLUME_NAME_GUID is unavailable on network shares. Check the live
        # handle, not the input spelling, before any blob bytes can be written.
        if not final_name(handle, None, 0, 1):
            raise ctypes.WinError(ctypes.get_last_error())
        fd = msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY | os.O_NOINHERIT)
    except BaseException:
        close(handle)
        raise
    try:
        return os.fdopen(fd, "w+b", buffering=0)
    except BaseException:
        os.close(fd)
        raise

def _write_raw_stage_chunk(file: BinaryIO, chunk: bytes) -> None:
    remaining = memoryview(chunk)
    while remaining:
        written = file.write(remaining)
        if written is None or not 0 < written <= len(remaining):
            raise OSError("invalid raw stage write")
        remaining = remaining[written:]

class _RawBlobView:
    """Read-only borrowed cursor; never exposes the descriptor or a path."""

    def __init__(self, file: BinaryIO, size: int, lock):
        self._file = file
        self._size = size
        self._lock = lock
        self._position = 0

    def _live_file(self) -> BinaryIO:
        file = self._file
        if file is None or file.closed:
            raise ValueError("closed raw stage view")
        return file

    def close(self) -> None:
        with self._lock:
            self._file = None

    def writable(self) -> bool:
        return False

    def write(self, data):
        raise UnsupportedOperation("raw stage is read-only")

    def tell(self) -> int:
        with self._lock:
            self._live_file()
            return self._position

    def seek(self, offset: int, whence: int = os.SEEK_SET) -> int:
        with self._lock:
            self._live_file()
            base = {os.SEEK_SET: 0, os.SEEK_CUR: self._position, os.SEEK_END: self._size}
            if whence not in base:
                raise ValueError("invalid raw stage whence")
            position = base[whence] + operator.index(offset)
            if not 0 <= position <= self._size:
                raise ValueError("raw stage seek out of bounds")
            self._position = position
            return position

    def read(self, size: int) -> bytes:
        count = operator.index(size)
        if count < 0:
            raise UnsupportedOperation("raw stage requires a bounded read")
        with self._lock:
            file = self._live_file()
            count = min(count, self._size - self._position, _READ_CHUNK_BYTES)
            if not count:
                return b""
            try:
                file.seek(self._position)
                data = file.read(count)
                if not data:
                    raise OSError("raw stage ended before its verified size")
            except OSError as exc:
                raise _HistoryProcessRefusal(_refusal("PS-MSG-READ", "blob-stage-storage")) from exc
            self._position += len(data)
            return data

@dataclass(frozen=True)
class _VerifiedRawBlobStage(_VerifiedBlobInventory):
    """Exact raw attachment to one verified frame, scoped to its owner context."""

    _file: BinaryIO = field(repr=False, compare=False)
    _lock: object = field(default_factory=threading.Lock, init=False, repr=False, compare=False)

    @contextmanager
    def open_view(self) -> Iterator[_RawBlobView]:
        if self._file.closed:
            raise ValueError("closed raw stage")
        cursor = _RawBlobView(self._file, self.size, self._lock)
        try:
            yield cursor
        finally:
            cursor.close()


class _AsyncGitObjectReader:
    """One owned asynchronous `git cat-file --batch-command` session.

    The reader owns the child and all three pipe transitions. Every request is
    bounded by one monotonic deadline; the caller owns exactly one finalizer.
    """

    def __init__(
        self,
        *,
        argv: tuple[str, ...] | None = None,
        request_timeout: float | None = None,
        settle_timeout: float = OBJECT_REAP_ATTEMPT_SECONDS,
        buffered: bool = False,
    ) -> None:
        if buffered and argv is not None:
            raise ValueError("buffered object acquisition requires the built-in command")
        self._command_mode = argv is None
        self.buffered = buffered
        flags = ("--batch-command", "--buffer") if buffered else ("--batch-command",)
        self._argv = _range_git_argv("cat-file", *flags) if argv is None else argv
        self._planned_acquisition = None
        self._pending_contents = deque()
        self._request_timeout = request_timeout
        self._settle_timeout = settle_timeout
        self._process: asyncio.subprocess.Process | None = None
        self._process_group_owner: PosixProcessGroupOwnerV1 | None = None
        self._direct_observation: _AsyncioDirectProcessObservation | None = None
        self._poisoned = False
        self._state = ReaderState.CREATED
        self._finalizer_task: asyncio.Task[_ReaderFinalizerResult] | None = None
        self._reap_certificate: ReaderReapCertificate | None = None
        self._attempts_used = 0
        self._session_id = f"reader-session:{id(self)}"
        self._verified_inventory: _VerifiedBlobInventory | _VerifiedTreeInventory | None = None

    @property
    def process(self) -> asyncio.subprocess.Process | None:
        return self._process

    @property
    def state(self) -> ReaderState:
        return self._state

    @property
    def is_finalized(self) -> bool:
        return self._state is ReaderState.REAPED

    @property
    def reap_certificate(self) -> ReaderReapCertificate | None:
        return self._reap_certificate

    async def start(self) -> Refusal | None:
        if self._process is not None or self._state is not ReaderState.CREATED:
            return _refusal("PS-MSG-READ", "reader-state")
        try:
            (
                self._process,
                self._process_group_owner,
                self._direct_observation,
            ) = await _create_owned_async_process(
                self._argv,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError, WindowsJobError):
            self._state = ReaderState.SPAWN_FAILED
            return _refusal("PS-MSG-SPAWN", "spawn")
        if self._process.stdin is None or self._process.stdout is None:
            self._poisoned = True
            self._state = ReaderState.REAP_PENDING
            return _refusal("PS-MSG-READ", "pipe")
        self._state = ReaderState.ACTIVE
        return None

    def _request_deadline(self, scan_deadline: float | _ScanInactivity | None) -> float:
        now = asyncio.get_running_loop().time()
        if isinstance(scan_deadline, _ScanInactivity):
            scan_deadline = now + scan_deadline.remaining()
        if scan_deadline is None:
            budget = (
                self._request_timeout
                if self._request_timeout is not None else _OBJECT_REQUEST_TIMEOUT_SECONDS
            )
            deadline = now + budget
        elif not math.isfinite(scan_deadline):
            raise asyncio.TimeoutError
        elif self._request_timeout is None:
            deadline = scan_deadline
        else:
            deadline = min(scan_deadline, now + self._request_timeout)
        if not math.isfinite(deadline) or deadline <= now:
            raise asyncio.TimeoutError
        return deadline

    async def _within(self, awaitable, deadline: float):
        remaining = _time_left(deadline, asyncio.get_running_loop().time)
        if remaining <= 0:
            close = getattr(awaitable, "close", None)
            if callable(close):
                close()
            raise asyncio.TimeoutError
        return await asyncio.wait_for(awaitable, timeout=remaining)

    def plan_acquisition(self, targets) -> None:
        if not self.buffered or self._planned_acquisition is not None or self._pending_contents:
            raise ValueError("buffered acquisition state")
        self._planned_acquisition = iter(targets)

    def finish_acquisition(self) -> None:
        if not self.buffered or self._pending_contents:
            raise ValueError("buffered acquisition still has pending replies")
        if self._planned_acquisition is None:
            return
        remaining = next(self._planned_acquisition, None)
        if remaining is not None:
            self._planned_acquisition = chain((remaining,), self._planned_acquisition)
            raise ValueError("buffered acquisition still has unissued requests")
        self._planned_acquisition = None

    async def _write_contents(self, oid, expected_type, process, deadline) -> bool:
        if not self.buffered:
            prefix = b"contents " if self._command_mode else b""
            process.stdin.write(prefix + oid.encode("ascii") + b"\n")
            await self._within(process.stdin.drain(), deadline)
            return True
        if not self._pending_contents:
            # A queue size is a transport choice, not a scan-size limit.
            batch = tuple(islice(self._planned_acquisition, _GIT_CONTENT_BATCH)) if self._planned_acquisition is not None else ()
            if not batch:
                self._planned_acquisition = None
                batch = ((oid, expected_type),)
            self._pending_contents.extend(batch)
            wire = b"".join(b"contents " + key.encode("ascii") + b"\n" for key, _ in batch)
            process.stdin.write(wire + b"flush\n")
            await self._within(process.stdin.drain(), deadline)
        return self._pending_contents.popleft() == (oid, expected_type)

    async def _wide_tree(self, reader, oid, length, object_format, tree_index, deadline):
        digest = _git_object_digest(object_format, "tree", length)
        with tree_index.stream_tree(oid, object_format) as stage:
            remaining = length
            while remaining:
                chunk = await self._within(reader.readexactly(min(remaining, _READ_CHUNK_BYTES)), deadline)
                remaining -= len(chunk)
                digest.update(chunk)
                failure = stage.feed(chunk)
                if failure is not None:
                    return failure
            if await self._within(reader.readexactly(1), deadline) != b"\n":
                return _refusal("PS-MSG-FRAME", "record-delimiter")
            if stage.pending:
                return _refusal("PS-MSG-FRAME", "tree")
            if digest.hexdigest() != oid:
                return _refusal("PS-MSG-COVERAGE", "object-content-identity")
            return stage.seal(length)

    async def read(
        self,
        oid: str,
        expected_type: str | None,
        *,
        scan_deadline: float | _ScanInactivity | None = None,
        blob_index_format: GitObjectFormat | None = None,
        raw_stage: BinaryIO | None = None,
        tree_index: "_HistoryIndex | None" = None,
    ) -> ObjectReadSuccess | _VerifiedBlobInventory | _VerifiedTreeInventory | Refusal:
        process = self._process
        if (
            self._poisoned
            or self._state is not ReaderState.ACTIVE
            or process is None
            or process.stdin is None
            or process.stdout is None
        ):
            return _refusal("PS-MSG-READ", "reader-state")
        if raw_stage is not None and (expected_type != "blob" or blob_index_format is None):
            return _refusal("PS-MSG-READ", "blob-stage-reader")
        try:
            deadline = self._request_deadline(scan_deadline)
            if not await self._write_contents(oid, expected_type, process, deadline):
                self._poisoned = True
                return _refusal("PS-MSG-COVERAGE", "object-set")
            header = await self._within(process.stdout.readline(), deadline)
            if not header.endswith(b"\n"):
                self._poisoned = True
                return _refusal("PS-MSG-FRAME", "header-delimiter")
            parsed = _parse_batch_frame_header(header[:-1], oid, expected_type)
            if isinstance(parsed, Refusal):
                self._poisoned = True
                return parsed
            object_type, length = parsed
            if (object_type == "tree" and length > _MAX_COMMIT_TREE_BYTES
                    and tree_index is not None and blob_index_format is not None):
                admitted = await self._wide_tree(
                    process.stdout, oid, length, blob_index_format, tree_index, deadline,
                )
                if isinstance(admitted, Refusal):
                    self._poisoned = True
                else:
                    self._verified_inventory = admitted
                return admitted
            inventory = object_type == "blob" and blob_index_format is not None
            if inventory:
                git_digest = _git_object_digest(blob_index_format, object_type, length)
                raw_digest = hashlib.sha256()
                binary = False
                if raw_stage is not None:
                    # Stage one exact frame; the owner checks its final extent before borrowing.
                    _stage_storage(raw_stage.seek, 0)
            else:
                size_cap = _MAX_BLOB_BYTES if object_type == "blob" else _MAX_COMMIT_TREE_BYTES
                if length > size_cap:
                    self._poisoned = True
                    return _refusal("PS-MSG-LIMIT", f"{object_type}-bytes")
                body = BytesIO()
            remaining = length
            while remaining:
                chunk = await self._within(
                    process.stdout.readexactly(min(remaining, _READ_CHUNK_BYTES)),
                    deadline,
                )
                if inventory:
                    if raw_stage is not None:
                        _stage_storage(_write_raw_stage_chunk, raw_stage, chunk)
                    git_digest.update(chunk)
                    raw_digest.update(chunk)
                    binary = binary or _is_binary(chunk)
                else:
                    body.write(chunk)
                remaining -= len(chunk)
            delimiter = await self._within(process.stdout.readexactly(1), deadline)
            if delimiter != b"\n":
                self._poisoned = True
                return _refusal("PS-MSG-FRAME", "record-delimiter")
            if inventory:
                if git_digest.hexdigest() != oid:
                    self._poisoned = True
                    return _refusal("PS-MSG-COVERAGE", "object-content-identity")
                self._verified_inventory = _VerifiedBlobInventory(oid, length, raw_digest.digest(), binary)
                return self._verified_inventory
            return ObjectReadSuccess(oid, oid, object_type, body.getvalue())
        except sqlite3.Error:
            self._poisoned = True
            if scan_deadline is not None and _time_left(scan_deadline) <= 0:
                return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
            return _refusal("PS-MSG-READ", "coverage-storage")
        except _BlobStageStorageError:
            self._poisoned = True
            return _refusal("PS-MSG-READ", "blob-stage-storage")
        except asyncio.TimeoutError:
            self._poisoned = True
            return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
        except asyncio.CancelledError:
            self._poisoned = True
            return _refusal("PS-MSG-READ", "cancelled")
        except asyncio.IncompleteReadError:
            self._poisoned = True
            return _refusal("PS-MSG-READ", "short-read")
        except (BrokenPipeError, ConnectionError, OSError, ValueError, UnicodeError):
            self._poisoned = True
            return _refusal("PS-MSG-READ", "pipe")

    async def classify(
        self,
        object_name: str,
        *,
        object_format: GitObjectFormat,
        require_identity: bool = True,
        scan_deadline: float | None = None,
    ) -> ObjectClassification | Refusal:
        process = self._process
        if (
            self._poisoned
            or self._state is not ReaderState.ACTIVE
            or process is None
            or process.stdin is None
            or process.stdout is None
        ):
            return _refusal("PS-MSG-READ", "reader-state")
        try:
            encoded_name = object_name.encode("ascii")
        except UnicodeEncodeError:
            return _refusal("PS-MSG-FRAME", "batch-check-request")
        if (
            not encoded_name
            or len(encoded_name) > object_format.hex_length + len("^{commit}")
            or b"\0" in encoded_name
            or b"\n" in encoded_name
            or b"\r" in encoded_name
        ):
            return _refusal("PS-MSG-FRAME", "batch-check-request")
        try:
            deadline = self._request_deadline(scan_deadline)
            process.stdin.write((b"info " if self._command_mode else b"") + encoded_name + b"\n")
            await self._within(process.stdin.drain(), deadline)
            header = await self._within(process.stdout.readline(), deadline)
            if not header.endswith(b"\n") or len(header) > 256:
                self._poisoned = True
                return _refusal("PS-MSG-FRAME", "batch-check-delimiter")
            parsed = _parse_batch_check_frame(
                header[:-1],
                object_name,
                object_format,
                require_identity=require_identity,
            )
            if isinstance(parsed, Refusal):
                self._poisoned = True
            return parsed
        except asyncio.TimeoutError:
            self._poisoned = True
            return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
        except asyncio.CancelledError:
            self._poisoned = True
            return _refusal("PS-MSG-READ", "cancelled")
        except (BrokenPipeError, ConnectionError, OSError, ValueError, UnicodeError):
            self._poisoned = True
            return _refusal("PS-MSG-READ", "pipe")

    async def _discard_stdout(self, deadline: float) -> tuple[bool, bool]:
        """Drain fixed chunks to EOF without retaining child output."""
        process = self._process
        if process is None or process.stdout is None:
            return True, False
        observed_data = False
        try:
            while True:
                chunk = await self._within(
                    process.stdout.read(_READ_CHUNK_BYTES), deadline
                )
                if not chunk:
                    return True, observed_data
                observed_data = True
        except (asyncio.TimeoutError, OSError, RuntimeError, ValueError):
            return False, observed_data

    async def _drive_finalizer(self) -> _ReaderFinalizerResult:
        process = self._process
        loop = asyncio.get_running_loop()
        now = loop.time()
        if process is None:
            absent_child = ChildObservation("not-created", None, False, now)
            absent_transport = TransportObservation("not-created", "absent", True, None, now)
            return _ReaderFinalizerResult(None, absent_child, absent_transport, absent_transport, ())
        self._attempts_used += 1
        self._state = ReaderState.FINALIZING
        deadline = loop.time() + self._settle_timeout
        io_deadline = time.monotonic() + self._settle_timeout
        errors: list[str] = []
        child_identity = f"pid:{process.pid}"
        writer = process.stdin

        async def finish_stdin() -> TransportObservation:
            if writer is None:
                return TransportObservation("not-owned", "absent", True, None, loop.time())
            try:
                writer.close()
                await self._within(writer.wait_closed(), deadline)
            except Exception:
                errors.append("stdin-close")
                return TransportObservation("owned", "unobserved", False, "stdin-close", loop.time())
            return TransportObservation("owned", "input-closed", True, None, loop.time())

        # A buffered input close can depend on the child exiting. Initiate
        # both at once, then join all observations before claiming cleanup.
        stdin_task = asyncio.create_task(finish_stdin())
        stdout = TransportObservation(
            "not-owned" if process.stdout is None else "owned",
            "absent" if process.stdout is None else "unobserved",
            process.stdout is None,
            None,
            loop.time(),
        )
        drain_task = (
            asyncio.create_task(self._discard_stdout(deadline))
            if process.stdout is not None
            else None
        )
        try:
            terminal = await _settle_owned_async_process(
                process,
                self._process_group_owner,
                self._direct_observation,
                max(0.0, deadline - loop.time()),
                close_io=False,
            )
        except Exception:
            terminal = False
        stdin = await stdin_task
        if not terminal:
            errors.append("group-settle")
        child = ChildObservation(
            child_identity,
            process.returncode,
            terminal and process.returncode is not None,
            loop.time(),
        )
        if drain_task is not None:
            try:
                drained, trailing = await asyncio.shield(drain_task)
                if not drained:
                    errors.append("stdout-drain")
                    stdout = TransportObservation(
                        "owned", "unobserved", False, "stdout-drain", loop.time()
                    )
                elif trailing and not self._poisoned:
                    errors.append("stdout-trailing")
                    stdout = TransportObservation(
                        "owned", "output-eof", True, None, loop.time()
                    )
                else:
                    stdout = TransportObservation(
                        "owned", "output-eof", True, None, loop.time()
                    )
            except Exception:
                if not drain_task.done():
                    drain_task.cancel()
                errors.append("stdout-drain")
                stdout = TransportObservation(
                    "owned", "unobserved", False, "stdout-drain", loop.time()
                )
        if isinstance(process, _WindowsOwnedAsyncProcess):
            if not await process.close_io(io_deadline):
                errors.append("pipe-close")
        if child.terminal_observed and stdin.observed and stdout.observed:
            return _ReaderFinalizerResult(None, child, stdin, stdout, tuple(errors))
        self._state = ReaderState.REAP_PENDING
        return _ReaderFinalizerResult(
            _refusal("PS-MSG-REAP", "unreaped"), child, stdin, stdout, tuple(errors)
        )

    async def finalize(self) -> Refusal | None:
        if self._state is ReaderState.REAPED:
            return None
        if self._state is ReaderState.SPAWN_FAILED:
            return None
        if self._attempts_used >= OBJECT_REAP_MAX_ATTEMPTS:
            return _refusal("PS-MSG-REAP", "unreaped")
        if self._finalizer_task is None or self._finalizer_task.done():
            self._finalizer_task = asyncio.create_task(self._drive_finalizer())
        task = self._finalizer_task
        result, caller_cancelled = await _await_owned_task(task)
        task_tick = asyncio.get_running_loop().time()
        task_identity = f"task:{id(task)}"
        finalizer = FinalizerObservation(
            task_identity, task.done() and not task.cancelled(), task.cancelled(),
            task.exception() is not None if task.done() and not task.cancelled() else False,
            task_tick,
        )
        participant_max = max(
            result.child.observed_at_monotonic_tick,
            result.stdin.observed_at_monotonic_tick,
            result.stdout.observed_at_monotonic_tick,
            finalizer.observed_at_monotonic_tick,
        )
        verified_tick = max(asyncio.get_running_loop().time(), participant_max + 1e-9)
        certificate = ReaderReapCertificate(
            self._session_id, self._attempts_used, result.child.identity, task_identity,
            result.child, result.stdin, result.stdout, finalizer, result.cleanup_errors,
            verified_tick, ReaderState.REAPED,
        )
        if certificate.complete:
            self._state = ReaderState.REAPED
            self._reap_certificate = certificate
        else:
            self._state = ReaderState.REAP_PENDING
        if caller_cancelled:
            return _refusal("PS-MSG-READ", "cancelled")
        return result.refusal if self._state is not ReaderState.REAPED else None


ObjectReaderSession = _AsyncGitObjectReader


def _decode_commit_message(raw: bytes) -> DecodedMessage | Refusal:
    separator = raw.find(b"\n\n")
    if separator < 0:
        return _refusal("PS-MSG-FRAME", "commit-separator")
    headers = raw[:separator].splitlines()
    message = raw[separator + 2:]
    if len(message) > _MAX_MESSAGE_BYTES:
        return _refusal("PS-MSG-LIMIT", "message")
    declared: bytes | None = None
    for header in headers:
        if header.lower().startswith(b"encoding "):
            if declared is not None:
                return _refusal("PS-MSG-DECODE", "encoding")
            declared = header[9:].strip().lower()
    if declared not in (None, b"utf-8", b"utf8"):
        return _refusal("PS-MSG-DECODE", "encoding")
    try:
        return DecodedMessage(message.decode("utf-8", "strict"))
    except UnicodeDecodeError:
        return _refusal("PS-MSG-DECODE", "utf8")


def _decode_commit_record(
    raw: bytes,
    object_format: GitObjectFormat = _SHA1_OBJECT_FORMAT,
) -> CommitRecord | Refusal:
    decoded = _decode_commit_message(raw)
    if isinstance(decoded, Refusal):
        return decoded
    separator = raw.find(b"\n\n")
    headers = raw[:separator].splitlines()
    trees: list[str] = []
    parents: list[str] = []
    for header in headers:
        if header.startswith(b"tree "):
            target = trees
            value = header[5:]
        elif header.startswith(b"parent "):
            target = parents
            value = header[7:]
        else:
            continue
        try:
            oid = value.decode("ascii").lower()
        except UnicodeDecodeError:
            return _refusal("PS-MSG-FRAME", "commit-header")
        if not object_format.matches(oid):
            return _refusal("PS-MSG-FRAME", "commit-header")
        target.append(oid)
    if len(trees) != 1:
        return _refusal("PS-MSG-FRAME", "commit-tree")
    return CommitRecord(trees[0], tuple(parents), decoded)


def _decode_tag_target(raw: bytes, object_format: GitObjectFormat) -> tuple[str, str] | Refusal:
    separator = raw.find(b"\n\n")
    if separator < 0:
        return _refusal("PS-MSG-FRAME", "tag-separator")
    headers = raw[:separator].split(b"\n")
    values = {key: [line[len(key) + 1:] for line in headers if line.startswith(key + b" ")]
              for key in (b"object", b"type", b"tag")}
    if any(len(rows) != 1 for rows in values.values()) or not values[b"tag"][0]:
        return _refusal("PS-MSG-FRAME", "tag-header")
    try:
        oid, kind = values[b"object"][0].decode("ascii"), values[b"type"][0].decode("ascii")
    except UnicodeDecodeError:
        return _refusal("PS-MSG-FRAME", "tag-header")
    if not object_format.matches(oid) or kind not in {"tag", "commit", "tree", "blob"}:
        return _refusal("PS-MSG-FRAME", "tag-target")
    return oid, kind


def _decode_tree_entry(mode: bytes, name: bytes, raw_oid: bytes) -> TreeEntry | Refusal:
    if b"/" in name or not name:
        return _refusal("PS-MSG-FRAME", "tree-path")
    if mode in {b"100644", b"100755", b"120000"}:
        kind = "blob"
    elif mode in {b"40000", b"040000"}:
        kind = "tree"
    elif mode == b"160000":
        kind = "gitlink"
    else:
        return _refusal("PS-MSG-FRAME", "tree-mode")
    return TreeEntry(kind, name, raw_oid.hex(), mode.decode("ascii"))


def _parse_tree(
    raw: bytes,
    object_format: GitObjectFormat = _SHA1_OBJECT_FORMAT,
) -> tuple[TreeEntry, ...] | Refusal:
    entries: list[TreeEntry] = []
    offset = 0
    while offset < len(raw):
        space = raw.find(b" ", offset)
        nul = raw.find(b"\0", space + 1 if space >= 0 else offset)
        oid_end = nul + 1 + object_format.raw_length
        if space <= offset or nul <= space + 1 or oid_end > len(raw):
            return _refusal("PS-MSG-FRAME", "tree")
        mode = raw[offset:space]
        name = raw[space + 1:nul]
        row = _decode_tree_entry(mode, name, raw[nul + 1:oid_end])
        if isinstance(row, Refusal):
            return row
        entries.append(row)
        offset = oid_end
    return tuple(entries)


def _append_findings(target: list[Finding], rows: Iterable[Finding]) -> None:
    remaining = _MAX_FINDINGS - len(target)
    if remaining > 0:
        target.extend(list(rows)[:remaining])



def _scan_tree_path(
    path: bytes, tree_oid: str, find_machine_paths, findings: list[Finding],
    review_capture, clean_paths: OrderedDict[bytes, None],
) -> None:
    # The scope owner still records every tree/path pair. Only clean lexical
    # results can be reused: tree identity affects finding locators, and review
    # capture has per-occurrence effects. A truncated display proves nothing.
    if review_capture is None and path in clean_paths:
        clean_paths.move_to_end(path)
        return
    kind = "tree-path"
    decoded_path = path.decode("utf-8", "surrogateescape")
    names = _filename_findings(decoded_path, kind)
    _append_findings(findings, names)
    if review_capture is not None:
        review_capture.metadata(decoded_path, kind, find_machine_paths)
        if names:
            review_capture.unsupported.add("filename-finding")
    room = max(0, _MAX_FINDINGS - len(findings))
    contents = _content_hits(
        decoded_path, tree_oid, find_machine_paths, subject_kind=kind, max_findings=room,
    )
    _append_findings(findings, contents)
    if review_capture is None and room and not (names or contents):
        clean_paths[path] = None
        if len(clean_paths) > 4096:
            clean_paths.popitem(last=False)


def _subject_set_digest(subjects: Iterable[tuple[str, bytes, str]]) -> str:
    rows = (
        _length_frame(commit.encode("ascii"))
        + _length_frame(path)
        + _length_frame(blob.encode("ascii"))
        for commit, path, blob in subjects
    )
    return _digest_frames(b"subject-set", rows)


def _path_set_digest(paths: Iterable[tuple[str, bytes]]) -> str:
    rows = (
        _length_frame(blob.encode("ascii")) + _length_frame(path)
        for blob, path in paths
    )
    return _digest_frames(b"path-set", rows)


def _confirm_tip(
    initial_tip: str,
    resolver: Callable[[float | None], str],
    timeout: float | None = None,
) -> Refusal | None:
    try:
        final_tip = resolver(timeout).lower()
    except subprocess.TimeoutExpired:
        return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
    except Exception:
        return _refusal("PS-MSG-TIP-CHANGED", "destination")
    if final_tip != initial_tip:
        return _refusal("PS-MSG-TIP-CHANGED", "destination")
    return None


def _build_coverage_proof(
    expected_oids: Iterable[str],
    requested_oids: Iterable[str],
    acquired_oids: Iterable[str],
    scanned_message_oids: Iterable[str],
    *,
    allow_empty: bool = False,
) -> CoverageProof | Refusal:
    expected = tuple(expected_oids)
    requested = tuple(requested_oids)
    acquired = tuple(acquired_oids)
    scanned = tuple(scanned_message_oids)
    expected_counter = Counter(expected)
    requested_counter = Counter(requested)
    acquired_counter = Counter(acquired)
    scanned_counter = Counter(scanned)
    exact = Counter({oid: 1 for oid in expected})
    if (
        (not expected and not allow_empty)
        or
        expected_counter != exact
        or requested_counter != exact
        or acquired_counter != exact
        or scanned_counter != exact
        or not (len(expected) == len(requested) == len(acquired) == len(scanned))
    ):
        return _refusal("PS-MSG-COVERAGE", "multiplicity")
    # Equality above proves all four canonical multiplicity tables identical.
    counter_rows = tuple(sorted(exact.items()))
    return CoverageProof(
        expected, requested, acquired, scanned,
        counter_rows, counter_rows, counter_rows, counter_rows,
        len(expected), len(requested), len(acquired), len(scanned),
        _coverage_digest(scanned),
    )


def _finalize_range_outcome(
    pending: ScanOutcome,
    finalization: Refusal | None,
    certificate: ReaderReapCertificate | None = None,
) -> ScanOutcome:
    if finalization is not None:
        return ScanOutcome(
            "refusal",
            pending.mode,
            refusal=_with_initial_refusal(finalization, pending.refusal),
            selection=pending.selection,
            native_selection=pending.native_selection,
        )
    if certificate is None:
        if pending.kind == "refusal" and pending.refusal is not None and pending.refusal.failure_id in {
            "PS-MSG-RANGE", "PS-MSG-SPAWN", "PS-MSG-COVERAGE"
        }:
            return pending
        return ScanOutcome(
            "refusal", pending.mode,
            refusal=_with_initial_refusal(_refusal("PS-MSG-REAP", "certificate"), pending.refusal),
            selection=pending.selection,
            native_selection=pending.native_selection,
        )
    if not certificate.complete:
        return ScanOutcome(
            "refusal", pending.mode,
            refusal=_with_initial_refusal(_refusal("PS-MSG-REAP", "certificate"), pending.refusal),
            selection=pending.selection,
            native_selection=pending.native_selection,
        )
    return replace(pending, reap_certificate=certificate)


async def _finalize_reader(reader: _AsyncGitObjectReader) -> Refusal | None:
    """Reap one owned reader without allowing cleanup errors to escape."""
    try:
        return await reader.finalize()
    except asyncio.CancelledError:
        return _refusal("PS-MSG-REAP", "cancelled")
    except Exception:
        return _refusal("PS-MSG-REAP", "unexpected")


def _tree_traversal_guard(
    *,
    deadline: float,
    frontier: int,
) -> Refusal | None:
    if _time_left(deadline, asyncio.get_running_loop().time) <= 0:
        return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
    if frontier > _MAX_TREE_FRONTIER:
        return _refusal("PS-MSG-LIMIT", "tree-frontier")
    return None


class _PendingTrees:
    """Oldest pending tasks on disk, newest page in memory, one LIFO order."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db
        self._page: list[tuple[str, bytes, tuple[str, ...]]] = []
        self._stored = 0
        db.execute(
            "CREATE TEMP TABLE tree_frontier (ordinal INTEGER PRIMARY KEY, "
            "oid TEXT NOT NULL, path BLOB NOT NULL, ancestors TEXT NOT NULL)"
        )

    def __bool__(self) -> bool:
        return bool(self._page or self._stored)

    def append(self, task: tuple[str, bytes, tuple[str, ...]]) -> None:
        if len(self._page) == _TREE_FRONTIER_PAGE:
            self._db.executemany(
                "INSERT INTO tree_frontier VALUES (?, ?, ?, ?)",
                ((self._stored + offset, oid, path, ",".join(ancestors))
                 for offset, (oid, path, ancestors) in enumerate(self._page)),
            )
            self._stored += len(self._page)
            self._page.clear()
        self._page.append(task)

    def pop(self) -> tuple[str, bytes, tuple[str, ...]]:
        if not self._page and self._stored:
            start = max(0, self._stored - _TREE_FRONTIER_PAGE)
            for expected, (ordinal, oid, path, ancestors) in enumerate(
                self._db.execute(
                    "SELECT ordinal, oid, path, ancestors FROM tree_frontier "
                    "WHERE ordinal >= ? ORDER BY ordinal", (start,)
                ), start
            ):
                if ordinal != expected or ordinal >= self._stored:
                    raise sqlite3.DatabaseError("tree frontier order")
                self._page.append((oid, path, tuple(ancestors.split(",")) if ancestors else ()))
            if len(self._page) != self._stored - start:
                raise sqlite3.DatabaseError("tree frontier coverage")
            self._db.execute("DELETE FROM tree_frontier WHERE ordinal >= ?", (start,))
            self._stored = start
        return self._page.pop()


class _IndexedTagTargets:
    """Verified tag edges in acquisition order, owned by the history index."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db
        self._populated = False

    def __setitem__(self, oid: str, target: tuple[str, str]) -> None:
        if not self._populated:
            self._db.execute(
                "CREATE TEMP TABLE selected_tag_target (sequence INTEGER PRIMARY KEY, "
                "oid TEXT UNIQUE NOT NULL, target_oid TEXT NOT NULL, declared_type TEXT NOT NULL)"
            )
            self._populated = True
        self._db.execute(
            "INSERT INTO selected_tag_target(oid, target_oid, declared_type) VALUES (?, ?, ?)",
            (oid, *target),
        )

    def __len__(self) -> int:
        if not self._populated:
            return 0
        count, = self._db.execute("SELECT COUNT(*) FROM selected_tag_target").fetchone()
        return count

    def get(self, oid: str) -> tuple[str, str] | None:
        if not self._populated:
            return None
        return self._db.execute(
            "SELECT target_oid, declared_type FROM selected_tag_target WHERE oid=?", (oid,),
        ).fetchone()

    def values(self) -> Iterable[tuple[str, str]]:
        if not self._populated:
            return ()
        return self._db.execute(
            "SELECT target_oid, declared_type FROM selected_tag_target ORDER BY sequence"
        )


class _IndexedExcludedTagTargets:
    """First declaration per excluded target, retained until the second reader settles."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db
        self._size = 0

    def __bool__(self) -> bool:
        return bool(self._size)

    def setdefault(self, oid: str, declared_type: str) -> str:
        if not self._size:
            self._db.execute(
                "CREATE TEMP TABLE excluded_tag_target (sequence INTEGER PRIMARY KEY, "
                "oid TEXT UNIQUE NOT NULL, declared_type TEXT NOT NULL)"
            )
        added = self._db.execute(
            "INSERT INTO excluded_tag_target(oid, declared_type) VALUES (?, ?) "
            "ON CONFLICT(oid) DO NOTHING", (oid, declared_type),
        ).rowcount
        if added:
            self._size += 1
            return declared_type
        stored = self._db.execute(
            "SELECT declared_type FROM excluded_tag_target WHERE oid=?", (oid,),
        ).fetchone()
        if stored is None:
            raise sqlite3.DatabaseError("excluded tag target coverage")
        return stored[0]

    def items(self) -> Iterable[tuple[str, str]]:
        if not self._size:
            return
        count = 0
        for row in self._db.execute(
            "SELECT oid, declared_type FROM excluded_tag_target ORDER BY sequence"
        ):
            count += 1
            yield row
        if count != self._size:
            raise sqlite3.DatabaseError("excluded tag target coverage")


class _TreeFrameStage:
    """At most one transport chunk and one partial entry in memory."""
    def __init__(self, db, oid, object_format):
        self.db, self.oid, self.object_format = db, oid, object_format
        self.pending = b""
        self.count = 0
        self.sealed = False

    def feed(self, incoming: bytes) -> Refusal | None:
        raw = self.pending + incoming
        offset = 0
        while offset < len(raw):
            space = raw.find(b" ", offset, offset + 7)
            if space < 0:
                if len(raw) - offset > 6:
                    return _refusal("PS-MSG-FRAME", "tree-mode")
                break
            nul = raw.find(b"\0", space + 1)
            if (len(raw) if nul < 0 else nul) - space - 1 > _MAX_PATH_BYTES:
                return _refusal("PS-MSG-LIMIT", "path-bytes")
            if nul < 0:
                break
            stop = nul + 1 + self.object_format.raw_length
            if stop > len(raw):
                break
            row = _decode_tree_entry(raw[offset:space], raw[space + 1:nul], raw[nul + 1:stop])
            if isinstance(row, Refusal):
                return row
            self.db.execute("INSERT INTO verified_tree_entry VALUES (?, ?, ?, ?, ?, ?)",
                            (self.oid, self.count, row.kind, row.name, row.oid, row.mode))
            self.count += 1
            offset = stop
        self.pending = raw[offset:]
        return None

    def seal(self, size: int) -> _VerifiedTreeInventory:
        self.db.execute("INSERT INTO verified_tree VALUES (?, ?, ?)", (self.oid, size, self.count))
        self.sealed = True
        return _VerifiedTreeInventory(self.oid, size, self.count, self.db)


class _HistoryIndex:
    """Scan-owned temporary state; exact path bytes, never blob bodies."""

    def __init__(self, db: sqlite3.Connection):
        self.db = db
        self.subject_count = 0
        self.blob_count = 0
        self.binary_blob_count = 0
        self.unexpected_parent_key = False
        self.wide_trees = False
        db.executescript("""
            PRAGMA temp_store=FILE;
            CREATE TABLE selected_commit (sequence INTEGER PRIMARY KEY, oid TEXT UNIQUE,
                parents TEXT, stream INTEGER NOT NULL, root_tree TEXT,
                parent_mismatch INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE selected_object (sequence INTEGER PRIMARY KEY, oid TEXT UNIQUE,
                stream INTEGER NOT NULL, acquired_kind TEXT, acquired_sequence INTEGER,
                reached INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE receiver_overlap (oid TEXT PRIMARY KEY) WITHOUT ROWID;
            CREATE TABLE coverage_event (sequence INTEGER PRIMARY KEY, stage TEXT NOT NULL,
                oid TEXT NOT NULL);
            CREATE INDEX coverage_stage ON coverage_event(stage, sequence);
            CREATE TABLE blob (oid TEXT PRIMARY KEY, size INTEGER NOT NULL,
                digest BLOB NOT NULL, binary INTEGER NOT NULL) WITHOUT ROWID;
            CREATE TABLE subject (owner TEXT, path BLOB, blob TEXT, mode TEXT NOT NULL,
                PRIMARY KEY(owner, path, blob)) WITHOUT ROWID;
            CREATE TABLE metadata_path (tree TEXT, path BLOB,
                PRIMARY KEY(tree, path)) WITHOUT ROWID;
        """)

    @contextmanager
    def stream_tree(self, oid, object_format):
        if not self.wide_trees:
            self.db.execute("CREATE TEMP TABLE verified_tree (oid TEXT PRIMARY KEY, size INTEGER, entries INTEGER)")
            self.db.execute(
                "CREATE TEMP TABLE verified_tree_entry (tree TEXT, ordinal INTEGER, "
                "kind TEXT, name BLOB, object TEXT, mode TEXT, PRIMARY KEY(tree, ordinal)) WITHOUT ROWID",
            )
            self.wide_trees = True
        stage = _TreeFrameStage(self.db, oid, object_format)
        self.db.execute("SAVEPOINT scan_tree_frame")
        try:
            yield stage
        finally:
            if not stage.sealed:
                self.db.execute("ROLLBACK TO scan_tree_frame")
            self.db.execute("RELEASE scan_tree_frame")

    def streamed_tree(self, oid: str) -> _VerifiedTreeInventory | None:
        if not self.wide_trees:
            return None
        row = self.db.execute("SELECT size, entries FROM verified_tree WHERE oid=?", (oid,)).fetchone()
        return None if row is None else _VerifiedTreeInventory(oid, *row, self.db)

    def add(self, key, mode):
        inserted = self.db.execute(
            "INSERT INTO subject VALUES (?, ?, ?, ?) ON CONFLICT(owner,path,blob) DO NOTHING",
            (*key, mode),
        ).rowcount == 1
        self.subject_count += inserted
        return inserted

    def add_metadata(self, tree, path):
        return self.db.execute(
            "INSERT INTO metadata_path VALUES (?, ?) ON CONFLICT(tree,path) DO NOTHING",
            (tree, path),
        ).rowcount == 1

    def prepare_path_queries(self):
        # The bulk build avoids maintaining this lookup index during admission.
        # The primary key continues to enforce subject uniqueness on every row.
        self.db.execute("CREATE INDEX subject_path ON subject(path, blob, owner)")

    def owners(self, path, blob):
        return ((oid, mode, bool(is_commit)) for oid, mode, is_commit in self.db.execute(
            "SELECT s.owner, s.mode, c.oid IS NOT NULL FROM subject s "
            "LEFT JOIN selected_commit c ON c.oid=s.owner "
            "WHERE s.path=? AND s.blob=? ORDER BY s.owner", (path, blob),
        ))

    def path_pairs(self):
        return self.db.execute(
            "SELECT DISTINCT path, blob FROM subject ORDER BY path, blob"
        )

    def add_selected_commit(self, oid, parents, *, stream=0):
        # Another walk can replace Git's parent view, but not first-seen order.
        return self.db.execute("""
            INSERT INTO selected_commit(oid, parents, stream) VALUES (?, ?, ?)
            ON CONFLICT(oid) DO UPDATE SET parents=excluded.parents, stream=excluded.stream
            WHERE selected_commit.stream <> excluded.stream
        """, (oid, None if parents is None else " ".join(parents), stream)).rowcount == 1

    def seed_standalone_commits(self, selection) -> bool:
        for oid in selection.expected_oids:
            if not self.add_selected_commit(oid, None):
                return False
        for oid, parents in selection.expected_parents:
            updated = self.db.execute(
                "UPDATE selected_commit SET parents=? WHERE oid=?", (" ".join(parents), oid),
            ).rowcount
            self.unexpected_parent_key |= updated != 1
        return True

    def record_commit_root(self, oid: str, root_tree: str, parents: tuple[str, ...]) -> bool:
        return self.db.execute("""
            UPDATE selected_commit SET root_tree=?,
                parent_mismatch=CASE WHEN parents IS NOT NULL AND parents<>? THEN 1 ELSE 0 END
            WHERE oid=? AND root_tree IS NULL
        """, (root_tree, " ".join(parents), oid)).rowcount == 1

    def commit_coverage_problem(self, *, check_parents: bool) -> str | None:
        if self.db.execute("SELECT 1 FROM selected_commit WHERE root_tree IS NULL LIMIT 1").fetchone():
            return "commit-set"
        if not check_parents:
            return None
        if self.unexpected_parent_key or self.db.execute(
            "SELECT 1 FROM selected_commit WHERE parents IS NULL LIMIT 1",
        ).fetchone():
            return "parent-graph-set"
        if self.db.execute("SELECT 1 FROM selected_commit WHERE parent_mismatch=1 LIMIT 1").fetchone():
            return "parent-graph"
        return None

    def commit_roots(self) -> Iterable[tuple[str, str]]:
        return self.db.execute("SELECT oid, root_tree FROM selected_commit ORDER BY sequence")

    def add_selected_object(self, oid, *, stream=0):
        return self.db.execute("""
            INSERT INTO selected_object(oid, stream) VALUES (?, ?)
            ON CONFLICT(oid) DO UPDATE SET stream=excluded.stream
            WHERE selected_object.stream <> excluded.stream
        """, (oid, stream)).rowcount == 1

    def has_object_candidates(self):
        return self.db.execute("SELECT 1 FROM selected_object LIMIT 1").fetchone() is not None

    def mark_receiver_object(self, oid):
        self.db.execute("""INSERT OR IGNORE INTO receiver_overlap
                           SELECT oid FROM selected_object WHERE oid=?""", (oid,))
        return True

    def subtract_marked_receiver_objects(self):
        self.db.execute("DELETE FROM selected_object WHERE oid IN (SELECT oid FROM receiver_overlap)")

    def had_receiver_tree_candidate(self, oid):
        return self.db.execute("SELECT 1 FROM receiver_overlap WHERE oid=?", (oid,)).fetchone() is not None

    def selected_commit_ids(self):
        return (oid for (oid,) in self.db.execute("SELECT oid FROM selected_commit ORDER BY sequence"))

    def selected_commits(self):
        return ((oid, tuple(parents.split())) for oid, parents in self.db.execute(
            "SELECT oid, parents FROM selected_commit ORDER BY sequence"
        ))

    def bind_commit_selection(self) -> _SealedRows | tuple[()]:
        count, = self.db.execute("SELECT COUNT(*) FROM selected_commit").fetchone()
        if not count:
            return ()
        return _SealedRows(count, _commit_set_digest(self.selected_commit_ids()))

    def bind_range_commit_selection(self) -> _SealedRangeCommits | tuple[()]:
        selected = self.bind_commit_selection()
        if not selected:
            return ()
        return _SealedRangeCommits(
            len(selected), selected.digest, _ordered_receipt_selection_digest(self.selected_commit_ids()),
        )

    def selected_objects(self, *, sorted_ids=False):
        order = "oid" if sorted_ids else "sequence"
        return (oid for (oid,) in self.db.execute(f"SELECT oid FROM selected_object ORDER BY {order}"))

    def bind_object_selection(self, *, sorted_ids=False) -> _IndexedObjectSelection | tuple[()]:
        count, = self.db.execute("SELECT COUNT(*) FROM selected_object").fetchone()
        if not count:
            return ()
        return _IndexedObjectSelection(count, _ordered_receipt_selection_digest(self.selected_objects(sorted_ids=sorted_ids)))

    def acquisition_targets(self, *, lexical: bool = False) -> Iterable[tuple[str, bool]]:
        order = "o.oid" if lexical else "o.sequence"
        after = "" if lexical else 0
        # Close the read statement before handing off each bounded page.
        # Acquisition updates other columns on these same selected rows.
        while True:
            page = self.db.execute(f"""
                SELECT {order}, o.oid, c.oid IS NOT NULL FROM selected_object o
                LEFT JOIN selected_commit c ON c.oid=o.oid
                WHERE {order}>? ORDER BY {order} LIMIT 512
            """, (after,)).fetchall()
            if not page:
                return
            after = page[-1][0]
            for _, oid, is_commit in page:
                yield oid, bool(is_commit)

    def record_acquired(self, oid: str, kind: str, ordinal: int) -> bool:
        return self.db.execute(
            "UPDATE selected_object SET acquired_kind=?, acquired_sequence=? "
            "WHERE oid=? AND acquired_kind IS NULL", (kind, ordinal, oid),
        ).rowcount == 1

    def acquired_oids(self, *, deferred: bool = False) -> Iterable[str]:
        kind = "acquired_kind IN ('tree', 'blob')" if deferred else "acquired_kind IS NOT NULL"
        return (oid for (oid,) in self.db.execute(
            f"SELECT oid FROM selected_object WHERE {kind} ORDER BY acquired_sequence",
        ))

    def acquired_kind(self, oid: str) -> str | None:
        row = self.db.execute("SELECT acquired_kind FROM selected_object WHERE oid=?", (oid,)).fetchone()
        return None if row is None else row[0]

    def record_reached_tree(self, oid: str) -> bool:
        row = self.db.execute(
            "SELECT reached FROM selected_object WHERE oid=? AND acquired_kind='tree'", (oid,),
        ).fetchone()
        if row is None:
            return False
        if not row[0]:
            self.db.execute("UPDATE selected_object SET reached=1 WHERE oid=?", (oid,))
        return True

    def tree_coverage_complete(self) -> bool:
        return self.db.execute(
            "SELECT 1 FROM selected_object WHERE acquired_kind='tree' AND reached=0 LIMIT 1",
        ).fetchone() is None

    def has_blob(self, oid: str) -> bool:
        return self.db.execute("SELECT 1 FROM blob WHERE oid=?", (oid,)).fetchone() is not None

    def object_selection_within_limit(self):
        objects, = self.db.execute("SELECT COUNT(*) FROM selected_object").fetchone()
        return objects <= _MAX_OBJECTS

    def selected_commits_covered(self):
        return self.db.execute("""
            SELECT 1 FROM selected_commit AS c
            WHERE NOT EXISTS (SELECT 1 FROM selected_object AS o WHERE o.oid=c.oid)
            LIMIT 1
        """).fetchone() is None

    def record_coverage(self, stage: CoverageEvent, oid: str) -> None:
        # Preserve every observation, including duplicates, for the proof owner.
        self.db.execute("INSERT INTO coverage_event(stage, oid) VALUES (?, ?)", (stage.value, oid))

    def coverage_events(self, stage: CoverageEvent) -> Iterable[str]:
        return (oid for (oid,) in self.db.execute(
            "SELECT oid FROM coverage_event WHERE stage=? ORDER BY sequence", (stage.value,),
        ))

    def seal_receipt_coverage(
        self, expected: tuple[str, ...] | _IndexedObjectSelection | _SealedRangeCommits, *, commits: bool = False,
    ) -> _ReceiptCoverage | Refusal:
        def invalid():
            return _refusal("PS-MSG-COVERAGE", "multiplicity")

        def selected(order):
            table = "selected_commit" if commits else "selected_object"
            return (oid for (oid,) in self.db.execute(f"SELECT oid FROM {table} ORDER BY {order}"))

        if isinstance(expected, _IndexedObjectSelection):
            if commits or self.bind_object_selection() != expected:
                return invalid()
            ordered_digest = expected.order
        elif isinstance(expected, _SealedRangeCommits):
            if not commits or self.bind_range_commit_selection() != expected:
                return invalid()
            ordered_digest = expected.order
        else:
            if not expected or any(a != b for a, b in zip_longest(expected, selected("sequence"))):
                return invalid()
            ordered_digest = _ordered_receipt_selection_digest(expected)
        for stage in CoverageEvent:
            observed = self.db.execute(
                "SELECT oid, COUNT(*) FROM coverage_event WHERE stage=? GROUP BY oid ORDER BY oid",
                (stage.value,),
            )
            exact = ((oid, 1) for oid in selected("oid"))
            if any(a != b for a, b in zip_longest(exact, observed)):
                return invalid()
        return _ReceiptCoverage(
            len(expected),
            (expected.digest if isinstance(expected, _SealedRangeCommits) else _commit_set_digest(expected)) if commits else _digest_frames(
                b"object-set", (oid.lower().encode("ascii") for oid in selected("oid")),
            ),
            _coverage_digest(self.coverage_events(CoverageEvent.SCANNED)),
            ordered_digest,
        )

    def add_blob(self, oid, size, digest, binary):
        self.db.execute("INSERT INTO blob VALUES (?, ?, ?, ?)", (oid, size, digest, binary))
        self.blob_count += 1
        self.binary_blob_count += binary

    def blob_record(self, oid):
        row = self.db.execute("SELECT size, digest, binary FROM blob WHERE oid=?", (oid,)).fetchone()
        if row is None:
            return None
        size, digest, binary = row
        return size, digest, bool(binary)

    def seal_native_identities(self) -> tuple[_SealedOids, _SealedOids, _SealedOids] | Refusal:
        if self.db.execute("""
            SELECT 1 FROM blob b LEFT JOIN selected_object o ON o.oid=b.oid
            WHERE o.acquired_kind IS NULL OR o.acquired_kind<>'blob' LIMIT 1
        """).fetchone():
            return _refusal("PS-MSG-COVERAGE", "blob-set")
        blob_count, = self.db.execute(
            "SELECT COUNT(*) FROM selected_object WHERE acquired_kind='blob'",
        ).fetchone()
        blobs = _seal_sorted_oids(b"blob-set", self.recorded_blob_ids())
        if len(blobs) != blob_count or len(blobs) != self.blob_count:
            return _refusal("PS-MSG-COVERAGE", "blob-set")
        tags = _seal_sorted_oids(b"tag-set", (oid for (oid,) in self.db.execute(
            "SELECT oid FROM selected_object WHERE acquired_kind='tag' ORDER BY oid",
        )))
        objects = _seal_sorted_oids(b"object-set", self.selected_objects(sorted_ids=True))
        return objects, blobs, tags

    def recorded_blob_ids(self):
        return (oid for (oid,) in self.db.execute("SELECT oid FROM blob ORDER BY oid"))

    def blob_coverage_complete(self):
        path_blobs = (oid for (oid,) in self.db.execute(
            "SELECT DISTINCT blob FROM subject ORDER BY blob"
        ))
        return all(a == b for a, b in zip_longest(self.recorded_blob_ids(), path_blobs))

    def _seal(self, query, digest):
        count = 0

        def rows():
            nonlocal count
            for row in self.db.execute(query):
                count += 1
                yield row

        return _SealedRows(digest=digest(rows()), count=count)

    def seal(self):
        return (
            self._seal("SELECT owner, path, blob FROM subject ORDER BY owner, path, blob",
                       _subject_set_digest),
            self._seal("SELECT DISTINCT blob, path FROM subject ORDER BY blob, path",
                       _path_set_digest),
        )


@contextmanager
def _open_history_index(wall_deadline):
    with closing(sqlite3.connect("")) as db:
        index = _HistoryIndex(db)
        loop = asyncio.get_running_loop()
        deadline = _loop_scan_deadline(wall_deadline)
        db.set_progress_handler(lambda: int(_time_left(deadline, loop.time) <= 0), 2048)
        yield index


class _HistoryProcessRefusal(Exception):
    def __init__(self, refusal):
        self.refusal = refusal


class _HistoryProcesses:
    """Serialize Linux subreaper owners without retaining additional payloads."""

    def __init__(self, reader, reader_factory, matcher_spec=None):
        self._initial_reader = self._reader = reader
        self._reader_factory = reader_factory
        self._reader_closed = False
        self._serial = sys.platform.startswith("linux")
        self._matcher_spec = matcher_spec
        self._matcher_context = None
        self._matcher = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exception):
        try:
            await self._close_matcher(*exception)
        finally:
            # The composition root still owns the initial reader's finalizer.
            # Any successor must be discharged before returning that receipt.
            if (self._reader is not self._initial_reader
                    and self._reader.state is not ReaderState.SPAWN_FAILED):
                await self._pause_reader()

    async def _close_matcher(self, *exception):
        context = self._matcher_context
        if context is None:
            return
        self._matcher_context = self._matcher = None
        task = asyncio.create_task(context.__aexit__(*(exception or (None, None, None))))
        _, cancelled = await _await_owned_task(task)
        if cancelled is not None:
            raise cancelled

    async def _pause_reader(self):
        if self._reader_closed:
            return
        failure = await _finalize_reader(self._reader)
        if (failure is not None and failure.failure_id == "PS-MSG-REAP"
                and self._reader.state is ReaderState.REAP_PENDING):
            failure = await _finalize_reader(self._reader)
        if failure is not None:
            raise _HistoryProcessRefusal(failure)
        certificate = self._reader.reap_certificate
        if certificate is None or not certificate.complete:
            raise _HistoryProcessRefusal(_refusal("PS-MSG-REAP", "certificate"))
        self._reader_closed = True

    async def suspend(self):
        """Leave no Linux owner active before a separately owned Git proof."""
        if self._serial:
            await self._close_matcher()
            await self._pause_reader()

    @property
    def buffered_acquisition(self) -> bool:
        return not self._serial and isinstance(self._reader, _AsyncGitObjectReader) and self._reader.buffered

    def plan_acquisition(self, targets) -> None:
        self._reader.plan_acquisition(targets)

    def finish_acquisition(self) -> None:
        try:
            self._reader.finish_acquisition()
        except ValueError as exc:
            raise _HistoryProcessRefusal(_refusal("PS-MSG-COVERAGE", "buffered-read-plan")) from exc

    @asynccontextmanager
    async def read_blob_stage(
        self, oid: str, *, object_format: GitObjectFormat, scratch_root: Path,
        scan_deadline: float | _ScanInactivity | None = None,
    ) -> AsyncIterator[_VerifiedRawBlobStage | Refusal]:
        """Borrow verified raw bytes without opening a second Git stream."""
        try:
            file = _open_private_blob_stage(scratch_root)
        except (OSError, ValueError):
            yield _refusal("PS-MSG-READ", "blob-stage-storage")
            return
        stage = None
        try:
            result = await self.read(
                oid, "blob", scan_deadline=scan_deadline, blob_index_format=object_format,
                raw_stage=file,
            )
            if isinstance(result, Refusal):
                yield result
                return
            if not isinstance(result, _VerifiedBlobInventory) or result.returned_oid != oid:
                yield _refusal("PS-MSG-COVERAGE", "object-content-identity")
                return
            try:
                info = os.fstat(file.fileno())
                size_matches = stat.S_ISREG(info.st_mode) and info.st_size == result.size
            except (OSError, ValueError):
                size_matches = False
            if not size_matches:
                yield _refusal("PS-MSG-READ", "blob-stage-storage")
                return
            # Read the same retained, exclusive file that every subsequent view borrows.
            # An exact-length write alone does not prove the bytes resident in the file.
            readback_failure = None
            try:
                file.seek(0)
                stored = hashlib.sha256()
                remaining = result.size
                while remaining:
                    if scan_deadline is not None and _time_left(scan_deadline, asyncio.get_running_loop().time) <= 0:
                        readback_failure = _refusal("PS-MSG-READ-TIMEOUT", "deadline")
                        break
                    chunk = file.read(min(remaining, _READ_CHUNK_BYTES))
                    if not chunk or len(chunk) > remaining:
                        readback_failure = _refusal("PS-MSG-READ", "blob-stage-storage")
                        break
                    stored.update(chunk)
                    remaining -= len(chunk)
                if readback_failure is None and (file.read(1) or stored.digest() != result.content_sha256):
                    readback_failure = _refusal("PS-MSG-COVERAGE", "blob-stage-content-identity")
                file.seek(0)
            except (OSError, ValueError):
                readback_failure = _refusal("PS-MSG-READ", "blob-stage-storage")
            if readback_failure is not None:
                yield readback_failure
                return
            stage = _VerifiedRawBlobStage(
                result.returned_oid, result.size, result.content_sha256, result.binary, file,
            )
            yield stage
        finally:
            try:
                with stage._lock if stage is not None else nullcontext():
                    file.close()
            except OSError as exc:
                raise _HistoryProcessRefusal(_refusal("PS-MSG-READ", "blob-stage-close")) from exc


    async def read(self, oid, expected_type, *, scan_deadline=None, blob_index_format=None,
                   raw_stage=None, tree_index=None):
        if self._serial:
            await self._close_matcher()
        if self._reader_closed:
            if (scan_deadline is not None
                    and _time_left(scan_deadline, asyncio.get_running_loop().time) <= 0):
                return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
            self._reader = self._reader_factory()
            self._reader_closed = False
            failure = await self._reader.start()
            if failure is not None:
                return failure
        bound = None
        owned_reader = isinstance(self._reader, _AsyncGitObjectReader)
        if raw_stage is not None and (not owned_reader or blob_index_format is None):
            return _refusal("PS-MSG-READ", "blob-stage-reader")
        if blob_index_format is not None and owned_reader:
            self._reader._verified_inventory = None
            stage_option = {} if raw_stage is None else {"raw_stage": raw_stage}
            if tree_index is not None:
                stage_option["tree_index"] = tree_index
            result = await self._reader.read(
                oid, expected_type, scan_deadline=scan_deadline, blob_index_format=blob_index_format,
                **stage_option,
            )
            bound = self._reader._verified_inventory
            self._reader._verified_inventory = None
        else:
            result = await self._reader.read(oid, expected_type, scan_deadline=scan_deadline)
        # Trust only the evidence minted by this read of the supervised pipe.
        if isinstance(result, (_VerifiedBlobInventory, _VerifiedTreeInventory)) and result is not bound:
            return _refusal("PS-MSG-COVERAGE", "object-content-identity")
        return result

    async def match(self, rows, deadline):
        # Whole subjects outside the accelerator's batching unit use the
        # canonical local detector. None asks the existing row classifier to
        # evaluate this complete original subject; it never means "no hits".
        # Select up front: an actual native failure is not an engine fallback.
        native = [(index, row) for index, row in enumerate(rows)
                  if len(row[0]) <= _MATCHER_BATCH_CHARS]
        if len(native) == len(rows):
            return await self._match_native(rows, deadline)
        results = [None] * len(rows)
        if native:
            matches = await self._match_native(tuple(row for _, row in native), deadline)
            for (index, _), result in zip(native, matches, strict=True):
                results[index] = result
        return tuple(results)

    async def _match_native(self, rows, deadline):
        if self._serial:
            await self._pause_reader()
        if self._matcher_context is None:
            context = _owned_matcher_exchange(*self._matcher_spec)
            self._matcher = await context.__aenter__()
            self._matcher_context = context
        return await self._matcher.match(rows, deadline)


def _standalone_private_owner_module():
    """Load only this standalone scanner's declared runtime helper, on demand."""
    policy = _load_review_policy_module()
    # The policy's existing layout map names the same runtime/scripts owner
    # in source and installed components. Never search the repository or PATH.
    linked = policy._declared_linked_helper_path(policy.__file__)
    if linked is None or not linked.is_absolute():
        raise OSError("publication stage owner layout unavailable")
    path = linked.with_name("private_object_namespace.py")
    initial = path.lstat()
    if not stat.S_ISREG(initial.st_mode) or policy._is_reparse(initial):
        raise OSError("publication stage owner file unavailable")
    with path.open("rb") as handle:
        if not policy._same_file_generation(initial, os.fstat(handle.fileno())):
            raise OSError("publication stage owner changed")
        source = handle.read()
        if (len(source) != initial.st_size
                or not policy._same_file_generation(initial, os.fstat(handle.fileno()))
                or not policy._same_file_generation(initial, path.lstat())):
            raise OSError("publication stage owner changed")
    module = {"__name__": "_orche_standalone_private_namespace", "__file__": str(path)}
    try:
        exec(compile(source, str(path), "exec", dont_inherit=True), module)
    except (ImportError, SyntaxError) as exc:
        raise OSError("publication stage owner unavailable") from exc
    return module


def _standalone_blob_stage_owner():
    factory = _standalone_private_owner_module().get("publication_blob_stage_owner")
    if not callable(factory):
        raise OSError("publication stage owner contract unavailable")
    return factory()

def _history_blob_stage_owner():
    # Missing, partial and malformed captured input can never cause a disk
    # lookup. The entire send path must use its own held source closure.
    if "__injected_blob_stage_owner__" in globals():
        return globals()["__injected_blob_stage_owner__"]
    if (str(__file__).startswith(("<closure>/", "<closure>\\"))
            or not Path(__file__).is_absolute()
            or any(name.startswith("__injected_") for name in globals())):
        return None
    return _standalone_blob_stage_owner

@contextmanager
def _history_blob_stage_root(
    owner: Callable[[], AbstractContextManager[Path]] | None,
) -> Iterator[Callable[[], Path] | None]:
    """Borrow one live namespace, on first use; settle it before accepting history."""
    if not callable(owner):
        yield None
        return
    leases = ExitStack()
    root = None
    live = True

    def get_root() -> Path:
        nonlocal root
        if not live:
            raise _HistoryProcessRefusal(_refusal("PS-MSG-READ", "blob-stage-owner"))
        if root is None:
            try:
                admitted = leases.enter_context(owner())
            except (OSError, RuntimeError, TypeError, ValueError) as exc:
                raise _HistoryProcessRefusal(_refusal("PS-MSG-READ", "blob-stage-owner")) from exc
            if not isinstance(admitted, Path) or not admitted.is_absolute() or admitted == admitted.parent:
                raise _HistoryProcessRefusal(_refusal("PS-MSG-READ", "blob-stage-owner"))
            root = admitted
        return root

    try:
        yield get_root
    finally:
        live = False
        try:
            leases.close()
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            raise _HistoryProcessRefusal(_refusal("PS-MSG-READ", "blob-stage-close")) from exc


async def _acquire_history(selection, reader, find_machine_paths, coverage_recorder,
                           scan_deadline, *, history_index=None,
                           reader_factory=_AsyncGitObjectReader, **options):
    # Borrow only from the native invocation that owns closure before publication.
    try:
        connection = closing(sqlite3.connect("")) if history_index is None else nullcontext(history_index.db)
        with connection as db:
            index = _HistoryIndex(db) if history_index is None else history_index
            clock = asyncio.get_running_loop().time
            db.set_progress_handler(lambda: int(_time_left(scan_deadline, clock) <= 0), 2048)
            if history_index is None:
                if selection.indexed_parent_graph:
                    return _refusal("PS-MSG-COVERAGE", "parent-graph-set")
                # Standalone selection was formed before this local index opened.
                for oid in selection.object_oids:
                    if not index.add_selected_object(oid):
                        return _refusal("PS-MSG-COVERAGE", "object-set")
                if not index.seed_standalone_commits(selection):
                    return _refusal("PS-MSG-COVERAGE", "commit-set")
            elif isinstance(selection, RangeSelection):
                options["lexical_acquisition"] = True
            wire = globals().get("__injected_matcher_wire__")
            matcher_spec = None
            try:
                binding = None if wire is None else wire["retained_matcher"](sys.executable)
                if binding is not None:
                    rules = tuple(_SIMPLE_RULES) + tuple((True, pattern) for _, pattern in _VALUE_RULES)
                    matcher_spec = (wire["matcher_argv"](binding), wire["MatcherExchange"], rules, scan_deadline)
            except (KeyError, OSError, ValueError):
                return _refusal("PS-MSG-READ", "matcher-package")
            try:
                async with _HistoryProcesses(reader, reader_factory, matcher_spec) as processes:
                    matcher = processes if matcher_spec is not None else None
                    if matcher is not None:
                        await matcher.match((), _deadline_snapshot(scan_deadline, asyncio.get_running_loop().time))
                    stage_owner = _history_blob_stage_owner()
                    with _history_blob_stage_root(stage_owner) as stage_root:
                        result = await _acquire_indexed_history(
                            selection, processes, find_machine_paths, coverage_recorder,
                            scan_deadline, index, matcher=matcher, stage_root=stage_root, **options,
                        )
            except _HistoryProcessRefusal as exc:
                return exc.refusal
            except TimeoutError:
                return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
            except (OSError, ValueError, subprocess.SubprocessError, WindowsJobError):
                if matcher_spec is not None:
                    return _refusal("PS-MSG-READ", "matcher-worker")
                raise
            # Native receipts formerly rehashed retained rows. Re-read and
            # verify them while their owner is live, then close the scratch.
            if isinstance(selection, NativePushSelection) and isinstance(result, tuple):
                history, _, findings = result
                if not findings and index.seal() != (history.subjects, history.paths):
                    return _refusal("PS-MSG-COVERAGE", "history-index")
            if isinstance(result, tuple) and _time_left(scan_deadline, clock) <= 0:
                return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
            return result
    except sqlite3.Error:
        if _time_left(scan_deadline, asyncio.get_running_loop().time) <= 0:
            return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
        return _refusal("PS-MSG-READ", "coverage-storage")


def _follow_native_tag_chain(
    root: str, lookup: Callable[[str], tuple[str, str] | None],
    deadline: float | _ScanInactivity,
) -> str | Refusal:
    # Brent's cycle detection: retain one checkpoint, not every tag visited.
    clock = asyncio.get_running_loop().time
    anchor = selected = root
    span = 1
    steps = 0
    while _time_left(deadline, clock) > 0:
        target = lookup(selected)
        if target is None:
            if _time_left(deadline, clock) > 0:
                return selected
            break
        selected = target[0]
        if selected == anchor:
            return _refusal("PS-MSG-FRAME", "tag-cycle")
        steps += 1
        if steps == span:
            anchor, span, steps = selected, span * 2, 0
    return _refusal("PS-MSG-READ-TIMEOUT", "deadline")


class _PriorBlobLineCounts:
    """Provisional counts only: authenticate every byte before returning any evidence."""

    def __init__(self, oid, object_format, size, wanted):
        self.oid, self.size, self.wanted = oid, size, wanted
        self.digest = _git_object_digest(object_format, "blob", size)
        self.decoder = codecs.getincrementaldecoder("utf-8")("strict")
        self.longest = max(map(len, wanted), default=0)
        self.counts = Counter()
        self.seen_bytes = self.git_lfs = self.text_lines = self.line_length = 0
        self.parts = []
        self.terminal_lf = self.pending_cr = False
        self.valid = True

    def _end_line(self):
        if self.parts is not None:
            line = "".join(self.parts)
            if self.counts[line] < self.wanted[line]:
                self.counts[line] += 1
        self.text_lines += 1
        self.parts, self.line_length = [], 0

    def _text(self, text):
        if not text:
            return
        if self.pending_cr and text.startswith("\n"):
            text = text[1:]  # The previous block already closed the CRLF line.
        self.pending_cr = text.endswith("\r")
        for part in text.splitlines(keepends=True):
            complete = part[-1] in _TEXT_LINE_ENDINGS
            if complete:
                part = part[:-2] if part.endswith("\r\n") else part[:-1]
            self.line_length += len(part)
            if self.line_length > self.longest:
                self.parts = None  # This line cannot equal any requested value.
            elif part:
                self.parts.append(part)
            if complete:
                self._end_line()

    def feed(self, chunk):
        if not chunk:
            return
        self.digest.update(chunk)
        self.seen_bytes += len(chunk)
        self.git_lfs += chunk.count(b"\n")
        self.terminal_lf = chunk.endswith(b"\n")
        if b"\0" in chunk:
            self.valid = False
        if self.valid:
            try:
                self._text(self.decoder.decode(chunk))
            except UnicodeDecodeError:
                self.valid = False

    def finish(self):
        if not self.valid or self.seen_bytes != self.size or self.digest.hexdigest() != self.oid:
            return None
        try:
            self._text(self.decoder.decode(b"", final=True))
        except UnicodeDecodeError:
            return None
        if self.line_length:
            self._end_line()
        if self.text_lines != self.git_lfs + int(bool(self.size) and not self.terminal_lf):
            return None
        return self.counts

async def _verified_published_blob_counts(proof_git, oid, object_format, wanted, deadline):
    if len(oid) != object_format.hex_length or re.fullmatch("[0-9a-f]+", oid) is None:
        return None
    size_record = proof_git(["cat-file", "-s", oid])
    if size_record.returncode or not size_record.stdout.strip().isdigit():
        return None
    size = int(size_record.stdout)
    evidence = _PriorBlobLineCounts(oid, object_format, size, wanted)
    result = await _read_git_lines_bounded(
        _range_git_argv("cat-file", "blob", oid), byte_cap=size, line_cap=0,
        deadline=deadline, accepted_codes=frozenset({0}), on_raw_chunk=evidence.feed,
    )
    if isinstance(result, Refusal):
        if result.failure_id == "PS-MSG-REAP":
            raise _HistoryProcessRefusal(result)
        return None
    return evidence.finish()




def _published_path_blob_history(proof_git, root: str, path: bytes, literal_path: str,
                                 git_mode: str) -> tuple[str, ...]:
    """Ask Git for object identities reached by this exact path at a receiver root."""
    record = proof_git(["--literal-pathspecs", "log", "--full-history", "--root", "--raw", "-m", "-z",
                        "--format=", "--no-abbrev", "--no-renames", root, "--", literal_path])
    if record.returncode:
        return ()
    entries = iter(record.stdout.split(b"\0"))
    result: dict[str, None] = {}
    mode = git_mode.encode("ascii")
    for entry in entries:
        if not entry.strip(b"\n"):
            continue
        fields = entry.lstrip(b"\n").split()
        if len(fields) != 5 or not fields[0].startswith(b":") or next(entries, None) != path:
            return ()  # A partial or confused path inventory proves nothing.
        for kind, oid in ((fields[0][1:], fields[2]), (fields[1], fields[3])):
            if kind == mode:
                result[oid.decode("ascii")] = None
    return tuple(result)


async def _unpublished_machine_path_lines(
    selection, path, raw, git_mode, find_machine_paths, deadline, prior_blobs, processes,
    *, before_suspend=None,
):
    """Narrow machine-path findings only with exact same-path receiver evidence.

    A same-path line needs exact evidence in a receiver-side version,
    including earlier versions reachable from the receiver's prior ref.
    A duplicate beyond the previously published multiplicity remains a finding.
    Missing or unreadable evidence never waives an occurrence.
    """
    if not selection.prior_receiver_roots:
        return None
    try:
        literal_path = path.decode("utf-8")
        if isinstance(raw, _StagedHistoryBlob):
            numbers = git_lfs = 0
            ending = b""
            matching = {}

            def track_bytes(chunks):
                nonlocal git_lfs, ending
                for chunk in chunks:
                    git_lfs += chunk.count(b"\n")
                    ending = chunk[-1:]
                    yield chunk

            def count_lines(records):
                nonlocal numbers
                for record in records:
                    numbers = record[0]  # Include intentionally unselected lines.
                    yield record

            with closing(raw.chunks()) as chunks:
                records = _staged_text_records(track_bytes(chunks), "strict")
                for number, _offset, _byte, line in _select_text_rows(count_lines(records), literal_path, "history-blob"):
                    if find_machine_paths(line):
                        matching[number] = line
            if matching and numbers != git_lfs + int(bool(ending) and ending != b"\n"):
                return None
        else:
            text = raw.decode("utf-8")
            matching = {number: line for number, _, line in _selected_text_lines(text, literal_path, "history-blob")
                        if find_machine_paths(line)}
            if matching and len(text.splitlines()) != _git_text_line_count(raw):
                return None
    except UnicodeDecodeError:
        return None  # Incomplete or non-exact input cannot prove prior disclosure.
    if not matching:
        return frozenset()
    wanted = Counter(matching.values())
    # The proof owns its own Git processes. Reap the content/matcher owner
    # first; the next object read lazily starts another bounded reader.
    if before_suspend is not None:
        await before_suspend()
    await processes.suspend()
    now = asyncio.get_running_loop().time
    # This optional proof must not use the primary object reader or consume
    # its remaining time on a missing, slow or corrupt baseline.
    proof_deadline = now() + _time_left(deadline, now) / 2

    def proof_git(args):
        remaining = proof_deadline - now()
        if remaining <= 0:
            raise subprocess.TimeoutExpired("published-path-evidence", 0)
        return _run_range_git(args, timeout=remaining)

    # The range owner orders the advertised destination before additional
    # receiver inventory. Anchor prior-line evidence to that selected history.
    old_root = selection.prior_receiver_roots[0]
    history_key = ("history", old_root, git_mode)
    try:
        if history_key not in prior_blobs:
            prior_blobs[history_key] = _published_path_blob_history(
                proof_git, old_root, path, literal_path, git_mode,
            )
        for previous_oid in prior_blobs[history_key]:
            previously_seen = await _verified_published_blob_counts(
                proof_git, previous_oid, selection.object_format, wanted, proof_deadline,
            )
            if previously_seen is None:
                continue
            matching = {n: line for n, line in matching.items() if previously_seen[line] < wanted[line]}
            if not matching:
                break
    except (OSError, ValueError, subprocess.SubprocessError):
        pass  # The still-unproved lines keep their original disposition.
    return frozenset(matching)


def _git_object_digest(object_format: GitObjectFormat, object_type: str, size: int):
    digest = hashlib.new(object_format.name)
    digest.update(f"{object_type} {size}\0".encode("ascii"))
    return digest


def _git_object_content_oid(result: ObjectReadSuccess, object_format: GitObjectFormat) -> str:
    return _git_object_oid(object_format.name, result.object_type, result.raw)


def _buffered_blob_paths(rows, reader, *, blob_record=None):
    if not isinstance(reader, _HistoryProcesses) or not reader.buffered_acquisition:
        yield from rows
        return
    # Re-arm only after previous transport batches are completely consumed.
    # Bound path records, not distinct OIDs: tee() over duplicate OIDs could
    # otherwise retain an arbitrarily long run of paths in its look-ahead.
    reader.finish_acquisition()
    previous = None
    for window in iter(lambda: tuple(islice(rows, _GIT_CONTENT_BATCH)), ()):
        targets = []
        for _, blob in window:
            # Short-lived held stages are reopened for each path; never omit that frame.
            repeated = blob_record(blob) if blob == previous and blob_record is not None else None
            if blob != previous or (repeated is not None and repeated[0] > _MAX_BLOB_BYTES):
                targets.append((blob, "blob"))
                previous = blob
        if targets:
            reader.plan_acquisition(targets)
        yield from window
        if targets:
            reader.finish_acquisition()


async def _acquire_indexed_history(
    selection: RangeSelection | NativePushSelection,
    reader: _AsyncGitObjectReader,
    find_machine_paths,
    coverage_recorder: CoverageRecorder,
    scan_deadline: float,
    index: _HistoryIndex,
    *,
    review_evaluation: "ReviewEvaluation | None" = None,
    excluded_tag_targets: dict[str, str] | _IndexedExcludedTagTargets | None = None,
    review_capture=None,
    matcher=None,
    lexical_acquisition: bool = False,
    diagnostic_objects: bool = False,
    private_receipt=None,
    stage_root: Callable[[], Path] | None = None,
) -> tuple[HistoryProof, CoverageProof | _ReceiptCoverage, tuple[Finding, ...]] | Refusal:
    native = isinstance(selection, NativePushSelection)
    tag_targets: dict[str, tuple[str, str]] | _IndexedTagTargets = (
        _IndexedTagTargets(index.db) if coverage_recorder.compact_native_receipt else {}
    )
    direct_tag_commit = None
    tree_cache: OrderedDict[str, tuple[bytes | tuple[TreeEntry, ...], int]] = OrderedDict()
    findings: list[Finding] = []
    # Total unique bytes are receipt evidence, not retained-cache allocation.
    # Payload memory is independent of this total; object/count/deadline guards
    # remain owned by the reader, traversal, and publication supervisor.
    aggregate_blobs = 0
    retained_tree_bytes = 0

    def retain_tree(oid: str, payload: bytes | tuple[TreeEntry, ...]) -> bool:
        nonlocal retained_tree_bytes
        cost = sys.getsizeof(payload)
        if isinstance(payload, tuple):
            # Charge parsed objects and their fields to the same cache budget.
            for entry in payload:
                cost += (sys.getsizeof(entry) + sys.getsizeof(entry.__dict__)
                         + sys.getsizeof(entry.kind) + sys.getsizeof(entry.name)
                         + sys.getsizeof(entry.oid) + sys.getsizeof(entry.mode))
        if cost > _TREE_CACHE_BYTES or _MAX_TREE_CACHE_ENTRIES <= 0:
            return False
        previous = tree_cache.pop(oid, None)
        if previous is not None:
            retained_tree_bytes -= previous[1]
        while tree_cache and (
            retained_tree_bytes + cost > _TREE_CACHE_BYTES
            or len(tree_cache) >= _MAX_TREE_CACHE_ENTRIES
        ):
            _, (_, evicted_cost) = tree_cache.popitem(last=False)
            retained_tree_bytes -= evicted_cost
        tree_cache[oid] = (payload, cost)
        retained_tree_bytes += cost
        return True

    targets = index.acquisition_targets(lexical=lexical_acquisition)
    indexed_objects = isinstance(selection.object_oids, _IndexedObjectSelection)
    if indexed_objects and lexical_acquisition == native:
        return _refusal("PS-MSG-COVERAGE", "object-set")
    if lexical_acquisition and indexed_objects and index.bind_object_selection(sorted_ids=True) != selection.object_oids:
        return _refusal("PS-MSG-COVERAGE", "object-set")
    ordered_targets = ((target[0], target) for target in targets) if indexed_objects else (
        zip_longest(selection.object_oids, targets)
    )
    if indexed_objects and isinstance(reader, _HistoryProcesses) and reader.buffered_acquisition:
        ordered_targets, read_ahead = tee(ordered_targets)
        reader.plan_acquisition(
            (oid, "commit" if target[1] else None) for oid, target in read_ahead
        )
    observe_work = native or isinstance(scan_deadline, _ScanInactivity)
    acquisition_progress = _VerifiedWorkPhase("acquired", enabled=observe_work, budget=scan_deadline)
    grouped_metadata = (native and sys.platform == "win32" and indexed_objects and matcher is not None
                        and review_capture is None and review_evaluation is None
                        and len(selection.object_oids) >= 4096)
    commit_metadata = []
    commit_chars = 0

    async def verify_commit_metadata():
        nonlocal commit_chars
        if not commit_metadata:
            return
        rows = ((oid, kind, n, start, line)
                for oid, subject_rows in commit_metadata
                for kind, text in subject_rows
                for n, start, line in _selected_text_lines(text, oid, kind))
        for batch in _matcher_batches(rows):
            captures = await matcher.match(
                [(line, False) for _, _, _, _, line in batch],
                _deadline_snapshot(scan_deadline, asyncio.get_running_loop().time),
            )
            for (oid, kind, n, start, line), raw in zip(batch, captures, strict=True):
                _append_findings(findings, _text_findings(
                    ((n, start, line, raw),), oid, find_machine_paths,
                    kind, max(0, _MAX_FINDINGS - len(findings)),
                ))
        for oid, _ in commit_metadata:
            coverage_recorder.record(CoverageEvent.SCANNED, oid)
        commit_metadata.clear()
        commit_chars = 0

    # Only the owned pipe reader can bind consumed contents without returning raw bytes.
    inventory_options = ({"blob_index_format": selection.object_format, "tree_index": index}
                         if isinstance(reader, _HistoryProcesses) else {})
    for ordinal, (oid, target) in enumerate(ordered_targets):
        if _time_left(scan_deadline, asyncio.get_running_loop().time) <= 0:
            return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
        if target is None or oid != target[0]:
            return _refusal("PS-MSG-COVERAGE", "object-set")
        expected_type = "commit" if target[1] else None
        if native or expected_type == "commit":
            coverage_recorder.record(CoverageEvent.REQUESTED, oid)
        result = await reader.read(
            oid, expected_type, scan_deadline=scan_deadline, **inventory_options,
        )
        if isinstance(result, Refusal):
            return result
        if result.returned_oid != oid:
            return _refusal("PS-MSG-COVERAGE", "object-identity")
        if isinstance(result, _VerifiedTreeInventory):
            if result != index.streamed_tree(oid):
                return _refusal("PS-MSG-COVERAGE", "object-content-identity")
        elif isinstance(result, _VerifiedBlobInventory):
            if not inventory_options:
                return _refusal("PS-MSG-COVERAGE", "object-content-identity")
        elif _git_object_content_oid(result, selection.object_format) != oid:
            return _refusal("PS-MSG-COVERAGE", "object-content-identity")
        if native:
            coverage_recorder.record(CoverageEvent.ACQUIRED, oid)
        if not index.record_acquired(oid, result.object_type, ordinal):
            return _refusal("PS-MSG-COVERAGE", "object-set")
        if result.object_type == "commit":
            if expected_type != "commit":
                return _refusal("PS-MSG-COVERAGE", "unexpected-commit")
            if not native:
                coverage_recorder.record(CoverageEvent.ACQUIRED, result.returned_oid)
            record = _decode_commit_record(result.raw, selection.object_format)
            if isinstance(record, Refusal):
                return record
            if native:
                header = result.raw[:result.raw.find(b"\n\n")]
                header_text = header.decode("utf-8", "replace")
                if not grouped_metadata:
                    _append_findings(findings, _content_hits(
                        header_text, oid, find_machine_paths,
                        subject_kind="commit-header", max_findings=max(0, _MAX_FINDINGS - len(findings)),
                    ))
            if review_capture is not None:
                review_capture.metadata(record.message.text, "commit-message", find_machine_paths)
                if native:
                    review_capture.metadata(header_text, "commit-header", find_machine_paths)
            if grouped_metadata:
                subjects = (("commit-header", header_text), ("commit-message", record.message.text))
                commit_metadata.append((oid, subjects))
                commit_chars += sum(len(text) for _, text in subjects)
                if len(commit_metadata) >= 1024 or commit_chars >= 2 * 1024 * 1024:
                    await verify_commit_metadata()
            else:
                _append_findings(findings, _content_hits(
                    record.message.text, oid, find_machine_paths, subject_kind="commit-message",
                    max_findings=max(0, _MAX_FINDINGS - len(findings)),
                ))
                coverage_recorder.record(CoverageEvent.SCANNED, oid)
            # Keep topology independently of the bounded lexical metadata group.
            if not index.record_commit_root(oid, record.root_tree, record.parents):
                return _refusal("PS-MSG-COVERAGE", "commit-set")
            del record
            if native:
                del header, header_text
        elif native and result.object_type == "tag":
            await verify_commit_metadata()
            target = _decode_tag_target(result.raw, selection.object_format)
            if isinstance(target, Refusal):
                return target
            tag_text = result.raw.decode("utf-8", "replace")
            _append_findings(findings, _content_hits(
                tag_text, oid, find_machine_paths,
                subject_kind="tag-object", max_findings=max(0, _MAX_FINDINGS - len(findings)),
            ))
            coverage_recorder.record(CoverageEvent.SCANNED, oid)
            if review_capture is not None:
                review_capture.metadata(tag_text, "tag-object", find_machine_paths)
            del tag_text
            tag_targets[oid] = target
            if selection.tag_receiver_inventory is not None:
                tag_row = _native_new_same_name_tag(selection.request)
                header = result.raw.split(b"\n\n", 1)[0].split(b"\n")
                if (tag_row is not None and oid == tag_row.local_oid and target[1] == "commit"
                        and [line[4:] for line in header if line.startswith(b"tag ")]
                        == [tag_row.remote_ref.removeprefix(b"refs/tags/")]):
                    direct_tag_commit = target[0]
        elif result.object_type == "tree":
            if not isinstance(result, _VerifiedTreeInventory):
                retain_tree(oid, result.raw)
        elif result.object_type == "blob":
            # Only the raw receipt path retains the full list of blob IDs.
            # Compact receipts seal the exact SQLite-backed set instead.
            if not indexed_objects and index.blob_count >= _MAX_BLOBS:
                return _refusal("PS-MSG-LIMIT", "blob-count")
            # The object reader has already admitted the complete frame.
            # A line or binary run is a detector subject, not an input quota.
            # Every path reuses only data whose identity is checked again.
            if isinstance(result, _VerifiedBlobInventory):
                size, sha256, binary = result.size, result.content_sha256, result.binary
            else:
                size = len(result.raw)
                sha256, binary = hashlib.sha256(result.raw).digest(), _is_binary(result.raw)
            aggregate_blobs += size
            index.add_blob(oid, size, sha256, binary)
        else:
            return _refusal("PS-MSG-FRAME", "object-type")
        result = None  # Release the previous blob before the next reader allocation.
        acquisition_progress.step()
    await verify_commit_metadata()
    acquisition_progress.finish()

    expected_objects = index.selected_objects(sorted_ids=lexical_acquisition) if indexed_objects else selection.object_oids
    if any(a != b for a, b in zip_longest(index.acquired_oids(), expected_objects)):
        return _refusal("PS-MSG-COVERAGE", "object-set")
    commit_problem = index.commit_coverage_problem(
        check_parents=selection.indexed_parent_graph or bool(selection.expected_parents),
    )
    if commit_problem is not None:
        return _refusal("PS-MSG-COVERAGE", commit_problem)
    coverage = None
    if not native:
        coverage = coverage_recorder.proof()
        if isinstance(coverage, Refusal):
            return coverage
    for target_oid, declared_type in tag_targets.values():
        actual_type = index.acquired_kind(target_oid)
        if actual_type is None:
            if excluded_tag_targets is None:
                return _refusal("PS-MSG-FRAME", "tag-target")
            actual_type = excluded_tag_targets.setdefault(target_oid, declared_type)
        if actual_type != declared_type:
            return _refusal("PS-MSG-FRAME", "tag-target")

    async def load_tree(oid: str) -> tuple[TreeEntry, ...] | _VerifiedTreeInventory | Refusal:
        streamed = index.streamed_tree(oid)
        if streamed is not None:
            return streamed
        cached = tree_cache.get(oid)
        if cached is not None:
            tree_cache.move_to_end(oid)
            raw = cached[0]
            if isinstance(raw, tuple):
                return raw
        else:
            result = await reader.read(
                oid, "tree", scan_deadline=scan_deadline, **inventory_options,
            )
            if isinstance(result, Refusal):
                return result
            if isinstance(result, _VerifiedTreeInventory):
                if result.returned_oid != oid or result != index.streamed_tree(oid):
                    return _refusal("PS-MSG-COVERAGE", "object-content-identity")
                return result
            if (result.returned_oid != oid or result.object_type != "tree"
                    or _git_object_content_oid(result, selection.object_format) != oid):
                return _refusal("PS-MSG-COVERAGE", "object-content-identity")
            raw = result.raw
        # Parse at first traversal, not during acquisition, so errors are not
        # moved ahead of the original checks. Reuse only successful results.
        entries = _parse_tree(raw, selection.object_format)
        if not isinstance(entries, Refusal) and not retain_tree(oid, entries) and cached is None:
            # A parsed tree may not fit even when its verified raw bytes do.
            retain_tree(oid, raw)
        return entries

    # Acquisition is complete. These small caches store immutable scope
    # membership and already-recorded tree visits, not object payloads.
    selected_tree_reached = lru_cache(maxsize=4096)(index.record_reached_tree)
    selected_blob = lru_cache(maxsize=4096)(index.has_blob)
    commit_roots = index.commit_roots()
    direct_trees = []
    direct_blobs = []
    if native:
        for root in selection.roots:
            selected = _follow_native_tag_chain(root, tag_targets.get, scan_deadline)
            if isinstance(selected, Refusal):
                return selected
            kind = index.acquired_kind(selected)
            if kind == "tree":
                direct_trees.append((root, selected))
            elif kind == "blob":
                direct_blobs.append((root, b"", selected))
    traversal_progress = _VerifiedWorkPhase("traversed", enabled=observe_work, budget=scan_deadline)
    compact_frontier = indexed_objects
    stack = _PendingTrees(index.db) if compact_frontier else []
    clean_tree_paths: OrderedDict[bytes, None] = OrderedDict()
    for commit_oid, root_tree in chain(commit_roots, direct_trees):
        guard = _tree_traversal_guard(
            deadline=scan_deadline,
            frontier=0,
        )
        if guard is not None:
            return guard
        stack.append((root_tree, b"", ()))
        while stack:
            guard = _tree_traversal_guard(
                deadline=scan_deadline,
                frontier=0 if compact_frontier else len(stack),
            )
            if guard is not None:
                return guard
            tree_oid, prefix, ancestors = stack.pop()
            if tree_oid in ancestors:
                return _refusal("PS-MSG-FRAME", "tree-cycle")
            entries = await load_tree(tree_oid)
            if isinstance(entries, Refusal):
                return entries
            unpublished_tree = selected_tree_reached(tree_oid)
            child_ancestors = ancestors + (tree_oid,)
            for entry in reversed(entries):
                guard = _tree_traversal_guard(
                    deadline=scan_deadline,
                    frontier=0 if compact_frontier else len(stack),
                )
                if guard is not None:
                    return guard
                path = prefix + (b"/" if prefix else b"") + entry.name
                if len(path) > _MAX_PATH_BYTES:
                    return _refusal("PS-MSG-LIMIT", "path-bytes")
                if (native and (unpublished_tree or index.had_receiver_tree_candidate(tree_oid))
                        and index.add_metadata(tree_oid, path)):
                    _scan_tree_path(path, tree_oid, find_machine_paths, findings,
                                    review_capture, clean_tree_paths)
                if entry.kind == "tree":
                    guard = _tree_traversal_guard(
                        deadline=scan_deadline,
                        frontier=0 if compact_frontier else len(stack) + 1,
                    )
                    if guard is not None:
                        return guard
                    stack.append((entry.oid, path, child_ancestors))
                elif entry.kind == "blob" and selected_blob(entry.oid):
                    subject = (commit_oid, path, entry.oid)
                    if not index.add(subject, entry.mode):
                        return _refusal("PS-MSG-COVERAGE", "duplicate-subject")
            # Each selected owner/path tree occurrence has finished its
            # entries; cycles, invalid paths and failed reads return first.
            traversal_progress.step()
    traversal_progress.finish()

    for subject in direct_blobs:
        index.add(subject, "")
    if not index.tree_coverage_complete():
        return _refusal("PS-MSG-COVERAGE", "tree-subjects")
    if not index.blob_coverage_complete():
        return _refusal("PS-MSG-COVERAGE", "blob-subjects")

    # Keep path-first finding/review order. Retain one current payload and a
    # bounded window of already verified plain text operands, never history size.
    # Rereads are at most the number of distinct blob/path pairs and share the
    # shared scan budget. No reread adds coverage events or receipt byte counts.
    classified_progress = _VerifiedWorkPhase("classified", enabled=observe_work, budget=scan_deadline)
    cached_blob_oid = None
    cached_framed_identity = None
    binary = False
    raw = b""
    result = None
    scanned_paths = 0
    previous_path = None
    prior_blobs = {}
    batch_text = native and matcher is not None and review_capture is None and review_evaluation is None
    pending_text = []
    pending_bytes = 0

    async def flush_text():
        nonlocal pending_bytes
        if not pending_text:
            return
        by_owner = await _ordered_text_owner_findings(
            pending_text, find_machine_paths, matcher, scan_deadline,
            max_findings=max(0, _MAX_FINDINGS - len(findings)),
        )
        for found in by_owner:
            _append_findings(findings, found)
            # Completed classification is work, not a clean verdict or a displayed finding.
            classified_progress.step()
        pending_text.clear()
        pending_bytes = 0

    async def classify_path(path, blob_oid, raw, binary):
        nonlocal pending_bytes, cached_framed_identity, private_receipt
        path_reviewed = False
        first_finding = len(findings) if private_receipt is not None else None
        decoded_path = path.decode("utf-8", "surrogateescape")
        machine_path_lines = None
        if not binary and selection.prior_receiver_roots:
            modes = {mode if commit else None for _, mode, commit in index.owners(path, blob_oid)}
            if len(modes) == 1 and modes <= {"100644", "100755"}:
                machine_path_lines = await _unpublished_machine_path_lines(
                    selection, path, raw, next(iter(modes)), find_machine_paths,
                    scan_deadline, prior_blobs, reader,
                    before_suspend=flush_text if pending_text else None,
                )
        staged = isinstance(raw, _StagedHistoryBlob)
        if batch_text and not staged and not binary and len(raw) <= _TEXT_OWNER_WINDOW_BYTES:
            if pending_bytes + len(raw) > _TEXT_OWNER_WINDOW_BYTES:
                await flush_text()
            pending_text.append((raw, decoded_path, machine_path_lines))
            pending_bytes += len(raw)
            if len(pending_text) >= _TEXT_OWNER_WINDOW_PATHS:
                await flush_text()
            return None

        if pending_text:
            await flush_text()
        if not native:
            _append_findings(findings, _filename_findings(decoded_path, "history-blob"))
        if review_capture is not None:
            review_capture.observe(raw, path, blob_oid,
                index.owners(path, blob_oid),
                selection.object_format.name, binary=binary)
        if binary:
            # A full diagnostic sample cannot establish that another subject
            # is clean. Keep one detection slot per binary in private capture.
            room = max(1 if review_capture is not None else 0, _MAX_FINDINGS - len(findings))
            if matcher is None:
                content_findings = _binary_content_hits(
                    raw, decoded_path, find_machine_paths, max_findings=room,
                )
            else:
                content_findings = await _binary_content_hits_with_matcher(
                    raw, decoded_path, find_machine_paths, matcher, scan_deadline, max_findings=room,
                )
            if review_capture is not None and content_findings:
                review_capture.unsupported.add("binary-subject")
        elif review_evaluation is not None:
            content_findings = []
            shown_locations = set()
            for commit_oid, git_mode, is_commit in index.owners(path, blob_oid):
                if _time_left(scan_deadline, asyncio.get_running_loop().time) <= 0:
                    return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
                if not is_commit:
                    _append_findings(content_findings, _blob_content_hits(
                        raw, decoded_path, find_machine_paths,
                        subject_kind="git-object-blob", max_findings=max(0, _MAX_FINDINGS - len(content_findings)),
                    ))
                    continue
                unresolved = review_evaluation.scan_text_subject(
                    raw, decoded_path, find_machine_paths, subject_kind="history-blob",
                    mode="range-blob-text", commit_oid=commit_oid, raw_path=path,
                    blob_oid=blob_oid, git_mode=git_mode, machine_path_lines=machine_path_lines,
                )
                # This owner was evaluated even if the display sample is full.
                classified_progress.step()
                path_reviewed = True
                # Policy still evaluates every commit. Only the display sample
                # groups unresolved rows for this exact path/blob pair.
                for row in unresolved:
                    if len(content_findings) >= _MAX_FINDINGS:
                        break
                    location = (row.failure_id, row.line, row.detector_class)
                    if location not in shown_locations:
                        shown_locations.add(location)
                        content_findings.append(row)
        elif matcher is not None:
            content_findings = await _text_content_hits_with_matcher(
                raw, decoded_path, find_machine_paths, matcher, scan_deadline,
                max_findings=max(0, _MAX_FINDINGS - len(findings)),
                machine_path_lines=machine_path_lines,
            )
        else:
            content_findings = _blob_content_hits(
                raw,
                decoded_path,
                find_machine_paths,
                subject_kind="history-blob",
                max_findings=max(0, _MAX_FINDINGS - len(findings)),
                machine_path_lines=machine_path_lines,
            )
        if (diagnostic_objects and not native and any(row.detector_class == "machine-path"
                                                      and row.failure_id == "PS-FINDING-CONTENT"
                                                      for row in content_findings)):
            # Isolated diagnostic identity; cache only for the current payload.
            if not staged and cached_framed_identity is None:
                framed = hashlib.new(selection.object_format.name)
                framed.update(f"blob {len(raw)}\0".encode("ascii"))
                framed.update(raw)
                cached_framed_identity = framed.hexdigest() == blob_oid
            if staged or cached_framed_identity:
                object_context = (blob_oid, hashlib.sha256(path).hexdigest())
                content_findings = [
                    replace(row, history_object=object_context)
                    if row.detector_class == "machine-path" and row.failure_id == "PS-FINDING-CONTENT"
                    else row
                    for row in content_findings
                ]
        _append_findings(findings, content_findings)
        if first_finding is not None and first_finding < len(findings):
            # Acquisition verifies the Git frame; the normal per-path read verifies
            # size and SHA-256 against that exact inventory before classification.
            # No diagnostic re-read, re-hash or child process is needed here.
            try:
                private_receipt.observe(findings[first_finding:], blob_oid, path)
            except Exception:
                # The ordinary findings already exist. Discard an incomplete optional map.
                private_receipt.rows.clear()
                private_receipt = None
        if not path_reviewed:
            classified_progress.step()

    index.prepare_path_queries()
    for path, blob_oid in _buffered_blob_paths(index.path_pairs(), reader, blob_record=index.blob_record):
        if path != previous_path:
            previous_path = path
            prior_blobs.clear()
        scanned_paths += 1
        if _time_left(scan_deadline, asyncio.get_running_loop().time) <= 0:
            return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
        blob_record = index.blob_record(blob_oid)
        if blob_record is None:
            await flush_text()
            return _refusal("PS-MSG-COVERAGE", "blob-subjects")
        size, content_digest, binary = blob_record
        if size > _MAX_BLOB_BYTES:
            await flush_text()
            cached_blob_oid = cached_framed_identity = None
            raw = b""
            if stage_root is None:
                return _refusal("PS-MSG-READ", "blob-stage-owner")
            stage_reader = getattr(reader, "read_blob_stage", None)
            if stage_reader is None:
                return _refusal("PS-MSG-READ", "staged-blob-reader")
            async with stage_reader(
                blob_oid, object_format=selection.object_format, scan_deadline=scan_deadline,
                scratch_root=stage_root(),
            ) as stage:
                if isinstance(stage, Refusal):
                    return stage
                if (stage.returned_oid != blob_oid or stage.object_type != "blob"
                        or (stage.size, stage.content_sha256, stage.binary) != blob_record):
                    return _refusal("PS-MSG-COVERAGE", "object-content-identity")
                result = await classify_path(path, blob_oid, _StagedHistoryBlob(stage, scan_deadline), binary)
            if result is not None:
                return result
            continue
        if blob_oid != cached_blob_oid:
            cached_framed_identity = None
            raw = b""  # Release before allocating the next payload.
            result = None
            result = await reader.read(blob_oid, "blob", scan_deadline=scan_deadline)
            if isinstance(result, Refusal):
                await flush_text()
                return result
            if (result.returned_oid != blob_oid or result.object_type != "blob"
                    or len(result.raw) != size
                    or hashlib.sha256(result.raw).digest() != content_digest):
                await flush_text()
                return _refusal("PS-MSG-COVERAGE", "object-content-identity")
            if native:
                digest = hashlib.new(selection.object_format.name)
                digest.update(f"blob {size}\0".encode("ascii"))
                digest.update(result.raw)
                if digest.hexdigest() != blob_oid:
                    await flush_text()
                    return _refusal("PS-MSG-COVERAGE", "object-content-identity")
            raw = result.raw
            result = None
            cached_blob_oid = blob_oid
        result = await classify_path(path, blob_oid, raw, binary)
        if result is not None:
            return result
    if pending_text:
        await flush_text()
    classified_progress.finish()

    if native:
        for oid in index.acquired_oids(deferred=True):
            coverage_recorder.record(CoverageEvent.SCANNED, oid)
        coverage = coverage_recorder.proof()
        if isinstance(coverage, Refusal):
            return coverage

    canonical_subjects, canonical_paths = index.seal()
    if len(canonical_subjects) != index.subject_count or len(canonical_paths) != scanned_paths:
        return _refusal("PS-MSG-COVERAGE", "history-index")
    if native and isinstance(coverage, _ReceiptCoverage):
        identities = index.seal_native_identities()
        if isinstance(identities, Refusal):
            return identities
        canonical_objects, canonical_blobs, canonical_tags = identities
        if (len(canonical_objects) != coverage.expected_count
                or canonical_objects.digest != coverage.selection_set
                or len(canonical_tags) != len(tag_targets)):
            return _refusal("PS-MSG-COVERAGE", "history-index")
        object_digest, blob_digest = canonical_objects.digest, canonical_blobs.digest
    elif indexed_objects:
        if native or tag_targets:
            return _refusal("PS-MSG-COVERAGE", "object-set")
        canonical_objects = _seal_sorted_oids(b"object-set", index.selected_objects(sorted_ids=True))
        canonical_blobs = _seal_sorted_oids(b"blob-set", index.recorded_blob_ids())
        if len(canonical_objects) != len(selection.object_oids) or len(canonical_blobs) != index.blob_count:
            return _refusal("PS-MSG-COVERAGE", "history-index")
        canonical_tags = ()
        object_digest, blob_digest = canonical_objects.digest, canonical_blobs.digest
    else:
        if isinstance(tag_targets, _IndexedTagTargets):
            return _refusal("PS-MSG-COVERAGE", "tag-set")
        canonical_objects = tuple(sorted(selection.object_oids))
        canonical_blobs = tuple(index.recorded_blob_ids())
        canonical_tags = tuple(sorted(tag_targets))
        object_digest = _oid_set_digest(b"object-set", canonical_objects)
        blob_digest = _oid_set_digest(b"blob-set", canonical_blobs)
    commit_ids = selection.expected_oids
    if isinstance(commit_ids, _SealedRangeCommits):
        if (native or not isinstance(coverage, _ReceiptCoverage)
                or (coverage.expected_count, coverage.selection_set, coverage.selection_order)
                != (len(commit_ids), commit_ids.digest, commit_ids.order)):
            return _refusal("PS-MSG-COVERAGE", "commit-set")
        commit_digest = commit_ids.digest
    elif isinstance(commit_ids, _SealedRows):
        if (not native or not isinstance(coverage, _ReceiptCoverage)
                or not selection.indexed_parent_graph
                or index.bind_commit_selection() != commit_ids):
            return _refusal("PS-MSG-COVERAGE", "commit-set")
        commit_digest = commit_ids.digest
    else:
        commit_digest = _commit_set_digest(commit_ids)
    proof = HistoryProof(
        commit_ids,
        canonical_objects,
        canonical_blobs,
        aggregate_blobs,
        index.blob_count - index.binary_blob_count,
        index.binary_blob_count,
        canonical_subjects,
        canonical_paths,
        commit_digest,
        object_digest,
        blob_digest,
        canonical_subjects.digest,
        canonical_paths.digest,
        canonical_tags,
        direct_tag_commit,
    )
    # Synchronous detectors and proof hashing may cross the shared deadline.
    if _time_left(scan_deadline, asyncio.get_running_loop().time) <= 0:
        return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
    return proof, coverage, tuple(findings)


async def _scan_range_async(
    remote: str,
    destination: str,
    find_machine_paths,
    *,
    source_revision: str | None = None,
    tip_resolver: Callable[[float | None], str] | None = None,
    reader_factory: Callable[[], _AsyncGitObjectReader] = _AsyncGitObjectReader,
    coverage_observer: Callable[[CoverageEvent, str], None] | None = None,
    coverage_fault: CoverageFaultPort | None = None,
    scan_timeout: float = _SCAN_DEADLINE_SECONDS,
    review_evaluation: "ReviewEvaluation | None" = None,
    review_capture=None,
    receipt_coverage: bool = False,
    work_budget: _ScanInactivity | None = None,
    diagnostic_objects: bool = False,
    private_receipt=None,
) -> ScanOutcome:
    wall_deadline = work_budget if work_budget is not None else _new_scan_budget(scan_timeout)
    request = _range_request(remote, destination, source_revision)
    if isinstance(request, Refusal):
        return ScanOutcome("refusal", "range", refusal=request)
    try:
        storage = (_open_history_index(wall_deadline)
                   if globals().get("__injected_native_push__") is not None else nullcontext())
        with storage as index:
            options = {"history_index": index} if index is not None else {}
            selection = await _range_selection(
                request, wall_deadline, **options,
                **({"compact_graph": True} if receipt_coverage and index is not None else {}),
            )
            if isinstance(selection, Refusal):
                return ScanOutcome("refusal", "range", refusal=selection)
            if not selection.expected_oids:
                if (index is None and not receipt_coverage
                        and selection.destination_oid == selection.tip
                        and _destination_ref(selection.destination).startswith("refs/heads/")
                        and not selection.object_oids and not selection.expected_parents):
                    resolver = tip_resolver or (
                        lambda timeout=None: _resolve_commit(selection.source, timeout, object_format=selection.object_format)
                    )
                    try:
                        timeout = _remaining_seconds(wall_deadline)
                    except subprocess.TimeoutExpired:
                        return ScanOutcome("refusal", "range",
                                           refusal=_refusal("PS-MSG-READ-TIMEOUT", "deadline"),
                                           selection=selection)
                    drift = _confirm_tip(selection.tip, resolver, timeout)
                    if drift is None:
                        return ScanOutcome("up-to-date", "range", selection=selection)
                    return ScanOutcome("refusal", "range", refusal=drift, selection=selection)
                return ScanOutcome("refusal", "range", refusal=_refusal("PS-MSG-COVERAGE", "empty-selection"), selection=selection)
            outcome = await _scan_selected_history_async(
                selection, find_machine_paths, wall_deadline=wall_deadline, tip_resolver=tip_resolver,
                reader_factory=reader_factory, coverage_observer=coverage_observer, coverage_fault=coverage_fault,
                review_evaluation=review_evaluation, review_capture=review_capture,
                receipt_coverage=receipt_coverage and index is not None,
                diagnostic_objects=diagnostic_objects, **options,
                **({"private_receipt": private_receipt} if private_receipt is not None
                   and private_receipt.matches(selection) else {}),
            )
            return _inactivity_checked_outcome(outcome, wall_deadline)
    except subprocess.TimeoutExpired:
        return ScanOutcome("refusal", "range", refusal=_refusal("PS-MSG-READ-TIMEOUT", "deadline"))
    except sqlite3.Error:
        return ScanOutcome("refusal", "range", refusal=(
            _refusal("PS-MSG-READ-TIMEOUT", "deadline") if _time_left(wall_deadline) <= 0
            else _refusal("PS-MSG-READ", "coverage-storage")
        ))


async def _verify_excluded_tag_targets(
    targets: dict[str, str] | _IndexedExcludedTagTargets,
    object_format: GitObjectFormat, wall_deadline: float,
) -> Refusal | None:
    # Previously disclosed objects need exact identity and type, not a second
    # scan of their payload. The content reader has already been reaped.
    remaining = _time_left(wall_deadline)
    if remaining <= 0:
        return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
    deadline = asyncio.get_running_loop().time() + remaining
    reader = _AsyncGitObjectReader(argv=_range_git_argv("cat-file", "--batch-check"))
    try:
        pending = await reader.start()
        if pending is None:
            for oid, declared_type in targets.items():
                resolved = await reader.classify(oid, object_format=object_format, scan_deadline=deadline)
                if isinstance(resolved, Refusal):
                    pending = resolved
                    break
                if resolved.returned_oid != oid or resolved.object_type != declared_type:
                    pending = _refusal("PS-MSG-FRAME", "tag-target")
                    break
    except asyncio.CancelledError:
        pending = _refusal("PS-MSG-READ", "cancelled")
    except sqlite3.Error:
        pending = _refusal("PS-MSG-READ-TIMEOUT", "deadline") if _time_left(wall_deadline) <= 0 else (
            _refusal("PS-MSG-READ", "coverage-storage")
        )
    except Exception:
        pending = _refusal("PS-MSG-READ", "unexpected")
    finalization = await _finalize_reader(reader)
    if finalization is not None and finalization.failure_id == "PS-MSG-REAP" and reader.state is ReaderState.REAP_PENDING:
        finalization = await _finalize_reader(reader)
    if finalization is not None:
        return _with_initial_refusal(finalization, pending)
    certificate = reader.reap_certificate
    if certificate is None or not certificate.complete:
        return _with_initial_refusal(_refusal("PS-MSG-REAP", "certificate"), pending)
    if pending is None and asyncio.get_running_loop().time() >= deadline:
        return _refusal("PS-MSG-READ-TIMEOUT", "deadline")
    return pending


async def _scan_selected_history_async(
    selection: RangeSelection | NativePushSelection,
    find_machine_paths,
    *,
    wall_deadline: float,
    tip_resolver: Callable[[float | None], str] | None = None,
    reader_factory: Callable[[], _AsyncGitObjectReader] = _AsyncGitObjectReader,
    coverage_observer: Callable[[CoverageEvent, str], None] | None = None,
    coverage_fault: CoverageFaultPort | None = None,
    review_evaluation: "ReviewEvaluation | None" = None,
    review_capture=None,
    history_index: _HistoryIndex | None = None,
    receipt_coverage: bool = False,
    diagnostic_objects: bool = False,
    private_receipt=None,
) -> ScanOutcome:
    native = isinstance(selection, NativePushSelection)
    mode = "native-push" if native else "range"
    selection_fields = {"native_selection": selection} if native else {"selection": selection}
    if native and not selection.object_oids:
        empty = HistoryProof((), (), (), 0, 0, 0, (), (), _commit_set_digest(()),
                             _oid_set_digest(b"object-set", ()), _oid_set_digest(b"blob-set", ()),
                             _subject_set_digest(()), _path_set_digest(()))
        coverage = _build_coverage_proof((), (), (), (), allow_empty=True)
        return ScanOutcome("clean", mode, coverage=coverage, history=empty, **selection_fields)
    coverage_recorder = CoverageRecorder(
        selection.object_oids if native else selection.expected_oids, coverage_observer, coverage_fault,
        history_index=history_index,
        receipt_coverage=("objects" if native else "commits") if receipt_coverage else None,
    )
    pending: ScanOutcome | None = None
    acquired: tuple[
        HistoryProof, CoverageProof | _ReceiptCoverage, tuple[Finding, ...]
    ] | None = None
    reader: _AsyncGitObjectReader | None = None
    excluded_tag_targets: dict[str, str] | _IndexedExcludedTagTargets = (
        _IndexedExcludedTagTargets(history_index.db)
        if history_index is not None and coverage_recorder.compact_native_receipt else {}
    )

    if selection.object_oids:
        if (sys.platform == "win32" and reader_factory is _AsyncGitObjectReader
                and receipt_coverage and isinstance(selection.object_oids, _IndexedObjectSelection)):
            reader_factory = lambda: _AsyncGitObjectReader(buffered=True)
        reader = reader_factory()
        try:
            start_refusal = await reader.start()
            if start_refusal is not None:
                pending = ScanOutcome(
                    "refusal", mode, refusal=start_refusal, **selection_fields
                )
            else:
                loop = asyncio.get_running_loop()
                remaining = _time_left(wall_deadline)
                if remaining <= 0:
                    acquisition = _refusal("PS-MSG-READ-TIMEOUT", "deadline")
                else:
                    review_arguments = (
                        {"review_evaluation": review_evaluation}
                        if review_evaluation is not None else {}
                    )
                    if native:
                        review_arguments["excluded_tag_targets"] = excluded_tag_targets
                    if review_capture is not None:
                        review_arguments["review_capture"] = review_capture
                    if private_receipt is not None and not native:
                        review_arguments["private_receipt"] = private_receipt
                    if diagnostic_objects and not native:
                        review_arguments["diagnostic_objects"] = True
                    if history_index is not None:
                        review_arguments["history_index"] = history_index
                    if (selection.prior_receiver_roots
                            or globals().get("__injected_matcher_wire__") is not None):
                        review_arguments["reader_factory"] = reader_factory
                    acquisition = await _acquire_history(
                        selection,
                        reader,
                        find_machine_paths,
                        coverage_recorder,
                        wall_deadline if isinstance(wall_deadline, _ScanInactivity) else loop.time() + remaining,
                        **review_arguments,
                    )
                if isinstance(acquisition, Refusal):
                    pending = ScanOutcome(
                        "refusal", mode, refusal=acquisition, **selection_fields
                    )
                else:
                    acquired = acquisition
        except asyncio.CancelledError:
            pending = ScanOutcome(
                "refusal", mode,
                refusal=_refusal("PS-MSG-READ", "cancelled"),
                **selection_fields,
            )
        except Exception as exc:
            pending = ScanOutcome(
                "refusal", mode,
                refusal=(
                    _refusal("PS-INPUT-REFUSAL", reason)
                    if (reason := _review_failure_reason(exc)) is not None
                    else _refusal("PS-MSG-READ", "unexpected")
                ),
                **selection_fields,
            )

    if reader is None:
        certificate = None
        finalization = None
    else:
        finalization = await _finalize_reader(reader)
        if (
            finalization is not None
            and finalization.failure_id == "PS-MSG-REAP"
            and reader.state is ReaderState.REAP_PENDING
        ):
            finalization = await _finalize_reader(reader)
        certificate = reader.reap_certificate

    if acquired is not None and finalization is None:
        history, coverage, findings = acquired
        try:
            if native:
                if not excluded_tag_targets:
                    drift = None
                elif certificate is None or not certificate.complete:
                    drift = _refusal("PS-MSG-REAP", "certificate")
                else:
                    drift = await _verify_excluded_tag_targets(
                        excluded_tag_targets, selection.object_format, wall_deadline,
                    )
            else:
                resolver = tip_resolver or (
                    lambda timeout=None: _resolve_commit(selection.source, timeout, object_format=selection.object_format)
                )
                drift = _confirm_tip(selection.tip, resolver, max(0.001, _time_left(wall_deadline)))
        except Exception:
            pending = ScanOutcome(
                "refusal", mode,
                refusal=_refusal("PS-MSG-READ", "unexpected"),
                **selection_fields,
            )
        else:
            if drift is not None:
                pending = ScanOutcome(
                    "refusal", mode, refusal=drift, **selection_fields
                )
            elif findings:
                pending = ScanOutcome(
                    "findings", mode, file_count=len(history.paths),
                    findings=tuple(findings), **selection_fields,
                    coverage=coverage, history=history,
                )
            else:
                pending = ScanOutcome(
                    "clean", mode, file_count=len(history.paths),
                    **selection_fields,
                    coverage=coverage, history=history,
                )

    if pending is None:
        pending = ScanOutcome(
            "refusal", mode,
            refusal=_refusal("PS-MSG-COVERAGE", "empty-selection"),
            **selection_fields,
        )
    return _finalize_range_outcome(pending, finalization, certificate)


def _scan_range(
    remote: str,
    destination: str,
    find_machine_paths,
    *,
    source_revision: str | None = None,
    tip_resolver: Callable[[float | None], str] | None = None,
    review_evaluation: "ReviewEvaluation | None" = None,
    review_capture=None,
    scan_timeout: float = _SCAN_DEADLINE_SECONDS,
    receipt_coverage: bool = False,
    work_budget: _ScanInactivity | None = None,
    diagnostic_objects: bool = False,
    private_receipt=None,
) -> ScanOutcome:
    try:
        return asyncio.run(_scan_range_async(
            remote,
            destination,
            find_machine_paths,
            source_revision=source_revision,
            tip_resolver=tip_resolver,
            review_evaluation=review_evaluation, review_capture=review_capture,
            scan_timeout=scan_timeout, receipt_coverage=receipt_coverage,
            work_budget=work_budget, diagnostic_objects=diagnostic_objects,
            **({"private_receipt": private_receipt} if private_receipt is not None else {}),
        ))
    except KeyboardInterrupt:
        return ScanOutcome(
            "refusal", "range",
            refusal=_refusal("PS-MSG-READ", "cancelled"),
        )
    except Exception:
        return ScanOutcome(
            "refusal", "range",
            refusal=_refusal("PS-MSG-READ", "unexpected"),
        )


async def _scan_native_push_async(
    payload: object, find_machine_paths, *,
    reader_factory: Callable[[], _AsyncGitObjectReader] = _AsyncGitObjectReader,
    coverage_observer: Callable[[CoverageEvent, str], None] | None = None,
    coverage_fault: CoverageFaultPort | None = None,
    scan_timeout: float = _SCAN_DEADLINE_SECONDS,
    review_evaluation: "ReviewEvaluation | None" = None,
    review_capture=None,
    receiver_scope=None,
    receipt_coverage: bool = False,
    work_budget: _ScanInactivity | None = None,
) -> ScanOutcome:
    request = _native_push_request(payload)
    if isinstance(request, Refusal):
        return ScanOutcome("refusal", "native-push", refusal=request)
    if receiver_scope is not None:
        from transfer_binding import ScopeBinding
        if (type(receiver_scope) is not ScopeBinding
            or request.receiver_inventory
            or receiver_scope.endpoint_identity != request.endpoint_identity
            or receiver_scope.object_format != request.object_format.name):
            return ScanOutcome("refusal", "native-push", refusal=_refusal("PS-INPUT-REFUSAL", "receiver-scope"))
        request = replace(request, receiver_scope=receiver_scope,
                          selection_sha256=receiver_scope.selection_digest(payload))
    deadline = work_budget if work_budget is not None else _new_scan_budget(scan_timeout)
    try:
        root = _repo_root()
        policy = _load_review_policy_module()
        before, _exchanges = _capture_review_repository(policy, root, deadline)
        if before != request.repository_observation:
            return ScanOutcome("refusal", "native-push", refusal=_refusal("PS-INPUT-REFUSAL", "native-repository"))
        zero = "0" * request.object_format.hex_length
        roots = tuple(dict.fromkeys(row.local_oid for row in request.updates if row.local_oid != zero))
        storage = _open_history_index(deadline) if roots else nullcontext()
        with storage as index:
            selection = await _native_push_selection(
                request, deadline, roots, index, compact_graph=receipt_coverage,
            )
            if isinstance(selection, Refusal):
                return ScanOutcome("refusal", "native-push", refusal=selection)
            outcome = await _scan_selected_history_async(
                selection, find_machine_paths, wall_deadline=deadline,
                reader_factory=reader_factory, coverage_observer=coverage_observer,
                coverage_fault=coverage_fault, review_evaluation=review_evaluation,
                review_capture=review_capture, history_index=index,
                receipt_coverage=receipt_coverage,
            )
        if outcome.kind == "refusal":
            # This outcome cannot authorize publication. Preserve its first cause.
            return outcome
        if (outcome.kind == "clean" and outcome.history is not None
                and outcome.history.direct_tag_commit is not None):
            current_inventory = await _remote_ref_tip_oids(
                request.endpoint, deadline=asyncio.get_running_loop().time() + _remaining_seconds(deadline),
                object_format=request.object_format, no_redirect=True,
            )
            if isinstance(current_inventory, Refusal):
                return ScanOutcome("refusal", "native-push", refusal=current_inventory)
            if selection.tag_receiver_inventory != current_inventory:
                return ScanOutcome("refusal", "native-push", refusal=_refusal("PS-MSG-RANGE", "tag-receiver-currentness"))
        after, _exchanges = _capture_review_repository(policy, root, deadline)
        if after != before:
            return replace(outcome, kind="refusal", refusal=_refusal("PS-INPUT-REFUSAL", "native-repository-currentness"))
        return _inactivity_checked_outcome(outcome, deadline)
    except subprocess.TimeoutExpired:
        return ScanOutcome("refusal", "native-push", refusal=_refusal("PS-MSG-READ-TIMEOUT", "deadline"))
    except sqlite3.Error:
        return ScanOutcome("refusal", "native-push", refusal=(
            _refusal("PS-MSG-READ-TIMEOUT", "deadline") if _time_left(deadline) <= 0
            else _refusal("PS-MSG-READ", "coverage-storage")
        ))
    except (OSError, ValueError, RuntimeError):
        return ScanOutcome("refusal", "native-push", refusal=_refusal("PS-INPUT-REFUSAL", "native-selection"))


def _scan_native_push(payload: object, find_machine_paths, *,
                      review_evaluation: "ReviewEvaluation | None" = None,
                      scan_timeout: float = _SCAN_DEADLINE_SECONDS,
                      review_capture=None, receiver_scope=None,
                      receipt_coverage: bool = False,
                      work_budget: _ScanInactivity | None = None) -> ScanOutcome:
    try:
        return asyncio.run(_scan_native_push_async(payload, find_machine_paths,
                           review_evaluation=review_evaluation, review_capture=review_capture, scan_timeout=scan_timeout,
                           receiver_scope=receiver_scope, receipt_coverage=receipt_coverage,
                           work_budget=work_budget))
    except KeyboardInterrupt:
        return ScanOutcome("refusal", "native-push", refusal=_refusal("PS-MSG-READ", "cancelled"))
    except Exception:
        return ScanOutcome("refusal", "native-push", refusal=_refusal("PS-MSG-READ", "unexpected"))


def _serialize_native_receipt_v4(outcome: ScanOutcome) -> str:
    if outcome.native_selection is not None and outcome.native_selection.request.receiver_scope is not None:
        raise ValueError("scoped selection requires V5")
    return _serialize_native_receipt_common(outcome)


def _serialize_receiver_scoped_receipt_v5(outcome: ScanOutcome) -> str:
    if outcome.native_selection is None or outcome.native_selection.request.receiver_scope is None:
        raise ValueError("missing receiver scope")
    result = json.loads(_serialize_native_receipt_common(outcome))
    result["version"] = 5
    result["receiverScopeSha256"] = outcome.native_selection.request.receiver_scope.digest()
    return _native_json_bytes(result).decode("ascii")


def _ordered_receipt_selection_digest(object_ids: Iterable[str]) -> str:
    return _digest_frames(b"native-receipt-selection-order", (oid.encode("ascii") for oid in object_ids))


def _exact_oid_singleton(rows: tuple[str, ...] | _SealedOids, oid: str, domain: bytes) -> bool:
    if isinstance(rows, _SealedOids):
        return len(rows) == 1 and rows.singleton == oid and rows.digest == _oid_set_digest(domain, (oid,))
    return rows == (oid,)


def _serialize_native_receipt_common(outcome: ScanOutcome) -> str:
    selection, history, coverage = outcome.native_selection, outcome.history, outcome.coverage
    if outcome.kind != "clean" or selection is None or history is None or coverage is None:
        raise ValueError("native receipt")
    if isinstance(coverage, _ReceiptCoverage):
        expected_order = (
            selection.object_oids.order if isinstance(selection.object_oids, _IndexedObjectSelection)
            else _ordered_receipt_selection_digest(selection.object_oids)
        )
        exact_coverage = (
            isinstance(history.object_ids, _SealedOids)
            and isinstance(history.blob_ids, _SealedOids)
            and isinstance(history.tag_ids, _SealedOids)
            and coverage.expected_count == len(history.object_ids) == len(selection.object_oids)
            and coverage.selection_set == history.object_set == history.object_ids.digest
            and history.blob_set == history.blob_ids.digest
            and len(history.commit_ids) + len(history.blob_ids) + len(history.tag_ids) <= len(history.object_ids)
            and coverage.selection_order == expected_order
        )
    else:
        actual = _build_coverage_proof(coverage.expected_oids, coverage.requested_oids,
                                       coverage.acquired_oids, coverage.scanned_message_oids, allow_empty=True)
        exact_coverage = (
            not isinstance(selection.object_oids, _IndexedObjectSelection)
            and actual == coverage and set(coverage.expected_oids) == set(history.object_ids)
            and set(selection.object_oids) == set(history.object_ids)
            and tuple(sorted(set(history.object_ids))) == history.object_ids
            and set(history.blob_ids).issubset(history.object_ids)
            and set(history.tag_ids).issubset(history.object_ids)
            and history.object_set == _oid_set_digest(b"object-set", history.object_ids)
            and history.blob_set == _oid_set_digest(b"blob-set", history.blob_ids)
        )
    expected_commits = selection.expected_oids
    if isinstance(expected_commits, _SealedRows):
        exact_commits = (
            isinstance(coverage, _ReceiptCoverage)
            and selection.indexed_parent_graph
            and history.commit_ids == expected_commits
            and history.commit_set == expected_commits.digest
        )
    else:
        exact_commits = (
            isinstance(history.commit_ids, tuple)
            and history.commit_ids == expected_commits
            and history.commit_set == _commit_set_digest(history.commit_ids)
        )
    if (
        not exact_coverage
        or not exact_commits
        or history.subject_set != (
            history.subjects.digest if isinstance(history.subjects, _SealedRows)
            else _subject_set_digest(history.subjects)
        )
        or history.path_set != (
            history.paths.digest if isinstance(history.paths, _SealedRows)
            else _path_set_digest(history.paths)
        )
        or history.text_blobs + history.binary_blobs != len(history.blob_ids)
        or history.blob_bytes < 0
        or (history.object_ids and (outcome.reap_certificate is None or not outcome.reap_certificate.complete))
        or (not history.object_ids and outcome.reap_certificate is not None)
    ):
        raise ValueError("native coverage")
    request = selection.request
    review = outcome.review
    tag_only = {}
    if history.direct_tag_commit is not None:
        row = _native_new_same_name_tag(request)
        inventory = selection.tag_receiver_inventory
        if (row is None or not inventory or history.commit_ids or history.blob_ids
                or not _exact_oid_singleton(history.object_ids, row.local_oid, b"object-set")
                or not _exact_oid_singleton(history.tag_ids, row.local_oid, b"tag-set")
                or history.direct_tag_commit == row.local_oid
                or not selection.object_format.matches(history.direct_tag_commit)):
            raise ValueError("native tag-only coverage")
        tag_only["tagOnly"] = {"commit": history.direct_tag_commit, "tag": row.local_oid,
            "inventorySha256": hashlib.sha256(_native_json_bytes([
                [base64.b64encode(tip.refname).decode("ascii"), tip.oid, tip.peeled_oid]
                for tip in inventory
            ])).hexdigest()}
    return _native_json_bytes({
        "kind": "publication-safety-native", "version": 4, **tag_only,
        "status": "clean" if review is None else "qualified",
        "objectFormat": selection.object_format.name,
        "selectionSha256": request.selection_sha256,
        "repositoryObservationSha256": request.repository_observation_sha256,
        "endpointIdentity": request.endpoint_identity, "inputSha256": request.input_sha256,
        "updateSetSha256": request.update_set_sha256, "updates": len(request.updates),
        "commits": len(history.commit_ids), "commitSetSha256": history.commit_set,
        "objects": len(history.object_ids), "objectSetSha256": history.object_set,
        "coverageKind": "objects", "coverageSha256": coverage.coverage_digest,
        "tags": len(history.tag_ids), "blobs": len(history.blob_ids), "blobSetSha256": history.blob_set,
        "blobBytes": history.blob_bytes, "text": history.text_blobs, "binary": history.binary_blobs,
        "subjects": len(history.subjects), "subjectSetSha256": history.subject_set,
        "paths": len(history.paths), "pathSetSha256": history.path_set,
        "review": None if review is None else {"snapshotId": review.snapshot_id,
            "usedDecisions": [list(row) for row in review.used_decisions], "applied": review.applied,
            "appliedSet": review.applied_set, "usedToken": review.used_token},
    }).decode("ascii")


def _encode_receipt_token(value: str) -> str:
    if not value or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("receipt token")
    return quote(value, safe="-._~", encoding="utf-8", errors="strict")


def _serialize_range_receipt_v3(
    history: HistoryProof,
    remote: str,
    destination: str,
    source: str,
    tip: str,
    *,
    object_format: GitObjectFormat = _SHA1_OBJECT_FORMAT,
) -> str:
    if not history.commit_ids or not history.object_ids or history.tag_ids:
        raise ValueError("non-empty receipt")
    if (
        history.text_blobs + history.binary_blobs != len(history.blob_ids)
        or history.blob_bytes < 0
        or not object_format.matches(tip)
    ):
        raise ValueError("receipt fields")
    receipt = RangeReceiptV3(
        len(history.commit_ids),
        history.commit_set,
        len(history.object_ids),
        history.object_set,
        len(history.blob_ids),
        history.blob_set,
        history.blob_bytes,
        history.text_blobs,
        history.binary_blobs,
        len(history.subjects),
        history.subject_set,
        len(history.paths),
        history.path_set,
        _encode_receipt_token(remote),
        _encode_receipt_token(destination),
        _encode_receipt_token(source),
        tip,
    )
    return (
        "publication-safety: clean (range, receipt=v3, "
        f"commits={receipt.commits}, "
        f"commit-set={receipt.commit_set}, messages=complete, "
        f"objects={receipt.objects}, object-set={receipt.object_set}, "
        f"blobs={receipt.blobs}, blob-set={receipt.blob_set}, "
        f"blob-bytes={receipt.blob_bytes}, text={receipt.text}, "
        f"binary={receipt.binary}, subjects={receipt.subjects}, "
        f"subject-set={receipt.subject_set}, paths={receipt.paths}, "
        f"path-set={receipt.path_set}, history=complete, "
        f"remote={receipt.remote}, dst={receipt.destination}, "
        f"src={receipt.source}, tip={receipt.tip})"
    )


def _path_files(raw_path: str) -> tuple[list[str], dict[str, bytes]]:
    source = Path(raw_path)
    paths = sorted(p for p in source.rglob("*") if p.is_file()) if source.is_dir() else [source]
    blobs: dict[str, bytes] = {}
    labels: list[str] = []
    for path in paths:
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise RuntimeError(f"could not read path content for {str(path)!r}") from exc
        label = str(path)
        labels.append(label)
        blobs[label] = raw
    return labels, blobs


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scan publication content for secrets and machine-local paths."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--path")
    group.add_argument("--range", nargs=2, metavar=("REMOTE", "DST"))
    group.add_argument("--native-push", action="store_true")
    parser.add_argument("--range-source", metavar="REVISION")
    parser.add_argument("--history-diagnostics", action="store_true",
                        help="show safe commit-message locations for a manual --range scan")
    parser.add_argument("--private-history-receipt", nargs=5,
                        metavar=("LOCAL_WORKSPACE", "CHECKOUT", "SOURCE_OID", "DEST_OID", "REQUEST_ID"),
                        help="commission a private, non-sending receipt for one exact standalone range")
    parser.add_argument("legacy_path", nargs="?")
    return parser


def _filename_findings(
    path: str,
    subject_kind: str,
    *,
    display_locator: str | None = None,
    staged_index: int | None = None,
) -> list[Finding]:
    base = Path(path).name
    locator = _safe_locator(path, subject_kind)
    if base == ".env":
        return [Finding(
            "PS-FINDING-CONTENT", subject_kind, locator, 1, "filename-env",
            display_locator, staged_index,
        )]
    if base.casefold() == "secret.md":
        return [Finding(
            "PS-FINDING-CONTENT", subject_kind, locator, 1, "filename-secret",
            display_locator, staged_index,
        )]
    return []


def _staged_display_locator(path: str, find_machine_paths) -> str:
    normalized = path.replace("\\", "/")
    segments = normalized.split("/")
    if (
        not normalized
        or normalized.startswith("/")
        or re.match(r"^[A-Za-z]:", normalized) is not None
        or any(not segment or segment in {".", ".."} for segment in segments)
        or any(ord(char) < 32 or ord(char) == 127 for char in normalized)
    ):
        return "redacted"
    if _filename_findings(normalized, "tracked-blob"):
        return "redacted"
    if _content_hits(
        normalized,
        normalized,
        find_machine_paths,
        subject_kind="commit-message",
        max_findings=1,
    ):
        return "redacted"
    try:
        return _encode_receipt_token(normalized)
    except (UnicodeError, ValueError):
        return "redacted"


# Small, internal inspection-only ZIP subset. These bounds do not define an
# asset release, general archive parser, or a policy for admitting larger files.
_RELEASE_ZIP_MAX_CONTAINER_BYTES = 4 * 1_048_576
_RELEASE_ZIP_MAX_MEMBER_BYTES = 1_048_576
_RELEASE_ZIP_MAX_EXPANDED_BYTES = 4 * 1_048_576
_RELEASE_ZIP_MAX_MEMBERS = 2048
_RELEASE_ZIP_SECONDS = 30.0
_RELEASE_ZIP_END = struct.Struct("<4s4H2LH")
_RELEASE_ZIP_LOCAL = struct.Struct("<4s5H3L2H")
# Only the fixed marker and variable-region lengths are needed for the
# bounded structural count. Leave actual member decoding to the library.
_RELEASE_ZIP_CENTRAL = struct.Struct("<4s24x3H12x")
_RELEASE_ZIP64_LOCATOR_SIZE = 20


@dataclass(frozen=True)
class _ReleaseZipProfile:
    container_bytes: int
    expanded_bytes: int
    members: int
    central_bytes: int
    member_bytes: int
    name_bytes: int
    seconds: float
    record_bytes: int | None = None
    member_records: int | None = None
    total_records: int | None = None


def _release_zip_default_profile() -> _ReleaseZipProfile:
    # The original small diagnostic remains the only ordinary profile.
    return _ReleaseZipProfile(
        container_bytes=_RELEASE_ZIP_MAX_CONTAINER_BYTES,
        expanded_bytes=_RELEASE_ZIP_MAX_EXPANDED_BYTES,
        members=_RELEASE_ZIP_MAX_MEMBERS,
        central_bytes=_RELEASE_ZIP_MAX_CONTAINER_BYTES,
        member_bytes=_RELEASE_ZIP_MAX_MEMBER_BYTES,
        name_bytes=_MAX_PATH_BYTES,
        seconds=_RELEASE_ZIP_SECONDS,
    )


# A fixed internal experiment, not an operator-selectable limit or a Release
# admission profile. A separately supervised benign fixture must qualify the
# full roster, bytes, records, work and resource envelope before any scale
# claim. No result from this profile authorizes transfer.
_RELEASE_ZIP_CALIBRATION_B = _ReleaseZipProfile(
    container_bytes=256 * 1_048_576,
    expanded_bytes=256 * 1_048_576,
    members=44_055,
    central_bytes=8 * 1_048_576,
    member_bytes=8 * 1_024,
    name_bytes=80,
    seconds=1200.0,
    record_bytes=256,
    member_records=40,
    total_records=1_500_000,
)


class _ReleaseZipRecordBudget:
    """Charge actual complete framed records before any detector selection."""

    def __init__(self, limit: int):
        self.limit = limit
        self.count = 0

    @property
    def remaining(self) -> int:
        return self.limit - self.count

    def records(self, rows, *, aggregate_limited: bool):
        try:
            for row in rows:
                # The canonical framer already has the remaining aggregate
                # bound. Retain this accounting consistency check as well.
                if self.remaining <= 0:
                    raise _BoundedTextRefusal("archive-record-count-limit")
                self.count += 1
                yield row
        except _BoundedTextRefusal as exc:
            if aggregate_limited and exc.args == ("record-count-limit",):
                raise _BoundedTextRefusal("archive-record-count-limit") from exc
            raise


@dataclass(frozen=True)
class _ReleaseZipMemberInspection:
    ordinal: int
    name_sha256: str
    kind: str
    size_bytes: int
    sha256: str | None
    status: str
    findings: tuple[Finding, ...] = ()
    finding_sample_limit_reached: bool = False
    incomplete_reason: str | None = None


@dataclass(frozen=True)
class _ReleaseZipInspection:
    status: str
    size_bytes: int | None
    sha256: str | None
    member_count: int | None
    members: tuple[_ReleaseZipMemberInspection, ...] = ()
    incomplete_reason: str | None = None
    logical_record_count: int | None = None
    publication_state: str = field(default="hold", init=False)


class _ReleaseZipReadRefusal(RuntimeError):
    """An incomplete bounded read, never a publication or source grant."""


class _ReleaseZipSource:
    """One bounded, non-owning cursor over an already admitted read source."""

    def __init__(self, stream, size: int, deadline: float):
        self._stream = stream
        self._size = size
        self._deadline = deadline
        self._position = 0
        self._charged = 0
        self._limit = _RELEASE_ZIP_END.size
        self._metadata: tuple[tuple[int, int], ...] = ()

    def bind_metadata(self, offset: int, size: int) -> None:
        end = self._size - _RELEASE_ZIP_END.size
        if (self._metadata or self._charged != _RELEASE_ZIP_END.size
                or offset < 0 or size < 0 or offset + size != end):
            raise _ReleaseZipReadRefusal("source-read-bound")
        locator = end - _RELEASE_ZIP64_LOCATOR_SIZE
        regions = [(offset, end), (end, self._size)]
        if locator >= 0:
            regions.append((locator, end))
        self._metadata = tuple(regions)
        # The actual central prewalk and stock roster reader consume at most
        # two central extents. Verified contiguous local headers, names and
        # payloads consume at most one local extent. The only other reads are
        # our ordinary end record/locator marker and the stock end/locator.
        self._limit = (2 * size + offset + 2 * _RELEASE_ZIP_END.size
                       + (4 + _RELEASE_ZIP64_LOCATOR_SIZE if locator >= 0 else 0))

    def _check_deadline(self):
        if time.monotonic() >= self._deadline:
            raise _ReleaseZipReadRefusal("deadline")

    def chunks_at(self, offset: int, size: int):
        self._check_deadline()
        if (type(offset) is not int or type(size) is not int or offset < 0 or size < 0
                or offset + size > self._size or self._charged + size > self._limit):
            raise _ReleaseZipReadRefusal("source-read-bound")
        self._charged += size
        if not size:
            return
        try:
            position = self._stream.seek(offset)
        except (OSError, ValueError) as exc:
            raise _ReleaseZipReadRefusal("source-read") from exc
        if type(position) is not int or position != offset:
            raise _ReleaseZipReadRefusal("source-read")
        remaining = size
        while remaining:
            self._check_deadline()
            requested = min(remaining, _READ_CHUNK_BYTES)
            try:
                chunk = self._stream.read(requested)
            except (OSError, ValueError) as exc:
                raise _ReleaseZipReadRefusal("source-read") from exc
            if type(chunk) is not bytes or len(chunk) != requested:
                raise _ReleaseZipReadRefusal("source-read")
            remaining -= requested
            self._check_deadline()
            yield chunk

    def read_at(self, offset: int, size: int) -> bytes:
        return b"".join(self.chunks_at(offset, size))

    # The maintained stock ZIP reader sees only its prevalidated ordinary
    # metadata ranges, never a generic path, unbounded suffix or member body.
    def tell(self) -> int:
        return self._position

    def seek(self, offset: int, whence: int = 0) -> int:
        if type(offset) is not int or type(whence) is not int or whence not in {0, 1, 2}:
            raise OSError("release metadata seek")
        position = offset + (0 if whence == 0 else self._position if whence == 1 else self._size)
        if not 0 <= position <= self._size:
            raise OSError("release metadata seek")
        self._position = position
        return position

    def read(self, size: int = -1) -> bytes:
        # Older ordinary ZipFile readers may request the precisely known
        # fixed EOCD tail with read() instead of read(22). No other unbounded
        # request is supported, including a comment/alternative tail scan.
        if size == -1 and self._position == self._size - _RELEASE_ZIP_END.size:
            size = _RELEASE_ZIP_END.size
        if (type(size) is not int or size < 0
                or not any(start <= self._position <= self._position + size <= end
                           for start, end in self._metadata)):
            raise _ReleaseZipReadRefusal("metadata-read-scope")
        data = self.read_at(self._position, size)
        self._position += size
        return data


def _release_zip_roster_refusal(source: _ReleaseZipSource, offset: int, size: int, count: int,
                                 deadline: float, profile: _ReleaseZipProfile) -> str | None:
    """Bound the actual ordinary central records before library allocation."""
    cursor = offset
    end = offset + size
    observed = 0
    while cursor < end:
        if time.monotonic() >= deadline:
            return "deadline"
        if observed >= profile.members:
            return "member-limit"
        if observed >= count:
            return "roster"
        if cursor + _RELEASE_ZIP_CENTRAL.size > end:
            return "member-framing"
        marker, name_size, extra_size, comment_size = _RELEASE_ZIP_CENTRAL.unpack(
            source.read_at(cursor, _RELEASE_ZIP_CENTRAL.size),
        )
        if (
            marker != b"PK" + bytes((1, 2))
            or not 0 < name_size <= profile.name_bytes
            or extra_size or comment_size
        ):
            return "member-framing"
        cursor += _RELEASE_ZIP_CENTRAL.size + name_size
        if cursor > end:
            return "member-framing"
        observed += 1
    if observed != count:
        return "roster"
    return "deadline" if time.monotonic() >= deadline else None


def _release_zip_member_name(info: zipfile.ZipInfo, normalize, max_name_bytes: int) -> tuple[str, bytes]:
    name = info.orig_filename
    directory = info.is_dir()
    part_name = name[:-1] if directory else name
    parts = part_name.split("/")
    if (
        name != info.filename
        or normalize("NFC", name) != name
        or any(
            not part or part in {".", ".."} or part.rstrip(" .") != part
            for part in parts
        )
        or ":" in name or chr(92) in name
        or any(not char.isprintable() for char in name)
    ):
        raise ValueError("member-name")
    encoded = name.encode("utf-8" if info.flag_bits & 0x800 else "cp437")
    if len(encoded) > max_name_bytes:
        raise ValueError("member-name-limit")
    return normalize("NFC", part_name.casefold()), encoded


def _release_zip_extent(source: _ReleaseZipSource, info: zipfile.ZipInfo, name: bytes,
                        central_offset: int, zip_module) -> tuple[int, int, int]:
    # Use the library's central roster, but require a single unambiguous
    # ordinary local extent for each record in this small supported subset.
    if (
        info.header_offset < 0
        or info.header_offset + _RELEASE_ZIP_LOCAL.size > central_offset
        or info.extra or info.comment or info.volume != 0 or info.reserved != 0
        or info.extract_version not in {10, 20}
        or info.flag_bits & ~0x806
        or info.compress_type not in {zip_module.ZIP_STORED, zip_module.ZIP_DEFLATED}
        or (info.compress_type == zip_module.ZIP_STORED
            and (info.flag_bits & 0x6 or info.compress_size != info.file_size))
        or (info.compress_type == zip_module.ZIP_DEFLATED and info.extract_version != 20)
        or info.file_size < 0 or info.compress_size < 0
    ):
        raise ValueError("member-framing")
    (marker, version, flags, method, _time, _date, crc, compressed,
     expanded, name_size, extra_size) = _RELEASE_ZIP_LOCAL.unpack(
        source.read_at(info.header_offset, _RELEASE_ZIP_LOCAL.size),
    )
    name_start = info.header_offset + _RELEASE_ZIP_LOCAL.size
    start = name_start + name_size
    end = start + compressed
    if (
        marker != b"PK" + bytes((3, 4)) or version != info.extract_version
        or flags != info.flag_bits or method != info.compress_type
        or crc != info.CRC or compressed != info.compress_size or expanded != info.file_size
        or extra_size != 0 or name_size != len(name) or end > central_offset
        or source.read_at(name_start, name_size) != name
    ):
        raise ValueError("member-framing")
    return info.header_offset, start, end


def _release_zip_member_kind(info: zipfile.ZipInfo) -> str | None:
    directory = info.is_dir()
    if bool(info.external_attr & 0x10) != directory or info.external_attr & 0xffff & ~0x37:
        return None
    if info.create_system == 3:
        expected = stat.S_IFDIR if directory else stat.S_IFREG
        if stat.S_IFMT(info.external_attr >> 16) != expected:
            return None
    elif info.create_system == 0:
        if info.external_attr & ~0x37:
            return None
    else:
        return None
    if directory and info.file_size != 0:
        return None
    return "directory" if directory else "regular"


def _release_zip_payload(source: _ReleaseZipSource, info: zipfile.ZipInfo, start: int, end: int,
                         zip_module, compression) -> bytes:
    # Declared expansion was bounded before reading any payloads. Stored
    # extent length already matches; deflate consumes bounded encoded chunks,
    # retaining no complete compressed extent or unproved expanded payload.
    if info.compress_type == zip_module.ZIP_STORED:
        payload = source.read_at(start, end - start)
    else:
        decoder = compression.decompressobj(-compression.MAX_WBITS)
        expanded = bytearray()
        for chunk in source.chunks_at(start, end - start):
            if decoder.eof:
                raise ValueError("member-stream")
            expanded.extend(decoder.decompress(chunk, info.file_size - len(expanded) + 1))
            if len(expanded) > info.file_size or decoder.unused_data or decoder.unconsumed_tail:
                raise ValueError("member-stream")
        if not decoder.eof:
            raise ValueError("member-stream")
        payload = bytes(expanded)
    if len(payload) != info.file_size or compression.crc32(payload) != info.CRC:
        raise ValueError("member-content")
    return payload


def _release_zip_text_limits(size: int) -> tuple[int, int]:
    # One complete logical record cannot exceed the verified member size,
    # and every nonempty or delimiter-only record consumes at least one byte.
    # No shorter production profile is added to the admitted member bound.
    if not 0 <= size <= _RELEASE_ZIP_MAX_MEMBER_BYTES:
        raise _BoundedTextRefusal("member-byte-count")
    return size, size


def _release_zip_member_chunks(payload: bytes):
    for offset in range(0, len(payload), _READ_CHUNK_BYTES):
        yield payload[offset:offset + _READ_CHUNK_BYTES]


def _release_zip_text_findings(payload: bytes, path: str, find_machine_paths,
                               max_findings: int, deadline: float,
                               *, profile: _ReleaseZipProfile,
                               record_budget: _ReleaseZipRecordBudget | None) -> list[Finding]:
    aggregate_limited = False
    if record_budget is None:
        max_record_bytes, max_records = _release_zip_text_limits(len(payload))
    else:
        # The fixed calibration profile has intentionally narrow record
        # dimensions. The ordinary size-derived framing remains unchanged.
        if profile.record_bytes is None or profile.member_records is None:
            raise _BoundedTextRefusal("member-byte-count")
        max_record_bytes = min(len(payload), profile.record_bytes)
        max_records = min(len(payload), profile.member_records)
        # The same canonical framer must refuse before emitting a record
        # beyond the aggregate bound, including a zero remaining allowance.
        aggregate_limited = record_budget.remaining <= max_records
        max_records = min(max_records, record_budget.remaining)
    if not (0 <= max_record_bytes <= len(payload) and 0 <= max_records <= len(payload)):
        raise _BoundedTextRefusal("member-byte-count")
    view = memoryview(payload)
    acquired = 0
    source_complete = records_complete = False
    subject = "release-asset-member"

    def check_deadline():
        if time.monotonic() >= deadline:
            raise _BoundedTextRefusal("deadline")

    def chunks():
        nonlocal acquired, source_complete
        for chunk in _release_zip_member_chunks(payload):
            check_deadline()
            if type(chunk) is not bytes or not 0 < len(chunk) <= _READ_CHUNK_BYTES:
                raise _BoundedTextRefusal("member-byte-count")
            end = acquired + len(chunk)
            if end > len(payload) or view[acquired:end] != chunk:
                raise _BoundedTextRefusal("member-byte-count")
            acquired = end
            yield chunk
        if acquired != len(payload):
            raise _BoundedTextRefusal("member-byte-count")
        check_deadline()
        source_complete = True

    def validate_text(text):
        # Check representation before the shared line framer discards any
        # separator; do not silently accept another text representation.
        if any(not char.isprintable() and char not in "\t\n\r" for char in text):
            raise _BoundedTextRefusal("unsupported-text")

    def rows():
        nonlocal records_complete
        records = _staged_text_records(
            chunks(), "strict", max_record_bytes=max_record_bytes,
            max_records=max_records, validate_decoded=validate_text,
        )
        if record_budget is not None:
            records = record_budget.records(records, aggregate_limited=aggregate_limited)
        for number, offset, _byte, line in _select_text_rows(records, path, subject):
            check_deadline()
            yield number, offset, line, None
        records_complete = True

    with closing(rows()) as framed:
        findings = _text_findings(framed, path, find_machine_paths, subject, max_findings)
    if not source_complete or not records_complete:
        raise _BoundedTextRefusal("record-incomplete")
    check_deadline()
    return findings


def _release_zip_member_findings(info: zipfile.ZipInfo, text_payload: bytes | None,
                                 ordinal: int, find_machine_paths,
                                 deadline: float, *, profile: _ReleaseZipProfile,
                                 record_budget: _ReleaseZipRecordBudget | None) -> tuple[tuple[Finding, ...], str | None]:
    # Archive names and bytes are not Git source subjects. Keep this closed
    # scope out of source-specific annotations and historical dispositions.
    findings = _filename_findings(info.filename, "release-asset-member-name")
    findings.extend(_content_hits(
        info.filename, info.filename, find_machine_paths,
        subject_kind="release-asset-member-name",
        max_findings=max(0, _MAX_FINDINGS - len(findings)),
    ))
    reason = None
    if text_payload is not None:
        try:
            # Retain body findings only after complete byte and logical-record
            # framing, including the strict decoder's final EOF check.
            findings.extend(_release_zip_text_findings(
                text_payload, info.filename, find_machine_paths,
                max(0, _MAX_FINDINGS - len(findings)), deadline,
                profile=profile, record_budget=record_budget,
            ))
        except UnicodeError:
            reason = "invalid-utf8"
        except _BoundedTextRefusal as exc:
            reason = exc.args[0] if exc.args in {
                ("record-byte-limit",), ("record-count-limit",), ("member-byte-count",),
                ("record-incomplete",), ("unsupported-text",), ("deadline",),
                ("archive-record-count-limit",),
            } else "record-incomplete"
    # Do not expose a raw member name or matched content. The ordinal and
    # digest in the surrounding observation identify the exact private subject.
    return tuple(replace(finding, locator=f"member-{ordinal}", display_locator=None)
                 for finding in findings), reason


def _inspect_release_zip(raw: bytes, find_machine_paths) -> _ReleaseZipInspection:
    """Inspect a bounded immutable ordinary ZIP without authorizing publication.

    Direct UTF-8 text and empty typed directories are the supported member
    byte representations only, not semantic type, origin or binary assurance.
    Other representations remain unresolved; no extraction,
    nested decoding, receipt, policy evaluation, transport or public output.
    """
    if type(raw) is not bytes or len(raw) > _RELEASE_ZIP_MAX_CONTAINER_BYTES:
        return _ReleaseZipInspection("incomplete", None, None, None,
                                     incomplete_reason="container-limit-or-type")

    digest = hashlib.sha256(raw).hexdigest()
    deadline = time.monotonic() + _RELEASE_ZIP_SECONDS
    return _inspect_release_zip_source(BytesIO(raw), len(raw), digest, find_machine_paths, deadline)


def _inspect_release_zip_source(stream, size: int, digest: str, find_machine_paths,
                                deadline: float, *, _profile=None) -> _ReleaseZipInspection:
    """One internal parser for immutable bytes or the actual held fixture view."""
    if _profile is not None and _profile is not _RELEASE_ZIP_CALIBRATION_B:
        return _ReleaseZipInspection("incomplete", None, None, None,
                                     incomplete_reason="inspection-profile")
    profile = _release_zip_default_profile() if _profile is None else _profile
    if (type(size) is not int or not 0 <= size <= profile.container_bytes
            or type(digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or type(_READ_CHUNK_BYTES) is not int or _READ_CHUNK_BYTES <= 0):
        return _ReleaseZipInspection("incomplete", None, None, None,
                                     incomplete_reason="container-limit-or-type")
    source = _ReleaseZipSource(stream, size, deadline)
    members: list[_ReleaseZipMemberInspection] = []
    member_count = None
    record_budget = (
        None if profile.total_records is None else _ReleaseZipRecordBudget(profile.total_records)
    )

    def result(status: str, reason: str | None = None) -> _ReleaseZipInspection:
        return _ReleaseZipInspection(
            status, size, digest, member_count, tuple(members), reason,
            logical_record_count=None if record_budget is None else record_budget.count,
        )

    # These optional backends are not dependencies of the existing Git/path
    # scanner entry points (including the bundled minimal Python runtime).
    try:
        import unicodedata
        import zipfile
        import zlib
    except ImportError:
        return result("incomplete", "archive-backend-unavailable")
    except Exception:
        return result("incomplete", "inspection-error")

    try:
        if size < _RELEASE_ZIP_END.size:
            return result("incomplete", "framing")
        end_offset = size - _RELEASE_ZIP_END.size
        (marker, disk, central_disk, disk_count, count, central_size,
         central_offset, comment_size) = _RELEASE_ZIP_END.unpack(
            source.read_at(end_offset, _RELEASE_ZIP_END.size),
        )
        if (
            marker != b"PK" + bytes((5, 6)) or disk or central_disk or disk_count != count
            or comment_size or central_offset + central_size != end_offset
        ):
            return result("incomplete", "framing")
        if count > profile.members:
            return result("incomplete", "member-limit")
        if central_size > profile.central_bytes:
            return result("incomplete", "central-limit")
        source.bind_metadata(central_offset, central_size)
        # No alternative end-directory metadata may replace the validated
        # ordinary directory coordinates used by the library.
        locator_offset = end_offset - _RELEASE_ZIP64_LOCATOR_SIZE
        if locator_offset >= 0 and source.read_at(locator_offset, 4) == b"PK" + bytes((6, 7)):
            return result("incomplete", "unsupported-framing")
        refusal = _release_zip_roster_refusal(
            source, central_offset, central_size, count, deadline, profile,
        )
        if refusal is not None:
            return result("incomplete", refusal)

        with zipfile.ZipFile(source) as container:
            infos = container.infolist()
            if len(infos) != count or container.comment or container.start_dir != central_offset:
                return result("incomplete", "roster")
            member_count = len(infos)
            extents: list[tuple[int, int, int]] = []
            names: dict[str, bool] = {}
            central_observed = 0
            total_expanded = 0
            for info in infos:
                if time.monotonic() >= deadline:
                    return result("incomplete", "deadline")
                key, encoded_name = _release_zip_member_name(
                    info, unicodedata.normalize, profile.name_bytes,
                )
                if key in names:
                    return result("incomplete", "member-alias")
                names[key] = info.is_dir()
                central_observed += _RELEASE_ZIP_CENTRAL.size + len(encoded_name)
                extents.append(_release_zip_extent(source, info, encoded_name, central_offset, zipfile))
                total_expanded += info.file_size
                if (info.file_size > profile.member_bytes
                        or total_expanded > profile.expanded_bytes):
                    return result("incomplete", "expanded-limit")
            for key in names:
                if time.monotonic() >= deadline:
                    return result("incomplete", "deadline")
                parts = key.split("/")
                if any(names.get("/".join(parts[:n])) is False for n in range(1, len(parts))):
                    return result("incomplete", "member-alias")
            cursor = 0
            for offset, _start, end in sorted(extents):
                if offset != cursor:
                    return result("incomplete", "member-framing")
                cursor = end
            if cursor != central_offset or central_observed != central_size:
                return result("incomplete", "framing")

            for ordinal, (info, (_offset, start, end)) in enumerate(zip(infos, extents), 1):
                if time.monotonic() >= deadline:
                    return result("incomplete", "deadline")
                member_digest = None
                kind = _release_zip_member_kind(info)
                text_payload = None
                incomplete_reason = "unsupported-member-type" if kind is None else None
                if kind is not None:
                    payload = _release_zip_payload(source, info, start, end, zipfile, zlib)
                    member_digest = hashlib.sha256(payload).hexdigest()
                    if kind == "regular":
                        if zipfile.is_zipfile(BytesIO(payload)):
                            kind, incomplete_reason = None, "nested-archive"
                        else:
                            text_payload = payload
                findings, text_reason = _release_zip_member_findings(
                    info, text_payload, ordinal, find_machine_paths, deadline,
                    profile=profile, record_budget=record_budget,
                )
                if text_payload is not None:
                    if text_reason is None:
                        kind = "utf8-text"
                    else:
                        kind, incomplete_reason = None, text_reason
                members.append(_ReleaseZipMemberInspection(
                    ordinal, hashlib.sha256(info.orig_filename.encode("utf-8")).hexdigest(),
                    kind or "unsupported", info.file_size, member_digest,
                    "incomplete" if kind is None else "findings" if findings else "completed-no-findings",
                    findings, len(findings) >= _MAX_FINDINGS, incomplete_reason,
                ))
                if text_reason == "archive-record-count-limit":
                    # The archive budget is exhausted by an actual excess
                    # record. Do not read or frame subsequent members.
                    return result("incomplete", text_reason)
                # This is a cooperative time bound across owned work units,
                # not a hard interruption or an alternate publication deadline.
                if time.monotonic() >= deadline:
                    return result("incomplete", "deadline")
    except KeyboardInterrupt:
        return result("incomplete", "cancelled")
    except _ReleaseZipReadRefusal as exc:
        return result("incomplete", exc.args[0] if exc.args in {
            ("deadline",), ("source-read",), ("source-read-bound",), ("metadata-read-scope",),
        } else "source-read")
    except (ValueError, RuntimeError, OSError, EOFError, zipfile.BadZipFile, struct.error, zlib.error):
        return result("incomplete", "invalid-or-unsupported")
    except Exception:
        return result("incomplete", "inspection-error")

    if time.monotonic() >= deadline:
        return result("incomplete", "deadline")
    if len(members) != member_count or any(member.status == "incomplete" for member in members):
        return result("incomplete", "member-unclassified")
    return result("findings" if any(member.findings for member in members)
                  else "completed-no-findings")


def _inspect_release_zip_fixture(*, workspace, checkout, leaf, expected_generation,
                                 expected_size, expected_sha256, find_machine_paths):
    """Scoped fixture-only local acquisition under the unchanged small profile."""
    return _inspect_release_zip_owned_fixture(
        workspace, checkout, leaf, expected_generation, expected_size, expected_sha256,
        find_machine_paths, _profile=None,
    )


def _inspect_release_zip_calibration_fixture(*, workspace, checkout, leaf, expected_generation,
                                             expected_size, expected_sha256, find_machine_paths):
    """Fixed test-only held fixture diagnostic; not a scale or admission grant."""
    return _inspect_release_zip_owned_fixture(
        workspace, checkout, leaf, expected_generation, expected_size, expected_sha256,
        find_machine_paths, _profile=_RELEASE_ZIP_CALIBRATION_B,
    )


def _inspect_release_zip_owned_fixture(workspace, checkout, leaf, expected_generation,
                                       expected_size, expected_sha256, find_machine_paths,
                                       *, _profile):
    """Both diagnostics borrow the same genuine native owner and one inspector."""
    def incomplete(reason):
        return _ReleaseZipInspection("incomplete", None, None, None,
                                     incomplete_reason=reason)

    if _profile is not None and _profile is not _RELEASE_ZIP_CALIBRATION_B:
        return incomplete("inspection-profile")
    profile = _release_zip_default_profile() if _profile is None else _profile
    if (os.name != "nt" or not Path(__file__).is_absolute()
            or str(__file__).startswith(("<closure>/", "<closure>" + chr(92)))
            or any(name.startswith("__injected_") for name in globals())):
        return incomplete("local-fixture-owner-unavailable")
    try:
        owner = _standalone_private_owner_module().get("_release_fixture_intake")
        if not callable(owner):
            return incomplete("local-fixture-owner-unavailable")
        deadline = time.monotonic() + profile.seconds
        with owner(
            workspace, checkout, leaf, expected_generation, expected_size, expected_sha256,
            max_bytes=profile.container_bytes, chunk_bytes=_READ_CHUNK_BYTES,
            deadline=deadline,
        ) as (stream, observed_digest):
            if _profile is None:
                result = _inspect_release_zip_source(
                    stream, expected_size, observed_digest, find_machine_paths, deadline,
                )
            else:
                result = _inspect_release_zip_source(
                    stream, expected_size, observed_digest, find_machine_paths, deadline,
                    _profile=_profile,
                )
            if (not isinstance(result, _ReleaseZipInspection) or result.publication_state != "hold"
                    or result.size_bytes != expected_size or result.sha256 != expected_sha256):
                return incomplete("local-fixture-inspection")
        # No observation escapes before the native owner has settled its
        # revalidation and closes on the same held fixture.
        return result
    except KeyboardInterrupt:
        return incomplete("cancelled")
    except Exception:
        return incomplete("local-fixture-intake")


def _scan_content_blobs(
    mode: str,
    paths: list[str],
    blobs: dict[str, bytes],
    find_machine_paths,
    *,
    machine_path_lines_by_path: dict[str, frozenset[int] | None] | None = None,
    review_evaluation: "ReviewEvaluation | None" = None,
    review_bindings: dict[str, tuple[str, str, bytes]] | None = None,
) -> ScanOutcome:
    findings: list[Finding] = []
    subject_kind = "path-blob" if mode == "path" else "tracked-blob"
    if machine_path_lines_by_path is not None and (
        mode != "tracked" or set(machine_path_lines_by_path) != set(paths)
    ):
        raise RuntimeError("staged machine-path selection mismatch")
    for one_based_index, path in enumerate(paths, 1):
        staged_index = one_based_index if machine_path_lines_by_path is not None else None
        display_locator = (
            _staged_display_locator(path, find_machine_paths)
            if staged_index is not None
            else None
        )
        findings.extend(_filename_findings(
            path,
            subject_kind,
            display_locator=display_locator,
            staged_index=staged_index,
        ))
        raw = blobs[path]
        if _is_binary(raw):
            # Binary runs have no Git text-line baseline or text-review receipt.
            findings.extend(replace(finding, subject_kind=subject_kind,
                                    display_locator=display_locator, staged_index=staged_index)
                            for finding in _binary_content_hits(
                                raw, path, find_machine_paths,
                                max_findings=max(0, _MAX_FINDINGS - len(findings)),
                            ))
            continue
        content_arguments = {
            "subject_kind": subject_kind,
            "machine_path_lines": (
                machine_path_lines_by_path[path]
                if machine_path_lines_by_path is not None else None
            ),
            "display_locator": display_locator,
            "staged_index": staged_index,
        }
        if review_evaluation is not None and review_bindings is not None:
            git_mode, blob_oid, raw_path = review_bindings[path]
            findings.extend(review_evaluation.scan_text_subject(
                raw, path, find_machine_paths, **content_arguments,
                mode="staged-blob-text", commit_oid=None, raw_path=raw_path,
                blob_oid=blob_oid, git_mode=git_mode,
            ))
            continue
        findings.extend(_content_hits(
            raw.decode("utf-8", "replace"),
            path,
            find_machine_paths,
            **content_arguments,
        ))
    return ScanOutcome(
        "findings" if findings else "clean",
        mode,
        file_count=len(paths),
        findings=tuple(findings),
    )


def _format_outcome(outcome: ScanOutcome) -> tuple[str, str, int]:
    if outcome.kind == "up-to-date" and outcome.mode == "range":
        # A distinct nonzero status cannot be accepted as a clean scan by the gate.
        return "publication-safety: up-to-date; nothing to scan (no receipt)", "", 3
    if outcome.kind == "refusal":
        refusal = outcome.refusal or _refusal("PS-INPUT-REFUSAL", "unexpected")
        return (
            "",
            f"publication-safety: refusing id={refusal.failure_id} "
            f"reason={refusal.reason} phase={refusal.phase}",
            2,
        )
    if outcome.kind == "findings":
        lines: list[str] = []
        for finding in outcome.findings:
            if finding.subject_kind == "commit-message":
                lines.append(
                    f"{finding.failure_id} kind=commit-message field=message "
                    f"line={finding.line} class={finding.detector_class}"
                )
            else:
                if (
                    finding.subject_kind == "tracked-blob"
                    and finding.display_locator is not None
                    and finding.staged_index is not None
                    and finding.staged_index > 0
                ):
                    lines.append(
                        f"{finding.failure_id} kind=tracked-blob "
                        f"locator={finding.display_locator} "
                        f"staged-index={finding.staged_index} "
                        f"line={finding.line} class={finding.detector_class}"
                    )
                else:
                    lines.append(
                        f"{finding.failure_id} kind={finding.subject_kind} "
                        f"line={finding.line} class={finding.detector_class}"
                    )
        lines.append("publication-safety scan found potential tracked-content leak markers")
        return "", "\n".join(lines), 1
    review_suffix = ""
    if outcome.review is not None:
        review = outcome.review
        if (
            outcome.kind != "clean" or outcome.mode not in {"tracked", "range", "native-push"}
            or type(review.applied) is not int or review.applied <= 0
            or not review.used_decisions
            or tuple(sorted(set(review.used_decisions))) != review.used_decisions
            or re.fullmatch(r"[0-9a-f]{64}", review.snapshot_id) is None
            or re.fullmatch(r"[0-9a-f]{64}", review.applied_set) is None
            or re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", review.used_token) is None
        ):
            return "", "publication-safety: refusing id=PS-INPUT-REFUSAL reason=review-policy phase=input", 2
        review_suffix = (
            f", policy-snapshot={review.snapshot_id}, used-decisions={review.used_token}, "
            f"applied={review.applied}, applied-set={review.applied_set}, "
            "unresolved=0, evaluation=complete)"
        )
    if outcome.mode == "native-push":
        try:
            scoped = outcome.native_selection is not None and outcome.native_selection.request.receiver_scope is not None
            return (_serialize_receiver_scoped_receipt_v5(outcome) if scoped else _serialize_native_receipt_v4(outcome)), "", 0
        except (ValueError, TypeError, UnicodeError):
            return "", "publication-safety: refusing id=PS-INPUT-REFUSAL reason=native-receipt phase=input", 2
    if outcome.mode == "range":
        selection = outcome.selection
        coverage = outcome.coverage
        certificate = outcome.reap_certificate
        history = outcome.history
        if (
            selection is None
            or coverage is None
            or certificate is None
            or not certificate.complete
            or history is None
        ):
            return (
                "",
                "publication-safety: refusing id=PS-INPUT-REFUSAL "
                "phase=input reason=unexpected",
                2,
            )
        if isinstance(coverage, _ReceiptCoverage):
            exact = (
                coverage.expected_count > 0
                and coverage.expected_count == len(history.commit_ids) == len(selection.expected_oids)
                and coverage.selection_order == (selection.expected_oids.order if isinstance(selection.expected_oids, _SealedRangeCommits) else _ordered_receipt_selection_digest(selection.expected_oids))
                and history.commit_ids == selection.expected_oids
                and coverage.selection_set == history.commit_set == (history.commit_ids.digest if isinstance(history.commit_ids, _SealedRangeCommits) else _commit_set_digest(history.commit_ids))
            )
            if not exact:
                return "", "publication-safety: refusing id=PS-MSG-COVERAGE reason=receipt-binding phase=coverage", 2
        elif not coverage.scanned_message_oids:
            return (
                "",
                "publication-safety: refusing id=PS-MSG-COVERAGE "
                "reason=empty-selection phase=coverage",
                2,
            )
        try:
            line = _serialize_range_receipt_v3(
                history, selection.remote, selection.destination, selection.source,
                selection.tip, object_format=selection.object_format,
            )
            if review_suffix:
                line = line.replace("publication-safety: clean", "publication-safety: qualified", 1)[:-1] + review_suffix
            return (
                line,
                "",
                0,
            )
        except (ValueError, UnicodeError):
            return (
                "",
                "publication-safety: refusing id=PS-INPUT-REFUSAL "
                "phase=input reason=receipt",
                2,
            )
    count = outcome.file_count
    if review_suffix:
        if count <= 0:
            return "", "publication-safety: refusing id=PS-INPUT-REFUSAL reason=review-policy phase=input", 2
        return f"publication-safety: qualified (staged, examined={count}" + review_suffix, "", 0
    noun = "file" if count == 1 else "files"
    if count == 0 and outcome.mode == "tracked":
        return "publication-safety: clean (tracked, examined 0 files -- nothing staged)", "", 0
    return f"publication-safety: clean ({outcome.mode}, examined {count} {noun})", "", 0


def _inactivity_checked_outcome(
    outcome: ScanOutcome, budget: _ScanInactivity | None,
) -> ScanOutcome:
    if outcome.kind == "clean" and budget is not None and budget.remaining() <= 0:
        return replace(outcome, kind="refusal", refusal=_refusal("PS-MSG-READ-TIMEOUT", "deadline"))
    return outcome


def _emit_outcome(outcome: ScanOutcome, *, work_budget: _ScanInactivity | None = None) -> int:
    outcome = _inactivity_checked_outcome(outcome, work_budget)
    stdout, stderr, exit_code = _format_outcome(outcome)
    current = _inactivity_checked_outcome(outcome, work_budget)
    if current is not outcome:
        stdout, stderr, exit_code = _format_outcome(current)
    if stdout:
        print(stdout)
    if stderr:
        print(stderr, file=sys.stderr)
    return exit_code


def _save_private_history_receipt(receipt, workspace, repo_root):
    # This adapter is never resolved, loaded or invoked by a publishing process.
    owner = _standalone_private_owner_module()["write_private_history_receipt"]
    return owner(workspace, repo_root, receipt)


def _private_history_binding(policy, observed, remote, source, destination, tip, dest_oid, endpoint_id, policy_id):
    return {"repositorySha256": policy.repository_digest(observed["repository"]),
            "sourceOid": tip, "destinationOid": dest_oid, "endpointSha256": endpoint_id, "policySha256": policy_id,
            "sourceRefSha256": hashlib.sha256(os.fsencode(source)).hexdigest(),
            "destinationRefSha256": hashlib.sha256(os.fsencode(_destination_ref(destination))).hexdigest(),
            "remoteSha256": hashlib.sha256(os.fsencode(remote)).hexdigest()}


def read_private_reviewed_range(workspace, checkout, source_oid, destination_oid, request_id, *, remote, destination, source):
    """Owner-local reconciliation only: None means unavailable. No display, transfer or new range scan."""
    if (any(key.startswith("__injected_") for key in globals()) or not all(
            isinstance(name, str) and name and not name.startswith("-") for name in (remote, destination, source))):
        return None
    try:
        # Local observations require the commissioned checkout, not an ambient choice.
        root = _repo_root()
        cap = _PrivateHistoryReceipt.begin((workspace, checkout, source_oid, destination_oid, request_id), root)
        if cap is None:
            return None
        budget = _new_scan_budget(_SCAN_DEADLINE_SECONDS)
        obj_format = _detect_git_object_format(_remaining_seconds(budget))
        if _resolve_commit(source, _remaining_seconds(budget), object_format=obj_format) != source_oid:
            return None
        policy = _load_review_policy_module()
        snapshot = policy.read_policy_snapshot(policy.resolve_trusted_origin(), root)
        if not cap.qualified_policy(snapshot):
            return None
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            return None  # The standalone synchronous owner must not steal an existing event loop.
        async def configured_endpoint():
            # Only git remote get-url, never a network request at the read boundary.
            return await _unique_push_destination(remote, deadline=_loop_scan_deadline(budget))
        endpoint = asyncio.run(configured_endpoint())
        if isinstance(endpoint, Refusal):
            return None
        binding = _private_history_binding(policy, cap.repository, remote, source, destination, source_oid,
            destination_oid, hashlib.sha256(_native_json_bytes(endpoint)).hexdigest(), snapshot.snapshot_id)
        read = _standalone_private_owner_module()["read_private_history_receipt"]
        return read(cap.workspace, root, request_id, binding)
    except Exception:
        return None


def _private_capture_material(material, policy):
    """Validate supplied complete in-process material and return only its compact identity."""
    if (type(material) is not dict or set(material) != {"status", "packet", "content", "unsupported"}
            or material["status"] != "reviewable" or material["unsupported"] != []):
        raise ValueError("complete capture unavailable")
    packet, content = material["packet"], material["content"]
    if (type(packet) is not dict or set(packet) != {"packetId", "repository", "modes", "rangeScope", "occurrences"}
            or packet["modes"] != ["range-blob-text"] or type(content) is not dict
            or not 0 < len(content) <= _MAX_BLOBS):
        raise ValueError("complete capture shape")
    occurrences = packet["occurrences"]
    repo = packet["repository"]
    fmt = repo["objectFormat"]
    scope = packet["rangeScope"]
    if (fmt not in ("sha1", "sha256") or type(occurrences) is not list or not occurrences
            or type(scope) is not dict or set(scope) != {"kind", "commits"} or scope["kind"] != "exact-commits"
            or type(scope["commits"]) is not list or not 0 < len(scope["commits"]) <= _MAX_COMMITS):
        raise ValueError("complete capture scope")
    oid_length = 40 if fmt == "sha1" else 64
    commits = scope["commits"]
    if (any(type(oid) is not str or re.fullmatch(r"[0-9a-f]{%d}" % oid_length, oid) is None for oid in commits)
            or commits != sorted(set(commits))):
        raise ValueError("complete capture commits")
    expected = {}
    seen = set()
    metadata_bytes = 0
    for row in occurrences:
        body = {k: v for k, v in row.items() if k != "id"}
        identity = row["id"]
        if identity in seen or identity != policy.review_candidate_id(body):
            raise ValueError("complete capture occurrence identity")
        seen.add(identity)
        metadata_bytes += len(policy.C(row))
        if metadata_bytes > _MAX_REVIEW_CAPTURE_BYTES:
            raise ValueError("complete capture metadata budget")
        oid, sha, count = row["blobOid"], row["blobSha256"], row["blobByteCount"]
        if (not re.fullmatch(r"[0-9a-f]{%d}" % oid_length, oid)
                or not re.fullmatch(r"[0-9a-f]{64}", sha)
                or type(count) is not int or not 0 <= count <= _MAX_BLOB_BYTES):
            raise ValueError("complete capture object identity")
        previous = expected.setdefault(oid, (sha, count))
        if previous != (sha, count):
            raise ValueError("complete capture object conflict")
    if set(content) != expected.keys():
        raise ValueError("complete capture material set")
    total = 0
    identities = []
    for oid, (sha, count) in sorted(expected.items()):
        entry = content[oid]
        if (type(entry) is not dict or set(entry) != {"rawBase64", "sha256"}
                or entry["sha256"] != sha or type(entry["rawBase64"]) is not str
                or len(entry["rawBase64"]) != 4 * ((count + 2) // 3)):
            raise ValueError("complete capture material shape")
        total += count
        if total > _MAX_REVIEW_CAPTURE_BYTES:
            raise ValueError("complete capture material budget")
        raw = base64.b64decode(entry["rawBase64"], validate=True)
        if (len(raw) != count or hashlib.sha256(raw).hexdigest() != sha
                or _git_object_oid(fmt, "blob", raw) != oid
                or base64.b64encode(raw).decode("ascii") != entry["rawBase64"]):
            raise ValueError("complete capture material changed")
        identities.append([oid, sha, count])
    packet_id = policy.candidate_packet_id({k: v for k, v in packet.items() if k != "packetId"})
    if packet_id != packet["packetId"]:
        raise ValueError("complete capture packet changed")
    return {"packetId": packet_id, "packetSha256": hashlib.sha256(policy.C(packet)).hexdigest(),
            "contentSha256": hashlib.sha256(policy.C(identities)).hexdigest(),
            "occurrences": len(occurrences), "blobs": len(content), "bytes": total}


def _private_capture_commission(workspace, checkout, source_oid, destination_oid, request_id,
                                remote, destination, source):
    # Only the standalone, explicit in-process owner uses this preparation.
    if (any(key.startswith("__injected_") for key in globals()) or not all(
            isinstance(name, str) and name and not name.startswith("-") for name in (remote, destination, source))):
        return None
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        return None
    root = _repo_root()
    cap = _PrivateHistoryReceipt.begin((workspace, checkout, source_oid, destination_oid, request_id), root)
    if cap is None:
        return None
    namespace = _standalone_private_owner_module()
    if not namespace["_history_receipt_workspace"](cap.workspace, root):
        return None
    policy = _load_review_policy_module()
    snapshot = policy.read_policy_snapshot(policy.resolve_trusted_origin(), root)
    if not cap.qualified_policy(snapshot):
        return None
    return root, cap, namespace, policy, snapshot


def prepare_private_history_capture(workspace, checkout, source_oid, destination_oid, request_id, *,
                                    remote, destination, source, durable_custody=False):
    """Explicit owner-local non-sending capture.

    By default only the compact witness is persisted. On a separately selected
    fresh durable case, its original is stored in a distinct private companion
    by that same owner. Neither route receives a review or grants authority.
    """
    unavailable = {"status": "unavailable", "publicationAuthority": False, "stage": "commission"}
    if type(durable_custody) is not bool:
        return unavailable
    try:
        commission = _private_capture_commission(workspace, checkout, source_oid, destination_oid,
                                                  request_id, remote, destination, source)
        if commission is None:
            return unavailable
        root, cap, namespace, policy, before = commission
        unavailable["stage"] = "private-slot"
        if not namespace["private_capture_slot_available"](cap.workspace, root):
            return unavailable  # Reconcile an earlier request; never capture again to manufacture a receipt.
        unavailable["stage"] = "capture"
        witness = None

        def receive_capture(material, outcome, observed, capture_policy, deadline):
            nonlocal witness
            unavailable["stage"] = "coverage"
            sel, hist, cov, reader = outcome.selection, outcome.history, outcome.coverage, outcome.reap_certificate
            if (outcome.mode != "range" or outcome.kind not in ("clean", "findings") or outcome.refusal is not None
                    or sel is None or not cap.matches(sel) or observed != cap.repository or hist is None
                    or not isinstance(cov, CoverageProof) or reader is None or not reader.complete
                    or not cov.expected_count or not (cov.expected_count == cov.scanned_count == cov.acquired_count
                    == cov.requested_count == len(hist.commit_ids) == len(sel.expected_oids))
                    or hist.commit_ids != sel.expected_oids or deadline.remaining() <= 0):
                return
            unavailable["stage"] = "material"
            if "binary-subject" in material["unsupported"]:
                unavailable["stage"] = "binary-finding"
                return
            identity = _private_capture_material(material, capture_policy)
            unavailable["stage"] = "currentness"
            packet = material["packet"]
            if (packet["repository"] != observed["repository"]
                    or packet["rangeScope"]["commits"] != sorted(hist.commit_ids)):
                return
            again, _ = _capture_review_repository(capture_policy, root, deadline)
            current = capture_policy.read_policy_snapshot(capture_policy.resolve_trusted_origin(), root)
            if (again != observed or not cap.qualified_policy(current)
                    or current.snapshot_id != before.snapshot_id or not cap._selection_current(sel, deadline)):
                return
            scope = _private_history_binding(capture_policy, observed, sel.remote, sel.source, sel.destination,
                sel.tip, sel.destination_oid, sel.destination_endpoint_sha256, current.snapshot_id)
            scope.update(coverageSha256=cov.coverage_digest, commitSetSha256=hist.commit_set,
                         objectSetSha256=hist.object_set, subjectSetSha256=hist.subject_set, pathSetSha256=hist.path_set)
            candidate = {"schema": "orche.private-history-capture.v1", "publicationAuthority": False,
                         "requestId": cap.nonce, "scope": scope, "settlement": "complete",
                         "readerExitCode": reader.returncode, "material": identity}
            unavailable["stage"] = "witness"
            if deadline.remaining() <= 0:
                return
            if durable_custody:
                unavailable["stage"] = "original-custody"
                if (namespace["write_private_capture_custody"](cap.workspace, root, candidate, material)
                        and deadline.remaining() > 0):
                    witness = candidate
            elif namespace["write_private_capture_witness"](cap.workspace, root, candidate):
                witness = candidate

        material = capture_history_review(remote, destination, source_revision=source,
                                          _capture_witness=receive_capture)
        if witness is None:
            return unavailable
        return {"status": "prepared", "publicationAuthority": False, "material": material, "witness": witness}
    except (Exception, KeyboardInterrupt):
        return unavailable


def read_private_history_capture(workspace, checkout, source_oid, destination_oid, request_id, material, *,
                                 remote, destination, source, durable_custody=False, _recover=None):
    """Reconcile independently supplied material or an explicit durable original.

    Only the recovery owner can receive the original into an empty custody.
    Re-observe the actual configured recipient/ref, not the old caller's claim.
    No history traversal, capture, policy mutation or publication authority.
    """
    unavailable = {"status": "unavailable", "publicationAuthority": False}
    recovering = _recover is not None
    if (type(durable_custody) is not bool or (material is None) != recovering
            or (recovering and (not durable_custody or type(_recover) is not PrivateReviewCustody
                                or _recover.material is not None))):
        return unavailable
    try:
        commission = _private_capture_commission(workspace, checkout, source_oid, destination_oid,
                                                  request_id, remote, destination, source)
        if commission is None:
            return unavailable
        root, cap, namespace, policy, snapshot = commission
        identity = None if recovering else _private_capture_material(material, policy)
        deadline = _new_scan_budget(_SCAN_DEADLINE_SECONDS)
        object_format = _detect_git_object_format(_remaining_seconds(deadline))
        if (_resolve_commit(source, _remaining_seconds(deadline), object_format=object_format) != source_oid
                or (not recovering and material["packet"]["repository"] != cap.repository["repository"])):
            return unavailable

        async def receiver():
            endpoint = await _unique_push_destination(remote, deadline=_loop_scan_deadline(deadline))
            if isinstance(endpoint, Refusal):
                return None
            actual = await _remote_destination_oid(endpoint, destination,
                deadline=_loop_scan_deadline(deadline), object_format=object_format)
            if actual != destination_oid:
                return None
            return hashlib.sha256(_native_json_bytes(endpoint)).hexdigest()

        endpoint_id = asyncio.run(receiver())
        if endpoint_id is None:
            return unavailable
        binding = _private_history_binding(policy, cap.repository, remote, source, destination,
                                           source_oid, destination_oid, endpoint_id, snapshot.snapshot_id)
        if durable_custody:
            retained = namespace["read_private_capture_custody"](cap.workspace, root, request_id, binding)
            if retained is None:
                return unavailable
            witness, original = retained["witness"], retained["material"]
            original_identity = _private_capture_material(original, policy)
            if recovering:
                material, identity = original, original_identity
            elif original_identity != identity or original != material:
                return unavailable
            if material["packet"]["repository"] != cap.repository["repository"]:
                return unavailable
        else:
            witness = namespace["read_private_capture_witness"](cap.workspace, root, request_id, binding)
        again, _ = _capture_review_repository(policy, root, deadline)
        current = policy.read_policy_snapshot(policy.resolve_trusted_origin(), root)
        if (witness is None or witness["material"] != identity or again != cap.repository
                or current.snapshot_id != snapshot.snapshot_id or not cap.qualified_policy(current)
                or _resolve_commit(source, _remaining_seconds(deadline), object_format=object_format) != source_oid
                or _resolve_commit("HEAD", _remaining_seconds(deadline), object_format=object_format) != source_oid):
            return unavailable
        if recovering:
            _recover.material = material
        return {"status": "identity-matched", "publicationAuthority": False, "witness": witness}
    except (Exception, KeyboardInterrupt):
        return unavailable


@dataclass
class PrivateReviewCustody:
    """One caller-owned in-memory case. Never print or export its contents."""
    material: dict | None = field(default=None, repr=False)


def recover_private_history_custody(workspace, checkout, source_oid, destination_oid, request_id, *,
                                    remote, destination, source):
    """Recover only an independently retained exact original through the existing owner."""
    custody = PrivateReviewCustody()
    result = read_private_history_capture(
        workspace, checkout, source_oid, destination_oid, request_id, None,
        remote=remote, destination=destination, source=source, durable_custody=True, _recover=custody,
    )
    return custody if result["status"] == "identity-matched" else None


def preview_private_history_review(workspace, checkout, source_oid, destination_oid, request_id, *,
                                   remote, destination, source, custody, receive, durable_custody=False):
    """Root-only in-process handoff. No CLI input, model selection, grant or push.

    The trusted owner retains the original material and supplies a callable
    returning the actual (review bytes, receiving reference, artifact reference).
    Reuse the same custody on recovery; never recapture a failed reconciliation.
    """
    unavailable = {"status": "unavailable", "publicationAuthority": False, "stage": "commission"}
    if (type(custody) is not PrivateReviewCustody or not callable(receive)
            or type(durable_custody) is not bool):
        return unavailable
    args = workspace, checkout, source_oid, destination_oid, request_id
    refs = dict(remote=remote, destination=destination, source=source)
    if durable_custody:
        refs["durable_custody"] = True
    try:
        if custody.material is None:
            prepared = prepare_private_history_capture(*args, **refs)
            if prepared["status"] != "prepared":
                return prepared
            # The caller keeps the packet even if the very first receiver
            # observation fails or the review is interrupted before returning.
            custody.material = prepared["material"]
        material = custody.material
        unavailable["stage"] = "before-review"
        original = read_private_history_capture(*args, material, **refs)
        if original["status"] != "identity-matched":
            return unavailable
        unavailable["stage"] = "review"
        review, receiving, artifact = receive(material)
        if type(review) is not bytes:
            return unavailable
        unavailable["stage"] = "after-review"
        if read_private_history_capture(*args, material, **refs) != original:
            return unavailable
        unavailable["stage"] = "preview"
        policy = _load_review_policy_module()
        # The existing receiver validates exact keys, packet binding, unique
        # IDs and membership. Require full coverage here, not on partial reviews.
        packet = material["packet"]
        decisions = json.loads(review.decode("utf-8"))["decisions"]
        if type(decisions) is not list or len(decisions) != len(packet["occurrences"]):
            return unavailable
        result = policy.finalize_received_review(
            policy.resolve_trusted_origin(), packet, review, receiving_reference=receiving,
            review_artifact_reference=artifact, apply=False,
        )
        if (result["kind"] != "preview" or result["effect"] != "not-applied"
                or result["resourcesSettled"] is not True):
            return unavailable
        return {"status": "preview", "effect": "not-applied", "publicationAuthority": False,
                "occurrences": len(decisions), "rejected": sum(d["verdict"] == "reject" for d in decisions)}
    except (Exception, KeyboardInterrupt):
        return unavailable


class _PrivateHistoryReceipt:
    """Run-local mapping only for public sample rows still held by this normal scan."""

    @staticmethod
    def qualified_policy(read):
        return (read.snapshot["status"] == "captured" and all(i["code"] == "POLICY-REVOKED" for i in read.issues)) or (
            read.snapshot["status"] == "absent" and read.issues == ({"decision_id": None, "code": "POLICY-ABSENT"},)
        )

    @classmethod
    def begin(cls, request, repo):
        try:
            workspace, checkout, source, destination, nonce = request
            workspace, checkout = Path(workspace), Path(checkout)
            if (not workspace.is_absolute() or not checkout.is_absolute()
                    or not checkout.samefile(repo) or not workspace.is_dir()
                    or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", source)
                    or len(destination) != len(source) or not re.fullmatch(r"[0-9a-f]+", destination)
                    or not re.fullmatch(r"[0-9a-f]{32}", nonce)):
                return None
            deadline = _new_scan_budget(_SCAN_DEADLINE_SECONDS)
            before, _ = _capture_review_repository(_load_review_policy_module(), repo, deadline)
            if before["status"] != "captured" or _resolve_commit(
                "HEAD", _remaining_seconds(deadline), object_format=_detect_git_object_format(_remaining_seconds(deadline))
            ) != source:
                return None
            obj = cls()
            obj.workspace, obj.source, obj.destination, obj.nonce = workspace, source, destination, nonce
            obj.repository, obj.rows = before, {}
            return obj
        except Exception:
            return None  # Optional preflight has not started the mandatory scanner budget.

    def matches(self, selection):
        return (selection.tip == self.source and selection.destination_oid == self.destination
                and selection.destination_endpoint_sha256 is not None)

    def observe(self, retained, blob_oid, path):
        # Only ids of rows already strongly retained by the ordinary returned sample;
        # never retain location strings, detector details, raw bytes or extra findings.
        path_digest = hashlib.sha256(path).hexdigest()
        for row in retained:
            if row.subject_kind == "history-blob" and row.failure_id == "PS-FINDING-CONTENT":
                group = ("file-name" if row.detector_class.startswith("filename-") else
                         "machine-path" if row.detector_class == "machine-path" else "content-marker")
                self.rows[id(row)] = (blob_oid, path_digest, group)

    def finish(self, outcome, evaluation, repo, deadline):
        try:
            sel, hist, cov, child = outcome.selection, outcome.history, outcome.coverage, outcome.reap_certificate
            if (outcome.mode != "range" or outcome.kind != "findings" or outcome.refusal is not None
                    or not 0 < len(outcome.findings) < _MAX_FINDINGS or sel is None or not self.matches(sel)
                    or hist is None or not isinstance(cov, CoverageProof) or child is None
                    or not child.complete or deadline.remaining() <= 0
                    or len(self.rows) != len(outcome.findings) or any(id(r) not in self.rows for r in outcome.findings)
                    or not (cov.expected_count == cov.scanned_count == cov.acquired_count
                            == cov.requested_count == len(hist.commit_ids) == len(sel.expected_oids))
                    or not cov.expected_count or hist.commit_ids != sel.expected_oids):
                return
            observed, _ = _capture_review_repository(evaluation.policy, repo, deadline)
            current = evaluation.policy.read_policy_snapshot(evaluation.policy.resolve_trusted_origin(), repo)
            if (observed != self.repository or current.snapshot_id != evaluation.read.snapshot_id
                    or not self.qualified_policy(current) or not self._selection_current(sel, deadline)):
                return
            scope = _private_history_binding(evaluation.policy, observed, sel.remote, sel.source, sel.destination,
                sel.tip, sel.destination_oid, sel.destination_endpoint_sha256, current.snapshot_id)
            scope.update(coverageSha256=cov.coverage_digest, commitSetSha256=hist.commit_set,
                         objectSetSha256=hist.object_set, subjectSetSha256=hist.subject_set, pathSetSha256=hist.path_set)
            receipt = {"schema": "orche.private-reviewed-history.v1", "publicationAuthority": False,
                       "requestId": self.nonce, "scope": scope, "settlement": "complete",
                       "readerExitCode": child.returncode,
                       "rows": [{"blobOid": oid, "pathSha256": path, "class": group, "decision": "unresolved"}
                                for oid, path, group in sorted(set(self.rows.values()))]}
            if deadline.remaining() > 0 and _save_private_history_receipt(receipt, self.workspace, repo):
                return receipt  # Only for a qualified private caller; ordinary main never displays it.
            return None  # Effect unknown: independently reconcile the exact request, never infer from filename.
        except Exception:
            # Optional delivery has no effect on the already-emitted ordinary verdict.
            return

    @staticmethod
    def _selection_current(sel, deadline):
        if any(_resolve_commit(ref, _remaining_seconds(deadline), object_format=sel.object_format) != sel.tip
               for ref in dict.fromkeys(("HEAD", sel.source))):
            return False
        async def destination_current():
            until = _loop_scan_deadline(deadline)
            endpoint = await _unique_push_destination(sel.remote, deadline=until)
            if isinstance(endpoint, Refusal) or hashlib.sha256(_native_json_bytes(endpoint)).hexdigest() != sel.destination_endpoint_sha256:
                return False
            return (await _remote_destination_oid(endpoint, sel.destination, deadline=until,
                                                  object_format=sel.object_format)) == sel.destination_oid
        return asyncio.run(destination_current())


def _emit_history_diagnostics(repo_root, remote, destination, source_revision, find_machine_paths) -> int:
    """Report only redacted locations from an identity- and coverage-checked range."""
    deadline = _new_scan_budget(_SCAN_DEADLINE_SECONDS, warn=True)
    policy = _load_review_policy_module()
    observed, _ = _capture_review_repository(policy, repo_root, deadline)

    def unqualified() -> int:
        return _emit_outcome(ScanOutcome(
            "refusal", "range", refusal=_refusal("PS-MSG-COVERAGE", "history-diagnostics"),
        ))

    if observed["status"] != "captured":
        return unqualified()
    outcome = _scan_range(
        remote, destination, find_machine_paths, source_revision=source_revision,
        work_budget=deadline, diagnostic_objects=True,
    )
    if outcome.kind == "refusal":
        return _emit_outcome(outcome)
    selection, history = outcome.selection, outcome.history
    again, _ = _capture_review_repository(policy, repo_root, deadline)
    if (again != observed or outcome.kind not in ("clean", "findings")
            or selection is None or selection.destination_endpoint_sha256 is None
            or history is None or outcome.coverage is None):
        return unqualified()

    commits = set(history.commit_ids)
    rows = []
    for finding in outcome.findings:
        if finding.subject_kind != "commit-message":
            continue
        if finding.locator not in commits:
            return unqualified()
        rows.append({
            "commitOid": finding.locator,
            "field": "message",
            "line": finding.line,
            "class": finding.detector_class,
        })

    scope = {
        "repositorySha256": policy.repository_digest(observed["repository"]),
        "sourceOid": selection.tip,
        "destinationOid": selection.destination_oid,
        "destinationEndpointSha256": selection.destination_endpoint_sha256,
        "commitSetSha256": history.commit_set,
    }
    # The invocation supplies the names. Bind them without echoing configured
    # names, endpoints, filesystem paths or arbitrary message text to stdout.
    scope["selectionSha256"] = hashlib.sha256(
        b"history-diagnostics-selection-v1\0" + policy.C({
            **scope,
            "remote": selection.remote,
            "destination": selection.destination,
            "source": selection.source,
        })
    ).hexdigest()
    report = json.dumps({
        "schemaVersion": 1,
        "status": outcome.kind,
        "publicationAuthority": False,
        "scope": scope,
        "reportComplete": len(outcome.findings) < _MAX_FINDINGS,
        "reportLimit": _MAX_FINDINGS,
        "commitMessages": rows,
        "reviewPolicy": "not-applied",
        "historyFileFindingUnit": "path-and-blob",
        "receiverObjectAttribution": {
            "objectFormat": selection.object_format.name,
            "rangeBasis": "git-ref-reachability",
            "externalApiVisibility": "not-checked",
        },
        "unattributedHistoryMachinePathFindingsShown": sum(
            row.failure_id == "PS-FINDING-CONTENT" and row.detector_class == "machine-path"
            and row.subject_kind == "history-blob" and row.history_object is None
            for row in outcome.findings
        ),
        "historyMachinePathObjects": [
            {"blobOid": row.history_object[0], "pathSha256": row.history_object[1],
             "line": row.line, "class": row.detector_class}
            for row in outcome.findings if row.history_object is not None
        ],
        "otherFindingsShown": len(outcome.findings) - len(rows),
        "otherFindingClassesShown": dict(sorted(Counter(
            finding.detector_class for finding in outcome.findings
            if finding.subject_kind != "commit-message"
        ).items())),
    }, ensure_ascii=True, sort_keys=True)
    if deadline.remaining() <= 0:
        return _emit_outcome(ScanOutcome(
            "refusal", "range", refusal=_refusal("PS-MSG-READ-TIMEOUT", "deadline"),
        ))
    print(report)
    return int(outcome.kind == "findings")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.legacy_path and (args.path or args.range or args.native_push):
        _parser().error("unexpected extra path argument")
    if args.range_source is not None and not args.range:
        _parser().error("--range-source requires --range")
    if args.history_diagnostics and (not args.range or "__injected_native_push__" in globals()):
        _parser().error("--history-diagnostics requires a standalone --range invocation")
    if args.private_history_receipt is not None and (
        not args.range or not args.range_source or args.history_diagnostics or args.native_push
        or args.path or args.legacy_path or any(key.startswith("__injected_") for key in globals())
    ):
        _parser().error("--private-history-receipt requires a standalone range and an explicit source")
    script = Path(__file__).resolve()
    try:
        # Explicit file scans need no repository observation or Git operation.
        if not (args.path or args.legacy_path):
            repo_root = _repo_root()
            os.chdir(repo_root)
        find_machine_paths = _path_finder(script)
        diagnostic = (_PrivateHistoryReceipt.begin(args.private_history_receipt, repo_root)
                      if args.private_history_receipt is not None else None)
        work_budget = _new_scan_budget(
            _SCAN_DEADLINE_SECONDS,
            warn=bool(args.range) and not callable(globals().get("__injected_verified_completion__")),
        )
        if args.native_push:
            deadline = work_budget
            evaluation, exchanges = _prepare_review_evaluation(repo_root, deadline)
            payload = globals().get("__injected_native_push__")
            outcome = _scan_native_push(payload, find_machine_paths,
                                       review_evaluation=evaluation if evaluation.read.usable_records else None,
                                       scan_timeout=_remaining_seconds(deadline),
                                       receiver_scope=globals().get("__injected_receiver_scope__"),
                                       receipt_coverage=True,
                                       work_budget=work_budget)

            def recheck_native() -> bool:
                request = _native_push_request(payload)
                if isinstance(request, Refusal):
                    return False
                observed, _exchange = _capture_review_repository(evaluation.policy, repo_root, deadline)
                return observed == request.repository_observation

            outcome = _finalize_review_evaluation(outcome, evaluation, repo_root, deadline,
                                                  recheck_native, exchanges)
            return _emit_outcome(outcome, work_budget=work_budget)
        if args.range:
            remote, dst = args.range
            if args.history_diagnostics:
                return _emit_history_diagnostics(
                    repo_root, remote, dst, args.range_source, find_machine_paths,
                )
            review_deadline = work_budget
            review_evaluation, exchanges = _prepare_review_evaluation(repo_root, review_deadline)
            if diagnostic is not None and (not diagnostic.qualified_policy(review_evaluation.read)
                    or (review_evaluation.repository is not None
                        and diagnostic.repository != review_evaluation.repository_observation)):
                diagnostic = None
            outcome = _scan_range(
                remote,
                dst,
                find_machine_paths,
                source_revision=args.range_source,
                review_evaluation=review_evaluation if review_evaluation.read.usable_records else None,
                scan_timeout=_remaining_seconds(review_deadline),
                receipt_coverage=globals().get("__injected_native_push__") is not None,
                work_budget=work_budget,
                **({"private_receipt": diagnostic} if diagnostic is not None else {}),
            )

            def recheck_range() -> bool:
                selection = outcome.selection
                if selection is None:
                    return False
                return _confirm_tip(selection.tip, lambda timeout=None: _resolve_commit(
                    selection.source, timeout, object_format=selection.object_format,
                ), _remaining_seconds(review_deadline)) is None

            final = _finalize_review_evaluation(
                outcome, review_evaluation, repo_root, review_deadline, recheck_range, exchanges,
            )
            code = _emit_outcome(final, work_budget=work_budget)
            if diagnostic is not None and code == 1 and final.kind == "findings":
                try:
                    diagnostic.finish(final, review_evaluation, repo_root, review_deadline)
                except KeyboardInterrupt:
                    pass  # Interrupting optional delivery cannot replace the already-emitted verdict.
            return code
        elif args.path or args.legacy_path:
            mode = "path"
            paths, blobs = _path_files(args.path or args.legacy_path)
            machine_path_lines_by_path = None
            review_evaluation = None
            review_bindings = None
        else:
            mode = "tracked"
            review_bindings = {}
            paths, blobs, machine_path_lines_by_path = _tracked_files(review_bindings=review_bindings)
            review_deadline = time.monotonic() + _SCAN_DEADLINE_SECONDS
            need_repository = any(
                not _is_binary(blobs[path]) and _content_hits(
                    blobs[path].decode("utf-8", "replace"), path, find_machine_paths,
                    machine_path_lines=machine_path_lines_by_path[path], max_findings=1,
                ) for path in paths
            )
            review_evaluation, exchanges = _prepare_review_evaluation(
                repo_root, review_deadline, need_repository=need_repository,
            )
        outcome = _scan_content_blobs(
            mode,
            paths,
            blobs,
            find_machine_paths,
            machine_path_lines_by_path=machine_path_lines_by_path,
            review_evaluation=(review_evaluation if review_evaluation is not None and review_evaluation.read.usable_records else None),
            review_bindings=review_bindings,
        )
        if review_evaluation is not None:
            def recheck_staged() -> bool:
                current_bindings = {}
                current_paths, current_blobs, current_lines = _tracked_files(review_bindings=current_bindings)
                return (current_paths == paths and current_bindings == review_bindings
                        and current_blobs == blobs and current_lines == machine_path_lines_by_path)

            outcome = _finalize_review_evaluation(
                outcome, review_evaluation, repo_root, review_deadline, recheck_staged, exchanges,
            )
        return _emit_outcome(outcome)
    except KeyboardInterrupt:
        print(
            "publication-safety: refusing id=PS-INPUT-REFUSAL "
            "phase=input reason=cancelled",
            file=sys.stderr,
        )
        return 2
    except RuntimeError as exc:
        review_reason = _review_failure_reason(exc)
        if review_reason is not None:
            print(
                "publication-safety: refusing id=PS-INPUT-REFUSAL "
                f"phase=input reason={review_reason}", file=sys.stderr,
            )
        elif exc.args == ("not inside a git repository",):
            print(
                "publication-safety: refusing id=PS-INPUT-REFUSAL "
                "phase=input reason=not inside a git repository",
                file=sys.stderr,
            )
        else:
            print(
                "publication-safety: refusing id=PS-INPUT-REFUSAL "
                "phase=input reason=unexpected",
                file=sys.stderr,
            )
        return 2
    except Exception:
        print(
            "publication-safety: refusing id=PS-INPUT-REFUSAL "
            "phase=input reason=unexpected",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

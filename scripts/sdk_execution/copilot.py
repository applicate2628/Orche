"""Fresh prompt-only Copilot evidence through the official Python SDK.

Source: microsoft/copilot-sdk, 3ce61458503b6b27ebd1f674a980f4d9596d9b22,
python/copilot/{client,session,_mode}.py. Source evidence is not installed/native
qualification. Explicit spawned stdio uses a preprovisioned runtime, never a
managed download. SDK cleanup is not OS process-tree settlement. The structural
Executor and fixed contained-worker factory share this protocol implementation;
canonical receiving relies on the separate creator-owned worker observation.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import math
import re
from dataclasses import InitVar, asdict, dataclass, field
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any, Callable, Mapping
from uuid import UUID

from ._async import drain_owned
from .contracts import CancelReceipt, ExecutionRequest, ExecutionResult, Observation, json_text, strict_json, task_schema, validate_task, review_schema, validate_review
from .receiving import scan_execution_output
from .coordination import CoordinationInferenceRequest, CoordinationInferenceResult, intent_schema, validate_intent


class CopilotError(ValueError):
    """Closed diagnostic vocabulary; never export raw SDK exceptions."""


COPILOT_START_EFFECT = "copilot_start"
_BYOK_PROVIDER = "orche-byok"
_BYOK_SDK_VERSION = "2.0.1"
_COPILOT_SDK_DISTRIBUTION = "microsoft-copilot-sdk"
_COPILOT_LEGACY_DISTRIBUTION = "github-copilot-sdk"


def _worker_import_scope_has_no_copilot_candidates(owner) -> bool:
    """A negative diagnosis requires a readable, bounded name inventory."""
    import os
    import stat
    import sys
    import sysconfig
    from importlib.machinery import all_suffixes

    if not 0 < len(sys.path) <= 64:
        return False
    snapshot = tuple(sys.path)
    if any(type(entry) is not str for entry in snapshot):
        return False
    roots = tuple(Path(entry) for entry in dict.fromkeys(snapshot))
    if (any(not root.is_absolute() or ".." in root.parts for root in roots)
            or any(Path(sysconfig.get_path(name)) not in roots for name in ("purelib", "platlib"))):
        return False
    if os.name == "nt":
        import ctypes

        drives = tuple(dict.fromkeys(root.drive.upper() for root in roots))
        if any(re.fullmatch(r"[A-Z]:", drive) is None for drive in drives):
            return False
        drive_type = ctypes.WinDLL("kernel32", use_last_error=True).GetDriveTypeW
        drive_type.argtypes, drive_type.restype = [ctypes.c_wchar_p], ctypes.c_uint
        # A mapped drive may hide names even in an otherwise readable listing.
        if any(drive_type(drive + "\\") != 3 for drive in drives):  # DRIVE_FIXED
            return False
    standard_zip = Path(sys.base_prefix) / f"python{sys.version_info.major}{sys.version_info.minor}.zip"
    module_names = {"copilot", *(f"copilot{suffix.casefold()}" for suffix in all_suffixes())}
    distributions = (_COPILOT_SDK_DISTRIBUTION, _COPILOT_LEGACY_DISTRIBUTION)

    def possibly_copilot(name: str) -> bool:
        name = name.casefold()
        if name in module_names:
            return True
        stem, _, suffix = name.rpartition(".")
        if suffix not in {"dist-info", "egg-info"}:
            return False
        normalized = re.sub(r"[-_.]+", "-", stem)
        return any(normalized == dist or normalized.startswith(f"{dist}-") for dist in distributions)

    def ordinary_directory(path: Path) -> bool:
        metadata = path.lstat()
        return stat.S_ISDIR(metadata.st_mode) and not owner._metadata_is_reparse(metadata)

    scanned = set()
    remaining_entries = 4_096
    for root in roots:
        # Unlike lexists and the stock finders, direct lstat cannot turn a
        # denied ancestor into an empty lookup.
        if not all(ordinary_directory(parent) for parent in reversed(root.parents)):
            return False
        try:
            if not ordinary_directory(root):
                return False
            readable = root
        except FileNotFoundError:
            # CPython can advertise this one path even when no archive exists.
            if root != standard_zip:
                return False
            readable = root.parent
        if str(readable) not in scanned:
            with os.scandir(readable) as entries:
                for entry in entries:
                    # Neither an incomplete inventory nor a visible candidate
                    # with unreadable metadata proves that the SDK is absent.
                    remaining_entries -= 1
                    if remaining_entries <= 0 or possibly_copilot(entry.name):
                        return False
            scanned.add(str(readable))
    return tuple(sys.path) == snapshot


def require_supported_byok_sdk(*, report_missing: bool = False) -> None:
    """Qualify the exact distribution and import owner without importing the SDK."""
    from importlib.metadata import PackageNotFoundError, distribution
    from importlib.util import find_spec
    import provider_prompt as owner

    def has_legacy_distribution() -> bool:
        try:
            distribution(_COPILOT_LEGACY_DISTRIBUTION)
        except PackageNotFoundError:
            return False
        return True

    try:
        selected = distribution(_COPILOT_SDK_DISTRIBUTION)
    except PackageNotFoundError:
        missing = False
        if report_missing:
            try:
                missing = (
                    not has_legacy_distribution() and find_spec("copilot") is None
                    and _worker_import_scope_has_no_copilot_candidates(owner)
                )
            except Exception:
                # A discovery error cannot establish absence.
                pass
        raise CopilotError(
            "copilot_sdk_missing" if missing else "copilot_byok_sdk_version_unqualified"
        ) from None
    if selected.version != _BYOK_SDK_VERSION:
        raise CopilotError("copilot_byok_sdk_version_unqualified")
    if has_legacy_distribution():
        raise CopilotError("copilot_byok_sdk_import_owner_unqualified")
    try:
        entries = [path for path in (selected.files or ())
                   if path.as_posix() == "copilot/__init__.py"]
        if len(entries) != 1:
            raise ValueError
        expected = Path(selected.locate_file(entries[0])).absolute()
        owner.validate_no_reparse_components(expected)
        spec = find_spec("copilot")
        if (spec is None or spec.origin is None or not expected.is_file()
                or Path(spec.origin).absolute() != expected
                or tuple(Path(path).absolute() for path in spec.submodule_search_locations or ())
                   != (expected.parent,)):
            raise ValueError
    except (OSError, ValueError, TypeError):
        raise CopilotError("copilot_byok_sdk_import_owner_unqualified") from None


def _load_sdk():
    from copilot import CopilotClient, RuntimeConnection, AgentMessageSource
    from copilot.rpc import PermissionDecisionReject, PermissionDecisionApproveOnce
    from copilot.tools import Tool, ToolResult
    return SimpleNamespace(CopilotClient=CopilotClient, RuntimeConnection=RuntimeConnection,
        AgentMessageSource=AgentMessageSource, PermissionDecisionReject=PermissionDecisionReject,
        PermissionDecisionApproveOnce=PermissionDecisionApproveOnce, Tool=Tool, ToolResult=ToolResult)


@dataclass(frozen=True, slots=True)
class CopilotRuntimeSelection:
    """Nonsecret SDK transport and Host bounds; not vendor account evidence."""
    executable: str
    executable_sha256: str
    base_directory: str
    auth_mode: str
    instructions: str
    work_item: str
    ledger_max_events: int | None
    ledger_max_bytes: int | None
    job_memory_limit_bytes: int
    timeout_seconds: float
    cleanup_timeout_seconds: float
    expected_launch_sha256: str | None = None
    byok_base_url: str | None = None

    def __post_init__(self):
        for key in ("executable", "base_directory", "work_item"):
            value = getattr(self,key)
            if type(value) is not str or not Path(value).is_absolute():
                raise CopilotError("explicit_absolute_runtime_paths_required")
        for key in ("executable_sha256", "expected_launch_sha256"):
            value = getattr(self,key)
            if value is None and key == "expected_launch_sha256": continue
            if type(value) is not str or re.fullmatch(r"[0-9a-f]{64}",value) is None:
                raise CopilotError("explicit_runtime_digest_required")
        budgets = (self.job_memory_limit_bytes,)
        if self.ledger_max_events is not None or self.ledger_max_bytes is not None:
            budgets += (self.ledger_max_events,self.ledger_max_bytes)
        if any(type(v) is not int or v <= 0 for v in budgets):
            raise CopilotError("explicit_positive_resource_budget_required")
        for value in (self.timeout_seconds,self.cleanup_timeout_seconds):
            if type(value) not in (int,float) or not math.isfinite(value) or value <= 0:
                raise CopilotError("copilot_explicit_deadline_required")
        import provider_prompt as owner
        if self.auth_mode == owner.COPILOT_BYOK_AUTH_MODE:
            owner._validate_copilot_byok_endpoint(self.byok_base_url)
        elif self.auth_mode != "copilot-explicit-token" or self.byok_base_url is not None:
            raise CopilotError("copilot_explicit_auth_required")
        if type(self.instructions) is not str or not self.instructions.strip():
            raise CopilotError("missing_governance_instructions")
        owner._bounded_strict_utf8_snapshot(self.instructions.encode("utf-8"), "instructions")

    def to_dict(self):
        value = asdict(self)
        if self.byok_base_url is None:
            del value["byok_base_url"]  # Preserve legacy wire bytes and receipt hashes.
        return value

    @classmethod
    def from_dict(cls,value):
        required = set(cls.__dataclass_fields__) - {"byok_base_url"}
        if (type(value) is not dict or set(value) not in (required, required | {"byok_base_url"})
                or ("byok_base_url" in value and value["byok_base_url"] is None)):
            raise CopilotError("invalid_runtime_selection_fields")
        return cls(**value)


def _copilot_auth_snapshot(mode: str, environment: Mapping[str, str]):
    """Private auth comparison only; never a vendor identity or exported digest."""
    import provider_prompt as owner

    return (mode, environment.get(owner.COPILOT_BYOK_ENDPOINT_ENV),
            tuple(environment.get(key) for key in owner.PROVIDER_AUTH_SECRET_ENV_KEYS_V1[mode]))


def _profile_revision(value: object) -> bool:
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value) is not None


@dataclass(frozen=True, slots=True, repr=False)
class CopilotHostProfileRecord:
    """Host-resolved profile selection; this object does not grant execution."""

    account_binding: str
    revision: str
    selection: CopilotRuntimeSelection
    source_environment: InitVar[dict[str, str]]
    request_sha256: str | None = field(default=None, kw_only=True)
    _source: Mapping[str, str] = field(init=False, repr=False, compare=False)

    def __post_init__(self, source_environment):
        if (type(self.account_binding) is not str or not self.account_binding.strip()
                or not _profile_revision(self.revision)
                or (self.request_sha256 is not None and type(self.request_sha256) is not str)
                or type(self.selection) is not CopilotRuntimeSelection
                or type(source_environment) is not dict
                or any(type(k) is not str or type(v) is not str for k, v in source_environment.items())):
            raise CopilotError("copilot_host_profile_record_invalid")
        object.__setattr__(self, "_source", MappingProxyType(dict(source_environment)))


def _selected_profile_environment(request, selection, expected_revision, resolve_profile):
    from .runtime import prepare_environment, request_sha256

    try:
        record = resolve_profile(request.account_binding)
    except Exception:
        raise CopilotError("copilot_host_profile_resolution_refused") from None
    if inspect.iscoroutine(record):
        record.close()
    if (type(record) is not CopilotHostProfileRecord or record.account_binding != request.account_binding
            or record.revision != expected_revision or record.selection != selection
            or (record.request_sha256 is not None and record.request_sha256 != request_sha256(request, selection))):
        raise CopilotError("copilot_host_profile_binding_mismatch")
    try:
        environment, _ = prepare_environment(selection, dict(record._source))
    except (OSError, ValueError, TypeError):
        raise CopilotError("copilot_host_profile_environment_refused") from None
    return environment


@dataclass(frozen=True, slots=True, repr=False)
class PreparedCopilotHostProfile:
    """Private handoff for one admitted request, not a launcher or credential registry."""

    request_id: str
    selection: CopilotRuntimeSelection
    authority: Any
    _request: ExecutionRequest
    _request_sha256: str
    _revision: str
    _resolve_profile: Callable[[str], CopilotHostProfileRecord]
    _environment: Mapping[str, str]

    def assert_current(self, request: ExecutionRequest, effect: str) -> None:
        from .runtime import _require_authority, request_sha256

        if (type(request) is not ExecutionRequest or request != self._request
                or request_sha256(request, self.selection) != self._request_sha256):
            raise CopilotError("copilot_host_profile_binding_mismatch")
        resolved = self.authority.resolve(self.request_id)
        if type(resolved) is not ExecutionRequest or resolved != request:
            raise CopilotError("copilot_host_profile_request_changed")
        _require_authority(self.authority.assert_current, request, effect)
        current = _selected_profile_environment(request, self.selection, self._revision, self._resolve_profile)
        # Compare only the effective child environment; the Host revision is
        # not a content digest and unowned inputs have already been filtered.
        if current != self._environment:
            raise CopilotError("copilot_host_profile_changed")

    def _source_environment_for(self, request: ExecutionRequest, selection: CopilotRuntimeSelection) -> dict[str, str]:
        """Hand private input directly to the owner of the existing runtime launch."""
        if type(selection) is not CopilotRuntimeSelection or selection != self.selection:
            raise CopilotError("copilot_host_profile_binding_mismatch")
        self.assert_current(request, "sdk_prepare")
        return dict(self._environment)


def prepare_copilot_host_profile(
    request_id: str,
    selection: CopilotRuntimeSelection,
    *,
    authority: Any,
    resolve_profile: Callable[[str], CopilotHostProfileRecord],
    expected_revision: str,
) -> PreparedCopilotHostProfile:
    """Bind a profile already authorized by the Host, never discover/select credentials."""
    from .runtime import _require_authority, _require_request_authority, request_sha256, validate_admitted_request

    _require_request_authority(request_id, authority)
    request = authority.resolve(request_id)
    if inspect.iscoroutine(request):
        request.close()
    if (type(request) is not ExecutionRequest or request.provider != "copilot"
            or type(selection) is not CopilotRuntimeSelection or selection.expected_launch_sha256 is not None
            or not _profile_revision(expected_revision) or not callable(resolve_profile)
            or any(inspect.iscoroutinefunction(callback) or inspect.isasyncgenfunction(callback)
                   for callback in (resolve_profile, getattr(resolve_profile, "__call__", None)))):
        raise CopilotError("copilot_host_profile_binding_mismatch")
    validate_admitted_request(request, selection)
    _require_authority(authority.assert_current, request, "sdk_prepare")
    environment = _selected_profile_environment(request, selection, expected_revision, resolve_profile)
    return PreparedCopilotHostProfile(request_id, selection, authority, request,
                                      request_sha256(request, selection), expected_revision,
                                      resolve_profile, MappingProxyType(environment))


FILE_TOOLS = {"orchestrarium_read":"Read", "orchestrarium_write":"Write", "orchestrarium_edit":"Edit"}


def validate_copilot_request(request):
    """Reuse the canonical role taxonomy, not a provider-specific profession list."""
    if type(request) is CoordinationInferenceRequest:
        if (request.provider != "copilot" or request.child_choice_json is None
                or request.role != "lead" or request.write_workspace is not None
                or request.tool_profile != "default" or request.result_kind != "review"):
            raise CopilotError("copilot_request_unsupported")
        return
    if (type(request) is not ExecutionRequest or request.provider != "copilot"
            or request.context_mode not in {"fresh", "continuation"}
            or (request.context_mode == "continuation" and (request.native_continuation is None
                or request.role != "consultant" or request.result_kind != "task" or request.write_workspace is not None))):
        raise CopilotError("copilot_request_unsupported")
    import provider_prompt as owner
    _roles, reviewers, workers, _unsupported = owner._external_role_taxonomy()
    if request.write_workspace is not None:
        if request.role not in workers or request.result_kind != "task" or request.tool_profile != "default":
            raise CopilotError("copilot_request_unsupported")
    elif (request.tool_profile != "prompt-only"
            or (request.result_kind == "task" and request.role != "consultant")
            or (request.result_kind == "review" and request.role not in reviewers)):
        raise CopilotError("copilot_request_unsupported")


class CopilotExecutor:
    """One fresh operation under a live Host permission/account/budget owner.

    The Host supplies selected credentials and environment, not an authorization
    boolean copied from the request. Token and environment never enter results.
    Missing runtime/SDK does not install, download or select an alternate route.
    """
    def __init__(self, *, runtime_path, base_directory, environment, github_token,
                 assert_current, output_context, timeout_seconds, cleanup_timeout_seconds, sdk=None, instructions="",
                 authorize_tool=None, worker_selection=None, byok_api_key=None, record=None):
        import provider_prompt as owner
        self._runtime = Path(runtime_path)
        self._base = Path(base_directory)
        if not self._runtime.is_absolute() or not self._runtime.is_file() or not self._runtime.stat().st_size:
            raise CopilotError("copilot_provisioned_runtime_required")
        if not self._base.is_absolute():
            raise CopilotError("copilot_explicit_base_directory_required")
        if type(environment) is not dict or any(type(k) is not str or type(v) is not str or not k or "\0" in k+v or "=" in k for k,v in environment.items()):
            raise CopilotError("copilot_explicit_environment_required")
        self._byok_endpoint = (worker_selection.byok_base_url
            if type(worker_selection) is CopilotRuntimeSelection else None)
        if self._byok_endpoint is None:
            if byok_api_key is not None or type(github_token) is not str or not github_token.strip():
                raise CopilotError("copilot_explicit_credential_required")
            credential = github_token
        else:
            if (github_token is not None or type(byok_api_key) is not str
                    or not re.fullmatch(r"[!-~]+", byok_api_key) or byok_api_key in self._byok_endpoint):
                raise CopilotError("copilot_explicit_credential_required")
            credential = byok_api_key
        if not callable(assert_current) or any(inspect.isasyncgenfunction(v) for v in (assert_current,getattr(assert_current,"__call__",None))):
            raise CopilotError("copilot_invalid_authority")
        if type(output_context) is not owner.ProviderOutputContext:
            raise CopilotError("copilot_output_context_required")
        output_context.__post_init__()
        for value in (timeout_seconds,cleanup_timeout_seconds):
            if type(value) not in (int,float) or not math.isfinite(value) or value <= 0:
                raise CopilotError("copilot_explicit_deadline_required")
        self._identity = self._runtime_identity()
        self._environment = dict(environment)
        self._environment["COPILOT_SKIP_CLI_DOWNLOAD"] = "1"
        for name in ("COPILOT_AUTH_MODE", owner.COPILOT_BYOK_ENDPOINT_ENV, owner.COPILOT_BYOK_KEY_ENV):
            self._environment.pop(name, None)
        if self._byok_endpoint is not None and "COPILOT_GITHUB_TOKEN" in self._environment:
            raise CopilotError("copilot_explicit_credential_required")
        self._credential = credential
        self._authority = assert_current
        if type(instructions) is not str: raise CopilotError("copilot_invalid_instructions")
        self._instructions = instructions
        self._authorize_tool = authorize_tool
        self._record = record
        self._worker_selection = worker_selection
        self._workspace_identity = None
        self._tool_calls = set()
        self._tools_closed = False
        self._cleanup_started = False
        self._tool_lock = asyncio.Lock()
        self._output = owner.ProviderOutputContext(tuple(dict.fromkeys((*output_context.needles,credential.encode("utf-8")))))
        self._timeout, self._cleanup_timeout = timeout_seconds, cleanup_timeout_seconds
        self._sdk = sdk
        self._observed_profile = None
        self._request = self._session = self._client = None
        self._cancel_requested = False
        self._abort_task = None
        self.execution_result = None
        self._event_count = self._output_bytes = 0
        self._event_error = None
        self._observations = []
        self._assistant_message_deliveries: set[tuple[UUID | str, str | None, str]] = set()
        self._published_observations = 0
        self._capture_error = None

    def _runtime_identity(self):
        stat = self._runtime.stat()
        return (str(self._runtime.resolve()),stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns)

    async def _current(self, request, effect):
        try:
            unchanged = self._runtime_identity() == self._identity
        except OSError:
            unchanged = False
        if not unchanged:
            raise CopilotError("copilot_runtime_changed")
        try:
            answer = self._authority(request,effect)
            if inspect.isawaitable(answer): answer = await answer
        except Exception:
            raise CopilotError("copilot_authority_denied") from None
        if answer is not None:
            if inspect.iscoroutine(answer): answer.close()
            raise CopilotError("copilot_invalid_authority_callback")
        try:
            unchanged = self._runtime_identity() == self._identity
        except OSError:
            unchanged = False
        if not unchanged: raise CopilotError("copilot_runtime_changed")

    async def _settle_sdk_cleanup(self, method):
        # Keep caller cancellation separate from a cleanup coroutine cancelling
        # itself. The shared drain preserves ownership; a cancelled SDK cleanup
        # is a failed cleanup outcome, not permission to abandon remaining owners.
        task = None
        try:
            task = asyncio.create_task(asyncio.wait_for(method(), self._cleanup_timeout))
            await drain_owned(task)
        except asyncio.CancelledError:
            if task is None or not task.cancelled():
                raise
            return False
        except Exception:
            return False
        return True

    async def _abort(self):
        if self._session is not None:
            return await self._settle_sdk_cleanup(self._session.abort)
        return True

    def _request_abort(self):
        if not self._cleanup_started and self._session is not None and self._abort_task is None:
            self._abort_task = asyncio.create_task(self._abort())

    def _scan_observations(self, observations):
        """Scan the bounded transport and its ordered text, including prior batches."""
        import provider_prompt as owner
        ordered = []
        assistant = []
        for value in observations:
            content = strict_json(value.payload_json, max_bytes=self._request.max_output_bytes)["content"]
            ordered.append(content)
            if value.kind == "copilot.assistant.message":
                assistant.append(content)
        failure = owner.provider_output_safety_scan_terminal(
            "copilot", self._output.needles,
            stdout=json_text({"observations": [value.to_dict() for value in observations]}).encode("utf-8"),
            stderr="".join(ordered).encode("utf-8"))
        if failure is not None or not assistant or len(assistant) == len(ordered):
            return failure
        # Host status observations are not part of the assistant text stream.
        return owner.provider_output_safety_scan_terminal(
            "copilot", self._output.needles, stdout=b"", stderr="".join(assistant).encode("utf-8"))

    async def _publish_observations(self):
        """Retain an acquired batch before cleanup, preserving whole-output scanning.

        Scan cumulative ordered content so a credential split across fragments
        or cleanup batches is refused even without a later complete message.
        The existing bounded list remains the only buffer; failed writes are
        never retried and final result authority remains a separate check.
        """
        if (self._record is None or self._capture_error
                or self._published_observations == len(self._observations)):
            return
        observations = tuple(self._observations)
        failure_kind = "copilot_evidence_scan_failed"
        try:
            failure = self._scan_observations(observations)
            if failure is not None:
                self._capture_error = failure
                return
            failure_kind = "copilot_evidence_sink_failed"
            for observation in observations[self._published_observations:]:
                await self._record(observation)
                self._published_observations += 1
        except asyncio.CancelledError:
            self._capture_error = "copilot_evidence_sink_cancelled"
        except Exception:
            self._capture_error = failure_kind
        finally:
            if self._capture_error:
                self._event_error = self._event_error or "copilot_evidence_persistence_failed"

    def _prepare_observation(self, payload, kind):
        used = sum(len(item.payload_json.encode()) for item in self._observations)
        if len(self._observations) < self._request.max_events and used + len(payload.encode()) <= self._request.max_output_bytes:
            return Observation(len(self._observations),kind,payload)
        self._event_error = self._event_error or "copilot_capture_limit"
        self._request_abort()
        return None

    def _retain_content(self, content, kind):
        if not isinstance(content, str) or not content:
            return False
        observation = self._prepare_observation(json_text({"content": content}), kind)
        if observation is None:
            return False
        self._observations.append(observation)
        return True

    @staticmethod
    def _assistant_message_delivery_key(event, content):
        """Match an already captured top-level message on a second delivery."""
        data = getattr(event, "data", None)
        if getattr(event, "agent_id", None) or getattr(data, "parent_tool_call_id", None):
            return None
        event_id, turn_id = getattr(event, "id", None), getattr(data, "turn_id", None)
        if not isinstance(event_id, (UUID, str)) or not 0 < len(str(event_id)) <= 4096:
            return None
        if turn_id is not None and (not isinstance(turn_id, str) or len(turn_id) > 4096):
            return None
        return event_id, turn_id, content

    def _event(self, event):
        self._event_count += 1
        kind = getattr(event,"type",None)
        kind = getattr(kind,"value",kind)
        data = getattr(event,"data",None)
        content = getattr(data,"content",None)
        delta = getattr(data,"delta_content",None)
        for text in (content,delta):
            if isinstance(text,str): self._output_bytes += len(text.encode("utf-8"))
        if self._event_count > self._request.max_events or self._output_bytes > self._request.max_output_bytes:
            self._event_error = "copilot_capture_limit"
        elif kind == "session.error":
            self._event_error = "copilot_session_failed"
        elif isinstance(kind,str) and kind.startswith("tool.execution"):
            if self._request.write_workspace is None or (getattr(data,"tool_name",None) is not None and data.tool_name not in FILE_TOOLS):
                self._event_error = "copilot_unexpected_tool"
        if not self._event_error and kind in {"assistant.message","assistant.message_delta"}:
            text = content or delta
            if self._retain_content(text, "copilot.assistant.message") and kind == "assistant.message":
                delivery = self._assistant_message_delivery_key(event, text)
                if delivery is not None:
                    self._assistant_message_deliveries.add(delivery)
        if self._event_error: self._request_abort()

    async def _profile(self, request, effect):
        await self._current(request,effect)
        if self._cancel_requested: raise asyncio.CancelledError()
        profile = await self._session.rpc.model.get_current(timeout=self._timeout)
        model = getattr(profile, "model_id", None)
        if self._byok_endpoint is not None:
            if getattr(profile, "provider_id", None) != _BYOK_PROVIDER:
                raise CopilotError("copilot_byok_provider_mismatch")
            # The model RPC reports providerId separately from modelId. Both
            # the provider-local ID and its exact SDK selection ID name the
            # same one registered model only after binding the provider.
            allowed_models = (request.model, self._sdk_model(request))
        else:
            allowed_models = (request.model,)
        if model not in allowed_models or getattr(profile, "reasoning_effort", None) != request.effort:
            raise CopilotError("copilot_profile_mismatch")
        # Keep the existing ledger model identity, not the local registry qualifier.
        self._observed_profile = (request.model,profile.reasoning_effort)

    def _sdk_model(self, request):
        return f"{_BYOK_PROVIDER}/{request.model}" if self._byok_endpoint is not None else request.model

    async def _authorize_file(self,name,arguments):
        from .runtime import authorize_workspace_file_tool
        if self._tools_closed or self._event_error or name not in FILE_TOOLS or type(arguments) is not dict:
            raise CopilotError("copilot_invalid_file_tool")
        arguments = dict(arguments)
        fields={"Read":{"file_path"},"Write":{"file_path","content"},"Edit":{"file_path","old_string","new_string"}}[FILE_TOOLS[name]]
        if set(arguments)!=fields or any(type(value) is not str for value in arguments.values()):
            raise CopilotError("copilot_invalid_file_arguments")
        if len(json_text(arguments).encode("utf-8")) > self._request.max_output_bytes:
            raise CopilotError("copilot_capture_limit")
        await self._current(self._request,"tool")
        if self._cancel_requested or self._tools_closed or self._event_error: raise CopilotError("copilot_cancelled")
        answer=self._authorize_tool(self._request,FILE_TOOLS[name],dict(arguments))
        if inspect.isawaitable(answer): answer=await answer
        if answer is not None: raise CopilotError("copilot_invalid_tool_authority")
        if self._cancel_requested or self._tools_closed or self._event_error: raise CopilotError("copilot_cancelled")
        authorize_workspace_file_tool(self._request,self._worker_selection,FILE_TOOLS[name],arguments,
            expected_identity=self._workspace_identity)

    def _file_tools(self,sdk):
        definitions=[]
        for name,operation in FILE_TOOLS.items():
            keys={"Read":["file_path"],"Write":["file_path","content"],"Edit":["file_path","old_string","new_string"]}[operation]
            async def handler(invocation,selected=name):
                async with self._tool_lock:
                    return await self._file_effect(sdk,selected,invocation)
            definitions.append(sdk.Tool(name=name,description="Scoped Host " + operation + " of one UTF-8 file",
                handler=handler,parameters={"type":"object","additionalProperties":False,
                    "required":keys,"properties":{key:{"type":"string"} for key in keys}},
                skip_permission=False,overrides_built_in_tool=False,idempotent=False))
        return {"available_tools":list(FILE_TOOLS),"definitions":definitions}

    async def _file_effect(self,sdk,name,invocation):
        import provider_prompt as owner
        effect_started=False
        try:
            if (invocation.tool_name != name or invocation.session_id != self._session.session_id
                    or getattr(invocation,"agent_id",None) or not invocation.tool_call_id
                    or invocation.tool_call_id in self._tool_calls):
                raise CopilotError("copilot_invalid_tool_invocation")
            self._tool_calls.add(invocation.tool_call_id)
            self._event_count += 1
            if self._event_count > self._request.max_events:
                self._event_error="copilot_capture_limit"
                self._request_abort()
                raise CopilotError("copilot_capture_limit")
            if type(invocation.arguments) is not dict: raise CopilotError("copilot_invalid_file_arguments")
            arguments=dict(invocation.arguments)
            await self._authorize_file(name,arguments)
            target=Path(arguments["file_path"])
            operation=FILE_TOOLS[name]
            limit=self._request.max_output_bytes
            text=""
            if operation in {"Read","Edit"}:
                with target.open("rb") as stream: raw=stream.read(limit+1)
                if len(raw)>limit: raise CopilotError("copilot_capture_limit")
                text=raw.decode("utf-8",errors="strict")
            if operation == "Read":
                if owner.credential_scan_terminal(self._output.needles,stdout=text.encode("utf-8"),stderr=b""):
                    raise CopilotError("copilot_file_credential_refused")
                result_text=text
            else:
                content=arguments["content"] if operation=="Write" else None
                if operation=="Edit":
                    old=arguments["old_string"]
                    if not old or text.count(old)!=1: raise CopilotError("copilot_edit_match_required")
                    content=text.replace(old,arguments["new_string"],1)
                encoded=content.encode("utf-8")
                if len(encoded)>limit: raise CopilotError("copilot_capture_limit")
                result_text="File effect completed."

            # Check both capture budgets before effects; commit the reply and
            # observation only on success. There is no await before the append.
            output_bytes = self._output_bytes + len(result_text.encode("utf-8"))
            if output_bytes > limit:
                self._event_error="copilot_capture_limit"
                self._request_abort()
                raise CopilotError("copilot_capture_limit")
            # The invocation ID, not the status text, distinguishes an admitted effect.
            completion = json_text({"tool":name,"status":"completed"})
            observation = self._prepare_observation(json_text({"content":completion}),"copilot.host_tool")
            if self._event_error or observation is None:
                raise CopilotError(self._event_error or "copilot_capture_limit")
            result = sdk.ToolResult(text_result_for_llm=result_text,result_type="success")

            if operation != "Read":
                # Recheck current scope immediately before I/O, not OS-atomic confinement.
                from .runtime import authorize_workspace_file_tool
                authorize_workspace_file_tool(self._request,self._worker_selection,operation,arguments,
                    expected_identity=self._workspace_identity)
                if self._cancel_requested or self._tools_closed or self._event_error: raise CopilotError("copilot_cancelled")
                effect_started=True
                target.parent.mkdir(parents=True,exist_ok=True)
                authorize_workspace_file_tool(self._request,self._worker_selection,operation,arguments,
                    expected_identity=self._workspace_identity)
                with target.open("wb") as stream: stream.write(encoded)
            self._output_bytes = output_bytes
            self._observations.append(observation)
            return result
        except Exception:
            if effect_started:
                self._event_error="copilot_file_effect_may_be_partial"
                self._request_abort()
            status="effect_may_be_partial" if effect_started else "effect_not_started"
            self._retain_content(json_text({"tool":name,"status":status}),"copilot.host_tool")
            return sdk.ToolResult(text_result_for_llm=status,result_type="failure",error="copilot_file_effect_failed")

    async def execute(self, request):
        validate_copilot_request(request)
        if self._byok_endpoint is not None and request.native_continuation is not None:
            raise CopilotError("copilot_byok_continuation_unqualified")
        if self._request is not None:
            raise CopilotError("operation_already_consumed")
        if request.write_workspace is not None:
            from .runtime import validate_worker_custody
            if not callable(self._authorize_tool) or type(self._worker_selection) is not CopilotRuntimeSelection:
                raise CopilotError("copilot_worker_authority_required")
            self._workspace_identity = validate_worker_custody(request,self._worker_selection)
        self._request = request
        await self._current(request,COPILOT_START_EFFECT)
        sdk_logger = logging.getLogger("copilot.client") if self._byok_endpoint is not None else None
        prior_disabled = sdk_logger.disabled if sdk_logger is not None else None
        if sdk_logger is not None:
            sdk_logger.disabled = True  # SDK exception logs may include RPC fields.
        try:
            task = asyncio.create_task(self._execute(request))
            try:
                return await asyncio.shield(task)
            except asyncio.CancelledError:
                await self.cancel(request.run_id)
                return await drain_owned(task)
        finally:
            if sdk_logger is not None:
                sdk_logger.disabled = prior_disabled

    async def cancel(self, run_id):
        if self._request is None or self._request.run_id != run_id:
            return CancelReceipt(run_id,False,False,error="unknown_execution")
        if self.execution_result is not None:
            return CancelReceipt(run_id,False,False,error="already_finished")
        self._cancel_requested = True
        self._request_abort()
        return CancelReceipt(run_id,True,False,error="copilot_cancellation_not_terminal_evidence")

    async def _native_tip(self, request, *, expected_turn=None, final_event=None):
        """Inspect actual chronological provider events, never caller turn labels."""
        await self._current(request, "copilot_session_history")
        if self._cancel_requested: raise asyncio.CancelledError()
        events = await self._session.get_events()
        if type(events) is not list:
            raise CopilotError("copilot_history_unavailable")
        # The official API returns lifetime history. Do not turn this request's
        # event-capture budget into a cumulative session lifetime limit. History
        # is inspected, not retained/exported as a new observation payload.
        tip = active = None
        final_seen = final_event is None
        for event in events:
            if getattr(event, "agent_id", None) or getattr(getattr(event, "data", None), "parent_tool_call_id", None): continue
            kind = getattr(event, "type", None)
            kind = getattr(kind, "value", kind)
            data = getattr(event, "data", None)
            if kind == "assistant.turn_end":
                turn = getattr(data, "turn_id", None)
                if not isinstance(turn, str) or not turn.strip():
                    raise CopilotError("copilot_turn_identity_unavailable")
                if active != turn:
                    raise CopilotError("copilot_native_tip_changed")
                tip, active = turn, None
            elif kind == "assistant.turn_start":
                turn = getattr(data, "turn_id", None)
                if not isinstance(turn, str) or not turn.strip() or active is not None:
                    raise CopilotError("copilot_native_tip_changed")
                tip, active = None, turn
            elif kind == "assistant.message":
                if getattr(data, "turn_id", None) != active or active is None:
                    raise CopilotError("copilot_native_tip_changed")
                tip = None
            elif kind in {"session.idle", "assistant.idle"} and getattr(data, "aborted", False):
                tip = None
            elif (isinstance(kind, str) and kind.startswith("assistant.") and kind not in {"assistant.usage", "assistant.idle"}) or kind in {
                          "user.message", "pending_messages.modified", "abort", "session.error",
                          "session.snapshot_rewind", "session.context_cleared"}:
                tip = None
            if final_event is not None and kind == "assistant.message":
                final_seen = (getattr(event, "id", None) is not None
                    and getattr(event, "id", None) == getattr(final_event, "id", None)
                    and getattr(data, "turn_id", None) == getattr(final_event.data, "turn_id", None)
                    and getattr(data, "content", None) == getattr(final_event.data, "content", None))
        wanted = expected_turn if final_event is None else getattr(final_event.data, "turn_id", None)
        if (not isinstance(wanted, str) or not wanted.strip() or tip != wanted or not final_seen):
            raise CopilotError("copilot_native_tip_changed")
        return tip

    async def _execute(self, request):
        evidence_result = None
        error = cleanup_error = None
        provider_status = None
        session_id = native_turn_id = None
        coordination = type(request) is CoordinationInferenceRequest
        unsubscribe = None
        closed = False
        try:
            async with asyncio.timeout(self._timeout):
                if self._cancel_requested: raise asyncio.CancelledError()
                sdk = self._sdk or _load_sdk()
                def deny(value,invocation):
                    self._event_error = "copilot_unexpected_permission_request"
                    self._request_abort()
                    return sdk.PermissionDecisionReject(feedback="Prompt-only operation has no tool authority")
                async def permission(value,invocation):
                    if request.write_workspace is not None:
                        try:
                            if (getattr(value,"kind",None) != "custom-tool"
                                    or getattr(value,"managed_approval_required",False)
                                    or invocation.get("managed_settings_enabled",False)
                                    or invocation.get("session_id") != self._session.session_id):
                                raise CopilotError("copilot_permission_denied")
                            await self._authorize_file(getattr(value,"tool_name",None),getattr(value,"args",None))
                            return sdk.PermissionDecisionApproveOnce()
                        except Exception:
                            return sdk.PermissionDecisionReject(feedback="File effect is not admitted")
                    self._event_error = "copilot_unexpected_permission_request"
                    self._request_abort()
                    return sdk.PermissionDecisionReject(feedback="Prompt-only operation has no tool authority")
                if self._cancel_requested: raise asyncio.CancelledError()
                await self._current(request,"copilot_client_create")
                if self._cancel_requested: raise asyncio.CancelledError()
                runtime = sdk.RuntimeConnection.for_spawned_stdio(path=str(self._runtime),env=dict(self._environment),
                    working_directory=request.cwd,base_directory=str(self._base))
                github = {"use_logged_in_user": False}
                client_options = {}
                if self._byok_endpoint is None:
                    github["token"] = self._credential
                else:
                    client_options["observability"] = {"log_level": "none"}
                self._client = sdk.CopilotClient(mode="empty",runtime=runtime,
                    github=github, **client_options)
                await self._client.start()
                if self._cancel_requested: raise asyncio.CancelledError()
                await self._current(request,"copilot_session_resume" if request.native_continuation is not None else "copilot_session_create")
                if self._cancel_requested: raise asyncio.CancelledError()
                options = dict(model=self._sdk_model(request),
                    working_directory=request.cwd,enable_config_discovery=False,
                    system_message={"mode":"append","content":self._instructions},
                    tools=self._file_tools(sdk) if request.write_workspace is not None else {"available_tools":[]},permissions={"on_request":permission if request.write_workspace is not None else deny},
                    inference={"reasoning_effort":request.effort},
                    instructions={"skip_custom_instructions":True,"on_demand_discovery":False,"directories":[]},
                    hooks={"enable_repository_hooks":False,"directories":[]},
                    skills={"enabled":False,"directories":[],"included_builtin_skills":[]},
                    mcp={"servers":{},"enable_apps":False},
                    execution={"autopilot":{"continuation_enabled":False}})
                if self._byok_endpoint is not None:
                    options["github"] = {"capi": {"enabled": False}, "telemetry_enabled": False}
                    options["inference"].update(
                        providers=[{"name": _BYOK_PROVIDER, "type": "openai", "wire_api": "responses",
                                    "base_url": self._byok_endpoint, "api_key": self._credential}],
                        default_provider=_BYOK_PROVIDER,
                        models=[{"id": request.model, "provider": _BYOK_PROVIDER}],
                    )
                if request.native_continuation is None:
                    self._session = await self._client.create_session(**options)
                else:
                    self._session = await self._client.resume_session(
                        request.native_continuation.native_thread_id,
                        continue_pending_work=False, allow_transcript_recovery=False, **options)
                session_id = getattr(self._session,"session_id",None)
                if not isinstance(session_id,str) or not session_id.strip() or len(session_id.encode()) > 4096:
                    raise CopilotError("copilot_session_identity_unavailable")
                if request.native_continuation is not None:
                    if session_id != request.native_continuation.native_thread_id:
                        raise CopilotError("copilot_session_identity_changed")
                    await self._native_tip(request, expected_turn=request.native_continuation.native_turn_id)
                unsubscribe = self._session.on(self._event)
                if self._cancel_requested: raise asyncio.CancelledError()
                await self._profile(request,"copilot_profile_before")
                if self._cancel_requested: raise asyncio.CancelledError()
                await self._current(request,"copilot_send")
                if self._cancel_requested: raise asyncio.CancelledError()
                event = await self._session.send_and_wait(request.prompt,
                    source=sdk.AgentMessageSource(request.coordinator_binding),
                    response_schema=(intent_schema if coordination else task_schema if request.result_kind == "task" else review_schema)(request),timeout=self._timeout)
                if event is None: raise CopilotError("copilot_terminal_unavailable")
                kind = getattr(event,"type",None)
                if getattr(kind,"value",kind) != "assistant.message": raise CopilotError("copilot_terminal_type_mismatch")
                if (getattr(event,"agent_id",None)
                        or getattr(getattr(event,"data",None),"parent_tool_call_id",None)):
                    raise CopilotError("copilot_child_output_not_terminal")
                content = getattr(getattr(event,"data",None),"content",None)
                if not isinstance(content,str) or not content.strip(): raise CopilotError("copilot_terminal_unavailable")
                if len(content.encode()) > request.max_output_bytes: raise CopilotError("copilot_capture_limit")
                # The wait can return a decoded copy of an already delivered event.
                # Keep any other bounded final text before validating the result.
                if self._assistant_message_delivery_key(event, content) not in self._assistant_message_deliveries:
                    self._retain_content(content, "copilot.assistant.message")
                if coordination:
                    evidence_result = validate_intent(content, request)
                else:
                    evidence_result = (validate_task if request.result_kind == "task" else validate_review)(
                        strict_json(content,max_bytes=request.max_output_bytes),request=request)
                if coordination or (request.result_kind == "task" and request.role == "consultant" and request.write_workspace is None):
                    native_turn_id = await self._native_tip(request, final_event=event)
                    if request.native_continuation is not None and native_turn_id == request.native_continuation.native_turn_id:
                        raise CopilotError("copilot_turn_not_new")
                provider_status = "completed"
                await self._profile(request,"copilot_profile_after")
        except asyncio.CancelledError:
            self._cancel_requested = True
            error = "copilot_cancelled"
        except TimeoutError:
            error = "copilot_deadline_exceeded"
        except CopilotError as exc:
            error = str(exc)
        except Exception:
            error = "copilot_sdk_failed"
        finally:
            self._tools_closed = True
            await self._publish_observations()
            try:
                if error or self._cancel_requested or self._event_error:
                    self._request_abort()
                # Once teardown starts, cancellation cannot create a new abort
                # task after its drain point or race it against disconnect/stop.
                self._cleanup_started = True
                if self._abort_task is not None and not await drain_owned(self._abort_task):
                    cleanup_error = "copilot_abort_failed"
                if unsubscribe is not None:
                    try: unsubscribe()
                    except Exception: cleanup_error = "copilot_unsubscribe_failed"
                for obj,method in ((self._session,"disconnect"),(self._client,"stop")):
                    if obj is not None:
                        if not await self._settle_sdk_cleanup(getattr(obj,method)):
                            cleanup_error = "copilot_cleanup_failed"
                closed = self._client is not None and cleanup_error is None
            finally:
                # Native cleanup may deliver a final event. Preserve its newly
                # acquired batch too, without replaying any earlier write.
                await self._publish_observations()
        error = error or self._event_error
        status = "interrupted" if self._cancel_requested else "completed" if evidence_result is not None and not error and not cleanup_error and not self._capture_error else "incomplete"
        metadata = None
        if self._observed_profile is not None:
            metadata = {"schemaVersion":1,"adapter":"microsoft-copilot-sdk",
                "model":self._observed_profile[0],"effort":self._observed_profile[1],
                "sandboxMode":"tool-restricted-workspace-write" if request.write_workspace is not None else "tool-restricted-read-only",
                "approvalPolicy":"deny_unadmitted" if request.write_workspace is not None else "deny_all",
                "accountBinding":request.account_binding}
        if metadata is not None and request.write_workspace is not None:
            import hashlib
            metadata["writeWorkspaceSha256"] = hashlib.sha256(request.write_workspace.encode("utf-8")).hexdigest()
        if metadata is not None and request.native_continuation is not None:
            metadata["continuationSourceSha256"] = request.native_continuation.source_sha256
        values = dict(provider_status=provider_status,
            sdk_execution_json=json_text(metadata) if metadata is not None else None,
            native_thread_id=session_id, native_turn_id=native_turn_id,
            observations=tuple(self._observations), execution_error=error,
            capture_error=self._capture_error, cleanup_error=cleanup_error, protocol_closed=closed)
        if coordination:
            result = CoordinationInferenceResult(request, status, intent_json=evidence_result, **values)
        else:
            result = ExecutionResult(request, status,
                task=evidence_result if request.result_kind == "task" else None,
                review=evidence_result if request.result_kind == "review" else None, **values)
        self.execution_result = result
        # Observations are retained privately on refusal, but never returned unscanned.
        import provider_prompt as owner
        evidence = json_text({"native_thread_id":result.native_thread_id, "native_turn_id":result.native_turn_id})
        failure = self._scan_observations(result.observations) or owner.provider_output_safety_scan_terminal("copilot",self._output.needles,
            stdout=evidence.encode("utf-8"),stderr=b"")
        if failure is not None: raise CopilotError(failure)
        scan_execution_output(result,self._output)
        await self._current(request,"copilot_result")
        return result


def create_copilot_adapter(request, sink, selection):
    """Fixed contained worker factory; no installation or credential fallback."""
    import os
    import provider_prompt as owner
    from .runtime import assert_current_launch, prepare_environment, validate_admitted_request
    if request.provider != "copilot" or type(selection) is not CopilotRuntimeSelection:
        raise CopilotError("copilot_request_unsupported")
    validate_admitted_request(request, selection)
    assert_current_launch(request, selection, "worker_factory")
    environment, output_context = prepare_environment(selection, dict(os.environ))
    if selection.byok_base_url is not None:
        require_supported_byok_sdk()
        # This fixed, one-operation worker passes the key through the session
        # RPC only, even if the SDK builds runtime env on top of os.environ.
        os.environ.pop(owner.COPILOT_BYOK_KEY_ENV, None)

    async def current(value, effect):
        if value != request: raise CopilotError("worker_request_binding_mismatch")
        assert_current_launch(value, selection, effect)
        await sink.authorize(value,effect)

    async def tool(value,name,arguments):
        if value != request: raise CopilotError("worker_request_binding_mismatch")
        assert_current_launch(value,selection,"tool")
        await sink.authorize(value,"tool",{"kind":"tool","name":name,"arguments":arguments})

    return CopilotExecutor(runtime_path=selection.executable,
        base_directory=selection.base_directory, environment=environment,
        github_token=environment.get("COPILOT_GITHUB_TOKEN"),
        byok_api_key=environment.get(owner.COPILOT_BYOK_KEY_ENV), assert_current=current,
        output_context=output_context, timeout_seconds=selection.timeout_seconds,
        cleanup_timeout_seconds=selection.cleanup_timeout_seconds,
        instructions=selection.instructions,authorize_tool=tool,worker_selection=selection,
        record=sink.record)

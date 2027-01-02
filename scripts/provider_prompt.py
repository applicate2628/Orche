#!/usr/bin/env python3
"""Shared Python owner for file-based provider prompt transports."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import re
import subprocess
import secrets
import shutil
import stat
import sys
import tempfile
import threading
import time
import tomllib
import types
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from process_supervision.codex_stages import CodexStages
    from sdk_execution.dispatch import CopilotSdkInstallRequired

try:
    from process_supervision.process_runner import (
        CapturePolicyV1,
        FAILURE_IDS as PROCESS_FAILURE_IDS,
        CodexStageProfileV1,
        EnvironmentRowV1,
        ExecutableBindingV1,
        KimiWindowsProfileV1,
        ProcessDialogueV1,
        ProcessRequestV1,
        ProcessResultV1,
        ProcessRunnerV1,
        ProcessSupervisionError,
        PreparedNativeWindowsLaunchV1,
        SettlePolicyV1,
        WindowsParserContractV1,
        accept_windows_parser_contract,
        is_current_python_image,
        resolve_executable_identity,
        write_all_bytes,
    )
except ModuleNotFoundError:
    from scripts.process_supervision.process_runner import (
        CapturePolicyV1,
        FAILURE_IDS as PROCESS_FAILURE_IDS,
        CodexStageProfileV1,
        EnvironmentRowV1,
        ExecutableBindingV1,
        KimiWindowsProfileV1,
        ProcessDialogueV1,
        ProcessRequestV1,
        ProcessResultV1,
        ProcessRunnerV1,
        ProcessSupervisionError,
        PreparedNativeWindowsLaunchV1,
        SettlePolicyV1,
        WindowsParserContractV1,
        accept_windows_parser_contract,
        is_current_python_image,
        resolve_executable_identity,
        write_all_bytes,
    )

EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})
ERROR_MARKER = re.compile(
    r"^([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(\.[0-9]+)?Z? )?(ERROR|FATAL|API Error)"
    r"(: | [A-Za-z0-9_]+(::[A-Za-z0-9_]+)*: )"
)
KIMI_TERMINAL_VERDICTS = ("PASS", "REVISE", "BLOCKED")
KIMI_GATE_PREFIX = "GATE: "
_KIMI_TERMINAL_PATTERN = "|".join(re.escape(verdict) for verdict in KIMI_TERMINAL_VERDICTS)
KIMI_RENDERED_GATE = re.compile(
    rf"^(?:\u2022 |  )?{re.escape(KIMI_GATE_PREFIX)}({_KIMI_TERMINAL_PATTERN})$"
)
KIMI_AGENT_TERMINAL_INSTRUCTION = (
    "Your final nonblank line must be exactly one of: "
    + ", ".join(KIMI_GATE_PREFIX + verdict for verdict in KIMI_TERMINAL_VERDICTS)
    + ". Do not emit any other gate-like line.\n"
).encode("utf-8")
KIMI_GATE_LIKE = re.compile(r"^[ \t]*GATE[ \t]*:")
KIMI_ACP_PROTOCOL_VERSION = 1
KIMI_ACP_LINE_MAX_BYTES = 1024 * 1024
# This and CAPTURE_MAX_BYTES_HARD bound the linear terminal credential scan.
KIMI_CREDENTIAL_NEEDLE_MAX_COUNT = 256
KIMI_ACP_CONTROL_UPDATES = frozenset(
    {
        "available_commands_update",
        "config_option_update",
        "current_mode_update",
        "session_info_update",
        "usage_update",
    }
)
KIMI_ACP_PERMISSION_KINDS = {
    "reject": "reject_once",
    "approve_once": "allow_once",
    "approve_always": "allow_always",
}
KIMI_ACP_TOOL_STATUSES = frozenset(
    {"pending", "in_progress", "completed", "failed"}
)
INVALID_SLUG = re.compile(r'[\\/:\*\?"<>\|\x00]')
RESULT_MAX_BYTES_DEFAULT = 1024 * 1024
RESULT_MAX_BYTES_HARD = 16 * 1024 * 1024
CAPTURE_MAX_BYTES_DEFAULT = 16 * 1024 * 1024
CAPTURE_MAX_BYTES_HARD = 256 * 1024 * 1024
RESULT_PREFIX = "ORCHESTRARIUM_PROVIDER_RESULT_V2="
SDK_RESULT_PREFIX = "ORCHESTRARIUM_PROVIDER_RESULT_V3="
EXTERNAL_PROVIDER_NAMES = frozenset({"codex", "claude", "kimi", "copilot"})
POLICY_BOUND_EXTERNAL_PROVIDERS = frozenset({"kimi", "grok"})
_EXTERNAL_DISPATCH_DECISION_FIELDS = frozenset(
    {
        "schemaVersion",
        "status",
        "stableId",
        "provider",
        "taskClass",
        "role",
        "requiredModelTier",
        "requiredEffort",
        "mutationClass",
        "nativeEffort",
        "effortMappingLoss",
        "finalAuthorizingRole",
        "executionAuthorized",
        "independentVerification",
        "fallback",
    }
)
KIMI_WINDOWS_PROFILE_V1 = KimiWindowsProfileV1
KIMI_READINESS_MAX_BYTES = 64 * 1024
KIMI_REQUIRED_HELP_FLAGS = ("acp",)
SETTINGS_SNAPSHOT_MAX_BYTES = 1024 * 1024
CLEANUP_ISSUE_LIMIT = 32
CLEANUP_ISSUE_TOKEN_MAX = 64
COPILOT_BYOK_AUTH_MODE = "copilot-byok-openai"
COPILOT_BYOK_ENDPOINT_ENV = "COPILOT_BYOK_BASE_URL"
COPILOT_BYOK_KEY_ENV = "COPILOT_BYOK_API_KEY"
PROVIDER_AUTH_SECRET_ENV_KEYS_V1 = {
    "copilot-explicit-token": ("COPILOT_GITHUB_TOKEN",),
    COPILOT_BYOK_AUTH_MODE: (COPILOT_BYOK_KEY_ENV,),
    "codex-api-key": ("OPENAI_API_KEY",),
    "codex-auth-file": (),
    "claude-bedrock": (
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_SECURITY_TOKEN",
        "AWS_BEARER_TOKEN_BEDROCK",
        "AWS_CONTAINER_AUTHORIZATION_TOKEN",
    ),
    "claude-vertex": (
        "GOOGLE_API_KEY",
        "GOOGLE_OAUTH_ACCESS_TOKEN",
        "CLOUDSDK_AUTH_ACCESS_TOKEN",
    ),
    "claude-direct": ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"),
}
AUTH_OUTPUT_SCAN_ENVIRONMENT_EXACT = "environment-exact"
AUTH_OUTPUT_SCAN_CREDENTIAL_FILE_UNSCANNABLE = "credential-file-unscannable"
AUTH_OUTPUT_SCAN_OPAQUE_PROVIDER_SESSION = "opaque-provider-session"
_NONSECRET_CHILD_ENV_NAMES = (
    "COMSPEC", "SystemRoot", "SYSTEMROOT", "WINDIR", "PATH", "PATHEXT",
    "TEMP", "TMP", "TMPDIR", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
    "HOME", "LANG", "LC_ALL",
)
PROVIDER_AUTH_CONTROL_ENV_KEYS_V1 = types.MappingProxyType(
    {
        "claude-bedrock": types.MappingProxyType(
            {
                "selector": "CLAUDE_CODE_USE_BEDROCK",
                "scalar": ("AWS_PROFILE", "AWS_REGION", "AWS_ROLE_ARN"),
                "file": (
                    "AWS_CONFIG_FILE",
                    "AWS_SHARED_CREDENTIALS_FILE",
                    "AWS_WEB_IDENTITY_TOKEN_FILE",
                ),
                "directory": (),
            }
        ),
        "claude-vertex": types.MappingProxyType(
            {
                "selector": "CLAUDE_CODE_USE_VERTEX",
                "scalar": (
                    "CLOUD_ML_REGION",
                    "ANTHROPIC_VERTEX_PROJECT_ID",
                    "GCLOUD_PROJECT",
                    "GOOGLE_CLOUD_PROJECT",
                ),
                "file": ("GOOGLE_APPLICATION_CREDENTIALS",),
                "directory": ("CLOUDSDK_CONFIG",),
            }
        ),
        "claude-direct": types.MappingProxyType(
            {"selector": None, "scalar": (), "file": (), "directory": ()}
        ),
    }
)
PROMPT_SNAPSHOT_MAX_BYTES = 16 * 1024 * 1024
EXTERNAL_GOVERNANCE_CAPSULE_NAME = "external-prompt-governance.md"
# Derived from the canonical marked projection; validated without importing this module.
EXTERNAL_GOVERNANCE_CAPSULE_SHA256 = (
    "8abf9fd116a371bab8f88c299aa00701bebf34c67180a0357eea11644b9642f8"
)
EXTERNAL_GOVERNANCE_BEGIN = b"ORCHESTRARIUM_EXTERNAL_GOVERNANCE_V1\n"
EXTERNAL_GOVERNANCE_END = b"END_ORCHESTRARIUM_EXTERNAL_GOVERNANCE_V1\n\n"
EXTERNAL_UNAVAILABLE_IDS = {
    "grok": "E_GROK_CONTAINMENT_UNAVAILABLE",
}
E_EXTERNAL_PROVIDER_REPOSITORY_EXECUTABLE = "E_EXTERNAL_PROVIDER_REPOSITORY_EXECUTABLE"
KIMI_CHILD_NONZERO_CATEGORIES = frozenset(
    {"rate_limit", "auth", "vendor", "invocation", "unknown"}
)
EXTERNAL_ROLE_TAXONOMY_NAME = "external-role-taxonomy.v1.json"
EXTERNAL_ROLE_TAXONOMY_MAX_BYTES = 64 * 1024
EXTERNAL_ROLE_TAXONOMY_SHA256 = "469ad1b8bf93b56f0323456413961ca7e01dd9a1890a66d766e564bc03d489b8"
LAUNCH_FLAGS_MAX_COUNT = 64
LAUNCH_FLAGS_MAX_TOKEN_BYTES = 2048
LAUNCH_FLAGS_MAX_TOTAL_BYTES = 16 * 1024
AGENT_RUN_MAX_LINE_CHARS = 128 * 1024
KIMI_INVOCATION_MAX_RECORDS = 4096
_MODEL_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$", re.ASCII)
_CLAUDE_TOOL_LIST = re.compile(
    r"^[A-Za-z][A-Za-z0-9_*:-]*(?:,[A-Za-z][A-Za-z0-9_*:-]*)*$",
    re.ASCII,
)
_CODEX_SANDBOXES = frozenset({"read-only", "workspace-write", "danger-full-access"})
_CLAUDE_IO_FORMATS = frozenset({"text", "json", "stream-json"})
_CLAUDE_PERMISSION_MODES = frozenset(
    {"default", "acceptEdits", "plan", "dontAsk", "bypassPermissions"}
)


@dataclass
class Control:
    topic: str | None = None
    prompt_file: Path | None = None
    stdin_snapshot: bytes | None = field(default=None, kw_only=True, repr=False)
    codex_stages: CodexStages | None = field(default=None, kw_only=True, repr=False)
    terminal_receipt: Path | None = None
    sdk_review_binding: Path | None = None
    sdk_task_binding: Path | None = field(default=None, kw_only=True)
    ledger: str | None = None
    ledger_role: str | None = None
    ledger_role_explicit: bool = False
    ledger_lane: str | None = None
    ledger_artifact: str | None = None
    ledger_closes: list[str] = field(default_factory=list)
    ledger_max_events: int | None = None
    ledger_max_bytes: int | None = None
    resolved_ledger_budget: object | None = None
    timeout_secs: float = 3600.0
    result_max_bytes: int = RESULT_MAX_BYTES_DEFAULT
    capture_max_bytes: int = CAPTURE_MAX_BYTES_DEFAULT
    task_class: str | None = None
    role: str | None = None
    live_root: Path | None = None
    kimi_capabilities_file: Path | None = None
    kimi_capabilities: "KimiCapabilitySelectionV1" = field(
        default_factory=lambda: KimiCapabilitySelectionV1()
    )
    kimi_effort: str = "high"
    user_approved_launch: bool = False
    astra_task_authorization: dict | None = None
    provider_flags: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class KimiNameValueV1:
    name: str
    value: str

    def wire(self) -> dict[str, str]:
        return {"name": self.name, "value": self.value}


def _merge_credential_needles(*groups: tuple[bytes, ...]) -> tuple[bytes, ...]:
    return tuple(dict.fromkeys(needle for group in groups for needle in group))


def _kimi_mcp_credential_needles(
    selection: "KimiCapabilitySelectionV1",
) -> tuple[bytes, ...]:
    """Protect selected values by default, retaining known public controls."""
    from urllib.parse import unquote, unquote_plus, urlsplit

    needles: dict[bytes, None] = {}
    public_env_names = {"path", "lang", "timeout"}
    public_header_names = {"accept-language", "x-region", "x-timeout"}
    public_argument_options = {
        ("endpoint",), ("flag",), ("mode",), ("port",),
    }

    def add(value: str) -> None:
        if not value:
            return
        try:
            encoded = value.encode("utf-8", errors="strict")
        except UnicodeEncodeError as exc:
            raise ValueError("E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE") from exc
        if b"\x00" in encoded:
            raise ValueError("E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE")
        if encoded in needles:
            return
        if len(needles) >= KIMI_CREDENTIAL_NEEDLE_MAX_COUNT:
            raise ValueError("E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE")
        needles[encoded] = None

    def add_url_credentials(value: str) -> None:
        # A public endpoint is not itself a credential. Protect its credential
        # components, including their encoded and decoded representations.
        url = urlsplit(value)
        for component in (url.username, url.password):
            if component:
                add(component)
                add(unquote(component, errors="strict"))
        for component in url.path.split("/"):
            if not component:
                continue
            decoded = unquote(component, errors="strict")
            if decoded.casefold() in {"mcp", "sse"}:
                continue
            add(component)
            add(decoded)
        if url.fragment:
            add(url.fragment)
            add(unquote(url.fragment, errors="strict"))
        for field in url.query.split("&"):
            _name, separator, component = field.partition("=")
            component = component if separator else field
            add(component)
            add(unquote_plus(component, errors="strict"))

    def split_option(argument: str) -> tuple[str | None, str | None]:
        if not argument.startswith(("-", "/")):
            return None, None
        prefix_length = len(argument) - len(argument.lstrip("-/"))
        if prefix_length == len(argument):
            return argument, None
        delimiters = [
            position
            for position in (argument.find("=", prefix_length), argument.find(":", prefix_length))
            if position >= 0
        ]
        if not delimiters:
            return argument, None
        boundary = min(delimiters)
        return argument[:boundary], argument[boundary + 1 :]

    def option_words(option: str) -> tuple[str, ...]:
        body = option.lstrip("-/")
        body = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", body)
        return tuple(re.findall(r"[a-z0-9]+", body.casefold()))

    def is_option_argument(argument: str) -> bool:
        option, _value = split_option(argument)
        if option is None:
            return False
        if option.startswith("/") and "/" in option[1:]:
            return False
        return bool(option.lstrip("-/"))

    def add_argument_credential(value: str) -> None:
        add(value)
        decoded = unquote_plus(value, errors="strict")
        add(decoded)
        if "://" in value:
            add_url_credentials(value)
        scheme, separator, payload = decoded.partition(" ")
        if scheme.casefold() in {"bearer", "basic"} and separator:
            add(payload.strip())

    def add_header_value(name: str, value: str) -> None:
        normalized = tuple(re.findall(r"[a-z0-9]+", name.casefold()))
        if name.strip().casefold() in public_header_names:
            return
        add_argument_credential(value.strip())
        if normalized in {("authorization",), ("proxy", "authorization")}:
            scheme, separator, payload = value.strip().partition(" ")
            if scheme.casefold() in {"bearer", "basic"} and separator:
                add(payload.strip())
        elif normalized == ("cookie",):
            for item in value.split(";"):
                _name, separator, payload = item.partition("=")
                if separator:
                    add(payload.strip())

    def add_header_argument(value: str) -> None:
        name, separator, payload = value.partition(":")
        if not separator:
            add_argument_credential(value)
            return
        add_header_value(name.strip(), payload)

    def add_env_value(name: str, value: str) -> None:
        if name.strip().casefold() in public_env_names:
            return
        add_argument_credential(value.strip())

    def add_env_argument(value: str) -> None:
        name, separator, payload = value.partition("=")
        if not separator:
            add_argument_credential(value)
            return
        add_env_value(name, payload)

    for server in selection.mcp_servers:
        arguments = server.args
        positional_only = False
        index = 0
        while index < len(arguments):
            argument = arguments[index]
            if positional_only:
                add_argument_credential(argument)
                index += 1
                continue
            if argument == "--":
                positional_only = True
                index += 1
                continue

            option, inline_value = split_option(argument)
            if option is not None and option.startswith("/") and "/" in option[1:]:
                option, inline_value = None, None
            words = option_words(option) if option else ()

            carrier = None
            if (
                words == ("h",)
                or (
                    any(word in {"header", "headers"} for word in words)
                    and "file" not in words
                )
            ):
                carrier = add_header_argument
            elif (
                words == ("e",)
                or (
                    any(word in {"env", "environment"} for word in words)
                    and "file" not in words
                )
            ):
                carrier = add_env_argument

            if carrier is not None:
                if inline_value is not None:
                    carrier(inline_value)
                elif index + 1 < len(arguments) and not is_option_argument(arguments[index + 1]):
                    carrier(arguments[index + 1])
                    index += 1
                index += 1
                continue

            if words in public_argument_options:
                if inline_value is not None:
                    if words == ("endpoint",):
                        add_url_credentials(inline_value)
                elif index + 1 < len(arguments) and not is_option_argument(arguments[index + 1]):
                    if words == ("endpoint",):
                        add_url_credentials(arguments[index + 1])
                    index += 1
                index += 1
                continue

            if inline_value is not None:
                add_argument_credential(inline_value)
            elif option is None:
                name, separator, value = argument.partition("=")
                if separator and re.fullmatch(
                    r"[A-Za-z_][A-Za-z0-9_]*", name, re.ASCII
                ):
                    add_env_value(name, value)
                else:
                    add_argument_credential(argument)
            else:
                next_index = index + 1
                if next_index < len(arguments):
                    next_argument = arguments[next_index]
                    if next_argument != "--":
                        add_argument_credential(next_argument)
                        if not is_option_argument(next_argument):
                            index = next_index
            index += 1

        # Preserve the existing public controls; all other names default private.
        for entry in server.env:
            add_env_value(entry.name, entry.value)
        for entry in server.headers:
            add_header_value(entry.name, entry.value)
        if server.url:
            add_url_credentials(server.url)
    return tuple(needles)


@dataclass(frozen=True)
class KimiMcpServerV1:
    name: str
    transport: str | None = None
    command: str | None = None
    args: tuple[str, ...] = ()
    env: tuple[KimiNameValueV1, ...] = ()
    url: str | None = None
    headers: tuple[KimiNameValueV1, ...] = ()

    def wire(self) -> dict[str, object]:
        if self.transport is None:
            return {
                "name": self.name,
                "command": self.command,
                "args": list(self.args),
                "env": [entry.wire() for entry in self.env],
            }
        return {
            "name": self.name,
            "type": self.transport,
            "url": self.url,
            "headers": [entry.wire() for entry in self.headers],
        }


@dataclass(frozen=True)
class KimiCapabilitySelectionV1:
    tools: tuple[str, ...] = ()
    mcp_servers: tuple[KimiMcpServerV1, ...] = ()
    subagents: tuple[str, ...] = ()
    permission: str = "reject"
    cwd: str | None = None


def _kimi_capability_name(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or any(character.isspace() or ord(character) < 32 or ord(character) == 127 for character in value)
    ):
        raise ValueError("E_KIMI_CAPABILITIES_INVALID")
    return value


def _kimi_name_values(value: object) -> tuple[KimiNameValueV1, ...]:
    if not isinstance(value, list):
        raise ValueError("E_KIMI_CAPABILITIES_INVALID")
    result: list[KimiNameValueV1] = []
    names: set[str] = set()
    for entry in value:
        if not isinstance(entry, dict) or set(entry) != {"name", "value"}:
            raise ValueError("E_KIMI_CAPABILITIES_INVALID")
        name = _kimi_capability_name(entry.get("name"))
        item_value = entry.get("value")
        if not isinstance(item_value, str) or name in names:
            raise ValueError("E_KIMI_CAPABILITIES_INVALID")
        names.add(name)
        result.append(KimiNameValueV1(name, item_value))
    return tuple(result)


def _kimi_unique_name_array(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError("E_KIMI_CAPABILITIES_INVALID")
    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        selected = _kimi_capability_name(item)
        if selected in seen:
            raise ValueError("E_KIMI_CAPABILITIES_INVALID")
        seen.add(selected)
        result.append(selected)
    return tuple(result)


def _validate_kimi_child_selection(
    tools: tuple[str, ...], subagents: tuple[str, ...]
) -> None:
    dispatch_selected = any(
        tool in {"Agent", "AgentSwarm"} for tool in tools
    )
    if (
        subagents not in {(), ("*",)}
        or bool(subagents) != dispatch_selected
    ):
        raise ValueError("E_KIMI_CHILD_SELECTION_UNSUPPORTED")


def _kimi_argument_array(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or "\x00" in item for item in value
    ):
        raise ValueError("E_KIMI_CAPABILITIES_INVALID")
    return tuple(value)


def _kimi_mcp_servers(value: object) -> tuple[KimiMcpServerV1, ...]:
    if not isinstance(value, list):
        raise ValueError("E_KIMI_CAPABILITIES_INVALID")
    result: list[KimiMcpServerV1] = []
    names: set[str] = set()
    for entry in value:
        if not isinstance(entry, dict):
            raise ValueError("E_KIMI_CAPABILITIES_INVALID")
        name = _kimi_capability_name(entry.get("name"))
        if name in names:
            raise ValueError("E_KIMI_CAPABILITIES_INVALID")
        names.add(name)
        if "type" not in entry:
            if set(entry) != {"name", "command", "args", "env"}:
                raise ValueError("E_KIMI_CAPABILITIES_INVALID")
            command = entry.get("command")
            if not isinstance(command, str) or not command:
                raise ValueError("E_KIMI_CAPABILITIES_INVALID")
            args = _kimi_argument_array(entry["args"])
            env = _kimi_name_values(entry["env"])
            result.append(
                KimiMcpServerV1(name=name, command=command, args=args, env=env)
            )
            continue
        if set(entry) != {"name", "type", "url", "headers"}:
            raise ValueError("E_KIMI_CAPABILITIES_INVALID")
        transport = entry.get("type")
        url = entry.get("url")
        if transport not in {"http", "sse"} or not isinstance(url, str) or not url:
            raise ValueError("E_KIMI_CAPABILITIES_INVALID")
        headers = _kimi_name_values(entry["headers"])
        result.append(
            KimiMcpServerV1(
                name=name,
                transport=str(transport),
                url=url,
                headers=headers,
            )
        )
    return tuple(result)


def _open_kimi_capability_reader(path: Path) -> int:
    """Open one capability file while denying Windows writers and replacement."""
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    if os.name != "nt":
        return os.open(path, flags)

    import ctypes
    import msvcrt
    from ctypes import wintypes

    GENERIC_READ = 0x80000000
    FILE_SHARE_READ = 0x00000001
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x00000080
    FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    handle = kernel32.CreateFileW(
        str(path),
        GENERIC_READ,
        FILE_SHARE_READ,
        None,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL | FILE_FLAG_OPEN_REPARSE_POINT,
        None,
    )
    if handle == INVALID_HANDLE_VALUE:
        raise OSError(ctypes.get_last_error(), "CreateFileW(Kimi capabilities)")
    try:
        return msvcrt.open_osfhandle(int(handle), flags)
    except BaseException:
        kernel32.CloseHandle(handle)
        raise


def read_kimi_capability_selection(path: Path) -> KimiCapabilitySelectionV1:
    """Read one identity-bound Kimi capability file without displaying its values."""

    try:
        candidate = Path(os.path.abspath(path))
        validate_no_reparse_components(candidate)
        before = candidate.lstat()
        if (
            not stat.S_ISREG(before.st_mode)
            or stat.S_ISLNK(before.st_mode)
            or _metadata_is_reparse(before)
        ):
            raise ValueError("file type")
        descriptor = _open_kimi_capability_reader(candidate)
        with os.fdopen(descriptor, "rb") as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino, opened.st_mode) != (
                before.st_dev,
                before.st_ino,
                before.st_mode,
            ):
                raise ValueError("identity")
            raw = stream.read(PROMPT_SNAPSHOT_MAX_BYTES + 1)
            after_read = os.fstat(stream.fileno())
            stream.seek(0)
            confirmed_raw = stream.read(PROMPT_SNAPSHOT_MAX_BYTES + 1)
            after_confirmation = os.fstat(stream.fileno())
        validate_no_reparse_components(candidate)
        after_path = candidate.lstat()
        stable_fields = (
            "st_dev", "st_ino", "st_mode", "st_size", "st_mtime_ns", "st_ctime_ns"
        )
        # Windows pathname and descriptor ctime have different semantics.
        # Compare each interface with its own earlier observation.
        if (
            tuple(getattr(opened, name) for name in stable_fields)
            != tuple(getattr(after_read, name) for name in stable_fields)
            or tuple(getattr(opened, name) for name in stable_fields)
            != tuple(getattr(after_confirmation, name) for name in stable_fields)
            or tuple(getattr(before, name) for name in stable_fields)
            != tuple(getattr(after_path, name) for name in stable_fields)
            or raw != confirmed_raw
            or len(raw) != opened.st_size
            or len(raw) > PROMPT_SNAPSHOT_MAX_BYTES
        ):
            raise ValueError("snapshot changed or exceeded size limit")

        def unique(pairs):
            document: dict[str, object] = {}
            for key, value in pairs:
                if key in document:
                    raise ValueError("duplicate")
                document[key] = value
            return document

        document = json.loads(
            raw.decode("utf-8", errors="strict"), object_pairs_hook=unique
        )
        required = {"v", "tools", "mcpServers", "subagents", "permission", "cwd"}
        if (
            not isinstance(document, dict)
            or set(document) != required
            or type(document.get("v")) is not int
            or document.get("v") != 1
        ):
            raise ValueError("shape")
        tools = _kimi_unique_name_array(document.get("tools"))
        subagents = _kimi_unique_name_array(document.get("subagents"))
        _validate_kimi_child_selection(tools, subagents)
        permission = document.get("permission")
        if permission not in {"reject", "approve_once", "approve_always"}:
            raise ValueError("permission")
        cwd_value = document.get("cwd")
        if cwd_value is None:
            selected_cwd = None
        elif isinstance(cwd_value, str) and Path(cwd_value).is_absolute():
            selected_path = Path(os.path.abspath(cwd_value))
            if not selected_path.is_dir():
                raise ValueError("cwd")
            selected_cwd = str(selected_path)
        else:
            raise ValueError("cwd")
        return KimiCapabilitySelectionV1(
            tools=tools,
            mcp_servers=_kimi_mcp_servers(document.get("mcpServers")),
            subagents=subagents,
            permission=str(permission),
            cwd=selected_cwd,
        )
    except Exception as exc:
        if isinstance(exc, ValueError) and str(exc) in {
            "E_KIMI_CAPABILITIES_INVALID",
            "E_KIMI_CHILD_SELECTION_UNSUPPORTED",
        }:
            raise
        raise ValueError("E_KIMI_CAPABILITIES_INVALID") from exc


def _kimi_tools_policy(selection: KimiCapabilitySelectionV1) -> dict[str, list[str]]:
    # Native global tools intersect every discovered agent profile. Keep a
    # nonempty allowlist for deny-all: native enabled=[] means unrestricted.
    enabled = list(selection.tools) if selection.tools else ["Agent"]
    return {
        "enabled": enabled,
        "disabled": [
            tool
            for tool in ("Agent", "AgentSwarm")
            if tool not in selection.tools
        ],
    }


def _kimi_tools_table(selection: KimiCapabilitySelectionV1) -> bytes:
    policy = _kimi_tools_policy(selection)
    enabled = json.dumps(
        policy["enabled"], ensure_ascii=True, separators=(",", ":")
    ).encode("ascii")
    disabled = json.dumps(
        policy["disabled"], ensure_ascii=True, separators=(",", ":")
    ).encode("ascii")
    return (
        b"[tools]\n"
        b"enabled = " + enabled + b"\n"
        b"disabled = " + disabled + b"\n"
    )


def _kimi_user_config_snapshot(path: Path) -> tuple[bytes, dict[str, object]] | None:
    if not os.path.lexists(path):
        return None
    try:
        candidate = Path(os.path.abspath(path))
        resolved_before = candidate.resolve(strict=True)
        before = resolved_before.lstat()
        if (
            not stat.S_ISREG(before.st_mode)
            or stat.S_ISLNK(before.st_mode)
            or _metadata_is_reparse(before)
        ):
            raise ValueError("config type")
        descriptor = os.open(
            resolved_before,
            os.O_RDONLY
            | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_NOFOLLOW", 0),
        )
        with os.fdopen(descriptor, "rb") as stream:
            opened = os.fstat(stream.fileno())
            data = stream.read(PROMPT_SNAPSHOT_MAX_BYTES + 1)
            after_read = os.fstat(stream.fileno())
        resolved_after = candidate.resolve(strict=True)
        after_path = resolved_after.lstat()
        stable_fields = (
            "st_dev",
            "st_ino",
            "st_mode",
            "st_size",
            "st_mtime_ns",
            "st_ctime_ns",
        )
        if (
            os.path.normcase(str(resolved_before))
            != os.path.normcase(str(resolved_after))
            or (opened.st_dev, opened.st_ino, opened.st_mode)
            != (before.st_dev, before.st_ino, before.st_mode)
            or tuple(getattr(opened, name) for name in stable_fields)
            != tuple(getattr(after_read, name) for name in stable_fields)
            or tuple(getattr(before, name) for name in stable_fields)
            != tuple(getattr(after_path, name) for name in stable_fields)
            or len(data) > PROMPT_SNAPSHOT_MAX_BYTES
        ):
            raise ValueError("config identity")
        document = tomllib.loads(data.decode("utf-8", errors="strict"))
        return data, document
    except Exception as exc:
        raise ValueError("E_KIMI_CAPABILITIES_CONFIG_CONFLICT") from exc


def _kimi_tools_policy_compatible(
    existing: object, expected: dict[str, list[str]]
) -> bool:
    if not isinstance(existing, dict) or set(existing) != {
        "enabled",
        "disabled",
    }:
        return False
    enabled = existing.get("enabled")
    disabled = existing.get("disabled")
    if not isinstance(enabled, list) or not isinstance(disabled, list):
        return False
    try:
        enabled_set = {_kimi_capability_name(value) for value in enabled}
        disabled_set = {_kimi_capability_name(value) for value in disabled}
    except ValueError:
        return False
    return (
        bool(enabled_set)
        and enabled_set.issubset(expected["enabled"])
        and disabled_set.issuperset(expected["disabled"])
    )


def _kimi_private_config(
    user_config: Path, selection: KimiCapabilitySelectionV1
) -> bytes:
    snapshot = _kimi_user_config_snapshot(user_config)
    table = _kimi_tools_table(selection)
    if snapshot is None or not snapshot[0]:
        return table
    source, document = snapshot
    expected = _kimi_tools_policy(selection)
    if "tools" in document:
        if not _kimi_tools_policy_compatible(document["tools"], expected):
            raise ValueError("E_KIMI_CAPABILITIES_CONFIG_CONFLICT")
        return source
    separator = b"\n" if source.endswith((b"\n", b"\r")) else b"\n\n"
    return source + separator + table


def _kimi_receipt_json(value: object) -> str:
    """Serialize Kimi receipt evidence with the protocol's ASCII byte accounting."""

    return json.dumps(value, ensure_ascii=True, separators=(",", ":"))


def empty_kimi_observed_receipt(
    *, observations_omitted: bool = False
) -> dict[str, object]:
    observed: dict[str, object] = {"toolCalls": [], "permissionDecisions": []}
    if observations_omitted:
        observed["observationsOmitted"] = True
    return observed


def kimi_observed_receipt_budget(selected: dict[str, object]) -> int:
    """Reserve an exact serialized receipt budget before any Kimi launch side effect."""

    empty = empty_kimi_observed_receipt()
    omitted = empty_kimi_observed_receipt(observations_omitted=True)
    empty_chars = len(_kimi_receipt_json(empty))
    selected_overhead = len(
        _kimi_receipt_json({"selected": selected, "observed": empty})
    ) - empty_chars
    omission_allowance = len(_kimi_receipt_json(omitted)) - empty_chars
    if selected_overhead + empty_chars + omission_allowance > AGENT_RUN_MAX_LINE_CHARS:
        raise ValueError("E_KIMI_RECEIPT_BUDGET")
    return AGENT_RUN_MAX_LINE_CHARS - selected_overhead - omission_allowance


@dataclass
class KimiAcpOneShotV1:
    """Own one finite, correlated Kimi ACP request sequence."""

    prompt_bytes: bytes
    cwd: str
    mcp_servers: tuple[KimiMcpServerV1, ...] = ()
    permission: str = "reject"
    result_max_bytes: int = RESULT_MAX_BYTES_DEFAULT
    observed_budget_chars: int | None = None
    effort: str = "high"
    before_prompt: Callable[[], None] | None = None
    result_bytes: bytes = field(default=b"", init=False)
    session_id: str | None = field(default=None, init=False)
    observed_model: str | None = field(default=None, init=False)
    observed_effort: str | None = field(default=None, init=False)
    profile_error: str | None = field(default=None, init=False)
    stop_reason: str | None = field(default=None, init=False)
    protocol_closed: bool = field(default=False, init=False)
    cleanup_error: str | None = field(default=None, init=False)
    cancel_sent: bool = field(default=False, init=False)
    _next_id: int = field(default=1, init=False)
    _tool_calls: dict[str, dict[str, str]] = field(default_factory=dict, init=False)
    _permission_decisions: list[dict[str, str]] = field(
        default_factory=list, init=False
    )
    _observed_serialized_chars: int = field(default=0, init=False)
    _observation_budget_chars: int = field(default=0, init=False)
    _observations_omitted: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        if (
            not isinstance(self.prompt_bytes, bytes)
            or not isinstance(self.cwd, str)
            or not self.cwd
            or self.permission not in KIMI_ACP_PERMISSION_KINDS
            or type(self.result_max_bytes) is not int
            or self.result_max_bytes <= 0
            or self.result_max_bytes > RESULT_MAX_BYTES_HARD
            or self.effort not in {"high", "max"}
            or (
                self.observed_budget_chars is not None
                and (
                    type(self.observed_budget_chars) is not int
                    or self.observed_budget_chars <= 0
                    or self.observed_budget_chars > AGENT_RUN_MAX_LINE_CHARS
                )
            )
        ):
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        try:
            self.prompt_bytes.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise ValueError("E_KIMI_ACP_PROTOCOL") from exc
        empty = empty_kimi_observed_receipt()
        empty_chars = len(_kimi_receipt_json(empty))
        omission_allowance = len(
            _kimi_receipt_json(empty_kimi_observed_receipt(observations_omitted=True))
        ) - empty_chars
        budget = (
            self.observed_budget_chars
            if self.observed_budget_chars is not None
            else AGENT_RUN_MAX_LINE_CHARS - omission_allowance
        )
        if (
            budget < empty_chars
            or budget + omission_allowance > AGENT_RUN_MAX_LINE_CHARS
        ):
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        self._observed_serialized_chars = empty_chars
        self._observation_budget_chars = budget

    @staticmethod
    def _decode_line(line: bytes) -> dict[str, object]:
        if not isinstance(line, bytes) or not line or len(line) > KIMI_ACP_LINE_MAX_BYTES:
            raise ValueError("E_KIMI_ACP_PROTOCOL")

        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate")
                result[key] = value
            return result

        try:
            value = json.loads(line.decode("utf-8", errors="strict"), object_pairs_hook=unique)
        except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
            raise ValueError("E_KIMI_ACP_PROTOCOL") from exc
        if not isinstance(value, dict) or value.get("jsonrpc") != "2.0":
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        return value

    def _send(
        self,
        channel,
        method: str,
        params: dict[str, object],
        *,
        notification: bool = False,
        reserve_cleanup_fraction: float = 0.0,
    ) -> int | None:
        request_id = None if notification else self._next_id
        if request_id is not None:
            self._next_id += 1
        message: dict[str, object] = {"jsonrpc": "2.0", "method": method, "params": params}
        if request_id is not None:
            message["id"] = request_id
        payload = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
        written = (
            channel.write_line(
                payload, reserve_cleanup_fraction=reserve_cleanup_fraction
            )
            if reserve_cleanup_fraction
            else channel.write_line(payload)
        )
        if written != len(payload):
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        return request_id

    @staticmethod
    def _wire_text(value: object) -> str:
        if (
            not isinstance(value, str)
            or not value
            or any(ord(character) < 32 or ord(character) == 127 for character in value)
        ):
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        return value

    def _receipt_text(self, value: object) -> str:
        text = self._wire_text(value)
        sensitive = [
            pair.value
            for server in self.mcp_servers
            for pairs in (server.env, server.headers)
            for pair in pairs
            if pair.value
        ]
        if (
            self.cwd in text
            or any(secret in text for secret in sensitive)
            or _machine_path_scan_terminal(text.encode("utf-8", errors="strict"))
            is not None
        ):
            return "<redacted>"
        return text

    def _validate_observation_bounds(self) -> None:
        if (
            len(self._tool_calls) > KIMI_INVOCATION_MAX_RECORDS
            or len(self._permission_decisions) > KIMI_INVOCATION_MAX_RECORDS
        ):
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        if self._observed_serialized_chars > self._observation_budget_chars:
            raise ValueError("E_KIMI_ACP_PROTOCOL")

    def _retain_observation_delta(self, delta: int) -> bool:
        if self._observations_omitted:
            return False
        if delta > 0 and (
            self._observed_serialized_chars + delta
            > self._observation_budget_chars
        ):
            self._observations_omitted = True
            return False
        self._observed_serialized_chars += delta
        return True

    def _record_tool_update(self, update: dict[str, object]) -> None:
        update_kind = update.get("sessionUpdate")
        tool_id = self._wire_text(update.get("toolCallId"))
        receipt_id = self._receipt_text(tool_id)
        title_value = update.get("title")
        status_value = update.get("status")
        title = (
            self._receipt_text(title_value) if title_value is not None else None
        )
        status = (
            self._wire_text(status_value) if status_value is not None else None
        )
        if status is not None and status not in KIMI_ACP_TOOL_STATUSES:
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        if update_kind == "tool_call":
            if tool_id in self._tool_calls or title is None or status is None:
                raise ValueError("E_KIMI_ACP_PROTOCOL")
            if self._observations_omitted:
                return
            observed = {
                "id": receipt_id,
                "title": title,
                "status": status,
            }
            if len(self._tool_calls) >= KIMI_INVOCATION_MAX_RECORDS:
                raise ValueError("E_KIMI_ACP_PROTOCOL")
            delta = len(_kimi_receipt_json(observed)) + (1 if self._tool_calls else 0)
            if self._retain_observation_delta(delta):
                self._tool_calls[tool_id] = observed
        elif update_kind == "tool_call_update":
            observed = self._tool_calls.get(tool_id)
            if title is None and status is None:
                raise ValueError("E_KIMI_ACP_PROTOCOL")
            if observed is None:
                if self._observations_omitted:
                    return
                raise ValueError("E_KIMI_ACP_PROTOCOL")
            replacement = dict(observed)
            if title is not None:
                replacement["title"] = title
            if status is not None:
                replacement["status"] = status
            delta = len(_kimi_receipt_json(replacement)) - len(
                _kimi_receipt_json(observed)
            )
            if self._retain_observation_delta(delta):
                self._tool_calls[tool_id] = replacement
        else:
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        self._validate_observation_bounds()

    def _handle_permission_request(
        self, channel, message: dict[str, object], *, collect: bool
    ) -> None:
        request_id = message.get("id")
        if (
            not collect
            or self.session_id is None
            or not (
                type(request_id) is int
                or isinstance(request_id, str) and bool(request_id)
            )
        ):
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        params = message.get("params")
        if not isinstance(params, dict) or params.get("sessionId") != self.session_id:
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        options = params.get("options")
        tool_call = params.get("toolCall")
        if not isinstance(options, list) or not isinstance(tool_call, dict):
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        desired_kind = KIMI_ACP_PERMISSION_KINDS[self.permission]
        matches: list[dict[str, object]] = []
        option_ids: set[str] = set()
        for option in options:
            if not isinstance(option, dict):
                raise ValueError("E_KIMI_ACP_PROTOCOL")
            option_id = self._wire_text(option.get("optionId"))
            self._wire_text(option.get("name"))
            kind = self._wire_text(option.get("kind"))
            if option_id in option_ids:
                raise ValueError("E_KIMI_ACP_PROTOCOL")
            option_ids.add(option_id)
            if kind == desired_kind:
                matches.append(option)
        if self.profile_error is None and len(matches) != 1:
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        tool_id = self._receipt_text(tool_call.get("toolCallId"))
        title = self._receipt_text(tool_call.get("title"))
        selected_id = self._wire_text(matches[0].get("optionId")) if self.profile_error is None else None
        response = {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "outcome": ({"outcome": "selected", "optionId": selected_id}
                            if selected_id is not None else {"outcome": "cancelled"})
            },
        }
        payload = (
            json.dumps(response, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            )
            + b"\n"
        )
        if channel.write_line(payload) != len(payload):
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        # A cancelled permission has no selected option. Do not manufacture a
        # selected-decision receipt; the latched profile failure remains retained.
        if self._observations_omitted or selected_id is None:
            return
        observed = {"id": tool_id, "title": title, "decision": self.permission}
        if len(self._permission_decisions) >= KIMI_INVOCATION_MAX_RECORDS:
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        delta = len(_kimi_receipt_json(observed)) + (
            1 if self._permission_decisions else 0
        )
        if self._retain_observation_delta(delta):
            self._permission_decisions.append(observed)
        self._validate_observation_bounds()

    def observed_receipt(self) -> dict[str, object]:
        observed: dict[str, object] = {
            "toolCalls": [dict(observed) for observed in self._tool_calls.values()],
            "permissionDecisions": [
                dict(observed) for observed in self._permission_decisions
            ],
        }
        if self._observations_omitted:
            observed["observationsOmitted"] = True
        return observed

    def _profile_snapshot(self, options, *, establish=None) -> None:
        """ACP configOptions is full state, including dependent picker changes.

        Only already selected controls are invariants during sequential setup.
        A notification never changes the admitted profile or clears a failure.
        """
        expected = {}
        if self.observed_model is not None or establish == "model":
            expected["model"] = KIMI_WINDOWS_PROFILE_V1.model
        if self.observed_effort is not None or establish == "thinking":
            expected["thinking"] = self.effort
        if not isinstance(options, list):
            self.profile_error = self.profile_error or "E_KIMI_ACP_PROTOCOL"
            return
        for key, selected in expected.items():
            rows = [row for row in options if isinstance(row, dict) and row.get("id") == key]
            if len(rows) != 1 or not isinstance(rows[0].get("currentValue"), str):
                self.profile_error = self.profile_error or "E_KIMI_ACP_PROTOCOL"
            elif rows[0]["currentValue"] != selected:
                established = self.observed_model if key == "model" else self.observed_effort
                self.profile_error = self.profile_error or ("E_KIMI_ACP_PROFILE_CHANGED" if established is not None else "E_KIMI_ACP_PROTOCOL")

    def _require_current_profile(self) -> None:
        if self.profile_error is not None:
            raise ValueError(self.profile_error)

    def _response(
        self,
        channel,
        request_id: int,
        *,
        collect: bool = False,
        reserve_cleanup_fraction: float = 0.0,
    ) -> dict[str, object]:
        chunks = bytearray()
        while True:
            try:
                message = self._decode_line(
                    channel.read_line(
                        reserve_cleanup_fraction=reserve_cleanup_fraction
                    )
                    if reserve_cleanup_fraction
                    else channel.read_line()
                )
            except ProcessSupervisionError:
                raise
            except (EOFError, OSError, ValueError) as exc:
                raise ValueError("E_KIMI_ACP_PROTOCOL") from exc
            if "method" in message:
                if "id" in message:
                    if message.get("method") != "session/request_permission":
                        raise ValueError("E_KIMI_ACP_PROTOCOL")
                    self._handle_permission_request(
                        channel, message, collect=collect
                    )
                    continue
                if (
                    message.get("method") != "session/update"
                    or self.session_id is None
                ):
                    raise ValueError("E_KIMI_ACP_PROTOCOL")
                params = message.get("params")
                if not isinstance(params, dict) or params.get("sessionId") != self.session_id:
                    raise ValueError("E_KIMI_ACP_PROTOCOL")
                update = params.get("update")
                if not isinstance(update, dict):
                    raise ValueError("E_KIMI_ACP_PROTOCOL")
                update_kind = update.get("sessionUpdate")
                if update_kind == "config_option_update":
                    self._profile_snapshot(update.get("configOptions"))
                    continue
                if update_kind in KIMI_ACP_CONTROL_UPDATES:
                    continue
                if not collect:
                    raise ValueError("E_KIMI_ACP_PROTOCOL")
                if update_kind in {"tool_call", "tool_call_update"}:
                    self._record_tool_update(update)
                    continue
                if update_kind == "agent_message_chunk":
                    content = update.get("content")
                    if not isinstance(content, dict) or content.get("type") != "text" or not isinstance(content.get("text"), str):
                        raise ValueError("E_KIMI_ACP_PROTOCOL")
                    try:
                        chunk = content["text"].encode("utf-8", errors="strict")
                    except UnicodeEncodeError as exc:
                        raise ValueError("E_KIMI_ACP_PROTOCOL") from exc
                    if len(chunks) + len(chunk) > self.result_max_bytes:
                        raise ValueError("E_KIMI_ACP_PROTOCOL")
                    chunks += chunk
                    self.result_bytes = bytes(chunks)
                continue
            response_id = message.get("id")
            if (
                type(response_id) is not int
                or response_id != request_id
                or "error" in message
            ):
                raise ValueError("E_KIMI_ACP_PROTOCOL")
            result = message.get("result")
            if not isinstance(result, dict):
                raise ValueError("E_KIMI_ACP_PROTOCOL")
            if collect:
                self.result_bytes = bytes(chunks)
            return result

    def _cleanup_session(self, channel, *, cancel: bool) -> None:
        if self.session_id is None:
            return
        begin_cleanup = getattr(channel, "begin_cleanup", None)
        if callable(begin_cleanup):
            begin_cleanup()
        cleanup_error: BaseException | None = None
        if cancel:
            try:
                self._send(
                    channel,
                    "session/cancel",
                    {"sessionId": self.session_id},
                    notification=True,
                )
                self.cancel_sent = True
            except BaseException as exc:
                cleanup_error = exc
        for method in ("session/close", "session/delete"):
            reserve_cleanup_fraction = 0.5 if method == "session/close" else 0.0
            try:
                request_id = self._send(
                    channel,
                    method,
                    {"sessionId": self.session_id},
                    reserve_cleanup_fraction=reserve_cleanup_fraction,
                )
                assert request_id is not None
                self._response(
                    channel,
                    request_id,
                    reserve_cleanup_fraction=reserve_cleanup_fraction,
                )
            except BaseException as exc:
                if cleanup_error is None:
                    cleanup_error = exc
        if cleanup_error is not None:
            self.cleanup_error = "E_KIMI_ACP_CLEANUP"
            raise cleanup_error
        self.protocol_closed = True

    def __call__(self, channel) -> None:
        initialize_id = self._send(
            channel,
            "initialize",
            {"protocolVersion": KIMI_ACP_PROTOCOL_VERSION, "clientCapabilities": {}},
        )
        assert initialize_id is not None
        initialized = self._response(channel, initialize_id)
        protocol_version = initialized.get("protocolVersion")
        if (
            type(protocol_version) is not int
            or protocol_version != KIMI_ACP_PROTOCOL_VERSION
            or not isinstance(initialized.get("agentCapabilities"), dict)
        ):
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        new_id = self._send(
            channel,
            "session/new",
            {
                "cwd": self.cwd,
                "mcpServers": [server.wire() for server in self.mcp_servers],
                "additionalDirectories": [],
            },
        )
        assert new_id is not None
        created = self._response(channel, new_id)
        session_id = created.get("sessionId")
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("E_KIMI_ACP_PROTOCOL")
        self.session_id = session_id
        try:
            model_id = self._send(
                channel,
                "session/set_config_option",
                {
                    "sessionId": session_id,
                    "configId": "model",
                    "value": KIMI_WINDOWS_PROFILE_V1.model,
                },
            )
            assert model_id is not None
            configured = self._response(channel, model_id)
            self._profile_snapshot(configured.get("configOptions"), establish="model")
            self._require_current_profile()
            self.observed_model = KIMI_WINDOWS_PROFILE_V1.model
            thinking_id = self._send(
                channel,
                "session/set_config_option",
                {
                    "sessionId": session_id,
                    "configId": "thinking",
                    "value": self.effort,
                },
            )
            assert thinking_id is not None
            thinking_configured = self._response(channel, thinking_id)
            self._profile_snapshot(thinking_configured.get("configOptions"), establish="thinking")
            self._require_current_profile()
            self.observed_effort = self.effort
            if self.before_prompt is not None and self.before_prompt() is not None:
                raise ValueError("E_KIMI_CURRENT_AUTHORITY_INVALID")
            prompt_id = self._send(
                channel,
                "session/prompt",
                {
                    "sessionId": session_id,
                    "prompt": [
                        {"type": "text", "text": self.prompt_bytes.decode("utf-8")}
                    ],
                },
            )
            assert prompt_id is not None
            prompt_result = self._response(channel, prompt_id, collect=True)
            if not isinstance(prompt_result.get("stopReason"), str):
                raise ValueError("E_KIMI_ACP_PROTOCOL")
            self.stop_reason = prompt_result["stopReason"]
            self._require_current_profile()
        except BaseException as exc:
            cancel = (
                isinstance(exc, ProcessSupervisionError)
                and exc.failure_id == "PSV1-CANCELLED"
            )
            try:
                self._cleanup_session(channel, cancel=cancel)
            except BaseException as cleanup_exc:
                raise exc from cleanup_exc
            raise
        self._cleanup_session(channel, cancel=False)
        self._require_current_profile()


@dataclass
class KimiPrivateHomeAliasesV1:
    home: Path
    aliases: tuple[tuple[Path, str], ...]
    private_config: Path | None = None
    cleaned: bool = False

    @classmethod
    def create(
        cls,
        run_dir: Path,
        user_data: Path,
        capabilities: KimiCapabilitySelectionV1 = KimiCapabilitySelectionV1(),
    ) -> "KimiPrivateHomeAliasesV1":
        config_bytes = _kimi_private_config(user_data / "config.toml", capabilities)
        home = run_dir / "kimi-home"
        home.mkdir(mode=0o700)
        private_config = home / "config.toml"
        aliases: list[tuple[Path, str]] = []
        owner = cls(home, (), private_config)
        try:
            private_config.write_bytes(config_bytes)
            if private_config.is_symlink() or not private_config.is_file():
                raise OSError("Kimi private config is not a regular file")
            for name, is_directory in (("credentials", True),):
                source = Path(os.path.abspath(user_data / name))
                if not os.path.lexists(source):
                    continue
                alias = home / name
                try:
                    os.symlink(str(source), alias, target_is_directory=is_directory)
                except OSError as exc:
                    if os.name != "nt" or exc.winerror != 1314:
                        raise
                    from _winapi import CreateJunction

                    CreateJunction(str(source), str(alias))
                    aliases.append((alias, str(source)))
                    if not os.path.isjunction(alias):
                        raise OSError("Kimi private-home junction creation failed") from exc
                    continue
                aliases.append((alias, str(source)))
            owner.aliases = tuple(aliases)
            return owner
        except Exception:
            owner.aliases = tuple(aliases)
            owner.cleanup()
            raise

    def cleanup(self) -> None:
        if self.cleaned:
            return

        def normalized_target(value: str) -> str:
            normalized = os.path.normcase(os.path.abspath(value))
            if normalized.startswith("\\\\?\\unc\\"):
                return "\\\\" + normalized[8:]
            if normalized.startswith("\\\\?\\"):
                return normalized[4:]
            return normalized

        for alias, target in reversed(self.aliases):
            if not os.path.lexists(alias):
                continue
            metadata = alias.lstat()
            if not (stat.S_ISLNK(metadata.st_mode) or _metadata_is_reparse(metadata)):
                raise OSError("Kimi private-home alias identity changed")
            observed = os.readlink(alias)
            if normalized_target(observed) != normalized_target(target):
                raise OSError("Kimi private-home alias target changed")
            os.unlink(alias)
        if self.private_config is not None and os.path.lexists(self.private_config):
            metadata = self.private_config.lstat()
            if (
                not stat.S_ISREG(metadata.st_mode)
                or stat.S_ISLNK(metadata.st_mode)
                or _metadata_is_reparse(metadata)
            ):
                raise OSError("Kimi private config identity changed")
            os.unlink(self.private_config)
        self.cleaned = True


@dataclass(frozen=True)
class ResolvedProviderCommand:
    command: tuple[str, ...]
    target: Path
    provenance: str


@dataclass(frozen=True)
class ExternalRoleProvenance:
    """The caller assignment and actual external adapter lane are distinct facts."""

    assigned_role: str
    execution_role: str


@dataclass(frozen=True)
class ExecutionProvenance:
    """One immutable external execution identity, owned at policy admission."""

    work_item: str
    assigned_internal_role: str
    provider: str
    model: str
    effort: str
    launch_flags: tuple[str, ...]
    artifact_identity: str
    external_dispatch_id: str
    external_evidence_run_id: str
    effort_mapping_loss: str
    actual_execution_path: str = "direct-external-cli"

    def __post_init__(self) -> None:
        if any(
            not isinstance(value, str) or not value
            for value in (
                self.work_item,
                self.assigned_internal_role,
                self.provider,
                self.model,
                self.effort,
                self.artifact_identity,
                self.external_dispatch_id,
                self.external_evidence_run_id,
                self.effort_mapping_loss,
                self.actual_execution_path,
            )
        ):
            raise ValueError("E_EXTERNAL_PROVENANCE_INVALID")
        try:
            frozen, model, effort = normalize_launch_profile(
                self.provider, self.launch_flags
            )
        except ValueError as exc:
            raise ValueError("E_EXTERNAL_PROVENANCE_INVALID") from exc
        if (
            self.provider == "kimi"
            and self.launch_flags == ()
            and self.model == "kimi-code/k3"
            and self.effort in {"high", "max"}
        ):
            return
        if (
            frozen != self.launch_flags
            or model != self.model
            or effort != self.effort
        ):
            raise ValueError("E_EXTERNAL_PROVENANCE_INVALID")

    def payload(self) -> dict[str, object]:
        return {
            "workItem": self.work_item,
            "assignedInternalRole": self.assigned_internal_role,
            "provider": self.provider,
            "model": self.model,
            "effort": self.effort,
            "launchFlags": list(self.launch_flags),
            "artifactIdentity": self.artifact_identity,
            "externalDispatchId": self.external_dispatch_id,
            "externalEvidenceRunId": self.external_evidence_run_id,
            "effortMappingLoss": self.effort_mapping_loss,
            "actualExecutionPath": self.actual_execution_path,
        }

    def terminal_projection(self) -> dict[str, object]:
        """Exact immutable provenance fields persisted by an external terminal."""

        return {
            "workItem": self.work_item,
            "assignedRole": self.assigned_internal_role,
            "provider": self.provider,
            "model": self.model,
            "effort": self.effort,
            "launchFlags": list(self.launch_flags),
            "artifactIdentity": self.artifact_identity,
            "externalDispatchId": self.external_dispatch_id,
            "externalEvidenceRunId": self.external_evidence_run_id,
            "effortMappingLoss": self.effort_mapping_loss,
            "actualExecutionPath": self.actual_execution_path,
        }


@dataclass(frozen=True)
class PolicyBoundLaunch:
    control: Control
    topic: str
    flags: tuple[str, ...]
    model: str
    effort: str
    role_provenance: ExternalRoleProvenance
    provenance: ExecutionProvenance | None


@dataclass
class KimiOperationBindingV1:
    """One in-process consumer of the existing Kimi launch owner.

    This adds no process, ledger, permission or ACP owner. The operation retains
    the owner's already-scanned terminal bytes instead of publishing to stdout.
    Current authority remains an explicit caller-owned dependency.
    """

    prevalidated: PolicyBoundLaunch
    prompt: bytes
    assert_current: Callable[[str], None]
    cancellation_probe: Callable[[], bool]
    exchange: KimiAcpOneShotV1 | None = field(default=None, init=False)
    process_result: ProcessResultV1 | None = field(default=None, init=False)
    terminal_bytes: bytes | None = field(default=None, init=False)
    native_session_id: str | None = field(default=None, init=False)
    consumed: bool = field(default=False, init=False)

    def require_current(self, effect: str) -> None:
        if self.cancellation_probe():
            raise ProcessSupervisionError("PSV1-CANCELLED", "stdin-delivery")
        try:
            accepted = self.assert_current(effect)
        except Exception:
            raise ValueError("E_KIMI_CURRENT_AUTHORITY_UNAVAILABLE") from None
        if accepted is not None:
            raise ValueError("E_KIMI_CURRENT_AUTHORITY_INVALID")


@dataclass(frozen=True)
class TerminalResult:
    evidence_path: Path
    status: str
    gate: str
    note: str
    token: str
    stderr_marker_count: int


@dataclass(frozen=True)
class CleanupResult:
    issues: tuple[str, ...]
    recovery_retained: bool = False

    @property
    def clean(self) -> bool:
        return not self.issues


@dataclass(frozen=True)
class FinalOutcome:
    exit_code: int
    token: str
    status: str
    gate: str
    note: str
    primary_exit_code: int
    primary_token: str
    primary_status: str
    primary_gate: str
    primary_note: str
    cleanup_status: str
    cleanup_issue_count: int
    cleanup_diagnostic: str
    recovery_retained: bool
    stderr_marker_count: int


@dataclass(frozen=True)
class StreamCaptureResult:
    overflow: bool
    observed_bytes: int
    persisted_bytes: int
    digest: str
    issues: tuple[str, ...]


@dataclass(frozen=True)
class ProviderAuthConfiguration:
    mode: str
    child_environment: dict[str, str]
    needles: tuple[bytes, ...]
    output_scan_disposition: str


@dataclass(frozen=True)
class ProviderOutputContext:
    """Resolved ordinary-local output inputs; coverage is never login evidence."""

    needles: tuple[bytes, ...]
    destination: str = "ordinary-local"

    def __post_init__(self) -> None:
        if self.destination != "ordinary-local" or type(self.needles) is not tuple:
            raise ValueError("E_EXTERNAL_PROVIDER_OUTPUT_SCAN_UNAVAILABLE")
        for needle in self.needles:
            if type(needle) is not bytes or not needle or b"\x00" in needle:
                raise ValueError("E_EXTERNAL_PROVIDER_OUTPUT_SCAN_UNAVAILABLE")
            needle.decode("utf-8", errors="strict")


def resolve_provider_output_context(
    auth: ProviderAuthConfiguration, selected_needles: tuple[bytes, ...] = ()
) -> ProviderOutputContext:
    if (
        not isinstance(auth, ProviderAuthConfiguration)
        or auth.mode not in {*PROVIDER_AUTH_SECRET_ENV_KEYS_V1, "kimi-user-session"}
        or auth.output_scan_disposition not in {
            AUTH_OUTPUT_SCAN_ENVIRONMENT_EXACT,
            AUTH_OUTPUT_SCAN_CREDENTIAL_FILE_UNSCANNABLE,
            AUTH_OUTPUT_SCAN_OPAQUE_PROVIDER_SESSION,
        }
    ):
        raise ValueError("E_EXTERNAL_PROVIDER_OUTPUT_SCAN_UNAVAILABLE")
    # Validate each group before merging: malformed input is not empty coverage.
    ProviderOutputContext(auth.needles)
    ProviderOutputContext(selected_needles)
    return ProviderOutputContext(_merge_credential_needles(auth.needles, selected_needles))


@dataclass(frozen=True)
class ClaudeUserSettingsSurface:
    root: Path
    settings_path: Path
    forwarded_config_dir: str | None


@dataclass
class _CodexNativeResult:
    """Selected representation and the native facts that make it eligible."""

    selected: bytes | None = None
    parse_complete: bool = False
    turn: str = "missing"
    operation_records: int = 0
    unknown_records: int = 0
    diagnostic_records: int = 0
    failed_operation_records: int = 0
    materialization: str = "failed"

    def note(self) -> str:
        coverage = "complete" if self.parse_complete and not self.unknown_records else "incomplete"
        return (
            f"codex-native-v1(parse={'complete' if self.parse_complete else 'incomplete'},"
            f"turn={self.turn},operationRecords={self.operation_records},"
            f"unknownRecords={self.unknown_records},coverage={coverage},"
            f"diagnosticRecords={self.diagnostic_records},"
            f"failedOperationRecords={self.failed_operation_records},"
            f"materialization={self.materialization})"
        )


class ResultMaterializationError(RuntimeError):
    def __init__(self, message: str, observation: _CodexNativeResult | None = None):
        super().__init__(message)
        self.observation = observation


class ClaudeSubscriptionRefusal(ValueError):
    pass


@dataclass
class TerminalReceiptV1:
    """One caller-owned, exclusively reserved durable terminal result file."""

    path: Path
    file_handle: int
    parent_handle: int
    windows: bool
    ancestor_handles: tuple[int, ...] = ()
    ancestor_identities: tuple[tuple[int, int], ...] = ()
    leaf_identity: tuple[int, int] | None = None
    committed: bool = False
    commit_started: bool = field(default=False, init=False)
    _close_handles: tuple[int, ...] | None = field(default=None, init=False, repr=False)
    _close_attempted: set[int] = field(default_factory=set, init=False, repr=False)
    _close_errors: tuple[BaseException, ...] = field(default=(), init=False, repr=False)

    @staticmethod
    def matches_ledger(line: bytes, terminal: dict[str, object]) -> bool:
        """A metadata-only row never verifies a committed CLI result."""
        size = terminal.get("terminalReceiptSizeBytes")
        return (
            type(line) is bytes and line.endswith(b"\n")
            and type(size) is int and size == len(line)
            and terminal.get("terminalReceiptSha256") == hashlib.sha256(line).hexdigest()
        )

    @staticmethod
    def matches_outcome(payload: dict[str, object], terminal: dict[str, object]) -> bool:
        return all(key in payload and payload[key] == terminal.get(key) for key in ("status", "gate"))

    @staticmethod
    def _validated_path(path: Path) -> Path:
        candidate = Path(path)
        if not candidate.is_absolute() or not candidate.name:
            raise ValueError("E_EXTERNAL_TERMINAL_RECEIPT_PATH_INVALID")
        if os.name == "nt":
            raw = str(candidate)
            lowered = raw.lower()
            if lowered.startswith(("\\\\?\\", "\\\\.\\", "\\??\\")):
                raise ValueError("E_EXTERNAL_TERMINAL_RECEIPT_PATH_INVALID")
            drive_colons = 1 if candidate.drive and candidate.drive.endswith(":") else 0
            if raw.count(":") != drive_colons:
                raise ValueError("E_EXTERNAL_TERMINAL_RECEIPT_PATH_INVALID")
            reserved = re.compile(r"^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$", re.I)
            for component in candidate.parts[1:]:
                if (
                    component in {".", ".."}
                    or component.endswith((" ", "."))
                    or reserved.fullmatch(component)
                ):
                    raise ValueError("E_EXTERNAL_TERMINAL_RECEIPT_PATH_INVALID")
        return candidate

    @classmethod
    def reserve(cls, path: Path) -> "TerminalReceiptV1":
        candidate = cls._validated_path(path)
        try:
            return cls._reserve_windows(candidate) if os.name == "nt" else cls._reserve_posix(candidate)
        except FileExistsError as exc:
            raise ValueError("E_EXTERNAL_TERMINAL_RECEIPT_EXISTS") from exc
        except ValueError:
            raise
        except OSError as exc:
            raise ValueError("E_EXTERNAL_TERMINAL_RECEIPT_UNAVAILABLE") from exc

    @classmethod
    def _validate_posix_namespace_authority(cls, chain: list[object]) -> None:
        if not chain:
            raise OSError("terminal receipt requires a private owner-controlled namespace")
        effective_uid = os.geteuid()
        for index, metadata in enumerate(chain):
            if metadata.st_uid not in {0, effective_uid}:
                raise OSError(
                    "terminal receipt requires a private owner-controlled namespace"
                )
            mode = stat.S_IMODE(metadata.st_mode)
            writable_by_another_principal = bool(mode & (stat.S_IWGRP | stat.S_IWOTH))
            if not writable_by_another_principal:
                continue
            next_is_private_caller_boundary = (
                index + 1 < len(chain)
                and chain[index + 1].st_uid == effective_uid
                and not stat.S_IMODE(chain[index + 1].st_mode)
                & (stat.S_IWGRP | stat.S_IWOTH)
            )
            if (
                metadata.st_uid != 0
                or not mode & stat.S_ISVTX
                or not next_is_private_caller_boundary
            ):
                raise OSError(
                    "terminal receipt requires a private owner-controlled namespace"
                )
        parent = chain[-1]
        if (
            parent.st_uid != effective_uid
            or stat.S_IMODE(parent.st_mode) & (stat.S_IWGRP | stat.S_IWOTH)
        ):
            raise OSError("terminal receipt requires a private owner-controlled namespace")

    @classmethod
    def _cleanup_posix_provisional_leaf(
        cls,
        parent: int,
        name: str,
        descriptor: int,
        descriptor_identity: tuple[int, int] | None,
    ) -> None:
        identity = descriptor_identity
        last_identity_error: OSError | None = None
        if identity is None:
            for _attempt in range(2):
                try:
                    metadata = os.fstat(descriptor)
                    if not stat.S_ISREG(metadata.st_mode):
                        raise OSError("terminal receipt provisional leaf type")
                    identity = (metadata.st_dev, metadata.st_ino)
                    break
                except OSError as exc:
                    last_identity_error = exc
        if identity is None:
            raise ValueError(
                "E_EXTERNAL_TERMINAL_RECEIPT_CLEANUP_UNVERIFIED"
            ) from last_identity_error
        try:
            current = os.stat(name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            return
        except OSError as exc:
            raise ValueError(
                "E_EXTERNAL_TERMINAL_RECEIPT_CLEANUP_UNVERIFIED"
            ) from exc
        if (current.st_dev, current.st_ino) != identity:
            raise ValueError("E_EXTERNAL_TERMINAL_RECEIPT_CLEANUP_UNVERIFIED")
        try:
            os.unlink(name, dir_fd=parent)
            os.fsync(parent)
        except OSError as exc:
            raise ValueError(
                "E_EXTERNAL_TERMINAL_RECEIPT_CLEANUP_UNVERIFIED"
            ) from exc

    @classmethod
    def _reserve_posix(cls, path: Path) -> "TerminalReceiptV1":
        nofollow = getattr(os, "O_NOFOLLOW", None)
        directory = getattr(os, "O_DIRECTORY", None)
        required_dir_fd = (os.open, os.stat, os.unlink)
        if (
            nofollow is None
            or directory is None
            or not all(operation in os.supports_dir_fd for operation in required_dir_fd)
            or os.stat not in os.supports_follow_symlinks
            or not hasattr(os, "geteuid")
        ):
            raise ValueError("E_EXTERNAL_TERMINAL_RECEIPT_UNSUPPORTED")
        parts = path.parts
        held = [os.open(parts[0], os.O_RDONLY | directory | nofollow)]
        identities: list[tuple[int, int]] = []
        descriptor = -1
        leaf_identity: tuple[int, int] | None = None
        chain_metadata: list[object] = []
        try:
            root_metadata = os.fstat(held[0])
            if not stat.S_ISDIR(root_metadata.st_mode):
                raise OSError("terminal receipt root type")
            identities.append((root_metadata.st_dev, root_metadata.st_ino))
            chain_metadata.append(root_metadata)
            for component in parts[1:-1]:
                if component in {"", ".", ".."}:
                    raise ValueError("E_EXTERNAL_TERMINAL_RECEIPT_PATH_INVALID")
                next_parent = os.open(
                    component,
                    os.O_RDONLY | directory | nofollow,
                    dir_fd=held[-1],
                )
                held.append(next_parent)
                metadata = os.fstat(next_parent)
                if not stat.S_ISDIR(metadata.st_mode):
                    raise OSError("terminal receipt ancestor type")
                identities.append((metadata.st_dev, metadata.st_ino))
                chain_metadata.append(metadata)
            parent = held[-1]
            cls._validate_posix_namespace_authority(chain_metadata)
            descriptor = os.open(
                parts[-1],
                os.O_CREAT | os.O_EXCL | os.O_RDWR | nofollow,
                0o600,
                dir_fd=parent,
            )
            try:
                descriptor_metadata = os.fstat(descriptor)
                if not stat.S_ISREG(descriptor_metadata.st_mode):
                    raise OSError("terminal receipt provisional leaf type")
                leaf_identity = (
                    descriptor_metadata.st_dev,
                    descriptor_metadata.st_ino,
                )
                named_metadata = os.stat(
                    parts[-1], dir_fd=parent, follow_symlinks=False
                )
                if (named_metadata.st_dev, named_metadata.st_ino) != leaf_identity:
                    raise OSError("terminal receipt provisional leaf identity")
                os.set_inheritable(descriptor, False)
                os.fchmod(descriptor, 0o600)
                metadata = os.fstat(descriptor)
                if (
                    not stat.S_ISREG(metadata.st_mode)
                    or stat.S_IMODE(metadata.st_mode) != 0o600
                    or (metadata.st_dev, metadata.st_ino) != leaf_identity
                ):
                    raise OSError("terminal receipt permissions")
            except BaseException as setup_error:
                cleanup_error: ValueError | None = None
                try:
                    cls._cleanup_posix_provisional_leaf(
                        parent,
                        parts[-1],
                        descriptor,
                        leaf_identity,
                    )
                except ValueError as exc:
                    cleanup_error = exc
                finally:
                    os.close(descriptor)
                    descriptor = -1
                if cleanup_error is not None:
                    raise cleanup_error from setup_error
                raise
            return cls(
                path,
                descriptor,
                parent,
                False,
                ancestor_handles=tuple(held),
                ancestor_identities=tuple(identities),
                leaf_identity=leaf_identity,
            )
        except BaseException:
            if descriptor >= 0:
                os.close(descriptor)
            for handle in reversed(held):
                os.close(handle)
            raise

    def _revalidate_posix_namespace(self) -> None:
        nofollow = os.O_NOFOLLOW
        directory = os.O_DIRECTORY
        parts = self.path.parts
        reopened = [os.open(parts[0], os.O_RDONLY | directory | nofollow)]
        leaf = -1
        current_chain: list[object] = []
        try:
            for component in parts[1:-1]:
                reopened.append(
                    os.open(
                        component,
                        os.O_RDONLY | directory | nofollow,
                        dir_fd=reopened[-1],
                    )
                )
            if len(reopened) != len(self.ancestor_handles):
                raise OSError("terminal receipt namespace identity changed")
            for current, held, expected in zip(
                reopened, self.ancestor_handles, self.ancestor_identities
            ):
                current_metadata = os.fstat(current)
                held_metadata = os.fstat(held)
                current_chain.append(current_metadata)
                current_identity = (current_metadata.st_dev, current_metadata.st_ino)
                held_identity = (held_metadata.st_dev, held_metadata.st_ino)
                if (
                    not stat.S_ISDIR(current_metadata.st_mode)
                    or current_identity != expected
                    or held_identity != expected
                ):
                    raise OSError("terminal receipt namespace identity changed")
            self._validate_posix_namespace_authority(current_chain)
            leaf = os.open(parts[-1], os.O_RDONLY | nofollow, dir_fd=reopened[-1])
            current_leaf = os.fstat(leaf)
            held_leaf = os.fstat(self.file_handle)
            current_identity = (current_leaf.st_dev, current_leaf.st_ino)
            held_identity = (held_leaf.st_dev, held_leaf.st_ino)
            if (
                self.leaf_identity is None
                or not stat.S_ISREG(current_leaf.st_mode)
                or current_identity != self.leaf_identity
                or held_identity != self.leaf_identity
            ):
                raise OSError("terminal receipt namespace identity changed")
        except (FileNotFoundError, NotADirectoryError) as exc:
            raise OSError("terminal receipt namespace identity changed") from exc
        finally:
            if leaf >= 0:
                os.close(leaf)
            for handle in reversed(reopened):
                os.close(handle)

    @staticmethod
    def _windows_file_information(handle: int):
        import ctypes
        from ctypes import wintypes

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

        info = BY_HANDLE_FILE_INFORMATION()
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetFileInformationByHandle.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(BY_HANDLE_FILE_INFORMATION),
        ]
        kernel32.GetFileInformationByHandle.restype = wintypes.BOOL
        if not kernel32.GetFileInformationByHandle(wintypes.HANDLE(handle), ctypes.byref(info)):
            raise OSError(ctypes.get_last_error(), "GetFileInformationByHandle")
        return info

    @classmethod
    def _reserve_windows(cls, path: Path) -> "TerminalReceiptV1":
        import ctypes
        from ctypes import wintypes

        FILE_READ_ATTRIBUTES = 0x0080
        FILE_SHARE_READ = 0x00000001
        FILE_SHARE_WRITE = 0x00000002
        OPEN_EXISTING = 3
        FILE_ATTRIBUTE_DIRECTORY = 0x00000010
        FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400
        FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
        FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
        HANDLE_FLAG_INHERIT = 0x00000001
        INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value




        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        kernel32.CreateFileW.restype = wintypes.HANDLE
        kernel32.SetHandleInformation.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.DWORD,
        ]
        kernel32.SetHandleInformation.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p

        root = kernel32.CreateFileW(
            path.anchor,
            FILE_READ_ATTRIBUTES,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT,
            None,
        )
        if root == INVALID_HANDLE_VALUE:
            raise OSError(ctypes.get_last_error(), "CreateFileW(root)")
        held: list[int] = [int(root)]
        open_relative = WindowsPrivateObjectOwnerV1.open_relative
        descriptor = None
        leaf = INVALID_HANDLE_VALUE


        try:
            root_info = cls._windows_file_information(int(root))
            if (
                not root_info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY
                or root_info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT
            ):
                raise OSError("terminal receipt root type")
            for component in path.parts[1:-1]:
                current = open_relative(held[-1], component, directory=True, create=False)
                held.append(current)
                current_info = cls._windows_file_information(current)
                if (
                    not current_info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY
                    or current_info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT
                ):
                    raise OSError("terminal receipt ancestor type")
            parent = held[-1]
            parent_info = cls._windows_file_information(parent)
            descriptor, expected_sddl = (
                WindowsPrivateObjectOwnerV1.current_user_security_descriptor()
            )
            leaf = open_relative(
                parent,
                path.name,
                directory=False,
                create=True,
                security_descriptor=descriptor,
                collision_path=path,
            )
            if not kernel32.SetHandleInformation(
                wintypes.HANDLE(leaf), HANDLE_FLAG_INHERIT, 0
            ):
                raise OSError(ctypes.get_last_error(), "SetHandleInformation")
            leaf_info = cls._windows_file_information(leaf)
            if leaf_info.dwFileAttributes & (
                FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT
            ):
                raise OSError("terminal receipt leaf type")
            WindowsPrivateObjectOwnerV1.verify_handle_dacl(leaf, expected_sddl)
            current_parent = cls._windows_file_information(parent)
            before_identity = (
                parent_info.dwVolumeSerialNumber,
                parent_info.nFileIndexHigh,
                parent_info.nFileIndexLow,
            )
            after_identity = (
                current_parent.dwVolumeSerialNumber,
                current_parent.nFileIndexHigh,
                current_parent.nFileIndexLow,
            )
            if before_identity != after_identity:
                raise OSError("terminal receipt parent identity changed")
            return cls(
                path,
                int(leaf),
                int(parent),
                True,
                ancestor_handles=tuple(held),
            )
        except BaseException:
            if leaf != INVALID_HANDLE_VALUE:
                kernel32.CloseHandle(leaf)
            for handle in reversed(held):
                kernel32.CloseHandle(handle)
            raise
        finally:
            if descriptor:
                kernel32.LocalFree(descriptor)

    def commit(self, line: bytes) -> None:
        if self.committed or self.commit_started or not line or not line.endswith(b"\n"):
            raise ValueError("E_EXTERNAL_TERMINAL_RECEIPT_COMMIT_INVALID")
        # A failed or interrupted write may already have changed the file.
        # Never append another result or infer a verified commit from an attempt.
        self.commit_started = True
        if self.windows:
            self._commit_windows(line)
        else:
            self._commit_posix(line)
        self.committed = True

    def _commit_posix(self, line: bytes) -> None:
        self._revalidate_posix_namespace()
        view = memoryview(line)
        while view:
            written = os.write(self.file_handle, view)
            if written <= 0:
                raise OSError("terminal receipt write")
            view = view[written:]
        os.fsync(self.file_handle)
        os.fsync(self.parent_handle)
        self._revalidate_posix_namespace()
        os.lseek(self.file_handle, 0, os.SEEK_SET)
        readback = bytearray()
        while len(readback) <= len(line):
            chunk = os.read(self.file_handle, len(line) + 1 - len(readback))
            if not chunk:
                break
            readback.extend(chunk)
        if bytes(readback) != line:
            raise OSError("terminal receipt exact readback")
        self._revalidate_posix_namespace()

    def _commit_windows(self, line: bytes) -> None:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        offset = 0
        while offset < len(line):
            chunk = line[offset : offset + 0x7FFFFFFF]
            written = wintypes.DWORD()
            buffer = ctypes.create_string_buffer(chunk)
            if not kernel32.WriteFile(
                wintypes.HANDLE(self.file_handle),
                buffer,
                len(chunk),
                ctypes.byref(written),
                None,
            ) or written.value != len(chunk):
                raise OSError(ctypes.get_last_error(), "WriteFile(receipt)")
            offset += written.value
        if not kernel32.FlushFileBuffers(wintypes.HANDLE(self.file_handle)):
            raise OSError(ctypes.get_last_error(), "FlushFileBuffers(receipt)")
        position = ctypes.c_longlong()
        if not kernel32.SetFilePointerEx(
            wintypes.HANDLE(self.file_handle), ctypes.c_longlong(0), ctypes.byref(position), 0
        ):
            raise OSError(ctypes.get_last_error(), "SetFilePointerEx(receipt)")
        buffer = ctypes.create_string_buffer(len(line) + 1)
        read = wintypes.DWORD()
        if not kernel32.ReadFile(
            wintypes.HANDLE(self.file_handle),
            buffer,
            len(line) + 1,
            ctypes.byref(read),
            None,
        ):
            raise OSError(ctypes.get_last_error(), "ReadFile(receipt)")
        if read.value != len(line) or buffer.raw[: read.value] != line:
            raise OSError("terminal receipt exact readback")

    def close(self) -> None:
        if self._close_handles is None:
            if self.file_handle < 0:
                return
            ancestors = self.ancestor_handles or (self.parent_handle,)
            self._close_handles = tuple(dict.fromkeys(
                handle for handle in (self.file_handle, *reversed(ancestors)) if handle >= 0
            ))
        pending = tuple(handle for handle in self._close_handles if handle not in self._close_attempted)
        if pending and self.windows:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL
        for handle in pending:
            # Failed close can have taken effect (including interrupted POSIX
            # close). Never retry that numeric value after possible recycling.
            self._close_attempted.add(handle)
            try:
                if self.windows:
                    if not kernel32.CloseHandle(wintypes.HANDLE(handle)):
                        raise OSError(ctypes.get_last_error(), "CloseHandle(receipt)")
                else:
                    os.close(handle)
            except BaseException as failure:
                self._close_errors += (failure,)
            else:
                if handle == self.file_handle:
                    self.file_handle = -1
                if handle == self.parent_handle:
                    self.parent_handle = -1
        if self._close_errors:
            interruption = next((error for error in self._close_errors
                                 if not isinstance(error, Exception)), None)
            raise interruption if interruption is not None else self._close_errors[0]

    def __enter__(self) -> "TerminalReceiptV1":
        return self

    def __exit__(self, _type, _value, _traceback) -> None:
        self.close()


class WindowsPrivateObjectOwnerV1:
    """One Windows owner for protected current-user-only files and directories."""

    @staticmethod
    def current_user_security_descriptor():
        import ctypes
        from ctypes import wintypes

        TOKEN_QUERY = 0x0008
        TOKEN_USER_CLASS = 1

        class SID_AND_ATTRIBUTES(ctypes.Structure):
            _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]

        class TOKEN_USER(ctypes.Structure):
            _fields_ = [("User", SID_AND_ATTRIBUTES)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        advapi32.OpenProcessToken.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.HANDLE),
        ]
        advapi32.GetTokenInformation.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        advapi32.ConvertSidToStringSidW.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(wintypes.LPWSTR),
        ]
        advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wintypes.DWORD),
        ]
        for function in (
            advapi32.OpenProcessToken,
            advapi32.GetTokenInformation,
            advapi32.ConvertSidToStringSidW,
            advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW,
        ):
            function.restype = wintypes.BOOL
        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(
            kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)
        ):
            raise OSError(ctypes.get_last_error(), "OpenProcessToken")
        sid_text = wintypes.LPWSTR()
        try:
            size = wintypes.DWORD()
            advapi32.GetTokenInformation(
                token, TOKEN_USER_CLASS, None, 0, ctypes.byref(size)
            )
            if not size.value:
                raise OSError(ctypes.get_last_error(), "GetTokenInformation(size)")
            buffer = ctypes.create_string_buffer(size.value)
            if not advapi32.GetTokenInformation(
                token, TOKEN_USER_CLASS, buffer, size, ctypes.byref(size)
            ):
                raise OSError(ctypes.get_last_error(), "GetTokenInformation")
            token_user = ctypes.cast(buffer, ctypes.POINTER(TOKEN_USER)).contents
            if not advapi32.ConvertSidToStringSidW(
                token_user.User.Sid, ctypes.byref(sid_text)
            ):
                raise OSError(ctypes.get_last_error(), "ConvertSidToStringSidW")
            sid = sid_text.value
        finally:
            if sid_text:
                kernel32.LocalFree(sid_text)
            kernel32.CloseHandle(token)
        descriptor = ctypes.c_void_p()
        sddl = f"D:P(A;;FA;;;{sid})"
        if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl, 1, ctypes.byref(descriptor), None
        ):
            raise OSError(
                ctypes.get_last_error(),
                "ConvertStringSecurityDescriptorToSecurityDescriptorW",
            )
        try:
            rendered = wintypes.LPWSTR()
            try:
                render = advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW
                render.argtypes = [
                    ctypes.c_void_p,
                    wintypes.DWORD,
                    wintypes.DWORD,
                    ctypes.POINTER(wintypes.LPWSTR),
                    ctypes.POINTER(wintypes.DWORD),
                ]
                render.restype = wintypes.BOOL
                # Match actual readback, including Windows' well-known SID aliases.
                if not render(descriptor, 1, 0x00000004, ctypes.byref(rendered), None):
                    raise OSError(
                        ctypes.get_last_error(),
                        "ConvertSecurityDescriptorToStringSecurityDescriptorW",
                    )
                expected_sddl = rendered.value
                if not expected_sddl:
                    raise OSError("empty private object DACL")
                return descriptor, expected_sddl
            finally:
                if rendered:
                    kernel32.LocalFree(rendered)
        except BaseException:
            # Until successful return, the producer still owns the descriptor.
            kernel32.LocalFree(descriptor)
            raise

    @staticmethod
    def verify_handle_dacl(handle: int, expected_sddl: str) -> None:
        import ctypes
        from ctypes import wintypes

        DACL_SECURITY_INFORMATION = 0x00000004
        SE_FILE_OBJECT = 1
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        advapi32.GetSecurityInfo.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        advapi32.GetSecurityInfo.restype = wintypes.DWORD
        advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(wintypes.DWORD),
        ]
        advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = wintypes.BOOL
        descriptor = ctypes.c_void_p()
        dacl = ctypes.c_void_p()
        status = advapi32.GetSecurityInfo(
            wintypes.HANDLE(handle),
            SE_FILE_OBJECT,
            DACL_SECURITY_INFORMATION,
            None,
            None,
            ctypes.byref(dacl),
            None,
            ctypes.byref(descriptor),
        )
        if status != 0:
            raise OSError(status, "GetSecurityInfo")
        rendered = wintypes.LPWSTR()
        try:
            if not advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW(
                descriptor,
                1,
                DACL_SECURITY_INFORMATION,
                ctypes.byref(rendered),
                None,
            ):
                raise OSError(
                    ctypes.get_last_error(),
                    "ConvertSecurityDescriptorToStringSecurityDescriptorW",
                )
            if rendered.value != expected_sddl:
                raise OSError("private object DACL mismatch")
        finally:
            if rendered:
                kernel32.LocalFree(rendered)
            if descriptor:
                kernel32.LocalFree(descriptor)

    @classmethod
    def _open_verified_handle(
        cls,
        path: Path,
        *,
        directory: bool,
        share_delete: bool = True,
        write_dac: bool = False,
    ) -> int:
        import ctypes
        from ctypes import wintypes

        READ_CONTROL = 0x00020000
        WRITE_DAC = 0x00040000
        FILE_READ_ATTRIBUTES = 0x0080
        FILE_SHARE_READ = 0x00000001
        FILE_SHARE_WRITE = 0x00000002
        FILE_SHARE_DELETE = 0x00000004
        OPEN_EXISTING = 3
        FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
        FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
        INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        kernel32.CreateFileW.restype = wintypes.HANDLE
        flags = FILE_FLAG_OPEN_REPARSE_POINT | (
            FILE_FLAG_BACKUP_SEMANTICS if directory else 0
        )
        handle = kernel32.CreateFileW(
            str(path),
            READ_CONTROL
            | FILE_READ_ATTRIBUTES
            | 0x0001
            | (WRITE_DAC if write_dac else 0),
            FILE_SHARE_READ
            | FILE_SHARE_WRITE
            | (FILE_SHARE_DELETE if share_delete else 0),
            None,
            OPEN_EXISTING,
            flags,
            None,
        )
        if handle == INVALID_HANDLE_VALUE:
            raise OSError(ctypes.get_last_error(), "CreateFileW(private-object)")
        return int(handle)

    @classmethod
    def protect_handle_and_verify(cls, handle: int) -> None:
        import ctypes
        from ctypes import wintypes

        DACL_SECURITY_INFORMATION = 0x00000004
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        ntdll = ctypes.WinDLL("ntdll")
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        descriptor, expected_sddl = cls.current_user_security_descriptor()
        ntdll.NtSetSecurityObject.argtypes = [
            wintypes.HANDLE,
            wintypes.ULONG,
            ctypes.c_void_p,
        ]
        ntdll.NtSetSecurityObject.restype = ctypes.c_long
        try:
            status = ntdll.NtSetSecurityObject(
                wintypes.HANDLE(handle),
                DACL_SECURITY_INFORMATION,
                descriptor,
            )
            if status < 0:
                raise OSError(
                    f"NtSetSecurityObject status=0x{status & 0xFFFFFFFF:08x}"
                )
            cls.verify_handle_dacl(handle, expected_sddl)
        finally:
            if descriptor:
                kernel32.LocalFree(descriptor)

    @classmethod
    def protect_and_verify(cls, path: Path, *, directory: bool) -> None:
        import ctypes
        from ctypes import wintypes

        validate_no_reparse_components(path)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = cls._open_verified_handle(
            path, directory=directory, write_dac=True
        )
        try:
            cls.protect_handle_and_verify(handle)
        finally:
            kernel32.CloseHandle(wintypes.HANDLE(handle))

    @classmethod
    def verify_existing(cls, path: Path, *, directory: bool) -> None:
        import ctypes
        from ctypes import wintypes

        validate_no_reparse_components(path)
        metadata = path.lstat()
        if (
            stat.S_ISLNK(metadata.st_mode)
            or _metadata_is_reparse(metadata)
            or (directory and not stat.S_ISDIR(metadata.st_mode))
            or (not directory and not stat.S_ISREG(metadata.st_mode))
        ):
            raise OSError("private object type")
        descriptor, expected_sddl = cls.current_user_security_descriptor()
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        handle = cls._open_verified_handle(path, directory=directory)
        try:
            cls.verify_handle_dacl(handle, expected_sddl)
        finally:
            kernel32.CloseHandle(wintypes.HANDLE(handle))
            if descriptor:
                kernel32.LocalFree(descriptor)

    @classmethod
    def ensure_directory(cls, path: Path) -> None:
        if path.exists():
            cls.verify_existing(path, directory=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.mkdir()
        try:
            cls.protect_and_verify(path, directory=True)
        except BaseException:
            try:
                path.rmdir()
            except OSError:
                pass
            raise

    @staticmethod
    def reject_named_streams(path: Path) -> None:
        import ctypes
        from ctypes import wintypes

        FindStreamInfoStandard = 0
        ERROR_HANDLE_EOF = 38
        INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

        class WIN32_FIND_STREAM_DATA(ctypes.Structure):
            _fields_ = [
                ("StreamSize", ctypes.c_longlong),
                ("cStreamName", wintypes.WCHAR * 296),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.FindFirstStreamW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.POINTER(WIN32_FIND_STREAM_DATA),
            wintypes.DWORD,
        ]
        kernel32.FindFirstStreamW.restype = wintypes.HANDLE
        kernel32.FindNextStreamW.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(WIN32_FIND_STREAM_DATA),
        ]
        kernel32.FindNextStreamW.restype = wintypes.BOOL
        kernel32.FindClose.argtypes = [wintypes.HANDLE]
        data = WIN32_FIND_STREAM_DATA()
        handle = kernel32.FindFirstStreamW(
            str(path), FindStreamInfoStandard, ctypes.byref(data), 0
        )
        if handle == INVALID_HANDLE_VALUE:
            error = ctypes.get_last_error()
            if error == ERROR_HANDLE_EOF:
                return
            raise OSError(error, "FindFirstStreamW")
        try:
            while True:
                if data.cStreamName != "::$DATA":
                    raise OSError("named stream present")
                if not kernel32.FindNextStreamW(handle, ctypes.byref(data)):
                    error = ctypes.get_last_error()
                    if error != ERROR_HANDLE_EOF:
                        raise OSError(error, "FindNextStreamW")
                    break
        finally:
            kernel32.FindClose(handle)

    @staticmethod
    def open_relative(
        parent: int, name: str, *, directory: bool, create: bool,
        security_descriptor: int | None = None,
        read_control: bool = False, collision_path: Path | None = None,
        missing_is_absent: bool = False,
    ) -> int:
        """Shared native operation; namespace/private-object policies stay callers'."""
        import ctypes
        from ctypes import wintypes
        GENERIC_READ = 0x80000000
        GENERIC_WRITE = 0x40000000
        FILE_READ_ATTRIBUTES = 0x0080
        SYNCHRONIZE = 0x00100000
        FILE_SHARE_READ = 0x00000001
        FILE_SHARE_WRITE = 0x00000002
        FILE_ATTRIBUTE_NORMAL = 0x00000080
        OBJ_CASE_INSENSITIVE = 0x00000040
        FILE_OPEN = 1
        FILE_CREATE = 2
        FILE_DIRECTORY_FILE = 0x00000001
        FILE_WRITE_THROUGH = 0x00000002
        FILE_SYNCHRONOUS_IO_NONALERT = 0x00000020
        FILE_NON_DIRECTORY_FILE = 0x00000040
        FILE_OPEN_REPARSE_POINT = 0x00200000
        STATUS_OBJECT_NAME_COLLISION = ctypes.c_long(0xC0000035).value

        class UNICODE_STRING(ctypes.Structure):
            _fields_ = [
                ("Length", wintypes.USHORT),
                ("MaximumLength", wintypes.USHORT),
                ("Buffer", wintypes.LPWSTR),
            ]
        class OBJECT_ATTRIBUTES(ctypes.Structure):
            _fields_ = [
                ("Length", wintypes.ULONG),
                ("RootDirectory", wintypes.HANDLE),
                ("ObjectName", ctypes.POINTER(UNICODE_STRING)),
                ("Attributes", wintypes.ULONG),
                ("SecurityDescriptor", ctypes.c_void_p),
                ("SecurityQualityOfService", ctypes.c_void_p),
            ]
        class IO_STATUS_BLOCK(ctypes.Structure):
            _fields_ = [
                ("Status", ctypes.c_longlong),
                ("Information", ctypes.c_size_t),
            ]

        ntdll = ctypes.WinDLL("ntdll")
        ntdll.NtCreateFile.argtypes = [
            ctypes.POINTER(wintypes.HANDLE),
            wintypes.DWORD,
            ctypes.POINTER(OBJECT_ATTRIBUTES),
            ctypes.POINTER(IO_STATUS_BLOCK),
            ctypes.c_void_p,
            wintypes.ULONG,
            wintypes.ULONG,
            wintypes.ULONG,
            wintypes.ULONG,
            ctypes.c_void_p,
            wintypes.ULONG,
        ]
        ntdll.NtCreateFile.restype = ctypes.c_long

        buffer = ctypes.create_unicode_buffer(name)
        object_name = UNICODE_STRING(
            len(name.encode("utf-16-le")),
            len(name.encode("utf-16-le")) + 2,
            ctypes.cast(buffer, wintypes.LPWSTR),
        )
        attributes = OBJECT_ATTRIBUTES(
            ctypes.sizeof(OBJECT_ATTRIBUTES),
            wintypes.HANDLE(parent),
            ctypes.pointer(object_name),
            OBJ_CASE_INSENSITIVE,
            security_descriptor,
            None,
        )
        io_status = IO_STATUS_BLOCK()
        opened = wintypes.HANDLE()
        options = FILE_OPEN_REPARSE_POINT | FILE_SYNCHRONOUS_IO_NONALERT | (
            FILE_DIRECTORY_FILE if directory else FILE_NON_DIRECTORY_FILE | FILE_WRITE_THROUGH
        )
        desired = (
            FILE_READ_ATTRIBUTES | SYNCHRONIZE
            if directory
            else GENERIC_READ | GENERIC_WRITE | SYNCHRONIZE
        )
        if read_control:
            desired |= 0x00020000
        status = ntdll.NtCreateFile(
            ctypes.byref(opened),
            desired,
            ctypes.byref(attributes),
            ctypes.byref(io_status),
            None,
            FILE_ATTRIBUTE_NORMAL,
            FILE_SHARE_READ | FILE_SHARE_WRITE if directory else 0,
            FILE_CREATE if create else FILE_OPEN,
            options,
            None,
            0,
        )
        if status < 0:
            if status == STATUS_OBJECT_NAME_COLLISION:
                raise FileExistsError(183, "NtCreateFile(receipt)", str(collision_path) if collision_path is not None else None)
            if missing_is_absent and status == ctypes.c_long(0xC0000034).value:
                raise FileNotFoundError(2, "NtCreateFile status=0xc0000034")
            raise OSError(f"NtCreateFile status=0x{status & 0xFFFFFFFF:08x}")
        return int(opened.value)



def fail(message: str, code: int = 1) -> int:
    print(f"FAIL: {message}", file=sys.stderr)
    return code


def stable_failure_id_from_exception(exc: BaseException, fallback: str) -> str:
    match = re.match(r"(E_[A-Z0-9_]{1,127})(?:\b|:)", str(exc), re.ASCII)
    return match.group(1) if match is not None else fallback


def parse_control(
    argv: list[str], *, external: bool = False, provider: str | None = None
) -> Control:
    result = Control()
    seen_values: dict[str, object] = {}
    value_flags = {
        "-promptfile": "prompt_file",
        "--prompt-file": "prompt_file",
        "--terminal-receipt": "terminal_receipt",
        "--sdk-review-binding": "sdk_review_binding",
        "--sdk-task-binding": "sdk_task_binding",
        "-ledger": "ledger",
        "--ledger": "ledger",
        "-ledgerrole": "ledger_role",
        "--ledger-role": "ledger_role",
        "-ledgerlane": "ledger_lane",
        "--ledger-lane": "ledger_lane",
        "-ledgerartifact": "ledger_artifact",
        "--ledger-artifact": "ledger_artifact",
        "-ledgercloses": "ledger_closes",
        "--ledger-closes": "ledger_closes",
        "--ledger-max-events": "ledger_max_events",
        "-ledgermaxevents": "ledger_max_events",
        "--ledger-max-bytes": "ledger_max_bytes",
        "-ledgermaxbytes": "ledger_max_bytes",
        "-timeoutsecs": "timeout_secs",
        "--timeout-secs": "timeout_secs",
        "-resultmaxbytes": "result_max_bytes",
        "--result-max-bytes": "result_max_bytes",
        "-capturemaxbytes": "capture_max_bytes",
        "--capture-max-bytes": "capture_max_bytes",
        "--kimi-capabilities-file": "kimi_capabilities_file",
        "--kimi-effort": "kimi_effort",
        "--astra-task-authorization-json": "astra_task_authorization",
    }
    if external:
        value_flags.update(
            {
                "--task-class": "task_class",
                "--role": "role",
                "--live-root": "live_root",
            }
        )
    index = 0
    while index < len(argv):
        token = argv[index]
        key = token.lower()
        if token == "--":
            result.provider_flags.extend(argv[index + 1 :])
            break
        if key == "--user-approved-launch":
            if "user_approved_launch" in seen_values:
                raise ValueError("duplicate --user-approved-launch")
            seen_values["user_approved_launch"] = True
            result.user_approved_launch = True
            index += 1
            continue
        if key in value_flags:
            if index + 1 >= len(argv):
                raise ValueError(f"{token} requires a value")
            value = argv[index + 1]
            attr = value_flags[key]
            if attr in {
                "prompt_file",
                "terminal_receipt",
                "sdk_review_binding",
                "sdk_task_binding",
                "kimi_capabilities_file",
            }:
                parsed_value: object = Path(value)
            elif attr in {"live_root"}:
                parsed_value = Path(value)
            elif attr == "timeout_secs":
                parsed_value = float(value)
                if not math.isfinite(parsed_value) or parsed_value <= 0:
                    raise ValueError(f"{token} must be a positive finite number")
            elif attr in {"result_max_bytes", "capture_max_bytes", "ledger_max_events", "ledger_max_bytes"}:
                parsed_value = int(value)
                if parsed_value <= 0:
                    raise ValueError(f"{token} must be a positive integer")
            elif attr == "astra_task_authorization":
                parsed_value = json.loads(value)
                if type(parsed_value) is not dict:
                    raise ValueError("Astra task authorization must be an object")
            elif attr == "kimi_effort":
                if provider != "kimi" or value not in {"high", "max"}:
                    raise ValueError("E_KIMI_EFFORT_INVALID")
                parsed_value = value
            elif attr == "ledger_closes":
                result.ledger_closes.append(value)
                index += 2
                continue
            else:
                parsed_value = value
            if external and attr in {"task_class", "role"} and attr in seen_values:
                raise ValueError(f"duplicate values for {token}")
            if attr in seen_values and seen_values[attr] != parsed_value:
                raise ValueError(f"conflicting values for {token}")
            seen_values[attr] = parsed_value
            setattr(result, attr, parsed_value)
            if attr == "ledger_role":
                result.ledger_role_explicit = True
            index += 2
            continue
        if result.topic is None:
            result.topic = token
        else:
            result.provider_flags.append(token)
        index += 1
    if result.sdk_review_binding is not None and result.sdk_task_binding is not None:
        raise ValueError("E_SDK_BINDING_KIND_CONFLICT")
    if provider == "copilot" and result.sdk_task_binding is None and result.sdk_review_binding is None:
        raise ValueError("E_COPILOT_SDK_BINDING_REQUIRED")
    if result.sdk_task_binding is not None and provider not in {"codex", "claude", "copilot"}:
        raise ValueError("E_SDK_TASK_PROVIDER_REQUIRED")
    if result.sdk_review_binding is not None and provider not in {"codex", "claude", "copilot"}:
        raise ValueError("E_SDK_REVIEW_PROVIDER_REQUIRED")
    if result.result_max_bytes > RESULT_MAX_BYTES_HARD:
        raise ValueError(
            f"--result-max-bytes must not exceed {RESULT_MAX_BYTES_HARD}"
        )
    if result.capture_max_bytes > CAPTURE_MAX_BYTES_HARD:
        raise ValueError(
            f"--capture-max-bytes must not exceed {CAPTURE_MAX_BYTES_HARD}"
        )
    if result.result_max_bytes > result.capture_max_bytes:
        raise ValueError("--result-max-bytes must not exceed --capture-max-bytes")
    if result.kimi_capabilities_file is not None:
        if provider is not None and provider != "kimi":
            raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
        result.kimi_capabilities = read_kimi_capability_selection(
            result.kimi_capabilities_file
        )
    if external and (not result.task_class or not result.role):
        raise ValueError(
            "E_EXTERNAL_DISPATCH_POLICY_DENIED: --task-class and --role are required"
        )
    return result


def validate_topic(topic: str | None) -> str:
    if (
        not topic
        or len(topic) > 64
        or ".." in topic
        or INVALID_SLUG.search(topic)
    ):
        raise ValueError(
            f"invalid TopicSlug {topic!r} - must be 1-64 chars and exclude '..', "
            "path separators, drive/ADS separators, and Windows-invalid filename chars"
        )
    return topic


def _bounded_launch_flag_tokens(flags: object) -> tuple[str, ...]:
    """Freeze one bounded argv vector before provider grammar validation."""

    if not isinstance(flags, (list, tuple)) or len(flags) > LAUNCH_FLAGS_MAX_COUNT:
        raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_INVALID")
    frozen: list[str] = []
    total = 0
    for token in flags:
        if not isinstance(token, str) or "\x00" in token or "\r" in token or "\n" in token:
            raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_INVALID")
        encoded = token.encode("utf-8", errors="strict")
        total += len(encoded)
        if len(encoded) > LAUNCH_FLAGS_MAX_TOKEN_BYTES or total > LAUNCH_FLAGS_MAX_TOTAL_BYTES:
            raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_INVALID")
        frozen.append(token)
    return tuple(frozen)


def normalize_launch_profile(
    provider: str, flags: object
) -> tuple[tuple[str, ...], str, str]:
    """Validate the closed non-sensitive flag grammar and derive its profile."""

    frozen = _bounded_launch_flag_tokens(flags)
    if provider == "copilot":
        # These are wrapper SDK selectors, never native CLI launch arguments.
        values = {}
        if len(frozen) != 4:
            raise ValueError("E_COPILOT_SDK_PROFILE_REQUIRED")
        for name, value in zip(frozen[::2], frozen[1::2]):
            if name not in {"--model", "--effort"} or name in values:
                raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
            values[name] = value
        if (_MODEL_TOKEN.fullmatch(values.get("--model", "")) is None
                or values.get("--effort") not in EFFORTS):
            raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
        return frozen, values["--model"], values["--effort"]
    if provider == "kimi":
        if frozen:
            raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
        return frozen, "kimi-code/k3", "unsupported"
    if provider not in {"codex", "claude"}:
        raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_INVALID")

    model = ""
    effort = ""
    index = 0
    while index < len(frozen):
        token = frozen[index]
        if provider == "codex":
            if token == "--model" and index + 1 < len(frozen):
                value = frozen[index + 1]
                if _MODEL_TOKEN.fullmatch(value) is None:
                    raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
                model = value
                index += 2
                continue
            if token == "-c" and index + 1 < len(frozen):
                matched = re.fullmatch(
                    r'model_reasoning_effort="?(low|medium|high|xhigh|max)"?',
                    frozen[index + 1],
                )
                if matched is None:
                    raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
                effort = matched.group(1)
                index += 2
                continue
            if token == "--sandbox" and index + 1 < len(frozen):
                if frozen[index + 1] not in _CODEX_SANDBOXES:
                    raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
                index += 2
                continue
            raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")

        if token == "-p":
            index += 1
            continue
        if token == "--model" and index + 1 < len(frozen):
            value = frozen[index + 1]
            if _MODEL_TOKEN.fullmatch(value) is None:
                raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
            model = value
            index += 2
            continue
        if token == "--effort" and index + 1 < len(frozen):
            value = frozen[index + 1]
            if value not in EFFORTS:
                raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
            effort = value
            index += 2
            continue
        if token in {"--input-format", "--output-format"} and index + 1 < len(frozen):
            if frozen[index + 1] not in _CLAUDE_IO_FORMATS:
                raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
            index += 2
            continue
        if token == "--permission-mode" and index + 1 < len(frozen):
            if frozen[index + 1] not in _CLAUDE_PERMISSION_MODES:
                raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
            index += 2
            continue
        if token in {
            "--tools", "--allowedTools", "--allowed-tools",
            "--disallowedTools", "--disallowed-tools",
        } and index + 1 < len(frozen):
            value = frozen[index + 1]
            if not (token == "--tools" and value == "") and _CLAUDE_TOOL_LIST.fullmatch(value) is None:
                raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
            index += 2
            continue
        if token == "--setting-sources" and index + 1 < len(frozen):
            if frozen[index + 1] != "user":
                raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
            index += 2
            continue
        raise ValueError("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
    return frozen, model, effort


def normalize_launch_flags(provider: str, flags: object) -> tuple[str, ...]:
    return normalize_launch_profile(provider, flags)[0]


def resolved_profile(
    provider: str, flags: list[str], *, kimi_effort: str = "high", runtime_namespace: Path | None = None
) -> tuple[list[str], str, str]:
    """Freeze explicit flags; empty Codex flags express a catalogue preference, not a host observation."""
    if provider == "kimi":
        if flags or kimi_effort not in {"high", "max"}:
            raise ValueError(
                "E_KIMI_PROFILE_FIXED: Kimi 1.x accepts no caller-supplied provider flags"
            )
        return [], "kimi-code/k3", kimi_effort
    if provider == "copilot":
        frozen, model, effort = normalize_launch_profile(provider, flags)
        return list(frozen), model, effort
    if not flags:
        flags = (
            ["--model", _load_model_launch_policy(runtime_namespace=runtime_namespace).latest_external_sol("xhigh"),
             "-c", "model_reasoning_effort=xhigh"]
            if provider == "codex"
            else [
                "-p",
                "--output-format",
                "text",
                "--model",
                "opus",
                "--effort",
                "xhigh",
            ]
        )
    if provider == "claude" and any(
        token in {"--setting-sources", "--settings"}
        or token.startswith("--setting-sources=")
        or token.startswith("--settings=")
        for token in flags
    ):
        raise ValueError(
            "E_EXTERNAL_PROVIDER_SETTINGS_OVERRIDE: automated Claude settings are fixed"
        )
    if provider == "claude":
        flags = [*flags, "--setting-sources", "user"]
    try:
        frozen, model, effort = normalize_launch_profile(provider, flags)
    except ValueError:
        raise
    if not model or not effort:
        example = (
            "--model <selected-model-id> -c model_reasoning_effort=xhigh"
            if provider == "codex"
            else "-p --output-format text --model opus --effort xhigh"
        )
        raise ValueError(
            f"A12 violation - resolved {provider} flags carry no explicit model "
            f"and/or effort. Pass the FULL per-profile flag set, e.g.: {example}"
        )
    return list(frozen), model, effort




def _lexically_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _external_role_taxonomy() -> tuple[set[str], set[str], set[str], set[str]]:
    """Load the dedicated complete taxonomy without executing another policy owner."""

    try:
        script = Path(__file__).resolve()
        source_candidate = script.parent.parent / "shared" / EXTERNAL_ROLE_TAXONOMY_NAME
        taxonomy_path = (
            source_candidate
            if script == script.parent.parent / "scripts" / script.name
            and source_candidate.is_file()
            else script.with_name(EXTERNAL_ROLE_TAXONOMY_NAME)
        )
        validate_no_reparse_components(taxonomy_path)
        metadata = taxonomy_path.lstat()
        if (
            not stat.S_ISREG(metadata.st_mode)
            or stat.S_ISLNK(metadata.st_mode)
            or _metadata_is_reparse(metadata)
        ):
            raise ValueError("taxonomy is not ordinary")
        descriptor = os.open(
            taxonomy_path,
            os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0),
        )
        try:
            opened = os.fstat(descriptor)
            if (opened.st_dev, opened.st_ino, opened.st_mode) != (
                metadata.st_dev,
                metadata.st_ino,
                metadata.st_mode,
            ):
                raise ValueError("taxonomy identity changed")
            payload = os.read(descriptor, EXTERNAL_ROLE_TAXONOMY_MAX_BYTES + 1)
        finally:
            os.close(descriptor)
        if len(payload) > EXTERNAL_ROLE_TAXONOMY_MAX_BYTES:
            raise ValueError("taxonomy exceeds byte limit")
        if hashlib.sha256(payload).hexdigest() != EXTERNAL_ROLE_TAXONOMY_SHA256:
            raise RuntimeError("E_EXTERNAL_PROVENANCE_ROLE_TAXONOMY_INTEGRITY")
        document = json.loads(payload.decode("utf-8", errors="strict"))
        if not isinstance(document, dict) or set(document) != {"schemaVersion", "roles"}:
            raise ValueError("taxonomy shape")
        if document["schemaVersion"] != 1 or not isinstance(document["roles"], dict):
            raise ValueError("taxonomy version")
        mapping = document["roles"]
        if any(
            not isinstance(role, str)
            or not role
            or lane not in {"consultant", "external-worker", "external-reviewer", "none"}
            for role, lane in mapping.items()
        ):
            raise ValueError("taxonomy membership")
        roles = set(mapping)
        reviewers = {role for role, lane in mapping.items() if lane == "external-reviewer"}
        workers = {role for role, lane in mapping.items() if lane == "external-worker"}
        unsupported = {role for role, lane in mapping.items() if lane == "none"}
        if {role for role, lane in mapping.items() if lane == "consultant"} != {"consultant"}:
            raise ValueError("taxonomy consultant lane")
    except RuntimeError as exc:
        if str(exc) == "E_EXTERNAL_PROVENANCE_ROLE_TAXONOMY_INTEGRITY":
            raise ValueError(str(exc)) from exc
        raise
    except (
        AttributeError,
        KeyError,
        OSError,
        TypeError,
        ValueError,
        UnicodeDecodeError,
        json.JSONDecodeError,
    ) as exc:
        raise ValueError("E_EXTERNAL_PROVENANCE_ROLE_INVALID: role taxonomy") from exc
    return roles, reviewers, workers, unsupported


def external_role_provenance(control: Control, provider: str) -> ExternalRoleProvenance:
    """Freeze S3 role provenance before external side effects begin."""

    roles, reviewers, workers, unsupported = _external_role_taxonomy()
    if provider in {"codex", "claude"} and not control.ledger_role_explicit:
        return ExternalRoleProvenance("none", "none")
    assigned = control.ledger_role if control.ledger_role_explicit else "none"
    if assigned not in roles:
        raise ValueError("E_EXTERNAL_PROVENANCE_ROLE_INVALID: assigned role")
    if assigned in unsupported:
        raise ValueError("E_EXTERNAL_PROVENANCE_ROLE_UNSUPPORTED: assigned role")
    if assigned == "consultant":
        execution = "consultant"
    elif assigned in reviewers:
        execution = "external-reviewer"
    elif assigned in workers:
        execution = "external-worker"
    else:
        execution = "none"
    return ExternalRoleProvenance(assigned, execution)


def _load_model_launch_policy(*, runtime_namespace: Path | None = None):
    """Load captured policy bytes beside the selected logical module namespace."""
    script = Path(os.path.abspath(__file__))
    namespace = script.parent if runtime_namespace is None else Path(runtime_namespace)
    if not namespace.is_absolute():
        raise ValueError("E_MODEL_LAUNCH_NAMESPACE_INVALID: selected namespace must be absolute")
    participant = namespace / "provider_prompt.py"
    selected = namespace / "model_routing" / "launch_policy.py"
    def association(path):
        value = path.lstat()
        linked = stat.S_ISLNK(value.st_mode) or bool(getattr(value, "st_file_attributes", 0) & 0x400)
        if linked and not (stat.S_ISLNK(value.st_mode) or getattr(value, "st_reparse_tag", None) in {
            getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C),
            getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003),
        }):
            raise ValueError("unsupported selected companion link")
        return (value.st_dev, value.st_ino, value.st_mode,
                getattr(value, "st_file_attributes", 0), os.readlink(path) if linked else None)
    try:
        paths = (script, participant, *reversed(selected.parents), selected)
        witnessed = tuple((path, association(path)) for path in paths)
        # Native identity correlates the actual P participant with the selected
        # namespace; it does not grant trust, task authority or user agreement.
        if _ledger_file_identity(participant.resolve(strict=True)) != _ledger_file_identity(script.resolve(strict=True)):
            raise ValueError("actual provider runtime is outside the selected namespace")
        resolved = selected.resolve(strict=True)
        identity = _ledger_file_identity(resolved)
        payload = resolved.read_bytes()
        if _ledger_file_identity(resolved) != identity:
            raise ValueError("selected companion changed while reading")
        def assert_current():
            if any(association(path) != identity for path, identity in witnessed):
                raise ValueError("selected companion association changed")
            if selected.resolve(strict=True) != resolved:
                raise ValueError("selected companion target changed")
            if _ledger_file_identity(resolved) != identity or resolved.read_bytes() != payload:
                raise ValueError("selected companion bytes changed")

        assert_current()
        spec = importlib.util.spec_from_file_location("_orchestrarium_model_launch_policy", selected)
        if spec is None or spec.loader is None:
            raise ValueError("selected companion cannot be loaded")
        module = importlib.util.module_from_spec(spec)
        exec(compile(payload, str(selected), "exec"), module.__dict__)
        assert_current()
        return module
    except (OSError, ValueError, ImportError, SyntaxError) as exc:
        raise ValueError("E_MODEL_LAUNCH_POLICY_UNAVAILABLE: complete the selected logical runtime package") from exc


def _load_external_dispatch_resolver() -> object:
    """Load only the ordinary resolver sibling paired with this wrapper."""

    resolver_path = Path(__file__).resolve().with_name("resolve-agents-mode.py")
    try:
        validate_no_reparse_components(resolver_path)
        metadata = resolver_path.lstat()
        if (
            not stat.S_ISREG(metadata.st_mode)
            or stat.S_ISLNK(metadata.st_mode)
            or _metadata_is_reparse(metadata)
        ):
            raise ValueError("resolver is not ordinary")
        spec = importlib.util.spec_from_file_location(
            "_orchestrarium_external_dispatch_resolver", resolver_path
        )
        if spec is None or spec.loader is None:
            raise ValueError("resolver cannot load")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
        finally:
            sys.modules.pop(spec.name, None)
        if not callable(getattr(module, "resolve_external_dispatch", None)):
            raise ValueError("resolver API")
        return module
    except Exception:
        raise ValueError("E_EXTERNAL_DISPATCH_POLICY_DENIED") from None


def _policy_bound_external_control(
    provider: str, control: Control
) -> tuple[Control, dict[str, object]]:
    """Bind an eligible route without deriving any launch permission from it."""

    if not control.task_class or not control.role:
        raise ValueError("E_EXTERNAL_DISPATCH_POLICY_DENIED")
    if control.ledger_role_explicit and control.ledger_role != control.role:
        raise ValueError("E_EXTERNAL_DISPATCH_POLICY_DENIED")
    try:
        resolver = _load_external_dispatch_resolver()
        decision = resolver.resolve_external_dispatch(
            provider, control.task_class, control.role
        )
    except Exception:
        raise ValueError("E_EXTERNAL_DISPATCH_POLICY_DENIED") from None
    if not isinstance(decision, dict) or set(decision) != _EXTERNAL_DISPATCH_DECISION_FIELDS:
        raise ValueError("E_EXTERNAL_DISPATCH_POLICY_DENIED")
    # A v1 success claimed authority. Never reinterpret it as a current decision.
    if (type(decision["schemaVersion"]) is not int or decision["schemaVersion"] != 2
            or decision["executionAuthorized"] is not False):
        raise ValueError("E_EXTERNAL_DISPATCH_CONTRACT_MISMATCH")
    if (
        decision.get("provider") != provider
        or decision.get("taskClass") != control.task_class
        or decision.get("role") != control.role
        or decision.get("status") != "external-eligible"
        or decision.get("mutationClass") not in {"read-only", "bounded-write"}
        or decision.get("finalAuthorizingRole") is not False
        or decision.get("independentVerification") is not True
        or decision.get("fallback") != "none"
        or decision.get("stableId") is not None
    ):
        raise ValueError("E_EXTERNAL_DISPATCH_POLICY_DENIED")
    admitted = replace(control, ledger_role=control.role, ledger_role_explicit=True)
    if decision["mutationClass"] == "bounded-write":
        try:
            provenance = external_role_provenance(admitted, provider)
        except ValueError:
            raise ValueError("E_EXTERNAL_DISPATCH_POLICY_DENIED") from None
        if (
            provider != "kimi"
            or provenance.execution_role != "external-worker"
            or admitted.provider_flags
        ):
            raise ValueError("E_EXTERNAL_DISPATCH_POLICY_DENIED")
    return admitted, decision


def external_execution_provenance(
    control: Control,
    *,
    topic: str,
    provider: str,
    model: str,
    effort: str,
    launch_flags: tuple[str, ...],
    role_provenance: ExternalRoleProvenance,
    dispatch_decision: dict[str, object],
) -> ExecutionProvenance:
    """Freeze every external provenance field before prompt/capture side effects."""

    mapping_loss = dispatch_decision.get("effortMappingLoss")
    if not isinstance(mapping_loss, str) or not mapping_loss:
        raise ValueError("E_EXTERNAL_PROVENANCE_INVALID")
    dispatch_id = f"dispatch-{secrets.token_hex(16)}"
    evidence_id = f"evidence-{secrets.token_hex(16)}"
    return ExecutionProvenance(
        work_item=(Path(control.ledger).name if control.ledger else f"untracked:{topic}"),
        assigned_internal_role=role_provenance.assigned_role,
        provider=provider,
        model=model,
        effort=effort,
        launch_flags=launch_flags,
        artifact_identity=control.ledger_artifact or f"topic:{topic}",
        external_dispatch_id=dispatch_id,
        external_evidence_run_id=evidence_id,
        effort_mapping_loss=mapping_loss,
    )


def require_exact_execution_provenance(
    expected: ExecutionProvenance, supplied: ExecutionProvenance
) -> ExecutionProvenance:
    """Reject any full-field provenance drift before an external terminal sink."""

    if expected.payload() != supplied.payload():
        raise ValueError("E_EXTERNAL_PROVENANCE_MISMATCH")
    return expected


def _prevalidate_policy_bound_external_launch(
    provider: str, argv: list[str]
) -> PolicyBoundLaunch:
    control = parse_control(argv, external=True, provider=provider)
    topic = validate_topic(control.topic)
    if control.ledger_closes:
        raise ValueError(
            "E_EXTERNAL_CLOSES_FORBIDDEN: external provider results cannot close ledger runs"
        )
    control, decision = _policy_bound_external_control(provider, control)
    flags, model, effort = resolved_profile(
        provider, control.provider_flags, kimi_effort=control.kimi_effort
    )
    role_provenance = external_role_provenance(control, provider)
    return PolicyBoundLaunch(
        control,
        topic,
        tuple(flags),
        model,
        effort,
        role_provenance,
        external_execution_provenance(
            control,
            topic=topic,
            provider=provider,
            model=model,
            effort=effort,
            launch_flags=tuple(flags),
            role_provenance=role_provenance,
            dispatch_decision=decision,
        ),
    )




def require_transport_projection_parity() -> None:
    validator_path = Path(__file__).resolve().with_name(
        "validate-provider-prompt-projections.py"
    )
    if not validator_path.is_file():
        raise ValueError(
            "E_TRANSPORT_PROJECTION_PARITY: projection validator is missing"
        )
    spec = importlib.util.spec_from_file_location(
        "_orchestrarium_transport_projection_validator", validator_path
    )
    if spec is None or spec.loader is None:
        raise ValueError(
            "E_TRANSPORT_PROJECTION_PARITY: projection validator cannot load"
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        # This runtime helper validates only the local packed source set.  It
        # must not infer a project/global installation or cross into HOME.
        source_root = validator_path.parent.parent
        module.validate_source_manifest(
            source_root / "shared" / "provider-prompt-projections.v1.json",
            source_root,
        )
    except Exception as exc:
        detail = str(exc)
        if not detail.startswith("E_TRANSPORT_PROJECTION_PARITY:"):
            detail = f"E_TRANSPORT_PROJECTION_PARITY: {detail}"
        raise ValueError(detail) from exc


def _command_from_path(path: str, provenance: str) -> ResolvedProviderCommand | None:
    candidate = Path(path).expanduser()
    discovered = candidate if provenance == "explicit-absolute-binding" else shutil.which(path)
    if not discovered:
        return None
    try:
        target = Path(discovered).resolve(strict=True)
    except OSError:
        return None
    if not target.is_file():
        return None
    suffix = target.suffix.lower()
    if suffix == ".py":
        try:
            interpreter = Path(sys.executable).expanduser().resolve(strict=True)
        except OSError:
            return None
        command = (str(interpreter), str(target))
    elif suffix in {".ps1", ".cmd", ".bat", ".sh"}:
        return None
    else:
        command = (str(target),)
    return ResolvedProviderCommand(command, target, provenance)


def resolve_provider_command(provider: str) -> ResolvedProviderCommand | None:
    # Kimi uses one fixed per-user absolute location. It never inherits a
    # caller's PATH or KIMI_BIN selection.
    if provider == "kimi":
        return None
    if provider == "copilot":
        requested = os.environ.get("COPILOT_CLI_PATH")
        if not requested or not Path(requested).is_absolute():
            return None
        return _command_from_path(requested, "explicit-absolute-binding")
    environment_key = {
        "codex": "CODEX_BIN",
        "claude": "CLAUDE_BIN",
    }.get(provider)
    if environment_key is None:
        return None
    requested = os.environ.get(environment_key)
    names = [requested] if requested else [provider, f"{provider}.exe", f"{provider}.cmd"]
    for name in names:
        if name:
            requested_path = Path(name).expanduser()
            provenance = (
                "explicit-absolute-binding"
                if requested is not None and requested_path.is_absolute()
                else "path-discovery"
            )
            command = _command_from_path(name, provenance)
            if command:
                return command
    return None


def _physical_repository_root(query_cwd: Path) -> Path | None:
    physical_cwd = query_cwd.resolve(strict=True)
    for candidate in (physical_cwd, *physical_cwd.parents):
        if os.path.lexists(candidate / ".git"):
            return candidate
    return None


def _reject_repository_path_discovery(
    resolution: ResolvedProviderCommand, query_cwd: Path
) -> None:
    repository_root = _physical_repository_root(query_cwd)
    if repository_root is None:
        return
    if len(resolution.command) > 1:
        interpreter = Path(resolution.command[0])
        try:
            interpreter.relative_to(repository_root)
        except ValueError:
            pass
        else:
            raise ValueError(
                f"{E_EXTERNAL_PROVIDER_REPOSITORY_EXECUTABLE}: "
                "provider interpreter is inside the active repository"
            )
    if resolution.provenance != "path-discovery":
        return
    try:
        resolution.target.relative_to(repository_root)
    except ValueError:
        return
    raise ValueError(
        f"{E_EXTERNAL_PROVIDER_REPOSITORY_EXECUTABLE}: "
        "PATH-discovered provider executable is inside the active repository"
    )


def _kimi_runtime_root() -> Path:
    """Return the fixed global Codex state owner; never use ambient temp."""

    home = Path(os.environ.get("USERPROFILE") or Path.home())
    if not home.is_absolute():
        raise ValueError("E_KIMI_RUNTIME_STATE_INVALID")
    root = Path(os.path.abspath(home / ".codex" / "orchestrarium-runtime" / "kimi"))
    validate_no_reparse_components(root)
    return root


def _kimi_user_home() -> Path:
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    if not home.is_absolute():
        raise ValueError("E_KIMI_RUNTIME_STATE_INVALID")
    return Path(os.path.abspath(home))


def _fixed_kimi_executable(home: Path) -> Path:
    absolute_home = Path(os.path.abspath(home))
    if not home.is_absolute() or absolute_home != home:
        raise ValueError("E_KIMI_ENROLLMENT_INVALID: fixed executable path")
    return absolute_home / ".kimi-code" / "bin" / "kimi.exe"


def enroll_kimi_executable(
    home: Path,
    runtime_root: Path,
    *,
    dry_run: bool,
    offline_policy: str | None = None,
) -> None:
    """Compatibility alias for the optional non-writing readiness diagnostic."""

    if offline_policy is not None:
        raise ValueError("E_KIMI_OFFLINE_POLICY_OBSOLETE")
    _ = runtime_root, dry_run
    _diagnose_kimi_readiness(home)


def replace_kimi_enrollment(
    home: Path,
    runtime_root: Path,
    *,
    dry_run: bool,
    offline_policy: str | None = None,
) -> None:
    """Compatibility alias for the optional non-writing readiness diagnostic."""

    enroll_kimi_executable(
        home,
        runtime_root,
        dry_run=dry_run,
        offline_policy=offline_policy,
    )


def _resolved_fixed_kimi_command(home: Path) -> ResolvedProviderCommand:
    resolution = _command_from_path(
        str(_fixed_kimi_executable(home)), "explicit-absolute-binding"
    )
    if resolution is None or len(resolution.command) != 1:
        raise ValueError(
            "E_KIMI_EXECUTABLE_UNAVAILABLE: install Kimi Code in its standard user location"
        )
    return resolution


def _resolve_enrolled_kimi_launch(
) -> tuple[list[str], ExecutableBindingV1 | None]:
    """Resolve the fixed Kimi executable without enrollment or online state."""

    resolution = _resolved_fixed_kimi_command(_kimi_user_home())
    return list(resolution.command), None


def _default_kimi_readiness_probe(
    resolution: ResolvedProviderCommand, argv: tuple[str, ...]
) -> bytes:
    runner = ProcessRunnerV1()
    try:
        with tempfile.TemporaryDirectory(prefix="orchestrarium-kimi-readiness-") as temporary:
            private_home = Path(temporary).resolve()
            environment = dict(
                resolve_provider_auth_configuration("kimi").child_environment
            )
            environment["KIMI_CODE_HOME"] = str(private_home)
            if os.name == "nt" and not (
                environment.get("SYSTEMROOT") or environment.get("SystemRoot")
            ):
                raise ValueError("E_KIMI_READINESS_DIAGNOSTIC_FAILED")
            sink = runner.mint_memory_capture_sink()
            executable = Path(resolution.command[0])
            request = ProcessRequestV1(
                schema_version=1,
                argv=(*resolution.command, *argv),
                resolved_executable=executable,
                cwd=str(private_home),
                environment=tuple(
                    EnvironmentRowV1(name, value)
                    for name, value in environment.items()
                ),
                stdin_bytes=None,
                deadline_monotonic=time.monotonic() + 10.0,
                capture_policy=CapturePolicyV1(
                    "kimi-readiness-v1", KIMI_READINESS_MAX_BYTES, 0, 0, 4096
                ),
                capture_sink_binding=sink,
                settle_policy=SettlePolicyV1(5.0),
                windows_argv_profile_id=KIMI_WINDOWS_PROFILE_V1.probe_profile_id,
            )
            result = runner.run(request)
            stdout = sink.bytes_for("stdout")
            stderr = sink.bytes_for("stderr")
            if (
                result.outcome != "success"
                or result.target_exit_code != 0
                or not result.resources_closed
                or not result.tree.tree_empty
                or stderr
                or len(stdout) > KIMI_READINESS_MAX_BYTES
            ):
                raise ValueError("E_KIMI_READINESS_DIAGNOSTIC_FAILED")
            return stdout
    except (OSError, ProcessSupervisionError, ValueError) as exc:
        if str(exc) == "E_KIMI_READINESS_DIAGNOSTIC_FAILED":
            raise
        raise ValueError("E_KIMI_READINESS_DIAGNOSTIC_FAILED") from exc
    finally:
        runner.close()


def _help_option_block(help_text: str, option: str) -> str:
    match = re.search(re.escape(option) + r"(?![A-Za-z0-9-])", help_text)
    if match is None:
        return ""
    following = help_text[match.end():]
    next_option = re.search(r"\n\s*--[A-Za-z0-9]", following)
    return help_text[match.start():match.end() + (next_option.start() if next_option else len(following))]


def _kimi_capability_readiness_report(
    resolution: ResolvedProviderCommand, version_text: str, help_text: str
) -> dict[str, object]:
    output_block = _help_option_block(help_text, "--output-format").casefold()
    mcp_options = ("--mcp-config-file", "--mcp-config")
    mcp_blocks = {
        option: _help_option_block(help_text, option).casefold()
        for option in mcp_options
    }
    present_mcp_options = [
        option for option in mcp_options if mcp_blocks[option]
    ]
    repeat_markers = ("repeatable", "multiple times", "can be repeated")
    default_none_markers = ("default: none", "defaults to none", "default none")
    repeatable = bool(present_mcp_options) and all(
        any(marker in mcp_blocks[option] for marker in repeat_markers)
        for option in present_mcp_options
    )
    no_default = bool(present_mcp_options) and all(
        any(marker in mcp_blocks[option] for marker in default_none_markers)
        for option in present_mcp_options
    )
    help_bytes = help_text.encode("utf-8")
    return {
        "schemaVersion": 1,
        "kind": "kimi-capability-readiness",
        "version": version_text,
        "command": list(resolution.command),
        "launchEnvironment": {
            "KIMI_CODE_EXPERIMENTAL_FLAG": "1",
            "KIMI_CODE_NO_AUTO_UPDATE": "1",
            "DO_NOT_TRACK": "1",
            "isolatedKimiCodeHome": True,
        },
        "help": {
            "bytes": len(help_bytes),
            "sha256": hashlib.sha256(help_bytes).hexdigest(),
            "text": help_text,
        },
        "support": {
            "structuredOutput": {
                "outputFormatFlag": bool(output_block),
                "streamJsonValue": "stream-json" in output_block,
                "supported": bool(output_block) and "stream-json" in output_block,
            },
            "selectedMcpConfiguration": {
                "flags": present_mcp_options,
                "repeatable": repeatable,
                "noDefaultConfig": no_default,
                "supported": (
                    present_mcp_options == list(mcp_options)
                    and repeatable
                    and no_default
                ),
            },
            "independentChildControls": {
                "agentFileFlag": bool(_help_option_block(help_text, "--agent-file")),
                "toolsField": False,
                "subagentsField": False,
                "defaultToolsDisabled": True,
                "defaultChildrenDisabled": True,
                "runtimeVerified": False,
            },
        },
    }


def _diagnose_kimi_readiness(
    home: Path, *, probe_runner=None, include_capabilities: bool = False
) -> list[str] | dict[str, object]:
    resolution = _resolved_fixed_kimi_command(home)
    probe = probe_runner or _default_kimi_readiness_probe
    try:
        version = probe(resolution, ("--version",))
        help_output = probe(resolution, ("--help",))
        version_text = version.decode("utf-8", errors="strict").strip()
        help_text = help_output.decode("utf-8", errors="strict")
        if not version_text or any(
            flag not in help_text for flag in KIMI_REQUIRED_HELP_FLAGS
        ):
            raise ValueError("E_KIMI_READINESS_DIAGNOSTIC_FAILED")
    except (OSError, UnicodeError, ValueError) as exc:
        if str(exc).startswith("E_KIMI_EXECUTABLE_UNAVAILABLE"):
            raise
        if str(exc) == "E_KIMI_READINESS_DIAGNOSTIC_FAILED":
            raise
        raise ValueError("E_KIMI_READINESS_DIAGNOSTIC_FAILED") from exc
    if include_capabilities:
        return _kimi_capability_readiness_report(
            resolution, version_text, help_text
        )
    return list(resolution.command)


def verify_kimi_enrollment() -> list[str]:
    """Compatibility alias for the optional non-writing readiness diagnostic."""

    return _diagnose_kimi_readiness(_kimi_user_home())



def _truthy(value: str | None) -> bool:
    return bool(value and value.lower() in {"1", "true", "yes"})


def _read_settings_object(path: Path, label: str) -> dict[str, object]:
    """Read one bounded ordinary settings file through an identity-bound handle."""

    try:
        candidate = Path(os.path.abspath(path))
        validate_no_reparse_components(candidate)
        before = candidate.lstat()
        if (
            not stat.S_ISREG(before.st_mode)
            or stat.S_ISLNK(before.st_mode)
            or _metadata_is_reparse(before)
        ):
            raise ValueError("settings file type")
        descriptor = os.open(
            candidate,
            os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0),
        )
        with os.fdopen(descriptor, "rb") as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino, opened.st_mode) != (
                before.st_dev,
                before.st_ino,
                before.st_mode,
            ):
                raise ValueError("settings identity changed")
            raw = stream.read(SETTINGS_SNAPSHOT_MAX_BYTES + 1)
    except (OSError, ValueError) as exc:
        raise ValueError(
            f"E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE: {label}"
        ) from exc
    if len(raw) > SETTINGS_SNAPSHOT_MAX_BYTES:
        raise ValueError(
            f"E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE: {label}"
        )
    try:
        parsed = json.loads(raw.decode("utf-8", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE: {label}"
        ) from exc
    if not isinstance(parsed, dict):
        raise ValueError(
            f"E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE: {label}"
        )
    return parsed


def _claude_user_settings_surface(
    environment: dict[str, str],
) -> ClaudeUserSettingsSurface:
    configured = environment.get("CLAUDE_CONFIG_DIR")
    if configured:
        user_root = Path(configured)
        forwarded = configured
    else:
        home_key = "USERPROFILE" if _claude_settings_os_name() == "nt" else "HOME"
        home = environment.get(home_key)
        user_root = Path(home) if home else Path("")
        forwarded = None
    try:
        if not user_root.is_absolute():
            raise ValueError("relative")
        validate_no_reparse_components(user_root)
        metadata = user_root.lstat()
        if not stat.S_ISDIR(metadata.st_mode) or _metadata_is_reparse(metadata):
            raise ValueError("type")
    except (OSError, ValueError) as exc:
        raise ValueError(
            "E_EXTERNAL_PROVIDER_CLAUDE_SETTINGS_SURFACE_UNAVAILABLE"
        ) from exc
    settings_root = user_root if configured else user_root / ".claude"
    if os.path.lexists(settings_root):
        try:
            validate_no_reparse_components(settings_root)
            settings_metadata = settings_root.lstat()
            if not stat.S_ISDIR(settings_metadata.st_mode) or _metadata_is_reparse(
                settings_metadata
            ):
                raise ValueError("settings root type")
        except (OSError, ValueError) as exc:
            raise ValueError(
                "E_EXTERNAL_PROVIDER_CLAUDE_SETTINGS_SURFACE_UNAVAILABLE"
            ) from exc
    return ClaudeUserSettingsSurface(
        user_root, settings_root / "settings.json", forwarded
    )


def _claude_settings_os_name() -> str:
    return os.name


def _refuse_api_key_helper(surface: ClaudeUserSettingsSurface) -> None:
    """Reject the selected user helper without executing or interpreting it."""

    if not os.path.lexists(surface.settings_path):
        return
    settings = _read_settings_object(surface.settings_path, "user settings")
    if "apiKeyHelper" not in settings:
        return
    raise ValueError("E_EXTERNAL_PROVIDER_API_KEY_HELPER_UNSUPPORTED")


def _child_environment_baseline(environment: dict[str, str]) -> dict[str, str]:
    return {
        name: value
        for name in _NONSECRET_CHILD_ENV_NAMES
        if (value := environment.get(name))
    }


def _copy_provider_path_control(
    child: dict[str, str], source: dict[str, str], name: str, expected: str
) -> None:
    value = source.get(name)
    if not value:
        return
    path = Path(value)
    try:
        if not path.is_absolute():
            raise ValueError("relative")
        validate_no_reparse_components(path)
        metadata = path.lstat()
        expected_type = stat.S_ISREG if expected == "file" else stat.S_ISDIR
        if not expected_type(metadata.st_mode) or _metadata_is_reparse(metadata):
            raise ValueError("type")
        if expected == "file":
            descriptor = os.open(
                path,
                os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0),
            )
            try:
                opened = os.fstat(descriptor)
                if (opened.st_dev, opened.st_ino, opened.st_mode) != (
                    metadata.st_dev,
                    metadata.st_ino,
                    metadata.st_mode,
                ):
                    raise ValueError("identity")
            finally:
                os.close(descriptor)
    except (OSError, ValueError) as exc:
        raise ValueError(
            "E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE: path control"
        ) from exc
    child[name] = value


def claude_programmatic_auth_mode_supported(mode: str) -> bool:
    """Classify supported API/cloud transport without reading credentials.

    This is route eligibility, not proof of account access or spending consent.
    The legacy CLI subscription override is deliberately not a programmatic route.
    """
    return (
        type(mode) is str
        and mode in {"claude-direct", "claude-bedrock", "claude-vertex"}
        and mode in PROVIDER_AUTH_SECRET_ENV_KEYS_V1
        and mode in PROVIDER_AUTH_CONTROL_ENV_KEYS_V1
    )


def _validate_copilot_byok_endpoint(value: str) -> None:
    """One explicit HTTPS OpenAI-compatible root, with no URL credentials."""
    from urllib.parse import urlsplit

    try:
        if type(value) is not str or not re.fullmatch(
            r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[A-Za-z0-9_~-]+)*/?", value,
        ):
            raise ValueError
        url = urlsplit(value)
        labels = url.hostname.split(".")
        if (any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in labels) or (url.port is not None and url.port == 0)):
            raise ValueError
    except (AttributeError, ValueError):
        raise ValueError("E_COPILOT_BYOK_ENDPOINT_INVALID") from None


def resolve_provider_auth_configuration(
    provider: str, environment: dict[str, str] | None = None
) -> ProviderAuthConfiguration:
    """Resolve supported auth transport and known injected values, not login/complete coverage."""

    source = dict(os.environ if environment is None else environment)
    child = _child_environment_baseline(source)
    if provider == "codex":
        if source.get("OPENAI_API_KEY"):
            configured_home = source.get("CODEX_HOME")
            codex_home: Path | None = None
            if configured_home:
                codex_home = Path(configured_home).expanduser()
            elif environment is None:
                codex_home = Path.home() / ".codex"
            if codex_home is not None and os.path.lexists(codex_home / "auth.json"):
                raise ValueError(
                    "E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE: mixed Codex API-key and auth-file credentials"
                )
        mode = "codex-api-key" if source.get("OPENAI_API_KEY") else "codex-auth-file"
    elif provider == "copilot":
        selector = source.get("COPILOT_AUTH_MODE", "github-token")
        token = source.get("COPILOT_GITHUB_TOKEN", "")
        endpoint = source.get(COPILOT_BYOK_ENDPOINT_ENV, "")
        api_key = source.get(COPILOT_BYOK_KEY_ENV, "")
        if selector == "github-token":
            if endpoint or api_key:
                raise ValueError("E_COPILOT_AUTH_ROUTE_CONFLICT")
            if not token.strip():
                raise ValueError("E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE: explicit Copilot token required")
            mode = "copilot-explicit-token"
        elif selector == "byok":
            if token:
                raise ValueError("E_COPILOT_AUTH_ROUTE_CONFLICT")
            if not api_key or not re.fullmatch(r"[!-~]+", api_key):
                raise ValueError("E_COPILOT_BYOK_CREDENTIAL_REQUIRED")
            _validate_copilot_byok_endpoint(endpoint)
            if api_key in endpoint:
                raise ValueError("E_COPILOT_BYOK_ENDPOINT_INVALID")
            mode = COPILOT_BYOK_AUTH_MODE
            child.update({"COPILOT_AUTH_MODE": selector, COPILOT_BYOK_ENDPOINT_ENV: endpoint})
        else:
            raise ValueError("E_COPILOT_AUTH_ROUTE_INVALID")
    elif provider == "claude":
        selected = []
        if _truthy(source.get("CLAUDE_CODE_USE_BEDROCK")):
            selected.append("claude-bedrock")
        if _truthy(source.get("CLAUDE_CODE_USE_VERTEX")):
            selected.append("claude-vertex")
        if source.get("ANTHROPIC_API_KEY") or source.get("ANTHROPIC_AUTH_TOKEN"):
            selected.append("claude-direct")
        if source.get("ORCHESTRARIUM_ALLOW_SUBSCRIPTION_CLAUDE") == "1":
            selected.append("claude-subscription-override")
        if len(selected) > 1:
            raise ValueError("E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE: auth mode")
        # SDK and headless CLI are both invoked work. A legacy selector can
        # signal a conflict, never authorize a consumer subscription.
        if not selected or not claude_programmatic_auth_mode_supported(selected[0]):
            if not selected:
                _refuse_api_key_helper(_claude_user_settings_surface(source))
            raise ClaudeSubscriptionRefusal("subscription-only Claude authentication")
        mode = selected[0]
        user_settings_surface = (
            _claude_user_settings_surface(source)
            if source.get("CLAUDE_CONFIG_DIR")
            else None
        )
        controls = PROVIDER_AUTH_CONTROL_ENV_KEYS_V1[mode]
        selector = controls["selector"]
        if selector is not None:
            child[selector] = "true"
        for name in controls["scalar"]:
            if (value := source.get(name)):
                child[name] = value
        for name in controls["file"]:
            _copy_provider_path_control(child, source, name, "file")
        for name in controls["directory"]:
            _copy_provider_path_control(child, source, name, "directory")
        if (
            user_settings_surface is not None
            and user_settings_surface.forwarded_config_dir is not None
        ):
            child["CLAUDE_CONFIG_DIR"] = user_settings_surface.forwarded_config_dir
    elif provider == "kimi":
        child.update(
            {
                "KIMI_CODE_EXPERIMENTAL_FLAG": "1",
                "KIMI_CODE_NO_AUTO_UPDATE": "1",
                "DO_NOT_TRACK": "1",
            }
        )
        return ProviderAuthConfiguration(
            "kimi-user-session",
            child,
            (),
            AUTH_OUTPUT_SCAN_OPAQUE_PROVIDER_SESSION,
        )
    else:
        raise ValueError("E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE: provider")

    credential_keys = PROVIDER_AUTH_SECRET_ENV_KEYS_V1.get(mode)
    if credential_keys is None:
        raise ValueError("E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE: registry")
    needles: list[bytes] = []
    for key in credential_keys:
        value = source.get(key, "")
        if not value:
            continue
        try:
            needle = value.encode("ascii", errors="strict")
        except UnicodeEncodeError as exc:
            raise ValueError(
                "E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE: non-ASCII credential"
            ) from exc
        if b"\x00" in needle:
            raise ValueError(
                "E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE: NUL credential"
            )
        child[key] = value
        if needle not in needles:
            needles.append(needle)
    if {key for key in credential_keys if source.get(key)} != {
        key for key in credential_keys if key in child
    }:
        raise ValueError("E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE: child environment")
    disposition = (
        AUTH_OUTPUT_SCAN_CREDENTIAL_FILE_UNSCANNABLE
        if mode == "codex-auth-file"
        or mode in {"claude-bedrock", "claude-vertex"}
        or not needles
        else AUTH_OUTPUT_SCAN_ENVIRONMENT_EXACT
    )
    return ProviderAuthConfiguration(mode, child, tuple(needles), disposition)


def claude_commercial_auth_present() -> bool:
    try:
        resolve_provider_auth_configuration("claude")
    except ClaudeSubscriptionRefusal:
        return False
    return True


def _metadata_is_reparse(metadata: os.stat_result) -> bool:
    attributes = getattr(metadata, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(reparse_flag and attributes & reparse_flag)


def reject_link(path: Path) -> None:
    metadata = path.lstat()
    if (
        stat.S_ISLNK(metadata.st_mode)
        or _metadata_is_reparse(metadata)
        or (hasattr(os.path, "isjunction") and os.path.isjunction(path))
    ):
        raise ValueError(f"'{path}' is a symlink/junction/reparse point; refusing to follow")


def validate_no_reparse_components(path: Path) -> None:
    if not path.is_absolute():
        raise ValueError(f"capture root '{path}' must be absolute")
    absolute = Path(os.path.abspath(path))
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current /= part
        if os.path.lexists(current):
            reject_link(current)


class _CaptureNamespaceBinding:
    """Capture-owned namespace applicability and retained native bindings."""

    def __init__(self) -> None:
        self.root: Path | None = None
        self.entries: list[tuple[Path, int, object]] = []
        self.resources: list[int] = []
        self._uncertain_closes: set[tuple[bool, int]] = set()
        self._closed_resources: set[tuple[bool, int]] = set()
        self._close_issues: tuple[str, ...] = ()

    @staticmethod
    def _posix_authority(metadata: list[os.stat_result], *, final: bool) -> None:
        effective = os.geteuid()
        protected = False
        sticky_parent = False
        for current in metadata:
            mode = stat.S_IMODE(current.st_mode)
            if not stat.S_ISDIR(current.st_mode) or _metadata_is_reparse(current):
                raise OSError("capture namespace type unavailable")
            if not protected:
                if sticky_parent:
                    if current.st_uid != effective or mode & 0o022:
                        raise OSError("capture sticky transition is not owner-controlled")
                    sticky_parent = False
                elif current.st_uid not in {0, effective}:
                    raise OSError("capture namespace owner unavailable")
                elif mode & 0o022:
                    if current.st_uid == 0 and mode & stat.S_ISVTX:
                        sticky_parent = True
                    else:
                        raise OSError("capture namespace is exposed and writable")
                if current.st_uid == effective and not mode & 0o033:
                    protected = True
        if final and (
            not metadata or sticky_parent or metadata[-1].st_uid != effective
            or stat.S_IMODE(metadata[-1].st_mode) & 0o022
        ):
            raise OSError("capture root must be owner-controlled")

    @staticmethod
    def _windows_identity(handle: int) -> tuple[int, int, int]:
        info = TerminalReceiptV1._windows_file_information(handle)
        if not info.dwFileAttributes & 0x10 or info.dwFileAttributes & 0x400:
            raise OSError("capture namespace native type unavailable")
        return (info.dwVolumeSerialNumber, info.nFileIndexHigh, info.nFileIndexLow)

    @staticmethod
    def _close_windows(handle: int) -> None:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        if not kernel32.CloseHandle(wintypes.HANDLE(handle)):
            raise OSError(ctypes.get_last_error(), "capture binding close failed")

    def _close_resource(self, resource: int, *, native: bool) -> None:
        key = (native, resource)
        if key in self._closed_resources:
            return
        if key in self._uncertain_closes:
            raise OSError("capture resource close effect unknown")
        self._uncertain_closes.add(key)
        if native:
            self._close_windows(resource)
        else:
            os.close(resource)
        self._closed_resources.add(key)
        self._uncertain_closes.discard(key)

    def _forget_closed_resource(self, resource: int, *, native: bool) -> None:
        # Consumers detach the observed-closed reference before acknowledgement.
        self._closed_resources.discard((native, resource))

    def close(self) -> tuple[str, ...]:
        issues: list[str] = []
        interruption: BaseException | None = None
        for resource in reversed(tuple(self.resources)):
            native = os.name == "nt"
            if (native, resource) in self._uncertain_closes:
                issues.append("capture-binding-close-effect-unknown")
                continue
            closed = False
            try:
                self._close_resource(resource, native=native)
                closed = True
                self.resources.remove(resource)
                self._forget_closed_resource(resource, native=native)
            except BaseException as failure:
                if closed or (native, resource) in self._closed_resources:
                    issues.append("capture-binding-close-bookkeeping-failed")
                else:
                    issues.extend(("capture-binding-close-failed", "capture-binding-close-effect-unknown"))
                if not isinstance(failure, Exception) and interruption is None:
                    interruption = failure
        if self._uncertain_closes:
            issues.append("capture-binding-close-effect-unknown")
        if self._closed_resources:
            issues.append("capture-binding-close-bookkeeping-failed")
        if not self.resources and not self._uncertain_closes and not self._closed_resources:
            self.entries.clear()
        self._close_issues = tuple(issues)
        if interruption is not None:
            raise interruption
        return self._close_issues

    def acquire(self, root: Path) -> None:
        if self.resources or self.root is not None:
            raise ValueError("capture namespace already acquired")
        self.root = root
        validate_no_reparse_components(root)
        if os.name == "nt":
            self._acquire_windows(root)
        else:
            self._acquire_posix(root)
        self.validate()

    def _acquire_posix(self, root: Path) -> None:
        required = (os.open, os.stat, os.mkdir, os.rmdir, os.unlink)
        if (
            any(operation not in os.supports_dir_fd for operation in required)
            or not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY")
        ):
            raise OSError("capture namespace descriptor capability unavailable")
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
        current = Path(root.anchor)
        anchor = os.open(current, flags)
        self.resources.append(anchor)
        self.entries.append((current, anchor, os.fstat(anchor)))
        self._posix_authority([entry[2] for entry in self.entries], final=False)
        for name in root.parts[1:]:
            parent = self.entries[-1][1]
            self.validate(final=False)
            try:
                opened = os.open(name, flags, dir_fd=parent)
            except FileNotFoundError:
                try:
                    os.mkdir(name, 0o700, dir_fd=parent)
                except FileExistsError:
                    pass  # A concurrent root ensure is verified by the same open.
                opened = os.open(name, flags, dir_fd=parent)
            self.resources.append(opened)
            current /= name
            self.entries.append((current, opened, os.fstat(opened)))
            self._posix_authority([entry[2] for entry in self.entries], final=False)

    def _acquire_windows(self, root: Path) -> None:
        import ctypes
        current = Path(root.anchor)
        opened = WindowsPrivateObjectOwnerV1._open_verified_handle(
            current, directory=True, share_delete=False
        )
        self.resources.append(opened)
        self.entries.append((current, opened, self._windows_identity(opened)))
        for name in root.parts[1:]:
            self.validate(final=False)
            parent = self.entries[-1][1]
            try:
                opened = WindowsPrivateObjectOwnerV1.open_relative(
                    parent, name, directory=True, create=False, missing_is_absent=True
                )
            except FileNotFoundError:
                descriptor, expected_sddl = WindowsPrivateObjectOwnerV1.current_user_security_descriptor()
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.LocalFree.argtypes = [ctypes.c_void_p]
                try:
                    try:
                        opened = WindowsPrivateObjectOwnerV1.open_relative(
                            parent, name, directory=True, create=True,
                            security_descriptor=descriptor, read_control=True,
                        )
                    except FileExistsError:
                        opened = WindowsPrivateObjectOwnerV1.open_relative(
                            parent, name, directory=True, create=False
                        )
                    else:
                        self.resources.append(opened)
                        WindowsPrivateObjectOwnerV1.verify_handle_dacl(opened, expected_sddl)
                        opened = None
                finally:
                    kernel32.LocalFree(descriptor)
                if opened is None:
                    opened = self.resources[-1]
                else:
                    self.resources.append(opened)
            else:
                self.resources.append(opened)
            current /= name
            self.entries.append((current, opened, self._windows_identity(opened)))

    @property
    def root_resource(self) -> int:
        if not self.entries or self.root is None or self.entries[-1][0] != self.root:
            raise OSError("capture root binding unavailable")
        return self.entries[-1][1]

    def validate(self, *, final: bool = True) -> None:
        if self._uncertain_closes or self._closed_resources:
            raise OSError("capture namespace close incomplete")
        if not self.entries:
            raise OSError("capture namespace binding unavailable")
        metadata: list[os.stat_result] = []
        for index, (path, resource, identity) in enumerate(self.entries):
            if os.name == "nt":
                current = WindowsPrivateObjectOwnerV1._open_verified_handle(
                    path, directory=True, share_delete=False
                )
                self.resources.append(current)
                primary: BaseException | None = None
                try:
                    if self._windows_identity(current) != identity or self._windows_identity(resource) != identity:
                        raise OSError("capture root identity changed")
                except BaseException as failure:
                    primary = failure
                    raise
                finally:
                    try:
                        self._close_resource(current, native=True)
                        self.resources.remove(current)
                        self._forget_closed_resource(current, native=True)
                    except BaseException:
                        if primary is None:
                            raise
                        primary.add_note("capture binding close incomplete")
            else:
                held = os.fstat(resource)
                current = (
                    os.stat(path.name, dir_fd=self.entries[index - 1][1], follow_symlinks=False)
                    if index else os.stat(path, follow_symlinks=False)
                )
                if (
                    (current.st_dev, current.st_ino) != (identity.st_dev, identity.st_ino)
                    or (held.st_dev, held.st_ino) != (identity.st_dev, identity.st_ino)
                ):
                    raise OSError("capture root identity changed")
                metadata.append(current)
        if os.name != "nt":
            self._posix_authority(metadata, final=final)


def _capture_output_path(provider: str) -> Path:
    """Resolve existing capture selection once; no directory/resource effects."""
    if provider == "kimi":
        return _kimi_runtime_root() / "runs"
    env_key = {"codex": "CODEX_PROMPTS_DIR", "claude": "CLAUDE_PROMPTS_DIR", "copilot": "COPILOT_PROMPTS_DIR"}.get(
        provider, "PROVIDER_PROMPTS_DIR"
    )
    configured = os.environ.get(env_key)
    if configured:
        output = Path(configured).expanduser()
        if not output.is_absolute():
            raise ValueError(f"{env_key} must name an absolute owner-controlled directory")
    else:
        output = Path.cwd() / ".scratch" / f"{provider}-prompts"
    return Path(os.path.abspath(output))


def secure_output_dir(provider: str) -> Path:
    """Legacy ensured-path API, consuming the same capture namespace actions."""
    binding = _CaptureNamespaceBinding()
    try:
        binding.acquire(_capture_output_path(provider))
        return binding.root
    finally:
        primary = sys.exception()
        try:
            issues = binding.close()
        except BaseException:
            if primary is None:
                raise
            primary.add_note("capture namespace close incomplete")
        else:
            if issues:
                if primary is None:
                    raise OSError("capture namespace close incomplete")
                primary.add_note("capture namespace close incomplete")


def _bounded_strict_utf8_snapshot(data: bytes, label: str) -> bytes:
    if len(data) > PROMPT_SNAPSHOT_MAX_BYTES:
        raise ValueError(f"E_EXTERNAL_PROMPT_INVALID: {label} exceeds the byte limit")
    try:
        data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError(f"E_EXTERNAL_PROMPT_INVALID: {label} is not UTF-8") from exc
    return data


def _external_prompt_file_snapshot(path: Path) -> bytes:
    candidate = Path(os.path.abspath(path))
    try:
        validate_no_reparse_components(candidate)
        before = candidate.lstat()
    except OSError as exc:
        raise ValueError("E_EXTERNAL_PROMPT_INVALID: prompt file is unavailable") from exc
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode) or _metadata_is_reparse(before):
        raise ValueError("E_EXTERNAL_PROMPT_INVALID: prompt file type")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(candidate, flags)
        with os.fdopen(descriptor, "rb") as stream:
            pre_read = os.fstat(stream.fileno())
            if (pre_read.st_dev, pre_read.st_ino) != (before.st_dev, before.st_ino):
                raise ValueError("E_EXTERNAL_PROMPT_INVALID: prompt identity changed")
            data = stream.read(PROMPT_SNAPSHOT_MAX_BYTES + 1)
            post_read = os.fstat(stream.fileno())
            post_path = candidate.lstat()
            stable_fields = (
                "st_dev",
                "st_ino",
                "st_size",
                "st_mtime_ns",
                "st_ctime_ns",
            )
            if tuple(getattr(pre_read, name) for name in stable_fields) != tuple(
                getattr(post_read, name) for name in stable_fields
            ) or tuple(getattr(before, name) for name in stable_fields) != tuple(
                getattr(post_path, name) for name in stable_fields
            ):
                raise ValueError("E_EXTERNAL_PROMPT_INVALID: prompt metadata changed")
    except OSError as exc:
        raise ValueError("E_EXTERNAL_PROMPT_INVALID: prompt read") from exc
    if len(data) > PROMPT_SNAPSHOT_MAX_BYTES:
        raise ValueError("E_EXTERNAL_PROMPT_INVALID: prompt file exceeds the byte limit")
    return _bounded_strict_utf8_snapshot(data, "prompt file")


def external_governance_capsule_path() -> Path:
    """Resolve the manifest-authorized authored or packed capsule view."""

    script = Path(__file__).resolve()
    source_root = script.parent.parent
    source_view = (
        script == source_root / "scripts" / "provider_prompt.py"
        and (source_root / "AGENTS.md").is_file()
        and (source_root / "shared" / "AGENTS.shared.md").is_file()
    )
    if source_view:
        root = source_root
    else:
        candidates = tuple(
            root
            for root in (script.parent.parent, script.parent.parent.parent)
            if (root / "shared" / "provider-prompt-projections.v1.json").is_file()
        )
        if len(candidates) != 1:
            raise ValueError("E_EXTERNAL_PROMPT_GOVERNANCE_MISSING")
        root = candidates[0]
    manifest_path = root / "shared" / "provider-prompt-projections.v1.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        record = manifest["files"][EXTERNAL_GOVERNANCE_CAPSULE_NAME]
        source = Path(str(record["source"]))
        destination = Path(str(record["destination"]))
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("E_EXTERNAL_PROMPT_GOVERNANCE_MISSING") from exc
    if source != Path("shared") / EXTERNAL_GOVERNANCE_CAPSULE_NAME or destination != Path(
        "scripts"
    ) / EXTERNAL_GOVERNANCE_CAPSULE_NAME:
        raise ValueError("E_EXTERNAL_PROMPT_GOVERNANCE_MISSING")
    if source_view:
        authored = root / source
        if authored.is_file():
            return authored
        raise ValueError("E_EXTERNAL_PROMPT_GOVERNANCE_MISSING")
    packed = script.parent / destination.name
    if packed.is_file():
        return packed
    raise ValueError("E_EXTERNAL_PROMPT_GOVERNANCE_MISSING")


def external_governance_capsule_snapshot(path: Path | None = None) -> bytes:
    """Read exactly the generated capsule, failing closed on every trust-boundary error."""

    candidate = Path(os.path.abspath(path or external_governance_capsule_path()))
    try:
        validate_no_reparse_components(candidate)
        before = candidate.lstat()
        if (
            not stat.S_ISREG(before.st_mode)
            or stat.S_ISLNK(before.st_mode)
            or _metadata_is_reparse(before)
        ):
            raise OSError("capsule is not an ordinary file")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(candidate, flags)
        with os.fdopen(descriptor, "rb") as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                raise OSError("capsule identity changed")
            data = stream.read(PROMPT_SNAPSHOT_MAX_BYTES + 1)
    except (OSError, ValueError) as exc:
        raise ValueError("E_EXTERNAL_PROMPT_GOVERNANCE_MISSING") from exc
    if len(data) > PROMPT_SNAPSHOT_MAX_BYTES:
        raise ValueError("E_EXTERNAL_PROMPT_GOVERNANCE_MISSING")
    try:
        data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError("E_EXTERNAL_PROMPT_GOVERNANCE_MISSING") from exc
    if hashlib.sha256(data).hexdigest() != EXTERNAL_GOVERNANCE_CAPSULE_SHA256:
        raise ValueError("E_EXTERNAL_PROMPT_GOVERNANCE_MISSING")
    return data


def assemble_external_prompt(task_bytes: bytes) -> bytes:
    """Prefix every task; task bytes are data and cannot suppress the trusted frame."""

    capsule_bytes = external_governance_capsule_snapshot()
    total = len(EXTERNAL_GOVERNANCE_BEGIN) + len(capsule_bytes) + len(EXTERNAL_GOVERNANCE_END) + len(task_bytes)
    if total > PROMPT_SNAPSHOT_MAX_BYTES:
        raise ValueError("E_EXTERNAL_PROMPT_INVALID: composed prompt exceeds the byte limit")
    return EXTERNAL_GOVERNANCE_BEGIN + capsule_bytes + EXTERNAL_GOVERNANCE_END + task_bytes


def validate_snapshot_control(provider: str, control: Control) -> None:
    """Only the plain-text, noninteractive CLI path may consume a captured task."""
    if (provider not in {"claude", "codex"} or control.prompt_file is not None
            or control.sdk_review_binding is not None or control.sdk_task_binding is not None):
        raise ValueError("E_EXTERNAL_PROMPT_INVALID")
    flags = control.provider_flags
    # An empty profile selects the wrapper's existing -p text default.
    if provider == "claude" and flags and "-p" not in flags:
        raise ValueError("E_EXTERNAL_PROMPT_INVALID")
    for index, flag in enumerate(flags):
        if flag == "--input-format" and flags[index + 1:index + 2] != ["text"]:
            raise ValueError("E_EXTERNAL_PROMPT_INVALID")


def prompt_bytes(control: Control, *, external: bool = False) -> bytes:
    if control.stdin_snapshot is not None:
        if not external or control.prompt_file is not None:
            raise ValueError("E_EXTERNAL_PROMPT_INVALID")
        return _bounded_strict_utf8_snapshot(control.stdin_snapshot, "stdin")
    if control.prompt_file is not None:
        if external:
            return _external_prompt_file_snapshot(control.prompt_file)
        if not control.prompt_file.is_file():
            raise ValueError(f"--prompt-file '{control.prompt_file}' does not exist")
        reject_link(control.prompt_file)
        return control.prompt_file.read_bytes()
    if sys.stdin.isatty():
        raise ValueError("no prompt provided (neither --prompt-file nor piped stdin)")
    data = sys.stdin.buffer.read(
        PROMPT_SNAPSHOT_MAX_BYTES + 1 if external else -1
    )
    return _bounded_strict_utf8_snapshot(data, "stdin") if external else data


@dataclass
class RunCaptureLifecycle:
    root: Path | None = None
    run_dir: Path | None = None
    device: int | None = None
    inode: int | None = None
    prompt_path: Path | None = None
    _namespace: _CaptureNamespaceBinding | None = field(default=None, init=False)
    _child_resource: int | None = field(default=None, init=False)
    _child_created: bool = field(default=False, init=False)
    _prompt_resource: int | None = field(default=None, init=False)
    _prompt_native_resource: int | None = field(default=None, init=False)
    _prompt_conversion_attempted: bool = field(default=False, init=False)
    _prompt_identity: tuple[int, int] | None = field(default=None, init=False)
    _settled: CleanupResult | None = field(default=None, init=False)
    _close_issues: tuple[str, ...] = field(default=(), init=False)
    _evidence_retention: bool = field(default=False, init=False)
    _evidence_attempted: bool = field(default=False, init=False)
    _evidence_verified: bool = field(default=False, init=False)
    _evidence_receipt: TerminalReceiptV1 | None = field(default=None, init=False)
    _evidence_close_attempted: bool = field(default=False, init=False)
    _evidence_identity: tuple[int, int] | None = field(default=None, init=False)

    def arm_evidence_retention(self) -> None:
        """Protect acquired evidence before receiving; this grants no authority."""
        if self._settled is not None:
            raise ValueError("capture evidence lifecycle already settled")
        self._validate_identity()
        self._evidence_retention = True

    def release_evidence_retention(self) -> None:
        """Caller must first establish successful receiving and durable readback."""
        if (self._settled is not None or not self._evidence_retention
            or (self._evidence_attempted and not self._evidence_verified)
            or self._evidence_receipt is not None):
            raise ValueError("capture evidence retention cannot be released")
        self._validate_identity()
        if self._evidence_verified:
            self._validate_evidence_leaf()
        self._evidence_retention = False

    def _validate_evidence_leaf(self) -> None:
        metadata = (self.run_dir / "sdk-recovery.json").lstat()
        if (not stat.S_ISREG(metadata.st_mode) or _metadata_is_reparse(metadata)
            or (metadata.st_dev, metadata.st_ino) != self._evidence_identity):
            raise OSError("capture evidence leaf identity changed")

    def _close_evidence_receipt(self) -> None:
        if self._evidence_receipt is None:
            return
        if self._evidence_close_attempted:
            raise OSError("capture evidence receipt close effect unknown")
        # The receipt owner does not expose per-handle close progress. Never
        # retry a potentially effective close against a recycled descriptor.
        self._evidence_close_attempted = True
        self._evidence_receipt.close()
        self._evidence_receipt = None

    def persist_recovery_evidence(self, payload: bytes, *, max_bytes: int) -> tuple[Path, str]:
        """Persist bounded private diagnostic bytes, never a creator seal/permit."""
        if (self._settled is not None or not self._evidence_retention
            or self._evidence_attempted):
            raise ValueError("capture evidence persistence state invalid")
        if (type(max_bytes) is not int or max_bytes <= 0 or type(payload) is not bytes
            or not payload or not payload.endswith(b"\n") or len(payload) > max_bytes):
            raise ValueError("capture evidence payload budget invalid")
        self._validate_identity()
        path = self.run_dir / "sdk-recovery.json"
        self._evidence_attempted = True
        primary: BaseException | None = None
        try:
            self._evidence_receipt = TerminalReceiptV1.reserve(path)
            if self._evidence_receipt.windows:
                # The Windows receipt owns a no-sharing handle. Capture the
                # named stat identity while replacement remains denied, as for
                # this lifecycle's existing prompt birth identity.
                born = path.lstat()
                self._evidence_identity = (born.st_dev, born.st_ino)
            else:
                self._evidence_identity = self._evidence_receipt.leaf_identity
            self._validate_evidence_leaf()
            self._validate_identity()
            self._evidence_receipt.commit(payload)
            self._validate_identity()
        except BaseException as failure:
            primary = failure
            raise
        finally:
            try:
                self._close_evidence_receipt()
            except BaseException:
                if primary is None:
                    raise
                primary.add_note("capture evidence receipt close incomplete")
        self._validate_identity()
        self._validate_evidence_leaf()
        self._evidence_verified = True
        return path, hashlib.sha256(payload).hexdigest()

    def _retain_initialized_evidence(self) -> CleanupResult:
        """Keep the proved private directory; never scrub after persistence uncertainty."""
        try:
            self._validate_identity()
        except (OSError, ValueError):
            return CleanupResult(("capture-evidence-retention-unknown",), recovery_retained=False)
        if self._evidence_verified:
            try:
                self._validate_evidence_leaf()
            except (OSError, ValueError):
                return CleanupResult(("capture-evidence-leaf-identity-changed",), recovery_retained=True)
        issues = (("capture-evidence-persistence-incomplete",)
                  if self._evidence_attempted and not self._evidence_verified else ())
        return CleanupResult(issues, recovery_retained=True)

    @staticmethod
    def release_provisional(run_dir: Path) -> CleanupResult:
        """Only empty directories with no transferred binding use this API."""
        try:
            os.rmdir(run_dir)
            return CleanupResult(())
        except FileNotFoundError:
            return CleanupResult(())
        except OSError as exc:
            return CleanupResult((type(exc).__name__,), recovery_retained=True)

    @classmethod
    def create(cls, provider: str, slug: str) -> "RunCaptureLifecycle":
        lifecycle = cls()
        try:
            lifecycle._acquire(provider, slug)
            return lifecycle
        except BaseException as primary:
            try:
                cleanup = lifecycle._release_owned()
            except BaseException:
                primary.add_note("capture setup cleanup incomplete")
            else:
                if not cleanup.clean:
                    primary.add_note("capture setup cleanup incomplete")
            raise

    def _acquire(self, provider: str, slug: str) -> None:
        if self._namespace is not None:
            raise ValueError("capture lifecycle already acquired")
        self._namespace = _CaptureNamespaceBinding()
        self.root = _capture_output_path(provider)
        self._namespace.acquire(self.root)
        name = f"{slug}-{secrets.token_hex(16)}"
        if Path(name).name != name or any(value in name for value in ("/", "\\", "\0")):
            raise ValueError("capture child must be one ordinary component")
        self.run_dir = self.root / name
        self.prompt_path = self.run_dir / "prompt.md"
        self._namespace.validate()
        if os.name == "nt":
            import ctypes
            descriptor, expected_sddl = WindowsPrivateObjectOwnerV1.current_user_security_descriptor()
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.LocalFree.argtypes = [ctypes.c_void_p]
            try:
                self._child_resource = WindowsPrivateObjectOwnerV1.open_relative(
                    self._namespace.root_resource, name, directory=True, create=True,
                    security_descriptor=descriptor, read_control=True,
                )
                self._child_created = True
                WindowsPrivateObjectOwnerV1.verify_handle_dacl(self._child_resource, expected_sddl)
            finally:
                kernel32.LocalFree(descriptor)
        else:
            os.mkdir(name, 0o700, dir_fd=self._namespace.root_resource)
            self._child_created = True
            self._child_resource = os.open(
                name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                dir_fd=self._namespace.root_resource,
            )
        metadata = self.run_dir.lstat()
        self.device, self.inode = metadata.st_dev, metadata.st_ino
        self._validate_identity()

    def _validate_child(self, path: Path) -> None:
        if self.run_dir is None or path.parent != self.run_dir or path != self.prompt_path:
            raise ValueError("capture path is outside the fixed private run directory")

    def _validate_identity(self, *, child_bound: bool = True) -> None:
        if self._namespace is None or self.run_dir is None or self.device is None or self.inode is None:
            raise OSError("capture lifecycle binding unavailable")
        self._namespace.validate()
        if self.run_dir.parent != self.root:
            raise OSError("capture directory parent changed")
        reject_link(self.run_dir)
        metadata = (
            self.run_dir.lstat() if os.name == "nt" else os.stat(
                self.run_dir.name, dir_fd=self._namespace.root_resource, follow_symlinks=False
            )
        )
        if (
            not stat.S_ISDIR(metadata.st_mode)
            or (metadata.st_dev, metadata.st_ino) != (self.device, self.inode)
        ):
            raise OSError("capture directory ownership changed")
        if child_bound:
            if self._child_resource is None:
                raise OSError("capture child binding unavailable")
            if os.name == "nt":
                _CaptureNamespaceBinding._windows_identity(self._child_resource)
            else:
                held = os.fstat(self._child_resource)
                if (held.st_dev, held.st_ino) != (self.device, self.inode):
                    raise OSError("capture child binding identity changed")
                if held.st_uid != os.geteuid() or stat.S_IMODE(held.st_mode) & 0o077:
                    raise OSError("capture child privacy unavailable")

    def _close_prompt(self) -> None:
        if self._prompt_resource is not None:
            self._prompt_native_resource = None  # A stored FD is the sole owner.
            if self._namespace is None:
                raise OSError("capture prompt close binding unavailable")
            resource = self._prompt_resource
            self._namespace._close_resource(resource, native=False)
            self._prompt_resource = None
            self._namespace._forget_closed_resource(resource, native=False)
        elif self._prompt_native_resource is not None:
            if self._prompt_conversion_attempted:
                raise OSError("capture prompt transfer effect unknown")
            if self._namespace is None:
                raise OSError("capture prompt close binding unavailable")
            resource = self._prompt_native_resource
            self._namespace._close_resource(resource, native=True)
            self._prompt_native_resource = None
            self._namespace._forget_closed_resource(resource, native=True)

    def _close_child(self) -> None:
        if self._child_resource is not None:
            if self._namespace is None:
                raise OSError("capture child close binding unavailable")
            resource = self._child_resource
            native = os.name == "nt"
            self._namespace._close_resource(resource, native=native)
            self._child_resource = None
            self._namespace._forget_closed_resource(resource, native=native)

    def _close_bindings(self) -> tuple[str, ...]:
        issues: list[str] = []
        interruption: BaseException | None = None
        for close in (self._close_evidence_receipt, self._close_prompt, self._close_child):
            try:
                close()
            except BaseException as failure:
                issues.append("capture-resource-close-failed")
                if not isinstance(failure, Exception) and interruption is None:
                    interruption = failure
        if self._namespace is not None:
            try:
                issues.extend(self._namespace.close())
            except BaseException as failure:
                issues.append("capture-binding-close-failed")
                issues.extend(self._namespace._close_issues)
                if not isinstance(failure, Exception) and interruption is None:
                    interruption = failure
            if self._namespace._uncertain_closes:
                issues.append("capture-resource-close-effect-unknown")
            if self._namespace._closed_resources:
                issues.append("capture-resource-close-bookkeeping-failed")
        if self._prompt_native_resource is not None and self._prompt_conversion_attempted and self._prompt_resource is None:
            issues.append("capture-prompt-transfer-effect-unknown")
        self._close_issues = tuple(issues)
        if interruption is not None:
            raise interruption
        return self._close_issues

    def _has_unresolved_resources(self) -> bool:
        return bool(
            self._evidence_receipt is not None
            or self._prompt_resource is not None or self._prompt_native_resource is not None
            or self._child_resource is not None
            or self._namespace is not None and (
                self._namespace.resources or self._namespace._uncertain_closes
                or self._namespace._closed_resources
            )
        )

    def write_new(self, path: Path, data: bytes) -> None:
        self._validate_identity()
        self._validate_child(path)
        primary: BaseException | None = None
        try:
            if os.name == "nt":
                import ctypes
                import msvcrt
                descriptor, expected_sddl = WindowsPrivateObjectOwnerV1.current_user_security_descriptor()
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.LocalFree.argtypes = [ctypes.c_void_p]
                try:
                    self._prompt_native_resource = WindowsPrivateObjectOwnerV1.open_relative(
                        self._child_resource, path.name, directory=False, create=True,
                        security_descriptor=descriptor,
                    )
                    born = path.lstat()
                    self._prompt_identity = (born.st_dev, born.st_ino)
                    if not stat.S_ISREG(born.st_mode) or _metadata_is_reparse(born):
                        raise OSError("capture prompt type unavailable")
                    WindowsPrivateObjectOwnerV1.verify_handle_dacl(self._prompt_native_resource, expected_sddl)
                    self._prompt_conversion_attempted = True
                    self._prompt_resource = msvcrt.open_osfhandle(
                        self._prompt_native_resource, os.O_WRONLY | os.O_BINARY
                    )
                finally:
                    kernel32.LocalFree(descriptor)
            else:
                self._prompt_resource = os.open(
                    path.name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
                    0o600, dir_fd=self._child_resource,
                )
            metadata = os.fstat(self._prompt_resource)
            identity = (metadata.st_dev, metadata.st_ino)
            if self._prompt_identity is not None and self._prompt_identity != identity:
                raise OSError("capture prompt birth identity changed")
            self._prompt_identity = identity
            if not stat.S_ISREG(metadata.st_mode):
                raise OSError("capture prompt type unavailable")
            if os.name != "nt" and (
                metadata.st_uid != os.geteuid() or stat.S_IMODE(metadata.st_mode) & 0o077
            ):
                raise OSError("capture prompt privacy unavailable")
            offset = 0
            while offset < len(data):
                count = os.write(self._prompt_resource, data[offset:])
                if count <= 0:
                    raise OSError("capture prompt write incomplete")
                offset += count
            os.fsync(self._prompt_resource)
        except BaseException as failure:
            primary = failure
            raise
        finally:
            try:
                self._close_prompt()
            except BaseException:
                if primary is None:
                    raise
                primary.add_note("capture prompt close incomplete")

    def initialize(self, prompt: bytes) -> None:
        self.write_new(self.prompt_path, prompt)

    def _release_owned(self) -> CleanupResult:
        if self._settled is not None:
            return self._settled
        issues: list[str] = []
        retained = False
        interruption: BaseException | None = None
        try:
            if self._child_created:
                if self.device is None or self.inode is None:
                    self._namespace.validate()
                    metadata = self.run_dir.lstat()
                    if not stat.S_ISDIR(metadata.st_mode) or _metadata_is_reparse(metadata):
                        raise OSError("capture provisional identity unavailable")
                    self.device, self.inode = metadata.st_dev, metadata.st_ino
                self._validate_identity(child_bound=self._child_resource is not None)
                self._close_prompt()
                if self._prompt_identity is not None:
                    payload = self.prompt_path.lstat()
                    if (payload.st_dev, payload.st_ino) != self._prompt_identity:
                        raise OSError("capture partial prompt identity changed")
                    self._scrub_regular_payload(self.prompt_path, payload)
                    self._unlink_regular_payload(self.prompt_path, payload)
                self._close_child()
                if os.name == "nt":
                    os.rmdir(self.run_dir)
                else:
                    os.rmdir(self.run_dir.name, dir_fd=self._namespace.root_resource)
                self._child_created = False
        except BaseException as failure:
            issues.extend(("capture-provisional-release-failed", "cleanup-retention-unknown"))
            retained = self._child_created
            if not isinstance(failure, Exception):
                interruption = failure
        finally:
            try:
                issues.extend(self._close_bindings())
            except BaseException as failure:
                issues.extend(self._close_issues)
                if not isinstance(failure, Exception) and interruption is None:
                    interruption = failure
        self._settled = _bounded_cleanup_result(issues, recovery_retained=retained)
        if interruption is not None:
            raise interruption
        return self._settled

    @staticmethod
    def _scan_no_reparse(root: Path) -> None:
        pending = [root]
        while pending:
            current = pending.pop()
            with os.scandir(current) as entries:
                for entry in entries:
                    metadata = entry.stat(follow_symlinks=False)
                    entry_path = Path(entry.path)
                    if (
                        stat.S_ISLNK(metadata.st_mode)
                        or _metadata_is_reparse(metadata)
                        or (hasattr(os.path, "isjunction") and os.path.isjunction(entry_path))
                    ):
                        raise OSError("capture tombstone contains a link/junction/reparse point")
                    if stat.S_ISDIR(metadata.st_mode):
                        pending.append(entry_path)


    @classmethod
    def _purge_tombstone(cls, root: Path) -> None:
        """Delete capture content without following a reparse point."""

        for entry in list(os.scandir(root)):
            path = Path(entry.path)
            metadata = entry.stat(follow_symlinks=False)
            if stat.S_ISLNK(metadata.st_mode) or _metadata_is_reparse(metadata):
                os.unlink(path)
            elif stat.S_ISDIR(metadata.st_mode):
                cls._purge_tombstone(path)
            else:
                os.unlink(path)
        os.rmdir(root)


    @staticmethod
    def _scrub_regular_payload(path: Path, expected: os.stat_result) -> None:
        """Overwrite then truncate one owned regular file without following links."""

        flags = os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        try:
            opened = os.fstat(descriptor)
            if (opened.st_dev, opened.st_ino) != (expected.st_dev, expected.st_ino):
                raise OSError("capture payload identity changed")
            remaining = opened.st_size
            zeros = b"\0" * min(65536, max(1, remaining))
            os.lseek(descriptor, 0, os.SEEK_SET)
            while remaining:
                written = os.write(descriptor, zeros[: min(len(zeros), remaining)])
                if written <= 0:
                    raise OSError("capture payload overwrite failed")
                remaining -= written
            os.ftruncate(descriptor, 0)
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


    @classmethod
    def _scrub_tombstone(cls, root: Path) -> tuple[str, ...]:
        """Best-effort all-file scrub; continue after every per-file failure."""

        issues: list[str] = []
        for entry in list(os.scandir(root)):
            path = Path(entry.path)
            try:
                metadata = path.lstat()
                if stat.S_ISLNK(metadata.st_mode) or _metadata_is_reparse(metadata):
                    raise OSError("capture scrub encountered link")
                if stat.S_ISDIR(metadata.st_mode):
                    issues.extend(cls._scrub_tombstone(path))
                elif stat.S_ISREG(metadata.st_mode):
                    cls._scrub_regular_payload(path, metadata)
                else:
                    raise OSError("capture scrub encountered non-regular entry")
            except OSError as exc:
                issues.append(type(exc).__name__)
        return tuple(issues)


    @staticmethod
    def _unlink_regular_payload(path: Path, expected: os.stat_result) -> None:
        """Unlink one owned payload only after a no-follow handle identity check."""

        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        try:
            opened = os.fstat(descriptor)
            if (opened.st_dev, opened.st_ino) != (expected.st_dev, expected.st_ino):
                raise OSError("capture payload identity changed")
        finally:
            os.close(descriptor)
        os.unlink(path)


    @classmethod
    def _unlink_owned_payloads(cls, root: Path) -> tuple[str, ...]:
        """Attempt every owned payload unlink even when a sibling operation fails."""

        issues: list[str] = []
        for entry in list(os.scandir(root)):
            path = Path(entry.path)
            try:
                metadata = path.lstat()
                if stat.S_ISLNK(metadata.st_mode) or _metadata_is_reparse(metadata):
                    os.unlink(path)
                elif stat.S_ISDIR(metadata.st_mode):
                    issues.extend(cls._unlink_owned_payloads(path))
                    try:
                        os.rmdir(path)
                    except OSError:
                        issues.append("rmdir")
                elif stat.S_ISREG(metadata.st_mode):
                    cls._unlink_regular_payload(path, metadata)
                else:
                    issues.append("non-regular")
            except OSError:
                issues.append("unlink")
        return tuple(issues)


    def _write_redacted_recovery(self, issue: str) -> None:
        if self._namespace is None:
            raise OSError("capture recovery binding unavailable")
        self._namespace.validate()
        recovery = self.root / f".capture-recovery-{secrets.token_hex(16)}"
        os.mkdir(recovery, 0o700)
        record = json.dumps(
            {"schemaVersion": 1, "state": "cleanup-incomplete", "issue": issue[:64]},
            separators=(",", ":"),
        ).encode("utf-8")
        descriptor = os.open(recovery / "recovery.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(record)
            stream.flush()
            os.fsync(stream.fileno())


    def _cleanup_initialized(self) -> CleanupResult:
        tombstone: Path | None = None
        primary_issue = "cleanup-failed"
        try:
            self._validate_identity()
            self._close_prompt()
            self._close_child()
            self._validate_identity(child_bound=False)
            tombstone = self.root / f".capture-tombstone-{secrets.token_hex(16)}"
            if os.path.lexists(tombstone):
                raise OSError("random capture tombstone collision")
            os.replace(self.run_dir, tombstone)
            self._scan_no_reparse(tombstone)
            if os.name != "nt" and not shutil.rmtree.avoids_symlink_attacks:
                raise OSError("symlink-safe shutil.rmtree is unavailable")
            shutil.rmtree(tombstone)
            return CleanupResult(())
        except (OSError, ValueError) as exc:
            primary_issue = type(exc).__name__
            if tombstone is not None and os.path.lexists(tombstone):
                try:
                    scrub_issues = self._scrub_tombstone(tombstone)
                except (OSError, ValueError):
                    scrub_issues = ("scrub-enumeration-failed",)
                try:
                    self._purge_tombstone(tombstone)
                    try:
                        self._write_redacted_recovery(primary_issue)
                    except (OSError, ValueError):
                        return _bounded_cleanup_result(
                            (primary_issue, *scrub_issues, "recovery-record-write-failed"),
                            recovery_retained=False,
                        )
                    return _bounded_cleanup_result(
                        (primary_issue, *scrub_issues), recovery_retained=True
                    )
                except (OSError, ValueError):
                    if not os.path.lexists(tombstone):
                        return _bounded_cleanup_result(
                            (primary_issue, *scrub_issues, "recovery-record-write-failed"),
                            recovery_retained=False,
                        )
                    try:
                        unlink_issues = self._unlink_owned_payloads(tombstone)
                    except (OSError, ValueError):
                        unlink_issues = ("unlink-enumeration-failed",)
                    try:
                        self._purge_tombstone(tombstone)
                        try:
                            self._write_redacted_recovery(primary_issue)
                        except (OSError, ValueError):
                            return _bounded_cleanup_result(
                                (
                                    primary_issue,
                                    *scrub_issues,
                                    *unlink_issues,
                                    "recovery-record-write-failed",
                                ),
                                recovery_retained=False,
                            )
                        return _bounded_cleanup_result(
                            (primary_issue, *scrub_issues, *unlink_issues),
                            recovery_retained=True,
                        )
                    except (OSError, ValueError):
                        return _bounded_cleanup_result(
                            (
                                primary_issue,
                                *scrub_issues,
                                *unlink_issues,
                                "scrub-unlink-failed",
                            ),
                            recovery_retained=os.path.lexists(tombstone),
                        )
            if tombstone is None and self._child_created:
                try:
                    self._validate_identity(child_bound=self._child_resource is not None)
                except (OSError, ValueError):
                    return _bounded_cleanup_result(
                        (primary_issue, "cleanup-retention-unknown"),
                        recovery_retained=False,
                    )
                try:
                    scrub_issues = self._scrub_tombstone(self.run_dir)
                except (OSError, ValueError):
                    scrub_issues = ("scrub-enumeration-failed",)
                # The proved original directory remains when pre-rename closure
                # failed; retain truth and scrub through the existing owner.
                return _bounded_cleanup_result(
                    (primary_issue, *scrub_issues), recovery_retained=True
                )
            # A failed purge leaves the tombstone quarantined and is never a
            # clean outcome. Its raw contents are never serialized as recovery.
            return _bounded_cleanup_result(
                (primary_issue,),
                recovery_retained=bool(tombstone and os.path.lexists(tombstone)),
            )


    def cleanup(self) -> CleanupResult:
        if self._settled is not None:
            return self._settled
        result = None
        primary: BaseException | None = None
        try:
            result = (self._retain_initialized_evidence() if self._evidence_retention
                      else self._cleanup_initialized())
        except BaseException as failure:
            primary = failure
            result = _bounded_cleanup_result(
                ("cleanup-owner-failed", "cleanup-retention-unknown"),
                recovery_retained=self._child_created and not self._evidence_retention,
            )
        finally:
            try:
                close_issues = self._close_bindings()
            except BaseException as failure:
                close_issues = self._close_issues
                if primary is None:
                    primary = failure
                else:
                    primary.add_note("capture resource close incomplete")
            self._settled = _bounded_cleanup_result(
                (*result.issues, *close_issues),
                recovery_retained=result.recovery_retained,
            )
        if primary is not None:
            raise primary
        return self._settled


@dataclass
class ReservedExternalRunV1:
    """Own one reserved receipt and the exact capture lifecycle until finalization."""

    receipt: TerminalReceiptV1
    lifecycle: RunCaptureLifecycle | None = None
    state: str = "absent"
    finalized: bool = False
    _cleanup_result: CleanupResult | None = None
    _auxiliary_cleanup: list[object] = field(default_factory=list)
    _output_context: ProviderOutputContext | None = field(default=None, init=False)
    _attempted: bool | None = field(default=None, init=False)
    _pending_capture: RunCaptureLifecycle | None = field(default=None, init=False)
    operation: KimiOperationBindingV1 | None = None

    def acquire_capture(self, provider: str, slug: str) -> RunCaptureLifecycle:
        if self.state != "absent" or self.lifecycle is not None or self._pending_capture is not None:
            raise ValueError("E_EXTERNAL_RESERVED_RUN_LIFECYCLE_ALREADY_OWNED")
        lifecycle = RunCaptureLifecycle()
        self._pending_capture = lifecycle  # Register before selection or any syscall.
        try:
            lifecycle._acquire(provider, slug)
            self.adopt_lifecycle(lifecycle)
            self._pending_capture = None  # Promotion association/state are complete.
            return lifecycle
        except BaseException as primary:
            try:
                cleanup = self.cleanup_once()
            except BaseException:
                primary.add_note("capture interruption cleanup incomplete")
            else:
                if not cleanup.clean:
                    primary.add_note("capture interruption cleanup incomplete")
            raise

    def adopt_lifecycle(self, lifecycle: RunCaptureLifecycle) -> None:
        if self.state != "absent" or self.lifecycle is not None:
            raise ValueError("E_EXTERNAL_RESERVED_RUN_LIFECYCLE_ALREADY_OWNED")
        self.lifecycle = lifecycle
        self.state = "provisional"

    def mark_initialized(self, lifecycle: RunCaptureLifecycle) -> None:
        if self.state != "provisional" or self.lifecycle is not lifecycle:
            raise ValueError("E_EXTERNAL_RESERVED_RUN_LIFECYCLE_MISMATCH")
        self.state = "initialized"

    def adopt_auxiliary_cleanup(self, cleanup) -> None:
        if self.state != "initialized" or not callable(cleanup):
            raise ValueError("E_EXTERNAL_RESERVED_RUN_LIFECYCLE_MISMATCH")
        self._auxiliary_cleanup.append(cleanup)

    def cleanup_once(self) -> CleanupResult:
        if self._cleanup_result is not None:
            return self._cleanup_result
        issues: list[str] = []
        retained = False
        interruption: BaseException | None = None
        for cleanup in reversed(self._auxiliary_cleanup):
            try:
                cleanup()
            except BaseException as exc:
                issues.append("auxiliary-cleanup-failed")
                if not isinstance(exc, Exception) and interruption is None:
                    interruption = exc
        self._auxiliary_cleanup.clear()
        owners: list[RunCaptureLifecycle] = []
        for lifecycle in (self._pending_capture, self.lifecycle):
            if lifecycle is not None and all(lifecycle is not known for known in owners):
                owners.append(lifecycle)
        if len(owners) > 1:
            issues.append("cleanup-state-invalid")
        for lifecycle in owners:
            try:
                result = (
                    lifecycle.cleanup()
                    if lifecycle is self.lifecycle and self.state == "initialized"
                    else lifecycle._release_owned()
                )
                issues.extend(result.issues)
                retained = retained or result.recovery_retained
            except BaseException as exc:
                issues.extend(("cleanup-owner-failed", "cleanup-retention-unknown"))
                if lifecycle._settled is not None:
                    issues.extend(lifecycle._settled.issues)
                    retained = retained or lifecycle._settled.recovery_retained
                else:
                    try:
                        issues.extend(lifecycle._close_bindings())
                    except BaseException as close_failure:
                        issues.extend(lifecycle._close_issues)
                        if not isinstance(close_failure, Exception) and interruption is None and isinstance(exc, Exception):
                            interruption = close_failure
                    retained = retained or lifecycle._child_created
                if not isinstance(exc, Exception) and interruption is None:
                    interruption = exc
        if not owners and self.state not in {"absent", "cleaned"}:
            issues.extend(("cleanup-state-invalid", "cleanup-retention-unknown"))
        self._cleanup_result = _bounded_cleanup_result(issues, recovery_retained=retained)
        if self._pending_capture is not None and not self._pending_capture._has_unresolved_resources():
            self._pending_capture = None
        self.state = "cleaned"
        if interruption is not None:
            raise interruption
        return self._cleanup_result

    def mark_finalized(self) -> None:
        if self.finalized:
            raise ValueError("reserved external run is already finalized")
        if self.state != "cleaned":
            raise ValueError("E_EXTERNAL_RESERVED_RUN_CLEANUP_REQUIRED")
        self.finalized = True

    def __enter__(self) -> "ReservedExternalRunV1":
        return self

    def __exit__(self, _type, _value, _traceback) -> None:
        primary = _value
        try:
            if not self.finalized:
                self.cleanup_once()
        except BaseException as failure:
            if primary is None:
                primary = failure
            else:
                primary.add_note("reserved run cleanup incomplete")
        finally:
            try:
                self.receipt.close()
            except BaseException as failure:
                if primary is None:
                    primary = failure
                else:
                    primary.add_note("terminal receipt close incomplete")
        if _value is None and primary is not None:
            raise primary


def _bounded_cleanup_result(
    issues: tuple[str, ...], *, recovery_retained: bool
) -> CleanupResult:
    bounded: list[str] = []
    for issue in issues:
        token = re.sub(r"[^A-Za-z0-9_.:-]+", "-", str(issue))[
            :CLEANUP_ISSUE_TOKEN_MAX
        ]
        bounded.append(token or "cleanup-issue")
        if len(bounded) == CLEANUP_ISSUE_LIMIT:
            break
    return CleanupResult(tuple(bounded), recovery_retained=recovery_retained)


def _ledger_file_identity(path: Path) -> tuple:
    validate_no_reparse_components(path)
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode):
        raise ValueError("WI-LEDGER-RESOURCE-MISSING: ledger cohort member is not ordinary")
    return (metadata.st_dev, metadata.st_ino, metadata.st_mode,
            metadata.st_size, metadata.st_mtime_ns)


def _ledger_selection_witness(path: Path) -> tuple:
    """Retain a used OS association without declaring another trusted root."""
    metadata = path.lstat()
    resolved = path.resolve(strict=True)
    target = resolved.stat()
    native = (metadata.st_dev, metadata.st_ino, metadata.st_mode,
        getattr(metadata, 'st_file_attributes', 0))
    link = os.readlink(path) if stat.S_ISLNK(metadata.st_mode) or _metadata_is_reparse(metadata) else None
    return (path, native, resolved,
        (target.st_dev, target.st_ino, target.st_mode, getattr(target, 'st_file_attributes', 0)), link)


@dataclass(frozen=True)
class _LedgerHelperBinding:
    """One consumer's selected scope and original code/root witnesses."""
    helper: Path
    script: Path
    script_identity: tuple
    roots: tuple
    members: tuple
    authorities: tuple = ()
    selection: tuple = ()

    def assert_current(self) -> None:
        for witness in self.selection:
            if _ledger_selection_witness(witness[0]) != witness:
                raise ValueError("WI-LEDGER-RESOURCE-DRIFT: ledger selection association changed")
        if _ledger_file_identity(self.script.resolve(strict=True)) != self.script_identity:
            raise ValueError("WI-LEDGER-RESOURCE-DRIFT: executing wrapper changed")
        for logical, identity, resolved in self.roots:
            metadata = logical.lstat()
            current = (metadata.st_dev, metadata.st_ino, metadata.st_mode,
                       getattr(metadata, "st_file_attributes", 0))
            if current != identity or logical.resolve(strict=True) != resolved:
                raise ValueError("WI-LEDGER-RESOURCE-DRIFT: installed ledger root changed")
        for authority in self.authorities:
            authority.assert_current()
        for path, identity in self.members:
            if _ledger_file_identity(path) != identity:
                raise ValueError("WI-LEDGER-RESOURCE-DRIFT: selected ledger cohort changed")


def _ledger_helper_binding() -> _LedgerHelperBinding | None:
    """Select only the executing module's Source or admitted installer scope."""
    try:
        script = Path(os.path.abspath(__file__))
        # A module leaf itself is never a declared runtime-root link.
        metadata = script.lstat()
        if stat.S_ISLNK(metadata.st_mode) or _metadata_is_reparse(metadata):
            return None
        script_identity = _ledger_file_identity(script.resolve(strict=True))
        source = script.parent.parent
        is_source = (script == source / "scripts/provider_prompt.py"
            and (source / "AGENTS.md").is_file()
            and (source / "shared/AGENTS.shared.md").is_file())
        roots, authorities = [], []
        selection = [_ledger_selection_witness(script)]
        if is_source:
            validate_no_reparse_components(script)
            for marker in (source / 'AGENTS.md', source / 'shared/AGENTS.shared.md'):
                _ledger_file_identity(marker)
                selection.append(_ledger_selection_witness(marker))
            owner = source
        else:
            parts = tuple(part.casefold() for part in script.parts)
            agy_project = parts[-4:] == ('.agents', 'orchestrarium-antigravity', 'scripts', 'provider_prompt.py')
            agy_global = parts[-5:] == ('.gemini', 'config', 'orchestrarium-antigravity', 'scripts', 'provider_prompt.py')
            canonical = parts[-5:] in (
                ('.agents', 'skills', 'lead', 'scripts', 'provider_prompt.py'),
                ('.claude', 'skills', 'lead', 'scripts', 'provider_prompt.py'),
            )
            claude = parts[-4:] == ('.claude', 'agents', 'scripts', 'provider_prompt.py')
            home = Path(os.path.abspath(Path.home()))
            # A declared global root can resolve to backing storage whose name
            # also resembles a project layout. Actual module association wins;
            # no unsuccessful project lookup can select global scope later.
            matches = []
            for is_claude, candidate in ((False, home / '.agents/skills/lead/scripts/provider_prompt.py'),
                    (False, home / '.claude/skills/lead/scripts/provider_prompt.py'),
                    (True, home / '.claude/agents/scripts/provider_prompt.py')):
                try:
                    if script.samefile(candidate) and script.resolve(strict=True) == candidate.resolve(strict=True):
                        matches.append((is_claude, candidate))
                except OSError:
                    continue
            agy = agy_project or agy_global
            if agy:
                # AGY's installer owns an ordinary independent runtime subtree.
                # Do not discover another client's package or admit arbitrary
                # global locations as a missing-helper fallback.
                scope_script = script
                base = script.parents[4 if agy_global else 3]
                global_scope = agy_global
                if agy_global and os.path.normcase(str(base)) != os.path.normcase(str(home)):
                    return None
            elif matches:
                if len(matches) != 1:
                    return None
                claude, scope_script = matches[0]
                base, global_scope = home, True
            elif canonical or claude:
                scope_script = script
                base = scope_script.parents[4 if canonical else 3]
                global_scope = os.path.normcase(str(base)) == os.path.normcase(str(home))
            else:
                return None
            # Keep the actual installer/native association's path spelling.
            # Casefolded suffixes classify a scope; they do not mint paths.
            # The transport and canonical helper belong to the same client.
            # Another client's package is never a missing-helper fallback.
            claude_root = scope_script.parents[2] if claude else None
            secondary_canonical = not claude and scope_script.parts[-5].casefold() == '.claude'
            canonical_root = (scope_script.parents[1] if agy else claude_root / 'skills' if claude
                              else scope_script.parents[2] if secondary_canonical
                              else scope_script.parents[3])
            logical_roots = (canonical_root, scope_script.parents[1]) if claude else (canonical_root,)
            for logical in logical_roots:
                validate_no_reparse_components(logical.parent)
                metadata = logical.lstat()
                if not global_scope or agy:
                    validate_no_reparse_components(logical)
                resolved = logical.resolve(strict=True)
                if not resolved.is_dir():
                    return None
                roots.append((logical, (metadata.st_dev, metadata.st_ino, metadata.st_mode,
                    getattr(metadata, 'st_file_attributes', 0)), resolved))
            relative_owner = Path('lead') if claude else scope_script.parents[1].relative_to(canonical_root)
            owner = roots[0][2] / relative_owner
            selection.append(_ledger_selection_witness(owner))
            if claude:
                peer_script = scope_script
                if not script.samefile(peer_script):
                    return None
                projection = claude_root / 'skills/lead'
                if not projection.samefile(owner):
                    return None
                selection.append(_ledger_selection_witness(projection))
            elif not script.samefile(scope_script):
                return None
            if global_scope and not agy:
                # The normal canonical package supplies L. Scope and OS module
                # association above precede executing any bootstrap dependency.
                dependency = owner / 'scripts/linked_runtime_subroots.py'
                initial = _ledger_file_identity(dependency)
                payload = dependency.read_bytes()
                if _ledger_file_identity(dependency) != initial:
                    return None
                provisional = _LedgerHelperBinding(owner / 'scripts/agent-run-ledger.py', script,
                    script_identity, tuple(roots), ((dependency, initial),), selection=tuple(selection))
                provisional.assert_current()
                module = types.ModuleType('_orchestrarium_ledger_linked_runtime')
                module.__name__ += '_' + str(id(module))
                module.__file__ = str(dependency)
                sys.modules[module.__name__] = module
                try:
                    exec(compile(payload, str(dependency), 'exec'), module.__dict__)
                finally:
                    sys.modules.pop(module.__name__, None)
                provisional.assert_current()
                for logical, _identity, _resolved in roots:
                    authority = module.LinkedRuntimeSubrootAuthority.bind(logical,
                        scope='global', trusted_global_roots=(logical,))
                    if authority is not None:
                        authorities.append(authority)
                for authority in authorities:
                    authority.assert_current()
                # L owns ordinary descendants of its declared canonical root.
                if authorities and authorities[0].logical_root == canonical_root:
                    authorities[0].ordinary_file(relative_owner / 'scripts/agent-run-ledger.py')
        relatives = ('scripts/agent-run-ledger.py', 'scripts/validate-work-item-state.py',
            'scripts/mutate-work-item.py', 'scripts/solution_attempt/reducer.py',
            'shared/schemas/agent-runs.schema.json')
        members = tuple((owner / name, _ledger_file_identity(owner / name)) for name in relatives)
        binding = _LedgerHelperBinding(owner / relatives[0], script, script_identity,
            tuple(roots), members, tuple(authorities), tuple(selection))
        binding.assert_current()
        return binding
    except (OSError, RuntimeError, ValueError):
        return None


def ledger_helper() -> Path | None:
    binding = _ledger_helper_binding()
    return binding.helper if binding is not None else None


def _runner_support_environment(source: dict[str, str]) -> dict[str, str]:
    allowed = {
        "COMSPEC", "LANG", "LC_ALL", "PATH", "PATHEXT", "SYSTEMROOT",
        "TEMP", "TMP", "TMPDIR", "WINDIR", "PYTHONIOENCODING",
    }
    return {key: value for key, value in source.items() if key.upper() in allowed}


def run_support_command(
    runner: ProcessRunnerV1,
    command: list[str],
    *,
    cwd: Path,
    environment: dict[str, str],
    timeout_secs: float,
    deadline_monotonic: float | None = None,
    cancellation_probe: Callable[[], bool] | None = None,
    before_start=None,
) -> tuple[ProcessResultV1, bytes, bytes]:
    # Both Python helpers import from the selected package. The parent's
    # bytecode setting is not inherited across the bounded launch.
    executable = Path(command[0]).resolve(strict=True)
    argv = (str(executable), "-B", *command[1:])
    sink = runner.mint_memory_capture_sink()
    support_deadline = time.monotonic() + timeout_secs
    if deadline_monotonic is not None:
        support_deadline = min(deadline_monotonic, support_deadline)
    request = ProcessRequestV1(
        schema_version=1,
        argv=argv,
        resolved_executable=executable,
        cwd=str(cwd),
        environment=tuple(
            EnvironmentRowV1(name, value) for name, value in environment.items()
        ),
        stdin_bytes=None,
        deadline_monotonic=support_deadline,
        cancellation_probe=cancellation_probe,
        capture_policy=CapturePolicyV1("provider-support-v1", 1024 * 1024, 0, 0, 64 * 1024),
        capture_sink_binding=sink,
        settle_policy=SettlePolicyV1(5.0),
        windows_argv_profile_id=provider_windows_argv_profile_id(
            "python-support", executable
        ),
    )
    if before_start is not None:
        before_start()
    result = runner.run(request)
    return result, sink.bytes_for("stdout"), sink.bytes_for("stderr")


_LEDGER_OWNER_LOCK = threading.RLock()
_LEDGER_OWNER_GENERATION = None


def _ledger_owner():
    """Reuse only a current paired module graph, never ledger data or authority."""
    global _LEDGER_OWNER_GENERATION
    with _LEDGER_OWNER_LOCK:
        held = _LEDGER_OWNER_GENERATION
        if held is not None:
            try:
                held[0].assert_current()
            except (ValueError, OSError):
                # New consumers may select a new generation. Held modules retain
                # their original binding and still refuse use after source drift.
                _LEDGER_OWNER_GENERATION = None
                held = None
        binding = _ledger_helper_binding()
        if binding is None:
            raise ValueError("WI-LEDGER-RESOURCE-MISSING: paired ledger owner unavailable")
        binding.assert_current()
        if held is not None and asdict(held[0]) == asdict(binding):
            return held[1]
        spec = importlib.util.spec_from_file_location(
            "_provider_paired_ledger_owner", binding.helper,
        )
        if spec is None or spec.loader is None:
            raise ValueError("WI-LEDGER-RESOURCE-MISSING: paired ledger owner cannot load")
        module = importlib.util.module_from_spec(spec)
        binding.assert_current()
        spec.loader.exec_module(module)
        binding.assert_current()
        module._paired_source_binding = binding
        _LEDGER_OWNER_GENERATION = (binding, module)
        return module


def ledger_resource_options(control: Control) -> list[str]:
    validator = _ledger_owner().load_validator()
    if control.ledger_max_events is None and control.ledger_max_bytes is None:
        if control.resolved_ledger_budget is not None:
            raise ValueError("WI-LEDGER-RESOURCE-DRIFT: explicit wrapper admission was removed")
        return []
    budget = validator.resolve_ledger_resource_budget(
        control.ledger_max_events, control.ledger_max_bytes, managed=True,
    )
    held = control.resolved_ledger_budget
    if held is not None and (held.max_events, held.max_ledger_bytes) != (budget.max_events, budget.max_ledger_bytes):
        raise ValueError("WI-LEDGER-RESOURCE-DRIFT: wrapper resource transport changed after admission")
    if held is not None:
        budget = validator._ledger_resource_budget(held)
    return ["--ledger-max-events", str(budget.max_events),
            "--ledger-max-bytes", str(budget.max_ledger_bytes)]


def prepare_ledger_admission(control: Control, launch_args: list[str]):
    """Validate producer intent; implicit capacity belongs to the locked writer."""
    writer = _ledger_owner()
    validator = writer.load_validator()
    ledger_resource_options(control)
    # Reuse the actual producer's parsing/serialization, including option position.
    parsed = writer.build_parser().parse_args(launch_args)
    launch = writer.build_event(parsed, validator)
    known = (writer.serialize_event(launch) + "\n").encode("utf-8")
    if control.ledger_max_events is None and control.ledger_max_bytes is None:
        return None
    budget = validator.resolve_ledger_resource_budget(
        control.ledger_max_events, control.ledger_max_bytes, managed=True,
    )
    ledger = Path(control.ledger) / "agent-runs.jsonl"
    demand = validator.inspect_ledger_resource_demand(
        ledger, budget, source_bytes=None if ledger.exists() else b"",
        known_row_bytes=(known,), unknown_terminal_rows=1,
    )
    resolved = validator.resolve_ledger_resource_budget(
        budget.max_events, budget.max_ledger_bytes, demand=demand, managed=True,
    )
    if control.resolved_ledger_budget is None:
        control.resolved_ledger_budget = resolved
    return resolved


def run_ledger(runner: ProcessRunnerV1, args: list[str]) -> bool:
    binding = _ledger_helper_binding()
    if binding is None:
        return False
    try:
        result, stdout, stderr = run_support_command(
            runner,
            [sys.executable, str(binding.helper), *args],
            cwd=Path.cwd().resolve(),
            environment=_runner_support_environment(dict(os.environ)),
            timeout_secs=30,
            before_start=binding.assert_current,
        )
    except (OSError, ValueError):
        return False
    success = result.outcome == "success" and result.target_exit_code == 0
    if not success:
        # Retain a closed resource-cause vocabulary across the boolean boundary;
        # arbitrary helper output may contain private values and is not echoed.
        cause = re.search(rb"WI-LEDGER-RESOURCE-(?:INCOMPLETE|INVALID|MISSING|DRIFT)\b", stdout + b"\n" + stderr)
        if cause is not None:
            print("FAIL: " + cause.group().decode("ascii"), file=sys.stderr)
    return success


def codex_hook_health_helper(codex_home: Path) -> Path | None:
    adjacent_helper = Path(__file__).resolve().with_name("check-hook-health.py")
    if adjacent_helper.is_file():
        return adjacent_helper
    installed_helper = codex_home / "skills" / "lead" / "scripts" / "check-hook-health.py"
    if installed_helper.is_file():
        return installed_helper

    script_dir = Path(__file__).resolve().parent
    for repo_root in (script_dir.parent, script_dir.parents[2]):
        source_helper = repo_root / "scripts" / "check-hook-health.py"
        if (repo_root / "shared" / "AGENTS.shared.md").is_file() and source_helper.is_file():
            return source_helper
    return None


def _trust_probe_env(codex_home: Path) -> dict[str, str]:
    allowed = {
        "COMSPEC",
        "LANG",
        "LC_ALL",
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "TMPDIR",
        "WINDIR",
    }
    child = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    child["CODEX_HOME"] = str(codex_home)
    return child


def require_codex_hook_trust(
    runner: ProcessRunnerV1,
    command: list[str],
    codex_home: Path,
    query_cwd: Path,
    *,
    installed_root: Path | None = None,
    deadline_monotonic: float | None = None,
    cancellation_probe: Callable[[], bool] | None = None,
) -> int:
    if installed_root is not None and (
        not isinstance(installed_root, Path) or not installed_root.is_absolute()
        or any(ord(char) < 32 or ord(char) == 127 for char in str(installed_root))
    ):
        return fail("Codex installed hook root must be an explicit absolute path")
    helper = codex_hook_health_helper(codex_home)
    if helper is None:
        return fail("Codex hook trust helper was not found")
    host_os = "windows" if os.name == "nt" else "posix"
    # Keep the selected spelling: the health owner witnesses and resolves links.
    target = Path(os.path.abspath(codex_home / "hooks.json"))
    try:
        result, stdout, stderr = run_support_command(
            runner,
            [
                sys.executable,
                str(helper),
                "--target",
                str(target),
                "--platform",
                "codex",
                "--host-os",
                host_os,
                "--codex-trust-mode",
                "require",
                "--codex-command-json",
                json.dumps(command),
                "--codex-home",
                str(codex_home),
                "--query-cwd",
                str(query_cwd),
                *(["--installed-root", str(installed_root)] if installed_root is not None else []),
            ],
            cwd=query_cwd,
            environment=_trust_probe_env(codex_home),
            timeout_secs=30,
            deadline_monotonic=deadline_monotonic,
            cancellation_probe=cancellation_probe,
        )
    except (OSError, ValueError):
        return fail("Codex hook trust inventory query failed")
    if result.outcome != "success" or result.target_exit_code != 0:
        raw = stderr or stdout
        detail = " ".join(raw.decode("utf-8", errors="replace").split())[:512]
        return fail(detail or "Codex hook trust requirement failed")
    return 0


def ledger_common(
    control: Control,
    provider: str,
    model: str,
    effort: str,
    slug: str,
    *,
    role_provenance: ExternalRoleProvenance | None = None,
    provenance: ExecutionProvenance | None = None,
    launch_flags: tuple[str, ...] | list[str] | None = None,
) -> list[str]:
    external = provider in EXTERNAL_PROVIDER_NAMES
    frozen_role = role_provenance or (
        external_role_provenance(control, provider) if external else None
    )
    if provenance is not None:
        if launch_flags is None:
            launch_flags = provenance.launch_flags
        if (
            provider != provenance.provider
            or model != provenance.model
            or effort != provenance.effort
            or frozen_role is None
            or frozen_role.assigned_role != provenance.assigned_internal_role
            or normalize_launch_flags(provider, launch_flags) != provenance.launch_flags
        ):
            raise ValueError("E_EXTERNAL_PROVENANCE_MISMATCH")
    execution_role = frozen_role.execution_role if frozen_role is not None else "external-reviewer"
    values = [
        "--role",
        execution_role if external else (control.ledger_role or "none"),
        "--execution-role",
        execution_role,
        "--provider",
        provider,
        "--scope",
        f"external run: {slug}",
        "--model",
        model,
        "--effort",
        effort,
    ]
    if control.ledger_lane:
        values += ["--lane", control.ledger_lane]
    if control.ledger_artifact:
        values += ["--artifact", control.ledger_artifact]
    if external:
        values += ["--assigned-role", frozen_role.assigned_role]
        if launch_flags is not None:
            values += [
                "--launch-flags-json",
                json.dumps(
                    list(normalize_launch_flags(provider, launch_flags)),
                    ensure_ascii=True,
                    separators=(",", ":"),
                ),
            ]
    return values


def external_terminal_ledger_args(
    control: Control,
    provider: str,
    model: str,
    effort: str,
    slug: str,
    realization: dict[str, object] | None,
    *,
    provenance: ExecutionProvenance | None = None,
    expected_provenance: ExecutionProvenance | None = None,
) -> list[str]:
    common = [
        "--terminal-class", "external-nonauthorizing",
        "--authorizing", "false",
        "--actual-execution-path", "direct-external-cli",
    ]
    if realization is not None:
        raise ValueError("E_EXTERNAL_LEDGER_UNVERIFIED: unexpected provider realization")
    if provenance is None:
        values = list(common)
        if control.ledger_artifact:
            values += ["--artifact-identity", control.ledger_artifact]
        return values
    provenance = require_exact_execution_provenance(
        expected_provenance or provenance, provenance
    )
    return [
        *common,
        "--artifact-identity", provenance.artifact_identity,
        "--external-dispatch-id", provenance.external_dispatch_id,
        "--external-evidence-run-id", provenance.external_evidence_run_id,
        "--effort-mapping-loss", provenance.effort_mapping_loss,
    ]


def _final_nonblank_line(text: str) -> str:
    lines = [line.rstrip("\r") for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _kimi_gate_like(line: str) -> bool:
    """Classify only a bounded renderer-decorated leading gate attempt."""

    if line.startswith("\u2022 "):
        line = line.removeprefix("\u2022 ")
    elif line.startswith("  "):
        line = line.removeprefix("  ")
    return KIMI_GATE_LIKE.match(line) is not None


def _kimi_final_gate(text: str) -> str | None:
    """Accept only Kimi's known final-line decoration and one consistent verdict."""

    lines = [line.rstrip("\r") for line in text.splitlines() if line.strip()]
    if not lines:
        return None
    final = KIMI_RENDERED_GATE.fullmatch(lines[-1])
    if final is None:
        return None
    gate = final.group(1)
    gate_like = [line for line in lines if _kimi_gate_like(line)]
    return gate if gate_like == [lines[-1]] else None


def parse_codex_jsonl_result(data: bytes, result_max_bytes: int) -> _CodexNativeResult:
    observation = _CodexNativeResult()

    def refuse(message: str) -> None:
        raise ResultMaterializationError(message, observation)

    framing_complete = bool(data) and data.endswith(b"\n")
    thread_started = False
    in_turn = False
    invalid_order = False
    fatal = False
    for encoded_line in data.split(b"\n")[:-1]:
        if not encoded_line:
            refuse("Codex JSONL contains an empty record")
        try:
            line = encoded_line.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise ResultMaterializationError("Codex JSONL is not valid UTF-8", observation) from exc
        try:
            record = json.loads(line)
        except (ValueError, RecursionError) as exc:
            raise ResultMaterializationError("Codex JSONL contains a malformed record", observation) from exc
        if not isinstance(record, dict):
            refuse("Codex JSONL record is not an object")
        kind = record.get("type")
        if not isinstance(kind, str):
            observation.unknown_records += 1
            continue
        if kind == "thread.started":
            invalid_order |= thread_started or in_turn or observation.turn != "missing"
            thread_started = True
        elif kind == "turn.started":
            invalid_order |= not thread_started or in_turn or observation.turn == "failed"
            in_turn = True
            observation.turn = "incomplete"
            observation.selected = None
        elif kind in {"turn.completed", "turn.failed"}:
            invalid_order |= not in_turn
            in_turn = False
            if kind == "turn.failed":
                fatal = True
                observation.turn = "failed"
            else:
                observation.turn = "completed"
        elif kind == "error":
            fatal = True
            observation.diagnostic_records += 1
        elif kind not in {"item.started", "item.updated", "item.completed"}:
            observation.unknown_records += 1
            continue
        item = record.get("item")
        if kind not in {"item.started", "item.updated", "item.completed"}:
            continue
        if not isinstance(item, dict):
            observation.unknown_records += 1
            continue
        item_kind = item.get("type")
        if not isinstance(item_kind, str):
            observation.unknown_records += 1
            continue
        # Native warnings may be emitted outside a turn during initialization.
        invalid_order |= not in_turn and item_kind != "error"
        if item_kind == "error":
            observation.diagnostic_records += 1
            if not isinstance(item.get("message"), str):
                observation.unknown_records += 1
        elif item_kind in {
            "command_execution", "file_change", "mcp_tool_call",
            "collab_tool_call", "web_search",
        }:
            # rust-v0.162.1 exec_events::ThreadItemDetails; count lifecycle
            # records, never guessed distinct calls or payload-derived names.
            observation.operation_records += 1
            if item_kind != "web_search":
                operation_status = item.get("status")
                statuses = {"in_progress", "completed", "failed"}
                if item_kind == "command_execution":
                    statuses.add("declined")
                if not isinstance(operation_status, str) or operation_status not in statuses or (
                    kind == "item.completed" and operation_status == "in_progress"
                ):
                    observation.unknown_records += 1
                if isinstance(operation_status, str) and operation_status in {"failed", "declined"}:
                    observation.failed_operation_records += 1
        elif item_kind not in {"agent_message", "reasoning", "todo_list"}:
            observation.unknown_records += 1
        elif item_kind in {"agent_message", "reasoning"} and not isinstance(item.get("text"), str):
            observation.unknown_records += 1
        elif item_kind == "todo_list" and not isinstance(item.get("items"), list):
            observation.unknown_records += 1
        if (
            kind == "item.completed"
            and item_kind == "agent_message"
            and isinstance(item.get("text"), str)
        ):
            try:
                candidate = item["text"].encode("utf-8", errors="strict")
            except UnicodeEncodeError as exc:
                raise ResultMaterializationError("Codex agent text is not valid UTF-8", observation) from exc
            observation.selected = candidate
        elif kind == "item.completed" and item_kind == "agent_message":
            observation.selected = None
    if not framing_complete:
        refuse("Codex JSONL is empty or truncated")
    observation.parse_complete = True
    if invalid_order:
        observation.turn = "inconsistent"
        refuse("Codex JSONL contains inconsistent native event ordering")
    if fatal:
        if observation.turn != "failed":
            observation.turn = "fatal"
        refuse("Codex JSONL reports native failure")
    if in_turn or observation.turn != "completed":
        refuse("Codex JSONL has no successful completed native turn")
    if observation.selected is None:
        refuse("Codex JSONL contains no completed agent_message item")
    if len(observation.selected) > result_max_bytes:
        refuse(f"provider result exceeds configured maximum of {result_max_bytes} bytes")
    observation.materialization = "ok"
    return observation


def provider_capture_policy(capture_max_bytes: int) -> CapturePolicyV1:
    """Keep the provider's injected capture bound at its existing policy owner."""

    return CapturePolicyV1(
        "provider-capture-v1", capture_max_bytes, 0, 0, 64 * 1024
    )


def provider_windows_argv_profile_id(
    provider: str, executable: Path
) -> str | None:
    """Select one sealed runner profile without constructing observed evidence."""
    if os.name != "nt":
        return None
    if is_current_python_image(executable):
        return "python-validator-json-echo-v1"
    if provider == "kimi":
        return KIMI_WINDOWS_PROFILE_V1.profile_id
    return None


def kimi_provider_args() -> list[str]:
    """Delegate the exact Kimi ACP argv to the runner-owned profile."""

    return KIMI_WINDOWS_PROFILE_V1.build_args()


def run_provider_process(
    runner: ProcessRunnerV1,
    command: list[str],
    provider_args: list[str],
    child_environment: dict[str, str],
    query_cwd: Path,
    body: bytes | None,
    control: Control,
    provider: str | None = None,
    *,
    expected_executable_binding: ExecutableBindingV1 | None = None,
    dialogue: ProcessDialogueV1 | None = None,
    prepared_native_launch: PreparedNativeWindowsLaunchV1 | None = None,
    cancellation_probe: Callable[[], bool] | None = None,
) -> tuple[ProcessResultV1, bytes, bytes]:
    """Run one provider through the sole process/tree/I-O lifecycle owner."""

    executable = Path(os.path.abspath(command[0]))
    argv = (str(executable), *command[1:], *provider_args)
    sink = runner.mint_memory_capture_sink()
    request = ProcessRequestV1(
        schema_version=1,
        argv=argv,
        resolved_executable=executable,
        cwd=str(query_cwd),
        environment=tuple(
            EnvironmentRowV1(name, value) for name, value in child_environment.items()
        ),
        stdin_bytes=body,
        deadline_monotonic=(
            prepared_native_launch.deadline_monotonic
            if prepared_native_launch is not None else time.monotonic() + control.timeout_secs
        ),
        capture_policy=provider_capture_policy(control.capture_max_bytes),
        capture_sink_binding=sink,
        settle_policy=SettlePolicyV1(5.0),
        cancellation_probe=cancellation_probe,
        windows_argv_profile_id=(
            "native-parser-contract-v1" if prepared_native_launch is not None
            else provider_windows_argv_profile_id(provider or "python-support", executable)
        ),
        expected_executable_binding=expected_executable_binding,
        windows_parser_contract=(
            prepared_native_launch.parser_contract
            if prepared_native_launch is not None else None
        ),
    )
    if prepared_native_launch is not None:
        result = runner.run(
            request, dialogue=dialogue, prepared_native_launch=prepared_native_launch
        )
    elif dialogue is not None:
        result = runner.run(request, dialogue=dialogue)
    else:
        result = runner.run(request)
    return result, sink.bytes_for("stdout"), sink.bytes_for("stderr")


def provider_stream_result(
    result: ProcessResultV1, *, include_stderr: bool = True
) -> StreamCaptureResult:
    stdout, stderr = result.stdout, result.stderr
    stderr_digest = stderr.digest if include_stderr else hashlib.sha256(b"").hexdigest()
    digest = hashlib.sha256(
        b"provider-capture-v1\x00" + stdout.digest.encode("ascii")
        + b"\x00" + stderr_digest.encode("ascii")
    ).hexdigest()
    issues = list(result.cleanup_issues)
    if result.failure_id is not None:
        issues.append(result.failure_id)
    if not result.resources_closed or not result.tree.tree_empty:
        issues.append("process-unsettled")
    return StreamCaptureResult(
        overflow=stdout.truncated or (include_stderr and stderr.truncated),
        observed_bytes=stdout.observed_bytes + (
            stderr.observed_bytes if include_stderr else 0
        ),
        persisted_bytes=stdout.persisted_bytes + (
            stderr.persisted_bytes if include_stderr else 0
        ),
        digest=digest,
        issues=tuple(dict.fromkeys(issues)),
    )


def empty_provider_stream_result() -> StreamCaptureResult:
    """Return the fixed public capture projection for rejected Kimi output."""

    empty_digest = hashlib.sha256(b"").hexdigest()
    digest = hashlib.sha256(
        b"provider-capture-v1\x00"
        + empty_digest.encode("ascii")
        + b"\x00"
        + empty_digest.encode("ascii")
    ).hexdigest()
    return StreamCaptureResult(False, 0, 0, digest, ())


_OUTPUT_CREDENTIAL_LABEL = r"(?:api[_-]?key|token|secret|password)"
_OUTPUT_JSON_STRING = re.compile(r'"(?:\\.|[^"\\])*"')
_OUTPUT_LABEL_VALUE = re.compile(
    r'(?P<quoted>' + _OUTPUT_JSON_STRING.pattern + r')[ \t\r\n]*:[ \t\r\n]*'
    r"|(?<![\w-])(?P<bare>" + _OUTPUT_CREDENTIAL_LABEL + r")[ \t]*[:=][ \t]*",
    re.IGNORECASE,
)
_OUTPUT_AUTHORIZATION = re.compile(
    r"(?<![\w-])Authorization\s*:\s*Bearer\s+([^\s,;]+)", re.IGNORECASE
)
_OUTPUT_TEMPLATE = re.compile(r"(?:<[^<>]*>|\$\{[^{}]+\}|%[^%]+%)")
_OUTPUT_DRIVE_PATH = re.compile(r"""(?<![\w:/\\])[A-Za-z]:[/\\][^\s"'\x60,;]*""")


def _output_value_is_concrete(value: object) -> bool:
    if value is None or value == "" or value == [] or value == {}:
        return False
    if isinstance(value, str) and not value.strip():
        return False
    return not (
        isinstance(value, str) and _OUTPUT_TEMPLATE.fullmatch(value.strip())
    )


def _output_credential_class_echo(
    text: str, *, protocol_tokens: dict[int, str] | None = None
) -> bool:
    decoder = json.JSONDecoder()
    literals = list(_OUTPUT_JSON_STRING.finditer(text))
    visited_literals: set[int] = set()
    literal_index = 0
    previous_position = -1

    def literal_outcome(position: int) -> bool | None:
        nonlocal literal_index, previous_position
        if position < previous_position:
            literal_index = 0
        previous_position = position
        while literal_index < len(literals) and literals[literal_index].end() <= position:
            literal_index += 1
        if literal_index == len(literals):
            return None
        literal = literals[literal_index]
        if not literal.start() < position < literal.end():
            return None
        if literal.start() in visited_literals:
            return False
        visited_literals.add(literal.start())
        # Real serializer string boundaries, interpreted by the existing
        # JSON decoder; no guessed escaping or dynamic-string exemption.
        value = decoder.raw_decode(literal.group())[0]
        return _output_credential_class_echo(value)

    for match in _OUTPUT_AUTHORIZATION.finditer(text):
        interpreted = literal_outcome(match.start())
        if interpreted is not None:
            if interpreted:
                return True
            continue
        if _output_value_is_concrete(match.group(1)):
            return True
    for match in _OUTPUT_LABEL_VALUE.finditer(text):
        interpreted = literal_outcome(match.start())
        if interpreted is not None:
            if interpreted:
                return True
            continue
        label = (
            json.loads(match.group("quoted"))
            if match.group("quoted") is not None
            else match.group("bare")
        )
        credential = re.fullmatch(_OUTPUT_CREDENTIAL_LABEL, label, re.IGNORECASE)
        authorization = label.casefold() == "authorization"
        if not credential and not authorization:
            continue
        quoted = match.group("quoted") is not None
        rest = text[match.end():]
        if not quoted:
            lines = rest.splitlines()
            rest = lines[0].strip(" \t") if lines else ""
        if not quoted and not rest.strip():
            continue
        if quoted or rest.lstrip().startswith(('"', "{", "[")):
            value, _end = decoder.raw_decode(rest.lstrip(" \t\r\n"))
        else:
            value = rest.split()[0].rstrip(",;")
            if value.casefold() == "null":
                value = None
        if (
            credential and label == "token" and protocol_tokens is not None
            and protocol_tokens.get(match.start()) == value
        ):
            # Visit the actual value, interpreting only validated owner control slots.
            continue
        if credential and _output_value_is_concrete(value):
            return True
        if authorization and isinstance(value, str):
            bearer = re.fullmatch(r"Bearer\s+(.+)", value.strip(), re.IGNORECASE)
            if bearer and _output_value_is_concrete(bearer.group(1)):
                return True
    return False


def _terminal_protocol_token_positions(text: str) -> dict[int, str]:
    """Locate control slots in the actual JSON, never in field-name lookalikes."""
    decoder = json.JSONDecoder()
    positions: dict[int, str] = {}

    def visit(index: int, path: tuple[object, ...]) -> int:
        while text[index].isspace():
            index += 1
        if text[index] == "{":
            index += 1
            while True:
                while text[index].isspace():
                    index += 1
                if text[index] == "}":
                    return index + 1
                start = index
                key, index = decoder.raw_decode(text, index)
                while text[index].isspace():
                    index += 1
                if text[index] != ":":
                    raise ValueError("terminal JSON key")
                index += 1
                while text[index].isspace():
                    index += 1
                value, _end = decoder.raw_decode(text, index)
                if path + (key,) in {("token",), ("primaryOutcome", "token")}:
                    positions[start] = value
                index = visit(index, path + (key,))
                while text[index].isspace():
                    index += 1
                if text[index] == "}":
                    return index + 1
                if text[index] != ",":
                    raise ValueError("terminal JSON object")
                index += 1
        if text[index] == "[":
            index += 1
            item = 0
            while True:
                while text[index].isspace():
                    index += 1
                if text[index] == "]":
                    return index + 1
                index = visit(index, path + (item,))
                item += 1
                while text[index].isspace():
                    index += 1
                if text[index] == "]":
                    return index + 1
                if text[index] != ",":
                    raise ValueError("terminal JSON array")
                index += 1
        return decoder.raw_decode(text, index)[1]

    prefix = next((value for value in (RESULT_PREFIX, SDK_RESULT_PREFIX) if text.startswith(value)), "")
    visit(len(prefix), ())
    return positions


def _terminal_credential_class_echo(text: str, payload: dict[str, object]) -> bool:
    if _output_credential_class_echo(
        text, protocol_tokens=_terminal_protocol_token_positions(text)
    ):
        return True
    # The complete parsed subject is also visited, including every key/string and
    # nested JSON string. Only genuine protocol slots had contextual interpretation.
    pending: list[object] = [payload]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            pending.extend(item.keys())
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, str):
            if any(_output_credential_class_echo(view) for view in _output_safety_texts(item)):
                return True
    return False


def _output_safety_texts(value: object) -> list[str]:
    """Inspect actual JSON leaves and nested JSON text without guessing escapes."""
    pending = [value]
    texts: list[str] = []
    decoder = json.JSONDecoder()
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            texts.append(json.dumps(item, ensure_ascii=False))
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, str):
            texts.append(item)
            candidate = item.lstrip()
            if candidate.startswith(('"', "{", "[")):
                while candidate:
                    try:
                        decoded, end = decoder.raw_decode(candidate)
                    except ValueError:
                        break
                    if decoded != item:
                        pending.append(decoded)
                    candidate = candidate[end:].lstrip()
    return texts


def _sanitized_diagnostic(
    message: str, lifecycle: RunCaptureLifecycle | None
) -> str:
    sanitized = message
    if lifecycle is not None:
        for path in (lifecycle.run_dir, lifecycle.root):
            sanitized = sanitized.replace(str(path), "<capture>")
    sanitized = re.sub(
        r"(?i)\b" + _OUTPUT_CREDENTIAL_LABEL + r"\s*=\s*[^\s;]+",
        "<redacted>",
        sanitized,
    )
    return " ".join(sanitized.split())[:512]


def credential_scan_terminal(
    needles: tuple[bytes, ...],
    *,
    stdout: bytes,
    stderr: bytes,
) -> str | None:
    """Return the stable scanner outcome after both child streams are settled."""

    if any(needle in stdout or needle in stderr for needle in needles):
        return "E_EXTERNAL_PROVIDER_CREDENTIAL_ECHO"
    for stream in (stdout, stderr):
        for text in _output_safety_texts(stream.decode("utf-8", errors="strict")):
            if any(needle in text.encode("utf-8") for needle in needles) or _output_credential_class_echo(text):
                return "E_EXTERNAL_PROVIDER_CREDENTIAL_ECHO"
    return None


@lru_cache(maxsize=1)
def _machine_path_finder() -> object | None:
    """Load the in-process machine-path classifier once per wrapper process."""

    try:
        script_dir = Path(__file__).resolve().parent
        candidates = (
            script_dir.parent / "hooks" / "check-machine-local-path.py",
            script_dir / "universal-hooks" / "hooks" / "check-machine-local-path.py",
        )
        classifier = next(path for path in candidates if path.is_file())
        spec = importlib.util.spec_from_file_location("_kimi_machine_path_classifier", classifier)
        if spec is None or spec.loader is None:
            raise ValueError("classifier")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        finder = getattr(module, "find_machine_paths")
        return finder if callable(finder) else None
    except Exception:
        return None


def _machine_path_scan_terminal(stdout: bytes) -> str | None:
    try:
        finder = _machine_path_finder()
        if not callable(finder):
            return "E_EXTERNAL_PROVIDER_OUTPUT_SCAN_UNAVAILABLE"
        for text in _output_safety_texts(stdout.decode("utf-8", errors="strict")):
            uri_ranges = [
                match.span() for match in re.finditer(
                    r"""[A-Za-z][A-Za-z0-9+.-]*://[^\s"'<>]+""", text
                )
            ]
            if any(
                not _OUTPUT_TEMPLATE.search(match.group(0))
                and not any(start <= match.start() < end for start, end in uri_ranges)
                for match in _OUTPUT_DRIVE_PATH.finditer(text)
            ) or finder(text):
                return "E_EXTERNAL_PROVIDER_MACHINE_PATH_ECHO"
    except Exception:
        return "E_EXTERNAL_PROVIDER_OUTPUT_SCAN_UNAVAILABLE"
    return None


def provider_output_safety_scan_terminal(
    provider: str,
    needles: tuple[bytes, ...],
    *,
    stdout: bytes,
    stderr: bytes,
    serialized_line: bool = False,
) -> str | None:
    """Reuse the sole credential/path detectors for every public terminal line."""

    # A terminal JSON string (or a provider echo) may escape quotes, backslashes
    # and non-ASCII credentials. Scan the actual serializer representations too.
    escaped = tuple(
        json.dumps(needle.decode("utf-8", errors="strict"), ensure_ascii=ascii_only)[1:-1].encode("utf-8")
        for needle in needles
        for ascii_only in (False, True)
    )
    if serialized_line:
        try:
            serialized = stdout.decode("utf-8", errors="strict")
            payload = parse_provider_result(serialized)
            projection = _provider_result_scan_projection(payload)
            selected_output = json.dumps(
                projection, ensure_ascii=True, separators=(",", ":")
            ).encode("utf-8")
        except (UnicodeDecodeError, ValueError, TypeError):
            return "E_EXTERNAL_PROVIDER_OUTPUT_SCAN_UNAVAILABLE"
        exact = _merge_credential_needles(needles, escaped)
        if any(
            needle in view.encode("utf-8")
            for view in _output_safety_texts(projection)
            for needle in exact
        ) or any(needle in selected_output or needle in stderr for needle in exact):
            return "E_EXTERNAL_PROVIDER_CREDENTIAL_ECHO"
        if (
            _terminal_credential_class_echo(serialized, payload)
            or credential_scan_terminal(exact, stdout=b"", stderr=stderr) is not None
        ):
            return "E_EXTERNAL_PROVIDER_CREDENTIAL_ECHO"
    else:
        credential = credential_scan_terminal(
            _merge_credential_needles(needles, escaped), stdout=stdout, stderr=stderr
        )
        if credential is not None:
            return credential
    path_outcome = _machine_path_scan_terminal(stdout) or _machine_path_scan_terminal(stderr)
    if path_outcome is None and serialized_line:
        path_outcome = _machine_path_scan_terminal(
            json.dumps(payload, ensure_ascii=False).encode("utf-8")
        )
    return path_outcome


def _provider_terminal_line_safety(
    provider: str, needles: tuple[bytes, ...], line: str
) -> str | None:
    try:
        return provider_output_safety_scan_terminal(
            provider, needles, stdout=line.encode("utf-8", errors="strict"),
            stderr=b"", serialized_line=True,
        )
    except Exception:
        return "E_EXTERNAL_PROVIDER_OUTPUT_SCAN_UNAVAILABLE"


def classify_kimi_child_nonzero(stderr: bytes) -> str:
    """Map one settled Kimi child refusal to its closed public category."""

    try:
        text = stderr.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return "unknown"
    if "\x00" in text:
        return "unknown"
    categories: set[str] = set()
    structured_codes = {
        "provider.rate_limit": "rate_limit",
        "auth.login_required": "auth",
        "provider.auth_error": "auth",
        "provider.overloaded": "vendor",
        "provider.connection_error": "vendor",
    }
    for line in text.splitlines():
        normalized = line.strip()
        category = structured_codes.get(normalized)
        if category is not None:
            categories.add(category)
        if re.fullmatch(r"error: unknown (?:command|option)(?: [^\r\n]*)?", normalized):
            categories.add("invocation")
    return next(iter(categories)) if len(categories) == 1 else "unknown"


def output_safety_scan_failure_terminal(
    lifecycle: RunCaptureLifecycle, stable_id: str
) -> TerminalResult:
    return TerminalResult(
        lifecycle.prompt_path,
        "blocked",
        "none",
        stable_id,
        f"UNVERIFIED:{stable_id}",
        0,
    )


def _stderr_marker_count(data: bytes) -> int:
    return sum(
        1 for line in data.decode("utf-8", errors="replace").splitlines()
        if ERROR_MARKER.match(line)
    )


def materialize_terminal(
    lifecycle: RunCaptureLifecycle,
    provider: str,
    exit_code: int,
    result_max_bytes: int,
    *,
    stdout: bytes | None = None,
    stderr: bytes | None = None,
    stderr_marker_count: int | None = None,
    codex_stages: CodexStages | None = None,
) -> tuple[TerminalResult, str]:
    evidence_path = lifecycle.prompt_path
    captured_stdout = (
        stdout if stdout is not None else getattr(lifecycle, "_test_stdout", b"")
    )
    observation = None
    if provider == "codex":
        if codex_stages is not None:
            observation = _CodexNativeResult(
                selected=codex_stages.result(captured_stdout, result_max_bytes),
                parse_complete=True, turn="completed", materialization="ok",
                diagnostic_records=codex_stages.warnings,
            )
        else:
            observation = parse_codex_jsonl_result(captured_stdout, result_max_bytes)
        result_bytes = observation.selected
        assert result_bytes is not None
    else:
        if len(captured_stdout) > result_max_bytes:
            raise ResultMaterializationError(
                f"provider result exceeds configured maximum of {result_max_bytes} bytes"
            )
        result_bytes = captured_stdout
    stderr_bytes = stderr if stderr is not None else getattr(lifecycle, "_test_stderr", b"")
    result_text = result_bytes.decode("utf-8", errors="replace")
    marker_count = _stderr_marker_count(stderr_bytes) if stderr_marker_count is None else stderr_marker_count
    final_line = _final_nonblank_line(result_text)
    status, gate = "blocked", "none"
    if exit_code != 0:
        note = f"oracle: nonzero exit ({exit_code})"
        token = "FAILED:nonzero-exit"
    elif not result_bytes:
        note = "oracle: empty provider result"
        token = "UNVERIFIED:empty"
    elif marker_count and provider != "codex":
        note = f"oracle: err markers present ({marker_count})"
        token = "UNVERIFIED:err-markers"
    elif provider == "kimi":
        kimi_gate = _kimi_final_gate(result_text)
        if kimi_gate == "PASS":
            status, gate, note = "completed", "PASS", "oracle: final-line Kimi GATE: PASS"
            token = "COMPLETE:PASS"
        elif kimi_gate == "REVISE":
            status, gate, note = "revise", "REVISE", "oracle: final-line Kimi GATE: REVISE"
            token = "COMPLETE:REVISE"
        elif kimi_gate == "BLOCKED":
            status, gate, note = "blocked", "BLOCKED", "oracle: final-line Kimi GATE: BLOCKED"
            token = "COMPLETE:BLOCKED"
        else:
            note = "oracle: final line is not an anchored GATE verdict"
            token = "UNVERIFIED:no-gate-line"
    elif final_line == "GATE: PASS":
        status, gate, note = "completed", "PASS", "oracle: final-line GATE: PASS"
        token = "COMPLETE:PASS"
    elif final_line == "GATE: REVISE":
        status, gate, note = "revise", "REVISE", "oracle: final-line GATE: REVISE"
        token = "COMPLETE:REVISE"
    else:
        note = "oracle: final line is not an anchored GATE verdict"
        token = "UNVERIFIED:no-gate-line"
    if observation is not None:
        note = observation.note() + "; " + note
        if marker_count or observation.diagnostic_records or observation.failed_operation_records:
            note += "; diagnostic-health=adverse"
    return (
        TerminalResult(evidence_path, status, gate, note, token, marker_count),
        result_text,
    )


def combine_terminal_outcomes(
    exit_code: int,
    terminal: TerminalResult,
    cleanup: CleanupResult,
    lifecycle: RunCaptureLifecycle | None,
    *,
    external: bool = False,
    primary_terminal: TerminalResult | None = None,
) -> FinalOutcome:
    primary = primary_terminal or terminal
    cleanup_status = "complete" if cleanup.clean else "incomplete"
    cleanup_diagnostic = _sanitized_diagnostic("; ".join(cleanup.issues), lifecycle)
    if cleanup.clean:
        combined_exit = (
            exit_code
            if exit_code != 0
            else 1 if terminal.status == "blocked" else 0
        )
        token, status, gate, note = (
            terminal.token,
            terminal.status,
            terminal.gate,
            terminal.note,
        )
    else:
        combined_exit = exit_code if exit_code != 0 else 1
        token = (
            "UNVERIFIED:E_EXTERNAL_CAPTURE_CLEANUP"
            if external
            else "FAILED:cleanup-incomplete"
        )
        status, gate = "blocked", "none"
        note = (
            f"{terminal.note}; cleanup: incomplete ({len(cleanup.issues)}); "
            f"current={terminal.token}; primary={primary.token}"
        )
    return FinalOutcome(
        combined_exit,
        token,
        status,
        gate,
        note,
        exit_code,
        primary.token,
        primary.status,
        primary.gate,
        primary.note,
        cleanup_status,
        len(cleanup.issues),
        cleanup_diagnostic,
        cleanup.recovery_retained,
        terminal.stderr_marker_count,
    )


def settle_once(
    exit_code: int,
    terminal: TerminalResult,
    lifecycle: RunCaptureLifecycle,
    *,
    external: bool,
    primary_terminal: TerminalResult | None = None,
) -> FinalOutcome:
    """Complete cleanup/recovery before the caller emits the sole durable terminal."""

    try:
        cleanup = lifecycle.cleanup()
    except Exception:
        cleanup = _bounded_cleanup_result(
            ("cleanup-owner-failed",), recovery_retained=True
        )
    return combine_terminal_outcomes(
        exit_code,
        terminal,
        cleanup,
        lifecycle,
        external=external,
        primary_terminal=primary_terminal,
    )


def capture_overflow_terminal(stream: StreamCaptureResult) -> TerminalResult:
    return TerminalResult(
        Path("<stream-capture>"),
        "blocked",
        "none",
        (
            "stream: combined stdout/stderr capture exceeded configured maximum; "
            f"observedBytes={stream.observed_bytes}"
        ),
        "FAILED:capture-overflow",
        0,
    )


def serialized_safety_failure_outcome(
    outcome: FinalOutcome, stable_id: str
) -> FinalOutcome:
    """Return a path/detail-free blocked result after the public line fails scanning."""

    return FinalOutcome(
        outcome.exit_code if outcome.exit_code != 0 else 1,
        f"UNVERIFIED:{stable_id}",
        "blocked",
        "none",
        stable_id,
        outcome.primary_exit_code,
        outcome.primary_token,
        outcome.primary_status,
        outcome.primary_gate,
        outcome.primary_note,
        outcome.cleanup_status,
        outcome.cleanup_issue_count,
        "",
        outcome.recovery_retained,
        outcome.stderr_marker_count,
    )


def kimi_selected_receipt(
    selection: KimiCapabilitySelectionV1,
) -> dict[str, object]:
    return {
        "tools": list(selection.tools),
        "mcpNames": [server.name for server in selection.mcp_servers],
        "subagents": list(selection.subagents),
        "permission": selection.permission,
        "cwdSelected": selection.cwd is not None,
    }


def _validate_kimi_receipt_fields(
    selected: object, observed: object
) -> None:
    if (
        not isinstance(selected, dict)
        or set(selected)
        != {"tools", "mcpNames", "subagents", "permission", "cwdSelected"}
        or not isinstance(observed, dict)
        or set(observed)
        not in (
            {"toolCalls", "permissionDecisions"},
            {"toolCalls", "permissionDecisions", "observationsOmitted"},
        )
        or "observationsOmitted" in observed
        and observed.get("observationsOmitted") is not True
    ):
        raise ValueError("provider result Kimi capability evidence mismatch")

    def names(value: object) -> bool:
        return (
            isinstance(value, list)
            and all(
                isinstance(item, str)
                and bool(item)
                and not any(
                    ord(character) < 32 or ord(character) == 127
                    for character in item
                )
                for item in value
            )
            and len(value) == len(set(value))
        )

    if (
        not names(selected.get("tools"))
        or not names(selected.get("mcpNames"))
        or not names(selected.get("subagents"))
        or selected.get("permission") not in KIMI_ACP_PERMISSION_KINDS
        or type(selected.get("cwdSelected")) is not bool
    ):
        raise ValueError("provider result Kimi capability evidence mismatch")
    tool_calls = observed.get("toolCalls")
    decisions = observed.get("permissionDecisions")
    if (
        not isinstance(tool_calls, list)
        or not isinstance(decisions, list)
        or len(tool_calls) > KIMI_INVOCATION_MAX_RECORDS
        or len(decisions) > KIMI_INVOCATION_MAX_RECORDS
    ):
        raise ValueError("provider result Kimi capability evidence mismatch")
    tool_ids: set[str] = set()
    for item in tool_calls:
        if (
            not isinstance(item, dict)
            or set(item) != {"id", "title", "status"}
            or not names([item.get("id")])
            or not names([item.get("title")])
            or item.get("status") not in KIMI_ACP_TOOL_STATUSES
            or item.get("id") in tool_ids
        ):
            raise ValueError("provider result Kimi capability evidence mismatch")
        tool_ids.add(str(item["id"]))
    for item in decisions:
        if (
            not isinstance(item, dict)
            or set(item) != {"id", "title", "decision"}
            or not names([item.get("id")])
            or not names([item.get("title")])
            or item.get("decision") not in KIMI_ACP_PERMISSION_KINDS
        ):
            raise ValueError("provider result Kimi capability evidence mismatch")
    if len(
        _kimi_receipt_json({"selected": selected, "observed": observed})
    ) > AGENT_RUN_MAX_LINE_CHARS:
        raise ValueError("provider result Kimi capability evidence mismatch")


_SCAN_RECURSIVE = "scan-recursive"
_TRUSTED_WRAPPER = "trusted-wrapper"
_MIXED_WRAPPER = "mixed-wrapper"
_PRIMARY_OUTCOME_FIELD_PROVENANCE = {
    "exitCode": _TRUSTED_WRAPPER,
    "token": _TRUSTED_WRAPPER,
    "status": _TRUSTED_WRAPPER,
    "gate": _TRUSTED_WRAPPER,
    "note": _SCAN_RECURSIVE,
    "childNonzeroCategory": _TRUSTED_WRAPPER,
}
_PROVIDER_RESULT_FIELD_PROVENANCE = {
    "schema": _TRUSTED_WRAPPER,
    "provider": _SCAN_RECURSIVE,
    "model": _SCAN_RECURSIVE,
    "effort": _SCAN_RECURSIVE,
    "resultText": _SCAN_RECURSIVE,
    "exitCode": _TRUSTED_WRAPPER,
    "token": _TRUSTED_WRAPPER,
    "status": _TRUSTED_WRAPPER,
    "gate": _TRUSTED_WRAPPER,
    "note": _SCAN_RECURSIVE,
    "cancelled": _TRUSTED_WRAPPER,
    "timedOut": _TRUSTED_WRAPPER,
    "stderrMarkerCount": _TRUSTED_WRAPPER,
    "cleanupStatus": _TRUSTED_WRAPPER,
    "cleanupIssueCount": _TRUSTED_WRAPPER,
    "captureRecoveryRetained": _TRUSTED_WRAPPER,
    "primaryOutcome": _MIXED_WRAPPER,
    "authorizing": _TRUSTED_WRAPPER,
    "closesRunIds": _TRUSTED_WRAPPER,
    "independentVerificationRequired": _TRUSTED_WRAPPER,
    "terminalClass": _TRUSTED_WRAPPER,
    "actualExecutionPath": _SCAN_RECURSIVE,
    "assignedRole": _SCAN_RECURSIVE,
    "executionRole": _SCAN_RECURSIVE,
    "workItem": _SCAN_RECURSIVE,
    "assignedInternalRole": _SCAN_RECURSIVE,
    "launchFlags": _SCAN_RECURSIVE,
    "sdkExecution": _SCAN_RECURSIVE,
    "artifactIdentity": _SCAN_RECURSIVE,
    "externalDispatchId": _SCAN_RECURSIVE,
    "externalEvidenceRunId": _SCAN_RECURSIVE,
    "effortMappingLoss": _SCAN_RECURSIVE,
    "cleanupDiagnostic": _SCAN_RECURSIVE,
    "childNonzeroCategory": _TRUSTED_WRAPPER,
    "selected": _SCAN_RECURSIVE,
    "observed": _SCAN_RECURSIVE,
    "captureOverflow": _TRUSTED_WRAPPER,
    "captureObservedBytes": _TRUSTED_WRAPPER,
    "capturePersistedBytes": _TRUSTED_WRAPPER,
    "captureDigest": _TRUSTED_WRAPPER,
    "captureIssueCount": _TRUSTED_WRAPPER,
}


def _provider_result_scan_projection(payload: dict[str, object]) -> dict[str, object]:
    """Return only caller/provider-derived fields from one validated terminal payload."""

    if not set(payload).issubset(_PROVIDER_RESULT_FIELD_PROVENANCE):
        raise ValueError("provider result field provenance unavailable")
    _validate_provider_result_controls(payload)
    projection = {
        name: value
        for name, value in payload.items()
        if _PROVIDER_RESULT_FIELD_PROVENANCE[name] == _SCAN_RECURSIVE
    }
    primary = payload.get("primaryOutcome")
    if primary is not None:
        if (
            not isinstance(primary, dict)
            or not set(primary).issubset(_PRIMARY_OUTCOME_FIELD_PROVENANCE)
        ):
            raise ValueError("provider result primary field provenance unavailable")
        projection["primaryOutcome"] = {
            name: value
            for name, value in primary.items()
            if _PRIMARY_OUTCOME_FIELD_PROVENANCE[name] == _SCAN_RECURSIVE
        }
    return projection


def _validate_provider_verdict(payload: dict[str, object]) -> None:
    """A late refusal can suppress an earlier verdict, never substitute one."""
    primary = payload.get("primaryOutcome")
    if not isinstance(primary, dict):
        raise ValueError("provider result primary verdict unavailable")
    for record in (payload, primary):
        if (record.get("status"), record.get("gate")) not in (
            ("completed", "PASS"), ("revise", "REVISE"), ("blocked", "BLOCKED"),
            ("blocked", "none"), ("completed", "none"),
        ):
            raise ValueError("provider result verdict mismatch")
        token = record.get("token")
        if token in ("COMPLETE:PASS", "COMPLETE:REVISE", "COMPLETE:BLOCKED") and token != "COMPLETE:" + record["gate"]:
            raise ValueError("provider result token verdict mismatch")
    if (payload["gate"] != "none" or payload["status"] != "blocked") and (
        payload["gate"] != primary["gate"] or payload["status"] != primary["status"]
    ):
        raise ValueError("provider result primary verdict mismatch")


def _validate_provider_result_controls(payload: dict[str, object]) -> None:
    """Bind contextual treatment to the existing producer's closed protocol."""
    fixed = {
        "authorizing": False,
        "closesRunIds": [], "independentVerificationRequired": True,
        "terminalClass": "external-nonauthorizing",
    }
    schema = payload.get("schema")
    if schema == "orchestrarium.provider-result.v3":
        _validate_sdk_result_binding(payload)
    elif schema != "orchestrarium.provider-result.v2" or "sdkExecution" in payload:
        raise ValueError("provider result schema mismatch")
    if any(type(payload.get(key)) is not type(value) or payload.get(key) != value
           for key, value in fixed.items()):
        raise ValueError("provider result fixed control source mismatch")
    _validate_provider_verdict(payload)
    for controls in (payload, payload.get("primaryOutcome")):
        if not isinstance(controls, dict):
            raise ValueError("provider result primary field provenance unavailable")
        token = controls.get("token")
        if (
            not isinstance(token, str)
            or not (
                token in {
                    "COMPLETE:PASS", "COMPLETE:REVISE", "COMPLETE:BLOCKED",
                    "COMPLETE:EXTERNAL_NONAUTHORIZING", "FAILED:nonzero-exit",
                    "FAILED:capture-overflow", "FAILED:cleanup-incomplete",
                    "UNVERIFIED:empty", "UNVERIFIED:err-markers",
                    "UNVERIFIED:no-gate-line", "UNVERIFIED:result-materialization",
                }
                or re.fullmatch(r"UNVERIFIED:E_[A-Z0-9_]{1,127}", token, re.ASCII)
            )
            or type(controls.get("exitCode")) is not int
        ):
            raise ValueError("provider result control source mismatch")
    if payload.get("cleanupStatus") not in {"complete", "incomplete"}:
        raise ValueError("provider result cleanup source mismatch")
    for key in ("cancelled", "timedOut", "captureRecoveryRetained", "captureOverflow"):
        if key in payload and type(payload[key]) is not bool:
            raise ValueError("provider result boolean source mismatch")
    for key in ("stderrMarkerCount", "cleanupIssueCount", "captureObservedBytes",
                "capturePersistedBytes", "captureIssueCount"):
        if key in payload and (type(payload[key]) is not int or payload[key] < 0):
            raise ValueError("provider result count source mismatch")
    if "captureDigest" in payload and (
        not isinstance(payload["captureDigest"], str)
        or re.fullmatch(r"[a-f0-9]{64}", payload["captureDigest"], re.ASCII) is None
    ):
        raise ValueError("provider result capture source mismatch")
    if "childNonzeroCategory" in payload and (
        payload["childNonzeroCategory"] not in KIMI_CHILD_NONZERO_CATEGORIES
        or payload["primaryOutcome"].get("childNonzeroCategory") != payload["childNonzeroCategory"]
    ):
        raise ValueError("provider result child category source mismatch")


def build_provider_result_line(
    provider: str,
    model: str,
    effort: str,
    result_text: str,
    outcome: FinalOutcome,
    stream: StreamCaptureResult | None = None,
    *,
    cancelled: bool,
    timed_out: bool,
    realization: dict[str, str] | None = None,
    role_provenance: ExternalRoleProvenance | None = None,
    provenance: ExecutionProvenance | None = None,
    expected_provenance: ExecutionProvenance | None = None,
    child_nonzero_category: str | None = None,
    launch_flags: tuple[str, ...] | list[str] | None = None,
    kimi_selected: dict[str, object] | None = None,
    kimi_observed: dict[str, object] | None = None,
    process_result: ProcessResultV1 | None = None,
) -> str:
    if provenance is not None:
        provenance = require_exact_execution_provenance(
            expected_provenance or provenance, provenance
        )
    frozen_role = role_provenance or ExternalRoleProvenance("none", "none")
    frozen_launch_flags = (
        normalize_launch_flags(provider, launch_flags)
        if launch_flags is not None
        else provenance.launch_flags
        if provenance is not None
        else None
    )
    if provenance is not None and frozen_launch_flags != provenance.launch_flags:
        raise ValueError("E_EXTERNAL_PROVENANCE_MISMATCH")
    payload = {
        "schema": "orchestrarium.provider-result.v2",
        "provider": provider,
        "model": model,
        "effort": effort,
        "resultText": result_text,
        "exitCode": outcome.exit_code,
        "token": outcome.token,
        "status": outcome.status,
        "gate": outcome.gate,
        "note": outcome.note,
        "cancelled": cancelled,
        "timedOut": timed_out,
        "stderrMarkerCount": outcome.stderr_marker_count,
        "cleanupStatus": outcome.cleanup_status,
        "cleanupIssueCount": outcome.cleanup_issue_count,
        "captureRecoveryRetained": outcome.recovery_retained,
        "primaryOutcome": {
            "exitCode": outcome.primary_exit_code,
            "token": outcome.primary_token,
            "status": outcome.primary_status,
            "gate": outcome.primary_gate,
            "note": outcome.primary_note,
        },
        "authorizing": False,
        "closesRunIds": [],
        "independentVerificationRequired": True,
        "terminalClass": "external-nonauthorizing",
        "actualExecutionPath": (
            provenance.actual_execution_path
            if provenance is not None
            else "direct-external-cli"
        ),
        "assignedRole": frozen_role.assigned_role,
        "executionRole": frozen_role.execution_role,
    }
    if provenance is not None:
        payload.update(provenance.payload())
    elif frozen_launch_flags is not None:
        payload["launchFlags"] = list(frozen_launch_flags)
    if outcome.cleanup_diagnostic:
        payload["cleanupDiagnostic"] = outcome.cleanup_diagnostic
    if child_nonzero_category is not None:
        if child_nonzero_category not in KIMI_CHILD_NONZERO_CATEGORIES:
            raise ValueError("invalid Kimi child nonzero category")
        payload["childNonzeroCategory"] = child_nonzero_category
        payload["primaryOutcome"]["childNonzeroCategory"] = child_nonzero_category
    if kimi_selected is not None or kimi_observed is not None:
        if provider != "kimi" or kimi_selected is None or kimi_observed is None:
            raise ValueError("provider result Kimi capability evidence mismatch")
        _validate_kimi_receipt_fields(kimi_selected, kimi_observed)
        payload["selected"] = kimi_selected
        payload["observed"] = kimi_observed
    if stream is not None:
        if stream != empty_provider_stream_result() and (
            process_result is None
            or stream not in (
                provider_stream_result(process_result),
                provider_stream_result(process_result, include_stderr=False),
            )
        ):
            raise ValueError("provider result capture observation mismatch")
        payload.update(
            {
                "captureOverflow": stream.overflow,
                "captureObservedBytes": stream.observed_bytes,
                "capturePersistedBytes": stream.persisted_bytes,
                "captureDigest": stream.digest,
                "captureIssueCount": len(stream.issues),
            }
        )
    if realization is not None:
        raise ValueError("provider result realization is unsupported")
    _provider_result_scan_projection(payload)
    line = RESULT_PREFIX + json.dumps(
        payload, ensure_ascii=True, separators=(",", ":")
    )
    return line + "\n"


def build_minimal_provider_failure_line(
    provider: str,
    model: str,
    effort: str,
    *,
    stable_id: str,
    cancelled: bool,
    timed_out: bool,
    exit_code: int = 1,
    cleanup_status: str = "complete",
    cleanup_issue_count: int = 0,
    recovery_retained: bool = False,
    primary_outcome: FinalOutcome | None = None,
) -> str:
    """Build one detail-free V2 failure without depending on the full builder."""

    safe_provider = provider if provider in EXTERNAL_PROVIDER_NAMES else "unknown"
    safe_model = model if isinstance(model, str) and _MODEL_TOKEN.fullmatch(model) else "unavailable"
    safe_effort = effort if effort in EFFORTS or effort == "unsupported" else "unspecified"
    # Preserve only registered process failures in the V2 receipt grammar.
    if isinstance(stable_id, str) and stable_id in PROCESS_FAILURE_IDS:
        stable_id = "E_" + stable_id.replace("-", "_")
    safe_id = (
        stable_id
        if isinstance(stable_id, str)
        and re.fullmatch(r"E_[A-Z0-9_]{1,127}", stable_id, re.ASCII)
        else "E_EXTERNAL_PROVIDER_TERMINAL_BUILD_FAILED"
    )
    safe_cleanup = cleanup_status if cleanup_status in {"complete", "incomplete"} else "incomplete"
    safe_count = cleanup_issue_count if isinstance(cleanup_issue_count, int) and 0 <= cleanup_issue_count <= CLEANUP_ISSUE_LIMIT else CLEANUP_ISSUE_LIMIT
    safe_exit_code = (
        130
        if cancelled
        else 124
        if timed_out
        else exit_code
        if isinstance(exit_code, int) and 0 < exit_code <= 255
        else 1
    )
    token = f"UNVERIFIED:{safe_id}"
    payload = {
        "schema": "orchestrarium.provider-result.v2",
        "provider": safe_provider,
        "model": safe_model,
        "effort": safe_effort,
        "resultText": "",
        "exitCode": safe_exit_code,
        "token": token,
        "status": "blocked",
        "gate": "none",
        "note": safe_id,
        "cancelled": bool(cancelled),
        "timedOut": bool(timed_out),
        "stderrMarkerCount": 0,
        "cleanupStatus": safe_cleanup,
        "cleanupIssueCount": safe_count,
        "captureRecoveryRetained": bool(recovery_retained),
        "primaryOutcome": {
            "exitCode": safe_exit_code,
            "token": token,
            "status": "blocked",
            "gate": "none",
            "note": safe_id,
        },
        "authorizing": False,
        "closesRunIds": [],
        "independentVerificationRequired": True,
        "terminalClass": "external-nonauthorizing",
        "actualExecutionPath": "direct-external-cli",
        "assignedRole": "none",
        "executionRole": "none",
    }
    if primary_outcome is not None:
        # Preserve the producing failure/result identity without copying rejected
        # dynamic detail into the replacement line. It receives the same scanners.
        primary_note = (
            f"oracle: nonzero exit ({primary_outcome.primary_exit_code})"
            if primary_outcome.primary_exit_code != 0
            else primary_outcome.primary_token.partition(":")[2]
            if primary_outcome.primary_token.startswith("UNVERIFIED:E_")
            else ""
        )
        payload["primaryOutcome"] = {
            "exitCode": primary_outcome.primary_exit_code,
            "token": primary_outcome.primary_token,
            "status": primary_outcome.primary_status,
            "gate": primary_outcome.primary_gate,
            "note": primary_note,
        }
        if type(primary_outcome.stderr_marker_count) is not int or primary_outcome.stderr_marker_count < 0:
            raise ValueError("E_EXTERNAL_TERMINAL_MARKER_COUNT_INVALID")
        payload["stderrMarkerCount"] = primary_outcome.stderr_marker_count
    return RESULT_PREFIX + json.dumps(
        payload, ensure_ascii=True, separators=(",", ":")
    ) + "\n"


def _validate_sdk_result_binding(payload: dict[str, object]) -> None:
    """Validate SDK provenance through the existing paired ledger schema owner.

    This checks a received record, not admission, process settlement or authority.
    CLI records retain their original profile representation and reader behavior.
    """
    if payload.get("actualExecutionPath") != "direct-external-sdk" or "launchFlags" in payload:
        raise ValueError("provider result SDK execution path mismatch")
    validator = _ledger_owner().load_validator()
    validator.validate_sdk_execution(
        payload.get("sdkExecution"), provider=payload.get("provider"),
        model=payload.get("model"), effort=payload.get("effort"),
    )
    for name in (
        "workItem", "assignedRole", "artifactIdentity", "externalDispatchId",
        "externalEvidenceRunId", "effortMappingLoss",
    ):
        value = payload.get(name)
        if not isinstance(value, str) or not value.strip() or len(value) > 2048:
            raise ValueError("provider result SDK identity missing")
    if payload["externalDispatchId"] == payload["externalEvidenceRunId"]:
        raise ValueError("provider result SDK identities must be distinct")
    execution_role = payload.get("executionRole")
    selected = payload["sdkExecution"]
    if payload.get("provider") == "copilot":
        _roles, reviewers, workers, _unsupported = _external_role_taxonomy()
        valid_role = ((execution_role == "consultant" and payload.get("assignedRole") == "consultant")
                      or (execution_role == "external-reviewer" and payload.get("assignedRole") in reviewers)
                      or (execution_role == "external-worker" and payload.get("assignedRole") in workers))
        if not valid_role or selected.get("schemaVersion") != 2:
            raise ValueError("provider result Copilot SDK role binding mismatch")
    if execution_role in {"consultant", "external-worker"}:
        primary = payload.get("primaryOutcome")
        _roles, _reviewers, workers, _unsupported = _external_role_taxonomy()
        role_matches = (payload.get("assignedRole") == "consultant"
                        if execution_role == "consultant" else payload.get("assignedRole") in workers)
        provider = payload.get("provider")
        consultant_modes = {"codex": "read-only", "claude": "tool-restricted-read-only", "copilot": "tool-restricted-read-only"}
        mode_matches = (provider in consultant_modes
                        and selected.get("sandboxMode") == consultant_modes[provider]
                        if execution_role == "consultant" else
                        provider in {"codex", "claude", "copilot"} and selected.get("sandboxMode") == {"codex":"workspace-write", "claude":"tool-restricted-workspace-write", "copilot":"tool-restricted-workspace-write"}[provider]
                        and selected.get("schemaVersion") == 2)
        if (not role_matches or not mode_matches
                or payload.get("gate") != "none"
                or payload.get("status") not in {"completed", "blocked"}
                or not isinstance(primary, dict) or primary.get("gate") != "none"
                or primary.get("status") != payload.get("status")
                or primary.get("token") in {"COMPLETE:PASS", "COMPLETE:REVISE", "COMPLETE:BLOCKED"}
                or payload.get("token") in {"COMPLETE:PASS", "COMPLETE:REVISE", "COMPLETE:BLOCKED"}):
            raise ValueError("provider result SDK task role or outcome mismatch")
    elif execution_role != "external-reviewer" or selected.get("sandboxMode") in {"workspace-write", "tool-restricted-workspace-write"}:
        raise ValueError("provider result SDK review role mismatch")



def parse_provider_result(output: str) -> dict[str, object]:
    if "\r" in output:
        raise ValueError("provider result must use one newline-terminated record")
    if not output.endswith("\n") or output.count("\n") != 1:
        raise ValueError("provider result must contain exactly one line")
    line = output[:-1]
    prefix = next((value for value in (RESULT_PREFIX, SDK_RESULT_PREFIX) if line.startswith(value)), None)
    if prefix is None:
        raise ValueError("provider result prefix mismatch")
    encoded = line[len(prefix) :]

    def strict_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("provider result duplicate field")
            result[key] = value
        return result
    def reject_constant(value):
        raise ValueError("provider result nonfinite number")
    def finite_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError("provider result nonfinite number")
        return parsed
    decoder = json.JSONDecoder(object_pairs_hook=strict_pairs,
                               parse_constant=reject_constant, parse_float=finite_float)
    try:
        payload, end = decoder.raw_decode(encoded)
    except RecursionError as exc:
        raise ValueError("provider result nesting too deep") from exc
    if end != len(encoded) or not isinstance(payload, dict):
        raise ValueError("provider result must contain exactly one JSON object")
    sdk_result = payload.get("schema") == "orchestrarium.provider-result.v3"
    if (prefix == SDK_RESULT_PREFIX) != sdk_result:
        raise ValueError("provider result version prefix mismatch")
    if sdk_result:
        _validate_sdk_result_binding(payload)
        _provider_result_scan_projection(payload)
    elif payload.get("schema") != "orchestrarium.provider-result.v2" or "sdkExecution" in payload:
        raise ValueError("provider result schema mismatch")
    else:
        _validate_provider_verdict(payload)
    if not isinstance(payload.get("resultText"), str):
        raise ValueError("provider result resultText must be a string")
    if (
        not isinstance(payload.get("assignedRole"), str)
        or not isinstance(payload.get("executionRole"), str)
    ):
        raise ValueError("provider result role provenance mismatch")
    if (
        payload.get("authorizing") is not False
        or payload.get("closesRunIds") != []
        or payload.get("independentVerificationRequired") is not True
        or payload.get("terminalClass") != "external-nonauthorizing"
        or payload.get("actualExecutionPath") != (
            "direct-external-sdk" if sdk_result else "direct-external-cli"
        )
    ):
        raise ValueError("provider result nonauthorizing tuple mismatch")
    if "launchFlags" in payload:
        try:
            frozen, derived_model, derived_effort = normalize_launch_profile(
                str(payload.get("provider", "")), payload["launchFlags"]
            )
        except ValueError as exc:
            raise ValueError("provider result launchFlags mismatch") from exc
        if (
            payload.get("provider") == "kimi"
            and payload["launchFlags"] == []
            and payload.get("model") == "kimi-code/k3"
            and payload.get("effort") in {"high", "max"}
        ):
            pass
        elif (
            payload["launchFlags"] != list(frozen)
            or payload.get("model") != derived_model
            or payload.get("effort") != derived_effort
        ):
            raise ValueError("provider result launchFlags mismatch")
    child_category = payload.get("childNonzeroCategory")
    primary = payload.get("primaryOutcome")
    if child_category is not None:
        if (
            payload.get("provider") != "kimi"
            or child_category not in KIMI_CHILD_NONZERO_CATEGORIES
            or not isinstance(primary, dict)
            or primary.get("childNonzeroCategory") != child_category
        ):
            raise ValueError("provider result Kimi child nonzero category mismatch")
    elif isinstance(primary, dict) and "childNonzeroCategory" in primary:
        raise ValueError("provider result Kimi child nonzero category mismatch")
    selected = payload.get("selected")
    observed = payload.get("observed")
    if "selected" in payload or "observed" in payload:
        if payload.get("provider") != "kimi":
            raise ValueError("provider result Kimi capability evidence mismatch")
        _validate_kimi_receipt_fields(selected, observed)
    return payload


def read_back_external_terminal(
    control: Control,
    provider: str,
    launch_run_id: str,
    expected_provenance: ExecutionProvenance | None = None,
    expected_receipt: bytes | None = None,
) -> dict[str, object] | None:
    """Read the exact launch terminal. With receipt bytes, require the matching pair."""

    if not control.ledger or not launch_run_id:
        return None
    try:
        validator = _ledger_owner().load_validator()
        ledger_resource_options(control)
        budget = (None if control.ledger_max_events is None and control.ledger_max_bytes is None
            else validator.resolve_ledger_resource_budget(control.ledger_max_events, control.ledger_max_bytes))
        held = control.resolved_ledger_budget
        if held is not None:
            if (held.max_events, held.max_ledger_bytes) != (budget.max_events, budget.max_ledger_bytes):
                return None
            budget = validator._ledger_resource_budget(held)
        item = Path(os.path.abspath(control.ledger))
        ledger = item / "agent-runs.jsonl"
        raw, snapshot = validator._read_ledger_image(ledger, budget)
        lifecycle = validator.load_lifecycle_owner()
        try:
            budget, resource_inputs = lifecycle._admit_ledger_operation(
                item, ledger, raw, ledger_resource_budget=budget, validator=validator)
        except lifecycle.LifecycleError:
            return None
        errors = validator.validate_work_item(
            item, selected_ledger_bytes=raw, strict_revise=False,
            ledger_resource_budget=budget,
        )
        if errors:
            return None
        events = validator.load_jsonl(ledger, errors, source_bytes=raw, ledger_resource_budget=budget)
        if errors:
            return None
        terminals = [row for row in events if row.get("eventKind") == "terminal"
                     and row.get("launchRunId") == launch_run_id]
        if len(terminals) != 1:
            return None
        terminal = terminals[0]
        try:
            if snapshot is not None:
                lifecycle._verify_captured_file(snapshot, "WI-LEDGER-RESOURCE-DRIFT")
            if any(not predicate.qualify() for predicate in resource_inputs):
                return None
        except lifecycle.LifecycleError:
            return None
    except (OSError, KeyError, TypeError, ValueError):
        return None
    if (
        not isinstance(terminal.get("runId"), str)
        or terminal.get("provider") != provider
        or terminal.get("terminalClass") != "external-nonauthorizing"
        or terminal.get("authorizing") is not False
        or terminal.get("closesRunIds") != []
    ):
        return None
    if expected_provenance is not None:
        expected = expected_provenance.terminal_projection()
        if any(terminal.get(key) != value for key, value in expected.items()):
            return None
        if (
            terminal.get("runId") != expected_provenance.external_evidence_run_id
            or terminal.get("launchRunId") != expected_provenance.external_dispatch_id
        ):
            return None
    if expected_receipt is not None:
        if not TerminalReceiptV1.matches_ledger(expected_receipt, terminal):
            return None
        try:
            payload = parse_provider_result(expected_receipt.decode("utf-8"))
        except ValueError:
            return None
        if not TerminalReceiptV1.matches_outcome(payload, terminal):
            return None
    return terminal


def record_terminal(
    control: Control,
    provider: str,
    model: str,
    effort: str,
    slug: str,
    launch_run_id: str,
    outcome: FinalOutcome,
    *,
    cancelled: bool,
    timed_out: bool,
    result_delivered: bool,
    realization: dict[str, object] | None = None,
    runner: ProcessRunnerV1,
    role_provenance: ExternalRoleProvenance | None = None,
    provenance: ExecutionProvenance | None = None,
    expected_provenance: ExecutionProvenance | None = None,
    child_nonzero_category: str | None = None,
    launch_flags: tuple[str, ...] | list[str] | None = None,
    terminal_receipt_bytes: bytes | None = None,
) -> bool:
    if provenance is not None:
        provenance = require_exact_execution_provenance(
            expected_provenance or provenance, provenance
        )
    category_note = (
        f"; childNonzeroCategory={child_nonzero_category}"
        if child_nonzero_category is not None
        else ""
    )
    notes = (
        f"{outcome.note}; exitCode={outcome.exit_code}; "
        f"primaryExitCode={outcome.primary_exit_code}; "
        f"primaryToken={outcome.primary_token}; "
        f"cleanupStatus={outcome.cleanup_status}; "
        f"cleanupIssueCount={outcome.cleanup_issue_count}; "
        f"cleanupDiagnostic={outcome.cleanup_diagnostic or 'none'}; "
        f"cancelled={str(cancelled).lower()}; "
        f"timedOut={str(timed_out).lower()}; "
        f"resultDelivered={str(result_delivered).lower()}; "
        f"stderrMarkers={outcome.stderr_marker_count}{category_note}"
    )[:1024]
    args = [
        *ledger_resource_options(control),
        "--work-item",
        control.ledger or "",
        "append",
        *(
            ["--run-id", provenance.external_evidence_run_id]
            if provenance is not None
            else []
        ),
        *(
            ["--work-item-name", provenance.work_item]
            if provenance is not None
            else []
        ),
        "--status",
        outcome.status,
        "--gate",
        outcome.gate,
        "--event-kind",
        "terminal",
        "--launch-run-id",
        launch_run_id or f"setup-{slug}",
        "--evidence",
        (
            "command:provider-result-envelope-flushed"
            if result_delivered
            else "command:provider-result-envelope-not-delivered"
        ),
        "--notes",
        notes,
        *ledger_common(
            control,
            provider,
            model,
            effort,
            slug,
            role_provenance=role_provenance,
            provenance=provenance,
            launch_flags=launch_flags,
        ),
    ]
    args += external_terminal_ledger_args(
        control,
        provider,
        model,
        effort,
        slug,
        realization,
        provenance=provenance,
        expected_provenance=expected_provenance,
    )
    if terminal_receipt_bytes is not None:
        if type(terminal_receipt_bytes) is not bytes or not terminal_receipt_bytes or not terminal_receipt_bytes.endswith(b"\n"):
            raise ValueError("E_EXTERNAL_TERMINAL_RECEIPT_COMMIT_INVALID")
        args += ["--terminal-receipt-sha256", hashlib.sha256(terminal_receipt_bytes).hexdigest(),
                 "--terminal-receipt-size-bytes", str(len(terminal_receipt_bytes))]
    recorded = runner is not None and run_ledger(runner, args)
    if recorded and read_back_external_terminal(
        control, provider, launch_run_id, provenance, terminal_receipt_bytes
    ) is None:
        recorded = False
    if not recorded:
        print(
            f"FAIL: provider result is NOT in the ledger; launch {launch_run_id} "
            "stays unsettled.",
            file=sys.stderr,
        )
    return recorded


def commit_reserved_terminal(
    reserved_run: ReservedExternalRunV1, terminal_bytes: bytes, deliver_terminal,
) -> bool:
    """Publish already-scanned bytes through the one existing receipt owner.

    Ledger settlement and output scanning belong to the caller. A delivery
    failure never rolls back or overwrites the committed receipt.
    """
    if reserved_run.receipt.committed or reserved_run.finalized:
        print("FAIL: terminal receipt was already committed", file=sys.stderr)
        return False
    if reserved_run.state != "cleaned":
        raise ValueError("E_EXTERNAL_RESERVED_RUN_CLEANUP_REQUIRED")
    try:
        reserved_run.receipt.commit(terminal_bytes)
    except (OSError, ValueError) as exc:
        print(f"FAIL: terminal receipt commit failed: {type(exc).__name__}", file=sys.stderr)
        return False
    reserved_run.mark_finalized()
    try:
        deliver_terminal(terminal_bytes)
    except Exception:
        print("FAIL: E_EXTERNAL_PROVIDER_RESULT_STDOUT_FAILED", file=sys.stderr)
        return False
    return True


def finalize_reserved_run_once(
    control: Control,
    provider: str,
    model: str,
    effort: str,
    slug: str,
    launch_run_id: str,
    reserved_run: ReservedExternalRunV1,
    exit_code: int,
    stream: StreamCaptureResult | None = None,
    *,
    cancelled: bool = False,
    timed_out: bool = False,
    launch_error: str | None = None,
    realization: dict[str, object] | None = None,
    credential_needles: tuple[bytes, ...] = (),
    auth_output_scan_disposition: str | None = None,
    output_context: ProviderOutputContext | None = None,
    attempted: bool | None = None,
    role_provenance: ExternalRoleProvenance | None = None,
    provenance: ExecutionProvenance | None = None,
    raw_stdout: bytes | None = None,
    raw_stderr: bytes | None = None,
    process_result: ProcessResultV1 | None = None,
    runner: ProcessRunnerV1 | None = None,
    launch_flags: tuple[str, ...] | list[str] | None = None,
    stable_failure_id: str | None = None,
    recheck_snapshot: Callable[[], None] | None = None,
    kimi_observed: dict[str, object] | None = None,
) -> int:
    terminal_receipt = reserved_run.receipt
    lifecycle = reserved_run.lifecycle

    def deliver_terminal(payload: bytes) -> None:
        if reserved_run.operation is not None:
            operation = reserved_run.operation
            if operation.terminal_bytes is not None:
                raise ValueError("E_KIMI_TERMINAL_ALREADY_DELIVERED")
            operation.terminal_bytes = payload
            # Session identity is optional public metadata, not another result.
            # Apply the same captured-credential and path scan before exporting
            # it; unsafe identity never erases the already-scanned native result.
            session_id = operation.exchange.session_id if operation.exchange is not None else None
            if isinstance(session_id, str):
                try:
                    if session_id.strip() and len(session_id.encode("utf-8")) <= 4096:
                        probe = parse_provider_result(payload.decode("utf-8", errors="strict"))
                        probe["resultText"] = session_id
                        line = RESULT_PREFIX + json.dumps(probe, ensure_ascii=True, separators=(",", ":")) + "\n"
                        if _provider_terminal_line_safety(provider, credential_needles, line) is None:
                            operation.native_session_id = session_id
                except (ValueError, TypeError, UnicodeError):
                    pass
            return
        binary_stdout = sys.stdout.buffer
        write_all_bytes(payload, binary_stdout.write)
        binary_stdout.flush()

    if output_context is None and reserved_run._output_context is not None:
        output_context = reserved_run._output_context
        credential_needles = output_context.needles
    if attempted is None:
        attempted = reserved_run._attempted
    if terminal_receipt.committed:
        print("FAIL: terminal receipt was already committed", file=sys.stderr)
        return 1
    if lifecycle is None:
        cleanup = reserved_run.cleanup_once()
        line = build_minimal_provider_failure_line(
            provider,
            model,
            effort,
            stable_id=stable_failure_id or "E_EXTERNAL_PROVIDER_PRELAUNCH_FAILED",
            cancelled=cancelled,
            timed_out=timed_out,
            exit_code=exit_code,
            cleanup_status="complete" if cleanup.clean else "incomplete",
            cleanup_issue_count=len(cleanup.issues),
            recovery_retained=cleanup.recovery_retained,
        )
        minimal_scan = _provider_terminal_line_safety(provider, credential_needles, line)
        if minimal_scan is not None:
            print(f"FAIL: {minimal_scan}", file=sys.stderr)
            return 130 if cancelled else 124 if timed_out else exit_code if exit_code != 0 else 1
        terminal_bytes = line.encode("utf-8", errors="strict")
        if not commit_reserved_terminal(reserved_run, terminal_bytes, deliver_terminal):
            return 1
        return 130 if cancelled else 124 if timed_out else exit_code if exit_code != 0 else 1

    if provenance is not None:
        provenance = require_exact_execution_provenance(provenance, provenance)
    frozen_role = role_provenance or external_role_provenance(control, provider)
    complete_kimi_stdout_overflow = (
        provider == "kimi"
        and process_result is not None
        and process_result.outcome == "success"
        and process_result.failure_id is None
        and process_result.target_exit_code == 0
        and process_result.stdin.complete
        and process_result.resources_closed
        and process_result.tree.tree_empty
        and process_result.tree.direct_reaped
        and process_result.stdout.truncated
        and not process_result.stderr.truncated
        and not process_result.cleanup_issues
        and raw_stdout is not None
        and raw_stderr is not None
        and not cancelled
        and not timed_out
        and launch_error is None
    )
    raw_streams_settled = (
        process_result is not None
        and process_result.resources_closed
        and process_result.tree.tree_empty
        and process_result.tree.direct_reaped
        and (not process_result.stdout.truncated or complete_kimi_stdout_overflow)
        and not process_result.stderr.truncated
        and raw_stdout is not None
        and raw_stderr is not None
    )
    scan_outcome: str | None = None
    scan_unavailable = "E_EXTERNAL_PROVIDER_OUTPUT_SCAN_UNAVAILABLE"
    prechild_setup_failure = (
        attempted is False
        and launch_error is not None
        and process_result is None
        and stream is None
        and raw_stdout is None
        and raw_stderr is None
    )
    context_valid = isinstance(output_context, ProviderOutputContext)
    if context_valid:
        try:
            output_context.__post_init__()
            context_valid = credential_needles == output_context.needles
        except (ValueError, UnicodeDecodeError):
            context_valid = False
    # Private transport must be complete before selection; its content is not
    # itself a public representation. The selected text is checked below.
    if not context_valid or not (
        (raw_streams_settled and attempted is not False) or prechild_setup_failure
    ):
        scan_outcome = scan_unavailable
    if (
        stream is not None
        and stream.overflow
        and not complete_kimi_stdout_overflow
    ):
        scan_outcome = scan_unavailable
    if process_result is not None:
        observed_stream = provider_stream_result(process_result)
        if stream != observed_stream:
            scan_outcome = scan_unavailable
        # Computed public capture metadata is taken from the actual observation.
        stream = observed_stream
    marker_count = _stderr_marker_count(raw_stderr or b"")
    primary_terminal: TerminalResult | None = (
        TerminalResult(
            lifecycle.prompt_path, "blocked", "none",
            f"oracle: nonzero exit ({exit_code})", "FAILED:nonzero-exit", marker_count,
        ) if exit_code != 0 else None
    )
    combined_exit = exit_code
    if prechild_setup_failure and scan_outcome is None:
        result_text = ""
        terminal = output_safety_scan_failure_terminal(lifecycle, launch_error)
        primary_terminal = terminal
        combined_exit = exit_code if exit_code != 0 else 1
    elif scan_outcome is not None:
        result_text = ""
        terminal = output_safety_scan_failure_terminal(lifecycle, scan_outcome)
        if (
            stream is not None
            and stream.overflow
            and not complete_kimi_stdout_overflow
        ):
            primary_terminal = capture_overflow_terminal(stream)
        elif launch_error or cancelled or timed_out or exit_code != 0:
            primary_terminal = TerminalResult(
                lifecycle.prompt_path, "blocked", "none",
                "supervision: cancelled" if cancelled else "supervision: timeout" if timed_out
                else _sanitized_diagnostic(launch_error, lifecycle) if launch_error
                else f"oracle: nonzero exit ({exit_code})",
                "FAILED:nonzero-exit", marker_count,
            )
        combined_exit = exit_code if exit_code != 0 else 1
    elif (
        stream is not None
        and stream.overflow
        and not complete_kimi_stdout_overflow
    ):
        result_text = ""
        terminal = capture_overflow_terminal(stream)
        combined_exit = exit_code if exit_code != 0 else 1
    else:
        try:
            terminal, result_text = materialize_terminal(
                lifecycle,
                provider,
                exit_code,
                control.result_max_bytes,
                stdout=raw_stdout,
                stderr=raw_stderr,
                stderr_marker_count=marker_count,
                **({"codex_stages": control.codex_stages} if control.codex_stages is not None else {}),
            )
        except (OSError, ValueError, ResultMaterializationError) as exc:
            result_text = ""
            observation = getattr(exc, "observation", None)
            note = "result materialization failed"
            if isinstance(observation, _CodexNativeResult):
                note = observation.note() + "; " + note
                if marker_count or observation.diagnostic_records or observation.failed_operation_records:
                    note += "; diagnostic-health=adverse"
            terminal = TerminalResult(
                lifecycle.prompt_path,
                "blocked",
                "none",
                note,
                "UNVERIFIED:result-materialization",
                marker_count,
            )
            if primary_terminal is not None and observation is not None:
                primary_terminal = replace(primary_terminal, note=note + "; " + primary_terminal.note)
            combined_exit = exit_code if exit_code != 0 else 1
            print("FAIL: result materialization failed", file=sys.stderr)
        else:
            primary_terminal = terminal
            try:
                scan_outcome = provider_output_safety_scan_terminal(
                    provider,
                    credential_needles,
                    stdout=result_text.encode("utf-8", errors="strict"),
                    stderr=b"",
                )
            except Exception:
                scan_outcome = scan_unavailable
            if scan_outcome is not None:
                result_text = ""
                terminal = replace(
                    output_safety_scan_failure_terminal(lifecycle, scan_outcome),
                    stderr_marker_count=primary_terminal.stderr_marker_count,
                )
            elif terminal.token.startswith("COMPLETE:"):
                terminal = TerminalResult(
                    terminal.evidence_path,
                    terminal.status,
                    terminal.gate,
                    terminal.note,
                    "COMPLETE:EXTERNAL_NONAUTHORIZING",
                    terminal.stderr_marker_count,
                )
    child_nonzero_category = None
    if (
        provider == "kimi"
        and scan_outcome is None
        and process_result is not None
        and process_result.target_exit_code not in (None, 0)
        and process_result.failure_id is None
        and not cancelled
        and not timed_out
        and launch_error is None
        and (stream is None or not stream.issues)
    ):
        child_nonzero_category = classify_kimi_child_nonzero(raw_stderr)
    public_stream = stream
    if provider == "kimi":
        public_stream = (
            stream
            if scan_outcome is not None and stream is not None and stream.overflow
            else empty_provider_stream_result()
            if scan_outcome is not None
            else empty_provider_stream_result()
            if process_result is None
            else provider_stream_result(process_result, include_stderr=False)
        )
    terminal = replace(terminal, stderr_marker_count=marker_count)
    cleanup = reserved_run.cleanup_once()
    outcome = combine_terminal_outcomes(
        combined_exit,
        terminal,
        cleanup,
        lifecycle,
        external=True,
        primary_terminal=primary_terminal,
    )
    if outcome.cleanup_status != "complete":
        print(
            "FAIL: secure capture cleanup did not complete",
            file=sys.stderr,
        )

    if launch_error:
        print(f"FAIL: {launch_error}", file=sys.stderr)

    terminal_outcome = outcome
    kimi_selected_evidence = (
        kimi_selected_receipt(control.kimi_capabilities)
        if provider == "kimi" and (control.kimi_capabilities_file is not None or reserved_run.operation is not None)
        else None
    )
    if kimi_selected_evidence is None:
        kimi_observed_evidence = kimi_observed
    elif kimi_observed is None:
        kimi_observed_evidence = empty_kimi_observed_receipt()
    else:
        kimi_observed_evidence = kimi_observed
    build_failure = None
    try:
        line = build_provider_result_line(
            provider,
            model,
            effort,
            result_text,
            outcome,
            public_stream,
            cancelled=cancelled,
            timed_out=timed_out,
            realization=realization,
            role_provenance=frozen_role,
            provenance=provenance,
            expected_provenance=provenance,
            child_nonzero_category=child_nonzero_category,
            launch_flags=launch_flags,
            kimi_selected=kimi_selected_evidence,
            kimi_observed=kimi_observed_evidence,
            process_result=process_result,
        )
    except Exception:
        build_failure = "E_EXTERNAL_PROVIDER_TERMINAL_BUILD_FAILED"
        terminal_outcome = serialized_safety_failure_outcome(outcome, build_failure)
        line = build_minimal_provider_failure_line(
            provider,
            model,
            effort,
            stable_id=build_failure,
            exit_code=terminal_outcome.exit_code,
            cancelled=cancelled,
            timed_out=timed_out,
            cleanup_status=outcome.cleanup_status,
            cleanup_issue_count=outcome.cleanup_issue_count,
            recovery_retained=outcome.recovery_retained,
            primary_outcome=terminal_outcome,
        )

    release_failure = _provider_terminal_line_safety(provider, credential_needles, line)
    # A refused line can still carry a primary verdict from before the
    # source changed. Invalidate that verdict but preserve prior failures.
    if recheck_snapshot is not None and (result_text or outcome.primary_gate != "none"):
        try:
            recheck_snapshot()
        except (Exception, KeyboardInterrupt) as exc:
            cancelled = cancelled or isinstance(exc, KeyboardInterrupt)
            reason = "E_EXTERNAL_PROVIDER_CANCELLED" if cancelled else "E_EXTERNAL_PROMPT_INVALID"
            release_failure = release_failure or build_failure or scan_outcome or reason
            if cancelled:
                outcome = replace(outcome, exit_code=130)
            if outcome.primary_status != "blocked" or outcome.primary_gate != "none":
                outcome = replace(
                    outcome, primary_status="blocked", primary_gate="none",
                    primary_token=f"UNVERIFIED:{reason}", primary_note=reason,
                )
    if release_failure is not None:
        result_text = ""
        public_stream = None
        terminal_outcome = serialized_safety_failure_outcome(outcome, release_failure)
        line = build_minimal_provider_failure_line(
            provider,
            model,
            effort,
            stable_id=release_failure,
            exit_code=terminal_outcome.exit_code,
            cancelled=cancelled,
            timed_out=timed_out,
            cleanup_status=outcome.cleanup_status,
            cleanup_issue_count=outcome.cleanup_issue_count,
            recovery_retained=outcome.recovery_retained,
            primary_outcome=terminal_outcome,
        )
        replacement_scan = _provider_terminal_line_safety(provider, credential_needles, line)
        if replacement_scan is not None:
            print(f"FAIL: {replacement_scan}", file=sys.stderr)
            return terminal_outcome.exit_code if terminal_outcome.exit_code != 0 else 1

    terminal_bytes = line.encode("utf-8", errors="strict")
    delivered = commit_reserved_terminal(reserved_run, terminal_bytes, deliver_terminal)
    if not delivered and not reserved_run.finalized:
        return terminal_outcome.exit_code if terminal_outcome.exit_code != 0 else 1

    if control.ledger:
        try:
            recorded = record_terminal(
                control,
                provider,
                model,
                effort,
                slug,
                launch_run_id,
                terminal_outcome,
                cancelled=cancelled,
                timed_out=timed_out,
                result_delivered=delivered,
                realization=realization,
                runner=runner,
                role_provenance=frozen_role,
                provenance=provenance,
                expected_provenance=provenance,
                child_nonzero_category=child_nonzero_category,
                launch_flags=launch_flags,
                terminal_receipt_bytes=terminal_bytes,
            )
        except Exception:
            recorded = False
        if not recorded:
            print("FAIL: E_EXTERNAL_TERMINAL_LEDGER_APPEND_FAILED", file=sys.stderr)
            return terminal_outcome.exit_code if terminal_outcome.exit_code != 0 else 1
    return terminal_outcome.exit_code if delivered else (terminal_outcome.exit_code or 1)


def _launch_sdk_review(operation, reserved_run: ReservedExternalRunV1, *, cancellation=None) -> int:
    """Keep SDK receiving separate from the CLI terminal/ledger finalizer."""
    recovery = None
    try:
        lifecycle = reserved_run.acquire_capture(operation.request.provider, "sdk-review")
        reserved_run.mark_initialized(lifecycle)
        # The actual acquired namespace, not a guessed future capture path, is
        # bound before any SDK worker or process runner can be constructed.
        lifecycle._validate_identity()
        bind_capture = getattr(operation, "bind_capture_directory", None)
        if callable(bind_capture):
            bind_capture(lifecycle.run_dir)
        elif getattr(getattr(operation, "request", None), "write_workspace", None) is not None:
            raise ValueError("E_CODEX_SDK_CAPTURE_BINDING_REQUIRED")
        runner = ProcessRunnerV1()
        close_error = None
        interrupted = None
        try:
            try:
                operation.execute(runner)
                lifecycle.arm_evidence_retention()
            except KeyboardInterrupt as error:
                if cancellation is not None:
                    cancellation.set()
                has_evidence = getattr(operation, "has_interrupted_evidence", None)
                if not callable(has_evidence) or not has_evidence():
                    raise
                interrupted = error
                lifecycle.arm_evidence_retention()
        finally:
            try:
                closed = runner.close()
            except BaseException as error:
                close_error = error
                closed = None
        close_incomplete = (closed is None or closed.outcome != "closed" or closed.failure_id is not None
                            or closed.unsettled_run_token_sha256)
        if interrupted is not None and close_incomplete:
            print("FAIL: E_SDK_REVIEW_RUNNER_CLOSE_INCOMPLETE", file=sys.stderr)
        try:
            recovery = lifecycle.persist_recovery_evidence(
                operation.recovery_bytes(), max_bytes=operation.recovery_max_bytes,
            )
        except BaseException as persistence_error:
            if interrupted is not None:
                print("FAIL: E_SDK_REVIEW_DIAGNOSTIC_PERSISTENCE_INCOMPLETE", file=sys.stderr)
                if close_error is not None:
                    interrupted.add_note("SDK runner close also failed")
                raise interrupted from persistence_error
            if close_error is not None and not isinstance(close_error, Exception):
                close_error.add_note("SDK diagnostic persistence incomplete")
                raise close_error from persistence_error
            raise
        if interrupted is not None:
            if close_error is not None:
                raise interrupted from close_error
            raise interrupted
        if close_error is not None and not isinstance(close_error, Exception):
            raise close_error
        if close_incomplete:
            return fail("E_SDK_REVIEW_RUNNER_CLOSE_INCOMPLETE")
        result = operation.receive()
        lifecycle.release_evidence_retention()
        recovery = None
        cleanup = reserved_run.cleanup_once()
        if not cleanup.clean:
            return fail("E_SDK_REVIEW_CAPTURE_CLEANUP_INCOMPLETE")

        def deliver(payload: bytes) -> None:
            binary_stdout = sys.stdout.buffer
            write_all_bytes(payload, binary_stdout.write)
            binary_stdout.flush()

        if not commit_reserved_terminal(reserved_run, result.terminal_bytes, deliver):
            return 1
        return result.exit_code
    except KeyboardInterrupt:
        return fail("E_SDK_REVIEW_INTERRUPTED_RECEIVING_UNCONFIRMED", 130)
    except Exception:
        # Never fabricate a CLI/preworker observation after uncertain SDK effects.
        # Only scanned diagnostic custody survives CLI exit, never a creator seal.
        return fail("E_SDK_REVIEW_RECEIVING_UNCONFIRMED")
    finally:
        cleanup = reserved_run.cleanup_once()
        if recovery is not None and cleanup.recovery_retained:
            print(f"SDK diagnostic retained: {recovery[0]} sha256={recovery[1]}", file=sys.stderr)
        elif (cleanup.recovery_retained and reserved_run.lifecycle is not None
              and reserved_run.lifecycle._evidence_retention):
            print(f"SDK diagnostic custody incomplete: {reserved_run.lifecycle.run_dir} "
                  "(content not verified)", file=sys.stderr)

def _qualify_managed_model_launch(provider: str, selected: PolicyBoundLaunch, *,
                                  runtime_namespace: Path | None = None) -> None:
    """Use actual assigned-role provenance, not filename, flags or a guessed role."""
    # Low is excluded for every Orchestrarium launch, including direct-user lanes.
    if selected.role_provenance.assigned_role == "none" and selected.effort != "low":
        return
    reason = _load_model_launch_policy(runtime_namespace=runtime_namespace).qualify_launch(
        provider, selected.model, selected.effort,
        user_approved_launch=selected.control.user_approved_launch,
        task_class=selected.control.task_class,
        astra_task_authorization=selected.control.astra_task_authorization)
    if reason is not None:
        raise ValueError("E_MODEL_LAUNCH_POLICY_DENIED: " + reason)


def _copilot_sdk_setup_before_reserve(
    operation, cancellation: threading.Event,
) -> CopilotSdkInstallRequired | int | None:
    """Return a setup requirement only after the metadata probe settles."""
    runner = ProcessRunnerV1()
    requirement = None
    probe_failed = False
    try:
        requirement = operation.probe_copilot_sdk_install_requirement(runner)
    except KeyboardInterrupt:
        cancellation.set()
    except Exception:
        probe_failed = True
    finally:
        try:
            closed = runner.close()
        except KeyboardInterrupt:
            cancellation.set()
            closed = None
        except Exception:
            closed = None
    if (closed is None or closed.outcome != "closed" or closed.failure_id is not None
            or closed.unsettled_run_token_sha256):
        return fail("E_COPILOT_SDK_SETUP_PROBE_CLOSE_INCOMPLETE")
    if cancellation.is_set():
        return fail("E_COPILOT_SDK_SETUP_PROBE_CANCELLED", 130)
    if time.monotonic() >= operation.deadline:
        return fail("E_COPILOT_SDK_SETUP_PROBE_DEADLINE", 124)
    if probe_failed:
        return fail("E_COPILOT_SDK_SETUP_PROBE_FAILED")
    return requirement


@dataclass(frozen=True)
class ClaudeWindowsLaunch:
    """Trusted, per-call operator input. Never deserialize this from a request."""

    parser: WindowsParserContractV1
    executable: ExecutableBindingV1
    arguments: tuple[str, ...]
    recheck_settings: Callable[[], None]


def launch(
    provider: str,
    argv: list[str],
    *,
    native_parser_contract: WindowsParserContractV1 | None = None,
    claude_windows: ClaudeWindowsLaunch | None = None,
    operation: KimiOperationBindingV1 | None = None,
    stdin_snapshot: bytes | None = None,
    codex_stages: CodexStages | None = None,
    recheck_snapshot: Callable[[], None] | None = None,
    runtime_namespace: Path | None = None,
) -> int:
    """Project the owned launch result onto the existing public process contract."""
    outcome = _launch_with_setup_outcome(
        provider, argv, native_parser_contract=native_parser_contract, operation=operation,
        claude_windows=claude_windows,
        runtime_namespace=runtime_namespace, stdin_snapshot=stdin_snapshot,
        codex_stages=codex_stages,
        recheck_snapshot=recheck_snapshot,
    )
    return outcome if isinstance(outcome, int) else fail(str(outcome))


def _launch_with_setup_outcome(
    provider: str,
    argv: list[str],
    *,
    native_parser_contract: WindowsParserContractV1 | None = None,
    claude_windows: ClaudeWindowsLaunch | None = None,
    operation: KimiOperationBindingV1 | None = None,
    stdin_snapshot: bytes | None = None,
    codex_stages: CodexStages | None = None,
    recheck_snapshot: Callable[[], None] | None = None,
    runtime_namespace: Path | None = None,
) -> int | CopilotSdkInstallRequired:
    """Own the requested launch; preserve the settled exact-missing SDK observation.

    This is not setup admission, consent, or a read-only preflight. A caller
    with independent installed-release authority must separately bind its
    exact setup target and obtain operator confirmation before any effects.
    """

    try:
        if claude_windows is not None:
            if (os.name != "nt" or provider != "claude" or type(claude_windows) is not ClaudeWindowsLaunch
                    or native_parser_contract is not None or codex_stages is not None
                    or not stdin_snapshot or not callable(recheck_snapshot)
                    or type(claude_windows.parser) is not WindowsParserContractV1
                    or claude_windows.parser.origin != "accepted-operator"
                    or type(claude_windows.executable) is not ExecutableBindingV1
                    or type(claude_windows.arguments) is not tuple or not claude_windows.arguments
                    or any(type(arg) is not str for arg in claude_windows.arguments)
                    or not callable(claude_windows.recheck_settings)):
                raise ValueError("E_EXTERNAL_PROMPT_INVALID")
            check_projection = recheck_snapshot

            def recheck_bound_input() -> None:
                check_projection()
                claude_windows.recheck_settings()

            recheck_snapshot = recheck_bound_input
        if codex_stages is not None:
            from process_supervision.codex_stages import CodexStages
            if (os.name != "nt" or provider != "codex" or type(codex_stages) is not CodexStages
                    or not stdin_snapshot or recheck_snapshot is not codex_stages.recheck):
                raise ValueError("E_EXTERNAL_PROMPT_INVALID")
        if recheck_snapshot is not None and (stdin_snapshot is None or not callable(recheck_snapshot)):
            raise ValueError("E_EXTERNAL_PROMPT_INVALID")
        if stdin_snapshot is not None and (
            provider not in {"claude", "codex"} or operation is not None or type(stdin_snapshot) is not bytes
        ):
            raise ValueError("E_EXTERNAL_PROMPT_INVALID")
        if operation is not None:
            if (
                provider != "kimi" or argv or type(operation) is not KimiOperationBindingV1
                or operation.consumed or type(operation.prevalidated) is not PolicyBoundLaunch
                or not callable(operation.assert_current) or not callable(operation.cancellation_probe)
            ):
                raise ValueError("E_KIMI_OPERATION_BINDING_INVALID")
            operation.consumed = True
            prevalidated = operation.prevalidated
            control, _decision = _policy_bound_external_control("kimi", prevalidated.control)
            flags, model, effort = resolved_profile("kimi", control.provider_flags, kimi_effort=control.kimi_effort)
            role_provenance = external_role_provenance(control, "kimi")
            provenance = prevalidated.provenance
            if (
                control.ledger_closes or provenance is None
                or (tuple(flags), model, effort, role_provenance)
                != (prevalidated.flags, prevalidated.model, prevalidated.effort, prevalidated.role_provenance)
                or provenance.provider != "kimi" or provenance.actual_execution_path != "direct-external-cli"
                or (provenance.model, provenance.effort, provenance.assigned_internal_role, provenance.launch_flags)
                != (model, effort, role_provenance.assigned_role, tuple(flags))
            ):
                raise ValueError("E_KIMI_OPERATION_BINDING_INVALID")
            selected = (
                read_kimi_capability_selection(control.kimi_capabilities_file)
                if control.kimi_capabilities_file is not None else KimiCapabilitySelectionV1()
            )
            if selected != control.kimi_capabilities:
                raise ValueError("E_KIMI_CAPABILITY_BINDING_CHANGED")
            _bounded_strict_utf8_snapshot(operation.prompt, "operation")
            operation.require_current("kimi_launch_admission")
        elif provider in POLICY_BOUND_EXTERNAL_PROVIDERS:
            prevalidated = _prevalidate_policy_bound_external_launch(provider, argv)
        else:
            unavailable = EXTERNAL_UNAVAILABLE_IDS.get(provider)
            if unavailable is not None:
                return fail(f"{unavailable}: provider execution is unavailable")
            control = parse_control(argv, provider=provider)
            if stdin_snapshot is not None:
                validate_snapshot_control(provider, control)
                if not stdin_snapshot.strip():
                    raise ValueError("E_EXTERNAL_PROMPT_INVALID")
                control.stdin_snapshot = _bounded_strict_utf8_snapshot(stdin_snapshot, "stdin")
                if (codex_stages is not None or claude_windows is not None) and not (control.topic and control.terminal_receipt):
                    raise ValueError("E_EXTERNAL_PROMPT_INVALID")
                control.codex_stages = codex_stages
            topic = validate_topic(control.topic)
            flags, model, effort = resolved_profile(
                provider, control.provider_flags, kimi_effort=control.kimi_effort,
                runtime_namespace=runtime_namespace,
            )
            if control.ledger_closes:
                return fail(
                    "E_EXTERNAL_CLOSES_FORBIDDEN: external provider results cannot close ledger runs"
                )
            role_provenance = external_role_provenance(control, provider)
            prevalidated = PolicyBoundLaunch(
                control,
                topic,
                tuple(flags),
                model,
                effort,
                role_provenance,
                None,
            )
        _qualify_managed_model_launch(provider, prevalidated, runtime_namespace=runtime_namespace)
        if provider == "kimi" and os.name != "nt":
            return fail("E_KIMI_WINDOWS_ONLY: Kimi bundle review is Windows-only")
        if prevalidated.control.terminal_receipt is None:
            return fail("--terminal-receipt is required for external launches")
        kimi_observed_budget = (
            kimi_observed_receipt_budget(
                kimi_selected_receipt(prevalidated.control.kimi_capabilities)
            )
            if provider == "kimi"
            and (prevalidated.control.kimi_capabilities_file is not None or operation is not None)
            else None
        )
        sdk_operation = None
        sdk_binding = (prevalidated.control.sdk_task_binding
                       if prevalidated.control.sdk_task_binding is not None
                       else prevalidated.control.sdk_review_binding)
        if sdk_binding is not None:
            from sdk_execution.dispatch import CopilotSdkInstallRequired, prepare_dispatch
            cancellation = threading.Event()
            sdk_operation = prepare_dispatch(
                prevalidated, sdk_binding, provider=provider,
                source_environment=dict(os.environ), cancellation_probe=cancellation.is_set,
                runtime_namespace=runtime_namespace,
            )
            if provider == "copilot":
                setup_status = _copilot_sdk_setup_before_reserve(sdk_operation, cancellation)
                if type(setup_status) is CopilotSdkInstallRequired:
                    return setup_status
                if setup_status is not None:
                    return setup_status
        receipt = TerminalReceiptV1.reserve(prevalidated.control.terminal_receipt)
    except (ValueError, ProcessSupervisionError) as exc:
        return fail(str(exc))

    with ReservedExternalRunV1(receipt, operation=operation) as reserved_run:
        if sdk_operation is not None:
            return _launch_sdk_review(sdk_operation, reserved_run, cancellation=cancellation)
        try:
            with ProcessRunnerV1() as runner:
                return _launch_with_runner(
                    provider,
                    argv,
                    runner,
                    prevalidated=prevalidated,
                    reserved_run=reserved_run,
                    kimi_observed_budget=kimi_observed_budget,
                    native_parser_contract=native_parser_contract,
                    claude_windows=claude_windows,
                    recheck_snapshot=recheck_snapshot,
                )
        except KeyboardInterrupt:
            if receipt.commit_started:
                return 130
            return finalize_reserved_run_once(
                replace(prevalidated.control, ledger=None),
                provider,
                prevalidated.model,
                prevalidated.effort,
                prevalidated.topic,
                "",
                reserved_run,
                130,
                cancelled=True,
                role_provenance=prevalidated.role_provenance,
                provenance=prevalidated.provenance,
                launch_flags=(
                    prevalidated.provenance.launch_flags
                    if prevalidated.provenance is not None
                    else prevalidated.flags
                ),
                stable_failure_id="E_EXTERNAL_PROVIDER_CANCELLED",
                launch_error="E_EXTERNAL_PROVIDER_CANCELLED",
            )
        except Exception:
            if receipt.commit_started:
                return 1
            return finalize_reserved_run_once(
                replace(prevalidated.control, ledger=None),
                provider,
                prevalidated.model,
                prevalidated.effort,
                prevalidated.topic,
                "",
                reserved_run,
                1,
                role_provenance=prevalidated.role_provenance,
                provenance=prevalidated.provenance,
                launch_flags=(
                    prevalidated.provenance.launch_flags
                    if prevalidated.provenance is not None
                    else prevalidated.flags
                ),
                stable_failure_id="E_EXTERNAL_PROCESS_RUNNER_UNAVAILABLE",
                launch_error="E_EXTERNAL_PROCESS_RUNNER_UNAVAILABLE",
            )


def kimi_main(argv: list[str], *, runtime_namespace: Path | None = None) -> int:
    """Route Kimi maintenance modes locally; all other arguments remain launches."""

    if argv in (["--help"], ["-h"]):
        print(
            "usage: invoke-kimi-prompt.py <topic> --prompt-file <path> "
            "--terminal-receipt <path> --task-class <class> --role <role> "
            "[--kimi-capabilities-file <json>] [--user-approved-launch] [wrapper options]\n"
            "\nRuns the fixed kimi-code/k3 file-prompt transport. Omitting the "
            "capabilities file keeps the no-tools, no-subagents profile.\n"
            "Maintenance diagnostics: --enroll-executable, "
            "--replace-kimi-enrollment, --verify-enrollment, "
            "--diagnose-capabilities."
        )
        return 0
    maintenance_flags = {
        "--enroll-executable",
        "--replace-kimi-enrollment",
        "--verify-enrollment",
        "--diagnose-capabilities",
    }
    selected = maintenance_flags.intersection(argv)
    if not selected:
        return launch("kimi", argv, runtime_namespace=runtime_namespace)
    if argv == ["--enroll-executable"]:
        try:
            home = _kimi_user_home()
            enroll_kimi_executable(home, _kimi_runtime_root(), dry_run=False)
        except ValueError as exc:
            return fail(str(exc))
        print("KIMI-EXECUTABLE-READINESS: PASS")
        return 0
    if argv == ["--replace-kimi-enrollment"]:
        try:
            home = _kimi_user_home()
            replace_kimi_enrollment(home, _kimi_runtime_root(), dry_run=False)
        except ValueError as exc:
            return fail(str(exc))
        print("KIMI-EXECUTABLE-READINESS: PASS")
        return 0
    if argv == ["--verify-enrollment"]:
        try:
            command = verify_kimi_enrollment()
        except ValueError as exc:
            return fail(str(exc))
        print(f"KIMI-EXECUTABLE-READINESS: PASS path={command[0]}")
        return 0
    if argv == ["--diagnose-capabilities"]:
        try:
            report = _diagnose_kimi_readiness(
                _kimi_user_home(), include_capabilities=True
            )
        except ValueError as exc:
            return fail(str(exc))
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        return 0
    return fail("E_KIMI_MAINTENANCE_ARGUMENTS_INVALID")


def _resolve_launch_provider_command(
    provider: str, query_cwd: Path
) -> tuple[list[str], ExecutableBindingV1 | None]:
    if provider == "kimi":
        return _resolve_enrolled_kimi_launch()
    resolution = resolve_provider_command(provider)
    if resolution is not None:
        _reject_repository_path_discovery(resolution, query_cwd)
        return list(resolution.command), None
    key = {"codex": "CODEX_BIN", "claude": "CLAUDE_BIN", "copilot": "COPILOT_CLI_PATH"}.get(
        provider, "PROVIDER_BIN"
    )
    raise ValueError(
        f"{provider} binary '{os.environ.get(key) or provider}' not found on PATH. "
        f"Set {key} if installed elsewhere."
    )


def _launch_with_runner(
    provider: str,
    argv: list[str],
    runner: ProcessRunnerV1,
    *,
    prevalidated: PolicyBoundLaunch,
    reserved_run: ReservedExternalRunV1,
    kimi_observed_budget: int | None = None,
    native_parser_contract: WindowsParserContractV1 | None = None,
    claude_windows: ClaudeWindowsLaunch | None = None,
    recheck_snapshot: Callable[[], None] | None = None,
) -> int:
    control = prevalidated.control
    operation = reserved_run.operation
    topic = prevalidated.topic
    flags = list(prevalidated.flags)
    model = prevalidated.model
    effort = prevalidated.effort
    role_provenance = prevalidated.role_provenance
    provenance = prevalidated.provenance
    launch_flags = provenance.launch_flags if provenance is not None else tuple(flags)
    prepared_native_launch: PreparedNativeWindowsLaunchV1 | None = None
    output_context: ProviderOutputContext | None = None
    reserved_run._attempted = False

    def reserved_failure(stable_id: str, *, code: int = 1) -> int:
        if prepared_native_launch is not None:
            try:
                prepared_native_launch.close()
            except ProcessSupervisionError:
                stable_id = "PSV1-RESOURCE-CLOSE"
        print(f"FAIL: {stable_id}", file=sys.stderr)
        return finalize_reserved_run_once(
            replace(control, ledger=None),
            provider,
            model,
            effort,
            topic,
            "",
            reserved_run,
            code,
            stable_failure_id=stable_id,
            output_context=output_context,
            credential_needles=output_context.needles if output_context is not None else (),
            attempted=False,
        )

    try:
        query_cwd = Path.cwd().resolve(strict=True)
        command, expected_executable_binding = _resolve_launch_provider_command(
            provider, query_cwd
        )
    except Exception as exc:
        return reserved_failure(
            stable_failure_id_from_exception(
                exc, "E_EXTERNAL_PROVIDER_COMMAND_UNAVAILABLE"
            )
        )

    try:
        auth_configuration = resolve_provider_auth_configuration(provider)
    except ClaudeSubscriptionRefusal:
        print(
            "WARNING: Refusing automated Claude launch.\n"
            "Automated `claude -p` under a subscription is not permitted.\n"
            "Anthropic policy: https://code.claude.com/docs/en/legal-and-compliance\n\n"
            "Use commercial authentication with ANTHROPIC_API_KEY or "
            "ANTHROPIC_AUTH_TOKEN.",
            file=sys.stderr,
        )
        return reserved_failure("E_EXTERNAL_PROVIDER_AUTH_REFUSED", code=3)
    except Exception as exc:
        return reserved_failure(
            stable_failure_id_from_exception(
                exc, "E_EXTERNAL_PROVIDER_AUTH_UNAVAILABLE"
            )
        )
    try:
        auth_configuration = replace(
            auth_configuration, child_environment=dict(auth_configuration.child_environment)
        )
        output_context = resolve_provider_output_context(
            auth_configuration,
            _kimi_mcp_credential_needles(control.kimi_capabilities)
            if provider == "kimi"
            else (),
        )
        credential_needles = output_context.needles
        reserved_run._output_context = output_context
    except (ValueError, TypeError):
        return reserved_failure("E_EXTERNAL_PROVIDER_CREDENTIAL_SCAN_UNAVAILABLE")

    provider_args = (
        ["exec", "--skip-git-repo-check", "--json", *flags]
        if provider == "codex"
        else kimi_provider_args() if provider == "kimi" else flags
    )
    staged = control.codex_stages
    if staged is not None:
        if (provider != "codex" or len(command) != 1 or not Path(command[0]).is_absolute()
                or flags != ["--model", model, "-c", f"model_reasoning_effort={effort}"]):
            return reserved_failure("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
        try:
            with Path(command[0]).open("rb") as stream:
                fingerprint = hashlib.sha256()
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    fingerprint.update(chunk)
                expected_executable_binding = ExecutableBindingV1(
                    command[0], os.fstat(stream.fileno()).st_size, fingerprint.hexdigest()
                )
        except OSError:
            return reserved_failure("E_EXTERNAL_PROVIDER_EXECUTABLE_INVALID")
        provider_args = list(CodexStageProfileV1.args)
    if provider == "claude" and native_parser_contract is not None:
        # A bare declaration binds neither the image nor the settings and final flags.
        return reserved_failure("PSV1-ARGV-ATTESTATION")
    if claude_windows is not None:
        # Compare after the wrapper has supplied its own settings arguments.
        if len(command) != 1 or tuple(provider_args) != claude_windows.arguments:
            return reserved_failure("E_EXTERNAL_LAUNCH_FLAGS_UNSAFE")
        expected_executable_binding = claude_windows.executable
        native_parser_contract = claude_windows.parser
    if os.name == "nt" and provider in {"codex", "claude"} and len(command) == 1:
        if native_parser_contract is None and provider == "codex":
            native_parser_contract = accept_windows_parser_contract(
                family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
                basis=(
                    "Built-in Codex integration declares modern CRT-compatible wide parsing; "
                    "Codex rust-v0.162.0-alpha.17.2 args_os / Rust 1.95.0 Windows args. "
                    "Operating premise, not installed-build or child-argv observation."
                ),
                origin="installed-integration",
            )
        if native_parser_contract is None:
            return reserved_failure("PSV1-ARGV-CODEC-UNSUPPORTED")
        executable = Path(os.path.abspath(command[0]))
        try:
            prepared_native_launch = runner.prepare_native_windows_launch(
                argv=(str(executable), *command[1:], *provider_args),
                deadline_monotonic=time.monotonic() + control.timeout_secs,
                parser_contract=native_parser_contract,
                expected_executable_binding=expected_executable_binding,
            )
        except ProcessSupervisionError as exc:
            return reserved_failure(exc.failure_id)
    elif native_parser_contract is not None:
        return reserved_failure("PSV1-ARGV-ATTESTATION")

    try:
        body = assemble_external_prompt(
            operation.prompt if operation is not None else prompt_bytes(control, external=True)
        )
    except Exception as exc:
        return reserved_failure(
            stable_failure_id_from_exception(exc, "E_EXTERNAL_PROMPT_INVALID")
        )

    if provider == "codex":
        if not Path(command[0]).is_absolute() or not Path(command[0]).is_file():
            return reserved_failure("E_EXTERNAL_PROVIDER_EXECUTABLE_INVALID")
        codex_home = Path(
            os.environ.get("CODEX_HOME") or Path.home() / ".codex"
        ).expanduser().resolve(strict=False)
        try:
            trust_result = require_codex_hook_trust(
                runner, command, codex_home, query_cwd
            )
        except Exception:
            return reserved_failure("E_EXTERNAL_PROVIDER_HOOK_TRUST")
        if trust_result:
            return reserved_failure("E_EXTERNAL_PROVIDER_HOOK_TRUST", code=trust_result)

    lifecycle: RunCaptureLifecycle | None = None
    lifecycle_initialized = False
    realization: dict[str, str] | None = None
    try:
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        slug = f"{topic}-{timestamp}-{secrets.token_hex(4)}"
        lifecycle = reserved_run.acquire_capture(provider, slug)
        captured_prompt = body
        if staged is not None:
            captured_prompt = json.dumps(
                {"frames": staged.frames, "turn": body.decode()}, ensure_ascii=False, separators=(",", ":")
            ).encode()
            if len(captured_prompt) > PROMPT_SNAPSHOT_MAX_BYTES:
                raise ValueError("E_EXTERNAL_PROMPT_INVALID")
        lifecycle.initialize(captured_prompt)
        reserved_run.mark_initialized(lifecycle)
        lifecycle_initialized = True
        if prepared_native_launch is not None:
            reserved_run.adopt_auxiliary_cleanup(prepared_native_launch.close)
    except Exception:
        if prepared_native_launch is not None:
            try:
                prepared_native_launch.close()
            except ProcessSupervisionError:
                return reserved_failure("PSV1-RESOURCE-CLOSE")
        if lifecycle is None:
            return reserved_failure("E_EXTERNAL_CAPTURE_SETUP")
        return finalize_reserved_run_once(
            replace(control, ledger=None),
            provider,
            model,
            effort,
            topic,
            "",
            reserved_run,
            1,
            launch_error="E_EXTERNAL_CAPTURE_SETUP",
            credential_needles=credential_needles,
            auth_output_scan_disposition=auth_configuration.output_scan_disposition,
            output_context=output_context,
            attempted=False,
            runner=runner,
            role_provenance=role_provenance,
            provenance=provenance,
            launch_flags=launch_flags,
        )

    assert lifecycle is not None
    kimi_exchange: KimiAcpOneShotV1 | None = None
    kimi_private_home: KimiPrivateHomeAliasesV1 | None = None
    if provider == "kimi":
        try:
            kimi_private_home = KimiPrivateHomeAliasesV1.create(
                lifecycle.run_dir,
                _kimi_user_home() / ".kimi-code",
                control.kimi_capabilities,
            )
            reserved_run.adopt_auxiliary_cleanup(kimi_private_home.cleanup)
            kimi_exchange = KimiAcpOneShotV1(
                body + b"\n" + KIMI_AGENT_TERMINAL_INSTRUCTION,
                control.kimi_capabilities.cwd or str(lifecycle.run_dir),
                control.kimi_capabilities.mcp_servers,
                control.kimi_capabilities.permission,
                control.result_max_bytes,
                kimi_observed_budget,
                effort,
                before_prompt=(lambda: operation.require_current("kimi_prompt")) if operation is not None else None,
            )
            if operation is not None:
                operation.exchange = kimi_exchange
        except Exception as exc:
            return finalize_reserved_run_once(
                control,
                provider,
                model,
                effort,
                slug,
                "",
                reserved_run,
                1,
                launch_error=stable_failure_id_from_exception(
                    exc, "E_KIMI_ACP_SETUP"
                ),
                credential_needles=credential_needles,
                auth_output_scan_disposition=auth_configuration.output_scan_disposition,
                output_context=output_context,
                attempted=False,
                runner=runner,
                role_provenance=role_provenance,
                provenance=provenance,
                launch_flags=launch_flags,
            )

    launch_run_id = ""
    if control.ledger:
        try:
            helper_available = ledger_helper() is not None
        except Exception:
            helper_available = False
        if not helper_available:
            return finalize_reserved_run_once(
                replace(control, ledger=None), provider, model, effort, slug, "", reserved_run, 1,
                launch_error="E_EXTERNAL_LEDGER_HELPER_UNAVAILABLE", realization=realization, runner=runner,
                role_provenance=role_provenance, provenance=provenance,
                launch_flags=launch_flags, credential_needles=credential_needles,
                output_context=output_context, attempted=False,
            )
        launch_run_id = (
            provenance.external_dispatch_id
            if provenance is not None
            else datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            + f"-launch-{slug}"
        )
        launch_args = [
            "--work-item",
            control.ledger,
            "append",
            "--run-id",
            launch_run_id,
            *(
                ["--work-item-name", provenance.work_item]
                if provenance is not None
                else []
            ),
            "--status",
            "running",
            "--gate",
            "none",
            "--event-kind",
            "launch",
            "--notes",
            "wrapper-dispatched; terminal result is returned by the provider envelope",
            *ledger_common(
                control,
                provider,
                model,
                effort,
                slug,
                role_provenance=role_provenance,
                provenance=provenance,
                launch_flags=launch_flags,
            ),
        ]
        try:
            prepare_ledger_admission(control, launch_args)
            launch_args = [*ledger_resource_options(control), *launch_args]
            launch_recorded = run_ledger(runner, launch_args)
        except Exception as exc:
            cause = re.search(r"WI-LEDGER-RESOURCE-(?:INCOMPLETE|INVALID|MISSING|DRIFT)\b", str(exc))
            if cause is not None:
                print("FAIL: " + cause.group(), file=sys.stderr)
            launch_recorded = False
        if not launch_recorded:
            return finalize_reserved_run_once(
                replace(control, ledger=None), provider, model, effort, slug, "", reserved_run, 1,
                launch_error="E_EXTERNAL_LAUNCH_LEDGER_FAILED", realization=realization, runner=runner,
                role_provenance=role_provenance, provenance=provenance,
                launch_flags=launch_flags, credential_needles=credential_needles,
                output_context=output_context, attempted=False,
            )

    child_environment = dict(auth_configuration.child_environment)
    if provider in {"codex", "claude"}:
        # Keep Python hook imports read-only without changing trusted commands.
        child_environment["PYTHONDONTWRITEBYTECODE"] = "1"
    if provider == "claude":
        child_environment["ORCHESTRARIUM_DISPATCHED_REVIEW"] = "1"
    elif provider == "codex":
        child_environment["CODEX_HOME"] = str(codex_home)
    elif provider == "kimi":
        assert kimi_private_home is not None
        child_environment["KIMI_CODE_HOME"] = str(kimi_private_home.home)

    exit_code = 1
    launch_error: str | None = None
    interrupted = False
    timed_out = False
    stream_result: StreamCaptureResult | None = None
    raw_stdout: bytes | None = None
    raw_stderr: bytes | None = None
    process_result: ProcessResultV1 | None = None
    try:
        if operation is not None:
            operation.require_current("kimi_process_start")
        # Trust queries, capture and ledger admission can block after the
        # input read. Keep the existing receipt owner on a late refusal.
        if recheck_snapshot is not None:
            recheck_snapshot()
        reserved_run._attempted = True
        process_result, raw_stdout, raw_stderr = run_provider_process(
            runner,
            command,
            provider_args,
            child_environment,
            lifecycle.run_dir if provider == "kimi" else query_cwd,
            None if provider == "kimi" or staged is not None else body,
            control,
            provider,
            expected_executable_binding=expected_executable_binding,
            prepared_native_launch=prepared_native_launch,
            dialogue=(
                ProcessDialogueV1(
                    CodexStageProfileV1.protocol_id,
                    lambda pipe: staged.run(pipe, cwd=query_cwd, model=model, effort=effort, body=body),
                )
                if staged is not None else ProcessDialogueV1(
                    KIMI_WINDOWS_PROFILE_V1.profile_id,
                    kimi_exchange,
                    continue_after_stdout_capture_limit=True,
                )
                if kimi_exchange is not None
                else None
            ),
            **({"cancellation_probe": operation.cancellation_probe} if operation is not None else {}),
        )
        if operation is not None:
            operation.process_result = process_result
        if kimi_exchange is not None:
            raw_stdout = kimi_exchange.result_bytes
        stream_result = provider_stream_result(process_result)
        if process_result.target_exit_code is not None:
            exit_code = process_result.target_exit_code
        interrupted = process_result.cancelled
        timed_out = process_result.timed_out
        if process_result.failure_id is not None:
            launch_error = (
                f"{provider} process supervision failed: {process_result.failure_id}"
            )
            if exit_code == 0:
                exit_code = 1
    except KeyboardInterrupt:
        interrupted = True
        launch_error = f"{provider} process supervision cancelled"
        exit_code = 130
    except Exception as exc:
        launch_error = ("E_EXTERNAL_PROMPT_INVALID" if recheck_snapshot is not None and not reserved_run._attempted
                        else f"{provider} launch failed: {type(exc).__name__}")
        exit_code = 1
    if stream_result is not None and stream_result.issues:
        detail = "; ".join(stream_result.issues)[:512]
        launch_error = f"{launch_error + '; ' if launch_error else ''}stream capture incomplete: {detail}"
        if exit_code == 0:
            exit_code = 1
    return finalize_reserved_run_once(
        control,
        provider,
        model,
        effort,
        slug,
        launch_run_id,
        reserved_run,
        exit_code,
        stream_result,
        cancelled=interrupted,
        timed_out=timed_out,
        launch_error=launch_error,
        realization=realization,
        credential_needles=credential_needles,
        auth_output_scan_disposition=auth_configuration.output_scan_disposition,
        output_context=output_context,
        role_provenance=role_provenance,
        provenance=provenance,
        raw_stdout=raw_stdout,
        raw_stderr=raw_stderr,
        process_result=process_result,
        runner=runner,
        launch_flags=launch_flags,
        recheck_snapshot=recheck_snapshot,
        kimi_observed=(
            kimi_exchange.observed_receipt()
            if kimi_exchange is not None
            and (control.kimi_capabilities_file is not None or operation is not None)
            else None
        ),
    )

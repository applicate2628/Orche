#!/usr/bin/env python3
"""Read-only validation for installed Orchestrarium hook registrations."""

from __future__ import annotations

import argparse
import importlib.util
import json
import ntpath
import posixpath
import os
import queue
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from os.path import isfile, realpath
from pathlib import Path
from dataclasses import dataclass
from typing import Any, Iterable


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
        and getattr(module, "POSIX_PROCESS_GROUP_IDEMPOTENT_BIND_V1", None) is True
        and returned == (marker, owner_type, error_type)
        and isinstance(owner_type, type)
        and isinstance(error_type, type)
        and issubclass(error_type, RuntimeError)
    )


def _load_posix_process_group_module():
    module_name = "_orchestrarium_posix_process_group_v1"
    path = (
        Path(__file__).resolve().parent
        / "process_supervision"
        / "posix_process_group.py"
    )
    existing = sys.modules.get(module_name)
    if existing is not None:
        if not _valid_posix_process_group_module(existing):
            raise RuntimeError("posix-process-group-v1-identity-mismatch")
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("posix-process-group-v1-unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    if not _valid_posix_process_group_module(module):
        sys.modules.pop(module_name, None)
        raise RuntimeError("posix-process-group-v1-identity-mismatch")
    return module


CODEX_TRUST_MODES = frozenset({"report", "require"})
INVENTORY_NAME = "codex-hook-inventory.json"
_PORTABLE_INVENTORY_SOURCE = "witnessed-linked-hooks-target"
FAILURE_ENVELOPE_MAX_BYTES = 4096
FAILURE_CAUSE_MAX_BYTES = 2048
HEALTH_FAILURE_IDS = frozenset(
    {"E_HOOK_INVENTORY_TARGET_INVALID", "E_HOOK_HEALTH_FAILED"}
)
MAX_STDOUT_BYTES = 2 * 1024 * 1024
MAX_STDOUT_LINE_BYTES = 256 * 1024
MAX_STDOUT_MESSAGES = 256
MAX_HOOK_PATH_LINKS = 64
_CHILD_ENV_KEYS = frozenset(
    {
        "COMSPEC",
        "LANG",
        "LC_ALL",
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "TEMP",
        "TERM",
        "TMP",
        "TMPDIR",
        "WINDIR",
    }
)


class _HookHealthFailure(ValueError):
    severity = "fatal"

    def __init__(self, stable_id: str, context: str, cause: str) -> None:
        self.stable_id = stable_id
        self.context = context
        self.cause = cause
        super().__init__(f"{stable_id}: {cause}")


class _InventoryAuthority:
    def __init__(
        self,
        *,
        target: Path,
        resolved_target: Path,
        inventory: Path,
        logical_parent_identity: tuple[int, int, int, int],
        link_chain: tuple[
            tuple[str, tuple[int, int, int, int], str, str], ...
        ],
        target_identity: tuple[int, int, int, int],
        parent_identity: tuple[int, int, int, int],
        inventory_identity: tuple[int, int, int, int] | None,
    ) -> None:
        self.target = target
        self.resolved_target = resolved_target
        self.inventory = inventory
        self.logical_parent_identity = logical_parent_identity
        self.link_chain = link_chain
        self.target_identity = target_identity
        self.parent_identity = parent_identity
        self.inventory_identity = inventory_identity


def _failure_envelope_bytes(failure: _HookHealthFailure) -> bytes:
    stable_id = failure.stable_id
    context = failure.context
    cause = failure.cause
    try:
        cause_size = len(cause.encode("utf-8", errors="strict"))
    except UnicodeEncodeError:
        # Keep the fatal identity without emitting unencodable native diagnostic text.
        cause = "failure-cause-invalid-utf8"
        cause_size = len(cause)
    valid = (
        stable_id in HEALTH_FAILURE_IDS
        and context in {"inventory", "health"}
        and ((stable_id == "E_HOOK_INVENTORY_TARGET_INVALID") == (context == "inventory"))
        and cause_size <= FAILURE_CAUSE_MAX_BYTES
    )
    if not valid:
        stable_id = "E_HOOK_HEALTH_FAILED"
        context = "health"
        cause = "failure-envelope-limit"
    payload = json.dumps(
        {
            "schemaVersion": 1,
            "severity": "fatal",
            "stableId": stable_id,
            "context": context,
            "cause": cause,
        },
        separators=(",", ":"),
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8", errors="strict") + b"\n"
    if len(payload) > FAILURE_ENVELOPE_MAX_BYTES:
        return _failure_envelope_bytes(
            _HookHealthFailure(
                "E_HOOK_HEALTH_FAILED", "health", "failure-envelope-limit"
            )
        )
    return payload


def _write_failure_envelope(failure: _HookHealthFailure) -> None:
    payload = _failure_envelope_bytes(failure)
    binary = getattr(sys.stderr, "buffer", None)
    if binary is None:
        sys.stderr.write(payload.decode("utf-8"))
        sys.stderr.flush()
        return
    binary.write(payload)
    binary.flush()


def _lexical_absolute(path: Path) -> Path:
    value = os.path.abspath(os.path.expanduser(str(path)))
    if os.name == "nt":
        if value.startswith("\\\\?\\UNC\\"):
            value = "\\\\" + value[8:]
        elif value.startswith("\\\\?\\"):
            value = value[4:]
    return Path(value)


def _path_identity(path: Path) -> tuple[int, int, int, int]:
    metadata = path.lstat()
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_mode,
        getattr(metadata, "st_file_attributes", 0),
    )


def _is_link_or_reparse(metadata: os.stat_result) -> bool:
    return bool(
        stat.S_ISLNK(metadata.st_mode)
        or (
            getattr(metadata, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        )
    )


def _same_path(first: Path, second: Path) -> bool:
    return os.path.normcase(str(first)) == os.path.normcase(str(second))


def _path_walk(path: Path) -> tuple[Path, list[str]]:
    if not path.is_absolute() or not path.anchor:
        raise ValueError(f"hooks target path is not absolute: {path}")
    return Path(path.anchor), list(path.parts[1:])


def _link_kind(path: Path, metadata: os.stat_result) -> str | None:
    if stat.S_ISLNK(metadata.st_mode):
        return "symlink"
    is_junction = getattr(os.path, "isjunction", lambda _path: False)
    if is_junction(path):
        return "junction"
    if _is_link_or_reparse(metadata):
        raise ValueError(f"hooks target contains unsupported reparse component: {path}")
    return None


def _resolve_hooks_target(
    target: Path, *, allow_missing_ordinary: bool
) -> tuple[
    Path,
    tuple[tuple[str, tuple[int, int, int, int], str, str], ...],
    tuple[int, int, int, int] | None,
]:
    selected_target = _lexical_absolute(target)
    current, pending = _path_walk(selected_target)
    seen: set[str] = set()
    links: list[tuple[str, tuple[int, int, int, int], str, str]] = []
    while pending:
        candidate = current / pending.pop(0)
        try:
            metadata = candidate.lstat()
        except FileNotFoundError:
            if allow_missing_ordinary and not links:
                return selected_target, (), None
            raise ValueError(f"hooks target link chain is dangling: {selected_target}")

        kind = _link_kind(candidate, metadata)
        if kind is not None:
            if len(links) >= MAX_HOOK_PATH_LINKS:
                raise ValueError("hooks target link chain exceeds bounded depth")
            key = os.path.normcase(str(candidate))
            if key in seen:
                raise ValueError(f"hooks target link cycle detected at {candidate}")
            seen.add(key)
            try:
                raw_target = os.readlink(candidate)
            except OSError as exc:
                raise ValueError(f"cannot read hooks target link {candidate}: {exc}") from exc
            links.append(
                (str(candidate), _path_identity(candidate), raw_target, kind)
            )
            next_target = Path(raw_target)
            resolved_component = _lexical_absolute(
                next_target
                if next_target.is_absolute()
                else candidate.parent / next_target
            )
            combined = resolved_component.joinpath(*pending)
            current, pending = _path_walk(combined)
            continue
        if pending:
            if not stat.S_ISDIR(metadata.st_mode):
                raise ValueError(f"hooks target parent is not a directory: {candidate}")
            current = candidate
            continue
        if not stat.S_ISREG(metadata.st_mode):
            raise ValueError("hooks target link chain does not resolve to an ordinary file")
        return candidate, tuple(links), _path_identity(candidate)

    if allow_missing_ordinary and not links:
        return selected_target, (), None
    raise ValueError(f"hooks target path is incomplete: {selected_target}")


def _inventory_authority(
    target: Path,
    inventory_path: Path | None,
    *,
    for_write: bool,
) -> _InventoryAuthority:
    try:
        selected_target = _lexical_absolute(target)
        resolved_target, link_chain, target_identity = _resolve_hooks_target(
            selected_target, allow_missing_ordinary=False
        )
        assert target_identity is not None
        logical_parent = selected_target.parent
        parent = resolved_target.parent
        exact_inventory = parent / INVENTORY_NAME
        selected_inventory = _lexical_absolute(
            inventory_path if inventory_path is not None else exact_inventory
        )
        if os.path.normcase(str(selected_inventory)) != os.path.normcase(
            str(exact_inventory)
        ):
            raise ValueError("inventory must be the exact hooks-target sibling")
        inventory_identity = None
        try:
            inventory_metadata = selected_inventory.lstat()
        except FileNotFoundError:
            if not for_write:
                raise ValueError("hook inventory is missing")
        else:
            if _is_link_or_reparse(inventory_metadata) or not stat.S_ISREG(
                inventory_metadata.st_mode
            ):
                raise ValueError("hook inventory is not an ordinary file")
            inventory_identity = _path_identity(selected_inventory)
        return _InventoryAuthority(
            target=selected_target,
            resolved_target=resolved_target,
            inventory=selected_inventory,
            logical_parent_identity=_path_identity(logical_parent),
            link_chain=link_chain,
            target_identity=target_identity,
            parent_identity=_path_identity(parent),
            inventory_identity=inventory_identity,
        )
    except _HookHealthFailure:
        raise
    except (OSError, ValueError) as exc:
        raise _HookHealthFailure(
            "E_HOOK_INVENTORY_TARGET_INVALID", "inventory", str(exc)
        ) from exc


def _require_same_hook_target_authority(
    authority: _InventoryAuthority, current: _InventoryAuthority
) -> None:
    if current.logical_parent_identity != authority.logical_parent_identity:
        raise _HookHealthFailure(
            "E_HOOK_INVENTORY_TARGET_INVALID",
            "inventory",
            "hooks target logical parent identity changed",
        )
    if current.link_chain != authority.link_chain:
        raise _HookHealthFailure(
            "E_HOOK_INVENTORY_TARGET_INVALID",
            "inventory",
            "hooks target symlink identity or target changed",
        )
    if not _same_path(current.resolved_target, authority.resolved_target):
        raise _HookHealthFailure(
            "E_HOOK_INVENTORY_TARGET_INVALID",
            "inventory",
            "resolved hooks target changed",
        )
    if current.target_identity != authority.target_identity:
        raise _HookHealthFailure(
            "E_HOOK_INVENTORY_TARGET_INVALID",
            "inventory",
            "resolved hooks target identity changed",
        )
    if current.parent_identity != authority.parent_identity:
        raise _HookHealthFailure(
            "E_HOOK_INVENTORY_TARGET_INVALID",
            "inventory",
            "hooks target parent identity changed",
        )


def _recheck_inventory_authority(
    authority: _InventoryAuthority, *, for_write: bool
) -> _InventoryAuthority:
    current = _inventory_authority(
        authority.target, authority.inventory, for_write=for_write
    )
    _require_same_hook_target_authority(authority, current)
    if (
        authority.inventory_identity is not None
        and current.inventory_identity != authority.inventory_identity
    ):
        raise _HookHealthFailure(
            "E_HOOK_INVENTORY_TARGET_INVALID",
            "inventory",
            "hook inventory identity changed",
        )
    return current


def _event_identity(value: str) -> str:
    return "".join(character for character in value.lower() if character.isalnum())


def _command_identity(argv: list[str], host_os: str, *, native_invocation=None) -> str:
    """Return the host-normalized command component of an owned identity."""
    values = [value.replace("\\", "/") for value in argv]
    if host_os == "windows":
        values = [value.casefold() for value in values]
    if native_invocation is not None and native_invocation.names_executable(argv, host_os):
        # Only argv[0] is a path. Selectors and any unexpected tail are literal.
        values[1:] = argv[1:]
    return "\0".join(values)


def _source_identity(path: Path | str, host_os: str) -> str:
    value = str(Path(path).expanduser().resolve(strict=False)).replace("\\", "/")
    return value.casefold() if host_os == "windows" else value


def canonical_identity(
    event: str,
    argv: list[str],
    host_os: str,
    *,
    matcher: str | None,
    source_path: Path | str,
    native_invocation=None,
) -> str:
    """Return the complete host-registration fingerprint used for trust admission."""
    return json.dumps(
        {
            "event": _event_identity(event),
            "matcher": matcher,
            "handlerType": "command",
            "command": _command_identity(argv, host_os, native_invocation=native_invocation),
            "sourcePath": _source_identity(source_path, host_os),
        },
        separators=(",", ":"),
        sort_keys=True,
    )


def _host_identity(record: dict[str, Any], host_os: str, *, native_invocation=None) -> str:
    event = record.get("eventName")
    matcher = record.get("matcher")
    handler_type = record.get("handlerType")
    command = record.get("command")
    source_path = record.get("sourcePath")
    if (
        not isinstance(event, str)
        or matcher is not None and not isinstance(matcher, str)
        or not isinstance(handler_type, str)
        or not isinstance(command, str)
        or not isinstance(source_path, str)
    ):
        raise ValueError(
            "FAIL CODEX_HOOK_LIST_MALFORMED: hook record lacks fingerprint fields"
        )
    if handler_type != "command":
        raise ValueError("FAIL CODEX_HOOK_LIST_MALFORMED: owned hook has non-command handler type")
    argv = _split_windows_command(command) if host_os == "windows" else shlex.split(command)
    if not argv:
        raise ValueError("FAIL CODEX_HOOK_LIST_MALFORMED: hook command is empty")
    return canonical_identity(
        event,
        argv,
        host_os,
        matcher=matcher,
        source_path=source_path,
        native_invocation=native_invocation,
    )


def _system_command_processor() -> Path | None:
    import ctypes

    buffer = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetSystemDirectoryW(buffer, len(buffer))
    if 0 < length < len(buffer):
        directory = Path(buffer.value)
        if directory.is_absolute():
            return directory / "cmd.exe"
    return None


def resolve_codex_command(value: str | None = None) -> list[str]:
    """Resolve one absolute command prefix that both inventory and launch can reuse."""
    # Windows PATH may contain an unrelated npm "codex.cmd" before the native
    # Codex executable. An explicit operator selection still takes precedence.
    resolved = shutil.which("codex.exe") if value is None and os.name == "nt" else None
    resolved = resolved or shutil.which(value or "codex")
    selected = resolved
    if not selected and value:
        # An unresolved ~user is a lookup miss, not an installer error.
        expanded = os.path.expanduser(value)
        if not expanded.startswith("~"):
            selected = expanded
    unavailable = "FAIL CODEX_HOOK_LIST_UNAVAILABLE: codex executable is unavailable"
    # Preserve OS lookup of the supplied path, including missing parents and loops.
    if not selected or not isfile(selected):
        raise ValueError(unavailable)
    try:
        path = Path(realpath(selected, strict=True))
    except OSError as exc:
        raise ValueError(unavailable) from exc
    if not isfile(path) or (
        not resolved and os.name == "posix" and path.suffix.casefold() != ".py"
        and not os.access(path, os.X_OK)
    ):
        raise ValueError(unavailable)
    if path.suffix.casefold() == ".py":
        return [str(Path(sys.executable).resolve()), "-B", str(path)]
    if os.name == "nt" and path.suffix.casefold() in {".cmd", ".bat"}:
        override = os.environ.get("COMSPEC")
        processor = Path(override) if override is not None else _system_command_processor()
        comspec = processor.resolve() if processor is not None else None
        if comspec is None or not comspec.is_file():
            raise ValueError("FAIL CODEX_HOOK_LIST_UNAVAILABLE: command processor is unavailable")
        return [str(comspec), "/d", "/s", "/c", str(path)]
    return [str(path)]


def _minimal_codex_env(codex_home: Path) -> dict[str, str]:
    child = {key: value for key, value in os.environ.items() if key.upper() in _CHILD_ENV_KEYS}
    child["CODEX_HOME"] = str(codex_home)
    return child


def _codex_hooks_list(
    *,
    codex_command: list[str],
    codex_home: Path,
    query_cwd: Path,
    timeout: float = 15,
) -> list[dict[str, Any]]:
    """Query hook admission; the native host may create its own runtime files."""
    if not codex_command or not Path(codex_command[0]).is_absolute():
        raise ValueError("FAIL CODEX_HOOK_LIST_UNAVAILABLE: Codex command is not absolute")
    initialize = {
        "id": 1,
        "method": "initialize",
        "params": {
            "clientInfo": {"name": "orchestrarium-hook-health", "version": "1"},
            "capabilities": {},
        },
    }
    hooks_list = {
        "id": 2,
        "method": "hooks/list",
        "params": {"cwds": [str(query_cwd.resolve())]},
    }
    process: subprocess.Popen[bytes] | None = None
    readers: list[threading.Thread] = []
    messages: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=MAX_STDOUT_MESSAGES)
    reader_errors: queue.Queue[BaseException] = queue.Queue(maxsize=1)
    response: dict[str, Any] | None = None
    group_owner = None
    try:
        if os.name == "posix":
            group_owner = _load_posix_process_group_module().PosixProcessGroupOwnerV1.acquire()
        process = subprocess.Popen(
            [*codex_command, "app-server", "--listen", "stdio://"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=query_cwd,
            env=_minimal_codex_env(codex_home),
            **(group_owner.popen_kwargs if group_owner is not None else {}),
        )
        if group_owner is not None:
            group_owner.bind_process_group(process.pid)
        assert process.stdin is not None and process.stdout is not None and process.stderr is not None

        def record_reader_error(exc: BaseException) -> None:
            try:
                reader_errors.put_nowait(exc)
            except queue.Full:
                pass

        def read_stdout() -> None:
            total_bytes = 0
            message_count = 0
            while True:
                line = process.stdout.readline(MAX_STDOUT_LINE_BYTES + 1)
                if not line:
                    return
                if len(line) > MAX_STDOUT_LINE_BYTES:
                    record_reader_error(ValueError("stdout line limit exceeded"))
                    return
                total_bytes += len(line)
                if total_bytes > MAX_STDOUT_BYTES:
                    record_reader_error(ValueError("stdout byte limit exceeded"))
                    return
                try:
                    decoded = json.loads(line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    record_reader_error(exc)
                    return
                if not isinstance(decoded, dict):
                    record_reader_error(ValueError("JSON-RPC message is not an object"))
                    return
                message_count += 1
                if message_count > MAX_STDOUT_MESSAGES:
                    record_reader_error(ValueError("stdout message limit exceeded"))
                    return
                try:
                    messages.put_nowait(decoded)
                except queue.Full:
                    record_reader_error(ValueError("stdout message queue limit exceeded"))
                    return

        def drain_stderr() -> None:
            # Drain to prevent child blockage; diagnostics intentionally discard
            # provider text so credentials and machine-local state cannot leak.
            try:
                while process.stderr.read(8192):
                    pass
            except (OSError, ValueError):
                record_reader_error(ValueError("stderr intake failed"))

        readers = [
            threading.Thread(target=read_stdout, daemon=True),
            threading.Thread(target=drain_stderr, daemon=True),
        ]
        for reader in readers:
            reader.start()

        def read_response(identifier: int) -> dict[str, Any]:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    reader_error = reader_errors.get_nowait()
                except queue.Empty:
                    reader_error = None
                if reader_error is not None:
                    raise ValueError("FAIL CODEX_HOOK_LIST_BOUNDS: app-server intake rejected") from reader_error
                try:
                    message = messages.get(timeout=min(0.05, max(0.001, deadline - time.monotonic())))
                except queue.Empty:
                    return_code = process.poll()
                    if return_code is not None:
                        raise ChildProcessError(f"app-server exited with code {return_code}")
                    continue
                if message.get("id") == identifier:
                    if "error" in message:
                        raise ValueError(
                            f"FAIL CODEX_HOOK_LIST_PROTOCOL_ERROR: request {identifier} failed"
                        )
                    if not isinstance(message.get("result"), dict):
                        raise ValueError(
                            f"FAIL CODEX_HOOK_LIST_MALFORMED: request {identifier} result is missing"
                        )
                    return message
            raise subprocess.TimeoutExpired([*codex_command, "app-server"], timeout)

        process.stdin.write((json.dumps(initialize) + "\n").encode("utf-8"))
        process.stdin.flush()
        read_response(1)
        process.stdin.write((json.dumps({"method": "initialized"}) + "\n").encode("utf-8"))
        process.stdin.flush()
        process.stdin.write((json.dumps(hooks_list) + "\n").encode("utf-8"))
        process.stdin.flush()
        response = read_response(2)
        return_code = process.poll()
        if return_code not in {None, 0}:
            raise ChildProcessError(f"app-server exited with code {return_code}")
        try:
            reader_error = reader_errors.get_nowait()
        except queue.Empty:
            reader_error = None
        if reader_error is not None:
            raise ValueError("FAIL CODEX_HOOK_LIST_BOUNDS: app-server intake rejected") from reader_error
    except (ChildProcessError, OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("FAIL CODEX_HOOK_LIST_UNAVAILABLE: app-server query failed") from exc
    finally:
        primary = sys.exc_info()[1]
        cleanup_errors: list[BaseException] = []
        if group_owner is not None:
            if process is not None:
                try:
                    # EOF lets the native host stop its own background workers.
                    if process.stdin is not None:
                        process.stdin.close()
                    process.wait(timeout=0.25)
                except (BrokenPipeError, subprocess.TimeoutExpired):
                    pass
                except BaseException as exc:
                    cleanup_errors.append(exc)
                try:
                    # Registration is idempotent only for this same created session.
                    group_owner.bind_process_group(process.pid)
                except BaseException as exc:
                    cleanup_errors.append(exc)
                try:
                    # Even a failed rebind must not skip already-owned cleanup.
                    closure = group_owner.settle(5, direct_process=process)
                    if not closure.complete:
                        cleanup_errors.append(ValueError("app-server group did not settle"))
                except BaseException as exc:
                    cleanup_errors.append(exc)
            else:
                try:
                    group_owner.close()
                except BaseException as exc:
                    cleanup_errors.append(exc)
        elif process is not None:
            # Preserve the existing Windows route; POSIX owns the complete group.
            if process.poll() is None:
                try:
                    process.terminate()
                    process.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    try:
                        process.kill()
                        process.wait(timeout=5)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
            else:
                try:
                    process.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
        for reader in readers:
            reader.join(timeout=5)
        unsettled_readers = any(reader.is_alive() for reader in readers)
        if process is not None and (group_owner is None or not unsettled_readers):
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError as exc:
                        if group_owner is not None:
                            cleanup_errors.append(exc)
        if group_owner is None:
            for reader in readers:
                reader.join(timeout=5)
            if any(reader.is_alive() for reader in readers):
                record_reader_error(ValueError("app-server reader did not settle"))
        elif unsettled_readers:
            cleanup_errors.append(ValueError("app-server reader did not settle"))
        if cleanup_errors:
            failure = ValueError("FAIL CODEX_HOOK_LIST_CLEANUP: app-server did not settle")
            failure.cleanup_errors = tuple(cleanup_errors)
            raise failure from (primary if primary is not None else cleanup_errors[0])
    try:
        reader_error = reader_errors.get_nowait()
    except queue.Empty:
        reader_error = None
    if reader_error is not None:
        raise ValueError("FAIL CODEX_HOOK_LIST_BOUNDS: app-server intake rejected") from reader_error
    if not isinstance(response, dict) or not isinstance(response.get("result"), dict):
        raise ValueError("FAIL CODEX_HOOK_LIST_MALFORMED: hooks/list response is missing")
    data = response["result"].get("data")
    if not isinstance(data, list):
        raise ValueError("FAIL CODEX_HOOK_LIST_MALFORMED: hooks/list data is not an array")
    records: list[dict[str, Any]] = []
    for scope in data:
        if not isinstance(scope, dict) or not isinstance(scope.get("hooks"), list):
            raise ValueError("FAIL CODEX_HOOK_LIST_MALFORMED: hooks/list scope is malformed")
        for record in scope["hooks"]:
            if not isinstance(record, dict):
                raise ValueError("FAIL CODEX_HOOK_LIST_MALFORMED: hook record is not an object")
            records.append(record)
    return records


def _reconcile_codex_trust(
    *,
    rows: list[tuple[str, str, list[str], str | None]],
    target: Path,
    host_os: str,
    mode: str,
    touched_identities: set[str],
    codex_command: list[str],
    codex_home: Path,
    query_cwd: Path,
    native_invocation=None,
) -> list[str]:
    if mode not in CODEX_TRUST_MODES:
        raise ValueError(f"unsupported Codex trust mode: {mode}")
    owned = {
        canonical_identity(
            event,
            argv,
            host_os,
            matcher=matcher,
            source_path=target,
            native_invocation=native_invocation,
        )
        for event, _stem, argv, matcher in rows
    }
    invalid_touched = sorted(touched_identities - owned)
    if invalid_touched:
        raise ValueError(
            "FAIL CODEX_HOOK_TRANSACTION_IDENTITY_INVALID: " + ", ".join(invalid_touched)
        )
    host_matches: dict[str, list[dict[str, Any]]] = {identity: [] for identity in owned}
    owned_without_source = {
        json.dumps(
            {key: value for key, value in json.loads(identity).items() if key != "sourcePath"},
            separators=(",", ":"),
            sort_keys=True,
        ): identity
        for identity in owned
    }
    for record in _codex_hooks_list(
        codex_command=codex_command,
        codex_home=codex_home,
        query_cwd=query_cwd,
    ):
        try:
            identity = _host_identity(record, host_os, native_invocation=native_invocation)
        except ValueError:
            # Foreign handlers are outside this pack. A malformed record that
            # claims our exact source is not foreign and fails closed.
            source_path = record.get("sourcePath")
            if isinstance(source_path, str) and _source_identity(source_path, host_os) == _source_identity(target, host_os):
                raise
            continue
        if identity in host_matches:
            host_matches[identity].append(record)
            continue
        without_source = json.dumps(
            {key: value for key, value in json.loads(identity).items() if key != "sourcePath"},
            separators=(",", ":"),
            sort_keys=True,
        )
        if without_source in owned_without_source:
            raise ValueError(
                "FAIL CODEX_HOOK_LIST_SOURCE_MISMATCH: "
                + owned_without_source[without_source]
            )
    messages: list[str] = []
    pending: list[str] = []
    for identity in sorted(owned):
        matching = host_matches[identity]
        if not matching:
            raise ValueError(f"FAIL CODEX_HOOK_LIST_MISSING: {identity}")
        if len(matching) != 1:
            raise ValueError(f"FAIL CODEX_HOOK_LIST_DUPLICATE: {identity}")
        record = matching[0]
        status = record.get("trustStatus")
        current_hash = record.get("currentHash")
        enabled = record.get("enabled")
        if (
            not isinstance(status, str)
            or not isinstance(current_hash, str)
            or not current_hash
            or not isinstance(enabled, bool)
        ):
            raise ValueError(f"FAIL CODEX_HOOK_LIST_MALFORMED: {identity}")
        if not enabled:
            raise ValueError(f"FAIL CODEX_HOOK_TRUST_DISABLED: {identity}")
        if status == "trusted":
            messages.append(f"PASS CODEX_HOOK_TRUST_TRUSTED {identity}")
            continue
        if status not in {"untrusted", "modified"}:
            raise ValueError(
                f"FAIL CODEX_HOOK_TRUST_UNEXPECTED: {identity} status={status} hash={current_hash}"
            )
        if mode == "report" and identity in touched_identities:
            pending.append(f"{identity} status={status} hash={current_hash}")
            continue
        if mode == "report":
            raise ValueError(
                f"FAIL CODEX_HOOK_TRUST_PREEXISTING_DRIFT: {identity} status={status} hash={current_hash}"
            )
        discriminator = "UNTRUSTED" if status == "untrusted" else "MODIFIED"
        raise ValueError(
            f"FAIL CODEX_HOOK_TRUST_{discriminator}: {identity} status={status} hash={current_hash}"
        )
    if pending:
        messages.append("PENDING_MANUAL_TRUST " + "; ".join(pending))
    return messages


def owned_canonical_identities(
    *, target: Path, platform: str, host_os: str, repo_root: Path,
    managed_targets: dict[str, set[str]] | None = None,
) -> set[str]:
    """Return the current owned registration identities without host interaction."""
    data = _load(target)
    expected = _manifest_stems(repo_root, platform)
    return {
        canonical_identity(
            event,
            argv,
            host_os,
            matcher=matcher,
            source_path=target,
        )
        for event, _stem, argv, matcher in _iter_owned_hooks(data, expected, platform, host_os, managed_targets)
    }


def owned_definition_snapshots(
    *, target: Path, platform: str, host_os: str, repo_root: Path,
    stems: set[str] | None = None,
    managed_targets: dict[str, set[str]] | None = None,
    native_invocation=None,
) -> dict[str, tuple[tuple[int, int, str, str], ...]]:
    """Observe complete owned definitions/positions, including literal legacy forms."""
    data = _load(target)
    expected = _manifest_stems(repo_root, platform) if stems is None else stems
    snapshots: dict[str, list[tuple[int, int, str, str]]] = {}
    for event, group_index, handler_index, group, handler, invocation in _owned_records(
        data, expected, platform, host_os, managed_targets, native_invocation=native_invocation,
    ):
        identity = canonical_identity(
            event, list(invocation.argv), host_os,
            matcher=group.get("matcher"), source_path=target,
            native_invocation=native_invocation,
        )
        # JSON preserves absent keys versus explicit null/empty values. Sibling
        # bodies are excluded: their edits do not change this owned definition.
        snapshot = (
            group_index, handler_index,
            json.dumps({key: value for key, value in group.items() if key != "hooks"}, sort_keys=True),
            json.dumps(handler, sort_keys=True),
        )
        snapshots.setdefault(identity, []).append(snapshot)
    return {identity: tuple(values) for identity, values in snapshots.items()}


def touched_definition_identities(before: dict, after: dict) -> set[str]:
    """Return only surviving identities with a newly observed definition/position."""
    return {
        identity for identity, snapshots in after.items()
        if any(snapshot not in before.get(identity, ()) for snapshot in snapshots)
    }


@dataclass(frozen=True)
class CodexInventoryPlan:
    """Rendered inventory and its original, caller-owned publication binding.

    The plan performs no write and conveys no creator or host-trust authority.
    Its consumer must retain and recheck this acquired authority rather than
    acquiring a new one after publication or adopting a later path occupant.
    """

    authority: _InventoryAuthority
    content: bytes


def _render_codex_inventory(
    data: dict[str, Any],
    *,
    authority: _InventoryAuthority,
    specs: Iterable[tuple[str, Path, str, str | None]],
    host_os: str,
    portable: bool,
    native_invocation=None,
) -> bytes:
    """Render staged hook data; the caller retains all filesystem authority."""
    if portable and not authority.link_chain:
        raise ValueError("portable inventory requires a witnessed linked hooks target")
    spec_rows = list(specs)
    stems = {marker for marker, _script, _event, _matcher in spec_rows}
    if len(stems) != len(spec_rows):
        raise ValueError("duplicate Codex hook marker in installer specifications")
    targets = {marker: {str(script)} for marker, script, _event, _matcher in spec_rows}
    native = native_invocation
    if native is not None:
        if not portable or (native.marker, native.executable, native.event, native.matcher) not in spec_rows:
            raise ValueError("retained invocation requires its exact portable hook specification")
    rows = list(_iter_owned_hooks(data, stems, "codex", host_os, targets, native_invocation=native))
    by_stem: dict[str, list[tuple[str, str, list[str], str | None]]] = {
        stem: [] for stem in stems
    }
    for row in rows:
        by_stem[row[1]].append(row)
    invalid = sorted(
        stem for stem, matches in by_stem.items() if len(matches) != 1
    )
    if invalid:
        raise ValueError(
            "Codex inventory generation requires one registration per marker: "
            + ", ".join(invalid)
        )
    hooks = []
    for marker, _script, expected_event, expected_matcher in spec_rows:
        event, _stem, argv, matcher = by_stem[marker][0]
        if (
            _event_identity(event) != _event_identity(expected_event)
            or matcher != expected_matcher
        ):
            raise ValueError(
                f"Codex inventory registration shape mismatch: {marker}"
            )
        identity = canonical_identity(
            event, argv, host_os, matcher=matcher,
            source_path=authority.resolved_target if portable else authority.target,
            native_invocation=native,
        )
        if portable:
            binding = json.loads(identity)
            binding["sourcePath"] = _PORTABLE_INVENTORY_SOURCE
            identity = json.dumps(binding, separators=(",", ":"), sort_keys=True)
        hooks.append({"stem": marker, "identity": identity})
    payload = {"hooks": sorted(hooks, key=lambda item: item["stem"])}
    if portable:
        payload.update(schemaVersion=2, sourceBinding=_PORTABLE_INVENTORY_SOURCE)
    else:
        payload.update(schemaVersion=1, sourcePath=_source_identity(authority.target, host_os))
    return (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")


def plan_codex_inventory(
    *,
    target: Path,
    specs: Iterable[tuple[str, Path, str, str | None]],
    inventory_path: Path,
    host_os: str,
    portable: bool = False,
    native_invocation=None,
) -> CodexInventoryPlan:
    """Validate and render the existing inventory without destination effects."""
    try:
        authority = _inventory_authority(target, inventory_path, for_write=True)
        if portable and not authority.link_chain:
            raise ValueError("portable inventory requires a witnessed linked hooks target")
        data = _load(authority.resolved_target if portable else authority.target)
        content = _render_codex_inventory(data, authority=authority, specs=specs,
                                          host_os=host_os, portable=portable, native_invocation=native_invocation)
        if portable:
            _recheck_inventory_authority(authority, for_write=True)
        return CodexInventoryPlan(authority, content)
    except _HookHealthFailure:
        raise
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise _HookHealthFailure(
            "E_HOOK_INVENTORY_TARGET_INVALID", "inventory", str(exc)
        ) from exc


def write_codex_inventory(
    *,
    target: Path,
    specs: Iterable[tuple[str, Path, str, str | None]],
    inventory_path: Path,
    host_os: str,
    portable: bool = False,
) -> None:
    """Atomically persist the generated Codex-only expected registration set."""
    temporary: Path | None = None
    try:
        plan = plan_codex_inventory(
            target=target, specs=specs, inventory_path=inventory_path, host_os=host_os,
            portable=portable
        )
        authority = plan.authority
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{authority.inventory.name}.",
            suffix=".tmp",
            dir=authority.inventory.parent,
        )
        temporary = Path(temporary_name)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(plan.content)
            stream.flush()
            os.fsync(stream.fileno())
        _recheck_inventory_authority(authority, for_write=True)
        os.replace(temporary, authority.inventory)
        temporary = None
        written = _inventory_authority(
            authority.target, authority.inventory, for_write=False
        )
        _require_same_hook_target_authority(authority, written)
    except _HookHealthFailure:
        raise
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise _HookHealthFailure(
            "E_HOOK_INVENTORY_TARGET_INVALID", "inventory", str(exc)
        ) from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _load_codex_inventory(
    inventory_path: Path,
    *,
    target: Path,
    host_os: str,
    authority: _InventoryAuthority | None = None,
    native_invocation=None,
) -> tuple[set[str], set[str]]:
    try:
        if authority is None:
            authority = _inventory_authority(target, inventory_path, for_write=False)
        data = _load(authority.inventory)
        version = data.get("schemaVersion")
        if type(version) is not int or version not in (1, 2):
            raise ValueError("Codex hook inventory schema is unsupported")
        portable = version == 2
        if portable:
            if not authority.link_chain:
                raise ValueError("portable inventory requires a witnessed linked hooks target")
            if (set(data) != {"schemaVersion", "sourceBinding", "hooks"}
                    or data["sourceBinding"] != _PORTABLE_INVENTORY_SOURCE):
                raise ValueError("invalid portable source binding")
        def spelling(path: Path | str) -> str:
            value = str(path).replace("\\", "/")
            return value.casefold() if host_os == "windows" else value

        witnessed = {spelling(authority.target), spelling(authority.resolved_target)}
        current = authority.target
        for candidate, _identity, raw_target, _kind in authority.link_chain:
            link = Path(candidate)
            suffix = current.relative_to(link)
            destination = Path(raw_target)
            current = _lexical_absolute(
                (destination if destination.is_absolute() else link.parent / destination) / suffix
            )
            witnessed.add(spelling(current))

        def bind_source(value: Any) -> str:
            if portable:
                if value != _PORTABLE_INVENTORY_SOURCE:
                    raise ValueError("invalid portable source binding")
                return _source_identity(authority.resolved_target, host_os)
            if (
                not isinstance(value, str)
                or not Path(value).is_absolute()
                or spelling(_lexical_absolute(Path(value))) not in witnessed
            ):
                raise ValueError(
                    "Codex hook inventory sourcePath is not a witnessed spelling; "
                    "regenerate inventory from the selected config"
                )
            return _source_identity(authority.resolved_target, host_os)

        def unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("Codex hook inventory identity contains duplicate keys")
                result[key] = value
            return result

        if not portable:
            bind_source(data.get("sourcePath"))
        hooks = data.get("hooks")
        if not isinstance(hooks, list) or not hooks:
            raise ValueError("Codex hook inventory is empty or malformed")
        stems: set[str] = set()
        identities: set[str] = set()
        for hook in hooks:
            if not isinstance(hook, dict):
                raise ValueError("Codex hook inventory entry is malformed")
            stem = hook.get("stem")
            identity = hook.get("identity")
            if not isinstance(stem, str) or not stem or not isinstance(identity, str):
                raise ValueError("Codex hook inventory entry lacks stem or identity")
            payload = json.loads(identity, object_pairs_hook=unique_pairs)
            if not isinstance(payload, dict) or set(payload) != {
                "command",
                "event",
                "handlerType",
                "matcher",
                "sourcePath",
            }:
                raise ValueError("Codex hook inventory identity is incomplete")
            if identity != json.dumps(payload, separators=(",", ":"), sort_keys=True):
                raise ValueError("Codex hook inventory identity is not canonical")
            payload["sourcePath"] = bind_source(payload["sourcePath"])
            identity = json.dumps(payload, separators=(",", ":"), sort_keys=True)
            if stem in stems or identity in identities:
                raise ValueError("Codex hook inventory contains duplicate entries")
            command = payload.get("command")
            if not isinstance(command, str):
                raise ValueError("Codex hook inventory command is malformed")
            argv = command.split("\0")
            native = native_invocation
            if native is not None and stem == native.marker:
                if (not portable or payload["handlerType"] != "command"
                        or payload["event"] != _event_identity(native.event)
                        or not native.matches(native.event, payload["matcher"], argv, host_os)
                        or command != _command_identity(argv, host_os, native_invocation=native)):
                    raise ValueError("Codex hook inventory native invocation mismatch")
            elif _invoked_script(argv, windows_inventory_key=host_os == "windows")[0] is None:
                raise ValueError("Codex hook inventory target is malformed")
            stems.add(stem)
            identities.add(identity)
        if native_invocation is not None:
            if native_invocation.marker not in stems:
                raise ValueError("Codex hook inventory native invocation is missing")
            native_invocation.recheck()
        _recheck_inventory_authority(authority, for_write=False)
        return stems, identities
    except _HookHealthFailure:
        raise
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise _HookHealthFailure(
            "E_HOOK_INVENTORY_TARGET_INVALID", "inventory", str(exc)
        ) from exc


def _hook_manifest(repo_root: Path):
    manifest_path = repo_root / "scripts" / "universal_hooks_manifest.py"
    if manifest_path.is_file():
        spec = importlib.util.spec_from_file_location("universal_hooks_manifest", manifest_path)
        if spec is None or spec.loader is None:
            raise ValueError(f"could not load hook manifest: {manifest_path}")
        manifest = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = manifest
        spec.loader.exec_module(manifest)
    else:
        raise ValueError(f"hook manifest is unavailable: {manifest_path}")

    return manifest


def _manifest_stems(repo_root: Path, platform: str) -> set[str]:
    return set(_hook_manifest(repo_root).registered_hook_stems(platform))


def _selected_hook_targets(specs):
    """Bind only caller-selected package paths, never paths from registrations."""
    targets = {}
    witnesses = {}
    for stem, script, _event, _matcher in specs:
        script = Path(script)
        targets[stem] = {str(script)}
        if script.exists():
            witness = _resolve_hooks_target(script, allow_missing_ordinary=False)
            targets[stem].add(str(witness[0]))
            witnesses[stem] = (script, witness)
    return targets, witnesses


def _recheck_selected_hook_targets(witnesses, stem=None):
    selected = witnesses.values() if stem is None else (witnesses[stem],) if stem in witnesses else ()
    for script, witness in selected:
        if _resolve_hooks_target(script, allow_missing_ordinary=False) != witness:
            raise ValueError("selected managed hook target changed")


def _load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ValueError(f"registration file does not exist: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"registration root is not an object: {path}")
    return data


def serialize_windows_hook_command(tokens: Iterable[str]) -> str:
    """Literal paths for cmd and PowerShell; keep accepted simple bytes stable."""
    rendered = []
    for token in tokens:
        if type(token) is not str or not token:
            raise ValueError("unsupported Windows hook command token")
        if re.fullmatch(r"[A-Za-z0-9_:\\./-]+", token):
            rendered.append(token)
            continue
        normalized = token.replace("\\", "/")
        prefix = (normalized[:3] if re.match(r"^[A-Za-z]:/", normalized)
                  else "//" if normalized.startswith("//") else None)
        # No shell expansion, wildcard interpretation, quotes or line controls.
        # Unicode code points are retained exactly; there is no language filter.
        if (prefix is None or any(c in normalized for c in '"%$!&|<>^?*' + chr(96) + "\u201c\u201d\u201e")
                or any(ord(c) < 32 or 127 <= ord(c) <= 159
                       or 0xD800 <= ord(c) <= 0xDFFF or c in "\u2028\u2029"
                       for c in normalized)
                or ":" in normalized[len(prefix):]):
            raise ValueError(f"unsupported Windows hook command token: {token!r}")
        # A bare path prefix keeps PowerShell in invocation mode. Quoting the
        # whole executable would instead create a string expression.
        rendered.append(prefix + '"' + normalized[len(prefix):] + '"')
    if not rendered:
        raise ValueError("unsupported Windows hook command token")
    return " ".join(rendered)


def _split_windows_command(command: str) -> list[str]:
    if re.search(r'(?:^|\s)(?:[A-Za-z]:/|//)"', command):
        lexer = shlex.shlex(command, posix=True)
        lexer.whitespace_split = True
        lexer.quotes = '"'
        lexer.escape = ""
        lexer.commenters = ""
        tokens = list(lexer)
        if serialize_windows_hook_command(tokens) != command:
            raise ValueError("noncanonical Windows literal hook command")
        return tokens
    return [
        token[1:-1].replace("''", "'")
        if len(token) >= 2 and token[0] == token[-1] and token[0] in {"'", '"'}
        else token
        for token in shlex.split(command, posix=False)
    ]


def _command_argv(hook: dict[str, Any], platform: str, host_os: str) -> list[str]:
    command = hook.get("command")
    if not isinstance(command, str) or not command:
        raise ValueError("hook command is missing")
    args = hook.get("args")
    if platform == "claude":
        if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
            raise ValueError("Claude hook args must be a string array")
        return [command, *args]
    if args is not None:
        raise ValueError("Codex hook entry unexpectedly contains args")
    return (
        _split_windows_command(command)
        if host_os == "windows"
        else shlex.split(command)
    )


@dataclass(frozen=True)
class HookInvocation:
    kind: str
    marker: str | None = None
    argv: tuple[str, ...] = ()
    target: str | None = None


def _invoked_script(
    argv: list[str], *, windows_inventory_key: bool = False,
) -> tuple[str | None, bool]:
    """Parse literal argv or the historical case-folded Windows storage key.

    Storage normalization is for receipt comparison only. Actual registry and
    execution inspection always use the strict interpreter argv grammar.
    """
    if not argv:
        return None, False
    executable = argv[0].replace("\\", "/").rsplit("/", 1)[-1].lower()
    if re.fullmatch(r"python(?:\d+(?:\.\d+)*)?(?:\.exe)?", executable):
        simple = {"-B", "-u", "-I", "-E", "-s", "-S", "-O", "-OO", "-q"}
        with_value = ("-W", "-X")
        if windows_inventory_key:
            simple = {value.casefold() for value in simple}
            with_value = tuple(value.casefold() for value in with_value)
        index = 1
        while index < len(argv) and argv[index].startswith("-"):
            option = argv[index]
            if option == "--":
                index += 1
                break
            if option in {"-c", "-m"}:
                return None, False
            if option in with_value:
                index += 2
            elif option in simple or option.startswith(with_value):
                index += 1
            else:
                return None, False
        return (argv[index], True) if index < len(argv) else (None, False)
    if executable in {"powershell", "powershell.exe", "pwsh", "pwsh.exe"}:
        for index, option in enumerate(argv[1:], 1):
            if option.lower() in {"-command", "-c", "-encodedcommand", "-enc"}:
                return None, False
            if option.lower() == "-file":
                return (argv[index + 1], False) if index + 1 < len(argv) else (None, False)
        return None, False
    if executable in {"bash", "bash.exe", "sh", "sh.exe"}:
        index = 1
        while index < len(argv) and argv[index].startswith("-"):
            option = argv[index]
            if option == "--":
                index += 1
                break
            if option.startswith("-") and "c" in option.lstrip("-"):
                return None, False
            if option in {"-l", "-e", "-u", "-x", "-n"}:
                index += 1
            else:
                return None, False
        return (argv[index], False) if index < len(argv) else (None, False)
    if executable.endswith((".py", ".sh", ".ps1")):
        return argv[0], False
    return None, False


def _stock_hook_operand(argv, *, windows_inventory_key=False):
    """Historical two-token shape, or the exact no-bytecode Python successor.

    This only recognizes shape; callers independently bind command/target,
    event, matcher, receipt, package and source before treating a row as owned.
    """
    if len(argv) == 2:
        return argv[1]
    if len(argv) == 3 and argv[1] == ("-b" if windows_inventory_key else "-B"):
        target, direct = _invoked_script(argv, windows_inventory_key=windows_inventory_key)
        if direct and target == argv[2]:
            return target
    return None


def classify_hook_invocation(
    hook: dict[str, Any], stems: set[str], platform: str, host_os: str,
    managed_targets: dict[str, set[str]] | None = None,
) -> HookInvocation:
    """Pure ownership selection from the actual invocation's script operand."""
    malformed = False
    try:
        argv = _command_argv(hook, "claude" if platform == "generic" else platform, host_os)
    except ValueError:
        malformed = True
        command = hook.get("command")
        if not isinstance(command, str) or not command:
            return HookInvocation("foreign")
        args = hook.get("args")
        if platform == "codex":
            try:
                argv = _split_windows_command(command) if host_os == "windows" else shlex.split(command)
            except ValueError:
                return HookInvocation("foreign")
        elif isinstance(args, str):
            # A corrupted exec-form script operand remains an owned candidate.
            argv = [command, args]
        elif isinstance(args, list):
            argv = [command]
            for arg in args:
                if not isinstance(arg, str):
                    break
                argv.append(arg)
        else:
            try:
                argv = _split_windows_command(command) if host_os == "windows" else shlex.split(command)
            except ValueError:
                return HookInvocation("foreign")
    target, direct_python = _invoked_script(argv)
    if target is None:
        return HookInvocation("foreign")
    path_module = ntpath if host_os == "windows" or ntpath.splitdrive(target)[0] else posixpath
    if not path_module.isabs(target):
        return HookInvocation("foreign")
    key = path_module.normcase(path_module.normpath(target))
    basename = target.replace("\\", "/").rsplit("/", 1)[-1]
    candidate_name = basename.casefold() if host_os == "windows" else basename
    matches = sorted(
        stem for stem in stems
        if (stem.casefold() if host_os == "windows" else stem) in candidate_name and any(path_module.isabs(expected) and path_module.normcase(path_module.normpath(expected)) == key
               for expected in (managed_targets or {}).get(stem, ()))
    )
    if not matches:
        return HookInvocation("unproven" if any((stem.casefold() if host_os == "windows" else stem) in candidate_name for stem in stems) else "foreign")
    if len(matches) > 1:
        raise ValueError("ambiguous owned hook markers: " + ", ".join(matches))
    literal_legacy_shell = malformed and not direct_python and "args" not in hook
    kind = "malformed-owned" if malformed and not literal_legacy_shell else ("current-owned" if direct_python else "legacy-owned")
    return HookInvocation(kind, matches[0], tuple(argv), target)


def _owned_records(data: dict, stems: set[str], platform: str, host_os: str,
                   managed_targets=None, *, native_invocation=None):
    native = native_invocation
    if native is not None:
        if platform != "codex" or host_os != "windows" or native.marker not in stems:
            raise ValueError("retained invocation is outside the selected Windows Codex scope")
        stems = stems - {native.marker}
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        raise ValueError("'hooks' key is not an object")
    for event, entries in hooks.items():
        if not isinstance(entries, list):
            raise ValueError(f"hooks.{event} is not an array")
        for group_index, group in enumerate(entries):
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                continue
            for handler_index, handler in enumerate(group["hooks"]):
                if not isinstance(handler, dict):
                    continue
                if native is not None and handler.get("type") == "command" and "args" not in handler:
                    try:
                        argv = _command_argv(handler, platform, host_os)
                    except ValueError:
                        argv = []
                    if native.matches(event, group.get("matcher"), argv, host_os):
                        yield (event, group_index, handler_index, group, handler,
                               HookInvocation("native-owned", native.marker, tuple(argv), argv[0]))
                        continue
                invocation = classify_hook_invocation(handler, stems, platform, host_os, managed_targets)
                if invocation.kind in {"foreign", "unproven"}:
                    continue
                if invocation.kind == "malformed-owned":
                    raise ValueError("owned hook could not be parsed as this pack's exec shape: " + str(invocation.marker))
                matcher = group.get("matcher")
                if matcher is not None and not isinstance(matcher, str):
                    raise ValueError(f"hooks.{event} matcher is not a string")
                yield event, group_index, handler_index, group, handler, invocation
    if native is not None:
        native.recheck()


def _iter_owned_hooks(
    data: dict[str, Any],
    stems: set[str] | None,
    platform: str,
    host_os: str,
    managed_targets=None,
    *, native_invocation=None,
) -> Iterable[tuple[str, str, list[str], str | None]]:
    """Select owned stems, or every registered command with None (read-only)."""
    if stems is not None:
        for event, _group_index, _handler_index, group, _handler, invocation in _owned_records(
            data, stems, platform, host_os, managed_targets, native_invocation=native_invocation,
        ):
            if invocation.kind not in {"current-owned", "native-owned"}:
                raise ValueError("owned hook uses a legacy invocation: " + str(invocation.marker))
            yield event, str(invocation.marker), list(invocation.argv), group.get("matcher")
        return
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        raise ValueError("'hooks' key is not an object")
    for event, entries in hooks.items():
        if not isinstance(entries, list):
            raise ValueError(f"hooks.{event} is not an array")
        for entry in entries:
            if not isinstance(entry, dict):
                if stems is None:
                    raise ValueError("registered hook group is not an object")
                continue
            matcher = entry.get("matcher")
            if matcher is not None and not isinstance(matcher, str):
                raise ValueError(f"hooks.{event} matcher is not a string")
            commands = entry.get("hooks")
            if not isinstance(commands, list):
                if stems is None:
                    raise ValueError("registered hook handlers are not an array")
                continue
            for command_hook in commands:
                if not isinstance(command_hook, dict):
                    if stems is None:
                        raise ValueError("registered command handler is not an object")
                    continue
                yield event, "", _command_argv(command_hook, platform, host_os), matcher


def _resolve_executable(value: str, host_os: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute():
        if not candidate.is_file():
            raise ValueError(f"registered executable is missing: {candidate}")
        if host_os == "windows" and candidate.suffix.lower() != ".exe":
            raise ValueError(f"registered Windows executable is not a .exe: {candidate}")
        if host_os == "posix" and not os.access(candidate, os.X_OK):
            raise ValueError(f"registered executable is not executable: {candidate}")
        return candidate
    resolved = shutil.which(value)
    if not resolved:
        raise ValueError(f"registered wrapper executable is unavailable: {value}")
    return Path(resolved)


def _target_path(argv: list[str]) -> Path | None:
    target, _direct_python = _invoked_script(argv)
    return Path(target) if target is not None else None


def _synthetic_envelope(event: str, stem: str, scratch_root: Path) -> str:
    transcript_path: Path | None = None
    if stem in {"check-bugfix-discipline", "check-git-push-gate"}:
        transcript_path = scratch_root / f"{stem}.jsonl"
        user_text = (
            "the login page is broken, fix it"
            if stem == "check-bugfix-discipline"
            else "push these changes"
        )
        transcript_path.write_text(
            json.dumps(
                {
                    "type": "user",
                    "message": {
                        "role": "user",
                        "content": [{"type": "text", "text": user_text}],
                    },
                }
            )
            + "\n",
            encoding="utf-8",
        )
    if event == "PreToolUse":
        payload = {
            "hookEventName": event,
            "tool_name": "Edit",
            "tool_input": {},
        }
        if stem == "check-git-push-gate":
            payload["tool_name"] = "Bash"
            payload["tool_input"] = {"command": "git push"}
        if stem == "check-mcp-momentum":
            payload["tool_name"] = "Bash"
            payload["tool_input"] = {"command": "rg -n 'def health_probe' src/"}
        if transcript_path is not None:
            payload["transcript_path"] = str(transcript_path)
    elif event == "Stop":
        payload = {"hookEventName": event, "last_assistant_message": "done"}
    elif event == "SessionStart":
        payload = {"hookEventName": event, "source": "startup"}
    else:
        payload = {"hookEventName": event, "prompt": "health check"}
    return json.dumps(payload)


def _retained_selection_owner():
    path = Path(__file__).resolve().with_name("retained_hook_selection.py")
    spec = importlib.util.spec_from_file_location("orche_retained_hook_selection", path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(path.read_bytes(), str(path), "exec", dont_inherit=True), module.__dict__)
    return module


def _retained_selection_home():
    return _retained_selection_owner().local_home()


def _require_retained_hook_set(binding, authority, expected, identities, host):
    _, python, _, specs, flags = binding
    desired = {canonical_identity(event, [str(python), *flags, str(script)], host, matcher=matcher,
                                  source_path=authority.resolved_target)
               for _, script, event, matcher in specs}
    if not authority.link_chain or expected != {row[0] for row in specs} or identities != desired:
        raise _HookHealthFailure("E_HOOK_INVENTORY_TARGET_INVALID", "inventory",
                                 "shared Codex registration inventory does not match the verified retained package")


def verify_config(
    *,
    target: Path,
    platform: str,
    host_os: str,
    repo_root: Path,
    verify_fires: bool,
    codex_trust_mode: str | None = None,
    touched_identities: set[str] | None = None,
    inventory_path: Path | None = None,
    codex_command: list[str] | None = None,
    codex_home: Path | None = None,
    query_cwd: Path | None = None,
    installed_root: Path | None = None,
    selected_stems: set[str] | None = None,
    native_invocation=None,
) -> list[str]:
    native = native_invocation
    if native is not None and (platform != "codex" or host_os != "windows" or inventory_path is None
                               or verify_fires):
        raise ValueError("retained invocation requires Windows Codex inventory without dispatch")
    inventory_identities: set[str] | None = None
    authority: _InventoryAuthority | None = None
    if inventory_path is not None:
        if platform != "codex":
            raise ValueError("generated hook inventory is Codex-only")
        authority = _inventory_authority(target, inventory_path, for_write=False)
        data = _load(authority.resolved_target)
        expected, inventory_identities = _load_codex_inventory(
            inventory_path, target=target, host_os=host_os, authority=authority,
            native_invocation=native,
        )
    else:
        data = _load(target)
        expected = _manifest_stems(repo_root, platform)
    linked_package_fallback = False
    retained = None
    if (installed_root is None and platform == "codex" and os.name == "nt" and host_os == "windows"
            and authority is not None and authority.link_chain and not verify_fires and native is None
            and codex_trust_mode in {"report", "require"} and not (repo_root.parent / "bundle.json").is_file()):
        owner = _retained_selection_owner()
        home = _retained_selection_home()
        retained = owner.selected(home, target, same_path=_same_path)
        if retained is not None:
            _require_retained_hook_set(retained, authority, expected, inventory_identities, host_os)
            installed_root = retained[2]
    if installed_root is None:
        installed_root, linked_package_fallback = _implicit_installed_root(
            target, platform, repo_root, authority
        )
    if installed_root is None:
        raise ValueError("managed hook package is not bound to this target; provide --installed-root")
    specs = (retained[3] if retained is not None else
             _hook_manifest(repo_root).registered_hook_specs(platform, installed_root))
    available = {stem for stem, _script, _event, _matcher in specs}
    if selected_stems is not None:
        if not isinstance(selected_stems, set) or not selected_stems or not selected_stems <= available:
            raise ValueError("selected hook scope is invalid for the managed package")
        if inventory_identities is not None and expected != selected_stems:
            raise _HookHealthFailure(
                "E_HOOK_INVENTORY_TARGET_INVALID", "inventory",
                "Codex hook inventory does not match the selected hook scope",
            )
        expected = selected_stems
    if not expected <= available:
        raise ValueError("hook scope contains entries outside the managed package")
    if native is not None:
        specs = native.selected_specs(specs)
    managed_targets, selected_witnesses = _selected_hook_targets(
        [row for row in specs if row[0] in expected]
    )
    rows = list(_iter_owned_hooks(data, expected, platform, host_os, managed_targets, native_invocation=native))
    if inventory_identities is not None:
        assert authority is not None
        actual_identities = {
            canonical_identity(
                event,
                argv,
                host_os,
                matcher=matcher,
                source_path=authority.resolved_target,
                native_invocation=native,
            )
            for event, _stem, argv, matcher in rows
        }
        if actual_identities != inventory_identities:
            raise _HookHealthFailure(
                "E_HOOK_INVENTORY_TARGET_INVALID",
                "inventory",
                ("Codex hook registration differs from generated inventory under the implicit "
                 "logical package; adjacent retained bundle marker unavailable"
                 if linked_package_fallback else
                 "Codex hook registration drifted from generated inventory"),
            )
    counts: dict[str, int] = {stem: 0 for stem in expected}
    messages: list[str] = (["SCOPE inventory-declared registrations only"]
                           if inventory_identities is not None and selected_stems is None else [])
    with tempfile.TemporaryDirectory(prefix="orchestrarium-hook-health-") as scratch:
        scratch_root = Path(scratch)
        foreign_cwd = scratch_root / "foreign-cwd"
        foreign_cwd.mkdir()
        for event, stem, argv, _matcher in rows:
            _recheck_selected_hook_targets(selected_witnesses, stem)
            counts[stem] += 1
            executable = _resolve_executable(argv[0], host_os)
            target_path = _target_path(argv)
            if target_path is not None:
                if not target_path.is_absolute():
                    raise ValueError(f"registered target is not absolute for {stem}: {target_path}")
                if not target_path.is_file():
                    raise ValueError(f"registered target is missing for {stem}: {target_path}")
            if verify_fires:
                hook_env = os.environ.copy()
                hook_env["PYTHONDONTWRITEBYTECODE"] = "1"
                if stem == "check-mcp-momentum":
                    synthetic_home = scratch_root / "synthetic-mcp-home"
                    synthetic_home.mkdir(exist_ok=True)
                    if platform == "claude":
                        (synthetic_home / ".agents-mode.yaml").write_text(
                            "mcpMode: force\n", encoding="utf-8"
                        )
                    hook_env["HOME"] = str(synthetic_home)
                    hook_env["USERPROFILE"] = str(synthetic_home)
                completed = subprocess.run(
                    [str(executable), *argv[1:]],
                    input=_synthetic_envelope(event, stem, scratch_root),
                    capture_output=True,
                    text=True,
                    timeout=15,
                    cwd=foreign_cwd,
                    env=hook_env,
                )
                if completed.returncode != 0:
                    raise ValueError(
                        f"{stem} failed to fire (exit {completed.returncode}): "
                        f"{completed.stderr.strip()}"
                    )
                if stem in {"check-bugfix-discipline", "check-git-push-gate"}:
                    if '"permissionDecision"' not in completed.stdout or '"deny"' not in completed.stdout:
                        raise ValueError(
                            f"{stem} fired without its expected deny payload: "
                            f"{completed.stdout.strip()}"
                        )
                if stem == "check-mcp-momentum":
                    try:
                        payload = json.loads(completed.stdout)
                    except json.JSONDecodeError as exc:
                        raise ValueError(
                            "check-mcp-momentum fired without its expected decision"
                        ) from exc
                    if not isinstance(payload, dict):
                        raise ValueError(
                            "check-mcp-momentum fired without its expected decision"
                        )
                    specific = payload.get("hookSpecificOutput")
                    if not isinstance(specific, dict):
                        raise ValueError(
                            "check-mcp-momentum fired without its expected decision"
                        )
                    event_ok = specific.get("hookEventName") == "PreToolUse"
                    context = specific.get("additionalContext")
                    if platform == "claude":
                        response_ok = (
                            isinstance(context, str)
                            and "[MCP-FORCE-ADVISORY]"
                            in context
                            and "permissionDecision" not in specific
                            and "permissionDecision" not in payload
                        )
                    else:
                        response_ok = "mcp-momentum" in str(context)
                    if not event_ok or not response_ok:
                        raise ValueError(
                            "check-mcp-momentum fired without its expected decision"
                        )
            messages.append(f"PASS {platform} {event} {stem}")
    missing = sorted(stem for stem, count in counts.items() if count == 0)
    duplicates = sorted(stem for stem, count in counts.items() if count > 1)
    if missing:
        raise ValueError("missing registered hooks: " + ", ".join(missing))
    if duplicates:
        raise ValueError("duplicate registered hooks: " + ", ".join(duplicates))
    _recheck_selected_hook_targets(selected_witnesses)
    if authority is not None:
        _recheck_inventory_authority(authority, for_write=False)
    if codex_trust_mode is not None:
        if platform != "codex":
            raise ValueError("Codex trust reconciliation is only valid for platform=codex")
        messages.extend(
            _reconcile_codex_trust(
                rows=rows,
                target=target,
                host_os=host_os,
                mode=codex_trust_mode,
                touched_identities=touched_identities or set(),
                codex_command=codex_command
                or resolve_codex_command(os.environ.get("CODEX_BIN")),
                codex_home=(codex_home or target.parent).expanduser().resolve(),
                query_cwd=(query_cwd or Path.cwd()).expanduser().resolve(),
                **({"native_invocation": native} if native is not None else {}),
            )
        )
    if native is not None:
        native.recheck()
    if retained is not None and owner._read(home) != retained[0]:
        raise ValueError("local retained selection changed during native trust reconciliation")
    return messages


def _default_checks(repo_root: Path) -> list[tuple[Path, str, Path | None]]:
    home = Path.home()
    return [
        (home / ".claude" / "settings.json", "claude", home / ".claude" / "agents"),
        (home / ".codex" / "hooks.json", "codex", None),
    ]


def _implicit_installed_root(
    target: Path, platform: str, repo_root: Path, authority: _InventoryAuthority | None
) -> tuple[Path | None, bool]:
    """Return the package root and whether a linked inventory used the logical fallback."""
    linked_inventory = platform == "codex" and authority is not None and bool(authority.link_chain)
    if linked_inventory and (repo_root.parent / "bundle.json").is_file():
        # Use the same retained-package qualification as the installer. Do not
        # derive executable paths from hooks.json or inventory data.
        from production_installer import _retained_codex_hook_root

        return _retained_codex_hook_root(repo_root, target), False
    return _installed_root_for_target(target, platform), linked_inventory


def _installed_root_for_target(target: Path, platform: str) -> Path | None:
    """Resolve only the documented logical settings-to-package relationship."""
    selected = Path(os.path.abspath(target.expanduser()))
    if platform == "codex":
        directory, filename = ".codex", "hooks.json"
        relative = Path(".agents/skills/lead")
    elif platform == "claude":
        directory, filename = ".claude", "settings.json"
        relative = Path(".claude/agents")
    else:
        return None
    if os.path.normcase(selected.name) == os.path.normcase(filename) and os.path.normcase(selected.parent.name) == os.path.normcase(directory):
        return selected.parent.parent / relative
    return None


def _codex_inventory_sidecar(target: Path) -> Path:
    """Locate the inventory beside the final ordinary Codex hooks target."""

    try:
        resolved_target, _link_chain, _target_identity = _resolve_hooks_target(
            target, allow_missing_ordinary=True
        )
        return resolved_target.parent / INVENTORY_NAME
    except _HookHealthFailure:
        raise
    except (OSError, ValueError) as exc:
        raise _HookHealthFailure(
            "E_HOOK_INVENTORY_TARGET_INVALID", "inventory", str(exc)
        ) from exc


def _leftover_wrappers(
    installed_root: Path,
    repo_root: Path,
    platform: str,
) -> list[Path]:
    stems = _manifest_stems(repo_root, platform)
    leftovers: list[Path] = []
    for subdir in ("scripts", "hooks"):
        for stem in sorted(stems):
            for extension in (".ps1", ".sh"):
                candidate = installed_root / subdir / f"{stem}{extension}"
                if candidate.is_file():
                    leftovers.append(candidate)
    return leftovers


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", help="Explicit settings.json or hooks.json")
    parser.add_argument("--platform", choices=("claude", "codex"))
    parser.add_argument("--host-os", choices=("posix", "windows"))
    parser.add_argument("--installed-root", help="Provider root containing scripts/ and hooks/")
    parser.add_argument("--selected-hook", action="append", help="Caller-selected managed hook marker")
    parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--verify-fires", action="store_true")
    parser.add_argument("--retained-native-reminder", nargs=2, metavar=("RELEASE", "SHA256"),
                        help=argparse.SUPPRESS)
    parser.add_argument("--codex-trust-mode", choices=sorted(CODEX_TRUST_MODES))
    parser.add_argument("--inventory", help="Generated Codex hook inventory")
    parser.add_argument("--codex-command-json", help="Exact resolved Codex command prefix as JSON")
    parser.add_argument("--codex-home", help="Effective CODEX_HOME used by the selected runtime")
    parser.add_argument("--query-cwd", help="Exact cwd used for hooks/list scope resolution")
    parser.add_argument(
        "--touched-identity",
        action="append",
        default=[],
        help="Ephemeral canonical identity created or replaced by this install transaction",
    )
    args = parser.parse_args()

    repo_root = Path(args.repo_root).expanduser().resolve()
    host_os = args.host_os or ("windows" if os.name == "nt" else "posix")
    try:
        selection = args.retained_native_reminder
        if selection is not None and (
            os.name != "nt" or host_os != "windows" or args.platform != "codex"
            or not args.target or not args.inventory or args.verify_fires
            or Path(__file__).resolve() != repo_root / "scripts/check-hook-health.py"
        ):
            raise ValueError("retained reminder readback requires its Windows Codex owner without dispatch")
        if args.selected_hook is not None and len(args.selected_hook) != len(set(args.selected_hook)):
            raise ValueError("selected hook scope contains duplicates")
        codex_command: list[str] | None = None
        if args.codex_command_json:
            decoded_command = json.loads(args.codex_command_json)
            if (
                not isinstance(decoded_command, list)
                or not decoded_command
                or not all(isinstance(value, str) and value for value in decoded_command)
                or not Path(decoded_command[0]).is_absolute()
            ):
                raise ValueError("--codex-command-json must contain a nonempty absolute command")
            codex_command = decoded_command
        if args.target or args.platform:
            if not args.target or not args.platform:
                raise ValueError("--target and --platform must be supplied together")
            checks = [
                (
                    Path(args.target).expanduser(),
                    args.platform,
                    Path(args.installed_root).expanduser() if args.installed_root else None,
                )
            ]
        else:
            checks = _default_checks(repo_root)
        for target, platform, installed_root in checks:
            inventory_path = Path(args.inventory).expanduser() if args.inventory else None
            if (platform == "codex" and inventory_path is None
                    and (args.codex_trust_mode or (repo_root.parent / "bundle.json").is_file())):
                sibling = _codex_inventory_sidecar(target)
                if sibling.is_file():
                    inventory_path = sibling
                elif args.codex_trust_mode:
                    raise _HookHealthFailure(
                        "E_HOOK_INVENTORY_TARGET_INVALID",
                        "inventory",
                        f"installed Codex hook inventory is missing: {sibling}",
                    )
            native = None
            if selection is not None:
                from production_installer import _bind_retained_native_preview, _retained_codex_hook_root
                retained = _retained_codex_hook_root(repo_root, target)
                if installed_root != retained or inventory_path != _codex_inventory_sidecar(target):
                    raise ValueError("retained readback requires the selected package and linked inventory")
                native = _bind_retained_native_preview(repo_root, retained, tuple(selection))
            for message in verify_config(
                target=target,
                platform=platform,
                host_os=host_os,
                repo_root=repo_root,
                verify_fires=args.verify_fires,
                codex_trust_mode=args.codex_trust_mode,
                touched_identities=set(args.touched_identity),
                inventory_path=inventory_path,
                codex_command=codex_command,
                codex_home=Path(args.codex_home).expanduser() if args.codex_home else None,
                query_cwd=Path(args.query_cwd).expanduser() if args.query_cwd else None,
                installed_root=installed_root,
                selected_stems=set(args.selected_hook) if args.selected_hook is not None else None,
                **({"native_invocation": native} if native is not None else {}),
            ):
                print(message)
            if installed_root is not None:
                for wrapper in _leftover_wrappers(installed_root, repo_root, platform):
                    print(f"WARN leftover hook wrapper: {wrapper}")
        return 0
    except (
        OSError,
        ValueError,
        json.JSONDecodeError,
        subprocess.TimeoutExpired,
    ) as exc:
        failure = (
            exc
            if isinstance(exc, _HookHealthFailure)
            else _HookHealthFailure("E_HOOK_HEALTH_FAILED", "health", str(exc))
        )
        _write_failure_envelope(failure)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

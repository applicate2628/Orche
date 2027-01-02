#!/usr/bin/env python3
"""Resolve effective Orchestrarium agents-mode values across precedence layers."""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import io
import json
import os
import re
import stat
import sys
import tomllib
from pathlib import Path
from typing import Any, Callable


PROVIDER_DIRS = {
    "codex": ".agents",
    "claude": ".claude",
}
REMOVED_EXTERNAL_PROVIDERS = frozenset({"gemini", "qwen"})
EXTERNAL_DISPATCH_PROVIDERS = ("kimi", "grok")
_EXTERNAL_SOL_FAMILY_PROFILES = ("sol-latest-high", "sol-latest-xhigh")
_EXTERNAL_ROLE_TAXONOMY_NAME = "external-role-taxonomy.v1.json"
_EXTERNAL_ROLE_TAXONOMY_MAX_BYTES = 64 * 1024
_EXTERNAL_ROLE_LANES = frozenset(
    {"consultant", "external-worker", "external-reviewer", "none"}
)
PROVIDER_CHOICES = tuple(sorted((*PROVIDER_DIRS, *EXTERNAL_DISPATCH_PROVIDERS)))
_EXTERNAL_EXECUTION_DISPOSITIONS = frozenset(
    {"explicit-wrapper", "classifier-only"}
)
_LEGACY_EXTERNAL_EXECUTION_DISPOSITIONS = {
    "explicit-read-only": "explicit-wrapper"
}
_EXTERNAL_AVAILABILITIES = frozenset({"available", "unavailable"})
_EXTERNAL_DISPOSITION_AVAILABILITY_PAIRS = frozenset(
    {
        ("explicit-wrapper", "available"),
        ("classifier-only", "unavailable"),
    }
)
_TASK_SANDBOX = {"read-only": "read-only", "bounded-write": "workspace-write"}
# The mechanical plan fixes the role and allowed effects independently of its model.
_MECHANICAL_TASK_CLASSES = {
    "micro": ("mechanical-scout", "read-only"),
    "mechanical-read": ("mechanical-scout", "read-only"),
    "mechanical": ("mechanical-worker", "bounded-write"),
}
_MECHANICAL_ROLES = frozenset(role for role, _ in _MECHANICAL_TASK_CLASSES.values())
_LUNA_ALLOWED_REASONING_EFFORTS = ("high", "xhigh", "max")
_LUNA_OPERATION_SCHEMA_V1 = {
    "path-kind": frozenset({"path"}),
    "file-size": frozenset({"path"}),
    "sha256": frozenset({"path"}),
    "read-lines": frozenset({"path", "start", "count"}),
    "list-directory": frozenset({"path"}),
    "literal-equals": frozenset({"left", "right"}),
}
_MECHANICAL_EXECUTION_CONTRACT_V1 = {
    "schemaVersion": 1,
    "requiresFullySpecifiedTask": True,
    "decisionAuthority": "none",
    "ambiguity": "abort",
    "fallback": "none",
    "objectiveOracle": "caller-required",
    "defaultEffort": "xhigh",
    "allowedCallerEfforts": list(_LUNA_ALLOWED_REASONING_EFFORTS),
    "scout": {
        "status": "native-required-when-feature-enabled",
        "planContract": "LunaExecutionContractV1",
        "outputContract": "ScoutFactsV1",
        "readProbeOrder": "caller-specified-exact-order",
        "targetBinding": "required-exact-git-root",
        "allowedTools": "caller-supplied-exact-runtime-ids",
        "allowedOperations": list(_LUNA_OPERATION_SCHEMA_V1),
        "toolAttestation": "caller-required-exact-equality",
        "factsOnly": True,
        "forbiddenOutputs": [
            "diagnosis",
            "design",
            "selection",
            "recommendation",
            "risk",
            "gate",
        ],
    },
    "worker": {
        "status": "native-required-when-feature-enabled",
        "planContract": "LunaExecutionContractV1",
        "sandboxMode": "workspace-write",
        "targetBinding": "required-exact-git-root",
        "allowedTools": "caller-supplied-exact-runtime-ids",
        "allowedOperations": ["apply-exact-patch"],
        "precondition": "caller-specified-exact-pre-image-sha256",
        "postcondition": "caller-verifies-exact-post-image-sha256",
        "forbiddenOperations": ["shell", "delete", "rename", "path-choice"],
        "directCodeOrPatchAuthoring": False,
    },
}

_LUNA_PLAN_COMMON_FIELDS = frozenset(
    {
        "version",
        "probeId",
        "role",
        "taskClass",
        "decisionAuthority",
        "exactRoot",
        "allowedTools",
        "operations",
        "objectiveOracle",
    }
)
_LUNA_SCOUT_PLAN_FIELDS = _LUNA_PLAN_COMMON_FIELDS | {"expectedFactsVersion"}
_LUNA_WORKER_OPERATION_FIELDS = frozenset({"ordinal", "op", "tool", "args"})
_LUNA_WORKER_PATCH_FIELDS = frozenset(
    {
        "path",
        "patch",
        "patchSha256",
        "preImageSha256",
        "postImageSha256",
        "preflight",
    }
)
_LUNA_WORKER_PREFLIGHT_FIELDS = frozenset({"kind", "expectedRoot"})
_LUNA_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_LUNA_RESERVED_TOOL_SURFACES = frozenset(
    {
        "runtimedefault",
        "default",
        "runtime",
        "inherit",
        "inherited",
        "auto",
        "all",
        "any",
        "none",
        "shell",
        "shellcommand",
        "execcommand",
        "bash",
        "powershell",
        "pwsh",
        "cmd",
        "terminal",
        "command",
        "exec",
    }
)
_SCOUT_FACTS_FIELDS = frozenset(
    {"version", "probeId", "role", "facts", "observedTools"}
)
_SCOUT_FACT_FIELDS = frozenset(
    {"ordinal", "op", "execution", "value", "errorId"}
)
_LUNA_ERROR_ID = re.compile(r"E_[A-Z0-9_]{1,120}\Z")
_LUNA_AUTHORITY_FIELDS = frozenset(
    {
        "pass",
        "status",
        "verdict",
        "decision",
        "recommendation",
        "risk",
        "gate",
        "publication",
        "authorizing",
        "nextstep",
    }
)

# Layer-provenance trust boundary (F9): ranks supplied by the user's own machine-global
# configuration vs. ranks a cloned repository can supply. Executable-bearing values
# (currently `reserveResolver: wrapper:<command>`) are honored only from user-global
# layers; a project-local executable value that user-global config does not also define
# is flagged `project-UNCONFIRMED` and requires explicit first-use user confirmation
# (recorded durably by writing the approved value into a user-global layer) before launch.
PROJECT_RANKS = frozenset({"local", "local-legacy"})
USER_GLOBAL_RANKS = frozenset({"global", "global-legacy", "shared-global"})


def _is_reparse_metadata(metadata: os.stat_result) -> bool:
    return bool(
        getattr(metadata, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _ordinary_file(path: Path) -> bool:
    try:
        metadata = path.lstat()
    except OSError:
        return False
    return (
        stat.S_ISREG(metadata.st_mode)
        and not stat.S_ISLNK(metadata.st_mode)
        and not _is_reparse_metadata(metadata)
    )


def _ordinary_directory(path: Path) -> bool:
    try:
        metadata = path.lstat()
    except OSError:
        return False
    return (
        stat.S_ISDIR(metadata.st_mode)
        and not stat.S_ISLNK(metadata.st_mode)
        and not _is_reparse_metadata(metadata)
        and not getattr(os.path, "isjunction", lambda _path: False)(path)
    )


def _luna_validation_result(stable_id: str | None) -> dict[str, Any]:
    """Return a caller-owned, nonauthorizing validation outcome."""

    return {
        "schemaVersion": 1,
        "valid": stable_id is None,
        "stableId": stable_id,
        "fallback": "none",
        "authorizing": False,
    }


def _exact_fields(value: Any, fields: frozenset[str]) -> bool:
    return isinstance(value, dict) and set(value) == fields


def _valid_luna_identifier(value: Any) -> bool:
    return (
        isinstance(value, str)
        and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", value))
    )


def _luna_tool_identity(value: Any) -> str | None:
    if not _valid_luna_identifier(value):
        return None
    if value.casefold() in _LUNA_RESERVED_TOOL_SURFACES or re.fullmatch(
        r"(?:runtime[._:-]+default|shell[._:-]+command|exec[._:-]+command)",
        value,
        flags=re.IGNORECASE,
    ):
        return None
    return value


def _valid_luna_tool_id(value: Any) -> bool:
    return _luna_tool_identity(value) is not None


def _valid_luna_tools(value: Any, *, scalar_tool: Any = None) -> bool:
    if not isinstance(value, list):
        return False
    identities = [_luna_tool_identity(tool) for tool in value]
    if any(identity is None for identity in identities):
        return False
    if len(identities) != len(set(identities)):
        return False
    if scalar_tool is None:
        return True
    return _valid_luna_tool_id(scalar_tool) and value == [scalar_tool]


def _valid_relative_probe_path(value: Any) -> bool:
    if (
        not isinstance(value, str)
        or not value
        or "\x00" in value
        or "\\" in value
        or ":" in value
        or value.startswith("/")
    ):
        return False
    components = value.split("/")
    return all(component not in {"", ".", ".."} for component in components)


def _luna_metadata_signature(metadata: Any) -> tuple[Any, ...]:
    identity = (
        metadata.st_mode,
        metadata.st_dev,
        metadata.st_ino,
        getattr(metadata, "st_file_attributes", 0),
    )
    if stat.S_ISDIR(metadata.st_mode):
        return identity
    return identity + (
        metadata.st_size,
        getattr(metadata, "st_mtime_ns", None),
        getattr(metadata, "st_ctime_ns", None),
    )


def _luna_component_metadata(
    path: Path,
    *,
    allow_anchor_mount: bool,
) -> Any | None:
    try:
        metadata = os.lstat(path)
        is_junction = getattr(os.path, "isjunction", lambda _path: False)(path)
        is_mount = os.path.ismount(path)
    except OSError:
        return None
    if (
        stat.S_ISLNK(metadata.st_mode)
        or _is_reparse_metadata(metadata)
        or is_junction
        or (is_mount and not allow_anchor_mount)
    ):
        return None
    return metadata


def _luna_absolute_chain(path: Path) -> list[Path] | None:
    if not path.is_absolute() or not path.anchor:
        return None
    anchor = Path(path.anchor)
    chain = [anchor]
    cursor = anchor
    for component in path.parts[1:]:
        cursor = cursor / component
        chain.append(cursor)
    return chain


def _luna_stable_ordinary_chain(
    chain: list[Path] | None,
    *,
    leaf_kind: str,
    selected_root: Path,
) -> tuple[Path, Any] | None:
    if not chain:
        return None
    # A selected POSIX volume is analogous to a drive anchor, not a child escape.
    # Reparse/link checks remain unconditional; both passes bind native identity.
    snapshots: list[tuple[Path, tuple[Any, ...]]] = []
    leaf_metadata: Any = None
    for index, path in enumerate(chain):
        metadata = _luna_component_metadata(
            path,
            allow_anchor_mount=(path == Path(path.anchor) or path == selected_root
                                or path in selected_root.parents),
        )
        if metadata is None:
            return None
        is_leaf = index == len(chain) - 1
        if not is_leaf or leaf_kind == "directory":
            if not stat.S_ISDIR(metadata.st_mode):
                return None
        elif leaf_kind == "file":
            if not stat.S_ISREG(metadata.st_mode):
                return None
        elif leaf_kind == "ordinary":
            if not (stat.S_ISREG(metadata.st_mode) or stat.S_ISDIR(metadata.st_mode)):
                return None
        elif leaf_kind != "entry":
            return None
        snapshots.append((path, _luna_metadata_signature(metadata)))
        leaf_metadata = metadata
    for index, (path, signature) in enumerate(snapshots):
        metadata = _luna_component_metadata(
            path,
            allow_anchor_mount=(path == Path(path.anchor) or path == selected_root
                                or path in selected_root.parents),
        )
        if metadata is None or _luna_metadata_signature(metadata) != signature:
            return None
    return chain[-1], leaf_metadata


def _luna_existing_target(
    exact_root: Path,
    value: Any,
    *,
    leaf_kind: str,
    allow_missing_leaf: bool = False,
) -> tuple[Path, Any] | None:
    if not _valid_relative_probe_path(value):
        return None
    root_chain = _luna_absolute_chain(exact_root)
    if _luna_stable_ordinary_chain(root_chain, leaf_kind="directory", selected_root=exact_root) is None:
        return None
    components = value.split("/")
    candidate = exact_root.joinpath(*components)
    try:
        relative = candidate.relative_to(exact_root)
    except ValueError:
        return None
    if tuple(relative.parts) != tuple(components):
        return None
    target_chain = [exact_root]
    cursor = exact_root
    for component in components:
        cursor = cursor / component
        target_chain.append(cursor)
    existing = _luna_stable_ordinary_chain(target_chain, leaf_kind=leaf_kind, selected_root=exact_root)
    if existing is not None or not allow_missing_leaf:
        return existing
    parent_chain = target_chain[:-1]
    if _luna_stable_ordinary_chain(parent_chain, leaf_kind="directory", selected_root=exact_root) is None:
        return None
    try:
        os.lstat(candidate)
    except FileNotFoundError:
        if _luna_stable_ordinary_chain(parent_chain, leaf_kind="directory", selected_root=exact_root) is None:
            return None
        return candidate, None
    except OSError:
        return None
    return None


def _luna_existing_file_sha256(path: Path, expected_metadata: Any) -> str | None:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor: int | None = None
    try:
        descriptor = os.open(path, flags)
        opened = os.fstat(descriptor)
        expected_identity = (
            stat.S_IFMT(expected_metadata.st_mode),
            expected_metadata.st_dev,
            expected_metadata.st_ino,
        )
        opened_identity = (stat.S_IFMT(opened.st_mode), opened.st_dev, opened.st_ino)
        if not stat.S_ISREG(opened.st_mode) or opened_identity != expected_identity:
            return None
        digest = hashlib.sha256()
        captured_size = opened.st_size
        remaining = captured_size + 1
        observed_size = 0
        while remaining:
            chunk = os.read(descriptor, min(1024 * 1024, remaining))
            if not chunk:
                break
            observed_size += len(chunk)
            remaining -= len(chunk)
            if observed_size > captured_size:
                return None
            digest.update(chunk)
        if observed_size != captured_size:
            return None
        after = _luna_component_metadata(path, allow_anchor_mount=False)
        if (
            after is None
            or _luna_metadata_signature(after)
            != _luna_metadata_signature(expected_metadata)
            or os.fstat(descriptor).st_size != captured_size
        ):
            return None
        return digest.hexdigest()
    except OSError:
        return None
    finally:
        if descriptor is not None:
            os.close(descriptor)


def _normalized_absolute_path(value: Any) -> str | None:
    if isinstance(value, os.PathLike):
        value = os.fspath(value)
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        return None
    return os.path.normcase(os.path.normpath(str(path)))


def _validate_luna_operation(
    operation: Any,
    expected_ordinal: int,
    *,
    exact_root: Path,
) -> str | None:
    if not _exact_fields(operation, frozenset({"ordinal", "op", "args"})):
        return "E_LUNA_PLAN_INVALID"
    if operation["ordinal"] != expected_ordinal:
        return "E_LUNA_PLAN_INVALID"
    op = operation["op"]
    if op not in _LUNA_OPERATION_SCHEMA_V1:
        return "E_LUNA_FORBIDDEN_OPERATION"
    args = operation["args"]
    expected_fields = _LUNA_OPERATION_SCHEMA_V1[op]
    if not _exact_fields(args, expected_fields):
        return "E_LUNA_PLAN_INVALID"
    if "path" in args:
        leaf_kind = (
            "directory"
            if op == "list-directory"
            else "entry"
            if op == "path-kind"
            else "file"
        )
        if not _valid_relative_probe_path(args["path"]):
            return "E_LUNA_PLAN_INVALID"
        if _luna_existing_target(
            exact_root,
            args["path"],
            leaf_kind=leaf_kind,
            allow_missing_leaf=op == "path-kind",
        ) is None:
            return "E_LUNA_PRECONDITION_FAILED"
    if op == "read-lines" and (
        isinstance(args["start"], bool)
        or not isinstance(args["start"], int)
        or args["start"] < 0
        or isinstance(args["count"], bool)
        or not isinstance(args["count"], int)
        or args["count"] <= 0
    ):
        return "E_LUNA_PLAN_INVALID"
    if op == "literal-equals" and any(
        isinstance(item, (dict, list, tuple, set))
        for item in (args["left"], args["right"])
    ):
        return "E_LUNA_PLAN_INVALID"
    return None


def _valid_luna_plan_fields(plan: Any, required: frozenset[str]) -> bool:
    if not isinstance(plan, dict):
        return False
    fields = set(plan)
    return fields == required or fields == required | {"reasoningEffort"}


def _validate_luna_worker_operation(
    operation: Any,
    *,
    exact_root: str,
    allowed_tools: list[str],
) -> str | None:
    if not _exact_fields(operation, _LUNA_WORKER_OPERATION_FIELDS):
        return "E_LUNA_PLAN_INVALID"
    if operation["ordinal"] != 0 or operation["op"] != "apply-exact-patch":
        return "E_LUNA_FORBIDDEN_OPERATION"
    tool = operation["tool"]
    if not _valid_luna_tools(allowed_tools, scalar_tool=tool):
        return "E_LUNA_FORBIDDEN_OPERATION"

    args = operation["args"]
    if not _exact_fields(args, _LUNA_WORKER_PATCH_FIELDS):
        return "E_LUNA_PLAN_INVALID"
    path = args["path"]
    if not _valid_relative_probe_path(path):
        return "E_LUNA_PLAN_INVALID"
    preflight = args["preflight"]
    if (
        not _exact_fields(preflight, _LUNA_WORKER_PREFLIGHT_FIELDS)
        or preflight["kind"] != "exact-git-root"
        or _normalized_absolute_path(preflight["expectedRoot"]) != exact_root
    ):
        return "E_LUNA_PRECONDITION_FAILED"

    patch = args["patch"]
    patch_hash = args["patchSha256"]
    pre_hash = args["preImageSha256"]
    post_hash = args["postImageSha256"]
    if (
        not isinstance(patch, str)
        or not patch
        or "\x00" in patch
        or not isinstance(patch_hash, str)
        or not isinstance(pre_hash, str)
        or not isinstance(post_hash, str)
        or not _LUNA_SHA256.fullmatch(patch_hash)
        or not _LUNA_SHA256.fullmatch(pre_hash)
        or not _LUNA_SHA256.fullmatch(post_hash)
        or pre_hash == post_hash
        or hashlib.sha256(patch.encode("utf-8")).hexdigest() != patch_hash
    ):
        return "E_LUNA_PLAN_INVALID"

    target = _luna_existing_target(Path(exact_root), path, leaf_kind="file")
    if target is None:
        return "E_LUNA_PRECONDITION_FAILED"
    target_path, target_metadata = target
    observed_pre_hash = _luna_existing_file_sha256(target_path, target_metadata)
    if observed_pre_hash is None or observed_pre_hash != pre_hash:
        return "E_LUNA_PRECONDITION_FAILED"

    patch_lines = patch.splitlines()
    normalized_path = path.replace("\\", "/")
    update_header = f"*** Update File: {normalized_path}"
    if (
        len(patch_lines) < 4
        or patch_lines[0] != "*** Begin Patch"
        or patch_lines[-1] != "*** End Patch"
        or patch_lines.count(update_header) != 1
        or sum(line.startswith("*** Update File: ") for line in patch_lines) != 1
        or any(
            line.startswith(("*** Add File: ", "*** Delete File: ", "*** Move to: "))
            for line in patch_lines
        )
        or any(
            line.casefold().startswith(
                ("rename from ", "rename to ", "deleted file mode ", "new file mode ")
            )
            or line.strip() == "/dev/null"
            for line in patch_lines
        )
    ):
        return "E_LUNA_FORBIDDEN_OPERATION"
    return None


def validate_luna_execution_plan(
    plan: Any, *, observed_git_root: Any = None
) -> dict[str, Any]:
    """Validate one caller-authored Luna plan without launching it.

    The caller owns discovery of the actual Git root.  This function only
    checks the supplied observation against the exact, non-reparse plan root.
    Ordinary mounts at or above that selected root may define its volume;
    mounts below the root, links, reparse points and identity drift still refuse.
    """

    if not isinstance(plan, dict):
        return _luna_validation_result("E_LUNA_PLAN_INVALID")
    role = plan.get("role")
    required_fields = (
        _LUNA_SCOUT_PLAN_FIELDS
        if role == "mechanical-scout"
        else _LUNA_PLAN_COMMON_FIELDS
    )
    if not _valid_luna_plan_fields(plan, required_fields):
        return _luna_validation_result("E_LUNA_PLAN_INVALID")
    reasoning_effort = plan.get("reasoningEffort", "high")
    if (
        plan["version"] != "LunaExecutionContractV1"
        or not _valid_luna_identifier(plan["probeId"])
        or not isinstance(role, str)
        or role not in _MECHANICAL_ROLES
        or plan["decisionAuthority"] != "none"
        or plan["objectiveOracle"] != "caller-required"
        or reasoning_effort not in _LUNA_ALLOWED_REASONING_EFFORTS
        or not _valid_luna_tools(plan["allowedTools"])
        or not isinstance(plan["operations"], list)
        or not plan["operations"]
    ):
        return _luna_validation_result("E_LUNA_PLAN_INVALID")
    expected_root = _normalized_absolute_path(plan["exactRoot"])
    observed_root = _normalized_absolute_path(observed_git_root)
    if expected_root is None:
        return _luna_validation_result("E_LUNA_PLAN_INVALID")
    if (
        observed_root != expected_root
        or _luna_stable_ordinary_chain(
            _luna_absolute_chain(Path(expected_root)),
            leaf_kind="directory", selected_root=Path(expected_root),
        )
        is None
    ):
        return _luna_validation_result("E_LUNA_PRECONDITION_FAILED")

    task = plan["taskClass"]
    if (
        not isinstance(task, str)
        or task not in _MECHANICAL_TASK_CLASSES
        or _MECHANICAL_TASK_CLASSES[task][0] != role
    ):
        return _luna_validation_result("E_LUNA_PLAN_INVALID")
    if role == "mechanical-scout":
        if plan["expectedFactsVersion"] != "ScoutFactsV1":
            return _luna_validation_result("E_LUNA_PLAN_INVALID")
        for ordinal, operation in enumerate(plan["operations"]):
            stable_id = _validate_luna_operation(
                operation,
                ordinal,
                exact_root=Path(expected_root),
            )
            if stable_id is not None:
                return _luna_validation_result(stable_id)
    else:
        if len(plan["allowedTools"]) != 1 or len(plan["operations"]) != 1:
            return _luna_validation_result("E_LUNA_PLAN_INVALID")
        stable_id = _validate_luna_worker_operation(
            plan["operations"][0],
            exact_root=expected_root,
            allowed_tools=plan["allowedTools"],
        )
        if stable_id is not None:
            return _luna_validation_result(stable_id)
    return _luna_validation_result(None)


def _valid_scout_fact_value(operation: str, value: Any) -> bool:
    if operation == "path-kind":
        return value in {"missing", "file", "directory", "other"}
    if operation == "file-size":
        return isinstance(value, int) and not isinstance(value, bool) and value >= 0
    if operation == "sha256":
        return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{64}", value))
    if operation == "read-lines":
        return isinstance(value, list) and all(isinstance(line, str) for line in value)
    if operation == "list-directory":
        return (
            isinstance(value, list)
            and all(
                _exact_fields(item, frozenset({"name", "kind"}))
                and isinstance(item["name"], str)
                and item["name"]
                and item["kind"] in {"file", "directory", "other"}
                for item in value
            )
            and value
            == sorted(value, key=lambda item: (item["name"], item["kind"]))
        )
    return isinstance(value, bool)


def validate_scout_facts(
    plan: Any,
    facts: Any,
    *,
    observed_tools: Any,
    consumer_purpose: Any,
    observed_git_root: Any = None,
) -> dict[str, Any]:
    """Validate facts against one exact Luna plan and caller-owned tool trace."""

    if consumer_purpose != "facts-only":
        return _luna_validation_result("E_LUNA_AUTHORITY_VIOLATION")
    plan_result = validate_luna_execution_plan(
        plan, observed_git_root=observed_git_root
    )
    if not plan_result["valid"]:
        return plan_result
    if not _valid_luna_tools(observed_tools):
        return _luna_validation_result("E_LUNA_EXECUTION_ATTESTATION_UNAVAILABLE")
    if any(tool not in plan["allowedTools"] for tool in observed_tools):
        return _luna_validation_result("E_LUNA_TOOL_SCOPE_VIOLATION")
    if isinstance(facts, dict) and any(
        isinstance(field, str) and field.casefold() in _LUNA_AUTHORITY_FIELDS
        for field in facts
    ):
        return _luna_validation_result("E_LUNA_AUTHORITY_VIOLATION")
    if not _exact_fields(facts, _SCOUT_FACTS_FIELDS):
        return _luna_validation_result("E_LUNA_FACTS_INVALID")
    if (
        facts["version"] != "ScoutFactsV1"
        or facts["probeId"] != plan["probeId"]
        or facts["role"] != "mechanical-scout"
        or facts["observedTools"] != observed_tools
        or not isinstance(facts["facts"], list)
        or len(facts["facts"]) != len(plan["operations"])
    ):
        return _luna_validation_result("E_LUNA_FACTS_INVALID")
    for ordinal, (operation, fact) in enumerate(zip(plan["operations"], facts["facts"])):
        if not _exact_fields(fact, _SCOUT_FACT_FIELDS):
            return _luna_validation_result("E_LUNA_FACTS_INVALID")
        if fact["ordinal"] != ordinal or fact["op"] != operation["op"]:
            return _luna_validation_result("E_LUNA_FACTS_INVALID")
        if fact["execution"] == "ok":
            if fact["errorId"] is not None or not _valid_scout_fact_value(
                operation["op"], fact["value"]
            ):
                return _luna_validation_result("E_LUNA_FACTS_INVALID")
            if (
                operation["op"] == "read-lines"
                and len(fact["value"]) > operation["args"]["count"]
            ):
                return _luna_validation_result("E_LUNA_AUTHORITY_VIOLATION")
        elif (
            fact["execution"] != "error"
            or fact["value"] is not None
            or not isinstance(fact["errorId"], str)
            or not _LUNA_ERROR_ID.fullmatch(fact["errorId"])
        ):
            return _luna_validation_result("E_LUNA_FACTS_INVALID")
    return _luna_validation_result(None)
def is_executable_bearing(key: str, value: Any) -> bool:
    """True when a resolved key/value names an arbitrary executable a repo could supply."""
    return key == "reserveResolver" and isinstance(value, str) and value.startswith("wrapper:")


def reserve_resolver_trust(
    effective_value: Any,
    winning_rank: str,
    layered_values: list[tuple[str, Any]],
) -> str:
    """Classify the trust provenance of the effective `reserveResolver` value.

    Returns one of:
    - ``not-executable``: the value carries no arbitrary executable; no trust gate applies.
    - ``user-global``: executable-bearing and defined (or identically confirmed) at a
      user-global layer — honored without further confirmation.
    - ``project-UNCONFIRMED``: executable-bearing and supplied only by a project-local
      layer — MUST NOT be launched before explicit first-use user confirmation.
    """
    if not is_executable_bearing("reserveResolver", effective_value):
        return "not-executable"
    if winning_rank in USER_GLOBAL_RANKS or winning_rank == "defaults":
        return "user-global"
    for rank, value in layered_values:
        if rank in USER_GLOBAL_RANKS and value == effective_value:
            return "user-global"
    return "project-UNCONFIRMED"


def _load_normalizer(repo_root: Path):
    normalizer_path = repo_root / "scripts" / "normalize-agents-mode.py"
    spec = importlib.util.spec_from_file_location("_agents_mode_normalizer", normalizer_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {normalizer_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def strip_comment(value: str) -> str:
    return value.split(" #", 1)[0].strip()


def parse_provider_list(value: str) -> list[str]:
    value = strip_comment(value)
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]
    return [provider.strip() for provider in value.split(",") if provider.strip()]


def parse_agents_mode_text(text: str, scalar_decoder: Any) -> dict[str, Any]:
    result: dict[str, Any] = {}
    current_block: str | None = None
    current_profile: str | None = None

    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" ") and ":" in line:
            key, rest = line.split(":", 1)
            current_block = key.strip()
            current_profile = None
            if current_block == "externalPriorityProfiles":
                result[current_block] = {}
            elif current_block == "externalOpinionCounts":
                result[current_block] = {}
            else:
                result[current_block] = scalar_decoder(strip_comment(rest))
            continue

        if current_block == "externalPriorityProfiles":
            if line.startswith("  ") and not line.startswith("    ") and ":" in line:
                current_profile = line.split(":", 1)[0].strip()
                result[current_block][current_profile] = {}
                continue
            if line.startswith("    ") and current_profile and ":" in line:
                lane, rest = line.split(":", 1)
                result[current_block][current_profile][lane.strip()] = parse_provider_list(rest)
                continue

        if current_block == "externalOpinionCounts":
            if line.startswith("  ") and ":" in line:
                lane, rest = line.split(":", 1)
                value = strip_comment(rest)
                try:
                    result[current_block][lane.strip()] = int(value)
                except ValueError:
                    result[current_block][lane.strip()] = value

    return result


def canonical_defaults(repo_root: Path, provider: str, normalizer: Any) -> dict[str, Any]:
    template = repo_root / "shared" / "agents-mode.defaults.yaml"
    normalizer_provider = "codex" if provider == "codex" else "shared"
    content = normalizer.normalize_file(str(template), None, normalizer_provider)
    return parse_agents_mode_text(content, normalizer.decode_supported_yaml_scalar)


def _task_default_profile(role: dict[str, Any], task_class: str) -> str:
    return role.get("taskDefaultProfiles", {}).get(task_class, role["defaultProfile"])


def load_role_policy(repo_root: Path, *, source_bytes: bytes | None = None) -> tuple[dict[str, Any], Path]:
    path = repo_root / "shared" / "role-routing-policy.v1.json"
    if not _ordinary_file(path):
        raise ValueError(f"E_ROLE_POLICY_INVALID: policy input is not ordinary: {path}")
    def unique_properties(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError("E_ROLE_POLICY_INVALID: duplicate property")
        return result

    try:
        policy = json.loads((path.read_bytes() if source_bytes is None else source_bytes).decode("utf-8"),
                            object_pairs_hook=unique_properties)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"E_ROLE_POLICY_INVALID: cannot load {path}: {exc}") from exc
    if not isinstance(policy, dict) or policy.get("schemaVersion") != 1:
        raise ValueError("E_ROLE_POLICY_INVALID: schemaVersion must be 1")

    model_tiers = policy.get("modelTierOrder")
    efforts = policy.get("effortOrder")
    profiles = policy.get("profiles")
    task_classes = policy.get("taskClasses")
    roles = policy.get("roles")
    skill_only_roles = policy.get("skillOnlyRoles")
    eligibility = policy.get("taskRoleEligibility")
    realizations = policy.get("providerRealizations")
    final_authorizing_roles = policy.get("finalAuthorizingRoles")
    mechanical_execution_contract = policy.get("mechanicalExecutionContract")
    if not all(
        isinstance(value, dict)
        for value in (
            profiles,
            task_classes,
            roles,
            skill_only_roles,
            eligibility,
            realizations,
        )
    ):
        raise ValueError("E_ROLE_POLICY_INVALID: policy maps are required")
    if not isinstance(model_tiers, list) or len(model_tiers) != len(set(model_tiers)):
        raise ValueError("E_ROLE_POLICY_INVALID: modelTierOrder must be unique")
    if not isinstance(efforts, list) or len(efforts) != len(set(efforts)):
        raise ValueError("E_ROLE_POLICY_INVALID: effortOrder must be unique")
    if (
        not isinstance(final_authorizing_roles, list)
        or not final_authorizing_roles
        or len(final_authorizing_roles) != len(set(final_authorizing_roles))
    ):
        raise ValueError("E_ROLE_POLICY_INVALID: finalAuthorizingRoles must be unique")
    if mechanical_execution_contract != _MECHANICAL_EXECUTION_CONTRACT_V1:
        raise ValueError("E_ROLE_POLICY_INVALID: mechanical execution contract")

    upgrades = policy.get("codexModelUpgrades", {})
    if not isinstance(upgrades, dict) or any(
        not isinstance(new, str) or not new.startswith("gpt-") or not old.startswith("gpt-")
        or old == new or old.rsplit("-", 1)[-1] != new.rsplit("-", 1)[-1]
        for old, new in upgrades.items()
    ):
        raise ValueError("E_ROLE_POLICY_INVALID: Codex model upgrades must stay within a family")

    model_index = {value: index for index, value in enumerate(model_tiers)}
    effort_index = {value: index for index, value in enumerate(efforts)}
    for name, profile in profiles.items():
        if not isinstance(profile, dict):
            raise ValueError(f"E_ROLE_POLICY_INVALID: profile {name} is not an object")
        if profile.get("modelTier") not in model_index:
            raise ValueError(f"E_ROLE_POLICY_INVALID: profile {name} model tier")
        if profile.get("effort") not in effort_index:
            raise ValueError(f"E_ROLE_POLICY_INVALID: profile {name} effort")
        if not isinstance(profile.get("codexModel"), str):
            raise ValueError(f"E_ROLE_POLICY_INVALID: profile {name} Codex model")
        if name != "luna-high" and (
            not isinstance(profile.get("useCriteria"), str)
            or not profile["useCriteria"].strip()
        ):
            raise ValueError(f"E_ROLE_POLICY_INVALID: profile {name} use criteria")

    if set(roles).intersection(skill_only_roles):
        raise ValueError("E_ROLE_POLICY_INVALID: native and skill-only roles overlap")
    role_catalog = {**roles, **skill_only_roles}
    native_review_roles = []
    for role_name, role in role_catalog.items():
        if not isinstance(role, dict):
            raise ValueError(f"E_ROLE_POLICY_INVALID: role {role_name} is not an object")
        if "nativeReviewEligible" in role:
            if role_name not in roles or role["nativeReviewEligible"] is not True:
                raise ValueError("E_ROLE_POLICY_INVALID: native review role metadata")
            native_review_roles.append(role_name)
        allowed = role.get("allowedProfiles")
        default = role.get("defaultProfile")
        if not isinstance(allowed, list) or not allowed or default not in allowed:
            raise ValueError(f"E_ROLE_POLICY_INVALID: role {role_name} corridor")
        if any(profile not in profiles for profile in allowed):
            raise ValueError(f"E_ROLE_POLICY_INVALID: role {role_name} profile")
        previous = role.get("previousFactoryProfile")
        if previous is not None and previous not in profiles:
            raise ValueError(f"E_ROLE_POLICY_INVALID: role {role_name} previous factory profile")
        overrides = role.get("taskDefaultProfiles", {})
        if not isinstance(overrides, dict) or any(
            task not in task_classes or role_name not in eligibility.get(task, ())
            or profile not in allowed or profile not in task_classes[task].get("admissibleProfiles", ())
            for task, profile in overrides.items()
        ):
            raise ValueError(f"E_ROLE_POLICY_INVALID: role {role_name} task default")
    if any(role_name not in role_catalog for role_name in final_authorizing_roles):
        raise ValueError("E_ROLE_POLICY_INVALID: finalAuthorizingRoles role")
    if native_review_roles:
        design_roles = eligibility.get("critical-design")
        if (
            "review" not in task_classes
            or not isinstance(design_roles, list)
            or any(role not in design_roles or role in final_authorizing_roles
                   for role in native_review_roles)
        ):
            raise ValueError("E_ROLE_POLICY_INVALID: native review requires an existing domain role")

    for task_name, task in task_classes.items():
        if not isinstance(task, dict):
            raise ValueError(f"E_ROLE_POLICY_INVALID: task {task_name} is not an object")
        required_model = task.get("requiredModelTier")
        required_effort = task.get("requiredEffort")
        if required_model not in model_index or required_effort not in effort_index:
            raise ValueError(f"E_ROLE_POLICY_INVALID: task {task_name} floor")
        admissible_profiles = task.get("admissibleProfiles")
        if task_name in _MECHANICAL_TASK_CLASSES:
            required_role, required_mutation = _MECHANICAL_TASK_CLASSES[task_name]
            if (
                admissible_profiles is not None
                or task.get("mutationClass") != required_mutation
                or eligibility.get(task_name) != [required_role]
            ):
                raise ValueError(f"E_ROLE_POLICY_INVALID: task {task_name} mechanical corridor")
        elif (
            not isinstance(admissible_profiles, list)
            or not admissible_profiles
            or len(admissible_profiles) != len(set(admissible_profiles))
            or any(profile not in profiles for profile in admissible_profiles)
        ):
            raise ValueError(f"E_ROLE_POLICY_INVALID: task {task_name} admissible profiles")
        eligible_roles = eligibility.get(task_name)
        if not isinstance(eligible_roles, list) or not eligible_roles:
            raise ValueError(f"E_ROLE_POLICY_INVALID: task {task_name} eligibility")
        if task_name == "review" and native_review_roles:
            if (task.get("mutationClass") != "read-only"
                    or any(role in eligible_roles for role in native_review_roles)):
                raise ValueError("E_ROLE_POLICY_INVALID: native review must be read-only and native-only")
            # Validate the same profile contract without changing the common
            # eligibility map consumed by external dispatch.
            eligible_roles = [*eligible_roles, *native_review_roles]
        for role_name in eligible_roles:
            if role_name not in role_catalog:
                raise ValueError(
                    f"E_ROLE_POLICY_INVALID: task {task_name} unknown role {role_name}"
                )
            default_profile = _task_default_profile(role_catalog[role_name], task_name)
            profile = profiles[default_profile]
            if task_name in _MECHANICAL_TASK_CLASSES and (
                model_index[profile["modelTier"]] < model_index[required_model]
                or effort_index[profile["effort"]] < effort_index[required_effort]
            ):
                raise ValueError(
                    f"E_ROLE_POLICY_INVALID: task {task_name} role {role_name} default"
                )
            if task_name not in _MECHANICAL_TASK_CLASSES and (
                default_profile not in admissible_profiles
                or not set(role_catalog[role_name]["allowedProfiles"])
                & set(admissible_profiles)
            ):
                raise ValueError(
                    f"E_ROLE_POLICY_INVALID: task {task_name} role {role_name} default"
                )

    if set(eligibility) != set(task_classes):
        raise ValueError("E_ROLE_POLICY_INVALID: task eligibility keys drifted")
    for provider in EXTERNAL_DISPATCH_PROVIDERS:
        realization = realizations.get(provider)
        if not isinstance(realization, dict):
            raise ValueError(f"E_ROLE_POLICY_INVALID: {provider} realization")
        disposition = realization.get("executionDisposition")
        if isinstance(disposition, str):
            realization["executionDisposition"] = (
                _LEGACY_EXTERNAL_EXECUTION_DISPOSITIONS.get(
                    disposition, disposition
                )
            )
        allowed = realization.get("allowedTaskClasses")
        advisory = realization.get("advisoryTaskClasses", [])
        mutation_policy = realization.get("requiredMutationClass")
        mutation_classes = (
            [mutation_policy]
            if isinstance(mutation_policy, str)
            else mutation_policy
        )
        if (
            not isinstance(allowed, list)
            or len(allowed) != len(set(allowed))
            or any(task not in task_classes for task in allowed)
            or not isinstance(mutation_classes, list)
            or not mutation_classes
            or any(
                not isinstance(mutation, str) or mutation not in _TASK_SANDBOX
                for mutation in mutation_classes
            )
            or len(mutation_classes) != len(set(mutation_classes))
            or realization.get("independentVerification") is not True
            or not isinstance(realization.get("executionDisposition"), str)
            or realization.get("executionDisposition")
            not in _EXTERNAL_EXECUTION_DISPOSITIONS
            or realization.get("availability") not in _EXTERNAL_AVAILABILITIES
            or (
                realization["executionDisposition"],
                realization["availability"],
            )
            not in _EXTERNAL_DISPOSITION_AVAILABILITY_PAIRS
            or not isinstance(realization.get("effortMappingLoss"), str)
            or not realization["effortMappingLoss"]
        ):
            raise ValueError(f"E_ROLE_POLICY_INVALID: {provider} realization shape")
        if (
            not isinstance(advisory, list)
            or any(not isinstance(task, str) for task in advisory)
            or len(advisory) != len(set(advisory))
            or any(task not in allowed for task in advisory)
            or any(
                task_classes[task].get("mutationClass") != "read-only"
                for task in advisory
            )
        ):
            raise ValueError(
                f"E_ROLE_POLICY_INVALID: {provider} advisory task classes"
            )
    # Preserve the more specific mechanical and advisory diagnostics above.
    for task_name, task in task_classes.items():
        mutation = task.get("mutationClass")
        if not isinstance(mutation, str) or mutation not in _TASK_SANDBOX:
            raise ValueError(f"E_ROLE_POLICY_INVALID: task {task_name} mutation class")
    return policy, path


def _role_dispatch_decision(
    *,
    status: str,
    stable_id: str | None,
    task_class: str,
    role: str,
    requested_profile: str | None,
    requested_model: str | None,
    requested_effort: str | None,
    sandbox: str | None,
    execution_contract: dict[str, Any] | None = None,
) -> dict[str, Any]:
    decision = {
        "schemaVersion": 1,
        "status": status,
        "stableId": stable_id,
        "taskClass": task_class,
        "role": role,
        "requestedProfile": requested_profile,
        "requestedModel": requested_model,
        "requestedEffort": requested_effort,
        "sandbox": sandbox,
        "fallback": "none",
    }
    if execution_contract is not None:
        decision["executionContract"] = copy.deepcopy(execution_contract)
    return decision


def _role_dispatch_invalid(
    task_class: Any, role: Any, _cause: str, *, stage: str = "request", reason: str = "invalid"
) -> dict[str, Any]:
    safe_task = task_class if isinstance(task_class, str) else ""
    safe_role = role if isinstance(role, str) else ""
    result = _role_dispatch_decision(
        status="denied",
        stable_id="E_ROLE_POLICY_INVALID",
        task_class=safe_task[:128],
        role=safe_role[:128],
        requested_profile=None,
        requested_model=None,
        requested_effort=None,
        sandbox=None,
    )
    result["configurationDiagnostic"] = {"stage": stage, "reason": reason}
    return result


class NativeRoleContractError(ValueError):
    """Closed owner-produced diagnostics; no configuration text is reflected."""

    def __init__(self, stage: str, reason: str):
        super().__init__("native role contract conflict")
        self.stage, self.reason = stage, reason


def validate_native_role_configuration(
    payload: bytes, role: str, record: dict[str, Any], manifest_version: int,
) -> dict[str, Any]:
    """Validate the owned profession without claiming native settings validation."""
    digest = hashlib.sha256(payload).hexdigest()
    if manifest_version == 1 and digest != record.get("sha256"):
        raise NativeRoleContractError("manifest/version", "owned-contract-version-required")
    try:
        parsed = tomllib.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        raise NativeRoleContractError("runtime-TOML", "invalid-TOML") from None
    if parsed.get("name") != role:
        raise NativeRoleContractError("owned-profession-contract", "logical-name-mismatch")
    if type(parsed.get("description")) is not str or not parsed["description"].strip():
        raise NativeRoleContractError("owned-profession-contract", "description-required")
    instructions = parsed.get("developer_instructions")
    if type(instructions) is not str or not instructions:
        raise NativeRoleContractError("owned-profession-contract", "instructions-required")
    if manifest_version == 2 and (
        record.get("developerInstructionsSha256")
        != hashlib.sha256(instructions.encode("utf-8")).hexdigest()
    ):
        raise NativeRoleContractError("owned-profession-contract", "instructions-mismatch")
    for key in ("model", "model_reasoning_effort"):
        if key in parsed and (type(parsed[key]) is not str or not parsed[key]):
            raise NativeRoleContractError("runtime-TOML", "invalid-control")
    return parsed


def _native_snapshot(path: Path) -> tuple[bytes, tuple[Path, tuple[int, ...], str]]:
    if not _ordinary_file(path):
        raise NativeRoleContractError("selected-root", "ordinary-file-required")
    def identity():
        value = path.stat(follow_symlinks=False)
        return (value.st_dev, value.st_ino, value.st_mode, value.st_size,
                value.st_mtime_ns, value.st_ctime_ns)
    before = identity()
    payload = path.read_bytes()
    if identity() != before or not _ordinary_file(path):
        raise NativeRoleContractError("snapshot-drift", "input-changed")
    return payload, (path, before, hashlib.sha256(payload).hexdigest())


def _package_association(path: Path):
    value = path.lstat()
    linked = stat.S_ISLNK(value.st_mode) or bool(getattr(value, "st_file_attributes", 0) & 0x400)
    if linked and not (stat.S_ISLNK(value.st_mode) or getattr(value, "st_reparse_tag", None) in {
        getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C),
        getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003),
    }):
        raise ValueError("unsupported selected companion link")
    return (value.st_dev, value.st_ino, value.st_mode,
            getattr(value, "st_file_attributes", 0), os.readlink(path) if linked else None)


class _SelectedCodePackage:
    """Retain the selected script namespace and its physical package once."""

    def __init__(self, script: Path):
        self.script = script
        self.physical = script.resolve(strict=True)
        paths = (script, *reversed(script.parents), self.physical, *reversed(self.physical.parents))
        self.associations = tuple((path, _package_association(path)) for path in paths)
        self.snapshot = _native_snapshot(self.physical)[1]
        self.assert_current()

    def assert_current(self):
        if (any(_package_association(path) != identity for path, identity in self.associations)
            or self.script.resolve(strict=True) != self.physical
            or _native_snapshot(self.physical)[1] != self.snapshot):
            raise ValueError("selected code package changed")


class _NativeRoleSelection(dict):
    """One transient selection owns its last-check binding, never a global store."""

    def __init__(self, values, snapshots=(), authority=None, carrier=None, launch_package=None, *,
                 launch_snapshot=None, eligible_pairs=(), unobserved_preference=None,
                 profession_current=None, routing_policy=None):
        super().__init__(copy.deepcopy(values))
        self._discovered = values
        self.snapshots, self.authority, self.carrier = tuple(snapshots), authority, carrier
        self.profession_current = profession_current
        self.launch_package = launch_package
        self.launch_snapshot = launch_snapshot
        self.eligible_pairs = frozenset(eligible_pairs)
        self.unobserved_preference = unobserved_preference
        self._routing_policy = routing_policy

    def _dispatch_values(self, *, task_snapshot=None):
        """Reject edits to the public description and resolve from the original discovery."""
        self.assert_current(task_snapshot=task_snapshot)
        if self != self._discovered:
            raise NativeRoleContractError("caller-scope", "task-binding-changed")
        return self._discovered

    def caller_constraint_error(self, scope, selected):
        """Explicit caller limits can only narrow an already admitted choice."""
        if any(type(scope[key]) is not bool for key in ("readOnly", "write") if key in scope):
            return "invalid-mutation-limit"
        if scope.get("readOnly") and scope.get("write"):
            return "contradictory-mutation-limits"
        policy = self._routing_policy
        if policy is None:
            return "task-binding-changed"
        mutation = policy["taskClasses"][self._discovered["taskClass"]]["mutationClass"]
        profile = policy["profiles"][selected["profile"]]
        if mutation != self._discovered["mutationClass"] or profile["modelTier"] != selected["modelTier"]:
            return "task-binding-changed"
        if (scope.get("readOnly") or scope.get("write") is False) and mutation != "read-only":
            return "read-only-scope"
        if "routingConstraints" not in scope:
            return None
        limits = scope["routingConstraints"]
        if not isinstance(limits, dict) or not limits or limits.keys() - {"requiredModelTier", "requiredEffort"}:
            return "invalid-routing-constraints"
        for key, actual, order, reason in (
            ("requiredModelTier", profile["modelTier"], policy["modelTierOrder"], "model-tier-below-floor"),
            ("requiredEffort", selected["effort"], policy["effortOrder"], "effort-below-floor"),
        ):
            if key in limits:
                floor = limits[key]
                if not isinstance(floor, str) or floor not in order:
                    return "invalid-routing-constraints"
                if order.index(actual) < order.index(floor):
                    return reason
        return None

    def assert_current(self, *, task_snapshot=None):
        try:
            if self.launch_package is not None:
                self.launch_package.assert_current()
            if self.authority is not None:
                self.authority.assert_current()
            if self.profession_current is not None:
                self.profession_current()
            snapshots = self.snapshots if task_snapshot is None else (*self.snapshots, task_snapshot)
            for path, identity, digest in snapshots:
                payload, observed = _native_snapshot(path)
                if observed[1:] != (identity, digest):
                    raise NativeRoleContractError("snapshot-drift", "input-changed")
            if self.profession_current is not None:
                self.profession_current()
            if self.authority is not None:
                self.authority.assert_current()
        except (OSError, ValueError):
            raise NativeRoleContractError("snapshot-drift", "input-changed") from None


def _valid_role_dispatch_request(task_class: Any, role_name: Any) -> bool:
    return (
        isinstance(task_class, str)
        and bool(task_class)
        and len(task_class) <= 128
        and isinstance(role_name, str)
        and bool(role_name)
        and len(role_name) <= 128
    )


def _load_role_dispatch_contract(
    repo_root: Path,
    task_class: Any,
    role_name: Any,
    *,
    manifest_path: Path | None = None,
    role_root: Path | None = None,
    linked_authority: Any | None = None,
    policy_capture: Any | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if not _valid_role_dispatch_request(task_class, role_name):
        return None, _role_dispatch_invalid(task_class, role_name, "request")
    stage = "policy"
    try:
        if policy_capture is None:
            policy_bytes, policy_snapshot = _native_snapshot(repo_root / "shared/role-routing-policy.v1.json")
            policy, policy_path = load_role_policy(repo_root, source_bytes=policy_bytes)
        else:
            policy, policy_path, policy_bytes, policy_snapshot = policy_capture
        tasks = policy["taskClasses"]
        roles = policy["roles"]
        eligibility = policy["taskRoleEligibility"]
        native_domain_review = (
            task_class == "review"
            and role_name in roles
            and roles[role_name].get("nativeReviewEligible") is True
        )
        if (
            task_class not in tasks
            or role_name not in roles
            or (role_name not in eligibility.get(task_class, ()) and not native_domain_review)
        ):
            return None, _role_dispatch_decision(
                status="denied",
                stable_id="E_ROLE_CORRIDOR_DENIED",
                task_class=task_class,
                role=role_name,
                requested_profile=None,
                requested_model=None,
                requested_effort=None,
                sandbox=None,
            )
        profile_name = _task_default_profile(roles[role_name], task_class)
        profile = policy["profiles"][profile_name]
        model_index = {
            value: index for index, value in enumerate(policy["modelTierOrder"])
        }
        effort_index = {
            value: index for index, value in enumerate(policy["effortOrder"])
        }
        task = tasks[task_class]
        if task_class in _MECHANICAL_TASK_CLASSES and (
            model_index[profile["modelTier"]]
            < model_index[task["requiredModelTier"]]
            or effort_index[profile["effort"]]
            < effort_index[task["requiredEffort"]]
        ):
            return None, _role_dispatch_decision(
                status="denied",
                stable_id="E_ROLE_CORRIDOR_DENIED",
                task_class=task_class,
                role=role_name,
                requested_profile=profile_name,
                requested_model=profile["codexModel"],
                requested_effort=profile["effort"],
                sandbox=None,
            )

        stage = "selected-root"
        manifest_path = manifest_path or (
            repo_root / "src.codex" / "agents" / "orchestrarium-role-manifest.json"
        )
        role_root = role_root or manifest_path.parent
        if linked_authority is not None:
            linked_authority.assert_current()
        if (
            not _ordinary_directory(role_root)
            or not _ordinary_file(manifest_path)
        ):
            raise ValueError("manifest or role root type")
        stage = "manifest/version"
        manifest_bytes, manifest_snapshot = _native_snapshot(manifest_path)
        manifest = json.loads(manifest_bytes.decode("utf-8"))
        if (
            not isinstance(manifest, dict)
            or type(manifest.get("schemaVersion")) is not int
            or manifest.get("schemaVersion") not in (1, 2)
            or set(manifest) != {
                "schemaVersion",
                "packRevision",
                "policySha256",
                "roles",
            }
            or manifest.get("policySha256") != hashlib.sha256(policy_bytes).hexdigest()
            or not isinstance(manifest.get("roles"), dict)
        ):
            raise ValueError("manifest")
        record = manifest["roles"].get(role_name)
        fields = {"relativePath", "sha256"} | (
            {"developerInstructionsSha256"} if manifest["schemaVersion"] == 2 else set()
        )
        if not isinstance(record, dict) or set(record) != fields:
            raise ValueError("role record")
        if any(type(record[key]) is not str or re.fullmatch(r"[0-9a-f]{64}", record[key]) is None
               for key in fields - {"relativePath"}):
            raise ValueError("role binding")
        if record["relativePath"] != f"{role_name}.toml":
            raise ValueError("role path")
        role_path = (
            linked_authority.ordinary_file(Path(record["relativePath"]))
            if linked_authority is not None
            else role_root / record["relativePath"]
        )
        if not _ordinary_file(role_path):
            raise ValueError("role type")
        stage = "runtime-TOML"
        role_bytes, role_snapshot = _native_snapshot(role_path)
        if linked_authority is not None:
            linked_authority.assert_current()
        role_toml = validate_native_role_configuration(role_bytes, role_name, record, manifest["schemaVersion"])
        sandbox = role_toml.get("sandbox_mode")
        expected_sandbox = _TASK_SANDBOX[task["mutationClass"]]
        profile_matches = (
            "model" not in role_toml and "model_reasoning_effort" not in role_toml
            if role_name == "default"
            else role_toml.get("model") == profile["codexModel"]
            and role_toml.get("model_reasoning_effort") == profile["effort"]
        )
        if role_name in _MECHANICAL_ROLES and not profile_matches:
            raise NativeRoleContractError("configured-profile-policy", "mechanical-profile-conflict")
        if manifest["schemaVersion"] == 1 and (not profile_matches or sandbox != expected_sandbox):
            raise ValueError("role TOML contract")
        snapshots = (policy_snapshot, manifest_snapshot, role_snapshot)
        selection = _NativeRoleSelection({}, snapshots, linked_authority)
        selection.assert_current()
        return {
            "taskClass": task_class,
            "role": role_name,
            "profile": profile_name,
            "model": profile["codexModel"],
            "effort": profile["effort"],
            "sandbox": expected_sandbox,
            "roleSha256": record["sha256"],
            "policySha256": manifest["policySha256"],
            "executionContract": (
                policy["mechanicalExecutionContract"]
                if role_name in _MECHANICAL_ROLES
                else None
            ),
            "policy": policy,
            "task": task,
            "roleConfig": roles[role_name],
            "developerInstructions": str(role_toml.get("developer_instructions", "")),
            "configuredModel": role_toml.get("model"),
            "configuredEffort": role_toml.get("model_reasoning_effort"),
            "roleRoot": role_root,
            "manifest": manifest,
            "snapshots": snapshots,
            "configurationProvenance": {
                "factorySha256": record["sha256"],
                "runtimeSha256": hashlib.sha256(role_bytes).hexdigest(),
                "classification": "stock" if hashlib.sha256(role_bytes).hexdigest() == record["sha256"] else "configured",
                "manifestVersion": manifest["schemaVersion"],
                "hostValidation": "not-observed",
                "sandboxEnforcement": "parent-owned; not-observed",
            },
        }, None
    except (KeyError, OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError, tomllib.TOMLDecodeError) as exc:
        return None, _role_dispatch_invalid(
            task_class, role_name, "invalid", stage=exc.stage if isinstance(exc, NativeRoleContractError) else stage,
            reason=exc.reason if isinstance(exc, NativeRoleContractError) else "invalid",
        )


# These values record the caller's reason; they never authorize a launch.
_PREFERENCE_DEVIATION_CHOICES = (
    ("task-fit", "This pair better matches the task's complexity and required depth."),
    ("independent-review", "This pair provides a different model for an independent review."),
    ("user-preference", "The user explicitly prefers this otherwise admissible pair."),
)


def _preference_deviation_choices() -> list[dict[str, str]]:
    return [{"id": choice_id, "value": value} for choice_id, value in _PREFERENCE_DEVIATION_CHOICES]


_ORDINARY_NATIVE_FAILURE_POLICY = {
    "hostRejection": "E_ORDINARY_NATIVE_SELECTION_REJECTED",
    "executionDrift": "E_ORDINARY_NATIVE_EXECUTION_DRIFT",
    "missingActualMetadata": "unspecified by runtime",
}


def _ordinary_native_denied(task_class: Any, role: Any, stable_id: str, *, diagnostic=None) -> dict[str, Any]:
    result = {
        "schemaVersion": 1,
        "status": "denied",
        "stableId": stable_id,
        "taskClass": task_class if isinstance(task_class, str) else "",
        "role": role if isinstance(role, str) else "",
        "fallback": "none",
    }
    if diagnostic is not None:
        result["configurationDiagnostic"] = copy.deepcopy(diagnostic)
    return result


def _bind_profession_skill_directories(skills_root: Path, role: str):
    """Witness the selected root mapping and its ordinary, exact profession child."""
    profession_dir = skills_root / role

    def witness():
        logical_root = _package_association(skills_root)
        if not _ordinary_directory(profession_dir):
            raise ValueError("selected profession directory is not ordinary")
        try:
            physical_root = skills_root.resolve(strict=True)
            physical_profession = profession_dir.resolve(strict=True)
        except RuntimeError:
            raise ValueError("selected profession directory cannot be resolved") from None
        if (not _ordinary_directory(physical_root)
                or not _same_path(physical_profession.parent, physical_root)
                or os.path.normcase(physical_profession.name) != os.path.normcase(role)):
            raise ValueError("selected profession directory is not in the selected skills root")
        return (logical_root, physical_root, _package_association(physical_root),
                physical_profession, _package_association(profession_dir))

    selected = witness()

    def assert_current():
        if witness() != selected:
            raise NativeRoleContractError("snapshot-drift", "input-changed")

    return assert_current


def _profession_skill_metadata(
    skills_root: Path, role: str, instructions: str, *, required: bool,
):
    # Use the canonical installed skill name grammar, not installer receipt ownership rules.
    if required and (not isinstance(role, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", role) is None):
        raise NativeRoleContractError("profession-skill", "invalid-skill-name")
    skill_path = skills_root / role / "SKILL.md"
    snapshot = None
    profession_current = None
    digest = None
    if required:
        try:
            profession_current = _bind_profession_skill_directories(skills_root, role)
            present = _ordinary_file(skill_path)
            if present:
                _, snapshot = _native_snapshot(skill_path)
                profession_current()
                digest = snapshot[2]
        except NativeRoleContractError:
            raise
        except (OSError, ValueError):
            raise NativeRoleContractError("profession-skill", "selected-skill-unavailable") from None
    else:
        present = _ordinary_file(skill_path)
        if present:
            try:
                _, snapshot = _native_snapshot(skill_path)
                digest = snapshot[2]
            except OSError:
                raise NativeRoleContractError("profession-skill", "selected-skill-unavailable") from None
    return {
        "skill": f"${role}" if present else None,
        "skillSha256": digest,
        "instructions": instructions,
        "instructionsSha256": hashlib.sha256(instructions.encode("utf-8")).hexdigest(),
    }, snapshot, profession_current


def _catalog_record(record, *keys):
    for key in keys:
        record = record.get(key) if isinstance(record, dict) else None
    return record


def _catalog_number(value):
    return type(value) in (int, float) and 0 <= value < 1e300


def _advisory_model_catalog(policy, provider, options):
    reference = _catalog_record(policy, "modelReference")
    snapshot = _catalog_record(reference, "benchmarkSnapshot")
    baseline = _catalog_record(snapshot, "costBaseline")
    basis = None
    baseline_cost = None
    if (
        isinstance(baseline, dict)
        and baseline.keys() == {"provider", "model", "effort"}
        and baseline["provider"] == provider
        and all(isinstance(v, str) and v and v == v.strip() for v in baseline.values())
    ):
        baseline_cost = _catalog_record(snapshot, "models", baseline["provider"], baseline["model"],
                                        "efforts", baseline["effort"], "costUsdPerTask")
        provenance = {k: snapshot.get(k) for k in ("publisher", "methodology", "observedDate")}
        if (_catalog_number(baseline_cost) and baseline_cost > 0
                and all(isinstance(v, str) and v.strip() for v in provenance.values())):
            basis = {**provenance, "costUnit": "baseline-task", "baseline": baseline}
            if snapshot.get("billingMode") == "api-benchmark":
                basis["billingMode"] = "api-benchmark"
            measures = snapshot.get("taskMeasures")
            if isinstance(measures, dict) and all(
                k and isinstance(v, str) and v.strip() for k, v in measures.items()
            ):
                basis["taskMeasures"] = measures
    by_model = {}
    for option in options:
        model, profile, effort = option["model"], option["profile"], option["effort"]
        if model not in by_model:
            row = by_model[model] = {"model": model}
            for key in ("strength", "tradeoff"):
                value = _catalog_record(reference, "models", provider, model, key)
                if isinstance(value, str) and value.strip():
                    row[key] = value
        row = by_model[model]
        if basis is None:
            continue
        source = _catalog_record(snapshot, "models", provider, model, "sourceUrl")
        point = _catalog_record(snapshot, "models", provider, model, "efforts", effort)
        if not isinstance(point, dict) or not isinstance(source, str) or not source.startswith("https://"):
            continue
        score = point.get("score", point.get("intelligenceIndex"))
        cost, minutes = point.get("costUsdPerTask"), point.get("minutesPerTask")
        if not all(_catalog_number(v) for v in (score, cost, minutes)):
            continue
        units = cost / baseline_cost
        if not _catalog_number(units):
            continue
        row["benchmarkSourceUrl"] = source
        entry = row.setdefault("benchmarkByProfile", {})[profile] = {
            "score": score, "costUnits": round(units, 4), "minutes": minutes,
        }
        scores = point.get("taskScores")
        if isinstance(scores, dict):
            valid_scores = {k: v for k, v in scores.items()
                            if k in basis.get("taskMeasures", {}) and _catalog_number(v)}
            if valid_scores:
                entry["taskScores"] = valid_scores
    return list(by_model.values()), basis if any("benchmarkByProfile" in row for row in by_model.values()) else None


def _advisory_task_fit(policy, task_class, role, description):
    hints = _catalog_record(policy, "modelReference", "benchmarkSnapshot", "taskFitHints")
    if not isinstance(hints, list):
        return []
    provenance = description["configurationProvenance"]
    results = []
    for hint in hints:
        if (not isinstance(hint, dict) or hint.get("taskClass") != task_class
                or not isinstance(hint.get("roles"), list) or role not in hint["roles"]
                or not all(isinstance(hint.get(k), str) and hint[k].strip()
                           for k in ("when", "profile", "model", "effort", "metric"))):
            continue
        profile, model, metric = (hint[k] for k in ("profile", "model", "metric"))
        result = {"when": hint["when"], "status": "not-supported",
                  "reason": "exact-profile-evidence-missing"}
        option = next((entry for entry in description["options"]
                       if entry["profile"] == profile and entry["model"] == model
                       and entry["effort"] == hint["effort"]), None)
        scores = _catalog_record(
            next((row for row in description["modelCatalog"] if row["model"] == model), {}),
            "benchmarkByProfile", profile, "taskScores",
        )
        if (provenance["selectedControlSource"] == "role-configuration"
                or description.get("unobservedPreference")
                or description["defaultConfigurationError"]
                or description["carrierConfigurationError"]
                or provenance["genericProfileCompatibility"].get(profile) != "compatible"):
            result["reason"] = "current-controls-preserved"
        elif option is not None and option["hostCapability"] == "reported" and _catalog_number(
            scores.get(metric) if isinstance(scores, dict) else None
        ):
            result = {"when": hint["when"], "status": "advisory", "profile": profile,
                      "model": model, "effort": option["effort"], "metric": metric}
        results.append(result)
    return results


def _host_report_values(values: object) -> bool:
    return (isinstance(values, list)
            and all(isinstance(value, str) and bool(value.strip()) for value in values)
            and len(values) == len(set(values)))


def _merge_codex_model_page(
    result: object, report: dict[str, list[str]], seen: set[str], *, require_visibility: bool = False,
) -> str | None:
    if (not isinstance(result, dict) or not isinstance(result.get("data"), list)
            or "nextCursor" not in result):
        raise ValueError("invalid model/list result")
    cursor = result["nextCursor"]
    if cursor is not None:
        if not isinstance(cursor, str) or not cursor.strip() or cursor in seen:
            raise ValueError("invalid model/list continuation cursor")
        seen.add(cursor)
    for item in result["data"]:
        if not isinstance(item, dict):
            raise ValueError("invalid model/list row")
        # Reduced page imports can omit the flag; typed captures must prove visibility.
        if (require_visibility or "hidden" in item) and item.get("hidden") is not False:
            raise ValueError("invalid model/list picker visibility")
        model, options = item.get("model"), item.get("supportedReasoningEfforts")
        if (not isinstance(model, str) or not model.strip() or model in report
                or not isinstance(options, list) or any(not isinstance(option, dict) for option in options)):
            raise ValueError("invalid model/list row")
        efforts = [option.get("reasoningEffort") for option in options]
        if not _host_report_values(efforts):
            raise ValueError("invalid model/list efforts")
        report[model] = efforts
    return cursor


def capture_codex_model_list(
    request: Callable[[str, dict[str, Any]], Any], *, max_pages: int, model_provider: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Build --host-model-list-json input from one authorized, initialized client.

    The caller binds request to ModelListResponse, owns profile, deadline and
    query budget, and must discard the capture if the selected route changes.
    No client startup, cache conversion, model selection or launch authority.
    """
    if type(max_pages) is not int or max_pages < 1 or (
        model_provider is not None and (not isinstance(model_provider, str) or not model_provider.strip())
    ):
        raise ValueError("invalid model/list request")
    pages = []
    report: dict[str, list[str]] = {}
    seen: set[str] = set()
    cursor = None
    for _ in range(max_pages):
        params: dict[str, Any] = {"includeHidden": False}
        if model_provider is not None:
            params["modelProvider"] = model_provider
        if cursor is not None:
            params["cursor"] = cursor
        try:
            response = request("model/list", params)
            # The SDK defaults an absent nextCursor to None. Preserve absence.
            result = response.model_dump(mode="json", by_alias=True, exclude_unset=True)
        except Exception:
            raise ValueError("model/list request or typed response failed") from None
        next_cursor = _merge_codex_model_page(result, report, seen, require_visibility=True)
        pages.append({"requestCursor": cursor, "result": result})
        if next_cursor is None:
            return {"pages": pages}
        cursor = next_cursor
    raise ValueError("incomplete model/list pages")


def _read_codex_model_list(path: Path, *, source_bytes: bytes | None = None) -> dict[str, list[str]]:
    """Preserve exact pairs from the selected host's first-to-terminal page chain."""
    def unique_properties(items):
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError("duplicate model/list property")
        return obj

    if source_bytes is not None:
        raw = source_bytes.decode("utf-8")
    else:
        raw = sys.stdin.read() if path == Path("-") else path.read_text(encoding="utf-8")
    data = json.loads(raw, object_pairs_hook=unique_properties)
    pages = data.get("pages") if isinstance(data, dict) else None
    if not isinstance(pages, list) or not pages:
        raise ValueError("missing model/list pages")
    cursor: str | None = None
    seen: set[str] = set()
    report: dict[str, list[str]] = {}
    for index, page in enumerate(pages):
        if (not isinstance(page, dict) or "requestCursor" not in page
                or page["requestCursor"] != cursor or (index > 0 and cursor is None)):
            raise ValueError("discontinuous model/list pages")
        cursor = _merge_codex_model_page(page.get("result"), report, seen)
    if cursor is not None:
        raise ValueError("incomplete model/list pages")
    return report


def _describe_ordinary_native_role_options_in_layout(
    role: Any,
    task_class: Any,
    host_observation: Any,
    *,
    repo_root: Path,
    skills_root: Path,
    manifest_path: Path | None = None,
    role_root: Path | None = None,
    linked_authority: Any | None = None,
    launch_package: _SelectedCodePackage | None = None,
    host_snapshot=None,
    checkpoint_profile: str | None = None,
    model_version: str | None = None,
) -> dict[str, Any]:
    if not _valid_role_dispatch_request(task_class, role) or model_version not in (None, "latest"):
        return _ordinary_native_denied(
            task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID"
        )
    try:
        policy_bytes, policy_snapshot = _native_snapshot(repo_root / "shared/role-routing-policy.v1.json")
        policy, _policy_path = load_role_policy(repo_root, source_bytes=policy_bytes)
    except (OSError, ValueError):
        return _ordinary_native_denied(
            task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID"
        )
    skill_only = policy["skillOnlyRoles"].get(role) if isinstance(role, str) else None
    if isinstance(skill_only, dict):
        if (
            task_class not in policy["taskClasses"]
            or role not in policy["taskRoleEligibility"].get(task_class, ())
            or task_class in _MECHANICAL_TASK_CLASSES
        ):
            return _ordinary_native_denied(
                task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID"
            )
        profile_name = _task_default_profile(skill_only, task_class)
        profile = policy["profiles"][profile_name]
        instructions = (
            f"Activate ${role} and apply its current SKILL.md contract under AGENTS.md "
            "without widening the caller's authority, scope, or allowed tools."
        )
        contract = {
            "taskClass": task_class,
            "role": role,
            "profile": profile_name,
            "model": profile["codexModel"],
            "effort": profile["effort"],
            "policy": policy,
            "task": policy["taskClasses"][task_class],
            "roleConfig": skill_only,
            "developerInstructions": instructions,
            "roleKind": "skill-only",
            "snapshots": (policy_snapshot,),
        }
        early = None
    else:
        contract, early = _load_role_dispatch_contract(
            repo_root,
            task_class,
            role,
            manifest_path=manifest_path,
            role_root=role_root,
            linked_authority=linked_authority,
            policy_capture=(policy, _policy_path, policy_bytes, policy_snapshot),
        )
        if contract is not None:
            contract["roleKind"] = "native"
    if early is not None or contract is None or contract["role"] in _MECHANICAL_ROLES:
        return _ordinary_native_denied(task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID",
                                       diagnostic=early.get("configurationDiagnostic") if early else None)
    if not isinstance(host_observation, dict) or set(host_observation) - {
        "explicitModelControl",
        "explicitReasoningEffortControl",
        "reportedModels",
        "reportedEfforts",
        "reportedModelEfforts",
        "reportedAgentTypes",
    }:
        return _ordinary_native_denied(task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID")
    if not isinstance(host_observation.get("explicitModelControl"), bool) or not isinstance(
        host_observation.get("explicitReasoningEffortControl"), bool
    ):
        return _ordinary_native_denied(task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID")
    reported_models = host_observation.get("reportedModels")
    reported_efforts = host_observation.get("reportedEfforts")
    reported_agent_types = host_observation.get("reportedAgentTypes")
    for reported in (reported_models, reported_efforts, reported_agent_types):
        if reported is not None and not _host_report_values(reported):
            return _ordinary_native_denied(task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID")
    reported_pairs = host_observation.get("reportedModelEfforts")
    if "reportedModelEfforts" in host_observation and (
        not isinstance(reported_pairs, dict) or reported_models is not None or reported_efforts is not None
        or any(not isinstance(model, str) or not model.strip() or not _host_report_values(efforts)
               for model, efforts in reported_pairs.items())
    ):
        return _ordinary_native_denied(task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID")

    if model_version == "latest" and reported_pairs is None:
        return _ordinary_native_denied(
            task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID",
            diagnostic={"stage": "host-profile-discovery", "reason": "exact-model-efforts-required"},
        )

    policy = contract["policy"]
    admissible = set(contract["task"]["admissibleProfiles"])
    option_names = [
        name for name in contract["roleConfig"]["allowedProfiles"] if name in admissible
    ]
    try:
        launch_package = launch_package or _SelectedCodePackage(Path(os.path.abspath(__file__)))
        launch_policy = _load_model_launch_policy(launch_package)
    except (OSError, ValueError):
        return _ordinary_native_denied(task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID",
            diagnostic={"stage": "model-launch-policy", "reason": "selected-companion-unavailable"})
    snapshots = list(contract["snapshots"])
    snapshots.extend((launch_package.snapshot, launch_policy._selected_file_snapshot))
    if host_snapshot is not None:
        snapshots.append(host_snapshot)
    carrier = None
    carrier_error = None
    try:
        if contract["roleKind"] == "native":
            if role == "default":
                carrier = (contract["configuredModel"], contract["configuredEffort"])
            else:
                carrier_path = contract["roleRoot"] / "default.toml"
                if _ordinary_file(carrier_path):
                    carrier_bytes, carrier_snapshot = _native_snapshot(carrier_path)
                    parsed_carrier = validate_native_role_configuration(
                        carrier_bytes, "default", contract["manifest"]["roles"]["default"],
                        contract["manifest"]["schemaVersion"],
                    )
                    carrier = (parsed_carrier.get("model"), parsed_carrier.get("model_reasoning_effort"))
                    snapshots.append(carrier_snapshot)
        else:
            carrier_contract, carrier_early = _load_role_dispatch_contract(
                repo_root, "recovery", "default", manifest_path=manifest_path, role_root=role_root,
                linked_authority=linked_authority,
                policy_capture=(policy, _policy_path, policy_bytes, policy_snapshot),
            )
            if carrier_contract is not None:
                carrier = (carrier_contract["configuredModel"], carrier_contract["configuredEffort"])
                snapshots.extend(item for item in carrier_contract["snapshots"] if item not in snapshots)
            elif carrier_early.get("configurationDiagnostic", {}).get("stage") != "selected-root":
                carrier_error = {"stage": "configured-carrier-conflict", "reason": "carrier-contract-invalid"}
    except (OSError, ValueError):
        carrier_error = {"stage": "configured-carrier-conflict", "reason": "carrier-contract-invalid"}
    if carrier is not None and (carrier[0] is None) != (carrier[1] is None):
        carrier_error = {"stage": "configured-carrier-conflict", "reason": "incomplete-configured-tuple"}
    options = []
    eligible_pairs = []
    newer_unadmitted = {}
    explicit_controls = (
        host_observation["explicitModelControl"]
        and host_observation["explicitReasoningEffortControl"]
    )
    if model_version == "latest" and not explicit_controls:
        return _ordinary_native_denied(task_class, role, "E_ORDINARY_NATIVE_CONTROLS_UNAVAILABLE")
    try:
        lineages = launch_policy.native_codex_model_lineages(policy.get("codexModelUpgrades", {}))
    except ValueError:
        return _ordinary_native_denied(task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID",
            diagnostic={"stage": "model-launch-policy", "reason": "invalid-native-version-lineage"})
    native_models = frozenset(lineages)

    def versioned(model):
        # Old supplier snapshots may lack successor edges for Astra. Only
        # previously admitted catalogue members participate in selection.
        return model in lineages and (len(lineages[model]) > 1 or model.endswith("-astra"))

    preferences = policy.get("codexUnobservedPreferences", {})
    try:
        if not isinstance(preferences, dict):
            raise ValueError("unobserved preferences must map a known profile to a literal successor")
        for name, preferred in preferences.items():
            profile = policy["profiles"].get(name)
            if profile is None or not isinstance(preferred, str):
                raise ValueError("unobserved preferences must map a known profile to a literal successor")
            anchor, effort = profile["codexModel"], profile["effort"]
            lineage = lineages.get(anchor, ())
            if (preferred not in lineage or lineage.index(preferred) <= lineage.index(anchor)
                    or launch_policy.launch_requirements("codex", preferred, effort, native_models=native_models)[0] is not None):
                raise ValueError("unobserved preference must advance along the admitted lineage at its profile effort")
    except ValueError:
        return _ordinary_native_denied(task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID",
            diagnostic={"stage": "model-launch-policy", "reason": "invalid-unobserved-model-preference"})
    configured = contract.get("configurationProvenance", {}).get("classification") == "configured"
    role_pin = (contract.get("configuredModel"), contract.get("configuredEffort")) if configured else None
    for name in option_names:
        profile = policy["profiles"][name]
        model, effort = profile["codexModel"], profile["effort"]
        lineage = lineages.get(model)
        if lineage is None:
            continue
        # A catalogue anchor names an admitted family, not the host's default.
        # Only an actual pin or a paired observation determines its generation.
        candidates = tuple(reversed(lineage)) if reported_pairs is not None else (model,)
        exact_choice_only = reported_pairs is None and versioned(model)
        pinned = False
        for pin in (role_pin, carrier):
            if pin is not None and pin[1] == effort and pin[0] in lineage:
                candidates = (pin[0],)
                exact_choice_only = False
                pinned = True
                break
        allowed = [
            candidate for candidate in candidates
            if launch_policy.launch_requirements("codex", candidate, effort, native_models=native_models)[0] is None
            and (reported_pairs is None or effort in reported_pairs.get(candidate, ()))
            and (reported_models is None or candidate in reported_models)
            and (reported_efforts is None or effort in reported_efforts)
        ]
        if reported_pairs is not None and not pinned:
            unadmitted = launch_policy.newest_unadmitted_successor(
                allowed[0] if allowed else lineage[-1],
                (candidate for candidate, efforts in reported_pairs.items() if effort in efforts),
                frozenset(lineage),
            )
            if unadmitted is not None:
                # A complete observation can expose a stale admission catalogue;
                # it cannot itself widen the catalogue or supply a model grant.
                newer_unadmitted[name] = {"stage": "host-profile-discovery",
                    "reason": "newer-model-not-admitted", "observedModel": unadmitted, "effort": effort}
                exact_choice_only = True
        if not allowed:
            continue
        # The admitted lineage is newest first, after effort, host and pin filtering.
        # In strict mode older alternatives cannot re-enter through an explicit request.
        if model_version == "latest":
            allowed = allowed[:1]
        model, *compatible = allowed
        eligible_pairs.extend((name, candidate, effort) for candidate in allowed)
        capability = (
            "controls-unavailable"
            if not explicit_controls
            else "reported"
            if reported_pairs is not None
            else "capability-unknown"
        )
        options.append(
            {
                "profile": name,
                "modelTier": profile["modelTier"],
                "model": model,
                "effort": effort,
                "useCriteria": profile["useCriteria"],
                "hostCapability": capability,
                **({"explicitModelChoiceRequired": True} if exact_choice_only else {}),
                **({"explicitCompatibilityModel": compatible[0]} if compatible else {}),
                **({"explicitCompatibilityModels": compatible} if len(compatible) > 1 else {}),
            }
        )
    if not options:
        return _ordinary_native_denied(
            task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID",
            diagnostic=newer_unadmitted.get(checkpoint_profile or contract["profile"]) or (
                {"stage": "host-profile-discovery", "reason": "required-profile-unavailable"}
                if explicit_controls and reported_pairs is not None else None),
        )
    factory_profile = contract["profile"]
    factory_option = next((option for option in options if option["profile"] == factory_profile), None)
    if factory_option is not None:
        contract = {**contract, "model": factory_option["model"]}
    default_error = None
    control_source = "policy-explicit-default"
    if contract["roleKind"] == "native":
        model, effort = contract["configuredModel"], contract["configuredEffort"]
        factory = policy["profiles"][contract["roleConfig"]["defaultProfile"]]
        user_control = (model, effort) != (factory["codexModel"], factory["effort"]) or (
            configured and len(lineages.get(model, ())) > 1
        )
        if model is not None and effort is not None and user_control:
            effective = next((option for option in options if option["model"] == model and option["effort"] == effort), None)
            if effective is None:
                default_error = {"stage": "configured-profile-policy", "reason": "configured-tuple-not-admitted"}
            else:
                contract = {**contract, "profile": effective["profile"], "model": model, "effort": effort}
                control_source = "role-configuration"
        elif (model is None) != (effort is None):
            default_error = {"stage": "inherited-control-unresolved", "reason": "effective-tuple-unacquired"}
    advisory_profile = checkpoint_profile if checkpoint_profile is not None else factory_profile
    advisory_option = (factory_option if advisory_profile == factory_profile
                       else next((option for option in options if option["profile"] == advisory_profile), None))
    advisory = preferences.get(advisory_profile)
    advisory_effort = advisory_option["effort"] if advisory_option is not None else None
    advisory_pair = (advisory, advisory_effort)
    advisory_only = (
        advisory is not None and explicit_controls and advisory_option is not None
        and reported_pairs is None and reported_models is None and reported_efforts is None
        and control_source == "policy-explicit-default" and default_error is None
        and carrier == (None, None) and carrier_error is None
        and all((model, effort) != advisory_pair for _, model, effort in eligible_pairs)
    )
    requires_skill = contract["roleKind"] == "skill-only"
    try:
        profession, skill_snapshot, profession_current = _profession_skill_metadata(
            skills_root, contract["role"], contract["developerInstructions"], required=requires_skill
        )
    except NativeRoleContractError as error:
        return _ordinary_native_denied(task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID",
            diagnostic={"stage": error.stage, "reason": error.reason})
    if requires_skill and skill_snapshot is None:
        return _ordinary_native_denied(task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID")
    if skill_snapshot is not None:
        snapshots.append(skill_snapshot)
    default_invocation = {
            "mode": "generic-explicit-profile",
            "omitAgentType": True,
            "forkTurns": "none",
            "model": contract["model"],
            "reasoningEffort": contract["effort"],
            "professionSkill": profession["skill"],
            "promptPreamble": profession["instructions"],
        }
    default_agent_type_capability = (
        "not-applicable"
        if default_invocation["mode"] == "generic-explicit-profile"
        else "capability-unknown"
        if reported_agent_types is None
        else "reported"
        if contract["role"] in reported_agent_types
        else "reported-absent"
    )
    values = {
        "schemaVersion": 1,
        "status": "available",
        "stableId": None,
        "taskClass": contract["taskClass"],
        "role": contract["role"],
        "roleKind": contract["roleKind"],
        "mutationClass": contract["task"]["mutationClass"],
        "defaultProfile": contract["profile"],
        "defaultModelTier": policy["profiles"][contract["profile"]]["modelTier"],
        "defaultModel": contract["model"],
        "defaultEffort": contract["effort"],
        "factoryDefaultProfile": factory_profile,
        "defaultConfigurationError": default_error,
        "configurationProvenance": {
            **contract.get("configurationProvenance", {"classification": "skill-only", "hostValidation": "not-observed"}),
            "selectedControlSource": control_source,
            "genericCarrier": "known" if carrier is not None else "unacquired",
            "genericProfileCompatibility": {
                option["profile"]: (
                    "conflict" if carrier_error or (carrier is not None and any(
                        pin is not None and pin != value
                        for pin, value in zip(carrier, (option["model"], option["effort"]))
                    )) else "compatible" if carrier is not None else "unacquired"
                ) for option in options
            },
        },
        "profession": profession,
        "options": options,
        "hostObservation": copy.deepcopy(host_observation),
        "defaultAgentTypeCapability": default_agent_type_capability,
        "defaultInvocation": default_invocation,
        "explicitInvocation": {
            "mode": "generic-explicit-profile",
            "omitAgentType": True,
            "forkTurns": "none",
        },
        "failurePolicy": copy.deepcopy(_ORDINARY_NATIVE_FAILURE_POLICY),
        "fallback": "none",
    }
    if default_error is not None:
        values.update(defaultProfile=None, defaultModel=None, defaultEffort=None, defaultInvocation=None)
    elif advisory_only:
        # This metadata is not a selectable option and does not replace the
        # configured factory tuple. In particular an omitted pair cannot fall back.
        values["unobservedPreference"] = {"profile": advisory_profile, "model": advisory,
                                          "effort": advisory_effort, "hostCapability": "capability-unknown"}
        values["defaultInvocation"] = None
    elif (
        (factory_option is None and control_source == "policy-explicit-default")
        or values["configurationProvenance"]["genericProfileCompatibility"].get(contract["profile"]) == "conflict"
        or (model_version == "latest" and values["configurationProvenance"][
            "genericProfileCompatibility"].get(contract["profile"]) != "compatible")
    ):
        # Keep the preferred pair for deviation accounting, not as an executable choice.
        values["defaultInvocation"] = None
    if control_source == "policy-explicit-default" and (
        factory_profile in newer_unadmitted
        or (factory_option is not None and factory_option.get("explicitModelChoiceRequired"))
        or (factory_option is None and versioned(contract["model"]))
    ):
        # Keep the profile and effort for comparing deliberate alternatives, but
        # never display a catalogue generation as an unobserved working default.
        values.update(defaultModel=None, defaultInvocation=None,
                      defaultSelectionDiagnostic=newer_unadmitted.get(factory_profile) or {
                          "stage": "host-profile-discovery", "reason":
                          "exact-model-efforts-required" if reported_pairs is None else "required-profile-unavailable"})
    if newer_unadmitted:
        values["newerUnadmittedProfiles"] = newer_unadmitted
    values["carrierConfigurationError"] = carrier_error
    values["modelCatalog"], basis = _advisory_model_catalog(policy, "codex", options)
    if basis is not None:
        values["modelCatalogBenchmark"] = basis
    task_fit = _advisory_task_fit(policy, task_class, role, values)
    if task_fit:
        values["taskFitHints"] = task_fit
    values["preferenceDeviationChoices"] = _preference_deviation_choices()
    values["decisionGuidance"] = (
        "The default is a fallback, not a priority. Choose the eligible profile that best meets "
        "the task's quality requirements at the lowest expected total time and cost, including rework. "
        "Consider Astra for breadth that affects acceptance, not by role name. Prefer it only "
        "if matched evidence shows better quality or less time to acceptance without losing "
        "required quality, at up to twice the comparable cost per accepted result. "
        "Without such evidence, keep the incumbent for discretionary choices only. "
        "Briefly justify the choice, even if it matches the default. For an eligible deviation, "
        "use a matching preferenceDeviationChoices value or give your own reason. "
        "A reason records the choice; it does not authorize a launch."
    )
    if advisory_only:
        values["decisionGuidance"] = (
            "The unobserved preference is guidance only, not a fallback or a claim of host availability. "
            "Obtain the current exact host pairs before selecting it. The listed options remain explicit "
            "choices under their existing route and launch approval requirements."
        )
    return _NativeRoleSelection(
        values, snapshots, linked_authority, carrier, launch_package,
        launch_snapshot=launch_policy._selected_file_snapshot, eligible_pairs=eligible_pairs,
        unobserved_preference=advisory_pair if advisory_only else None,
        profession_current=profession_current, routing_policy=policy,
    )


def _describe_installed_native_role_options(
    role: Any,
    task_class: Any,
    host_observation: Any,
    *,
    resolver: Path,
    project_root: Path | None = None,
    home: Path | None = None,
    host_snapshot=None,
    checkpoint_profile: str | None = None,
    model_version: str | None = None,
) -> tuple[dict[str, Any], Path | None]:
    try:
        lead, manifest, roles, authority, package = _installed_role_dispatch_layout(
            resolver, project_root or Path.cwd().resolve(), home or Path.home().resolve()
        )
    except (OSError, RuntimeError, ValueError):
        return _ordinary_native_denied(
            task_class, role, "E_ORDINARY_NATIVE_SELECTION_INVALID",
            diagnostic={"stage": "selected-root", "reason": "invalid-installed-layout"},
        ), None
    skills_root = lead.parent
    description = _describe_ordinary_native_role_options_in_layout(
        role, task_class, host_observation, repo_root=lead, skills_root=skills_root,
        manifest_path=manifest, role_root=roles, linked_authority=authority, launch_package=package,
        host_snapshot=host_snapshot, checkpoint_profile=checkpoint_profile, model_version=model_version,
    )
    return description, skills_root


def describe_ordinary_native_role_options(
    role: Any,
    task_class: Any,
    host_observation: Any,
    *,
    repo_root: Path | None = None,
    model_version: str | None = None,
) -> dict[str, Any]:
    """Use an explicitly selected source root, otherwise require an installed layout."""
    if repo_root is None:
        description, _ = _describe_installed_native_role_options(
            role, task_class, host_observation, resolver=Path(os.path.abspath(__file__)),
            model_version=model_version,
        )
        return description
    repo_root = Path(repo_root).resolve()
    return _describe_ordinary_native_role_options_in_layout(
        role, task_class, host_observation, repo_root=repo_root,
        skills_root=repo_root / "src.codex" / "skills", model_version=model_version,
    )


def _load_model_launch_policy(package: _SelectedCodePackage | None = None, *, expected_snapshot=None):
    """Load captured policy bytes beside the selected logical module namespace."""
    try:
        package = package or _SelectedCodePackage(Path(os.path.abspath(__file__)))
        package.assert_current()
        selected = package.physical.parent / "model_routing" / "launch_policy.py"
        paths = (*reversed(selected.parents), selected)
        witnessed = tuple((path, _package_association(path)) for path in paths)
        resolved = selected.resolve(strict=True)
        payload, snapshot = _native_snapshot(resolved)
        if expected_snapshot is not None and snapshot != expected_snapshot:
            raise ValueError("selected companion differs from the discovery snapshot")

        def assert_current():
            package.assert_current()
            if any(_package_association(path) != identity for path, identity in witnessed):
                raise ValueError("selected companion association changed")
            if selected.resolve(strict=True) != resolved:
                raise ValueError("selected companion target changed")
            if _native_snapshot(resolved)[1] != snapshot:
                raise ValueError("selected companion bytes changed")

        assert_current()
        spec = importlib.util.spec_from_file_location("_orchestrarium_model_launch_policy", selected)
        if spec is None or spec.loader is None:
            raise ValueError("selected companion cannot be loaded")
        module = importlib.util.module_from_spec(spec)
        exec(compile(payload, str(selected), "exec"), module.__dict__)
        assert_current()
        if not all(callable(getattr(module, name, None)) for name in (
            "native_codex_model_lineages", "newest_unadmitted_successor"
        )):
            raise ValueError("selected launch policy lacks native lineage admission")
        module._selected_file_snapshot = snapshot
        return module
    except (OSError, ValueError, ImportError, SyntaxError) as exc:
        raise ValueError("E_MODEL_LAUNCH_POLICY_UNAVAILABLE: complete the selected logical runtime package") from exc


def _checked_native_dispatch(selection: _NativeRoleSelection, decision: dict, *, task_snapshot=None) -> dict:
    """Recheck the same selection after qualification or blocking skill acquisition."""
    if decision.get("status") == "resolved":
        try:
            selection._dispatch_values(task_snapshot=task_snapshot)
        except NativeRoleContractError as error:
            return _ordinary_native_denied(decision["taskClass"], decision["role"],
                "E_ORDINARY_NATIVE_SELECTION_INVALID", diagnostic={"stage": error.stage, "reason": error.reason})
    return decision


def resolve_ordinary_native_dispatch(
    description: Any,
    *,
    requested_model: Any = None,
    requested_effort: Any = None,
    caller_rationale: Any,
    approved_execution_scope: Any,
    preference_deviation_reason: Any = None,
    user_approved_max: bool = False,
    user_approved_launch: bool = False,
    astra_task_authorization: dict | None = None,
) -> dict[str, Any]:
    if (
        not isinstance(description, dict)
        or description.get("status") != "available"
        or not isinstance(caller_rationale, str)
        or not caller_rationale.strip()
        or not isinstance(approved_execution_scope, dict)
        or not approved_execution_scope
    ):
        return _ordinary_native_denied("", "", "E_ORDINARY_NATIVE_SELECTION_INVALID")
    if (requested_model is None) != (requested_effort is None) or (
        requested_model is not None and not all(type(value) is str and value for value in (requested_model, requested_effort))
    ):
        return _ordinary_native_denied(description.get("taskClass"), description.get("role"),
            "E_ORDINARY_NATIVE_SELECTION_INVALID")
    selection = description if isinstance(description, _NativeRoleSelection) else None
    if selection is not None:
        try:
            description = selection._dispatch_values()
        except NativeRoleContractError as error:
            return _ordinary_native_denied(description.get("taskClass"), description.get("role"),
                "E_ORDINARY_NATIVE_SELECTION_INVALID", diagnostic={"stage": error.stage, "reason": error.reason})
    if description.get("defaultConfigurationError"):
        return _ordinary_native_denied(description.get("taskClass"), description.get("role"),
            "E_ORDINARY_NATIVE_SELECTION_INVALID", diagnostic=description["defaultConfigurationError"])
    host = description.get("hostObservation")
    if not (isinstance(host, dict) and host.get("explicitModelControl")
            and host.get("explicitReasoningEffortControl")):
        return _ordinary_native_denied(
            description.get("taskClass"),
            description.get("role"),
            "E_ORDINARY_NATIVE_CONTROLS_UNAVAILABLE",
        )
    if selection is None:
        # Serialized reports are useful for display only. Never dereference their options.
        scoped = approved_execution_scope.keys() & {"readOnly", "write", "routingConstraints"}
        diagnostic = ({"stage": "caller-scope", "reason": "task-binding-unavailable"} if scoped else
                      {"stage": "configured-carrier-conflict", "reason": "carrier-unacquired"})
        return _ordinary_native_denied(description.get("taskClass"), description.get("role"),
            "E_ORDINARY_NATIVE_SELECTION_INVALID", diagnostic=diagnostic)
    if selection.unobserved_preference is not None:
        if requested_model is None or (requested_model, requested_effort) == selection.unobserved_preference:
            return _ordinary_native_denied(description.get("taskClass"), description.get("role"),
                "E_ORDINARY_NATIVE_SELECTION_INVALID",
                diagnostic={"stage": "host-profile-discovery", "reason": "unobserved-preference-only"})
    if requested_model is None and description.get("defaultSelectionDiagnostic"):
        return _ordinary_native_denied(description.get("taskClass"), description.get("role"),
            "E_ORDINARY_NATIVE_SELECTION_INVALID", diagnostic=description["defaultSelectionDiagnostic"])
    bound_pairs = selection.eligible_pairs

    def matches(option):
        if requested_model is None:
            return option.get("profile") == description.get("defaultProfile")
        return (option.get("profile"), requested_model, requested_effort) in bound_pairs

    selected = next((option for option in description.get("options", ()) if matches(option)), None)
    if selected is None:
        return _ordinary_native_denied(
            description.get("taskClass"),
            description.get("role"),
            "E_ORDINARY_NATIVE_SELECTION_INVALID",
        )
    resolved_profile = selected["profile"]
    resolved_model_tier = selected["modelTier"]
    resolved_model = selected["model"] if requested_model is None else requested_model
    resolved_effort = selected["effort"]
    host_capability = selected["hostCapability"]
    if (resolved_profile, resolved_model, resolved_effort) not in bound_pairs:
        return _ordinary_native_denied(description.get("taskClass"), description.get("role"),
            "E_ORDINARY_NATIVE_SELECTION_INVALID")
    native_models = frozenset({resolved_model})
    approved_execution_scope = copy.deepcopy(approved_execution_scope)
    if approved_execution_scope.keys() & {"readOnly", "write", "routingConstraints"}:
        reason = selection.caller_constraint_error(approved_execution_scope, selected)
        if reason is not None:
            return _ordinary_native_denied(description.get("taskClass"), description.get("role"),
                "E_ORDINARY_NATIVE_SELECTION_INVALID", diagnostic={"stage": "caller-scope", "reason": reason})
    if (
        description.get("configurationProvenance", {}).get("selectedControlSource") == "role-configuration"
        and (resolved_model, resolved_effort) != (description["defaultModel"], description["defaultEffort"])
    ):
        return _ordinary_native_denied(description.get("taskClass"), description.get("role"),
            "E_ORDINARY_NATIVE_SELECTION_INVALID", diagnostic={"stage": "configured-profile-policy", "reason": "requested-tuple-overridden"})
    if selection.carrier is None:
        return _ordinary_native_denied(description.get("taskClass"), description.get("role"),
            "E_ORDINARY_NATIVE_SELECTION_INVALID",
            diagnostic={"stage": "configured-carrier-conflict", "reason": "carrier-unacquired"})
    invocation = {
        "mode": "generic-explicit-profile",
        "omitAgentType": True,
        "forkTurns": "none",
        "model": resolved_model,
        "reasoningEffort": resolved_effort,
        "professionSkill": description["profession"]["skill"],
        "promptPreamble": description["profession"]["instructions"],
    }
    conflict = description.get("carrierConfigurationError")
    if not conflict and description.get("configurationProvenance", {}).get("genericProfileCompatibility", {}).get(resolved_profile) == "conflict":
        conflict = {"stage": "configured-carrier-conflict", "reason": "requested-tuple-overridden"}
    if not conflict and any(pin is not None and pin != value for pin, value in zip(selection.carrier, (resolved_model, resolved_effort))):
        conflict = {"stage": "configured-carrier-conflict", "reason": "requested-tuple-overridden"}
    if conflict:
        return _ordinary_native_denied(description.get("taskClass"), description.get("role"),
            "E_ORDINARY_NATIVE_SELECTION_INVALID", diagnostic=conflict)
    try:
        launch_policy = _load_model_launch_policy(
            selection.launch_package,
            expected_snapshot=selection.launch_snapshot,
        )
        reason = launch_policy.qualify_launch(
            "codex", resolved_model, resolved_effort,
            user_approved_launch=user_approved_launch, user_approved_max=user_approved_max,
            task_class=description.get("taskClass"), astra_task_authorization=astra_task_authorization,
            native_models=native_models)
    except ValueError:
        reason = "selected-companion-unavailable"
    if reason is not None:
        return _ordinary_native_denied(description.get("taskClass"), description.get("role"),
            "E_ORDINARY_NATIVE_SELECTION_INVALID", diagnostic={"stage": "model-launch-policy", "reason": reason})
    preferred = (description.get("defaultModel"), description.get("defaultEffort"))
    deviation = None
    differs_from_default = (
        (resolved_model, resolved_effort) != preferred if preferred[0] is not None
        else resolved_profile != description.get("defaultProfile")
    )
    if description.get("defaultProfile") and differs_from_default:
        if not isinstance(preference_deviation_reason, str) or not preference_deviation_reason.strip():
            return _ordinary_native_denied(
                description["taskClass"], description["role"],
                "E_ORDINARY_NATIVE_PREFERENCE_DEVIATION_REASON_REQUIRED",
                diagnostic={"stage": "preference-deviation", "reason": "separate-choice-reason-required",
                            "preferredModel": preferred[0], "preferredEffort": preferred[1],
                            "requestedModel": resolved_model, "requestedEffort": resolved_effort,
                            "preferenceDeviationChoices": _preference_deviation_choices()},
            )
        deviation = {"preferredModel": preferred[0], "preferredEffort": preferred[1],
                     "reason": preference_deviation_reason.strip()}
    return _checked_native_dispatch(selection, {
        "schemaVersion": 1,
        "status": "resolved",
        "stableId": None,
        "taskClass": description["taskClass"],
        "role": description["role"],
        "requestedModel": requested_model,
        "requestedEffort": requested_effort,
        "modelTier": resolved_model_tier,
        "resolvedProfile": resolved_profile,
        "resolvedModel": resolved_model,
        "resolvedEffort": resolved_effort,
        "hostCapability": host_capability,
        "profession": copy.deepcopy(description["profession"]),
        "callerRationale": caller_rationale,
        **({"preferenceDeviation": deviation} if deviation is not None else {}),
        "approvedExecutionScope": approved_execution_scope,
        "astraTaskAuthorization": copy.deepcopy(astra_task_authorization),
        "invocation": invocation,
        "failurePolicy": copy.deepcopy(_ORDINARY_NATIVE_FAILURE_POLICY),
        "fallback": "none",
        "configurationProvenance": copy.deepcopy(description.get("configurationProvenance", {})),
        "runtimeIdentity": "unspecified by runtime",
        "selectionCurrentness": "verified",
    })


def _resolve_role_dispatch_in_layout(
    task_class: Any,
    role: Any,
    effective_feature_state: Any,
    *,
    repo_root: Path,
    manifest_path: Path | None = None,
    role_root: Path | None = None,
    linked_authority: Any | None = None,
) -> dict[str, Any]:
    contract, early = _load_role_dispatch_contract(
        repo_root,
        task_class,
        role,
        manifest_path=manifest_path,
        role_root=role_root,
        linked_authority=linked_authority,
    )
    if early is not None:
        return early
    assert contract is not None
    if (
        contract["role"] not in _MECHANICAL_ROLES
        or contract["taskClass"] not in _MECHANICAL_TASK_CLASSES
            or contract["model"] != "gpt-6-luna"
    ):
        return _role_dispatch_decision(
            status="denied",
            stable_id="E_ROLE_CORRIDOR_DENIED",
            task_class=contract["taskClass"],
            role=contract["role"],
            requested_profile=contract["profile"],
            requested_model=contract["model"],
            requested_effort=contract["effort"],
            sandbox=None,
        )
    if effective_feature_state not in {"enabled", "disabled"}:
        return _role_dispatch_invalid(task_class, role, "feature-state")
    if effective_feature_state == "disabled":
        return _role_dispatch_decision(
            status="unavailable",
            stable_id="E_NATIVE_V2_DISABLED",
            task_class=contract["taskClass"],
            role=contract["role"],
            requested_profile=contract["profile"],
            requested_model=contract["model"],
            requested_effort=contract["effort"],
            sandbox=contract["sandbox"],
            execution_contract=contract["executionContract"],
        )
    return _role_dispatch_decision(
        status="native-required",
        stable_id=None,
        task_class=contract["taskClass"],
        role=contract["role"],
        requested_profile=contract["profile"],
        requested_model=contract["model"],
        requested_effort=contract["effort"],
        sandbox=contract["sandbox"],
        execution_contract=contract["executionContract"],
    )


def resolve_role_dispatch(
    task_class: Any,
    role: Any,
    effective_feature_state: Any,
    *,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Resolve one caller-neutral native policy without launching a provider."""

    source_root = (
        Path(repo_root).resolve()
        if repo_root is not None
        else Path(__file__).resolve().parents[1]
    )
    return _resolve_role_dispatch_in_layout(
        task_class,
        role,
        effective_feature_state,
        repo_root=source_root,
    )


def _external_dispatch_decision(
    *,
    status: str,
    stable_id: str | None,
    provider: str,
    task_class: str,
    role: str,
    required_model_tier: str | None,
    required_effort: str | None,
    mutation_class: str | None,
    native_effort: str | None,
    effort_mapping_loss: str | None,
    final_authorizing_role: bool,
    independent_verification: bool,
) -> dict[str, Any]:
    return {
        "schemaVersion": 2,
        "status": status,
        "stableId": stable_id,
        "provider": provider,
        "taskClass": task_class,
        "role": role,
        "requiredModelTier": required_model_tier,
        "requiredEffort": required_effort,
        "mutationClass": mutation_class,
        "nativeEffort": native_effort,
        "effortMappingLoss": effort_mapping_loss,
        "finalAuthorizingRole": final_authorizing_role,
        "executionAuthorized": False,
        "independentVerification": independent_verification,
        "fallback": "none",
    }


def _external_dispatch_denied(
    provider: str, task_class: str, role: str
) -> dict[str, Any]:
    provider_tag = provider.upper() if provider in EXTERNAL_DISPATCH_PROVIDERS else "EXTERNAL"
    return _external_dispatch_decision(
        status="denied",
        stable_id=f"E_{provider_tag}_DISPATCH_DENIED",
        provider=provider,
        task_class=task_class,
        role=role,
        required_model_tier=None,
        required_effort=None,
        mutation_class=None,
        native_effort=None,
        effort_mapping_loss=None,
        final_authorizing_role=False,
        independent_verification=False,
    )


def _external_role_mapping(policy_root: Path) -> dict[str, str]:
    """Load the paired external role taxonomy without retyping its membership."""

    candidates = (
        policy_root / "shared" / _EXTERNAL_ROLE_TAXONOMY_NAME,
        policy_root / "scripts" / _EXTERNAL_ROLE_TAXONOMY_NAME,
    )
    taxonomy_paths = [path for path in candidates if _ordinary_file(path)]
    if len(taxonomy_paths) != 1:
        raise ValueError("external role taxonomy is missing or ambiguous")
    taxonomy_path = taxonomy_paths[0]
    metadata = taxonomy_path.lstat()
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
            raise ValueError("external role taxonomy identity changed")
        payload = os.read(descriptor, _EXTERNAL_ROLE_TAXONOMY_MAX_BYTES + 1)
    finally:
        os.close(descriptor)
    if len(payload) > _EXTERNAL_ROLE_TAXONOMY_MAX_BYTES:
        raise ValueError("external role taxonomy exceeds byte limit")
    document = json.loads(payload.decode("utf-8", errors="strict"))
    if (
        not isinstance(document, dict)
        or set(document) != {"schemaVersion", "roles"}
        or document.get("schemaVersion") != 1
        or not isinstance(document.get("roles"), dict)
    ):
        raise ValueError("external role taxonomy shape")
    mapping = document["roles"]
    if any(
        not isinstance(role, str)
        or not role
        or lane not in _EXTERNAL_ROLE_LANES
        for role, lane in mapping.items()
    ):
        raise ValueError("external role taxonomy membership")
    return mapping


def _external_consultant_role(policy_root: Path) -> str:
    """Derive the single advisory role from the paired external taxonomy."""

    mapping = _external_role_mapping(policy_root)
    consultant_roles = [role for role, lane in mapping.items() if lane == "consultant"]
    if len(consultant_roles) != 1:
        raise ValueError("external role taxonomy consultant lane")
    return consultant_roles[0]


def resolve_external_dispatch(
    provider: Any,
    task_class: Any,
    role: Any,
    *,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Classify route eligibility only. The invoking Host still owns every grant."""

    provider_name = provider if isinstance(provider, str) else ""
    task_name = task_class if isinstance(task_class, str) else ""
    role_name = role if isinstance(role, str) else ""
    if provider_name not in EXTERNAL_DISPATCH_PROVIDERS:
        return _external_dispatch_denied(provider_name, task_name, role_name)

    stable_id = f"E_{provider_name.upper()}_DISPATCH_DENIED"
    source_root = (
        Path(repo_root).resolve()
        if repo_root is not None
        else Path(__file__).resolve().parents[1]
    )
    try:
        policy, _policy_path = load_role_policy(source_root)
        realization = policy["providerRealizations"][provider_name]
        task = policy["taskClasses"].get(task_name)
        eligible = policy["taskRoleEligibility"].get(task_name)
        final_authorizing_role = role_name in policy["finalAuthorizingRoles"]
        independent_verification = realization["independentVerification"] is True
        role_lane = _external_role_mapping(source_root).get(role_name)
        ordinary_role_admitted = (
            isinstance(eligible, list)
            and role_name in eligible
            and role_lane in {"external-worker", "external-reviewer"}
        )
        task_mutation = task.get("mutationClass") if isinstance(task, dict) else None
        mutation_policy = realization["requiredMutationClass"]
        admitted_mutations = (
            [mutation_policy]
            if isinstance(mutation_policy, str)
            else mutation_policy
        )
        bounded_role_admitted = True
        if task_mutation == "bounded-write":
            bounded_role_admitted = role_lane == "external-worker"
        advisory_role_admitted = False
        if (
            not ordinary_role_admitted
            and task_name in realization.get("advisoryTaskClasses", [])
        ):
            advisory_role_admitted = role_name == _external_consultant_role(source_root)
        base_admitted = (
            isinstance(task, dict)
            and isinstance(eligible, list)
            and task_name in realization["allowedTaskClasses"]
            and (ordinary_role_admitted or advisory_role_admitted)
            and task_mutation in admitted_mutations
            and bounded_role_admitted
            and independent_verification
        )
        admitted = base_admitted and not final_authorizing_role
        route_eligible = (
            admitted
            and realization["executionDisposition"] == "explicit-wrapper"
            and realization["availability"] == "available"
        )
        unavailable = (
            admitted
            and realization["executionDisposition"] == "classifier-only"
            and realization["availability"] == "unavailable"
        )
    except (KeyError, OSError, TypeError, ValueError):
        return _external_dispatch_denied(provider_name, task_name, role_name)

    return _external_dispatch_decision(
        status=(
            "external-eligible"
            if route_eligible
            else (
                "unavailable"
                if unavailable
                else ("external-required" if admitted else "denied")
            )
        ),
        stable_id=(
            None
            if admitted
            else (
                f"E_{provider_name.upper()}_FINAL_OWNER_DENIED"
                if base_admitted and final_authorizing_role
                else stable_id
            )
        ),
        provider=provider_name,
        task_class=task_name,
        role=role_name,
        required_model_tier=(task.get("requiredModelTier") if isinstance(task, dict) else None),
        required_effort=(task.get("requiredEffort") if isinstance(task, dict) else None),
        mutation_class=(task.get("mutationClass") if isinstance(task, dict) else None),
        native_effort=(realization.get("effort") if isinstance(realization, dict) else None),
        effort_mapping_loss=(
            realization.get("effortMappingLoss")
            if isinstance(realization, dict)
            else None
        ),
        final_authorizing_role=final_authorizing_role,
        independent_verification=independent_verification,
    )


def _same_path(left: Path, right: Path) -> bool:
    return os.path.normcase(os.path.abspath(left)) == os.path.normcase(
        os.path.abspath(right)
    )


def _same_selected_file(left: Path, right: Path) -> bool:
    if _same_path(left, right):
        return True
    try:
        return _same_path(left.resolve(strict=True), right.resolve(strict=True))
    except (OSError, RuntimeError):
        # Python 3.11/3.12 report a symlink loop as RuntimeError.
        return False


def _linked_runtime_subroots_module(package: _SelectedCodePackage):
    package.assert_current()
    path = package.physical.parent / "linked_runtime_subroots.py"
    payload, snapshot = _native_snapshot(path)
    spec = importlib.util.spec_from_file_location(
        "orchestrarium_linked_runtime_subroots", path
    )
    if spec is None or spec.loader is None:
        raise ValueError("installed linked runtime authority is unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    package.assert_current()
    if _native_snapshot(path)[1] != snapshot:
        raise ValueError("linked runtime companion changed")
    exec(compile(payload, str(path), "exec"), module.__dict__)
    package.assert_current()
    if _native_snapshot(path)[1] != snapshot:
        raise ValueError("linked runtime companion changed")
    return module


_CODEX_ROLE_RESOLVER_SUBPATH = (".agents", "skills", "lead", "scripts", "resolve-agents-mode.py")


def _cli_source_checkout(resolver: Path) -> Path | None:
    """Recognize a stock CLI launched from its caller-selected Git checkout root."""
    try:
        root = Path.cwd().resolve(strict=True)
        if not _same_path(resolver, root / "scripts" / "resolve-agents-mode.py"):
            return None
        git_dir = root / ".git"
        if _ordinary_file(git_dir):
            # The ordinary gitfile used by linked worktrees names their Git directory.
            lines = git_dir.read_text(encoding="utf-8").splitlines()
            prefix = "gitdir: "
            if len(lines) != 1 or not lines[0].startswith(prefix) or not lines[0][len(prefix):]:
                return None
            git_dir = (root / lines[0][len(prefix):]).resolve(strict=True)
        if _ordinary_directory(git_dir) and _ordinary_file(git_dir / "HEAD"):
            return root
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def _source_layout_root(
    resolver: Path, repo_root: Path | None, *, project_root: Path, home: Path,
) -> Path | None:
    # A caller-selected source context must exist independently of the resolver's path.
    if repo_root is None:
        return None
    # Route both the installed spelling and a physical path to a registered
    # installed resolver through installed authority checks. Recognition is
    # not admission: the installed selector still resolves scope and refuses
    # missing, ambiguous, or invalid authority.
    tail = resolver.parts[-len(_CODEX_ROLE_RESOLVER_SUBPATH):]
    if tuple(map(os.path.normcase, tail)) == _CODEX_ROLE_RESOLVER_SUBPATH or any(
        _same_selected_file(resolver, root.joinpath(*_CODEX_ROLE_RESOLVER_SUBPATH))
        for root in (project_root, home)
    ):
        return None
    expected = repo_root / "scripts" / "resolve-agents-mode.py"
    source_agents = repo_root / "src.codex" / "agents"
    return (
        repo_root
        if _same_path(resolver, expected) and _ordinary_directory(source_agents)
        else None
    )


def _installed_role_dispatch_layout(
    resolver: Path,
    project_root: Path,
    home: Path,
) -> tuple[Path, Path, Path, Any | None, _SelectedCodePackage]:
    project_resolver = project_root.joinpath(*_CODEX_ROLE_RESOLVER_SUBPATH)
    global_resolver = home.joinpath(*_CODEX_ROLE_RESOLVER_SUBPATH)
    matches = [
        ("project", project_resolver, project_root / ".codex" / "agents"),
        ("global", global_resolver, home / ".codex" / "agents"),
    ]
    selected = [
        (scope, candidate, role_root)
        for scope, candidate, role_root in matches
        if _same_selected_file(resolver, candidate)
    ]
    if (
        len(selected) == 2
        and _same_selected_file(project_root, home)
        and _same_selected_file(project_resolver, global_resolver)
        and _same_selected_file(selected[0][2], selected[1][2])
    ):
        # The single global authority retains its linked-root permissions.
        selected = [selected[1]]
    if len(selected) != 1:
        raise ValueError("installed resolver layout is missing or ambiguous")
    scope, selected_resolver, selected_root = selected[0]
    if not _ordinary_file(resolver) or not _ordinary_file(selected_resolver):
        raise ValueError("installed resolver layout contains a reparse or missing resolver")
    package = _SelectedCodePackage(selected_resolver)
    if not _same_path(resolver.resolve(strict=True), package.physical):
        raise ValueError("installed resolver package changed")
    authority = _linked_runtime_subroots_module(package).LinkedRuntimeSubrootAuthority.bind(
        selected_root,
        scope=scope,
        trusted_global_roots=(home / ".codex" / "agents",),
    )
    role_root = authority.resolved_root if authority is not None else selected_root
    lead_root = selected_resolver.parent.parent
    shared_root = lead_root / "shared"
    if (
        not _ordinary_file(resolver)
        or not _ordinary_directory(lead_root)
        or not _ordinary_directory(shared_root)
        or not _ordinary_directory(role_root)
    ):
        raise ValueError("installed resolver layout contains a reparse or missing root")
    return (
        lead_root,
        shared_root / "orchestrarium-role-manifest.json",
        role_root,
        authority,
        package,
    )


def _installed_external_policy_root(
    resolver: Path,
    project_root: Path,
    home: Path,
) -> Path:
    candidates = (
        (
            project_root,
            (".agents", "skills", "lead", "scripts"),
            "project",
        ),
        (
            home,
            (".agents", "skills", "lead", "scripts"),
            "global",
        ),
        (
            project_root,
            (".claude", "agents", "scripts"),
            "project",
        ),
        (
            home,
            (".claude", "agents", "scripts"),
            "global",
        ),
    )
    selected = [
        (base, directories, scope)
        for base, directories, scope in candidates
        if _same_selected_file(
            resolver,
            base.joinpath(*directories, "resolve-agents-mode.py"),
        )
    ]
    if (
        len(selected) == 2
        and selected[0][1] == selected[1][1]
        and _same_selected_file(selected[0][0], selected[1][0])
    ):
        selected = [selected[1]]
    if len(selected) != 1:
        raise ValueError("installed external resolver layout is missing or ambiguous")

    base, directories, scope = selected[0]
    selected_resolver = base.joinpath(*directories, "resolve-agents-mode.py")
    if not _ordinary_file(resolver) or not _ordinary_file(selected_resolver):
        raise ValueError("installed external resolver layout contains a reparse or missing resolver")
    package = _SelectedCodePackage(selected_resolver)
    if not _same_path(resolver.resolve(strict=True), package.physical):
        raise ValueError("installed external resolver package changed")
    logical_policy_root = base.joinpath(*directories[:-1])
    authority = None
    if scope == "global":
        authority = _linked_runtime_subroots_module(
            package
        ).LinkedRuntimeSubrootAuthority.bind(
            logical_policy_root,
            scope=scope,
            trusted_global_roots=(logical_policy_root,),
            allow_linked_ancestors=True,
        )
    if authority is None:
        current = base
        for directory in directories:
            current /= directory
            if not _ordinary_directory(current):
                raise ValueError(
                    "installed external resolver layout contains a reparse or missing root"
                )
        policy_root = logical_policy_root
    else:
        policy_root = authority.resolved_root
        authority.ordinary_file(Path("scripts") / "resolve-agents-mode.py")
        authority.ordinary_file(Path("shared") / "role-routing-policy.v1.json")
    shared_root = policy_root / "shared"
    policy_path = shared_root / "role-routing-policy.v1.json"
    if (
        not _ordinary_file(resolver)
        or not _ordinary_directory(policy_root)
        or not _ordinary_directory(shared_root)
        or not _ordinary_file(policy_path)
    ):
        raise ValueError("installed external resolver layout contains a reparse or missing root")
    package.assert_current()
    return policy_root


def layer_paths(provider: str, project_root: Path, home: Path) -> list[tuple[str, Path]]:
    provider_dir = PROVIDER_DIRS[provider]
    shared = home / ".agents-mode.yaml"
    # The former shared migration selected a whole file only when the canonical
    # pathname was absent. An empty file or occupied pointer never merged keys.
    try:
        shared.lstat()
    except FileNotFoundError:
        shared = home / ".agents-mode"
    return [
        ("local", project_root / provider_dir / ".agents-mode.yaml"),
        ("local-legacy", project_root / provider_dir / ".agents-mode"),
        ("global", home / f".{provider}" / ".agents-mode.yaml"),
        ("global-legacy", home / f".{provider}" / ".agents-mode"),
        ("shared-global", shared),
    ]


def resolve(
    provider: str, project_root: Path, home: Path, repo_root: Path, *,
    _input_layers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if provider in REMOVED_EXTERNAL_PROVIDERS:
        raise ValueError(
            "E_EXTERNAL_PROVIDER_REMOVED: "
            f"provider '{provider}' was removed; choose codex, claude, or explicit kimi"
        )
    if provider not in PROVIDER_DIRS:
        raise ValueError(f"unsupported agents-mode provider: {provider}")
    values: dict[str, Any] = {}
    sources: dict[str, dict[str, str]] = {}
    reserve_resolver_layers: list[tuple[str, Any]] = []
    normalizer = _load_normalizer(repo_root)

    for rank, path in layer_paths(provider, project_root, home):
        if not path.is_file():
            if _input_layers is not None:
                try:
                    path.lstat()
                except FileNotFoundError:
                    state = "absent"
                except OSError:
                    state = "not-read"
                else:
                    state = "not-file"
                _input_layers.append({"rank": rank, "path": str(path), "state": state, "keys": ()})
            continue
        parsed = parse_agents_mode_text(
            path.read_text(encoding="utf-8"),
            normalizer.decode_supported_yaml_scalar,
        )
        # Read-only layers retain the explicit retired disable without rewriting
        # shared preferences or overriding a canonical choice in the same layer.
        legacy_reserve = parsed.get("externalClaudeApiMode")
        legacy_alias = ("reserveResolver" not in parsed and isinstance(legacy_reserve, str)
                        and legacy_reserve.lower() == "disabled")
        if legacy_alias:
            parsed["reserveResolver"] = "disabled"
        if _input_layers is not None:
            _input_layers.append({"rank": rank, "path": str(path), "state": "read",
                                  "keys": tuple(parsed), "legacyReserveAlias": legacy_alias})
        if "reserveResolver" in parsed:
            reserve_resolver_layers.append((rank, parsed["reserveResolver"]))
        for key, value in parsed.items():
            if key in values:
                continue
            values[key] = value
            sources[key] = {"rank": rank, "path": str(path)}

    for key, value in canonical_defaults(repo_root, provider, normalizer).items():
        if key in values:
            continue
        values[key] = value
        sources[key] = {"rank": "defaults", "path": str(repo_root / "shared" / "agents-mode.defaults.yaml")}

    trust = reserve_resolver_trust(
        values.get("reserveResolver"),
        sources.get("reserveResolver", {}).get("rank", "defaults"),
        reserve_resolver_layers,
    )

    role_policy, role_policy_path = load_role_policy(repo_root)
    return {
        "provider": provider,
        "projectRoot": str(project_root),
        "home": str(home),
        "values": values,
        "sources": sources,
        "reserveResolverTrust": trust,
        "rolePolicy": role_policy,
        "rolePolicySource": str(role_policy_path),
    }


def _comparison_value_is_safe(key: str, value: Any, schema: dict[str, Any]) -> bool:
    # Unknown or custom data can contain arbitrary strings, including credentials.
    # This preview exports only values with a documented, bounded vocabulary.
    if key == "externalPriorityProfiles":
        allowed_providers = set(
            schema["productionAutoProviders"] + schema["explicitOnlyProviders"]
            + schema["advisoryReviewSupplementalProviders"] + schema["exampleOnlyProviders"]
        )
        profiles = schema["priorityProfiles"]
        return isinstance(value, dict) and all(
            name in profiles and isinstance(lanes, dict) and all(
                lane in profiles[name] and isinstance(order, list)
                and all(isinstance(provider, str) and provider in allowed_providers for provider in order)
                for lane, order in lanes.items()
            ) for name, lanes in value.items()
        )
    if key == "externalOpinionCounts":
        return isinstance(value, dict) and all(
            lane in schema["externalOpinionCounts"] and type(count) is int and count >= 1
            for lane, count in value.items()
        )
    allowed = next(record["allowed"] for record in schema["scalarKeys"] if record["name"] == key)
    return (isinstance(value, str) and value in allowed and not value.startswith("<")
            and not value.startswith("wrapper:"))


def _comparison_effective(key: str, resolved: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    if key not in resolved["values"]:
        return {"state": "absent"}
    source = resolved["sources"][key]
    value = resolved["values"][key]
    supplied = source["rank"] != "defaults"
    result = {"state": "supplied" if supplied else "default", "source": source}
    if not _comparison_value_is_safe(key, value, schema):
        return {**result, "redacted": True}
    result["value"] = value
    if supplied and isinstance(value, str):
        if ((key in ("consultantMode", "reserveResolver") and value == "disabled")
                or (key in ("delegationMode", "parallelMode") and value == "manual")):
            result["intent"] = "explicit-restriction"
        elif key == "externalCodexProfile" and value in _EXTERNAL_SOL_FAMILY_PROFILES:
            result["intent"] = "family-effort-preference"
        elif key in ("externalCodexProfile", "externalClaudeProfile") and value != "default":
            result["intent"] = "explicit-pin"
        elif key == "externalModelMode" and value == "pinned-top-pro":
            result["intent"] = "explicit-pin-policy"
    return result


def compare_agents_mode(project_root: Path, home: Path, repo_root: Path) -> dict[str, Any]:
    """Read both host overlays through the existing resolver; never apply settings."""
    shared = repo_root / "shared"
    schema = json.loads((shared / "agents-mode.schema.json").read_text(encoding="utf-8"))
    preset_path = shared / "agents-mode.presets.json"
    presets = json.loads(preset_path.read_text(encoding="utf-8"))
    known = {row["name"] for row in schema["scalarKeys"]} | {
        "externalPriorityProfiles", "externalOpinionCounts"}
    providers, resolved = {}, {}
    for provider in PROVIDER_DIRS:
        inputs: list[dict[str, Any]] = []
        actual = resolve(provider, project_root, home, repo_root, _input_layers=inputs)
        resolved[provider] = actual
        layers = []
        for layer in inputs:
            keys = set(layer["keys"])
            supplied = keys & known
            selected = {key for key in supplied if actual["sources"][key]["rank"] == layer["rank"]}
            unknown = keys - known
            if layer.get("legacyReserveAlias"):
                unknown.discard("externalClaudeApiMode")
            layers.append({
                "rank": layer["rank"], "path": layer["path"], "state": layer["state"],
                "selectedKeys": sorted(selected), "shadowedKeys": sorted(supplied - selected),
                "unknownKeyCount": len(unknown),
                **({"legacyReserveAlias": True} if layer.get("legacyReserveAlias") else {}),
            })
        providers[provider] = {"layers": layers, "reserveResolverTrust": actual["reserveResolverTrust"]}

    keys = {}
    for key in sorted(known):
        pair = {provider: _comparison_effective(key, actual, schema) for provider, actual in resolved.items()}
        codex, claude = pair["codex"], pair["claude"]
        keys[key] = {
            **pair,
            "sameValue": (codex["value"] == claude["value"]
                          if "value" in codex and "value" in claude else None),
            "sameRank": (codex["source"]["rank"] == claude["source"]["rank"]
                         if "source" in codex and "source" in claude else None),
        }
    return {
        "schemaVersion": 1, "providers": providers, "keys": keys,
        "historicalPresets": {
            "source": str(preset_path), "order": presets["presetOrder"],
            "expansions": {name: presets["presets"][name]["expansion"] for name in presets["presetOrder"]},
        },
    }


# Task actions trigger contextual inputs, not new launch authority.
_DIAGNOSE_DEFECT = {
    "id": "diagnose-defect",
    "description": "Find the cause of an observed defect",
    "skill": "bug-hunting",
}


def _apply_native_task_action(decision: dict[str, Any], action: str | None, skills_root: Path):
    """Attach the selected task context and return its witness for the final check."""
    if (decision.get("status"), decision.get("role"), decision.get("taskClass"), action) != (
        "resolved", "analyst", "exploration", _DIAGNOSE_DEFECT["id"]
    ):
        return

    skill_name = _DIAGNOSE_DEFECT["skill"]
    skill_folder = skills_root / skill_name
    try:
        if not (_ordinary_directory(skills_root) and _ordinary_directory(skill_folder)):
            raise ValueError("missing selected skill directory")
        data, snapshot = _native_snapshot(skill_folder / "SKILL.md")
        body = data.decode("utf-8")
        if not body.strip():
            raise ValueError("empty selected skill")
    except (OSError, ValueError):
        decision["taskContext"] = {"status": "unavailable", "skill": skill_name}
        return

    decision["invocation"]["promptPreamble"] += f"\n\n# Task skill: {skill_name}\n\n" + body
    decision["taskContext"] = {"status": "attached", "skill": skill_name, "sha256": snapshot[2]}
    return snapshot


_SKILL_CATALOG_REQUIRED = ("name", "source", "description")
_SKILL_CATALOG_FIELDS = frozenset((*_SKILL_CATALOG_REQUIRED, "id", "available", "group"))


class _AmbiguousSkillCatalogIds(frozenset[str]):
    """All exact IDs claimed by a receiver row with duplicate catalog fields."""


def _skill_catalog_object(pairs: list[tuple[str, Any]]) -> dict[str, Any] | _AmbiguousSkillCatalogIds:
    fields = [key for key, _ in pairs if key in _SKILL_CATALOG_FIELDS]
    if len(fields) == len(set(fields)):
        return dict(pairs)
    return _AmbiguousSkillCatalogIds(
        value for key, value in pairs if key == "id" and isinstance(value, str) and value.strip()
    )


def _skill_catalog(raw: Any) -> tuple[dict[str, dict[str, str]], bool]:
    """Return usable host metadata and whether discovery lost any entries."""
    if not isinstance(raw, list):
        return {}, True
    incomplete = False
    entries: dict[str, dict[str, str]] = {}
    seen: set[str] = set()
    for row in raw:
        if isinstance(row, _AmbiguousSkillCatalogIds):
            incomplete = True
            for identity in row:
                entries.pop(identity, None)
            seen.update(row)
            continue
        identity = row.get("id") if isinstance(row, dict) else None
        if not isinstance(identity, str) or not identity.strip():
            incomplete = True
            continue
        # Every claim of the exact ID makes a duplicate ambiguous, even if
        # that row is disabled, in another topic, or incomplete.
        if identity in seen:
            entries.pop(identity, None)
            incomplete = True
            continue
        seen.add(identity)
        if row.get("available") is False:
            continue
        if row.get("available") is not True or not all(
            isinstance(row.get(key), str) and row[key].strip() for key in _SKILL_CATALOG_REQUIRED
        ):
            incomplete = True
            continue
        entries[identity] = {"id": identity, **{key: row[key] for key in _SKILL_CATALOG_REQUIRED}}
        if isinstance(row.get("group"), str):
            entries[identity]["group"] = row["group"]
        elif "group" in row:
            incomplete = True
    return entries, incomplete


def _skill_words(value: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", value.casefold()))


def _search_skill_catalog(raw: Any, query: str, group: str | None) -> dict[str, Any]:
    entries, incomplete = _skill_catalog(raw)
    if incomplete and not entries:
        return {"status": "unavailable", "skills": []}
    terms = _skill_words(query)
    ranked = []
    for entry in entries.values():
        if group is not None and entry.get("group", "").casefold() != group.casefold():
            continue
        score = (
            2 * len(terms & _skill_words(entry["name"]))
            + len(terms & _skill_words(entry["description"]))
            + len(terms & _skill_words(entry.get("group", "")))
        )
        if score or (not terms and group):
            ranked.append((-score, entry["name"].casefold(), entry["id"], entry))
    ranked.sort()
    return {
        "status": "available",
        **({"incomplete": True} if incomplete else {}),
        "skills": [
            {**entry, "description": " ".join(entry["description"].split())[:180]}
            for _, _, _, entry in ranked[:5]
        ],
    }


def _apply_worker_skill(decision: dict[str, Any], identity: str, raw: Any, *,
                        source: str | None = None, required: bool = False) -> None:
    if decision.get("status") != "resolved":
        return
    entries, incomplete = _skill_catalog(raw)
    entry = entries.get(identity)
    if source is None and entry is None:
        decision["taskSkillStatus"] = "unavailable"
        return
    if entry is None or (source is not None and entry["source"] != source):
        status = ("source-mismatch" if entry is not None else
                  "discovery-unknown" if incomplete else "absent")
        if required:
            refused = _ordinary_native_denied(
                decision.get("taskClass"), decision.get("role"),
                "E_ORDINARY_NATIVE_REQUIRED_SKILL_UNCONFIRMED")
            decision.clear()
            decision.update(refused)
        decision["taskSkillSelection"] = {"id": identity, "source": source, "required": required}
        decision["taskSkillStatus"] = status
        return
    skill = {key: entry[key] for key in ("id", "source", "name")}
    if source is not None:
        skill["required"] = required
    decision["invocation"]["taskSkill"] = skill


def _unique_argument_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate argument field")
    return result


def _parse_worker_skill_selection(raw: str) -> dict[str, Any]:
    try:
        selection = json.loads(raw, object_pairs_hook=_unique_argument_fields)
        if (type(selection) is dict and set(selection) == {"id", "source", "required"}
                and type(selection["required"]) is bool
                and all(type(selection[key]) is str and selection[key].strip() for key in ("id", "source"))):
            return selection
    except (ValueError, RecursionError):
        pass
    raise argparse.ArgumentTypeError("expected exact worker skill id, source and boolean required")


def _read_skill_catalog_stdin() -> Any:
    try:
        stream = getattr(sys.stdin, "buffer", None)
        text = io.StringIO(stream.read().decode("utf-8")) if stream is not None else sys.stdin
        return json.load(text, object_pairs_hook=_skill_catalog_object)
    except (ValueError, OSError, RecursionError):
        return None


def _critical_checkpoint_selection(facts: Any) -> dict[str, Any]:
    """Select an author or an independent check, without authorizing a launch."""
    stages = {"diagnosis": "review", "plan": "critical-design", "delivery": "review",
              "formulation": "critical-design", "audit": "review"}
    authors = {"mathematical-physical-model": "computational-scientist",
               "algorithm": "algorithm-scientist"}
    known_risks = {"cross-owner", "shared-contract", "costly-failure"}
    known_complexity = {"coupled-contracts", "method-uncertainty", "hard-to-reverse"}
    required = {"checkpoint", "artifactSha256", "risks", "materialDissent"}
    optional = {"complexityFactors", "formulationKind"}
    if not isinstance(facts, dict) or not required <= facts.keys() <= required | optional:
        raise ValueError("invalid critical checkpoint evidence fields")
    checkpoint, digest = facts["checkpoint"], facts["artifactSha256"]
    risks, dissent = facts["risks"], facts["materialDissent"]
    complexity, kind = facts.get("complexityFactors", []), facts.get("formulationKind")
    formulation = checkpoint == "formulation"
    if checkpoint == "audit":
        known_risks.add("broad-surface")
    if not (
        isinstance(checkpoint, str) and checkpoint in stages
        and isinstance(digest, str) and len(digest) == 64
        and all(char in "0123456789abcdef" for char in digest)
        and isinstance(risks, list) and all(isinstance(r, str) and r in known_risks for r in risks)
        and len(set(risks)) == len(risks)
        and isinstance(complexity, list)
        and all(isinstance(factor, str) and factor in known_complexity for factor in complexity)
        and len(set(complexity)) == len(complexity)
        and type(dissent) is bool and (not dissent or (not formulation and risks))
        and (not complexity or formulation or risks)
        and (isinstance(kind, str) and kind in authors if formulation else "formulationKind" not in facts)
    ):
        raise ValueError("invalid critical checkpoint evidence")
    profile = ("astra-xhigh" if dissent or complexity else "astra-high") if (risks or formulation) else None
    return {
        "checkpoint": checkpoint, "artifactSha256": digest, "risks": sorted(risks),
        "key": f"{checkpoint}:{digest}", "materialDissent": dissent,
        "complexityFactors": sorted(complexity),
        "requestedProfile": profile, "taskClass": stages[checkpoint],
        "role": authors[kind] if formulation else "architecture-reviewer",
        "assignment": "producer" if formulation else "independent-review",
        **({"formulationKind": kind} if formulation else {}),
    }


def _parse_route_evidence(raw: str) -> dict[str, Any]:
    try:
        evidence = json.loads(raw, object_pairs_hook=_unique_argument_fields)
        if isinstance(evidence, dict):
            return evidence
    except (ValueError, RecursionError):
        pass
    # argparse's default type error echoes the supplied artifact or authorization.
    raise argparse.ArgumentTypeError("expected one unambiguous route evidence object")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", help="Required except for metadata-only skill search")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--home", default=str(Path.home()))
    parser.add_argument("--repo-root", type=Path, help="Explicit source root outside a direct checkout invocation")
    parser.add_argument("--compare-agents-mode", action="store_true",
                        help="Compare Codex and Claude legacy preferences without applying settings")
    parser.add_argument("--resolve-role-dispatch", action="store_true")
    parser.add_argument("--resolve-external-dispatch", action="store_true")
    parser.add_argument("--resolve-external-codex-profile", choices=_EXTERNAL_SOL_FAMILY_PROFILES,
                        help="Expand an external Sol family profile using the selected external Codex host's complete model/list capture.")
    parser.add_argument("--ordinary-native-action", choices=("describe", "resolve"))
    parser.add_argument("--critical-checkpoint-json", type=_parse_route_evidence, action="append",
                        help="Select the assignment from typed critical checkpoint evidence")
    parser.add_argument("--task-class")
    parser.add_argument("--task-action", help="Selected contextual action for ordinary native resolve")
    parser.add_argument("--skill-query", help="Search active host skill metadata supplied as JSON on stdin")
    parser.add_argument("--skill-group", help="Optional exact topic filter for skill search")
    parser.add_argument("--worker-skill-id", help="Selected optional skill ID from the receiver catalog on stdin")
    parser.add_argument("--worker-skill-selection-json", type=_parse_worker_skill_selection, action="append",
                        default=argparse.SUPPRESS,
                        help="Exact worker skill id, source and required flag; receiver catalog on stdin")
    parser.add_argument("--role")
    parser.add_argument("--feature-state", choices=("enabled", "disabled"))
    parser.add_argument("--host-controls", choices=("explicit", "unavailable"))
    parser.add_argument("--reported-model", action="append")
    parser.add_argument("--reported-effort", action="append")
    parser.add_argument("--host-model-list-json", type=Path,
                        help="Complete Codex App Server model/list page capture (path or - for stdin). "
                             "Ordinary resolve requires a stable regular file for path input.")
    parser.add_argument("--reported-agent-type", action="append")
    parser.add_argument("--model-version", choices=("latest",),
                        help="Require the newest admitted, host-reported version per family and effort, respecting pins.")
    parser.add_argument("--requested-model")
    parser.add_argument("--requested-effort")
    parser.add_argument("--caller-rationale")
    parser.add_argument("--preference-deviation-reason",
                        help="Use an offered preferenceDeviationChoices value or explain an eligible deviation; "
                             "this does not authorize a launch")
    parser.add_argument("--approved-scope-json", action="append",
                        help="One approved execution scope with any readOnly, write or routingConstraints limits")
    parser.add_argument("--user-approved-max", action="store_true")
    parser.add_argument("--user-approved-launch", action="store_true")
    parser.add_argument("--astra-task-authorization-json", type=_parse_route_evidence, action="append")
    parser.add_argument("--json", action="store_true", help="emit JSON output")
    args = parser.parse_args()
    for name, values in (("approved scope", args.approved_scope_json),
                         ("critical checkpoint", args.critical_checkpoint_json),
                         ("Astra task authorization", args.astra_task_authorization_json)):
        if values is not None and len(values) != 1:
            parser.error(f"supply only one {name}")
    authorization = args.astra_task_authorization_json[0] if args.astra_task_authorization_json else None
    selected_skills = getattr(args, "worker_skill_selection_json", ())
    if len(selected_skills) > 1 or (selected_skills and args.worker_skill_id is not None):
        parser.error("choose one worker skill selector")
    selected_skill = selected_skills[0] if selected_skills else None
    worker_skill_id = selected_skill["id"] if selected_skill is not None else args.worker_skill_id
    if args.host_model_list_json == Path("-") and worker_skill_id is not None:
        parser.error("host catalog and worker skill cannot both consume stdin; supply a host catalog path")
    if args.model_version and not args.ordinary_native_action:
        parser.error("--model-version requires an ordinary Codex selection")
    if args.model_version and args.ordinary_native_action == "describe" and (
        args.requested_model is not None or args.requested_effort is not None
    ):
        parser.error("supply an explicit model and effort only to resolve")
    if args.task_action is not None and args.ordinary_native_action != "resolve":
        parser.error("--task-action requires ordinary native resolve")

    if args.provider in REMOVED_EXTERNAL_PROVIDERS:
        parser.error(
            "E_EXTERNAL_PROVIDER_REMOVED: "
            f"provider '{args.provider}' was removed; choose codex, claude, or explicit kimi"
        )
    if args.provider is not None and args.provider not in PROVIDER_CHOICES:
        message = f"unsupported provider '{args.provider}'; expected one of " + ", ".join(PROVIDER_CHOICES)
        if args.provider == "copilot":
            message += (
                "\nThe separately approved explicit Copilot SDK route uses "
                "invoke-copilot-prompt.py with exactly one binding "
                "(--sdk-task-binding or --sdk-review-binding). A binding grants no launch, "
                "data or billing approval. Direct Copilot CLI BYOK is not managed by this resolver "
                "or qualified by SDK evidence; no automatic fallback or profile selection."
            )
        parser.error(message)

    searching_skills = args.skill_query is not None or args.skill_group is not None
    if searching_skills:
        # Older clients may supply their host label and paths. Search reads only stdin.
        metadata = {"skill_query", "skill_group", "json", "provider", "home", "repo_root", "project_root"}
        if not args.json or any(
            (default := parser.get_default(key)) is argparse.SUPPRESS or value != default
            for key, value in vars(args).items() if key not in metadata
        ):
            parser.error("skill search requires --json and no dispatch inputs")
        json.dump(_search_skill_catalog(_read_skill_catalog_stdin(), args.skill_query or "", args.skill_group),
                  sys.stdout, sort_keys=True, separators=(",", ":"))
        sys.stdout.write("\n")
        return 0
    if args.provider is None and not args.compare_agents_mode:
        parser.error("--provider is required outside skill search or agents-mode comparison")
    if args.compare_agents_mode:
        allowed = {"compare_agents_mode", "project_root", "home", "repo_root", "json"}
        if not args.json or any(
            (default := parser.get_default(key)) is argparse.SUPPRESS or value != default
            for key, value in vars(args).items() if key not in allowed
        ):
            parser.error("--compare-agents-mode requires --json and no provider or dispatch inputs")
    if worker_skill_id is not None and (args.ordinary_native_action != "resolve" or args.task_action is not None):
        flag = "--worker-skill-selection-json" if selected_skill is not None else "--worker-skill-id"
        parser.error(f"{flag} requires ordinary native resolve without --task-action")

    resolver_path = Path(os.path.abspath(__file__))
    repo_root = args.repo_root.resolve() if args.repo_root is not None else _cli_source_checkout(resolver_path)
    project_root = Path(args.project_root).resolve()
    home = Path(os.path.expanduser(args.home)).resolve()
    source_root = _source_layout_root(
        resolver_path, repo_root, project_root=project_root, home=home
    )
    if args.resolve_external_codex_profile is not None:
        allowed = {"provider", "project_root", "home", "repo_root", "json", "host_model_list_json",
                   "resolve_external_codex_profile"}
        if (args.provider != "codex" or not args.json or args.host_model_list_json is None or any(
            (default := parser.get_default(key)) is argparse.SUPPRESS or value != default
            for key, value in vars(args).items() if key not in allowed
        )):
            parser.error("external Codex profile selection requires --provider codex, --host-model-list-json, "
                         "--json and no unrelated dispatch controls")
        try:
            if source_root is None:
                _installed_external_policy_root(resolver_path, project_root, home)
            report = _read_codex_model_list(args.host_model_list_json)
            effort = args.resolve_external_codex_profile.rsplit("-", 1)[1]
            policy = _load_model_launch_policy()
            try:
                model = policy.latest_external_sol(effort, report)
            except policy.NewerExternalSolNotAdmitted as exc:
                print(json.dumps({"reason": "newer-model-not-admitted", "hostCapability": "reported",
                                  "observedModel": exc.observed_model, "effort": effort}))
                return 1
        except (OSError, ValueError, RuntimeError, RecursionError):
            parser.error("no verified exact external Sol pair: check the selected runtime and complete host model/list")
        print(json.dumps({"model": model, "effort": effort, "hostCapability": "reported",
                          "providerFlags": ["--model", model, "-c", f"model_reasoning_effort={effort}"]}))
        return 0
    if args.compare_agents_mode:
        if source_root is None:
            parser.error("agents-mode comparison requires a source checkout")
        try:
            comparison = compare_agents_mode(project_root, home, source_root)
        except (OSError, ValueError, RuntimeError, KeyError, TypeError):
            # Do not echo arbitrary configuration contents in a preview diagnostic.
            parser.error("E_AGENTS_MODE_COMPARE_INPUT: unable to read comparison inputs")
        json.dump(comparison, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0
    dispatch_modes = sum(
        bool(value)
        for value in (
            args.resolve_role_dispatch,
            args.resolve_external_dispatch,
            args.ordinary_native_action,
        )
    )
    if dispatch_modes > 1:
        parser.error("choose exactly one dispatch resolver")
    critical_checkpoint = None
    if args.critical_checkpoint_json is not None:
        if (args.provider != "codex" or not args.ordinary_native_action
            or not args.json or args.feature_state is not None
            or args.host_controls is None
            or any(value is not None for value in (
                args.task_class, args.role, args.requested_model, args.requested_effort,
                args.preference_deviation_reason,
            ))):
            parser.error("critical checkpoint requires the ordinary Codex selector and no manual route override")
        try:
            critical_checkpoint = _critical_checkpoint_selection(args.critical_checkpoint_json[0])
        except ValueError as error:
            parser.error(str(error))
        if critical_checkpoint["requestedProfile"] is None:
            print(json.dumps({"status": "no-critical-checkpoint", "criticalCheckpoint": critical_checkpoint}))
            return 0
        args.task_class, args.role = critical_checkpoint["taskClass"], critical_checkpoint["role"]
    if args.host_model_list_json is not None and (
        not args.ordinary_native_action or args.reported_model is not None or args.reported_effort is not None
    ):
        parser.error("--host-model-list-json requires an ordinary Codex selection and replaces flattened inventories")
    if args.ordinary_native_action:
        if (
            args.provider != "codex"
            or not args.json
            or args.task_class is None
            or args.role is None
            or args.host_controls is None
            or args.feature_state is not None
        ):
            parser.error(
                "--ordinary-native-action requires provider codex, task class, role, "
                "host controls, no feature state, and --json"
            )
        host_observation: dict[str, Any] = {
            "explicitModelControl": args.host_controls == "explicit",
            "explicitReasoningEffortControl": args.host_controls == "explicit",
        }
        host_snapshot = None
        if args.host_model_list_json is not None:
            try:
                source_bytes = None
                if args.ordinary_native_action == "resolve" and args.host_model_list_json != Path("-"):
                    source_bytes, host_snapshot = _native_snapshot(args.host_model_list_json)
                host_observation["reportedModelEfforts"] = _read_codex_model_list(
                    args.host_model_list_json, source_bytes=source_bytes)
            except NativeRoleContractError:
                parser.error("--host-model-list-json needs a stable regular file (no file symlink or reparse point)")
            except (OSError, UnicodeError, ValueError, RecursionError):
                parser.error("--host-model-list-json needs a complete Codex model/list result")
        if args.reported_model is not None:
            host_observation["reportedModels"] = args.reported_model
        if args.reported_effort is not None:
            host_observation["reportedEfforts"] = args.reported_effort
        if args.reported_agent_type is not None:
            host_observation["reportedAgentTypes"] = args.reported_agent_type
        skills_root: Path | None = None
        checkpoint_profile = critical_checkpoint["requestedProfile"] if critical_checkpoint else None
        if source_root is not None:
            skills_root = source_root / "src.codex" / "skills"
            description = _describe_ordinary_native_role_options_in_layout(
                args.role,
                args.task_class,
                host_observation,
                repo_root=source_root,
                skills_root=skills_root,
                host_snapshot=host_snapshot,
                checkpoint_profile=checkpoint_profile,
                model_version=args.model_version,
            )
        else:
            description, skills_root = _describe_installed_native_role_options(
                args.role, args.task_class, host_observation, resolver=resolver_path,
                project_root=project_root, home=home, host_snapshot=host_snapshot,
                checkpoint_profile=checkpoint_profile,
                model_version=args.model_version,
            )
        decision = description
        if critical_checkpoint and description.get("status") == "available":
            profile = next((option for option in description["options"]
                            if option["profile"] == critical_checkpoint["requestedProfile"]), None)
            if profile is None:
                description = decision = _ordinary_native_denied(
                    args.task_class, args.role, "E_ORDINARY_NATIVE_SELECTION_INVALID",
                    diagnostic=description.get("newerUnadmittedProfiles", {}).get(
                        critical_checkpoint["requestedProfile"],
                        {"stage": "critical-checkpoint", "reason": "required-profile-unavailable"}),
                )
            elif profile.get("explicitModelChoiceRequired"):
                # An automatically selected checkpoint is not an explicit model request.
                if args.ordinary_native_action == "describe":
                    decision = {**description, "defaultInvocation": None}
                else:
                    reason = ("unobserved-preference-only" if profile["profile"] ==
                              description.get("unobservedPreference", {}).get("profile")
                              else "exact-model-efforts-required")
                    description = decision = _ordinary_native_denied(
                        args.task_class, args.role, "E_ORDINARY_NATIVE_SELECTION_INVALID",
                        diagnostic=description.get("newerUnadmittedProfiles", {}).get(profile["profile"],
                            {"stage": "host-profile-discovery", "reason": reason}),
                    )
            else:
                if args.ordinary_native_action == "describe" and (
                    description["defaultProfile"], description["defaultModel"], description["defaultEffort"]
                ) != (profile["profile"], profile["model"], profile["effort"]):
                    # Keep the ordinary default as comparison metadata, not a checkpoint invocation.
                    decision = {**description, "defaultInvocation": None}
                args.requested_model, args.requested_effort = profile["model"], profile["effort"]
                args.preference_deviation_reason = "Critical checkpoint policy."
        if args.ordinary_native_action == "resolve" and (not critical_checkpoint or description.get("status") == "available"):
            if args.caller_rationale is None or args.approved_scope_json is None:
                parser.error(
                    "ordinary native resolve requires caller rationale and approved scope JSON"
                )
            try:
                approved_scope = json.loads(args.approved_scope_json[0], object_pairs_hook=_unique_argument_fields)
            except (ValueError, RecursionError):
                parser.error("approved scope JSON is invalid")
            # The selector expects available options; keep the original discovery refusal intact.
            decision = description if description["status"] == "denied" else resolve_ordinary_native_dispatch(
                description,
                requested_model=args.requested_model,
                requested_effort=args.requested_effort,
                caller_rationale=args.caller_rationale,
                approved_execution_scope=approved_scope,
                preference_deviation_reason=args.preference_deviation_reason,
                user_approved_max=args.user_approved_max,
                user_approved_launch=args.user_approved_launch,
                astra_task_authorization=authorization,
            )
            task_snapshot = None
            if skills_root is not None:
                task_snapshot = _apply_native_task_action(decision, args.task_action, skills_root)
            if worker_skill_id is not None and decision.get("status") == "resolved":
                _apply_worker_skill(decision, worker_skill_id, _read_skill_catalog_stdin(),
                                    source=selected_skill["source"] if selected_skill else None,
                                    required=selected_skill["required"] if selected_skill else False)
            if worker_skill_id is not None or args.task_action is not None:
                decision = _checked_native_dispatch(description, decision, task_snapshot=task_snapshot)
        elif (decision.get("status"), decision.get("role"), decision.get("taskClass")) == (
            "available", "analyst", "exploration"
        ):
            decision["taskActions"] = [dict(_DIAGNOSE_DEFECT)]
        if critical_checkpoint:
            decision = {**decision, "criticalCheckpoint": critical_checkpoint}
        json.dump(decision, sys.stdout, sort_keys=True, separators=(",", ":"))
        sys.stdout.write("\n")
        return 0
    if args.resolve_role_dispatch:
        if (
            args.provider != "codex"
            or not args.json
            or args.task_class is None
            or args.role is None
            or args.feature_state is None
        ):
            parser.error(
                "--resolve-role-dispatch requires provider codex, task class, role, "
                "feature state, and --json"
            )

        if source_root is not None:
            decision = resolve_role_dispatch(
                args.task_class,
                args.role,
                args.feature_state,
                repo_root=source_root,
            )
        else:
            try:
                installed_root, manifest_path, role_root, authority, package = (
                    _installed_role_dispatch_layout(
                        resolver_path,
                        project_root,
                        home,
                    )
                )
            except (OSError, ValueError) as exc:
                decision = _role_dispatch_invalid(
                    args.task_class, args.role, str(exc)
                )
            else:
                decision = _resolve_role_dispatch_in_layout(
                    args.task_class,
                    args.role,
                    args.feature_state,
                    repo_root=installed_root,
                    manifest_path=manifest_path,
                    role_root=role_root,
                    linked_authority=authority,
                )
        json.dump(decision, sys.stdout, sort_keys=True, separators=(",", ":"))
        sys.stdout.write("\n")
        return 0

    if args.resolve_external_dispatch:
        if (
            args.provider not in EXTERNAL_DISPATCH_PROVIDERS
            or not args.json
            or args.task_class is None
            or args.role is None
            or args.feature_state is not None
        ):
            parser.error(
                "--resolve-external-dispatch requires provider kimi or grok, "
                "task class, role, no feature state, and --json"
            )
        try:
            external_root = (
                source_root
                if source_root is not None
                else _installed_external_policy_root(resolver_path, project_root, home)
            )
        except (OSError, RuntimeError, ValueError):
            decision = _external_dispatch_denied(args.provider, args.task_class, args.role)
        else:
            decision = resolve_external_dispatch(
                args.provider,
                args.task_class,
                args.role,
                repo_root=external_root,
            )
        json.dump(decision, sys.stdout, sort_keys=True, separators=(",", ":"))
        sys.stdout.write("\n")
        return 0

    if source_root is None:
        parser.error("installed layout supports dispatch resolution only")
    if args.provider not in PROVIDER_DIRS:
        parser.error("explicit-only providers support external dispatch resolution only")
    resolved = resolve(
        args.provider,
        project_root,
        home,
        source_root,
    )
    if args.json:
        json.dump(resolved, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0

    for key, value in resolved["values"].items():
        source = resolved["sources"][key]
        print(f"{key}: {value}  # {source['rank']} {source['path']}")
    print(f"reserveResolverTrust: {resolved['reserveResolverTrust']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

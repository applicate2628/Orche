#!/usr/bin/env python3
import argparse
import base64
import copy
import hashlib
import io
import importlib.util
import itertools
import json
import math
import os
import re
import stat as stat_module
import sys
import threading
from collections import deque
from dataclasses import dataclass, field, fields, is_dataclass, replace
from datetime import datetime
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Iterable, Literal, Mapping, Sequence


STATUS_VALUES = {"planned", "running", "completed", "revise", "blocked", "cancelled"}
USER_WAIVER_GATE = "WAIVED:user"
SECURITY_REVIEWER_WAIVER_GATE = "WAIVED:security-reviewer"
GATE_VALUES = {
    "PASS",
    "REVISE",
    "BLOCKED:dependency",
    "BLOCKED:prerequisite",
    "advisory",
    "none",
    USER_WAIVER_GATE,
    SECURITY_REVIEWER_WAIVER_GATE,
}
CLOSURE_GATES = {"PASS", USER_WAIVER_GATE, SECURITY_REVIEWER_WAIVER_GATE}
# --- v2 REVISE-closure vocabulary (decision 2026-07-16-review-verdict-closure, minimal slice) ---
EVENT_KINDS = {"launch", "terminal", "standalone", "closure-invalidation", "legacy-obligation-migration"}
EFFORT_ORDER = ["low", "medium", "high", "xhigh", "max"]  # ordered, ascending strength
DECLARED_EFFORTS = frozenset((*EFFORT_ORDER, "unsupported"))
FINDING_CLASSES = {"publication-safety", "security", "correctness", "performance", "other", "legacy-unclassified"}
PROTECTED_CLASSES = {"publication-safety", "security", "legacy-unclassified"}  # non-user-waivable (spine: $security-reviewer only)
LEGACY_MIGRATION_KIND = "legacy-obligation-migration"
LEGACY_MIGRATION_SCOPE = ["ledger-migration:invalid-finding-class"]


LEGACY_MIGRATION_NORMALIZATIONS = {
    "invalid-finding-class": {
        "scope": ["ledger-migration:invalid-finding-class"],
        "evidence": "invalid-finding-class {target} {digest} -> legacy-unclassified",
    },
    "remove-string-scratch-evidence": {
        "scope": ["ledger-migration:remove-string-scratch-evidence"],
        "evidence": "remove-string-scratch-evidence {target} {digest} -> scratchEvidence absent",
    },
}
LEDGER_EVENT_FINDING_CLASS_INVALID = "LEDGER-EVENT-FINDING-CLASS-INVALID"
LEDGER_EVENT_SCRATCH_EVIDENCE_INVALID = "LEDGER-EVENT-SCRATCH-EVIDENCE-INVALID"
LEGACY_MIGRATION_V3_UNSUPPORTED = "WI-LEDGER-MIGRATION-V3-UNSUPPORTED"
V2_ONLY_FIELDS = {
    "custodyAction", "sourcePrefixSha256", "sourcePrefixBytes",
    "rawLineOrdinal", "physicalLineSha256", "historyDisposition",
    "reviewedRole",
    "reviewArtifactCustody",
    "reviewClosureProofs",
    "eventKind",
    "launchRunId",
    "closesRunIds",
    "artifactRevision",
    "artifactSizeBytes",
    "terminalReceiptSha256",
    "terminalReceiptSizeBytes",
    "lane",
    "effort",
    "findingClass",
    "scratchEvidence",
    "invalidatesRunId",
    "invalidatesEventSha256",
    "invalidationMode",
    "invalidatesRawLineOrdinal",
    "migrationAction",
    "normalizationKind",
    "migratesRunId",
    "migratesEventSha256",
    "revokesMigrationRunId",
    "revokesMigrationEventSha256",
    "replacementEvent",
    "terminalClass",
    "authorizing",
    "actualExecutionPath",
    "artifactIdentity",
    "externalDispatchId",
    "externalEvidenceRunId",
    "effortMappingLoss",
    "launchFlags",
    "sdkExecution",
    "closerRunId",
    "targetTuple",
}
V3_ALLOWED_FIELDS = {
    "schemaVersion",
    "eventId",
    "operationId",
    "fingerprint",
    "priorHead",
    "recordedAt",
    "eventType",
    "payload",
}
V3_REQUIRED_FIELDS = V3_ALLOWED_FIELDS
# Canonical executionRole values (mirrors shared/schemas/agent-runs.schema.json).
# There is exactly ONE main-conversation identity: "main". The main conversation
# also holds the Lead role — orchestration weight is the status.md
# `orchestration: light | full-lead` field, never a second executionRole value.
EXECUTION_ROLES = {"main", "internal", "consultant", "external-worker", "external-reviewer", "external-brigade", "none"}
# Legacy READ-mapping: ledgers written before 2026-07-11 may carry "lead" as the
# executionRole; it reads as "main" (same owner). Read-side acceptance only —
# NEW writes must use "main" (scripts/agent-run-ledger.py rejects legacy values).
LEGACY_EXECUTION_ROLES = {"lead": "main"}
EVIDENCE_KINDS = {"command", "artifact", "visual", "review", "manual-check", "log"}
RETURN_GATE_RE = re.compile(r"^RETURN\([a-z][a-z-]*\)$")
MIN_LENGTHS = {
    "runId": 8,
    "workItem": 1,
    "role": 1,
    "startedAt": 10,
    "updatedAt": 10,
}
ALLOWED_FIELDS = {
    "custodyAction", "sourcePrefixSha256", "sourcePrefixBytes",
    "rawLineOrdinal", "physicalLineSha256", "historyDisposition",
    "schemaVersion",
    "runId",
    "workItem",
    "role",
    "executionRole",
    "assignedRole",
    "reviewedRole",
    "reviewArtifactCustody",
    "reviewClosureProofs",
    "provider",
    "model",
    "status",
    "gate",
    "scope",
    "promptFile",
    "artifact",
    "evidence",
    "startedAt",
    "updatedAt",
    "notes",
    # v2 closure fields
    "eventKind",
    "launchRunId",
    "closesRunIds",
    "artifactRevision",
    "artifactSizeBytes",
    "terminalReceiptSha256",
    "terminalReceiptSizeBytes",
    "lane",
    "effort",
    "findingClass",
    "scratchEvidence",
    "invalidatesRunId",
    "invalidatesEventSha256",
    "invalidationMode",
    "invalidatesRawLineOrdinal",
    "migrationAction",
    "normalizationKind",
    "migratesRunId",
    "migratesEventSha256",
    "revokesMigrationRunId",
    "revokesMigrationEventSha256",
    "replacementEvent",
    "terminalClass",
    "authorizing",
    "actualExecutionPath",
    "artifactIdentity",
    "externalDispatchId",
    "externalEvidenceRunId",
    "effortMappingLoss",
    "launchFlags",
    "sdkExecution",
    "closerRunId",
    "targetTuple",
}
EVIDENCE_ALLOWED_FIELDS = {"kind", "ref", "result"}
AGENT_RUN_SCHEMA_PATH = Path(__file__).resolve().parents[1] / "shared" / "schemas" / "agent-runs.schema.json"
AGENT_RUN_SCHEMA = json.loads(AGENT_RUN_SCHEMA_PATH.read_text(encoding="utf-8"))
_LAUNCH_FLAGS_SCHEMA = AGENT_RUN_SCHEMA["properties"]["launchFlags"]
LAUNCH_FLAGS_MAX_COUNT = _LAUNCH_FLAGS_SCHEMA["maxItems"]
LAUNCH_FLAGS_MAX_TOKEN_BYTES = 2048
LAUNCH_FLAGS_MAX_TOTAL_BYTES = 16 * 1024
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
V3_EVENT_TYPES = set(AGENT_RUN_SCHEMA["properties"]["eventType"]["enum"])
_SCRATCH_SCHEMA = AGENT_RUN_SCHEMA["properties"]["scratchEvidence"]
_SCRATCH_ITEM_SCHEMA = _SCRATCH_SCHEMA["items"]
_SCRATCH_PROPERTIES = _SCRATCH_ITEM_SCHEMA["properties"]
_JSONL_SCHEMA = AGENT_RUN_SCHEMA["x-orchestrarium-jsonl"]
SCRATCH_EVIDENCE_ALLOWED_FIELDS = set(_SCRATCH_PROPERTIES)
SCRATCH_EVIDENCE_REQUIRED_FIELDS = set(_SCRATCH_ITEM_SCHEMA["required"])
SCRATCH_PROOF_FIELDS = {
    alternative["properties"]["kind"]["const"]: set(alternative["required"])
    for alternative in _SCRATCH_PROPERTIES["proof"]["oneOf"]
}
MAX_SCRATCH_EVIDENCE_ENTRIES = _SCRATCH_SCHEMA["maxItems"]
MAX_SCRATCH_EVIDENCE_JSON_BYTES = _SCRATCH_SCHEMA["x-orchestrarium-maxRawUtf8Bytes"]
MAX_SCRATCH_ENTRY_ID_LENGTH = _SCRATCH_PROPERTIES["entryId"]["maxLength"]
MAX_SCRATCH_PATH_LENGTH = _SCRATCH_PROPERTIES["path"]["maxLength"]
MAX_SCRATCH_REASON_LENGTH = _SCRATCH_PROPERTIES["reason"]["maxLength"]
MAX_SCRATCH_POINTER_LENGTH = _SCRATCH_PROPERTIES["canonicalPointer"]["maxLength"]
_ACCEPTED_ARTIFACT_SCHEMA = next(
    alternative
    for alternative in _SCRATCH_PROPERTIES["proof"]["oneOf"]
    if alternative["properties"]["kind"]["const"] == "accepted-artifact"
)
MAX_SCRATCH_PRODUCER_LENGTH = _ACCEPTED_ARTIFACT_SCHEMA["properties"]["producer"]["maxLength"]
MAX_SCRATCH_REPRODUCE_LENGTH = _ACCEPTED_ARTIFACT_SCHEMA["properties"]["reproduce"]["maxLength"]
MAX_LEDGER_LINE_CHARS = _JSONL_SCHEMA["maxLineChars"]
MAX_LEDGER_LINE_BYTES = _JSONL_SCHEMA["maxLineBytes"]
MAX_LEDGER_EVENTS = _JSONL_SCHEMA["maxEvents"]
# The event -> proofs[] -> findingEvidence -> dispositions[] -> anchor ->
# selector -> path[] -> literal wire requires depth 9 (including scalar leaves).
# The canonical schema owns this finite structural parser bound.
MAX_JSON_NESTING_DEPTH = _JSONL_SCHEMA["maxNestingDepth"]
MAX_TRANSFER_RECEIPT_BYTES = 4 * 1024 * 1024
MAX_TRANSFER_LEDGER_BYTES = MAX_LEDGER_EVENTS * (MAX_LEDGER_LINE_BYTES + 2)
_TRANSFER_AUTHORITY_DIGEST_CHUNK_BYTES = 64 * 1024
SCRATCH_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$", re.ASCII)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$", re.ASCII)
QUICK_FIX_TEMPLATE = "quick-fix"
STAGED_TEMPLATE = "staged"
QUICK_FIX_LIFECYCLE_FIELDS = ("template", "status", "started", "updated")
QUICK_FIX_RECOVERY_FIELDS = ("Task", "Current step", "Last result", "Next action")
FULL_STATUS_SECTIONS = ("## Current state", "## Active agents", "## Completed agents", "## Next action")
QUICK_FIX_FACT_RE = re.compile(
    r"\s*-\s*\*\*(Task|Current step|Last result|Next action)\*\*\s*:\s*(.*?)\s*",
    re.IGNORECASE,
)
QUICK_FIX_RECOVERY_FIELD_BY_CASEFOLD = {
    field.casefold(): field for field in QUICK_FIX_RECOVERY_FIELDS
}
_LIFECYCLE_OWNER = None
_SOLUTION_ATTEMPT_OWNER = None


def fail(errors: list[str], message: str) -> None:
    errors.append(message)


def validate_launch_profile(
    provider: object, flags: object
) -> tuple[tuple[str, ...], str, str]:
    """Validate persisted flags independently at the corruptible ledger boundary."""

    if (
        not isinstance(flags, list)
        or len(flags) > LAUNCH_FLAGS_MAX_COUNT
        or provider not in {"codex", "claude", "kimi"}
    ):
        raise ValueError("invalid launch flags")
    frozen: list[str] = []
    total = 0
    for token in flags:
        if not isinstance(token, str) or "\x00" in token or "\r" in token or "\n" in token:
            raise ValueError("invalid launch flags")
        encoded = token.encode("utf-8", errors="strict")
        total += len(encoded)
        if len(encoded) > LAUNCH_FLAGS_MAX_TOKEN_BYTES or total > LAUNCH_FLAGS_MAX_TOTAL_BYTES:
            raise ValueError("invalid launch flags")
        frozen.append(token)
    exact = tuple(frozen)
    if provider == "kimi":
        if exact:
            raise ValueError("invalid launch flags")
        return exact, "kimi-code/k3", "unsupported"

    model = ""
    effort = ""
    index = 0
    while index < len(exact):
        token = exact[index]
        if provider == "codex":
            if token == "--model" and index + 1 < len(exact):
                value = exact[index + 1]
                if _MODEL_TOKEN.fullmatch(value) is None:
                    raise ValueError("invalid launch flags")
                model = value
                index += 2
                continue
            if token == "-c" and index + 1 < len(exact):
                matched = re.fullmatch(
                    r'model_reasoning_effort="?(low|medium|high|xhigh|max)"?',
                    exact[index + 1],
                )
                if matched is None:
                    raise ValueError("invalid launch flags")
                effort = matched.group(1)
                index += 2
                continue
            if token == "--sandbox" and index + 1 < len(exact):
                if exact[index + 1] not in _CODEX_SANDBOXES:
                    raise ValueError("invalid launch flags")
                index += 2
                continue
            raise ValueError("invalid launch flags")

        if token == "-p":
            index += 1
            continue
        if token == "--model" and index + 1 < len(exact):
            value = exact[index + 1]
            if _MODEL_TOKEN.fullmatch(value) is None:
                raise ValueError("invalid launch flags")
            model = value
            index += 2
            continue
        if token == "--effort" and index + 1 < len(exact):
            value = exact[index + 1]
            if value not in EFFORT_ORDER:
                raise ValueError("invalid launch flags")
            effort = value
            index += 2
            continue
        if token in {"--input-format", "--output-format"} and index + 1 < len(exact):
            if exact[index + 1] not in _CLAUDE_IO_FORMATS:
                raise ValueError("invalid launch flags")
            index += 2
            continue
        if token == "--permission-mode" and index + 1 < len(exact):
            if exact[index + 1] not in _CLAUDE_PERMISSION_MODES:
                raise ValueError("invalid launch flags")
            index += 2
            continue
        if token in {
            "--tools", "--allowedTools", "--allowed-tools",
            "--disallowedTools", "--disallowed-tools",
        } and index + 1 < len(exact):
            value = exact[index + 1]
            if not (token == "--tools" and value == "") and _CLAUDE_TOOL_LIST.fullmatch(value) is None:
                raise ValueError("invalid launch flags")
            index += 2
            continue
        if token == "--setting-sources" and index + 1 < len(exact):
            if exact[index + 1] != "user":
                raise ValueError("invalid launch flags")
            index += 2
            continue
        raise ValueError("invalid launch flags")
    return exact, model, effort



def validate_sdk_execution(
    value: object, *, provider: object, model: object, effort: object
) -> dict[str, object]:
    """Validate selected SDK configuration, not observed execution or authority.

    The existing ledger schema owns the shape. Provider adapters and result
    parsers reuse this callable rather than copying its validation. Native SDK
    availability, current permissions and process settlement remain other owners.
    """
    schema = AGENT_RUN_SCHEMA["properties"]["sdkExecution"]
    if (type(value) is not dict or not set(schema["required"]) <= set(value)
        or not set(value) <= set(schema["properties"])):
        raise ValueError("sdkExecution requires its exact versioned fields")
    revision = next((branch for branch in schema["oneOf"]
                     if type(value["schemaVersion"]) is int
                     and value["schemaVersion"] == branch["properties"]["schemaVersion"]["const"]), None)
    if (revision is None or not set(revision.get("required", [])) <= set(value)
        or any(name in value for name, rule in revision["properties"].items() if rule is False)):
        raise ValueError("sdkExecution requires its exact versioned fields")
    # The observed Copilot profile omits versions not observed by its SDK.
    # Keep historical providers' version requirements owned by the same schema.
    if revision is not None and "if" in revision:
        matches = all(value.get(name) == rule.get("const")
                      for name, rule in revision["if"]["properties"].items())
        conditional = revision.get("then" if matches else "else", {})
        if not set(conditional.get("required", [])) <= set(value):
            raise ValueError("sdkExecution requires its exact versioned fields")
    for name, rules in schema["properties"].items():
        if name not in value:
            continue
        field = value[name]
        if "const" in rules and (type(field) is not type(rules["const"]) or field != rules["const"]):
            raise ValueError(f"sdkExecution {name} is unsupported")
        if "enum" in rules and not any(type(field) is type(allowed) and field == allowed for allowed in rules["enum"]):
            raise ValueError(f"sdkExecution {name} is unsupported")
        if rules.get("type") == "string" and (
            type(field) is not str
            or not rules["minLength"] <= len(field) <= rules["maxLength"]
            or re.fullmatch(rules["pattern"], field, re.ASCII) is None
        ):
            raise ValueError(f"sdkExecution {name} must be one safe domain token")
    supported_binding = (
        (provider, value["adapter"], value["sandboxMode"], value["approvalPolicy"])
        in (
            ("codex", "openai-codex", "read-only", "deny_all"),
            ("codex", "openai-codex", "workspace-write", "deny_all"),
            ("claude", "claude-agent-sdk", "tool-restricted-read-only", "deny_unadmitted"),
            ("copilot", "microsoft-copilot-sdk", "tool-restricted-read-only", "deny_all"),
            ("copilot", "microsoft-copilot-sdk", "tool-restricted-workspace-write", "deny_unadmitted"),
            ("claude", "claude-agent-sdk", "tool-restricted-workspace-write", "deny_unadmitted"),
        )
    )
    if not supported_binding or value["model"] != model or value["effort"] != effort:
        raise ValueError("sdkExecution must bind the declared provider, model, effort and adapter controls")
    writing = value["sandboxMode"] in {"workspace-write", "tool-restricted-workspace-write"}
    if writing != ("writeWorkspaceSha256" in value) or (writing and value["schemaVersion"] not in {1, 2}):
        raise ValueError("sdkExecution workspace binding does not match its sandbox")
    if value["schemaVersion"] in {3, 5} and (
        (provider != "codex" and not (provider in {"copilot", "claude"} and value["schemaVersion"] == 5))
        or value["outerBudgetBinding"] == value["innerBudgetBinding"]
    ):
        raise ValueError("coordination inference requires a supported scoped provider and distinct turn reservations")
    if {"continuationSourceSha256", "forkSourceSha256"} <= value.keys():
        raise ValueError("native context source modes are mutually exclusive")
    persistent=(value.get("schemaVersion")==5 and value.get("decisionSessionMode")=="native-persistent" and "childAssignmentSha256" in value)
    fresh = (value.get("schemaVersion") == 5 and "childAssignmentSha256" in value
             and "childDecisionContextSha256" in value and "decisionSessionMode" not in value
             and not {"continuationSourceSha256", "forkSourceSha256"} & value.keys())
    if {"decisionSessionMode", "childAssignmentSha256", "childDecisionContextSha256"} & value.keys():
        if not (fresh or (persistent and "childDecisionContextSha256" not in value)):
            raise ValueError("scoped child decision requires exact fresh or persistent assignment binding")
    if {"continuationSourceSha256", "forkSourceSha256"} & value.keys():
        codex_context = (provider == "codex" and value["sandboxMode"] == "read-only"
                         and (value["schemaVersion"] in {1, 2} or persistent)
                         and not (persistent and "forkSourceSha256" in value))
        copilot_context = (provider == "copilot" and value["sandboxMode"] == "tool-restricted-read-only"
                           and "forkSourceSha256" not in value
                           and (value["schemaVersion"] in {1, 2} or persistent))
        claude_context = (provider == "claude" and value["sandboxMode"] == "tool-restricted-read-only"
                          and "forkSourceSha256" not in value
                          and (value["schemaVersion"] in {1, 2} or persistent))
        if not (codex_context or copilot_context or claude_context):
            raise ValueError("continuation metadata requires a supported read-only native context")
    if value["schemaVersion"] in {3, 5} and value["operationKind"] != {
        3: "coordination-inference", 5: "scoped-child-coordination"}[value["schemaVersion"]]:
        raise ValueError("coordination operation kind does not match selected schema")
    return dict(value)


def _validate_sdk_event(event: Mapping[str, object], errors: list[str]) -> None:
    """Receive supported SDK routes through the existing event owner only."""
    run_id = event.get("runId")
    if "sdkExecution" not in event and event.get("actualExecutionPath") != "direct-external-sdk":
        return
    try:
        validate_sdk_execution(
            event.get("sdkExecution"), provider=event.get("provider"),
            model=event.get("model"), effort=event.get("effort"),
        )
    except ValueError as exc:
        fail(errors, f"{run_id}: {exc}")
    selected = event.get("sdkExecution")
    if event.get("provider") == "copilot" and type(selected) is dict and selected.get("schemaVersion") != 5:
        try:
            import provider_prompt
            _roles, reviewers, workers, _unsupported = provider_prompt._external_role_taxonomy()
            lane = event.get("executionRole")
            valid_role = ((lane == "consultant" and event.get("assignedRole") == "consultant"
                           and event.get("gate") == "none")
                          or (lane == "external-reviewer" and event.get("assignedRole") in reviewers)
                          or (lane == "external-worker" and event.get("assignedRole") in workers
                              and event.get("gate") == "none"
                              and selected.get("sandboxMode") == "tool-restricted-workspace-write"))
            if selected.get("schemaVersion") != 2 or event.get("role") != lane or not valid_role:
                raise ValueError("Copilot requires selected nonauthorizing role provenance")
        except (ValueError, ImportError) as exc:
            fail(errors, f"{run_id}: {exc}")
    if type(selected) is dict and selected.get("sandboxMode") in {"workspace-write", "tool-restricted-workspace-write"}:
        try:
            # Reuse the canonical role owner rather than another role allowlist.
            import provider_prompt
            _roles, _reviewers, workers, _unsupported = provider_prompt._external_role_taxonomy()
            if (selected.get("schemaVersion") != 2
                    or event.get("executionRole") != "external-worker"
                    or event.get("role") != "external-worker"
                    or event.get("assignedRole") not in workers
                    or event.get("gate") != "none"):
                raise ValueError("workspace-write requires selected worker provenance and gate none")
        except (ValueError, ImportError) as exc:
            fail(errors, f"{run_id}: {exc}")
    if type(selected) is dict and ({"continuationSourceSha256", "forkSourceSha256"} & selected.keys()):
        scoped=(selected.get("schemaVersion")==5 and selected.get("decisionSessionMode")=="native-persistent" and "forkSourceSha256" not in selected
            and event.get("executionRole")=="main" and event.get("assignedRole")=="lead")
        consultant=(selected.get("schemaVersion")==2 and event.get("executionRole")=="consultant" and event.get("assignedRole")=="consultant")
        if not (scoped or consultant) or event.get("gate") != "none":
            fail(errors, f"{run_id}: continuation requires selected Consultant provenance")
    if type(selected) is dict and selected.get("schemaVersion") in {3, 5}:
        if any(event.get(k) != expected for k, expected in
               (("role", "lead"), ("executionRole", "main"),
                ("assignedRole", "lead"), ("gate", "none"))):
            fail(errors, f"{run_id}: coordination inference requires its nonauthorizing main/lead operation binding")
    if event.get("schemaVersion") != 2 or event.get("actualExecutionPath") != "direct-external-sdk":
        fail(errors, f"{run_id}: sdkExecution requires the V2 direct-external-sdk route")
    if event.get("eventKind") not in ("launch", "terminal"):
        fail(errors, f"{run_id}: sdkExecution requires a launch/terminal pair")
    if "launchFlags" in event:
        fail(errors, f"{run_id}: sdkExecution forbids fabricated launchFlags")
    for field in ("assignedRole", "artifactIdentity", "externalDispatchId", "externalEvidenceRunId", "effortMappingLoss"):
        if not isinstance(event.get(field), str) or not event[field].strip():
            fail(errors, f"{run_id}: sdkExecution requires {field}")
    if event.get("externalDispatchId") == event.get("externalEvidenceRunId"):
        fail(errors, f"{run_id}: SDK dispatch and terminal identities must be distinct")
    if event.get("eventKind") == "launch":
        if event.get("externalDispatchId") != run_id:
            fail(errors, f"{run_id}: SDK launch runId must equal externalDispatchId")
        if event.get("status") != "running" or event.get("gate") != "none":
            fail(errors, f"{run_id}: SDK launch requires running status and gate none")
        if event.get("externalEvidenceRunId") == run_id:
            fail(errors, f"{run_id}: SDK launch and terminal identities must be distinct")
        for field in ("terminalClass", "authorizing", "closesRunIds", "closerRunId", "targetTuple"):
            if field in event:
                fail(errors, f"{run_id}: SDK launch forbids terminal authority field {field}")
    elif event.get("eventKind") == "terminal":
        if event.get("launchRunId") != event.get("externalDispatchId"):
            fail(errors, f"{run_id}: SDK terminal launchRunId must equal externalDispatchId")
        if event.get("status") not in ("completed", "revise", "blocked", "cancelled"):
            fail(errors, f"{run_id}: SDK terminal requires terminal status")
        if event.get("terminalClass") != "external-nonauthorizing":
            fail(errors, f"{run_id}: SDK terminal requires external-nonauthorizing")
        if event.get("authorizing") is not False or event.get("closesRunIds") != []:
            fail(errors, f"{run_id}: SDK terminal cannot authorize or close another run")
        if event.get("externalEvidenceRunId") != run_id:
            fail(errors, f"{run_id}: SDK terminal evidence run must equal its runId")


def _kimi_empty_flags_resolved_effort(event: Mapping[str, object]) -> bool:
    return (
        event.get("provider") == "kimi"
        and event.get("launchFlags") == []
        and event.get("model") == "kimi-code/k3"
        and event.get("effort") in {"high", "max"}
    )


_paired_source_binding = None
_paired_validator_module = None
_PAIRED_LIFECYCLE_LOCK = threading.RLock()


def load_lifecycle_owner():
    global _LIFECYCLE_OWNER
    binding = _paired_source_binding
    if binding is not None:
        binding.assert_current()
        with _PAIRED_LIFECYCLE_LOCK:
            binding.assert_current()
            if _LIFECYCLE_OWNER is not None:
                return _LIFECYCLE_OWNER
            # Each paired generation owns its registration, including concurrent
            # scopes. The lifecycle module captures this exact identity at import.
            name = f"work_item_lifecycle_owner_for_validation_{id(_PAIRED_LIFECYCLE_LOCK):x}"
            owner_path = Path(__file__).with_name("mutate-work-item.py")
            spec = importlib.util.spec_from_file_location(name, owner_path)
            if spec is None or spec.loader is None:
                raise RuntimeError(f"Unable to load lifecycle owner from {owner_path}")
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            try:
                spec.loader.exec_module(module)
                binding.assert_current()
                module._paired_source_binding = binding
                module._paired_validator_module = _paired_validator_module
                _LIFECYCLE_OWNER = module
            except BaseException:
                if sys.modules.get(name) is module:
                    del sys.modules[name]
                raise
            return module
    if _LIFECYCLE_OWNER is not None:
        return _LIFECYCLE_OWNER
    owner_path = Path(__file__).with_name("mutate-work-item.py")
    spec = importlib.util.spec_from_file_location(
        "work_item_lifecycle_owner_for_validation",
        owner_path,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load lifecycle owner from {owner_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _LIFECYCLE_OWNER = module
    return module


def load_solution_attempt_owner():
    global _SOLUTION_ATTEMPT_OWNER
    if _SOLUTION_ATTEMPT_OWNER is not None:
        return _SOLUTION_ATTEMPT_OWNER
    owner_path = Path(__file__).with_name("solution_attempt") / "reducer.py"
    spec = importlib.util.spec_from_file_location(
        "solution_attempt_reducer_for_validation",
        owner_path,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load solution-attempt owner from {owner_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _SOLUTION_ATTEMPT_OWNER = module
    return module


def load_review_loop_owner():
    name = "review_loop_owner_for_validation"
    if name not in sys.modules:
        owner_path = Path(__file__).with_name("review_loop_state.py")
        spec = importlib.util.spec_from_file_location(name, owner_path)
        if spec is None or spec.loader is None:
            raise ValueError("C3-source-contract: actual L normalization owner unavailable")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


def staged_status_fields(text: str) -> dict[str, str] | None:
    """Return lifecycle-owner parsed fields only for an explicit staged V1 status."""
    fields = load_lifecycle_owner()._parse_fields(text)
    return fields if fields.get("template") == STAGED_TEMPLATE else None


def is_staged_status(text: str) -> bool:
    return staged_status_fields(text) is not None


def validate_staged_status(text: str, errors: list[str]) -> None:
    """Validate staged V1 through the lifecycle owner; do not duplicate its field contract."""
    lifecycle = load_lifecycle_owner()
    try:
        lifecycle._validate_active_status_bytes(text.encode("utf-8"))
    except lifecycle.LifecycleError as exc:
        fail(errors, str(exc))


def is_quick_fix_status(text: str) -> bool:
    document = split_status_document(text)
    if document is None:
        return False
    frontmatter_lines, _ = document
    for line in frontmatter_lines:
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        if key.strip().lower() == "template" and value.strip() == QUICK_FIX_TEMPLATE:
            return True
    return False


def is_quick_fix_status_candidate(text: str) -> bool:
    if is_quick_fix_status(text):
        return True
    document = split_status_document(text)
    if document is None:
        return False
    _, body_lines = document
    recovery_fields = {
        QUICK_FIX_RECOVERY_FIELD_BY_CASEFOLD[match.group(1).casefold()]
        for line in body_lines
        if (match := QUICK_FIX_FACT_RE.fullmatch(line)) is not None
    }
    if all(field in recovery_fields for field in QUICK_FIX_RECOVERY_FIELDS):
        return True
    if any(section in text for section in FULL_STATUS_SECTIONS):
        return False
    return bool(recovery_fields)


def split_status_document(text: str) -> tuple[list[str], list[str]] | None:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return lines[1:index], lines[index + 1 :]
    return None


def validate_quick_fix_status(text: str, errors: list[str]) -> None:
    document = split_status_document(text)
    if document is None:
        fail(errors, "quick-fix status.md must contain closed frontmatter")
        return
    frontmatter_lines, body_lines = document

    lifecycle: dict[str, list[str]] = {}
    for line in frontmatter_lines:
        if not line.strip():
            continue
        if ":" not in line:
            fail(errors, f"quick-fix status.md unexpected frontmatter content: {line.strip()}")
            continue
        key, value = line.split(":", 1)
        lifecycle.setdefault(key.strip().lower(), []).append(value.strip())

    for field in QUICK_FIX_LIFECYCLE_FIELDS:
        values = lifecycle.get(field, [])
        if not values or not values[0]:
            fail(errors, f"quick-fix status.md missing lifecycle field: {field}")
        if len(values) > 1:
            fail(errors, f"quick-fix status.md duplicate lifecycle field: {field}")
    for field in lifecycle:
        if field not in QUICK_FIX_LIFECYCLE_FIELDS:
            fail(errors, f"quick-fix status.md unexpected lifecycle field: {field}")

    template_values = lifecycle.get("template", [])
    if len(template_values) == 1 and template_values[0] != QUICK_FIX_TEMPLATE:
        fail(errors, f"quick-fix status.md lifecycle field template must be {QUICK_FIX_TEMPLATE}")
    status_values = lifecycle.get("status", [])
    if len(status_values) == 1 and status_values[0] != "active":
        fail(errors, "quick-fix status.md lifecycle field status must be active")

    recovery: dict[str, list[str]] = {}
    for line in body_lines:
        if not line.strip():
            continue
        match = QUICK_FIX_FACT_RE.fullmatch(line)
        if match is None:
            fail(errors, f"quick-fix status.md unexpected nonblank content: {line.strip()}")
            continue
        field = QUICK_FIX_RECOVERY_FIELD_BY_CASEFOLD[match.group(1).casefold()]
        recovery.setdefault(field, []).append(match.group(2).strip())

    for field in QUICK_FIX_RECOVERY_FIELDS:
        values = recovery.get(field, [])
        if not values or not values[0]:
            fail(errors, f"quick-fix status.md missing recovery field: {field}")
        if len(values) > 1:
            fail(errors, f"quick-fix status.md duplicate recovery field: {field}")


class DuplicateJsonKeyError(ValueError):
    pass


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateJsonKeyError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _json_depth(value: object) -> int:
    maximum = 0
    stack: list[tuple[object, int]] = [(value, 0)]
    while stack:
        current, depth = stack.pop()
        maximum = max(maximum, depth)
        if maximum > MAX_JSON_NESTING_DEPTH:
            return maximum
        if isinstance(current, dict):
            stack.extend((item, depth + 1) for item in current.values())
        elif isinstance(current, list):
            stack.extend((item, depth + 1) for item in current)
    return maximum


def decode_json_object(
    raw: str | bytes,
    *,
    source: str,
    maximum_chars: int | None = None,
    maximum_bytes: int | None = None,
) -> dict:
    """Canonical bounded strict decoder for ledger and CLI JSON objects."""

    if maximum_chars is not None and len(raw) > maximum_chars:
        raise ValueError(f"{source}: JSON exceeds maximum length {maximum_chars}")
    if maximum_bytes is not None:
        raw_bytes = raw if isinstance(raw, bytes) else raw.encode("utf-8")
        if len(raw_bytes) > maximum_bytes:
            raise ValueError(
                f"{source}: JSON exceeds maximum raw UTF-8 length {maximum_bytes} bytes"
            )
        raw = raw_bytes
    try:
        value = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
    except DuplicateJsonKeyError as exc:
        raise ValueError(f"{source}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{source}: invalid JSON: {exc.msg}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"{source}: invalid UTF-8 JSON") from exc
    except RecursionError as exc:
        raise ValueError(f"{source}: JSON nesting exceeds parser limit") from exc
    if _json_depth(value) > MAX_JSON_NESTING_DEPTH:
        raise ValueError(f"{source}: JSON nesting exceeds parser limit")
    if not isinstance(value, dict):
        raise ValueError(f"{source}: JSON value must be an object")
    return value


@dataclass(frozen=True)
class LedgerResourceBudgetV1:
    """Finite acquisition allowance, never ledger validity or execution authority."""

    max_events: int
    max_ledger_bytes: int

    def __post_init__(self):
        for name in ("max_events", "max_ledger_bytes"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"WI-LEDGER-RESOURCE-INVALID: {name} must be a positive finite integer")


@dataclass(frozen=True)
class LedgerResourceDemandV1:
    selected_identity: str
    selected_sha256: str
    selected_events: int
    selected_byte_length: int
    required_events: int
    required_bytes: int
    participant_bindings: tuple[tuple[str, str, int, int], ...] = ()


def resolve_ledger_resource_budget(
    max_events=None, max_ledger_bytes=None, *, demand=None, managed=False,
) -> LedgerResourceBudgetV1:
    """Check a concrete pair/demand; no-input omission retains diagnostic limits."""
    if (max_events is None) != (max_ledger_bytes is None):
        raise ValueError("WI-LEDGER-RESOURCE-INVALID: supply both ledger resource values")
    if demand is not None and any(type(value) is not int or value < 0
            for value in (demand.required_events, demand.required_bytes)):
        raise ValueError("WI-LEDGER-RESOURCE-INVALID: invalid demand")
    if max_events is None:
        if demand is not None:
            max_events = max(1, demand.required_events)
            max_ledger_bytes = max(1, demand.required_bytes)
        elif managed:
            raise ValueError("WI-LEDGER-RESOURCE-MISSING: managed entry requires finite resource admission")
        else:
            max_events, max_ledger_bytes = MAX_LEDGER_EVENTS, _JSONL_SCHEMA["maxLedgerBytes"]
    budget = LedgerResourceBudgetV1(max_events, max_ledger_bytes)
    if demand is not None:
        required_events, required_bytes = demand.required_events, demand.required_bytes
        if required_events > budget.max_events or required_bytes > budget.max_ledger_bytes:
            raise ValueError(
                "WI-LEDGER-RESOURCE-INCOMPLETE: admitted operation requires "
                f"{required_events} events/{required_bytes} bytes; allowance is "
                f"{budget.max_events} events/{budget.max_ledger_bytes} bytes"
            )
    return budget


def _ledger_resource_budget(value=None) -> LedgerResourceBudgetV1:
    if value is None:
        return resolve_ledger_resource_budget()
    # Paired owners load this module under distinct aliases. Validate primitive
    # fields instead of requiring dataclass identity across those module loads.
    try:
        return resolve_ledger_resource_budget(value.max_events, value.max_ledger_bytes)
    except AttributeError as exc:
        raise ValueError("WI-LEDGER-RESOURCE-INVALID: finite primitive fields are required") from exc


def _operation_ledger_resource_budget(value=None):
    """Internal omission inherits an already-held lifecycle operation pair."""
    if value is not None:
        return _ledger_resource_budget(value)
    owner = _LIFECYCLE_OWNER
    if owner is None:
        return None
    try:
        value = owner.ledger_resource_budget_for_current_operation(value)
    except owner.LifecycleError as exc:
        raise ValueError(f"{exc.failure_id}: {exc}") from exc
    return _ledger_resource_budget(value) if value is not None else None


def _read_ledger_image(path, ledger_resource_budget=None, *, source_bytes=None):
    """Bound the actual opened input before allocation, including supplied captures."""
    budget = _operation_ledger_resource_budget(ledger_resource_budget)
    snapshot = None
    if source_bytes is None:
        if isinstance(path, _CapturedHistoryPath):
            source_bytes = path.read_bytes()  # Already identity-bound immutable capture.
        else:
            owner = load_lifecycle_owner()
            try:
                snapshot = owner._capture_file_snapshot(
                    path, failure_id="WI-LEDGER-RESOURCE-DRIFT", ledger_resource_budget=budget,
                    maximum_bytes=None,
                )
                source_bytes = snapshot.data
            except owner.LifecycleError as exc:
                raise ValueError(f"{exc.failure_id}: {exc}") from exc
            except OSError as exc:
                raise ValueError(f"WI-LEDGER-RESOURCE-DRIFT: cannot acquire selected ledger snapshot: {exc}") from exc
    if not isinstance(source_bytes, bytes):
        raise ValueError("WI-LEDGER-RESOURCE-INVALID: selected capture must be bytes")
    if budget is not None and len(source_bytes) > budget.max_ledger_bytes:
        raise ValueError(
            f"WI-LEDGER-RESOURCE-INCOMPLETE: ledger exceeds admitted byte allowance "
            f"{budget.max_ledger_bytes}: {path}"
        )
    return source_bytes, snapshot


def read_ledger_bytes(path, ledger_resource_budget=None, *, source_bytes=None) -> bytes:
    """Read the selected bounded image through the existing capture owner."""
    return _read_ledger_image(path, ledger_resource_budget, source_bytes=source_bytes)[0]


def inspect_ledger_resource_demand(
    path, ledger_resource_budget, *, source_bytes=None, known_row_bytes=(),
    unknown_terminal_rows=0, physical_lines=False, expected_sha256=None,
    participants=None, byte_participants=None,
) -> LedgerResourceDemandV1:
    """Census a finitely acquired selected image and the caller's admitted batch.

    No event list, policy from rows, reservation, or historical authority is
    produced. Known rows use their exact serialized bytes; unknown genuine
    terminals use the unchanged line protocol bound, not every old open launch.
    """
    budget = _operation_ledger_resource_budget(ledger_resource_budget)
    if type(unknown_terminal_rows) is not int or unknown_terminal_rows < 0:
        raise ValueError("WI-LEDGER-RESOURCE-INVALID: invalid terminal headroom")
    if source_bytes is None and not isinstance(path, _CapturedHistoryPath):
        owner = load_lifecycle_owner()
        try:
            capture = owner._capture_file_snapshot(
                path, failure_id="WI-LEDGER-RESOURCE-DRIFT",
                maximum_bytes=None, ledger_resource_budget=budget, require_single_link=True,
            )
        except owner.LifecycleError as exc:
            raise ValueError(f"{exc.failure_id}: {exc}") from exc
        source_bytes = capture.data
    raw = read_ledger_bytes(path, budget, source_bytes=source_bytes)
    selected_digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and selected_digest != expected_sha256:
        raise ValueError("WI-LEDGER-RESOURCE-DRIFT: selected image changed")
    selected = {str(path): raw}
    if participants is not None:
        for identity, image in participants.items():
            if identity in selected and selected[identity] != image:
                raise ValueError("WI-LEDGER-RESOURCE-DRIFT: conflicting participant image")
            selected[identity] = image
    bindings = []
    total_bytes = total_events = 0
    for identity, image in selected.items():
        image = read_ledger_bytes(identity, budget, source_bytes=image)
        total_bytes += len(image)
        if budget is not None and total_bytes > budget.max_ledger_bytes:
            raise ValueError("WI-LEDGER-RESOURCE-INCOMPLETE: participant bytes exceed allowance")
        try:
            with io.StringIO(image.decode("utf-8", errors="strict"), newline="") as stream:
                count = sum(1 for line in stream if physical_lines or line.strip())
        except UnicodeError as exc:
            raise ValueError("WI-LEDGER-RESOURCE-INVALID: census input is not UTF-8") from exc
        total_events += count
        if budget is not None and total_events > budget.max_events:
            raise ValueError("WI-LEDGER-RESOURCE-INCOMPLETE: charged rows exceed allowance")
        bindings.append((identity, hashlib.sha256(image).hexdigest(), count, len(image)))
    # Historical wire inputs are acquired byte evidence for this selection;
    # their events are already charged by the complete effective ledger group.
    if byte_participants is not None:
        for identity, image in byte_participants.items():
            if identity in selected:
                raise ValueError("WI-LEDGER-RESOURCE-INVALID: participant has two charge roles")
            image = read_ledger_bytes(identity, budget, source_bytes=image)
            total_bytes += len(image)
            if budget is not None and total_bytes > budget.max_ledger_bytes:
                raise ValueError("WI-LEDGER-RESOURCE-INCOMPLETE: participant bytes exceed allowance")
            bindings.append((identity, hashlib.sha256(image).hexdigest(), 0, len(image)))
    if not isinstance(known_row_bytes, Sequence):
        raise ValueError("WI-LEDGER-RESOURCE-INVALID: known rows must be a finite sequence")
    if budget is not None and len(known_row_bytes) + unknown_terminal_rows > budget.max_events:
        raise ValueError("WI-LEDGER-RESOURCE-INCOMPLETE: admitted batch exceeds event allowance")
    writes = tuple(known_row_bytes)
    for row in writes:
        if not isinstance(row, bytes) or not row:
            raise ValueError("WI-LEDGER-RESOURCE-INVALID: known row violates line protocol")
        body = row[:-2] if row.endswith(b"\r\n") else row[:-1] if row.endswith(b"\n") else row
        if not body or len(body) > MAX_LEDGER_LINE_BYTES:
            raise ValueError("WI-LEDGER-RESOURCE-INVALID: known row violates line protocol")
        if b"\n" in body or b"\r" in body:
            raise ValueError("WI-LEDGER-RESOURCE-INVALID: known row must be one physical record")
    separator = int(bool(raw) and not raw.endswith(b"\n") and bool(writes or unknown_terminal_rows))
    required_bytes = total_bytes + separator + sum(len(row) + (not row.endswith(b"\n")) for row in writes)
    required_bytes += unknown_terminal_rows * (MAX_LEDGER_LINE_BYTES + 2)
    return LedgerResourceDemandV1(
        str(path), selected_digest, next(row[2] for row in bindings if row[0] == str(path)),
        len(raw), total_events + len(writes) + unknown_terminal_rows, required_bytes, tuple(bindings),
    )


def add_ledger_resource_arguments(parser, *, suppress_defaults=False):
    default = argparse.SUPPRESS if suppress_defaults else None
    parser.add_argument("--ledger-max-events", type=int, default=default,
                        help="Explicit finite operation event cap; omission derives admission from selected input and effects")
    parser.add_argument("--ledger-max-bytes", type=int, default=default,
                        help="Finite ledger byte allowance; supply with --ledger-max-events")


def load_jsonl(
    path: Path,
    errors: list[str],
    raw_metadata: list[dict[str, object]] | None = None,
    source_bytes: bytes | None = None,
    *, ledger_acquisition_complete_out: list[bool] | None = None,
    ledger_resource_budget=None,
) -> list[dict]:
    if ledger_acquisition_complete_out is not None:
        ledger_acquisition_complete_out.append(False)
    complete = True
    if source_bytes is None and not path.exists():
        fail(errors, f"missing ledger: {path}")
        return []
    events: list[dict] = []
    try:
        ledger_resource_budget = _operation_ledger_resource_budget(ledger_resource_budget)
        source_bytes = read_ledger_bytes(path, ledger_resource_budget, source_bytes=source_bytes)
        budget = (_ledger_resource_budget(ledger_resource_budget) if ledger_resource_budget is not None else
                  resolve_ledger_resource_budget(demand=inspect_ledger_resource_demand(
                      path, None, source_bytes=source_bytes)))
    except (OSError, ValueError) as exc:
        fail(errors, f"cannot read ledger: {path}: {exc}")
        return []
    charged_rows = 0
    try:
        stream = io.StringIO(source_bytes.decode("utf-8", errors="strict"), newline="")
    except UnicodeDecodeError as exc:
        fail(errors, f"cannot read ledger: {path}: {exc}")
        return []
    with stream:
        line_no = 0
        while True:
            raw = stream.readline(MAX_LEDGER_LINE_CHARS + 2)
            if raw == "":
                break
            line_no += 1
            if raw.strip():
                charged_rows += 1
                if charged_rows > budget.max_events:
                    fail(errors, f"WI-LEDGER-RESOURCE-INCOMPLETE: ledger exceeds bounded event count {budget.max_events}: {path}")
                    complete = False
                    events.clear()
                    if raw_metadata is not None:
                        raw_metadata.clear()
                    break
            complete_line = raw.endswith("\n")
            line = raw.rstrip("\r\n")
            if len(line) > MAX_LEDGER_LINE_CHARS or (
                not complete_line and len(raw) > MAX_LEDGER_LINE_CHARS
            ):
                while raw and not raw.endswith("\n"):
                    raw = stream.readline(MAX_LEDGER_LINE_CHARS + 2)
                fail(errors, f"{path}:{line_no}: event exceeds bounded line length")
                complete = False
                continue
            if not line.strip():
                continue
            try:
                event = decode_json_object(
                    line,
                    source=f"{path}:{line_no}",
                    maximum_bytes=MAX_LEDGER_LINE_BYTES,
                )
            except ValueError as exc:
                fail(errors, str(exc))
                complete = False
                continue
            events.append(event)
            if raw_metadata is not None:
                if raw.endswith("\r\n"):
                    digest_text = raw[:-2]
                elif raw.endswith("\n"):
                    digest_text = raw[:-1]
                else:
                    digest_text = raw
                raw_metadata.append(
                    {
                        "line": line_no,
                        "sha256": hashlib.sha256(digest_text.encode("utf-8")).hexdigest(),
                        "bytes": len(digest_text.encode("utf-8")),
                    }
                )
    if not events and complete:
        fail(errors, f"ledger has no events: {path}")
    if ledger_acquisition_complete_out is not None:
        ledger_acquisition_complete_out[-1] = complete
    return events


@dataclass(frozen=True)
class CapturedHistoryFileV1:
    """An original repository-relative locator and its real captured postimage.

    The lifecycle owner supplies CapturedFileSnapshot; the snapshot may now live
    at a custody destination. Original locators never become filesystem reads.
    """

    original_path: str
    snapshot: object
    byte_length: int
    sha256: str


@dataclass(frozen=True)
class HistoricalLedgerCriteriaV1:
    """Root-accepted original requirements, bound to acquired evidence.

    This is an input contract, not a criterion inferred from source shape. The
    lifecycle/acceptance owner establishes the meaning of the referenced bytes;
    V authenticates their acquisition and applies the selected existing owner.
    """

    criteria_reference: str
    acquisition_reference: str
    ledger_required: bool
    owner_contract: Literal["current", "archive"]


@dataclass(frozen=True)
class CapturedWorkItemHistoryBindingV1:
    repository_root: Path
    work_item: str
    original_source_path: str
    original_item_base: str
    original_ledger_path: str
    criteria: HistoricalLedgerCriteriaV1
    files: tuple[CapturedHistoryFileV1, ...]
    absent_paths: tuple[str, ...]
    directory_members: Mapping[str, tuple[str, ...]]
    acquired_input: object | None = None


class _CapturedHistoryPath:
    """Read-only original-path acquisition port over an exact captured selection.

    It is not a disk directory, a new ledger parser, or a fallback to present
    filesystem state. Every read and absence comes from the supplied selection.
    """

    def __init__(self, binding: CapturedWorkItemHistoryBindingV1, path: Path,
                 acquisition_failures=None) -> None:
        self.binding, self.path = binding, path
        self.acquisition_failures = [] if acquisition_failures is None else acquisition_failures

    def _at(self, path: Path):
        return _CapturedHistoryPath(self.binding, path, self.acquisition_failures)

    def _acquire(self, operation, path=None, *args, **kwargs):
        try:
            method = getattr(self.binding.acquired_input, operation)
            return method(*args, **kwargs) if path is None else method(path, *args, **kwargs)
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            # A missing metadata leaf is an actual proved absence used by the
            # owner's optional-location probes, not a failed required read.
            if not (operation in {"metadata", "current_native_metadata"} and isinstance(exc, FileNotFoundError)):
                locator = self.binding.repository_root if path is None else path
                cause = (operation, locator.relative_to(self.binding.repository_root).as_posix(),
                         getattr(exc, "failure_id", "WI-LEGACY-COMPLETION-HISTORY"), str(exc))
                if cause not in self.acquisition_failures:
                    self.acquisition_failures.append(cause)
            raise

    @property
    def repository_root(self):
        return self.binding.repository_root

    @property
    def owner_input(self):
        return self.binding.acquired_input

    def _settled_origin(self):
        return load_lifecycle_owner()._settled_history_input(self.owner_input)

    def origin_entry(self, path):
        return self._acquire("origin_entry", path)

    def current_native_metadata(self, path):
        return self._acquire("current_native_metadata", path)

    def current_capture(self, snapshot):
        return self._acquire("current_capture", None, snapshot)

    @property
    def files(self):
        return self.binding.acquired_input.files

    @property
    def directories(self):
        return self.binding.acquired_input.directories

    def verify(self):
        return self._acquire("verify")

    def metadata(self, path):
        if self._settled_origin() is not None:
            return self.current_native_metadata(path)
        return self._acquire("metadata", path)

    def children(self, path):
        return self._acquire("children", path)

    def matching_children(self, path, pattern):
        return self._acquire("matching_children", path, pattern)

    def file_snapshot(self, path, **kwargs):
        return self._acquire("file_snapshot", path, **kwargs)

    def validator_path(self, path, validator):
        # The consumer may load the same V source under a distinct module name.
        # Bind its cursor to this exact selection, without reacquiring disk.
        if self._settled_origin() is not None:
            if self.origin_entry(path) is None:
                raise FileNotFoundError(str(path))
        else:
            self.metadata(path)
        return validator._CapturedHistoryPath(self.binding, path, self.acquisition_failures)

    def _key(self) -> Path:
        try:
            return self.path.relative_to(self.binding.repository_root)
        except ValueError as exc:
            raise ValueError("WI-LEGACY-COMPLETION-CUSTODY: original locator escapes repository") from exc

    def __str__(self):
        return str(self.path)

    def __fspath__(self):
        raise TypeError("captured history paths must not be reacquired through the filesystem")

    def __truediv__(self, value):
        return self._at(self.path / value)

    def joinpath(self, *values):
        return self._at(self.path.joinpath(*values))

    @property
    def name(self):
        return self.binding.work_item if self._key() == Path(self.binding.original_item_base) else self.path.name

    @property
    def parent(self):
        return self._at(self.path.parent)

    @property
    def parents(self):
        return tuple(self._at(parent) for parent in self.path.parents)

    @property
    def parts(self):
        return self.path.parts

    @property
    def suffix(self):
        return self.path.suffix

    def with_suffix(self, suffix):
        return self._at(self.path.with_suffix(suffix))

    def absolute(self):
        return self

    def resolve(self):
        # Logical normalization only: the original target may no longer exist.
        return self._at(Path(os.path.abspath(self.path)))

    def relative_to(self, other):
        return self.path.relative_to(other.path if isinstance(other, _CapturedHistoryPath) else other)

    def is_relative_to(self, other):
        return self.path.is_relative_to(other.path if isinstance(other, _CapturedHistoryPath) else other)

    def as_posix(self):
        return self.path.as_posix()

    def is_absolute(self):
        return True

    def exists(self, path=None):
        return self._acquire("exists", self.path if path is None else path)

    def is_file(self):
        if self._settled_origin() is not None:
            entry = self.origin_entry(self.path)
            return entry is not None and entry.kind == "file"
        return self.exists() and stat_module.S_ISREG(self.lstat().st_mode)

    def is_dir(self):
        if self._settled_origin() is not None:
            entry = self.origin_entry(self.path)
            return entry is not None and entry.kind == "directory"
        return self.exists() and stat_module.S_ISDIR(self.lstat().st_mode)

    def is_symlink(self):
        if self._settled_origin() is not None and not self.is_file():
            return False
        return self.exists() and stat_module.S_ISLNK(self.lstat().st_mode)

    def is_junction(self):
        if self._settled_origin() is not None and not self.is_file():
            return False
        return self.exists() and bool(getattr(self.lstat(), "st_file_attributes", 0)
                                      & getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))

    def read_bytes(self):
        return self.file_snapshot(self.path).data

    def read_text(self, encoding=None, errors=None):
        return self.read_bytes().decode(encoding or "utf-8", errors or "strict")

    def lstat(self):
        return self.metadata(self.path)

    def iterdir(self):
        return iter(self._at(path) for path in self.children(self.path))

    def glob(self, pattern):
        return (self._at(path) for path in self.matching_children(self.path, pattern))

    def __eq__(self, other):
        return isinstance(other, _CapturedHistoryPath) and self.binding is other.binding and self.path == other.path

    def __hash__(self):
        return hash((id(self.binding), self.path))

    def __lt__(self, other):
        return self.path < other.path


def bind_settled_work_item_history(acquired_input):
    """Adapt the actual lifecycle-owned settled origin, never caller topology."""
    owner = load_lifecycle_owner()
    port = owner._settled_history_input(acquired_input)
    if port is None:
        raise ValueError("WI-LEGACY-COMPLETION-CUSTODY: owner-sealed settled input is required")
    port.verify()
    history = port.metadata["historyBinding"]
    criteria = history["criteria"]
    records = tuple(CapturedHistoryFileV1(path.relative_to(port.repository_root).as_posix(), row.current,
                        row.current.length, hashlib.sha256(row.current.data).hexdigest()) for path, row in port.files.items())
    return CapturedWorkItemHistoryBindingV1(port.repository_root, port.metadata["workItem"], history["originalSourcePath"],
        history["originalItemBase"], history["originalLedgerPath"],
        HistoricalLedgerCriteriaV1(criteria["criteriaReference"], criteria["acquisitionReference"],
                                   criteria["ledgerRequired"], criteria["ownerContract"]),
        records, tuple(history["absentPaths"]),
        {path.relative_to(port.repository_root).as_posix(): tuple(entry.original_path.name for entry in members)
            for path, members in port.directories.items()}, port)


def _acquire_captured_history_item(binding: CapturedWorkItemHistoryBindingV1):
    """Verify native captures once before any owner consumes the logical view."""
    failure = "WI-LEGACY-COMPLETION-HISTORY"
    if not isinstance(binding, CapturedWorkItemHistoryBindingV1):
        raise ValueError(f"{failure}: binding has an unsupported type")
    owner = load_lifecycle_owner()
    root = binding.repository_root
    if not isinstance(root, Path) or not root.is_absolute():
        raise ValueError(f"{failure}: repository root must be absolute")
    owner._validate_slug(binding.work_item)
    for value in (binding.original_source_path, binding.original_item_base, binding.original_ledger_path):
        _legacy_projection_path_parts(value, (), failure)
    source_path = PurePosixPath(binding.original_source_path)
    if (source_path.stem != binding.work_item
            and (source_path.name != "status.md" or source_path.parent.name != binding.work_item)):
        raise ValueError(f"{failure}: original source does not bind logical identity")
    criteria = binding.criteria
    if (not isinstance(criteria, HistoricalLedgerCriteriaV1)
            or type(criteria.ledger_required) is not bool
            or criteria.owner_contract not in {"current", "archive"}):
        raise ValueError(f"{failure}: original criteria are unavailable")
    port = binding.acquired_input
    if port is None or getattr(port, "repository_root", None) != root:
        raise ValueError(f"{failure}: owner-native acquired input port is unavailable")
    port.verify()
    settled = owner._settled_history_input(port)
    if settled is not None:
        expected = bind_settled_work_item_history(port)
        if (binding.work_item != expected.work_item or binding.original_source_path != expected.original_source_path
                or binding.original_item_base != expected.original_item_base or binding.original_ledger_path != expected.original_ledger_path
                or binding.criteria != expected.criteria or binding.absent_paths != expected.absent_paths
                or dict(binding.directory_members) != expected.directory_members
                or {row.original_path for row in binding.files} != {row.original_path for row in expected.files}):
            raise ValueError("WI-LEGACY-COMPLETION-CUSTODY: supplied binding differs from owner-recorded origin")
    records = {}
    for record in binding.files:
        if (not isinstance(record, CapturedHistoryFileV1)
                or not is_dataclass(record.snapshot)
                or {entry.name for entry in fields(record.snapshot)} != {entry.name for entry in fields(owner.CapturedFileSnapshot)}
                or not is_dataclass(record.snapshot.parent_chain)
                or {entry.name for entry in fields(record.snapshot.parent_chain)} != {entry.name for entry in fields(owner.CapturedPathParentChain)}
                or not isinstance(record.snapshot.path, Path) or not record.snapshot.path.is_absolute()
                or not isinstance(record.snapshot.data, bytes)
                or type(record.snapshot.require_single_link) is not bool
                or not isinstance(record.snapshot.identity, tuple) or len(record.snapshot.identity) != 2
                or any(type(value) is not int for value in record.snapshot.identity)
                or type(record.snapshot.length) is not int
                or not isinstance(record.snapshot.parent_chain.participants, tuple)
                or not record.snapshot.parent_chain.participants
                or type(record.byte_length) is not int or record.byte_length < 0
                or record.byte_length != record.snapshot.length
                or not isinstance(record.sha256, str) or SHA256_RE.fullmatch(record.sha256) is None
                or hashlib.sha256(record.snapshot.data).hexdigest() != record.sha256
                or not record.snapshot.path.is_relative_to(root)):
            raise ValueError("WI-LEGACY-COMPLETION-CUSTODY: captured file identity/bytes/locator differ")
        for participant in record.snapshot.parent_chain.participants:
            if (not isinstance(participant, tuple) or len(participant) != 2
                    or not isinstance(participant[0], Path) or not participant[0].is_absolute()
                    or not isinstance(participant[1], tuple) or len(participant[1]) != 2
                    or any(type(value) is not int for value in participant[1])):
                raise ValueError("WI-LEGACY-COMPLETION-CUSTODY: native parent capture shape differs")
        _legacy_projection_path_parts(record.original_path, (), "WI-LEGACY-COMPLETION-CUSTODY")
        key = Path(record.original_path)
        if key in records:
            raise ValueError("WI-LEGACY-COMPLETION-CUSTODY: duplicate original native locator")
        # M's producer and V's loader may import the same source under different
        # module names. Adapt the actual native capture shape, never pathname/
        # hash-only evidence, then let its existing owner verify every field.
        snapshot = owner.CapturedFileSnapshot(
            record.snapshot.path, record.snapshot.identity, record.snapshot.length, record.snapshot.data,
            owner.CapturedPathParentChain(record.snapshot.parent_chain.participants),
            record.snapshot.require_single_link,
        )
        owner._verify_captured_file(snapshot, "WI-LEGACY-COMPLETION-DRIFT")
        association = port.files.get(root / record.original_path)
        if (association is None or association.current.path != snapshot.path
                or association.current.identity != snapshot.identity or association.current.data != snapshot.data):
            raise ValueError("WI-LEGACY-COMPLETION-CUSTODY: original/current native file association differs")
        records[key] = replace(record, snapshot=snapshot)
    for reference in (binding.original_source_path, criteria.criteria_reference, criteria.acquisition_reference):
        _legacy_projection_path_parts(reference, (), failure)
        if Path(reference) not in records:
            raise ValueError(f"{failure}: required source/criteria/acquisition evidence is unavailable")
    if any(records[Path(reference)].byte_length == 0
           for reference in (criteria.criteria_reference, criteria.acquisition_reference)):
        raise ValueError(f"{failure}: original criteria/acquisition evidence is empty")
    absent = binding.absent_paths
    if not isinstance(absent, tuple):
        raise ValueError(f"{failure}: captured absence must be immutable")
    for value in absent:
        _legacy_projection_path_parts(value, (), failure)
    if len(set(Path(value) for value in absent)) != len(absent) or any(Path(value) in records for value in absent):
        raise ValueError(f"{failure}: captured absence conflicts or is unsafe")
    for value in absent:
        if port.exists(root / value):
            raise ValueError(f"{failure}: declared absence contradicts complete native member proof")
    directories = dict(binding.directory_members)
    native_directories = {Path(key) for key in directories}
    if len(native_directories) != len(directories):
        raise ValueError(f"{failure}: original directory identity is ambiguous")
    for key, members in directories.items():
        if key != ".":
            _legacy_projection_path_parts(key, (), failure)
        if Path(key) in records or Path(key) in {Path(value) for value in absent}:
            raise ValueError(f"{failure}: captured directory identity conflicts")
        proof = port.directories.get(root / key)
        actual_members = (tuple(entry.original_path.name for entry in proof) if settled is not None and proof is not None
                          else tuple(name for name, _metadata in proof.original.members) if proof is not None else None)
        if actual_members != tuple(members):
            raise ValueError(f"{failure}: directory names differ from complete owner-native proof")
        if not isinstance(members, tuple) or len(set(Path(name) for name in members)) != len(members):
            raise ValueError(f"{failure}: captured directory inventory is ambiguous")
        for name in members:
            if not isinstance(name, str) or not name or Path(name).name != name or name in {".", ".."}:
                raise ValueError(f"{failure}: captured directory member is unsafe")
            # Native complete membership is already proved by M. An unselected
            # member's bytes/descendant inventory remain unavailable, rather
            # than forcing unrelated source files into the acquisition scope.
    if Path(binding.original_item_base) not in native_directories or "." not in directories:
        raise ValueError(f"{failure}: original bases were not acquired")
    if Path(binding.original_ledger_path) not in records and Path(binding.original_ledger_path) not in {Path(value) for value in absent}:
        raise ValueError(f"{failure}: selected ledger presence/absence was not acquired")
    if criteria.owner_contract == "archive":
        parts = PurePosixPath(binding.original_item_base).parts
        if (len(parts) != 4 or parts[:2] != ("work-items", "archive")
                or re.fullmatch(r"\d{4}-\d{2}", parts[2]) is None or parts[3] != binding.work_item
                or Path(binding.original_item_base) / "closure.md" not in records):
            raise ValueError(f"{failure}: actual historical archive/closure proof is unavailable")
    # Freeze caller-owned collections before exposing them to any reducer.
    frozen = replace(binding, directory_members=MappingProxyType(directories), files=tuple(records.values()))
    return _CapturedHistoryPath(frozen, root / binding.original_item_base)


def repo_root_for(item: Path) -> Path | None:
    """The repository root that owns this work item.

    Every work item lives under `<root>/work-items/...` (active/ or
    archive/<YYYY-MM>/), so the parent of the `work-items` directory is the
    root. Returns None when the item is not under a `work-items` tree.
    """

    if isinstance(item, _CapturedHistoryPath):
        return item._at(item.binding.repository_root)
    for parent in item.resolve().parents:
        if parent.name == "work-items":
            return parent.parent
    return None


@dataclass(frozen=True)
class _ArtifactLocatorV1:
    recorded: str
    root: object
    interpretation: object
    selected: object
    links: tuple

    def qualify(self):
        if isinstance(self.selected, _CapturedHistoryPath):
            return True  # Actual captured snapshot/namespace verifiers own receiving.
        selected, links = _walk_artifact_locator(self.root, self.interpretation)
        return selected == self.selected and links == self.links


def _artifact_normalize(base, value):
    # normpath is lexical; unlike Path.resolve it never follows a supplied route.
    return Path(os.path.normpath(str(base / value)))


def _artifact_inside(root, path):
    return path == root or root in path.parents


def _walk_artifact_locator(root, initial):
    """Walk only admitted components; read a link before admitting its target."""
    if not _artifact_inside(root, initial):
        raise ValueError("escapes the work item and the repository")
    remaining = deque(initial.relative_to(root).parts)
    current, links, visited = root, [], {}
    while remaining:
        current = current / remaining.popleft()
        try:
            info = os.lstat(current)
        except (FileNotFoundError, NotADirectoryError):
            return current.joinpath(*remaining), tuple(links)
        reparse = stat_module.S_ISLNK(info.st_mode) or bool(
            getattr(info, "st_file_attributes", 0) & getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
        if not reparse:
            continue
        if not (stat_module.S_ISLNK(info.st_mode) or current.is_junction()):
            raise ValueError("escapes the supported artifact route through an opaque reparse point")
        raw = os.readlink(current)
        spelling = raw
        if raw.startswith("\\\\?\\") and len(raw) > 6 and raw[5:7] == ":\\":
            spelling = raw[4:]
        elif raw.startswith("\\??\\") and len(raw) > 6 and raw[5:7] == ":\\":
            spelling = raw[4:]
        target = Path(spelling)
        if target.drive and not target.is_absolute():
            raise ValueError("escapes the artifact namespace through a drive-relative link")
        target = _artifact_normalize(current.parent, target)
        if not _artifact_inside(root, target):
            raise ValueError("escapes the work item and the repository through an artifact link")
        state, suffix = (current, raw), tuple(remaining)
        previous = visited.setdefault(state, [])
        if any(len(suffix) >= len(old) and (not old or suffix[-len(old):] == old) for old in previous):
            raise ValueError("artifact link cycle")
        previous.append(suffix)
        links.append((current, raw))
        remaining = deque((*target.relative_to(root).parts, *remaining))
        current = root
    return current, tuple(links)


def _artifact_candidate(recorded, root, candidate):
    if isinstance(root, _CapturedHistoryPath):
        return _ArtifactLocatorV1(recorded, root, candidate, candidate, ())
    selected, links = _walk_artifact_locator(root, candidate)
    return _ArtifactLocatorV1(recorded, root, candidate, selected, links)


def _artifact_archive_locator(root, candidate, recorded):
    parts = candidate.parts
    if len(parts) < 3 or parts[:2] != ("work-items", "active"):
        return None
    archive = root / "work-items" / "archive"
    admitted = _artifact_candidate(recorded, root, archive)
    if not admitted.selected.is_dir():
        return None
    try:
        months = sorted(admitted.selected.iterdir(), key=lambda path: path.name)
    except OSError:
        return None
    for month in months:
        original_month = archive / month.name
        month_locator = _artifact_candidate(recorded, root, original_month)
        if not month_locator.selected.is_dir():
            continue
        locator = _artifact_candidate(recorded, root, original_month.joinpath(*parts[2:]))
        if locator.selected.exists():
            return locator
    return None




def _resolve_active_slug_in_archive(root: Path, candidate: Path) -> Path | None:
    locator = _artifact_archive_locator(root, candidate, candidate.as_posix())
    return locator.selected if locator is not None else None


def _select_artifact_locator(item, value):
    if not isinstance(value, str):
        raise ValueError("must be a string")
    if not value.strip():
        raise ValueError("must be a non-empty relative path")
    candidate = Path(value)
    if candidate.is_absolute() or candidate.drive or candidate.root:
        raise ValueError(f"must be a relative path: {value}")
    root = repo_root_for(item)
    if isinstance(item, _CapturedHistoryPath):
        item_root = item._at(_artifact_normalize(item.path, Path()))
        ceiling = root or item_root
        local_path = _artifact_normalize(item_root.path, candidate)
        local = item_root._at(local_path) if _artifact_inside(item_root.path, local_path) else None
        repository_path = _artifact_normalize(ceiling.path, candidate)
        repository = ceiling._at(repository_path) if root is not None and _artifact_inside(ceiling.path, repository_path) else None
    else:
        item_root = item.resolve()  # The caller's already admitted owner, not the supplied locator.
        ceiling = root or item_root
        local_path = _artifact_normalize(item_root, candidate)
        local = local_path if _artifact_inside(item_root, local_path) else None
        repository_path = _artifact_normalize(ceiling, candidate)
        repository = repository_path if root is not None and _artifact_inside(ceiling, repository_path) else None
    if local is None and repository is None:
        raise ValueError(f"escapes the work item and the repository: {value}")
    selected_local = _artifact_candidate(value, ceiling, local) if local is not None else None
    if selected_local is not None and selected_local.selected.exists():
        return selected_local
    if repository is not None:
        selected_repository = _artifact_candidate(value, ceiling, repository)
        if selected_repository.selected.exists() or selected_local is None:
            return selected_repository
        archived = _artifact_archive_locator(ceiling, candidate, value)
        if archived is not None:
            return archived
    return selected_local


def _resolve_work_item_locator(item, value, label, run_id, errors):
    try:
        return _select_artifact_locator(item, value)
    except (ValueError, OSError) as exc:
        fail(errors, f"{run_id}: {label} {exc}")
        return None


def resolve_work_item_path(item: Path, value: object, label: str, run_id: object, errors: list[str]) -> Path | None:
    """Select a confined item/repository/archive artifact and preserve allowed aliases."""
    locator = _resolve_work_item_locator(item, value, label, run_id, errors)
    return locator.selected if locator is not None else None


def resolve_scratch_pointer(
    item: Path, value: object, label: str, run_id: object, errors: list[str]
) -> Path | None:
    """Resolve scratch evidence only inside this exact work-item identity."""

    failure = "WI-SCRATCH-POINTER-OUTSIDE-ITEM"
    if not isinstance(value, str) or not value.strip() or not _safe_repo_relative(value):
        fail(errors, f"{failure}: {run_id}: {label} must be item-relative")
        return None
    item_root = item.resolve()
    candidate = item_root.joinpath(*PurePosixPath(value).parts)
    current = item_root
    try:
        for part in PurePosixPath(value).parts:
            current = current / part
            if isinstance(current, _CapturedHistoryPath) and current._settled_origin() is not None and current.is_dir():
                current.verify()
                continue
            info = current.lstat()
            if stat_module.S_ISLNK(info.st_mode) or (
                getattr(info, "st_file_attributes", 0)
                & getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            ):
                fail(errors, f"{failure}: {run_id}: {label} crosses a link or reparse point")
                return None
    except OSError:
        fail(errors, f"{failure}: {run_id}: {label} does not exist inside this item")
        return None
    resolved = candidate.resolve()
    if item_root not in resolved.parents or not resolved.is_file():
        fail(errors, f"{failure}: {run_id}: {label} must name a file inside this item")
        return None
    return resolved


def validate_evidence(evidence: object, run_id: object, errors: list[str], require_non_empty: bool) -> None:
    if not isinstance(evidence, list):
        fail(errors, f"{run_id}: evidence must be a list")
        return
    if not evidence:
        if require_non_empty:
            fail(errors, f"{run_id}: PASS gate requires evidence")
        return

    for index, entry in enumerate(evidence, start=1):
        if not isinstance(entry, dict):
            fail(errors, f"{run_id}: evidence[{index}] must be an object")
            continue
        for key in sorted(set(entry) - EVIDENCE_ALLOWED_FIELDS):
            fail(errors, f"{run_id}: evidence[{index}] has unexpected field: {key}")
        if entry.get("kind") not in EVIDENCE_KINDS:
            fail(errors, f"{run_id}: evidence[{index}] has invalid kind {entry.get('kind')!r}")
        if not isinstance(entry.get("ref"), str) or not entry.get("ref", "").strip():
            fail(errors, f"{run_id}: evidence[{index}] requires ref")
        if "result" in entry and not isinstance(entry.get("result"), str):
            fail(errors, f"{run_id}: evidence[{index}].result must be a string")


def retained_stewardship_event(event: Mapping[str, object]) -> bool:
    """The existing standalone stewardship authority; not a verdict on any payload."""
    return (event.get("schemaVersion") == 2 and event.get("role") == "knowledge-archivist"
            and event.get("executionRole") == "internal"
            and event.get("assignedRole", "knowledge-archivist") == "knowledge-archivist"
            and event.get("eventKind") == "standalone" and event.get("status") == "completed"
            and event.get("gate") == "PASS" and "closesRunIds" not in event)


def retained_attachment_has_text_suffix(ref: str) -> bool:
    return PurePosixPath(ref).suffix.casefold() in {".md", ".json", ".jsonl", ".log", ".txt", ".out", ".err"}


def retained_preimage_profiles(event: Mapping[str, object], item: Path, errors: list[str]) -> list[tuple[dict, dict]]:
    """One evidence codec; ordinary result prose remains ordinary evidence."""
    profiles: list[tuple[dict, dict]] = []
    entries = event.get("evidence")
    if not isinstance(entries, list):
        return profiles
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("result"), str):
            continue
        try:
            recognition = json.loads(entry["result"])
        except (ValueError, TypeError):
            # Unstructured results cannot declare retained-input semantics.
            continue
        if not isinstance(recognition, dict) or recognition.get("kind") != "retained-preimage":
            continue
        try:
            profile = decode_json_object(entry["result"].encode("utf-8"), source="retained-preimage result", maximum_bytes=MAX_LEDGER_LINE_BYTES)
            ref = entry.get("ref")
            provenance = profile.get("provenance")
            purpose = profile.get("purpose")
            namespace = ("inputs" if purpose == "historical-only" else
                         "artifacts" if purpose in ("legacy-opaque-artifact", "legacy-package-tree") else None)
            ordinary_leaf = (isinstance(ref, str) and _safe_repo_relative(ref)
                             and not Path(ref).is_absolute() and not Path(ref).drive
                             and bool(PurePosixPath(ref).parts))
            safe_ref = (namespace is not None and ordinary_leaf
                        and len(PurePosixPath(ref).parts) >= 2
                        and PurePosixPath(ref).parts[0] == namespace)
            if purpose in ("retained-work-attachment", _RETAINED_GROUP):
                # Only the exact independently assessed ordinary attachment may
                # qualify. Owner-controlled records and custody are not attachment
                # roles; the pre-existing authority and bytes are still required.
                safe_ref = (ordinary_leaf
                            and PurePosixPath(ref).parts[0].casefold() != "review-artifact-custody"
                            and event.get("scope") == [ref])
            if safe_ref and purpose in ("legacy-opaque-artifact", "retained-work-attachment"):
                safe_ref = not retained_attachment_has_text_suffix(ref)
            if (set(entry) != {"kind", "ref", "result"} or entry.get("kind") != "artifact"
                or set(profile) != {"schemaVersion", "kind", "workItem", "purpose", "byteCount", "sha256", "provenance"}
                or type(profile.get("schemaVersion")) is not int or profile["schemaVersion"] != 1
                or profile.get("workItem") != item.name
                or type(profile.get("byteCount")) is not int or profile["byteCount"] < 0
                or not isinstance(profile.get("sha256"), str) or SHA256_RE.fullmatch(profile["sha256"]) is None
                or not safe_ref or not isinstance(provenance, dict) or set(provenance) != {"ref", "sha256", "snapshot"}
                or provenance.get("ref") != event.get("artifact")
                or not isinstance(provenance.get("ref"), str) or not _safe_repo_relative(provenance["ref"])
                or provenance["ref"] in {"", "."} or Path(provenance["ref"]).is_absolute() or Path(provenance["ref"]).drive
                or provenance.get("sha256") != event.get("artifactRevision")
                or not isinstance(provenance.get("sha256"), str) or SHA256_RE.fullmatch(provenance["sha256"]) is None
                or provenance.get("snapshot") != f"review-artifact-custody/{provenance['sha256']}"):
                raise ValueError("descriptor fields, input namespace or provenance binding differ")
            if not retained_stewardship_event(event):
                raise ValueError("actual internal standalone stewardship PASS without closes is required")
            profiles.append((entry, profile))
        except ValueError as exc:
            fail(errors, f"WI-RETAINED-PREIMAGE: {event.get('runId')}: {exc}")
    return profiles


_RETAINED_GROUP = "retained-work-attachment-group"


def retained_attachment_group_assessment(item, report, *, run_id=None):
    """Decode an independent exact group report. Parsing it is not authorization."""
    def require(ok, reason):
        if not ok:
            raise ValueError("WI-RETAINED-PREIMAGE: " + reason)
    keys = {"schemaVersion", "kind", "workItem", "basis", "runId", "inventory", "reviewedMembers",
            "memberDependency", "role", "relationshipScope", "roleEvidence", "readingEvidence",
            "relationshipEvidence", "relationshipTarget", "relationshipApplicability", "applicableReading",
            "relationshipContract"}
    require(isinstance(report, dict) and set(report) == keys
        and type(report["schemaVersion"]) is int and report["schemaVersion"] == 2
        and report["kind"] == _RETAINED_GROUP + "-assessment" and report["workItem"] == item.name
        and report["basis"] == "independent-review" and isinstance(report["runId"], str)
        and bool(report["runId"].strip()) and (run_id is None or run_id == report["runId"])
        and report["memberDependency"] in ("each-member", "exact-set")
        and report["role"] == "retained-work-attachment"
        and report["relationshipScope"] == "incoming-consumer-body"
        and report["relationshipContract"] == "incoming-consumer-body-v1"
        and report["relationshipApplicability"] in ("non-applicable", "applicable", "unresolved")
        and report["applicableReading"] in ("complete", "incomplete")
        and (report["relationshipTarget"] == "whole-body" or
             _attachment_assessment_relocation(report["relationshipTarget"]) is not None)
        and all(isinstance(report[k], str) and report[k].strip()
                for k in ("roleEvidence", "readingEvidence", "relationshipEvidence")),
        "independent group, run, relationship target or evidence differs")
    inv = report["inventory"]
    manifest_keys = {"schemaVersion", "kind", "owner", "directory", "selection", "members"}
    observation_keys = {"complete", "manifestSha256", "identityBytesRead", "unknownRemainder",
                        "unresolved", "relationshipAssessment"}
    require(isinstance(inv, dict) and set(inv) == manifest_keys | observation_keys
        and type(inv["schemaVersion"]) is int and inv["schemaVersion"] == 1
        and inv["kind"] == "retained-work-attachment-inventory" and inv["owner"] == "active/" + item.name
        and inv["selection"] == "all-ordinary-files-recursive" and inv["complete"] is True
        and inv["unknownRemainder"] is False and inv["unresolved"] == []
        and inv["relationshipAssessment"] == "not-performed"
        and type(inv["identityBytesRead"]) is int and inv["identityBytesRead"] >= 0
        and isinstance(inv["members"], list) and bool(inv["members"]), "complete owner inventory required")
    directory = inv["directory"]
    lifecycle = load_lifecycle_owner()
    prefix = tuple(lifecycle._legacy_projection_path_parts(directory, (), "WI-RETAINED-PREIMAGE"))
    rows = {}
    for row in inv["members"]:
        require(isinstance(row, dict) and set(row) == {"ref", "byteCount", "sha256"}
            and type(row["byteCount"]) is int and row["byteCount"] >= 0
            and isinstance(row["sha256"], str) and SHA256_RE.fullmatch(row["sha256"]) is not None,
            "inventory member identity differs")
        parts = lifecycle._legacy_projection_path_parts(row["ref"], prefix, "WI-RETAINED-PREIMAGE")
        require(len(parts) > len(prefix) and row["ref"] not in rows, "duplicate or out-of-scope member")
        rows[row["ref"]] = row
    require(list(rows) == sorted(rows) and inv["identityBytesRead"] == sum(r["byteCount"] for r in rows.values())
        and inv["manifestSha256"] == lifecycle._retained_manifest_sha256({k:inv[k] for k in manifest_keys}),
        "inventory order, size or digest differs")
    require(isinstance(report["reviewedMembers"], list) and bool(report["reviewedMembers"]), "no reviewed members")
    selected = {}
    for row in report["reviewedMembers"]:
        require(isinstance(row, dict) and set(row) == {"ref", "representation"}
            and isinstance(row["ref"], str) and row["ref"] in rows and row["ref"] not in selected
            and not retained_attachment_has_text_suffix(row["ref"])
            and PurePosixPath(row["ref"]).parts[0].casefold() != "review-artifact-custody"
            and row["representation"] in ("zip", "word-ooxml"), "unbound or unsupported reviewed member")
        selected[row["ref"]] = row["representation"]
    return inv, selected


def _read_group_assessment(item, entry, profile, report_data=None, *, run_id=None):
    if report_data is None:
        report = item / profile["provenance"]["snapshot"]
        if isinstance(report, _CapturedHistoryPath):
            report_data = report.read_bytes()
        else:
            report_data = load_lifecycle_owner()._capture_file_snapshot(
                report, failure_id="WI-RETAINED-PREIMAGE").data
    if hashlib.sha256(report_data).hexdigest() != profile["provenance"]["sha256"]:
        raise ValueError("WI-RETAINED-PREIMAGE: exact group report custody differs")
    report = decode_json_object(report_data, source="retained attachment group assessment", maximum_bytes=len(report_data))
    inventory, selected = retained_attachment_group_assessment(item, report, run_id=run_id)
    if (entry["ref"] != inventory["directory"] or profile["sha256"] != inventory["manifestSha256"]
            or profile["byteCount"] != inventory["identityBytesRead"]):
        raise ValueError("WI-RETAINED-PREIMAGE: group descriptor does not match its inventory")
    return report, inventory, selected


def _retained_zip_local_header(payload: bytes) -> bool:
    return payload.startswith(b"PK\x03\x04")


@dataclass(frozen=True)
class _RetainedAttachmentGroupRegistration:
    item: Path
    directory: str
    manifest_sha256: str
    members: tuple[tuple[str, int, str], ...]
    reviewed: tuple[tuple[str, str], ...]

    def verify(self, *, _managed_observation=None):
        """Enroll exact current identities; do not inspect/decompress or judge member bodies."""
        lifecycle = load_lifecycle_owner()
        reviewed = dict(self.reviewed)
        expected_members = {ref: (size, digest) for ref, size, digest in self.members}
        def inspect(ref, descriptor):
            if ref not in reviewed:
                return
            with os.fdopen(os.dup(descriptor), "rb") as stream:
                stream.seek(0)
                if not _retained_zip_local_header(stream.read(4)):
                    raise ValueError("WI-RETAINED-PREIMAGE: unsupported retained attachment representation")
                stream.seek(0)
                observed = lifecycle._incoming_zip_stream_kind(stream, True)
            if (observed.identity != reviewed[ref] or observed.cause is not None):
                raise ValueError("WI-RETAINED-PREIMAGE: observed attachment representation differs")
        result = lifecycle.retained_attachment_inventory(
            self.item, self.directory, max_bytes=sum(size for size, _ in expected_members.values()),
            _inspect_member=inspect, _expected_members=expected_members,
            **({"_managed_observation": _managed_observation} if _managed_observation is not None else {}))
        if not result["complete"] or result["manifestSha256"] != self.manifest_sha256:
            raise ValueError("WI-RETAINED-PREIMAGE: group inventory incomplete or changed")


def _legacy_archive_representation(data: bytes) -> bool:
    """Identify a reviewed archive; this never extracts or authenticates members."""
    import gzip
    import io
    import tarfile
    import zipfile
    import zlib

    if data.startswith(b"PK\x03\x04"):
        return zipfile.is_zipfile(io.BytesIO(data))
    if not data.startswith(b"\x1f\x8b"):
        return False
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            tarfile.TarInfo.frombuf(stream.read(tarfile.BLOCKSIZE), "utf-8", "surrogateescape")
            return True
    except (EOFError, OSError, tarfile.HeaderError, zlib.error):
        return False


@dataclass(frozen=True)
class _RetainedPackageTreeCapture:
    path: Path
    length: int
    digest: str
    entries: int
    members: tuple[tuple[str, str], ...]

    def verify(self) -> None:
        owner = load_lifecycle_owner()
        if owner._lifecycle_path_has_reparse(self.path):
            raise ValueError("WI-RETAINED-PREIMAGE: retained package tree is redirected")
        limits = owner.PayloadDigestLimits(len(self.members), self.entries, self.length)
        if owner._payload_digest(
            self.path, limits=limits, expected_members=dict(self.members),
            expected_byte_count=self.length,
        )[1] != self.digest or owner._lifecycle_path_has_reparse(self.path):
            raise ValueError("WI-RETAINED-PREIMAGE: reviewed tree digest or path differs")


def _capture_retained_package_tree(item, entry, profile, report_data=None):
    if isinstance(item, _CapturedHistoryPath):
        raise ValueError("WI-RETAINED-PREIMAGE: selected history lacks a recursive tree capture")
    owner = load_lifecycle_owner()
    provenance = profile["provenance"]
    if report_data is None:
        report = item / provenance["snapshot"]
        if not report.exists() and not report.is_symlink():
            report = item / provenance["ref"]
        report_data = owner._capture_file_snapshot(report, failure_id="WI-RETAINED-PREIMAGE").data
    if hashlib.sha256(report_data).hexdigest() != provenance["sha256"]:
        raise ValueError("WI-RETAINED-PREIMAGE: producer inventory provenance differs")
    inventory = decode_json_object(report_data, source="reviewed package inventory", maximum_bytes=len(report_data))
    files = inventory.get("files")
    count = inventory.get("entryCount")
    if (inventory.get("bundle") != entry["ref"] or inventory.get("links") != {}
        or not isinstance(files, dict) or not files or type(count) is not int or count < len(files)
        or any(not isinstance(name, str) or not _safe_repo_relative(name) or name in {"", "."}
               or not isinstance(digest, str) or SHA256_RE.fullmatch(digest) is None
               for name, digest in files.items())):
        raise ValueError("WI-RETAINED-PREIMAGE: reviewed producer inventory contract differs")
    selected = item / entry["ref"]
    result = _RetainedPackageTreeCapture(selected, profile["byteCount"], profile["sha256"],
                                         count, tuple(sorted(files.items())))
    result.verify()
    return result


def verify_retained_payload(snapshot, *, acquired_input=None):
    if isinstance(snapshot, (_RetainedPackageTreeCapture, _RetainedAttachmentGroupRegistration)):
        if acquired_input is not None:
            raise ValueError("WI-RETAINED-PREIMAGE: selected history lacks a recursive tree capture")
        snapshot.verify()
    else:
        load_lifecycle_owner()._verify_captured_file(
            snapshot, "WI-RETAINED-PREIMAGE", acquired_input=acquired_input
        )


def _attachment_assessment_relocation(target: object) -> tuple[str, str] | None:
    """Recognize one directed item relocation in work-items-relative coordinates."""
    if not isinstance(target, dict) or set(target) != {"source", "destination"}:
        return None
    source, destination = target["source"], target["destination"]
    if not isinstance(source, str) or not isinstance(destination, str):
        return None
    parts = source.split("/")
    if len(parts) != 2 or parts[0] != "active" or not load_lifecycle_owner().is_valid_slug(parts[1]):
        return None
    result = destination.split("/")
    if (len(result) != 3 or result[0] != "archive" or result[2] != parts[1]
            or not re.fullmatch(r"(?!0000)[0-9]{4}-(?:0[1-9]|1[0-2])", result[1])):
        return None
    return source, destination


def _verify_retained_work_attachment(item, entry, profile, payload, report_data):
    """Verify the existing steward's exact assessment, not an attachment claim."""
    provenance = profile["provenance"]
    if report_data is None:
        report = item / provenance["snapshot"]
        if not report.exists() and not report.is_symlink():
            report = item / provenance["ref"]
        if isinstance(report, _CapturedHistoryPath):
            report_data = report.read_bytes()
        else:
            report_data = load_lifecycle_owner()._capture_file_snapshot(
                report, failure_id="WI-RETAINED-PREIMAGE").data
    if hashlib.sha256(report_data).hexdigest() != provenance["sha256"]:
        raise ValueError("WI-RETAINED-PREIMAGE: attachment assessment provenance differs")
    assessment = decode_json_object(report_data, source="reviewed attachment assessment",
                                    maximum_bytes=len(report_data))
    if _retained_zip_local_header(payload):
        observed = load_lifecycle_owner()._incoming_attachment_kind(payload)
        if observed.cause is not None or observed.identity not in {"zip", "word-ooxml"}:
            raise ValueError("WI-RETAINED-PREIMAGE: unsupported retained attachment representation")
        representation = observed.identity
    elif _legacy_archive_representation(payload):
        representation = "gzip-tar"
    else:
        raise ValueError("WI-RETAINED-PREIMAGE: unsupported retained attachment representation")
    expected = {
        "kind": "retained-work-attachment-assessment",
        "workItem": item.name, "ref": entry["ref"], "byteCount": profile["byteCount"],
        "sha256": profile["sha256"], "representation": representation,
        "role": "retained-work-attachment", "relationshipScope": "incoming-consumer-body",
    }
    evidence_keys = {"roleEvidence", "relationshipEvidence", "readingEvidence"}
    version = assessment.get("schemaVersion")
    outcome_keys = {"schemaVersion", "relationshipApplicability", "applicableReading"}
    if version == 2:
        outcome_keys.add("relationshipTarget")
        target = assessment.get("relationshipTarget")
        if target != "whole-body" and _attachment_assessment_relocation(target) is None:
            raise ValueError("WI-RETAINED-PREIMAGE: attachment relationship target must bind a body or an exact relocation")
    if (set(assessment) != set(expected) | evidence_keys | outcome_keys
        or type(version) is not int or version not in (1, 2)
        or type(assessment.get("byteCount")) is not int
        or any(assessment.get(key) != value for key, value in expected.items())
        or assessment.get("relationshipApplicability") not in ("non-applicable", "applicable", "unresolved")
        or assessment.get("applicableReading") not in ("complete", "incomplete")
        or any(not isinstance(assessment.get(key), str) or not assessment[key].strip()
               for key in evidence_keys)):
        raise ValueError("WI-RETAINED-PREIMAGE: attachment role or relationship assessment incomplete")


def retained_attachment_relationship(qualified_report: bytes, relocation: tuple[str, str] | None) -> str:
    """Apply an already verified assessment only inside its declared coverage."""
    assessment = decode_json_object(qualified_report, source="reviewed attachment assessment",
                                    maximum_bytes=len(qualified_report))
    if assessment["schemaVersion"] == 1:
        # Owner/ref certify the input, not the operation the reviewer considered.
        return "scope-unbound"
    target = assessment["relationshipTarget"]
    if target != "whole-body" and (relocation is None or _attachment_assessment_relocation(target) != relocation):
        return "scope-mismatch"
    if assessment["relationshipApplicability"] == "non-applicable" and assessment["applicableReading"] == "complete":
        return "non-applicable"
    return "verified-nonpositive"


class RetainedAttachmentContentMismatch(ValueError):
    """Current bytes or observed ordinary-file size differ from the exact descriptor."""


def _oversized_retained_attachment(selected, byte_count, owner, error):
    # Captured selections already know their bound file size. Never re-read
    # their other files or the live path to explain a frozen-input failure.
    if isinstance(selected, _CapturedHistoryPath):
        detail = getattr(error, "detail", None)
        if detail is None or detail.kind != "captured-file-over-bound":
            return False
        fields = dict(detail.fields)
        observed = fields.get("observedBytes")
        return fields.get("permittedBytes") == byte_count and type(observed) is int and observed > byte_count
    # A live bounded read may have failed for another reason: prove the
    # selected ordinary file's current size without reading its body again.
    try:
        info = selected.lstat()
        if info.st_size <= byte_count or not stat_module.S_ISREG(info.st_mode) or _is_link_or_reparse(selected):
            return False
        node = owner._capture_structural_node(selected, "WI-RETAINED-PREIMAGE")
        path_key, _descriptor_key = node[2]
        return path_key == owner._lifecycle_file_snapshot_key(info)
    except (OSError, RuntimeError, ValueError):
        return False


def capture_retained_preimage_payload(item: Path, entry: Mapping[str, object], profile: Mapping[str, object], *, report_data=None):
    """Use existing no-follow readers bounded by the reviewed representation."""
    if profile["purpose"] == _RETAINED_GROUP:
        if isinstance(item, _CapturedHistoryPath):
            raise ValueError("WI-RETAINED-PREIMAGE: do not enroll a group from a captured historical path")
        _report, inventory, selected = _read_group_assessment(item, entry, profile, report_data)
        members = tuple((row["ref"], row["byteCount"], row["sha256"])
                        for row in inventory["members"])
        capture = _RetainedAttachmentGroupRegistration(
            item, entry["ref"], inventory["manifestSha256"], members, tuple(selected.items()))
        capture.verify()
        return capture
    if profile["purpose"] == "legacy-package-tree":
        return _capture_retained_package_tree(item, entry, profile, report_data)
    owner = load_lifecycle_owner()
    selected = item / entry["ref"]
    attachment = profile["purpose"] == "retained-work-attachment"
    try:
        snapshot = owner._capture_file_snapshot(selected.path if isinstance(selected, _CapturedHistoryPath) else selected,
            failure_id="WI-RETAINED-PREIMAGE", maximum_bytes=profile["byteCount"],
            **({"acquired_input": selected} if isinstance(selected, _CapturedHistoryPath) else {}))
    except (OSError, RuntimeError) as exc:
        if attachment and _oversized_retained_attachment(selected, profile["byteCount"], owner, exc):
            raise RetainedAttachmentContentMismatch("WI-RETAINED-PREIMAGE: payload byte count exceeds retained size")
        raise
    if snapshot.length != profile["byteCount"] or hashlib.sha256(snapshot.data).hexdigest() != profile["sha256"]:
        error = RetainedAttachmentContentMismatch if attachment else ValueError
        raise error("WI-RETAINED-PREIMAGE: payload byte count/hash differs")
    if profile["purpose"] == "legacy-opaque-artifact" and not _legacy_archive_representation(snapshot.data):
        raise ValueError("WI-RETAINED-PREIMAGE: legacy artifact is not an opaque archive")
    if profile["purpose"] == "retained-work-attachment":
        _verify_retained_work_attachment(item, entry, profile, snapshot.data, report_data)
    return snapshot


def _bounded_nonempty_string(
    value: object,
    *,
    maximum: int,
    label: str,
    run_id: object,
    errors: list[str],
) -> bool:
    if not isinstance(value, str) or not value.strip():
        fail(errors, f"{run_id}: {label} must be a non-empty string")
        return False
    if len(value) > maximum:
        fail(errors, f"{run_id}: {label} exceeds maximum length {maximum}")
        return False
    return True


def _safe_repo_relative(value: str) -> bool:
    if "\\" in value:
        return False
    candidate = PurePosixPath(value)
    return not candidate.is_absolute() and value == candidate.as_posix() and ".." not in candidate.parts


def _ordinary_custody_snapshot(item: Path, snapshot: str, digest: str) -> bool:
    if isinstance(item, _CapturedHistoryPath):
        leaf = item / snapshot
        return leaf.is_file() and hashlib.sha256(leaf.read_bytes()).hexdigest() == digest
    directory = item / "review-artifact-custody"
    leaf = item / snapshot
    try:
        parent_stat = directory.lstat()
        leaf_stat = leaf.lstat()
        if not stat_module.S_ISDIR(parent_stat.st_mode) or not stat_module.S_ISREG(leaf_stat.st_mode):
            return False
        if directory.is_symlink() or directory.is_junction() or leaf.is_symlink() or leaf.is_junction():
            return False
        return hashlib.sha256(leaf.read_bytes()).hexdigest() == digest
    except OSError:
        return False


def _historical_pass_custody_key(raw_ordinal, raw_digest, run_id, artifact) -> tuple[int, str, str, str] | None:
    """Return only identities in the existing historical-pass association domain."""
    if (type(raw_ordinal) is int and isinstance(raw_digest, str)
        and isinstance(run_id, str) and isinstance(artifact, str)):
        return raw_ordinal, raw_digest, run_id, artifact
    return None


def _resolve_historical_pass_custody_from_inputs(
    item: Path, selected_ledger_bytes: bytes, events: Sequence[Mapping[str, object]],
    raw_metadata: Sequence[Mapping[str, object]], *,
    candidate_blobs: Mapping[str, bytes] | None = None,
    selected_association: str | None = None, ledger_resource_budget=None,
    _inputs=None, native_snapshot_max_bytes=None,
) -> tuple[Mapping[tuple[int, str, str, str], str], tuple[str, ...]]:
    """Bind immutable artifact locators to captured raw PASS identities, not authority."""
    errors: list[str] = []
    locators: dict[tuple[int, str, str, str], str] = {}
    directory = item / "review-artifact-custody" / "historical-pass"
    blobs: dict[str, bytes] = {}
    stale = "WI-LEDGER-CUSTODY-STALE-TARGET"
    mismatch = "WI-LEDGER-CUSTODY-SNAPSHOT-MISMATCH"
    try:
        if selected_association is not None and re.fullmatch(
            r"review-artifact-custody/historical-pass/[0-9a-f]{64}\.json", selected_association
        ) is None:
            raise ValueError(f"{stale}: selected association key is invalid")
        if directory.exists() or directory.is_symlink():
            if (
                _is_link_or_reparse(directory.parent) or _is_link_or_reparse(directory)
                or not directory.is_dir()
            ):
                raise ValueError(f"{stale}: association directory is not ordinary")
            paths = [item / selected_association] if selected_association is not None else sorted(directory.iterdir(), key=lambda value: value.name)
            for path in paths:
                if selected_association is not None and not path.exists() and not path.is_symlink():
                    continue
                if _is_link_or_reparse(path) or not path.is_file():
                    raise ValueError(f"{stale}: association is not an ordinary file")
                blobs[path.relative_to(item).as_posix()] = path.read_bytes() if _inputs is None else _inputs.read_bytes(path)
        for path, raw in (candidate_blobs or {}).items():
            if not isinstance(path, str) or not isinstance(raw, bytes):
                raise ValueError(f"{stale}: candidate custody is not path-bound bytes")
            if path.startswith("review-artifact-custody/historical-pass/"):
                if selected_association is not None and path != selected_association:
                    continue
                if path in blobs and blobs[path] != raw:
                    raise ValueError(f"{stale}: immutable association conflicts")
                blobs[path] = raw
        if len(events) != len(raw_metadata):
            raise ValueError(f"{stale}: raw identity cardinality differs")
        if not blobs:
            return MappingProxyType({}), ()
        if not isinstance(selected_ledger_bytes, bytes):
            raise ValueError(f"{stale}: selected ledger is not captured bytes")
        identities = {
            key: event
            for event, metadata in zip(events, raw_metadata)
            if (key := _historical_pass_custody_key(metadata.get("line"), metadata.get("sha256"),
                                                   event.get("runId"), event.get("artifact"))) is not None
        }
        fields = {
            "kind", "sourcePrefixSha256", "sourcePrefixBytes", "rawLineOrdinal",
            "rawLineSha256", "runId", "originalArtifact", "snapshot", "snapshotSha256",
        }
        for path, raw in blobs.items():
            try:
                envelope = decode_json_object(raw, source=path, maximum_bytes=MAX_LEDGER_LINE_BYTES)
                if (
                    set(envelope) != fields or envelope.get("kind") != "historical-pass-custody"
                    or raw != _canonical_projection_bytes(envelope)
                    or any(not isinstance(envelope.get(key), str)
                           or SHA256_RE.fullmatch(envelope[key]) is None
                           for key in ("sourcePrefixSha256", "rawLineSha256", "snapshotSha256"))
                    or type(envelope.get("sourcePrefixBytes")) is not int
                    or not 0 < envelope["sourcePrefixBytes"] <= len(selected_ledger_bytes)
                    or type(envelope.get("rawLineOrdinal")) is not int
                    or envelope["rawLineOrdinal"] < 1
                    or not isinstance(envelope.get("runId"), str)
                    or not isinstance(envelope.get("originalArtifact"), str)
                    or not _safe_repo_relative(envelope["originalArtifact"])
                    or envelope["originalArtifact"] in {"", "."}
                    or path != f"review-artifact-custody/historical-pass/{envelope['rawLineSha256']}.json"
                ):
                    raise ValueError(f"{stale}: invalid canonical envelope or locator")
                prefix = selected_ledger_bytes[:envelope["sourcePrefixBytes"]]
                if hashlib.sha256(prefix).hexdigest() != envelope["sourcePrefixSha256"]:
                    raise ValueError(f"{stale}: captured source prefix differs")
                identity = _historical_pass_custody_key(
                    envelope["rawLineOrdinal"], envelope["rawLineSha256"],
                    envelope["runId"], envelope["originalArtifact"],
                )
                if identity is None:
                    raise ValueError(f"{stale}: captured raw completed PASS identity differs")
                event = identities.get(identity)
                prefix_errors: list[str] = []
                prefix_metadata: list[dict[str, object]] = []
                prefix_events = load_jsonl(item / "agent-runs.jsonl", prefix_errors, prefix_metadata, prefix, ledger_resource_budget=ledger_resource_budget)
                prefix_identities = {
                    key
                    for row, metadata in zip(prefix_events, prefix_metadata)
                    if (key := _historical_pass_custody_key(metadata["line"], metadata["sha256"],
                                                           row.get("runId"), row.get("artifact"))) is not None
                }
                if (
                    (prefix_errors and selected_association is None) or identity not in prefix_identities or event is None
                    or event.get("gate") != "PASS" or event.get("status") != "completed"
                    or type(event.get("schemaVersion")) is not int or event["schemaVersion"] not in {1, 2}
                    or sum(isinstance(row.get("runId"), str)
                           and row["runId"].casefold() == envelope["runId"].casefold()
                           for row in events) != 1
                ):
                    raise ValueError(f"{stale}: captured raw completed PASS identity differs")
                digest = envelope["snapshotSha256"]
                snapshot = envelope["snapshot"]
                if snapshot != f"review-artifact-custody/{digest}":
                    raise ValueError(f"{mismatch}: snapshot path is not digest-only")
                review = event.get("reviewArtifactCustody")
                if review is not None and (
                    not isinstance(review, dict) or review.get("snapshot") != snapshot
                    or review.get("reviewedSha256") != digest
                ):
                    raise ValueError(f"{stale}: existing review custody conflicts")
                snapshot_proof = None
                if native_snapshot_max_bytes is not None:
                    # A real producer may explicitly bound its supported material format.
                    # Capture, digest and receive this native snapshot; never use a candidate.
                    data = _inputs.read_bytes(item / snapshot, maximum_bytes=native_snapshot_max_bytes)
                    snapshot_valid = hashlib.sha256(data).hexdigest() == digest
                    snapshot_proof = _inputs.predicates[("selected-bytes", item / snapshot)]
                elif _inputs is not None:
                    snapshot_valid = _inputs.custody(item, snapshot, digest, candidate_blobs).accepted
                elif candidate_blobs is not None and snapshot in candidate_blobs:
                    snapshot_valid = hashlib.sha256(candidate_blobs[snapshot]).hexdigest() == digest
                    leaf = item / snapshot
                    if leaf.exists() or leaf.is_symlink():
                        snapshot_valid = snapshot_valid and _ordinary_custody_snapshot(item, snapshot, digest)
                else:
                    snapshot_valid = _ordinary_custody_snapshot(item, snapshot, digest)
                if not snapshot_valid:
                    raise ValueError(f"{mismatch}: missing or altered snapshot")
                if identity in locators and locators[identity] != snapshot:
                    raise ValueError(f"{stale}: conflicting raw identity locator")
                locators[identity] = snapshot
                if _inputs is not None:
                    predicates = _inputs.historical_associations.setdefault(snapshot, [])
                    association = _inputs.predicates.get(("selected-bytes", item / path))
                    if association is not None and association not in predicates:
                        predicates.append(association)
                    proof = snapshot_proof or _inputs.custody(item, snapshot, digest, candidate_blobs)
                    if proof not in predicates:
                        predicates.append(proof)
            except ValueError as exc:
                message = str(exc)
                errors.append(message if message.startswith("WI-LEDGER-CUSTODY-")
                              else f"{stale}: invalid association: {message}")
    except (OSError, ValueError) as exc:
        errors.append(str(exc) if str(exc).startswith("WI-LEDGER-CUSTODY-")
                      else f"{stale}: cannot acquire custody associations")
    return MappingProxyType(locators if not errors else {}), tuple(errors)


def resolve_historical_pass_custody(
    item: Path, selected_ledger_bytes: bytes, events: Sequence[Mapping[str, object]],
    raw_metadata: Sequence[Mapping[str, object]], *,
    candidate_blobs: Mapping[str, bytes] | None = None,
    selected_association: str | None = None, ledger_resource_budget=None, native_snapshot_max_bytes=None,
) -> tuple[Mapping[tuple[int, str, str, str], str], tuple[str, ...]]:
    if native_snapshot_max_bytes is not None and (
        type(native_snapshot_max_bytes) is not int or native_snapshot_max_bytes < 1
        or candidate_blobs is not None or selected_association is None
    ):
        raise ValueError("bounded native custody requires a positive byte limit and one actual association")
    inputs = _CurrentEvidenceV1()
    locators, diagnostics = _resolve_historical_pass_custody_from_inputs(
        item, selected_ledger_bytes, events, raw_metadata, candidate_blobs=candidate_blobs,
        selected_association=selected_association, ledger_resource_budget=ledger_resource_budget,
        _inputs=inputs, native_snapshot_max_bytes=native_snapshot_max_bytes)
    inputs.receive()
    failures = tuple(snapshot for snapshot, predicates in inputs.historical_associations.items()
                     if not all(predicate.accepted for predicate in predicates))
    if failures:
        locators = MappingProxyType({key: locator for key, locator in locators.items() if locator not in failures})
        diagnostics = (*diagnostics, "WI-LEDGER-CUSTODY-SNAPSHOT-MISMATCH: historical association changed during receiving")
    return locators, diagnostics


_LEGACY_PROJECTION_IDENTIFIER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", re.ASCII)


def _legacy_projection_path_parts(value: object, prefix: tuple[str, ...], failure_id: str) -> list[str]:
    return load_lifecycle_owner()._legacy_projection_path_parts(
        value, prefix, failure_id
    )


def confine_legacy_projection_path(
    root: Path,
    value: object,
    *,
    prefix: tuple[str, ...] = (),
    leaf_kind: str | None = None,
    allow_missing_leaf: bool = False,
    failure_id: str = "WI-LEDGER-MIGRATION-TARGET-IDENTITY",
) -> Path:
    """Return one pre-dereference repository-relative projection capability.

    This is intentionally the only projection parser that converts a parsed
    path string into a filesystem path.  It performs lexical validation and an
    lstat-only component walk before a caller may probe or read content.
    """
    parts = _legacy_projection_path_parts(value, prefix, failure_id)
    if isinstance(root, _CapturedHistoryPath):
        candidate = root.joinpath(*parts)
        present = candidate.exists()
        if not present and not allow_missing_leaf:
            raise ValueError(f"{failure_id}: projection path component is unavailable")
        if present and leaf_kind == "file" and not candidate.is_file():
            raise ValueError(f"{failure_id}: projection path is not a regular file")
        if present and leaf_kind == "directory" and not candidate.is_dir():
            raise ValueError(f"{failure_id}: projection path is not a directory")
        return candidate
    root = Path(root)
    if not root.is_absolute():
        raise ValueError(f"{failure_id}: projection repository root is not absolute")
    candidate = root.joinpath(*parts)
    cursor = root
    try:
        root_info = os.lstat(cursor)
    except OSError as exc:
        raise ValueError(f"{failure_id}: projection repository root is unavailable") from exc
    if stat_module.S_ISLNK(root_info.st_mode) or bool(getattr(root_info, "st_file_attributes", 0) & getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
        raise ValueError(f"{failure_id}: projection repository root is linked")
    for index, part in enumerate(parts, start=1):
        cursor = cursor / part
        try:
            info = os.lstat(cursor)
        except FileNotFoundError:
            if allow_missing_leaf:
                return candidate
            raise ValueError(f"{failure_id}: projection path component is unavailable")
        except OSError as exc:
            raise ValueError(f"{failure_id}: projection path component is unavailable") from exc
        if stat_module.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
            raise ValueError(f"{failure_id}: projection path contains a link or reparse point")
    if leaf_kind == "file" and not stat_module.S_ISREG(info.st_mode):
        raise ValueError(f"{failure_id}: projection path is not a regular file")
    if leaf_kind == "directory" and not stat_module.S_ISDIR(info.st_mode):
        raise ValueError(f"{failure_id}: projection path is not a directory")
    return candidate


def confine_legacy_projection_identifier(value: object, *, failure_id: str = "WI-LEDGER-MIGRATION-TARGET-IDENTITY") -> str:
    if not isinstance(value, str) or _LEGACY_PROJECTION_IDENTIFIER_RE.fullmatch(value) is None:
        raise ValueError(f"{failure_id}: unsafe projection identifier")
    return value


def _validate_scratch_evidence(
    event: dict,
    item: Path,
    artifact_path: Path | None,
    run_id: object,
    errors: list[str],
    *, _inputs, _evidence,
) -> None:
    entries = event.get("scratchEvidence")
    if not isinstance(entries, list) or not entries or len(entries) > MAX_SCRATCH_EVIDENCE_ENTRIES:
        fail(errors, f"{run_id}: scratchEvidence must be a non-empty bounded list")
        return
    if event.get("schemaVersion") != 2:
        fail(errors, f"{run_id}: scratchEvidence requires schemaVersion 2")
    if event.get("eventKind") != "terminal":
        fail(errors, f"{run_id}: scratchEvidence requires eventKind terminal")
    if event.get("status") != "completed" or event.get("gate") != "PASS":
        fail(errors, f"{run_id}: scratchEvidence requires completed PASS owner")
    if not isinstance(run_id, str) or not SCRATCH_IDENTIFIER_RE.fullmatch(run_id):
        fail(errors, f"{run_id}: scratchEvidence owner runId is not namespace-safe")
        return

    seen_ids: set[str] = set()
    seen_paths: set[str] = set()
    normalized_paths: list[str] = []
    for index, entry in enumerate(entries, start=1):
        label = f"scratchEvidence[{index}]"
        if not isinstance(entry, dict):
            fail(errors, f"{run_id}: {label} must be an object")
            continue
        unexpected = sorted(set(entry) - SCRATCH_EVIDENCE_ALLOWED_FIELDS)
        missing = sorted(SCRATCH_EVIDENCE_REQUIRED_FIELDS - set(entry))
        for key in unexpected:
            fail(errors, f"{run_id}: {label} has unexpected field: {key}")
        for key in missing:
            fail(errors, f"{run_id}: {label} missing required field: {key}")

        entry_id = entry.get("entryId")
        if not _bounded_nonempty_string(
            entry_id,
            maximum=MAX_SCRATCH_ENTRY_ID_LENGTH,
            label=f"{label}.entryId",
            run_id=run_id,
            errors=errors,
        ):
            continue
        assert isinstance(entry_id, str)
        if not SCRATCH_IDENTIFIER_RE.fullmatch(entry_id):
            fail(errors, f"{run_id}: {label}.entryId is not namespace-safe")
        folded_id = entry_id.casefold()
        if folded_id in seen_ids:
            fail(errors, f"{run_id}: scratchEvidence entryId collision: {entry_id}")
        seen_ids.add(folded_id)

        path_value = entry.get("path")
        if _bounded_nonempty_string(
            path_value,
            maximum=MAX_SCRATCH_PATH_LENGTH,
            label=f"{label}.path",
            run_id=run_id,
            errors=errors,
        ):
            assert isinstance(path_value, str)
            expected = f".scratch/work-items/{item.name}/{run_id}/{entry_id}"
            if not _safe_repo_relative(path_value) or path_value != expected:
                fail(errors, f"{run_id}: {label}.path must equal its exact owner namespace")
            folded_path = path_value.casefold()
            if folded_path in seen_paths:
                fail(errors, f"{run_id}: scratchEvidence path collision: {path_value}")
            seen_paths.add(folded_path)
            normalized_paths.append(folded_path)

        disposition = entry.get("disposition")
        if disposition not in {"retain", "delete"}:
            fail(errors, f"{run_id}: {label}.disposition must be retain or delete")
        _bounded_nonempty_string(
            entry.get("reason"),
            maximum=MAX_SCRATCH_REASON_LENGTH,
            label=f"{label}.reason",
            run_id=run_id,
            errors=errors,
        )

        pointer = entry.get("canonicalPointer")
        pointer_path = None
        if _bounded_nonempty_string(
            pointer,
            maximum=MAX_SCRATCH_POINTER_LENGTH,
            label=f"{label}.canonicalPointer",
            run_id=run_id,
            errors=errors,
        ):
            assert isinstance(pointer, str)
            pointer_path = resolve_scratch_pointer(
                item, pointer, f"{label}.canonicalPointer", run_id, errors
            )
            if pointer_path is not None:
                _evidence.require(_inputs.path(pointer_path, file=True),
                    f"{run_id}: {label}.canonicalPointer must name a file")

        proof = entry.get("proof")
        if disposition == "retain":
            if "proof" in entry:
                fail(errors, f"{run_id}: {label}.proof is forbidden for retain")
            continue
        if not isinstance(proof, dict):
            fail(errors, f"{run_id}: {label}.proof is required for delete")
            continue
        kind = proof.get("kind")
        if not isinstance(kind, str):
            fail(errors, f"{run_id}: {label}.proof has invalid kind: expected a string")
            continue
        expected_fields = SCRATCH_PROOF_FIELDS.get(kind)
        if expected_fields is None:
            fail(errors, f"{run_id}: {label}.proof has invalid kind {kind!r}")
            continue
        for key in sorted(set(proof) - expected_fields):
            fail(errors, f"{run_id}: {label}.proof has unexpected field: {key}")
        for key in sorted(expected_fields - set(proof)):
            fail(errors, f"{run_id}: {label}.proof missing required field: {key}")
        if kind == "accepted-artifact":
            artifact_sha = proof.get("artifactSha256")
            if not isinstance(artifact_sha, str) or not SHA256_RE.fullmatch(artifact_sha):
                fail(errors, f"{run_id}: {label}.proof artifactSha256 must be lowercase SHA-256")
            if pointer != event.get("artifact") or pointer_path != artifact_path:
                fail(errors, f"{run_id}: {label}.proof must bind the accepted event artifact")
            producer = proof.get("producer")
            if not _bounded_nonempty_string(
                producer,
                maximum=MAX_SCRATCH_PRODUCER_LENGTH,
                label=f"{label}.proof.producer",
                run_id=run_id,
                errors=errors,
            ):
                pass
            elif not _safe_repo_relative(producer):
                fail(errors, f"{run_id}: {label}.proof producer must be repository-relative")
            else:
                repo_root = repo_root_for(item)
                if repo_root is None:
                    fail(errors, f"{run_id}: {label}.proof producer does not exist")
                else:
                    _evidence.require(_inputs.path(repo_root / producer, file=True),
                        f"{run_id}: {label}.proof producer does not exist")
            _bounded_nonempty_string(
                proof.get("reproduce"),
                maximum=MAX_SCRATCH_REPRODUCE_LENGTH,
                label=f"{label}.proof.reproduce",
                run_id=run_id,
                errors=errors,
            )

    for index, path in enumerate(normalized_paths):
        for other in normalized_paths[index + 1 :]:
            if path.startswith(other + "/") or other.startswith(path + "/"):
                fail(errors, f"{run_id}: scratchEvidence paths must not overlap")


def scratch_tombstone_name(slug: str, run_id: str, entry_id: str) -> str:
    token = hashlib.sha256(f"{slug}/{run_id}/{entry_id}".encode("utf-8")).hexdigest()[:16]
    return f".{entry_id}.orchestrarium-delete-{token}"


def validate_scratch_ownership(events: list[dict], item: Path, errors: list[str]) -> None:
    """Enforce ledger-wide, case-insensitive scratch and tombstone ownership."""

    owners: dict[str, str] = {}
    for event in events:
        run_id = event.get("runId")
        entries = event.get("scratchEvidence")
        if not isinstance(run_id, str) or not isinstance(entries, list):
            # Only index candidate claims; the event or selection receiver rejects bad shapes.
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            path = entry.get("path")
            entry_id = entry.get("entryId")
            if not isinstance(path, str) or not isinstance(entry_id, str):
                continue
            identity = f"{run_id}/{entry_id}/{entry.get('disposition')}"
            original_key = path.casefold()
            candidate = PurePosixPath(path)
            tombstone = candidate.with_name(
                scratch_tombstone_name(item.name, run_id, entry_id)
            ).as_posix()
            for key in (original_key, tombstone.casefold()):
                previous = owners.get(key)
                if previous is not None:
                    fail(
                        errors,
                        "WI-SCRATCH-OWNERSHIP-CONFLICT: "
                        f"{identity} collides with {previous}",
                    )
                else:
                    owners[key] = identity


def has_security_reviewer_authority(event: dict) -> bool:
    return (
        event.get("role") == "security-reviewer"
        or event.get("assignedRole") == "security-reviewer"
    )


def validate_scratch_evidence(event: dict, item: Path, artifact_path: Path | None,
                              run_id: object, errors: list[str]) -> None:
    inputs, evidence = _CurrentEvidenceV1(), _PreparedCurrentEventV1()
    static: list[str] = []
    _validate_scratch_evidence(event, item, artifact_path, run_id, static,
                               _inputs=inputs, _evidence=evidence)
    evidence.static_errors = tuple(static)
    inputs.receive()
    errors.extend(evidence.errors())


def _validate_security_reviewer_waiver_closer(
    event: dict,
    artifact_path: Path | None,
    run_id: object,
    errors: list[str],
    *, _inputs, _evidence, _locator=None,
) -> None:
    """Validate every closer-side dimension of security-reviewer waiver authority."""

    if not has_security_reviewer_authority(event):
        fail(
            errors,
            f"{run_id}: {SECURITY_REVIEWER_WAIVER_GATE} authority dimension requires "
            "security-reviewer in role or assignedRole",
        )

    execution_role = event.get("executionRole")
    if execution_role in LEGACY_EXECUTION_ROLES:
        execution_role = LEGACY_EXECUTION_ROLES[execution_role]
    if execution_role not in {"external-reviewer", "internal"}:
        fail(
            errors,
            f"{run_id}: {SECURITY_REVIEWER_WAIVER_GATE} executionRole dimension requires "
            "reviewer-side executionRole (external-reviewer|internal)",
        )

    artifact = event.get("artifact")
    if (
        not isinstance(artifact, str)
        or not artifact.strip()
        or artifact_path is None
    ):
        fail(
            errors,
            f"{run_id}: {SECURITY_REVIEWER_WAIVER_GATE} artifact dimension requires "
            "a non-empty existing artifact",
        )
    else:
        _evidence.require(_inputs.path(artifact_path, _locator=_locator),
            f"{run_id}: {SECURITY_REVIEWER_WAIVER_GATE} artifact dimension requires a non-empty existing artifact")


def validate_security_reviewer_waiver_closer(event: dict, artifact_path: Path | None,
                                           run_id: object, errors: list[str]) -> None:
    inputs, evidence = _CurrentEvidenceV1(), _PreparedCurrentEventV1()
    static: list[str] = []
    _validate_security_reviewer_waiver_closer(event, artifact_path, run_id, static,
                                             _inputs=inputs, _evidence=evidence)
    evidence.static_errors = tuple(static)
    inputs.receive()
    errors.extend(evidence.errors())


def validate_waiver_fields(
    event: dict,
    gate: str,
    run_id: object,
    status: object,
    authorization: str,
    errors: list[str],
) -> None:
    """Validate the shared, target-bound shape of a typed waiver disposition."""

    if status != "completed":
        fail(errors, f"{run_id}: {gate} requires completed status")
    if "closesRunIds" not in event:
        fail(errors, f"{run_id}: {gate} requires closesRunIds")
    entries = event.get("evidence") if isinstance(event.get("evidence"), list) else []
    manual_refs = " ".join(
        entry.get("ref", "")
        for entry in entries
        if (
            isinstance(entry, dict)
            and entry.get("kind") == "manual-check"
            and isinstance(entry.get("ref"), str)
        )
    )
    if not manual_refs:
        fail(
            errors,
            f"{run_id}: {gate} requires a manual-check evidence entry with {authorization}",
        )
        return

    # The authorization must NAME the exact obligations it waives (design:
    # target-bound evidence; unrelated authorization text is not authority).
    closes = event.get("closesRunIds") if isinstance(event.get("closesRunIds"), list) else []
    for target_id in closes:
        if not isinstance(target_id, str):
            continue
        # Exact token identity, not substring: 'run-x-extra' in the evidence
        # must NOT authorize target 'run-x' (Sol impl-gate r2 prefix collision).
        token_re = re.compile(rf"(?<![\w.-]){re.escape(target_id)}(?![\w.-])")
        if not token_re.search(manual_refs):
            fail(
                errors,
                f"{run_id}: {gate} manual-check evidence does not name target "
                f"{target_id} exactly — authorization must be target-bound",
            )


def validate_v3_event(event: dict, seen: set[str], errors: list[str]) -> bool:
    error_count_on_entry = len(errors)
    event_id = event.get("eventId")
    for key in sorted(V3_REQUIRED_FIELDS - set(event)):
        fail(errors, f"V3 event missing required field: {key}")
    for key in sorted(set(event) - V3_ALLOWED_FIELDS):
        fail(errors, f"unexpected V3 field: {key}")

    if not isinstance(event_id, str) or not SCRATCH_IDENTIFIER_RE.fullmatch(event_id) or len(event_id) > 128:
        fail(errors, f"{event_id}: eventId must be a bounded namespace-safe string")
    else:
        identity = f"v3:{event_id.casefold()}"
        if identity in seen:
            fail(errors, f"duplicate eventId: {event_id}")
        seen.add(identity)
    operation_id = event.get("operationId")
    if (
        not isinstance(operation_id, str)
        or not SCRATCH_IDENTIFIER_RE.fullmatch(operation_id)
        or len(operation_id) > 128
    ):
        fail(errors, f"{event_id}: operationId must be a bounded namespace-safe string")
    if not isinstance(event.get("fingerprint"), str) or not SHA256_RE.fullmatch(event["fingerprint"]):
        fail(errors, f"{event_id}: fingerprint must be 64 lowercase hex characters")
    prior_head = event.get("priorHead")
    if prior_head != "GENESIS" and (
        not isinstance(prior_head, str) or not SHA256_RE.fullmatch(prior_head)
    ):
        fail(errors, f"{event_id}: priorHead must be GENESIS or 64 lowercase hex characters")
    recorded_at = event.get("recordedAt")
    if not isinstance(recorded_at, str) or re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z",
        recorded_at,
        re.ASCII,
    ) is None:
        fail(errors, f"{event_id}: recordedAt must be a strict UTC timestamp")
    if event.get("eventType") not in V3_EVENT_TYPES:
        fail(errors, f"{event_id}: invalid eventType {event.get('eventType')!r}")
    if not isinstance(event.get("payload"), dict):
        fail(errors, f"{event_id}: payload must be an object")
    return len(errors) == error_count_on_entry


@dataclass(frozen=True)
class HistoricalArtifactAuthorization:
    """A single raw V2 PASS position which may have a missing archived artifact."""

    raw_line_ordinal: int
    raw_line_sha256: str
    event_sha256: str
    run_id: str
    artifact: str
    artifact_revision_sha256: str


@dataclass(frozen=True)
class LedgerProjectionRowV1:
    """One immutable effective-ledger row bound to its physical source row."""

    event: dict
    raw_line_ordinal: int
    raw_line_sha256: str
    raw_event_sha256: str
    transformation: str = "raw"
    obligation_id: str | None = None
    predecessor_operation_id: str | None = None
    projection_profile: tuple[str, int] | None = None
    _current_inputs: object | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class WorkItemObligationRowV1:
    """One currently open lifecycle obligation with its immutable source identity."""

    run_id: str
    event: Mapping[str, object]
    raw_line_ordinal: int
    raw_line_sha256: str
    raw_event_sha256: str
    projected_event_sha256: str
    source_kind: str
    obligation_id: str | None
    predecessor_operation_id: str | None


@dataclass(frozen=True)
class LedgerAuthorityV1:
    launch_eligible: bool
    terminal_eligible: bool
    revise_target_eligible: bool
    closer_eligible: bool
    artifact_evidence_eligible: bool


@dataclass(frozen=True)
class HistoricalLedgerHoldV1:
    source_prefix_sha256: str
    source_prefix_bytes: int
    raw_line_ordinal: int
    raw_line_sha256: str
    admission_run_id: str
    event: Mapping[str, object]
    authority_before: LedgerAuthorityV1
    disposition_run_id: str | None = None
    _disposition_failed: bool = field(default=False, compare=False, repr=False)
    _current_inputs: object | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class _LedgerQualificationObservationV1:
    diagnostic: str
    raw_line_ordinal: int
    raw_line_sha256: str
    historical_admission_run_id: str | None
    transferred_obligation_id: str | None = None


@dataclass(frozen=True)
class WorkItemObligationStateV1:
    open_revise: tuple[WorkItemObligationRowV1, ...]
    open_launches: tuple[WorkItemObligationRowV1, ...]
    unresolved_history: tuple[HistoricalLedgerHoldV1, ...] = ()
    _current_result: object | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class CapturedWorkItemHistoryObservationV1:
    """History evidence only; never a terminal action or completion verdict."""

    selection: Literal["present", "absent", "unavailable"]
    ledger_sha256: str | None
    acquisition_complete: bool
    diagnostics: tuple[str, ...]
    obligations: WorkItemObligationStateV1 | None
    authority_by_raw_line: Mapping[int, LedgerAuthorityV1] | None
    _current_item: object | None = field(default=None, compare=False, repr=False)

    @staticmethod
    def _result_diagnostics(result, *, strict):
        errors = [*result.diagnostics, *result.obligation_diagnostics(strict=strict, history=True)]
        if result[2] or result[3] or result.context.unresolved_history:
            fail(errors, "WI-LEGACY-COMPLETION-HISTORY: original history has unresolved obligations")
        return tuple(errors)

    def operation_diagnostics(self):
        """Receive the captured observation for current completion, retaining its audit."""
        item = self._current_item
        if not self.acquisition_complete or not isinstance(item, _CapturedHistoryPath):
            return (*self.diagnostics, "WI-LEDGER-OPERATION-RESULT: captured selection unavailable")
        try:
            item.verify()
            selected = item._at(item.binding.repository_root / item.binding.original_ledger_path)
            if self.selection == "absent":
                expected = (f"missing ledger: {selected}",) if item.binding.criteria.ledger_required else ()
                if (not selected.exists() and self.ledger_sha256 is None and self.obligations is None
                    and self.authority_by_raw_line is None and self.diagnostics == expected):
                    return expected
                return (*self.diagnostics, "WI-LEDGER-OPERATION-RESULT: captured absence association differs")
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            return (*self.diagnostics, f"WI-LEDGER-OPERATION-RESULT: captured selection changed: {exc}")
        state = self.obligations
        result = state._current_result if type(state) is WorkItemObligationStateV1 else None
        owner = _context_evaluation(result.context) if type(result) is _CurrentReductionV1 else None
        if (self.selection != "present" or owner is None or not owner.target_matches(item)
            or self.ledger_sha256 != hashlib.sha256(owner.selected_input.raw).hexdigest()
            or self.diagnostics != self._result_diagnostics(result,
                strict=owner.item.binding.criteria.owner_contract == "current")):
            return (*self.diagnostics, "WI-LEDGER-OPERATION-RESULT: captured history/result association differs")
        errors = []
        received = result.receive(owner.item, errors)
        if received is None:
            return (*self.diagnostics, *errors, "WI-LEDGER-OPERATION-RESULT: captured receiving unavailable")
        return received.operation_diagnostics(requested_positions=(), strict=True)


@dataclass(frozen=True)
class LedgerCompatibilityArtifactSetV1:
    ledger_bytes_by_path: Mapping[str, bytes]
    h1_manifest_path: str
    h1_manifest_bytes: bytes
    ledger_manifest_path: str
    ledger_manifest_bytes: bytes
    registry_bytes: bytes
    receipt_bytes_by_path: Mapping[str, bytes]
    participant_locations_by_path: Mapping[str, object] = field(default_factory=dict)
    _selected_inputs: tuple[object, ...] = field(default=(), compare=False, repr=False)
    historical_wire_bytes_by_path: Mapping[str, bytes] = field(default_factory=dict)


@dataclass(frozen=True)
class _LedgerH1PartitionV1:
    entries: tuple[Mapping[str, object], ...]
    open_revise_identity_sha256: str
    open_revise_oracle_sha256: str
    participant_locations_by_path: Mapping[str, object]
    activation_state: Literal["active", "revoked"]
    h1_projection_partition: tuple[
        str, str, str, str, tuple[tuple[int, str], ...]
    ]


class _LedgerH1AcquisitionError(RuntimeError):
    def __init__(self, failure_id: str, logical_ledger_path: str) -> None:
        super().__init__(failure_id, logical_ledger_path)
        self.failure_id = failure_id
        self.logical_ledger_path = logical_ledger_path


@dataclass(frozen=True)
class RuntimeLedgerRowV1:
    event: Mapping[str, object]
    raw_line_ordinal: int
    raw_line_sha256: str
    raw_body_sha256: str
    projected_event_sha256: str
    epoch: Literal[
        "raw", "manifest-profile", "sealed-prefix", "strict-suffix",
        "disposed-suffix", "disposed-raw", "transferred", "migration-replaced",
        "historical-custody",
    ]
    authority: LedgerAuthorityV1
    projection_transformation: str = field(default="raw", compare=False)
    raw_event_sha256: str | None = None
    obligation_id: str | None = None
    predecessor_operation_id: str | None = None
    _current_inputs: object | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class LedgerEventValidityV1:
    current_schema_valid: bool
    authority: LedgerAuthorityV1


@dataclass(frozen=True)
class SuffixDispositionNoticeV1:
    notice_id: Literal["WI-LEDGER-COMPAT-SUFFIX-DISPOSED-NONAUTHORIZING"]
    ledger_path: str
    raw_line_ordinal: int
    raw_line_sha256: str
    run_id: str
    disposition_run_id: str
    disposition_line_ordinal: int


@dataclass(frozen=True)
class LedgerCompatibilityObservationV1:
    activation_state: Literal["inactive", "active", "revoked", "invalid"]
    failure_ids: tuple[str, ...]
    diagnostics: tuple[str, ...]
    disposition_notices: tuple[SuffixDispositionNoticeV1, ...] = ()


@dataclass(frozen=True)
class LedgerCompatibilityViewV1:
    wire: Mapping[str, object]
    projected_view_sha256: str
    reduction: Mapping[str, object]


@dataclass(frozen=True)
class LedgerValidationContextV1:
    selected_ledger_path: str
    rows: tuple[RuntimeLedgerRowV1, ...]
    view: LedgerCompatibilityViewV1 | None
    observation: LedgerCompatibilityObservationV1
    group_open_revise_ids: tuple[str, ...]
    group_open_launch_ids: tuple[str, ...]
    invocation_token: object
    historical_pass_custody: Mapping[tuple[int, str, str, str], str] = field(
        default_factory=lambda: MappingProxyType({})
    )
    unresolved_history: tuple[HistoricalLedgerHoldV1, ...] = ()
    history_custody: tuple[HistoricalLedgerHoldV1, ...] = ()
    _current_owner: object | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class _LedgerH1SelectedV1:
    classification: Literal["ordinary-nonmember", "member", "invalid"]
    partition: _LedgerH1PartitionV1 | None
    context: LedgerValidationContextV1 | None


@dataclass(frozen=True)
class _LedgerInvocationTokenV1:
    rows_by_path: Mapping[str, tuple[RuntimeLedgerRowV1, ...]]
    h1_projection_partition: tuple[
        str, str, str, str, tuple[tuple[int, str], ...]
    ]


@dataclass(frozen=True)
class _HistoryCustodyInvocationTokenV1:
    rows: tuple[RuntimeLedgerRowV1, ...]


def _history_context_token(rows: tuple[RuntimeLedgerRowV1, ...]) -> object:
    return _HistoryCustodyInvocationTokenV1(rows) if any(row.epoch == "historical-custody" for row in rows) else object()



_NO_LEDGER_AUTHORITY = LedgerAuthorityV1(False, False, False, False, False)


@dataclass
class _CurrentPredicateV1:
    """One selected predicate; acquisition failure cannot be promoted on receiving."""

    kind: Literal["exists", "absent", "file", "custody", "candidate-custody", "bytes", "retained", "captured-owner"]
    path: object
    accepted: bool
    item: object | None = None
    locator: str | None = None
    digest: str | None = None
    snapshot: object | None = None
    expected_bytes: bytes | None = None
    diagnostic: str | None = None
    artifact_locator: _ArtifactLocatorV1 | None = None

    def qualify(self) -> bool:
        owner = load_lifecycle_owner()
        try:
            if self.artifact_locator is not None and not self.artifact_locator.qualify():
                self.diagnostic = "WI-LEDGER-CUSTODY-STALE-TARGET: selected artifact locator association changed"
                return False
            if self.kind == "captured-owner":
                self.path.owner_input.verify()
                good = True
            elif isinstance(self.path, _CapturedHistoryPath):
                relative = self.path.relative_to(self.path.binding.repository_root).as_posix()
                record = next((record for record in self.path.binding.files
                               if record.original_path == relative), None)
                if record is not None:
                    owner._verify_captured_file(record.snapshot, "WI-LEGACY-COMPLETION-DRIFT")
                    good = self.digest is None or hashlib.sha256(record.snapshot.data).hexdigest() == self.digest
                else:
                    # Only the exact selected absence is admissible here. Never
                    # turn it into an original-path/native fallback read.
                    good = self.kind == "absent" and not self.path.owner_input.exists(self.path.path)
            elif self.kind == "exists":
                good = self.path.exists()
            elif self.kind == "absent":
                good = not self.path.exists()
            elif self.kind == "file":
                good = self.path.is_file()
            elif self.kind == "candidate-custody":
                good = not (self.path.exists() or self.path.is_symlink()) or _ordinary_custody_snapshot(
                    self.item, self.locator, self.digest)
            elif self.kind == "custody":
                good = _ordinary_custody_snapshot(self.item, self.locator, self.digest)
            elif self.kind == "retained":
                verify_retained_payload(self.snapshot,
                    acquired_input=self.item if isinstance(self.item, _CapturedHistoryPath) else None)
                good = True
            else:
                if self.snapshot is not None:
                    owner._verify_captured_file(self.snapshot, "WI-LEDGER-CUSTODY-STALE-TARGET")
                    good = self.snapshot.data == self.expected_bytes
                else:
                    current = owner._capture_file_snapshot(
                        self.path, failure_id="WI-LEDGER-CUSTODY-STALE-TARGET")
                    good = current.data == self.expected_bytes
            return self.accepted and good
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            self.diagnostic = f"{getattr(exc, 'failure_id', 'WI-LEDGER-CUSTODY-STALE-TARGET')}: {exc}"
            return False


@dataclass
class _PreparedCurrentEventV1:
    static_errors: tuple[str, ...] = ()
    requirements: list[tuple[_CurrentPredicateV1, str]] = field(default_factory=list)

    def require(self, predicate: _CurrentPredicateV1, message: str) -> None:
        self.requirements.append((predicate, message))

    def errors(self) -> tuple[str, ...]:
        return self.static_errors + tuple(message for predicate, message in self.requirements
                                          if not predicate.accepted)


class _CurrentEvidenceV1:
    """Prepared event facts and distinct owner-qualified inputs for one calculation."""

    def __init__(self):
        self.predicates: dict[tuple, _CurrentPredicateV1] = {}
        self.events: dict[tuple, _PreparedCurrentEventV1] = {}
        self.packets: dict[bytes, object] = {}
        self.historical_associations: dict[str, list[_CurrentPredicateV1]] = {}
        self.archive_terminals: dict[object, tuple] = {}
        self.historical_authorization_inputs: dict[HistoricalArtifactAuthorization, tuple] = {}
        self.selection_inputs: list[_CurrentPredicateV1] = []
        self.required_keys: tuple[tuple, ...] = ()
        self.captured_selection = None
        self.borrowed_disposition = None
        self.receiving_refusal = ()
        self.relation_diagnostics = None
        self.qualification_observations = None
        self.received = False
        self.artifact_locators = {}
        self.transfer_grants = {}
        self.review_source_errors = {}

    def artifact(self, item, value, label, run_id, errors):
        if not isinstance(value, str):
            return _resolve_work_item_locator(item, value, label, run_id, errors)
        key = (item, value)
        if key not in self.artifact_locators:
            if self.received:
                raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: unprepared artifact locator")
            try:
                self.artifact_locators[key] = _select_artifact_locator(item, value)
            except (ValueError, OSError) as exc:
                self.artifact_locators[key] = str(exc)
        result = self.artifact_locators[key]
        if isinstance(result, str):
            fail(errors, f"{run_id}: {label} {result}")
            return None
        return result

    def path(self, path, *, file=False, absent=False, _locator=None):
        key = ("absent" if absent else "file" if file else "exists", path, _locator)
        if key not in self.predicates:
            if self.received:
                raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: unprepared current path predicate")
            self.predicates[key] = _CurrentPredicateV1(key[0], path,
                not path.exists() if absent else path.is_file() if file else path.exists(),
                artifact_locator=_locator)
        return self.predicates[key]

    def custody(self, item, locator, digest, candidate_blobs=None):
        candidate = candidate_blobs.get(locator) if candidate_blobs is not None else None
        key = ("custody", item, locator, digest, candidate)
        if key not in self.predicates:
            if self.received:
                raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: unprepared custody predicate")
            leaf = item / locator
            good = hashlib.sha256(candidate).hexdigest() == digest if candidate is not None else True
            native_used = candidate is None or leaf.exists() or leaf.is_symlink()
            if native_used:
                good = good and _ordinary_custody_snapshot(item, locator, digest)
            predicate = _CurrentPredicateV1("custody", leaf, good, item, locator, digest)
            if not native_used:
                # Exact immutable candidate bytes are the complete selected input.
                predicate = _CurrentPredicateV1("candidate-custody", leaf, good,
                    item, locator, digest, expected_bytes=candidate)
            self.predicates[key] = predicate
        return self.predicates[key]

    def read_bytes(self, path, *, maximum_bytes=None, require_single_link=False):
        key = ("selected-bytes", path)
        if key not in self.predicates:
            if self.received:
                raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: unprepared selected byte input")
            if isinstance(path, _CapturedHistoryPath):
                raw, snapshot = path.read_bytes(), None
            else:
                owner = load_lifecycle_owner()
                try:
                    snapshot = owner._capture_file_snapshot(
                        path, failure_id="WI-LEDGER-CUSTODY-STALE-TARGET",
                        **({"maximum_bytes": maximum_bytes} if maximum_bytes is not None else {}),
                        require_single_link=require_single_link)
                except owner.LifecycleError as exc:
                    raise OSError(f"{exc.failure_id}: {exc}") from exc
                raw = snapshot.data
            self.predicates[key] = _CurrentPredicateV1("bytes", path, True,
                snapshot=snapshot, expected_bytes=raw)
        else:
            predicate = self.predicates[key]
            if (require_single_link and isinstance(path, Path)
                and predicate.snapshot is not None
                and not predicate.snapshot.require_single_link):
                owner = load_lifecycle_owner()
                try:
                    upgraded = owner._capture_file_snapshot(
                        path, failure_id="WI-LEDGER-CUSTODY-STALE-TARGET",
                        **({"maximum_bytes": maximum_bytes} if maximum_bytes is not None else {}),
                        require_single_link=True)
                except owner.LifecycleError as exc:
                    raise OSError(f"{exc.failure_id}: {exc}") from exc
                if (upgraded.data != predicate.expected_bytes
                    or upgraded.identity != predicate.snapshot.identity
                    or upgraded.parent_chain != predicate.snapshot.parent_chain):
                    raise OSError("WI-LEDGER-CUSTODY-STALE-TARGET: selected input changed while tightening link qualification")
                predicate.snapshot = upgraded
        raw = self.predicates[key].expected_bytes
        if maximum_bytes is not None and len(raw) > maximum_bytes:
            raise ValueError("WI-LEDGER-RESOURCE-INCOMPLETE: selected input exceeds admitted byte allowance")
        return raw

    def read_selection(self, path, *, maximum_bytes=None, require_single_link=False):
        raw = self.read_bytes(path, maximum_bytes=maximum_bytes,
            require_single_link=require_single_link)
        predicate = self.predicates[("selected-bytes", path)]
        if not any(entry is predicate for entry in self.selection_inputs):
            self.selection_inputs.append(predicate)
        return raw

    def adopt_selection(self, predicates):
        for predicate in predicates:
            if type(predicate) is not _CurrentPredicateV1:
                raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: selected input association has an invalid type")
            selected = copy.copy(predicate)
            key = ("selected-source", selected.kind, selected.path, selected.expected_bytes)
            if key not in self.predicates:
                self.predicates[key] = selected
                self.selection_inputs.append(selected)

    def bind_bytes(self, path, raw, *, snapshot=None, _locator=None):
        key = ("bytes", path, raw) if _locator is None else ("bytes", path, raw, _locator)
        if key not in self.predicates:
            if self.received:
                raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: unprepared selected bytes")
            self.predicates[key] = _CurrentPredicateV1("bytes", path, True,
                snapshot=snapshot, expected_bytes=raw, artifact_locator=_locator)
        return self.predicates[key]

    def bind_selection(self, path, raw, *, snapshot=None):
        predicate = self.bind_bytes(path, raw, snapshot=snapshot)
        if not any(entry is predicate for entry in self.selection_inputs):
            self.selection_inputs.append(predicate)
        return predicate

    def bind_captured_selection(self, item):
        binding = item.binding
        mandatory = {binding.original_source_path, binding.original_ledger_path,
                     binding.criteria.criteria_reference, binding.criteria.acquisition_reference}
        if binding.criteria.owner_contract == "archive":
            mandatory.add(f"{binding.original_item_base}/closure.md")
        for record in binding.files:
            logical = item._at(binding.repository_root / record.original_path)
            predicate = self.bind_bytes(logical, record.snapshot.data, snapshot=record.snapshot)
            if record.original_path in mandatory:
                self.selection_inputs.append(predicate)
        key = ("captured-owner", id(item.owner_input))
        self.predicates[key] = _CurrentPredicateV1("captured-owner", item, True)
        self.selection_inputs.append(self.predicates[key])
        self.captured_selection = binding

    def freeze_selection_keys(self):
        required = {id(predicate) for predicate in self.selection_inputs}
        if self.captured_selection is not None:
            used_paths = {predicate.path for prepared in self.events.values()
                          for predicate, _message in prepared.requirements}
            for predicate in self.predicates.values():
                if isinstance(predicate.path, _CapturedHistoryPath) and predicate.path not in used_paths:
                    required.add(id(predicate))
        self.required_keys = tuple(key for key, predicate in self.predicates.items() if id(predicate) in required)
        return self.required_keys

    def selection_qualified(self):
        return all(self.predicates[key].accepted for key in self.required_keys)

    def authority_qualified(self):
        # A receiving refusal is an operation outcome, not a falsified file fact.
        return not self.receiving_refusal and self.selection_qualified()

    def packet(self, rows, proof, item):
        key = _canonical_projection_bytes(proof)
        if key not in self.packets:
            if self.received:
                raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: unprepared proof packet")
            try:
                self.packets[key] = history_disposition_packet(tuple(row.event for row in rows), proof, item)
            except ValueError as exc:
                self.packets[key] = exc
        result = self.packets[key]
        if isinstance(result, ValueError):
            raise ValueError(str(result))
        return result

    def receive(self):
        changed = False
        for predicate in self.predicates.values():
            if predicate.path is None:
                continue
            accepted = predicate.qualify()
            changed |= accepted != predicate.accepted
            predicate.accepted = accepted
        self.received = True
        return changed


@dataclass(frozen=True)
class ResolvedReviewSourceV1:
    """One exact source value received by the current captured-input owner."""

    source_ref: str
    source_sha256: str
    selector_kind: str
    value: object


def _review_json_finite_float(value):
    decoded = float(value)
    if not math.isfinite(decoded):
        raise ValueError("C3-proof-anchor: nonfinite JSON numeric value")
    return decoded


def parse_review_source_anchor_v1(anchor):
    """Validate the new SourceAnchorV1 wire without selecting another read root."""
    if type(anchor) is not dict or set(anchor) != {"source", "sourceSha256", "selector"}:
        raise ValueError("C3-proof-anchor: expected source, sourceSha256 and selector")
    source, selector = anchor["source"], anchor["selector"]
    if (type(source) is not dict or set(source) != {"kind", "ref"}
            or type(source["kind"]) is not str or source["kind"] not in {"review", "artifact"}
            or type(source["ref"]) is not str or not source["ref"].strip()):
        raise ValueError("C3-proof-anchor: invalid confined source reference")
    if type(anchor["sourceSha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", anchor["sourceSha256"]):
        raise ValueError("C3-proof-anchor: sourceSha256 must bind the whole source")
    if type(selector) is not dict:
        raise ValueError("C3-proof-anchor: selector must be an object")
    if selector.get("kind") == "json-value":
        if (set(selector) != {"kind", "path"} or type(selector["path"]) is not list
                or any(not (type(part) is str or type(part) is int and part >= 0)
                       for part in selector["path"])):
            raise ValueError("C3-proof-anchor: json-value requires a literal string/index path")
    elif selector.get("kind") == "utf8-range":
        if (set(selector) != {"kind", "start", "end"}
                or type(selector["start"]) is not int or type(selector["end"]) is not int
                or not 0 <= selector["start"] < selector["end"]):
            raise ValueError("C3-proof-anchor: invalid exclusive UTF-8 byte range")
    else:
        raise ValueError("C3-proof-anchor: unsupported selector kind")
    return _current_json_value(anchor)


def _capture_review_anchor_source(anchor, admitted_sources, inputs):
    anchor = parse_review_source_anchor_v1(anchor)
    if not isinstance(inputs, _CurrentEvidenceV1):
        raise ValueError("C3-proof-anchor: a captured current-evidence owner is required")
    locator = admitted_sources.get(anchor["source"]["ref"])
    if type(locator) is not _ArtifactLocatorV1:
        raise ValueError("C3-proof-anchor: source is outside the actual selected review/evidence domain")
    namespace = inputs.path(locator.selected, file=True, _locator=locator)
    if not any(predicate is namespace for predicate in inputs.selection_inputs):
        inputs.selection_inputs.append(namespace)
    raw = inputs.read_selection(locator.selected)
    if hashlib.sha256(raw).hexdigest() != anchor["sourceSha256"]:
        raise ValueError("C3-proof-anchor: whole-source digest mismatch")
    return anchor, raw


def resolve_review_source_anchor_v1(anchor, *, admitted_sources, inputs):
    """Receive exact captured bytes through existing locator/currentness custody.

    This selects durable claim support or an explicitly selected call-time
    witness. It never interprets a historical subject identifier as a locator.
    """
    anchor, raw = _capture_review_anchor_source(anchor, admitted_sources, inputs)
    text = raw.decode("utf-8", errors="strict")
    selector = anchor["selector"]
    if selector["kind"] == "json-value":
        def reject_constant(value):
            raise ValueError(f"C3-proof-anchor: non-JSON constant {value}")
        try:
            value = json.loads(text, object_pairs_hook=_reject_duplicate_keys,
                               parse_constant=reject_constant, parse_float=_review_json_finite_float)
        except RecursionError as exc:
            raise ValueError("C3-proof-anchor: source JSON exceeds runtime decoder capacity") from exc
        for part in selector["path"]:
            if type(part) is str and type(value) is dict and part in value:
                value = value[part]
            elif type(part) is int and type(value) is list and part < len(value):
                value = value[part]
            else:
                raise ValueError("C3-proof-anchor: literal JSON selection is absent or has wrong type")
    else:
        start, end = selector["start"], selector["end"]
        if end > len(raw):
            raise ValueError("C3-proof-anchor: UTF-8 range exceeds captured source")
        raw[:start].decode("utf-8", errors="strict")
        raw[:end].decode("utf-8", errors="strict")
        value = raw[start:end].decode("utf-8", errors="strict")
    return ResolvedReviewSourceV1(anchor["source"]["ref"], anchor["sourceSha256"],
                                       selector["kind"], value)


def _review_exact_object(value, keys, label):
    if type(value) is not dict or set(value) != set(keys):
        raise ValueError(f"C3-review-proof: {label} has invalid fields")


def _review_nonempty(value, label):
    if type(value) is not str or not value.strip():
        raise ValueError(f"C3-review-proof: {label} must be nonempty")


def _review_anchor_list(value, label, *, empty=False):
    if type(value) is not list or not empty and not value:
        raise ValueError(f"C3-review-proof: {label} requires actual source anchors")
    for anchor in value:
        parse_review_source_anchor_v1(anchor)


def _parse_review_proof_bindings(proof):
    for key in ("target", "reviewerPass"):
        value = proof[key]
        _review_exact_object(value, {"runId", "rawLineSha256"}, key)
        _review_nonempty(value["runId"], key + ".runId")
        if type(value["rawLineSha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", value["rawLineSha256"]):
            raise ValueError("C3-review-proof: invalid raw-row digest")
    _review_exact_object(proof["reports"], {"targetSha256", "passSha256"}, "reports")
    for value in proof["reports"].values():
        if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError("C3-review-proof: invalid whole-report digest")
    _review_exact_object(proof["subject"], {"before", "after"}, "subject")
    for name in ("before", "after"):
        subject = proof["subject"][name]
        _review_exact_object(subject, {"artifactKey", "revision"}, "subject." + name)
        for value in subject.values():
            _review_nonempty(value, "historical subject identifier")
    binding = proof["bindingEvidence"]
    _review_exact_object(binding, {"scope", "angle", "lineage", "nativeReceiving"}, "bindingEvidence")
    _review_exact_object(binding["scope"], {"relation", "sources"}, "scope")
    if binding["scope"]["relation"] not in ("same", "narrower-with-full-target-coverage"):
        raise ValueError("C3-review-proof: unsupported semantic scope relation")
    _review_exact_object(binding["angle"], {"value", "sources"}, "angle")
    _review_nonempty(binding["angle"]["value"], "angle.value")
    _review_exact_object(binding["lineage"], {"sources"}, "lineage")
    for name in ("scope", "angle", "lineage"):
        _review_anchor_list(binding[name]["sources"], name)
    native = binding["nativeReceiving"]
    _review_exact_object(native, {"facts", "sources"}, "nativeReceiving")
    _review_anchor_list(native["sources"], "nativeReceiving.sources", empty=True)
    if type(native["facts"]) is not list or not native["facts"]:
        raise ValueError("C3-review-proof: actual native receiving facts required")
    for fact in native["facts"]:
        if (type(fact) is not dict or not {"kind", "ref"} <= set(fact)
                or not set(fact) <= EVIDENCE_ALLOWED_FIELDS or type(fact["kind"]) is not str
                or fact["kind"] not in EVIDENCE_KINDS):
            raise ValueError("C3-review-proof: invalid native fact evidence")
        _review_nonempty(fact["ref"], "native fact reference")
        if "result" in fact and type(fact["result"]) is not str:
            raise ValueError("C3-review-proof: native fact result must be a string")


def parse_review_closure_proof_v1(proof):
    _review_exact_object(proof, {"version", "target", "reviewerPass", "reports", "subject",
                                "bindingEvidence", "findingEvidence", "receivingMode"}, "proof")
    if type(proof["version"]) is not int or proof["version"] != 1:
        raise ValueError("C3-review-proof: version must be 1")
    if proof["receivingMode"] not in ("structured", "owner-equivalent"):
        raise ValueError("C3-review-proof: unsupported receivingMode")
    _parse_review_proof_bindings(proof)
    finding = proof["findingEvidence"]
    _review_exact_object(finding, {"completeTargetFindings", "dispositions"}, "findingEvidence")
    parse_review_source_anchor_v1(finding["completeTargetFindings"])
    if type(finding["dispositions"]) is not list or not finding["dispositions"]:
        raise ValueError("C3-review-proof: explicit finding dispositions required")
    seen = set()
    for disposition in finding["dispositions"]:
        _review_exact_object(disposition, {"findingId", "targetFinding", "reviewerDisposition"}, "disposition")
        _review_nonempty(disposition["findingId"], "findingId")
        if disposition["findingId"] in seen:
            raise ValueError("C3-review-proof: duplicate finding disposition")
        seen.add(disposition["findingId"])
        parse_review_source_anchor_v1(disposition["targetFinding"])
        parse_review_source_anchor_v1(disposition["reviewerDisposition"])
    return _current_json_value(proof)


@dataclass(frozen=True)
class ResolvedReviewSourceUnitV2:
    source_ref: str
    source_sha256: str
    selector_kind: str
    coordinate: tuple
    document: object
    value: object
    ancestry: tuple


def resolve_review_source_unit_v2(anchor, *, admitted_sources, inputs):
    """One actual tree unit or whole prose, never a guessed byte/JSON join."""
    anchor, raw = _capture_review_anchor_source(anchor, admitted_sources, inputs)
    text = raw.decode("utf-8", errors="strict")
    try:
        document = _review_strict_json(raw)
    except json.JSONDecodeError:
        selector = anchor["selector"]
        if selector["kind"] != "utf8-range" or selector["start"] != 0 or selector["end"] != len(raw):
            raise ValueError("C3-proof-unit: prose authority requires the whole captured UTF-8 report")
        return ResolvedReviewSourceUnitV2(anchor["source"]["ref"], anchor["sourceSha256"],
            "utf8-range", (0, len(raw)), text, text, ())
    except RecursionError as exc:
        raise ValueError("C3-proof-unit: JSON exceeds runtime decoder capacity") from exc
    selector = anchor["selector"]
    if selector["kind"] != "json-value":
        raise ValueError("C3-proof-unit: actual JSON authority requires its literal JSON path")
    value = document
    path = ()
    ancestry = [(path, value)]
    for part in selector["path"]:
        if type(part) is str and type(value) is dict and part in value:
            value = value[part]
        elif type(part) is int and type(value) is list and part < len(value):
            value = value[part]
        else:
            raise ValueError("C3-proof-unit: literal JSON selection absent or wrong type")
        path = (*path, part)
        ancestry.append((path, value))
    return ResolvedReviewSourceUnitV2(anchor["source"]["ref"], anchor["sourceSha256"],
        "json-value", tuple(selector["path"]), document, value, tuple(ancestry))


def parse_review_closure_proof_v2(proof):
    _review_exact_object(proof, {"version", "target", "reviewerPass", "reports", "subject",
        "bindingEvidence", "findingEvidence", "rootSemanticReceiving"}, "proofV2")
    if type(proof["version"]) is not int or proof["version"] != 2:
        raise ValueError("C3-review-proof: version must be 2")
    _parse_review_proof_bindings(proof)
    _review_exact_object(proof["findingEvidence"], {"completeTargetFindings"}, "findingEvidenceV2")
    parse_review_source_anchor_v1(proof["findingEvidence"]["completeTargetFindings"])
    received = proof["rootSemanticReceiving"]
    _review_exact_object(received, {"version", "action", "findings"}, "rootSemanticReceiving")
    if type(received["version"]) is not int or received["version"] not in (1, 2) or received["action"] != "receive-independent-review-claims":
        raise ValueError("C3-review-proof: actual Root semantic receiving action required")
    if type(received["findings"]) is not list or not received["findings"]:
        raise ValueError("C3-review-proof: actual per-finding Root results required")
    seen = set()
    for result in received["findings"]:
        _review_exact_object(result, {"findingId", "targetFinding", "reviewerClaimUnit", "reviewedRevision", "meaning"}, "Root finding result")
        _review_nonempty(result["findingId"], "findingId")
        if result["findingId"] in seen:
            raise ValueError("C3-review-proof: duplicate Root finding result")
        seen.add(result["findingId"])
        parse_review_source_anchor_v1(result["targetFinding"])
        parse_review_source_anchor_v1(result["reviewerClaimUnit"])
        if result["reviewedRevision"] != proof["subject"]["after"]["revision"] or result["meaning"] != "reviewer-explicitly-reverified-corrected-finding":
            raise ValueError("C3-review-proof: per-finding revision/actual positive meaning differs")
    return _current_json_value(proof)


def parse_review_closure_proof(proof):
    if type(proof) is not dict or type(proof.get("version")) is not int:
        raise ValueError("C3-review-proof: actual nested proof version required")
    if proof["version"] == 1:
        return parse_review_closure_proof_v1(proof)
    if proof["version"] == 2:
        return parse_review_closure_proof_v2(proof)
    raise ValueError("C3-review-proof: unsupported nested proof version")


def _review_proof_event_shape(event):
    proofs = event.get("reviewClosureProofs")
    if type(proofs) is not list or not proofs:
        raise ValueError("C3-review-proof: reviewClosureProofs must be nonempty")
    fixed = {"schemaVersion": 2, "role": "lead", "executionRole": "main",
             "eventKind": "standalone", "status": "completed", "gate": "PASS"}
    if event.get("assignedRole") not in (None, "lead"):
        raise ValueError("C3-review-proof: Root receiving cannot claim an assigned reviewer profession")
    if any(event.get(key) != value for key, value in fixed.items()) or any(
            key in event for key in ("launchRunId", "terminalClass", "externalEvidenceRunId",
                                     "reviewArtifactCustody", "externalDispatchId", "authorizing",
                                     "actualExecutionPath", "targetTuple", "closerRunId", "reviewedRole")):
        raise ValueError("C3-review-proof: only truthful standalone Lead/main receiving may carry proofs")
    targets = []
    for proof in proofs:
        parse_review_closure_proof(proof)
        targets.append(proof["target"]["runId"])
    for entry, recognition in _review_contract_references(event):
        for proof in proofs:
            if _review_contract_selects_proof(recognition, proof):
                parse_review_source_contract_evidence(entry)
                if proof["version"] != 2 or proof["rootSemanticReceiving"]["version"] != 2:
                    raise ValueError("C3-source-contract: selected typed obligation cannot be manually downgraded")
    closes = event.get("closesRunIds")
    if (type(closes) is not list or len(set(targets)) != len(targets)
            or len(set(closes)) != len(closes) or set(targets) != set(closes)):
        raise ValueError("C3-review-proof: proof targets must exactly equal unique closesRunIds")


_REVIEW_ASSOCIATION_SEAL = object()


@dataclass(frozen=True)
class QualifiedReviewAssociationV1:
    """Ephemeral current evaluation, never a serialized reviewer verdict/token."""

    receiving_run_id: str
    target_run_id: str
    reviewer_run_id: str
    target_raw_sha256: str
    reviewer_raw_sha256: str
    _seal: object = field(repr=False, compare=False)


def _review_selected_sources(item, events, inputs):
    admitted = {}
    for event in events:
        references = [event.get("artifact")]
        references.extend(entry.get("ref") for entry in event.get("evidence", ())
                          if isinstance(entry, Mapping) and entry.get("kind") in {"artifact", "review"})
        for ref in references:
            if not isinstance(ref, str) or ref in admitted:
                continue
            errors = []
            locator = inputs.artifact(item, ref, "review selected source", event.get("runId"), errors)
            if locator is not None:
                admitted[ref] = locator
    return admitted


def _review_resolve(anchor, admitted, inputs, *, required_ref=None):
    if required_ref is not None and anchor["source"]["ref"] != required_ref:
        raise ValueError("C3-review-proof: finding claim is not from the actual selected reviewer/target report")
    return resolve_review_source_anchor_v1(anchor, admitted_sources=admitted, inputs=inputs).value


def _review_strict_json(raw):
    def nonfinite(value):
        raise ValueError("C3-review-proof: nonfinite JSON constant")
    return json.loads(raw.decode("utf-8", errors="strict"),
                      object_pairs_hook=_reject_duplicate_keys, parse_constant=nonfinite,
                      parse_float=_review_json_finite_float)


def _review_literal_values(value):
    pending = [value]
    while pending:
        selected = pending.pop()
        if type(selected) is dict:
            pending.extend(selected.values())
        elif type(selected) is list:
            pending.extend(selected)
        else:
            yield selected


REVIEW_SOURCE_CONTRACT_KIND = "review-source-contract-binding"
REVIEW_SOURCE_CONTRACT_PROFILE = "review-loop-explicit-six-field-result-v2"


def _review_contract_references(event):
    for entry in event.get("evidence", ()):
        if not isinstance(entry, Mapping) or type(entry.get("result")) is not str:
            continue
        try:
            value = json.loads(entry["result"])
        except (ValueError, TypeError):
            continue  # Ordinary unstructured result prose stays ordinary.
        if type(value) is dict and value.get("kind") == REVIEW_SOURCE_CONTRACT_KIND:
            yield entry, value


def parse_review_source_contract_evidence(entry):
    """Exact existing outer evidence codec; the typed payload is JSON STRING."""
    _review_exact_object(entry, {"kind", "ref", "result"}, "source-contract evidence")
    if entry["kind"] not in {"artifact", "review"} or type(entry["result"]) is not str:
        raise ValueError("C3-source-contract: admitted artifact/review and string result required")
    value = decode_json_object(entry["result"], source="review source contract result")
    if _canonical_projection_bytes(value).decode("utf8") != entry["result"]:
        raise ValueError("C3-source-contract: canonical JSON result string required")
    _review_exact_object(value, {"schemaVersion", "kind", "protocol", "producer", "commission", "delivery", "loop"}, "source-contract binding")
    if type(value["schemaVersion"]) is not int or value["schemaVersion"] != 1 or value["kind"] != REVIEW_SOURCE_CONTRACT_KIND:
        raise ValueError("C3-source-contract: unsupported binding version/kind")
    _review_nonempty(value["protocol"], "actually acquired protocol")
    producer = value["producer"]
    _review_exact_object(producer, {"runId", "rawLineSha256"}, "source-contract producer")
    _review_nonempty(producer["runId"], "source-contract runId")
    if type(producer["rawLineSha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", producer["rawLineSha256"]):
        raise ValueError("C3-source-contract: actual producer raw-row hash required")
    for anchor in (value["commission"], value["delivery"]):
        parse_review_source_anchor_v1(anchor)
    if entry["ref"] != value["commission"]["source"]["ref"]:
        raise ValueError("C3-source-contract: evidence ref must name its actual commission source")
    loop = value["loop"]
    _review_exact_object(loop, {"state", "round", "lane", "attemptId", "artifactRevision"}, "source-contract loop")
    parse_review_source_anchor_v1(loop["state"])
    if type(loop["round"]) is not int or loop["round"] < 1:
        raise ValueError("C3-source-contract: actual positive round required")
    for key in ("lane", "attemptId", "artifactRevision"):
        _review_nonempty(loop[key], "source-contract " + key)
    return value


def _review_contract_selects_proof(binding, proof):
    """Identify possible selected association, never positive promise credit.

    A wrong producer label cannot hide an actual selected raw-row or delivery
    reference. Full genuine producer/commission/delivery qualification follows.
    Unrelated actual promises remain outside this proof's receiving domain.
    """
    producer = binding.get("producer")
    producer = producer if type(producer) is dict else {}
    delivery = binding.get("delivery")
    source = delivery.get("source") if type(delivery) is dict else None
    delivery_ref = source.get("ref") if type(source) is dict else None
    selected = (proof["target"], proof["reviewerPass"])
    reports = {proof["findingEvidence"]["completeTargetFindings"]["source"]["ref"]}
    if proof["version"] == 2:
        reports.update(result["reviewerClaimUnit"]["source"]["ref"] for result in proof["rootSemanticReceiving"]["findings"])
    else:
        reports.update(result["reviewerDisposition"]["source"]["ref"] for result in proof["findingEvidence"]["dispositions"])
    return (any(producer.get("runId") == reference["runId"] for reference in selected)
            or any(producer.get("rawLineSha256") == reference["rawLineSha256"] for reference in selected)
            or any(delivery_ref == report for report in reports))


def prepare_review_source_contract_evidence(event):
    """Forward actual acquired references; never invent a Root semantic act."""
    known = [(entry, parse_review_source_contract_evidence(entry)) for entry, _value in _review_contract_references(event)]
    if not known:
        return
    evidence = event.setdefault("evidence", [])
    for entry, binding in known:
        for anchor in (binding["commission"], binding["delivery"], binding["loop"]["state"]):
            reference = {"kind": anchor["source"]["kind"], "ref": anchor["source"]["ref"]}
            if not any(old.get("kind") in {"artifact", "review"} and old.get("ref") == reference["ref"] for old in evidence):
                evidence.append(reference)
        proofs = event.get("reviewClosureProofs", ())
        relevant = [proof for proof in proofs if _review_contract_selects_proof(binding, proof)]
        for proof in relevant:
            if proof["version"] != 2 or proof["rootSemanticReceiving"]["version"] != 2:
                raise ValueError("C3-source-contract: known-aware receiving version 2 required; no manual downgrade")
            facts = proof["bindingEvidence"]["nativeReceiving"]["facts"]
            if entry not in facts:
                facts.append(_current_json_value(entry))


@dataclass(frozen=True)
class QualifiedReviewSourceContractV1:
    protocol: str
    producer_run_id: str
    producer_raw_sha256: str
    loop_id: str
    round_number: int
    lane: str
    attempt_id: str
    artifact_revision: str
    verdict: str


def _selected_review_contract_inputs(proof, rows, validity, receiver_pos):
    required = []
    for position, row in enumerate(rows[:receiver_pos + 1]):
        event = row.event
        if (event.get("role") != "lead" or event.get("executionRole") != "main"
                or event.get("eventKind") != "standalone" or event.get("gate") != "PASS"
                or event.get("status") != "completed"
                or not validity[position].current_schema_valid
                or not (validity[position].authority.closer_eligible if position == receiver_pos
                        else validity[position].authority.artifact_evidence_eligible)):
            continue
        for entry, recognition in _review_contract_references(event):
            if _review_contract_selects_proof(recognition, proof):
                binding = parse_review_source_contract_evidence(entry)
                if (entry, binding) not in required:
                    required.append((entry, binding))
    receiver = rows[receiver_pos].event
    for entry, _binding in required:
        if entry not in receiver.get("evidence", ()) or entry not in proof["bindingEvidence"]["nativeReceiving"]["facts"]:
            raise ValueError("C3-source-contract: actually acquired selected obligation was not forwarded")
    if required and (proof["version"] != 2 or proof["rootSemanticReceiving"]["version"] != 2):
        raise ValueError("C3-source-contract: known-aware receiving version 2 required; no manual downgrade")
    if proof["version"] == 2 and proof["rootSemanticReceiving"]["version"] == 2 and not required:
        raise ValueError("C3-source-contract: known marker without actual acquired binding supplies no credit")
    return required


def _qualify_review_source_contract(binding, entry, proof, rows, admitted, inputs):
    if binding["protocol"] != REVIEW_SOURCE_CONTRACT_PROFILE:
        raise ValueError("C3-source-contract: actual promised protocol unsupported: " + binding["protocol"])
    producer = binding["producer"]
    role = "target" if producer["runId"] == proof["target"]["runId"] else "reviewerPass"
    if producer != proof[role]:
        raise ValueError("C3-source-contract: producer/run/raw-row association differs")
    candidates = [row for row in rows if row.event.get("runId") == producer["runId"]]
    if len(candidates) != 1 or candidates[0].raw_line_sha256 != producer["rawLineSha256"]:
        raise ValueError("C3-source-contract: actual producer is unavailable")
    row = candidates[0].event
    delivery = binding["delivery"]
    expected_hash = proof["reports"]["targetSha256" if role == "target" else "passSha256"]
    if delivery["source"]["ref"] != row.get("artifact") or delivery["sourceSha256"] != expected_hash:
        raise ValueError("C3-source-contract: delivery is not the actual selected producer report")
    commission = resolve_review_source_unit_v2(binding["commission"], admitted_sources=admitted, inputs=inputs)
    delivered = resolve_review_source_unit_v2(delivery, admitted_sources=admitted, inputs=inputs)
    state = resolve_review_source_unit_v2(binding["loop"]["state"], admitted_sources=admitted, inputs=inputs)
    if delivered.selector_kind != "json-value" or state.selector_kind != "json-value":
        raise ValueError("C3-source-contract: actual L state/result JSON unit required")
    expected_revision = proof["subject"]["before" if role == "target" else "after"]["revision"]
    loop = binding["loop"]
    if loop["artifactRevision"] != expected_revision:
        raise ValueError("C3-source-contract: role-appropriate reviewed revision differs")
    owner = load_review_loop_owner()
    try:
        result = owner.qualify_completed_verdict_result_v2(
            state.value, delivered.value, round_number=loop["round"], lane=loop["lane"],
            attempt_id=loop["attemptId"], artifact_revision=loop["artifactRevision"], require_all_fields=True,
        )
    except (owner.StateError, ValueError, TypeError, KeyError) as exc:
        raise ValueError("C3-source-contract: actual L state/result qualification failed: " + str(exc)) from exc
    expected_verdict = "REVISE" if role == "target" else "PASS"
    if result["verdict"] != expected_verdict or row.get("gate") != expected_verdict:
        raise ValueError("C3-source-contract: actual overall verdict cannot be promoted across producer role")
    return QualifiedReviewSourceContractV1(binding["protocol"], producer["runId"], producer["rawLineSha256"],
        state.value["loop_id"], loop["round"], loop["lane"], loop["attemptId"], loop["artifactRevision"], result["verdict"])


def _qualify_review_semantic_results_v2(proof, admitted, inputs, target_ref, pass_ref, binding_values):
    """4712 actual Root receiving: bind units, do not infer unpromised meaning.

    The literal normalized Root result is a truthful semantic duty over actual
    independent source, not a JSON-only proof that arbitrary prose is positive.
    Known machine constraints are qualified separately through their real owner.
    """
    for anchor, required in [(proof["findingEvidence"]["completeTargetFindings"], target_ref), *(
            pair for result in proof["rootSemanticReceiving"]["findings"]
            for pair in ((result["targetFinding"], target_ref), (result["reviewerClaimUnit"], pass_ref)))]:
        if anchor["source"]["ref"] != required:
            raise ValueError("C3-proof-unit: actual selected target/reviewer source mismatch")
        resolve_review_source_unit_v2(anchor, admitted_sources=admitted, inputs=inputs)



def parse_review_loop_receiving_binding_v1(binding):
    required = {"version", "action", "loop", "reviewedRole", "originalResult",
                "targetSummary", "reviewerSummary", "evidenceLimitations", "proof"}
    _review_exact_object(binding, required, "loop receiving")
    if (type(binding["version"]) is not int or binding["version"] != 1
            or binding["action"] != "receive-original-loop-review-association"):
        raise ValueError("RL-source: explicit current Root receiving required")
    _review_exact_object(binding["loop"], {"loopId", "round", "lane", "attemptId", "artifactRevision"}, "original loop")
    if type(binding["loop"]["round"]) is not int or binding["loop"]["round"] < 1:
        raise ValueError("RL-source: actual positive round required")
    for name in ("loopId", "lane", "attemptId", "artifactRevision"):
        _review_nonempty(binding["loop"][name], "original loop " + name)
    _review_nonempty(binding["evidenceLimitations"], "retained evidence limitations")
    _review_nonempty(binding["reviewedRole"], "actual review profession")
    for name in ("originalResult", "targetSummary", "reviewerSummary"):
        parse_review_source_anchor_v1(binding[name])
    parse_review_closure_proof_v2(binding["proof"])
    return _current_json_value(binding)


def qualify_review_loop_receiving_sources_v1(
    binding, *, state, round_number, lane, attempt_id, artifact_revision,
    item, rows, validity, target_pos, reviewer_pos, initial_receiving=True,
):
    """Read-only CURRENT Root receiving; never synthesize a ledger event or old promise."""
    binding = parse_review_loop_receiving_binding_v1(binding)
    expected_loop = {"loopId": state["loop_id"], "round": round_number, "lane": lane,
                     "attemptId": attempt_id, "artifactRevision": artifact_revision}
    if binding["loop"] != expected_loop:
        raise ValueError("RL-source: exact original loop identity differs")
    _review_nonempty(binding["evidenceLimitations"], "retained evidence limitations")
    _review_nonempty(binding["reviewedRole"], "actual review profession")
    proof = parse_review_closure_proof_v2(binding["proof"])
    target, reviewer = rows[target_pos].event, rows[reviewer_pos].event
    for key, pos in (("target", target_pos), ("reviewerPass", reviewer_pos)):
        if proof[key] != {"runId": rows[pos].event["runId"], "rawLineSha256": rows[pos].raw_line_sha256}:
            raise ValueError("RL-source: actual terminal row binding differs")
    if (not target_pos < reviewer_pos or reviewer.get("gate") != "PASS"
            or reviewer.get("status") != "completed"
            or not validity[reviewer_pos].authority.artifact_evidence_eligible
            or reviewer.get("executionRole") != "internal"
            or reviewer.get("role") in {"lead", "consultant", "external-worker", "external-reviewer"}
            or target.get("role") != binding["reviewedRole"]
            or reviewer.get("role") != binding["reviewedRole"]):
        raise ValueError("RL-source: actual independent reviewer profession is unqualified")
    if target.get("launchRunId") is not None and target.get("launchRunId") == reviewer.get("launchRunId"):
        raise ValueError("RL-source: original and replacement cannot share one launch")
    artifact = state["rounds"][round_number - 1]["artifact"]
    subject = {"artifactKey": artifact.get("snapshot", "git-commit"), "revision": artifact_revision}
    if proof["subject"] != {"before": subject, "after": subject}:
        raise ValueError("RL-source: unchanged frozen subject binding differs")
    original_anchor = parse_review_source_anchor_v1(binding["originalResult"])
    target_anchor = parse_review_source_anchor_v1(binding["targetSummary"])
    reviewer_anchor = parse_review_source_anchor_v1(binding["reviewerSummary"])
    if (target_anchor["sourceSha256"] != proof["reports"]["targetSha256"]
            or reviewer_anchor["sourceSha256"] != proof["reports"]["passSha256"]):
        raise ValueError("RL-source: selected retained summary/report identity differs")
    inputs = _CurrentEvidenceV1()
    admitted = _review_selected_sources(item, (target, reviewer), inputs)
    for anchor, event in ((target_anchor, target), (reviewer_anchor, reviewer)):
        ref, digest = anchor["source"]["ref"], anchor["sourceSha256"]
        if ref != event.get("artifact"):
            if ref != "review-artifact-custody/" + digest or not _ordinary_custody_snapshot(item, ref, digest):
                raise ValueError("RL-source: only existing verified immutable summary custody is admitted")
            if initial_receiving:
                selected = admitted.get(event.get("artifact"))
                if selected is None or hashlib.sha256(inputs.read_selection(selected.selected)).hexdigest() != digest:
                    raise ValueError("RL-source: captured summary differs from the actual source at receiving")
            capture_errors = []
            locator = inputs.artifact(item, ref, "current Root summary custody", event["runId"], capture_errors)
            if locator is None or capture_errors:
                raise ValueError("RL-source: summary custody unavailable")
            admitted[ref] = locator
    original_ref = original_anchor["source"]["ref"]
    errors = []
    if original_ref not in admitted:
        locator = inputs.artifact(item, original_ref, "actual original loop result", target["runId"], errors)
        if locator is None or errors:
            raise ValueError("RL-source: original result source unavailable")
        admitted[original_ref] = locator
    original = resolve_review_source_unit_v2(original_anchor, admitted_sources=admitted, inputs=inputs)
    if original.selector_kind != "json-value":
        raise ValueError("RL-source: preserved original result JSON required, not a guessed summary")
    loop_owner = load_review_loop_owner()
    loop_owner.qualify_completed_verdict_result_v2(
        state, original.value, round_number=round_number, lane=lane, attempt_id=attempt_id,
        artifact_revision=artifact_revision,
    )
    if original.value.get("verdict") != "REVISE":
        raise ValueError("RL-source: original result is not the completed refusal")
    summaries = []
    for anchor, event, expected_gate in ((target_anchor, target, "REVISE"),
                                         (reviewer_anchor, reviewer, "PASS")):
        unit = resolve_review_source_unit_v2(anchor, admitted_sources=admitted, inputs=inputs)
        if unit.value in (None, "", [], {}) or type(unit.value) is str and unit.value.strip() == "PASS":
            raise ValueError("RL-source: bare label is not retained review evidence")
        # JSON summaries select an actual verdict-bearing report object, never
        # a scalar claim fragment that can hide its typed parent.
        if unit.selector_kind == "json-value" and (type(unit.value) is not dict or unit.value.get("verdict") != expected_gate):
            raise ValueError("RL-source: actual typed verdict report boundary required")
        # Respect exposed typed claims; whole prose remains Root's semantic duty.
        if type(unit.value) is dict:
            for key, expected in (("role", binding["reviewedRole"]), ("scope", event.get("scope")),
                                  ("angle", proof["bindingEvidence"]["angle"]["value"]),
                                  ("verdict", expected_gate), ("artifact_revision", artifact_revision)):
                if key in unit.value and unit.value[key] != expected:
                    raise ValueError("RL-source: exposed summary " + key + " contradicts receiving")
        summaries.append(unit)
        recorded = event.get("artifactRevision")
        if isinstance(recorded, str) and recorded.startswith(("sha256:", "git:")) and recorded != artifact_revision:
            raise ValueError("RL-source: exposed frozen subject revision differs")
        if isinstance(recorded, str) and re.fullmatch(r"[0-9a-fA-F]{64}", recorded):
            if recorded.lower() != anchor["sourceSha256"]:
                raise ValueError("RL-source: exposed report revision differs")
        if event.get("lane") is not None and event["lane"] != proof["bindingEvidence"]["angle"]["value"]:
            raise ValueError("RL-source: exposed review angle differs")
    binding_values = {}
    for name in ("scope", "angle", "lineage", "nativeReceiving"):
        units = [resolve_review_source_unit_v2(anchor, admitted_sources=admitted, inputs=inputs)
                 for anchor in proof["bindingEvidence"][name]["sources"]]
        if name != "nativeReceiving" and not units:
            raise ValueError("RL-source: actual association sources required")
        binding_values[name] = [unit.value for unit in units]
        for unit in units:
            if unit.value in (None, "", [], {}):
                raise ValueError("RL-source: empty actual association source")
            if name == "angle" and unit.selector_kind == "json-value" and type(unit.value) is str:
                if unit.value != proof["bindingEvidence"]["angle"]["value"]:
                    raise ValueError("RL-source: actual typed angle differs")
            if name == "nativeReceiving" and type(unit.value) is dict:
                if {"authorRunId", "reviewerRunId"} <= set(unit.value):
                    if unit.value["authorRunId"] == unit.value["reviewerRunId"] or unit.value["reviewerRunId"] != reviewer["runId"]:
                        raise ValueError("RL-source: exposed native independence contradicts receiving")
    _qualify_review_semantic_results_v2(proof, admitted, inputs, original_ref,
                                        reviewer_anchor["source"]["ref"], binding_values)
    if original.value.get("blockers") and type(original.value["blockers"]) is not list:
        raise ValueError("RL-source: original blocker collection is not qualified")
    field = "blockers" if original.value.get("blockers") else "rationale"
    expected_collection = (*original.coordinate, field)
    complete = resolve_review_source_unit_v2(proof["findingEvidence"]["completeTargetFindings"],
                                             admitted_sources=admitted, inputs=inputs)
    if complete.source_ref != original_ref or complete.coordinate != expected_collection:
        raise ValueError("RL-source: complete original refusal collection was not selected")
    claims = proof["rootSemanticReceiving"]["findings"]
    expected_paths = [(*expected_collection, i) for i in range(len(original.value["blockers"]))] if field == "blockers" else [expected_collection]
    if len(claims) != len(expected_paths):
        raise ValueError("RL-source: original obligations were omitted")
    identifiers = {claim["findingId"] for claim in claims}
    # Inspect own fields on the selected report's ancestry, not unrelated
    # historical siblings in a shared report document.
    for pass_report in [summaries[1].value, *(v for _c, v in summaries[1].ancestry)]:
        if type(pass_report) is dict and "priorFindingDispositions" in pass_report:
            dispositions = pass_report["priorFindingDispositions"]
            if type(dispositions) is not list:
                raise ValueError("RL-source: actual reviewer dispositions unavailable")
            relevant = [entry for entry in dispositions
                        if type(entry) is dict and entry.get("id") in identifiers]
            if (len(relevant) != len(identifiers)
                    or {entry.get("id") for entry in relevant} != identifiers
                    or any(entry.get("verdict") != "verified" for entry in relevant)):
                raise ValueError("RL-source: exposed dispositions do not verify every original finding")
    for claim, expected_path in zip(claims, expected_paths):
        before = resolve_review_source_unit_v2(claim["targetFinding"], admitted_sources=admitted, inputs=inputs)
        after = resolve_review_source_unit_v2(claim["reviewerClaimUnit"], admitted_sources=admitted, inputs=inputs)
        if before.source_ref != original_ref or before.coordinate != expected_path:
            raise ValueError("RL-source: original finding coverage differs")
        if after.value in (None, "", [], {}) or type(after.value) is str and after.value.strip() == "PASS":
            raise ValueError("RL-source: no explicit retained replacement claim")
        if type(before.value) is dict:
            for key in ("id", "findingId"):
                if key in before.value and before.value[key] != claim["findingId"]:
                    raise ValueError("RL-source: exposed original finding identity differs")
        # A selector cannot hide typed finding parents. Overall report/run ids
        # are not finding ids; disposition vocabulary or collection is explicit.
        finding_values = [after.value]
        for coordinate, value in after.ancestry:
            if type(value) is dict and (
                    "findingId" in value
                    or value.get("verdict") in {"verified", "not-verified", "rejected"}
                    or len(coordinate) >= 2 and coordinate[-2] in {"claims", "priorFindingDispositions"}):
                finding_values.append(value)
        for value in finding_values:
            if type(value) is dict:
                for key in ("id", "findingId"):
                    if key in value and value[key] != claim["findingId"]:
                        raise ValueError("RL-source: exposed replacement finding identity differs")
        if type(after.value) is dict and set(after.value) <= {"verdict", "gate", "id", "findingId"}:
            if after.value.get("verdict") != "verified" or after.value.get("id", after.value.get("findingId")) != claim["findingId"]:
                raise ValueError("RL-source: bare overall verdict is not finding re-verification")
        for _coordinate, value in after.ancestry:
            if type(value) is dict and isinstance(value.get("verdict"), str) and value["verdict"] in {"REVISE", "rejected", "not-verified"}:
                raise ValueError("RL-source: exposed replacement claim is negative")
    # This route must not discard a genuinely acquired stronger commissioning promise.
    for pos, row in enumerate(rows):
        event = row.event
        if (event.get("role") == "lead" and event.get("executionRole") == "main"
                and validity[pos].authority.artifact_evidence_eligible):
            for entry, recognition in _review_contract_references(event):
                if _review_contract_selects_proof(recognition, proof):
                    contract = parse_review_source_contract_evidence(entry)
                    if proof["rootSemanticReceiving"]["version"] != 2:
                        raise ValueError("RL-source: actual prior source-contract promise cannot be downgraded")
                    _qualify_review_source_contract(contract, entry, proof, rows, admitted, inputs)
    inputs.freeze_selection_keys()
    inputs.receive()
    if not inputs.authority_qualified():
        raise ValueError("RL-source: selected evidence changed during receiving")
    return {"original_result_source_sha256": original.source_sha256,
            "target_report_sha256": summaries[0].source_sha256,
            "reviewer_report_sha256": summaries[1].source_sha256}


def receive_review_association_v1(proof, *, resolved_sources, rows, validity, root_receiving):
    """Qualify a genuine reviewer result plus Root's anchored semantic receiving.

    Arbitrary prose is interpreted by the actual receiving owner, not an NLP
    parser. Mechanical receiving binds its exact sources/complete association;
    only the fitting structured adapter mechanically decides claim semantics.
    """
    receiver_pos, inputs = root_receiving
    receiver = rows[receiver_pos].event
    _review_proof_event_shape(receiver)
    index = {}
    for position, row in enumerate(rows):
        index.setdefault(row.event.get("runId"), []).append(position)
    positions = []
    for key in ("target", "reviewerPass"):
        selected = index.get(proof[key]["runId"], ())
        if len(selected) != 1:
            raise ValueError("C3-review-proof: selected row identity is not unique")
        position = selected[0]
        if rows[position].raw_line_sha256 != proof[key]["rawLineSha256"]:
            raise ValueError("C3-review-proof: selected raw-row digest mismatch")
        positions.append(position)
    target_pos, reviewer_pos = positions
    if not target_pos < reviewer_pos < receiver_pos:
        raise ValueError("C3-review-proof: require target < actual reviewer PASS < receiving")
    target, reviewer = rows[target_pos].event, rows[reviewer_pos].event
    if (target.get("gate") != "REVISE" or not validity[target_pos].authority.revise_target_eligible
            or reviewer.get("gate") != "PASS" or reviewer.get("status") != "completed"
            or not validity[reviewer_pos].authority.artifact_evidence_eligible
            or not validity[reviewer_pos].current_schema_valid
            or reviewer.get("executionRole") != "internal" or "terminalClass" in reviewer
            or reviewer.get("role") in {"lead", "consultant", "external-worker", "external-reviewer", "external-brigade"}
            or target.get("workItem") != reviewer.get("workItem")
            or target.get("workItem") != receiver.get("workItem")):
        raise ValueError("C3-review-proof: evidence is not an eligible actual native reviewer PASS")
    target_role = target.get("assignedRole") or target.get("role")
    if target_role == "lead" and target.get("executionRole") == "main":
        profession_ok = (reviewer.get("role") == "qa-engineer" and reviewer.get("reviewedRole") == "lead"
                         and reviewer.get("assignedRole") != "lead"
                         and reviewer.get("closesRunIds") == [target["runId"]])
    else:
        # Native profession is the actual role. An assignedRole label cannot
        # turn an author/another profession into the required reviewer.
        profession_ok = (bool(target_role) and reviewer.get("role") == target_role
                         and reviewer.get("assignedRole") in (None, target_role))
    if not profession_ok:
        raise ValueError("C3-review-proof: actual reviewer profession does not match target authority")
    native_facts = proof["bindingEvidence"]["nativeReceiving"]["facts"]
    if any(fact not in receiver.get("evidence", ()) for fact in native_facts):
        raise ValueError("C3-review-proof: native facts are not actual Root receiving evidence")
    target_ref, pass_ref = target.get("artifact"), reviewer.get("artifact")
    if target_ref not in resolved_sources or pass_ref not in resolved_sources:
        raise ValueError("C3-review-proof: actual reviewer reports unavailable")
    for report_event, digest in ((target, proof["reports"]["targetSha256"]),
                                 (reviewer, proof["reports"]["passSha256"])):
        recorded = report_event.get("artifactRevision")
        if (isinstance(recorded, str) and re.fullmatch(r"[0-9a-fA-F]{64}", recorded)
                and recorded.lower() != digest):
            raise ValueError("C3-review-proof: selected row's recorded report revision differs")
    report_bytes = []
    for ref, digest in ((target_ref, proof["reports"]["targetSha256"]),
                        (pass_ref, proof["reports"]["passSha256"])):
        raw = inputs.read_selection(resolved_sources[ref].selected)
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("C3-review-proof: actual report digest mismatch")
        report_bytes.append(raw)
    contracts = _selected_review_contract_inputs(proof, rows, validity, receiver_pos)
    for entry, binding in contracts:
        _qualify_review_source_contract(binding, entry, proof, rows, resolved_sources, inputs)
    binding_values = {}
    for name in ("scope", "angle", "lineage", "nativeReceiving"):
        anchors = proof["bindingEvidence"][name]["sources"]
        if proof["version"] == 2:
            binding_values[name] = [resolve_review_source_unit_v2(anchor, admitted_sources=resolved_sources, inputs=inputs).value for anchor in anchors]
        else:
            binding_values[name] = [_review_resolve(anchor, resolved_sources, inputs) for anchor in anchors]
        if proof["version"] == 1 and any(value in (None, "", [], {}) for value in binding_values[name]):
            raise ValueError("C3-review-proof: empty actual binding claim")
    for value in binding_values["nativeReceiving"]:
        # Check actually exposed separate-assignment facts where this existing
        # JSON shape supplies them. Missing host IDs add no new attestation gate.
        if proof["version"] == 1 and type(value) is dict and {"authorRunId", "reviewerRunId"} <= set(value):
            if (value["authorRunId"] == value["reviewerRunId"]
                    or value["reviewerRunId"] != reviewer["runId"]):
                raise ValueError("C3-review-proof: exposed native author/reviewer assignment conflicts")
    if proof["version"] == 2:
        _qualify_review_semantic_results_v2(proof, resolved_sources, inputs, target_ref, pass_ref, binding_values)
        return QualifiedReviewAssociationV1(receiver["runId"], target["runId"], reviewer["runId"],
            rows[target_pos].raw_line_sha256, rows[reviewer_pos].raw_line_sha256, _REVIEW_ASSOCIATION_SEAL)
    if proof["receivingMode"] != "structured":
        raise ValueError("C3-review-proof: unproved opaque V1 semantic prototype requires actual V2 Root receiving; no automatic upgrade")
    finding = proof["findingEvidence"]
    complete = _review_resolve(finding["completeTargetFindings"], resolved_sources, inputs,
                               required_ref=target_ref)
    selected = []
    for disposition in finding["dispositions"]:
        selected.append((disposition["findingId"],
            _review_resolve(disposition["targetFinding"], resolved_sources, inputs, required_ref=target_ref),
            _review_resolve(disposition["reviewerDisposition"], resolved_sources, inputs, required_ref=pass_ref)))
    # Complete structured identifier collections remain mechanically complete
    # even when the reviewer claim itself needs owner-equivalent text receiving.
    actual_ids = None
    if type(complete) is list and complete:
        if all(type(entry) is dict and type(entry.get("id")) is str for entry in complete):
            actual_ids = [entry["id"] for entry in complete]
        elif all(type(entry) is str for entry in complete):
            actual_ids = complete
    if actual_ids is not None:
        if (any(not value.strip() for value in actual_ids)
                or len(set(actual_ids)) != len(actual_ids)
                or set(actual_ids) != {entry[0] for entry in selected}):
            raise ValueError("C3-review-proof: complete actual finding collection is not fully associated")
        for identifier, target_claim, _pass_claim in selected:
            if target_claim not in complete or (type(target_claim) is dict
                    and target_claim.get("id") != identifier) or (type(target_claim) is str
                    and target_claim != identifier):
                raise ValueError("C3-review-proof: actual target finding/source identifier mismatch")
    # Mode chooses a fitting representation, never permission to contradict
    # an actually exposed typed claim or omit an actual typed target finding.
    reports = []
    for raw in report_bytes:
        try:
            reports.append(_review_strict_json(raw))
        except (ValueError, UnicodeError):
            if proof["receivingMode"] == "structured":
                raise
            reports.append(None)  # Actual prose remains owner-equivalent input.
    target_report, pass_report = reports
    identifiers = [entry[0] for entry in selected]
    if type(target_report) is dict and "blockerDetails" in target_report:
        exposed = target_report["blockerDetails"]
        if (type(exposed) is not list or not exposed
                or any(type(entry) is not dict or type(entry.get("id")) is not str
                       or not entry["id"].strip() for entry in exposed)):
            raise ValueError("C3-review-proof: ambiguous actual typed target findings")
        exposed_ids = [entry["id"] for entry in exposed]
        if len(set(exposed_ids)) != len(exposed_ids) or set(exposed_ids) != set(identifiers):
            raise ValueError("C3-review-proof: actual typed target findings are not fully associated")
    relevant = None
    if type(pass_report) is dict and "priorFindingDispositions" in pass_report:
        actual_dispositions = pass_report["priorFindingDispositions"]
        if type(actual_dispositions) is not list:
            raise ValueError("C3-review-proof: actual reviewer finding dispositions unavailable")
        relevant = [entry for entry in actual_dispositions
                    if type(entry) is dict and entry.get("id") in identifiers]
        if (len(relevant) != len(identifiers) or {entry.get("id") for entry in relevant} != set(identifiers)
                or any(entry.get("verdict") != "verified" for entry in relevant)):
            raise ValueError("C3-review-proof: reviewer did not explicitly verify every target finding")
    if any(type(claim) is dict and claim.get("id") == identifier
           and "verdict" in claim and claim["verdict"] != "verified"
           for identifier, _target, claim in selected):
        raise ValueError("C3-review-proof: selected actual typed reviewer disposition is not verified")
    if proof["receivingMode"] == "structured":
        if (type(target_report) is not dict or type(pass_report) is not dict
                or complete != target_report.get("blockerDetails") or type(complete) is not list or not complete):
            raise ValueError("C3-review-proof: actual complete structured target findings required")
        identifiers = [entry.get("id") if type(entry) is dict else None for entry in complete]
        if any(type(value) is not str or not value.strip() for value in identifiers) or len(set(identifiers)) != len(identifiers):
            raise ValueError("C3-review-proof: ambiguous complete target finding collection")
        if relevant is None:
            raise ValueError("C3-review-proof: actual reviewer finding dispositions unavailable")
        if set(identifiers) != {entry[0] for entry in selected}:
            raise ValueError("C3-review-proof: supplied association omits actual target findings")
        for finding_id, target_claim, pass_claim in selected:
            if (target_claim not in complete or type(target_claim) is not dict
                    or target_claim.get("id") != finding_id or pass_claim not in relevant
                    or pass_claim.get("id") != finding_id or pass_claim.get("verdict") != "verified"):
                raise ValueError("C3-review-proof: anchored finding/disposition mismatch")
        lineage_values = list(_review_literal_values(binding_values["lineage"]))
        before_revision = proof["subject"]["before"]["revision"]
        after_revision = proof["subject"]["after"]["revision"]
        pass_inputs = list(_review_literal_values(pass_report.get("inputPins")))
        if (before_revision not in lineage_values or after_revision not in lineage_values
                or not (before_revision in pass_inputs or proof["reports"]["targetSha256"] in pass_inputs)):
            raise ValueError("C3-review-proof: actual correction lineage/source correspondence is absent")
        for name, report in (("before", target_report), ("after", pass_report)):
            if report.get("artifact_revision") != proof["subject"][name]["revision"]:
                raise ValueError("C3-review-proof: actual reviewed subject revision mismatch")
        angle = proof["bindingEvidence"]["angle"]["value"]
        if not binding_values["angle"] or any(value != angle for value in binding_values["angle"]):
            raise ValueError("C3-review-proof: actual structured review angle mismatch")
        scopes = binding_values["scope"]
        if len(scopes) < 2 or any(type(value) is not list for value in scopes):
            raise ValueError("C3-review-proof: actual target/reviewer semantic scope selections required")
        if proof["bindingEvidence"]["scope"]["relation"] == "same":
            scope_ok = all(value == scopes[0] for value in scopes[1:])
        else:
            scope_ok = all(all(entry in scopes[0] for entry in value) for value in scopes[1:])
        if not scope_ok:
            raise ValueError("C3-review-proof: actual semantic review scope mismatch")
    else:
        # The actual Root semantic action owns interpretation of differently
        # represented claims. This verifies anchored support, not its prose.
        if complete in (None, "", [], {}) or any(
                target_claim in (None, "", [], {}) or pass_claim in (None, "", [], {})
                or type(pass_claim) is str and pass_claim.strip() == "PASS"
                for _identifier, target_claim, pass_claim in selected):
            raise ValueError("C3-review-proof: bare PASS/empty text is not an explicit actual finding claim")
    return QualifiedReviewAssociationV1(receiver["runId"], target["runId"], reviewer["runId"],
        rows[target_pos].raw_line_sha256, rows[reviewer_pos].raw_line_sha256, _REVIEW_ASSOCIATION_SEAL)


def _review_proof_source_anchors(proof):
    for part in proof["bindingEvidence"].values():
        yield from part["sources"]
    finding = proof["findingEvidence"]
    yield finding["completeTargetFindings"]
    if proof["version"] == 2:
        for result in proof["rootSemanticReceiving"]["findings"]:
            yield result["targetFinding"]
            yield result["reviewerClaimUnit"]
    else:
        for disposition in finding["dispositions"]:
            yield disposition["targetFinding"]
            yield disposition["reviewerDisposition"]


def _prepare_review_proof_inputs(rows, item, inputs):
    """Acquire durable proof dependencies before the existing owner freezes selection.

    Qualification happens later with actual masks; this phase only prepares the
    exact sources selected by those actual row/event references. Failures stay
    with this invocation; no later recapture can invent a new preimage.
    """
    index = {}
    for row in rows:
        run_id = row.event.get("runId")
        # Opaque historical IDs remain diagnostic data, never proof references.
        if type(run_id) is str and run_id:
            index.setdefault(run_id, []).append(row.event)
    for row in rows:
        event = row.event
        if "reviewClosureProofs" not in event:
            continue
        key = (item, _canonical_projection_bytes(dict(event)))
        if key in inputs.review_source_errors:
            continue
        inputs.review_source_errors[key] = None
        try:
            _review_proof_event_shape(event)
            for proof in event["reviewClosureProofs"]:
                targets = index.get(proof["target"]["runId"], ())
                reviewers = index.get(proof["reviewerPass"]["runId"], ())
                if len(targets) != 1 or len(reviewers) != 1:
                    raise ValueError("C3-review-proof: selected source rows are not unique")
                admitted = _review_selected_sources(item, (*targets, *reviewers, event), inputs)
                for ref in (targets[0].get("artifact"), reviewers[0].get("artifact")):
                    if ref not in admitted:
                        raise ValueError("C3-review-proof: selected report source unavailable")
                    inputs.read_selection(admitted[ref].selected)
                anchors = list(_review_proof_source_anchors(proof))
                for entry, recognition in _review_contract_references(event):
                    if _review_contract_selects_proof(recognition, proof):
                        contract = parse_review_source_contract_evidence(entry)
                        anchors.extend((contract["commission"], contract["delivery"], contract["loop"]["state"]))
                for anchor in anchors:
                    resolver = resolve_review_source_unit_v2 if proof["version"] == 2 else resolve_review_source_anchor_v1
                    resolver(anchor, admitted_sources=admitted, inputs=inputs)
        except (ValueError, TypeError, KeyError, OSError, UnicodeError, RecursionError) as exc:
            inputs.review_source_errors[key] = str(exc)


def _receive_review_associations(rows, validity, item, inputs, errors):
    qualified = {}
    if not any("reviewClosureProofs" in (row.event if isinstance(row, RuntimeLedgerRowV1) else row) for row in rows):
        return qualified
    if item is None or inputs is None:
        fail(errors, "C3-review-proof: owner-qualified source receiving is required")
        return qualified
    for position, row in enumerate(rows):
        event = row.event
        if "reviewClosureProofs" not in event:
            continue
        try:
            _review_proof_event_shape(event)
            prepared_error = inputs.review_source_errors.get((item, _canonical_projection_bytes(dict(event))))
            if prepared_error:
                raise ValueError(prepared_error)
            if not validity[position].authority.closer_eligible:
                raise ValueError("C3-review-proof: Root receiving event is invalidated/unqualified")
            index = {candidate.event.get("runId"): candidate.event for candidate in rows}
            pending = {}
            for proof in event["reviewClosureProofs"]:
                target = index.get(proof["target"]["runId"], {})
                reviewer = index.get(proof["reviewerPass"]["runId"], {})
                admitted = _review_selected_sources(item, (target, reviewer, event), inputs)
                association = receive_review_association_v1(proof, resolved_sources=admitted,
                    rows=rows, validity=validity, root_receiving=(position, inputs))
                pending[(event["runId"], association.target_run_id)] = association
            qualified.update(pending)
        except (ValueError, TypeError, KeyError, OSError, UnicodeError) as exc:
            fail(errors, f"{event.get('runId')}: {exc}")
    return qualified


def capture_review_settlement_witnesses(item, event):
    """Call-time only first-placement witnesses; never later durable selectors."""
    if "reviewClosureProofs" not in event:
        return ()
    _review_proof_event_shape(event)
    inputs = _CurrentEvidenceV1()
    for proof in event["reviewClosureProofs"]:
        for subject in proof["subject"].values():
            errors = []
            locator = inputs.artifact(item, subject["artifactKey"], "settlement witness", event["runId"], errors)
            if locator is None:
                raise ValueError("; ".join(errors))
            predicate = inputs.path(locator.selected, file=True, _locator=locator)
            inputs.selection_inputs.append(predicate)
            try:
                raw = inputs.read_selection(locator.selected)
            except OSError as exc:
                raise ValueError(f"C3-review-proof: first-settlement witness unavailable: {exc}") from exc
            revision = subject["revision"]
            content_digest = re.fullmatch(r"(?:sha256:)?([0-9a-f]{64})", revision)
            if content_digest and hashlib.sha256(raw).hexdigest() != content_digest.group(1):
                raise ValueError("C3-review-proof: first-settlement subject witness digest mismatch")
    inputs.receive()
    if any(not predicate.accepted for predicate in inputs.selection_inputs):
        raise ValueError("C3-review-proof: first-settlement witness currentness failed")
    return tuple(inputs.selection_inputs)


def _associate_admission_preimage_rows(
    physical: list[bytes], rows: Iterable[RuntimeLedgerRowV1],
) -> list[RuntimeLedgerRowV1]:
    """Bind each physical row once by its exact ordinal and body digest."""
    failure = "WI-LEDGER-HISTORY-BINDING: original physical row association differs"
    index: dict[tuple[int, str], RuntimeLedgerRowV1 | None] = {}
    for row in rows:
        ordinal, digest = row.raw_line_ordinal, row.raw_body_sha256
        if type(ordinal) is not int or type(digest) is not str:
            raise ValueError(failure)
        if 1 <= ordinal <= len(physical):
            key = (ordinal, digest)
            index[key] = None if key in index else row
    result = []
    for ordinal, line in enumerate(physical, 1):
        digest = hashlib.sha256(line.rstrip(b"\r\n")).hexdigest()
        row = index.get((ordinal, digest))
        if row is None:
            raise ValueError(failure)
        result.append(row)
    return result


def _current_json_value(value, *, _row_event_snapshots=None):
    """Detach JSON values without converting their container or key shapes."""
    return _visit_current_json_value(value, set(), _row_event_snapshots)


def _visit_current_json_value(member, active, _row_event_snapshots):
    if type(member) in (str, int, float, bool, type(None)):
        return member
    if type(member) not in (dict, list):
        raise TypeError("current projection requires JSON objects and arrays")
    identity = id(member)
    # These are already validated private copies made for this context image.
    if _row_event_snapshots is not None and _row_event_snapshots.get(identity) is member:
        return member
    if identity in active:
        raise ValueError("current projection contains a cycle")
    active.add(identity)
    try:
        if type(member) is list:
            return [entry if type(entry) is str else _visit_current_json_value(entry, active, _row_event_snapshots) for entry in member]
        for key in member:
            if type(key) is not str:
                raise TypeError("current projection requires string object keys")
        return {key: entry if type(entry) is str else _visit_current_json_value(entry, active, _row_event_snapshots)
            for key, entry in member.items()}
    finally:
        active.remove(identity)


def _current_object(value):
    # Only the explicit public object adapters admit our shallow read-only wrapper.
    if type(value) not in (dict, MappingProxyType):
        raise TypeError("current projection requires an object")
    return _current_json_value(dict(value))


def _current_authority_image(authority):
    if type(authority) is not LedgerAuthorityV1:
        raise TypeError("current projection requires local authority")
    values = [authority.launch_eligible, authority.terminal_eligible,
        authority.revise_target_eligible, authority.closer_eligible, authority.artifact_evidence_eligible]
    if any(type(value) is not bool for value in values):
        raise TypeError("current authority requires boolean axes")
    return values


def _current_rows_image(rows, *, _row_event_snapshots=None):
    if type(rows) is not tuple or any(type(row) is not RuntimeLedgerRowV1 for row in rows):
        raise TypeError("current projection requires local row tuples")
    image = [[_current_object(row.event), row.raw_line_ordinal, row.raw_line_sha256,
        row.raw_body_sha256, row.projected_event_sha256, row.epoch,
        _current_authority_image(row.authority), row.projection_transformation,
        row.raw_event_sha256, row.obligation_id, row.predecessor_operation_id,
        id(row._current_inputs) if row._current_inputs is not None else None] for row in rows]
    if _row_event_snapshots is not None:
        for projected_row in image:
            event = projected_row[0]
            _row_event_snapshots[id(event)] = event
    return image


def _current_holds_image(holds):
    if type(holds) is not tuple or any(type(hold) is not HistoricalLedgerHoldV1 for hold in holds):
        raise TypeError("current projection requires local custody tuples")
    # _current_inputs is a lexical capability, never a JSON value or a copied graph.
    return [[hold.source_prefix_sha256, hold.source_prefix_bytes, hold.raw_line_ordinal,
        hold.raw_line_sha256, hold.admission_run_id, _current_object(hold.event),
        _current_authority_image(hold.authority_before), hold.disposition_run_id,
        hold._disposition_failed] for hold in holds]


def _current_custody_image(custody):
    if type(custody) not in (dict, MappingProxyType):
        raise TypeError("current projection requires a custody association")
    entries = []
    for key, value in custody.items():
        if type(key) is not tuple:
            raise TypeError("current custody requires tuple keys")
        entries.append([_current_json_value(list(key)), _current_json_value(value)])
    return entries


def _current_context_image(context):
    if type(context) is not LedgerValidationContextV1 or type(context.observation) is not LedgerCompatibilityObservationV1:
        raise TypeError("current projection requires its local context")
    observation = context.observation
    sequences = (context.group_open_revise_ids, context.group_open_launch_ids,
        observation.failure_ids, observation.diagnostics, observation.disposition_notices)
    if any(type(value) is not tuple for value in sequences):
        raise TypeError("current context requires tuple metadata")
    notices = []
    for notice in observation.disposition_notices:
        if type(notice) is not SuffixDispositionNoticeV1:
            raise TypeError("current context requires local notices")
        notices.append([notice.notice_id, notice.ledger_path, notice.raw_line_ordinal,
            notice.raw_line_sha256, notice.run_id, notice.disposition_run_id, notice.disposition_line_ordinal])
    view = context.view
    if view is not None and type(view) is not LedgerCompatibilityViewV1:
        raise TypeError("current context requires its local view")
    view_image = None if view is None else [_current_object(view.wire),
        view.projected_view_sha256, _current_object(view.reduction)]
    # Retain only the private snapshots made below, never the borrowed row events.
    # A new observation constructs a new map and copies each source event again.
    row_event_snapshots = {}

    def rows_image(rows):
        return _current_rows_image(rows, _row_event_snapshots=row_event_snapshots)

    token = context.invocation_token
    if type(token) is _LedgerInvocationTokenV1:
        if type(token.rows_by_path) not in (dict, MappingProxyType) or type(token.h1_projection_partition) is not tuple:
            raise TypeError("current group requires its original shapes")
        partition = token.h1_projection_partition
        if len(partition) != 5 or type(partition[4]) is not tuple or any(type(pair) is not tuple for pair in partition[4]):
            raise TypeError("current group requires its partition tuple")
        token_image = ["group", [[key, rows_image(rows)] for key, rows in token.rows_by_path.items()],
            [*partition[:4], [list(pair) for pair in partition[4]]]]
    elif type(token) is _HistoryCustodyInvocationTokenV1:
        token_image = ["history", rows_image(token.rows)]
    else:
        token_image = ["ordinary"]
    value = [context.selected_ledger_path, rows_image(context.rows), view_image,
        observation.activation_state, list(observation.failure_ids), list(observation.diagnostics), notices,
        list(context.group_open_revise_ids), list(context.group_open_launch_ids), token_image,
        _current_custody_image(context.historical_pass_custody),
        _current_holds_image(context.history_custody), _current_holds_image(context.unresolved_history)]
    return _canonical_projection_bytes(_current_json_value(value, _row_event_snapshots=row_event_snapshots))


def _current_rows_copy(rows):
    return tuple(replace(row, event=MappingProxyType(_current_object(row.event))) for row in rows)


def _current_context_copy(context, owner, *, token=None):
    rows = _current_rows_copy(context.rows) if token is None else token.rows_by_path[context.selected_ledger_path]
    holds = tuple(replace(hold, event=MappingProxyType(_current_object(hold.event))) for hold in context.history_custody)
    held = {id(source): result for source, result in zip(context.history_custody, holds)}
    unresolved = tuple(held[id(hold)] if id(hold) in held else
        replace(hold, event=MappingProxyType(_current_object(hold.event))) for hold in context.unresolved_history)
    view = None if context.view is None else LedgerCompatibilityViewV1(
        MappingProxyType(_current_object(context.view.wire)), context.view.projected_view_sha256,
        MappingProxyType(_current_object(context.view.reduction)))
    if token is None:
        previous = context.invocation_token
        if type(previous) is _LedgerInvocationTokenV1:
            by_path = {path: rows if path == context.selected_ledger_path else _current_rows_copy(values)
                for path, values in previous.rows_by_path.items()}
            token = _LedgerInvocationTokenV1(MappingProxyType(by_path), previous.h1_projection_partition)
        elif type(previous) is _HistoryCustodyInvocationTokenV1:
            token = _HistoryCustodyInvocationTokenV1(rows)
        else:
            token = previous
    return replace(context, rows=rows, view=view, invocation_token=token,
        historical_pass_custody=MappingProxyType(dict(context.historical_pass_custody)),
        history_custody=holds, unresolved_history=unresolved, _current_owner=owner)


_SOURCE_OWNED_CURRENT_TARGET = object()


def _current_target_key(item):
    if type(item) is _CapturedHistoryPath:
        binding = item.binding
        return ("captured", item.path, binding, binding.acquired_input,
            binding.repository_root, binding.work_item, binding.original_source_path,
            binding.original_item_base, binding.original_ledger_path)
    if isinstance(item, Path):
        return ("native", item)
    raise TypeError("current input requires a native or captured target")


class _CurrentReductionV1(tuple):
    """The existing four-tuple together with its exact final owner context."""

    def __new__(cls, values, context, diagnostics, telemetry=None, *, admission_diagnostics=(), current_diagnostics=None, relation_diagnostics=(), qualification_observations=()):
        detached = (tuple(values[0]), tuple(values[1]),
            [_current_object(event) for event in values[2]], [_current_object(event) for event in values[3]])
        result = super().__new__(cls, detached)
        result.context = context
        result.admission_diagnostics = tuple(admission_diagnostics)
        result.current_diagnostics = tuple(diagnostics if current_diagnostics is None else current_diagnostics)
        result.relation_diagnostics = tuple(relation_diagnostics)
        result.qualification_observations = tuple(qualification_observations)
        result.diagnostics = (*result.admission_diagnostics, *result.current_diagnostics,
                              *result.relation_diagnostics, *result.closure_diagnostics)
        result.telemetry = dict(getattr(values, "telemetry", {}) if telemetry is None else telemetry)
        result._semantic_image = result.semantic_image()
        return result

    def semantic_image(self):
        return _canonical_projection_bytes([_current_context_image(self.context).decode("utf-8"),
            list(self[0]), [[entry.current_schema_valid, _current_authority_image(entry.authority)] for entry in self[1]],
            [_current_object(event) for event in self[2]], [_current_object(event) for event in self[3]],
            list(self.diagnostics), list(self.admission_diagnostics), list(self.current_diagnostics), list(self.relation_diagnostics),
            [[value.diagnostic, value.raw_line_ordinal, value.raw_line_sha256, value.historical_admission_run_id,
              value.transferred_obligation_id]
             for value in self.qualification_observations]])

    @property
    def closure_diagnostics(self):
        return tuple(value.diagnostic for value in self.qualification_observations)

    @property
    def current_qualification_diagnostics(self):
        return tuple(value.diagnostic for value in self.qualification_observations
                     if value.historical_admission_run_id is None and value.transferred_obligation_id is None)

    @property
    def veto_diagnostics(self):
        return (*self.admission_diagnostics, *self.current_diagnostics, *self.relation_diagnostics,
                *self.current_qualification_diagnostics)

    def projection_is_bound(self):
        try:
            return self.semantic_image() == self._semantic_image
        except (AttributeError, TypeError, ValueError, UnicodeError, RecursionError):
            return False


    def with_admission(self, diagnostics, errors):
        owner = _context_evaluation(self.context)
        if owner is None:
            fail(errors, "WI-LEDGER-CUSTODY-STALE-TARGET: admission issuer unavailable")
            return None
        received = self.receive(owner.item, errors, qualify=False)
        if received is None:
            return None
        # Legitimate composition advances the issuer generation from its private
        # retained result, never from the outward projection just received.
        return _context_evaluation(received.context).extend_admission(diagnostics)

    def receive(self, item, errors, *, qualify=True, observed_diagnostics=None, strict=False, history=False):
        if observed_diagnostics is not None and tuple(observed_diagnostics) != (
            *self.diagnostics, *self.obligation_diagnostics(strict=strict, history=history)):
            fail(errors, "WI-LEDGER-OPERATION-RESULT: diagnostic/result association differs")
            return None
        owner = _context_evaluation(self.context)
        if owner is None:
            fail(errors, "WI-LEDGER-CUSTODY-STALE-TARGET: current result issuer unavailable")
            return None
        refusal = []
        bound = _sealed_context_is_bound(self.context.rows, self.context, refusal, target=item)
        if bound and not self.projection_is_bound():
            fail(refusal, f"{_binding_failure(self.context.rows)}: captured current result projection differs")
            bound = False
        if not bound:
            if owner.private_selection_is_bound(item):
                return owner.receive_again(receiving_refusal=tuple(refusal), retain_relations=True)
            errors.extend(refusal)
            fail(errors, "WI-LEDGER-CUSTODY-STALE-TARGET: retained current selection unavailable")
            return None
        return owner.receive_again(retain_relations=True) if qualify else self

    def operation_diagnostics(self, *, requested_positions: tuple[int, ...], strict: bool,
                              history: bool = False) -> tuple[str, ...]:
        """Project actual operation requirements without changing authority or observations."""
        if (type(requested_positions) is not tuple or type(strict) is not bool or type(history) is not bool
            or any(type(position) is not int or position < 0 or position >= len(self.context.rows)
                   for position in requested_positions)
            or len(set(requested_positions)) != len(requested_positions)
            or len(self[1]) != len(self.context.rows) or not self.projection_is_bound()):
            return (*self.diagnostics, "WI-LEDGER-OPERATION-RESULT: requested result binding is invalid")
        failures = []
        open_revises = {event.get("runId") for event in self[2]}
        open_launches = {event.get("runId") for event in self[3]}
        for position in requested_positions:
            event = self.context.rows[position].event
            entry = self[1][position]
            run_id = event.get("runId")
            if not entry.current_schema_valid:
                fail(failures, f"WI-LEDGER-OPERATION-EFFECT: {run_id}: requested row lacks current individual validity")
            control = history_owner_control(event)
            if event.get("eventKind") == "launch" and not entry.authority.launch_eligible:
                fail(failures, f"WI-LEDGER-OPERATION-EFFECT: {run_id}: requested launch is not eligible")
            if event.get("eventKind") == "terminal" or ("launchRunId" in event and not control):
                if not entry.authority.terminal_eligible or event.get("launchRunId") in open_launches:
                    fail(failures, f"WI-LEDGER-OPERATION-EFFECT: {run_id}: requested launch settlement was not qualified")
            if event.get("closesRunIds") and (not entry.authority.closer_eligible
                                              or any(target in open_revises for target in event["closesRunIds"])):
                fail(failures, f"WI-LEDGER-OPERATION-EFFECT: {run_id}: requested review closure was not qualified")
        obligations = self.obligation_diagnostics(strict=strict, history=history)
        if failures:
            return (*self.diagnostics, *failures, *obligations)
        return (*self.admission_diagnostics, *self.current_diagnostics, *self.relation_diagnostics,
                *(self.current_qualification_diagnostics if strict else ()), *obligations)


    def consume_status(self, item, errors, current_open_launch_ids):
        result = self.receive(item, errors, qualify=False)
        if result is None:
            return None
        owner = _context_evaluation(result.context)
        previous = owner.borrowed_context
        owner.borrowed_context = result.context
        status_errors = []
        try:
            validate_status(item, result.context, status_errors,
                current_open_launch_ids=current_open_launch_ids if result is self else tuple(
                    event["runId"] for event in result[3] if isinstance(event.get("runId"), str)))
        finally:
            owner.borrowed_context = previous
        result = result.receive(item, errors, qualify=False)
        if result is not None and status_errors:
            result = result.with_admission(tuple(status_errors), errors)
        errors.extend(status_errors)
        return result

    def publish(self, obligation_state_out, authority_state_out):
        _capture_obligation_state(obligation_state_out, self.context.rows, self[2], self[3],
            self.context.unresolved_history, _current_result=self)
        if authority_state_out is not None:
            authority_state_out.append({row.raw_line_ordinal: entry.authority
                for row, entry in zip(self.context.rows, self[1])})

    def obligation_diagnostics(self, *, strict, history=False):
        errors = []
        if strict:
            _history_hold_errors(self.context.history_custody, errors)
            # A recorded reference is diagnostic only; it grants no settlement.
            open_ids = {event["runId"] for event in self[3] if isinstance(event.get("runId"), str)}
            terminal_refs = {}
            rows = self.context.rows
            references_available = len(rows) == len(self[1])
            if open_ids and references_available:
                for position in self[0]:
                    if type(position) is not int or not 0 <= position < len(rows):
                        references_available = False
                        break
                    row = rows[position]
                    launch_id = row.event.get("launchRunId")
                    if (
                        isinstance(launch_id, str) and launch_id in open_ids
                        and row.event.get("eventKind") == "terminal"
                        and row.projection_transformation != "transferred"
                        and row.epoch not in {"disposed-raw", "disposed-suffix", "migration-replaced"}
                    ):
                        terminal_refs.setdefault(launch_id, row)
            for event in self[3]:
                run_id = event.get("runId")
                terminal = terminal_refs.get(run_id) if isinstance(run_id, str) else None
                if not references_available:
                    reason = "terminal reference status unavailable: selected ledger rows do not align with the reduction"
                elif terminal is None:
                    reason = "no active terminal reference to this launch was observed in the available ledger rows"
                else:
                    terminal_id = terminal.event.get("runId")
                    label = f" {terminal_id!r}" if isinstance(terminal_id, str) else ""
                    reason = (
                        f"recorded terminal{label} (line {terminal.raw_line_ordinal}) references this launch "
                        "but did not qualify as a settlement; inspect its diagnostics. "
                        "If evidence is missing or changed, restore the original bytes at the recorded path "
                        "and revalidate without appending another terminal"
                    )
                fail(errors, f"unsettled launch: {run_id} (lane={event.get('lane')!r}) — {reason}")
            for event in self[2]:
                fail(
                    errors,
                    f"open REVISE obligation: {event.get('runId')} (lane={event.get('lane')!r}, "
                    f"artifact={event.get('artifact')!r}) — closes only on re-verification PASS "
                    f"(closesRunIds) or a typed disposition, never on author belief or validator green",
                )
        if history and not strict:
            _history_hold_errors(self.context.history_custody, errors)
        return tuple(errors)


@dataclass(frozen=True)
class _CurrentLedgerSelectionV1:
    item: object
    ledger_path: str
    raw: bytes
    rows: tuple[RuntimeLedgerRowV1, ...]
    historical_pass_custody: Mapping
    candidate_blobs: Mapping
    required_keys: tuple[tuple, ...]
    captured_binding: object | None
    diagnostics: tuple[str, ...]
    semantic_image: bytes
    target_key: tuple


class _CurrentLedgerEvaluationV1:
    """Issuer-owned retained selection, prepared facts, and completed result."""

    def __init__(self, item, selected_path, raw, rows, custody=None, candidate_blobs=None,
                 *, native_rows, inputs=None, prefix_lines=0, raw_v2=True, context=None,
                 archive_rows=None, archive_authorizations=None, normalized_rows=False,
                 selection_diagnostics=()):
        self.item, self.selected_path, self.raw = item, selected_path, raw
        self.base_rows = _current_rows_copy(rows)
        if raw_v2 and any(row.event.get("invalidationMode") == _INVALID_CURRENT_DISPOSITION_MODE for row in rows):
            physical_hashes = {ordinal: hashlib.sha256(line).hexdigest()
                               for ordinal, line in enumerate(raw.splitlines(keepends=True), 1)}
            self.base_rows = tuple(replace(row, raw_line_sha256=physical_hashes.get(row.raw_line_ordinal, ""))
                                   for row in self.base_rows)
        self.custody = MappingProxyType(dict(custody or {}))
        self.candidate_blobs = MappingProxyType(dict(candidate_blobs or {}))
        self.inputs = inputs if inputs is not None else _CurrentEvidenceV1()
        self.prefix_lines, self.raw_v2 = prefix_lines, raw_v2
        self.predecessor = _current_context_copy(context, self) if context is not None else None
        self.archive_rows = None if archive_rows is None else tuple(
            replace(row, event=_current_object(row.event)) for row in archive_rows)
        self.archive_authorizations = archive_authorizations
        self.target_key = _current_target_key(item)
        self._context_image = None
        self.normalized_rows = normalized_rows
        self.context = None
        self.borrowed_context = None
        self.result = None
        if isinstance(item, _CapturedHistoryPath) and not normalized_rows:
            self.inputs.bind_captured_selection(item)
        self._admission_diagnostics = tuple(selection_diagnostics)
        self.selected_input = _CurrentLedgerSelectionV1(self.item, self.selected_path, self.raw,
            _current_rows_copy(native_rows), self.custody, self.candidate_blobs, (),
            self.inputs.captured_selection, self._admission_diagnostics, b"", self.target_key)
        self.selected_input = replace(self.selected_input, semantic_image=self.selection_image())

    def admission_diagnostics(self):
        return self.selected_input.diagnostics if self.selected_input is not None else self._admission_diagnostics

    def bound(self, rows, context, target, errors):
        issued = self.context
        structural = (issued is not None and type(context) is LedgerValidationContextV1
            and rows is issued.rows and context.rows is issued.rows
            and context.invocation_token is issued.invocation_token and context._current_owner is self
            and context.view is issued.view and context.observation is issued.observation
            and context.historical_pass_custody is issued.historical_pass_custody
            and context.history_custody is issued.history_custody
            and context.unresolved_history is issued.unresolved_history
            and (self.borrowed_context is context or (self.selected_input is not None and self.result is not None)))
        if structural:
            # Ordered receiving: structural association, actual operation target,
            # then the independent semantic image. No target I/O has occurred.
            try:
                if target is not _SOURCE_OWNED_CURRENT_TARGET and not self.target_matches(target):
                    fail(errors, "WI-LEDGER-HISTORY-BINDING: current input owner differs")
                    return False
                semantic = (_current_context_image(context) == self._context_image
                    and (self.result is None or self.result.projection_is_bound())
                    and (self.selected_input is None or (
                        self.selection_image() == self.selected_input.semantic_image
                        and self.inputs.captured_selection is self.selected_input.captured_binding
                        and self.target_matches(self.item))))
            except (TypeError, ValueError, UnicodeError, RecursionError):
                semantic = False
            if semantic:
                return True
        fail(errors, f"{_binding_failure(rows)}: supplied context requires its exact local issuer and selection")
        return False

    def target_matches(self, target):
        key = _current_target_key(target)
        expected = self.target_key
        if key[0] == "captured" and expected[0] == "captured":
            return key[1] == expected[1] and key[2] is expected[2] and key[3] is expected[3] and key[4:] == expected[4:]
        return key == expected

    def private_selection_is_bound(self, item):
        if self.selected_input is None or self.result is None:
            return False
        try:
            return (self.target_matches(item) and self.target_matches(self.item)
                and self.selection_image() == self.selected_input.semantic_image
                and self.inputs.captured_selection is self.selected_input.captured_binding
                and self.result.projection_is_bound())
        except (TypeError, ValueError, UnicodeError, RecursionError):
            return False

    def selection_image(self):
        archive = None if self.archive_rows is None else [[_current_object(row.event),
            row.raw_line_ordinal, row.raw_line_sha256, row.raw_event_sha256, row.transformation,
            row.obligation_id, row.predecessor_operation_id,
            None if row.projection_profile is None else list(row.projection_profile)] for row in self.archive_rows]
        captured = self.inputs.captured_selection
        captured_image = None if captured is None else [captured.work_item,
            captured.original_source_path, captured.original_item_base, captured.original_ledger_path,
            [captured.criteria.criteria_reference, captured.criteria.acquisition_reference,
             captured.criteria.ledger_required, captured.criteria.owner_contract],
            [[record.original_path, record.byte_length, record.sha256] for record in captured.files],
            list(captured.absent_paths), [[path, list(members)] for path, members in captured.directory_members.items()]]
        return _canonical_projection_bytes([self.selected_path, hashlib.sha256(self.raw).hexdigest(),
            _current_rows_image(self.selected_input.rows if self.selected_input is not None else ()),
            _current_rows_image(self.base_rows), _current_custody_image(self.custody),
            [[key, hashlib.sha256(value).hexdigest()] for key, value in self.candidate_blobs.items()], archive, captured_image])

    def seal(self, context):
        self._context_image = _current_context_image(context)
        self.context = context
        return context

    def issue_group(self, context):
        # The group assembler supplies a newly authenticated common generation.
        # Its rows came from detached completed results, never a caller edit.
        self.predecessor = _current_context_copy(context, self)
        return self.seal(context)

    def issue(self, rows, holds, diagnostics, notices=(), *, temporary=False):
        template = self.predecessor
        rows = _current_rows_copy(rows)
        if template is not None and isinstance(template.invocation_token, _LedgerInvocationTokenV1):
            previous = template.invocation_token
            by_path = dict(previous.rows_by_path)
            by_path[self.selected_path] = rows
            token = _LedgerInvocationTokenV1(MappingProxyType(by_path), previous.h1_projection_partition)
        else:
            token = _history_context_token(rows)
        observation = LedgerCompatibilityObservationV1(
            template.observation.activation_state if template is not None else "inactive",
            template.observation.failure_ids if template is not None else (),
            tuple(diagnostics), tuple(notices))
        context = LedgerValidationContextV1(self.selected_path, rows,
            template.view if template is not None else None, observation,
            template.group_open_revise_ids if template is not None else (),
            template.group_open_launch_ids if template is not None else (), token,
            self.custody, _unresolved_history(holds), tuple(holds), self)
        self.seal(_current_context_copy(context, self))
        if not temporary:
            self.selected_input = replace(self.selected_input,
                required_keys=self.inputs.freeze_selection_keys(),
                captured_binding=self.inputs.captured_selection, semantic_image=self.selection_image())
        return self.context

    def assemble(self, *, public_derive):
        telemetry = {}
        if self.archive_rows is not None:
            if not self.inputs.received:
                _prepare_review_proof_inputs(self.base_rows, self.item, self.inputs)
            context = self.issue(self.base_rows, (), self.admission_diagnostics())
            self.borrowed_context = context
            try:
                relations = []
                values, diagnostics = _reduce_archived_current_state(self.item, self.archive_rows,
                    context.rows, self.archive_authorizations, self.custody, self.inputs, context, telemetry,
                    _relation_diagnostics_out=relations)
            finally:
                self.borrowed_context = None
            return _CurrentReductionV1(values, context, (*self.admission_diagnostics(), *diagnostics, *relations), telemetry,
                admission_diagnostics=self.admission_diagnostics(), current_diagnostics=diagnostics,
                relation_diagnostics=relations, qualification_observations=self.inputs.qualification_observations or ())
        if not self.inputs.received:
            default_targets = {row.event.get("rawLineOrdinal") for row in self.base_rows
                               if row.event.get("custodyAction") == "admit"
                               and type(row.event.get("rawLineOrdinal")) is int}
            default_targets.update(row.event.get("invalidatesRawLineOrdinal") for row in self.base_rows
                                   if row.event.get("invalidationMode") == _INVALID_CURRENT_DISPOSITION_MODE
                                   and type(row.event.get("invalidatesRawLineOrdinal")) is int)
            for row in self.base_rows:
                if row.epoch == "manifest-profile":
                    continue
                key = _historical_pass_custody_key(row.raw_line_ordinal, row.raw_body_sha256,
                    row.event.get("runId"), row.event.get("artifact"))
                snapshot = self.custody.get(key) if key is not None else None
                if snapshot is None or row.raw_line_ordinal in default_targets:
                    _validate_event(dict(row.event), self.item, set(), [], _inputs=self.inputs)
                if snapshot is not None:
                    _validate_event(dict(row.event), self.item, set(), [],
                                    historical_pass_snapshot=snapshot, _inputs=self.inputs)
        if self.normalized_rows:
            rows = self.base_rows
            notices, suffix_errors = (), ()
        else:
            rows, notices, suffix_errors = _apply_active_suffix_dispositions(
                self.base_rows, self.item, self.selected_path, self.prefix_lines,
                raw_v2=self.raw_v2, allow_orphan=any(row.event.get("schemaVersion") == 1 for row in self.base_rows),
                _inputs=self.inputs)
        predecessor = self.predecessor
        if predecessor is not None:
            token = predecessor.invocation_token
            if isinstance(token, _LedgerInvocationTokenV1):
                by_path = dict(token.rows_by_path)
                by_path[self.selected_path] = rows
                predecessor = replace(predecessor, rows=rows, invocation_token=_LedgerInvocationTokenV1(
                    MappingProxyType(by_path), token.h1_projection_partition))
        if self.normalized_rows:
            holds = predecessor.history_custody if predecessor is not None else ()
            history_errors = ()
        else:
            predecessor = self.issue(rows, (), (), temporary=True)
            self.borrowed_context = predecessor
            try:
                rows, holds, history_errors = _apply_history_custody(predecessor.rows, self.item, self.raw,
                    self.custody, self.candidate_blobs, context=predecessor, _inputs=self.inputs)
            finally:
                self.borrowed_context = None
        if not self.inputs.received:
            _prepare_review_proof_inputs(rows, self.item, self.inputs)
        context = self.issue(rows, holds, (*self.admission_diagnostics(), *suffix_errors, *history_errors), notices)
        errors = [*suffix_errors, *history_errors]
        relations = []
        self.borrowed_context = context
        try:
            values = _reduce_current_state_from_inputs(context.rows, self.item, errors, telemetry,
                context=context, _inputs=self.inputs, public_derive=public_derive,
                _relation_diagnostics_out=relations)
        finally:
            self.borrowed_context = None
        return _CurrentReductionV1(values, context, (*self.admission_diagnostics(), *errors, *relations), telemetry,
            admission_diagnostics=self.admission_diagnostics(), current_diagnostics=errors,
            relation_diagnostics=relations, qualification_observations=self.inputs.qualification_observations or ())

    def complete(self):
        result = self.assemble(public_derive=True)
        if self.inputs.receive():
            result = self.assemble(public_derive=False)
        return self.finish(result)

    def finish(self, result):
        current_errors = [*self.inputs.receiving_refusal, *result.current_diagnostics]
        for key in self.selected_input.required_keys:
            predicate = self.inputs.predicates[key]
            if not predicate.accepted:
                fail(current_errors, predicate.diagnostic or "WI-LEDGER-CUSTODY-STALE-TARGET: required selected input changed")
        diagnostics = (*result.admission_diagnostics, *current_errors, *result.relation_diagnostics)
        qualified = _CurrentReductionV1(result, result.context, diagnostics, result.telemetry,
            admission_diagnostics=result.admission_diagnostics, current_diagnostics=current_errors,
            relation_diagnostics=result.relation_diagnostics, qualification_observations=result.qualification_observations)
        return self.issue_result(qualified)

    def issue_result(self, result):
        # One existing issuer owns association, private values, outward context,
        # result and their semantic seals for the same complete generation.
        retained_context = _current_context_copy(replace(result.context,
            observation=replace(result.context.observation, diagnostics=result.diagnostics)), self)
        self.selected_input = replace(self.selected_input, diagnostics=result.admission_diagnostics)
        self.result = _CurrentReductionV1(result, retained_context, result.diagnostics, result.telemetry,
            admission_diagnostics=result.admission_diagnostics, current_diagnostics=result.current_diagnostics,
            relation_diagnostics=result.relation_diagnostics, qualification_observations=result.qualification_observations)
        context = self.seal(_current_context_copy(retained_context, self))
        return _CurrentReductionV1(self.result, context, result.diagnostics, result.telemetry,
            admission_diagnostics=result.admission_diagnostics, current_diagnostics=result.current_diagnostics,
            relation_diagnostics=result.relation_diagnostics, qualification_observations=result.qualification_observations)

    def admission_preimage(self, original_bytes):
        """Evaluate original physical rows under this operation's authenticated admissions."""
        if (type(original_bytes) is not bytes or not original_bytes or not original_bytes.endswith(b"\n")
            or not self.private_selection_is_bound(self.item) or not self.inputs.authority_qualified()
            or not self.selected_input.raw.startswith(original_bytes)):
            raise ValueError("WI-LEDGER-HISTORY-BINDING: admitted preimage selection differs")
        physical = original_bytes.splitlines(keepends=True)
        original_rows = _associate_admission_preimage_rows(physical, self.base_rows)
        admissions = []
        prefix_digests: dict[int, str] = {}
        invalid_admission = "WI-LEDGER-HISTORY-BINDING: authenticated admission does not bind original rows"
        for hold in self.result.context.history_custody:
            if hold.raw_line_ordinal > len(physical):
                continue
            controls = [row for row in self.base_rows
                        if row.event.get("runId") == hold.admission_run_id]
            prefix_size = hold.source_prefix_bytes
            if (len(controls) != 1 or controls[0].event.get("custodyAction") != "admit"
                or controls[0].event.get("rawLineOrdinal") != hold.raw_line_ordinal
                or controls[0].event.get("sourcePrefixSha256") != hold.source_prefix_sha256
                or controls[0].event.get("sourcePrefixBytes") != prefix_size
                or controls[0].event.get("physicalLineSha256") != hold.raw_line_sha256
                or prefix_size > len(original_bytes)):
                raise ValueError(invalid_admission)
            digest = prefix_digests.get(prefix_size)
            if digest is None:
                digest = hashlib.sha256(original_bytes[:prefix_size]).hexdigest()
                prefix_digests[prefix_size] = digest
            if (digest != hold.source_prefix_sha256
                or hashlib.sha256(physical[hold.raw_line_ordinal - 1]).hexdigest() != hold.raw_line_sha256
                or original_rows[hold.raw_line_ordinal - 1].event != hold.event):
                raise ValueError(invalid_admission)
            # Only validated identity/classification enters this view. Candidate
            # masks, authority_before and later disposal/proof effects are not inputs.
            admissions.append(HistoricalLedgerHoldV1(hold.source_prefix_sha256, hold.source_prefix_bytes,
                hold.raw_line_ordinal, hold.raw_line_sha256, hold.admission_run_id,
                original_rows[hold.raw_line_ordinal - 1].event, _NO_LEDGER_AUTHORITY))
        if not admissions:
            raise ValueError("WI-LEDGER-HISTORY-BINDING: selected admission unavailable")
        current = copy.copy(self)
        current.inputs = copy.copy(self.inputs)
        current.inputs.relation_diagnostics = current.inputs.qualification_observations = None
        current.inputs.borrowed_disposition = None
        current.raw, current.base_rows = original_bytes, tuple(original_rows)
        current.selected_input = current.result = current.context = current.borrowed_context = None
        current.predecessor = self.result.context
        rows, notices, suffix_errors = _apply_active_suffix_dispositions(current.base_rows, self.item,
            self.selected_path, self.prefix_lines, raw_v2=self.raw_v2,
            allow_orphan=any(row.event.get("schemaVersion") == 1 for row in original_rows), _inputs=current.inputs)
        context = current.issue(rows, (), suffix_errors, notices, temporary=True)
        current.borrowed_context = context
        try:
            rows, previous_holds, _errors = _apply_history_custody(context.rows, self.item, original_bytes,
                self.custody, self.candidate_blobs, context=context, _inputs=current.inputs)
        finally:
            current.borrowed_context = None
        by_ordinal = {hold.raw_line_ordinal: hold for hold in admissions}
        by_ordinal.update({hold.raw_line_ordinal: hold for hold in previous_holds})
        context = current.issue(rows, tuple(by_ordinal.values()), suffix_errors, notices, temporary=True)
        current.borrowed_context = context
        try:
            _positions, validity, _revises, _launches = _reduce_current_state_from_inputs(
                context.rows, self.item, [], None, context=context, _inputs=current.inputs,
                public_derive=False, _admission_rows=self.base_rows)
        finally:
            current.borrowed_context = None
        return validity


    def extend_admission(self, diagnostics):
        retained = self.result
        admission = (*diagnostics, *retained.admission_diagnostics)
        return self.issue_result(_CurrentReductionV1(retained, retained.context,
            (*admission, *retained.current_diagnostics, *retained.relation_diagnostics), retained.telemetry,
            admission_diagnostics=admission, current_diagnostics=retained.current_diagnostics,
            relation_diagnostics=retained.relation_diagnostics, qualification_observations=retained.qualification_observations))

    def receive_again(self, *, fresh=False, receiving_refusal=(), retain_relations=False):
        # Prepared immutable schema/history is retained. Receiving only qualifies
        # used owner predicates and recalculates their current-dependent result.
        current = copy.copy(self)
        current.inputs = copy.copy(self.inputs)
        current.inputs.receiving_refusal = (*self.inputs.receiving_refusal, *receiving_refusal)
        current.inputs.relation_diagnostics = self.result.relation_diagnostics if retain_relations else None
        current.inputs.qualification_observations = self.result.qualification_observations if retain_relations else None
        current.inputs.predicates = {}
        current.inputs.events = {}
        current.inputs.packets = dict(self.inputs.packets)
        current.inputs.archive_terminals = dict(self.inputs.archive_terminals)
        # Captured/native owner objects and snapshots remain the exact admitted objects.
        for key, predicate in self.inputs.predicates.items():
            current.inputs.predicates[key] = copy.copy(predicate)
            if fresh and predicate.path is not None:
                current.inputs.predicates[key].accepted = True
        predicates_by_id = {id(value): current.inputs.predicates[key]
                            for key, value in self.inputs.predicates.items()}
        for key, prepared in self.inputs.events.items():
            current.inputs.events[key] = _PreparedCurrentEventV1(prepared.static_errors,
                [(predicates_by_id[id(fact)], message)
                 for fact, message in prepared.requirements])
        current.inputs.archive_terminals = {
            key: (closed, errors, predicates_by_id.get(id(predicate)))
            for key, (closed, errors, predicate) in self.inputs.archive_terminals.items()}
        current.context = current.borrowed_context = current.result = None
        current.inputs.selection_inputs = [current.inputs.predicates[key] for key in self.selected_input.required_keys]
        current.inputs.required_keys = self.selected_input.required_keys
        current.inputs.receive()
        return current.finish(current.assemble(public_derive=False))


def _context_evaluation(context):
    """An explicit issued request has exactly one local issuer, never a raw fallback."""
    if type(context) is LedgerValidationContextV1 and type(context._current_owner) is _CurrentLedgerEvaluationV1:
        return context._current_owner
    return None


def _binding_failure(rows):
    local = [row for row in rows if type(row) is RuntimeLedgerRowV1]
    if any(row.epoch in {"sealed-prefix", "disposed-suffix"} for row in local):
        return "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS"
    if any(row.epoch == "historical-custody" for row in local):
        return "WI-LEDGER-HISTORY-BINDING"
    return "WI-LEDGER-CUSTODY-STALE-TARGET"


def _sealed_context_is_bound(
    rows: Sequence[RuntimeLedgerRowV1],
    context: LedgerValidationContextV1 | None,
    errors: list[str],
    *, target,
) -> bool:
    if context is not None:
        current = _context_evaluation(context)
        if current is None:
            fail(errors, f"{_binding_failure(rows)}: supplied context requires its exact local issuer and selection")
            return False
        if not current.bound(rows, context, target, errors):
            return False
    else:
        if any(type(row) is not RuntimeLedgerRowV1 for row in rows):
            fail(errors, "WI-LEDGER-CUSTODY-STALE-TARGET: unfamiliar runtime rows require explicit plain event values")
            return False
        if any(row.epoch != "raw" or row.projection_transformation != "raw"
               or row.authority != _NO_LEDGER_AUTHORITY for row in rows):
            fail(errors, f"{_binding_failure(rows)}: nonneutral rows require their exact issued context")
            return False
    if any(type(row) is not RuntimeLedgerRowV1 for row in rows):
        fail(errors, f"{_binding_failure(rows)}: unfamiliar runtime row representation")
        return False
    history_rows = tuple(row for row in rows if row.epoch == "historical-custody")
    if history_rows:
        token = context.invocation_token if isinstance(context, LedgerValidationContextV1) else None
        minted = bool(
            isinstance(context, LedgerValidationContextV1) and context.rows is rows
            and ((isinstance(token, _HistoryCustodyInvocationTokenV1) and token.rows is rows)
                 or (isinstance(token, _LedgerInvocationTokenV1)
                     and token.rows_by_path.get(context.selected_ledger_path) is rows))
        )
        admitted = {hold.raw_line_ordinal: hold for hold in context.history_custody} \
            if isinstance(context, LedgerValidationContextV1) and context.rows is rows else {}
        if not minted or any(
            row.raw_line_ordinal not in admitted
            or row.raw_line_sha256 != admitted[row.raw_line_ordinal].raw_line_sha256
            or row.event != admitted[row.raw_line_ordinal].event
            or row.authority != admitted[row.raw_line_ordinal].authority_before
            for row in history_rows
        ):
            fail(errors, "WI-LEDGER-HISTORY-BINDING: custody rows require their exact owner-bound context")
            return False
    if not any(row.epoch in {"sealed-prefix", "disposed-suffix"} for row in rows):
        return True
    valid = bool(
        isinstance(context, LedgerValidationContextV1)
        and context.rows is rows
        and context.observation.activation_state == "active"
        and context.view is not None
        and context.selected_ledger_path == context.view.wire.get("ledgerPath")
        and isinstance(context.invocation_token, _LedgerInvocationTokenV1)
        and context.invocation_token.rows_by_path.get(context.selected_ledger_path)
        is context.rows
    )
    if not valid:
        fail(
            errors,
            "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: sealed-prefix rows require their exact receipt-minted validation context",
        )
    return valid


def _runtime_rows_from_projection(
    rows: Sequence[LedgerProjectionRowV1], *, epoch: Literal["raw", "strict-suffix"] = "raw"
) -> tuple[RuntimeLedgerRowV1, ...]:
    result: list[RuntimeLedgerRowV1] = []
    for row in rows:
        manifest_identity = row.transformation == "manifest-projected" and (
            row.event.get("schemaVersion") == "1.0"
            or row.projection_profile == ("identity-record-v0", 1)
        )
        result.append(RuntimeLedgerRowV1(
            MappingProxyType(copy.deepcopy(row.event)),
            row.raw_line_ordinal,
            row.raw_line_sha256,
            row.raw_line_sha256,
            hashlib.sha256(_canonical_projection_bytes(row.event)).hexdigest(),
            (
                "transferred"
                if row.transformation == "transferred"
                else "manifest-profile"
                if manifest_identity
                else "migration-replaced"
                if row.transformation == "migration-replaced"
                else epoch
            ),
            LedgerAuthorityV1(
                False,
                False,
                bool(
                    manifest_identity
                    and row.event.get("gate") == "REVISE"
                ),
                False,
                False,
            ),
            projection_transformation=row.transformation,
            raw_event_sha256=row.raw_event_sha256 if row.transformation == "transferred" else None,
            obligation_id=row.obligation_id,
            predecessor_operation_id=row.predecessor_operation_id,
            _current_inputs=row._current_inputs,
        ))
    return tuple(result)


def _runtime_rows_from_events(
    events: Sequence[Mapping[str, object]],
) -> tuple[RuntimeLedgerRowV1, ...]:
    return tuple(
        RuntimeLedgerRowV1(
            MappingProxyType(copy.deepcopy(dict(event))),
            position,
            hashlib.sha256(_canonical_projection_bytes(event)).hexdigest(),
            hashlib.sha256(_canonical_projection_bytes(event)).hexdigest(),
            hashlib.sha256(_canonical_projection_bytes(event)).hexdigest(),
            "raw",
            _NO_LEDGER_AUTHORITY,
        )
        for position, event in enumerate(events, start=1)
    )


def _capture_obligation_state(
    sink: list[WorkItemObligationStateV1] | None,
    rows: Sequence[LedgerProjectionRowV1] | Sequence[RuntimeLedgerRowV1],
    open_revise: Sequence[Mapping[str, object]],
    open_launches: Sequence[Mapping[str, object]],
    unresolved_history: tuple[HistoricalLedgerHoldV1, ...] = (),
    *, _current_result=None,
) -> None:
    if sink is None:
        return

    rows_by_run_id = {
        row.event.get("runId"): row
        for row in rows
        if isinstance(row.event.get("runId"), str)
    }

    def bound(events: Sequence[Mapping[str, object]]) -> tuple[WorkItemObligationRowV1, ...]:
        result: list[WorkItemObligationRowV1] = []
        for event in events:
            run_id = event.get("runId")
            row = rows_by_run_id.get(run_id)
            if not isinstance(run_id, str) or row is None:
                continue
            if isinstance(row, LedgerProjectionRowV1):
                raw_event_sha256 = row.raw_event_sha256
                projected_event_sha256 = hashlib.sha256(
                    _canonical_projection_bytes(row.event)
                ).hexdigest()
                source_kind = row.transformation
            else:
                raw_event_sha256 = (row.raw_event_sha256 if row.projection_transformation == "transferred"
                                    else row.raw_body_sha256)
                projected_event_sha256 = row.projected_event_sha256
                source_kind = row.epoch
            result.append(WorkItemObligationRowV1(
                run_id,
                MappingProxyType(copy.deepcopy(dict(row.event))),
                row.raw_line_ordinal,
                row.raw_line_sha256,
                raw_event_sha256,
                projected_event_sha256,
                source_kind,
                getattr(row, "obligation_id", None),
                getattr(row, "predecessor_operation_id", None),
            ))
        return tuple(result)

    sink.append(WorkItemObligationStateV1(bound(open_revise), bound(open_launches), unresolved_history,
                                        _current_result))


def _validity_from_boolean_events(
    rows: Sequence[RuntimeLedgerRowV1], valid: Sequence[bool]
) -> tuple[LedgerEventValidityV1, ...]:
    """Adapt already-owned historical validity into the five closure axes."""

    result = []
    for row, is_valid in zip(rows, valid):
        event = row.event
        mask = LedgerAuthorityV1(
            bool(is_valid and event.get("eventKind") == "launch"),
            bool(is_valid and event.get("eventKind") == "terminal"),
            bool(is_valid and event.get("schemaVersion") == 2 and event.get("gate") == "REVISE"),
            bool(is_valid and event.get("gate") in CLOSURE_GATES and event.get("closesRunIds")),
            bool(is_valid and ("artifact" in event or "evidence" in event)),
        )
        result.append(LedgerEventValidityV1(bool(is_valid), mask))
    return tuple(result)


def _ledger_projection_rows(
    events: list[dict], raw_metadata: list[dict[str, object]], errors: list[str]
) -> tuple[LedgerProjectionRowV1, ...]:
    """Bind parsed events to physical identity once, before any projection."""
    if len(events) != len(raw_metadata):
        _projection_fail(errors, "identity", "raw event identity cardinality differs")
        return ()
    rows: list[LedgerProjectionRowV1] = []
    identities: set[tuple[int, str]] = set()
    for position, (event, metadata) in enumerate(zip(events, raw_metadata), start=1):
        line = metadata.get("line", position)
        line_sha256 = metadata.get("sha256")
        if (
            type(line) is not int
            or line < 1
            or not isinstance(line_sha256, str)
            or SHA256_RE.fullmatch(line_sha256) is None
            or (line, line_sha256) in identities
        ):
            _projection_fail(errors, "topology", "duplicate or invalid raw event identity")
            return ()
        identities.add((line, line_sha256))
        rows.append(
            LedgerProjectionRowV1(
                copy.deepcopy(event), line, line_sha256,
                hashlib.sha256(_canonical_projection_bytes(event)).hexdigest(),
            )
        )
    return tuple(rows)


def _row_metadata(rows: tuple[LedgerProjectionRowV1, ...]) -> list[dict[str, object]]:
    return [{"line": row.raw_line_ordinal, "sha256": row.raw_line_sha256} for row in rows]


def _row_events(rows: tuple[LedgerProjectionRowV1, ...]) -> list[dict]:
    return [row.event for row in rows]


def _validate_event_fields(
    event: dict,
    item: Path,
    seen: set[str],
    errors: list[str],
    *,
    historical_artifact_authorization: HistoricalArtifactAuthorization | None = None,
    historical_pass_snapshot: str | None = None,
    legacy_archived_review_pointer_compat: bool = False,
    telemetry: dict[str, int] | None = None,
    retained_payloads: Mapping[str, object] | None = None,
    _inputs: _CurrentEvidenceV1 | None = None,
    _evidence: _PreparedCurrentEventV1 | None = None,
) -> bool:
    if event.get("schemaVersion") == 3:
        return validate_v3_event(event, seen, errors)
    error_count_on_entry = len(errors)
    if "reviewClosureProofs" in event:
        try:
            _review_proof_event_shape(event)
        except (ValueError, TypeError, KeyError) as exc:
            fail(errors, f"{event.get('runId')}: {exc}")
    required = ["schemaVersion", "runId", "workItem", "role", "executionRole", "status", "gate", "scope", "startedAt", "updatedAt"]
    for key in required:
        if key not in event:
            fail(errors, f"event missing required field: {key}")

    for key in sorted(set(event) - ALLOWED_FIELDS):
        fail(errors, f"unexpected field: {key}")

    run_id = event.get("runId")
    if isinstance(run_id, str):
        folded_run_id = run_id.casefold()
        if folded_run_id in seen:
            fail(errors, f"duplicate runId: {run_id}")
        seen.add(folded_run_id)
    else:
        fail(errors, f"{run_id}: runId must be a string")

    schema_version = event.get("schemaVersion")
    if schema_version not in (1, 2):
        fail(errors, f"{run_id}: schemaVersion must be 1 or 2")
    if schema_version == 1:
        for key in sorted(V2_ONLY_FIELDS & set(event)):
            fail(errors, f"{run_id}: field {key} requires schemaVersion 2")
    for key, min_length in MIN_LENGTHS.items():
        value = event.get(key)
        if not isinstance(value, str) or not value.strip():
            fail(errors, f"{run_id}: {key} must be a non-empty string")
        elif len(value) < min_length:
            fail(errors, f"{run_id}: {key} must be at least {min_length} characters")
    for key in ["assignedRole", "provider", "model", "promptFile", "notes"]:
        if key in event and not isinstance(event.get(key), str):
            fail(errors, f"{run_id}: {key} must be a string")
    if "reviewedRole" in event and (
        event["reviewedRole"] != "lead"
        or event.get("gate") != "PASS"
        or event.get("role") != "qa-engineer"
        or event.get("executionRole") != "internal"
        or not isinstance(event.get("closesRunIds"), list)
        or len(event["closesRunIds"]) != 1
    ):
        fail(errors, f"{run_id}: reviewedRole requires one QA/internal Lead PASS relation (C3-reviewed-role-fail)")
    if event.get("status") not in STATUS_VALUES:
        fail(errors, f"{run_id}: invalid status {event.get('status')!r}")
    gate = event.get("gate")
    if not isinstance(gate, str) or (gate not in GATE_VALUES and not RETURN_GATE_RE.fullmatch(gate)):
        fail(errors, f"{run_id}: invalid gate {event.get('gate')!r}")
    execution_role = event.get("executionRole")
    if execution_role in LEGACY_EXECUTION_ROLES:
        execution_role = LEGACY_EXECUTION_ROLES[execution_role]  # legacy read-mapping (lead -> main)
    if execution_role not in EXECUTION_ROLES:
        fail(errors, f"{run_id}: invalid executionRole {event.get('executionRole')!r}")
    if not isinstance(event.get("scope"), list) or not event.get("scope"):
        fail(errors, f"{run_id}: scope must be a non-empty list")
    elif any(not isinstance(scope, str) or not scope.strip() for scope in event["scope"]):
        fail(errors, f"{run_id}: scope items must be non-empty strings")

    status = event.get("status")
    artifact = event.get("artifact")
    evidence = event.get("evidence")

    artifact_path = None
    artifact_locator = None
    custody = event.get("reviewArtifactCustody")
    if "reviewArtifactCustody" in event:
        wanted = {
            "kind", "targetRunId", "targetRawLineSha256", "sourceWorktreeId",
            "sourceHead", "sourceArtifact", "snapshot", "reviewedSha256",
        }
        digest = custody.get("reviewedSha256") if isinstance(custody, dict) else None
        snapshot = custody.get("snapshot") if isinstance(custody, dict) else None
        valid_shape = (
            isinstance(custody, dict) and set(custody) == wanted
            and custody.get("kind") == "linked-worktree-review-v1"
            and isinstance(custody.get("targetRunId"), str)
            and len(custody["targetRunId"]) >= 8
            and isinstance(custody.get("targetRawLineSha256"), str)
            and SHA256_RE.fullmatch(custody["targetRawLineSha256"]) is not None
            and isinstance(custody.get("sourceWorktreeId"), str)
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", custody["sourceWorktreeId"], re.ASCII) is not None
            and isinstance(custody.get("sourceHead"), str)
            and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", custody["sourceHead"], re.ASCII) is not None
            and isinstance(custody.get("sourceArtifact"), str)
            and _safe_repo_relative(custody["sourceArtifact"])
            and not Path(custody["sourceArtifact"]).is_absolute()
            and isinstance(digest, str) and SHA256_RE.fullmatch(digest) is not None
            and snapshot == f"review-artifact-custody/{digest}"
        )
        if not valid_shape or (
            gate != "PASS" or status != "completed"
            or not isinstance(event.get("closesRunIds"), list)
            or len(event["closesRunIds"]) != 1
            or event.get("artifact") != custody.get("sourceArtifact")
            or event.get("artifactRevision") != digest
        ):
            fail(errors, f"{run_id}: invalid reviewArtifactCustody binding (WI-LEDGER-CUSTODY-SNAPSHOT-MISMATCH)")
        else:
            predicate = _inputs.custody(item, snapshot, digest)
            _evidence.require(predicate,
                f"{run_id}: missing or altered review snapshot (WI-LEDGER-CUSTODY-SNAPSHOT-MISMATCH)")
            artifact_path = item / snapshot
    elif historical_pass_snapshot is not None:
        artifact_path = item / historical_pass_snapshot
        for predicate in _inputs.historical_associations.get(historical_pass_snapshot, ()):
            _evidence.require(predicate, f"{run_id}: historical artifact association or snapshot changed (WI-LEDGER-CUSTODY-SNAPSHOT-MISMATCH)")
    elif artifact:
        artifact_locator = _inputs.artifact(item, artifact, "artifact", run_id, errors)
        artifact_path = artifact_locator.selected if artifact_locator is not None else None
    elif "artifact" in event and not isinstance(artifact, str):
        fail(errors, f"{run_id}: artifact must be a string")

    if "terminalReceiptSha256" in event or "terminalReceiptSizeBytes" in event:
        digest, size = event.get("terminalReceiptSha256"), event.get("terminalReceiptSizeBytes")
        if (event.get("eventKind") != "terminal" or event.get("terminalClass") != "external-nonauthorizing"
            or event.get("actualExecutionPath") != "direct-external-cli" or event.get("authorizing") is not False
            or not isinstance(digest,str) or SHA256_RE.fullmatch(digest) is None
            or type(size) is not int or size <= 0):
            fail(errors, f"{run_id}: external CLI receipt requires paired exact SHA-256 and positive byte count")

    sdk_terminal = (event.get("actualExecutionPath") == "direct-external-sdk"
                    and event.get("eventKind") == "terminal")
    internal_artifact = (event.get("eventKind") == "standalone" and event.get("terminalClass") is None
                         and event.get("actualExecutionPath") is None and not event.get("provider"))
    if "artifactSizeBytes" in event and not ((sdk_terminal or internal_artifact) and artifact):
        fail(errors, f"{run_id}: artifactSizeBytes requires a persisted SDK terminal or internal standalone artifact")
    if (sdk_terminal or (internal_artifact and "artifactSizeBytes" in event)) and artifact:
        digest, size = event.get("artifactRevision"), event.get("artifactSizeBytes")
        if (not isinstance(digest, str) or SHA256_RE.fullmatch(digest) is None
            or type(size) is not int or size < 0):
            fail(errors, f"{run_id}: SDK artifact requires exact SHA-256 artifactRevision and artifactSizeBytes (WI-SDK-ARTIFACT-BINDING)")
        elif artifact_path is not None:
            owner = load_lifecycle_owner()
            try:
                if isinstance(artifact_path, _CapturedHistoryPath):
                    raw, snapshot = artifact_path.read_bytes(), None
                else:
                    snapshot = owner._capture_file_snapshot(artifact_path,
                        failure_id="WI-SDK-ARTIFACT-BINDING", maximum_bytes=size)
                    raw = snapshot.data
                if len(raw) != size or hashlib.sha256(raw).hexdigest() != digest:
                    raise ValueError("received SDK artifact content differs")
                predicate = _inputs.bind_bytes(artifact_path, raw, snapshot=snapshot,
                                               _locator=artifact_locator)
                _evidence.require(predicate,
                    f"{run_id}: received SDK artifact or locator changed (WI-SDK-ARTIFACT-BINDING)")
            except (OSError, ValueError, owner.LifecycleError) as exc:
                fail(errors, f"{run_id}: WI-SDK-ARTIFACT-BINDING: {exc}")

    if evidence is not None:
        validate_evidence(evidence, run_id, errors, gate == "PASS")
        for entry, profile in retained_preimage_profiles(event, item, errors):
            # Explicit captures select runtime bindings, not descriptor schemas.
            if retained_payloads is not None and entry["ref"] not in retained_payloads:
                continue
            try:
                report_data = None
                if (profile["purpose"] in ("retained-work-attachment", _RETAINED_GROUP)
                        and historical_pass_snapshot == profile["provenance"]["snapshot"]):
                    # The append transaction already supplied and bound this
                    # not-yet-published report. Do not look up an invented
                    # item-relative path instead of the selected candidate.
                    candidates = {
                        predicate.expected_bytes
                        for predicate in _inputs.historical_associations.get(historical_pass_snapshot, ())
                        if predicate.kind == "candidate-custody" and predicate.accepted
                        and predicate.item == item and predicate.locator == historical_pass_snapshot
                        and predicate.digest == profile["provenance"]["sha256"]
                        and isinstance(predicate.expected_bytes, bytes)
                    }
                    if len(candidates) > 1:
                        raise ValueError("WI-RETAINED-PREIMAGE: ambiguous candidate assessment custody")
                    if candidates:
                        report_data = next(iter(candidates))
                if profile["purpose"] == _RETAINED_GROUP:
                    # Historical validity binds the report and exact past inventory,
                    # not permanent existence of every member in mutable workspaces.
                    if historical_pass_snapshot != profile["provenance"]["snapshot"]:
                        raise ValueError("WI-RETAINED-PREIMAGE: exact group historical custody required")
                    _read_group_assessment(item, entry, profile, report_data, run_id=event.get("runId"))
                    continue
                snapshot = (capture_retained_preimage_payload(item, entry, profile, report_data=report_data)
                            if retained_payloads is None else retained_payloads[entry["ref"]])
                expected_path = item / entry["ref"]
                if isinstance(expected_path, _CapturedHistoryPath):
                    expected_path = (expected_path.owner_input.current_snapshot(expected_path.path).path
                                     if expected_path._settled_origin() is not None else expected_path.path)
                digest = (snapshot.digest if isinstance(snapshot, _RetainedPackageTreeCapture)
                          else hashlib.sha256(snapshot.data).hexdigest())
                if (snapshot.path != expected_path or snapshot.length != profile["byteCount"]
                    or digest != profile["sha256"]):
                    raise ValueError("WI-RETAINED-PREIMAGE: captured payload binding differs")
                key = ("retained", expected_path, profile["byteCount"], profile["sha256"])
                if isinstance(item, _CapturedHistoryPath):
                    key += (item,)
                predicate = _inputs.predicates.setdefault(key, _CurrentPredicateV1(
                    "retained", expected_path, True, item=item, snapshot=snapshot))
                _evidence.require(predicate, "WI-RETAINED-PREIMAGE: captured payload changed")
            except (ValueError, OSError, load_lifecycle_owner().LifecycleError) as exc:
                fail(errors, str(exc) if str(exc).startswith("WI-RETAINED-PREIMAGE") else f"WI-RETAINED-PREIMAGE: {exc}")

    event_kind = event.get("eventKind")
    if "scratchEvidence" in event:
        _validate_scratch_evidence(event, item, artifact_path, run_id, errors,
                                  _inputs=_inputs, _evidence=_evidence)

    recovery_fields = {
        "invalidatesRunId",
        "invalidatesEventSha256",
        "invalidationMode",
        "invalidatesRawLineOrdinal",
        "custodyAction", "sourcePrefixSha256", "sourcePrefixBytes",
        "rawLineOrdinal", "physicalLineSha256", "historyDisposition",
    }
    if event_kind == "closure-invalidation":
        if schema_version != 2:
            fail(errors, f"{run_id}: closure-invalidation requires schemaVersion 2")
        invalidation_mode = event.get("invalidationMode")
        invalid_current = invalidation_mode == "invalid-current-nonauthorizing"
        historical_custody = invalidation_mode == "historical-custody"
        if not historical_custody:
            for key in ("custodyAction", "sourcePrefixSha256", "sourcePrefixBytes", "rawLineOrdinal", "physicalLineSha256", "historyDisposition"):
                if key in event:
                    fail(errors, f"{run_id}: {key} requires historical-custody mode")
        fixed = {
            "role": "lead",
            "executionRole": "main",
            "status": "completed",
            "gate": "none",
            "scope": [
                "ledger-recovery:invalid-current-nonauthorizing"
                if invalid_current
                else "ledger-recovery:historical-custody" if historical_custody
                else "ledger-recovery:closure-invalidation"
            ],
        }
        for key, wanted in fixed.items():
            if event.get(key) != wanted:
                fail(errors, f"{run_id}: closure-invalidation requires {key}={wanted!r}")
        target_id = event.get("invalidatesRunId")
        digest = event.get("invalidatesEventSha256")
        if not historical_custody and (not isinstance(target_id, str) or len(target_id) < 8):
            fail(errors, f"{run_id}: invalidatesRunId must be a runId string")
        if not historical_custody and (not isinstance(digest, str) or not SHA256_RE.fullmatch(digest)):
            fail(errors, f"{run_id}: invalidatesEventSha256 must be lowercase SHA-256")
        if invalid_current:
            if (
                type(event.get("invalidatesRawLineOrdinal")) is not int
                or event["invalidatesRawLineOrdinal"] < 1
            ):
                fail(errors, f"{run_id}: invalidatesRawLineOrdinal must be a positive integer")
            if event.get("authorizing") is not False:
                fail(errors, f"{run_id}: invalid-current disposition requires authorizing=false")
            if not isinstance(event.get("evidence"), list) or not event["evidence"]:
                fail(errors, f"{run_id}: invalid-current disposition requires evidence")
        elif historical_custody:
            if not isinstance(event.get("custodyAction"), str) or event["custodyAction"] not in {"admit", "dispose"}:
                fail(errors, f"{run_id}: history custody action must be admit or dispose")
            for key in ("sourcePrefixSha256", "physicalLineSha256"):
                if not isinstance(event.get(key), str) or SHA256_RE.fullmatch(event[key]) is None:
                    fail(errors, f"{run_id}: {key} must be lowercase SHA-256")
            for key in ("sourcePrefixBytes", "rawLineOrdinal"):
                if type(event.get(key)) is not int or event[key] < 1:
                    fail(errors, f"{run_id}: {key} must be a positive integer")
            if event.get("authorizing") is not False:
                fail(errors, f"{run_id}: history custody requires authorizing=false")
            if not isinstance(evidence, list) or not evidence:
                fail(errors, f"{run_id}: history custody requires bound evidence")
            if event.get("custodyAction") == "admit" and "historyDisposition" in event:
                fail(errors, f"{run_id}: history admission forbids a disposition")
            if event.get("custodyAction") == "dispose" and not isinstance(event.get("historyDisposition"), dict):
                fail(errors, f"{run_id}: history disposal requires its bound proof descriptor")
        elif invalidation_mode is not None or "invalidatesRawLineOrdinal" in event:
            fail(errors, f"{run_id}: invalid-current disposition mode is invalid")
        forbidden_fields = {
            "launchRunId", "closesRunIds", "artifact", "scratchEvidence",
        }
        if invalid_current or historical_custody:
            forbidden_fields |= {
                "artifactRevision", "terminalClass", "actualExecutionPath",
                "closerRunId", "targetTuple", "migrationAction",
                "normalizationKind", "migratesRunId", "migratesEventSha256",
                "revokesMigrationRunId", "revokesMigrationEventSha256",
                "replacementEvent",
            }
        if historical_custody:
            forbidden_fields |= {"invalidatesRunId", "invalidatesEventSha256", "invalidatesRawLineOrdinal"}
        for forbidden in sorted(forbidden_fields):
            if forbidden in event:
                fail(errors, f"{run_id}: closure-invalidation forbids {forbidden}")
        refs = [entry.get("ref", "") for entry in event.get("evidence", []) if isinstance(entry, dict) and entry.get("kind") == "manual-check"]
        tokens = " ".join(refs).split()
        if not historical_custody and (target_id not in tokens or digest not in tokens):
            fail(errors, f"{run_id}: closure-invalidation manual-check must name exact target and digest tokens")
    elif recovery_fields & set(event):
        for key in sorted(recovery_fields & set(event)):
            fail(errors, f"{run_id}: {key} requires eventKind closure-invalidation")

    migration_fields = {
        "migrationAction", "normalizationKind", "migratesRunId", "migratesEventSha256",
        "revokesMigrationRunId", "revokesMigrationEventSha256", "replacementEvent",
    }
    if event_kind == LEGACY_MIGRATION_KIND:
        fixed = {
            "schemaVersion": 2, "role": "lead", "executionRole": "main",
            "status": "completed", "gate": "none",
        }
        for key, wanted in fixed.items():
            if event.get(key) != wanted:
                fail(errors, f"{run_id}: migration control requires {key}={wanted!r}")
        action = event.get("migrationAction")
        if action == "apply":
            required_fields = {"migratesRunId", "migratesEventSha256", "replacementEvent", "evidence"}
            forbidden_fields = {"revokesMigrationRunId", "revokesMigrationEventSha256", "invalidatesRunId", "invalidatesEventSha256"}
            for key in sorted(required_fields - set(event)):
                fail(errors, f"{run_id}: migration apply requires {key}")
            for key in sorted(forbidden_fields & set(event)):
                fail(errors, f"{run_id}: migration apply forbids {key}")
            target_id = event.get("migratesRunId")
            digest = event.get("migratesEventSha256")
            replacement = event.get("replacementEvent")
            normalization_kind = event.get("normalizationKind", "invalid-finding-class")
            row = LEGACY_MIGRATION_NORMALIZATIONS.get(normalization_kind)
            if row is None or event.get("scope") != row["scope"]:
                fail(errors, f"{run_id}: migration normalizationKind requires exact closed mapping")
            if not isinstance(target_id, str) or len(target_id) < 8:
                fail(errors, f"{run_id}: migratesRunId must be a runId string")
            if not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
                fail(errors, f"{run_id}: migratesEventSha256 must be lowercase SHA-256")
            if not isinstance(replacement, dict):
                fail(errors, f"{run_id}: replacementEvent must be an object")
            else:
                if migration_fields & set(replacement) or recovery_fields & set(replacement):
                    fail(errors, f"{run_id}: replacementEvent cannot be a control event")
                replacement_errors: list[str] = []
                validate_event(replacement, item, set(), replacement_errors)
                for message in replacement_errors:
                    fail(errors, f"{run_id}: replacementEvent invalid: {message}")
            tokens = " ".join(
                entry.get("ref", "") for entry in event.get("evidence", [])
                if isinstance(entry, dict) and entry.get("kind") == "manual-check"
            ).split()
            if target_id not in tokens or digest not in tokens:
                fail(errors, f"{run_id}: migration apply evidence must bind target and digest")
        elif action == "revoke":
            required_fields = {"revokesMigrationRunId", "revokesMigrationEventSha256", "evidence"}
            forbidden_fields = {"migratesRunId", "migratesEventSha256", "replacementEvent", "invalidatesRunId", "invalidatesEventSha256"}
            for key in sorted(required_fields - set(event)):
                fail(errors, f"{run_id}: migration revoke requires {key}")
            for key in sorted(forbidden_fields & set(event)):
                fail(errors, f"{run_id}: migration revoke forbids {key}")
            target_id = event.get("revokesMigrationRunId")
            digest = event.get("revokesMigrationEventSha256")
            if "normalizationKind" in event:
                fail(errors, f"{run_id}: migration revoke forbids normalizationKind")
            if not isinstance(target_id, str) or len(target_id) < 8:
                fail(errors, f"{run_id}: revokesMigrationRunId must be a runId string")
            if not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
                fail(errors, f"{run_id}: revokesMigrationEventSha256 must be lowercase SHA-256")
            tokens = " ".join(
                entry.get("ref", "") for entry in event.get("evidence", [])
                if isinstance(entry, dict) and entry.get("kind") == "manual-check"
            ).split()
            if target_id not in tokens or digest not in tokens:
                fail(errors, f"{run_id}: migration revoke evidence must bind apply and digest")
        else:
            fail(errors, f"{run_id}: migrationAction must be apply or revoke")
        for forbidden in ("launchRunId", "closesRunIds", "artifact", "scratchEvidence"):
            if forbidden in event:
                fail(errors, f"{run_id}: migration control forbids {forbidden}")
    elif migration_fields & set(event):
        for key in sorted(migration_fields & set(event)):
            fail(errors, f"{run_id}: {key} requires eventKind {LEGACY_MIGRATION_KIND}")

    compatible_missing_review_pointer = False
    if gate == "PASS":
        if status != "completed":
            fail(errors, f"{run_id}: PASS gate requires completed status")
        if not artifact:
            fail(errors, f"{run_id}: PASS gate requires artifact")
        authorized_missing = (
            historical_artifact_authorization is not None
            and historical_artifact_authorization.run_id == run_id
            and historical_artifact_authorization.artifact == artifact
            and historical_artifact_authorization.artifact_revision_sha256 == event.get("artifactRevision")
            and historical_artifact_authorization.event_sha256
            == hashlib.sha256(_canonical_projection_bytes(event)).hexdigest()
        )
        if authorized_missing:
            for predicate in _inputs.historical_authorization_inputs.get(historical_artifact_authorization, ()):
                _evidence.require(predicate, f"{run_id}: historical missing-artifact disposition changed")
        availability = _inputs.path(artifact_path, _locator=artifact_locator) if historical_pass_snapshot is None and artifact_path is not None else None
        missing_artifact = availability is not None and not availability.accepted
        compatible_missing_review_pointer = (
            missing_artifact
            and not authorized_missing
            and legacy_archived_review_pointer_compat
        )
        if availability is not None and not authorized_missing and not legacy_archived_review_pointer_compat:
            _evidence.require(availability, f"{run_id}: artifact does not exist: {artifact}")
        if evidence is None:
            fail(errors, f"{run_id}: PASS gate requires evidence")

    if gate == "REVISE" and status not in {"revise", "completed"}:
        fail(errors, f"{run_id}: REVISE gate requires revise or completed status")
    if isinstance(gate, str) and gate.startswith("BLOCKED") and status != "blocked":
        fail(errors, f"{run_id}: BLOCKED gate requires blocked status")

    # --- v2 per-event field checks (closure semantics are ledger-level, see validate_closure) ---
    event_kind = event.get("eventKind")
    if "eventKind" in event and event_kind not in EVENT_KINDS:
        fail(errors, f"{run_id}: invalid eventKind {event_kind!r}")
    if "launchRunId" in event:
        if not isinstance(event.get("launchRunId"), str) or len(event["launchRunId"]) < 8:
            fail(errors, f"{run_id}: launchRunId must be a string of >= 8 chars")
        if event_kind != "terminal":
            fail(errors, f"{run_id}: launchRunId is only legal on eventKind terminal")
    if event_kind == "terminal" and "launchRunId" not in event:
        fail(errors, f"{run_id}: eventKind terminal requires launchRunId")
    _validate_sdk_event(event, errors)
    sdk_route = event.get("actualExecutionPath") == "direct-external-sdk"
    terminal_class = event.get("terminalClass")
    typed_terminal_fields = {
        "terminalClass", "authorizing", "actualExecutionPath", "artifactIdentity",
        "externalDispatchId", "externalEvidenceRunId", "effortMappingLoss", "closerRunId", "targetTuple",
    }
    if terminal_class is not None and terminal_class not in {
        "external-nonauthorizing", "internal-authorizing",
    }:
        fail(errors, f"{run_id}: invalid terminalClass {terminal_class!r}")
    if terminal_class is not None:
        for key in ("authorizing", "actualExecutionPath"):
            if key not in event:
                fail(errors, f"{run_id}: typed terminal requires {key}")
        if not isinstance(event.get("authorizing"), bool):
            fail(errors, f"{run_id}: authorizing must be a boolean")
        if terminal_class == "external-nonauthorizing":
            required = {"assignedRole", "closesRunIds"}
            for key in sorted(required - set(event)):
                fail(errors, f"{run_id}: external terminal requires {key}")
            if event.get("authorizing") is not False:
                fail(errors, f"{run_id}: external terminal requires authorizing=false")
            if event.get("actualExecutionPath") not in {"direct-external-cli", "direct-external-sdk"}:
                fail(errors, f"{run_id}: external terminal requires a direct external execution path")
            selected_sdk = event.get("sdkExecution")
            coordination_actor = (
                sdk_route and type(selected_sdk) is dict
                and (event.get("provider") == "codex" and selected_sdk.get("schemaVersion") in {3, 5}
                     or event.get("provider") in {"copilot", "claude"} and selected_sdk.get("schemaVersion") == 5)
                and selected_sdk.get("operationKind") == {3:"coordination-inference",5:"scoped-child-coordination"}.get(selected_sdk.get("schemaVersion"))
                and event.get("role") == event.get("assignedRole") == "lead"
                and event.get("gate") == "none"
            )
            if event.get("executionRole") not in {
                "external-worker", "external-reviewer", "consultant", "none",
            } and not (coordination_actor and event.get("executionRole") == "main"):
                fail(errors, f"{run_id}: external terminal has invalid executionRole")
            if event.get("closesRunIds") != []:
                fail(errors, f"{run_id}: external terminal requires empty closesRunIds")
            provider = event.get("provider")
            extended = {"externalDispatchId", "externalEvidenceRunId", "effortMappingLoss"}
            if provider in {"codex", "claude"} and not sdk_route:
                for key in sorted(extended & set(event)):
                    fail(errors, f"{run_id}: {provider} external terminal forbids {key}")
            elif provider in {"kimi", "grok"}:
                for key in sorted(extended - set(event)):
                    fail(errors, f"{run_id}: {provider} external terminal requires {key}")
                if event.get("externalEvidenceRunId") != run_id:
                    fail(errors, f"{run_id}: external terminal evidence run must equal its runId")
            elif not sdk_route:
                fail(errors, f"{run_id}: external terminal provider must be codex, claude, kimi, or grok")
        elif terminal_class == "internal-authorizing":
            required = {
                "assignedRole", "artifactIdentity", "externalEvidenceRunId",
                "closerRunId", "targetTuple", "closesRunIds",
            }
            for key in sorted(required - set(event)):
                fail(errors, f"{run_id}: internal terminal requires {key}")
            if event.get("authorizing") is not True:
                fail(errors, f"{run_id}: internal terminal requires authorizing=true")
            if event.get("actualExecutionPath") != "internal":
                fail(errors, f"{run_id}: internal terminal requires internal execution path")
            if event.get("executionRole") != "internal":
                fail(errors, f"{run_id}: internal terminal requires executionRole=internal")
            if event.get("role") != event.get("assignedRole"):
                fail(errors, f"{run_id}: internal terminal role must equal assignedRole")
            try:
                resolver_path = Path(__file__).with_name("resolve-agents-mode.py")
                spec = importlib.util.spec_from_file_location(
                    "_ledger_role_policy_resolver", resolver_path
                )
                if spec is None or spec.loader is None:
                    raise ValueError("resolver unavailable")
                resolver = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(resolver)
                policy, _ = resolver.load_role_policy(Path(__file__).resolve().parents[1])
                final_roles = policy["finalAuthorizingRoles"]
            except (ImportError, OSError, TypeError, ValueError):
                final_roles = []
            if event.get("assignedRole") not in final_roles:
                fail(errors, f"{run_id}: internal terminal requires a canonical final-authorizing role")
            if event.get("closerRunId") != run_id:
                fail(errors, f"{run_id}: closerRunId must equal this internal terminal runId")
            if len(event.get("closesRunIds", [])) != 1:
                fail(errors, f"{run_id}: internal terminal closes exactly one gate")
            target_tuple = event.get("targetTuple")
            if isinstance(target_tuple, dict):
                for field, expected in (
                    ("workItem", event.get("workItem")),
                    ("artifactIdentity", event.get("artifactIdentity")),
                ):
                    if target_tuple.get(field) != expected:
                        fail(errors, f"{run_id}: targetTuple {field} must bind this closer")
                if "externalDispatchId" in event and target_tuple.get("externalDispatchId") != event.get("externalDispatchId"):
                    fail(errors, f"{run_id}: targetTuple externalDispatchId must bind this closer")
            if event.get("closerRunId") in {
                event.get("externalEvidenceRunId"), event.get("externalDispatchId")
            } or event.get("closerRunId") in (event.get("closesRunIds") or []):
                fail(errors, f"{run_id}: closerRunId must be distinct from target and evidence identities")
            if "externalDispatchId" in event and event.get("externalDispatchId") == event.get("externalEvidenceRunId"):
                fail(errors, f"{run_id}: externalDispatchId and externalEvidenceRunId must be distinct")
    elif typed_terminal_fields & set(event):
        disposition_authorizing = (
            event_kind == "closure-invalidation"
            and event.get("invalidationMode") in {"invalid-current-nonauthorizing", "historical-custody"}
        )
        unexpected_typed = typed_terminal_fields & set(event)
        if sdk_route and event_kind == "launch":
            unexpected_typed -= {"actualExecutionPath", "artifactIdentity", "externalDispatchId", "externalEvidenceRunId", "effortMappingLoss"}
        internal_closer_identity = (
            event.get("schemaVersion") == 2
            and unexpected_typed == {"artifactIdentity"}
            and event.get("executionRole") == "internal"
            and status == "completed"
            and gate == "PASS"
            and isinstance(event.get("closesRunIds"), list)
            and len(event["closesRunIds"]) == 1
            and (
                (event_kind == "standalone" and "launchRunId" not in event)
                or (
                    event_kind == "terminal"
                    and isinstance(event.get("launchRunId"), str)
                )
            )
        )
        if disposition_authorizing:
            unexpected_typed -= {"authorizing"}
        if internal_closer_identity:
            unexpected_typed -= {"artifactIdentity"}
        for key in sorted(unexpected_typed):
            fail(errors, f"{run_id}: {key} requires terminalClass")

    for key in ("artifactIdentity", "externalDispatchId", "externalEvidenceRunId", "effortMappingLoss", "closerRunId"):
        if key in event and (not isinstance(event.get(key), str) or not event[key].strip()):
            fail(errors, f"{run_id}: {key} must be a non-empty string")
    if "launchFlags" in event:
        launch_flags = event.get("launchFlags")
        try:
            frozen_flags, derived_model, derived_effort = validate_launch_profile(
                event.get("provider"), launch_flags
            )
        except (UnicodeEncodeError, ValueError):
            fail(errors, f"{run_id}: launchFlags must be one bounded safe argv string array")
        else:
            if launch_flags != list(frozen_flags):
                fail(errors, f"{run_id}: launchFlags must preserve exact token order")
            if (
                not _kimi_empty_flags_resolved_effort(event)
                and (
                    event.get("model") != derived_model
                    or event.get("effort") != derived_effort
                )
            ):
                fail(errors, f"{run_id}: launchFlags must bind the declared model and effort")
        if event_kind not in {"launch", "terminal"} or event.get("provider") not in {
            "codex", "claude", "kimi"
        }:
            fail(errors, f"{run_id}: launchFlags require an external launch/terminal event")
    if "targetTuple" in event:
        target_tuple = event.get("targetTuple")
        wanted = {"workItem", "assignedInternalRole", "artifactIdentity"}
        allowed = wanted | {"externalDispatchId"}
        if not isinstance(target_tuple, dict) or set(target_tuple) not in (wanted, allowed) or any(
            not isinstance(target_tuple.get(key), str) or not target_tuple[key].strip()
            for key in wanted
        ):
            fail(errors, f"{run_id}: targetTuple must contain exactly the frozen target fields")

    if "closesRunIds" in event:
        closes = event.get("closesRunIds")
        external_empty_closes = terminal_class == "external-nonauthorizing" and closes == []
        if not isinstance(closes, list) or (not closes and not external_empty_closes) or any(
            not isinstance(x, str) or len(x) < 8 for x in closes
        ):
            fail(errors, f"{run_id}: closesRunIds must be a non-empty list of runId strings")
        elif len(set(closes)) != len(closes):
            fail(errors, f"{run_id}: closesRunIds must not contain duplicates")
        if not external_empty_closes and gate not in CLOSURE_GATES:
            fail(
                errors,
                f"{run_id}: closesRunIds is only legal on PASS, {USER_WAIVER_GATE}, "
                f"or {SECURITY_REVIEWER_WAIVER_GATE} events",
            )
    for key in ("artifactRevision", "lane"):
        if key in event and (not isinstance(event.get(key), str) or not event[key].strip()):
            fail(errors, f"{run_id}: {key} must be a non-empty string")
    if "effort" in event and event.get("effort") not in DECLARED_EFFORTS:
        fail(errors, f"{run_id}: invalid effort {event.get('effort')!r}")
    if "findingClass" in event and event.get("findingClass") not in FINDING_CLASSES:
        fail(errors, f"{run_id}: invalid findingClass {event.get('findingClass')!r}")

    if gate == USER_WAIVER_GATE:
        # Typed user disposition (decision item 4): sole legal terminal status is
        # 'completed'; it must name its exact targets; and the user's explicit
        # authorization must be carried as manual-check evidence. Free-text notes
        # carry no authority.
        validate_waiver_fields(
            event,
            gate,
            run_id,
            status,
            "the user's authorization",
            errors,
        )

    if gate == SECURITY_REVIEWER_WAIVER_GATE:
        validate_waiver_fields(
            event,
            gate,
            run_id,
            status,
            "the security-reviewer's authorization",
            errors,
        )
        _validate_security_reviewer_waiver_closer(event, artifact_path, run_id, errors,
                                                _inputs=_inputs, _evidence=_evidence, _locator=artifact_locator)

    event_is_valid = len(errors) == error_count_on_entry
    if event_is_valid and compatible_missing_review_pointer and telemetry is not None:
        key = "archive-legacy-review-pointer-compat"
        telemetry[key] = telemetry.get(key, 0) + 1
    return event_is_valid


def _validate_event(
    event: dict, item: Path, seen: set[str], errors: list[str], *,
    historical_artifact_authorization: HistoricalArtifactAuthorization | None = None,
    historical_pass_snapshot: str | None = None,
    legacy_archived_review_pointer_compat: bool = False,
    telemetry: dict[str, int] | None = None,
    retained_payloads: Mapping[str, object] | None = None,
    _inputs: _CurrentEvidenceV1 | None = None,
) -> bool:
    if event.get("schemaVersion") == 3:
        return validate_v3_event(event, seen, errors)
    own_inputs = _inputs is None
    inputs = _CurrentEvidenceV1() if own_inputs else _inputs
    key = (item, _canonical_projection_bytes(event), historical_artifact_authorization,
           historical_pass_snapshot, legacy_archived_review_pointer_compat,
           tuple((ref, id(payload)) for ref, payload in retained_payloads.items())
           if retained_payloads is not None else None)
    if key not in inputs.events:
        if inputs.received:
            raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: event evidence was not prepared")
        prepared = _PreparedCurrentEventV1()
        static_errors: list[str] = []
        _validate_event_fields(event, item, set(), static_errors,
            historical_artifact_authorization=historical_artifact_authorization,
            historical_pass_snapshot=historical_pass_snapshot,
            legacy_archived_review_pointer_compat=legacy_archived_review_pointer_compat,
            telemetry=telemetry, retained_payloads=retained_payloads,
            _inputs=inputs, _evidence=prepared)
        prepared.static_errors = tuple(static_errors)
        inputs.events[key] = prepared
    if own_inputs:
        inputs.receive()
    before = len(errors)
    run_id = event.get("runId")
    if isinstance(run_id, str):
        if run_id.casefold() in seen:
            fail(errors, f"duplicate runId: {run_id}")
        seen.add(run_id.casefold())
    errors.extend(inputs.events[key].errors())
    return len(errors) == before


def validate_event(event: dict, item: Path, seen: set[str], errors: list[str]) -> bool:
    """Validate a public ledger event without any historical exception."""
    return _validate_event(event, item, seen, errors)


def _launch_profile_is_exact(event: Mapping[str, object]) -> bool:
    if "launchFlags" not in event:
        return True
    flags = event.get("launchFlags")
    try:
        frozen, model, effort = validate_launch_profile(event.get("provider"), flags)
    except (UnicodeEncodeError, ValueError):
        return False
    return flags == list(frozen) and (
        _kimi_empty_flags_resolved_effort(event)
        or (event.get("model") == model and event.get("effort") == effort)
    )


def launch_terminal_binding_mismatches(launch, terminal) -> tuple[str, ...]:
    """Compare the existing commission with exact JSON presence and values."""
    def equal(left, right):
        if type(left) is not type(right):
            return False
        if type(left) is list:
            return len(left) == len(right) and all(equal(a, b) for a, b in zip(left, right))
        if type(left) is dict:
            return left.keys() == right.keys() and all(equal(left[key], right[key]) for key in left)
        return left == right

    binding_fields = (
        "workItem", "role", "executionRole", "assignedRole", "provider", "model",
        "scope", "promptFile", "effort", "launchFlags",
    )
    if (launch.get("actualExecutionPath") == "direct-external-sdk"
        or terminal.get("actualExecutionPath") == "direct-external-sdk"
        or "sdkExecution" in launch or "sdkExecution" in terminal):
        binding_fields += (
            "sdkExecution", "actualExecutionPath", "artifactIdentity",
            "externalDispatchId", "externalEvidenceRunId", "effortMappingLoss",
        )
    return tuple(key for key in binding_fields
                 if (key in launch) != (key in terminal)
                 or (key in launch and not equal(launch[key], terminal[key])))


def _current_admitted_orphan(row, current_ok, admission, known_run_ids):
    """Authenticated physical admission plus acquired absence; never a failed pair."""
    launch_id = row.event.get("launchRunId")
    return bool(current_ok and admission is not None
        and admission.raw_line_ordinal == row.raw_line_ordinal and admission.event == row.event
        and row.event.get("eventKind") == "terminal" and isinstance(launch_id, str)
        and launch_id.casefold() not in known_run_ids)


def _qualified_transferred_review(row, item, inputs):
    if type(inputs) is not _CurrentEvidenceV1 or row._current_inputs is None:
        return False
    grant = inputs.transfer_grants.get(row._current_inputs)
    if grant is None:
        return False
    source, target_key, keys = grant
    return bool(type(source) is LedgerProjectionRowV1
        and target_key == _current_target_key(item)
        and isinstance(row.obligation_id, str) and row.obligation_id
        and isinstance(row.predecessor_operation_id, str) and row.predecessor_operation_id
        and (row.event, row.raw_line_ordinal, row.raw_line_sha256, row.raw_body_sha256,
             row.raw_event_sha256, row.projected_event_sha256, row.obligation_id, row.predecessor_operation_id)
        == (source.event, source.raw_line_ordinal, source.raw_line_sha256, source.raw_line_sha256,
            source.raw_event_sha256, hashlib.sha256(_canonical_projection_bytes(source.event)).hexdigest(),
            source.obligation_id, source.predecessor_operation_id)
        and source.event.get("gate") == "REVISE"
        and keys and all(key in inputs.required_keys and key in inputs.predicates
                         and inputs.predicates[key].accepted for key in keys))


def _current_row_authority(row, current_ok, launch, terminal, revise, admitted_orphan, proof_failed):
    """One current owner derives independent and launch-dependent row permissions."""
    event = row.event
    launch_bound = event.get("eventKind") == "terminal" or "launchRunId" in event
    dependent = (not launch_bound or terminal or admitted_orphan) and not proof_failed
    eligible = current_ok and row.epoch != "migration-replaced"
    return LedgerAuthorityV1(launch, terminal, revise,
        bool(eligible and dependent and event.get("gate") in CLOSURE_GATES
             and isinstance(event.get("closesRunIds"), list) and event["closesRunIds"]),
        bool(eligible and dependent and ("artifact" in event or "evidence" in event)))


def _derive_authority_masks(
    rows: Sequence[RuntimeLedgerRowV1], current_validity: Sequence[bool], item: Path,
    historical_pass_custody: Mapping[tuple[int, str, str, str], str] | None = None,
    *,
    _definition: Literal["current", "historical"],
    policy: Literal["current", "archive"] = "current",
    _diagnostics: list[str] | None = None,
    _qualification_observations_out: list[_LedgerQualificationObservationV1] | None = None,
    _telemetry: dict[str, int] | None = None,
    _inputs: _CurrentEvidenceV1 | None = None,
    _history_custody: Sequence[HistoricalLedgerHoldV1] = (),
    _admission_rows: Sequence[RuntimeLedgerRowV1] | None = None,
    _selection_qualified: bool = True,
) -> tuple[LedgerAuthorityV1, ...]:
    """Derive five axes from validated eligibility under one internal policy."""

    if policy not in {"current", "archive"}:
        raise ValueError("unsupported internal ledger authority policy")
    if _definition not in {"current", "historical"}:
        raise ValueError("unsupported internal ledger authority definition")
    current_policy = policy == "current"
    historical_definition = _definition == "historical"

    positions: dict[str, list[int]] = {}
    for pos, row in enumerate(rows):
        run_id = row.event.get("runId")
        if isinstance(run_id, str) and run_id:
            positions.setdefault(run_id, []).append(pos)

    admissions = {hold.raw_line_ordinal: hold for hold in _history_custody}
    known_run_ids = {row.event["runId"].casefold() for row in (_admission_rows if _admission_rows is not None else rows)
                     if isinstance(row.event.get("runId"), str)}
    admitted_orphans = tuple(_current_admitted_orphan(row,
        pos < len(current_validity) and current_validity[pos], admissions.get(row.raw_line_ordinal), known_run_ids)
        for pos, row in enumerate(rows))
    launch_eligible = [False] * len(rows)
    for pos, row in enumerate(rows):
        event = row.event
        run_id = event.get("runId")
        current_ok = pos < len(current_validity) and current_validity[pos]
        historical_ok = historical_definition and current_policy and row.epoch in {"sealed-prefix", "transferred"}
        launch_eligible[pos] = bool(
            (current_ok or historical_ok)
            and isinstance(run_id, str)
            and run_id
            and len(positions.get(run_id, ())) == 1
            and (row.epoch != "sealed-prefix" or event.get("workItem") == item.name)
            and event.get("eventKind") == "launch"
            and event.get("status") == "running"
            and "launchRunId" not in event
            and _launch_profile_is_exact(event)
            and row.projection_transformation != "transferred"
        )
        if current_policy and row.epoch == "historical-custody":
            launch_eligible[pos] = row.authority.launch_eligible

    terminal_eligible = [False] * len(rows)
    settled: dict[str, str] = {}
    for pos, row in enumerate(rows):
        event = row.event
        run_id = event.get("runId")
        launch_id = event.get("launchRunId")
        current_ok = pos < len(current_validity) and current_validity[pos]
        historical_ok = historical_definition and current_policy and row.epoch in {"sealed-prefix", "transferred"}
        launch_positions = positions.get(launch_id, ()) if isinstance(launch_id, str) else ()
        target_pos = launch_positions[0] if len(launch_positions) == 1 else None
        target = rows[target_pos].event if target_pos is not None else None
        binding_matches = False
        mismatches = ()
        if target is not None:
            if (not historical_definition
                or target.get("actualExecutionPath") == "direct-external-sdk"
                or event.get("actualExecutionPath") == "direct-external-sdk"
                or "sdkExecution" in target or "sdkExecution" in event):
                mismatches = launch_terminal_binding_mismatches(target, event)
                binding_matches = not mismatches
            elif "launchFlags" not in target:
                binding_matches = "launchFlags" not in event
            else:
                binding_matches = (
                    event.get("launchFlags") == target.get("launchFlags")
                    and _launch_profile_is_exact(event)
                )
        eligible = bool(
            (current_ok or historical_ok)
            and row.epoch != "migration-replaced"
            and isinstance(run_id, str)
            and run_id
            and len(positions.get(run_id, ())) == 1
            and (row.epoch != "sealed-prefix" or event.get("workItem") == item.name)
            and event.get("eventKind") == "terminal"
            and isinstance(event.get("status"), str)
            and event.get("status") != "running"
            and target_pos is not None
            and target_pos < pos
            and launch_eligible[target_pos]
            and launch_id not in settled
            and binding_matches
            and row.projection_transformation != "transferred"
        )
        terminal_eligible[pos] = eligible
        if historical_definition and current_policy and row.epoch == "historical-custody":
            terminal_eligible[pos] = row.authority.terminal_eligible
            eligible = terminal_eligible[pos]
        if not historical_definition and current_ok and row.epoch != "migration-replaced" \
            and not admitted_orphans[pos] and event.get("eventKind") == "terminal" \
            and _diagnostics is not None:
            current_relation_diagnostic = True
            def qualification(message):
                fail(_diagnostics, message)
                if _qualification_observations_out is not None:
                    admission = admissions.get(row.raw_line_ordinal)
                    # Only this emission evaluates the original subject. The
                    # custody owner already bound its exact physical/native row;
                    # proof, selected-input and relation failures keep their own
                    # current diagnostic channels.
                    historical = admission is not None and admission.event == row.event
                    _qualification_observations_out.append(_LedgerQualificationObservationV1(
                        message, row.raw_line_ordinal,
                        admission.raw_line_sha256 if historical else row.raw_line_sha256,
                        admission.admission_run_id if historical else None,
                        row.obligation_id if _qualified_transferred_review(row, item, _inputs) else None))
            def bump(rule):
                if _telemetry is not None:
                    _telemetry[rule] = _telemetry.get(rule, 0) + 1
            if current_relation_diagnostic or eligible:
                bump("lifecycle-terminal-checked")
            if target_pos is None or target_pos >= pos:
                if current_relation_diagnostic:
                    qualification(f"{run_id}: launchRunId {launch_id} does not reference an earlier event")
                    bump("lifecycle-dangling-launch")
            elif target.get("eventKind") != "launch":
                if current_relation_diagnostic:
                    qualification(f"{run_id}: launchRunId {launch_id} references a non-launch event")
                    bump("lifecycle-nonlaunch-ref")
            elif not launch_eligible[target_pos]:
                if current_relation_diagnostic:
                    qualification(f"{run_id}: launchRunId {launch_id} references an invalid launch event")
                    bump("lifecycle-invalid-launch-ref")
            elif not binding_matches:
                fields = ", ".join(mismatches)
                qualification(f"WI-LEDGER-LAUNCH-BINDING: {run_id}: own launch {launch_id} differs in {fields}")
                bump("lifecycle-launch-flags-mismatch" if "launchFlags" in mismatches
                     else "lifecycle-launch-binding-mismatch")
            elif current_relation_diagnostic and launch_id in settled:
                qualification(f"{run_id}: duplicate terminal for launch {launch_id} (first: {settled[launch_id]})")
                bump("lifecycle-duplicate-terminal")
        if eligible:
            settled[launch_id] = run_id

    failed_custody_ordinals = {hold.raw_line_ordinal for hold in _history_custody if hold._disposition_failed}
    masks: list[LedgerAuthorityV1] = []
    for pos, row in enumerate(rows):
        event = row.event
        current_ok = pos < len(current_validity) and current_validity[pos]
        if row.projection_transformation == "transferred":
            masks.append(LedgerAuthorityV1(False, False,
                _qualified_transferred_review(row, item, _inputs), False, False))
            continue
        if historical_definition and current_policy and row.epoch == "historical-custody":
            proof_failed = row.raw_line_ordinal in failed_custody_ordinals
            masks.append(replace(row.authority, closer_eligible=False, artifact_evidence_eligible=False)
                         if proof_failed else row.authority)
            continue
        if event.get("eventKind") == "closure-invalidation":
            masks.append(_NO_LEDGER_AUTHORITY)
            continue
        if historical_definition and current_policy and row.epoch == "sealed-prefix":
            isolated_errors: list[str] = []
            key = _historical_pass_custody_key(row.raw_line_ordinal, row.raw_body_sha256,
                                             event.get("runId"), event.get("artifact"))
            individually_current = _validate_event(
                dict(event), item, set(), isolated_errors,
                historical_pass_snapshot=(historical_pass_custody or {}).get(key) if key is not None else None,
                _inputs=_inputs,
            )
        else:
            individually_current = current_ok
        revise = bool(
            (current_policy and row.authority.revise_target_eligible)
            or (
                (current_ok or (historical_definition and current_policy and row.epoch in {"sealed-prefix", "transferred"}))
                and event.get("schemaVersion") == 2
                and event.get("gate") == "REVISE"
                and isinstance(event.get("runId"), str)
                and len(positions.get(event.get("runId"), ())) == 1
            )
        )
        closer = bool(
            individually_current
            and row.epoch != "migration-replaced"
            and event.get("gate") in CLOSURE_GATES
            and isinstance(event.get("closesRunIds"), list)
            and event.get("closesRunIds")
        )
        artifact = bool(
            individually_current and row.epoch != "migration-replaced"
            and ("artifact" in event or "evidence" in event)
        )
        masks.append(LedgerAuthorityV1(launch_eligible[pos], terminal_eligible[pos], revise, closer, artifact)
                     if historical_definition else _current_row_authority(row, individually_current,
                         launch_eligible[pos], terminal_eligible[pos], revise, admitted_orphans[pos],
                         row.raw_line_ordinal in failed_custody_ordinals))
    return tuple(masks) if _selection_qualified else tuple(
        replace(mask, terminal_eligible=False, closer_eligible=False, artifact_evidence_eligible=False)
        for mask in masks)


def _derive_event_validity_from_inputs(
    rows: Sequence[RuntimeLedgerRowV1],
    item: Path,
    errors: list[str],
    *,
    validate_schema_version: int | None = None,
    context: LedgerValidationContextV1 | None = None,
    _inputs: _CurrentEvidenceV1 | None = None,
    _qualification_diagnostics: list[str] | None = None,
    _admission_rows: Sequence[RuntimeLedgerRowV1] | None = None,
) -> tuple[LedgerEventValidityV1, ...]:
    """Validate current epochs and retain sealed-prefix authority independently."""

    if context is None and rows and isinstance(rows[0], Mapping):
        rows = _runtime_rows_from_events(rows)  # existing read-only caller compatibility
    if not _sealed_context_is_bound(rows, context, errors, target=item):
        return tuple(
            LedgerEventValidityV1(False, _NO_LEDGER_AUTHORITY) for _row in rows
        )
    seen: set[str] = set()
    current: list[bool] = []
    # Raw-line hashes use different wire conventions in ordinary and H1 rows.
    # The resolver has checked the exact digest against captured bytes; only its
    # own context rows may consume that locator, never projected/inherited rows.
    custody = {
        (key[0], key[2], key[3]): snapshot
        for (ordinal, digest, run_id, artifact), snapshot in (
            context.historical_pass_custody.items()
            if context is not None and context.rows is rows else ()
        )
        if (key := _historical_pass_custody_key(ordinal, digest, run_id, artifact)) is not None
    }
    for row in rows:
        event = row.event
        key = _historical_pass_custody_key(row.raw_line_ordinal, row.raw_body_sha256,
                                          event.get("runId"), event.get("artifact"))
        reduced_key = (key[0], key[2], key[3]) if key is not None else None
        if row.epoch == "historical-custody":
            isolated_errors: list[str] = []
            current.append(_validate_event(dict(event), item, set(), isolated_errors, _inputs=_inputs))
            run_id = event.get("runId")
            if isinstance(run_id, str) and len(run_id) >= MIN_LENGTHS["runId"] and run_id.strip():
                if run_id.casefold() in seen:
                    fail(errors, f"duplicate runId: {run_id}")
                seen.add(run_id.casefold())
            continue
        if row.epoch == "sealed-prefix" and event.get("eventKind") == "closure-invalidation" \
            and "invalidationMode" not in event:
            current.append(_validate_event(dict(event), item, seen, errors, _inputs=_inputs))
            continue
        if row.epoch in {"sealed-prefix", "transferred"}:
            isolated_errors: list[str] = []
            snapshot = custody.get(reduced_key) if reduced_key is not None else None
            current.append(_validate_event(dict(event), item, set(), isolated_errors,
                historical_pass_snapshot=snapshot, _inputs=_inputs))
            continue
        if row.epoch in {"manifest-profile", "disposed-suffix", "disposed-raw"} or (
            validate_schema_version is not None
            and event.get("schemaVersion") != validate_schema_version
        ):
            current.append(False)
            continue
        snapshot = (custody.get(reduced_key)
                    if row.epoch in {"raw", "strict-suffix"} and reduced_key is not None else None)
        current.append(_validate_event(
            dict(event), item, seen, errors, historical_pass_snapshot=snapshot, _inputs=_inputs
        ))
    masks = _derive_authority_masks(
        rows, current, item,
        context.historical_pass_custody if context is not None and context.rows is rows else None,
        _inputs=_inputs,
        _history_custody=context.history_custody if context is not None else (),
        _selection_qualified=_inputs.authority_qualified() if _inputs is not None else True,
        _diagnostics=_qualification_diagnostics, _definition="current",
        _admission_rows=(_admission_rows if _admission_rows is not None else
            _context_evaluation(context).base_rows if context is not None else rows),
    )
    return tuple(
        LedgerEventValidityV1(current_schema_valid=value, authority=mask)
        for value, mask in zip(current, masks)
    )


def derive_event_validity(
    rows: Sequence[RuntimeLedgerRowV1], item: Path, errors: list[str], *,
    validate_schema_version: int | None = None,
    context: LedgerValidationContextV1 | None = None,
) -> tuple[LedgerEventValidityV1, ...]:
    if context is None and rows and isinstance(rows[0], Mapping):
        rows = _runtime_rows_from_events(rows)
    if not _sealed_context_is_bound(rows, context, errors, target=item):
        return tuple(LedgerEventValidityV1(False, _NO_LEDGER_AUTHORITY) for _row in rows)
    owner = _context_evaluation(context)
    if owner is not None:
        if owner.borrowed_context is context:
            return _derive_event_validity_from_inputs(rows, item, errors,
                validate_schema_version=validate_schema_version, context=context, _inputs=owner.inputs)
        result = owner.receive_again(fresh=True)
        errors.extend(result.diagnostics)
        if validate_schema_version is None or not result.context._current_owner.inputs.selection_qualified():
            return result[1]
        final_owner = _context_evaluation(result.context)
        return _derive_event_validity_from_inputs(result.context.rows, item, errors,
            validate_schema_version=validate_schema_version, context=result.context, _inputs=final_owner.inputs)
    inputs = _CurrentEvidenceV1()
    initial_errors: list[str] = []
    result = _derive_event_validity_from_inputs(rows, item, initial_errors,
        validate_schema_version=validate_schema_version, context=context, _inputs=inputs,
        _qualification_diagnostics=initial_errors)
    if inputs.receive():
        initial_errors = []
        result = _derive_event_validity_from_inputs(rows, item, initial_errors,
            validate_schema_version=validate_schema_version, context=context, _inputs=inputs,
            _qualification_diagnostics=initial_errors)
    errors.extend(initial_errors)
    return result


def _derive_archived_event_validity_from_inputs(
    events: list[dict],
    item: Path,
    errors: list[str],
    authorizations: dict[int, HistoricalArtifactAuthorization],
    *,
    rows: tuple[LedgerProjectionRowV1, ...],
    historical_pass_custody: Mapping[tuple[int, str, str, str], str] | None = None,
    telemetry: dict[str, int] | None = None,
    _inputs=None,
) -> tuple[list[bool], list[bool]]:
    """Return diagnostics validity plus the stricter closure-eligibility mask."""
    if len(rows) != len(events):
        _projection_fail(errors, "identity", "archived validity rows differ from effective events")
        return [False] * len(events), [False] * len(events)
    seen: set[str] = set()
    validity: list[bool] = []
    closure_validity: list[bool] = []
    for position, event in enumerate(events):
        if event.get("schemaVersion") != 2:
            validity.append(False)
            closure_validity.append(False)
            continue
        row = rows[position]
        authorization = authorizations.get(row.raw_line_ordinal)
        has_historical_authorization = authorization is not None
        if authorization is not None:
            unchanged_raw_position = (
                row.transformation == "raw"
                and row.raw_line_sha256 == authorization.raw_line_sha256
                and row.raw_event_sha256 == authorization.event_sha256
                and hashlib.sha256(_canonical_projection_bytes(event)).hexdigest()
                == authorization.event_sha256
            )
            if not unchanged_raw_position:
                _projection_fail(errors, "identity", "historical artifact authorization cannot apply to projected or migrated event")
                authorization = None
        artifact = event.get("artifact")
        artifact_parts = (
            PurePosixPath(artifact).parts
            if isinstance(artifact, str) and _safe_repo_relative(artifact)
            else ()
        )
        legacy_archived_review_pointer_compat = (
            row.transformation == "raw"
            and not has_historical_authorization
            and event.get("gate") == "PASS"
            and "scratchEvidence" not in event
            and len(artifact_parts) > 2
            and artifact_parts[:2] == (".scratch", "reviews")
        )
        key = _historical_pass_custody_key(row.raw_line_ordinal, row.raw_line_sha256,
                                          event.get("runId"), event.get("artifact"))
        event_is_valid = _validate_event(
            event,
            item,
            seen,
            errors,
            historical_artifact_authorization=authorization,
            historical_pass_snapshot=(historical_pass_custody or {}).get(key)
                if row.transformation == "raw" and key is not None else None,
            legacy_archived_review_pointer_compat=legacy_archived_review_pointer_compat,
            telemetry=telemetry, _inputs=_inputs,
        )
        validity.append(event_is_valid)
        # Historical artifact evidence makes this row diagnostically complete,
        # never an authority for closure, invalidation, or terminal settlement.
        closure_validity.append(event_is_valid and authorization is None)
    return validity, closure_validity


def derive_archived_event_validity(
    events: list[dict], item: Path, errors: list[str],
    authorizations: dict[int, HistoricalArtifactAuthorization], *,
    rows: tuple[LedgerProjectionRowV1, ...],
    historical_pass_custody: Mapping[tuple[int, str, str, str], str] | None = None,
    telemetry: dict[str, int] | None = None,
) -> tuple[list[bool], list[bool]]:
    inputs = _CurrentEvidenceV1()
    diagnostics: list[str] = []
    result = _derive_archived_event_validity_from_inputs(events, item, diagnostics,
        authorizations, rows=rows, historical_pass_custody=historical_pass_custody,
        telemetry=telemetry, _inputs=inputs)
    if inputs.receive():
        diagnostics = []
        result = _derive_archived_event_validity_from_inputs(events, item, diagnostics,
            authorizations, rows=rows, historical_pass_custody=historical_pass_custody,
            telemetry=telemetry, _inputs=inputs)
    errors.extend(diagnostics)
    return result


def _closure_validity(rows, validity, errors):
    if validity is not None and validity and isinstance(validity[0], bool):
        if any(
            row.projection_transformation != "raw"
            or row.epoch not in {"raw", "strict-suffix"}
            for row in rows
        ):
            fail(errors, "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: projected rows require typed validity")
            return None
        validity = _validity_from_boolean_events(rows, validity)
    if validity is None:
        fail(errors, "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: typed validity is required")
        return None
    if len(rows) != len(validity):
        fail(errors, "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: row/validity cardinality differs")
        return None
    return validity


def _reduce_closure_relations(
    rows: Sequence[RuntimeLedgerRowV1],
    errors: list[str],
    telemetry: dict[str, int] | None = None,
    *,
    validity: Sequence[LedgerEventValidityV1] | None = None,
    event_validity: Sequence[LedgerEventValidityV1] | Sequence[bool] | None = None,
    _archived_preclose_v2_rows: frozenset[int] = frozenset(),
    _format1_effort: bool = False,
    _definition: Literal["current", "historical"],
    _review_associations=None,
    _closed_relations_out: dict[str, str] | None = None,
) -> tuple[list[Mapping[str, object]], list[Mapping[str, object]]]:
    """Ledger-level REVISE-closure validation (decision 2026-07-16-review-verdict-closure,
    minimal slice). Returns (open_v2_revise_events, open_launch_events) — obligations never discharged/settled events (never discharged by a valid
    closer). Closure is derived ONLY from the closesRunIds relation — never from
    role/scope/artifact string matching (proven unstable by live replay in the design loop).
    """
    tel = telemetry if telemetry is not None else {}
    if rows and isinstance(rows[0], Mapping):
        rows = _runtime_rows_from_events(rows)  # protected cross-script reader compatibility
    if validity is None:
        validity = event_validity
    validity = _closure_validity(rows, validity, errors)
    if validity is None:
        return [], []
    events = [row.event for row in rows]

    def axis(position: int, name: str) -> bool:
        return bool(getattr(validity[position].authority, name))

    def bump(rule: str) -> None:
        tel[rule] = tel.get(rule, 0) + 1

    index: dict[str, tuple[int, dict]] = {}
    positions_by_run_id: dict[str, list[tuple[int, dict]]] = {}
    for pos, event in enumerate(events):
        rid = event.get("runId")
        if isinstance(rid, str):
            positions_by_run_id.setdefault(rid, []).append((pos, event))
            if rid not in index:
                index[rid] = (pos, event)

    terminals_by_launch: dict[str, str] = {}
    if _definition == "current":
        for pos, event in enumerate(events):
            if axis(pos, "terminal_eligible"):
                terminals_by_launch[event["launchRunId"]] = event["runId"]
    elif _definition == "historical":
        # Lifecycle integrity (only when eventKind is used): one terminal per launch,
        # terminal references an earlier launch.
        terminals_by_launch: dict[str, str] = {}
        relation_terminals_by_launch: dict[str, str] = {}
        for pos, event in enumerate(events):
            terminal_eligible = axis(pos, "terminal_eligible")
            launch_id = event.get("launchRunId")
            current_relation_diagnostic = bool(
                validity[pos].current_schema_valid
                and rows[pos].epoch in {"raw", "strict-suffix"}
                and event.get("eventKind") == "terminal"
            )
            if not terminal_eligible and not current_relation_diagnostic:
                continue
            if event.get("eventKind") != "terminal":
                continue
            rid = event.get("runId")
            if not isinstance(launch_id, str):
                continue  # per-event check already failed it
            bump("lifecycle-terminal-checked")
            target = index.get(launch_id)
            if target is None or target[0] >= pos:
                fail(errors, f"{rid}: launchRunId {launch_id} does not reference an earlier event")
                bump("lifecycle-dangling-launch")
                continue
            if target[1].get("eventKind") != "launch":
                fail(errors, f"{rid}: launchRunId {launch_id} references a non-launch event")
                bump("lifecycle-nonlaunch-ref")
                continue
            target_is_valid_launch = (
                axis(target[0], "launch_eligible")
                if not current_relation_diagnostic
                or rows[target[0]].epoch == "sealed-prefix"
                else validity[target[0]].current_schema_valid
            )
            if not target_is_valid_launch:
                fail(errors, f"{rid}: launchRunId {launch_id} references an invalid launch event")
                bump("lifecycle-invalid-launch-ref")
                continue
            launch_flags = target[1].get("launchFlags")
            terminal_flags = event.get("launchFlags")
            if launch_flags is not None or terminal_flags is not None:
                if launch_flags is None or terminal_flags is None or launch_flags != terminal_flags:
                    fail(errors, f"{rid}: launchFlags must equal the referenced launch binding")
                    bump("lifecycle-launch-flags-mismatch")
                    continue
            if launch_id in relation_terminals_by_launch:
                fail(errors, f"{rid}: duplicate terminal for launch {launch_id} (first: {relation_terminals_by_launch[launch_id]})")
                bump("lifecycle-duplicate-terminal")
                continue
            relation_terminals_by_launch[launch_id] = (
                rid if isinstance(rid, str) else "<invalid>"
            )
            if terminal_eligible:
                terminals_by_launch[launch_id] = (
                    rid if isinstance(rid, str) else "<invalid>"
                )

    else:
        raise ValueError("unsupported internal closure definition")

    discharged: dict[str, str] = {}  # target runId -> closer runId
    for pos, event in enumerate(events):
        # A caller-provided false validity bit is a complete settlement
        # boundary: the row keeps its per-event diagnostics but may not become
        # a terminal, closer, or evidence authority in this reduction.
        if not axis(pos, "closer_eligible"):
            continue
        gate = event.get("gate")
        # Privileged waiver authorization consumes explicit validation state at
        # the event's ledger position. Missing/misaligned state is invalid;
        # rendered diagnostics and attacker-controlled runIds carry no authority.
        security_validity: list[bool] | None = None
        if gate == SECURITY_REVIEWER_WAIVER_GATE:
            security_validity = [
                entry.current_schema_valid or entry.authority.revise_target_eligible
                for entry in validity
            ]
        closes = event.get("closesRunIds")
        if not isinstance(closes, list) or not closes:
            continue
        rid = event.get("runId")
        if security_validity is not None:
            eligible_targets: list[str] = []
            preflight_failed = False
            for target_id in closes:
                if not isinstance(target_id, str):
                    preflight_failed = True
                    continue  # closer validity already carries the shape diagnostic
                bump("closure-checked")
                target_positions = positions_by_run_id.get(target_id, [])
                if len(target_positions) != 1:
                    fail(
                        errors,
                        f"{rid}: {SECURITY_REVIEWER_WAIVER_GATE} target identity dimension "
                        f"requires exactly one ledger event for {target_id}; "
                        f"found {len(target_positions)}",
                    )
                    bump("security-waiver-target-identity-fail")
                    preflight_failed = True
                    continue
                target_pos, target = target_positions[0]
                if target_pos >= pos:
                    fail(
                        errors,
                        f"{rid}: closesRunIds target {target_id} does not reference "
                        "an earlier event (C1)",
                    )
                    bump("C1-fail")
                    preflight_failed = True
                    continue
                if not security_validity[target_pos]:
                    fail(
                        errors,
                        f"{rid}: {SECURITY_REVIEWER_WAIVER_GATE} target validity dimension "
                        f"cannot discharge {target_id}: target event is invalid",
                    )
                    bump("security-waiver-target-validity-fail")
                    preflight_failed = True
                    continue
                if target.get("gate") != "REVISE":
                    fail(
                        errors,
                        f"{rid}: closesRunIds target {target_id} is not a REVISE event (C2)",
                    )
                    bump("C2-fail")
                    preflight_failed = True
                    continue
                if target_id in discharged:
                    fail(
                        errors,
                        f"{rid}: REVISE {target_id} already discharged by "
                        f"{discharged[target_id]} (C2 unique discharge)",
                    )
                    bump("C2-duplicate-discharge")
                    preflight_failed = True
                    continue
                if "findingClass" in target:
                    finding_class = target.get("findingClass")
                    if finding_class not in PROTECTED_CLASSES:
                        if finding_class in FINDING_CLASSES - PROTECTED_CLASSES:
                            fail(
                                errors,
                                f"{rid}: {SECURITY_REVIEWER_WAIVER_GATE} "
                                f"findingClass dimension cannot discharge {target_id}: "
                                "classified non-protected findingClass "
                                f"{finding_class!r}",
                            )
                        else:
                            fail(
                                errors,
                                f"{rid}: {SECURITY_REVIEWER_WAIVER_GATE} "
                                f"findingClass dimension cannot discharge {target_id}: "
                                f"unsupported findingClass {finding_class!r}",
                            )
                        bump("security-waiver-finding-class-fail")
                        preflight_failed = True
                        continue
                eligible_targets.append(target_id)

            if preflight_failed:
                continue
            for target_id in eligible_targets:
                discharged[target_id] = rid if isinstance(rid, str) else "<invalid>"
                bump("closure-accepted")
            continue

        for target_id in closes:
            if not isinstance(target_id, str):
                continue
            bump("closure-checked")
            entry = index.get(target_id)
            # C1: target exists and is EARLIER in the ledger.
            if entry is None or entry[0] >= pos:
                fail(errors, f"{rid}: closesRunIds target {target_id} does not reference an earlier event (C1)")
                bump("C1-fail")
                continue
            target = entry[1]
            # C2: target is an open REVISE; one obligation, one closer.
            if target.get("gate") != "REVISE" or not axis(entry[0], "revise_target_eligible"):
                fail(errors, f"{rid}: closesRunIds target {target_id} is not a REVISE event (C2)")
                bump("C2-fail")
                continue
            if target_id in discharged:
                fail(errors, f"{rid}: REVISE {target_id} already discharged by {discharged[target_id]} (C2 unique discharge)")
                bump("C2-duplicate-discharge")
                continue
            # C5 hard boundary: protected finding classes are non-user-waivable.
            if gate == USER_WAIVER_GATE and target.get("findingClass") not in (FINDING_CLASSES - PROTECTED_CLASSES):
                # Fail closed two ways: a PROTECTED class is non-user-waivable, and an
                # UNCLASSIFIED (or unknown) finding is treated as protected — omission
                # must never be the cheaper path around the boundary.
                fail(errors, f"{rid}: {USER_WAIVER_GATE} cannot discharge finding {target_id} (findingClass={target.get('findingClass')!r}: protected or unclassified) — $security-reviewer authority only (C5)")
                bump("C5-protected-waiver-fail")
                continue
            # C3 (PASS closers): identity + authority + strength against the target.
            if gate == "PASS":
                if "reviewClosureProofs" in event:
                    association = (_review_associations or {}).get((rid, target_id))
                    if (type(association) is not QualifiedReviewAssociationV1
                            or association._seal is not _REVIEW_ASSOCIATION_SEAL
                            or association.target_raw_sha256 != rows[entry[0]].raw_line_sha256):
                        fail(errors, f"{rid}: actual reviewer association is unavailable for {target_id} (C3-review-proof)")
                        bump("C3-review-proof-fail")
                        continue
                    discharged[target_id] = rid
                    bump("closure-accepted")
                    continue
                custody = event.get("reviewArtifactCustody")
                if custody is not None and (
                    event.get("terminalClass") is not None
                    or target.get("role") in {"external-worker", "external-reviewer"}
                    or not isinstance(custody, dict)
                    or custody.get("targetRunId") != target_id
                    or custody.get("targetRawLineSha256") != rows[entry[0]].raw_line_sha256
                    or custody.get("sourceArtifact") != target.get("artifact")
                    or len(closes) != 1
                ):
                    fail(errors, f"{rid}: custody does not bind exact target {target_id} (WI-LEDGER-CUSTODY-STALE-TARGET)")
                    bump("WI-LEDGER-CUSTODY-STALE-TARGET")
                    continue
                if event.get("reviewedRole") is not None and not (
                    target.get("role") == "lead" and target.get("executionRole") == "main"
                ):
                    fail(errors, f"{rid}: reviewedRole is reserved for Lead/main target (C3-reviewed-role-fail)")
                    bump("C3-reviewed-role-fail")
                    continue
                if target.get("role") == "lead" and target.get("executionRole") == "main" and event.get("terminalClass") == "internal-authorizing":
                    fail(errors, f"{rid}: Lead/main requires truthful QA reviewedRole=lead (C3-reviewed-role-fail)")
                    bump("C3-reviewed-role-fail")
                    continue
                if event.get("terminalClass") == "internal-authorizing":
                    target_tuple = event.get("targetTuple")
                    evidence_id = event.get("externalEvidenceRunId")
                    evidence_positions = (
                        positions_by_run_id.get(evidence_id, [])
                        if isinstance(evidence_id, str)
                        else []
                    )
                    target_role = target.get("assignedRole") or target.get("role")
                    typed_close_ok = (
                        isinstance(target_tuple, dict)
                        and target_tuple.get("assignedInternalRole") == target_role
                        and target.get("executionRole") == "internal"
                        and target.get("terminalClass") != "external-nonauthorizing"
                        and target.get("workItem") == target_tuple.get("workItem")
                        and len(evidence_positions) == 1
                    )
                    if typed_close_ok:
                        evidence_pos, evidence_event = evidence_positions[0]
                        typed_close_ok = (
                            evidence_pos < pos
                            and evidence_event.get("terminalClass")
                            == "external-nonauthorizing"
                            and evidence_event.get("authorizing") is False
                            and evidence_event.get("closesRunIds") == []
                            and evidence_event.get("workItem")
                            == target_tuple.get("workItem")
                            and evidence_event.get("assignedRole")
                            == target_tuple.get("assignedInternalRole")
                            and evidence_event.get("artifactIdentity")
                            == target_tuple.get("artifactIdentity")
                            and event.get("artifactIdentity")
                            == evidence_event.get("artifactIdentity")
                        )
                        if evidence_event.get("provider") in {"codex", "claude"}:
                            launch_id = evidence_event.get("launchRunId")
                            launch_positions = (
                                positions_by_run_id.get(launch_id, [])
                                if isinstance(launch_id, str) else []
                            )
                            typed_close_ok = typed_close_ok and (
                                evidence_event.get("eventKind") == "terminal"
                                and evidence_event.get("status") == "completed"
                                and evidence_event.get("gate") == "PASS"
                                and "externalDispatchId" not in evidence_event
                                and "externalEvidenceRunId" not in evidence_event
                                and "externalDispatchId" not in event
                                and set(target_tuple) == {
                                    "workItem", "assignedInternalRole", "artifactIdentity"
                                }
                                and (axis(evidence_pos, "terminal_eligible") if _definition == "current" else (
                                    len(launch_positions) == 1
                                    and launch_positions[0][0] < evidence_pos
                                    and launch_positions[0][1].get("eventKind") == "launch"
                                    and launch_positions[0][1].get("workItem") == evidence_event.get("workItem")
                                    and launch_positions[0][1].get("provider") == evidence_event.get("provider")
                                    and launch_positions[0][1].get("assignedRole") == evidence_event.get("assignedRole")
                                    and launch_positions[0][1].get("executionRole") == evidence_event.get("executionRole")))
                            )
                        else:
                            typed_close_ok = typed_close_ok and (
                                evidence_event.get("externalDispatchId")
                                == target_tuple.get("externalDispatchId")
                                and event.get("externalDispatchId")
                                == evidence_event.get("externalDispatchId")
                            )
                        typed_close_ok = typed_close_ok and axis(
                            evidence_pos, "artifact_evidence_eligible"
                        )
                    if not typed_close_ok:
                        fail(errors, f"{rid}: internal closer does not bind one valid frozen external evidence tuple (C3)")
                        bump("C3-external-tuple-fail")
                        continue
                    discharged[target_id] = rid if isinstance(rid, str) else "<invalid>"
                    bump("closure-accepted")
                    continue
                closer_exec = event.get("executionRole")
                if closer_exec in LEGACY_EXECUTION_ROLES:
                    closer_exec = LEGACY_EXECUTION_ROLES[closer_exec]
                # Reviewer-side ONLY (design; governance: consultant is advisory-only and
                # never a gate authority; brigade is a dispatch surface, not a verdict role).
                if closer_exec not in {"external-reviewer", "internal"}:
                    fail(errors, f"{rid}: closer executionRole {event.get('executionRole')!r} cannot discharge a review verdict — reviewer-side (external-reviewer|internal) only (C3)")
                    bump("C3-executionrole-fail")
                    continue
                t_art, c_art = target.get("artifact"), event.get("artifact")
                t_assigned = target.get("assignedRole")
                t_identity = target.get("artifactIdentity")
                external_professional_close = (
                    target.get("role") == target.get("executionRole")
                    and target.get("role") in {"external-worker", "external-reviewer"}
                    and target.get("terminalClass") == "external-nonauthorizing"
                    and target.get("closesRunIds") == []
                    and isinstance(t_assigned, str)
                    and bool(t_assigned.strip())
                    and isinstance(t_art, str)
                    and bool(t_art.strip())
                    and isinstance(t_identity, str)
                    and bool(t_identity.strip())
                    and event.get("executionRole") == "internal"
                )
                if external_professional_close:
                    closer_assigned = event.get("assignedRole")
                    if event.get("role") != t_assigned or (
                        closer_assigned is not None and closer_assigned != t_assigned
                    ):
                        fail(errors, f"{rid}: closer profession does not match {target_id} (C3-external-profession-fail)")
                        bump("C3-external-profession-fail")
                        continue
                    if event.get("scope") != target.get("scope"):
                        fail(errors, f"{rid}: closer scope does not match {target_id} (C3-external-scope-fail)")
                        bump("C3-external-scope-fail")
                        continue
                    c_identity = event.get("artifactIdentity")
                    if not isinstance(c_identity, str) or not c_identity.strip() or c_identity != t_identity:
                        fail(errors, f"{rid}: closer artifact identity does not match {target_id} (C3-external-artifact-identity-fail)")
                        bump("C3-external-artifact-identity-fail")
                        continue
                    if not isinstance(c_art, str) or not c_art.strip() or c_art == t_art:
                        fail(errors, f"{rid}: closer report is not distinct from {target_id} (C3-external-report-fail)")
                        bump("C3-external-report-fail")
                        continue
                elif isinstance(t_art, str) and t_art.strip():
                    if not isinstance(c_art, str) or c_art != t_art:
                        fail(errors, f"{rid}: closer artifact {c_art!r} != target artifact {t_art!r} (C3)")
                        bump("C3-artifact-fail")
                        continue
                t_lane, c_lane = target.get("lane"), event.get("lane")
                if isinstance(t_lane, str) and t_lane.strip():
                    if not isinstance(c_lane, str) or c_lane != t_lane:
                        fail(errors, f"{rid}: closer lane {c_lane!r} != target lane {t_lane!r} (C3)")
                        bump("C3-lane-fail")
                        continue
                if not external_professional_close:
                    t_role = target.get("role")
                    if not isinstance(t_role, str) or not t_role.strip():
                        fail(errors, f"{rid}: target {target_id} lacks a concrete profession (C3-authority-fail)")
                        bump("C3-authority-fail")
                        continue
                    if t_role == "lead" and target.get("executionRole") == "main":
                        legacy_archive_closer = (
                            rows[pos].raw_line_ordinal in _archived_preclose_v2_rows
                            and rows[entry[0]].raw_line_ordinal in _archived_preclose_v2_rows
                            and rows[pos].epoch == "raw"
                            and rows[entry[0]].epoch == "raw"
                            and "reviewedRole" not in event
                        )
                        if legacy_archive_closer:
                            if event.get("role") != "lead" and event.get("assignedRole") != "lead":
                                fail(errors, f"{rid}: closer lacks authority over {target_id} (C3-authority-fail)")
                                bump("C3-authority-fail")
                                continue
                        elif (
                            event.get("role") != "qa-engineer"
                            or closer_exec != "internal"
                            or event.get("reviewedRole") != "lead"
                            or event.get("assignedRole") == "lead"
                            or len(closes) != 1
                        ):
                            fail(errors, f"{rid}: Lead/main requires truthful QA reviewedRole=lead for {target_id} (C3-reviewed-role-fail)")
                            bump("C3-reviewed-role-fail")
                            continue
                    elif event.get("role") != t_role and event.get("assignedRole") != t_role:
                        fail(errors, f"{rid}: closer lacks authority over {target_id} (role/assignedRole != {t_role!r}) (C3)")
                        bump("C3-authority-fail")
                        continue
                # Audit counters for the DEFERRED cathedral (fable impl gate): observe,
                # without enforcing, how often the deferred rules would have mattered.
                if target.get("provider") != event.get("provider"):
                    bump("audit-cross-provider-closure")
                t_rev, c_rev = target.get("artifactRevision"), event.get("artifactRevision")
                if isinstance(t_rev, str) and isinstance(c_rev, str) and t_rev != c_rev:
                    bump("audit-artifact-revision-drift")
                t_eff, c_eff = target.get("effort"), event.get("effort")
                if _format1_effort and t_eff in EFFORT_ORDER:
                    # Totality (fail closed): a target that declares its tier cannot be
                    # closed by an undeclared-tier closer — omission is not a bypass.
                    if c_eff not in EFFORT_ORDER:
                        fail(errors, f"{rid}: target declares effort {t_eff} but closer omits effort (C3 totality)")
                        bump("C3-effort-omitted-fail")
                        continue
                    if (
                        target.get("provider") == event.get("provider")
                        and EFFORT_ORDER.index(c_eff) < EFFORT_ORDER.index(t_eff)
                    ):
                        fail(errors, f"{rid}: closer effort {c_eff} < target effort {t_eff} (C3 same-provider tier)")
                        bump("C3-effort-fail")
                        continue
            discharged[target_id] = rid if isinstance(rid, str) else "<invalid>"
            bump("closure-accepted")

    # Open v2 REVISE obligations. Scoped to schemaVersion 2 on purpose: the pre-existing
    # v1 ledgers migrate by hand with user sign-off (fable minimal-slice gate) instead of
    # retroactively failing every historical item.
    open_revise = [
        event for pos, event in enumerate(events)
        if axis(pos, "revise_target_eligible")
        and event.get("runId") not in discharged
    ]
    tel["open-revise"] = tel.get("open-revise", 0) + len(open_revise)
    # Unsettled launches (no terminal) are strict-mode blockers too: a lost terminal
    # must not make a possibly-REVISE run invisible to the push gate.
    open_launches = [
        event for pos, event in enumerate(events)
        if axis(pos, "launch_eligible")
        and isinstance(event.get("runId"), str)
        and event["runId"] not in terminals_by_launch
    ]
    tel["open-launches"] = tel.get("open-launches", 0) + len(open_launches)
    if _closed_relations_out is not None:
        _closed_relations_out.update(discharged)
    return open_revise, open_launches


def _validate_closure_authority(
    rows, errors, telemetry=None, *, validity=None, event_validity=None,
    _archived_preclose_v2_rows=frozenset(), _review_item=None, _review_inputs=None,
    _closed_relations_out=None,
):
    """Current authority, including the same captured owner for new review proofs."""
    associations = _receive_review_associations(rows, validity if validity is not None else event_validity,
                                               _review_item, _review_inputs, errors)
    return _reduce_closure_relations(
        rows, errors, telemetry, validity=validity, event_validity=event_validity,
        _archived_preclose_v2_rows=_archived_preclose_v2_rows, _definition="current",
        _review_associations=associations, _closed_relations_out=_closed_relations_out,
    )


def _validate_closure_from_inputs(
    rows: Sequence[RuntimeLedgerRowV1],
    errors: list[str],
    telemetry: dict[str, int] | None = None,
    *,
    validity: Sequence[LedgerEventValidityV1] | None = None,
    event_validity: Sequence[LedgerEventValidityV1] | Sequence[bool] | None = None,
    context: LedgerValidationContextV1 | None = None,
    _item: Path | None = None,
    _inputs: _CurrentEvidenceV1 | None = None,
    _closed_relations_out: dict[str, str] | None = None,
) -> tuple[list[Mapping[str, object]], list[Mapping[str, object]]]:
    """Reduce authority only from raw rows or their exact receipt-minted context."""

    selected_validity = validity if validity is not None else event_validity
    selected_validity = _closure_validity(rows, selected_validity, errors)
    if selected_validity is None:
        return [], []
    pending: list = []
    inactive = _resolve_closure_invalidations_from_inputs(rows, selected_validity, errors, telemetry,
        context=context, pending_closing_effects_out=pending, _item=_item, _inputs=_inputs)
    available = _withhold_pending_closers(rows, selected_validity, pending)
    active_rows = tuple(row for i, row in enumerate(rows) if i not in inactive)
    active_validity = tuple(entry for i, entry in enumerate(available) if i not in inactive)
    if _item is not None:
        masks = _derive_authority_masks(active_rows,
            tuple(entry.current_schema_valid for entry in active_validity), _item,
            _definition="current", _inputs=_inputs, _diagnostics=errors, _telemetry=telemetry,
            _history_custody=context.history_custody if context is not None else (),
            _selection_qualified=_inputs.authority_qualified() if _inputs is not None else True)
        active_validity = _qualified_validity(active_rows, active_validity,
            tuple(LedgerEventValidityV1(entry.current_schema_valid, mask)
                  for entry, mask in zip(active_validity, masks)), errors)
    return _validate_closure_authority(active_rows, errors, telemetry, validity=active_validity,
        _review_item=_item, _review_inputs=_inputs, _closed_relations_out=_closed_relations_out)

def validate_closure(
    rows: Sequence[RuntimeLedgerRowV1], errors: list[str], telemetry: dict[str, int] | None = None, *,
    validity: Sequence[LedgerEventValidityV1] | None = None,
    event_validity: Sequence[LedgerEventValidityV1] | Sequence[bool] | None = None,
    context: LedgerValidationContextV1 | None = None,
    closed_relations_out: dict[str, str] | None = None,
) -> tuple[list[Mapping[str, object]], list[Mapping[str, object]]]:
    # A positive owner-reduced relation, never absence from an open-obligation list.
    # Clear before all failure paths so reused output cannot retain old authority.
    if closed_relations_out is not None:
        closed_relations_out.clear()
    if context is None and rows and isinstance(rows[0], Mapping):
        rows = _runtime_rows_from_events(rows)
    received = _receive_helper_context(rows, context, errors, target=_SOURCE_OWNED_CURRENT_TARGET)
    if received is None:
        return [], []
    rows, context, qualified, received_result = received
    if received_result is not None:
        errors.extend(received_result.diagnostics)
    selected = validity if validity is not None else event_validity
    selected = _qualified_validity(rows, selected, qualified, errors)
    if selected is None:
        return [], []
    owner = _context_evaluation(context)
    # Parsing/projection admission is prerequisite to positive closure evidence.
    # Per-event historical diagnostics remain separate and do not erase valid relations.
    if owner is not None and owner.admission_diagnostics():
        closed_relations_out = None
    # Caller restrictions narrow returned effects; the received source already owns its full observations.
    return _validate_closure_from_inputs(rows, [] if received_result is not None else errors,
        telemetry, validity=selected, context=context,
        _item=owner.item if owner is not None else None, _inputs=owner.inputs if owner is not None else None,
        _closed_relations_out=closed_relations_out)



def classify_migrated_launch_terminals(
    events: Sequence[Mapping[str, object]], target_pos: int, item: Path,
    relation_index: tuple[Mapping[str, list[int]], Mapping[str, list[int]]] | None = None,
    *, migration_pos: int | None = None,
) -> tuple[tuple[int, ...], str | None]:
    """Classify settlement positions for one already-bound migrated terminal.

    The historical finding has no terminal authority. Only one later, neutral
    terminal with the exact launch metadata may supply that authority instead.
    Migration identity, digest and normalization are owned by the projector.
    """
    target = events[target_pos]
    launch_id = target.get("launchRunId")
    if not isinstance(launch_id, str):
        return (), "migration target has no launchRunId"
    if relation_index is None:
        positions: dict[str, list[int]] = {}
        terminals_by_launch: dict[str, list[int]] = {}
        for pos, event in enumerate(events):
            run_id = event.get("runId")
            if isinstance(run_id, str):
                positions.setdefault(run_id, []).append(pos)
            if event.get("eventKind") == "terminal" and isinstance(event.get("launchRunId"), str):
                terminals_by_launch.setdefault(event["launchRunId"], []).append(pos)
        relation_index = positions, terminals_by_launch
    positions, terminals_by_launch = relation_index
    launches = positions.get(launch_id, ())
    if (
        len(launches) != 1 or launches[0] >= target_pos
        or events[launches[0]].get("eventKind") != "launch"
    ):
        return (), "migration target does not reference one earlier launch"
    launch_errors: list[str] = []
    validate_event(dict(events[launches[0]]), item, set(), launch_errors)
    if launch_errors:
        return (), "migration target launch is not individually valid"
    terminal_positions = terminals_by_launch.get(launch_id, ())
    if terminal_positions == [target_pos]:
        return (), None
    failure = "migration target launch has duplicate or mismatched terminal"
    if (
        len(terminal_positions) != 2 or terminal_positions[0] != target_pos
        or migration_pos is None or terminal_positions[1] <= migration_pos
        or target.get("gate") != "REVISE"
    ):
        return (), failure
    neutral_pos = terminal_positions[1]
    neutral = events[neutral_pos]
    launch = events[launches[0]]
    neutral_errors: list[str] = []
    other_run_ids = {
        run_id.casefold()
        for run_id, event_positions in positions.items()
        if any(pos != neutral_pos for pos in event_positions)
    }
    validate_event(dict(neutral), item, other_run_ids, neutral_errors)
    if (
        neutral_errors or neutral.get("schemaVersion") != 2
        or neutral.get("status") != "completed" or neutral.get("gate") != "none"
        or "findingClass" in neutral or neutral.get("closesRunIds", []) != []
        or neutral.get("authorizing") is True
        or launch_terminal_binding_mismatches(launch, neutral)
    ):
        return (), failure
    return (neutral_pos,), None


def migration_terminal_launch_relation_error(
    events: Sequence[Mapping[str, object]], target_pos: int, item: Path,
    relation_index: tuple[Mapping[str, list[int]], Mapping[str, list[int]]] | None = None,
    *, migration_pos: int | None = None,
) -> str | None:
    """Return the classifier's exact relation failure for a migration target."""
    return classify_migrated_launch_terminals(
        events, target_pos, item, relation_index, migration_pos=migration_pos,
    )[1]


LEGACY_PROJECTION_MANIFEST_DIR = "legacy-ledger-projection-manifests"
LEGACY_PROJECTION_REGISTRY = "legacy-ledger-projections.jsonl"
LEGACY_HISTORICAL_DISPOSITIONS = "legacy-ledger-historical-dispositions"
LEGACY_PROJECTION_PROFILE_REGISTRY = {
    ("canonical-v0-shape", 1),
    ("attempt-pair-v0", 1),
    ("review-summary-v0", 1),
    ("identity-ledger-v1-string", 1),
    ("identity-record-v0", 1),
}
LEGACY_PROJECTION_IDS = {
    "profile": "WI-LEDGER-MIGRATION-PROFILE-UNSUPPORTED",
    "manifest": "WI-LEDGER-MIGRATION-MANIFEST-INVALID",
    "identity": "WI-LEDGER-MIGRATION-TARGET-IDENTITY",
    "ledger": "WI-LEDGER-MIGRATION-LEDGER-DRIFT",
    "digest": "WI-LEDGER-MIGRATION-TARGET-DIGEST",
    "replacement": "WI-LEDGER-MIGRATION-REPLACEMENT-MISMATCH",
    "topology": "WI-LEDGER-MIGRATION-TOPOLOGY",
    "settlement": "WI-LEDGER-MIGRATION-SETTLEMENT-FORBIDDEN",
}
_LEGACY_ROLE_MAP = {"qa": "qa-engineer", "analysis": "analyst", "lead": "lead"}
_LEGACY_EXECUTION_ROLE_MAP = {"lead": "main", "main": "main", "internal": "internal"}
_STRICT_UTC_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z", re.ASCII)


def _projection_fail(errors: list[str], kind: str, detail: str) -> None:
    fail(errors, f"{LEGACY_PROJECTION_IDS[kind]}: {detail}")


_LEDGER_H1_POLICY = "2026-08-28-ledger-h1-compatibility-boundary"
_LEDGER_H1_PROFILE = "sealed-active-prefix-v1"
_LEDGER_H1_H1_MANIFEST = "work-items/decision-h1-compatibility.json"
_LEDGER_H1_MANIFEST_DIR = "work-items/legacy-ledger-projection-manifests"
_LEDGER_H1_REGISTRY = "work-items/legacy-ledger-projections.jsonl"
_LEDGER_H1_RECEIPT_DIR = "work-items/legacy-ledger-projection-receipts"


def _ledger_h1_live_participants_exist(root: Path, *, ledger_resource_budget=None, transition_resource_budget=None) -> bool:
    """Detect an exact root/archive set or one invalid observed topology."""

    try:
        return _resolve_ledger_h1_artifact_set_location(root, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget) is not None
    except _LedgerH1AcquisitionError:
        return True


def _resolve_ledger_h1_artifact_set_location(root: Path, *, ledger_resource_budget=None, transition_resource_budget=None):
    lifecycle = load_lifecycle_owner()
    try:
        return lifecycle.resolve_ledger_h1_artifact_set_location(
            root.path if isinstance(root, _CapturedHistoryPath) else root, input_role="repository-root",
            **({"acquired_input": root} if isinstance(root, _CapturedHistoryPath) else {}), ledger_resource_budget=ledger_resource_budget
        , transition_resource_budget=transition_resource_budget)
    except lifecycle.LifecycleError as exc:
        raise _LedgerH1AcquisitionError(
            exc.failure_id,
            _LEDGER_H1_H1_MANIFEST,
        ) from exc


def _ledger_h1_digest(domain: str, value: object) -> str:
    return hashlib.sha256(
        domain.encode("ascii") + b"\0" + _canonical_projection_bytes(value)
    ).hexdigest()


_LEDGER_H1_AUTHORITY_FIELDS_V1 = (
    "launchEligible",
    "terminalEligible",
    "reviseTargetEligible",
    "closerEligible",
    "artifactEvidenceEligible",
)


def _ledger_h1_authority_wire(authority: LedgerAuthorityV1) -> dict[str, bool]:
    values = (
        authority.launch_eligible,
        authority.terminal_eligible,
        authority.revise_target_eligible,
        authority.closer_eligible,
        authority.artifact_evidence_eligible,
    )
    return dict(zip(_LEDGER_H1_AUTHORITY_FIELDS_V1, values))


def _ledger_h1_parse_lines(
    raw: bytes, source: str, errors: list[str],
    *, ledger_acquisition_complete_out: list[bool] | None = None, ledger_resource_budget=None,
) -> tuple[list[dict[str, object]], list[bytes]]:
    if ledger_acquisition_complete_out is not None:
        ledger_acquisition_complete_out.append(False)
    if not isinstance(raw, bytes) or not raw:
        fail(errors, f"WI-LEDGER-MIGRATION-LEDGER-DRIFT: {source} is empty or not bytes")
        return [], []
    budget = _ledger_resource_budget(ledger_resource_budget)
    try:
        read_ledger_bytes(source, budget, source_bytes=raw)
    except ValueError as exc:
        fail(errors, str(exc))
        return [], []
    if raw.count(b"\n") + int(not raw.endswith(b"\n")) > budget.max_events:
        fail(errors, f"WI-LEDGER-RESOURCE-INCOMPLETE: {source} exceeds admitted physical line allowance {budget.max_events}")
        return [], []
    physical = list(io.BytesIO(raw))
    if (
        any(not line.endswith(b"\n") or not line[:-1].strip() for line in physical)
    ):
        fail(errors, f"WI-LEDGER-MIGRATION-LEDGER-DRIFT: {source} has invalid physical lines")
        return [], []
    events: list[dict[str, object]] = []
    complete = True
    for ordinal, line in enumerate(physical, start=1):
        body = line[:-1]
        if len(body) > MAX_LEDGER_LINE_BYTES:
            fail(errors, f"{source}:{ordinal}: event exceeds bounded line length")
            complete = False
            continue
        try:
            text = body.decode("utf-8", errors="strict")
            events.append(
                decode_json_object(
                    text, source=f"{source}:{ordinal}", maximum_bytes=MAX_LEDGER_LINE_BYTES
                )
            )
        except (UnicodeDecodeError, ValueError) as exc:
            fail(errors, str(exc))
            complete = False
    if ledger_acquisition_complete_out is not None:
        ledger_acquisition_complete_out[-1] = complete
    return events, physical


def _ledger_h1_runtime_rows(
    ledger_path: str,
    raw: bytes,
    prefix_line_count: int | None,
    item: Path,
    errors: list[str],
    *,
    historical_pass_custody_blobs: Mapping[str, bytes] | None = None,
    historical_pass_custody_out: list[Mapping[tuple[int, str, str, str], str]] | None = None,
    ledger_acquisition_complete_out: list[bool] | None = None, ledger_resource_budget=None,
    _inputs: _CurrentEvidenceV1 | None = None,
) -> tuple[RuntimeLedgerRowV1, ...]:
    events, physical = _ledger_h1_parse_lines(
        raw, ledger_path, errors,
        ledger_acquisition_complete_out=ledger_acquisition_complete_out, ledger_resource_budget=ledger_resource_budget
    )
    if len(events) != len(physical):
        return ()
    rows = tuple(
        RuntimeLedgerRowV1(
            MappingProxyType(copy.deepcopy(event)),
            ordinal,
            hashlib.sha256(line).hexdigest(),
            hashlib.sha256(line.rstrip(b"\r\n")).hexdigest(),
            _ledger_h1_digest(
                "orchestrarium:ledger-h1:projected-event:v1", event
            ),
            (
                "raw"
                if prefix_line_count is None
                else "sealed-prefix" if ordinal <= prefix_line_count else "strict-suffix"
            ),
            _NO_LEDGER_AUTHORITY,
        )
        for ordinal, (event, line) in enumerate(zip(events, physical), start=1)
    )
    custody, custody_errors = _resolve_historical_pass_custody_from_inputs(
        item, raw, events,
        tuple({"line": row.raw_line_ordinal, "sha256": row.raw_body_sha256} for row in rows),
        candidate_blobs=historical_pass_custody_blobs, ledger_resource_budget=ledger_resource_budget
        , _inputs=_inputs
    )
    errors.extend(custody_errors)
    if historical_pass_custody_out is not None:
        historical_pass_custody_out.append(custody)
    current = [False] * len(rows)
    masks = _derive_authority_masks(rows, current, item, custody, _inputs=_inputs, _definition="historical")
    return tuple(
        RuntimeLedgerRowV1(
            row.event,
            row.raw_line_ordinal,
            row.raw_line_sha256,
            row.raw_body_sha256,
            row.projected_event_sha256,
            row.epoch,
            mask,
        )
        for row, mask in zip(rows, masks)
    )


def _ledger_h1_view_wire(
    entry: Mapping[str, object], rows: Sequence[RuntimeLedgerRowV1]
) -> tuple[dict[str, object], tuple[str, ...], tuple[str, ...]]:
    prefix_rows = list(rows[: entry["prefixLineCount"]])
    eligible = {
        row.event["runId"]
        for row in prefix_rows
        if row.authority.launch_eligible and isinstance(row.event.get("runId"), str)
    }
    settled = {
        row.event["launchRunId"]
        for row in prefix_rows
        if row.authority.terminal_eligible
        and isinstance(row.event.get("launchRunId"), str)
    }
    validity = tuple(
        LedgerEventValidityV1(False, row.authority) for row in prefix_rows
    )
    reduction_errors: list[str] = []
    open_revise_rows, _ = _reduce_closure_relations(
        prefix_rows, reduction_errors, validity=validity, _format1_effort=True, _definition="historical"
    )
    open_revises = {
        row["runId"]
        for row in open_revise_rows
        if isinstance(row.get("runId"), str)
    }
    sort_ids = lambda values: sorted(values, key=lambda value: value.encode("utf-8"))
    reduction = {
        "effectiveRowCount": len(prefix_rows),
        "eligibleLaunchRunIds": sort_ids(eligible),
        "settledLaunchRunIds": sort_ids(settled),
        "openLaunchRunIds": sort_ids(eligible - settled),
        "openReviseRunIds": sort_ids(open_revises),
    }
    wire_rows = []
    for row in prefix_rows:
        authority = _ledger_h1_authority_wire(row.authority)
        wire_rows.append(
            {
                "ledgerPath": entry["ledgerPath"],
                "rawLineOrdinal": row.raw_line_ordinal,
                "rawLineSha256": row.raw_line_sha256,
                "projectedEventSha256": row.projected_event_sha256,
                "authority": authority,
                "authorityMaskSha256": _ledger_h1_digest(
                    "orchestrarium:ledger-h1:authority-mask:v1", authority
                ),
            }
        )
    wire = {
        "schemaVersion": 1,
        "profileId": _LEDGER_H1_PROFILE,
        "profileVersion": 1,
        "ledgerPath": entry["ledgerPath"],
        "prefixLineCount": entry["prefixLineCount"],
        "prefixByteLength": entry["prefixByteLength"],
        "prefixSha256": entry["prefixSha256"],
        "rows": wire_rows,
        "reduction": reduction,
    }
    return wire, tuple(reduction["openReviseRunIds"]), tuple(reduction["openLaunchRunIds"])


def _ledger_h1_historical_wire(
    entry: Mapping[str, object], rows: Sequence[RuntimeLedgerRowV1], raw: bytes,
) -> tuple[dict[str, object], tuple[str, ...], tuple[str, ...]] | None:
    if not isinstance(raw, bytes) or not raw:
        return None
    errors: list[str] = []
    wire = _projection_json_object(raw, f"H1 historical wire {entry['ledgerPath']}", errors)
    if wire is None:
        return None
    try:
        if _canonical_projection_bytes(wire) != raw:
            return None
    except (TypeError, ValueError, UnicodeEncodeError, RecursionError):
        return None
    wire_fields = {
        "schemaVersion", "profileId", "profileVersion", "ledgerPath",
        "prefixLineCount", "prefixByteLength", "prefixSha256", "rows", "reduction",
    }
    if not _strict_shape(wire, wire_fields, wire_fields, errors, "H1 historical wire"):
        return None
    prefix_count = entry["prefixLineCount"]
    if (
        type(prefix_count) is not int
        or type(wire["schemaVersion"]) is not int or wire["schemaVersion"] != 1
        or wire["profileId"] != _LEDGER_H1_PROFILE
        or type(wire["profileVersion"]) is not int or wire["profileVersion"] != 1
        or wire["ledgerPath"] != entry["ledgerPath"]
        or type(wire["prefixLineCount"]) is not int
        or wire["prefixLineCount"] != prefix_count
        or type(wire["prefixByteLength"]) is not int
        or wire["prefixByteLength"] != entry["prefixByteLength"]
        or wire["prefixSha256"] != entry["prefixSha256"]
        or not isinstance(wire["rows"], list)
        or len(rows) < prefix_count
        or len(wire["rows"]) != prefix_count
    ):
        return None
    row_fields = {
        "ledgerPath", "rawLineOrdinal", "rawLineSha256",
        "projectedEventSha256", "authority", "authorityMaskSha256",
    }
    mask_fields = set(_LEDGER_H1_AUTHORITY_FIELDS_V1)
    for actual, source in zip(wire["rows"], rows[:prefix_count]):
        if (
            not isinstance(actual, dict)
            or not _strict_shape(actual, row_fields, row_fields, errors, "H1 historical row")
            or actual["ledgerPath"] != entry["ledgerPath"]
            or type(actual["rawLineOrdinal"]) is not int
            or actual["rawLineOrdinal"] != source.raw_line_ordinal
            or actual["rawLineSha256"] != source.raw_line_sha256
            or actual["projectedEventSha256"] != source.projected_event_sha256
            or not isinstance(actual["authority"], dict)
            or not _strict_shape(
                actual["authority"], mask_fields, mask_fields, errors,
                "H1 historical authority mask",
            )
            or any(type(value) is not bool for value in actual["authority"].values())
            or actual["authorityMaskSha256"] != _ledger_h1_digest(
                "orchestrarium:ledger-h1:authority-mask:v1", actual["authority"]
            )
        ):
            return None
    reduction_fields = {
        "effectiveRowCount", "eligibleLaunchRunIds", "settledLaunchRunIds",
        "openLaunchRunIds", "openReviseRunIds",
    }
    reduction = wire["reduction"]
    if (
        not isinstance(reduction, dict)
        or not _strict_shape(
            reduction, reduction_fields, reduction_fields, errors,
            "H1 historical reduction",
        )
        or type(reduction["effectiveRowCount"]) is not int
        or reduction["effectiveRowCount"] != prefix_count
    ):
        return None
    def sorted_ids(value: object) -> tuple[str, ...] | None:
        if not isinstance(value, list) or any(type(item) is not str for item in value):
            return None
        try:
            ordered = sorted(set(value), key=lambda item: item.encode("utf-8"))
        except UnicodeEncodeError:
            return None
        return tuple(value) if value == ordered else None
    eligible = sorted_ids(reduction["eligibleLaunchRunIds"])
    settled = sorted_ids(reduction["settledLaunchRunIds"])
    open_launches = sorted_ids(reduction["openLaunchRunIds"])
    open_revises = sorted_ids(reduction["openReviseRunIds"])
    if (
        eligible is None or settled is None or open_launches is None
        or open_revises is None
        or open_launches != tuple(sorted(
            set(eligible) - set(settled), key=lambda item: item.encode("utf-8")
        ))
    ):
        return None
    return wire, open_revises, open_launches


def _ledger_h1_invalid_contexts(
    root: Path,
    artifacts: LedgerCompatibilityArtifactSetV1,
    failure_ids: Sequence[str],
    diagnostics: Sequence[str], ledger_resource_budget=None,
) -> Mapping[str, LedgerValidationContextV1]:
    token = object()
    contexts: dict[str, LedgerValidationContextV1] = {}
    for ledger_path, raw in artifacts.ledger_bytes_by_path.items():
        item = root.joinpath(*PurePosixPath(ledger_path).parts[:-1])
        row_errors: list[str] = []
        rows = _ledger_h1_runtime_rows(ledger_path, raw, 0, item, row_errors, ledger_resource_budget=ledger_resource_budget)
        contexts[ledger_path] = LedgerValidationContextV1(
            ledger_path,
            tuple(
                RuntimeLedgerRowV1(
                    row.event,
                    row.raw_line_ordinal,
                    row.raw_line_sha256,
                    row.raw_body_sha256,
                    row.projected_event_sha256,
                    "raw",
                    _NO_LEDGER_AUTHORITY,
                )
                for row in rows
            ),
            None,
            LedgerCompatibilityObservationV1(
                "invalid",
                tuple(dict.fromkeys(failure_ids)),
                tuple((*diagnostics, *row_errors)),
            ),
            (),
            (),
            token,
        )
    return MappingProxyType(contexts)


_INVALID_CURRENT_DISPOSITION_MODE = "invalid-current-nonauthorizing"
_INVALID_CURRENT_DISPOSITION_NOTICE = (
    "WI-LEDGER-COMPAT-SUFFIX-DISPOSED-NONAUTHORIZING"
)


def terminal_has_valid_earlier_launch(
    events: Sequence[Mapping[str, object]], target_position: int, item: Path,
    run_positions: Mapping[str, tuple[int, ...]],
) -> bool:
    """Test one indexed physical relation, including the launch's own validity."""

    target = events[target_position]
    launch_id = target.get("launchRunId")
    matches = run_positions.get(launch_id.casefold(), ()) if isinstance(launch_id, str) else ()
    if len(matches) != 1 or matches[0] >= target_position:
        return False
    launch = events[matches[0]]
    if launch.get("runId") != launch_id or launch.get("eventKind") != "launch":
        return False
    launch_errors: list[str] = []
    validate_event(dict(launch), item, set(), launch_errors)
    return not launch_errors


def _invalid_current_disposition_target(
    rows: Sequence[RuntimeLedgerRowV1],
    item: Path,
    prefix_line_count: int,
    disposition_position: int,
    disposition_event: Mapping[str, object],
    errors: list[str],
    *,
    raw_v2: bool = False,
    ordinal_positions: Mapping[int, int] | None = None,
    run_positions: Mapping[str, tuple[int, ...]] | None = None,
    relation_events: Sequence[Mapping[str, object]] | None = None,
    allow_orphan: bool = False,
    _inputs: _CurrentEvidenceV1 | None = None,
) -> int | None:
    """Return one exact invalid non-control suffix target for writer and reader."""

    failure_id = "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET"
    ordinal = disposition_event.get("invalidatesRawLineOrdinal")
    target_run_id = disposition_event.get("invalidatesRunId")
    target_sha256 = disposition_event.get("invalidatesEventSha256")
    if ordinal_positions is None:
        ordinal_positions = {row.raw_line_ordinal: pos for pos, row in enumerate(rows)}
    if run_positions is None:
        by_run: dict[str, list[int]] = {}
        for pos, row in enumerate(rows):
            run_id = row.event.get("runId")
            if isinstance(run_id, str):
                by_run.setdefault(run_id.casefold(), []).append(pos)
        run_positions = {key: tuple(value) for key, value in by_run.items()}
    target_position = ordinal_positions.get(ordinal) if type(ordinal) is int else None
    if (
        type(ordinal) is not int
        or ordinal <= prefix_line_count
        or ordinal < 1
        or target_position is None
        or target_position >= disposition_position
    ):
        fail(errors, f"{failure_id}: target ordinal is outside the earlier strict suffix")
        return None
    target = rows[target_position]
    event = target.event
    matching_runs = run_positions.get(target_run_id.casefold(), ()) if isinstance(target_run_id, str) else ()
    if (
        target.epoch not in {"strict-suffix", "raw"}
        or target.raw_line_sha256 != target_sha256
        or event.get("runId") != target_run_id
        or len(matching_runs) != 1
    ):
        fail(errors, f"{failure_id}: target ordinal/hash/runId identity differs")
        return None
    if event.get("eventKind") in {
        "launch",
        "closure-invalidation",
        LEGACY_MIGRATION_KIND,
    } or any(
        field in event
        for field in (
            "migrationAction",
            "migratesRunId",
            "revokesMigrationRunId",
            "invalidationMode",
        )
    ):
        fail(errors, f"{failure_id}: target control/lifecycle kind is ineligible")
        return None
    target_errors: list[str] = []
    _validate_event(dict(event), item, set(), target_errors, _inputs=_inputs)
    orphan = bool(
        allow_orphan
        and relation_events is not None
        and event.get("schemaVersion") == 2
        and event.get("eventKind") == "terminal"
        and event.get("status") == "completed"
        and not terminal_has_valid_earlier_launch(
            relation_events, target_position, item, run_positions
        )
    )
    if not target_errors and not orphan:
        fail(errors, f"{failure_id}: target is current-schema valid")
        return None
    if raw_v2:
        run_id = event.get("runId")
        expected_status_error = f"{run_id}: BLOCKED gate requires blocked status"
        expected_errors = (
            [f"{run_id}: invalid gate 'BLOCKED'", expected_status_error]
            if event.get("gate") == "BLOCKED"
            else [expected_status_error]
            if isinstance(event.get("gate"), str)
            and event["gate"] in GATE_VALUES
            and event["gate"].startswith("BLOCKED:")
            else []
        )
        if (
            event.get("schemaVersion") != 2
            or event.get("eventKind") != "terminal"
            or event.get("status") != "completed"
            or (target_errors != expected_errors and not (orphan and not target_errors))
        ):
            fail(errors, f"{failure_id}: raw V2 target has unrelated per-event errors")
            return None
    return target_position


def _suffix_manifest_entry(
    item: Path,
    ledger_manifest_bytes: bytes,
    errors: list[str],
) -> tuple[dict[str, object], str] | None:
    manifest = _projection_json_object(
        ledger_manifest_bytes.rstrip(b"\n"), "ledger compatibility manifest", errors
    )
    required = {
        "schemaVersion", "manifestId", "policyDecision", "profiles", "entries",
        "openReviseIdentitySha256", "openReviseOracleSha256",
    }
    if (
        manifest is None
        or set(manifest) != required
        or manifest.get("schemaVersion") != 2
        or manifest.get("policyDecision") != _LEDGER_H1_POLICY
        or not isinstance(manifest.get("entries"), list)
    ):
        fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET: ledger manifest is invalid")
        return None
    target = _projection_target_identity(
        item, item / "agent-runs.jsonl", errors
    )
    if target is None:
        fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET: work item has no safe repository identity")
        return None
    _root, work_item = target
    ledger_path = f"{work_item}/agent-runs.jsonl"
    entries = [
        entry
        for entry in manifest["entries"]
        if isinstance(entry, dict)
        and entry.get("workItem") == work_item
        and entry.get("ledgerPath") == ledger_path
    ]
    if len(entries) != 1:
        fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET: manifest target is missing or non-unique")
        return None
    entry = entries[0]
    if (
        entry.get("profileId") != _LEDGER_H1_PROFILE
        or entry.get("profileVersion") != 1
        or type(entry.get("prefixLineCount")) is not int
        or entry["prefixLineCount"] < 1
        or type(entry.get("prefixByteLength")) is not int
        or entry["prefixByteLength"] < 1
        or not isinstance(entry.get("prefixSha256"), str)
        or SHA256_RE.fullmatch(entry["prefixSha256"]) is None
    ):
        fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET: manifest prefix entry is invalid")
        return None
    return entry, ledger_path


def validate_invalid_current_disposition_candidate(
    item: Path,
    ledger_bytes: bytes,
    disposition_event: Mapping[str, object],
    *,
    ledger_manifest_bytes: bytes | None = None,
    expected_ledger_sha256: str | None = None, ledger_resource_budget=None,
transition_resource_budget=None) -> tuple[str, ...]:
    """Validate one H1 suffix or ordinary raw-V2 append/replay without authority."""

    errors: list[str] = []
    if (ledger_manifest_bytes is None) == (expected_ledger_sha256 is None):
        fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET: select exactly one ledger binding")
        return tuple(errors)
    if not isinstance(ledger_bytes, bytes):
        fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET: ledger is not bytes")
        return tuple(errors)
    raw_v2 = expected_ledger_sha256 is not None
    if raw_v2:
        root = repo_root_for(item)
        if (
            not isinstance(expected_ledger_sha256, str)
            or SHA256_RE.fullmatch(expected_ledger_sha256) is None
            or root is None
            or _ledger_h1_live_participants_exist(root, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
        ):
            fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET: ordinary raw V2 binding is invalid")
            return tuple(errors)
        ledger_path = f"{item.relative_to(root).as_posix()}/agent-runs.jsonl"
        prefix_line_count = 0
    else:
        assert ledger_manifest_bytes is not None
        selected = _suffix_manifest_entry(item, ledger_manifest_bytes, errors)
        if selected is None:
            return tuple(errors)
        entry, ledger_path = selected
        prefix_line_count = entry["prefixLineCount"]
        boundary = entry["prefixByteLength"]
        prefix = ledger_bytes[:boundary]
        if (
            len(prefix) != boundary
            or not prefix.endswith(b"\n")
            or len(prefix.splitlines(keepends=True)) != prefix_line_count
            or hashlib.sha256(prefix).hexdigest() != entry["prefixSha256"]
        ):
            fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET: sealed prefix differs")
            return tuple(errors)
    rows = _ledger_h1_runtime_rows(ledger_path, ledger_bytes, prefix_line_count, item, errors, ledger_resource_budget=ledger_resource_budget)
    if raw_v2 and errors:
        return tuple(errors)
    if raw_v2:
        if not rows or any(row.event.get("schemaVersion") != 2 for row in rows):
            fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET: ordinary ledger must be entirely V2")
            return tuple(errors)
        exact_rows = [
            position for position, row in enumerate(rows)
            if dict(row.event) == dict(disposition_event)
        ]
        if len(exact_rows) > 1 or (exact_rows and exact_rows[0] != len(rows) - 1):
            fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-CONFLICT: disposition is not the final exact row")
            return tuple(errors)
        physical = ledger_bytes.splitlines(keepends=True)
        original = b"".join(physical[:-1]) if exact_rows else ledger_bytes
        if hashlib.sha256(original).hexdigest() != expected_ledger_sha256:
            fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET: whole-ledger digest differs")
            return tuple(errors)
    disposition_errors: list[str] = []
    _validate_event(dict(disposition_event), item, set(), disposition_errors)
    if disposition_errors:
        errors.extend(
            f"WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-INVALID: {message}"
            for message in disposition_errors
        )
        return tuple(errors)
    exact_positions = [
        position
        for position, row in enumerate(rows)
        if dict(row.event) == dict(disposition_event)
    ]
    disposition_position = exact_positions[0] if len(exact_positions) == 1 else len(rows)
    run_id = disposition_event.get("runId")
    target_identity = (
        disposition_event.get("invalidatesRawLineOrdinal"),
        disposition_event.get("invalidatesRunId"),
        disposition_event.get("invalidatesEventSha256"),
    )
    for position, row in enumerate(rows):
        event = row.event
        if event.get("invalidationMode") != _INVALID_CURRENT_DISPOSITION_MODE:
            if event.get("runId") == run_id:
                fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-CONFLICT: disposition runId is reused")
            continue
        existing_identity = (
            event.get("invalidatesRawLineOrdinal"),
            event.get("invalidatesRunId"),
            event.get("invalidatesEventSha256"),
        )
        if position != disposition_position and (
            event.get("runId") == run_id or existing_identity == target_identity
        ):
            fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-CONFLICT: target or disposition differs from existing row")
    _invalid_current_disposition_target(
        rows,
        item,
        prefix_line_count,
        disposition_position,
        disposition_event,
        errors,
        raw_v2=raw_v2,
    )
    return tuple(errors)


def _apply_active_suffix_dispositions(
    rows: tuple[RuntimeLedgerRowV1, ...],
    item: Path,
    ledger_path: str,
    prefix_line_count: int,
    *,
    raw_v2: bool = False,
    allow_orphan: bool = False,
    _inputs: _CurrentEvidenceV1 | None = None,
) -> tuple[
    tuple[RuntimeLedgerRowV1, ...],
    tuple[SuffixDispositionNoticeV1, ...],
    tuple[str, ...],
]:
    errors: list[str] = []
    if not any(row.event.get("invalidationMode") == _INVALID_CURRENT_DISPOSITION_MODE for row in rows):
        return rows, (), ()
    targets: dict[int, tuple[int, Mapping[str, object]]] = {}
    ordinal_positions = {row.raw_line_ordinal: pos for pos, row in enumerate(rows)}
    by_run: dict[str, list[int]] = {}
    for pos, row in enumerate(rows):
        run_id = row.event.get("runId")
        if isinstance(run_id, str):
            by_run.setdefault(run_id.casefold(), []).append(pos)
    run_positions = {key: tuple(value) for key, value in by_run.items()}
    relation_events = tuple(row.event for row in rows)
    for disposition_position, row in enumerate(rows):
        event = row.event
        if event.get("invalidationMode") != _INVALID_CURRENT_DISPOSITION_MODE:
            continue
        disposition_run_id = event.get("runId")
        if not isinstance(disposition_run_id, str) or len(run_positions.get(disposition_run_id.casefold(), ())) != 1:
            fail(
                errors,
                "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-CONFLICT: disposition runId is not unique",
            )
            continue
        disposition_errors: list[str] = []
        _validate_event(dict(event), item, set(), disposition_errors, _inputs=_inputs)
        if disposition_errors:
            errors.extend(
                f"WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-INVALID: {message}"
                for message in disposition_errors
            )
            continue
        target_position = _invalid_current_disposition_target(
            rows,
            item,
            prefix_line_count,
            disposition_position,
            event,
            errors,
            raw_v2=raw_v2,
            ordinal_positions=ordinal_positions,
            run_positions=run_positions,
            relation_events=relation_events,
            allow_orphan=allow_orphan,
            _inputs=_inputs,
        )
        if target_position is None:
            continue
        if target_position in targets:
            fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-CONFLICT: target has more than one disposition")
            continue
        targets[target_position] = (disposition_position, event)
    if errors:
        return rows, (), tuple(errors)
    effective = list(rows)
    notices: list[SuffixDispositionNoticeV1] = []
    for target_position, (disposition_position, disposition_event) in targets.items():
        target = rows[target_position]
        effective[target_position] = replace(
            target,
            epoch="disposed-raw" if raw_v2 else "disposed-suffix",
            authority=_NO_LEDGER_AUTHORITY,
        )
        notices.append(
            SuffixDispositionNoticeV1(
                _INVALID_CURRENT_DISPOSITION_NOTICE,
                ledger_path,
                target.raw_line_ordinal,
                target.raw_line_sha256,
                str(target.event.get("runId")),
                str(disposition_event.get("runId")),
                rows[disposition_position].raw_line_ordinal,
            )
        )
    notices.sort(
        key=lambda notice: (
            notice.ledger_path.encode("utf-8"),
            notice.raw_line_ordinal,
            notice.disposition_line_ordinal,
        )
    )
    return tuple(effective), tuple(notices), ()


def _validate_ledger_h1_partition(
    root: Path, artifacts: LedgerCompatibilityArtifactSetV1,
) -> _LedgerH1PartitionV1 | LedgerValidationContextV1:
    """Authenticate H1 namespace/exclusion metadata, never participant contents."""
    failures: list[str] = []
    diagnostics: list[str] = []

    def reject(failure_id: str, detail: str) -> None:
        failures.append(failure_id)
        diagnostics.append(f"{failure_id}: {detail}")

    def invalid() -> LedgerValidationContextV1:
        return LedgerValidationContextV1(
            artifacts.ledger_manifest_path, (), None,
            LedgerCompatibilityObservationV1(
                "invalid", tuple(dict.fromkeys(failures)), tuple(diagnostics),
            ),
            (), (), object(),
        )

    byte_fields = (
        artifacts.h1_manifest_bytes,
        artifacts.ledger_manifest_bytes,
        artifacts.registry_bytes,
    )
    if (
        any(not isinstance(value, bytes) or not value for value in byte_fields)
        or not isinstance(artifacts.receipt_bytes_by_path, Mapping)
        or not artifacts.receipt_bytes_by_path
        or any(
            not isinstance(path, str)
            or not _safe_repo_relative(path)
            or not isinstance(raw, bytes)
            or not raw
            for path, raw in artifacts.receipt_bytes_by_path.items()
        )
        or not isinstance(artifacts.participant_locations_by_path, Mapping)
    ):
        reject("WI-LEDGER-COMPAT-ACTIVATION-PARTIAL", "candidate artifact set is incomplete or has wrong member types")
        return invalid()

    manifest = _projection_json_object(
        artifacts.ledger_manifest_bytes.rstrip(b"\n"), artifacts.ledger_manifest_path, diagnostics
    )
    manifest_fields = {
        "schemaVersion", "manifestId", "policyDecision", "profiles", "entries",
        "openReviseIdentitySha256", "openReviseOracleSha256",
    }
    receipt_fields = {
        "schemaVersion", "receiptId", "state", "operationGroupId", "policyDecision",
        "ledgerManifestPath", "ledgerManifestSha256", "h1ManifestPath", "h1ManifestSha256",
        "memberOperationIds", "memberRecordSha256", "registryBeforeSha256",
        "registryAfterSha256", "recordedAt",
    }
    if manifest is None or set(manifest) != manifest_fields:
        reject("WI-LEDGER-MIGRATION-MANIFEST-INVALID", "ledger compatibility manifest shape is invalid")
        return invalid()
    profiles = manifest.get("profiles")
    entries = manifest.get("entries")
    if (
        manifest.get("schemaVersion") != 2
        or manifest.get("policyDecision") != _LEDGER_H1_POLICY
        or not isinstance(manifest.get("manifestId"), str)
        or SCRATCH_IDENTIFIER_RE.fullmatch(manifest["manifestId"]) is None
        or profiles != [{"profileId": _LEDGER_H1_PROFILE, "profileVersion": 1}]
        or not isinstance(entries, list)
        or len(entries) != 2
    ):
        reject("WI-LEDGER-MIGRATION-MANIFEST-INVALID", "ledger compatibility manifest identity/profile is invalid")
        return invalid()
    entry_fields = {
        "entryId", "profileId", "profileVersion", "workItem", "ledgerPath",
        "prefixLineCount", "prefixByteLength", "prefixSha256", "projectedViewSha256",
    }
    if any(not isinstance(entry, dict) or set(entry) != entry_fields for entry in entries):
        reject("WI-LEDGER-MIGRATION-MANIFEST-INVALID", "ledger compatibility entry shape is invalid")
        return invalid()
    ledger_paths = [entry["ledgerPath"] for entry in entries]
    if any(not isinstance(path, str) or not _safe_repo_relative(path) for path in ledger_paths):
        reject("WI-LEDGER-MIGRATION-MANIFEST-INVALID", "manifest ledger identities are invalid")
        return invalid()
    sorted_paths = sorted(ledger_paths, key=lambda value: value.encode("utf-8") if isinstance(value, str) else b"")
    if ledger_paths != sorted_paths or len(set(ledger_paths)) != 2:
        reject("WI-LEDGER-COMPAT-MEMBER-ORDER", "manifest entries are not uniquely UTF-8 sorted")
    location_records = artifacts.participant_locations_by_path
    if location_records and set(location_records) != set(ledger_paths):
        reject(
            "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS",
            "participant location keys differ from manifest entries",
        )
    manifest_sha = hashlib.sha256(artifacts.ledger_manifest_bytes).hexdigest()
    h1_sha = hashlib.sha256(artifacts.h1_manifest_bytes).hexdigest()
    if (
        artifacts.h1_manifest_path != _LEDGER_H1_H1_MANIFEST
        or artifacts.ledger_manifest_path
        != f"{_LEDGER_H1_MANIFEST_DIR}/{manifest['manifestId']}.json"
    ):
        reject("WI-LEDGER-MIGRATION-MANIFEST-INVALID", "manifest paths are not canonical")

    lifecycle = load_lifecycle_owner()
    for entry in entries:
        path = entry.get("ledgerPath")
        work_item = entry.get("workItem")
        if (
            not isinstance(path, str)
            or not isinstance(work_item, str)
            or path != f"{work_item}/agent-runs.jsonl"
            or PurePosixPath(work_item).parts[:2] != ("work-items", "active")
            or len(PurePosixPath(work_item).parts) != 3
            or entry.get("profileId") != _LEDGER_H1_PROFILE
            or entry.get("profileVersion") != 1
            or not isinstance(entry.get("entryId"), str)
            or type(entry.get("prefixLineCount")) is not int
            or entry.get("prefixLineCount", 0) < 1
            or type(entry.get("prefixByteLength")) is not int
            or entry.get("prefixByteLength", 0) < 1
            or not isinstance(entry.get("prefixSha256"), str)
            or SHA256_RE.fullmatch(entry["prefixSha256"]) is None
            or not isinstance(entry.get("projectedViewSha256"), str)
            or SHA256_RE.fullmatch(entry["projectedViewSha256"]) is None
        ):
            reject("WI-LEDGER-MIGRATION-MANIFEST-INVALID", "manifest entry identity or seal type is invalid")
            continue
        if not _safe_repo_relative(work_item) or not lifecycle.is_valid_slug(PurePosixPath(work_item).name):
            reject("WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS", f"noncanonical logical participant {path}")
            continue
        location = location_records.get(path)
        if location_records:
            physical_item = getattr(location, "physical_work_item", None)
            physical_path = getattr(location, "physical_ledger_path", None)
            parts = PurePosixPath(physical_item).parts if isinstance(physical_item, str) else ()
            if (
                not isinstance(location, lifecycle.WorkItemLedgerLocationV1)
                or getattr(location, "logical_work_item", None) != work_item
                or getattr(location, "logical_ledger_path", None) != path
                or not isinstance(physical_item, str)
                or not _safe_repo_relative(physical_item)
                or not (
                    len(parts) == 3 and parts[:2] == ("work-items", "active")
                    or len(parts) == 4 and parts[:2] == ("work-items", "archive")
                    and re.fullmatch(r"\d{4}-\d{2}", parts[2]) is not None
                )
                or parts[-1:] != (PurePosixPath(work_item).name,)
                or physical_path != f"{physical_item}/agent-runs.jsonl"
                or location.phase not in {"active", "active-intent", "moved-intent", "settled-archive"}
                or not isinstance(location.ledger_sha256, str)
                or SHA256_RE.fullmatch(location.ledger_sha256) is None
                or location.operation_id is not None and (
                    not isinstance(location.operation_id, str) or not location.operation_id
                )
                or location.provenance_path is not None and (
                    not isinstance(location.provenance_path, str)
                    or not _safe_repo_relative(location.provenance_path)
                )
                or location.provenance_sha256 is not None and (
                    not isinstance(location.provenance_sha256, str)
                    or SHA256_RE.fullmatch(location.provenance_sha256) is None
                )
            ):
                reject("WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS", f"participant identity hint differs for {path}")

    if any(
        not isinstance(manifest.get(field), str)
        or SHA256_RE.fullmatch(manifest[field]) is None
        for field in ("openReviseIdentitySha256", "openReviseOracleSha256")
    ):
        reject("WI-LEDGER-MIGRATION-MANIFEST-INVALID", "manifest oracle digest types are invalid")
    if failures:
        return invalid()

    registry_lines = artifacts.registry_bytes.splitlines(keepends=True)
    parsed_registry: list[dict[str, object] | None] = []
    for ordinal, line in enumerate(registry_lines, start=1):
        if not line.endswith(b"\n"):
            reject("WI-LEDGER-COMPAT-ACTIVATION-PARTIAL", "registry has a nonterminated line")
            parsed_registry.append(None)
            continue
        parsed_registry.append(
            _projection_json_object(line[:-1], f"candidate registry:{ordinal}", diagnostics)
        )
    receipts: dict[str, dict[str, object]] = {}
    for receipt_path, receipt_bytes in artifacts.receipt_bytes_by_path.items():
        receipt = _projection_json_object(
            receipt_bytes.rstrip(b"\n"), receipt_path, diagnostics
        )
        if receipt is None or set(receipt) != receipt_fields:
            reject("WI-LEDGER-COMPAT-RECEIPT-INVALID", f"receipt {receipt_path} shape is invalid")
            continue
        receipts[receipt_path] = receipt

    sealed_positions = [
        position
        for position, record in enumerate(parsed_registry)
        if isinstance(record, dict)
        and (
            record.get("profileId") == _LEDGER_H1_PROFILE
            or record.get("policyDecision") == _LEDGER_H1_POLICY
        )
    ]
    groups: list[tuple[int, list[dict[str, object]], list[bytes]]] = []
    cursor = 0
    while cursor < len(sealed_positions):
        start = sealed_positions[cursor]
        first = parsed_registry[start]
        group_id = first.get("operationGroupId") if isinstance(first, dict) else None
        positions: list[int] = []
        while (
            cursor < len(sealed_positions)
            and sealed_positions[cursor] == start + len(positions)
            and isinstance(parsed_registry[sealed_positions[cursor]], dict)
            and parsed_registry[sealed_positions[cursor]].get("operationGroupId") == group_id
        ):
            positions.append(sealed_positions[cursor])
            cursor += 1
        records = [parsed_registry[position] for position in positions]
        groups.append(
            (
                start,
                [record for record in records if isinstance(record, dict)],
                [registry_lines[position] for position in positions],
            )
        )
    if len(groups) not in {1, 2}:
        reject("WI-LEDGER-COMPAT-ACTIVATION-PARTIAL", "sealed-prefix registry history must contain apply and optional revoke")

    expected_receipt_paths: set[str] = set()
    apply_records: list[dict[str, object]] = []
    apply_lines: list[bytes] = []
    final_state = "invalid"
    for group_index, (start, records, lines) in enumerate(groups):
        state = "apply" if group_index == 0 else "revoke"
        if len(records) != 2 or len(lines) != 2:
            reject("WI-LEDGER-COMPAT-ACTIVATION-PARTIAL", f"{state} group is not one contiguous two-member group")
            continue
        expected_group = "g-" + _ledger_h1_digest(
            "orchestrarium:ledger-h1:registry-group:v1",
            [state, _LEDGER_H1_POLICY, manifest_sha, h1_sha, [entry["entryId"] for entry in entries]],
        )
        before = b"".join(registry_lines[:start])
        after = b"".join(registry_lines[: start + 2])
        member_ids: list[str] = []
        member_hashes = [hashlib.sha256(line).hexdigest() for line in lines]
        base_fields = {
            "schemaVersion", "operationId", "operationGroupId", "groupMemberIndex",
            "groupMemberCount", "state", "profileId", "profileVersion", "policyDecision",
            "manifestId", "manifestSha256", "manifestEntryId", "h1ManifestPath",
            "h1ManifestSha256", "workItem", "ledgerPath", "prefixLineCount",
            "prefixByteLength", "prefixSha256", "projectedViewSha256", "recordedAt",
        }
        fields = base_fields | (
            {"revokeOfOperationId", "revokeOfOperationGroupId", "revokeOfRecordSha256"}
            if state == "revoke"
            else set()
        )
        recorded_at = records[0].get("recordedAt")
        for index, (record, entry) in enumerate(zip(records, entries), start=1):
            expected_operation = "m:" + _ledger_h1_digest(
                "orchestrarium:ledger-h1:activation-member:v1",
                [expected_group, index, entry["entryId"]],
            )
            member_ids.append(expected_operation)
            exact = {
                "schemaVersion": 2,
                "operationId": expected_operation,
                "operationGroupId": expected_group,
                "groupMemberIndex": index,
                "groupMemberCount": 2,
                "state": state,
                "profileId": _LEDGER_H1_PROFILE,
                "profileVersion": 1,
                "policyDecision": _LEDGER_H1_POLICY,
                "manifestId": manifest["manifestId"],
                "manifestSha256": manifest_sha,
                "manifestEntryId": entry["entryId"],
                "h1ManifestPath": artifacts.h1_manifest_path,
                "h1ManifestSha256": h1_sha,
                "workItem": entry["workItem"],
                "ledgerPath": entry["ledgerPath"],
                "prefixLineCount": entry["prefixLineCount"],
                "prefixByteLength": entry["prefixByteLength"],
                "prefixSha256": entry["prefixSha256"],
                "projectedViewSha256": entry["projectedViewSha256"],
                "recordedAt": recorded_at,
            }
            if state == "revoke" and index <= len(apply_records):
                exact.update(
                    {
                        "revokeOfOperationId": apply_records[index - 1]["operationId"],
                        "revokeOfOperationGroupId": apply_records[index - 1]["operationGroupId"],
                        "revokeOfRecordSha256": hashlib.sha256(apply_lines[index - 1]).hexdigest(),
                    }
                )
            if set(record) != fields or record != exact:
                reject("WI-LEDGER-COMPAT-MEMBER-ORDER", f"registry {state} member {index} binding differs")
        if (
            not isinstance(recorded_at, str)
            or _STRICT_UTC_RE.fullmatch(recorded_at) is None
            or [record.get("groupMemberIndex") for record in records] != [1, 2]
        ):
            reject("WI-LEDGER-COMPAT-MEMBER-ORDER", f"registry {state} group order or timestamp differs")
        receipt_id = "r-" + _ledger_h1_digest(
            "orchestrarium:ledger-h1:receipt-id:v1",
            [state, expected_group, hashlib.sha256(before).hexdigest(), hashlib.sha256(after).hexdigest()],
        )
        receipt_path = f"{_LEDGER_H1_RECEIPT_DIR}/{receipt_id}.json"
        expected_receipt_paths.add(receipt_path)
        expected_receipt = {
            "schemaVersion": 2,
            "receiptId": receipt_id,
            "state": state,
            "operationGroupId": expected_group,
            "policyDecision": _LEDGER_H1_POLICY,
            "ledgerManifestPath": artifacts.ledger_manifest_path,
            "ledgerManifestSha256": manifest_sha,
            "h1ManifestPath": artifacts.h1_manifest_path,
            "h1ManifestSha256": h1_sha,
            "memberOperationIds": member_ids,
            "memberRecordSha256": member_hashes,
            "registryBeforeSha256": hashlib.sha256(before).hexdigest(),
            "registryAfterSha256": hashlib.sha256(after).hexdigest(),
            "recordedAt": recorded_at,
        }
        if receipts.get(receipt_path) != expected_receipt:
            reject("WI-LEDGER-COMPAT-RECEIPT-INVALID", f"{state} receipt is missing or differs")
        if state == "apply":
            apply_records = records
            apply_lines = lines
            final_state = "active"
        elif apply_records:
            final_state = "revoked"

    if set(artifacts.receipt_bytes_by_path) != expected_receipt_paths:
        reject("WI-LEDGER-COMPAT-RECEIPT-INVALID", "candidate receipt paths differ from registry-derived paths")

    if failures:
        return invalid()

    h1_projection_partition = (
        artifacts.ledger_manifest_path,
        manifest_sha,
        _LEDGER_H1_REGISTRY,
        hashlib.sha256(artifacts.registry_bytes).hexdigest(),
        tuple(
            (start + offset + 1, hashlib.sha256(line).hexdigest())
            for start, _records, lines in groups
            for offset, line in enumerate(lines)
        ),
    )

    return _LedgerH1PartitionV1(
        tuple(MappingProxyType(dict(entry)) for entry in entries),
        manifest["openReviseIdentitySha256"], manifest["openReviseOracleSha256"],
        MappingProxyType(dict(location_records)), final_state, h1_projection_partition,
    )



def _ledger_h1_candidate_group(
    root: Path, artifacts: LedgerCompatibilityArtifactSetV1,
    historical_pass_custody_blobs_by_item: Mapping[Path, Mapping[str, bytes]] | None = None,
    *, ledger_acquisition_complete_by_path: dict[str, list[bool]] | None = None, ledger_resource_budget=None,
    transition_resource_budget=None,
) -> Mapping[str, LedgerValidationContextV1]:
    failures: list[str] = []
    diagnostics: list[str] = []

    def reject(failure_id: str, detail: str) -> None:
        failures.append(failure_id)
        diagnostics.append(f"{failure_id}: {detail}")

    if (
        not isinstance(artifacts.ledger_bytes_by_path, Mapping)
        or not artifacts.ledger_bytes_by_path
        or any(
            not isinstance(path, str) or not _safe_repo_relative(path)
            or not isinstance(raw, bytes)
            for path, raw in artifacts.ledger_bytes_by_path.items()
        )
    ):
        reject("WI-LEDGER-COMPAT-ACTIVATION-PARTIAL", "candidate ledger members are incomplete or mistyped")
        return _ledger_h1_invalid_contexts(root, artifacts, failures, diagnostics, ledger_resource_budget=ledger_resource_budget)
    total_bytes = sum(len(raw) for raw in artifacts.ledger_bytes_by_path.values() if isinstance(raw, bytes))
    total_lines = sum(raw.count(b"\n") + int(bool(raw) and not raw.endswith(b"\n"))
                      for raw in artifacts.ledger_bytes_by_path.values() if isinstance(raw, bytes))
    budget = (_ledger_resource_budget(ledger_resource_budget) if ledger_resource_budget is not None else
              LedgerResourceBudgetV1(max(1, total_lines), max(1, total_bytes)))
    if total_bytes > budget.max_ledger_bytes or total_lines > budget.max_events:
        message = "WI-LEDGER-RESOURCE-INCOMPLETE: complete H1 participant demand exceeds allowance"
        return _ledger_h1_invalid_contexts(root, artifacts, ["WI-LEDGER-RESOURCE-INCOMPLETE"], [message], ledger_resource_budget=budget)
    partition = _validate_ledger_h1_partition(root, artifacts)
    if isinstance(partition, LedgerValidationContextV1):
        return _ledger_h1_invalid_contexts(
            root, artifacts, partition.observation.failure_ids, partition.observation.diagnostics, ledger_resource_budget=ledger_resource_budget
        )
    entries = partition.entries
    ledger_paths = [entry["ledgerPath"] for entry in entries]
    supplied_historical_wires = artifacts.historical_wire_bytes_by_path
    if not isinstance(supplied_historical_wires, Mapping):
        reject(
            "WI-LEDGER-COMPAT-ACTIVATION-PARTIAL",
            "historical wire members are not a mapping",
        )
        return _ledger_h1_invalid_contexts(
            root, artifacts, failures, diagnostics, ledger_resource_budget=budget
        )
    try:
        historical_wire_bytes_by_path = dict(supplied_historical_wires)
    except (RuntimeError, TypeError, ValueError):
        reject(
            "WI-LEDGER-COMPAT-ACTIVATION-PARTIAL",
            "historical wire membership could not be snapshotted",
        )
        return _ledger_h1_invalid_contexts(
            root, artifacts, failures, diagnostics, ledger_resource_budget=budget
        )
    if any(
        not isinstance(path, str) or not _safe_repo_relative(path)
        or not isinstance(raw, bytes) or not raw
        for path, raw in historical_wire_bytes_by_path.items()
    ):
        reject(
            "WI-LEDGER-COMPAT-ACTIVATION-PARTIAL",
            "historical wire members are unsafe, empty, or mistyped",
        )
        return _ledger_h1_invalid_contexts(
            root, artifacts, failures, diagnostics, ledger_resource_budget=budget
        )
    if historical_wire_bytes_by_path and set(historical_wire_bytes_by_path) != set(ledger_paths):
        reject(
            "WI-LEDGER-COMPAT-ACTIVATION-PARTIAL",
            "historical wire keys differ from the complete manifest participant group",
        )
        return _ledger_h1_invalid_contexts(
            root, artifacts, failures, diagnostics, ledger_resource_budget=budget
        )
    if ledger_resource_budget is None:
        budget = LedgerResourceBudgetV1(max(1, total_lines),
            max(1, total_bytes + sum(len(raw) for raw in historical_wire_bytes_by_path.values())))
    if historical_wire_bytes_by_path and (
        total_bytes + sum(len(raw) for raw in historical_wire_bytes_by_path.values())
        > budget.max_ledger_bytes
    ):
        message = "WI-LEDGER-RESOURCE-INCOMPLETE: complete H1 input demand exceeds allowance"
        return _ledger_h1_invalid_contexts(
            root, artifacts, ["WI-LEDGER-RESOURCE-INCOMPLETE"], [message],
            ledger_resource_budget=budget,
        )
    ledger_resource_budget = budget
    if set(artifacts.ledger_bytes_by_path) != set(ledger_paths):
        reject("WI-LEDGER-COMPAT-ACTIVATION-PARTIAL", "candidate ledger keys differ from manifest entries")
    location_records = artifacts.participant_locations_by_path
    final_state = partition.activation_state
    h1_projection_partition = partition.h1_projection_partition

    entry_rows: dict[str, tuple[RuntimeLedgerRowV1, ...]] = {}
    views: dict[str, LedgerCompatibilityViewV1] = {}
    revise_identities: list[str] = []
    open_launch_ids: set[str] = set()
    physical_items_by_path: dict[str, Path] = {}
    custody_by_path: dict[str, Mapping[tuple[int, str, str, str], str]] = {}
    current_by_path: dict[str, _CurrentLedgerEvaluationV1] = {}
    inputs_by_path: dict[str, _CurrentEvidenceV1] = {}
    for entry in entries:
        path = entry["ledgerPath"]
        work_item = entry["workItem"]
        raw = artifacts.ledger_bytes_by_path.get(path)
        if not isinstance(raw, bytes):
            continue
        boundary = entry["prefixByteLength"]
        prefix = raw[:boundary]
        if (
            len(prefix) != boundary
            or not prefix.endswith(b"\n")
            or len(prefix.splitlines(keepends=True)) != entry["prefixLineCount"]
            or hashlib.sha256(prefix).hexdigest() != entry["prefixSha256"]
        ):
            reject("WI-LEDGER-MIGRATION-LEDGER-DRIFT", f"sealed prefix differs for {path}")
            continue
        physical_work_item = work_item
        physical_ledger_path = path
        if location_records:
            supplied_location = location_records.get(path)
            lifecycle = load_lifecycle_owner()
            try:
                fresh_location = lifecycle.resolve_work_item_ledger_location(
                    root.path if isinstance(root, _CapturedHistoryPath) else root,
                    logical_work_item=work_item,
                    logical_ledger_path=path,
                    input_role="repository-root",
                    **({"acquired_input": root} if isinstance(root, _CapturedHistoryPath) else {}), ledger_resource_budget=ledger_resource_budget
                , transition_resource_budget=transition_resource_budget)
            except lifecycle.LifecycleError as exc:
                reject(
                    "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS",
                    f"participant location cannot be re-resolved for {path}: {exc.failure_id}",
                )
                continue
            if supplied_location != fresh_location:
                reject(
                    "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS",
                    f"participant location metadata differs for {path}",
                )
                continue
            physical_work_item = getattr(fresh_location, "physical_work_item", None)
            physical_ledger_path = getattr(fresh_location, "physical_ledger_path", None)
            if (
                getattr(fresh_location, "logical_work_item", None) != work_item
                or getattr(fresh_location, "logical_ledger_path", None) != path
                or not isinstance(physical_work_item, str)
                or not _safe_repo_relative(physical_work_item)
                or not isinstance(physical_ledger_path, str)
                or not _safe_repo_relative(physical_ledger_path)
                or physical_ledger_path
                != f"{physical_work_item}/agent-runs.jsonl"
                or PurePosixPath(physical_work_item).name
                != PurePosixPath(work_item).name
            ):
                reject(
                    "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS",
                    f"participant logical and physical identities differ for {path}",
                )
                continue
        item = root.joinpath(*PurePosixPath(physical_work_item).parts)
        physical_ledger = root.joinpath(*PurePosixPath(physical_ledger_path).parts)
        identity_errors: list[str] = []
        identity = _projection_target_identity(
            item,
            physical_ledger,
            identity_errors,
            require_ledger=bool(location_records),
        )
        if identity is None or identity[1] != physical_work_item:
            reject("WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS", f"unsafe manifest target {work_item}")
            diagnostics.extend(identity_errors)
            continue
        physical_items_by_path[path] = item
        captured_custody: list[Mapping[tuple[int, str, str, str], str]] = []
        custody_diagnostics: list[str] = []
        inputs_by_path[path] = _CurrentEvidenceV1()
        inputs_by_path[path].adopt_selection(artifacts._selected_inputs)
        rows = _ledger_h1_runtime_rows(
            path, raw, entry["prefixLineCount"], item, custody_diagnostics,
            historical_pass_custody_blobs=(historical_pass_custody_blobs_by_item or {}).get(item),
            historical_pass_custody_out=captured_custody,
            ledger_acquisition_complete_out=(
                ledger_acquisition_complete_by_path.setdefault(path, [])
                if ledger_acquisition_complete_by_path is not None else None
            ), ledger_resource_budget=ledger_resource_budget, _inputs=inputs_by_path[path]
        )
        diagnostics.extend(custody_diagnostics)
        failures.extend(message.split(":", 1)[0] for message in custody_diagnostics)
        if not rows:
            continue
        custody_by_path[path] = captured_custody[0] if captured_custody else MappingProxyType({})
        if historical_wire_bytes_by_path:
            historical = _ledger_h1_historical_wire(
                entry, rows, historical_wire_bytes_by_path[path]
            )
            if historical is None:
                reject(
                    "WI-LEDGER-MIGRATION-REPLACEMENT-MISMATCH",
                    f"historical wire differs from the selected original prefix for {path}",
                )
                continue
            wire, open_revises, open_launches = historical
        else:
            wire, open_revises, open_launches = _ledger_h1_view_wire(entry, rows)
        projected_digest = _ledger_h1_digest(
            "orchestrarium:ledger-h1:projected-view:v1", wire
        )
        if projected_digest != entry["projectedViewSha256"]:
            reject("WI-LEDGER-MIGRATION-REPLACEMENT-MISMATCH", f"projected view differs for {path}")
            continue
        entry_rows[path] = rows
        views[path] = LedgerCompatibilityViewV1(
            MappingProxyType(wire), projected_digest, MappingProxyType(wire["reduction"])
        )
        logical_work_item = item.name
        revise_rows = [
            row
            for row in rows
            if row.event.get("runId") in open_revises
        ]
        if any(row.event.get("workItem") != logical_work_item for row in revise_rows):
            reject(
                "WI-LEDGER-MIGRATION-REPLACEMENT-MISMATCH",
                f"open-REVISE logical work-item identity differs for {path}",
            )
            continue
        revise_identities.extend(
            f"{logical_work_item}\0{run_id}" for run_id in open_revises
        )
        open_launch_ids.update(open_launches)

    revise_identities.sort(key=lambda value: value.encode("utf-8"))
    identity_payload = "\n".join(revise_identities).encode("utf-8")
    oracle = {
        "schemaVersion": 1,
        "ledgerPrefixes": [
            {"ledgerPath": entry["ledgerPath"], "prefixSha256": entry["prefixSha256"]}
            for entry in entries
        ],
        "openReviseIdentities": revise_identities,
    }
    if (
        hashlib.sha256(identity_payload).hexdigest() != partition.open_revise_identity_sha256
        or _ledger_h1_digest(
            "orchestrarium:ledger-h1:open-revise-oracle:v1", oracle
        ) != partition.open_revise_oracle_sha256
    ):
        reject("WI-LEDGER-MIGRATION-REPLACEMENT-MISMATCH", "group open-REVISE oracle differs")

    if failures or set(entry_rows) != set(ledger_paths) or set(views) != set(ledger_paths):
        if not failures:
            reject("WI-LEDGER-COMPAT-ACTIVATION-PARTIAL", "not every manifest ledger projected")
        return _ledger_h1_invalid_contexts(root, artifacts, failures, diagnostics, ledger_resource_budget=ledger_resource_budget)

    disposition_notices_by_path: dict[
        str, tuple[SuffixDispositionNoticeV1, ...]
    ] = {}
    history_by_path: dict[str, tuple[HistoricalLedgerHoldV1, ...]] = {}
    if final_state == "active":
        for entry in entries:
            path = entry["ledgerPath"]
            item = physical_items_by_path.get(
                path,
                root.joinpath(*PurePosixPath(entry["workItem"]).parts),
            )
            # Suffix disposition rows must also be exactly bound before history qualification.
            base_rows = dict(entry_rows)
            base_rows[path] = entry_rows[path]
            base_token = _LedgerInvocationTokenV1(MappingProxyType(base_rows), h1_projection_partition)
            base_context = LedgerValidationContextV1(path, entry_rows[path], views[path],
                LedgerCompatibilityObservationV1("active", (), ()), tuple(revise_identities),
                tuple(sorted(open_launch_ids, key=lambda value: value.encode("utf-8"))), base_token,
                custody_by_path.get(path, MappingProxyType({})))
            current = _CurrentLedgerEvaluationV1(item, path, artifacts.ledger_bytes_by_path[path],
                entry_rows[path], custody_by_path.get(path),
                (historical_pass_custody_blobs_by_item or {}).get(item),
                inputs=inputs_by_path[path], prefix_lines=entry["prefixLineCount"], raw_v2=False,
                context=base_context, native_rows=entry_rows[path])
            result = current.complete()
            current_by_path[path] = current
            entry_rows[path] = result.context.rows
            history_by_path[path] = result.context.history_custody
            disposition_notices_by_path[path] = result.context.observation.disposition_notices

    if final_state == "revoked":
        token = _LedgerInvocationTokenV1(
            MappingProxyType({}), h1_projection_partition
        )
        revoked_rows: dict[str, tuple[RuntimeLedgerRowV1, ...]] = {}
        for path in ledger_paths:
            raw_rows = tuple(replace(row, epoch="raw", authority=_NO_LEDGER_AUTHORITY)
                             for row in entry_rows[path])
            current = _CurrentLedgerEvaluationV1(physical_items_by_path[path], path,
                artifacts.ledger_bytes_by_path[path], raw_rows, custody_by_path.get(path),
                (historical_pass_custody_blobs_by_item or {}).get(physical_items_by_path[path]),
                inputs=inputs_by_path[path], native_rows=entry_rows[path])
            result = current.complete()
            current_by_path[path] = current
            revoked_rows[path], history_by_path[path] = result.context.rows, result.context.history_custody
        token = _LedgerInvocationTokenV1(MappingProxyType(dict(revoked_rows)), h1_projection_partition)
        contexts = {
            path: LedgerValidationContextV1(
                path,
                revoked_rows[path],
                None,
                LedgerCompatibilityObservationV1("revoked", (), current_by_path[path].result.diagnostics),
                (),
                (),
                token,
                custody_by_path.get(path, MappingProxyType({})),
                _unresolved_history(history_by_path.get(path, ())), history_by_path.get(path, ()),
                current_by_path[path],
            )
            for path in ledger_paths
        }
        for path, context in contexts.items():
            current_by_path[path].issue_group(context)
        return MappingProxyType(contexts)

    token = _LedgerInvocationTokenV1(
        MappingProxyType(dict(entry_rows)), h1_projection_partition
    )
    open_launch_tuple = tuple(sorted(open_launch_ids, key=lambda value: value.encode("utf-8")))
    contexts = {
        path: LedgerValidationContextV1(
            path,
            entry_rows[path],
            views[path],
            LedgerCompatibilityObservationV1(
                "active", (), current_by_path[path].result.diagnostics, disposition_notices_by_path.get(path, ())
            ),
            tuple(revise_identities),
            open_launch_tuple,
            token,
            custody_by_path.get(path, MappingProxyType({})),
            _unresolved_history(history_by_path.get(path, ())), history_by_path.get(path, ()),
            current_by_path[path],
        )
        for path in ledger_paths
    }
    for path, context in contexts.items():
        current_by_path[path].issue_group(context)
    return MappingProxyType(contexts)


def _ledger_h1_acquisition_failure_context(
    error: _LedgerH1AcquisitionError,
) -> LedgerValidationContextV1:
    diagnostic = (
        f"{error.failure_id}: H1 participant location failed for "
        f"{error.logical_ledger_path}"
    )
    return LedgerValidationContextV1(
        error.logical_ledger_path,
        (),
        None,
        LedgerCompatibilityObservationV1(
            "invalid", (error.failure_id,), (diagnostic,)
        ),
        (),
        (),
        object(),
    )


def _load_live_ledger_h1_metadata(
    root: Path, ledger_resource_budget=None,
*, transition_resource_budget=None) -> LedgerCompatibilityArtifactSetV1 | None:
    """Acquire the exact H1 artifact namespace and metadata, not member leaves."""

    location = _resolve_ledger_h1_artifact_set_location(root, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
    if location is None:
        return None
    current_inputs = _CurrentEvidenceV1()
    physical_base = root.joinpath(*PurePosixPath(location.physical_base).parts)
    participants = (
        physical_base / Path(_LEDGER_H1_H1_MANIFEST).name,
        physical_base / Path(_LEDGER_H1_MANIFEST_DIR).name,
        physical_base / Path(_LEDGER_H1_REGISTRY).name,
        physical_base / Path(_LEDGER_H1_RECEIPT_DIR).name,
    )
    h1_path, manifest_dir, registry_path, receipt_dir = participants
    if (
        not h1_path.is_file()
        or not manifest_dir.is_dir()
        or not registry_path.is_file()
        or not receipt_dir.is_dir()
        or any(_is_link_or_reparse(path) for path in participants)
    ):
        return None
    try:
        registry_bytes = current_inputs.read_selection(registry_path)
        registry_lines = registry_bytes.splitlines(keepends=True)
        acquisition_errors: list[str] = []
        parsed = [
            _projection_json_object(
                line[:-1], f"{registry_path}:{ordinal}", acquisition_errors
            )
            if line.endswith(b"\n")
            else None
            for ordinal, line in enumerate(registry_lines, start=1)
        ]
        sealed_positions = [
            position
            for position, record in enumerate(parsed)
            if isinstance(record, dict)
            and (
                record.get("profileId") == _LEDGER_H1_PROFILE
                or record.get("policyDecision") == _LEDGER_H1_POLICY
            )
        ]
        if len(sealed_positions) not in {2, 4}:
            return None
        groups: list[tuple[int, list[dict[str, object]]]] = []
        cursor = 0
        while cursor < len(sealed_positions):
            start = sealed_positions[cursor]
            first = parsed[start]
            group_id = first.get("operationGroupId") if isinstance(first, dict) else None
            positions: list[int] = []
            while (
                cursor < len(sealed_positions)
                and sealed_positions[cursor] == start + len(positions)
                and isinstance(parsed[sealed_positions[cursor]], dict)
                and parsed[sealed_positions[cursor]].get("operationGroupId") == group_id
            ):
                positions.append(sealed_positions[cursor])
                cursor += 1
            records = [parsed[position] for position in positions]
            if len(records) != 2 or not all(isinstance(record, dict) for record in records):
                return None
            groups.append((start, records))
        manifest_ids = {
            record.get("manifestId")
            for _start, records in groups
            for record in records
        }
        if len(manifest_ids) != 1:
            return None
        manifest_id = next(iter(manifest_ids))
        if not isinstance(manifest_id, str) or SCRATCH_IDENTIFIER_RE.fullmatch(manifest_id) is None:
            return None
        manifest_relative = f"{_LEDGER_H1_MANIFEST_DIR}/{manifest_id}.json"
        h1_relative = _LEDGER_H1_H1_MANIFEST
        receipt_bytes_by_path: dict[str, bytes] = {}
        for start, records in groups:
            state = records[0].get("state")
            group_id = records[0].get("operationGroupId")
            if state not in {"apply", "revoke"} or not isinstance(group_id, str):
                return None
            before_sha = hashlib.sha256(b"".join(registry_lines[:start])).hexdigest()
            after_sha = hashlib.sha256(b"".join(registry_lines[: start + 2])).hexdigest()
            receipt_id = "r-" + _ledger_h1_digest(
                "orchestrarium:ledger-h1:receipt-id:v1",
                [state, group_id, before_sha, after_sha],
            )
            receipt_relative = f"{_LEDGER_H1_RECEIPT_DIR}/{receipt_id}.json"
            receipt_path = receipt_dir / f"{receipt_id}.json"
            if (
                receipt_path.parent != receipt_dir
                or not receipt_path.is_file()
                or _is_link_or_reparse(receipt_path)
            ):
                return None
            receipt_bytes_by_path[receipt_relative] = current_inputs.read_selection(receipt_path)
        manifest_path = manifest_dir / f"{manifest_id}.json"
        if (
            manifest_path.parent != manifest_dir
            or not manifest_path.is_file()
            or _is_link_or_reparse(manifest_path)
        ):
            return None
        manifest_bytes = current_inputs.read_selection(manifest_path)
        manifest = _projection_json_object(
            manifest_bytes.rstrip(b"\n"), manifest_path, acquisition_errors
        )
        if not isinstance(manifest, dict) or not isinstance(
            manifest.get("entries"), list
        ):
            return None
        return LedgerCompatibilityArtifactSetV1(
            MappingProxyType({}), h1_relative, current_inputs.read_selection(h1_path),
            manifest_relative, manifest_bytes, registry_bytes,
            MappingProxyType(receipt_bytes_by_path), MappingProxyType({}),
            tuple(current_inputs.selection_inputs),
        )
    except OSError:
        return None


def _load_live_ledger_h1_artifacts(
    root: Path,
    *,
    selected_ledger_path: Path | None = None,
    selected_ledger_bytes: bytes | None = None,
    metadata_artifacts: LedgerCompatibilityArtifactSetV1 | None = None, ledger_resource_budget=None,
transition_resource_budget=None) -> LedgerCompatibilityArtifactSetV1 | None:
    """Acquire participant contents only for selected/full-group validation."""
    metadata = metadata_artifacts or _load_live_ledger_h1_metadata(root, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
    if metadata is None:
        return None
    current_inputs = _CurrentEvidenceV1()
    current_inputs.adopt_selection(metadata._selected_inputs)
    try:
        manifest = _projection_json_object(
            metadata.ledger_manifest_bytes.rstrip(b"\n"), metadata.ledger_manifest_path, [],
        )
        if not isinstance(manifest, dict) or not isinstance(manifest.get("entries"), list):
            return None
        budget = _ledger_resource_budget(ledger_resource_budget) if ledger_resource_budget is not None else None
        charged_bytes = charged_events = 0
        ledger_bytes_by_path: dict[str, bytes] = {}
        participant_locations_by_path: dict[str, object] = {}
        lifecycle = load_lifecycle_owner()
        for entry in manifest["entries"]:
            ledger_relative = (
                entry.get("ledgerPath") if isinstance(entry, dict) else None
            )
            logical_work_item = (
                entry.get("workItem") if isinstance(entry, dict) else None
            )
            if (
                not isinstance(ledger_relative, str)
                or not _safe_repo_relative(ledger_relative)
                or not isinstance(logical_work_item, str)
                or not _safe_repo_relative(logical_work_item)
            ):
                return None
            try:
                location = lifecycle.resolve_work_item_ledger_location(
                    root.path if isinstance(root, _CapturedHistoryPath) else root,
                    logical_work_item=logical_work_item,
                    logical_ledger_path=ledger_relative,
                    input_role="repository-root",
                    **({"acquired_input": root} if isinstance(root, _CapturedHistoryPath) else {}), ledger_resource_budget=ledger_resource_budget
                , transition_resource_budget=transition_resource_budget)
            except lifecycle.LifecycleError as exc:
                raise _LedgerH1AcquisitionError(
                    exc.failure_id, ledger_relative
                ) from exc
            physical_ledger_path = getattr(location, "physical_ledger_path", None)
            if not isinstance(physical_ledger_path, str) or not _safe_repo_relative(
                physical_ledger_path
            ):
                return None
            ledger_path = root.joinpath(*PurePosixPath(physical_ledger_path).parts)
            if not ledger_path.is_file() or _is_link_or_reparse(ledger_path):
                return None
            member_budget = None
            if budget is not None:
                remaining = budget.max_ledger_bytes - charged_bytes
                if remaining <= 0:
                    raise ValueError("WI-LEDGER-RESOURCE-INCOMPLETE: participant byte allowance exhausted")
                member_budget = LedgerResourceBudgetV1(budget.max_events, remaining)
            supplied = (selected_ledger_bytes if selected_ledger_bytes is not None
                        and selected_ledger_path is not None
                        and ledger_path.absolute() == selected_ledger_path.absolute() else None)
            raw, snapshot = _read_ledger_image(ledger_path, member_budget, source_bytes=supplied)
            if supplied is None or isinstance(ledger_path, _CapturedHistoryPath):
                current_inputs.bind_selection(ledger_path, raw, snapshot=snapshot)
            charged_bytes += len(raw)
            charged_events += raw.count(b"\n") + int(bool(raw) and not raw.endswith(b"\n"))
            if budget is not None and charged_events > budget.max_events:
                raise ValueError("WI-LEDGER-RESOURCE-INCOMPLETE: participant physical line allowance exhausted")
            ledger_bytes_by_path[ledger_relative] = raw
            participant_locations_by_path[ledger_relative] = location
        return replace(
            metadata,
            ledger_bytes_by_path=MappingProxyType(ledger_bytes_by_path),
            participant_locations_by_path=MappingProxyType(participant_locations_by_path),
            _selected_inputs=tuple(current_inputs.selection_inputs),
        )
    except ValueError as exc:
        raise _LedgerH1AcquisitionError("WI-LEDGER-RESOURCE-INCOMPLETE", str(exc)) from exc
    except OSError:
        return None


def _load_effective_ledger_group(
    root: Path,
    *,
    compatibility_artifacts: LedgerCompatibilityArtifactSetV1 | None = None,
    historical_pass_custody_blobs_by_item: Mapping[Path, Mapping[str, bytes]] | None = None,
    ledger_acquisition_complete_by_path: dict[str, list[bool]] | None = None, ledger_resource_budget=None,
    transition_resource_budget=None,
) -> Mapping[str, LedgerValidationContextV1]:
    """Load and validate one receipt-bound two-ledger group without caching."""

    if compatibility_artifacts is None:
        try:
            compatibility_artifacts = _load_live_ledger_h1_artifacts(root, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
        except _LedgerH1AcquisitionError as exc:
            context = _ledger_h1_acquisition_failure_context(exc)
            return MappingProxyType({exc.logical_ledger_path: context})
        if compatibility_artifacts is None:
            return MappingProxyType({})
    return _ledger_h1_candidate_group(
        root if isinstance(root, _CapturedHistoryPath) else Path(root), compatibility_artifacts, historical_pass_custody_blobs_by_item,
        ledger_acquisition_complete_by_path=ledger_acquisition_complete_by_path, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget
    )


def _ledger_h1_selection_failure(
    selected_ledger_path: str,
    diagnostic: str,
) -> LedgerValidationContextV1:
    return LedgerValidationContextV1(
        selected_ledger_path,
        (),
        None,
        LedgerCompatibilityObservationV1(
            "invalid",
            ("WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS",),
            (diagnostic,),
        ),
        (),
        (),
        object(),
    )


def _classify_ledger_h1_selection(
    item_relative: str,
    selected_ledger_path: str,
    partition: _LedgerH1PartitionV1,
) -> tuple[str, LedgerValidationContextV1 | None]:
    """Prove stable-ID disjointness; potential members need full resolution."""
    lifecycle = load_lifecycle_owner()
    if (
        not isinstance(item_relative, str) or not _safe_repo_relative(item_relative)
        or not lifecycle.is_valid_slug(PurePosixPath(item_relative).name)
        or selected_ledger_path != f"{item_relative}/agent-runs.jsonl"
    ):
        return "invalid", _ledger_h1_selection_failure(
            selected_ledger_path,
            "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: selected item and ledger identities are invalid",
        )
    selected_id = os.path.normcase(PurePosixPath(item_relative).name)
    if any(
        selected_id == os.path.normcase(PurePosixPath(entry["workItem"]).name)
        for entry in partition.entries
    ):
        return "potential-member", None
    return "ordinary-nonmember", None


def _resolve_ledger_h1_selected(
    root: Path,
    item: Path,
    selected_ledger_path: str,
    *,
    compatibility_artifacts: LedgerCompatibilityArtifactSetV1 | None = None,
    historical_pass_custody_blobs: Mapping[str, bytes] | None = None,
    selected_ledger_bytes: bytes | None = None,
    _selected_native_input=None,
    selected_ledger_absent: bool = False,
    ledger_acquisition_complete_out: list[bool] | None = None,
    required_ledger_acquisition_by_path: dict[str, list[bool]] | None = None, ledger_resource_budget=None,
    transition_resource_budget=None, resource_artifacts_out=None,
) -> _LedgerH1SelectedV1:
    """One metadata-first selection composition for validator and reader."""
    target_errors: list[str] = []
    target = _projection_target_identity(item, root.joinpath(*PurePosixPath(selected_ledger_path).parts), target_errors)
    if (
        target is None or target[0].absolute() != root.absolute()
        or selected_ledger_path != f"{target[1]}/agent-runs.jsonl"
    ):
        return _LedgerH1SelectedV1("invalid", None, _ledger_h1_selection_failure(
            selected_ledger_path,
            "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: selected ledger identity is invalid",
        ))
    try:
        metadata = compatibility_artifacts
        if metadata is None:
            metadata = _load_live_ledger_h1_metadata(root, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
    except _LedgerH1AcquisitionError as exc:
        return _LedgerH1SelectedV1("invalid", None, _ledger_h1_acquisition_failure_context(exc))
    if metadata is None:
        if _ledger_h1_live_participants_exist(root, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget):
            failure = _LedgerH1AcquisitionError("WI-LEDGER-COMPAT-ACTIVATION-INCOMPLETE", selected_ledger_path)
            return _LedgerH1SelectedV1("invalid", None, _ledger_h1_acquisition_failure_context(failure))
        return _LedgerH1SelectedV1("ordinary-nonmember", None, None)
    partition = _validate_ledger_h1_partition(root, metadata)
    if isinstance(partition, LedgerValidationContextV1):
        return _LedgerH1SelectedV1("invalid", None, partition)
    classification, failure = _classify_ledger_h1_selection(target[1], selected_ledger_path, partition)
    if classification == "invalid":
        return _LedgerH1SelectedV1("invalid", partition, failure)
    if classification == "ordinary-nonmember":
        return _LedgerH1SelectedV1(classification, partition, None)
    if selected_ledger_absent:
        failure = _LedgerH1AcquisitionError(
            "WI-LEDGER-COMPAT-ACTIVATION-INCOMPLETE", selected_ledger_path,
        )
        return _LedgerH1SelectedV1(
            "invalid", partition, _ledger_h1_acquisition_failure_context(failure),
        )
    try:
        artifacts = compatibility_artifacts
        if artifacts is None:
            artifacts = _load_live_ledger_h1_artifacts(
                root, selected_ledger_path=item / "agent-runs.jsonl",
                selected_ledger_bytes=selected_ledger_bytes, metadata_artifacts=metadata, ledger_resource_budget=ledger_resource_budget
            , transition_resource_budget=transition_resource_budget)
    except _LedgerH1AcquisitionError as exc:
        return _LedgerH1SelectedV1("invalid", partition, _ledger_h1_acquisition_failure_context(exc))
    if artifacts is None:
        failure = _LedgerH1AcquisitionError("WI-LEDGER-COMPAT-ACTIVATION-INCOMPLETE", selected_ledger_path)
        return _LedgerH1SelectedV1("invalid", partition, _ledger_h1_acquisition_failure_context(failure))
    if _selected_native_input is not None:
        artifacts = replace(artifacts, _selected_inputs=(*artifacts._selected_inputs, _selected_native_input))
    acquisition_by_path: dict[str, list[bool]] | None = (
        {entry["ledgerPath"]: [] for entry in partition.entries}
        if required_ledger_acquisition_by_path is not None else
        {} if ledger_acquisition_complete_out is not None else None
    )
    contexts = _load_effective_ledger_group(
        root, compatibility_artifacts=artifacts,
        historical_pass_custody_blobs_by_item=(
            {item: historical_pass_custody_blobs}
            if historical_pass_custody_blobs is not None else None
        ),
        ledger_acquisition_complete_by_path=acquisition_by_path, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget
    )
    if required_ledger_acquisition_by_path is not None:
        required_ledger_acquisition_by_path.update(acquisition_by_path)
    invalid = next((context for context in contexts.values() if context.observation.activation_state == "invalid"), None)
    if invalid is not None:
        return _LedgerH1SelectedV1("invalid", partition, invalid)
    matches: list[str] = []
    intersections = 0
    for entry in partition.entries:
        logical_item = entry["workItem"]
        logical_path = entry["ledgerPath"]
        location = artifacts.participant_locations_by_path.get(logical_path)
        physical_item = getattr(location, "physical_work_item", logical_item)
        physical_path = getattr(location, "physical_ledger_path", logical_path)
        item_match = target[1] in {logical_item, physical_item}
        ledger_match = selected_ledger_path in {logical_path, physical_path}
        if item_match and ledger_match:
            matches.append(logical_path)
        elif item_match or ledger_match:
            intersections += 1
    if len(matches) != 1 or intersections or matches[0] not in contexts:
        return _LedgerH1SelectedV1("invalid", partition, _ledger_h1_selection_failure(
            selected_ledger_path,
            "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: selected item and ledger partially, multiply, or cross-match H1 participants",
        ))
    if ledger_acquisition_complete_out is not None and acquisition_by_path is not None:
        ledger_acquisition_complete_out.extend(acquisition_by_path.get(matches[0], []))
    if resource_artifacts_out is not None:
        resource_artifacts_out.append(artifacts)
    return _LedgerH1SelectedV1("member", partition, contexts[matches[0]])


_HISTORY_CUSTODY_MODE = "historical-custody"
HISTORY_DISPOSITION_KINDS = {"non-obligating", "current-evidence-covered", "admitted-historical-disposition"}
HISTORY_SUBJECT_FIELDS = {"sourcePrefixSha256", "sourcePrefixBytes", "rawLineOrdinal", "physicalLineSha256"}


def history_disposition_packet(events: Sequence[Mapping[str, object]], target: Mapping[str, object], item: Path) -> dict:
    """Parse the admitted evidence codec once; qualification stays in this owner."""
    def require(condition: bool, message: str) -> None:
        if not condition:
            raise ValueError(f"WI-LEDGER-HISTORY-DISPOSITION: {message}")

    kind = target.get("kind")
    classifier_id = target.get("classificationRunId")
    resolution_ids = target.get("resolutionRunIds")
    evidence = target.get("evidence")
    require(kind in HISTORY_DISPOSITION_KINDS if isinstance(kind, str) else False, "unsupported disposition kind")
    require(isinstance(classifier_id, str) and len(classifier_id) >= 8, "classificationRunId is invalid")
    require(isinstance(resolution_ids, list) and all(isinstance(value, str) and len(value) >= 8 for value in resolution_ids),
            "resolutionRunIds must contain actual run IDs")
    ids = [classifier_id, *resolution_ids]
    require(len(set(value.casefold() for value in ids)) == len(ids), "proof run IDs are duplicated")
    require(isinstance(evidence, list) and bool(evidence), "bound review evidence is required")
    evidence_errors: list[str] = []
    validate_evidence(evidence, classifier_id, evidence_errors, False)
    require(not evidence_errors, "; ".join(evidence_errors))
    subject = {key: target.get(key) for key in HISTORY_SUBJECT_FIELDS}
    positions: dict[str, list[int]] = {}
    for pos, record in enumerate(events):
        run_id = record.get("runId")
        if isinstance(run_id, str):
            positions.setdefault(run_id.casefold(), []).append(pos)
    records, payloads, entries, bindings, descriptors = [], [], [], {}, []
    common_fields = {"schemaVersion", "kind", "workItem", "subject", "currentContract", "report"}
    for number, run_id in enumerate(ids):
        matches = positions.get(run_id.casefold(), ())
        require(len(matches) == 1 and events[matches[0]].get("runId") == run_id, "proof identity is absent or ambiguous")
        record = events[matches[0]]
        record_entries = record.get("evidence")
        require(isinstance(record_entries, list), "proof record has no evidence")
        typed = [entry for entry in record_entries if isinstance(entry, dict) and entry.get("kind") == "review"
                 and isinstance(entry.get("result"), str)]
        decoded = []
        for entry in typed:
            payload = decode_json_object(entry["result"].encode("utf-8"), source="history evidence", maximum_bytes=MAX_LEDGER_LINE_BYTES)
            if payload.get("kind") == ("history-classification" if number == 0 else "history-resolution"):
                decoded.append((entry, payload))
        require(len(decoded) == 1, "proof must contain exactly one typed review result")
        entry, payload = decoded[0]
        wanted = common_fields | ({"dispositionKind", "findingClass", "requirements"} if number == 0
                                  else {"classificationRunId", "requirementId"})
        require(set(payload) == wanted and type(payload.get("schemaVersion")) is int and payload["schemaVersion"] == 1,
                "typed review result fields or schema differ")
        require(payload.get("workItem") == item.name and payload.get("subject") == subject, "proof subject/workItem differs")
        require(isinstance(payload.get("subject"), dict) and set(payload["subject"]) == HISTORY_SUBJECT_FIELDS,
                "proof physical subject is not exact")
        require(type(payload["subject"].get("sourcePrefixBytes")) is int
                and type(payload["subject"].get("rawLineOrdinal")) is int,
                "proof physical ordinals/sizes require integers, not coercion")
        for key in ("report", "currentContract"):
            descriptor = payload.get(key)
            require(isinstance(descriptor, dict) and set(descriptor) == {"ref", "sha256"}
                    and isinstance(descriptor.get("ref"), str) and descriptor["ref"] not in {"", "."}
                    and _safe_repo_relative(descriptor["ref"])
                    and not Path(descriptor["ref"]).is_absolute() and not Path(descriptor["ref"]).drive
                    and isinstance(descriptor.get("sha256"), str) and SHA256_RE.fullmatch(descriptor["sha256"]) is not None,
                    "proof artifact descriptor is invalid")
            descriptors.append(descriptor)
        require(payload["report"]["ref"] == record.get("artifact") == entry.get("ref")
                and payload["report"]["sha256"] == record.get("artifactRevision"), "report/event digest binding differs")
        require(evidence.count(entry) == 1, "request must preserve each exact recorded review evidence entry")
        records.append((matches[0], record))
        payloads.append(payload)
        entries.append(entry)
        bindings[run_id] = hashlib.sha256(_canonical_projection_bytes(dict(record))).hexdigest()
    classification = payloads[0]
    require(classification.get("dispositionKind") == kind and isinstance(classification.get("findingClass"), str)
            and classification["findingClass"] in FINDING_CLASSES,
            "classification kind/finding class differs")
    requirements = classification.get("requirements")
    require(isinstance(requirements, list), "classification requirements must be explicit")
    requirement_ids: set[str] = set()
    for requirement in requirements:
        require(isinstance(requirement, dict) and set(requirement) == {"requirementId", "role", "scope", "lane", "minimumEffort"},
                "current requirement fields differ")
        requirement_id = requirement.get("requirementId")
        require(isinstance(requirement_id, str) and bool(requirement_id.strip()) and requirement_id not in requirement_ids,
                "requirement identity is absent or repeated")
        require(isinstance(requirement.get("role"), str) and bool(requirement["role"].strip())
                and isinstance(requirement.get("scope"), list) and bool(requirement["scope"])
                and all(isinstance(value, str) and bool(value.strip()) for value in requirement["scope"])
                and (requirement.get("lane") is None or isinstance(requirement["lane"], str) and bool(requirement["lane"].strip()))
                and requirement.get("minimumEffort") in EFFORT_ORDER, "current requirement qualification is invalid")
        requirement_ids.add(requirement_id)
    if kind != "current-evidence-covered":
        require(classification["findingClass"] == "other" and not requirements and not resolution_ids,
                "bookkeeping disposition must be explicitly non-obligating")
    else:
        require(bool(requirements) and len(resolution_ids) == len(requirements), "current-evidence coverage must be nonvacuous and exact")
    approval = None
    if kind == "admitted-historical-disposition":
        approvals = [entry for entry in evidence if entry.get("kind") == "manual-check" and isinstance(entry.get("result"), str)]
        require(len(approvals) == 1, "specific historical disposition approval is required")
        approval_entry = approvals[0]
        approval = decode_json_object(approval_entry["result"].encode(), source="historical disposition approval", maximum_bytes=MAX_LEDGER_LINE_BYTES)
        wanted = {"schemaVersion", "kind", "workItem", "subject", "currentContract", "classificationRunId",
                  "classificationReportSha256", "decision"}
        require(set(approval) == wanted and type(approval.get("schemaVersion")) is int and approval["schemaVersion"] == 1
                and approval.get("kind") == "history-disposition-approval" and approval.get("workItem") == item.name
                and approval.get("subject") == subject and approval.get("currentContract") == classification["currentContract"]
                and approval.get("classificationRunId") == classifier_id
                and approval.get("classificationReportSha256") == classification["report"]["sha256"]
                and approval.get("decision") == "accept-irrecoverable-bookkeeping", "specific approval binding differs")
        entries.append(approval_entry)
    require(len(evidence) == len(entries), "unused or caller-only evidence is forbidden")
    return {"records": records, "payloads": payloads, "bindings": bindings, "descriptors": descriptors,
            "requirements": requirements, "approval": approval}


def _qualified_history_disposition_from_inputs(
    rows: tuple[RuntimeLedgerRowV1, ...], item: Path, control_position: int,
    event: Mapping[str, object], hold: HistoricalLedgerHoldV1,
    candidate_blobs: Mapping[str, bytes] | None,
    historical_positions: set[int],
    pending_closing_effects=(), current_validity=(),
    *, _inputs,
) -> None:
    if _inputs.receiving_refusal:
        raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: current receiving refused dependent disposition")
    if not _inputs.selection_qualified():
        raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: required selected input no longer qualifies")
    proof = event["historyDisposition"]
    if set(proof) != {"kind", "classificationRunId", "resolutionRunIds", "evidence", "boundEvents"}:
        raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: control proof fields differ")
    target = {**proof, **{key: event[key] for key in HISTORY_SUBJECT_FIELDS}}
    packet = _inputs.packet(rows, target, item)
    if proof["boundEvents"] != packet["bindings"]:
        raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: captured event digests differ")
    for descriptor in packet["descriptors"]:
        digest = descriptor["sha256"]
        key = f"review-artifact-custody/{digest}"
        valid = _inputs.custody(item, key, digest, candidate_blobs).accepted
        if not valid:
            raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: immutable proof snapshot missing or changed")
    classifier_position = packet["records"][0][0]
    required_by_id = {requirement["requirementId"]: requirement for requirement in packet["requirements"]}
    covered: set[str] = set()
    borrowed = _inputs.borrowed_disposition
    shares_owner = borrowed is not None and borrowed[0] is rows and borrowed[1] == item \
        and borrowed[2] == control_position and borrowed[3] is event and borrowed[4] is hold
    if shares_owner and len(current_validity) == len(rows):
        proof_current = [entry.current_schema_valid for entry in current_validity]
    else:
        # An independent receiver prepares its own facts; supplied masks are no proof.
        proof_current = [_validate_event(dict(row.event), item, set(), [], _inputs=_inputs)
                         for row in rows[:control_position]]
    for number, ((position, record), payload) in enumerate(zip(packet["records"], packet["payloads"])):
        if position in historical_positions or position >= control_position or rows[position].epoch not in {"raw", "strict-suffix"}:
            raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: proof is not an earlier current record")
        errors: list[str] = []
        snapshot = f"review-artifact-custody/{payload['report']['sha256']}"
        # Candidate bytes were hash-checked above; the existing exact artifact
        # association supplies this same locator after the operation commits.
        current = _validate_event(dict(record), item, set(), errors, historical_pass_snapshot=snapshot, _inputs=_inputs)
        proof_current[position] = current
        if (not current or errors or position >= control_position
            or rows[position].epoch not in {"raw", "strict-suffix"}
            or record.get("workItem") != item.name or record.get("status") != "completed" or record.get("gate") != "PASS"
            or record.get("executionRole") not in {"internal", "external-reviewer"}
            or record.get("terminalClass") == "external-nonauthorizing"
            or record.get("role") in {"lead", "consultant", "external-worker"}):
            raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: proof record lacks current reviewer authority")
        if number == 0:
            if record.get("role") != "qa-engineer" or record.get("executionRole") != "internal" \
                or record.get("assignedRole", "qa-engineer") != "qa-engineer":
                raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: classification requires actual internal QA")
        else:
            requirement_id = payload.get("requirementId")
            requirement = required_by_id.get(requirement_id) if isinstance(requirement_id, str) else None
            profession_matches = requirement is not None and (
                record.get("role") == requirement["role"] or record.get("assignedRole") == requirement["role"]
            )
            if (requirement is None or requirement_id in covered or position <= classifier_position
                or payload.get("classificationRunId") != proof["classificationRunId"]
                or payload["currentContract"] != packet["payloads"][0]["currentContract"]
                or not profession_matches or record.get("scope") != requirement["scope"]
                or record.get("lane") != requirement["lane"] or record.get("effort") not in EFFORT_ORDER
                or EFFORT_ORDER.index(record["effort"]) < EFFORT_ORDER.index(requirement["minimumEffort"])):
                raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: resolution coverage/profession/scope/lane/strength differs")
            covered.add(requirement_id)
    if covered != set(required_by_id):
        raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: resolution requirement coverage is incomplete")
    proof_rows = rows[:control_position]
    qualification_errors = []
    qualification_observations = []
    proof_masks = _derive_authority_masks(proof_rows, proof_current[:control_position], item,
        _definition="current", _inputs=_inputs, _diagnostics=qualification_errors,
        _qualification_observations_out=qualification_observations,
        _history_custody=borrowed[5] if shares_owner else (),
        _selection_qualified=_inputs.authority_qualified())
    proof_validity = tuple(LedgerEventValidityV1(ok, mask)
                           for ok, mask in zip(proof_current[:control_position], proof_masks))
    for position, record in packet["records"]:
        authority = proof_validity[position].authority
        if (not authority.artifact_evidence_eligible
            or ((record.get("eventKind") == "terminal" or "launchRunId" in record)
                and not authority.terminal_eligible)):
            raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: proof record lacks complete current launch authority")
    dependent = [closer for control, closer in pending_closing_effects
                 if control.raw_line_ordinal == hold.raw_line_ordinal]
    if dependent:
        if proof["kind"] != "current-evidence-covered":
            raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: controlled review obligations require current evidence coverage")
        required_targets = {run_id for closer in dependent for run_id in closer.event["closesRunIds"]}
        proof_validity = _withhold_pending_closers(proof_rows, proof_validity, pending_closing_effects)
        relation_errors = [value.diagnostic for value in qualification_observations
                           if value.historical_admission_run_id is None]
        open_targets, _launches = _validate_closure_authority(proof_rows, relation_errors, validity=proof_validity,
            _review_item=item, _review_inputs=_inputs)
        if relation_errors or required_targets & {row["runId"] for row in open_targets}:
            raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: exact dependent current obligations remain unresolved")
    if proof["kind"] != "current-evidence-covered" and (
        hold.event.get("gate") == "REVISE" or hold.authority_before.launch_eligible
        or hold.authority_before.revise_target_eligible or hold.event.get("findingClass") in PROTECTED_CLASSES
    ):
        raise ValueError("WI-LEDGER-HISTORY-DISPOSITION: real/protected obligation cannot be relabeled bookkeeping")


def _qualified_history_disposition(
    rows: tuple[RuntimeLedgerRowV1, ...], item: Path, control_position: int,
    event: Mapping[str, object], hold: HistoricalLedgerHoldV1,
    candidate_blobs: Mapping[str, bytes] | None, historical_positions: set[int],
    pending_closing_effects=(), current_validity=(),
) -> None:
    borrowed = hold._current_inputs
    binding = borrowed.borrowed_disposition if isinstance(borrowed, _CurrentEvidenceV1) else None
    shares_owner = binding is not None and binding[0] is rows and binding[1] == item \
        and binding[2] == control_position and binding[3] is event and binding[4] is hold
    inputs = borrowed if shares_owner else _CurrentEvidenceV1()
    _qualified_history_disposition_from_inputs(rows, item, control_position, event, hold,
        candidate_blobs, historical_positions, pending_closing_effects, current_validity,
        _inputs=inputs)
    if not shares_owner and inputs.receive():
        _qualified_history_disposition_from_inputs(rows, item, control_position, event, hold,
            candidate_blobs, historical_positions, pending_closing_effects, current_validity,
            _inputs=inputs)


def history_owner_control(event: Mapping[str, object]) -> bool:
    return event.get("eventKind") in {"closure-invalidation", LEGACY_MIGRATION_KIND} or any(
        key in event for key in (
            "invalidationMode", "invalidatesRunId", "invalidatesEventSha256",
            "invalidatesRawLineOrdinal", "custodyAction", "sourcePrefixSha256",
            "sourcePrefixBytes", "rawLineOrdinal", "physicalLineSha256", "historyDisposition",
            "migrationAction", "normalizationKind", "migratesRunId", "migratesEventSha256",
            "revokesMigrationRunId", "revokesMigrationEventSha256", "replacementEvent",
        )
    )


def _apply_history_custody(
    rows: tuple[RuntimeLedgerRowV1, ...], item: Path, ledger_bytes: bytes,
    historical_pass_custody: Mapping[tuple[int, str, str, str], str] | None = None,
    candidate_blobs: Mapping[str, bytes] | None = None,
    *, context: LedgerValidationContextV1 | None = None,
    _inputs: _CurrentEvidenceV1 | None = None,
) -> tuple[tuple[RuntimeLedgerRowV1, ...], tuple[HistoricalLedgerHoldV1, ...], tuple[str, ...]]:
    """Bind append-only history controls and conserve the owner's preimage axes."""
    controls = [(pos, row.event) for pos, row in enumerate(rows)
                if row.event.get("invalidationMode") == _HISTORY_CUSTODY_MODE]
    if not controls:
        return rows, (), ()
    errors: list[str] = []
    if not _sealed_context_is_bound(rows, context, errors, target=item):
        return rows, (), tuple(errors)
    source_owner = _context_evaluation(context)
    native_originals = {row.raw_line_ordinal: row for row in source_owner.selected_input.rows
                        if row.projection_transformation == "raw"} if (
                            source_owner is not None and source_owner.selected_input is not None) else {}
    physical = ledger_bytes.splitlines(keepends=True)
    offsets = [0]
    for line in physical:
        offsets.append(offsets[-1] + len(line))
    by_ordinal = {row.raw_line_ordinal: pos for pos, row in enumerate(rows)}
    seen_ids: set[str] = set()
    for row in rows:
        run_id = row.event.get("runId")
        if isinstance(run_id, str) and run_id.strip() and len(run_id) >= MIN_LENGTHS["runId"]:
            if run_id.casefold() in seen_ids:
                fail(errors, f"WI-LEDGER-HISTORY-IDENTITY: duplicate runId: {run_id}")
            seen_ids.add(run_id.casefold())
    current: list[bool] = []
    for row in rows:
        individual_errors: list[str] = []
        key = _historical_pass_custody_key(row.raw_line_ordinal, row.raw_body_sha256,
                                         row.event.get("runId"), row.event.get("artifact"))
        snapshot = (historical_pass_custody or {}).get(key) if key is not None else None
        current.append(_validate_event(dict(row.event), item, set(), individual_errors,
                                       historical_pass_snapshot=snapshot, _inputs=_inputs))
    masks = _derive_authority_masks(rows, current, item, historical_pass_custody, _inputs=_inputs,
        _selection_qualified=_inputs.authority_qualified() if _inputs is not None else True, _definition="current")
    pending: list = []
    _resolve_closure_invalidations_from_inputs(rows,
        tuple(LedgerEventValidityV1(ok, mask) for ok, mask in zip(current, masks)),
        [], context=context, pending_closing_effects_out=pending, _item=item, _inputs=_inputs)
    unresolved_controls = {id(control) for control, _closer in pending}
    admissions: dict[int, HistoricalLedgerHoldV1] = {}
    by_run: dict[str, list[int]] = {}
    for pos, row in enumerate(rows):
        run_id = row.event.get("runId")
        if isinstance(run_id, str):
            by_run.setdefault(run_id.casefold(), []).append(pos)
    run_positions = {key: tuple(positions) for key, positions in by_run.items()}
    for control_position, event in controls:
        control_errors: list[str] = []
        if not _validate_event(dict(event), item, set(), control_errors, _inputs=_inputs):
            errors.extend(f"WI-LEDGER-HISTORY-CONTROL: {message}" for message in control_errors)
            continue
        ordinal = event["rawLineOrdinal"]
        boundary = event["sourcePrefixBytes"]
        prefix = ledger_bytes[:boundary]
        target_position = by_ordinal.get(ordinal)
        control_ordinal = rows[control_position].raw_line_ordinal
        if (
            target_position is None or target_position >= control_position
            or boundary > offsets[control_ordinal - 1]
            or len(prefix) != boundary or not prefix.endswith(b"\n")
            or hashlib.sha256(prefix).hexdigest() != event["sourcePrefixSha256"]
            or ordinal > len(physical) or offsets[ordinal] > boundary
            or hashlib.sha256(physical[ordinal - 1]).hexdigest() != event["physicalLineSha256"]
        ):
            fail(errors, "WI-LEDGER-HISTORY-BINDING: source prefix, ordinal or physical line differs")
            continue
        target = rows[target_position]
        if event["custodyAction"] == "dispose":
            hold = admissions.get(target_position)
            if (hold is None or hold.disposition_run_id is not None
                or hold.source_prefix_sha256 != event["sourcePrefixSha256"]
                or hold.source_prefix_bytes != boundary or hold.raw_line_sha256 != event["physicalLineSha256"]):
                fail(errors, "WI-LEDGER-HISTORY-DISPOSITION: hold is absent, already resolved or differently bound")
                continue
            try:
                bound_hold = replace(hold, _current_inputs=_inputs)
                if _inputs is not None:
                    _inputs.borrowed_disposition = (rows, item, control_position, event, bound_hold,
                                                   tuple(admissions.values()))
                _qualified_history_disposition(rows, item, control_position, event, bound_hold, candidate_blobs, set(admissions),
                    pending, tuple(LedgerEventValidityV1(ok, mask) for ok, mask in zip(current, masks)))
            except ValueError as exc:
                fail(errors, str(exc))
                admissions[target_position] = replace(hold, _disposition_failed=True)
                continue
            finally:
                if _inputs is not None:
                    _inputs.borrowed_disposition = None
            admissions[target_position] = replace(hold, disposition_run_id=event["runId"])
            continue
        controlled_relation = id(target) in unresolved_controls
        launch_id = target.event.get("launchRunId")
        launch_positions = run_positions.get(launch_id.casefold(), ()) if isinstance(launch_id, str) else ()
        known_failure = False
        if current[target_position] and target.event.get("eventKind") == "terminal" and len(launch_positions) == 1:
            launch_position = launch_positions[0]
            launch = rows[launch_position]
            if (launch_position < target_position and launch.event.get("runId") == launch_id
                and launch.event.get("eventKind") == "launch" and current[launch_position]
                and masks[launch_position].launch_eligible):
                known_failure = bool(launch_terminal_binding_mismatches(launch.event, target.event))
        original = native_originals.get(target.raw_line_ordinal)
        original_known_failure = bool(known_failure and original is not None
            and original.raw_body_sha256 == target.raw_body_sha256 and original.event == target.event)
        if (
            target_position in admissions
            or (target.epoch not in {"raw", "strict-suffix"}
                and not (target.epoch == "sealed-prefix" and (controlled_relation or original_known_failure)))
            or (history_owner_control(target.event) and not controlled_relation)
            or (isinstance(target.event.get("workItem"), str)
                and target.event["workItem"] != item.name)
        ):
            fail(errors, "WI-LEDGER-HISTORY-TARGET: history target is repeated, projected or owner-controlled")
            continue
        orphan = bool(target.event.get("eventKind") == "terminal" and isinstance(launch_id, str)
                      and launch_id.casefold() not in run_positions)
        if current[target_position] and not orphan and not controlled_relation and not known_failure:
            fail(errors, "WI-LEDGER-HISTORY-TARGET: target has no historical validation failure")
            continue
        admission = HistoricalLedgerHoldV1(
            event["sourcePrefixSha256"], boundary, ordinal, event["physicalLineSha256"],
            event["runId"], target.event, _NO_LEDGER_AUTHORITY,
        )
        before = masks[target_position]
        authority_before = _current_row_authority(target, current[target_position],
            before.launch_eligible, before.terminal_eligible, before.revise_target_eligible,
            _current_admitted_orphan(target, current[target_position], admission, run_positions), False)
        admissions[target_position] = replace(admission, authority_before=authority_before)
    effective = tuple(
        replace(row, epoch="historical-custody", raw_line_sha256=admissions[pos].raw_line_sha256,
                authority=admissions[pos].authority_before) if pos in admissions else row
        for pos, row in enumerate(rows)
    )
    holds = tuple(admissions[pos] for pos in sorted(admissions))
    return effective, holds, tuple(errors)


def _history_hold_errors(holds: Sequence[HistoricalLedgerHoldV1], errors: list[str]) -> None:
    for hold in holds:
        if hold.disposition_run_id is not None:
            continue
        fail(errors, f"WI-LEDGER-HISTORY-UNRESOLVED: physical row {hold.raw_line_ordinal} "
             f"in prefix {hold.source_prefix_sha256} needs qualified current classification/disposition")


def _unresolved_history(holds: Sequence[HistoricalLedgerHoldV1]) -> tuple[HistoricalLedgerHoldV1, ...]:
    return tuple(hold for hold in holds if hold.disposition_run_id is None)




def _ordinary_current_disposition_rows(
    rows: tuple[LedgerProjectionRowV1, ...], item: Path, ledger_path: str,
    ledger_bytes: bytes,
) -> tuple[tuple[RuntimeLedgerRowV1, ...], tuple[str, ...]]:
    """Apply disjoint physical-identity controls after shape and class projection."""

    runtime_rows = _runtime_rows_from_projection(rows)
    if not any(
        row.event.get("invalidationMode") == _INVALID_CURRENT_DISPOSITION_MODE
        for row in rows
    ):
        return runtime_rows, ()
    if any(
        row.event.get("schemaVersion") not in (1, 2)
        or row.transformation not in {"raw", "migration-replaced"}
        for row in rows
    ):
        return runtime_rows, ("WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET: ordinary ledger has ineligible projection",)
    physical_hashes = {
        ordinal: hashlib.sha256(line).hexdigest()
        for ordinal, line in enumerate(ledger_bytes.splitlines(keepends=True), start=1)
    }
    runtime_rows = tuple(
        replace(
            row,
            raw_line_sha256=physical_hashes.get(row.raw_line_ordinal, ""),
        )
        for row in runtime_rows
    )
    effective, _notices, errors = _apply_active_suffix_dispositions(
        runtime_rows, item, ledger_path, 0, raw_v2=True,
        allow_orphan=any(row.event.get("schemaVersion") == 1 for row in rows),
    )
    return effective, errors


def _ordinary_raw_v2_effective_context(
    item: Path, selected_ledger_path: str, raw: bytes,
    historical_pass_custody_blobs: Mapping[str, bytes] | None = None,
    *, h1_partition: _LedgerH1PartitionV1 | None = None,
    ledger_acquisition_complete_out: list[bool] | None = None, ledger_resource_budget=None,
    transition_resource_budget=None,
    _inputs=None,
) -> LedgerValidationContextV1:
    """Reconstruct inactive raw rows; metadata exclusion conveys no H1 authority."""

    diagnostics: list[str] = []
    metadata: list[dict[str, object]] = []
    selected = item / "agent-runs.jsonl"
    root = repo_root_for(item)
    if h1_partition is not None and not isinstance(h1_partition, _LedgerH1PartitionV1):
        return _ledger_h1_selection_failure(
            selected_ledger_path, "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: partition input is invalid",
        )
    if h1_partition is None and root is not None and _ledger_h1_live_participants_exist(root, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget):
        target = _projection_target_identity(item, selected, diagnostics)
        if target is None:
            return _ledger_h1_selection_failure(
                selected_ledger_path, "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: raw target identity is invalid",
            )
        try:
            metadata_artifacts = _load_live_ledger_h1_metadata(root, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
        except _LedgerH1AcquisitionError as exc:
            return _ledger_h1_acquisition_failure_context(exc)
        if metadata_artifacts is None:
            return _ledger_h1_acquisition_failure_context(_LedgerH1AcquisitionError(
                "WI-LEDGER-COMPAT-ACTIVATION-INCOMPLETE", selected_ledger_path,
            ))
        resolved = _validate_ledger_h1_partition(root, metadata_artifacts)
        if isinstance(resolved, LedgerValidationContextV1):
            return resolved
        h1_partition = resolved
    events = load_jsonl(
        selected, diagnostics, metadata, raw,
        ledger_acquisition_complete_out=ledger_acquisition_complete_out, ledger_resource_budget=ledger_resource_budget
    )
    projection_rows = _ledger_projection_rows(events, metadata, diagnostics)
    native_rows = _runtime_rows_from_projection(projection_rows)
    shape_rows, _shape_counters, shape_errors = _project_manifest_rows(
        projection_rows, item, selected, raw,
        validated_h1_partition=h1_partition.h1_projection_partition if h1_partition is not None else None,
    )
    diagnostics.extend(shape_errors)
    migrated_rows, _migration_counters, migration_errors = _project_migration_rows(
        shape_rows, item
    )
    diagnostics.extend(migration_errors)
    inputs = _CurrentEvidenceV1() if _inputs is None else _inputs
    custody, custody_errors = _resolve_historical_pass_custody_from_inputs(
        item, raw, events, metadata, candidate_blobs=historical_pass_custody_blobs, ledger_resource_budget=ledger_resource_budget,
        _inputs=inputs,
    )
    diagnostics.extend(custody_errors)
    current = _CurrentLedgerEvaluationV1(item, selected_ledger_path, raw,
        _runtime_rows_from_projection(migrated_rows), custody, historical_pass_custody_blobs, inputs=inputs,
        selection_diagnostics=diagnostics, native_rows=native_rows)
    result = current.complete()
    return result.context


def load_effective_ledger_view(
    root: Path,
    item: Path,
    selected_ledger_path: str,
    *,
    compatibility_artifacts: LedgerCompatibilityArtifactSetV1 | None = None,
    historical_pass_custody_blobs: Mapping[str, bytes] | None = None,
    selected_ledger_bytes: bytes | None = None,
    selected_ledger_absent: bool = False,
    ledger_acquisition_complete_out: list[bool] | None = None, ledger_resource_budget=None,
    transition_resource_budget=None,
) -> LedgerValidationContextV1:
    """Read the selected item; unrelated H1 contents are not ordinary admission."""
    root = root if isinstance(root, _CapturedHistoryPath) else Path(root)
    if selected_ledger_bytes is not None and not isinstance(selected_ledger_bytes, bytes):
        return _ledger_h1_selection_failure(
            selected_ledger_path, "WI-LEDGER-CUSTODY-STALE-TARGET: captured selected ledger must be bytes",
        )
    selected = root.joinpath(*PurePosixPath(selected_ledger_path).parts)
    identity_errors: list[str] = []
    identity = _projection_target_identity(item, selected, identity_errors)
    if (
        identity is None or identity[0].absolute() != root.absolute()
        or selected_ledger_path != f"{identity[1]}/agent-runs.jsonl"
    ):
        return _ledger_h1_selection_failure(
            selected_ledger_path, "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: selected ledger identity is invalid",
        )
    partition = None
    if compatibility_artifacts is not None or _ledger_h1_live_participants_exist(root, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget):
        resolution = _resolve_ledger_h1_selected(
            root, item, selected_ledger_path, compatibility_artifacts=compatibility_artifacts,
            historical_pass_custody_blobs=historical_pass_custody_blobs,
            selected_ledger_bytes=selected_ledger_bytes,
            selected_ledger_absent=selected_ledger_absent,
            ledger_acquisition_complete_out=ledger_acquisition_complete_out, ledger_resource_budget=ledger_resource_budget
        , transition_resource_budget=transition_resource_budget)
        if resolution.classification != "ordinary-nonmember":
            assert resolution.context is not None
            return resolution.context
        partition = resolution.partition
    if selected_ledger_absent:
        return LedgerValidationContextV1(
            selected_ledger_path, (), None,
            LedgerCompatibilityObservationV1("inactive", (), (f"missing ledger: {selected}",)),
            (), (), object(),
        )
    try:
        raw, snapshot = _read_ledger_image(selected, ledger_resource_budget, source_bytes=selected_ledger_bytes)
    except (OSError, ValueError) as exc:
        diagnostic = f"cannot read ledger: {selected}: {exc}"
        return LedgerValidationContextV1(
            selected_ledger_path, (), None,
            LedgerCompatibilityObservationV1("inactive", (), (diagnostic,)),
            (), (), object(),
        )
    inputs = _CurrentEvidenceV1()
    if selected_ledger_bytes is None or isinstance(selected, _CapturedHistoryPath):
        inputs.bind_selection(selected, raw, snapshot=snapshot)
    return _ordinary_raw_v2_effective_context(
        item, selected_ledger_path, raw, historical_pass_custody_blobs,
        h1_partition=partition,
        ledger_acquisition_complete_out=ledger_acquisition_complete_out, ledger_resource_budget=ledger_resource_budget
    , transition_resource_budget=transition_resource_budget, _inputs=inputs)


def _is_link_or_reparse(path: Path) -> bool:
    if isinstance(path, _CapturedHistoryPath):
        if path._settled_origin() is not None:
            entry = path.origin_entry(path.path)
            if entry is None or entry.kind == "nonordinary":
                return True
        return not path.exists() or path.is_symlink() or path.is_junction()
    try:
        info = os.lstat(path)
    except OSError:
        return True
    return stat_module.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _projection_target_identity(
    item: Path,
    selected_ledger: Path,
    errors: list[str],
    *,
    require_ledger: bool = False,
) -> tuple[Path, str] | None:
    """Return the one ordinary active/archive identity admissible for projection."""
    if isinstance(item, _CapturedHistoryPath):
        if (not isinstance(selected_ledger, _CapturedHistoryPath)
                or selected_ledger.binding is not item.binding
                or (require_ledger and not selected_ledger.is_file())):
            _projection_fail(errors, "identity", "selected captured ledger identity differs")
            return None
        relative_item = item._key().as_posix()
        if item._key() == Path(item.binding.original_item_base):
            if selected_ledger._key() != Path(item.binding.original_ledger_path):
                _projection_fail(errors, "identity", "selected captured ledger identity differs")
                return None
        else:
            parts = PurePosixPath(relative_item).parts
            ordinary = (len(parts) == 3 and parts[:2] == ("work-items", "active")) or (
                len(parts) == 4 and parts[:2] == ("work-items", "archive")
                and re.fullmatch(r"\d{4}-\d{2}", parts[2]) is not None)
            if (not ordinary or item.path not in item.binding.acquired_input.directories
                    or selected_ledger.path not in {item.path / "agent-runs.jsonl", item.path / "agent-runs.jsonl.tmp"}):
                _projection_fail(errors, "identity", "captured group participant has no ordinary native identity")
                return None
        return repo_root_for(item), relative_item
    # Do not resolve `item`: resolution would erase an in-tree symlink before
    # the component lstat walk below can reject it.
    lexical_item = Path(item).absolute()
    root = next((parent.parent for parent in lexical_item.parents if parent.name == "work-items"), None)
    if root is None:
        _projection_fail(errors, "identity", "projection target has no repository root")
        return None
    try:
        relative = lexical_item.relative_to(root)
    except ValueError:
        _projection_fail(errors, "identity", "projection target escapes its repository root")
        return None
    parts = relative.parts
    active = len(parts) == 3 and parts[:2] == ("work-items", "active")
    archived = (
        len(parts) == 4
        and parts[:2] == ("work-items", "archive")
        and re.fullmatch(r"\d{4}-\d{2}", parts[2]) is not None
    )
    if not (active or archived) or not all(isinstance(part, str) and part for part in parts):
        _projection_fail(errors, "identity", "projection target must be one active or monthly archived work-item")
        return None
    canonical_ledger = lexical_item / "agent-runs.jsonl"
    transactional_ledger = canonical_ledger.with_suffix(".jsonl.tmp")
    selected_ledger = Path(selected_ledger).absolute()
    if selected_ledger not in {canonical_ledger, transactional_ledger}:
        _projection_fail(errors, "ledger", "candidate ledger path differs from immutable live ledger identity")
        return None
    for index in range(1, len(parts) + 1):
        if _is_link_or_reparse(root.joinpath(*parts[:index])):
            _projection_fail(errors, "identity", "projection target crosses a link or reparse point")
            return None
    # lstat deliberately happens even for a dangling symlink.  Archive readers
    # and writers must reject it before any content read.
    if require_ledger and _is_link_or_reparse(canonical_ledger):
        _projection_fail(errors, "identity", "ledger is missing, linked, or a reparse point")
        return None
    if not require_ledger and canonical_ledger.exists() and _is_link_or_reparse(canonical_ledger):
        _projection_fail(errors, "identity", "ledger is a link or reparse point")
        return None
    if selected_ledger == transactional_ledger and _is_link_or_reparse(transactional_ledger):
        _projection_fail(errors, "identity", "transactional ledger is missing, linked, or a reparse point")
        return None
    return root, relative.as_posix()


def classify_legacy_projection_target(
    item: Path, selected_ledger: Path, errors: list[str], *, require_ledger: bool = False
) -> tuple[Path, str] | None:
    """Public owner seam for no-follow active/archive projection target checks."""
    return _projection_target_identity(item, selected_ledger, errors, require_ledger=require_ledger)


def _projection_json_object(raw: bytes, source: Path | str, errors: list[str]) -> dict | None:
    try:
        decoded = raw.decode("utf-8", errors="strict")
        return decode_json_object(decoded, source=str(source), maximum_bytes=max(len(raw), 1))
    except (UnicodeDecodeError, ValueError) as exc:
        _projection_fail(errors, "manifest", f"{source}: {exc}")
        return None


def _canonical_projection_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def _strict_shape(value: object, required: set[str], allowed: set[str], errors: list[str], label: str) -> bool:
    if not isinstance(value, dict):
        _projection_fail(errors, "manifest", f"{label} must be an object")
        return False
    missing = required - set(value)
    unknown = set(value) - allowed
    if missing or unknown:
        _projection_fail(errors, "manifest", f"{label} has invalid fields missing={sorted(missing)} unknown={sorted(unknown)}")
        return False
    return True


def _projection_profile_key(profile_id: object, profile_version: object, errors: list[str], label: str) -> tuple[str, int] | None:
    if not isinstance(profile_id, str) or type(profile_version) is not int:
        _projection_fail(errors, "profile", f"{label} profileId/profileVersion must be string/integer")
        return None
    return profile_id, profile_version


def _profile_projection(profile: tuple[str, int], raws: list[dict], item: Path, entry: dict, errors: list[str]) -> list[dict] | None:
    profile_id, _ = profile
    if profile_id == "identity-record-v0":
        required = {
            "runId", "timestamp", "executionRole", "status", "gate",
            "artifact", "artifactSha256", "summary",
        }
        provenance_fields = {
            "requestedProvider", "resolvedProvider", "actualExecutionPath", "modelProfile",
        }
        if not raws:
            fail(errors, "WI-LEDGER-LEGACY-PROFILE-UNSUPPORTED: identity record ledger is empty")
            return None
        run_ids: set[str] = set()
        projected: list[dict] = []
        for ordinal, raw in enumerate(raws, start=1):
            label = f"identity-record-v0 raw event {ordinal}"
            if not _strict_shape(raw, required, required | {"candidateRevision", "provenance"}, errors, label):
                fail(errors, f"WI-LEDGER-LEGACY-PROFILE-UNSUPPORTED: {label} shape is unsupported")
                return None
            scalar_values = [raw[field] for field in required]
            provenance = raw.get("provenance")
            if "provenance" in raw:
                if not isinstance(provenance, dict) or set(provenance) != provenance_fields:
                    fail(errors, f"WI-LEDGER-LEGACY-PROFILE-UNSUPPORTED: {label} provenance is unsupported")
                    return None
                scalar_values.extend(provenance.values())
            if (
                any(not isinstance(value, str) or not value.strip() or len(value) > MAX_LEDGER_LINE_CHARS for value in scalar_values)
                or len(raw["runId"]) < MIN_LENGTHS["runId"]
                or raw["runId"] in run_ids
                or raw["status"] != "completed"
                or raw["gate"] not in {"PASS", "REVISE"}
                or _STRICT_UTC_RE.fullmatch(raw["timestamp"]) is None
                or SHA256_RE.fullmatch(raw["artifactSha256"]) is None
                or (
                    "candidateRevision" in raw
                    and (not isinstance(raw["candidateRevision"], str) or re.fullmatch(r"[0-9a-fA-F]{40}", raw["candidateRevision"], re.ASCII) is None)
                )
            ):
                fail(errors, f"WI-LEDGER-LEGACY-PROFILE-UNSUPPORTED: {label} fields are unsupported")
                return None
            try:
                datetime.fromisoformat(raw["timestamp"])
                confine_legacy_projection_path(item, raw["artifact"], allow_missing_leaf=True)
            except ValueError:
                fail(errors, f"WI-LEDGER-LEGACY-PROFILE-UNSUPPORTED: {label} timestamp or artifact key is unsupported")
                return None
            run_ids.add(raw["runId"])
            projected.append(copy.deepcopy(raw))
        return projected
    if profile_id == "identity-ledger-v1-string":
        required = {
            "schemaVersion", "runId", "workItem", "role", "executionRole",
            "status", "gate", "scope", "evidence", "startedAt", "updatedAt",
        }
        if not raws:
            fail(errors, "WI-LEDGER-LEGACY-PROFILE-UNSUPPORTED: identity ledger is empty")
            return None
        run_ids: set[str] = set()
        projected: list[dict] = []
        for ordinal, raw in enumerate(raws, start=1):
            label = f"identity-ledger-v1-string raw event {ordinal}"
            if not _strict_shape(raw, required, ALLOWED_FIELDS, errors, label):
                fail(
                    errors,
                    f"WI-LEDGER-LEGACY-PROFILE-UNSUPPORTED: {label} shape is unsupported",
                )
                return None
            run_id = raw.get("runId")
            scalar_fields = (
                "workItem", "role", "executionRole", "status", "gate",
                "scope", "startedAt", "updatedAt",
            )
            if (
                raw.get("schemaVersion") != "1.0"
                or not isinstance(run_id, str)
                or not run_id.strip()
                or len(run_id) < MIN_LENGTHS["runId"]
                or run_id in run_ids
                or any(
                    not isinstance(raw.get(field), str) or not raw[field].strip()
                    for field in scalar_fields
                )
                or not isinstance(raw.get("evidence"), list)
                or (
                    "artifact" in raw
                    and raw.get("artifact") is not None
                    and not isinstance(raw.get("artifact"), str)
                )
            ):
                fail(
                    errors,
                    f"WI-LEDGER-LEGACY-PROFILE-UNSUPPORTED: {label} fields are unsupported",
                )
                return None
            run_ids.add(run_id)
            projected.append(copy.deepcopy(raw))
        return projected
    if profile_id == "canonical-v0-shape":
        if len(raws) != 1:
            _projection_fail(errors, "topology", "canonical-v0-shape requires exactly one raw line")
            return None
        raw = raws[0]
        required = {"runId", "workItem", "role", "executionRole", "status", "gate", "scope", "evidence", "started", "updated"}
        allowed = required | {
            "artifact", "lane", "eventKind", "findingClass", "scratchEvidence", "launchRunId",
        }
        if not _strict_shape(raw, required, allowed, errors, "canonical-v0-shape raw event"):
            return None
        if not isinstance(raw["role"], str):
            _projection_fail(errors, "profile", "canonical-v0-shape role must be a string")
            return None
        role = _LEGACY_ROLE_MAP.get(raw["role"], raw["role"])
        execution_role = _LEGACY_EXECUTION_ROLE_MAP.get(raw["executionRole"])
        if role not in {"lead", "analyst", "qa-engineer", "architect", "planner"} or execution_role is None:
            _projection_fail(errors, "profile", "canonical-v0-shape role mapping is not closed")
            return None
        if not all(isinstance(raw.get(key), str) and raw[key].strip() for key in required):
            _projection_fail(errors, "replacement", "canonical-v0-shape requires non-empty scalar fields")
            return None
        if raw["status"] not in STATUS_VALUES or raw["gate"] not in GATE_VALUES:
            _projection_fail(errors, "profile", "canonical-v0-shape status or gate is unsupported")
            return None
        projected = {
            "schemaVersion": 2, "runId": raw["runId"], "workItem": raw["workItem"], "role": role,
            "executionRole": execution_role, "status": raw["status"], "gate": raw["gate"],
            "scope": [raw["scope"]], "evidence": [{"kind": "manual-check", "ref": raw["evidence"]}],
            "startedAt": raw["started"], "updatedAt": raw["updated"],
        }
        for key in ("artifact", "lane", "eventKind", "findingClass", "scratchEvidence", "launchRunId"):
            if key in raw:
                projected[key] = raw[key]
        return [projected]
    if profile_id == "attempt-pair-v0":
        if len(raws) != 2:
            _projection_fail(errors, "topology", "attempt-pair-v0 requires both raw lines atomically")
            return None
        allowed = {"attemptId", "state", "role", "task", "scope", "evidence", "artifact", "started", "updated"}
        required = {"attemptId", "state", "role", "task", "scope", "evidence", "started", "updated"}
        if any(not _strict_shape(raw, required, allowed, errors, "attempt-pair-v0 raw event") for raw in raws):
            return None
        if raws[0]["attemptId"] != raws[1]["attemptId"] or raws[0]["state"] not in {"pending", "running"} or raws[1]["state"] not in {"completed", "interrupted"}:
            _projection_fail(errors, "topology", "attempt-pair-v0 requires one ordered attempt and exact raw outcome")
            return None
        if not isinstance(raws[0]["role"], str) or not isinstance(raws[1]["role"], str):
            _projection_fail(errors, "profile", "attempt-pair-v0 role must be a string")
            return None
        role = _LEGACY_ROLE_MAP.get(raws[0]["role"], raws[0]["role"])
        if role not in {"lead", "analyst", "qa-engineer", "architect", "planner"} or raws[1]["role"] != raws[0]["role"]:
            _projection_fail(errors, "profile", "attempt-pair-v0 role mapping is not closed")
            return None
        prefix = f"legacy-attempt-{raws[0]['attemptId']}"
        return [
            {"schemaVersion": 2, "runId": f"{prefix}-start", "workItem": item.name, "role": role, "executionRole": "main", "status": "running", "gate": "none", "scope": [raws[0]["scope"]], "evidence": [{"kind": "manual-check", "ref": raws[0]["evidence"]}], "startedAt": raws[0]["started"], "updatedAt": raws[0]["updated"]},
            {"schemaVersion": 2, "runId": f"{prefix}-outcome", "workItem": item.name, "role": role, "executionRole": "main", "status": "completed" if raws[1]["state"] == "completed" else "cancelled", "gate": "none", "scope": [raws[1]["scope"]], "evidence": [{"kind": "manual-check", "ref": raws[1]["evidence"]}], "startedAt": raws[1]["started"], "updatedAt": raws[1]["updated"]},
        ]
    if profile_id == "review-summary-v0":
        if len(raws) != 1:
            _projection_fail(errors, "topology", "review-summary-v0 requires exactly one raw line")
            return None
        raw = raws[0]
        required = {"stage", "role", "task", "artifact", "result", "timestamp"}
        if not _strict_shape(raw, required, required | {"evidence"}, errors, "review-summary-v0 raw event"):
            return None
        if not isinstance(raw["role"], str):
            _projection_fail(errors, "profile", "review-summary-v0 role must be a string")
            return None
        role = _LEGACY_ROLE_MAP.get(raw["role"], raw["role"])
        result = raw["result"]
        if role not in {"qa-engineer", "architect", "analyst"} or result not in {"PASS", "REVISE"}:
            _projection_fail(errors, "profile", "review-summary-v0 role/result mapping is not closed")
            return None
        root = repo_root_for(item)
        try:
            artifact = confine_legacy_projection_path(
                root if root is not None else Path(),
                (item.relative_to(root).as_posix() + "/" + raw["artifact"]) if root is not None and isinstance(raw.get("artifact"), str) else "",
                prefix=("work-items",), leaf_kind="file" if result == "PASS" else None,
                allow_missing_leaf=result == "PASS",
            )
        except (ValueError, TypeError):
            _projection_fail(errors, "identity", "review-summary-v0 artifact is outside the owning work item")
            return None
        if artifact.parent != item and item not in artifact.parents:
            _projection_fail(errors, "identity", "review-summary-v0 artifact is outside the owning work item")
            return None
        artifact_digest = entry.get("artifactSha256")
        if result == "PASS" and (not artifact.is_file() or not isinstance(artifact_digest, str) or digest_file(artifact) != artifact_digest):
            _projection_fail(errors, "digest", "review-summary-v0 PASS requires existing exact artifact digest")
            return None
        return [{"schemaVersion": 2, "runId": f"legacy-review-{hashlib.sha256(raw['task'].encode('utf-8')).hexdigest()[:16]}", "workItem": item.name, "role": role, "executionRole": "main", "status": "completed" if result == "PASS" else "revise", "gate": result, "scope": [raw["stage"]], "evidence": [{"kind": "artifact", "ref": raw["artifact"]}], "artifact": raw["artifact"], "startedAt": raw["timestamp"], "updatedAt": raw["timestamp"]}]
    _projection_fail(errors, "profile", f"unsupported projection profile {profile_id!r}")
    return None


def digest_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def project_manifest_bound_legacy_ledger_projections(
    events: list[dict], raw_metadata: list[dict[str, object]], item: Path,
    selected_ledger: Path, ledger_bytes: bytes,
    manifest_blobs: dict[str, bytes] | None = None,
    registry_bytes: bytes | None = None,
    validated_h1_partition: tuple[
        str, str, str, str, tuple[tuple[int, str], ...]
    ] | None = None,
    projection_profiles_out: dict[int, tuple[str, int]] | None = None,
) -> tuple[list[dict], dict[str, int], list[str]]:
    """Read verified immutable legacy rows through closed shape-only profiles."""
    counters = {"manifest-apply": 0, "manifest-revoke": 0, "manifest-projected": 0}
    errors: list[str] = []
    candidate_input = manifest_blobs is not None or registry_bytes is not None
    if validated_h1_partition is not None and candidate_input:
        fail(
            errors,
            "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: validated H1 partition cannot be combined with caller-supplied legacy projection inputs",
        )
        return events, counters, errors
    if not candidate_input and repo_root_for(item) is None:
        return events, counters, errors
    target = _projection_target_identity(item, selected_ledger, errors)
    if target is None:
        return events, counters, errors
    root, relative_item = target
    work_items = root / "work-items"
    manifests = work_items / LEGACY_PROJECTION_MANIFEST_DIR
    registry = work_items / LEGACY_PROJECTION_REGISTRY
    owned_registry_rows: dict[int, str] = {}
    if validated_h1_partition is not None:
        (
            excluded_path,
            excluded_sha256,
            excluded_registry_path,
            excluded_registry_sha256,
            excluded_rows,
        ) = validated_h1_partition
        excluded_parts = PurePosixPath(excluded_path).parts
        if (
            len(excluded_parts) != 3
            or excluded_parts[:2]
            != ("work-items", LEGACY_PROJECTION_MANIFEST_DIR)
            or Path(excluded_parts[2]).name != excluded_parts[2]
            or not excluded_parts[2].endswith(".json")
            or SHA256_RE.fullmatch(excluded_sha256) is None
            or excluded_registry_path
            != f"work-items/{LEGACY_PROJECTION_REGISTRY}"
            or SHA256_RE.fullmatch(excluded_registry_sha256) is None
            or len(excluded_rows) not in {2, 4}
            or any(
                type(ordinal) is not int
                or ordinal < 1
                or SHA256_RE.fullmatch(row_sha256) is None
                for ordinal, row_sha256 in excluded_rows
            )
            or tuple(sorted(excluded_rows)) != excluded_rows
            or len({ordinal for ordinal, _digest in excluded_rows})
            != len(excluded_rows)
        ):
            fail(
                errors,
                "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: validated H1 projection partition is unsafe",
            )
            return events, counters, errors
    if candidate_input and (manifest_blobs is None or registry_bytes is None):
        _projection_fail(errors, "manifest", "candidate projection requires both manifest blobs and registry bytes")
        return events, counters, errors
    if not candidate_input:
        try:
            manifests = confine_legacy_projection_path(
                root, f"work-items/{LEGACY_PROJECTION_MANIFEST_DIR}", prefix=("work-items",), allow_missing_leaf=True,
                failure_id="WI-LEDGER-MIGRATION-MANIFEST-INVALID",
            )
            registry = confine_legacy_projection_path(
                root, f"work-items/{LEGACY_PROJECTION_REGISTRY}", prefix=("work-items",), allow_missing_leaf=True,
                failure_id="WI-LEDGER-MIGRATION-COMMIT-INDETERMINATE",
            )
        except ValueError as exc:
            _projection_fail(errors, "identity", f"projection live input is unsafe: {exc}")
            return events, counters, errors
        if not manifests.exists() and not registry.exists():
            return events, counters, errors
        if not manifests.is_dir() or not registry.is_file() or _is_link_or_reparse(manifests) or _is_link_or_reparse(registry):
            _projection_fail(errors, "manifest", "projection manifest directory or registry is missing or unsafe")
            return events, counters, errors
    ledger = root.joinpath(*PurePosixPath(relative_item).parts, "agent-runs.jsonl")
    if candidate_input:
        assert manifest_blobs is not None and registry_bytes is not None
        manifest_inputs: list[tuple[str, bytes, str]] = []
        for name, raw in manifest_blobs.items():
            if not isinstance(name, str) or Path(name).name != name or not name.endswith(".json") or not isinstance(raw, bytes):
                _projection_fail(errors, "manifest", "candidate manifest blobs require safe json filenames and bytes")
                continue
            manifest_inputs.append((name, raw, f"candidate:{name}"))
        registry_lines = registry_bytes.splitlines(keepends=True)
        registry_source = "candidate:legacy-ledger-projections.jsonl"
    else:
        try:
            registry_raw = registry.read_bytes()
            registry_lines = registry_raw.splitlines(keepends=True)
            manifest_inputs = [(path.name, None, str(path)) for path in sorted(manifests.iterdir())]
        except OSError as exc:
            _projection_fail(errors, "manifest", f"cannot read projection input: {exc}")
            return events, counters, errors
        registry_source = str(registry)
        if validated_h1_partition is not None:
            if (
                registry.relative_to(root).as_posix()
                != validated_h1_partition[2]
                or hashlib.sha256(registry_raw).hexdigest()
                != validated_h1_partition[3]
            ):
                fail(
                    errors,
                    "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: validated H1 registry snapshot differs",
                )
                return events, counters, errors
            owned_registry_rows = dict(validated_h1_partition[4])
    manifest_by_id: dict[str, tuple[dict, bytes]] = {}
    excluded_matches = 0
    for name, raw, source in manifest_inputs:
        path = manifests / name
        if not candidate_input:
            try:
                path = confine_legacy_projection_path(
                    root, f"work-items/{LEGACY_PROJECTION_MANIFEST_DIR}/{name}",
                    prefix=("work-items", LEGACY_PROJECTION_MANIFEST_DIR), leaf_kind="file",
                    failure_id="WI-LEDGER-MIGRATION-MANIFEST-INVALID",
                )
            except ValueError as exc:
                _projection_fail(errors, "manifest", f"unsafe manifest path {name}: {exc}")
                continue
            if path.suffix != ".json":
                _projection_fail(errors, "manifest", f"unsafe manifest path {name}")
                continue
            raw = path.read_bytes()
        assert isinstance(raw, bytes)
        if validated_h1_partition is not None:
            relative_path = path.relative_to(root).as_posix()
            if (
                relative_path == validated_h1_partition[0]
                and hashlib.sha256(raw).hexdigest() == validated_h1_partition[1]
            ):
                excluded_matches += 1
                continue
        manifest = _projection_json_object(raw, source, errors)
        required = {"schemaVersion", "manifestId", "profiles", "entries"}
        if manifest is None or not _strict_shape(manifest, required, required, errors, f"manifest {name}"):
            continue
        if manifest["schemaVersion"] != 1 or not isinstance(manifest["manifestId"], str) or name != f"{manifest['manifestId']}.json":
            _projection_fail(errors, "manifest", f"manifest identity does not match create-only filename {name}")
            continue
        if manifest["manifestId"] in manifest_by_id:
            _projection_fail(errors, "manifest", f"duplicate manifestId {manifest['manifestId']}")
            continue
        profile_keys: set[tuple[str, int]] = set()
        manifest_valid = isinstance(manifest["profiles"], list) and isinstance(manifest["entries"], list)
        if not manifest_valid:
            _projection_fail(errors, "manifest", f"manifest {name} profiles and entries must be arrays")
            continue
        for profile_row in manifest["profiles"]:
            if not _strict_shape(profile_row, {"profileId", "profileVersion"}, {"profileId", "profileVersion"}, errors, f"manifest {name} profile"):
                manifest_valid = False
                continue
            key = _projection_profile_key(profile_row["profileId"], profile_row["profileVersion"], errors, f"manifest {name}")
            if key is None:
                manifest_valid = False
                continue
            if key not in LEGACY_PROJECTION_PROFILE_REGISTRY:
                _projection_fail(errors, "profile", f"manifest {name} names unsupported profile {key!r}")
                manifest_valid = False
            elif key in profile_keys:
                _projection_fail(errors, "manifest", f"manifest {name} repeats profile {key!r}")
                manifest_valid = False
            profile_keys.add(key)
        entry_ids: set[str] = set()
        entry_required = {"entryId", "profileId", "profileVersion", "workItem", "ledgerPath", "ledgerSha256", "rawLineOrdinals", "rawLineSha256", "projectedEvents", "projectedEventSha256"}
        for entry in manifest["entries"]:
            if not _strict_shape(entry, entry_required, entry_required | {"artifactSha256"}, errors, f"manifest {name} entry"):
                manifest_valid = False
                continue
            entry_key = _projection_profile_key(entry["profileId"], entry["profileVersion"], errors, f"manifest {name} entry")
            entry_id = entry["entryId"]
            if entry_key is None or not isinstance(entry_id, str) or entry_id in entry_ids or entry_key not in profile_keys:
                _projection_fail(errors, "manifest", f"manifest {name} entry identity/profile binding is invalid")
                manifest_valid = False
                continue
            entry_ids.add(entry_id)
        if not manifest_valid:
            continue
        manifest_by_id[manifest["manifestId"]] = (manifest, raw)
    if validated_h1_partition is not None and excluded_matches != 1:
        fail(
            errors,
            "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: validated H1 manifest partition did not match exactly once",
        )
        return events, counters, errors
    active: dict[tuple[str, int], tuple[dict, bytes, dict]] = {}
    operation_ids: set[str] = set()
    apply_lines: dict[str, tuple[tuple[str, int], bytes]] = {}
    seen_group_ids: set[str] = set()
    current_group_id: str | None = None
    history_groups: dict[str, list[dict]] = {}
    if any(
        ordinal > len(registry_lines)
        or hashlib.sha256(registry_lines[ordinal - 1]).hexdigest() != row_sha256
        for ordinal, row_sha256 in owned_registry_rows.items()
    ):
        fail(
            errors,
            "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: validated H1 registry row partition differs",
        )
        return events, counters, errors
    for ordinal, physical in enumerate(registry_lines, start=1):
        if ordinal in owned_registry_rows:
            continue
        record = _projection_json_object(physical.rstrip(b"\r\n"), f"{registry_source}:{ordinal}", errors)
        required = {"schemaVersion", "operationId", "state", "profileId", "profileVersion", "manifestId", "manifestSha256", "manifestEntryId", "workItem", "ledgerPath", "ledgerSha256", "rawLineOrdinal", "rawLineSha256", "projectedEvent", "projectedEventSha256", "recordedAt"}
        if record is None:
            continue
        version = record.get("schemaVersion")
        if version == 1:
            allowed = required | {"revokeOfOperationId", "revokeOfRecordSha256"}
        elif version == 2:
            required = required | {"operationGroupId", "groupMemberIndex", "groupMemberCount"}
            allowed = required | {"revokeOfOperationId", "revokeOfRecordSha256", "revokeOfOperationGroupId"}
        else:
            _projection_fail(errors, "manifest", f"projection registry line {ordinal} schemaVersion is unsupported")
            continue
        if not _strict_shape(record, required, allowed, errors, f"projection registry line {ordinal}"):
            continue
        record = dict(record)
        if version == 1:
            # Backward-compatible singleton only; a legacy multi-row group was
            # never published and cannot be inferred from a string prefix.
            record.update({"operationGroupId": record["operationId"], "groupMemberIndex": 1, "groupMemberCount": 1})
        elif (
            not isinstance(record["operationGroupId"], str)
            or not isinstance(record["groupMemberIndex"], int)
            or not isinstance(record["groupMemberCount"], int)
            or record["groupMemberIndex"] < 1
            or record["groupMemberIndex"] > record["groupMemberCount"]
        ):
            _projection_fail(errors, "topology", f"projection registry line {ordinal} group metadata is invalid")
            continue
        record["_registryOrdinal"] = ordinal
        group_key = record["operationGroupId"].casefold()
        if current_group_id != group_key:
            if group_key in seen_group_ids:
                _projection_fail(errors, "topology", f"projection group {record['operationGroupId']} is reused in complete history")
                continue
            seen_group_ids.add(group_key)
            current_group_id = group_key
        history_groups.setdefault(group_key, []).append(record)
        if not isinstance(record["operationId"], str) or record["operationId"] in operation_ids:
            _projection_fail(errors, "topology", f"duplicate or invalid operationId at registry line {ordinal}")
            continue
        operation_ids.add(record["operationId"])
        profile = _projection_profile_key(record["profileId"], record["profileVersion"], errors, f"registry line {ordinal}")
        if profile is None or profile not in LEGACY_PROJECTION_PROFILE_REGISTRY:
            _projection_fail(errors, "profile", f"registry line {ordinal} names unsupported profile")
            continue
        if not isinstance(record["manifestId"], str):
            _projection_fail(errors, "manifest", f"registry line {ordinal} manifestId must be a string")
            continue
        manifest_pair = manifest_by_id.get(record["manifestId"])
        if manifest_pair is None or record["manifestSha256"] != hashlib.sha256(manifest_pair[1]).hexdigest():
            _projection_fail(errors, "manifest", f"registry line {ordinal} manifest digest mismatch")
            continue
        manifest, _ = manifest_pair
        entries = [entry for entry in manifest.get("entries", []) if isinstance(entry, dict) and entry.get("entryId") == record["manifestEntryId"]]
        if len(entries) != 1:
            _projection_fail(errors, "identity", f"registry line {ordinal} does not bind one manifest entry")
            continue
        entry = entries[0]
        entry_required = {"entryId", "profileId", "profileVersion", "workItem", "ledgerPath", "ledgerSha256", "rawLineOrdinals", "rawLineSha256", "projectedEvents", "projectedEventSha256"}
        if not _strict_shape(entry, entry_required, entry_required | {"artifactSha256"}, errors, f"manifest entry {record['manifestEntryId']}"):
            continue
        if any(record.get(key) != entry.get(key) for key in ("profileId", "profileVersion", "workItem", "ledgerPath", "ledgerSha256")):
            _projection_fail(errors, "identity", f"registry line {ordinal} differs from manifest target")
            continue
        profile_rows = [
            row for row in manifest.get("profiles", [])
            if isinstance(row, dict) and row == {"profileId": entry["profileId"], "profileVersion": entry["profileVersion"]}
        ]
        if len(profile_rows) != 1:
            _projection_fail(errors, "profile", f"manifest entry {entry['entryId']} does not bind one closed profile")
            continue
        if record["workItem"] != item.relative_to(root).as_posix() or record["ledgerPath"] != ledger.relative_to(root).as_posix():
            continue
        if record["ledgerSha256"] != hashlib.sha256(ledger_bytes).hexdigest():
            _projection_fail(errors, "ledger", f"registry line {ordinal} ledger digest drift")
            raw_ordinal = record.get("rawLineOrdinal")
            raw_lines = ledger_bytes.splitlines(keepends=True)
            if not isinstance(raw_ordinal, int) or raw_ordinal < 1 or raw_ordinal > len(raw_lines) or hashlib.sha256(raw_lines[raw_ordinal - 1]).hexdigest() != record.get("rawLineSha256"):
                _projection_fail(errors, "digest", f"registry line {ordinal} raw physical line digest drift")
            continue
        raw_ordinals = entry["rawLineOrdinals"]
        raw_digests = entry["rawLineSha256"]
        projected_events = entry["projectedEvents"]
        projected_digests = entry["projectedEventSha256"]
        if not all(isinstance(value, list) for value in (raw_ordinals, raw_digests, projected_events, projected_digests)) or not (len(raw_ordinals) == len(raw_digests) == len(projected_events) == len(projected_digests)):
            _projection_fail(errors, "manifest", f"manifest entry {entry['entryId']} has non-parallel bindings")
            continue
        if (
            not raw_ordinals
            or any(type(value) is not int or value < 1 for value in raw_ordinals)
            or len(set(raw_ordinals)) != len(raw_ordinals)
            or any(not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None for value in (*raw_digests, *projected_digests))
            or any(not isinstance(value, dict) for value in projected_events)
        ):
            _projection_fail(errors, "manifest", f"manifest entry {entry['entryId']} bindings are not one unique typed set")
            continue
        if version == 1 and len(raw_ordinals) != 1:
            _projection_fail(errors, "topology", f"legacy v1 projection line {ordinal} cannot infer multi-row membership")
            continue
        if version == 2:
            expected_ids = [
                record["operationGroupId"] if len(raw_ordinals) == 1 else "m:" + hashlib.sha256(
                    json.dumps([record["operationGroupId"], index, len(raw_ordinals)], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                ).hexdigest()
                for index in range(1, len(raw_ordinals) + 1)
            ]
            member_index = record["groupMemberIndex"] - 1
            if (
                record["groupMemberCount"] != len(raw_ordinals)
                or record["operationId"] != expected_ids[member_index]
            ):
                _projection_fail(errors, "topology", f"projection registry line {ordinal} group member identity differs")
                continue
        try:
            raw_index = raw_ordinals.index(record["rawLineOrdinal"])
        except ValueError:
            _projection_fail(errors, "identity", f"registry line {ordinal} raw ordinal is not manifest-bound")
            continue
        if raw_index >= len(raw_digests) or raw_index >= len(projected_events) or raw_index >= len(projected_digests) or record["rawLineSha256"] != raw_digests[raw_index] or record["projectedEvent"] != projected_events[raw_index] or record["projectedEventSha256"] != projected_digests[raw_index] or hashlib.sha256(_canonical_projection_bytes(record["projectedEvent"])).hexdigest() != record["projectedEventSha256"]:
            _projection_fail(errors, "digest", f"registry line {ordinal} target or projected digest mismatch")
            continue
        if record["state"] == "revoke":
            target = record.get("revokeOfOperationId")
            applied = apply_lines.get(target) if isinstance(target, str) else None
            raw_key = (record["ledgerPath"], record["rawLineOrdinal"])
            active_row = active.get(raw_key)
            if applied is None or active_row is None or record.get("revokeOfRecordSha256") != hashlib.sha256(applied[1]).hexdigest() or applied[0] != raw_key or active_row[0].get("operationId") != target:
                _projection_fail(errors, "topology", f"registry line {ordinal} revoke is not bound to its exact apply line")
                continue
            if version == 2 and record.get("revokeOfOperationGroupId") != active_row[0].get("operationGroupId"):
                _projection_fail(errors, "topology", f"registry line {ordinal} revoke group does not bind its apply group")
                continue
            active.pop(raw_key)
            counters["manifest-revoke"] += 1
            continue
        if record["state"] != "apply":
            _projection_fail(errors, "manifest", f"registry line {ordinal} has invalid apply/revoke state")
            continue
        raw_key = (record["ledgerPath"], record["rawLineOrdinal"])
        if raw_key in active:
            _projection_fail(errors, "topology", f"registry line {ordinal} creates more than one active projection for a raw line")
            continue
        active[raw_key] = (record, physical, entry)
        apply_lines[record["operationId"]] = (raw_key, physical)
        counters["manifest-apply"] += 1
    for group_key, members in history_groups.items():
        first = members[0]
        count = first["groupMemberCount"]
        if (
            len(members) != count
            or [member["groupMemberIndex"] for member in members] != list(range(1, count + 1))
            or [member["_registryOrdinal"] for member in members] != list(range(members[0]["_registryOrdinal"], members[0]["_registryOrdinal"] + count))
            or any(
                member["state"] != first["state"]
                or member["manifestId"] != first["manifestId"]
                or member["manifestEntryId"] != first["manifestEntryId"]
                or member["groupMemberCount"] != count
                for member in members
            )
        ):
            _projection_fail(errors, "topology", f"projection group {first['operationGroupId']} is not one complete ordered historical group")
            continue
        if first["state"] == "revoke" and (
            any(member.get("revokeOfOperationGroupId") != first.get("revokeOfOperationGroupId") for member in members)
            or any(member.get("revokeOfOperationId") is None for member in members)
        ):
            _projection_fail(errors, "topology", f"projection revoke group {first['operationGroupId']} has inconsistent apply binding")
    lines = ledger_bytes.splitlines(keepends=True)
    replacement_by_line: dict[int, dict] = {}
    profiles_by_line: dict[int, tuple[str, int]] = {}
    entries_active: dict[tuple[str, str], list[tuple[dict, dict]]] = {}
    for (_, raw_ordinal), (record, _, entry) in active.items():
        entries_active.setdefault((record["manifestId"], record["manifestEntryId"]), []).append((record, entry))
        if not isinstance(raw_ordinal, int) or raw_ordinal < 1 or raw_ordinal > len(lines):
            _projection_fail(errors, "identity", "active projection raw ordinal is outside ledger")
            continue
        if hashlib.sha256(lines[raw_ordinal - 1]).hexdigest() != record["rawLineSha256"]:
            _projection_fail(errors, "digest", f"raw physical line digest drift at ordinal {raw_ordinal}")
    groups_active: dict[str, list[tuple[dict, dict]]] = {}
    for bindings in entries_active.values():
        for binding in bindings:
            groups_active.setdefault(binding[0]["operationGroupId"], []).append(binding)
    for group_id, bindings in groups_active.items():
        first_record, first_entry = bindings[0]
        count = first_record["groupMemberCount"]
        if (
            len(bindings) != count
            or {record["groupMemberIndex"] for record, _entry in bindings} != set(range(1, count + 1))
            or sorted(record["_registryOrdinal"] for record, _entry in bindings) != list(range(min(record["_registryOrdinal"] for record, _entry in bindings), min(record["_registryOrdinal"] for record, _entry in bindings) + count))
            or any(
                record["state"] != first_record["state"]
                or record["manifestId"] != first_record["manifestId"]
                or record["manifestEntryId"] != first_record["manifestEntryId"]
                or record["groupMemberCount"] != count
                for record, _entry in bindings
            )
        ):
            _projection_fail(errors, "topology", f"projection group {group_id} is partial or inconsistent")
            continue
        ordered = sorted(bindings, key=lambda pair: pair[0]["groupMemberIndex"])
        if [record["rawLineOrdinal"] for record, _entry in ordered] != first_entry["rawLineOrdinals"]:
            _projection_fail(errors, "topology", f"projection group {group_id} ordinal order differs from its manifest entry")
    for (_, entry_id), bindings in entries_active.items():
        entry = bindings[0][1]
        if len(bindings) != len(entry["rawLineOrdinals"]):
            _projection_fail(errors, "topology", f"manifest entry {entry_id} is only partially active")
            continue
        raws: list[dict] = []
        for raw_ordinal in entry["rawLineOrdinals"]:
            try:
                raw_event = _projection_json_object(lines[raw_ordinal - 1].rstrip(b"\r\n"), f"{ledger}:{raw_ordinal}", errors)
            except IndexError:
                raw_event = None
            if raw_event is None:
                _projection_fail(errors, "identity", f"manifest entry {entry_id} raw line is unavailable")
                break
            raws.append(raw_event)
        if len(raws) != len(entry["rawLineOrdinals"]):
            continue
        profile = _projection_profile_key(entry["profileId"], entry["profileVersion"], errors, f"manifest entry {entry_id}")
        if profile is None:
            continue
        calculated = _profile_projection(profile, raws, item, entry, errors)
        if calculated is None or calculated != entry["projectedEvents"]:
            _projection_fail(errors, "replacement", f"manifest entry {entry_id} projected event is not deterministic")
            continue
        if any(
            "closesRunIds" in event
            or event.get("gate") == "PASS" and raw.get("gate") == "REVISE"
            or event.get("eventKind") == "terminal" and raw.get("eventKind") != "terminal"
            for event, raw in zip(calculated, raws)
        ):
            _projection_fail(errors, "settlement", f"manifest entry {entry_id} crosses the settlement boundary")
            continue
        for raw_ordinal, projected in zip(entry["rawLineOrdinals"], calculated):
            replacement_by_line[raw_ordinal] = projected
            profiles_by_line[raw_ordinal] = profile
            counters["manifest-projected"] += 1
    effective = [
        replacement_by_line.get(metadata.get("line"), event)
        for event, metadata in zip(events, raw_metadata)
    ]
    if projection_profiles_out is not None and not errors:
        projection_profiles_out.update(profiles_by_line)
    return effective, counters, errors


def _project_manifest_rows(
    rows: tuple[LedgerProjectionRowV1, ...],
    item: Path,
    selected_ledger: Path,
    ledger_bytes: bytes,
    *,
    manifest_blobs: dict[str, bytes] | None = None,
    registry_bytes: bytes | None = None,
    validated_h1_partition: tuple[
        str, str, str, str, tuple[tuple[int, str], ...]
    ] | None = None,
) -> tuple[tuple[LedgerProjectionRowV1, ...], dict[str, int], list[str]]:
    """Apply the existing manifest owner while retaining physical row identity."""
    events = _row_events(rows)
    profiles_by_line: dict[int, tuple[str, int]] = {}
    projected, counters, errors = project_manifest_bound_legacy_ledger_projections(
        events, _row_metadata(rows), item, selected_ledger, ledger_bytes,
        manifest_blobs=manifest_blobs,
        registry_bytes=registry_bytes,
        validated_h1_partition=validated_h1_partition,
        projection_profiles_out=profiles_by_line,
    )
    if len(projected) != len(rows):
        _projection_fail(errors, "identity", "manifest projection changed ledger cardinality")
        return rows, counters, errors
    return (
        tuple(
            row if event is row.event else LedgerProjectionRowV1(
                copy.deepcopy(event), row.raw_line_ordinal, row.raw_line_sha256,
                row.raw_event_sha256, "manifest-projected",
                projection_profile=profiles_by_line.get(row.raw_line_ordinal),
            )
            for row, event in zip(rows, projected)
        ),
        counters,
        errors,
    )


def validate_manifest_bound_irrecoverable_disposition(
    disposition: object, archive_identity: str, archive_item: Path
) -> list[str]:
    """Validate a read-only exact archived-artifact disposition; never applies one."""
    errors: list[str] = []
    required = {"schemaVersion", "archiveIdentity", "workItem", "missingPath", "disposition", "expectedDigest", "searchReceipt", "survivingArtifacts", "approvedBy", "approvedAt"}
    if not _strict_shape(disposition, required, required, errors, "irrecoverable disposition"):
        return errors
    assert isinstance(disposition, dict)
    if not isinstance(archive_identity, str) or not archive_identity.strip() or disposition["schemaVersion"] != 1 or disposition["archiveIdentity"] != archive_identity or disposition["disposition"] != "irrecoverable" or disposition["expectedDigest"] != "unknown":
        _projection_fail(errors, "manifest", "irrecoverable disposition must bind exact archive identity and unknown digest")
    if not isinstance(disposition["missingPath"], str) or not disposition["missingPath"].strip() or "*" in disposition["missingPath"] or not _safe_repo_relative(disposition["missingPath"]):
        _projection_fail(errors, "manifest", "irrecoverable disposition requires one exact missing path")
    if not isinstance(disposition["workItem"], str) or not disposition["workItem"].startswith("work-items/archive/"):
        _projection_fail(errors, "manifest", "irrecoverable disposition requires an exact archived work-item")
    else:
        root = repo_root_for(archive_item)
        expected = archive_item.relative_to(root).as_posix() if root is not None else None
        try:
            confined_archive = confine_legacy_projection_path(
                root if root is not None else Path(), disposition["workItem"], prefix=("work-items", "archive"), leaf_kind="directory"
            )
        except ValueError:
            confined_archive = None
        if expected != disposition["workItem"] or confined_archive != archive_item or "archive" not in archive_item.parts:
            _projection_fail(errors, "identity", "irrecoverable disposition work-item does not bind the observed archive")
    try:
        missing = confine_legacy_projection_path(
            root if 'root' in locals() and root is not None else Path(),
            (archive_item.relative_to(root).as_posix() + "/" + disposition["missingPath"]) if 'root' in locals() and root is not None and isinstance(disposition["missingPath"], str) else "",
            prefix=("work-items", "archive"), allow_missing_leaf=True,
        )
    except (ValueError, TypeError):
        missing = None
        _projection_fail(errors, "identity", "irrecoverable disposition missing path is unsafe")
    if missing is not None and missing.exists():
        _projection_fail(errors, "identity", "irrecoverable disposition missing path exists in observed archive")
    if not isinstance(disposition["searchReceipt"], str) or not disposition["searchReceipt"].strip() or not isinstance(disposition["approvedBy"], str) or not disposition["approvedBy"].strip() or not isinstance(disposition["approvedAt"], str) or _STRICT_UTC_RE.fullmatch(disposition["approvedAt"]) is None:
        _projection_fail(errors, "manifest", "irrecoverable disposition requires audit evidence and strict approval timestamp")
    artifacts = disposition["survivingArtifacts"]
    if not isinstance(artifacts, list) or not artifacts or any(not isinstance(row, dict) or set(row) != {"path", "sha256"} or not isinstance(row["path"], str) or not _safe_repo_relative(row["path"]) or not isinstance(row["sha256"], str) or SHA256_RE.fullmatch(row["sha256"]) is None for row in artifacts):
        _projection_fail(errors, "manifest", "irrecoverable disposition requires exact canonical surviving artifacts")
    elif all(isinstance(row, dict) and isinstance(row.get("path"), str) and isinstance(row.get("sha256"), str) for row in artifacts):
        for row in artifacts:
            try:
                path = confine_legacy_projection_path(
                    root if 'root' in locals() and root is not None else Path(),
                    (archive_item.relative_to(root).as_posix() + "/" + row["path"]) if 'root' in locals() and root is not None else "",
                    prefix=("work-items", "archive"), leaf_kind="file",
                )
            except ValueError:
                _projection_fail(errors, "identity", f"irrecoverable disposition surviving artifact is unsafe: {row['path']}")
                continue
            if digest_file(path) != row["sha256"]:
                _projection_fail(errors, "digest", f"irrecoverable disposition surviving artifact is not exact: {row['path']}")
    return errors


def archived_ledger_identity(work_item: str, ledger_sha256: str) -> str:
    """Portable archive identity: only immutable repository-relative facts enter it."""
    return hashlib.sha256(
        b"orchestrarium-archive-v1\0"
        + work_item.encode("utf-8")
        + b"\0"
        + ledger_sha256.encode("ascii")
    ).hexdigest()


def obligation_transfer_id(
    archive_identity: str,
    raw_line_ordinal: int,
    raw_line_sha256: str,
    raw_event_sha256: str,
    run_id: str,
) -> str:
    return hashlib.sha256(
        b"orchestrarium-obligation-v1\0"
        + archive_identity.encode("ascii") + b"\0"
        + str(raw_line_ordinal).encode("ascii") + b"\0"
        + raw_line_sha256.encode("ascii") + b"\0"
        + raw_event_sha256.encode("ascii") + b"\0"
        + run_id.encode("utf-8")
    ).hexdigest()


def _transfer_status_relation(
    item: Path, errors: list[str], *, _inputs=None, selected_status_bytes: bytes | None = None
) -> tuple[str, str] | None:
    # Supplied bytes are the caller's captured status authority. The owner
    # still verifies its physical identity/currentness independently.
    if selected_status_bytes is None:
        status = item if item.is_file() else item / "status.md"
        if not status.is_file():
            return None
    try:
        if selected_status_bytes is not None:
            if not isinstance(selected_status_bytes, bytes):
                raise ValueError("selected status capture must be bytes")
            text = selected_status_bytes.decode("utf-8", errors="strict")
        elif _inputs is not None:
            text = _inputs.read_selection(status).decode("utf-8", errors="strict")
        else:
            text = status.read_text(encoding="utf-8", errors="strict")
    except (OSError, UnicodeError) as exc:
        fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: transfer status is unreadable: {exc}")
        return None
    values: dict[str, list[str]] = {"continues": [], "obligation-transfer": []}
    for line in text.splitlines():
        match = re.fullmatch(r"\s*([A-Za-z][A-Za-z0-9 _-]*)\s*:\s*(.*?)\s*", line)
        if match and match.group(1).strip().casefold() in values:
            values[match.group(1).strip().casefold()].append(match.group(2).strip())
    if not any(values.values()):
        return None
    if any(len(values[name]) != 1 or not values[name][0] for name in values):
        fail(errors, "WI-OBLIGATION-TRANSFER-OWNER: transfer status relation is missing or duplicated")
        return None
    return values["continues"][0], values["obligation-transfer"][0]


def _transfer_receipt_candidates(root: Path, errors: list[str]) -> tuple[Path, ...]:
    archive_root = root / "work-items" / "archive"
    if not (archive_root.exists() if isinstance(archive_root, _CapturedHistoryPath) else os.path.lexists(archive_root)):
        return ()
    if _is_link_or_reparse(archive_root) or not archive_root.is_dir():
        fail(
            errors,
            "WI-OBLIGATION-TRANSFER-OWNER: transfer archive root is unavailable, linked, or a reparse point",
        )
        return ()

    def children(directory: Path) -> tuple[Path, ...]:
        try:
            return tuple(sorted(directory.iterdir(), key=lambda item: item.name.encode("utf-8")))
        except OSError as exc:
            fail(
                errors,
                f"WI-OBLIGATION-TRANSFER-OWNER: transfer archive component is unreadable: {exc}",
            )
            return ()

    candidates: list[Path] = []
    for month in children(archive_root):
        if _is_link_or_reparse(month):
            fail(
                errors,
                "WI-OBLIGATION-TRANSFER-OWNER: transfer archive component is a link or reparse point",
            )
            continue
        if not month.is_dir():
            continue
        for item in children(month):
            if _is_link_or_reparse(item):
                fail(
                    errors,
                    "WI-OBLIGATION-TRANSFER-OWNER: transfer archive component is a link or reparse point",
                )
                continue
            if not item.is_dir():
                continue
            receipt = item / "lifecycle-transition-receipt.json"
            if receipt.exists() if isinstance(receipt, _CapturedHistoryPath) else os.path.lexists(receipt):
                candidates.append(receipt)
    return tuple(candidates)


def _transfer_authority_metadata(root: Path, path: Path) -> os.stat_result:
    try:
        relative = path.relative_to(root).as_posix()
    except ValueError as exc:
        raise ValueError("transfer authority path escapes repository") from exc
    confined = confine_legacy_projection_path(
        root,
        relative,
        prefix=("work-items", "archive"),
        leaf_kind="file",
        failure_id="WI-OBLIGATION-TRANSFER-OWNER",
    )
    return confined.lstat()


def _transfer_stat_key(metadata: os.stat_result) -> tuple[int, ...]:
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_mode,
        metadata.st_size,
        getattr(metadata, "st_mtime_ns", int(metadata.st_mtime * 1_000_000_000)),
    )


def _read_transfer_authority_bytes(
    root: Path,
    path: Path,
    *,
    maximum_bytes: int | None = None,
    _inputs=None,
    require_single_link: bool = False,
    captured_snapshots_out: dict[str, object] | None = None,
    preselected_snapshot=None,
) -> bytes:
    if _inputs is not None:
        metadata = _transfer_authority_metadata(root, path)
        if maximum_bytes is not None and metadata.st_size > maximum_bytes:
            raise ValueError(f"transfer authority exceeds maximum raw length {maximum_bytes} bytes")
        raw = _inputs.read_selection(
            path,
            maximum_bytes=maximum_bytes,
            require_single_link=require_single_link,
        )
        return raw
    if isinstance(path, _CapturedHistoryPath):
        metadata = _transfer_authority_metadata(root, path)
        if maximum_bytes is not None and metadata.st_size > maximum_bytes:
            raise ValueError(f"JSON exceeds maximum raw UTF-8 length {maximum_bytes} bytes")
        snapshot = load_lifecycle_owner()._capture_file_snapshot(path.path,
            failure_id="WI-OBLIGATION-TRANSFER-OWNER", maximum_bytes=maximum_bytes,
            require_single_link=require_single_link, acquired_input=path)
        if captured_snapshots_out is not None:
            captured_snapshots_out[str(path)] = snapshot
        return snapshot.data
    observed = _transfer_authority_metadata(root, path)
    if maximum_bytes is not None and observed.st_size > maximum_bytes:
        raise ValueError(
            f"JSON exceeds maximum raw UTF-8 length {maximum_bytes} bytes"
        )
    if preselected_snapshot is None and captured_snapshots_out is not None:
        preselected_snapshot = captured_snapshots_out.get(str(path))
    if preselected_snapshot is not None:
        if preselected_snapshot.path != path:
            raise ValueError("preselected transfer snapshot path differs")
        if require_single_link and not preselected_snapshot.require_single_link:
            owner = load_lifecycle_owner()
            try:
                upgraded = owner._capture_file_snapshot(
                    path,
                    failure_id="WI-OBLIGATION-TRANSFER-DRIFT",
                    maximum_bytes=maximum_bytes,
                    require_single_link=True,
                )
            except owner.LifecycleError as exc:
                raise ValueError(f"{exc.failure_id}: {exc}") from exc
            if (upgraded.identity != preselected_snapshot.identity
                or upgraded.parent_chain != preselected_snapshot.parent_chain
                or upgraded.data != preselected_snapshot.data):
                raise ValueError("preselected transfer ledger changed while tightening link qualification")
            preselected_snapshot = upgraded
        raw = preselected_snapshot.data
        if maximum_bytes is not None and len(raw) > maximum_bytes:
            raise ValueError(f"transfer authority exceeds maximum raw length {maximum_bytes} bytes")
        if captured_snapshots_out is not None:
            captured_snapshots_out[str(path)] = preselected_snapshot
        return raw
    owner = load_lifecycle_owner()
    try:
        snapshot = owner._capture_file_snapshot(
            path,
            failure_id="WI-OBLIGATION-TRANSFER-OWNER",
            maximum_bytes=maximum_bytes,
            require_single_link=require_single_link,
        )
    except owner.LifecycleError as exc:
        raise ValueError(f"{exc.failure_id}: {exc}") from exc
    if captured_snapshots_out is not None:
        captured_snapshots_out[str(path)] = snapshot
    return snapshot.data


def _transfer_authority_sha256(
    root: Path,
    path: Path,
    *,
    maximum_bytes: int | None,
    _inputs=None,
    captured_bytes: bytes | None = None,
) -> str:
    if captured_bytes is not None:
        if not isinstance(captured_bytes, bytes):
            raise ValueError("captured transfer authority must be bytes")
        if maximum_bytes is not None and len(captured_bytes) > maximum_bytes:
            raise ValueError(
                f"transfer authority exceeds maximum raw length {maximum_bytes} bytes"
            )
        return hashlib.sha256(captured_bytes).hexdigest()
    if isinstance(path, _CapturedHistoryPath) or _inputs is not None:
        return hashlib.sha256(_read_transfer_authority_bytes(root, path, maximum_bytes=maximum_bytes,
            _inputs=_inputs)).hexdigest()
    before = _transfer_authority_metadata(root, path)
    if maximum_bytes is not None and before.st_size > maximum_bytes:
        raise ValueError(
            f"transfer authority exceeds maximum raw length {maximum_bytes} bytes"
        )
    limit = before.st_size if maximum_bytes is None else maximum_bytes
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    digest = hashlib.sha256()
    total = 0
    try:
        opened = os.fstat(descriptor)
        if _transfer_stat_key(opened) != _transfer_stat_key(before):
            raise ValueError("transfer authority descriptor identity differs")
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = -1
            while True:
                remaining = limit - total
                chunk = stream.read(
                    min(_TRANSFER_AUTHORITY_DIGEST_CHUNK_BYTES, remaining + 1)
                )
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise ValueError(
                        f"transfer authority exceeds maximum raw length {limit} bytes"
                    )
                digest.update(chunk)
            after = os.fstat(stream.fileno())
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    path_after = _transfer_authority_metadata(root, path)
    if (
        total != before.st_size
        or _transfer_stat_key(after) != _transfer_stat_key(before)
        or _transfer_stat_key(path_after) != _transfer_stat_key(before)
    ):
        raise ValueError("transfer authority changed during read")
    return digest.hexdigest()


def _transfer_receipts(
    root: Path,
    errors: list[str],
    *,
    ledger_resource_budget=None,
    _inputs=None,
    selected_source_item: Path | None = None,
    selected_operation_id: str | None = None,
    captured_ledger_bytes_out: dict[str, bytes] | None = None,
    captured_authority_bytes_out: dict[str, bytes] | None = None,
    captured_snapshots_out: dict[str, object] | None = None,
    preselected_ledger_snapshots: Mapping[str, object] | None = None,
) -> dict[str, tuple[Path, dict, Path]]:
    selected_mode = selected_source_item is not None or selected_operation_id is not None
    if selected_mode and (
        selected_source_item is None
        or not isinstance(selected_operation_id, str)
        or not selected_operation_id
    ):
        fail(errors, "WI-OBLIGATION-TRANSFER-OWNER: selected transfer source or operation is invalid")
        return {}

    candidates = _transfer_receipt_candidates(root, errors)
    if selected_mode and errors:
        return {}
    candidate_set = set(candidates)
    selected_payloads: dict[Path, dict] = {}
    selected_paths: list[Path] = []
    selected_snapshots = captured_snapshots_out if captured_snapshots_out is not None else {}

    if selected_mode:
        operation_budget = _operation_ledger_resource_budget(ledger_resource_budget)
        authority_limit = MAX_TRANSFER_RECEIPT_BYTES
        if operation_budget is not None:
            authority_limit = min(authority_limit, operation_budget.max_ledger_bytes)
        current_item = selected_source_item
        current_operation = selected_operation_id
        visited: set[tuple[str, str]] = set()
        while True:
            try:
                item_identity = current_item.relative_to(root).as_posix()
            except ValueError:
                fail(errors, "WI-OBLIGATION-TRANSFER-OWNER: selected transfer source escapes repository")
                return {}
            state = (item_identity, current_operation)
            if state in visited:
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: obligation ownership cycle at {current_operation}")
                return {}
            visited.add(state)
            receipt_path = current_item / "lifecycle-transition-receipt.json"
            try:
                receipt_bytes = _read_transfer_authority_bytes(
                    root,
                    receipt_path,
                    maximum_bytes=authority_limit,
                    _inputs=_inputs,
                    captured_snapshots_out=captured_snapshots_out,
                )
                payload = decode_json_object(
                    receipt_bytes,
                    source=str(receipt_path),
                    maximum_bytes=authority_limit,
                )
            except (OSError, ValueError) as exc:
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: transfer receipt is unreadable: {exc}")
                return {}
            if (
                payload.get("schemaVersion") != 2
                or payload.get("owner") != "mutate-work-item:archive-with-successor-v2"
                or payload.get("operationId") != current_operation
            ):
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: selected transfer receipt identity differs: {current_operation}")
                return {}
            if receipt_path not in candidate_set:
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: selected transfer receipt is not a unique archive candidate: {current_operation}")
                return {}
            selected_payloads[receipt_path] = payload
            selected_paths.append(receipt_path)
            if captured_authority_bytes_out is not None:
                captured_authority_bytes_out[str(receipt_path)] = receipt_bytes

            lifecycle = load_lifecycle_owner()
            try:
                migration_bindings = lifecycle._validate_transfer_migration_receipt_bindings(
                    root,
                    payload.get("archivePath"),
                    payload.get("migrationReceipts"),
                    failure_id="WI-OBLIGATION-TRANSFER-OWNER",
                    ledger_resource_budget=ledger_resource_budget,
                )
            except lifecycle.LifecycleError as exc:
                fail(errors, f"{exc.failure_id}: {exc}")
                return {}
            migration_limit = (
                operation_budget.max_ledger_bytes
                if operation_budget is not None else None
            )
            for binding in migration_bindings:
                wire_path = root.joinpath(*PurePosixPath(binding["path"]).parts)
                try:
                    wire_bytes = _read_transfer_authority_bytes(
                        root,
                        wire_path,
                        maximum_bytes=migration_limit,
                        _inputs=_inputs,
                        captured_snapshots_out=captured_snapshots_out,
                    )
                except (OSError, ValueError) as exc:
                    fail(errors, f"WI-OBLIGATION-TRANSFER-DRIFT: migration receipt is unavailable: {exc}")
                    return {}
                if hashlib.sha256(wire_bytes).hexdigest() != binding["sha256"]:
                    fail(errors, "WI-OBLIGATION-TRANSFER-DRIFT: migration receipt digest differs")
                    return {}
                if captured_authority_bytes_out is not None:
                    captured_authority_bytes_out[str(wire_path)] = wire_bytes

            obligations = payload.get("obligations")
            if not isinstance(obligations, list):
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: transfer receipt {current_operation} has no obligation rows")
                return {}
            predecessor_ids: set[str] = set()
            for row in obligations:
                if not isinstance(row, dict):
                    fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: obligation row is invalid: {current_operation}")
                    return {}
                predecessor = row.get("predecessorOperationId")
                if predecessor is not None and not isinstance(predecessor, str):
                    fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: predecessor is invalid: {current_operation}")
                    return {}
                if isinstance(predecessor, str):
                    predecessor_ids.add(predecessor)
            if len(predecessor_ids) > 1:
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: selected obligations have multiple predecessors: {current_operation}")
                return {}

            status_path = current_item / "status.md"
            try:
                _transfer_authority_metadata(root, status_path)
                if _inputs is not None:
                    status_bytes = _inputs.read_selection(status_path)
                else:
                    lifecycle = load_lifecycle_owner()
                    status_snapshot = (captured_snapshots_out.get(str(status_path))
                        if captured_snapshots_out is not None else None)
                    if status_snapshot is None:
                        status_snapshot = lifecycle._capture_file_snapshot(
                            status_path.path if isinstance(status_path, _CapturedHistoryPath) else status_path,
                            acquired_input=status_path if isinstance(status_path, _CapturedHistoryPath) else None,
                            failure_id="WI-OBLIGATION-TRANSFER-OWNER")
                        if captured_snapshots_out is not None:
                            captured_snapshots_out[str(status_path)] = status_snapshot
                    else:
                        lifecycle._verify_captured_file(status_snapshot, "WI-OBLIGATION-TRANSFER-DRIFT",
                            acquired_input=status_path if isinstance(status_path, _CapturedHistoryPath) else None)
                    status_bytes = status_snapshot.data
            except (OSError, ValueError, lifecycle.LifecycleError) as exc:
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: transfer source status is unreadable: {exc}")
                return {}
            if captured_authority_bytes_out is not None:
                captured_authority_bytes_out[str(status_path)] = status_bytes
            relation = _transfer_status_relation(
                current_item, errors, selected_status_bytes=status_bytes
            )
            if errors:
                return {}
            if relation is None:
                if predecessor_ids or payload.get("predecessorOperationId") is not None:
                    fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: selected predecessor is absent: {current_operation}")
                    return {}
                break
            predecessor_slug, predecessor_operation = relation
            if predecessor_ids and predecessor_ids != {predecessor_operation}:
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: selected predecessor relation differs: {current_operation}")
                return {}
            declared_predecessor = payload.get("predecessorOperationId")
            if declared_predecessor is not None and declared_predecessor != predecessor_operation:
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: selected predecessor receipt differs: {current_operation}")
                return {}
            lifecycle = load_lifecycle_owner()
            try:
                current_item = lifecycle.resolve_category(
                    root,
                    f"work-item:{predecessor_slug}",
                    ledger_resource_budget=ledger_resource_budget,
                )
            except lifecycle.LifecycleError as exc:
                fail(errors, f"{exc.failure_id}: {exc}")
                return {}
            current_operation = predecessor_operation

        if errors or any(path not in candidate_set for path in selected_paths):
            if not errors:
                fail(errors, "WI-OBLIGATION-TRANSFER-OWNER: selected transfer ancestry is incomplete")
            return {}

        # Keep the existing repository-wide operation-ID uniqueness audit, but
        # inspect only unselected receipt metadata; unselected ledgers are not
        # acquired, hashed, or charged to this operation.
        operation_paths: dict[str, Path] = {}
        selected_path_set = set(selected_paths)
        for path in candidates:
            if path in selected_path_set:
                payload = selected_payloads[path]
            else:
                try:
                    raw = _read_transfer_authority_bytes(
                        root, path, maximum_bytes=MAX_TRANSFER_RECEIPT_BYTES
                    )
                    payload = decode_json_object(
                        raw, source=str(path), maximum_bytes=MAX_TRANSFER_RECEIPT_BYTES
                    )
                except (OSError, ValueError) as exc:
                    fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: transfer receipt is unreadable: {exc}")
                    continue
            if payload.get("schemaVersion") != 2 or payload.get("owner") != "mutate-work-item:archive-with-successor-v2":
                continue
            operation_id = payload.get("operationId")
            if not isinstance(operation_id, str) or not operation_id or operation_id in operation_paths:
                fail(errors, "WI-OBLIGATION-TRANSFER-OWNER: transfer operation identity is duplicate or invalid")
                continue
            operation_paths[operation_id] = path
        if errors:
            return {}
        candidates = tuple(selected_paths)

    receipts: dict[str, tuple[Path, dict, Path]] = {}
    for path in candidates:
        if path in selected_payloads:
            payload = selected_payloads[path]
        else:
            try:
                payload = decode_json_object(
                    _read_transfer_authority_bytes(
                        root, path, maximum_bytes=MAX_TRANSFER_RECEIPT_BYTES, _inputs=_inputs
                    ),
                    source=str(path),
                    maximum_bytes=MAX_TRANSFER_RECEIPT_BYTES,
                )
            except (OSError, ValueError) as exc:
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: transfer receipt is unreadable: {exc}")
                continue
        if payload.get("schemaVersion") != 2 or payload.get("owner") != "mutate-work-item:archive-with-successor-v2":
            continue
        operation_id = payload.get("operationId")
        if not isinstance(operation_id, str) or not operation_id or operation_id in receipts:
            fail(errors, "WI-OBLIGATION-TRANSFER-OWNER: transfer operation identity is duplicate or invalid")
            continue
        obligations = payload.get("obligations")
        if not isinstance(obligations, list):
            fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: transfer receipt {operation_id} has no obligation rows")
            continue
        archive_path = payload.get("archivePath")
        ledger_sha256 = payload.get("ledgerSha256")
        archive = path.parent
        try:
            physical_archive_path = archive.relative_to(root).as_posix()
        except ValueError:
            fail(
                errors,
                f"WI-OBLIGATION-TRANSFER-OWNER: receipt location escapes repository: {operation_id}",
            )
            continue
        if not isinstance(archive_path, str) or archive_path != physical_archive_path:
            fail(
                errors,
                f"WI-OBLIGATION-TRANSFER-OWNER: receipt location differs: {operation_id}",
            )
            continue
        if (
            not isinstance(ledger_sha256, str)
            or SHA256_RE.fullmatch(ledger_sha256) is None
            or payload.get("archiveIdentity")
            != archived_ledger_identity(physical_archive_path, ledger_sha256)
        ):
            fail(errors, f"WI-OBLIGATION-TRANSFER-DRIFT: transfer receipt {operation_id} archive identity differs")
            continue
        ledger = archive / "agent-runs.jsonl"
        if selected_mode:
            operation_budget = _operation_ledger_resource_budget(ledger_resource_budget)
            ledger_limit = operation_budget.max_ledger_bytes if operation_budget is not None else None
            selected_snapshot = None
            if preselected_ledger_snapshots is not None:
                selected_snapshot = preselected_ledger_snapshots.get(str(ledger))
            if selected_snapshot is None:
                selected_snapshot = selected_snapshots.get(str(ledger))
            try:
                ledger_bytes = _read_transfer_authority_bytes(
                    root,
                    ledger,
                    maximum_bytes=ledger_limit,
                    require_single_link=True,
                    captured_snapshots_out=selected_snapshots,
                    preselected_snapshot=selected_snapshot,
                )
                snapshot = selected_snapshots.get(str(ledger))
                if snapshot is None:
                    raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: selected ancestor snapshot is unavailable")
                if _inputs is not None:
                    _inputs.bind_selection(ledger, ledger_bytes, snapshot=snapshot)
                physical_ledger_sha = _transfer_authority_sha256(
                    root,
                    ledger,
                    maximum_bytes=ledger_limit,
                    captured_bytes=ledger_bytes,
                )
            except (OSError, ValueError) as exc:
                fail(errors, f"WI-OBLIGATION-TRANSFER-DRIFT: transfer ledger is unavailable: {exc}")
                continue
            if captured_ledger_bytes_out is not None:
                previous = captured_ledger_bytes_out.get(str(ledger))
                if previous is not None and previous != ledger_bytes:
                    fail(errors, f"WI-OBLIGATION-TRANSFER-DRIFT: selected transfer ledger images differ: {operation_id}")
                    continue
                captured_ledger_bytes_out[str(ledger)] = ledger_bytes
        else:
            try:
                physical_ledger_sha = _transfer_authority_sha256(
                    root,
                    ledger,
                    maximum_bytes=_ledger_resource_budget(ledger_resource_budget).max_ledger_bytes,
                    _inputs=_inputs,
                )
            except (OSError, ValueError) as exc:
                fail(errors, f"WI-OBLIGATION-TRANSFER-DRIFT: transfer ledger is unavailable: {exc}")
                continue
        if physical_ledger_sha != ledger_sha256:
            fail(errors, f"WI-OBLIGATION-TRANSFER-DRIFT: transfer ledger digest differs: {operation_id}")
            continue
        receipts[operation_id] = (path, payload, archive)
    if selected_mode and errors:
        return {}
    return receipts

def _receive_transfer_source_state(archive, errors, *, terminal=False, _inputs=None,
                                   ledger_resource_budget=None, transition_resource_budget=None):
    states, acquired = [], []
    diagnostics = validate_work_item(archive, strict_revise=False, validate_status_file=False,
        obligation_state_out=states, ledger_acquisition_complete_out=acquired,
        ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
    if (acquired != [True] or len(states) != 1 or type(states[0]) is not WorkItemObligationStateV1
        or type(states[0]._current_result) is not _CurrentReductionV1):
        errors.extend(diagnostics)
        fail(errors, "WI-OBLIGATION-TRANSFER-OWNER: complete source obligation state is unavailable")
        return None
    receiving_errors = []
    result = states[0]._current_result.receive(archive, receiving_errors, observed_diagnostics=diagnostics)
    veto = ([*diagnostics, *receiving_errors] if result is None else
            [*result.veto_diagnostics, *result.obligation_diagnostics(strict=terminal, history=True)])
    if result is not None and result[3]:
        fail(veto, "WI-OBLIGATION-TRANSFER-COVERAGE: settled transfer source has open launches")
    if veto:
        errors.extend(veto)
        fail(errors, "WI-OBLIGATION-TRANSFER-OWNER: source obligation state is invalid")
        return None
    if _inputs is not None:
        owner = _context_evaluation(result.context)
        _inputs.adopt_selection(tuple(owner.inputs.predicates.values()))
    states.clear()
    result.publish(states, None)
    return states[0]


def validate_transfer_receipt_obligation_coverage(
    root: Path,
    receipt: Mapping[str, object],
    archive: Path, ledger_resource_budget=None,
*, transition_resource_budget=None, _inputs=None) -> list[str]:
    """Bind one settled transfer receipt to the archive's canonical open state."""

    errors: list[str] = []
    state = _receive_transfer_source_state(archive, errors, _inputs=_inputs,
        ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
    if state is None:
        return errors

    obligations = receipt.get("obligations")
    archive_identity = receipt.get("archiveIdentity")
    if (
        not isinstance(obligations, list)
        or not isinstance(archive_identity, str)
        or SHA256_RE.fullmatch(archive_identity) is None
    ):
        fail(
            errors,
            "WI-OBLIGATION-TRANSFER-COVERAGE: settled transfer receipt obligation shape differs",
        )
        return errors

    row_fields = {
        "runId",
        "rawLineOrdinal",
        "rawLineSha256",
        "rawEventSha256",
        "projectedEventSha256",
        "obligationId",
        "predecessorOperationId",
    }
    declared: dict[tuple[str, int], tuple[object, ...]] = {}
    for row in obligations:
        if (
            not isinstance(row, dict)
            or set(row) != row_fields
            or not isinstance(row.get("runId"), str)
            or type(row.get("rawLineOrdinal")) is not int
            or row["rawLineOrdinal"] < 1
        ):
            fail(
                errors,
                "WI-OBLIGATION-TRANSFER-COVERAGE: settled transfer receipt obligation row differs",
            )
            return errors
        position = (row["runId"], row["rawLineOrdinal"])
        if position in declared:
            fail(
                errors,
                "WI-OBLIGATION-TRANSFER-COVERAGE: settled transfer receipt obligation position is duplicate",
            )
            return errors
        declared[position] = (
            row.get("rawLineSha256"),
            row.get("rawEventSha256"),
            row.get("projectedEventSha256"),
            row.get("obligationId"),
            row.get("predecessorOperationId"),
        )

    expected: dict[tuple[str, int], tuple[object, ...]] = {}
    for row in state.open_revise:
        position = (row.run_id, row.raw_line_ordinal)
        obligation_id = row.obligation_id
        if obligation_id is None:
            obligation_id = obligation_transfer_id(
                archive_identity,
                row.raw_line_ordinal,
                row.raw_line_sha256,
                row.raw_event_sha256,
                row.run_id,
            )
        expected[position] = (
            row.raw_line_sha256,
            row.raw_event_sha256,
            row.projected_event_sha256,
            obligation_id,
            row.predecessor_operation_id,
        )

    if set(declared) != set(expected) or len(expected) != len(state.open_revise):
        fail(
            errors,
            "WI-OBLIGATION-TRANSFER-COVERAGE: settled transfer receipt does not exactly cover archived open REVISE rows",
        )
    elif declared != expected:
        fail(
            errors,
            "WI-OBLIGATION-TRANSFER-DRIFT: settled transfer receipt obligation bindings differ",
        )
    return errors


def _resolve_transferred_obligation(
    root: Path,
    receipts: Mapping[str, tuple[Path, dict, Path]],
    operation_id: str,
    obligation: dict,
    errors: list[str],
    visiting: frozenset[str], ledger_resource_budget=None,
*, transition_resource_budget=None, _inputs=None) -> LedgerProjectionRowV1 | None:
    if operation_id in visiting:
        fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: transfer cycle at {operation_id}")
        return None
    receipt_entry = receipts.get(operation_id)
    if receipt_entry is None:
        fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: transfer receipt is absent: {operation_id}")
        return None
    _path, receipt, archive = receipt_entry
    predecessor = obligation.get("predecessorOperationId")
    obligation_id = obligation.get("obligationId")
    if predecessor is not None:
        if not isinstance(predecessor, str):
            fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: predecessor operation is invalid: {operation_id}")
            return None
        predecessor_entry = receipts.get(predecessor)
        if predecessor_entry is None:
            fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: predecessor receipt is absent: {predecessor}")
            return None
        predecessor_receipt = predecessor_entry[1]
        if predecessor_receipt.get("requestSuccessorSlug") != receipt.get("workItem"):
            fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: predecessor does not own source: {operation_id}")
            return None
        matches = [
            row for row in predecessor_receipt.get("obligations", [])
            if isinstance(row, dict) and row.get("obligationId") == obligation_id
        ]
        if len(matches) != 1:
            fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: predecessor obligation is absent or duplicate: {operation_id}")
            return None
        inherited = _resolve_transferred_obligation(
            root, receipts, predecessor, matches[0], errors, visiting | {operation_id}, ledger_resource_budget=ledger_resource_budget
        , transition_resource_budget=transition_resource_budget, _inputs=_inputs)
        if inherited is None:
            return None
        binding = (
            inherited.event.get("runId"), inherited.raw_line_ordinal,
            inherited.raw_line_sha256, inherited.raw_event_sha256,
            hashlib.sha256(_canonical_projection_bytes(inherited.event)).hexdigest(),
        )
        declared = (
            obligation.get("runId"), obligation.get("rawLineOrdinal"),
            obligation.get("rawLineSha256"), obligation.get("rawEventSha256"),
            obligation.get("projectedEventSha256"),
        )
        if declared != binding:
            fail(errors, f"WI-OBLIGATION-TRANSFER-DRIFT: inherited obligation binding differs: {operation_id}")
            return None
        return LedgerProjectionRowV1(
            dict(inherited.event), inherited.raw_line_ordinal, inherited.raw_line_sha256,
            inherited.raw_event_sha256, "transferred", obligation_id, predecessor,
        )

    state = _receive_transfer_source_state(archive, errors, _inputs=_inputs,
        ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
    if state is None:
        return None
    declared_binding = (
        obligation.get("runId"), obligation.get("rawLineOrdinal"),
        obligation.get("rawLineSha256"), obligation.get("rawEventSha256"),
        obligation.get("projectedEventSha256"),
    )
    matches = [
        row for row in state.open_revise
        if (
            row.run_id, row.raw_line_ordinal, row.raw_line_sha256,
            row.raw_event_sha256, row.projected_event_sha256,
        ) == declared_binding
    ]
    if len(matches) != 1:
        fail(errors, f"WI-OBLIGATION-TRANSFER-DRIFT: source obligation binding differs: {operation_id}")
        return None
    row = matches[0]
    expected_id = obligation_transfer_id(
        receipt["archiveIdentity"], row.raw_line_ordinal, row.raw_line_sha256,
        row.raw_event_sha256, row.run_id,
    )
    if obligation_id != expected_id:
        fail(errors, f"WI-OBLIGATION-TRANSFER-DRIFT: obligation identity differs: {operation_id}")
        return None
    return LedgerProjectionRowV1(
        dict(row.event), row.raw_line_ordinal, row.raw_line_sha256,
        row.raw_event_sha256, "transferred", obligation_id, None,
    )


def _inherited_transfer_rows(item: Path, errors: list[str], *, ledger_resource_budget=None, transition_resource_budget=None, _inputs=None) -> tuple[LedgerProjectionRowV1, ...]:
    relation = _transfer_status_relation(item, errors, _inputs=_inputs)
    if relation is None:
        return ()
    root = repo_root_for(item)
    if root is None:
        fail(errors, "WI-OBLIGATION-TRANSFER-OWNER: successor has no repository root")
        return ()
    source_slug, operation_id = relation
    lifecycle = load_lifecycle_owner()
    try:
        source_item = lifecycle.resolve_category(
            root,
            f"work-item:{source_slug}",
            ledger_resource_budget=ledger_resource_budget,
        )
    except lifecycle.LifecycleError as exc:
        fail(errors, f"{exc.failure_id}: {exc}")
        return ()
    receipts = _transfer_receipts(
        root,
        errors,
        ledger_resource_budget=ledger_resource_budget,
        _inputs=_inputs,
        selected_source_item=source_item,
        selected_operation_id=operation_id,
    )
    if errors:
        return ()
    entry = receipts.get(operation_id)
    if entry is None:
        fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: successor receipt is absent: {operation_id}")
        return ()
    receipt = entry[1]
    successor_slug = receipt.get("requestSuccessorSlug")
    item_matches_successor = (
        successor_slug == item.name
        or (
            isinstance(successor_slug, str)
            and item.parent.name == "active"
            and item.name.startswith(f".{successor_slug}.")
        )
    )
    if receipt.get("workItem") != source_slug or not item_matches_successor:
        fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: successor relation differs: {operation_id}")
        return ()
    coverage_errors = validate_transfer_receipt_obligation_coverage(root, receipt, entry[2],
        ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget,
        _inputs=_inputs)
    if coverage_errors:
        errors.extend(coverage_errors)
        return ()
    result: list[LedgerProjectionRowV1] = []
    seen_ids: set[str] = set()
    seen_run_ids: set[str] = set()
    for obligation in receipt["obligations"]:
        if not isinstance(obligation, dict):
            fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: obligation row is invalid: {operation_id}")
            continue
        obligation_id = obligation.get("obligationId")
        run_id = obligation.get("runId")
        if (
            not isinstance(obligation_id, str)
            or not obligation_id or not isinstance(run_id, str) or not run_id
            or obligation_id in seen_ids
            or run_id in seen_run_ids
        ):
            fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: duplicate obligation owner: {operation_id}")
            continue
        seen_ids.add(obligation_id)
        seen_run_ids.add(run_id)
        resolved = _resolve_transferred_obligation(
            root, receipts, operation_id, obligation, errors, frozenset(), ledger_resource_budget=ledger_resource_budget
        , transition_resource_budget=transition_resource_budget, _inputs=_inputs)
        if resolved is not None:
            carrier = object()
            granted = LedgerProjectionRowV1(
                dict(resolved.event),
                resolved.raw_line_ordinal,
                resolved.raw_line_sha256,
                resolved.raw_event_sha256,
                "transferred",
                resolved.obligation_id,
                operation_id,
                _current_inputs=carrier,
            )
            if _inputs is not None:
                selected = {id(predicate) for predicate in _inputs.selection_inputs}
                keys = tuple(key for key, predicate in _inputs.predicates.items() if id(predicate) in selected)
                _inputs.transfer_grants[carrier] = (granted, _current_target_key(item), keys)
            result.append(granted)
    return tuple(result)


@dataclass(frozen=True)
class _DisjointBacklogTransferEndpoint:
    """Current nonauthorizing observation of one missing local owner relation."""

    slug: str
    operation_id: str
    obligation_id: str
    snapshot: object
    diagnostic: str


def validate_obligation_transfer_ownership(root: Path, *, ledger_resource_budget=None,
        transition_resource_budget=None, _ordinary_start_backlog=None,
        _disjoint_endpoint_observations_out=None) -> list[str]:
    """Audit every transferred obligation; only an actual unrelated start may observe a disjoint defect."""

    root = Path(root).resolve()
    errors: list[str] = []
    pending_observations: list[_DisjointBacklogTransferEndpoint] = []
    if (_ordinary_start_backlog is None) != (_disjoint_endpoint_observations_out is None):
        return ["WI-OBLIGATION-TRANSFER-OWNER: scoped ordinary start observation is incomplete"]
    if _ordinary_start_backlog is not None:
        owner = load_lifecycle_owner()
        if (not isinstance(_ordinary_start_backlog, Path)
                or _ordinary_start_backlog.parent != root / "work-items" / "backlog"
                or _ordinary_start_backlog.suffix != ".md"
                or not owner.is_valid_slug(_ordinary_start_backlog.stem)):
            return ["WI-OBLIGATION-TRANSFER-OWNER: scoped ordinary start backlog differs"]
    receipts = _transfer_receipts(root, errors, ledger_resource_budget=ledger_resource_budget)
    rows_by_operation: dict[str, dict[str, dict]] = {}
    children: dict[tuple[str, str], list[str]] = {}
    origins: dict[str, list[str]] = {}
    for operation_id, (_receipt_path, receipt, archive) in receipts.items():
        errors.extend(
            validate_transfer_receipt_obligation_coverage(root, receipt, archive, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
        )
        operation_rows: dict[str, dict] = {}
        for row in receipt.get("obligations", []):
            if not isinstance(row, dict):
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: invalid obligation row: {operation_id}")
                continue
            obligation_id = row.get("obligationId")
            predecessor = row.get("predecessorOperationId")
            if not isinstance(obligation_id, str) or obligation_id in operation_rows:
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: duplicate obligation identity: {operation_id}")
                continue
            operation_rows[obligation_id] = row
            if predecessor is None:
                origins.setdefault(obligation_id, []).append(operation_id)
            elif isinstance(predecessor, str):
                children.setdefault((predecessor, obligation_id), []).append(operation_id)
            else:
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: invalid predecessor: {operation_id}")
        rows_by_operation[operation_id] = operation_rows

    for operation_id, operation_rows in rows_by_operation.items():
        for obligation_id, row in operation_rows.items():
            cursor = operation_id
            current = row
            visited: set[str] = set()
            while current.get("predecessorOperationId") is not None:
                if cursor in visited:
                    fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: obligation ownership cycle: {obligation_id}")
                    break
                visited.add(cursor)
                predecessor = current.get("predecessorOperationId")
                if not isinstance(predecessor, str):
                    break
                prior = rows_by_operation.get(predecessor, {}).get(obligation_id)
                if prior is None:
                    break
                cursor = predecessor
                current = prior

    for obligation_id, origin_operations in origins.items():
        if len(origin_operations) != 1:
            fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: obligation has multiple origins: {obligation_id}")
            continue
        operation_id = origin_operations[0]
        visited: set[str] = set()
        while True:
            if operation_id in visited:
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: obligation ownership cycle: {obligation_id}")
                break
            visited.add(operation_id)
            row = rows_by_operation.get(operation_id, {}).get(obligation_id)
            if row is None:
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: obligation chain row is absent: {operation_id}")
                break
            if _resolve_transferred_obligation(
                root, receipts, operation_id, row, errors, frozenset(), ledger_resource_budget=ledger_resource_budget
            , transition_resource_budget=transition_resource_budget) is None:
                break
            next_operations = children.get((operation_id, obligation_id), [])
            if len(next_operations) > 1:
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: obligation ownership branches: {obligation_id}")
                break
            if not next_operations:
                successor_slug = receipts[operation_id][1].get("requestSuccessorSlug")
                if not isinstance(successor_slug, str):
                    fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: current owner is absent: {obligation_id}")
                    break
                work_items = root / "work-items"
                locations = []
                backlog = work_items / "backlog" / f"{successor_slug}.md"
                active = work_items / "active" / successor_slug
                if backlog.is_file():
                    locations.append(backlog)
                if active.is_dir():
                    locations.append(active)
                locations.extend(path for path in (work_items / "archive").glob(f"*/{successor_slug}") if path.is_dir())
                if len(locations) != 1:
                    fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: current owner location is absent or duplicate: {obligation_id}")
                elif locations[0].is_dir() and locations[0].parent.parent.name == "archive":
                    state = _receive_transfer_source_state(locations[0], errors, terminal=True,
                        ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
                    if state is None or any(
                        open_row.obligation_id == obligation_id
                        for open_row in state.open_revise
                    ):
                        fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: unresolved obligation has a terminal owner: {obligation_id}")
                else:
                    # Qualify an optional disjoint observation only from the
                    # exact ordinary different backlog endpoint. No ledger,
                    # graph, predecessor, or receipt check is skipped.
                    scoped = (_ordinary_start_backlog is not None
                              and locations[0] == backlog
                              and backlog != _ordinary_start_backlog
                              and owner.is_valid_slug(successor_slug))
                    snapshot = None
                    before_relation = len(errors)
                    if scoped:
                        try:
                            snapshot = owner._capture_file_snapshot(backlog,
                                failure_id="WI-OBLIGATION-TRANSFER-OWNER",
                                maximum_bytes=owner.LEDGER_LOCATION_PROOF_BYTE_CAP,
                                require_single_link=True)
                            relation = _transfer_status_relation(backlog, errors,
                                selected_status_bytes=snapshot.data)
                            owner._verify_captured_file(snapshot, "WI-OBLIGATION-TRANSFER-OWNER")
                        except (OSError, ValueError, owner.LifecycleError) as exc:
                            fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: disjoint endpoint is unavailable: {exc}")
                            break
                    else:
                        relation = _transfer_status_relation(locations[0], errors)
                    if relation != (receipts[operation_id][1].get("workItem"), operation_id):
                        diagnostic = f"WI-OBLIGATION-TRANSFER-OWNER: current owner relation differs: {obligation_id}"
                        if (snapshot is not None and relation is None
                                and len(errors) == before_relation):
                            # Both fields were absent in complete decoded bytes.
                            # Partial, malformed or conflicting fields are fatal.
                            pending_observations.append(_DisjointBacklogTransferEndpoint(
                                successor_slug, operation_id, obligation_id, snapshot, diagnostic))
                        else:
                            fail(errors, diagnostic)
                break
            next_operation = next_operations[0]
            next_receipt = receipts.get(next_operation)
            if next_receipt is None or next_receipt[1].get("workItem") != receipts[operation_id][1].get("requestSuccessorSlug"):
                fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: successor/source chain differs: {obligation_id}")
                break
            operation_id = next_operation

    for (predecessor, obligation_id), next_operations in children.items():
        if predecessor not in rows_by_operation or obligation_id not in rows_by_operation[predecessor]:
            fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: predecessor obligation is absent: {obligation_id}")
        if len(next_operations) > 1:
            fail(errors, f"WI-OBLIGATION-TRANSFER-OWNER: obligation ownership branches: {obligation_id}")
    # Only a complete otherwise-valid graph can yield a nonauthorizing
    # observation. An unknown or invalid other graph fact keeps every refusal.
    if errors:
        errors.extend(row.diagnostic for row in pending_observations)
    elif pending_observations:
        _disjoint_endpoint_observations_out.extend(pending_observations)
    return errors


def _sha256_text(value: object) -> bool:
    return isinstance(value, str) and SHA256_RE.fullmatch(value) is not None


_HISTORICAL_DISPOSITION_MAX_BYTES = 64 * 1024
_HISTORICAL_RECOVERED_MAX_BYTES = 32 * 1024
_HISTORICAL_DISPOSITION_MAX_FILES = 1024


def historical_artifact_disposition_resource_caps() -> tuple[int, int]:
    """Return the one validator-owned byte and entry caps for disposition storage."""
    byte_cap = _HISTORICAL_DISPOSITION_MAX_BYTES
    entry_cap = _HISTORICAL_DISPOSITION_MAX_FILES
    if (
        type(byte_cap) is not int
        or type(entry_cap) is not int
        or byte_cap < 1
        or entry_cap < 1
    ):
        raise ValueError("historical artifact disposition resource caps are invalid")
    return byte_cap, entry_cap


def historical_artifact_disposition_storage_identity() -> str:
    """Return the sole canonical, repository-relative disposition storage name."""
    return LEGACY_HISTORICAL_DISPOSITIONS


def historical_artifact_disposition_id(
    archive_identity: str,
    raw_line_ordinal: int,
    raw_line_sha256: str,
    event_sha256: str,
    missing_path: str,
    artifact_revision_sha256: str,
) -> str:
    """State-independent create-only identity for one historical artifact."""
    fields = (
        archive_identity, str(raw_line_ordinal), raw_line_sha256, event_sha256,
        missing_path, artifact_revision_sha256,
    )
    return hashlib.sha256(
        b"orchestrarium-historical-artifact-disposition-v2\0"
        + b"\0".join(field.encode("utf-8") for field in fields)
    ).hexdigest()


def _historical_approval_payload(disposition: dict) -> bytes:
    fields = (
        "schemaVersion", "dispositionId", "archiveIdentity", "workItem", "ledgerSha256",
        "rawLineOrdinal", "rawLineSha256", "runId", "eventSha256", "missingPath",
        "artifactRevisionSha256", "state", "searchReceiptSha256", "approvedBy", "approvedAt",
    )
    return _canonical_projection_bytes({field: disposition[field] for field in fields})


def _historical_missing_artifact_path(root: Path, work_item: str, missing_path: str) -> Path:
    """Resolve only an archive-item-relative missing leaf through the no-follow owner."""
    return confine_legacy_projection_path(
        root,
        f"{work_item}/{missing_path}",
        prefix=("work-items", "archive"),
        allow_missing_leaf=True,
        failure_id="WI-LEDGER-MIGRATION-TARGET-IDENTITY",
    )


def _valid_historical_search_receipt(receipt: object) -> bool:
    required = {
        "schemaVersion", "tool", "toolVersion", "reachableRefs", "reflogs",
        "unreachableObjects", "inventorySha256",
    }
    local_errors: list[str] = []
    if not _strict_shape(receipt, required, required, local_errors, "historical search receipt"):
        return False
    if receipt.get("schemaVersion") != 1:
        return False
    if not all(
        isinstance(receipt.get(field), str) and receipt[field].strip() and len(receipt[field]) <= 256
        for field in ("tool", "toolVersion")
    ) or not _sha256_text(receipt.get("inventorySha256")):
        return False
    for field in ("reachableRefs", "reflogs", "unreachableObjects"):
        value = receipt.get(field)
        if not isinstance(value, dict) or set(value) != {"status", "count"}:
            return False
        if value.get("status") != "complete" or type(value.get("count")) is not int or not 0 <= value["count"] <= 10_000_000:
            return False
    return True


def validate_historical_artifact_disposition_v2(
    disposition: object,
    archive_item: Path,
    ledger_bytes: bytes,
    events: list[dict],
    raw_metadata: list[dict[str, object]],
) -> tuple[HistoricalArtifactAuthorization | None, list[str]]:
    """Return one exact missing PASS artifact exception, never a closure authority."""
    errors: list[str] = []
    ledger = archive_item / "agent-runs.jsonl"
    target = _projection_target_identity(archive_item, ledger, errors, require_ledger=True)
    if target is None:
        return None, errors
    _root, work_item = target
    if not work_item.startswith("work-items/archive/"):
        _projection_fail(errors, "identity", "historical artifact disposition requires a monthly archive")
        return None, errors
    common = {
        "schemaVersion", "dispositionId", "archiveIdentity", "workItem", "ledgerSha256",
        "rawLineOrdinal", "rawLineSha256", "runId", "eventSha256", "missingPath",
        "artifactRevisionSha256", "state",
    }
    if not isinstance(disposition, dict) or disposition.get("schemaVersion") != 2:
        _projection_fail(errors, "manifest", "historical artifact disposition must use schemaVersion 2")
        return None, errors
    text_identity_fields = (
        "dispositionId", "archiveIdentity", "workItem", "ledgerSha256", "rawLineSha256",
        "runId", "eventSha256", "missingPath", "artifactRevisionSha256",
    )
    if (
        type(disposition.get("rawLineOrdinal")) is not int
        or disposition["rawLineOrdinal"] < 1
        or any(not isinstance(disposition.get(field), str) for field in text_identity_fields)
    ):
        _projection_fail(errors, "identity", "historical artifact disposition identity fields have invalid types")
        return None, errors
    state = disposition.get("state")
    recovered = {"contentBytesBase64", "contentBytesSha256"}
    irrecoverable = {
        "searchReceipt", "searchReceiptSha256", "approvedBy", "approvedAt",
        "approvalStatementSha256",
    }
    required = common | (recovered if state == "content-recovered" else irrecoverable if state == "irrecoverable-approved" else set())
    if not _strict_shape(disposition, required, required, errors, "historical artifact disposition"):
        return None, errors
    try:
        disposition_id = confine_legacy_projection_identifier(disposition["dispositionId"])
    except ValueError:
        _projection_fail(errors, "identity", "historical artifact disposition id is unsafe")
        return None, errors
    ledger_sha256 = hashlib.sha256(ledger_bytes).hexdigest()
    if (
        disposition["workItem"] != work_item
        or disposition["ledgerSha256"] != ledger_sha256
        or disposition["archiveIdentity"] != archived_ledger_identity(work_item, ledger_sha256)
    ):
        _projection_fail(errors, "identity", "historical artifact disposition archive identity drift")
    if not all(_sha256_text(disposition.get(key)) for key in ("rawLineSha256", "eventSha256", "artifactRevisionSha256")):
        _projection_fail(errors, "digest", "historical artifact disposition hashes must be SHA-256")
    if not isinstance(disposition.get("missingPath"), str) or not disposition["missingPath"].strip() or not _safe_repo_relative(disposition["missingPath"]):
        _projection_fail(errors, "identity", "historical artifact disposition missing path is unsafe")
    elif disposition.get("dispositionId") != historical_artifact_disposition_id(
        disposition.get("archiveIdentity", ""), disposition.get("rawLineOrdinal", 0),
        disposition.get("rawLineSha256", ""), disposition.get("eventSha256", ""),
        disposition["missingPath"], disposition.get("artifactRevisionSha256", ""),
    ):
        _projection_fail(errors, "identity", "historical artifact disposition id is not deterministic")
    candidates = [
        (event, metadata)
        for event, metadata in zip(events, raw_metadata)
        if metadata.get("line") == disposition.get("rawLineOrdinal")
    ]
    if len(candidates) != 1:
        _projection_fail(errors, "identity", "historical artifact disposition does not bind one raw ledger line")
        return None, errors
    event, metadata = candidates[0]
    if (
        metadata.get("sha256") != disposition.get("rawLineSha256")
        or hashlib.sha256(_canonical_projection_bytes(event)).hexdigest() != disposition.get("eventSha256")
        or event.get("schemaVersion") != 2
        or event.get("status") != "completed"
        or event.get("gate") != "PASS"
        or event.get("runId") != disposition.get("runId")
        or event.get("artifact") != disposition.get("missingPath")
        or event.get("artifactRevision") != disposition.get("artifactRevisionSha256")
    ):
        _projection_fail(errors, "identity", "historical artifact disposition does not bind one raw V2 PASS artifact")
        return None, errors
    try:
        observed_path = _historical_missing_artifact_path(_root, work_item, event["artifact"])
    except ValueError:
        observed_path = None
    if observed_path is None or observed_path.exists():
        _projection_fail(errors, "identity", "historical artifact disposition target is not an exact missing artifact")
    if state == "content-recovered":
        encoded = disposition.get("contentBytesBase64")
        max_encoded = 4 * ((_HISTORICAL_RECOVERED_MAX_BYTES + 2) // 3) + 4
        if not isinstance(encoded, str) or len(encoded) > max_encoded:
            recovered_bytes = None
        else:
            try:
                recovered_bytes = base64.b64decode(encoded, validate=True)
            except (ValueError, TypeError):
                recovered_bytes = None
        if (
            recovered_bytes is None
            or len(recovered_bytes) > _HISTORICAL_RECOVERED_MAX_BYTES
            or not _sha256_text(disposition.get("contentBytesSha256"))
            or hashlib.sha256(recovered_bytes).hexdigest() != disposition.get("contentBytesSha256")
            or disposition.get("contentBytesSha256") != disposition.get("artifactRevisionSha256")
        ):
            _projection_fail(errors, "digest", "content-recovered disposition bytes are not exact")
    else:
        receipt = disposition.get("searchReceipt")
        if (
            not _valid_historical_search_receipt(receipt)
            or not _sha256_text(disposition.get("searchReceiptSha256"))
            or disposition.get("searchReceiptSha256") != hashlib.sha256(_canonical_projection_bytes(receipt)).hexdigest()
        ):
            _projection_fail(errors, "manifest", "irrecoverable disposition search receipt is incomplete or drifted")
        if (
            not isinstance(disposition.get("approvedBy"), str)
            or not disposition["approvedBy"].strip()
            or len(disposition["approvedBy"]) > 256
            or not isinstance(disposition.get("approvedAt"), str)
            or _STRICT_UTC_RE.fullmatch(disposition["approvedAt"]) is None
            or not _sha256_text(disposition.get("approvalStatementSha256"))
            or disposition.get("approvalStatementSha256") != hashlib.sha256(_historical_approval_payload(disposition)).hexdigest()
        ):
            _projection_fail(errors, "manifest", "irrecoverable disposition approval is incomplete or drifted")
    if errors:
        return None, errors
    return HistoricalArtifactAuthorization(
        disposition["rawLineOrdinal"], disposition["rawLineSha256"], disposition["eventSha256"],
        event["runId"], event["artifact"], disposition["artifactRevisionSha256"],
    ), errors


def _authorized_historical_missing_artifacts(
    archive_item: Path,
    ledger_bytes: bytes,
    events: list[dict],
    raw_metadata: list[dict[str, object]],
    *, _inputs,
) -> tuple[dict[int, HistoricalArtifactAuthorization], list[str]]:
    """Read V2 create-only dispositions; V1 files are intentionally nonauthorizing."""
    errors: list[str] = []
    ledger = archive_item / "agent-runs.jsonl"
    target = _projection_target_identity(archive_item, ledger, errors, require_ledger=True)
    if target is None:
        return {}, errors
    root, work_item = target
    try:
        directory = confine_legacy_projection_path(
            root,
            f"work-items/{LEGACY_HISTORICAL_DISPOSITIONS}",
            prefix=("work-items",),
            allow_missing_leaf=True,
            failure_id="WI-LEDGER-MIGRATION-MANIFEST-INVALID",
        )
    except ValueError as exc:
        _projection_fail(errors, "identity", f"historical artifact disposition directory is unsafe: {exc}")
        return {}, errors
    if not directory.exists():
        return {}, errors
    if not directory.is_dir() or _is_link_or_reparse(directory):
        _projection_fail(errors, "manifest", "historical artifact disposition directory is unsafe")
        return {}, errors
    authorized: dict[int, HistoricalArtifactAuthorization] = {}
    entries = list(itertools.islice(directory.iterdir(), _HISTORICAL_DISPOSITION_MAX_FILES + 1))
    if len(entries) > _HISTORICAL_DISPOSITION_MAX_FILES:
        _projection_fail(errors, "manifest", "historical artifact disposition directory exceeds resource cap")
        return {}, errors
    for path in sorted(entries):
        if path.suffix != ".json" or _is_link_or_reparse(path) or not path.is_file():
            _projection_fail(errors, "manifest", "historical artifact disposition path is unsafe")
            continue
        try:
            if path.lstat().st_size > _HISTORICAL_DISPOSITION_MAX_BYTES:
                _projection_fail(errors, "manifest", "historical artifact disposition exceeds resource cap")
                continue
            raw = _inputs.read_bytes(path)
        except OSError:
            _projection_fail(errors, "manifest", "historical artifact disposition cannot be read safely")
            continue
        payload = _projection_json_object(raw, path, errors)
        if payload is None:
            continue
        if payload.get("schemaVersion") == 1:
            continue
        if payload.get("schemaVersion") != 2:
            _projection_fail(errors, "manifest", f"historical artifact disposition {path.name} has unsupported schema")
            continue
        disposition_id = payload.get("dispositionId")
        try:
            disposition_id = confine_legacy_projection_identifier(disposition_id)
        except ValueError:
            _projection_fail(errors, "identity", f"historical artifact disposition {path.name} id is unsafe")
            continue
        if path.name != f"{disposition_id}.json":
            _projection_fail(errors, "identity", f"historical artifact disposition filename differs from dispositionId")
            continue
        if payload.get("workItem") != work_item:
            continue
        exception, disposition_errors = validate_historical_artifact_disposition_v2(
            payload, archive_item, ledger_bytes, events, raw_metadata
        )
        errors.extend(disposition_errors)
        if exception is None:
            continue
        if exception.raw_line_ordinal in authorized:
            _projection_fail(errors, "topology", "more than one disposition authorizes one missing artifact")
            continue
        authorized[exception.raw_line_ordinal] = exception
        missing = _historical_missing_artifact_path(root, work_item, exception.artifact)
        _inputs.historical_authorization_inputs[exception] = (
            _inputs.predicates[("selected-bytes", path)], _inputs.path(missing, absent=True))
    return authorized, errors


def authorized_historical_missing_artifacts(
    archive_item: Path, ledger_bytes: bytes, events: list[dict],
    raw_metadata: list[dict[str, object]],
) -> tuple[dict[int, HistoricalArtifactAuthorization], list[str]]:
    inputs = _CurrentEvidenceV1()
    authorizations, errors = _authorized_historical_missing_artifacts(
        archive_item, ledger_bytes, events, raw_metadata, _inputs=inputs)
    inputs.receive()
    for ordinal, authorization in tuple(authorizations.items()):
        if not all(predicate.accepted for predicate in inputs.historical_authorization_inputs[authorization]):
            del authorizations[ordinal]
            fail(errors, "WI-LEDGER-ARCHIVE-CLOSURE-EVIDENCE: historical artifact disposition changed")
    return authorizations, errors


def validate_archived_ledger_obligations(
    item: Path, telemetry: dict[str, int] | None = None, *,
    obligation_state_out: list[WorkItemObligationStateV1] | None = None,
    authority_state_out: list[dict[int, LedgerAuthorityV1]] | None = None,
    ledger_acquisition_complete_out: list[bool] | None = None,
    required_ledger_acquisition_by_path: dict[str, list[bool]] | None = None, ledger_resource_budget=None,
    transition_resource_budget=None,
) -> tuple[list[str], list[dict], list[dict]]:
    """Validate one immutable monthly archive through the normal projection owners.

    Historical rows not admitted through a manifest stay outside the V2 epoch.
    This reader never writes the archive, registry, or any disposition.
    """
    errors: list[str] = []
    ledger = (item._at(item.binding.repository_root / item.binding.original_ledger_path)
              if isinstance(item, _CapturedHistoryPath) else item / "agent-runs.jsonl")
    target = _projection_target_identity(item, ledger, errors, require_ledger=True)
    if target is None:
        return errors, [], []
    _root, relative_item = target
    if not relative_item.startswith("work-items/archive/"):
        _projection_fail(errors, "identity", "archived obligation validation requires a monthly archive")
        return errors, [], []
    inputs = _CurrentEvidenceV1()
    try:
        ledger_bytes, snapshot = _read_ledger_image(ledger, ledger_resource_budget)
    except (OSError, ValueError) as exc:
        fail(errors, f"cannot read ledger: {ledger}: {exc}")
        return errors, [], []
    selected_native_input = inputs.bind_selection(ledger, ledger_bytes, snapshot=snapshot)
    resolution = _resolve_ledger_h1_selected(
        _root, item, f"{relative_item}/agent-runs.jsonl",
        selected_ledger_bytes=ledger_bytes,
        _selected_native_input=selected_native_input,
        ledger_acquisition_complete_out=ledger_acquisition_complete_out,
        required_ledger_acquisition_by_path=required_ledger_acquisition_by_path, ledger_resource_budget=ledger_resource_budget
    , transition_resource_budget=transition_resource_budget)
    if resolution.classification == "invalid":
        # Retain the raw loader's bounded-acquisition semantics without
        # reducing a failed applicable group as an ordinary raw archive.
        load_jsonl(ledger, errors, source_bytes=ledger_bytes,
                   ledger_acquisition_complete_out=ledger_acquisition_complete_out, ledger_resource_budget=ledger_resource_budget)
        errors.extend(resolution.context.observation.diagnostics)
        return errors, [], []
    if resolution.classification == "member":
        context = resolution.context
        runtime_rows = context.rows
        reduction = _reduce_effective_current_state(
            runtime_rows, item, errors, telemetry, context=context
        )
        _active, validity, open_revise, open_launches = reduction
        if isinstance(reduction, _CurrentReductionV1):
            context = reduction.context
            runtime_rows = context.rows
        _capture_obligation_state(obligation_state_out, runtime_rows, open_revise,
                                  open_launches, context.unresolved_history, _current_result=reduction)
        if authority_state_out is not None:
            authority_state_out.append({row.raw_line_ordinal: entry.authority
                                        for row, entry in zip(runtime_rows, validity)})
        _history_hold_errors(context.history_custody, errors)
        return errors, open_revise, open_launches
    raw_metadata: list[dict[str, object]] = []
    events = load_jsonl(ledger, errors, raw_metadata, ledger_bytes,
                        ledger_acquisition_complete_out=ledger_acquisition_complete_out, ledger_resource_budget=ledger_resource_budget)
    historical_pass_custody, custody_errors = _resolve_historical_pass_custody_from_inputs(
        item, ledger_bytes, events, raw_metadata, ledger_resource_budget=ledger_resource_budget,
        _inputs=inputs,
    )
    errors.extend(custody_errors)
    rows = _ledger_projection_rows(events, raw_metadata, errors)
    native_rows = _runtime_rows_from_projection(rows)
    shaped_rows, projection_counters, projection_errors = _project_manifest_rows(
        rows, item, ledger, ledger_bytes
    )
    errors.extend(projection_errors)
    effective_rows, migration_counters, migration_errors = _project_migration_rows(shaped_rows, item)
    errors.extend(migration_errors)
    effective_events = _row_events(effective_rows)
    runtime_rows = _runtime_rows_from_projection(effective_rows)
    if any(row.event.get("invalidationMode") == _HISTORY_CUSTODY_MODE for row in runtime_rows):
        current = _CurrentLedgerEvaluationV1(item, f"{relative_item}/agent-runs.jsonl",
            ledger_bytes, runtime_rows, historical_pass_custody, inputs=inputs, selection_diagnostics=tuple(errors),
            native_rows=native_rows)
        reduction = current.complete()
        errors = list(reduction.diagnostics)
        context = reduction.context
        runtime_rows, history_holds = context.rows, context.history_custody
        _active, _validity, open_revise, open_launches = reduction
        _capture_obligation_state(obligation_state_out, runtime_rows, open_revise,
                                  open_launches, context.unresolved_history, _current_result=reduction)
        if authority_state_out is not None:
            authority_state_out.append({row.raw_line_ordinal: validity.authority
                                        for row, validity in zip(runtime_rows, _validity)})
        _history_hold_errors(history_holds, errors)
        return errors, open_revise, open_launches
    historical_authorizations, disposition_errors = _authorized_historical_missing_artifacts(
        item, ledger_bytes, events, raw_metadata, _inputs=inputs,
    )
    errors.extend(disposition_errors)
    current = _CurrentLedgerEvaluationV1(item, f"{relative_item}/agent-runs.jsonl",
        ledger_bytes, runtime_rows, historical_pass_custody, inputs=inputs,
        archive_rows=effective_rows, archive_authorizations=historical_authorizations,
        native_rows=native_rows,
        selection_diagnostics=tuple(errors))
    reduction = current.complete()
    errors = list(reduction.diagnostics)
    if telemetry is not None:
        for name, value in reduction.telemetry.items():
            telemetry[name] = telemetry.get(name, 0) + value
    context = reduction.context
    _active, validity, open_revise, open_launches = reduction
    _capture_obligation_state(obligation_state_out, context.rows, open_revise, open_launches,
                              _current_result=reduction)
    if authority_state_out is not None:
        authority_state_out.append({row.raw_line_ordinal: entry.authority
                                   for row, entry in zip(context.rows, validity)})
    if telemetry is not None:
        for name, value in {**migration_counters, **projection_counters}.items():
            telemetry[f"ledger-migration-{name}"] = value
    return errors, open_revise, open_launches


def _prepared_archive_terminal(item, inputs):
    if item not in inputs.archive_terminals:
        if inputs.received:
            raise ValueError("WI-LEDGER-ARCHIVE-CLOSURE-EVIDENCE: unprepared terminal evidence")
        owner = load_lifecycle_owner()
        errors: list[str] = []
        closed_at, predicate = None, None
        path = item / "closure.md"
        try:
            raw = inputs.read_bytes(path)
        except OSError:
            fail(errors, "WI-LEDGER-ARCHIVE-CLOSURE-EVIDENCE: missing or unreadable closure.md")
        else:
            predicate = inputs.predicates[("selected-bytes", path)]
            try:
                fields = owner._parse_fields(raw.decode("utf-8"))
                closed = fields.get("closed", "")
                owner._validate_closure(raw, closed)
                closed_at = owner._strict_utc(closed)
            except (UnicodeDecodeError, owner.LifecycleError):
                fail(errors, "WI-LEDGER-ARCHIVE-CLOSURE-EVIDENCE: invalid terminal closure.md")
            else:
                if closed[:7] != item.parent.name:
                    closed_at = None
                    fail(errors, "WI-LEDGER-ARCHIVE-CLOSURE-EVIDENCE: month differs from Closed")
        inputs.archive_terminals[item] = (closed_at, tuple(errors), predicate)
    closed_at, errors, predicate = inputs.archive_terminals[item]
    if predicate is not None and not predicate.accepted:
        return None, (*errors, "WI-LEDGER-ARCHIVE-CLOSURE-EVIDENCE: terminal closure.md changed")
    return closed_at, errors


def _reduce_archived_current_state(item, effective_rows, runtime_rows, historical_authorizations,
                                   historical_pass_custody, inputs, context, telemetry=None, *, _relation_diagnostics_out=None):
    errors: list[str] = []
    effective_events = _row_events(effective_rows)
    # V1 rows that were not replaced by the manifest are historical input only.
    event_validity, closure_validity = _derive_archived_event_validity_from_inputs(
        effective_events,
        item,
        errors,
        historical_authorizations,
        rows=effective_rows,
        historical_pass_custody=historical_pass_custody,
        telemetry=telemetry, _inputs=inputs,
    )
    archive_masks = _derive_authority_masks(
        runtime_rows, closure_validity, item, policy="archive", _definition="current",
    )
    typed_closure_validity = tuple(
        LedgerEventValidityV1(eligible, mask)
        for eligible, mask in zip(closure_validity, archive_masks)
    )
    archived_validity = list(typed_closure_validity)
    historical_target_positions: set[int] = set()
    for position, row in enumerate(runtime_rows):
        if row.epoch == "manifest-profile" and row.authority.revise_target_eligible:
            archived_validity[position] = LedgerEventValidityV1(
                False, LedgerAuthorityV1(False, False, True, False, False)
            )
            historical_target_positions.add(position)
    # Numeric V1 remains historical, except as the exact target of a later V2
    # closure relation in this immutable archive. No other authority is gained.
    positions_by_run_id: dict[str, list[int]] = {}
    for position, event in enumerate(effective_events):
        run_id = event.get("runId")
        if isinstance(run_id, str):
            positions_by_run_id.setdefault(run_id.casefold(), []).append(position)
    target_positions: set[int] = set()
    for closer_position, closer in enumerate(effective_events):
        if (
            type(closer.get("schemaVersion")) is not int
            or closer["schemaVersion"] != 2
            or closer.get("gate") not in CLOSURE_GATES
            or not isinstance(closer.get("closesRunIds"), list)
        ):
            continue
        for target_id in closer["closesRunIds"]:
            if not isinstance(target_id, str):
                continue
            positions = positions_by_run_id.get(target_id.casefold(), [])
            if (
                len(positions) == 1
                and effective_events[positions[0]].get("runId") == target_id
                and positions[0] < closer_position
            ):
                target_positions.add(positions[0])
    for position in sorted(target_positions):
        event = effective_events[position]
        row = effective_rows[position]
        if (
            row.transformation != "raw"
            or runtime_rows[position].epoch != "raw"
            or type(event.get("schemaVersion")) is not int
            or event["schemaVersion"] != 1
            or event.get("gate") != "REVISE"
            or event.get("workItem") != item.name
            or hashlib.sha256(_canonical_projection_bytes(event)).hexdigest()
            != row.raw_event_sha256
        ):
            continue
        target_errors: list[str] = []
        if not _validate_event(event, item, set(), target_errors, _inputs=inputs) or target_errors:
            continue
        archived_validity[position] = LedgerEventValidityV1(
            False, LedgerAuthorityV1(False, False, True, False, False)
        )
        historical_target_positions.add(position)
    typed_closure_validity = tuple(archived_validity)
    relation_errors = []
    pending: list = []
    inactive = _resolve_closure_invalidations_from_inputs(
        runtime_rows,
        typed_closure_validity,
        relation_errors,
        telemetry,
        context=context, pending_closing_effects_out=pending, _item=item, _inputs=inputs,
    )
    active_positions = [
        pos
        for pos in range(len(effective_events))
        if pos not in inactive
    ]
    active_rows = [runtime_rows[pos] for pos in active_positions]
    active_validity = tuple(
        typed_closure_validity[pos] for pos in active_positions
    )
    qualification_errors = []
    qualification_observations = []
    active_masks = _derive_authority_masks(
        active_rows, [closure_validity[pos] for pos in active_positions],
        item, policy="archive", _definition="current", _diagnostics=qualification_errors, _telemetry=telemetry,
        _qualification_observations_out=qualification_observations,
    )
    # Preserve exact target-only proofs; every dependent grant uses the active view.
    active_validity = tuple(
        typed_closure_validity[pos]
        if pos in historical_target_positions
        else LedgerEventValidityV1(closure_validity[pos], mask)
        for pos, mask in zip(active_positions, active_masks)
    )
    active_validity = _withhold_pending_closers(active_rows, active_validity, pending)
    # Only this read-only monthly-archive reader may preserve the old C3 meaning
    # of raw V2 relations recorded before the lifecycle owner's terminal instant.
    preclose_v2_rows: set[int] = set()
    earlier_lead_revises: set[str] = set()
    legacy_lead_candidate = False
    for row in active_rows:
        event = row.event
        if row.epoch != "raw" or type(event.get("schemaVersion")) is not int or event["schemaVersion"] != 2:
            continue
        run_id = event.get("runId")
        if event.get("role") == "lead" and event.get("executionRole") == "main" and event.get("gate") == "REVISE":
            if isinstance(run_id, str):
                earlier_lead_revises.add(run_id)
        elif (
            event.get("role") == "qa-engineer"
            and event.get("executionRole") == "internal"
            and event.get("assignedRole") == "lead"
            and event.get("gate") == "PASS"
            and "reviewedRole" not in event
            and isinstance(event.get("closesRunIds"), list)
            and any(target_id in earlier_lead_revises for target_id in event["closesRunIds"])
        ):
            legacy_lead_candidate = True
    if legacy_lead_candidate:
        closed_at, closure_errors = _prepared_archive_terminal(item, inputs)
        errors.extend(closure_errors)
        if closed_at is not None:
            lifecycle = load_lifecycle_owner()
            for row in active_rows:
                event = row.event
                if row.epoch != "raw" or type(event.get("schemaVersion")) is not int or event["schemaVersion"] != 2:
                    continue
                try:
                    started_at = lifecycle._strict_utc(event["startedAt"])
                    updated_at = lifecycle._strict_utc(event["updatedAt"])
                except (KeyError, TypeError, lifecycle.LifecycleError):
                    continue
                if started_at <= closed_at and updated_at <= closed_at:
                    preclose_v2_rows.add(row.raw_line_ordinal)
    if active_rows and not _sealed_context_is_bound(runtime_rows, context, errors, target=item):
        return ((), (), [], []), tuple(errors)
    if not inputs.authority_qualified():
        active_validity = tuple(replace(entry, authority=replace(entry.authority,
            terminal_eligible=False, closer_eligible=False, artifact_evidence_eligible=False))
            for entry in active_validity)
    closure_errors = []
    open_revise, open_launches = _validate_closure_authority(
        active_rows, closure_errors, telemetry, validity=active_validity,
        _archived_preclose_v2_rows=frozenset(preclose_v2_rows),
        _review_item=item, _review_inputs=inputs,
    )
    by_position = dict(zip(active_positions, active_validity))
    validity = tuple(by_position.get(position, LedgerEventValidityV1(False, _NO_LEDGER_AUTHORITY))
                     for position in range(len(runtime_rows)))
    if inputs.qualification_observations is None:
        inputs.qualification_observations = tuple(qualification_observations)
    if inputs.relation_diagnostics is None:
        inputs.relation_diagnostics = (*relation_errors, *closure_errors)
    (errors if _relation_diagnostics_out is None else _relation_diagnostics_out).extend(inputs.relation_diagnostics)
    if _relation_diagnostics_out is None:
        errors.extend(value.diagnostic for value in inputs.qualification_observations)
    return (tuple(active_positions), validity, open_revise, open_launches), tuple(errors)





def observe_captured_work_item_history(
    binding: CapturedWorkItemHistoryBindingV1,
    telemetry: dict[str, int] | None = None, ledger_resource_budget=None,
*, transition_resource_budget=None) -> CapturedWorkItemHistoryObservationV1:
    """Acquire original criteria/history and use the existing obligation owners.

    The owner of accepted criteria supplies the evidenced original requirement,
    not a new archive-time exemption. Present history is always evaluated, even
    when its original criteria did not require a ledger. A legitimate acquired
    absence has no invented empty obligation state or authority mask.
    """
    selection = "unavailable"
    digest = None
    complete: list[bool] = []
    states: list[WorkItemObligationStateV1] = []
    masks: list[dict[int, LedgerAuthorityV1]] = []
    errors: list[str] = []
    inner_errors: list[str] = []
    outer_errors: list[str] = []
    required_acquisition_failures = []
    required_ledger_acquisition_by_path = {}
    final_result = None
    item = None
    owner = load_lifecycle_owner()
    try:
        item = _acquire_captured_history_item(binding)
        required_acquisition_failures = item.acquisition_failures
        selected = item._at(binding.repository_root / binding.original_ledger_path)
        if not selected.exists():
            selection = "absent"
            complete.append(True)
            if binding.criteria.ledger_required:
                fail(errors, f"missing ledger: {selected}")
        else:
            selection = "present"
            raw = read_ledger_bytes(selected, ledger_resource_budget)
            digest = hashlib.sha256(raw).hexdigest()
            if binding.criteria.owner_contract == "archive":
                inner_errors, _revises, _launches = validate_archived_ledger_obligations(
                    item, telemetry, obligation_state_out=states,
                    authority_state_out=masks, ledger_acquisition_complete_out=complete,
                    required_ledger_acquisition_by_path=required_ledger_acquisition_by_path, ledger_resource_budget=ledger_resource_budget
                , transition_resource_budget=transition_resource_budget)
            else:
                inner_errors = validate_work_item(
                    item, strict_revise=True, telemetry=telemetry, validate_status_file=False,
                    selected_ledger_bytes=raw, obligation_state_out=states,
                    authority_state_out=masks, ledger_acquisition_complete_out=complete, ledger_resource_budget=ledger_resource_budget
                , transition_resource_budget=transition_resource_budget)
            if complete != [True] or not states:
                fail(errors, "WI-LEGACY-COMPLETION-HISTORY: selected owner acquisition/reduction unavailable")
        # No successful observation survives a source, criteria or custody drift
        # during reduction. Retain actual diagnostics rather than empty state.
        for record in item.binding.files:
            owner._verify_captured_file(record.snapshot, "WI-LEGACY-COMPLETION-DRIFT")
        item.verify()
    except _LedgerH1AcquisitionError as exc:
        fail(outer_errors, f"{exc.failure_id}: captured original compatibility acquisition unavailable: {exc.logical_ledger_path}")
    except owner.LifecycleError as exc:
        fail(outer_errors, f"{exc.failure_id}: {exc}")
    except RuntimeError as exc:
        fail(outer_errors, f"{getattr(exc, 'failure_id', 'WI-LEGACY-COMPLETION-HISTORY')}: {exc}")
    except (OSError, ValueError, TypeError) as exc:
        message = str(exc)
        fail(outer_errors, message if message.startswith("WI-") else f"WI-LEGACY-COMPLETION-HISTORY: {message}")
    if states:
        previous = states[-1]._current_result
        if type(previous) is _CurrentReductionV1:
            final_result = previous.receive(item, errors)
        else:
            fail(errors, "WI-LEDGER-CUSTODY-STALE-TARGET: current history result unavailable")
    states.clear()
    masks.clear()
    for operation, locator, failure_id, cause in required_acquisition_failures:
        fail(outer_errors, f"{failure_id}: required captured {operation} acquisition failed: {locator}: {cause}")
    if final_result is not None:
        composition_errors = []
        final_result = final_result.with_admission((*errors, *outer_errors), composition_errors)
        if final_result is None:
            errors = [*errors, *inner_errors, *outer_errors, *composition_errors]
        else:
            final_result.publish(states, masks)
            errors = list(CapturedWorkItemHistoryObservationV1._result_diagnostics(final_result,
                strict=binding.criteria.owner_contract == "current"))
    else:
        errors = [*errors, *inner_errors, *outer_errors]
    return CapturedWorkItemHistoryObservationV1(
        selection, digest, complete == [True] and not required_acquisition_failures
        and all(outcome == [True] for outcome in required_ledger_acquisition_by_path.values()), tuple(errors),
        states[-1] if states else None,
        MappingProxyType(masks[-1]) if masks else None,
        item,
    )


def validate_status(
    item: Path,
    context: LedgerValidationContextV1 | Sequence[Mapping[str, object]],
    errors: list[str],
    *,
    current_open_launch_ids: Sequence[str] | None = None,
) -> None:
    if type(context) is LedgerValidationContextV1:
        received = _receive_helper_context(context.rows, context, errors, target=item)
        if received is None:
            return
        rows, context, qualified, received_result = received
        if received_result is not None:
            errors.extend(received_result.veto_diagnostics)
        if qualified is not None:
            if not context._current_owner.inputs.selection_qualified():
                return
            if context.view is None or current_open_launch_ids is not None:
                current_open_launch_ids = tuple(event["runId"] for event in context._current_owner.result[3]
                                                if isinstance(event.get("runId"), str))
    elif not isinstance(context, Sequence) or isinstance(context, (str, bytes)) or any(
            not isinstance(event, Mapping) for event in context):
        fail(errors, "WI-LEDGER-CUSTODY-STALE-TARGET: status requires its local issued context or plain event values")
        return
    status_path = item / "status.md"
    owner = load_lifecycle_owner()
    evaluation = _context_evaluation(context) if isinstance(context, LedgerValidationContextV1) else None
    selected = next((predicate for predicate in evaluation.inputs.selection_inputs
                     if predicate.kind == "bytes" and predicate.path == status_path), None) if evaluation is not None else None
    try:
        if selected is not None:
            if not selected.accepted:
                fail(errors, "WI-LEDGER-CUSTODY-STALE-TARGET: selected status changed")
                return
            raw = selected.expected_bytes
        elif isinstance(status_path, _CapturedHistoryPath):
            raw = status_path.read_bytes()
        else:
            raw = owner.capture_board_status(item).data
        text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except owner.LifecycleError as exc:
        if exc.failure_id == "WI-CATEGORY-STATUS-MISSING":
            fail(errors, f"missing status.md: {status_path}")
        else:
            fail(errors, f"WI-LEDGER-CUSTODY-STALE-TARGET: transfer/status input is unreadable: {exc}")
        return
    except (OSError, UnicodeError) as exc:
        fail(errors, f"WI-LEDGER-CUSTODY-STALE-TARGET: transfer/status input is unreadable: {exc}")
        return
    if is_quick_fix_status_candidate(text):
        validate_quick_fix_status(text, errors)
        return
    if is_staged_status(text):
        validate_staged_status(text, errors)
        return
    for section in FULL_STATUS_SECTIONS:
        if section not in text:
            fail(errors, f"status.md missing section: {section}")

    if not isinstance(context, LedgerValidationContextV1):
        # Backward-compatible direct helper calls remain diagnostic-only. The
        # authorizing validate_work_item path always supplies the typed context.
        open_launch_ids = tuple(
            event.get("runId", "")
            for event in context
            if event.get("status") == "running"
        )
    elif context.view is not None:
        if current_open_launch_ids is None:
            fail(
                errors,
                "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: active status validation requires the current closure result",
            )
            return
        open_launch_ids = current_open_launch_ids
    else:
        open_launch_ids = context.group_open_launch_ids if current_open_launch_ids is None else current_open_launch_ids
    if open_launch_ids and "Primary task status**: closed" in text:
        fail(errors, "status.md cannot be closed while ledger has running agents")


def project_legacy_obligation_migrations(
    events: list[dict], raw_metadata: list[dict[str, object]], item: Path,
    *, active_migrations_out: dict[str, tuple[int, int]] | None = None,
) -> tuple[list[dict], dict[str, int], list[str]]:
    """Project valid V2 legacy-class anchors without mutating raw ledger history."""
    if active_migrations_out is not None:
        active_migrations_out.clear()
    counters = {"raw": len(events), "apply": 0, "revoke": 0, "projected": 0}
    if any(event.get("schemaVersion") == 3 for event in events) and any(
        event.get("eventKind") == LEGACY_MIGRATION_KIND for event in events
    ):
        return events, counters, [LEGACY_MIGRATION_V3_UNSUPPORTED]

    errors: list[str] = []
    positions: dict[str, list[int]] = {}
    terminals_by_launch: dict[str, list[int]] = {}
    for pos, event in enumerate(events):
        run_id = event.get("runId")
        if isinstance(run_id, str):
            positions.setdefault(run_id, []).append(pos)
        if event.get("eventKind") == "terminal" and isinstance(event.get("launchRunId"), str):
            terminals_by_launch.setdefault(event["launchRunId"], []).append(pos)

    active: dict[int, dict] = {}
    active_apply_positions: dict[int, int] = {}
    applies: dict[str, tuple[int, dict]] = {}
    revoked: set[str] = set()
    fatal_control_identity = False
    control_seen = {
        str(event["runId"]).casefold()
        for event in events
        if event.get("eventKind") != LEGACY_MIGRATION_KIND
        and isinstance(event.get("runId"), str)
    }
    migration_fields = {
        "migrationAction", "normalizationKind", "migratesRunId", "migratesEventSha256",
        "revokesMigrationRunId", "revokesMigrationEventSha256", "replacementEvent",
    }
    for pos, anchor in enumerate(events):
        kind = anchor.get("eventKind")
        if kind != LEGACY_MIGRATION_KIND:
            if migration_fields & set(anchor):
                errors.append(f"{anchor.get('runId')}: migration control fields require {LEGACY_MIGRATION_KIND}")
            continue
        control_errors: list[str] = []
        run_id = anchor.get("runId")
        identity_collision = isinstance(run_id, str) and run_id.casefold() in control_seen
        validate_event(anchor, item, control_seen, control_errors)
        if control_errors:
            errors.extend(control_errors)
            fatal_control_identity = fatal_control_identity or identity_collision
            continue
        action = anchor.get("migrationAction")
        if action not in {"apply", "revoke"}:
            errors.append(f"{anchor.get('runId')}: migrationAction must be apply or revoke")
            continue
        counters[action] += 1
        fixed = {
            "schemaVersion": 2, "role": "lead", "executionRole": "main",
            "status": "completed", "gate": "none",
        }
        if any(anchor.get(key) != wanted for key, wanted in fixed.items()):
            errors.append(f"{anchor.get('runId')}: migration control requires fixed Lead/main authority")
            continue
        if action == "apply":
            normalization_kind = anchor.get("normalizationKind", "invalid-finding-class")
            row = LEGACY_MIGRATION_NORMALIZATIONS.get(normalization_kind)
            if row is None or anchor.get("scope") != row["scope"]:
                errors.append(f"{anchor.get('runId')}: migration normalization kind/scope is invalid")
                continue
            target_id = anchor.get("migratesRunId")
            target_digest = anchor.get("migratesEventSha256")
            candidates = positions.get(target_id, []) if isinstance(target_id, str) else []
            if len(candidates) != 1 or candidates[0] >= pos:
                errors.append(f"{anchor.get('runId')}: migration target must be one unique earlier event")
                continue
            target_pos = candidates[0]
            target = events[target_pos]
            if target.get("schemaVersion") != 2 or target.get("eventKind") != "terminal" or target.get("eventKind") in {LEGACY_MIGRATION_KIND, "closure-invalidation"}:
                errors.append(f"{anchor.get('runId')}: migration target is not an eligible V2 terminal")
                continue
            recorded = raw_metadata[target_pos].get("sha256") if target_pos < len(raw_metadata) else None
            if target_digest != recorded:
                errors.append(f"{anchor.get('runId')}: migration target digest mismatch")
                continue
            if normalization_kind == "invalid-finding-class":
                if target.get("gate") != "REVISE":
                    errors.append(f"{anchor.get('runId')}: finding-class target is not REVISE")
                    continue
                if "findingClass" not in target or target.get("findingClass") in FINDING_CLASSES:
                    errors.append(f"{anchor.get('runId')}: migration target diagnostic set is not {{{LEDGER_EVENT_FINDING_CLASS_INVALID}}}")
                    continue
                normalized = {**target, "findingClass": "legacy-unclassified"}
            else:
                if not isinstance(target.get("scratchEvidence"), str):
                    errors.append(f"{anchor.get('runId')}: migration target does not carry string scratchEvidence")
                    continue
                normalized = {key: value for key, value in target.items() if key != "scratchEvidence"}
            candidate_errors: list[str] = []
            validate_event(normalized, item, set(), candidate_errors)
            if candidate_errors:
                errors.append(f"{anchor.get('runId')}: migration target retains another invalid diagnostic")
                continue
            replacement = anchor.get("replacementEvent")
            if replacement != normalized:
                errors.append(f"{anchor.get('runId')}: replacementEvent does not match closed normalization")
                continue
            if anchor.get("evidence") != [{"kind": "manual-check", "ref": row["evidence"].format(target=target_id, digest=target_digest)}]:
                errors.append(f"{anchor.get('runId')}: migration evidence does not match closed normalization")
                continue
            relation_error = migration_terminal_launch_relation_error(
                events, target_pos, item, (positions, terminals_by_launch), migration_pos=pos,
            )
            if relation_error is not None:
                errors.append(f"{anchor.get('runId')}: {relation_error}")
                continue
            if target_pos in active:
                errors.append(f"{anchor.get('runId')}: migration topology permits one apply per target")
                active.pop(target_pos, None)
                active_apply_positions.pop(target_pos, None)
                continue
            active[target_pos] = replacement
            active_apply_positions[target_pos] = pos
            applies[str(anchor.get("runId"))] = (target_pos, replacement, normalization_kind)
        else:
            apply_id = anchor.get("revokesMigrationRunId")
            apply_digest = anchor.get("revokesMigrationEventSha256")
            candidates = positions.get(apply_id, []) if isinstance(apply_id, str) else []
            if len(candidates) != 1 or candidates[0] >= pos or apply_id in revoked:
                errors.append(f"{anchor.get('runId')}: revoke must target one unique earlier active apply")
                continue
            apply_pos = candidates[0]
            apply_event = events[apply_pos]
            recorded = raw_metadata[apply_pos].get("sha256") if apply_pos < len(raw_metadata) else None
            if apply_event.get("eventKind") != LEGACY_MIGRATION_KIND or apply_event.get("migrationAction") != "apply" or apply_digest != recorded:
                errors.append(f"{anchor.get('runId')}: revoke must bind an earlier apply digest")
                continue
            applied = applies.get(str(apply_id))
            if applied is None:
                errors.append(f"{anchor.get('runId')}: revoke target apply is not active")
                continue
            row = LEGACY_MIGRATION_NORMALIZATIONS[applied[2]]
            if anchor.get("scope") != row["scope"] or anchor.get("evidence") != [{"kind": "manual-check", "ref": f"revoke {apply_id} {apply_digest}"}]:
                errors.append(f"{anchor.get('runId')}: revoke does not match referenced normalization")
                continue
            active.pop(applied[0], None)
            active_apply_positions.pop(applied[0], None)
            revoked.add(str(apply_id))

    if fatal_control_identity:
        counters["projected"] = 0
        return events, counters, errors
    if active_migrations_out is not None and not errors:
        active_migrations_out.update({
            str(events[target_pos]["runId"]): (target_pos, active_apply_positions[target_pos])
            for target_pos in active
        })
    effective = [
        active.get(pos, event)
        for pos, event in enumerate(events)
        if event.get("eventKind") != LEGACY_MIGRATION_KIND
    ]
    counters["projected"] = len(active)
    return effective, counters, errors


def _project_migration_rows(
    rows: tuple[LedgerProjectionRowV1, ...], item: Path
) -> tuple[tuple[LedgerProjectionRowV1, ...], dict[str, int], list[str]]:
    """Apply legacy migration without renumbering surviving physical sources."""
    events = _row_events(rows)
    effective, counters, errors = project_legacy_obligation_migrations(
        events, _row_metadata(rows), item
    )
    surviving = tuple(
        row for row in rows if row.event.get("eventKind") != LEGACY_MIGRATION_KIND
    )
    if len(effective) != len(surviving):
        # A rejected control topology deliberately returns the raw event list.
        if len(effective) == len(rows) and all(event is row.event for row, event in zip(rows, effective)):
            return rows, counters, errors
        _projection_fail(errors, "identity", "migration projection changed surviving row cardinality")
        return rows, counters, errors
    return (
        tuple(
            row if event is row.event else LedgerProjectionRowV1(
                copy.deepcopy(event), row.raw_line_ordinal, row.raw_line_sha256,
                row.raw_event_sha256, "migration-replaced",
            )
            for row, event in zip(surviving, effective)
        ),
        counters,
        errors,
    )


def reduce_v3_events(events: list[dict]) -> tuple[dict | None, list[str]]:
    """Reduce only V3 control events; legacy events remain readable, non-authorizing input."""

    v3_events = [event for event in events if event.get("schemaVersion") == 3]
    if not v3_events:
        return None, []
    owner = load_solution_attempt_owner()
    state: dict | None = None
    errors: list[str] = []
    for event in v3_events:
        result = owner.reduce_solution_attempt(state, event)
        if result.get("changed") is True and result.get("result") in {
            owner.OK,
            owner.CLASS_REJECTED,
        }:
            state = result.get("state")
            continue
        fail(
            errors,
            f"V3 event {event.get('eventId')}: reducer denied event with "
            f"{result.get('result')}",
        )
    return state, errors


def validate_solution_attempt_gate_binding(binding: object) -> dict[str, object]:
    """Validate an exact settled snapshot without granting lifecycle authority."""

    denied = {"result": "SOL-E001-STATE-INVALID", "eligible": False}
    required = {
        "owner",
        "routeEnabled",
        "routeBinding",
        "expectedRouteBinding",
        "launchState",
        "finalSnapshot",
        "expectedFinalSnapshot",
    }
    if not isinstance(binding, dict) or set(binding) != required:
        return denied
    if binding.get("owner") != "agent_run_store.commit_operation":
        return denied

    digest = re.compile(r"^[0-9a-f]{64}$", re.ASCII)
    route_binding = binding.get("routeBinding")
    expected_route_binding = binding.get("expectedRouteBinding")
    if binding.get("routeEnabled") is not True:
        return {"result": "SOL-E007-ENFORCEMENT-UNAVAILABLE", "eligible": False}
    if not all(
        isinstance(value, str) and digest.fullmatch(value) is not None
        for value in (route_binding, expected_route_binding)
    ) or route_binding != expected_route_binding:
        return {"result": "SOL-E007-ENFORCEMENT-UNAVAILABLE", "eligible": False}
    if binding.get("launchState") != "REAPED":
        return denied

    final_snapshot = binding.get("finalSnapshot")
    expected_snapshot = binding.get("expectedFinalSnapshot")
    if not all(
        isinstance(value, str) and digest.fullmatch(value) is not None
        for value in (final_snapshot, expected_snapshot)
    ):
        return denied
    if final_snapshot != expected_snapshot:
        return {"result": "SOL-E006-RECEIPT-STALE", "eligible": False}
    return {"result": "SOL-OK", "eligible": True}


def _bind_ordinary_invalidation(rows, validity, pos, inactive, errors, *, require_obligations=False):
    """Bind existing ordinary control/target identities, without deciding effect."""
    recovery = rows[pos].event
    recovery_id = recovery.get("runId")
    target_id = recovery.get("invalidatesRunId")
    if recovery.get("eventKind") != "closure-invalidation" or "invalidationMode" in recovery:
        return None
    positions = {}
    for index, row in enumerate(rows):
        run_id = row.event.get("runId")
        if isinstance(run_id, str):
            positions.setdefault(run_id, []).append(index)
    candidates = positions.get(target_id, []) if isinstance(target_id, str) else []
    if len(candidates) != 1 or candidates[0] >= pos:
        fail(errors, f"{recovery_id}: ledger-recovery:target-identity requires exactly one earlier event for {target_id!r}")
        return None
    target_pos = candidates[0]
    target_row = rows[target_pos]
    target = target_row.event
    if target_pos in inactive or target.get("eventKind") == "closure-invalidation":
        fail(errors, f"{recovery_id}: ledger-recovery:topology forbids duplicate, chain, cycle, or correction target {target_id}")
        return None
    legacy_revise = bool(not validity[target_pos].current_schema_valid
        and validity[target_pos].authority.revise_target_eligible
        and target.get("schemaVersion") == "1.0" and target.get("gate") == "REVISE")
    if not legacy_revise and (target.get("schemaVersion") != 2
        or target.get("eventKind") == "launch" or not isinstance(target.get("closesRunIds"), list)):
        fail(errors, f"{recovery_id}: ledger-recovery:target-ineligible {target_id}")
        return None
    individually_valid = legacy_revise or validity[target_pos].current_schema_valid
    if not individually_valid:
        fail(errors, f"{recovery_id}: ledger-recovery:target-per-event-invalid {target_id}")
        return None
    if recovery.get("invalidatesEventSha256") != target_row.raw_body_sha256:
        fail(errors, f"{recovery_id}: ledger-recovery:target-digest-mismatch {target_id}")
        return None
    if not legacy_revise and require_obligations:
        closes = target.get("closesRunIds")
        if not closes or len(set(closes)) != len(closes):
            fail(errors, f"{recovery_id}: ledger-recovery:target-ineligible {target_id}")
            return None
        for run_id in closes:
            found = positions.get(run_id, []) if isinstance(run_id, str) else []
            if len(found) != 1 or found[0] >= target_pos or rows[found[0]].event.get("gate") != "REVISE" \
                or not validity[found[0]].authority.revise_target_eligible \
                or rows[found[0]].event.get("workItem") != target.get("workItem"):
                fail(errors, f"{recovery_id}: ledger-recovery:target-obligation-identity {run_id!r}")
                return None
    return target_pos, legacy_revise


def _withhold_pending_closers(rows, validity, pending):
    """Reapply exact full-view dependencies after any filtering/mask recomputation."""
    held = {id(closer) for _control, closer in pending}
    return tuple(replace(entry, authority=replace(entry.authority, closer_eligible=False))
                 if id(row) in held else entry for row, entry in zip(rows, validity))


def _resolve_closure_invalidations_from_inputs(
    rows: Sequence[RuntimeLedgerRowV1], validity: Sequence[LedgerEventValidityV1],
    errors: list[str], telemetry: dict[str, int] | None = None, *,
    context: LedgerValidationContextV1 | None = None,
    pending_closing_effects_out: list[tuple[RuntimeLedgerRowV1, RuntimeLedgerRowV1]] | None = None,
    _item: Path | None = None,
    _inputs: _CurrentEvidenceV1 | None = None,
) -> set[int]:
    """Resolve warranted invalidations and exact nonauthorizing dependencies."""
    if len(rows) != len(validity):
        fail(errors, "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: invalidation row/validity cardinality differs")
        return set()
    if not _sealed_context_is_bound(rows, context, errors, target=_SOURCE_OWNED_CURRENT_TARGET):
        return set()
    tel = telemetry if telemetry is not None else {}
    inactive = set()
    pending = []
    for pos, recovery_row in enumerate(rows):
        recovery = recovery_row.event
        if recovery.get("eventKind") != "closure-invalidation" or "invalidationMode" in recovery:
            continue
        preserved = recovery_row.epoch in {"historical-custody", "sealed-prefix"}
        if not validity[pos].current_schema_valid:
            continue
        binding = _bind_ordinary_invalidation(rows, validity, pos, inactive, errors)
        if binding is None:
            continue
        target_pos, legacy_revise = binding
        if legacy_revise and not preserved:
            inactive.add(target_pos)
            tel["recovery-accepted"] = tel.get("recovery-accepted", 0) + 1
            continue
        if legacy_revise:
            fail(errors, f"{recovery.get('runId')}: ledger-recovery:target-ineligible preserved legacy target")
            continue
        available = _withhold_pending_closers(rows, validity, pending)
        before_positions = [index for index in range(target_pos) if index not in inactive]
        with_positions = before_positions + [target_pos]
        before_errors, with_errors = [], []
        for positions, observations in ((before_positions, before_errors), (with_positions, with_errors)):
            view_rows = tuple(rows[i] for i in positions)
            view_validity = tuple(available[i] for i in positions)
            if _item is not None:
                masks = _derive_authority_masks(view_rows,
                    tuple(validity[i].current_schema_valid for i in positions), _item,
                    _definition="current", _inputs=_inputs, _diagnostics=observations,
                    _history_custody=context.history_custody if context is not None else (),
                    _selection_qualified=_inputs.authority_qualified() if _inputs is not None else True)
                view_validity = tuple(LedgerEventValidityV1(validity[i].current_schema_valid, mask)
                                      for i, mask in zip(positions, masks))
                view_validity = _withhold_pending_closers(view_rows, view_validity, pending)
            _validate_closure_authority(view_rows, observations, validity=view_validity,
                _review_item=_item, _review_inputs=_inputs)
        introduced = with_errors[len(before_errors):] if with_errors[:len(before_errors)] == before_errors else with_errors
        if preserved or not introduced:
            if _bind_ordinary_invalidation(rows, validity, pos, inactive, errors, require_obligations=True) is None:
                continue
            pending.append((recovery_row, rows[target_pos]))
            if recovery_row.epoch != "historical-custody":
                fail(errors, f"{recovery.get('runId')}: ledger-recovery:target-authoritative {recovery.get('invalidatesRunId')} (pending current effect)")
            continue
        inactive.add(target_pos)
        tel["recovery-accepted"] = tel.get("recovery-accepted", 0) + 1
    if pending_closing_effects_out is not None:
        pending_closing_effects_out.extend(pending)
    return inactive


def _receive_helper_context(rows, context, errors, *, target):
    if not _sealed_context_is_bound(rows, context, errors, target=target):
        return None
    owner = _context_evaluation(context)
    if owner is None:
        if any(row.event.get("eventKind") in {"launch", "terminal"} or "launchRunId" in row.event for row in rows):
            fail(errors, "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: launch-bound current authority requires an issued context")
            return None
        return rows, context, None, None
    if owner.borrowed_context is context:
        return rows, context, None, None
    result = owner.receive_again(fresh=True)
    return result.context.rows, result.context, result[1], result


def _qualified_validity(rows, supplied, qualified, errors):
    supplied = _closure_validity(rows, supplied, errors)
    if qualified is None and any(row.event.get("eventKind") in {"launch", "terminal"}
                                 or "launchRunId" in row.event for row in rows):
        fail(errors, "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: launch-bound current authority lacks owned qualification")
        return None
    if supplied is None or qualified is None:
        return supplied
    return tuple(LedgerEventValidityV1(left.current_schema_valid and right.current_schema_valid,
        LedgerAuthorityV1(*(getattr(left.authority, name) and getattr(right.authority, name)
                           for name in LedgerAuthorityV1.__dataclass_fields__)))
        for left, right in zip(supplied, qualified))


def resolve_closure_invalidations(
    rows: Sequence[RuntimeLedgerRowV1], validity: Sequence[LedgerEventValidityV1],
    errors: list[str], telemetry: dict[str, int] | None = None, *,
    context: LedgerValidationContextV1 | None = None,
    pending_closing_effects_out: list[tuple[RuntimeLedgerRowV1, RuntimeLedgerRowV1]] | None = None,
) -> set[int]:
    if context is None and rows and isinstance(rows[0], Mapping):
        rows = _runtime_rows_from_events(rows)
    received = _receive_helper_context(rows, context, errors, target=_SOURCE_OWNED_CURRENT_TARGET)
    if received is None:
        return set()
    rows, context, qualified, received_result = received
    if received_result is not None:
        errors.extend(received_result.diagnostics)
    validity = _qualified_validity(rows, validity, qualified, errors)
    if validity is None:
        return set()
    owner = _context_evaluation(context)
    return _resolve_closure_invalidations_from_inputs(rows, validity,
        [] if received_result is not None else errors, telemetry,
        context=context, pending_closing_effects_out=pending_closing_effects_out,
        _item=owner.item if owner is not None else None, _inputs=owner.inputs if owner is not None else None)


def _reduce_current_state_from_inputs(
    rows: Sequence[RuntimeLedgerRowV1],
    item: Path,
    errors: list[str],
    telemetry: dict[str, int] | None,
    *,
    context: LedgerValidationContextV1 | None,
    _inputs: _CurrentEvidenceV1,
    public_derive: bool = True,
    _relation_diagnostics_out: list[str] | None = None,
    _admission_rows: Sequence[RuntimeLedgerRowV1] | None = None,
) -> tuple[
    tuple[int, ...],
    tuple[LedgerEventValidityV1, ...],
    list[Mapping[str, object]],
    list[Mapping[str, object]],
]:
    """Own validity, invalidation, and one effective closure reduction."""

    if not _sealed_context_is_bound(rows, context, errors, target=item):
        return (), (), [], []
    for row in rows:
        if row.projection_transformation == "transferred" and not _qualified_transferred_review(row, item, _inputs):
            fail(errors, "WI-OBLIGATION-TRANSFER-OWNER: transferred review lacks its bound selected source grant")
    validity = (derive_event_validity(rows, item, errors, context=context) if public_derive else
        _derive_event_validity_from_inputs(rows, item, errors, context=context, _inputs=_inputs,
                                          _admission_rows=_admission_rows))
    baseline_errors: list[str] = []
    baseline_revise, baseline_launches = _validate_closure_authority(
        rows, baseline_errors, validity=validity, _review_item=item, _review_inputs=_inputs
    )
    relation_errors = []
    pending: list = []
    inactive = _resolve_closure_invalidations_from_inputs(
        rows, validity, relation_errors, telemetry, context=context, pending_closing_effects_out=pending,
        _item=item, _inputs=_inputs,
    )
    active_positions = tuple(
        position for position in range(len(rows)) if position not in inactive
    )
    active_rows = tuple(rows[position] for position in active_positions)
    active_current_validity = tuple(
        validity[position].current_schema_valid for position in active_positions
    )
    qualification_errors = []
    qualification_observations = []
    active_masks = _derive_authority_masks(
        active_rows, active_current_validity, item,
        context.historical_pass_custody if context is not None else None,
        _inputs=_inputs,
        _history_custody=context.history_custody if context is not None else (),
        _selection_qualified=_inputs.authority_qualified(),
        _diagnostics=qualification_errors,
        _qualification_observations_out=qualification_observations,
        _telemetry=telemetry,
        _admission_rows=(_admission_rows if _admission_rows is not None else
            _context_evaluation(context).base_rows if context is not None else rows),
        _definition="current",
    )
    active_validity = tuple(
        LedgerEventValidityV1(current_schema_valid, authority)
        for current_schema_valid, authority in zip(
            active_current_validity, active_masks
        )
    )
    active_validity = _withhold_pending_closers(active_rows, active_validity, pending)
    effective_validity = [
        LedgerEventValidityV1(entry.current_schema_valid, _NO_LEDGER_AUTHORITY)
        for entry in validity
    ]
    for position, row_validity in zip(active_positions, active_validity):
        effective_validity[position] = row_validity
    closure_errors = []
    open_revise, open_launches = _validate_closure_authority(
        active_rows, closure_errors, telemetry, validity=active_validity,
        _review_item=item, _review_inputs=_inputs
    )
    if telemetry is not None:
        reopened_revise = max(0, len(open_revise) - len(baseline_revise))
        reopened_launch = max(0, len(open_launches) - len(baseline_launches))
        if reopened_revise:
            telemetry["recovery-reopened-revise"] = (
                telemetry.get("recovery-reopened-revise", 0) + reopened_revise
            )
        if reopened_launch:
            telemetry["recovery-reopened-launch"] = (
                telemetry.get("recovery-reopened-launch", 0) + reopened_launch
            )
    if _inputs.qualification_observations is None:
        _inputs.qualification_observations = tuple(qualification_observations)
    if _inputs.relation_diagnostics is None:
        _inputs.relation_diagnostics = (*relation_errors, *closure_errors)
    (errors if _relation_diagnostics_out is None else _relation_diagnostics_out).extend(_inputs.relation_diagnostics)
    if _relation_diagnostics_out is None:
        errors.extend(value.diagnostic for value in _inputs.qualification_observations)
    return active_positions, tuple(effective_validity), open_revise, open_launches


def _reduce_effective_current_state(
    rows: Sequence[RuntimeLedgerRowV1], item: Path, errors: list[str],
    telemetry: dict[str, int] | None, *, context: LedgerValidationContextV1 | None,
) -> tuple[tuple[int, ...], tuple[LedgerEventValidityV1, ...],
           list[Mapping[str, object]], list[Mapping[str, object]]]:
    if context is None and rows and isinstance(rows[0], Mapping):
        rows = _runtime_rows_from_events(rows)
    if not _sealed_context_is_bound(rows, context, errors, target=item):
        return (), (), [], []
    current = _context_evaluation(context)
    if current is not None:
        if current.borrowed_context is context:
            return _reduce_current_state_from_inputs(rows, item, errors, telemetry,
                context=context, _inputs=current.inputs)
        result = current.receive_again(fresh=True)
        errors.extend(result.diagnostics)
        if telemetry is not None:
            for name, value in result.telemetry.items():
                telemetry[name] = telemetry.get(name, 0) + value
        return result
    inputs = _CurrentEvidenceV1()
    _derive_event_validity_from_inputs(rows, item, [], context=None, _inputs=inputs)
    try:
        _current_rows_image(tuple(rows))
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raw_errors = []
        values = _reduce_current_state_from_inputs(rows, item, raw_errors, telemetry,
            context=None, _inputs=inputs, public_derive=False)
        if inputs.receive():
            raw_errors = []
            values = _reduce_current_state_from_inputs(rows, item, raw_errors, telemetry,
                context=None, _inputs=inputs, public_derive=False)
        errors.extend(raw_errors)
        return values
    current = _CurrentLedgerEvaluationV1(item,
        context.selected_ledger_path if context is not None else "", b"", rows,
        context.historical_pass_custody if context is not None else None,
        context=context, normalized_rows=True, inputs=inputs, native_rows=())
    result = current.complete()
    errors.extend(result.diagnostics)
    if telemetry is not None:
        for name, value in result.telemetry.items():
            telemetry[name] = telemetry.get(name, 0) + value
    return result


def validate_work_item(
    item: Path,
    ledger_path: Path | None = None,
    strict_revise: bool = True,
    telemetry: dict[str, int] | None = None,
    validate_status_file: bool = True,
    projection_manifest_blobs: dict[str, bytes] | None = None,
    projection_registry_bytes: bytes | None = None,
    compatibility_artifacts: LedgerCompatibilityArtifactSetV1 | None = None,
    obligation_state_out: list[WorkItemObligationStateV1] | None = None,
    authority_state_out: list[dict[int, LedgerAuthorityV1]] | None = None,
    historical_pass_custody_blobs: Mapping[str, bytes] | None = None,
    selected_ledger_bytes: bytes | None = None,
    *, ledger_acquisition_complete_out: list[bool] | None = None,
    selected_ledger_absent: bool = False, ledger_resource_budget=None,
    transition_resource_budget=None,
) -> list[str]:
    """ledger_path: candidate-validation seam — validate THIS file instead of the live
    ledger (the atomic-write flow validates its temp candidate before os.replace).
    strict_revise: open v2 REVISE obligations are errors (decision item 3: a validation
    tool's job is failing); pass False only for triage sessions.
    H1 admission authenticates metadata and joint selection first; ordinary nonmembers
    do not acquire unrelated participant content or historical authority.
    selected_ledger_bytes: the caller's captured candidate image; all selected-ledger
    parsing and custody resolution use this image without reacquiring live bytes.
    selected_ledger_absent: frozen absence, mutually exclusive with captured bytes;
    grants ledger-free selection only through the existing live quick-fix contract.
    Omitted bytes and absence preserve legacy acquisition.
    """
    errors: list[str] = []
    ledger_resource_budget = _operation_ledger_resource_budget(ledger_resource_budget)
    # A local parsing pair does not replace the enclosing operation's still-
    # preparatory admission. Inherited acquisition transports the caller/held
    # pair; omitted input remains descriptor-bound until actual admission.
    acquisition_budget = ledger_resource_budget
    if not isinstance(selected_ledger_absent, bool) or (
        selected_ledger_absent and selected_ledger_bytes is not None
    ):
        fail(errors, "WI-LEDGER-CUSTODY-STALE-TARGET: inconsistent captured selected ledger presence/absence")
        return errors
    if selected_ledger_bytes is not None and not isinstance(selected_ledger_bytes, bytes):
        fail(errors, "WI-LEDGER-CUSTODY-STALE-TARGET: captured selected ledger must be bytes")
        return errors
    if compatibility_artifacts is not None and (
        ledger_path is not None
        or projection_manifest_blobs is not None
        or projection_registry_bytes is not None
    ):
        fail(
            errors,
            "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: compatibility artifacts cannot be mixed with older candidate inputs",
        )
        return errors
    selected_ledger = ledger_path or (
        item._at(item.binding.repository_root / item.binding.original_ledger_path)
        if isinstance(item, _CapturedHistoryPath) else item / "agent-runs.jsonl"
    )
    root = repo_root_for(item)
    live_compatibility_observed = bool(
        root is not None
        and _ledger_h1_live_participants_exist(root, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
    )
    effective_compatibility_artifacts = compatibility_artifacts
    validated_h1_partition: tuple[
        str, str, str, str, tuple[tuple[int, str], ...]
    ] | None = None
    selected_identity: str | None = None
    selected_context: LedgerValidationContextV1 | None = None
    if effective_compatibility_artifacts is not None or live_compatibility_observed:
        if root is None:
            fail(errors, "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: work item has no repository root")
            return errors
        target = _projection_target_identity(item, selected_ledger, errors)
        if target is None:
            return errors
        selected_identity = f"{target[1]}/agent-runs.jsonl"
        if ledger_path is not None and selected_ledger_bytes is None and not selected_ledger_absent:
            try:
                selected_ledger_bytes = read_ledger_bytes(selected_ledger, ledger_resource_budget)
            except (OSError, ValueError) as exc:
                fail(errors, f"cannot read ledger: {selected_ledger}: {exc}")
                return errors
        resolution = _resolve_ledger_h1_selected(
            root, item, selected_identity, compatibility_artifacts=effective_compatibility_artifacts,
            historical_pass_custody_blobs=historical_pass_custody_blobs,
            selected_ledger_bytes=selected_ledger_bytes,
            selected_ledger_absent=selected_ledger_absent,
            ledger_acquisition_complete_out=ledger_acquisition_complete_out, ledger_resource_budget=ledger_resource_budget
        , transition_resource_budget=transition_resource_budget)
        if resolution.classification == "invalid":
            assert resolution.context is not None
            errors.extend(resolution.context.observation.diagnostics)
            return errors
        if resolution.classification == "ordinary-nonmember":
            live_compatibility_observed = False
            effective_compatibility_artifacts = None
            validated_h1_partition = (
                resolution.partition.h1_projection_partition
                if resolution.partition is not None else None
            )
        else:
            selected_context = resolution.context
            assert selected_context is not None
            selected_identity = selected_context.selected_ledger_path
    if effective_compatibility_artifacts is not None or live_compatibility_observed:
        if root is None:
            fail(errors, "WI-LEDGER-COMPAT-EFFECTIVE-VIEW-BYPASS: work item has no repository root")
            return errors
        if selected_identity is None:
            selected_identity = selected_ledger.absolute().relative_to(root.absolute()).as_posix()
        context = selected_context or load_effective_ledger_view(
            root,
            item,
            selected_identity,
            compatibility_artifacts=effective_compatibility_artifacts,
            historical_pass_custody_blobs=historical_pass_custody_blobs,
            selected_ledger_bytes=selected_ledger_bytes,
            selected_ledger_absent=selected_ledger_absent,
            ledger_acquisition_complete_out=ledger_acquisition_complete_out, ledger_resource_budget=ledger_resource_budget
        , transition_resource_budget=transition_resource_budget)
        if _context_evaluation(context) is None:
            errors.extend(context.observation.diagnostics)
        if telemetry is not None and context.observation.disposition_notices:
            key = "ledger-compat-suffix-disposed-nonauthorizing"
            telemetry[key] = telemetry.get(key, 0) + len(
                context.observation.disposition_notices
            )
        if context.view is None:
            if context.observation.activation_state == "revoked":
                raw_events = [dict(row.event) for row in context.rows]
                _, v3_errors = reduce_v3_events(raw_events)
                errors.extend(v3_errors)
                validate_scratch_ownership(raw_events, item, errors)
                admission_diagnostics = tuple(errors)
                reduction = _reduce_effective_current_state(
                        context.rows,
                        item,
                        errors,
                        telemetry,
                        context=context,
                    )
                if isinstance(reduction, _CurrentReductionV1):
                    reduction = reduction.with_admission(admission_diagnostics, errors)
                    if reduction is None:
                        return errors
                    status_errors = []
                    if validate_status_file:
                        reduction = reduction.consume_status(item, status_errors, tuple(
                            event["runId"] for event in reduction[3] if isinstance(event.get("runId"), str)))
                    if reduction is None:
                        return [*errors, *status_errors]
                    errors = [*reduction.diagnostics, *reduction.obligation_diagnostics(strict=strict_revise)]
                    reduction.publish(obligation_state_out, authority_state_out)
            return errors
        admission_diagnostics = tuple(errors)
        reduction = _reduce_effective_current_state(
                context.rows,
                item,
                errors,
                telemetry,
                context=context,
            )
        if isinstance(reduction, _CurrentReductionV1):
            reduction = reduction.with_admission(admission_diagnostics, errors)
            if reduction is None:
                return errors
            status_errors = []
            if validate_status_file:
                reduction = reduction.consume_status(item, status_errors, tuple(
                    event["runId"] for event in reduction[3] if isinstance(event.get("runId"), str)))
            if reduction is None:
                return [*errors, *status_errors]
            errors = [*reduction.diagnostics, *reduction.obligation_diagnostics(strict=strict_revise)]
            reduction.publish(obligation_state_out, authority_state_out)
        return errors
    status_path = item / "status.md"
    inputs = _CurrentEvidenceV1()
    status_bytes = None
    owner = load_lifecycle_owner()
    try:
        if isinstance(status_path, _CapturedHistoryPath):
            status_bytes = inputs.read_selection(status_path) if status_path.exists() else None
        else:
            try:
                status = owner.capture_board_status(item)
            except owner.LifecycleError as exc:
                if exc.failure_id != "WI-CATEGORY-STATUS-MISSING":
                    raise
            else:
                status_bytes = status.data
                inputs.bind_selection(status_path, status_bytes, snapshot=status)
        status_text = status_bytes.decode("utf-8", errors="strict") if status_bytes is not None else ""
    except (OSError, UnicodeError, ValueError, owner.LifecycleError) as exc:
        fail(errors, f"WI-LEDGER-CUSTODY-STALE-TARGET: transfer/status input is unreadable: {exc}")
        if ledger_acquisition_complete_out is not None:
            ledger_acquisition_complete_out.append(False)
        return errors
    # V1 keeps an undelegated quick-fix ledger-free.  A staged/full item and an
    # explicitly supplied candidate ledger retain the exact fail-closed behavior.
    ledger_free_quick_fix = (
        ledger_path is None
        and selected_ledger_bytes is None
        and (selected_ledger_absent or not selected_ledger.exists())
        and is_quick_fix_status(status_text)
    )
    raw_metadata: list[dict[str, object]] = []
    ledger_bytes = b""
    if not ledger_free_quick_fix:
        if selected_ledger_absent:
            fail(errors, f"missing ledger: {selected_ledger}")
            events = []
            if ledger_acquisition_complete_out is not None:
                ledger_acquisition_complete_out.append(False)
        else:
            try:
                ledger_bytes, snapshot = _read_ledger_image(selected_ledger, ledger_resource_budget,
                                                          source_bytes=selected_ledger_bytes)
                if selected_ledger_bytes is None or isinstance(selected_ledger, _CapturedHistoryPath):
                    inputs.bind_selection(selected_ledger, ledger_bytes, snapshot=snapshot)
            except (OSError, ValueError) as exc:
                fail(errors, f"cannot read ledger: {selected_ledger}: {exc}")
                events = []
                if ledger_acquisition_complete_out is not None:
                    ledger_acquisition_complete_out.append(False)
            else:
                if ledger_resource_budget is None:
                    transfer_ledger_bytes: dict[str, bytes] = {}
                    transfer_authority_bytes: dict[str, bytes] = {}
                    relation_errors: list[str] = []
                    relation = (
                        _transfer_status_relation(
                            item, relation_errors, selected_status_bytes=status_bytes
                        )
                        if status_bytes is not None else None
                    )
                    if relation_errors:
                        errors.extend(relation_errors)
                        if ledger_acquisition_complete_out is not None:
                            ledger_acquisition_complete_out.append(False)
                        return errors
                    if relation is not None:
                        if root is None:
                            fail(errors, "WI-OBLIGATION-TRANSFER-OWNER: successor has no repository root")
                            if ledger_acquisition_complete_out is not None:
                                ledger_acquisition_complete_out.append(False)
                            return errors
                        source_slug, operation_id = relation
                        lifecycle = load_lifecycle_owner()
                        try:
                            source_item = lifecycle.resolve_category(
                                root, f"work-item:{source_slug}"
                            )
                        except lifecycle.LifecycleError as exc:
                            fail(errors, f"{exc.failure_id}: {exc}")
                            if ledger_acquisition_complete_out is not None:
                                ledger_acquisition_complete_out.append(False)
                            return errors
                        transfer_errors: list[str] = []
                        _transfer_receipts(
                            root,
                            transfer_errors,
                            selected_source_item=source_item,
                            selected_operation_id=operation_id,
                            _inputs=inputs,
                            captured_ledger_bytes_out=transfer_ledger_bytes,
                            captured_authority_bytes_out=transfer_authority_bytes,
                        )
                        if transfer_errors:
                            errors.extend(transfer_errors)
                            if ledger_acquisition_complete_out is not None:
                                ledger_acquisition_complete_out.append(False)
                            return errors
                        transfer_authority_bytes[str(status_path)] = status_bytes
                    charged_transfer_authorities = {
                        identity: raw
                        for identity, raw in transfer_authority_bytes.items()
                        if Path(identity).name == "lifecycle-transition-receipt.json"
                        or Path(identity).parent.name == "ledger-migration-receipts"
                    }
                    demand = inspect_ledger_resource_demand(
                        selected_ledger,
                        None,
                        source_bytes=ledger_bytes,
                        participants=transfer_ledger_bytes,
                        byte_participants=charged_transfer_authorities,
                    )
                    ledger_resource_budget = resolve_ledger_resource_budget(demand=demand)
                events = load_jsonl(
                    selected_ledger, errors, raw_metadata, ledger_bytes,
                    ledger_acquisition_complete_out=ledger_acquisition_complete_out, ledger_resource_budget=ledger_resource_budget
                )
    else:
        events = []
        if ledger_acquisition_complete_out is not None:
            ledger_acquisition_complete_out.append(True)
    historical_pass_custody, custody_errors = _resolve_historical_pass_custody_from_inputs(
        item, ledger_bytes, events, raw_metadata,
        candidate_blobs=historical_pass_custody_blobs, ledger_resource_budget=ledger_resource_budget,
        _inputs=inputs,
    )
    errors.extend(custody_errors)
    rows = _ledger_projection_rows(events, raw_metadata, errors)
    native_rows = _runtime_rows_from_projection(rows)
    shape_rows, projection_counters, projection_errors = _project_manifest_rows(
        rows, item, selected_ledger, ledger_bytes,
        manifest_blobs=projection_manifest_blobs,
        registry_bytes=projection_registry_bytes,
        validated_h1_partition=validated_h1_partition,
    )
    errors.extend(projection_errors)
    native_effective_rows, migration_counters, migration_errors = _project_migration_rows(shape_rows, item)
    errors.extend(migration_errors)
    native_effective_events = _row_events(native_effective_rows)
    if ledger_path is not None and any(event.get("schemaVersion") == 3 for event in events):
        fail(errors, "legacy V1/V2 writer refuses a ledger containing schemaVersion 3")
    _, v3_errors = reduce_v3_events(events)
    errors.extend(v3_errors)
    validate_scratch_ownership(native_effective_events, item, errors)
    inherited_rows = _inherited_transfer_rows(item, errors, ledger_resource_budget=acquisition_budget,
        transition_resource_budget=transition_resource_budget, _inputs=inputs)
    effective_rows = inherited_rows + native_effective_rows
    effective_events = _row_events(effective_rows)
    root_relative = (
        selected_ledger.absolute().relative_to(root.absolute()).as_posix()
        if root is not None else str(selected_ledger)
    )
    if inherited_rows and any(
        row.event.get("invalidationMode") in {_INVALID_CURRENT_DISPOSITION_MODE, _HISTORY_CUSTODY_MODE}
        for row in native_effective_rows
    ):
        fail(errors, "WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET: inherited rows cannot share recovery")
    current = _CurrentLedgerEvaluationV1(item, root_relative, ledger_bytes,
        _runtime_rows_from_projection(effective_rows), historical_pass_custody,
        historical_pass_custody_blobs, inputs=inputs, selection_diagnostics=tuple(errors),
        native_rows=native_rows)
    reduction = current.complete()
    errors = list(reduction.diagnostics)
    if telemetry is not None:
        for name, value in reduction.telemetry.items():
            telemetry[name] = telemetry.get(name, 0) + value
    context = reduction.context
    runtime_rows, history_holds = context.rows, context.history_custody
    active_positions, event_validity, open_revise, open_launches = reduction
    active_events = [effective_events[pos] for pos in active_positions]
    active_rows = [runtime_rows[pos] for pos in active_positions]
    active_validity = [event_validity[pos] for pos in active_positions]
    if telemetry is not None:
        for name, value in migration_counters.items():
            telemetry[f"ledger-migration-{name}"] = value
        for name, value in projection_counters.items():
            telemetry[f"ledger-migration-{name}"] = value
    status_errors = []
    is_monthly_archive = (
        len(item.parts) >= 3
        and item.parent.parent.name == "archive"
        and re.fullmatch(r"\d{4}-\d{2}", item.parent.name) is not None
    )
    closure_path = item / "closure.md"
    archived_v1_closure = False
    if is_monthly_archive and closure_path.is_file():
        closure_text = closure_path.read_text(encoding="utf-8", errors="replace")
        archived_v1_closure = all(
            re.search(rf"(?im)^\s*{re.escape(field)}\s*:\s*\S", closure_text)
            for field in ("Closed", "Outcome", "Evidence", "Residual risk")
        )
    if validate_status_file and not (is_monthly_archive and archived_v1_closure):
        current_open_launch_ids = tuple(sorted(
            {event["runId"] for event in open_launches if isinstance(event.get("runId"), str)}
            | {event["runId"] for event, row_validity in zip(active_events, active_validity)
               if row_validity.current_schema_valid and event.get("status") == "running"
               and isinstance(event.get("runId"), str)}, key=lambda value: value.encode("utf-8")))
        reduction = reduction.consume_status(item, status_errors, current_open_launch_ids)
        if reduction is None:
            return [*errors, *status_errors]
    reduction.publish(obligation_state_out, authority_state_out)
    return [*reduction.diagnostics, *reduction.obligation_diagnostics(strict=strict_revise)]


def _serialize_obligations(state: WorkItemObligationStateV1) -> dict[str, object]:
    """Expose only typed source identities and declared artifact/lane fields."""
    def row(value: WorkItemObligationRowV1) -> dict[str, object]:
        return {
            "runId": value.run_id,
            "rawLineOrdinal": value.raw_line_ordinal,
            "rawLineSha256": value.raw_line_sha256,
            "rawEventSha256": value.raw_event_sha256,
            "projectedEventSha256": value.projected_event_sha256,
            "sourceKind": value.source_kind,
            "obligationId": value.obligation_id,
            "predecessorOperationId": value.predecessor_operation_id,
            "artifact": value.event.get("artifact") if isinstance(value.event.get("artifact"), str) else None,
            "lane": value.event.get("lane") if isinstance(value.event.get("lane"), str) else None,
        }

    return {
        "openLaunches": [row(value) for value in state.open_launches],
        "openRevises": [row(value) for value in state.open_revise],
        "unresolvedHistory": [
            {
                "sourcePrefixSha256": value.source_prefix_sha256,
                "sourcePrefixBytes": value.source_prefix_bytes,
                "rawLineOrdinal": value.raw_line_ordinal,
                "rawLineSha256": value.raw_line_sha256,
                "admissionRunId": value.admission_run_id,
                "dispositionRunId": value.disposition_run_id,
                "runId": value.event.get("runId") if isinstance(value.event.get("runId"), str) else None,
            }
            for value in state.unresolved_history
        ],
    }


def _obligations_observation(
    item: Path, ledger_path: Path | None, strict: bool, telemetry: dict[str, int], ledger_resource_budget=None,
*, transition_resource_budget=None) -> dict[str, object]:
    selected = ledger_path or (item / "agent-runs.jsonl")
    root = repo_root_for(item)
    ledger_identity = (
        selected.relative_to(root).as_posix()
        if root is not None and selected.is_relative_to(root)
        else selected.as_posix()
    )
    payload: dict[str, object] = {
        "schemaVersion": 1, "workItem": item.name, "ledgerPath": ledger_identity,
        "ledgerSha256": None, "selection": "candidate" if ledger_path else "live",
        "strict": strict, "obligations": None, "diagnostics": [], "result": "FAIL",
    }
    states: list[WorkItemObligationStateV1] = []
    acquisition_complete: list[bool] = []
    try:
        captured = None
        owner = load_lifecycle_owner()
        selection_evidence = []
        try:
            # Capture absence through its owner, not a failed file capture:
            # missing, unreadable and drifting files share the latter's error.
            selected_absent = owner._observe_project_path_at(
                selected, "file", selection_evidence, "WI-LEDGER-RESOURCE-DRIFT"
            ) is None
            if not selected_absent:
                captured = read_ledger_bytes(selected, ledger_resource_budget)
            owner._verify_project_binding_evidence(
                tuple(selection_evidence), "WI-LEDGER-RESOURCE-DRIFT"
            )
        except owner.LifecycleError as exc:
            raise ValueError(f"{exc.failure_id}: {exc}") from exc
        if selected_absent:
            if ledger_path is None:
                status = item / "status.md"
                if status.exists() and is_quick_fix_status(status.read_text(encoding="utf-8")):
                    payload["selection"] = "ledger-free"
        else:
            payload["ledgerSha256"] = hashlib.sha256(captured).hexdigest()
        errors = validate_work_item(
            item, ledger_path=ledger_path, strict_revise=strict, telemetry=telemetry,
            obligation_state_out=states, selected_ledger_bytes=captured,
            selected_ledger_absent=selected_absent,
            ledger_acquisition_complete_out=acquisition_complete, ledger_resource_budget=ledger_resource_budget
        , transition_resource_budget=transition_resource_budget)
        if acquisition_complete == [True] and states:
            payload["obligations"] = _serialize_obligations(states[-1])
        elif not errors:
            errors.append("selected-ledger acquisition or obligation projection unavailable")
        payload["diagnostics"] = errors
        payload["result"] = "FAIL" if errors else "PASS"
    except (OSError, UnicodeError, ValueError) as exc:
        payload["diagnostics"] = [f"cannot observe work-item obligations: {exc}"]
    return payload


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-item", required=True, help="Path to one work-items/active/<item> directory")
    parser.add_argument("--ledger-path", help="Validate this candidate ledger file instead of the item's live agent-runs.jsonl")
    parser.add_argument("--no-strict-revise", action="store_true", help="Do not fail on open v2 REVISE obligations (triage only)")
    parser.add_argument("--telemetry", action="store_true", help="Print closure rule-fire counters")
    parser.add_argument("--obligations-json", action="store_true", help="Emit a captured selected-ledger obligation observation as JSON")
    add_ledger_resource_arguments(parser)
    lifecycle = load_lifecycle_owner()
    lifecycle.add_transition_resource_arguments(parser)
    args = parser.parse_args(argv)
    try:
        ledger_resource_budget = (None if args.ledger_max_events is None and args.ledger_max_bytes is None
            else resolve_ledger_resource_budget(args.ledger_max_events, args.ledger_max_bytes))
        transition_resource_budget = lifecycle._transition_cli_budget(args)
        transition_output_ceiling = lifecycle._transition_cli_budget(args, output=True)
    except (ValueError, lifecycle.LifecycleError) as exc:
        parser.error(str(exc))

    item = Path(args.work_item).resolve()
    repository = repo_root_for(item)
    transition_inputs = None
    if repository is not None:
        transition_inputs = lifecycle.select_transition_resource_inputs(repository, input_role="repository-root",
            read_admission=args.transition_read_admission, acquisition_ceiling=transition_resource_budget,
            output_ceiling=transition_output_ceiling)
        transition_resource_budget = transition_inputs.acquisition
    telemetry: dict[str, int] = {}
    if args.obligations_json:
        observation = _obligations_observation(
            item, Path(args.ledger_path).resolve() if args.ledger_path else None,
            not args.no_strict_revise, telemetry, ledger_resource_budget=ledger_resource_budget
        , transition_resource_budget=transition_resource_budget)
        if args.telemetry:
            observation["telemetry"] = dict(sorted(telemetry.items()))
        print(json.dumps(observation, ensure_ascii=True))
        if transition_inputs is not None:
            transition_inputs.verify()
        return 0 if observation["result"] == "PASS" else 1
    errors = validate_work_item(
        item,
        ledger_path=Path(args.ledger_path).resolve() if args.ledger_path else None,
        strict_revise=not args.no_strict_revise,
        telemetry=telemetry, ledger_resource_budget=ledger_resource_budget
    , transition_resource_budget=transition_resource_budget)
    if transition_inputs is not None:
        transition_inputs.verify()
    if args.telemetry and telemetry:
        counters = ", ".join(f"{k}={v}" for k, v in sorted(telemetry.items()))
        print(f"TELEMETRY: {counters}")
    if errors:
        for error in errors:
            print(f"FAIL: {error}")
        print(f"RESULT: FAIL ({len(errors)} errors)")
        return 1
    print(f"RESULT: PASS ({item})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

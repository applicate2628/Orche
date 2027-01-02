#!/usr/bin/env python3
import argparse
import hashlib
import importlib.util
import json
import os
import re
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable


STATUS_SECTIONS = {
    "## Current state": lambda args: "\n".join(
        [
            "**Primary task status**: open",
            f"Primary task: {args.primary_task}",
            f"Current stage: {args.stage}",
        ]
    ),
    "## Active agents": lambda _args: "- none",
    "## Completed agents": lambda _args: "- none",
    "## Next action": lambda _args: "Append the next agent run event.",
}


# Post-commit stdout contract for consumers that need to distinguish a durable
# append from a rejected or rolled-back attempt. Keep the text in this writer.
APPEND_SUCCESS_MARKER = "RESULT: PASS append"
SOURCE_OBSERVATION_ROLE = "source-observation"
SOURCE_OBSERVATION_RECORDED_MARKER = "RESULT: RECORDED source-observation"
# Matches the retained writer's original ordinary file-capture ceiling.
RETAINED_STEWARDSHIP_REPORT_MAX_BYTES = 4 * 1024 * 1024
_SOURCE_OBSERVATION_LABEL = r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
_SOURCE_OBSERVATION_NOTE = re.compile(
    rf"{SOURCE_OBSERVATION_ROLE}: source=({_SOURCE_OBSERVATION_LABEL}); "
    r"receipt-sha256=([0-9a-f]{64}); origin=unverified"
)
_SOURCE_OBSERVATION_FIELDS = {
    "schemaVersion", "eventKind", "runId", "workItem", "role", "executionRole",
    "status", "gate", "scope", "startedAt", "updatedAt", "notes",
}
SETTLE_SUCCESS_MARKER = "RESULT: PASS settle-launch"
SETTLE_ALREADY_MARKER = "RESULT: PASS already-settled"
RECOVERY_SUCCESS_MARKER = "RESULT: PASS recover-invalid-closure"
INVALID_CURRENT_DISPOSITION_SUCCESS_MARKER = "RESULT: PASS dispose-invalid-current"
NONCANONICAL_HISTORY_SUCCESS_MARKER = "RESULT: PASS recover-noncanonical-history"


_paired_source_binding = None
_VALIDATOR_MODULE = None
_VALIDATOR_MODULE_LOCK = threading.RLock()


def _load_validator_module():
    validator_path = Path(__file__).with_name("validate-work-item-state.py")
    spec = importlib.util.spec_from_file_location("validate_work_item_state", validator_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load validator from {validator_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_validator():
    """Reuse code only under the complete paired source generation binding."""
    global _VALIDATOR_MODULE
    binding = _paired_source_binding
    if binding is None:
        # The standalone CLI has no paired binding: retain its fresh-load
        # semantics rather than assume a path-only cache is authoritative.
        return _load_validator_module()
    binding.assert_current()
    with _VALIDATOR_MODULE_LOCK:
        binding.assert_current()
        if _VALIDATOR_MODULE is None:
            module = _load_validator_module()
            binding.assert_current()
            module._paired_source_binding = binding
            module._paired_validator_module = module
            _VALIDATOR_MODULE = module
        return _VALIDATOR_MODULE


def utc_timestamp() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_run_id(role: str) -> str:
    safe_role = re.sub(r"[^a-zA-Z0-9-]+", "-", role).strip("-") or "agent"
    return f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}-{safe_role}"


def parse_evidence(value: str) -> dict[str, str]:
    if ":" not in value:
        raise ValueError("--evidence must use KIND:REF")
    kind, ref = value.split(":", 1)
    return {"kind": kind.strip(), "ref": ref.strip()}


def parse_evidence_json(value: str, validator: Any) -> dict[str, Any]:
    return validator.decode_json_object(value, source="--evidence-json")


def _read_cli_evidence(args, validator, ledger_resource_budget) -> list[dict[str, Any]]:
    """Bind all explicit stdin slots before admission or locking, never on an implicit read."""
    values = args.evidence_json
    slots = values.count("-")
    limit = validator.MAX_LEDGER_LINE_BYTES
    if ledger_resource_budget is not None:
        limit = min(limit, ledger_resource_budget.max_ledger_bytes)
    try:
        stream = getattr(sys.stdin, "buffer", None)
        if stream is None or stream.isatty():
            raise ValueError("redirected input required")
        inline = [*(args.evidence or ()), *(value for value in values if value != "-")]
        available = limit - sum(len(value.encode("utf-8")) for value in inline)
        budget = validator.resolve_ledger_resource_budget(slots, available)
        raw = _collect_noncanonical_binary_lines(
            stream, validator=validator, failure_id="EVIDENCE", ledger_resource_budget=budget,
        )
        if raw.count(b"\n") != slots or not raw.endswith(b"\n"):
            raise ValueError("incomplete or extra records")
        lines = iter(raw[:-1].decode("utf-8").split("\n"))
        return [parse_evidence_json(next(lines) if value == "-" else value, validator) for value in values]
    except (OSError, ValueError, LedgerNoncanonicalRecoveryError):
        raise ValueError(
            f"--evidence-json: expected {slots} complete UTF-8 JSON object lines on redirected stdin "
            f"within the {limit}-byte evidence budget"
        ) from None


def parse_scratch_evidence_json(value: str, validator: Any) -> dict[str, Any]:
    return validator.decode_json_object(
        value.encode("utf-8"),
        source="--scratch-evidence-json",
        maximum_bytes=validator.MAX_SCRATCH_EVIDENCE_JSON_BYTES,
    )


def parse_launch_flags_json(value: str, validator: Any) -> list[str]:
    raw = value.encode("utf-8", errors="strict")
    if len(raw) > validator.LAUNCH_FLAGS_MAX_TOTAL_BYTES:
        raise ValueError("--launch-flags-json exceeds byte limit")
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError("--launch-flags-json must be valid JSON") from exc
    if not isinstance(decoded, list):
        raise ValueError("--launch-flags-json must be a JSON array")
    return decoded


def ensure_status_sections(item: Path, args: argparse.Namespace, validator: Any) -> list[str]:
    status_path = item / "status.md"
    if status_path.exists():
        text = status_path.read_text(encoding="utf-8")
    else:
        text = "# Status\n"

    if validator.is_quick_fix_status_candidate(text):
        errors: list[str] = []
        validator.validate_quick_fix_status(text, errors)
        return errors

    if validator.is_staged_status(text):
        errors = []
        validator.validate_staged_status(text, errors)
        return errors

    additions: list[str] = []
    for heading, body_factory in STATUS_SECTIONS.items():
        if heading not in text:
            additions.append(f"{heading}\n{body_factory(args)}\n")

    if additions:
        separator = "\n" if text.endswith("\n") else "\n\n"
        text = text + separator + "\n".join(additions)
        if not text.endswith("\n"):
            text += "\n"
        status_path.write_text(text, encoding="utf-8")
    return []


# Legacy executionRole values are READ-mapped by the validator (old ledgers keep
# validating) but must never be WRITTEN into a new event — the retired
# main|lead duality would otherwise resurface on the wire. Mirrors
# scripts/validate-work-item-state.py LEGACY_EXECUTION_ROLES.
LEGACY_EXECUTION_ROLES = {"lead": "main"}


def build_event(args: argparse.Namespace, validator: Any | None = None) -> dict[str, Any]:
    if validator is None:
        validator = load_validator()
    if args.execution_role in LEGACY_EXECUTION_ROLES:
        canonical = LEGACY_EXECUTION_ROLES[args.execution_role]
        raise ValueError(
            f"--execution-role {args.execution_role!r} is a retired legacy value; "
            f"new events must use {canonical!r} (the one main-conversation identity — "
            "routing belongs to the selected workflow, not executionRole)"
        )
    started_at = args.started_at or utc_timestamp()
    updated_at = args.updated_at or started_at
    # schemaVersion 2 when any v2 closure/lifecycle field is present; 1 otherwise
    # (the validator rejects v2 fields on v1 events, and strict open-REVISE scoping
    # keys on schemaVersion 2 — see decision 2026-07-16-review-verdict-closure).
    v2 = any(
        value is not None
        for value in (
            getattr(args, "event_kind", None),
            getattr(args, "launch_run_id", None),
            getattr(args, "closes", None),
            getattr(args, "reviewed_role", None),
            getattr(args, "artifact_revision", None),
            getattr(args, "artifact_size_bytes", None),
            getattr(args, "lane", None),
            getattr(args, "effort", None),
            getattr(args, "finding_class", None),
            getattr(args, "scratch_evidence_json", None),
            getattr(args, "terminal_class", None),
            getattr(args, "authorizing", None),
            getattr(args, "actual_execution_path", None),
            getattr(args, "artifact_identity", None),
            getattr(args, "external_dispatch_id", None),
            getattr(args, "external_evidence_run_id", None),
            getattr(args, "effort_mapping_loss", None),
            getattr(args, "launch_flags_json", None),
            getattr(args, "sdk_execution_json", None),
            getattr(args, "closer_run_id", None),
            getattr(args, "target_tuple_json", None),
            getattr(args, "review_closure_proof_json", None),
        )
    )
    event: dict[str, Any] = {
        "schemaVersion": 2 if v2 else 1,
        "runId": args.run_id or default_run_id(args.role),
        "workItem": args.work_item_name or args.work_item.name,
        "role": args.role,
        "executionRole": args.execution_role,
        "status": args.status,
        "gate": args.gate,
        "scope": args.scope,
        "startedAt": started_at,
        "updatedAt": updated_at,
    }

    optional_fields = {
        "assignedRole": args.assigned_role,
        "reviewedRole": getattr(args, "reviewed_role", None),
        "provider": args.provider,
        "model": args.model,
        "promptFile": args.prompt_file,
        "artifact": args.artifact,
        "notes": args.notes,
        # v2 closure/lifecycle fields
        "eventKind": getattr(args, "event_kind", None),
        "launchRunId": getattr(args, "launch_run_id", None),
        "closesRunIds": getattr(args, "closes", None),
        "artifactRevision": getattr(args, "artifact_revision", None),
        "artifactSizeBytes": getattr(args, "artifact_size_bytes", None),
        "terminalReceiptSha256": getattr(args, "terminal_receipt_sha256", None),
        "terminalReceiptSizeBytes": getattr(args, "terminal_receipt_size_bytes", None),
        "lane": getattr(args, "lane", None),
        "effort": getattr(args, "effort", None),
        "findingClass": getattr(args, "finding_class", None),
        "terminalClass": getattr(args, "terminal_class", None),
        "actualExecutionPath": getattr(args, "actual_execution_path", None),
        "artifactIdentity": getattr(args, "artifact_identity", None),
        "externalDispatchId": getattr(args, "external_dispatch_id", None),
        "externalEvidenceRunId": getattr(args, "external_evidence_run_id", None),
        "effortMappingLoss": getattr(args, "effort_mapping_loss", None),
        "closerRunId": getattr(args, "closer_run_id", None),
    }
    for key, value in optional_fields.items():
        if value is not None:
            event[key] = value
    if getattr(args, "authorizing", None) is not None:
        event["authorizing"] = args.authorizing == "true"
    if getattr(args, "launch_flags_json", None) is not None:
        event["launchFlags"] = parse_launch_flags_json(
            args.launch_flags_json, validator
        )
    if getattr(args, "sdk_execution_json", None) is not None:
        event["sdkExecution"] = validator.validate_sdk_execution(
            validator.decode_json_object(args.sdk_execution_json, source="--sdk-execution-json"),
            provider=event.get("provider"), model=event.get("model"), effort=event.get("effort"),
        )
    if getattr(args, "target_tuple_json", None) is not None:
        event["targetTuple"] = validator.decode_json_object(
            args.target_tuple_json,
            source="--target-tuple-json",
        )
    if getattr(args, "review_closure_proof_json", None) is not None:
        event["reviewClosureProofs"] = [validator.parse_review_closure_proof(
            validator.decode_json_object(raw, source="--review-closure-proof-json"))
            for raw in args.review_closure_proof_json]
    if event.get("terminalClass") == "external-nonauthorizing":
        event["closesRunIds"] = []

    evidence: list[dict[str, Any]] = []
    for value in args.evidence or []:
        evidence.append(parse_evidence(value))
    if hasattr(args, "_cli_evidence"):
        evidence.extend(args._cli_evidence)
    else:
        evidence.extend(parse_evidence_json(value, validator) for value in args.evidence_json or ())
    if evidence:
        event["evidence"] = evidence
    validator.prepare_review_source_contract_evidence(event)

    scratch_evidence = [
        parse_scratch_evidence_json(value, validator)
        for value in (getattr(args, "scratch_evidence_json", None) or [])
    ]
    if scratch_evidence:
        event["scratchEvidence"] = scratch_evidence

    return event


def serialize_event(event: dict[str, Any]) -> str:
    """Render one canonical compact JSONL event without its line terminator."""

    return json.dumps(event, ensure_ascii=False, separators=(",", ":"))


class LedgerMigrationError(RuntimeError):
    def __init__(self, failure_id: str, message: str):
        super().__init__(message)
        self.failure_id = failure_id


@dataclass(frozen=True)
class StagedLegacyMigration:
    staged_bytes: bytes
    receipt_facts: dict[str, Any]


def _migration_fail(failure_id: str, message: str) -> None:
    raise LedgerMigrationError(failure_id, message)


def _strict_migration_inputs(operation_id: str, recorded_at: str) -> None:
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", operation_id, re.ASCII) is None:
        _migration_fail("WI-LEDGER-MIGRATION-TARGET-IDENTITY", "operation id is not bounded")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z", recorded_at, re.ASCII) is None:
        _migration_fail("WI-LEDGER-MIGRATION-TARGET-IDENTITY", "recorded-at is not strict UTC")


def stage_invalid_finding_class_migration(
    item: Path,
    target_run_id: str,
    target_event_sha256: str,
    expected_ledger_sha256: str,
    operation_id: str,
    recorded_at: str, ledger_resource_budget=None,
) -> StagedLegacyMigration:
    """Build and validate one append-only migration anchor without replacing the ledger."""

    return stage_legacy_obligation_migration(
        item, target_run_id, target_event_sha256, expected_ledger_sha256,
        operation_id, recorded_at, "invalid-finding-class", ledger_resource_budget=ledger_resource_budget
    )


def stage_legacy_scratch_evidence_migration(
    item: Path,
    target_run_id: str,
    target_event_sha256: str,
    expected_ledger_sha256: str,
    operation_id: str,
    recorded_at: str, ledger_resource_budget=None,
) -> StagedLegacyMigration:
    return stage_legacy_obligation_migration(
        item, target_run_id, target_event_sha256, expected_ledger_sha256,
        operation_id, recorded_at, "remove-string-scratch-evidence", ledger_resource_budget=ledger_resource_budget
    )


def stage_legacy_obligation_migration(
    item: Path,
    target_run_id: str,
    target_event_sha256: str,
    expected_ledger_sha256: str,
    operation_id: str,
    recorded_at: str,
    normalization_kind: str, ledger_resource_budget=None, selected_snapshot=None, _validator=None,
) -> StagedLegacyMigration:
    _strict_migration_inputs(operation_id, recorded_at)
    for value, failure_id in (
        (target_event_sha256, "WI-LEDGER-MIGRATION-TARGET-DIGEST"),
        (expected_ledger_sha256, "WI-LEDGER-MIGRATION-LEDGER-DRIFT"),
    ):
        if re.fullmatch(r"[0-9a-f]{64}", value, re.ASCII) is None:
            _migration_fail(failure_id, "digest must be lowercase SHA-256")
    item = Path(item)
    ledger_path = item / "agent-runs.jsonl"
    validator = load_validator() if _validator is None else _validator
    lifecycle = validator.load_lifecycle_owner()
    try:
        original = (selected_snapshot if selected_snapshot is not None else
            lifecycle._capture_file_snapshot(ledger_path, failure_id="WI-LEDGER-MIGRATION-LEDGER-DRIFT",
                maximum_bytes=None, ledger_resource_budget=ledger_resource_budget))
        if original.path.absolute() != ledger_path.absolute():
            _migration_fail("WI-LEDGER-MIGRATION-LEDGER-DRIFT", "selected capture targets a different ledger")
        lifecycle._verify_captured_file(original, "WI-LEDGER-MIGRATION-LEDGER-DRIFT")
        before = validator.read_ledger_bytes(ledger_path, ledger_resource_budget, source_bytes=original.data)
    except OSError as exc:
        _migration_fail("WI-LEDGER-MIGRATION-LEDGER-DRIFT", str(exc))
    before_sha = hashlib.sha256(before).hexdigest()
    if before_sha != expected_ledger_sha256:
        _migration_fail("WI-LEDGER-MIGRATION-LEDGER-DRIFT", "ledger digest changed")

    row = validator.LEGACY_MIGRATION_NORMALIZATIONS.get(normalization_kind)
    if row is None:
        _migration_fail("WI-LEDGER-MIGRATION-NORMALIZATION-KIND", "normalization kind is not closed")
    metadata: list[dict[str, Any]] = []
    parse_errors: list[str] = []
    events = validator.load_jsonl(ledger_path, parse_errors, metadata, source_bytes=before,
        ledger_resource_budget=ledger_resource_budget)
    if any(event.get("schemaVersion") == 3 for event in events):
        _migration_fail("WI-LEDGER-MIGRATION-V3-UNSUPPORTED", "V3 ledger is not writable by this migration")
    if parse_errors:
        _migration_fail("WI-LEDGER-MIGRATION-DEFECT-CLASS", "; ".join(parse_errors))
    positions = [index for index, event in enumerate(events) if event.get("runId") == target_run_id]
    if len(positions) != 1:
        _migration_fail("WI-LEDGER-MIGRATION-TARGET-IDENTITY", "target is missing or non-unique")
    target_pos = positions[0]
    target = events[target_pos]
    raw_digest = metadata[target_pos].get("sha256") if target_pos < len(metadata) else None
    if raw_digest != target_event_sha256:
        _migration_fail("WI-LEDGER-MIGRATION-TARGET-DIGEST", "target digest changed")
    if (
        target.get("schemaVersion") != 2
        or target.get("eventKind") != "terminal"
        or target.get("eventKind") in {validator.LEGACY_MIGRATION_KIND, "closure-invalidation"}
    ):
        _migration_fail("WI-LEDGER-MIGRATION-TARGET-INELIGIBLE", "target is not an eligible V2 terminal")
    if normalization_kind == "invalid-finding-class":
        if target.get("gate") != "REVISE":
            _migration_fail("WI-LEDGER-MIGRATION-TARGET-INELIGIBLE", "finding-class target is not REVISE")
        if "findingClass" not in target or target.get("findingClass") in validator.FINDING_CLASSES:
            _migration_fail("WI-LEDGER-MIGRATION-DEFECT-CLASS", "target finding class is already valid")
        replacement = {**target, "findingClass": "legacy-unclassified"}
        diagnostic_id = validator.LEDGER_EVENT_FINDING_CLASS_INVALID
        receipt_finding_class = "legacy-unclassified"
    else:
        if not isinstance(target.get("scratchEvidence"), str):
            _migration_fail("WI-LEDGER-MIGRATION-DEFECT-CLASS", "target scratchEvidence is not a string")
        replacement = {key: value for key, value in target.items() if key != "scratchEvidence"}
        diagnostic_id = validator.LEDGER_EVENT_SCRATCH_EVIDENCE_INVALID
        receipt_finding_class = target.get("findingClass")
    replacement_errors: list[str] = []
    validator.validate_event(replacement, item, set(), replacement_errors)
    if replacement_errors:
        _migration_fail(
            "WI-LEDGER-MIGRATION-DEFECT-CLASS",
            "target has diagnostics besides the selected normalization: " + "; ".join(replacement_errors),
        )
    relation_events = list(events)
    relation_events[target_pos] = replacement
    relation_error = validator.migration_terminal_launch_relation_error(relation_events, target_pos, item)
    if relation_error is not None:
        _migration_fail("WI-LEDGER-MIGRATION-TARGET-INELIGIBLE", relation_error)
    for event in events:
        if event.get("eventKind") == validator.LEGACY_MIGRATION_KIND and event.get("migrationAction") == "apply" and event.get("migratesRunId") == target_run_id:
            _migration_fail("WI-LEDGER-MIGRATION-TOPOLOGY", "target already has a migration apply")

    anchor_run_id = f"ledger-migration-{operation_id}"
    if any(event.get("runId") == anchor_run_id for event in events):
        _migration_fail("WI-LEDGER-MIGRATION-TOPOLOGY", "anchor run id already exists")
    anchor = {
        "schemaVersion": 2,
        "runId": anchor_run_id,
        "workItem": target["workItem"],
        "role": "lead",
        "executionRole": "main",
        "status": "completed",
        "gate": "none",
        "scope": row["scope"],
        "eventKind": "legacy-obligation-migration",
        "migrationAction": "apply",
        "normalizationKind": normalization_kind,
        "migratesRunId": target_run_id,
        "migratesEventSha256": target_event_sha256,
        "replacementEvent": replacement,
        "evidence": [{"kind": "manual-check", "ref": row["evidence"].format(target=target_run_id, digest=target_event_sha256)}],
        "startedAt": recorded_at,
        "updatedAt": recorded_at,
    }
    anchor_bytes = serialize_event(anchor).encode("utf-8")
    prefix = b"" if not before or before.endswith(b"\n") else b"\n"
    staged = before + prefix + anchor_bytes + b"\n"
    if not staged.startswith(before) or staged[: len(before)] != before:
        _migration_fail("WI-LEDGER-MIGRATION-CANDIDATE-INVALID", "candidate does not preserve prefix")
    transaction = lifecycle._CURRENT_LIFECYCLE_TRANSACTION.get()
    resource_inputs = ()
    if transaction is not None:
        ledger_resource_budget, _snapshot = transaction.admit_ledger_operation(
            item, selected_snapshot=original, known_row_bytes=(anchor_bytes + b"\n",))
    else:
        ledger_resource_budget, resource_inputs = lifecycle._admit_ledger_operation(
            item, ledger_path, before, ledger_resource_budget=ledger_resource_budget,
            known_row_bytes=(anchor_bytes + b"\n",), validator=validator)
    parse_errors: list[str] = []
    candidate_metadata: list[dict[str, Any]] = []
    candidate_events = validator.load_jsonl(
        ledger_path.with_suffix(".apply-candidate.jsonl"), parse_errors, candidate_metadata,
        source_bytes=staged, ledger_resource_budget=ledger_resource_budget,
    )
    _effective, _counters, projection_errors = validator.project_legacy_obligation_migrations(
        candidate_events, candidate_metadata, item
    )
    if parse_errors or projection_errors:
        _migration_fail("WI-LEDGER-MIGRATION-CANDIDATE-INVALID", "; ".join(parse_errors + projection_errors))

    after_sha = hashlib.sha256(staged).hexdigest()
    anchor_sha = hashlib.sha256(anchor_bytes).hexdigest()
    replacement_sha = hashlib.sha256(serialize_event(replacement).encode("utf-8")).hexdigest()
    facts = {
        "schemaVersion": 1,
        "status": "committed",
        "operationId": operation_id,
        "targetRunId": target_run_id,
        "targetEventSha256": target_event_sha256,
        "anchorRunId": anchor_run_id,
        "anchorEventSha256": anchor_sha,
        "beforeLedgerBytes": len(before),
        "beforeLedgerSha256": before_sha,
        "afterLedgerBytes": len(staged),
        "afterLedgerSha256": after_sha,
        "replacementEventSha256": replacement_sha,
        "normalizationKind": normalization_kind,
        "diagnosticId": diagnostic_id,
        "sourcePath": f"work-items/active/{item.name}/agent-runs.jsonl",
        "receiptPath": f"work-items/active/{item.name}/ledger-migration-receipts/{operation_id}.json",
        "recordedAt": recorded_at,
    }
    if receipt_finding_class is not None:
        facts["findingClass"] = receipt_finding_class
    if transaction is None:
        lifecycle._verify_captured_file(original, "WI-LEDGER-MIGRATION-LEDGER-DRIFT")
        if any(not predicate.qualify() for predicate in resource_inputs):
            _migration_fail("WI-LEDGER-RESOURCE-DRIFT", "selected participant changed before staging return")
    return StagedLegacyMigration(staged, facts)


def restore_ledger(path: Path, previous: str | None) -> None:
    if previous is None:
        if path.exists():
            path.unlink()
    else:
        path.write_text(previous, encoding="utf-8")


def _read_ledger(item: Path, validator: Any | None = None, *, ledger_resource_budget=None,
                 source_bytes: bytes | None = None) -> tuple[list[dict[str, Any]], int]:
    """Return (events, malformed_line_count). A corrupt or non-object JSONL line
    is skipped but COUNTED so the rollup can surface it — an audit surface
    (evidence coverage) must not silently under-count corrupt input."""
    ledger = item / "agent-runs.jsonl"
    if source_bytes is None and not ledger.exists():
        return [], 0
    validator = validator or load_validator()
    errors: list[str] = []
    events = validator.load_jsonl(ledger, errors, source_bytes=source_bytes,
                                  ledger_resource_budget=ledger_resource_budget)
    resource_errors = [error for error in errors if "WI-LEDGER-RESOURCE-" in error]
    if resource_errors:
        raise ValueError("; ".join(resource_errors))
    return events, len(errors)


class LedgerWriteLockError(RuntimeError):
    pass


class LedgerNoncanonicalRecoveryError(RuntimeError):
    def __init__(self, failure_id: str, message: str):
        super().__init__(message)
        self.failure_id = failure_id


def _noncanonical_fail(failure_id: str, message: str) -> None:
    raise LedgerNoncanonicalRecoveryError(
        f"WI-LEDGER-NONCANONICAL-{failure_id}", message
    )


def _create_ledger_lock(lock_path: Path) -> int:
    """Acquire one cooperative lock; unwind failed metadata acquisition.

    As with normal release, live holders must not be replaced concurrently. The
    identity check rejects observed replacement; it is not atomic reclamation
    against another actor replacing the path between observation and unlink.
    """
    fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    acquired = None
    try:
        acquired = os.fstat(fd)
        metadata = f"pid={os.getpid()} at={utc_timestamp()}\n".encode()
        offset = 0
        while offset < len(metadata):
            written = os.write(fd, metadata[offset:])
            if written <= 0:
                raise OSError("ledger lock metadata write made no progress")
            offset += written
        return fd
    except BaseException as error:
        # Windows requires closing before unlink. If close or identity acquisition
        # is uncertain, preserve the path rather than removing an unproven lock.
        try:
            os.close(fd)
        except BaseException as cleanup:
            error.add_note(f"ledger lock descriptor cleanup: {cleanup}")
        else:
            if acquired is not None:
                try:
                    current = lock_path.lstat()
                    if (stat.S_ISREG(current.st_mode) and
                            (current.st_dev, current.st_ino) == (acquired.st_dev, acquired.st_ino)):
                        lock_path.unlink()
                except FileNotFoundError:
                    pass
                except BaseException as cleanup:
                    error.add_note(f"ledger lock path cleanup: {cleanup}")
        raise


@contextmanager
def ledger_write_lock(item: Path):
    """The existing per-item writer lock, reusable by the lifecycle owner."""

    lock_path = Path(item) / "agent-runs.jsonl.lock"
    lock_fd = None
    for _attempt in range(50):
        try:
            lock_fd = _create_ledger_lock(lock_path)
            break
        except FileExistsError:
            time.sleep(0.1)
    if lock_fd is None:
        holder = ""
        try:
            holder = lock_path.read_text(encoding="utf-8").strip()
        except OSError:
            pass
        raise LedgerWriteLockError(
            f"ledger locked ({lock_path}; holder: {holder or 'unknown'}); no automatic takeover"
        )
    try:
        yield
    finally:
        os.close(lock_fd)
        lock_path.unlink(missing_ok=True)


def _normalize_noncanonical_sha256(value: str) -> str:
    try:
        value.encode("ascii", errors="strict")
    except UnicodeEncodeError:
        _noncanonical_fail("DRIFT", "expected ledger digest is not ASCII hexadecimal")
    if re.fullmatch(r"[0-9A-Fa-f]{64}", value, re.ASCII) is None:
        _noncanonical_fail("DRIFT", "expected ledger digest must be SHA-256")
    return value.lower()


def _strict_noncanonical_inputs(operation_id: str, recorded_at: str) -> None:
    if re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", operation_id, re.ASCII
    ) is None:
        _noncanonical_fail("IDENTITY-BEARING", "operation id is not bounded")
    if re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z",
        recorded_at,
        re.ASCII,
    ) is None:
        _noncanonical_fail("MALFORMED", "recorded-at is not strict UTC")


def _has_valid_v3_identity(event: dict[str, Any], validator: Any) -> bool:
    event_id = event.get("eventId")
    operation_id = event.get("operationId")
    fingerprint = event.get("fingerprint")
    prior_head = event.get("priorHead")
    return bool(
        isinstance(event_id, str)
        and validator.SCRATCH_IDENTIFIER_RE.fullmatch(event_id)
        and len(event_id) <= 128
        and isinstance(operation_id, str)
        and validator.SCRATCH_IDENTIFIER_RE.fullmatch(operation_id)
        and len(operation_id) <= 128
        and isinstance(fingerprint, str)
        and validator.SHA256_RE.fullmatch(fingerprint)
        and (
            prior_head == "GENESIS"
            or (
                isinstance(prior_head, str)
                and validator.SHA256_RE.fullmatch(prior_head)
            )
        )
    )


def _validate_noncanonical_history(
    item: Path, ledger_bytes: bytes, validator: Any, ledger_resource_budget=None,
) -> tuple[dict[str, Any], ...]:
    parse_errors: list[str] = []
    events = validator.load_jsonl(
        item / "agent-runs.jsonl", parse_errors, None, ledger_bytes, ledger_resource_budget=ledger_resource_budget
    )
    if parse_errors:
        _noncanonical_fail("MALFORMED", "; ".join(parse_errors))

    for event in events:
        event_errors: list[str] = []
        if validator.validate_event(dict(event), item, set(), event_errors):
            _noncanonical_fail(
                "CURRENT-EVENT", "history contains a current-schema-valid event"
            )
        schema_version = event.get("schemaVersion")
        if schema_version in (1, 2, 3):
            _noncanonical_fail(
                "CURRENT-EVENT", f"history declares schemaVersion {schema_version}"
            )
        run_id = event.get("runId")
        if isinstance(run_id, str) and run_id.strip() and len(run_id) >= 8:
            _noncanonical_fail(
                "IDENTITY-BEARING", "history contains a valid V1/V2 runId identity"
            )
        if _has_valid_v3_identity(event, validator):
            _noncanonical_fail(
                "IDENTITY-BEARING", "history contains a complete valid V3 identity"
            )
    return tuple(events)


def _noncanonical_history_marker(
    item: Path,
    expected_sha256: str,
    original_bytes: bytes,
    operation_id: str,
    recorded_at: str,
) -> dict[str, Any]:
    history_name = f"agent-runs.history.{expected_sha256}.jsonl"
    return {
        "schemaVersion": 2,
        "runId": f"ledger-history-{operation_id}",
        "workItem": item.name,
        "role": "lead",
        "executionRole": "main",
        "status": "completed",
        "gate": "none",
        "scope": ["ledger-recovery:noncanonical-history-seal"],
        "eventKind": "standalone",
        "startedAt": recorded_at,
        "updatedAt": recorded_at,
        "notes": (
            f"opaqueHistoryPath={history_name} "
            f"opaqueHistorySha256={expected_sha256} "
            f"opaqueHistoryBytes={len(original_bytes)} authority=none"
        ),
    }


def _noncanonical_is_reparse(metadata: os.stat_result) -> bool:
    flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(getattr(metadata, "st_file_attributes", 0) & flag)


def _noncanonical_file_identity(metadata: os.stat_result) -> tuple[int, int, int, int]:
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_mode,
        getattr(metadata, "st_file_attributes", 0),
    )


def _noncanonical_open_ordinary(
    path: Path,
    *,
    writable: bool,
    failure_id: str = "HISTORY-CONFLICT",
) -> tuple[int, os.stat_result]:
    try:
        before = path.lstat()
    except OSError as exc:
        _noncanonical_fail(failure_id, str(exc))
    if (
        not stat.S_ISREG(before.st_mode)
        or stat.S_ISLNK(before.st_mode)
        or _noncanonical_is_reparse(before)
    ):
        _noncanonical_fail(failure_id, f"linked or non-ordinary path: {path.name}")
    flags = (os.O_RDWR if writable else os.O_RDONLY) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        _noncanonical_fail(failure_id, str(exc))
    try:
        opened = os.fstat(descriptor)
        if (
            not stat.S_ISREG(opened.st_mode)
            or _noncanonical_is_reparse(opened)
            or _noncanonical_file_identity(before) != _noncanonical_file_identity(opened)
        ):
            _noncanonical_fail(failure_id, f"path identity changed while opening: {path.name}")
        return descriptor, opened
    except BaseException:
        os.close(descriptor)
        raise


def _collect_noncanonical_binary_lines(
    stream, *, validator: Any, failure_id: str, ledger_resource_budget=None,
) -> bytes:
    if ledger_resource_budget is None:
        length = os.fstat(stream.fileno()).st_size
        budget = validator.LedgerResourceBudgetV1(max(1, length), max(1, length))
    else:
        budget = validator._ledger_resource_budget(ledger_resource_budget)
    aggregate_limit = budget.max_ledger_bytes
    chunks: list[bytes] = []
    total_bytes = 0
    event_count = 0
    while True:
        raw = stream.readline(min(validator.MAX_LEDGER_LINE_BYTES + 3, aggregate_limit - total_bytes + 1))
        if raw == b"":
            break
        if raw.endswith(b"\r\n"):
            body = raw[:-2]
        elif raw.endswith(b"\n"):
            body = raw[:-1]
        else:
            body = raw
        if len(body) > validator.MAX_LEDGER_LINE_BYTES:
            _noncanonical_fail(failure_id, "ledger line exceeds bounded length")
        if total_bytes + len(raw) > aggregate_limit:
            _noncanonical_fail(failure_id, "WI-LEDGER-RESOURCE-INCOMPLETE: ledger exceeds admitted byte allowance")
        try:
            nonblank = bool(body.decode("utf-8", errors="strict").strip())
        except UnicodeDecodeError:
            nonblank = True
        if nonblank:
            if event_count >= budget.max_events:
                _noncanonical_fail(failure_id, "WI-LEDGER-RESOURCE-INCOMPLETE: ledger exceeds bounded event count")
            event_count += 1
        chunks.append(raw)
        total_bytes += len(raw)
    return b"".join(chunks)


def _noncanonical_read_owned_bytes(path: Path, *, failure_id: str, ledger_resource_budget=None) -> bytes:
    descriptor, opened = _noncanonical_open_ordinary(
        path, writable=False, failure_id=failure_id
    )
    if getattr(opened, "st_nlink", 1) != 1:
        os.close(descriptor)
        _noncanonical_fail(failure_id, f"path has extra hardlinks: {path.name}")
    try:
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = -1
            return _collect_noncanonical_binary_lines(
                stream, validator=load_validator(), failure_id=failure_id, ledger_resource_budget=ledger_resource_budget
            )
    except OSError as exc:
        _noncanonical_fail(failure_id, str(exc))
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _read_exact_history_blob(path: Path, expected_sha256: str, *, ledger_resource_budget=None) -> bytes | None:
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        _noncanonical_fail("HISTORY-CONFLICT", str(exc))
    if (
        not stat.S_ISREG(metadata.st_mode)
        or stat.S_ISLNK(metadata.st_mode)
        or _noncanonical_is_reparse(metadata)
    ):
        _noncanonical_fail("HISTORY-CONFLICT", "history blob is linked or non-ordinary")
    # A crash after linking history but before private-handoff cleanup leaves the
    # history name plus its reserved staging name on one inode. Admit only that
    # known two-link recovery state; any other hardlink is not authority.
    links = getattr(metadata, "st_nlink", 1)
    if links != 1:
        staging = path.parent / f".{path.name}.tmp"
        try:
            staging_metadata = staging.lstat()
        except OSError as exc:
            _noncanonical_fail("HISTORY-CONFLICT", "history blob has an unowned hardlink")
        if (
            links != 2
            or not stat.S_ISREG(staging_metadata.st_mode)
            or stat.S_ISLNK(staging_metadata.st_mode)
            or _noncanonical_is_reparse(staging_metadata)
            or (metadata.st_dev, metadata.st_ino) != (staging_metadata.st_dev, staging_metadata.st_ino)
        ):
            _noncanonical_fail("HISTORY-CONFLICT", "history blob has an unowned hardlink")
    descriptor, _opened = _noncanonical_open_ordinary(path, writable=False)
    try:
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = -1
            value = _collect_noncanonical_binary_lines(
                stream, validator=load_validator(), failure_id="HISTORY-CONFLICT", ledger_resource_budget=ledger_resource_budget
            )
    except OSError as exc:
        _noncanonical_fail("HISTORY-CONFLICT", str(exc))
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    if hashlib.sha256(value).hexdigest() != expected_sha256:
        _noncanonical_fail("HISTORY-CONFLICT", "history blob digest changed")
    return value


def _cleanup_owned_history_staging(history_path: Path, staging: Path) -> None:
    """Retire the admitted history hardlink without unlinking its fixed name."""
    try:
        staging_metadata = staging.lstat()
    except FileNotFoundError:
        return
    except OSError as exc:
        _noncanonical_fail("HISTORY-CONFLICT", str(exc))
    try:
        history_metadata = history_path.lstat()
    except OSError as exc:
        _noncanonical_fail("HISTORY-CONFLICT", str(exc))
    identity = _noncanonical_file_identity(history_metadata)
    if (
        not stat.S_ISREG(history_metadata.st_mode)
        or stat.S_ISLNK(history_metadata.st_mode)
        or _noncanonical_is_reparse(history_metadata)
        or not stat.S_ISREG(staging_metadata.st_mode)
        or stat.S_ISLNK(staging_metadata.st_mode)
        or _noncanonical_is_reparse(staging_metadata)
        or getattr(history_metadata, "st_nlink", 1) != 2
        or getattr(staging_metadata, "st_nlink", 1) != 2
        or _noncanonical_file_identity(staging_metadata) != identity
    ):
        _noncanonical_fail(
            "HISTORY-CONFLICT", "reserved history staging path conflicts"
        )

    handoff_directory = Path(
        tempfile.mkdtemp(prefix=f".{staging.name}.cleanup-", dir=staging.parent)
    )
    handoff = handoff_directory / "staging"
    removed = False
    try:
        try:
            os.replace(staging, handoff)
        except OSError as exc:
            _noncanonical_fail("HISTORY-CONFLICT", str(exc))
        try:
            moved_metadata = handoff.lstat()
            current_history = history_path.lstat()
        except OSError as exc:
            _noncanonical_fail("HISTORY-CONFLICT", str(exc))
        if (
            not stat.S_ISREG(moved_metadata.st_mode)
            or stat.S_ISLNK(moved_metadata.st_mode)
            or _noncanonical_is_reparse(moved_metadata)
            or not stat.S_ISREG(current_history.st_mode)
            or stat.S_ISLNK(current_history.st_mode)
            or _noncanonical_is_reparse(current_history)
            or getattr(moved_metadata, "st_nlink", 1) != 2
            or getattr(current_history, "st_nlink", 1) != 2
            or _noncanonical_file_identity(moved_metadata) != identity
            or _noncanonical_file_identity(current_history) != identity
        ):
            _noncanonical_fail(
                "HISTORY-CONFLICT", "history staging changed during private handoff"
            )
        try:
            handoff.unlink()
        except OSError as exc:
            _noncanonical_fail("HISTORY-CONFLICT", str(exc))
        removed = True
        try:
            final_history = history_path.lstat()
        except OSError as exc:
            _noncanonical_fail("HISTORY-CONFLICT", str(exc))
        if (
            not stat.S_ISREG(final_history.st_mode)
            or stat.S_ISLNK(final_history.st_mode)
            or _noncanonical_is_reparse(final_history)
            or getattr(final_history, "st_nlink", 1) != 1
            or _noncanonical_file_identity(final_history) != identity
        ):
            _noncanonical_fail(
                "HISTORY-CONFLICT", "history identity changed during staging cleanup"
            )
    finally:
        # A contested handoff is evidence. Remove only an empty private directory.
        if removed or not handoff.exists():
            try:
                handoff_directory.rmdir()
            except OSError:
                pass


def _write_exact_staging_file(
    path: Path, expected: bytes, *, create_if_missing: bool = True,
) -> tuple[int, int, int, int]:
    """Qualify the exact stage and, when requested, create it if absent."""
    def confirm_path(identity: tuple[int, int, int, int]) -> None:
        try:
            metadata = path.lstat()
        except OSError as exc:
            _noncanonical_fail("HISTORY-CONFLICT", str(exc))
        if (
            not stat.S_ISREG(metadata.st_mode)
            or stat.S_ISLNK(metadata.st_mode)
            or _noncanonical_is_reparse(metadata)
            or getattr(metadata, "st_nlink", 1) != 1
            or _noncanonical_file_identity(metadata) != identity
        ):
            _noncanonical_fail(
                "HISTORY-CONFLICT", f"staging path identity changed: {path.name}"
            )

    def accept_existing() -> tuple[int, int, int, int]:
        descriptor, opened = _noncanonical_open_ordinary(path, writable=False)
        identity = _noncanonical_file_identity(opened)
        if getattr(opened, "st_nlink", 1) != 1:
            os.close(descriptor)
            _noncanonical_fail(
                "HISTORY-CONFLICT", f"staging path has extra hardlinks: {path.name}"
            )
        try:
            with os.fdopen(descriptor, "rb") as stream:
                descriptor = -1
                actual = stream.read(len(expected) + 1)
                after_read = os.fstat(stream.fileno())
        except OSError as exc:
            _noncanonical_fail("HISTORY-CONFLICT", str(exc))
        finally:
            if descriptor >= 0:
                os.close(descriptor)
        if (
            _noncanonical_file_identity(after_read) != identity
            or getattr(after_read, "st_nlink", 1) != 1
        ):
            _noncanonical_fail(
                "HISTORY-CONFLICT", f"staging descriptor identity changed: {path.name}"
            )
        if actual != expected:
            _noncanonical_fail(
                "HISTORY-CONFLICT", f"staging path conflicts: {path.name}"
            )
        confirm_path(identity)
        return identity

    if not create_if_missing:
        return accept_existing()

    try:
        path.lstat()
    except FileNotFoundError:
        pass
    except OSError as exc:
        _noncanonical_fail("HISTORY-CONFLICT", str(exc))
    else:
        return accept_existing()

    flags = (
        os.O_CREAT
        | os.O_EXCL
        | os.O_RDWR
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
    )
    try:
        descriptor = os.open(path, flags, 0o600)
    except FileExistsError:
        return accept_existing()
    except OSError as exc:
        _noncanonical_fail("HISTORY-CONFLICT", str(exc))

    try:
        opened = os.fstat(descriptor)
        identity = _noncanonical_file_identity(opened)
        if (
            not stat.S_ISREG(opened.st_mode)
            or _noncanonical_is_reparse(opened)
            or getattr(opened, "st_nlink", 1) != 1
        ):
            _noncanonical_fail(
                "HISTORY-CONFLICT", f"created staging path is not ordinary: {path.name}"
            )
        with os.fdopen(descriptor, "w+b") as stream:
            descriptor = -1
            stream.write(expected)
            stream.flush()
            os.fsync(stream.fileno())
            stream.seek(0)
            actual = stream.read(len(expected) + 1)
            after_read = os.fstat(stream.fileno())
    except OSError as exc:
        _noncanonical_fail("HISTORY-CONFLICT", str(exc))
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    if (
        _noncanonical_file_identity(after_read) != identity
        or getattr(after_read, "st_nlink", 1) != 1
    ):
        _noncanonical_fail(
            "HISTORY-CONFLICT", f"created staging identity changed: {path.name}"
        )
    if actual != expected:
        _noncanonical_fail(
            "HISTORY-CONFLICT", f"staging readback changed: {path.name}"
        )
    confirm_path(identity)
    return identity


def _replace_exact_staging_file(
    path: Path,
    destination: Path,
    expected: bytes,
    identity: tuple[int, int, int, int],
) -> None:
    """Publish only the admitted inode after a private same-directory handoff."""

    def admit(candidate: Path) -> None:
        descriptor, opened = _noncanonical_open_ordinary(candidate, writable=False)
        try:
            if (
                _noncanonical_file_identity(opened) != identity
                or getattr(opened, "st_nlink", 1) != 1
            ):
                _noncanonical_fail(
                    "HISTORY-CONFLICT",
                    f"staging descriptor identity changed: {candidate.name}",
                )
            with os.fdopen(descriptor, "rb") as stream:
                descriptor = -1
                actual = stream.read(len(expected) + 1)
                after_read = os.fstat(stream.fileno())
        except OSError as exc:
            _noncanonical_fail("HISTORY-CONFLICT", str(exc))
        finally:
            if descriptor >= 0:
                os.close(descriptor)
        try:
            current = candidate.lstat()
        except OSError as exc:
            _noncanonical_fail("HISTORY-CONFLICT", str(exc))
        if (
            actual != expected
            or _noncanonical_file_identity(after_read) != identity
            or getattr(after_read, "st_nlink", 1) != 1
            or not stat.S_ISREG(current.st_mode)
            or stat.S_ISLNK(current.st_mode)
            or _noncanonical_is_reparse(current)
            or getattr(current, "st_nlink", 1) != 1
            or _noncanonical_file_identity(current) != identity
        ):
            _noncanonical_fail(
                "HISTORY-CONFLICT",
                f"staging path changed before publication: {candidate.name}",
            )

    admit(path)
    handoff_directory = Path(
        tempfile.mkdtemp(prefix=f".{path.name}.publish-", dir=path.parent)
    )
    handoff = handoff_directory / "candidate"
    published = False
    try:
        try:
            os.replace(path, handoff)
        except OSError as exc:
            _noncanonical_fail("HISTORY-CONFLICT", str(exc))
        # A fixed-name swap is now quarantined under an unpredictable private
        # directory. Re-admit the moved object before the canonical name is touched.
        admit(handoff)
        try:
            os.replace(handoff, destination)
        except OSError as exc:
            _noncanonical_fail("HISTORY-CONFLICT", str(exc))
        published = True
        try:
            current = destination.lstat()
        except OSError as exc:
            _noncanonical_fail("READBACK-INDETERMINATE", str(exc))
        if (
            not stat.S_ISREG(current.st_mode)
            or stat.S_ISLNK(current.st_mode)
            or _noncanonical_is_reparse(current)
            or getattr(current, "st_nlink", 1) != 1
            or _noncanonical_file_identity(current) != identity
        ):
            _noncanonical_fail(
                "READBACK-INDETERMINATE",
                "published ledger identity changed at replacement",
            )
    finally:
        # rmdir cannot remove a foreign file. A contested or failed handoff is
        # deliberately preserved for diagnosis rather than pathname-cleaned.
        if published or not handoff.exists():
            try:
                handoff_directory.rmdir()
            except OSError:
                pass


def _publish_noncanonical_history_blob(
    item: Path, history_path: Path, expected_sha256: str, original_bytes: bytes, ledger_resource_budget=None,
) -> None:
    staging = item / f".{history_path.name}.tmp"
    existing = _read_exact_history_blob(history_path, expected_sha256, ledger_resource_budget=ledger_resource_budget)
    if existing is not None:
        if existing != original_bytes:
            _noncanonical_fail("HISTORY-CONFLICT", "history blob bytes changed")
        _cleanup_owned_history_staging(history_path, staging)
        return
    _write_exact_staging_file(staging, original_bytes)
    try:
        try:
            os.link(staging, history_path, follow_symlinks=False)
        except FileExistsError:
            existing = _read_exact_history_blob(history_path, expected_sha256, ledger_resource_budget=ledger_resource_budget)
            if existing is None:
                _noncanonical_fail(
                    "HISTORY-CONFLICT", "history publication raced without a file"
                )
        published = _read_exact_history_blob(history_path, expected_sha256, ledger_resource_budget=ledger_resource_budget)
        if published != original_bytes:
            _noncanonical_fail("HISTORY-CONFLICT", "history blob bytes changed")
    except OSError as exc:
        _noncanonical_fail("HISTORY-CONFLICT", str(exc))
    _cleanup_owned_history_staging(history_path, staging)


def publish_mixed_current_history_blob(
    item: Path, expected_sha256: str, original_bytes: bytes, ledger_resource_budget=None,
) -> tuple[Path, bool, tuple[int, int, int, int]]:
    """Publish exact current-ledger bytes using the existing create-once blob owner."""

    if hashlib.sha256(original_bytes).hexdigest() != expected_sha256:
        _noncanonical_fail("HISTORY-CONFLICT", "mixed history preimage digest differs")
    history_path = item / f"agent-runs.history.{expected_sha256}.jsonl"
    preexisting = _read_exact_history_blob(history_path, expected_sha256, ledger_resource_budget=ledger_resource_budget) is not None
    staging = item / f".{history_path.name}.tmp"
    staging_preexisting = staging.exists()
    try:
        _publish_noncanonical_history_blob(item, history_path, expected_sha256, original_bytes, ledger_resource_budget=ledger_resource_budget)
    except Exception:
        if not preexisting:
            # Publication may have succeeded before its readback or private
            # staging cleanup failed.  The writer still owns that new blob;
            # never leave it orphaned merely because no return value escaped.
            current = _noncanonical_read_owned_bytes(
                item / "agent-runs.jsonl", failure_id="READBACK-INDETERMINATE", ledger_resource_budget=ledger_resource_budget
            )
            if current == original_bytes:
                published = _read_exact_history_blob(history_path, expected_sha256, ledger_resource_budget=ledger_resource_budget)
                if published is not None:
                    if published != original_bytes or (staging_preexisting and staging.exists()):
                        _noncanonical_fail("HISTORY-CONFLICT", "new history cleanup identity is ambiguous")
                    _cleanup_owned_history_staging(history_path, staging)
                    identity = _noncanonical_file_identity(history_path.lstat())
                    if not remove_exact_mixed_owned_file(history_path, original_bytes, identity):
                        _noncanonical_fail("HISTORY-CONFLICT", "new history cleanup identity changed")
                elif not staging_preexisting and staging.exists():
                    identity = _noncanonical_file_identity(staging.lstat())
                    if not remove_exact_mixed_owned_file(staging, original_bytes, identity):
                        _noncanonical_fail("HISTORY-CONFLICT", "new history staging cleanup identity changed")
        raise
    metadata = history_path.lstat()
    return history_path, not preexisting, _noncanonical_file_identity(metadata)


def remove_exact_mixed_owned_file(
    path: Path, expected: bytes, identity: tuple[int, int, int, int]
) -> bool:
    """Reclaim only a transaction-created ordinary file with identical identity and bytes."""

    try:
        descriptor, opened = _noncanonical_open_ordinary(path, writable=False)
    except (LedgerNoncanonicalRecoveryError, FileNotFoundError):
        return False
    try:
        if (
            _noncanonical_file_identity(opened) != identity
            or getattr(opened, "st_nlink", 1) != 1
        ):
            return False
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = -1
            actual = stream.read(len(expected) + 1)
            after = os.fstat(stream.fileno())
        if actual != expected or _noncanonical_file_identity(after) != identity:
            return False
        current = path.lstat()
        if _noncanonical_file_identity(current) != identity:
            return False
        path.unlink()
        return True
    except OSError:
        return False
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _noncanonical_recovery_state(
    item: Path,
    expected_sha256: str,
    operation_id: str,
    recorded_at: str,
    validator: Any, ledger_resource_budget=None,
) -> tuple[str, bytes, Path, bytes]:
    ledger_path = item / "agent-runs.jsonl"
    history_path = item / f"agent-runs.history.{expected_sha256}.jsonl"
    current = _noncanonical_read_owned_bytes(ledger_path, failure_id="DRIFT", ledger_resource_budget=ledger_resource_budget)
    history = _read_exact_history_blob(history_path, expected_sha256, ledger_resource_budget=ledger_resource_budget)
    original = history if history is not None else current
    _validate_noncanonical_history(item, original, validator, ledger_resource_budget=ledger_resource_budget)
    marker = _noncanonical_history_marker(
        item, expected_sha256, original, operation_id, recorded_at
    )
    marker_bytes = (serialize_event(marker) + "\n").encode("utf-8")
    if current == marker_bytes and history is not None:
        return "applied", original, history_path, marker_bytes
    if current == original and hashlib.sha256(current).hexdigest() == expected_sha256:
        return "original", original, history_path, marker_bytes
    return "other", original, history_path, marker_bytes


def _validate_noncanonical_marker_candidate(
    item: Path, candidate: Path, validator: Any, ledger_resource_budget=None,
    transition_resource_budget=None,
) -> None:
    errors = validator.validate_work_item(
        item, ledger_path=candidate, strict_revise=False, ledger_resource_budget=ledger_resource_budget,
        transition_resource_budget=transition_resource_budget,
    )
    if errors:
        _noncanonical_fail("CANDIDATE-INVALID", "; ".join(errors))


def _command_apply_noncanonical_history(
    item: Path,
    expected_sha256: str,
    operation_id: str,
    recorded_at: str,
    validator: Any,
    inject_failure: str | None, ledger_resource_budget=None,
    transition_resource_budget=None,
) -> tuple[bool, Path]:
    state, original, history_path, marker_bytes = _noncanonical_recovery_state(
        item, expected_sha256, operation_id, recorded_at, validator, ledger_resource_budget=ledger_resource_budget
    )
    if state == "applied":
        return True, history_path
    if state != "original":
        _noncanonical_fail("DRIFT", "ledger digest or recovery marker changed")

    ledger_path = item / "agent-runs.jsonl"
    candidate = ledger_path.with_suffix(".jsonl.tmp")
    replaced = False
    staging_identity = None
    try:
        # The history blob is digest-bound and nonauthorizing. Publish that inert
        # prerequisite before materializing the fixed-name ledger candidate, so a
        # post-history interruption leaves no candidate path to recover or clean.
        _publish_noncanonical_history_blob(
            item, history_path, expected_sha256, original, ledger_resource_budget=ledger_resource_budget
        )
        if inject_failure == "post-history-publish":
            print("FAIL: injected post-history-publish interruption", file=sys.stderr)
            return False, history_path
        staging_identity = _write_exact_staging_file(candidate, marker_bytes)
        _validate_noncanonical_marker_candidate(item, candidate, validator, ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
        if inject_failure == "pre-ledger-replace":
            print("FAIL: injected pre-ledger-replace interruption", file=sys.stderr)
            return False, history_path
        _replace_exact_staging_file(
            candidate, ledger_path, marker_bytes, staging_identity
        )
        replaced = True
        if inject_failure == "post-ledger-replace-readback":
            _noncanonical_fail(
                "READBACK-INDETERMINATE", "injected post-replace readback failure"
            )
        actual = _noncanonical_read_owned_bytes(
            ledger_path, failure_id="READBACK-INDETERMINATE", ledger_resource_budget=ledger_resource_budget
        )
        if actual != marker_bytes:
            _noncanonical_fail("READBACK-INDETERMINATE", "marker readback changed")
    except OSError as exc:
        if replaced:
            _noncanonical_fail("READBACK-INDETERMINATE", str(exc))
        _noncanonical_fail("CANDIDATE-INVALID", str(exc))
    return False, history_path


def _command_rollback_noncanonical_history(
    item: Path,
    expected_sha256: str,
    operation_id: str,
    recorded_at: str,
    validator: Any,
    inject_failure: str | None, ledger_resource_budget=None,
) -> tuple[bool, Path]:
    state, original, history_path, marker_bytes = _noncanonical_recovery_state(
        item, expected_sha256, operation_id, recorded_at, validator, ledger_resource_budget=ledger_resource_budget
    )
    if state == "original":
        if history_path.exists():
            return True, history_path
        _noncanonical_fail("ROLLBACK-NOT-EMPTY", "recovery marker is absent")
    if state != "applied":
        _noncanonical_fail(
            "ROLLBACK-NOT-EMPTY", "rollback is frozen after a later append"
        )

    ledger_path = item / "agent-runs.jsonl"
    current = _noncanonical_read_owned_bytes(
        ledger_path, failure_id="ROLLBACK-NOT-EMPTY", ledger_resource_budget=ledger_resource_budget
    )
    if current != marker_bytes:
        _noncanonical_fail(
            "ROLLBACK-NOT-EMPTY", "rollback is frozen after a later append"
        )
    candidate = ledger_path.with_suffix(".jsonl.tmp")
    replaced = False
    staging_identity = None
    try:
        staging_identity = _write_exact_staging_file(candidate, original)
        if inject_failure == "pre-ledger-replace":
            print("FAIL: injected pre-ledger-replace interruption", file=sys.stderr)
            return False, history_path
        _replace_exact_staging_file(
            candidate, ledger_path, original, staging_identity
        )
        replaced = True
        if inject_failure == "post-ledger-replace-readback":
            _noncanonical_fail(
                "READBACK-INDETERMINATE", "injected rollback readback failure"
            )
        actual = _noncanonical_read_owned_bytes(
            ledger_path, failure_id="READBACK-INDETERMINATE", ledger_resource_budget=ledger_resource_budget
        )
        if actual != original:
            _noncanonical_fail("READBACK-INDETERMINATE", "rollback readback changed")
    except OSError as exc:
        if replaced:
            _noncanonical_fail("READBACK-INDETERMINATE", str(exc))
        _noncanonical_fail("CANDIDATE-INVALID", str(exc))
    return False, history_path


def _iter_active_items(active_dir: Path) -> list[Path]:
    if not active_dir.is_dir():
        return []
    return sorted(path for path in active_dir.iterdir() if path.is_dir())


def active_work_item(args: argparse.Namespace, command: str) -> Path | None:
    """Return one resolved current item, rejecting every non-active lifecycle path."""

    if args.work_item is None:
        print(f"FAIL: {command} requires --work-item", file=sys.stderr)
        return None

    item = args.work_item.resolve()
    work_items = next((parent for parent in item.parents if parent.name == "work-items"), None)
    active_root = work_items / "active" if work_items is not None else None
    if active_root is None or item.parent != active_root:
        print(
            f"FAIL: {command} requires a current work-items/active/<item> directory; "
            f"refusing non-active lifecycle path: {item}",
            file=sys.stderr,
        )
        return None
    return item


def command_recover_noncanonical_history(args: argparse.Namespace, *, ledger_resource_budget=None, transition_resource_budget=None) -> int:
    item = active_work_item(args, "recover-noncanonical-history")
    if item is None or not item.exists():
        print(f"FAIL: missing work item: {item}", file=sys.stderr)
        return 1
    try:
        expected_sha256 = _normalize_noncanonical_sha256(
            args.expected_ledger_sha256
        )
        _strict_noncanonical_inputs(args.operation_id, args.recorded_at)
        validator = load_validator()
        if not args.apply_admitted and not args.rollback_admitted:
            state, _original, history_path, marker_bytes = _noncanonical_recovery_state(
                item,
                expected_sha256,
                args.operation_id,
                args.recorded_at,
                validator, ledger_resource_budget=ledger_resource_budget
            )
            if state == "other":
                _noncanonical_fail("DRIFT", "ledger digest or recovery marker changed")
            marker_errors: list[str] = []
            marker_event = json.loads(marker_bytes)
            validator.validate_event(marker_event, item, set(), marker_errors)
            validator.validate_status(item, [marker_event], marker_errors)
            if marker_errors:
                _noncanonical_fail("CANDIDATE-INVALID", "; ".join(marker_errors))
            print(
                f"{NONCANONICAL_HISTORY_SUCCESS_MARKER} action=preflight "
                f"state={state} history={history_path.name}"
            )
            return 0
        try:
            with ledger_write_lock(item):
                if args.apply_admitted:
                    replay, history_path = _command_apply_noncanonical_history(
                        item,
                        expected_sha256,
                        args.operation_id,
                        args.recorded_at,
                        validator,
                        args.inject_failure, ledger_resource_budget=ledger_resource_budget,
                        transition_resource_budget=transition_resource_budget,
                    )
                    action = "apply"
                else:
                    replay, history_path = _command_rollback_noncanonical_history(
                        item,
                        expected_sha256,
                        args.operation_id,
                        args.recorded_at,
                        validator,
                        args.inject_failure, ledger_resource_budget=ledger_resource_budget
                    )
                    action = "rollback"
        except LedgerWriteLockError as exc:
            _noncanonical_fail("LOCKED", str(exc))
        if args.apply_admitted and args.inject_failure in {
            "post-history-publish",
            "pre-ledger-replace",
        }:
            return 1
        if args.rollback_admitted and args.inject_failure == "pre-ledger-replace":
            return 1
        print(
            f"{NONCANONICAL_HISTORY_SUCCESS_MARKER} action={action} "
            f"replay={str(replay).lower()} history={history_path.name}"
        )
        return 0
    except LedgerNoncanonicalRecoveryError as exc:
        print(f"FAIL: {exc.failure_id}: {exc}", file=sys.stderr)
        return 1


def command_init(args: argparse.Namespace, *, validator=None) -> int:
    item = active_work_item(args, "init")
    if item is None:
        return 1
    validator = load_validator() if validator is None else validator
    lifecycle = validator.load_lifecycle_owner()
    # Compatibility init may create a live item or change its navigation document.
    # Serialize those effects with the selected project's close, not with other projects.
    with lifecycle.LifecycleTransaction(item.parent.parent, input_role="work-items-root"):
        if active_work_item(args, "init") != item:
            raise lifecycle.LifecycleError("WI-LIFECYCLE-LOCK-IDENTITY", "selected active item changed")
        # init may repair a legacy directory. It must not re-create a logical
        # item already placed elsewhere by the lifecycle owner (including on retry).
        slug = os.path.normcase(item.name)
        if not item.exists() and lifecycle.has_existing_work_item_placement(item.parent.parent, slug):
            raise lifecycle.LifecycleError("WI-CATEGORY-DUAL-LOCATION",
                f"cannot create active work-item:{slug}: this identity already has a lifecycle placement")
        item.mkdir(parents=True, exist_ok=True)
        errors = ensure_status_sections(item, args, validator)
        if errors:
            for error in errors:
                print(f"FAIL: {error}", file=sys.stderr)
            print(f"RESULT: FAIL ({len(errors)} errors)", file=sys.stderr)
            return 1
        (item / "agent-runs.jsonl").touch(exist_ok=True)
    print(f"RESULT: PASS init ({item})")
    return 0


def _append_candidate_bytes(previous: bytes, event: dict[str, Any]) -> bytes:
    separator = b"" if not previous or previous.endswith(b"\n") else b"\n"
    return previous + separator + serialize_event(event).encode("utf-8") + b"\n"


def _capture_ledger_preimage(path: Path, validator: Any, ledger_resource_budget=None):
    """Retain identity and bytes from the very same original reader acquisition."""
    owner = validator.load_lifecycle_owner()
    try:
        os.lstat(path)
    except FileNotFoundError:
        return owner, None, b""
    except OSError as error:
        raise ValueError(f"WI-LEDGER-RESOURCE-DRIFT: cannot inspect ledger ({type(error).__name__})") from error
    data, snapshot = validator._read_ledger_image(path, ledger_resource_budget)
    return owner, snapshot, data


def _receive_append_operation(item, validator, states, acquisition, diagnostics,
                              previous, candidate, requested_events):
    """Bind the transaction's exhaustive requested rows to one received result."""
    if acquisition != [True] or len(states) != 1 or type(states[0]) is not validator.WorkItemObligationStateV1:
        raise ValueError("; ".join((*diagnostics, "WI-LEDGER-OPERATION-RESULT: complete current result unavailable")))
    initial = states[0]._current_result
    if type(initial) is not validator._CurrentReductionV1 or tuple(diagnostics) != initial.diagnostics:
        raise ValueError("; ".join((*diagnostics, "WI-LEDGER-OPERATION-RESULT: diagnostic/result association differs")))
    receiving_errors = []
    result = initial.receive(item, receiving_errors)
    if result is None:
        raise ValueError("; ".join((*diagnostics, *receiving_errors,
                                     "WI-LEDGER-OPERATION-RESULT: current receiving unavailable")))
    owner = validator._context_evaluation(result.context)
    if owner is None or owner.selected_input.raw != candidate:
        raise ValueError("WI-LEDGER-OPERATION-RESULT: selected candidate bytes differ")
    native_rows = owner.selected_input.rows
    if candidate != previous:
        suffix = b"".join((serialize_event(event) + "\n").encode("utf-8") for event in requested_events)
        separator = b"" if not previous or previous.endswith(b"\n") else b"\n"
        if not requested_events or candidate != previous + separator + suffix:
            raise ValueError("WI-LEDGER-OPERATION-RESULT: requested rows do not exhaust the exact candidate suffix")
        selected = native_rows[-len(requested_events):]
        if len(selected) != len(requested_events) or any(
            serialize_event(dict(row.event)) != serialize_event(event)
            for row, event in zip(selected, requested_events)
        ):
            raise ValueError("WI-LEDGER-OPERATION-RESULT: requested native row count or order differs")
    else:
        requested = {}
        for event in requested_events:
            serialized = serialize_event(event)
            if serialized in requested:
                raise ValueError("WI-LEDGER-OPERATION-RESULT: replay reuses a requested raw identity")
            requested[serialized] = None
        for row in native_rows:
            serialized = serialize_event(dict(row.event))
            if serialized in requested:
                if requested[serialized] is not None:
                    raise ValueError("WI-LEDGER-OPERATION-RESULT: replay does not bind one exact requested raw event")
                requested[serialized] = row
        if any(row is None for row in requested.values()):
            raise ValueError("WI-LEDGER-OPERATION-RESULT: replay requested raw event is absent")
        selected = tuple(requested.values())
    ordinals = tuple(row.raw_line_ordinal for row in selected)
    if len(set(ordinals)) != len(ordinals):
        raise ValueError("WI-LEDGER-OPERATION-RESULT: publication reuses a physical raw identity")
    raw_identities = {row.raw_line_ordinal: row.raw_body_sha256 for row in selected}

    # Only native descendants belong to this publication. A source-authenticated
    # transform may change its value; its original ordinal/body digest remain.
    native_positions = {}
    for position, row in enumerate(result.context.rows):
        if row.projection_transformation == "transferred":
            continue
        ordinal = row.raw_line_ordinal
        if ordinal not in raw_identities:
            continue
        if ordinal in native_positions or row.raw_body_sha256 != raw_identities[ordinal]:
            raise ValueError("WI-LEDGER-OPERATION-RESULT: native semantic origin is ambiguous or differs")
        native_positions[ordinal] = position
    positions = tuple(native_positions[ordinal] for ordinal in ordinals if ordinal in native_positions)
    veto = result.operation_diagnostics(requested_positions=tuple(positions), strict=False)
    if veto:
        # A record-only projection distinguishes existing blocking failures from
        # refusal of the selected effect, solely for rendering this same result.
        if veto == result.operation_diagnostics(requested_positions=(), strict=False):
            for observation in result.closure_diagnostics:
                print(f"OBSERVATION: {observation}")
        raise ValueError("; ".join(veto))
    return result, tuple(positions)


def _review_settlement_event_factory(event, selected):
    """Use the existing exact replay/no-op path for the new settlement operation."""
    selected = [row for row in selected if str(row.get("runId", "")).casefold() == event["runId"].casefold()]
    if not selected:
        return event
    if len(selected) != 1 or selected[0] != event:
        raise ValueError("C3-review-proof: changed-field/ambiguous settlement replay")
    return None


def _review_receiving_predicates(validator, result, events):
    """Keep the same selected proof input snapshots through placement/replay."""
    if not any("reviewClosureProofs" in event for event in events):
        return ()
    owner = validator._context_evaluation(result.context)
    if owner is None:
        raise ValueError("C3-review-proof: native current receiving owner unavailable")
    return tuple(owner.inputs.predicates[key] for key in owner.inputs.required_keys)


def _append_event_transaction(
    item: Path, validator: Any, event_factory: Any, on_abort: Any = None,
    *, candidate_custody_blobs: dict[str, bytes] | None = None, before_replace: Any = None, ledger_resource_budget=None,
    transition_resource_budget=None, _replay_run_id: str | None = None,
    _factory_uses_parsed_events: bool = False, _source_observation_run_id: str | None = None,
    _on_terminal_candidate: Callable[[dict[str, Any]], None] | None = None,
    _managed_group=None, _managed_ordinary=None,
) -> bool:
    """Append one validator-approved event, or report an idempotent no-op.

    The factory runs while the ledger lock is held so a launch lookup and its
    terminal append observe one indivisible ledger state.
    """
    lifecycle = validator.load_lifecycle_owner()
    ledger_path = item / "agent-runs.jsonl"
    if _managed_ordinary is not None:
        if (_managed_group is not None or type(_managed_ordinary) is not lifecycle._ManagedOrdinaryLedgerIntake
                or _managed_ordinary.ledger != ledger_path):
            raise ValueError(f"{lifecycle._MANAGED_NAVIGATION_FAILURE}: ordinary ledger owner differs")
        _managed_ordinary._verify()
    # Kill-safe old-or-new transaction (decision 2026-07-16-review-verdict-closure):
    # lock -> read -> merge -> write TEMP (same dir) -> validate the CANDIDATE ->
    # exact native placement -> unlock. NO automatic stale-lock takeover (the ABA reclamation
    # race is unfixable without fencing): on timeout we fail closed with a manual
    # recovery diagnostic. Power-loss durability is explicitly NOT claimed.
    lock_path = item / "agent-runs.jsonl.lock"
    lock_fd = None
    for _attempt in range(50):  # ~5s bounded retry
        try:
            lock_fd = _create_ledger_lock(lock_path)
            break
        except FileExistsError:
            time.sleep(0.1)
    if lock_fd is None:
        holder = ""
        try:
            holder = lock_path.read_text(encoding="utf-8").strip()
        except OSError:
            pass
        raise LedgerWriteLockError(
            f"ledger locked ({lock_path}; holder: {holder or 'unknown'}). "
            "No automatic takeover — verify the holder pid is dead, remove the lock file, retry."
        )

    candidate = ledger_path.with_suffix(".jsonl.tmp")
    publication = None
    try:
        lifecycle, original, previous_bytes = _capture_ledger_preimage(ledger_path, validator, ledger_resource_budget)
        explicit_budget = ledger_resource_budget
        acquisition_demand = validator.inspect_ledger_resource_demand(
            ledger_path, explicit_budget, source_bytes=previous_bytes)
        ledger_resource_budget = validator.resolve_ledger_resource_budget(
            explicit_budget.max_events if explicit_budget is not None else None,
            explicit_budget.max_ledger_bytes if explicit_budget is not None else None,
            demand=acquisition_demand)
        requested = ()
        duplicate_observation_hint = False
        previous_events = []
        if previous_bytes:
            errors: list[str] = []
            previous_events = validator.load_jsonl(ledger_path, errors, source_bytes=previous_bytes,
                                                   ledger_resource_budget=ledger_resource_budget)
            if errors:
                raise ValueError("; ".join(errors))
            if _replay_run_id is not None:
                requested = tuple(row for row in previous_events if row.get("runId") == _replay_run_id)
            if _source_observation_run_id is not None:
                folded_id = _source_observation_run_id.casefold()
                duplicate_observation_hint = any(
                    isinstance(run_id := row.get("runId"), str) and run_id.casefold() == folded_id
                    for row in previous_events
                )
        # Settlement and source observations reuse the strict reader's parsed objects.
        # Other factories retain their original exact-text contract and memory lifetime.
        if _factory_uses_parsed_events:
            event = event_factory(previous_events)
            del previous_events
        else:
            del previous_events
            event = event_factory(previous_bytes.decode("utf-8"))
        if _managed_ordinary is not None:
            _managed_ordinary.prepare(previous_bytes, event, lock_path, lock_fd)
        ledger_resource_budget, resource_inputs = lifecycle._admit_ledger_operation(
            item, ledger_path, previous_bytes, ledger_resource_budget=explicit_budget,
            known_row_bytes=() if event is None else ((serialize_event(event) + "\n").encode("utf-8"),),
            unknown_terminal_rows=int(event is not None and event.get("eventKind") == "launch"),
            validator=validator, transition_resource_budget=transition_resource_budget)
        if event is not None and "reviewClosureProofs" in event:
            # First placement only. Exact replay uses durable support and never
            # reacquires obsolete historical subject/loop witnesses.
            resource_inputs = (*resource_inputs, *validator.capture_review_settlement_witnesses(item, event))
        if event is None:
            states, acquisition = [], []
            errors = validator.validate_work_item(
                item, selected_ledger_bytes=previous_bytes, strict_revise=False,
                ledger_resource_budget=ledger_resource_budget,
                transition_resource_budget=transition_resource_budget,
                obligation_state_out=states, ledger_acquisition_complete_out=acquisition,
            )
            if _replay_run_id is not None and len(requested) != 1:
                raise ValueError("WI-LEDGER-OPERATION-RESULT: replay effect identity is absent or repeated")
            result, _positions = _receive_append_operation(item, validator, states, acquisition, errors,
                                      previous_bytes, previous_bytes, requested)
            resource_inputs = (*resource_inputs, *_review_receiving_predicates(validator, result, requested))
            for observation in result.closure_diagnostics:
                print(f"OBSERVATION: {observation}")
            if original is not None:
                lifecycle._verify_captured_file(original, "WI-LEDGER-RESOURCE-DRIFT")
            if any(not predicate.qualify() for predicate in resource_inputs):
                raise ValueError("WI-LEDGER-RESOURCE-DRIFT: selected participant changed before replay receiving")
            if _on_terminal_candidate is not None:
                _on_terminal_candidate(requested[0])
            return False
        if duplicate_observation_hint and _is_source_observation(event, item):
            # A raw identity hit is only a hint: history can be projected. Let the
            # ordinary validator refuse duplicates before writing a temporary copy.
            # A successful preview never authorizes placement.
            preview = _append_candidate_bytes(previous_bytes, event)
            states, acquisition = [], []
            errors = validator.validate_work_item(item, ledger_path=ledger_path, strict_revise=False,
                selected_ledger_bytes=preview, ledger_resource_budget=ledger_resource_budget,
                transition_resource_budget=transition_resource_budget,
                obligation_state_out=states, ledger_acquisition_complete_out=acquisition)
            _receive_append_operation(item, validator, states, acquisition, errors,
                previous_bytes, preview, (event,))
            del preview, states
        with lifecycle.qualified_ledger_publication(ledger_path, original) as publication:
            expected_candidate = _append_candidate_bytes(previous_bytes, event)
            record = publication.create_qualified_candidate(candidate, expected_candidate)
            # The logical writer qualifies this actual native object exactly once.
            custody_args = {"historical_pass_custody_blobs": candidate_custody_blobs} if candidate_custody_blobs is not None else {}
            states, acquisition = [], []
            errors = validator.validate_work_item(item, ledger_path=record.locator, strict_revise=False,
                **custody_args, ledger_resource_budget=ledger_resource_budget,
                transition_resource_budget=transition_resource_budget,
                obligation_state_out=states, ledger_acquisition_complete_out=acquisition)
            result, _positions = _receive_append_operation(item, validator, states, acquisition, errors,
                previous_bytes, expected_candidate, (event,))
            resource_inputs = (*resource_inputs, *_review_receiving_predicates(validator, result, (event,)))
            for observation in result.closure_diagnostics:
                print(f"OBSERVATION: {observation}")
            if before_replace is not None:
                before_replace()
            if any(not predicate.qualify() for predicate in resource_inputs):
                raise ValueError("WI-LEDGER-RESOURCE-DRIFT: selected participant changed before placement")
            try:
                publication.place_qualified_candidate(record, original)
            finally:
                # A failed placement observation may leave the new ledger on
                # disk. Pin the only acceptable event even then. This records
                # no success, suppresses no error and never authorizes a retry.
                if _on_terminal_candidate is not None and publication.qualified_outcome in ("published", "unknown"):
                    _on_terminal_candidate(event)
        # Only an existing managed producer observes the settled postimage
        # here: the qualified publication has closed, the ledger lock is held.
        if _managed_group is not None:
            _managed_group.observe_settlement(previous_bytes, expected_candidate,
                candidate_custody_blobs, lock_path, lock_fd)
        if _managed_ordinary is not None:
            _managed_ordinary.observe_settlement(previous_bytes, expected_candidate,
                candidate_custody_blobs, lock_path, lock_fd)
    except BaseException as error:
        if on_abort is not None and (publication is None or publication.qualified_outcome in {"unattempted", "no-effect"}):
            try:
                on_abort()
            except BaseException as cleanup:
                BaseException.add_note(error, f"ledger abort cleanup: {cleanup}")
        if isinstance(error, lifecycle.LifecycleError):
            translated = ValueError(f"{error.failure_id}: {error}")
            for note in getattr(error, "__notes__", ()):
                translated.add_note(note)
            raise translated from error
        raise
    finally:
        if _managed_group is not None and publication is not None:
            # The stock publication owns exact placement classification. Do
            # not infer it from the observer or from a later exception.
            _managed_group.placement_outcome = publication.qualified_outcome
        if _managed_ordinary is not None and publication is not None:
            _managed_ordinary.placement_outcome = publication.qualified_outcome
        os.close(lock_fd)
        lock_path.unlink(missing_ok=True)

    return True


def _git_custody_value(root: Path, *arguments: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", *arguments],
            text=True, stderr=subprocess.PIPE, timeout=10,
        ).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("WI-LEDGER-CUSTODY-SOURCE-DRIFT: Git worktree identity unavailable") from exc


def _ordinary_custody_source(root: Path, artifact: str) -> bytes:
    try:
        path = (root / artifact).resolve(strict=True)
        if root not in path.parents:
            raise ValueError("WI-LEDGER-CUSTODY-SOURCE-DRIFT: source path escapes worktree")
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("WI-LEDGER-CUSTODY-SOURCE-DRIFT: source is not an ordinary file")
        return path.read_bytes()
    except OSError as exc:
        raise ValueError("WI-LEDGER-CUSTODY-SOURCE-DRIFT: source artifact unavailable") from exc


def _acquire_custody_snapshot(
    item: Path, source_bytes: bytes, digest: str, validator: Any,
    owned: dict[str, Path], *, owned_identities: dict[str, tuple[int, int]] | None = None,
) -> Path:
    """Publish or reuse the single digest-only snapshot store for both custody routes."""
    directory = item / "review-artifact-custody"
    snapshot = directory / digest
    directory.mkdir(exist_ok=True)
    directory_stat = directory.lstat()
    if not stat.S_ISDIR(directory_stat.st_mode) or directory.is_symlink() or directory.is_junction():
        raise ValueError("WI-LEDGER-CUSTODY-SNAPSHOT-MISMATCH: snapshot directory is linked or invalid")
    try:
        fd = os.open(snapshot, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        if not validator._ordinary_custody_snapshot(item, f"review-artifact-custody/{digest}", digest):
            raise ValueError("WI-LEDGER-CUSTODY-SNAPSHOT-MISMATCH: existing snapshot conflicts")
    else:
        owned["snapshot"] = snapshot
        if owned_identities is not None:
            info = os.fstat(fd)
            owned_identities["snapshot"] = info.st_dev, info.st_ino
        with os.fdopen(fd, "wb") as stream:
            stream.write(source_bytes)
            stream.flush()
    return snapshot


def _capture_review_custody(
    item: Path, args: argparse.Namespace, validator: Any,
    previous: str, event: dict[str, Any], owned: dict[str, Path], ledger_resource_budget=None,
) -> dict[str, Any]:
    digest = args.expected_reviewed_sha256
    expected_ledger = args.expected_ledger_sha256
    target_digest = args.target_raw_line_sha256
    if any(not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value, re.ASCII) is None
           for value in (digest, expected_ledger, target_digest)):
        raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: expected digests must be lowercase SHA-256")
    if hashlib.sha256(previous.encode("utf-8")).hexdigest() != expected_ledger:
        raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: ledger digest changed")
    parse_errors: list[str] = []
    metadata: list[dict[str, Any]] = []
    events = validator.load_jsonl(item / "agent-runs.jsonl", parse_errors, metadata, previous.encode("utf-8"), ledger_resource_budget=ledger_resource_budget)
    if parse_errors:
        raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: ledger is not parseable")
    closes = event.get("closesRunIds")
    if not isinstance(closes, list) or len(closes) != 1 or not isinstance(closes[0], str):
        raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: custody requires one target")
    target_id = closes[0]
    matches = [index for index, row in enumerate(events)
               if isinstance(row.get("runId"), str) and row["runId"].casefold() == target_id.casefold()]
    if len(matches) != 1:
        raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: target missing or non-unique")
    target_index = matches[0]
    target = events[target_index]
    if (
        target.get("runId") != target_id or target.get("gate") != "REVISE"
        or metadata[target_index]["sha256"] != target_digest
        or any(target_id in row.get("closesRunIds", []) for row in events if isinstance(row.get("closesRunIds"), list))
        or target.get("artifact") != event.get("artifact")
        or (target.get("lane") is not None and target.get("lane") != event.get("lane"))
        or event.get("artifactRevision") != digest
    ):
        raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: target, artifact, lane, or digest binding changed")
    artifact = event["artifact"]
    if not validator._safe_repo_relative(artifact) or Path(artifact).is_absolute() or not artifact or artifact == ".":
        raise ValueError("WI-LEDGER-CUSTODY-SOURCE-DRIFT: source artifact key is unsafe")
    parent_root = validator.repo_root_for(item)
    source_root = args.source_worktree
    if parent_root is None or source_root is None or not source_root.is_dir():
        raise ValueError("WI-LEDGER-CUSTODY-SOURCE-DRIFT: source root unavailable")
    source_root = source_root.resolve()
    if Path(_git_custody_value(source_root, "--show-toplevel")).resolve() != source_root:
        raise ValueError("WI-LEDGER-CUSTODY-SOURCE-DRIFT: source is not a worktree root")
    source_git_dir = Path(_git_custody_value(source_root, "--absolute-git-dir"))
    source_common = Path(_git_custody_value(source_root, "--path-format=absolute", "--git-common-dir"))
    parent_common = Path(_git_custody_value(parent_root, "--path-format=absolute", "--git-common-dir"))
    if (
        source_root == parent_root.resolve() or source_common.resolve() != parent_common.resolve()
        or source_git_dir.parent.name != "worktrees"
        or source_git_dir.name != args.expected_source_worktree_id
    ):
        raise ValueError("WI-LEDGER-CUSTODY-SOURCE-DRIFT: linked worktree identity differs")
    head = _git_custody_value(source_root, "HEAD")
    source_bytes = _ordinary_custody_source(source_root, artifact)
    if hashlib.sha256(source_bytes).hexdigest() != digest or _git_custody_value(source_root, "HEAD") != head:
        raise ValueError("WI-LEDGER-CUSTODY-SOURCE-DRIFT: approved source bytes or HEAD changed")
    _acquire_custody_snapshot(item, source_bytes, digest, validator, owned)
    event["reviewArtifactCustody"] = {
        "kind": "linked-worktree-review-v1", "targetRunId": target_id,
        "targetRawLineSha256": target_digest,
        "sourceWorktreeId": args.expected_source_worktree_id, "sourceHead": head,
        "sourceArtifact": artifact, "snapshot": f"review-artifact-custody/{digest}",
        "reviewedSha256": digest,
    }
    return event


def _capture_retained_stewardship_report(item: Path, validator: Any, ref: str):
    """Use the same item/repository locator and strict captured report for both paths."""
    if (not isinstance(ref, str) or not validator._safe_repo_relative(ref)
            or ref in {"", "."} or Path(ref).drive or Path(ref).is_absolute()):
        raise ValueError("WI-RETAINED-PREIMAGE: assessment report must be an ordinary relative path")
    report_path = item / ref
    if not report_path.exists() and not report_path.is_symlink():
        root = validator.repo_root_for(item)
        if root is None:
            raise ValueError("WI-RETAINED-PREIMAGE: report has no repository identity")
        report_path = root / ref
    owner = validator.load_lifecycle_owner()
    try:
        return owner._capture_file_snapshot(report_path, failure_id="WI-RETAINED-PREIMAGE",
                                           maximum_bytes=RETAINED_STEWARDSHIP_REPORT_MAX_BYTES)
    except (OSError, owner.LifecycleError) as exc:
        raise ValueError("WI-RETAINED-PREIMAGE: assessment report is unavailable or cannot be captured") from exc


def _receive_retained_attachment_assessment(item: Path, validator: Any, event: dict[str, Any], args) -> None:
    """Derive evidence from pinned report bytes, not a new acceptance authority."""
    if (not all((args.run_id, args.started_at, args.updated_at))
            or not validator.retained_stewardship_event(event)
            or not event.get("artifact") or not isinstance(event.get("artifactRevision"), str)
            or validator.SHA256_RE.fullmatch(event["artifactRevision"]) is None):
        raise ValueError("WI-RETAINED-PREIMAGE: actual standalone stewardship PASS, run identity, times and pinned report are required")
    report = _capture_retained_stewardship_report(item, validator, event["artifact"])
    digest = hashlib.sha256(report.data).hexdigest()
    if digest != event["artifactRevision"]:
        raise ValueError("WI-RETAINED-PREIMAGE: accepted report digest differs")
    assessment = validator.decode_json_object(
        report.data, source="received retained attachment assessment",
        maximum_bytes=len(report.data))
    grouped = assessment.get("kind") == validator._RETAINED_GROUP + "-assessment"
    if grouped:
        inventory, _members = validator.retained_attachment_group_assessment(item, assessment, run_id=event["runId"])
        ref, byte_count, content_sha = inventory["directory"], inventory["identityBytesRead"], inventory["manifestSha256"]
    else:
        ref, byte_count, content_sha = assessment.get("ref"), assessment.get("byteCount"), assessment.get("sha256")
    if ((not grouped and assessment.get("kind") != "retained-work-attachment-assessment")
            or assessment.get("workItem") != item.name or event.get("scope") != [ref]):
        raise ValueError("WI-RETAINED-PREIMAGE: assessment owner or exact attachment scope differs")
    descriptor = {
        "schemaVersion": 1, "kind": "retained-preimage", "workItem": item.name,
        "purpose": validator._RETAINED_GROUP if grouped else "retained-work-attachment",
        "byteCount": byte_count, "sha256": content_sha,
        "provenance": {"ref": event["artifact"], "sha256": digest,
                       "snapshot": f"review-artifact-custody/{digest}"},
    }
    evidence = event.setdefault("evidence", [])
    report_evidence = {"kind": "artifact", "ref": event["artifact"]}
    if report_evidence not in evidence:
        evidence.append(report_evidence)
    evidence.append({"kind": "artifact", "ref": ref,
                     "result": json.dumps(descriptor)})


def _retained_copy_fact(item: Path, event: dict, digest: str, raw_sha: str) -> dict:
    """Describe the immutable evidence copy this producer emitted, not its inputs."""
    return {"schemaVersion": 1, "kind": "material-source-receipt",
            "owner": f"work-item:{item.name}", "producer": "orche/retained-assessment-writer",
            "source": f"review-artifact-custody/{digest}", "sourceRevision": digest,
            "role": "historical-evidence-copy", "outgoingNavigation": [],
            "coverage": "one-emitted-revision", "runId": event["runId"],
            "association": f"review-artifact-custody/historical-pass/{raw_sha}.json"}


def _append_retained_preimage(item: Path, validator: Any, event: dict[str, Any], profiles: list[tuple[dict, dict]], *, ledger_resource_budget=None, transition_resource_budget=None, material_sources_out=None, verify_material_owner=None, _managed_group=None) -> bool:
    """Extend the existing append/custody transaction, never the retained payload."""
    owner = validator.load_lifecycle_owner()

    def verify_selection():
        if verify_material_owner is not None:
            verify_material_owner()

    verify_selection()
    blobs: dict[str, bytes] = {}
    created_files: list[tuple[Path, bytes, tuple[int, int, int, int]]] = []
    created_directories: list[Path] = []
    captures: list[Any] = []
    # Retain these identifiers locally during preparation; do not emit until commit.
    copy_fact = None

    def prepare(previous: str) -> dict[str, Any]:
        nonlocal copy_fact
        verify_selection()
        report_ref = profiles[0][1]["provenance"]["ref"]
        report = _capture_retained_stewardship_report(item, validator, report_ref)
        digest = hashlib.sha256(report.data).hexdigest()
        for entry, profile in profiles:
            if profile["provenance"]["sha256"] != digest:
                raise ValueError("WI-RETAINED-PREIMAGE: accepted report digest differs")
            captures.append(validator.capture_retained_preimage_payload(item, entry, profile, report_data=report.data))
        captures.append(report)
        if _managed_group is not None:
            if len(profiles) != 1:
                raise ValueError("WI-RETAINED-PREIMAGE: managed intake requires one exact assessment")
            entry, profile = profiles[0]
            if isinstance(captures[0], validator._RetainedAttachmentGroupRegistration):
                assessment, _, _ = validator._read_group_assessment(
                    item, entry, profile, report.data, run_id=event["runId"])
                _managed_group.prepare(previous.encode("utf-8"), report, captures[0], assessment)
            elif (profile["purpose"] == "retained-work-attachment"
                    and type(captures[0]) is owner.CapturedFileSnapshot):
                # capture_retained_preimage_payload already qualified the
                # report, exact body bytes, role and observed representation.
                assessment = validator.decode_json_object(report.data,
                    source="received retained attachment assessment", maximum_bytes=len(report.data))
                _managed_group.prepare(previous.encode("utf-8"), report, captures[0],
                    assessment, single_ref=entry["ref"])
            else:
                raise ValueError("WI-RETAINED-PREIMAGE: managed intake requires one exact attachment or group")
        line = serialize_event(event).encode("utf-8")
        candidate = _append_candidate_bytes(previous.encode("utf-8"), event)
        ordinal = len(candidate.splitlines(keepends=True))
        raw_sha = hashlib.sha256(line).hexdigest()
        association = owner._historical_pass_association(candidate, event, ordinal, raw_sha, digest)
        blobs[f"review-artifact-custody/{digest}"] = report.data
        blobs[f"review-artifact-custody/historical-pass/{raw_sha}.json"] = validator._canonical_projection_bytes(association)
        if material_sources_out is not None:
            copy_fact = _retained_copy_fact(item, event, digest, raw_sha)
        return event

    def publish() -> None:
        for capture in captures:
            if _managed_group is not None and isinstance(capture, validator._RetainedAttachmentGroupRegistration):
                observation = []
                capture.verify(_managed_observation=observation)
                _managed_group.observe_registration(capture, observation)
            elif _managed_group is not None and capture is captures[0]:
                revision = owner._managed_navigation_revision(capture.path)
                validator.verify_retained_payload(capture)
                _managed_group.observe_single_registration(capture, revision)
            else:
                validator.verify_retained_payload(capture)
        for directory in (item / "review-artifact-custody", item / "review-artifact-custody" / "historical-pass"):
            verify_selection()
            if not directory.exists():
                directory.mkdir()
                created_directories.append(directory)
        for key, data in blobs.items():
            verify_selection()
            path = item / key
            if "/historical-pass/" in key:
                identities: list[tuple[int, int, int, int]] = []
                try:
                    owner._projection_create_or_exact(path, data, "WI-RETAINED-PREIMAGE", created_identities=identities)
                finally:
                    if identities:
                        created_files.append((path, data, identities[0]))
            else:
                owned: dict[str, Path] = {}
                creator: dict[str, tuple[int, int]] = {}
                try:
                    _acquire_custody_snapshot(item, data, path.name, validator, owned, owned_identities=creator)
                finally:
                    if "snapshot" in owned:
                        info = path.lstat()
                        if (info.st_dev, info.st_ino) != creator["snapshot"]:
                            raise ValueError("WI-RETAINED-PREIMAGE: snapshot creator identity changed")
                        created_files.append((path, data, _noncanonical_file_identity(info)))
        verify_selection()

    def abort() -> None:
        clean = True
        for path, data, identity in reversed(created_files):
            clean = remove_exact_mixed_owned_file(path, data, identity) and clean
        for directory in reversed(created_directories):
            if directory.exists() and not any(directory.iterdir()):
                directory.rmdir()
            else:
                clean = False
        if not clean:
            raise ValueError("WI-RETAINED-PREIMAGE: changed or ambiguous owned append residue preserved")

    placed = _append_event_transaction(item, validator, prepare, on_abort=abort,
        candidate_custody_blobs=blobs, before_replace=publish, ledger_resource_budget=ledger_resource_budget,
        transition_resource_budget=transition_resource_budget, _managed_group=_managed_group)
    if placed and material_sources_out is not None and copy_fact is not None:
        material_sources_out.append(copy_fact)
    return placed


def _valid_source_observation_scope(scopes: object) -> bool:
    return isinstance(scopes, list) and 1 <= len(scopes) <= 64 and all(
        isinstance(scope, str) and not scope.endswith(" ")
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/ -]{0,159}", scope) is not None
        for scope in scopes
    )


def _is_source_observation(event: dict[str, Any], item: Path) -> bool:
    if (event.get("role") != SOURCE_OBSERVATION_ROLE or set(event) != _SOURCE_OBSERVATION_FIELDS
            or type(event["schemaVersion"]) is not int or event["schemaVersion"] != 2
            or event["workItem"] != item.name or event["eventKind"] != "standalone"
            or event["executionRole"] != "none" or event["status"] != "completed"
            or event["gate"] != "none" or not _valid_source_observation_scope(event["scope"])):
        return False
    timestamp = event["startedAt"]
    if (not isinstance(timestamp, str) or event["updatedAt"] != timestamp
            or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", timestamp) is None):
        return False
    match = _SOURCE_OBSERVATION_NOTE.fullmatch(event["notes"]) if isinstance(event["notes"], str) else None
    return match is not None and event["runId"] == f"{SOURCE_OBSERVATION_ROLE}-{match[1]}-{match[2]}"


def _build_source_observation(args: argparse.Namespace, item: Path) -> dict[str, Any]:
    if re.fullmatch(_SOURCE_OBSERVATION_LABEL, args.source) is None:
        raise ValueError("observe-source requires a bounded source label")
    if re.fullmatch(r"[0-9A-Fa-f]{64}", args.receipt_sha256) is None:
        raise ValueError("observe-source requires a SHA-256 receipt digest")
    if not _valid_source_observation_scope(args.scope):
        raise ValueError("observe-source requires 1 to 64 bounded single-line scope labels")
    digest = args.receipt_sha256.lower()
    timestamp = utc_timestamp()
    return {
        "schemaVersion": 2,
        "eventKind": "standalone",
        "runId": f"{SOURCE_OBSERVATION_ROLE}-{args.source}-{digest}",
        "workItem": item.name,
        "role": SOURCE_OBSERVATION_ROLE,
        "executionRole": "none",
        "status": "completed",
        "gate": "none",
        "scope": args.scope,
        "startedAt": timestamp,
        "updatedAt": timestamp,
        "notes": f"{SOURCE_OBSERVATION_ROLE}: source={args.source}; receipt-sha256={digest}; origin=unverified",
    }


@contextmanager
def _material_source_root_owner(item, args, validator, *, ledger_resource_budget=None, transition_resource_budget=None):
    """Serialize this opt-in producer with the already selected physical lifecycle owner."""
    lifecycle = validator.load_lifecycle_owner()
    failure_id = "WI-LIFECYCLE-LOCK-IDENTITY"
    try:
        chain = lifecycle._capture_path_parent_chain(item / "agent-runs.jsonl", failure_id)

        def verify_selection():
            if active_work_item(args, "append") != item:
                raise lifecycle.LifecycleError(failure_id, "selected active material source changed")
            lifecycle._verify_captured_parent_chain(chain, failure_id)

        with lifecycle.LifecycleTransaction(item.parent.parent, input_role="work-items-root",
                binding_evidence=(("chain", chain),), ledger_resource_budget=ledger_resource_budget,
                transition_resource_budget=transition_resource_budget):
            verify_selection()
            yield verify_selection
            verify_selection()
    except lifecycle.LifecycleError as error:
        translated = ValueError(f"{error.failure_id}: {error}")
        for note in getattr(error, "__notes__", ()):
            translated.add_note(note)
        raise translated from error


def command_append(args: argparse.Namespace, *, ledger_resource_budget=None, transition_resource_budget=None) -> int:
    observation = getattr(args, "command", None) == "observe-source"
    item = active_work_item(args, "observe-source" if observation else "append")
    if item is None:
        return 1
    if not item.exists():
        print(f"FAIL: missing work item: {item}", file=sys.stderr)
        return 1

    validator = load_validator()
    try:
        event = _build_source_observation(args, item) if observation else build_event(args, validator)
        receive_attachment = getattr(args, "retained_work_attachment_assessment", False)
        material_sources = [] if getattr(args, "material_source_receipt", False) else None
        if material_sources is not None and not receive_attachment:
            raise ValueError("--material-source-receipt requires the retained-assessment writer")
        material_owner = (_material_source_root_owner(item, args, validator,
            ledger_resource_budget=ledger_resource_budget,
            transition_resource_budget=transition_resource_budget)
            if material_sources is not None else nullcontext())
        with material_owner as verify_material_owner:
            if receive_attachment:
                _receive_retained_attachment_assessment(item, validator, event, args)
            retained_errors: list[str] = []
            retained_profiles = validator.retained_preimage_profiles(event, item, retained_errors)
            if retained_errors:
                raise ValueError("; ".join(retained_errors))
            if receive_attachment and len(retained_profiles) != 1:
                raise ValueError("WI-RETAINED-PREIMAGE: receive exactly one attachment assessment")
            custody_requested = any(getattr(args, name, None) is not None for name in (
                "source_worktree", "expected_source_worktree_id", "expected_reviewed_sha256",
                "expected_ledger_sha256", "target_raw_line_sha256",
            ))
            if retained_profiles and custody_requested:
                raise ValueError("WI-RETAINED-PREIMAGE: retained stewardship cannot claim a linked review closer")
            if retained_profiles:
                _append_retained_preimage(item, validator, event, retained_profiles,
                    ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget,
                    material_sources_out=material_sources, verify_material_owner=verify_material_owner)
            elif custody_requested:
                if any(getattr(args, name, None) is None for name in (
                    "source_worktree", "expected_source_worktree_id", "expected_reviewed_sha256",
                    "expected_ledger_sha256", "target_raw_line_sha256",
                )):
                    raise ValueError("WI-LEDGER-CUSTODY-STALE-TARGET: all custody inputs are required")
                owned: dict[str, Path] = {}
                def abort_custody() -> None:
                    snapshot = owned.get("snapshot")
                    if snapshot is not None:
                        snapshot.unlink(missing_ok=True)
                        try:
                            snapshot.parent.rmdir()
                        except OSError:
                            pass
                _append_event_transaction(
                    item, validator,
                    lambda previous: _capture_review_custody(item, args, validator, previous, event, owned, ledger_resource_budget=ledger_resource_budget),
                    on_abort=abort_custody, ledger_resource_budget=ledger_resource_budget,
                    transition_resource_budget=transition_resource_budget,
                )
            else:
                if "reviewClosureProofs" in event:
                    factory = lambda rows: _review_settlement_event_factory(event, rows)
                else:
                    factory = lambda _previous: event
                _append_event_transaction(item, validator, factory,
                    ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget,
                    _replay_run_id=event["runId"] if "reviewClosureProofs" in event else None,
                    _factory_uses_parsed_events=observation or "reviewClosureProofs" in event,
                    _source_observation_run_id=event["runId"] if observation else None)
    except (ValueError, LedgerWriteLockError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        for note in getattr(exc, "__notes__", ()):
            print(f"FAIL: {note}", file=sys.stderr)
        return 1

    if observation:
        print(SOURCE_OBSERVATION_RECORDED_MARKER)
    else:
        print(f"{APPEND_SUCCESS_MARKER} ({item / 'agent-runs.jsonl'})")
    for fact in material_sources or ():
        print("MATERIAL_SOURCE " + json.dumps(fact, separators=(",", ":")))
    return 0



def launch_event_sha256(event: dict[str, Any], validator: Any | None = None) -> str:
    """Bind the complete admitted launch using the existing canonical encoding."""
    if validator is None:
        validator = load_validator()
    return hashlib.sha256(validator._canonical_projection_bytes(event)).hexdigest()


def _settlement_event(
    args: argparse.Namespace, launch: dict[str, Any], validator: Any
) -> dict[str, Any]:
    if args.status in {"planned", "running"}:
        raise ValueError(
            "WI-LEDGER-SETTLE-TARGET: terminal status must not be planned or running"
        )

    immutable = {
        "work_item_name": launch.get("workItem"),
        "role": launch.get("role"),
        "execution_role": launch.get("executionRole"),
        "assigned_role": launch.get("assignedRole"),
        "provider": launch.get("provider"),
        "model": launch.get("model"),
        "scope": launch.get("scope"),
        "prompt_file": launch.get("promptFile"),
        "effort": launch.get("effort"),
        "launch_flags_json": (
            json.dumps(launch["launchFlags"], separators=(",", ":"))
            if "launchFlags" in launch
            else None
        ),
    }
    if not isinstance(immutable["work_item_name"], str) or not isinstance(
        immutable["role"], str
    ) or not isinstance(immutable["execution_role"], str) or not isinstance(
        immutable["scope"], list
    ):
        raise ValueError(
            "WI-LEDGER-SETTLE-TARGET: launch lacks immutable event metadata"
        )

    values = {**vars(args), **immutable}
    if launch.get("actualExecutionPath") == "direct-external-sdk":
        validator.validate_sdk_execution(
            launch.get("sdkExecution"), provider=launch.get("provider"),
            model=launch.get("model"), effort=launch.get("effort"),
        )
        bound = {
            "actual_execution_path": launch["actualExecutionPath"],
            "artifact_identity": launch.get("artifactIdentity"),
            "external_dispatch_id": launch.get("externalDispatchId"),
            "external_evidence_run_id": launch.get("externalEvidenceRunId"),
            "effort_mapping_loss": launch.get("effortMappingLoss"),
            "terminal_class": "external-nonauthorizing",
            "authorizing": "false",
        }
        for name, expected in bound.items():
            supplied = getattr(args, name, None)
            if supplied is not None and supplied != expected:
                raise ValueError(f"WI-LEDGER-SETTLE-CONFLICT: SDK {name} differs from admitted launch")
        if args.run_id != launch.get("externalEvidenceRunId"):
            raise ValueError("WI-LEDGER-SETTLE-CONFLICT: SDK terminal differs from admitted evidence run")
        values.update(bound)
        values["sdk_execution_json"] = json.dumps(launch["sdkExecution"], separators=(",", ":"))
    terminal = argparse.Namespace(**values)
    terminal.event_kind = "terminal"
    terminal.closes = None
    return build_event(terminal, validator)


def _settle_launch_from_events(
    events: list[dict[str, Any]], args: argparse.Namespace, validator: Any
) -> dict[str, Any] | None:
    launches = [event for event in events if event.get("runId") == args.launch_run_id]
    if len(launches) != 1 or launches[0].get("eventKind") != "launch":
        raise ValueError(
            "WI-LEDGER-SETTLE-TARGET: launch must identify one V2 launch event"
        )
    expected_launch = getattr(args, "expected_launch_sha256", None)
    if expected_launch is None and launches[0].get("actualExecutionPath") == "direct-external-sdk":
        raise ValueError("WI-LEDGER-SETTLE-LAUNCH-DRIFT: SDK settlement requires expected launch SHA-256")
    if expected_launch is not None and (
        not isinstance(expected_launch, str)
        or re.fullmatch(r"[0-9a-f]{64}", expected_launch, re.ASCII) is None
        or expected_launch != launch_event_sha256(launches[0], validator)
    ):
        raise ValueError("WI-LEDGER-SETTLE-LAUNCH-DRIFT: admitted launch changed before settlement")
    event = _settlement_event(args, launches[0], validator)
    requested = [value for value in events if value.get("runId") == args.run_id]
    if len(requested) > 1:
        raise ValueError(
            "WI-LEDGER-SETTLE-TARGET: requested runId identifies multiple events"
        )
    if requested:
        if requested[0] == event:
            return None
        raise ValueError(
            "WI-LEDGER-SETTLE-CONFLICT: requested runId already has a different event"
        )
    return event


def command_settle_launch(args: argparse.Namespace, *, ledger_resource_budget=None,
                          transition_resource_budget=None, output_stream=None, on_terminal_candidate=None) -> int:
    item = active_work_item(args, "settle-launch")
    if item is None or not item.exists():
        print(f"FAIL: missing work item: {item}", file=sys.stderr)
        return 1
    validator = load_validator()
    try:
        appended = _append_event_transaction(
            item,
            validator,
            lambda events: _settle_launch_from_events(events, args, validator), ledger_resource_budget=ledger_resource_budget,
            transition_resource_budget=transition_resource_budget, _replay_run_id=args.run_id,
            _factory_uses_parsed_events=True, _on_terminal_candidate=on_terminal_candidate,
        )
    except (ValueError, LedgerWriteLockError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        for note in getattr(exc, "__notes__", ()):
            print(f"FAIL: {note}", file=sys.stderr)
        return 1
    if appended:
        print(f"{SETTLE_SUCCESS_MARKER} ({item / 'agent-runs.jsonl'})", file=output_stream)
    else:
        print(f"{SETTLE_ALREADY_MARKER} ({item / 'agent-runs.jsonl'})", file=output_stream)
    return 0


def command_recover_invalid_closure(args: argparse.Namespace, *, ledger_resource_budget=None, transition_resource_budget=None) -> int:
    item = active_work_item(args, "recover-invalid-closure")
    if item is None or not item.exists():
        print(f"FAIL: missing work item: {item}")
        return 1
    validator = load_validator()
    started_at = args.started_at or utc_timestamp()
    event = {
        "schemaVersion": 2,
        "runId": args.run_id,
        "workItem": item.name,
        "role": "lead",
        "executionRole": "main",
        "status": "completed",
        "gate": "none",
        "scope": ["ledger-recovery:closure-invalidation"],
        "eventKind": "closure-invalidation",
        "invalidatesRunId": args.target_run_id,
        "invalidatesEventSha256": args.target_event_sha256,
        "evidence": [parse_evidence(value) for value in args.evidence],
        "startedAt": started_at,
        "updatedAt": args.updated_at or started_at,
    }
    ledger_path = item / "agent-runs.jsonl"
    decoded, _ = _read_ledger(item, validator, ledger_resource_budget=ledger_resource_budget)
    if any(event.get("schemaVersion") == 3 for event in decoded):
        print("FAIL: legacy V1/V2 writer refuses a ledger containing schemaVersion 3")
        return 1

    def validate_candidate(candidate: Path, previous: bytes, candidate_bytes: bytes) -> list[str]:
        states, acquisition = [], []
        diagnostics = validator.validate_work_item(item, ledger_path=candidate, strict_revise=False,
            obligation_state_out=states, ledger_acquisition_complete_out=acquisition,
            ledger_resource_budget=ledger_resource_budget, transition_resource_budget=transition_resource_budget)
        result, _positions = _receive_append_operation(item, validator, states, acquisition, diagnostics,
                                                       previous, candidate_bytes, (event,))
        targets = [position for position, row in enumerate(result.context.rows)
                   if row.event.get("runId") == event["invalidatesRunId"]]
        if len(targets) != 1 or targets[0] in result[0]:
            raise ValueError("; ".join((*result.diagnostics,
                "WI-LEDGER-RECOVERY-EFFECT: selected invalidation was not accepted")))
        for observation in result.closure_diagnostics:
            print(f"OBSERVATION: {observation}")
        return []

    return _commit_recovery_append(
        item,
        event,
        validate_candidate,
        RECOVERY_SUCCESS_MARKER,
        args.inject_failure, ledger_resource_budget=ledger_resource_budget,
        transition_resource_budget=transition_resource_budget,
    )


def _commit_recovery_append(
    item: Path,
    event: dict[str, Any],
    validate_candidate: Callable[[Path, bytes, bytes], list[str] | tuple[str, ...]],
    success_marker: str,
    inject_failure: str | None,
    *,
    replay_detector: Callable[[bytes], bool] | None = None, ledger_resource_budget=None,
    transition_resource_budget=None,
) -> int:
    """Commit one validated recovery row through the existing atomic append path."""

    if not callable(validate_candidate):
        print("FAIL: ledger-recovery: selected semantic validator is required")
        return 1
    validator = load_validator()
    lifecycle = validator.load_lifecycle_owner()
    ledger_path = item / "agent-runs.jsonl"
    lock_path = item / "agent-runs.jsonl.lock"
    lock_fd = None
    for _attempt in range(50):
        try:
            lock_fd = _create_ledger_lock(lock_path)
            break
        except FileExistsError:
            time.sleep(0.1)
    if lock_fd is None:
        print(f"FAIL: ledger locked ({lock_path}); no automatic takeover")
        return 1
    candidate = ledger_path.with_suffix(".jsonl.tmp")
    try:
        lifecycle, original, previous = _capture_ledger_preimage(ledger_path, validator, ledger_resource_budget)
        complete_errors: list[str] = []
        validator.load_jsonl(ledger_path, complete_errors, source_bytes=previous,
                                   ledger_resource_budget=ledger_resource_budget)
        if any("WI-LEDGER-RESOURCE-" in error for error in complete_errors):
            raise ValueError("; ".join(complete_errors))
        if replay_detector is not None and replay_detector(previous):
            errors = validate_candidate(ledger_path, previous, previous)
            if not isinstance(errors, (list, tuple)) or any(not isinstance(error, str) for error in errors):
                raise ValueError("ledger-recovery: semantic validator must return a list or tuple of diagnostics")
            if errors:
                raise ValueError("; ".join(errors))
            print(f"{success_marker} ({ledger_path})")
            return 0
        line = (serialize_event(event) + "\n").encode("utf-8")
        prefix = b"" if not previous or previous.endswith(b"\n") else b"\n"
        expected = previous + prefix + line
        demand = validator.inspect_ledger_resource_demand(ledger_path, ledger_resource_budget,
            source_bytes=previous, known_row_bytes=(line,))
        ledger_resource_budget = validator.resolve_ledger_resource_budget(
            ledger_resource_budget.max_events if ledger_resource_budget is not None else None,
            ledger_resource_budget.max_ledger_bytes if ledger_resource_budget is not None else None, demand=demand)
        with lifecycle.qualified_ledger_publication(ledger_path, original) as publication:
            record = publication.create_qualified_candidate(candidate, expected)
            errors = validate_candidate(record.locator, previous, expected)
            if not isinstance(errors, (list, tuple)) or any(not isinstance(error, str) for error in errors):
                raise ValueError("ledger-recovery: semantic validator must return a list or tuple of diagnostics")
            if errors:
                for error in errors:
                    print(f"FAIL: {error}")
                print(f"RESULT: FAIL ({len(errors)} errors)")
                return 1
            if inject_failure == "pre-replace":
                print("FAIL: ledger-recovery:pre-replace-injected")
                return 1
            publication.place_qualified_candidate(record, original)
        if inject_failure == "post-replace-readback":
            print("FAIL: ledger-recovery:post-commit-readback-indeterminate")
            return 1
        try:
            actual = validator.read_ledger_bytes(ledger_path, ledger_resource_budget)
        except OSError:
            print("FAIL: ledger-recovery:post-commit-readback-indeterminate")
            return 1
        if (
            len(actual) != len(expected)
            or hashlib.sha256(actual).digest() != hashlib.sha256(expected).digest()
            or not actual.startswith(previous)
            or not actual.endswith(line)
        ):
            print("FAIL: ledger-recovery:post-commit-readback-indeterminate")
            return 1
    except (OSError, ValueError, lifecycle.LifecycleError) as exc:
        print(f"FAIL: ledger-recovery:store-error: {exc}")
        for note in getattr(exc, "__notes__", ()):
            print(f"FAIL: {note}")
        return 1
    finally:
        os.close(lock_fd)
        lock_path.unlink(missing_ok=True)
    print(f"{success_marker} ({ledger_path})")
    return 0


def command_dispose_invalid_current(args: argparse.Namespace, *, ledger_resource_budget=None, transition_resource_budget=None) -> int:
    item = active_work_item(args, "dispose-invalid-current")
    if item is None or not item.exists():
        print(f"FAIL: missing work item: {item}")
        return 1
    validator = load_validator()
    manifest_bytes = None
    if args.ledger_manifest is not None:
        try:
            manifest_bytes = args.ledger_manifest.read_bytes()
        except OSError as exc:
            print(f"FAIL: WI-LEDGER-COMPAT-SUFFIX-DISPOSITION-TARGET: {exc}")
            return 1
    decoded, _malformed = _read_ledger(item, validator, ledger_resource_budget=ledger_resource_budget)
    existing = [event for event in decoded if event.get("runId") == args.run_id]
    existing_disposition = existing[0] if len(existing) == 1 else None
    if (
        isinstance(existing_disposition, dict)
        and existing_disposition.get("invalidationMode")
        == "invalid-current-nonauthorizing"
        and args.started_at is None
        and args.updated_at is None
    ):
        started_at = existing_disposition.get("startedAt")
        updated_at = existing_disposition.get("updatedAt")
    else:
        started_at = args.started_at or utc_timestamp()
        updated_at = args.updated_at or started_at
    event = {
        "schemaVersion": 2,
        "runId": args.run_id,
        "workItem": item.name,
        "role": "lead",
        "executionRole": "main",
        "status": "completed",
        "gate": "none",
        "scope": ["ledger-recovery:invalid-current-nonauthorizing"],
        "eventKind": "closure-invalidation",
        "invalidationMode": "invalid-current-nonauthorizing",
        "invalidatesRawLineOrdinal": args.target_raw_line_ordinal,
        "invalidatesRunId": args.target_run_id,
        "invalidatesEventSha256": args.target_event_sha256,
        "authorizing": False,
        "evidence": [parse_evidence(value) for value in args.evidence],
        "startedAt": started_at,
        "updatedAt": updated_at,
    }

    def validate_candidate(_candidate: Path, _previous: bytes, expected: bytes) -> tuple[str, ...]:
        return validator.validate_invalid_current_disposition_candidate(
            item,
            expected,
            event,
            ledger_manifest_bytes=manifest_bytes,
            expected_ledger_sha256=args.expected_ledger_sha256, ledger_resource_budget=ledger_resource_budget,
            transition_resource_budget=transition_resource_budget,
        )

    def is_replay(previous: bytes) -> bool:
        replay_errors: list[str] = []
        current = validator.load_jsonl(
            item / "agent-runs.jsonl", replay_errors, None, previous, ledger_resource_budget=ledger_resource_budget
        )
        return not replay_errors and any(candidate == event for candidate in current)

    return _commit_recovery_append(
        item,
        event,
        validate_candidate,
        INVALID_CURRENT_DISPOSITION_SUCCESS_MARKER,
        args.inject_failure,
        replay_detector=is_replay, ledger_resource_budget=ledger_resource_budget,
        transition_resource_budget=transition_resource_budget,
    )


def _fmt_counts(counts: dict[str, int]) -> str:
    return ", ".join(f"{key}={value}" for key, value in sorted(counts.items())) or "(none)"


def command_rollup(args: argparse.Namespace, *, ledger_resource_budget=None, transition_resource_budget=None,
                   validator=None) -> int:
    """Aggregate agent-runs.jsonl events for one work-item (--work-item) or across
    all active items (--root). Read-only summary; never mutates a ledger."""
    if args.work_item is not None:
        items = [args.work_item.resolve()]
    else:
        active_dir = (args.root.resolve() / args.active_dir).resolve()
        items = _iter_active_items(active_dir)

    total = 0
    malformed_total = 0
    by_role: dict[str, int] = {}
    by_execution_role: dict[str, int] = {}
    by_gate: dict[str, int] = {}
    by_status: dict[str, int] = {}
    with_evidence = 0
    per_item: list[tuple[str, int]] = []

    validator = validator or load_validator()
    for item in items:
        # Count and validate the same bounded image. Recheck the original
        # identity and bytes before reporting even a partial observation.
        owner, snapshot, data = _capture_ledger_preimage(
            item / "agent-runs.jsonl", validator, ledger_resource_budget)
        if snapshot is None:
            per_item.append((item.name, 0))
            continue
        events, malformed = _read_ledger(item, validator, source_bytes=data,
                                         ledger_resource_budget=ledger_resource_budget)
        if events and not malformed:
            validation_errors = validator.validate_work_item(
                item, strict_revise=False, selected_ledger_bytes=data,
                ledger_resource_budget=ledger_resource_budget,
                transition_resource_budget=transition_resource_budget,
            )
            if validation_errors:
                raise ValueError("; ".join(validation_errors))
        try:
            owner._verify_captured_file(snapshot, "WI-LEDGER-RESOURCE-DRIFT")
        except owner.LifecycleError as exc:
            raise ValueError(f"{exc.failure_id}: {exc}") from exc
        malformed_total += malformed
        item_runs = 0
        for event in events:
            if _is_source_observation(event, item):
                continue
            item_runs += 1
            total += 1
            for field, bucket in (
                ("role", by_role),
                ("executionRole", by_execution_role),
                ("gate", by_gate),
                ("status", by_status),
            ):
                key = str(event.get(field, "<none>"))
                if field == "executionRole":
                    # legacy read-mapping (lead -> main): ONE owner must roll up
                    # into ONE audit bucket even across pre-rename ledger lines
                    key = LEGACY_EXECUTION_ROLES.get(key, key)
                bucket[key] = bucket.get(key, 0) + 1
            evidence = event.get("evidence")
            if isinstance(evidence, list) and evidence:
                with_evidence += 1
        per_item.append((item.name, item_runs))

    if args.json:
        print(json.dumps(
            {
                "items": len(items),
                "totalRuns": total,
                "byRole": by_role,
                "byExecutionRole": by_execution_role,
                "byGate": by_gate,
                "byStatus": by_status,
                "evidenceCoverage": {"withEvidence": with_evidence, "total": total},
                "malformedLines": malformed_total,
                "perItem": dict(per_item),
            },
            indent=2,
        ))
        return 0

    scope = items[0].name if (args.work_item is not None and items) else f"{len(items)} active items"
    print(f"=== agent-run ledger rollup ({scope}) ===")
    print(f"total runs: {total}")
    print(f"by role: {_fmt_counts(by_role)}")
    print(f"by execution-role: {_fmt_counts(by_execution_role)}")
    print(f"by gate: {_fmt_counts(by_gate)}")
    print(f"by status: {_fmt_counts(by_status)}")
    print(f"evidence coverage: {with_evidence}/{total}")
    print(f"malformed lines: {malformed_total}")
    if args.work_item is None and per_item:
        print("per-item runs: " + ", ".join(f"{name}={count}" for name, count in per_item))
    return 0


def _overview_item(item: Path, root: Path, validator: Any, *, ledger_resource_budget=None,
                   transition_resource_budget=None) -> dict[str, Any]:
    """Project one observed journal image, never infer live execution state."""
    source = item / "agent-runs.jsonl"
    row = {"workItem": item.name, "source": source.relative_to(root).as_posix(),
           "observedAt": None, "state": "incomplete", "cause": None,
           "totalRuns": None, "withEvidence": None, "evidenceLinks": []}
    lifecycle = validator.load_lifecycle_owner()

    def result(state, cause=None, **values):
        return {**row, "state": state, "cause": cause, "observedAt": utc_timestamp(), **values}

    try:
        item_info = item.lstat()
        if (not stat.S_ISDIR(item_info.st_mode) or _noncanonical_is_reparse(item_info)
                or item.resolve() != item):
            return result("incomplete", "unqualified-item-directory")
    except FileNotFoundError:
        return result("missing", "item-missing")
    except OSError:
        return result("incomplete", "source-read-failed")
    try:
        before = source.lstat()
    except FileNotFoundError:
        return result("missing", "journal-missing")
    except OSError:
        return result("incomplete", "source-read-failed")
    if not stat.S_ISREG(before.st_mode) or _noncanonical_is_reparse(before):
        return result("incomplete", "unqualified-journal-file")

    try:
        owner, snapshot, raw = _capture_ledger_preimage(source, validator, ledger_resource_budget)
    except (OSError, ValueError, lifecycle.LifecycleError):
        try:
            if (lifecycle._lifecycle_file_snapshot_key(before)
                    != lifecycle._lifecycle_file_snapshot_key(source.lstat())):
                return result("stale", "source-changed")
        except FileNotFoundError:
            return result("stale", "source-changed")
        except OSError:
            pass
        return result("incomplete", "source-read-failed")
    if (snapshot is None or snapshot.identity != lifecycle._lifecycle_file_identity(before)
            or snapshot.length != before.st_size):
        return result("stale", "source-changed")

    failure = None
    try:
        observed_at = utc_timestamp()
        errors: list[str] = []
        events = (validator.load_jsonl(source, errors, source_bytes=raw,
                                       ledger_resource_budget=ledger_resource_budget)
                  if raw.strip() else [])
        validation_errors = (validator.validate_work_item(
            item, strict_revise=False, selected_ledger_bytes=raw,
            ledger_resource_budget=ledger_resource_budget,
            transition_resource_budget=transition_resource_budget,
        ) if events and not errors else [])
        # Expose only actual artifact pointers through the existing confined
        # resolver. Evidence refs may be arbitrary commands, notes or secrets.
        selected = [event for event in events if not _is_source_observation(event, item)]
        links = set()
        if not errors and not validation_errors:
            for event in selected:
                if "artifact" not in event:
                    continue
                path = validator.resolve_work_item_path(item, event["artifact"], "artifact",
                                                        event.get("runId"), errors)
                if path is not None and root in path.parents and path.is_file():
                    links.add(path.relative_to(root).as_posix())
    except (OSError, ValueError, lifecycle.LifecycleError):
        failure = "source-read-failed"
    # Count and validate the same snapshot, then use its owner to recheck the
    # actual identity and bytes. Metadata equality alone misses some changes.
    try:
        owner._verify_captured_file(snapshot, "WI-LEDGER-RESOURCE-DRIFT")
    except owner.LifecycleError as exc:
        predicate = dict(exc.detail.fields).get("predicate") if exc.detail else None
        if (isinstance(exc.__cause__, OSError) and not isinstance(exc.__cause__, FileNotFoundError)
                and predicate in (None, "file-observation-unavailable", "parent-observation-unavailable")):
            return result("incomplete", "source-read-failed")
        return result("stale", "source-changed")
    if failure:
        return result("incomplete", failure)
    if errors or validation_errors:
        return result("incomplete", "journal-not-fully-validated")
    return result("complete" if events else "empty", observedAt=observed_at,
                  totalRuns=len(selected), withEvidence=sum(
                      bool(event.get("evidence")) for event in selected),
                  evidenceLinks=sorted(links))


def command_overview(args: argparse.Namespace, *, ledger_resource_budget=None,
                     transition_resource_budget=None, validator=None) -> int:
    """Versioned, read-only summary for the selected project or current item."""
    root = args.root.resolve()
    active = root / "work-items" / "active"
    item = Path(os.path.abspath(args.work_item)) if args.work_item is not None else None
    if item is not None:
        if item.parent.resolve() != active:
            raise ValueError("overview work item must belong to the selected project's active directory")
        item = active / item.name
    # A selected scope must itself be representable in the response.
    try:
        str(item if item is not None else root).encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("overview scope cannot be represented in UTF-8") from exc
    scope = {"host": socket.gethostname(), "root": str(root),
             "activeDir": "work-items/active", "workItem": item.name if item is not None else None}
    observed_at = utc_timestamp()
    rows = []
    state, cause = "incomplete", None
    item_count = None
    active_observed = False
    try:
        active_info = active.lstat()
        active_observed = True
        if (not stat.S_ISDIR(active_info.st_mode) or _noncanonical_is_reparse(active_info)
                or active.resolve() != active):
            cause = "unqualified-active-directory"
        else:
            validator = validator or load_validator()
            lifecycle = validator.load_lifecycle_owner()
            enumeration_issue = None
            if item is not None:
                candidates = [item]
            else:
                candidates = []
                try:
                    for path in active.iterdir():
                        try:
                            mode = path.lstat().st_mode
                            if not (stat.S_ISDIR(mode) or stat.S_ISLNK(mode)):
                                continue
                            # A surrogate in a filesystem name cannot be decoded
                            # by Unicode consumers even if JSON escapes it.
                            path.name.encode("utf-8")
                        except FileNotFoundError:
                            enumeration_issue = ("stale", "active-directory-changed")
                            continue
                        except (OSError, UnicodeEncodeError):
                            enumeration_issue = enumeration_issue or ("incomplete", "source-read-failed")
                            continue
                        candidates.append(path)
                except FileNotFoundError:
                    enumeration_issue = ("stale", "active-directory-changed")
                except OSError:
                    enumeration_issue = enumeration_issue or ("incomplete", "source-read-failed")
                candidates.sort()
            rows = [_overview_item(candidate, root, validator,
                                   ledger_resource_budget=ledger_resource_budget,
                                   transition_resource_budget=transition_resource_budget)
                    for candidate in candidates]
            item_count = len(rows)
            states = {row["state"] for row in rows}
            try:
                active_changed = (lifecycle._lifecycle_file_snapshot_key(active_info)
                                  != lifecycle._lifecycle_file_snapshot_key(active.lstat()))
            except OSError:
                # A definite observed disappearance is not reduced to an unknown
                # state just because the final directory snapshot is unavailable.
                if enumeration_issue != ("stale", "active-directory-changed"):
                    raise
                active_changed = True
            if active_changed:
                state, cause, item_count = "stale", "active-directory-changed", None
            elif enumeration_issue is not None:
                # Keep individually validated observations; an unobserved entry
                # is not an item or a zero-count claim for the entire collection.
                state, cause = enumeration_issue
                item_count = None
            elif item is not None and states == {"missing"}:
                state, cause = "missing", rows[0]["cause"]
                if cause == "item-missing":
                    item_count = 0
            elif states & {"missing", "incomplete"}:
                state, cause = "incomplete", "one-or-more-items-unavailable"
            elif "stale" in states:
                state, cause = "stale", "one-or-more-items-changed"
            else:
                state = "complete" if "complete" in states else "empty"
    except FileNotFoundError:
        state, cause = (("stale", "active-directory-changed") if active_observed
                        else ("missing", "active-directory-missing"))
        item_count = None
    except OSError:
        cause, item_count = "source-read-failed", None
    complete = state in {"complete", "empty"}
    print(json.dumps({"schemaVersion": 1, "scope": scope, "source": "agent-runs.jsonl",
                      "observedAt": observed_at, "state": state, "cause": cause,
                      "itemCount": item_count, "totalRuns": sum(row["totalRuns"] for row in rows) if complete else None,
                      "withEvidence": sum(row["withEvidence"] for row in rows) if complete else None,
                      "items": rows}, indent=2))
    return 0


def command_describe_retained_copy(args, *, ledger_resource_budget=None, transition_resource_budget=None):
    """Rebuild one producer receipt from durable, current custody; never called by close."""
    item = active_work_item(args, "describe-retained-copy")
    if item is None:
        return 1
    raw_sha = args.raw_line_sha256
    if not isinstance(raw_sha, str) or re.fullmatch(r"[0-9a-f]{64}", raw_sha) is None:
        raise ValueError("expected the exact lowercase raw ledger line SHA-256")
    validator = load_validator()
    ledger = item / "agent-runs.jsonl"
    owner, carrier, raw = _capture_ledger_preimage(ledger, validator, ledger_resource_budget)
    if carrier is None:
        raise ValueError("material source unresolved: no producer ledger")
    demand = validator.inspect_ledger_resource_demand(ledger, ledger_resource_budget, source_bytes=raw)
    budget = validator.resolve_ledger_resource_budget(
        ledger_resource_budget.max_events if ledger_resource_budget is not None else None,
        ledger_resource_budget.max_ledger_bytes if ledger_resource_budget is not None else None, demand=demand)
    errors, metadata = [], []
    events = validator.load_jsonl(ledger, errors, metadata, raw, ledger_resource_budget=budget)
    if errors or len(events) != len(metadata):
        raise ValueError("material source unresolved: producer ledger not fully readable")
    match = [(event, meta) for event, meta in zip(events, metadata) if meta["sha256"] == raw_sha]
    if len(match) != 1:
        raise ValueError("material source unresolved: missing or ambiguous physical record")
    event, meta = match[0]
    profiles = validator.retained_preimage_profiles(event, item, errors)
    if (event.get("workItem") != item.name or errors or len(profiles) != 1
            or profiles[0][1]["purpose"] not in ("retained-work-attachment", validator._RETAINED_GROUP)):
        raise ValueError("material source unresolved: not a qualified retained attachment receipt")
    digest = profiles[0][1]["provenance"]["sha256"]
    fact = _retained_copy_fact(item, event, digest, raw_sha)
    # Selected physical association and its immutable copy only. Never supply candidate
    # blobs or inspect the mutable original report, reviewed scope, or another owner.
    locators, failures = validator.resolve_historical_pass_custody(
        item, raw, events, metadata, selected_association=fact["association"], ledger_resource_budget=budget,
        native_snapshot_max_bytes=RETAINED_STEWARDSHIP_REPORT_MAX_BYTES)
    identity = (meta["line"], raw_sha, event["runId"], event["artifact"])
    if failures or locators.get(identity) != fact["source"]:
        raise ValueError("material source unresolved: durable custody absent, incomplete, or changed")
    owner._verify_captured_file(carrier, "WI-LEDGER-RESOURCE-DRIFT")
    print("MATERIAL_SOURCE " + json.dumps(fact, separators=(",", ":")))
    return 0


def command_inventory_retained_attachments(args, *, ledger_resource_budget=None, transition_resource_budget=None):
    """Print an observation only; no journal reads, registrations or lifecycle effects."""
    if args.work_item is None:
        raise ValueError("inventory-retained-attachments requires --work-item")
    lifecycle = load_validator().load_lifecycle_owner()
    result = lifecycle.retained_attachment_inventory(
        args.work_item, args.directory, max_entries=args.max_entries, max_bytes=args.max_bytes)
    print(json.dumps(result, separators=(",", ":")))
    return 0 if result["complete"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Initialize, append, observe, and roll up Orchestrarium agent-run ledger events.")
    parser.add_argument(
        "--work-item",
        type=Path,
        help="Path to one work-items/active/<item> directory. Required for init, append, and observe-source; optional for rollup (omit to roll up all active items via --root).",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    describe_copy = subparsers.add_parser("describe-retained-copy",
        help="Recover one historical-copy producer receipt without reacquiring the original inputs.")
    describe_copy.add_argument("--raw-line-sha256", required=True, help="Digest of the exact physical producer row.")
    describe_copy.set_defaults(func=command_describe_retained_copy)

    inventory = subparsers.add_parser("inventory-retained-attachments",
        help="Observe exact owner-relative files; do not assess, register or authorize them.")
    inventory.add_argument("--directory", required=True, help="One ordinary owner-relative directory, recursively.")
    inventory.add_argument("--max-entries", type=int, help="Optional ceiling on enumerated file and directory members.")
    inventory.add_argument("--max-bytes", type=int, help="Optional ceiling on total file bytes read for identity.")
    inventory.set_defaults(func=command_inventory_retained_attachments)

    init = subparsers.add_parser("init", help="Create missing status sections and an empty agent-runs.jsonl")
    init.add_argument("--primary-task", default="Unspecified.", help="Primary task text for a new or migrated status.md")
    init.add_argument("--stage", default="Unspecified.", help="Current stage text for a new or migrated status.md")
    init.set_defaults(func=command_init)

    append = subparsers.add_parser("append", help="Append one validated event to agent-runs.jsonl")
    append.add_argument("--run-id", help="Stable unique run identifier. Defaults to timestamp plus role.")
    append.add_argument("--work-item-name", help="Ledger workItem value. Defaults to the work-item directory name.")
    append.add_argument("--role", required=True, help="Actual role that produced the event.")
    append.add_argument("--execution-role", required=True, help="Execution role accepted by validate-work-item-state.py.")
    append.add_argument("--assigned-role", help="Assigned or replaced internal role, when applicable.")
    append.add_argument("--reviewed-role", choices=["lead"], help="Lead/main role reviewed by a truthful QA/internal PASS closer.")
    append.add_argument("--source-worktree", type=Path, help="Linked source worktree root for review artifact custody.")
    append.add_argument("--expected-source-worktree-id", help="Reviewer-frozen linked worktree administration identity.")
    append.add_argument("--expected-reviewed-sha256", help="Reviewer-approved artifact SHA-256, fixed before source capture.")
    append.add_argument("--expected-ledger-sha256", help="Expected complete parent ledger SHA-256 for custody append.")
    append.add_argument("--target-raw-line-sha256", help="Expected physical target JSONL line SHA-256, excluding terminator.")
    append.add_argument("--provider", help="Requested or resolved external provider, when applicable.")
    append.add_argument("--model", help="Model or profile used, when known.")
    append.add_argument("--status", required=True, help="Agent run status.")
    append.add_argument("--gate", required=True, help="Gate verdict.")
    append.add_argument("--scope", action="append", required=True, help="Scoped file, artifact, or responsibility. Repeatable.")
    append.add_argument("--prompt-file", help="Prompt file path, when a provider-backed launch used one.")
    append.add_argument("--artifact", help="Artifact path relative to the work item.")
    append.add_argument("--evidence", action="append", help="Evidence in KIND:REF form. Repeatable.")
    evidence_json_help = "Evidence as a JSON object. Repeatable. Each - consumes one newline-terminated UTF-8 object on redirected stdin."
    append.add_argument("--evidence-json", action="append", help=evidence_json_help)
    append.add_argument(
        "--retained-work-attachment-assessment", action="store_true",
        help="Receive an actual standalone stewardship assessment using the exact --artifact, "
             "--artifact-revision, --scope, --run-id, --started-at and --updated-at. "
             "Derives retained evidence; it does not accept the review or waive custody verification.",
    )
    append.add_argument("--material-source-receipt", action="store_true",
        help="After a retained assessment commit, print the role of the precise immutable copy written; "
             "never declares the original report, its inputs, or an entire work item.")
    append.add_argument(
        "--scratch-evidence-json",
        action="append",
        help="Terminal scratch-evidence ownership entry as a JSON object. Repeatable.",
    )
    append.add_argument("--started-at", help="ISO-like start timestamp. Defaults to current UTC.")
    append.add_argument("--updated-at", help="ISO-like update timestamp. Defaults to started-at.")
    append.add_argument("--notes", help="Short operational note.")
    # v2 closure/lifecycle fields (decision 2026-07-16-review-verdict-closure, minimal slice)
    append.add_argument("--event-kind", choices=["launch", "terminal", "standalone"], help="v2 lifecycle discriminator.")
    append.add_argument("--launch-run-id", help="On a terminal event: the runId of the launch it settles.")
    append.add_argument(
        "--closes",
        action="append",
        help=(
            "runId of an earlier REVISE this PASS/WAIVED:user/"
            "WAIVED:security-reviewer event discharges. Repeatable."
        ),
    )
    append.add_argument("--artifact-revision", help="Revision of the reviewed artifact; SDK terminals bind the received output bytes with SHA-256.")
    append.add_argument("--artifact-size-bytes", type=int, help="Exact received SDK artifact byte count, used as its bounded read size.")
    append.add_argument("--terminal-receipt-sha256", help="Exact committed external CLI terminal receipt digest.")
    append.add_argument("--terminal-receipt-size-bytes", type=int, help="Exact committed external CLI terminal receipt byte count.")
    append.add_argument("--lane", help="Review angle label (e.g. architecture-adversarial).")
    append.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max", "unsupported"], help="Typed declared reasoning-effort tier, or unsupported when an external provider exposes no native effort control.")
    append.add_argument("--finding-class", choices=["publication-safety", "security", "correctness", "performance", "other"], help="REVISE finding classification (publication-safety/security are non-user-waivable).")
    append.add_argument("--terminal-class", choices=["external-nonauthorizing", "internal-authorizing"], help="Typed durable terminal authority class.")
    append.add_argument("--authorizing", choices=["true", "false"], help="Whether this terminal may authorize lifecycle closure.")
    append.add_argument("--actual-execution-path", choices=["direct-external-cli", "direct-external-sdk", "internal"], help="Actual terminal execution path.")
    append.add_argument("--artifact-identity", help="Frozen identity of the reviewed artifact.")
    append.add_argument("--external-dispatch-id", help="Frozen external dispatch identity.")
    append.add_argument("--external-evidence-run-id", help="External evidence run consumed by an internal closer.")
    append.add_argument("--effort-mapping-loss", help="Frozen external provider effort-mapping disposition.")
    append.add_argument("--launch-flags-json", help="Exact resolved provider argv flags as a JSON array of strings.")
    append.add_argument("--sdk-execution-json", help="Exact versioned SDK configuration; never CLI argv or execution permission.")
    append.add_argument("--closer-run-id", help="Distinct internal closer run identity.")
    append.add_argument("--target-tuple-json", help="Exact external target tuple as a JSON object.")
    append.add_argument("--review-closure-proof-json", action="append",
                        help="One exact anchored native review settlement proof; repeat per target.")
    append.set_defaults(func=command_append)

    observation = subparsers.add_parser(
        "observe-source", help="Record a receipt digest as an observation, never as role acceptance")
    observation.add_argument("--source", required=True, help="Opaque source label (for example, copilot-cli).")
    observation.add_argument("--receipt-sha256", required=True, help="SHA-256 of an already retained receipt.")
    observation.add_argument("--scope", action="append", required=True, help="Public work-item scope label; repeatable.")
    observation.set_defaults(func=command_append)

    settle = subparsers.add_parser(
        "settle-launch",
        help="Append one terminal event derived from a unique open V2 launch.",
    )
    settle.add_argument("--launch-run-id", required=True)
    settle.add_argument("--expected-launch-sha256", help="Exact admitted launch digest checked while the existing ledger lock is held; required for SDK settlement.")
    settle.add_argument("--run-id", required=True)
    settle.add_argument("--status", required=True)
    settle.add_argument("--gate", required=True)
    settle.add_argument("--artifact")
    settle.add_argument("--artifact-revision", help="SHA-256 of the exact received SDK artifact bytes.")
    settle.add_argument("--artifact-size-bytes", type=int, help="Exact received SDK artifact byte count, used as its bounded read size.")
    settle.add_argument("--terminal-receipt-sha256", help="Exact committed external CLI terminal receipt digest.")
    settle.add_argument("--terminal-receipt-size-bytes", type=int, help="Exact committed external CLI terminal receipt byte count.")
    settle.add_argument("--evidence", action="append")
    settle.add_argument("--evidence-json", action="append", help=evidence_json_help)
    settle.add_argument("--scratch-evidence-json", action="append")
    settle.add_argument("--started-at", required=True)
    settle.add_argument("--updated-at", required=True)
    settle.add_argument("--notes")
    settle.add_argument(
        "--terminal-class",
        choices=["external-nonauthorizing", "internal-authorizing"],
    )
    settle.add_argument("--authorizing", choices=["true", "false"])
    settle.add_argument(
        "--actual-execution-path", choices=["direct-external-cli", "direct-external-sdk", "internal"]
    )
    settle.add_argument("--artifact-identity")
    settle.add_argument("--external-dispatch-id")
    settle.add_argument("--external-evidence-run-id")
    settle.add_argument("--effort-mapping-loss")
    settle.add_argument("--closer-run-id")
    settle.add_argument("--target-tuple-json")
    settle.set_defaults(func=command_settle_launch)

    recovery = subparsers.add_parser("recover-invalid-closure", help="Append one digest-bound V2 closure invalidation")
    recovery.add_argument("--run-id", required=True)
    recovery.add_argument("--target-run-id", required=True)
    recovery.add_argument("--target-event-sha256", required=True)
    recovery.add_argument("--evidence", action="append", required=True)
    recovery.add_argument("--started-at")
    recovery.add_argument("--updated-at")
    recovery.add_argument("--inject-failure", choices=["pre-replace", "post-replace-readback"], help=argparse.SUPPRESS)
    recovery.set_defaults(func=command_recover_invalid_closure)

    disposition = subparsers.add_parser(
        "dispose-invalid-current",
        help="Append one exact nonauthorizing invalid-current suffix disposition",
    )
    disposition.add_argument("--run-id", required=True)
    disposition.add_argument("--target-run-id", required=True)
    disposition.add_argument("--target-raw-line-ordinal", type=int, required=True)
    disposition.add_argument("--target-event-sha256", required=True)
    disposition_binding = disposition.add_mutually_exclusive_group(required=True)
    disposition_binding.add_argument("--ledger-manifest", type=Path)
    disposition_binding.add_argument("--expected-ledger-sha256")
    disposition.add_argument("--evidence", action="append", required=True)
    disposition.add_argument("--started-at")
    disposition.add_argument("--updated-at")
    disposition.add_argument(
        "--inject-failure",
        choices=["pre-replace", "post-replace-readback"],
        help=argparse.SUPPRESS,
    )
    disposition.set_defaults(func=command_dispose_invalid_current)

    noncanonical = subparsers.add_parser(
        "recover-noncanonical-history",
        help="Seal one exact noncanonical ledger as inert history and start a canonical ledger",
    )
    noncanonical.add_argument("--expected-ledger-sha256", required=True)
    noncanonical.add_argument("--operation-id", required=True)
    noncanonical.add_argument("--recorded-at", required=True)
    action = noncanonical.add_mutually_exclusive_group()
    action.add_argument("--apply-admitted", action="store_true")
    action.add_argument("--rollback-admitted", action="store_true")
    noncanonical.add_argument(
        "--inject-failure",
        choices=[
            "post-history-publish",
            "pre-ledger-replace",
            "post-ledger-replace-readback",
        ],
        help=argparse.SUPPRESS,
    )
    noncanonical.set_defaults(func=command_recover_noncanonical_history)

    rollup = subparsers.add_parser("rollup", help="Aggregate ledger events (one work-item via --work-item, or all active via --root)")
    rollup.add_argument("--root", type=Path, default=Path("."), help="Repository root for an all-active rollup (when --work-item is omitted).")
    rollup.add_argument("--active-dir", default="work-items/active", help="Active dir relative to --root. Defaults to work-items/active.")
    rollup.add_argument("--json", action="store_true", help="Emit the rollup as JSON instead of a human-readable summary.")
    rollup.set_defaults(func=command_rollup)

    overview = subparsers.add_parser("overview", help="Read the scoped task/event overview as versioned JSON")
    overview.add_argument("--root", type=Path, required=True, help="Selected project repository root.")
    overview.set_defaults(func=command_overview)
    resource_owner = load_validator()
    resource_owner.add_ledger_resource_arguments(parser)
    lifecycle = resource_owner.load_lifecycle_owner()
    lifecycle.add_transition_resource_arguments(parser)
    for command_parser in subparsers.choices.values():
        resource_owner.add_ledger_resource_arguments(command_parser, suppress_defaults=True)
        lifecycle.add_transition_resource_arguments(command_parser, suppress_defaults=True)
    return parser


def main(argv: list[str], *, settlement_output=None, on_terminal_candidate=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    validator = load_validator()
    lifecycle = validator.load_lifecycle_owner()
    try:
        ledger_resource_budget = (None if args.ledger_max_events is None and args.ledger_max_bytes is None
            else validator.resolve_ledger_resource_budget(args.ledger_max_events, args.ledger_max_bytes))
        transition_resource_budget = lifecycle._transition_cli_budget(args)
        transition_output_ceiling = lifecycle._transition_cli_budget(args, output=True)
    except (ValueError, lifecycle.LifecycleError) as exc:
        parser.error(str(exc))
    try:
        if args.command == "init":
            return args.func(args, validator=validator)
        if "-" in (getattr(args, "evidence_json", None) or ()):
            args._cli_evidence = _read_cli_evidence(args, validator, ledger_resource_budget)
        transition_inputs = None
        if args.transition_read_admission is not None or transition_resource_budget is not None:
            root = validator.repo_root_for(args.work_item) if args.work_item is not None else args.root
            if root is None:
                raise ValueError("transition admission requires a repository-bound work item")
            transition_inputs = lifecycle.select_transition_resource_inputs(root, input_role="repository-root",
                read_admission=args.transition_read_admission, acquisition_ceiling=transition_resource_budget,
                output_ceiling=transition_output_ceiling)
            transition_resource_budget = transition_inputs.acquisition
        output_options = ({"output_stream": settlement_output, "on_terminal_candidate": on_terminal_candidate}
                          if args.command == "settle-launch" else {})
        if args.command in ("rollup", "overview"):
            output_options["validator"] = validator
        result = args.func(args, ledger_resource_budget=ledger_resource_budget,
            transition_resource_budget=transition_resource_budget, **output_options)
        if transition_inputs is not None:
            transition_inputs.verify()
        return result
    except (ValueError, LedgerNoncanonicalRecoveryError, lifecycle.LifecycleError) as exc:
        code = f"{exc.failure_id}: " if args.command == "init" and isinstance(exc, lifecycle.LifecycleError) else ""
        print(f"FAIL: {code}{exc}", file=sys.stderr)
        for note in getattr(exc, "__notes__", ()):
            print(f"FAIL: {note}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

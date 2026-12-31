#!/usr/bin/env python3
"""Transactional state owner for governed Orchestrarium review loops.

New formal loops use schema V2 and cannot expose launch receipts until a
frozen artifact and the complete round admission have been atomically written,
read back, and validated.  Legacy V1 records remain readable by the repository
validator but are never mutated implicitly.  Delta-round fields extend V2; older owners intentionally reject them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable


REVIEW_LOOP_ROUND_CAP = 3
RETRY_EDGE_CAP = 3
JSON_NESTING_LIMIT = 128
LANES = ("surgical", "deep", "scout")
VERDICT_LANES = ("surgical", "deep")
FAILURE_KINDS = ("error", "died", "limit")
OUTCOMES = ("converged", "drift", "deadlock")
RECEIPT_EVENT = "ORCHESTRARIUM_REVIEW_LOOP_STATE_V2"
PORTABLE_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
SNAPSHOT_REVISION = re.compile(r"^sha256:[0-9a-f]{64}$")
GIT_REVISION = re.compile(r"^git:[0-9a-f]{40,64}$")

TOP_FIELDS = {
    "schema_version", "loop_id", "objective", "scope", "runtime_root",
    "status", "operations", "rounds",
}
ROUND_REQUIRED_FIELDS = {
    "round", "phase", "diff", "artifact", "surgical", "deep", "scout",
    "lane_failures", "evidence",
}
ROUND_FIELDS = ROUND_REQUIRED_FIELDS | {"coverage", "scout_reconciliation_amendment", "verdict_closures"}
ARTIFACT_FIELDS = {"kind", "revision", "snapshot", "source"}
ATTEMPT_BASE_FIELDS = {"attempt_id", "artifact_revision", "state"}
VERDICT_RESULT_FIELDS = {
    "verdict", "blockers", "rationale", "root_proven", "scope_unchanged",
    "verification_adequate",
}
SCOUT_RESULT_FIELDS = {"findings", "reconciliation"}
COVERAGE_FIELDS = {"mode", "affected_lanes", "source_round", "source_revision"}
RETAINED_FIELDS = {"state", "applies_to_revision", "retained_from"}
RETAINED_FROM_FIELDS = {"round", "artifact_revision"}
FAILURE_FIELDS = {
    "lane", "attempt_id", "artifact_revision", "failure", "redispatched_as",
}
OPERATION_FIELDS = {"id", "fingerprint", "receipt"}
SCOUT_METADATA_FIELDS = {"version", "scout_result_sha256", "expected_head", "links", "evidence"}
SCOUT_AMENDMENT_FIELDS = {
    "version", "attempt_id", "scout_result_sha256", "previous_operation_id",
    "links", "evidence", "execution_path", "source",
}
MANUAL_RECEIPT_EVENT = "ORCHESTRARIUM_REVIEW_LOOP_STATE_V2_OWNER_EQUIVALENT_MANUAL"


class StateError(RuntimeError):
    def __init__(self, failure_id: str, detail: str = "") -> None:
        super().__init__(detail)
        self.failure_id = failure_id
        self.detail = detail

    def __str__(self) -> str:
        return f"{self.failure_id}: {self.detail}" if self.detail else self.failure_id


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_yaml(text: str) -> tuple[Any | None, str | None]:
    try:
        import yaml  # type: ignore
    except Exception:
        return None, "ledger looks like YAML but PyYAML is not importable"
    try:
        return yaml.safe_load(text), None
    except Exception as exc:
        return None, f"YAML parse error: {exc}"


def _decode_bounded_json(text: str) -> tuple[Any | None, str | None]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"JSON parse error: {exc}"
    except RecursionError:
        return None, "JSON nesting exceeds the supported limit"
    pending: list[tuple[Any, int]] = [(data, 0)]
    while pending:
        value, depth = pending.pop()
        if depth > JSON_NESTING_LIMIT:
            return None, "JSON nesting exceeds the supported limit"
        if isinstance(value, dict):
            pending.extend((child, depth + 1) for child in value.values())
        elif isinstance(value, list):
            pending.extend((child, depth + 1) for child in value)
    return data, None


def load_ledger(path: str | Path) -> tuple[Any | None, str | None]:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        return None, f"cannot read ledger: {exc}"
    suffix = Path(path).suffix.casefold()
    if suffix == ".json":
        return _decode_bounded_json(text)
    if suffix in {".yaml", ".yml"}:
        return _load_yaml(text)
    data, error = _decode_bounded_json(text)
    return (data, None) if error is None else _load_yaml(text)


def validate_v1(data: Any, cap: int = REVIEW_LOOP_ROUND_CAP) -> list[str]:
    """Preserve the former development validator's V1 structural contract."""
    if not isinstance(data, dict):
        return ["ledger root must be a mapping/object"]
    errors: list[str] = []
    pinned: dict[str, Any] = {}
    for key in ("objective", "scope", "runtime_root"):
        value = data.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            errors.append(f"top-level pinned anchor '{key}' is missing or empty")
        else:
            pinned[key] = value
    rounds = data.get("rounds")
    if not isinstance(rounds, list) or not rounds:
        return errors + ["'rounds' must be a non-empty list"]
    if len(rounds) > cap:
        errors.append(f"round count {len(rounds)} exceeds cap {cap}")
    for index, rnd in enumerate(rounds):
        label = f"round[{index}]"
        if not isinstance(rnd, dict):
            errors.append(f"{label}: each round must be a mapping")
            continue
        number = rnd.get("round")
        if number is not None:
            label = f"round {number}"
            if not isinstance(number, int) or number < 1 or number > cap:
                errors.append(f"{label}: 'round' must be an integer in 1..{cap}")
        for key, value in pinned.items():
            if key in rnd and rnd[key] != value:
                errors.append(f"{label}: pinned anchor '{key}' differs from top-level")
        if not _nonempty(rnd.get("diff")):
            errors.append(f"{label}: per-round 'diff' is missing or empty")
        attempts: dict[str, str] = {}
        for lane in LANES:
            block = rnd.get(lane)
            if not isinstance(block, dict):
                errors.append(f"{label}: missing or invalid angle '{lane}'")
                continue
            attempt = block.get("attempt_id")
            if not _nonempty(attempt):
                errors.append(f"{label}: angle '{lane}' is missing a non-empty 'attempt_id'")
            else:
                attempts[lane] = attempt.strip()
            if lane in VERDICT_LANES:
                verdict = block.get("verdict")
                if not isinstance(verdict, str) or verdict.upper() not in {"PASS", "REVISE"}:
                    errors.append(f"{label}: angle '{lane}' verdict must be PASS or REVISE")
                blockers = block.get("blockers")
                if not (isinstance(blockers, list) and blockers) and not _nonempty(block.get("rationale")):
                    errors.append(f"{label}: angle '{lane}' is a bare verdict")
            else:
                if not isinstance(block.get("findings"), list):
                    errors.append(f"{label}: 'scout.findings' must be a list")
                if "verdict" in block:
                    errors.append(f"{label}: 'scout' must not carry a verdict")
        if len(set(attempts.values())) != len(attempts):
            errors.append(f"{label}: angle attempt_id values must be unique")
        failures = rnd.get("lane_failures")
        if not isinstance(failures, list):
            errors.append(f"{label}: 'lane_failures' is required and must be a list")
            continue
        for position, failure in enumerate(failures):
            prefix = f"{label} lane_failures[{position}]"
            if not isinstance(failure, dict):
                errors.append(f"{prefix}: each lane_failure must be a mapping")
                continue
            if set(failure) != {"lane", "attempt_id", "failure", "redispatched_as"}:
                errors.append(f"{prefix}: fields are invalid")
            lane = failure.get("lane")
            if lane not in LANES or failure.get("failure") not in FAILURE_KINDS:
                errors.append(f"{prefix}: lane or failure kind is invalid")
            if not _nonempty(failure.get("attempt_id")) or not _nonempty(failure.get("redispatched_as")):
                errors.append(f"{prefix}: attempt identifiers must be non-empty")
            elif lane in attempts and failure["redispatched_as"].strip() != attempts[lane]:
                errors.append(f"{prefix}: redispatched_as must equal the current lane attempt")
    return errors


def _fields(value: dict[str, Any], allowed: set[str], label: str, errors: list[str]) -> None:
    for key in sorted(set(value) - allowed):
        errors.append(f"{label}.{key}: unexpected field")


def _analyze_lane_retry_chain(
    rnd: dict[str, Any], lane: str,
) -> tuple[list[str], frozenset[str], int]:
    """Validate one lane's immutable failure-successor chain without mutation.

    V2 deliberately stores only failure edges and the lane's current attempt.
    Those records therefore encode one immediate-successor chain: every
    historical failure points once to its direct retry and the current attempt
    is the unique tip.  Keeping this analysis pure lets validation and the
    retry mutator share exactly the same interpretation.
    """

    errors: list[str] = []
    block = rnd.get(lane)
    current = block.get("attempt_id") if isinstance(block, dict) else None
    if not _nonempty(current):
        return ["retry chain current attempt is missing"], frozenset(), 0

    failures = rnd.get("lane_failures")
    if not isinstance(failures, list):
        return ["retry chain failures are missing"], frozenset({current}), 0

    outgoing: dict[str, str] = {}
    incoming: dict[str, str] = {}
    nodes: set[str] = {current}
    for entry in failures:
        if not isinstance(entry, dict) or entry.get("lane") != lane:
            continue
        source = entry.get("attempt_id")
        if not _nonempty(source):
            continue
        nodes.add(source)
        successor = entry.get("redispatched_as")
        if successor is None:
            if source != current or rnd.get("phase") == "complete":
                errors.append(
                    f"retry chain has historical unresolved failure at {source}"
                )
            continue
        if not _nonempty(successor):
            errors.append(f"retry chain has dangling successor at {source}")
            continue
        nodes.add(successor)
        if source in outgoing:
            errors.append(f"retry chain has branch at {source}")
            continue
        outgoing[source] = successor
        if successor in incoming:
            errors.append(f"retry chain has merge at {successor}")
            continue
        incoming[successor] = source

    edge_count = len(outgoing)
    if edge_count > RETRY_EDGE_CAP:
        errors.append(f"retry chain edge cap {RETRY_EDGE_CAP} exceeded")

    for start in nodes:
        seen: set[str] = set()
        cursor = start
        while cursor in outgoing:
            if cursor in seen:
                errors.append(f"retry chain has cycle at {cursor}")
                break
            seen.add(cursor)
            cursor = outgoing[cursor]

    roots = [node for node in nodes if node not in incoming]
    tips = [node for node in nodes if node not in outgoing]
    if len(roots) != 1:
        errors.append("retry chain must have one unique root")
    if tips != [current]:
        for tip in tips:
            if tip != current:
                errors.append(f"retry chain has dangling tip at {tip}")
        errors.append("retry chain current attempt must be the unique tip")
    if len(roots) == 1 and tips == [current]:
        reached: set[str] = set()
        cursor = roots[0]
        while cursor not in reached:
            reached.add(cursor)
            if cursor not in outgoing:
                break
            cursor = outgoing[cursor]
        if reached != nodes:
            errors.append("retry chain is disconnected")
    return errors, frozenset(nodes), edge_count


def _effective_lane(rounds: list[Any], round_index: int, lane: str) -> dict[str, Any] | None:
    for _ in rounds:
        if not 0 <= round_index < len(rounds) or not isinstance(rounds[round_index], dict):
            return None
        rnd = rounds[round_index]
        block = rnd.get(lane)
        if not isinstance(block, dict):
            return None
        if block.get("state") != "retained":
            return block
        retained_from = block.get("retained_from")
        if not isinstance(retained_from, dict):
            return None
        source_round = retained_from.get("round")
        if type(source_round) is not int or not 1 <= source_round <= round_index:
            return None
        round_index = source_round - 1
    return None


def _scout_reconciled(block: dict[str, Any] | None) -> bool:
    findings = block.get("findings") if isinstance(block, dict) else None
    reconciliation = block.get("reconciliation") if isinstance(block, dict) else None
    return bool(
        isinstance(block, dict) and block.get("state") == "complete"
        and isinstance(findings, list) and isinstance(reconciliation, list)
        and len(reconciliation) >= len(findings)
    )


def _scout_metadata_errors(metadata: Any, block: dict[str, Any]) -> list[str]:
    """Validate references into the original result; Root owns their meaning."""
    if not isinstance(metadata, dict):
        return ["metadata: expected object"]
    version = metadata.get("version")
    expected = SCOUT_METADATA_FIELDS | ({"reconciliation"} if version == 2 else set())
    if set(metadata) != expected:
        return ["metadata: exact version-specific fields required"]
    errors: list[str] = []
    if type(version) is not int or version not in (1, 2):
        errors.append("metadata.version: expected 1 or 2")
    digest = metadata["scout_result_sha256"]
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        errors.append("metadata.scout_result_sha256: expected canonical SHA-256 digest")
    head = metadata["expected_head"]
    if head is not None and not _nonempty(head):
        errors.append("metadata.expected_head: expected null or non-empty operation id")
    if not _nonempty(metadata["evidence"]):
        errors.append("metadata.evidence: actual Root comparison or accepted reference required")
    findings, rows = block.get("findings"), block.get("reconciliation")
    if not isinstance(findings, list) or not isinstance(rows, list):
        return errors + ["metadata: original scout lists are missing"]
    if version == 2:
        if rows or not findings:
            errors.append("metadata: new dispositions require an originally empty reconciliation with findings")
        rows = metadata["reconciliation"]
        if not isinstance(rows, list):
            return errors + ["metadata.reconciliation: expected received disposition list"]
    links = metadata["links"]
    if not isinstance(links, list) or len(links) != len(findings):
        return errors + ["metadata.links: one sorted link per original finding required"]
    for index, link in enumerate(links):
        if (
            not isinstance(link, dict)
            or set(link) != {"finding_index", "reconciliation_index"}
            or type(link.get("finding_index")) is not int
            or link["finding_index"] != index
            or type(link.get("reconciliation_index")) is not int
            or not 0 <= link["reconciliation_index"] < len(rows)
        ):
            errors.append(f"metadata.links[{index}]: invalid original finding/disposition indexes")
    return errors


def _scout_amendment_history(data: dict[str, Any]) -> tuple[dict[int, dict[str, Any]], list[str]]:
    """Resolve connected immutable operations and their single current round heads."""
    heads: dict[int, dict[str, Any]] = {}
    head_ids: dict[int, str] = {}
    errors: list[str] = []
    rounds, operations = data.get("rounds"), data.get("operations")
    if not isinstance(rounds, list) or not isinstance(operations, list):
        return heads, errors
    admitted_round = 0
    closed = False
    for operation in operations:
        if not isinstance(operation, dict) or not isinstance(operation.get("receipt"), dict):
            continue
        receipt = operation["receipt"]
        if isinstance(receipt.get("command"), str) and receipt["command"] in {"begin", "next-round"} and type(receipt.get("round")) is int:
            admitted_round = max(admitted_round, receipt["round"])
        if receipt.get("command") == "close":
            closed = True
        if receipt.get("command") != "amend-scout-reconciliation" and "amendment" not in receipt:
            continue
        label = f"scout amendment {operation.get('id')}"
        number = receipt.get("round")
        if type(number) is not int or not 1 <= number <= len(rounds) or not isinstance(rounds[number - 1], dict):
            errors.append(f"{label}: invalid target round")
            continue
        rnd = rounds[number - 1]
        if closed or number < admitted_round:
            errors.append(f"{label}: amendment follows terminal outcome or a later round admission")
        block = rnd.get("scout")
        amendment = receipt.get("amendment")
        if (
            receipt.get("command") != "amend-scout-reconciliation"
            or set(receipt) != {"event", "command", "state", "loop_id", "round", "artifact_revision", "amendment"}
            or not isinstance(amendment, dict)
            or set(amendment) != SCOUT_AMENDMENT_FIELDS | ({"reconciliation"} if amendment.get("version") == 2 else set())
            or rnd.get("phase") != "complete"
            or not isinstance(block, dict) or block.get("state") != "complete"
        ):
            errors.append(f"{label}: expected typed amendment to complete direct scout")
            continue
        provenance = (receipt.get("event"), amendment["execution_path"])
        if provenance not in ((RECEIPT_EVENT, "helper"), (MANUAL_RECEIPT_EVENT, "owner-equivalent-manual")) or not _nonempty(amendment["source"]):
            errors.append(f"{label}: invalid execution provenance")
        if (
            receipt.get("loop_id") != data.get("loop_id")
            or receipt.get("artifact_revision") != block.get("artifact_revision")
            or amendment["attempt_id"] != block.get("attempt_id")
            or amendment["scout_result_sha256"] != _value_sha256(block)
        ):
            errors.append(f"{label}: original result identity mismatch")
        metadata = {
            "version": amendment["version"], "scout_result_sha256": amendment["scout_result_sha256"],
            "expected_head": amendment["previous_operation_id"], "links": amendment["links"],
            "evidence": amendment["evidence"],
        }
        if "reconciliation" in amendment:
            metadata["reconciliation"] = amendment["reconciliation"]
        errors.extend(f"{label}: {error}" for error in _scout_metadata_errors(metadata, block))
        if amendment["previous_operation_id"] != head_ids.get(number):
            errors.append(f"{label}: disconnected or branched predecessor")
        payload = {"round": number, "attempt_id": amendment["attempt_id"], "artifact_revision": receipt.get("artifact_revision"), "metadata": metadata}
        if operation.get("fingerprint") != _fingerprint("amend-scout-reconciliation", payload):
            errors.append(f"{label}: payload fingerprint mismatch")
        head_ids[number] = operation.get("id")
        heads[number] = amendment
    for index, rnd in enumerate(rounds, 1):
        if not isinstance(rnd, dict):
            continue
        reference = rnd.get("scout_reconciliation_amendment")
        if index in heads or "scout_reconciliation_amendment" in rnd:
            if not isinstance(reference, dict) or set(reference) != {"operation_id"} or reference.get("operation_id") != head_ids.get(index) or index not in heads:
                errors.append(f"round {index}: scout amendment head must name the latest connected operation")
    return ({} if errors else heads), errors


def effective_scout_reconciliation(data: dict[str, Any], round_index: int, *, heads: dict[int, dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """Pure effective view, including retained origins; never changes originals."""
    rounds = data["rounds"]
    block = _effective_lane(rounds, round_index, "scout")
    if block is None:
        return None
    if heads is None:
        heads, errors = _scout_amendment_history(data)
        if errors:
            raise StateError("RLSTATE_RECONCILIATION_INVALID", errors[0])
    origin = next((index for index, rnd in enumerate(rounds, 1) if isinstance(rnd, dict) and rnd.get("scout") is block), None)
    amendment = heads.get(origin)
    if amendment is None:
        return block
    rows = amendment.get("reconciliation", block["reconciliation"])
    return {**block, "reconciliation": [
        {**link, "disposition": rows[link["reconciliation_index"]]}
        for link in amendment["links"]
    ]}


def verdict_result_errors_v2(result: Any, *, label: str = "result", require_all_fields: bool = False) -> list[str]:
    """One pure owner for the existing verdict DTO; no value coercion.

    The default minimum is unchanged. Exact six-field presence is requested
    only by an actually commissioned explicit-six-field receiving profile.
    """
    errors: list[str] = []
    if not isinstance(result, dict):
        return [f"{label}: expected object"]
    _fields(result, VERDICT_RESULT_FIELDS, label, errors)
    if require_all_fields and set(result) != VERDICT_RESULT_FIELDS:
        errors.append(f"{label}: explicit six-field commission requires exactly its six fields")
    verdict = result.get("verdict")
    if not isinstance(verdict, str) or verdict not in {"PASS", "REVISE"}:
        errors.append(f"{label}.verdict: required")
    blockers = result.get("blockers")
    if verdict == "PASS" and blockers:
        errors.append(f"{label}: PASS cannot include blockers")
    if not (isinstance(blockers, list) and blockers) and not _nonempty(result.get("rationale")):
        errors.append(f"{label}: bare verdict")
    for key in ("root_proven", "scope_unchanged", "verification_adequate"):
        if not _nonempty(result.get(key)):
            errors.append(f"{label}.{key}: required")
    return errors


def qualify_completed_verdict_result_v2(
    data: Any, result: Any, *, round_number: int, lane: str, attempt_id: str,
    artifact_revision: str, require_all_fields: bool = False,
) -> dict[str, Any]:
    """Pure receiving of an actual completed admitted L delivery association.

    This qualifies state/result consistency; it does not attest execution or
    create a result/receipt, and never reopens a controller path.
    """
    errors = validate_v2(data)
    errors.extend(verdict_result_errors_v2(result, require_all_fields=require_all_fields))
    if errors:
        raise StateError("RLSTATE_INVALID", errors[0])
    if type(round_number) is not int or lane not in VERDICT_LANES:
        raise StateError("RLSTATE_INVALID", "actual verdict round/lane required")
    rnd = _round(data, round_number)
    if artifact_revision != rnd["artifact"]["revision"]:
        raise StateError("RLSTATE_REVISION_MISMATCH", "delivered result revision differs")
    block = _attempt(rnd, lane, attempt_id)
    if block.get("state") != "complete" or any(
            item.get("lane") == lane and item.get("attempt_id") == attempt_id
            for item in rnd["lane_failures"] if isinstance(item, dict)):
        raise StateError("RLSTATE_INVALID", "actual admitted completed nonfailed attempt required")
    recorded = {key: block[key] for key in VERDICT_RESULT_FIELDS if key in block}
    if recorded != result:
        raise StateError("RLSTATE_INVALID", "actual delivered result differs from completed attempt")
    if not any(isinstance(operation, dict) and isinstance(operation.get("receipt"), dict)
               and operation["receipt"].get("command") == "record-result"
               and operation["receipt"].get("loop_id") == data["loop_id"]
               and operation["receipt"].get("round") == round_number
               and operation["receipt"].get("lane") == lane
               and operation["receipt"].get("attempt_id") == attempt_id
               and operation["receipt"].get("artifact_revision") == artifact_revision
               for operation in data["operations"]):
        raise StateError("RLSTATE_INVALID", "actual result receiving operation is unavailable")
    return dict(result)


def _unstarted_round_errors(data: dict[str, Any], rnd: dict[str, Any], operations: list[dict[str, Any]]) -> list[str]:
    """Qualify recorded non-execution without erasing admission or retry history."""
    errors: list[str] = []
    if rnd is not data["rounds"][-1] or rnd["phase"] != "admitted":
        errors.append("unstarted close requires the latest admitted round")
    attempts = {lane: rnd[lane]["attempt_id"] for lane in LANES if rnd[lane]["state"] != "retained"}
    if not attempts or any(rnd[lane]["state"] != "admitted" for lane in attempts) or rnd["lane_failures"]:
        errors.append("unstarted close requires admitted attempts without failures or retries")
    admissions = []
    for operation in operations:
        receipt = operation["receipt"]
        if receipt.get("round") == rnd["round"]:
            if not isinstance(receipt.get("command"), str) or receipt["command"] not in {"begin", "next-round"}:
                errors.append("unstarted close has recorded round execution")
            else:
                admissions.append(receipt)
        elif receipt.get("attempt_id") in attempts.values():
            errors.append("unstarted close has recorded attempt execution")
    if len(admissions) != 1 or admissions[0].get("command") != ("begin" if rnd["round"] == 1 else "next-round") or any(
        admissions[0].get(key) != value for key, value in {
            "loop_id": data["loop_id"], "artifact_revision": rnd["artifact"]["revision"], "attempts": attempts,
        }.items()
    ):
        errors.append("unstarted close lacks the matching original admission")
    return errors


def _unstarted_close_errors(data: dict[str, Any]) -> list[str]:
    """Validate explicit new stop evidence without imposing it on legacy records."""
    operations = data["operations"]
    selected = [index for index, operation in enumerate(operations) if "unstarted" in operation["receipt"]]
    latest = data["rounds"][-1]
    if not selected:
        return []
    if selected != [len(operations) - 1]:
        return ["unstarted close must be the final operation"]
    operation = operations[-1]
    receipt = operation["receipt"]
    stop = receipt.get("unstarted")
    if not isinstance(stop, dict) or set(stop) != {"reason", "attempts"} or not _nonempty(stop.get("reason")):
        return ["unstarted close requires a reason and exact admitted attempts"]
    attempts = {lane: latest[lane]["attempt_id"] for lane in LANES if latest[lane]["state"] != "retained"}
    if (
        data["status"] not in {"drift", "deadlock"}
        or receipt.get("event") not in {RECEIPT_EVENT, MANUAL_RECEIPT_EVENT}
        or receipt.get("command") != "close"
        or receipt.get("outcome") != data["status"]
        or type(receipt.get("round")) is not int
        or receipt.get("round") != latest["round"]
        or receipt.get("artifact_revision") != latest["artifact"]["revision"]
        or receipt.get("loop_id") != data["loop_id"]
        or stop["attempts"] != attempts
    ):
        return ["unstarted close receipt differs from the terminal round"]
    payload = {"outcome": receipt["outcome"], "round": receipt["round"],
               "artifact_revision": receipt["artifact_revision"], "reason": stop["reason"]}
    errors = _unstarted_round_errors(data, latest, operations[:-1])
    if operation["fingerprint"] != _fingerprint("close", payload):
        errors.append("unstarted close fingerprint differs from its inputs")
    return errors


def validate_v2(data: Any, cap: int = REVIEW_LOOP_ROUND_CAP, require_terminal: bool = False) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["root: expected object"]
    _fields(data, TOP_FIELDS, "root", errors)
    if data.get("schema_version") != 2:
        errors.append("schema_version: expected 2")
    if not _nonempty(data.get("loop_id")) or not PORTABLE_ID.fullmatch(data.get("loop_id", "")):
        errors.append("loop_id: expected portable non-empty identifier")
    for key in ("objective", "scope", "runtime_root"):
        if not _nonempty(data.get(key)):
            errors.append(f"{key}: expected non-empty string")
    status = data.get("status")
    if not isinstance(status, str) or status not in {"running", *OUTCOMES}:
        errors.append("status: invalid value")
    if require_terminal and status == "running":
        errors.append("status: terminal state required")
    operations = data.get("operations")
    seen_ops: set[str] = set()
    if not isinstance(operations, list):
        errors.append("operations: expected list")
    else:
        for index, operation in enumerate(operations):
            label = f"operations[{index}]"
            if not isinstance(operation, dict):
                errors.append(f"{label}: expected object")
                continue
            _fields(operation, OPERATION_FIELDS, label, errors)
            if set(operation) != OPERATION_FIELDS:
                errors.append(f"{label}: id, fingerprint, and receipt are required")
            op_id = operation.get("id")
            if not _nonempty(op_id) or op_id in seen_ops:
                errors.append(f"{label}.id: expected unique non-empty string")
            else:
                seen_ops.add(op_id)
            if not _nonempty(operation.get("fingerprint")) or not isinstance(operation.get("receipt"), dict):
                errors.append(f"{label}: invalid fingerprint or receipt")
            elif "command" in operation["receipt"] and not isinstance(operation["receipt"]["command"], str):
                errors.append(f"{label}.receipt.command: expected string")
    rounds = data.get("rounds")
    if not isinstance(rounds, list) or not rounds:
        return errors + ["rounds: expected non-empty list"]
    if len(rounds) > cap:
        errors.append(f"rounds: count exceeds cap {cap}")
    scout_heads, amendment_errors = _scout_amendment_history(data)
    errors.extend(amendment_errors)
    verdict_heads, closure_errors = _verdict_closure_history(data)
    errors.extend(closure_errors)
    for index, rnd in enumerate(rounds, 1):
        label = f"rounds[{index - 1}]"
        if not isinstance(rnd, dict):
            errors.append(f"{label}: expected object")
            continue
        _fields(rnd, ROUND_FIELDS, label, errors)
        if not ROUND_REQUIRED_FIELDS <= set(rnd):
            errors.append(f"{label}: required round fields are missing")
        if rnd.get("round") != index:
            errors.append(f"{label}.round: expected {index}")
        phase = rnd.get("phase")
        if not isinstance(phase, str) or phase not in {"admitted", "collecting", "complete"}:
            errors.append(f"{label}.phase: invalid value")
        if not _nonempty(rnd.get("diff")):
            errors.append(f"{label}.diff: expected non-empty string")
        artifact = rnd.get("artifact")
        revision = None
        if not isinstance(artifact, dict):
            errors.append(f"{label}.artifact: expected object")
        else:
            _fields(artifact, ARTIFACT_FIELDS, f"{label}.artifact", errors)
            revision = artifact.get("revision")
            kind = artifact.get("kind")
            if kind == "snapshot":
                if not isinstance(revision, str) or not SNAPSHOT_REVISION.fullmatch(revision):
                    errors.append(f"{label}.artifact.revision: invalid snapshot revision")
                if not _nonempty(artifact.get("snapshot")):
                    errors.append(f"{label}.artifact.snapshot: required")
            elif kind == "git-commit":
                if not isinstance(revision, str) or not GIT_REVISION.fullmatch(revision):
                    errors.append(f"{label}.artifact.revision: invalid git revision")
                if "snapshot" in artifact:
                    errors.append(f"{label}.artifact.snapshot: forbidden for git commit")
            else:
                errors.append(f"{label}.artifact.kind: invalid value")
        has_coverage = "coverage" in rnd
        coverage = rnd.get("coverage")
        affected_lanes = set(LANES)
        prior = rounds[index - 2] if index > 1 else None
        prior_artifact = prior.get("artifact") if isinstance(prior, dict) else None
        prior_revision = prior_artifact.get("revision") if isinstance(prior_artifact, dict) else None
        if has_coverage:
            if not isinstance(coverage, dict):
                errors.append(f"{label}.coverage: expected object")
                affected_lanes = set()
            else:
                _fields(coverage, COVERAGE_FIELDS, f"{label}.coverage", errors)
                lanes = coverage.get("affected_lanes")
                canonical_lanes = [lane for lane in LANES if isinstance(lanes, list) and lane in lanes]
                if set(coverage) != COVERAGE_FIELDS:
                    errors.append(f"{label}.coverage: required fields are missing")
                if (
                    coverage.get("mode") != "delta"
                    or lanes != canonical_lanes
                    or not canonical_lanes
                    or len(canonical_lanes) == len(LANES)
                ):
                    errors.append(f"{label}.coverage.affected_lanes: expected unique canonical strict subset")
                affected_lanes = set(canonical_lanes)
                if type(coverage.get("source_round")) is not int or coverage.get("source_round") != index - 1:
                    errors.append(f"{label}.coverage.source_round: must be immediate previous round")
                if coverage.get("source_revision") != prior_revision:
                    errors.append(f"{label}.coverage.source_revision: mismatch")
                if not isinstance(prior, dict) or prior.get("phase") != "complete":
                    errors.append(f"{label}.coverage: source round must be complete")
        failures = rnd.get("lane_failures")
        if not isinstance(failures, list):
            errors.append(f"{label}.lane_failures: expected list")
            failures = []
        current_attempts: dict[str, str] = {}
        for lane in LANES:
            block = rnd.get(lane)
            lane_label = f"{label}.{lane}"
            if not isinstance(block, dict):
                errors.append(f"{lane_label}: expected object")
                continue
            if has_coverage and lane not in affected_lanes:
                _fields(block, RETAINED_FIELDS, lane_label, errors)
                if set(block) != RETAINED_FIELDS or block.get("state") != "retained":
                    errors.append(f"{lane_label}: expected retained reference only")
                    continue
                if block.get("applies_to_revision") != revision:
                    errors.append(f"{lane_label}.applies_to_revision: mismatch")
                retained_from = block.get("retained_from")
                if not isinstance(retained_from, dict):
                    errors.append(f"{lane_label}.retained_from: expected object")
                    continue
                _fields(retained_from, RETAINED_FROM_FIELDS, f"{lane_label}.retained_from", errors)
                if (
                    set(retained_from) != RETAINED_FROM_FIELDS
                    or type(retained_from.get("round")) is not int
                    or retained_from.get("round") != index - 1
                    or retained_from.get("artifact_revision") != prior_revision
                ):
                    errors.append(f"{lane_label}.retained_from: immediate source mismatch")
                effective = _effective_lane(rounds, index - 2, lane)
                if lane in VERDICT_LANES:
                    if not (
                        isinstance(effective, dict)
                        and effective.get("state") == "complete"
                        and effective_verdict(data, index - 2, lane, heads=verdict_heads) == "PASS"
                    ):
                        errors.append(f"{lane_label}: retained verdict must resolve to PASS")
                elif not _scout_reconciled(effective_scout_reconciliation(data, index - 2, heads=scout_heads)):
                    errors.append(f"{lane_label}: retained scout must be reconciled")
                if any(
                    isinstance(item, dict) and item.get("lane") == lane
                    for item in failures
                ):
                    errors.append(f"{lane_label}: retained lane cannot have failures")
                continue
            allowed = ATTEMPT_BASE_FIELDS | (VERDICT_RESULT_FIELDS if lane in VERDICT_LANES else SCOUT_RESULT_FIELDS)
            _fields(block, allowed, lane_label, errors)
            attempt = block.get("attempt_id")
            if not _nonempty(attempt):
                errors.append(f"{lane_label}.attempt_id: required")
            else:
                current_attempts[lane] = attempt
            if block.get("artifact_revision") != revision:
                errors.append(f"{lane_label}.artifact_revision: must equal round revision")
            state = block.get("state")
            if not isinstance(state, str) or state not in {"admitted", "running", "complete"}:
                errors.append(f"{lane_label}.state: invalid value")
            if state == "complete":
                if lane in VERDICT_LANES:
                    result = {key: block[key] for key in VERDICT_RESULT_FIELDS if key in block}
                    errors.extend(verdict_result_errors_v2(result, label=lane_label))
                else:
                    if not isinstance(block.get("findings"), list) or not isinstance(block.get("reconciliation"), list):
                        errors.append(f"{lane_label}: findings and reconciliation lists required")
            elif set(block) != ATTEMPT_BASE_FIELDS:
                errors.append(f"{lane_label}: result fields are legal only when complete")
        if len(set(current_attempts.values())) != len(current_attempts):
            errors.append(f"{label}: attempt IDs must be unique")
        if isinstance(rnd.get("lane_failures"), list):
            for failure_index, failure in enumerate(failures):
                failure_label = f"{label}.lane_failures[{failure_index}]"
                if not isinstance(failure, dict):
                    errors.append(f"{failure_label}: expected object")
                    continue
                _fields(failure, FAILURE_FIELDS, failure_label, errors)
                lane = failure.get("lane")
                if lane not in LANES or failure.get("failure") not in FAILURE_KINDS:
                    errors.append(f"{failure_label}: invalid lane or failure")
                if not _nonempty(failure.get("attempt_id")):
                    errors.append(f"{failure_label}.attempt_id: required")
                if failure.get("artifact_revision") != revision:
                    errors.append(f"{failure_label}.artifact_revision: mismatch")
                redispatched = failure.get("redispatched_as")
                if redispatched is not None and not _nonempty(redispatched):
                    errors.append(f"{failure_label}.redispatched_as: expected non-empty attempt id")
        chain_owners: dict[str, str] = {}
        for lane in LANES:
            if isinstance(rnd.get(lane), dict) and rnd[lane].get("state") == "retained":
                continue
            chain_errors, attempts, _edge_count = _analyze_lane_retry_chain(rnd, lane)
            for error in chain_errors:
                errors.append(f"{label}.{lane}: {error}")
            for attempt in attempts:
                owner = chain_owners.setdefault(attempt, lane)
                if owner != lane:
                    errors.append(
                        f"{label}: retry chain cross-lane attempt id {attempt} "
                        f"belongs to both {owner} and {lane}"
                    )
        if not isinstance(rnd.get("evidence"), list):
            errors.append(f"{label}.evidence: expected list")
        effective = [_effective_lane(rounds, index - 1, lane) for lane in LANES]
        if phase == "complete" and any(not isinstance(block, dict) or block.get("state") != "complete" for block in effective):
            errors.append(f"{label}: complete round has incomplete lane")
    if not errors:
        errors.extend(_unstarted_close_errors(data))
        receiving_extension = bool(verdict_heads) or any(head.get("version") == 2 for head in scout_heads.values())
        if status == "converged" and (require_terminal or receiving_extension):
            if require_terminal and rounds[-1]["phase"] != "complete":
                errors.append("converged state requires a complete round")
            if any(effective_verdict(data, len(rounds) - 1, lane, heads=verdict_heads) != "PASS" for lane in VERDICT_LANES):
                errors.append("converged state lacks effective PASS verdicts")
            if not _scout_reconciled(effective_scout_reconciliation(data, len(rounds) - 1, heads=scout_heads)):
                errors.append("converged state has unreconciled scout findings")
    return errors


def validate_record(data: Any, cap: int = REVIEW_LOOP_ROUND_CAP, require_v2: bool = False, require_terminal: bool = False) -> tuple[list[str], bool]:
    is_v2 = isinstance(data, dict) and data.get("schema_version") == 2
    if require_v2 and not is_v2:
        return ["RLSTATE_MIGRATION_REQUIRED"], False
    return (validate_v2(data, cap, require_terminal), True) if is_v2 else (validate_v1(data, cap), False)


def _repo_root(start: Path) -> Path:
    current = start.resolve(strict=False)
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    raise StateError("RLSTATE_PATH_ESCAPE", "repository root not found")


def _is_reparse(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    return (
        path.is_symlink()
        or bool(getattr(info, "st_file_attributes", 0) & 0x400)
        or (hasattr(os.path, "isjunction") and os.path.isjunction(path))
    )


def _require_local_path(path: Path, root: Path, base: Path) -> Path:
    absolute = Path(os.path.abspath(path))
    root_absolute = Path(os.path.abspath(root))
    base_absolute = Path(os.path.abspath(base))
    try:
        base_absolute.relative_to(root_absolute)
        absolute.relative_to(base_absolute)
    except ValueError as exc:
        raise StateError("RLSTATE_PATH_ESCAPE", "path is outside the allowed local root") from exc
    try:
        relative_to_root = absolute.relative_to(root_absolute)
    except ValueError as exc:
        raise StateError("RLSTATE_PATH_ESCAPE", "path escapes repository") from exc
    cursor = root_absolute
    for part in relative_to_root.parts:
        cursor = cursor / part
        if _is_reparse(cursor):
            raise StateError("RLSTATE_PATH_ESCAPE", "link or reparse boundary rejected")
    try:
        resolved_root = root_absolute.resolve(strict=True)
        resolved_base = base_absolute.resolve(strict=False)
        resolved_path = absolute.resolve(strict=False)
        resolved_base.relative_to(resolved_root)
        resolved_path.relative_to(resolved_base)
        resolved_path.relative_to(resolved_root)
    except (OSError, ValueError) as exc:
        raise StateError("RLSTATE_PATH_ESCAPE", "resolved path escapes the allowed local root") from exc
    return absolute


def _state_context(state_arg: str | Path) -> tuple[Path, Path, Path]:
    raw = Path(state_arg)
    root = _repo_root(Path.cwd())
    state = raw if raw.is_absolute() else root / raw
    reviews = root / ".scratch" / "reviews"
    state = _require_local_path(state, root, reviews)
    return root, reviews, state


def _require_open_identity(
    path: Path,
    descriptor: int,
    root: Path,
    base: Path,
) -> Path:
    admitted = _require_local_path(path, root, base)
    try:
        path_info = admitted.stat(follow_symlinks=False)
        handle_info = os.fstat(descriptor)
    except OSError as exc:
        raise StateError("RLSTATE_PATH_ESCAPE", "open resource identity is unavailable") from exc
    if (
        _is_reparse(admitted)
        or not stat.S_ISREG(handle_info.st_mode)
        or (path_info.st_dev, path_info.st_ino)
        != (handle_info.st_dev, handle_info.st_ino)
    ):
        raise StateError("RLSTATE_PATH_ESCAPE", "open resource identity changed")
    return admitted


def _relative(path: Path, root: Path) -> str:
    return path.absolute().relative_to(root.absolute()).as_posix()


def _read_input(path: str | Path, label: str) -> str:
    try:
        value = Path(path).read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise StateError("RLSTATE_INVALID", f"{label} input is unreadable") from exc
    if not value:
        raise StateError("RLSTATE_INVALID", f"{label} input is empty")
    return value


def _canonical_value(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _value_sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_value(value)).hexdigest()


def _fingerprint(command: str, payload: dict[str, Any]) -> str:
    return "sha256:" + _value_sha256({"command": command, "payload": payload})


def _attempt_id(lane: str, round_number: int) -> str:
    return f"{lane}-r{round_number}-{uuid.uuid4().hex[:12]}"


def _receipt(command: str, root: Path, state: Path, data: dict[str, Any], rnd: dict[str, Any], **extra: Any) -> dict[str, Any]:
    result: dict[str, Any] = {
        "event": RECEIPT_EVENT,
        "command": command,
        "state": _relative(state, root),
        "loop_id": data["loop_id"],
        "round": rnd["round"],
        "artifact_revision": rnd["artifact"]["revision"],
    }
    result.update(extra)
    return result


def _load_v2(state: Path, root: Path, reviews: Path) -> dict[str, Any]:
    state = _require_local_path(state, root, reviews)
    data, error = load_ledger(state)
    if error:
        raise StateError("RLSTATE_INVALID", error)
    if not isinstance(data, dict) or data.get("schema_version") != 2:
        raise StateError("RLSTATE_MIGRATION_REQUIRED", "V1 is read-only")
    errors = validate_v2(data)
    if errors:
        raise StateError("RLSTATE_INVALID", errors[0])
    return data


def _git_probe(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    return subprocess.run(
        ["git", "-C", str(root), *args],
        text=True, capture_output=True, check=False, **options,
    )


def _verify_artifacts(data: dict[str, Any], root: Path) -> None:
    for rnd in data["rounds"]:
        artifact = rnd["artifact"]
        revision = artifact["revision"]
        if artifact["kind"] == "snapshot":
            snapshot = _require_local_path(root / artifact["snapshot"], root, root / ".scratch" / "reviews")
            if not snapshot.is_file() or "sha256:" + _sha256(snapshot) != revision:
                raise StateError("RLSTATE_ARTIFACT_MUTATED", f"round={rnd['round']}")
        else:
            object_id = revision.removeprefix("git:")
            check = _git_probe(root, "cat-file", "-t", object_id)
            if check.returncode != 0 or check.stdout.strip() != "commit":
                raise StateError("RLSTATE_ARTIFACT_MUTATED", f"round={rnd['round']}")


class _Lock:
    def __init__(self, path: Path, root: Path, reviews: Path) -> None:
        self.path = path
        self.root = root
        self.reviews = reviews
        self.fd: int | None = None
        self.locked = False

    def __enter__(self) -> "_Lock":
        self.path = _require_local_path(self.path, self.root, self.reviews)
        _require_local_path(self.path.parent, self.root, self.reviews)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path = _require_local_path(self.path, self.root, self.reviews)
        self.fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            self.path = _require_open_identity(
                self.path,
                self.fd,
                self.root,
                self.reviews,
            )
            if os.fstat(self.fd).st_size == 0:
                os.write(self.fd, b"\0")
                os.fsync(self.fd)
            os.lseek(self.fd, 0, os.SEEK_SET)
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(self.fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise StateError(
                    "RLSTATE_LOCKED", "state lock is owned by a live process"
                ) from exc
            self.locked = True
            return self
        except BaseException:
            os.close(self.fd)
            self.fd = None
            raise

    def __exit__(self, exc_type: type[BaseException] | None, *_args: Any) -> None:
        unlock_error: OSError | None = None
        try:
            if self.fd is not None and self.locked:
                os.lseek(self.fd, 0, os.SEEK_SET)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(self.fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(self.fd, fcntl.LOCK_UN)
        except OSError as error:
            unlock_error = error
        finally:
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None
            self.locked = False
        if unlock_error is not None and exc_type is None:
            raise unlock_error


def _fsync_directory(path: Path) -> None:
    if os.name == "nt" or not hasattr(os, "O_DIRECTORY"):
        return
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _referenced_owned_paths(data: dict[str, Any], root: Path, reviews: Path) -> set[Path]:
    referenced: set[Path] = set()
    if data.get("schema_version") != 2:
        return referenced
    for rnd in data["rounds"]:
        snapshot = rnd["artifact"].get("snapshot")
        if snapshot:
            referenced.add(_require_local_path(root / snapshot, root, reviews))
    for operation in data["operations"]:
        backup = operation["receipt"].get("backup")
        if backup:
            referenced.add(_require_local_path(root / backup, root, reviews))
    return referenced


def _recovery_record(
    state: Path,
    root: Path,
    reviews: Path,
    *,
    allow_absent: bool,
) -> dict[str, Any] | None:
    state = _require_local_path(state, root, reviews)
    if not state.exists():
        if allow_absent:
            return None
        raise StateError("RLSTATE_RECOVERY_REQUIRED", "state is missing")
    data, error = load_ledger(state)
    if error:
        raise StateError("RLSTATE_RECOVERY_REQUIRED", "state cannot be validated")
    errors, _is_v2 = validate_record(data)
    if errors or not isinstance(data, dict):
        raise StateError("RLSTATE_RECOVERY_REQUIRED", "state cannot be validated")
    return data


def _loop_lock_path(state: Path, reviews: Path) -> Path:
    # The artifact namespace belongs to the loop directory, not a state basename.
    lock = state.parent / "state.json.lock"
    if (state.parent.parent != reviews or not PORTABLE_ID.fullmatch(state.parent.name)
            or state == lock or state == state.parent / "artifacts"):
        raise StateError("RLSTATE_PATH_ESCAPE", "state must be a nonreserved file in a loop directory")
    return lock


@contextmanager
def _lock_loop_state(state: Path, root: Path, reviews: Path):
    common = _loop_lock_path(state, reviews)
    previous = state.with_name(state.name + ".lock")
    with _Lock(common, root, reviews):
        if previous == common:
            yield
        else:
            # Older helpers can still hold the basename lock. Keep it for the
            # whole operation while also serializing the shared artifacts.
            with _Lock(previous, root, reviews):
                yield


def _require_unambiguous_loop_owner(
    state: Path, reviews: Path, pending: list[Path], backup: Path,
) -> None:
    lock = _loop_lock_path(state, reviews)
    known = {state, lock, state.with_name(state.name + ".lock"), backup, *pending}
    try:
        for peer in state.parent.iterdir():
            if peer in known or (peer.is_dir() and not _is_reparse(peer)):
                continue
            raise StateError(
                "RLSTATE_RECOVERY_REQUIRED",
                "ambiguous state ownership in review-loop directory; preserve all candidates",
            )
    except OSError as exc:
        raise StateError("RLSTATE_RECOVERY_REQUIRED", "cannot verify review-loop ownership") from exc


def _recover_owned_resources(
    state: Path,
    root: Path,
    reviews: Path,
    *,
    allow_absent: bool,
) -> dict[str, int]:
    state = _require_local_path(state, root, reviews)
    data = _recovery_record(
        state,
        root,
        reviews,
        allow_absent=allow_absent,
    )
    if data and data.get("schema_version") == 2 and state.parent != reviews / data["loop_id"]:
        raise StateError("RLSTATE_RECOVERY_REQUIRED", "state loop identity does not match its directory")
    try:
        referenced = _referenced_owned_paths(data, root, reviews) if data else set()
    except StateError as exc:
        if exc.failure_id == "RLSTATE_PATH_ESCAPE":
            raise
        raise StateError(
            "RLSTATE_RECOVERY_REQUIRED", "state resource references are invalid"
        ) from exc
    state_parent = _require_local_path(state.parent, root, reviews)
    artifact_dir = _require_local_path(state_parent / "artifacts", root, reviews)
    backup = _require_local_path(state.with_name(state.name + ".v1-backup"), root, reviews)
    pending = list(state_parent.glob(f".{state.name}.*.tmp"))
    _require_unambiguous_loop_owner(state, reviews, pending, backup)
    candidates: dict[str, list[Path]] = {
        "pending": pending,
        "snapshots": (
            list(artifact_dir.glob(".round-*.tmp"))
            + list(artifact_dir.glob("round-*-*.snapshot"))
            if artifact_dir.is_dir()
            else []
        ),
        "backups": [backup],
    }
    retained = {kind: 0 for kind in candidates}
    for kind, paths in candidates.items():
        for candidate in paths:
            candidate = _require_local_path(candidate, root, reviews)
            if candidate.absolute() not in referenced and candidate.is_file():
                retained[kind] += 1
    if sum(retained.values()):
        print(
            "RLSTATE_RECOVERY_RETAINED: "
            + " ".join(f"{kind}={retained[kind]}" for kind in ("pending", "snapshots", "backups"))
            + "; previous-run ownership is unproven",
            file=sys.stderr,
        )
    return retained


def _atomic_write(
    state: Path,
    root: Path,
    reviews: Path,
    data: dict[str, Any],
) -> dict[str, Any]:
    prepared = _canonical_value(data)
    errors = validate_v2(data)
    if errors:
        raise StateError("RLSTATE_INVALID", errors[0])
    state = _require_local_path(state, root, reviews)
    _require_local_path(state.parent, root, reviews)
    state.parent.mkdir(parents=True, exist_ok=True)
    state = _require_local_path(state, root, reviews)
    handle, temp_name = tempfile.mkstemp(prefix=f".{state.name}.", suffix=".tmp", dir=state.parent)
    temp = Path(temp_name)
    try:
        temp = _require_open_identity(temp, handle, root, reviews)
        stream = os.fdopen(handle, "w", encoding="utf-8", newline="\n")
        handle = -1
        with stream:
            json.dump(data, stream, indent=2, sort_keys=True, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temp = _require_local_path(temp, root, reviews)
        state = _require_local_path(state, root, reviews)
        try:
            os.replace(temp, state)
            _fsync_directory(state.parent)
            state = _require_local_path(state, root, reviews)
            committed, error = load_ledger(state)
            if error or validate_v2(committed) or _canonical_value(committed) != prepared:
                raise StateError("RLSTATE_COMMIT_UNCERTAIN", "state read-back differs from prepared value or is invalid")
        except (OSError, ValueError, StateError) as exc:
            if isinstance(exc, StateError) and exc.failure_id == "RLSTATE_COMMIT_UNCERTAIN":
                raise
            raise StateError("RLSTATE_COMMIT_UNCERTAIN", "replacement/read-back did not settle") from exc
        return committed
    finally:
        if handle >= 0:
            os.close(handle)
        try:
            temp = _require_local_path(temp, root, reviews)
            temp.unlink()
        except FileNotFoundError:
            pass


def _operation(data: dict[str, Any], operation_id: str, fingerprint: str) -> dict[str, Any] | None:
    if not _nonempty(operation_id):
        raise StateError("RLSTATE_INVALID", "operation id is required")
    for operation in data["operations"]:
        if operation["id"] != operation_id:
            continue
        if operation["fingerprint"] != fingerprint:
            raise StateError("RLSTATE_OPERATION_CONFLICT", "operation id was already used")
        return operation["receipt"]
    return None


def _commit_operation(
    state: Path,
    root: Path,
    reviews: Path,
    data: dict[str, Any],
    operation_id: str,
    fingerprint: str,
    receipt: dict[str, Any],
) -> dict[str, Any]:
    data["operations"].append({"id": operation_id, "fingerprint": fingerprint, "receipt": receipt})
    _atomic_write(state, root, reviews, data)
    return receipt


def _freeze_snapshot(
    source_arg: str | Path, root: Path, reviews: Path, loop_id: str, round_number: int,
    *, expected_digest: str,
) -> dict[str, Any]:
    source_raw = Path(source_arg)
    source = source_raw if source_raw.is_absolute() else root / source_raw
    source = _require_local_path(source, root, root)
    if not source.is_file() or _is_reparse(source):
        raise StateError("RLSTATE_PATH_ESCAPE", "artifact source must be a regular repository file")
    artifact_dir = _require_local_path(reviews / loop_id / "artifacts", root, reviews)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    artifact_dir = _require_local_path(artifact_dir, root, reviews)
    handle, temp_name = tempfile.mkstemp(prefix=f".round-{round_number}.", suffix=".tmp", dir=artifact_dir)
    temp = Path(temp_name)
    created_info = os.fstat(handle)
    try:
        temp = _require_open_identity(temp, handle, root, reviews)
        outgoing = os.fdopen(handle, "wb")
        handle = -1
        with outgoing, source.open("rb") as incoming:
            shutil.copyfileobj(incoming, outgoing)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        digest = _sha256(temp)
        if digest != expected_digest:
            raise StateError("RLSTATE_REVISION_MISMATCH", "source changed since operation fingerprinting")
        destination = _require_local_path(
            artifact_dir / f"round-{round_number}-{digest}.snapshot",
            root,
            reviews,
        )
        # Publish only to a vacant name. Never replace an immutable artifact,
        # even when a different writer succeeds after this operation staged it.
        temp = _require_local_path(temp, root, reviews)
        try:
            if os.name == "nt":
                # Windows rename refuses an existing destination; unlike POSIX
                # it does not require hard-link support for no-replace publish.
                os.rename(temp, destination)
            else:
                os.link(temp, destination)
        except FileExistsError:
            pass
        except OSError as exc:
            raise StateError(
                "RLSTATE_IMMUTABLE_PUBLICATION",
                "snapshot could not be published without replacement; original input retained",
            ) from exc
        try:
            destination = _require_local_path(destination, root, reviews)
            with destination.open("rb") as incumbent:
                _require_open_identity(destination, incumbent.fileno(), root, reviews)
                exact = hashlib.file_digest(incumbent, "sha256").hexdigest() == digest
                _require_open_identity(destination, incumbent.fileno(), root, reviews)
        except OSError as exc:
            raise StateError("RLSTATE_IMMUTABLE_PUBLICATION", "snapshot read-back unavailable") from exc
        if not exact:
            raise StateError("RLSTATE_INVALID", "snapshot destination collision; incumbent retained")
        _fsync_directory(artifact_dir)
        return {
            "kind": "snapshot",
            "revision": f"sha256:{digest}",
            "snapshot": _relative(destination, root),
            "source": _relative(source, root),
        }
    finally:
        if handle >= 0:
            os.close(handle)
        try:
            temp = _require_local_path(temp, root, reviews)
            current = temp.stat(follow_symlinks=False)
            if (current.st_dev, current.st_ino) == (created_info.st_dev, created_info.st_ino):
                temp.unlink()
        except FileNotFoundError:
            pass


def _freeze_git(revision_arg: str, root: Path) -> dict[str, Any]:
    result = _git_probe(root, "rev-parse", "--verify", f"{revision_arg}^{{commit}}")
    object_id = result.stdout.strip().casefold()
    if result.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40,64}", object_id):
        raise StateError("RLSTATE_INVALID", "git revision does not resolve to a commit")
    return {"kind": "git-commit", "revision": f"git:{object_id}"}


def _same_git_artifact_tree(prior_revision: str, revision: str, root: Path) -> bool:
    # Review content, not commit metadata. Resolve both immutable commit IDs
    # using the actual object trees; no new state fields or worktree snapshot.
    commits = (prior_revision.removeprefix("git:"), revision.removeprefix("git:"))
    if any(not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", oid) for oid in commits):
        raise StateError("RLSTATE_INVALID", "Git artifact commit identity is invalid")
    result = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(root), "rev-parse",
         *(f"{oid}^{{tree}}" for oid in commits)],
        text=True, capture_output=True, check=False,
    )
    trees = result.stdout.splitlines()
    if (result.returncode != 0 or len(trees) != 2
            or any(len(tree) != len(oid) or not re.fullmatch(r"[0-9a-f]+", tree)
                   for tree, oid in zip(trees, commits))):
        raise StateError("RLSTATE_REVISION_MISMATCH", "Git artifact tree comparison unavailable")
    return trees[0] == trees[1]


def _new_round(number: int, diff: str, artifact: dict[str, Any], *, prior: dict[str, Any] | None = None, affected_lanes: tuple[str, ...] | None = None) -> dict[str, Any]:
    revision = artifact["revision"]
    rnd = {
        "round": number,
        "phase": "admitted",
        "diff": diff,
        "artifact": artifact,
        **{
            lane: {
                "attempt_id": _attempt_id(lane, number),
                "artifact_revision": revision,
                "state": "admitted",
            }
            for lane in LANES
        },
        "lane_failures": [],
        "evidence": [],
    }
    if affected_lanes is None:
        return rnd
    if prior is None:
        raise StateError("RLSTATE_INVALID", "delta round requires a source round")
    source_revision = prior["artifact"]["revision"]
    affected = set(affected_lanes)
    rnd["coverage"] = {
        "mode": "delta",
        "affected_lanes": list(affected_lanes),
        "source_round": prior["round"],
        "source_revision": source_revision,
    }
    for lane in LANES:
        if lane not in affected:
            rnd[lane] = {
                "state": "retained",
                "applies_to_revision": revision,
                "retained_from": {
                    "round": prior["round"],
                    "artifact_revision": source_revision,
                },
            }
    return rnd


def _round(data: dict[str, Any], number: int) -> dict[str, Any]:
    if number < 1 or number > len(data["rounds"]):
        raise StateError("RLSTATE_INVALID", f"round={number} does not exist")
    return data["rounds"][number - 1]


def _resolved_lane(data: dict[str, Any], rnd: dict[str, Any], lane: str) -> dict[str, Any]:
    block = _effective_lane(data["rounds"], rnd["round"] - 1, lane)
    if block is None:
        raise StateError("RLSTATE_INVALID", f"round={rnd['round']} lane={lane} retention is invalid")
    return block


def _attempt(rnd: dict[str, Any], lane: str, attempt_id: str) -> dict[str, Any]:
    if lane not in LANES:
        raise StateError("RLSTATE_ATTEMPT_MISMATCH", "lane is invalid")
    block = rnd[lane]
    if block.get("state") == "retained":
        raise StateError("RLSTATE_ATTEMPT_MISMATCH", f"round={rnd['round']} lane={lane} is retained")
    if block["attempt_id"] != attempt_id:
        raise StateError("RLSTATE_ATTEMPT_MISMATCH", f"round={rnd['round']} lane={lane}")
    return block


def _mutate(args: argparse.Namespace, command: str, payload: dict[str, Any], transition: Callable[[dict[str, Any], Path, Path, Path], dict[str, Any]]) -> dict[str, Any]:
    root, reviews, state = _state_context(args.state)
    _require_local_path(state.parent, root, reviews)
    state.parent.mkdir(parents=True, exist_ok=True)
    state = _require_local_path(state, root, reviews)
    with _lock_loop_state(state, root, reviews):
        _recover_owned_resources(state, root, reviews, allow_absent=False)
        data = _load_v2(state, root, reviews)
        fingerprint = _fingerprint(command, payload)
        replay = _operation(data, args.operation_id, fingerprint)
        if replay is not None:
            return replay
        if data["status"] != "running":
            raise StateError("RLSTATE_INVALID", "terminal review-loop state is immutable")
        _verify_artifacts(data, root)
        receipt = transition(data, root, reviews, state)
        return _commit_operation(
            state,
            root,
            reviews,
            data,
            args.operation_id,
            fingerprint,
            receipt,
        )


def command_begin(args: argparse.Namespace) -> dict[str, Any]:
    root, reviews, state = _state_context(args.state)
    if not PORTABLE_ID.fullmatch(args.loop_id or ""):
        raise StateError("RLSTATE_INVALID", "loop id is not portable")
    expected_parent = reviews / args.loop_id
    if state.parent.absolute() != expected_parent.absolute():
        raise StateError("RLSTATE_PATH_ESCAPE", "state must belong to its loop directory")
    anchors = {
        "objective": _read_input(args.objective_file, "objective"),
        "scope": _read_input(args.scope_file, "scope"),
        "runtime_root": _read_input(args.runtime_root_file, "runtime_root"),
        "diff": _read_input(args.diff_file, "diff"),
    }
    source_identity = (
        {"artifact_file": _sha256(Path(args.artifact_file))}
        if args.artifact_file else {"git_revision": args.git_revision}
    )
    fingerprint = _fingerprint("begin", {"loop_id": args.loop_id, **anchors, **source_identity})
    _require_local_path(state.parent, root, reviews)
    state.parent.mkdir(parents=True, exist_ok=True)
    state = _require_local_path(state, root, reviews)
    with _lock_loop_state(state, root, reviews):
        _recover_owned_resources(state, root, reviews, allow_absent=True)
        if state.exists():
            data = _load_v2(state, root, reviews)
            replay = _operation(data, args.operation_id, fingerprint)
            if replay is not None:
                return replay
            raise StateError("RLSTATE_OPERATION_CONFLICT", "state already exists")
        if args.artifact_file:
            artifact = _freeze_snapshot(
                args.artifact_file, root, reviews, args.loop_id, 1,
                expected_digest=source_identity["artifact_file"],
            )
        else:
            artifact = _freeze_git(args.git_revision, root)
        rnd = _new_round(1, anchors.pop("diff"), artifact)
        data = {
            "schema_version": 2,
            "loop_id": args.loop_id,
            **anchors,
            "status": "running",
            "operations": [],
            "rounds": [rnd],
        }
        receipt = _receipt(
            "begin", root, state, data, rnd,
            attempts={lane: rnd[lane]["attempt_id"] for lane in LANES},
        )
        return _commit_operation(
            state,
            root,
            reviews,
            data,
            args.operation_id,
            fingerprint,
            receipt,
        )



def command_mark_running(args: argparse.Namespace) -> dict[str, Any]:
    payload = {"round": args.round, "lane": args.lane, "attempt_id": args.attempt_id}
    def transition(data: dict[str, Any], root: Path, _reviews: Path, state: Path) -> dict[str, Any]:
        rnd = _round(data, args.round)
        block = _attempt(rnd, args.lane, args.attempt_id)
        if block["state"] != "admitted":
            raise StateError("RLSTATE_INVALID", "only an admitted attempt may start")
        block["state"] = "running"
        rnd["phase"] = "collecting"
        return _receipt("mark-running", root, state, data, rnd, lane=args.lane, attempt_id=args.attempt_id)
    return _mutate(args, "mark-running", payload, transition)


def command_record_result(args: argparse.Namespace) -> dict[str, Any]:
    try:
        result_text = Path(args.result_file).read_text(encoding="utf-8")
    except OSError as exc:
        raise StateError("RLSTATE_INVALID", "result JSON is unreadable or invalid") from exc
    result, parse_error = _decode_bounded_json(result_text)
    if parse_error is not None:
        detail = (
            "result JSON nesting exceeds the supported limit"
            if parse_error == "JSON nesting exceeds the supported limit"
            else "result JSON is unreadable or invalid"
        )
        raise StateError("RLSTATE_INVALID", detail)
    payload = {"round": args.round, "lane": args.lane, "attempt_id": args.attempt_id, "artifact_revision": args.artifact_revision, "result": result}
    def transition(data: dict[str, Any], root: Path, _reviews: Path, state: Path) -> dict[str, Any]:
        rnd = _round(data, args.round)
        if args.artifact_revision != rnd["artifact"]["revision"]:
            raise StateError("RLSTATE_REVISION_MISMATCH", f"round={args.round} lane={args.lane} attempt={args.attempt_id}")
        block = _attempt(rnd, args.lane, args.attempt_id)
        if block["state"] not in {"admitted", "running"} or not isinstance(result, dict):
            raise StateError("RLSTATE_INVALID", "result cannot be recorded for this attempt")
        if any(
            item.get("lane") == args.lane and item.get("attempt_id") == args.attempt_id
            for item in rnd["lane_failures"]
            if isinstance(item, dict)
        ):
            raise StateError("RLSTATE_INVALID", "failed attempt cannot later record a result")
        allowed = VERDICT_RESULT_FIELDS if args.lane in VERDICT_LANES else SCOUT_RESULT_FIELDS
        if set(result) - allowed:
            raise StateError("RLSTATE_INVALID", "result has unexpected fields")
        block.update(result)
        block["state"] = "complete"
        rnd["phase"] = "collecting"
        errors = validate_v2(data)
        if errors:
            raise StateError("RLSTATE_INVALID", errors[0])
        return _receipt("record-result", root, state, data, rnd, lane=args.lane, attempt_id=args.attempt_id)
    return _mutate(args, "record-result", payload, transition)


def command_record_failure(args: argparse.Namespace) -> dict[str, Any]:
    payload = {"round": args.round, "lane": args.lane, "attempt_id": args.attempt_id, "artifact_revision": args.artifact_revision, "failure": args.failure}
    def transition(data: dict[str, Any], root: Path, _reviews: Path, state: Path) -> dict[str, Any]:
        rnd = _round(data, args.round)
        if args.artifact_revision != rnd["artifact"]["revision"]:
            raise StateError("RLSTATE_REVISION_MISMATCH", f"round={args.round} lane={args.lane} attempt={args.attempt_id}")
        block = _attempt(rnd, args.lane, args.attempt_id)
        if block["state"] not in {"admitted", "running"}:
            raise StateError("RLSTATE_INVALID", "completed attempt cannot become a failure")
        if any(item["attempt_id"] == args.attempt_id for item in rnd["lane_failures"]):
            raise StateError("RLSTATE_INVALID", "failure is already recorded")
        rnd["lane_failures"].append({
            "lane": args.lane, "attempt_id": args.attempt_id,
            "artifact_revision": args.artifact_revision, "failure": args.failure,
        })
        rnd["phase"] = "collecting"
        return _receipt("record-failure", root, state, data, rnd, lane=args.lane, attempt_id=args.attempt_id)
    return _mutate(args, "record-failure", payload, transition)


def command_admit_retry(args: argparse.Namespace) -> dict[str, Any]:
    payload = {"round": args.round, "lane": args.lane, "failed_attempt_id": args.failed_attempt_id}
    def transition(data: dict[str, Any], root: Path, _reviews: Path, state: Path) -> dict[str, Any]:
        rnd = _round(data, args.round)
        failure = next((item for item in rnd["lane_failures"] if item["lane"] == args.lane and item["attempt_id"] == args.failed_attempt_id), None)
        if failure is None or "redispatched_as" in failure:
            raise StateError("RLSTATE_ATTEMPT_MISMATCH", "failed attempt is absent or already retried")
        if rnd[args.lane]["attempt_id"] != args.failed_attempt_id:
            raise StateError("RLSTATE_ATTEMPT_MISMATCH", "failed attempt is no longer current")
        chain_errors, _attempts, edge_count = _analyze_lane_retry_chain(
            rnd, args.lane
        )
        if chain_errors:
            raise StateError("RLSTATE_INVALID", chain_errors[0])
        if edge_count >= RETRY_EDGE_CAP:
            raise StateError(
                "RLSTATE_RETRY_BUDGET_EXHAUSTED",
                f"retry edge cap {RETRY_EDGE_CAP} reached",
            )
        attempt_id = _attempt_id(args.lane, args.round)
        revision = rnd["artifact"]["revision"]
        rnd[args.lane] = {"attempt_id": attempt_id, "artifact_revision": revision, "state": "admitted"}
        failure["redispatched_as"] = attempt_id
        return _receipt("admit-retry", root, state, data, rnd, lane=args.lane, attempt_id=attempt_id)
    return _mutate(args, "admit-retry", payload, transition)


def command_complete_round(args: argparse.Namespace) -> dict[str, Any]:
    payload = {"round": args.round}
    def transition(data: dict[str, Any], root: Path, _reviews: Path, state: Path) -> dict[str, Any]:
        rnd = _round(data, args.round)
        if any(_resolved_lane(data, rnd, lane)["state"] != "complete" for lane in LANES):
            raise StateError("RLSTATE_UNRESOLVED_FAILURE", "not every lane has a substantive result")
        if any(not _nonempty(item.get("redispatched_as")) for item in rnd["lane_failures"]):
            raise StateError("RLSTATE_UNRESOLVED_FAILURE", "failed lane lacks a successful retry")
        rnd["phase"] = "complete"
        return _receipt("complete-round", root, state, data, rnd)
    return _mutate(args, "complete-round", payload, transition)


def command_next_round(args: argparse.Namespace) -> dict[str, Any]:
    diff = _read_input(args.diff_file, "diff")
    requested = tuple(lane for lane in LANES if lane in args.affected_lane)
    if len(args.affected_lane) != len(requested) or len(requested) == len(LANES):
        raise StateError("RLSTATE_INVALID", "affected lanes must be a unique non-empty strict subset")
    source_identity = {"artifact_file": _sha256(Path(args.artifact_file))} if args.artifact_file else {"git_revision": args.git_revision}
    payload = {"diff": diff, **source_identity}
    if requested:
        payload["affected_lanes"] = list(requested)

    def transition(data: dict[str, Any], root: Path, reviews: Path, state: Path) -> dict[str, Any]:
        prior = data["rounds"][-1]
        if prior["phase"] != "complete":
            raise StateError("RLSTATE_INVALID", "next round requires a complete round")
        number = len(data["rounds"]) + 1
        if number > REVIEW_LOOP_ROUND_CAP:
            raise StateError("RLSTATE_INVALID", "round cap exceeded")
        if args.artifact_file:
            # Compare the already fingerprinted bytes before staging any file.
            revision = "sha256:" + source_identity["artifact_file"]
        else:
            artifact = _freeze_git(args.git_revision, root)
            revision = artifact["revision"]
        if revision == prior["artifact"]["revision"]:
            raise StateError("RLSTATE_INVALID", "next round requires a changed artifact revision")
        if (not args.artifact_file and prior["artifact"]["kind"] == "git-commit"
                and _same_git_artifact_tree(prior["artifact"]["revision"], revision, root)):
            raise StateError("RLSTATE_INVALID", "next round requires a changed artifact revision; identical Git tree")
        if requested:
            _verify_current_verdict_closures(data, root, prior["round"] - 1,
                                             tuple(lane for lane in VERDICT_LANES if lane not in requested))
        if args.artifact_file:
            artifact = _freeze_snapshot(
                args.artifact_file, root, reviews, data["loop_id"], number,
                expected_digest=source_identity["artifact_file"],
            )
        rnd = _new_round(number, diff, artifact, prior=prior if requested else None, affected_lanes=requested or None)
        data["rounds"].append(rnd)
        errors = validate_v2(data)
        if errors:
            raise StateError("RLSTATE_INVALID", errors[0])
        extra: dict[str, Any] = {"attempts": {lane: rnd[lane]["attempt_id"] for lane in LANES if rnd[lane]["state"] != "retained"}}
        if "coverage" in rnd:
            extra["coverage"] = rnd["coverage"]
        return _receipt("next-round", root, state, data, rnd, **extra)
    return _mutate(args, "next-round", payload, transition)



def command_close(args: argparse.Namespace) -> dict[str, Any]:
    payload = {"outcome": args.outcome}
    selected_stop = {key: getattr(args, key, None) for key in ("round", "artifact_revision", "reason")}
    if any(value is not None for value in selected_stop.values()):
        if type(selected_stop["round"]) is not int or not _nonempty(selected_stop["artifact_revision"]) or not _nonempty(selected_stop["reason"]):
            raise StateError("RLSTATE_INVALID", "unstarted close requires round, artifact revision, and reason")
        payload.update(selected_stop)
    def transition(data: dict[str, Any], root: Path, _reviews: Path, state: Path) -> dict[str, Any]:
        rnd = data["rounds"][-1]
        if "round" in payload:
            if args.outcome not in {"drift", "deadlock"}:
                raise StateError("RLSTATE_INVALID", "unstarted close cannot converge")
            if selected_stop["round"] != rnd["round"] or selected_stop["artifact_revision"] != rnd["artifact"]["revision"]:
                raise StateError("RLSTATE_REVISION_MISMATCH", "unstarted close target differs from the latest round")
            errors = _unstarted_round_errors(data, rnd, data["operations"])
            if errors:
                raise StateError("RLSTATE_INVALID", errors[0])
            data["status"] = args.outcome
            return _receipt("close", root, state, data, rnd, outcome=args.outcome, unstarted={
                "reason": selected_stop["reason"],
                "attempts": {lane: rnd[lane]["attempt_id"] for lane in LANES if rnd[lane]["state"] != "retained"},
            })
        if rnd["phase"] != "complete":
            raise StateError("RLSTATE_INVALID", "terminal outcome requires a complete round")
        if args.outcome == "converged":
            _verify_current_verdict_closures(data, root, rnd["round"] - 1)
            if any(effective_verdict(data, rnd["round"] - 1, lane) != "PASS" for lane in VERDICT_LANES):
                raise StateError("RLSTATE_INVALID", "converged requires a complete PASS round")
            scout = effective_scout_reconciliation(data, rnd["round"] - 1)
            if not _scout_reconciled(scout):
                raise StateError("RLSTATE_INVALID", "scout findings remain unreconciled")
        elif not any(effective_verdict(data, rnd["round"] - 1, lane) == "REVISE" for lane in VERDICT_LANES):
            raise StateError("RLSTATE_INVALID", f"{args.outcome} requires a complete REVISE round")
        data["status"] = args.outcome
        return _receipt("close", root, state, data, rnd, outcome=args.outcome)
    receipt = _mutate(args, "close", payload, transition)
    if "round" in payload:
        stop = receipt.get("unstarted")
        if (
            not isinstance(stop, dict)
            or stop.get("reason") != selected_stop["reason"]
            or receipt.get("round") != selected_stop["round"]
            or receipt.get("artifact_revision") != selected_stop["artifact_revision"]
            or receipt.get("outcome") != args.outcome
        ):
            raise StateError("RLSTATE_INVALID", "unstarted close replay lacks its bound receipt")
    return receipt


def command_amend_scout_reconciliation(args: argparse.Namespace) -> dict[str, Any]:
    text = Path(args.metadata_file).read_text(encoding="utf-8")
    metadata, error = _decode_bounded_json(text)
    if error:
        raise StateError("RLSTATE_RECONCILIATION_INVALID", error)
    payload = {"round": args.round, "attempt_id": args.attempt_id, "artifact_revision": args.artifact_revision, "metadata": metadata}
    def transition(data: dict[str, Any], root: Path, _reviews: Path, state: Path) -> dict[str, Any]:
        rnd = _round(data, args.round)
        if rnd is not data["rounds"][-1] or rnd["phase"] != "complete" or rnd["scout"]["state"] != "complete":
            raise StateError("RLSTATE_INVALID", "scout amendment requires latest complete round and direct complete scout")
        block = _attempt(rnd, "scout", args.attempt_id)
        if args.artifact_revision != rnd["artifact"]["revision"]:
            raise StateError("RLSTATE_REVISION_MISMATCH", "scout amendment revision differs from original target")
        errors = _scout_metadata_errors(metadata, block)
        if errors:
            raise StateError("RLSTATE_RECONCILIATION_INVALID", errors[0])
        if metadata["scout_result_sha256"] != _value_sha256(block):
            raise StateError("RLSTATE_RESULT_PREIMAGE_MISMATCH", "original complete scout digest differs")
        head = rnd.get("scout_reconciliation_amendment", {}).get("operation_id")
        if metadata["expected_head"] != head:
            raise StateError("RLSTATE_RECONCILIATION_HEAD_MISMATCH", "expected head differs from current amendment")
        amendment = {
            "version": metadata["version"], "attempt_id": args.attempt_id,
            "scout_result_sha256": metadata["scout_result_sha256"], "previous_operation_id": head,
            "links": metadata["links"], "evidence": metadata["evidence"],
            "execution_path": "helper", "source": "review_loop_state.py",
        }
        if metadata["version"] == 2:
            amendment["reconciliation"] = metadata["reconciliation"]
        rnd["scout_reconciliation_amendment"] = {"operation_id": args.operation_id}
        return _receipt("amend-scout-reconciliation", root, state, data, rnd, amendment=amendment)
    return _mutate(args, "amend-scout-reconciliation", payload, transition)



VERDICT_CLOSURE_METADATA_FIELDS = {
    "version", "original_result_sha256", "expected_head", "work_item",
    "target_run_id", "closer_run_id", "ledger_lane", "evidence", "source_binding",
}
VERDICT_CLOSURE_FIELDS = (VERDICT_CLOSURE_METADATA_FIELDS - {"expected_head"}) | {
    "attempt_id", "previous_operation_id", "target_line_sha256",
    "closer_line_sha256", "execution_path", "source", "original_result_source_sha256",
    "target_report_sha256", "reviewer_report_sha256",
}


def _verdict_closure_metadata_errors(metadata: Any) -> list[str]:
    if not isinstance(metadata, dict) or set(metadata) != VERDICT_CLOSURE_METADATA_FIELDS:
        return ["closure metadata: exact required fields differ"]
    errors = []
    if type(metadata["version"]) is not int or metadata["version"] != 2:
        errors.append("closure metadata: version must be 2 with actual source binding")
    if not isinstance(metadata["original_result_sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", metadata["original_result_sha256"]):
        errors.append("closure metadata: original result digest required")
    if metadata["expected_head"] is not None and not _nonempty(metadata["expected_head"]):
        errors.append("closure metadata: invalid predecessor")
    for field in ("target_run_id", "closer_run_id", "ledger_lane", "evidence"):
        if not _nonempty(metadata[field]):
            errors.append(f"closure metadata: {field} required")
    path = metadata["work_item"]
    if (not isinstance(path, str) or "\\" in path or ":" in path
            or not path.startswith("work-items/")
            or any(part in ("", ".", "..") for part in path.split("/"))):
        errors.append("closure metadata: relative canonical work item required")
    if metadata["target_run_id"] == metadata["closer_run_id"]:
        errors.append("closure metadata: replacement must be a distinct review")
    try:
        binding = _ledger_closure_owner().parse_review_loop_receiving_binding_v1(metadata["source_binding"])
        if binding["proof"]["bindingEvidence"]["angle"]["value"] != metadata["ledger_lane"]:
            errors.append("closure metadata: intended angle differs from source-bound receiving")
    except (ValueError, TypeError, KeyError) as exc:
        errors.append(str(exc))
    return errors


def _ledger_closure_owner():
    """Consume the existing closure owner, not an alternate review authority."""
    import importlib.util
    name = "_orche_review_loop_ledger_closure"
    path = Path(__file__).with_name("validate-work-item-state.py")
    module = sys.modules.get(name)
    if module is None or Path(module.__file__).resolve() != path.resolve():
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise StateError("RLSTATE_CLOSURE_UNQUALIFIED", "existing ledger owner is unavailable")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return module


def _qualify_ledger_closure(root: Path, metadata: dict[str, Any], revision: str, *,
                            data, round_number, lane, attempt_id, initial_receiving=True) -> dict[str, str]:
    """Require an actual current owner-qualified PASS relation for this frozen target."""
    from dataclasses import replace
    owner = _ledger_closure_owner()
    item = _require_local_path(root / metadata["work_item"], root, root / "work-items")
    selected = (item / "agent-runs.jsonl").relative_to(root).as_posix()
    context = owner.load_effective_ledger_view(root, item, selected)
    errors = list(context.observation.diagnostics)
    validity = owner.derive_event_validity(context.rows, item, errors, context=context)
    if len(validity) != len(context.rows):
        raise StateError("RLSTATE_CLOSURE_UNQUALIFIED", "ledger qualification cardinality differs")
    positions = {}
    for key in ("target_run_id", "closer_run_id"):
        found = [i for i, row in enumerate(context.rows) if isinstance(row.event.get("runId"), str)
                 and row.event["runId"].casefold() == metadata[key].casefold()]
        if len(found) != 1:
            raise StateError("RLSTATE_CLOSURE_UNQUALIFIED", f"unique {key} not found")
        positions[key] = found[0]
    target_pos, closer_pos = positions["target_run_id"], positions["closer_run_id"]
    target, closer = context.rows[target_pos].event, context.rows[closer_pos].event
    for event in (target, closer):
        launch_id = event.get("launchRunId")
        if isinstance(launch_id, str) and sum(
                isinstance(row.event.get("runId"), str)
                and row.event["runId"].casefold() == launch_id.casefold() for row in context.rows) != 1:
            raise StateError("RLSTATE_CLOSURE_UNQUALIFIED", "selected launch identity is ambiguous")
    if (target_pos >= closer_pos
            or target.get("gate") != "REVISE" or closer.get("gate") != "PASS"
            or target.get("runId") != metadata["target_run_id"]
            or closer.get("runId") != metadata["closer_run_id"]
            or not validity[target_pos].authority.artifact_evidence_eligible
            or not validity[target_pos].authority.revise_target_eligible
            or not validity[closer_pos].authority.closer_eligible
            or metadata["target_run_id"] not in closer.get("closesRunIds", [])):
        raise StateError("RLSTATE_CLOSURE_UNQUALIFIED", errors[0] if errors else "target, revision, angle or authority differs")
    # Restrict existing authority to this closer; a different PASS must not win.
    restricted = tuple(replace(entry, authority=replace(entry.authority, closer_eligible=False))
                       if pos != closer_pos else entry for pos, entry in enumerate(validity))
    closed_relations = {}
    owner.validate_closure(context.rows, errors, validity=restricted, context=context,
                           closed_relations_out=closed_relations)
    if closed_relations.get(metadata["target_run_id"]) != metadata["closer_run_id"]:
        raise StateError("RLSTATE_CLOSURE_UNQUALIFIED", errors[0] if errors else "original obligation remains open")
    try:
        sources = owner.qualify_review_loop_receiving_sources_v1(
            metadata["source_binding"], state=data, round_number=round_number, lane=lane,
            attempt_id=attempt_id, artifact_revision=revision, item=item, rows=context.rows,
            validity=validity, target_pos=target_pos, reviewer_pos=closer_pos,
            initial_receiving=initial_receiving)
        final_errors = []
        owner.validate_closure(context.rows, final_errors, validity=restricted, context=context,
                               closed_relations_out=closed_relations)
        if closed_relations.get(metadata["target_run_id"]) != metadata["closer_run_id"]:
            raise ValueError("selected ledger closure changed during source receiving")
    except (ValueError, TypeError, KeyError, RuntimeError) as exc:
        raise StateError("RLSTATE_CLOSURE_UNQUALIFIED", str(exc)) from exc
    return {
        "target_line_sha256": context.rows[target_pos].raw_line_sha256,
        "closer_line_sha256": context.rows[closer_pos].raw_line_sha256,
        **sources,
    }


def _verdict_closure_history(data: dict[str, Any]):
    heads, head_ids, seen_closers, errors = {}, {}, {}, []
    rounds, operations = data.get("rounds"), data.get("operations")
    if not isinstance(rounds, list) or not isinstance(operations, list):
        return heads, errors
    admitted_round, closed = 0, False
    for operation in operations:
        if not isinstance(operation, dict) or not isinstance(operation.get("receipt"), dict):
            continue
        receipt = operation["receipt"]
        if isinstance(receipt.get("command"), str) and receipt["command"] in {"begin", "next-round"} and type(receipt.get("round")) is int:
            admitted_round = max(admitted_round, receipt["round"])
        if receipt.get("command") == "close":
            closed = True
        if receipt.get("command") != "receive-verdict-closure" and "verdict_closure" not in receipt:
            continue
        number, lane = receipt.get("round"), receipt.get("lane")
        label = f"verdict closure {operation.get('id')}"
        if (type(number) is not int or not 1 <= number <= len(rounds)
                or lane not in VERDICT_LANES or not isinstance(rounds[number - 1], dict)):
            errors.append(f"{label}: invalid target")
            continue
        rnd, closure = rounds[number - 1], receipt.get("verdict_closure")
        block = rnd.get(lane)
        if (receipt.get("command") != "receive-verdict-closure"
                or set(receipt) != {"event", "command", "state", "loop_id", "round", "artifact_revision", "lane", "verdict_closure"}
                or not isinstance(closure, dict) or set(closure) != VERDICT_CLOSURE_FIELDS
                or rnd.get("phase") != "complete" or not isinstance(block, dict)
                or block.get("state") != "complete" or block.get("verdict") != "REVISE"):
            errors.append(f"{label}: completed original REVISE and typed closure required")
            continue
        key = (number, lane)
        metadata = {field: closure[field] for field in VERDICT_CLOSURE_METADATA_FIELDS - {"expected_head"}}
        metadata["expected_head"] = closure["previous_operation_id"]
        metadata_errors = _verdict_closure_metadata_errors(metadata)
        if metadata_errors:
            errors.extend(f"{label}: {e}" for e in metadata_errors)
            continue
        if (closed or number < admitted_round or receipt.get("event") != RECEIPT_EVENT
                or closure["execution_path"] != "helper" or closure["source"] != "review_loop_state.py"
                or receipt.get("loop_id") != data.get("loop_id")
                or receipt.get("artifact_revision") != block.get("artifact_revision")
                or closure["attempt_id"] != block.get("attempt_id")
                or closure["original_result_sha256"] != _value_sha256(block)
                or closure["previous_operation_id"] != head_ids.get(key)):
            errors.append(f"{label}: identity, provenance or predecessor differs")
        for field in ("target_line_sha256", "closer_line_sha256", "original_result_source_sha256",
                      "target_report_sha256", "reviewer_report_sha256"):
            if not isinstance(closure[field], str) or not re.fullmatch(r"[0-9a-f]{64}", closure[field]):
                errors.append(f"{label}: invalid ledger preimage")
        previous = heads.get(key)
        if previous and any(closure[field] != previous[field] for field in
                            ("work_item", "target_run_id", "ledger_lane", "target_line_sha256")):
            errors.append(f"{label}: original obligation binding changed")
        if closure["source_binding"]["loop"] != {
            "loopId": data.get("loop_id"), "round": number, "lane": lane,
            "attemptId": block.get("attempt_id"), "artifactRevision": block.get("artifact_revision")
        }:
            errors.append(f"{label}: original source-bound loop differs")
        seen = seen_closers.setdefault(key, set())
        if closure["closer_run_id"] in seen and previous is not None and (
            closure["source_binding"] == previous["source_binding"]
            and closure["evidence"] == previous["evidence"]
        ):
            errors.append(f"{label}: duplicate receiving has no new source evidence")
        seen.add(closure["closer_run_id"])
        chain_errors, _attempts, retry_edges = _analyze_lane_retry_chain(rnd, lane)
        if chain_errors or retry_edges + len(seen) > RETRY_EDGE_CAP:
            errors.append(f"{label}: existing retry/review budget exhausted or invalid")
        payload = {"round": number, "lane": lane, "attempt_id": closure["attempt_id"],
                   "artifact_revision": receipt.get("artifact_revision"), "metadata": metadata}
        if operation.get("fingerprint") != _fingerprint("receive-verdict-closure", payload):
            errors.append(f"{label}: payload fingerprint mismatch")
        head_ids[key], heads[key] = operation.get("id"), closure
    for number, rnd in enumerate(rounds, 1):
        if not isinstance(rnd, dict):
            continue
        refs = rnd.get("verdict_closures", {})
        if not isinstance(refs, dict) or set(refs) - set(VERDICT_LANES):
            errors.append(f"round {number}: invalid verdict closure heads")
            continue
        for lane in VERDICT_LANES:
            key = (number, lane)
            if key in heads or lane in refs:
                if refs.get(lane) != {"operation_id": head_ids.get(key)} or key not in heads:
                    errors.append(f"round {number}: dangling or nonlatest verdict closure head")
    return ({} if errors else heads), errors


def effective_verdict(data: dict[str, Any], round_index: int, lane: str, *, heads=None) -> str | None:
    """Effective structural view; current acceptance still uses the ledger owner."""
    block = _effective_lane(data["rounds"], round_index, lane)
    if block is None or lane not in VERDICT_LANES:
        return None
    if heads is None:
        heads, errors = _verdict_closure_history(data)
        if errors:
            raise StateError("RLSTATE_CLOSURE_INVALID", errors[0])
    origin = next((n for n, rnd in enumerate(data["rounds"], 1) if rnd.get(lane) is block), None)
    return "PASS" if (origin, lane) in heads else block.get("verdict")


def _verify_current_verdict_closures(data: dict[str, Any], root: Path, round_index: int, lanes=VERDICT_LANES):
    heads, errors = _verdict_closure_history(data)
    if errors:
        raise StateError("RLSTATE_CLOSURE_INVALID", errors[0])
    for lane in lanes:
        block = _effective_lane(data["rounds"], round_index, lane)
        origin = next((n for n, rnd in enumerate(data["rounds"], 1) if rnd.get(lane) is block), None)
        closure = heads.get((origin, lane))
        if closure is not None:
            observed = _qualify_ledger_closure(
                root, closure, block["artifact_revision"], data=data, round_number=origin,
                lane=lane, attempt_id=block["attempt_id"], initial_receiving=False)
            if any(observed[field] != closure[field] for field in observed):
                raise StateError("RLSTATE_CLOSURE_UNQUALIFIED", "accepted review source changed")


def command_receive_verdict_closure(args: argparse.Namespace) -> dict[str, Any]:
    metadata, error = _decode_bounded_json(Path(args.metadata_file).read_text(encoding="utf-8"))
    errors = [error] if error else _verdict_closure_metadata_errors(metadata)
    if errors:
        raise StateError("RLSTATE_CLOSURE_INVALID", errors[0])
    payload = {"round": args.round, "lane": args.lane, "attempt_id": args.attempt_id,
               "artifact_revision": args.artifact_revision, "metadata": metadata}
    def transition(data, root, _reviews, state):
        rnd = _round(data, args.round)
        block = _attempt(rnd, args.lane, args.attempt_id)
        if (rnd is not data["rounds"][-1] or rnd["phase"] != "complete"
                or args.lane not in VERDICT_LANES or block.get("state") != "complete"
                or block.get("verdict") != "REVISE"):
            raise StateError("RLSTATE_CLOSURE_INVALID", "latest complete direct REVISE required")
        if args.artifact_revision != rnd["artifact"]["revision"]:
            raise StateError("RLSTATE_REVISION_MISMATCH", "closure frozen target differs")
        if metadata["original_result_sha256"] != _value_sha256(block):
            raise StateError("RLSTATE_RESULT_PREIMAGE_MISMATCH", "original verdict differs")
        head = rnd.get("verdict_closures", {}).get(args.lane, {}).get("operation_id")
        if metadata["expected_head"] != head:
            raise StateError("RLSTATE_CLOSURE_INVALID", "closure predecessor differs")
        observed = _qualify_ledger_closure(
            root, metadata, args.artifact_revision, data=data, round_number=args.round,
            lane=args.lane, attempt_id=args.attempt_id)
        closure = {key: value for key, value in metadata.items() if key != "expected_head"}
        closure.update(attempt_id=args.attempt_id, previous_operation_id=head, **observed,
                       execution_path="helper", source="review_loop_state.py")
        rnd.setdefault("verdict_closures", {})[args.lane] = {"operation_id": args.operation_id}
        return _receipt("receive-verdict-closure", root, state, data, rnd, lane=args.lane,
                        verdict_closure=closure)
    return _mutate(args, "receive-verdict-closure", payload, transition)


def _recorded_review(data: dict[str, Any]) -> dict[str, str | int]:
    """Display only the latest recorded V2 round, not proof of current acceptance."""
    rounds = data["rounds"]
    return {"status": data["status"], "round": len(rounds), "artifact_revision": rounds[-1]["artifact"]["revision"]}


def command_validate(args: argparse.Namespace) -> dict[str, Any]:
    root, reviews, state = _state_context(args.state)
    state = _require_local_path(state, root, reviews)
    data, error = load_ledger(state)
    if error:
        raise StateError("RLSTATE_INVALID", error)
    errors, is_v2 = validate_record(data, cap=args.cap, require_v2=args.require_v2, require_terminal=args.require_terminal)
    if errors:
        failure = errors[0] if errors[0].startswith("RLSTATE_") else "RLSTATE_INVALID"
        raise StateError(failure, errors[0] if failure == "RLSTATE_INVALID" else "")
    if not is_v2:
        print("RLSTATE_V1_READ_ONLY", file=sys.stderr)
    receipt = {"event": RECEIPT_EVENT if is_v2 else "RLSTATE_V1_READ_ONLY", "command": "validate", "valid": True, "schema_version": 2 if is_v2 else 1}
    if is_v2:
        receipt["recorded_review"] = _recorded_review(data)
    verify_convergence = is_v2 and args.require_terminal and data["status"] == "converged"
    if is_v2 and any("verdict_closures" in rnd for rnd in data["rounds"]):
        if verify_convergence:
            _verify_current_verdict_closures(data, root, len(data["rounds"]) - 1)
        receipt["effective_verdicts"] = {lane: effective_verdict(data, len(data["rounds"]) - 1, lane) for lane in VERDICT_LANES}
    if verify_convergence:
        _verify_artifacts(data, root)
    return receipt


def _write_migration_backup(backup: Path, original: bytes, root: Path, reviews: Path) -> None:
    # The final file is immutable. Failure (including unsuccessful exclusive
    # creation) must not authorize cleanup of this pathname.
    if backup.exists():
        raise StateError("RLSTATE_OPERATION_CONFLICT", "migration backup already exists")
    backup = _require_local_path(backup, root, reviews)
    try:
        descriptor = os.open(
            backup,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0),
            0o600,
        )
    except FileExistsError as exc:
        _require_local_path(backup, root, reviews)
        raise StateError(
            "RLSTATE_OPERATION_CONFLICT", "migration backup already exists"
        ) from exc
    try:
        backup = _require_open_identity(backup, descriptor, root, reviews)
    except BaseException:
        os.close(descriptor)
        raise
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(original)
        stream.flush()
        os.fsync(stream.fileno())
    _fsync_directory(backup.parent)


def command_migrate_v1(args: argparse.Namespace) -> dict[str, Any]:
    root, reviews, state = _state_context(args.state)
    _require_local_path(state.parent, root, reviews)
    state.parent.mkdir(parents=True, exist_ok=True)
    state = _require_local_path(state, root, reviews)
    with _lock_loop_state(state, root, reviews):
        _recover_owned_resources(state, root, reviews, allow_absent=False)
        state = _require_local_path(state, root, reviews)
        original = state.read_bytes()
        try:
            data = json.loads(original.decode("utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise StateError("RLSTATE_INVALID", "V1 JSON is unreadable") from exc
        if isinstance(data, dict) and data.get("schema_version") == 2:
            fingerprint = _fingerprint("migrate-v1", {"round_revision": args.round_revision})
            replay = _operation(data, args.operation_id, fingerprint)
            if replay is not None:
                return replay
            raise StateError("RLSTATE_OPERATION_CONFLICT", "state is already V2")
        errors = validate_v1(data, args.cap)
        if errors:
            raise StateError("RLSTATE_INVALID", errors[0])
        for number, old in enumerate(data["rounds"], 1):
            for lane in LANES:
                failures = [
                    entry
                    for entry in old["lane_failures"]
                    if isinstance(entry, dict) and entry.get("lane") == lane
                ]
                if len(failures) > 1:
                    raise StateError(
                        "RLSTATE_AMBIGUOUS_V1_RETRY_HISTORY",
                        f"round={number} lane={lane}",
                    )
        revisions: dict[int, str] = {}
        for item in args.round_revision:
            try:
                number_text, revision = item.split("=", 1)
                revisions[int(number_text)] = revision
            except (ValueError, TypeError) as exc:
                raise StateError("RLSTATE_INVALID", "round revision must be N=revision") from exc
        if set(revisions) != set(range(1, len(data["rounds"]) + 1)):
            raise StateError("RLSTATE_INVALID", "every V1 round requires an explicit revision")
        backup = _require_local_path(
            state.with_name(state.name + ".v1-backup"),
            root,
            reviews,
        )
        operations: list[dict[str, Any]] = []
        rounds: list[dict[str, Any]] = []
        for number, old in enumerate(data["rounds"], 1):
            revision = revisions[number]
            if not GIT_REVISION.fullmatch(revision):
                raise StateError("RLSTATE_INVALID", "migration currently requires authoritative git:<full-object-id> revisions")
            _freeze_git(revision.removeprefix("git:"), root)
            artifact = {"kind": "git-commit", "revision": revision}
            rnd = _new_round(number, old["diff"], artifact)
            for lane in LANES:
                old_block = old[lane]
                migrated_block: dict[str, Any] = {
                    "attempt_id": old_block["attempt_id"],
                    "artifact_revision": revision,
                    "state": "complete",
                }
                if lane in VERDICT_LANES:
                    migrated_block["verdict"] = old_block["verdict"].upper()
                    if _nonempty(old_block.get("rationale")):
                        migrated_block["rationale"] = old_block["rationale"]
                    blockers = old_block.get("blockers")
                    if isinstance(blockers, list) or (migrated_block["verdict"] == "PASS" and blockers):
                        migrated_block["blockers"] = blockers
                    for key in (
                        "root_proven",
                        "scope_unchanged",
                        "verification_adequate",
                    ):
                        value = old_block.get(key)
                        migrated_block[key] = (
                            value if _nonempty(value) else "legacy-v1-not-recorded"
                        )
                else:
                    migrated_block["findings"] = old_block["findings"]
                    reconciliation = old_block.get("reconciliation")
                    migrated_block["reconciliation"] = (
                        reconciliation if isinstance(reconciliation, list) else []
                    )
                rnd[lane] = migrated_block
            rnd["lane_failures"] = [{**entry, "artifact_revision": revision} for entry in old["lane_failures"]]
            rnd["evidence"] = old.get("evidence", [])
            rnd["phase"] = "complete"
            rounds.append(rnd)
        migrated = {
            "schema_version": 2, "loop_id": state.parent.name,
            "objective": data["objective"], "scope": data["scope"],
            "runtime_root": data["runtime_root"], "status": "running",
            "operations": operations, "rounds": rounds,
        }
        fingerprint = _fingerprint("migrate-v1", {"round_revision": args.round_revision})
        receipt = _receipt("migrate-v1", root, state, migrated, rounds[-1], backup=_relative(backup, root))
        operations.append({"id": args.operation_id, "fingerprint": fingerprint, "receipt": receipt})
        errors = validate_v2(migrated)
        if errors:
            raise StateError("RLSTATE_INVALID", f"migrate-v1: {errors[0]}")
        _write_migration_backup(backup, original, root, reviews)
        _atomic_write(state, root, reviews, migrated)
        return receipt


def command_rollback_migration(args: argparse.Namespace) -> dict[str, Any]:
    root, reviews, state = _state_context(args.state)
    with _lock_loop_state(state, root, reviews):
        _recover_owned_resources(state, root, reviews, allow_absent=False)
        data = _load_v2(state, root, reviews)
        if len(data["operations"]) != 1 or data["operations"][0]["receipt"].get("command") != "migrate-v1":
            raise StateError("RLSTATE_OPERATION_CONFLICT", "migration is not the latest and only V2 operation")
        receipt_path = Path(args.migration_receipt)
        try:
            supplied = json.loads(receipt_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StateError("RLSTATE_INVALID", "migration receipt is unreadable") from exc
        if supplied != data["operations"][0]["receipt"]:
            raise StateError("RLSTATE_OPERATION_CONFLICT", "migration receipt mismatch")
        backup = _require_local_path(
            root / supplied["backup"],
            root,
            root / ".scratch" / "reviews",
        )
        if not backup.is_file():
            raise StateError("RLSTATE_INVALID", "V1 backup is missing")
        backup = _require_local_path(backup, root, reviews)
        state = _require_local_path(state, root, reviews)
        os.replace(backup, state)
        _fsync_directory(state.parent)
        return {"event": "RLSTATE_V1_READ_ONLY", "command": "rollback-migration", "state": _relative(state, root)}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    def state_parser(name: str, *, operation: bool = False) -> argparse.ArgumentParser:
        item = sub.add_parser(name)
        item.add_argument("--state", required=True)
        if operation:
            item.add_argument("--operation-id", required=True)
        return item

    begin = state_parser("begin", operation=True)
    begin.add_argument("--loop-id", required=True)
    begin.add_argument("--objective-file", required=True)
    begin.add_argument("--scope-file", required=True)
    begin.add_argument("--runtime-root-file", required=True)
    begin.add_argument("--diff-file", required=True)
    artifact = begin.add_mutually_exclusive_group(required=True)
    artifact.add_argument("--artifact-file")
    artifact.add_argument("--git-revision")

    running = state_parser("mark-running", operation=True)
    running.add_argument("--round", type=int, required=True)
    running.add_argument("--lane", choices=LANES, required=True)
    running.add_argument("--attempt-id", required=True)

    result = state_parser("record-result", operation=True)
    result.add_argument("--round", type=int, required=True)
    result.add_argument("--lane", choices=LANES, required=True)
    result.add_argument("--attempt-id", required=True)
    result.add_argument("--artifact-revision", required=True)
    result.add_argument("--result-file", required=True)

    failure = state_parser("record-failure", operation=True)
    failure.add_argument("--round", type=int, required=True)
    failure.add_argument("--lane", choices=LANES, required=True)
    failure.add_argument("--attempt-id", required=True)
    failure.add_argument("--artifact-revision", required=True)
    failure.add_argument("--failure", choices=FAILURE_KINDS, required=True)

    retry = state_parser("admit-retry", operation=True)
    retry.add_argument("--round", type=int, required=True)
    retry.add_argument("--lane", choices=LANES, required=True)
    retry.add_argument("--failed-attempt-id", required=True)

    complete = state_parser("complete-round", operation=True)
    complete.add_argument("--round", type=int, required=True)

    amend = state_parser("amend-scout-reconciliation", operation=True)
    amend.add_argument("--round", type=int, required=True)
    amend.add_argument("--attempt-id", required=True)
    amend.add_argument("--artifact-revision", required=True)
    amend.add_argument("--metadata-file", required=True)
    amend.epilog = "Metadata v1 links original rows; v2 adds actually received reconciliation rows only when the original list is empty. Original results remain immutable."

    receive = state_parser("receive-verdict-closure", operation=True)
    receive.add_argument("--round", type=int, required=True)
    receive.add_argument("--lane", choices=VERDICT_LANES, required=True)
    receive.add_argument("--attempt-id", required=True)
    receive.add_argument("--artifact-revision", required=True)
    receive.add_argument("--metadata-file", required=True)
    receive.epilog = "Metadata v2 with actual source-bound current Root receiving: " + ", ".join(sorted(VERDICT_CLOSURE_METADATA_FIELDS)) + ". Uses the existing qualified ledger closure; does not launch or fabricate a review."

    next_round = state_parser("next-round", operation=True)
    next_round.add_argument("--diff-file", required=True)
    coverage = next_round.add_mutually_exclusive_group()
    coverage.add_argument("--full-review", action="store_true")
    coverage.add_argument("--affected-lane", action="append", choices=LANES, default=[])
    next_artifact = next_round.add_mutually_exclusive_group(required=True)
    next_artifact.add_argument("--artifact-file")
    next_artifact.add_argument("--git-revision")

    close = state_parser("close", operation=True)
    close.add_argument("--outcome", choices=OUTCOMES, required=True)
    close.add_argument("--round", type=int, help="Expected latest round for a stop before execution")
    close.add_argument("--artifact-revision", help="Expected frozen revision for a stop before execution")
    close.add_argument("--reason", help="Factual reason for stopping an unstarted admitted round")

    validate = state_parser("validate")
    validate.add_argument("--cap", type=int, default=REVIEW_LOOP_ROUND_CAP)
    validate.add_argument("--require-v2", action="store_true")
    validate.add_argument("--require-terminal", action="store_true")

    migrate = state_parser("migrate-v1", operation=True)
    migrate.add_argument("--cap", type=int, default=REVIEW_LOOP_ROUND_CAP)
    migrate.add_argument("--round-revision", action="append", default=[], required=True)

    rollback = state_parser("rollback-migration")
    rollback.add_argument("--migration-receipt", required=True)
    return parser


COMMANDS: dict[str, Callable[[argparse.Namespace], dict[str, Any]]] = {
    "begin": command_begin,
    "mark-running": command_mark_running,
    "record-result": command_record_result,
    "record-failure": command_record_failure,
    "admit-retry": command_admit_retry,
    "complete-round": command_complete_round,
    "amend-scout-reconciliation": command_amend_scout_reconciliation,
    "receive-verdict-closure": command_receive_verdict_closure,
    "next-round": command_next_round,
    "close": command_close,
    "validate": command_validate,
    "migrate-v1": command_migrate_v1,
    "rollback-migration": command_rollback_migration,
}


def _prior_state_error_code(error: BaseException) -> str | None:
    """Report only the code of a previous, visible typed error, never its detail."""
    seen = {id(error)}
    while True:
        prior = error.__cause__
        if prior is None and not error.__suppress_context__:
            prior = error.__context__
        if prior is None or id(prior) in seen:
            return None
        if isinstance(prior, StateError):
            code = prior.failure_id
            if isinstance(code, str) and re.fullmatch(r"RLSTATE_[A-Z0-9_]{1,64}", code):
                return code
            return "StateError"
        seen.add(id(prior))
        error = prior


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        receipt = COMMANDS[args.command](args)
    except KeyboardInterrupt:
        print("RLSTATE_CANCELLED", file=sys.stderr)
        return 130
    except (StateError, OSError, ValueError) as exc:
        if isinstance(exc, StateError):
            print(str(exc), file=sys.stderr)
        else:
            print(f"RLSTATE_INVALID: {type(exc).__name__}", file=sys.stderr)
        prior_code = _prior_state_error_code(exc)
        if prior_code is not None:
            print(f"Earlier failure: {prior_code}", file=sys.stderr)
        return 1
    print(json.dumps(receipt, sort_keys=True, separators=(",", ":")))
    return 0


def validator_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Structural validator for review-loop-state V1/V2 records")
    parser.add_argument("ledger", nargs="?")
    parser.add_argument("--cap", type=int, default=REVIEW_LOOP_ROUND_CAP)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        good = {
            "objective": "o", "scope": "s", "runtime_root": "r",
            "rounds": [{
                "round": 1, "diff": "initial",
                "surgical": {"attempt_id": "s1", "verdict": "PASS", "rationale": "specific"},
                "deep": {"attempt_id": "d1", "verdict": "PASS", "rationale": "specific"},
                "scout": {"attempt_id": "c1", "findings": []}, "lane_failures": [],
            }],
        }
        redispatch = json.loads(json.dumps(good))
        redispatch["rounds"][0]["scout"]["attempt_id"] = "c2"
        redispatch["rounds"][0]["lane_failures"] = [{
            "lane": "scout",
            "attempt_id": "c1",
            "failure": "died",
            "redispatched_as": "c2",
        }]
        good_cases = {
            "sample-good": good,
            "sample-good-redispatch": redispatch,
        }

        def changed(mutator: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
            candidate = json.loads(json.dumps(good))
            mutator(candidate)
            return candidate

        def unresolved(candidate: dict[str, Any]) -> None:
            candidate["rounds"][0]["lane_failures"] = [{
                "lane": "scout",
                "attempt_id": "old-c",
                "failure": "died",
                "redispatched_as": "",
            }]

        def wrong_lane(candidate: dict[str, Any]) -> None:
            candidate["rounds"][0]["lane_failures"] = [{
                "lane": "scout",
                "attempt_id": "old-c",
                "failure": "died",
                "redispatched_as": "s1",
            }]

        bad_cases = {
            "sample-bad": {"objective": "o", "scope": "s", "rounds": []},
            "null-verdict": changed(lambda item: item["rounds"][0]["surgical"].update(verdict=None)),
            "missing-lane": changed(lambda item: item["rounds"][0].pop("deep")),
            "null-findings": changed(lambda item: item["rounds"][0]["scout"].update(findings=None)),
            "unresolved-failure": changed(unresolved),
            "wrong-lane-redispatch": changed(wrong_lane),
            "missing-attempt-id": changed(lambda item: item["rounds"][0]["deep"].pop("attempt_id")),
            "duplicate-attempt-id": changed(lambda item: item["rounds"][0]["deep"].update(attempt_id="s1")),
        }
        failures = [
            f"{name} ledger was rejected but should pass"
            for name, ledger in good_cases.items()
            if validate_v1(ledger, args.cap)
        ]
        failures.extend(
            f"{name} ledger was accepted but should be rejected"
            for name, ledger in bad_cases.items()
            if not validate_v1(ledger, args.cap)
        )
        if failures:
            print("SELF-TEST FAIL")
            for failure in failures:
                print(f"  {failure}")
            return 1
        print("SELF-TEST PASS")
        for name in good_cases:
            print(f"  {name}: accepted (0 structural errors)")
        for name, ledger in bad_cases.items():
            print(f"  {name}: rejected ({len(validate_v1(ledger, args.cap))} structural error(s))")
        return 0
    if not args.ledger:
        parser.error("a ledger path is required unless --self-test is given")
    data, error = load_ledger(args.ledger)
    if error:
        print(f"FAIL: {error}")
        return 1
    errors, is_v2 = validate_record(data, args.cap)
    if errors:
        print(f"FAIL: review-loop-state ledger has {len(errors)} structural error(s):")
        for error_text in errors:
            print(f"  - {error_text}")
        return 1
    if not is_v2:
        print("WARNING: RLSTATE_V1_READ_ONLY")
    print("PASS: review-loop-state ledger is structurally valid.")
    if is_v2:
        review = _recorded_review(data)
        print(f"Recorded review: {review['status']} (round {review['round']}, revision {review['artifact_revision']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

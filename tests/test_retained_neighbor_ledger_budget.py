"""The incoming attachment reader must not borrow another item's ledger allowance."""
import hashlib
import json

import pytest

from test_incoming_reference_consumers import package
from test_mutate_work_item import (
    LEDGER, _seed_ordinary_ledger_close, closure, retained_preimage_cli, run_ledger, seed_active,
)


@pytest.fixture
def neighbor_with_review(tmp_path):
    module, root, current, instant = _seed_ordinary_ledger_close(tmp_path)
    work_items = root / "work-items"
    seed_active(module, root, "custodian")
    owner = work_items / "active" / "custodian"
    first = run_ledger(owner, "append", "--run-id", "neighbor-first", "--role", "analyst",
        "--execution-role", "internal", "--status", "completed", "--gate", "none", "--event-kind", "standalone",
        "--scope", "synthetic fixture", "--evidence", "manual-check:fixture observation")
    assert first.returncode == 0, first.stdout + first.stderr
    payload = owner / "retained-fixtures" / "sample.zip"
    payload.parent.mkdir()
    payload.write_bytes(package(word=False))
    body = payload.read_bytes()
    ref = payload.relative_to(owner).as_posix()
    report = owner / "assessment.json"
    report.write_text(json.dumps({
        "schemaVersion": 2, "kind": "retained-work-attachment-assessment", "workItem": owner.name,
        "relationshipTarget": "whole-body",
        "ref": ref, "byteCount": len(body), "sha256": hashlib.sha256(body).hexdigest(),
        "representation": "zip", "role": "retained-work-attachment", "relationshipScope": "incoming-consumer-body",
        "relationshipApplicability": "non-applicable", "applicableReading": "complete",
        "readingEvidence": "All fixture members were inspected.", "roleEvidence": "Generated fixture.",
        "relationshipEvidence": "This complete attachment has no live navigation relationships.",
    }), encoding="utf-8")
    original_report = report.read_bytes()
    received = retained_preimage_cli(owner, LEDGER, "--work-item", str(owner), "append",
        "--run-id", "neighbor-attachment-review", "--role", "knowledge-archivist", "--execution-role", "internal",
        "--status", "completed", "--gate", "PASS", "--event-kind", "standalone", "--scope", ref,
        "--artifact", report.name, "--artifact-revision", hashlib.sha256(original_report).hexdigest(),
        "--started-at", "2026-10-04T00:01:00Z", "--updated-at", "2026-10-04T00:03:00Z",
        "--retained-work-attachment-assessment")
    assert received.returncode == 0, received.stdout + received.stderr
    return module, root, current, owner, instant, payload, report


def test_neighbor_preserves_operator_caps(neighbor_with_review, monkeypatch):
    module, root, current, owner, _, _, _ = neighbor_with_review
    current_raw = (current / "agent-runs.jsonl").read_bytes()
    owner_raw = (owner / "agent-runs.jsonl").read_bytes()
    small, large = len(current_raw), len(owner_raw)
    low, high = len(current_raw.splitlines()), len(owner_raw.splitlines())
    assert small < large and low < high
    for rows, size in ((low, small), (high, small), (low, large), (high, large)):
        cap = module._validator_module().resolve_ledger_resource_budget(rows, size)
        def scan():
            # An explicit byte refusal must not fall through to an uncapped text
            # read of that same journal while looking for navigation references.
            read_bytes, open_file = module._input_bytes, module._open_readonly_nofollow
            def guarded_read(path, *args, **kwargs):
                assert path != owner / "agent-runs.jsonl"
                return read_bytes(path, *args, **kwargs)
            def guarded_open(path, *args, **kwargs):
                assert size >= large or path != owner / "agent-runs.jsonl"
                return open_file(path, *args, **kwargs)
            with monkeypatch.context() as check:
                check.setattr(module, "_input_bytes", guarded_read)
                check.setattr(module, "_open_readonly_nofollow", guarded_open)
                return module._incoming_link_result(root, {current}, "work-item:" + current.name,
                    mutable_consumers_only=True, strict_consumer_reads=True, retained_trees={},
                    ledger_resource_budget=cap)
        if (rows, size) == (high, large):
            assert scan()["result"] == "clear"
            continue
        with pytest.raises(module.LifecycleError) as refused:
            scan()
        assert refused.value.failure_id == "WI-LEDGER-RESOURCE-INCOMPLETE"
        detail = dict(refused.value.detail.fields)
        assert detail["ledger"] == "active/custodian/agent-runs.jsonl"
        assert (detail["allowedEvents"], detail["allowedBytes"], detail["requiredBytes"]) == (rows, size, large)
        # A byte refusal must not consume the body just to count its rows.
        assert detail["requiredEvents"] == (None if size < large else high)
        assert "receive" not in str(refused.value).lower()


def test_close_derives_budget_from_each_owner(neighbor_with_review):
    module, root, current, owner, instant, payload, report = neighbor_with_review
    current_raw = (current / "agent-runs.jsonl").read_bytes()
    owner_raw = (owner / "agent-runs.jsonl").read_bytes()
    body, original_report = payload.read_bytes(), report.read_bytes()
    archive = module.close_item(root, current.name, closure(instant).encode(), instant)
    assert (archive / "agent-runs.jsonl").read_bytes() == current_raw
    assert (owner / "agent-runs.jsonl").read_bytes() == owner_raw
    assert payload.read_bytes() == body and report.read_bytes() == original_report


def test_nested_reader_keeps_callers_explicit_ceiling(neighbor_with_review):
    module, root, _current, owner, _, _, _ = neighbor_with_review
    ceiling = module._validator_module().resolve_ledger_resource_budget(1, 1)
    # The lifecycle wrapper owns this context for nested readers which omit a pair.
    with module.LifecycleTransaction(root, ledger_resource_budget=ceiling) as held:
        token = module._CURRENT_LIFECYCLE_TRANSACTION.set(held)
        try:
            preparation = module._RetainedConsumerScanPreparation()
            with pytest.raises(module.LifecycleError) as refused:
                preparation.require_readable_ledger(owner, root / "work-items")
            assert refused.value.failure_id == "WI-LEDGER-RESOURCE-INCOMPLETE"
            detail = dict(refused.value.detail.fields)
            assert detail["allowedBytes"] == 1 and detail["requiredEvents"] is None
        finally:
            module._CURRENT_LIFECYCLE_TRANSACTION.reset(token)

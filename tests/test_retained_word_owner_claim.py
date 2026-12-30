"""Admission of ordinary Word cannot hide a current retained attachment claim."""
import pytest

from test_incoming_reference_consumers import REFERENCE, package, seed
from test_mutate_work_item import load_module, seed_active, run_ledger
from test_retained_assessment_applicability import _case


def test_word_assessment_requires_owner_rows_even_when_bytes_are_available(tmp_path):
    module, root, owner, payload, register = _case(tmp_path, word=True)
    source = root / "work-items" / "active" / "closing"
    seed_active(module, root, source.name)
    older = run_ledger(owner, "append", "--run-id", "earlier-work", "--role", "analyst",
        "--execution-role", "internal", "--status", "completed", "--gate", "none",
        "--event-kind", "standalone", "--scope", "measurement",
        "--evidence", "manual-check:fixture observation")
    assert older.returncode == 0, older.stderr
    registered, report, snapshot = register("open-word-review", "whole-body",
        relationshipApplicability="unresolved", applicableReading="incomplete")
    assert registered.returncode == 0, registered.stderr
    ledger = owner / "agent-runs.jsonl"
    before = {p: p.read_bytes() for p in (ledger, payload, report, snapshot)}
    rows, size = len(before[ledger].splitlines()), len(before[ledger])
    assert rows >= 2
    for allowance in (rows, rows - 1):
        ceiling = module._validator_module().resolve_ledger_resource_budget(allowance, size)
        with pytest.raises(module.LifecycleError) as rejected:
            module._incoming_link_result(root, {source}, "work-item:" + source.name,
                mutable_consumers_only=True, strict_consumer_reads=True, retained_trees={},
                ledger_resource_budget=ceiling)
        detail = dict(rejected.value.detail.fields)
        if allowance < rows:
            assert rejected.value.failure_id == "WI-LEDGER-RESOURCE-INCOMPLETE", str(rejected.value)
            assert rejected.value.detail.kind == "incoming-owner-ledger"
            assert detail["ledger"] == f"active/{owner.name}/agent-runs.jsonl"
            assert (detail["requiredEvents"], detail["allowedEvents"], detail["allowedBytes"]) == (rows, allowance, size)
        else:
            assert rejected.value.detail.kind == "incoming-consumer"
            assert detail["phase"] == "relationship"
    assert all(p.read_bytes() == data for p, data in before.items())


@pytest.mark.parametrize("format_kind", ["word", "pdf"])
def test_word_ordinary_admission_receives_current_absence_not_an_old_snapshot(tmp_path, monkeypatch, format_kind):
    module = load_module()
    body = package() if format_kind == "word" else b"%PDF-1.7\n%%EOF\n"
    source, attachment = seed(tmp_path, "active/custodian/fixture." + ("docx" if format_kind == "word" else "pdf"), body)
    ledger = attachment.parent / "agent-runs.jsonl"
    reference = "active/custodian/agent-runs.jsonl"
    classifier = module._incoming_attachment_kind
    wrote = False

    def publisher(raw):
        nonlocal wrote
        result = classifier(raw)
        if raw == body and not wrote:
            # A concurrent change follows the initial absence observation. It
            # must not license a stale conclusion that no Word assessment exists.
            assert not ledger.exists()
            ledger.write_bytes(b'{"runId":"synthetic-new-row"}\n')
            wrote = True
        return result

    monkeypatch.setattr(module, "_incoming_attachment_kind", publisher)
    def scan():
        return module._incoming_link_result(tmp_path, {source}, REFERENCE,
                                            strict_consumer_reads=True, retained_trees={})
    if format_kind == "word":
        with pytest.raises(module.LifecycleError) as refused:
            scan()
        assert refused.value.failure_id == "WI-LEDGER-RESOURCE-DRIFT"
        detail = dict(refused.value.detail.fields)
        assert detail["ledger"] == reference and detail["scanComplete"] is False
    else:
        assert scan()["result"] == "clear"
    assert wrote and attachment.read_bytes() == body


def test_current_assessment_cannot_qualify_from_a_prefix_before_an_unread_row(tmp_path):
    from test_mutate_work_item import _seed_ordinary_ledger_close, closure

    module, root, source, instant = _seed_ordinary_ledger_close(tmp_path, "closing")
    _, same_root, owner, payload, register = _case(tmp_path, minimal=True)
    assert root == same_root
    received, report, snapshot = register("body-qualified", "whole-body")
    assert received.returncode == 0, received.stderr
    ledger = owner / "agent-runs.jsonl"
    original = ledger.read_bytes()
    ledger.write_bytes(original + b"not-json\n")
    before = {p:p.read_bytes() for p in (ledger, payload, report, snapshot, source / ledger.name)}
    destination = root / "work-items" / "archive" / instant[:7] / source.name
    request = closure(instant).encode()
    with pytest.raises(module.LifecycleError) as refused:
        module.close_item(root, source.name, request, instant)
    assert refused.value.failure_id == "WI-INCOMING-OWNER-LEDGER-READ"
    assert refused.value.detail.kind == "incoming-owner-ledger"
    assert dict(refused.value.detail.fields)["ledger"] == f"active/{owner.name}/agent-runs.jsonl"
    assert all(p.read_bytes() == data for p, data in before.items())
    assert source.is_dir() and not destination.exists()

    # Restore only this synthetic fixture to its complete original witness.
    # No requirement to rewrite a foreign production ledger or prior review.
    ledger.write_bytes(original)
    assert module.close_item(root, source.name, request, instant) == destination
    assert not source.exists() and destination.is_dir()
    assert ledger.read_bytes() == original
    assert all(p.read_bytes() == before[p] for p in (payload, report, snapshot))


def test_failed_older_candidate_does_not_erase_a_verified_scope_mismatch(tmp_path):
    module, root, owner, payload, register = _case(tmp_path, minimal=True)
    source = root / "work-items" / "active" / "closing"
    seed_active(module, root, source.name)
    old, _, snapshot = register("closing-only", {"source": "active/closing", "destination": "archive/2026-10/closing"})
    assert old.returncode == 0, old.stderr
    newer, _, current = register("elsewhere-only", {"source": "active/elsewhere", "destination": "archive/2026-10/elsewhere"})
    assert newer.returncode == 0, newer.stderr
    def scan():
        return module._plan_parent_archive_links(root, source, root / "work-items" / "archive" / "2026-10" / source.name)
    scan()
    snapshot.write_bytes(b"old custody no longer matches")
    before = current.read_bytes()
    with pytest.raises(module.LifecycleError) as refused:
        scan()
    assert refused.value.detail.kind == "incoming-consumer"
    assert dict(refused.value.detail.fields)["cause"] == "attachment-scope-mismatch"
    assert current.read_bytes() == before

"""Bound absence lookup without turning an unread ledger into an empty one."""
from pathlib import Path

import pytest

from test_incoming_reference_consumers import package
from test_mutate_work_item import load_module


@pytest.mark.parametrize("incomplete", [False, True])
def test_unaddressed_leaves_do_not_rescan_a_complete_journal(tmp_path, monkeypatch, incomplete):
    module = load_module()
    items = tmp_path / "work-items"
    owner = items / "active" / "custodian"
    owner.mkdir(parents=True)
    rows = 6314
    ledger = owner / "agent-runs.jsonl"
    # Unrelated synthetic receipts. Their number must not multiply the work
    # of rejecting each unaddressed candidate as a retained exception.
    raw = b"".join(b'{"runId":"fixture-%d"}\n' % n for n in range(rows))
    ledger.write_bytes(raw + (b"not-json\n" if incomplete else b""))
    preparation = module._RetainedConsumerScanPreparation(retained_trees={})
    validator = preparation.validator()
    original = validator.retained_preimage_profiles
    calls = 0
    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)
    monkeypatch.setattr(validator, "retained_preimage_profiles", counted)
    payload = package(word=False)
    for name in ("first", "second", "third"):
        attachment = owner / f"{name}.zip"
        attachment.write_bytes(payload)
        assert not module._retained_preimage_consumer(attachment, items, scan_preparation=preparation)
    if incomplete:
        # A partial index cannot establish that no addressed records exist.
        assert preparation.retained_claim_targets(owner) is None
        with pytest.raises(module.LifecycleError, match="unreadable records"):
            preparation.require_readable_ledger(owner, items)
    else:
        assert calls == 0, f"{calls} repeated profile checks for three unaddressed attachments"
        received = []
        verify = module._verify_captured_file

        def count_verify(carrier, *args, **kwargs):
            if carrier.path == ledger:
                received.append(carrier.path)
            return verify(carrier, *args, **kwargs)

        monkeypatch.setattr(module, "_verify_captured_file", count_verify)
        preparation.verify_observed_claim_indices(items)
        assert received == [ledger]


def test_unreadable_owner_path_is_not_observed_absence(tmp_path, monkeypatch):
    module = load_module()
    items = tmp_path / "work-items"
    owner = items / "active" / "custodian"
    owner.mkdir(parents=True)
    ledger = owner / "agent-runs.jsonl"
    ledger.write_bytes(b"{}\n")
    exists, metadata = Path.exists, module._input_metadata
    # Newer pathlib can report False for OS failures at stat; the owner must
    # distinguish it from an actual FileNotFoundError with its exact cause.
    def ambiguous_exists(path, *args, **kwargs):
        return False if path == ledger else exists(path, *args, **kwargs)
    def denied(path, *args, **kwargs):
        if path == ledger:
            raise PermissionError("synthetic metadata refusal")
        return metadata(path, *args, **kwargs)
    monkeypatch.setattr(Path, "exists", ambiguous_exists)
    monkeypatch.setattr(module, "_input_metadata", denied)
    prep = module._RetainedConsumerScanPreparation()
    with pytest.raises(module.LifecycleError) as refused:
        prep.require_readable_ledger(owner, items)
    assert refused.value.failure_id == "WI-INCOMING-OWNER-LEDGER-READ"
    assert dict(refused.value.detail.fields)["ledger"] == "active/custodian/agent-runs.jsonl"
    causes = []
    error = refused.value
    while error is not None:
        causes.append(error)
        error = error.__cause__
    assert any(isinstance(exc, PermissionError) for exc in causes)


@pytest.mark.parametrize("change", ["appeared", "replacement", "rewrite"])
def test_stale_claim_index_cannot_report_a_missing_assessment(tmp_path, change):
    module = load_module()
    items = tmp_path / "work-items"
    owner = items / "active" / "custodian"
    owner.mkdir(parents=True)
    ledger = owner / "agent-runs.jsonl"
    if change != "appeared":
        ledger.write_bytes(b'{"runId":"early"}\n')
    prep = module._RetainedConsumerScanPreparation(retained_trees={})
    # Report absence only in the same invocation that observed this owner.
    prep.require_readable_ledger(owner, items)
    if change == "appeared":
        ledger.write_bytes(b'{"runId":"later"}\n')
    elif change == "replacement":
        replacement = owner / "replacement"
        replacement.write_bytes(ledger.read_bytes())
        replacement.replace(ledger)
    else:
        ledger.write_bytes(b'{"runId":"later"}\n')
    with pytest.raises(module.LifecycleError) as refused:
        prep.verify_observed_claim_indices(items)
    assert refused.value.failure_id == "WI-LEDGER-RESOURCE-DRIFT"
    detail = dict(refused.value.detail.fields)
    assert detail["ledger"] == "active/custodian/agent-runs.jsonl" and detail["scanComplete"] is False

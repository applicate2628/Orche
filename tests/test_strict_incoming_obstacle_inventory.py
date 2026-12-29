"""One strict pass reports independently actionable consumer obstacles without authorizing movement."""

import pytest

from test_incoming_reference_consumers import REFERENCE, package, seed
from test_mutate_work_item import load_module


@pytest.mark.parametrize(("limit", "complete"), [(3, True), (2, False)])
def test_strict_reports_all_observed_owners_and_marks_cutoff(tmp_path, monkeypatch, limit, complete):
    module = load_module()
    monkeypatch.setattr(module, "_INCOMING_OBSTACLE_REPORT_LIMIT", limit, raising=False)
    payload = package(word=False)
    consumers = []
    for name in ("a", "b", "c"):
        source, path = seed(tmp_path, f"active/{name}/retained-fixtures/sample.zip", payload)
        consumers.append(path)
    with pytest.raises(module.LifecycleError) as refused:
        module._incoming_link_result(tmp_path, {source}, REFERENCE, strict_consumer_reads=True)
    assert refused.value.failure_id == "WI-CATEGORY-MIGRATION-INVENTORY"
    diagnostic = module._lifecycle_diagnostic_payload(refused.value.detail)
    assert diagnostic["kind"] == "incoming-consumer-obstacles"
    assert diagnostic["scanComplete"] is complete
    assert diagnostic["reportedCount"] == limit
    assert diagnostic["totalObservedObstacles"] == (limit if complete else None)
    assert [(r["consumer"], r["owner"], r["entries"][0]["phase"]) for r in diagnostic["entries"]] == [
        (f"active/{name}/retained-fixtures/sample.zip", f"active/{name}", "relationship")
        for name in ("a", "b", "c")[:limit]
    ]
    assert source.is_file() and all(path.read_bytes() == payload for path in consumers)


def test_owner_ledger_refusal_is_one_obstacle_not_one_missing_review_per_leaf(tmp_path, monkeypatch):
    module = load_module()
    payload = package(word=False)
    for owner, name in (("a", "one"), ("a", "two"), ("b", "one")):
        source, unused = seed(tmp_path, f"active/{owner}/retained-fixtures/{name}.zip", payload)
    original = module._retained_preimage_consumer

    def bounded_read(consumer, *args, **kwargs):
        if consumer.parents[1].name == "a":
            raise module.LifecycleError(
                "WI-LEDGER-RESOURCE-INCOMPLETE", "resource bound exceeded",
                detail=module.LifecycleDiagnosticDetail("incoming-owner-ledger", (("dimension", "bytes"),)),
            )
        return original(consumer, *args, **kwargs)

    monkeypatch.setattr(module, "_retained_preimage_consumer", bounded_read)
    with pytest.raises(module.LifecycleError) as refused:
        module._incoming_link_result(tmp_path, {source}, REFERENCE, strict_consumer_reads=True)
    diagnostic = module._lifecycle_diagnostic_payload(refused.value.detail)
    assert diagnostic["totalObservedObstacles"] == 2 and diagnostic["scanComplete"] is True
    assert [(r["owner"], r["failureId"], r["entries"][0]["kind"]) for r in diagnostic["entries"]] == [
        ("active/a", "WI-LEDGER-RESOURCE-INCOMPLETE", "incoming-owner-ledger"),
        ("active/b", "WI-CATEGORY-MIGRATION-INVENTORY", "incoming-consumer"),
    ]


def test_unexpected_failure_preserves_prior_obstacle_and_stops_the_partial_scan(tmp_path, monkeypatch):
    module = load_module()
    payload = package(word=False)
    for owner in ("a", "b", "c"):
        source, _ = seed(tmp_path, f"active/{owner}/retained-fixtures/sample.zip", payload)
    original = module._retained_preimage_consumer
    visited = []

    def changing_input(consumer, *args, **kwargs):
        owner = consumer.parents[1].name
        visited.append(owner)
        if owner == "b":
            raise module.LifecycleError("WI-INPUT-DRIFT", "fixture input identity changed")
        return original(consumer, *args, **kwargs)

    monkeypatch.setattr(module, "_retained_preimage_consumer", changing_input)
    with pytest.raises(module.LifecycleError) as refused:
        module._incoming_link_result(tmp_path, {source}, REFERENCE, strict_consumer_reads=True)
    assert refused.value.failure_id == "WI-INPUT-DRIFT" and visited == ["a", "b"]
    diagnostic = module._lifecycle_diagnostic_payload(refused.value.detail)
    assert diagnostic["scanComplete"] is False and diagnostic["totalObservedObstacles"] is None
    assert [r["owner"] for r in diagnostic["entries"]] == ["active/a", "active/b"]


def test_close_lists_legacy_scope_and_an_unreviewed_neighbor_without_mutation(tmp_path):
    from zipfile import ZipFile

    from test_mutate_work_item import _seed_ordinary_ledger_close, closure, run_ledger
    from test_retained_assessment_applicability import _case

    module, root, closing, instant = _seed_ordinary_ledger_close(tmp_path, "closing-audit")
    _, same_root, owner, first, register = _case(tmp_path)
    assert root == same_root
    older = run_ledger(owner, "append", "--run-id", "earlier-work", "--role", "analyst",
                       "--execution-role", "internal", "--status", "completed", "--gate", "none",
                       "--event-kind", "standalone", "--scope", "synthetic measurement",
                       "--evidence", "manual-check:observed a synthetic result")
    assert older.returncode == 0, older.stderr
    accepted, report, snapshot = register("historical-first")
    assert accepted.returncode == 0, accepted.stderr
    second = owner / "separate.zip"
    with ZipFile(second, "w") as archive:
        archive.writestr("different.txt", b"independent synthetic fixture")

    small, large = (item / "agent-runs.jsonl" for item in (closing, owner))
    before = {p: p.read_bytes() for p in (small, large, first, second, report, snapshot)}
    assert len(before[small]) < len(before[large])
    assert len(before[small].splitlines()) < len(before[large].splitlines())
    with pytest.raises(module.LifecycleError) as refused:
        module.close_item(root, closing.name, closure(instant).encode(), instant)
    diagnostic = module._lifecycle_diagnostic_payload(refused.value.detail)
    assert diagnostic["scanComplete"] is True and diagnostic["totalObservedObstacles"] == 2
    by_attachment = {entry["consumer"].split("/")[-1]: entry for entry in diagnostic["entries"]}
    assert set(by_attachment) == {first.name, second.name}
    assert {entry["owner"] for entry in by_attachment.values()} == {"active/" + owner.name}
    known, missing = (by_attachment[p.name]["entries"][0] for p in (first, second))
    assert known["cause"] == "attachment-scope-unbound" and "receiveOption" not in known
    assert missing["receiveOption"] == "--retained-work-attachment-assessment"
    assert all(p.read_bytes() == data for p, data in before.items())
    assert not (root / "work-items" / "archive" / instant[:7] / closing.name).exists()

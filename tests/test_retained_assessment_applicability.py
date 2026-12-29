"""Lifecycle scope is an attested fact, not an inference from report prose."""
import hashlib
import io
import json
from zipfile import ZipFile

import pytest

from test_mutate_work_item import (
    LEDGER, retained_preimage_cli, retained_preimage_fixture, seed_active,
)


def _scope(slug, month="2026-10"):
    return {"source": f"active/{slug}", "destination": f"archive/{month}/{slug}"}


def _case(tmp_path, *, word=False, minimal=False):
    if word or minimal:
        from test_mutate_work_item import load_module

        module = load_module()
        root = tmp_path / "repo"
        seed_active(module, root, "custodian")
        owner = root / "work-items" / "active" / "custodian"
    else:
        module, root, _, _, owner, *unused = retained_preimage_fixture(tmp_path)
    if word:
        from test_incoming_reference_consumers import package

        payload = owner / "fixture.docx"
        content = package()
    else:
        stream = io.BytesIO()
        with ZipFile(stream, "w") as bundle:
            bundle.writestr("measurement.txt", b"ordinary synthetic measurement")
        payload = owner / "fixture.zip"
        content = stream.getvalue()
    payload.write_bytes(content)
    evidence = {
        "schemaVersion": 1, "kind": "retained-work-attachment-assessment",
        "workItem": owner.name, "ref": payload.name, "byteCount": len(content),
        "sha256": hashlib.sha256(content).hexdigest(), "representation": "word-ooxml" if word else "zip",
        "role": "retained-work-attachment", "relationshipScope": "incoming-consumer-body",
        "relationshipApplicability": "non-applicable", "applicableReading": "complete",
        "readingEvidence": "The only member contains an independently inspected measurement.",
        "roleEvidence": "The producer kept this exact generated measurement.",
        "relationshipEvidence": "Examined for alpha only. This report does not establish beta.",
    }
    counter = 0
    def register(identifier, scope=None, **changes):
        nonlocal counter
        counter += 1
        record = dict(evidence, **changes)
        if scope is not None:
            record.update(schemaVersion=2, relationshipTarget=scope)
        report = owner / f"review-{identifier}.json"
        report.write_text(json.dumps(record), encoding="utf-8")
        digest = hashlib.sha256(report.read_bytes()).hexdigest()
        result = retained_preimage_cli(owner, LEDGER, "--work-item", str(owner), "append",
            "--role", "knowledge-archivist", "--execution-role", "internal",
            "--status", "completed", "--gate", "PASS", "--event-kind", "standalone",
            "--run-id", identifier, "--scope", payload.name, "--artifact", report.name,
            "--artifact-revision", digest, "--started-at", f"2026-10-04T00:{counter:02d}:00Z",
            "--updated-at", f"2026-10-04T00:{counter:02d}:10Z", "--retained-work-attachment-assessment")
        return result, report, owner / "review-artifact-custody" / digest
    return module, root, owner, payload, register


def test_legacy_scope_is_not_a_cross_task_exemption(tmp_path):
    module, root, _, payload, register = _case(tmp_path)
    record, report, snapshot = register("prior-website-only")
    assert record.returncode == 0, record.stderr
    original = snapshot.read_bytes()
    assert not module._retained_preimage_consumer(payload, root / "work-items")
    assert original == report.read_bytes() == snapshot.read_bytes()
    # A new, independently made clarification may reuse the original content
    # reading. It must not rewrite the first record or give its prose wider effect.
    prior = hashlib.sha256(original).hexdigest()
    clarified, _, _ = register("clarify-prior-website", _scope("alpha"),
        readingEvidence=f"Reuse the recorded complete reading, prior-website-only, report {prior}.")
    assert clarified.returncode == 0, clarified.stderr
    matched = ("active/alpha", "archive/2026-10/alpha")
    other = ("active/beta", "archive/2026-10/beta")
    assert module._retained_preimage_consumer(payload, root / "work-items", retained_relocation=matched)
    assert not module._retained_preimage_consumer(payload, root / "work-items", retained_relocation=other)
    assert original == report.read_bytes() == snapshot.read_bytes()
    # An identical file name and payload in an unrelated repository has no custody.
    foreign = tmp_path / "elsewhere" / "work-items"
    copy = foreign / "active" / payload.parent.name / payload.name
    copy.parent.mkdir(parents=True)
    copy.write_bytes(payload.read_bytes())
    assert not module._retained_preimage_consumer(copy, foreign, retained_relocation=matched)


def test_v2_scope_controls_the_real_relocation_without_changing_original_evidence(tmp_path):
    module, root, _, payload, register = _case(tmp_path)
    work_items = root / "work-items"
    for slug in ("alpha", "beta", "gamma"):
        seed_active(module, root, slug)

    def scan(slug, month="2026-10"):
        source = work_items / "active" / slug
        destination = work_items / "archive" / month / slug
        return module._plan_parent_archive_links(root, source, destination)

    def reason(slug, month="2026-10"):
        with pytest.raises(module.LifecycleError) as held:
            scan(slug, month)
        return str(held.value)

    first, report, snapshot = register("alpha-only", _scope("alpha"))
    assert first.returncode == 0, first.stderr
    pinned = snapshot.read_bytes()
    scan("alpha")
    assert "scope" in reason("beta")
    assert "scope" in reason("alpha", "2026-11")
    assert not module._retained_preimage_consumer(payload, work_items)
    second, _, _ = register("beta-open", _scope("beta"), relationshipApplicability="unresolved")
    assert second.returncode == 0, second.stderr
    scan("alpha")  # A current assessment of a different move does not revoke alpha.
    assert "relationship" in reason("beta")
    assert "scope" in reason("gamma")
    assert snapshot.read_bytes() == report.read_bytes() == pinned

    # A body-wide conclusion must be explicit and supersedes the covered move.
    universal, _, _ = register("body-complete", "whole-body",
        relationshipEvidence="The body consists only of measurements and carries no live navigation.")
    assert universal.returncode == 0, universal.stderr
    assert module._retained_preimage_consumer(payload, work_items)
    scan("gamma")
    narrowed, _, _ = register("alpha-incomplete", _scope("alpha"), applicableReading="incomplete")
    assert narrowed.returncode == 0, narrowed.stderr
    assert "relationship" in reason("alpha")
    scan("beta")  # A later incomplete alpha review does not veto unrelated beta.
    payload.write_bytes(payload.read_bytes() + b"replacement")
    # No fallback to the older whole-body result on changed bytes.
    assert not module._retained_preimage_consumer(payload, work_items,
        retained_relocation=("active/beta", "archive/2026-10/beta"))


@pytest.mark.parametrize("target", [
    {}, {"source": "active/alpha", "destination": "archive/2026-10/beta"},
    {"source": "../active/alpha", "destination": "archive/2026-10/alpha"},
    {"source": "active/alpha", "destination": "archive/2026-14/alpha"},
    {"source": "active/alpha", "destination": "archive/2026-10/alpha", "hint": "whole-body"},
    "any",
])
def test_malformed_target_cannot_enter_custody(tmp_path, target):
    _, _, owner, _, register = _case(tmp_path)
    record, _, snapshot = register("bad-target", target)
    assert record.returncode != 0
    assert not snapshot.exists()
    assert not (owner / "agent-runs.jsonl").exists()


def test_pinned_content_mismatch_is_not_a_missing_assessment_or_a_custody_failure(tmp_path):
    module, root, _, payload, register = _case(tmp_path)
    accepted, _, snapshot = register("fixed-input", "whole-body")
    assert accepted.returncode == 0, accepted.stderr
    original = payload.read_bytes()
    pinned_report = snapshot.read_bytes()
    work_items = root / "work-items"
    source = work_items / "active" / "alpha"
    seed_active(module, root, "alpha")
    for changed in (original[:-1], b"!" + original[1:], original + b"larger"):
        payload.write_bytes(changed)
        with pytest.raises(module.LifecycleError) as rejected:
            module._plan_parent_archive_links(root, source, work_items / "archive" / "2026-10" / source.name)
        assert "attachment-content-mismatch" in str(rejected.value)
        assert pinned_report == snapshot.read_bytes()
    # The cause is licensed only by the bound current record and custody.
    snapshot.write_bytes(b"changed custody")
    scan = module._RetainedConsumerScanPreparation()
    assert not module._retained_preimage_consumer(payload, work_items, scan_preparation=scan)
    assert scan.current_attachment_consumers[payload] != "content-mismatch"
    snapshot.write_bytes(pinned_report)
    payload.unlink()
    scan = module._RetainedConsumerScanPreparation()
    assert not module._retained_preimage_consumer(payload, work_items, scan_preparation=scan)
    assert scan.current_attachment_consumers[payload] != "content-mismatch"


def test_historical_size_refusal_uses_only_its_selected_attachment(tmp_path):
    from types import SimpleNamespace
    from test_mutate_work_item import load_module

    module = load_module()
    validator = module._validator_module()
    captured = tmp_path / "attachment"
    cursor = validator._CapturedHistoryPath(None, captured)  # no fallback to disk or any other selection
    obj = SimpleNamespace(length=13)
    original = SimpleNamespace(_path=lambda path: path, files={captured: SimpleNamespace(original=obj)})
    settled = SimpleNamespace(current_snapshot=lambda path: obj)
    for owner, selection in ((module.AcquiredWorkItemInputV1, original),
                             (module.SettledWorkItemHistoryInputV1, settled)):
        with pytest.raises(module.LifecycleError) as rejected:
            owner.file_snapshot(selection, captured, maximum_bytes=7)
        assert rejected.value.detail is not None
        assert validator._oversized_retained_attachment(cursor, 7, module, rejected.value)
        assert not validator._oversized_retained_attachment(cursor, 14, module, rejected.value)
    assert not validator._oversized_retained_attachment(cursor, 7, module,
        module.LifecycleError("WI-RETAINED-PREIMAGE", "unavailable capture"))

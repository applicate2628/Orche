"""One independently reviewed, scoped group is one received custody record."""
import hashlib
import io
import json
from zipfile import ZipFile

import pytest

from test_mutate_work_item import LEDGER, load_module, retained_preimage_cli, seed_active


def group_case(tmp_path, *, names=("a", "b", "other"), reviewed=("a", "b")):
    m = load_module()
    root = tmp_path / "repo"
    seed_active(m, root, "custodian")
    item = root / "work-items" / "active" / "custodian"
    (item / "agent-runs.jsonl").touch(exist_ok=True)
    fixtures = item / "fixtures"
    fixtures.mkdir()
    for name in names:
        stream = io.BytesIO()
        with ZipFile(stream, "w") as z:
            z.writestr("test-results.txt", name)
        (fixtures / (name + ".zip")).write_bytes(stream.getvalue())
    inv = m.retained_attachment_inventory(item, "fixtures")
    group = {"schemaVersion": 2, "kind": "retained-work-attachment-group-assessment",
        "workItem": "custodian", "basis": "independent-review", "runId": "synthetic-group-a",
        "inventory": inv, "reviewedMembers": [{"ref": f"fixtures/{name}.zip", "representation": "zip"}
                                             for name in reviewed],
        "memberDependency": "each-member", "role": "retained-work-attachment",
        "relationshipContract": "incoming-consumer-body-v1", "relationshipScope": "incoming-consumer-body",
        "roleEvidence": "Actual synthetic test-export format.",
        "readingEvidence": "All content of the listed fixtures inspected, not a sample.",
        "relationshipEvidence": "The measurement in each listed body contains no resolvable link to alpha.",
        "relationshipTarget": {"source":"active/alpha","destination":"archive/2026-10/alpha"},
        "relationshipApplicability": "non-applicable", "applicableReading": "complete"}

    def receive(group, role="knowledge-archivist", *, emit=False):
        report = item / "batch-assessment.json"
        report.write_text(json.dumps(group), encoding="utf-8")
        digest = hashlib.sha256(report.read_bytes()).hexdigest()
        result = retained_preimage_cli(item, LEDGER, "--work-item", str(item), "append",
            "--role", role, "--execution-role", "internal", "--status", "completed", "--gate",
            "PASS", "--event-kind", "standalone", "--run-id", group["runId"], "--scope", group["inventory"]["directory"],
            "--artifact", report.name, "--artifact-revision", digest, "--started-at", "2026-10-04T00:00:00Z",
            "--updated-at", "2026-10-04T00:00:05Z", "--retained-work-attachment-assessment",
            *(("--material-source-receipt",) if emit else ()))
        return result, digest
    return m, root, item, group, receive


def test_one_real_group_run_uses_existing_historical_custody(tmp_path):
    m, root, item, group, receive = group_case(tmp_path)
    original = (item / "agent-runs.jsonl").read_bytes()
    result, digest = receive(group)
    assert result.returncode == 0, result.stderr
    rows = (item / "agent-runs.jsonl").read_bytes()
    assert rows.startswith(original)
    added = rows[len(original):].splitlines()
    assert len(added) == 1
    event = json.loads(added[0])
    assert event["artifactRevision"] == digest and event["scope"] == ["fixtures"]
    descriptors = [json.loads(e["result"]) for e in event["evidence"] if "result" in e]
    assert len(descriptors) == 1 and descriptors[0]["purpose"] == "retained-work-attachment-group"
    assert descriptors[0]["sha256"] == group["inventory"]["manifestSha256"]
    assert (item / "review-artifact-custody" / digest).read_bytes() == (item / "batch-assessment.json").read_bytes()
    key = hashlib.sha256(added[0]).hexdigest() + ".json"
    assert (item / "review-artifact-custody" / "historical-pass" / key).is_file()
    # Historical admission is not a declared live relationship. Neither a
    # reviewed member nor an omitted sibling can become a close authorization.
    for name in ("a.zip", "other.zip"):
        assert not m._retained_preimage_consumer(item / "fixtures" / name, root / "work-items",
            retained_relocation=("active/alpha", "archive/2026-10/alpha"))


@pytest.mark.parametrize("bad", ["scope", "unknown-member", "unqualified", "automatic", "format",
                                "changed", "extra", "mixed-owner", "duplicate-member"])
def test_group_cannot_admit_unreviewed_or_changed_inputs(tmp_path, bad):
    _, _, item, group, receive = group_case(tmp_path)
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes()
    if bad == "scope":
        group["relationshipTarget"] = {"source": "active/alpha", "destination":"archive/2026-10/beta"}
    if bad == "unknown-member":
        group["reviewedMembers"][0]["ref"] = "fixtures/*.zip"
    if bad == "automatic":
        group["basis"] = "automatic"
    if bad == "format":
        group["reviewedMembers"][0]["representation"] = "word-ooxml"
    if bad == "changed":
        old = (item / "fixtures/a.zip").read_bytes()
        (item / "fixtures/a.zip").write_bytes(bytes(len(old)))
    if bad == "extra":
        (item / "fixtures/new.zip").write_bytes(b"unknown")
    if bad == "mixed-owner":
        group["inventory"]["owner"] = "active/foreign"
    if bad == "duplicate-member":
        group["reviewedMembers"].append(dict(group["reviewedMembers"][0]))
    result, digest = receive(group, "qa-engineer" if bad == "unqualified" else "knowledge-archivist")
    reason = {"scope": "relationship target", "unknown-member": "reviewed member",
              "unqualified": "actual standalone stewardship", "automatic": "independent group",
              "format": "representation differs", "changed": "inventory incomplete or changed",
              "extra": "inventory incomplete or changed", "mixed-owner": "complete owner inventory",
              "duplicate-member": "reviewed member"}[bad]
    assert result.returncode != 0 and reason.encode() in result.stderr, result.stderr
    assert ledger.read_bytes() == before and not (item / "review-artifact-custody" / digest).exists()


def test_group_report_recovery_uses_only_the_existing_immutable_copy(tmp_path):
    from test_material_source_receipt import _read_copy

    _, _, item, group, receive = group_case(tmp_path)
    result, digest = receive(group, emit=True)
    assert result.returncode == 0, result.stderr
    facts = [json.loads(line.partition(b" ")[2]) for line in result.stdout.splitlines()
             if line.startswith(b"MATERIAL_SOURCE ")]
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes()
    rows = before.splitlines()
    assert len(rows) == len(facts) == 1
    fact = facts[0]
    assert fact["source"] == f"review-artifact-custody/{digest}"
    assert fact["role"] == "historical-evidence-copy"
    assert "fixtures" not in str(fact)
    key = hashlib.sha256(rows[0]).hexdigest()
    association = item / fact["association"]
    snapshot = item / fact["source"]
    envelope = association.read_bytes()
    copy = snapshot.read_bytes()
    # Recover the immutable report receipt, not another review of its inputs.
    (item / "batch-assessment.json").unlink()
    (item / "fixtures").rename(item / "retired-fixtures")
    recovered, refacts = _read_copy(item, key)
    assert recovered.returncode == 0 and refacts == facts, recovered.stderr
    assert ledger.read_bytes() == before and association.read_bytes() == envelope
    assert snapshot.read_bytes() == copy
    snapshot.write_bytes(b"changed immutable copy")
    refused, refacts = _read_copy(item, key)
    assert refused.returncode == 1 and not refacts
    assert ledger.read_bytes() == before


@pytest.mark.parametrize("kind", ["prefixed", "empty"])
def test_group_registration_requires_same_zip_header_as_single(tmp_path, kind):
    m, _, item, group, receive = group_case(tmp_path)
    source = item / "fixtures/a.zip"
    if kind == "prefixed":
        source.write_bytes(b"synthetic prefix" + source.read_bytes())
    else:
        with ZipFile(source, "w"):
            pass
    # A ZIP reader accepts these containers, but the single retained
    # assessment contract intentionally requires a local file header.
    with ZipFile(source) as archive:
        assert archive.testzip() is None
    assert not source.read_bytes().startswith(b"PK\x03\x04")
    group["inventory"] = m.retained_attachment_inventory(item, "fixtures")
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes()
    result, digest = receive(group)
    assert result.returncode != 0, result.stdout
    assert b"unsupported retained attachment representation" in result.stderr
    assert ledger.read_bytes() == before
    assert not (item / "review-artifact-custody" / digest).exists()


@pytest.mark.parametrize("change", ["new", "larger", "same-size"])
def test_group_current_identity_precedes_payload_acquisition_or_format_read(tmp_path, monkeypatch, change):
    m, _, item, group, _ = group_case(tmp_path)
    validator = m._validator_module()
    monkeypatch.setattr(validator, "load_lifecycle_owner", lambda: m)
    a = item / "fixtures/a.zip"
    if change == "new":
        (item / "fixtures/new.zip").write_bytes(b"synthetic unexpected sibling")
    elif change == "larger":
        a.write_bytes(a.read_bytes() + b"larger")
    else:
        before = a.stat().st_size
        with ZipFile(a, "w") as archive:
            archive.writestr("test-results.txt", "z")
        assert a.stat().st_size == before
    opened, parsed = [], []
    open_identity = m._capture_file_identity_prefix
    parse_format = m._incoming_zip_stream_kind

    def observe(path, **kwargs):
        opened.append(path.name)
        return open_identity(path, **kwargs)

    def classify(stream, local_header):
        parsed.append(opened[-1])
        return parse_format(stream, local_header)

    monkeypatch.setattr(m, "_capture_file_identity_prefix", observe)
    monkeypatch.setattr(m, "_incoming_zip_stream_kind", classify)
    report = json.dumps(group).encode()
    inventory = group["inventory"]
    profile = {"purpose": validator._RETAINED_GROUP,
        "byteCount": inventory["identityBytesRead"], "sha256": inventory["manifestSha256"],
        "provenance": {"sha256": hashlib.sha256(report).hexdigest()}}
    with pytest.raises(ValueError, match="group inventory incomplete or changed"):
        validator.capture_retained_preimage_payload(item, {"ref": "fixtures"}, profile, report_data=report)
    if change == "new":
        assert "new.zip" not in opened
    elif change == "larger":
        assert "a.zip" not in opened
    else:
        assert "a.zip" in opened and "a.zip" not in parsed
    assert not (item / "review-artifact-custody").exists()
    assert (item / "agent-runs.jsonl").read_bytes() == b""

@pytest.mark.parametrize("case, outcome", [
    ("newer-same", "unresolved"),
    ("newer-same", "applicable"),
    ("older-same", "unresolved"),
    ("newer-other", "unresolved"),
    ("newer-unreviewed", "unresolved"),
    ("newer-alias", "unresolved"),
])
def test_current_group_decision_cannot_be_ignored_in_favor_of_an_older_individual(tmp_path, case, outcome):
    # Group registration, individual registration and the ordinary incoming
    # relocation preflight all use their actual owners. Both decisions describe
    # the same immutable synthetic measurement bytes.
    unreviewed = case == "newer-unreviewed"
    m, root, item, group, receive = group_case(
        tmp_path, names=("a", "b") if unreviewed else ("a",),
        reviewed=("b",) if unreviewed else ("a",),
    )
    seed_active(m, root, "alpha")
    work_items = root / "work-items"
    source, target = work_items / "active/alpha", work_items / "archive/2026-10/alpha"
    relocation = ("active/alpha", "archive/2026-10/alpha")
    payload = item / "fixtures/a.zip"
    content = payload.read_bytes()
    individual = {
        "schemaVersion": 2, "kind": "retained-work-attachment-assessment",
        "workItem": item.name, "ref": "fixtures/a.zip", "representation": "zip",
        "byteCount": len(content), "sha256": hashlib.sha256(content).hexdigest(),
        "role": "retained-work-attachment", "relationshipScope": "incoming-consumer-body",
        "relationshipTarget": "whole-body", "relationshipApplicability": "non-applicable",
        "applicableReading": "complete",
        "roleEvidence": "The producer retains this exact synthetic measurement.",
        "readingEvidence": "Initial independent review treated the body as a measurement.",
        "relationshipEvidence": "Initial review found no live navigation in the measurement.",
    }

    group.update(relationshipApplicability=outcome,
                 applicableReading="incomplete" if outcome == "unresolved" else "complete",
                 readingEvidence="Independent reassessment of the listed synthetic fixtures.",
                 relationshipEvidence="This reassessment does not confirm non-applicability.")
    if case == "newer-other":
        group["relationshipTarget"] = {"source": "active/beta", "destination": "archive/2026-10/beta"}

    report = item / "single-assessment.json"
    report.write_text(json.dumps(individual), encoding="utf-8")
    digest = hashlib.sha256(report.read_bytes()).hexdigest()
    ledger = item / "agent-runs.jsonl"

    def register_individual():
        minute = "01" if case == "older-same" else "00"
        date = "2026-10-04" if case == "older-same" else "2026-10-03"
        result = retained_preimage_cli(
            item, LEDGER, "--work-item", str(item), "append",
            "--role", "knowledge-archivist", "--execution-role", "internal",
            "--status", "completed", "--gate", "PASS", "--event-kind", "standalone",
            "--run-id", "synthetic-individual-a", "--scope", individual["ref"],
            "--artifact", report.name, "--artifact-revision", digest,
            "--started-at", f"{date}T00:{minute}:00Z",
            "--updated-at", f"{date}T00:{minute}:05Z", "--retained-work-attachment-assessment",
        )
        assert result.returncode == 0, result.stderr
        assert (item / "review-artifact-custody" / digest).read_bytes() == report.read_bytes()

    if case == "older-same":
        result, group_digest = receive(group)
        assert result.returncode == 0, result.stderr
        register_individual()
    else:
        register_individual()
        assert m._retained_preimage_consumer(payload, work_items, retained_relocation=relocation)
        if not unreviewed:
            m._plan_parent_archive_links(root, source, target)
        if case == "newer-alias":
            alternate = item / "FIXTURES"
            if not alternate.exists():
                alternate.mkdir()
                (alternate / "a.zip").write_bytes(content)
            same_directory = alternate.samefile(payload.parent)
            group["inventory"] = m.retained_attachment_inventory(item, "FIXTURES")
            assert group["inventory"]["complete"]
            assert group["inventory"]["members"][0]["ref"] == "FIXTURES/a.zip"
            group["reviewedMembers"] = [{"ref": "FIXTURES/a.zip", "representation": "zip"}]
            assert (alternate / "a.zip").samefile(payload) == same_directory
        result, group_digest = receive(group)
        assert result.returncode == 0, result.stderr

    before = ledger.read_bytes()
    rows = before.splitlines()
    assert len(rows) == 2
    order = ("synthetic-group-a", "synthetic-individual-a") if case == "older-same" else (
        "synthetic-individual-a", "synthetic-group-a")
    assert tuple(json.loads(row)["runId"] for row in rows) == order
    assert (item / "review-artifact-custody" / group_digest).read_bytes() == (item / "batch-assessment.json").read_bytes()
    for row in rows:
        key = hashlib.sha256(row).hexdigest() + ".json"
        assert (item / "review-artifact-custody" / "historical-pass" / key).is_file()

    if case == "newer-alias" and not same_directory:
        # On a case-sensitive namespace, two exact names can be genuinely distinct.
        # The review of the other member does not invalidate this member's prior decision.
        assert m._retained_preimage_consumer(payload, work_items, retained_relocation=relocation)
    elif case in ("newer-same", "newer-alias"):
        with pytest.raises(m.LifecycleError, match=r"incoming consumer active/custodian/fixtures/a\.zip") as refused:
            m._plan_parent_archive_links(root, source, target)
        assert refused.value.failure_id == "WI-CATEGORY-MIGRATION-INVENTORY"
        assert refused.value.detail.kind == "incoming-consumer"
        assert dict(refused.value.detail.fields)["phase"] == "relationship"
    elif unreviewed:
        # The group's actual adverse decision for b is not a decision about a.
        assert m._retained_preimage_consumer(payload, work_items, retained_relocation=relocation)
    else:
        m._plan_parent_archive_links(root, source, target)
    assert payload.read_bytes() == content and ledger.read_bytes() == before
    assert source.is_dir() and not target.exists()


def test_group_only_other_relocation_preserves_ordinary_word_admission(tmp_path):
    from test_incoming_reference_consumers import package

    m, root, item, group, receive = group_case(tmp_path, names=(), reviewed=())
    seed_active(m, root, "alpha")
    source = root / "work-items/active/alpha"
    target = root / "work-items/archive/2026-10/alpha"
    payload = item / "fixtures/example.docx"
    content = package()
    payload.write_bytes(content)
    group.update(
        inventory=m.retained_attachment_inventory(item, "fixtures"),
        reviewedMembers=[{"ref": "fixtures/example.docx", "representation": "word-ooxml"}],
        relationshipTarget={"source": "active/beta", "destination": "archive/2026-10/beta"},
        relationshipApplicability="unresolved",
        applicableReading="incomplete",
    )
    # Native Word's ordinary supported route still receives the owner ledger.
    # A present but empty ledger is not readable; seed one ordinary unrelated row.
    recorded = retained_preimage_cli(
        item, LEDGER, "--work-item", str(item), "append", "--run-id", "synthetic-observation",
        "--role", "analyst", "--execution-role", "internal", "--status", "completed",
        "--gate", "none", "--event-kind", "standalone", "--scope", "measurement",
        "--evidence", "manual-check:fixture observation",
        "--started-at", "2026-10-03T00:00:00Z", "--updated-at", "2026-10-03T00:00:05Z",
    )
    assert recorded.returncode == 0, recorded.stderr
    assert m._incoming_attachment_kind(content).admitted == "word-ooxml"
    m._plan_parent_archive_links(root, source, target)
    result, digest = receive(group)
    assert result.returncode == 0, result.stderr
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes()
    assert len(before.splitlines()) == 2
    assert (item / "review-artifact-custody" / digest).is_file()
    m._plan_parent_archive_links(root, source, target)
    assert payload.read_bytes() == content and ledger.read_bytes() == before
    assert source.is_dir() and not target.exists()

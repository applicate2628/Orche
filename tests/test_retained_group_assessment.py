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
    ("newer-disjoint", "unresolved"),
    ("newer-missing-member-replaced", "unresolved"),
])
def test_current_group_decision_cannot_be_ignored_in_favor_of_an_older_individual(tmp_path, monkeypatch, case, outcome):
    # Group registration, individual registration and the ordinary incoming
    # relocation preflight all use their actual owners. Both decisions describe
    # the same immutable synthetic measurement bytes.
    unreviewed = case in ("newer-unreviewed", "newer-missing-member-replaced")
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
        if case == "newer-disjoint":
            alternate = item / "elsewhere"
            alternate.mkdir()
            (alternate / "a.zip").write_bytes(content)
            assert not alternate.samefile(payload.parent)
            group["inventory"] = m.retained_attachment_inventory(item, "elsewhere")
            group["reviewedMembers"] = [{"ref": "elsewhere/a.zip", "representation": "zip"}]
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

    if case == "newer-missing-member-replaced":
        # Even independent-looking bytes at an exact previously claimed
        # individual locator cannot replace its required verification.
        (item / "fixtures/b.zip").unlink()
        content = b"\x89PNG\r\n\x1a\nsynthetic replacement"
        payload.write_bytes(content)
        with pytest.raises(m.LifecycleError, match=r"incoming consumer active/custodian/fixtures/a\.zip") as refused:
            m._plan_parent_archive_links(root, source, target)
        assert refused.value.failure_id == "WI-CATEGORY-MIGRATION-INVENTORY"
        assert refused.value.detail.kind == "incoming-consumer"
        assert dict(refused.value.detail.fields)["phase"] == "relationship"
    elif case == "newer-disjoint":
        # A proven disjoint directory is not a candidate member scope.
        with monkeypatch.context() as patch:
            def unrelated_member(*args, **kwargs):
                pytest.fail("disjoint group report member lookup")
            patch.setattr(m._RetainedConsumerScanPreparation, "bound_group_report", unrelated_member, raising=False)
            assert m._retained_preimage_consumer(payload, work_items, retained_relocation=relocation)
    elif case == "newer-alias" and not same_directory:
        # On a case-sensitive namespace, two exact names can be genuinely distinct.
        # The review of the other member does not invalidate this member's prior decision.
        assert m._retained_preimage_consumer(payload, work_items, retained_relocation=relocation)
    elif case in ("newer-same", "newer-alias"):
        if case == "newer-alias":
            with monkeypatch.context() as patch:
                def forbid_sibling_inventory(*args, **kwargs):
                    pytest.fail("group address lookup opened a sibling inventory")
                patch.setattr(m, "_capture_owned_directory_snapshot", forbid_sibling_inventory)
                capture = m._capture_file_identity_prefix
                def forbid_member_body(path, **kwargs):
                    if path.suffix.lower() == ".zip":
                        pytest.fail("group address lookup opened member data")
                    return capture(path, **kwargs)
                patch.setattr(m, "_capture_file_identity_prefix", forbid_member_body)
                assert not m._retained_preimage_consumer(payload, work_items, retained_relocation=relocation)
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


def test_group_alternate_native_address_does_not_depend_on_spelling(tmp_path, monkeypatch):
    # Physical group registration and historical report are real. Only the
    # consumer's alternate locator spelling is synthetic, as the test volume
    # is not assumed to support generation of native 8.3 names.
    m, root, item, group, receive = group_case(tmp_path, names=("a",), reviewed=("a",))
    group.update(relationshipApplicability="unresolved", applicableReading="incomplete")
    result, _ = receive(group)
    assert result.returncode == 0, result.stderr
    prep = m._RetainedConsumerScanPreparation()
    prep.retained_claim_targets(item)
    relative = "SYNTH~1/a.zip"
    assert prep.group_ordinals(item, relative) == [0]
    original = prep.address
    def synthetic_native_address(owner, ref, directory):
        # A test-only alternate spelling maps to the same actual native
        # ordinary metadata; no alias behavior is claimed for this volume.
        if ref == relative:
            ref = "fixtures/a.zip"
        return original(owner, ref, directory)
    monkeypatch.setattr(prep, "address", synthetic_native_address)
    assert prep.group_relationship(item, item, 0, relative,
        ("active/alpha", "archive/2026-10/alpha")) == "verified-nonpositive"


def test_group_metadata_address_drift_refuses_reuse(tmp_path, monkeypatch):
    import os
    m, root, item, group, _ = group_case(tmp_path, names=("a",), reviewed=("a",))
    payload = item / "fixtures/a.zip"
    with pytest.raises(m.LifecycleError, match="retained native address changed") as settled, \
            m.LifecycleTransaction(root) as transaction:
        token = m._CURRENT_LIFECYCLE_TRANSACTION.set(transaction)
        try:
            prep = m._RetainedConsumerScanPreparation()
            native_calls = []
            with monkeypatch.context() as patch:
                if os.name == "nt":
                    initialize = m.LifecycleWriteTarget._initialize_windows
                    def observe_native(self):
                        initialize(self)
                        _c, _w, kernel, ntdll, _types = self._native
                        create = kernel.CreateFileW
                        child = ntdll.NtCreateFile
                        def root_open(*args):
                            native_calls.append(("root", args[1], args[4], args[5]))
                            return create(*args)
                        def child_open(*args):
                            native_calls.append(("child", args[1], args[7], args[8]))
                            return child(*args)
                        kernel.CreateFileW = root_open
                        ntdll.NtCreateFile = child_open
                    patch.setattr(m.LifecycleWriteTarget, "_initialize_windows", observe_native)
                assert prep.address(item, "fixtures/a.zip", False) is not None
            if os.name == "nt":
                # Direct native observations: no read-data/list/create/delete,
                # selected kind, OPEN_REPARSE_POINT and OPEN_NO_RECALL.
                assert any(kind == "root" for kind, *_ in native_calls)
                assert any(kind == "child" for kind, *_ in native_calls)
                for kind, access, disposition, flags in native_calls:
                    assert access == 0x100080
                    assert disposition == (3 if kind == "root" else 1)
                    assert flags == (0x02300000 if kind == "root" else 0x00600020)
            # Unchanged evidence permits ordinary verification.
            transaction.verify()
            payload.rename(payload.with_name("retired.zip"))
            payload.write_bytes(b"new ordinary fixture")
            with pytest.raises(m.LifecycleError) as refused:
                transaction.verify()
            failures = [value for kind, value in transaction._binding_evidence
                        if kind == "integrity-failure" and value[1] is refused.value]
            assert len(failures) == 1 and failures[0][2] == (payload,)
        finally:
            m._CURRENT_LIFECYCLE_TRANSACTION.reset(token)
    assert settled.value is refused.value


@pytest.mark.parametrize("kind", ["png", "pdf", "word"])
def test_missing_group_member_preserves_only_independent_native_admission(tmp_path, kind):
    from test_incoming_reference_consumers import package

    m, root, item, group, receive = group_case(tmp_path, names=(), reviewed=())
    seed_active(m, root, "alpha")
    source = root / "work-items/active/alpha"
    target = root / "work-items/archive/2026-10/alpha"
    names = {"png": "logo.png", "pdf": "report.pdf", "word": "report.docx"}
    bodies = {"png": b"\x89PNG\r\n\x1a\nsynthetic image", "pdf": b"%PDF-1.7\n%%EOF\n",
              "word": package()}
    consumer = item / "fixtures" / names[kind]
    body = bodies[kind]
    consumer.write_bytes(body)
    observed = m._incoming_attachment_kind(body)
    assert observed.admitted == ("word-ooxml" if kind == "word" else kind)
    # The pre-existing Word route requires a readable owner ledger, including
    # absence of an addressed report; seed the same benign owner row for all.
    ordinary = retained_preimage_cli(
        item, LEDGER, "--work-item", str(item), "append", "--run-id", "synthetic-observation",
        "--role", "analyst", "--execution-role", "internal", "--status", "completed",
        "--gate", "none", "--event-kind", "standalone", "--scope", "measurement",
        "--evidence", "manual-check:fixture observation",
        "--started-at", "2026-10-03T00:00:00Z", "--updated-at", "2026-10-03T00:00:05Z",
    )
    assert ordinary.returncode == 0, ordinary.stderr
    m._plan_parent_archive_links(root, source, target)
    reviewed = item / "fixtures/a.zip"
    with ZipFile(reviewed, "w") as archive:
        archive.writestr("test-results.txt", "reviewed synthetic measurement")
    group.update(
        inventory=m.retained_attachment_inventory(item, "fixtures"),
        reviewedMembers=[{"ref": "fixtures/a.zip", "representation": "zip"}],
        relationshipApplicability="unresolved",
        applicableReading="incomplete",
    )
    result, digest = receive(group)
    assert result.returncode == 0, result.stderr
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes()
    assert len(before.splitlines()) == 2
    assert (item / "review-artifact-custody" / digest).is_file()
    reviewed.unlink()  # Historical group copy remains intact; only synthetic member is absent.
    if kind == "word":
        with pytest.raises(m.LifecycleError, match=r"incoming consumer active/custodian/fixtures/report\.docx") as refused:
            m._plan_parent_archive_links(root, source, target)
        assert refused.value.failure_id == "WI-CATEGORY-MIGRATION-INVENTORY"
        assert refused.value.detail.kind == "incoming-consumer"
        assert dict(refused.value.detail.fields)["cause"] == "attachment-group-unqualified"
    else:
        m._plan_parent_archive_links(root, source, target)
    assert not reviewed.exists()
    assert consumer.read_bytes() == body and ledger.read_bytes() == before
    assert source.is_dir() and not target.exists()


def test_newer_potential_group_does_not_mask_older_confirmed_group_claim(tmp_path):
    m, root, item, group, receive = group_case(tmp_path, names=("a", "b"), reviewed=("a",))
    seed_active(m, root, "alpha")
    source = root / "work-items/active/alpha"
    target = root / "work-items/archive/2026-10/alpha"
    group.update(relationshipApplicability="unresolved", applicableReading="incomplete")
    older, first_digest = receive(group)
    assert older.returncode == 0, older.stderr
    later = dict(group, runId="synthetic-group-b",
                 reviewedMembers=[{"ref": "fixtures/b.zip", "representation": "zip"}])
    report = item / "later-assessment.json"
    report.write_text(json.dumps(later), encoding="utf-8")
    digest = hashlib.sha256(report.read_bytes()).hexdigest()
    newer = retained_preimage_cli(item, LEDGER, "--work-item", str(item), "append",
        "--role", "knowledge-archivist", "--execution-role", "internal", "--status", "completed",
        "--gate", "PASS", "--event-kind", "standalone", "--run-id", later["runId"],
        "--scope", later["inventory"]["directory"], "--artifact", report.name,
        "--artifact-revision", digest, "--started-at", "2026-10-05T00:00:00Z",
        "--updated-at", "2026-10-05T00:00:05Z", "--retained-work-attachment-assessment")
    assert newer.returncode == 0, newer.stderr
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes()
    assert tuple(json.loads(row)["runId"] for row in before.splitlines()) == (
        "synthetic-group-a", "synthetic-group-b")
    for pinned in (first_digest, digest):
        assert (item / "review-artifact-custody" / pinned).is_file()
    # The later assessment no longer has its selected member. It cannot
    # erase the older actual selected address's confirmed hold merely because
    # the bytes at that address now resemble an independent native format.
    (item / "fixtures/b.zip").unlink()
    actual = item / "fixtures/a.zip"
    replacement = b"\x89PNG\r\n\x1a\nsynthetic replacement"
    actual.write_bytes(replacement)
    with pytest.raises(m.LifecycleError, match=r"incoming consumer active/custodian/fixtures/a\.zip") as refused:
        m._plan_parent_archive_links(root, source, target)
    assert refused.value.failure_id == "WI-CATEGORY-MIGRATION-INVENTORY"
    assert refused.value.detail.kind == "incoming-consumer"
    assert dict(refused.value.detail.fields)["phase"] == "relationship"
    assert actual.read_bytes() == replacement and ledger.read_bytes() == before
    assert source.is_dir() and not target.exists()


@pytest.mark.parametrize("individual_relation", ["native-alias", "disjoint", "disjoint-unavailable"])
def test_deferred_group_requires_actual_individual_absence(tmp_path, monkeypatch, individual_relation):
    m, root, item, group, receive = group_case(tmp_path, names=("a", "b"), reviewed=("b",))
    seed_active(m, root, "alpha")
    source = root / "work-items/active/alpha"
    target = root / "work-items/archive/2026-10/alpha"
    work_items = root / "work-items"
    relocation = ("active/alpha", "archive/2026-10/alpha")
    payload = item / "fixtures/a.zip"
    original = payload.read_bytes()
    identity = m._lifecycle_file_identity(payload.lstat())
    if individual_relation == "native-alias":
        selected = item / "fixtures/A.ZIP"
        if not selected.exists() or not selected.samefile(payload):
            pytest.skip("native case alias unavailable in this fixture")
    else:
        alternate = item / "individual"
        alternate.mkdir()
        if individual_relation == "disjoint-unavailable":
            # Windows direct directory paths cannot cross reparse aliases.
            # Preserve the proven unrelated ancestor but make its child absent.
            import os
            if os.name != "nt":
                pytest.skip("ordinary native Windows unrelated ancestor control")
            alternate /= "retired"
            alternate.mkdir()
        selected = alternate / "c.zip"
        selected.write_bytes(original)
        assert not selected.samefile(payload)
    ref = selected.relative_to(item).as_posix()
    assert ref != payload.relative_to(item).as_posix()
    individual = {
        "schemaVersion": 2, "kind": "retained-work-attachment-assessment",
        "workItem": item.name, "ref": ref, "representation": "zip",
        "byteCount": len(original), "sha256": hashlib.sha256(original).hexdigest(),
        "role": "retained-work-attachment", "relationshipScope": "incoming-consumer-body",
        "relationshipTarget": "whole-body", "relationshipApplicability": "non-applicable",
        "applicableReading": "complete",
        "roleEvidence": "Synthetic exact measurement.",
        "readingEvidence": "Independent review of the selected measurement.",
        "relationshipEvidence": "No live navigation in the selected body.",
    }
    report = item / "single-assessment.json"
    report.write_text(json.dumps(individual), encoding="utf-8")
    digest = hashlib.sha256(report.read_bytes()).hexdigest()
    recorded = retained_preimage_cli(item, LEDGER, "--work-item", str(item), "append",
        "--role", "knowledge-archivist", "--execution-role", "internal", "--status", "completed",
        "--gate", "PASS", "--event-kind", "standalone", "--run-id", "synthetic-individual",
        "--scope", ref, "--artifact", report.name, "--artifact-revision", digest,
        "--started-at", "2026-10-03T00:00:00Z", "--updated-at", "2026-10-03T00:00:05Z",
        "--retained-work-attachment-assessment")
    assert recorded.returncode == 0, recorded.stderr
    assert m._retained_preimage_consumer(selected, work_items, retained_relocation=relocation)
    group.update(relationshipApplicability="unresolved", applicableReading="incomplete")
    result, group_digest = receive(group)
    assert result.returncode == 0, result.stderr
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes()
    assert tuple(json.loads(row)["runId"] for row in before.splitlines()) == (
        "synthetic-individual", "synthetic-group-a")
    for pinned in (digest, group_digest):
        assert (item / "review-artifact-custody" / pinned).is_file()
    (item / "fixtures/b.zip").unlink()
    if individual_relation == "disjoint-unavailable":
        selected.unlink()
        selected.parent.rmdir()
    replacement = b"\x89PNG\r\n\x1a\nsynthetic replacement"
    payload.write_bytes(replacement)
    assert m._lifecycle_file_identity(payload.lstat()) == identity
    if individual_relation == "native-alias":
        assert selected.samefile(payload)
        with pytest.raises(m.LifecycleError, match=r"incoming consumer active/custodian/fixtures/a\.zip") as refused:
            m._plan_parent_archive_links(root, source, target)
        assert refused.value.failure_id == "WI-CATEGORY-MIGRATION-INVENTORY"
        assert refused.value.detail.kind == "incoming-consumer"
        assert dict(refused.value.detail.fields)["cause"] == "attachment-group-unqualified"
    else:
        if individual_relation == "disjoint":
            assert selected.read_bytes() == original
        else:
            assert not selected.exists() and (item / "individual").is_dir()
        # A disjoint individual should not require opening its selected leaf
        # during this consumer's deferred decision, even for metadata.
        prep = m._RetainedConsumerScanPreparation()
        capture = prep.address
        def no_disjoint_leaf(owner, candidate, directory):
            if candidate == ref and not directory:
                pytest.fail("disjoint individual leaf was opened for another consumer")
            return capture(owner, candidate, directory)
        with monkeypatch.context() as patch:
            patch.setattr(prep, "address", no_disjoint_leaf)
            assert not m._retained_preimage_consumer(payload, work_items,
                retained_relocation=relocation, scan_preparation=prep)
        assert prep.current_attachment_consumers[payload] == "group-address-uncertain"
        m._plan_parent_archive_links(root, source, target)
    assert payload.read_bytes() == replacement and ledger.read_bytes() == before
    assert source.is_dir() and not target.exists()

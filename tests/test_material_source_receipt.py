"""A material fact must be emitted by the owner of that source, not inferred from a ZIP."""
import hashlib
import json
import shutil

from zipfile import ZipFile

from test_mutate_work_item import LEDGER, load_module, retained_preimage_cli, seed_active


RUN_ID = "synthetic-retained-copy-review"


def single_case(tmp_path):
    """Use only the established single-attachment writer, independent of batch source."""
    root = tmp_path / "repo"
    seed_active(load_module(), root, "custodian")
    item = root / "work-items" / "active" / "custodian"
    (item / "agent-runs.jsonl").touch(exist_ok=True)
    source = item / "fixtures" / "a.zip"
    source.parent.mkdir()
    with ZipFile(source, "w") as archive:
        archive.writestr("observations.csv", "id,value\n1,42\n")
    with ZipFile(source) as archive:
        assert archive.namelist() == ["observations.csv"]
        assert archive.read("observations.csv") == b"id,value\n1,42\n"
    raw = source.read_bytes()
    return item, {"schemaVersion": 1, "kind": "retained-work-attachment-assessment",
        "workItem": item.name, "ref": "fixtures/a.zip", "representation": "zip",
        "byteCount": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        "role": "retained-work-attachment", "roleEvidence": "Synthetic test observations.",
        "relationshipScope": "incoming-consumer-body",
        "relationshipApplicability": "non-applicable", "applicableReading": "complete",
        "readingEvidence": "The sole CSV member was fully read.",
        "relationshipEvidence": "The observations do not declare navigation."}


def _append_args(item, report, *, receive=True, emit=True):
    pointer = item / "steward.json"
    pointer.write_text(json.dumps(report), encoding="utf-8")
    digest = hashlib.sha256(pointer.read_bytes()).hexdigest()
    args = ["--work-item",str(item),"append","--role","knowledge-archivist","--execution-role","internal",
            "--status","completed","--gate","PASS","--event-kind","standalone","--run-id",RUN_ID,
            "--scope",report["ref"],"--artifact",pointer.name,"--artifact-revision",digest,
            "--started-at","2026-10-04T00:00:00Z","--updated-at","2026-10-04T00:00:10Z"]
    if receive:
        args.append("--retained-work-attachment-assessment")
    if emit:
        args.append("--material-source-receipt")
    return args, digest


def _append(item, report, *, receive=True, emit=True):
    args, digest = _append_args(item, report, receive=receive, emit=emit)
    result = retained_preimage_cli(item,LEDGER,*args)
    facts = [json.loads(row.partition(b" ")[2]) for row in result.stdout.splitlines() if row.startswith(b"MATERIAL_SOURCE ")]
    return result, digest, facts


def test_actual_retained_writer_describes_only_its_immutable_copy(tmp_path):
    item, report = single_case(tmp_path)
    result, digest, facts = _append(item, report)
    assert result.returncode == 0, result.stderr
    physical = (item / "agent-runs.jsonl").read_bytes().splitlines()
    assert len(physical) == 1 and len(facts) == 1
    line = hashlib.sha256(physical[0]).hexdigest()
    fact = facts[0]
    assert fact == {
        "schemaVersion":1,"kind":"material-source-receipt","owner":"work-item:custodian",
        "source":f"review-artifact-custody/{digest}","sourceRevision":digest,
        "producer":"orche/retained-assessment-writer","role":"historical-evidence-copy",
        "outgoingNavigation":[],"coverage":"one-emitted-revision",
        "association":f"review-artifact-custody/historical-pass/{line}.json","runId":RUN_ID,
    }
    assert (item / fact["source"]).read_bytes() == (item / "steward.json").read_bytes()
    assert (item / fact["association"]).is_file()
    assert not any("fixtures" in str(value) for value in fact.values())
    assert "steward.json" not in str(fact)  # Neither the original report nor reviewed inputs were produced.


def test_material_receipt_writer_joins_the_existing_root_owner(tmp_path):
    item, report = single_case(tmp_path)
    ledger = item / "agent-runs.jsonl"
    original = ledger.read_bytes()
    owner = load_module()

    # A genuine concurrent lifecycle transaction owns this physical root.
    # Catalogue-integrating writes cannot publish a role while it is held.
    with owner.LifecycleTransaction(item.parent.parent, input_role="work-items-root"):
        denied, digest, facts = _append(item, report)
        assert denied.returncode != 0, denied.stdout
        assert b"another lifecycle owner holds the transaction lock" in denied.stderr
        assert not facts
        assert ledger.read_bytes() == original
        assert not (item / "review-artifact-custody" / digest).exists()

    # Releasing the existing owner permits the same actual contribution.
    placed, digest, facts = _append(item, report)
    assert placed.returncode == 0 and len(facts) == 1, placed.stderr
    assert facts[0]["coverage"] == "one-emitted-revision"
    assert (item / facts[0]["source"]).read_bytes() == (item / "steward.json").read_bytes()
    line = hashlib.sha256(ledger.read_bytes().splitlines()[0]).hexdigest()
    recovered, refacts = _read_copy(item, line)
    assert recovered.returncode == 0 and refacts == facts, recovered.stderr
    assert len(ledger.read_bytes().splitlines()) == 1


def test_material_receipt_never_changes_a_replaced_selected_item(tmp_path, monkeypatch, capsys):
    from test_agent_run_ledger import load_ledger_module

    item, report = single_case(tmp_path)
    args, digest = _append_args(item, report)
    original = (item / "agent-runs.jsonl").read_bytes()
    replacement = tmp_path / "replacement"
    displaced = tmp_path / "displaced"
    shutil.copytree(item, replacement)
    ledger_cli = load_ledger_module()
    receive = ledger_cli._receive_retained_attachment_assessment

    def changed_selection(*args, **kwargs):
        receive(*args, **kwargs)
        item.rename(displaced)
        replacement.rename(item)

    monkeypatch.setattr(ledger_cli, "_receive_retained_attachment_assessment", changed_selection)
    assert ledger_cli.main(args) == 1
    result = capsys.readouterr()
    assert "MATERIAL_SOURCE " not in result.out
    # The original and replacement are independent physical directories.
    # A refusal must leave their ledger and custody publication untouched.
    for directory in (displaced, item):
        assert (directory / "agent-runs.jsonl").read_bytes() == original
        assert not (directory / "review-artifact-custody" / digest).exists()


def test_generic_record_cannot_claim_the_writer_or_publish_a_role(tmp_path):
    item, report = single_case(tmp_path)
    before = (item / "agent-runs.jsonl").read_bytes()
    result, _, facts = _append(item, report, receive=False)
    assert result.returncode != 0 and b"requires the retained-assessment writer" in result.stderr
    assert facts == [] and (item / "agent-runs.jsonl").read_bytes() == before


def test_failed_admission_never_emits_a_material_source_receipt(tmp_path):
    item, report = single_case(tmp_path)
    payload = item / "fixtures/a.zip"
    payload.write_bytes(b"changed before admission")
    result, digest, facts = _append(item, report)
    assert result.returncode != 0 and facts == []
    assert (item / "agent-runs.jsonl").read_bytes() == b"" and not (item / "review-artifact-custody" / digest).exists()


def _read_copy(item, raw_sha, *additional):
    res = retained_preimage_cli(item, LEDGER, "--work-item", str(item), "describe-retained-copy",
        "--raw-line-sha256", raw_sha, *additional)
    facts = [json.loads(line.partition(b" ")[2]) for line in res.stdout.splitlines()
             if line.startswith(b"MATERIAL_SOURCE ")]
    return res, facts


def test_lost_receipt_rebuilt_at_producer_without_original_artifacts(tmp_path):
    item, report = single_case(tmp_path)
    result, _, facts = _append(item, report)
    assert result.returncode == 0, result.stderr
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes()
    raw_sha = hashlib.sha256(before.splitlines()[0]).hexdigest()
    association = item / facts[0]["association"]
    previous_envelope = association.read_bytes()
    # Original data can no longer be acquired -- the producer ONLY describes its own copy.
    (item / "steward.json").unlink()
    (item / "fixtures").rename(item / "retired-fixtures")
    recovered, refacts = _read_copy(item, raw_sha)
    assert recovered.returncode == 0 and refacts == facts, recovered.stderr
    assert ledger.read_bytes() == before and association.read_bytes() == previous_envelope  # No second append.


def test_recovery_never_prints_a_role_for_missing_or_unqualified_inputs(tmp_path):
    item, report = single_case(tmp_path)
    installed, digest, facts = _append(item, report)
    assert installed.returncode == 0, installed.stderr
    ledger = item / "agent-runs.jsonl"
    image = ledger.read_bytes()
    raw_sha = hashlib.sha256(image.splitlines()[0]).hexdigest()
    envelope = item / facts[0]["association"]
    snapshot = item / facts[0]["source"]
    def declines(raw=raw_sha, *flags):
        refusal, output = _read_copy(item, raw, *flags)
        assert refusal.returncode == 1 and not output, (refusal.stdout, refusal.stderr)
    declines("0"*64)  # Unknown handle is not a non-navigating source.
    original = envelope.read_bytes()
    envelope.unlink()
    declines()
    envelope.write_bytes(original)
    ledger.write_bytes(image + b"not-a-valid-record\n")
    declines()
    ledger.write_bytes(image)
    declines(raw_sha, "--ledger-max-events", "1", "--ledger-max-bytes", "8")
    snapshot.write_bytes(b"changed immutable copy")
    declines()
    assert digest == facts[0]["sourceRevision"]

def test_owner_recovery_bounds_an_oversized_replacement_before_reading_its_body(tmp_path, monkeypatch, capsys):
    from pathlib import Path
    from test_agent_run_ledger import load_ledger_module

    item, report = single_case(tmp_path)
    installed, _, facts = _append(item, report)
    assert installed.returncode == 0, installed.stderr
    physical = (item / "agent-runs.jsonl").read_bytes().splitlines()[0]
    snapshot = item / facts[0]["source"]
    with snapshot.open("wb") as fp:
        fp.truncate(4 * 1024 * 1024 + 1)  # Beyond the retained writer's actual capture limit.
    unbounded = []
    read_bytes = Path.read_bytes
    def observe_read(path):
        if path == snapshot:
            unbounded.append(path)
        return read_bytes(path)
    monkeypatch.setattr(Path, "read_bytes", observe_read)
    ledger_cli = load_ledger_module()
    rc = ledger_cli.main(["--work-item", str(item), "describe-retained-copy",
                          "--raw-line-sha256", hashlib.sha256(physical).hexdigest()])
    got = capsys.readouterr()
    assert rc == 1 and "MATERIAL_SOURCE " not in got.out
    assert not unbounded  # No Path.read_bytes of a body larger than its producer's ceiling.

"""Single V2 assessment receipt is real stock owner input, not a group claim."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from test_managed_navigation_domain import (
    INSTANT, _meter_assert_no_foreign_body, _ordinary_close_io_probe, _outputs,
    _seed_managed, _seed_managed_ordinary_pair,
)
from test_mutate_work_item import closure, load_module, tree_file_bytes
from test_retained_assessment_applicability import _scope

REF = "inputs/fixtures/one.zip"
REPORT = "single-assessment.json"
RUN = "single-v2-fixture"


def _single_fixture(mode="selected"):
    # A benign fixture supplies its actual complete content reading. No live
    # task, historical promotion, or production authority.
    measurement = b"ordinary synthetic measurement, not a navigation input"
    stream = io.BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("measurement.txt", measurement)
    body = stream.getvalue()
    with ZipFile(io.BytesIO(body)) as archive:
        assert archive.namelist() == ["measurement.txt"]
        assert archive.read("measurement.txt") == measurement
    assessment = {
        "schemaVersion": 2, "kind": "retained-work-attachment-assessment",
        "workItem": "payload-owner", "ref": REF, "byteCount": len(body),
        "sha256": hashlib.sha256(body).hexdigest(), "representation": "zip",
        "role": "retained-work-attachment", "relationshipScope": "incoming-consumer-body",
        "relationshipTarget": _scope("closing"), "relationshipApplicability": "non-applicable",
        "applicableReading": "complete",
        "readingEvidence": "The only benign fixture member was read in full.",
        "roleEvidence": "The synthetic producer retained its exact generated measurement.",
        "relationshipEvidence": "The measured body carries no incoming link to closing.",
    }
    if mode == "v1":
        assessment["schemaVersion"] = 1
        assessment.pop("relationshipTarget")
    elif mode == "wrong-move":
        assessment["relationshipTarget"] = _scope("closing", "2026-11")
    elif mode == "incomplete":
        assessment["applicableReading"] = "incomplete"
    return body, json.dumps(assessment).encode("utf-8")


def _selected_writer(module, root, body, report_bytes, *, full=False, report_ref=REPORT):
    # Actual candidate/start/status/bug producer, actual one-member report.
    if full:
        _seed_managed(module, root)
    else:
        _seed_managed_ordinary_pair(module, root)
    item = root / "work-items/active/payload-owner"
    payload = item / REF
    payload.parent.mkdir(parents=True)
    payload.write_bytes(body)
    report = item / report_ref
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_bytes(report_bytes)
    digest = hashlib.sha256(report_bytes).hexdigest()
    ledger = module._agent_run_ledger_module()
    args = ledger.build_parser().parse_args([
        "--work-item", str(item), "append",
        "--role", "knowledge-archivist", "--execution-role", "internal",
        "--status", "completed", "--gate", "PASS", "--event-kind", "standalone",
        "--run-id", RUN, "--scope", REF, "--artifact", report_ref,
        "--artifact-revision", digest,
        "--started-at", "2026-10-04T00:00:00Z",
        "--updated-at", "2026-10-04T00:00:05Z",
        "--retained-work-attachment-assessment",
    ])
    return item, payload, report, ledger, args


def _assert_settled(item, payload, report, body, report_bytes):
    ledger = item / "agent-runs.jsonl"
    rows = [json.loads(line) for line in ledger.read_bytes().splitlines()]
    event = next(row for row in rows if row["runId"] == RUN)
    digest = hashlib.sha256(report_bytes).hexdigest()
    assert event["gate"] == "PASS" and event["scope"] == [REF]
    assert event["artifactRevision"] == digest
    copy = item / "review-artifact-custody" / digest
    association = copy.parent / "historical-pass" / (
        hashlib.sha256(ledger.read_bytes().splitlines()[-1]).hexdigest() + ".json")
    assert copy.read_bytes() == report_bytes and association.is_file()
    assert payload.read_bytes() == body and report.read_bytes() == report_bytes
    return copy, association


def test_managed_owner_accepts_one_current_single_v2_assessment(tmp_path):
    # Separate child, because the actual read observer installs an audit hook.
    result = subprocess.run([sys.executable, "-B", "-c",
        "import sys; from pathlib import Path; from test_managed_single_attachment_intake import _run_single_v2_case; "
        "_run_single_v2_case(Path(sys.argv[1]))", str(tmp_path)],
        cwd=Path(__file__).parent, capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, result.stdout + result.stderr
    print(result.stdout)


def _run_single_v2_case(tmp_path):
    body, report_bytes = _single_fixture()
    # Same positive control as the exact saved RED: actual ordinary writer
    # accepts this single V2 source and its complete per-move assessment.
    ordinary = tmp_path / "ordinary"
    (ordinary / "work-items").mkdir(parents=True)
    ordinary_module = load_module()
    item, payload, report, ledger, args = _selected_writer(ordinary_module, ordinary, body, report_bytes, full=True)
    assert ledger.command_append(args) == 0
    _assert_settled(item, payload, report, body, report_bytes)
    relocation = ("active/closing", "archive/2026-10/closing")
    assert ordinary_module._validator_module().retained_attachment_relationship(
        report_bytes, relocation) == "non-applicable"
    # Independent ordinary baseline on synthetic data, not the no-read claim.
    ordinary_module.close_item(ordinary, "closing", closure(INSTANT).encode(), INSTANT)
    ordinary_status = ordinary / "work-items/active/navigation-owner/status.md"
    expected = _outputs(ordinary_module, ordinary, ordinary_status)

    root = tmp_path / "managed"
    (root / "work-items").mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        item, payload, report, ledger, args = _selected_writer(module, root, body, report_bytes, full=True)
        domain = module._CURRENT_MANAGED_NAVIGATION.get()
        ledger_path = item / "agent-runs.jsonl"
        prior = ledger_path.read_bytes()
        assert domain.files[ledger_path][0] == prior and not domain.material
        assert module._managed_retained_group_append(root, args)
        assert set(domain.material) == {payload}
        copy, association = _assert_settled(item, payload, report, body, report_bytes)
        assert {report, copy, association, ledger_path} <= domain.files.keys()
        assert domain.files[report][0] == report_bytes
        post = ledger_path.read_bytes()
        assert post.startswith(prior) and domain.files[ledger_path][0] == post
        domain.verify()

        def close():
            result = module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
            assert result.is_dir() and not (root / "work-items/active/closing").exists()

        readings = _ordinary_close_io_probe(root, module, close)
        _meter_assert_no_foreign_body(readings)
        assert any(row[2:4] == ["zip", "metadata-revision"] and row[4] > 0 for row in readings["io"])
        status = root / "work-items/active/navigation-owner/status.md"
        assert _outputs(module, root, status) == expected
        assert b"../../archive/2026-10/closing/status.md?q=1#anchor" in status.read_bytes()
        assert ledger_path.read_bytes() == post and payload.read_bytes() == body
        print(json.dumps({"ordinaryControl": True, "selectedOutputsExact": True, **readings}))


@pytest.mark.parametrize("mode", ["v1", "wrong-move", "incomplete"])
def test_managed_single_refuses_unbound_or_nonpositive_scope(tmp_path, mode):
    body, report_bytes = _single_fixture(mode)
    root = tmp_path / "owner"
    (root / "work-items").mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        item, payload, report, ledger, args = _selected_writer(module, root, body, report_bytes)
        domain = module._CURRENT_MANAGED_NAVIGATION.get()
        before = domain.files[item / "agent-runs.jsonl"]
        with pytest.raises(ValueError, match="single attachment is not fully reviewed") as refused:
            module._managed_retained_group_append(root, args)
        assert isinstance(refused.value.__cause__, module.LifecycleError)
        assert refused.value.__cause__.failure_id == module._MANAGED_NAVIGATION_FAILURE
        assert domain.invalid and not domain.material
        assert domain.files[item / "agent-runs.jsonl"] == before
        assert (item / "agent-runs.jsonl").read_bytes() == before[0]
        assert not (item / "review-artifact-custody").exists()
        assert not (item / "agent-runs.jsonl.lock").exists()
        assert payload.read_bytes() == body and report.read_bytes() == report_bytes


@pytest.mark.parametrize("mode", ["revision", "published"])
def test_managed_single_does_not_credit_changed_or_unsettled_intake(tmp_path, mode):
    body, report_bytes = _single_fixture()
    root = tmp_path / "owner"
    (root / "work-items").mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        item, payload, report, ledger, args = _selected_writer(module, root, body, report_bytes)
        domain = module._CURRENT_MANAGED_NAVIGATION.get()
        path = item / "agent-runs.jsonl"
        before = domain.files[path]
        original_observe = module._ManagedRetainedGroupIntake.observe_single_registration
        original_settle = module._ManagedRetainedGroupIntake.observe_settlement
        replacement = b"0" * len(body)

        def changed(intake, capture, revision):
            # Actual stock verifier already saw the old exact body. Change the
            # benign selected member before the native second revision sample.
            observed = payload.stat()
            payload.write_bytes(replacement)
            os.utime(payload, ns=(observed.st_atime_ns, observed.st_mtime_ns))
            return original_observe(intake, capture, revision)

        def unsettled(intake, *arguments):
            original_settle(intake, *arguments)
            raise module.LifecycleError(module._MANAGED_NAVIGATION_FAILURE,
                                        "synthetic pending single settlement refusal")

        fault = patch.object(module._ManagedRetainedGroupIntake,
            "observe_single_registration" if mode == "revision" else "observe_settlement",
            changed if mode == "revision" else unsettled)
        exception = ValueError if mode == "revision" else module.LifecycleError
        with fault, pytest.raises(exception) as refused:
            module._managed_retained_group_append(root, args)
        after = path.read_bytes()
        assert domain.invalid and not domain.material and domain.files[path] == before
        assert not (item / "agent-runs.jsonl.lock").exists()
        if mode == "revision":
            assert isinstance(refused.value.__cause__, module.LifecycleError)
            assert refused.value.__cause__.failure_id == module._MANAGED_NAVIGATION_FAILURE
            assert "changed during final registration" in str(refused.value)
            assert after == before[0] and not (item / "review-artifact-custody").exists()
            assert payload.read_bytes() == replacement
        else:
            assert refused.value.ledger_outcome == "published"
            assert after.startswith(before[0])
            _assert_settled(item, payload, report, body, report_bytes)
        with pytest.raises(module.LifecycleError):
            module._managed_retained_group_append(root, args)
        assert path.read_bytes() == after


def test_managed_single_close_refuses_changed_member_before_body_read(tmp_path):
    result = subprocess.run([sys.executable, "-B", "-c",
        "import sys; from pathlib import Path; from test_managed_single_attachment_intake import _run_single_revision_case; "
        "_run_single_revision_case(Path(sys.argv[1]))", str(tmp_path)],
        cwd=Path(__file__).parent, capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, result.stdout + result.stderr
    print(result.stdout)


def _run_single_revision_case(tmp_path):
    body, report_bytes = _single_fixture()
    root = tmp_path / "owner"
    (root / "work-items").mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        item, payload, report, ledger, args = _selected_writer(module, root, body, report_bytes)
        domain = module._CURRENT_MANAGED_NAVIGATION.get()
        assert module._managed_retained_group_append(root, args)
        active = root / "work-items/active/closing"
        selected = tree_file_bytes(active)
        board = root / "work-items/README.md"
        before = board.read_bytes()
        ledger_before = (item / "agent-runs.jsonl").read_bytes()
        observed = payload.stat()
        replacement = b"0" * len(body)
        payload.write_bytes(replacement)
        os.utime(payload, ns=(observed.st_atime_ns, observed.st_mtime_ns))

        def refused():
            with pytest.raises(module.LifecycleError) as error:
                module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
            assert error.value.failure_id == module._MANAGED_NAVIGATION_FAILURE

        readings = _ordinary_close_io_probe(root, module, refused)
        _meter_assert_no_foreign_body(readings)
        assert domain.invalid and not domain.archive.exists()
        assert tree_file_bytes(active) == selected and board.read_bytes() == before
        assert (item / "agent-runs.jsonl").read_bytes() == ledger_before
        assert payload.read_bytes() == replacement and report.read_bytes() == report_bytes
        print(json.dumps({"changedMemberRefused": True, "selectedBytesExact": True, **readings}))


def test_managed_and_ordinary_keep_live_nested_archive_report(tmp_path):
    body, original_report = _single_fixture()
    review = json.loads(original_report)
    review["relationshipEvidence"] += " The report itself discusses work-item:closing."
    report_bytes = json.dumps(review).encode("utf-8")
    root = tmp_path / "managed"
    (root / "work-items").mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        item, payload, report, ledger, args = _selected_writer(
            module, root, body, report_bytes, full=True, report_ref="archive/single-assessment.json")
        assert module._managed_retained_group_append(root, args)
        domain = module._CURRENT_MANAGED_NAVIGATION.get()
        assert domain.files[report][0] == report_bytes
        relocation = ("active/closing", "archive/2026-10/closing")
        active = root / "work-items/active/closing"
        scan = module._incoming_link_result
        ordinary = scan(root, {active}, "work-item:closing", mutable_consumers_only=True,
                        strict_consumer_reads=True, retained_relocation=relocation)
        nested = report.relative_to(root / "work-items").as_posix()
        assert any(row["consumer"] == nested for row in ordinary["references"])
        managed = []

        def observe(*call_args, **call_kwargs):
            result = scan(*call_args, **call_kwargs)
            if call_kwargs.get("_managed_navigation") is domain:
                managed.append(result["references"])
            return result

        with patch.object(module, "_incoming_link_result", observe):
            closed = module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
        assert closed == root / "work-items/archive/2026-10/closing"
        assert managed == [ordinary["references"]]
        assert report.read_bytes() == report_bytes and payload.read_bytes() == body

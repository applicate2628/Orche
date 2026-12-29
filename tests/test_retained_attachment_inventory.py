"""A complete inventory establishes exact bytes, never the relationship verdict."""
import hashlib
import json
import subprocess
import sys

import pytest

from test_mutate_work_item import LEDGER, load_module


def fixture(tmp_path, name="workbench"):
    item = tmp_path / "repo" / "work-items" / "active" / name
    group = item / "attachments"
    (group / "sub").mkdir(parents=True)
    return item, group


def test_cli_inventories_exact_inputs_without_assessing_or_registering(tmp_path):
    owner, group = fixture(tmp_path)
    (group / "z.zip").write_bytes(b"not a zip")
    (group / "sub" / "same.bin").write_bytes(b"not a zip")
    (group / "\u03b1.txt").write_bytes(b"a" * (1024 * 1024 + 17))

    def collect():
        result = subprocess.run([sys.executable, "-B", str(LEDGER), "--work-item", str(owner),
            "inventory-retained-attachments", "--directory", "attachments"],
            capture_output=True, encoding="utf-8", timeout=35)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    before = collect()
    assert before["complete"] and before["relationshipAssessment"] == "not-performed"
    assert before["owner"] == "active/workbench" and not before["unresolved"]
    refs = ["attachments/sub/same.bin", "attachments/z.zip", "attachments/\u03b1.txt"]
    assert [m["ref"] for m in before["members"]] == refs
    for row in before["members"]:
        raw = (owner / row["ref"]).read_bytes()
        assert row == {"ref": row["ref"], "byteCount": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    assert before["identityBytesRead"] == sum(m["byteCount"] for m in before["members"])
    assert before["manifestSha256"] == collect()["manifestSha256"]
    (group / "z.zip").write_bytes(b"new bytes")
    assert before["manifestSha256"] != collect()["manifestSha256"]
    (group / "new.file").write_bytes(b"")
    assert len(collect()["members"]) == 4
    assert not (owner / "agent-runs.jsonl").exists()
    assert not (owner / "review-artifact-custody").exists()


def test_resource_limits_preserve_evidence_without_complete_digest(tmp_path):
    module = load_module()
    owner, group = fixture(tmp_path)
    (group / "a.bin").write_bytes(b"12")
    (group / "z.bin").write_bytes(b"345")
    result = module.retained_attachment_inventory(owner, "attachments", max_bytes=2)
    assert not result["complete"] and result["manifestSha256"] is None
    assert [(r["ref"], r["cause"]) for r in result["unresolved"]] == [
        ("attachments/z.bin", "byte-limit")]
    assert [r["ref"] for r in result["members"]] == ["attachments/a.bin"]
    assert result["identityBytesRead"] == 2 and not result["unknownRemainder"]
    result = module.retained_attachment_inventory(owner, "attachments", max_entries=0)
    assert result["manifestSha256"] is None and result["unknownRemainder"]
    assert result["unresolved"][0]["ref"] == "attachments" and not result["members"]
    assert result["identityBytesRead"] == 0


def test_membership_change_during_capture_invalidates_affected_scope(tmp_path, monkeypatch):
    module = load_module()
    owner, group = fixture(tmp_path)
    (group / "before.bin").write_bytes(b"x")
    original = module._verify_owned_directory_snapshot

    def change(snapshot, failure_id, **kwargs):
        if snapshot.path == group:
            (group / "changed.bin").write_bytes(b"y")
        return original(snapshot, failure_id, **kwargs)

    monkeypatch.setattr(module, "_verify_owned_directory_snapshot", change)
    result = module.retained_attachment_inventory(owner, "attachments")
    assert not result["complete"] and result["unknownRemainder"] and result["manifestSha256"] is None
    assert {"ref": "attachments", "cause": "directory-changed"} in result["unresolved"]


def test_manifest_binds_owner_and_locator_and_never_walks_outside_them(tmp_path):
    module = load_module()
    a, a_group = fixture(tmp_path)
    b, b_group = fixture(tmp_path, "second")
    for g in (a_group, b_group):
        (g / "same.bin").write_bytes(b"same")
    first = module.retained_attachment_inventory(a, "attachments")
    second = module.retained_attachment_inventory(b, "attachments")
    assert first["members"] == second["members"]
    assert first["manifestSha256"] != second["manifestSha256"]
    with pytest.raises((module.LifecycleError, ValueError)):
        module.retained_attachment_inventory(a, "../second/attachments")

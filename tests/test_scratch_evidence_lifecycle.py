from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from _module_loading_support import load_module


ROOT = Path(__file__).resolve().parents[1]
MUTATOR = ROOT / "scripts" / "mutate-work-item.py"
VALIDATOR = ROOT / "scripts" / "validate-work-item-state.py"
CLASSIFIER = ROOT / "scripts" / "maintenance" / "cleanup.py"
LIFECYCLE_SCHEMA_MARKER = "Lifecycle-schema: work-items-physical-v1"
REGENERATION_MARKER = (
    "Scratch evidence: regeneration-only; all load-bearing observations retained."
)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def quick_status() -> str:
    return """---
template: quick-fix
status: active
started: 2026-08-09T00:00:00Z
updated: 2026-08-09T00:00:00Z
---

- **Task**: Exercise scratch disposition.
- **Current step**: Close the item.
- **Last result**: Evidence is terminal.
- **Next action**: Run the lifecycle owner.
"""


def closure(instant: str) -> bytes:
    return (
        f"Closed: {instant}\n"
        "Outcome: Scratch disposition completed.\n"
        "Evidence: focused lifecycle test\n"
        "Residual risk: Same-user final-syscall races remain.\n"
    ).encode("utf-8")


def ledger_events(
    slug: str,
    entry_id: str,
    *,
    disposition: str,
    proof: dict | None,
    artifact_sha: str,
) -> tuple[list[dict], str]:
    launch_id = "platform-launch-0001"
    terminal_id = "platform-terminal-0001"
    if proof and proof.get("kind") == "accepted-artifact":
        proof = {
            **proof,
            "artifactSha256": artifact_sha,
        }
    path = f".scratch/work-items/{slug}/{terminal_id}/{entry_id}"
    launch = {
        "schemaVersion": 2,
        "runId": launch_id,
        "workItem": slug,
        "role": "platform-engineer",
        "executionRole": "internal",
        "status": "running",
        "gate": "none",
        "scope": ["scratch evidence lifecycle"],
        "startedAt": "2026-08-09T00:00:00Z",
        "updatedAt": "2026-08-09T00:00:00Z",
        "eventKind": "launch",
    }
    scratch_entry = {
        "entryId": entry_id,
        "path": path,
        "disposition": disposition,
        "reason": "Owned terminal fixture.",
        "canonicalPointer": "implementation.md",
    }
    if proof is not None:
        scratch_entry["proof"] = proof
    terminal = {
        "schemaVersion": 2,
        "runId": terminal_id,
        "workItem": slug,
        "role": "platform-engineer",
        "executionRole": "internal",
        "status": "completed",
        "gate": "PASS",
        "scope": ["scratch evidence lifecycle"],
        "artifact": "implementation.md",
        "evidence": [{"kind": "artifact", "ref": "implementation.md"}],
        "startedAt": "2026-08-09T00:00:00Z",
        "updatedAt": "2026-08-09T00:01:00Z",
        "eventKind": "terminal",
        "launchRunId": launch_id,
        "scratchEvidence": [scratch_entry],
    }
    return [launch, terminal], path


def seed_item(
    root: Path,
    *,
    slug: str = "scratch-owner",
    disposition: str = "delete",
    proof_kind: str = "git-object-set",
    content: str = "recoverable scratch bytes\n",
) -> tuple[object, Path, Path, bytes]:
    mutator = load_module(MUTATOR, f"mutator_{slug}_{id(root)}")
    item = root / "work-items" / "active" / slug
    write(item / "status.md", quick_status())
    write(
        item / "bug-dispositions.json",
        json.dumps(
            {
                "schemaVersion": 1,
                "workItem": slug,
                "closedAt": "2026-08-09T01:00:00Z",
                "bugs": [],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )
    artifact_text = f"# Implementation\n\n{REGENERATION_MARKER}\n"
    write(item / "implementation.md", artifact_text)
    proof = None if disposition == "retain" else {"kind": proof_kind}
    if proof is not None and proof_kind == "accepted-artifact":
        write(root / "scripts" / "reproduce.py", "print('reproduce')\n")
        proof.update(
            {
                "producer": "scripts/reproduce.py",
                "reproduce": "python scripts/reproduce.py",
            }
        )
    events, relative = ledger_events(
        slug,
        "entry-a",
        disposition=disposition,
        proof=proof,
        artifact_sha=hashlib.sha256((item / "implementation.md").read_bytes()).hexdigest(),
    )
    write(
        item / "agent-runs.jsonl",
        "".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events),
    )
    evidence_root = root / Path(relative)
    write(evidence_root / "payload.txt", content)
    if proof_kind == "git-object-set":
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run(["git", "-C", str(root), "config", "core.autocrlf", "false"], check=True)
        # Successful disposal needs an independently retained, named Git history,
        # not a loose blob that a normal Git prune can discard.
        retained = root / "retained-source" / "payload.txt"
        write(retained, content)
        subprocess.run(["git", "-C", str(root), "add", "--", "retained-source/payload.txt"], check=True)
        subprocess.run(
            ["git", "-C", str(root), "-c", "user.name=Synthetic", "-c",
             "user.email=synthetic@example.invalid", "commit", "-qm", "Retain synthetic evidence"],
            check=True, capture_output=True,
        )
    mutator.refresh_readme(root, allow_marker_bootstrap=True)
    return mutator, item, evidence_root, (evidence_root / "payload.txt").read_bytes()


def test_classifier_is_link_safe_pure_and_git_complete(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    mutator, _item, evidence_root, before = seed_item(root)
    classifier = load_module(CLASSIFIER, "scratch_classifier")

    snapshot = classifier.classify_owned_tree(evidence_root, root)

    assert snapshot.file_count == 1
    assert snapshot.all_git_recoverable
    assert (evidence_root / "payload.txt").read_bytes() == before
    assert not list(evidence_root.parent.glob(".*.orchestrarium-delete-*"))
    assert mutator is not None


def test_close_deletes_only_proven_owned_root_after_archive_and_readme(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    mutator, _item, evidence_root, _before = seed_item(root)
    instant = "2026-08-09T01:00:00Z"

    archived = mutator.close_item(root, "scratch-owner", closure(instant), instant)

    assert archived == root / "work-items" / "archive" / "2026-08" / "scratch-owner"
    assert not evidence_root.exists()
    assert not list(evidence_root.parent.glob(".*.orchestrarium-delete-*"))
    assert "scratch-owner" in (root / "work-items" / "README.md").read_text(encoding="utf-8")


def test_close_retain_is_a_noop_and_requires_existing_pointer(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    mutator, _item, evidence_root, before = seed_item(root, disposition="retain")
    instant = "2026-08-09T01:00:00Z"

    archived = mutator.close_item(root, "scratch-owner", closure(instant), instant)

    assert archived.is_dir()
    assert (evidence_root / "payload.txt").read_bytes() == before


def test_retain_checks_only_root_metadata_and_same_item_pointer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    mutator, _item, evidence_root, before = seed_item(root, disposition="retain")
    write(evidence_root / "unique.txt", "not recoverable from Git")
    outside = root / "outside.txt"
    write(outside, "outside")
    try:
        (evidence_root / "nested-link").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable")

    classifier = mutator._scratch_classifier_module()
    monkeypatch.setattr(
        classifier,
        "classify_owned_tree",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("retain must not traverse or classify contents")
        ),
    )
    monkeypatch.setattr(mutator, "_scratch_classifier_module", lambda: classifier)

    archived = mutator.close_item(
        root,
        "scratch-owner",
        closure("2026-08-09T01:00:00Z"),
        "2026-08-09T01:00:00Z",
    )

    assert archived.is_dir()
    assert (evidence_root / "payload.txt").read_bytes() == before
    assert (evidence_root / "unique.txt").is_file()
    assert (evidence_root / "nested-link").is_symlink()


def test_readme_failure_rolls_back_archive_and_never_starts_scratch_deletion(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    mutator, _item, evidence_root, before = seed_item(root)
    instant = "2026-08-09T01:00:00Z"

    with pytest.raises(mutator.LifecycleError) as raised:
        mutator.close_item(
            root,
            "scratch-owner",
            closure(instant),
            instant,
            inject_readme_failure=True,
        )

    assert raised.value.failure_id == "WI-README-STALE"
    assert (evidence_root / "payload.txt").read_bytes() == before
    assert not list(evidence_root.parent.glob(".*.orchestrarium-delete-*"))
    assert (root / "work-items" / "active" / "scratch-owner").is_dir()
    assert not (root / "work-items" / "archive" / "2026-08" / "scratch-owner").exists()


def test_post_archive_removal_failure_is_pending_and_replay_resumes(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    mutator, _item, evidence_root, _before = seed_item(root)
    instant = "2026-08-09T01:00:00Z"
    real_remove = mutator._remove_scratch_tree

    def fail_remove(_path: Path) -> None:
        raise OSError("injected removal failure")

    mutator._remove_scratch_tree = fail_remove
    try:
        with pytest.raises(mutator.LifecycleError) as raised:
            mutator.close_item(root, "scratch-owner", closure(instant), instant)
    finally:
        mutator._remove_scratch_tree = real_remove

    assert raised.value.failure_id == "WI-SCRATCH-DISPOSITION-PENDING"
    assert not evidence_root.exists()
    tombstones = list(evidence_root.parent.glob(".*.orchestrarium-delete-*"))
    assert len(tombstones) == 1
    board = root / "work-items" / "README.md"
    before = board.stat()

    archived = mutator.close_item(root, "scratch-owner", closure(instant), instant)
    assert archived.is_dir()
    after = board.stat()
    assert (after.st_dev, after.st_ino) == (before.st_dev, before.st_ino)
    assert not tombstones[0].exists()


def test_stale_replay_publish_failure_preserves_pending_scratch(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    mutator, _, original, payload = seed_item(root)
    instant = "2026-08-09T01:00:00Z"
    args = (root, "scratch-owner", closure(instant), instant)

    def fail_remove(_path):
        raise OSError("injected removal failure")

    with monkeypatch.context() as patch:
        patch.setattr(mutator, "_remove_scratch_tree", fail_remove)
        with pytest.raises(mutator.LifecycleError) as pending:
            mutator.close_item(*args)
    assert pending.value.failure_id == "WI-SCRATCH-DISPOSITION-PENDING"
    (tombstone,) = original.parent.glob(".*.orchestrarium-delete-*")
    archive = root / "work-items/archive/2026-08/scratch-owner"
    receipts = {p: p.read_bytes() for p in (
        archive / "bug-dispositions-receipt.json",
        archive / "lifecycle-transition-receipt.json",
    )}
    board = root / "work-items/README.md"
    expected = board.read_bytes()
    tag = b"Canonical input digest: sha256:"
    i = expected.index(tag) + len(tag)
    stale = expected[:i] + (b"1" if expected[i:i+1] == b"0" else b"0") + expected[i+1:]
    board.write_bytes(stale)
    publish = mutator.LifecycleWriteTarget.publish
    attempted = []
    fault = OSError("injected README publication failure")

    def fail_board(target, data, *args, **kwargs):
        if target.path == board:
            attempted.append(data)
            raise fault
        return publish(target, data, *args, **kwargs)

    monkeypatch.setattr(mutator.LifecycleWriteTarget, "publish", fail_board)
    with pytest.raises((OSError, mutator.LifecycleError)) as failed:
        mutator.close_item(*args)
    assert failed.value is fault or failed.value.__cause__ is fault
    assert attempted == [expected]
    assert board.read_bytes() == stale
    assert all(p.read_bytes() == raw for p, raw in receipts.items())
    assert not original.exists()
    assert list(original.parent.glob(".*.orchestrarium-delete-*")) == [tombstone]
    assert (tombstone / "payload.txt").read_bytes() == payload


def test_identity_drift_after_archive_is_pending_without_deletion(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    mutator, _item, evidence_root, _before = seed_item(root)
    instant = "2026-08-09T01:00:00Z"
    real_refresh = mutator.refresh_readme

    def refresh_then_drift(refresh_root: Path, **kwargs) -> str:
        result = real_refresh(refresh_root, **kwargs)
        with (evidence_root / "payload.txt").open("a", encoding="utf-8") as stream:
            stream.write("drift\n")
        return result

    mutator.refresh_readme = refresh_then_drift
    with pytest.raises(mutator.LifecycleError) as raised:
        mutator.close_item(root, "scratch-owner", closure(instant), instant)

    assert raised.value.failure_id == "WI-SCRATCH-DISPOSITION-PENDING"
    assert evidence_root.is_dir()
    assert (root / "work-items" / "archive" / "2026-08" / "scratch-owner").is_dir()


def test_dangling_root_link_after_archive_is_pending_not_completed(tmp_path: Path) -> None:
    probe = tmp_path / "symlink-capability"
    try:
        probe.symlink_to(tmp_path / "absent", target_is_directory=True)
    except OSError as exc:
        if os.name == "nt" and getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows token lacks symlink creation privilege")
        raise
    probe.unlink()
    root = tmp_path / "repo"
    mutator, _item, evidence_root, _before = seed_item(root)
    instant = "2026-08-09T01:00:00Z"
    real_refresh = mutator.refresh_readme
    backup = evidence_root.with_name("entry-backup")

    def refresh_then_swap(refresh_root: Path, **kwargs) -> str:
        result = real_refresh(refresh_root, **kwargs)
        evidence_root.rename(backup)
        evidence_root.symlink_to(root / "missing-target", target_is_directory=True)
        return result

    mutator.refresh_readme = refresh_then_swap
    with pytest.raises(mutator.LifecycleError) as raised:
        mutator.close_item(root, "scratch-owner", closure(instant), instant)

    assert raised.value.failure_id == "WI-SCRATCH-DISPOSITION-PENDING"
    assert evidence_root.is_symlink()
    assert (backup / "payload.txt").is_file()


def test_original_and_tombstone_conflict_fails_closed_on_replay(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    mutator, _item, evidence_root, _before = seed_item(root)
    instant = "2026-08-09T01:00:00Z"
    real_remove = mutator._remove_scratch_tree
    mutator._remove_scratch_tree = lambda _path: (_ for _ in ()).throw(OSError("stop"))
    try:
        with pytest.raises(mutator.LifecycleError):
            mutator.close_item(root, "scratch-owner", closure(instant), instant)
    finally:
        mutator._remove_scratch_tree = real_remove
    write(evidence_root / "foreign.txt", "foreign")

    with pytest.raises(mutator.LifecycleError) as raised:
        mutator.close_item(root, "scratch-owner", closure(instant), instant)

    assert raised.value.failure_id == "WI-SCRATCH-DISPOSITION-CONFLICT"
    assert evidence_root.is_dir()


def test_unproven_or_unsafe_delete_fails_before_archive(tmp_path: Path) -> None:
    for case in ("unique", "link"):
        root = tmp_path / case
        mutator, item, evidence_root, before = seed_item(root)
        if case == "unique":
            write(evidence_root / "unique.txt", "not in git")
        else:
            outside = root / "outside.txt"
            write(outside, "outside")
            try:
                (evidence_root / "unsafe-link").symlink_to(outside)
            except (OSError, NotImplementedError):
                pytest.skip("symlinks are unavailable")

        with pytest.raises(mutator.LifecycleError) as raised:
            mutator.close_item(
                root,
                "scratch-owner",
                closure("2026-08-09T01:00:00Z"),
                "2026-08-09T01:00:00Z",
            )

        assert raised.value.failure_id in {"WI-SCRATCH-PROOF-FAILED", "WI-SCRATCH-UNSAFE-ENTRY"}
        assert item.is_dir()
        assert (evidence_root / "payload.txt").read_bytes() == before
        assert not (root / "work-items" / "archive").exists()


@pytest.mark.parametrize("layout", ["checkout", "bare"])
def test_accepted_artifact_does_not_cover_a_nested_repository(tmp_path: Path, layout: str) -> None:
    root = tmp_path / "repo"
    mutator, item, scratch, before = seed_item(root, proof_kind="accepted-artifact")
    if layout == "bare":
        subprocess.run(
            ["git", "init", "-q", "--bare", "--template=", str(scratch)],
            check=True, timeout=30,
        )
        head = scratch / "HEAD"
    else:
        # Even an incomplete checkout with mixed-case Git metadata needs its own owner.
        head = scratch / "checkout" / ".Git" / "HEAD"
        write(head, "ref: refs/heads/draft\n")
    original = head.read_bytes()
    instant = "2026-08-09T01:00:00Z"

    with pytest.raises(mutator.LifecycleError) as raised:
        mutator.close_item(root, item.name, closure(instant), instant)

    assert raised.value.failure_id == "WI-SCRATCH-UNSAFE-ENTRY"
    assert item.is_dir() and head.read_bytes() == original
    assert (scratch / "payload.txt").read_bytes() == before


def test_accepted_artifact_proof_checks_hash_marker_and_producer(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    mutator, item, evidence_root, _before = seed_item(root, proof_kind="accepted-artifact")
    # File names alone do not make an object store.
    write(evidence_root / "HEAD", "heading")
    write(evidence_root / "objects", "inventory")
    (evidence_root / "refs").mkdir()
    instant = "2026-08-09T01:00:00Z"

    archived = mutator.close_item(root, "scratch-owner", closure(instant), instant)
    assert archived.is_dir()
    assert not evidence_root.exists()

    stale_root = tmp_path / "stale"
    stale_mutator, stale_item, stale_evidence, stale_before = seed_item(
        stale_root, proof_kind="accepted-artifact"
    )
    with (stale_item / "implementation.md").open("a", encoding="utf-8") as stream:
        stream.write("drift\n")
    with pytest.raises(stale_mutator.LifecycleError) as raised:
        stale_mutator.close_item(
            stale_root, "scratch-owner", closure(instant), instant
        )
    assert raised.value.failure_id == "WI-SCRATCH-PROOF-FAILED"
    assert (stale_evidence / "payload.txt").read_bytes() == stale_before


def test_namespace_coverage_and_legacy_compatibility(tmp_path: Path) -> None:
    root = tmp_path / "covered"
    mutator, item, evidence_root, before = seed_item(root)
    write(evidence_root.parent / "unclaimed" / "payload.txt", "unclaimed")
    instant = "2026-08-09T01:00:00Z"
    with pytest.raises(mutator.LifecycleError) as raised:
        mutator.close_item(root, "scratch-owner", closure(instant), instant)
    assert raised.value.failure_id == "WI-SCRATCH-OWNERSHIP-INCOMPLETE"
    assert item.is_dir()
    assert (evidence_root / "payload.txt").read_bytes() == before

    legacy_root = tmp_path / "legacy"
    legacy = load_module(MUTATOR, "legacy_mutator")
    legacy_item = legacy_root / "work-items" / "active" / "legacy-item"
    write(legacy_item / "status.md", quick_status())
    write(
        legacy_item / "bug-dispositions.json",
        json.dumps(
            {
                "schemaVersion": 1,
                "workItem": "legacy-item",
                "closedAt": instant,
                "bugs": [],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )
    legacy.refresh_readme(legacy_root, allow_marker_bootstrap=True)
    archived = legacy.close_item(
        legacy_root,
        "legacy-item",
        closure(instant),
        instant,
    )
    assert archived.is_dir()
    assert LIFECYCLE_SCHEMA_MARKER in (archived / "status.md").read_text(encoding="utf-8")


def test_undeclared_canonical_namespace_blocks_close(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    mutator = load_module(MUTATOR, "undeclared_namespace_mutator")
    item = root / "work-items" / "active" / "legacy-item"
    write(item / "status.md", quick_status())
    write(
        item / "bug-dispositions.json",
        json.dumps(
            {
                "schemaVersion": 1,
                "workItem": "legacy-item",
                "closedAt": "2026-08-09T01:00:00Z",
                "bugs": [],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )
    historical_scratch = root / ".scratch" / "work-items" / "legacy-item" / "historical"
    write(historical_scratch / "keep.txt", "unowned bytes")
    mutator.refresh_readme(root, allow_marker_bootstrap=True)

    with pytest.raises(mutator.LifecycleError) as raised:
        mutator.close_item(
            root,
            "legacy-item",
            closure("2026-08-09T01:00:00Z"),
            "2026-08-09T01:00:00Z",
        )

    assert raised.value.failure_id == "WI-SCRATCH-OWNERSHIP-INCOMPLETE"
    assert item.is_dir()
    assert (historical_scratch / "keep.txt").read_text(encoding="utf-8") == "unowned bytes"


@pytest.mark.parametrize(
    "pointer",
    (
        "../../../../README.md",
        "work-items/active/sibling/implementation.md",
        "C:/absolute/implementation.md",
    ),
)
def test_scratch_pointer_must_be_inside_exact_item(tmp_path: Path, pointer: str) -> None:
    root = tmp_path / "repo"
    mutator, item, evidence_root, before = seed_item(root, proof_kind="accepted-artifact")
    write(root / "README.md", f"{REGENERATION_MARKER}\n")
    write(root / "work-items" / "active" / "sibling" / "implementation.md", REGENERATION_MARKER)
    events = [json.loads(line) for line in (item / "agent-runs.jsonl").read_text(encoding="utf-8").splitlines()]
    events[-1]["scratchEvidence"][0]["canonicalPointer"] = pointer
    (item / "agent-runs.jsonl").write_text(
        "".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events),
        encoding="utf-8",
    )

    with pytest.raises(mutator.LifecycleError) as raised:
        mutator.close_item(
            root,
            "scratch-owner",
            closure("2026-08-09T01:00:00Z"),
            "2026-08-09T01:00:00Z",
        )

    assert "WI-SCRATCH-POINTER-OUTSIDE-ITEM" in str(raised.value)
    assert item.is_dir()
    assert (evidence_root / "payload.txt").read_bytes() == before


def test_ledger_uniqueness_is_casefolded_across_events(tmp_path: Path) -> None:
    validator = load_module(VALIDATOR, "casefold_scratch_validator")
    root = tmp_path / "repo"
    _mutator, item, _evidence_root, _before = seed_item(root, disposition="retain")
    events = validator.load_jsonl(item / "agent-runs.jsonl", [])
    duplicate = json.loads(json.dumps(events[-1]))
    duplicate["runId"] = duplicate["runId"].upper()
    duplicate["launchRunId"] = events[0]["runId"]
    write(
        item / "agent-runs.jsonl",
        "".join(json.dumps(event, separators=(",", ":")) + "\n" for event in [*events, duplicate]),
    )

    errors = validator.validate_work_item(item)

    assert any("duplicate runId" in error for error in errors), errors
    assert any("WI-SCRATCH-OWNERSHIP-CONFLICT" in error for error in errors), errors


@pytest.mark.parametrize(
    "lines",
    (
        [],
        ["{a} blob 1"],
        ["{a} blob 1", "{b} blob 2", "{b} blob 2"],
        ["{a} tree 1", "{b} blob 2"],
        ["{a} blob nope", "{b} missing"],
        ["{c} blob 1", "{b} missing"],
    ),
)
def test_git_blob_batch_proof_requires_exact_well_formed_coverage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lines: list[str]
) -> None:
    classifier = load_module(CLASSIFIER, f"git_batch_{len(lines)}_{id(lines)}")
    a, b, c = "a" * 40, "b" * 40, "c" * 40

    class Result:
        returncode = 0
        stdout = "\n".join(line.format(a=a, b=b, c=c) for line in lines)

    monkeypatch.setattr(classifier.subprocess, "run", lambda *_args, **_kwargs: Result())

    assert classifier.inspect_git_object_set(tmp_path, {a, b}) is None


def test_git_blob_batch_proof_accepts_exact_blob_and_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    classifier = load_module(CLASSIFIER, "git_batch_valid")
    a, b = "a" * 40, "b" * 40

    class Result:
        returncode = 0
        stdout = f"{a} blob 12\n{b} missing\n"

    monkeypatch.setattr(classifier.subprocess, "run", lambda *_args, **_kwargs: Result())

    assert classifier.inspect_git_object_set(tmp_path, {a, b}) == {b}


def test_classifier_exposes_public_lifecycle_api() -> None:
    classifier = load_module(CLASSIFIER, "public_classifier_api")
    for name in (
        "inspect_owned_namespace",
        "inspect_root_no_follow",
        "classify_owned_tree",
        "identity_matches",
    ):
        assert callable(getattr(classifier, name))


def test_scratch_evidence_schema_is_bounded_and_terminal_only(tmp_path: Path) -> None:
    validator = load_module(VALIDATOR, "scratch_validator")
    root = tmp_path / "repo"
    _mutator, item, _evidence_root, _before = seed_item(root)
    events = validator.load_jsonl(item / "agent-runs.jsonl", [])
    terminal = events[-1]

    assert validator.validate_work_item(item) == []
    for mutation, expected in (
        ({"eventKind": "standalone"}, "scratchEvidence requires eventKind terminal"),
        ({"scratchEvidence": []}, "scratchEvidence must be a non-empty bounded list"),
        (
            {"scratchEvidence": terminal["scratchEvidence"] * (validator.MAX_SCRATCH_EVIDENCE_ENTRIES + 1)},
            "scratchEvidence must be a non-empty bounded list",
        ),
    ):
        candidate = dict(terminal)
        candidate.update(mutation)
        candidate_errors: list[str] = []
        validator.validate_event(candidate, item, set(), candidate_errors)
        assert any(expected in error for error in candidate_errors), candidate_errors

    wrong_path = json.loads(json.dumps(terminal))
    wrong_path["scratchEvidence"][0]["path"] = ".scratch/work-items/other/run/entry"
    wrong_path_errors: list[str] = []
    validator.validate_event(wrong_path, item, set(), wrong_path_errors)
    assert any("exact owner namespace" in error for error in wrong_path_errors)

    ledger = item / "duplicate.jsonl"
    ledger.write_text('{"runId":"one","runId":"two"}\n', encoding="utf-8")
    parser_errors: list[str] = []
    assert validator.load_jsonl(ledger, parser_errors) == []
    assert any("duplicate JSON key" in error for error in parser_errors)

    schema = json.loads((ROOT / "shared" / "schemas" / "agent-runs.schema.json").read_text(encoding="utf-8"))
    assert schema["properties"]["scratchEvidence"]["maxItems"] == validator.MAX_SCRATCH_EVIDENCE_ENTRIES
    scratch_condition = next(
        condition
        for condition in schema["allOf"]
        if condition.get("if", {}).get("required") == ["scratchEvidence"]
    )
    assert scratch_condition["if"]["required"] == ["scratchEvidence"]
    assert scratch_condition["then"]["properties"]["eventKind"] == {"const": "terminal"}


def test_schema_owns_parser_and_scratch_bounds(tmp_path: Path) -> None:
    validator = load_module(VALIDATOR, "schema_owned_bounds_validator")
    schema = validator.AGENT_RUN_SCHEMA
    scratch = schema["properties"]["scratchEvidence"]
    properties = scratch["items"]["properties"]

    assert validator.MAX_LEDGER_LINE_CHARS == schema["x-orchestrarium-jsonl"]["maxLineChars"]
    assert validator.MAX_LEDGER_EVENTS == schema["x-orchestrarium-jsonl"]["maxEvents"]
    assert validator.MAX_JSON_NESTING_DEPTH == schema["x-orchestrarium-jsonl"]["maxNestingDepth"]
    assert (
        validator.MAX_SCRATCH_EVIDENCE_JSON_BYTES
        == scratch["x-orchestrarium-maxRawUtf8Bytes"]
    )
    assert validator.MAX_SCRATCH_PATH_LENGTH == properties["path"]["maxLength"]
    assert validator.MAX_SCRATCH_PRODUCER_LENGTH == 512

    root = tmp_path / "repo"
    _mutator, item, _evidence_root, _before = seed_item(root, proof_kind="accepted-artifact")
    terminal = validator.load_jsonl(item / "agent-runs.jsonl", [])[-1]
    terminal["scratchEvidence"][0]["proof"]["producer"] = "p" * 513
    errors: list[str] = []
    validator.validate_event(terminal, item, set(), errors)
    assert any("producer exceeds maximum length 512" in error for error in errors), errors


def test_jsonl_reader_streams_and_strict_decoder_rejects_nested_duplicate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    validator = load_module(VALIDATOR, "streaming_strict_validator")
    ledger = tmp_path / "events.jsonl"
    ledger.write_text('{"runId":"run-valid","nested":{"key":1,"key":2}}\n', encoding="utf-8")

    monkeypatch.setattr(
        Path,
        "read_text",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("load_jsonl must stream through an open file")
        ),
    )
    errors: list[str] = []
    assert validator.load_jsonl(ledger, errors) == []
    assert any("duplicate JSON key: key" in error for error in errors), errors


@pytest.mark.parametrize("scenario", ["control", "associated", "caller-rollback"])
def test_public_close_preserves_activated_retained_observations(tmp_path: Path, scenario: str) -> None:
    associated = scenario != "control"
    helpers = load_module(ROOT / "tests/test_mutate_work_item.py", f"relocation_helpers_{id(tmp_path)}")
    root = tmp_path / "repo"
    owner, item, _scratch, _payload = seed_item(root, slug="moving-custodian", disposition="retain")
    helpers._seed_legacy_backlog(root, "obsolete-intake", {"design.md": b"# Design only -- not admitted\n\nDecision: reject.\n"})
    owner.refresh_readme(root, allow_marker_bootstrap=True)
    owner.retire_legacy_backlog(root, "obsolete-intake", b"Rejected before admission; no active history.\n", "2026-08-01T00:00:00Z")
    environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    if associated:
        payload = item / "inputs/history/opaque.saved"
        payload.parent.mkdir(parents=True)
        payload.write_bytes(b"\x82\x00synthetic historical observation\n")
        report = item / "stewardship.md"
        report.write_bytes(b"Synthetic accepted custody report; original bytes remain required.\n")
        digest = hashlib.sha256(report.read_bytes()).hexdigest()
        profile = {"kind": "artifact", "ref": payload.relative_to(item).as_posix(), "result": json.dumps({
            "schemaVersion": 1, "kind": "retained-preimage", "workItem": item.name, "purpose": "historical-only",
            "byteCount": len(payload.read_bytes()), "sha256": hashlib.sha256(payload.read_bytes()).hexdigest(),
            "provenance": {"ref": report.name, "sha256": digest, "snapshot": f"review-artifact-custody/{digest}"},
        }, sort_keys=True)}
        result = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/agent-run-ledger.py"), "--work-item", str(item),
             "append", "--run-id", "observed-custody-record", "--role", "knowledge-archivist", "--execution-role", "internal",
             "--status", "completed", "--gate", "PASS", "--event-kind", "standalone", "--scope", profile["ref"],
             "--artifact", report.name, "--artifact-revision", digest, "--evidence", f"artifact:{report.name}",
             "--evidence-json", json.dumps(profile)],
            cwd=ROOT, env=environment, capture_output=True, timeout=60,
        )
        assert result.returncode == 0, result.stdout + result.stderr
    trace = tmp_path / "observations.json"
    observer = tmp_path / "observer.py"
    observer.write_text('''import hashlib,json,runpy,sys
from pathlib import Path
source,out,*args=sys.argv[1:]; trace={"observed":{},"final":{},"readme":0,"exit":0}
def observe(frame,event,arg):
 name=frame.f_code.co_name
 if event=="return" and name=="_verify_effect_tree":
  for key,values in (("observed",frame.f_locals["before"]),("final",frame.f_locals["current"])):
   for s in values:
    if type(s).__name__=="CapturedFileSnapshot" and s.path.name=="opaque.saved":
     if key=="observed" and s.path.parents[3].name!="active":continue
     trace[key][str(s.path)]={"identity":s.identity,"length":s.length,"sha256":hashlib.sha256(s.data).hexdigest()}
 if event=="call" and name=="refresh_readme":trace["readme"]+=1
 if event=="call" and name=="__exit__" and type(frame.f_locals.get("self")).__name__=="LifecycleTransaction":trace["exit"]+=1
sys.argv=[source,*args];sys.setprofile(observe)
try:runpy.run_path(source,run_name="__main__")
finally:sys.setprofile(None);Path(out).write_text(json.dumps(trace),encoding="utf-8")
''', encoding="utf-8")
    instant = "2026-08-09T01:00:00Z"
    closure_file = tmp_path / "closure-input.md"
    closure_file.write_bytes(closure(instant))
    directory_identity = item.stat().st_dev, item.stat().st_ino
    closed = subprocess.run(
        [sys.executable, "-B", str(observer), str(MUTATOR), str(trace), "close", "--root", str(root),
         "--slug", item.name, "--closure-file", str(closure_file), "--terminal-instant", instant,
         *(["--inject-readme-failure", "after-canonical"] if scenario == "caller-rollback" else [])],
        cwd=ROOT, env=environment, capture_output=True, timeout=60,
    )
    assert closed.returncode == (1 if scenario == "caller-rollback" else 0), closed.stdout + closed.stderr
    result = json.loads(trace.read_text(encoding="utf-8"))
    archived = root / "work-items/archive/2026-08" / item.name
    current = item if scenario == "caller-rollback" else archived
    assert current.is_dir() and (current.stat().st_dev, current.stat().st_ino) == directory_identity
    assert result["exit"] > 0
    if scenario == "caller-rollback":
        assert not archived.exists() and b"WI-README-STALE" in closed.stdout
    else:
        assert not item.exists() and result["readme"] > 0
    if associated:
        assert len(result["observed"]) == 1
        for old, original in result["observed"].items():
            moved = current / Path(old).relative_to(item)
            assert result["final"][str(moved)] == original
            assert [moved.stat().st_dev, moved.stat().st_ino] == original["identity"]
            assert len(moved.read_bytes()) == original["length"]
            assert hashlib.sha256(moved.read_bytes()).hexdigest() == original["sha256"]
    else:
        assert result["observed"] == result["final"] == {}
    print("ACTIVATED_PUBLIC_CLOSE", scenario, closed.returncode, len(result["observed"]), "original proofs/readback preserved")


@pytest.mark.parametrize("operation", ["retire", "close"])
def test_public_unsettled_relocation_preserves_original_and_reappeared_tree(tmp_path: Path, operation: str) -> None:
    oracle = tmp_path / "unsettled-oracle.py"
    facts_path = tmp_path / "unsettled-facts.json"
    oracle.write_text('''import hashlib,importlib.util,inspect,json,sys
from pathlib import Path
source,temporary,operation=Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]
sys.path.insert(0,str(source/"tests"))
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module);return module
owner=load("unsettled_owner",source/"scripts/mutate-work-item.py")
root=temporary/"repo"
if operation=="retire":
 helpers=load("unsettled_legacy",source/"tests/test_mutate_work_item.py")
 original,_=helpers._seed_legacy_backlog(root,"rejected-input",{"design.md":b"original reviewed input\\n","nested/proof.md":b"original nested proof\\n"})
 owner.refresh_readme(root,allow_marker_bootstrap=True)
 request=temporary/"disposition.md";request.write_bytes(b"Rejected synthetic input before admission.\\n")
 args=["retire-legacy-backlog","--root",str(root),"--slug",original.name,"--disposition-file",str(request),"--terminal-instant","2026-08-01T00:00:00Z"]
else:
 helpers=load("unsettled_scratch",source/"tests/test_scratch_evidence_lifecycle.py")
 _,original,_,_=helpers.seed_item(root,disposition="retain")
 request=temporary/"closure-input.md";request.write_bytes(helpers.closure("2026-08-09T01:00:00Z"))
 args=["close","--root",str(root),"--slug",original.name,"--closure-file",str(request),"--terminal-instant","2026-08-09T01:00:00Z"]
def identity(path):
 info=path.lstat();return [info.st_dev,info.st_ino]
def tree(path):
 return {leaf.relative_to(path).as_posix():{"identity":identity(leaf),"length":len(leaf.read_bytes()),"sha256":hashlib.sha256(leaf.read_bytes()).hexdigest()} for leaf in path.rglob("*") if leaf.is_file()}
facts={"originalIdentity":identity(original),"injected":False}
verify=owner.LifecycleTransaction._verify_observation_map
finalize=owner.LifecycleOutcomeComposer.finalize
def record_outcome(self):
 result=finalize(self);facts["rollback"]=result.rollback;facts["primary"]=str(result.primary);facts["cleanup"]=[{"phase":row.phase,"failureId":row.failure_id} for row in result.cleanup_failures];return result
def inject(self,observations,**kwargs):
 verify(self,observations,**kwargs);movement=self._active_relocation
 if not facts["injected"] and movement is not None and movement.source==original and not original.exists():
  destination=movement.destination;facts.update(injected=True,destination=str(destination),stagedIdentity=identity(destination),stagedBefore=tree(destination),observationCount=len(observations))
  original.mkdir()
  names=["foreign.txt"] if operation=="retire" else ["closure.md","status.md"]
  for name in names:(original/name).write_bytes(("foreign reappeared "+name+" must survive\\n").encode())
  facts.update(foreignIdentity=identity(original),foreignBefore=tree(original))
  raise owner.LifecycleError("TEST-CALLER-PRIMARY","injected failure after verified directory candidate")
owner.LifecycleTransaction._verify_observation_map=inject;owner.LifecycleOutcomeComposer.finalize=record_outcome
try:facts["publicExit"]=owner.main(args)
finally:
 owner.LifecycleTransaction._verify_observation_map=verify;owner.LifecycleOutcomeComposer.finalize=finalize
 staged=Path(facts["destination"]) if facts["injected"] else None
 facts.update(foreignAfterIdentity=identity(original),foreignAfter=tree(original),stagedExists=staged.exists() if staged else False,stagedAfterIdentity=identity(staged) if staged and staged.exists() else None,stagedAfter=tree(staged) if staged and staged.exists() else None)
 (temporary/"unsettled-facts.json").write_text(json.dumps(facts),encoding="utf-8")
print("UNSETTLED_PUBLIC",operation,json.dumps(facts),flush=True)
raise SystemExit(facts["publicExit"])
''', encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-B", str(oracle), str(ROOT), str(tmp_path), operation],
        cwd=ROOT, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, timeout=60,
    )
    assert result.returncode == 1 and b"TEST-CALLER-PRIMARY" in result.stdout, result.stdout + result.stderr
    facts = json.loads(facts_path.read_text(encoding="utf-8"))
    assert facts["injected"] and facts["observationCount"] > 0
    assert facts["stagedExists"] and facts["stagedAfterIdentity"] == facts["originalIdentity"] == facts["stagedIdentity"]
    assert facts["stagedAfter"] == facts["stagedBefore"]
    assert facts["foreignAfterIdentity"] == facts["foreignIdentity"]
    assert facts["foreignAfter"] == facts["foreignBefore"]
    assert facts["rollback"] == "incomplete" and "injected failure" in facts["primary"]
    assert facts["cleanup"] == [
        {"phase": "rollback-parent-chain", "failureId": "WI-LIFECYCLE-RELOCATION-ROLLBACK"},
        {"phase": "transaction-verification", "failureId": "WI-CATEGORY-MIGRATION-INVENTORY"},
    ]
    print("UNSETTLED_PUBLIC_PRESERVED", operation, "original/foreign IDs and bytes; rollback incomplete")

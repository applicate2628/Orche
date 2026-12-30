from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mutate-work-item.py"


@pytest.fixture
def owner(tmp_path):
    name = "current_bug_source_owner_test"
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    root = tmp_path / "repo"
    (root / "work-items" / "bugs").mkdir(parents=True)
    return module, root


def record(slug, context, *, status="open", body="Observed a reproducible failure."):
    return (
        f"# Bug: {slug}\n\n"
        f"- id: {slug}\n"
        f"- context: {context}\n"
        f"- status: {status}\n"
        "- severity: medium\n\n"
        f"{body}\n"
    ).encode("utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bug(root, slug):
    return root / "work-items" / "bugs" / f"{slug}.md"


def test_first_context_link_is_published_by_existing_owner(owner, monkeypatch):
    m, root = owner
    unrelated = bug(root, "foreign")
    foreign = record("foreign", "task-b", body="Unrelated source must remain untouched.")
    unrelated.write_bytes(foreign)
    original_capture = m._capture_file_snapshot

    def capture(path, *args, **kwargs):
        assert Path(path) != unrelated, "producer must not read an unrelated bug body"
        return original_capture(path, *args, **kwargs)

    monkeypatch.setattr(m, "_capture_file_snapshot", capture)
    image = record("first", "task-a")
    receipt = m.create_current_bug_record(root, "first", image)

    assert bug(root, "first").read_bytes() == image
    assert receipt["beforeContext"] is None
    assert receipt["beforeSha256"] is None
    assert receipt["afterContext"] == "task-a"
    assert receipt["afterSha256"] == digest(image)
    assert receipt["state"] == "created"
    assert receipt["boardProjection"] == "not-refreshed"
    assert receipt["completeContextInventory"] is False
    assert unrelated.read_bytes() == foreign


def test_existing_context_cannot_be_rebound_by_creation(owner):
    m, root = owner
    original = record("selected", "task-b", status="triaged")
    chosen = bug(root, "selected")
    chosen.write_bytes(original)
    foreign = bug(root, "foreign")
    foreign_before = record("foreign", "task-b")
    foreign.write_bytes(foreign_before)

    with pytest.raises(m.LifecycleError):
        m.create_current_bug_record(root, "selected", record("selected", "task-a"))

    assert chosen.read_bytes() == original
    assert foreign.read_bytes() == foreign_before
    assert set(m._context_bug_files(root, "task-a", selected_placeholders=frozenset())) == set()
    assert set(m._context_bug_files(root, "task-b", selected_placeholders=frozenset())) == {"selected", "foreign"}
    assert not hasattr(m, "write_current_bug_record"), "no unsupported replace path may remain exposed"


def test_second_producer_can_create_unrelated_source_without_global_revision(owner, monkeypatch):
    m, root = owner
    first = record("first", "task-a")
    first_path = bug(root, "first")
    m.create_current_bug_record(root, "first", first)
    original_capture = m._capture_file_snapshot

    def capture(path, *args, **kwargs):
        assert Path(path) != first_path, "a second producer cannot read the unrelated source"
        return original_capture(path, *args, **kwargs)

    monkeypatch.setattr(m, "_capture_file_snapshot", capture)
    second = record("second", "task-b")
    receipt = m.create_current_bug_record(root, "second", second)
    assert receipt["beforeContext"] is None
    assert receipt["afterContext"] == "task-b"
    assert bug(root, "second").read_bytes() == second
    assert first_path.read_bytes() == first


def test_matching_existing_revision_is_not_a_replayed_creation(owner, monkeypatch):
    m, root = owner
    wanted = record("same", "task-a")
    chosen = bug(root, "same")
    chosen.write_bytes(wanted)

    def no_stage(*args, **kwargs):
        raise AssertionError("occupied source must not create a staging effect")

    monkeypatch.setattr(m.LifecycleWriteTarget, "stage_create", no_stage)
    with pytest.raises(m.LifecycleError):
        m.create_current_bug_record(root, "same", wanted)
    assert chosen.read_bytes() == wanted


def test_archived_identity_cannot_be_recreated(owner):
    m, root = owner
    archived = root / "work-items" / "bugs" / "archive" / "2026-09" / "old.md"
    archived.parent.mkdir(parents=True)
    original = record("old", "task-b", status="fixed")
    archived.write_bytes(original)
    with pytest.raises(m.LifecycleError):
        m.create_current_bug_record(root, "old", record("old", "task-a"))
    assert archived.read_bytes() == original
    assert not bug(root, "old").exists()


@pytest.mark.parametrize("image", [
    record("same", "task-a") + b"- context: task-b\n",
    record("same", "task-a", status="fixed"),
    record("same", "task-a", status="triaged"),
])
def test_ambiguous_or_non_open_source_is_not_created(owner, image):
    m, root = owner
    with pytest.raises(m.LifecycleError):
        m.create_current_bug_record(root, "same", image)
    assert not bug(root, "same").exists()


def test_public_cli_exposes_creation_only(owner, tmp_path, capsys):
    m, root = owner
    candidate = tmp_path / "candidate.md"
    wanted = record("cli-case", "task-a")
    candidate.write_bytes(wanted)
    cmd = ["create-current-bug-record", "--root", str(root), "--slug", "cli-case",
           "--record-file", str(candidate)]
    with pytest.raises(SystemExit):
        m.main(cmd)
    capsys.readouterr()
    with pytest.raises(SystemExit):
        m.main(cmd + ["--apply", "--expected-sha256", digest(wanted)])
    capsys.readouterr()
    assert m.main(cmd + ["--apply"]) == 0
    assert bug(root, "cli-case").read_bytes() == wanted
    result = capsys.readouterr().out
    assert '"state": "created"' in result
    assert '"afterContext": "task-a"' in result
    candidate.write_bytes(record("cli-case", "task-b"))
    assert m.main(cmd + ["--apply"]) == 1
    assert bug(root, "cli-case").read_bytes() == wanted


def test_create_race_preserves_foreign_source_without_recovery_replacement(owner, monkeypatch):
    m, root = owner
    chosen = bug(root, "new")
    foreign = record("new", "task-b", body="A direct writer published first.")
    wanted = record("new", "task-a")
    actual_promote = m.LifecycleWriteTarget.promote_create

    def foreign_first(self, image):
        if self.path == chosen:
            chosen.write_bytes(foreign)
        return actual_promote(self, image)

    with monkeypatch.context() as patch:
        patch.setattr(m.LifecycleWriteTarget, "promote_create", foreign_first)
        with pytest.raises((m.LifecycleError, OSError)):
            m.create_current_bug_record(root, "new", wanted)

    assert chosen.read_bytes() == foreign
    assert set(m._context_bug_files(root, "task-a", selected_placeholders=frozenset())) == set()
    with pytest.raises(m.LifecycleError):
        m.create_current_bug_record(root, "new", wanted)
    assert chosen.read_bytes() == foreign


def test_cooperative_writer_cannot_enter_live_owner_creation(owner, monkeypatch):
    from threading import Event, Thread

    m, root = owner
    selected = bug(root, "selected")
    first_image = record("selected", "task-a")
    second_image = record("selected", "task-c")
    acquired, release = Event(), Event()
    first_result = []
    actual_promote = m.LifecycleWriteTarget.promote_create

    def hold(self, image):
        if self.path == selected:
            acquired.set()
            if not release.wait(20):
                raise AssertionError("fixture failed to release the first owner")
        return actual_promote(self, image)

    def writer_one():
        try:
            first_result.append(m.create_current_bug_record(root, "selected", first_image))
        except BaseException as exc:
            first_result.append(exc)

    monkeypatch.setattr(m.LifecycleWriteTarget, "promote_create", hold)
    thread = Thread(target=writer_one)
    thread.start()
    try:
        assert acquired.wait(20), "first writer never reached its held owner effect"
        with pytest.raises(m.LifecycleError):
            m.create_current_bug_record(root, "selected", second_image)
        assert not selected.exists()
    finally:
        release.set()
        thread.join(20)
    assert not thread.is_alive()
    assert len(first_result) == 1
    assert isinstance(first_result[0], dict), repr(first_result)
    assert selected.read_bytes() == first_image
    with pytest.raises(m.LifecycleError):
        m.create_current_bug_record(root, "selected", second_image)
    assert selected.read_bytes() == first_image


def test_first_bug_can_initialize_missing_canonical_registry(owner):
    m, root = owner
    (root / "work-items" / "bugs").rmdir()
    image = record("initial", "task-a")
    receipt = m.create_current_bug_record(root, "initial", image)
    assert receipt["beforeContext"] is None
    assert receipt["afterContext"] == "task-a"
    assert bug(root, "initial").read_bytes() == image


@pytest.mark.parametrize("context", ("standalone", "adjacent-finding"))
def test_canonical_unattached_contexts_remain_supported(owner, context):
    m, root = owner
    image = record("initial", context)
    receipt = m.create_current_bug_record(root, "initial", image)
    assert receipt["afterContext"] == context
    assert bug(root, "initial").read_bytes() == image

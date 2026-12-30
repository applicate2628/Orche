"""Visible compatibility writes take the same project transaction as close."""
from test_agent_run_ledger import load_ledger_module, run_ledger
from test_mutate_work_item import load_module


def test_legacy_init_cannot_change_selected_live_namespace_during_lifecycle(tmp_path):
    owner = load_module()
    root = tmp_path / "selected"
    other = tmp_path / "independent"
    original = b"# Legacy status\n\nKeep this operator note.\n"

    def legacy(project):
        item = project / "work-items" / "active" / "legacy"
        item.mkdir(parents=True)
        (item / "status.md").write_bytes(original)
        return item

    selected, unrelated = legacy(root), legacy(other)
    absent = selected.parent / "not-created"
    with owner.LifecycleTransaction(root, input_role="repository-root"):
        for target in (absent, selected):
            result = run_ledger(target, "init")
            assert result.returncode == 1, result.stdout
            assert "WI-LIFECYCLE-LOCK-HELD" in result.stderr
        assert not absent.exists()
        assert (selected / "status.md").read_bytes() == original
        assert not (selected / "agent-runs.jsonl").exists()
        independent = run_ledger(unrelated, "init")
        assert independent.returncode == 0, independent.stderr

    # Use the public entry in the former holder process after its scope ends.
    assert load_ledger_module().main(["--work-item", str(selected), "init"]) == 0
    assert "Keep this operator note." in (selected / "status.md").read_text(encoding="utf-8")
    assert (selected / "agent-runs.jsonl").read_bytes() == b""


def test_init_after_close_cannot_recreate_archived_id_but_free_recovery_still_works(tmp_path):
    from test_mutate_work_item import closure, seed_active, write_empty_bug_dispositions

    owner = load_module()
    root = tmp_path / "project"
    slug = "selected"
    instant = "2026-12-29T01:00:00Z"
    seed_active(owner, root, slug)
    write_empty_bug_dispositions(root, slug, instant)
    archived = owner.close_item(root, slug, closure(instant).encode(), instant)
    active = root / "work-items" / "active" / slug
    board = root / "work-items" / "README.md"
    before = {path: path.read_bytes() for path in (board, archived / "closure.md", archived / "status.md")}

    for _ in range(2):
        result = run_ledger(active, "init")
        assert result.returncode == 1, result.stdout
        assert "WI-CATEGORY-DUAL-LOCATION" in result.stderr and slug in result.stderr
        assert not active.exists()
        assert owner.resolve_category(root, f"work-item:{slug}") == archived
        assert all(path.read_bytes() == data for path, data in before.items())

    free = active.with_name("free-legacy-recovery")
    result = run_ledger(free, "init")
    assert result.returncode == 0, result.stderr
    assert (free / "agent-runs.jsonl").read_bytes() == b""
    assert (free / "status.md").is_file()


def test_free_compat_init_does_not_enumerate_an_unrelated_archive_collection(tmp_path, monkeypatch):
    from pathlib import Path

    work_items = tmp_path / "project" / "work-items"
    foreign = work_items / "archive" / "2026-11" / "foreign-history"
    (foreign / "nested").mkdir(parents=True)
    (foreign / "notes.bin").write_bytes(b"private historical data")
    free = work_items / "active" / "manual"
    iterdir = Path.iterdir

    def observed(path):
        assert not path.is_relative_to(foreign), "compat init enumerated unrelated historical material"
        return iterdir(path)

    monkeypatch.setattr(Path, "iterdir", observed)
    assert load_ledger_module().main(["--work-item", str(free), "init"]) == 0
    assert (free / "agent-runs.jsonl").read_bytes() == b""


def test_compat_init_does_not_promote_a_backlog_record_or_legacy_folder(tmp_path):
    work_items = tmp_path / "project" / "work-items"
    backlog = work_items / "backlog"
    legacy = backlog / "from-folder"
    legacy.mkdir(parents=True)
    candidate = backlog / "from-file.md"
    candidate.write_bytes(b"Task: pending\n")
    for name in ("from-file", "from-folder"):
        active = work_items / "active" / name
        result = run_ledger(active, "init")
        assert result.returncode == 1 and "WI-CATEGORY-DUAL-LOCATION" in result.stderr
        assert not active.exists()
    assert candidate.read_bytes() == b"Task: pending\n" and legacy.is_dir()


def test_compat_init_refuses_selected_unbound_archive_without_touching_it(tmp_path):
    work_items = tmp_path / "project" / "work-items"
    slot = work_items / "archive" / "2026-11" / "selected"
    slot.mkdir(parents=True)
    leaf = slot / "note.md"
    original = b"Unclassified historical material\n"
    leaf.write_bytes(original)
    active = work_items / "active" / "selected"
    result = run_ledger(active, "init")
    assert result.returncode == 1, result.stdout
    assert "WI-ARCHIVE-ENTITY-UNBOUND" in result.stderr and "selected" in result.stderr
    assert not active.exists() and leaf.read_bytes() == original
    recovery = active.with_name("free-recovery")
    result = run_ledger(recovery, "init")
    assert result.returncode == 0, result.stderr
    assert (recovery / "agent-runs.jsonl").read_bytes() == b""
    assert leaf.read_bytes() == original

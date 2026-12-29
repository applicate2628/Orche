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

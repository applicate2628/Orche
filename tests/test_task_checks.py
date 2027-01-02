"""Regression checks for the optional task selection command."""

import pytest

from scripts.maintenance import task_checks


def inputs(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "orche-2.0-work.csv").write_text(
        "task,open_ids,scope,owner,anchor,requires,deliverable,acceptance\n"
        "A,ONE TWO,Windows,F,file.py,B,Read,Keep unchanged\n"
        "B,THREE FOUR,Windows,G,file.py,,Inspect,Report\n"
        "C,FIVE,Windows,E,other.py,,Plan,Review\n", encoding="utf-8")
    (docs / "orche-2.0-requirements.csv").write_text(
        "id,support,test,test_case\n"
        "ONE,direct,tests/test_a.py:20,First::test_read\n"
        "TWO,related,tests/test_b.py:5,test_more\n"
        "THREE,related,tests/test_a.py:2,First::test_read\n"
        "FOUR,direct,tests/test_a.py:1,Other::test_read\n"
        "FIVE,none,,\n", encoding="utf-8")
    return docs


def test_one_run_keeps_classes_and_indirect_coverage(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(task_checks, "DOCS", inputs(tmp_path))
    monkeypatch.setattr(task_checks, "snapshot", lambda: "stable")
    calls = []
    monkeypatch.setattr(pytest, "main", lambda args: calls.append(args) or 1)
    assert task_checks.main(["A", "B", "C"]) == 0
    output = capsys.readouterr()
    assert not calls
    assert "THREE" in output.out and "related" in output.out and "FIVE" in output.out
    assert task_checks.main(["--brief", "A", "C"]) == 0
    brief = capsys.readouterr().out
    assert "Requires B." in brief and "Keep unchanged" in brief and "FIVE" in brief
    assert not calls
    assert task_checks.main(["--run", "A", "B", "C"]) == 1
    assert len(calls) == 1
    assert [arg for arg in calls[0] if arg.startswith("tests/")] == [
        "tests/test_a.py::First::test_read", "tests/test_a.py::Other::test_read",
        "tests/test_b.py::test_more",
    ]


def test_no_fallback_to_whole_suite_or_partial_selection(tmp_path, monkeypatch):
    docs = inputs(tmp_path)
    monkeypatch.setattr(task_checks, "DOCS", docs)
    monkeypatch.setattr(task_checks, "snapshot", lambda: "stable")
    monkeypatch.setattr(pytest, "main", lambda args: pytest.fail("unexpected broad run"))
    for args in (["C"], ["A", "UNKNOWN"]):
        with pytest.raises(SystemExit, match="2"):
            task_checks.main(["--run", *args])
    path = docs / "orche-2.0-requirements.csv"
    path.write_text(path.read_text().replace("tests/test_a.py:20", "--collect-only:20"))
    with pytest.raises(SystemExit, match="2"):
        task_checks.main(["A", "--run"])


def test_changed_checkout_invalidates_a_clean_test_result(tmp_path, monkeypatch):
    import os
    import subprocess
    from scripts.maintenance import validation_inputs

    docs = inputs(tmp_path)
    path = docs / "orche-2.0-work.csv"
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.setattr(validation_inputs, "ROOT", tmp_path)
    monkeypatch.setattr(task_checks, "DOCS", docs)

    def changed(args):
        original = path.stat()
        path.write_bytes(path.read_bytes().replace(b"Read", b"Edit"))
        os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
        return 0

    monkeypatch.setattr(pytest, "main", changed)
    assert task_checks.main(["--run", "A"]) == 1


def test_estimate_deduplicates_dependencies_and_stops_at_accepted_rows(tmp_path, monkeypatch, capsys):
    docs = inputs(tmp_path)
    monkeypatch.setattr(task_checks, "DOCS", docs)
    sheet = docs / "orche-2.0-work.csv"
    sheet.write_text(
        "task,scope,requires,total_low,total_high\n"
        "A,Windows,B C,1,2\n"
        "B,Windows,C D,0.5,1\n"
        "C,Windows accepted,D,1,3\n"
        "D,Windows,,2,4\n"
        "E,Hub,D,3,5\n"
        "F,Windows,D F,1,1\n"
        "G,Unit,,0.5,1\n", encoding="utf-8")
    assert task_checks.main(["--estimate", "A", "E", "B"]) == 0
    assert "4 open tasks | 6.5–12 person-days" in capsys.readouterr().out
    assert task_checks.main(["--estimate", "C"]) == 0
    assert "0 open tasks | 0–0 person-days" in capsys.readouterr().out
    for task in ("F", "G", "UNKNOWN"):
        with pytest.raises(SystemExit, match="2"):
            task_checks.main(["--estimate", "A", task])
        assert not capsys.readouterr().out


def test_breakdown_attributes_checks_once_and_refuses_stale_totals(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(task_checks, "DOCS", tmp_path)
    sheet = tmp_path / "orche-2.0-work.csv"
    rows = (
        "task,scope,work,requires,change_low,change_high,check_low,check_high,total_low,total_high\n"
        "A,Windows,Refactor,D,1,2,0.5,1,1.5,3\n"
        "B,Windows,Integration,A,2,4,1,2,3,6\n"
        "C,Windows,Check,A B,0,0,2,3,2,3\n"
        "D,Windows accepted,Change,,4,5,1,2,5,7\n"
    )
    sheet.write_text(rows, encoding="utf-8")
    assert task_checks.main(["--breakdown", "A", "C"]) == 0
    output = capsys.readouterr().out
    assert "3 open tasks | 6.5–12 person-days" in output
    assert "Refactor | 1 | 1–2 | 0.5–1 | 1.5–3" in output
    assert "Total | 3 | 3–6 | 3.5–6 | 6.5–12" in output
    assert "No open prerequisites | A\n" in output
    for replacement in ("1,2,0.5,1,1.5,4", "1,2,1,0.5,2,2.5", "1,2,,1,1.5,3"):
        sheet.write_text(rows.replace("1,2,0.5,1,1.5,3", replacement), encoding="utf-8")
        for mode in ("--estimate", "--breakdown"):
            with pytest.raises(SystemExit, match="2"):
                task_checks.main([mode, "C"])
            assert not capsys.readouterr().out


def test_windows_receipt_requires_team_and_pool_work_without_optional_scopes():
    """A missing grant dependency must not make a smaller QA1 look complete."""
    rows = task_checks._index("work", "task")
    pending = ["QA1"]
    reached = set()
    while pending:
        key = pending.pop()
        if key in reached:
            continue
        reached.add(key)
        row = rows[key]
        assert row["scope"] in {"Windows", "Windows accepted"}, key
        if row["scope"] == "Windows":
            pending.extend(row["requires"].split())

    assert {"RUN3", "RUN5", "ADM1", "ADM2", "OBS1", "BIL3"} <= reached
    assert {k for k, row in rows.items() if row["scope"] == "Windows"} <= reached
    assert {"RUN5", "ADM1"} <= set(rows["ADM2"]["requires"].split())
    assert {"RUN3", "ROU2", "OBS1", "BIL3"} <= set(rows["ADM1"]["requires"].split())

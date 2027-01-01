"""One controlled owner session: actual producer deltas, not a caller-supplied complete list."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_incoming_reference_consumers import package
from test_mutate_work_item import closure, load_module, staged_status, tree_file_bytes, write_empty_bug_dispositions

def _ordinary_close_io_probe(root, module, close):
    """Child-only physical observation; none of these wrappers supply owner data."""
    import builtins
    import io
    import os
    from collections import Counter
    from contextlib import ExitStack
    from functools import wraps
    from unittest.mock import patch
    from test_mutate_work_item import closure

    work = root / "work-items"
    foreign = work / "active" / "payload-owner"
    fixtures = foreign / "inputs" / "fixtures"
    watched = {p: "zip" for p in fixtures.iterdir()} if fixtures.is_dir() else {}
    watched[foreign / "agent-runs.jsonl"] = "unrelated-ledger"
    names = {os.path.normcase(str(p)): kind for p, kind in watched.items()}
    names[os.path.normcase(str(fixtures))] = "fixture-directory"
    ids = {(s.st_dev, s.st_ino): kind for p, kind in watched.items() if (s := p.stat()).st_ino}
    first_ledger_stack = {}
    phase = ["entry"]
    attempt, counters = "apply", Counter()

    def kind(value):
        if isinstance(value, int):
            try:
                s = os.fstat(value)
                return ids.get((s.st_dev, s.st_ino))
            except OSError:
                return None
        if isinstance(value, (str, bytes, os.PathLike)):
            return names.get(os.path.normcase(os.path.abspath(os.fsdecode(value))))
        return None

    def tally(what, metric, n=1):
        if what:
            counters[(attempt, phase[-1], what, metric)] += n

    def audit(event, args):
        if event in {"open", "os.scandir", "os.listdir", "shutil.copyfile"}:
            what = kind(args[0])
            tally(what, event)
            if event == "open" and what == "unrelated-ledger" and (key := f"{attempt}/{phase[-1]}") not in first_ledger_stack:
                frame = sys._getframe(1)
                names_here = []
                while frame is not None and len(names_here) < 14:
                    if frame.f_code.co_filename.endswith("mutate-work-item.py"):
                        names_here.append(f"{frame.f_code.co_name}:{frame.f_lineno}")
                    frame = frame.f_back
                first_ledger_stack[key] = names_here

    class ReadMeter:
        def __init__(self, raw, what):
            self.raw, self.what = raw, what

        def __getattr__(self, attr):
            return getattr(self.raw, attr)

        def __enter__(self):
            self.raw.__enter__()
            return self

        def __exit__(self, *args):
            return self.raw.__exit__(*args)

        def read(self, *args):
            data = self.raw.read(*args)
            assert isinstance(data, bytes), "unexpected text read of an IO sentinel"
            tally(self.what, "bytes-read", len(data))
            return data

    def meter(open_file):
        @wraps(open_file)
        def observed(file, *args, **kwargs):
            stream = open_file(file, *args, **kwargs)
            what = kind(file)
            if what is None:
                return stream
            tally(what, "streams")
            return ReadMeter(stream, what)
        return observed

    def mark(function, tag):
        @wraps(function)
        def observed(*args, **kwargs):
            phase.append(tag)
            try:
                return function(*args, **kwargs)
            finally:
                phase.pop()
        return observed

    raw_stat = Path.stat
    def path_stat(self, *args, **kwargs):
        tally(kind(self), "path-stat")
        return raw_stat(self, *args, **kwargs)

    sys.addaudithook(audit)
    with ExitStack() as scope:
        for name, tag in (
            ("_preflight_readme", "board-before"), ("_plan_parent_archive_links", "incoming"),
            ("_replace_lifecycle_directory", "transfer"), ("refresh_readme", "board-refresh"),
            ("_verify_parent_archive_link_targets", "verify-links"),
            ("_verify_archived_bug_dispositions", "verify-receipt"), ("_verify_settlement", "settle"),
        ):
            scope.enter_context(patch.object(module, name, mark(getattr(module, name), tag)))
        scope.enter_context(patch.object(Path, "stat", path_stat))
        known_revision = module._managed_navigation_revision
        def observe_revision(path):
            tally(kind(path), "metadata-revision")
            return known_revision(path)
        scope.enter_context(patch.object(module, "_managed_navigation_revision", observe_revision))
        scope.enter_context(patch.object(builtins, "open", meter(builtins.open)))
        scope.enter_context(patch.object(io, "open", meter(io.open)))
        close()
    # The parent compares full canonical bytes on disk after the measured child exits.
    return {"io": [[*key, value] for key, value in sorted(counters.items())], "firstLedgerStack": first_ledger_stack}



def _staged(label):
    text = staged_status("unused").replace("Reopens: unused\n", "").replace("Reopen the archived concern.", label)
    return text.encode("utf-8")


def _seed_managed(module, root, *, unrelated_href=False):
    for name in ("closing", "navigation-owner", "payload-owner"):
        module.create_candidate(root, name, f"Task: {name}\nNext action: Start.\nupdated: 2026-07-31T00:00:00Z\n".encode())
        module.start_item(root, name, _staged(name))
    status = root / "work-items/active/navigation-owner/status.md"
    module.update_status(root, "navigation-owner", _staged("navigation-owner") + b"\n[proof](../closing/status.md?q=1#anchor)\n")
    if unrelated_href:
        module.update_status(root, "payload-owner", _staged("payload-owner") + b"\n[own](admission.md)\n")
    module.create_current_bug_record(root, "independent-bug", b"# Bug: Independent\n\n- id: independent-bug\n- context: payload-owner\n- status: open\n")
    write_empty_bug_dispositions(root, "closing", INSTANT)
    return status


def _outputs(module, root, status):
    archive = root / "work-items/archive/2026-10/closing"
    return tuple(p.read_bytes() for p in (root / "work-items/README.md", archive / module.BUG_DISPOSITIONS_RECEIPT,
                                             archive / "lifecycle-transition-receipt.json", status))


def _meter_assert_no_foreign_body(readings):
    assert not [r for r in readings["io"] if r[2] in {"zip", "unrelated-ledger"} and
                r[3] in {"open", "streams", "bytes-read", "shutil.copyfile"}], readings


INSTANT = "2026-10-24T00:00:00Z"


@pytest.mark.parametrize("mode", ["success", "unknown-1", "unknown-378", "late-before", "late-after", "revision", "unqualified-href"])
def test_managed_domain_real_producers_and_explicit_close(tmp_path, mode):
    # Separate process: the audit hook cannot be removed.
    result = subprocess.run([sys.executable, "-B", "-c",
        "import sys; from pathlib import Path; from test_managed_navigation_domain import _run_managed_case; "
        "_run_managed_case(Path(sys.argv[1]), sys.argv[2])", str(tmp_path), mode],
        cwd=Path(__file__).parent, capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    print(result.stdout)


def _run_managed_case(tmp, mode):
    from unittest.mock import patch
    root = tmp / "managed"
    (root / "work-items").mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        status = _seed_managed(module, root, unrelated_href=mode == "success")
        if mode == "unqualified-href":
            module.update_status(root, "payload-owner", _staged("payload-owner") + b"\n[outside](../../../outside.md)\n")
        active = root / "work-items/active/closing"
        foreign = root / "work-items/active/payload-owner"
        fixtures = foreign / "inputs/fixtures"
        late = foreign / "first-link.md"
        if mode.startswith("unknown-"):
            fixtures.mkdir(parents=True)
            for index in range(int(mode.partition("-")[2])):
                (fixtures / f"{index:03}.zip").write_bytes(package(word=False))
        if mode == "revision":
            ledger = foreign / "agent-runs.jsonl"
            info = ledger.stat()
            original = ledger.read_bytes()
            replacement = original.replace(b"candidate -> active", b"Candidate -> active")
            assert len(replacement) == len(original) and replacement != original
            ledger.write_bytes(replacement)
            os.utime(ledger, ns=(info.st_atime_ns, info.st_mtime_ns))
        selected_before = tree_file_bytes(active)
        board_before = (root / "work-items/README.md").read_bytes()
        status_before = status.read_bytes()
        old_plan = module._plan_parent_archive_links
        old_move = module._replace_lifecycle_directory
        def add_after_plan(*args, **kwargs):
            result = old_plan(*args, **kwargs)
            late.write_bytes(b"[late](../closing/status.md)\n")
            return result
        def add_after_move(source, target, *args, **kwargs):
            result = old_move(source, target, *args, **kwargs)
            if source == active:
                late.write_bytes(b"[late](../closing/status.md)\n")
            return result
        def close():
            if mode == "success":
                result = module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
                assert result.is_dir() and not active.exists()
            else:
                with pytest.raises(module.LifecycleError) as error:
                    module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
                assert error.value.failure_id == "WI-MANAGED-NAVIGATION-INCOMPLETE"
                assert active.is_dir() and not (root / "work-items/archive/2026-10/closing").exists()
                assert tree_file_bytes(active) == selected_before
                assert (root / "work-items/README.md").read_bytes() == board_before
                assert status.read_bytes() == status_before
        with patch.object(module, "_plan_parent_archive_links", add_after_plan if mode == "late-before" else old_plan), \
             patch.object(module, "_replace_lifecycle_directory", add_after_move if mode == "late-after" else old_move):
            readings = _ordinary_close_io_probe(root, module, close)
        _meter_assert_no_foreign_body(readings)
        print(json.dumps(readings, separators=(",", ":")))
        if mode.startswith("late-"):
            assert late.read_bytes() == b"[late](../closing/status.md)\n"
            assert b"../closing/status.md?q=1#anchor" in status.read_bytes()
    if mode == "success":
        ordinary = tmp / "ordinary"
        (ordinary / "work-items").mkdir(parents=True)
        comparison_status = _seed_managed(module, ordinary, unrelated_href=True)
        module.close_item(ordinary, "closing", closure(INSTANT).encode(), INSTANT)
        assert _outputs(module, root, status) == _outputs(module, ordinary, comparison_status)
        assert b"../../archive/2026-10/closing/status.md?q=1#anchor" in status.read_bytes()


def _seed_selected_only(module, root):
    module.create_candidate(root, "closing", b"Task: closing\nNext action: Start.\nupdated: 2026-07-31T00:00:00Z\n")
    module.start_item(root, "closing", _staged("closing"))
    write_empty_bug_dispositions(root, "closing", INSTANT)
    return root / "work-items/active/closing"


def test_managed_session_rejects_replaced_repository_around_same_items(tmp_path):
    root = tmp_path / "original"
    items = root / "work-items"
    items.mkdir(parents=True)
    module = load_module()
    retired = tmp_path / "old-repository"
    with module._managed_navigation_domain(root, "closing", INSTANT):
        active = _seed_selected_only(module, root)
        before = tree_file_bytes(active)
        board = (items / "README.md").read_bytes()
        repo_identity = module._lifecycle_file_identity(root.lstat())
        items_identity = module._lifecycle_file_identity(items.lstat())
        # No lifecycle transaction is held between the real owner operations.
        # Replace the independent repository directory while retaining precisely
        # the admitted work-items subtree and selected item physical identities.
        os.replace(root, retired)
        root.mkdir()
        os.replace(retired / "work-items", items)
        assert module._lifecycle_file_identity(root.lstat()) != repo_identity
        assert module._lifecycle_file_identity(items.lstat()) == items_identity
        with pytest.raises(module.LifecycleError) as error:
            module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
        assert error.value.failure_id == "WI-MANAGED-NAVIGATION-INCOMPLETE"
        assert tree_file_bytes(active) == before and (items / "README.md").read_bytes() == board
        assert not (items / "archive/2026-10/closing").exists()
        assert not (root / ".scratch").exists(), "no lifecycle lock may be created in the replacement repository"


def test_managed_session_refuses_borrowed_thread_before_transaction(tmp_path, monkeypatch):
    import contextvars
    import threading

    root = tmp_path / "repository"
    (root / "work-items").mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        active = _seed_selected_only(module, root)
        before = tree_file_bytes(active)
        board = (root / "work-items/README.md").read_bytes()
        owner = threading.current_thread()
        admissions, results = [], []
        original = module.LifecycleTransaction.__enter__
        def entered(transaction):
            if threading.current_thread() is not owner:
                admissions.append(True)
            return original(transaction)
        monkeypatch.setattr(module.LifecycleTransaction, "__enter__", entered)

        def attempted():
            try:
                module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
            except module.LifecycleError as error:
                results.append(error.failure_id)
            else:
                results.append("unexpected-success")

        borrowed = contextvars.copy_context()
        worker = threading.Thread(target=lambda: borrowed.run(attempted))
        worker.start()
        worker.join(60)
        assert not worker.is_alive()
        assert results == ["WI-MANAGED-NAVIGATION-INCOMPLETE"]
        assert not admissions, "foreign thread must not enter a lifecycle transaction with the borrowed session"
        assert active.is_dir() and tree_file_bytes(active) == before
        assert (root / "work-items/README.md").read_bytes() == board
        # A rejected borrower did not consume or invalidate the actual owner's capability.
        assert module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT).is_dir()


@pytest.mark.skipif(not hasattr(os, "fork"), reason="requires real POSIX fork inheritance")
def test_managed_session_refuses_inherited_process_before_transaction(tmp_path):
    # Spawn a clean Python process for the real fork, outside any pytest thread.
    result = subprocess.run([sys.executable, "-B", "-c",
        "import sys; from pathlib import Path; from test_managed_navigation_domain import _fork_managed_owner; "
        "_fork_managed_owner(Path(sys.argv[1]))", str(tmp_path)],
        cwd=Path(__file__).parent, capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr


def _fork_managed_owner(tmp):
    root = tmp / "repository"
    items = root / "work-items"
    items.mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        # An actual empty controlled session suffices to exercise inheritance,
        # before any material or selected-item acquisition is permitted.
        parent_pid = os.getpid()
        receiver, sender = os.pipe()
        child = os.fork()
        if child == 0:
            os.close(receiver)
            admissions = []
            original = module.LifecycleTransaction.__enter__
            def entered(transaction):
                admissions.append(True)
                return original(transaction)
            module.LifecycleTransaction.__enter__ = entered
            outcome = "unexpected-success"
            try:
                module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
            except module.LifecycleError as error:
                outcome = error.failure_id
            except BaseException as error:
                outcome = type(error).__name__
            os.write(sender, json.dumps({"pid": os.getpid(), "outcome": outcome, "admissions": admissions}).encode())
            os.close(sender)
            os._exit(0)
        os.close(sender)
        with os.fdopen(receiver, "rb") as pipe:
            result = json.loads(pipe.read())
        _, status = os.waitpid(child, 0)
        assert os.waitstatus_to_exitcode(status) == 0
        assert result["pid"] == child and child != parent_pid
        assert result["outcome"] == "WI-MANAGED-NAVIGATION-INCOMPLETE", result
        assert not result["admissions"], result
        assert not tuple(items.iterdir())
        module._CURRENT_MANAGED_NAVIGATION.get().verify()

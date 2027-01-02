"""One controlled owner session: actual producer deltas, not a caller-supplied complete list."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_incoming_reference_consumers import package
from test_mutate_work_item import closure, load_module, staged_status, tree_file_bytes, write_empty_bug_dispositions

def _ordinary_close_io_probe(root, module, close, *, owner_names=("payload-owner",)):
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
    watched = {}
    fixture_dirs = []
    for owner in owner_names:
        foreign = work / "active" / owner
        fixtures = foreign / "inputs" / "fixtures"
        fixture_dirs.append(fixtures)
        if fixtures.is_dir():
            watched.update((p, "zip") for p in fixtures.iterdir())
        watched[foreign / "agent-runs.jsonl"] = "unrelated-ledger"
    names = {os.path.normcase(str(p)): kind for p, kind in watched.items()}
    names.update((os.path.normcase(str(p)), "fixture-directory") for p in fixture_dirs)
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


@pytest.mark.parametrize("count,mode", [(1, "close"), (378, "close"), (1, "revision"), (2, "unreviewed"),
                                        (1, "late-before"), (1, "late-after"), (1, "bounded"),
                                        (1, "post-placement"), (1, "unknown-placement")])
def test_managed_group_intake_actual_owner(tmp_path, count, mode):
    # The observer is child-only, like the existing H50 controlled cases.
    result = subprocess.run([sys.executable, "-B", "-c",
        "import sys; from pathlib import Path; from test_managed_navigation_domain import _run_group_intake; "
        "_run_group_intake(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3])",
        str(tmp_path), str(count), mode], cwd=Path(__file__).parent,
        capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, result.stdout + result.stderr
    print(result.stdout)


@pytest.mark.parametrize("option,value", [
    ("--ledger-max-events", "1"),
    ("--ledger-max-bytes", "1"),
    ("--transition-max-intent-bytes", "1"),
    ("--transition-max-inventory-bytes", "1"),
    ("--transition-max-inventory-entries", "1"),
    ("--transition-output-max-intent-bytes", "1"),
    ("--transition-output-max-inventory-bytes", "1"),
    ("--transition-output-max-inventory-entries", "1"),
    ("--transition-read-admission", "selected-native"),
])
def test_managed_group_refuses_explicit_resource_field(tmp_path, option, value):
    from unittest.mock import patch
    root = tmp_path / "owner"
    (root / "work-items").mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        ledger = module._agent_run_ledger_module()
        args = ledger.build_parser().parse_args([
            "--work-item", str(root / "work-items/active/payload-owner"),
            "append", "--role", "knowledge-archivist", "--execution-role", "internal",
            "--status", "completed", "--gate", "PASS", "--scope", "fixtures",
            "--retained-work-attachment-assessment", option, value,
        ])
        domain = module._CURRENT_MANAGED_NAVIGATION.get()
        with patch.object(module, "_agent_run_ledger_module") as selected:
            selected.side_effect = AssertionError("explicit resource input reached source selection")
            with pytest.raises(module.LifecycleError, match="explicit resource or read admission"):
                module._managed_retained_group_append(root, args)
            selected.assert_not_called()
        assert domain.invalid and not domain.files and not domain.material
        assert not tuple((root / "work-items").iterdir())


def _run_group_intake(tmp_path, count, mode):
    """Actual stock group intake, then separately measured selected close."""
    from test_retained_group_assessment import group_case
    from unittest.mock import patch
    import hashlib

    names = tuple(f"{index:03}" for index in range(count))
    reviewed = names[:-1] if mode == "unreviewed" else names
    source = tmp_path / "ordinary-group-template"
    source.mkdir()
    _, _, source_item, group, _ = group_case(source, names=names, reviewed=reviewed)
    root = tmp_path / "managed-group"
    (root / "work-items").mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        status = _seed_managed(module, root)
        foreign = root / "work-items/active/payload-owner"
        active = root / "work-items/active/closing"
        fixture_dir = foreign / "inputs/fixtures"
        fixture_dir.mkdir(parents=True)
        for name in names:
            leaf = name + ".zip"
            (fixture_dir / leaf).write_bytes((source_item / "fixtures" / leaf).read_bytes())
        group.update(workItem="payload-owner", memberDependency="exact-set",
                     inventory=module.retained_attachment_inventory(foreign, "inputs/fixtures"),
                     reviewedMembers=[{"ref": f"inputs/fixtures/{name}.zip", "representation": "zip"} for name in reviewed],
                     relationshipTarget={"source": "active/closing", "destination": "archive/2026-10/closing"},
                     relationshipEvidence="All listed synthetic fixture content contains no resolvable link to closing.")
        report = foreign / "batch-assessment.json"
        report.write_text(json.dumps(group), encoding="utf-8")
        digest = hashlib.sha256(report.read_bytes()).hexdigest()
        ledger_path = foreign / "agent-runs.jsonl"
        ledger_before = ledger_path.read_bytes()
        ledger = module._agent_run_ledger_module()
        args = ledger.build_parser().parse_args([
            "--work-item", str(foreign), "append", "--role", "knowledge-archivist",
            "--execution-role", "internal", "--status", "completed", "--gate", "PASS",
            "--event-kind", "standalone", "--run-id", group["runId"], "--scope", group["inventory"]["directory"],
            "--artifact", report.name, "--artifact-revision", digest,
            "--started-at", "2026-10-04T00:00:00Z", "--updated-at", "2026-10-04T00:00:05Z",
            "--retained-work-attachment-assessment",
            *(["--ledger-max-events", "1", "--ledger-max-bytes", "1"] if mode == "bounded" else []),
        ])
        domain = module._CURRENT_MANAGED_NAVIGATION.get()
        if mode == "bounded":
            before = tree_file_bytes(foreign)
            with (patch.object(module, "_agent_run_ledger_module", side_effect=AssertionError("source selected")),
                  patch.object(module, "LifecycleTransaction", side_effect=AssertionError("root transaction entered"))):
                with pytest.raises(module.LifecycleError, match="explicit resource or read admission"):
                    module._managed_retained_group_append(root, args)
            assert domain.invalid and not domain.material
            assert tree_file_bytes(foreign) == before
            assert ledger_path.read_bytes() == ledger_before
            assert not (foreign / "review-artifact-custody").exists()
            print(json.dumps({"mode": mode, "count": count, "qualifiedIntake": False, "effects": 0}))
            return
        if mode in ("post-placement", "unknown-placement"):
            def refuse_managed_settlement(_intake, *_args):
                raise module.LifecycleError(module._MANAGED_NAVIGATION_FAILURE,
                                            "synthetic post-placement admission refusal")
            original_observe = module.LifecycleWriteTarget._observe_qualified_placement
            def unavailable_native_observation(target, record, original):
                if target.path == ledger_path:
                    raise OSError("synthetic native placement observation unavailable")
                return original_observe(target, record, original)
            with (patch.object(module._ManagedRetainedGroupIntake, "observe_settlement",
                               refuse_managed_settlement) if mode == "post-placement"
                  else patch.object(module.LifecycleWriteTarget, "_observe_qualified_placement",
                                    unavailable_native_observation)):
                with pytest.raises(module.LifecycleError, match="ledger placement") as refused:
                    module._managed_retained_group_append(root, args)
            expected_outcome = "published" if mode == "post-placement" else "unknown"
            assert refused.value.ledger_outcome == expected_outcome
            assert domain.invalid and not domain.material
            # Real stock placement happened before the injected observation
            # failure. The managed refusal must not erase the event/custody.
            ledger_after = ledger_path.read_bytes()
            assert ledger_after.startswith(ledger_before)
            assert len(ledger_after.splitlines()) == len(ledger_before.splitlines()) + 1
            assert json.loads(ledger_after.splitlines()[-1])["runId"] == group["runId"]
            copy = foreign / "review-artifact-custody" / digest
            association = copy.parent / "historical-pass" / (hashlib.sha256(ledger_after.splitlines()[-1]).hexdigest() + ".json")
            assert copy.read_bytes() == report.read_bytes() and association.is_file()
            with pytest.raises(module.LifecycleError):
                module._managed_retained_group_append(root, args)
            assert ledger_path.read_bytes() == ledger_after
            assert active.is_dir() and not domain.archive.exists()
            print(json.dumps({"mode": mode, "count": count, "qualifiedIntake": False,
                              "ledgerOutcome": expected_outcome, "retainedEvents": 1, "replayed": False}))
            return
        if mode == "unreviewed":
            with pytest.raises((module.LifecycleError, ValueError), match="not fully reviewed"):
                module._managed_retained_group_append(root, args)
            assert domain.invalid and not domain.material and ledger_path.read_bytes() == ledger_before
            assert not (foreign / "review-artifact-custody").exists()
            print(json.dumps({"mode": mode, "count": count, "qualifiedIntake": False}))
            return
        # Existing actual append, locks and final registration produce proof;
        # the caller never supplies a list of accepted source postimages.
        intake_reads = []
        inventory_owner = module.retained_attachment_inventory
        def observe_intake(*parameters, **options):
            result = inventory_owner(*parameters, **options)
            intake_reads.append({"bytes": result["identityBytesRead"], "complete": result["complete"],
                                 "finalManagedDescriptor": options.get("_managed_observation") is not None})
            return result
        with patch.object(module, "retained_attachment_inventory", observe_intake):
            assert module._managed_retained_group_append(root, args)
        assert intake_reads and all(row["complete"] for row in intake_reads)
        assert [row["finalManagedDescriptor"] for row in intake_reads] == [False, True]
        assert all(row["bytes"] == group["inventory"]["identityBytesRead"] for row in intake_reads)
        assert not domain.invalid
        domain.verify()
        ledger_after = ledger_path.read_bytes()
        assert ledger_after.startswith(ledger_before)
        raw_event = ledger_after.splitlines(keepends=True)[-1]
        event = json.loads(raw_event)
        assert event["runId"] == group["runId"]
        copy_path = foreign / "review-artifact-custody" / digest
        association = foreign / "review-artifact-custody" / "historical-pass" / (hashlib.sha256(ledger_after.splitlines()[-1]).hexdigest() + ".json")
        assert copy_path.read_bytes() == report.read_bytes()
        assert association.is_file()
        assert set(domain.material) == {fixture_dir / (name + ".zip") for name in names}
        # No blanket suffix/custody classification: every actual text role
        # is enrolled from its exact observed source and may be a candidate.
        assert {report, copy_path, association, ledger_path} <= domain.files.keys()
        if mode == "revision":
            leaf = fixture_dir / (names[0] + ".zip")
            before = leaf.stat()
            leaf.write_bytes(b"0" * before.st_size)
            os.utime(leaf, ns=(before.st_atime_ns, before.st_mtime_ns))
            def refused():
                with pytest.raises(module.LifecycleError) as error:
                    module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
                assert error.value.failure_id == module._MANAGED_NAVIGATION_FAILURE
            readings = _ordinary_close_io_probe(root, module, refused)
            assert active.exists() and domain.invalid
            _meter_assert_no_foreign_body(readings)
            print(json.dumps({"mode": mode, "count": count, "qualifiedIntake": True, "closeRefused": True, **readings}))
            return
        selected_before = tree_file_bytes(active)
        status_before = status.read_bytes()
        board = root / "work-items/README.md"
        board_before = board.read_bytes()
        if mode.startswith("late-"):
            # A non-cooperating editor replaces exactly one reviewed physical
            # member before/after transfer. Prepare its inert bytes outside
            # the observed root so the selected-close meter observes no test
            # body read/write on the watched member.
            watched = fixture_dir / (names[0] + ".zip")
            replacement = tmp_path / "later-member"
            replacement_data = b"changed synthetic member"
            replacement.write_bytes(replacement_data)
            old_plan = module._plan_parent_archive_links
            old_move = module._replace_lifecycle_directory
            def after_plan(*args, **kwargs):
                result = old_plan(*args, **kwargs)
                os.replace(replacement, watched)
                return result
            def after_move(source, target, *args, **kwargs):
                result = old_move(source, target, *args, **kwargs)
                if source == active:
                    os.replace(replacement, watched)
                return result
            def refused():
                with pytest.raises(module.LifecycleError) as error:
                    module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
                assert error.value.failure_id == module._MANAGED_NAVIGATION_FAILURE
            with (patch.object(module, "_plan_parent_archive_links", after_plan if mode == "late-before" else old_plan),
                  patch.object(module, "_replace_lifecycle_directory", after_move if mode == "late-after" else old_move)):
                readings = _ordinary_close_io_probe(root, module, refused)
            readings["firstLedgerStack"] = dict(readings["firstLedgerStack"])
            _meter_assert_no_foreign_body(readings)
            assert domain.invalid and active.exists()
            assert not (root / "work-items/archive/2026-10/closing").exists()
            assert tree_file_bytes(active) == selected_before
            assert status.read_bytes() == status_before and board.read_bytes() == board_before
            assert watched.read_bytes() == replacement_data
            assert ledger_path.read_bytes() == ledger_after
            print(json.dumps({"mode": mode, "count": count, "qualifiedIntake": True,
                              "closeRefused": True, "rollbackSelectedBytesExact": True,
                              "foreignReplacementPreserved": True, "intakeReads": intake_reads, **readings}))
            return
        # Same actual accepted group and same physical input, but the stock
        # strict close does not have the explicit managed source session.
        # This is an independent refusal control, outside measured intake/close.
        token = module._CURRENT_MANAGED_NAVIGATION.set(None)
        try:
            with pytest.raises(module.LifecycleError) as historical:
                module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
            assert historical.value.failure_id == "WI-CATEGORY-MIGRATION-INVENTORY"
            assert "historical group relationship" in str(historical.value)
        finally:
            module._CURRENT_MANAGED_NAVIGATION.reset(token)
        assert tree_file_bytes(active) == selected_before and status.read_bytes() == status_before
        assert board.read_bytes() == board_before
        domain.verify()
        def close():
            archive = module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
            assert archive.is_dir() and not active.exists()
        readings = _ordinary_close_io_probe(root, module, close)
        readings["firstLedgerStack"] = dict(readings["firstLedgerStack"])
        _meter_assert_no_foreign_body(readings)
        assert any(row[2:4] == ["zip", "metadata-revision"] and row[4] > 0 for row in readings["io"]), readings
        output = _outputs(module, root, status)
        assert b"../../archive/2026-10/closing/status.md?q=1#anchor" in output[-1]
        assert ledger_path.read_bytes() == ledger_after and report.read_bytes() == copy_path.read_bytes()
        print(json.dumps({"mode": mode, "count": count, "qualifiedIntake": True,
                          "strictHistoricalRefusal": True, "selectedOutputReference": True,
                          "intakeReads": intake_reads, **readings}))

def _ordinary_managed_later_args(ledger, item, run_id="ordinary-later"):
    return ledger.build_parser().parse_args([
        "--work-item", str(item), "append", "--role", "lead",
        "--execution-role", "main", "--status", "completed", "--gate", "none",
        "--event-kind", "standalone", "--run-id", run_id,
        "--scope", "ordinary later lifecycle observation",
        "--started-at", "2026-10-04T00:01:00Z",
        "--updated-at", "2026-10-04T00:01:01Z",
    ])


def test_managed_ordinary_later_append_actual_owner(tmp_path):
    root = tmp_path / "managed-ordinary"
    (root / "work-items").mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        _seed_managed(module, root)
        domain = module._CURRENT_MANAGED_NAVIGATION.get()
        item = root / "work-items/active/payload-owner"
        path = item / "agent-runs.jsonl"
        before = path.read_bytes()
        assert domain.files[path][0] == before
        ledger = module._agent_run_ledger_module()
        args = _ordinary_managed_later_args(ledger, item)
        assert ledger.active_work_item(args, "append") == item
        from unittest.mock import patch
        acquired = []
        original_lock = ledger._create_ledger_lock

        def observe_lock(lock):
            transaction = module._CURRENT_LIFECYCLE_TRANSACTION.get()
            assert transaction is not None and transaction.repository_root == root
            transaction.verify()
            acquired.append(lock)
            return original_lock(lock)

        # Observe the genuine loaded writer; no test mock supplies postimages.
        with (patch.object(module, "_agent_run_ledger_module", return_value=ledger),
              patch.object(ledger, "_create_ledger_lock", observe_lock)):
            assert module._managed_ordinary_ledger_append(root, args)
        assert acquired == [path.with_suffix(".jsonl.lock")]
        after = path.read_bytes()
        assert after.startswith(before)
        assert len(after.splitlines()) == len(before.splitlines()) + 1
        assert json.loads(after.splitlines()[-1])["runId"] == "ordinary-later"
        assert not (item / "agent-runs.jsonl.lock").exists()
        domain.verify()
        assert domain.files[path][0] == after

def _seed_managed_ordinary_pair(module, root):
    _seed_selected_only(module, root)
    module.create_candidate(root, "payload-owner",
        b"Task: payload-owner\nNext action: Start.\nupdated: 2026-07-31T00:00:00Z\n")
    module.start_item(root, "payload-owner", _staged("payload-owner"))
    return root / "work-items/active/payload-owner"


@pytest.mark.parametrize("mode", ["pending", "published", "unknown"])
def test_managed_ordinary_later_append_unsettled_no_credit(tmp_path, mode):
    from unittest.mock import patch
    root = tmp_path / "managed-ordinary"
    (root / "work-items").mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        item = _seed_managed_ordinary_pair(module, root)
        domain = module._CURRENT_MANAGED_NAVIGATION.get()
        path = item / "agent-runs.jsonl"
        before = path.read_bytes()
        known = domain.files[path]
        ledger = module._agent_run_ledger_module()
        args = _ordinary_managed_later_args(ledger, item)
        original_prepare = module._ManagedOrdinaryLedgerIntake.prepare
        original_settle = module._ManagedOrdinaryLedgerIntake.observe_settlement
        original_native_observe = module.LifecycleWriteTarget._observe_qualified_placement

        def pending(intake, *arguments):
            original_prepare(intake, *arguments)
            raise module.LifecycleError(module._MANAGED_NAVIGATION_FAILURE,
                                        "synthetic pre-publication refusal")

        def published(intake, *arguments):
            original_settle(intake, *arguments)
            raise module.LifecycleError(module._MANAGED_NAVIGATION_FAILURE,
                                        "synthetic pending postimage refusal")

        def unknown(target, record, original):
            if target.path == path:
                raise OSError("synthetic native placement observation unavailable")
            return original_native_observe(target, record, original)

        fault = {
            "pending": patch.object(module._ManagedOrdinaryLedgerIntake, "prepare", pending),
            "published": patch.object(module._ManagedOrdinaryLedgerIntake, "observe_settlement", published),
            "unknown": patch.object(module.LifecycleWriteTarget, "_observe_qualified_placement", unknown),
        }[mode]
        with fault, pytest.raises((module.LifecycleError, ValueError)) as refused:
            module._managed_ordinary_ledger_append(root, args)
        after = path.read_bytes()
        assert domain.invalid and domain.files[path] == known
        if mode == "pending":
            assert after == before and "pre-publication refusal" in str(refused.value)
            assert not hasattr(refused.value, "ledger_outcome")
        else:
            assert refused.value.ledger_outcome == mode
            assert after.startswith(before)
            assert len(after.splitlines()) == len(before.splitlines()) + 1
            assert json.loads(after.splitlines()[-1])["runId"] == "ordinary-later"
        assert not (item / "agent-runs.jsonl.lock").exists()
        assert not domain.archive.exists()
        with pytest.raises(module.LifecycleError):
            module._managed_ordinary_ledger_append(root, args)
        assert path.read_bytes() == after


@pytest.mark.parametrize("mode", ["wrong-owner", "revision"])
def test_managed_ordinary_later_append_refuses_before_writer(tmp_path, mode):
    from unittest.mock import patch
    root = tmp_path / "managed-ordinary"
    (root / "work-items").mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        item = _seed_managed_ordinary_pair(module, root)
        domain = module._CURRENT_MANAGED_NAVIGATION.get()
        path = item / "agent-runs.jsonl"
        before = path.read_bytes()
        known = domain.files[path]
        selected = root
        if mode == "wrong-owner":
            selected = root / "other"
        else:
            changed = before.replace(b"candidate -> active", b"Candidate -> active")
            assert len(changed) == len(before) and changed != before
            path.write_bytes(changed)
        observed = path.read_bytes()
        ledger = module._agent_run_ledger_module()
        args = _ordinary_managed_later_args(ledger, item)
        with (patch.object(module, "_agent_run_ledger_module", return_value=ledger),
              patch.object(ledger, "_append_event_transaction",
                           side_effect=AssertionError("unadmitted ordinary writer entered")) as writer):
            with pytest.raises(module.LifecycleError) as refused:
                module._managed_ordinary_ledger_append(selected, args)
            writer.assert_not_called()
        assert refused.value.failure_id == module._MANAGED_NAVIGATION_FAILURE
        assert domain.invalid and domain.files[path] == known
        assert path.read_bytes() == observed
        assert not (item / "agent-runs.jsonl.lock").exists()
        assert not domain.archive.exists()


@pytest.mark.parametrize("mode", ["success", "unknown-after", "archive-replaced", "link-replaced-before"])
def test_managed_supersession_contributes_actual_current_source_changes(tmp_path, mode):
    import base64
    import hashlib
    from test_mutate_work_item import successor_binding_bytes, successor_link_inventory_bytes

    module = load_module()
    root = tmp_path / "managed"
    (root / "work-items").mkdir(parents=True)
    slug = "independent-bug"
    instant = "2026-09-10T08:02:00Z"
    operation = "managed-supersession"
    digest = lambda data: hashlib.sha256(data).hexdigest()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        domain = module._CURRENT_MANAGED_NAVIGATION.get()
        consumer = _seed_managed(module, root)
        module.update_status(root, "navigation-owner",
            consumer.read_bytes() + b"\nRelated: bug:independent-bug\n")
        source = root / "work-items/bugs" / f"{slug}.md"
        source_before = source.read_bytes()
        consumer_before = consumer.read_bytes()
        consumer_after = consumer_before.replace(
            b"bug:independent-bug", b"external-bug-registry#bug:accepted-successor")
        successor = root / "receiving-registry/accepted-successor.md"
        successor.parent.mkdir()
        successor_bytes = b"id: accepted-successor\nstatus: accepted\n"
        successor.write_bytes(successor_bytes)
        binding = successor_binding_bytes(slug, successor_bytes, operation)
        if mode == "success":
            decision = json.loads(binding)
            decision["acceptanceEvidence"] += " Historical decision mentions work-item:closing."
            binding = json.dumps(decision).encode("utf-8")
        inventory = successor_link_inventory_bytes(slug, source_before, binding, operation, [
            {"path": consumer.relative_to(root).as_posix(),
             "beforeSha256": digest(consumer_before), "afterSha256": digest(consumer_after),
             "afterBytesBase64": base64.b64encode(consumer_after).decode("ascii")}])
        readme = root / "work-items/README.md"
        args = (root, slug, successor, binding, instant, inventory,
                digest(source_before), digest(readme.read_bytes()), operation)
        if mode == "link-replaced-before":
            from unittest.mock import patch
            prepare = module._prepare_bug_supersession_links

            def replace_after_capture(*call_args, **call_kwargs):
                plans = prepare(*call_args, **call_kwargs)
                replacement = consumer.with_suffix(".replacement")
                replacement.write_bytes(consumer_before)
                os.replace(replacement, consumer)
                return plans

            with patch.object(module, "_prepare_bug_supersession_links", replace_after_capture):
                settled = module.supersede_current_bug(*args)
            assert domain.invalid
            assert not source.exists() and consumer.read_bytes() == consumer_after
            with pytest.raises(module.LifecycleError, match="managed"):
                module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
            assert (root / "work-items/active/closing").is_dir()
            assert successor.read_bytes() == successor_bytes
            return
        settled = module.supersede_current_bug(*args)
        archive = root / settled["archivePath"]
        receipt = archive.with_name(f"{slug}.supersession-receipt.json")
        assert not source.exists() and consumer.read_bytes() == consumer_after
        assert archive.is_file() and receipt.is_file()
        assert module.supersede_current_bug(*args) == settled  # exact replay: no new contribution
        domain.verify()
        assert source not in domain.files
        assert domain.files[consumer][0] == consumer_after
        assert domain.files[archive][0] == archive.read_bytes()
        assert domain.files[receipt][0] == receipt.read_bytes()
        if mode == "unknown-after":
            unknown = consumer.with_name("unowned.md")
            unknown.write_bytes(b"Related: work-item:closing\n")
        elif mode == "archive-replaced":
            replacement = archive.with_suffix(".replacement")
            replacement.write_bytes(archive.read_bytes())
            os.replace(replacement, archive)
        if mode != "success":
            with pytest.raises(module.LifecycleError, match="managed"):
                module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
            assert (root / "work-items/active/closing").is_dir()
            assert not (root / "work-items/archive/2026-10/closing").exists()
        else:
            from unittest.mock import patch
            archive_before, receipt_before = archive.read_bytes(), receipt.read_bytes()
            assert b"work-item:closing" in archive_before and b"work-item:closing" in receipt_before
            select = domain.candidates
            observed = []

            def observe_candidates(*call_args):
                paths = select(*call_args)
                observed.append(paths)
                return paths

            with patch.object(domain, "candidates", observe_candidates):
                closed = module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
            assert len(observed) == 1 and archive not in observed[0] and receipt not in observed[0]
            assert closed == root / "work-items/archive/2026-10/closing"
            assert b"../../archive/2026-10/closing/status.md?q=1#anchor" in consumer.read_bytes()
            assert b"external-bug-registry#bug:accepted-successor" in consumer.read_bytes()
            assert archive.read_bytes() == archive_before and receipt.read_bytes() == receipt_before
        assert successor.read_bytes() == successor_bytes


@pytest.mark.parametrize("mode", ["fixed-v1", "rebind-v2", "replaced", "manifest-changed", "rollback", "unowned"])
def test_managed_close_terminalizes_actual_enrolled_current_bug(tmp_path, mode):
    import hashlib
    from unittest.mock import patch
    from test_mutate_work_item import write_bug_dispositions

    module = load_module()
    root = tmp_path / "managed"
    (root / "work-items").mkdir(parents=True)
    bug_id = "selected-finding"
    context = "adjacent-finding" if mode == "rebind-v2" else "closing"
    href = "../active/closing/status.md?q=1#proof"
    before = (f"# Bug: selected finding\n\n- id: {bug_id}\n- context: {context}\n"
              f"- status: open\n[Proof]({href})\n").encode()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        domain = module._CURRENT_MANAGED_NAVIGATION.get()
        owner = _seed_managed_ordinary_pair(module, root)
        module.update_status(root, "payload-owner", _staged("payload-owner")
                             + b"\n[Proof](../closing/status.md?q=1#anchor)\n")
        source = root / "work-items/bugs" / f"{bug_id}.md"
        if mode == "unowned":
            source.parent.mkdir()
            source.write_bytes(before)
        else:
            created = module.create_current_bug_record(root, bug_id, before)
            assert created["completeContextInventory"] is False
        row = {"id": bug_id, "action": "terminalize",
               "inputSha256": hashlib.sha256(before).hexdigest(), "status": "fixed",
               "resolution": "Synthetic accepted fix.", "evidence": "Selected fixture QA result."}
        manifest = write_bug_dispositions(root, "closing", INSTANT, [row])
        if mode == "rebind-v2":
            payload = json.loads(manifest.read_bytes())
            payload["schemaVersion"] = 2
            payload["bugs"][0].update(contextBefore=context, contextAfter="closing")
            manifest.write_text(json.dumps(payload), encoding="utf-8")
        active = root / "work-items/active/closing"
        archived_bug = root / "work-items/bugs/archive/2026-10" / source.name
        board = root / "work-items/README.md"
        board_before = board.read_bytes()
        active_before = tree_file_bytes(active)
        status = owner / "status.md"
        status_before = status.read_bytes()
        selected_plan = module._plan_parent_archive_links

        def drift_after_plan(*args, **kwargs):
            result = selected_plan(*args, **kwargs)
            if mode == "replaced":
                replacement = source.with_suffix(".replacement")
                replacement.write_bytes(before)
                os.replace(replacement, source)
            else:
                changed = json.loads(manifest.read_bytes())
                changed["bugs"][0]["resolution"] = "Different unselected resolution."
                manifest.write_text(json.dumps(changed), encoding="utf-8")
            return result

        if mode in {"replaced", "manifest-changed", "rollback", "unowned"}:
            with patch.object(module, "_plan_parent_archive_links",
                              drift_after_plan if mode in {"replaced", "manifest-changed"} else selected_plan):
                with pytest.raises(module.LifecycleError) as refused:
                    module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT,
                                      inject_bug_failure_after=1 if mode == "rollback" else None)
            assert refused.value.failure_id == (
                "WI-BUG-DISPOSITIONS-DRIFT" if mode == "rollback" else module._MANAGED_NAVIGATION_FAILURE)
            assert active.is_dir() and not archived_bug.exists()
            assert not (root / "work-items/archive/2026-10/closing").exists()
            assert source.read_bytes() == before and status.read_bytes() == status_before
            assert board.read_bytes() == board_before
            if mode == "manifest-changed":
                assert json.loads(manifest.read_bytes())["bugs"][0]["resolution"] == "Different unselected resolution."
                active_before[manifest.name] = manifest.read_bytes()
            assert tree_file_bytes(active) == active_before
            return
        closed = module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
        assert closed == root / "work-items/archive/2026-10/closing" and not source.exists()
        final = archived_bug.read_bytes()
        fields = module._parse_fields(final.decode("utf-8"))
        assert fields["status"] == "fixed" and fields["context"] == "closing"
        assert b"../../../archive/2026-10/closing/status.md?q=1#proof" in final
        assert b"../../archive/2026-10/closing/status.md?q=1#anchor" in status.read_bytes()
        receipt = json.loads((closed / module.BUG_DISPOSITIONS_RECEIPT).read_bytes())
        assert receipt["bugs"][0]["afterSha256"] == hashlib.sha256(final).hexdigest()
        assert any(r["authority"] == "selected-terminalize" for r in receipt["linkMaintenance"]["consumers"])
        assert source not in domain.files and domain.files[archived_bug][0] == final
        domain.verify()


@pytest.mark.parametrize("mode", [
    "close", "unknown-second", "same-owner-repeat", "prior-before-placement",
    "prior-after-placement", "unknown-placement", "late-close",
])
def test_managed_disjoint_group_intakes_retain_prior_owner(tmp_path, mode):
    # The body meter installs a child-only audit hook, as for one group.
    result = subprocess.run([sys.executable, "-B", "-c",
        "import sys; from pathlib import Path; from test_managed_navigation_domain import _run_disjoint_group_intakes; "
        "_run_disjoint_group_intakes(Path(sys.argv[1]), sys.argv[2])",
        str(tmp_path), mode], cwd=Path(__file__).parent,
        capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, result.stdout + result.stderr
    print(result.stdout)


def _run_disjoint_group_intakes(tmp_path, mode):
    """Two genuine staged owner/ledger writers, not a declaration of old membership."""
    import copy
    import hashlib
    from unittest.mock import patch
    from zipfile import ZipFile
    from test_retained_group_assessment import group_case

    source = tmp_path / "synthetic-template"
    source.mkdir()
    _, _, template_item, group_template, _ = group_case(
        source, names=("one", "two"), reviewed=("one", "two"))
    root = tmp_path / "managed"
    (root / "work-items").mkdir(parents=True)
    module = load_module()
    with module._managed_navigation_domain(root, "closing", INSTANT):
        status = _seed_managed(module, root)
        second_owner = "payload-owner-two"
        module.create_candidate(root, second_owner,
            f"Task: {second_owner}\nNext action: Start.\nupdated: 2026-07-31T00:00:00Z\n".encode())
        module.start_item(root, second_owner, _staged(second_owner))
        domain = module._CURRENT_MANAGED_NAVIGATION.get()
        active = domain.selected

        def prepare(name, member, suffix=""):
            item = root / "work-items/active" / name
            directory = "inputs/fixtures" + suffix
            leaf = item / directory / (member + ".zip")
            leaf.parent.mkdir(parents=True)
            body = (template_item / "fixtures" / leaf.name).read_bytes()
            leaf.write_bytes(body)
            with ZipFile(leaf) as archive:
                assert archive.namelist() == ["test-results.txt"]
                assert archive.read("test-results.txt") == member.encode()
            group = copy.deepcopy(group_template)
            group.update(workItem=name, runId="independent-group-" + member,
                inventory=module.retained_attachment_inventory(item, directory),
                reviewedMembers=[{"ref": leaf.relative_to(item).as_posix(), "representation": "zip"}],
                memberDependency="exact-set", relationshipTarget={
                    "source": "active/closing", "destination": "archive/2026-10/closing"},
                roleEvidence="Actual synthetic owner retained the generated test export.",
                readingEvidence="Every benign member was inspected in full.",
                relationshipEvidence="Only the observed synthetic measurement occurs in this group.")
            report = item / ("assessment" + suffix + ".json")
            report.write_text(json.dumps(group), encoding="utf-8")
            digest = hashlib.sha256(report.read_bytes()).hexdigest()
            ledger_path = item / "agent-runs.jsonl"
            ledger_before = ledger_path.read_bytes()
            args = module._agent_run_ledger_module().build_parser().parse_args([
                "--work-item", str(item), "append", "--role", "knowledge-archivist",
                "--execution-role", "internal", "--status", "completed", "--gate", "PASS",
                "--event-kind", "standalone", "--run-id", group["runId"], "--scope", directory,
                "--artifact", report.name, "--artifact-revision", digest,
                "--started-at", "2026-10-04T00:00:00Z", "--updated-at", "2026-10-04T00:00:05Z",
                "--retained-work-attachment-assessment"])
            return item, leaf, body, report, digest, ledger_path, ledger_before, args

        def check_real_event(prepared):
            item, leaf, body, report, digest, ledger_path, ledger_before, args = prepared
            after = ledger_path.read_bytes()
            assert after.startswith(ledger_before) and len(after.splitlines()) == len(ledger_before.splitlines()) + 1
            row = after.splitlines()[-1]
            event = json.loads(row)
            assert event["runId"] == args.run_id and event["artifactRevision"] == digest
            copy_path = item / "review-artifact-custody" / digest
            association = copy_path.parent / "historical-pass" / (hashlib.sha256(row).hexdigest() + ".json")
            assert copy_path.read_bytes() == report.read_bytes() and association.is_file()
            assert leaf.read_bytes() == body
            return {report, copy_path, association, ledger_path}

        first = prepare("payload-owner", "one")
        assert module._managed_retained_group_append(root, first[-1])
        first_refs = check_real_event(first)
        domain.verify()
        prior = dict(domain.material)
        assert prior.keys() == {first[1]}
        first_tree = tree_file_bytes(first[0])
        if mode == "mixed-close":
            # Exercise the actual single-member capture/registration path with
            # a different staged owner after the genuine first group intake.
            from test_managed_single_attachment_intake import _single_fixture, REF
            item = root / "work-items/active" / second_owner
            leaf = item / REF
            leaf.parent.mkdir(parents=True)
            body, report_bytes = _single_fixture()
            leaf.write_bytes(body)
            assessment = json.loads(report_bytes)
            assessment.update(workItem=second_owner, ref=REF)
            report = item / "single-assessment.json"
            report.write_text(json.dumps(assessment), encoding="utf-8")
            digest = hashlib.sha256(report.read_bytes()).hexdigest()
            ledger_path = item / "agent-runs.jsonl"
            ledger_before = ledger_path.read_bytes()
            args = module._agent_run_ledger_module().build_parser().parse_args([
                "--work-item", str(item), "append", "--role", "knowledge-archivist",
                "--execution-role", "internal", "--status", "completed", "--gate", "PASS",
                "--event-kind", "standalone", "--run-id", "independent-single-two",
                "--scope", REF, "--artifact", report.name, "--artifact-revision", digest,
                "--started-at", "2026-10-04T00:00:00Z", "--updated-at", "2026-10-04T00:00:05Z",
                "--retained-work-attachment-assessment"])
            second = item, leaf, body, report, digest, ledger_path, ledger_before, args
        else:
            second = prepare("payload-owner" if mode == "same-owner-repeat" else second_owner,
                             "two", "-repeat" if mode == "same-owner-repeat" else "")
        if mode == "unknown-second":
            (second[0] / "unowned.txt").write_bytes(b"unknown ordinary source")
        second_tree = tree_file_bytes(second[0])
        replacement = tmp_path / "same-byte-replacement"
        replacement.write_bytes(first[2])
        prior_identity = module._managed_navigation_revision(first[1])

        if mode in {"unknown-second", "same-owner-repeat", "prior-before-placement"}:
            original = module._ManagedRetainedGroupIntake.observe_registration
            def replace_prior(intake, *args, **kwargs):
                original(intake, *args, **kwargs)
                os.replace(replacement, first[1])
            from contextlib import nullcontext
            with (patch.object(module._ManagedRetainedGroupIntake, "observe_registration", replace_prior)
                    if mode == "prior-before-placement" else nullcontext()):
                with pytest.raises((module.LifecycleError, ValueError), match="managed"):
                    module._managed_retained_group_append(root, second[-1])
            assert domain.invalid and domain.material == prior
            assert tree_file_bytes(second[0]) == second_tree
            if mode != "same-owner-repeat":
                assert tree_file_bytes(first[0]) == first_tree
                assert not (second[0] / "review-artifact-custody").exists()
            if mode == "prior-before-placement":
                assert module._managed_navigation_revision(first[1]) != prior_identity
            assert active.is_dir() and not domain.archive.exists()
            return

        if mode in {"prior-after-placement", "unknown-placement"}:
            original_settlement = module._ManagedRetainedGroupIntake.observe_settlement
            original_placement = module.LifecycleWriteTarget._observe_qualified_placement
            def replace_after_placement(intake, *args, **kwargs):
                os.replace(replacement, first[1])
                return original_settlement(intake, *args, **kwargs)
            def unavailable_second_placement(target, record, original):
                if target.path == second[5]:
                    raise OSError("synthetic second placement observation unavailable")
                return original_placement(target, record, original)
            with (patch.object(module._ManagedRetainedGroupIntake, "observe_settlement", replace_after_placement)
                    if mode == "prior-after-placement" else
                    patch.object(module.LifecycleWriteTarget, "_observe_qualified_placement", unavailable_second_placement)):
                with pytest.raises(module.LifecycleError, match="ledger placement") as refused:
                    module._managed_retained_group_append(root, second[-1])
            assert refused.value.ledger_outcome == ("published" if mode == "prior-after-placement" else "unknown")
            assert domain.invalid and domain.material == prior
            assert tree_file_bytes(first[0]) == first_tree
            check_real_event(second)
            actual_second = tree_file_bytes(second[0])
            with pytest.raises(module.LifecycleError):
                module._managed_retained_group_append(root, second[-1])
            assert tree_file_bytes(second[0]) == actual_second
            assert active.is_dir() and not domain.archive.exists()
            return

        # The first material remains opaque during the second genuine intake.
        def append_second():
            assert module._managed_retained_group_append(root, second[-1])
        intake_io = _ordinary_close_io_probe(root, module, append_second)
        assert not [row for row in intake_io["io"] if row[2] == "zip" and
            row[3] in {"open", "streams", "bytes-read", "shutil.copyfile"}], intake_io
        second_refs = check_real_event(second)
        domain.verify()
        assert domain.material.keys() == {first[1], second[1]}
        assert domain.material[first[1]] == prior[first[1]]
        assert first_refs | second_refs <= domain.files.keys()
        assert tree_file_bytes(first[0]) == first_tree
        second_after = tree_file_bytes(second[0])
        selected_before = tree_file_bytes(active)
        board = root / "work-items/README.md"
        board_before, status_before = board.read_bytes(), status.read_bytes()
        original_move = module._replace_lifecycle_directory
        def replace_after_move(src, dest, *args, **kwargs):
            result = original_move(src, dest, *args, **kwargs)
            if src == active:
                os.replace(replacement, first[1])
            return result
        def close():
            if mode == "late-close":
                with pytest.raises(module.LifecycleError) as refused:
                    module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT)
                assert refused.value.failure_id == module._MANAGED_NAVIGATION_FAILURE
            else:
                assert module.close_item(root, "closing", closure(INSTANT).encode(), INSTANT) == domain.archive
        from contextlib import nullcontext
        with (patch.object(module, "_replace_lifecycle_directory", replace_after_move)
                if mode == "late-close" else nullcontext()):
            readings = _ordinary_close_io_probe(root, module, close,
                owner_names=("payload-owner", second_owner))
        _meter_assert_no_foreign_body(readings)
        assert tree_file_bytes(first[0]) == first_tree and tree_file_bytes(second[0]) == second_after
        if mode == "late-close":
            assert domain.invalid and tree_file_bytes(active) == selected_before
            assert not domain.archive.exists() and board.read_bytes() == board_before and status.read_bytes() == status_before
            assert module._managed_navigation_revision(first[1]) != prior_identity
        else:
            assert domain.archive.is_dir() and not active.exists()
            assert b"../../archive/2026-10/closing/status.md?q=1#anchor" in _outputs(module, root, status)[-1]
        print(json.dumps({"mode": mode, "bothGroupOwnersAccepted": True,
                          "priorBodyReadsDuringSecond": 0, "selectedCloseIo": readings}))


def test_managed_disjoint_group_and_single_intakes_retain_prior_owner(tmp_path):
    result = subprocess.run([sys.executable, "-B", "-c",
        "import sys; from pathlib import Path; from test_managed_navigation_domain import _run_disjoint_group_intakes; "
        "_run_disjoint_group_intakes(Path(sys.argv[1]), 'mixed-close')",
        str(tmp_path)], cwd=Path(__file__).parent,
        capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, result.stdout + result.stderr
    print(result.stdout)

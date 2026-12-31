"""Native Windows regression tests for creation-time Job ownership."""

from __future__ import annotations

import importlib
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows Job contract")


def test_shared_environment_serialization_preserves_direct_native_domain() -> None:
    job = importlib.import_module("scripts.process_supervision.windows_job")
    api = job.WindowsKernelV1()
    items = (("=C:", "C:\\"), ("A" * 129, ""), ("Case", "first"), ("CASE", "second"))
    block, duplicates = api.serialize_environment(items)
    assert duplicates
    assert "=C:=C:\\" + "\0" in block and "A" * 129 + "=\0" in block
    assert block.index("Case=first\0") < block.index("CASE=second\0")
    assert api.serialize_environment(()) == ("\0\0", False)


@pytest.mark.parametrize("mode", ("inherit", "empty", "mapping"))
def test_direct_environment_states_and_exact_native_child_strings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    """GetEnvironmentStringsW, not Python's uppercased os.environ, is the oracle."""
    import json
    job = importlib.import_module("scripts.process_supervision.windows_job")
    sentinel = "ENV_OWNER_NONSECRET"
    monkeypatch.setenv(sentinel, "inherited")
    long_name = "Native_" + "N" * 122
    supplied = {sentinel: "explicit", long_name: "long", "ß": "one", "SS": "two"}
    environment = None if mode == "inherit" else ({} if mode == "empty" else supplied)
    expected = {sentinel: "inherited"} if mode == "inherit" else ({} if mode == "empty" else supplied)
    code = (
        "import ctypes,json,sys\n"
        "k=ctypes.WinDLL('kernel32',use_last_error=True)\n"
        "k.GetEnvironmentStringsW.restype=ctypes.c_void_p\n"
        "k.FreeEnvironmentStringsW.argtypes=[ctypes.c_void_p]\n"
        "p=k.GetEnvironmentStringsW(); assert p\n"
        "actual={}; offset=0\n"
        "try:\n"
        " while True:\n"
        "  row=ctypes.wstring_at(p+offset)\n"
        "  if not row: break\n"
        "  offset+=len(row.encode('utf-16-le','surrogatepass'))+2\n"
        "  name,sep,value=row.partition('=')\n"
        "  if name and sep: actual[name]=value\n"
        "finally:\n"
        " assert k.FreeEnvironmentStringsW(p)\n"
        "expected=json.loads(sys.argv[1])\n"
        "ok=all(actual.get(n)==v for n,v in expected.items())\n"
        "if not expected: ok=ok and 'ENV_OWNER_NONSECRET' not in actual\n"
        "print(json.dumps({'exact':ok}))\n"
    )
    process = job.WindowsJobOwnerV1.launch(
        executable=sys.executable,
        argv=(sys.executable, "-c", code, json.dumps(expected, ensure_ascii=False)),
        cwd=str(tmp_path), environment=environment, stdin="null", stderr="null",
    )
    fd = process.take_stdout_fd()
    try:
        assert fd is not None
        assert process.wait(time.monotonic() + 5.0) == 0
        data = b""
        while chunk := os.read(fd, 4096):
            data += chunk
        assert json.loads(data) == {"exact": True}
        assert process.settle(time.monotonic() + 5.0).complete
    finally:
        if fd is not None:
            os.close(fd)
        process.close()


@pytest.mark.parametrize("streams", [
    ("pipe", "pipe", "pipe"), ("null", "pipe", "pipe"),
    ("null", "null", "null"), ("inherit", "inherit", "inherit"),
])
def test_job_console_policy_at_creation(monkeypatch, streams):
    """Observe the native call without ever creating a child or a window."""
    job = importlib.import_module("scripts.process_supervision.windows_job")
    api = job.WindowsKernelV1()
    observed = []

    def refuse_creation(*args):
        startup = args[8]._obj
        observed.append((args[5], args[4], startup.dwFlags))
        return False

    monkeypatch.setattr(api.k32, "CreateProcessW", refuse_creation)
    with pytest.raises(job.WindowsJobError) as caught:
        job.WindowsJobOwnerV1.launch(
            executable=sys.executable, argv=(sys.executable,), cwd=None, environment=None,
            stdin=streams[0], stdout=streams[1], stderr=streams[2], api=api,
        )
    assert caught.value.failure_id == "WJOB-PROCESS-CREATE"
    assert caught.value.windows_job_closure.complete
    assert len(observed) == 1
    flags, inherit_handles, startup_flags = observed[0]
    redirected = streams[0] != "inherit"
    required = api.CREATE_SUSPENDED | api.CREATE_UNICODE_ENVIRONMENT | api.EXTENDED_STARTUPINFO_PRESENT
    assert flags & required == required
    assert not flags & (subprocess.CREATE_NEW_CONSOLE | subprocess.DETACHED_PROCESS)
    assert bool(flags & subprocess.CREATE_NO_WINDOW) is redirected
    assert inherit_handles is redirected
    assert bool(startup_flags & api.STARTF_USESTDHANDLES) is redirected


def test_native_environment_comparator_failure_closes_prepared_resources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import traceback
    job = importlib.import_module("scripts.process_supervision.windows_job")
    api = job.WindowsKernelV1()
    marker = "SYNTHETIC_ENV_PRIVATE"

    def fail_compare(*_args):
        raise RuntimeError(marker)

    monkeypatch.setattr(api.k32, "CompareStringOrdinal", fail_compare)
    environment = {"A": marker, "B": "other"}
    with pytest.raises(job.WindowsJobError) as caught:
        job.WindowsJobOwnerV1.launch(
            executable=sys.executable, argv=(sys.executable, "-c", "pass"),
            cwd=str(tmp_path), environment=environment, api=api,
        )
    assert caught.value.failure_id == "WJOB-REQUEST"
    assert marker not in "".join(traceback.format_exception(caught.value))
    assert caught.value.windows_job_closure.complete


@pytest.mark.parametrize("bounded", (False, True))
def test_job_membership_precedes_first_child_instruction(tmp_path: Path, bounded: bool) -> None:
    """Removing suspended Job verification would let the marker appear early."""
    job = importlib.import_module("scripts.process_supervision.windows_job")
    marker = tmp_path / "first-instruction.txt"
    checked = False

    def before_resume() -> None:
        nonlocal checked
        checked = True
        assert not marker.exists()

    code = (
        "import pathlib,sys;"
        "pathlib.Path(sys.argv[1]).write_text('ran',encoding='ascii');"
        "sys.stdout.buffer.write(b'\\x00\\xff')"
    )
    process = job.WindowsJobOwnerV1.launch(
        executable=sys.executable,
        argv=(sys.executable, "-c", code, str(marker)),
        cwd=str(tmp_path),
        environment=dict(os.environ),
        before_resume=before_resume,
        **({"deadline": time.monotonic() + 5} if bounded else {}),
    )
    stdout_fd = process.take_stdout_fd()
    stdin_fd = process.take_stdin_fd()
    stderr_fd = process.take_stderr_fd()
    try:
        assert checked
        assert stdout_fd is not None
        assert stdin_fd is not None
        assert stderr_fd is not None
        os.close(stdin_fd)
        stdin_fd = None
        assert os.read(stdout_fd, 2) == b"\x00\xff"
        assert process.wait(time.monotonic() + 5.0) == 0
        closure = process.settle(time.monotonic() + 5.0)
        assert closure.complete
        assert closure.direct_reaped
        assert closure.active_zero
        assert closure.handles_closed
        assert marker.read_text(encoding="ascii") == "ran"
    finally:
        for fd in (stdin_fd, stdout_fd, stderr_fd):
            if fd is not None:
                os.close(fd)
        process.close()


def test_natural_completion_after_positive_accounting_snapshot_is_not_terminated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real earlier positive snapshot must not force an already-empty Job."""
    from types import SimpleNamespace

    job = importlib.import_module("scripts.process_supervision.windows_job")
    process = job.WindowsJobOwnerV1.launch(
        executable=sys.executable,
        argv=(sys.executable, "-B", "-c", "import sys; sys.stdin.buffer.read(1)"),
        cwd=str(tmp_path),
        environment=dict(os.environ),
        stdout="null",
        stderr="null",
    )
    stdin_fd = process.take_stdin_fd()
    deadline = time.monotonic() + 5.0
    original_query = process._active_processes
    delayed = False

    def delayed_native_snapshot() -> int:
        nonlocal delayed, stdin_fd
        snapshot = original_query()
        if not delayed:
            delayed = True
            assert snapshot > 0
            assert stdin_fd is not None
            assert os.write(stdin_fd, b"x") == 1
            os.close(stdin_fd)
            stdin_fd = None
            assert process.wait(deadline - 0.5) == 0
            fresh = original_query()
            while fresh != 0 and time.monotonic() < deadline - 0.5:
                time.sleep(0.001)
                fresh = original_query()
            assert fresh == 0
            assert not process._job_terminated
            assert time.monotonic() < deadline - 0.25
            # Return the stale sample inside the deadline guard without
            # sleeping away the grace period or changing the system clock.
            offset = deadline - 0.125 - time.monotonic()
            observation.setattr(job, "time", SimpleNamespace(
                monotonic=lambda: time.monotonic() + offset, sleep=time.sleep,
            ))
        return snapshot

    try:
        with monkeypatch.context() as observation:
            observation.setattr(process, "_active_processes", delayed_native_snapshot)
            closure = process.settle(deadline)
        assert delayed
        assert closure.complete
        assert closure.direct_exit_code == 0
        assert closure.direct_reaped
        assert closure.active_zero
        assert closure.handles_closed
        assert not closure.issues
        assert not closure.job_terminated
    finally:
        if stdin_fd is not None:
            os.close(stdin_fd)
        process.close()


def test_direct_exit_still_reaps_job_descendant(tmp_path: Path) -> None:
    """Direct-process exit must never stand in for an empty Job."""
    job = importlib.import_module("scripts.process_supervision.windows_job")
    marker = tmp_path / "descendant.pid"
    code = (
        "import pathlib,subprocess,sys;"
        "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)'],"
        "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);"
        "pathlib.Path(sys.argv[1]).write_text(str(child.pid),encoding='ascii')"
    )
    process = job.WindowsJobOwnerV1.launch(
        executable=sys.executable,
        argv=(sys.executable, "-c", code, str(marker)),
        cwd=str(tmp_path),
        environment=dict(os.environ),
    )
    fds = (
        process.take_stdin_fd(), process.take_stdout_fd(),
        process.take_stderr_fd(),
    )
    try:
        assert process.wait(time.monotonic() + 5.0) == 0
        assert marker.exists()
        closure = process.settle(time.monotonic() + 1.0)
        assert closure.complete
        assert closure.job_terminated
        assert closure.active_zero
    finally:
        for fd in fds:
            if fd is not None:
                os.close(fd)
        process.close()


@pytest.mark.parametrize("mode", [
    "pre", "complete", "incomplete", "raises", "restore_pre", "restore_post",
    "cleanup_interrupt", "enable_interrupt_pre", "restore_interrupt_pre", "restore_interrupt_post",
    "restore_interrupt_close_pre",
])
def test_launch_failure_keeps_original_cause_and_pending_owner(mode):
    from types import SimpleNamespace
    from unittest.mock import patch

    j = importlib.import_module("scripts.process_supervision.windows_job")
    primary = j.WindowsJobError("WJOB-TEST-PRIMARY", "process-resume")
    cleanup = KeyboardInterrupt("synthetic cleanup interruption") if mode == "cleanup_interrupt" else RuntimeError("synthetic cleanup")
    first_cause = OSError("earlier preparation error")
    combined = mode == "restore_interrupt_close_pre"
    custody = j.WindowsJobLaunchCustodyV1() if combined or mode == "cleanup_interrupt" else None
    if custody is not None:
        primary.__cause__ = first_cause
    coordinator = j.WindowsInheritanceCoordinatorV1()
    fails_restore = mode.startswith("restore_")
    pre = mode == "pre" or mode.endswith("_pre")
    interrupt = KeyboardInterrupt("inheritance call interrupted")
    handles = iter((11, 12, 13))
    enabled, cleared = [], []
    seen = SimpleNamespace(created=False, close_called=False, owner=None, resume_called=False)
    class Fake:
        def CreateFileW(self, *_):
            return next(handles)
        def CreateJobObjectW(self, *_):
            return 18
        def InitializeProcThreadAttributeList(self, a, _, __, size):
            size._obj.value = 32
            return bool(a)
        def UpdateProcThreadAttribute(self, *_):
            return True
        def SetHandleInformation(self, _handle, _mask, value):
            assert coordinator.lock.locked()
            if value:
                enabled.append(_handle)
                if mode == "enable_interrupt_pre":
                    raise interrupt
                return True
            cleared.append(_handle)
            if mode.startswith("restore_interrupt") and len(cleared) == 1:
                raise interrupt
            return mode not in {"restore_pre", "restore_post"}
        def CreateProcessW(self, *args):
            assert not pre
            seen.created = True
            info = args[-1]._obj
            info.hProcess, info.hThread, info.dwProcessId = 21, 22, 777
            return True
        def IsProcessInJob(self, a, b, c):
            c._obj.value = 1
            return True
        def ResumeThread(self, *_):
            seen.resume_called = True
            raise AssertionError("must not resume")
    api = SimpleNamespace(k32=Fake(), close=lambda _: True)
    for name in ("GENERIC_READ GENERIC_WRITE FILE_SHARE_READ FILE_SHARE_WRITE OPEN_EXISTING "
                 "FILE_ATTRIBUTE_NORMAL INVALID_HANDLE_VALUE PROC_THREAD_ATTRIBUTE_JOB_LIST "
                 "PROC_THREAD_ATTRIBUTE_HANDLE_LIST STARTF_USESTDHANDLES HANDLE_FLAG_INHERIT "
                 "CREATE_SUSPENDED CREATE_UNICODE_ENVIRONMENT EXTENDED_STARTUPINFO_PRESENT CREATE_NO_WINDOW").split():
        setattr(api, name, getattr(j.WindowsKernelV1, name))
    def stop(*_):
        raise primary
    def close(owner):
        assert not seen.close_called, "uncertain settlement must not be retried"
        seen.close_called, seen.owner = True, owner
        if combined or mode in {"raises", "cleanup_interrupt"}:
            raise cleanup
        ok = mode != "incomplete"
        return j.WindowsJobClosureV1(None, ok, ok, False, ok, tuple(owner._issues))
    with patch.object(j, "_set_job_limits", lambda *_: None), patch.object(j.WindowsJobProcessV1, "close", close):
        try:
            j.WindowsJobOwnerV1.launch(executable=sys.executable, argv=(sys.executable,),
                cwd=None, environment=None, stdin="null", stdout="null", stderr="null",
                api=api, coordinator=coordinator,
                create_gate=stop if pre else None,
                before_resume=stop, custody=custody)
        except (j.WindowsJobError, RuntimeError, KeyboardInterrupt) as error:
            closure = getattr(error, "windows_job_closure", None)
            if mode == "restore_post":
                assert error.failure_id == "WJOB-INHERITANCE-POISONED"
            elif mode in {"enable_interrupt_pre", "restore_interrupt_post"}:
                assert error is interrupt
            else:
                assert error is primary
            assert seen.close_called and not seen.resume_called
            assert seen.created == (not pre)
            assert sorted(cleared) == sorted(enabled)
            assert coordinator.poisoned == fails_restore
            if mode == "restore_interrupt_pre":
                assert error.windows_job_cleanup_error is interrupt
            pending = getattr(error, "windows_job_pending_owner", None)
            if fails_restore:
                assert pending is seen.owner
                if combined:
                    assert closure is None and custody.owner is None
                    assert error.__cause__ is first_cause
                    assert error.windows_job_cleanup_error is cleanup
                    assert error.windows_job_restore_error is interrupt
                else:
                    assert closure is not None and "WJOB-INHERITANCE-POISONED" in closure.issues
                with pytest.raises(j.WindowsJobError, match="WJOB-INHERITANCE-POISONED"):
                    j.WindowsJobOwnerV1.launch(executable=sys.executable, argv=(sys.executable,),
                        cwd=None, environment=None, coordinator=coordinator, api=api)
            elif mode in {"raises", "cleanup_interrupt"}:
                assert closure is None
                assert pending is seen.owner
                if custody is not None:
                    assert custody.owner is None
                    assert error.__cause__ is first_cause
            elif mode == "incomplete":
                assert closure is not None and not closure.complete
                assert pending is seen.owner
            else:
                assert closure is not None and closure.complete
                assert pending is None
            return
    pytest.fail("launch unexpectedly returned")


@pytest.mark.parametrize("remaining,empty", [(0.03125, False), (0, False), (-1, False), (0, True)])
def test_failed_launch_keeps_original_deadline(monkeypatch, remaining, empty):
    """An empty test Job plus a controlled observation models unresolved accounting."""
    from types import SimpleNamespace

    job = importlib.import_module("scripts.process_supervision.windows_job")
    deadline = 42.0
    now = 40.0
    primary = OSError("synthetic refusal before creating the test child")

    def reject(_create):
        nonlocal now
        now = deadline - remaining
        raise primary

    def sleep(interval):
        nonlocal now
        assert interval > 0
        now += interval

    monkeypatch.setattr(job, "time", SimpleNamespace(monotonic=lambda: now, sleep=sleep))
    monkeypatch.setattr(job.WindowsJobProcessV1, "_active_processes", lambda self: int(not empty))
    custody = job.WindowsJobLaunchCustodyV1()
    with pytest.raises(OSError) as caught:
        job.WindowsJobOwnerV1.launch(
            executable=sys.executable, argv=(sys.executable,), cwd=None, environment=None,
            stdin="inherit", stdout="inherit", stderr="inherit",
            create_gate=reject, custody=custody, deadline=deadline,
        )
    assert caught.value is primary and custody.owner is None
    closure = primary.windows_job_closure
    assert closure.complete is empty and closure.handles_closed
    assert (getattr(primary, "windows_job_pending_owner", None) is None) is empty
    assert now == (deadline - remaining if empty else max(deadline, deadline - remaining))


@pytest.mark.parametrize("deadline", [10.0, 9.5, float("nan"), float("inf")])
def test_launch_rejects_unusable_deadline_without_opening_resources(monkeypatch, deadline):
    from types import SimpleNamespace

    job = importlib.import_module("scripts.process_supervision.windows_job")
    monkeypatch.setattr(job, "time", SimpleNamespace(monotonic=lambda: 10.0))
    monkeypatch.setattr(job, "WindowsKernelV1", lambda: pytest.fail("late kernel acquisition"))
    with pytest.raises(job.WindowsJobError) as caught:
        job.WindowsJobOwnerV1.launch(
            executable=sys.executable, argv=(sys.executable,), cwd=None, environment=None,
            deadline=deadline,
        )
    assert (caught.value.failure_id, caught.value.stage) == ("WJOB-DEADLINE", "launch")


@pytest.mark.parametrize("boundary", ("inheritance-lock", "create-gate", "create", "resume-gate", "resume"))
def test_launch_deadline_does_not_admit_late_child(monkeypatch, boundary):
    from types import SimpleNamespace

    job = importlib.import_module("scripts.process_supervision.windows_job")
    now = 10.0
    deadline = 10.5
    monkeypatch.setattr(job, "time", SimpleNamespace(monotonic=lambda: now, sleep=time.sleep))
    api = job.WindowsKernelV1()
    coordinator = job.WindowsInheritanceCoordinatorV1()
    custody = job.WindowsJobLaunchCustodyV1()

    class Busy:
        def acquire(self, *, timeout):
            assert timeout == deadline - now
            return False

        def release(self):
            pytest.fail("released a lock that was never acquired")

    if boundary == "inheritance-lock":
        coordinator.lock = Busy()
    if boundary == "create-gate":
        class AcquiredAtDeadline:
            def acquire(self, *, timeout):
                expire()
                return True
            def release(self):
                pass
        coordinator.lock = AcquiredAtDeadline()
    if boundary == "resume-gate":
        observe = api.k32.IsProcessInJob
        def observe_at_deadline(*args):
            expire()
            return observe(*args)
        monkeypatch.setattr(api.k32, "IsProcessInJob", observe_at_deadline)
    if boundary not in ("resume", "resume-gate"):
        monkeypatch.setattr(api.k32, "CreateProcessW", lambda *_: pytest.fail("late creation"))
    monkeypatch.setattr(api.k32, "ResumeThread", lambda *_: pytest.fail("late resume"))

    def expire():
        nonlocal now
        now = deadline

    def gate(create):
        assert boundary != "create-gate", "asked caller to start work after the deadline"
        if boundary == "create":
            expire()
        return create()

    def before_resume():
        assert boundary != "resume-gate", "asked caller to start work after the deadline"
        expire()

    with pytest.raises(job.WindowsJobError) as caught:
        job.WindowsJobOwnerV1.launch(
            executable=sys.executable, argv=(sys.executable, "-I", "-B", "-c", "pass"),
            cwd=None, environment=None, stdin="inherit", stdout="inherit", stderr="inherit",
            coordinator=coordinator, create_gate=gate, before_resume=before_resume, api=api,
            custody=custody, deadline=deadline,
        )
    assert caught.value.failure_id == "WJOB-DEADLINE" and custody.owner is None
    assert caught.value.windows_job_closure.handles_closed


def test_settlement_does_not_sleep_using_stale_native_observation(monkeypatch):
    from types import SimpleNamespace

    job = importlib.import_module("scripts.process_supervision.windows_job")
    now = 10.0
    deadline = 10.005
    sleeps = []
    terminations = []

    def terminate(_handle, _exit):
        nonlocal now
        terminations.append(now)
        if len(terminations) == 1:
            return False
        # The first failed request leads to a further native call; its return
        # is already beyond the caller's budget.
        now = deadline + 0.005
        return True

    def sleep(seconds):
        nonlocal now
        sleeps.append(seconds)
        now += seconds

    monkeypatch.setattr(job, "time", SimpleNamespace(monotonic=lambda: now, sleep=sleep))
    api = SimpleNamespace(k32=SimpleNamespace(TerminateJobObject=terminate), close=lambda _: True)
    owner = job.WindowsJobProcessV1(api)
    owner._handles["job"] = 123
    monkeypatch.setattr(owner, "_active_processes", lambda: 1)

    closure = owner.settle(deadline, terminate=True)

    assert len(terminations) == 2
    assert not sleeps
    assert now == deadline + 0.005
    assert not closure.complete and not closure.active_zero
    assert closure.job_terminated and closure.handles_closed
    assert "WJOB-JOB-TERMINATE" in closure.issues
    assert "WJOB-JOB-NONEMPTY" in closure.issues


@pytest.mark.parametrize("remaining", (0.0005, 0.0025))
def test_direct_wait_does_not_round_up_past_deadline(monkeypatch, remaining):
    from types import SimpleNamespace

    job = importlib.import_module("scripts.process_supervision.windows_job")
    now = 0.0
    deadline = remaining
    waits = []

    def wait(_handle, milliseconds):
        nonlocal now
        if milliseconds:
            waits.append((now, milliseconds))
        now += milliseconds / 1000
        return 258  # WAIT_TIMEOUT

    monkeypatch.setattr(job, "time", SimpleNamespace(monotonic=lambda: now))
    api = SimpleNamespace(
        k32=SimpleNamespace(WaitForSingleObject=wait),
        WAIT_TIMEOUT=258, WAIT_OBJECT_0=0, close=lambda _: True,
    )
    owner = job.WindowsJobProcessV1(api)
    owner._handles["process"] = 234
    owner._pid = 345

    assert owner.wait(deadline) is None
    assert all(start + milliseconds / 1000 <= deadline for start, milliseconds in waits)
    assert now == (0.0 if remaining < 0.001 else 0.002)
    assert owner._exit_code is None


@pytest.mark.parametrize("bounded", (False, True))
def test_wait_reports_observed_exit_without_exceeding_budget(monkeypatch, bounded):
    from types import SimpleNamespace

    job = importlib.import_module("scripts.process_supervision.windows_job")
    positive_waits = []
    signaled = bounded

    def wait(_handle, milliseconds):
        nonlocal signaled
        if milliseconds:
            positive_waits.append(milliseconds)
            signaled = True
        return 0 if signaled else 258

    def exit_code(_handle, value):
        value._obj.value = 17
        return True

    monkeypatch.setattr(job, "time", SimpleNamespace(monotonic=lambda: 0.0))
    api = SimpleNamespace(
        k32=SimpleNamespace(WaitForSingleObject=wait, GetExitCodeProcess=exit_code),
        WAIT_TIMEOUT=258, WAIT_OBJECT_0=0,
    )
    owner = job.WindowsJobProcessV1(api)
    owner._handles["process"] = 234
    owner._pid = 345

    assert owner.wait(0.0005 if bounded else None) == 17
    assert positive_waits == ([] if bounded else [250])


def test_interrupted_close_acknowledgment_does_not_reissue_native_handle():
    from types import SimpleNamespace

    j = importlib.import_module("scripts.process_supervision.windows_job")
    abort = KeyboardInterrupt("close returned before acknowledgment")
    handles_closed = []
    again = []

    def close_native(handle):
        if handle in handles_closed:
            again.append(handle)
            return True
        handles_closed.append(handle)
        if handle == 22:
            raise abort
        return True

    def account(handle, kind, data, size, returned):
        assert handle == 24 and kind == 1
        data._obj.ActiveProcesses = 0
        returned._obj.value = size
        return True

    api = SimpleNamespace(close=close_native, k32=SimpleNamespace(QueryInformationJobObject=account))
    owner = j.WindowsJobProcessV1(api)
    owner._handles.update(thread=22, process=23, stdin_child=25, job=24)
    owner._pid, owner._exit_code = 777, 0  # Direct exit has already been observed.
    with pytest.raises(KeyboardInterrupt) as caught:
        owner.settle(time.monotonic() + 1)
    assert caught.value is abort
    assert handles_closed == [22, 23, 25, 24], "other owned handles must still close"
    settled = owner.settle(time.monotonic() + 1)
    assert not owner._close_handle("thread")
    assert not again and handles_closed == [22, 23, 25, 24], "must not retry an uncertain close"
    assert settled.direct_reaped and settled.active_zero and settled.job_handle_closed
    assert not settled.complete and not settled.primary_thread_closed
    assert settled.issues == ("WJOB-HANDLE-CLOSE",)


def test_interrupted_early_job_close_preserves_failed_stop_and_drains_distinct_resources(monkeypatch):
    from types import SimpleNamespace

    j = importlib.import_module("scripts.process_supervision.windows_job")
    interrupted = KeyboardInterrupt("early Job close outcome not acknowledged")
    events = []

    def account(handle, kind, data, size, returned):
        assert handle == 24 and kind == 1
        events.append(("account", handle))
        data._obj.ActiveProcesses = 1
        returned._obj.value = size
        return True

    def stop():
        events.append(("stop",))
        return True

    def terminate(handle, code):
        events.append(("terminate", handle, code))
        return False

    def close_native(handle):
        events.append(("native", handle))
        if handle == 24:
            raise interrupted
        return True

    def wait(handle, milliseconds):
        events.append(("wait", handle, milliseconds))
        return 0

    def exit_code(handle, result):
        events.append(("exit", handle))
        result._obj.value = 9
        return True

    def close_fd(fd):
        events.append(("fd", fd))

    api = SimpleNamespace(
        close=close_native, WAIT_OBJECT_0=0, WAIT_TIMEOUT=258,
        k32=SimpleNamespace(
            QueryInformationJobObject=account, TerminateJobObject=terminate,
            WaitForSingleObject=wait, GetExitCodeProcess=exit_code,
        ),
    )
    owner = j.WindowsJobProcessV1(api)
    owner._fds.update(stdin=0)
    owner._handles.update(thread=22, process=23, stdin_child=25, job=24)
    owner._pid = 777
    monkeypatch.setattr(j, "os", SimpleNamespace(close=close_fd))
    deadline = time.monotonic() + 1

    with pytest.raises(KeyboardInterrupt) as caught:
        owner.settle(deadline, stop_requested=stop)
    assert caught.value is interrupted
    expected = [
        ("account", 24), ("stop",), ("terminate", 24, 1), ("native", 24),
        ("wait", 23, 0), ("exit", 23), ("fd", 0), ("native", 22),
        ("native", 23), ("native", 25),
    ]
    assert events == expected, "the early release must precede wait and drain the other owned resources"
    settled = owner.settle(deadline)
    assert events == expected, "cached settlement must not repeat the uncertain Job close"
    assert settled.direct_reaped and settled.direct_exit_code == 9 and settled.primary_thread_closed
    assert settled.stop_termination_failed and not settled.job_terminated and not settled.active_zero
    assert not settled.job_handle_closed and not settled.handles_closed and not settled.complete
    assert settled.issues == ("WJOB-JOB-TERMINATE", "WJOB-HANDLE-CLOSE")


@pytest.mark.parametrize("interrupt_first", [False, True], ids=["close-error", "interrupted-and-error"])
def test_interrupted_crt_close_is_not_reissued_and_drains_native_owner(monkeypatch, interrupt_first):
    from types import SimpleNamespace

    j = importlib.import_module("scripts.process_supervision.windows_job")
    interrupted = KeyboardInterrupt("CRT released fd 0 before acknowledgment")
    closes = []

    def close_fd(fd):
        closes.append(("fd", fd))
        if fd == 0 and interrupt_first:
            raise interrupted
        if fd == 31:
            raise OSError("ordinary CRT close failure")

    def close_handle(handle):
        closes.append(("native", handle))
        return True

    def account(handle, kind, data, size, returned):
        assert handle == 24 and kind == 1
        data._obj.ActiveProcesses = 0
        returned._obj.value = size
        return True

    api = SimpleNamespace(close=close_handle, k32=SimpleNamespace(QueryInformationJobObject=account))
    owner = j.WindowsJobProcessV1(api)
    owner._fds.update(stdin=0, stdout=31, stderr=32)
    owner._handles.update(thread=22, process=23, job=24)
    owner._pid, owner._exit_code = 777, 0  # Direct exit has already been observed.
    monkeypatch.setattr(j, "os", SimpleNamespace(close=close_fd))
    if interrupt_first:
        with pytest.raises(KeyboardInterrupt) as caught:
            owner.settle(time.monotonic() + 1)
        assert caught.value is interrupted
    else:
        observed = owner.settle(time.monotonic() + 1)
        assert not observed.handles_closed
    expected = [("fd", 0), ("fd", 31), ("fd", 32), ("native", 22), ("native", 23), ("native", 24)]
    assert closes == expected, "other owned handles must still close after CRT close failure"
    assert owner.take_stdin_fd() is None
    assert owner.take_stdout_fd() is None
    settled = owner.settle(time.monotonic() + 1)
    assert closes == expected, "must not close a potentially reused ordinal again"
    assert settled.direct_reaped and settled.active_zero and settled.primary_thread_closed and settled.job_handle_closed
    assert not settled.complete and not settled.handles_closed
    assert settled.issues == ("WJOB-FD-CLOSE",) * (2 if interrupt_first else 1)


@pytest.mark.parametrize("presentation", ["default", "hidden"])
def test_inherited_windows_job_preserves_native_streams_and_exit(presentation: str) -> None:
    """A native terminal client must not substitute pipes, text, or NUL."""
    driver = (
        "import sys\n"
        "from scripts.process_supervision.windows_job import WindowsJobOwnerV1\n"
        "child = 'import sys; data=sys.stdin.buffer.readline(); "
        "sys.stdout.buffer.write(data+b\\x27out\\\\x00\\\\xff\\x27); "
        "sys.stderr.buffer.write(b\\x27err\\\\x01\\x27); sys.exit(9)'\n"
        "p=WindowsJobOwnerV1.launch(executable=sys.executable, "
        "argv=(sys.executable, '-B', '-c', child), cwd=None, "
        "environment=None, stdin='inherit',stdout='inherit',stderr='inherit',presentation=sys.argv[1])\n"
        "try:\n"
        " assert p.take_stdin_fd() is p.take_stdout_fd() is p.take_stderr_fd() is None\n"
        " receipt=p.finish()\n"
        " assert receipt.complete and not receipt.job_terminated\n"
        " sys.exit(receipt.direct_exit_code)\n"
        "finally:\n"
        " p.close()\n"
    )
    proc = subprocess.run(
        [sys.executable, "-B", "-c", driver, presentation], cwd=Path(__file__).resolve().parents[1],
        input=b"stdin\r\n", capture_output=True, timeout=25,
    )
    assert proc.returncode == 9, proc.stderr
    assert proc.stdout == b"stdin\r\nout\x00\xff"
    assert proc.stderr == b"err\x01"



def test_native_finish_reaps_after_direct_exit_without_waiting_for_natural_child(
    tmp_path: Path,
) -> None:
    """The healthy direct process has no deadline; its post-exit cleanup does."""
    job = importlib.import_module("scripts.process_supervision.windows_job")
    parent = (
        "import subprocess,sys;"
        "subprocess.Popen((sys.executable,'-c','import time; time.sleep(30)'),"
        "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);"
        "sys.exit(9)"
    )
    process = job.WindowsJobOwnerV1.launch(
        executable=sys.executable, argv=(sys.executable, "-B", "-c", parent),
        cwd=str(tmp_path), environment=None, stdin="null", stdout="null", stderr="null",
    )
    try:
        closure = process.finish()
        assert closure.complete and closure.direct_exit_code == 9
        assert closure.job_terminated and closure.active_zero
    finally:
        process.close()


@pytest.mark.parametrize("interruption_point", ("native-return", "second-record"))
def test_interrupted_create_settles_returned_handles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, interruption_point: str,
) -> None:
    """The native output owns two handles even before Python receives the result."""
    import ctypes
    from ctypes import wintypes
    import _winapi

    job = importlib.import_module("scripts.process_supervision.windows_job")
    api = job.WindowsKernelV1()
    k = api.k32
    native_job, native_create, native_close = k.CreateJobObjectW, k.CreateProcessW, k.CloseHandle
    witness = None
    opened = set()
    closed = []
    interruption = KeyboardInterrupt("after native create")

    def create_job(*args):
        nonlocal witness
        handle = native_job(*args)
        assert handle
        current = _winapi.GetCurrentProcess()
        witness = _winapi.DuplicateHandle(current, handle, current, 0, False, _winapi.DUPLICATE_SAME_ACCESS)
        return handle

    def observed_native_create(*args):
        assert native_create(*args)
        info = ctypes.cast(args[-1], ctypes.POINTER(job.PROCESS_INFORMATION)).contents
        opened.update((info.hProcess, info.hThread))
        assert len(opened) == 2 and None not in opened
        if interruption_point == "native-return":
            raise interruption
        return True

    if interruption_point == "second-record":
        original_init = job.WindowsJobProcessV1.__init__

        class InterruptOnce(dict):
            armed = True

            def __setitem__(self, name, value):
                if self.armed and name == "thread" and value in opened:
                    self.armed = False
                    raise interruption
                super().__setitem__(name, value)

        def init_with_observer(process, kernel):
            original_init(process, kernel)
            process._handles = InterruptOnce(process._handles)

        monkeypatch.setattr(job.WindowsJobProcessV1, "__init__", init_with_observer)

    def observe_close(handle):
        ok = native_close(handle)
        if handle in opened and ok:
            closed.append(handle)
        return ok

    monkeypatch.setattr(k, "CreateJobObjectW", create_job)
    monkeypatch.setattr(k, "CreateProcessW", observed_native_create)
    monkeypatch.setattr(k, "CloseHandle", observe_close)
    try:
        with pytest.raises(KeyboardInterrupt) as caught:
            job.WindowsJobOwnerV1.launch(
                executable=sys.executable, argv=(sys.executable, "-I", "-B", "-c", "pass"),
                cwd=str(tmp_path), environment=None, api=api,
            )
        assert caught.value is interruption
        accounting = job.JOBOBJECT_BASIC_ACCOUNTING_INFORMATION()
        returned = wintypes.DWORD()
        assert witness and k.QueryInformationJobObject(
            witness, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), ctypes.byref(returned),
        )
        assert accounting.TotalProcesses == 1 and accounting.ActiveProcesses == 0
        assert sorted(closed) == sorted(opened)
        closure = caught.value.windows_job_closure
        assert closure.complete and closure.direct_exit_code == 1
    finally:
        # The failing baseline must not leak our dummy process or thread handles.
        for handle in opened.difference(closed):
            native_close(handle)
        if witness is not None:
            _winapi.CloseHandle(witness)


@pytest.mark.parametrize(
    "mode", ("measured", "known-zero", "opt-out", "short-accounting",
             "failed-peak", "short-peak", "peak-error", "unsettled",
             "peak-interrupted", "elapsed"),
)
def test_final_job_measurement_is_opt_in_and_exact(mode):
    from types import SimpleNamespace

    j = importlib.import_module("scripts.process_supervision.windows_job")
    events = []
    expected = (12000000, 4000000, 128 * 1024**2)
    if mode == "known-zero":
        expected = (0, 0, 0)
    interrupted = KeyboardInterrupt("synthetic optional observation interruption")

    def query(handle, kind, data, size, returned):
        assert handle == 24 and ("close", 24) not in events
        events.append(("query", kind))
        returned._obj.value = size
        if kind == 1:
            data._obj.ActiveProcesses = int(mode == "unsettled")
            data._obj.TotalUserTime, data._obj.TotalKernelTime = expected[:2]
            if mode == "short-accounting":
                returned._obj.value = size - 1
            return True
        assert kind == 9
        data._obj.JobMemoryLimit = 256 * 1024**2
        data._obj.PeakProcessMemoryUsed = 32 * 1024**2
        data._obj.PeakJobMemoryUsed = expected[2]
        if mode == "short-peak":
            returned._obj.value = size - 1
        if mode == "peak-error":
            raise OSError("synthetic optional counter unavailable")
        if mode == "peak-interrupted":
            raise interrupted
        return mode != "failed-peak"

    def close(handle):
        events.append(("close", handle))
        return True

    api = SimpleNamespace(close=close, k32=SimpleNamespace(QueryInformationJobObject=query))
    owner = j.WindowsJobProcessV1(api)
    owner._handles.update(process=23, job=24)
    owner._pid, owner._exit_code = 777, 7
    if mode != "opt-out":
        owner.enable_final_measurement()
    if mode == "unsettled":
        owner._job_terminated = True  # Already attempted; no new termination in this fixture.
    deadline = time.monotonic() + (-1 if mode in ("unsettled", "elapsed") else 1)
    if mode == "peak-interrupted":
        with pytest.raises(KeyboardInterrupt) as caught:
            owner.settle(deadline)
        assert caught.value is interrupted
    closure = owner.settle(deadline)
    assert closure.direct_exit_code == 7 and closure.direct_reaped
    assert closure.active_zero == (mode != "unsettled")
    assert closure.complete == (mode != "unsettled")
    assert closure.handles_closed and closure.job_handle_closed
    assert closure.final_measurement == (expected if mode in ("measured", "known-zero") else None)
    peaked = mode in ("measured", "known-zero", "failed-peak", "short-peak", "peak-error", "peak-interrupted")
    assert events.count(("query", 1)) == 1
    assert events.count(("query", 9)) == int(peaked)
    assert events.count(("close", 24)) == 1
    if peaked:
        assert events.index(("query", 9)) < events.index(("close", 24))
    assert owner.settle(time.monotonic() + 1) is closure  # No re-query on receiving.

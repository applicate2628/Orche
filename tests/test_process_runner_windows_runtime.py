from __future__ import annotations

import concurrent.futures
import ctypes
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest


@pytest.mark.skipif(os.name != "nt", reason="native Windows environment equality")
def test_windows_environment_uses_native_ordinal_relation_and_empty_boundary() -> None:
    runner = _load_runner()
    api = runner._WindowsKernelV1()
    relation = api.k32.CompareStringOrdinal("ß", 1, "SS", 2, True)
    assert relation in (1, 3) and "ß".casefold() == "SS".casefold()
    pairs = (("ß", "one"), ("SS", "two"))
    block, duplicate = api.serialize_environment(pairs)
    expected = pairs if relation == 1 else tuple(reversed(pairs))
    assert block == "\0".join(f"{name}={value}" for name, value in expected) + "\0\0"
    assert not duplicate
    runner._validate_environment(tuple(runner.EnvironmentRowV1(*pair) for pair in pairs), api)
    with pytest.raises(runner.ProcessSupervisionError):
        runner._validate_environment((runner.EnvironmentRowV1("Path", "a"), runner.EnvironmentRowV1("PATH", "b")), api)
    runner._validate_environment((), api)
    runner._validate_environment((runner.EnvironmentRowV1("A", "x" * 32763),), api)


@pytest.mark.skipif(os.name != "nt", reason="native Windows API ownership")
def test_environment_validation_and_creation_share_the_acquired_api() -> None:
    runner = _load_runner()
    seen = []

    class API(runner._WindowsKernelV1):
        def __bool__(self):
            return False

        def serialize_environment(self, items):
            seen.append(id(self))
            return super().serialize_environment(items)

    api = API()
    owner = runner.ProcessRunnerV1(windows_api=api)
    request = _request(runner, (sys.executable, "-c", "print('ENV-OWNER-OK')"))
    try:
        result = owner.run(request)
        assert result.target_exit_code == 0 and result.failure_id is None
        assert result.resources_closed
        assert len(seen) >= 2 and set(seen) == {id(api)}
    finally:
        request.capture_sink_binding.close()
        assert owner.close().outcome == "closed"


@pytest.mark.skipif(os.name != "nt", reason="native Windows comparison failure")
def test_environment_native_comparison_failure_is_safe_and_not_a_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _load_runner()
    api = runner._WindowsKernelV1()
    monkeypatch.setattr(api.k32, "CompareStringOrdinal", lambda *_args: 0)
    rows = (runner.EnvironmentRowV1("A", "synthetic-secret"), runner.EnvironmentRowV1("B", "other"))
    with pytest.raises(runner.ProcessSupervisionError) as caught:
        runner._validate_environment(rows, api)
    assert caught.value.failure_id == "PSV1-REQUEST-INVALID"
    assert "synthetic-secret" not in str(caught.value)


@pytest.mark.skipif(os.name != "nt", reason="supplied Windows owner API")
def test_supplied_executable_owner_missing_api_never_chooses_a_default(monkeypatch: pytest.MonkeyPatch) -> None:
    import types
    runner = _load_runner()
    request = _request(runner, (sys.executable, "-c", "pass"))
    owner = types.SimpleNamespace(path=request.resolved_executable, identity_sha256="0" * 64, windows_api=None)

    def forbidden_default():
        raise AssertionError("provided owner was replaced")

    monkeypatch.setattr(runner, "_WindowsKernelV1", forbidden_default)
    try:
        with pytest.raises(runner.ProcessSupervisionError) as caught:
            runner.validate_process_request(request, owner)
        assert caught.value.failure_id == "PSV1-EXECUTABLE-UNRESOLVED"
    finally:
        request.capture_sink_binding.close()


ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = ROOT / "scripts" / "process_supervision" / "process_runner.py"
CHILD = ROOT / "tests" / "fixtures" / "process_supervision" / "child_helper.py"
SUPERVISOR = ROOT / "tests" / "fixtures" / "process_supervision" / "supervisor_helper.py"


def _load_runner():
    spec = importlib.util.spec_from_file_location("process_runner_windows_test", RUNNER_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_child_helper():
    spec = importlib.util.spec_from_file_location(
        "process_supervision_atomic_child_fixture", CHILD
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_fixture_marker_publication_is_atomic_and_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Marker existence cannot precede complete flushed UTF-8 content."""
    fixture = _load_child_helper()
    target = tmp_path / "marker.json"
    payload = json.dumps({"directPid": 41, "grandchildPid": 42})
    original_replace = fixture.os.replace
    observed = []

    def observe_replace(source, destination):
        source_path = Path(source)
        assert source_path.parent == target.parent
        assert Path(destination) == target
        assert not target.exists()
        assert source_path.read_text(encoding="utf-8") == payload
        observed.append(source_path.name)
        return original_replace(source, destination)

    monkeypatch.setattr(fixture.os, "replace", observe_replace)
    fixture._publish_marker_atomic(target, payload)

    assert observed
    assert target.read_text(encoding="utf-8") == payload
    assert not tuple(tmp_path.glob(".marker.json.*.tmp"))


def test_fixture_marker_temp_is_cleaned_when_replace_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed publication leaves neither a visible marker nor temp residue."""
    fixture = _load_child_helper()
    target = tmp_path / "marker.txt"

    def fail_replace(_source, _destination):
        raise OSError("injected replace failure")

    monkeypatch.setattr(fixture.os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failure"):
        fixture._publish_marker_atomic(target, "complete-token")

    assert not target.exists()
    assert not tuple(tmp_path.glob(".marker.txt.*.tmp"))


def _policy(runner, limit: int = 1024 * 1024):
    return runner.CapturePolicyV1(
        "windows-runtime-v1", limit, min(limit, 64 * 1024), min(limit, 128 * 1024),
        64 * 1024,
    )


def _request(runner, argv: tuple[str, ...], *, limit: int = 1024 * 1024, diagnostic=None, deadline=8.0):
    executable = Path(sys.executable).resolve()
    rows = tuple(
        runner.EnvironmentRowV1(name, os.environ[name])
        for name in ("PATH", "SYSTEMROOT", "TEMP", "TMP") if name in os.environ
    )
    return runner.ProcessRequestV1(
        1, argv, executable, str(ROOT), rows, None, time.monotonic() + deadline,
        _policy(runner, limit), runner.ProcessRunnerV1().mint_memory_capture_sink(),
        runner.SettlePolicyV1(5.0), diagnostic_port=diagnostic,
        windows_argv_profile_id="python-validator-json-echo-v1",
    )


pytestmark = pytest.mark.skipif(os.name != "nt", reason="real Windows process contract")


def test_suspended_target_cannot_write_first_marker_before_job_verification(tmp_path: Path) -> None:
    """GUARD-WINDOWS-JOB-BEFORE-EXEC: verification event precedes the first marker."""
    runner = _load_runner()
    marker = tmp_path / "first-marker.txt"

    class Port:
        def __init__(self) -> None:
            self.events: list[str] = []

        def emit(self, event_id: str, fields) -> None:
            self.events.append(event_id)
            if event_id == "process.supervision.windows.job-verified.v1":
                assert fields == {"ownershipConfirmed": True}
                assert not marker.exists()

    port = Port()
    request = _request(
        runner,
        (sys.executable, str(CHILD), "marker", "--marker", str(marker), "--token", "started"),
        diagnostic=port,
    )
    result = runner.ProcessRunnerV1().run(request)
    assert result.outcome == "success"
    assert result.tree.ownership_confirmed is True
    assert result.tree.tree_empty is True
    assert marker.read_text(encoding="utf-8") == "started"
    assert port.events == ["process.supervision.windows.job-verified.v1"]


def test_windows_environment_block_limit_is_checked_before_launch() -> None:
    """The generic byte cap must not admit a Windows block over 32767 units."""
    runner = _load_runner()
    request = _request(runner, (sys.executable, str(CHILD), "identity"))
    # "A=" + value + double NUL = 32768 UTF-16 code units, below the generic byte cap.
    request = runner.dataclasses.replace(
        request,
        environment=(runner.EnvironmentRowV1("A", "x" * 32764),),
    )
    with pytest.raises(runner.ProcessSupervisionError) as captured:
        runner.validate_process_request(request)
    assert captured.value.failure_id == "PSV1-REQUEST-INVALID"
    assert captured.value.terminal_stage == "request-validation"


def test_windows_pipe_preparation_finishes_before_target_resume(tmp_path, monkeypatch):
    """A failed native pipe transfer settles an unresumed child."""
    import msvcrt

    runner = _load_runner()
    api = runner._WindowsKernelV1()
    created = resumed = failed_transfer = 0
    create_process = api.k32.CreateProcessW
    resume_thread = api.k32.ResumeThread
    convert_handle = msvcrt.open_osfhandle

    def create(*args):
        nonlocal created
        result = create_process(*args)
        created += int(bool(result))
        return result

    def resume(*args):
        nonlocal resumed
        resumed += 1
        return resume_thread(*args)

    def convert(*args):
        nonlocal failed_transfer
        if created and not failed_transfer:
            failed_transfer += 1
            raise OSError("injected pipe conversion failure")
        return convert_handle(*args)

    monkeypatch.setattr(api.k32, "CreateProcessW", create)
    monkeypatch.setattr(api.k32, "ResumeThread", resume)
    monkeypatch.setattr(msvcrt, "open_osfhandle", convert)
    marker = tmp_path / "target-started"
    result = runner.ProcessRunnerV1(windows_api=api).run(
        _request(runner, (sys.executable, str(CHILD), "marker", "--marker", str(marker)))
    )
    assert (created, failed_transfer, resumed) == (1, 1, 0)
    assert not marker.exists()
    assert result.failure_id == "PSV1-DESCRIPTOR-OWNERSHIP"
    assert result.resources_closed and result.tree.tree_empty and result.tree.direct_reaped


def test_stdout_fd_transfer_failure_closes_taken_descriptor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed lifecycle handoff must not orphan the native binary descriptor."""
    runner = _load_runner()
    captured_fds: list[int] = []
    owner_type = runner._WINDOWS_JOB.WindowsJobProcessV1
    original_take = owner_type.take_stdout_fd
    original_transfer = runner.RunLifecycleV1.transfer_resource

    def record_take(self, **kwargs):
        captured_fds.append(self._fds["stdout"].fd)
        return original_take(self, **kwargs)

    def fail_stdout_transfer(self, name, action, *, state):
        if name.endswith(":stdout_parent"):
            raise RuntimeError("injected stdout handoff failure")
        return original_transfer(self, name, action, state=state)

    monkeypatch.setattr(owner_type, "take_stdout_fd", record_take)
    monkeypatch.setattr(runner.RunLifecycleV1, "transfer_resource", fail_stdout_transfer)
    owner = runner.ProcessRunnerV1()
    request = _request(runner, (sys.executable, str(CHILD), "identity"))
    try:
        with pytest.raises(RuntimeError, match="injected stdout handoff failure"):
            owner.run(request)
        assert captured_fds
        with pytest.raises(OSError):
            os.fstat(captured_fds[-1])
    finally:
        request.capture_sink_binding.close()
        owner.close()


@pytest.mark.parametrize("resume_value", (0, 2, 0xFFFFFFFE, 0xFFFFFFFF))
def test_resume_thread_non_one_never_runs_target(tmp_path: Path, resume_value: int) -> None:
    """GUARD-RESUME-COUNT-ONE: every non-one value terminates the suspended Job."""
    runner = _load_runner()
    marker = tmp_path / f"resume-{resume_value}.txt"
    api = runner._WindowsKernelV1()
    real_k32 = api.k32

    class Proxy:
        def __getattr__(self, name: str):
            if name == "ResumeThread":
                return lambda _handle: resume_value
            return getattr(real_k32, name)

    api.k32 = Proxy()
    request = _request(runner, (sys.executable, str(CHILD), "marker", "--marker", str(marker)))
    result = runner.ProcessRunnerV1(windows_api=api).run(request)
    assert result.failure_id == "PSV1-PROCESS-RESUME"
    assert result.terminal_stage == "process-resume"
    assert result.tree.tree_empty is not False
    assert not marker.exists()


def test_resume_thread_one_runs_target(tmp_path: Path) -> None:
    """GUARD-RESUME-COUNT-ONE: the real previous suspend count one is admitted."""
    runner = _load_runner()
    marker = tmp_path / "resume-one.txt"
    result = runner.ProcessRunnerV1().run(
        _request(runner, (sys.executable, str(CHILD), "marker", "--marker", str(marker)))
    )
    assert result.outcome == "success"
    assert result.tree_settlement_first_cause is None
    assert "treeSettlementFirstCause" not in runner.safe_serialize_result(result)
    assert marker.exists()


def test_handle_list_excludes_unrelated_inheritable_handle() -> None:
    """Only the three child standard handles cross CreateProcessW."""
    runner = _load_runner()
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateEventW.restype = ctypes.c_void_p
    event = k32.CreateEventW(None, True, False, None)
    assert event
    try:
        assert k32.SetHandleInformation(event, 1, 1)
        request = _request(
            runner,
            (sys.executable, str(CHILD), "check-handle", "--token", str(event)),
        )
        result = runner.ProcessRunnerV1().run(request)
        assert result.outcome == "success"
        assert request.capture_sink_binding.bytes_for("stdout") == b"not-inherited"
    finally:
        k32.CloseHandle(event)


def test_grandchild_retained_pipe_is_terminated_and_settled(tmp_path: Path) -> None:
    """A direct exit cannot report success while a Job descendant retains pipes."""
    runner = _load_runner()
    marker = tmp_path / "grandchild.txt"
    request = _request(
        runner,
        (
            sys.executable, str(CHILD), "grandchild-retains-pipe",
            "--marker", str(marker), "--token", "PID", "--sleep", "30",
        ),
        deadline=12.0,
    )
    started = time.monotonic()
    result = runner.ProcessRunnerV1().run(request)
    assert result.failure_id == "PSV1-TREE-SETTLEMENT"
    assert result.tree_settlement_first_cause is runner.TreeSettlementCauseV1.READER_DRAIN_DEADLINE
    assert "treeSettlementFirstCause" not in runner.safe_serialize_result(result)
    assert result.tree.tree_empty is True
    assert result.resources_closed is True
    assert time.monotonic() - started < 8.0
    # A private caller can project the enum into its terminal record without
    # treating final cleanup as the first cause or changing the V1 receipt.
    from dataclasses import asdict
    from json import dumps, loads

    private_native = asdict(result)
    first_cause = private_native.pop("tree_settlement_first_cause")
    terminal = loads(dumps({"native_exit": private_native["target_exit_code"],
                            "failure_id": private_native["failure_id"],
                            "tree_settlement_first_cause": first_cause.value,
                            "resources_closed": private_native["resources_closed"]}))
    assert terminal == {"native_exit": 0, "failure_id": "PSV1-TREE-SETTLEMENT",
                        "tree_settlement_first_cause": "reader-drain-deadline",
                        "resources_closed": True}
    assert "tree_settlement_first_cause" not in private_native



def test_concurrent_runs_keep_jobs_capture_and_outcomes_isolated() -> None:
    """Terminating one run cannot alter a peer run's Job, sink, or result."""
    runner = _load_runner()
    shared = runner.ProcessRunnerV1()
    bad = _request(runner, (sys.executable, str(CHILD), "infinite-writer"), limit=96 * 1024)
    good = _request(runner, (sys.executable, str(CHILD), "emit", "--bytes", "1024"))
    barrier = threading.Barrier(2)

    def execute(request):
        barrier.wait()
        return shared.run(request)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        bad_result, good_result = list(pool.map(execute, (bad, good)))
    assert bad_result.failure_id == "PSV1-CAPTURE-LIMIT"
    assert bad_result.tree.tree_empty is True
    assert good_result.outcome == "success"
    assert good_result.stdout.persisted_bytes == 1024
    assert good_result.stderr.persisted_bytes == 1024
    assert good_result.tree.tree_empty is True
    assert shared.windows_inheritance_coordinator.poisoned is False


def test_fast_finite_cap_plus_one_output_is_never_success() -> None:
    """A finite child cannot authorize its truncated capture."""

    runner = _load_runner()
    limit = 1025
    request = _request(
        runner,
        (sys.executable, str(CHILD), "emit", "--bytes", "513"),
        limit=limit,
    )

    result = runner.ProcessRunnerV1().run(request)

    assert result.outcome == "supervisor-failure"
    assert result.failure_id == "PSV1-CAPTURE-LIMIT"
    assert result.terminal_stage == "capture-limit"
    assert result.stdout.persisted_bytes + result.stderr.persisted_bytes == limit
    assert result.stdout.truncated or result.stderr.truncated


def test_nested_job_host_is_supported_or_denied_before_first_marker(tmp_path: Path) -> None:
    """The target host's outer Job cannot produce a partially-started nested launch."""
    runner = _load_runner()
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    k32.IsProcessInJob.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_int),
    ]
    k32.IsProcessInJob.restype = ctypes.c_int
    in_job = ctypes.c_int()
    assert k32.IsProcessInJob(k32.GetCurrentProcess(), None, ctypes.byref(in_job))
    assert in_job.value == 1, "BLOCKED: target-host process is not nested in a Job"
    marker = tmp_path / "nested-job.txt"
    result = runner.ProcessRunnerV1().run(
        _request(runner, (sys.executable, str(CHILD), "marker", "--marker", str(marker)))
    )
    if result.outcome == "success":
        assert result.tree.ownership_confirmed is True
        assert marker.exists()
    else:
        assert result.failure_id in {
            "PSV1-PROCESS-CREATE",
            "PSV1-TREE-VERIFICATION",
            "PSV1-ATTRIBUTE-LIST",
        }
        assert not marker.exists()


def test_supervisor_parent_death_kills_job_descendant(tmp_path: Path) -> None:
    """KILL_ON_JOB_CLOSE terminates the target when the supervisor process dies."""
    marker = tmp_path / "parent-death-pid.txt"
    supervisor = subprocess.Popen(
        [sys.executable, str(SUPERVISOR), str(RUNNER_PATH), str(CHILD), str(marker), str(ROOT)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    target_handle = None
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    try:
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline and not marker.exists():
            if supervisor.poll() is not None:
                pytest.fail(f"supervisor exited before target marker: {supervisor.returncode}")
            time.sleep(0.02)
        assert marker.exists(), "target did not reach its first marker"
        target_pid = int(marker.read_text(encoding="utf-8"))
        target_handle = k32.OpenProcess(0x00100000 | 0x0001, False, target_pid)
        assert target_handle
        supervisor.kill()
        supervisor.wait(timeout=5.0)
        assert k32.WaitForSingleObject(target_handle, 5000) == 0
    finally:
        if supervisor.poll() is None:
            supervisor.kill()
            supervisor.wait(timeout=5.0)
        if target_handle:
            if k32.WaitForSingleObject(target_handle, 0) != 0:
                k32.TerminateProcess(target_handle, 1)
            k32.CloseHandle(target_handle)


@pytest.mark.parametrize(
    ("api_name", "occurrence", "fake", "failure_id", "poisoned"),
    (
        ("CreatePipe", 1, 0, "PSV1-HANDLE-INHERITANCE", False),
        ("CreateJobObjectW", 1, 0, "PSV1-ATTRIBUTE-LIST", False),
        ("SetInformationJobObject", 1, 0, "PSV1-ATTRIBUTE-LIST", False),
        ("InitializeProcThreadAttributeList", 2, 0, "PSV1-ATTRIBUTE-LIST", False),
        ("UpdateProcThreadAttribute", 1, 0, "PSV1-ATTRIBUTE-LIST", False),
        ("SetHandleInformation", 1, 0, "PSV1-HANDLE-INHERITANCE", False),
        ("CreateProcessW", 1, 0, "PSV1-PROCESS-CREATE", False),
        ("SetHandleInformation", 4, 0, "PSV1-INHERITANCE-POISONED", True),
        ("IsProcessInJob", 1, 0, "PSV1-TREE-VERIFICATION", False),
    ),
)
def test_creation_fault_matrix_denies_before_target_marker(
    tmp_path: Path,
    api_name: str,
    occurrence: int,
    fake: int,
    failure_id: str,
    poisoned: bool,
) -> None:
    """Every Windows creation edge settles acquired resources without target code."""
    runner = _load_runner()
    marker = tmp_path / f"fault-{api_name}-{occurrence}.txt"
    api = runner._WindowsKernelV1()
    real_k32 = api.k32
    counts: dict[str, int] = {}

    class Proxy:
        def __getattr__(self, name: str):
            original = getattr(real_k32, name)
            if name != api_name:
                return original

            def call(*args):
                counts[name] = counts.get(name, 0) + 1
                if counts[name] == occurrence:
                    return fake
                return original(*args)

            return call

    api.k32 = Proxy()
    request = _request(runner, (sys.executable, str(CHILD), "marker", "--marker", str(marker)))
    result = runner.ProcessRunnerV1(windows_api=api).run(request)
    assert result.failure_id == failure_id
    assert result.resources_closed is True
    assert result.inheritance_poisoned is poisoned
    assert not marker.exists()


@pytest.mark.parametrize("case", ("reaped", "unreaped", "job-close-unconfirmed"))
def test_pre_resume_refusal_observes_exit_after_job_release(monkeypatch, case):
    """Exercise the normal runner without launching a target or an argv probe."""
    runner = _load_runner()
    api = runner._WindowsKernelV1()
    native = api.k32
    close_native = native.CloseHandle
    job, child, thread = 0x70001, 0x70003, 0x70005
    events = []

    def create(*args):
        assert args[5] & api.CREATE_SUSPENDED
        info = args[-1]._obj
        info.hProcess, info.hThread, info.dwProcessId, info.dwThreadId = child, thread, 31, 32
        return True

    def close(handle):
        if handle not in (job, child, thread):
            return close_native(handle)
        assert ("close", handle) not in events
        events.append(("close", handle))
        return handle != job or case != "job-close-unconfirmed"

    def wait(handle, milliseconds):
        assert (handle, milliseconds) == (child, 0) and ("close", child) not in events
        events.append(("wait", child))
        return api.WAIT_OBJECT_0 if case == "reaped" and ("close", job) in events else api.WAIT_TIMEOUT

    def exit_code(handle, code):
        assert handle == child and case == "reaped" and ("close", job) in events
        code._obj.value = 17
        return True

    monkeypatch.setattr(native, "CreateJobObjectW", lambda *_: job)
    for name in ("SetInformationJobObject", "UpdateProcThreadAttribute",
                 "TerminateJobObject", "QueryInformationJobObject"):
        monkeypatch.setattr(native, name, lambda *_: True)
    monkeypatch.setattr(native, "CreateProcessW", create)
    monkeypatch.setattr(native, "IsProcessInJob", lambda *_: False)
    monkeypatch.setattr(native, "ResumeThread", lambda *_: pytest.fail("resumed refused child"))
    monkeypatch.setattr(native, "WaitForSingleObject", wait)
    monkeypatch.setattr(native, "GetExitCodeProcess", exit_code)
    monkeypatch.setattr(native, "CloseHandle", close)
    monkeypatch.setattr(runner._WINDOWS_JOB, "_SETTLEMENT_GRACE_SECONDS", 0.0)
    request = runner.dataclasses.replace(
        _request(runner, (str(Path(sys.executable).resolve()), "-c", "pass")),
        windows_argv_profile_id="native-parser-contract-v1",
        windows_parser_contract=runner.accept_windows_parser_contract(
            family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
            basis="Python wide CRT parser in inert Windows launch fixture",
            origin="installed-integration",
        ),
    )
    owner = runner.ProcessRunnerV1(windows_api=api)
    try:
        result = owner.run(request)
    finally:
        closed = owner.close()
        request.capture_sink_binding.close()

    assert (result.failure_id, result.terminal_stage) == ("PSV1-TREE-VERIFICATION", "tree-verification")
    assert result.outcome == "supervisor-failure" and not result.tree.ownership_confirmed
    reaped = case == "reaped"
    assert result.tree.direct_reaped is reaped
    assert result.target_exit_code == (17 if reaped else None)
    assert result.resources_closed is reaped
    assert result.cleanup_uncertain is (not reaped)
    assert result.tree.job_handle_closed is (case != "job-close-unconfirmed")
    assert closed.outcome == ("closed" if reaped else "failed-unsettled")
    expected = [("wait", child), ("close", job)]
    if case != "job-close-unconfirmed":
        expected.append(("wait", child))
    assert [entry for entry in events if entry != ("close", thread)] == [*expected, ("close", child)]


def test_wait_failure_is_typed_and_settled() -> None:
    """WAIT_FAILED cannot spin until the caller deadline or report success."""
    runner = _load_runner()
    api = runner._WindowsKernelV1()
    real_k32 = api.k32

    class Proxy:
        def __getattr__(self, name: str):
            if name == "WaitForSingleObject":
                return lambda _handle, _milliseconds: 0xFFFFFFFF
            return getattr(real_k32, name)

    api.k32 = Proxy()
    started = time.monotonic()
    result = runner.ProcessRunnerV1(windows_api=api).run(
        _request(runner, (sys.executable, str(CHILD), "sleep", "--sleep", "30"), deadline=2.0)
    )
    assert result.failure_id == "PSV1-INTERNAL"
    assert result.tree.tree_empty is True
    assert time.monotonic() - started < 1.0


def test_terminate_failure_is_recorded_without_erasing_primary_failure() -> None:
    """A genuine TerminateJobObject failure uses last-close and stays ambiguous."""
    runner = _load_runner()
    api = runner._WindowsKernelV1()
    real_k32 = api.k32

    class Proxy:
        def __getattr__(self, name: str):
            original = getattr(real_k32, name)
            if name != "TerminateJobObject":
                return original

            def call(*args):
                return 0

            return call

    api.k32 = Proxy()
    result = runner.ProcessRunnerV1(windows_api=api).run(
        _request(runner, (sys.executable, str(CHILD), "infinite-writer"), limit=64 * 1024)
    )
    assert result.failure_id == "PSV1-JOB-TERMINATE"
    assert result.tree_settlement_first_cause is None
    assert result.tree.settlement_state == "AMBIGUOUS"
    assert result.tree.tree_empty is False
    assert result.tree.job_handle_closed is True


def test_genuine_terminate_failure_outer_oracle_proves_last_close_reaps_tree(
    tmp_path: Path,
) -> None:
    """A test-only duplicate Job handle proves the production last-close transition."""
    runner = _load_runner()
    marker = tmp_path / "last-close-tree.json"
    api = runner._WindowsKernelV1()
    real_k32 = api.k32
    from ctypes import wintypes

    real_k32.GetCurrentProcess.restype = wintypes.HANDLE
    real_k32.DuplicateHandle.argtypes = [
        wintypes.HANDLE,
        wintypes.HANDLE,
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.HANDLE),
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    real_k32.DuplicateHandle.restype = wintypes.BOOL
    real_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    real_k32.OpenProcess.restype = wintypes.HANDLE
    current = real_k32.GetCurrentProcess()
    original_job = None
    outer_job = wintypes.HANDLE()
    production_job_closed = threading.Event()

    class Proxy:
        def __getattr__(self, name: str):
            original = getattr(real_k32, name)
            if name == "CreateJobObjectW":
                def create(*args):
                    nonlocal original_job
                    original_job = original(*args)
                    assert original_job
                    duplicate = wintypes.HANDLE()
                    assert real_k32.DuplicateHandle(
                        current,
                        original_job,
                        current,
                        ctypes.byref(duplicate),
                        0,
                        False,
                        0x2,
                    )
                    outer_job.value = duplicate.value
                    return original_job

                return create
            if name == "TerminateJobObject":
                return lambda *_args: 0
            if name == "CloseHandle":
                def close(handle):
                    value = original(handle)
                    if original_job is not None and int(handle) == int(original_job):
                        production_job_closed.set()
                    return value

                return close
            return original

    api.k32 = Proxy()
    request = _request(
        runner,
        (
            sys.executable,
            str(CHILD),
            "tree-hold-writer",
            "--marker",
            str(marker),
        ),
        limit=64 * 1024,
        deadline=10.0,
    )
    owner = runner.ProcessRunnerV1(windows_api=api)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(owner.run, request)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and not marker.exists():
            time.sleep(0.01)
        assert marker.exists()
        identities = json.loads(marker.read_text(encoding="utf-8"))
        direct = real_k32.OpenProcess(
            0x00100000 | 0x0001, False, identities["directPid"]
        )
        grandchild = real_k32.OpenProcess(
            0x00100000 | 0x0001, False, identities["grandchildPid"]
        )
        assert direct and grandchild
        try:
            assert production_job_closed.wait(5.0)
            accounting = runner.JOBOBJECT_BASIC_ACCOUNTING_INFORMATION()
            returned = ctypes.c_ulong()
            assert real_k32.QueryInformationJobObject(
                outer_job.value,
                1,
                ctypes.byref(accounting),
                ctypes.sizeof(accounting),
                ctypes.byref(returned),
            )
            assert accounting.ActiveProcesses >= 2
            assert real_k32.CloseHandle(outer_job.value)
            outer_job.value = None
            assert real_k32.WaitForSingleObject(direct, 5000) == 0
            assert real_k32.WaitForSingleObject(grandchild, 5000) == 0
            result = future.result(timeout=6.0)
        finally:
            real_k32.CloseHandle(direct)
            real_k32.CloseHandle(grandchild)
            if outer_job.value:
                real_k32.CloseHandle(outer_job.value)
    before = request.capture_sink_binding.bytes_for("stdout")
    time.sleep(0.1)
    assert request.capture_sink_binding.bytes_for("stdout") == before
    assert result.failure_id == "PSV1-JOB-TERMINATE"
    assert result.tree.settlement_state == "AMBIGUOUS"
    assert result.tree.tree_empty is False


def test_query_failure_denies_tree_empty_success() -> None:
    """A failed Job active-process query cannot authorize EMPTY."""
    runner = _load_runner()
    api = runner._WindowsKernelV1()
    real_k32 = api.k32

    events = []

    class Proxy:
        def __getattr__(self, name: str):
            original = getattr(real_k32, name)
            if name == "QueryInformationJobObject":
                # Permit the internal argument probe; fail only the task's Job.
                return lambda *args: 0 if events else original(*args)
            return original

    class Port:
        def emit(self, event_id, fields):
            events.append(event_id)

    port = Port()
    api.k32 = Proxy()
    result = runner.ProcessRunnerV1(windows_api=api).run(
        _request(runner, (sys.executable, str(CHILD), "identity"), diagnostic=port)
    )
    assert result.failure_id == "PSV1-TREE-SETTLEMENT"
    assert result.tree_settlement_first_cause is runner.TreeSettlementCauseV1.JOB_CLOSURE_INCOMPLETE
    assert result.tree.tree_empty is False
    assert "WJOB-JOB-QUERY" in result.cleanup_issues
    assert events == ["process.supervision.windows.job-verified.v1"]


def test_close_failure_overrides_apparent_success() -> None:
    """A native-handle close failure cannot leave outcome=success."""
    runner = _load_runner()
    api = runner._WindowsKernelV1()
    real_k32 = api.k32
    failed = False

    class Proxy:
        def __getattr__(self, name: str):
            original = getattr(real_k32, name)
            if name != "CloseHandle":
                return original

            def call(*args):
                nonlocal failed
                value = original(*args)
                if not failed:
                    failed = True
                    return 0
                return value

            return call

    api.k32 = Proxy()
    result = runner.ProcessRunnerV1(windows_api=api).run(
        _request(runner, (sys.executable, str(CHILD), "identity"))
    )
    assert result.failure_id == "PSV1-RESOURCE-CLOSE"
    assert result.outcome == "supervisor-failure"
    assert result.resources_closed is False


def test_capture_sink_short_write_terminates_owned_tree() -> None:
    """A short sink write becomes capture I/O failure, not partial success."""
    runner = _load_runner()

    class ShortSink(runner.MemoryCaptureSinkV1):
        def write(self, stream: str, data: bytes) -> int:
            super().write(stream, data)
            return max(0, len(data) - 1)

    request = _request(runner, (sys.executable, str(CHILD), "emit", "--bytes", "4096"))
    request = runner.dataclasses.replace(request, capture_sink_binding=ShortSink())
    result = runner.ProcessRunnerV1().run(request)
    assert result.failure_id == "PSV1-REQUEST-INVALID"
    assert result.tree.ownership_confirmed is False


def test_real_broken_stdin_pipe_reports_written_bytes_incomplete() -> None:
    """A child closing stdin before a large body is complete fails input delivery."""
    runner = _load_runner()
    request = _request(runner, (sys.executable, str(CHILD), "close-stdin", "--sleep", "30"))
    request = runner.dataclasses.replace(request, stdin_bytes=b"x" * (4 * 1024 * 1024))
    result = runner.ProcessRunnerV1().run(request)
    # The blocked writer only observes the broken pipe when the deadline
    # terminates the child; that earlier deadline is not replaced by the
    # later stdin failure, but the incomplete delivery is still reported.
    assert result.failure_id in {
        "PSV1-STDIN-BROKEN-PIPE", "PSV1-STDIN-SHORT-WRITE", "PSV1-DEADLINE",
    }
    assert result.stdin.complete is False
    assert result.stdin.written_bytes < result.stdin.expected_bytes
    assert result.tree.tree_empty is True



@pytest.mark.skipif(os.name != "nt", reason="native process exit status")
def test_signaled_native_exit_259_does_not_poll_as_running() -> None:
    runner = _load_runner()
    api = runner._WindowsKernelV1()
    native = api.k32
    reads = []

    class Probe:
        def GetExitCodeProcess(self, *args):
            ok = native.GetExitCodeProcess(*args)
            if ok:
                reads.append(1)
            return ok

        def __getattr__(self, name):
            return getattr(native, name)

    api.k32 = Probe()
    request = _request(runner, (sys.executable, "-c", "raise SystemExit(259)"))
    owner = runner.ProcessRunnerV1(windows_api=api)
    try:
        result = owner.run(request)
        assert result.target_exit_code == 259
        assert len(reads) <= 2, f"exit status read {len(reads)} times"
    finally:
        request.capture_sink_binding.close()
        assert owner.close().outcome == "closed"


@pytest.mark.skipif(os.name != "nt", reason="native process signal")
def test_process_exit_waits_for_readers_without_spinning(monkeypatch) -> None:
    runner = _load_runner()
    api = runner._WindowsKernelV1()
    native = api.k32
    reader = runner._reader_fd
    release_reader = threading.Event()
    exits_while_reader_pending = []
    timer = threading.Timer(0.35, release_reader.set)
    timer.daemon = True

    def reader_after_signal(fd, stream, *args):
        if stream == "stdout":
            release_reader.wait(3)
        return reader(fd, stream, *args)

    class Probe:
        def WaitForSingleObject(self, handle, timeout):
            result = native.WaitForSingleObject(handle, timeout)
            if timeout and result == api.WAIT_OBJECT_0 and not release_reader.is_set():
                exits_while_reader_pending.append(1)
                if len(exits_while_reader_pending) == 1:
                    timer.start()
            return result

        def __getattr__(self, name):
            return getattr(native, name)

    api.k32 = Probe()
    monkeypatch.setattr(runner, "_reader_fd", reader_after_signal)
    request = _request(runner, (sys.executable, "-c", "print('drained')"))
    owner = runner.ProcessRunnerV1(windows_api=api)
    try:
        result = owner.run(request)
        assert result.outcome == "success"
        assert request.capture_sink_binding.bytes_for("stdout").strip() == b"drained"
        assert 1 <= len(exits_while_reader_pending) <= 20, len(exits_while_reader_pending)
    finally:
        timer.cancel()
        release_reader.set()
        request.capture_sink_binding.close()
        assert owner.close().outcome == "closed"



@pytest.mark.parametrize(
    "mode", ["natural", "grace", "legacy-opt-in", "legacy-opt-out", "cancel",
             "deadline", "terminate-failed", "owner-before", "owner-after",
             "owner-after-probe"],
)
def test_post_eof_settlement_with_silent_owned_descendant(monkeypatch, mode) -> None:
    """An empty Job completes normally; an active Job observes request stop."""
    runner = _load_runner()
    armed = threading.Event()
    job_type = runner._WINDOWS_JOB.WindowsJobProcessV1
    legacy = mode in {"legacy-opt-in", "legacy-opt-out"}
    if legacy:
        # Exercise the stock helper's previous ABI on a real Windows Job
        # without storing a second copy of that helper in the test pack.
        settle = job_type.settle

        def legacy_settle(job, deadline, *, terminate=False, stop_requested=None):
            return settle(job, deadline, terminate=terminate, stop_requested=stop_requested)

        monkeypatch.setattr(job_type, "settle", legacy_settle)
        monkeypatch.delattr(job_type, "enable_grace_observation", raising=False)
    original_query = job_type._active_processes
    late_owner = mode in {"owner-after", "owner-after-probe"}
    owner_mode = mode == "owner-before" or late_owner
    timeout_expected = mode in {"deadline", "owner-after"}
    lifecycle = None

    def observe_active(self):
        active = original_query(self)
        if active and self.poll() is not None:
            if owner_mode and not armed.is_set():
                assert lifecycle is not None
                if late_owner:
                    while (remaining := request.deadline_monotonic - time.monotonic()) > 0:
                        time.sleep(remaining)
                else:
                    assert time.monotonic() < request.deadline_monotonic
                lifecycle.request_cancel()
            armed.set()
        return active

    monkeypatch.setattr(job_type, "_active_processes", observe_active)
    delay = 0.5 if mode == "natural" else 30
    parent = (
        "import subprocess, sys;"
        f"subprocess.Popen([sys.executable, '-c', 'import time; time.sleep({delay})'], "
        "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)"
    )
    events = []

    class Port:
        def emit(self, event_id, fields):
            if event_id == "process.supervision.windows.job-grace.v1":
                events.append((fields, bool(attempts)))
                raise OSError("a private observer must not change the result")

    request = _request(
        runner, (sys.executable, "-c", parent),
        deadline=2.5 if timeout_expected or late_owner else 8.0,
        diagnostic=None if mode == "legacy-opt-out" else Port(),
    )
    request = runner.dataclasses.replace(
        request,
        cancellation_probe=armed.is_set if mode in {"cancel", "terminate-failed", "owner-after-probe"} else None,
        settle_policy=runner.SettlePolicyV1(5.0 if timeout_expected or late_owner else 2.0),
    )
    api = runner._WindowsKernelV1()
    native = api.k32
    attempts = []

    class Probe:
        def TerminateJobObject(self, *args):
            # Really terminate the owned fixture even when simulating an
            # inconclusive native result; never leave a child for the host.
            armed_at_stop = armed.is_set()
            result = native.TerminateJobObject(*args)
            attempts.append(result)
            if not legacy:
                assert armed_at_stop
            return 0 if mode == "terminate-failed" else result

        def __getattr__(self, name):
            return getattr(native, name)

    api.k32 = Probe()
    owner = runner.ProcessRunnerV1(windows_api=api)
    if owner_mode:
        lifecycle = owner._begin_lifecycle()
    try:
        result = owner.run(request, lifecycle=lifecycle)
        assert armed.is_set(), "never observed a silent live owned process after direct exit"
        assert result.target_exit_code == 0
        if mode != "grace":
            assert not events
        if mode == "grace" or legacy:
            assert attempts and attempts[0]
            assert result.failure_id == "PSV1-TREE-SETTLEMENT"
            assert result.tree_settlement_first_cause is runner.TreeSettlementCauseV1.JOB_REQUIRED_TERMINATION
            assert result.tree.tree_empty and result.resources_closed
            if not legacy:
                assert len(events) == 1
                fields, after_termination = events[0]
                assert after_termination
                assert fields["runTokenSha256"] == result.run_token_sha256
                assert fields["activeProcesses"] == 1
                assert fields["directExitObservedAtEntry"] and fields["readersFinishedAtEntry"]
                assert 0 <= fields["cleanupRemainingMs"] <= 250
                assert fields["cleanupRemainingMs"] <= fields["cleanupAtEntryMs"] <= 2000
                assert fields["executionRemainingMs"] > fields["cleanupRemainingMs"]
        elif mode == "natural":
            assert not attempts
            assert result.failure_id is None
            assert result.outcome == "success"
            assert result.tree.tree_empty is True
            assert result.resources_closed
        elif mode == "terminate-failed":
            assert attempts and attempts[0]
            assert result.failure_id == "PSV1-JOB-TERMINATE"
            assert result.tree.settlement_state == "AMBIGUOUS"
        else:
            assert result.tree.tree_empty is True
            assert result.resources_closed
            assert attempts and attempts[0]
            assert result.failure_id == (
                "PSV1-DEADLINE" if timeout_expected else "PSV1-CANCELLED"
            )
            assert result.timed_out is timeout_expected
            assert result.cancelled is not timeout_expected
    finally:
        request.capture_sink_binding.close()
        closed = owner.close()
        if mode == "terminate-failed":
            assert closed.outcome == "failed-unsettled"
            assert len(closed.unsettled_run_token_sha256) == 1
        else:
            assert closed.outcome == "closed"



@pytest.mark.parametrize("failed_name", ["thread", "job"])
def test_failed_named_handle_close_keeps_other_evidence(monkeypatch, failed_name) -> None:
    """An unconfirmed CloseHandle does not make the receipt attest that handle."""
    runner = _load_runner()
    job_type = runner._WINDOWS_JOB.WindowsJobProcessV1
    close_named = job_type._close_handle
    target = []
    observed = []

    class API(runner._WindowsKernelV1):
        def close(self, handle):
            closed = super().close(handle)
            if target and handle == target[-1] and not observed:
                observed.append(closed)
                return False
            return closed

    def select_handle(self, name):
        handle = self._handles[name]
        if name != failed_name or handle is None or observed:
            return close_named(self, name)
        target.append(handle)
        try:
            return close_named(self, name)
        finally:
            target.pop()

    monkeypatch.setattr(job_type, "_close_handle", select_handle)
    request = _request(runner, (sys.executable, str(CHILD), "identity"))
    owner = runner.ProcessRunnerV1(windows_api=API())
    try:
        result = owner.run(request)
        assert observed == [True], "fixture must physically close the injected handle"
        assert result.outcome == "supervisor-failure"
        assert not result.resources_closed
        assert result.tree.primary_thread_closed is (failed_name != "thread")
        assert result.tree.job_handle_closed is (failed_name != "job")
    finally:
        request.capture_sink_binding.close()
        owner.close()



def test_final_windows_job_cleanup_reuses_one_absolute_deadline(tmp_path, monkeypatch) -> None:
    """Time spent collecting direct exit cannot extend the Job cleanup allowance."""
    runner = _load_runner()
    job_type = runner._WINDOWS_JOB.WindowsJobProcessV1
    old_wait = job_type.wait
    old_settle = job_type.settle
    marker = tmp_path / "child-entered"
    observed = {}

    def observe_wait(owner, deadline):
        if marker.is_file() and owner.pid > 0 and "wait" not in observed:
            observed["wait"] = deadline
            time.sleep(0.30)
        return old_wait(owner, deadline)

    def observe_settle(owner, deadline, **kwargs):
        if marker.is_file() and owner.pid > 0:
            observed.setdefault("settle", deadline)
        return old_settle(owner, deadline, **kwargs)

    monkeypatch.setattr(job_type, "wait", observe_wait)
    monkeypatch.setattr(job_type, "settle", observe_settle)
    script = f"from pathlib import Path; Path({str(marker)!r}).touch()"
    request = _request(runner, (sys.executable, "-c", script))
    request = runner.dataclasses.replace(request, settle_policy=runner.SettlePolicyV1(0.6))
    owner = runner.ProcessRunnerV1()
    try:
        result = owner.run(request)
        assert result.outcome == "success" and result.resources_closed
        assert set(observed) == {"wait", "settle"}
        assert observed["wait"] == observed["settle"], "final cleanup received a renewed deadline"
    finally:
        request.capture_sink_binding.close()
        assert owner.close().outcome == "closed"



def test_windows_hook_spool_write_does_not_delay_native_stop(tmp_path) -> None:
    """The native owner can end the child while an admitted file write is pending."""
    runner = _load_runner()
    entered, release, stopped = threading.Event(), threading.Event(), threading.Event()
    script = tmp_path / "check-hook-health.py"
    script.write_text(
        "import time\nprint('controlled', flush=True)\ntime.sleep(4)\n",
        encoding="utf-8",
    )

    class GatedSpool:
        def __init__(self, raw):
            self.raw = raw

        def write(self, data):
            entered.set()
            if not release.wait(7):
                raise RuntimeError("fixture release guard")
            return self.raw.write(data)

        def __getattr__(self, name):
            return getattr(self.raw, name)

    api = runner._WindowsKernelV1()
    native = api.k32

    class Probe:
        def TerminateJobObject(self, handle, code):
            result = native.TerminateJobObject(handle, code)
            if result and entered.is_set():
                stopped.set()
            return result

        def __getattr__(self, name):
            return getattr(native, name)

    api.k32 = Probe()
    exe = Path(sys.executable).resolve()
    env = tuple(
        runner.EnvironmentRowV1(key, os.environ[key])
        for key in ("PATH", "SYSTEMROOT", "TEMP", "TMP") if key in os.environ
    )
    with (tmp_path / "stdout.spool").open("w+b") as raw, runner.ProcessRunnerV1(windows_api=api) as owner:
        deadline = time.monotonic() + 2.0
        request = owner.build_hook_health_request(
            argv=(str(exe), str(script)), resolved_executable=exe, cwd=str(tmp_path),
            environment=env, deadline_monotonic=deadline, settle_timeout_seconds=1.0,
            stdout_spool=GatedSpool(raw), trusted_script=script,
        )
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            work = pool.submit(owner.run, request)
            try:
                assert entered.wait(1.8), "fixture never entered the admitted spool write"
                stopped_before_release = stopped.wait(max(0.0, deadline + 0.5 - time.monotonic()))
            finally:
                release.set()
            result = work.result(timeout=6)
        assert result.failure_id == "PSV1-DEADLINE"
        assert result.tree.tree_empty is True and result.resources_closed
        assert stopped_before_release, "native stop waited for unrelated storage completion"


@pytest.mark.skipif(os.name != "nt", reason="native Windows hook-health output")
@pytest.mark.parametrize("flush_phase", ["on-time", "reserve", "expired"])
def test_windows_hook_spool_success_requires_timely_output(tmp_path, flush_phase) -> None:
    runner = _load_runner()
    script = tmp_path / "check-hook-health.py"
    script.write_text("print('controlled', flush=True)\n", encoding="utf-8")
    entered, release = threading.Event(), threading.Event()

    class ControlledSpool:
        def __init__(self, raw):
            self.raw = raw

        def flush(self):
            entered.set()
            if not release.wait(6.0):
                raise RuntimeError("fixture release guard")
            self.raw.flush()

        def __getattr__(self, name):
            return getattr(self.raw, name)

    executable = Path(sys.executable).resolve()
    environment = tuple(
        runner.EnvironmentRowV1(key, os.environ[key])
        for key in ("PATH", "SYSTEMROOT", "TEMP", "TMP") if key in os.environ
    )
    with (tmp_path / "stdout.spool").open("w+b") as raw, runner.ProcessRunnerV1() as owner:
        deadline = time.monotonic() + 3.0
        request = owner.build_hook_health_request(
            argv=(str(executable), str(script)), resolved_executable=executable,
            cwd=str(tmp_path), environment=environment, deadline_monotonic=deadline,
            settle_timeout_seconds=0.6, stdout_spool=ControlledSpool(raw), trusted_script=script,
        )
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            work = pool.submit(owner.run, request)
            try:
                assert entered.wait(2.5), "ordinary flush did not begin before the deadline"
                if flush_phase != "on-time":
                    release_at = deadline + (0.8 if flush_phase == "expired" else 0.05)
                    time.sleep(max(0.0, release_at - time.monotonic()))
            finally:
                release.set()
            result = work.result(timeout=5)
        assert result.target_exit_code == 0
        assert result.tree.tree_empty
        assert result.resources_closed is (flush_phase != "expired")
        if flush_phase == "expired":
            assert (result.outcome, result.failure_id, result.timed_out) == (
                "supervisor-failure", "PSV1-DEADLINE", True,
            )
        else:
            assert (result.outcome, result.failure_id, result.timed_out) == ("success", None, False)


@pytest.mark.skipif(os.name != "nt", reason="native Windows hook-health output")
@pytest.mark.parametrize("blocked_operation", ["write", "flush"])
@pytest.mark.parametrize("observe_only", [False, True], ids=["terminal", "snapshot"])
def test_windows_hook_spool_deadline_returns_while_io_is_pending(
    tmp_path, blocked_operation, observe_only, monkeypatch,
):
    runner = _load_runner()
    captures = []
    capture_class = runner.BoundedCaptureV1

    class ObservedCapture(capture_class):
        def __init__(self, policy, sink=None):
            super().__init__(policy, sink)
            if sink is not None:
                captures.append(self)

    if observe_only:
        monkeypatch.setattr(runner, "BoundedCaptureV1", ObservedCapture)
    script = tmp_path / "check-hook-health.py"
    script.write_text(
        "import time\nprint('controlled', flush=True)\n"
        + ("time.sleep(4)\n" if blocked_operation == "write" else ""),
        encoding="utf-8",
    )
    entered, release, flushed = threading.Event(), threading.Event(), threading.Event()
    flush_calls = []

    class ControlledSpool:
        def __init__(self, raw):
            self.raw = raw

        def _stall(self, operation):
            if operation == blocked_operation:
                entered.set()
                if not release.wait(7.0):
                    raise RuntimeError("fixture release guard")

        def write(self, data):
            self._stall("write")
            return self.raw.write(data)

        def flush(self):
            flush_calls.append(threading.current_thread())
            self._stall("flush")
            self.raw.flush()
            flushed.set()

        def __getattr__(self, name):
            return getattr(self.raw, name)

    executable = Path(sys.executable).resolve()
    environment = tuple(
        runner.EnvironmentRowV1(key, os.environ[key])
        for key in ("PATH", "SYSTEMROOT", "TEMP", "TMP") if key in os.environ
    )
    with (tmp_path / "stdout.spool").open("w+b") as raw, runner.ProcessRunnerV1() as owner:
        deadline = time.monotonic() + 3.0
        request = owner.build_hook_health_request(
            argv=(str(executable), str(script)), resolved_executable=executable,
            cwd=str(tmp_path), environment=environment, deadline_monotonic=deadline,
            settle_timeout_seconds=0.6, stdout_spool=ControlledSpool(raw), trusted_script=script,
        )
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            work = pool.submit(owner.run, request)
            try:
                assert entered.wait(2.5), "the controlled regular-file operation did not start"
                if observe_only:
                    capture = captures[-1]
                    assert capture.is_hook_health_spool
                    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as snapshot_pool:
                        observation = snapshot_pool.submit(capture.snapshot)
                        try:
                            stdout = observation.result(timeout=0.5)["stdout"]
                            assert stdout.observed_bytes > 0
                            if blocked_operation == "write":
                                assert stdout.persisted_bytes == 0
                                assert stdout.sink_reference is None
                            else:
                                assert stdout.persisted_bytes == stdout.observed_bytes
                        finally:
                            release.set()
                    return
                result = work.result(timeout=max(0.01, deadline + 1.0 - time.monotonic()))
                assert not raw.closed
                assert result.failure_id == "PSV1-DEADLINE" and result.timed_out
                assert result.tree.tree_empty and not result.resources_closed
                pending = owner.close()
                assert pending.unsettled_run_token_sha256 == (result.run_token_sha256,)
            finally:
                release.set()
        assert flushed.wait(2.0), "deferred owner did not finish after the fixture released"
        assert len(flush_calls) == 1
        assert work.result(timeout=5) is result


@pytest.mark.skipif(os.name != "nt", reason="Windows file ownership")
@pytest.mark.parametrize(
    "flush_fails,after_cutoff",
    [
        pytest.param(False, False, id="early-cancel"),
        pytest.param(True, False, id="early-cancel-flush-error"),
        pytest.param(False, True, id="deadline-before-cancel"),
    ],
)
def test_windows_hook_spool_cancellation_interrupts_wait_not_flush(tmp_path, monkeypatch, flush_fails, after_cutoff):
    runner = _load_runner()
    entered, released, cancelled, flushed = (threading.Event() for _ in range(4))
    request_cancel = runner.RunLifecycleV1.request_cancel
    cutoff_observed, resume_finalization = threading.Event(), threading.Event()
    expired_lifecycles = []
    if after_cutoff:
        finalize = runner.RunLifecycleV1.finalize_once

        def observe_cutoff(self, deadline, *, deferred_deadline=None):
            result = finalize(self, deadline, deferred_deadline=deferred_deadline)
            if deferred_deadline is not None:
                assert time.monotonic() >= deferred_deadline
                assert not self.resource_finished_by("capture-sink", deferred_deadline)
                assert not self.cancelled
                expired_lifecycles.append(self)
                cutoff_observed.set()
                assert resume_finalization.wait(5)
            return result

        monkeypatch.setattr(runner.RunLifecycleV1, "finalize_once", observe_cutoff)

    def observe(self):
        request_cancel(self)
        cancelled.set()

    monkeypatch.setattr(runner.RunLifecycleV1, "request_cancel", observe)

    class HeldSpool:
        def __init__(self, raw):
            self.raw = raw
        def flush(self):
            entered.set()
            assert released.wait(15), "fixture release guard"
            try:
                if flush_fails:
                    raise OSError("controlled flush failure")
                self.raw.flush()
            finally:
                flushed.set()
        def __getattr__(self, name):
            return getattr(self.raw, name)

    script = tmp_path / "check-hook-health.py"
    script.write_text("print('controlled', flush=True)\n", encoding="utf-8")
    executable = Path(sys.executable).resolve()
    env = tuple(runner.EnvironmentRowV1(key, os.environ[key])
                for key in ("PATH", "SYSTEMROOT", "TEMP", "TMP") if key in os.environ)
    with (tmp_path / "output.spool").open("w+b") as raw, runner.ProcessRunnerV1() as owner:
        request = owner.build_hook_health_request(
            argv=(str(executable), str(script)), resolved_executable=executable,
            cwd=str(tmp_path), environment=env, deadline_monotonic=time.monotonic() + 5.0,
            settle_timeout_seconds=0.5, stdout_spool=HeldSpool(raw), trusted_script=script,
        )
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            work = pool.submit(owner.run, request)
            try:
                assert entered.wait(2.5)
                if after_cutoff:
                    assert cutoff_observed.wait(6)
                close = pool.submit(owner.close)
                assert cancelled.wait(1.0)
                resume_finalization.set()
                result = work.result(timeout=1.0)
                if after_cutoff:
                    assert result.failure_id == "PSV1-DEADLINE" and result.timed_out
                    assert not result.cancelled
                    pending = close.result(timeout=2)
                    assert pending.outcome == "failed-unsettled"
                    assert pending.unsettled_run_token_sha256 == (result.run_token_sha256,)
                else:
                    assert result.failure_id == "PSV1-CANCELLED" and result.cancelled
                    assert not result.timed_out
                assert not result.resources_closed
                assert result.target_exit_code == 0 and result.tree.tree_empty
                assert not flushed.is_set() and not raw.closed
            finally:
                resume_finalization.set()
                released.set()
            assert flushed.wait(2.0)
            if after_cutoff:
                assert len(expired_lifecycles) == 1
                assert expired_lifecycles[0].wait_settled(time.monotonic() + 2)
            closure = owner.close() if after_cutoff else close.result(timeout=7)
            token = (result.run_token_sha256,)
            if flush_fails:
                assert closure.outcome == "failed-unsettled"
                assert closure.unsettled_run_token_sha256 == token
            else:
                assert closure.outcome == "closed"
                assert closure.settled_run_token_sha256 == token
                assert not owner.close().settled_run_token_sha256
        assert work.result() is result


@pytest.mark.skipif(os.name != "nt", reason="Windows launch custody")
@pytest.mark.parametrize("with_receipt", [False, True])
def test_failed_launch_retains_original_owner_without_retry(monkeypatch, with_receipt):
    import gc
    import weakref

    runner = _load_runner()
    helper = runner._WINDOWS_JOB
    owner = runner.ProcessRunnerV1()
    request = _request(runner, (sys.executable, "-c", "pass"))
    owners = []
    retries = []

    class Pending:
        def settle(self, *_args, **_kwargs):
            retries.append(True)
            raise AssertionError("uncertain cleanup must not be retried")

    def launch(**_kwargs):
        pending = Pending()
        owners.append(weakref.ref(pending))
        error = helper.WindowsJobError("WJOB-RESUME", "process-resume")
        error.windows_job_pending_owner = pending
        if with_receipt:
            error.windows_job_closure = helper.WindowsJobClosureV1(
                None, False, False, False, False, ("WJOB-HANDLE-CLOSE",),
            )
        raise error

    monkeypatch.setattr(helper.WindowsJobOwnerV1, "launch", staticmethod(launch))
    try:
        result = owner.run(request)
        assert result.failure_id == "PSV1-PROCESS-RESUME"
        assert not result.resources_closed
        gc.collect()
        assert len(owners) == 1 and owners[0]() is not None
        closed = owner.close()
        assert closed.outcome == "failed-unsettled"
        assert len(closed.unsettled_run_token_sha256) == 1
        assert not retries
    finally:
        request.capture_sink_binding.close()


@pytest.mark.parametrize("mode", ("requested", "legacy", "default"))
def test_public_result_exposes_optional_job_measurement_without_changing_wire_schema(monkeypatch, mode):
    runner = _load_runner()
    job_type = runner._WINDOWS_JOB.WindowsJobProcessV1
    if mode == "legacy":
        monkeypatch.delattr(job_type, "enable_final_measurement", raising=False)
    # The Job owns this harmless parent and its child; no real workload is touched.
    child = "x=bytearray(2*1024**2); x[0]=1; sum(range(300000))"
    parent = (
        "import subprocess,sys;"
        f"subprocess.run([sys.executable,'-c',{child!r}],check=True);"
        "print('job-measurement')"
    )
    request = _request(runner, (sys.executable, "-c", parent))
    request = runner.dataclasses.replace(request, collect_windows_job_measurement=(mode != "default"))
    owner = runner.ProcessRunnerV1()
    try:
        result = owner.run(request)
        assert result.outcome == "success" and result.target_exit_code == 0
        assert result.tree.tree_empty and result.tree.direct_reaped and result.resources_closed
        assert request.capture_sink_binding.bytes_for("stdout").strip() == b"job-measurement"
        measurement = result.windows_job_measurement
        if mode == "requested":
            assert isinstance(measurement, runner.WindowsJobMeasurementV1)
            assert measurement.user_time_100ns >= 0 and measurement.kernel_time_100ns >= 0
            assert measurement.user_time_100ns + measurement.kernel_time_100ns > 0
            assert measurement.peak_job_memory_bytes >= 2 * 1024**2
        else:
            assert measurement is None
        assert set(runner.safe_serialize_result(result)) == runner._SAFE_KEYS
        assert "windowsJobMeasurement" not in runner.safe_serialize_result(result)
    finally:
        request.capture_sink_binding.close()
        assert owner.close().outcome == "closed"
@pytest.mark.parametrize("phase", ["lost-return", "accepted-then-interrupted", "withdrawn"])
def test_interrupted_fd_handoff_has_exactly_one_cleanup_owner(monkeypatch, phase):
    runner = _load_runner()
    job = runner._WINDOWS_JOB
    owner = runner.ProcessRunnerV1()
    request = _request(runner, (sys.executable, "-c", "pass"))
    closed = []
    original_transfer = runner.RunLifecycleV1.transfer_resource
    original_close = os.close

    def launch(*, custody, **_kwargs):
        acquired = job.WindowsJobProcessV1(None)
        # Synthetic descriptors never reach native I/O.
        for name, fd in (("stdin", 50101), ("stdout", 50102), ("stderr", 50103)):
            acquired._fds[name].fd = fd
        take = acquired.take_stdout_fd

        def lose_return(*args, **kwargs):
            take(*args, **kwargs)
            raise KeyboardInterrupt("lost-return")

        if phase == "lost-return":
            acquired.take_stdout_fd = lose_return
        custody.owner = acquired
        return acquired

    def interrupt_after_accept(self, name, action, *, state):
        original_transfer(self, name, action, state=state)
        if name.endswith(":stdout_parent"):
            if phase == "accepted-then-interrupted":
                raise KeyboardInterrupt(phase)
            if phase == "withdrawn":
                self.close_resource(name, time.monotonic() + 1)

    def close(fd):
        if fd in (50101, 50102, 50103):
            closed.append(fd)
        else:
            original_close(fd)

    monkeypatch.setattr(runner.RunLifecycleV1, "transfer_resource", interrupt_after_accept)
    monkeypatch.setattr(job.WindowsJobOwnerV1, "launch", staticmethod(launch))
    monkeypatch.setattr(os, "close", close)
    try:
        if phase == "withdrawn":
            result = owner.run(request)
            assert result.failure_id == "PSV1-DESCRIPTOR-OWNERSHIP"
        else:
            with pytest.raises(KeyboardInterrupt, match=phase):
                owner.run(request)
    finally:
        receipt = owner.close()
        request.capture_sink_binding.close()
    assert sorted(closed) == [50101, 50102, 50103]
    assert receipt.outcome == "closed"


@pytest.mark.parametrize("after_return", [False, True])
@pytest.mark.parametrize("lost_close", [False, True])
def test_interrupted_job_handoff_settles_transferred_owner_once(monkeypatch, lost_close, after_return):
    import gc
    import weakref

    runner = _load_runner()
    job = runner._WINDOWS_JOB
    owner = runner.ProcessRunnerV1()
    request = _request(runner, (sys.executable, "-c", "pass"))
    transfers, settlements = [], []

    class Acquired(job.WindowsJobProcessV1):
        def settle(self, deadline, *, terminate=False):
            settlements.append(terminate)
            if lost_close:
                raise OSError("lost settlement acknowledgment")
            return super().settle(deadline, terminate=terminate)

    def launch(*, custody=None, **_kwargs):
        acquired = Acquired(None)  # No real handles or child process.
        transfers.append(weakref.ref(acquired))
        if custody is not None:
            custody.owner = acquired
        if not after_return:
            raise KeyboardInterrupt("after transfer, before return")
        return acquired

    register = runner.RunLifecycleV1.register_resource

    def interrupt_registration(self, name, *args, **kwargs):
        if name.startswith(("windows-probe-handle:", "windows-handle:")):
            raise KeyboardInterrupt("after transfer, before registration")
        return register(self, name, *args, **kwargs)

    monkeypatch.setattr(runner.RunLifecycleV1, "register_resource", interrupt_registration)
    monkeypatch.setattr(job.WindowsJobOwnerV1, "launch", staticmethod(launch))
    try:
        with pytest.raises(KeyboardInterrupt, match="after transfer"):
            owner.run(request)
    finally:
        closed = owner.close()
        request.capture_sink_binding.close()
    assert settlements == [True]
    assert closed.outcome == ("failed-unsettled" if lost_close else "closed")
    if lost_close:
        gc.collect()
        assert len(closed.unsettled_run_token_sha256) == 1
        assert transfers[0]() is not None


def test_task_create_refusal_retains_job_when_close_receipt_is_lost(monkeypatch):
    """A successful argv probe must not stand in for the task's launch."""
    import gc
    import weakref

    runner = _load_runner()
    api = runner._WindowsKernelV1()
    owner = runner.ProcessRunnerV1(windows_api=api)
    request = _request(runner, (sys.executable, "-I", "-B", "-c", "pass"))
    job = runner._WINDOWS_JOB.WindowsJobProcessV1
    create, close = api.k32.CreateProcessW, job.close
    pending = []
    task_refusals = 0

    def refuse_task(*args):
        nonlocal task_refusals
        if args[1].value == subprocess.list2cmdline(request.argv):
            task_refusals += 1
            return 0
        return create(*args)  # Real parser probe.

    def lose_receipt(process):
        receipt = close(process)
        pending.append((weakref.ref(process), receipt.complete))
        raise OSError("lost close acknowledgement")

    monkeypatch.setattr(api.k32, "CreateProcessW", refuse_task)
    monkeypatch.setattr(job, "close", lose_receipt)
    try:
        result = owner.run(request)
    finally:
        closed = owner.close()
    assert task_refusals == 1
    assert result.failure_id == "PSV1-PROCESS-CREATE"
    assert result.target_exit_code is None
    assert result.cleanup_uncertain and not result.resources_closed
    assert closed.unsettled_run_token_sha256 == (result.run_token_sha256,)
    gc.collect()
    assert len(pending) == 1 and pending[0][1] and pending[0][0]() is not None

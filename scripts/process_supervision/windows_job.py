"""Creation-time Windows Job ownership for one direct process and its descendants.

This module owns native process and Job handles. A caller owns each binary file
descriptor only after ``take_*_fd`` transfers it. No PID-based operation exists.
"""

from __future__ import annotations

import ctypes
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass
from functools import cmp_to_key
import math
import os
import subprocess
import threading
import time
from typing import Callable, Literal, Mapping, Sequence


WINDOWS_JOB_MODULE_CONTRACT_V1 = "orchestrarium.windows-job.module.v1"

_SETTLEMENT_GRACE_SECONDS = 5.0


class WindowsJobError(RuntimeError):
    def __init__(self, failure_id: str, stage: str) -> None:
        super().__init__(f"{failure_id}:{stage}")
        self.failure_id = failure_id
        self.stage = stage


class WindowsInheritanceCoordinatorV1:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self._poisoned = False

    @property
    def poisoned(self) -> bool:
        return self._poisoned

    def poison(self) -> None:
        self._poisoned = True


SIZE_T = ctypes.c_size_t
ULONG_PTR = wintypes.WPARAM


class SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("nLength", wintypes.DWORD),
        ("lpSecurityDescriptor", ctypes.c_void_p),
        ("bInheritHandle", wintypes.BOOL),
    ]


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD), ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(ctypes.c_ubyte)),
        ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD),
    ]


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", SIZE_T),
        ("MaximumWorkingSetSize", SIZE_T),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ULONG_PTR),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
    )]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", IO_COUNTERS), ("ProcessMemoryLimit", SIZE_T),
        ("JobMemoryLimit", SIZE_T), ("PeakProcessMemoryUsed", SIZE_T),
        ("PeakJobMemoryUsed", SIZE_T),
    ]


class JOBOBJECT_BASIC_ACCOUNTING_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_longlong),
        ("TotalKernelTime", ctypes.c_longlong),
        ("ThisPeriodTotalUserTime", ctypes.c_longlong),
        ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD),
    ]


def validate_job_memory_limit(value: int | None) -> None:
    """A caller-chosen committed-memory budget, representable by native SIZE_T."""
    if value is not None and (
        type(value) is not int or not 0 < value < 1 << (8 * ctypes.sizeof(SIZE_T))
    ):
        raise WindowsJobError("WJOB-REQUEST", "launch")


def _set_job_limits(api: "WindowsKernelV1", job: int, memory_bytes: int | None) -> None:
    validate_job_memory_limit(memory_bytes)
    limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    limits.BasicLimitInformation.LimitFlags = api.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if memory_bytes is not None:
        limits.BasicLimitInformation.LimitFlags |= api.JOB_OBJECT_LIMIT_JOB_MEMORY
        limits.JobMemoryLimit = memory_bytes
    if not api.k32.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        raise WindowsJobError("WJOB-JOB-LIMIT", "handle-preparation")
    if memory_bytes is not None:
        # Query our retained outer Job, not a worker's immediate Job. Windows
        # venv redirectors create an inner Job with independent local flags;
        # ancestor memory and no-breakaway limits still govern the whole tree.
        observed = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        returned = wintypes.DWORD()
        if not api.k32.QueryInformationJobObject(
            job, 9, ctypes.byref(observed), ctypes.sizeof(observed), ctypes.byref(returned),
        ) or (returned.value != ctypes.sizeof(observed)
              or observed.BasicLimitInformation.LimitFlags != limits.BasicLimitInformation.LimitFlags
              or observed.JobMemoryLimit != memory_bytes):
            raise WindowsJobError("WJOB-JOB-BOUNDARY", "handle-preparation")


class WindowsKernelV1:
    WAIT_OBJECT_0 = 0
    WAIT_TIMEOUT = 258
    INFINITE = 0xFFFFFFFF
    HANDLE_FLAG_INHERIT = 1
    STARTF_USESTDHANDLES = 0x100
    STARTF_USESHOWWINDOW = 0x1
    SW_HIDE = 0
    CREATE_SUSPENDED = 0x4
    CREATE_UNICODE_ENVIRONMENT = 0x400
    EXTENDED_STARTUPINFO_PRESENT = 0x80000
    CREATE_NO_WINDOW = 0x08000000
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
    JOB_OBJECT_LIMIT_JOB_MEMORY = 0x0200
    JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x0800
    JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK = 0x1000
    PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002
    PROC_THREAD_ATTRIBUTE_JOB_LIST = 0x0002000D
    STILL_ACTIVE = 259
    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    FILE_READ_ATTRIBUTES = 0x00000080
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x00000080
    FILE_ATTRIBUTE_DIRECTORY = 0x00000010
    FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400
    FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
    FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    def __init__(self) -> None:
        if os.name != "nt":
            raise WindowsJobError("WJOB-UNAVAILABLE", "acquire")
        self.k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._bind()

    def _bind(self) -> None:
        k = self.k32
        k.CreatePipe.argtypes = [ctypes.POINTER(wintypes.HANDLE), ctypes.POINTER(wintypes.HANDLE), ctypes.POINTER(SECURITY_ATTRIBUTES), wintypes.DWORD]
        k.CreatePipe.restype = wintypes.BOOL
        k.SetHandleInformation.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD]
        k.SetHandleInformation.restype = wintypes.BOOL
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle.restype = wintypes.BOOL
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k.SetInformationJobObject.restype = wintypes.BOOL
        k.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        k.QueryInformationJobObject.restype = wintypes.BOOL
        k.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(SIZE_T)]
        k.InitializeProcThreadAttributeList.restype = wintypes.BOOL
        k.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, wintypes.DWORD, SIZE_T, ctypes.c_void_p, SIZE_T, ctypes.c_void_p, ctypes.c_void_p]
        k.UpdateProcThreadAttribute.restype = wintypes.BOOL
        k.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
        k.DeleteProcThreadAttributeList.restype = None
        k.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(STARTUPINFOW), ctypes.POINTER(PROCESS_INFORMATION)]
        k.CreateProcessW.restype = wintypes.BOOL
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k.CreateFileW.restype = wintypes.HANDLE
        k.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
        k.IsProcessInJob.restype = wintypes.BOOL
        k.GetCurrentProcess.argtypes = []
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.ResumeThread.argtypes = [wintypes.HANDLE]
        k.ResumeThread.restype = wintypes.DWORD
        k.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k.TerminateJobObject.restype = wintypes.BOOL
        k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k.WaitForSingleObject.restype = wintypes.DWORD
        k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k.GetExitCodeProcess.restype = wintypes.BOOL
        k.CompareStringOrdinal.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.LPCWSTR, ctypes.c_int, wintypes.BOOL]
        k.CompareStringOrdinal.restype = ctypes.c_int

    def serialize_environment(
        self, items: Sequence[tuple[str, str]]
    ) -> tuple[str, bool]:
        """Preserve native strings and stable ordinal order, without caller policy."""
        def compare(left: tuple[str, str], right: tuple[str, str]) -> int:
            try:
                left_units = len(left[0].encode("utf-16-le", "surrogatepass")) // 2
                right_units = len(right[0].encode("utf-16-le", "surrogatepass")) // 2
                result = self.k32.CompareStringOrdinal(
                    left[0], left_units, right[0], right_units, True
                )
            except Exception:
                # Preserve the private context, without exposing native input text.
                raise WindowsJobError("WJOB-REQUEST", "environment-serialization") from None
            if result not in (1, 2, 3):
                raise WindowsJobError("WJOB-REQUEST", "environment-serialization")
            return result - 2

        ordered = sorted(items, key=cmp_to_key(compare))
        duplicates = any(
            compare(ordered[index - 1], ordered[index]) == 0
            for index in range(1, len(ordered))
        )
        return "\0".join(f"{name}={value}" for name, value in ordered) + "\0\0", duplicates

    def close(self, handle: int | None) -> bool:
        return not handle or bool(self.k32.CloseHandle(handle))


@dataclass(frozen=True)
class WindowsJobClosureV1:
    direct_exit_code: int | None
    direct_reaped: bool
    active_zero: bool
    job_terminated: bool
    handles_closed: bool
    issues: tuple[str, ...]
    stop_termination_failed: bool = False
    primary_thread_closed: bool = False
    job_handle_closed: bool = False
    # Final whole-Job user/kernel CPU time (100 ns) and peak committed bytes.
    final_measurement: tuple[int, int, int] | None = None

    @property
    def complete(self) -> bool:
        return self.direct_reaped and self.active_zero and self.handles_closed and not self.issues


class _JobPipeFd:
    """One close authority. Register a receiver before committing the handoff."""

    def __init__(self) -> None:
        self.fd: int | None = None
        self._lock = threading.Lock()
        self._owner = "job"
        self._active = False
        self._deferred = False
        self._attempted = False

    def take(self, register) -> int | None:
        with self._lock:
            if self.fd is None or self._owner != "job" or self._attempted:
                return None
            self._owner = "offered"
        if register is not None:
            register(self)
        with self._lock:
            if self._owner != "offered" or self._attempted:
                raise WindowsJobError("WJOB-FD-TRANSFER", "handle-preparation")
            self._owner = "receiver"
            return self.fd

    @property
    def released_by_job(self) -> bool:
        return self.fd is None or self._owner == "receiver"

    @contextmanager
    def borrow(self):
        # A cancelled asyncio task does not stop a thread already doing I/O.
        with self._lock:
            if (self._owner != "receiver" or self.fd is None
                    or self._active or self._deferred or self._attempted):
                raise OSError("pipe unavailable")
            self._active = True
        try:
            yield self.fd
        finally:
            with self._lock:
                self._active = False
                if self._deferred:
                    self._close_once()

    def close(self, *, by_job: bool = False) -> None:
        with self._lock:
            if by_job and self._owner == "receiver":
                return
            if not by_job and self._owner != "receiver":
                # A cancelled receiver can withdraw while registration is running.
                if self._owner == "offered":
                    self._owner = "withdrawn"
                return
            if self._active:
                self._deferred = True
                raise OSError("pipe still in use")
            self._close_once()

    def _close_once(self) -> None:
        if self.fd is None:
            return
        if self._attempted:
            raise OSError("pipe close unconfirmed")
        self._attempted = True
        os.close(self.fd)
        self.fd = None


class WindowsJobProcessV1:
    def __init__(self, api: WindowsKernelV1) -> None:
        self._api = api
        self._handles: dict[str, int | None] = {
            name: None for name in (
                "stdin_child", "stdin_parent", "stdout_child", "stdout_parent",
                "stderr_child", "stderr_parent", "job", "process", "thread",
            )
        }
        self._fds = {name: _JobPipeFd() for name in ("stdin", "stdout", "stderr")}
        self._attribute_buffer: ctypes.Array | None = None
        self._attribute_initialized = False
        self._pid = 0
        self._exit_code: int | None = None
        self._job_terminated = False
        self._issues: list[str] = []
        self._closure: WindowsJobClosureV1 | None = None
        self._record_grace = False
        self.grace_observation: tuple[float, int] | None = None
        self._record_final_measurement = False
        self._final_cpu_time: tuple[int, int] | None = None
        self._suspended_creation_confirmed = False
        self._unconfirmed_handle_closes: set[str] = set()

    @property
    def pid(self) -> int:
        return self._pid

    def _adopt_created_process(self, info: PROCESS_INFORMATION) -> None:
        self._handles["process"] = info.hProcess
        self._handles["thread"] = info.hThread
        self._pid = info.dwProcessId

    def handle_closed(self, name: str) -> bool:
        return self._handles[name] is None and name not in self._unconfirmed_handle_closes

    def _close_handle(self, name: str) -> bool:
        handle = self._handles[name]
        if handle is None or name in self._unconfirmed_handle_closes:
            return self.handle_closed(name)
        # Withdraw the handle before crossing the native boundary. An interrupted
        # call is not confirmation, and its numeric value must never be retried.
        self._unconfirmed_handle_closes.add(name)
        self._handles[name] = None
        try:
            closed = self._api.close(handle)
        except BaseException:
            self._issues.append("WJOB-HANDLE-CLOSE")
            raise
        if closed:
            self._unconfirmed_handle_closes.discard(name)
        else:
            self._issues.append("WJOB-HANDLE-CLOSE")
        return self.handle_closed(name)

    def _close_fd(self, name: str) -> None:
        slot = self._fds[name]
        # Once conversion recorded an fd, it owns the native handle even
        # if interruption preempted the next assignment in launch().
        if slot.fd is not None:
            self._handles[f"{name}_parent"] = None
        try:
            slot.close(by_job=True)
        except OSError:
            self._issues.append("WJOB-FD-CLOSE")
        except BaseException:
            self._issues.append("WJOB-FD-CLOSE")
            raise

    def take_stdin_fd(self, *, register=None) -> int | None:
        return self._fds["stdin"].take(register)

    def take_stdout_fd(self, *, register=None) -> int | None:
        return self._fds["stdout"].take(register)

    def take_stderr_fd(self, *, register=None) -> int | None:
        return self._fds["stderr"].take(register)

    def _active_processes(self) -> int:
        job = self._handles["job"]
        if job is None:
            raise WindowsJobError("WJOB-JOB-CLOSED", "settlement")
        accounting = JOBOBJECT_BASIC_ACCOUNTING_INFORMATION()
        returned = wintypes.DWORD()
        if not self._api.k32.QueryInformationJobObject(
            job, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), ctypes.byref(returned)
        ):
            raise WindowsJobError("WJOB-JOB-QUERY", "settlement")
        if self._record_final_measurement:
            # Use the existing final empty-Job observation, not a separate
            # process sample or an earlier potentially incomplete counter.
            self._final_cpu_time = None
            if (
                accounting.ActiveProcesses == 0
                and returned.value == ctypes.sizeof(accounting)
                and accounting.TotalUserTime >= 0
                and accounting.TotalKernelTime >= 0
            ):
                self._final_cpu_time = (int(accounting.TotalUserTime), int(accounting.TotalKernelTime))
        return int(accounting.ActiveProcesses)

    def poll(self) -> int | None:
        if self._exit_code is not None:
            return self._exit_code
        handle = self._handles["process"]
        if handle is None:
            return self._exit_code
        result = self._api.k32.WaitForSingleObject(handle, 0)
        if result == self._api.WAIT_TIMEOUT:
            return None
        if result != self._api.WAIT_OBJECT_0:
            raise WindowsJobError("WJOB-DIRECT-WAIT", "execution")
        code = wintypes.DWORD()
        if not self._api.k32.GetExitCodeProcess(handle, ctypes.byref(code)):
            raise WindowsJobError("WJOB-DIRECT-EXIT", "execution")
        self._exit_code = ctypes.c_int32(code.value).value
        return self._exit_code

    def wait(self, deadline: float | None) -> int | None:
        if deadline is not None and not math.isfinite(deadline):
            raise WindowsJobError("WJOB-DEADLINE", "execution")
        if self._handles["process"] is None:
            return self._exit_code
        while True:
            code = self.poll()
            if code is not None:
                return code
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0:
                return None
            handle = self._handles["process"]
            assert handle is not None
            # An open-ended interactive wait still returns to Python to handle
            # cancellation. A slice is not a deadline for the owned process.
            wait_ms = 250 if remaining is None else max(1, min(0xFFFFFFFE, int(remaining * 1000)))
            result = self._api.k32.WaitForSingleObject(handle, wait_ms)
            if result not in (self._api.WAIT_OBJECT_0, self._api.WAIT_TIMEOUT):
                raise WindowsJobError("WJOB-DIRECT-WAIT", "execution")

    def terminate_job(self) -> bool:
        job = self._handles["job"]
        if job is None:
            return False
        terminated = bool(self._api.k32.TerminateJobObject(job, 1))
        self._job_terminated = self._job_terminated or terminated
        if not terminated:
            self._issues.append("WJOB-JOB-TERMINATE")
        return terminated

    def enable_grace_observation(self) -> None:
        """Opt into a private snapshot without changing the settle contract."""
        self._record_grace = True

    def enable_final_measurement(self) -> None:
        """Request optional final accounting for this very Job, not a new owner."""
        self._record_final_measurement = True
        self._final_cpu_time = None

    def _read_final_measurement(self, deadline: float) -> tuple[int, int, int] | None:
        job = self._handles["job"]
        if (
            self._final_cpu_time is None or job is None
            or self._pid == 0 or self._exit_code is None or time.monotonic() >= deadline
        ):
            return None
        limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        returned = wintypes.DWORD()
        if not self._api.k32.QueryInformationJobObject(
            job, 9, ctypes.byref(limits), ctypes.sizeof(limits), ctypes.byref(returned),
        ) or returned.value != ctypes.sizeof(limits) or time.monotonic() >= deadline:
            return None
        return (*self._final_cpu_time, int(limits.PeakJobMemoryUsed))

    def settle(
        self,
        deadline: float,
        *,
        terminate: bool = False,
        stop_requested: Callable[[], bool] | None = None,
    ) -> WindowsJobClosureV1:
        if self._closure is not None:
            return self._closure
        if not math.isfinite(deadline):
            raise WindowsJobError("WJOB-DEADLINE", "settlement")
        if terminate:
            self.terminate_job()
        active_zero = self._handles["job"] is None and self._pid == 0
        stop_termination_failed = False
        interrupted_close: BaseException | None = None

        def close_distinct(close: Callable[[str], object], name: str) -> None:
            nonlocal interrupted_close
            try:
                close(name)
            except BaseException as exc:
                # Never retry an uncertain close. Finish the other owned
                # slots, including the last Job handle.
                if interrupted_close is None:
                    interrupted_close = exc

        try:
            while self._handles["job"] is not None:
                if self._active_processes() == 0:
                    active_zero = True
                    break
                now = time.monotonic()
                if not self._job_terminated:
                    stop = stop_requested is not None and stop_requested()
                    if stop:
                        stop_requested = None
                        if not self.terminate_job():
                            stop_termination_failed = True
                            close_distinct(self._close_handle, "job")
                            break
                    elif now >= deadline - 0.25:
                        # The earlier sample may predate the guard or a slow
                        # stop callback. Recheck the same Job before forcing it.
                        active = self._active_processes()
                        if active == 0:
                            active_zero = True
                            break
                        # Retain the first confirmed count, not an inferred PID.
                        # Never call an observer before termination.
                        if self._record_grace and self.grace_observation is None:
                            self.grace_observation = (time.monotonic(), active)
                        self.terminate_job()
                if now >= deadline:
                    self._issues.append("WJOB-JOB-NONEMPTY")
                    break
                time.sleep(min(0.01, max(0.0, deadline - now)))
        except WindowsJobError as exc:
            self._issues.append(exc.failure_id)
            self.terminate_job()
        def observe_direct_exit() -> None:
            try:
                self.wait(deadline)
            except WindowsJobError as exc:
                self._issues.append(exc.failure_id)

        observe_direct_exit()
        for name in self._fds:
            close_distinct(self._close_fd, name)
        close_distinct(self._close_handle, "thread")
        observe_after_release = (
            terminate and self._suspended_creation_confirmed and self._exit_code is None
            and self._handles["job"] is not None and self._handles["process"] is not None
        )
        if not observe_after_release:
            close_distinct(self._close_handle, "process")
        for name in ("stdin_child", "stdin_parent", "stdout_child", "stdout_parent", "stderr_child", "stderr_parent"):
            close_distinct(self._close_handle, name)
        if self._attribute_initialized and self._attribute_buffer is not None:
            try:
                self._api.k32.DeleteProcThreadAttributeList(
                    ctypes.cast(self._attribute_buffer, ctypes.c_void_p)
                )
            except BaseException:
                self._issues.append("WJOB-ATTRIBUTE-CLOSE")
            self._attribute_initialized = False
        measurement = None
        if self._record_final_measurement and active_zero and interrupted_close is None:
            try:
                measurement = self._read_final_measurement(deadline)
            except Exception:
                # Accounting is optional. No telemetry error changes settlement.
                pass
            except BaseException as exc:
                # Preserve a real interruption, but still close the owned Job.
                interrupted_close = exc
        close_distinct(self._close_handle, "job")
        if observe_after_release:
            # Last-close termination can become observable only after release.
            # Keep the original direct handle and the original settlement deadline.
            if self.handle_closed("job"):
                try:
                    observe_direct_exit()
                except BaseException as exc:
                    if interrupted_close is None:
                        interrupted_close = exc
            close_distinct(self._close_handle, "process")
        self._closure = WindowsJobClosureV1(
            self._exit_code, self._exit_code is not None or self._pid == 0, active_zero,
            self._job_terminated,
            all(self.handle_closed(name) for name in self._handles) and all(
                slot.released_by_job for slot in self._fds.values()
            ),
            tuple(self._issues), stop_termination_failed=stop_termination_failed,
            primary_thread_closed=self.handle_closed("thread"),
            job_handle_closed=self.handle_closed("job"),
            final_measurement=measurement,
        )
        if interrupted_close is not None:
            raise interrupted_close
        return self._closure

    def finish(self) -> WindowsJobClosureV1:
        """Wait for the direct result, then settle any remaining owned children."""
        self.wait(None)
        return self.settle(time.monotonic() + _SETTLEMENT_GRACE_SECONDS)

    def close(self) -> WindowsJobClosureV1:
        return self.settle(time.monotonic() + _SETTLEMENT_GRACE_SECONDS, terminate=True)


@dataclass
class WindowsJobLaunchCustodyV1:
    """A fresh caller-owned slot; the marked caller settles the exact owner."""

    owner: WindowsJobProcessV1 | None = None


class WindowsJobOwnerV1:
    # A cached compatible owner without this capability must not launch a probe visibly.
    supports_no_console_v1 = True

    @classmethod
    def launch(
        cls,
        *,
        executable: str,
        argv: Sequence[str],
        cwd: str | None,
        environment: Mapping[str, str] | None,
        stdin: Literal["pipe", "null", "inherit"] = "pipe",
        stdout: Literal["pipe", "null", "inherit"] = "pipe",
        stderr: Literal["pipe", "null", "inherit"] = "pipe",
        presentation: Literal["default", "hidden"] = "default",
        create_gate: Callable[[Callable[[], bool]], bool] | None = None,
        before_resume: Callable[[], None] | None = None,
        custody: WindowsJobLaunchCustodyV1 | None = None,
        coordinator: WindowsInheritanceCoordinatorV1 | None = None,
        api: WindowsKernelV1 | None = None,
        job_memory_limit_bytes: int | None = None,
        no_console: bool = False,
    ) -> WindowsJobProcessV1:
        if os.name != "nt":
            raise WindowsJobError("WJOB-UNAVAILABLE", "launch")
        import msvcrt
        if not os.path.isabs(executable) or not argv or argv[0] != executable:
            raise WindowsJobError("WJOB-REQUEST", "launch")
        if presentation not in ("default", "hidden"):
            raise WindowsJobError("WJOB-REQUEST", "launch")
        modes = (stdin, stdout, stderr)
        inherit_stdio = modes == ("inherit", "inherit", "inherit")
        if not inherit_stdio and any(mode not in ("pipe", "null") for mode in modes):
            raise WindowsJobError("WJOB-REQUEST", "launch")
        if custody is not None and custody.owner is not None:
            raise WindowsJobError("WJOB-REQUEST", "launch")
        validate_job_memory_limit(job_memory_limit_bytes)
        if coordinator is None:
            coordinator = WindowsInheritanceCoordinatorV1()
        if coordinator.poisoned:
            raise WindowsJobError("WJOB-INHERITANCE-POISONED", "launch")
        process = WindowsJobProcessV1(api if api is not None else WindowsKernelV1())
        k = process._api.k32
        h = process._handles
        sa = SECURITY_ATTRIBUTES(ctypes.sizeof(SECURITY_ATTRIBUTES), None, False)
        attr_pointer: ctypes.c_void_p | None = None
        pending_creation: PROCESS_INFORMATION | None = None
        restore_error: BaseException | None = None
        try:
            for name, mode in (("stdin", stdin), ("stdout", stdout), ("stderr", stderr)):
                if mode == "inherit":
                    continue
                if mode == "null":
                    access = process._api.GENERIC_READ if name == "stdin" else process._api.GENERIC_WRITE
                    child = k.CreateFileW(
                        "NUL", access,
                        process._api.FILE_SHARE_READ | process._api.FILE_SHARE_WRITE,
                        None, process._api.OPEN_EXISTING, process._api.FILE_ATTRIBUTE_NORMAL, None,
                    )
                    if not child or child == process._api.INVALID_HANDLE_VALUE:
                        raise WindowsJobError("WJOB-STDIO", "handle-preparation")
                    h[f"{name}_child"] = int(child)
                    continue
                read = wintypes.HANDLE()
                write = wintypes.HANDLE()
                if not k.CreatePipe(ctypes.byref(read), ctypes.byref(write), ctypes.byref(sa), 0):
                    raise WindowsJobError("WJOB-STDIO", "handle-preparation")
                if name == "stdin":
                    h["stdin_child"], h["stdin_parent"] = read.value, write.value
                else:
                    h[f"{name}_parent"], h[f"{name}_child"] = read.value, write.value
            job = k.CreateJobObjectW(None, None)
            if not job:
                raise WindowsJobError("WJOB-JOB-CREATE", "handle-preparation")
            h["job"] = int(job)
            _set_job_limits(process._api, job, job_memory_limit_bytes)
            size = SIZE_T()
            attribute_count = 1 if inherit_stdio else 2
            k.InitializeProcThreadAttributeList(None, attribute_count, 0, ctypes.byref(size))
            if not size.value:
                raise WindowsJobError("WJOB-ATTRIBUTE", "handle-preparation")
            process._attribute_buffer = ctypes.create_string_buffer(size.value)
            attr_pointer = ctypes.cast(process._attribute_buffer, ctypes.c_void_p)
            if not k.InitializeProcThreadAttributeList(attr_pointer, attribute_count, 0, ctypes.byref(size)):
                raise WindowsJobError("WJOB-ATTRIBUTE", "handle-preparation")
            process._attribute_initialized = True
            job_value = wintypes.HANDLE(job)
            if not k.UpdateProcThreadAttribute(
                attr_pointer, 0, process._api.PROC_THREAD_ATTRIBUTE_JOB_LIST,
                ctypes.byref(job_value), ctypes.sizeof(job_value), None, None,
            ):
                raise WindowsJobError("WJOB-ATTRIBUTE", "handle-preparation")
            startup = STARTUPINFOEXW()
            startup.StartupInfo.cb = ctypes.sizeof(startup)
            if not inherit_stdio:
                child_handles = (wintypes.HANDLE * 3)(
                    h["stdin_child"], h["stdout_child"], h["stderr_child"]
                )
                if not k.UpdateProcThreadAttribute(
                    attr_pointer, 0, process._api.PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                    child_handles, ctypes.sizeof(child_handles), None, None,
                ):
                    raise WindowsJobError("WJOB-ATTRIBUTE", "handle-preparation")
                startup.StartupInfo.dwFlags = process._api.STARTF_USESTDHANDLES
                startup.StartupInfo.hStdInput = h["stdin_child"]
                startup.StartupInfo.hStdOutput = h["stdout_child"]
                startup.StartupInfo.hStdError = h["stderr_child"]
            if presentation == "hidden":
                startup.StartupInfo.dwFlags |= process._api.STARTF_USESHOWWINDOW
                startup.StartupInfo.wShowWindow = process._api.SW_HIDE
            startup.lpAttributeList = attr_pointer
            command = ctypes.create_unicode_buffer(subprocess.list2cmdline(tuple(argv)))
            env_block = None
            if environment is not None:
                block_text, _duplicates = process._api.serialize_environment(
                    tuple(environment.items())
                )
                env_block = ctypes.create_unicode_buffer(block_text)
            child_names = () if inherit_stdio else ("stdin_child", "stdout_child", "stderr_child")
            with coordinator.lock:
                if coordinator.poisoned:
                    raise WindowsJobError("WJOB-INHERITANCE-POISONED", "handle-preparation")
                enabled: list[str] = []
                launch_failed = False
                try:
                    for name in child_names:
                        # A native call may take effect before Python sees its return.
                        enabled.append(name)
                        if not k.SetHandleInformation(
                            h[name], process._api.HANDLE_FLAG_INHERIT,
                            process._api.HANDLE_FLAG_INHERIT,
                        ):
                            enabled.pop()  # A confirmed FALSE did not enable this handle.
                            raise WindowsJobError("WJOB-INHERITANCE", "handle-preparation")
                    created_once = False

                    def create_once() -> bool:
                        nonlocal created_once, pending_creation
                        if created_once:
                            raise WindowsJobError("WJOB-CREATE-REENTRY", "process-create")
                        created_once = True
                        pending_creation = PROCESS_INFORMATION()
                        created = bool(k.CreateProcessW(
                            executable, command, None, None, not inherit_stdio,
                            process._api.CREATE_SUSPENDED
                            | process._api.CREATE_UNICODE_ENVIRONMENT
                            | process._api.EXTENDED_STARTUPINFO_PRESENT
                            | (process._api.CREATE_NO_WINDOW if no_console else 0),
                            env_block, cwd, ctypes.byref(startup.StartupInfo), ctypes.byref(pending_creation),
                        ))
                        if created:
                            process._suspended_creation_confirmed = True
                            process._adopt_created_process(pending_creation)
                        pending_creation = None
                        return created

                    created = create_once() if create_gate is None else create_gate(create_once)
                    if not created_once or not created:
                        raise WindowsJobError("WJOB-PROCESS-CREATE", "process-create")
                except BaseException:
                    launch_failed = True
                    raise
                finally:
                    restored = True
                    for name in enabled:
                        try:
                            if not k.SetHandleInformation(h[name], process._api.HANDLE_FLAG_INHERIT, 0):
                                restored = False
                        except BaseException as interrupted:
                            if restore_error is None:
                                restore_error = interrupted
                    if not restored or restore_error is not None:
                        coordinator.poison()
                        process._issues.append("WJOB-INHERITANCE-POISONED")
                        if not launch_failed:
                            if restore_error is not None:
                                raise restore_error
                            raise WindowsJobError("WJOB-INHERITANCE-POISONED", "handle-preparation")
            for name in child_names:
                process._close_handle(name)
            in_job = wintypes.BOOL()
            if not k.IsProcessInJob(h["process"], h["job"], ctypes.byref(in_job)) or not in_job.value:
                raise WindowsJobError("WJOB-MEMBERSHIP", "tree-verification")
            # The launcher owns pipe preparation until the target can execute.
            for name, flags in (("stdin", os.O_WRONLY), ("stdout", os.O_RDONLY), ("stderr", os.O_RDONLY)):
                handle = h[f"{name}_parent"]
                if handle is None:
                    continue
                try:
                    process._fds[name].fd = msvcrt.open_osfhandle(handle, flags | os.O_BINARY)
                    h[f"{name}_parent"] = None
                except OSError as exc:
                    raise WindowsJobError("WJOB-FD-TRANSFER", "handle-preparation") from exc
            if before_resume is not None:
                before_resume()
            if custody is not None:
                # Transfer cleanup responsibility before the target can run.
                custody.owner = process
            # The native resume may take effect before Python receives its result.
            process._suspended_creation_confirmed = False
            if k.ResumeThread(h["thread"]) != 1:
                raise WindowsJobError("WJOB-RESUME", "process-resume")
            process._close_handle("thread")
            if process._issues:
                raise WindowsJobError(process._issues[0], "handle-preparation")
            return process
        except BaseException as exc:
            if custody is not None and custody.owner is process:
                # The caller already has the owner even if no result was returned.
                raise
            # Win32 can fill this output before Python observes the return or finishes
            # recording it. No returned handle is released while handoff is pending.
            if (
                pending_creation is not None
                and pending_creation.hProcess and pending_creation.hThread
                and pending_creation.dwProcessId and pending_creation.dwThreadId
            ):
                process._adopt_created_process(pending_creation)
            closure = None
            try:
                closure = process.close()
            except BaseException as cleanup:
                # Keep the original launch exception; no further close is safe
                # when the first settlement attempt did not report its outcome.
                try:
                    exc.windows_job_cleanup_error = cleanup
                    if restore_error is not None and restore_error is not exc:
                        exc.windows_job_restore_error = restore_error
                except (AttributeError, TypeError):
                    pass
            try:
                if closure is not None:
                    exc.windows_job_closure = closure
                if closure is None or not closure.complete:
                    # Transfer the original owner, never rediscover it from a PID.
                    exc.windows_job_pending_owner = process
                if closure is not None and restore_error is not None and restore_error is not exc:
                    exc.windows_job_cleanup_error = restore_error
            except (AttributeError, TypeError):
                pass
            raise


def windows_job_module_contract_v1() -> tuple[str, type[WindowsJobOwnerV1], type[WindowsJobError]]:
    return WINDOWS_JOB_MODULE_CONTRACT_V1, WindowsJobOwnerV1, WindowsJobError


__all__ = (
    "WindowsJobClosureV1", "WindowsJobError", "WindowsJobOwnerV1",
    "WindowsJobProcessV1", "WindowsJobLaunchCustodyV1",
    "WindowsInheritanceCoordinatorV1", "WindowsKernelV1",
)

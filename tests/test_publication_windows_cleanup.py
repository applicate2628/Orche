"""Windows asynchronous cleanup uses one deadline and does not wait on a cancelled inner task."""
import asyncio
import importlib.util
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
OWNER = ROOT / "scripts/universal-hooks/scripts/check-publication-safety.py"


def load_scanner():
    sys.path.insert(0, str(OWNER.parent))
    try:
        spec = importlib.util.spec_from_file_location("windows_cleanup_scanner", OWNER)
        scanner = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = scanner
        spec.loader.exec_module(scanner)
        return scanner
    finally:
        sys.path.pop(0)


async def probe(cancel_close):
    scanner = load_scanner()
    deadlines = []

    class Job:
        pid = 1

        def settle(self, deadline, *, terminate):
            assert terminate
            deadlines.append(deadline)
            return SimpleNamespace(complete=True, direct_exit_code=0)

        def poll(self):
            return 0

    class Process(scanner._WindowsOwnedAsyncProcess):
        async def close_io(self, deadline=None):
            deadlines.append(deadline)
            if cancel_close:
                raise asyncio.CancelledError
            return True

    process = Process(Job(), [], None, None, None)
    start = time.monotonic()
    result = await scanner._settle_owned_async_process(process, None, None, 0.2)
    assert deadlines[0] == deadlines[1], deadlines
    assert start < deadlines[0] <= time.monotonic() + 0.2
    assert result is (not cancel_close), result


@unittest.skipUnless(sys.platform == "win32", "Windows process adapter")
class TestPublicationWindowsCleanup(unittest.TestCase):
    def test_launch_failure_keeps_its_cause_and_reclaims_open_stream(self):
        scanner = load_scanner()

        class Stream:
            closed = False

            def read(self, _size):
                return b""

            def close(self):
                self.closed = True
                raise KeyboardInterrupt("secondary interruption")

        class Job(scanner._WINDOWS_JOB.WindowsJobProcessV1):
            def take_stderr_fd(self, *, register):
                raise OSError("fixture pipe setup failed")

            def settle(self, deadline, *, terminate):
                self.deadline = deadline
                self.terminate = terminate
                raise RuntimeError("fixture Job cleanup failed")

            def close(self):
                raise RuntimeError("fixture Job cleanup failed")

        job, stream, closed = Job(None), Stream(), []
        job._fds["stdout"].fd = 42
        with patch.object(scanner._WINDOWS_JOB, "os", SimpleNamespace(close=closed.append)), \
             patch.object(scanner, "_windows_job_argv", return_value=("fixture",)), \
             patch.object(scanner.WindowsJobOwnerV1, "launch", return_value=job), \
             patch.object(scanner.os, "fdopen", return_value=stream):
            with self.assertRaisesRegex(OSError, "fixture pipe setup failed") as caught:
                scanner._run_windows_owned_process(["fixture"], text=False, timeout=1.0, env=None)
        self.assertTrue(stream.closed)
        self.assertEqual(closed, [42])
        self.assertTrue(job.terminate)
        self.assertIsInstance(job.deadline, float)
        self.assertIn("owned Job cleanup incomplete", caught.exception.__notes__)

    def test_cleanup_failure_cannot_return_success_with_ambient_exception(self):
        scanner = load_scanner()

        class Stream:
            def __init__(self, fail):
                self.fail = fail
                self.close_called = False

            def read(self, _size):
                return b""

            def close(self):
                self.close_called = True
                if self.fail:
                    if phase == "stream":
                        raise primary
                    raise OSError("fixture output close failed")

        class Job(scanner._WINDOWS_JOB.WindowsJobProcessV1):
            def wait(self, _deadline):
                return 0

            def settle(self, deadline, *, terminate):
                attempts.append((deadline, terminate))
                if phase == "settle" and len(attempts) == 1:
                    raise primary
                return SimpleNamespace(complete=terminate)

        def close(fd):
            closed.append(fd)
            if phase == "slot" and fd == 42:
                raise primary
            if phase == "stream" and fd == 43:
                raise SystemExit("later cleanup interruption")

        for phase in ("ordinary", "settle", "stream", "slot"):
            primary = SystemExit(phase) if phase == "slot" else KeyboardInterrupt(phase)
            streams = (Stream(phase in {"ordinary", "stream"}), Stream(False))
            job, closed, attempts = Job(None), [], []
            job._fds["stdout"].fd = 42
            job._fds["stderr"].fd = 43
            try:
                raise LookupError("ambient caller exception")
            except LookupError:
                with self.subTest(phase=phase), \
                     patch.object(scanner, "_windows_job_argv", return_value=("fixture",)), \
                     patch.object(scanner._WINDOWS_JOB, "os", SimpleNamespace(close=close)), \
                     patch.object(scanner.WindowsJobOwnerV1, "launch", return_value=job), \
                     patch.object(scanner.os, "fdopen", side_effect=streams):
                    expected = (RuntimeError, "owned Job cleanup incomplete") if phase == "ordinary" else (
                        type(primary), phase
                    )
                    with self.assertRaisesRegex(*expected) as caught:
                        scanner._run_windows_owned_process(["fixture"], text=False, timeout=1.0, env=None)
                    if phase != "ordinary":
                        self.assertIs(caught.exception, primary)
                    self.assertTrue(all(stream.close_called for stream in streams))
                    self.assertCountEqual(closed, [42, 43])
                    self.assertEqual(attempts, [(attempts[0][0], True)] * (2 if phase == "settle" else 1))

    def test_scanner_keeps_the_descriptor_if_take_never_returns(self):
        scanner = load_scanner()
        for mode in ("sync", "async-output", "async-input"):
            name = "stdin" if mode == "async-input" else "stdout"
            job = scanner._WINDOWS_JOB.WindowsJobProcessV1(None)
            job._fds[name].fd = 50101
            take = getattr(job, f"take_{name}_fd")
            closed = []

            def interrupted(*args, **kwargs):
                take(*args, **kwargs)
                raise KeyboardInterrupt("lost fd return")

            setattr(job, f"take_{name}_fd", interrupted)
            with self.subTest(mode=mode), \
                 patch.object(scanner, "_windows_job_argv", return_value=("fixture",)), \
                 patch.object(scanner.WindowsJobOwnerV1, "launch", return_value=job), \
                 patch.object(scanner._WINDOWS_JOB, "os", SimpleNamespace(close=closed.append)):
                with self.assertRaisesRegex(KeyboardInterrupt, "lost fd return"):
                    if mode == "sync":
                        scanner._run_windows_owned_process(["fixture"], text=False, timeout=1.0, env=None)
                    else:
                        asyncio.run(scanner._create_windows_owned_async_process(
                            ("fixture",), **{name: asyncio.subprocess.PIPE},
                        ))
                self.assertEqual(closed, [50101])

    def test_reader_deadline_never_closes_a_running_pump(self):
        import threading

        scanner = load_scanner()
        running, release = threading.Event(), threading.Event()
        closed = []

        def blocked_read(_fd, _size):
            running.set()
            release.wait(3)
            return b""

        async def exercise():
            job = scanner._WINDOWS_JOB.WindowsJobProcessV1(None)
            job._fds["stdout"].fd = 50102
            slots = []
            job.take_stdout_fd(register=slots.append)
            reader = scanner._WindowsAsyncPipeReader(slots[0], asyncio.get_running_loop())
            reader.start()
            try:
                self.assertTrue(running.wait(1))
                self.assertFalse(reader.close(time.monotonic()))
                self.assertEqual(closed, [])
            finally:
                release.set()
                self.assertTrue(reader.close(time.monotonic() + 1))
            self.assertEqual(closed, [50102])

        io = SimpleNamespace(read=blocked_read, close=closed.append)
        with patch.object(scanner, "os", io), patch.object(scanner._WINDOWS_JOB, "os", io):
            asyncio.run(exercise())

    def test_cancelled_write_waits_for_actual_io_and_releases_siblings(self):
        import threading

        scanner = load_scanner()
        running, release, finished = threading.Event(), threading.Event(), threading.Event()
        closed = []

        def blocked_write(_fd, data):
            running.set()
            release.wait(3)
            return len(data)

        def close(fd):
            closed.append(fd)
            finished.set()

        async def exercise():
            job = scanner._WINDOWS_JOB.WindowsJobProcessV1(None)
            job._fds["stdin"].fd = 50103
            slots = []
            job.take_stdin_fd(register=slots.append)
            writer = scanner._WindowsAsyncPipeWriter(slots[0])
            siblings = []
            bridge = SimpleNamespace(close=lambda _until: siblings.append(True) or True)
            process = scanner._WindowsOwnedAsyncProcess(job, [bridge], writer, None, None)
            writer.write(b"test")
            draining = asyncio.create_task(writer.drain())
            try:
                self.assertTrue(await asyncio.to_thread(running.wait, 1))
                writer._task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await draining
                with self.assertRaises(asyncio.CancelledError):
                    await process.close_io()
                self.assertEqual(siblings, [True])
                self.assertEqual(closed, [])
            finally:
                release.set()
            self.assertTrue(await asyncio.to_thread(finished.wait, 1))
            self.assertEqual(closed, [50103])

        io = SimpleNamespace(write=blocked_write, close=close)
        with patch.object(scanner, "os", io), patch.object(scanner._WINDOWS_JOB, "os", io):
            asyncio.run(exercise())

    def test_one_deadline(self):
        asyncio.run(probe(False))

    def test_independent_inner_cancellation_is_incomplete_cleanup(self):
        proc = subprocess.run([sys.executable, "-B", __file__, "cancelled-probe"],
                              timeout=10, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    if sys.argv[1:] == ["cancelled-probe"]:
        asyncio.run(probe(True))
    else:
        unittest.main()
"""Worker cleanup ownership under cancellation; offline adapters only."""
import asyncio
from dataclasses import replace
import os
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from sdk_execution.contracts import CancelReceipt, ExecutionRequest, ExecutionResult
from sdk_execution.worker import decode_frame, encode_frame, serve_operation


class WorkerCancellationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.request = ExecutionRequest(
            provider="codex", work_item_id="worker-fixture",
            external_dispatch_id="dispatch-fixture", external_evidence_run_id="evidence-fixture",
            artifact_id="review-fixture", role="architecture-reviewer", model="model-fixture",
            effort="high", cwd=str(Path(__file__).resolve().parents[1]),
            account_binding="account-fixture", prompt="fixture",
            coordinator_binding="coordinator-fixture", scope=("scripts/sdk_execution",),
        )

    @unittest.skipIf(os.name == "nt" and sys.version_info < (3, 12), "Windows nonblocking pipes need 3.12")
    def test_new_worker_after_process_loss_and_provider_disconnect(self):
        for mode, exit_code, kinds in (
            ("loss", 23, ["observation"]),
            ("disconnect", 17, ["cancel"]),
            ("restart", 0, ["cancel", "result"]),
        ):
            # A replacement attempt has fresh dispatch, evidence and artifact
            # identities. Never treat a partial frame sequence as completion.
            request = replace(self.request, external_dispatch_id="dispatch-" + mode,
                              external_evidence_run_id="evidence-" + mode, artifact_id="review-" + mode)
            payload = encode_frame({"kind": "execute", "request": request.to_dict()})
            if mode != "loss":
                payload += encode_frame({"kind": "cancel", "run_id": request.run_id})
            child = subprocess.run([sys.executable, "-I", "-B", __file__, "--fixture-worker", mode],
                                   input=payload, capture_output=True, timeout=15)
            self.assertEqual((child.returncode, child.stderr), (exit_code, b""))
            frames = [decode_frame(raw) for raw in child.stdout.splitlines(keepends=True)]
            self.assertEqual([frame["kind"] for frame in frames], kinds)
            if mode == "loss":
                self.assertEqual(frames[0]["run_id"], request.run_id)
            else:
                self.assertEqual(frames[0]["receipt"]["run_id"], request.run_id)
            if mode == "restart":
                self.assertEqual(frames[-1]["result"], ExecutionResult(request, "interrupted").to_dict())

    async def check_cleanup(self, pause_at, *, control_error=None, cleanup_error=None):
        started, paused, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        executed, cancellations, writes, output = [], [], [], []

        async def pause(stage):
            if stage == pause_at:
                paused.set()
                await release.wait()

        class Adapter:
            async def execute(self, request):
                executed.append(asyncio.current_task())
                started.set()
                try:
                    await asyncio.Future()
                except asyncio.CancelledError:
                    return ExecutionResult(request, "interrupted")

            async def cancel(self, run_id):
                await pause("cancel")
                cancellations.append(run_id)
                if cleanup_error and pause_at == "cancel":
                    raise cleanup_error
                return CancelReceipt(run_id, True, False)

        async def read():
            try:
                if control_error is not None:
                    await started.wait()
                    raise control_error
                await asyncio.Future()
            finally:
                await pause("control")

        async def write(payload):
            writes.append(payload)
            await pause("terminal")
            if cleanup_error and pause_at == "terminal":
                raise cleanup_error
            output.append(decode_frame(payload))

        operation = asyncio.create_task(serve_operation(self.request, Adapter(), read, write))
        try:
            await asyncio.wait_for(started.wait(), 2)
            if control_error is None:
                operation.cancel("caller disconnected")
            await asyncio.wait_for(paused.wait(), 2)
            operation.cancel()
            await asyncio.sleep(0)
            operation.cancel()
            release.set()
            if control_error is None:
                with self.assertRaises(asyncio.CancelledError) as caught:
                    await operation
                self.assertEqual(caught.exception.args, ("caller disconnected",))
            else:
                with self.assertRaises(type(control_error)) as caught:
                    await operation
                self.assertIs(caught.exception, control_error)
            if cleanup_error:
                self.assertEqual(caught.exception.__notes__, ["SDK worker settlement also failed: OSError"])
                self.assertIsNone(caught.exception.__context__)
            self.assertTrue(executed[0].done(), "worker returned with active execution")
            self.assertEqual(cancellations, [self.request.run_id])
            self.assertEqual(len(writes), 1, "terminal write must not be retried")
            if cleanup_error and pause_at == "terminal":
                self.assertEqual(output, [])
            else:
                self.assertEqual([frame["kind"] for frame in output], ["result"])
                self.assertEqual(output[0]["result"]["status"], "interrupted")
        finally:
            release.set()
            for task in executed:
                if not task.done():
                    task.cancel()
            await asyncio.gather(operation, *executed, return_exceptions=True)

    async def test_repeated_cancellation_during_control_cleanup(self):
        await self.check_cleanup("control")

    async def test_repeated_cancellation_during_provider_cancel(self):
        await self.check_cleanup("cancel")

    async def test_repeated_cancellation_during_terminal_write(self):
        await self.check_cleanup("terminal")

    async def test_protocol_failure_survives_cancellation_during_cleanup(self):
        await self.check_cleanup("cancel", control_error=ValueError("fixture control failure"))

    async def test_cancellation_survives_lost_provider_cancel_reply(self):
        await self.check_cleanup("cancel", cleanup_error=OSError("private adapter detail"))

    async def test_protocol_failure_survives_terminal_pipe_loss(self):
        await self.check_cleanup("terminal", control_error=ValueError("fixture control failure"),
                                 cleanup_error=OSError("private partial write detail"))

    async def test_cancel_reply_precedes_result_when_execution_settles_first(self):
        await self.check_cancel_reply()

    async def test_provider_disconnect_preserves_accepted_cancel_reply(self):
        await self.check_cancel_reply(disconnect=ConnectionError("provider disconnected"))

    async def check_cancel_reply(self, disconnect=None):
        stopping = asyncio.Event()
        writes, cancellations = [], []

        class Adapter:
            async def execute(self, request):
                self.execution = asyncio.current_task()
                await stopping.wait()
                if disconnect is not None:
                    raise disconnect
                return ExecutionResult(request, "interrupted")

            async def cancel(self, run_id):
                cancellations.append(run_id)
                stopping.set()
                # The SDK interrupt can return after the execution has settled.
                await asyncio.wait((self.execution,))
                await asyncio.sleep(0)
                return CancelReceipt(run_id, True, True)

        async def read():
            return encode_frame({"kind": "cancel", "run_id": self.request.run_id})

        async def write(payload):
            writes.append(decode_frame(payload)["kind"])

        operation = serve_operation(self.request, Adapter(), read, write)
        if disconnect is None:
            await asyncio.wait_for(operation, 2)
            self.assertEqual(writes, ["cancel", "result"])
        else:
            with self.assertRaises(ConnectionError) as caught:
                await asyncio.wait_for(operation, 2)
            self.assertIs(caught.exception, disconnect)
            self.assertEqual(writes, ["cancel"])
        self.assertEqual(cancellations, [self.request.run_id])

    async def test_cancel_received_after_terminal_write_starts_cannot_append_a_reply(self):
        writing = asyncio.Event()
        writes, cancellations = [], []

        class Adapter:
            async def execute(self, request):
                return ExecutionResult(request, "interrupted")

            async def cancel(self, run_id):
                cancellations.append(run_id)
                return CancelReceipt(run_id, False, False)

        async def read():
            await writing.wait()
            return encode_frame({"kind": "cancel", "run_id": self.request.run_id})

        async def write(payload):
            writes.append(decode_frame(payload)["kind"])
            writing.set()
            await asyncio.sleep(0)

        await asyncio.wait_for(serve_operation(self.request, Adapter(), read, write), 2)
        self.assertEqual(cancellations, [])
        self.assertEqual(writes, ["result"])

    async def test_disconnect_after_cancel_receipt_survives_terminal_pipe_loss(self):
        acknowledged = asyncio.Event()
        cancellations, writes = [], []

        class Adapter:
            async def execute(self, request):
                try:
                    await asyncio.Future()
                except asyncio.CancelledError:
                    return ExecutionResult(request, "interrupted")

            async def cancel(self, run_id):
                cancellations.append(run_id)
                return CancelReceipt(run_id, True, False)

        async def read():
            return encode_frame({"kind": "cancel", "run_id": self.request.run_id})

        async def write(payload):
            writes.append(decode_frame(payload)["kind"])
            if writes[-1] == "cancel":
                # Disconnect only after the control task has returned its receipt.
                asyncio.current_task().add_done_callback(lambda _: acknowledged.set())
            else:
                raise OSError("private partial write detail")

        operation = asyncio.create_task(serve_operation(self.request, Adapter(), read, write))
        try:
            await asyncio.wait_for(acknowledged.wait(), 2)
            operation.cancel("caller disconnected")
            with self.assertRaises(asyncio.CancelledError) as caught:
                await operation
            self.assertEqual(caught.exception.args, ("caller disconnected",))
            self.assertEqual(caught.exception.__notes__, ["SDK worker settlement also failed: OSError"])
            self.assertEqual(cancellations, [self.request.run_id])
            self.assertEqual(writes, ["cancel", "result"])
        finally:
            if not operation.done():
                operation.cancel()
            await asyncio.gather(operation, return_exceptions=True)

    async def test_cancellation_first_received_during_cleanup_still_propagates(self):
        paused, release = asyncio.Event(), asyncio.Event()
        writes = []

        class Adapter:
            async def execute(self, request):
                return ExecutionResult(request, "interrupted")

        async def read():
            try:
                await asyncio.Future()
            finally:
                paused.set()
                await release.wait()

        async def write(payload):
            writes.append(decode_frame(payload))

        operation = asyncio.create_task(serve_operation(self.request, Adapter(), read, write))
        try:
            await asyncio.wait_for(paused.wait(), 2)
            operation.cancel()
            await asyncio.sleep(0)
            operation.cancel()
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await operation
            self.assertEqual([frame["kind"] for frame in writes], ["result"])
        finally:
            release.set()
            await asyncio.gather(operation, return_exceptions=True)


async def _fixture_worker(mode):
    from sdk_execution.contracts import Observation
    from sdk_execution.worker import serve_stdio

    class Adapter:
        def __init__(self, request, sink, selection):
            self.sink = sink
            self.cancelled = asyncio.Event()

        async def execute(self, request):
            if mode == "loss":
                await self.sink.record(Observation(0, "fixture", "{}"))
                os._exit(23)
            await self.cancelled.wait()
            if mode == "disconnect":
                raise ConnectionError("synthetic disconnect")
            return ExecutionResult(request, "interrupted")

        async def cancel(self, run_id):
            self.cancelled.set()
            return CancelReceipt(run_id, True, False)

    try:
        await serve_stdio(Adapter)
    except ConnectionError:
        raise SystemExit(17) from None


if __name__ == "__main__":
    if sys.argv[1:2] == ["--fixture-worker"]:
        asyncio.run(_fixture_worker(sys.argv[2]))
    else:
        unittest.main()

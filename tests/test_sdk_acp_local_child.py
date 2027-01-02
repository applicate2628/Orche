"""Actual local child pipes, not provider launch or Windows Job qualification."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from process_supervision import process_runner as owner
from sdk_execution.acp_streams import OwnedAcpStreams
from sdk_execution.minimax import MiniMaxAcpExchange

PEER = ROOT / "tests/fixtures/process_supervision/acp_local_peer.py"


@pytest.mark.parametrize("mode", ["respond", "no-response"])
def test_real_child_acp_pipe_lifetime(tmp_path, mode):
    acp = pytest.importorskip("acp", reason="optional official ACP SDK is not installed")
    # Only this fixed benign test peer is started. Ordinary subprocess owns
    # this child; production launcher/profile/account authority is not used.
    environment = {"TEMP": str(tmp_path), "TMP": str(tmp_path)}
    if "SystemRoot" in os.environ:
        environment["SystemRoot"] = os.environ["SystemRoot"]
    lifecycle = owner.RunLifecycleV1(owner.RunTokenV1(secrets.token_bytes(16), 1))
    lines = owner._DialogueLineRouterV1()
    capture = owner.BoundedCaptureV1(owner.CapturePolicyV1("local-acp-fixture", 8192, 4096, 0, 4096))
    issues, threads, errors = [], [], []
    transport = {}
    observation = {}

    def register_pipe(name, pipe):
        def close(_remaining):
            pipe.close()
        lifecycle.register_resource(name, close)
        lifecycle.transfer_resource(name, close, state="FD_OWNED")
        return pipe.fileno()

    def start_reader(name, pipe, router=None):
        fd = register_pipe(name, pipe)

        def consume():
            try:
                owner._reader_fd(fd, name, capture, 4096, issues, lifecycle, name, router)
            finally:
                lifecycle.release_worker(name)

        thread = threading.Thread(target=consume, daemon=True)
        lifecycle.register_worker(name, resource_name=name, thread=thread)
        try:
            thread.start()
        except BaseException:
            lifecycle.release_worker(name)
            raise
        threads.append(thread)

    async def exchange(channel):
        streams = OwnedAcpStreams(channel, max_buffer_bytes=4096)
        reader, writer = streams.asyncio_pair()
        # Reuse the real SDK callback type, but no provider session/request
        # is supplied; a direct typed initialize is the only permitted call.
        def no_provider_effect(*_args):
            raise AssertionError("provider effect is outside local fixture")
        client = MiniMaxAcpExchange(assert_current=no_provider_effect)
        connection = acp.connect_to_agent(client, writer, reader)
        try:
            if mode == "respond":
                reply = await asyncio.wait_for(connection.initialize(protocol_version=1), 8)
                assert reply.protocol_version == 1
                assert reply.agent_info.name == "local-transport-fixture"
                assert reply.agent_info.version == "1"
                observation["typedInitialize"] = True
            else:
                with pytest.raises(TimeoutError):
                    await asyncio.wait_for(connection.initialize(protocol_version=1), 3)
                observation["typedInitialize"] = False
        finally:
            try:
                await asyncio.wait_for(connection.close(), 4)
            finally:
                await asyncio.wait_for(streams.close(), 4)
        assert streams.closed and not reader.at_eof()
        assert client.session_id is None and not client.protocol_closed
        # Closing the local ACP facade must not claim physical EOF, close the
        # owner's stdin FD, or settle the actual child.
        assert child.poll() is None and not lines._eof
        assert lifecycle.resource_state("stdin") == "FD_OWNED"

    def handler(channel):
        try:
            asyncio.run(exchange(channel))
        except BaseException as exc:
            errors.append(exc)
            raise

    child = None
    try:
        child = subprocess.Popen(
            (sys.executable, "-I", "-B", "-u", str(PEER), mode),
            cwd=tmp_path, env=environment, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
        )
        assert child.pid != os.getpid() and child.pid > 0
        assert child.stdin is not None and child.stdout is not None and child.stderr is not None
        stdin = register_pipe("stdin", child.stdin)
        start_reader("stdout", child.stdout, lines)
        start_reader("stderr", child.stderr)
        lifecycle.register_worker("stdin", resource_name="stdin", thread=threading.current_thread())
        try:
            owner._dialogue_fd(
                stdin, owner.ProcessDialogueV1("qa-local-acp-fixture", handler),
                lines, transport, issues, lifecycle, "stdin",
                time.monotonic() + 15, None,
            )
        finally:
            lifecycle.release_worker("stdin")
        if errors:
            raise errors[0]
        assert transport["complete"] and transport["written"] > 0
        # The existing dialogue finally—not local facade close—closed stdin.
        assert lifecycle.resource_state("stdin") == "CLOSED"
        assert child.wait(timeout=5) == 0
        for thread in threads:
            thread.join(timeout=5)
        assert all(not thread.is_alive() for thread in threads)
        terminal = lifecycle.finalize_once(time.monotonic() + 5)
        assert terminal.resources_closed and not lifecycle.has_unsettled_custody
        assert lines._eof and not issues and not capture.limit_crossed and not capture.io_failed
        captured = capture.snapshot()
        assert captured["stderr"].observed_bytes == 0
        assert bool(captured["stdout"].observed_bytes) == (mode == "respond")
        assert observation["typedInitialize"] == (mode == "respond")
        # This is deliberately bounded QA evidence, not an Orche release receipt.
        print(json.dumps({
            "mode": mode, "childPid": child.pid, "exitCode": child.returncode,
            "stdinBytes": transport["written"], "stdoutBytes": captured["stdout"].observed_bytes,
            "typedInitialize": observation["typedInitialize"], "physicalEof": lines._eof,
            "resourcesClosed": terminal.resources_closed,
        }, sort_keys=True))
    finally:
        # Never leave a test child running, including assertion/timeout paths.
        # Termination is restricted to the one Popen instance created above.
        try:
            if child is not None:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=5)
        finally:
            for thread in threads:
                thread.join(timeout=5)
            assert all(not thread.is_alive() for thread in threads)
            lifecycle.finalize_once(time.monotonic() + 5)
            if child is not None:
                for stream in (child.stdin, child.stdout, child.stderr):
                    if stream is not None and not stream.closed:
                        stream.close()

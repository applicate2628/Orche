"""Owned byte facade tests; no provider, subprocess, socket or model calls."""
import asyncio
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace

import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from process_supervision import process_runner as owner


def channel_fixture():
    lines = owner._DialogueLineRouterV1()
    channel = owner.ProcessDialogueChannelV1(-1, lines, SimpleNamespace(cancelled=False), time.monotonic()+3, None)
    return channel, lines


def test_owner_stop_wakes_blocked_read_without_eof_or_descriptor_close():
    channel, lines = channel_fixture()
    entered, exited = threading.Event(), threading.Event()
    class ObservedCondition(threading.Condition):
        def wait(self, timeout=None):
            entered.set()
            return super().wait(timeout)
    lines._condition = ObservedCondition()
    errors=[]
    def read():
        try: channel.read_line()
        except BaseException as exc: errors.append(exc)
        finally: exited.set()
    thread=threading.Thread(target=read)
    thread.start()
    try:
        assert entered.wait(1)
        channel.stop_reads()
        assert exited.wait(1)
        assert len(errors)==1 and isinstance(errors[0], owner.DialogueReadStoppedV1)
        assert not isinstance(errors[0], EOFError)
        assert not lines._eof
    finally:
        lines.finish()
        thread.join(4)
        assert not thread.is_alive()


def test_facade_cancelled_blocking_read_drained_before_loop_shutdown():
    from sdk_execution.acp_streams import OwnedAcpStreams
    channel, lines = channel_fixture()
    entered = threading.Event()
    original = channel.read_line
    def read_line():
        entered.set()
        return original()
    channel.read_line = read_line
    async def scenario():
        streams=OwnedAcpStreams(channel,max_buffer_bytes=128)
        read=asyncio.create_task(streams.readuntil())
        assert await asyncio.to_thread(entered.wait, 1)
        read.cancel()
        with pytest.raises(asyncio.CancelledError): await read
        await streams.close()
        assert streams.closed and not lines._eof
    asyncio.run(scenario())


def test_normal_eof_is_not_local_stop():
    from sdk_execution.acp_streams import OwnedAcpStreams
    channel,lines=channel_fixture()
    lines.feed(b'hello\n');lines.finish()
    async def scenario():
        streams=OwnedAcpStreams(channel,max_buffer_bytes=128)
        assert await streams.readuntil()==b'hello\n'
        with pytest.raises(asyncio.IncompleteReadError) as caught: await streams.readuntil()
        assert caught.value.partial == b''
        await streams.close()
    asyncio.run(scenario())


def test_stop_preserves_queued_bytes_and_does_not_change_other_reader():
    a,first=channel_fixture();b,second=channel_fixture()
    first.feed(b'queued\n');second.feed(b'other\n')
    a.stop_reads();first.feed(b'later\n')
    with pytest.raises(owner.DialogueReadStoppedV1):a.read_line()
    assert first._queued_bytes==len(b'queued\n')
    assert b.read_line()==b'other\n'


@pytest.mark.parametrize('kind',['cancel','deadline','failure'])
def test_unstopped_owner_legacy_failures(kind):
    channel,lines=channel_fixture()
    if kind=='cancel': channel._lifecycle.cancelled=True
    elif kind=='deadline': channel._deadline=time.monotonic()-1
    else: lines.finish(failed=True)
    with pytest.raises(owner.ProcessSupervisionError) as caught:channel.read_line()
    assert caught.value.failure_id == {'cancel':'PSV1-CANCELLED','deadline':'PSV1-DEADLINE','failure':'PSV1-KIMI-ACP-PROTOCOL'}[kind]


def test_byte_writer_bounds_short_write_and_error_retention():
    from sdk_execution.acp_streams import OwnedAcpStreams,AcpStreamError
    class Channel:
        def read_line(self):raise EOFError
        def stop_reads(self):pass
        def write_line(self,data):return len(data)-1
    async def scenario():
        streams=OwnedAcpStreams(Channel(),max_buffer_bytes=8)
        with pytest.raises(AcpStreamError,match='write_limit'):streams.write(b'123456789')
        await streams.close()
        streams=OwnedAcpStreams(Channel(),max_buffer_bytes=8)
        streams.write(b'abc\n')
        with pytest.raises(AcpStreamError,match='short_write'):await streams.drain()
        with pytest.raises(AcpStreamError,match='short_write'):await streams.close()
    asyncio.run(scenario())


def test_close_idempotence_write_after_close_and_concurrent_read():
    from sdk_execution.acp_streams import OwnedAcpStreams,AcpStreamError
    channel,lines=channel_fixture()
    async def scenario():
        streams=OwnedAcpStreams(channel,max_buffer_bytes=128)
        pending=asyncio.create_task(streams.readuntil())
        await asyncio.sleep(0)
        with pytest.raises(AcpStreamError,match='concurrent'):await streams.readuntil()
        await streams.close()
        with pytest.raises(owner.DialogueReadStoppedV1):await pending
        await streams.close()
        with pytest.raises(AcpStreamError,match='closed'):streams.write(b'late\n')
        with pytest.raises(AcpStreamError,match='closed'):await streams.readuntil()
    asyncio.run(scenario())


def test_cancelled_stalled_write_retained_and_first_failure_repeated():
    from sdk_execution.acp_streams import OwnedAcpStreams,AcpStreamError
    entered,release=threading.Event(),threading.Event()
    class Channel:
        def read_line(self):raise EOFError
        def stop_reads(self):pass
        def write_line(self,data):
            entered.set()
            assert release.wait(2)
            raise OSError('fixture-write-error')
    async def scenario():
        streams=OwnedAcpStreams(Channel(),max_buffer_bytes=128)
        streams.write(b'hello\n')
        task=asyncio.create_task(streams.drain())
        try:
            assert await asyncio.to_thread(entered.wait,1)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):await task
            with pytest.raises(AcpStreamError,match='pending'):streams.write(b'other\n')
            closer=asyncio.create_task(streams.close())
            await asyncio.sleep(0);closer.cancel();await asyncio.sleep(0);closer.cancel()
            assert not closer.done()
            release.set()
            with pytest.raises(OSError,match='fixture-write-error') as first:await closer
            with pytest.raises(OSError) as second:await streams.close()
            assert second.value is first.value
            assert streams.closed
        finally:
            release.set()
            await asyncio.gather(task,return_exceptions=True)
    asyncio.run(scenario())


def test_bounded_read_and_exact_byte_semantics():
    from sdk_execution.acp_streams import OwnedAcpStreams,AcpStreamError
    channel,lines=channel_fixture();lines.feed(b'ab\ncd\n');lines.finish()
    async def scenario():
        streams=OwnedAcpStreams(channel,max_buffer_bytes=16)
        assert await streams.readexactly(2)==b'ab'
        assert await streams.readuntil()==b'\n'
        with pytest.raises(asyncio.IncompleteReadError) as caught:await streams.readexactly(5)
        assert caught.value.partial==b'cd\n' and caught.value.expected==5
        await streams.close()
        other,queue=channel_fixture();queue.feed(b'overlarge\n')
        bounded=OwnedAcpStreams(other,max_buffer_bytes=4)
        with pytest.raises(AcpStreamError,match='read_limit'):await bounded.readuntil()
        with pytest.raises(AcpStreamError,match='read_limit'):await bounded.close()
    asyncio.run(scenario())


def test_owner_raw_capture_continues_after_dialogue_stop(monkeypatch):
    channel,lines=channel_fixture();channel.stop_reads()
    chunks=iter([b'after-stop\n',b''])
    monkeypatch.setattr(owner.os,'read',lambda fd,size:next(chunks))
    captured=[]
    sink=SimpleNamespace(feed=lambda stream,data:captured.append((stream,data)))
    issues=[]
    lifecycle = owner.RunLifecycleV1(owner.RunTokenV1(bytes(16), 1))
    closed = []
    lifecycle.register_resource('stdout-fixture', closed.append)
    lifecycle.transfer_resource('stdout-fixture', closed.append, state='FD_OWNED')
    lifecycle.register_worker('reader', resource_name='stdout-fixture', thread=threading.current_thread())
    try:
        owner._reader_fd(-1, 'stdout', sink, 128, issues, lifecycle, 'stdout-fixture', lines)
    finally:
        lifecycle.release_worker('reader')
    assert len(closed) == 1 and not lifecycle.has_unsettled_custody
    assert captured==[('stdout',b'after-stop\n')] and issues==[]
    with pytest.raises(owner.DialogueReadStoppedV1):channel.read_line()


@pytest.mark.parametrize('callback_error',[False,True])
def test_official_acp_connection_byte_facades_initialize_close(callback_error):
    pytest.importorskip('acp',reason='optional official ACP SDK is not installed')
    from acp.core import Connection
    from sdk_execution.acp_streams import OwnedAcpStreams
    first,first_lines=channel_fixture();second,second_lines=channel_fixture()
    # Synthetic owner channels forward bytes; official SDK creates/parses JSON.
    captures=[]
    def forward(lines,data):
        captures.append(data);lines.feed(data);return len(data)
    first.write_line=lambda data:forward(second_lines,data)
    second.write_line=lambda data:forward(first_lines,data)
    async def scenario():
        left,right=OwnedAcpStreams(first,max_buffer_bytes=4096),OwnedAcpStreams(second,max_buffer_bytes=4096)
        async def client(method,params,notification):
            if callback_error:raise ValueError('fixture callback failure')
            return {'accepted':True}
        peer=None
        async def agent(method,params,notification):
            if callback_error:
                await peer.send_request('fixture/callback',{})
            return {'protocolVersion':1}
        local=Connection(client,left,left)
        peer=Connection(agent,right,right)
        try:
            if callback_error:
                with pytest.raises(Exception):await asyncio.wait_for(local.send_request('initialize',{}),2)
            else:
                assert await asyncio.wait_for(local.send_request('initialize',{}),2)=={'protocolVersion':1}
        finally:
            # Required order: SDK close cancels awaiters, then byte facade wakes
            # and drains their synchronous operations before asyncio.run exits.
            await local.close();await left.close()
            await peer.close();await right.close()
        assert left.closed and right.closed
        assert not first_lines._eof and not second_lines._eof
    asyncio.run(scenario())
    assert captures


def test_completed_io_not_accumulated_and_undrained_write_reported():
    from sdk_execution.acp_streams import OwnedAcpStreams,AcpStreamError
    channel,lines=channel_fixture()
    channel.write_line=lambda data:len(data)
    async def scenario():
        streams=OwnedAcpStreams(channel,max_buffer_bytes=16)
        for _ in range(30):
            lines.feed(b'x\n')
            assert await streams.readuntil()==b'x\n'
            streams.write(b'y\n');await streams.drain()
            assert streams._read_task is None and streams._write_task is None
        streams.write(b'unflushed')
        with pytest.raises(AcpStreamError,match='undrained_write'):await streams.close()
        with pytest.raises(AcpStreamError,match='undrained_write'):await streams.close()
    asyncio.run(scenario())


def test_local_stop_does_not_mask_preexisting_owner_failure():
    channel, lines = channel_fixture()
    lines.finish(failed=True)
    with pytest.raises(owner.ProcessSupervisionError) as caught:
        channel.stop_reads()
        channel.read_line()
    assert caught.value.failure_id == 'PSV1-KIMI-ACP-PROTOCOL'


@pytest.mark.parametrize('failure', ['owner', 'read_limit'])
def test_close_retains_owner_failure_after_cancelled_read(failure):
    from sdk_execution.acp_streams import AcpStreamError, OwnedAcpStreams
    channel, lines = channel_fixture()
    entered, release = threading.Event(), threading.Event()
    original_read, original_stop = channel.read_line, channel.stop_reads
    if failure == 'read_limit':
        lines.feed(b'x' * 128 + b'\n')
    def read():
        # The owner may have read a full line before its caller is cancelled.
        line = original_read() if failure == 'read_limit' else None
        entered.set()
        assert release.wait(2)
        return line if line is not None else original_read()
    def stop():
        try:
            original_stop()
        finally:
            release.set()
    channel.read_line, channel.stop_reads = read, stop
    async def scenario():
        streams = OwnedAcpStreams(channel, max_buffer_bytes=128)
        pending = asyncio.create_task(streams.readuntil())
        try:
            assert await asyncio.to_thread(entered.wait, 1)
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
            if failure == 'owner':
                lines.finish(failed=True)
                expected = owner.ProcessSupervisionError
            else:
                expected = AcpStreamError
            with pytest.raises(expected) as first:
                await streams.close()
            if failure == 'read_limit':
                assert str(first.value) == 'read_limit'
            with pytest.raises(expected) as repeated:
                await streams.close()
            assert repeated.value is first.value
            assert streams.closed
        finally:
            release.set()
            await asyncio.gather(pending, return_exceptions=True)
    asyncio.run(scenario())


def test_close_reports_preexisting_owner_failure_without_pending_read():
    from sdk_execution.acp_streams import OwnedAcpStreams
    channel, lines = channel_fixture()
    lines.finish(failed=True)
    async def scenario():
        streams = OwnedAcpStreams(channel, max_buffer_bytes=128)
        with pytest.raises(owner.ProcessSupervisionError) as first:
            await streams.close()
        with pytest.raises(owner.ProcessSupervisionError) as second:
            await streams.close()
        assert second.value is first.value
        assert streams.closed
    asyncio.run(scenario())


@pytest.mark.parametrize("requested", [2, 4])
def test_close_does_not_start_another_owner_read_after_acquired_line(requested):
    """A successful owner read may be shorter than the pending readexactly."""
    from sdk_execution.acp_streams import OwnedAcpStreams
    channel, lines = channel_fixture()
    lines.feed(b"x\n")
    entered, release = threading.Event(), threading.Event()
    original_read, original_stop = channel.read_line, channel.stop_reads
    calls = []

    def read_line():
        calls.append("read")
        value = original_read()
        if len(calls) == 1:
            entered.set()  # The first complete line was consumed by the owner.
            assert release.wait(2)
        return value

    def stop_reads():
        try:
            original_stop()
        finally:
            release.set()

    channel.read_line, channel.stop_reads = read_line, stop_reads

    async def scenario():
        streams = OwnedAcpStreams(channel, max_buffer_bytes=16)
        pending = asyncio.create_task(streams.readexactly(requested))
        try:
            assert await asyncio.to_thread(entered.wait, 1)
            await streams.close()
            if requested == 2:
                assert await pending == b"x\n"
            else:
                with pytest.raises(owner.DialogueReadStoppedV1):
                    await pending
            assert calls == ["read"]
            assert streams.closed and streams._read_task is None
            assert not streams._read_buffer and not lines._eof
        finally:
            release.set()
            await asyncio.gather(pending, return_exceptions=True)
    asyncio.run(scenario())


def test_typed_owned_public_acp_initialize_and_close():
    """Real public typed SDK path; actual owner channels remain synthetic."""
    acp = pytest.importorskip('acp', reason='optional official ACP SDK is not installed')
    from acp.core import Connection
    from sdk_execution.acp_streams import OwnedAcpStreams
    from sdk_execution.minimax import MiniMaxAcpExchange
    first, first_lines = channel_fixture()
    second, second_lines = channel_fixture()
    captures, reads, calls = [], [], []
    original = first.read_line
    def read():
        reads.append(True)
        return original()
    first.read_line = read
    def forward(lines, data):
        captures.append(data)
        lines.feed(data)
        return len(data)
    first.write_line = lambda data: forward(second_lines, data)
    second.write_line = lambda data: forward(first_lines, data)

    async def scenario():
        left = OwnedAcpStreams(first, max_buffer_bytes=4096)
        right = OwnedAcpStreams(second, max_buffer_bytes=4096)
        reader, writer = left.asyncio_pair()
        peer_reader, peer_writer = right.asyncio_pair()
        assert isinstance(reader, asyncio.StreamReader)
        assert isinstance(writer, asyncio.StreamWriter)
        assert isinstance(writer.transport, asyncio.Transport)
        assert left.asyncio_pair() == (reader, writer)
        assert not reads and not captures
        async def handler(method, params, notification):
            calls.append(method)
            assert method == 'initialize'
            return {'protocolVersion': 1, 'agentInfo': {'name': 'fixture', 'version': '1'}}
        peer = connection = None
        try:
            peer = Connection(handler, peer_writer, peer_reader)
            client = MiniMaxAcpExchange(assert_current=lambda *_: None)
            connection = acp.connect_to_agent(client, writer, reader)
            observed = await asyncio.wait_for(connection.initialize(protocol_version=1), 2)
            assert observed.protocol_version == 1
            assert observed.agent_info.name == 'fixture'
            assert calls == ['initialize']
            assert client.session_id is None and not client.protocol_closed
        finally:
            try:
                if connection is not None:
                    await connection.close()
            finally:
                writer.close()
                await writer.wait_closed()
                await left.close()
            try:
                if peer is not None:
                    await peer.close()
            finally:
                await right.close()
        assert left.closed and right.closed
        assert not reader.at_eof() and not peer_reader.at_eof()
        assert not first_lines._eof and not second_lines._eof
    asyncio.run(scenario())
    assert len(captures) == 2 and all(data.endswith(b'\n') for data in captures)


def test_typed_owned_demand_exact_bytes_eof_and_no_prefetch():
    from sdk_execution.acp_streams import OwnedAcpStreams
    channel, lines = channel_fixture()
    lines.feed(b'ab\ncd\n')
    lines.finish()
    original, reads = channel.read_line, []
    def read():
        reads.append(True)
        return original()
    channel.read_line = read
    async def scenario():
        streams = OwnedAcpStreams(channel, max_buffer_bytes=16)
        reader, writer = streams.asyncio_pair()
        assert not reads
        assert await reader.readexactly(2) == b'ab'
        assert len(reads) == 1
        assert await reader.readuntil() == b'\n'
        assert len(reads) == 1
        with pytest.raises(asyncio.IncompleteReadError) as caught:
            await reader.readexactly(5)
        assert caught.value.partial == b'cd\n' and caught.value.expected == 5
        assert len(reads) == 3 and reader.at_eof()
        with pytest.raises(asyncio.IncompleteReadError):
            await reader.readuntil()
        assert len(reads) == 3
        writer.close()
        await writer.wait_closed()
        assert streams.closed and reader.at_eof()
    asyncio.run(scenario())


def test_typed_owned_cap_before_feed_and_first_failure():
    from sdk_execution.acp_streams import OwnedAcpStreams, AcpStreamError
    channel, lines = channel_fixture()
    lines.feed(b'overlarge\n')
    async def scenario():
        streams = OwnedAcpStreams(channel, max_buffer_bytes=4)
        reader, writer = streams.asyncio_pair()
        fed = []
        original = reader.feed_data
        def record(data):
            fed.append(data)
            original(data)
        reader.feed_data = record
        with pytest.raises(AcpStreamError, match='read_limit') as first:
            await reader.readuntil()
        assert not fed and not reader.at_eof()
        writer.close()
        with pytest.raises(AcpStreamError) as repeated:
            await writer.wait_closed()
        assert repeated.value is first.value
        assert streams.closed and not lines._eof
    asyncio.run(scenario())


def test_typed_owned_write_drains_actual_bytes_and_no_undrained_flush():
    from sdk_execution.acp_streams import OwnedAcpStreams, AcpStreamError
    channel, _ = channel_fixture()
    writes = []
    def write(data):
        writes.append(data)
        return len(data)
    channel.write_line = write
    async def scenario():
        streams = OwnedAcpStreams(channel, max_buffer_bytes=8)
        _, writer = streams.asyncio_pair()
        with pytest.raises(AcpStreamError, match='write_limit'):
            writer.write(b'123456789')
        writer.write(b'ab')
        writer.write(b'c\n')
        assert not writes
        await writer.drain()
        assert writes == [b'abc\n']
        writer.write(b'late')
        writer.close()
        with pytest.raises(AcpStreamError, match='undrained_write') as first:
            await writer.wait_closed()
        with pytest.raises(AcpStreamError) as second:
            await streams.close()
        assert second.value is first.value and writes == [b'abc\n']
    asyncio.run(scenario())


def test_typed_owned_cancelled_read_close_does_not_signal_eof():
    from sdk_execution.acp_streams import OwnedAcpStreams, AcpStreamError
    channel, lines = channel_fixture()
    entered, reads = threading.Event(), []
    original = channel.read_line
    def read():
        reads.append(True)
        entered.set()
        return original()
    channel.read_line = read
    async def scenario():
        streams = OwnedAcpStreams(channel, max_buffer_bytes=128)
        reader, writer = streams.asyncio_pair()
        pending = asyncio.create_task(reader.readuntil())
        try:
            assert await asyncio.to_thread(entered.wait, 1)
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
            with pytest.raises(AcpStreamError, match='pending|cancelled'):
                await reader.readuntil()
        finally:
            writer.close()
            await writer.wait_closed()
            await asyncio.gather(pending, return_exceptions=True)
        assert streams.closed and len(reads) == 1
        assert not reader.at_eof() and not lines._eof
    asyncio.run(scenario())


def test_typed_owned_cancelled_write_drained_once_and_short_write_latched():
    from sdk_execution.acp_streams import OwnedAcpStreams, AcpStreamError
    channel, _ = channel_fixture()
    entered, release, writes = threading.Event(), threading.Event(), []
    def write(data):
        writes.append(data)
        entered.set()
        assert release.wait(2)
        return len(data) - 1
    channel.write_line = write
    async def scenario():
        streams = OwnedAcpStreams(channel, max_buffer_bytes=16)
        _, writer = streams.asyncio_pair()
        writer.write(b'hello\n')
        pending = asyncio.create_task(writer.drain())
        try:
            assert await asyncio.to_thread(entered.wait, 1)
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
            with pytest.raises(AcpStreamError, match='pending'):
                writer.write(b'other\n')
            writer.close()
            closer = asyncio.create_task(writer.wait_closed())
            await asyncio.sleep(0)
            closer.cancel()
            await asyncio.sleep(0)
            closer.cancel()
            assert not closer.done()
            release.set()
            with pytest.raises(AcpStreamError, match='short_write') as first:
                await closer
            with pytest.raises(AcpStreamError) as repeated:
                await streams.close()
            assert first.value is repeated.value
        finally:
            release.set()
            await asyncio.gather(pending, return_exceptions=True)
        assert streams.closed and writes == [b'hello\n']
    asyncio.run(scenario())


@pytest.mark.parametrize('requested', [2, 4])
def test_typed_owned_close_keeps_acquired_line_and_never_reads_again(requested):
    from sdk_execution.acp_streams import OwnedAcpStreams
    channel, lines = channel_fixture()
    lines.feed(b'x\n')
    entered, release = threading.Event(), threading.Event()
    original_read, original_stop = channel.read_line, channel.stop_reads
    calls = []
    def read_line():
        calls.append('read')
        value = original_read()
        if len(calls) == 1:
            entered.set()
            assert release.wait(2)
        return value
    def stop_reads():
        try:
            original_stop()
        finally:
            release.set()
    channel.read_line, channel.stop_reads = read_line, stop_reads
    async def scenario():
        streams = OwnedAcpStreams(channel, max_buffer_bytes=16)
        reader, writer = streams.asyncio_pair()
        pending = asyncio.create_task(reader.readexactly(requested))
        try:
            assert await asyncio.to_thread(entered.wait, 1)
            writer.close()
            await writer.wait_closed()
            if requested == 2:
                assert await pending == b'x\n'
            else:
                with pytest.raises(owner.DialogueReadStoppedV1):
                    await pending
            assert calls == ['read'] and streams.closed
            assert not reader.at_eof() and not lines._eof
        finally:
            release.set()
            await asyncio.gather(pending, return_exceptions=True)
    asyncio.run(scenario())

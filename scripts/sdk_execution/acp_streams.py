"""Bounded byte facade over the existing process owner's dialogue channel.

The byte facade supports existing direct acp.core.Connection consumers. For
public acp.connect_to_agent, asyncio_pair() supplies genuine loop-local streams.
Official ACP retains JSON/framing/correlation. No descriptor, subprocess or
capture owner is introduced. Close Connection first, then await facade.close() in
finally BEFORE leaving the asyncio loop. ACP does not close the supplied writer.
Local read stop is not provider EOF; no facade result proves process settlement.
"""
from __future__ import annotations

import asyncio
import inspect
from process_supervision.process_runner import DialogueReadStoppedV1, MAX_STDIN_BYTES
from ._async import drain_owned


class AcpStreamError(ValueError):
    """Stable byte bridge failure, not a provider protocol result."""


class OwnedAcpStreams:
    """Single reader/writer, LF-delimited byte subset consumed by official ACP.

    write() stages bytes up to one explicit budget. drain() requires one complete
    LF-terminated line because that is the owner's public write contract. Other
    separators, concurrent read/drain and writes during drain are rejected rather
    than pretending to implement a general-purpose socket StreamWriter.
    """
    def __init__(self, channel, *, max_buffer_bytes):
        if type(max_buffer_bytes) is not int or not 1 <= max_buffer_bytes <= MAX_STDIN_BYTES:
            raise ValueError('invalid ACP byte buffer limit')
        callbacks = [getattr(channel, name, None) for name in ('read_line', 'write_line', 'stop_reads')]
        if any(not callable(fn) or inspect.iscoroutinefunction(fn) or inspect.isasyncgenfunction(fn)
               for fn in callbacks):
            raise ValueError('owned dialogue channel required')
        self._channel, self._limit = channel, max_buffer_bytes
        self._read_buffer, self._write_buffer = bytearray(), bytearray()
        self._read_task = self._write_task = self._close_task = None
        self._reading = self._closing = self.closed = False
        self._failure = None
        self._pair = None

    def asyncio_pair(self):
        """Select one initialized reader/writer pair before using the byte facade."""
        self._open()
        if self._pair is None:
            if (self._reading or self._read_task is not None or self._write_task is not None
                    or self._read_buffer or self._write_buffer):
                raise AcpStreamError('stream_already_in_use')
            loop = asyncio.get_running_loop()
            reader = _OwnedAcpReader(self, loop)
            protocol = asyncio.StreamReaderProtocol(reader, loop=loop)
            transport = _OwnedAcpTransport(self)
            reader._owned_protocol = protocol
            protocol.connection_made(transport)
            writer = _OwnedAcpWriter(self, transport, protocol, reader, loop)
            self._pair = reader, writer
        return self._pair

    def _open(self):
        if self._closing:
            raise AcpStreamError('stream_closed')
        if self._failure is not None:
            raise self._failure

    async def _read_owned(self, credit):
        # Cancellation releases the waiter, not the bytes already read. Keep
        # validation in the task drained by close(), just as for short writes.
        line = await asyncio.to_thread(self._channel.read_line)
        if not isinstance(line, bytes) or not line.endswith(b'\n') or b'\n' in line[:-1]:
            self._failure = self._failure or AcpStreamError('invalid_owner_line')
            raise self._failure
        if len(line) > credit:
            self._failure = self._failure or AcpStreamError('read_limit')
            raise self._failure
        return line

    async def _pull_line(self, credit):
        # A previously acquired short line may wake readexactly during close.
        # Do not start a new owner read after close has sampled pending I/O.
        if self._closing:
            if self._failure is not None:
                raise self._failure
            raise DialogueReadStoppedV1('dialogue reader stopped locally')
        if self._read_task is not None:
            raise AcpStreamError('read_outcome_pending')
        task = self._read_task = asyncio.create_task(self._read_owned(credit))
        try:
            line = await asyncio.shield(task)
        except asyncio.CancelledError:
            # Cancellation cannot stop the synchronous owner read. Retain exactly
            # this outcome until close wakes and drains it; never launch a retry.
            raise
        except DialogueReadStoppedV1 as exc:
            self._read_task = None
            if not self._closing:
                self._failure = self._failure or exc
            raise
        except EOFError:
            self._read_task = None
            raise
        except Exception as exc:
            self._read_task = None
            self._failure = self._failure or exc
            raise
        else:
            self._read_task = None
        return line

    async def _line(self):
        try:
            line = await self._pull_line(self._limit - len(self._read_buffer))
        except EOFError:
            raise asyncio.IncompleteReadError(bytes(self._read_buffer), None) from None
        self._read_buffer.extend(line)

    async def _read(self, count=None):
        self._open()
        if self._pair is not None:
            raise AcpStreamError('typed_reader_selected')
        if self._reading or self._read_task is not None:
            raise AcpStreamError('concurrent_or_cancelled_read')
        self._reading = True
        try:
            while True:
                end = self._read_buffer.find(b'\n') + 1 if count is None else count
                if end and len(self._read_buffer) >= end:
                    result = bytes(self._read_buffer[:end])
                    del self._read_buffer[:end]
                    return result
                try:
                    await self._line()
                except asyncio.IncompleteReadError as exc:
                    self._read_buffer.clear()
                    raise asyncio.IncompleteReadError(exc.partial, count) from None
        finally:
            self._reading = False

    async def readuntil(self, separator=b'\n'):
        if separator != b'\n':
            raise AcpStreamError('unsupported_separator')
        return await self._read()

    async def readexactly(self, n):
        if type(n) is not int or not 0 <= n <= self._limit:
            raise AcpStreamError('invalid_read_size')
        if n == 0:
            self._open()
            return b''
        return await self._read(n)

    def write(self, data):
        self._open()
        if self._write_task is not None:
            raise AcpStreamError('write_outcome_pending')
        if not isinstance(data, bytes):
            raise TypeError('bytes required')
        if len(data) > self._limit - len(self._write_buffer):
            raise AcpStreamError('write_limit')
        self._write_buffer.extend(data)

    async def drain(self):
        self._open()
        if self._write_task is not None:
            raise AcpStreamError('concurrent_or_cancelled_drain')
        if not self._write_buffer:
            return
        if not self._write_buffer.endswith(b'\n') or b'\n' in self._write_buffer[:-1]:
            raise AcpStreamError('one_complete_line_required')
        payload = bytes(self._write_buffer)
        self._write_buffer.clear()
        async def write_owned():
            written = await asyncio.to_thread(self._channel.write_line, payload)
            if type(written) is not int or written != len(payload):
                raise AcpStreamError('short_write')
        task = self._write_task = asyncio.create_task(write_owned())
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            raise  # close retains/drains the outstanding write under owner bounds.
        except Exception as exc:
            self._write_task = None
            self._failure = self._failure or exc
            raise
        else:
            self._write_task = None

    async def _finish(self):
        try:
            self._channel.stop_reads()
        except Exception as exc:
            self._failure = self._failure or exc
        # No fd is closed here. The existing dialogue handler's finally remains
        # the stdin closer. Blocked writes still require owner deadline/settlement.
        pending = [(kind, task) for kind, task in (('read', self._read_task), ('write', self._write_task)) if task is not None]
        outcomes = await asyncio.gather(*(task for _, task in pending), return_exceptions=True)
        for (kind, _), outcome in zip(pending, outcomes):
            if isinstance(outcome, BaseException):
                if kind == 'read' and isinstance(outcome, (DialogueReadStoppedV1, EOFError)):
                    continue
                self._failure = self._failure or (outcome if isinstance(outcome, Exception) else AcpStreamError('worker_outcome_unavailable'))
        if self._pair is not None:
            try:
                await self._pair[0]._settle()
            except Exception as exc:
                self._failure = self._failure or exc
        self._read_task = self._write_task = None
        self._read_buffer.clear()
        if self._write_buffer:
            self._failure = self._failure or AcpStreamError('undrained_write')
        self._write_buffer.clear()
        self.closed = True
        if self._pair is not None:
            reader, writer = self._pair
            terminal = self._failure
            if terminal is None and not reader._owner_eof:
                # Local teardown is not physical provider EOF. Let the real
                # protocol settle its waiter without feeding a false EOF.
                terminal = DialogueReadStoppedV1('dialogue reader stopped locally')
            reader._owned_protocol.connection_lost(terminal)
            try:
                await asyncio.StreamWriter.wait_closed(writer)
            except Exception as exc:
                if exc is not terminal:
                    self._failure = self._failure or exc
        if self._failure is not None:
            raise self._failure

    def _begin_close(self):
        if self._close_task is None:
            self._closing = True
            self._close_task = asyncio.create_task(self._finish())
        return self._close_task

    async def close(self):
        await drain_owned(self._begin_close())


class _OwnedAcpReader(asyncio.StreamReader):
    """Demand-only standard reader; the owner supplies each complete LF line."""

    def __init__(self, owner, loop):
        super().__init__(limit=owner._limit, loop=loop)
        self._owner = owner
        # Count only bytes admitted to the standard reader. Every owner line
        # ends in LF, so any remaining nonempty buffer has a complete separator.
        self._credit = 0
        self._owner_eof = False
        self._idle = asyncio.Event()
        self._idle.set()

    async def _pull(self):
        try:
            line = await self._owner._pull_line(self._owner._limit - self._credit)
        except EOFError:
            self._owner_eof = True
            self._owned_protocol.eof_received()
            return
        # The owner checked the remaining credit before returning these bytes.
        self._owned_protocol.data_received(line)
        self._credit += len(line)

    async def _consume(self, count):
        owner = self._owner
        owner._open()
        if owner._reading or owner._read_task is not None:
            raise AcpStreamError('concurrent_or_cancelled_read')
        owner._reading = True
        self._idle.clear()
        try:
            needed = 1 if count is None else count
            while self._credit < needed and not self._owner_eof:
                await self._pull()
            try:
                result = (await super().readuntil(b'\n') if count is None
                          else await super().readexactly(count))
            except asyncio.IncompleteReadError as exc:
                self._credit -= len(exc.partial)
                raise
            self._credit -= len(result)
            return result
        finally:
            owner._reading = False
            self._idle.set()

    async def readuntil(self, separator=b'\n'):
        if separator != b'\n':
            raise AcpStreamError('unsupported_separator')
        return await self._consume(None)

    async def readexactly(self, n):
        if type(n) is not int or not 0 <= n <= self._owner._limit:
            raise AcpStreamError('invalid_read_size')
        if n == 0:
            self._owner._open()
            return await super().readexactly(0)
        return await self._consume(n)

    async def read(self, n=-1):
        raise AcpStreamError('unsupported_read')

    async def readline(self):
        raise AcpStreamError('unsupported_read')

    async def _settle(self):
        # The owner stops demand first. A line already acquired by a waiter
        # may still be consumed, but no new owner read can start during close.
        await self._idle.wait()
        if self._credit:
            await super().readexactly(self._credit)
            self._credit = 0


class _OwnedAcpTransport(asyncio.Transport):
    """Local protocol transport, not an independent descriptor or process."""

    def __init__(self, owner):
        super().__init__()
        self._owner = owner

    def write(self, data):
        self._owner.write(data)

    def writelines(self, data):
        raise AcpStreamError('unsupported_writelines')

    def is_closing(self):
        return self._owner._closing

    def close(self):
        self._owner._begin_close()

    def abort(self):
        self.close()

    def can_write_eof(self):
        return False

    def get_write_buffer_size(self):
        return len(self._owner._write_buffer)


class _OwnedAcpWriter(asyncio.StreamWriter):
    """Standard writer, whose drain waits for the same actual owner write."""

    def __init__(self, owner, transport, protocol, reader, loop):
        super().__init__(transport, protocol, reader, loop)
        self._owner = owner

    async def drain(self):
        self._owner._open()
        await super().drain()
        await self._owner.drain()

    async def wait_closed(self):
        if not self.is_closing():
            raise AcpStreamError('close_not_started')
        # The same owner close task also settles the standard protocol waiter.
        await self._owner.close()

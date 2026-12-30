"""Fixed Windows Cabinet decoder for the held MSI's already-qualified media.

Only an in-memory input object and an internal digest receiver are exposed to
the native callbacks. No path is opened, no member is materialized, and no
callback can request continuation input, decryption, or execution.
"""
from __future__ import annotations

import ctypes as c
import os


# Windows SDK fdi.h uses fixed 32-bit long/BOOL/UINT and pointer-sized INT_PTR.
_I32, _U32, _U16, _PTR = c.c_int32, c.c_uint32, c.c_uint16, c.c_ssize_t
_CAB = b"selected.cab"
_OUTPUT = 1
_MAX_SEEK = 0x7fffffff
# A separate decoder working allowance covers decompression history and
# management overhead; total live native allocations are bounded by that
# allowance plus this one selected cabinet's exact byte count.
_DECODER_WORKING_BYTES = 16 * 1024 * 1024


class _Error(c.Structure):
    _fields_ = [("operation", _I32), ("kind", _I32), ("failed", _I32)]


class _Info(c.Structure):
    _fields_ = [("size", _I32), ("folders", _U16), ("files", _U16),
                ("set_id", _U16), ("index", _U16), ("reserve", _I32),
                ("previous", _I32), ("next", _I32)]


class _Notification(c.Structure):
    _fields_ = [("size", _I32), ("name", c.c_char_p), ("disk", c.c_char_p),
                ("path", c.c_char_p), ("user", c.c_void_p), ("handle", _PTR),
                ("date", _U16), ("time", _U16), ("attributes", _U16),
                ("set_id", _U16), ("index", _U16), ("folder", _U16), ("error", _I32)]


class _Callbacks:
    def __init__(self, data: bytearray, sink):
        self.data = (c.c_ubyte * len(data)).from_buffer(data)
        self.size = len(data)
        self.sink = sink
        self.allocations = {}
        self.allocated = 0
        self.positions = {}
        self.next_handle = 2
        self.output = None
        self.info = None
        self.seen = False
        self.failure = None

    def fail(self, label):
        if self.failure is None:
            self.failure = label

    def guard(self, signature, method, sentinel, *, cleanup=False):
        # Exceptions must never escape through a C callback. Preserve the
        # first failure, but allow decoder cleanup to release its own handles.
        def invoke(*args):
            if self.failure is not None and not cleanup:
                return sentinel
            try:
                return method(*args)
            except BaseException:
                self.fail(method.__name__)
                return sentinel
        return signature(invoke)

    def allocate(self, count):
        size = max(1, count)
        if self.allocated + size > min(_MAX_SEEK, self.size + _DECODER_WORKING_BYTES):
            raise ValueError("Cabinet decoder allocation exceeds its private budget")
        buffer = c.create_string_buffer(size)
        pointer = c.addressof(buffer)
        self.allocations[pointer] = (buffer, size)
        self.allocated += size
        return pointer

    def free(self, pointer):
        if pointer:
            _, size = self.allocations.pop(pointer)
            self.allocated -= size

    def open_input(self, name, flags, _mode):
        # C runtime _O_RDONLY, _O_BINARY and read-only access hints. A spill
        # or continuation name, writable mode or any other path never opens.
        if name != _CAB or flags & ~(0x8000 | 0x80 | 0x20 | 0x10):
            raise ValueError("Cabinet decoder requested unavailable input")
        handle = self.next_handle
        self.next_handle += 1
        self.positions[handle] = 0
        return handle

    def read(self, handle, address, count):
        position = self.positions[handle]
        amount = min(count, self.size - position)
        if amount:
            if not address:
                raise ValueError("Cabinet decoder supplied no input buffer")
            c.memmove(address, c.addressof(self.data) + position, amount)
        self.positions[handle] += amount
        return amount

    def seek(self, handle, distance, whence):
        current = self.positions[handle]
        if whence == 0:
            position = distance
        elif whence == 1:
            position = current + distance
        elif whence == 2:
            position = self.size + distance
        else:
            raise ValueError("Invalid cabinet seek origin")
        if not 0 <= position <= self.size:
            raise ValueError("Cabinet seek is outside the selected stream")
        self.positions[handle] = position
        return position

    def write(self, handle, address, count):
        if handle != _OUTPUT or self.output is None or (count and not address):
            raise ValueError("Cabinet output is not the selected hash sink")
        # Check the exact member budget BEFORE copying from the native buffer.
        self.sink._require_write_count(count)
        # A decoder may supply arbitrary chunk boundaries; never allocate a
        # decoded member-sized buffer or persist its bytes.
        for offset in range(0, count, 65536):
            self.sink.write(c.string_at(address + offset, min(65536, count - offset)))
        return count

    def close(self, handle):
        if handle == _OUTPUT and self.output is not None:
            # Error-path PFNCLOSE is not the successful CLOSE_FILE_INFO
            # notification and must not finalize a member's digest.
            self.output = None
            self.fail("unfinished_output")
        else:
            del self.positions[handle]
        return 0

    def notify(self, kind, pointer):
        if kind == 5:  # fdintENUMERATE: never alter enumeration or skip files.
            return 0
        if kind == 0:  # fdintCABINET_INFO
            info = pointer.contents
            if (self.seen or self.info is None or info.name not in (None, b"")
                    or (info.set_id, info.index) != self.info):
                raise ValueError("Unexpected cabinet identity or continuation")
            self.seen = True
            return 0
        if kind == 2:  # fdintCOPY_FILE
            if not self.seen or self.output is not None:
                raise ValueError("Unexpected cabinet member notification")
            info = pointer.contents
            name = info.name.decode("ascii", "strict")
            self.sink.begin_member(name, info.size)
            self.output = name
            return _OUTPUT
        if kind == 3:  # fdintCLOSE_FILE_INFO
            info = pointer.contents
            if (self.output is None or info.handle != _OUTPUT
                    or info.name.decode("ascii", "strict") != self.output):
                raise ValueError("Unexpected cabinet member close")
            self.output = None
            # CAB date/time/attributes and run-after-extract indicator are
            # inert here. Only bytes and verified member identity enter proof.
            self.sink.end_member()
            return 1
        # fdintPARTIAL_FILE, fdintNEXT_CABINET and any unknown notice abort.
        raise ValueError("Cabinet continuation or unsupported notification")


def _decode(data: bytearray, expectation, sink):
    """Feed exactly one approved embedded stream through System32 FDI."""
    if os.name != "nt" or type(data) is not bytearray or not 0 < len(data) <= _MAX_SEEK:
        raise ValueError("Expected one bounded local Windows cabinet stream")
    state = _Callbacks(data, sink)

    # FDI's SDK declares DIAMONDAPI as C calling convention.
    api = c.CDLL("cabinet.dll", winmode=0x800)
    alloc_type = c.CFUNCTYPE(c.c_void_p, _U32)
    free_type = c.CFUNCTYPE(None, c.c_void_p)
    open_type = c.CFUNCTYPE(_PTR, c.c_char_p, _I32, _I32)
    read_type = c.CFUNCTYPE(_U32, _PTR, c.c_void_p, _U32)
    write_type = c.CFUNCTYPE(_U32, _PTR, c.c_void_p, _U32)
    close_type = c.CFUNCTYPE(_I32, _PTR)
    seek_type = c.CFUNCTYPE(_I32, _PTR, _I32, _I32)
    notify_type = c.CFUNCTYPE(_PTR, _I32, c.POINTER(_Notification))
    callbacks = (
        state.guard(alloc_type, state.allocate, None),
        state.guard(free_type, state.free, None, cleanup=True),
        state.guard(open_type, state.open_input, -1),
        state.guard(read_type, state.read, 0xffffffff),
        state.guard(write_type, state.write, 0xffffffff),
        state.guard(close_type, state.close, -1, cleanup=True),
        state.guard(seek_type, state.seek, -1),
    )
    notify = state.guard(notify_type, state.notify, -1)
    create = api.FDICreate
    create.argtypes = [alloc_type, free_type, open_type, read_type, write_type,
                       close_type, seek_type, _I32, c.POINTER(_Error)]
    create.restype = c.c_void_p
    is_cabinet = api.FDIIsCabinet
    is_cabinet.argtypes, is_cabinet.restype = [c.c_void_p, _PTR, c.POINTER(_Info)], _I32
    copy = api.FDICopy
    copy.argtypes = [c.c_void_p, c.c_char_p, c.c_char_p, _I32,
                     notify_type, c.c_void_p, c.c_void_p]
    copy.restype = _I32
    destroy = api.FDIDestroy
    destroy.argtypes, destroy.restype = [c.c_void_p], _I32

    error = _Error()
    context = create(*callbacks, -1, c.byref(error))  # cpuUNKNOWN
    def checked(result, stage):
        if not result or state.failure is not None:
            cause = state.failure or "native"
            raise ValueError(f"Windows cabinet {stage} refused ({cause}, code {error.operation})")
    if not context:
        checked(False, "creation")
    try:
        checked(context, "creation")
        # Use the maintained header reader, not a second cabinet parser.
        handle = state.open_input(_CAB, 0, 0)
        info = _Info()
        try:
            checked(is_cabinet(context, handle, c.byref(info)), "metadata")
        finally:
            state.close(handle)
        if (info.size != len(data) or info.files != len(expectation.members)
                or info.previous or info.next):
            raise ValueError("Cabinet byte length, member count or independence differs")
        state.info = (info.set_id, info.index)
        sink.begin_cabinet(expectation.name)
        checked(copy(context, _CAB, b"", 0, notify, None, None), "decode")
    finally:
        destroyed = destroy(context)
    checked(destroyed, "destruction")
    if (not state.seen or state.positions or state.output is not None
            or state.allocations or state.allocated):
        raise ValueError("Cabinet decoder did not settle its input/output or memory handles")
    sink.end_cabinet()

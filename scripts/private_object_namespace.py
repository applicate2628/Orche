"""Held private filesystem namespace and Windows object authority."""
from __future__ import annotations

from contextlib import contextmanager
import os
import stat
from pathlib import Path


def _close_windows_handle(handle: int, label: str) -> None:
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    if not kernel32.CloseHandle(wintypes.HANDLE(handle)):
        raise OSError(0, label, None, ctypes.get_last_error())


def _windows_file_information(handle: int):
    import ctypes
    from ctypes import wintypes

    class BY_HANDLE_FILE_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("dwFileAttributes", wintypes.DWORD),
            ("ftCreationTime", wintypes.FILETIME),
            ("ftLastAccessTime", wintypes.FILETIME),
            ("ftLastWriteTime", wintypes.FILETIME),
            ("dwVolumeSerialNumber", wintypes.DWORD),
            ("nFileSizeHigh", wintypes.DWORD),
            ("nFileSizeLow", wintypes.DWORD),
            ("nNumberOfLinks", wintypes.DWORD),
            ("nFileIndexHigh", wintypes.DWORD),
            ("nFileIndexLow", wintypes.DWORD),
        ]

    info = BY_HANDLE_FILE_INFORMATION()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetFileInformationByHandle.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(BY_HANDLE_FILE_INFORMATION),
    ]
    kernel32.GetFileInformationByHandle.restype = wintypes.BOOL
    if not kernel32.GetFileInformationByHandle(wintypes.HANDLE(handle), ctypes.byref(info)):
        raise OSError(ctypes.get_last_error(), "GetFileInformationByHandle")
    return info


def _metadata_is_reparse(metadata: os.stat_result) -> bool:
    attributes = getattr(metadata, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(reparse_flag and attributes & reparse_flag)


def reject_link(path: Path) -> None:
    metadata = path.lstat()
    if (
        stat.S_ISLNK(metadata.st_mode)
        or _metadata_is_reparse(metadata)
        or (hasattr(os.path, "isjunction") and os.path.isjunction(path))
    ):
        raise ValueError(f"'{path}' is a symlink/junction/reparse point; refusing to follow")


def validate_no_reparse_components(path: Path) -> None:
    if not path.is_absolute():
        raise ValueError(f"capture root '{path}' must be absolute")
    absolute = Path(os.path.abspath(path))
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current /= part
        if os.path.lexists(current):
            reject_link(current)


class _NativeMetadataNameAbsent(FileNotFoundError):
    """Only the status of the requested immediate native name."""


def _record_metadata_cleanup(primary: BaseException | None, release: BaseException, resource: str) -> bool:
    """Keep primary exception identity; a provisional absence cannot hide failed cleanup."""
    prefer_release = primary is None or isinstance(primary, _NativeMetadataNameAbsent)
    selected = release if prefer_release else primary
    storage = BaseException.__dict__["__dict__"].__get__(selected, BaseException)
    evidence = dict.get(storage, "_orche_peer_metadata_cleanup", ())
    if type(evidence) is not tuple:
        evidence = ()
    descriptor = OSError.__dict__.get("winerror")
    number = descriptor.__get__(release, OSError) if descriptor and isinstance(release, OSError) else None
    code = number if type(number) is int and 1 <= number <= 0xFFFFFFFF else None
    storage["_orche_peer_metadata_cleanup"] = evidence + ((resource, code),)
    # Notes from another owner are optional display only. Do not touch an
    # existing non-list notes slot or let it replace an original failure.
    if "__notes__" not in storage or type(dict.get(storage, "__notes__")) is list:
        BaseException.add_note(selected, "native metadata cleanup incomplete: " + resource)
    return prefer_release


def _metadata_status_error(operation: str, status: int) -> OSError:
    number = status & 0xFFFFFFFF
    error = OSError(f"{operation} status=0x{number:08x}")
    error._orche_peer_metadata_ntstatus = number
    return error


class WindowsPrivateObjectOwnerV1:
    """One Windows owner for protected current-user-only files and directories."""

    @staticmethod
    def current_user_security_descriptor():
        import ctypes
        from ctypes import wintypes

        TOKEN_QUERY = 0x0008
        TOKEN_USER_CLASS = 1

        class SID_AND_ATTRIBUTES(ctypes.Structure):
            _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]

        class TOKEN_USER(ctypes.Structure):
            _fields_ = [("User", SID_AND_ATTRIBUTES)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        advapi32.OpenProcessToken.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.HANDLE),
        ]
        advapi32.GetTokenInformation.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        advapi32.ConvertSidToStringSidW.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(wintypes.LPWSTR),
        ]
        advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wintypes.DWORD),
        ]
        for function in (
            advapi32.OpenProcessToken,
            advapi32.GetTokenInformation,
            advapi32.ConvertSidToStringSidW,
            advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW,
        ):
            function.restype = wintypes.BOOL
        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(
            kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)
        ):
            raise OSError(ctypes.get_last_error(), "OpenProcessToken")
        sid_text = wintypes.LPWSTR()
        try:
            size = wintypes.DWORD()
            advapi32.GetTokenInformation(
                token, TOKEN_USER_CLASS, None, 0, ctypes.byref(size)
            )
            if not size.value:
                raise OSError(ctypes.get_last_error(), "GetTokenInformation(size)")
            buffer = ctypes.create_string_buffer(size.value)
            if not advapi32.GetTokenInformation(
                token, TOKEN_USER_CLASS, buffer, size, ctypes.byref(size)
            ):
                raise OSError(ctypes.get_last_error(), "GetTokenInformation")
            token_user = ctypes.cast(buffer, ctypes.POINTER(TOKEN_USER)).contents
            if not advapi32.ConvertSidToStringSidW(
                token_user.User.Sid, ctypes.byref(sid_text)
            ):
                raise OSError(ctypes.get_last_error(), "ConvertSidToStringSidW")
            sid = sid_text.value
        finally:
            if sid_text:
                kernel32.LocalFree(sid_text)
            kernel32.CloseHandle(token)
        descriptor = ctypes.c_void_p()
        sddl = f"D:P(A;;FA;;;{sid})"
        if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl, 1, ctypes.byref(descriptor), None
        ):
            raise OSError(
                ctypes.get_last_error(),
                "ConvertStringSecurityDescriptorToSecurityDescriptorW",
            )
        try:
            rendered = wintypes.LPWSTR()
            try:
                render = advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW
                render.argtypes = [
                    ctypes.c_void_p,
                    wintypes.DWORD,
                    wintypes.DWORD,
                    ctypes.POINTER(wintypes.LPWSTR),
                    ctypes.POINTER(wintypes.DWORD),
                ]
                render.restype = wintypes.BOOL
                # Match actual readback, including Windows' well-known SID aliases.
                if not render(descriptor, 1, 0x00000004, ctypes.byref(rendered), None):
                    raise OSError(
                        ctypes.get_last_error(),
                        "ConvertSecurityDescriptorToStringSecurityDescriptorW",
                    )
                expected_sddl = rendered.value
                if not expected_sddl:
                    raise OSError("empty private object DACL")
                return descriptor, expected_sddl
            finally:
                if rendered:
                    kernel32.LocalFree(rendered)
        except BaseException:
            # Until successful return, the producer still owns the descriptor.
            kernel32.LocalFree(descriptor)
            raise

    @staticmethod
    def verify_handle_dacl(handle: int, expected_sddl: str) -> None:
        import ctypes
        from ctypes import wintypes

        DACL_SECURITY_INFORMATION = 0x00000004
        SE_FILE_OBJECT = 1
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        advapi32.GetSecurityInfo.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        advapi32.GetSecurityInfo.restype = wintypes.DWORD
        advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(wintypes.DWORD),
        ]
        advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = wintypes.BOOL
        descriptor = ctypes.c_void_p()
        dacl = ctypes.c_void_p()
        status = advapi32.GetSecurityInfo(
            wintypes.HANDLE(handle),
            SE_FILE_OBJECT,
            DACL_SECURITY_INFORMATION,
            None,
            None,
            ctypes.byref(dacl),
            None,
            ctypes.byref(descriptor),
        )
        if status != 0:
            raise OSError(status, "GetSecurityInfo")
        rendered = wintypes.LPWSTR()
        try:
            if not advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW(
                descriptor,
                1,
                DACL_SECURITY_INFORMATION,
                ctypes.byref(rendered),
                None,
            ):
                raise OSError(
                    ctypes.get_last_error(),
                    "ConvertSecurityDescriptorToStringSecurityDescriptorW",
                )
            if rendered.value != expected_sddl:
                raise OSError("private object DACL mismatch")
        finally:
            if rendered:
                kernel32.LocalFree(rendered)
            if descriptor:
                kernel32.LocalFree(descriptor)

    @classmethod
    def _open_verified_handle(
        cls,
        path: Path,
        *,
        directory: bool,
        share_delete: bool = True,
        write_dac: bool = False,
    ) -> int:
        import ctypes
        from ctypes import wintypes

        READ_CONTROL = 0x00020000
        WRITE_DAC = 0x00040000
        FILE_READ_ATTRIBUTES = 0x0080
        FILE_SHARE_READ = 0x00000001
        FILE_SHARE_WRITE = 0x00000002
        FILE_SHARE_DELETE = 0x00000004
        OPEN_EXISTING = 3
        FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
        FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
        INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        kernel32.CreateFileW.restype = wintypes.HANDLE
        flags = FILE_FLAG_OPEN_REPARSE_POINT | (
            FILE_FLAG_BACKUP_SEMANTICS if directory else 0
        )
        handle = kernel32.CreateFileW(
            str(path),
            READ_CONTROL
            | FILE_READ_ATTRIBUTES
            | 0x0001
            | (WRITE_DAC if write_dac else 0),
            FILE_SHARE_READ
            | FILE_SHARE_WRITE
            | (FILE_SHARE_DELETE if share_delete else 0),
            None,
            OPEN_EXISTING,
            flags,
            None,
        )
        if handle == INVALID_HANDLE_VALUE:
            raise OSError(ctypes.get_last_error(), "CreateFileW(private-object)")
        return int(handle)

    @classmethod
    def protect_handle_and_verify(cls, handle: int) -> None:
        import ctypes
        from ctypes import wintypes

        DACL_SECURITY_INFORMATION = 0x00000004
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        ntdll = ctypes.WinDLL("ntdll")
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        descriptor, expected_sddl = cls.current_user_security_descriptor()
        ntdll.NtSetSecurityObject.argtypes = [
            wintypes.HANDLE,
            wintypes.ULONG,
            ctypes.c_void_p,
        ]
        ntdll.NtSetSecurityObject.restype = ctypes.c_long
        try:
            status = ntdll.NtSetSecurityObject(
                wintypes.HANDLE(handle),
                DACL_SECURITY_INFORMATION,
                descriptor,
            )
            if status < 0:
                raise OSError(
                    f"NtSetSecurityObject status=0x{status & 0xFFFFFFFF:08x}"
                )
            cls.verify_handle_dacl(handle, expected_sddl)
        finally:
            if descriptor:
                kernel32.LocalFree(descriptor)

    @classmethod
    def protect_and_verify(cls, path: Path, *, directory: bool) -> None:
        import ctypes
        from ctypes import wintypes

        validate_no_reparse_components(path)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = cls._open_verified_handle(
            path, directory=directory, write_dac=True
        )
        try:
            cls.protect_handle_and_verify(handle)
        finally:
            kernel32.CloseHandle(wintypes.HANDLE(handle))

    @classmethod
    def verify_existing(cls, path: Path, *, directory: bool) -> None:
        import ctypes
        from ctypes import wintypes

        validate_no_reparse_components(path)
        metadata = path.lstat()
        if (
            stat.S_ISLNK(metadata.st_mode)
            or _metadata_is_reparse(metadata)
            or (directory and not stat.S_ISDIR(metadata.st_mode))
            or (not directory and not stat.S_ISREG(metadata.st_mode))
        ):
            raise OSError("private object type")
        descriptor, expected_sddl = cls.current_user_security_descriptor()
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        try:
            handle = cls._open_verified_handle(path, directory=directory)
            primary = None
            try:
                cls.verify_handle_dacl(handle, expected_sddl)
            except BaseException as failure:
                primary = failure
                raise
            finally:
                if not kernel32.CloseHandle(wintypes.HANDLE(handle)):
                    release = OSError(ctypes.get_last_error(), "CloseHandle(private-object-verification)")
                    if primary is None:
                        raise release
                    primary.add_note(str(release))
        finally:
            if descriptor:
                kernel32.LocalFree(descriptor)

    @classmethod
    def ensure_directory(cls, path: Path) -> None:
        if path.exists():
            cls.verify_existing(path, directory=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.mkdir()
        try:
            cls.protect_and_verify(path, directory=True)
        except BaseException:
            try:
                path.rmdir()
            except OSError:
                pass
            raise

    @staticmethod
    def reject_named_streams(path: Path) -> None:
        import ctypes
        from ctypes import wintypes

        FindStreamInfoStandard = 0
        ERROR_HANDLE_EOF = 38
        INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

        class WIN32_FIND_STREAM_DATA(ctypes.Structure):
            _fields_ = [
                ("StreamSize", ctypes.c_longlong),
                ("cStreamName", wintypes.WCHAR * 296),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.FindFirstStreamW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.POINTER(WIN32_FIND_STREAM_DATA),
            wintypes.DWORD,
        ]
        kernel32.FindFirstStreamW.restype = wintypes.HANDLE
        kernel32.FindNextStreamW.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(WIN32_FIND_STREAM_DATA),
        ]
        kernel32.FindNextStreamW.restype = wintypes.BOOL
        kernel32.FindClose.argtypes = [wintypes.HANDLE]
        data = WIN32_FIND_STREAM_DATA()
        handle = kernel32.FindFirstStreamW(
            str(path), FindStreamInfoStandard, ctypes.byref(data), 0
        )
        if handle == INVALID_HANDLE_VALUE:
            error = ctypes.get_last_error()
            if error == ERROR_HANDLE_EOF:
                return
            raise OSError(error, "FindFirstStreamW")
        try:
            while True:
                if data.cStreamName != "::$DATA":
                    raise OSError("named stream present")
                if not kernel32.FindNextStreamW(handle, ctypes.byref(data)):
                    error = ctypes.get_last_error()
                    if error != ERROR_HANDLE_EOF:
                        raise OSError(error, "FindNextStreamW")
                    break
        finally:
            kernel32.FindClose(handle)

    @classmethod
    def open_metadata_relative(cls, parent: int, name: str) -> int:
        """Open one existing child entry for attributes, without traversing or recalling it.

        The caller supplies an already held and admitted directory handle and
        owns the returned handle. Only native NAME_NOT_FOUND is translated to
        the missing-name result; other observation failures remain errors.
        """
        return cls.open_relative(
            parent, name, directory=False, create=False,
            missing_is_absent=True, _metadata_only=True,
        )

    @classmethod
    def hold_metadata_relative(cls, parent: int, name: str):
        """Hold the immediate metadata entry; yield None only for a missing name."""
        if not isinstance(parent, int) or parent <= 0:
            raise ValueError("metadata observation requires a held directory")
        return cls._hold_metadata(parent, name)

    @classmethod
    def hold_metadata_absolute(cls, path: Path):
        """Hold an already admitted absolute anchor without following its final entry."""
        return cls._hold_metadata(None, str(path))

    @classmethod
    @contextmanager
    def _hold_metadata(cls, parent: int | None, name: str):
        from ctypes import wintypes

        # Establish ownership of the native output slot before the call. Do
        # not wait for the returned Python integer to register cleanup.
        slot = wintypes.HANDLE()
        primary = None
        try:
            try:
                child = cls.open_relative(
                    parent, name, directory=False, create=False,
                    missing_is_absent=True, _metadata_only=True, _metadata_slot=slot,
                    _metadata_absolute=parent is None,
                )
            except _NativeMetadataNameAbsent:
                if slot.value is not None:
                    raise
                child = None
            yield child
        except BaseException as failure:
            primary = failure
            raise
        finally:
            handle = slot.value
            if handle is not None:
                slot.value = None
                try:
                    _close_windows_handle(handle, "metadata observation close failed")
                except BaseException as release:
                    if _record_metadata_cleanup(primary, release, "file-handle"):
                        raise

    @staticmethod
    def open_relative(
        parent: int, name: str, *, directory: bool, create: bool,
        security_descriptor: int | None = None,
        read_control: bool = False, collision_path: Path | None = None,
        missing_is_absent: bool = False,
        read_only: bool = False,
        _metadata_only: bool = False,
        _metadata_slot=None,
        _metadata_absolute: bool = False,
        _fixture_read_slot=None,
        _new_private_receipt: bool = False,
        _new_private_original_nonce: str | None = None,
        _receiver_pending_directory: bool = False,
    ) -> int:
        """Root-relative native operation; read-only is for existing objects only."""
        if _receiver_pending_directory:
            import re
            if (not directory or create or not read_only or _metadata_only or
                    not isinstance(parent, int) or parent <= 0 or
                    not re.fullmatch(r"\.orche-receive-[0-9a-f]{64}", name)):
                raise ValueError("receiver promotion requires its fixed existing pending directory")
        if _new_private_receipt:
            import re
            if _new_private_original_nonce is None:
                receipt_name = name == ".writing" or re.fullmatch(r"[0-9a-f]{32}[.]json", name)
            else:
                receipt_name = (type(_new_private_original_nonce) is str
                                and re.fullmatch(r"[0-9a-f]{32}", _new_private_original_nonce)
                                and name == _new_private_original_nonce + ".original.json")
            if (directory or not create or security_descriptor is None or not read_control or read_only
                    or _metadata_only or not receipt_name):
                raise ValueError("receipt disposition requires a newly created private receipt")
        elif _new_private_original_nonce is not None:
            raise ValueError("private original requires its fresh receipt operation")
        if _metadata_slot is not None and (not _metadata_only or _metadata_slot.value is not None):
            raise ValueError("native output slot requires an unowned metadata-only observation")
        if _fixture_read_slot is not None and (
            _fixture_read_slot.value is not None or not read_only or not read_control or create
            or _metadata_only or _metadata_slot is not None or _metadata_absolute
            or _new_private_receipt or _receiver_pending_directory or security_descriptor is not None
            or collision_path is not None or missing_is_absent
            or not isinstance(parent, int) or parent <= 0
            or not isinstance(name, str) or name in {"", ".", ".."}
            or any(char in name for char in ("/", chr(92), ":", chr(0)))
        ):
            raise ValueError("fixture read slot requires a held directory and one existing read-only child")
        if _metadata_absolute and (
            not _metadata_only or _metadata_slot is None or parent is not None
            or not isinstance(name, str) or "\0" in name or not Path(name).is_absolute()
        ):
            raise ValueError("absolute metadata observation requires an admitted absolute path and owned slot")
        if _metadata_only:
            if not _metadata_absolute and (not isinstance(parent, int) or parent <= 0):
                raise ValueError("metadata observation requires a held directory")
            if not _metadata_absolute and (
                not isinstance(name, str)
                or name in {"", ".", ".."}
                or any(char in name for char in ("/", "\\", ":", "\0"))
            ):
                raise ValueError("metadata observation requires one immediate child name")
            if create or read_control or security_descriptor is not None or collision_path is not None:
                raise ValueError("metadata-only observation cannot request creation or security access")
        if read_only and create:
            raise ValueError("read-only relative open cannot create objects")
        name_bytes = 0 if _metadata_absolute else len(name.encode('utf-16-le'))
        # UNICODE_STRING carries lengths in 16-bit fields, including buffer space for NUL.
        if name_bytes + 2 > 0xFFFF:
            raise ValueError('name does not fit the native Unicode representation')
        import ctypes
        from ctypes import wintypes
        GENERIC_READ = 0x80000000
        GENERIC_WRITE = 0x40000000
        FILE_READ_ATTRIBUTES = 0x0080
        FILE_LIST_DIRECTORY = 0x0001
        SYNCHRONIZE = 0x00100000
        FILE_SHARE_READ = 0x00000001
        FILE_SHARE_WRITE = 0x00000002
        FILE_ATTRIBUTE_NORMAL = 0x00000080
        OBJ_CASE_INSENSITIVE = 0x00000040
        FILE_OPEN = 1
        FILE_CREATE = 2
        FILE_DIRECTORY_FILE = 0x00000001
        FILE_WRITE_THROUGH = 0x00000002
        FILE_SYNCHRONOUS_IO_NONALERT = 0x00000020
        FILE_NON_DIRECTORY_FILE = 0x00000040
        FILE_OPEN_REPARSE_POINT = 0x00200000
        FILE_OPEN_NO_RECALL = 0x00400000
        STATUS_OBJECT_NAME_COLLISION = ctypes.c_long(0xC0000035).value

        class UNICODE_STRING(ctypes.Structure):
            _fields_ = [
                ("Length", wintypes.USHORT),
                ("MaximumLength", wintypes.USHORT),
                ("Buffer", wintypes.LPWSTR),
            ]
        class OBJECT_ATTRIBUTES(ctypes.Structure):
            _fields_ = [
                ("Length", wintypes.ULONG),
                ("RootDirectory", wintypes.HANDLE),
                ("ObjectName", ctypes.POINTER(UNICODE_STRING)),
                ("Attributes", wintypes.ULONG),
                ("SecurityDescriptor", ctypes.c_void_p),
                ("SecurityQualityOfService", ctypes.c_void_p),
            ]
        class IO_STATUS_BLOCK(ctypes.Structure):
            _fields_ = [
                ("Status", ctypes.c_longlong),
                ("Information", ctypes.c_size_t),
            ]

        ntdll = ctypes.WinDLL("ntdll")
        ntdll.NtCreateFile.argtypes = [
            ctypes.POINTER(wintypes.HANDLE),
            wintypes.DWORD,
            ctypes.POINTER(OBJECT_ATTRIBUTES),
            ctypes.POINTER(IO_STATUS_BLOCK),
            ctypes.c_void_p,
            wintypes.ULONG,
            wintypes.ULONG,
            wintypes.ULONG,
            wintypes.ULONG,
            ctypes.c_void_p,
            wintypes.ULONG,
        ]
        ntdll.NtCreateFile.restype = ctypes.c_long

        converted_name = UNICODE_STRING()
        free_name = None
        primary = None
        try:
            if _metadata_absolute:
                convert = ntdll.RtlDosPathNameToNtPathName_U_WithStatus
                convert.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(UNICODE_STRING),
                                    ctypes.c_void_p, ctypes.c_void_p)
                convert.restype = ctypes.c_long
                free_name = ntdll.RtlFreeUnicodeString
                free_name.argtypes = (ctypes.POINTER(UNICODE_STRING),)
                free_name.restype = None
                mapped = convert(name, ctypes.byref(converted_name), None, None)
                if mapped < 0:
                    raise _metadata_status_error("DOS path conversion", mapped)
                object_name = converted_name
            else:
                buffer = ctypes.create_unicode_buffer(name, name_bytes // 2 + 1)
                object_name = UNICODE_STRING(
                    name_bytes, name_bytes + 2, ctypes.cast(buffer, wintypes.LPWSTR),
                )
            attributes = OBJECT_ATTRIBUTES(
                ctypes.sizeof(OBJECT_ATTRIBUTES),
                wintypes.HANDLE(parent),
                ctypes.pointer(object_name),
                OBJ_CASE_INSENSITIVE,
                security_descriptor,
                None,
            )
            io_status = IO_STATUS_BLOCK()
            opened = (_metadata_slot if _metadata_slot is not None else
                      _fixture_read_slot if _fixture_read_slot is not None else wintypes.HANDLE())
            options = FILE_OPEN_REPARSE_POINT | FILE_SYNCHRONOUS_IO_NONALERT | (
                FILE_DIRECTORY_FILE if directory else FILE_NON_DIRECTORY_FILE | (0 if read_only else FILE_WRITE_THROUGH)
            )
            desired = (
                FILE_READ_ATTRIBUTES | SYNCHRONIZE | (FILE_LIST_DIRECTORY if read_only else 0)
                if directory
                else GENERIC_READ | SYNCHRONIZE | (0 if read_only else GENERIC_WRITE)
            )
            if _new_private_receipt or _receiver_pending_directory:
                # DELETE only for an explicitly selected receipt or fixed pending directory.
                desired |= 0x00010000
            if read_control:
                desired |= 0x00020000
            share = FILE_SHARE_READ | FILE_SHARE_WRITE if directory else 0
            if _metadata_only:
                # Synchronize is required for the synchronous open; no data,
                # enumeration, security descriptor or write access is requested.
                options = FILE_OPEN_REPARSE_POINT | FILE_OPEN_NO_RECALL | FILE_SYNCHRONOUS_IO_NONALERT
                desired = FILE_READ_ATTRIBUTES | SYNCHRONIZE
                share = FILE_SHARE_READ | FILE_SHARE_WRITE
            status = ntdll.NtCreateFile(
                ctypes.byref(opened),
                desired,
                ctypes.byref(attributes),
                ctypes.byref(io_status),
                None,
                FILE_ATTRIBUTE_NORMAL,
                share,
                FILE_CREATE if create else FILE_OPEN,
                options,
                None,
                0,
            )
            if status < 0:
                if status == STATUS_OBJECT_NAME_COLLISION:
                    raise FileExistsError(183, "NtCreateFile(receipt)", str(collision_path) if collision_path is not None else None)
                code = status & 0xFFFFFFFF
                if missing_is_absent and (code == 0xC0000034 or (_metadata_absolute and code == 0xC000003A)):
                    error_type = _NativeMetadataNameAbsent if _metadata_only else FileNotFoundError
                    raise error_type(2, f"NtCreateFile status=0x{code:08x}")
                if _metadata_only:
                    raise _metadata_status_error("NtCreateFile", status)
                raise OSError(f"NtCreateFile status=0x{code:08x}")
            return int(opened.value)
        except BaseException as failure:
            primary = failure
            raise
        finally:
            # The converter owns this buffer, not the file slot. A failure
            # before it is released must not replace a classified open failure.
            if free_name is not None and ctypes.c_void_p.from_buffer(
                converted_name, UNICODE_STRING.Buffer.offset
            ).value:
                try:
                    free_name(ctypes.byref(converted_name))
                except BaseException as release:
                    if _record_metadata_cleanup(primary, release, "name-buffer"):
                        raise


def _publish_received_directory(handle: int, parent: int, candidate_id: str) -> None:
    """Move the held receiver-owned pending directory to its fixed CID leaf.

    The distribution owner selects and holds both objects and authenticates its
    operation independently. This is not a path-based rename or owner issuer.
    """
    import ctypes
    from ctypes import wintypes
    import re

    if (not isinstance(handle, int) or handle <= 0 or
            not isinstance(parent, int) or parent <= 0 or
            not re.fullmatch(r"[0-9a-f]{64}", candidate_id)):
        raise ValueError("receiver promotion requires its bound objects and candidate identity")

    class RenameInfo(ctypes.Structure):
        _fields_ = [("flags", wintypes.ULONG), ("root", wintypes.HANDLE),
                    ("bytes", wintypes.ULONG), ("first", wintypes.WCHAR * 1)]

    class IoStatus(ctypes.Structure):
        _fields_ = [("status", ctypes.c_void_p), ("information", ctypes.c_size_t)]

    name = candidate_id.encode("utf-16-le")
    buffer = ctypes.create_string_buffer(max(ctypes.sizeof(RenameInfo), RenameInfo.first.offset + len(name) + 2))
    request = RenameInfo.from_buffer(buffer)
    request.flags = 0  # FileRenameInformation no replacement
    request.root = parent
    request.bytes = len(name)
    ctypes.memmove(ctypes.addressof(buffer) + RenameInfo.first.offset, name, len(name))
    nt = ctypes.WinDLL("ntdll")
    rename = nt.NtSetInformationFile
    rename.argtypes = [wintypes.HANDLE, ctypes.POINTER(IoStatus), ctypes.c_void_p,
                       wintypes.ULONG, ctypes.c_int]
    rename.restype = wintypes.LONG
    status = IoStatus()
    result = rename(handle, ctypes.byref(status), buffer, len(buffer), 10)
    if result != 0:
        convert = nt.RtlNtStatusToDosError
        convert.argtypes, convert.restype = [wintypes.LONG], wintypes.ULONG
        raise ctypes.WinError(convert(result))


class _CaptureNamespaceBinding:
    """Capture-owned namespace applicability and retained native bindings."""

    def __init__(self, *, existing_only: bool = False) -> None:
        self.existing_only = existing_only
        self.root: Path | None = None
        self.entries: list[tuple[Path, int, object]] = []
        self.resources: list[int] = []
        self._uncertain_closes: set[tuple[bool, int]] = set()
        self._closed_resources: set[tuple[bool, int]] = set()
        self._close_issues: tuple[str, ...] = ()

    @staticmethod
    def _posix_authority(metadata: list[os.stat_result], *, final: bool) -> None:
        effective = os.geteuid()
        protected = False
        sticky_parent = False
        for current in metadata:
            mode = stat.S_IMODE(current.st_mode)
            if not stat.S_ISDIR(current.st_mode) or _metadata_is_reparse(current):
                raise OSError("capture namespace type unavailable")
            if not protected:
                if sticky_parent:
                    if current.st_uid != effective or mode & 0o022:
                        raise OSError("capture sticky transition is not owner-controlled")
                    sticky_parent = False
                elif current.st_uid not in {0, effective}:
                    raise OSError("capture namespace owner unavailable")
                elif mode & 0o022:
                    if current.st_uid == 0 and mode & stat.S_ISVTX:
                        sticky_parent = True
                    else:
                        raise OSError("capture namespace is exposed and writable")
                if current.st_uid == effective and not mode & 0o033:
                    protected = True
        if final and (
            not metadata or sticky_parent or metadata[-1].st_uid != effective
            or stat.S_IMODE(metadata[-1].st_mode) & 0o022
        ):
            raise OSError("capture root must be owner-controlled")

    @staticmethod
    def _windows_identity(handle: int) -> tuple[int, int, int]:
        info = _windows_file_information(handle)
        if not info.dwFileAttributes & 0x10 or info.dwFileAttributes & 0x400:
            raise OSError("capture namespace native type unavailable")
        return (info.dwVolumeSerialNumber, info.nFileIndexHigh, info.nFileIndexLow)

    @staticmethod
    def _close_windows(handle: int) -> None:
        _close_windows_handle(handle, "capture binding close failed")

    def _close_resource(self, resource: int, *, native: bool) -> None:
        key = (native, resource)
        if key in self._closed_resources:
            return
        if key in self._uncertain_closes:
            raise OSError("capture resource close effect unknown")
        self._uncertain_closes.add(key)
        if native:
            self._close_windows(resource)
        else:
            os.close(resource)
        self._closed_resources.add(key)
        self._uncertain_closes.discard(key)

    def _forget_closed_resource(self, resource: int, *, native: bool) -> None:
        # Consumers detach the observed-closed reference before acknowledgement.
        self._closed_resources.discard((native, resource))

    def close(self) -> tuple[str, ...]:
        issues: list[str] = []
        interruption: BaseException | None = None
        for resource in reversed(tuple(self.resources)):
            native = os.name == "nt"
            if (native, resource) in self._uncertain_closes:
                issues.append("capture-binding-close-effect-unknown")
                continue
            closed = False
            try:
                self._close_resource(resource, native=native)
                closed = True
                self.resources.remove(resource)
                self._forget_closed_resource(resource, native=native)
            except BaseException as failure:
                if closed or (native, resource) in self._closed_resources:
                    issues.append("capture-binding-close-bookkeeping-failed")
                else:
                    issues.extend(("capture-binding-close-failed", "capture-binding-close-effect-unknown"))
                if not isinstance(failure, Exception) and interruption is None:
                    interruption = failure
        if self._uncertain_closes:
            issues.append("capture-binding-close-effect-unknown")
        if self._closed_resources:
            issues.append("capture-binding-close-bookkeeping-failed")
        if not self.resources and not self._uncertain_closes and not self._closed_resources:
            self.entries.clear()
        self._close_issues = tuple(issues)
        if interruption is not None:
            raise interruption
        return self._close_issues

    def acquire(self, root: Path) -> None:
        if self.resources or self.root is not None:
            raise ValueError("capture namespace already acquired")
        self.root = root
        validate_no_reparse_components(root)
        if os.name == "nt":
            self._acquire_windows(root)
        else:
            self._acquire_posix(root)
        self.validate()

    def _acquire_posix(self, root: Path) -> None:
        required = (os.open, os.stat, os.mkdir, os.rmdir, os.unlink)
        if (
            any(operation not in os.supports_dir_fd for operation in required)
            or not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY")
        ):
            raise OSError("capture namespace descriptor capability unavailable")
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
        current = Path(root.anchor)
        anchor = os.open(current, flags)
        self.resources.append(anchor)
        self.entries.append((current, anchor, os.fstat(anchor)))
        self._posix_authority([entry[2] for entry in self.entries], final=False)
        for name in root.parts[1:]:
            parent = self.entries[-1][1]
            self.validate(final=False)
            try:
                opened = os.open(name, flags, dir_fd=parent)
            except FileNotFoundError:
                if self.existing_only:
                    raise
                try:
                    os.mkdir(name, 0o700, dir_fd=parent)
                except FileExistsError:
                    pass  # A concurrent root ensure is verified by the same open.
                opened = os.open(name, flags, dir_fd=parent)
            self.resources.append(opened)
            current /= name
            self.entries.append((current, opened, os.fstat(opened)))
            self._posix_authority([entry[2] for entry in self.entries], final=False)

    def _acquire_windows(self, root: Path) -> None:
        import ctypes
        current = Path(root.anchor)
        opened = WindowsPrivateObjectOwnerV1._open_verified_handle(
            current, directory=True, share_delete=False
        )
        self.resources.append(opened)
        self.entries.append((current, opened, self._windows_identity(opened)))
        for name in root.parts[1:]:
            self.validate(final=False)
            parent = self.entries[-1][1]
            try:
                opened = WindowsPrivateObjectOwnerV1.open_relative(
                    parent, name, directory=True, create=False, missing_is_absent=True
                )
            except FileNotFoundError:
                if self.existing_only:
                    raise
                descriptor, expected_sddl = WindowsPrivateObjectOwnerV1.current_user_security_descriptor()
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.LocalFree.argtypes = [ctypes.c_void_p]
                try:
                    try:
                        opened = WindowsPrivateObjectOwnerV1.open_relative(
                            parent, name, directory=True, create=True,
                            security_descriptor=descriptor, read_control=True,
                        )
                    except FileExistsError:
                        opened = WindowsPrivateObjectOwnerV1.open_relative(
                            parent, name, directory=True, create=False
                        )
                    else:
                        self.resources.append(opened)
                        WindowsPrivateObjectOwnerV1.verify_handle_dacl(opened, expected_sddl)
                        opened = None
                finally:
                    kernel32.LocalFree(descriptor)
                if opened is None:
                    opened = self.resources[-1]
                else:
                    self.resources.append(opened)
            else:
                self.resources.append(opened)
            current /= name
            self.entries.append((current, opened, self._windows_identity(opened)))

    @property
    def root_resource(self) -> int:
        if not self.entries or self.root is None or self.entries[-1][0] != self.root:
            raise OSError("capture root binding unavailable")
        return self.entries[-1][1]

    def validate(self, *, final: bool = True) -> None:
        if self._uncertain_closes or self._closed_resources:
            raise OSError("capture namespace close incomplete")
        if not self.entries:
            raise OSError("capture namespace binding unavailable")
        metadata: list[os.stat_result] = []
        for index, (path, resource, identity) in enumerate(self.entries):
            if os.name == "nt":
                current = WindowsPrivateObjectOwnerV1._open_verified_handle(
                    path, directory=True, share_delete=False
                )
                self.resources.append(current)
                primary: BaseException | None = None
                try:
                    if self._windows_identity(current) != identity or self._windows_identity(resource) != identity:
                        raise OSError("capture root identity changed")
                except BaseException as failure:
                    primary = failure
                    raise
                finally:
                    try:
                        self._close_resource(current, native=True)
                        self.resources.remove(current)
                        self._forget_closed_resource(current, native=True)
                    except BaseException:
                        if primary is None:
                            raise
                        primary.add_note("capture binding close incomplete")
            else:
                held = os.fstat(resource)
                current = (
                    os.stat(path.name, dir_fd=self.entries[index - 1][1], follow_symlinks=False)
                    if index else os.stat(path, follow_symlinks=False)
                )
                if (
                    (current.st_dev, current.st_ino) != (identity.st_dev, identity.st_ino)
                    or (held.st_dev, held.st_ino) != (identity.st_dev, identity.st_ino)
                ):
                    raise OSError("capture root identity changed")
                metadata.append(current)
        if os.name != "nt":
            self._posix_authority(metadata, final=final)


def publication_blob_stage_owner(root: Path | None = None):
    """Stage files remain anonymous or delete-on-close in this private namespace."""
    return publication_private_namespace(
        Path.home() / ".orche" / "publication-stage" if root is None else root
    )


@contextmanager
def _publication_private_namespace_binding(root: Path, *, existing_only: bool = False):
    """The existing private namespace lifecycle, with its native binding held."""
    root = Path(root)
    binding = _CaptureNamespaceBinding(existing_only=True) if existing_only else _CaptureNamespaceBinding()

    def validate_private() -> None:
        binding.validate()
        if os.name == "nt":
            WindowsPrivateObjectOwnerV1.verify_existing(root, directory=True)
        else:
            leaf = os.fstat(binding.root_resource)
            if leaf.st_uid != os.geteuid() or stat.S_IMODE(leaf.st_mode) & 0o077:
                raise OSError("publication stage must be private to the current user")

    primary = None
    try:
        binding.acquire(root)
        validate_private()
        yield binding
        validate_private()
    except BaseException as failure:
        primary = failure
        raise
    finally:
        try:
            issues = binding.close()
        except BaseException:
            if primary is None:
                raise
            primary.add_note("publication stage namespace close incomplete")
        else:
            if issues:
                if primary is None:
                    raise OSError("publication stage namespace close incomplete")
                primary.add_note("publication stage namespace close incomplete")


@contextmanager
def publication_private_namespace(root: Path, *, existing_only: bool = False):
    """Hold and revalidate a dedicated, current-user-only local namespace."""
    root = Path(root)
    with _publication_private_namespace_binding(root, existing_only=existing_only):
        yield root


def _verified_current_windows_owner(handle):
    """Compare the held object's actual owner to the SID in our private descriptor."""
    import ctypes
    from ctypes import wintypes
    owner = ctypes.c_void_p()
    reference, _ = WindowsPrivateObjectOwnerV1.current_user_security_descriptor()
    actual, acl, ace = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    present, defaulted = wintypes.BOOL(), wintypes.BOOL()
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    try:
        if not adv.GetSecurityDescriptorDacl(reference, ctypes.byref(present), ctypes.byref(acl), ctypes.byref(defaulted)):
            return False
        if not present or not acl or not adv.GetAce(acl, 0, ctypes.byref(ace)):
            return False
        # Our reference contains one kernel-constructed ACCESS_ALLOWED_ACE:
        # ACE_HEADER (4 bytes), ACCESS_MASK (4), then its in-place SID.
        if adv.GetSecurityInfo(wintypes.HANDLE(handle), 1, 1, ctypes.byref(owner), None,
                               None, None, ctypes.byref(actual)) or not owner:
            return False
        return bool(adv.EqualSid(owner, ctypes.c_void_p(ace.value + 8)))
    finally:
        if actual:
            kernel.LocalFree(actual)
        kernel.LocalFree(reference)


def _history_receipt_workspace(workspace, repo):
    """The explicit non-synced base selects storage, never operator authority."""
    import re
    import sys
    workspace, repo = Path(workspace), Path(repo)
    if (not workspace.is_absolute() or workspace == workspace.parent or ".." in workspace.parts
            or not repo.is_absolute() or workspace.is_relative_to(repo)):
        return False
    validate_no_reparse_components(workspace)
    info = workspace.lstat()
    if not stat.S_ISDIR(info.st_mode):
        return False
    for parent in (workspace, *workspace.parents):
        if os.path.lexists(parent / ".git") or ((parent / "HEAD").is_file() and (parent / "objects").is_dir()):
            return False
        if getattr(parent.stat(), "st_file_attributes", 0) & (0x1000 | 0x40000 | 0x400000):
            return False  # offline/recall-on-open/recall-on-access
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        if not re.fullmatch(r"[A-Za-z]:", workspace.drive) or any(
                ":" in part or part[-1:] in (".", " ") or os.path.isreserved(part) for part in workspace.parts[1:]):
            return False
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        device = ctypes.create_unicode_buffer(1024)
        if (kernel.GetDriveTypeW(workspace.anchor) != 3
                or not kernel.QueryDosDeviceW(workspace.drive, device, len(device))
                or not device.value.casefold().startswith(chr(92) + "device" + chr(92))
                or chr(92) in device.value[8:] or not device.value[8:]):
            return False
        handle = WindowsPrivateObjectOwnerV1._open_verified_handle(workspace, directory=True, share_delete=False)
        try:
            return _verified_current_windows_owner(handle)
        finally:
            _close_windows_handle(handle, "CloseHandle(receipt workspace)")
    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o022:
        return False
    if hasattr(os, "ST_LOCAL"):
        return bool(os.statvfs(workspace).f_flag & os.ST_LOCAL)
    if sys.platform.startswith("linux"):
        # Reject network/unrecognized mounts rather than assuming any absolute path is local.
        selected = (0, "")
        with open("/proc/self/mountinfo", encoding="utf-8", errors="surrogateescape") as mounts:
            for row in mounts:
                left, right = row.rstrip().split(" - ", 1)
                where = re.sub(re.escape(chr(92)) + r"([0-7]{3})", lambda m: chr(int(m[1], 8)), left.split()[4])
                if workspace.is_relative_to(where) and len(where) > selected[0]:
                    selected = (len(where), right.split()[0])
        return selected[1] in {"ext2", "ext3", "ext4", "btrfs", "xfs", "zfs", "tmpfs", "f2fs"}
    return False


def _release_fixture_read_exact(stream, expected_size, chunk_bytes, deadline):
    """Digest-only bounded default-stream read and EOF proof."""
    import hashlib
    import time
    if type(expected_size) is not int or expected_size < 0 or type(chunk_bytes) is not int or chunk_bytes <= 0:
        raise ValueError("release fixture byte bounds")
    digest = hashlib.sha256()
    remaining = expected_size
    while remaining:
        if time.monotonic() >= deadline:
            raise OSError("release fixture deadline")
        requested = min(remaining, chunk_bytes)
        chunk = stream.read(requested)
        if type(chunk) is not bytes or len(chunk) != requested:
            raise OSError("release fixture incomplete bounded read")
        digest.update(chunk)
        remaining -= requested
    if time.monotonic() >= deadline or stream.read(1) != b"":
        raise OSError("release fixture EOF unavailable")
    if time.monotonic() >= deadline:
        raise OSError("release fixture deadline")
    return digest.hexdigest()


def _release_fixture_snapshot(info, generation, expected_size):
    attrs = info.dwFileAttributes
    # Ordinary selected default-stream data only. The pre-open observation
    # must exclude directories, devices, reparse and offline/recall objects.
    if attrs & (0x10 | 0x40 | 0x400 | 0x1000 | 0x40000 | 0x400000) or info.nNumberOfLinks != 1:
        raise OSError("release fixture ordinary leaf unavailable")
    identity = (info.dwVolumeSerialNumber, (info.nFileIndexHigh << 32) | info.nFileIndexLow,
                (info.ftCreationTime.dwHighDateTime << 32) | info.ftCreationTime.dwLowDateTime)
    size = (info.nFileSizeHigh << 32) | info.nFileSizeLow
    if identity != generation or size != expected_size:
        raise OSError("release fixture selected generation mismatch")
    # Compare the same native view throughout. Access time can change on read.
    last_write = (info.ftLastWriteTime.dwHighDateTime << 32) | info.ftLastWriteTime.dwLowDateTime
    return identity, size, attrs, info.nNumberOfLinks, last_write


@contextmanager
def _release_fixture_output_slot(resource):
    """Own a native output slot before acquisition; never transfer the result."""
    from ctypes import wintypes
    slot = wintypes.HANDLE()
    primary = None
    try:
        yield slot
    except BaseException as failure:
        primary = failure
        raise
    finally:
        handle = slot.value
        if handle is not None:
            try:
                _close_windows_handle(handle, "CloseHandle(" + resource + ")")
            except BaseException as release:
                if _record_metadata_cleanup(primary, release, resource):
                    raise
            finally:
                # Close is attempted only by this slot. An uncertain close is
                # reported, never repeated on a possibly reused native value.
                slot.value = None


class _ReleaseFixtureBorrowedReader:
    """Synchronous bounded disk reads; the native output slot owns the handle."""

    def __init__(self, slot, size, chunk_bytes):
        import ctypes
        from ctypes import wintypes
        self._ctypes = ctypes
        self._wintypes = wintypes
        self._slot = slot
        self._native = slot.value
        self._handle = wintypes.HANDLE(self._native)
        self._active = True
        self._size = size
        self._position = 0
        self._chunk_bytes = chunk_bytes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self._type = kernel.GetFileType
        self._type.argtypes = [wintypes.HANDLE]
        self._type.restype = wintypes.DWORD
        self._read = kernel.ReadFile
        self._read.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                               ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        self._read.restype = wintypes.BOOL
        self._seek = kernel.SetFilePointerEx
        self._seek.argtypes = [wintypes.HANDLE, ctypes.c_longlong,
                               ctypes.POINTER(ctypes.c_longlong), wintypes.DWORD]
        self._seek.restype = wintypes.BOOL
        self.verify_disk()

    def _require_live(self):
        if not self._active or self._native is None or self._slot.value != self._native:
            raise OSError("release fixture borrowed reader is no longer live")

    def invalidate(self):
        self._active = False

    def verify_disk(self):
        self._require_live()
        if self._type(self._handle) != 1:  # FILE_TYPE_DISK
            raise OSError("release fixture opened type changed")

    def read(self, requested):
        self._require_live()
        remaining = self._size - self._position
        if (type(requested) is not int or not 0 < requested <= self._chunk_bytes
                or requested > remaining and not (remaining == 0 and requested == 1)):
            raise ValueError("release fixture native read bounds")
        data = self._ctypes.create_string_buffer(requested)
        count = self._wintypes.DWORD()
        if not self._read(self._handle, data, requested, self._ctypes.byref(count), None):
            raise self._ctypes.WinError(self._ctypes.get_last_error())
        if count.value > requested or count.value > remaining:
            raise OSError("release fixture native read count")
        self._position += count.value
        return data.raw[:count.value]

    def seek(self, offset):
        self._require_live()
        if type(offset) is not int or not 0 <= offset <= self._size:
            raise ValueError("release fixture native seek bounds")
        position = self._ctypes.c_longlong()
        if not self._seek(self._handle, offset, self._ctypes.byref(position), 0):
            raise self._ctypes.WinError(self._ctypes.get_last_error())
        if position.value != offset:
            raise OSError("release fixture native seek unavailable")
        self._position = position.value
        return self._position


@contextmanager
def _release_fixture_intake(workspace, checkout, leaf, expected_generation,
                            expected_size, expected_sha256, *, max_bytes, chunk_bytes, deadline):
    """Windows-only private fixture input; neither a Release subject nor a grant."""
    import re
    import time
    if os.name != "nt":
        raise OSError("release fixture native owner unavailable")
    if (type(expected_size) is not int or type(max_bytes) is not int
            or not 0 < expected_size <= max_bytes or type(chunk_bytes) is not int or chunk_bytes <= 0
            or type(expected_generation) is not tuple or len(expected_generation) != 3
            or any(type(part) is not int or part < 0 for part in expected_generation)
            or type(expected_sha256) is not str or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256)):
        raise ValueError("release fixture producer pins unavailable")
    if (type(leaf) is not str or not leaf or leaf in {".", ".."}
            or any(char in leaf for char in ("/", chr(92), ":", chr(0)))
            or leaf.rstrip(" .") != leaf or any(not char.isprintable() for char in leaf)
            or os.path.isreserved(leaf)):
        raise ValueError("release fixture requires an immediate ordinary leaf")

    import ctypes
    workspace = Path(workspace)
    checkout = Path(checkout)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    if (not workspace.is_absolute() or not re.fullmatch(r"[A-Za-z]:", workspace.drive)
            or kernel.GetDriveTypeW(workspace.anchor) != 3):
        raise OSError("release fixture local workspace unavailable")
    # Reuse the existing storage applicability predicate (private, local,
    # outside checkout), never its history-review or publication authority.
    if not _history_receipt_workspace(workspace, checkout):
        raise OSError("release fixture workspace unavailable")

    owner = WindowsPrivateObjectOwnerV1
    # Each slot's lexical cleanup is established before its native output
    # call, including interruption after the native output but before return.
    # Namespace final validation and closure occur while all slots are live.
    with (
        _release_fixture_output_slot("release-fixture-parent") as parent_slot,
        _release_fixture_output_slot("release-fixture-metadata") as witness_slot,
        _release_fixture_output_slot("release-fixture-data") as leaf_slot,
        _publication_private_namespace_binding(workspace, existing_only=True) as binding,
    ):
        if not _history_receipt_workspace(workspace, checkout):
            raise OSError("release fixture held workspace changed")
        # Borrow the actual held ancestor. The additional security-readable
        # root must be precisely the namespace's already held root object.
        if len(binding.entries) < 2 or binding.entries[-2][0] != workspace.parent:
            raise OSError("release fixture held ancestor unavailable")
        parent = owner.open_relative(
            binding.entries[-2][1], workspace.name, directory=True, create=False,
            read_only=True, read_control=True, _fixture_read_slot=parent_slot,
        )
        parent_identity = _CaptureNamespaceBinding._windows_identity(parent)
        if (parent != parent_slot.value
                or parent_identity != _CaptureNamespaceBinding._windows_identity(binding.root_resource)):
            raise OSError("release fixture root identity mismatch")
        descriptor, private = owner.current_user_security_descriptor()
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        try:
            owner.verify_handle_dacl(parent, private)
            if not _verified_current_windows_owner(parent):
                raise OSError("release fixture parent owner unavailable")
        finally:
            kernel.LocalFree(descriptor)
        # Same no-recall attribute-only native observation as the existing
        # metadata holder, in a slot already owned through final validation.
        witness = owner.open_relative(
            parent, leaf, directory=False, create=False, missing_is_absent=True,
            _metadata_only=True, _metadata_slot=witness_slot,
        )
        if witness != witness_slot.value:
            raise OSError("release fixture metadata slot mismatch")
        initial = _release_fixture_snapshot(
            _windows_file_information(witness), expected_generation, expected_size,
        )
        # Metadata denies delete sharing. Exclusive read-only data can only
        # open the same selected generation, never an alternate object.
        native = owner.open_relative(
            parent, leaf, directory=False, create=False, read_only=True,
            read_control=True, _fixture_read_slot=leaf_slot,
        )
        if native != leaf_slot.value or _release_fixture_snapshot(
            _windows_file_information(native), expected_generation, expected_size,
        ) != initial:
            raise OSError("release fixture selected leaf changed")
        # No native-handle/CRT/stream ownership handoff; this reader borrows the
        # slot-owned handle and never acquires a new close responsibility.
        stream = _ReleaseFixtureBorrowedReader(leaf_slot, expected_size, chunk_bytes)

        def validate_live():
            if time.monotonic() >= deadline:
                raise OSError("release fixture deadline")
            if (_CaptureNamespaceBinding._windows_identity(parent) != parent_identity
                    or _release_fixture_snapshot(_windows_file_information(witness),
                                                 expected_generation, expected_size) != initial
                    or _release_fixture_snapshot(_windows_file_information(native),
                                                 expected_generation, expected_size) != initial):
                raise OSError("release fixture held identity changed")
            owner.verify_handle_dacl(parent, private)
            owner.verify_handle_dacl(native, private)
            if not (_verified_current_windows_owner(parent) and _verified_current_windows_owner(native)):
                raise OSError("release fixture held owner unavailable")
            stream.verify_disk()

        try:
            validate_live()
            observed = _release_fixture_read_exact(stream, expected_size, chunk_bytes, deadline)
            if observed != expected_sha256:
                raise OSError("release fixture producer digest mismatch")
            validate_live()
            # Only a live borrowed reader and its independently observed
            # digest cross this private context. Do not retain container bytes.
            yield stream, observed
            # Re-read only the same held default stream for currentness, not
            # a second classification or a path-based substituted object.
            validate_live()
            stream.seek(0)
            final_digest = _release_fixture_read_exact(stream, expected_size, chunk_bytes, deadline)
            if final_digest != expected_sha256:
                raise OSError("release fixture held content changed")
            validate_live()
        finally:
            stream.invalidate()


def _receipt_windows_disposition(handle, pending):
    """Change only our explicitly owned fresh file's disposition, never a path."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    fn = kernel.SetFileInformationByHandle
    fn.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    fn.restype = wintypes.BOOL
    flag = ctypes.c_ubyte(bool(pending))  # FILE_DISPOSITION_INFO.DeleteFile
    if not fn(wintypes.HANDLE(handle), 4, ctypes.byref(flag), ctypes.sizeof(flag)):
        raise ctypes.WinError(ctypes.get_last_error())
    class StandardInfo(ctypes.Structure):
        _fields_ = [("allocation", ctypes.c_longlong), ("end", ctypes.c_longlong),
                    ("links", wintypes.DWORD), ("pending", ctypes.c_ubyte), ("directory", ctypes.c_ubyte)]
    info = StandardInfo()
    read = kernel.GetFileInformationByHandleEx
    read.argtypes, read.restype = fn.argtypes, wintypes.BOOL
    if (not read(wintypes.HANDLE(handle), 1, ctypes.byref(info), ctypes.sizeof(info))
            or bool(info.pending) != bool(pending) or info.directory):
        raise OSError("private receipt disposition unverified")


def _receipt_windows_file(parent, name, *, original_nonce=None):
    """New protected FILE_CREATE, no sharing; arm deletion before writing anything."""
    import ctypes
    import msvcrt
    sd, expected = WindowsPrivateObjectOwnerV1.current_user_security_descriptor()
    try:
        handle = WindowsPrivateObjectOwnerV1.open_relative(
            parent, name, directory=False, create=True, security_descriptor=sd,
            read_control=True, _new_private_receipt=True,
            _new_private_original_nonce=original_nonce,
        )
    finally:
        free = ctypes.WinDLL("kernel32", use_last_error=True).LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(sd)
    try:
        _receipt_windows_disposition(handle, True)
        WindowsPrivateObjectOwnerV1.verify_handle_dacl(handle, expected)
        if not _verified_current_windows_owner(handle):
            raise OSError("private receipt owner mismatch")
        fd = msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY)
        handle = None
        return os.fdopen(fd, "w+b")
    finally:
        if handle is not None:
            _close_windows_handle(handle, "CloseHandle(receipt)")


def _receipt_write_verified(stream, data):
    before = os.fstat(stream.fileno())
    # NTFS may report zero accessible links while our exclusive fresh file is
    # verified delete-pending. The independent published readback requires one.
    links = (0, 1) if os.name == "nt" else (1,)
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink not in links or _metadata_is_reparse(before)
            or (os.name != "nt" and (before.st_uid != os.geteuid() or stat.S_IMODE(before.st_mode) != 0o600))):
        raise OSError("unqualified private receipt")
    if stream.write(data) != len(data):
        raise OSError("incomplete private receipt")
    stream.flush()
    os.fsync(stream.fileno())
    stream.seek(0)
    if stream.read(len(data) + 1) != data:
        raise OSError("private receipt readback mismatch")
    now = os.fstat(stream.fileno())
    if not os.path.samestat(before, now) or now.st_size != len(data) or now.st_nlink not in links:
        raise OSError("private receipt identity changed")
    return now


# The ordinary witness remains capped at 16 KiB. A complete original can
# contain base64 of up to 64 MiB of blobs and up to 64 MiB of metadata.
_MAX_PRIVATE_ORIGINAL_BYTES = 160 * 1048576


def _write_private_publication_receipt(directory, request, data, *, original=None):
    """One fresh owner slot; an opted-in original is a distinct paired member."""
    import re
    if not re.fullmatch(r"[0-9a-f]{32}", request) or type(data) is not bytes or not 0 < len(data) <= 16384:
        return False
    members = [(request + ".json", data)]
    if original is not None:
        if type(original) is not bytes or not 0 < len(original) <= _MAX_PRIVATE_ORIGINAL_BYTES:
            return False
        members.append((request + ".original.json", original))
    directory = Path(directory)
    try:
        if os.name == "nt":
            import msvcrt
            from contextlib import ExitStack
            with ExitStack() as payload:
                streams = []
                with publication_private_namespace(directory):
                    parent = WindowsPrivateObjectOwnerV1._open_verified_handle(directory, directory=True, share_delete=False)
                    try:
                        if not _verified_current_windows_owner(parent) or any(directory.iterdir()):
                            return False
                        # One exclusive fresh sentinel serializes all IDs and both members.
                        with _receipt_windows_file(parent, ".writing"):
                            expected = {".writing"}
                            for name, content in members:
                                if any(p.name not in expected for p in directory.iterdir()):
                                    return False
                                typed = {"original_nonce": request} if name == request + ".original.json" else {}
                                stream = payload.enter_context(_receipt_windows_file(parent, name, **typed))
                                _receipt_write_verified(stream, content)
                                streams.append(stream)
                                expected.add(name)
                    finally:
                        _close_windows_handle(parent, "CloseHandle(receipt parent)")
                # Both handles remain unshareable and delete-pending until the
                # same namespace lease has settled. A failed close is unknown.
                handles = [msvcrt.get_osfhandle(stream.fileno()) for stream in streams]
                try:
                    for handle in handles:
                        _receipt_windows_disposition(handle, False)
                except BaseException as failure:
                    # Only these fresh, still-held objects are compensated.
                    for handle in handles:
                        try:
                            _receipt_windows_disposition(handle, True)
                        except BaseException:
                            failure.add_note("private receipt disposition incomplete")
                    raise
            return True
        # Preserve the existing POSIX no-clobber, held-directory publication.
        # A partial pair is never a durable original, even after interruption.
        rootfd = None
        try:
            with publication_private_namespace(directory):
                rootfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                if os.listdir(rootfd):
                    return False
                prepared = []
                expected = set()
                for index, (name, content) in enumerate(members):
                    pending = ".pending" if index == 0 else ".original.pending"
                    fd = os.open(pending, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                 0o600, dir_fd=rootfd)
                    expected.add(pending)
                    with os.fdopen(fd, "w+b") as stream:
                        if set(os.listdir(rootfd)) != expected:
                            return False
                        meta = _receipt_write_verified(stream, content)
                    prepared.append((pending, name, meta, len(content)))
            for pending, name, meta, size in prepared:
                current = os.stat(pending, dir_fd=rootfd, follow_symlinks=False)
                if not os.path.samestat(meta, current) or current.st_size != size or current.st_nlink != 1:
                    return False
                os.link(pending, name, src_dir_fd=rootfd, dst_dir_fd=rootfd, follow_symlinks=False)
                os.unlink(pending, dir_fd=rootfd)
        finally:
            if rootfd is not None:
                os.close(rootfd)
        return True
    except (OSError, RuntimeError, ValueError):
        return False


def _receipt_read_bytes(directory, request, *, paired=False, original=False):
    """Only return exact member bytes after the declared owner namespace settles."""
    import re
    if (type(request) is not str or not re.fullmatch(r"[0-9a-f]{32}", request)
            or (original and not paired)):
        return None
    witness_name, original_name = request + ".json", request + ".original.json"
    names = {witness_name, original_name} if paired else {witness_name}
    path = directory / (original_name if original else witness_name)
    limit = _MAX_PRIVATE_ORIGINAL_BYTES if original else 16384
    try:
        with publication_private_namespace(directory, existing_only=True):
            with os.scandir(directory) as entries:
                if {entry.name for entry in entries} != names:
                    return None
            if os.name == "nt":
                import ctypes
                import msvcrt
                parent = WindowsPrivateObjectOwnerV1._open_verified_handle(directory, directory=True, share_delete=False)
                try:
                    if not _verified_current_windows_owner(parent):
                        return None
                    handle = WindowsPrivateObjectOwnerV1.open_relative(
                        parent, path.name, directory=False, create=False, read_only=True, read_control=True)
                    try:
                        sd, private = WindowsPrivateObjectOwnerV1.current_user_security_descriptor()
                        try:
                            WindowsPrivateObjectOwnerV1.verify_handle_dacl(handle, private)
                        finally:
                            free = ctypes.WinDLL("kernel32", use_last_error=True).LocalFree
                            free.argtypes = [ctypes.c_void_p]
                            free(sd)
                        if not _verified_current_windows_owner(handle):
                            return None
                        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
                        handle = None
                    finally:
                        if handle is not None:
                            _close_windows_handle(handle, "CloseHandle(receipt readback)")
                finally:
                    _close_windows_handle(parent, "CloseHandle(receipt readback parent)")
            else:
                parent = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    current = os.fstat(parent)
                    if (not os.path.samestat(current, directory.lstat())
                            or current.st_uid != os.geteuid() or stat.S_IMODE(current.st_mode) & 0o077
                            or set(os.listdir(parent)) != names):
                        return None
                    # Qualify the name before opening, and protect against a
                    # concurrent replacement with a special file while opening.
                    observed = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
                    if not stat.S_ISREG(observed.st_mode):
                        return None
                    fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                finally:
                    os.close(parent)
            with os.fdopen(fd, "rb") as stream:
                meta = os.fstat(stream.fileno())
                if os.name != "nt" and not os.path.samestat(observed, meta):
                    return None
                if (not stat.S_ISREG(meta.st_mode) or _metadata_is_reparse(meta) or meta.st_nlink != 1
                        or not 0 < meta.st_size <= limit or (os.name != "nt" and
                        (meta.st_uid != os.geteuid() or stat.S_IMODE(meta.st_mode) != 0o600))):
                    return None
                data = stream.read(meta.st_size + 1)
                after = os.fstat(stream.fileno())
                if (len(data) != meta.st_size or not os.path.samestat(meta, after)
                        or meta.st_size != after.st_size or meta.st_mtime_ns != after.st_mtime_ns or after.st_nlink != 1):
                    return None
        return data
    except (OSError, RuntimeError, ValueError):
        return None


_RECEIPT_BINDING_KEYS = frozenset({"repositorySha256", "sourceOid", "destinationOid", "endpointSha256",
                                   "policySha256", "sourceRefSha256", "destinationRefSha256", "remoteSha256"})


def _valid_private_receipt_header(receipt, schema, payload_key):
    import re
    if type(receipt) is not dict:
        return False
    if (set(receipt) != {"schema", "publicationAuthority", "requestId", "scope", "settlement", "readerExitCode", payload_key}
            or type(receipt["readerExitCode"]) is not int or not -(1 << 31) <= receipt["readerExitCode"] < (1 << 32)
            or receipt["schema"] != schema or receipt["publicationAuthority"] is not False
            or receipt["settlement"] != "complete" or not re.fullmatch(r"[0-9a-f]{32}", receipt["requestId"])):
        return False
    scope = receipt["scope"]
    oids = {"sourceOid", "destinationOid"}
    digests = {"repositorySha256", "endpointSha256", "policySha256", "sourceRefSha256", "destinationRefSha256",
               "remoteSha256", "coverageSha256", "commitSetSha256", "objectSetSha256", "subjectSetSha256", "pathSetSha256"}
    if (set(scope) != oids | digests or any(not re.fullmatch(r"[0-9a-f]{64}", scope[k]) for k in digests)
            or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", scope["sourceOid"])
            or not re.fullmatch(r"[0-9a-f]{%d}" % len(scope["sourceOid"]), scope["destinationOid"])):
        return False
    return True


def _valid_private_history_receipt(receipt):
    """One closed, bounded schema for storage and independent owner reconciliation."""
    import re
    if not _valid_private_receipt_header(receipt, "orche.private-reviewed-history.v1", "rows"):
        return False
    scope = receipt["scope"]
    if (not isinstance(receipt["rows"], list) or not 0 < len(receipt["rows"]) <= 32 or any(
            set(row) != {"blobOid", "pathSha256", "class", "decision"} or row["decision"] != "unresolved"
            or row["class"] not in {"machine-path", "content-marker", "file-name"}
            or not re.fullmatch(r"[0-9a-f]{%d}" % len(scope["sourceOid"]), row["blobOid"])
            or not re.fullmatch(r"[0-9a-f]{64}", row["pathSha256"]) for row in receipt["rows"])):
        return False
    return True


def _valid_private_capture_witness(receipt):
    """Closed non-authorizing identity only: never the captured material or decisions."""
    import re
    if not _valid_private_receipt_header(receipt, "orche.private-history-capture.v1", "material"):
        return False
    value = receipt["material"]
    return (type(value) is dict and set(value) == {
            "packetId", "packetSha256", "contentSha256", "occurrences", "blobs", "bytes"}
            and all(type(value[key]) is str and re.fullmatch(r"[0-9a-f]{64}", value[key])
                    for key in ("packetId", "packetSha256", "contentSha256"))
            and all(type(value[key]) is int for key in ("occurrences", "blobs", "bytes"))
            and 0 < value["blobs"] <= min(value["occurrences"], 50000)
            and 0 < value["occurrences"] <= 64 * 1048576
            and 0 <= value["bytes"] <= 64 * 1048576)


def _receipt_wire(receipt):
    import json
    return (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + chr(10)).encode("ascii")


def _read_private_witness(workspace, repo, request, expected_scope, validator):
    """No effects. A failed or ambiguous read returns None, not an empty or successful diagnosis."""
    import json
    try:
        if type(expected_scope) is not dict or not _RECEIPT_BINDING_KEYS <= expected_scope.keys():
            return None
        if not _history_receipt_workspace(workspace, repo):
            return None
        data = _receipt_read_bytes(Path(workspace) / ".orche-private-history", request)
        if data is None:
            return None
        receipt = json.loads(data)
        if (not validator(receipt) or receipt["requestId"] != request
                or _receipt_wire(receipt) != data or any(
                receipt["scope"].get(k) != v or k not in receipt["scope"] for k, v in expected_scope.items())):
            return None
        return receipt
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        return None


def read_private_history_receipt(workspace, repo, request, expected_scope):
    return _read_private_witness(workspace, repo, request, expected_scope, _valid_private_history_receipt)


def read_private_capture_witness(workspace, repo, request, expected_scope):
    return _read_private_witness(workspace, repo, request, expected_scope, _valid_private_capture_witness)


def private_capture_slot_available(workspace, repo):
    """Read-only preflight; the existing writer still exclusively owns creation."""
    try:
        if not _history_receipt_workspace(workspace, repo):
            return False
        directory = Path(workspace) / ".orche-private-history"
        if not os.path.lexists(directory):
            return True
        with publication_private_namespace(directory, existing_only=True):
            return not any(directory.iterdir())
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        return False


def write_private_capture_witness(workspace, repo, receipt):
    """Use the same fresh exclusive bounded namespace; no raw capture is written."""
    try:
        if not _history_receipt_workspace(workspace, repo) or not _valid_private_capture_witness(receipt):
            return False
        directory = Path(workspace) / ".orche-private-history"
        return (_write_private_publication_receipt(directory, receipt["requestId"], _receipt_wire(receipt))
                and read_private_capture_witness(workspace, repo, receipt["requestId"], receipt["scope"]) == receipt)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        return False


def _original_matches_witness(original, witness):
    # Full packet and blob identity is recomputed by the trusted scanner, not
    # asserted by this storage owner. Do not allow unrelated artifact roles.
    return (type(original) is dict and set(original) == {"status", "packet", "content", "unsupported"}
            and original["status"] == "reviewable" and original["unsupported"] == []
            and type(original["packet"]) is dict
            and original["packet"].get("packetId") == witness["material"]["packetId"]
            and type(original["content"]) is dict)


def read_private_capture_custody(workspace, repo, request, expected_scope):
    """Read the explicitly paired original; legacy witness-only readers never open it."""
    import hashlib
    import json
    try:
        if (type(expected_scope) is not dict or not _RECEIPT_BINDING_KEYS <= expected_scope.keys()
                or not _history_receipt_workspace(workspace, repo)):
            return None
        directory = Path(workspace) / ".orche-private-history"
        data = _receipt_read_bytes(directory, request, paired=True)
        if data is None:
            return None
        witness = json.loads(data)
        if (not _valid_private_capture_witness(witness) or witness["requestId"] != request
                or _receipt_wire(witness) != data or any(
                    k not in witness["scope"] or witness["scope"][k] != v for k, v in expected_scope.items())):
            return None
        raw = _receipt_read_bytes(directory, request, paired=True, original=True)
        if raw is None:
            return None
        original = json.loads(raw)
        if (type(original) is not dict or set(original) != {"schema", "witnessSha256", "material"}
                or original["schema"] != "orche.private-history-original.v1"
                or original["witnessSha256"] != hashlib.sha256(data).hexdigest()
                or not _original_matches_witness(original["material"], witness)
                or _receipt_wire(original) != raw
                or _receipt_read_bytes(directory, request, paired=True) != data):
            return None
        return {"witness": witness, "material": original["material"]}
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, MemoryError):
        return None


def write_private_capture_custody(workspace, repo, receipt, material):
    """One fresh, explicit companion in the existing private owner namespace."""
    import hashlib
    try:
        if (not _history_receipt_workspace(workspace, repo)
                or not _valid_private_capture_witness(receipt)
                or not _original_matches_witness(material, receipt)):
            return False
        data = _receipt_wire(receipt)
        original = _receipt_wire({"schema": "orche.private-history-original.v1",
                                  "witnessSha256": hashlib.sha256(data).hexdigest(),
                                  "material": material})
        directory = Path(workspace) / ".orche-private-history"
        return (_write_private_publication_receipt(directory, receipt["requestId"], data, original=original)
                and read_private_capture_custody(workspace, repo, receipt["requestId"], receipt["scope"])
                == {"witness": receipt, "material": material})
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, MemoryError):
        return False


def write_private_history_receipt(workspace, repo, receipt):
    """True only after independent, successful qualified readback of this fresh effect."""
    try:
        if not _history_receipt_workspace(workspace, repo) or not _valid_private_history_receipt(receipt):
            return False
        directory = Path(workspace) / ".orche-private-history"
        return (_write_private_publication_receipt(directory, receipt["requestId"], _receipt_wire(receipt))
                and read_private_history_receipt(workspace, repo, receipt["requestId"], receipt["scope"]) == receipt)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        return False

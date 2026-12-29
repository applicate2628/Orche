"""Read metadata from one caller-qualified, held Windows MSI as inert data.

The caller owns independent artifact pins, the already qualified recipe and
settled local storage. This observer does not qualify CAB contents or install
tables, authenticate a publisher, grant deployment authority or execute MSI.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import hashlib
import ntpath
import os
from pathlib import Path
import re

from .. import private_object_namespace as namespace
from . import build, release_manifest, wix_data_recipe


@contextmanager
def _held_msi(path: Path):
    import ctypes as c
    from ctypes import wintypes as w
    import msvcrt

    kernel = c.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p,
                       w.DWORD, w.DWORD, w.HANDLE]
    create.restype = w.HANDLE
    with ExitStack() as stack:
        # Same ancestor ownership primitive used by the retained data owner.
        # No ACL operation or permission change is used here.
        for directory in reversed(path.parents):
            handle = namespace.WindowsPrivateObjectOwnerV1._open_verified_handle(
                directory, directory=True, share_delete=False)
            stack.callback(namespace._close_windows_handle, handle, "MSI ancestor")
            attributes = namespace._windows_file_information(handle).dwFileAttributes
            if not attributes & 0x10 or attributes & 0x400:
                raise ValueError("MSI ancestor must be an ordinary directory")
        # Read sharing only: no writer or replacement while the database opens
        # the same name in this exclusively controlled, settled local store.
        handle = create(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
        if not handle or handle == c.c_void_p(-1).value:
            raise c.WinError(c.get_last_error())
        try:
            info = namespace._windows_file_information(handle)
            if info.dwFileAttributes & (0x10 | 0x400) or info.nNumberOfLinks != 1:
                raise ValueError("MSI must be an ordinary single-link file")
            descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            namespace._close_windows_handle(handle, "MSI file")
            raise
        try:
            stream = os.fdopen(descriptor, "rb")
        except BaseException:
            os.close(descriptor)
            raise
        with stream:
            yield stream


def _currency(path, stream):
    observed, opened = path.lstat(), os.fstat(stream.fileno())
    direct = build._launcher_module()._direct_regular_file
    if (not direct(observed) or not direct(opened)
            or not os.path.samestat(observed, opened)):
        raise ValueError("MSI file identity differs from the held observation")
    # Ignore last-access time (an ordinary read can change it).
    return (opened.st_dev, opened.st_ino, opened.st_size,
            opened.st_mtime_ns, opened.st_ctime_ns)


def _read_msi_metadata(path: Path, size: int):
    """Fixed Windows Installer read-only database and summary queries."""
    import ctypes as c
    from ctypes import wintypes as w

    # The documented native DLL comes only from the Windows system directory.
    api = c.WinDLL("msi.dll", winmode=0x800, use_last_error=True)
    U, DW = w.UINT, w.DWORD
    def native(name, args):
        function = getattr(api, name)
        function.argtypes, function.restype = args, U
        return function

    open_db = native("MsiOpenDatabaseW", [w.LPCWSTR, w.LPCWSTR, c.POINTER(U)])
    open_view = native("MsiDatabaseOpenViewW", [U, w.LPCWSTR, c.POINTER(U)])
    execute = native("MsiViewExecute", [U, U])
    fetch = native("MsiViewFetch", [U, c.POINTER(U)])
    get_string = native("MsiRecordGetStringW", [U, U, w.LPWSTR, c.POINTER(DW)])
    close = native("MsiCloseHandle", [U])
    get_summary = native("MsiGetSummaryInformationW", [U, w.LPCWSTR, U, c.POINTER(U)])
    get_property = native("MsiSummaryInfoGetPropertyW", [
        U, U, c.POINTER(U), c.POINTER(c.c_int), c.POINTER(w.FILETIME),
        w.LPWSTR, c.POINTER(DW)])

    def checked(rc, operation):
        if rc:
            raise OSError(f"{operation}: Windows Installer error {rc}")

    def read_string(operation, reader):
        count = DW()
        rc = reader(None, c.byref(count))
        if rc not in (0, 234):  # ERROR_MORE_DATA
            checked(rc, operation)
        if count.value > size:
            raise ValueError("MSI metadata size exceeds the selected artifact")
        buffer = c.create_unicode_buffer(count.value + 1)
        count = DW(len(buffer))
        checked(reader(buffer, c.byref(count)), operation)
        return buffer.value

    def close_handle(handle):
        checked(close(handle), "close read-only MSI handle")

    with ExitStack() as stack:
        database = U()
        # MSIDBOPEN_READONLY is the NULL persistence argument.
        checked(open_db(str(path), None, c.byref(database)), "open read-only MSI")
        stack.callback(close_handle, database)
        view = U()
        query = ("SELECT " + "\x60Property\x60,\x60Value\x60 FROM \x60Property\x60"
                 " WHERE \x60Property\x60 = 'ProductCode' OR \x60Property\x60 = 'ProductVersion'")
        checked(open_view(database, query, c.byref(view)), "open fixed property query")
        stack.callback(close_handle, view)
        checked(execute(view, 0), "read fixed properties")
        rows = []
        while True:
            record = U()
            rc = fetch(view, c.byref(record))
            if rc == 259:  # ERROR_NO_MORE_ITEMS
                break
            checked(rc, "fetch property")
            try:
                if len(rows) >= 2:
                    raise ValueError("MSI identity properties are not unique")
                rows.append(tuple(read_string("read property column",
                    lambda buffer, count: get_string(record, index, buffer, count))
                    for index in (1, 2)))
            finally:
                close_handle(record)
        summary = U()
        checked(get_summary(database, None, 0, c.byref(summary)), "open read-only summary")
        stack.callback(close_handle, summary)

        def summary_text(prop):
            kind, integer, time = U(), c.c_int(), w.FILETIME()
            result = read_string("read summary property", lambda buffer, count:
                get_property(summary, prop, c.byref(kind), c.byref(integer),
                             c.byref(time), buffer, count))
            if kind.value != 30:  # VT_LPSTR for PID_TEMPLATE and PID_REVNUMBER.
                raise ValueError("MSI summary identity is not a string")
            return result
        return rows, summary_text(9), summary_text(7)


def _observation(recipe, digest, size, rows, package, template):
    properties = dict(rows)
    if len(rows) != 2 or set(properties) != {"ProductCode", "ProductVersion"}:
        raise ValueError("MSI requires unique product code and version properties")
    # The Template Summary is platform;language IDs. Language may be empty.
    matched = re.fullmatch(r"(x64|Arm64);(?:[0-9]+(?:,[0-9]+)*)?", template)
    if not matched:
        raise ValueError("MSI template does not identify a supported architecture")
    observed = release_manifest.MsiObservation(
        digest, size, properties["ProductCode"], package, properties["ProductVersion"],
        matched.group(1).lower())
    data = release_manifest._msi_record(observed, recipe.target)
    if (data["productCode"] != wix_data_recipe._guid(recipe.candidate_id, "product")
            or data["productVersion"] != recipe.product_version):
        raise ValueError("MSI product identity differs from the selected recipe")
    return observed._replace(product_code=data["productCode"], package_code=data["packageCode"])


def observe_msi(path: Path, *, recipe: wix_data_recipe.WindowsInstallerRecipe,
                expected_sha256: str, expected_size: int) -> release_manifest.MsiObservation:
    """Observe metadata of the one exact local qualified MSI, without executing it.

    The independent artifact pins and recipe are supplied by the qualified
    producer. The read-only result is not CAB/table/payload qualification or
    publisher admission. The caller keeps the selected artifact settled.
    """
    if os.name != "nt":
        raise ValueError("Native MSI observation requires Windows")
    if (type(recipe) is not wix_data_recipe.WindowsInstallerRecipe
            or type(recipe.target) is not str or recipe.target not in wix_data_recipe.ARCHITECTURES
            or recipe.architecture != wix_data_recipe.ARCHITECTURES[recipe.target]):
        raise ValueError("Expected the selected Windows recipe")
    release_manifest._sha256(recipe.candidate_id)
    wix_data_recipe._msi_version(recipe.product_version)
    release_manifest._sha256(expected_sha256)
    if type(expected_size) is not int or expected_size <= 0:
        raise ValueError("Expected a positive exact MSI size")
    path = Path(path)
    if (not path.is_absolute() or not re.fullmatch(r"[A-Za-z]:", path.drive)
            or path != Path(os.path.abspath(path)) or path.suffix.lower() != ".msi"
            or any(ntpath.isreserved(part) for part in path.parts[1:])):
        raise ValueError("Expected one ordinary absolute local MSI path")

    with _held_msi(path) as stream:
        before = _currency(path, stream)
        if before[2] != expected_size:
            raise ValueError("MSI size differs from its independent pin")
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != expected_sha256 or _currency(path, stream) != before:
            raise ValueError("MSI differs from its independent artifact pin")
        rows, package, template = _read_msi_metadata(path, expected_size)
        if _currency(path, stream) != before:
            raise ValueError("MSI identity changed during read-only observation")
        return _observation(recipe, digest, expected_size, rows, package, template)

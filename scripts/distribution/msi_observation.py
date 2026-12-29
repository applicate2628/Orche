"""Read metadata from one caller-qualified, held Windows MSI as inert data.

The caller owns independent artifact pins, the already qualified recipe and
settled local storage. Metadata and compiled data-table observations do not
qualify CAB contents, authenticate a publisher, grant deployment authority or
execute MSI.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import hashlib
import json
import ntpath
import os
from pathlib import Path
import re
from typing import NamedTuple
import xml.etree.ElementTree as ET

from .. import private_object_namespace as namespace
from . import build, release_manifest, wix_data_recipe

# Fixed columns from the existing controlled data-only WiX qualification.
# No caller-provided SQL, commands, table names, or stream bytes are accepted.
# Per-table relative standard action order for the controlled WiX data recipe;
# SQL fetch order and absolute sequence numbers are not part of its contract.
_ACTIONS = {
    "InstallExecuteSequence": "ValidateProductID CostInitialize FileCost CostFinalize InstallValidate InstallInitialize ProcessComponents UnpublishFeatures RemoveFiles RemoveFolders CreateFolders InstallFiles RegisterUser RegisterProduct PublishFeatures PublishProduct InstallFinalize",
    "InstallUISequence": "ValidateProductID CostInitialize FileCost CostFinalize ExecuteAction",
    "AdminExecuteSequence": "CostInitialize FileCost CostFinalize InstallValidate InstallInitialize InstallAdminPackage InstallFiles InstallFinalize",
    "AdminUISequence": "CostInitialize FileCost CostFinalize ExecuteAction",
    "AdvtExecuteSequence": "CostInitialize CostFinalize InstallValidate InstallInitialize PublishFeatures PublishProduct InstallFinalize",
}
_COLUMNS = {
    "_Tables": ("Name",),
    "_Streams": ("Name",),
    "Property": ("Property", "Value"),
    "Directory": ("Directory", "Directory_Parent", "DefaultDir"),
    "File": ("File", "Component_", "FileName", "FileSize", "Sequence", "Attributes", "Version"),
    "Component": ("Component", "ComponentId", "Directory_", "Attributes", "Condition", "KeyPath"),
    "CreateFolder": ("Directory_", "Component_"),
    "FeatureComponents": ("Feature_", "Component_"),
    "Feature": ("Feature", "Feature_Parent", "Level", "Directory_", "Attributes"),
    "Media": ("DiskId", "LastSequence", "Cabinet", "Source"),
    "MsiFileHash": ("File_", "Options"),
    **{name: ("Action", "Condition", "Sequence") for name in _ACTIONS},
}
_REQUIRED_TABLES = set(_COLUMNS) - {"_Tables", "_Streams", "CreateFolder", "MsiFileHash"}
# Compiler-derived inert schema/hash metadata is optional. No other effect
# tables, transforms or custom actions enter this controlled data profile.
_OPTIONAL_TABLES = {"CreateFolder", "MsiFileHash", "_Validation"}


class MsiTableObservation(NamedTuple):
    """Structural data only; declared lengths are not payload verification."""
    msi: release_manifest.MsiObservation
    candidate_id: str
    seal_sha256: str
    file_count: int
    directory_count: int
    component_count: int
    declared_file_bytes: int
    embedded_cabinet_count: int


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


@contextmanager
def _read_database(path: Path, size: int):
    """One closed read-only Windows Installer database; fixed result projections."""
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
        def rows(key, limit):
            columns = _COLUMNS["Property" if key == "identity" else key]
            table = "Property" if key == "identity" else key
            quoted = lambda name: "\x60" + name + "\x60"
            query = ("SELECT " + ",".join(map(quoted, columns))
                     + " FROM " + quoted(table))
            if key == "identity":
                query += (" WHERE \x60Property\x60 = 'ProductCode'"
                          " OR \x60Property\x60 = 'ProductVersion'")
            view = U()
            checked(open_view(database, query, c.byref(view)), "open fixed table query")
            result = []
            try:
                checked(execute(view, 0), "read fixed table rows")
                while True:
                    record = U()
                    rc = fetch(view, c.byref(record))
                    if rc == 259:  # ERROR_NO_MORE_ITEMS
                        break
                    checked(rc, "fetch fixed row")
                    try:
                        if len(result) >= limit:
                            raise ValueError("MSI table exceeds its selected recipe row bound")
                        result.append(tuple(read_string("read fixed column",
                            lambda buffer, count: get_string(record, index, buffer, count))
                            for index in range(1, len(columns) + 1)))
                    finally:
                        close_handle(record)
            finally:
                close_handle(view)
            return result

        summary = U()

        def summary_value(prop):
            if prop not in (7, 9, 15):
                raise ValueError("MSI summary property is outside the fixed observation")
            if not summary.value:
                checked(get_summary(database, None, 0, c.byref(summary)), "open read-only summary")
                stack.callback(close_handle, summary)
            kind, integer, time = U(), c.c_int(), w.FILETIME()
            if prop == 15:  # PID_WORDCOUNT; source-image flags, not identity.
                buffer, count = c.create_unicode_buffer(1), DW(1)
                checked(get_property(summary, prop, c.byref(kind), c.byref(integer),
                                     c.byref(time), buffer, c.byref(count)),
                        "read Word Count Summary")
                # MSI specifies zero for an absent Word Count Summary.
                if kind.value == 0:  # VT_EMPTY
                    return 0
                if kind.value != 3 or integer.value < 0:  # VT_I4
                    raise ValueError("MSI Word Count Summary is not a nonnegative integer")
                return integer.value
            result = read_string("read summary property", lambda buffer, count:
                get_property(summary, prop, c.byref(kind), c.byref(integer),
                             c.byref(time), buffer, count))
            if kind.value != 30:  # VT_LPSTR for PID_TEMPLATE and PID_REVNUMBER.
                raise ValueError("MSI summary identity is not a string")
            return result
        yield rows, summary_value


def _read_msi_metadata(path: Path, size: int):
    """The metadata-only route uses the same read-only database owner."""
    with _read_database(path, size) as (rows, summary):
        return rows("identity", 2), summary(9), summary(7)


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
    return _match_msi_recipe(recipe, observed)


def _match_msi_recipe(recipe, observed):
    data = release_manifest._msi_record(observed, recipe.target)
    if (data["productCode"] != wix_data_recipe._guid(recipe.candidate_id, "product")
            or data["productVersion"] != recipe.product_version):
        raise ValueError("MSI product identity differs from the selected recipe")
    return observed._replace(product_code=data["productCode"], package_code=data["packageCode"])


def _require_recipe(recipe):
    if os.name != "nt":
        raise ValueError("Native MSI observation requires Windows")
    if (type(recipe) is not wix_data_recipe.WindowsInstallerRecipe
            or type(recipe.target) is not str or recipe.target not in wix_data_recipe.ARCHITECTURES
            or recipe.architecture != wix_data_recipe.ARCHITECTURES[recipe.target]):
        raise ValueError("Expected the selected Windows recipe")
    release_manifest._sha256(recipe.candidate_id)
    wix_data_recipe._msi_version(recipe.product_version)


@contextmanager
def _pinned_msi(path, expected_sha256, expected_size):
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
        yield path
        if _currency(path, stream) != before:
            raise ValueError("MSI identity changed during read-only observation")


def observe_msi(path: Path, *, recipe: wix_data_recipe.WindowsInstallerRecipe,
                expected_sha256: str, expected_size: int) -> release_manifest.MsiObservation:
    """Observe metadata of the one exact local qualified MSI, without executing it.

    The independent artifact pins and recipe are supplied by the qualified
    producer. The read-only result is not CAB/table/payload qualification or
    publisher admission. The caller keeps the selected artifact settled.
    """
    _require_recipe(recipe)
    with _pinned_msi(path, expected_sha256, expected_size) as selected:
        rows, package, template = _read_msi_metadata(selected, expected_size)
        return _observation(recipe, expected_sha256, expected_size, rows, package, template)


def _layout(recipe, detached_seal):
    release_manifest._seal_record(detached_seal, recipe.candidate_id, recipe.target,
                                  expected_sha256=recipe.seal_sha256)
    members = json.loads(detached_seal)["members"]
    # The existing recipe renderer owns source identities and paths. Reuse its
    # canonical output instead of duplicating ID/GUID/empty-directory rules.
    if wix_data_recipe._xml(recipe.candidate_id, recipe.product_version, members) != recipe.wxs:
        raise ValueError("MSI recipe differs from its selected authored data layout")
    ns = {"w": wix_data_recipe.WIX_NAMESPACE}
    package = ET.fromstring(recipe.wxs).find("w:Package", ns)
    standard = package.find("w:StandardDirectory", ns)
    properties = {
        "ALLUSERS": "1", "Manufacturer": package.attrib["Manufacturer"],
        "ProductCode": package.attrib["ProductCode"], "ProductLanguage": "0",
        "ProductName": package.attrib["Name"], "ProductVersion": package.attrib["Version"],
    }
    directories, files, components, empty = {}, {}, {}, set()

    def walk(node):
        parent = node.attrib["Id"]
        for directory in node.findall("w:Directory", ns):
            directories[directory.attrib["Id"]] = (parent, directory.attrib["Name"])
            walk(directory)
        for component in node.findall("w:Component", ns):
            key = component.attrib["Id"]
            file = component.find("w:File", ns)
            file_key = "" if file is None else file.attrib["Id"]
            components[key] = (component.attrib["Guid"], parent, "256", "", file_key)
            if file is None:
                empty.add((parent, key))
            else:
                files[file_key] = (key, file.attrib["Name"])

    walk(standard)
    return properties, directories, files, components, empty


def _table_names(rows, empty):
    names = {row[0] for row in rows if len(row) == 1}
    required = _REQUIRED_TABLES | ({"CreateFolder"} if empty else set())
    if len(names) != len(rows) or not required <= names <= required | _OPTIONAL_TABLES:
        raise ValueError("MSI compiled tables differ from the authored data profile")
    return names


def _read_msi_tables(path, size, layout):
    properties, directories, files, components, empty = layout
    count = len(files)
    limits = {
        "Property": len(properties), "Directory": len(directories) + 2,
        "File": count, "Component": len(components), "CreateFolder": len(empty),
        "Feature": 1, "FeatureComponents": len(components), "Media": count,
        "MsiFileHash": count, "_Streams": count + 1,
        **{name: len(actions.split()) for name, actions in _ACTIONS.items()},
    }
    with _read_database(path, size) as (rows, summary):
        table_rows = rows("_Tables", len(_REQUIRED_TABLES | _OPTIONAL_TABLES))
        names = _table_names(table_rows, empty)
        # _Validation is compiler schema metadata; no payload or actions in it
        # are executed or treated as authoritative.
        result = {name: rows(name, limits[name]) for name in sorted(names - {"_Validation"})}
        result["_Tables"] = table_rows
        result["_Streams"] = rows("_Streams", limits["_Streams"])
        return result, summary(15)


def _keyed(rows):
    mapping = {row[0]: tuple(row[1:]) for row in rows}
    if len(mapping) != len(rows):
        raise ValueError("MSI has a duplicate authored table key")
    return mapping


def _exact(rows, expected, label):
    if len(rows) != len(expected) or set(rows) != set(expected):
        raise ValueError("MSI compiled " + label + " rows differ from the authored profile")


def _long_target(value):
    # Windows Installer uses short|long names, and directories may have a
    # separate source name after a colon. Compare the authored target name.
    return value.split(":", 1)[0].split("|")[-1]


def _file_target(value):
    # FileName uses Filename syntax, not Directory.DefaultDir's target:source
    # notation. A short|long name pair has exactly one nonempty separator.
    names = value.split("|")
    if (len(names) > 2 or any(not name for name in names)
            or any(ch in value for ch in ':\\/"<>?*')):
        raise ValueError("MSI compiled file target has invalid filename syntax")
    return names[-1]


def _ordinary_file_version(value):
    # Every authored file is its component's own key path. Version metadata
    # can be absent or numeric; a File identifier here would bind a companion
    # file instead of describing this file's version.
    return not value or (re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){0,3}", value)
                         and all(int(part) <= 65535 for part in value.split(".")))


def _number(value, minimum=0):
    if not re.fullmatch(r"[0-9]+", value) or int(value) < minimum:
        raise ValueError("MSI declared numeric table field is invalid")
    return int(value)


def _verify_tables(layout, data, word_count):
    if type(word_count) is not int or word_count < 0:
        raise ValueError("MSI Word Count Summary is invalid")
    props, directories, files, components, empty = layout
    names = _table_names(data["_Tables"], empty)
    if set(data) != (names - {"_Validation"}) | {"_Tables", "_Streams"}:
        raise ValueError("MSI compiled table observations are incomplete")
    _exact(data["Property"], set(props.items()), "property")
    actual_dirs = _keyed(data["Directory"])
    if (set(actual_dirs) != set(directories) | {"TARGETDIR", "ProgramFiles64Folder"}
            or actual_dirs["TARGETDIR"] != ("", "SourceDir")
            or actual_dirs["ProgramFiles64Folder"] != ("TARGETDIR", "PFiles64")):
        raise ValueError("MSI compiled directory membership or standard root anchor differs")
    for key, (parent, name) in directories.items():
        actual_parent, actual_name = actual_dirs[key]
        if (actual_parent, _long_target(actual_name)) != (parent, name):
            raise ValueError("MSI compiled directory target differs from the authored recipe")
    actual_files = _keyed(data["File"])
    if set(actual_files) != set(files):
        raise ValueError("MSI compiled file membership differs")
    sequences, declared_bytes = set(), 0
    for key, (component, name) in files.items():
        actual_component, actual_name, size, sequence, attributes, version = actual_files[key]
        flags = _number(attributes)
        # Word Count Summary bit 1 supplies the default source type; an
        # explicit compressed File flag overrides it. An uncompressed flag
        # (including both flags set) never qualifies as embedded media.
        if (actual_component != component or _file_target(actual_name) != name
                or not flags & 512 or flags & 8192
                or not (flags & 16384 or word_count & 2)):
            raise ValueError("MSI compiled file owner, target or media attribute differs")
        if not _ordinary_file_version(version):
            raise ValueError("MSI compiled file version is not ordinary key-path metadata")
        sequences.add(_number(sequence, 1))
        declared_bytes += _number(size)
    if sequences != set(range(1, len(files) + 1)):
        raise ValueError("MSI compiled file sequence differs")
    if _keyed(data["Component"]) != components:
        raise ValueError("MSI compiled component identity or owner differs")
    _exact(data.get("CreateFolder", []), empty, "empty directory")
    _exact(data["FeatureComponents"], {("RetainedData", key) for key in components}, "feature component")
    _exact(data["Feature"], {("RetainedData", "", "1", "", "0")}, "feature")
    for table, expected in _ACTIONS.items():
        ranked = sorted((_number(sequence, 1), action, condition)
                        for action, condition, sequence in data[table])
        if (len({position for position, _, _ in ranked}) != len(ranked)
                or [(action, condition) for _, action, condition in ranked]
                != [(action, "") for action in expected.split()]):
            raise ValueError("MSI standard action order, condition or membership differs")

    media = sorted((_number(disk, 1), _number(last, 1), cabinet, source)
                   for disk, last, cabinet, source in data["Media"])
    last_sequence, cabinets = 0, set()
    for index, (disk, last, cabinet, source) in enumerate(media, 1):
        if (disk != index or not last_sequence < last <= len(files)
                or source or not cabinet.startswith("#") or len(cabinet) == 1
                or cabinet[1:] in cabinets):
            raise ValueError("MSI media does not identify distinct embedded cabinets")
        last_sequence = last
        cabinets.add(cabinet[1:])
    if last_sequence != len(files):
        raise ValueError("MSI media sequence does not cover the authored file table")
    _exact(data["_Streams"], {(name,) for name in cabinets | {"\x05SummaryInformation"}}, "embedded stream")
    hashes = _keyed(data.get("MsiFileHash", []))
    if not set(hashes) <= set(files) or any(options != ("0",) for options in hashes.values()):
        raise ValueError("MSI compiler hash rows refer outside the authored file table")
    return declared_bytes, len(cabinets)


def qualify_msi_tables(path: Path, *, recipe: wix_data_recipe.WindowsInstallerRecipe,
                       detached_seal: bytes,
                       observation: release_manifest.MsiObservation) -> MsiTableObservation:
    """Qualify the fixed compiled data-table layout of the already observed MSI.

    The caller supplies the independently selected metadata observation and
    recipe; the same held artifact digest/size is checked before any table
    query. Only the Word Count Summary's compression default is read in
    addition to fixed tables, not identity metadata again. No CAB data/stream
    read, actual payload version verification, extraction, execution,
    deployment authority or whole-payload qualification follows.
    """
    _require_recipe(recipe)
    observed = _match_msi_recipe(recipe, observation)
    layout = _layout(recipe, detached_seal)
    with _pinned_msi(path, observed.sha256, observed.size) as selected:
        data, word_count = _read_msi_tables(selected, observed.size, layout)
        declared_bytes, cabinets = _verify_tables(layout, data, word_count)
        _, directories, files, components, _ = layout
        return MsiTableObservation(observed, recipe.candidate_id, recipe.seal_sha256,
                                   len(files), len(directories) - 3, len(components),
                                   declared_bytes, cabinets)

"""Orche's shared bundled-Python entry; pack policy stays in install.py.

This is a local payload consistency check, NOT publisher authentication. The
channel must authenticate the complete release before executing its interpreter.
"""
from __future__ import annotations

from contextlib import ExitStack
import importlib.util
import hashlib
import json
import ntpath
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import platform
import re
import stat
import subprocess
import sys
from typing import NamedTuple


PUBLICATION_MATCHER_TARGET = 'windows-x64'
PUBLICATION_MATCHER_PATH = 'native/orche-publication-match.exe'
PUBLICATION_MATCHER_NOTICES = 'native/THIRD-PARTY-NOTICES.txt'
RETAINED_COPY_TARGET = 'windows-x64'
RETAINED_COPY_PATH = 'native/orche-retained-copy.dll'
RETAINED_COPY_NOTICES = 'native/RETAINED-COPY-NOTICES.txt'
JOURNAL_DLL = 'orche-hotship-journal.dll'
JOURNAL_NOTICES = 'HOTSHIP-JOURNAL-NOTICES.txt'
JOURNAL_BUILD_RECORD = 'hotship-journal-build.json'
OPERATIONS_EXE = 'orche-native.exe'
OPERATIONS_NOTICES = 'THIRD-PARTY-NOTICES.txt'
OPERATIONS_BUILD_RECORD = 'orche-native-build.json'
RESIDENT_PATH = 'native/resident-host'
RESIDENT_EXE = 'orche-resident-host.exe'
RESIDENT_NOTICES = 'RESIDENT-HOST-NOTICES.txt'
RESIDENT_RECORD = 'resident-host-build.json'
RESIDENT_MEMBERS = (RESIDENT_EXE, RESIDENT_NOTICES, RESIDENT_RECORD)
_MANIFEST_V3_FIELDS = {'schemaVersion', 'product', 'release', 'target', 'python', 'entry',
                       'runtimeProfile', 'runtimeEvidence', 'runtimeEvidenceSha256'}


def _publication_matcher_record(target: str, digest: object) -> dict:
    if (target != PUBLICATION_MATCHER_TARGET or type(digest) is not str
            or re.fullmatch(r'[0-9a-f]{64}', digest) is None):
        raise ValueError('Publication matcher requires a Windows x64 target and qualified SHA-256')
    return {'path': PUBLICATION_MATCHER_PATH, 'sha256': digest}


def _retained_copy_record(target: str, digest: object, notices_digest: object) -> dict:
    if (target != RETAINED_COPY_TARGET
            or any(type(value) is not str or re.fullmatch(r'[0-9a-f]{64}', value) is None
                   for value in (digest, notices_digest))):
        raise ValueError('Retained copy requires a Windows x64 target and both qualified SHA-256 values')
    return {'path': RETAINED_COPY_PATH, 'sha256': digest,
            'notices': RETAINED_COPY_NOTICES, 'noticesSha256': notices_digest}


def _direct_regular_file(info) -> bool:
    return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _ordinary_native_member(path: Path, *, label: str = 'Publication matcher'):
    # The release directory owner excludes competing writers. Observe ordinary
    # paths directly rather than following a static link/reparse substitution.
    for directory in path.parents:
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode)
                or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError(f'{label} parent is not an ordinary directory')
    info = path.lstat()
    if not _direct_regular_file(info):
        raise ValueError(f'{label} is not a direct ordinary file')
    return info


def _verify_native_notices(path: Path, digest: str, *, label: str) -> Path:
    info = _ordinary_native_member(path, label=label)
    with path.open('rb') as stream:
        if not info.st_size or hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
            raise ValueError(f'{label} notices differ from the qualified SHA-256')
    return path


def verify_publication_matcher_notices(path: Path, digest: str) -> Path:
    return _verify_native_notices(path, digest, label='Publication matcher')


def _verify_windows_x64_executable(path: Path, digest: str, *, label: str,
                                  dynamic_library: bool = False) -> Path:
    info = _ordinary_native_member(path, label=label)
    with path.open('rb') as stream:
        dos = stream.read(64)
        if len(dos) != 64 or dos[:2] != b'MZ':
            raise ValueError(f'{label} is not a Windows x64 executable image')
        pe = int.from_bytes(dos[60:64], 'little')
        if pe < len(dos) or pe + 26 > info.st_size:
            raise ValueError(f'{label} has an invalid executable header')
        stream.seek(pe)
        image = stream.read(26)
        characteristics = int.from_bytes(image[22:24], 'little')
        if (len(image) != 26 or image[:4] != b'PE\0\0'
                or int.from_bytes(image[4:6], 'little') != 0x8664
                or int.from_bytes(image[20:22], 'little') < 2
                or characteristics & 0x2002 != (0x2002 if dynamic_library else 0x0002)
                or int.from_bytes(image[24:26], 'little') != 0x20B):
            raise ValueError(f'{label} is not a Windows x64 executable image')
        stream.seek(0)
        if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
            raise ValueError(f'{label} differs from the qualified SHA-256')
    return path


def verify_publication_matcher(path: Path, digest: str) -> Path:
    return _verify_windows_x64_executable(path, digest, label='Publication matcher')


def publication_matcher(root: Path, data: dict) -> Path | None:
    record = data.get('publicationMatcher')
    if record is None:
        return None
    matcher = verify_publication_matcher(root / PUBLICATION_MATCHER_PATH, record['sha256'])
    verify_publication_matcher_notices(root / PUBLICATION_MATCHER_NOTICES,
                                       data['publicationMatcherNoticesSha256'])
    return matcher


def verify_retained_copy(path: Path, digest: str) -> Path:
    return _verify_windows_x64_executable(path, digest, label='Retained copy module', dynamic_library=True)


def verify_retained_copy_notices(path: Path, digest: str) -> Path:
    return _verify_native_notices(path, digest, label='Retained copy')


def retained_copy(root: Path, data: dict) -> Path | None:
    record = data.get('retainedCopy')
    if record is None:
        return None
    module = verify_retained_copy(root / RETAINED_COPY_PATH, record['sha256'])
    verify_retained_copy_notices(root / RETAINED_COPY_NOTICES, record['noticesSha256'])
    return module


def _native_journal_record(target: str, digest: object) -> dict:
    if (target != 'windows-x64' or type(digest) is not str
            or re.fullmatch(r'[0-9a-f]{64}', digest) is None):
        raise ValueError('Native journal requires a qualified Windows x64 build record')
    return {'abi': 1, 'buildRecordSha256': digest}


def _native_build_record(record: Path, digest: str, *, feature: str, hashes: tuple[str, ...],
                         label: str) -> dict:
    info = _ordinary_native_member(record, label=label + ' build record')
    if not 0 < info.st_size <= 4096:
        raise ValueError(f'{label} build record exceeds its bound')
    with record.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        raw = stream.read(4097)
    if (not os.path.samestat(info, opened) or len(raw) != info.st_size
            or hashlib.sha256(raw).hexdigest() != digest):
        raise ValueError(f'{label} build record differs from its qualified SHA-256')
    data = json.loads(raw)
    fields = {'schemaVersion', 'target', 'profile', 'feature', *hashes}
    if (type(data) is not dict or set(data) != fields or type(data['schemaVersion']) is not int
            or data['schemaVersion'] != 1 or data['target'] != 'windows-x64' or data['profile'] != 'release'
            or data['feature'] != feature
            or any(type(data[k]) is not str or re.fullmatch(r'[0-9a-f]{64}', data[k]) is None for k in hashes)
            or raw != (json.dumps(data, sort_keys=True, separators=(',', ':')) + '\n').encode()):
        raise ValueError(f'Invalid qualified {label.lower()} build record')
    return data


def verify_native_journal(directory: Path, target: str, digest: str) -> dict:
    """Verify a fixed native asset set; verification never loads the library."""
    _native_journal_record(target, digest)
    data = _native_build_record(directory / JOURNAL_BUILD_RECORD, digest, label='Native journal',
                                feature='hotship-journal-module',
                                hashes=('cargoLockSha256', 'nativeSourceSha256', 'librarySha256', 'noticesSha256'))
    _verify_windows_x64_executable(directory / JOURNAL_DLL, data['librarySha256'],
                                   label='Native journal module', dynamic_library=True)
    _verify_native_notices(directory / JOURNAL_NOTICES, data['noticesSha256'], label='Native journal')
    return data


def native_journal(root: Path, manifest: dict) -> dict | None:
    record = manifest.get('nativeJournal')
    if record is None:
        return None
    return verify_native_journal(root / 'native', manifest['target'], record['buildRecordSha256'])


def _native_operations_record(target: str, executable: object, notices: object, build: object) -> dict:
    if (target != 'windows-x64' or any(type(value) is not str or re.fullmatch(r'[0-9a-f]{64}', value) is None
                                       for value in (executable, notices, build))):
        raise ValueError('Native operations require the qualified Windows x64 asset and build digests')
    return {'path': 'native/' + OPERATIONS_EXE, 'sha256': executable,
            'notices': 'native/' + OPERATIONS_NOTICES, 'noticesSha256': notices, 'buildRecordSha256': build}


def verify_native_operations(directory: Path, target: str, digest: str) -> dict:
    """Check an independently pinned dispatcher without executing it or selecting a hook."""
    if target != 'windows-x64' or type(digest) is not str or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError('Invalid native operations qualification')
    data = _native_build_record(
        directory / OPERATIONS_BUILD_RECORD, digest, label='Native operations', feature='native-dispatcher',
        hashes=('cargoLockSha256', 'nativeSourceSha256', 'matcherSourceSha256', 'reminderSourceSha256',
                'reminderPayloadSha256', 'executableSha256', 'noticesSha256'))
    _verify_windows_x64_executable(directory / OPERATIONS_EXE, data['executableSha256'], label='Native operations')
    notice = _verify_native_notices(directory / OPERATIONS_NOTICES, data['noticesSha256'], label='Native operations')
    with notice.open('rb') as stream:
        if (not stream.readline(4097).endswith(b'\n')
                or stream.readline(4097).rstrip(b'\r\n') != b'Artifact SHA-256: ' + data['executableSha256'].encode()):
            raise ValueError('Native operations notices do not identify this executable')
    return data


def _resident_record(target: str, pin: object) -> dict:
    if target != 'windows-x64' or type(pin) is not str or re.fullmatch(r'[0-9a-f]{64}', pin) is None:
        raise ValueError('Resident host requires an independently selected Windows x64 build record')
    return {'buildRecordSha256': pin}


def verify_resident_host(directory: Path, target: str, pin: str) -> dict:
    """Fixed ordinary data only. The caller selects the build record; no image is loaded."""
    _resident_record(target, pin)
    proof = _native_build_record(
        directory / RESIDENT_RECORD, pin, label='Resident host', feature='resident-host-lifecycle',
        hashes=('nativeSourceSha256', 'cargoLockSha256', 'executableSha256', 'noticesSha256'))
    if {p.name for p in directory.iterdir()} != set(RESIDENT_MEMBERS):
        raise ValueError('Resident host requires its three exact ordinary members')
    _verify_windows_x64_executable(directory / RESIDENT_EXE, proof['executableSha256'], label='Resident host')
    _verify_native_notices(directory / RESIDENT_NOTICES, proof['noticesSha256'], label='Resident host')
    return proof


def native_operations(root: Path, data: dict) -> dict | None:
    record = data.get('nativeOperations')
    if record is None:
        return None
    proof = verify_native_operations(root / 'native', data['target'], record['buildRecordSha256'])
    if (proof['executableSha256'] != record['sha256'] or proof['noticesSha256'] != record['noticesSha256']
            or os.path.lexists(root / PUBLICATION_MATCHER_PATH)):
        raise ValueError('Native operations must have one unambiguous qualified executable and notices')
    return proof


def current_target() -> str:
    system = {'win32': 'windows', 'linux': 'linux', 'darwin': 'macos'}.get(sys.platform)
    machine = platform.machine().lower()
    arch = {'amd64': 'x64', 'x86_64': 'x64', 'arm64': 'arm64', 'aarch64': 'arm64'}.get(machine)
    if system is None or arch is None:
        raise ValueError('Unsupported operating system or architecture')
    return f'{system}-{arch}'


def _member(root: Path, relative: object) -> Path:
    if type(relative) is not str or not relative or '\\' in relative or ':' in relative:
        raise ValueError('Invalid bundle-relative path')
    path = PurePosixPath(relative)
    if path.is_absolute() or '..' in path.parts or any(ord(c) < 32 for c in relative):
        raise ValueError('Invalid bundle-relative path')
    result = root.joinpath(*path.parts)
    resolved = result.resolve(strict=True)
    if not resolved.is_relative_to(root) or not resolved.is_file():
        raise ValueError('Bundle member is missing or escapes the bundle')
    return result


def _read_bundle_manifest(root: Path):
    with _member(root, 'bundle.json').open('rb') as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        raise ValueError('Bundle manifest exceeds its size limit')
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Duplicate bundle field')
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique)


def _manifest(root: Path, *, retain_only: bool = False, resident_host_build_sha256: str | None = None) -> dict:
    data = _read_bundle_manifest(root)
    version = data.get('schemaVersion') if type(data) is dict else None
    fields = _MANIFEST_V3_FIELDS
    matcher = version == 4 or (version in (6, 7) and 'publicationMatcher' in data)
    operations = version in (9, 10)
    retention = version == 6 or (version in (7, 9) and 'retainedCopy' in data)
    journal = version in (7, 10) or (version == 9 and 'nativeJournal' in data)
    if version == 11 or resident_host_build_sha256 is not None:
        if (version != 11 or retain_only is not True or data.get('release') != 'development'
                or data.get('python') != 'python/python.exe' or data.get('residentHost') !=
                    _resident_record(data.get('target'), resident_host_build_sha256)):
            raise ValueError('Resident host requires the exact development data-only selection')
        fields = fields | {'residentHost'}
    if operations:
        if version == 9 and (retain_only is not True or data.get('python') != 'python/python.exe'):
            raise ValueError('Native operations bundles are for retention only')
        if version == 10 and (data.get('release') != 'development' or data.get('python') != 'python/python.exe'):
            raise ValueError('Development operations require the bundled Windows interpreter and development release')
        fields = fields | {'nativeOperations'}
    if matcher:
        fields = fields | {'publicationMatcher', 'publicationMatcherNoticesSha256'}
    if retention:
        fields = fields | {'retainedCopy'}
    if journal:
        fields = fields | {'nativeJournal'}
    if (type(version) is not int or version not in (3, 4, 6, 7, 9, 10, 11)
        or set(data) != fields
        or data['runtimeProfile'] != 'cpython-stdlib-only'
        or data['product'] != 'Orche' or type(data['release']) is not str or not data['release'].strip()
        or data['runtimeEvidence'] != 'runtime-evidence.json'
        or type(data['runtimeEvidenceSha256']) is not str
        or data['target'] != current_target() or data['entry'] != 'app/install.py'):
        raise ValueError('Unsupported or mismatched bundle manifest')
    if matcher:
        record = data['publicationMatcher']
        if (type(record) is not dict
                or record != _publication_matcher_record(data['target'], record.get('sha256'))):
            raise ValueError('Invalid publication matcher record')
        notice_digest = data['publicationMatcherNoticesSha256']
        if type(notice_digest) is not str or re.fullmatch(r'[0-9a-f]{64}', notice_digest) is None:
            raise ValueError('Invalid publication matcher notices record')
    if retention:
        record = data['retainedCopy']
        if (type(record) is not dict or record != _retained_copy_record(
                data['target'], record.get('sha256'), record.get('noticesSha256'))):
            raise ValueError('Invalid retained copy record')
    if operations:
        record = data['nativeOperations']
        if (type(record) is not dict or record != _native_operations_record(
                data['target'], record.get('sha256'), record.get('noticesSha256'), record.get('buildRecordSha256'))):
            raise ValueError('Invalid native operations record')
    if journal:
        record = data['nativeJournal']
        if (type(record) is not dict or type(record.get('abi')) is not int
                or record != _native_journal_record(data['target'], record.get('buildRecordSha256'))):
            raise ValueError('Invalid native journal manifest record')
    evidence = _member(root, data['runtimeEvidence']).read_bytes()
    if hashlib.sha256(evidence).hexdigest() != data['runtimeEvidenceSha256']:
        raise ValueError('Runtime evidence bytes differ from the bundle manifest')
    return data


def _check_native_pair(operations: dict, journal: dict) -> None:
    if any(operations[k] != journal[k] for k in ('nativeSourceSha256', 'cargoLockSha256')):
        raise ValueError('Native journal and operations refer to different Cargo inputs')


def _native_assets(root: Path, data: dict) -> tuple[dict | None, dict | None]:
    operations = native_operations(root, data)
    journal = native_journal(root, data)
    if data['schemaVersion'] == 10:
        _check_native_pair(operations, journal)
    return operations, journal


def resolve_retained_reminder(root: Path, *, release: str, digest: str) -> Path:
    """Read-only: check the explicit release selection, never activate an operation."""
    if not root.is_absolute() or root.resolve(strict=True) != root:
        raise ValueError('Native reminder requires a direct retained directory')
    for member in ('bundle.json', 'runtime-evidence.json'):
        _ordinary_native_member(root / member, label='Retained bundle metadata')
    data = _manifest(root)
    if (data['schemaVersion'] != 10 or data['release'] != release
            or data['nativeOperations']['sha256'] != digest):
        raise ValueError('Retained reminder does not match the explicit release and digest')
    _native_assets(root, data)
    return root / 'native' / OPERATIONS_EXE


def resolve_launch(root: Path, executable: Path, qualified_journal: dict | None = None, *,
                   retain_only: bool = False) -> tuple[Path, Path]:
    root = root.resolve(strict=True)
    data = _manifest(root, retain_only=retain_only)
    publication_matcher(root, data)
    retained_copy(root, data)
    _, journal = _native_assets(root, data)
    python = _member(root, data['python'])
    entry = _member(root, data['entry'])
    if not os.path.samefile(python, executable):
        raise ValueError('Launch with this bundle\'s Python; no system fallback')
    if retain_only and 'nativeOperations' in data:
        return python, _member(root, 'launch.py')  # Never expose the installer entry for a retention-only asset.
    if qualified_journal is not None and journal is not None:
        qualified_journal.update(journal)
    return python, entry


def _distribution_module(root: Path, relative: str, name: str):
    path = _member(root, relative)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _assemble_retained_bundle(root, destination, data, builder=None, *, resident_host_build_sha256=None):
    helper = publication_matcher(root, data)
    helper_options = ({'publication_matcher': helper,
                       'publication_matcher_sha256': data['publicationMatcher']['sha256'],
                       'publication_matcher_notices': root / PUBLICATION_MATCHER_NOTICES,
                       'publication_matcher_notices_sha256': data['publicationMatcherNoticesSha256']}
                      if helper is not None else {})
    helper_options['_retaining'] = True
    adapter = retained_copy(root, data)
    if adapter is not None:
        record = data['retainedCopy']
        helper_options.update(retained_copy=adapter, retained_copy_sha256=record['sha256'],
                              retained_copy_notices=root / RETAINED_COPY_NOTICES,
                              retained_copy_notices_sha256=record['noticesSha256'])
    operations, journal = _native_assets(root, data)
    if journal is not None:
        helper_options.update(journal_assets=root / 'native',
                              journal_build_sha256=data['nativeJournal']['buildRecordSha256'])
    if operations is not None:
        if data['schemaVersion'] == 10:
            helper_options['_development_operations'] = True
        helper_options.update(native_operations_assets=root / 'native',
                              native_operations_build_sha256=data['nativeOperations']['buildRecordSha256'])
    if data['schemaVersion'] == 11:
        if builder is None:
            raise ValueError('Resident host retention requires the independent data receiver')
        helper_options.update(resident_host_assets=root / RESIDENT_PATH,
                              resident_host_build_sha256=resident_host_build_sha256)
    if builder is None:
        builder = _distribution_module(root, 'app/scripts/distribution/build.py', 'orche_bundle_build')
    return builder.build(root / 'app', root / 'python', destination,
                                target=data['target'], release=data['release'],
                                runtime_evidence=_member(root, data['runtimeEvidence']),
                                **helper_options)


class _SharedRuntimeOwnerError(ValueError):
    """The local shared-runtime directory is not safely managed by this owner."""


def _prepare_windows_shared_runtime(destination: Path) -> Path:
    """Provision only the explicit common-folder Orche release layout."""
    if sys.platform != 'win32':
        return destination
    if (not destination.name or destination.name == '..' or ntpath.isreserved(destination.name)
            or destination.parent.name.casefold() != 'releases'
            or destination.parent.parent.name.casefold() != 'orche'):
        return destination
    try:
        common = _windows_known_folder('shared')
    except (OSError, ValueError):
        # No authoritative classification: preserve the existing explicit
        # owner-managed directory contract, not a new placement claim.
        return destination
    if destination.parent != common / 'Orche' / 'releases':
        return destination
    shared = common / 'Orche'
    if os.path.lexists(shared):
        # Existing locations are neither resecured nor owner-qualified here.
        return destination
    _windows_create_shared_runtime_root(common, shared)
    return destination


def _windows_create_shared_runtime_root(common: Path, shared: Path) -> None:
    """Create and verify a new root before exclusive promotion; no existing ACL edits."""
    import ctypes
    from ctypes import wintypes
    import uuid

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    advapi = ctypes.WinDLL('advapi32', use_last_error=True)

    def bind(dll, name, args, result=wintypes.BOOL):
        function = getattr(dll, name)
        function.argtypes, function.restype = args, result
        return function

    pointer = ctypes.c_void_p
    handle = wintypes.HANDLE
    dword = wintypes.DWORD
    boolean = wintypes.BOOL
    p_pointer, p_dword = ctypes.POINTER(pointer), ctypes.POINTER(dword)
    process = bind(kernel, 'GetCurrentProcess', [], handle)
    close = bind(kernel, 'CloseHandle', [handle])
    free = bind(kernel, 'LocalFree', [pointer], pointer)
    open_token = bind(advapi, 'OpenProcessToken', [handle, dword, ctypes.POINTER(handle)])
    token_info = bind(advapi, 'GetTokenInformation', [handle, dword, pointer, dword, p_dword])
    sid_text = bind(advapi, 'ConvertSidToStringSidW', [pointer, ctypes.POINTER(wintypes.LPWSTR)])
    convert = bind(advapi, 'ConvertStringSecurityDescriptorToSecurityDescriptorW',
                   [wintypes.LPCWSTR, dword, p_pointer, p_dword])
    render = bind(advapi, 'ConvertSecurityDescriptorToStringSecurityDescriptorW',
                  [pointer, dword, dword, ctypes.POINTER(wintypes.LPWSTR), p_dword])
    get_security = bind(advapi, 'GetFileSecurityW',
                        [wintypes.LPCWSTR, dword, pointer, dword, p_dword])
    get_owner = bind(advapi, 'GetSecurityDescriptorOwner',
                     [pointer, p_pointer, ctypes.POINTER(boolean)])
    get_dacl = bind(advapi, 'GetSecurityDescriptorDacl',
                    [pointer, ctypes.POINTER(boolean), p_pointer, ctypes.POINTER(boolean)])
    get_ace = bind(advapi, 'GetAce', [pointer, dword, p_pointer])

    def check(success):
        if not success:
            raise ctypes.WinError(ctypes.get_last_error())

    def as_sid(value):
        output = wintypes.LPWSTR()
        check(sid_text(value, ctypes.byref(output)))
        try:
            return output.value
        finally:
            free(output)

    token = handle()
    check(open_token(process(), 0x0008, ctypes.byref(token)))  # TOKEN_QUERY
    try:
        required = dword()
        token_info(token, 1, None, 0, ctypes.byref(required))  # TokenUser
        if not required.value:
            raise ctypes.WinError(ctypes.get_last_error())
        buffer = ctypes.create_string_buffer(required.value)
        check(token_info(token, 1, buffer, required, ctypes.byref(required)))
        user = as_sid(ctypes.cast(buffer, ctypes.POINTER(pointer)).contents)
    finally:
        check(close(token))

    owner_dacl = 5  # OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION
    descriptor = pointer()
    # The actual token user, not its possibly elevated default owner, manages
    # the tree. Other ordinary local users retain read and execute.
    sddl = (f'O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)'
            '(A;OICI;FA;;;BA)(A;OICI;FRFX;;;BU)')
    check(convert(sddl, 1, ctypes.byref(descriptor), None))

    def ordinary(path):
        metadata = path.lstat()
        if (not stat.S_ISDIR(metadata.st_mode)
                or getattr(metadata, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise _SharedRuntimeOwnerError('Shared runtime ancestor is not an ordinary directory')

    def security(path):
        ordinary(path)
        required = dword()
        get_security(str(path), owner_dacl, None, 0, ctypes.byref(required))
        if not required.value:
            raise ctypes.WinError(ctypes.get_last_error())
        value = ctypes.create_string_buffer(required.value)
        check(get_security(str(path), owner_dacl, value, required, ctypes.byref(required)))
        return value

    def canonical(value):
        output = wintypes.LPWSTR()
        check(render(value, 1, owner_dacl, ctypes.byref(output), None))
        try:
            return output.value
        finally:
            free(output)

    def verify_parent_authority(value):
        # A protected child still depends on the parent's replacement authority.
        # Handle the ordinary Windows folder ACL (allow/deny ACEs), not a new
        # general-purpose access-policy interpreter.
        owner, acl = pointer(), pointer()
        present, defaulted = boolean(), boolean()
        check(get_owner(value, ctypes.byref(owner), ctypes.byref(defaulted)))
        check(get_dacl(value, ctypes.byref(present), ctypes.byref(acl), ctypes.byref(defaulted)))
        trusted = {user, 'S-1-5-18', 'S-1-5-32-544'}  # account, SYSTEM, Administrators
        if not owner or as_sid(owner) not in trusted or not present.value or not acl:
            raise _SharedRuntimeOwnerError('Shared runtime parent is not owner-controlled')
        class AclSizeInformation(ctypes.Structure):
            _fields_ = [('count', dword), ('used', dword), ('free', dword)]

        class AccessAllowedAce(ctypes.Structure):
            _fields_ = [('kind', ctypes.c_ubyte), ('flags', ctypes.c_ubyte),
                        ('size', ctypes.c_ushort), ('mask', dword), ('sid_start', dword)]

        get_acl = bind(advapi, 'GetAclInformation', [pointer, pointer, dword, dword])
        size = AclSizeInformation()
        check(get_acl(acl, ctypes.byref(size), ctypes.sizeof(size), 2))
        for index in range(size.count):
            ace = pointer()
            check(get_ace(acl, index, ctypes.byref(ace)))
            entry = AccessAllowedAce.from_address(ace.value)
            if entry.kind == 1 or entry.flags & 0x08:
                continue  # Deny or inheritance-only ACEs do not grant replacement here.
            if entry.kind != 0:
                raise _SharedRuntimeOwnerError('Shared runtime parent has an unsupported access policy')
            # DELETE_CHILD, DELETE, WRITE_DAC, WRITE_OWNER, GENERIC_ALL.
            if entry.mask & 0x100d0040:
                sid = as_sid(pointer(ace.value + AccessAllowedAce.sid_start.offset))
                if sid not in trusted and sid != 'S-1-3-4':
                    raise _SharedRuntimeOwnerError('Shared runtime parent permits replacement by another owner')

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [('length', dword), ('descriptor', pointer), ('inherit', boolean)]

    create = bind(kernel, 'CreateDirectoryW', [wintypes.LPCWSTR, ctypes.POINTER(SecurityAttributes)])
    try:
        for ancestor in common.parents:
            ordinary(ancestor)
        verify_parent_authority(security(common))
        expected = canonical(descriptor)
        attributes = SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor, False)
        # Verify the exclusively created object before publishing its canonical
        # name. On failure keep only noncanonical diagnostic custody. A Windows
        # same-parent rename preserves the object's security and never replaces
        # an occupied destination. The assembler still creates each release.
        staging = common / ('.Orche-retain-' + uuid.uuid4().hex)
        check(create(str(staging), ctypes.byref(attributes)))
        if canonical(security(staging)) != expected:
            raise _SharedRuntimeOwnerError('New shared runtime directory has an unexpected owner policy')
        staging.rename(shared)
    finally:
        free(descriptor)


def retain_bundle(root: Path, destination: Path, *, builder=None) -> tuple[Path, Path]:
    """Copy into an explicitly selected permanent location before pack effects.

    Existing locations are never adopted or replaced. Old releases are retained;
    their registered hooks may still use them. Assembly has one implementation.
    """
    if not destination.is_absolute():
        raise ValueError('Retention requires an absolute destination')
    root = root.resolve(strict=True)
    data = _manifest(root, retain_only=True)
    # The ordinary launcher continues using its own bundled assembler.
    # A separately trusted receiver may explicitly supply its own builder.
    assembled = (_assemble_retained_bundle(root, destination, data) if builder is None
                 else _assemble_retained_bundle(root, destination, data, builder=builder))
    destination = assembled.resolve(strict=True)
    # Re-read the retained manifest and selected native member before handing
    # the output to either a retain-only caller or the retained launch.
    retained = _manifest(destination, retain_only=data['schemaVersion'] == 9)
    if any(retained.get(field) != data.get(field)
           for field in ('publicationMatcher', 'publicationMatcherNoticesSha256')):
        raise ValueError('Retained publication matcher or notices differ from the original')
    publication_matcher(destination, retained)
    if data['schemaVersion'] in (6, 7, 9, 10):
        if retained != data:
            raise ValueError('Retained bundle manifest differs from the original')
        retained_copy(destination, retained)
        _native_assets(destination, retained)
    return _member(destination, data['python']), _member(destination, 'launch.py')


def _validate_retained_coordinates(preparation, receiver, detached):
    """Interpret only ordinary local-drive syntax, without filesystem operations."""
    rows = tuple(map(PureWindowsPath, (preparation, receiver, detached)))
    for label, path in zip(('Preparation directory', 'Receiver directory', 'Detached seal'), rows):
        if (not re.fullmatch(r'[A-Za-z]:', path.drive) or path.root != '\\'
                or not path.name or any(part == '..' or ntpath.isreserved(part) for part in path.parts[1:])):
            raise ValueError(f'{label} must be an ordinary absolute Windows drive path')
    return rows


def _retained_kernel():
    import ctypes
    return ctypes.WinDLL('kernel32', use_last_error=True)


def _local_retained_volumes(kernel, coordinates):
    """Read mount metadata only; a drive letter by itself proves nothing."""
    import ctypes
    from ctypes import wintypes
    drive_type = kernel.GetDriveTypeW
    drive_type.argtypes, drive_type.restype = [wintypes.LPCWSTR], wintypes.UINT
    query = kernel.QueryDosDeviceW
    query.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    query.restype = wintypes.DWORD
    volume = kernel.GetVolumeNameForVolumeMountPointW
    volume.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    volume.restype = wintypes.BOOL
    selected = {}
    for drive in dict.fromkeys(path.drive.upper() for path in coordinates):
        anchor = drive + '\\'
        if drive_type(anchor) not in (2, 3, 6):  # local removable, fixed or RAM disk
            raise ValueError('Private retention requires a local drive, not a redirected drive')
        capacity = 256
        while True:
            answer = ctypes.create_unicode_buffer(capacity)
            if query(drive, answer, capacity):
                break
            if ctypes.get_last_error() != 122:  # insufficient buffer, not an absent mount
                raise ValueError('Cannot verify the private retention drive binding')
            capacity *= 2
        # A SUBST drive names a DOS path instead of a volume device. Reject
        # aliases of directories as well as redirected or opaque namespaces.
        device_root = '\\Device\\'
        target = answer.value
        if not target.casefold().startswith(device_root.casefold()) or (
                not target[len(device_root):] or '\\' in target[len(device_root):]):
            raise ValueError('Private retention requires a direct local volume, not a substituted drive')
        name = ctypes.create_unicode_buffer(50)  # volume GUID root plus terminating NUL
        if not volume(anchor, name, len(name)) or not re.fullmatch(
                r'\\\\\?\\Volume\{[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\}\\',
                name.value, re.IGNORECASE):
            raise ValueError('Cannot verify the local volume root for private retention')
        selected[drive] = name.value
    return selected


def _retained_directory_generation(namespace, handle):
    observed = namespace._windows_file_information(handle)
    if (not observed.dwFileAttributes & stat.FILE_ATTRIBUTE_DIRECTORY
            or observed.dwFileAttributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('A private retention ancestor is not an ordinary directory')
    return (observed.dwVolumeSerialNumber, (observed.nFileIndexHigh << 32) | observed.nFileIndexLow,
            (observed.ftCreationTime.dwHighDateTime << 32) | observed.ftCreationTime.dwLowDateTime)


def _held_retained_parent(namespace, kernel, stack, volume, coordinates, *, owner_control):
    """Walk relative to held ordinary directories; no mutable path is re-resolved."""
    owner = namespace.WindowsPrivateObjectOwnerV1
    current = owner._open_verified_handle(Path(volume), directory=True, share_delete=False)
    stack.callback(kernel.CloseHandle, current)
    chain = [_retained_directory_generation(namespace, current)]
    components = coordinates.parent.parts[1:]
    for index, name in enumerate(components):
        current = owner.open_relative(current, name, directory=True, create=False,
                                      read_only=True, read_control=owner_control and index + 1 == len(components))
        stack.callback(kernel.CloseHandle, current)
        chain.append(_retained_directory_generation(namespace, current))
    return current, chain


def _open_retained_seal(namespace, kernel, stack, parent, name, *, label='Detached seal'):
    import msvcrt
    handle = namespace.WindowsPrivateObjectOwnerV1.open_relative(
        parent, name, directory=False, create=False, read_only=True)
    try:
        observed = namespace._windows_file_information(handle)
        if (observed.dwFileAttributes & (stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT)
                or observed.nNumberOfLinks != 1):
            raise ValueError(f'{label} must be an ordinary single-link file')
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    try:
        stream = os.fdopen(fd, 'rb')
    except BaseException:
        os.close(fd)
        raise
    return stack.enter_context(stream)


class _HeldRetainedSlot(NamedTuple):
    path: Path
    generation: tuple[int, int, int]


def retain_private_slot(root: Path, preparation: Path, receiver: Path, detached: Path, pin: str) -> None:
    if sys.platform != 'win32':
        raise ValueError('Private retained copy requires an explicitly prepared Windows x64 bundle')
    coordinates = _validate_retained_coordinates(preparation, receiver, detached)
    kernel = _retained_kernel()
    mounted = _local_retained_volumes(kernel, coordinates)
    selected_volumes = tuple(mounted[path.drive.upper()] for path in coordinates)
    if selected_volumes[0].casefold() == selected_volumes[1].casefold():
        raise ValueError('Private retained copy requires two distinct local NTFS volumes')
    data = _manifest(root)
    if not (binary := retained_copy(root, data)):
        raise ValueError('Private retained copy requires an explicitly prepared Windows x64 bundle')
    # This code already belongs to the channel-authenticated running bundle.
    builder = _distribution_module(root, 'app/scripts/distribution/build.py', 'orche_bundle_build')
    namespace = _distribution_module(root, 'app/scripts/private_object_namespace.py',
                                     'orche_private_object_namespace')
    owner = namespace.WindowsPrivateObjectOwnerV1
    import ctypes
    from ctypes import wintypes
    kernel.CloseHandle.argtypes, kernel.CloseHandle.restype = [wintypes.HANDLE], wintypes.BOOL
    kernel.LocalFree.argtypes, kernel.LocalFree.restype = [ctypes.c_void_p], ctypes.c_void_p
    with ExitStack() as stack:
        original = owner._open_verified_handle(root, directory=True, share_delete=False)
        stack.callback(kernel.CloseHandle, original)
        original_generation = _retained_directory_generation(namespace, original)
        descriptor, expected_acl = owner.current_user_security_descriptor()
        stack.callback(kernel.LocalFree, descriptor)
        holders = tuple(_held_retained_parent(namespace, kernel, stack, volume, path, owner_control=index < 2)
                        for index, (volume, path) in enumerate(zip(selected_volumes, coordinates)))
        slots = []
        for index, (parent, chain) in enumerate(holders[:2]):
            owner.verify_handle_dacl(parent, expected_acl)
            if original_generation in chain:
                raise ValueError('Private scope must be outside the original bundle')
            relative = coordinates[index].parts[1:]
            physical = Path(PureWindowsPath(selected_volumes[index]).joinpath(*relative))
            slots.append(_HeldRetainedSlot(physical, chain[-1]))
        # The detached seal is opened only after every locality and ancestry
        # check. The verification consumes its original no-follow handle.
        stream = _open_retained_seal(namespace, kernel, stack, holders[2][0], coordinates[2].name)
        seal = builder.verify_payload_seal_stream(root, stream, pin)
        adapter = _distribution_module(root, 'app/scripts/distribution/native_retained_output.py',
                                       'orche_native_retained_output')
        def build_owned_stage(destination: Path) -> None:
            # Same stock assembler, but not the ordinary path presentation
            # readback: the native attempt and full seals hold this GUID name.
            if _assemble_retained_bundle(root, destination, data, builder) != destination:
                raise ValueError('Stock builder changed the admitted retained stage name')

        adapter.prepare(root, *slots, pin, seal=seal, runtime=builder, namespace=namespace,
                        binary=binary, binary_digest=data['retainedCopy']['sha256'],
                        verify_binary=verify_retained_copy, build_owned_stage=build_owned_stage)

def child_environment(source: dict[str, str]) -> dict[str, str]:
    result = {key: value for key, value in source.items() if not key.upper().startswith('PYTHON')}
    result.update(PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1')
    return result


def _exec_child(python: str, args: list[str], env: dict[str, str]) -> int:
    if sys.platform == 'win32':
        # Windows execve does not provide POSIX replacement/argv semantics.
        # A sequence without a shell preserves quoting and waits for the result.
        return subprocess.run(args, env=env).returncode
    os.execve(python, args, env)
    return 0


def _installer_intent(root: Path, args: list[str]):
    installer = _distribution_module(root, 'app/install.py', 'orche_bundle_install_intent')
    classify = getattr(installer, 'bundle_intent', None)
    if not callable(classify):
        raise ImportError('Missing argument classifier', name='install.bundle_intent')
    return installer, classify(args)


def _selected_commit_journal_factory(root: Path, digest: str):
    # Resolve the qualified owner only after the selected writer has proved an effect is pending.
    def create(transaction, binding_record):
        try:
            module = _distribution_module(root, 'app/scripts/installation/selected_commit_journal.py',
                                          'orche_bundle_selected_commit_journal')
            make = getattr(module, 'make_factory', None)
            if not callable(make):
                raise ValueError('E_SELECTED_COMMIT_JOURNAL_UNAVAILABLE')
            return make(_member(root, 'native/' + JOURNAL_DLL), digest)(transaction, binding_record)
        except ImportError as error:
            raise ValueError('E_SELECTED_COMMIT_JOURNAL_UNAVAILABLE') from error
    return create


def _windows_known_folder(scope: str) -> Path:
    """Resolve the selected Windows installation owner's native folder."""
    import ctypes
    import uuid

    folder_id = {
        'user': 'f1b32785-6fba-4fcf-9d55-7b8e7f157091',  # LocalAppData
        'machine': '905e63b6-c1bf-494e-b29c-65b732d3d21a',  # ProgramFiles
        'shared': '62ab5d82-fdc1-4dc3-a9dd-070d1d495d97',  # ProgramData
    }[scope]
    folder = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(folder_id).bytes_le)
    try:
        get_path = ctypes.WinDLL('shell32').SHGetKnownFolderPath
        free = ctypes.WinDLL('ole32').CoTaskMemFree
    except (OSError, AttributeError) as error:
        raise ValueError('Windows runtime folder is unavailable') from error
    get_path.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p,
                        ctypes.POINTER(ctypes.c_wchar_p)]
    get_path.restype = ctypes.c_long
    free.argtypes = [ctypes.c_void_p]
    free.restype = None
    result = ctypes.c_wchar_p()
    try:
        if get_path(ctypes.byref(folder), 0, None, ctypes.byref(result)) != 0 or not result.value:
            raise ValueError('Windows runtime folder is unavailable')
        path = Path(result.value)
        if not path.is_absolute():
            raise ValueError('Windows runtime folder is not absolute')
        return path
    finally:
        free(ctypes.cast(result, ctypes.c_void_p))


def _prepared_candidate_identity(root: Path, *, retain_only: bool = False, resident_host_build_sha256=None) -> str:
    """Read the existing prepared-candidate identity and manifest binding only."""
    candidate = _member(root, 'candidate-inputs.json')
    if not _direct_regular_file(candidate.lstat()):
        raise ValueError('Candidate inputs are not an ordinary file')
    with candidate.open('rb') as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        raise ValueError('Candidate inputs exceed their size limit')
    data = json.loads(raw)
    manifest = _manifest(root, retain_only=retain_only, resident_host_build_sha256=resident_host_build_sha256)
    if (type(data) is not dict
            or set(data) != {'schema', 'sourceCommit', 'builder', 'target', 'release',
                             'runtimeEvidenceSha256', 'nativePins'}
            or data['schema'] != 'orche-candidate-inputs.v2'
            or type(data['sourceCommit']) is not str
            or re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', data['sourceCommit']) is None
            or type(data['builder']) is not dict or type(data['nativePins']) is not dict
            or set(data['builder']) != {'filesSha256', 'python', 'git'}
            or type(data['builder']['filesSha256']) is not dict
            or not data['builder']['filesSha256']
            or any(type(data['builder'][field]) is not str for field in ('python', 'git'))
            or any(type(pin) is not str or re.fullmatch(r'[0-9a-f]{64}', pin) is None
                   for pin in (*data['builder']['filesSha256'].values(), *data['nativePins'].values()))
            or (manifest['schemaVersion'] == 11 and
                data['nativePins'] != {'resident_host_build_sha256': resident_host_build_sha256})
            or any(data[field] != manifest[field] for field in
                   ('target', 'release', 'runtimeEvidenceSha256'))
            or (json.dumps(data, sort_keys=True, separators=(',', ':')) + '\n').encode('ascii') != raw):
        raise ValueError('Candidate inputs do not identify the selected bundle')
    return hashlib.sha256(raw).hexdigest()


def _default_retained_destination(root: Path, scope: str) -> Path:
    """Name a retained release by its prepared candidate, not a release label."""
    # This content identity only names the destination. It does not establish
    # publisher authentication or independently qualify a transferred payload.
    identity = _prepared_candidate_identity(root)
    base = _windows_known_folder(scope)
    if not base.is_absolute():
        raise ValueError('Windows runtime folder is not absolute')
    if scope == 'user':
        base = base / 'Programs'
    return base / 'Orche' / 'releases' / identity


def _ordinary_pack_install(args: list[str]) -> bool:
    # Argument validity remains with the existing installer-intent owner.
    # Only ordinary pack selection and options gain an implicit lifetime.
    ordinary = {'--clients', '--global', '-Global', '--target', '-Target',
                '--allow-unsafe-target', '-AllowUnsafeTarget', '--force', '-Force',
                '--no-hypothesis-hook', '-NoHypothesisHook', '--standalone-instructions'}
    # A menu may cancel after preview; do not implicitly retain before selection.
    flags = {arg.partition('=')[0] for arg in args if arg.startswith('-')}
    return '--clients' in flags and flags <= ordinary


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    scope = None
    if args and args[0] == '--runtime-scope':
        if len(args) < 2 or args[1] not in ('user', 'machine') or sys.platform != 'win32':
            print('Orche: --runtime-scope requires user or machine on Windows.', file=sys.stderr)
            return 2
        scope, args = args[1], args[2:]
    lifetime = args[0] if args else None
    lifetime_flags = ('--retain-only', '--retain-to', '--permanent-runtime', '--retain-private-slot')
    if ('--runtime-scope' in args or any(value.startswith('--runtime-scope=') for value in args)
            or (scope is not None and any(flag in args for flag in lifetime_flags))):
        print('Orche: select one runtime placement before installer options.', file=sys.stderr)
        return 2
    admitted = False
    try:
        root = Path(__file__).resolve().parent
        qualified_journal: dict = {}
        if lifetime == '--retain-only':
            python, entry = resolve_launch(root, Path(sys.executable), retain_only=True)
        else:
            python, entry = resolve_launch(root, Path(sys.executable), qualified_journal)
        admitted = True
        if lifetime == '--retain-private-slot':
            if len(args) != 5 or any(value.startswith('--') for value in args[1:]):
                print('Orche: --retain-private-slot requires PREPARATION_NEW_DIR RECEIVER_NEW_DIR '
                      'DETACHED_SEAL EXPECTED_SHA256 and no installer options.', file=sys.stderr)
                return 2
            try:
                retain_private_slot(root, *(Path(value) for value in args[1:4]), args[4])
            except (OSError, ValueError, UnicodeError) as error:
                print(f'Orche: private retained copy not confirmed: {error}. '
                      'No pack installation started; keep any private attempt for diagnosis.', file=sys.stderr)
                return 2
            print('Orche: verified retained copy prepared; no pack installation started.')
            return 0
        if lifetime == '--retain-only':
            if len(args) != 2 or not Path(args[1]).is_absolute():
                print('Orche: --retain-only requires exactly one absolute destination and no installer options.',
                      file=sys.stderr)
                return 2
            try:
                retain_bundle(root, _prepare_windows_shared_runtime(Path(args[1])))
            except (OSError, ValueError, UnicodeError) as error:
                # Report only a fixed category; exception details may contain private paths.
                if isinstance(error, _SharedRuntimeOwnerError):
                    category = 'shared runtime owner policy not established'
                elif isinstance(error, PermissionError):
                    category = 'permission denied'
                elif isinstance(error, FileExistsError):
                    category = 'file already exists'
                elif isinstance(error, FileNotFoundError):
                    category = 'file not found'
                elif isinstance(error, UnicodeError):
                    category = 'invalid text encoding'
                elif isinstance(error, ValueError):
                    category = 'invalid bundle or destination data'
                else:
                    category = 'I/O failure'
                print('Orche: retain-only copy, assembly or readback not confirmed. '
                      f'Reason category: {category}. '
                      'No pack installation started; an incomplete retained copy may remain.', file=sys.stderr)
                return 2
            print('Orche: bundle retained; no pack installation started.')
            return 0

        permanent = lifetime in ('--permanent-runtime', '--retain-to')
        destination = None
        if lifetime == '--permanent-runtime':
            args = args[1:]
        elif lifetime == '--retain-to':
            if len(args) < 2 or not Path(args[1]).is_absolute():
                print('Orche: --retain-to requires an absolute destination.', file=sys.stderr)
                return 2
            destination = Path(args[1])
            args = args[2:]
        if any(flag in args for flag in lifetime_flags):
            print('Orche: specify one runtime lifetime option before installer options.', file=sys.stderr)
            return 2
        help_requested = '--help' in args or '-h' in args
        dry_run = '--dry-run' in args or '-DryRun' in args
        try:
            installer, (intent, status, diagnostic, output) = _installer_intent(root, args)
        except (ImportError, OSError, ValueError) as exc:
            detail = type(exc).__name__
            if isinstance(exc, ImportError) and exc.name and re.fullmatch(r'[\w.]+', exc.name):
                detail += ': ' + exc.name
            print(f'Orche: cannot load bundled installer argument rules ({detail}); '
                  'nothing retained or started.', file=sys.stderr)
            return 2
        if intent == 'invalid':
            if output:
                print(output)
            if diagnostic:
                print(diagnostic, file=sys.stderr)
            return status
        if intent not in ('preview', 'may-apply'):
            print('Orche: unknown installer argument disposition; nothing retained or started.', file=sys.stderr)
            return 2
        read_only = intent == 'preview'
        if '--shared-hook-runtime' in args:
            if dry_run and destination is not None:
                print('Orche: shared-hook preview must use --permanent-runtime; '
                      '--retain-to would write a bundle.', file=sys.stderr)
                return 2
            if not permanent or help_requested or any(flag in args for flag in ('--uninstall', '--apply')):
                print('Orche: --shared-hook-runtime requires a pack installation with '
                      '--retain-to ABSOLUTE_DIRECTORY or --permanent-runtime.', file=sys.stderr)
                return 2
        if not permanent and not read_only and sys.platform == 'win32' and _ordinary_pack_install(args):
            if (root / 'candidate-inputs.json').exists():
                try:
                    destination = _default_retained_destination(root, scope or 'user')
                except (OSError, ValueError, UnicodeError):
                    print('Orche: automatic runtime placement could not be resolved. '
                          'No pack installation started.', file=sys.stderr)
                    return 2
                if os.path.lexists(destination):
                    print('Orche: default retained release is occupied. '
                          'Nothing adopted or overwritten; no pack installation started. '
                          'Independently verify the existing payload and candidate against '
                          'the original trusted seal and expected digest, and confirm '
                          'its local owner before using its launcher with --permanent-runtime. '
                          'Otherwise preserve it and select a new absolute directory with --retain-to.',
                          file=sys.stderr)
                    return 2
                permanent = True
        if not permanent and not read_only:
            print('Orche: apply requires --retain-to ABSOLUTE_DIRECTORY or '
                  '--permanent-runtime. Keep the selected runtime while installed hooks use it.',
                  file=sys.stderr)
            return 2
        if destination is not None and read_only:
            print('Orche: read-only command; bundle not retained.', file=sys.stderr)
        elif destination is not None:
            if lifetime == '--retain-to':
                destination = _prepare_windows_shared_runtime(destination)
            python, entry = retain_bundle(root, destination)
            # Explicit retention is the lifetime decision for the retained launch.
            args = ['--permanent-runtime', *args]
        elif qualified_journal and not read_only:
            bind = getattr(installer, 'bundle_selected_operation', None)
            if not callable(bind):
                raise ValueError('Missing bundled selected-operation owner')
            operation = bind(args)
            if operation is not None:
                # Preserve the stock install child's isolated interpreter and sanitized Python environment.
                source_env = dict(os.environ)
                clean_env = child_environment(source_env)
                if not sys.flags.isolated or not sys.dont_write_bytecode or source_env != clean_env:
                    return _exec_child(str(python), [str(python), '-I', '-B', str(root / 'launch.py'),
                                           '--permanent-runtime', *args], clean_env)
                return operation(_selected_commit_journal_factory(root, qualified_journal['librarySha256']))
        return _exec_child(str(python), [str(python), '-I', '-B', str(entry), *args],
                           child_environment(dict(os.environ)))
    except _SharedRuntimeOwnerError:
        print('Orche: shared runtime owner policy not established. No pack installation started.',
              file=sys.stderr)
        return 2
    except (OSError, ValueError, UnicodeError):
        if lifetime == '--retain-only' and not admitted:
            print('Orche: retain-only bundle or runner admission failed before copying. '
                  'No pack installation started.', file=sys.stderr)
        else:
            print('Orche: bundled runtime is unavailable or inconsistent. No pack installation started; an incomplete retained copy may remain.', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

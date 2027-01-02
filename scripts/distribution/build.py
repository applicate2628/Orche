"""Assemble a local Orche bundle; no downloads, installation, signing or activation.

Runtime input must be an independently qualified, standalone CPython runtime.
Inputs must remain quiescent and the destination-parent hierarchy exclusively
controlled throughout assembly/retention/launch. This local builder is not a
sandbox against a hostile concurrent writer and does not authenticate a release.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager, ExitStack
import hashlib
import importlib.util
import os
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
from typing import Literal, NamedTuple
import unicodedata

TARGETS = {
    'linux-x64': 'bin/python3', 'linux-arm64': 'bin/python3',
    'macos-x64': 'bin/python3', 'macos-arm64': 'bin/python3',
    'windows-x64': 'python.exe', 'windows-arm64': 'python.exe',
}
APP_INPUTS = ('install.py', 'scripts', 'src.codex', 'adapters', 'shared',
              'references-codex', 'docs', 'README.md',
              'INSTALL.md', 'RELEASE_NOTES.md', 'LICENSE', 'AGENTS.md', 'CLAUDE.md',
              'pyproject.toml', 'assets/branding')
IGNORE = shutil.ignore_patterns('__pycache__', '*.pyc', '.DS_Store')

PYTHON_PACKAGE_DIRS = frozenset({'site-packages', 'dist-packages'})
RUNTIME_PROFILE = 'cpython-stdlib-only'
ACTIVE_DISTRIBUTION_FILES = frozenset({'build.py', 'launch.py', 'README.md', 'notices'})

SH = '''#!/bin/sh
set -eu
case "$0" in
  */*) directory=${0%/*} ;;
  *) directory=. ;;
esac
root=$(CDPATH= cd -P "$directory" && pwd)
exec "$root/python/bin/python3" -I -B "$root/launch.py" "$@"
'''
PS = '''# Orche: local launcher, not a downloader or a second installer.
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'python/python.exe') -I -B (Join-Path $PSScriptRoot 'launch.py') @args
exit $LASTEXITCODE
'''


def _ordinary_directory_path(path: Path, *, missing_ok: bool = False) -> Path:
    """Reject static alias/reparse traversal and return the deepest existing directory."""
    existing = Path(path.anchor)
    for part in (*reversed(path.parents), path):
        try:
            metadata = part.lstat()
        except FileNotFoundError:
            if missing_ok:
                continue
            raise
        if (getattr(metadata, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not stat.S_ISDIR(metadata.st_mode)):
            raise ValueError('Bundle roots and destination parents must be ordinary directories')
        existing = part
    return existing


def _validate_tree(path: Path, boundary: Path, *, runtime: bool = False, ignore=None) -> None:
    metadata = path.lstat()
    if getattr(metadata, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('Reparse points are not bundle inputs')
    if runtime:
        name = path.name.casefold()
        if ((name in PYTHON_PACKAGE_DIRS
                and (not stat.S_ISDIR(metadata.st_mode) or any(path.iterdir())))
                or name.endswith(('.dist-info', '.egg-info', '.pth'))
                or name == 'pyvenv.cfg'):
            raise ValueError('The CPython standard-library runtime profile does not admit third-party package content')
    if stat.S_ISLNK(metadata.st_mode):
        target = path.resolve(strict=True)
        if not target.is_relative_to(boundary):
            raise ValueError('Input link escapes its payload root')
    elif stat.S_ISDIR(metadata.st_mode):
        children = list(path.iterdir())
        ignored = set(ignore(str(path), [child.name for child in children])) if ignore else set()
        for child in children:
            if child.name not in ignored:
                _validate_tree(child, boundary, runtime=runtime, ignore=ignore)
    elif not stat.S_ISREG(metadata.st_mode):
        raise ValueError('Special files are not bundle inputs')


def _copy_leaf(source, destination):
    # Preserve links observed by copy2 for final validation. Its link check and
    # open are not atomic: concurrent leaf/ancestor replacement is unsupported.
    return shutil.copy2(source, destination, follow_symlinks=False)


def _payload_inventory(root: Path, ignore=None, *, validate_file=None) -> dict:
    """Exact selected bytes/link spellings; not provenance or authentication."""
    result = {}
    def walk(directory):
        children = sorted(directory.iterdir(), key=lambda path: path.name)
        ignored = set(ignore(str(directory), [p.name for p in children])) if ignore else set()
        for path in children:
            if path.name in ignored:
                continue
            name = path.relative_to(root).as_posix()
            metadata = path.lstat()
            if stat.S_ISLNK(metadata.st_mode):
                result[name] = ['link', os.readlink(path)]
            elif stat.S_ISDIR(metadata.st_mode):
                result[name] = ['directory']
                walk(path)
            elif stat.S_ISREG(metadata.st_mode):
                if validate_file is not None and not validate_file(metadata):
                    raise ValueError('Payload member must be an ordinary single-link file')
                with path.open('rb') as stream:
                    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
                result[name] = ['file', digest, bool(metadata.st_mode & 0o111)]
            else:
                raise ValueError('Unsupported runtime evidence member')
    walk(root)
    return result

def _evidence_json(raw: bytes, label: str):
    def unique(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError(f'Duplicate {label} field')
        return result
    return json.loads(raw, object_pairs_hook=unique)


def _read_runtime_evidence(path: Path, target: str) -> tuple[bytes, dict]:
    # Supplied only after independent preparation/notice qualification. Matching
    # this record does not establish authenticity, approval or legal completeness.
    raw = path.read_bytes()
    data = _evidence_json(raw, 'runtime evidence')
    if (type(data) is not dict or set(data) != {'schemaVersion', 'target', 'runtimeProfile', 'runtime', 'notices'}
        or type(data['schemaVersion']) is not int or data['schemaVersion'] != 2
        or data['runtimeProfile'] != RUNTIME_PROFILE or data['target'] != target or type(data['runtime']) is not dict
        or not data['runtime'] or type(data['notices']) is not dict or not data['notices']):
        raise ValueError('An independently qualified CPython standard-library runtime evidence record is required')
    for section in ('runtime', 'notices'):
        for member in data[section].values():
            if type(member) is list and (
                member == ['directory']
                or (len(member) == 2 and member[0] == 'link' and type(member[1]) is str)
                or (len(member) == 3 and member[0] == 'file'
                    and type(member[1]) is str and re.fullmatch(r'[0-9a-f]{64}', member[1])
                    and type(member[2]) is bool)
            ):
                continue
            raise ValueError('Unsupported runtime evidence member')
    return raw, data

def _notice_selection(root: Path, target: str):
    """Package only the selected standalone CPython notice tree."""
    def ignore(directory, names):
        relative = Path(directory).relative_to(root).as_posix()
        ignored = set(IGNORE(directory, names))
        if relative == '.':
            ignored.update(set(names) - {'python-build-standalone'})
        elif relative == 'python-build-standalone':
            ignored.update(set(names) - {target + '-cp315'})
        return ignored
    return ignore


def _verify_runtime_evidence(runtime, notices, data, *, runtime_ignore=None, notice_ignore=None):
    if _payload_inventory(runtime, runtime_ignore) != data['runtime']:
        raise ValueError('Runtime payload does not match its qualified evidence')
    if _payload_inventory(notices, notice_ignore) != data['notices']:
        raise ValueError('Runtime notices do not match their qualified evidence')


def _application_selection(source: Path, target: str, *, retained_copy: bool = False):
    dist = source / 'scripts/distribution'
    notices = dist / 'notices'
    select_notice = _notice_selection(notices, target)
    selected = ACTIVE_DISTRIBUTION_FILES
    if retained_copy:
        selected = selected | {"native_retained_output.py"}

    def ignore(directory, names):
        parent = Path(directory)
        ignored = set(IGNORE(directory, names))
        if parent == dist:
            ignored.update(set(names) - selected)
        elif parent.is_relative_to(notices):
            ignored.update(select_notice(directory, names))
        return ignored
    return ignore


def _builder_launcher() -> Path:
    return Path(__file__).resolve().with_name('launch.py')


def _launcher_module():
    # The builder has a direct CLI and can also be loaded from retained launch.
    path = _builder_launcher()
    spec = importlib.util.spec_from_file_location('orche_distribution_launch', path)
    launcher = importlib.util.module_from_spec(spec)
    # Candidate provenance covers the source bytes, not a cached bytecode file.
    exec(compile(path.read_bytes(), str(path), 'exec', dont_inherit=True), launcher.__dict__)
    return launcher


def native_journal_inputs(operations: Path, *, required: tuple[str, ...] = ()) -> tuple[str, str]:
    """Identify the exact Cargo inputs; dispatch also requires its concrete source units."""
    _ordinary_directory_path(operations)
    def wanted(directory, names):
        return set(names) - {'Cargo.toml', 'Cargo.lock', 'src'} if Path(directory) == operations else set()
    _validate_tree(operations, operations, ignore=wanted)
    rows = _payload_inventory(operations, ignore=wanted,
                              validate_file=(lambda info: info.st_nlink == 1) if required else None)
    if required and (any(rows.get(f'src/{name}', [None])[0] != 'file' for name in required)
                     or any(row[0] == 'link' for row in rows.values())):
        raise ValueError('Native operations require direct dispatcher and matcher sources')
    if (rows.get('Cargo.lock', [None])[0] != 'file'
            or rows.get('Cargo.toml', [None])[0] != 'file'
            or rows.get('src', [None])[0] != 'directory'
            or not any(name.startswith('src/') and value[0] == 'file' for name, value in rows.items())):
        raise ValueError('Native journal source has incomplete Cargo inputs')
    raw = json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(raw).hexdigest(), hashlib.sha256((operations / 'Cargo.lock').read_bytes()).hexdigest()


def _reminder_source_digest(source: Path) -> str:
    hooks = _ordinary_directory_path(source / 'scripts/universal-hooks/scripts')
    selected = {'mcp-usage-reminder.py', 'hook_common.py', 'mcp_continuity_policy.py'}
    def wanted(directory, names):
        return set(names) - selected
    _validate_tree(hooks, hooks, ignore=wanted)
    rows = _payload_inventory(hooks, ignore=wanted, validate_file=lambda info: info.st_nlink == 1)
    if set(rows) != selected or any(row[0] != 'file' for row in rows.values()):
        raise ValueError('Native operations require the canonical reminder sources')
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def native_operations_inputs(source: Path) -> dict:
    """The external qualifier binds the raw Windows emission and the compiler graph to these inputs."""
    native, lock = native_journal_inputs(source / 'native/operations',
                                         required=('lib.rs', 'main.rs', 'reminder.rs'))
    matcher, _ = native_journal_inputs(source / 'native/publication-match', required=('lib.rs', 'protocol.rs'))
    return {'nativeSourceSha256': native, 'cargoLockSha256': lock, 'matcherSourceSha256': matcher,
            'reminderSourceSha256': _reminder_source_digest(source)}


def _resident_source(source: Path, proof: dict) -> None:
    crate = source / 'native/resident-host'
    if os.path.lexists(crate / 'build.rs'):
        raise ValueError('Resident host build script is outside the qualified input inventory')
    actual = native_journal_inputs(crate, required=('main.rs',))
    if actual != (proof['nativeSourceSha256'], proof['cargoLockSha256']):
        raise ValueError('Resident host qualification differs from the admitted Cargo inputs')


def build(source: Path, runtime: Path, output: Path, *, target: str, release: str,
          runtime_evidence: Path | None = None, publication_matcher: Path | None = None,
          publication_matcher_sha256: str | None = None,
          publication_matcher_notices: Path | None = None,
          publication_matcher_notices_sha256: str | None = None,
          retained_copy: Path | None = None, retained_copy_sha256: str | None = None,
          retained_copy_notices: Path | None = None, retained_copy_notices_sha256: str | None = None,
          journal_assets: Path | None = None, journal_build_sha256: str | None = None,
          native_operations_assets: Path | None = None, native_operations_build_sha256: str | None = None,
          resident_host_assets: Path | None = None, resident_host_build_sha256: str | None = None,
          _retaining: bool = False, _development_operations: bool = False) -> Path:
    if target not in TARGETS or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,127}', release):
        raise ValueError('Explicit supported target and safe release identity required')
    # Internal qualification only. Neither a release label nor the public asset options select this shape.
    if type(_development_operations) is not bool or (_development_operations and (
            release != 'development' or native_operations_assets is None
            or journal_assets is None or retained_copy is not None)):
        raise ValueError('Development operations require the dispatcher and journal only')
    matcher_record = None
    native_options = (publication_matcher, publication_matcher_sha256,
                      publication_matcher_notices, publication_matcher_notices_sha256)
    if any(value is not None for value in native_options):
        if (any(value is None for value in native_options)
                or type(publication_matcher_notices_sha256) is not str
                or re.fullmatch(r'[0-9a-f]{64}', publication_matcher_notices_sha256) is None):
            raise ValueError('Publication matcher and notices require both paths and qualified SHA-256 values')
        launcher = _launcher_module()
        matcher_record = launcher._publication_matcher_record(target, publication_matcher_sha256)
        publication_matcher = launcher.verify_publication_matcher(
            publication_matcher.absolute(), publication_matcher_sha256)
        publication_matcher_notices = launcher.verify_publication_matcher_notices(
            publication_matcher_notices.absolute(), publication_matcher_notices_sha256)
    retention_record = None
    adapter_options = (retained_copy, retained_copy_sha256, retained_copy_notices, retained_copy_notices_sha256)
    if any(value is not None for value in adapter_options):
        if any(value is None for value in adapter_options):
            raise ValueError('Retained copy requires the module and notices paths and qualified SHA-256 values')
        launcher = _launcher_module()
        retention_record = launcher._retained_copy_record(target, retained_copy_sha256, retained_copy_notices_sha256)
        retained_copy = launcher.verify_retained_copy(retained_copy.absolute(), retained_copy_sha256)
        retained_copy_notices = launcher.verify_retained_copy_notices(
            retained_copy_notices.absolute(), retained_copy_notices_sha256)
        # Earlier pinned notices may omit this field. Every declared identity must match.
        with retained_copy_notices.open(encoding='utf-8-sig', errors='surrogateescape') as stream:
            for line in stream:
                if field := re.match(r'\s*Module\s+SHA-256\b(.*)', line, re.I):
                    gap, colon, named = field[1].partition(':')
                    if gap.strip() or not colon or named.strip().lower() != retained_copy_sha256:
                        raise ValueError('Retained copy notices do not identify the selected module')
    journal_record = journal = None
    if journal_assets is not None or journal_build_sha256 is not None:
        if journal_assets is None or journal_build_sha256 is None:
            raise ValueError('Native journal requires both an asset directory and qualified build record SHA-256')
        launcher = _launcher_module()
        journal_record = launcher._native_journal_record(target, journal_build_sha256)
        journal_assets = journal_assets.absolute()
        journal = launcher.verify_native_journal(journal_assets, target, journal_build_sha256)
    operations_record = None
    if native_operations_assets is not None or native_operations_build_sha256 is not None:
        if matcher_record is not None or native_operations_assets is None or native_operations_build_sha256 is None:
            raise ValueError('Native operations require one qualified asset set instead of a standalone matcher')
        launcher = _launcher_module()
        native_operations_assets = native_operations_assets.absolute()
        operations = launcher.verify_native_operations(native_operations_assets, target, native_operations_build_sha256)
        operations_record = launcher._native_operations_record(
            target, operations['executableSha256'], operations['noticesSha256'], native_operations_build_sha256)
    resident_record = None
    if resident_host_assets is not None or resident_host_build_sha256 is not None:
        if (not isinstance(resident_host_assets, Path) or release != 'development' or _development_operations
                or any(r is not None for r in (matcher_record, retention_record, journal_record, operations_record))):
            raise ValueError('Resident host requires a standalone development data-only package')
        launcher = _launcher_module()
        resident_record = launcher._resident_record(target, resident_host_build_sha256)
        resident_host_assets = resident_host_assets.absolute()
        resident = launcher.verify_resident_host(resident_host_assets, target, resident_host_build_sha256)
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    _ordinary_directory_path(output.parent, missing_ok=True)
    source, runtime = source.absolute(), runtime.absolute()
    _ordinary_directory_path(source)
    _ordinary_directory_path(runtime)
    source, runtime = source.resolve(strict=True), runtime.resolve(strict=True)
    if output.resolve(strict=False).is_relative_to(runtime) or output.resolve(strict=False).is_relative_to(source):
        raise ValueError('Output must be outside the input payloads')
    retained_candidate_inputs = None
    if _retaining:
        # Prepared candidates add this sealed member outside the app tree.
        # Retention preserves its original bytes, not a new preparation identity.
        candidate = source.parent / CANDIDATE_INPUTS
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            pass  # A legacy ordinary bundle has no candidate member.
        else:
            if not _launcher_module()._direct_regular_file(info):
                raise ValueError('Retained candidate inputs must be an ordinary single-link file')
            retained_candidate_inputs = candidate, candidate.read_bytes()
    if journal is not None and operations_record is None and not _retaining:
        inputs = native_journal_inputs(source / 'native/operations')
        if inputs != (journal['nativeSourceSha256'], journal['cargoLockSha256']):
            raise ValueError('Qualified native journal does not match the admitted Cargo inputs')
    if operations_record is not None:
        operations_version = 10 if _development_operations else 9
        if _retaining:
            # Cargo sources are not installed. Only reassemble an admitted bundle's own inputs.
            original = launcher._manifest(source.parent, retain_only=True)
            if (source.name != 'app' or native_operations_assets != source.parent / 'native'
                    or original['schemaVersion'] != operations_version
                    or original.get('nativeOperations') != operations_record or original['release'] != release):
                raise ValueError('Native operations retention needs the original qualified bundle')
            if _development_operations and (
                    original['nativeJournal'] != journal_record or journal_assets != native_operations_assets
                    or runtime != source.parent / 'python'
                    or runtime_evidence != source.parent / original['runtimeEvidence']):
                raise ValueError('Development retention needs the original journal and runtime')
            inputs = {'reminderSourceSha256': _reminder_source_digest(source)}
        else:
            inputs = native_operations_inputs(source)
        if any(operations[name] != value for name, value in inputs.items()):
            raise ValueError('Native operations do not match the admitted source inputs')
        if journal:
            launcher._check_native_pair(operations, journal)
    if resident_record is not None:
        if _retaining:
            original = launcher._manifest(source.parent, retain_only=True,
                                          resident_host_build_sha256=resident_host_build_sha256)
            if (source.name != 'app' or resident_host_assets != source.parent / launcher.RESIDENT_PATH
                    or runtime != source.parent / 'python' or runtime_evidence != source.parent / original['runtimeEvidence']
                    or retained_candidate_inputs is None):
                raise ValueError('Resident host retention requires the staged original candidate')
        else:
            _resident_source(source, resident)
    owner_required = any(record is not None for record in (retention_record, journal_record, operations_record,
                                                           resident_record))
    owner_paths = ('scripts/distribution/launch.py', 'scripts/distribution/build.py')
    selected_launcher = source / owner_paths[0]
    if retention_record is not None:
        owner_paths += ('scripts/distribution/native_retained_output.py',
                        'scripts/private_object_namespace.py')
    if owner_required:
        _ordinary_directory_path(selected_launcher.parent)
        current_paths = [Path(launcher.__file__), Path(__file__)]
        if retention_record is not None:
            current_paths.extend((Path(__file__).with_name("native_retained_output.py"),
                                  Path(__file__).parents[1] / "private_object_namespace.py"))
        owner_bytes = tuple(path.read_bytes() for path in current_paths)
        for relative, expected in zip(owner_paths, owner_bytes):
            candidate = source / relative
            if (not launcher._direct_regular_file(candidate.lstat())
                    or candidate.read_bytes() != expected):
                raise ValueError('Unified bundle source owner differs: ' + relative)
    interpreter = runtime / TARGETS[target]
    if not interpreter.is_file():
        raise ValueError('Selected runtime lacks its target interpreter')
    ignore_app = _application_selection(source, target, retained_copy=retention_record is not None)
    _validate_tree(runtime, runtime, runtime=True)
    for name in APP_INPUTS:
        item = source / name
        if not item.exists():
            raise ValueError('Application input is missing: ' + name)
        _validate_tree(item, source, ignore=ignore_app)
    if runtime_evidence is None:
        raise ValueError('An independently qualified runtime evidence record is required')
    evidence_bytes, evidence = _read_runtime_evidence(runtime_evidence, target)
    notices = source / 'scripts/distribution/notices'
    selected_notices = notices / 'python-build-standalone' / (target + '-cp315')
    _ordinary_directory_path(selected_notices)
    if not any(member[0] == 'file' for member in evidence['notices'].values()):
        raise ValueError('Selected CPython runtime notices are empty')
    _verify_runtime_evidence(runtime, notices, evidence, runtime_ignore=IGNORE,
                             notice_ignore=_notice_selection(notices, target))
    # Exclusive creation: never replace another output. An interrupted build is
    # retained for diagnosis and is not launchable until the manifest is written.
    output.mkdir(parents=True, exist_ok=False)

    shutil.copytree(runtime, output / 'python', symlinks=True,
                    ignore=IGNORE, copy_function=_copy_leaf)
    app = output / 'app'; app.mkdir()
    for name in APP_INPUTS:
        item = source / name
        if stat.S_ISDIR(item.lstat().st_mode):
            shutil.copytree(item, app / name, symlinks=True, ignore=ignore_app, copy_function=_copy_leaf)
        else:
            _copy_leaf(item, app / name)
    _copy_leaf(selected_launcher, output / 'launch.py')
    if owner_required:
        for relative, expected in (
            ('launch.py', owner_bytes[0]),
            *((f'app/{path}', data) for path, data in zip(owner_paths, owner_bytes)),
        ):
            if (output / relative).read_bytes() != expected:
                raise ValueError('Unified bundle copied owner differs: ' + relative)
    if resident_record is not None:
        component = output / launcher.RESIDENT_PATH
        component.mkdir(parents=True)
        for name in launcher.RESIDENT_MEMBERS:
            _copy_leaf(resident_host_assets / name, component / name)
        launcher.verify_resident_host(component, target, resident_host_build_sha256)
    if matcher_record is not None:
        matcher_output = output / matcher_record['path']
        matcher_output.parent.mkdir()
        _copy_leaf(publication_matcher, matcher_output)
        launcher.verify_publication_matcher(matcher_output, matcher_record['sha256'])
        notice_output = output / launcher.PUBLICATION_MATCHER_NOTICES
        _copy_leaf(publication_matcher_notices, notice_output)
        launcher.verify_publication_matcher_notices(notice_output, publication_matcher_notices_sha256)
    if retention_record is not None:
        module_output = output / retention_record['path']
        notices_output = output / retention_record['notices']
        module_output.parent.mkdir(exist_ok=True)
        _copy_leaf(retained_copy, module_output)
        _copy_leaf(retained_copy_notices, notices_output)
        launcher.verify_retained_copy(module_output, retention_record['sha256'])
        launcher.verify_retained_copy_notices(notices_output, retention_record['noticesSha256'])
    if journal_record is not None:
        native = output / 'native'
        native.mkdir(exist_ok=True)
        for name in (launcher.JOURNAL_DLL, launcher.JOURNAL_NOTICES, launcher.JOURNAL_BUILD_RECORD):
            _copy_leaf(journal_assets / name, native / name)
        launcher.verify_native_journal(native, target, journal_build_sha256)
    if operations_record is not None:
        native = output / 'native'
        native.mkdir(exist_ok=True)
        for name in (launcher.OPERATIONS_EXE, launcher.OPERATIONS_NOTICES, launcher.OPERATIONS_BUILD_RECORD):
            _copy_leaf(native_operations_assets / name, native / name)
        launcher.verify_native_operations(native, target, native_operations_build_sha256)
        if _reminder_source_digest(app) != operations['reminderSourceSha256']:
            raise ValueError('Copied reminder source differs from its qualification')
    if target.startswith('windows-'):
        (output / 'orche.ps1').write_text(PS, encoding='utf-8')
    else:
        entry = output / 'orche'; entry.write_text(SH, encoding='utf-8'); entry.chmod(0o755)
    if retained_candidate_inputs is not None:
        candidate, original_bytes = retained_candidate_inputs
        candidate_output = output / CANDIDATE_INPUTS
        _copy_leaf(candidate, candidate_output)
        if (not _launcher_module()._direct_regular_file(candidate_output.lstat())
                or candidate_output.read_bytes() != original_bytes):
            raise ValueError('Retained candidate inputs differ from the original')
    _validate_tree(output, output.resolve())
    _verify_runtime_evidence(output / 'python', app / 'scripts/distribution/notices', evidence)
    with (output / 'runtime-evidence.json').open('xb') as stream:
        stream.write(evidence_bytes)
    manifest = {'schemaVersion': 3, 'product': 'Orche', 'release': release,
                'runtimeProfile': RUNTIME_PROFILE,
                'target': target, 'python': 'python/' + TARGETS[target], 'entry': 'app/install.py',
                'runtimeEvidence': 'runtime-evidence.json',
                'runtimeEvidenceSha256': hashlib.sha256(evidence_bytes).hexdigest()}
    if matcher_record is not None:
        manifest['schemaVersion'] = 4
        manifest['publicationMatcher'] = matcher_record
        manifest['publicationMatcherNoticesSha256'] = publication_matcher_notices_sha256
    if retention_record is not None:
        manifest['schemaVersion'] = 6
        manifest['retainedCopy'] = retention_record
    if journal_record is not None:
        manifest['schemaVersion'] = 7
        manifest['nativeJournal'] = journal_record
    if operations_record is not None:
        manifest['schemaVersion'] = operations_version
        manifest['nativeOperations'] = operations_record
    if resident_record is not None:
        manifest.update(schemaVersion=11, residentHost=resident_record)
    with (output / 'bundle.json').open('x', encoding='utf-8') as stream:
        json.dump(manifest, stream, indent=2); stream.write('\n')
    return output


def payload_seal(root: Path) -> bytes:
    """Describe the exact complete payload in a settled, owner-controlled directory."""
    root = root.absolute()
    _ordinary_directory_path(root)
    _validate_tree(root, root.resolve(strict=True))
    if not stat.S_ISREG((root / 'bundle.json').lstat().st_mode):
        raise ValueError('Bundle manifest must be an ordinary file')
    return (json.dumps({'schema': 'orche-bundle-payload-seal.v1',
                        'members': _payload_inventory(
                            root, validate_file=_launcher_module()._direct_regular_file)},
                       sort_keys=True, separators=(',', ':')) + '\n').encode('utf-8')


def _require_payload_pin(expected_sha256: str) -> None:
    if not re.fullmatch(r'[0-9a-f]{64}', expected_sha256):
        raise ValueError('Expected an independently pinned lowercase SHA-256')


def verify_payload_seal(root: Path, seal: bytes, expected_sha256: str) -> None:
    """Verify exact bytes without executing or changing the selected payload."""
    _require_payload_pin(expected_sha256)
    if hashlib.sha256(seal).hexdigest() != expected_sha256:
        raise ValueError('Payload seal differs from its expected SHA-256')
    if payload_seal(root) != seal:
        raise ValueError('Bundle payload differs from its verified seal')


def _verified_payload_bytes(root: Path, expected_sha256: str) -> bytes:
    _require_payload_pin(expected_sha256)
    expected = payload_seal(root)
    if hashlib.sha256(expected).hexdigest() != expected_sha256:
        raise ValueError('Bundle payload differs from the independently pinned seal')
    return expected


def _match_seal_stream(stream, expected: bytes) -> None:
    for offset in range(0, len(expected), 65536):
        chunk = expected[offset:offset + 65536]
        if stream.read(len(chunk)) != chunk:
            raise ValueError('Detached payload seal differs from the verified payload')
    if stream.read(1):
        raise ValueError('Detached payload seal grew during verification')


def verify_payload_seal_stream(root: Path, stream, expected_sha256: str) -> bytes:
    """Verify an already-held ordinary detached file without reopening its name."""
    expected = _verified_payload_bytes(root, expected_sha256)
    opened = os.fstat(stream.fileno())
    if not _launcher_module()._direct_regular_file(opened):
        raise ValueError('Detached payload seal must be an ordinary single-link file')
    if opened.st_size != len(expected):
        raise ValueError('Detached payload seal has the wrong exact size')
    _match_seal_stream(stream, expected)
    return expected


def verify_payload_seal_file(root: Path, path: Path, expected_sha256: str) -> bytes:
    """Verify an independently pinned detached file using bounded reads."""
    expected = _verified_payload_bytes(root, expected_sha256)
    path = path.absolute()
    _ordinary_directory_path(path.parent)
    is_direct = _launcher_module()._direct_regular_file
    observed = path.lstat()
    if not is_direct(observed):
        raise ValueError('Detached payload seal must be an ordinary single-link file')
    if observed.st_size != len(expected):
        raise ValueError('Detached payload seal has the wrong exact size')
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    flags |= getattr(os, 'O_NONBLOCK', 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if (not is_direct(opened) or not os.path.samestat(observed, opened)
                or opened.st_size != len(expected)):
            raise ValueError('Detached payload seal changed before reading')
        _match_seal_stream(stream, expected)
    return expected


_ARCHIVE_GIT_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0


def _archive_repository_info(repo: Path):
    repo = repo.absolute()
    _ordinary_directory_path(repo)
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith('GIT_')}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1',
               GIT_ATTR_NOSYSTEM='1', GIT_NO_REPLACE_OBJECTS='1',
               GIT_NO_LAZY_FETCH='1')
    def info(*args: str) -> str:
        return os.fsdecode(subprocess.check_output(
            ['git', '-C', str(repo), 'rev-parse', *args], env=env,
            creationflags=_ARCHIVE_GIT_FLAGS)).rstrip('\r\n')
    return env, info


def archive_committed_source(repo: Path, commit: str, output: Path) -> None:
    """Publish a Git source archive without checkout or host attribute state."""
    if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', commit):
        raise ValueError('Source must be an exact lowercase Git commit ID')
    output = output.absolute()
    _ordinary_directory_path(output.parent)
    if os.path.lexists(output):
        raise FileExistsError(output)
    env, info = _archive_repository_info(repo)
    object_format = info('--show-object-format')
    if len(commit) != {'sha1': 40, 'sha256': 64}.get(object_format):
        raise ValueError('Source commit ID width does not match Git storage format')
    objects = Path(info('--path-format=absolute', '--git-path', 'objects'))
    _ordinary_directory_path(objects)
    with tempfile.TemporaryDirectory(prefix='.orche-source-', dir=output.parent) as temp:
        staging = Path(temp)
        git_dir = staging / 'repository'
        subprocess.run(['git', 'init', '--quiet', '--bare', '--template=',
                        '--object-format=' + object_format, str(git_dir)],
                       env=env, check=True, creationflags=_ARCHIVE_GIT_FLAGS)
        isolated = dict(env, GIT_OBJECT_DIRECTORY=str(objects))
        attributes_file = staging / 'empty-attributes'
        with attributes_file.open('xb'):
            pass
        command = ['git', '--git-dir=' + str(git_dir), '-c', 'core.autocrlf=false',
                   '-c', 'core.eol=lf', '-c', 'tar.umask=0002',
                   '-c', 'core.attributesFile=' + str(attributes_file)]
        admit = subprocess.check_output(command + ['cat-file', '-t', commit], env=isolated,
                                        creationflags=_ARCHIVE_GIT_FLAGS)
        resolved = subprocess.check_output(
            command + ['rev-parse', '--verify', commit], env=isolated,
            creationflags=_ARCHIVE_GIT_FLAGS).strip()
        if admit.strip() != b'commit' or resolved != commit.encode('ascii'):
            raise ValueError('Source object is not a commit')
        archive = staging / 'source.tar'
        with archive.open('xb') as stream:
            subprocess.run(command + ['archive', '--format=tar', commit], env=isolated,
                           stdout=stream, check=True, creationflags=_ARCHIVE_GIT_FLAGS)
        # Only exported regular files participate; an export-ignored path
        # cannot affect the admitted source bytes.
        with tarfile.open(archive, 'r:') as exported:
            paths = b''.join(os.fsencode(member.name) + b'\0' for member in exported
                             if member.isfile())
        attributes = subprocess.check_output(
            command + ['check-attr', '--source=' + commit, '-z', '--stdin', 'export-subst'],
            env=isolated, input=paths, creationflags=_ARCHIVE_GIT_FLAGS).split(b'\0')[:-1]
        if len(attributes) % 3 or any(
            value not in (b'unset', b'unspecified') for value in attributes[2::3]
        ):
            raise ValueError('Applicable export-subst cannot produce a reproducible source archive')
        # Link only the completed fresh file. The destination is never overwritten;
        # the temporary name is removed with the isolated repository.
        _ordinary_directory_path(output.parent)
        os.link(archive, output)


def _check_portable_archive_paths(
    archive: tarfile.TarFile, *, windows: bool = True, macos: bool = False,
) -> set[str]:
    """Refuse archive spellings that alias on the producer or target."""
    exact = set()
    windows_seen = {}
    macos_seen = {}
    reserved = {'con', 'prn', 'aux', 'nul', 'conin$', 'conout$',
                *(f'com{i}' for i in '123456789¹²³'),
                *(f'lpt{i}' for i in '123456789¹²³')}

    def macos_key(name: str) -> str:
        return unicodedata.normalize('NFD', unicodedata.normalize('NFD', name).casefold())

    def bind(seen, key, spelling, platform) -> None:
        if seen.setdefault(key, spelling) != spelling:
            raise ValueError(f'Source archive paths collide on {platform}')

    for member in archive.getmembers():
        names = member.name.split('/')
        for index, name in enumerate(names):
            spelling = tuple(names[:index + 1])
            exact.add('/'.join(spelling))
            if windows:
                stem = name.partition('.')[0].rstrip(' ').casefold()
                if (not name or name in ('.', '..') or name.endswith((' ', '.'))
                        or stem in reserved
                        or any(ch in '<>:"\\|?*' or ord(ch) < 32 for ch in name)):
                    raise ValueError('Source archive contains a nonportable Windows path')
                bind(windows_seen, tuple(part.casefold() for part in spelling),
                     spelling, 'Windows')
            if macos:
                bind(macos_seen, tuple(macos_key(part) for part in spelling),
                     spelling, 'macOS')
    return exact


class SourceTransportError(ValueError):
    def __init__(self, status: int, reason: str):
        super().__init__(reason or f'Source transport validation exited {status}')
        self.status = status


def _supplier_validator() -> Path:
    return Path(__file__).resolve().parent.parent / 'validate-provider-prompt-projections.py'


def _verify_supplier_transport(source: Path) -> None:
    # Run the validator owned by this Supplier, not code from the input archive.
    result = subprocess.run(
        [sys.executable, '-I', '-B', '-S', str(_supplier_validator()), '--require', '--scope', 'source',
         '--source-root', str(source.resolve(strict=True))],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    if result.returncode:
        raise SourceTransportError(result.returncode, result.stderr.decode('utf-8', errors='replace').strip())


def _committed_output_parent(repo: Path, runtime: Path, output: Path) -> Path:
    _, info = _archive_repository_info(repo)
    common = Path(info('--path-format=absolute', '--git-common-dir'))
    bare = info('--is-bare-repository')
    if bare not in ('true', 'false'):
        raise ValueError('Cannot identify the source repository root')
    worktree = common if bare == 'true' else Path(info('--path-format=absolute', '--show-toplevel'))
    resolved_output = output.resolve(strict=False)
    for input_root in (worktree, common, runtime.absolute()):
        _ordinary_directory_path(input_root)
        if resolved_output.is_relative_to(input_root.resolve(strict=True)):
            raise ValueError('Output must be outside the source repository and runtime')
    return _ordinary_directory_path(output.parent, missing_ok=True)


@contextmanager
def _admitted_source_snapshot(repo: Path, commit: str, staging_parent: Path, target: str):
    """Read and admit an exact source commit; only the source owner can change it."""
    with tempfile.TemporaryDirectory(prefix='.orche-build-', dir=staging_parent) as stage:
        stage = Path(stage)
        archive = stage / 'source.tar'
        source = stage / 'source'
        archive_committed_source(repo, commit, archive)
        with tarfile.open(archive, 'r:') as admitted:
            windows = target.startswith('windows-') or os.name == 'nt'
            macos = target.startswith('macos-') or sys.platform == 'darwin'
            expected_paths = (_check_portable_archive_paths(admitted, windows=windows, macos=macos)
                              if windows or macos else None)
            admitted.extractall(source, filter='data')
        if expected_paths is not None:
            observed_paths = {path.relative_to(source).as_posix() for path in source.rglob('*')}
            if observed_paths != expected_paths:
                raise ValueError('Extracted source paths differ from the admitted archive')
        _verify_supplier_transport(source)
        yield source


def _build_committed(repo: Path, commit: str, runtime: Path, output: Path, options: dict,
                     *, begin_assembly=None) -> None:
    if os.path.lexists(output):
        raise FileExistsError(output)
    staging_parent = _committed_output_parent(repo, runtime, output)
    with _admitted_source_snapshot(repo, commit, staging_parent, options['target']) as source:
        if begin_assembly is not None:
            begin_assembly()
        build(source, runtime, output, **options)


CANDIDATE_INPUTS = 'candidate-inputs.json'


def _candidate_json(record: dict) -> bytes:
    return (json.dumps(record, sort_keys=True, separators=(',', ':')) + '\n').encode('ascii')


def _write_candidate_record(path: Path, record: dict) -> None:
    with path.open('xb') as stream:
        stream.write(_candidate_json(record))


def _record_candidate_failure(attempt: Path, identity: str, stage: str, reason: str,
                              primary: BaseException) -> None:
    pending = attempt / 'failed.pending'
    try:
        _write_candidate_record(pending, dict(stage=stage, reason=reason, candidateId=identity))
        os.rename(pending, attempt / 'failed.json')
    except OSError as error:
        primary.add_note(f'Could not record candidate failure: {error}')


def _local_builder_identity() -> dict:
    builder = Path(__file__).resolve()
    scripts = (builder, _builder_launcher(), _supplier_validator())
    files = {path.relative_to(builder.parents[2]).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
             for path in scripts}
    git = subprocess.check_output(['git', '--version'], creationflags=_ARCHIVE_GIT_FLAGS)
    return dict(filesSha256=files, python=sys.version, git=os.fsdecode(git).strip())


class CandidateStateUnconfirmed(ValueError):
    """No confirmed final preparation result can be reported."""


def _require_sealed_candidate(seal: bytes, identity: str) -> None:
    member = json.loads(seal)['members'].get(CANDIDATE_INPUTS, [])
    if member[:2] != ['file', identity]:
        raise ValueError('Bundle does not match the expected candidate identity')


def _received_attempt_name(attempt_id: str) -> str:
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', attempt_id):
        raise ValueError('Expected an exact receiver-owned attempt identifier')
    return 'receive-attempt-' + attempt_id


def _receiver_path_present(path: Path) -> bool:
    """Only definite absence permits a new effect at a fixed receiver path."""
    try:
        path.lstat()  # A link or other occupied entry is still present.
    except FileNotFoundError:
        return False
    return True


def _require_received_candidate(root: Path, seal: bytes, identity: str, resident_host_build_sha256) -> None:
    """Complete detached seal and candidate ID first. A resident additionally needs its external build pin."""
    _require_sealed_candidate(seal, identity)
    launcher = _launcher_module()
    if resident_host_build_sha256 is None:
        # Presence in the already verified complete seal reserves this component
        # regardless of whether the manifest describes it.
        if any(name.casefold() == launcher.RESIDENT_PATH for name in json.loads(seal)['members']):
            raise ValueError('Resident host requires an independently selected build record')
        try:
            manifest = launcher._read_bundle_manifest(root)
        except (ValueError, UnicodeError, RecursionError):
            # Staging ordinary opaque data never qualifies it as a launchable package.
            return
        if (type(manifest) is not dict or
                (manifest.get('schemaVersion') != 11 and 'residentHost' not in manifest)):
            return
        raise ValueError('Resident host requires an independently selected build record')
    if launcher._prepared_candidate_identity(root, retain_only=True,
            resident_host_build_sha256=resident_host_build_sha256) != identity:
        raise ValueError('Resident host candidate differs from the receiver selection')
    if {p.name for p in (root / 'native').iterdir()} != {'resident-host'}:
        raise ValueError('Resident host requires its single fixed native component')
    launcher.verify_resident_host(root / launcher.RESIDENT_PATH, 'windows-x64', resident_host_build_sha256)


def _read_received_stage(attempt: Path, detached: Path, identity: str, pin: str, resident_host_build_sha256=None):
    _ordinary_directory_path(attempt)
    if {path.name for path in attempt.iterdir()} != {'bundle'}:
        raise ValueError('Receiver-owned attempt does not contain exactly one bundle')
    staged = attempt / 'bundle'
    seal = verify_payload_seal_file(staged, detached, pin)
    _require_received_candidate(staged, seal, identity, resident_host_build_sha256)
    return staged, seal


def stage_received_candidate_data(store: Path, identity: str, expected_sha256: str, *,
                                  attempt_id: str, resume: bool = False, resident_host_build_sha256=None) -> Path:
    """Prepare one inert retained copy in an already controlled receiver store.

    This internal operation requires a separately trusted caller and settled,
    exclusively owner-controlled local storage. It does not establish that
    precondition, select a privileged receiver, promote or activate a release.
    Both pins must come from the independent release handoff.
    """
    _require_payload_pin(identity)
    _require_payload_pin(expected_sha256)
    attempt_name = _received_attempt_name(attempt_id)
    root = store.absolute() / identity
    _ordinary_directory_path(root)
    prepared = root / 'prepared'
    detached = prepared / 'payload-seal.json'
    attempt = root / attempt_name
    staged = attempt / 'bundle'
    if resume:
        # Only the existing receiver owner may request this exact attempt.
        # Partial, foreign or changed attempts are preserved, never completed
        # or claimed by this read-only recovery path.
        return _read_received_stage(attempt, detached, identity, expected_sha256, resident_host_build_sha256)[0]
    if _receiver_path_present(attempt):
        raise FileExistsError('Receiver attempt is occupied')
    selected = prepared / 'bundle'
    seal = verify_payload_seal_file(selected, detached, expected_sha256)
    _require_received_candidate(selected, seal, identity, resident_host_build_sha256)
    # No input code is loaded; reuse the ordinary package copy and exact
    # whole-tree verifier. Keep a failed attempt separate from prior output.
    attempt.mkdir(exist_ok=False)
    shutil.copytree(selected, staged, symlinks=True, copy_function=_copy_leaf)
    verify_payload_seal(staged, seal, expected_sha256)
    return staged


def _valid_receiver_generation(value) -> bool:
    return (type(value) is list and len(value) == 3
            and all(type(member) is int and member > 0 for member in value))


def _receiver_bound_generation(handle, launcher, namespace) -> list[int]:
    generation = list(launcher._retained_directory_generation(namespace, handle))
    if not _valid_receiver_generation(generation):
        raise ValueError('Receiver directory generation is unavailable')
    return generation


def _receiver_directory_generation(path: Path, launcher, namespace, *, share_delete=False) -> list[int]:
    """The stock native volume/file index/creation witness, not pathname stat."""
    _ordinary_directory_path(path)
    handle = namespace.WindowsPrivateObjectOwnerV1._open_verified_handle(
        path, directory=True, share_delete=share_delete)
    try:
        return _receiver_bound_generation(handle, launcher, namespace)
    finally:
        namespace._close_windows_handle(handle, 'Receiver directory generation')


class _ReceiverPromotionCoordinates(NamedTuple):
    store: Path
    releases: Path
    root: Path
    detached: Path
    attempt_name: str
    destination: Path
    pending: Path
    receipt: Path


def _receiver_promotion_coordinates(store: Path, releases: Path, identity: str,
                                     expected_sha256: str, attempt_id: str) -> _ReceiverPromotionCoordinates:
    """One fixed storage selection for the existing trusted receiving owner."""
    if os.name != 'nt':
        raise ValueError('This receiving operation requires Windows no-replace directory rename')
    _require_payload_pin(identity)
    _require_payload_pin(expected_sha256)
    attempt_name = _received_attempt_name(attempt_id)
    store, releases = store.absolute(), releases.absolute()
    _ordinary_directory_path(store)
    _ordinary_directory_path(releases)
    store, releases = store.resolve(strict=True), releases.resolve(strict=True)
    if (releases.name.casefold() != 'releases' or releases.parent.name.casefold() != 'orche'
            or store.is_relative_to(releases) or releases.is_relative_to(store)):
        raise ValueError('Expected the existing owner-selected Orche releases root outside the candidate store')
    root = store / identity
    _ordinary_directory_path(root)
    detached = root / 'prepared/payload-seal.json'
    destination = releases / identity
    # Assemble in the same parent, preserving the ordinary root's creation
    # context. Never move an externally acquired directory into this root.
    pending_name = '.orche-receive-' + hashlib.sha256(
        (identity + ':' + attempt_name).encode('ascii')).hexdigest()
    pending = releases / pending_name
    receipt = root / (attempt_name + '-promotion.json')
    return _ReceiverPromotionCoordinates(store, releases, root, detached, attempt_name,
                                         destination, pending, receipt)


class _ReceiverPendingBinding:
    """The one live receiver-owned pending object, not a pathname rename."""
    def __init__(self, owner, handle):
        self._owner = owner
        self._handle = handle
        self.generation = owner.generation(handle)
        self._attempted = False

    def promote(self):
        if self._attempted or self._handle is None:
            raise ValueError('Receiver pending promotion already attempted or closed')
        self._attempted = True
        self._owner.check_parent()
        if self._owner.generation(self._handle) != self.generation:
            raise ValueError('Receiver pending generation changed')
        self._owner.namespace._publish_received_directory(
            self._handle, self._owner.parent, self._owner.selected.destination.name)


class _ReceiverParentBinding:
    def __init__(self, selected, launcher, namespace, kernel, parent, root, parent_generation, root_generation):
        self.selected, self.launcher, self.namespace, self.kernel = selected, launcher, namespace, kernel
        self.parent, self.root = parent, root
        self.parent_generation, self.root_generation = parent_generation, root_generation

    def generation(self, handle):
        return _receiver_bound_generation(handle, self.launcher, self.namespace)

    def check_parent(self):
        if self.parent is None or self.root is None:
            raise ValueError('Receiver parent binding is closed')
        for path, handle, expected in ((self.selected.releases, self.parent, self.parent_generation),
                                       (self.selected.root, self.root, self.root_generation)):
            if (self.generation(handle) != expected or
                    _receiver_directory_generation(path, self.launcher, self.namespace) != expected):
                raise ValueError('Receiver parent generation changed')

    def destination_generation(self):
        return _receiver_directory_generation(self.selected.destination, self.launcher, self.namespace,
                                              share_delete=True)

    @contextmanager
    def hold_pending(self):
        self.check_parent()
        handle = self.namespace.WindowsPrivateObjectOwnerV1.open_relative(
            self.parent, self.selected.pending.name, directory=True, create=False,
            read_only=True, _receiver_pending_directory=True)
        binding = None
        try:
            binding = _ReceiverPendingBinding(self, handle)
            yield binding
        finally:
            if binding is not None:
                binding._handle = None
            self.namespace._close_windows_handle(handle, 'Receiver pending directory')

    @contextmanager
    def hold_receipt(self):
        self.check_parent()
        with ExitStack() as stack:
            yield self.launcher._open_retained_seal(
                self.namespace, self.kernel, stack, self.root, self.selected.receipt.name,
                label='Receiver promotion record')

    @contextmanager
    def hold_destination(self):
        self.check_parent()
        handle = self.namespace.WindowsPrivateObjectOwnerV1.open_relative(
            self.parent, self.selected.destination.name, directory=True, create=False, read_only=True)
        try:
            yield self.generation(handle)
        finally:
            self.namespace._close_windows_handle(handle, 'Receiver retained directory')


@contextmanager
def _held_receiver_parent(selected, launcher, namespace):
    """Hold the actual selected release and record-parent chains through settlement.

    Input/assembly exclusivity is still supplied by the independently trusted
    calling owner; this resource only binds the promotion namespace.
    """
    from ctypes import wintypes
    kernel = launcher._retained_kernel()
    kernel.CloseHandle.argtypes, kernel.CloseHandle.restype = [wintypes.HANDLE], wintypes.BOOL
    coordinates = (selected.destination, selected.receipt)
    volumes = launcher._local_retained_volumes(kernel, coordinates)
    with ExitStack() as stack:
        holders = tuple(launcher._held_retained_parent(
            namespace, kernel, stack, volumes[path.drive.upper()], path, owner_control=False)
                        for path in coordinates)
        binding = _ReceiverParentBinding(selected, launcher, namespace, kernel, holders[0][0], holders[1][0],
                                         list(holders[0][1][-1]), list(holders[1][1][-1]))
        binding.check_parent()
        try:
            yield binding
        finally:
            binding.parent = binding.root = None


def retain_staged_candidate_data(store: Path, releases: Path, identity: str, expected_sha256: str, *,
                                 attempt_id: str, resume: bool = False, resident_host_build_sha256=None) -> Path:
    """Retain inert staged bytes under an already qualified Windows receiver.

    The calling release owner supplies both controlled roots and independent
    pins. Neither this helper nor its byte/identity receipt establishes that
    trust, authorizes activation, changes permissions or selects a token.
    """
    selected = _receiver_promotion_coordinates(store, releases, identity, expected_sha256, attempt_id)
    launcher = _launcher_module()
    # The namespace is loaded only from the same trusted receiver as build.py,
    # never from the staged candidate or the retained destination.
    namespace = launcher._distribution_module(
        Path(__file__).resolve().parents[2], 'scripts/private_object_namespace.py',
        'orche_receiver_namespace')
    with _held_receiver_parent(selected, launcher, namespace) as bound:
        return _retain_bound_candidate(selected, bound, identity, expected_sha256, attempt_id,
                                       resume, resident_host_build_sha256)


def _retain_bound_candidate(selected, bound, identity, expected_sha256, attempt_id,
                            resume, resident_host_build_sha256):
    store, releases, root, detached, attempt_name, destination, pending, receipt = selected
    launcher, namespace = bound.launcher, bound.namespace
    inputs = dict(schema='orche-received-promotion.v1', candidateId=identity,
                  sealSha256=expected_sha256, attemptId=attempt_id,
                  releases=str(releases), releasesGeneration=bound.parent_generation,
                  pendingName=pending.name)

    def recover_record(stream):
        info = os.fstat(stream.fileno())
        if not launcher._direct_regular_file(info) or not 0 < info.st_size <= 16384:
            raise ValueError('Receiver promotion record is not one bounded ordinary file')
        stream.seek(0)
        raw = stream.read(16385)
        record = json.loads(raw)
        if (type(record) is not dict or set(record) != set(inputs) | {'directoryGeneration'}
                or any(record[key] != value for key, value in inputs.items())
                or not _valid_receiver_generation(record['releasesGeneration'])
                or not _valid_receiver_generation(record['directoryGeneration'])
                or raw != _candidate_json(record)):
            raise ValueError('Receiver promotion record differs from the exact attempt')
        return record

    def verify_final(record, stream):
        bound.check_parent()
        if (_receiver_path_present(pending)
                or bound.destination_generation() != record['directoryGeneration']):
            raise ValueError('Receiver promotion remains unconfirmed or the retained owner differs')
        seal = verify_payload_seal_file(destination, detached, expected_sha256)
        _require_received_candidate(destination, seal, identity, resident_host_build_sha256)
        bound.check_parent()
        if (bound.destination_generation() != record['directoryGeneration']
                or recover_record(stream) != record):
            raise ValueError('Receiver promotion identity changed during readback')
        return destination

    if resume:
        # A record is created only after trusted stock assembly and independent
        # seal check before no-replace promotion. Hold the exact recovered object.
        with bound.hold_receipt() as stream, bound.hold_destination() as observed:
            record = recover_record(stream)
            if observed != record['directoryGeneration']:
                raise ValueError('Receiver promotion remains unconfirmed or the retained owner differs')
            return verify_final(record, stream)
    if any(_receiver_path_present(path) for path in (destination, pending, receipt)):
        raise FileExistsError('Receiver promotion destination or attempt is occupied')
    staged, seal = _read_received_stage(root / attempt_name, detached, identity, expected_sha256,
                                        resident_host_build_sha256)
    # The resident selection has already checked the same identity and its build input.
    if resident_host_build_sha256 is None and launcher._prepared_candidate_identity(staged, retain_only=True) != identity:
        raise ValueError('Prepared candidate identity differs from the receiver selection')
    # Use the trusted receiver's existing stock retention owner explicitly,
    # never its default dynamic import of the received candidate's builder.
    trusted = SimpleNamespace(build=build)
    if resident_host_build_sha256 is None:
        launcher.retain_bundle(staged, pending, builder=trusted)
    else:
        # The public bundled retention/launcher still refuses schema 11. Only this
        # receiver has checked an independent candidate, entire seal and build record.
        data = launcher._manifest(staged, retain_only=True, resident_host_build_sha256=resident_host_build_sha256)
        launcher._assemble_retained_bundle(staged, pending, data, builder=trusted,
                                           resident_host_build_sha256=resident_host_build_sha256)
    with bound.hold_pending() as acquired:
        # The exact object stays held from the seal check through publication and readback.
        verify_payload_seal(pending, seal, expected_sha256)
        record = dict(inputs, directoryGeneration=acquired.generation)
        _write_candidate_record(receipt, record)
        with bound.hold_receipt() as stream:
            bound.check_parent()
            if (recover_record(stream) != record or _receiver_directory_generation(
                    pending, launcher, namespace, share_delete=True) != record['directoryGeneration']):
                raise ValueError('Receiver promotion preparation changed')
            acquired.promote()
            return verify_final(record, stream)


class ReceiverHandoff(NamedTuple):
    """Selection from the trusted actor's independently authenticated handoff."""
    candidate_id: str
    seal_sha256: str
    attempt_id: str
    intent: Literal['fresh', 'recover']


class ReceivedCandidateData(NamedTuple):
    candidate_id: str
    seal_sha256: str
    attempt_id: str
    retained: Path
    status: Literal['retained-data-verified'] = 'retained-data-verified'
    activation: Literal['not-attempted'] = 'not-attempted'


def receive_candidate_data(store: Path, releases: Path, request: ReceiverHandoff, *,
                           resident_host_build_sha256: str | None = None) -> ReceivedCandidateData:
    """Internal receiving entry for a separately qualified, trusted actor.

    The actor authenticates and authorizes the handoff, owns the attempt and
    supplies settled, controlled store and release roots separately. This
    typed selection is not an authentication or authorization mechanism. The
    entry does not acquire a package from another actor, establish trust,
    register anything, execute received code, or activate a retained release.
    """
    if (type(request) is not ReceiverHandoff
            or any(type(value) is not str for value in request)
            or request.intent not in ('fresh', 'recover')):
        raise ValueError('Expected an exact trusted receiving handoff selection')
    identity, pin, attempt_id, intent = request
    selection = {} if resident_host_build_sha256 is None else {'resident_host_build_sha256': resident_host_build_sha256}
    selected = _receiver_promotion_coordinates(store, releases, identity, pin, attempt_id)
    if intent == 'fresh':
        if any(_receiver_path_present(path) for path in (selected.destination, selected.pending, selected.receipt)):
            raise FileExistsError('Receiver promotion destination or attempt is occupied')
        stage_received_candidate_data(selected.store, identity, pin, attempt_id=attempt_id, **selection)
        recover_promotion = False
    else:
        # A known promotion record only permits exact readback. Without it,
        # the retention owner verifies the fixed destination, pending name and
        # record are all still absent, and independently verifies the already
        # staged bundle before proceeding. No unknown effect is repeated.
        recover_promotion = _receiver_path_present(selected.receipt)
    retained = retain_staged_candidate_data(selected.store, selected.releases, identity, pin,
                                             attempt_id=attempt_id, resume=recover_promotion, **selection)
    return ReceivedCandidateData(identity, pin, attempt_id, retained)


def candidate_status(output: Path, identity: str) -> dict:
    """Read back local preparation only; never grant independent qualification."""
    _require_payload_pin(identity)
    prepared = output.absolute() / identity / 'prepared'
    try:
        _ordinary_directory_path(prepared.parent, missing_ok=True)
        try:
            prepared.lstat()
        except FileNotFoundError:
            return dict(candidateId=identity, status='not-prepared')
        _ordinary_directory_path(prepared)
        receipt = prepared / 'preparation.json'
        if not _launcher_module()._direct_regular_file(receipt.lstat()):
            raise ValueError('Preparation record must be an ordinary single-link file')
        record = json.loads(receipt.read_bytes())
        if (not isinstance(record, dict)
                or set(record) != {'candidateId', 'inputs', 'status', 'attempt', 'sealSha256'}
                or record['candidateId'] != identity or record['status'] != 'prepared'
                or not isinstance(record['inputs'], dict)
                or hashlib.sha256(_candidate_json(record['inputs'])).hexdigest() != identity
                or not isinstance(record['attempt'], str)
                or not re.fullmatch(r'attempt-[a-z0-9_]+', record['attempt'])
                or not isinstance(record['sealSha256'], str)):
            raise ValueError('Preparation record does not bind the expected candidate')
        seal = verify_payload_seal_file(prepared / 'bundle', prepared / 'payload-seal.json', record['sealSha256'])
        _require_sealed_candidate(seal, identity)
    except (ValueError, OSError) as exc:
        raise CandidateStateUnconfirmed(f'Cannot confirm preparation at {prepared}: {exc}') from exc
    return dict(record, path=str(prepared))


def _bind_native_pcre2_evidence(repo: Path, commit: str, options: dict, path: Path, pin: str) -> int:
    """Bind detached bytes; return the declared size for the final ordinary-image check."""
    launcher = _launcher_module()

    def pinned_json(member, digest, limit):
        if type(digest) is not str or not re.fullmatch(r'[0-9a-f]{64}', digest):
            raise ValueError
        member = member.absolute()
        info = launcher._ordinary_native_member(member, label='Native evidence input')
        if not 0 < info.st_size <= limit:
            raise ValueError
        flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
        with os.fdopen(os.open(member, flags | getattr(os, 'O_NONBLOCK', 0)), 'rb') as stream:
            opened = os.fstat(stream.fileno())
            if (not launcher._direct_regular_file(opened) or not os.path.samestat(info, opened)
                    or opened.st_size != info.st_size):
                raise ValueError
            raw = stream.read(info.st_size + 1)
        if len(raw) != info.st_size or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError
        return _evidence_json(raw, 'native source evidence')

    try:
        assets, build_pin = options.get('native_operations_assets'), options.get('native_operations_build_sha256')
        if (not isinstance(path, Path) or not isinstance(assets, Path)
                or options.get('target') != 'windows-x64'
                or options.get('_development_operations') or options.get('_retaining')):
            raise ValueError
        proof = pinned_json(path, pin, 65536)
        stock = pinned_json(assets / launcher.OPERATIONS_BUILD_RECORD, build_pin, 4096)
        size = launcher._ordinary_native_member(assets.absolute() / launcher.OPERATIONS_EXE).st_size
        _, info = _archive_repository_info(repo)
        # Assembly still checks the exact stock record, Cargo inputs, image and
        # notices before copying and verifies its copied asset. No second image scan.
        fields = ('cargoLockSha256', 'nativeSourceSha256', 'matcherSourceSha256', 'reminderSourceSha256')
        expected = dict(evidenceType='orche-native-external-pcre2-source-evidence-candidate-v1',
                        source=commit, tree=info('--verify', commit + '^{tree}'),
                        stockSchema1RecordSha256=build_pin, candidateNoticesSha256=stock['noticesSha256'],
                        nativeExecutable=dict(bytes=size, sha256=stock['executableSha256']),
                        physicalSourceInputs={key: stock[key] for key in fields})
        if (type(proof) is not dict or any(proof.get(key) != value for key, value in expected.items())
                or type(proof['nativeExecutable']['bytes']) is not int):
            raise ValueError
        # The producer supplies these evidence references. Do not follow or qualify either one here.
        references = (proof['linkProofSha256'], proof['externalPackage']['qualifiedPackageReceiptSha256'])
        if any(type(value) is not str or not re.fullmatch(r'[0-9a-f]{64}', value) for value in references):
            raise ValueError
    except (KeyError, TypeError, ValueError, OSError, RecursionError):
        # Neither the private location nor any opaque evidence fields belong in a receipt or diagnostic.
        raise ValueError('Detached native source evidence does not match the selected inputs') from None
    return size


def prepare_candidate(repo: Path, commit: str, runtime: Path, output: Path, options: dict, *,
                      native_pcre2_evidence: Path | None = None, native_pcre2_evidence_sha256: str | None = None) -> dict:
    """Prepare an exact sealed candidate; no qualification or activation is performed."""
    if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', commit):
        raise ValueError('Source must be an exact lowercase Git commit ID')
    output = output.absolute()
    parent = _committed_output_parent(repo, runtime, output)
    selected = options.get('resident_host_assets'), options.get('resident_host_build_sha256')
    if any(value is not None for value in selected):
        assets, pin = selected
        allowed = {'target', 'release', 'runtime_evidence', 'resident_host_assets', 'resident_host_build_sha256'}
        if (not isinstance(assets, Path) or options.get('release') != 'development'
                or any(value is not None for key, value in options.items() if key not in allowed)
                or native_pcre2_evidence is not None or native_pcre2_evidence_sha256 is not None):
            raise ValueError('Resident host requires a standalone exact development selection')
        proof = _launcher_module().verify_resident_host(assets.absolute(), options['target'], pin)
        # Keep one admitted source snapshot for the pre-effect input check and the actual build.
        with _admitted_source_snapshot(repo, commit, parent, options['target']) as source:
            _resident_source(source, proof)
            return _prepare_admitted_candidate(repo, commit, runtime, output, options, source=source)
    return _prepare_admitted_candidate(repo, commit, runtime, output, options, native_pcre2_evidence,
                                       native_pcre2_evidence_sha256)


def _prepare_admitted_candidate(repo, commit, runtime, output, options, native_pcre2_evidence=None,
                                native_pcre2_evidence_sha256=None, *, source=None):
    evidence = options['runtime_evidence'].read_bytes()
    builder = _local_builder_identity()
    inputs = dict(schema='orche-candidate-inputs.v2', sourceCommit=commit, builder=builder,
                  target=options['target'], release=options['release'],
                  runtimeEvidenceSha256=hashlib.sha256(evidence).hexdigest(),
                  nativePins={key: value for key, value in options.items()
                              if key.endswith('_sha256') and value is not None})
    expected_operations_size = None
    if native_pcre2_evidence is not None or native_pcre2_evidence_sha256 is not None:
        expected_operations_size = _bind_native_pcre2_evidence(
            repo, commit, options, native_pcre2_evidence, native_pcre2_evidence_sha256)
        inputs['nativePins']['native_operations_pcre2_evidence_sha256'] = native_pcre2_evidence_sha256
    identity = hashlib.sha256(_candidate_json(inputs)).hexdigest()
    root = output / identity
    _ordinary_directory_path(root, missing_ok=True)
    root.mkdir(parents=True, exist_ok=True)
    prepared = root / 'prepared'
    if candidate_status(output, identity)['status'] == 'prepared':
        raise FileExistsError(f'Candidate already prepared: {prepared}; qualify that exact output separately')

    attempt = Path(tempfile.mkdtemp(prefix='attempt-', dir=root))
    _write_candidate_record(attempt / 'started.json', dict(candidateId=identity, inputs=inputs))
    stage = 'source-preparation'

    def begin_assembly():
        nonlocal stage
        stage = 'assembly'

    try:
        with tempfile.TemporaryDirectory(prefix=f'.orche-{attempt.name}-', dir=output) as temp:
            work = Path(temp)
            # Keep the exact evidence used to identify the candidate, not a later read.
            evidence_path = work / 'runtime-evidence.json'
            evidence_path.write_bytes(evidence)
            bundle = work / 'bundle'
            selection = dict(options, runtime_evidence=evidence_path)
            if source is None:
                _build_committed(repo, commit, runtime, bundle, selection, begin_assembly=begin_assembly)
            else:
                begin_assembly()
                build(source, runtime, bundle, **selection)
            stage = 'seal'
            if expected_operations_size is not None:
                launcher = _launcher_module()
                image = bundle / 'native' / launcher.OPERATIONS_EXE
                actual_size = launcher._ordinary_native_member(image, label='Native operations output').st_size
                if actual_size != expected_operations_size:
                    raise ValueError('Detached native source evidence does not match the assembled image size')
            _write_candidate_record(bundle / CANDIDATE_INPUTS, inputs)
            seal = payload_seal(bundle)
            if native_pcre2_evidence_sha256 and any(
                    row[:2] == ['file', native_pcre2_evidence_sha256] for row in json.loads(seal)['members'].values()):
                raise ValueError('Detached native source evidence must not be a payload member')
            if _local_builder_identity() != builder:
                raise ValueError('Builder identity changed during candidate preparation')
            (work / 'payload-seal.json').write_bytes(seal)
            record = dict(candidateId=identity, inputs=inputs, status='prepared', attempt=attempt.name,
                          sealSha256=hashlib.sha256(seal).hexdigest())
            _write_candidate_record(work / 'preparation.json', record)
            evidence_path.unlink()
            stage = 'commit-preparation'
            work.rename(prepared)
    except (ValueError, OSError, subprocess.CalledProcessError, tarfile.TarError, KeyboardInterrupt) as exc:
        reason = 'Interrupted by operator' if isinstance(exc, KeyboardInterrupt) else str(exc)
        if stage == 'commit-preparation':
            try:
                observed = candidate_status(output, identity)
            except CandidateStateUnconfirmed as unconfirmed:
                raise CandidateStateUnconfirmed(f'{unconfirmed}; commit diagnostic: {reason}') from exc
            if observed.get('attempt') == attempt.name:
                return observed
        _record_candidate_failure(attempt, identity, stage, reason, exc)
        raise
    observed = candidate_status(output, identity)
    if observed.get('attempt') != attempt.name:
        raise CandidateStateUnconfirmed(f'Preparation commit could not be read back at {prepared}')
    return observed


def _seal_cli(argv: list[str]) -> bool:
    match argv[:1]:
        case ['seal-payload']:
            parser = argparse.ArgumentParser(prog='build.py seal-payload')
            parser.add_argument('root', type=Path)
            args = parser.parse_args(argv[1:])
            sys.stdout.buffer.write(payload_seal(args.root))
        case ['verify-payload']:
            parser = argparse.ArgumentParser(prog='build.py verify-payload')
            parser.add_argument('root', type=Path)
            parser.add_argument('seal', type=Path)
            parser.add_argument('sha256')
            parser.add_argument('--candidate-id', help='Expected candidate identity from independent release inputs')
            args = parser.parse_args(argv[1:])
            try:
                seal = verify_payload_seal_file(args.root, args.seal, args.sha256)
                if args.candidate_id is not None:
                    _require_payload_pin(args.candidate_id)
                    _require_sealed_candidate(seal, args.candidate_id)
            except ValueError as exc:
                parser.exit(1, f'Orche: payload verification failed: {exc}\n')
            except OSError as exc:
                reason = exc.strerror or type(exc).__name__
                parser.exit(1, f'Orche: cannot read the bundle or detached seal: {reason}\n')
            print('Orche: full payload seal verified; no installation started.')
        case ['inspect-candidate']:
            parser = argparse.ArgumentParser(prog='build.py inspect-candidate')
            parser.add_argument('output', type=Path, help='Candidate store')
            parser.add_argument('candidate_id')
            args = parser.parse_args(argv[1:])
            try:
                status = candidate_status(args.output, args.candidate_id)
            except CandidateStateUnconfirmed as exc:
                parser.exit(3, f'Orche: candidate state unconfirmed: {exc}\n')
            except ValueError as exc:
                parser.exit(2, f'Orche: invalid candidate identity: {exc}\n')
            print(json.dumps(status, sort_keys=True))
        case _:
            return False
    return True


def main() -> None:
    if _seal_cli(sys.argv[1:]):
        return
    prepare = sys.argv[1:2] == ['prepare-candidate']
    parser = argparse.ArgumentParser(
        description=__doc__, prog='build.py prepare-candidate' if prepare else None,
        epilog=('Candidate preparation requires --source-commit and does not perform independent qualification.'
                if prepare else 'Use prepare-candidate for a sealed, exact-commit preparation.'),
    )
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--source-commit', help='Build from this exact Git commit, not the checkout')
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--runtime-evidence', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--target', choices=tuple(TARGETS), required=True)
    parser.add_argument('--release', required=True, help='Use development for a local prototype; do not invent product versioning')
    parser.add_argument('--publication-matcher', type=Path)
    parser.add_argument('--publication-matcher-sha256')
    parser.add_argument('--publication-matcher-notices', type=Path)
    parser.add_argument('--publication-matcher-notices-sha256')
    parser.add_argument('--retained-copy', type=Path)
    parser.add_argument('--retained-copy-sha256')
    parser.add_argument('--retained-copy-notices', type=Path)
    parser.add_argument('--retained-copy-notices-sha256')
    parser.add_argument('--journal-assets', type=Path)
    parser.add_argument('--journal-build-sha256')
    parser.add_argument('--native-operations-assets', type=Path, help='Qualified Windows x64 retention only')
    parser.add_argument('--native-operations-build-sha256')
    if prepare:
        parser.add_argument('--resident-host-assets', type=Path, help='Fixed build members for data-only retention')
        parser.add_argument('--resident-host-build-sha256', help='Independently selected resident build record')
        parser.add_argument('--native-operations-pcre2-evidence', type=Path,
                            help='Detached source evidence; never packed or treated as receiver authority')
        parser.add_argument('--native-operations-pcre2-evidence-sha256', help='Separately supplied exact SHA-256')
    args = parser.parse_args(sys.argv[2:] if prepare else None)
    options = dict(target=args.target, release=args.release,
                   runtime_evidence=args.runtime_evidence, publication_matcher=args.publication_matcher,
                   publication_matcher_sha256=args.publication_matcher_sha256,
                   publication_matcher_notices=args.publication_matcher_notices,
                   publication_matcher_notices_sha256=args.publication_matcher_notices_sha256,
                   retained_copy=args.retained_copy, retained_copy_sha256=args.retained_copy_sha256,
                   retained_copy_notices=args.retained_copy_notices,
                   retained_copy_notices_sha256=args.retained_copy_notices_sha256,
                   journal_assets=args.journal_assets, journal_build_sha256=args.journal_build_sha256,
                   native_operations_assets=args.native_operations_assets,
                   native_operations_build_sha256=args.native_operations_build_sha256)
    if prepare:
        if args.resident_host_assets is not None or args.resident_host_build_sha256 is not None:
            options.update(resident_host_assets=args.resident_host_assets,
                           resident_host_build_sha256=args.resident_host_build_sha256)
        if args.source_commit is None:
            parser.error('candidate preparation requires --source-commit')
        try:
            result = prepare_candidate(
                args.source, args.source_commit, args.runtime, args.output, options,
                native_pcre2_evidence=args.native_operations_pcre2_evidence,
                native_pcre2_evidence_sha256=args.native_operations_pcre2_evidence_sha256)
        except CandidateStateUnconfirmed as exc:
            parser.exit(3, f'Orche: candidate state unconfirmed: {exc}\n'
                           'No independent qualification was performed.\n')
        except KeyboardInterrupt as exc:
            parser.exit(130, 'Orche: candidate preparation interrupted.\n'
                             'This preparation attempt did not perform independent qualification. '
                             'The final candidate state was not confirmed.\n'
                             + ''.join(f'{note}\n' for note in getattr(exc, '__notes__', ())))
        except (ValueError, OSError, subprocess.CalledProcessError, tarfile.TarError) as exc:
            parser.exit(1, f'Orche: candidate preparation error: {exc}\n'
                           'This preparation attempt did not perform independent qualification. '
                           'The exit status alone does not establish the final candidate state.\n'
                           + ''.join(f'{note}\n' for note in getattr(exc, '__notes__', ())))
        try:
            print(json.dumps(result, sort_keys=True), flush=True)
        except KeyboardInterrupt:
            parser.exit(130, 'Orche: candidate result output interrupted.\n'
                             'This command did not perform independent qualification; '
                             'the exit status does not establish the final candidate state.\n')
    elif args.source_commit is None:
        build(args.source, args.runtime, args.output, **options)
    else:
        try:
            _build_committed(args.source, args.source_commit, args.runtime, args.output.absolute(), options)
        except SourceTransportError as exc:
            parser.exit(exc.status, f'{exc}\n')


if __name__ == '__main__':
    main()

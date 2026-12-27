#!/usr/bin/env python3
"""Repository-local `.scratch/` valuables watchdog -- READ-ONLY.

REFRAME (2026-07-17). The operator reset this tool's purpose and this rewrite
DELETES the entire prior mutation engine (sweep / quarantine / restore / purge /
`.hold` / manifest / digest machinery, v1-v20 of the janitor):

    "mne ne nuzhen skript dlya udaleniya scratch, ya mogu eto sdelat sam v
    lyuboy moment. mne nado chtoby v scratch sledili chtoby ne khranilis dolgo
    vazhnye poleznye dannye, kotorye ya mogu sluchayno zatert." + "za etim
    dolzhen sledit agent sam" (no user-run command; the agent watches).

    English: "I don't need a script to delete scratch -- I can do that myself
    any time. I need `.scratch/` WATCHED so that valuable data doesn't linger
    there long enough for me to accidentally overwrite it." + "the AGENT must
    watch this on its own."

See `work-items/active/2026-07-16-cleanup-routine/design-watchdog-reframe.md`
for the locked design this rewrite implements. Do NOT resurrect any
move/delete/quarantine/hold/restore path here -- that surface is exactly where
every prior data-loss round in this file's history lived.

PREDICATE REDESIGN (2026-07-17, adversarial-review follow-up). The first cut
of this watchdog gated purely on age (>7 days). Live-tree evidence killed that
gate: a random sample of flagged files on this repository's own `.scratch/`
showed 58 of 59 resolvable files were BYTE-IDENTICAL to a git blob already in
this repository's object history -- i.e. recoverable, not actually at risk of
loss, and the detector's real-world precision on age alone was near zero
(8631 flagged, almost all noise). The PRIMARY predicate is now git-content-
uniqueness: a file is a candidate only if its exact bytes do not already exist
as a blob anywhere in the local repository's object database (any commit, any
branch -- content git can already recover, regardless of whether this
particular copy was ever tracked). Age is DEMOTED from a gate to a severity /
sort key (newest-modified first). The junk denylist and the non-empty filter
remain SECONDARY filters on top of uniqueness. When `.scratch/` is not inside
a git repository, git is unavailable, or any git call fails, this fails OPEN
to the original age-gated behavior (see `scan_valuables`'s docstring) rather
than silently returning nothing.

The module exposes three read-only owners:

  * `scan_valuables()` -- pure, read-only. Walks a `.scratch/` tree and
    returns every candidate valuable file (git-unique when git is available,
    else age-gated). It NEVER writes, moves, deletes, renames, or creates
    anything, on any platform, under any code path -- the filesystem/process
    calls anywhere in its call graph are `os.scandir`, `DirEntry.is_symlink` /
    `is_dir` / `is_file` / `.stat`, `os.path.isjunction`, `Path.stat`, and two
    READ-ONLY git subprocesses (`git hash-object` WITHOUT `-w`, and
    `git cat-file --batch-check`) -- neither writes to the object database.
  * `classify_owned_tree()` -- pure, bounded, link-safe classification of one
    producer-owned evidence root. It opens regular files read-only, verifies
    stable identities while hashing, and additionally checks independent Git
    storage and named-ref reachability. It returns proof data but never applies
    a disposition. The cheap watchdog is advisory and cannot authorize cleanup.
  * `main()` -- a thin CLI that prints the scan as a human report (or JSON),
    for a developer to run by hand from this repository, purely for
    debugging. It performs no mutation either.

WHY THIS STAYS REPOSITORY-LOCAL, AND WHERE THE "AGENT WATCHES AUTOMATICALLY"
PIECE ACTUALLY LIVES. The mechanism the operator asked for -- the agent
watching without being told to run anything -- is the SessionStart hook at
`scripts/universal-hooks/scripts/check-scratch-valuables.py`. That hook is
installed into arbitrary target repositories by the pack installer (the same
way as `mcp-usage-reminder`), so it cannot import this module: this file
stays repository-local to Orchestrarium's own working tree (consistent with
the prior engine, which was never installed into provider packs either). The
hook therefore carries its own small, deliberately self-contained mirror of
the scan below, INCLUDING the git-uniqueness predicate. If the algorithm
changes here, update both -- each file's docstring points at the other.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat as stat_module
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Iterator, Sequence


SCRATCH_DIRNAME = ".scratch"

# Fallback-only now (see `scan_valuables`): used purely when git is
# unavailable for this scan. Overridable per call via
# `scan_valuables(..., fallback_age_days=...)` or `--fallback-age-days` on
# the CLI.
VALUABLE_AGE_THRESHOLD_DAYS = 7

SECONDS_PER_DAY = 24 * 60 * 60

# `os.path.isjunction` is 3.12+; on older interpreters fall back to the raw
# FILE_ATTRIBUTE_REPARSE_POINT stat bit (see `_is_link_or_reparse`).
_HAS_ISJUNCTION = hasattr(os.path, "isjunction")
_REPARSE_POINT_ATTR = getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)

_GIT_TIMEOUT_SECONDS = 60
MAX_OWNED_TREE_FILES = 4096
MAX_OWNED_TREE_ENTRIES = 8192
MAX_OWNED_TREE_BYTES = 256 * 1024 * 1024


class OwnedTreeClassificationError(Exception):
    def __init__(self, failure_id: str, detail: str):
        super().__init__(detail)
        self.failure_id = failure_id


@dataclass(frozen=True)
class OwnedTreeSnapshot:
    """Read-only identity and raw-byte Git custody result, not a layout backup."""

    identity_digest: str
    file_count: int
    directory_count: int
    total_bytes: int
    all_git_recoverable: bool
    git_check_complete: bool


@dataclass(frozen=True)
class RootInspection:
    """One non-following metadata observation of an owned root."""

    exists: bool
    is_directory: bool
    is_link_or_reparse: bool
    identity: tuple[int, int, int, int, int] | None
    is_regular_file: bool = False


@dataclass(frozen=True)
class OwnedNamespaceInspection:
    """Direct run/entry roots under one canonical scratch owner namespace."""

    originals: frozenset[Path]
    tombstones: frozenset[Path]


@dataclass(frozen=True)
class JunkDenylist:
    """The watchdog's SECONDARY junk classification, applied on top of the
    primary git-uniqueness predicate (see the module docstring): a
    unique-but-junk file (a timestamped log, a capture artifact) is still
    excluded. Bias to OVER-warn (per the locked design) -- every list here
    stays NARROW and evidence-based (only patterns actually
    routine/transient in this repository's own `.scratch/` usage). A
    denylist entry is a decision to NEVER surface a match, so an over-broad
    entry silently hides real data from the operator; when in doubt, leave a
    pattern OUT and let the file be flagged.

    extensions:
        File suffixes (casefold, with the leading dot) that are always junk,
        wherever they sit -- routine tool stdout/stderr/log/temp churn plus
        common editor swap files (`.swp`/`.swo`). DELIBERATE SPEC CHOICE,
        stated here rather than left implicit: `.log`/`.out`/`.err` are a
        BLANKET extension rule (any file with one of these suffixes is junk
        regardless of location), which trades away some of the "bias to
        over-warn" principle -- a hand-authored `.log` would be silently
        excluded. That tradeoff is the locked design's own choice (see
        `design-watchdog-reframe.md`), not an oversight; narrowing it to a
        location-scoped rule is a possible future revision, not this one.
    junk_basenames:
        Exact file basenames (casefold) that are always junk wherever they
        sit -- OS/editor litter that carries no user-authored content
        (`Thumbs.db`, `.DS_Store`).
    unambiguous_cache_directory_names:
        Directory basenames (casefold) whose entire subtree is junk and is
        not even walked, pruned at ANY depth -- these names are never
        ambiguous with a hand-authored folder (nothing hand-authored ever
        lives inside `__pycache__`, `node_modules`, `.pytest_cache`,
        `.mypy_cache`, or `.ruff_cache`, no matter how deep they sit under
        `.scratch/`). A prior direct-child-only version of this rule leaked
        hundreds of nested `__pycache__/*.pyc` files from review-snapshot
        subtrees straight into the flagged set -- machine artifacts, not
        data to rescue.
    directory_names:
        Directory basenames (casefold) whose entire subtree is junk and is
        not even walked, but ONLY when a DIRECT child of `.scratch/` --
        `build`/`dist`/`.cache` COULD coincidentally name a hand-authored
        folder (e.g. `.scratch/plans/build/notes.md`, where `build` is
        nested two levels down), so a deeper match is walked normally and
        NOT pruned. This is the ambiguous half of directory pruning; see
        `unambiguous_cache_directory_names` for the any-depth half.
    prompt_capture_dirnames / prompt_capture_extensions:
        A narrower rule for one specific known-transient shape: an
        external-CLI dispatch's captured prompt plus its stdout/stderr,
        conventionally written as a `<stem>.md` / `<stem>.out` / `<stem>.err`
        triple (or an older `<stem>.stdout` / `.stderr` / `.stdout.txt` /
        `.stderr.txt` / `.last.txt` / `.events.txt` capture shape also seen
        in this repository's history) under a directory literally named
        `codex-prompts` or `claude-prompts`. Deliberately NOT a blanket
        "`.md` is junk" rule -- a `.md` note anywhere else in `.scratch/` is
        exactly the kind of hand-authored data this watchdog exists to
        protect. `prompt_capture_extensions` entries are matched by
        `str.endswith`, not `Path.suffix`, so the two-part suffixes above
        (`.stdout.txt` etc.) match correctly.
    self_report_basename:
        This watchdog writes nothing today (see the module docstring), but a
        future report persisted under `.scratch/` must never flag itself as
        a rescue candidate. Reserved now so that addition never needs a
        second denylist edit.
    """

    extensions: frozenset[str] = field(
        default_factory=lambda: frozenset({".tmp", ".log", ".out", ".err", ".swp", ".swo"})
    )
    junk_basenames: frozenset[str] = field(
        default_factory=lambda: frozenset({"thumbs.db", ".ds_store"})
    )
    unambiguous_cache_directory_names: frozenset[str] = field(
        default_factory=lambda: frozenset(
            {
                "__pycache__",
                "node_modules",
                ".pytest_cache",
                ".mypy_cache",
                ".ruff_cache",
            }
        )
    )
    directory_names: frozenset[str] = field(
        default_factory=lambda: frozenset({".cache", "dist", "build"})
    )
    prompt_capture_dirnames: frozenset[str] = field(
        default_factory=lambda: frozenset({"codex-prompts", "claude-prompts"})
    )
    prompt_capture_extensions: frozenset[str] = field(
        default_factory=lambda: frozenset(
            {
                ".md",
                ".out",
                ".err",
                ".stdout",
                ".stderr",
                ".stdout.txt",
                ".stderr.txt",
                ".last.txt",
                ".events.txt",
            }
        )
    )
    self_report_basename: str = ".scratch-valuables-report.json"

    def is_unambiguous_cache_directory(self, name: str) -> bool:
        return name.casefold() in {d.casefold() for d in self.unambiguous_cache_directory_names}

    def is_junk_directory(self, name: str) -> bool:
        return name.casefold() in {d.casefold() for d in self.directory_names}

    def is_junk_file(self, relative_path: Path) -> bool:
        if relative_path.name == self.self_report_basename:
            return True
        name_casefold = relative_path.name.casefold()
        if name_casefold in self.junk_basenames:
            return True
        suffix = relative_path.suffix.casefold()
        if suffix in self.extensions:
            return True
        if any(
            name_casefold.endswith(ext.casefold()) for ext in self.prompt_capture_extensions
        ) and any(
            part.casefold() in {d.casefold() for d in self.prompt_capture_dirnames}
            for part in relative_path.parts[:-1]
        ):
            return True
        return False


DEFAULT_JUNK_DENYLIST = JunkDenylist()


@dataclass(frozen=True)
class Valuable:
    """One flagged file: non-empty, non-junk, and (when git is available)
    git-content-unique; else age-gated in the fallback path."""

    relative_path: Path
    age_days: float
    size: int

    def as_dict(self) -> dict[str, object]:
        return {
            "path": self.relative_path.as_posix(),
            "age_days": round(self.age_days, 2),
            "size": self.size,
        }


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _coerce_now(now: datetime | None) -> datetime:
    value = now or _utc_now()
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _age_days(mtime: float, now: datetime) -> float:
    return max(0.0, (now.timestamp() - mtime) / SECONDS_PER_DAY)


def _is_link_or_reparse(entry: os.DirEntry) -> bool:
    """True for a symlink OR any other reparse point -- notably an NTFS
    directory JUNCTION (`IO_REPARSE_TAG_MOUNT_POINT`), which is the gap this
    check exists to close. `entry.is_symlink()` alone only recognizes
    `IO_REPARSE_TAG_SYMLINK` and returns **False** for a junction (confirmed
    on this platform: `os.path.isjunction()` reports `True` and
    `DirEntry.is_symlink()` reports `False` for the identical entry), so a
    walker that trusted `is_symlink()` alone would DESCEND into a junction
    and enumerate files entirely outside `.scratch/` -- a direct violation of
    this module's "reparse points are never followed" invariant, and on the
    operator's own platform (win32).

    Prefers `os.path.isjunction` (3.12+, the correct stdlib primitive for
    this) and falls back to the raw `FILE_ATTRIBUTE_REPARSE_POINT` stat bit
    on older interpreters -- a broader check that also happens to catch
    every reparse tag, not just junctions, and is a harmless no-op on POSIX,
    where the attribute is simply absent."""

    try:
        if entry.is_symlink():
            return True
    except OSError:
        return True  # cannot tell -> treat as unsafe to descend/yield
    if _HAS_ISJUNCTION:
        try:
            return os.path.isjunction(entry.path)
        except OSError:
            return True
    try:
        info = entry.stat(follow_symlinks=False)
    except OSError:
        return True
    return bool(getattr(info, "st_file_attributes", 0) & _REPARSE_POINT_ATTR)


def _stat_is_link_or_reparse(info: os.stat_result) -> bool:
    return stat_module.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & _REPARSE_POINT_ATTR
    )


def _path_lstat(path: Path) -> os.stat_result:
    try:
        info = path.lstat()
    except OSError as exc:
        raise OwnedTreeClassificationError(
            "SCRATCH-INVENTORY-UNREADABLE", f"cannot inspect {path.name}"
        ) from exc
    if _stat_is_link_or_reparse(info):
        raise OwnedTreeClassificationError(
            "SCRATCH-INVENTORY-UNSAFE", f"link or reparse entry: {path.name}"
        )
    if _HAS_ISJUNCTION:
        try:
            if os.path.isjunction(path):
                raise OwnedTreeClassificationError(
                    "SCRATCH-INVENTORY-UNSAFE", f"junction entry: {path.name}"
                )
        except OSError as exc:
            raise OwnedTreeClassificationError(
                "SCRATCH-INVENTORY-UNSAFE", f"cannot classify {path.name}"
            ) from exc
    return info


def inspect_root_no_follow(path: Path) -> RootInspection:
    """Inspect one path without following it or enumerating its contents."""

    try:
        info = Path(path).lstat()
    except FileNotFoundError:
        return RootInspection(False, False, False, None)
    except OSError as exc:
        raise OwnedTreeClassificationError(
            "SCRATCH-INVENTORY-UNREADABLE", f"cannot inspect {Path(path).name}"
        ) from exc
    linked = _stat_is_link_or_reparse(info)
    if not linked and _HAS_ISJUNCTION:
        try:
            linked = os.path.isjunction(path)
        except OSError as exc:
            raise OwnedTreeClassificationError(
                "SCRATCH-INVENTORY-UNREADABLE", f"cannot inspect {Path(path).name}"
            ) from exc
    return RootInspection(
        True,
        stat_module.S_ISDIR(info.st_mode),
        linked,
        _identity_parts(info),
        stat_module.S_ISREG(info.st_mode),
    )


def inspect_owned_namespace(owner_root: Path) -> OwnedNamespaceInspection:
    """Inspect only canonical run and evidence roots, never their contents."""

    root = inspect_root_no_follow(owner_root)
    if not root.exists:
        return OwnedNamespaceInspection(frozenset(), frozenset())
    if root.is_link_or_reparse or not root.is_directory:
        raise OwnedTreeClassificationError(
            "SCRATCH-INVENTORY-UNSAFE", "owned scratch namespace is not a plain directory"
        )
    originals: set[Path] = set()
    tombstones: set[Path] = set()
    try:
        with os.scandir(owner_root) as runs:
            run_entries = list(runs)
        for run in run_entries:
            run_root = inspect_root_no_follow(Path(run.path))
            if run_root.is_link_or_reparse or not run_root.is_directory:
                raise OwnedTreeClassificationError(
                    "SCRATCH-INVENTORY-UNSAFE", f"unsafe scratch run namespace: {run.name}"
                )
            with os.scandir(run.path) as entries:
                leaves = list(entries)
            for entry in leaves:
                leaf = inspect_root_no_follow(Path(entry.path))
                tombstone = re.fullmatch(
                    r"\..+\.orchestrarium-delete-[0-9a-f]{16}", entry.name
                ) is not None
                valid_original = leaf.is_directory or leaf.is_regular_file
                if (
                    leaf.is_link_or_reparse
                    or (tombstone and not leaf.is_directory)
                    or (not tombstone and not valid_original)
                ):
                    raise OwnedTreeClassificationError(
                        "SCRATCH-INVENTORY-UNSAFE",
                        f"unsafe scratch evidence namespace entry: {run.name}/{entry.name}",
                    )
                path = Path(entry.path)
                if tombstone:
                    tombstones.add(path)
                else:
                    originals.add(path)
    except OwnedTreeClassificationError:
        raise
    except OSError as exc:
        raise OwnedTreeClassificationError(
            "SCRATCH-INVENTORY-UNREADABLE", "cannot enumerate owned scratch namespace"
        ) from exc
    return OwnedNamespaceInspection(frozenset(originals), frozenset(tombstones))


def identity_matches(left: object, right: object) -> bool:
    """Compare public classifier snapshots without exposing their internals."""

    left_digest = getattr(left, "identity_digest", None)
    right_digest = getattr(right, "identity_digest", None)
    if isinstance(left_digest, str) and isinstance(right_digest, str):
        return left_digest == right_digest
    left_identity = getattr(left, "identity", None)
    right_identity = getattr(right, "identity", None)
    if left_identity is not None and right_identity is not None:
        return left_identity == right_identity and getattr(left, "exists", None) == getattr(
            right, "exists", None
        )
    return False


def _identity_parts(info: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        int(getattr(info, "st_dev", 0)),
        int(getattr(info, "st_ino", 0)),
        int(info.st_mode),
        int(info.st_size),
        int(getattr(info, "st_mtime_ns", int(info.st_mtime * 1_000_000_000))),
    )


def _same_open_identity(left: os.stat_result, right: os.stat_result) -> bool:
    """Compare pathname and handle stats using fields stable on this host.

    Windows may report a zero inode from ``DirEntry.stat`` and the real file
    index from ``fstat`` for the same file.  Size, write time, and file type are
    the stable cross-view fields there; POSIX additionally has stable device and
    inode values and uses the complete identity tuple.
    """

    if os.name == "nt":
        return (
            stat_module.S_IFMT(left.st_mode) == stat_module.S_IFMT(right.st_mode)
            and int(left.st_size) == int(right.st_size)
            and int(getattr(left, "st_mtime_ns", int(left.st_mtime * 1_000_000_000)))
            == int(getattr(right, "st_mtime_ns", int(right.st_mtime * 1_000_000_000)))
        )
    return _identity_parts(left) == _identity_parts(right)


def _read_regular_file_identity(path: Path, expected: os.stat_result) -> tuple[str, os.stat_result]:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        raise OwnedTreeClassificationError(
            "SCRATCH-INVENTORY-UNREADABLE", f"cannot open {path.name}"
        ) from exc
    try:
        opened = os.fstat(descriptor)
        if not _same_open_identity(opened, expected) or not stat_module.S_ISREG(
            opened.st_mode
        ):
            raise OwnedTreeClassificationError(
                "SCRATCH-INVENTORY-DRIFT", f"identity changed while opening {path.name}"
            )
        digest = hashlib.sha256()
        while True:
            block = os.read(descriptor, 1024 * 1024)
            if not block:
                break
            digest.update(block)
        final = os.fstat(descriptor)
        if not _same_open_identity(final, opened):
            raise OwnedTreeClassificationError(
                "SCRATCH-INVENTORY-DRIFT", f"identity changed while reading {path.name}"
            )
        return digest.hexdigest(), final
    finally:
        os.close(descriptor)


def _scratch_children(directory: Path) -> Iterator[os.DirEntry]:
    """Keep repositories and linked worktrees under their own Git owner."""
    # Bare and separate Git directories have no enclosing .git marker.
    # Recognize their layout within one directory without reading Git data.
    git_parts = set()
    with os.scandir(directory) as entries:
        for entry in entries:
            name = entry.name.casefold()
            if name in {"head", "objects", "refs"}:
                expected = entry.is_file if name == "head" else entry.is_dir
                if entry.is_symlink() or expected(follow_symlinks=False):
                    git_parts.add(name)
            if name == ".git" or len(git_parts) == 3:
                raise OwnedTreeClassificationError(
                    "SCRATCH-INVENTORY-UNSAFE", "nested Git workspace requires separate review"
                )
            yield entry


def classify_owned_tree(tree_root: Path, repository_root: Path) -> OwnedTreeSnapshot:
    """Completely classify one exact owned tree without mutating it.

    The walk refuses every link/junction/reparse point and is bounded by explicit
    file, entry, and byte ceilings. The returned digest covers directory and file
    identities, relative paths, and regular-file SHA-256 values. Git checks use
    the module's existing read-only `hash-object`/`cat-file` owner.
    """

    tree_root = Path(tree_root)
    repository_root = Path(repository_root)
    root_info = _path_lstat(tree_root)
    if not stat_module.S_ISDIR(root_info.st_mode):
        raise OwnedTreeClassificationError(
            "SCRATCH-INVENTORY-UNSAFE", "owned scratch root is not a directory"
        )

    digest = hashlib.sha256()
    digest.update(repr(("root", _identity_parts(root_info))).encode("utf-8"))
    stack: list[tuple[Path, Path]] = [(tree_root, Path("."))]
    files: list[Path] = []
    file_count = 0
    directory_count = 0
    entry_count = 0
    total_bytes = 0

    while stack:
        directory, relative_directory = stack.pop()
        directory_count += 1
        if directory_count + file_count > MAX_OWNED_TREE_ENTRIES:
            raise OwnedTreeClassificationError(
                "SCRATCH-INVENTORY-LIMIT", "owned scratch tree exceeds entry limit"
            )
        try:
            ordered = sorted(_scratch_children(directory), key=lambda entry: entry.name.casefold())
        except OSError as exc:
            raise OwnedTreeClassificationError(
                "SCRATCH-INVENTORY-UNREADABLE", f"cannot enumerate {relative_directory.as_posix()}"
            ) from exc
        child_directories: list[tuple[Path, Path]] = []
        for entry in ordered:
            entry_count += 1
            if entry_count > MAX_OWNED_TREE_ENTRIES:
                raise OwnedTreeClassificationError(
                    "SCRATCH-INVENTORY-LIMIT", "owned scratch tree exceeds entry limit"
                )
            relative = relative_directory / entry.name
            if _is_link_or_reparse(entry):
                raise OwnedTreeClassificationError(
                    "SCRATCH-INVENTORY-UNSAFE",
                    f"link or reparse entry: {relative.as_posix()}",
                )
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError as exc:
                raise OwnedTreeClassificationError(
                    "SCRATCH-INVENTORY-UNREADABLE",
                    f"cannot inspect {relative.as_posix()}",
                ) from exc
            if entry.is_dir(follow_symlinks=False):
                digest.update(
                    repr(("dir", relative.as_posix(), _identity_parts(info))).encode("utf-8")
                )
                child_directories.append((Path(entry.path), relative))
                continue
            if not entry.is_file(follow_symlinks=False):
                raise OwnedTreeClassificationError(
                    "SCRATCH-INVENTORY-UNSAFE",
                    f"non-regular entry: {relative.as_posix()}",
                )
            file_count += 1
            total_bytes += int(info.st_size)
            if file_count > MAX_OWNED_TREE_FILES or total_bytes > MAX_OWNED_TREE_BYTES:
                raise OwnedTreeClassificationError(
                    "SCRATCH-INVENTORY-LIMIT", "owned scratch tree exceeds file or byte limit"
                )
            path = Path(entry.path)
            content_sha256, stable_info = _read_regular_file_identity(path, info)
            digest.update(
                repr(
                    (
                        "file",
                        relative.as_posix(),
                        _identity_parts(stable_info),
                        content_sha256,
                    )
                ).encode("utf-8")
            )
            files.append(path)
        stack.extend(reversed(child_directories))

    git_root = _find_git_root(repository_root) if shutil.which("git") else None
    unique_paths = _durable_git_unique_paths(git_root, files) if git_root is not None else None
    return OwnedTreeSnapshot(
        identity_digest=digest.hexdigest(),
        file_count=file_count,
        directory_count=directory_count,
        total_bytes=total_bytes,
        all_git_recoverable=unique_paths == set() if unique_paths is not None else False,
        git_check_complete=unique_paths is not None,
    )


def release_target_absent(target: Path, repository_root: Path) -> bool:
    """Prove absence at an ordinary no-follow repository component boundary."""
    target = Path(target)
    repository_root = Path(repository_root)
    try:
        relative = target.relative_to(repository_root)
    except ValueError as exc:
        raise OwnedTreeClassificationError("SCRATCH-INVENTORY-UNSAFE", "link target escapes repository") from exc
    if not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
        raise OwnedTreeClassificationError("SCRATCH-INVENTORY-UNSAFE", "link target is not canonical")
    if any("\x00" in part for part in relative.parts) or (os.name == "nt" and any(
        os.path.isreserved(part) if hasattr(os.path, "isreserved") else (
            any(char in '<>:"|?*' or ord(char) < 32 for char in part)
            or part.endswith((".", " ")) or PureWindowsPath(part).is_reserved()
        ) for part in relative.parts
    )):
        raise OwnedTreeClassificationError("SCRATCH-INVENTORY-UNSAFE", "link target has a malformed component")
    cursor = repository_root
    if not stat_module.S_ISDIR(_path_lstat(cursor).st_mode):
        raise OwnedTreeClassificationError("SCRATCH-INVENTORY-UNSAFE", "repository root is not ordinary")
    for part in relative.parts:
        cursor /= part
        try:
            info = _path_lstat(cursor)
        except OwnedTreeClassificationError as exc:
            if isinstance(exc.__cause__, FileNotFoundError):
                return True
            raise
        if cursor != target and not stat_module.S_ISDIR(info.st_mode):
            raise OwnedTreeClassificationError("SCRATCH-INVENTORY-UNSAFE", "link target parent is not ordinary")
    return False


def snapshot_release_tree(
    tree_root: Path,
    repository_root: Path,
    *,
    original_root: Path | None = None,
    verify_link_targets: bool = True,
) -> tuple[dict[str, str], ...]:
    """Opt-in exact no-follow inventory for one retained release root.

    The ordinary classifier above remains strict: it never admits a link. A
    replay may inventory a partially removed tombstone without dereferencing
    vanished in-root link targets; the lifecycle owner checks those targets
    against the receipt only when they are outside the released root.
    """
    tree_root = Path(tree_root)
    repository_root = Path(os.path.abspath(repository_root))
    original_root = Path(original_root) if original_root is not None else tree_root
    rows: list[dict[str, str]] = []
    stack: list[tuple[Path, Path]] = [(tree_root, Path("."))]
    files = 0
    total_bytes = 0
    while stack:
        path, relative = stack.pop()
        info = path.lstat()
        if _stat_is_link_or_reparse(info) or (_HAS_ISJUNCTION and os.path.isjunction(path)):
            if not stat_module.S_ISLNK(info.st_mode):
                raise OwnedTreeClassificationError("SCRATCH-INVENTORY-UNSAFE", "non-symlink reparse entry")
            raw_target = os.readlink(path)
            raw_bytes = os.fsencode(raw_target)
            # Windows exposes the native substitute name for absolute links.
            # Strip its namespace prefix only for lexical repository matching;
            # keep the original bytes in the bound raw-text digest.
            lexical_target = raw_target[4:] if raw_target.startswith("\\\\?\\") else raw_target
            logical_link = original_root if relative == Path(".") else original_root / relative
            target = Path(os.path.normpath(
                lexical_target if os.path.isabs(lexical_target)
                else os.path.join(logical_link.parent, lexical_target)
            ))
            try:
                target_relative = target.relative_to(repository_root)
            except ValueError as exc:
                raise OwnedTreeClassificationError("SCRATCH-INVENTORY-UNSAFE", "link target escapes repository") from exc
            if not target_relative.parts or any(part in {"", ".", ".."} for part in target_relative.parts):
                raise OwnedTreeClassificationError("SCRATCH-INVENTORY-UNSAFE", "link target is not canonical")
            target_class = "inside-root" if target == original_root or original_root in target.parents else "repository"
            row = {
                "path": relative.as_posix(), "kind": "symlink",
                "rawTargetSha256": hashlib.sha256(raw_bytes).hexdigest(),
                "targetPath": target_relative.as_posix(), "targetClass": target_class,
            }
            if verify_link_targets:
                if release_target_absent(target, repository_root):
                    row["targetKind"] = "absent"
                else:
                    target_kind, target_sha256 = release_target_digest(target, repository_root)
                    row["targetKind"] = target_kind
                    row["targetSha256"] = target_sha256
            rows.append(row)
        elif stat_module.S_ISDIR(info.st_mode):
            rows.append({"path": relative.as_posix(), "kind": "directory"})
            children = sorted(_scratch_children(path), key=lambda entry: entry.name)
            stack.extend((Path(entry.path), relative / entry.name) for entry in reversed(children))
        elif stat_module.S_ISREG(info.st_mode):
            files += 1
            total_bytes += int(info.st_size)
            if files > MAX_OWNED_TREE_FILES or total_bytes > MAX_OWNED_TREE_BYTES:
                raise OwnedTreeClassificationError("SCRATCH-INVENTORY-LIMIT", "release tree exceeds file or byte limit")
            rows.append({
                "path": relative.as_posix(), "kind": "file",
                "sha256": _read_regular_file_identity(path, info)[0],
            })
        else:
            raise OwnedTreeClassificationError("SCRATCH-INVENTORY-UNSAFE", "non-ordinary release entry")
        if len(rows) > MAX_OWNED_TREE_ENTRIES:
            raise OwnedTreeClassificationError("SCRATCH-INVENTORY-LIMIT", "release tree exceeds entry limit")
    return tuple(sorted(rows, key=lambda row: row["path"]))


def release_target_digest(target: Path, repository_root: Path) -> tuple[str, str]:
    """Bind a no-follow ordinary file or link-free directory target payload."""
    info = _path_lstat(Path(target))
    if stat_module.S_ISREG(info.st_mode):
        return "file", _read_regular_file_identity(Path(target), info)[0]
    if stat_module.S_ISDIR(info.st_mode):
        rows = snapshot_release_tree(target, repository_root, verify_link_targets=False)
        if any(row["kind"] == "symlink" for row in rows):
            raise OwnedTreeClassificationError("SCRATCH-INVENTORY-UNSAFE", "link target directory contains a chained link")
        return "directory", hashlib.sha256(
            json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
    raise OwnedTreeClassificationError("SCRATCH-INVENTORY-UNSAFE", "link target is not ordinary")


def _iter_candidate_files(scratch_root: Path, denylist: JunkDenylist) -> Iterator[Path]:
    """Walk `scratch_root`, read-only. Symlinks and reparse points (including
    NTFS junctions -- see `_is_link_or_reparse`) are never followed (a link
    is not lingering data to rescue, and following one risks leaving
    `.scratch/` scope) and are simply skipped. Directory pruning is two-tier
    (see `JunkDenylist`): an UNAMBIGUOUS cache-directory name is pruned at
    ANY depth (nothing hand-authored ever lives inside one); an ambiguous
    name (`build`/`dist`/`.cache`) is pruned ONLY when it is a DIRECT child
    of `scratch_root` -- a deeper match is walked normally. Yields regular
    files only. The only filesystem calls here are `os.scandir` and the
    `DirEntry` type-check helpers -- nothing here can write, move, or
    delete."""

    stack = [scratch_root]
    while stack:
        directory = stack.pop()
        is_scratch_root = directory == scratch_root
        try:
            with os.scandir(directory) as entries:
                ordered = sorted(entries, key=lambda entry: entry.name.casefold())
        except OSError:
            continue  # unreadable directory: skip it, never fail hard (read-only tool)
        subdirs: list[Path] = []
        for entry in ordered:
            try:
                if _is_link_or_reparse(entry):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if denylist.is_unambiguous_cache_directory(entry.name):
                        continue  # machine-cache directory: pruned at ANY depth
                    if is_scratch_root and denylist.is_junk_directory(entry.name):
                        continue  # ambiguous name: direct-child junk subtree only
                    subdirs.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    yield Path(entry.path)
            except OSError:
                continue
        stack.extend(subdirs)


def _find_git_root(start: Path) -> Path | None:
    """Walk up from `start` looking for a `.git` entry (a directory for an
    ordinary repository, or a file for a worktree/submodule gitlink). Returns
    None when `start` is not inside a git repository -- callers must treat
    that as "git unavailable for this scan" and fail open, never as an
    error. Read-only: only `Path.exists`."""

    try:
        current = start.resolve(strict=False)
    except OSError:
        return None
    if current.is_file():
        current = current.parent
    while True:
        if (current / ".git").exists():
            return current
        if current.parent == current:
            return None
        current = current.parent


def _hash_object_batch(git_root: Path, paths: list[Path]) -> dict[Path, str] | None:
    """Hash current raw bytes, without clean filters, writes or stale stat caching."""
    if not paths:
        return {}
    payload = "\n".join(json.dumps(str(path), ensure_ascii=False) for path in paths) + "\n"
    try:
        proc = subprocess.run(
            ["git", "-c", "core.longpaths=true", "--no-replace-objects", "--no-lazy-fetch", "-C", str(git_root),
             "hash-object", "--no-filters", "--stdin-paths"],
            input=payload, capture_output=True, text=True, encoding="utf-8",
            timeout=_GIT_TIMEOUT_SECONDS,
        )
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return None
    shas = proc.stdout.splitlines()
    if proc.returncode or len(shas) != len(paths) or any(
        re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", sha) is None for sha in shas
    ):
        return None
    return dict(zip(paths, shas))


def inspect_git_object_set(git_root: Path, shas: set[str]) -> set[str] | None:
    """Read-only: `git cat-file --batch-check` reports which of `shas` exist
    in the object database (loose or packed, from ANY commit/branch reachable
    in this repository's history -- not only the current working tree).
    Returns the SUBSET that is MISSING (content git cannot recover), or
    `None` on any failure so the caller can fail open."""

    if not shas:
        return set()
    stdin_payload = "\n".join(sorted(shas)) + "\n"
    try:
        proc = subprocess.run(
            ["git", "-c", "core.longpaths=true", "--no-replace-objects", "--no-lazy-fetch", "-C", str(git_root), "cat-file", "--batch-check"],
            input=stdin_payload,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    ordered = sorted(shas)
    lengths = {len(sha) for sha in ordered}
    if lengths not in ({40}, {64}) or any(
        re.fullmatch(r"[0-9a-f]+", sha, re.ASCII) is None for sha in ordered
    ):
        return None
    lines = proc.stdout.splitlines()
    if len(lines) != len(ordered):
        return None
    missing: set[str] = set()
    seen: set[str] = set()
    for line in lines:
        parts = line.split()
        if len(parts) not in (2, 3):
            return None
        oid = parts[0]
        if oid not in shas or oid in seen or len(oid) not in lengths:
            return None
        seen.add(oid)
        if len(parts) == 2:
            if parts[1] != "missing":
                return None
            missing.add(oid)
        elif parts[1] != "blob" or not parts[2].isdigit():
            return None
    if seen != shas:
        return None
    return missing


def _git_unique_paths(git_root: Path, paths: list[Path]) -> set[Path] | None:
    """Advisory subset of `paths` whose exact content is NOT present in
    `git_root`'s object database -- the PRIMARY valuable predicate (see the
    module docstring). Returns `None` (the fail-open signal) if any git call
    fails, so the caller falls back to the age gate rather than guessing."""

    shas = _hash_object_batch(git_root, paths)
    if shas is None:
        return None
    missing = inspect_git_object_set(git_root, set(shas.values()))
    if missing is None:
        return None
    return {path for path, sha in shas.items() if sha in missing}


def _git_storage_snapshot(objects: Path, deadline: float) -> dict[Path, tuple]:
    """Bounded no-link metadata census; object bytes remain owned by Git."""
    result = {}
    pending = [objects]
    while pending:
        path = pending.pop()
        if time.monotonic() >= deadline or len(result) >= MAX_OWNED_TREE_ENTRIES:
            raise OwnedTreeClassificationError("SCRATCH-INVENTORY-LIMIT", "Git storage census limit")
        info = _path_lstat(path)
        result[path] = _identity_parts(info)
        if stat_module.S_ISDIR(info.st_mode):
            with os.scandir(path) as entries:
                for entry in entries:
                    if len(result) + len(pending) >= MAX_OWNED_TREE_ENTRIES:
                        raise OwnedTreeClassificationError("SCRATCH-INVENTORY-LIMIT", "Git storage census limit")
                    pending.append(Path(entry.path))
        elif not stat_module.S_ISREG(info.st_mode):
            raise OwnedTreeClassificationError("SCRATCH-INVENTORY-UNSAFE", "nonregular Git storage")
    return result


def _durable_git_unique_paths(git_root: Path, paths: list[Path]) -> set[Path] | None:
    """Stricter cleanup proof; the cheap watchdog remains advisory only.

    Require current raw blobs reachable from retained branches/tags in an
    independent common object store. No HEAD-only, alternate or scratch-store
    credit. Unknown proof preserves the affected scratch entry, not a global gate.
    """
    if not paths:
        return set()
    if any(os.environ.get(name) for name in (
        "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE",
    )):
        return None
    shas = _hash_object_batch(git_root, paths)
    if shas is None:
        return None
    missing = inspect_git_object_set(git_root, set(shas.values()))
    if missing is None:
        return None
    if missing:
        return {path for path, oid in shas.items() if oid in missing}
    deadline = time.monotonic() + _GIT_TIMEOUT_SECONDS
    def query(*args):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        try:
            result = subprocess.run(
                ["git", "-c", "core.longpaths=true", "--no-replace-objects", "--no-lazy-fetch", "-C", str(git_root), *args],
                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                encoding="utf-8", timeout=remaining,
            )
        except (OSError, UnicodeError, subprocess.SubprocessError):
            return None
        if result.returncode or len(result.stdout.encode("utf-8")) > MAX_OWNED_TREE_BYTES:
            return None
        return result.stdout
    common_text = query("rev-parse", "--path-format=absolute", "--git-common-dir")
    if common_text is None or len(common_text.splitlines()) != 1:
        return None
    common = Path(common_text.strip())
    try:
        for part in (*reversed(common.parents), common):
            info = _path_lstat(part)
            if not stat_module.S_ISDIR(info.st_mode):
                return None
        common = common.resolve(strict=True)
        objects = common / "objects"
        if not stat_module.S_ISDIR(_path_lstat(objects).st_mode):
            return None
        if any(part.casefold() == SCRATCH_DIRNAME for part in common.parts):
            return set(paths)
        storage_before = _git_storage_snapshot(objects, deadline)
        alternates = objects / "info" / "alternates"
        if alternates.exists() or alternates.is_symlink():
            info = _path_lstat(alternates)
            if not stat_module.S_ISREG(info.st_mode) or info.st_size:
                return set(paths)
    except (OSError, OwnedTreeClassificationError):
        return None
    refs_args = ("for-each-ref", "--format=%(refname) %(objectname)", "refs/heads", "refs/tags")
    before = query(*refs_args)
    if before is None:
        return None
    if not before.strip():
        return set(paths)
    for line in before.splitlines():
        fields = line.rsplit(" ", 1)
        if (len(fields) != 2 or not fields[0].startswith(("refs/heads/", "refs/tags/"))
            or re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", fields[1]) is None):
            return None
    reachable = query("rev-list", "--objects", "--no-object-names", "--branches", "--tags")
    if reachable is None or query(*refs_args) != before:
        return None
    try:
        if _git_storage_snapshot(objects, deadline) != storage_before:
            return None
    except (OSError, OwnedTreeClassificationError):
        return None
    remaining = set(shas.values())
    for oid in reachable.splitlines():
        if re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", oid) is None:
            return None
        remaining.discard(oid)
    return {path for path, oid in shas.items() if oid in remaining}


def scan_valuables(
    scratch_root: Path,
    *,
    denylist: JunkDenylist = DEFAULT_JUNK_DENYLIST,
    now: datetime | None = None,
    fallback_age_days: float = VALUABLE_AGE_THRESHOLD_DAYS,
) -> list[dict[str, object]]:
    """Read-only scan of `scratch_root` for lingering valuable data.

    PRIMARY predicate: a file is a candidate only if its exact content is NOT
    already recoverable from this repository's git object database -- `git
    hash-object` computes its blob SHA and `git cat-file --batch-check`
    reports that SHA as MISSING from the store. Content that exists as a blob
    ANYWHERE in this repository's git history (any commit, any branch,
    whether or not this particular copy was ever tracked) is recoverable and
    is not a candidate. This is deliberately evidence-driven, not a tuning
    knob: on this repository's own `.scratch/`, an age-only gate flagged 8631
    files, and a random sample showed 58 of 59 resolvable ones were byte-
    identical to an existing git blob (recoverable). Non-junk and non-empty
    remain SECONDARY filters applied on top of uniqueness (a unique-but-junk
    capture artifact is still excluded).

    Age is NOT a gate here -- every git-unique, non-junk, non-empty file is
    returned, sorted NEWEST-modified first (`age_days` ascending, ties broken
    by path), so the caller can use age as a severity/sort signal.

    FAIL-OPEN, per the locked design: if `scratch_root` is not inside a git
    repository, git is not installed, or any git call fails, this falls back
    to the ORIGINAL age-gated behavior instead -- every non-junk, non-empty
    file strictly older than `fallback_age_days` (default 7) is a candidate,
    with no uniqueness check. This never crashes and never silently returns
    nothing or everything just because git happened to be unavailable.

    Returns each candidate as `{"path": <scratch-relative posix str>,
    "age_days": float, "size": int}`. If `scratch_root` does not exist (or is
    not a directory), returns `[]`.

    ZERO MUTATION, on every platform, under every code path, including the
    git-uniqueness path: `git hash-object` is called WITHOUT `-w` (computes
    only, never writes an object to the store) and `git cat-file
    --batch-check` never writes either. No filesystem write, move, delete,
    rename, mkdir, or file-open-for-write anywhere in this module.
    """

    current = _coerce_now(now)
    scratch_root = Path(scratch_root).resolve(strict=False)
    if not scratch_root.is_dir():
        return []

    candidates: list[tuple[Path, Path, os.stat_result]] = []
    for path in _iter_candidate_files(scratch_root, denylist):
        try:
            info = path.stat()
        except OSError:
            continue
        if info.st_size == 0:
            # DELIBERATE SPEC CHOICE (locked design): a 0-byte file is never
            # flagged, even if non-junk. This trades away some of the "bias
            # to over-warn" principle -- an empty placeholder a tool forgot
            # to fill in is silently skipped -- on the judgment that an
            # empty file carries no content an operator could lose.
            continue
        relative = path.relative_to(scratch_root)
        if denylist.is_junk_file(relative):
            continue
        candidates.append((path, relative, info))

    git_root = _find_git_root(scratch_root) if shutil.which("git") else None
    unique_paths: set[Path] | None = None
    if git_root is not None:
        unique_paths = _git_unique_paths(git_root, [c[0] for c in candidates])

    found: list[Valuable] = []
    if unique_paths is not None:
        # PRIMARY predicate available: gate on git-content-uniqueness, not age.
        for path, relative, info in candidates:
            if path not in unique_paths:
                continue
            age = _age_days(info.st_mtime, current)
            found.append(Valuable(relative_path=relative, age_days=age, size=info.st_size))
    else:
        # FAIL-OPEN fallback: no git repo / git missing / a git call failed.
        for path, relative, info in candidates:
            age = _age_days(info.st_mtime, current)
            if age <= fallback_age_days:
                continue
            found.append(Valuable(relative_path=relative, age_days=age, size=info.st_size))

    # Newest-modified first (severity ordering); path is only a tiebreak.
    found.sort(key=lambda v: (v.age_days, v.relative_path.as_posix().casefold()))
    return [v.as_dict() for v in found]


def print_report(valuables: Sequence[dict[str, object]]) -> None:
    """`valuables` arrives sorted newest-modified first (see `scan_valuables`'s
    docstring) -- that order is a stable, intentional part of the function's
    RETURN CONTRACT and is left untouched here. Presentation is a separate
    concern: the operator's actual risk is a file that has LINGERED, not the
    current session's own recent churn, so this prints LONGEST-LINGERING
    (oldest) FIRST -- a local reversal for display only."""

    if not valuables:
        print(f"scratch watchdog: no valuables found under {SCRATCH_DIRNAME}/")
        return
    print(
        f"scratch watchdog: {len(valuables)} valuable-looking file(s) under "
        f"{SCRATCH_DIRNAME}/ -- rescue before overwrite (this tool never deletes, "
        f"moves, or touches them), longest-lingering first:"
    )
    for item in reversed(valuables):
        print(f"  {item['path']}  (age={item['age_days']}d, size={item['size']}B)")


def _parse_cli_now(value: str) -> datetime:
    """Parse `--now`'s ISO-8601 argument into a datetime `_coerce_now` can
    normalize to aware UTC. This is the CLI's clock-injection SEAM: `main`
    has no other path to a caller-supplied clock, so every age-dependent
    CLI test was previously unable to run deterministically (see
    `work-items/bugs/2026-07-26-cleanup-cli-path-has-no-now-seam-so-age-tests-are-time-bombs.md`).
    Malformed input raises `ArgumentTypeError` so argparse reports a clean
    usage error instead of a raw traceback."""

    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"--now must be an ISO-8601 datetime (e.g. 2026-07-17T12:00:00+00:00): {exc}"
        ) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            f"Read-only watchdog for {SCRATCH_DIRNAME}/: lists non-empty, non-junk files "
            "whose content is not already recoverable from this repository's git object "
            "database (advisory only; age-gated fallback when git is unavailable). NEVER deletes, moves, "
            "or quarantines anything -- for debugging/manual inspection only. The automatic "
            "mechanism the operator asked for is the SessionStart hook, not this CLI."
        )
    )
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Repository root (default: cwd)")
    parser.add_argument(
        "--fallback-age-days",
        type=float,
        default=VALUABLE_AGE_THRESHOLD_DAYS,
        help=(
            "Age threshold in days used ONLY when git is unavailable for this scan "
            f"(default: {VALUABLE_AGE_THRESHOLD_DAYS}); has no effect when the primary "
            "git-uniqueness predicate runs"
        ),
    )
    parser.add_argument("--json", action="store_true", help="Emit the result as JSON instead of a report")
    parser.add_argument(
        "--now",
        type=_parse_cli_now,
        default=None,
        help=(
            "Override the clock used for age calculations (ISO-8601, e.g. "
            "2026-07-17T12:00:00+00:00). Test/debugging seam only -- omit this to use the "
            "real wall clock, which is the production behaviour."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = args.root.resolve()
    valuables = scan_valuables(
        root / SCRATCH_DIRNAME, fallback_age_days=args.fallback_age_days, now=args.now
    )
    if args.json:
        print(json.dumps({"valuables": valuables}, ensure_ascii=False))
    else:
        print_report(valuables)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

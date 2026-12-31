"""Fail locally when another installer owns a physical receipt slot.

The installation caller admits the receipt, its projected parent and the scope.
This helper coordinates cooperative local processes, not remote sync replicas.
No preview or unrelated non-installation path needs a lease.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import errno
import hashlib
import os
from pathlib import Path
import stat
import tempfile

_MARK = b"ORCHE RECEIPT WRITER LEASE v1\n"
_PREFIX = ".orche-receipt-writer-"
_CANONICAL = ".orchestrarium-nonlead-skills-receipt.v1.json"
_SLOTS = frozenset((".orche-install.v1.json", _CANONICAL))
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
_OPEN = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)


class LeaseError(RuntimeError):
    """Typed pre-write refusal (content and absolute paths stay private)."""


def _identity(info, *, directory: bool = False) -> tuple[int, int]:
    if (not (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & _REPARSE or not info.st_ino
            or (not directory and info.st_nlink != 1)):
        raise LeaseError("E_INSTALL_RECEIPT_WRITER_IDENTITY")
    return info.st_dev, info.st_ino


@dataclass(frozen=True)
class _Domain:
    receipt: Path
    resolved_parent: Path
    identity: tuple[int, int]
    slot: str
    bootstrap: bool
    native_identity: tuple[int, int] | None
    native_only: bool = False

    @property
    def key(self):
        return (*self.identity, self.slot)

    @property
    def lock(self):
        return _marker_path(self.resolved_parent, self.slot)

    def payload(self):
        if not self.bootstrap:
            return _MARK  # exact established protocol, including its byte-lock offset
        # This is a recognizable relative slot, not a persistence record for
        # an inode or a machine. A restored copy takes its own local OS lock.
        return _MARK + b"bootstrap:" + hashlib.sha256(
            self.slot.encode("utf-8", "surrogatepass")).hexdigest().encode() + b"\n"

    def assert_parent(self):
        current = bind_receipt(self.receipt, fresh_allowed=True, native_only=self.native_only)
        if (current.key != self.key or current.resolved_parent != self.resolved_parent
                or self.native_identity is not None and current.native_identity != self.native_identity):
            raise LeaseError("E_INSTALL_RECEIPT_WRITER_IDENTITY")
        return current.native_identity


def _marker_path(anchor: Path, slot: str) -> Path:
    return anchor / (_PREFIX + hashlib.sha256(slot.encode("utf-8", "surrogatepass")).hexdigest() + ".lock")


def bind_receipt(path: Path, *, fresh_allowed: bool = False, native_only: bool = False) -> _Domain:
    """Bind one physical slot before, during and after its directories appear.

    Use the native established anchor if it exists, otherwise its nearest
    existing ancestor. The first owner publishes its recognizable marker
    before materializing directories. Future owners discover the same marker
    even after a nearer ancestor exists. No discovery step modifies the tree.
    """
    if not path.is_absolute() or path.name not in _SLOTS:
        raise LeaseError("E_INSTALL_RECEIPT_WRITER_IDENTITY")
    try:
        effective = path.parent.resolve(strict=False)
        # A canonical skills directory can be retired; never lock inside it.
        normal = effective.parent if path.name == _CANONICAL else effective
        nearest = found = None
        # Inspect only the exact possible marker for this physical slot at
        # each ancestor, never directory contents or other slots' markers.
        for anchor in (normal, *normal.parents):
            tail = effective.relative_to(anchor).parts
            slot = "/".join((*map(os.path.normcase, tail), path.name))
            if nearest is None:
                try:
                    ident = _identity(anchor.lstat(), directory=True)
                except FileNotFoundError:
                    if not fresh_allowed or native_only:
                        raise
                    continue
                nearest = (anchor, ident, slot)
                if native_only:
                    return _Domain(path, anchor, ident, slot, False, ident, True)
            if anchor == normal:
                # Published old installers always use this native spelling.
                # Bind it alongside an inherited marker, never instead of one.
                continue
            try:
                _marker_path(anchor, slot).lstat()
            except FileNotFoundError:
                continue
            if found is not None:
                raise LeaseError("E_INSTALL_RECEIPT_WRITER_IDENTITY")
            found = (anchor, _identity(anchor.lstat(), directory=True), slot)
        if found is None and nearest is None:
            raise LeaseError("E_INSTALL_RECEIPT_WRITER_IDENTITY")
        chosen, ident, slot = found or nearest
        native = nearest[1] if nearest is not None and nearest[0] == normal else None
        return _Domain(path, chosen, ident, slot, chosen != normal, native)
    except (FileNotFoundError, LeaseError):
        raise
    except (OSError, RuntimeError) as cause:
        raise LeaseError("E_INSTALL_RECEIPT_WRITER_IDENTITY") from cause


def _initialize(domain: _Domain) -> None:
    """Publish the recognizable marker once, never truncate or replace a peer."""
    domain.assert_parent()
    target = domain.lock
    try:
        target.lstat()
    except FileNotFoundError:
        pass
    else:
        return
    fd, raw = tempfile.mkstemp(prefix=".orche-receipt-writer-init-", dir=domain.resolved_parent)
    tmp = Path(raw)
    # Only our private staged marker can be removed. Allow two links while
    # settling initialization, since the same inode may also anchor the lease.
    proof = os.fstat(fd)
    try:
        with os.fdopen(fd, "wb") as marker:
            marker.write(domain.payload())
            marker.flush()
            os.fsync(marker.fileno())
        domain.assert_parent()
        try:
            os.link(tmp, target, follow_symlinks=False)
        except FileExistsError:
            pass
    finally:
        current = tmp.lstat()
        if ((proof.st_dev, proof.st_ino) != (current.st_dev, current.st_ino)
                or not stat.S_ISREG(current.st_mode)
                or getattr(current, "st_file_attributes", 0) & _REPARSE):
            raise LeaseError("E_INSTALL_RECEIPT_WRITER_IDENTITY")
        tmp.unlink()


def _assert_marker(domain: _Domain, fd: int) -> None:
    domain.assert_parent()
    if _identity(domain.lock.lstat()) != _identity(os.fstat(fd)):
        raise LeaseError("E_INSTALL_RECEIPT_WRITER_IDENTITY")


def _take_lock(fd: int, payload_length: int) -> None:
    try:
        if os.name == "nt":
            import msvcrt
            # Reserve one byte outside the marker so a peer can inspect it
            # without reading through the owned byte range.
            os.lseek(fd, payload_length, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as cause:
        kind = ("E_INSTALL_RECEIPT_WRITER_HELD" if cause.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK)
                else "E_INSTALL_RECEIPT_WRITER_UNAVAILABLE")
        raise LeaseError(kind) from cause


@contextmanager
def _ordinary_marker(path):
    fd = os.open(path, _OPEN)
    try:
        yield fd, lambda _fd: None
    finally:
        os.close(fd)


@contextmanager
def receipt_writers(domains, *, open_marker=None):
    """Hold each distinct physical receipt slot in stable order until close.

    The provided check revalidates every original parent spelling and each lock
    handle. The owner calls it before mutation while its other custody evidence
    is current. Marker files remain after release; never unlink them to unlock.
    """
    domains = tuple(domains)
    if not domains:
        raise LeaseError("E_INSTALL_RECEIPT_WRITER_IDENTITY")
    if open_marker is None:
        if os.name == "nt":
            raise LeaseError("E_INSTALL_RECEIPT_WRITER_UNAVAILABLE")
        open_marker = _ordinary_marker
    with ExitStack() as held:
        locked = {}
        native_parents = {}

        def acquire(domain):
            _initialize(domain)
            _identity(domain.lock.lstat())
            fd, verify_opened = held.enter_context(open_marker(domain.lock))
            _assert_marker(domain, fd)
            verify_opened(fd)
            expected = domain.payload()
            if os.fstat(fd).st_size != len(expected) or os.read(fd, len(expected)) != expected:
                raise LeaseError("E_INSTALL_RECEIPT_WRITER_IDENTITY")
            _take_lock(fd, len(expected))
            locked[domain.key] = domain, fd, verify_opened

        def order(domain):
            # A pre-existing peer must be checked before creating a marker
            # for an independent new receipt of the contender.
            try:
                domain.lock.lstat()
            except FileNotFoundError:
                return (1, domain.key)
            return (0, domain.key)

        def check():
            try:
                while True:
                    required = {}
                    for domain in domains:
                        native = domain.assert_parent()
                        if domain in native_parents and native != native_parents[domain]:
                            raise LeaseError("E_INSTALL_RECEIPT_WRITER_IDENTITY")
                        required[domain.key] = domain
                        if native is not None:
                            native_parents[domain] = native
                            if domain.bootstrap:
                                normal = bind_receipt(domain.receipt, native_only=True)
                                required[normal.key] = normal
                    pending = [d for key, d in required.items() if key not in locked]
                    if not pending:
                        break
                    for domain in sorted(pending, key=order):
                        acquire(domain)
                for domain, fd, verify_opened in locked.values():
                    _assert_marker(domain, fd)
                    verify_opened(fd)
            except FileNotFoundError as cause:
                raise LeaseError("E_INSTALL_RECEIPT_WRITER_IDENTITY") from cause
            except OSError as cause:
                raise LeaseError("E_INSTALL_RECEIPT_WRITER_UNAVAILABLE") from cause

        check()
        yield check

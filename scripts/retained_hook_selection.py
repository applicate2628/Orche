"""Local installation selection for shared Windows Codex hooks; never provider trust."""
from __future__ import annotations

from functools import cache
import importlib.util
import json
import os
from pathlib import Path
import uuid


@cache
def _sibling(relative: str):
    # These paths are fixed members of THIS installation, never record inputs.
    path = Path(__file__).resolve().parent / relative
    spec = importlib.util.spec_from_file_location("orche_selected_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(path.read_bytes(), str(path), "exec", dont_inherit=True), module.__dict__)
    return module


def local_home() -> Path:
    return _sibling("distribution/launch.py")._windows_known_folder("user")


def _base(home: Path) -> Path:
    return home / "Orche" / "codex-hook-selection"


# Fixed identifier for the current-only, bounded private-record primitive.
_SLOT = "b45e35cc79de43e5a6e8e659f5f5d977"


def _wire(target, package, pin, candidate):
    target, package = Path(target), Path(package)
    if any(not p.is_absolute() or ".." in p.parts for p in (target, package)):
        raise ValueError("absolute installer-selected paths are required")
    verifier = _sibling("distribution/build.py")
    for value in (pin, candidate):
        verifier._require_payload_pin(value)
    return (json.dumps(dict(schema="orche.local-codex-runtime.v1", target=str(target),
                            package=str(package), sealSha256=pin, candidateId=candidate),
                       sort_keys=True, separators=(",", ":")) + "\n").encode()


def _decode(raw):
    value = json.loads(raw)
    if not isinstance(value, dict) or set(value) != {"schema","target","package","sealSha256","candidateId"}:
        raise ValueError("invalid local Codex installation selection")
    args = (value["target"], value["package"], value["sealSha256"], value["candidateId"])
    if not all(type(v) is str for v in args) or _wire(*args) != raw:
        raise ValueError("invalid local Codex installation selection")
    return args


def qualified(target, package, pin, candidate, *, seal=None):
    """Verify the complete settled package using current owners; all selected files are data."""
    packet = _wire(target, package, pin, candidate)
    package = Path(package)
    verifier = _sibling("distribution/build.py")
    if seal is not None and not Path(seal).is_absolute():
        raise ValueError("independent payload seal path must be absolute")
    verified = (verifier.verify_payload_seal_file(package, Path(seal), pin) if seal is not None
                else verifier._verified_payload_bytes(package, pin))
    verifier._require_sealed_candidate(verified, candidate)
    launcher = _sibling("distribution/launch.py")
    python, entry = launcher.resolve_launch(package, package / "python/python.exe")
    lead = entry.parent / "src.codex/skills/lead"
    catalog = launcher._member(package, "app/scripts/universal_hooks_manifest.py")
    flags, specs = _sibling("universal_hooks_manifest.py").retained_hook_contract(catalog, "codex", lead)
    return packet, python, lead, specs, flags


def _read(home):
    owner = _sibling("private_object_namespace.py")
    directory = _base(home) / "current"
    owner.validate_no_reparse_components(directory)
    if not os.path.lexists(directory):
        return None
    raw = owner._receipt_read_bytes(directory, _SLOT)
    if raw is None:
        with owner.publication_private_namespace(directory, existing_only=True):
            if any(directory.iterdir()):
                raise ValueError("local Codex installation selection is not owner-held")
        return None
    _decode(raw)
    return raw


def selected(home, target, *, same_path):
    raw = _read(home)
    if raw is None:
        return None
    logical, package, pin, candidate = _decode(raw)
    if not same_path(Path(logical), target):
        return None  # Another profile or a project does not inherit this selection.
    # Qualify the exact stored receipt, even when the caller's path spelling differs.
    return qualified(logical, package, pin, candidate)


def _discard_staged(owner, stage, filename, packet):
    # Never remove an unknown, replaced or partially written object.
    with owner.publication_private_namespace(stage, existing_only=True):
        if owner._receipt_read_bytes(stage, _SLOT) != packet:
            raise OSError("unverified local Codex staging retained")
        (stage / filename).unlink()
        identity = stage.lstat()
    if not os.path.samestat(identity, stage.lstat()):
        raise OSError("local Codex staging identity changed")
    stage.rmdir()


def store(home, packet, recheck, *, same_path):
    """One native owner-held active selection; publish only after independent verification."""
    owner = _sibling("private_object_namespace.py")
    base, active = _base(home), _base(home) / "current"
    with owner.publication_private_namespace(base):
        parent = owner.WindowsPrivateObjectOwnerV1._open_verified_handle(base, directory=True, share_delete=False)
        try:
            if not owner._verified_current_windows_owner(parent):
                raise ValueError("local Codex selector is not owned by this account")
            # Exclusive auto-disposed lease: an interrupted writer never authorizes a new release.
            with owner._receipt_windows_file(parent, ".writing"):
                before = _read(home)
                previous = _decode(before) if before is not None else None
                current = _decode(packet)
                if previous is not None and not same_path(Path(previous[0]), Path(current[0])):
                    raise ValueError("local Codex selection belongs to another logical target")
                recheck()
                if (previous is not None and previous[2:] == current[2:]
                        and same_path(Path(previous[1]), Path(current[1]))):
                    return
                stage = base / ("preparing-" + uuid.uuid4().hex)
                filename = _SLOT + ".json"
                with owner.publication_private_namespace(active):
                    if not owner._write_private_publication_receipt(stage, _SLOT, packet):
                        raise ValueError("local Codex selection could not be staged")
                    try:
                        if owner._receipt_read_bytes(stage, _SLOT) != packet or _read(home) != before:
                            raise ValueError("local Codex selection changed before activation")
                        recheck()
                        # Same-volume publication preserves the protected staged file. A fresh
                        # Windows rename cannot clobber a raced-in occupant.
                        if before is None:
                            (stage / filename).rename(active / filename)
                        else:
                            os.replace(stage / filename, active / filename)
                    except BaseException as failure:
                        try:
                            _discard_staged(owner, stage, filename, packet)
                        except (OSError, RuntimeError, ValueError):
                            failure.add_note("unverified local Codex staging retained")
                        raise
                    stage.rmdir()
                    if _read(home) != packet:
                        raise ValueError("local Codex selection readback failed")
        finally:
            owner._close_windows_handle(parent, "CloseHandle(local Codex selector)")

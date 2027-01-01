"""Synthetic data-only receiver staging; no candidate code or live install."""
import hashlib
from pathlib import Path

import pytest

from scripts.distribution import build


def candidate(store, *, foreign=False):
    inputs = b'{"fixture":"candidate"}\n'
    identity = hashlib.sha256(inputs).hexdigest()
    root = store / identity
    prepared = root / "prepared"
    bundle = prepared / "bundle"
    (bundle / "app" / "empty").mkdir(parents=True)
    (bundle / "app" / "install.py").write_bytes(b'raise RuntimeError("must never run")\n')
    (bundle / "launch.py").write_bytes(b'raise RuntimeError("must never run")\n')
    (bundle / "bundle.json").write_bytes(b'{}\n')
    (bundle / build.CANDIDATE_INPUTS).write_bytes(b"foreign record" if foreign else inputs)
    seal = build.payload_seal(bundle)
    detached = prepared / "payload-seal.json"
    detached.write_bytes(seal)
    return root, identity, hashlib.sha256(seal).hexdigest(), seal


@pytest.mark.parametrize(("manifest", "component"), [
    (b'{"schemaVersion":3}\n', "native/resident-host"),
    (b'[]\n', "native/resident-host"),
    (b'{}\n', "native/resident-host"),
    pytest.param(b'{}\n', "Native/Resident-Host", id="windows-case"),
])
def test_reserved_resident_component_requires_selection_before_stage(tmp_path, manifest, component):
    root, identity, _, _ = candidate(tmp_path)
    bundle = root / "prepared/bundle"
    (bundle / "bundle.json").write_bytes(manifest)
    resident = bundle / component
    resident.mkdir(parents=True)
    (resident / "RESIDENT-HOST-NOTICES.txt").write_bytes(b"Inert test fixture\n")
    seal = build.payload_seal(bundle)
    (root / "prepared/payload-seal.json").write_bytes(seal)
    with pytest.raises(ValueError, match="Resident host"):
        build.stage_received_candidate_data(tmp_path, identity, hashlib.sha256(seal).hexdigest(),
                                            attempt_id="control")
    assert [path.name for path in root.iterdir()] == ["prepared"]


def test_stage_received_copy_is_inert_and_exact(tmp_path):
    root, identity, pin, seal = candidate(tmp_path)
    source = root / "prepared" / "bundle"
    old = root / "older-release"
    old.mkdir()
    (old / "existing").write_bytes(b"do not touch")
    staged = build.stage_received_candidate_data(tmp_path, identity, pin, attempt_id="first")
    assert staged.parent.parent == root
    assert staged.name == "bundle"
    assert build.payload_seal(staged) == seal == build.payload_seal(source)
    assert staged != source and (old / "existing").read_bytes() == b"do not touch"
    # The existing independent verifier can recover the exact data-only result.
    assert build.verify_payload_seal_file(staged, root / "prepared/payload-seal.json", pin) == seal
    with pytest.raises(FileExistsError):
        build.stage_received_candidate_data(tmp_path, identity, pin, attempt_id="first")
    # A recovered receiver attempt depends on its exact staged bytes and the
    # independently pinned seal, not the mutable origin bundle remaining.
    source.rename(source.with_name("received-origin-retired"))
    assert build.stage_received_candidate_data(tmp_path, identity, pin, attempt_id="first", resume=True) == staged
    assert len(list(root.glob("receive-attempt-*"))) == 1


@pytest.mark.parametrize("fault", ["seal", "candidate", "changed"])
def test_unqualified_data_never_creates_attempt(tmp_path, fault):
    root, identity, pin, _ = candidate(tmp_path, foreign=fault == "candidate")
    if fault == "seal":
        pin = "0" * 64
    elif fault == "changed":
        (root / "prepared/bundle/app/install.py").write_bytes(b"changed")
    with pytest.raises(ValueError):
        build.stage_received_candidate_data(tmp_path, identity, pin, attempt_id="first")
    assert [p.name for p in root.iterdir()] == ["prepared"]


def test_failed_copy_is_not_received_and_retry_preserves_attempt(tmp_path, monkeypatch):
    root, identity, pin, seal = candidate(tmp_path)
    original = build._copy_leaf
    def interrupted(source, destination):
        original(source, destination)
        raise RuntimeError("synthetic copy interruption")
    monkeypatch.setattr(build, "_copy_leaf", interrupted)
    with pytest.raises(RuntimeError, match="synthetic copy interruption"):
        build.stage_received_candidate_data(tmp_path, identity, pin, attempt_id="first")
    attempts = list(root.glob("receive-attempt-*"))
    assert len(attempts) == 1
    partial = attempts[0]
    before = {p.relative_to(partial): p.read_bytes() for p in partial.rglob("*") if p.is_file()}
    assert before
    monkeypatch.setattr(build, "_copy_leaf", original)
    with pytest.raises((ValueError, OSError)):
        build.stage_received_candidate_data(tmp_path, identity, pin, attempt_id="first", resume=True)
    verified = build.stage_received_candidate_data(tmp_path, identity, pin, attempt_id="next")
    assert verified.parent != partial
    assert build.payload_seal(verified) == seal
    assert {p.relative_to(partial): p.read_bytes() for p in partial.rglob("*") if p.is_file()} == before


def test_corrupt_copy_never_receives_success(tmp_path, monkeypatch):
    root, identity, pin, _ = candidate(tmp_path)
    original = build._copy_leaf
    def corrupt(source, destination):
        result = original(source, destination)
        if Path(destination).name == "install.py":
            Path(destination).write_bytes(b"synthetic copy mismatch")
        return result
    monkeypatch.setattr(build, "_copy_leaf", corrupt)
    with pytest.raises(ValueError, match="payload differs"):
        build.stage_received_candidate_data(tmp_path, identity, pin, attempt_id="first")
    assert len(list(root.glob("receive-attempt-*"))) == 1
    assert (root / "prepared/bundle/app/install.py").read_bytes() == b'raise RuntimeError("must never run")\n'


def test_foreign_or_unsafe_attempt_name_is_never_adopted(tmp_path):
    root, identity, pin, _ = candidate(tmp_path)
    occupied = root / "receive-attempt-first"
    occupied.mkdir()
    marker = occupied / "foreign"
    marker.write_bytes(b"preserve")
    with pytest.raises(FileExistsError):
        build.stage_received_candidate_data(tmp_path, identity, pin, attempt_id="first")
    with pytest.raises(ValueError):
        build.stage_received_candidate_data(tmp_path, identity, pin, attempt_id="first", resume=True)
    with pytest.raises(ValueError):
        build.stage_received_candidate_data(tmp_path, identity, pin, attempt_id="../outside")
    assert marker.read_bytes() == b"preserve"


def test_lost_copy_result_recovers_exact_completed_data_without_recopy(tmp_path, monkeypatch):
    root, identity, pin, seal = candidate(tmp_path)
    original = build.shutil.copytree
    def lost_result(source, destination, *args, **kwargs):
        # Restrict the injected failure to the top-level receiving copy;
        # copytree also recursively calls its own public entry point.
        result = original(source, destination, *args, **kwargs)
        if Path(destination).parent.name == "receive-attempt-first":
            raise OSError("synthetic lost copy result")
        return result
    monkeypatch.setattr(build.shutil, "copytree", lost_result)
    with pytest.raises(OSError, match="synthetic lost copy result"):
        build.stage_received_candidate_data(tmp_path, identity, pin, attempt_id="first")
    staged = root / "receive-attempt-first/bundle"
    assert build.payload_seal(staged) == seal
    def forbid_copy(*args, **kwargs):
        pytest.fail("exact receipt recovery must not copy")
    monkeypatch.setattr(build.shutil, "copytree", forbid_copy)
    assert build.stage_received_candidate_data(tmp_path, identity, pin, attempt_id="first", resume=True) == staged

"""Trusted-owner data retention on synthetic Windows paths, no elevation."""
import hashlib
import os
from pathlib import Path
import shutil

import pytest

from scripts.distribution import build
from synthetic_bundle_support import build_synthetic_bundle
from test_bundled_launcher import synthetic_application


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows no-replace directory rename")


def fixture(tmp_path, *, malformed=False, stage=True):
    store = tmp_path / "receiver-store"
    release_root = tmp_path / "Orche/releases"
    release_root.mkdir(parents=True)
    older = release_root / "older-release"
    older.mkdir()
    (older / "keep").write_bytes(b"old release remains")
    source = synthetic_application(build, tmp_path)
    sentinel = b'raise RuntimeError("candidate code must not execute")\n'
    for leaf in ("install.py", "scripts/distribution/build.py", "scripts/distribution/launch.py"):
        (source / leaf).write_bytes(sentinel)
    runtime = tmp_path / "runtime"
    target = build._launcher_module().current_target()
    exe = runtime / build.TARGETS[target]
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"synthetic interpreter never executed")
    # Build the original package with the actual trusted stock builder.
    original = build_synthetic_bundle(build, source, runtime, tmp_path / "original",
                                      target=target, release="development")
    manifest = __import__("json").loads((original / "bundle.json").read_bytes())
    inputs = dict(schema="orche-candidate-inputs.v2", sourceCommit="1" * 40,
                  builder=dict(filesSha256={"fixture": "2" * 64}, python="fixture", git="fixture"),
                  target=target, release="development",
                  runtimeEvidenceSha256=manifest["runtimeEvidenceSha256"], nativePins={})
    if malformed:
        inputs["target"] = "wrong-target"
    raw = build._candidate_json(inputs)
    identity = hashlib.sha256(raw).hexdigest()
    (original / build.CANDIDATE_INPUTS).write_bytes(raw)
    root = store / identity
    prepared = root / "prepared"
    prepared.mkdir(parents=True)
    original.rename(prepared / "bundle")
    seal = build.payload_seal(prepared / "bundle")
    (prepared / "payload-seal.json").write_bytes(seal)
    pin = hashlib.sha256(seal).hexdigest()
    staged = root / "receive-attempt-test/bundle"
    if stage:
        assert build.stage_received_candidate_data(store, identity, pin, attempt_id="test") == staged
    return store, release_root, identity, pin, seal, staged


@pytest.mark.parametrize("descriptive_context", ["ordinary", "elevated"])
def test_trusted_builder_retains_original_stock_representation(tmp_path, descriptive_context):
    # Both labels exercise identical source behavior without requesting a token.
    store, releases, identity, pin, seal, staged = fixture(tmp_path / descriptive_context)
    result = build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test")
    assert result == releases / identity
    assert build.payload_seal(result) == seal == build.payload_seal(staged)
    assert (releases / "older-release/keep").read_bytes() == b"old release remains"
    assert sorted(p.name for p in releases.iterdir()) == sorted([identity, "older-release"])


def test_occupied_or_unqualified_candidate_preserves_destination(tmp_path):
    store, releases, identity, pin, seal, staged = fixture(tmp_path)
    arbitrary = tmp_path / "arbitrary"
    arbitrary.mkdir()
    with pytest.raises(ValueError, match="Orche releases root"):
        build.retain_staged_candidate_data(store, arbitrary, identity, pin, attempt_id="test")
    assert not list(arbitrary.iterdir())
    foreign = releases / identity
    foreign.mkdir()
    marker = foreign / "foreign"
    marker.write_bytes(b"do not overwrite")
    with pytest.raises(FileExistsError):
        build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test")
    with pytest.raises((ValueError, OSError)):
        build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test", resume=True)
    assert marker.read_bytes() == b"do not overwrite"
    foreign.rename(releases / "preserved-foreign")
    (staged / "app/install.py").write_bytes(b"changed after staging")
    with pytest.raises(ValueError):
        build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test")
    assert not (releases / identity).exists()


def test_sealed_but_mismatched_candidate_profile_cannot_promote(tmp_path):
    store, releases, identity, pin, _, staged = fixture(tmp_path, malformed=True)
    with pytest.raises(ValueError):
        build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test")
    assert [p.name for p in releases.iterdir()] == ["older-release"]


def test_changed_stock_assembly_is_not_promoted(tmp_path, monkeypatch):
    store, releases, identity, pin, _, staged = fixture(tmp_path)
    original = build.build
    def corrupt(*args, **kwargs):
        result = original(*args, **kwargs)
        (result / "app/install.py").write_bytes(b"unexpected trusted builder transformation")
        return result
    monkeypatch.setattr(build, "build", corrupt)
    with pytest.raises(ValueError, match="payload differs"):
        build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test")
    assert not (releases / identity).exists()
    attempts = [p for p in releases.iterdir() if p.name != "older-release"]
    assert len(attempts) == 1
    assert (attempts[0] / "app/install.py").read_bytes() == b"unexpected trusted builder transformation"


def test_same_parent_rename_collision_refuses_replacement(tmp_path, monkeypatch):
    store, releases, identity, pin, _, staged = fixture(tmp_path)
    original = build.os.rename
    def collision(source, destination):
        target = Path(destination)
        assert Path(source).parent == releases
        target.mkdir()
        (target / "foreign").write_bytes(b"concurrent release")
        return original(source, destination)
    monkeypatch.setattr(build.os, "rename", collision)
    with pytest.raises(OSError):
        build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test")
    assert (releases / identity / "foreign").read_bytes() == b"concurrent release"
    with pytest.raises((ValueError, OSError)):
        build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test", resume=True)
    assert len(list(releases.iterdir())) == 3


def test_lost_promotion_reply_recovers_only_its_exact_final_copy(tmp_path, monkeypatch):
    store, releases, identity, pin, seal, staged = fixture(tmp_path)
    original = build.os.rename
    def lost_reply(source, destination):
        original(source, destination)
        raise OSError("synthetic lost promotion reply")
    monkeypatch.setattr(build.os, "rename", lost_reply)
    with pytest.raises(OSError, match="synthetic lost promotion reply"):
        build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test")
    dest = releases / identity
    assert build.payload_seal(dest) == seal
    def no_assembly(*args, **kwargs):
        pytest.fail("read-only recovery must not assemble")
    monkeypatch.setattr(build, "build", no_assembly)
    assert build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test", resume=True) == dest
    (dest / "app/install.py").write_bytes(b"changed after promotion")
    with pytest.raises(ValueError):
        build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test", resume=True)
    assert (dest / "app/install.py").read_bytes() == b"changed after promotion"
    # Equal bytes in a different physical release cannot recover this attempt.
    (dest / "app/install.py").write_bytes((staged / "app/install.py").read_bytes())
    original(dest, releases / "prior-physical-copy")
    shutil.copytree(staged, dest)
    assert build.payload_seal(dest) == seal
    with pytest.raises(ValueError, match="retained owner differs"):
        build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test", resume=True)
    assert build.payload_seal(releases / "prior-physical-copy") == seal


@pytest.mark.parametrize("unavailable_at", ["release-root", "prepared-generation"])
def test_unavailable_native_generation_cannot_create_or_publish_release(tmp_path, monkeypatch, unavailable_at):
    store, releases, identity, pin, _, staged = fixture(tmp_path)
    launcher = build._launcher_module()
    original = launcher._retained_directory_generation
    calls = 0
    def unavailable(namespace, handle):
        nonlocal calls
        calls += 1
        generation = original(namespace, handle)
        selected = 1 if unavailable_at == "release-root" else 2
        return (generation[0], 0, generation[2]) if calls == selected else generation
    monkeypatch.setattr(build, "_launcher_module", lambda: launcher)
    monkeypatch.setattr(launcher, "_retained_directory_generation", unavailable)
    with pytest.raises(ValueError, match="generation"):
        build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test")
    assert not (releases / identity).exists()
    assert not list((store / identity).glob("*-promotion.json"))
    if unavailable_at == "release-root":
        assert [leaf.name for leaf in releases.iterdir()] == ["older-release"]


def test_equal_bytes_and_index_do_not_recover_changed_creation_generation(tmp_path, monkeypatch):
    store, releases, identity, pin, seal, staged = fixture(tmp_path)
    destination = build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test")
    launcher = build._launcher_module()
    original = launcher._retained_directory_generation
    calls = 0
    def changed(namespace, handle):
        nonlocal calls
        calls += 1
        generation = original(namespace, handle)
        return (generation[0], generation[1], generation[2] + 1) if calls == 3 else generation
    monkeypatch.setattr(build, "_launcher_module", lambda: launcher)
    monkeypatch.setattr(launcher, "_retained_directory_generation", changed)
    with pytest.raises(ValueError, match="retained owner differs"):
        build.retain_staged_candidate_data(store, releases, identity, pin, attempt_id="test", resume=True)
    assert build.payload_seal(destination) == seal

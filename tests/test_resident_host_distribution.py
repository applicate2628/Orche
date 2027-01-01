"""Inert fixture records; no actual native build, subprocess host or installed release."""
import hashlib
import json
import os
import shutil

import pytest

from test_bundle_publication_matcher import combined, payload


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def resident(payload, combined, tmp_path):
    from test_distribution_presdk_layout import SdkDistributionTests

    crate = combined.source / "native/resident-host"
    (crate / "src").mkdir(parents=True)
    for name in ("Cargo.toml", "Cargo.lock", "src/main.rs"):
        (crate / name).write_bytes(("fixture-" + name).encode())
    native, lock = payload.builder.native_journal_inputs(crate, required=("main.rs",))
    assets = tmp_path / "resident-fixture"
    assets.mkdir()
    # Header-only inert bytes from the established PE fixture; not a real build.
    (assets / "orche-resident-host.exe").write_bytes(payload.candidate.read_bytes())
    (assets / "RESIDENT-HOST-NOTICES.txt").write_bytes(payload.notice.read_bytes())
    rec = dict(schemaVersion=1, target="windows-x64", profile="release", feature="resident-host-lifecycle",
               nativeSourceSha256=native, cargoLockSha256=lock, executableSha256=payload.digest,
               noticesSha256=payload.notice_digest)
    raw = payload.builder._candidate_json(rec)
    (assets / "resident-host-build.json").write_bytes(raw)
    supplier = SdkDistributionTests()
    supplier.builder = payload.builder
    supplier._supplier_sources(combined.source)
    env = supplier._supplier_environment(tmp_path)
    commit = supplier._supplier_commit(combined.source, env, initialize=True)
    return commit, assets, sha(raw), env


def prepare(payload, combined, commit, assets, pin, output):
    return payload.builder.prepare_candidate(combined.source, commit, payload.runtime, output,
            dict(payload.options, resident_host_assets=assets, resident_host_build_sha256=pin))


@pytest.mark.parametrize("fault", ["no-pin", "wrong-pin", "unknown-record", "source", "member", "build-script"])
def test_invalid_resident_selection_has_no_candidate_store(payload, combined, resident, tmp_path, fault):
    commit, assets, pin, env = resident
    record = assets / "resident-host-build.json"
    if fault == "no-pin":
        pin = None
    elif fault == "wrong-pin":
        pin = "0" * 64
    elif fault == "build-script":
        from test_distribution_presdk_layout import SdkDistributionTests
        # Cargo auto-discovers this otherwise-unbound input. Never compile it.
        (combined.source / "native/resident-host/build.rs").write_bytes(b"// inert test fixture")
        commit = SdkDistributionTests._supplier_commit(combined.source, env)
    elif fault == "member":
        (assets / "unexpected").write_bytes(b"fixture")
    else:
        data = json.loads(record.read_bytes())
        data["nativeSourceSha256" if fault == "source" else "unexpected"] = "0" * 64
        raw = payload.builder._candidate_json(data)
        record.write_bytes(raw)
        pin = sha(raw)
    store = tmp_path / "candidate-store"
    with pytest.raises((ValueError, OSError), match="(?i)resident"):
        prepare(payload, combined, commit, assets, pin, store)
    assert not store.exists()


@pytest.mark.skipif(os.name != "nt", reason="the stock no-replace promotion owner requires Windows")
def test_only_separately_selected_data_retains_without_launch(payload, combined, resident, tmp_path):
    builder, launcher = payload.builder, payload.launcher
    commit, assets, build_pin, _ = resident
    store = tmp_path / "candidate-store"
    releases = tmp_path / "Orche/releases"
    releases.mkdir(parents=True)
    receipt = prepare(payload, combined, commit, assets, build_pin, store)
    cid, seal_pin = receipt["candidateId"], receipt["sealSha256"]
    bundle = store / cid / "prepared/bundle"
    manifest = json.loads((bundle / "bundle.json").read_bytes())
    assert manifest["schemaVersion"] == 11 and manifest["residentHost"] == {"buildRecordSha256": build_pin}
    assert json.loads((bundle / builder.CANDIDATE_INPUTS).read_bytes())["nativePins"] == {
        "resident_host_build_sha256": build_pin}
    for retain in (False, True):
        with pytest.raises(ValueError):
            launcher.resolve_launch(bundle, bundle / "python/python.exe", retain_only=retain)
    with pytest.raises(ValueError):
        launcher.retain_bundle(bundle, tmp_path / "unauthenticated")
    assert not (tmp_path / "unauthenticated").exists()
    request = builder.ReceiverHandoff(cid, seal_pin, "controlled", "fresh")
    for kwargs in ({}, {"resident_host_build_sha256": "0" * 64}):
        with pytest.raises(ValueError):
            builder.receive_candidate_data(store, releases, request, **kwargs)
        assert not list((store / cid).glob("receive-attempt-*")) and not list(releases.iterdir())
    # Even an internally consistent replacement set of bytes and new CID/seal
    # cannot override the externally selected component or smuggle a second one.
    for damage in ("manifest-field", "candidate-pin", "extra-component", "missing-record"):
        replacement = tmp_path / ("original-" + damage)
        shutil.copytree(bundle, replacement)
        if damage == "manifest-field":
            (replacement / "bundle.json").write_text(json.dumps(dict(manifest, endpoint="fixture-only")))
        elif damage == "candidate-pin":
            rec = json.loads((replacement / builder.CANDIDATE_INPUTS).read_bytes())
            rec["nativePins"]["resident_host_build_sha256"] = "1" * 64
            (replacement / builder.CANDIDATE_INPUTS).write_bytes(builder._candidate_json(rec))
        elif damage == "extra-component":
            (replacement / "native/unselected").write_bytes(b"inert fixture")
        else:
            (replacement / "native/resident-host/resident-host-build.json").unlink()
        changed_id = sha((replacement / builder.CANDIDATE_INPUTS).read_bytes())
        changed_store = tmp_path / ("store-" + damage)
        prepared = changed_store / changed_id / "prepared"
        prepared.mkdir(parents=True)
        replacement.rename(prepared / "bundle")
        seal = builder.payload_seal(prepared / "bundle")
        (prepared / "payload-seal.json").write_bytes(seal)
        with pytest.raises((ValueError, OSError)):
            builder.stage_received_candidate_data(changed_store, changed_id, sha(seal), attempt_id="control",
                                                   resident_host_build_sha256=build_pin)
        assert [p.name for p in prepared.parent.iterdir()] == ["prepared"]
    received = builder.receive_candidate_data(store, releases, request, resident_host_build_sha256=build_pin)
    assert received.activation == "not-attempted" and received.retained == releases / cid
    assert builder.payload_seal(received.retained) == builder.payload_seal(bundle)
    assert {p.name: p.read_bytes() for p in (received.retained / "native/resident-host").iterdir()} == {
        p.name: p.read_bytes() for p in assets.iterdir()}
    recover = builder.ReceiverHandoff(cid, seal_pin, "controlled", "recover")
    with pytest.raises(ValueError):
        builder.receive_candidate_data(store, releases, recover)
    assert builder.receive_candidate_data(store, releases, recover,
                                           resident_host_build_sha256=build_pin) == received

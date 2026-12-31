"""The optional Rust matcher is one exact, retained application member."""
import hashlib
import importlib.util
import json
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from synthetic_bundle_support import synthetic_record

SOURCE = Path(__file__).resolve().parents[1]
DIST = SOURCE / "scripts/distribution"
MATCHER = "native/orche-publication-match.exe"


def load(name):
    spec = importlib.util.spec_from_file_location("orche_fixture_" + name, DIST / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def payload(tmp_path):
    builder, launcher = load("build"), load("launch")
    target = "windows-x64"
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "python.exe").write_bytes(b"Synthetic interpreter, never executed")
    source_digest = tmp_path / "runtime-evidence.json"
    source_digest.write_text(json.dumps(synthetic_record(builder, runtime, DIST / "notices", target)))
    candidate = tmp_path / "matcher.exe"
    # A header fragment for classification only; there are no sections or instructions.
    content = bytearray(90)
    content[:2] = b"MZ"
    content[60:64] = (64).to_bytes(4, "little")
    content[64:68] = b"PE\0\0"
    content[68:70] = (0x8664).to_bytes(2, "little")
    content[84:86] = (240).to_bytes(2, "little")
    content[86:88] = (2).to_bytes(2, "little")
    content[88:90] = (0x20B).to_bytes(2, "little")
    candidate.write_bytes(content)
    notice = tmp_path / 'notices.txt'
    notice.write_bytes(b'Synthetic notice bytes\n')
    options = dict(target=target, release="development", runtime_evidence=source_digest)
    return SimpleNamespace(builder=builder, launcher=launcher, runtime=runtime,
                           candidate=candidate, options=options,
                           digest=hashlib.sha256(content).hexdigest(), notice=notice,
                           notice_digest=hashlib.sha256(notice.read_bytes()).hexdigest())


def build(payload, root, **override):
    options = dict(payload.options)
    options.update(publication_matcher=payload.candidate,
                   publication_matcher_sha256=payload.digest,
                   publication_matcher_notices=payload.notice,
                   publication_matcher_notices_sha256=payload.notice_digest)
    options.update(override)
    return payload.builder.build(SOURCE, payload.runtime, root, **options)


def test_windows_matcher_survives_retention(payload, tmp_path, monkeypatch):
    launcher = payload.launcher
    monkeypatch.setattr(launcher, "current_target", lambda: "windows-x64")
    root = build(payload, tmp_path / "bundle")
    new = tmp_path / "retained"
    original = json.loads((root / "bundle.json").read_text())
    assert original["schemaVersion"] == 4
    assert original["publicationMatcher"] == {"path": MATCHER, "sha256": payload.digest}
    assert launcher.resolve_launch(root, root / "python/python.exe")[1] == root / "app/install.py"
    assert launcher.retain_bundle(root, new) == (new / "python/python.exe", new / "launch.py")
    assert (new / MATCHER).read_bytes() == payload.candidate.read_bytes()
    assert json.loads((new / "bundle.json").read_text()) == original
    assert not (new / "app/native").exists()


@pytest.mark.parametrize("damage", ["missing", "changed", "reparse", "bad-path"])
def test_declared_matcher_failure_precedes_active_launch_and_retention(payload, tmp_path, monkeypatch, damage):
    launcher = payload.launcher
    monkeypatch.setattr(launcher, "current_target", lambda: "windows-x64")
    root = build(payload, tmp_path / "bundle")
    leaf = root / MATCHER
    if damage == "missing":
        leaf.unlink()
    elif damage == "changed":
        leaf.write_bytes(leaf.read_bytes() + b"changed")
    elif damage == "reparse":
        initial = Path.lstat
        def lstat(path):
            if path == leaf.parent:
                return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400)
            return initial(path)
        monkeypatch.setattr(Path, "lstat", lstat)
    else:
        data = json.loads((root / "bundle.json").read_text())
        data["publicationMatcher"]["path"] = "unqualified/orche-publication-match.exe"
        (root / "bundle.json").write_text(json.dumps(data))
    if damage != "bad-path":
        # Old registration can be identified without starting or opening its matcher.
        assert launcher._manifest(root)["publicationMatcher"]["sha256"] == payload.digest
    with pytest.raises((OSError, ValueError)):
        launcher.resolve_launch(root, root / "python/python.exe")
    new = tmp_path / "retained"
    with pytest.raises((OSError, ValueError)):
        launcher.retain_bundle(root, new)
    assert not new.exists()


@pytest.mark.parametrize("case", ["wrong-target", "wrong-digest", "missing-digest", "missing-notice", "wrong-notice-digest", "not-pe"])
def test_builder_refuses_unqualified_matcher_before_creating_output(payload, tmp_path, case):
    options = {}
    if case == "wrong-target":
        options["target"] = "linux-x64"
    elif case == "wrong-digest":
        options["publication_matcher_sha256"] = "0" * 64
    elif case == "missing-digest":
        options["publication_matcher_sha256"] = None
    elif case == "missing-notice":
        options["publication_matcher_notices"] = None
    elif case == "wrong-notice-digest":
        options["publication_matcher_notices_sha256"] = "0" * 64
    else:
        payload.candidate.write_bytes(b"not a native image")
        options["publication_matcher_sha256"] = hashlib.sha256(b"not a native image").hexdigest()
    new = tmp_path / "bundle"
    with pytest.raises(ValueError, match="[Mm]atcher"):
        build(payload, new, **options)
    assert not new.exists()


def test_version_three_does_not_adopt_an_unrecorded_matcher(payload, tmp_path, monkeypatch):
    launcher = payload.launcher
    monkeypatch.setattr(launcher, "current_target", lambda: "windows-x64")
    old = payload.builder.build(SOURCE, payload.runtime, tmp_path / "old", **payload.options)
    leaf = old / MATCHER
    leaf.parent.mkdir()
    leaf.write_bytes(payload.candidate.read_bytes())
    assert launcher._manifest(old)["schemaVersion"] == 3
    assert launcher.resolve_launch(old, old / "python/python.exe")[1] == old / "app/install.py"
    new = tmp_path / "retained"
    launcher.retain_bundle(old, new)
    assert launcher._manifest(new)["schemaVersion"] == 3
    assert not (new / MATCHER).exists()


def test_publication_matcher_command_line_uses_same_qualified_builder(payload, tmp_path, monkeypatch):
    import sys

    output = tmp_path / "command-line"
    monkeypatch.setattr(sys, "argv", [
        str(DIST / "build.py"), "--source", str(SOURCE),
        "--runtime", str(payload.runtime), "--runtime-evidence",
        str(payload.options["runtime_evidence"]), "--target", "windows-x64",
        "--release", "development", "--output", str(output),
        "--publication-matcher", str(payload.candidate),
        "--publication-matcher-sha256", payload.digest,
        "--publication-matcher-notices", str(payload.notice),
        "--publication-matcher-notices-sha256", payload.notice_digest,
    ])
    payload.builder.main()
    assert (output / MATCHER).read_bytes() == payload.candidate.read_bytes()


def test_wrong_pe_architecture_cannot_be_admitted_by_its_actual_digest(payload, tmp_path):
    raw = bytearray(payload.candidate.read_bytes())
    raw[68:70] = (0xAA64).to_bytes(2, "little")
    payload.candidate.write_bytes(raw)
    output = tmp_path / "bundle"
    with pytest.raises(ValueError, match="Windows x64"):
        build(payload, output, publication_matcher_sha256=hashlib.sha256(raw).hexdigest())
    assert not output.exists()


@pytest.mark.parametrize("damage", [None, "changed", "missing"])
def test_matcher_notices_follow_the_exact_artifact(payload, tmp_path, monkeypatch, damage):
    monkeypatch.setattr(payload.launcher, "current_target", lambda: "windows-x64")
    notice = tmp_path / "notice.txt"
    notice.write_bytes(b"Synthetic complete notice text for the test matcher\n")
    root = build(payload, tmp_path / "bundle", publication_matcher_notices=notice,
                 publication_matcher_notices_sha256=hashlib.sha256(notice.read_bytes()).hexdigest())
    member = root / "native/THIRD-PARTY-NOTICES.txt"
    assert member.read_bytes() == notice.read_bytes()
    retained = tmp_path / "retained"
    if damage:
        if damage == "changed":
            member.write_bytes(b"Modified")
        else:
            member.unlink()
        with pytest.raises((ValueError, FileNotFoundError), match="(?i)notices"):
            payload.launcher.retain_bundle(root, retained)
        assert not retained.exists()
    else:
        payload.launcher.retain_bundle(root, retained)
        assert (retained / "native/THIRD-PARTY-NOTICES.txt").read_bytes() == notice.read_bytes()


# Only transport metadata and inert bytes. These fixtures never run a helper,
# issue a qualification, or authorize an installation or scanner callback.
@pytest.fixture
def combined(payload, tmp_path, monkeypatch):
    from synthetic_bundle_support import synthetic_notice_root
    from test_bundled_launcher import synthetic_application

    # Retention imports the copied builder and its own launcher; they read these same platform inputs.
    monkeypatch.setattr(payload.launcher.sys, "platform", "win32")
    monkeypatch.setattr(payload.launcher.platform, "machine", lambda: "AMD64")
    source = synthetic_application(payload.builder, tmp_path)
    notices = synthetic_notice_root(source, "windows-x64")
    notices.mkdir(parents=True)
    (notices / "fixture.txt").write_bytes(b"Synthetic runtime notice\n")
    evidence = synthetic_record(payload.builder, payload.runtime, notices.parents[1], "windows-x64")
    payload.options["runtime_evidence"].write_text(json.dumps(evidence), encoding="ascii")
    for crate, unit in (("operations", "reminder.rs"), ("publication-match", "protocol.rs")):
        root = source / "native" / crate
        (root / "src").mkdir(parents=True)
        for name in ("Cargo.lock", "Cargo.toml", "src/lib.rs", "src/main.rs", "src/" + unit):
            (root / name).write_bytes((crate + "/" + name).encode())
    hooks = source / "scripts/universal-hooks/scripts"
    hooks.mkdir(parents=True)
    for name in ("mcp-usage-reminder.py", "hook_common.py", "mcp_continuity_policy.py"):
        (hooks / name).write_bytes(name.encode())

    assets = tmp_path / "combined"
    assets.mkdir()
    (assets / "orche-native.exe").write_bytes(payload.candidate.read_bytes())
    notice = f"Synthetic notices\nArtifact SHA-256: {payload.digest}\n".encode()
    (assets / "THIRD-PARTY-NOTICES.txt").write_bytes(notice)
    record = dict(schemaVersion=1, target="windows-x64", profile="release", feature="native-dispatcher",
                  executableSha256=payload.digest, noticesSha256=hashlib.sha256(notice).hexdigest(),
                  reminderPayloadSha256=hashlib.sha256(b"fixture\r\n").hexdigest(),
                  **payload.builder.native_operations_inputs(source))
    return SimpleNamespace(source=source, assets=assets, record=record, output=tmp_path / "bundle")


def build_combined(payload, combined, **options):
    raw = (json.dumps(combined.record, sort_keys=True, separators=(",", ":")) + "\n").encode()
    (combined.assets / "orche-native-build.json").write_bytes(raw)
    options.setdefault("native_operations_build_sha256", hashlib.sha256(raw).hexdigest())
    return payload.builder.build(combined.source, payload.runtime, combined.output, **payload.options,
                                 native_operations_assets=combined.assets, **options)


@pytest.fixture
def detached_native_evidence(payload, combined, tmp_path):
    from test_distribution_presdk_layout import SdkDistributionTests

    supplier = SdkDistributionTests()
    supplier.builder = payload.builder
    supplier._supplier_sources(combined.source)
    env = supplier._supplier_environment(tmp_path)
    commit = supplier._supplier_commit(combined.source, env, initialize=True)
    _, info = payload.builder._archive_repository_info(combined.source)
    stock = payload.builder._candidate_json(combined.record)
    (combined.assets / payload.launcher.OPERATIONS_BUILD_RECORD).write_bytes(stock)
    stock_pin = hashlib.sha256(stock).hexdigest()
    proof = dict(evidenceType="orche-native-external-pcre2-source-evidence-candidate-v1",
                 source=commit, tree=info("--verify", commit + "^{tree}"), stockSchema1RecordSha256=stock_pin,
                 nativeExecutable={"sha256": payload.digest, "bytes": payload.candidate.stat().st_size},
                 candidateNoticesSha256=combined.record["noticesSha256"],
                 physicalSourceInputs=payload.builder.native_operations_inputs(combined.source),
                 linkProofSha256=hashlib.sha256(b"synthetic external link record").hexdigest(),
                 externalPackage={"qualifiedPackageReceiptSha256": hashlib.sha256(b"synthetic package record").hexdigest()},
                 localNotes={"path": "SYNTHETIC_LOCAL_ONLY_ORIGIN"})
    return SimpleNamespace(
        commit=commit, env=env, proof=proof, path=tmp_path / "detached-evidence-fixture.json",
        options=dict(**payload.options, native_operations_assets=combined.assets,
                     native_operations_build_sha256=stock_pin))


def test_prepared_native_evidence_binds_only_digest_not_receiver(payload, combined, detached_native_evidence, tmp_path):
    import subprocess
    import sys

    fixture = detached_native_evidence
    store = tmp_path / "store"
    ids = []
    for marker in ("ONE", "TWO"):
        fixture.proof["localNotes"]["marker"] = marker
        raw = payload.builder._candidate_json(fixture.proof)
        fixture.path.write_bytes(raw)
        pin = hashlib.sha256(raw).hexdigest()
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-S", str(DIST / "build.py"), "prepare-candidate",
             "--source", str(combined.source), "--source-commit", fixture.commit, "--runtime", str(payload.runtime),
             "--runtime-evidence", str(payload.options["runtime_evidence"]), "--release", "development",
             "--target", "windows-x64", "--output", str(store), "--native-operations-assets", str(combined.assets),
             "--native-operations-build-sha256", fixture.options["native_operations_build_sha256"],
             "--native-operations-pcre2-evidence", str(fixture.path), "--native-operations-pcre2-evidence-sha256", pin],
            capture_output=True, env=fixture.env)
        assert result.returncode == 0, result.stderr
        prepared = json.loads(result.stdout)
        root = Path(prepared["path"]) / "bundle"
        assert prepared["inputs"]["nativePins"] == {
            "native_operations_build_sha256": fixture.options["native_operations_build_sha256"],
            "native_operations_pcre2_evidence_sha256": pin,
        }
        seal = payload.builder.verify_payload_seal_file(root, root.parent / "payload-seal.json", prepared["sealSha256"])
        payload.builder._require_sealed_candidate(seal, prepared["candidateId"])
        ids.append(prepared["candidateId"])
        assert all(row[:2] != ["file", pin] for row in json.loads(seal)["members"].values())
        assert fixture.path.name.encode() not in result.stdout and b"SYNTHETIC_LOCAL_ONLY_ORIGIN" not in result.stdout
        assert b"SYNTHETIC_LOCAL_ONLY_ORIGIN" not in (root / "candidate-inputs.json").read_bytes()
        assert not (root / "native" / fixture.path.name).exists()
        assert payload.launcher._manifest(root, retain_only=True)["schemaVersion"] == 9
        with pytest.raises(ValueError):
            payload.launcher.resolve_launch(root, root / "python/python.exe")
    assert ids[0] != ids[1]


def test_detached_native_evidence_rejects_wrong_scope_without_preparing(payload, combined, detached_native_evidence, tmp_path):
    from copy import deepcopy

    f = detached_native_evidence
    store = tmp_path / "store"
    wrong = "0" * 64
    for field in ("evidenceType", "source", "tree", "stockSchema1RecordSha256", "candidateNoticesSha256",
                  "exe-bytes", "exe-sha", "exe-path", "cargo-input", "missing-link", "bad-package-ref",
                  "duplicate", "wrong-pin", "only-file", "only-pin"):
        proof = deepcopy(f.proof)
        if field in proof:
            proof[field] = wrong
        elif field == "exe-bytes":
            proof["nativeExecutable"]["bytes"] += 1
        elif field == "exe-sha":
            proof["nativeExecutable"]["sha256"] = wrong
        elif field == "exe-path":
            proof["nativeExecutable"]["path"] = "unselected-synthetic-file"
        elif field == "cargo-input":
            proof["physicalSourceInputs"]["nativeSourceSha256"] = wrong
        elif field == "missing-link":
            del proof["linkProofSha256"]
        elif field == "bad-package-ref":
            proof["externalPackage"]["qualifiedPackageReceiptSha256"] = "not-a-digest"
        raw = payload.builder._candidate_json(proof)
        if field == "duplicate":
            raw = b'{"source":"duplicate",' + raw[1:]
        f.path.write_bytes(raw)
        pin = wrong if field == "wrong-pin" else hashlib.sha256(raw).hexdigest()
        with pytest.raises(ValueError, match="Detached native source evidence") as stopped:
            payload.builder.prepare_candidate(
                combined.source, f.commit, payload.runtime, store, f.options,
                native_pcre2_evidence=None if field == "only-pin" else f.path,
                native_pcre2_evidence_sha256=None if field == "only-file" else pin)
        assert f.path.name not in str(stopped.value)
        assert not store.exists(), field


def test_detached_native_evidence_does_not_enter_internal_assembly_modes(
        payload, combined, detached_native_evidence, tmp_path, monkeypatch):
    f = detached_native_evidence
    raw = payload.builder._candidate_json(f.proof)
    f.path.write_bytes(raw)
    store = tmp_path / "store"
    monkeypatch.setattr(payload.builder, "_build_committed",
                        lambda *args, **kwargs: pytest.fail("internal assembly must not start"))
    for mode in ("_development_operations", "_retaining"):
        with pytest.raises(ValueError, match="Detached native source evidence"):
            payload.builder.prepare_candidate(
                combined.source, f.commit, payload.runtime, store, {**f.options, mode: True},
                native_pcre2_evidence=f.path, native_pcre2_evidence_sha256=hashlib.sha256(raw).hexdigest())
        assert not store.exists()



def test_detached_native_evidence_size_matches_copied_image(
        payload, combined, detached_native_evidence, tmp_path, monkeypatch):
    f = detached_native_evidence
    image = combined.assets / payload.launcher.OPERATIONS_EXE
    expected_size = image.stat().st_size + 1
    f.proof["nativeExecutable"]["bytes"] = expected_size
    raw = payload.builder._candidate_json(f.proof)
    f.path.write_bytes(raw)
    # A source size observation can change before the normal verified copy.
    # The inert header and its pinned stock digest remain the real assembled bytes.
    ordinary = payload.launcher._ordinary_native_member
    observed = False

    def observe(path, **kwargs):
        nonlocal observed
        info = ordinary(path, **kwargs)
        if path == image and not observed:
            observed = True
            return SimpleNamespace(st_size=expected_size)
        return info

    monkeypatch.setattr(payload.launcher, "_ordinary_native_member", observe)
    monkeypatch.setattr(payload.builder, "_launcher_module", lambda: payload.launcher)
    store = tmp_path / "store"
    with pytest.raises(ValueError, match="assembled image size"):
        payload.builder.prepare_candidate(
            combined.source, f.commit, payload.runtime, store, f.options,
            native_pcre2_evidence=f.path, native_pcre2_evidence_sha256=hashlib.sha256(raw).hexdigest())
    assert observed
    assert not list(store.glob("*/prepared"))


def test_detached_native_evidence_cannot_be_carried_as_ordinary_payload(
        payload, combined, detached_native_evidence, tmp_path):
    f = detached_native_evidence
    raw = payload.builder._candidate_json(f.proof)
    f.path.write_bytes(raw)
    (payload.runtime / "otherwise-ordinary.dat").write_bytes(raw)
    f.options["runtime_evidence"].write_text(json.dumps(
        synthetic_record(payload.builder, payload.runtime, combined.source / "scripts/distribution/notices", "windows-x64")))
    store = tmp_path / "store"
    with pytest.raises(ValueError, match="must not be a payload member"):
        payload.builder.prepare_candidate(
            combined.source, f.commit, payload.runtime, store, f.options,
            native_pcre2_evidence=f.path, native_pcre2_evidence_sha256=hashlib.sha256(raw).hexdigest())
    assert not list(store.glob("*/prepared"))


def test_retained_copy_notices_bind_module(payload, combined):
    # Reuse the inert Windows image header, once before and once after a rebuild.
    for name in ("scripts/distribution/native_retained_output.py", "scripts/private_object_namespace.py"):
        (combined.source / name).write_bytes((SOURCE / name).read_bytes())
    image = bytearray(payload.candidate.read_bytes())
    image[87] |= 0x20  # DLL characteristic only, no executable code
    prior = hashlib.sha256(image).hexdigest()
    dll = combined.assets / "copy.dll"
    dll.write_bytes(image + b"rebuilt")
    current = hashlib.sha256(dll.read_bytes()).hexdigest()

    def assemble(declaration):
        raw = f"Synthetic retained copy notices\r\n\r\n{declaration}\r\n".encode()
        payload.notice.write_bytes(raw)
        return payload.builder.build(
            combined.source, payload.runtime, combined.output, **payload.options,
            retained_copy=dll, retained_copy_sha256=current,
            retained_copy_notices=payload.notice, retained_copy_notices_sha256=hashlib.sha256(raw).hexdigest())

    matching = f"Module SHA-256: {current}"
    stale = f"Module SHA-256: {prior}"
    for wrong in (stale, "Module SHA-256: malformed", f"{matching}\r\n{stale}"):
        with pytest.raises(ValueError, match="Retained copy notices do not identify"):
            assemble(wrong)
        assert not combined.output.exists()

    root = assemble(matching)
    assert (root / payload.launcher.RETAINED_COPY_PATH).read_bytes() == dll.read_bytes()
    assert (root / payload.launcher.RETAINED_COPY_NOTICES).read_bytes() == payload.notice.read_bytes()


def test_combined_is_retain_only_not_callback_authority(payload, combined, tmp_path, monkeypatch):
    from test_publication_match_manifest import windows_matcher

    root = build_combined(payload, combined)
    launcher = payload.launcher
    python = root / "python/python.exe"
    data = launcher._manifest(root, retain_only=True)
    assert data["schemaVersion"] == 9
    record = combined.assets / "orche-native-build.json"
    assert data["nativeOperations"] == {
        "path": "native/orche-native.exe", "sha256": payload.digest,
        "notices": "native/THIRD-PARTY-NOTICES.txt", "noticesSha256": combined.record["noticesSha256"],
        "buildRecordSha256": hashlib.sha256(record.read_bytes()).hexdigest(),
    }
    with pytest.raises(ValueError):
        launcher._manifest(root)
    with pytest.raises(ValueError):
        launcher.resolve_launch(root, python)
    assert launcher.resolve_launch(root, python, retain_only=True) == (python, root / "launch.py")
    monkeypatch.setattr(launcher, "__file__", str(root / "launch.py"))
    monkeypatch.setattr(launcher.sys, "executable", str(python))
    monkeypatch.setattr(launcher, "_exec_child", lambda *args: pytest.fail("unexpected child"))
    monkeypatch.setattr(launcher, "_installer_intent", lambda *args: pytest.fail("unexpected installer"))
    retained = tmp_path / "retained"
    assert launcher.main(["--retain-only", str(retained)]) == 0
    assert launcher._manifest(retained, retain_only=True) == data
    assert {p.name: p.read_bytes() for p in (retained / "native").iterdir()} == {
        p.name: p.read_bytes() for p in combined.assets.iterdir()
    }
    with pytest.raises(ValueError, match="invalid retained matcher declaration"):
        windows_matcher()(retained / "python/python.exe")


@pytest.mark.parametrize("member", [
    "native/orche-native.exe", "native/THIRD-PARTY-NOTICES.txt", "native/orche-native-build.json",
    "app/scripts/universal-hooks/scripts/mcp-usage-reminder.py",
])
@pytest.mark.parametrize("damage", ["missing", "changed"])
def test_combined_member_damage_stops_retention(payload, combined, tmp_path, member, damage):
    root = build_combined(payload, combined)
    path = root / member
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(path.read_bytes() + b"x")
    retained = tmp_path / "retained"
    with pytest.raises((ValueError, FileNotFoundError)):
        payload.launcher.retain_bundle(root, retained)
    assert not retained.exists()


@pytest.mark.parametrize("damage", ["standalone", "argv", "missing-pin", "wrong-pin",
                                    "missing-payload", "wrong-input", "wrong-artifact"])
def test_combined_rejects_inconsistent_build_before_copy(payload, combined, damage):
    options = {}
    if damage == "standalone":
        options.update(publication_matcher=payload.candidate, publication_matcher_sha256=payload.digest,
                       publication_matcher_notices=payload.notice,
                       publication_matcher_notices_sha256=payload.notice_digest)
    elif damage == "argv":
        combined.record["argv"] = ["publication-match", "--serial"]
    elif damage in ("missing-pin", "wrong-pin"):
        options["native_operations_build_sha256"] = None if damage == "missing-pin" else "0" * 64
    elif damage == "missing-payload":
        del combined.record["reminderPayloadSha256"]
    elif damage == "wrong-input":
        combined.record["reminderSourceSha256"] = "0" * 64
    else:
        notice = b"Synthetic notices\nArtifact SHA-256: " + b"0" * 64 + b"\n"
        (combined.assets / "THIRD-PARTY-NOTICES.txt").write_bytes(notice)
        combined.record["noticesSha256"] = hashlib.sha256(notice).hexdigest()
    # A fresh pin over inconsistent metadata cannot legitimize it.
    with pytest.raises(ValueError):
        build_combined(payload, combined, **options)
    assert not combined.output.exists()


@pytest.mark.parametrize("damage", ["argv", "standalone", "extra-payload"])
def test_combined_manifest_has_no_command_or_second_matcher(payload, combined, damage):
    root = build_combined(payload, combined)
    manifest = root / "bundle.json"
    data = json.loads(manifest.read_bytes())
    if damage == "argv":
        data["nativeOperations"]["argv"] = ["publication-match"]
    elif damage == "standalone":
        data.update(publicationMatcher={"path": MATCHER, "sha256": payload.digest},
                    publicationMatcherNoticesSha256=payload.notice_digest)
    else:
        data["nativeOperations"]["reminderPayloadSha256"] = combined.record["reminderPayloadSha256"]
    manifest.write_text(json.dumps(data), encoding="ascii")
    with pytest.raises(ValueError):
        payload.launcher._manifest(root, retain_only=True)

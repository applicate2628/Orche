"""Synthetic expected records for unrelated bundle fixtures, never qualification."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory


def synthetic_application(builder, tmp_path):
    source = tmp_path / 'source'
    template = Path(__file__).resolve().parents[1]
    for entry in builder.APP_INPUTS:
        selected = source / entry
        if (template / entry).is_dir():
            selected.mkdir(parents=True)
        else:
            selected.parent.mkdir(parents=True, exist_ok=True)
            selected.write_bytes((template / entry).read_bytes())
    distribution = source / 'scripts/distribution'
    distribution.mkdir()
    for name in ('build.py', 'launch.py'):
        (distribution / name).write_bytes((template / 'scripts/distribution' / name).read_bytes())
    return source


def synthetic_notice_root(source, target):
    return source / 'scripts/distribution/notices/python-build-standalone' / (target + '-cp315')


def synthetic_record(builder, runtime, notices, target):
    runtime_inventory = (builder._payload_inventory(runtime, builder.IGNORE)
                         if runtime.is_dir() else {})
    return {'schemaVersion': 2, 'target': target, 'runtimeProfile': builder.RUNTIME_PROFILE,
            'runtime': runtime_inventory or {'empty': ['file', '0' * 64, False]},
            'notices': builder._payload_inventory(notices, builder._notice_selection(notices, target))}


def build_synthetic_bundle(builder, source, runtime, output, *, target, release):
    notices = source / 'scripts/distribution/notices'
    if not notices.exists():
        # Minimal fake sources supply a synthetic notice for the selected target.
        assert source != Path(__file__).resolve().parents[1]
        selected = synthetic_notice_root(source, target)
        selected.mkdir(parents=True)
        (selected / 'SYNTHETIC-NOTICE.txt').write_text('Synthetic fixture, not legal evidence.\n')
    record = synthetic_record(builder, runtime, notices, target)
    with TemporaryDirectory(prefix='orche-synthetic-record-') as temporary:
        evidence = Path(temporary) / 'runtime-evidence.json'
        evidence.write_text(json.dumps(record), encoding='utf-8')
        return builder.build(source, runtime, output, target=target, release=release,
                             runtime_evidence=evidence)


def receiver_fixture(build, tmp_path, *, malformed=False, stage=True):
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
    manifest = json.loads((original / "bundle.json").read_bytes())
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

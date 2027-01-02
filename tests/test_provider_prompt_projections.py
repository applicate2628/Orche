from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile

from contextlib import nullcontext
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
VALIDATOR_PATH = ROOT / "scripts" / "validate-provider-prompt-projections.py"
INSTALLER_PATH = ROOT / "scripts" / "production_installer.py"
TRANSPORT_FILES = (
    "model_routing/launch_policy.py",
    "provider_prompt.py",
    "process_supervision/process_runner.py",
    "invoke-codex-prompt.py",
    "invoke-claude-prompt.py",
    "invoke-copilot-prompt.py",
    "invoke-kimi-prompt.py",
    "invoke-grok-prompt.py",
    "external-prompt-governance.md",
    "external-role-taxonomy.v1.json",
    "process_supervision/sdk_worker.py",
    "sdk_execution/__init__.py",
    "sdk_execution/_async.py",
    "sdk_execution/acp_streams.py",
    "sdk_execution/claude.py",
    "sdk_execution/copilot.py",
    "sdk_execution/codex.py",
    "sdk_execution/codex_tools.py",
    "sdk_execution/dispatch.py",
    "sdk_execution/contracts.py",
    "sdk_execution/coordinator.py",
    "sdk_execution/coordination.py",
    "sdk_execution/coordination_codex.py",
    "sdk_execution/coordination_model.py",
    "sdk_execution/coordination_receiving.py",
    "sdk_execution/grok.py",
    "sdk_execution/kimi.py",
    "sdk_execution/mimo.py",
    "sdk_execution/minimax.py",
    "sdk_execution/receiving.py",
    "sdk_execution/runtime.py",
    "sdk_execution/worker.py",
    "sdk_execution/native_binding.py",
    "process_supervision/codex_stages.py",
)
ADDITIONS_SINCE_PRE_COPILOT = frozenset({
    "invoke-copilot-prompt.py",
    "sdk_execution/copilot.py",
    "sdk_execution/native_binding.py",
    "process_supervision/codex_stages.py",
})
SDK_TRANSPORT_FILES = tuple(
    name for name in TRANSPORT_FILES
    if name.startswith("sdk_execution/") or name in {"process_supervision/sdk_worker.py", "invoke-copilot-prompt.py"}
)
STOCK_8521_TRANSPORT_FILES = (
    "provider_prompt.py",
    "invoke-codex-prompt.py",
    "invoke-claude-prompt.py",
    "invoke-kimi-prompt.py",
    "invoke-grok-prompt.py",
    "external-prompt-governance.md",
)
STOCK_8F92_TRANSPORT_FILES = STOCK_8521_TRANSPORT_FILES + (
    "external-role-taxonomy.v1.json",
)
AUTHORED_TRANSPORT_SOURCES = {
    name: Path("scripts") / name for name in TRANSPORT_FILES
}
AUTHORED_TRANSPORT_SOURCES["external-prompt-governance.md"] = (
    Path("shared") / "external-prompt-governance.md"
)
AUTHORED_TRANSPORT_SOURCES["external-role-taxonomy.v1.json"] = (
    Path("shared") / "external-role-taxonomy.v1.json"
)
STOCK_8521_PROJECTION_SHA256 = {
    "provider_prompt.py": "4bfb92cb92039f73ce5eca397f22a5df7b9ef9203486cbd81c654e485315edf1",
    "invoke-codex-prompt.py": "0b085a6fd0e28a5a486c8ef25bf52d4c69123d94cc8712d63dd30deadcc5f665",
    "invoke-claude-prompt.py": "3250c9a85e36ab2e57a218688c5d7d3cfed59552c1f2bad7eb52f45370df80f3",
    "invoke-kimi-prompt.py": "05679dac1daded511debf617e8f1189dd941d21a5d1c7f6e3dd3ec21d4c0bc75",
    "invoke-grok-prompt.py": "1f0f4f6bb03d816b3f40ff56ebe71973301d2d7104ef1d7f335b1ffa0b248559",
    "external-prompt-governance.md": "c7a59ccec7d6e46be76584a107b0a5b30b249368b4f0958cb78177962dc34b00",
    "provider-prompt-projections.v1.json": "d7c873527e67a1aa81906aa2ee73d25088420f18b3453a429ff80085ecd4af6b",
}
STOCK_7872_PROJECTION_SHA256 = {
    "provider_prompt.py": "54985ea4e35fcaa5e6d660adcab95fcf5c1cd9a6bb593f6e7e4c5808d01438ba",
    "invoke-codex-prompt.py": "0b085a6fd0e28a5a486c8ef25bf52d4c69123d94cc8712d63dd30deadcc5f665",
    "invoke-claude-prompt.py": "3250c9a85e36ab2e57a218688c5d7d3cfed59552c1f2bad7eb52f45370df80f3",
    "invoke-kimi-prompt.py": "05679dac1daded511debf617e8f1189dd941d21a5d1c7f6e3dd3ec21d4c0bc75",
    "invoke-grok-prompt.py": "1f0f4f6bb03d816b3f40ff56ebe71973301d2d7104ef1d7f335b1ffa0b248559",
    "external-prompt-governance.md": "c7a59ccec7d6e46be76584a107b0a5b30b249368b4f0958cb78177962dc34b00",
    "provider-prompt-projections.v1.json": "7e14945c36bfd8ea2aee6db91e781df5e36365df67c7ef2efa0ffe84edc46190",
}
STOCK_8F92_PROJECTION_SHA256 = {
    "provider_prompt.py": "441824a51462855aa6222cd417ba034a23019fa5f84e5f6e9833f87fa7505248",
    "invoke-codex-prompt.py": "0b085a6fd0e28a5a486c8ef25bf52d4c69123d94cc8712d63dd30deadcc5f665",
    "invoke-claude-prompt.py": "3250c9a85e36ab2e57a218688c5d7d3cfed59552c1f2bad7eb52f45370df80f3",
    "invoke-kimi-prompt.py": "05679dac1daded511debf617e8f1189dd941d21a5d1c7f6e3dd3ec21d4c0bc75",
    "invoke-grok-prompt.py": "1f0f4f6bb03d816b3f40ff56ebe71973301d2d7104ef1d7f335b1ffa0b248559",
    "external-prompt-governance.md": "c7a59ccec7d6e46be76584a107b0a5b30b249368b4f0958cb78177962dc34b00",
    "external-role-taxonomy.v1.json": "c26585be7117568e2e61c3904ddf7192e81eebdc3ab72b29d9cab17e3a7ab647",
    "provider-prompt-projections.v1.json": "ff669ccc267771921e1bc05754cfe1f9fdf848c129daa166a3187bc8f64b7f36",
}
STOCK_D130_PROJECTION_SHA256 = {
    **{
        name: digest
        for name, digest in STOCK_8F92_PROJECTION_SHA256.items()
        if name not in {"provider_prompt.py", "provider-prompt-projections.v1.json"}
    },
    "provider_prompt.py": "1a636a300dfe9256714ccd14f4c0775cd8077b4243be36b9fa0c8876a9e91bd9",
    "provider-prompt-projections.v1.json": "ccc1573ac8c2ac5ac63c7ce040d4cbba4f73e71664182cb4f1ce67c5cdab5cc5",
}
STOCK_F874_PROJECTION_SHA256 = {
    **{
        name: digest
        for name, digest in STOCK_D130_PROJECTION_SHA256.items()
        if name != "provider-prompt-projections.v1.json"
    },
    "process_supervision/process_runner.py": "8fb478d0767622ed71655242b7e7bf519ca990a487f0af93156f95075346cdb6",
    "provider-prompt-projections.v1.json": "6f9ed1cbe5e25009febd3cb07303706c8b65e3bee449348c9654aff10253f572",
}
STOCK_9A63_PROJECTION_SHA256 = {
    "provider_prompt.py": "e5c57101463372e01625a4a1e882feb422a365111d016987913f34a09d6925cc",
    "process_supervision/process_runner.py": "422d7f98c933930c3dccb3bb022839bc1c6db313811d15e16ed724c514ca4fb2",
    "invoke-codex-prompt.py": "0b085a6fd0e28a5a486c8ef25bf52d4c69123d94cc8712d63dd30deadcc5f665",
    "invoke-claude-prompt.py": "3250c9a85e36ab2e57a218688c5d7d3cfed59552c1f2bad7eb52f45370df80f3",
    "invoke-kimi-prompt.py": "05679dac1daded511debf617e8f1189dd941d21a5d1c7f6e3dd3ec21d4c0bc75",
    "invoke-grok-prompt.py": "1f0f4f6bb03d816b3f40ff56ebe71973301d2d7104ef1d7f335b1ffa0b248559",
    "external-prompt-governance.md": "c7a59ccec7d6e46be76584a107b0a5b30b249368b4f0958cb78177962dc34b00",
    "external-role-taxonomy.v1.json": "c26585be7117568e2e61c3904ddf7192e81eebdc3ab72b29d9cab17e3a7ab647",
    "provider-prompt-projections.v1.json": "bdf58192e9df158e674febeee4a4e977e69792757f5fbf1a70529ab38a615973",
}
STOCK_448E_PROJECTION_SHA256 = {
    "provider_prompt.py": "9c8f7d378468d3cf673e9c7bf4d5e359188adb36d22b226a1f44a6218b28d02b",
    "process_supervision/process_runner.py": "e2b79588cf633ddfb6322e8fb1ddd61ae905938a046a43ebdcb3a6f5901a347d",
    "invoke-codex-prompt.py": "0b085a6fd0e28a5a486c8ef25bf52d4c69123d94cc8712d63dd30deadcc5f665",
    "invoke-claude-prompt.py": "3250c9a85e36ab2e57a218688c5d7d3cfed59552c1f2bad7eb52f45370df80f3",
    "invoke-kimi-prompt.py": "480af94ce089d5a6340e92d00239a5762c9c1374375a8c12c921afdcfcaa6e47",
    "invoke-grok-prompt.py": "1f0f4f6bb03d816b3f40ff56ebe71973301d2d7104ef1d7f335b1ffa0b248559",
    "external-prompt-governance.md": "c7a59ccec7d6e46be76584a107b0a5b30b249368b4f0958cb78177962dc34b00",
    "external-role-taxonomy.v1.json": "51192eca72784dfcbc2d53596e143ea25856db9e7336031a25d89e9e4fdf85ce",
    "provider-prompt-projections.v1.json": "67073df8687839a0013e59398501a40c39069b6f9bd4dfd34bceac8f825d8945",
}
STOCK_1A56_PROJECTION_SHA256 = {
    **STOCK_448E_PROJECTION_SHA256,
    "process_supervision/process_runner.py": "c80ddd084f59d1b7e4fde11174fde5e30c5e685d3a2453ca0fd3d25e83736cb6",
    "provider-prompt-projections.v1.json": "fb49afa295e6badc834c869e57e0745c699bd65333dc301025194ef5c5a2b921",
}
STOCK_7192_PROJECTION_SHA256 = {
    "provider_prompt.py": "70ae0b7c32c7983d4618517a4a803eb16279c33fed2bb4628e149cb3ea722cd2",
    "process_supervision/process_runner.py": "dd6bafd681a93de2e6dcbaf616fce65e7496483da0fd39ebd3528e1714d425fa",
    "invoke-codex-prompt.py": "0b085a6fd0e28a5a486c8ef25bf52d4c69123d94cc8712d63dd30deadcc5f665",
    "invoke-claude-prompt.py": "3250c9a85e36ab2e57a218688c5d7d3cfed59552c1f2bad7eb52f45370df80f3",
    "invoke-kimi-prompt.py": "480af94ce089d5a6340e92d00239a5762c9c1374375a8c12c921afdcfcaa6e47",
    "invoke-grok-prompt.py": "1f0f4f6bb03d816b3f40ff56ebe71973301d2d7104ef1d7f335b1ffa0b248559",
    "external-prompt-governance.md": "c7a59ccec7d6e46be76584a107b0a5b30b249368b4f0958cb78177962dc34b00",
    "external-role-taxonomy.v1.json": "51192eca72784dfcbc2d53596e143ea25856db9e7336031a25d89e9e4fdf85ce",
    "provider-prompt-projections.v1.json": "e662e19e632b8f1e63e76feceb472dda344259b2eb8bc656a76afbb273d70cfb",
}


def _authored_transport_path(root: Path, name: str) -> Path:
    return root / AUTHORED_TRANSPORT_SOURCES[name]


def _write_transport(root: Path, name: str, payload: bytes) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


def _copy_transport(source: Path, destination: Path, name: str) -> None:
    target = destination / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_authored_transport_path(source, name), target)


def _stock_8521_blob(name: str) -> bytes:
    source = (
        f"shared/{name}"
        if name == "provider-prompt-projections.v1.json"
        else f"scripts/{name}"
    )
    payload = subprocess.run(
        ["git", "show", f"8521b638:{source}"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    assert hashlib.sha256(payload).hexdigest() == STOCK_8521_PROJECTION_SHA256[name]
    return payload


def _remove_current_only_transport_members(
    projection: Path, prior_digests: dict[str, str]
) -> None:
    for name in TRANSPORT_FILES:
        if name not in prior_digests:
            (projection / name).unlink(missing_ok=True)


def _assert_current_only_transport_absent(
    projection: Path, prior_paths: dict[str, Path]
) -> None:
    assert all(
        not (projection / name).exists()
        for name in TRANSPORT_FILES
        if name not in prior_paths
    )


def _seed_stock_8521_transport(projection: Path) -> dict[str, Path]:
    projection.mkdir(parents=True, exist_ok=True)
    _remove_current_only_transport_members(projection, STOCK_8521_PROJECTION_SHA256)
    paths: dict[str, Path] = {}
    for name in STOCK_8521_TRANSPORT_FILES:
        path = projection / name
        path.write_bytes(_stock_8521_blob(name))
        paths[name] = path
    manifest = projection.parent / "shared" / "provider-prompt-projections.v1.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_bytes(_stock_8521_blob(manifest.name))
    paths[manifest.name] = manifest
    return paths


def _seed_stock_7872_transport(projection: Path) -> dict[str, Path]:
    projection.mkdir(parents=True, exist_ok=True)
    _remove_current_only_transport_members(projection, STOCK_7872_PROJECTION_SHA256)
    paths: dict[str, Path] = {}
    for name in STOCK_8521_TRANSPORT_FILES:
        path = projection / name
        payload = subprocess.run(
            ["git", "cat-file", "blob", f"7872d36d:{AUTHORED_TRANSPORT_SOURCES[name].as_posix()}"],
            cwd=ROOT,
            check=True,
            capture_output=True,
        ).stdout
        assert _sha(payload) == STOCK_7872_PROJECTION_SHA256[name]
        path.write_bytes(payload)
        paths[name] = path
    manifest = projection.parent / "shared" / "provider-prompt-projections.v1.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    payload = subprocess.run(
        ["git", "cat-file", "blob", "7872d36d:shared/provider-prompt-projections.v1.json"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    assert _sha(payload) == STOCK_7872_PROJECTION_SHA256[manifest.name]
    manifest.write_bytes(payload)
    paths[manifest.name] = manifest
    return paths


def _stock_8f92_blob(name: str) -> bytes:
    source = (
        AUTHORED_TRANSPORT_SOURCES[name].as_posix()
        if name in AUTHORED_TRANSPORT_SOURCES
        else "shared/provider-prompt-projections.v1.json"
    )
    payload = subprocess.run(
        ["git", "show", f"8f92dc73:{source}"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    assert _sha(payload) == STOCK_8F92_PROJECTION_SHA256[name]
    return payload


def _seed_stock_8f92_transport(projection: Path) -> dict[str, Path]:
    projection.mkdir(parents=True, exist_ok=True)
    for current_only in (
        projection / "model_routing/launch_policy.py",
        projection / "process_supervision" / "process_runner.py",
        projection / "process_supervision" / "codex_stages.py",
        *(projection / name for name in SDK_TRANSPORT_FILES),
    ):
        if current_only.exists():
            current_only.unlink()
    paths: dict[str, Path] = {}
    for name in STOCK_8F92_TRANSPORT_FILES:
        path = projection / name
        path.write_bytes(_stock_8f92_blob(name))
        paths[name] = path
    manifest = projection.parent / "shared" / "provider-prompt-projections.v1.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_bytes(_stock_8f92_blob(manifest.name))
    paths[manifest.name] = manifest
    return paths


def _seed_historical_transport(
    projection: Path,
    commit: str,
    expected: dict[str, str],
) -> dict[str, Path]:
    projection.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for name in TRANSPORT_FILES:
        path = projection / name
        if name not in expected:
            if path.exists():
                path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = subprocess.run(
            [
                "git",
                "cat-file",
                "blob",
                f"{commit}:{AUTHORED_TRANSPORT_SOURCES[name].as_posix()}",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
        ).stdout
        assert _sha(payload) == expected[name]
        path.write_bytes(payload)
        paths[name] = path
    manifest = projection.parent / "shared" / "provider-prompt-projections.v1.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    payload = subprocess.run(
        [
            "git",
            "cat-file",
            "blob",
            f"{commit}:shared/provider-prompt-projections.v1.json",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    assert _sha(payload) == expected[manifest.name]
    manifest.write_bytes(payload)
    paths[manifest.name] = manifest
    return paths


def _load_validator():
    spec = importlib.util.spec_from_file_location(
        "slice_b_provider_prompt_projection_validator", VALIDATOR_PATH
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_installer():
    spec = importlib.util.spec_from_file_location(
        "slice_b_provider_prompt_projection_installer", INSTALLER_PATH
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_PEER_LEDGER_HELPERS = (
    'scripts/agent-run-ledger.py',
    'scripts/mutate-work-item.py',
    'scripts/validate-work-item-state.py',
    'scripts/check-work-items-state.py',
    'shared/schemas/agent-runs.schema.json',
)


def _archived_815e_ledger_source(tmp_path: Path) -> Path:
    old_source = tmp_path / 'predecessor-source'
    old_source.mkdir()
    public_repository = subprocess.run(['git', '--no-optional-locks', 'rev-parse', '--show-toplevel'],
        cwd=ROOT, capture_output=True, text=True, check=True, timeout=30).stdout.strip()
    package_bytes = subprocess.run(['git', '-c', 'core.autocrlf=false', '--no-optional-locks', 'archive', '--format=tar',
        '815e9dfbc5932cc13ed1a8b01f44204e4b4d2349'], cwd=public_repository,
        capture_output=True, check=True, timeout=30).stdout
    with tarfile.open(fileobj=io.BytesIO(package_bytes), mode='r:') as package:
        assert not any(Path(member.name).parts[0] in {'.git', '.scratch', 'work-items', '.plans', '.reports'}
                       for member in package.getmembers())
        package.extractall(old_source, filter='data')
    return old_source


def test_selected_legacy_peer_materialization_does_not_admit_unsupported_upgrade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Converting links does not authorize replacement of an unowned generation."""
    old_source = _archived_815e_ledger_source(tmp_path)
    target = tmp_path / 'target'
    target.mkdir()
    arguments = ['--target', str(target), '--force', '--allow-unsafe-target', '--no-hypothesis-hook']
    seed_command = [sys.executable, '-X', 'utf8', '-B', str(old_source / 'scripts/install-claude.py'), *arguments]
    if os.name == 'nt':
        # The frozen installer predates private-thread symlink privilege
        # activation. Supply that OS prerequisite without modifying its bytes,
        # granting a missing privilege, or changing the process/system token.
        # Load the capability first, then remove its source-owned import slots
        # before loading the frozen installer and its exact dependency family.
        bootstrap = (
            "import importlib.util,sys\nfrom pathlib import Path\n"
            "current_scripts=Path(" + repr(str(ROOT / 'scripts')) + ").resolve()\n"
            "sys.path.insert(0,str(current_scripts))\n"
            "spec=importlib.util.spec_from_file_location('fixture_windows_capability'," + repr(str(INSTALLER_PATH)) + ");"
            "cap=importlib.util.module_from_spec(spec);sys.modules[spec.name]=cap;spec.loader.exec_module(cap);\n"
            "with cap._WindowsBoundNode.symlink_privilege():\n"
            "    for name,module in tuple(sys.modules.items()):\n"
            "        origin=getattr(module,'__file__',None)\n"
            "        if name != spec.name and origin and Path(origin).resolve().is_relative_to(current_scripts):\n"
            "            del sys.modules[name]\n"
            "    sys.path[0]=" + repr(str(old_source / 'scripts')) + "\n"
            "    import production_installer as frozen\n"
            "    result=frozen.install('claude'," + repr(arguments) + ")\n"
            "raise SystemExit(result)\n"
        )
        seed_command = [sys.executable, '-X', 'utf8', '-B', '-c', bootstrap]
    seeded = subprocess.run(seed_command, cwd=old_source, capture_output=True, text=True, timeout=180)
    assert seeded.returncode == 0, seeded.stdout + seeded.stderr
    peer = target / '.claude/agents'
    retained_names = _PEER_LEDGER_HELPERS
    retained = {name: ((peer / name).read_bytes(), (peer / name).stat().st_ino) for name in retained_names}
    assert _sha(retained['scripts/mutate-work-item.py'][0]) == '27960edec46770328bf34bca9290576cda4aad861234dd596ac3f05b1a0e7228'
    installer = _load_installer()
    errors = []
    render = installer._installer_failure_text

    def record_failure(error):
        errors.append(str(error))
        return render(error)

    monkeypatch.setattr(installer, '_installer_failure_text', record_failure)

    def refuse_without_effects(client):
        before = installer._InstallTransaction._observe(target)
        assert installer.install(client, arguments) == 1
        assert installer._InstallTransaction._observe(target) == before

    refuse_without_effects('codex')
    assert installer.install('claude', [*arguments, '--materialize-legacy-skills', '--apply']) == 0
    # Link conversion preserves bytes but does not yet upgrade a legacy binding.
    assert {name: ((peer / name).read_bytes(), (peer / name).stat().st_ino)
            for name in retained_names} == retained
    refuse_without_effects('codex')
    errors.clear()
    refuse_without_effects('claude')
    assert errors == ['E_ACCEPTED_PRIOR_COLLISION: accessibility-reviewer']


def test_current_ordinary_peer_uses_its_own_complete_ledger_owner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A supported ordinary Claude pair owns its ledger across a Codex-only update."""
    from test_provider_prompt_relocation import _load_owner
    from test_ledger_resource_budget import fixture as ledger_fixture
    # An elevated Windows token may create Administrators-owned directories.
    # The runner intentionally requires user-owned cwd. An elevated harness can
    # supply a fresh empty directory created by the same user without elevation.
    prepared_cwd = os.environ.get('ORCHE_TEST_LEDGER_CWD') if os.name == 'nt' else None
    decoy = Path(prepared_cwd) if prepared_cwd else tmp_path / 'decoy'
    if prepared_cwd:
        assert decoy.is_absolute() and decoy.is_dir() and not any(decoy.iterdir())
    else:
        decoy.mkdir()
    if os.name == 'nt':
        from scripts.process_supervision.process_runner import bind_cwd_identity
        bind_cwd_identity(str(decoy))  # Fail at setup, never relax production admission.
    old_source = _archived_815e_ledger_source(tmp_path)
    frozen_legacy = _load_owner(old_source / 'scripts/provider_prompt.py', 'admitted_frozen_legacy_ledger_owner')
    assert frozen_legacy.ledger_helper().samefile(old_source / 'scripts/agent-run-ledger.py')
    target = tmp_path / 'target'
    target.mkdir()
    arguments = ['--target', str(target), '--force', '--allow-unsafe-target', '--no-hypothesis-hook']
    installer = _load_installer()
    assert installer.install('claude', arguments) == 0
    peer = target / '.claude/agents'
    retained_names = _PEER_LEDGER_HELPERS
    # Only peer helper bytes are historical. The current transport and its proof
    # were created by the ordinary installer and are not modified.
    for name in retained_names:
        (peer / name).write_bytes((old_source / name).read_bytes())
    assert _sha((peer / 'scripts/mutate-work-item.py').read_bytes()) == '27960edec46770328bf34bca9290576cda4aad861234dd596ac3f05b1a0e7228'
    peer_after_migration = _tree_bytes(target / '.claude')
    retained = {name: ((peer / name).read_bytes(), (peer / name).stat().st_ino)
                for name in retained_names}
    assert installer.install('codex', arguments) == 0
    assert _tree_bytes(target / '.claude') == peer_after_migration
    assert {name: ((peer / name).read_bytes(), (peer / name).stat().st_ino)
            for name in retained_names} == retained
    canonical = target / '.claude/skills/lead'
    # The authority dependency is actually supplied by the same normal package.
    assert (canonical / 'scripts/linked_runtime_subroots.py').read_bytes() == (ROOT / 'scripts/linked_runtime_subroots.py').read_bytes()
    assert (peer / 'scripts/provider_prompt.py').read_bytes() == (ROOT / 'scripts/provider_prompt.py').read_bytes()
    source_owner = _load_owner(canonical / 'scripts/provider_prompt.py', 'canonical_ledger_seed_owner')

    def qualify_local_helper(module):
        if os.name == "nt":
            return  # Preserve real ProcessRunner/Windows qualification there.
        # This test owns installed helper selection and ledger compatibility,
        # not unavailable POSIX ProcessRunner containment. Execute the actual
        # installed helper while retaining its caller-owned before-start check.
        from types import SimpleNamespace
        def execute_helper(_runner, command, *, cwd, environment, timeout_secs, before_start):
            assert Path(command[1]).samefile(canonical / 'scripts/agent-run-ledger.py')
            before_start()
            result = subprocess.run(command, cwd=cwd, env=environment,
                                    capture_output=True, timeout=timeout_secs)
            return (SimpleNamespace(outcome="success", target_exit_code=result.returncode),
                    result.stdout, result.stderr)
        monkeypatch.setattr(module, "run_support_command", execute_helper)

    qualify_local_helper(source_owner)
    item, before = ledger_fixture(tmp_path / 'work', 4100)
    launch = ['--work-item', str(item), 'append', '--run-id', 'canonical-owner-launch',
        '--role', 'external-reviewer', '--execution-role', 'external-reviewer', '--assigned-role', 'qa-engineer',
        '--provider', 'codex', '--model', 'gpt-6.1-sol', '--effort', 'high', '--status', 'running',
        '--gate', 'none', '--event-kind', 'launch', '--scope', 'synthetic canonical owner recording',
        '--started-at', '2026-10-19T00:00:00Z', '--updated-at', '2026-10-19T00:00:00Z']
    terminal = ['--work-item', str(item), 'settle-launch', '--launch-run-id', 'canonical-owner-launch',
        '--run-id', 'canonical-owner-terminal', '--status', 'completed', '--gate', 'PASS',
        '--artifact', 'reviews/qa.md', '--evidence', 'manual-check:synthetic installed owner',
        '--terminal-class', 'external-nonauthorizing', '--authorizing', 'false',
        '--actual-execution-path', 'direct-external-cli', '--artifact-identity', 'synthetic-installed-owner',
        '--started-at', '2026-10-19T00:01:00Z', '--updated-at', '2026-10-19T00:01:00Z']
    assert source_owner.ledger_helper().samefile(canonical / 'scripts/agent-run-ledger.py')
    budget = dict(ledger_max_events=4200, ledger_max_bytes=len(before) + 400000)
    source_control = source_owner.Control(ledger=str(item), **budget)
    source_owner.prepare_ledger_admission(source_control, launch)
    options = source_owner.ledger_resource_options(source_control)
    with source_owner.ProcessRunnerV1() as runner:
        assert source_owner.run_ledger(runner, [*options, *launch])
        assert source_owner.run_ledger(runner, [*options, *terminal])
    after = (item / 'agent-runs.jsonl').read_bytes()
    assert after.startswith(before) and len(after.splitlines()) == 4102
    owner = _load_owner(peer / 'scripts/provider_prompt.py', 'updated_peer_ledger_owner')
    qualify_local_helper(owner)
    received = owner.read_back_external_terminal(owner.Control(ledger=str(item), **budget), 'codex', 'canonical-owner-launch')
    assert received is not None and received['runId'] == 'canonical-owner-terminal'
    writer = owner._ledger_owner()
    validator = writer.load_validator()
    lifecycle = validator.load_lifecycle_owner()
    assert Path(writer.__file__).samefile(canonical / 'scripts/agent-run-ledger.py')
    assert Path(validator.__file__).samefile(canonical / 'scripts/validate-work-item-state.py')
    assert Path(lifecycle.__file__).samefile(canonical / 'scripts/mutate-work-item.py')
    assert validator.AGENT_RUN_SCHEMA_PATH.samefile(canonical / 'shared/schemas/agent-runs.schema.json')
    (decoy / 'scripts').mkdir()
    marker = decoy / 'executed-decoy'
    (decoy / 'scripts/agent-run-ledger.py').write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('executed')\n", encoding='utf-8')
    monkeypatch.chdir(decoy)
    relative = os.path.relpath(item, decoy)
    relative_control = owner.Control(ledger=relative, **budget)
    with owner.ProcessRunnerV1() as runner:
        assert owner.run_ledger(runner, [*owner.ledger_resource_options(relative_control), '--work-item', relative, 'append', '--run-id', 'peer-relative-action',
            '--role', 'analyst', '--execution-role', 'internal', '--status', 'completed', '--gate', 'none',
            '--event-kind', 'standalone', '--scope', 'synthetic relative peer action',
            '--evidence', 'manual-check:synthetic peer action'])
    relative_result = owner.read_back_external_terminal(relative_control, 'codex', 'canonical-owner-launch')
    assert relative_result == received and not marker.exists()
    assert {name: ((peer / name).read_bytes(), (peer / name).stat().st_ino)
            for name in retained_names} == retained
    assert (item / 'agent-runs.jsonl').read_bytes().startswith(after)


def _receipted_predecessor(tmp_path: Path):
    installer = _load_installer()
    canonical = tmp_path / ".agents" / "skills"
    peer = tmp_path / ".claude" / "agents" / "scripts"
    peer.mkdir(parents=True)
    stage = installer._stage_canonical_lead_tree(
        ROOT, ROOT / "src.codex" / "skills" / "lead", canonical / "lead" / "scripts",
    )
    try:
        canonical.mkdir(parents=True)
        shutil.copytree(stage.path, canonical / "lead")
        for name in TRANSPORT_FILES:
            target = peer / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((stage.path / "scripts" / name).read_bytes())
        manifest_relative = Path("shared") / installer.TRANSPORT_PROJECTION_MANIFEST
        peer_manifest = peer.parent / manifest_relative
        peer_manifest.parent.mkdir(parents=True)
        old_payload = (canonical / "lead/scripts/provider_prompt.py").read_bytes() + b"\n# alternate supported generation\n"
        manifest = json.loads((stage.path / manifest_relative).read_bytes())
        manifest["packRevision"] = "alternate-supported-generation"
        manifest["files"]["provider_prompt.py"]["sha256"] = _sha(old_payload)
        encoded = (json.dumps(manifest, indent=2) + "\n").encode()
        for base in (canonical / "lead", peer.parent):
            (base / "scripts/provider_prompt.py").write_bytes(old_payload)
            (base / manifest_relative).write_bytes(encoded)
        receipt = canonical / installer._LEAD_RECEIPT_NAME
        receipt.write_bytes(installer._lead_receipt_bytes(
            installer._tree_sha256(canonical / "lead", ignore_runtime_cache=True)))
        return installer, canonical, peer, stage
    except BaseException:
        shutil.rmtree(stage.path)
        raise


@pytest.mark.parametrize("change", ("self-consistent-peer", "missing-receipt", "partial", "mixed"))
def test_general_predecessor_requires_complete_owner_binding(tmp_path: Path, change: str) -> None:
    installer, canonical, peer, desired = _receipted_predecessor(tmp_path)
    try:
        if change == "missing-receipt":
            (canonical / installer._LEAD_RECEIPT_NAME).unlink()
        elif change == "partial":
            (peer / "provider_prompt.py").unlink()
        elif change == "mixed":
            (peer / "invoke-codex-prompt.py").write_bytes(b"mixed generation\n")
        else:
            changed = (peer / "provider_prompt.py").read_bytes() + b"# foreign change\n"
            (peer / "provider_prompt.py").write_bytes(changed)
            path = peer.parent / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST
            manifest = json.loads(path.read_bytes())
            manifest["files"]["provider_prompt.py"]["sha256"] = _sha(changed)
            path.write_bytes((json.dumps(manifest) + "\n").encode())
        before = installer._InstallTransaction._observe(peer.parent)
        proof = installer._transport_predecessor(ROOT, canonical, peer)
        assert proof is None
        with pytest.raises(ValueError, match="E_TRANSPORT_PROJECTION_PARITY"):
            installer._stage_claude_transport_projection(ROOT, desired.path / "scripts", peer, predecessor=proof)
        assert installer._InstallTransaction._observe(peer.parent) == before
    finally:
        shutil.rmtree(desired.path)


def test_captured_predecessor_survives_only_same_owner_effect(tmp_path: Path) -> None:
    installer, canonical, peer, desired = _receipted_predecessor(tmp_path)
    source = tmp_path / "source-skills"
    source.mkdir()
    shutil.copytree(ROOT / "src.codex/skills/lead", source / "lead")
    try:
        plan = installer._preflight_canonical_skills(source, canonical, root=ROOT, claude_transport_root=peer)
        try:
            with installer._InstallTransaction([canonical], enabled=True) as transaction:
                owner = installer._CreateOnlyMutablePath(tmp_path, transaction, dry_run=False)
                lead = next(skill for skill in plan.skills if skill.name == "lead")
                owner.replace_exact_tree((canonical / "lead").relative_to(tmp_path), lead.installed_digest, lead.source,
                                         ignore_runtime_cache=True)
                installer._apply_canonical_skills_plan(plan, canonical, owner, root=ROOT, claude_transport_root=peer)
                installer._finalize_canonical_lead_receipt(plan, canonical, owner)
                transaction.commit()
            assert (peer / "provider_prompt.py").read_bytes() == (ROOT / "scripts/provider_prompt.py").read_bytes()
        finally:
            installer._discard_canonical_skills_plan(plan)
    finally:
        shutil.rmtree(desired.path)


@pytest.mark.parametrize("state", ("complete", "cache-retired", "foreign-bytes", "other-tree", "other-predecessor"))
def test_predecessor_content_update_requires_its_original_and_current_owner(
    tmp_path: Path, state: str,
) -> None:
    installer, canonical, peer, desired = _receipted_predecessor(tmp_path)
    source = tmp_path / "source-skills"
    source.mkdir()
    shutil.copytree(ROOT / "src.codex/skills/lead", source / "lead")
    cache = canonical / "lead/scripts/__pycache__/provider_prompt.cpython-315.pyc"
    if state == "cache-retired":
        cache.parent.mkdir(exist_ok=True)
        cache.write_bytes(b"old ordinary runtime cache")
    plan = installer._preflight_canonical_skills(source, canonical, root=ROOT, claude_transport_root=peer)
    members = ("scripts/provider_prompt.py", "shared/provider-prompt-projections.v1.json")
    lead = canonical / "lead"
    other = tmp_path / "other-lead"
    if state == "other-tree":
        shutil.copytree(lead, other)
    if state == "other-predecessor":
        # Equal bytes with another object identity cannot inherit the captured predecessor.
        leaf = lead / members[0]
        replacement = tmp_path / "replacement.py"
        replacement.write_bytes(leaf.read_bytes())
        old_identity = leaf.stat().st_ino
        os.replace(replacement, leaf)
        assert leaf.stat().st_ino != old_identity
    before = installer._InstallTransaction._observe(canonical)
    peer_before = installer._InstallTransaction._observe(peer.parent)
    try:
        paths = [canonical, other] if state == "other-tree" else [canonical]
        complete = state in {"complete", "cache-retired"}
        rollback = (nullcontext() if complete
                    else pytest.raises(RuntimeError, match="test-requested rollback"))
        with rollback, installer._InstallTransaction(paths, enabled=True) as transaction:
            owner = installer._CreateOnlyMutablePath(tmp_path, transaction, dry_run=False)
            destination = other if state == "other-tree" else lead
            identities = {relative: (destination / relative).stat().st_ino for relative in members}
            for relative in members:
                payload = (plan.stage.path / relative).read_bytes()
                transaction.transform_scalar(destination / relative, None, lambda _old, data=payload: data, owner)
            assert {relative: (destination / relative).stat().st_ino for relative in members} == identities
            if state == "cache-retired":
                owner.remove_exact_file(cache.relative_to(tmp_path), _sha(cache.read_bytes()))
            restore = {}
            if state == "foreign-bytes":
                leaf = lead / members[0]
                restore[leaf] = leaf.read_bytes()
                leaf.write_bytes(restore[leaf][:-1] + b"!")
            elif state == "other-tree":
                # A complete foreign postimage plus an unrelated owned effect is still unowned.
                for relative in members:
                    leaf = lead / relative
                    restore[leaf] = leaf.read_bytes()
                    leaf.write_bytes((plan.stage.path / relative).read_bytes())
            try:
                if complete:
                    installer._apply_canonical_skills_plan(plan, canonical, owner, root=ROOT, claude_transport_root=peer)
                    installer._finalize_canonical_lead_receipt(plan, canonical, owner)
                    transaction.commit()
                else:
                    with pytest.raises(ValueError, match="owned Lead content drift|preflight drift lead"):
                        installer._apply_canonical_skills_plan(plan, canonical, owner, root=ROOT, claude_transport_root=peer)
                    assert installer._InstallTransaction._observe(peer.parent) == peer_before
            finally:
                # Restore only this test's injected drift so the original transaction can settle.
                for leaf, payload in restore.items():
                    leaf.write_bytes(payload)
            if not complete:
                raise RuntimeError("test-requested rollback")
        if complete:
            assert (peer / "provider_prompt.py").read_bytes() == (ROOT / "scripts/provider_prompt.py").read_bytes()
            assert {relative: (lead / relative).stat().st_ino for relative in members} == identities
            if state == "cache-retired":
                assert not cache.exists()
        else:
            assert installer._InstallTransaction._observe(canonical) == before
    finally:
        installer._discard_canonical_skills_plan(plan)
        shutil.rmtree(desired.path)


@pytest.mark.skipif(os.name != "nt", reason="Windows replacement security witnesses")
@pytest.mark.parametrize("commit", (False, True))
def test_retired_file_uses_security_image_from_owned_tree_replacement(
    tmp_path: Path, commit: bool,
) -> None:
    installer = _load_installer()
    target = tmp_path / "lead"
    source = tmp_path / "source"
    target.mkdir()
    (target / "obsolete.txt").write_bytes(b"owned obsolete file\n")
    (target / "kept.txt").write_bytes(b"retained file\n")
    shutil.copytree(target, source)
    (source / "added.txt").write_bytes(b"new file forces staged tree publication\n")
    rollback = nullcontext() if commit else pytest.raises(RuntimeError, match="test-requested rollback")
    with rollback, installer._InstallTransaction([target], enabled=True) as transaction:
        before = transaction._windows_tree_security(target, installer._InstallTransaction._observe(target))
        owner = installer._CreateOnlyMutablePath(tmp_path, transaction, dry_run=False)
        owner.replace_exact_tree(Path("lead"), installer._tree_sha256(target), source)
        obsolete = target / "obsolete.txt"
        admitted = installer._admitted_mutation_image(transaction, obsolete)
        assert admitted[obsolete].security is not None
        owner.remove_exact_file(Path("lead/obsolete.txt"), _sha(b"owned obsolete file\n"))
        removal = next(effect for effect in transaction._effects if effect.path == obsolete)
        assert removal.before == admitted
        transaction.assert_effect_current(removal)
        assert not obsolete.exists()
        if commit:
            transaction.commit()
        else:
            raise RuntimeError("test-requested rollback")
    if commit:
        assert not (target / "obsolete.txt").exists()
        assert (target / "added.txt").read_bytes() == (source / "added.txt").read_bytes()
    else:
        assert installer._InstallTransaction._image_matches(target, before)


@pytest.mark.parametrize("changed", ("peer", "receipt", "stage"))
def test_predecessor_plan_rejects_deterministic_pre_effect_drift(tmp_path: Path, changed: str) -> None:
    installer, canonical, peer, desired = _receipted_predecessor(tmp_path)
    source = tmp_path / "source-skills"
    source.mkdir()
    shutil.copytree(ROOT / "src.codex/skills/lead", source / "lead")
    try:
        plan = installer._preflight_canonical_skills(source, canonical, root=ROOT, claude_transport_root=peer)
        try:
            path = {"peer": peer / "provider_prompt.py",
                    "receipt": canonical / installer._LEAD_RECEIPT_NAME,
                    "stage": plan.stage.path / "scripts/provider_prompt.py"}[changed]
            path.write_bytes(path.read_bytes() + b"\nforeign drift\n")
            before = installer._InstallTransaction._observe(canonical)
            owner = installer._CreateOnlyMutablePath(tmp_path, installer._InstallTransaction([], enabled=False), dry_run=False)
            with pytest.raises(ValueError):
                installer._apply_canonical_skills_plan(plan, canonical, owner, root=ROOT, claude_transport_root=peer)
            assert installer._InstallTransaction._observe(canonical) == before
            assert owner.transaction._effects == []
        finally:
            installer._discard_canonical_skills_plan(plan)
    finally:
        shutil.rmtree(desired.path)


def test_unsupported_required_directory_move_refuses_before_coupled_effects(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    installer, canonical, peer, desired = _receipted_predecessor(tmp_path)
    source = tmp_path / "source-skills"
    source.mkdir()
    shutil.copytree(ROOT / "src.codex/skills/lead", source / "lead")
    before = installer._InstallTransaction._observe(canonical)
    peer_before = installer._InstallTransaction._observe(peer.parent)
    attempted = []

    def unavailable(source, destination, **_kwargs):
        attempted.append((source, destination))
        return False

    monkeypatch.setattr(installer._InstallTransaction, "_native_publish_no_replace", staticmethod(unavailable))
    # The probe also accepts the separately supported descriptor-relative fallback.
    monkeypatch.setattr(os, "supports_dir_fd", os.supports_dir_fd - {os.rename})
    try:
        with pytest.raises(ValueError, match="E_ROLLBACK_RESTORE_BLOCKED_BY_IDENTITY: retained-object atomic capability"):
            installer._preflight_canonical_skills(source, canonical, root=ROOT, claude_transport_root=peer)
        assert len(attempted) == 1
        probe_source, probe_destination = attempted[0]
        probe = probe_source.parent
        assert probe.parent == canonical and probe.name.startswith(".orchestrarium-move-probe-")
        assert probe_source == probe / "source" and probe_destination == probe / "destination"
        assert not probe.exists()
        assert installer._InstallTransaction._observe(canonical) == before
        assert installer._InstallTransaction._observe(peer.parent) == peer_before
    finally:
        shutil.rmtree(desired.path)


def test_same_owner_reclaim_and_receipt_effects_preserve_predecessor_currency(tmp_path: Path) -> None:
    installer, canonical, peer, desired = _receipted_predecessor(tmp_path)
    source = tmp_path / "source-skills"
    source.mkdir()
    shutil.copytree(ROOT / "src.codex/skills/lead", source / "lead")
    obsolete = source / "lead" / "obsolete-example.txt"
    obsolete.write_bytes(b"declared obsolete example\n")
    try:
        plan = installer._preflight_canonical_skills(source, canonical, root=ROOT, claude_transport_root=peer)
        try:
            with installer._InstallTransaction([canonical], enabled=True) as transaction:
                owner = installer._CreateOnlyMutablePath(tmp_path, transaction, dry_run=False)
                lead = next(skill for skill in plan.skills if skill.name == "lead")
                owner.replace_exact_tree((canonical / "lead").relative_to(tmp_path), lead.installed_digest, lead.source,
                                         ignore_runtime_cache=True)
                reclaimed = installer._reclaim_retired(canonical, {"lead/obsolete-example.txt": _sha(obsolete.read_bytes())},
                                                      False, transaction=transaction, mutable_owner=owner)
                installer._finalize_canonical_lead_receipt(plan, canonical, owner, reclaimed)
                installer._apply_canonical_skills_plan(plan, canonical, owner, root=ROOT, claude_transport_root=peer)
                installer._finalize_canonical_lead_receipt(plan, canonical, owner, reclaimed)
                transaction.commit()
            assert (peer / "provider_prompt.py").read_bytes() == (ROOT / "scripts/provider_prompt.py").read_bytes()
            assert not (canonical / "lead/obsolete-example.txt").exists()
        finally:
            installer._discard_canonical_skills_plan(plan)
    finally:
        shutil.rmtree(desired.path)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_sdk_transport_delivery_inventory_has_one_source_identity() -> None:
    installer = _load_installer()
    validator = _load_validator()
    expected = {f"sdk_execution/{path.name}" for path in
                (ROOT / "scripts/sdk_execution").glob("*.py")}
    expected.update(("process_supervision/sdk_worker.py", "process_supervision/codex_stages.py"))
    assert expected <= set(installer.RUNTIME_HELPERS)
    assert expected <= set(installer.TRANSPORT_PROJECTION_FILES)
    assert all(installer.RUNTIME_HELPERS.count(name) == 1 for name in expected)
    assert all(installer.TRANSPORT_PROJECTION_FILES.count(name) == 1 for name in expected)
    assert tuple(installer.TRANSPORT_PROJECTION_FILES) == validator.TRANSPORT_FILES
    manifest = json.loads((ROOT / "shared/provider-prompt-projections.v1.json").read_bytes())
    assert tuple(manifest["files"]) == installer.TRANSPORT_PROJECTION_FILES
    for name in expected:
        assert manifest["files"][name] == {
            "source": f"scripts/{name}",
            "destination": f"scripts/{name}",
            "sha256": _sha((ROOT / "scripts" / name).read_bytes()),
        }


def test_sdk_transport_manifest_rejects_native_binding_before_worker(
    tmp_path: Path,
) -> None:
    validator = _load_validator()
    manifest = json.loads((ROOT / "shared/provider-prompt-projections.v1.json").read_bytes())
    files = manifest["files"]
    names = list(files)
    worker = "sdk_execution/worker.py"
    native_binding = "sdk_execution/native_binding.py"
    assert names.index(native_binding) == names.index(worker) + 1
    names.remove(native_binding)
    names.insert(names.index(worker), native_binding)
    manifest["files"] = {name: files[name] for name in names}
    path = tmp_path / "provider-prompt-projections.v1.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")

    for predecessor_only in (False, True):
        with pytest.raises(ValueError, match="complete ordered transport set"):
            validator._load_manifest(path, predecessor_only=predecessor_only)


def test_source_manifest_binds_the_generated_governance_capsule() -> None:
    """Catches a projection manifest that ships a composer without its policy input."""

    validator = _load_validator()
    result = validator.validate_source_manifest(
        ROOT / "shared" / "provider-prompt-projections.v1.json", ROOT
    )

    assert result["files"] == list(TRANSPORT_FILES)


def test_validator_rejects_provider_taxonomy_digest_literal_mismatch(
    tmp_path: Path,
) -> None:
    validator = _load_validator()
    source, canonical, claude, manifest_path = _fixture(tmp_path)
    mismatched = (
        'EXTERNAL_ROLE_TAXONOMY_SHA256 = "'
        + ("0" * 64)
        + '"\n'
        + 'EXTERNAL_GOVERNANCE_CAPSULE_SHA256 = "'
        + _sha((source / "shared" / "external-prompt-governance.md").read_bytes())
        + '"\n'
    ).encode("utf-8")
    for path in (
        source / "scripts" / "provider_prompt.py",
        canonical / "provider_prompt.py",
        claude / "provider_prompt.py",
    ):
        path.write_bytes(mismatched)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["provider_prompt.py"]["sha256"] = _sha(mismatched)
    encoded = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    manifest_path.write_bytes(encoded)
    (source / "shared" / "provider-prompt-projections.v1.json").write_bytes(encoded)

    with pytest.raises(
        validator.ProjectionParityError,
        match="E_TRANSPORT_PROJECTION_PARITY: external role taxonomy digest literal",
    ):
        validator.validate_projection_manifest(
            manifest_path,
            source,
            (("canonical", canonical), ("claude-host", claude)),
        )


def test_source_manifest_binds_approved_codex_and_claude_thin_wrappers() -> None:
    """Catches a host install that has no callable wrapper-owned prompt entrypoint."""

    manifest = json.loads(
        (ROOT / "shared" / "provider-prompt-projections.v1.json").read_text(
            encoding="utf-8"
        )
    )
    for name in ("invoke-codex-prompt.py", "invoke-claude-prompt.py"):
        assert manifest["files"][name]["source"] == f"scripts/{name}"
        assert (ROOT / "scripts" / name).is_file()


@pytest.mark.parametrize("declaration", ("stale", "missing", "computed", "duplicate", "annotated-shadow"))
def test_governance_binding_rejects_drift_even_with_rehashed_manifest(tmp_path, declaration):
    validator = _load_validator()
    source, canonical, claude, manifest_path = _fixture(tmp_path)
    module = source / "scripts" / "provider_prompt.py"
    original = module.read_text(encoding="utf-8")
    binding = next(line for line in original.splitlines(True) if line.startswith("EXTERNAL_GOVERNANCE_CAPSULE_SHA256"))
    replacement = {
        "stale": 'EXTERNAL_GOVERNANCE_CAPSULE_SHA256 = "' + "0" * 64 + '"\n',
        "missing": "",
        "computed": 'EXTERNAL_GOVERNANCE_CAPSULE_SHA256 = str("computed")\n',
        "duplicate": binding + binding,
        "annotated-shadow": binding + 'EXTERNAL_GOVERNANCE_CAPSULE_SHA256: str = "shadow"\n',
    }[declaration]
    payload = original.replace(binding, replacement).encode("utf-8")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["provider_prompt.py"]["sha256"] = _sha(payload)
    for path in (module, canonical / "provider_prompt.py", claude / "provider_prompt.py"):
        path.write_bytes(payload)
    encoded = json.dumps(manifest).encode("utf-8")
    manifest_path.write_bytes(encoded)
    (source / "shared" / manifest_path.name).write_bytes(encoded)
    for validate in (
        lambda: validator.validate_source_manifest(manifest_path, source),
        lambda: validator.validate_projection_manifest(manifest_path, source, (("canonical", canonical), ("claude-host", claude))),
    ):
        with pytest.raises(validator.ProjectionParityError, match="external governance digest literal"):
            validate()


@pytest.mark.parametrize("old,new", (
    (b"fixture remote execution rule.\n", b"modified remote execution rule.\n"),
    (b"# external-prompt-governance.md\n", b"synthetic changed policy\n"),
))
def test_governance_binding_accepts_regenerated_policy_projection(tmp_path, old, new):
    validator = _load_validator()
    source, canonical, claude, manifest_path = _fixture(tmp_path)
    spine = source / "shared" / "AGENTS.shared.md"
    old_capsule = _authored_transport_path(source, "external-prompt-governance.md").read_bytes()
    assert spine.read_bytes().count(old) == 1
    spine.write_bytes(spine.read_bytes().replace(old, new))
    with pytest.raises(validator.ProjectionParityError, match="external governance projection drift"):
        validator.validate_source_manifest(manifest_path, source)
    capsule = validator.extract_external_governance_projection(spine)
    module = source / "scripts" / "provider_prompt.py"
    payload = module.read_bytes().replace(_sha(old_capsule).encode(), _sha(capsule).encode())
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for name, raw in (("external-prompt-governance.md", capsule), ("provider_prompt.py", payload)):
        for path in (_authored_transport_path(source, name), canonical / name, claude / name):
            path.write_bytes(raw)
        manifest["files"][name]["sha256"] = _sha(raw)
    encoded = json.dumps(manifest).encode("utf-8")
    manifest_path.write_bytes(encoded)
    (source / "shared" / manifest_path.name).write_bytes(encoded)
    validator.validate_source_manifest(manifest_path, source)
    validator.validate_projection_manifest(manifest_path, source, (("canonical", canonical), ("claude-host", claude)))


def test_governance_capsule_has_shared_authored_source_and_scripts_runtime_destination() -> None:
    manifest = json.loads(
        (ROOT / "shared" / "provider-prompt-projections.v1.json").read_text(
            encoding="utf-8"
        )
    )

    capsule = manifest["files"]["external-prompt-governance.md"]
    assert capsule["source"] == "shared/external-prompt-governance.md"
    assert capsule["destination"] == "scripts/external-prompt-governance.md"


def _tree_bytes(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def _linked_global_claude(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, installer
) -> tuple[Path, Path]:
    """Seed both selected clients before exercising their paired global projections."""

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    from tests.fixtures.runtime_capabilities import codex_hook_host_env
    monkeypatch.setenv("CODEX_BIN", codex_hook_host_env(os.environ, ROOT)["CODEX_BIN"])
    assert installer.install("codex", ["--global", "--no-hypothesis-hook"]) == 0
    assert installer.install("claude", ["--global", "--no-hypothesis-hook"]) == 0
    logical = home / ".claude"
    backing = tmp_path / "linked-claude"
    backing.mkdir()
    try:
        for name in ("agents", "commands"):
            destination = backing / name
            shutil.move(str(logical / name), str(destination))
            os.symlink(destination, logical / name, target_is_directory=True)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"directory symlink unavailable: {exc}")
    return logical, backing


def _linked_global_canonical_agents(tmp_path: Path, home: Path) -> tuple[Path, Path]:
    logical = home / ".agents"
    backing_parent = tmp_path / "OneDrive - operator"
    backing_parent.mkdir()
    backing = backing_parent / "canonical-agents"
    shutil.move(str(logical), str(backing))
    try:
        os.symlink(backing, logical, target_is_directory=True)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"directory symlink unavailable: {exc}")
    return logical, backing


def _fixture(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    source = tmp_path / "source"
    canonical = tmp_path / "canonical" / "scripts"
    claude = tmp_path / "claude" / "agents" / "scripts"
    for directory in (source / "scripts", source / "shared", canonical, claude):
        directory.mkdir(parents=True)
    taxonomy_payload = (
        ROOT / "shared" / "external-role-taxonomy.v1.json"
    ).read_bytes()
    remote_rule = b"fixture remote execution rule.\n\n"
    governance_body = b"# external-prompt-governance.md\n"
    capsule = remote_rule + governance_body
    files: dict[str, dict[str, object]] = {}
    for name in TRANSPORT_FILES:
        if name == "external-role-taxonomy.v1.json":
            payload = taxonomy_payload
        elif name == "external-prompt-governance.md":
            payload = capsule
        elif name == "provider_prompt.py":
            taxonomy_digest = hashlib.sha256(taxonomy_payload).hexdigest()
            governance_digest = _sha(capsule)
            payload = (
                f'EXTERNAL_ROLE_TAXONOMY_SHA256 = "{taxonomy_digest}"\n'
                f'EXTERNAL_GOVERNANCE_CAPSULE_SHA256 = "{governance_digest}"\n'
            ).encode("utf-8")
        else:
            payload = f"# {name}\n".encode()
        for path in (
            _authored_transport_path(source, name),
            canonical / name,
            claude / name,
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
        files[name] = {
            "source": AUTHORED_TRANSPORT_SOURCES[name].as_posix(),
            "sha256": _sha(payload),
            "destination": f"scripts/{name}",
        }
    manifest = tmp_path / "provider-prompt-projections.v1.json"
    manifest_text = json.dumps(
        {
            "schemaVersion": 1,
            "packRevision": "1.x-slice-b",
            "files": files,
        },
        indent=2,
    ) + "\n"
    manifest.write_text(manifest_text, encoding="utf-8")
    shared_governance = (ROOT / "shared" / "AGENTS.shared.md").read_bytes()
    role_start = shared_governance.index(b"## Role index\n")
    role_end = shared_governance.index(b"\n## ", role_start + 1)
    role_index = shared_governance[role_start:role_end] + b"\n"
    (source / "shared" / "AGENTS.shared.md").write_bytes(
        b"## Remote execution\n\n" + remote_rule + role_index
        + b"\n## Common skills\n"
        + b"before\n"
        b"<!-- BEGIN ORCHESTRARIUM EXTERNAL GOVERNANCE V1 -->\n"
        + governance_body
        + b"<!-- END ORCHESTRARIUM EXTERNAL GOVERNANCE V1 -->\n"
        + b"after\n"
    )
    (source / "shared" / "provider-prompt-projections.v1.json").write_text(
        manifest_text, encoding="utf-8"
    )
    shutil.copyfile(
        VALIDATOR_PATH,
        source / "scripts" / "validate-provider-prompt-projections.py",
    )
    return source, canonical, claude, manifest


def _write_fixture_taxonomy(source: Path, roles: dict[str, str]) -> None:
    payload = (
        json.dumps({"schemaVersion": 1, "roles": roles}, indent=2) + "\n"
    ).encode("utf-8")
    (source / "shared" / "external-role-taxonomy.v1.json").write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    (source / "scripts" / "provider_prompt.py").write_text(
        f'EXTERNAL_ROLE_TAXONOMY_SHA256 = "{digest}"\n'
        f'EXTERNAL_GOVERNANCE_CAPSULE_SHA256 = "{_sha((source / "shared" / "external-prompt-governance.md").read_bytes())}"\n',
        encoding="utf-8"
    )


def test_external_role_taxonomy_accepts_current_34_indexed_and_35_mapped_roles(
    tmp_path: Path,
) -> None:
    validator = _load_validator()
    source, _canonical, _claude, _manifest = _fixture(tmp_path)
    taxonomy = json.loads(
        (source / "shared" / "external-role-taxonomy.v1.json").read_text(
            encoding="utf-8"
        )
    )
    role_index = (source / "shared" / "AGENTS.shared.md").read_text(
        encoding="utf-8"
    ).split("\n## Common skills", 1)[0]

    assert len(set(re.findall(r"\$([a-z][a-z0-9-]+)", role_index))) == 34
    assert len(taxonomy["roles"]) == 35
    validator._validate_external_role_taxonomy(source)


@pytest.mark.parametrize("mutation", ("missing", "extraneous"))
def test_external_role_taxonomy_rejects_role_set_drift(
    tmp_path: Path, mutation: str
) -> None:
    validator = _load_validator()
    source, _canonical, _claude, _manifest = _fixture(tmp_path)
    taxonomy_path = source / "shared" / "external-role-taxonomy.v1.json"
    roles = json.loads(taxonomy_path.read_text(encoding="utf-8"))["roles"]
    if mutation == "missing":
        del roles["scientific-software-engineer"]
    else:
        roles["synthetic-worker"] = "external-worker"
    _write_fixture_taxonomy(source, roles)

    with pytest.raises(
        validator.ProjectionParityError,
        match="E_TRANSPORT_PROJECTION_PARITY: external role taxonomy parity",
    ):
        validator._validate_external_role_taxonomy(source)


def test_external_role_taxonomy_rejects_duplicate_indexed_role(tmp_path: Path) -> None:
    validator = _load_validator()
    source, _canonical, _claude, _manifest = _fixture(tmp_path)
    governance = source / "shared" / "AGENTS.shared.md"
    text = governance.read_text(encoding="utf-8")
    text = text.replace(
        "- Implementation:",
        "- Implementation: `$scientific-software-engineer`,",
        1,
    )
    governance.write_bytes(text.encode("utf-8"))

    with pytest.raises(
        validator.ProjectionParityError,
        match="E_TRANSPORT_PROJECTION_PARITY: shared role index membership",
    ):
        validator._validate_external_role_taxonomy(source)


def test_external_role_taxonomy_reports_changed_category_label(tmp_path: Path) -> None:
    validator = _load_validator()
    source, _canonical, _claude, _manifest = _fixture(tmp_path)
    governance = source / "shared" / "AGENTS.shared.md"
    text = governance.read_text(encoding="utf-8")
    assert "- Roadmap and orchestration:" in text
    text = text.replace(
        "- Roadmap and orchestration:", "- Roadmap/orchestration:", 1
    )
    governance.write_bytes(text.encode("utf-8"))

    with pytest.raises(
        validator.ProjectionParityError,
        match="E_TRANSPORT_PROJECTION_PARITY: shared role index categories",
    ):
        validator._validate_external_role_taxonomy(source)


def _run_scoped_validator(
    scope: str, source_root: Path, install_root: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(VALIDATOR_PATH),
            "--require",
            "--scope",
            scope,
            "--source-root",
            str(source_root),
            "--install-root",
            str(install_root),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=os.environ.copy(),
    )


def test_complete_manifest_accepts_byte_identical_two_home_projections(
    tmp_path: Path,
) -> None:
    validator = _load_validator()
    source, canonical, claude, manifest = _fixture(tmp_path)
    result = validator.validate_projection_manifest(
        manifest,
        source,
        (("canonical", canonical), ("claude-host", claude)),
    )
    assert result["packRevision"] == "1.x-slice-b"
    assert result["files"] == list(TRANSPORT_FILES)
    assert result["projections"] == ["canonical", "claude-host"]


def test_project_scope_uses_its_paired_projections_without_reading_home(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A project health check must not be coupled to unrelated global bytes."""

    source, _canonical, _claude, _manifest = _fixture(tmp_path)
    project = tmp_path / "project"
    canonical = project / ".agents" / "skills" / "lead" / "scripts"
    claude = project / ".claude" / "agents" / "scripts"
    for destination in (canonical, claude):
        destination.mkdir(parents=True)
        for name in TRANSPORT_FILES:
            _copy_transport(source, destination, name)
    home = tmp_path / "poisoned-home"
    poisoned = home / ".agents" / "skills" / "lead" / "scripts" / "model_routing/launch_policy.py"
    poisoned.parent.mkdir(parents=True)
    poisoned.write_text("global drift\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("USERPROFILE", raising=False)

    result = subprocess.run(
        [
            sys.executable,
            str(VALIDATOR_PATH),
            "--require",
            "--scope",
            "project",
            "--install-root",
            str(project),
            "--source-root",
            str(source),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=os.environ.copy(),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert '"projections":["canonical","claude-host"]' in result.stdout


def test_source_scope_validates_only_the_named_source_root(tmp_path: Path) -> None:
    source, _canonical, _claude, _manifest = _fixture(tmp_path)
    result = subprocess.run(
        [
            sys.executable,
            str(VALIDATOR_PATH),
            "--require",
            "--scope",
            "source",
            "--source-root",
            str(source),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert '"projections":[]' in result.stdout


def test_source_cli_reports_unverified_exact_drift_digest_without_mutation(
    tmp_path: Path,
) -> None:
    source, canonical, claude, manifest = _fixture(tmp_path)
    name = "process_supervision/process_runner.py"
    authored = _authored_transport_path(source, name)
    changed = b"# synthetic authored change\r\n"
    authored.write_bytes(changed)
    scoped_manifest = source / "shared" / "provider-prompt-projections.v1.json"
    unchanged = {
        path: path.read_bytes()
        for path in (manifest, scoped_manifest, canonical / name, claude / name)
    }
    command = [
        str(VALIDATOR_PATH), "--require", "--scope", "source",
        "--source-root", str(source),
    ]
    result = subprocess.run(
        [sys.executable, "-B", *command, "--authoring-diagnostic"],
        capture_output=True, text=True, encoding="utf-8",
    )
    error = f"E_TRANSPORT_PROJECTION_PARITY: source/{name} digest drift"
    assert result.returncode == 1 and result.stdout == ""
    assert result.stderr.strip() == (
        f"{error}; UNVERIFIED observed source SHA-256: {_sha(changed)}"
    )
    # The Supplier build uses this ordinary source-scope invocation.
    default = subprocess.run(
        [sys.executable, "-I", "-B", "-S", *command],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert default.returncode == 1 and default.stdout == ""
    assert default.stderr.strip() == error

    validator = _load_validator()
    for validate in (
        lambda: validator.validate_source_manifest(manifest, source),
        lambda: validator.validate_projection_manifest(
            manifest, source, (("canonical", canonical), ("claude-host", claude))
        ),
    ):
        with pytest.raises(validator.ProjectionParityError) as caught:
            validate()
        assert str(caught.value) == error
    assert authored.read_bytes() == changed
    assert all(path.read_bytes() == before for path, before in unchanged.items())


def test_global_scope_uses_the_named_install_root_not_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, _canonical, _claude, _manifest = _fixture(tmp_path)
    global_root = tmp_path / "global-install"
    for destination in (
        global_root / ".agents" / "skills" / "lead" / "scripts",
        global_root / ".claude" / "agents" / "scripts",
    ):
        destination.mkdir(parents=True)
        for name in TRANSPORT_FILES:
            _copy_transport(source, destination, name)
    monkeypatch.setenv("HOME", str(tmp_path / "poisoned-home"))
    monkeypatch.delenv("USERPROFILE", raising=False)
    result = subprocess.run(
        [
            sys.executable,
            str(VALIDATOR_PATH),
            "--require",
            "--scope",
            "global",
            "--source-root",
            str(source),
            "--install-root",
            str(global_root),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=os.environ.copy(),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert '"projections":["canonical","claude-host"]' in result.stdout


def test_global_scope_accepts_installer_authorized_linked_claude_agents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer = _load_installer()
    logical, _backing = _linked_global_claude(tmp_path, monkeypatch, installer)

    result = _run_scoped_validator("global", ROOT, logical.parent)

    assert result.returncode == 0, result.stdout + result.stderr
    assert '"projections":["canonical","claude-host"]' in result.stdout


def test_global_scope_accepts_installer_authorized_linked_canonical_agents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer = _load_installer()
    logical_claude, _claude_backing = _linked_global_claude(
        tmp_path, monkeypatch, installer
    )
    _logical_agents, _agents_backing = _linked_global_canonical_agents(
        tmp_path, logical_claude.parent
    )

    result = _run_scoped_validator("global", ROOT, logical_claude.parent)

    assert result.returncode == 0, result.stdout + result.stderr
    assert '"projections":["canonical","claude-host"]' in result.stdout


def test_installed_validator_bootstraps_pinned_authority_through_linked_canonical_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer = _load_installer()
    logical_claude, _claude_backing = _linked_global_claude(
        tmp_path, monkeypatch, installer
    )
    logical_agents, agents_backing = _linked_global_canonical_agents(
        tmp_path, logical_claude.parent
    )
    installed_validator = (
        agents_backing
        / "skills"
        / "lead"
        / "scripts"
        / "validate-provider-prompt-projections.py"
    )
    shutil.copyfile(VALIDATOR_PATH, installed_validator)

    result = subprocess.run(
        [
            sys.executable,
            str(
                logical_agents
                / "skills"
                / "lead"
                / "scripts"
                / "validate-provider-prompt-projections.py"
            ),
            "--require",
            "--scope",
            "global",
            "--source-root",
            str(ROOT),
            "--install-root",
            str(logical_claude.parent),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=os.environ.copy(),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert '"projections":["canonical","claude-host"]' in result.stdout


def test_global_scope_rejects_linked_leaf_below_authorized_canonical_agents_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer = _load_installer()
    logical_claude, _claude_backing = _linked_global_claude(
        tmp_path, monkeypatch, installer
    )
    _logical_agents, agents_backing = _linked_global_canonical_agents(
        tmp_path, logical_claude.parent
    )
    policy = "model_routing/launch_policy.py"
    leaf = agents_backing / "skills" / "lead" / "scripts" / policy
    replacement = tmp_path / "linked-canonical-launch-policy.py"
    shutil.copyfile(leaf, replacement)
    leaf.unlink()
    try:
        os.symlink(replacement, leaf)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"file symlink unavailable: {exc}")

    result = _run_scoped_validator("global", ROOT, logical_claude.parent)

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith(
        "E_TRANSPORT_PROJECTION_PARITY: "
        f"canonical/{policy} linked runtime authority"
    )


def test_linked_runtime_subroots_helper_is_pinned_to_canonical_digest() -> None:
    validator = _load_validator()
    expected_digest = "a1bb740ab6ca673f2236fcab4202dc3c4cf6c0bfba9514a7db974ec82b115361"

    assert validator._LINKED_RUNTIME_SUBROOTS_SHA256 == expected_digest
    assert _sha((ROOT / "scripts" / "linked_runtime_subroots.py").read_bytes()) == expected_digest


def test_linked_runtime_subroots_digest_mismatch_rejects_before_side_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    validator = _load_validator()
    marker = tmp_path / "unexpected-side-effect.txt"
    helper = tmp_path / "linked_runtime_subroots.py"
    helper.write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('executed')\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(validator, "__file__", str(tmp_path / "validator.py"))

    with pytest.raises(
        validator.ProjectionParityError,
        match="E_TRANSPORT_PROJECTION_PARITY: Claude linked runtime authority digest drift",
    ):
        validator._linked_runtime_subroots_module()

    assert not marker.exists()


def test_linked_runtime_subroots_executes_attested_bytes_without_pathname_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    validator = _load_validator()
    helper = tmp_path / "linked_runtime_subroots.py"
    helper.write_bytes((ROOT / "scripts" / "linked_runtime_subroots.py").read_bytes())
    marker = tmp_path / "pathname-reopened.txt"
    monkeypatch.setattr(validator, "__file__", str(tmp_path / "validator.py"))
    original_read_bytes = validator._BoundOrdinaryFile.read_bytes
    retargeted = False

    def retarget_after_attested_read(bound):
        nonlocal retargeted
        payload = original_read_bytes(bound)
        if bound.path == helper:
            helper.write_text(
                f"from pathlib import Path\nPath({str(marker)!r}).write_text('reopened')\n",
                encoding="utf-8",
            )
            retargeted = True
        return payload

    monkeypatch.setattr(
        validator._BoundOrdinaryFile, "read_bytes", retarget_after_attested_read
    )
    module_name = "_orchestrarium_provider_prompt_linked_runtime_subroots"
    sys.modules.pop(module_name, None)
    try:
        module = validator._linked_runtime_subroots_module()
    finally:
        sys.modules.pop(module_name, None)

    assert retargeted is True
    assert hasattr(module, "LinkedRuntimeSubrootAuthority")
    assert not marker.exists()


def test_project_scope_rejects_linked_claude_agents_even_when_the_link_is_global_shape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer = _load_installer()
    logical, _backing = _linked_global_claude(tmp_path, monkeypatch, installer)

    result = _run_scoped_validator("project", ROOT, logical.parent)

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith("E_TRANSPORT_PROJECTION_PARITY:")


def test_linked_global_claude_authority_cannot_be_reused_for_a_wrong_projection_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    validator = _load_validator()
    installer = _load_installer()
    logical, _backing = _linked_global_claude(tmp_path, monkeypatch, installer)
    authority = validator._bind_global_claude_agents_authority(logical.parent)
    assert authority is not None

    with pytest.raises(
        validator.ProjectionParityError,
        match="E_TRANSPORT_PROJECTION_PARITY: linked Claude authority projection root",
    ):
        validator.validate_projection_manifest(
            ROOT / "shared" / "provider-prompt-projections.v1.json",
            ROOT,
            (
                ("canonical", logical.parent / ".agents" / "skills" / "lead" / "scripts"),
                ("claude-host", tmp_path / "wrong-root" / "scripts"),
            ),
            claude_agents_authority=authority,
        )


def test_global_scope_rejects_linked_leaf_below_authorized_claude_agents_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer = _load_installer()
    logical, backing = _linked_global_claude(tmp_path, monkeypatch, installer)
    leaf = backing / "agents" / "scripts" / TRANSPORT_FILES[0]
    replacement = tmp_path / "linked-provider-prompt.py"
    shutil.copyfile(leaf, replacement)
    leaf.unlink()
    try:
        os.symlink(replacement, leaf)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"file symlink unavailable: {exc}")

    result = _run_scoped_validator("global", ROOT, logical.parent)

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith("E_TRANSPORT_PROJECTION_PARITY:")


def test_global_scope_rejects_claude_agents_retarget_during_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    validator = _load_validator()
    installer = _load_installer()
    logical, backing = _linked_global_claude(tmp_path, monkeypatch, installer)
    alternate = tmp_path / "alternate-agents"
    shutil.copytree(backing / "agents", alternate)
    original = validator._validate_bound_bytes
    retargeted = False

    def retarget_after_all_handles_are_bound(bound, digest, label):
        nonlocal retargeted
        result = original(bound, digest, label)
        if label == "source/provider_prompt.py":
            (logical / "agents").unlink()
            os.symlink(alternate, logical / "agents", target_is_directory=True)
            retargeted = True
        return result

    monkeypatch.setattr(
        validator, "_validate_bound_bytes", retarget_after_all_handles_are_bound
    )

    assert validator.main(
        [
            "--require",
            "--scope",
            "global",
            "--source-root",
            str(ROOT),
            "--install-root",
            str(logical.parent),
        ]
    ) == 1
    assert retargeted is True
    assert capsys.readouterr().err.startswith("E_TRANSPORT_PROJECTION_PARITY:")


def test_bare_projection_require_is_rejected_as_ambiguous(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(VALIDATOR_PATH), "--require"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=tmp_path,
    )
    assert result.returncode == 1
    assert result.stderr.startswith("E_TRANSPORT_PROJECTION_PARITY: explicit scope is required")


def test_parent_symlink_is_rejected_before_projection_bytes_are_read(
    tmp_path: Path,
) -> None:
    """A redirected directory must not be attested as a local projection."""

    validator = _load_validator()
    source, canonical, claude, manifest = _fixture(tmp_path)
    redirected_parent = tmp_path / "redirected-canonical"
    try:
        os.symlink(canonical.parent, redirected_parent, target_is_directory=True)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"directory symlink unavailable: {exc}")

    with pytest.raises(validator.ProjectionParityError, match="E_TRANSPORT_PROJECTION_PARITY"):
        validator.validate_projection_manifest(
            manifest,
            source,
            (("canonical", redirected_parent / "scripts"), ("claude-host", claude)),
        )


@pytest.mark.parametrize("failure", ("missing", "drift", "manifest", "cross-host"))
def test_every_projection_violation_uses_one_stable_id(
    tmp_path: Path, failure: str
) -> None:
    source, canonical, claude, manifest = _fixture(tmp_path)
    if failure == "missing":
        (canonical / TRANSPORT_FILES[0]).unlink()
    elif failure == "drift":
        (claude / TRANSPORT_FILES[1]).write_text("drift\n", encoding="utf-8")
    elif failure == "manifest":
        data = json.loads(manifest.read_text(encoding="utf-8"))
        del data["files"][TRANSPORT_FILES[2]]
        manifest.write_text(json.dumps(data), encoding="utf-8")
    else:
        (claude / TRANSPORT_FILES[0]).write_text(
            "from scripts.provider_prompt import launch\n", encoding="utf-8"
        )

    result = subprocess.run(
        [
            sys.executable,
            str(VALIDATOR_PATH),
            "--require",
            "--manifest",
            str(manifest),
            "--source-root",
            str(source),
            "--projection",
            f"canonical={canonical}",
            "--projection",
            f"claude-host={claude}",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith("E_TRANSPORT_PROJECTION_PARITY:")


@pytest.mark.parametrize("generation", ("PRE_SDK_TRANSPORT_FILES", "POLICY_TRANSPORT_FILES", "PRE_POLICY_SDK_TRANSPORT_FILES", "PRE_COPILOT_TRANSPORT_FILES", "PRE_COPILOT_ENTRY_TRANSPORT_FILES", "PRE_NATIVE_BINDING_TRANSPORT_FILES", "PRE_STAGED_TRANSPORT_FILES"))
@pytest.mark.parametrize("inventory", ("exact-old", "missing-old", "partial-sdk", "reordered-old"))
def test_pre_sdk_manifest_compatibility_is_predecessor_only_and_exact(
    tmp_path: Path, inventory: str, generation: str,
) -> None:
    validator = _load_validator()
    _source, _canonical, _peer, path = _fixture(tmp_path)
    manifest = json.loads(path.read_bytes())
    names = list(getattr(validator, generation))
    if inventory == "missing-old":
        # Removing a trailing extension may exactly restore an admitted predecessor.
        names.remove("provider_prompt.py")
    elif inventory == "partial-sdk":
        # Skip the native binding on that generation to exercise a genuine hole.
        if generation == "PRE_NATIVE_BINDING_TRANSPORT_FILES":
            names.append("process_supervision/codex_stages.py")
        else:
            names.append(next(name for name in validator.TRANSPORT_FILES if name not in names))
    elif inventory == "reordered-old":
        names.reverse()
    manifest["files"] = {name: manifest["files"][name] for name in names}
    path.write_text(json.dumps(manifest), encoding="utf-8")
    # A one-member generation extension can produce the complete current set,
    # which both ordinary and compatibility loading intentionally admit.
    if tuple(names) == validator.TRANSPORT_FILES:
        assert tuple(validator._load_manifest(path)["files"]) == tuple(names)
        assert tuple(validator._load_manifest(path, predecessor_only=True)["files"]) == tuple(names)
        return
    with pytest.raises(ValueError, match="complete ordered transport set"):
        validator._load_manifest(path)
    if inventory == "exact-old":
        assert tuple(validator._load_manifest(path, predecessor_only=True)["files"]) == tuple(names)
    else:
        with pytest.raises(ValueError, match="complete ordered transport set"):
            validator._load_manifest(path, predecessor_only=True)


@pytest.mark.parametrize("generation", ("PRE_SDK_TRANSPORT_FILES", "POLICY_TRANSPORT_FILES", "PRE_POLICY_SDK_TRANSPORT_FILES", "PRE_COPILOT_TRANSPORT_FILES", "PRE_COPILOT_ENTRY_TRANSPORT_FILES", "PRE_NATIVE_BINDING_TRANSPORT_FILES", "PRE_STAGED_TRANSPORT_FILES"))
@pytest.mark.parametrize("peer_change", (None, "unexpected-sdk", "customized-old"))
def test_sdk_projection_upgrade_preserves_receipted_pre_sdk_generation(
    tmp_path: Path, peer_change: str | None, generation: str,
) -> None:
    installer = _load_installer()
    source, canonical_stage, peer, manifest_path = _fixture(tmp_path)
    canonical = tmp_path / "installed/skills"
    lead = canonical / "lead"
    old_names = getattr(_load_validator(), generation)
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"] = {name: manifest["files"][name] for name in old_names}
    payload = (json.dumps(manifest, indent=2) + "\n").encode()
    for name in old_names:
        _write_transport(lead / "scripts", name, (canonical_stage / name).read_bytes())
    for name in set(TRANSPORT_FILES) - set(old_names):
        (peer / name).unlink()
    if not any(name.startswith("sdk_execution/") for name in old_names):
        (peer / "sdk_execution").rmdir()
    if "model_routing/launch_policy.py" not in old_names:
        (peer / "model_routing").rmdir()
    for base in (lead, peer.parent):
        (base / "shared").mkdir(parents=True, exist_ok=True)
        (base / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST).write_bytes(payload)
    (canonical / installer._LEAD_RECEIPT_NAME).write_bytes(installer._lead_receipt_bytes(
        installer._tree_sha256(lead, ignore_runtime_cache=True)))
    if peer_change == "unexpected-sdk":
        _write_transport(peer, next(name for name in TRANSPORT_FILES if name not in old_names), b"unowned introduced member")
    elif peer_change == "customized-old":
        (peer / "provider_prompt.py").write_bytes(b"operator customization")
    predecessor = installer._transport_predecessor(source, canonical, peer)
    if peer_change is not None:
        before = {path: path.read_bytes() for path in peer.parent.rglob("*") if path.is_file()}
        with pytest.raises(ValueError, match="atomic projection state"):
            installer._stage_claude_transport_projection(
                source, canonical_stage, peer, predecessor=predecessor)
        assert {path: path.read_bytes() for path in peer.parent.rglob("*") if path.is_file()} == before
        return
    assert predecessor is not None
    stage = installer._stage_claude_transport_projection(
        source, canonical_stage, peer, predecessor=predecessor)
    assert {name for name, _ in stage.pending_files} == set(TRANSPORT_FILES) - set(old_names)
    before = {path: path.read_bytes() for path in peer.parent.rglob("*") if path.is_file()}
    paths = [peer / name for name in TRANSPORT_FILES]
    paths.append(peer.parent / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST)
    transaction = installer._InstallTransaction(paths, enabled=True, copy_paths=tuple(paths))
    with pytest.raises(RuntimeError, match="after upgrade"):
        with transaction:
            owner = installer._CreateOnlyMutablePath(tmp_path, transaction, dry_run=False)
            installer._apply_claude_transport_projection(stage, peer, owner)
            installer._validate_committed_transport_projection(source, stage, canonical_stage, peer)
            raise RuntimeError("after upgrade")
    assert {path: path.read_bytes() for path in peer.parent.rglob("*") if path.is_file()} == before


@pytest.mark.parametrize("commit", (False, True))
def test_sdk_projection_uses_existing_transaction_and_preserves_neighbors(
    tmp_path: Path, commit: bool,
) -> None:
    installer = _load_installer()
    source, canonical, claude, manifest = _fixture(tmp_path)
    for name in TRANSPORT_FILES:
        (claude / name).unlink()
    sentinel = claude / "sdk_execution/operator-local.txt"
    sentinel.parent.mkdir(parents=True, exist_ok=True)
    sentinel.write_bytes(b"operator-owned")
    stage = installer._stage_claude_transport_projection(source, canonical, claude)
    paths = [claude / name for name in TRANSPORT_FILES]
    paths.append(claude.parent / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST)
    transaction = installer._InstallTransaction(paths, enabled=True, copy_paths=tuple(paths))
    def apply():
        with transaction:
            owner = installer._CreateOnlyMutablePath(tmp_path, transaction, dry_run=False)
            installer._apply_claude_transport_projection(stage, claude, owner)
            for name in TRANSPORT_FILES:
                assert (claude / name).read_bytes() == (canonical / name).read_bytes()
            installer._validate_committed_transport_projection(source, stage, canonical, claude)
            if not commit:
                raise RuntimeError("later install failure")
            transaction.commit()
    if commit:
        apply()
        assert all(path.is_file() for path in paths)
        repeated = installer._stage_claude_transport_projection(source, canonical, claude)
        assert repeated.pending_files == ()
        assert not repeated.manifest_pending
    else:
        with pytest.raises(RuntimeError, match="later install failure"):
            apply()
        assert all(not path.exists() for path in paths)
    assert sentinel.read_bytes() == b"operator-owned"


def test_claude_projection_stage_has_one_create_only_apply_path(tmp_path: Path) -> None:
    installer = _load_installer()
    source, canonical, claude, _manifest = _fixture(tmp_path)
    for name in TRANSPORT_FILES:
        (claude / name).unlink()

    class Recorder:
        anchor = tmp_path

        def __init__(self) -> None:
            self.calls: list[tuple[Path, bytes]] = []

        def create_file(self, relative: Path, payload: bytes) -> None:
            self.calls.append((relative, payload))

    recorder = Recorder()
    stage = installer._stage_claude_transport_projection(source, canonical, claude)
    installer._apply_claude_transport_projection(stage, claude, recorder)
    assert recorder.calls == [
        (
            claude.relative_to(tmp_path) / name,
            _authored_transport_path(source, name).read_bytes(),
        )
        for name in TRANSPORT_FILES
    ] + [
        (
            claude.relative_to(tmp_path).parent
            / "shared"
            / "provider-prompt-projections.v1.json",
            (source / "shared" / "provider-prompt-projections.v1.json").read_bytes(),
        )
    ]


@pytest.mark.parametrize(
    ("state", "expected_names"),
    (
        ("absent", TRANSPORT_FILES),
        ("current", ()),
    ),
)
def test_claude_transport_preflight_admits_only_atomic_projection_states(
    tmp_path: Path, state: str, expected_names: tuple[str, ...]
) -> None:
    installer = _load_installer()
    source, canonical, claude, _manifest = _fixture(tmp_path)
    for name in TRANSPORT_FILES:
        (claude / name).unlink()
    if state == "current":
        for name in TRANSPORT_FILES:
            _write_transport(claude, name, _authored_transport_path(source, name).read_bytes())
        (claude.parent / "shared").mkdir(parents=True)
        (claude.parent / "shared" / "provider-prompt-projections.v1.json").write_bytes(
            (source / "shared" / "provider-prompt-projections.v1.json").read_bytes()
        )
    staged = installer._stage_claude_transport_projection(source, canonical, claude)
    assert tuple(name for name, _payload in staged.pending_files) == expected_names


def _current_canonical_with_stock_8521_projection(
    tmp_path: Path,
) -> tuple[Path, Path, dict[str, Path]]:
    canonical = tmp_path / "canonical" / "scripts"
    projection = tmp_path / "claude" / "agents" / "scripts"
    canonical.mkdir(parents=True)
    for name in TRANSPORT_FILES:
        _write_transport(canonical, name, _authored_transport_path(ROOT, name).read_bytes())
    paths = _seed_stock_8521_transport(projection)
    return canonical, projection, paths


def _current_canonical_with_stock_8f92_projection(
    tmp_path: Path,
) -> tuple[Path, Path, dict[str, Path]]:
    canonical = tmp_path / "canonical" / "scripts"
    projection = tmp_path / "claude" / "agents" / "scripts"
    canonical.mkdir(parents=True)
    for name in TRANSPORT_FILES:
        _write_transport(canonical, name, _authored_transport_path(ROOT, name).read_bytes())
    paths = _seed_stock_8f92_transport(projection)
    return canonical, projection, paths


def _current_canonical_with_historical_projection(
    tmp_path: Path,
    commit: str,
    expected: dict[str, str],
) -> tuple[Path, Path, dict[str, Path]]:
    source, canonical, projection, _manifest = _fixture(tmp_path)
    for name in TRANSPORT_FILES:
        payload = _authored_transport_path(ROOT, name).read_bytes()
        _write_transport(canonical, name, payload)
        _write_transport(source, AUTHORED_TRANSPORT_SOURCES[name].as_posix(), payload)
    (source / "shared" / "AGENTS.shared.md").write_bytes(
        (ROOT / "shared" / "AGENTS.shared.md").read_bytes()
    )
    manifest_path = source / "shared" / "provider-prompt-projections.v1.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for name in TRANSPORT_FILES:
        manifest["files"][name]["sha256"] = _sha(
            _authored_transport_path(ROOT, name).read_bytes()
        )
    manifest_path.write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    paths = _seed_historical_transport(projection, commit, expected)
    return source, canonical, paths


def test_recovery_wording_upgrades_exact_previous_main_projection(tmp_path: Path) -> None:
    installer = _load_installer()
    commit = "14a4e74a"
    expected = dict(installer.ACCEPTED_CLAUDE_TRANSPORT_PROJECTION_PRIORS[commit])
    source, canonical, _ = _current_canonical_with_historical_projection(tmp_path, commit, expected)
    projection = tmp_path / "claude" / "agents" / "scripts"
    staged = installer._stage_claude_transport_projection(source, canonical, projection)
    assert staged.accepted_prior_set == commit
    assert {name for name, _ in staged.pending_files} == {
        name for name in TRANSPORT_FILES
        if expected.get(name) != _sha(_authored_transport_path(source, name).read_bytes())
    }
    assert staged.manifest_pending



def _receiving_transport_order(installer) -> tuple[str, ...]:
    """Keep the fixture's authored membership independent of application order."""
    order = installer.TRANSPORT_PROJECTION_FILES
    assert len(order) == len(TRANSPORT_FILES)
    assert set(order) == set(TRANSPORT_FILES)
    return order


def test_exact_8f92_transport_set_is_one_atomic_prior_plan(tmp_path: Path) -> None:
    installer = _load_installer()
    canonical, projection, paths = _current_canonical_with_stock_8f92_projection(
        tmp_path
    )

    before = {
        name: (path.read_bytes(), installer._CreateOnlyMutablePath._identity(path))
        for name, path in paths.items()
    }
    staged = installer._stage_claude_transport_projection(ROOT, canonical, projection)

    assert staged.accepted_prior_set == "8f92dc73"
    assert (
        *(name for name, _payload in staged.pending_files),
        "provider-prompt-projections.v1.json",
    ) == _expected_transport_changes(STOCK_8F92_PROJECTION_SHA256)
    assert staged.manifest_pending is True
    assert {
        witness.path.name: witness.sha256
        for witness in staged.witnesses
        if witness.state == "regular"
    } == STOCK_8F92_PROJECTION_SHA256
    assert {
        name: (path.read_bytes(), installer._CreateOnlyMutablePath._identity(path))
        for name, path in paths.items()
    } == before
    _assert_current_only_transport_absent(projection, paths)


@pytest.mark.parametrize(
    ("commit", "expected"),
    (
        ("d1309ee5", STOCK_D130_PROJECTION_SHA256),
        ("f87414e7", STOCK_F874_PROJECTION_SHA256),
        ("9a637574", STOCK_9A63_PROJECTION_SHA256),
        ("448e8c5a", STOCK_448E_PROJECTION_SHA256),
        ("1a56f81f", STOCK_1A56_PROJECTION_SHA256),
        ("7192c914", STOCK_7192_PROJECTION_SHA256),
    ),
)
def test_exact_published_transport_set_is_one_atomic_prior_plan(
    tmp_path: Path,
    commit: str,
    expected: dict[str, str],
) -> None:
    installer = _load_installer()
    source, canonical, paths = _current_canonical_with_historical_projection(
        tmp_path,
        commit,
        expected,
    )
    projection = tmp_path / "claude" / "agents" / "scripts"

    staged = installer._stage_claude_transport_projection(
        source,
        canonical,
        projection,
    )

    assert staged.accepted_prior_set == commit
    # In all six archives each current member is either new or has different bytes.
    assert staged.pending_files == tuple(
        (name, _authored_transport_path(source, name).read_bytes())
        for name in TRANSPORT_FILES
    )
    assert staged.manifest_pending is True
    observed = {
        (
            witness.path.relative_to(projection).as_posix()
            if witness.path.is_relative_to(projection)
            else witness.path.name
        ): witness.sha256
        for witness in staged.witnesses
        if witness.state == "regular"
    }
    assert observed == expected
    assert set(paths) == set(expected)


@pytest.mark.parametrize(
    ("commit", "expected"),
    (
        ("d1309ee5", STOCK_D130_PROJECTION_SHA256),
        ("f87414e7", STOCK_F874_PROJECTION_SHA256),
        ("9a637574", STOCK_9A63_PROJECTION_SHA256),
        ("1a56f81f", STOCK_1A56_PROJECTION_SHA256),
        ("7192c914", STOCK_7192_PROJECTION_SHA256),
    ),
)
def test_published_transport_prior_rejects_a_customized_member(
    tmp_path: Path,
    commit: str,
    expected: dict[str, str],
) -> None:
    installer = _load_installer()
    source, canonical, paths = _current_canonical_with_historical_projection(
        tmp_path,
        commit,
        expected,
    )
    projection = tmp_path / "claude" / "agents" / "scripts"
    paths["provider_prompt.py"].write_bytes(
        paths["provider_prompt.py"].read_bytes() + b"custom drift\n"
    )

    with pytest.raises(
        ValueError,
        match="E_TRANSPORT_PROJECTION_PARITY: atomic projection state",
    ):
        installer._stage_claude_transport_projection(
            source,
            canonical,
            projection,
        )


@pytest.mark.parametrize(
    ("commit", "expected"),
    (
        ("448e8c5a", STOCK_448E_PROJECTION_SHA256),
        ("1a56f81f", STOCK_1A56_PROJECTION_SHA256),
        ("7192c914", STOCK_7192_PROJECTION_SHA256),
    ),
)
def test_immediate_prior_rejects_same_size_one_byte_member_flip(
    tmp_path: Path, commit: str, expected: dict[str, str],
) -> None:
    installer = _load_installer()
    source, canonical, paths = _current_canonical_with_historical_projection(
        tmp_path,
        commit,
        expected,
    )
    projection = tmp_path / "claude" / "agents" / "scripts"
    path = paths["provider_prompt.py"]
    original = path.read_bytes()
    changed = bytearray(original)
    changed[len(changed) // 2] ^= 0x01
    assert len(changed) == len(original)
    assert bytes(changed) != original
    path.write_bytes(changed)

    with pytest.raises(
        ValueError,
        match="E_TRANSPORT_PROJECTION_PARITY: atomic projection state",
    ):
        installer._stage_claude_transport_projection(
            source,
            canonical,
            projection,
        )


@pytest.mark.parametrize(
    ("commit", "expected"),
    (
        ("d1309ee5", STOCK_D130_PROJECTION_SHA256),
        ("f87414e7", STOCK_F874_PROJECTION_SHA256),
        ("9a637574", STOCK_9A63_PROJECTION_SHA256),
        ("448e8c5a", STOCK_448E_PROJECTION_SHA256),
        ("1a56f81f", STOCK_1A56_PROJECTION_SHA256),
        ("7192c914", STOCK_7192_PROJECTION_SHA256),
    ),
)
def test_published_transport_migration_failure_restores_bytes_and_identities(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    commit: str,
    expected: dict[str, str],
) -> None:
    installer = _load_installer()
    target = tmp_path / "target"
    target.mkdir()
    args = [
        "--target",
        str(target),
        "--force",
        "--allow-unsafe-target",
        "--no-hypothesis-hook",
    ]
    assert installer.install("claude", args) == 0
    projection = target / ".claude" / "agents" / "scripts"
    paths = _seed_historical_transport(projection, commit, expected)
    before = {
        name: (
            path.read_bytes(),
            installer._CreateOnlyMutablePath._identity(path),
        )
        for name, path in paths.items()
    }
    before_tree = _tree_bytes(projection.parent)
    original = installer._CreateOnlyMutablePath.migrate_exact_file
    calls = 0

    def fail_after_second_migration(self, relative, expected_digest, payload):
        nonlocal calls
        result = original(self, relative, expected_digest, payload)
        calls += 1
        if calls == 2:
            raise RuntimeError("injected published transport migration failure")
        return result

    monkeypatch.setattr(
        installer._CreateOnlyMutablePath,
        "migrate_exact_file",
        fail_after_second_migration,
    )

    assert installer.install("claude", args) == 1
    assert calls == 2
    assert {
        name: (
            path.read_bytes(),
            installer._CreateOnlyMutablePath._identity(path),
        )
        for name, path in paths.items()
    } == before
    assert _tree_bytes(projection.parent) == before_tree
    assert not tuple(projection.parent.rglob("*.prior"))


@pytest.mark.parametrize("mode", ("clean", "mixed", "drift"))
def test_immediate_448e_prior_applies_only_changed_transport_members_and_manifest(
    tmp_path: Path, mode: str,
) -> None:
    installer = _load_installer()
    source, canonical, _paths = _current_canonical_with_historical_projection(
        tmp_path, "448e8c5a", STOCK_448E_PROJECTION_SHA256,
    )
    projection = tmp_path / "claude" / "agents" / "scripts"
    policy = "model_routing/launch_policy.py"
    policy_bytes = _authored_transport_path(source, policy).read_bytes()
    path = projection / policy
    assert not path.exists()

    def add_new_member() -> None:
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(policy_bytes)

    if mode == "mixed":
        add_new_member()
        before = _tree_bytes(projection.parent)
        with pytest.raises(ValueError, match="E_TRANSPORT_PROJECTION_PARITY: atomic projection state"):
            installer._stage_claude_transport_projection(source, canonical, projection)
        assert _tree_bytes(projection.parent) == before
        return

    staged = installer._stage_claude_transport_projection(source, canonical, projection)

    class MigrationSpy:
        anchor = projection.parent

        def __init__(self) -> None:
            self.calls: list[tuple[str, str, str | None, bytes]] = []

        def migrate_exact_file(self, relative: Path, expected_digest: str, payload: bytes) -> None:
            self.calls.append(("migrate", relative.as_posix(), expected_digest, payload))

        def create_file(self, relative: Path, payload: bytes) -> None:
            self.calls.append(("create", relative.as_posix(), None, payload))

        def replace_exact_file(self, *_args, **_kwargs) -> None:
            raise AssertionError("immediate prior attempted legacy replacement")

    owner = MigrationSpy()
    if mode == "drift":
        add_new_member()
        before = _tree_bytes(projection.parent)
        with pytest.raises(ValueError, match="E_TRANSPORT_PROJECTION_PARITY: preflight drift"):
            installer._apply_claude_transport_projection(staged, projection, owner)
        assert owner.calls == []
        assert _tree_bytes(projection.parent) == before
        return

    installer._apply_claude_transport_projection(staged, projection, owner)
    expected_calls = []
    for name in TRANSPORT_FILES:
        payload = _authored_transport_path(source, name).read_bytes()
        prior = STOCK_448E_PROJECTION_SHA256.get(name)
        if prior is None:
            expected_calls.append(("create", f"scripts/{name}", None, payload))
        elif hashlib.sha256(payload).hexdigest() != prior:
            expected_calls.append(("migrate", f"scripts/{name}", prior, payload))
    expected_calls.append((
        "migrate", "shared/provider-prompt-projections.v1.json",
        STOCK_448E_PROJECTION_SHA256["provider-prompt-projections.v1.json"],
        (source / "shared/provider-prompt-projections.v1.json").read_bytes(),
    ))
    assert owner.calls == expected_calls


@pytest.mark.parametrize("name", tuple(STOCK_8F92_PROJECTION_SHA256))
def test_8f92_transport_prior_rejects_every_non_exact_member(
    tmp_path: Path,
    name: str,
) -> None:
    installer = _load_installer()
    canonical, projection, paths = _current_canonical_with_stock_8f92_projection(
        tmp_path
    )
    paths[name].write_bytes(paths[name].read_bytes() + b"custom drift\n")

    with pytest.raises(
        ValueError, match="E_TRANSPORT_PROJECTION_PARITY: atomic projection state"
    ):
        installer._stage_claude_transport_projection(ROOT, canonical, projection)


def _current_transport_payload(name: str) -> bytes:
    if name == "provider-prompt-projections.v1.json":
        return (ROOT / "shared" / name).read_bytes()
    return _authored_transport_path(ROOT, name).read_bytes()


def _expected_transport_changes(prior_digests: dict[str, str]) -> tuple[str, ...]:
    return tuple(
        name
        for name in (*TRANSPORT_FILES, "provider-prompt-projections.v1.json")
        if prior_digests.get(name) != _sha(_current_transport_payload(name))
    )


def test_exact_8521_transport_set_is_one_atomic_prior_plan(tmp_path: Path) -> None:
    installer = _load_installer()
    canonical, projection, _paths = _current_canonical_with_stock_8521_projection(
        tmp_path
    )

    staged = installer._stage_claude_transport_projection(ROOT, canonical, projection)

    assert staged.accepted_prior_set == "8521b638"
    assert (
        *(name for name, _payload in staged.pending_files),
        "provider-prompt-projections.v1.json",
    ) == _expected_transport_changes(STOCK_8521_PROJECTION_SHA256)
    assert staged.manifest_pending is True
    assert {
        witness.path.name: witness.sha256
        for witness in staged.witnesses
        if witness.state == "regular"
    } == STOCK_8521_PROJECTION_SHA256


def test_exact_7872_transport_set_is_one_atomic_prior_plan(
    tmp_path: Path,
) -> None:
    installer = _load_installer()
    canonical = tmp_path / "canonical" / "scripts"
    projection = tmp_path / "claude" / "agents" / "scripts"
    canonical.mkdir(parents=True)
    for name in TRANSPORT_FILES:
        _write_transport(canonical, name, _authored_transport_path(ROOT, name).read_bytes())
    _seed_stock_7872_transport(projection)

    staged = installer._stage_claude_transport_projection(ROOT, canonical, projection)

    assert staged.accepted_prior_set == "7872d36d"
    assert (
        *(name for name, _payload in staged.pending_files),
        "provider-prompt-projections.v1.json",
    ) == _expected_transport_changes(STOCK_7872_PROJECTION_SHA256)
    assert staged.manifest_pending is True
    assert {
        witness.path.name: witness.sha256
        for witness in staged.witnesses
        if witness.state == "regular"
    } == STOCK_7872_PROJECTION_SHA256


def test_exact_7872_migration_failure_restores_prior_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer = _load_installer()
    target = tmp_path / "target"
    target.mkdir()
    args = [
        "--target",
        str(target),
        "--force",
        "--allow-unsafe-target",
        "--no-hypothesis-hook",
    ]
    assert installer.install("claude", args) == 0
    projection = target / ".claude" / "agents" / "scripts"
    paths = _seed_stock_7872_transport(projection)
    before = {name: path.read_bytes() for name, path in paths.items()}
    original = installer._CreateOnlyMutablePath.migrate_exact_file
    calls = 0

    def fail_first(self, relative, expected_digest, payload):
        nonlocal calls
        result = original(self, relative, expected_digest, payload)
        calls += 1
        if calls == 1:
            raise RuntimeError("injected 7872 migration failure")
        return result

    monkeypatch.setattr(
        installer._CreateOnlyMutablePath, "migrate_exact_file", fail_first
    )

    assert installer.install("claude", args) == 1
    assert calls == 1
    assert {name: path.read_bytes() for name, path in paths.items()} == before
    _assert_current_only_transport_absent(projection, paths)


@pytest.mark.parametrize("name", tuple(STOCK_8521_PROJECTION_SHA256))
@pytest.mark.parametrize("mutation", ("drift", "missing", "type"))
def test_8521_transport_prior_rejects_every_non_exact_member(
    tmp_path: Path, name: str, mutation: str
) -> None:
    installer = _load_installer()
    canonical, projection, paths = _current_canonical_with_stock_8521_projection(
        tmp_path
    )
    path = paths[name]
    if mutation == "drift":
        path.write_bytes(path.read_bytes() + b"custom drift\n")
    elif mutation == "missing":
        path.unlink()
    else:
        path.unlink()
        path.mkdir()

    with pytest.raises(
        ValueError, match="E_TRANSPORT_PROJECTION_PARITY: atomic projection state"
    ):
        installer._stage_claude_transport_projection(ROOT, canonical, projection)


@pytest.mark.parametrize("name", tuple(STOCK_8521_PROJECTION_SHA256))
def test_8521_transport_prior_rejects_every_linked_member(
    tmp_path: Path, name: str
) -> None:
    installer = _load_installer()
    canonical, projection, paths = _current_canonical_with_stock_8521_projection(
        tmp_path
    )
    path = paths[name]
    backing = tmp_path / f"{name}.backing"
    backing.write_bytes(path.read_bytes())
    path.unlink()
    try:
        path.symlink_to(backing)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"file symlink unavailable: {exc}")

    with pytest.raises(
        ValueError, match="E_TRANSPORT_PROJECTION_PARITY: atomic projection state"
    ):
        installer._stage_claude_transport_projection(ROOT, canonical, projection)


@pytest.mark.parametrize(
    "current_member", ("provider_prompt.py", "provider-prompt-projections.v1.json")
)
def test_8521_transport_prior_rejects_mixed_old_and_current_sets(
    tmp_path: Path, current_member: str
) -> None:
    installer = _load_installer()
    canonical, projection, paths = _current_canonical_with_stock_8521_projection(
        tmp_path
    )
    current = (
        (ROOT / "shared" / current_member).read_bytes()
        if current_member == "provider-prompt-projections.v1.json"
        else _authored_transport_path(ROOT, current_member).read_bytes()
    )
    paths[current_member].write_bytes(current)

    with pytest.raises(
        ValueError, match="E_TRANSPORT_PROJECTION_PARITY: atomic projection state"
    ):
        installer._stage_claude_transport_projection(ROOT, canonical, projection)


@pytest.mark.parametrize(
    ("prior", "seed"),
    (("7872d36d", _seed_stock_7872_transport), ("8521b638", _seed_stock_8521_transport)),
)
def test_transport_prior_rejects_current_only_launch_policy(
    tmp_path: Path, prior: str, seed
) -> None:
    installer = _load_installer()
    canonical = tmp_path / "canonical" / "scripts"
    projection = tmp_path / "claude" / "agents" / "scripts"
    for name in TRANSPORT_FILES:
        _write_transport(canonical, name, _current_transport_payload(name))
    seed(projection)
    assert (
        installer._stage_claude_transport_projection(ROOT, canonical, projection)
        .accepted_prior_set == prior
    )

    name = "model_routing/launch_policy.py"
    _write_transport(projection, name, _current_transport_payload(name))

    with pytest.raises(
        ValueError, match="E_TRANSPORT_PROJECTION_PARITY: atomic projection state"
    ):
        installer._stage_claude_transport_projection(ROOT, canonical, projection)


def test_invalid_8521_transport_set_fails_before_transaction_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer = _load_installer()
    target = tmp_path / "target"
    target.mkdir()
    args = [
        "--target",
        str(target),
        "--force",
        "--allow-unsafe-target",
        "--no-hypothesis-hook",
    ]
    assert installer.install("claude", args) == 0
    projection = target / ".claude" / "agents" / "scripts"
    paths = _seed_stock_8521_transport(projection)
    paths["provider-prompt-projections.v1.json"].write_bytes(b"mixed manifest\n")
    entered: list[object] = []
    original_enter = installer._InstallTransaction.__enter__

    def observe_enter(transaction):
        entered.append(transaction)
        return original_enter(transaction)

    monkeypatch.setattr(installer._InstallTransaction, "__enter__", observe_enter)

    assert installer.install("claude", args) == 1
    assert entered == []


def test_8521_transport_plan_revalidates_all_witnesses_before_first_write(
    tmp_path: Path,
) -> None:
    installer = _load_installer()
    canonical, projection, paths = _current_canonical_with_stock_8521_projection(
        tmp_path
    )
    staged = installer._stage_claude_transport_projection(ROOT, canonical, projection)
    paths["invoke-codex-prompt.py"].write_bytes(b"post-preflight race\n")

    class MutationSpy:
        anchor = tmp_path
        dry_run = False

        def __init__(self) -> None:
            self.calls: list[str] = []

        def create_file(self, *_args, **_kwargs) -> None:
            self.calls.append("create_file")

        def migrate_exact_file(self, *_args, **_kwargs) -> None:
            self.calls.append("migrate_exact_file")

    owner = MutationSpy()
    with pytest.raises(
        ValueError, match="E_TRANSPORT_PROJECTION_PARITY: preflight drift"
    ):
        installer._apply_claude_transport_projection(staged, projection, owner)
    assert owner.calls == []


def _installed_target_with_stock_8521_transport(
    tmp_path: Path, installer
) -> tuple[Path, list[str], Path, dict[str, Path]]:
    target = tmp_path / "target"
    target.mkdir()
    args = [
        "--target",
        str(target),
        "--force",
        "--allow-unsafe-target",
        "--no-hypothesis-hook",
    ]
    assert installer.install("claude", args) == 0
    projection = target / ".claude" / "agents" / "scripts"
    paths = _seed_stock_8521_transport(projection)
    return target, args, projection, paths


@pytest.mark.parametrize("fail_after", (1, 2))
def test_8521_transport_replacement_failure_restores_bytes_and_identities(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fail_after: int,
) -> None:
    installer = _load_installer()
    _target, args, projection, paths = _installed_target_with_stock_8521_transport(
        tmp_path, installer
    )
    before = {
        name: (
            path.read_bytes(),
            installer._CreateOnlyMutablePath._identity(path),
        )
        for name, path in paths.items()
    }
    original = installer._CreateOnlyMutablePath.migrate_exact_file
    calls = 0

    def fail_after_migration(self, relative, expected_digest, payload):
        nonlocal calls
        result = original(self, relative, expected_digest, payload)
        calls += 1
        if calls == fail_after:
            raise RuntimeError(f"injected transport migration failure {fail_after}")
        return result

    monkeypatch.setattr(
        installer._CreateOnlyMutablePath,
        "migrate_exact_file",
        fail_after_migration,
    )

    assert installer.install("claude", args) == 1
    assert calls == fail_after
    assert {
        name: (
            path.read_bytes(),
            installer._CreateOnlyMutablePath._identity(path),
        )
        for name, path in paths.items()
    } == before
    _assert_current_only_transport_absent(projection, paths)
    assert not tuple(projection.parent.rglob("*.prior"))


def test_8521_transport_final_parity_failure_restores_original_identities(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer = _load_installer()
    _target, args, projection, paths = _installed_target_with_stock_8521_transport(
        tmp_path, installer
    )
    before = {
        name: (
            path.read_bytes(),
            installer._CreateOnlyMutablePath._identity(path),
        )
        for name, path in paths.items()
    }

    parity_calls = 0

    def reject_final_parity(*_args, **_kwargs):
        nonlocal parity_calls
        parity_calls += 1
        raise ValueError("E_TRANSPORT_PROJECTION_PARITY: injected final parity")

    monkeypatch.setattr(
        installer, "_validate_committed_transport_projection", reject_final_parity
    )

    assert installer.install("claude", args) == 1
    assert parity_calls == 1
    assert {
        name: (
            path.read_bytes(),
            installer._CreateOnlyMutablePath._identity(path),
        )
        for name, path in paths.items()
    } == before
    _assert_current_only_transport_absent(projection, paths)
    assert not tuple(projection.parent.rglob("*.prior"))


def test_8521_transport_real_install_upgrades_exact_members_then_is_noop(
    tmp_path: Path,
) -> None:
    installer = _load_installer()
    _target, args, projection, paths = _installed_target_with_stock_8521_transport(
        tmp_path, installer
    )
    before_identities = {
        name: installer._CreateOnlyMutablePath._identity(path)
        for name, path in paths.items()
    }

    assert installer.install("claude", args) == 0
    expected_changes = set(_expected_transport_changes(STOCK_8521_PROJECTION_SHA256))
    paths.update({name: projection / name for name in TRANSPORT_FILES if name not in paths})
    for name, path in paths.items():
        assert path.read_bytes() == _current_transport_payload(name)
    after_first = {
        name: (
            path.read_bytes(),
            installer._CreateOnlyMutablePath._identity(path),
        )
        for name, path in paths.items()
    }
    assert {
        name for name, prior_identity in before_identities.items()
        if after_first[name][1] != prior_identity
    } == expected_changes.intersection(before_identities)
    assert not tuple(projection.parent.rglob("*.prior"))

    assert installer.install("claude", args) == 0
    assert {
        name: (
            path.read_bytes(),
            installer._CreateOnlyMutablePath._identity(path),
        )
        for name, path in paths.items()
    } == after_first


def test_8521_transport_dry_run_reports_exact_replacements_without_mutation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    installer = _load_installer()
    _target, args, projection, paths = _installed_target_with_stock_8521_transport(
        tmp_path, installer
    )
    capsys.readouterr()
    before = {
        name: (
            path.read_bytes(),
            installer._CreateOnlyMutablePath._identity(path),
        )
        for name, path in paths.items()
    }

    assert installer.install("claude", [*args, "--dry-run"]) == 0
    output = capsys.readouterr().out
    expected_count = len(_expected_transport_changes(STOCK_8521_PROJECTION_SHA256))
    assert f"  [dry-run] transport prior 8521b638: {expected_count} replacements" in output.splitlines()
    _assert_current_only_transport_absent(projection, paths)
    assert {
        name: (
            path.read_bytes(),
            installer._CreateOnlyMutablePath._identity(path),
        )
        for name, path in paths.items()
    } == before


def test_claude_transport_preflight_accepts_only_true_e7_legacy_singleton(
    tmp_path: Path,
) -> None:
    installer = _load_installer()
    canonical = tmp_path / "canonical"
    projection = tmp_path / "claude" / "agents" / "scripts"
    canonical.mkdir(parents=True)
    projection.mkdir(parents=True)
    for name in TRANSPORT_FILES:
        _write_transport(canonical, name, _authored_transport_path(ROOT, name).read_bytes())
    legacy = subprocess.run(
        ["git", "show", "e7a691dea4f1d3cb154d338c63b274ebcd74ee4c:src.claude/agents/scripts/provider_prompt.py"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    assert hashlib.sha256(legacy).hexdigest() == installer.E7_LEGACY_PROVIDER_PROMPT_SHA256
    (projection / "provider_prompt.py").write_bytes(legacy)
    for name in ("invoke-codex-prompt.py", "invoke-claude-prompt.py"):
        (projection / name).write_bytes(_authored_transport_path(ROOT, name).read_bytes())

    staged = installer._stage_claude_transport_projection(ROOT, canonical, projection)

    assert staged.replace_legacy_singleton is True
    assert tuple(name for name, _payload in staged.pending_files) == TRANSPORT_FILES


def test_claude_transport_preflight_accepts_the_published_pre_e7_singleton(
    tmp_path: Path,
) -> None:
    """The explicitly pinned published predecessor may upgrade, nothing else may."""

    installer = _load_installer()
    canonical = tmp_path / "canonical"
    projection = tmp_path / "claude" / "agents" / "scripts"
    canonical.mkdir(parents=True)
    projection.mkdir(parents=True)
    for name in TRANSPORT_FILES:
        _write_transport(canonical, name, _authored_transport_path(ROOT, name).read_bytes())
    fixture_root = ROOT / "tests" / "fixtures" / "provider-prompt-priors" / "pre-e7"
    manifest = json.loads((fixture_root / "manifest.json").read_text(encoding="utf-8"))
    assert manifest == {
        "payload": "provider_prompt.py",
        "sha256": installer.PRE_E7_LEGACY_PROVIDER_PROMPT_SHA256,
        "sourcePath": "src.claude/agents/scripts/provider_prompt.py",
        "sourceRevision": "8b9fce435853e1988c449805786c9ce9cbf9579e",
    }
    legacy = (fixture_root / manifest["payload"]).read_bytes()
    assert hashlib.sha256(legacy).hexdigest() == installer.PRE_E7_LEGACY_PROVIDER_PROMPT_SHA256
    (projection / "provider_prompt.py").write_bytes(legacy)
    for name in ("invoke-codex-prompt.py", "invoke-claude-prompt.py"):
        (projection / name).write_bytes(_authored_transport_path(ROOT, name).read_bytes())

    staged = installer._stage_claude_transport_projection(ROOT, canonical, projection)

    assert staged.replace_legacy_singleton is True
    assert tuple(name for name, _payload in staged.pending_files) == TRANSPORT_FILES


def test_e7_six_tree_upgrade_rolls_back_after_middle_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The accepted-prior e7 tree upgrade is all-or-nothing under a mid-flight fault."""

    installer = _load_installer()
    snapshot = tmp_path / "e7-source"
    snapshot.mkdir()
    archive = subprocess.run(
        ["git", "-c", "core.autocrlf=false", "archive", "--format=tar", "e7a691dea4f1d3cb154d338c63b274ebcd74ee4c"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as package:
        package.extractall(snapshot, filter="data")
    target = tmp_path / "target"
    target.mkdir()
    seeded = subprocess.run(
        [
            sys.executable, str(snapshot / "scripts" / "install-codex.py"),
            "--target", str(target), "--force", "--allow-unsafe-target",
            "--no-hypothesis-hook",
        ],
        cwd=snapshot,
        capture_output=True,
        text=True,
    )
    assert seeded.returncode == 0, seeded.stdout + seeded.stderr
    canonical = target / ".agents" / "skills"
    before = {
        path.relative_to(canonical).as_posix(): path.read_bytes()
        for path in canonical.rglob("*") if path.is_file()
    }
    e7_current_skill_priors = {
        skill.name: installer._legacy_tree_sha256(skill, ignore_runtime_cache=True)
        for skill in canonical.iterdir()
        if skill.is_dir() and (ROOT / "src.codex" / "skills" / skill.name).is_dir()
    }
    assert installer.E7_CANONICAL_SKILL_TREE_SHA256 == e7_current_skill_priors
    for name, legacy in e7_current_skill_priors.items():
        assert installer._legacy_factory_identity_v2(name, legacy) == installer._tree_sha256(
            canonical / name, ignore_runtime_cache=True)
    # This test owns skill-tree rollback, not admission of unrelated e7 native
    # roles. Keep the e7 skill trees intact and align only role files whose e7
    # bytes have no current accepted-prior route.
    for name in (
        "analyst",
        "backend-engineer",
        "explorer",
        "knowledge-archivist",
        "planner",
        "qa-engineer",
    ):
        installed_role = target / ".codex" / "agents" / f"{name}.toml"
        old_role = snapshot / "src.codex" / "agents" / f"{name}.toml"
        current_role = ROOT / "src.codex" / "agents" / f"{name}.toml"
        assert installed_role.read_bytes() == old_role.read_bytes()
        installed_role.write_bytes(current_role.read_bytes())
    original = installer._CreateOnlyMutablePath.replace_exact_tree
    calls = 0

    def fail_after_middle(self, *args, **kwargs):
        nonlocal calls
        calls += 1
        result = original(self, *args, **kwargs)
        if calls == 3:
            raise RuntimeError("injected six-tree replacement failure")
        return result

    monkeypatch.setattr(
        installer._CreateOnlyMutablePath, "replace_exact_tree", fail_after_middle
    )
    result = installer.install(
        "codex",
        ["--target", str(target), "--force", "--allow-unsafe-target", "--no-hypothesis-hook"],
    )
    after = {
        path.relative_to(canonical).as_posix(): path.read_bytes()
        for path in canonical.rglob("*") if path.is_file()
    }
    assert result == 1
    assert calls == 3
    assert after == before

def test_e7_claude_transport_replacement_rolls_back_trees_trio_and_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A final-parity fault rolls back qualified E7 members, not a whole E7 install."""

    installer = _load_installer()
    snapshot = tmp_path / "e7-source"
    snapshot.mkdir()
    archive = subprocess.run(
        ["git", "-c", "core.autocrlf=false", "archive", "--format=tar", "e7a691dea4f1d3cb154d338c63b274ebcd74ee4c"],
        cwd=ROOT, check=True, capture_output=True,
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as package:
        package.extractall(snapshot, filter="data")
    target = tmp_path / "target"
    target.mkdir()
    args = ["--target", str(target), "--force", "--allow-unsafe-target", "--no-hypothesis-hook"]
    assert installer.install("claude", args) == 0
    canonical = target / ".claude" / "skills"
    transport = target / ".claude" / "agents" / "scripts"
    manifest = transport.parent / "shared" / "provider-prompt-projections.v1.json"

    # Isolate exact, already-qualified E7 trees and the legacy transport singleton.
    # Unrelated trees and native roles remain stock current; full E7 admission is separate.
    retained_names = ("architect", "architecture-reviewer")
    current_trees = {}
    for name in retained_names:
        installed = canonical / name
        current_trees[name] = installer._tree_sha256(installed, ignore_runtime_cache=True)
        archived = snapshot / "src.codex" / "skills" / name
        legacy = installer.E7_CANONICAL_SKILL_TREE_SHA256[name]
        assert installer._legacy_tree_sha256(archived, ignore_runtime_cache=True) == legacy
        strong = installer._legacy_factory_identity_v2(name, legacy)
        assert strong is not None and strong != current_trees[name]
        shutil.rmtree(installed)
        shutil.copytree(archived, installed)
        assert installer._tree_sha256(installed, ignore_runtime_cache=True) == strong

    launchers = {"invoke-codex-prompt.py", "invoke-claude-prompt.py"}
    for name in TRANSPORT_FILES:
        if name not in launchers:
            (transport / name).unlink()
    manifest.unlink()
    legacy_provider = (
        snapshot / "src.claude" / "agents" / "scripts" / "provider_prompt.py"
    ).read_bytes()
    assert _sha(legacy_provider) == installer.E7_LEGACY_PROVIDER_PROMPT_SHA256
    (transport / "provider_prompt.py").write_bytes(legacy_provider)

    # Seed one coherent predecessor within the fresh install's existing ownership.
    # Legacy tree entries retain the pinned factory qualification above instead of
    # claiming that the current per-member receipts describe these older bytes.
    nonlead_receipt = canonical / installer._NONLEAD_RECEIPT_NAME
    nonlead_record = json.loads(nonlead_receipt.read_bytes())
    for name in retained_names:
        assert name in nonlead_record["skills"]
        nonlead_record["skills"][name] = installer.E7_CANONICAL_SKILL_TREE_SHA256[name]
    nonlead_receipt.write_bytes(installer._nonlead_receipt_bytes(
        nonlead_record["skills"], schema=nonlead_record["schema"]))
    codec = installer._provider_ownership_module(ROOT)
    provider_receipt = target / ".claude" / installer._PROVIDER_RECEIPT_NAME
    record = codec.decode_record(provider_receipt.read_bytes(), "claude", "project")
    seeded = [nonlead_receipt, manifest, *(transport / name for name in TRANSPORT_FILES)]
    seeded.extend(path for name in retained_names for path in (canonical / name).rglob("*")
                  if path.is_file())
    for path in seeded:
        relative = path.relative_to(target).as_posix()
        assert relative in record["files"], "synthetic prior cannot add ownership"
        if path.is_file():
            record["files"][relative] = _sha(path.read_bytes())
        else:
            del record["files"][relative]
    provider_receipt.write_bytes(codec.serialize_record(record, "claude", "project"))

    def witness(path: Path):
        if not path.exists():
            return None
        return (
            installer._CreateOnlyMutablePath._identity(path),
            path.read_bytes() if path.is_file() else None,
        )

    def snapshot_effects():
        return (
            {path.relative_to(canonical): witness(path) for path in canonical.rglob("*")},
            {name: witness(transport / name) for name in TRANSPORT_FILES},
            witness(manifest),
            witness(provider_receipt),
        )

    before = snapshot_effects()
    original = installer._validate_committed_transport_projection
    parity_calls = 0

    def fail_after_transport(*args, **kwargs):
        nonlocal parity_calls
        original(*args, **kwargs)
        assert manifest.read_bytes() == _current_transport_payload(manifest.name)
        for name in TRANSPORT_FILES:
            assert (transport / name).read_bytes() == _current_transport_payload(name)
        for name in retained_names:
            assert installer._tree_sha256(
                canonical / name, ignore_runtime_cache=True
            ) == current_trees[name]
        parity_calls += 1
        raise RuntimeError("injected post-transport parity failure")

    monkeypatch.setattr(
        installer, "_validate_committed_transport_projection", fail_after_transport
    )
    assert installer.install("claude", args) == 1
    assert parity_calls == 1
    assert snapshot_effects() == before
    assert not tuple(transport.parent.rglob("*.prior"))


def test_claude_transport_preflight_rejects_mixed_state_before_apply(
    tmp_path: Path,
) -> None:
    installer = _load_installer()
    source, canonical, claude, _manifest = _fixture(tmp_path)
    for name in TRANSPORT_FILES:
        (claude / name).unlink()
    (claude / TRANSPORT_FILES[0]).write_bytes(
        _authored_transport_path(source, TRANSPORT_FILES[0]).read_bytes()
    )
    (claude / TRANSPORT_FILES[1]).write_text("drift\n", encoding="utf-8")

    with pytest.raises(ValueError, match="E_TRANSPORT_PROJECTION_PARITY"):
        installer._stage_claude_transport_projection(source, canonical, claude)


def test_canonical_preflight_rejects_late_transport_collision_before_any_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Claude collision must stop every canonical-skill write, not roll it back."""

    installer = _load_installer()
    canonical = tmp_path / ".agents" / "skills"
    claude = tmp_path / ".claude" / "agents" / "scripts"
    claude.mkdir(parents=True)

    class MutationSpy:
        anchor = tmp_path
        dry_run = False

        def __init__(self) -> None:
            self.calls: list[str] = []

        def create_tree(self, *_args, **_kwargs) -> None:
            self.calls.append("create_tree")
            raise AssertionError("canonical write before complete preflight")

        def replace_exact_tree(self, *_args, **_kwargs) -> None:
            self.calls.append("replace_exact_tree")
            raise AssertionError("canonical write before complete preflight")

        def create_file(self, *_args, **_kwargs) -> None:
            self.calls.append("create_file")
            raise AssertionError("canonical write before complete preflight")

        def replace_exact_file(self, *_args, **_kwargs) -> None:
            self.calls.append("replace_exact_file")
            raise AssertionError("canonical write before complete preflight")

    def reject_late_transport(*_args, **_kwargs):
        raise ValueError("E_TRANSPORT_PROJECTION_PARITY: atomic projection state")

    monkeypatch.setattr(
        installer, "_stage_claude_transport_projection", reject_late_transport
    )
    owner = MutationSpy()

    with pytest.raises(ValueError, match="E_TRANSPORT_PROJECTION_PARITY"):
        installer._install_canonical_skills(
            ROOT / "src.codex" / "skills",
            canonical,
            owner,
            root=ROOT,
            claude_transport_root=claude,
        )
    assert owner.calls == []


def test_immutable_canonical_plan_rejects_post_preflight_drift_before_write(
    tmp_path: Path,
) -> None:
    """Applying a retained plan must reject member drift before mutating owner calls."""

    installer = _load_installer()
    canonical = tmp_path / ".agents" / "skills"

    class MutationSpy(installer._CreateOnlyMutablePath):
        def __init__(self) -> None:
            super().__init__(tmp_path, installer._InstallTransaction([], enabled=False), dry_run=False)
            self.calls: list[str] = []

        def destination(self, relative: Path, *, allow_leaf_reparse: bool = False) -> Path:
            # Path resolution is read-only; calls records mutation attempts only.
            return self.anchor / relative

        def create_tree(self, *_args, **_kwargs) -> None:
            self.calls.append("create_tree")

        def replace_exact_tree(self, *_args, **_kwargs) -> None:
            self.calls.append("replace_exact_tree")

    plan = installer._preflight_canonical_skills(
        ROOT / "src.codex" / "skills", canonical, root=ROOT
    )
    try:
        drift = canonical / "accessibility-reviewer"
        drift.mkdir(parents=True)
        (drift / "unowned.txt").write_text("collision\n", encoding="utf-8")
        owner = MutationSpy()
        before = owner.transaction._observe(canonical)

        with pytest.raises(ValueError, match="E_ACCEPTED_PRIOR_COLLISION: preflight drift"):
            installer._apply_canonical_skills_plan(plan, canonical, owner, root=ROOT)
        assert owner.calls == []
        assert owner.transaction._effects == []
        assert owner.transaction._observe(canonical) == before
    finally:
        installer._discard_canonical_skills_plan(plan)


def test_canonical_stage_publishes_and_validates_transport_before_skill_projection(
    tmp_path: Path,
) -> None:
    installer = _load_installer()
    canonical = tmp_path / "canonical" / ".agents" / "skills"
    claude = tmp_path / "claude" / "agents" / "scripts"
    claude.mkdir(parents=True)
    transaction = installer._InstallTransaction([], enabled=False)
    owner = installer._CreateOnlyMutablePath(tmp_path, transaction, dry_run=False)

    installer._install_canonical_skills(
        ROOT / "src.codex" / "skills",
        canonical,
        owner,
        root=ROOT,
        claude_transport_root=claude,
    )

    assert not hasattr(installer, "_install_claude_transport_projections")
    for name in TRANSPORT_FILES:
        expected = _authored_transport_path(ROOT, name).read_bytes()
        assert (canonical / "lead" / "scripts" / name).read_bytes() == expected
        assert (claude / name).read_bytes() == expected
    assert (
        claude.parent / "shared" / "provider-prompt-projections.v1.json"
    ).read_bytes() == (ROOT / "shared" / "provider-prompt-projections.v1.json").read_bytes()


def test_global_claude_skill_copy_collision_preflights_before_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rejected stock upgrade preserves the selected independent skill copy."""

    installer = _load_installer()
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    assert installer.install("claude", ["--global", "--no-hypothesis-hook"]) == 0

    skills = home / ".claude" / "skills"
    assert not (home / ".agents" / "skills").exists()
    consultant = skills / "consultant" / "SKILL.md"
    consultant.write_bytes(consultant.read_bytes() + b"custom collision\n")
    before_bytes = _tree_bytes(skills)
    before_identity = installer._CreateOnlyMutablePath._identity(skills)
    entered: list[object] = []
    restored: list[object] = []
    original_enter = installer._InstallTransaction.__enter__
    original_restore = installer._InstallTransaction._restore_entry

    def observe_enter(transaction):
        entered.append(transaction)
        return original_enter(transaction)

    def observe_restore(transaction, entry):
        restored.append(entry)
        return original_restore(transaction, entry)

    monkeypatch.setattr(installer._InstallTransaction, "__enter__", observe_enter)
    monkeypatch.setattr(installer._InstallTransaction, "_restore_entry", observe_restore)

    assert installer.install("claude", ["--global", "--no-hypothesis-hook"]) == 1
    assert entered == []
    assert restored == []
    assert _tree_bytes(skills) == before_bytes
    assert installer._CreateOnlyMutablePath._identity(skills) == before_identity


def test_global_claude_declared_linked_subroots_are_bound_and_dry_run_is_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer = _load_installer()
    logical, backing = _linked_global_claude(tmp_path, monkeypatch, installer)
    before = {name: _tree_bytes(backing / name) for name in ("agents", "commands")}
    links = {name: os.readlink(logical / name) for name in before}
    ordinary_skills = _tree_bytes(logical / "skills")
    assert not (logical / "skills").is_symlink()

    observed = {}
    for name in ("agents", "commands"):
        resolved, authority = installer._resolve_global_claude_linked_subroot(
            ROOT, logical, "global", name
        )
        assert os.path.samefile(resolved, backing / name)
        assert authority is not None
        assert authority.name == name
        assert authority.logical_root == logical / name
        assert os.path.samefile(authority.resolved_root, backing / name)
        assert authority.link_chain[0][2] == links[name]
        observed[name] = authority

    assert installer.install(
        "claude", ["--global", "--dry-run", "--no-hypothesis-hook"]
    ) == 0
    assert {name: os.readlink(logical / name) for name in before} == links
    assert {name: _tree_bytes(backing / name) for name in before} == before
    for authority in observed.values():
        installer._assert_global_claude_linked_subroot_authority(ROOT, authority)

    assert _tree_bytes(logical / "skills") == ordinary_skills
    from test_legacy_obligation_migration import make_directory_link

    shutil.move(str(logical / "skills"), str(backing / "skills"))
    make_directory_link(logical / "skills", backing / "skills")
    skills = logical / "skills"
    link_before = (skills.lstat().st_ino, os.readlink(skills))
    receipt = logical / ".orche-install.v1.json"
    receipt_before = receipt.read_bytes()
    receipt_identity = receipt.stat().st_ino
    assert skills.samefile(backing / "skills")
    assert installer.install("claude", ["--global", "--dry-run", "--no-hypothesis-hook"]) == 0
    assert (skills.lstat().st_ino, os.readlink(skills)) == link_before
    assert skills.samefile(backing / "skills")
    assert receipt.read_bytes() == receipt_before
    assert _tree_bytes(backing / "skills") == ordinary_skills
    assert {name: _tree_bytes(backing / name) for name in before} == before

    assert installer.install("claude", ["--global", "--no-hypothesis-hook"]) == 0
    assert (skills.lstat().st_ino, os.readlink(skills)) == link_before
    assert receipt.read_bytes() == receipt_before
    assert receipt.stat().st_ino == receipt_identity
    assert _tree_bytes(backing / "skills") == ordinary_skills

    # A logical v1 receipt is not historical authority over a linked store.
    assert installer.install("claude", ["--global", "--uninstall"]) == 1
    assert _tree_bytes(backing / "skills") == ordinary_skills
    assert receipt.stat().st_ino == receipt_identity
    assert (skills.lstat().st_ino, os.readlink(skills)) == link_before
    assert {name: os.readlink(logical / name) for name in before} == links


@pytest.mark.parametrize("subroot", ["agents", "commands", "skills"])
def test_global_claude_payload_link_cannot_reuse_codex_storage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    subroot: str,
) -> None:
    from test_legacy_obligation_migration import make_directory_link

    installer = _load_installer()
    home = tmp_path / "home"
    peer = home / ".agents" / "skills"
    linked = home / ".claude" / subroot
    make_directory_link(linked, peer)
    marker = peer / "user-owned.txt"
    marker.write_bytes(b"keep the other client's data\n")
    before = (linked.lstat().st_ino, os.readlink(linked), marker.stat().st_ino, _tree_bytes(peer))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for flags in (["--dry-run"], []):
        assert installer.install("claude", ["--global", "--no-hypothesis-hook", *flags]) == 1
        assert "E_SHARED_LAYOUT_MIGRATION_REQUIRED" in capsys.readouterr().err
        assert (linked.lstat().st_ino, os.readlink(linked), marker.stat().st_ino, _tree_bytes(peer)) == before
        assert not (home / ".claude" / ".orche-install.v1.json").exists()


def test_linked_claude_subroot_is_rejected_outside_global_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer = _load_installer()
    logical, _backing = _linked_global_claude(tmp_path, monkeypatch, installer)

    with pytest.raises(ValueError, match="E_MUTABLE_PATH_REPARSE"):
        installer._resolve_global_claude_linked_subroot(ROOT, logical, "target", "agents")


def test_linked_claude_subroot_retarget_fails_before_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer = _load_installer()
    logical, backing = _linked_global_claude(tmp_path, monkeypatch, installer)
    _resolved, authority = installer._resolve_global_claude_linked_subroot(
        ROOT, logical, "global", "agents"
    )
    assert authority is not None
    alternate = tmp_path / "alternate-agents"
    shutil.copytree(backing / "agents", alternate)
    (logical / "agents").unlink()
    os.symlink(alternate, logical / "agents", target_is_directory=True)

    with pytest.raises(ValueError, match="E_MUTABLE_PATH_IDENTITY_CHANGED"):
        installer._assert_global_claude_linked_subroot_authority(ROOT, authority)


def test_linked_claude_subroot_rollback_restores_resolved_agent_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installer = _load_installer()
    logical, backing = _linked_global_claude(tmp_path, monkeypatch, installer)
    marker = backing / "agents" / "consultant.md"
    original = marker.read_bytes()
    marker.write_bytes(b"custom linked agent before transaction\n")
    marker_identity = installer._CreateOnlyMutablePath._identity(marker)
    links = {name: os.readlink(logical / name) for name in ("agents", "commands")}
    sync_tree = installer._sync_tree
    injected = []

    def fail_after_commands(source: Path, target: Path, dry_run: bool, **kwargs) -> None:
        sync_tree(source, target, dry_run, **kwargs)
        if source.name == "commands":
            assert marker.read_bytes() == original
            injected.append(source.name)
            raise RuntimeError("injected linked-subroot failure")

    monkeypatch.setattr(installer, "_sync_tree", fail_after_commands)
    assert installer.install("claude", [
        "--global", "--no-hypothesis-hook", "--replace-claude-instruction",
        "agents/consultant.md=" + _sha(marker.read_bytes()),
    ]) == 1
    assert injected == ["commands"]
    assert marker.read_bytes() == b"custom linked agent before transaction\n"
    assert installer._CreateOnlyMutablePath._identity(marker) == marker_identity
    assert original != marker.read_bytes()
    assert {name: os.readlink(logical / name) for name in links} == links


def test_only_exact_historical_claude_skill_tree_may_migrate_to_projection(
    tmp_path: Path,
) -> None:
    installer = _load_installer()
    canonical_source = tmp_path / "canonical-source"
    historical_source = tmp_path / "historical-source"
    canonical_target = tmp_path / "canonical-target"
    projection_root = tmp_path / "claude-skills"
    for root, payload in (
        (canonical_source, b"canonical\n"),
        (historical_source, b"historical\n"),
        (canonical_target, b"canonical\n"),
        (projection_root, b"historical\n"),
    ):
        leaf = root / "analyst"
        leaf.mkdir(parents=True)
        (leaf / "SKILL.md").write_bytes(payload)

    plan = installer._preflight_claude_skill_projections(
        canonical_source, historical_source, canonical_target, projection_root
    )
    assert plan[0].action == "migrate"
    transaction = installer._InstallTransaction([], enabled=False)
    owner = installer._CreateOnlyMutablePath(projection_root, transaction, dry_run=False)
    installer._apply_claude_skill_projection_plan(
        plan, canonical_source, projection_root, owner
    )
    assert os.path.samefile(projection_root / "analyst", canonical_target / "analyst")

    (projection_root / "analyst").unlink()
    (projection_root / "analyst").mkdir()
    (projection_root / "analyst" / "SKILL.md").write_text("untrusted\n", encoding="utf-8")
    with pytest.raises(ValueError, match="E_CREATE_ONLY_PROJECTION_COLLISION"):
        installer._preflight_claude_skill_projections(
            canonical_source, historical_source, canonical_target, projection_root
        )


@pytest.mark.parametrize("phase", ("preflight", "committed"))
def test_installer_projection_failure_reports_safe_phase(tmp_path, phase):
    installer = _load_installer()
    source, canonical, claude, _ = _fixture(tmp_path)
    manifest = source / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST
    private = b"PRIVATE-SYNTHETIC-MARKER"
    if phase == "preflight":
        (source / "shared" / "external-prompt-governance.md").write_bytes(private)
        attempt = lambda: installer._stage_claude_transport_projection(source, canonical, claude)
    else:
        received = claude.parent / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST
        received.parent.mkdir(parents=True)
        received.write_bytes(manifest.read_bytes())
        stage = installer._stage_claude_transport_projection(source, canonical, claude)
        (canonical / "provider_prompt.py").write_bytes(private)
        attempt = lambda: installer._validate_committed_transport_projection(source, stage, canonical, claude)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file() and p.suffix != ".pyc"}
    with pytest.raises(ValueError, match="E_TRANSPORT_PROJECTION_PARITY") as caught:
        attempt()
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file() and p.suffix != ".pyc"} == before
    text = installer._installer_failure_text(caught.value)
    assert text.startswith("E_TRANSPORT_PROJECTION_PARITY | context=transport-projection | ")
    assert f"cause=projection-{phase}" in text
    assert str(tmp_path) not in text and private.decode() not in text


@pytest.mark.parametrize("shape", ("fresh", "current", "partial", "legacy", "predecessor"))
def test_transport_preflight_classifies_each_destination_from_one_observation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shape: str,
) -> None:
    installer = _load_installer()
    source, canonical, peer, source_manifest = _fixture(tmp_path)
    manifest = peer.parent / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST
    legacy = b"fixture predecessor content"
    if shape == "current":
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_bytes(source_manifest.read_bytes())
    else:
        retained = {"invoke-codex-prompt.py", "invoke-claude-prompt.py"}
        if shape == "legacy":
            retained.add("provider_prompt.py")
        if shape in {"predecessor", "legacy"}:
            (peer / "provider_prompt.py").write_bytes(legacy)
        if shape == "legacy":
            monkeypatch.setattr(installer, "ACCEPTED_LEGACY_PROVIDER_PROMPT_SHA256",
                                frozenset({_sha(legacy)}))
        if shape == "predecessor":
            retained = {"provider_prompt.py"}
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_bytes(b"fixture predecessor manifest")
            monkeypatch.setattr(installer, "ACCEPTED_CLAUDE_TRANSPORT_PROJECTION_PRIORS", {
                "fixture": (("provider_prompt.py", _sha(legacy)),
                            (installer.TRANSPORT_PROJECTION_MANIFEST, _sha(manifest.read_bytes()))),
            })
        for name in set(TRANSPORT_FILES) - (retained if shape != "fresh" else set()):
            (peer / name).unlink()
    observations = []
    original = installer._projection_witness

    def observe(path: Path):
        observations.append(path)
        return original(path)

    monkeypatch.setattr(installer, "_projection_witness", observe)
    before = _tree_bytes(peer.parent)
    stage = installer._stage_claude_transport_projection(source, canonical, peer)
    assert _tree_bytes(peer.parent) == before
    assert observations == [peer / name for name in TRANSPORT_FILES] + [manifest]
    assert tuple(observations) == tuple(item.path for item in stage.witnesses)
    assert (not stage.pending_files) == (shape == "current")
    assert stage.manifest_pending == (shape != "current")
    assert stage.replace_legacy_singleton == (shape == "legacy")
    if shape == "legacy":
        assert stage.replacement_digest == _sha(legacy)
    assert stage.accepted_prior_set == ("fixture" if shape == "predecessor" else None)


def test_transport_preflight_does_not_treat_invalid_destination_as_predecessor_absence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    installer = _load_installer()
    source, canonical, peer, _ = _fixture(tmp_path)
    for name in TRANSPORT_FILES[1:]:
        (peer / name).unlink()
    manifest = peer.parent / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_bytes(b"fixture predecessor manifest")
    first, later = TRANSPORT_FILES[:2]
    (peer / later).mkdir()
    neighbor = peer / later / "operator.txt"
    neighbor.write_bytes(b"keep this")
    monkeypatch.setattr(installer, "ACCEPTED_CLAUDE_TRANSPORT_PROJECTION_PRIORS", {
        "fixture": ((first, _sha((peer / first).read_bytes())),
                    (installer.TRANSPORT_PROJECTION_MANIFEST, _sha(manifest.read_bytes()))),
    })
    before = _tree_bytes(peer.parent)
    with pytest.raises(ValueError, match="E_TRANSPORT_PROJECTION_PARITY: atomic projection state"):
        installer._stage_claude_transport_projection(source, canonical, peer)
    assert _tree_bytes(peer.parent) == before


@pytest.mark.parametrize(
    "shape", ("coherent", "missing-old", "changed-old", "bad-binding", "unexpected-new", "manifest-drift"),
)
def test_unknown_current_transport_preview_reports_only_coherent_complete_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], shape: str,
) -> None:
    installer = _load_installer()
    source, canonical, peer, source_manifest = _fixture(tmp_path)
    old = json.loads(source_manifest.read_bytes())
    names = _load_validator().PRE_COPILOT_TRANSPORT_FILES
    pending = set(TRANSPORT_FILES) - set(names)
    assert len(names) == 30 and pending == ADDITIONS_SINCE_PRE_COPILOT
    old["files"] = {name: old["files"][name] for name in names}
    sentinel = b"unclassified operator-local fixture"
    (peer / "provider_prompt.py").write_bytes(sentinel)
    old["files"]["provider_prompt.py"]["sha256"] = _sha(sentinel)
    for name in pending:
        (peer / name).unlink()
    if shape == "missing-old":
        (peer / "provider_prompt.py").unlink()
    elif shape == "changed-old":
        (peer / "provider_prompt.py").write_bytes(sentinel + b" changed")
    elif shape == "bad-binding":
        old["files"]["provider_prompt.py"]["destination"] = "scripts/other.py"
    elif shape == "unexpected-new":
        name = sorted(pending)[0]
        _write_transport(peer, name, (canonical / name).read_bytes())
    manifest = peer.parent / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_bytes((json.dumps(old, indent=2) + "\n").encode())
    neighbor = peer / "operator-local.txt"
    neighbor.write_bytes(b"outside the managed declaration")
    if shape == "manifest-drift":
        validator = installer._projection_validator(source)
        monkeypatch.setattr(installer, "_projection_validator", lambda root: validator)
        open_file = validator._open_ordinary_file

        def varied(path, label):
            handle = open_file(path, label)
            if path == manifest:
                original = handle.read_bytes
                handle.read_bytes = lambda: original() + b" "
            return handle

        monkeypatch.setattr(validator, "_open_ordinary_file", varied)
    snapshot = lambda: {path: (path.read_bytes(), installer._CreateOnlyMutablePath._identity(path))
                        for path in peer.parent.rglob("*") if path.is_file()}
    before = snapshot()
    with pytest.raises(ValueError, match="E_TRANSPORT_PROJECTION_PARITY: atomic projection state"):
        installer._stage_claude_transport_projection(source, canonical, peer, describe_unknown=True)
    observed = capsys.readouterr().out
    if shape == "coherent":
        additions = len(ADDITIONS_SINCE_PRE_COPILOT)
        assert f"29 unchanged, 2 replacements, {additions} additions, 0 removals" in observed
        assert "diagnostic only" in observed
        assert str(peer) not in observed and sentinel.decode() not in observed
    else:
        assert "diagnostic only" not in observed
    assert snapshot() == before


@pytest.mark.parametrize("settlement", ("rollback", "commit"))
@pytest.mark.parametrize("mode", ("known", "selected"))
def test_mixed_receipted_transport_replaces_and_rolls_back_through_linked_root(
    tmp_path: Path, settlement: str, mode: str,
) -> None:
    installer = _load_installer()
    source, canonical_stage, peer, source_manifest = _fixture(tmp_path)
    logical = tmp_path / "operator" / ".claude"
    logical.mkdir(parents=True)
    logical_agents = logical / "agents"
    if os.name == "nt":
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J",
                        str(logical_agents), str(peer.parent)], check=True, capture_output=True)
    else:
        logical_agents.symlink_to(peer.parent, target_is_directory=True)
    physical, authority = installer._resolve_global_claude_linked_subroot(
        ROOT, logical, "global", "agents",
    )
    assert authority is not None and physical == peer.parent
    def identity(path: Path) -> tuple[int, int, int, int]:
        return installer._CreateOnlyMutablePath._identity(path)
    link_image = (identity(logical_agents), os.readlink(logical_agents))
    old_names = _load_validator().PRE_COPILOT_TRANSPORT_FILES
    retained = frozenset(old_names[:10])
    added = set(TRANSPORT_FILES) - set(old_names)
    changed = set(old_names) - retained
    assert (len(retained), len(changed)) == (10, 20)
    assert added == ADDITIONS_SINCE_PRE_COPILOT
    canonical = tmp_path / "installed" / "skills"
    lead = canonical / "lead"
    old_manifest = json.loads(source_manifest.read_bytes())
    old_manifest["files"] = {name: old_manifest["files"][name] for name in old_names}
    for name in old_names:
        old_bytes = (peer / name).read_bytes()
        if name in changed:
            old_bytes += b"\nfixture old runtime\n"
            (peer / name).write_bytes(old_bytes)
            old_manifest["files"][name]["sha256"] = _sha(old_bytes)
        _write_transport(lead / "scripts", name, old_bytes)
    for name in added:
        (peer / name).unlink()
    predecessor_manifest = (json.dumps(old_manifest, indent=2) + "\n").encode()
    for base in (peer.parent, lead):
        manifest_path = base / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_bytes(predecessor_manifest)
    receipt = canonical / installer._LEAD_RECEIPT_NAME
    receipt.write_bytes(installer._lead_receipt_bytes(installer._tree_sha256(lead, ignore_runtime_cache=True)))
    receipt_image = (identity(receipt), receipt.read_bytes())
    manifest = peer.parent / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST
    neighbor = peer / "operator-local.txt"
    neighbor.write_bytes(b"untouched operator file")
    def image():
        return {path.relative_to(peer.parent): (identity(path), path.read_bytes())
                for path in peer.parent.rglob("*") if path.is_file()}
    before = image()
    if mode == "known":
        proof = installer._transport_predecessor(source, canonical, peer)
        assert proof is not None
        plan = installer._stage_claude_transport_projection(source, canonical_stage, peer, predecessor=proof)
    else:
        with pytest.raises(ValueError, match="atomic projection state"):
            installer._stage_claude_transport_projection(source, canonical_stage, peer)
        paths = tuple(peer / name for name in TRANSPORT_FILES) + (manifest,)
        rows = tuple((name, _sha((peer / name).read_bytes()) if name in old_names else None,
                      _sha((canonical_stage / name).read_bytes())) for name in TRANSPORT_FILES)
        rows += ((installer.TRANSPORT_PROJECTION_MANIFEST, _sha(predecessor_manifest),
                  _sha(source_manifest.read_bytes())),)
        expected = installer._CurrentTransportSelection(
            peer, tuple(installer._projection_witness(path) for path in paths), rows,
        )
        plan = installer._stage_claude_transport_projection(
            source, canonical_stage, peer, current_selection=expected,
        )
        assert plan.predecessor is None and plan.accepted_prior_set is None
        assert plan.current_selection == expected
        with pytest.raises(ValueError, match="atomic projection state"):
            installer._stage_claude_transport_projection(
                source, canonical_stage, peer,
                current_selection=installer.replace(expected, projection_root=tmp_path / "other"),
            )
        assert image() == before
    assert {name for name, _payload in plan.pending_files} == changed | added
    assert plan.manifest_pending and not plan.replace_legacy_singleton
    paths = tuple(peer / name for name in TRANSPORT_FILES) + (manifest,)
    transaction = installer._InstallTransaction(paths, enabled=True, copy_paths=paths)
    def apply():
        with transaction:
            owner = installer._CreateOnlyMutablePath(physical, transaction, dry_run=False,
                                                    linked_authority=authority)
            installer._apply_claude_transport_projection(plan, peer, owner)
            installer._validate_committed_transport_projection(source, plan, canonical_stage, peer)
            after = image()
            assert manifest.read_bytes() == source_manifest.read_bytes()
            assert identity(manifest) != before[manifest.relative_to(peer.parent)][0]
            assert all(after[Path("scripts") / name] == before[Path("scripts") / name]
                       for name in retained)
            assert all(after[Path("scripts") / name][0] != before[Path("scripts") / name][0]
                       for name in changed)
            assert (identity(logical_agents), os.readlink(logical_agents)) == link_image
            assert after[neighbor.relative_to(peer.parent)] == before[neighbor.relative_to(peer.parent)]
            if settlement == "rollback":
                raise RuntimeError("injected after manifest, before commit")
            transaction.commit()
    if settlement == "rollback":
        with pytest.raises(RuntimeError, match="injected after manifest, before commit"):
            apply()
        assert image() == before
        assert all(not (peer / name).exists() for name in added)
    else:
        apply()
        landed = image()
        repeated = installer._stage_claude_transport_projection(source, canonical_stage, peer)
        assert repeated.pending_files == () and not repeated.manifest_pending
        with installer._InstallTransaction(paths, enabled=True, copy_paths=paths) as repeated_txn:
            owner = installer._CreateOnlyMutablePath(physical, repeated_txn, dry_run=False,
                                                    linked_authority=authority)
            installer._apply_claude_transport_projection(repeated, peer, owner)
            repeated_txn.commit()
        assert image() == landed
    assert (identity(logical_agents), os.readlink(logical_agents)) == link_image
    assert (identity(receipt), receipt.read_bytes()) == receipt_image


@pytest.mark.parametrize(("settlement", "route"),
                         (("rollback", "linked"), ("commit", "linked"), ("commit", "ordinary"),
                          ("preview", "linked")))
def test_global_claude_reviewed_transport_uses_normal_installer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    settlement: str, route: str,
) -> None:
    installer = _load_installer()
    home = tmp_path / "home"
    logical = home / ".claude"
    backing = tmp_path / "own-claude-agents" if route == "linked" else logical / "agents"
    logical.mkdir(parents=True)
    backing.mkdir()
    if route == "linked":
        _native_transport_directory_link(logical / "agents", backing)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))

    newest = ROOT / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST
    old = json.loads(newest.read_bytes())
    old_names = _load_validator().PRE_COPILOT_TRANSPORT_FILES
    old["files"] = {name: old["files"][name] for name in old_names}
    unchanged = frozenset(old_names[:10])
    for name in old_names:
        data = _current_transport_payload(name)
        if name not in unchanged:
            data += b"\nselected old transport fixture\n"
            old["files"][name]["sha256"] = _sha(data)
        _write_transport(backing / "scripts", name, data)
    manifest = backing / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST
    manifest.parent.mkdir()
    manifest.write_bytes((json.dumps(old, indent=2) + "\n").encode())
    neighbor = backing / "keep-local.txt"
    neighbor.write_bytes(b"not installer owned")
    receipt = logical / ".orche-install.v1.json"
    identity = installer._CreateOnlyMutablePath._identity

    def image():
        return {
            (base, path.relative_to(base)): (identity(path), path.read_bytes())
            for base in (logical, backing) for path in base.rglob("*")
            if path.is_file() and not path.is_symlink()
        }

    def root_identity():
        return (identity(logical / "agents"),
                os.readlink(logical / "agents") if route == "linked" else None)
    link = root_identity()
    before = image()
    failures = []
    finish = installer._finish_install_result
    def observe_finish(provider, target, dry_run, applied, primary, cleanup_error):
        failures.append(primary)
        return finish(provider, target, dry_run, applied, primary, cleanup_error)
    monkeypatch.setattr(installer, "_finish_install_result", observe_finish)
    injected = ValueError("injected after transport receipt")
    flags = ["--global", "--no-hypothesis-hook"]
    if settlement == "preview":
        # Check a clean profile before any writer has reserved the receipt slots.
        assert installer.install("claude", [*flags, "--dry-run"]) == 0
        assert image() == before and not receipt.exists()
        capsys.readouterr()
    assert installer.install("claude", flags) == 1
    assert "cause=atomic-projection-state" in capsys.readouterr().err
    # Even a refused apply reserves both receipt slots before preflight.
    # Check exactly those native markers and retain their identities on retry.
    leases = {}
    for slot in (receipt.name, "skills/" + installer._NONLEAD_RECEIPT_NAME):
        marker = logical / f".orche-receipt-writer-{_sha(slot.encode())}.lock"
        installer._CreateOnlyMutablePath._assert_regular(marker)
        assert marker.stat().st_nlink == 1
        leases[logical, Path(marker.name)] = (identity(marker), b"ORCHE RECEIPT WRITER LEASE v1\n")
    before.update(leases)
    assert image() == before and not receipt.exists()
    assert installer.install("claude", [*flags, "--dry-run"]) == 0
    out = capsys.readouterr().out
    match = re.search(r"--replace-current-claude-transport (v1:[0-9a-f]{64})", out)
    assert match is not None, out
    additions = len(ADDITIONS_SINCE_PRE_COPILOT)
    assert f"10 unchanged, 21 replacements, {additions} additions, 0 removals" in out
    changes = tuple(line for line in out.splitlines() if line.startswith("  [dry-run] transport change: "))
    expected = {
        "  [dry-run] transport change: " + ("replace " if name in old_names else "add ")
        + "agents/scripts/" + name for name in TRANSPORT_FILES if name not in unchanged
    }
    expected.add("  [dry-run] transport change: replace agents/shared/" + manifest.name)
    assert len(changes) == len(expected) and set(changes) == expected
    assert "Other planned installer changes still apply." in out
    token = match.group(1)
    assert image() == before and not receipt.exists()
    if settlement == "preview":
        return
    if settlement == "rollback":
        record = installer._record_provider_install
        def fail_after_receipt(*args, **kwargs):
            record(*args, **kwargs)
            assert receipt.is_file()
            assert manifest.read_bytes() == newest.read_bytes()
            raise injected
        monkeypatch.setattr(installer, "_record_provider_install", fail_after_receipt)
    else:
        assert installer.install(
            "claude", [*flags, "--replace-current-claude-transport", "v1:" + "0" * 64],
        ) == 1
        assert "E_TRANSPORT_SELECTION_MISMATCH" in capsys.readouterr().err
        assert image() == before and not receipt.exists()
    result = installer.install("claude", [*flags, "--replace-current-claude-transport", token])
    out = capsys.readouterr()
    assert root_identity() == link
    if settlement == "rollback":
        assert result == 1 and failures[-1] is injected, (failures[-1], out)
        assert image() == before and not receipt.exists()
        return
    assert result == 0, (failures[-1], out)
    codec = installer._provider_ownership_module(ROOT)
    record = codec.decode_record(receipt.read_bytes(), "claude", "global")
    accepted = record["files"]
    marker = logical / ".orche-claude-transport-layout.v1.json"
    assert "transport_layout" not in record
    assert accepted[".claude/" + marker.name] == _sha(marker.read_bytes())
    assert accepted[".claude/agents/shared/" + manifest.name] == _sha(newest.read_bytes())
    after = image()
    for key, expected_marker in leases.items():
        assert after[key] == expected_marker
        assert ".claude/" + key[1].name not in accepted
    observed = {}
    for name in TRANSPORT_FILES:
        logical_name = ".claude/agents/scripts/" + name
        observed[logical_name] = _sha(_current_transport_payload(name))
        if name in unchanged:
            row = (backing, Path("scripts") / name)
            assert logical_name not in accepted, logical_name
            assert after[row] == before[row]
        else:
            assert accepted[logical_name] == observed[logical_name]
    assert not (set(codec.plan_file_removal(record, observed)["remove"]) &
                {".claude/agents/scripts/" + name for name in unchanged})
    assert after[(backing, neighbor.relative_to(backing))] == before[(backing, neighbor.relative_to(backing))]
    installer._require_provider_copy_isolation(ROOT, "codex", "global", home / ".codex", None)
    assert installer.install("claude", flags) == 0
    assert image() == after
    installer._require_provider_copy_isolation(ROOT, "codex", "global", home / ".codex", None)


def _native_transport_directory_link(path: Path, target: Path) -> None:
    if os.name == "nt":
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(path), str(target)],
                       check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        path.symlink_to(target, target_is_directory=True)


@pytest.mark.parametrize("peer", ("independent", "missing-role", "shared-skills",
                                  "marker-tampered", "marker-unowned", "legacy-incomplete", "legacy-complete"))
def test_copy_layout_admission_does_not_require_removal_claim_for_witnessed_transport(
    tmp_path: Path, peer: str,
) -> None:
    installer = _load_installer()
    claude = tmp_path / ".claude"
    agents = claude / "agents"
    skills = claude / "skills"
    codec = installer._provider_ownership_module(ROOT)
    manifest = agents / "shared" / installer.TRANSPORT_PROJECTION_MANIFEST
    projection = agents / "scripts" / "provider_prompt.py"
    canonical = skills / "lead" / "scripts" / "provider_prompt.py"
    for path in (manifest, projection, canonical):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture content; the layout check is not a content audit")
    if peer == "shared-skills":
        alias = tmp_path / ".agents" / "skills"
        alias.parent.mkdir()
        skills.rename(alias)
        _native_transport_directory_link(skills, alias)
    if peer == "missing-role":
        projection.unlink()
    files = {p.relative_to(tmp_path).as_posix(): _sha(p.read_bytes())
             for p in (manifest, projection, canonical)} if peer == "legacy-complete" else {}
    receipt = claude / codec.RECEIPT_NAME
    if not peer.startswith("legacy-"):
        marker = claude / ".orche-claude-transport-layout.v1.json"
        expected = b'{"schema":"orche.claude-independent-transport.v1"}\n'
        marker.write_bytes(b"foreign modified data" if peer == "marker-tampered" else expected)
        if peer != "marker-unowned":
            files[marker.relative_to(tmp_path).as_posix()] = _sha(expected)
    raw = codec.encode_record(files, "claude", "global", configs={})
    receipt.write_bytes(raw)
    assert not receipt.is_symlink()
    if peer in {"independent", "legacy-complete"}:
        installer._require_provider_copy_isolation(ROOT, "codex", "global", tmp_path / ".codex", None)
    else:
        with pytest.raises(installer._InstallFailure, match="E_SHARED_LAYOUT_MIGRATION_REQUIRED"):
            installer._require_provider_copy_isolation(ROOT, "codex", "global", tmp_path / ".codex", None)


@pytest.mark.parametrize("case", ["ordinary", "linked", "receipted-hardlink"])
def test_generic_claude_payload_collision_disposition(tmp_path, monkeypatch, capsys, case):
    installer = _load_installer()
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    flags = ["--global", "--no-hypothesis-hook"]
    codec = installer._provider_ownership_module(ROOT)
    receipt = home / ".claude" / codec.RECEIPT_NAME
    key = ".claude/agents/scripts/invoke-claude-api.py"
    leaf = home / key

    def unexpected_write(*_args, **_kwargs):
        pytest.fail("payload collision must stop before the first installer producer")

    if case == "receipted-hardlink":
        leaf.parent.mkdir(parents=True)
        before = b"# synthetic earlier managed payload\n"
        leaf.write_bytes(before)
        factory = ROOT / "adapters" / "claude" / "agents" / "scripts" / leaf.name
        assert before != factory.read_bytes()
        receipt_before = codec.encode_record({key: _sha(before)}, "claude", "global")
        receipt.write_bytes(receipt_before)
        alias = tmp_path / "local-alias.py"
        os.link(leaf, alias)

        monkeypatch.setattr(installer, "_install_ui_continuity_contract", unexpected_write)
        assert installer.install("claude", flags) == 1
        assert "E_PROVIDER_PAYLOAD_MODIFIED" in capsys.readouterr().err
        assert leaf.samefile(alias) and alias.read_bytes() == before
        assert receipt.read_bytes() == receipt_before
        return

    linked = case == "linked"
    registration = home / ".claude" / "settings.json"
    if linked:
        assert installer.install("claude", flags) == 0
    else:
        registration.parent.mkdir()
        unrelated = b"not JSON: this is not the no-hook install's input\n"
        registration.write_bytes(unrelated)
        observe = installer._InstallTransaction._observe

        def observe_without_settings(path, **kwargs):
            assert path != registration and path not in registration.parents
            return observe(path, **kwargs)

        with monkeypatch.context() as clean:
            clean.setattr(installer._InstallTransaction, "_observe", staticmethod(observe_without_settings))
            assert installer.install("claude", flags) == 0
        assert registration.read_bytes() == unrelated
        registration.unlink()
    capsys.readouterr()
    if linked:
        root = home / ".claude" / "agents"
        backing = tmp_path / "linked-agents"
        root.rename(backing)
        _native_transport_directory_link(root, backing)
        link_before = root.lstat().st_ino, os.readlink(root)

    record = codec.decode_record(receipt.read_bytes(), "claude", "global")
    sibling = leaf.with_suffix(".sh")
    sibling_before = sibling.read_bytes()
    assert record["files"].pop(key) == _sha(leaf.read_bytes())
    receipt.write_bytes(codec.serialize_record(record, "claude", "global"))
    receipt_before = receipt.read_bytes()
    authored = b"# user-owned fixture; not a known factory predecessor\n"
    leaf.write_bytes(authored)
    sibling.unlink()

    if not linked:
        # A normal install must not begin writing a hook cohort that includes a held leaf.
        with monkeypatch.context() as hooks:
            hooks.setattr(installer, "_install_ui_continuity_contract", unexpected_write)
            hooks.setattr(installer, "_install_hooks", unexpected_write)
            assert installer.install("claude", ["--global"]) == 1
            output = capsys.readouterr()
            assert key in output.out and "E_PROVIDER_PAYLOAD_MODIFIED" in output.err
            assert leaf.read_bytes() == authored and not sibling.exists()
            assert receipt.read_bytes() == receipt_before
            assert not registration.exists()
            # Skipping registration neither disables configured hooks nor proves
            # that an unknown registration shape has no handlers.
            for settings in (
                b'{"hooks":[]}',
                b'{"hooks":{"PreToolUse":[{}]}}',
                b'{"hooks":{"PreToolUse":[{"hooks":[{"type":"command",'
                b'"command":"synthetic-handler","args":[]}]}]}}',
            ):
                registration.write_bytes(settings)
                assert installer.install("claude", flags) == 1
                output = capsys.readouterr()
                assert key in output.out and "E_PROVIDER_PAYLOAD_MODIFIED" in output.err
                assert registration.read_bytes() == settings
                assert leaf.read_bytes() == authored and not sibling.exists()
                assert receipt.read_bytes() == receipt_before
        settings = b'{"hooks":{"PreToolUse":[{"matcher":"Edit","hooks":[]}],"SessionStart":[]}}'
        registration.write_bytes(settings)

    assert installer.install("claude", [*flags, "--dry-run"]) == 0
    preview = capsys.readouterr().out
    assert leaf.read_bytes() == authored and not sibling.exists()
    assert receipt.read_bytes() == receipt_before
    if not linked:
        assert registration.read_bytes() == settings

    result = installer.install("claude", flags)
    applied = capsys.readouterr().out
    if not linked:
        assert registration.read_bytes() == settings
    assert leaf.read_bytes() == authored, "an unmatched provider leaf is not write authority"
    assert sibling.read_bytes() == sibling_before
    assert result == installer.INSTALL_PARTIAL_EXIT
    assert key in preview and key in applied
    assert key not in codec.decode_record(receipt.read_bytes(), "claude", "global")["files"]
    if linked:
        assert root.samefile(backing)
        assert (root.lstat().st_ino, os.readlink(root)) == link_before

"""Retained-hook selection must be independent of the caller's project.

This fixture uses the real health/catalog/registration owners. The selected
package and native trust response are synthetic; no hook or SDK process runs.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil

import pytest

from _filesystem_fixture_support import _make_file_symlink
from test_hook_health import CHECKER, ROOT
from test_hook_runtime_installers import HELPER


def test_explicit_retained_owner_keeps_inventory_and_native_trust_independent_of_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = "windows" if os.name == "nt" else "posix"
    profile = tmp_path / "profile"
    logical = profile / ".agents" / "skills" / "lead"
    retained = tmp_path / "retained" / "app" / "src.codex" / "skills" / "lead"
    (logical / "scripts").mkdir(parents=True)
    shutil.copyfile(ROOT / "scripts" / "universal_hooks_manifest.py",
                    logical / "scripts" / "universal_hooks_manifest.py")
    manifest = CHECKER._hook_manifest(logical)
    specs = manifest.registered_hook_specs("codex", retained)
    # Synthetic executable and scripts are never launched by this test.
    python = (tmp_path / "retained" / "python" /
              ("python.exe" if host == "windows" else "python3"))
    python.parent.mkdir(parents=True)
    python.write_bytes(b"synthetic interpreter fixture")
    python.chmod(0o755)
    config = {"hooks": {}}
    records = []
    registered = tmp_path / "shared" / "hooks.json"
    registered.parent.mkdir()
    for stem, script, event, matcher in specs:
        other = logical / script.relative_to(retained)
        for path in (script, other):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("raise AssertionError('fixture hook must not run')\n", encoding="utf-8")
        selected = HELPER.resolve_hook_target(str(script), host, "codex",
                                              python_executable=str(python))
        entry = HELPER.build_codex_entry(selected, host, event, matcher)
        config["hooks"].setdefault(event, []).append(entry)
        records.append({
            "eventName": event, "matcher": entry.get("matcher"), "handlerType": "command",
            "command": entry["hooks"][0]["command"], "sourcePath": str(registered),
            "enabled": True, "trustStatus": "trusted", "currentHash": "sha256:fixture",
        })
    registered.write_bytes(HELPER.encode_hook_config(config))
    target = profile / ".codex" / "hooks.json"
    _make_file_symlink(target, registered)
    inventory = registered.with_name(CHECKER.INVENTORY_NAME)
    CHECKER.write_codex_inventory(target=target, specs=specs, inventory_path=inventory,
                                  host_os=host, portable=True)
    before = registered.read_bytes(), inventory.read_bytes()
    calls = []
    monkeypatch.setattr(CHECKER, "_codex_hooks_list",
                        lambda **kwargs: calls.append(kwargs) or records)
    project_a, project_b = tmp_path / "project-a", tmp_path / "unrelated" / "project-b"
    project_a.mkdir()
    project_b.mkdir(parents=True)
    for cwd in (project_a, project_b):
        monkeypatch.chdir(cwd)
        kwargs = dict(target=target, platform="codex", host_os=host, repo_root=logical,
                      verify_fires=False, inventory_path=inventory, codex_trust_mode="require",
                      codex_command=[str(python)], codex_home=target.parent, query_cwd=cwd)
        # No local retained binding exists. Never infer ownership from commands
        # in the synchronized registration or sidecar.
        previous = len(calls)
        with pytest.raises(CHECKER._HookHealthFailure) as failure:
            CHECKER.verify_config(**kwargs)
        assert failure.value.stable_id == "E_HOOK_INVENTORY_TARGET_INVALID"
        assert len(calls) == previous
        # The already supported explicitly selected owner works from both
        # unrelated project directories, and still performs native trust query.
        messages = CHECKER.verify_config(**kwargs, installed_root=retained)
        assert sum(m.startswith("PASS codex ") for m in messages) == len(specs)
        assert len(calls) == previous + 1 and calls[-1]["query_cwd"] == cwd
    records[0]["enabled"] = False
    with pytest.raises(ValueError, match="CODEX_HOOK_TRUST_DISABLED"):
        CHECKER.verify_config(**kwargs, installed_root=retained)
    assert (registered.read_bytes(), inventory.read_bytes()) == before

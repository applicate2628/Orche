"""Shared prepared Codex hook fixture for fake-provider transport tests."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
INSTALLER_MODULE = ROOT / "scripts" / "production_installer.py"
CHECKER_MODULE = ROOT / "scripts" / "check-hook-health.py"
FAKE_CODEX_HOOKS_HOST = Path(__file__).with_name("fake_codex_hooks_host.py")


def _load_installer():
    spec = importlib.util.spec_from_file_location(
        "production_installer_codex_hook_fixture", INSTALLER_MODULE
    )
    assert spec and spec.loader
    installer = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = installer
    spec.loader.exec_module(installer)
    return installer


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_hook_health_codex_hook_fixture", CHECKER_MODULE
    )
    assert spec and spec.loader
    checker = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = checker
    spec.loader.exec_module(checker)
    return checker


def stage_lead_package(installed_root: Path):
    """Stage the installer's complete per-client Lead package for transport tests."""
    installer = _load_installer()
    staged = installer._stage_canonical_lead_tree(
        ROOT, ROOT / "src.codex/skills/lead", installed_root / "scripts")
    installed_root.parent.mkdir(parents=True)
    staged.path.rename(installed_root)
    return installer


def prepare_codex_home(tmp_path: Path) -> Path:
    """Create the trusted hooks.json expected by the fake Codex app-server."""
    codex_home = tmp_path / ".codex"
    codex_home.mkdir()
    hooks: dict[str, list[dict]] = {}
    installed_root = tmp_path / ".agents" / "skills" / "lead"
    installer = stage_lead_package(installed_root)
    for _marker, script, event, matcher in installer._hook_specs(
        "codex", installed_root
    ):
        entry = {"hooks": [{"type": "command", "command": f"{sys.executable} {script}"}]}
        if matcher is not None:
            entry["matcher"] = matcher
        hooks.setdefault(event, []).append(entry)
    (codex_home / "hooks.json").write_text(
        json.dumps({"hooks": hooks}), encoding="utf-8"
    )
    _load_checker().write_codex_inventory(
        target=codex_home / "hooks.json",
        specs=installer._hook_specs("codex", installed_root),
        inventory_path=codex_home / "codex-hook-inventory.json",
        host_os="windows" if sys.platform == "win32" else "posix",
    )
    return codex_home

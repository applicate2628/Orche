"""Private Antigravity installation fixtures, never a native client or model."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from _module_loading_support import load_module

ROOT = Path(__file__).resolve().parents[1]
INSTALL = load_module(ROOT / "scripts/production_installer.py", "agy_lifecycle_installer")
OPT_OUT = "ORCHESTRARIUM_NO_HYPOTHESIS_HOOK"


def run(home, *args, opt_out=None, held=False):
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home),
               HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):])
    env.pop(OPT_OUT, None)
    if opt_out is not None:
        env[OPT_OUT] = opt_out
    result = subprocess.run(
        [sys.executable, "-B", str(ROOT / "scripts/install-client.py"),
         "--client", "antigravity", "--global", *args],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    assert result.returncode == (1 if held else 0), result.stdout + result.stderr
    if held:
        assert "E_INSTALL_RECEIPT_WRITER_HELD" in result.stderr, result.stderr
    return result.stdout


def test_projection_owns_only_its_provider_receipt(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    target = home / ".gemini/config/orchestrarium-antigravity"
    receipt = target / INSTALL._PROVIDER_RECEIPT_NAME
    run(home, "--dry-run")
    assert not list(home.iterdir())
    with INSTALL._install_receipt_writers(ROOT, (receipt,), dry_run=False, fresh_allowed=True):
        run(home, held=True)
        assert not target.parent.exists()
    run(home)
    before = receipt.read_bytes()
    with INSTALL._install_receipt_writers(ROOT, (receipt,), dry_run=False):
        run(home, "--dry-run")
        run(home, "--uninstall")
        # An in-progress owner's bytes are not the contender's to interpret.
        receipt.write_bytes(b"pending")
        run(home, held=True)
        run(home, "--uninstall", "--apply", held=True)
        assert receipt.read_bytes() == b"pending"
        receipt.write_bytes(before)
    unrelated = target / "skills" / INSTALL._NONLEAD_RECEIPT_NAME
    with INSTALL._install_receipt_writers(ROOT, (unrelated,), dry_run=False):
        run(home, "--uninstall", "--apply")
    assert json.loads(receipt.read_bytes())["files"] == {}


def test_projection_reports_selected_registration_not_native_activation(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    native = home / ".gemini/config"
    receipt = native / "orchestrarium-antigravity" / INSTALL._PROVIDER_RECEIPT_NAME
    hooks = native / "hooks.json"
    key = hooks.relative_to(home).as_posix()
    preview = run(home, "--dry-run", "--no-hypothesis-hook")
    assert "preview only" in preview and "hook registration skipped" in preview
    assert not list(home.iterdir())
    fresh = run(home, "--no-hypothesis-hook")
    assert "files and discovery installed" in fresh and "hook registration skipped" in fresh
    assert "startup projection installed" not in fresh
    assert not hooks.exists() and key not in json.loads(receipt.read_bytes())["configs"]
    selected = run(home)
    assert "SessionStart and PreToolUse registered" in selected
    previous = json.loads(receipt.read_bytes())["configs"][key]
    assert "orchestrarium-session-start" in previous["members"]
    # A prior ownership record is not proof of today's registration.
    foreign = b'{"team":{"active":false}}'
    hooks.write_bytes(foreign)
    update = run(home, opt_out="1")
    assert "hook registration skipped" in update and "previous ownership retained" in update
    assert "registered" not in update and hooks.read_bytes() == foreign
    assert json.loads(receipt.read_bytes())["configs"][key] == previous
    for report in (fresh, selected, update):
        assert "activation not verified" in report


def invoke_isolated(home, monkeypatch, capsys, *args, project=None, expected=0):
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.delenv(OPT_OUT, raising=False)
    scope = ["--global"] if project is None else ["--target", str(project), "--allow-unsafe-target"]
    provider, options = INSTALL.parse_client_arguments(["--client", "antigravity", *scope, *args])
    assert INSTALL.install(provider, options) == expected
    return capsys.readouterr().out


@pytest.mark.parametrize("scope", ["global", "project"])
def test_normal_install_projects_the_owned_role_plugin(tmp_path, monkeypatch, capsys, scope):
    home = tmp_path / "home"
    home.mkdir()
    project = None if scope == "global" else tmp_path / "project"
    if project is not None:
        project.mkdir()
    anchor = home if project is None else project
    selected = anchor / (".gemini/config" if project is None else ".agents")
    plugin = selected / "plugins/orchestrarium-roles"
    lead = selected / "orchestrarium-antigravity"
    receipt = lead / INSTALL._PROVIDER_RECEIPT_NAME

    preview = invoke_isolated(home, monkeypatch, capsys, "--dry-run", project=project)
    assert not selected.exists()

    installed = invoke_isolated(home, monkeypatch, capsys, project=project)
    assert (lead / "skills/orchestrarium-lead/SKILL.md").is_file()
    assert not (selected / "plugins.json").exists()
    if project is not None:
        assert not (home / ".gemini/config/plugins").exists()
    manifest = plugin / "plugin.json"
    role = plugin / "agents/orche-planner.md"
    assert set(item.relative_to(plugin).as_posix() for item in plugin.rglob("*")) == {
        "plugin.json", "agents", "agents/orche-planner.md",
    }
    assert json.loads(manifest.read_bytes())["name"] == "orchestrarium-roles"
    assert "roles plugin planned" in preview
    assert "roles plugin installed" in installed and "activation not verified" in installed
    recorded = json.loads(receipt.read_bytes())
    for path in (manifest, role):
        assert recorded["files"][path.relative_to(anchor).as_posix()] == hashlib.sha256(path.read_bytes()).hexdigest()
    header = role.read_text(encoding="utf-8").split("\n---\n", 1)[0]
    assert "inheritMcp: false" in header and "inheritCustomizations: false" in header
    assert 'commandExecutionPolicy: "off"' in header and header.endswith("tools:\n  - send_message")

    if project is None:
        before = receipt.read_bytes()
        original = role.read_bytes()
        invoke_isolated(home, monkeypatch, capsys)
        assert receipt.read_bytes() == before and role.read_bytes() == original
        role.write_bytes(b"local change")
        changed = invoke_isolated(home, monkeypatch, capsys)
        assert "roles plugin preserved" in changed
        assert role.read_bytes() == b"local change" and receipt.read_bytes() == before
        role.write_bytes(original)  # Restore only this disposable fixture.
        invoke_isolated(home, monkeypatch, capsys, "--uninstall", "--apply")
        assert not plugin.exists()


def test_unowned_same_name_roles_plugin_is_preserved_while_lead_installs(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    native = home / ".gemini/config"
    plugin = native / "plugins/orchestrarium-roles"
    plugin.mkdir(parents=True)
    manifest = plugin / "plugin.json"
    foreign = b'{"name":"orchestrarium-roles","version":"1.0.0","description":"Other owner"}'
    manifest.write_bytes(foreign)
    unrelated = plugin / "user-note.md"
    unrelated.write_bytes(b"not an installer input")

    result = invoke_isolated(home, monkeypatch, capsys)
    lead = native / "orchestrarium-antigravity"
    record = json.loads((lead / INSTALL._PROVIDER_RECEIPT_NAME).read_bytes())
    assert "roles plugin preserved" in result
    assert (lead / "skills/orchestrarium-lead/SKILL.md").is_file()
    assert manifest.read_bytes() == foreign and unrelated.read_bytes() == b"not an installer input"
    assert set(plugin.iterdir()) == {manifest, unrelated}
    assert not any("/plugins/" in path for path in record["files"])


def test_interruption_before_roles_manifest_does_not_leave_a_visible_plugin(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    native = home / ".gemini/config"
    plugin = native / "plugins/orchestrarium-roles"
    receipt = native / "orchestrarium-antigravity" / INSTALL._PROVIDER_RECEIPT_NAME
    create = INSTALL._CreateOnlyMutablePath.create_file
    observed = []

    def fail_manifest(owner, relative, payload, **kwargs):
        if relative.as_posix().endswith("/orchestrarium-roles/plugin.json"):
            observed.append((plugin / "agents/orche-planner.md").is_file())
            assert not (plugin / "plugin.json").exists()
            assert not receipt.exists()
            raise OSError("synthetic interruption")
        return create(owner, relative, payload, **kwargs)

    monkeypatch.setattr(INSTALL._CreateOnlyMutablePath, "create_file", fail_manifest)
    invoke_isolated(home, monkeypatch, capsys, expected=1)
    assert observed == [True]
    assert not (plugin / "plugin.json").exists() and not receipt.exists()


@pytest.mark.parametrize("drift", ["foreign-leaf", "modified-role"])
def test_uninstall_preserves_mixed_plugin_as_a_bundle_without_snapshotting_it(tmp_path, monkeypatch, capsys, drift):
    home = tmp_path / "home"
    home.mkdir()
    native = home / ".gemini/config"
    plugin = native / "plugins/orchestrarium-roles"
    lead = native / "orchestrarium-antigravity"
    lead_skill = lead / "skills/orchestrarium-lead/SKILL.md"
    receipt = lead / INSTALL._PROVIDER_RECEIPT_NAME
    invoke_isolated(home, monkeypatch, capsys)
    foreign = (plugin / "agents/member.md" if drift == "foreign-leaf"
               else plugin / "agents/orche-planner.md")
    foreign.write_bytes(b"user-owned or user-modified role")
    before = {path.relative_to(plugin): path.read_bytes() for path in plugin.rglob("*") if path.is_file()}
    receipt_before = json.loads(receipt.read_bytes())

    snapshots = []
    enter = INSTALL._InstallTransaction.__enter__

    def check_snapshot(transaction):
        if transaction.enabled:
            snapshots.append(transaction.paths)
            assert not any(path == plugin or path in plugin.parents or plugin in path.parents
                           for path in transaction.paths), "mixed plugin must not enter an uninstall snapshot"
        return enter(transaction)

    observe = INSTALL._InstallTransaction._observe

    def check_observation(path, **kwargs):
        assert path != plugin and path not in plugin.parents and plugin not in path.parents, (
            "uninstall must not walk preserved plugin contents"
        )
        return observe(path, **kwargs)

    monkeypatch.setattr(INSTALL._InstallTransaction, "__enter__", check_snapshot)
    monkeypatch.setattr(INSTALL._InstallTransaction, "_observe", staticmethod(check_observation))
    report = invoke_isolated(home, monkeypatch, capsys, "--uninstall", "--apply", expected=2)

    assert snapshots and any(receipt in paths for paths in snapshots)
    assert "roles plugin preserved" in report
    assert not lead_skill.exists()
    assert {path.relative_to(plugin): path.read_bytes() for path in plugin.rglob("*") if path.is_file()} == before
    remaining = json.loads(receipt.read_bytes())
    assert remaining["files"] == {k: v for k, v in receipt_before["files"].items() if "/plugins/" in k}
    assert remaining["directories"] == receipt_before["directories"]

"""The role bundle is never input to a generic installer snapshot."""

import json
from pathlib import Path

import pytest

from _module_loading_support import load_module


ROOT = Path(__file__).resolve().parents[1]
INSTALL = load_module(ROOT / "scripts/production_installer.py", "agy_plugin_snapshot_installer")
ROLES = load_module(ROOT / "scripts/installation/antigravity_roles.py", "agy_plugin_snapshot_roles")


@pytest.mark.parametrize("foreign", (False, True))
def test_role_bundle_has_only_qualified_leaf_snapshots(tmp_path, monkeypatch, capsys, foreign):
    home = tmp_path / "home"
    home.mkdir()
    # A disposable scope. Do not consult the actual host settings or run the App.
    for key in ("HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH"):
        monkeypatch.setenv(key, str(home))
    monkeypatch.setattr(Path, "home", classmethod(lambda _cls: home))

    selected = home / ".gemini/config"
    lead = selected / "orchestrarium-antigravity"
    receipt = lead / INSTALL._PROVIDER_RECEIPT_NAME
    plugin = selected / "plugins/orchestrarium-roles"
    payloads = ROLES.plugin_payloads(ROOT, plugin.name)
    observations = []
    entering = False

    if foreign:
        plugin.mkdir(parents=True)
        foreign_leaf = plugin / "user-note.md"
        foreign_leaf.write_bytes(b"not installer-owned")

    enter = INSTALL._InstallTransaction.__enter__
    observe = INSTALL._InstallTransaction._observe
    read_image = INSTALL._InstallTransaction._image_file_bytes

    def bound_snapshot(transaction):
        nonlocal entering
        entering = True
        try:
            return enter(transaction)
        finally:
            entering = False

    def no_generic_plugin_snapshot(path, **kwargs):
        if entering:
            assert not INSTALL._InstallTransaction._paths_overlap(plugin, path)
            observations.append(path)
        return observe(path, **kwargs)

    def no_unowned_snapshot_bytes(path, node, **kwargs):
        if foreign:
            assert path != foreign_leaf
        return read_image(path, node, **kwargs)

    monkeypatch.setattr(INSTALL._InstallTransaction, "__enter__", bound_snapshot)
    monkeypatch.setattr(INSTALL._InstallTransaction, "_observe", staticmethod(no_generic_plugin_snapshot))
    monkeypatch.setattr(INSTALL._InstallTransaction, "_image_file_bytes", staticmethod(no_unowned_snapshot_bytes))
    provider, arguments = INSTALL.parse_client_arguments(["--client", "antigravity", "--global"])
    assert INSTALL.install(provider, arguments) == 0

    assert observations and (lead / "skills/orchestrarium-lead/SKILL.md").is_file()
    recorded = json.loads(receipt.read_bytes())["files"]
    roles = {path for path in recorded if path.startswith(plugin.relative_to(home).as_posix() + "/")}
    if foreign:
        assert not roles and set(plugin.iterdir()) == {foreign_leaf}
        assert foreign_leaf.read_bytes() == b"not installer-owned"
        assert "roles plugin preserved" in capsys.readouterr().out
    else:
        assert roles == {(plugin / relative).relative_to(home).as_posix() for relative in payloads}
        assert all((plugin / relative).read_bytes() == data for relative, data in payloads.items())
        assert "roles plugin installed" in capsys.readouterr().out

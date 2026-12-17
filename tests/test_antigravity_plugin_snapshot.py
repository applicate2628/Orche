"""Antigravity installer snapshot admission, without a host or a reparse fixture."""

from pathlib import Path

import pytest

from _module_loading_support import load_module


ROOT = Path(__file__).resolve().parents[1]
INSTALL = load_module(ROOT / "scripts/production_installer.py", "agy_plugin_snapshot_installer")
ROLES = load_module(ROOT / "scripts/installation/antigravity_roles.py", "agy_plugin_snapshot_roles")


@pytest.mark.parametrize("foreign", (False, True))
def test_snapshot_uses_link_objects_only_for_planned_plugin_leaves(tmp_path, monkeypatch, capsys, foreign):
    home = tmp_path / "home"
    home.mkdir()
    for key in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(key, str(home))

    selected = home / ".gemini/config"
    receipt = selected / "orchestrarium-antigravity/.orche-install.v1.json"
    plugin = selected / "plugins/orchestrarium-roles"
    expected = {plugin / relative for relative in ROLES.plugin_payloads(ROOT, plugin.name)}
    if foreign:
        plugin.mkdir(parents=True)
        (plugin / "user-note.md").write_bytes(b"not installer-owned")

    init = INSTALL._InstallTransaction.__init__
    acquisitions = []

    def record_acquisition(transaction, paths, **options):
        paths = tuple(paths)
        if receipt in paths and len(paths) > 1:
            acquisitions.append((set(paths), set(options.get("link_object_paths", ()))))
        init(transaction, paths, **options)

    monkeypatch.setattr(INSTALL._InstallTransaction, "__init__", record_acquisition)
    provider, arguments = INSTALL.parse_client_arguments(["--client", "antigravity", "--global", "--dry-run"])
    assert INSTALL.install(provider, arguments) == 0
    (paths, link_objects), = acquisitions
    assert not receipt.exists()
    if foreign:
        assert paths.isdisjoint(expected)
        assert not link_objects
        assert set(plugin.iterdir()) == {plugin / "user-note.md"}
        assert "roles plugin preserved" in capsys.readouterr().out
    else:
        assert expected <= paths
        assert link_objects == expected
        assert not plugin.exists()
        assert "roles plugin planned" in capsys.readouterr().out

"""The role bundle is never input to a generic installer snapshot."""

import json
from pathlib import Path

import pytest

from _module_loading_support import load_module


ROOT = Path(__file__).resolve().parents[1]
INSTALL = load_module(ROOT / "scripts/production_installer.py", "agy_plugin_snapshot_installer")
ROLES = load_module(ROOT / "scripts/installation/antigravity_roles.py", "agy_plugin_snapshot_roles")


@pytest.mark.parametrize("bundle", (
    "fresh", "foreign", "held", "held-noop", "held-after-effect", "unresolved",
    "held-receipt-write", "held-receipt-noop",
))
def test_role_bundle_has_only_qualified_leaf_snapshots(tmp_path, monkeypatch, capsys, bundle):
    foreign = bundle == "foreign"
    home = tmp_path / "home"
    home.mkdir()
    # A disposable scope. Do not consult the actual host settings or run the App.
    for key in ("HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH"):
        monkeypatch.setenv(key, str(home))
    monkeypatch.setattr(Path, "home", classmethod(lambda _cls: home))
    monkeypatch.delenv("ORCHESTRARIUM_NO_HYPOTHESIS_HOOK", raising=False)

    selected = home / ".gemini/config"
    lead = selected / "orchestrarium-antigravity"
    receipt = lead / INSTALL._PROVIDER_RECEIPT_NAME
    plugin = selected / "plugins/orchestrarium-roles"
    payloads = ROLES.plugin_payloads(ROOT, plugin.name)
    cli = ["--client", "antigravity", "--global"]
    provider, arguments = INSTALL.parse_client_arguments(cli)
    previous_receipt = None
    if bundle in {"held-noop", "held-receipt-write", "held-receipt-noop"}:
        baseline = arguments
        if bundle == "held-receipt-write":
            _, baseline = INSTALL.parse_client_arguments([*cli, "--no-hypothesis-hook"])
        assert INSTALL.install(provider, baseline) == 0
        previous_receipt = receipt.read_bytes()
        capsys.readouterr()
    observations = []
    entering = False

    if foreign:
        plugin.mkdir(parents=True)
        foreign_leaf = plugin / "user-note.md"
        foreign_leaf.write_bytes(b"not installer-owned")

    enter = INSTALL._InstallTransaction.__enter__
    observe = INSTALL._InstallTransaction._observe
    read_image = INSTALL._InstallTransaction._image_file_bytes
    metadata_matches = INSTALL._InstallTransaction._node_metadata_matches
    create_file = INSTALL._CreateOnlyMutablePath.create_file
    replace_file = INSTALL._CreateOnlyMutablePath.replace_exact_file
    read_owned_text = INSTALL._read_owned_text
    load_source = INSTALL._load_module_from_path
    role_writers = 0
    active_writer = False
    receipt_attempts = []
    active_receipt = False
    manifest_read = False
    receipt_noop_ready = False
    last_unchanged_role = plugin / next(path for path in reversed(payloads) if path.name != "plugin.json")
    completed_noop = False
    refused = []

    def enter_role_writer(owner, relative, payload, **options):
        nonlocal role_writers, active_writer
        if plugin not in (owner.anchor / relative).parents:
            return create_file(owner, relative, payload, **options)
        role_writers += 1
        active_writer = True
        try:
            return create_file(owner, relative, payload, **options)
        finally:
            active_writer = False

    def replace_receipt(owner, relative, digest, payload, **options):
        nonlocal active_receipt
        if owner.anchor / relative != receipt:
            return replace_file(owner, relative, digest, payload, **options)
        active_receipt = bool(options.get("parent_preimage"))
        receipt_attempts.append(active_receipt)
        try:
            return replace_file(owner, relative, digest, payload, **options)
        finally:
            active_receipt = False

    def observe_noop(path, owner, **options):
        nonlocal completed_noop, manifest_read
        result = read_owned_text(path, owner, **options)
        if bundle == "held-noop" and path == last_unchanged_role:
            completed_noop = True
        if path == plugin / "plugin.json":
            manifest_read = True
        return result

    def observe_pre_receipt_members(name, path):
        projection = load_source(name, path)
        if name == "orche_antigravity_projection":
            observe_members = projection._verify_plugin_members

            def note_members(*items):
                nonlocal receipt_noop_ready
                observe_members(*items)
                if manifest_read:
                    # Skip the fully checked bundle; the next proof is for the no-op receipt.
                    receipt_noop_ready = True

            monkeypatch.setattr(projection, "_verify_plugin_members", note_members)
        return projection

    def observe_parent(path, expected):
        # Supply an ordinary negative or unreadable identity result, never swap a path.
        selected = (completed_noop or active_receipt or receipt_noop_ready or (active_writer and (
            (bundle in {"held", "unresolved"} and role_writers == 1)
            or (bundle == "held-after-effect" and role_writers == 2))))
        if path == plugin and selected:
            refused.append(path)
            if bundle == "unresolved":
                raise ValueError("synthetic unreadable parent proof")
            return False
        return metadata_matches(path, expected)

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
    monkeypatch.setattr(INSTALL._InstallTransaction, "_node_metadata_matches", staticmethod(observe_parent))
    monkeypatch.setattr(INSTALL._CreateOnlyMutablePath, "create_file", enter_role_writer)
    monkeypatch.setattr(INSTALL, "_read_owned_text", observe_noop)
    if bundle == "held-receipt-write":
        monkeypatch.setattr(INSTALL._CreateOnlyMutablePath, "replace_exact_file", replace_receipt)
    if bundle == "held-receipt-noop":
        monkeypatch.setattr(INSTALL, "_load_module_from_path", observe_pre_receipt_members)
    lead_skill = lead / "skills/orchestrarium-lead/SKILL.md"
    if bundle in {"held-after-effect", "unresolved"}:
        assert INSTALL.install(provider, arguments) == 1
        assert refused == [plugin]
        assert not receipt.exists() and not lead_skill.exists() and not plugin.exists()
        return

    assert INSTALL.install(provider, arguments) == 0
    assert observations and lead_skill.is_file()
    if bundle in {"held-noop", "held-receipt-write", "held-receipt-noop"}:
        assert refused == [plugin] and role_writers == 0
        if bundle == "held-receipt-write":
            assert manifest_read and receipt_attempts == [True, False]
            previous, settled = json.loads(previous_receipt), json.loads(receipt.read_bytes())
            assert settled["files"] == previous["files"] and settled["directories"] == previous["directories"]
            hooks = selected / "hooks.json"
            hook_key = hooks.relative_to(home).as_posix()
            assert hooks.is_file() and hook_key not in previous["configs"] and hook_key in settled["configs"]
        else:
            assert completed_noop if bundle == "held-noop" else (manifest_read and receipt_noop_ready)
            assert receipt.read_bytes() == previous_receipt
        assert all((plugin / relative).read_bytes() == data for relative, data in payloads.items())
        assert "roles plugin preserved (bundle changed before role writes)" in capsys.readouterr().out
        return
    recorded = json.loads(receipt.read_bytes())
    plugin_key = plugin.relative_to(home).as_posix()
    roles = {path for path in recorded["files"] if path.startswith(plugin_key + "/")}
    directories = set(recorded.get("directories", ()))
    if foreign:
        assert not roles and not directories and set(plugin.iterdir()) == {foreign_leaf}
        assert foreign_leaf.read_bytes() == b"not installer-owned"
        assert "roles plugin preserved" in capsys.readouterr().out
    elif bundle == "held":
        assert refused == [plugin] and role_writers == 1
        assert not roles and not directories and not plugin.exists()
        assert "roles plugin preserved (bundle changed before role writes)" in capsys.readouterr().out
    else:
        assert roles == {(plugin / relative).relative_to(home).as_posix() for relative in payloads}
        assert directories == {plugin_key, plugin_key + "/agents"}
        assert all((plugin / relative).read_bytes() == data for relative, data in payloads.items())
        assert "roles plugin installed" in capsys.readouterr().out

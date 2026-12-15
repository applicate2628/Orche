"""Private Antigravity installation fixtures, never a native client or model."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from _module_loading_support import load_module

ROOT = Path(__file__).resolve().parents[1]
INSTALL = load_module(ROOT / "scripts/production_installer.py", "agy_lifecycle_installer")
ROLES = load_module(ROOT / "scripts/installation/antigravity_roles.py", "agy_lifecycle_roles")
OPT_OUT = "ORCHESTRARIUM_NO_HYPOTHESIS_HOOK"
ROLE_IDS = {
    "orche-planner",
    "orche-algorithm-scientist",
    "orche-computational-scientist",
    "orche-product-analyst",
    "orche-ux-designer",
    "orche-security-engineer",
    "orche-reliability-engineer",
}
PLANNER_DIGEST_0_1 = "71ceec85a1047cf579b79c345f76838c69a03bf290daf9e9353a2da2344cf2b8"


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


def test_committed_projection_finalization_reports_uncertain_application(tmp_path, monkeypatch, capsys):
    import hashlib
    import tempfile

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(INSTALL, "_resolve_global_home", lambda: home)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    dispose = INSTALL._InstallTransaction._dispose_image
    retained = []

    def fail_cleanup(transaction, path, image):
        if transaction.committed and path == transaction._temporary:
            retained.append(path)
            raise PermissionError(13, "fixture committed projection cleanup")
        return dispose(transaction, path, image)

    monkeypatch.setattr(INSTALL._InstallTransaction, "_dispose_image", fail_cleanup)
    assert INSTALL.install("antigravity", ["--global", "--no-hypothesis-hook"]) == 1
    result = capsys.readouterr()
    receipt = home / ".gemini/config/orchestrarium-antigravity" / INSTALL._PROVIDER_RECEIPT_NAME
    files = json.loads(receipt.read_bytes())["files"]
    assert files and all(hashlib.sha256((home / path).read_bytes()).hexdigest() == digest
                         for path, digest in files.items())
    assert len(retained) == 1 and retained[0].is_dir()
    assert "files and discovery installed" not in result.out
    assert "E_ROLLBACK_SETTLEMENT_FAILED" in result.err
    assert "E_INSTALL_POSTCOMMIT_UNRESOLVED" in result.err
    assert "Installation may be applied. Do not retry blindly." in result.err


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


def bundle_files(plugin):
    return {item.relative_to(plugin): item.read_bytes()
            for item in plugin.rglob("*") if item.is_file()}


def assert_managed_catalog(plugin, receipt, anchor):
    payloads = bundle_files(plugin)
    assert set(payloads) == {Path("plugin.json")} | {Path("agents") / f"{role}.md" for role in ROLE_IDS}
    manifest = json.loads(payloads[Path("plugin.json")])
    assert manifest["name"] == "orchestrarium-roles" and manifest["version"] == "0.2.0"
    for role in ROLE_IDS:
        header = payloads[Path("agents") / f"{role}.md"].decode("utf-8").split("\n---\n", 1)[0]
        assert f"name: {role}" in header.splitlines()
    keys = {((plugin / relative).relative_to(anchor).as_posix()): hashlib.sha256(payload).hexdigest()
            for relative, payload in payloads.items()}
    records = json.loads(receipt.read_bytes())["files"]
    prefix = plugin.relative_to(anchor).as_posix() + "/"
    assert {path: digest for path, digest in records.items() if path.startswith(prefix)} == keys
    return payloads


@pytest.mark.parametrize("scope", ["global", "project"])
def test_normal_install_projects_the_owned_role_plugin(tmp_path, monkeypatch, capsys, scope):
    home = tmp_path / "home"
    home.mkdir()
    project = None if scope == "global" else tmp_path / "project"
    if project is not None:
        project.mkdir()
        global_plugin = home / ".gemini/config/plugins/orchestrarium-roles"
        (global_plugin / "agents").mkdir(parents=True)
        (global_plugin / "plugin.json").write_bytes(b'{"name":"orchestrarium-roles","version":"1.0.0"}')
        (global_plugin / "agents/user-role.md").write_bytes(b"unowned global scope canary")
        global_before = bundle_files(global_plugin)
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
    assert "roles plugin planned" in preview
    assert "roles plugin installed" in installed and "activation not verified" in installed
    original = assert_managed_catalog(plugin, receipt, anchor)
    before = receipt.read_bytes()
    invoke_isolated(home, monkeypatch, capsys, project=project)
    assert receipt.read_bytes() == before and bundle_files(plugin) == original

    if project is None:
        relative = Path("agents/orche-ux-designer.md")
        role = plugin / relative
        role.write_bytes(b"local change")
        changed = invoke_isolated(home, monkeypatch, capsys)
        assert "roles plugin preserved" in changed
        assert bundle_files(plugin) == (original | {relative: b"local change"})
        assert receipt.read_bytes() == before
        role.write_bytes(original[relative])  # Restore only this disposable fixture.
    invoke_isolated(home, monkeypatch, capsys, "--uninstall", "--apply", project=project)
    assert not plugin.exists()
    if project is not None:
        assert bundle_files(global_plugin) == global_before
        assert not (home / ".gemini/config/orchestrarium-antigravity").exists()


def test_owned_planner_0_1_upgrades_without_changing_existing_role_or_lead(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    native = home / ".gemini/config"
    plugin = native / "plugins/orchestrarium-roles"
    lead = native / "orchestrarium-antigravity"
    receipt = lead / INSTALL._PROVIDER_RECEIPT_NAME
    planner = Path("agents/orche-planner.md")
    planner_before = ROLES.render_planner(ROOT).encode("utf-8")
    assert hashlib.sha256(planner_before).hexdigest() == PLANNER_DIGEST_0_1

    def legacy_payloads(_root, name):
        # Exact 0.1 manifest and Planner from the first installer-owned bundle.
        manifest = {
            "$schema": "https://antigravity.google/schemas/v1/plugin.json",
            "name": name,
            "displayName": "Orche Roles",
            "version": "0.1.0",
            "description": "Planning roles from the Orche project; no external tools or providers.",
        }
        manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
        return {planner: planner_before, Path("plugin.json"): manifest_bytes}

    load = INSTALL._load_module_from_path
    with monkeypatch.context() as old:
        def with_legacy_roles(name, path):
            if name == "orche_antigravity_roles":
                return SimpleNamespace(plugin_payloads=legacy_payloads)
            return load(name, path)

        old.setattr(INSTALL, "_load_module_from_path", with_legacy_roles)
        invoke_isolated(home, monkeypatch, capsys)
    assert bundle_files(plugin) == legacy_payloads(ROOT, "orchestrarium-roles")
    recorded_before = json.loads(receipt.read_bytes())
    lead_skill = lead / "skills/orchestrarium-lead/SKILL.md"
    lead_before = lead_skill.read_bytes()

    assert "roles plugin installed" in invoke_isolated(home, monkeypatch, capsys)
    assert assert_managed_catalog(plugin, receipt, home)[planner] == planner_before
    assert lead_skill.read_bytes() == lead_before
    recorded_after = json.loads(receipt.read_bytes())
    assert recorded_after["directories"] == recorded_before["directories"]
    assert recorded_after["configs"] == recorded_before["configs"]
    prior_other = {key: digest for key, digest in recorded_before["files"].items() if "/plugins/" not in key}
    assert {key: digest for key, digest in recorded_after["files"].items() if "/plugins/" not in key} == prior_other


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
            observed.append({path.stem for path in (plugin / "agents").glob("*.md")})
            assert not (plugin / "plugin.json").exists()
            assert not receipt.exists()
            raise OSError("synthetic interruption")
        return create(owner, relative, payload, **kwargs)

    monkeypatch.setattr(INSTALL._CreateOnlyMutablePath, "create_file", fail_manifest)
    invoke_isolated(home, monkeypatch, capsys, expected=1)
    assert observed == [ROLE_IDS]
    assert not (plugin / "plugin.json").exists() and not receipt.exists()


def test_role_bundle_retention_uses_only_its_original_image():
    uninstall = load_module(ROOT / "scripts/installation/uninstall.py", "agy_uninstall_role_bundle")
    anchor = Path("project")
    relative = Path(".agents/plugins/orchestrarium-roles")
    root = anchor / relative
    parent = object()
    parents = ((root.parent, parent),)
    image = {root: object(), root / "plugin.json": object()}
    absence = {}
    held = root.with_name("retained")
    retained, checked = [], []

    def check_parent(path, witness):
        assert (path, witness) == parents[0]
        return True

    def check_image(path, selected):
        assert path == root and (selected is image or selected is absence)
        return current

    def relocate(selected, source, target):
        return {target / member.relative_to(source): node for member, node in selected.items()}

    def retain(*args, **kwargs):
        retained.append((args, kwargs))
        if refusal is not None:
            raise refusal
        return effect

    owner = SimpleNamespace(
        destination=lambda path, **_options: anchor / path,
        transaction=SimpleNamespace(
            _node_metadata_matches=check_parent, _image_matches=check_image,
            _assert_readonly_parents=lambda witness: check_parent(*witness[0]),
            _relocate=relocate, assert_effect_current=checked.append,
        ),
        retain_path=retain,
    )
    effect = SimpleNamespace(owner=owner, location=root, before=image, actual={},
                             retained=held, retained_state=relocate(image, root, held))
    plan = (relative, parents, image)
    current = False
    refusal = None
    assert uninstall._retain_current_role_plugin(INSTALL, owner, plan) == (False, None)
    assert not retained

    current = True
    refusal = INSTALL._ExactRetentionSourceChanged("pre-effect comparison refused")
    assert uninstall._retain_current_role_plugin(INSTALL, owner, plan) == (False, None)

    refusal = ValueError("exact retained image unconfirmed")
    with pytest.raises(ValueError, match="retained image unconfirmed") as result:
        uninstall._retain_current_role_plugin(INSTALL, owner, plan)
    assert result.value is refusal

    refusal = None
    accepted, witness = uninstall._retain_current_role_plugin(INSTALL, owner, plan)
    assert accepted and witness is effect
    assert retained == [((relative, image), {"exact_source_image": True})] * 3
    uninstall._assert_role_plugin_retirement(owner, plan, witness)
    assert checked == [effect]
    with pytest.raises(ValueError, match="exact role bundle retention witness"):
        uninstall._assert_role_plugin_retirement(owner, plan, None)

    absence_plan = (relative, parents, absence)
    assert uninstall._retain_current_role_plugin(INSTALL, owner, absence_plan) == (True, None)
    uninstall._assert_role_plugin_retirement(owner, absence_plan, None)
    assert len(retained) == 3 and len(checked) == 1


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
               else plugin / "agents/orche-ux-designer.md")
    if drift == "modified-role":
        assert foreign.is_file()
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

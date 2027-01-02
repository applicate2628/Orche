"""Qualification-only native consumers: real readers and planner, inert images, no child."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from _filesystem_fixture_support import _make_directory_junction, _make_file_symlink
from test_bundle_publication_matcher import SOURCE, build_combined, combined, payload
from test_publication_match_manifest import windows_matcher
from test_publication_native_effects import load_scanner


@pytest.fixture
def journal(payload, combined):
    # Reuse the inert classification header; set only the DLL characteristic.
    image = bytearray(payload.candidate.read_bytes())
    image[87] |= 0x20
    notice = b"Synthetic journal notice\n"
    (combined.assets / "orche-hotship-journal.dll").write_bytes(image)
    (combined.assets / "HOTSHIP-JOURNAL-NOTICES.txt").write_bytes(notice)
    record = {k: combined.record[k] for k in (
        "schemaVersion", "target", "profile", "nativeSourceSha256", "cargoLockSha256")}
    record.update(feature="hotship-journal-module", librarySha256=hashlib.sha256(image).hexdigest(),
                  noticesSha256=hashlib.sha256(notice).hexdigest())
    raw = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()
    (combined.assets / "hotship-journal-build.json").write_bytes(raw)
    return dict(journal_assets=combined.assets, journal_build_sha256=hashlib.sha256(raw).hexdigest())


def test_journal_does_not_promote_retention_only_bundle(payload, combined, journal, tmp_path):
    root = build_combined(payload, combined, **journal)
    launcher = payload.launcher
    python = root / "python/python.exe"
    data = launcher._manifest(root, retain_only=True)
    assert data["schemaVersion"] == 9 and "nativeJournal" in data
    assert launcher.resolve_launch(root, python, retain_only=True) == (python, root / "launch.py")
    with pytest.raises(ValueError):
        launcher.resolve_launch(root, python)
    with pytest.raises(ValueError):
        launcher.resolve_retained_reminder(root, release="development", digest=payload.digest)
    with pytest.raises(ValueError):
        windows_matcher()(python)
    dest = tmp_path / "promotion"
    with pytest.raises(ValueError):
        payload.builder.build(
            root / "app", root / "python", dest, target=data["target"], release=data["release"],
            runtime_evidence=root / data["runtimeEvidence"], _retaining=True, _development_operations=True,
            native_operations_assets=root / "native", journal_assets=root / "native",
            native_operations_build_sha256=data["nativeOperations"]["buildRecordSha256"],
            journal_build_sha256=data["nativeJournal"]["buildRecordSha256"])
    assert not dest.exists()


def test_development_requires_journal(payload, combined):
    with pytest.raises(ValueError):
        build_combined(payload, combined, _development_operations=True)
    assert not combined.output.exists()


@pytest.mark.usefixtures("isolated_standalone_review_modules")
def test_development_scanner_binds_only_publication_match(payload, combined, journal, monkeypatch):
    root = build_combined(payload, combined, _development_operations=True, **journal)
    scanner = load_scanner()
    wire = windows_matcher().__globals__
    create = AsyncMock(side_effect=OSError("stop before creating the child"))
    monkeypatch.setattr(sys, "executable", str(root / "python/python.exe"))
    monkeypatch.setattr(scanner, "__injected_matcher_wire__", wire, raising=False)
    monkeypatch.setattr(scanner, "_create_owned_async_process", create)
    monkeypatch.setattr(scanner, "_history_blob_stage_owner", lambda: pytest.fail("unexpected fallback"))
    selection = scanner.RangeSelection("origin", "main", "HEAD", "0" * 40, ())

    async def acquire():
        deadline = asyncio.get_running_loop().time() + 5
        result = await scanner._acquire_history(selection, None, False, None, deadline)
        return result.failure_id, result.reason

    exe = str(root / "native/orche-native.exe")
    assert asyncio.run(acquire()) == ("PS-MSG-READ", "matcher-worker")
    create.assert_awaited_once()
    assert create.await_args.args == ((exe, "publication-match"),)
    with pytest.raises(ValueError):
        wire["matcher_argv"]((exe, "mcp-usage-reminder"))
    manifest = root / "bundle.json"
    raw = manifest.read_bytes()
    manifest.write_bytes(raw.ljust(16385, b" "))
    create.reset_mock()
    assert asyncio.run(acquire()) == ("PS-MSG-READ", "matcher-package")
    data = json.loads(raw)
    data["nativeOperations"]["argv"] = ["mcp-usage-reminder"]
    manifest.write_text(json.dumps(data), encoding="ascii")
    assert asyncio.run(acquire()) == ("PS-MSG-READ", "matcher-package")
    create.assert_not_called()


@pytest.mark.skipif(os.name != "nt", reason="native Windows linked-profile preview")
@pytest.mark.parametrize("binding", ["file", "profile"])
def test_development_preview_replaces_only_sessionstart_reminder(payload, combined, journal, tmp_path, monkeypatch, binding):
    from test_hook_runtime_installers import HELPER, PRODUCTION_INSTALLER as installer

    marker = "mcp-usage-reminder"
    for name in ("check-hook-health.py", "install-hypothesis-hook.py", "universal_hooks_manifest.py"):
        (combined.source / "scripts" / name).write_bytes((SOURCE / "scripts" / name).read_bytes())
    lead = Path("src.codex/skills/lead")
    for _, script, _, _ in installer._hook_specs("codex", combined.source / lead):
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_bytes(b"# inert hook\n")
    built = build_combined(payload, combined, _development_operations=True, **journal)
    retained = tmp_path / "retained release"
    python, _ = payload.launcher.retain_bundle(built, retained)
    app = retained / "app"
    assert payload.launcher._manifest(retained)["schemaVersion"] == 10
    assert payload.launcher.resolve_launch(retained, python) == (python, app / "install.py")
    with pytest.raises(ValueError):
        payload.launcher.resolve_retained_reminder(retained, release="development", digest="0" * 64)
    monkeypatch.setattr(sys, "executable", str(python))
    health = installer._hook_health_module(app)
    specs = installer._hook_specs("codex", app / lead)
    groups = {"SessionStart": [{"hooks": [{"type": "command", "command": "foreign-user-handler"}]}]}
    for stem, script, event, matcher in specs:
        entries = groups.setdefault("stop" if stem == "check-passive-polling-stop" else event, [])
        if stem == marker:
            assert (event, matcher) == ("SessionStart", None)
            slot = len(entries)
        target = HELPER.resolve_hook_target(str(script), "windows", "codex")
        entries.append(HELPER.build_codex_entry(target, "windows", event, matcher,
                                                installer._CODEX_HOOK_STATUS_MESSAGES[stem]))
    profile = tmp_path / "home/.codex"
    shared = tmp_path / "shared/hooks.json"
    shared.parent.mkdir()
    shared.write_bytes(HELPER.encode_hook_config({"hooks": groups}))
    alias = profile / "hooks.json"
    if binding == "file":
        _make_file_symlink(alias, shared)
    else:
        # The inventory and settings now share a physical directory. Only
        # the logical profile directory is a reparse point.
        _make_directory_junction(profile, shared.parent)
    settings = profile / "config.toml"
    settings.write_bytes(b"# unrelated settings\n")
    inventory = shared.parent / health.INVENTORY_NAME
    health.write_codex_inventory(target=alias, specs=specs, inventory_path=inventory, host_os="windows", portable=True)
    before = {p: p.read_bytes() for p in (shared, inventory, settings)}
    render, plans = health._render_codex_inventory, []

    def observe(data, **options):
        result = render(data, **options)
        plans.append((data, options, json.loads(result)))
        return result

    def preflight(args, _root):
        assert "--validate-only" in args or "--test-transaction-preflight" in args
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(health, "_render_codex_inventory", observe)
    monkeypatch.setattr(installer, "_hook_health_module", lambda root: health)
    monkeypatch.setattr(installer, "_run", preflight)
    monkeypatch.setattr(installer, "_resolve_codex_hook_client", lambda *_: pytest.fail("unexpected client"))
    installer._apply_shared_hooks_only(app, profile, dry_run=True, previous_release=retained,
                                       native_selection=("development", payload.digest))
    (data, options, planned), = plans
    handler = data["hooks"]["SessionStart"][slot]["hooks"][0]
    exe, selector = health._command_argv(handler, "codex", "windows")
    assert Path(exe) == retained / "native/orche-native.exe" and selector == marker
    groups["SessionStart"][slot]["hooks"][0]["command"] = handler["command"]
    assert data == {"hooks": groups}
    expected = json.loads(before[inventory])
    row, = (r for r in expected["hooks"] if r["stem"] == marker)
    identity = json.loads(row["identity"])
    identity["command"] = Path(exe).as_posix().casefold() + "\0" + marker
    row["identity"] = json.dumps(identity, sort_keys=True, separators=(",", ":"))
    assert planned == expected
    for selector in ("publication-match", marker.upper()):
        handler["command"] = health.serialize_windows_hook_command((exe, selector))
        with pytest.raises(ValueError):
            render(data, **options)
    if binding == "file":
        assert alias.is_symlink()
    else:
        assert installer._is_directory_junction(profile) and not alias.is_symlink()
    assert alias.resolve() == shared
    assert {p: p.read_bytes() for p in before} == before

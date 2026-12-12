"""Private Antigravity installation fixtures, never a native client or model."""
import json
import os
from pathlib import Path
import subprocess
import sys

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

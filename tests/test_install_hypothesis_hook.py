"""Regression tests for scripts/install-hypothesis-hook.py.

Covers the cases listed in the architecture review of commit 79aa5eb:
  - install into empty file / non-existent file
  - idempotent re-install
  - preservation of user-owned keys and other hooks
  - duplicate marker entries are collapsed on install / removed on uninstall
  - --remove cleans only our entry; opt-out env var does NOT block --remove
  - ORCHESTRARIUM_NO_HYPOTHESIS_HOOK blocks install but NOT remove
  - shlex-quoted script paths defend against command injection
  - malformed-but-valid JSON (non-list entry["hooks"]) is handled without crash
  - symlink target is written through (link preserved, real target updated)
"""

from __future__ import annotations

import ast
import json
import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path, PureWindowsPath
from unittest.mock import patch
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOK_INSTALLER = REPO_ROOT / "scripts" / "install-hypothesis-hook.py"
PY_SCRIPT_PATH = REPO_ROOT / "scripts" / "universal-hooks" / "scripts" / "check-bugfix-discipline.py"
SCRIPT_PATH = str(PY_SCRIPT_PATH)
STOP_PY_SCRIPT_PATH = (
    REPO_ROOT / "scripts" / "universal-hooks" / "scripts" / "check-passive-polling-stop.py"
)
STOP_SCRIPT_PATH = str(STOP_PY_SCRIPT_PATH)
REMINDER_PY_SCRIPT_PATH = (
    REPO_ROOT / "scripts" / "universal-hooks" / "scripts" / "mcp-usage-reminder.py"
)
REMINDER_SCRIPT_PATH = str(REMINDER_PY_SCRIPT_PATH)

SPEC = importlib.util.spec_from_file_location("install_hypothesis_hook", HOOK_INSTALLER)
assert SPEC and SPEC.loader
HOOK_MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = HOOK_MODULE
SPEC.loader.exec_module(HOOK_MODULE)


def run_installer(
    target: Path,
    *extra: str,
    platform: str = "claude",
    host_os: str = "posix",
    script_path: str = str(PY_SCRIPT_PATH),
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    if host_os == "windows" and os.name != "nt":
        raise unittest.SkipTest(
            "Windows CLI interpreter admission requires native Windows; "
            "portable target serialization is tested separately"
        )
    cmd = [
        sys.executable,
        str(HOOK_INSTALLER),
        "--target",
        str(target),
        "--platform",
        platform,
        "--host-os",
        host_os,
        "--script-path",
        script_path,
    ]
    cmd.extend(extra)
    full_env = os.environ.copy()
    full_env.pop("ORCHESTRARIUM_NO_HYPOTHESIS_HOOK", None)
    if env:
        full_env.update(env)
    return subprocess.run(cmd, capture_output=True, text=True, env=full_env)


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _fixture_codex_command(executable: str, script: Path, host_os: str = "windows") -> str:
    # Ownership tests consume real writer output; shell encoding has independent
    # native-oracle and literal legacy-byte tests in test_windows_hook_unicode.
    tokens = ((PureWindowsPath(executable).as_posix(), PureWindowsPath(script).as_posix())
              if host_os == "windows" else (executable, str(script)))
    target = HOOK_MODULE.HookTarget(tokens[0], (tokens[1],))
    return HOOK_MODULE.build_codex_entry(target, host_os)["hooks"][0]["command"]


class TestInstallHypothesisHook(unittest.TestCase):

    def test_legacy_witness_keeps_path_and_descriptor_clocks_separate(self) -> None:
        """Windows lstat ctime and fstat ctime need not denote the same clock."""
        from scripts import production_installer as producer
        value = self.tmpdir.stat()
        fields = {name: getattr(value, name) for name in dir(value) if name.startswith("st_")}
        fields.setdefault("st_birthtime_ns", fields["st_ctime_ns"])
        fields.setdefault("st_file_attributes", 0)
        before = SimpleNamespace(**fields)
        opened_fields = dict(fields, st_ctime_ns=fields["st_ctime_ns"] + 50_000_000)
        opened = SimpleNamespace(**opened_fields)
        matches = producer._legacy_hook_metadata_matches
        self.assertTrue(matches(before, opened, opened, before, windows=True))
        self.assertFalse(matches(before, opened, opened, before, windows=False))
        for key in ("st_dev", "st_ino", "st_mode", "st_size", "st_mtime_ns",
                    "st_ctime_ns", "st_birthtime_ns", "st_file_attributes"):
            changed = SimpleNamespace(**dict(opened_fields, **{key: opened_fields[key] + 1}))
            self.assertFalse(matches(before, opened, changed, before, windows=True), key)
            changed_path = SimpleNamespace(**dict(fields, **{key: fields[key] + 1}))
            self.assertFalse(matches(before, opened, opened, changed_path, windows=True), key)

    def test_windows_case_equivalent_target_updates_without_duplicate(self) -> None:
        marker = "check-bugfix-discipline"
        old = {"type": "command", "command": r'python "C:\MANAGED\CHECK-BUGFIX-DISCIPLINE.PY"', "statusMessage": "old"}
        new = {"type": "command", "command": r'python "c:\managed\check-bugfix-discipline.py"', "statusMessage": "new"}
        data = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [old]}]}}
        self.assertTrue(HOOK_MODULE.install(data, {"matcher": "Bash", "hooks": [new]}, "PreToolUse", marker,
                                            platform="codex", host_os="windows"))
        self.assertEqual(data["hooks"]["PreToolUse"][0]["hooks"], [new])

    def test_verified_legacy_witness_rejects_changed_bytes_and_binds_old_codex_root(self) -> None:
        from scripts import production_installer as producer
        marker = "check-bugfix-discipline"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / "current"
            old_provider = root / "project/.codex"
            legacy = old_provider / "skills/lead/scripts/check-bugfix-discipline.ps1"
            legacy.parent.mkdir(parents=True)
            legacy.write_bytes(b"synthetic-pinned-legacy\n")
            digest = hashlib.sha256(legacy.read_bytes()).hexdigest()
            witnesses = {}
            with patch.dict(producer._CODEX_RETIRED_PS1, {"skills/lead/scripts/" + legacy.name: digest}):
                targets = producer._verified_legacy_hook_targets("codex", package, {marker},
                                                                  legacy_provider_root=old_provider, witnesses=witnesses)
                self.assertEqual(targets, {marker: {str(legacy)}})
                producer._recheck_legacy_hook_targets("codex", package, marker, witnesses, old_provider)
                legacy.write_bytes(b"changed-before-merge\n")
                with self.assertRaisesRegex(ValueError, "verified legacy hook artifact changed"):
                    producer._recheck_legacy_hook_targets("codex", package, marker, witnesses, old_provider)

    def test_codex_remove_refuses_shift_of_foreign_handler_slot(self) -> None:
        marker = "check-bugfix-discipline"
        managed_path = "/managed/check-bugfix-discipline.py"
        owned = {"type": "command", "command": f"python {managed_path}"}
        foreign = {"type": "command", "command": "user-hook --custom"}
        entry = {"matcher": "Bash", "hooks": [owned]}
        for exact in (True, False):
            with self.subTest(exact=exact):
                data = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [owned, foreign]}]}}
                before = HOOK_MODULE.encode_hook_config(data)
                with self.assertRaisesRegex(ValueError, "E_CODEX_HOOK_SLOT_SHIFT"):
                    HOOK_MODULE.remove(
                        data, "PreToolUse", marker, platform="codex",
                        expected_entry=entry if exact else None,
                        managed_targets={marker: {managed_path}},
                    )
                self.assertEqual(HOOK_MODULE.encode_hook_config(data), before)

    def test_codex_install_refuses_dedup_or_relocation_that_shifts_foreign_slot(self) -> None:
        marker = "check-bugfix-discipline"
        command = "python /managed/check-bugfix-discipline.py"
        owned = {"type": "command", "command": command}
        foreign = {"type": "command", "command": "user-hook --custom"}
        for matcher, handlers in (("Bash", [owned, dict(owned), foreign]),
                                  ("ChangedTool", [owned, foreign])):
            with self.subTest(matcher=matcher):
                data = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": handlers}]}}
                before = HOOK_MODULE.encode_hook_config(data)
                new = {"matcher": matcher, "hooks": [{"type": "command", "command": command,
                                                       "statusMessage": "updated"}]}
                with self.assertRaisesRegex(ValueError, "E_CODEX_HOOK_SLOT_SHIFT"):
                    HOOK_MODULE.install(data, new, "PreToolUse", marker, platform="codex")
                self.assertEqual(HOOK_MODULE.encode_hook_config(data), before)

    def test_codex_update_same_slot_and_remove_trailing_owned_handler(self) -> None:
        marker = "check-bugfix-discipline"
        managed_path = "/managed/check-bugfix-discipline.py"
        owned = {"type": "command", "command": f"python {managed_path}"}
        foreign = {"type": "command", "command": "user-hook --custom"}
        new_handler = {**owned, "statusMessage": "updated"}
        new = {"matcher": "Bash", "hooks": [new_handler]}
        data = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [owned, foreign]}]}}
        self.assertTrue(HOOK_MODULE.install(data, new, "PreToolUse", marker, platform="codex"))
        self.assertEqual(data["hooks"]["PreToolUse"][0]["hooks"], [new_handler, foreign])

        for exact in (True, False):
            with self.subTest(exact=exact):
                group = {"matcher": "Bash", "hooks": [foreign, new_handler]}
                data = {"hooks": {"PreToolUse": [group]}}
                self.assertTrue(HOOK_MODULE.remove(
                    data, "PreToolUse", marker, platform="codex",
                    expected_entry=new if exact else None,
                    managed_targets={marker: {managed_path}},
                ))
                self.assertEqual(data["hooks"]["PreToolUse"][0]["hooks"], [foreign])

    def test_marker_only_remove_uses_logical_package_and_preserves_foreign(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            for platform in ("codex", "claude"):
                with self.subTest(platform=platform):
                    config_dir = project / (".codex" if platform == "codex" else ".claude")
                    config_dir.mkdir(parents=True, exist_ok=True)
                    target = config_dir / ("hooks.json" if platform == "codex" else "settings.json")
                    package = project / (".agents/skills/lead" if platform == "codex" else ".claude/agents")
                    managed = (package / "scripts/check-bugfix-discipline.py").as_posix()
                    foreign = (project / "user/check-bugfix-discipline.py").as_posix()
                    def handler(path):
                        return ({"type": "command", "command": "python " + path} if platform == "codex"
                                else {"type": "command", "command": "python", "args": [path]})
                    user = handler(foreign)
                    target.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [user, handler(managed)]}]}}), encoding="utf-8")
                    result = subprocess.run([sys.executable, "-B", str(HOOK_INSTALLER), "--target", str(target),
                                             "--platform", platform, "--host-os", "posix", "--remove",
                                             "--script-marker", "check-bugfix-discipline", "--script-path", ""],
                                            capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(load_json(target)["hooks"]["PreToolUse"][0]["hooks"], [user])

    def test_verified_legacy_package_leaf_migrates_without_adopting_unknown(self) -> None:
        from scripts import production_installer as producer
        marker = "check-bugfix-discipline"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            scripts = root / "scripts"
            scripts.mkdir()
            legacy = scripts / (marker + ".sh")
            legacy.write_bytes(b"synthetic-owned-legacy\n")
            digest = hashlib.sha256(legacy.read_bytes()).hexdigest()
            with patch.dict(producer._CODEX_RETIRED_SH, {"scripts/" + legacy.name: digest}):
                proven = producer._verified_legacy_hook_targets("codex", root, {marker})
            self.assertEqual(proven, {marker: {str(legacy)}})
            foreign = {"type": "command", "command": "bash /unknown/" + legacy.name}
            known = {"type": "command", "command": "bash " + legacy.as_posix()}
            data = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [foreign, known]}]}}
            entry = {"matcher": "Bash", "hooks": [{"type": "command", "command": "python " + (scripts / (marker + ".py")).as_posix()}]}
            self.assertTrue(HOOK_MODULE.install(data, entry, "PreToolUse", marker,
                                                platform="codex", managed_targets=proven))
            self.assertEqual(data["hooks"]["PreToolUse"][0]["hooks"][0], foreign)
            self.assertEqual(data["hooks"]["PreToolUse"][0]["hooks"][1], entry["hooks"][0])

    def test_install_preserves_user_marker_collisions_and_updates_current_runner(self) -> None:
        marker = "check-git-push-gate"
        for platform in ("codex", "claude"):
            with self.subTest(platform=platform):
                def handler(path, status):
                    if platform == "codex":
                        return {"type": "command", "command": "python " + path,
                                "statusMessage": status, "custom": status}
                    return {"type": "command", "command": "python", "args": [path],
                            "statusMessage": status, "custom": status}

                foreign = [handler("/user/" + name, name) for name in (
                    "check-git-push-gate-custom.py", "my-check-git-push-gate.py",
                    "check-git-push-gate-runner.py",
                )]
                current = handler("/managed/check-git-push-gate-runner.py", "old")
                replacement = handler("/managed/check-git-push-gate-runner.py", "new")
                data = {"hooks": {"PreToolUse": [{"matcher": "Bash", "groupMetadata": "keep",
                                                   "hooks": [*foreign, current]}]}}
                entry = {"matcher": "Bash", "hooks": [replacement]}
                self.assertTrue(HOOK_MODULE.install(data, entry, "PreToolUse", marker, platform=platform))
                group = data["hooks"]["PreToolUse"][0]
                self.assertEqual(group["groupMetadata"], "keep")
                self.assertEqual(group["hooks"][:3], foreign)
                self.assertEqual(group["hooks"][3]["statusMessage"], "new")
                self.assertFalse(HOOK_MODULE.install(data, entry, "PreToolUse", marker, platform=platform))

    def test_owned_handler_update_preserves_mixed_groups_and_codex_slots(self) -> None:
        for matcher in ("Bash", "ChangedTool"):
            with self.subTest(matcher=matcher):
                owned = {"type": "command", "command": "python /hooks/check-bugfix-discipline.py",
                         "statusMessage": "Old status", "timeout": 9}
                foreign = {"command": "foreign-tool --label check-bugfix-discipline.py",
                           "description": "check-bugfix-discipline", "custom": True}
                later = {"matcher": "Later", "hooks": [{"command": "later-tool"}]}
                data = {"hooks": {"PreToolUse": [
                    {"matcher": "Bash", "groupMetadata": "keep", "hooks": [foreign, owned]},
                    {"matcher": "Bash", "hooks": [dict(owned)]}, later,
                ]}}
                new = {"matcher": matcher, "hooks": [{"type": "command",
                       "command": "python /hooks/check-bugfix-discipline.py", "statusMessage": "New status"}]}
                self.assertTrue(HOOK_MODULE.install(data, new, "PreToolUse", "check-bugfix-discipline", platform="codex"))
                groups = data["hooks"]["PreToolUse"]
                self.assertEqual(groups[0]["groupMetadata"], "keep")
                self.assertEqual(groups[0]["matcher"], "Bash")
                self.assertEqual(groups[0]["hooks"][0], foreign)
                self.assertEqual(groups[1], {"matcher": "Bash", "hooks": []})
                self.assertEqual(groups[2], later)
                current = groups[0]["hooks"][1] if matcher == "Bash" else groups[3]["hooks"][0]
                self.assertEqual(current["timeout"], 9)
                self.assertEqual(current["statusMessage"], "New status")
                before = json.dumps(data, sort_keys=True)
                self.assertFalse(HOOK_MODULE.install(data, new, "PreToolUse", "check-bugfix-discipline", platform="codex"))
                self.assertEqual(json.dumps(data, sort_keys=True), before)

    def test_malformed_owned_input_does_not_mutate_registration(self) -> None:
        data = {"hooks": {"Stop": [{"hooks": [{"command": "python", "args": "/hooks/check-bugfix-discipline.py"}]}]}}
        before = json.dumps(data)
        with self.assertRaisesRegex(ValueError, "owned hook could not be parsed"):
            HOOK_MODULE.install(data, {"hooks": [{"command": "python", "args": ["/hooks/check-bugfix-discipline.py"]}]},
                                "Stop", "check-bugfix-discipline", platform="claude")
        self.assertEqual(json.dumps(data), before)

    def test_health_deployment_is_self_contained_and_writer_requires_its_owner(self) -> None:
        health_path = self.tmpdir / "check-hook-health.py"
        shutil.copyfile(REPO_ROOT / "scripts/check-hook-health.py", health_path)
        health_spec = importlib.util.spec_from_file_location("isolated_health_owner", health_path)
        health = importlib.util.module_from_spec(health_spec)
        sys.modules[health_spec.name] = health
        health_spec.loader.exec_module(health)
        self.assertEqual(health.classify_hook_invocation(
            {"command": "python /hooks/check-bugfix-discipline.py"}, {"check-bugfix-discipline"}, "codex", "posix",
            {"check-bugfix-discipline": {"/hooks/check-bugfix-discipline.py"}},
        ).kind, "current-owned")
        isolated = self.tmpdir / "source-without-owner"
        isolated.mkdir()
        writer = isolated / HOOK_INSTALLER.name
        shutil.copyfile(HOOK_INSTALLER, writer)
        self.target.write_text('{"userMetadata":true}\n', encoding="utf-8")
        before = self.target.read_bytes()
        result = subprocess.run([sys.executable, "-B", str(writer), "--target", str(self.target),
                                 "--platform", "claude", "--script-path", str(PY_SCRIPT_PATH)],
                                capture_output=True, text=True, timeout=15)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("hook invocation owner could not be loaded", result.stderr)
        self.assertEqual(self.target.read_bytes(), before)

    def setUp(self) -> None:
        self.tmpdir = Path(tempfile.mkdtemp(prefix="orch-hook-test-"))
        self.target = self.tmpdir / "settings.json"

    def _profile_python(self, host_os: str) -> str:
        if host_os != "windows" or os.name == "nt":
            return sys.executable
        # Resolution/serialization fixture only; this file is never executed.
        # Real Windows CLI cases run with the actual interpreter on Windows.
        fixture = self.tmpdir / "python.exe"
        fixture.write_bytes(b"synthetic regular executable-path fixture")
        return str(fixture)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_install_into_empty_posix_claude_exec_form(self) -> None:
        result = run_installer(self.target)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = load_json(self.target)
        pretool = data["hooks"]["PreToolUse"]
        self.assertEqual(len(pretool), 1)
        hook = pretool[0]["hooks"][0]
        # Claude POSIX = direct exec form (args array, no shell interpretation).
        self.assertEqual(Path(hook["command"]), Path(sys.executable))
        self.assertEqual(hook["args"], ["-B", str(PY_SCRIPT_PATH.resolve())])
        # Matcher fires on code-mutating tool calls (script self-filters on
        # bug-context from session transcript). No `if` filter anymore — the
        # decision lives inside the script, not in the hook permission rule.
        self.assertEqual(data["hooks"]["PreToolUse"][0]["matcher"], "Edit|Write|NotebookEdit|apply_patch")
        self.assertNotIn("if", hook)

    def test_install_claude_windows_python_exec_form(self) -> None:
        result = run_installer(
            self.target,
            host_os="windows",
            script_path=str(PY_SCRIPT_PATH),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = load_json(self.target)
        hook = data["hooks"]["PreToolUse"][0]["hooks"][0]
        self.assertEqual(Path(hook["command"]), Path(sys.executable))
        self.assertEqual(hook["args"], ["-B", str(PY_SCRIPT_PATH.resolve())])
        self.assertNotIn("bash", hook["command"])
        self.assertNotIn("powershell", hook["command"].casefold())
        self.assertNotIn("if", hook)

    def test_install_with_custom_tool_matcher(self) -> None:
        # --tool-matcher overrides the default regex for a hook that must fire
        # on a different tool set (e.g. a Bash/shell-command guard such as the
        # no-trash-in-repo hook). The default path (no --tool-matcher) stays
        # "Edit|Write|NotebookEdit|apply_patch" — covered by the empty-install
        # test above — so existing hooks are unaffected by this new option.
        result = run_installer(
            self.target,
            "--script-marker",
            "check-no-trash-in-repo",
            "--tool-matcher",
            "Bash",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = load_json(self.target)
        self.assertEqual(data["hooks"]["PreToolUse"][0]["matcher"], "Bash")

    def test_custom_matcher_coexists_with_default_matcher_hook(self) -> None:
        # A custom-matcher hook and a default-matcher hook register as two
        # separate PreToolUse entries (idempotency keys on script-marker, not
        # matcher); the default entry keeps the shared regex unchanged.
        run_installer(self.target, "--script-marker", "check-bugfix-discipline")
        run_installer(
            self.target,
            "--script-marker",
            "check-no-trash-in-repo",
            "--tool-matcher",
            "Bash",
        )
        data = load_json(self.target)
        matchers = sorted(e["matcher"] for e in data["hooks"]["PreToolUse"])
        self.assertEqual(matchers, ["Bash", "Edit|Write|NotebookEdit|apply_patch"])

    def test_install_codex_posix_shell_form(self) -> None:
        result = run_installer(self.target, platform="codex")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = load_json(self.target)
        hook = data["hooks"]["PreToolUse"][0]["hooks"][0]
        # Codex always shell form (no `args` field supported)
        self.assertNotIn("args", hook)
        self.assertIn(Path(sys.executable).name, hook["command"])
        self.assertIn(SCRIPT_PATH, hook["command"])

    def test_install_generic_posix_exec_form(self) -> None:
        result = run_installer(self.target, platform="generic")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = load_json(self.target)
        entry = data["hooks"]["PreToolUse"][0]
        hook = entry["hooks"][0]
        self.assertEqual(entry["matcher"], "Edit|Write|NotebookEdit|apply_patch")
        self.assertEqual(Path(hook["command"]), Path(sys.executable))
        self.assertEqual(hook["args"], ["-B", str(PY_SCRIPT_PATH.resolve())])
        self.assertNotIn("if", hook)

    def test_codex_windows_writes_direct_python_entry(self) -> None:
        result = run_installer(
            self.target,
            platform="codex",
            host_os="windows",
            script_path=str(PY_SCRIPT_PATH),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.target.exists(), "Codex+Windows must write hooks.json entry")
        data = load_json(self.target)
        hook = data["hooks"]["PreToolUse"][0]["hooks"][0]
        self.assertNotIn("args", hook)
        self.assertIn(Path(sys.executable).name.casefold(), hook["command"].casefold())
        self.assertIn(".py", hook["command"].casefold())
        self.assertIn("check-bugfix-discipline", hook["command"])
        self.assertNotIn("powershell", hook["command"].casefold())
        self.assertNotIn(".ps1", hook["command"].casefold())

    def test_codex_windows_rejects_shell_expansion_in_python_path(self) -> None:
        quoted_dir = self.tmpdir / "unsafe$expansion"
        quoted_dir.mkdir()
        python_path = quoted_dir / "check-bugfix-discipline.py"
        python_path.write_text("", encoding="utf-8")
        result = run_installer(
            self.target,
            platform="codex",
            host_os="windows",
            script_path=str(python_path),
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsupported Windows hook command token", result.stderr)

    def test_install_sessionstart_hook_entry_shape(self) -> None:
        result = run_installer(
            self.target,
            "--hook-event",
            "SessionStart",
            "--script-marker",
            "mcp-usage-reminder",
            script_path=REMINDER_SCRIPT_PATH,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = load_json(self.target)
        entries = data["hooks"]["SessionStart"]
        self.assertEqual(len(entries), 1)
        self.assertNotIn("matcher", entries[0])
        hook = entries[0]["hooks"][0]
        self.assertEqual(Path(hook["command"]), Path(sys.executable))
        self.assertEqual(hook["args"], ["-B", str(REMINDER_PY_SCRIPT_PATH.resolve())])
        self.assertIn("mcp-usage-reminder", hook["args"][-1])

    def test_install_posttooluse_hook_uses_default_matcher_for_all_platforms(self) -> None:
        for platform in ("claude", "codex", "generic"):
            with self.subTest(platform=platform):
                target = self.tmpdir / f"{platform}-default.json"
                result = run_installer(
                    target,
                    "--hook-event",
                    "PostToolUse",
                    "--script-marker",
                    "posttooluse-default",
                    platform=platform,
                    script_path=REMINDER_SCRIPT_PATH,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                entries = load_json(target)["hooks"]["PostToolUse"]
                self.assertEqual(len(entries), 1)
                self.assertEqual(entries[0]["matcher"], "Edit|Write|NotebookEdit|apply_patch")
                hook = entries[0]["hooks"][0]
                if platform == "codex":
                    self.assertNotIn("args", hook)
                    self.assertIn("mcp-usage-reminder", hook["command"])
                else:
                    self.assertEqual(Path(hook["command"]), Path(sys.executable))
                    self.assertEqual(hook["args"], ["-B", str(REMINDER_PY_SCRIPT_PATH.resolve())])

    def test_install_posttooluse_hook_uses_custom_matcher_for_all_platforms(self) -> None:
        for platform in ("claude", "codex", "generic"):
            with self.subTest(platform=platform):
                target = self.tmpdir / f"{platform}-custom.json"
                result = run_installer(
                    target,
                    "--hook-event",
                    "PostToolUse",
                    "--script-marker",
                    "posttooluse-custom",
                    "--tool-matcher",
                    "Bash",
                    platform=platform,
                    script_path=REMINDER_SCRIPT_PATH,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                entries = load_json(target)["hooks"]["PostToolUse"]
                self.assertEqual(len(entries), 1)
                self.assertEqual(entries[0]["matcher"], "Bash")

    def test_retired_codex_audit_removes_only_exact_handler(self) -> None:
        script = self.tmpdir / "hooks" / "check-mcp-momentum.py"
        command = _fixture_codex_command(sys.executable, script)
        matcher = "Grep|Bash|PowerShell|shell_command|exec_command"
        owned = {"type": "command", "command": command, "statusMessage": "Check MCP tool use"}
        sibling = {"type": "command", "command": "echo custom-sibling", "timeout": 7}
        near_match = {"type": "command", "command": command + " --custom"}
        new_target = HOOK_MODULE.resolve_hook_target(str(script), "windows", "codex", require_script=False)
        current = HOOK_MODULE.build_codex_entry(new_target, "windows", "PreToolUse", matcher)["hooks"][0]
        changed_matcher = {"matcher": "CustomTool", "hooks": [owned]}
        changed_event = {"hooks": [owned]}
        original = {
            "metadata": {"keep": True},
            "hooks": {
                "PreToolUse": [
                    {"matcher": matcher, "groupMetadata": "keep", "hooks": [sibling, near_match, owned, current]},
                    changed_matcher,
                ],
                "Stop": [changed_event],
            },
        }
        self.target.write_text(json.dumps(original), encoding="utf-8")
        expected = {
            **original,
            "hooks": {
                "PreToolUse": [
                    {"matcher": matcher, "groupMetadata": "keep", "hooks": [sibling, near_match]},
                    changed_matcher,
                ],
                "Stop": [changed_event],
            },
        }
        options = (
            "--remove", "--script-marker", "check-mcp-momentum", "--tool-matcher", matcher,
        )
        first = run_installer(
            self.target, *options, platform="codex", host_os="windows", script_path=str(script),
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(load_json(self.target), expected)
        before_second = self.target.read_bytes()
        second = run_installer(
            self.target, *options, platform="codex", host_os="windows", script_path=str(script),
        )
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self.target.read_bytes(), before_second)
        self.assertIn("preserv", second.stdout.lower())

    def test_retired_codex_audit_requires_complete_removal_identity(self) -> None:
        original = {
            "metadata": "keep",
            "hooks": {"PreToolUse": [{
                "matcher": "Grep|Bash|PowerShell|shell_command|exec_command",
                "hooks": [{"type": "command", "command": "echo check-mcp-momentum.py"}],
            }]},
        }
        self.target.write_text(json.dumps(original), encoding="utf-8")
        before = self.target.read_bytes()
        result = run_installer(
            self.target, "--remove", "--script-marker", "check-mcp-momentum",
            "--tool-matcher", "Grep|Bash|PowerShell|shell_command|exec_command",
            platform="codex", host_os="windows", script_path="",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.target.read_bytes(), before)
        self.assertIn("preserv", result.stdout.lower())

    def test_retired_codex_audit_absent_identity_is_noop(self) -> None:
        self.target.write_text('{"metadata":"keep"}\n', encoding="utf-8")
        before = self.target.read_bytes()
        result = run_installer(
            self.target, "--remove", "--script-marker", "check-mcp-momentum",
            "--tool-matcher", "Grep|Bash|PowerShell|shell_command|exec_command",
            platform="codex", host_os="windows",
            script_path=str(self.tmpdir / "absent" / "check-mcp-momentum.py"),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.target.read_bytes(), before)

    def test_exact_handler_mode_is_independent_of_script_marker(self) -> None:
        script = self.tmpdir / "arbitrary-owner.py"
        command = _fixture_codex_command(sys.executable, script)
        sibling = {"type": "command", "command": "echo user-sibling"}
        foreign_group = {"matcher": "ForeignTool", "hooks": [{"type": "command", "command": "echo foreign"}]}
        self.target.write_text(json.dumps({
            "hooks": {"PreToolUse": [
                {"matcher": "SyntheticTool", "hooks": [{"type": "command", "command": command}]},
                {
                    "matcher": "SyntheticTool", "metadata": "keep",
                    "hooks": [sibling, {"type": "command", "command": command}],
                },
                foreign_group,
            ]},
        }), encoding="utf-8")
        result = run_installer(
            self.target, "--remove", "--script-marker", "arbitrary-owner",
            "--tool-matcher", "SyntheticTool",
            platform="codex", host_os="windows", script_path=str(script),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.target.exists(), "exact removal must preserve the custom sibling group")
        self.assertEqual(load_json(self.target), {
            "hooks": {"PreToolUse": [
                {"matcher": "SyntheticTool", "hooks": []},
                {"matcher": "SyntheticTool", "metadata": "keep", "hooks": [sibling]},
                foreign_group,
            ]},
        })
        before_second = self.target.read_bytes()
        second = run_installer(
            self.target, "--remove", "--script-marker", "arbitrary-owner",
            "--tool-matcher", "SyntheticTool",
            platform="codex", host_os="windows", script_path=str(script),
        )
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self.target.read_bytes(), before_second)

    def test_exact_retirement_transaction_restores_registration_bytes(self) -> None:
        spec = importlib.util.spec_from_file_location("retirement_transaction", REPO_ROOT / "scripts/production_installer.py")
        assert spec and spec.loader
        installer = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = installer
        spec.loader.exec_module(installer)
        host = "windows" if os.name == "nt" else "posix"
        script = self.tmpdir / "hooks" / "check-mcp-momentum.py"
        command = _fixture_codex_command(self._profile_python(host), script, host)
        matcher = "Grep|Bash|PowerShell|shell_command|exec_command"
        sibling = {"type": "command", "command": "echo custom-sibling"}
        self.target.write_text(json.dumps({
            "metadata": "keep",
            "hooks": {"PreToolUse": [{
                "matcher": matcher, "hooks": [sibling, {"type": "command", "command": command}],
            }]},
        }) + "\n", encoding="utf-8")
        before = self.target.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "injected verification failure"):
            with installer._InstallTransaction([self.target], enabled=True) as transaction:
                owner = installer._CreateOnlyMutablePath(self.tmpdir, transaction, dry_run=False)
                hook_target = HOOK_MODULE.resolve_hook_target(str(script), host, "codex", require_script=False,
                                                              python_executable=self._profile_python(host))
                expected_entry = HOOK_MODULE.build_codex_entry(hook_target, host, "PreToolUse", matcher)
                installer._transform_hook_registration(
                    HOOK_MODULE, self.target, owner, "check-mcp-momentum", "PreToolUse",
                    "codex", host, expected_entry=expected_entry, stock_retirement=True,
                )
                self.assertEqual(load_json(self.target)["hooks"]["PreToolUse"][0]["hooks"], [sibling])
                raise RuntimeError("injected verification failure")
        self.assertEqual(self.target.read_bytes(), before)

    def test_untracked_external_writer_is_not_overwritten_by_rollback(self) -> None:
        from scripts import production_installer as installer
        original = b'{"hooks": {}}\n'
        foreign = b'{"hooks": {}, "external": true}\n'
        self.target.write_bytes(original)
        with self.assertRaises(installer._InstallFailure) as failure:
            with installer._InstallTransaction([self.target], enabled=True):
                self.target.write_bytes(foreign)
                raise RuntimeError("synthetic initiating failure")
        self.assertEqual(failure.exception.stable_id, "E_ROLLBACK_SETTLEMENT_FAILED")
        self.assertEqual(self.target.read_bytes(), foreign)
        self.assertTrue(failure.exception.recovery_path.exists())

    def test_codex_windows_remove_works(self) -> None:
        # Removal must work the same way on Codex+Windows as on POSIX.
        existing_cmd = f"bash {SCRIPT_PATH}"
        self.target.write_text(json.dumps({
            "hooks": {
                "PreToolUse": [
                    {"matcher": "Bash", "hooks": [{"type": "command", "command": existing_cmd}]},
                ]
            }
        }, indent=2), encoding="utf-8")
        result = run_installer(self.target, "--remove", platform="codex", host_os="windows")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(load_json(self.target), {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": []}]}})

    def test_idempotent_reinstall(self) -> None:
        run_installer(self.target)
        before = self.target.read_bytes()
        result = run_installer(self.target)
        self.assertEqual(result.returncode, 0)
        self.assertIn("no-op", result.stdout)
        after = self.target.read_bytes()
        self.assertEqual(before, after)

    def test_preserves_user_keys_and_other_hooks(self) -> None:
        self.target.write_text(json.dumps({
            "model": "opus",
            "theme": "dark",
            "permissions": {"allow": ["Bash"]},
            "hooks": {
                "PreToolUse": [{
                    "matcher": "Bash",
                    "hooks": [{"type": "command", "command": "echo user-other-hook"}],
                }],
                "Stop": [{"hooks": [{"type": "command", "command": "echo stop"}]}],
            },
        }, indent=2), encoding="utf-8")
        result = run_installer(self.target)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = load_json(self.target)
        self.assertEqual(data["model"], "opus")
        self.assertEqual(data["theme"], "dark")
        self.assertEqual(data["permissions"], {"allow": ["Bash"]})
        self.assertEqual(len(data["hooks"]["PreToolUse"]), 2)
        self.assertEqual(data["hooks"]["PreToolUse"][0]["hooks"][0]["command"], "echo user-other-hook")
        our_hook = data["hooks"]["PreToolUse"][1]["hooks"][0]
        # Direct Python exec form: marker lives in the last argument, not in command.
        self.assertEqual(Path(our_hook["command"]), Path(sys.executable))
        self.assertIn("check-bugfix-discipline", our_hook["args"][-1])
        self.assertEqual(data["hooks"]["Stop"], [{"hooks": [{"type": "command", "command": "echo stop"}]}])

    def test_install_stop_hook_entry_shape(self) -> None:
        result = run_installer(
            self.target,
            "--hook-event",
            "Stop",
            "--script-marker",
            "check-passive-polling-stop",
            script_path=STOP_SCRIPT_PATH,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = load_json(self.target)
        stop_entries = data["hooks"]["Stop"]
        self.assertEqual(len(stop_entries), 1)
        self.assertNotIn("matcher", stop_entries[0])
        hook = stop_entries[0]["hooks"][0]
        self.assertEqual(Path(hook["command"]), Path(sys.executable))
        self.assertEqual(hook["args"], ["-B", str(STOP_PY_SCRIPT_PATH.resolve())])
        self.assertIn("check-passive-polling-stop", hook["args"][-1])

    def test_both_hooks_installed_without_overwrite(self) -> None:
        first = run_installer(self.target)
        second = run_installer(
            self.target,
            "--hook-event",
            "Stop",
            "--script-marker",
            "check-passive-polling-stop",
            script_path=STOP_SCRIPT_PATH,
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        data = load_json(self.target)
        self.assertEqual(len(data["hooks"]["PreToolUse"]), 1)
        self.assertEqual(len(data["hooks"]["Stop"]), 1)
        pre_hook = data["hooks"]["PreToolUse"][0]["hooks"][0]
        stop_hook = data["hooks"]["Stop"][0]["hooks"][0]
        self.assertIn("check-bugfix-discipline", pre_hook["args"][-1])
        self.assertIn("check-passive-polling-stop", stop_hook["args"][-1])

    def test_remove_stop_hook_preserves_pretool_hook(self) -> None:
        run_installer(self.target)
        run_installer(
            self.target,
            "--hook-event",
            "Stop",
            "--script-marker",
            "check-passive-polling-stop",
            script_path=STOP_SCRIPT_PATH,
        )
        result = run_installer(
            self.target,
            "--remove",
            "--hook-event",
            "Stop",
            "--script-marker",
            "check-passive-polling-stop",
            script_path=STOP_SCRIPT_PATH,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data = load_json(self.target)
        self.assertIn("PreToolUse", data["hooks"])
        self.assertNotIn("Stop", data["hooks"])
        self.assertIn(
            "check-bugfix-discipline",
            data["hooks"]["PreToolUse"][0]["hooks"][0]["args"][-1],
        )

    def test_remove_pretool_hook_preserves_stop_hook(self) -> None:
        run_installer(self.target)
        run_installer(
            self.target,
            "--hook-event",
            "Stop",
            "--script-marker",
            "check-passive-polling-stop",
            script_path=STOP_SCRIPT_PATH,
        )
        result = run_installer(self.target, "--remove")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = load_json(self.target)
        self.assertIn("Stop", data["hooks"])
        self.assertNotIn("PreToolUse", data["hooks"])
        self.assertIn(
            "check-passive-polling-stop",
            data["hooks"]["Stop"][0]["hooks"][0]["args"][-1],
        )

    def test_stop_hook_idempotent_reinstall(self) -> None:
        run_installer(
            self.target,
            "--hook-event",
            "Stop",
            "--script-marker",
            "check-passive-polling-stop",
            script_path=STOP_SCRIPT_PATH,
        )
        before = self.target.read_bytes()
        result = run_installer(
            self.target,
            "--hook-event",
            "Stop",
            "--script-marker",
            "check-passive-polling-stop",
            script_path=STOP_SCRIPT_PATH,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("no-op", result.stdout)
        self.assertEqual(before, self.target.read_bytes())

    def test_duplicates_collapsed_on_install(self) -> None:
        # Simulate two old-style shell-form entries (older buggy install).
        # Both legacy shell entries invoke the exact selected managed target.
        old_cmd = f"bash {PY_SCRIPT_PATH.as_posix()}"
        self.target.write_text(json.dumps({
            "hooks": {
                "PreToolUse": [
                    {"matcher": "Bash", "hooks": [{"type": "command", "command": old_cmd}]},
                    {"matcher": "Bash", "hooks": [{"type": "command", "command": old_cmd + " # duplicate"}]},
                ]
            }
        }, indent=2), encoding="utf-8")
        result = run_installer(self.target)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = load_json(self.target)
        self.assertEqual(len(data["hooks"]["PreToolUse"]), 1)
        # After collapse, the remaining entry uses the direct Python form.
        hook = data["hooks"]["PreToolUse"][0]["hooks"][0]
        self.assertEqual(Path(hook["command"]), Path(sys.executable))
        self.assertEqual(hook["args"], ["-B", str(PY_SCRIPT_PATH.resolve())])

    def test_duplicates_all_removed_on_uninstall(self) -> None:
        # Exact selected targets remain removable in legacy shell form.
        old_cmd = f"bash {PY_SCRIPT_PATH.as_posix()}"
        self.target.write_text(json.dumps({
            "hooks": {
                "PreToolUse": [
                    {"matcher": "Bash", "hooks": [{"type": "command", "command": old_cmd}]},
                    {"matcher": "Bash", "hooks": [{"type": "command", "command": old_cmd + " # dup"}]},
                ]
            }
        }, indent=2), encoding="utf-8")
        result = run_installer(self.target, "--remove")
        self.assertEqual(result.returncode, 0)
        self.assertFalse(self.target.exists(), "file should be deleted when removal empties it")

    def test_opt_out_env_var_blocks_install(self) -> None:
        result = run_installer(self.target, env={"ORCHESTRARIUM_NO_HYPOTHESIS_HOOK": "1"})
        self.assertEqual(result.returncode, 0)
        self.assertIn("SKIP", result.stderr)
        self.assertFalse(self.target.exists())

    def test_opt_out_env_var_does_not_block_remove(self) -> None:
        # Install first, then try to remove with the env var set.
        run_installer(self.target)
        self.assertTrue(self.target.exists())
        result = run_installer(
            self.target, "--remove", env={"ORCHESTRARIUM_NO_HYPOTHESIS_HOOK": "1"}
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.target.exists(), "remove should succeed despite opt-out env var")

    def test_command_injection_via_unquoted_path_is_blocked_claude(self) -> None:
        # The architecture/security reviews demonstrated this with
        # '/tmp/safe path; echo PWNED'. After fix: Claude uses EXEC form
        # (args array, no shell), so the malicious string is passed as a
        # single literal argument with zero shell interpretation possible.
        malicious = "/tmp/safe path; echo PWNED"
        hook = HOOK_MODULE.build_claude_entry(
            HOOK_MODULE.HookTarget("/usr/bin/bash", (malicious,))
        )["hooks"][0]
        # Exec form: command="bash", args contains the raw malicious path as
        # a single argv element. No shell metacharacter interpretation.
        self.assertEqual(hook["command"], "/usr/bin/bash")
        self.assertEqual(hook["args"], [malicious])
        # The dangerous metacharacters must NOT appear in a shell-interpreted
        # `command` string anywhere.
        self.assertNotIn("; echo PWNED", hook["command"])

    def test_command_injection_via_unquoted_path_is_blocked_codex(self) -> None:
        # Codex shell form: shlex.quote() defends since Codex doesn't support
        # exec form. Verify the persisted shell-form command contains the
        # malicious chars only inside POSIX single-quotes.
        malicious = "/tmp/safe path; echo PWNED"
        recorded = HOOK_MODULE.build_codex_entry(
            HOOK_MODULE.HookTarget("/usr/bin/bash", (malicious,)),
            "posix",
        )["hooks"][0]["command"]
        # shlex.quote wraps it in single-quotes so bash treats it as a single
        # literal argument, not a shell metacharacter chain.
        self.assertIn("'", recorded, f"expected shlex quoting, got: {recorded}")
        self.assertNotRegex(
            recorded, r"^bash /tmp/safe path; echo PWNED$",
            "raw injection-vulnerable form must not be present"
        )

    def test_malformed_hooks_value_does_not_crash(self) -> None:
        # An entry whose "hooks" is not a list should be skipped, not crash.
        self.target.write_text(json.dumps({
            "hooks": {
                "PreToolUse": [
                    {"matcher": "Bash", "hooks": 5},  # malformed but valid JSON
                ]
            }
        }, indent=2), encoding="utf-8")
        result = run_installer(self.target)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = load_json(self.target)
        # Our entry should have been appended despite the malformed neighbour.
        self.assertEqual(len(data["hooks"]["PreToolUse"]), 2)

    def test_symlink_target_is_written_through(self) -> None:
        # The installer writes THROUGH a symlink: it updates the link's real
        # target and preserves the link itself (a synced shared-env hooks.json is
        # commonly symlinked). os.replace runs on the resolved real path so the
        # link is not clobbered with a regular file.
        real = self.tmpdir / "real-settings.json"
        real.write_text("{}", encoding="utf-8")
        link = self.tmpdir / "settings-link.json"
        try:
            os.symlink(real, link)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation not permitted in this environment")
        result = run_installer(link)
        self.assertEqual(result.returncode, 0, result.stderr)
        # The link itself is preserved...
        self.assertTrue(link.is_symlink(), "symlink must be preserved, not clobbered")
        # ...and the hook was written through to the real target file.
        data = json.loads(real.read_text(encoding="utf-8"))
        self.assertIn("hooks", data)
        self.assertTrue(
            any(data["hooks"].values()), "hook entry must be written through to the real target"
        )

    def test_hooks_top_level_not_a_dict_fails_closed(self) -> None:
        self.target.write_text(json.dumps({"hooks": "not-a-dict"}), encoding="utf-8")
        result = run_installer(self.target)
        self.assertEqual(result.returncode, 1)
        self.assertIn("hooks", result.stderr.lower())

    def test_invalid_json_fails_closed(self) -> None:
        self.target.write_text("this is not json", encoding="utf-8")
        result = run_installer(self.target)
        self.assertEqual(result.returncode, 1)
        self.assertIn("json", result.stderr.lower())

    def test_codex_windows_creates_parent_directory(self) -> None:
        # Codex+Windows now writes the entry like POSIX. Verify the helper
        # creates any missing parent directory for the target file.
        nested = self.tmpdir / "new-subdir" / "hooks.json"
        result = run_installer(
            nested,
            platform="codex",
            host_os="windows",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(nested.exists(), "Codex+Windows must write the entry to target")
        self.assertTrue(nested.parent.is_dir(), "parent directory must be created")

    def test_registered_python_leaves_imported_package_bytes_unchanged(self) -> None:
        # Execute the installed command with an inert sibling import, not a real hook.
        host = "windows" if os.name == "nt" else "posix"
        for platform in ("codex", "claude", "generic"):
            with self.subTest(platform=platform):
                root = self.tmpdir / platform
                root.mkdir()
                script = root / "fixture_hook.py"
                script.write_text("import fixture_peer\nprint(fixture_peer.value)\n", encoding="utf-8")
                (root / "fixture_peer.py").write_text("value = 42\n", encoding="utf-8")
                target = HOOK_MODULE.resolve_hook_target(str(script), host, platform)
                entry = (HOOK_MODULE.build_codex_entry(target, host) if platform == "codex"
                         else HOOK_MODULE.build_generic_entry(target))
                actual = HOOK_MODULE._hook_health_owner()._command_argv(
                    entry["hooks"][0], "codex" if platform == "codex" else "claude", host)
                env = os.environ.copy()
                for key in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX"):
                    env.pop(key, None)
                before = {p.name: p.read_bytes() for p in root.iterdir()}
                result = subprocess.run(actual, capture_output=True, text=True, env=env, timeout=10)
                self.assertEqual((result.returncode, result.stdout.strip()), (0, "42"), result.stderr)
                self.assertEqual({p.name for p in root.iterdir()}, set(before))
                self.assertEqual({p.name: p.read_bytes() for p in root.iterdir()}, before)

    def test_default_runtime_registers_absolute_python_target(self) -> None:
        result = run_installer(self.target)
        self.assertEqual(result.returncode, 0, result.stderr)
        hook = load_json(self.target)["hooks"]["PreToolUse"][0]["hooks"][0]
        self.assertEqual(Path(hook["command"]).resolve(), Path(sys.executable).resolve())
        self.assertEqual(hook["args"], ["-B", str(PY_SCRIPT_PATH)])
        self.assertTrue(Path(hook["command"]).is_absolute())
        self.assertTrue(Path(hook["args"][-1]).is_absolute())

    def test_no_registered_entry_invokes_an_interpreter_wrapper(self) -> None:
        forbidden = ("powershell.exe", "pwsh", ".ps1", "bash", ".sh")
        for platform in ("claude", "codex"):
            python_targets = [PY_SCRIPT_PATH]
            self.assertTrue(python_targets)
            for host_os in ("posix", "windows"):
                for python_target in python_targets:
                    with self.subTest(
                        platform=platform,
                        host_os=host_os,
                        target=python_target.name,
                    ):
                        target = HOOK_MODULE.resolve_hook_target(
                            str(python_target),
                            host_os,
                            platform,
                            python_executable=self._profile_python(host_os),
                        )
                        entry = (
                            HOOK_MODULE.build_claude_entry(target)
                            if platform == "claude"
                            else HOOK_MODULE.build_codex_entry(target, host_os)
                        )
                        serialized = json.dumps(entry).lower()
                        self.assertFalse(
                            any(token in serialized for token in forbidden),
                            serialized,
                        )
                        self.assertTrue(Path(target.executable).is_absolute())
                        self.assertEqual(target.args[:-1], ("-B",))
                        self.assertTrue(Path(target.args[-1]).is_absolute())
                        self.assertTrue(Path(target.args[-1]).is_file())

    def test_direct_python_preflights_before_mutation(self) -> None:
        original = b'{\n  "sentinel": true\n}\n'
        self.target.write_bytes(original)
        installer = REPO_ROOT / "scripts" / "production_installer.py"
        text = installer.read_text(encoding="utf-8")
        install_hooks = next(node for node in ast.parse(text).body
                             if isinstance(node, ast.FunctionDef) and node.name == "_install_hooks")
        text = ast.get_source_segment(text, install_hooks)
        self.assertIsNotNone(text)
        self.assertLess(text.index('"--validate-only"'), text.index("for marker, script, event, matcher"))

        for platform in ("claude", "codex"):
            owned = [PY_SCRIPT_PATH]
            self.assertTrue(owned)
            missing = self.tmpdir / platform / "missing-last-owned-hook.py"
            for host_os in ("posix", "windows"):
                with self.subTest(platform=platform, host_os=host_os):
                    candidates = [*owned, missing]
                    with self.assertRaisesRegex(ValueError, "hook Python target"):
                        tuple(
                            HOOK_MODULE.resolve_hook_target(
                                str(candidate),
                                host_os,
                            platform,
                                python_executable=self._profile_python(host_os),
                            )
                            for candidate in candidates
                        )
                    self.assertEqual(self.target.read_bytes(), original)

    def test_registered_script_arg_is_absolute(self) -> None:
        target = HOOK_MODULE.resolve_hook_target(
            str(PY_SCRIPT_PATH),
            "windows",
            "claude",
            python_executable=self._profile_python("windows"),
        )
        self.assertTrue(Path(target.executable).is_absolute())
        self.assertEqual(target.args[:-1], ("-B",))
        self.assertTrue(Path(target.args[-1]).is_absolute())

    def test_missing_python_target_fails_before_registration_mutation(self) -> None:
        original = b'{\n  "user": true\n}\n'
        self.target.write_bytes(original)
        missing = self.tmpdir / "missing" / "check-bugfix-discipline.py"
        result = run_installer(
            self.target,
            script_path=str(missing),
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("hook Python target", result.stderr)
        self.assertEqual(self.target.read_bytes(), original)

    def test_invalid_python_interpreter_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "hook executable"):
            HOOK_MODULE.resolve_hook_target(
                str(PY_SCRIPT_PATH),
                "windows",
                "claude",
                python_executable=str(self.tmpdir / "missing-python.exe"),
            )

    def test_windows_target_round_trip_preserves_literal_identity(self) -> None:
        target = HOOK_MODULE.resolve_hook_target(
            str(PY_SCRIPT_PATH), "windows", "codex",
            python_executable=self._profile_python("windows"),
        )
        handler = HOOK_MODULE.build_codex_entry(target, "windows")["hooks"][0]
        self.assertEqual(
            HOOK_MODULE._hook_health_owner()._command_argv(handler, "codex", "windows"),
            [target.executable, *target.args],
        )

    def test_hook_target_layers_are_separable(self) -> None:
        synthetic = HOOK_MODULE.HookTarget(
            str(self.tmpdir / "future-hook.exe"),
            ("--sentinel",),
        )
        claude = HOOK_MODULE.build_claude_entry(synthetic)
        codex = HOOK_MODULE.build_codex_entry(synthetic, "windows")
        self.assertEqual(claude["hooks"][0]["command"], synthetic.executable)
        self.assertEqual(claude["hooks"][0]["args"], ["--sentinel"])
        self.assertEqual(
            codex["hooks"][0]["command"],
            f"{synthetic.executable} --sentinel",
        )
        self.assertNotIn("python", json.dumps((claude, codex)).lower())

    def test_unknown_wrapper_origin_is_preserved_during_install(self) -> None:
        old_entry = {
            "matcher": "Edit|Write|NotebookEdit|apply_patch",
            "hooks": [{
                "type": "command",
                "command": (
                    "powershell.exe -NoProfile -ExecutionPolicy Bypass -File "
                    "C:/retired/check-bugfix-discipline.ps1"
                ),
            }],
        }
        self.target.write_text(
            json.dumps({"hooks": {"PreToolUse": [old_entry, old_entry]}}, indent=2),
            encoding="utf-8",
        )
        result = run_installer(
            self.target,
            platform="codex",
            host_os="windows",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        entries = load_json(self.target)["hooks"]["PreToolUse"]
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[:2], [old_entry, old_entry])
        command = entries[2]["hooks"][0]["command"].lower()
        self.assertNotIn("powershell", command)
        self.assertIn(".py", command)

    def test_codex_entry_order_is_stable(self) -> None:
        first = {
            "matcher": "Bash",
            "hooks": [{"type": "command", "command": "echo user-hook"}],
        }
        wrapper = {
            "matcher": "Edit|Write|NotebookEdit|apply_patch",
            "hooks": [{
                "type": "command",
                "command": (
                    "powershell.exe -NoProfile -ExecutionPolicy Bypass -File "
                    "C:/retired/check-bugfix-discipline.ps1"
                ),
            }],
        }
        last = {
            "matcher": "Read",
            "hooks": [{"type": "command", "command": "echo user-last"}],
        }
        self.target.write_text(
            json.dumps({"hooks": {"PreToolUse": [first, wrapper, last]}}, indent=2),
            encoding="utf-8",
        )
        result = run_installer(
            self.target,
            platform="codex",
            host_os="windows",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        entries = load_json(self.target)["hooks"]["PreToolUse"]
        self.assertEqual(entries[0], first)
        self.assertEqual(entries[2], last)
        self.assertIn("check-bugfix-discipline", entries[1]["hooks"][0]["command"])

if __name__ == "__main__":
    unittest.main()

"""Ordinary runtime provisioning is separate from SDK apply; no real vendor code."""
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from installation import sdk_setup


class CopilotRuntimeSetupTests(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory(dir=ROOT)
        self.addCleanup(self.directory.cleanup)
        self.target = Path(self.directory.name) / "worker"
        self.target.mkdir()
        (self.target / "pyvenv.cfg").write_text("test only", encoding="utf-8")
        self.python = sdk_setup.environment_python(self.target)
        self.python.parent.mkdir()
        self.python.write_text("inert", encoding="utf-8")
        self.lock = sdk_setup._read_owned_copilot_local_lock()
        self.base = self.target / ".orche" / "runtime" / self.lock["runtimeVersion"]
        self.pair = self.base / "prebuilds" / "win32-x64"

    def test_separate_runtime_apply_uses_public_vendor_owner_and_readback(self):
        def execute(command, *, env, check):
            self.assertEqual(command[:5], [str(self.python), "-I", "-B", "-m", "copilot"])
            self.assertIn("download-runtime", command)
            self.assertIn("--in-process", command)
            self.assertNotIn("--force", command)
            self.assertEqual(command[command.index("--version") + 1], self.lock["runtimeVersion"])
            self.assertEqual(env["COPILOT_CLI_EXTRACT_DIR"], str(self.base))
            self.assertNotIn("COPILOT_GITHUB_TOKEN", env)
            self.pair.mkdir(parents=True)
            for name in self.lock["runtimeComponents"]["complete"]:
                (self.pair / name).write_text("inert fixture", encoding="utf-8")
            return SimpleNamespace(returncode=0)
        with patch.dict(os.environ, {"LOCALAPPDATA": str(self.target / "unused"), "COPILOT_GITHUB_TOKEN": "fixture"}, clear=True), \
             patch.object(sdk_setup, "_missing_copilot_wheels", return_value=set()), \
             patch("subprocess.run", side_effect=execute) as run:
            self.assertEqual(sdk_setup.setup_copilot_runtime(str(self.target)), 0)
            run.assert_not_called()
            self.assertEqual(sdk_setup.setup_copilot_runtime(str(self.target), apply=True), 0)
            run.assert_called_once()
            # A complete selected bundle is reused; no forced repeat download.
            self.assertEqual(sdk_setup.setup_copilot_runtime(str(self.target), apply=True), 0)
            run.assert_called_once()
        self.assertTrue((self.pair / "copilot.exe").is_file())

    def test_explicit_cli_and_incomplete_private_cache_are_not_changed(self):
        selected = self.target / "selected.exe"
        selected.write_text("user choice", encoding="utf-8")
        with patch.dict(os.environ, {"COPILOT_CLI_PATH": str(selected)}, clear=True), \
             patch("subprocess.run", side_effect=AssertionError("explicit selection unchanged")):
            self.assertEqual(sdk_setup.setup_copilot_runtime(str(self.target), apply=True), 0)
        self.assertEqual(selected.read_text(encoding="utf-8"), "user choice")
        self.pair.mkdir(parents=True)
        marker = self.pair / "unrelated"
        marker.write_text("keep", encoding="utf-8")
        with patch.dict(os.environ, {"LOCALAPPDATA": str(self.target / "unused")}, clear=True), \
             patch("subprocess.run", side_effect=AssertionError("existing incomplete cache preserved")):
            self.assertNotEqual(sdk_setup.setup_copilot_runtime(str(self.target), apply=True), 0)
        self.assertEqual(marker.read_text(encoding="utf-8"), "keep")

    def test_existing_vendor_cache_and_unsuccessful_readback_are_not_false_ready(self):
        local = self.target / "local"
        cached = local / self.lock["runtimeComponents"]["cacheRoot"] / "cli" / self.lock["runtimeVersion"] / "prebuilds" / "win32-x64"
        cached.mkdir(parents=True)
        for name in self.lock["runtimeComponents"]["complete"]:
            (cached / name).write_text("inert fixture", encoding="utf-8")
        with patch.dict(os.environ, {"LOCALAPPDATA": str(local)}, clear=True), \
             patch("subprocess.run", side_effect=AssertionError("reuse current SDK cache")):
            self.assertEqual(sdk_setup.setup_copilot_runtime(str(self.target), apply=True), 0)
            self.assertFalse(self.base.exists())
        with patch.dict(os.environ, {"LOCALAPPDATA": str(self.target / "unused")}, clear=True), \
             patch.object(sdk_setup, "_missing_copilot_wheels", return_value=set()), \
             patch("subprocess.run", return_value=SimpleNamespace(returncode=0)):
            self.assertNotEqual(sdk_setup.setup_copilot_runtime(str(self.target), apply=True), 0)

    def test_cli_keeps_runtime_only_action_separate_from_sdk_apply(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("runtime_sdk_installer", ROOT / "install.py")
        owner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(owner)
        args = ["--sdk-setup", "copilot", "--sdk-venv", str(self.target), "--sdk-runtime"]
        with patch.object(owner, "setup_copilot_runtime", return_value=0) as runtime, \
             patch.object(owner, "setup_environment", side_effect=AssertionError("SDK apply is separate")):
            self.assertEqual(owner.bundle_intent(args).effect, "preview")
            self.assertEqual(owner.main(args), 0)
            runtime.assert_called_once_with(str(self.target), apply=False)
            runtime.reset_mock()
            self.assertEqual(owner.bundle_intent(args + ["--apply"]).effect, "may-apply")
            self.assertEqual(owner.main(args + ["--apply"]), 0)
            runtime.assert_called_once_with(str(self.target), apply=True)
        for incompatible in (args + ["--sdk-artifacts", "local"], args + ["--first-use-plan"],
                             ["--sdk-setup", "codex", *args[2:]], ["--sdk-runtime"]):
            self.assertEqual(owner.bundle_intent(incompatible).effect, "invalid")

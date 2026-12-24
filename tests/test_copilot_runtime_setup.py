"""Ordinary runtime provisioning is separate from SDK apply; no real vendor code."""
from contextlib import redirect_stdout
from io import StringIO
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

    def runtime_result(self, *, apply=False):
        with redirect_stdout(StringIO()) as output:
            result = sdk_setup.setup_copilot_runtime(str(self.target), apply=apply)
        return result, output.getvalue()

    def assert_cli_candidate(self, text, path):
        self.assertIn("COPILOT_CLI_PATH", text)
        self.assertIn(str(path), text.splitlines())
        self.assertIn("native compatibility", text.lower())
        self.assertNotIn("COPILOT_CLI_PATH", os.environ)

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
             patch.object(sdk_setup, "_copilot_runtime_eligible", return_value=True), \
             patch("subprocess.run", side_effect=execute) as run:
            result, text = self.runtime_result()
            self.assertEqual(result, 0)
            self.assertNotIn("COPILOT_CLI_PATH", text)
            run.assert_not_called()
            result, text = self.runtime_result(apply=True)
            self.assertEqual(result, 0)
            self.assert_cli_candidate(text, self.pair / "copilot.exe")
            run.assert_called_once()
            # A complete selected bundle is reused; report the same existing
            # executable without provisioning again or changing selection.
            result, text = self.runtime_result(apply=True)
            self.assertEqual(result, 0)
            self.assert_cli_candidate(text, self.pair / "copilot.exe")
            run.assert_called_once()
        self.assertTrue((self.pair / "copilot.exe").is_file())

    def test_explicit_cli_and_incomplete_private_cache_are_not_changed(self):
        selected = self.target / "selected.exe"
        selected.write_text("user choice", encoding="utf-8")
        with patch.dict(os.environ, {"COPILOT_CLI_PATH": str(selected)}, clear=True), \
             patch("subprocess.run", side_effect=AssertionError("explicit selection unchanged")):
            result, text = self.runtime_result(apply=True)
            self.assertEqual(result, 0)
            self.assertNotIn("COPILOT_CLI_PATH", text)
            self.assertEqual(os.environ["COPILOT_CLI_PATH"], str(selected))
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
            result, text = self.runtime_result(apply=True)
            self.assertEqual(result, 0)
            self.assert_cli_candidate(text, cached / "copilot.exe")
            self.assertFalse(self.base.exists())
        with patch.dict(os.environ, {"COPILOT_CLI_EXTRACT_DIR": str(cached.parent.parent),
                                    "LOCALAPPDATA": str(self.target / "unused")}, clear=True), \
             patch("subprocess.run", side_effect=AssertionError("reuse explicit SDK cache")):
            result, text = self.runtime_result()
            self.assertEqual(result, 0)
            self.assert_cli_candidate(text, cached / "copilot.exe")
            self.assertFalse(self.base.exists())
        with patch.dict(os.environ, {"LOCALAPPDATA": str(self.target / "unused")}, clear=True), \
             patch.object(sdk_setup, "_copilot_runtime_eligible", return_value=True), \
             patch("subprocess.run", return_value=SimpleNamespace(returncode=0)):
            result, text = self.runtime_result(apply=True)
            self.assertNotEqual(result, 0)
            self.assertNotIn("COPILOT_CLI_PATH", text)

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

    def test_runtime_eligibility_accepts_different_compatible_patch_and_dependency_metadata(self):
        import json
        import sysconfig
        from collections import namedtuple
        site = self.target / "Lib" / "site-packages"
        site.mkdir(parents=True)
        (self.target / "pyvenv.cfg").write_text("include-system-site-packages = false\n", encoding="utf-8")
        distributions = {"microsoft-copilot-sdk": "2.0.16", "python-dateutil": "2.9.0.post0",
                         "pydantic": "2.11.1", "httpx": "0.28.1"}
        for name, version in distributions.items():
            dist = site / (name.replace("-", "_") + "-" + version + ".dist-info")
            dist.mkdir()
            (dist / "METADATA").write_text("Name: " + name + "\nVersion: " + version + "\n", encoding="utf-8")
        package = site / "copilot"
        package.mkdir()
        pin = package / "_cli_version.py"
        pin.write_text('CLI_VERSION: str = "1.0.129"\n', encoding="utf-8")
        for name in ("__main__.py", "_cli_download.py"):
            (package / name).write_text("raise AssertionError('provider import forbidden')\n", encoding="utf-8")
        selected = {**self.lock["runtimeEligibility"], "sdkVersion": self.lock["sdkVersion"],
                    "runtimeVersion": self.lock["runtimeVersion"]}
        fake_version = namedtuple("Version", "major minor micro releaselevel serial")(3, 14, 7, "final", 0)
        def probe():
            with patch.object(sys, "version_info", fake_version), \
                 patch.object(sys, "executable", str(self.python)), \
                 patch.object(sys, "argv", ["fixture", str(self.target), "--copilot-runtime-eligibility", json.dumps(selected)]), \
                 patch.object(sysconfig, "get_platform", return_value="win-amd64"), \
                 patch.object(sysconfig, "get_paths", return_value={"scripts": str(self.python.parent),
                     "purelib": str(site), "platlib": str(site)}):
                try:
                    exec(sdk_setup._PRESENCE_PROBE, {})
                except SystemExit as exc:
                    return exc.code
                self.fail("probe must settle")
        self.assertEqual(probe(), 0)
        pin.write_text('CLI_VERSION: str = "wrong"\n', encoding="utf-8")
        self.assertEqual(probe(), 2)

    def test_additive_alias_requires_verified_existing_bundle_and_preserves_extras(self):
        import copy
        from hashlib import sha256
        lock = copy.deepcopy(self.lock)
        self.pair.mkdir(parents=True)
        payload = b"inert wrapper fixture"
        nodes = {"copilot-runtime.exe": payload, "runtime.node": b"inert runtime",
                 ".hostless-runtime-assets-v2": b"1\r\n", "copilot.exe": payload}
        lock["runtimeProjection"] = {name: {"size":len(raw), "sha256":sha256(raw).hexdigest()}
                                     for name, raw in nodes.items()}
        for name in lock["runtimeComponents"]["wrapper"]:
            (self.pair / name).write_bytes(nodes[name])
        extra = self.pair / "unrelated"
        extra.write_text("keep", encoding="utf-8")
        (self.pair / "copilot-runtime.exe").write_bytes(b"wrong")
        with patch.dict(os.environ, {"LOCALAPPDATA": str(self.target / "unused")}, clear=True), \
             patch.object(sdk_setup, "_read_owned_copilot_local_lock", return_value=lock), \
             patch.object(sdk_setup, "_copilot_runtime_eligible", return_value=True), \
             patch("subprocess.run", side_effect=AssertionError("unverified bundle must not be used")):
            self.assertNotEqual(sdk_setup.setup_copilot_runtime(str(self.target), apply=True), 0)
        self.assertEqual(extra.read_text(encoding="utf-8"), "keep")
        self.assertFalse((self.pair / "copilot.exe").exists())

        (self.pair / "copilot-runtime.exe").write_bytes(payload)
        def additive(command, **kwargs):
            (self.pair / "copilot.exe").write_bytes(payload)
            return SimpleNamespace(returncode=0)
        with patch.dict(os.environ, {"LOCALAPPDATA": str(self.target / "unused")}, clear=True), \
             patch.object(sdk_setup, "_read_owned_copilot_local_lock", return_value=lock), \
             patch.object(sdk_setup, "_copilot_runtime_eligible", return_value=True), \
             patch("subprocess.run", side_effect=additive) as run:
            self.assertEqual(sdk_setup.setup_copilot_runtime(str(self.target), apply=True), 0)
            run.assert_called_once()
        self.assertEqual(extra.read_text(encoding="utf-8"), "keep")
        for name, content in nodes.items():
            self.assertEqual((self.pair / name).read_bytes(), content)
        # A present but empty alias is not the create-only missing-alias case.
        (self.pair / "copilot.exe").write_bytes(b"")
        with patch.dict(os.environ, {"LOCALAPPDATA": str(self.target / "unused")}, clear=True), \
             patch.object(sdk_setup, "_read_owned_copilot_local_lock", return_value=lock), \
             patch("subprocess.run", side_effect=AssertionError("do not overwrite existing alias")):
            self.assertNotEqual(sdk_setup.setup_copilot_runtime(str(self.target), apply=True), 0)
        self.assertEqual((self.pair / "copilot.exe").read_bytes(), b"")

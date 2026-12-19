"""The first-use installer proposal is a local preview, never an approval."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, replace
from io import StringIO
from pathlib import Path, PureWindowsPath
from unittest import TestCase
from unittest.mock import patch
import importlib.util
import json
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
SPEC = importlib.util.spec_from_file_location("first_use_root_installer", ROOT / "install.py")
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)
from installation import sdk_setup


class FirstUseConsentTests(TestCase):
    venv = str(PureWindowsPath("X:/") / "example" / "worker-venv")
    args = ["--sdk-setup", "copilot", "--sdk-venv", venv, "--first-use-plan"]

    def test_pinned_addressed_plan_cannot_execute(self):
        with patch.dict(os.environ, {}, clear=True), \
             patch("platform.system", return_value="Windows"), \
             patch("platform.machine", return_value="AMD64"), \
             patch("socket.gethostname", return_value="TEST-PC"), \
             patch("builtins.input", side_effect=AssertionError("agent stdin is not consent")), \
             patch("subprocess.Popen", side_effect=AssertionError("preview executed")), \
             patch.object(installer, "setup_environment", side_effect=AssertionError("applied")), \
             redirect_stdout(StringIO()) as out:
            self.assertEqual(installer.bundle_intent(self.args).effect, "preview")
            self.assertEqual(installer.main(self.args), 0)
        plan = json.loads(out.getvalue())
        self.assertEqual(plan["status"], "PREVIEW_ONLY")
        self.assertEqual(plan["targetHost"], "TEST-PC")
        self.assertEqual(plan["venv"], self.venv)
        self.assertEqual(plan["interpreter"], self.venv + r"\Scripts\python.exe")
        self.assertEqual(plan["wheel"]["name"], "microsoft_copilot_sdk-2.0.1-py3-none-any.whl")
        self.assertEqual(plan["wheel"]["sha256"], "beb3a37d64947700b39761187409cf2104e711328db517e3d070837da89e6a77")
        self.assertEqual(plan["runtime"]["name"], "github-copilot-1.0.114-win32-x64.tgz")
        self.assertEqual(plan["runtime"]["sha256"], "c0da836b0f7ea6a3baebead85e70092e5112dccc5c63f92398e536ba3ca8ca0a")
        self.assertFalse(plan["authorizesExecution"])
        self.assertNotIn("command", plan)
        self.assertNotIn("inputs", plan)

    def test_installer_preview_shows_pins_and_offers_only_close(self):
        with patch.dict(os.environ, {}, clear=True), \
             patch("platform.system", return_value="Windows"), \
             patch("platform.machine", return_value="AMD64"), \
             patch("socket.gethostname", return_value="TEST-PC"):
            plan = sdk_setup.copilot_first_use_plan(self.venv)
        with patch("subprocess.Popen", side_effect=AssertionError("renderer executed")), \
             patch("socket.create_connection", side_effect=AssertionError("renderer opened a connection")):
            view = sdk_setup.render_copilot_first_use_preview(plan)

        self.assertEqual(view.title, "Orche: Copilot setup preview")
        self.assertEqual(view.dismiss_label, "Close")
        for value in (plan.targetHost, plan.venv, plan.interpreter, plan.cache,
                      plan.wheel.name, plan.wheel.sha256, plan.wheel.source,
                      plan.runtime.name, plan.runtime.sha256, plan.runtime.source):
            with self.subTest(value=value):
                self.assertIn(value, view.body)
        self.assertIn("Closing this preview does not approve installation.", view.body)
        self.assertIn("This preview does not pin the Python dependency set.", view.body)

        # A serialized plan or ambiguous display data is not an operator prompt.
        for invalid in (asdict(plan), replace(plan, targetHost="TEST-PC\nInstall"),
                        replace(plan, wheel=replace(plan.wheel, name="masked\u202ewheel")),
                        replace(plan, runtime=replace(plan.runtime, sha256="incomplete"))):
            with self.subTest(invalid=invalid):
                self.assertIsNone(sdk_setup.render_copilot_first_use_preview(invalid))

    def test_mix_with_apply_other_provider_or_no_venv_is_rejected(self):
        for args in (self.args + ["--apply"], self.args + ["--yes"],
                     ["--sdk-setup", "codex", "--sdk-venv", self.venv, "--first-use-plan"],
                     ["--first-use-plan"], ["--sdk-setup", "copilot", "--first-use-plan"]):
            with self.subTest(args=args), redirect_stderr(StringIO()), \
                 patch("builtins.input", side_effect=AssertionError("unexpected confirmation")), \
                 patch.object(installer, "setup_environment", side_effect=AssertionError("applied")):
                self.assertEqual(installer.bundle_intent(args).effect, "invalid")
                with self.assertRaises(SystemExit):
                    installer.main(args)

    def test_manual_selection_unknown_platform_and_ambiguous_path_are_not_managed(self):
        for env, arch, path in (({"COPILOT_CLI_PATH": ""}, "AMD64", self.venv),
                                ({"COPILOT_CLI_PATH": "bad.exe"}, "AMD64", self.venv),
                                ({}, "ARM64", self.venv), ({}, "AMD64", r"..\venv"),
                                ({}, "AMD64", r"\\host\share\venv")):
            with self.subTest(env=env, arch=arch, path=path), patch.dict(os.environ, env, clear=True), \
                 patch("platform.system", return_value="Windows"), patch("platform.machine", return_value=arch), \
                 patch("subprocess.Popen", side_effect=AssertionError("preview executed")), redirect_stderr(StringIO()):
                argv = ["--sdk-setup", "copilot", "--sdk-venv", path, "--first-use-plan"]
                self.assertEqual(installer.bundle_intent(argv).effect, "invalid")
                with self.assertRaises(SystemExit):
                    installer.main(argv)

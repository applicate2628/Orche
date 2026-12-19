"""An exact first-use plan is review data, never permission to install."""
from dataclasses import replace
from pathlib import Path, PureWindowsPath
import os
import sys
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from installation import sdk_setup


class CopilotFirstUseBoundPlanTests(TestCase):
    def setUp(self):
        root = PureWindowsPath("X:/") / "example"
        with patch.dict(os.environ, {}, clear=True), \
             patch("platform.system", return_value="Windows"), \
             patch("platform.machine", return_value="AMD64"), \
             patch("socket.gethostname", return_value="TEST-PC"):
            self.preview = sdk_setup.copilot_first_use_plan(str(root / "worker"))
        wheel, runtime = sdk_setup._COPILOT_REQUIRED_SETUP_PINS
        extra = sdk_setup.CopilotSetupAssetPin("sample_dep-1.0-py3-none-any.whl", 130, "1" * 64)
        pypi = "https://files.pythonhosted.org/packages/aa/bb/" + "a" * 60 + "/"
        release = "https://github.com/github/copilot-cli/releases/download/v1.0.114/"
        self.inputs = sdk_setup.CopilotFirstUseInputs(
            basePython=str(root / "base-python" / "python.exe"),
            basePythonSha256="2" * 64, pythonVersion=(3, 15, 2), pythonAbi="cp315",
            pythonPlatform="win_amd64", staging=str(root / "installation-stage"),
            closureEvidenceSha256="3" * 64,
            assets=((runtime, release + runtime.name), (extra, pypi + extra.name), (wheel, pypi + wheel.name)),
        )

    def test_same_preview_gains_exact_intended_writes_and_all_assets_but_never_authority(self):
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected effect")):
            self.assertIsNone(sdk_setup.copilot_first_use_binding(self.preview))
            plan = sdk_setup.bind_copilot_first_use_inputs(self.preview, self.inputs)
            view = sdk_setup.render_copilot_first_use_preview(plan)
            self.assertEqual(plan.status, "PREVIEW_ONLY")
            self.assertFalse(plan.authorizesExecution)
            self.assertEqual(view.dismiss_label, "Close")
            self.assertIn("CPython 3.15.2; cp315; win_amd64", view.body)
            self.assertIn("does not approve installation", view.body)
            self.assertIn("Closure evidence SHA-256: " + "3" * 64, view.body)
            self.assertIn("no model", view.body.lower())
            for item in (plan.targetHost, plan.venv, plan.interpreter, plan.cache,
                         self.inputs.basePython, self.inputs.staging, self.inputs.basePythonSha256):
                self.assertIn(item, view.body)
            for pin, source in self.inputs.assets:
                for item in (pin.name, pin.sha256, str(pin.size), source):
                    self.assertIn(item, view.body)

    def test_digest_canonicalizes_asset_order_but_binds_every_parameter(self):
        bind = sdk_setup.bind_copilot_first_use_inputs
        digest = sdk_setup.copilot_first_use_binding
        selected = digest(bind(self.preview, self.inputs))
        reordered = digest(bind(self.preview, replace(self.inputs, assets=self.inputs.assets[::-1])))
        self.assertRegex(selected, "^[0-9a-f]{64}$")
        self.assertEqual(selected, reordered)
        self.assertNotEqual(selected, digest(bind(self.preview, replace(self.inputs, pythonVersion=(3, 15, 3)))))
        self.assertNotEqual(selected, digest(bind(self.preview, replace(self.inputs, closureEvidenceSha256="4"*64))))
        self.assertNotEqual(selected, digest(bind(replace(self.preview, targetHost="OTHER-PC"), self.inputs)))
        self.assertNotEqual(selected, digest(bind(self.preview, replace(
            self.inputs, assets=tuple((pin, url.replace("/aa/bb/", "/aa/cc/"))
                                      for pin, url in self.inputs.assets)))))

    def test_refuses_incomplete_inputs_manual_url_overrides_and_write_aliases(self):
        bind = sdk_setup.bind_copilot_first_use_inputs
        pins = self.inputs.assets
        bad = (
            replace(self.inputs, assets=(pins[0], pins[2])),
            replace(self.inputs, assets=((pins[0][0], pins[0][1] + "?download=yes"), *pins[1:])),
            replace(self.inputs, assets=(pins[0], (pins[1][0], pins[1][1].replace("files.pythonhosted.org", "example.test")), pins[2])),
            replace(self.inputs, basePython=self.preview.interpreter),
            replace(self.inputs, staging=self.preview.venv),
            replace(self.inputs, staging=self.preview.cache + r"\subfolder"),
            replace(self.inputs, pythonAbi="cp315t"),
            replace(self.inputs, pythonVersion=(3, True, 2)),
        )
        for inputs in bad:
            with self.subTest(inputs=inputs):
                with self.assertRaises(ValueError):
                    bind(self.preview, inputs)
        with self.assertRaises(ValueError):
            bind(replace(self.preview, cache=self.preview.venv), self.inputs)
        with self.assertRaises(ValueError):
            bind(replace(self.preview, targetHost="test\nspoof"), self.inputs)

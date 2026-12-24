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
            basePythonSha256="2" * 64, baseRuntimeEvidenceSha256="7" * 64,
            baseBootstrapWheelSha256="8" * 64, pythonVersion=(3, 15, 2), pythonAbi="cp315",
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
                         self.inputs.basePython, self.inputs.staging, self.inputs.basePythonSha256,
                         self.inputs.baseRuntimeEvidenceSha256, self.inputs.baseBootstrapWheelSha256):
                self.assertIn(item, view.body)
            for pin, source in self.inputs.assets:
                for item in (pin.name, pin.sha256, str(pin.size), source):
                    self.assertIn(item, view.body)

    def test_private_task_dialog_is_a_bound_preview_not_consent(self):
        from installation import copilot_setup_dialog as dialog

        plan = sdk_setup.bind_copilot_first_use_inputs(self.preview, self.inputs)
        digest = sdk_setup.copilot_first_use_binding(plan)
        show = dialog._show_proposed_plan
        with patch.object(dialog, "_run_task_dialog", return_value=None) as native:
            self.assertIs(show(self.preview, digest, 11, "ru"), dialog._Decision.UNAVAILABLE)
            self.assertIs(show(plan, "0" * 64, 11, "ru"), dialog._Decision.UNAVAILABLE)
            self.assertIs(show(plan, digest, 11, "other"), dialog._Decision.UNAVAILABLE)
            native.assert_not_called()

        write_labels = {
            "ru": ("Подготовить одобренные архивы и временные файлы",
                   "Создать изолированное окружение и установить указанные пакеты wheel",
                   "Разместить совместимую исполняемую среду"),
            "en": ("Stage approved archives and temporary files",
                   "Create a new isolated venv and install the exact wheels",
                   "Materialize the matching runtime"),
        }
        for locale, cancel, proceed, target, writes, disclaimer, summary in (
            ("ru", "Отмена", "Завершить просмотр", "Целевой компьютер", "Планируемые изменения:",
             "Закрытие окна не означает согласия на установку.", "ничего не скачает и не установит"),
            ("en", "Cancel", "Finish preview", "Target computer", "Intended writes:",
             "Closing this preview does not approve installation.", "will not download or install anything"),
        ):
            with self.subTest(locale=locale):
                def inspect_config(config):
                    self.assertEqual(config.hwndParent, 11)
                    self.assertEqual(config.nDefaultButton, dialog._CANCEL)
                    self.assertEqual(config.cButtons, 2)
                    self.assertEqual(config.pButtons[1].pszButtonText, cancel)
                    self.assertEqual(config.pButtons[0].pszButtonText, proceed)
                    self.assertIsNone(config.pfCallback)
                    self.assertIn(summary, config.pszContent)
                    selected, availability = {
                        "ru": ("Запрошенный SDK: Copilot.", "Наличие SDK: не проверялось."),
                        "en": ("Requested SDK: Copilot.", "SDK availability: not checked."),
                    }[locale]
                    self.assertIn(selected, config.pszContent)
                    self.assertIn(availability, config.pszContent)
                    details = config.pszExpandedInformation
                    self.assertIn(f"{target}: {plan.targetHost}", details)
                    lines = details.splitlines()
                    self.assertIn(writes, lines)
                    start = lines.index(writes) + 1
                    paths = (self.inputs.staging, plan.venv, plan.cache)
                    self.assertEqual(lines[start:start + len(paths)], [
                        f"{label}: {path}" for label, path in zip(write_labels[locale], paths, strict=True)
                    ])
                    self.assertIn(disclaimer, details)
                    for value in (digest, plan.interpreter, self.inputs.basePython, self.inputs.basePythonSha256,
                                  self.inputs.closureEvidenceSha256):
                        self.assertIn(value, details)
                    for pin, source in self.inputs.assets:
                        for value in (pin.name, source, pin.sha256, str(pin.size)):
                            self.assertIn(value, details)
                    return dialog._CONTINUE

                with patch.object(dialog, "_run_task_dialog", side_effect=inspect_config):
                    self.assertIs(show(plan, digest, 11, locale), dialog._Decision.REQUESTED)
        for result, decision in ((dialog._CANCEL, dialog._Decision.CANCELLED),
                                 (None, dialog._Decision.UNAVAILABLE),
                                 (99, dialog._Decision.UNAVAILABLE)):
            with patch.object(dialog, "_run_task_dialog", return_value=result):
                self.assertIs(show(plan, digest, 11, "en"), decision)

    def test_dialog_context_requires_its_own_foreground_thread_in_an_active_session(self):
        from types import SimpleNamespace
        from installation import copilot_setup_dialog as dialog

        def owner(window, pid):
            pid._obj.value = self.pid
            return 7

        def session(pid, session_id):
            session_id._obj.value = self.session_id
            return 1

        self.pid, self.session_id = os.getpid(), 5
        user32 = SimpleNamespace(GetForegroundWindow=lambda: 11, GetWindowThreadProcessId=owner,
                                 IsWindowVisible=lambda _: 1, IsWindowEnabled=lambda _: 1)
        kernel32 = SimpleNamespace(GetCurrentThreadId=lambda: 7, ProcessIdToSessionId=session)
        check = dialog._is_owned_foreground_window
        with patch.object(dialog, "_is_active_session", return_value=True):
            self.assertTrue(check(user32, kernel32, object(), 11))
            self.assertFalse(check(user32, kernel32, object(), 12))
            self.pid += 1
            self.assertFalse(check(user32, kernel32, object(), 11))
            self.pid = os.getpid()
            self.session_id = 0
            self.assertFalse(check(user32, kernel32, object(), 11))
        self.session_id = 5
        with patch.object(dialog, "_is_active_session", return_value=False):
            self.assertFalse(check(user32, kernel32, object(), 11))

    def test_selected_release_binds_its_own_exact_pair_without_execution_authority(self):
        # A later reviewed release is data, not a global version change or an
        # assertion that the supplied lock was independently qualified.
        wheel = sdk_setup.FirstUseArtifact(
            "microsoft_copilot_sdk-4.2.3-py3-none-any.whl", "5" * 64,
            "https://pypi.org/project/microsoft-copilot-sdk/4.2.3/", 1234)
        runtime = sdk_setup.FirstUseArtifact(
            "github-copilot-5.6.7-win32-x64.tgz", "6" * 64,
            "https://github.com/github/copilot-cli/releases/tag/v5.6.7", 5678)
        selected = sdk_setup.CopilotFirstUseRelease(wheel, runtime)
        with patch.dict(os.environ, {}, clear=True), \
             patch("platform.system", return_value="Windows"), \
             patch("platform.machine", return_value="AMD64"), \
             patch("socket.gethostname", return_value="TEST-PC"):
            preview = sdk_setup.copilot_first_use_plan(self.preview.venv, selected_release=selected)
        self.assertIn("\\runtime\\5.6.7\\", preview.cache)
        pypi = "https://files.pythonhosted.org/packages/aa/bb/" + "a" * 60 + "/"
        url = "https://github.com/github/copilot-cli/releases/download/v5.6.7/"
        selected_wheel = (sdk_setup.CopilotSetupAssetPin(wheel.name, wheel.size, wheel.sha256), pypi + wheel.name)
        selected_runtime = (sdk_setup.CopilotSetupAssetPin(runtime.name, runtime.size, runtime.sha256), url + runtime.name)
        extra = self.inputs.assets[1]
        inputs = replace(self.inputs, assets=(selected_runtime, extra, selected_wheel))
        bind = sdk_setup.bind_copilot_first_use_inputs
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected effect")):
            plan = bind(preview, inputs)
            self.assertFalse(plan.authorizesExecution)
            self.assertEqual(plan.status, "PREVIEW_ONLY")
            self.assertRegex(sdk_setup.copilot_first_use_binding(plan), "^[0-9a-f]{64}$")
            self.assertIn(runtime.name, sdk_setup.render_copilot_first_use_preview(plan).body)
            for wrong in (
                self.inputs.assets,  # previous pair
                (selected_runtime, extra, self.inputs.assets[2]),  # mixed wheel
                (self.inputs.assets[0], extra, selected_wheel),  # mixed runtime
                (selected_runtime, selected_wheel),  # incomplete input set
                (selected_runtime, extra, (replace(selected_wheel[0], size=1235), selected_wheel[1])),
            ):
                with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                    bind(preview, replace(inputs, assets=wrong))
            with self.assertRaises(ValueError):
                bind(replace(preview, cache=self.preview.cache), inputs)
            # A preview selection cannot expand the current archive verifier gate.
            with self.assertRaises(sdk_setup.CopilotSetupAssetError):
                sdk_setup.validate_copilot_setup_assets(tuple(pin for pin, _ in inputs.assets), {})

        # The private installer route receives exact independently reviewed data,
        # not a CLI lock file, a caller's verified flag or an execution request.
        import runpy
        from installation import copilot_setup_dialog as dialog
        owner = runpy.run_path(str(ROOT / "install.py"))
        present = owner["_review_selected_copilot_release"]
        expected = sdk_setup.copilot_first_use_binding(plan)
        with patch.dict(os.environ, {}, clear=True), \
             patch("platform.system", return_value="Windows"), \
             patch("platform.machine", return_value="AMD64"), \
             patch("socket.gethostname", return_value="TEST-PC"), \
             patch("subprocess.Popen", side_effect=AssertionError("unexpected effect")), \
             patch.object(dialog, "_run_task_dialog", return_value=dialog._CONTINUE) as native:
            args = (preview.venv, selected, inputs)
            self.assertIs(present(*args, expected, 11, "en"), dialog._Decision.REQUESTED)
            self.assertEqual(native.call_count, 1)
            details = native.call_args.args[0].pszExpandedInformation
            for value in (expected, runtime.name, wheel.name, inputs.baseRuntimeEvidenceSha256,
                          inputs.baseBootstrapWheelSha256):
                self.assertIn(value, details)
            altered = replace(inputs, baseRuntimeEvidenceSha256="9" * 64)
            self.assertIs(present(preview.venv, selected, altered, expected, 11, "en"),
                          dialog._Decision.UNAVAILABLE)
            with patch.dict(os.environ, {"COPILOT_CLI_PATH": ""}):
                self.assertIs(present(*args, expected, 11, "en"), dialog._Decision.UNAVAILABLE)
            self.assertEqual(native.call_count, 1)

    def test_digest_canonicalizes_asset_order_but_binds_every_parameter(self):
        bind = sdk_setup.bind_copilot_first_use_inputs
        digest = sdk_setup.copilot_first_use_binding
        selected = digest(bind(self.preview, self.inputs))
        reordered = digest(bind(self.preview, replace(self.inputs, assets=self.inputs.assets[::-1])))
        self.assertRegex(selected, "^[0-9a-f]{64}$")
        self.assertEqual(selected, reordered)
        self.assertNotEqual(selected, digest(bind(self.preview, replace(self.inputs, pythonVersion=(3, 15, 3)))))
        self.assertNotEqual(selected, digest(bind(self.preview, replace(self.inputs, closureEvidenceSha256="4"*64))))
        self.assertNotEqual(selected, digest(bind(self.preview, replace(self.inputs, baseRuntimeEvidenceSha256="9"*64))))
        self.assertNotEqual(selected, digest(bind(self.preview, replace(self.inputs, baseBootstrapWheelSha256="9"*64))))
        self.assertNotEqual(selected, digest(bind(replace(self.preview, targetHost="OTHER-PC"), self.inputs)))
        self.assertNotEqual(selected, digest(bind(self.preview, replace(
            self.inputs, assets=tuple((pin, url.replace("/aa/bb/", "/aa/cc/"))
                                      for pin, url in self.inputs.assets)))))

    def test_refuses_incomplete_inputs_manual_url_overrides_and_write_aliases(self):
        bind = sdk_setup.bind_copilot_first_use_inputs
        pins = self.inputs.assets
        inside_base = PureWindowsPath(self.inputs.basePython) / "work"
        bad = (
            replace(self.inputs, assets=(pins[0], pins[2])),
            replace(self.inputs, assets=((pins[0][0], pins[0][1] + "?download=yes"), *pins[1:])),
            replace(self.inputs, assets=(pins[0], (pins[1][0], pins[1][1].replace("files.pythonhosted.org", "example.test")), pins[2])),
            replace(self.inputs, basePython=self.preview.interpreter),
            replace(self.inputs, staging=str(inside_base)),
            replace(self.inputs, staging=self.preview.venv),
            replace(self.inputs, staging=self.preview.cache + r"\subfolder"),
            replace(self.inputs, pythonAbi="cp315t"),
            replace(self.inputs, pythonVersion=(3, True, 2)),
            replace(self.inputs, baseRuntimeEvidenceSha256=""),
            replace(self.inputs, baseBootstrapWheelSha256=""),
        )
        for inputs in bad:
            with self.subTest(inputs=inputs):
                with self.assertRaises(ValueError):
                    bind(self.preview, inputs)
        python, cache = sdk_setup._copilot_first_use_locations(inside_base)
        with self.assertRaisesRegex(ValueError, "distinct setup locations"):
            bind(replace(self.preview, venv=str(inside_base), interpreter=python, cache=cache), self.inputs)
        with self.assertRaises(ValueError):
            bind(replace(self.preview, cache=self.preview.venv), self.inputs)
        with self.assertRaises(ValueError):
            bind(replace(self.preview, targetHost="test\nspoof"), self.inputs)

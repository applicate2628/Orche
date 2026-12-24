"""Bundled launch preflight uses installer arguments before retaining or dispatching."""
import importlib.util
import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BundleIntentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(sys.path.__setitem__, slice(None), sys.path.copy())
        cls.launcher = load("lifetime_launcher_test", ROOT / "scripts/distribution/launch.py")
        cls.installer = load("lifetime_installer_test", ROOT / "install.py")

    def launch(self, args, lifetime=()):
        launcher = self.launcher
        exe, entry = Path(sys.executable), ROOT / "install.py"
        err, out = io.StringIO(), io.StringIO()
        with (patch.object(launcher, "resolve_launch", return_value=(exe, entry)),
              patch.object(launcher, "_distribution_module", return_value=self.installer),
              patch.object(launcher, "retain_bundle", return_value=(exe, entry)) as retain,
              patch.object(launcher, "_exec_child", return_value=0) as dispatch,
              redirect_stderr(err), redirect_stdout(out)):
            status = launcher.main([*lifetime, *args])
        self.last_stdout = out.getvalue()
        return status, retain.call_count, dispatch.call_count, err.getvalue()

    @property
    def lifetimes(self):
        return ((), ("--retain-to", str(ROOT / "never-created")), ("--permanent-runtime",))

    def test_copilot_preview_pin_refusal_never_imports_candidate_code(self):
        from types import SimpleNamespace

        launcher = self.launcher
        entry = ROOT / "install.py"
        windows = SimpleNamespace(platform="win32", executable=sys.executable, dont_write_bytecode=True,
                                  flags=SimpleNamespace(isolated=True))

        def mismatched_pin(*_args):
            raise ValueError("pin mismatch")

        # Loading any executable module from the candidate is already an
        # effect, even if that module's own verifier later refuses the pin.
        with (patch.object(launcher, "sys", windows),
              patch.object(launcher, "resolve_launch", return_value=(Path(sys.executable), entry)),
              patch.object(launcher, "_member", return_value=entry),
              patch.object(launcher, "_exec_child", side_effect=AssertionError("launched a child")),
              patch.object(launcher, "retain_bundle", side_effect=AssertionError("retained a bundle")),
              patch.object(launcher, "_distribution_module", return_value=SimpleNamespace(
                  verify_payload_seal_file=mismatched_pin,
              )) as load):
            proposed = getattr(launcher, "_show_retained_copilot_setup_proposal", None)
            if proposed is not None:
                self.assertIsNone(proposed(object(), plan_sha256="a" * 64, detached_seal=ROOT / "README.md",
                                           payload_sha256="b" * 64, parent_window=13, language="en"))
            load.assert_not_called()
        self.assertFalse(hasattr(self.installer, "_show_copilot_setup_proposal"))

    def test_preview_forms_share_lifetime_independence(self):
        for args in (["--clients", "codex", "--global", "--uninstall"],
                     ["--clients", "codex", "--global", "--materialize-legacy-skills"],
                     ["--clients", "codex", "--reviewed-hook-snapshot", "input.json",
                      "--reviewed-hook-snapshot-sha256", "a" * 64],
                     ["--sdk-setup", "codex", "--sdk-venv", "worker"]):
            for lifetime in self.lifetimes:
                with self.subTest(args=args, lifetime=lifetime):
                    self.assertEqual(self.launch(args, lifetime)[:3], (0, 0, 1))

    def test_parse_errors_report_owner_without_retention_or_dispatch(self):
        for args, token in (
            (["--clients", "codex", "--global", "--uninstall", "--not-a-real-option"], "--not-a-real-option"),
            (["--clients", "codex", "--", "--uninstall"], "--uninstall"),
            (["--sdk-setup", "codex", "--apply"], "--sdk-venv"),
            (["--clients", "unknown-client"], "unknown-client"),
            (["--clients", "codex", "--global", "--apply"], "--apply requires"),
            (["--clients", "codex", "--reviewed-hook-snapshot", "input", "--reviewed-hook-snapshot-sha256",
              "a" * 64, "--apply", "--dry-run"], "separate explicit Codex"),
            (["--clients", "codex", "claude", "--global", "--no-such-argument"], "--no-such-argument"),
        ):
            for lifetime in self.lifetimes:
                with self.subTest(args=args, lifetime=lifetime):
                    status, retained, dispatched, message = self.launch(args, lifetime)
                    self.assertEqual((status, retained, dispatched), (2, 0, 0))
                    self.assertIn(token, message)

    def test_noninteractive_menu_refuses_before_retention_or_dispatch(self):
        closed = io.StringIO()
        closed.close()
        unreadable = Mock(spec=io.TextIOBase)
        unreadable.isatty.side_effect = OSError("stdin unavailable")
        for name, stdin in (("non-terminal", io.StringIO()), ("missing", None),
                            ("closed", closed), ("unavailable", unreadable)):
            with self.subTest(stdin=name), patch.object(sys, "stdin", stdin):
                code, retained, dispatched, message = self.launch(["--global"], self.lifetimes[1])
                self.assertEqual((code, retained, dispatched), (2, 0, 0))
                self.assertIn("No interactive terminal: specify --clients", message)
                self.assertIn("Nothing applied.", message)
                direct_error = io.StringIO()
                with redirect_stderr(direct_error):
                    self.assertEqual(self.installer.main(["--global"]), 2)
                self.assertEqual(message, direct_error.getvalue())

    @unittest.skipUnless(sys.platform == "win32", "Windows null device")
    def test_windows_null_device_is_not_interactive_menu_input(self):
        with open(os.devnull, encoding="utf-8") as stdin, patch.object(sys, "stdin", stdin):
            for lifetime in self.lifetimes:
                with self.subTest(lifetime=lifetime):
                    status, retained, dispatched, message = self.launch(["--global"], lifetime)
                    self.assertEqual((status, retained, dispatched), (2, 0, 0))
                    self.assertIn("No interactive terminal: specify --clients", message)
                    self.assertIn("Nothing applied.", message)
            err = io.StringIO()
            with (redirect_stderr(err), patch.object(self.installer, "_show_clients") as menu,
                  patch.object(self.installer, "_run_production") as dispatch,
                  patch("builtins.input", side_effect=EOFError) as request):
                self.assertEqual(self.installer.main(["--global"]), 2)
                menu.assert_not_called()
                request.assert_not_called()
                dispatch.assert_not_called()
            self.assertEqual(err.getvalue(), message)
            for flags in (["--clients", "codex", "--dry-run"], ["--list-clients"], ["--help"]):
                self.assertEqual(self.launch(flags)[:3], (0, 0, 1))
            destination = self.lifetimes[1][1]
            self.assertEqual(self.launch([], ("--retain-only", destination))[:3], (0, 1, 0))

    def test_noninteractive_explicit_retention_and_client_selection_still_work(self):
        destination = self.lifetimes[1][1]
        with patch.object(sys, "stdin", io.StringIO()):
            self.assertEqual(self.launch([], ("--retain-only", destination))[:3], (0, 1, 0))
            self.assertEqual(self.launch(["--global", "--clients", "codex"], self.lifetimes[1])[:3], (0, 1, 1))

    def test_potential_writes_still_require_explicit_lifetime(self):
        for args in (["--clients", "codex", "--target=--uninstall"],
                     ["--clients", "codex", "--global", "--uninstall", "--apply"],
                     ["--global", "--uninstall"],
                     ["--sdk-setup", "codex", "--sdk-venv", "worker", "--apply"]):
            with self.subTest(args=args), patch.object(self.installer, "_has_menu_terminal", return_value=True):
                self.assertEqual(self.launch(args)[:3], (2, 0, 0))
                self.assertEqual(self.launch(args, self.lifetimes[1])[:3], (0, 1, 1))
                self.assertEqual(self.launch(args, self.lifetimes[2])[:3], (0, 0, 1))

    def test_shared_hook_preview_still_requires_the_permanent_runtime(self):
        args = ["--clients", "codex", "--global", "--shared-hook-runtime", "--dry-run"]
        self.assertEqual(self.launch(args)[:3], (2, 0, 0))
        self.assertEqual(self.launch(args, self.lifetimes[1])[:3], (2, 0, 0))
        self.assertEqual(self.launch(args, self.lifetimes[2])[:3], (0, 0, 1))

    def test_missing_owner_reports_dependency_and_never_retains_or_dispatches(self):
        missing = ModuleNotFoundError("no module", name="installation.missing_rules")
        for lifetime in self.lifetimes:
            with self.subTest(lifetime=lifetime), patch.object(self.installer, "bundle_intent", side_effect=missing):
                code, retained, dispatched, message = self.launch(["--clients", "codex", "--uninstall"], lifetime)
                self.assertEqual((code, retained, dispatched), (2, 0, 0))
                self.assertIn("installation.missing_rules", message)

    def test_provider_only_refusal_precedes_retention(self):
        args = ["--clients", "antigravity", "--global", "--replace-codex-document", "a" * 64 + ":0:1"]
        for lifetime in self.lifetimes:
            with self.subTest(lifetime=lifetime):
                code, retained, dispatched, err = self.launch(args, lifetime)
                self.assertEqual((code, retained, dispatched), (1, 0, 0))
                self.assertIn("Antigravity projection", err)

    def test_static_sdk_refusals_preserve_native_output(self):
        for lifetime in self.lifetimes:
            with self.subTest(lifetime=lifetime):
                code, retained, dispatched, err = self.launch(
                    ["--sdk-setup", "grok", "--sdk-venv", "worker", "--apply"], lifetime)
                self.assertEqual((code, retained, dispatched), (2, 0, 0))
                self.assertEqual(self.last_stdout.rstrip(), self.installer.setup_guidance("grok", None))
                self.assertIn("No verified agent SDK package", err)
                code, retained, dispatched, err = self.launch(
                    ["--sdk-setup", "codex", "--sdk-venv=", "--apply"], lifetime)
                self.assertEqual((code, retained, dispatched), (2, 0, 0))
                self.assertIn("Specify --sdk-venv", err)

    def test_independent_client_previews_still_dispatch_in_original_order(self):
        args = ["--clients", "claude", "codex", "--global", "--dry-run",
                "--replace-codex-document", "a" * 64 + ":0:1"]
        for lifetime in self.lifetimes:
            with self.subTest(lifetime=lifetime):
                self.assertEqual(self.launch(args, lifetime)[:3], (0, 0, 1))
        out = io.StringIO()
        with (patch.object(self.installer, "_run_production", side_effect=[0, 1]) as call,
              redirect_stdout(out)):
            self.assertEqual(self.installer.main(args), 1)
        self.assertEqual([c.args[0] for c in call.call_args_list], ["codex", "claude"])
        self.assertIn("codex: PREVIEW COMPLETE (0)", out.getvalue())
        self.assertIn("claude: STOPPED (1)", out.getvalue())

    def test_selected_snapshot_completion_describes_actual_effect(self):
        args = ["--clients", "codex", "--reviewed-hook-snapshot", "input.json",
                "--reviewed-hook-snapshot-sha256", "a" * 64]
        for extra, label in [([], "PREVIEW COMPLETE"), (["--apply"], "COMPLETE")]:
            with self.subTest(extra=extra):
                out = io.StringIO()
                with patch.object(self.installer, "_run_production", return_value=0), redirect_stdout(out):
                    self.assertEqual(self.installer.main([*args, *extra]), 0)
                self.assertEqual(out.getvalue().strip(), f"codex: {label} (0)")

    def test_missing_classifier_callable_is_a_clean_refusal(self):
        for lifetime in self.lifetimes:
            with (self.subTest(lifetime=lifetime), patch.object(self.installer, "bundle_intent", None)):
                code, retained, dispatched, err = self.launch(["--clients", "codex", "--uninstall"], lifetime)
                self.assertEqual((code, retained, dispatched), (2, 0, 0))
                self.assertIn("bundle_intent", err)

    def test_mixed_implicit_preview_uses_same_no_copy_path(self):
        args = ["--clients", "codex", "claude", "--reviewed-hook-snapshot", "input",
                "--reviewed-hook-snapshot-sha256", "a" * 64]
        for lifetime in self.lifetimes:
            with self.subTest(lifetime=lifetime):
                self.assertEqual(self.launch(args, lifetime)[:3], (0, 0, 1))
        out = io.StringIO()
        with (patch.object(self.installer, "_run_production", side_effect=[0, 2]) as call,
              redirect_stdout(out)):
            self.assertEqual(self.installer.main(args), 2)
        self.assertEqual([c.args[0] for c in call.call_args_list], ["codex", "claude"])
        self.assertIn("codex: PREVIEW COMPLETE (0)", out.getvalue())
        self.assertIn("claude: STOPPED (2)", out.getvalue())

    def test_all_refused_or_mixed_possible_write_is_not_dispatched(self):
        for tail, expected, reason in [
            (["--global", "--apply"], 2, "--apply requires"),
            (["--global", "--replace-codex-document", "a" * 64 + ":0:1"],
             1, "E_CODEX_DOCUMENT_SELECTION_INVALID"),
        ]:
            for lifetime in self.lifetimes:
                with self.subTest(tail=tail, lifetime=lifetime):
                    code, retained, dispatched, err = self.launch(["--clients", "codex", "claude", *tail], lifetime)
                    self.assertEqual((code, retained, dispatched), (expected, 0, 0))
                    self.assertIn(reason, err)

    def test_qualified_selected_argument_uses_same_backend_and_only_passes_factory(self):
        from production_installer import _repo_root
        import production_installer as backend
        factory = object()  # Not callable: the selector must pass this to the pending-effect owner, not open it.
        for args in (["--global", "--update-owned-skill", "example"],
                     ["--clients", "codex", "-Global", "--update-owned-skill=example"]):
            with (self.subTest(args=args), patch.object(backend, "_update_owned_skill", return_value=0) as sink,
                  patch.object(self.installer, "_run_production") as external):
                operation = self.installer.bundle_selected_operation(args)
                self.assertEqual(operation(factory), 0)
                sink.assert_called_once_with(_repo_root(Path(backend.__file__)), "example",
                                             dry_run=False, selected_commit_journal_factory=factory)
                external.assert_not_called()

    def test_no_selected_capability_for_other_valid_operations(self):
        for argv in (["--global", "--update-owned-skill=x", "--dry-run"],
                     ["--global", "--update-owned-skill", "x", "-DryRun"],
                     ["--clients", "codex", "--global"], ["--list-clients"],
                     ["--sdk-setup", "codex", "--sdk-venv", "sdk", "--apply"]):
            with self.subTest(argv=argv):
                self.assertIsNone(self.installer.bundle_selected_operation(argv))

    def test_selected_qualified_launch_never_inherits_ambient_python_path(self):
        import os
        from types import SimpleNamespace
        launcher, installer = self.launcher, self.installer
        args = ["--permanent-runtime", "--global", "--update-owned-skill", "example"]
        exe, entry = Path(sys.executable), ROOT / "install.py"

        def resolved(root, executable, journal):
            journal.update(librarySha256="a" * 64)
            return exe, entry

        local_sys = SimpleNamespace(executable=str(exe), flags=SimpleNamespace(isolated=True),
                                    dont_write_bytecode=True, stderr=sys.stderr)
        env = launcher.child_environment(dict(os.environ))
        with (patch.object(launcher, "resolve_launch", resolved),
              patch.object(launcher, "_distribution_module", return_value=installer),
              patch.object(launcher, "sys", local_sys),
              patch.object(launcher, "_exec_child", return_value=11) as dispatch,
              patch.object(launcher, "_selected_commit_journal_factory") as create):
            with patch.dict(os.environ, {**env, "PYTHONPATH": "not-an-approved-module"}, clear=True):
                self.assertEqual(launcher.main(args), 11)
                child_exe, child_args, child_env = dispatch.call_args.args
                self.assertEqual(child_exe, str(exe))
                self.assertEqual(child_args, [str(exe), "-I", "-B", str(Path(launcher.__file__)), *args])
                self.assertNotIn("PYTHONPATH", child_env)
                create.assert_not_called()
            import production_installer as backend
            with (patch.dict(os.environ, env, clear=True),
                  patch.object(backend, "_update_owned_skill", return_value=0) as sink):
                self.assertEqual(launcher.main(args), 0)
                self.assertEqual(dispatch.call_count, 1)
                self.assertEqual(create.call_args.args[1], "a" * 64)
                self.assertIs(sink.call_args.kwargs["selected_commit_journal_factory"], create.return_value)

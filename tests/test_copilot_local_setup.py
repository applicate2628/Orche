"""Exact local Copilot wheels use the ordinary selected-environment owner."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from installation import sdk_setup


class LocalCopilotSetupTests(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory(dir=ROOT)
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.target = self.root / "worker"
        self.target.mkdir()
        (self.target / "pyvenv.cfg").write_text("test marker", encoding="utf-8")
        self.python = sdk_setup.environment_python(self.target)
        self.python.parent.mkdir()
        self.python.write_text("fixture only", encoding="utf-8")
        (self.target / "unrelated").write_text("keep", encoding="utf-8")
        self.artifacts = self.root / "artifacts"
        self.artifacts.mkdir()
        self.sdk = self.asset("microsoft_copilot_sdk-4.2.3-py3-none-any.whl", "microsoft-copilot-sdk", "4.2.3")
        self.dependency = self.asset("example_dependency-1.0-py3-none-any.whl", "example-dependency", "1.0")
        self.runtime = self.asset("github-copilot-5.6.7-win32-x64.tgz", None, None)
        self.runtime["url"] = "https://github.com/github/copilot-cli/releases/download/v5.6.7/" + self.runtime["name"]
        self.lock = {"schema": "orche.copilot-local-install-lock.v1",
                     "target": {"version": [3, 15, 2], "abi": "cp315", "platform": "win_amd64"},
                     "sdkVersion": "4.2.3", "runtimeVersion": "5.6.7",
                     "wheels": [self.sdk, self.dependency], "runtime": self.runtime}
        self.paths = {row["name"]: self.artifacts / row["name"]
                      for row in (self.sdk, self.dependency, self.runtime)}
        self.locations = self.root / "locations.json"
        self.locations.write_text(json.dumps({name: str(path) for name, path in self.paths.items()}),
                                  encoding="utf-8")

    def asset(self, name, project, version):
        content = name.encode("ascii")
        (self.artifacts / name).write_bytes(content)
        row = {"name": name, "size": len(content), "sha256": sha256(content).hexdigest(),
               "url": "https://files.pythonhosted.org/packages/aa/bb/" + "a" * 60 + "/" + name}
        if project is not None:
            row.update(project=project, version=version)
        return row

    def test_exact_missing_wheels_only_use_offline_pip_and_existing_venv(self):
        calls = []
        def run(command, **kwargs):
            calls.append(command)
            if "-c" in command:
                return SimpleNamespace(returncode=0, stdout=json.dumps(
                    ["microsoft-copilot-sdk"] if len(calls) == 1 else []))
            if "install" in command:
                self.assertIn("--require-hashes", command)
                self.assertIn("--no-deps", command)
                self.assertIn("--no-index", command)
                self.assertNotIn("--upgrade", command)
                requirements = Path(command[command.index("-r") + 1]).read_text(encoding="utf-8")
                self.assertIn(self.sdk["sha256"], requirements)
                self.assertNotIn(self.dependency["name"], requirements)
                self.assertNotIn(self.runtime["name"], requirements)
            return SimpleNamespace(returncode=0)
        with patch.object(sdk_setup, "_read_owned_copilot_local_lock", return_value=self.lock), \
             patch("subprocess.run", side_effect=run):
            result = sdk_setup.setup_environment("copilot", str(self.target), apply=True,
                                                  artifacts=str(self.locations))
        self.assertEqual(result, 0)
        self.assertEqual(len(calls), 4)
        self.assertEqual((self.target / "unrelated").read_text(encoding="utf-8"), "keep")

    def test_invalid_optional_runtime_location_warns_without_blocking_sdk_only(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO

        runtime_name = self.runtime["name"]
        for invalid in (None, runtime_name, str(self.artifacts / "wrong-name.tgz")):
            with self.subTest(invalid=invalid):
                inventory = {name: str(path) for name, path in self.paths.items()}
                inventory[runtime_name] = invalid
                self.locations.write_text(json.dumps(inventory), encoding="utf-8")
                calls = []
                original_open = Path.open
                forbidden = Path(invalid) if isinstance(invalid, str) else None

                def guarded_open(path, *args, **kwargs):
                    if forbidden is not None and path == forbidden:
                        self.fail("An invalid optional runtime location must not be opened.")
                    return original_open(path, *args, **kwargs)

                def run(command, **kwargs):
                    calls.append(command)
                    if "-c" in command:
                        missing = ["microsoft-copilot-sdk"] if len(calls) == 1 else []
                        return SimpleNamespace(returncode=0, stdout=json.dumps(missing))
                    if "install" in command:
                        self.assertIn("--require-hashes", command)
                        self.assertIn("--no-deps", command)
                        self.assertIn("--no-index", command)
                        self.assertNotIn("--upgrade", command)
                        requirements = Path(command[command.index("-r") + 1]).read_text(
                            encoding="utf-8")
                        self.assertIn(self.sdk["sha256"], requirements)
                        self.assertNotIn(self.dependency["name"], requirements)
                        self.assertNotIn(runtime_name, requirements)
                    return SimpleNamespace(returncode=0)

                stderr, stdout = StringIO(), StringIO()
                with patch.object(sdk_setup, "_read_owned_copilot_local_lock", return_value=self.lock), \
                     patch.object(Path, "open", guarded_open), \
                     patch("subprocess.run", side_effect=run), \
                     redirect_stderr(stderr), redirect_stdout(stdout):
                    result = sdk_setup.setup_environment("copilot", str(self.target), apply=True,
                                                          artifacts=str(self.locations))
                self.assertEqual(result, 0)
                self.assertEqual(len(calls), 4)
                self.assertIn("SDK-only setup is independent.", stderr.getvalue())
                self.assertNotIn("Matching pinned runtime archive bytes verified", stdout.getvalue())
                self.assertEqual((self.target / "unrelated").read_text(encoding="utf-8"), "keep")

    def test_invalid_required_wheel_location_still_refuses_before_install(self):
        for invalid in (None, self.sdk["name"], str(self.artifacts / "wrong-name.whl")):
            with self.subTest(invalid=invalid):
                inventory = {name: str(path) for name, path in self.paths.items()}
                inventory[self.sdk["name"]] = invalid
                self.locations.write_text(json.dumps(inventory), encoding="utf-8")
                with patch.object(sdk_setup, "_read_owned_copilot_local_lock", return_value=self.lock), \
                     patch("subprocess.run", return_value=SimpleNamespace(
                         returncode=0, stdout=json.dumps(["microsoft-copilot-sdk"]))) as run:
                    self.assertNotEqual(sdk_setup.setup_environment(
                        "copilot", str(self.target), apply=True, artifacts=str(self.locations)), 0)
                self.assertEqual(run.call_count, 1)
                self.assertIn("-c", run.call_args.args[0])

    def test_bad_archive_or_existing_version_conflict_stops_before_install(self):
        with patch.object(sdk_setup, "_read_owned_copilot_local_lock", return_value=self.lock), \
             patch("subprocess.run", return_value=SimpleNamespace(returncode=2, stdout="")) as run:
            self.assertNotEqual(sdk_setup.setup_environment("copilot", str(self.target), apply=True,
                                                             artifacts=str(self.locations)), 0)
            self.assertEqual(run.call_count, 1)
            self.assertNotIn("pip", run.call_args.args[0])
        self.paths[self.sdk["name"]].write_bytes(b"wrong bytes")
        with patch.object(sdk_setup, "_read_owned_copilot_local_lock", return_value=self.lock), \
             patch("subprocess.run", return_value=SimpleNamespace(
                 returncode=0, stdout=json.dumps(["microsoft-copilot-sdk"]))) as run:
            self.assertNotEqual(sdk_setup.setup_environment("copilot", str(self.target), apply=True,
                                                             artifacts=str(self.locations)), 0)
            self.assertEqual(run.call_count, 1)  # Read-only probe, never pip.
        with patch.object(sdk_setup, "_read_owned_copilot_local_lock", return_value=self.lock), \
             patch("subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="[]")) as run, \
             patch("tempfile.mkdtemp", side_effect=AssertionError("already matched: no writes")):
            self.assertEqual(sdk_setup.setup_environment("copilot", str(self.target), apply=True,
                                                          artifacts=str(self.root / "no-longer-needed")), 0)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.args[0][-1], "check")

    def test_retry_checks_dependency_consistency_even_when_all_wheels_are_present(self):
        from contextlib import redirect_stdout
        from io import StringIO

        installed = False
        check_results = iter((7, 7, 0))
        calls = []
        prior = {path: path.read_bytes() for path in self.target.rglob("*") if path.is_file()}

        def run(command, **kwargs):
            nonlocal installed
            if "-c" in command:
                calls.append("metadata")
                return SimpleNamespace(returncode=0, stdout=json.dumps(
                    [] if installed else ["microsoft-copilot-sdk"]))
            if command[-1] == "check":
                calls.append("check")
                return SimpleNamespace(returncode=next(check_results))
            if "install" in command:
                self.assertFalse(installed)
                calls.append("install")
                installed = True
                return SimpleNamespace(returncode=0)
            self.fail(f"Unexpected subprocess: {command}")

        def apply(artifacts, expected):
            output = StringIO()
            with redirect_stdout(output):
                result = sdk_setup.setup_environment("copilot", str(self.target),
                    apply=True, artifacts=str(artifacts))
            self.assertEqual(result, expected)
            self.assertEqual("Exact local SDK package metadata present" in output.getvalue(), expected == 0)
            for path, content in prior.items():
                self.assertEqual(path.read_bytes(), content)

        with patch.object(sdk_setup, "_read_owned_copilot_local_lock", return_value=self.lock), \
             patch("subprocess.run", side_effect=run):
            with patch("tempfile.mkdtemp", side_effect=AssertionError("preview writes no files")):
                self.assertEqual(sdk_setup.setup_environment("copilot", str(self.target),
                    apply=False, artifacts=str(self.locations)), 0)
            self.assertEqual(calls, [])
            apply(self.locations, 7)
            # Metadata is now present, but the earlier dependency check failed.
            # A matched retry needs no wheel files, temporary workspace or pip install.
            with patch("tempfile.mkdtemp", side_effect=AssertionError("matching retry writes no files")):
                apply(self.root / "no-longer-needed", 7)
                apply(self.root / "no-longer-needed", 0)
        self.assertEqual(calls, ["metadata", "install", "check",
                                 "metadata", "check", "metadata", "check"])

    def test_ordinary_cli_routes_path_only_with_existing_apply_semantics(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("local_sdk_installer", ROOT / "install.py")
        owner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(owner)
        argv = ["--sdk-setup", "copilot", "--sdk-venv", str(self.target),
                "--sdk-artifacts", str(self.locations)]
        with patch.object(owner, "setup_environment", return_value=0) as setup:
            self.assertEqual(owner.bundle_intent(argv).effect, "preview")
            self.assertEqual(owner.main(argv), 0)
            setup.assert_called_once_with("copilot", str(self.target), apply=False,
                                          artifacts=str(self.locations))
            setup.reset_mock()
            self.assertEqual(owner.bundle_intent(argv + ["--apply"]).effect, "may-apply")
            self.assertEqual(owner.main(argv + ["--apply"]), 0)
            setup.assert_called_once_with("copilot", str(self.target), apply=True,
                                          artifacts=str(self.locations))
        self.assertEqual(owner.bundle_intent(argv + ["--first-use-plan"]).effect, "invalid")
        self.assertEqual(owner.bundle_intent(["--sdk-setup", "codex", *argv[2:]]).effect, "invalid")
        self.assertEqual(owner.bundle_intent(["--sdk-artifacts", str(self.locations)]).effect, "invalid")

"""Source-layout and memory-only runtime evidence checks for the SDK distribution."""
import importlib.util
import ast
import hashlib
import sys
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
import tempfile
from unittest.mock import Mock, patch
from contextlib import redirect_stderr
import io
import os
import subprocess

ROOT = Path(__file__).resolve().parents[1]

def load(name):
    spec = importlib.util.spec_from_file_location("presdk_" + name,
        ROOT / "scripts/distribution" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

class SdkDistributionTests(unittest.TestCase):
    def setUp(self):
        self.builder = load("build")
        self.launcher = load("launch")

    def test_current_factory_role_manifest_is_valid(self):
        with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
            installer = __import__("production_installer")
        manifest = installer._source_codex_role_manifest(ROOT, ROOT / "src.codex/agents")
        self.assertTrue(manifest["roles"])

    def test_factory_role_byte_drift_is_still_refused(self):
        with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
            installer = __import__("production_installer")
        original = installer._file_sha256
        def changed_role(path):
            return "0" * 64 if Path(path).suffix == ".toml" else original(path)
        with patch.object(installer, "_file_sha256", side_effect=changed_role):
            with self.assertRaisesRegex(ValueError, "role digest"):
                installer._source_codex_role_manifest(ROOT, ROOT / "src.codex/agents")

    def test_selected_application_inputs_exist_in_current_layout(self):
        for name in self.builder.APP_INPUTS:
            with self.subTest(input=name):
                self.assertFalse(Path(name).is_absolute())
                self.assertTrue((ROOT / name).exists())
        selected = set(self.builder.APP_INPUTS)
        self.assertTrue({"install.py", "scripts", "src.codex", "adapters", "assets/branding",
                         "references-codex", "shared"} <= selected)
        self.assertFalse({"src.claude", "references-claude"} & selected)

    def test_qualified_evidence_bytes_are_preserved(self):
        evidence = {"schemaVersion": 2, "target": "windows-x64",
                    "runtimeProfile": "cpython-stdlib-only",
                    "runtime": {"python.exe": ["file", "a" * 64, False]},
                    "notices": {"LICENSE": ["file", "b" * 64, False]}}
        raw = json.dumps(evidence, indent=2).encode() + b"\r\n"
        path = SimpleNamespace(read_bytes=Mock(return_value=raw))
        self.assertEqual(self.builder._read_runtime_evidence(path, "windows-x64"), (raw, evidence))
        with self.assertRaises(ValueError):
            self.builder._read_runtime_evidence(path, "linux-x64")

    def test_runtime_and_notice_inventory_both_remain_required(self):
        runtime, notices = object(), Path("notices")
        evidence = {"target": "linux-x64", "runtime": {"r": ["directory"]},
                    "notices": {"n": ["directory"]}}
        with patch.object(self.builder, "_payload_inventory", side_effect=[
            evidence["runtime"], evidence["notices"]]) as inventory:
            self.builder._verify_runtime_evidence(runtime, notices, evidence)
            self.assertEqual(inventory.call_count, 2)
        for observed in (({}, evidence["notices"]), (evidence["runtime"], {})):
            with self.subTest(observed=observed), patch.object(
                    self.builder, "_payload_inventory", side_effect=observed):
                with self.assertRaises(ValueError):
                    self.builder._verify_runtime_evidence(runtime, notices, evidence)

    def test_duplicate_evidence_fields_are_refused(self):
        path = SimpleNamespace(read_bytes=lambda: b'{"schemaVersion":1,"schemaVersion":1}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.builder._read_runtime_evidence(path, "windows-x64")

    def _bundle_inputs(self, root):
        source, runtime, output = (root / name for name in ("source", "runtime", "output"))
        for name in self.builder.APP_INPUTS:
            path = source / name
            if path.suffix in {".py", ".toml", ".md"} or path.name == "LICENSE":
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("fixture")
            else:
                path.mkdir(parents=True, exist_ok=True)
        dist = source / "scripts/distribution"
        dist.mkdir()
        for name in ("build.py", "launch.py"):
            (dist / name).write_bytes((ROOT / "scripts/distribution" / name).read_bytes())
        for name in ("README.md", "runtime-evidence.md", "historical-assembly.md"):
            (dist / name).write_text("fixture")
        histories = dist / "locks"
        histories.mkdir()
        (histories / "old.txt").write_text("historical input")
        notices = dist / "notices"
        selected = notices / "python-build-standalone/linux-x64-cp315"
        selected.mkdir(parents=True)
        (selected / "LICENSE.txt").write_text("qualified notice")
        other_target = selected.with_name("windows-x64-cp315")
        other_target.mkdir()
        (other_target / "LICENSE.txt").write_text("unselected notice")
        historical = notices / "historical-dependency"
        historical.mkdir()
        (historical / "LICENSE.txt").write_text("historical notice")
        interpreter = runtime / "bin/python3"
        interpreter.parent.mkdir(parents=True)
        interpreter.write_text("synthetic interpreter")
        backend = runtime / "lib/python3.15/lib-dynload/_dbm.cpython-315-x86_64-linux-gnu.so"
        backend.parent.mkdir(parents=True)
        backend.write_text("independently admitted standard library backend")
        return source, runtime, output, notices, backend

    def _profile_record(self, runtime, notices, path, *, target="linux-x64"):
        evidence = {"schemaVersion": 2, "target": target,
                    "runtimeProfile": "cpython-stdlib-only",
                    "runtime": self.builder._payload_inventory(runtime),
                    "notices": self.builder._payload_inventory(
                        notices, self.builder._notice_selection(notices, target)
                    )}
        raw = json.dumps(evidence, indent=2).encode() + b"\r\n"
        path.write_bytes(raw)
        return raw

    def test_retained_copy_namespace_must_match_on_both_sides_of_copy(self):
        import hashlib

        namespace = "scripts/private_object_namespace.py"
        bridge = "scripts/distribution/native_retained_output.py"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            source, _, output, notices, _ = self._bundle_inputs(root)
            runtime = root / "windows-runtime-fixture"
            runtime.mkdir()
            (runtime / "python.exe").write_bytes(b"not an executable")
            for relative in (bridge, namespace):
                (source / relative).write_bytes((ROOT / relative).read_bytes())
            exact_namespace = (ROOT / namespace).read_bytes()
            altered = exact_namespace + b"\n# different ordinary fixture bytes\n"

            evidence = root / "evidence.json"
            target = "windows-x64"
            evidence.write_text(json.dumps({
                "schemaVersion": 2, "target": target, "runtimeProfile": "cpython-stdlib-only",
                "runtime": self.builder._payload_inventory(runtime),
                "notices": self.builder._payload_inventory(
                    notices, self.builder._notice_selection(notices, target)),
            }), encoding="utf-8")
            image = root / "inert-image.bin"
            image_bytes = b"ordinary data; never load as a DLL"
            image.write_bytes(image_bytes)
            notice = root / "retained-notices.txt"
            notice.write_bytes(b"fixture notices\n")
            image_digest = hashlib.sha256(image_bytes).hexdigest()
            opts = {
                "target": target, "release": "development", "runtime_evidence": evidence,
                "retained_copy": image, "retained_copy_sha256": image_digest,
                "retained_copy_notices": notice,
                "retained_copy_notices_sha256": hashlib.sha256(notice.read_bytes()).hexdigest(),
            }

            def inert_image_check(path, expected):
                self.assertEqual((path.read_bytes(), expected), (image_bytes, image_digest))
                return path

            launcher = self.builder._launcher_module()
            with patch.object(self.builder, "_launcher_module", return_value=launcher), \
                    patch.object(launcher, "verify_retained_copy", side_effect=inert_image_check):
                (source / namespace).write_bytes(altered)
                with self.assertRaisesRegex(ValueError, "Unified bundle source owner differs: " + namespace):
                    self.builder.build(source, runtime, output, **opts)
                self.assertFalse(output.exists())

                (source / namespace).write_bytes(exact_namespace)
                self.builder.build(source, runtime, output, **opts)
                self.assertEqual((output / "app" / namespace).read_bytes(), exact_namespace)
                self.assertEqual(json.loads((output / "bundle.json").read_bytes())["schemaVersion"], 6)

                corrupt = root / "isolated-postcopy-fixture"
                projected = corrupt / "app" / namespace
                copy_leaf = self.builder._copy_leaf

                def ordinary_copy_with_drift(source_path, destination):
                    copied = copy_leaf(source_path, destination)
                    if Path(destination) == projected:
                        projected.write_bytes(altered)
                    return copied

                with patch.object(self.builder, "_copy_leaf", side_effect=ordinary_copy_with_drift):
                    with self.assertRaisesRegex(ValueError, "Unified bundle copied owner differs: app/" + namespace):
                        self.builder.build(source, runtime, corrupt, **opts)
                self.assertFalse((corrupt / "bundle.json").exists())

    @staticmethod
    def _supplier_environment(root):
        home = root / "fixture-home"
        config = home / ".config"
        (config / "git").mkdir(parents=True)
        env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
        env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(config),
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1",
                   GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
        return env

    @staticmethod
    def _supplier_commit(source, env, *, initialize=False):
        def git(*args):
            return subprocess.check_output(["git", "-c", "core.autocrlf=false", *args],
                                           cwd=source, env=env)
        if initialize:
            git("init", "-q", "--template=", "--object-format=sha1")
        git("add", "--", ".")
        git("-c", "user.name=Bundle Test", "-c", "user.email=bundle@example.invalid",
            "commit", "-qm", "Supplier fixture")
        return git("rev-parse", "HEAD").decode("ascii").strip()

    @staticmethod
    def _supplier_arguments(source, runtime, evidence, output, commit=None):
        args = ["--source", str(source), "--runtime", str(runtime),
                "--runtime-evidence", str(evidence), "--output", str(output),
                "--target", "linux-x64", "--release", "supplier-fixture"]
        return args if commit is None else [*args, "--source-commit", commit]

    def _supplier_sources(self, source):
        manifest = "shared/provider-prompt-projections.v1.json"
        records = json.loads((ROOT / manifest).read_bytes())["files"]
        for relative in (manifest, "shared/AGENTS.shared.md", *(row["source"] for row in records.values())):
            destination = source / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes((ROOT / relative).read_bytes())
        for name in self.builder.APP_INPUTS:
            directory = source / name
            if directory.is_dir() and not any(directory.iterdir()):
                (directory / "fixture.txt").write_bytes(b"tracked directory fixture\n")
        return source / manifest

    @staticmethod
    def _verify_candidate(path, seal_pin, candidate_id, root, env=None):
        return subprocess.run(
            [sys.executable, "-I", "-B", "-S", str(ROOT / "scripts/distribution/build.py"),
             "verify-payload", str(path / "bundle"), str(path / "payload-seal.json"),
             seal_pin, "--candidate-id", candidate_id],
            cwd=root, env=env, capture_output=True,
        )

    def test_prepare_cli_explains_required_source_commit(self):
        prepare = Mock(side_effect=AssertionError("unexpected preparation"))
        unexpected_build = Mock(side_effect=AssertionError("unexpected build route"))
        with patch.multiple(self.builder, prepare_candidate=prepare, build=unexpected_build,
                            _build_committed=unexpected_build):
            with patch.object(sys, "argv", ["build.py", "prepare-candidate", "--help"]):
                stdout = io.StringIO()
                with patch.object(sys, "stdout", stdout), self.assertRaises(SystemExit) as helped:
                    self.builder.main()
                self.assertEqual(helped.exception.code, 0)
                help_text = " ".join(stdout.getvalue().split())
                self.assertIn("requires --source-commit", help_text)
                self.assertIn("does not perform independent qualification", help_text)
            argv = ["build.py", "prepare-candidate", *self._supplier_arguments(
                "source", "runtime", "evidence", "out")]
            stderr = io.StringIO()
            with patch.object(sys, "argv", argv), redirect_stderr(stderr), self.assertRaises(SystemExit) as invalid:
                self.builder.main()
            self.assertEqual(invalid.exception.code, 2)
            self.assertIn("requires --source-commit", stderr.getvalue())
        prepare.assert_not_called()
        unexpected_build.assert_not_called()

    def test_prepare_cli_reports_early_input_error_without_claiming_state(self):
        argv = ["build.py", "prepare-candidate", *self._supplier_arguments(
            "source", "runtime", "evidence", "out", "a" * 40)]
        for error in (FileNotFoundError("missing fixture input"),
                      FileExistsError("Candidate already prepared")):
            with self.subTest(error=error):
                stdout, stderr = io.StringIO(), io.StringIO()
                prepare = Mock(side_effect=error)
                unexpected_build = Mock(side_effect=AssertionError("unexpected build route"))
                with (
                    patch.object(sys, "argv", argv), patch.object(sys, "stdout", stdout),
                    redirect_stderr(stderr),
                    patch.multiple(self.builder, prepare_candidate=prepare, build=unexpected_build,
                                   _build_committed=unexpected_build),
                    self.assertRaises(SystemExit) as stopped,
                ):
                    self.builder.main()
                prepare.assert_called_once()
                unexpected_build.assert_not_called()
                self.assertEqual(stopped.exception.code, 1)
                self.assertEqual(stdout.getvalue(), "")
                self.assertIn(str(error), stderr.getvalue())
                self.assertIn("did not perform independent qualification", stderr.getvalue())
                self.assertIn("The exit status alone does not establish the final candidate state", stderr.getvalue())

    def test_prepare_cli_reports_interrupted_result_output(self):
        argv = ["build.py", "prepare-candidate", *self._supplier_arguments(
            "source", "runtime", "evidence", "out", "a" * 40)]
        for method in ("write", "flush"):
            with self.subTest(method=method):
                stdout, stderr = Mock(spec=io.StringIO), io.StringIO()
                getattr(stdout, method).side_effect = KeyboardInterrupt
                prepare = Mock(return_value={"example": "prepared"})
                unexpected_build = Mock(side_effect=AssertionError("unexpected build route"))
                with (
                    patch.object(sys, "argv", argv), patch.object(sys, "stdout", stdout),
                    redirect_stderr(stderr),
                    patch.multiple(self.builder, prepare_candidate=prepare, build=unexpected_build,
                                   _build_committed=unexpected_build),
                    self.assertRaises(SystemExit) as stopped,
                ):
                    self.builder.main()
                prepare.assert_called_once()
                self.assertEqual(stopped.exception.code, 130)
                message = stderr.getvalue()
                self.assertIn("result output interrupted", message)
                self.assertIn("did not perform independent qualification", message)
                self.assertIn("does not establish the final candidate state", message)

    def test_candidate_missing_evidence_does_not_claim_or_create_failure_record(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            source, runtime, output, _, _ = self._bundle_inputs(root)
            env = self._supplier_environment(root)
            commit = self._supplier_commit(source, env, initialize=True)
            evidence = root / "missing-runtime-evidence.json"
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-S", str(ROOT / "scripts/distribution/build.py"),
                 "prepare-candidate", *self._supplier_arguments(source, runtime, evidence, output, commit)],
                cwd=root, env=env, capture_output=True,
            )
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, b"")
            self.assertIn(b"missing-runtime-evidence.json", result.stderr)
            self.assertFalse(output.exists())

    def test_candidate_diagnostic_store_failure_preserves_original_refusal_on_stderr(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            destination, evidence = root / "candidates", root / "evidence.json"
            evidence.write_bytes(b"fixture runtime evidence")
            reason = "E_TRANSPORT_PROJECTION_PARITY: source/sdk_execution/dispatch.py digest drift"
            argv = ["build.py", "prepare-candidate", *self._supplier_arguments(
                root, root, evidence, destination, "a" * 40)]
            stdout, stderr = io.StringIO(), io.StringIO()
            with (
                patch.object(sys, "argv", argv), patch.object(sys, "stdout", stdout), redirect_stderr(stderr),
                patch.object(self.builder, "_committed_output_parent", return_value=root),
                patch.object(self.builder, "_build_committed",
                             side_effect=self.builder.SourceTransportError(1, reason)),
                patch.object(self.builder.os, "rename", side_effect=PermissionError("diagnostic store denied")),
                self.assertRaises(SystemExit) as stopped,
            ):
                self.builder.main()
            self.assertEqual(stopped.exception.code, 1)
            self.assertEqual(stdout.getvalue(), "")
            text = stderr.getvalue()
            self.assertLess(text.index(reason), text.index("Could not record candidate failure: diagnostic store denied"))
            self.assertFalse(list(destination.glob("*/attempt-*/failed.json")))
            self.assertFalse(list(destination.glob("*/prepared")))
            self.assertEqual(len(list(destination.glob("*/attempt-*/started.json"))), 1)

    def test_candidate_seal_failure_preserves_attempt_and_never_exposes_partial_bundle(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            output = root / "candidates"
            evidence = root / "evidence.json"
            evidence.write_bytes(b"fixture runtime evidence")
            options = dict(runtime_evidence=evidence, target="linux-x64", release="fixture")
            commit = "a" * 40

            def assembly(_repo, _commit, _runtime, bundle, opts, *, begin_assembly):
                begin_assembly()
                bundle.mkdir()
                (bundle / "bundle.json").write_bytes(opts["runtime_evidence"].read_bytes())

            def prepare():
                return self.builder.prepare_candidate(root, commit, root, output, options)

            with patch.object(self.builder, "_committed_output_parent", return_value=root), \
                    patch.object(self.builder, "_build_committed", side_effect=assembly):
                with patch.object(self.builder, "payload_seal", side_effect=OSError("fixture seal failure")):
                    with self.assertRaisesRegex(OSError, "fixture seal failure"):
                        prepare()
                self.assertFalse(list(output.glob("*/prepared")))
                prepared = prepare()
                evidence.write_bytes(b"different fixture evidence")
                changed = prepare()

            path = Path(prepared["path"])
            self.assertNotEqual(prepared["candidateId"], changed["candidateId"])
            failed, = path.parent.glob("attempt-*/failed.json")
            failure = json.loads(failed.read_bytes())
            self.assertEqual((failure["stage"], failure["reason"]), ("seal", "fixture seal failure"))
            self.assertEqual((path / "bundle/bundle.json").read_bytes(), b"fixture runtime evidence")
            old = self._verify_candidate(path, prepared["sealSha256"], changed["candidateId"], root)
            self.assertEqual(old.returncode, 1)
            self.assertIn(b"does not match the expected candidate identity", old.stderr)
            exact = self._verify_candidate(path, prepared["sealSha256"], prepared["candidateId"], root)
            self.assertEqual(exact.returncode, 0, exact.stdout + exact.stderr)

            evidence.write_bytes(b"fresh fixture inputs for the drift check")
            tools = self.builder._local_builder_identity()
            with patch.object(self.builder, "_committed_output_parent", return_value=root), \
                    patch.object(self.builder, "_build_committed", side_effect=assembly), \
                    patch.object(self.builder, "_local_builder_identity",
                                 side_effect=[tools, dict(tools, git="changed during preparation")]):
                with self.assertRaisesRegex(ValueError, "Builder identity changed during candidate preparation"):
                    prepare()
            self.assertEqual(len(list(output.glob("*/prepared"))), 2)

    def test_candidate_reconciles_interruption_on_both_sides_of_preparation_commit(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            output, evidence = root / "candidates", root / "evidence.json"
            evidence.write_bytes(b"fixture runtime evidence")
            options = dict(runtime_evidence=evidence, target="linux-x64", release="fixture")
            rename = Path.rename

            def assembly(_repo, _commit, _runtime, bundle, _options, *, begin_assembly):
                begin_assembly()
                bundle.mkdir()
                (bundle / "bundle.json").write_text("{}", encoding="utf-8")

            def prepare():
                return self.builder.prepare_candidate(root, "a" * 40, root, output, options)

            def rename_then_interrupt(path, target):
                rename(path, target)
                raise KeyboardInterrupt

            with patch.object(self.builder, "_committed_output_parent", return_value=root), \
                    patch.object(self.builder, "_build_committed", side_effect=assembly) as built:
                with patch.object(Path, "rename", side_effect=KeyboardInterrupt):
                    with self.assertRaises(KeyboardInterrupt):
                        prepare()
                identity, = [path.name for path in output.iterdir()]
                self.assertEqual(self.builder.candidate_status(output, identity)["status"], "not-prepared")
                with patch.object(Path, "rename", rename_then_interrupt):
                    result = prepare()
                self.assertEqual(built.call_count, 2)

            self.assertEqual(self.builder.candidate_status(output, identity), result)
            failed, = list((output / identity).glob("attempt-*/failed.json"))
            self.assertEqual(json.loads(failed.read_bytes())["stage"], "commit-preparation")
            self.assertNotEqual(failed.parent.name, result["attempt"])

    def test_candidate_unknown_readback_never_records_failure_or_rebuilds_committed_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            output, evidence = root / "candidates", root / "evidence.json"
            evidence.write_bytes(b"fixture runtime evidence")
            options = dict(runtime_evidence=evidence, target="linux-x64", release="fixture")

            def assembly(_repo, _commit, _runtime, bundle, _options, *, begin_assembly):
                begin_assembly()
                bundle.mkdir()
                (bundle / "bundle.json").write_text("{}", encoding="utf-8")

            def prepare():
                return self.builder.prepare_candidate(root, "b" * 40, root, output, options)

            with patch.object(self.builder, "_committed_output_parent", return_value=root), \
                    patch.object(self.builder, "_build_committed", side_effect=assembly) as built:
                with patch.object(self.builder, "verify_payload_seal_file", side_effect=OSError("readback unavailable")):
                    with self.assertRaisesRegex(self.builder.CandidateStateUnconfirmed, "readback unavailable"):
                        prepare()
                    with self.assertRaises(self.builder.CandidateStateUnconfirmed):
                        prepare()
                status, = output.iterdir()
                self.assertEqual(self.builder.candidate_status(output, status.name)["status"], "prepared")
                self.assertFalse(list(status.glob("attempt-*/failed.json")))
                self.assertEqual(built.call_count, 1)
                stored = status / "prepared" / "preparation.json"
                stored.write_bytes(b"{truncated")
                inspection = subprocess.run(
                    [sys.executable, "-I", "-B", "-S", str(ROOT / "scripts/distribution/build.py"),
                     "inspect-candidate", str(output), status.name],
                    cwd=root, capture_output=True,
                )
                self.assertEqual(inspection.returncode, 3)
                self.assertEqual(inspection.stdout, b"")
                self.assertIn(b"candidate state unconfirmed", inspection.stderr)
                self.assertEqual(stored.read_bytes(), b"{truncated")

    def test_candidate_refuses_stale_projection_and_recovers_without_reusing_predecessor(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            source, runtime, output, notices, _ = self._bundle_inputs(root)
            evidence = root / "evidence.json"
            self._profile_record(runtime, notices, evidence)
            manifest = self._supplier_sources(source)
            env = self._supplier_environment(root)
            original = self._supplier_commit(source, env, initialize=True)
            options = dict(runtime_evidence=evidence, target="linux-x64", release="candidate-fixture")

            def prepare(commit):
                return self.builder.prepare_candidate(source, commit, runtime, output, options)

            old = prepare(original)
            old_path = Path(old["path"])
            old_seal = (old_path / "payload-seal.json").read_bytes()
            old_record = (old_path / "preparation.json").read_bytes()
            original_evidence = evidence.read_bytes()

            table = json.loads(manifest.read_bytes())
            record = table["files"]["sdk_execution/dispatch.py"]
            dispatch = source / record["source"]
            changed = dispatch.read_bytes() + b"\n# an intentional diagnostic change\n"
            dispatch.write_bytes(changed)
            stale = self._supplier_commit(source, env)
            reason = "E_TRANSPORT_PROJECTION_PARITY: source/sdk_execution/dispatch.py digest drift"
            with self.assertRaisesRegex(ValueError, reason):
                prepare(stale)
            failures = list(output.glob("*/attempt-*/failed.json"))
            self.assertEqual(len(failures), 1)
            record_of_failure = json.loads(failures[0].read_bytes())
            self.assertEqual((record_of_failure["stage"], record_of_failure["reason"]), ("source-preparation", reason))
            self.assertEqual(len(list(output.glob("*/prepared"))), 1)

            record["sha256"] = hashlib.sha256(changed).hexdigest()
            manifest.write_text(json.dumps(table), encoding="utf-8")
            current = self._supplier_commit(source, env)
            copy = self.builder._copy_leaf

            def interrupt_copy(src, dst):
                if Path(dst).name == "dispatch.py":
                    raise KeyboardInterrupt
                return copy(src, dst)

            with patch.object(self.builder, "_copy_leaf", side_effect=interrupt_copy):
                with self.assertRaises(KeyboardInterrupt):
                    prepare(current)
            self.assertEqual(len(list(output.glob("*/prepared"))), 1)
            new = prepare(current)
            self.assertEqual(new["status"], "prepared")
            self.assertNotEqual(old["candidateId"], new["candidateId"])
            new_path = Path(new["path"])
            attempt_failures = list(new_path.parent.glob("attempt-*/failed.json"))
            self.assertEqual(len(attempt_failures), 1)
            self.assertEqual(json.loads(attempt_failures[0].read_bytes())["reason"], "Interrupted by operator")
            self.assertEqual((new_path / "bundle/app" / record["source"]).read_bytes(), changed)
            self.assertEqual((old_path / "payload-seal.json").read_bytes(), old_seal)
            self.assertEqual((old_path / "preparation.json").read_bytes(), old_record)
            self.assertEqual(evidence.read_bytes(), original_evidence)
            with self.assertRaises(FileExistsError):
                prepare(current)

            wrong = self._verify_candidate(old_path, old["sealSha256"], new["candidateId"], root, env)
            self.assertEqual(wrong.returncode, 1)
            self.assertIn(b"does not match the expected candidate identity", wrong.stderr)
            valid = self._verify_candidate(new_path, new["sealSha256"], new["candidateId"], root, env)
            self.assertEqual(valid.returncode, 0, valid.stdout + valid.stderr)

            tools = root / "different-builder" / "scripts"
            (tools / "distribution").mkdir(parents=True)
            validator_name = "validate-provider-prompt-projections.py"
            (tools / validator_name).write_bytes((ROOT / "scripts" / validator_name).read_bytes())
            cli = tools / "distribution/build.py"
            launcher = tools / "distribution/launch.py"
            launcher.write_bytes((ROOT / "scripts/distribution/launch.py").read_bytes())
            stock_builder = (ROOT / "scripts/distribution/build.py").read_bytes()
            marker = b"# different builder fixture\n"
            changed_builder = stock_builder.replace(b"#!/bin/sh\n", b"#!/bin/sh\n" + marker, 1)
            cli.write_bytes(changed_builder)
            arguments = self._supplier_arguments(source, runtime, evidence, output, current)
            arguments[arguments.index("--release") + 1] = options["release"]
            receipt = (new_path / "preparation.json").read_bytes()
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-S", str(cli), "prepare-candidate", *arguments],
                cwd=root, env=env, capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            rebuilt = json.loads(result.stdout)
            rebuilt_path = Path(rebuilt["path"])
            self.assertNotEqual(new["candidateId"], rebuilt["candidateId"])
            self.assertEqual(new["inputs"]["sourceCommit"], rebuilt["inputs"]["sourceCommit"])
            self.assertEqual(rebuilt["inputs"]["builder"]["filesSha256"]["scripts/distribution/build.py"],
                             hashlib.sha256(changed_builder).hexdigest())
            self.assertIn(marker, (rebuilt_path / "bundle/orche").read_bytes().replace(b"\r\n", b"\n"))
            self.assertEqual((new_path / "preparation.json").read_bytes(), receipt)
            rejected = self._verify_candidate(new_path, new["sealSha256"], rebuilt["candidateId"], root, env)
            self.assertEqual(rejected.returncode, 1)
            self.assertIn(b"does not match the expected candidate identity", rejected.stderr)

    def test_committed_supplier_preserves_archive_and_directory_contracts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            source, runtime, output, notices, _ = self._bundle_inputs(root)
            env = self._supplier_environment(root)
            evidence = root / "evidence.json"
            self._profile_record(runtime, notices, evidence)

            manifest = self._supplier_sources(source)
            records = json.loads(manifest.read_bytes())["files"]

            readme = source / "README.md"
            readme.write_bytes(b"committed supplier fixture\n")
            (source / "docs" / "committed-ignored.txt").write_bytes(b"committed attribute fixture\n")
            (source / "docs" / "user-ignored.txt").write_bytes(b"ordinary retained document\n")
            (source / ".gitattributes").write_bytes(b"docs/committed-ignored.txt export-ignore\n")
            commit = self._supplier_commit(source, env, initialize=True)
            (Path(env["XDG_CONFIG_HOME"]) / "git" / "attributes").write_bytes(
                b"docs/user-ignored.txt export-ignore\n")
            readme.write_bytes(b"dirty supplier fixture\n")
            member = source / records["provider_prompt.py"]["source"]
            member_bytes = member.read_bytes()
            stale_bytes = member_bytes + b"\n# ordinary supplier fixture change\n"
            member.write_bytes(stale_bytes)

            def run(destination, revision=None):
                return subprocess.run(
                    [sys.executable, "-I", "-B", "-S", str(ROOT / "scripts/distribution/build.py"),
                     *self._supplier_arguments(source, runtime, evidence, destination, revision)],
                    cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                )

            result = run(output, commit)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            packaged = output / "app"
            self.assertEqual((packaged / readme.name).read_bytes(), b"committed supplier fixture\n")
            self.assertEqual((packaged / "docs" / "user-ignored.txt").read_bytes(), b"ordinary retained document\n")
            self.assertFalse((packaged / "docs" / "committed-ignored.txt").exists())

            stale_commit = self._supplier_commit(source, env)
            member.write_bytes(member_bytes)
            refused = root / "no-stale-bundle"
            stale = run(refused, stale_commit)
            self.assertNotEqual(stale.returncode, 0)
            self.assertIn(b"E_TRANSPORT_PROJECTION_PARITY", stale.stderr)
            self.assertFalse(refused.exists())

            member.write_bytes(stale_bytes)
            directory = root / "directory-bundle"
            direct = run(directory)
            self.assertEqual(direct.returncode, 0, direct.stdout + direct.stderr)
            self.assertEqual((directory / "app" / readme.name).read_bytes(), b"dirty supplier fixture\n")
            self.assertEqual((directory / "app" / member.relative_to(source)).read_bytes(), stale_bytes)

    def test_committed_supplier_refuses_occupied_or_contained_output_before_staging(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            source, runtime, _, notices, _ = self._bundle_inputs(root)
            evidence = root / "evidence.json"
            self._profile_record(runtime, notices, evidence)
            env = self._supplier_environment(root)
            commit = self._supplier_commit(source, env, initialize=True)
            subdir = source / "nested-source"
            subdir.mkdir()
            occupied = root / "occupied"
            occupied.mkdir()
            cases = [
                (occupied, FileExistsError),
                (source / "sibling" / "bundle", ValueError),
                (runtime / "nested" / "bundle", ValueError),
            ]
            if os.name == "posix":
                dangling = root / "dangling-output"
                dangling.symlink_to(root / "not-created", target_is_directory=True)
                cases.append((dangling, FileExistsError))
            for output, refusal in cases:
                argv = ["build.py", *self._supplier_arguments(subdir, runtime, evidence, output, commit)]
                with self.subTest(output=output), patch.dict(os.environ, env, clear=True), \
                        patch.object(sys, "argv", argv), \
                        patch.object(self.builder.tempfile, "TemporaryDirectory") as stage:
                    stage.side_effect = AssertionError("Output must be refused before source staging")
                    with self.assertRaises(refusal) as observed:
                        self.builder.main()
                    if refusal is ValueError:
                        self.assertIn("outside the source repository and runtime", str(observed.exception))
                    stage.assert_not_called()

    def test_prepared_candidate_retains_exact_independent_seal(self):
        for target, interpreter, public_entry in (
                ("linux-x64", "bin/python3", "orche"), ("windows-x64", "python.exe", "orche.ps1")):
            with self.subTest(target=target):
                self._check_prepared_candidate_seal(target, interpreter, public_entry)

    def _check_prepared_candidate_seal(self, target, interpreter, public_entry):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            source, runtime, output, notices, _ = self._bundle_inputs(root)
            if target == "windows-x64":
                runtime = root / "windows-runtime"
                runtime.mkdir()
                (runtime / "python.exe").write_bytes(b"inert fixture, never executed")
            evidence = root / "evidence.json"
            self._profile_record(runtime, notices, evidence, target=target)
            self._supplier_sources(source)
            env = self._supplier_environment(root)
            commit = self._supplier_commit(source, env, initialize=True)
            prepared = self.builder.prepare_candidate(
                source, commit, runtime, output,
                dict(runtime_evidence=evidence, target=target, release="candidate-fixture"),
            )
            path = Path(prepared["path"])
            origin = path / "bundle"
            inputs = (origin / "candidate-inputs.json").read_bytes()
            self.assertEqual(hashlib.sha256(inputs).hexdigest(), prepared["candidateId"])

            def verify(tree):
                seal = self.builder.verify_payload_seal_file(
                    tree, path / "payload-seal.json", prepared["sealSha256"])
                self.builder._require_sealed_candidate(seal, prepared["candidateId"])
                self.assertEqual((tree / "candidate-inputs.json").read_bytes(), inputs)

            verify(origin)
            retained = root / "retained"
            with patch.object(self.launcher, "current_target", return_value=target):
                self.assertEqual(self.launcher.retain_bundle(origin, retained),
                                 (retained / "python" / interpreter, retained / "launch.py"))
            verify(retained)

            # The ordinary public entry is regenerated on retention. A good copy
            # on one side is not evidence for the other, even with the same ID.
            received_entry = origin / public_entry
            original = received_entry.read_bytes()
            received_entry.write_bytes(b"\0" * len(original))
            with self.assertRaisesRegex(ValueError, "differs from the independently pinned seal"):
                verify(origin)
            verify(retained)
            received_entry.write_bytes(original)
            (retained / public_entry).unlink()
            with self.assertRaisesRegex(ValueError, "differs from the independently pinned seal"):
                verify(retained)
            verify(origin)

    def test_bundle_retains_exact_standard_library_and_only_qualified_notices(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, runtime, output, notices, backend = self._bundle_inputs(root)
            evidence = root / "evidence.json"
            raw = self._profile_record(runtime, notices, evidence)
            self.builder.build(source, runtime, output, target="linux-x64",
                               release="development", runtime_evidence=evidence)
            self.assertTrue((output / "python" / backend.relative_to(runtime)).is_file())
            packaged = output / "app/scripts/distribution"
            self.assertFalse((packaged / "locks").exists())
            self.assertFalse((packaged / "runtime-evidence.md").exists())
            self.assertFalse((packaged / "historical-assembly.md").exists())
            self.assertFalse((packaged / "notices/python-build-standalone/windows-x64-cp315").exists())
            self.assertFalse((packaged / "notices/historical-dependency").exists())
            self.assertTrue((packaged / "notices/python-build-standalone/linux-x64-cp315/LICENSE.txt").is_file())
            self.assertEqual((output / "runtime-evidence.json").read_bytes(), raw)
            with patch.object(self.launcher, "current_target", return_value="linux-x64"):
                self.assertEqual(self.launcher.resolve_launch(output, output / "python/bin/python3"),
                                 (output / "python/bin/python3", output / "app/install.py"))
                retained = root / "retained"
                self.assertEqual(self.launcher.retain_bundle(output, retained),
                                 (retained / "python/bin/python3", retained / "launch.py"))
                self.assertEqual((retained / "runtime-evidence.json").read_bytes(), raw)
                self.assertFalse((retained / "candidate-inputs.json").exists())
                self.assertEqual(self.builder.payload_seal(retained), self.builder.payload_seal(output))

    def test_third_party_runtime_is_refused_before_output_even_with_matching_record(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, runtime, output, notices, _ = self._bundle_inputs(root)
            packages = runtime / "lib/python3.15/site-packages"
            packages.mkdir()
            (packages / "fixture.py").write_text("ordinary third-party fixture")
            evidence = root / "evidence.json"
            self._profile_record(runtime, notices, evidence)
            with self.assertRaisesRegex(ValueError, "third-party"):
                self.builder.build(source, runtime, output, target="linux-x64",
                                   release="development", runtime_evidence=evidence)
            self.assertFalse(output.exists())

    def test_package_metadata_and_linked_package_location_are_refused(self):
        for mode in ("path extension", "package metadata", "linked package location"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                source, runtime, output, notices, _ = self._bundle_inputs(root)
                if mode == "path extension":
                    (runtime / "extension.pth").write_text("local-python")
                elif mode == "package metadata":
                    (runtime / "fixture-1.0.dist-info").mkdir()
                else:
                    (runtime / "alias-target").mkdir()
                    try:
                        (runtime / "site-packages").symlink_to("alias-target", target_is_directory=True)
                    except (NotImplementedError, OSError):
                        continue  # Other profile cases still run without symlink privilege.
                evidence = root / "evidence.json"
                self._profile_record(runtime, notices, evidence)
                # Windows rejects symlinks as reparse points before the runtime
                # profile check. POSIX reaches the linked-package-location check.
                expected = ("Reparse points are not bundle inputs"
                            if mode == "linked package location" and sys.platform == "win32"
                            else "third-party")
                with self.assertRaisesRegex(ValueError, expected):
                    self.builder.build(source, runtime, output, target="linux-x64",
                                       release="development", runtime_evidence=evidence)
                self.assertFalse(output.exists())

    def test_old_record_and_inventory_drift_are_refused_before_output(self):
        for mode, expected in (
            ("old schema", "standard-library"),
            ("runtime drift", "Runtime payload"),
            ("notice drift", "Runtime notices"),
        ):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                source, runtime, output, notices, backend = self._bundle_inputs(root)
                evidence = root / "evidence.json"
                self._profile_record(runtime, notices, evidence)
                if mode == "old schema":
                    previous = json.loads(evidence.read_bytes())
                    previous["schemaVersion"] = 1
                    del previous["runtimeProfile"]
                    evidence.write_text(json.dumps(previous))
                elif mode == "runtime drift":
                    backend.write_text("different bytes")
                else:
                    (notices / "python-build-standalone/linux-x64-cp315/LICENSE.txt").write_text("different notice")
                with self.assertRaisesRegex(ValueError, expected):
                    self.builder.build(source, runtime, output, target="linux-x64",
                                       release="development", runtime_evidence=evidence)
                self.assertFalse(output.exists())

    def test_new_launcher_does_not_accept_old_unprofiled_bundle(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "bundle.json").write_text(json.dumps({
                "schemaVersion": 2, "product": "Orche", "release": "old",
                "target": "linux-x64", "python": "python/bin/python3", "entry": "app/install.py",
                "runtimeEvidence": "runtime-evidence.json", "runtimeEvidenceSha256": "unused",
            }))
            with patch.object(self.launcher, "current_target", return_value="linux-x64"):
                with self.assertRaisesRegex(ValueError, "bundle manifest"):
                    self.launcher._manifest(root)

    def test_list_clients_needs_no_apply_retention(self):
        with patch.object(self.launcher, "resolve_launch",
                          return_value=(Path("python"), Path("install.py"))), patch.object(
                self.launcher, "_exec_child", return_value=0) as child, redirect_stderr(io.StringIO()):
            self.assertEqual(self.launcher.main(["--list-clients"]), 0)
            child.assert_called_once()

    def test_explicit_permanent_runtime_still_dispatches_existing_installer(self):
        with patch.object(self.launcher, "resolve_launch",
                          return_value=(Path("python"), Path("install.py"))), patch.object(
                self.launcher, "_exec_child", return_value=0) as child:
            self.assertEqual(self.launcher.main(["--permanent-runtime", "--dry-run"]), 0)
            self.assertEqual(child.call_args.args[1], ["python", "-I", "-B", "install.py", "--dry-run"])

class RootInstallerDispatchTests(unittest.TestCase):
    def test_production_dispatch_inherits_caller_directory_and_preserves_arguments(self):
        tree = ast.parse((ROOT / "install.py").read_bytes())
        dispatch = next(node for node in tree.body
                        if isinstance(node, ast.FunctionDef) and node.name == "_run_production")
        code = compile(ast.fix_missing_locations(ast.Module(
            body=ast.parse("from __future__ import annotations").body + [dispatch],
            type_ignores=[])), str(ROOT / "install.py"), "exec")
        for no_bytecode in (False, True):
            for provider in ("codex", "claude", "antigravity"):
                for arguments in ([], ["--target", "relative project"], ["--global"],
                              ["--no-hypothesis-hook", "--dry-run"]):
                    with self.subTest(provider=provider, arguments=arguments, no_bytecode=no_bytecode):
                        runner = Mock(return_value=SimpleNamespace(returncode=23))
                        scope = {"ROOT": ROOT, "sys": SimpleNamespace(
                                     executable=sys.executable, dont_write_bytecode=no_bytecode),
                                 "subprocess": SimpleNamespace(run=runner)}
                        exec(code, scope)
                        forwarded = list(arguments)
                        self.assertEqual(scope["_run_production"](provider, forwarded), 23)
                        runner.assert_called_once_with([
                            sys.executable, *(["-B"] if no_bytecode else []),
                            str(ROOT / "scripts" / "install-client.py"), "--client", provider, *arguments])
                        self.assertEqual(forwarded, arguments)

if __name__ == "__main__":
    unittest.main()

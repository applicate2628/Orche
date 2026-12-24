"""The optional route declines unsupported workspace spelling before effects."""

import importlib.util
import socket
import sys
import types
import unittest
from pathlib import Path
from unittest import mock


SOURCE = (
    Path(__file__).resolve().parents[1]
    / "scripts/universal-hooks/scripts/receiver_transport.py"
)


def _profile_path(name):
    return str(Path(SOURCE.anchor, "Users", name, "AppData", "Local"))


def _load_transport():
    # Isolate unrelated Windows-only imports; no native transport is exercised.
    imports = {
        "bounded_pipe": ("Broker",),
        "windows_identity": ("PinnedFile", "ProcessWitness", "SameHelperLifecycle", "pipe_process", "canonical"),
        "transfer_binding": ("ScopeBinding", "TransferBinding"),
        "receiver_scope": ("Invocation", "ReceiverScope"),
        "qualifier": ("qualify", "valid_receiver_endpoint"),
    }
    stubs = {
        name: types.SimpleNamespace(**{member: mock.Mock() for member in members})
        for name, members in imports.items()
    }
    spec = importlib.util.spec_from_file_location("receiver_workspace_fixture", SOURCE)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


class ReceiverWorkspaceEligibilityTest(unittest.TestCase):
    def test_unsupported_spelling_declines_before_any_optional_attempt(self):
        transport = _load_transport()
        for profile in (_profile_path("Example Name"), _profile_path("Exämple")):
            with (
                self.subTest(profile=profile),
                mock.patch.dict(transport.os.environ, {"LOCALAPPDATA": profile}),
                mock.patch.object(transport, "qualify", side_effect=AssertionError("optional route started")) as qualify,
                mock.patch.object(transport.pathlib.Path, "mkdir") as mkdir,
                mock.patch.object(transport.tempfile, "mkdtemp") as scratch,
                mock.patch.object(transport, "Broker") as broker,
                mock.patch.object(transport.subprocess, "Popen") as launch,
            ):
                self.assertIsNone(transport.run_target(None, ".", "origin", "tip", "destination"))
                for action in (qualify, mkdir, scratch, broker, launch):
                    action.assert_not_called()

    def test_existing_spelling_still_invokes_qualification(self):
        transport = _load_transport()
        with (
            mock.patch.dict(transport.os.environ, {"LOCALAPPDATA": _profile_path("Example")}),
            mock.patch.object(transport, "qualify", return_value=types.SimpleNamespace(eligible=False)) as qualify,
            mock.patch.object(transport.pathlib.Path, "mkdir") as mkdir,
        ):
            self.assertIsNone(transport.run_target(None, ".", "origin", "tip", "destination"))
            qualify.assert_called_once()
            mkdir.assert_not_called()


    @unittest.skipUnless(sys.platform == "win32", "Windows previously selected the optional receiver")
    def test_owned_publication_always_uses_native_admission(self):
        from test_git_push_gate_hook import CANONICAL_HOOK, _load_gate_module

        transport = _load_transport()
        gate = _load_gate_module(CANONICAL_HOOK, "receiver_workspace_fallback_test")
        args = (str(Path(SOURCE.anchor, "synthetic")), "origin", "a" * 40, "refs/heads/topic")
        for admitted, target in (
            (False, ()),
            (True, ()),
            (True, ("--expect-target", "win32", "fixture-host")),
        ):
            with (
                self.subTest(admitted=admitted, expected_target=bool(target)),
                mock.patch.object(socket, "gethostname", return_value="Fixture-HOST") as hostname,
                mock.patch.dict(sys.modules, {"receiver_transport": transport}),
                mock.patch.object(transport, "run_target", return_value=0) as optional,
                mock.patch.object(gate, "_normalize_repository_workdir", return_value=args[0]),
                mock.patch.object(gate, "_prove_repository_root", return_value=args[0]),
                mock.patch.object(gate, "_resolve_executable", return_value="git.exe"),
                mock.patch.object(gate, "_regular_identity", return_value=("synthetic",)),
                mock.patch.object(gate, "_native_configuration_query"),
                mock.patch.object(gate, "parse_native_argument_vector", return_value=object()),
                mock.patch.object(gate, "_qualify_native_parsed_push", return_value=admitted) as admission,
                mock.patch.object(gate, "_run_target_local_git", return_value=0) as launch,
            ):
                self.assertEqual(gate._target_local_push_main([*target, *args]), 0 if admitted else 2)
                if target:
                    hostname.assert_called_once_with()
                else:
                    hostname.assert_not_called()
                optional.assert_not_called()
                admission.assert_called_once()
                if admitted:
                    launch.assert_called_once()
                    self.assertIn("--verify", launch.call_args.args[0])
                    self.assertNotIn("--expect-target", launch.call_args.args[0])
                    self.assertEqual(launch.call_args.args[1:], (args[0], ("synthetic",)))
                else:
                    launch.assert_not_called()


    @unittest.skipUnless(sys.platform == "win32", "Windows uses the creation-time Job owner")
    def test_executable_identity_is_rechecked_at_windows_creation(self):
        from test_git_push_gate_hook import CANONICAL_HOOK, _load_gate_module

        gate = _load_gate_module(CANONICAL_HOOK, "receiver_windows_creation_test")
        executable = str(Path(SOURCE.anchor, "tools", "git.exe"))
        root = str(Path(SOURCE.anchor, "synthetic"))
        events = []
        sentinel = "_orche_test_target_local_creation"
        owner = (
            "from _orche_test_target_local_creation import events\n"
            "class WindowsJobError(RuntimeError): pass\n"
            "class WindowsJobLaunchCustodyV1: owner = None\n"
            "class WindowsJobOwnerV1:\n"
            "    @classmethod\n"
            "    def launch(cls, **options):\n"
            '        events.append("job-prepared")\n'
            '        return options["create_gate"](lambda: events.append("created"))\n'
            "def windows_job_module_contract_v1():\n"
            '    return "orchestrarium.windows-job.module.v1", WindowsJobOwnerV1, WindowsJobError\n'
        ).encode("ascii")
        closure = types.SimpleNamespace(nodes=(types.SimpleNamespace(role="windows_job", source=owner),))

        def current_identity(path, *, single_link):
            self.assertEqual(path, Path(executable))
            self.assertFalse(single_link)
            events.append("verify")
            return (2,)

        with (
            mock.patch.dict(sys.modules, {sentinel: types.SimpleNamespace(events=events)}),
            mock.patch.object(gate, "_capture_source_closure", return_value=((), closure)),
            mock.patch.object(gate, "_resolve_executable", return_value=executable),
            mock.patch.object(gate, "_regular_identity", side_effect=current_identity),
        ):
            with self.assertRaises(gate.PrRouteDenied) as error:
                gate._run_target_local_git((executable, "push"), root, (1,))
        self.assertEqual(error.exception.failure_id, "PGG-EXECUTABLE-MISMATCH")
        self.assertEqual(events, ["job-prepared", "verify"])


    @unittest.skipUnless(sys.platform == "win32", "Windows target-local custody")
    def test_windows_launch_custody_survives_missing_return_value(self):
        from test_git_push_gate_hook import CANONICAL_HOOK, _load_gate_module

        gate = _load_gate_module(CANONICAL_HOOK, "receiver_windows_custody_test")
        sentinel = "_orche_test_target_local_custody"
        executable = str(Path(SOURCE.anchor, "tools", "git.exe"))
        root = str(Path(SOURCE.anchor, "synthetic"))
        owner_source = (
            f"from {sentinel} import abort, owner\n"
            "class WindowsJobError(RuntimeError): pass\n"
            "class WindowsJobLaunchCustodyV1: owner = None\n"
            "class WindowsJobOwnerV1:\n"
            "    @classmethod\n"
            "    def launch(cls, **options):\n"
            "        custody = options.get('custody')\n"
            "        if custody is not None: custody.owner = owner\n"
            "        raise abort\n"
            "def windows_job_module_contract_v1():\n"
            '    return "orchestrarium.windows-job.module.v1", WindowsJobOwnerV1, WindowsJobError\n'
        ).encode("ascii")
        closure = types.SimpleNamespace(nodes=(types.SimpleNamespace(role="windows_job", source=owner_source),))
        for complete in (True, False):
            abort = KeyboardInterrupt()
            first_cause = OSError("original cause")
            abort.__cause__ = first_cause
            owner = mock.Mock()
            owner.close.return_value = types.SimpleNamespace(complete=complete)
            pending = []
            with (
                self.subTest(complete=complete),
                mock.patch.dict(sys.modules, {sentinel: types.SimpleNamespace(abort=abort, owner=owner)}),
                mock.patch.object(gate, "_capture_source_closure", return_value=((), closure)),
                mock.patch.object(gate, "_WINDOWS_PENDING_TARGET_LOCAL_OWNERS", pending),
                self.assertRaises(KeyboardInterrupt) as raised,
            ):
                gate._run_target_local_git((executable, "push"), root, (1,))
            self.assertIs(raised.exception, abort)
            owner.close.assert_called_once_with()
            self.assertIs(raised.exception.__cause__, first_cause)
            owner.finish.assert_not_called()
            self.assertEqual(pending, [] if complete else [owner])


if __name__ == "__main__":
    unittest.main()

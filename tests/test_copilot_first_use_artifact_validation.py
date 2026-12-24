"""No-effect qualification of the exact archives handed off by installer custody."""
from contextlib import ExitStack
from dataclasses import replace
import hashlib
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from installation import sdk_setup


class CopilotSetupArtifactValidationTests(TestCase):
    def setUp(self):
        self.resources = ExitStack()
        self.addCleanup(self.resources.close)
        self.root = Path(self.resources.enter_context(TemporaryDirectory(dir=ROOT)))
        self.payloads = {
            "microsoft_copilot_sdk-2.0.1-py3-none-any.whl": b"synthetic SDK wheel",
            "github-copilot-1.0.114-win32-x64.tgz": b"synthetic runtime archive",
            "example_deps-1.0-py3-none-any.whl": b"synthetic dependency wheel",
        }
        self.pins = tuple(sdk_setup.CopilotSetupAssetPin(name, len(data), hashlib.sha256(data).hexdigest())
                          for name, data in self.payloads.items())
        self.resources.enter_context(patch.object(sdk_setup, "_COPILOT_REQUIRED_SETUP_PINS", self.pins[:2]))

    def stage(self, overrides=None):
        paths = self.payloads | (overrides or {})
        files = {}
        for name, data in paths.items():
            if data is not None:
                path = self.root / name
                path.write_bytes(data)
                files[name] = self.resources.enter_context(path.open("rb")).fileno()
        return files

    def test_matching_exact_archive_set_validates_without_installing(self):
        files = self.stage()
        os.lseek(files[self.pins[1].name], 2, os.SEEK_SET)
        with patch("subprocess.Popen", side_effect=AssertionError("archive checking never executes")):
            self.assertIsNone(sdk_setup.validate_copilot_setup_assets(self.pins, files))
        self.assertEqual({name: os.lseek(fd, 0, os.SEEK_CUR) for name, fd in files.items()},
                         {self.pins[0].name: 0, self.pins[1].name: 2, self.pins[2].name: 0})
        self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir()}, self.payloads)

    def test_missing_or_extra_members_and_shape_fail_without_reading(self):
        files = self.stage()
        stale = replace(self.pins[0], sha256="0" * 64)
        alias = replace(self.pins[2], name=self.pins[2].name.upper())
        traversal = replace(self.pins[2], name="../" + self.pins[2].name)
        duplicate = replace(self.pins[2], name=self.pins[2].name.replace("1.0", "1.1"))
        for pins, staged in (
            (self.pins, {k: v for k, v in files.items() if k != self.pins[1].name}),
            (self.pins[:2], files),
            ((stale, *self.pins[1:]), files),
            ((*self.pins, alias), files),
            ((*self.pins, duplicate), files),
            ((*self.pins[:2], traversal), files),
        ):
            with self.subTest(pins=pins), patch("os.fstat", side_effect=AssertionError("invalid set read")):
                with self.assertRaises(sdk_setup.CopilotSetupAssetError):
                    sdk_setup.validate_copilot_setup_assets(pins, staged)

    def test_wrong_length_or_digest_refused_without_processing_files(self):
        name = self.pins[2].name
        for data in (b"wrong size", b"x" * len(self.payloads[name])):
            with self.subTest(data=data), ExitStack() as stack:
                replacement = self.root / "changed"
                replacement.write_bytes(data)
                files = {**self.stage(), name: stack.enter_context(replacement.open("rb")).fileno()}
                with self.assertRaises(sdk_setup.CopilotSetupAssetError):
                    sdk_setup.validate_copilot_setup_assets(self.pins, files)
                self.assertEqual(os.lseek(files[name], 0, os.SEEK_CUR), 0)

    def test_stable_content_is_not_enough_if_the_descriptor_state_changes(self):
        files = self.stage()
        original = sdk_setup._setup_archive_state
        target = files[self.pins[0].name]
        checked = False

        def state(fd):
            nonlocal checked
            current = original(fd)
            if fd == target:
                previous = checked
                checked = True
                if previous:
                    return (*current[:-1], current[-1] + 1)
            return current

        with patch.object(sdk_setup, "_setup_archive_state", side_effect=state):
            with self.assertRaisesRegex(sdk_setup.CopilotSetupAssetError, "archive_changed"):
                sdk_setup.validate_copilot_setup_assets(self.pins, files)

    def test_nonordinary_archives_refuse_pipe_and_hardlink(self):
        files = self.stage()
        read, write = os.pipe()
        os.close(write)
        with os.fdopen(read, "rb") as pipe:
            with self.assertRaises(sdk_setup.CopilotSetupAssetError):
                sdk_setup.validate_copilot_setup_assets(self.pins, files | {self.pins[0].name: pipe.fileno()})
        os.link(self.root / self.pins[0].name, self.root / "hardlink")
        with self.assertRaises(sdk_setup.CopilotSetupAssetError):
            sdk_setup.validate_copilot_setup_assets(self.pins, files)

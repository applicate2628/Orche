"""Cross-process receipts on a fresh target, using the ordinary installation owner."""
from __future__ import annotations
import os
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import production_installer as installer
from installation import receipt_writer_lease as lease

CANONICAL = ".orchestrarium-nonlead-skills-receipt.v1.json"
PROVIDER = ".orche-install.v1.json"


def slots(home):
    return (home / ".agents" / "skills" / CANONICAL, home / ".codex" / PROVIDER)


def scope(home, fresh, preview=False):
    return installer._install_receipt_writers(ROOT, slots(home), dry_run=preview, fresh_allowed=fresh)


def attempt(home, fresh=True):
    return subprocess.run([sys.executable, "-I", "-B", __file__, "--probe", str(home),
                           str(int(fresh))], capture_output=True, text=True, check=False)


def snapshot(home):
    def contents(p):
        # Windows may reject unbounded read-ahead across a peer's reserved
        # byte. Compare every actual byte, bounded by the physical file size.
        with p.open("rb", buffering=0) as handle:
            return handle.read(os.fstat(handle.fileno()).st_size)
    return {p.relative_to(home): (None if p.is_dir() else contents(p)) for p in home.rglob("*")}


class FreshWriterTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows native marker observation")
    def test_native_cloud_marker_refuses_before_payload_open(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            (home / ".claude").mkdir()
            slot = home / ".claude" / PROVIDER
            marker = lease.bind_receipt(slot, native_only=True).lock
            marker.write_bytes(b"ORCHE RECEIPT WRITER LEASE v1\n")
            before = snapshot(home)
            ordinary = marker.lstat()
            self.assertFalse(ordinary.st_file_attributes & 0x400)
            real_open = os.open

            def guard_data_open(path, flags, *args, **kwargs):
                if Path(path) == marker and flags & os.O_RDWR:
                    self.fail("unadmitted marker reached the data-open boundary")
                return real_open(path, flags, *args, **kwargs)

            # Only the native metadata observation reports an invalid opaque
            # marker. Python's ordinary lstat sees a direct regular fixture.
            # No real cloud object or sync provider is created or accessed.
            with mock.patch.object(installer._WindowsBoundNode, "attribute_tag_from_handle",
                                   return_value=(0x80420, 0x9000601A)):
                with mock.patch.object(os, "open", side_effect=guard_data_open):
                    with self.assertRaisesRegex(installer._InstallFailure,
                                                "E_INSTALL_RECEIPT_WRITER_IDENTITY"):
                        with installer._install_receipt_writers(ROOT, (slot,), dry_run=False):
                            self.fail("invalid native marker acquired a writer")
            self.assertEqual(snapshot(home), before)

    @unittest.skipUnless(os.name == "nt", "Windows native marker observation")
    def test_marker_change_at_data_handle_admission_refuses_before_read(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            (home / ".claude").mkdir()
            slot = home / ".claude" / PROVIDER
            marker = lease.bind_receipt(slot, native_only=True).lock
            marker.write_bytes(b"ORCHE RECEIPT WRITER LEASE v1\n")
            before = snapshot(home)
            real_tag = installer._WindowsBoundNode.attribute_tag_from_handle
            real_open = os.open
            kernel = installer._WindowsBoundNode._api()[2]
            real_create = kernel.CreateFileW
            observed = []
            data_opens = []

            def marker_metadata(handle):
                if not observed:
                    observed.append(True)
                    return real_tag(handle)
                # Synthetic classification drift only; the physical fixture is
                # an ordinary file throughout this test.
                return 0x80420, 0x9000601A

            def guard_path_open(path, flags, *args, **kwargs):
                if Path(path) == marker and flags & os.O_RDWR:
                    self.fail("ordinary marker reopen reached unqualified data access")
                return real_open(path, flags, *args, **kwargs)

            def guard_native_open(path, access, share, security, disposition, flags, template):
                if Path(path) == marker:
                    # Inspect the actual final-entry request before calling the
                    # real native API: data/attributes + synchronize, peer
                    # read/write sharing, OPEN_EXISTING, no-follow/no-recall.
                    self.assertEqual((access, share, disposition, flags), (0x100083, 3, 3, 0x300000))
                    self.assertIsNone(security)
                    self.assertIsNone(template)
                    data_opens.append(True)
                return real_create(path, access, share, security, disposition, flags, template)

            with (mock.patch.object(installer._WindowsBoundNode, "attribute_tag_from_handle",
                                    side_effect=marker_metadata),
                  mock.patch.object(kernel, "CreateFileW", side_effect=guard_native_open),
                  mock.patch.object(os, "open", side_effect=guard_path_open),
                  mock.patch.object(os, "read", side_effect=AssertionError("unadmitted marker payload read"))):
                with self.assertRaisesRegex(installer._InstallFailure,
                                            "E_INSTALL_RECEIPT_WRITER_IDENTITY"):
                    with installer._install_receipt_writers(ROOT, (slot,), dry_run=False):
                        self.fail("invalid native marker acquired a writer")
            self.assertEqual(data_opens, [True])
            self.assertEqual(snapshot(home), before)
            with installer._install_receipt_writers(ROOT, (slot,), dry_run=False) as check:
                check()
            self.assertEqual(snapshot(home), before)

    def test_contention_before_and_during_first_materialization(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            with scope(home, True, preview=True) as check:
                check()
            self.assertFalse(snapshot(home))
            with scope(home, True) as check:
                for step in (None, ".agents", ".codex", ".agents/skills"):
                    if step:
                        (home / step).mkdir()
                    check()
                    before = snapshot(home)
                    result = attempt(home, fresh=step != ".agents/skills")
                    self.assertEqual(result.returncode, 23, (step, result.stdout, result.stderr))
                    self.assertIn("E_INSTALL_RECEIPT_WRITER_HELD", result.stdout)
                    self.assertEqual(snapshot(home), before)
            result = attempt(home, fresh=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(snapshot(home), before)
            self.assertFalse(list((home / ".agents/skills").iterdir()))

    def test_exception_releases_established_writer(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            (home / ".agents").mkdir()
            (home / ".codex").mkdir()
            with self.assertRaisesRegex(RuntimeError, "fixture interruption"):
                with scope(home, False) as check:
                    check()
                    before = snapshot(home)
                    raise RuntimeError("fixture interruption")
            result = attempt(home, fresh=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(snapshot(home), before)

    def test_newly_observed_parent_cannot_be_substituted(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            with scope(home, True) as check:
                (home / ".agents").mkdir()
                check()
                admitted = (home / ".agents").stat()
                try:
                    (home / ".agents").rename(home / "displaced")
                except PermissionError:
                    if os.name != "nt":
                        raise
                    # Windows open-handle custody can prevent the substitution
                    # outright rather than exposing it to a later recheck.
                    self.assertFalse((home / "displaced").exists())
                    self.assertTrue(os.path.samestat(admitted, (home / ".agents").stat()))
                    check()
                    return
                (home / ".agents").mkdir()
                with self.assertRaisesRegex(RuntimeError, "E_INSTALL_RECEIPT_WRITER_IDENTITY"):
                    check()

    def test_two_spellings_share_one_physical_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            first, second = root / "first", root / "second"
            first.mkdir()
            second.mkdir()
            with scope(first, True) as check:
                physical = first / ".agents"
                physical.mkdir()
                if os.name == "nt":
                    import _winapi
                    _winapi.CreateJunction(str(physical), str(second / ".agents"))
                else:
                    (second / ".agents").symlink_to(physical, target_is_directory=True)
                check()
                before = set(second.iterdir())
                outcome = attempt(second)
                self.assertEqual(outcome.returncode, 23, outcome.stderr)
                self.assertIn("E_INSTALL_RECEIPT_WRITER_HELD", outcome.stdout)
                self.assertEqual(set(second.iterdir()), before)

    def test_distinct_missing_projects_and_established_slots(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory).resolve()
            first, second = parent / "one", parent / "two"
            with scope(first, True) as check:
                self.assertEqual(attempt(second).returncode, 0)
                check()
            existing = parent / "ordinary"
            (existing / ".agents").mkdir(parents=True)
            (existing / ".codex").mkdir()
            with scope(existing, False) as check:
                check()
            self.assertEqual(len(list((existing / ".agents").glob("*.lock"))), 1)
            self.assertEqual(len(list((existing / ".codex").glob("*.lock"))), 1)
            self.assertEqual(list(existing.glob("*.lock")), [])

    def test_copied_profile_and_native_compatibility_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            home = root / "first"
            home.mkdir()
            with scope(home, True) as check:
                check()
            # A supported older installer writes the exact native marker in
            # the established directory. Its legitimate coexistence cannot
            # permanently veto a newer installer, even after the old one exits.
            (home / ".agents").mkdir()
            (home / ".codex").mkdir()
            for path in slots(home):
                old = lease.bind_receipt(path, native_only=True)
                old.lock.write_bytes(b"ORCHE RECEIPT WRITER LEASE v1\n")
            before = snapshot(home)
            self.assertEqual(attempt(home, fresh=False).returncode, 0)
            self.assertEqual(snapshot(home), before)
            other = root / "copy"
            shutil.copytree(home, other)
            with scope(home, False) as check:
                check()
                self.assertEqual(attempt(other, fresh=False).returncode, 0)
            self.assertEqual(snapshot(other), before)
            # A wrong marker at the *correct* registered entry may not be
            # ignored in favor of another apparently sound binding.
            primary = lease.bind_receipt(slots(other)[0])
            primary.lock.write_bytes(b"not this bootstrap slot")
            self.assertIn("E_INSTALL_RECEIPT_WRITER_IDENTITY", attempt(other).stdout)
            self.assertEqual(snapshot(home), before)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--probe":
        try:
            with scope(Path(sys.argv[2]), bool(int(sys.argv[3]))) as check:
                check()
        except installer._InstallFailure as error:
            print(installer._installer_failure_text(error))
            raise SystemExit(23)
    else:
        unittest.main()

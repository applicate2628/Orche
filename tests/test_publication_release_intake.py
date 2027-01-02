"""Native Windows fixture intake only; no Release, Git or transport authority."""
import ctypes
import hashlib
import io
import json
import os
from pathlib import Path
import time
import unittest
from unittest import mock

from test_publication_release_asset import _archive, _load_scanner, _text


FIXTURE_ROOT = os.environ.get("ORCHE_R4_NATIVE_FIXTURE_ROOT")
PRODUCER_RECORD = os.environ.get("ORCHE_R4_PRODUCER_RECORD")
FIXTURE_LEAF = "fixture.zip"
CHECKOUT = Path(__file__).resolve().parents[1]


def _generation(info):
    return (info.dwVolumeSerialNumber,
            (info.nFileIndexHigh << 32) | info.nFileIndexLow,
            (info.ftCreationTime.dwHighDateTime << 32) | info.ftCreationTime.dwLowDateTime)


@unittest.skipUnless(os.name == "nt" and FIXTURE_ROOT and PRODUCER_RECORD,
                     "explicit dedicated Windows native fixture only")
class ReleaseFixtureIntakeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import msvcrt

        cls.scanner = _load_scanner("_scanner_native_release_fixture_test")
        cls.namespace = cls.scanner._standalone_private_owner_module()
        cls.owner = cls.namespace["WindowsPrivateObjectOwnerV1"]
        cls.close_native = staticmethod(cls.namespace["_close_windows_handle"])
        cls.root = Path(FIXTURE_ROOT)
        cls.record = Path(PRODUCER_RECORD)
        cls.raw = _archive([_text("benign.txt", b"Benign artificial owner fixture.\n")])
        cls.expected_sha = hashlib.sha256(cls.raw).hexdigest()
        cls.finder = staticmethod(cls.scanner._manual_path_finder(
            CHECKOUT / "scripts/universal-hooks/scripts/check-publication-safety.py"
        ))
        if cls.record.exists():
            # Reuse only the actual earlier producer's settled test fixture.
            pin = os.environ.get("ORCHE_R4_PRODUCER_PIN")
            encoded = cls.record.read_bytes()
            if not pin or hashlib.sha256(encoded).hexdigest() != pin or not cls.root.is_dir():
                raise RuntimeError("existing fixture has no exact producer pin")
            witness = json.loads(encoded)
            if (witness["root"] != str(cls.root) or witness["leaf"] != FIXTURE_LEAF
                    or witness["sha256"] != cls.expected_sha or witness["size"] != len(cls.raw)
                    or witness["writerSettled"] is not True):
                raise RuntimeError("producer witness mismatch")
            cls.generation = tuple(witness["generation"])
            return
        if cls.root.exists():
            raise RuntimeError("fixture root not fresh")
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        with cls.namespace["publication_private_namespace"](cls.root):
            parent = cls.owner._open_verified_handle(cls.root, directory=True, share_delete=False)
            try:
                sd, expected_acl = cls.owner.current_user_security_descriptor()
                try:
                    cls.owner.verify_handle_dacl(parent, expected_acl)
                    if not cls.namespace["_verified_current_windows_owner"](parent):
                        raise RuntimeError("fixture parent owner unavailable")
                    handle = cls.owner.open_relative(
                        parent, FIXTURE_LEAF, directory=False, create=True,
                        security_descriptor=sd, read_control=True,
                    )
                    try:
                        cls.owner.verify_handle_dacl(handle, expected_acl)
                        if not cls.namespace["_verified_current_windows_owner"](handle):
                            raise RuntimeError("fixture leaf owner unavailable")
                        fd = msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY | os.O_NOINHERIT)
                        handle = None
                    finally:
                        if handle is not None:
                            cls.close_native(handle, "fixture producer leaf close")
                finally:
                    kernel.LocalFree(sd)
                try:
                    stream = os.fdopen(fd, "w+b", buffering=0)
                except BaseException:
                    os.close(fd)
                    raise
                with stream:
                    if stream.write(cls.raw) != len(cls.raw):
                        raise RuntimeError("fixture producer short write")
                    stream.flush()
                    os.fsync(stream.fileno())
                    stream.seek(0)
                    if stream.read(len(cls.raw) + 1) != cls.raw:
                        raise RuntimeError("fixture producer readback mismatch")
                    info = cls.namespace["_windows_file_information"](msvcrt.get_osfhandle(stream.fileno()))
                    cls.generation = _generation(info)
            finally:
                cls.close_native(parent, "fixture producer parent close")
        witness = {"root": str(cls.root), "leaf": FIXTURE_LEAF,
                   "generation": list(cls.generation), "size": len(cls.raw),
                   "sha256": cls.expected_sha, "writerSettled": True, "testOnly": True}
        with cls.record.open("xb") as output:
            output.write(json.dumps(witness, sort_keys=True).encode("utf-8"))
            output.flush()
            os.fsync(output.fileno())

    def _inspect(self, **replace):
        arguments = dict(workspace=self.root, checkout=CHECKOUT, leaf=FIXTURE_LEAF,
                         expected_generation=self.generation, expected_size=len(self.raw),
                         expected_sha256=self.expected_sha, find_machine_paths=self.finder)
        arguments.update(replace)
        result = self.scanner._inspect_release_zip_fixture(**arguments)
        self.assertEqual(result.publication_state, "hold")
        return result

    def test_native_parser_borrows_same_live_reader_without_raw_copy(self):
        # Keep the actual settled owner. The tiny cap exercises multiple
        # physical reads for the producer digest and ordinary ZIP metadata.
        reader = self.namespace["_ReleaseFixtureBorrowedReader"]
        original_read = reader.read
        core = getattr(self.scanner, "_inspect_release_zip_source", None)
        seen = []
        phases = []
        phase = "pre"

        def read(instance, requested):
            self.assertTrue(0 < requested <= 7)
            phases.append((phase, requested))
            return original_read(instance, requested)

        def inspect(source, size, digest, finder, deadline):
            nonlocal phase
            self.assertIsInstance(source, reader)
            self.assertEqual((size, digest), (len(self.raw), self.expected_sha))
            seen.append(source)
            phase = "parse"
            try:
                return core(source, size, digest, finder, deadline)
            finally:
                phase = "post"

        with (
            mock.patch.object(self.scanner, "_standalone_private_owner_module",
                              return_value=self.namespace),
            mock.patch.object(self.scanner, "_READ_CHUNK_BYTES", 7),
            mock.patch.object(reader, "read", read),
            mock.patch.object(self.scanner, "_inspect_release_zip_source",
                              side_effect=inspect, create=True) as shared,
            mock.patch.object(self.scanner, "_inspect_release_zip",
                              wraps=self.scanner._inspect_release_zip) as raw_entry,
        ):
            result = self._inspect()
        self.assertFalse(raw_entry.called, "native fixture used whole-byte entry")
        shared.assert_called_once()
        self.assertEqual(result.status, "completed-no-findings")
        self.assertEqual(result.sha256, self.expected_sha)
        self.assertEqual(len(seen), 1)
        for name in ("pre", "post"):
            self.assertEqual(sum(size for part, size in phases if part == name), len(self.raw) + 1)
        self.assertGreater(sum(size for part, size in phases if part == "parse"), 0)
        # An escaped test-observed reference must not touch a closed native slot.
        with self.assertRaises((OSError, ValueError)):
            seen[0].read(1)
        with self.assertRaises((OSError, ValueError)):
            seen[0].seek(0)
        print("native-fixture digest+EOF requests", len(self.raw) + 1, len(self.raw) + 1,
              "bounded parser requests", sum(size for part, size in phases if part == "parse"))

    def test_native_parser_short_read_is_incomplete_under_same_owner(self):
        reader = self.namespace["_ReleaseFixtureBorrowedReader"]
        original_read = reader.read
        core = self.scanner._inspect_release_zip_source
        in_parser = False
        short = []

        def read(instance, requested):
            data = original_read(instance, requested)
            if in_parser and not short:
                short.append(True)
                return data[:-1]
            return data

        def inspect(stream, size, digest, finder, deadline):
            nonlocal in_parser
            in_parser = True
            try:
                return core(stream, size, digest, finder, deadline)
            finally:
                in_parser = False

        with (
            mock.patch.object(self.scanner, "_standalone_private_owner_module",
                              return_value=self.namespace),
            mock.patch.object(reader, "read", read),
            mock.patch.object(self.scanner, "_inspect_release_zip_source", side_effect=inspect),
        ):
            result = self._inspect()
        self.assertEqual(short, [True])
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.incomplete_reason, "source-read")
        self.assertEqual(result.members, ())
        self.assertEqual(self._inspect().status, "completed-no-findings")

    def test_actual_private_fixture_intake_matches_producer_pins(self):
        result = self._inspect()
        self.assertEqual(result.status, "completed-no-findings")
        self.assertEqual(result.sha256, self.expected_sha)
        self.assertEqual(result.size_bytes, len(self.raw))
        self.assertEqual(result.member_count, 1)
        self.assertEqual(result.members[0].sha256,
                         hashlib.sha256(b"Benign artificial owner fixture.\n").hexdigest())

    def test_mismatching_generation_size_digest_or_missing_leaf_refuses_before_inspection(self):
        wrong = [
            {"expected_generation": (self.generation[0], self.generation[1] + 1,
                                     self.generation[2])},
            {"expected_size": len(self.raw) + 1},
            {"expected_size": self.scanner._RELEASE_ZIP_MAX_CONTAINER_BYTES + 1},
            {"expected_sha256": "0" * 64},
            {"leaf": "missing-ordinary.zip"},
        ]
        for index, changes in enumerate(wrong):
            with self.subTest(fixture=index), mock.patch.object(
                self.scanner, "_inspect_release_zip_source", wraps=self.scanner._inspect_release_zip_source,
            ) as inspect:
                result = self._inspect(**changes)
                self.assertEqual(result.status, "incomplete")
                inspect.assert_not_called()

    def test_owner_refusal_does_not_create_inspection(self):
        # Negative owner observation only; no alternate account or DACL edit.
        with (
            mock.patch.object(self.scanner, "_standalone_private_owner_module",
                              return_value=self.namespace),
            mock.patch.dict(self.namespace, {"_verified_current_windows_owner": lambda _handle: False}),
            mock.patch.object(self.scanner, "_inspect_release_zip_source",
                              wraps=self.scanner._inspect_release_zip_source) as inspect,
        ):
            result = self._inspect()
        self.assertEqual(result.status, "incomplete")
        inspect.assert_not_called()

    def test_native_exclusive_lease_is_held_during_r3_diagnostic(self):
        original = self.scanner._inspect_release_zip_source
        blocked = []

        def during(stream, size, digest, finder, deadline):
            parent = self.owner._open_verified_handle(self.root, directory=True, share_delete=False)
            try:
                try:
                    other = self.owner.open_relative(
                        parent, FIXTURE_LEAF, directory=False, create=False, read_only=True,
                    )
                except OSError as failure:
                    self.assertIn("c0000043", str(failure).casefold())
                    blocked.append(True)
                else:
                    self.close_native(other, "unexpected competing fixture handle")
                    self.fail("exclusive data lease missing")
            finally:
                self.close_native(parent, "competing fixture parent close")
            return original(stream, size, digest, finder, deadline)

        with mock.patch.object(self.scanner, "_inspect_release_zip_source", side_effect=during):
            result = self._inspect()
        self.assertEqual(blocked, [True])
        self.assertEqual(result.status, "completed-no-findings")

    def test_interruption_settles_actual_fixture_handles(self):
        with mock.patch.object(self.scanner, "_inspect_release_zip_source", side_effect=KeyboardInterrupt):
            result = self._inspect()
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.incomplete_reason, "cancelled")
        # A subsequent ordinary read-only handle must be available after
        # interruption, proving the fixture's earlier exclusive lease settled.
        parent = self.owner._open_verified_handle(self.root, directory=True, share_delete=False)
        try:
            handle = self.owner.open_relative(
                parent, FIXTURE_LEAF, directory=False, create=False, read_only=True,
            )
            self.close_native(handle, "post-interruption fixture close")
        finally:
            self.close_native(parent, "post-interruption parent close")

    def test_interruption_after_actual_native_acquisition_settles_slots(self):
        # Instrument only the new fixture's three slot-owned acquisitions.
        # The native open is real. If the old path leaks a returned handle, the
        # test closes its captured test-owned handle after observing the defect.
        from ctypes import wintypes
        import sys
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetHandleInformation.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.GetHandleInformation.restype = wintypes.BOOL
        open_relative = self.owner.open_relative
        open_verified = self.owner._open_verified_handle

        for operation in ("parent", "metadata", "data"):
            acquired = []
            closed = []

            def interrupt(handle):
                acquired.append(handle)
                raise KeyboardInterrupt

            def relative(*args, **kwargs):
                handle = open_relative(*args, **kwargs)
                metadata = kwargs.get("_metadata_only") and args[1] == FIXTURE_LEAF
                data = (kwargs.get("read_only") and kwargs.get("read_control")
                        and not kwargs.get("create"))
                selected = (metadata if operation == "metadata" else
                            data and bool(kwargs.get("directory")) == (operation == "parent"))
                if selected:
                    interrupt(handle)
                return handle

            def verified(*args, **kwargs):
                handle = open_verified(*args, **kwargs)
                # The pre-fix fixture parent was a scalar absolute open. Do not
                # inject anything into the unrelated namespace owner itself.
                caller = sys._getframe(1)
                while caller and caller.f_globals is not self.namespace:
                    caller = caller.f_back
                if operation == "parent" and caller and caller.f_code.co_name == "_release_fixture_intake":
                    interrupt(handle)
                return handle

            def close(handle, reason):
                if handle in acquired:
                    closed.append(handle)
                return self.close_native(handle, reason)

            with self.subTest(operation=operation):
                with (
                    mock.patch.object(self.scanner, "_standalone_private_owner_module",
                                      return_value=self.namespace),
                    mock.patch.object(self.owner, "open_relative", side_effect=relative),
                    mock.patch.object(self.owner, "_open_verified_handle", side_effect=verified),
                    mock.patch.dict(self.namespace, {"_close_windows_handle": close}),
                    mock.patch.object(self.scanner, "_inspect_release_zip_source",
                                      wraps=self.scanner._inspect_release_zip_source) as inspect,
                ):
                    result = self._inspect()
                try:
                    self.assertEqual(result.status, "incomplete")
                    self.assertEqual(result.incomplete_reason, "cancelled")
                    inspect.assert_not_called()
                    self.assertEqual(len(acquired), 1)
                    self.assertEqual(closed, acquired)
                    self.assertFalse(kernel.GetHandleInformation(
                        wintypes.HANDLE(acquired[0]), ctypes.byref(wintypes.DWORD()),
                    ))
                finally:
                    for handle in acquired:
                        if kernel.GetHandleInformation(
                            wintypes.HANDLE(handle), ctypes.byref(wintypes.DWORD()),
                        ):
                            self.close_native(handle, "isolated RED cleanup of captured test handle")
                # This is a genuine selected ordinary leaf, still usable after
                # the cancelled attempt; no new producer/fixture is created.
                self.assertEqual(self._inspect().status, "completed-no-findings")

    def test_public_namespace_path_and_settlement_contract(self):
        binding = self.namespace["_CaptureNamespaceBinding"]
        original_verify = self.owner.verify_existing
        original_close = binding.close
        for interrupted in (False, True):
            events = []
            def verify(path, *, directory):
                events.append(("verify", Path(path), directory))
                return original_verify(path, directory=directory)
            def close(instance):
                result = original_close(instance)
                events.append(("close", result))
                return result
            manager = self.namespace["publication_private_namespace"]
            with (self.subTest(interrupted=interrupted),
                  mock.patch.object(self.owner, "verify_existing", side_effect=verify),
                  mock.patch.object(binding, "close", close)):
                if interrupted:
                    failure = RuntimeError("fixture context interrupted")
                    with self.assertRaises(RuntimeError) as raised:
                        with manager(self.root, existing_only=True) as path:
                            self.assertEqual(path, self.root)
                            raise failure
                    self.assertIs(raised.exception, failure)
                else:
                    with manager(self.root, existing_only=True) as path:
                        self.assertEqual(path, self.root)
                expected = [("verify", self.root, True)] * (1 if interrupted else 2)
                self.assertEqual(events, expected + [("close", ())])

    def test_failed_post_diagnostic_currentness_discards_observation(self):
        # Keep the genuine owner/handle and actual diagnostic; simulate a
        # failed digest observation on the second same-stream readback.
        read_exact = self.namespace["_release_fixture_read_exact"]
        phases = []

        def mismatched_post(stream, size, chunk_bytes, deadline):
            phases.append(stream)
            result = read_exact(stream, size, chunk_bytes, deadline)
            return result if len(phases) == 1 else "0" * 64

        with (
            mock.patch.object(self.scanner, "_standalone_private_owner_module",
                              return_value=self.namespace),
            mock.patch.dict(self.namespace, {"_release_fixture_read_exact": mismatched_post}),
            mock.patch.object(self.scanner, "_inspect_release_zip_source",
                              wraps=self.scanner._inspect_release_zip_source) as inspect,
        ):
            result = self._inspect()
        inspect.assert_called_once()
        self.assertEqual(len(phases), 2)
        self.assertIs(phases[0], phases[1])
        self.assertEqual(result.status, "incomplete")
        self.assertIsNone(result.sha256)

    def test_short_and_extra_byte_readback_refuse(self):
        # Framing unit only; these BytesIO streams have no native owner status.
        read_exact = self.namespace["_release_fixture_read_exact"]
        for data in (b"abc", b"abcde"):
            with self.subTest(size=len(data)), self.assertRaises((OSError, ValueError)):
                read_exact(io.BytesIO(data), 4, 2, time.monotonic() + 5)


    def test_calibration_fixture_uses_same_actual_held_owner_and_fixed_profile(self):
        # The existing genuine settled tiny fixture, not a new or large fixture.
        with mock.patch.object(self.scanner, "_inspect_release_zip_source",
                               wraps=self.scanner._inspect_release_zip_source) as common:
            result = self.scanner._inspect_release_zip_calibration_fixture(
                workspace=self.root, checkout=CHECKOUT, leaf=FIXTURE_LEAF,
                expected_generation=self.generation, expected_size=len(self.raw),
                expected_sha256=self.expected_sha, find_machine_paths=self.finder,
            )
        common.assert_called_once()
        self.assertIs(common.call_args.kwargs["_profile"],
                      self.scanner._RELEASE_ZIP_CALIBRATION_B)
        self.assertEqual(result.status, "completed-no-findings")
        self.assertEqual(result.sha256, self.expected_sha)
        self.assertEqual(result.member_count, 1)
        self.assertEqual(result.logical_record_count, 1)
        self.assertEqual(result.publication_state, "hold")


if __name__ == "__main__":
    unittest.main()

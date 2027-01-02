"""Inspector-only evidence for small artificial ZIPs; no publication or receiver."""
from contextlib import redirect_stderr, redirect_stdout
import builtins
import hashlib
import importlib.util
import io
from pathlib import Path
import stat
import sys
import unittest
from unittest import mock
import zipfile


SCANNER = Path(__file__).resolve().parents[1] / "scripts/universal-hooks/scripts/check-publication-safety.py"


def _archive(rows, *, comment=b"", compression=zipfile.ZIP_STORED, needed_version=20):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.comment = comment
        for name, payload, kind in rows:
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.extract_version = needed_version
            info.external_attr = (kind | 0o600) << 16
            if kind == stat.S_IFDIR:
                info.external_attr |= 0x10
            archive.writestr(info, payload, compress_type=compression)
    return buffer.getvalue()


def _text(name, payload):
    return name, payload, stat.S_IFREG


def _load_scanner(name):
    # Import the shared owner, not either installed/generated copy.
    spec = importlib.util.spec_from_file_location(name, SCANNER)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(name, None)
    return module


class ReleaseZipInspectionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scanner = _load_scanner("_scanner_release_inspection_test")
        cls.finder = staticmethod(cls.scanner._manual_path_finder(SCANNER))

    def _inspect(self, payload):
        result = self.scanner._inspect_release_zip(payload, self.finder)
        self.assertEqual(result.publication_state, "hold")
        self.assertNotIsInstance(result, self.scanner.ScanOutcome)
        return result

    def test_bounded_seekable_source_matches_existing_byte_inspection(self):
        # Artificial adapter control only, not a native-owner or admission claim.
        import time
        cap = 7
        class Observed(io.BytesIO):
            def __init__(self, raw):
                super().__init__(raw)
                self.read_sizes = []
            def read(self, size=-1):
                if not 0 < size <= cap:
                    raise AssertionError("unexpected underlying read")
                self.read_sizes.append(size)
                return super().read(size)

        rows = [_text("a.txt", b"Benign text.\n" * 8)]
        for compression, members in ((zipfile.ZIP_STORED, rows),
                                     (zipfile.ZIP_DEFLATED, rows), (zipfile.ZIP_STORED, [])):
            with self.subTest(compression=compression, count=len(members)):
                raw = _archive(members, compression=compression)
                source = Observed(raw)
                with mock.patch.object(self.scanner, "_READ_CHUNK_BYTES", cap):
                    expected = self._inspect(raw)
                    result = self.scanner._inspect_release_zip_source(
                        source, len(raw), hashlib.sha256(raw).hexdigest(),
                        self.finder, time.monotonic() + 5,
                    )
                self.assertEqual(result, expected)
                self.assertEqual(result.status, "completed-no-findings")
                self.assertTrue(source.read_sizes)
                end = self.scanner._RELEASE_ZIP_END.unpack_from(
                    raw, len(raw) - self.scanner._RELEASE_ZIP_END.size)
                central_size, central_offset = end[5:7]
                end_size = self.scanner._RELEASE_ZIP_END.size
                locator_size = self.scanner._RELEASE_ZIP64_LOCATOR_SIZE
                budget = (2 * central_size + central_offset + 2 * end_size
                          + (4 + locator_size if len(raw) - end_size >= locator_size else 0))
                self.assertLessEqual(sum(source.read_sizes), budget)
                self.assertEqual(result.member_count, len(members))
                self.assertFalse(source.closed)
                print("bounded-source compression", compression, "members", len(members),
                      "requested", sum(source.read_sizes), "budget", budget)

    def test_stock_metadata_cursor_has_only_prevalidated_read_regions(self):
        import time
        raw = _archive([_text("a.txt", b"Ordinary text.")])
        end_size = self.scanner._RELEASE_ZIP_END.size
        end_offset = len(raw) - end_size
        source = self.scanner._ReleaseZipSource(io.BytesIO(raw), len(raw), time.monotonic() + 5)
        end = source.read_at(end_offset, end_size)
        central_size, central_offset = self.scanner._RELEASE_ZIP_END.unpack(end)[5:7]
        source.bind_metadata(central_offset, central_size)
        with self.assertRaises(self.scanner._ReleaseZipReadRefusal):
            source.read()
        with self.assertRaises(self.scanner._ReleaseZipReadRefusal):
            source.read(1)
        with self.assertRaises(self.scanner._ReleaseZipReadRefusal):
            source.read_at(len(raw), 1)
        self.assertEqual(source.seek(end_offset), end_offset)
        self.assertEqual(source.read(), end)  # historical stock fixed EOCD read only
        self.assertEqual(source.read(0), b"")
        with self.assertRaises(self.scanner._ReleaseZipReadRefusal):
            source.read()

    def test_exact_member_roster_is_observation_not_admission(self):
        text = b"Artificial benign content.\n"
        raw = _archive([("docs/", b"", stat.S_IFDIR), _text("docs/note.txt", text)])
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = self._inspect(raw)
        self.assertEqual(result.status, "completed-no-findings")
        self.assertEqual(result.sha256, hashlib.sha256(raw).hexdigest())
        self.assertEqual(result.size_bytes, len(raw))
        self.assertEqual(result.member_count, 2)
        self.assertEqual([m.ordinal for m in result.members], [1, 2])
        self.assertEqual([m.kind for m in result.members], ["directory", "utf8-text"])
        observed = result.members[1]
        self.assertEqual(observed.name_sha256, hashlib.sha256(b"docs/note.txt").hexdigest())
        self.assertEqual(observed.sha256, hashlib.sha256(text).hexdigest())
        self.assertEqual(observed.size_bytes, len(text))
        self.assertEqual(observed.status, "completed-no-findings")
        self.assertEqual(observed.findings, ())
        self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))
        changed = _archive([("docs/", b"", stat.S_IFDIR),
                            _text("docs/note.txt", text.replace(b"content", b"summary"))])
        self.assertEqual(len(changed), len(raw))
        self.assertNotEqual(self._inspect(changed).sha256, result.sha256)

    def test_actual_content_detector_uses_member_scope_without_raw_values(self):
        slash = chr(92)
        synthetic = slash.join(("C:", "Users", "synthetic", ".config", "example.txt"))
        payload = ("Audit fixture " + synthetic + "\n").encode("utf-8")
        raw = _archive([_text("plain.txt", b"Ordinary text.\n"),
                        _text("member.txt", payload)], compression=zipfile.ZIP_DEFLATED)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = self._inspect(raw)
        self.assertEqual(result.status, "findings")
        self.assertEqual(result.member_count, len(result.members))
        self.assertEqual(result.member_count, 2)
        found = result.members[1]
        self.assertEqual(found.status, "findings")
        self.assertEqual(found.sha256, hashlib.sha256(payload).hexdigest())
        self.assertEqual([(f.subject_kind, f.detector_class) for f in found.findings],
                         [("release-asset-member", "machine-path")])
        self.assertNotIn(synthetic, repr(result))
        self.assertNotIn("member.txt", repr(result))
        self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))

    def test_archive_detector_reuses_complete_streamed_logical_records(self):
        slash = chr(92)
        synthetic = slash.join(("C:", "Users", "synthetic", ".config", "example.txt"))
        text = "xé\r\nAudit fixture " + synthetic + "\r\nLast."
        payload = text.encode("utf-8")
        raw = _archive([_text("a.txt", payload)])
        # Split both the multibyte character and CRLF across tiny reads;
        # the detector still observes an entire original logical line.
        with (
            mock.patch.object(self.scanner, "_READ_CHUNK_BYTES", 2),
            mock.patch.object(
                self.scanner, "_staged_text_records", wraps=self.scanner._staged_text_records,
            ) as canonical_records,
        ):
            result = self._inspect(raw)
        canonical_records.assert_called_once()
        self.assertEqual(result.status, "findings")
        self.assertEqual(result.members[0].sha256, hashlib.sha256(payload).hexdigest())
        self.assertEqual(
            [(f.subject_kind, f.line, f.detector_class) for f in result.members[0].findings],
            [("release-asset-member", 2, "machine-path")],
        )

    def test_archive_record_byte_bound_never_splits_detector_record(self):
        payload = b"Ordinary long record.\nAnother."
        with (
            mock.patch.object(self.scanner, "_READ_CHUNK_BYTES", 2),
            mock.patch.object(self.scanner, "_release_zip_text_limits",
                              return_value=(4, len(payload)), create=True),
        ):
            result = self._inspect(_archive([_text("a.txt", payload)]))
        self.assertEqual(result.status, "incomplete")
        observed = result.members[0]
        self.assertEqual(observed.sha256, hashlib.sha256(payload).hexdigest())
        self.assertEqual(observed.incomplete_reason, "record-byte-limit")
        self.assertEqual(observed.findings, ())

    def test_archive_record_count_bound_preserves_member_digest(self):
        payload = b"First\n\nThird."
        with mock.patch.object(self.scanner, "_release_zip_text_limits",
                               return_value=(len(payload), 2), create=True):
            result = self._inspect(_archive([_text("a.txt", payload)]))
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.members[0].incomplete_reason, "record-count-limit")
        self.assertEqual(result.members[0].sha256, hashlib.sha256(payload).hexdigest())

    def test_archive_short_byte_source_cannot_complete(self):
        payload = b"Ordinary text."
        with mock.patch.object(self.scanner, "_release_zip_member_chunks",
                               return_value=iter((payload[:3],)), create=True):
            result = self._inspect(_archive([_text("a.txt", payload)]))
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.members[0].incomplete_reason, "member-byte-count")
        self.assertEqual(result.members[0].sha256, hashlib.sha256(payload).hexdigest())

    def test_archive_late_invalid_text_is_not_a_completed_partial_finding(self):
        slash = chr(92)
        synthetic = slash.join(("C:", "Users", "synthetic", ".config", "example.txt"))
        prefix = ("Audit fixture " + synthetic + "\n").encode("utf-8")
        for tail, reason in ((bytes((0xe2, 0x82)), "invalid-utf8"),
                             ("\u2028Tail".encode("utf-8"), "unsupported-text")):
            with self.subTest(reason=reason):
                payload = prefix + tail
                with mock.patch.object(self.scanner, "_READ_CHUNK_BYTES", 3):
                    result = self._inspect(_archive([_text("a.txt", payload)]))
                self.assertEqual(result.status, "incomplete")
                observed = result.members[0]
                self.assertEqual(observed.sha256, hashlib.sha256(payload).hexdigest())
                self.assertEqual(observed.incomplete_reason, reason)
                self.assertEqual(observed.findings, ())

    def test_unclassified_or_nested_bytes_never_complete_inspection(self):
        for payload in (bytes((0, 1, 2, 3)), _archive([_text("inner.txt", b"Internal text.")])):
            with self.subTest(size=len(payload)):
                raw = _archive([_text("member.dat", payload),
                                _text("plain.txt", b"Ordinary text.")])
                result = self._inspect(raw)
                self.assertEqual(result.status, "incomplete")
                self.assertEqual(result.member_count, 2)
                self.assertEqual(result.members[0].status, "incomplete")
                self.assertEqual(result.members[0].sha256, hashlib.sha256(payload).hexdigest())

    def test_ambiguous_or_unsupported_member_never_completes(self):
        rows_list = [
            [_text("Note.txt", b"One"), _text("note.txt", b"Two")],
            [_text("dir", b"One"), _text("dir/note.txt", b"Two")],
            [_text("../note.txt", b"One")],
            [("special", b"relative", stat.S_IFLNK)],
        ]
        for index, rows in enumerate(rows_list):
            with self.subTest(fixture=index):
                self.assertEqual(self._inspect(_archive(rows)).status, "incomplete")

    def test_incomplete_roster_on_resource_bound(self):
        payload = _archive([_text("a.txt", b"One"), _text("b.txt", b"Two")])
        with mock.patch.object(self.scanner, "_RELEASE_ZIP_MAX_MEMBERS", 1):
            result = self._inspect(payload)
        self.assertEqual(result.status, "incomplete")
        self.assertLess(len(result.members), 2)

    def test_actual_roster_bound_precedes_bulk_zip_parse(self):
        # A small ordinary artificial archive with inconsistent declared
        # roster count, never a large hostile fixture.
        raw = bytearray(_archive([_text("a.txt", b"One"), _text("b.txt", b"Two")]))
        end = self.scanner._RELEASE_ZIP_END
        offset = len(raw) - end.size
        fields = list(end.unpack_from(raw, offset))
        fields[3] = fields[4] = 1
        end.pack_into(raw, offset, *fields)
        with (
            mock.patch.object(self.scanner, "_RELEASE_ZIP_MAX_MEMBERS", 1),
            mock.patch.object(zipfile, "ZipFile", wraps=zipfile.ZipFile) as bulk_reader,
        ):
            result = self._inspect(bytes(raw))
        self.assertEqual(result.status, "incomplete")
        bulk_reader.assert_not_called()

    def test_ordinary_scanner_works_without_optional_archive_backend(self):
        raw = _archive([_text("a.txt", b"One")])
        actual_import = builtins.__import__

        def without_archive_backend(name, *args, **kwargs):
            if name in {"zipfile", "zlib", "unicodedata"}:
                raise ImportError("artificial unavailable archive backend")
            return actual_import(name, *args, **kwargs)

        with mock.patch.object(builtins, "__import__", side_effect=without_archive_backend):
            scanner = _load_scanner("_scanner_without_archive_backend_test")
            ordinary = scanner._scan_content_blobs(
                "path", ["a.txt"], {"a.txt": b"Ordinary text."}, self.finder,
            )
            inspection = scanner._inspect_release_zip(raw, self.finder)
        self.assertEqual(ordinary.kind, "clean")
        self.assertEqual(inspection.status, "incomplete")
        self.assertEqual(inspection.publication_state, "hold")

    def test_stored_size_disagreement_precedes_payload_materialization(self):
        # Two size claims for a tiny artificial stored member disagree.
        raw = bytearray(_archive([_text("a.txt", b"One")]))
        central_offset = int.from_bytes(raw[-6:-2], "little")
        local = self.scanner._RELEASE_ZIP_LOCAL
        fields = list(local.unpack_from(raw, 0))
        fields[8] = 1
        local.pack_into(raw, 0, *fields)
        raw[central_offset + 24:central_offset + 28] = (1).to_bytes(4, "little")
        payload = bytes(raw)
        with zipfile.ZipFile(io.BytesIO(payload)) as reader:
            info = reader.infolist()[0]
            self.assertNotEqual(info.file_size, info.compress_size)
        with mock.patch.object(
            self.scanner, "_release_zip_payload", wraps=self.scanner._release_zip_payload,
        ) as materialize:
            result = self._inspect(payload)
        self.assertEqual(result.status, "incomplete")
        materialize.assert_not_called()

    def test_member_read_is_bounded(self):
        payload = _archive([_text("a.txt", b"Longer content.")])
        with mock.patch.object(self.scanner, "_RELEASE_ZIP_MAX_MEMBER_BYTES", 2):
            result = self._inspect(payload)
        self.assertEqual(result.status, "incomplete")
        self.assertTrue(not result.members or result.members[0].sha256 is None)

    def test_aggregate_read_is_bounded(self):
        payload = _archive([_text("a.txt", b"123"), _text("b.txt", b"456")])
        with mock.patch.object(self.scanner, "_RELEASE_ZIP_MAX_EXPANDED_BYTES", 5):
            result = self._inspect(payload)
        self.assertEqual(result.status, "incomplete")

    def test_container_bound_precedes_archive_parse(self):
        with mock.patch.object(self.scanner, "_RELEASE_ZIP_MAX_CONTAINER_BYTES", 2):
            result = self._inspect(b"longer")
        self.assertEqual(result.status, "incomplete")
        self.assertIsNone(result.sha256)
        self.assertEqual(result.members, ())

    def test_member_crc_failure_is_incomplete(self):
        text = b"Artificial ordinary byte content."
        raw = _archive([_text("a.txt", text)])
        self.assertEqual(raw.count(text), 1)
        damaged = raw.replace(text, text.replace(b"ordinary", b"modified"))
        self.assertEqual(len(damaged), len(raw))
        result = self._inspect(damaged)
        self.assertEqual(result.status, "incomplete")
        self.assertFalse(result.members)

    def test_expired_inspection_cannot_return_complete(self):
        for rows in ([], [_text("a.txt", b"Ordinary text.")]):
            with self.subTest(count=len(rows)):
                raw = _archive(rows)
                with mock.patch.object(self.scanner, "_RELEASE_ZIP_SECONDS", 0.0):
                    result = self._inspect(raw)
                self.assertEqual(result.status, "incomplete")
                self.assertEqual(result.incomplete_reason, "deadline")

    def test_unsupported_member_version_never_completes(self):
        raw = _archive([_text("a.txt", b"Ordinary text.")], needed_version=63)
        with zipfile.ZipFile(io.BytesIO(raw)) as reader:
            self.assertEqual(reader.infolist()[0].extract_version, 63)
        self.assertEqual(self._inspect(raw).status, "incomplete")

    def test_nonzero_member_disk_never_completes(self):
        # The standard writer always emits disk zero. Change only the
        # synthetic central record's disk-start field, retaining its roster.
        raw = bytearray(_archive([_text("a.txt", b"Ordinary text.")]))
        central_offset = int.from_bytes(raw[-6:-2], "little")
        raw[central_offset + 34:central_offset + 36] = (1).to_bytes(2, "little")
        payload = bytes(raw)
        with zipfile.ZipFile(io.BytesIO(payload)) as reader:
            self.assertEqual(reader.infolist()[0].volume, 1)
        self.assertEqual(self._inspect(payload).status, "incomplete")

    def test_asset_member_is_not_a_git_source_subject(self):
        for kind in ("release-asset-member", "release-asset-member-name"):
            self.assertFalse(self.scanner._is_source_text_subject(kind))

    def test_unknown_input_or_metadata_never_completes(self):
        fixtures = [
            b"Not an archive.",
            bytearray(b"Not immutable."),
            _archive([_text("a.txt", b"Benign text")])[:-1],
            _archive([_text("a.txt", b"Benign text")], comment=b"Unclassified metadata"),
        ]
        for index, payload in enumerate(fixtures):
            with self.subTest(fixture=index):
                self.assertEqual(self._inspect(payload).status, "incomplete")


    def _inspect_calibration_source(self, raw, *, profile=None):
        """Small source control only; never a native or large-fixture qualification."""
        import time
        if profile is None:
            profile = self.scanner._RELEASE_ZIP_CALIBRATION_B
        result = self.scanner._inspect_release_zip_source(
            io.BytesIO(raw), len(raw), hashlib.sha256(raw).hexdigest(), self.finder,
            time.monotonic() + 5, _profile=profile,
        )
        self.assertEqual(result.publication_state, "hold")
        return result

    def test_calibration_profile_is_fixed_non_authorizing_and_counts_records(self):
        profile = self.scanner._RELEASE_ZIP_CALIBRATION_B
        self.assertEqual(
            (profile.container_bytes, profile.expanded_bytes, profile.members,
             profile.central_bytes, profile.member_bytes, profile.name_bytes,
             profile.record_bytes, profile.member_records, profile.total_records,
             profile.seconds),
            (256 * 1048576, 256 * 1048576, 44055, 8 * 1048576, 8192, 80,
             256, 40, 1500000, 1200.0),
        )
        raw = _archive([_text("a.txt", b"First\n\n"), _text("b.txt", b"Second.\n")])
        normal = self._inspect(raw)
        observed = self._inspect_calibration_source(raw)
        self.assertEqual(observed.status, "completed-no-findings")
        self.assertEqual(observed.members, normal.members)
        self.assertEqual(observed.logical_record_count, 3)
        self.assertIsNone(normal.logical_record_count)
        from dataclasses import replace
        with mock.patch.object(zipfile, "ZipFile", wraps=zipfile.ZipFile) as parser:
            forbidden = self._inspect_calibration_source(
                raw, profile=replace(profile, container_bytes=profile.container_bytes + 1),
            )
        self.assertEqual(forbidden.status, "incomplete")
        self.assertEqual(forbidden.incomplete_reason, "inspection-profile")
        parser.assert_not_called()

    def test_calibration_member_record_and_name_bounds(self):
        # Real ordinary short text archives, no hostile framing or giant fixture.
        for data, reason in (
            (b"Ordinary note. " * 18 + b"\n", "record-byte-limit"),
            (b"Plain note.\n" * 41, "record-count-limit"),
        ):
            with self.subTest(reason=reason):
                raw = _archive([_text("note.txt", data)])
                self.assertEqual(self._inspect(raw).status, "completed-no-findings")
                result = self._inspect_calibration_source(raw)
                self.assertEqual(result.status, "incomplete")
                self.assertEqual(result.members[0].incomplete_reason, reason)
                self.assertEqual(result.members[0].sha256, hashlib.sha256(data).hexdigest())
                self.assertFalse(result.members[0].findings)
        raw = _archive([_text("a" * 81 + ".txt", b"Ordinary text.")])
        self.assertEqual(self._inspect(raw).status, "completed-no-findings")
        with mock.patch.object(zipfile, "ZipFile", wraps=zipfile.ZipFile) as parser:
            self.assertEqual(self._inspect_calibration_source(raw).status, "incomplete")
        parser.assert_not_called()
        raw = _archive([_text("note.txt", b"Plain note.\n" * 800)])
        with mock.patch.object(self.scanner, "_release_zip_payload",
                               wraps=self.scanner._release_zip_payload) as payload:
            self.assertEqual(self._inspect_calibration_source(raw).incomplete_reason,
                             "expanded-limit")
        payload.assert_not_called()

    def test_calibration_aggregate_record_budget_refuses_across_members(self):
        # Lower only the isolated counter for this small ordinary unit control.
        # Observe actual yields from the canonical framer, not only detector rows.
        raw = _archive([_text("one.txt", b"First\nSecond\n"),
                        _text("two.txt", b"Third\nFourth\n"),
                        _text("three.txt", b"Fifth\n")])
        framer = self.scanner._staged_text_records
        framed = []
        bounds = []

        def observed(*args, **kwargs):
            bounds.append(kwargs["max_records"])
            for row in framer(*args, **kwargs):
                framed.append(row)
                yield row

        counter = self.scanner._ReleaseZipRecordBudget(3)
        with (
            mock.patch.object(self.scanner, "_ReleaseZipRecordBudget", return_value=counter),
            mock.patch.object(self.scanner, "_staged_text_records", side_effect=observed),
            mock.patch.object(self.scanner, "_release_zip_payload",
                              wraps=self.scanner._release_zip_payload) as payload,
        ):
            result = self._inspect_calibration_source(raw)
        self.assertEqual(len(framed), 3)
        self.assertEqual(bounds, [3, 1])
        self.assertEqual(payload.call_count, 2)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.incomplete_reason, "archive-record-count-limit")
        self.assertEqual(result.member_count, 3)
        self.assertEqual(len(result.members), 2)
        self.assertEqual(result.logical_record_count, 3)
        self.assertEqual(result.members[0].status, "completed-no-findings")
        self.assertEqual(result.members[1].incomplete_reason, "archive-record-count-limit")
        self.assertFalse(result.members[1].findings)
        self.assertEqual(self._inspect_calibration_source(raw).logical_record_count, 5)
        self.assertEqual(self._inspect(raw).status, "completed-no-findings")

        # An exact aggregate count is not itself overflow: zero-record
        # ordinary members remain inspectable under a remaining bound of zero.
        raw = _archive([_text("one.txt", b"First\nSecond\nThird\n"),
                        _text("empty.txt", b"")])
        framed.clear()
        bounds.clear()
        counter = self.scanner._ReleaseZipRecordBudget(3)
        with (
            mock.patch.object(self.scanner, "_ReleaseZipRecordBudget", return_value=counter),
            mock.patch.object(self.scanner, "_staged_text_records", side_effect=observed),
        ):
            result = self._inspect_calibration_source(raw)
        self.assertEqual(bounds, [3, 0])
        self.assertEqual(len(framed), 3)
        self.assertEqual(result.status, "completed-no-findings")
        self.assertEqual(result.logical_record_count, 3)
        self.assertEqual(len(result.members), 2)


if __name__ == "__main__":
    unittest.main()

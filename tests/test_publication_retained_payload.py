"""Bounded retained payload and reread identity regression tests."""
from __future__ import annotations

import asyncio
import collections
import hashlib
import importlib.util
from pathlib import Path
import subprocess
import sys
import time
import tracemalloc
import unittest

import pytest
from unittest import mock

pytestmark = pytest.mark.usefixtures("isolated_standalone_review_modules")


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "_publication_payload_scanner",
    ROOT / "scripts/universal-hooks/scripts/check-publication-safety.py",
)
scanner = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = scanner
SPEC.loader.exec_module(scanner)


def oid(kind, raw):
    digest = hashlib.sha1()
    digest.update(f"{kind} {len(raw)}\0".encode("ascii"))
    digest.update(raw)
    return digest.hexdigest()


class Reader:
    def __init__(self, objects, fault=None):
        self.objects = objects
        self.calls = collections.Counter()
        self.sequence = []
        self.bytes_read = 0
        self.retained_before_read = []
        self.fault = fault

    async def read(self, object_id, expected_type=None, *, scan_deadline):
        if tracemalloc.is_tracing():
            self.retained_before_read.append(tracemalloc.get_traced_memory()[0])
        self.calls[object_id] += 1
        self.sequence.append(object_id)
        kind, original = self.objects[object_id]
        raw = bytes(bytearray(original))
        self.bytes_read += len(raw)
        returned_oid = object_id
        if self.fault and self.calls[object_id] > 1 and kind == "blob":
            if self.fault == "read":
                return scanner._refusal("PS-MSG-READ", "fixture")
            if self.fault == "timeout":
                return scanner._refusal("PS-MSG-READ-TIMEOUT", "deadline")
            if self.fault == "type":
                kind = "tree"
            elif self.fault == "oid":
                returned_oid = "f" * 40
            elif self.fault == "size":
                raw += b"x"
            elif self.fault == "content":
                raw = b"z" + raw[1:]
        return scanner.ObjectReadSuccess(object_id, returned_oid, kind, raw)


def fixture(count=3, size=1024, repeated=False):
    objects = {}
    blobs = []
    for index in range(count):
        raw = b"\0" + bytes([65 + index]) * (size - 1)
        object_id = oid("blob", raw)
        blobs.append(object_id)
        objects[object_id] = ("blob", raw)
    pairs = [(f"file{index}".encode(), value) for index, value in enumerate(blobs)]
    if repeated:
        pairs.append((b"fileZ", blobs[0]))
    tree = b"".join(b"100644 " + name + b"\0" + bytes.fromhex(value)
                    for name, value in pairs)
    tree_id = oid("tree", tree)
    objects[tree_id] = ("tree", tree)
    order = (tree_id, *blobs)
    selection = scanner.NativePushSelection(
        None, (), order, scanner._SHA1_OBJECT_FORMAT, (tree_id,),
    )
    return selection, objects, blobs


def acquire(selection, reader, review=None):
    async def run():
        recorder = scanner.CoverageRecorder(
            selection.object_oids if isinstance(selection, scanner.NativePushSelection)
            else selection.expected_oids)
        return await scanner._acquire_history(
            selection, reader, lambda _line: [], recorder,
            asyncio.get_running_loop().time() + 30, review_evaluation=review,
        )
    return asyncio.run(run())


class RetainedPayloadTests(unittest.TestCase):
    def test_origin_check_reused_only_inside_one_captured_evaluation(self):
        from types import SimpleNamespace

        for outside in (True, False):
            with self.subTest(outside=outside):
                decoded = SimpleNamespace(snapshot={"status": "captured"}, snapshot_id="fixture",
                                          usable_records=())
                captured = {"status": "captured", "repository": {"fixture": outside}, "diagnostic": "none"}
                check = mock.Mock(side_effect=lambda _snapshot, repo: repo["fixture"])
                policy = SimpleNamespace(decode_policy_snapshot=lambda _: decoded,
                                         origin_is_outside_repository=check)
                scan = scanner.ReviewEvaluation(policy_module=policy, policy_read=decoded,
                                                repository_observation=captured, execution="gate-captured-v1")
                captured["repository"]["fixture"] = not outside
                for _ in range(3):
                    self.assertIsNone(scan._authority(b"", {}, {}, {}))
                check.assert_called_once_with(decoded.snapshot, {"fixture": outside})

    def test_machine_path_detection_reused_but_subject_findings_remain_independent(self):
        from types import SimpleNamespace
        policy = scanner._load_review_policy_module()
        decoded = SimpleNamespace(snapshot={"status": "captured"}, snapshot_id="fixture",
                                  usable_records=(object(),))
        observation = {"status": "captured", "repository": {}, "diagnostic": "none"}
        with mock.patch.object(policy, "decode_policy_snapshot", return_value=decoded):
            evaluation = scanner.ReviewEvaluation(policy_module=policy, policy_read=decoded,
                                                  repository_observation=observation,
                                                  execution="standalone-v1")
        finder = mock.Mock(side_effect=lambda line: "marked" in line)
        arguments = dict(subject_kind="history-blob", mode="range-blob-text",
                         raw_path=b"sample.txt", blob_oid="1" * 40, git_mode="100644")
        for index in range(3):
            findings = evaluation.scan_text_subject(
                b"ordinary\nmarked\n", "sample.txt", finder,
                commit_oid=f"{index:040x}", display_locator=str(index), **arguments,
            )
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0].display_locator, str(index))
        self.assertEqual(finder.call_count, 2)
        self.assertEqual(evaluation.unresolved, 3)
        self.assertEqual(evaluation.scan_text_subject(
            b"ordinary\nmarked\n", "sample.txt", finder, commit_oid="3" * 40,
            machine_path_lines=frozenset(), **arguments), [])
        self.assertEqual(finder.call_count, 2)
        other = mock.Mock(return_value=False)
        self.assertEqual(evaluation.scan_text_subject(
            b"ordinary\nmarked\n", "sample.txt", other, commit_oid="4" * 40, **arguments), [])
        self.assertEqual(other.call_count, 2)

    def test_clean_review_text_does_not_materialize_byte_map(self):
        policy = scanner._load_review_policy_module()
        for raw in (b"ordinary prose\n", bytes.fromhex("6f7264696e61727920d09fd180d0b8d0b2d0b5d18220f09f98802070726f73650a")):
            with self.subTest(raw=raw), mock.patch.object(
                scanner, "_original_byte_boundaries",
                side_effect=AssertionError("clean text needs no candidate byte map"),
            ):
                result = scanner.analyze_review_candidates(
                    raw, b"sample.txt", subject_kind="history-blob", policy_module=policy,
                )
                self.assertTrue(result["complete"])
                self.assertEqual(result["candidates"], ())
                self.assertEqual(result["unresolved"], ())
                self.assertIsNone(result["refusal"])

    def test_retained_payload_does_not_grow_with_unique_blobs(self):
        selection, objects, _ = fixture(count=8, size=256 * 1024)
        reader = Reader(objects)
        tracemalloc.start()
        try:
            result = acquire(selection, reader)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertIsInstance(result, tuple)
        # Before the next read, the old payload must already be released.
        # Metadata for this tiny fixture is much smaller than one payload.
        self.assertLess(max(reader.retained_before_read), 256 * 1024)
        print("payload measurement:", {"peak_traced_bytes": peak,
              "max_retained_before_read": max(reader.retained_before_read),
              "reads": sum(reader.calls.values()), "read_bytes": reader.bytes_read})

    def test_reread_mutation_or_failure_never_returns_proof(self):
        for fault in ("type", "oid", "size", "content", "read", "timeout"):
            with self.subTest(fault=fault):
                selection, objects, _ = fixture()
                result = acquire(selection, Reader(objects, fault))
                self.assertIsInstance(result, scanner.Refusal)

    def test_path_order_and_complete_unique_coverage_are_preserved(self):
        selection, objects, blobs = fixture(repeated=True)
        reader = Reader(objects)
        result = acquire(selection, reader)
        self.assertIsInstance(result, tuple)
        history, coverage, findings = result
        self.assertEqual(history.blob_bytes, 3 * 1024)
        self.assertEqual(history.binary_blobs, 3)
        self.assertEqual(history.text_blobs, 0)
        self.assertEqual(coverage.expected_count, 4)
        self.assertEqual(coverage.requested_count, 4)
        self.assertEqual(coverage.acquired_count, 4)
        self.assertEqual(coverage.scanned_count, 4)
        self.assertEqual(findings, ())
        self.assertEqual(reader.sequence[4:], [*blobs, blobs[0]])

    def test_text_findings_and_review_context_order_native_and_range(self):
        for native in (True, False):
            with self.subTest(native=native):
                objects = {}
                blobs = []
                for index in range(3):
                    raw = f"Public documentation section {index}\n".encode()
                    value = oid("blob", raw)
                    objects[value] = ("blob", raw)
                    blobs.append(value)
                pairs = [(b"file0", blobs[0]), (b"file1", blobs[1]),
                         (b"file2", blobs[2]), (b"fileZ", blobs[0])]
                tree = b"".join(b"100644 " + path + b"\0" + bytes.fromhex(value)
                                for path, value in pairs)
                tree_id = oid("tree", tree)
                objects[tree_id] = ("tree", tree)
                commit = (f"tree {tree_id}\nauthor Fixture <fixture@example.test> 1 +0000\n"
                          "committer Fixture <fixture@example.test> 1 +0000\n\nPublic change\n").encode()
                commit_id = oid("commit", commit)
                objects[commit_id] = ("commit", commit)
                order = (commit_id, tree_id, *blobs)
                selection = (scanner.NativePushSelection(
                    None, (commit_id,), order, scanner._SHA1_OBJECT_FORMAT, (commit_id,),
                ) if native else scanner.RangeSelection(
                    "origin", "topic", "topic", commit_id, (commit_id,), order,
                ))
                calls = []

                class Review:
                    def scan_text_subject(self, raw, path, classifier, **context):
                        calls.append((path, raw, context))
                        return [scanner.Finding(
                            "PS-FINDING-CONTENT", "history-blob", path, 1, "fixture",
                        )]

                result = acquire(selection, Reader(objects), Review())
                self.assertIsInstance(result, tuple)
                history, coverage, findings = result
                self.assertEqual([row.locator for row in findings],
                                 ["file0", "file1", "file2", "fileZ"])
                self.assertEqual([row[0] for row in calls],
                                 ["file0", "file1", "file2", "fileZ"])
                for (path, value), (_, raw, context) in zip(pairs, calls):
                    self.assertEqual(raw, objects[value][1])
                    self.assertEqual(context["commit_oid"], commit_id)
                    self.assertEqual(context["raw_path"], path)
                    self.assertEqual(context["blob_oid"], value)
                    self.assertEqual(context["git_mode"], "100644")
                expected_subjects = tuple(sorted((commit_id, path, value)
                                                 for path, value in pairs))
                self.assertEqual(len(history.subjects), len(expected_subjects))
                self.assertEqual(history.subject_set,
                                 scanner._subject_set_digest(expected_subjects))
                self.assertEqual(history.text_blobs, 3)
                self.assertEqual(history.binary_blobs, 0)
                self.assertEqual(history.blob_bytes,
                                 sum(len(objects[value][1]) for value in blobs))
                expected_count = 5 if native else 1
                self.assertEqual(coverage.expected_count, expected_count)
                self.assertEqual(coverage.scanned_count, expected_count)
                failed = acquire(selection, Reader(objects, "content"), Review())
                self.assertIsInstance(failed, scanner.Refusal)

    def test_final_detector_and_proof_must_finish_before_deadline(self):
        from types import SimpleNamespace
        for phase in ("detector", "proof"):
            for completed_at in (0.999, 1.0, 1.001):
                with self.subTest(phase=phase, completed_at=completed_at):
                    selection, objects, _ = fixture(count=1)
                    clock = [0.0]
                    target = ("_binary_content_hits" if phase == "detector"
                              else "_path_set_digest")
                    original = getattr(scanner, target)
                    def finish(*args, **kwargs):
                        result = original(*args, **kwargs)
                        clock[0] = completed_at
                        return result
                    async def run():
                        with mock.patch.object(
                            scanner.asyncio, "get_running_loop",
                            return_value=SimpleNamespace(time=lambda: clock[0]),
                        ), mock.patch.object(scanner, target, side_effect=finish):
                            return await scanner._acquire_history(
                                selection, Reader(objects), lambda _line: [],
                                scanner.CoverageRecorder(selection.object_oids), 1.0,
                            )
                    result = asyncio.run(run())
                    if completed_at < 1.0:
                        self.assertIsInstance(result, tuple)
                    else:
                        self.assertIsInstance(result, scanner.Refusal)
                        self.assertEqual(result.failure_id, "PS-MSG-READ-TIMEOUT")

    def test_total_history_subjects_are_not_a_retained_row_budget(self):
        selection, objects, _ = fixture(repeated=True)
        with mock.patch.object(scanner, "_MAX_SUBJECTS", 2, create=True):
            result = acquire(selection, Reader(objects))
        self.assertNotIsInstance(result, scanner.Refusal)
        history, coverage, findings = result
        root = selection.roots[0]
        expected = tuple(sorted(
            (root, item.name, item.oid)
            for item in scanner._parse_tree(objects[root][1], selection.object_format)
        ))
        self.assertEqual(len(history.subjects), len(expected))
        self.assertEqual(history.subject_set, scanner._subject_set_digest(expected))
        self.assertEqual(coverage.scanned_count, len(selection.object_oids))
        self.assertFalse(findings)

    def test_multiple_commit_owners_preserve_binary_path_order_and_identity(self):
        selection, objects, _ = fixture()
        blob = selection.object_oids[-1]
        paths = (b'a', b'x-\x7f', b'x-\xff')
        # Embed normalized Git tree rows directly; Windows need not create
        # filenames whose raw Git path bytes cannot be represented locally.
        raw_tree = b''.join(b'100644 '+name+b'\0'+bytes.fromhex(blob) for name in paths)
        tree = oid('tree', raw_tree)
        objects = {blob: objects[blob], tree: ('tree', raw_tree)}
        commits = []
        for i in range(17):
            raw = (f'tree {tree}\nauthor Fixture <fixture@example.test> 1 +0000\n'
                   f'committer Fixture <fixture@example.test> 1 +0000\n\nChange {i}\n').encode()
            commit = oid('commit', raw)
            objects[commit] = ('commit', raw)
            commits.append(commit)
        chosen = scanner.NativePushSelection(
            None, tuple(commits), (*commits, tree, blob), scanner._SHA1_OBJECT_FORMAT,
            tuple(commits),
        )
        with mock.patch.object(scanner, "_parse_tree", wraps=scanner._parse_tree) as parse:
            history, coverage, findings = acquire(chosen, Reader(objects))
        self.assertEqual(parse.call_count, 1)
        subjects = tuple(sorted((owner, path, blob) for owner in commits for path in paths))
        self.assertEqual(len(history.subjects), len(subjects))
        self.assertEqual(history.subject_set, scanner._subject_set_digest(subjects))
        self.assertEqual(history.path_set, scanner._path_set_digest((blob, path) for path in paths))
        self.assertEqual(coverage.scanned_count, len(chosen.object_oids))
        self.assertFalse(findings)

    def test_tree_cache_capacity_controls_retention_not_coverage(self):
        selection, objects, _ = fixture(repeated=True)
        expected, _, _ = acquire(selection, Reader(objects))
        reader = Reader(objects)
        with mock.patch.object(scanner, "_TREE_CACHE_BYTES", 1):
            result = acquire(selection, reader)
        self.assertNotIsInstance(result, scanner.Refusal)
        history, coverage, findings = result
        self.assertEqual(history.subject_set, expected.subject_set)
        self.assertEqual(history.path_set, expected.path_set)
        self.assertEqual(coverage.scanned_count, len(selection.object_oids))
        self.assertEqual(reader.calls[selection.roots[0]], 2)
        self.assertFalse(findings)

    def test_storage_error_cannot_produce_coverage(self):
        selection, objects, _ = fixture()
        with mock.patch.object(scanner._HistoryIndex, "seal",
                               side_effect=scanner.sqlite3.OperationalError("fixture")):
            result = acquire(selection, Reader(objects))
        self.assertIsInstance(result, scanner.Refusal)
        self.assertEqual(result.reason, "coverage-storage")

    def test_blob_count_boundary_remains_enforced(self):
        selection, objects, _ = fixture()
        for cap, accepted in ((3, True), (2, False)):
            with self.subTest(cap=cap), mock.patch.object(
                scanner, "_MAX_BLOBS", cap
            ):
                result = acquire(selection, Reader(objects))
                self.assertEqual(isinstance(result, tuple), accepted)
                if not accepted:
                    self.assertEqual(result.failure_id, "PS-MSG-LIMIT")

    def test_history_volume_is_not_a_retained_payload_budget(self):
        # Exceed the former 512 MiB cache cap without holding that history.
        # Run real acquisition, identity, line and content checks; the reader
        # generates immutable objects lazily instead of retaining the corpus.
        size = 16 * 1024 * 1024
        count = 33
        specs = {}
        for index in range(count):
            chunk = bytes([index]) + b"\0" * 1022 + b"\n"
            digest = hashlib.sha1()
            digest.update(f"blob {size}\0".encode())
            for _ in range(size // len(chunk)):
                digest.update(chunk)
            specs[digest.hexdigest()] = chunk
        tree = b"".join(b"100644 " + f"file{i:03}".encode() + b"\0"
                        + bytes.fromhex(value) for i, value in enumerate(specs))
        tree_id = oid("tree", tree)
        selection = scanner.NativePushSelection(
            None, (), (tree_id, *specs), scanner._SHA1_OBJECT_FORMAT, (tree_id,),
        )

        class LazyReader:
            reads = 0
            async def read(self, value, expected_type=None, *, scan_deadline):
                self.reads += 1
                kind = "tree" if value == tree_id else "blob"
                raw = tree if kind == "tree" else specs[value] * (size // 1024)
                return scanner.ObjectReadSuccess(value, value, kind, raw)

        reader = LazyReader()
        result = acquire(selection, reader)
        self.assertIsInstance(result, tuple)
        self.assertEqual(result[0].blob_bytes, count * size)
        self.assertEqual(result[0].binary_blobs, count)
        self.assertEqual(result[1].scanned_count, count + 1)
        self.assertEqual(reader.reads, count * 2 + 1)


def test_interrupted_history_retries_from_fresh_reader_and_proof(tmp_path, monkeypatch):
    """An interrupted scan contributes no evidence to a complete, current retry."""
    monkeypatch.chdir(tmp_path)

    def git(*args, data=None):
        return subprocess.run(
            ("git", *args), input=data, capture_output=True, check=True, timeout=15,
        ).stdout.strip()

    git("init", "--quiet", "--template=", "--object-format=sha1")
    chosen, objects, blobs = fixture(count=2)
    tree = chosen.roots[0]
    commit_raw = (
        f"tree {tree}\nauthor Fixture <fixture@example.test> 1 +0000\n"
        "committer Fixture <fixture@example.test> 1 +0000\n\nFixture commit\n"
    ).encode("ascii")
    commit = oid("commit", commit_raw)
    objects[commit] = ("commit", commit_raw)
    for object_id, (kind, raw) in objects.items():
        assert git("hash-object", "-w", "-t", kind, "--stdin", data=raw) == object_id.encode()

    git("update-ref", "HEAD", commit)
    selection = scanner.RangeSelection(
        "origin", "refs/heads/main", "HEAD", commit, (commit,), (commit, tree, *blobs),
    )
    binary_scan = scanner._binary_content_hits
    scanned_paths = []

    def record_binary_scan(raw, path, find_paths, **options):
        findings = binary_scan(raw, path, find_paths, **options)
        scanned_paths.append(path)
        return findings

    monkeypatch.setattr(scanner, "_binary_content_hits", record_binary_scan)

    async def exercise():
        blocked = asyncio.Event()
        proceed = asyncio.Event()

        class ReaderWithBarrier(scanner._AsyncGitObjectReader):
            def __init__(self, *, interrupt=False):
                super().__init__()
                self.interrupt = interrupt
                self.requests = []

            async def read(
                self, value, expected_type=None, *, scan_deadline,
                blob_index_format=None, raw_stage=None, tree_index=None,
            ):
                self.requests.append(value)
                if self.interrupt and value == blobs[1] and self.requests.count(value) == 2:
                    blocked.set()
                    await proceed.wait()
                return await super().read(
                    value, expected_type, scan_deadline=scan_deadline,
                    blob_index_format=blob_index_format, raw_stage=raw_stage,
                    tree_index=tree_index,
                )

        async def scan(reader):
            return await scanner._scan_selected_history_async(
                selection, lambda _line: [], wall_deadline=time.monotonic() + 30,
                reader_factory=lambda: reader,
            )

        first = ReaderWithBarrier(interrupt=True)
        task = asyncio.create_task(scan(first))
        try:
            await asyncio.wait_for(blocked.wait(), 10)
            assert scanned_paths == ["file0"]
            task.cancel()
            interrupted = await task
        finally:
            if not task.done():
                task.cancel()
            proceed.set()
            await asyncio.gather(task, return_exceptions=True)
        assert interrupted.kind == "refusal"
        assert interrupted.refusal.reason == "cancelled"
        assert interrupted.history is interrupted.coverage is None
        assert interrupted.reap_certificate.complete
        assert first.state is scanner.ReaderState.REAPED
        assert first.process.returncode is not None
        stdout, stderr, status = scanner._format_outcome(interrupted)
        assert (stdout, status) == ("", 2)
        assert "receipt" not in stderr

        scanned_paths.clear()
        retry_reader = ReaderWithBarrier()
        retry = await scan(retry_reader)
        assert retry.kind == "clean"
        assert retry.reap_certificate.complete
        assert retry.reap_certificate.session_id != interrupted.reap_certificate.session_id
        assert scanned_paths == ["file0", "file1"]
        assert retry_reader.requests == [commit, tree, *blobs, *blobs]
        assert retry.coverage.scanned_message_oids == (commit,)
        clean_receipt = scanner._format_outcome(retry)
        assert clean_receipt[2] == 0 and "receipt=v3" in clean_receipt[0]

        oracle_reader = ReaderWithBarrier()
        oracle = await scan(oracle_reader)
        assert oracle.kind == "clean"
        assert retry.history == oracle.history
        assert retry.coverage == oracle.coverage
        assert clean_receipt == scanner._format_outcome(oracle)

        new_tip = git("hash-object", "-w", "-t", "commit", "--stdin",
                      data=commit_raw.replace(b"Fixture commit", b"New fixture commit")).decode()
        git("update-ref", "HEAD", new_tip, commit)
        drift_reader = ReaderWithBarrier()
        drift = await scan(drift_reader)
        assert drift.kind == "refusal"
        assert drift.refusal.failure_id == "PS-MSG-TIP-CHANGED"
        assert drift.history is drift.coverage is None
        assert drift_reader.requests == retry_reader.requests
        assert scanner._format_outcome(drift)[0] == ""

    asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()

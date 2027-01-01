"""Contract for a deliberately requested, non-sending range receipt. All Git data is inert."""
from __future__ import annotations

from asyncio import CancelledError
import contextlib
import copy
import dataclasses
import json
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

# Keep native FFI modules stable across the loader's temporary sys.modules map.
if os.name == "nt":
    import ctypes.wintypes

ROOT = Path(__file__).resolve().parents[1]
SCANNER = ROOT / "scripts" / "universal-hooks" / "scripts" / "check-publication-safety.py"
OWNER = ROOT / "scripts" / "private_object_namespace.py"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {name: mod}):
        spec.loader.exec_module(mod)
    return mod


def git(directory, *args):
    return subprocess.run(
        ["git", "-C", str(directory), "-c", "user.name=Fixture", "-c",
         "user.email=fixture@example.invalid", *args],
        capture_output=True, text=True, check=True,
    ).stdout.strip()


def private_root(parent):
    # An ordinary temporary directory can inherit a group as its owner.
    path = Path(parent) / "case"
    owner = load("_private_test_workspace", OWNER)
    with owner.publication_private_namespace(path):
        pass
    return path


class TestPrivateHistoryReceipt(unittest.TestCase):
    def setUp(self):
        self.scanner = load("_private_history_scanner", SCANNER)

    def test_final_reviewed_range_only_exact_pairs_and_no_public_details(self):
        with tempfile.TemporaryDirectory() as td:
            root = private_root(td)
            repo = root / "repo"
            repo.mkdir()
            home = root / "home"
            home.mkdir()
            env = {"HOME": str(home), "USERPROFILE": str(home),
                   "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
            with mock.patch.dict(os.environ, env), contextlib.chdir(repo):
                git(repo, "init", "-q", "-b", "candidate")
                (repo / "seed.txt").write_text("plain\n", encoding="ascii")
                git(repo, "add", ".")
                git(repo, "commit", "-qm", "seed")
                base = git(repo, "rev-parse", "HEAD")
                git(repo, "branch", "main")
                git(repo, "clone", "-q", "--bare", str(repo), str(root / "receiver.git"))
                git(repo, "remote", "add", "origin", str(root / "receiver.git"))
                (repo / "approved-demo.txt").write_text("inert review subject", encoding="ascii")
                (repo / "remaining-demo.txt").write_text("another inert review subject", encoding="ascii")
                git(repo, "add", "approved-demo.txt", "remaining-demo.txt")
                for directory in ("one", "two"):
                    (repo / directory).mkdir()
                    (repo / directory / ".env").write_text("inert A\n", encoding="ascii")
                git(repo, "add", "-f", "one/.env", "two/.env")
                git(repo, "commit", "-qm", "two names")
                first = git(repo, "rev-parse", "HEAD:one/.env")
                (repo / "one" / ".env").write_text("inert B\n", encoding="ascii")
                git(repo, "add", "-f", "one/.env")
                git(repo, "commit", "-qm", "another blob")
                second = git(repo, "rev-parse", "HEAD:one/.env")
                head = git(repo, "rev-parse", "HEAD")
                argv = ["--range", "origin", "main", "--range-source", "candidate"]
                def run(argv):
                    out, err = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        code = self.scanner.main(argv)
                    return code, out.getvalue(), err.getvalue()
                baseline = run(argv)
                self.assertEqual(baseline[0], 1, baseline)
                # Only optional delivery runs after the ordinary result is emitted.
                request = argv + ["--private-history-receipt", str(root), str(repo), head, base, "3" * 32]
                with mock.patch.object(self.scanner, "_save_private_history_receipt",
                                       side_effect=KeyboardInterrupt) as interrupted_save:
                    after_verdict = run(request)
                    interrupted_save.assert_called_once()
                    self.assertEqual(after_verdict, baseline)
                self.assertFalse((root / ".orche-private-history").exists())
                with mock.patch.object(self.scanner._PrivateHistoryReceipt, "observe",
                                       side_effect=MemoryError) as failed_capture:
                    self.assertEqual(run(request), baseline)
                    failed_capture.assert_called_once()
                self.assertFalse((root / ".orche-private-history").exists())
                with mock.patch.object(self.scanner, "_scan_range", side_effect=KeyboardInterrupt):
                    before_verdict = run(argv)
                    self.assertEqual(before_verdict[0], 2)
                    self.assertEqual(run(request), before_verdict)
                nonce = "1" * 32
                with mock.patch.object(self.scanner, "_save_private_history_receipt",
                                       wraps=self.scanner._save_private_history_receipt) as save:
                    got = run(argv + ["--private-history-receipt", str(root), str(repo), head, base, nonce])
                    self.assertEqual(got, baseline)
                    save.assert_called_once()
                    receipt = save.call_args.args[0]
                    def receive(request=nonce, source="candidate"):
                        return self.scanner.read_private_reviewed_range(
                            root, repo, head, base, request, remote="origin", destination="main", source=source)
                    self.assertEqual(receive(), receipt)
                    self.assertIsNone(receive(request="f" * 32))
                    self.assertIsNone(receive(source="HEAD"))
                    self.assertIsNone(receive(request="../out"))
                    result_path = root / ".orche-private-history" / (nonce + ".json")
                    self.assertIs(type(receipt["readerExitCode"]), int)
                    for forbidden in ("one/.env", "inert A", str(repo), "detector", "region", "ruleId"):
                        self.assertNotIn(forbidden, result_path.read_text(encoding="ascii"))
                    digest = lambda path: hashlib.sha256(path.encode("ascii")).hexdigest()
                    self.assertEqual(receipt["requestId"], nonce)
                    self.assertFalse(receipt["publicationAuthority"])
                    self.assertEqual(receipt["scope"]["sourceOid"], head)
                    self.assertEqual(receipt["scope"]["destinationOid"], base)
                    self.assertEqual({(r["blobOid"], r["pathSha256"], r["class"], r["decision"])
                                      for r in receipt["rows"]},
                                     {(first, digest("one/.env"), "file-name", "unresolved"),
                                      (first, digest("two/.env"), "file-name", "unresolved"),
                                      (second, digest("one/.env"), "file-name", "unresolved")})
                    self.assertTrue(all(set(r) == {"blobOid", "pathSha256", "class", "decision"}
                                        for r in receipt["rows"]))
                    save.reset_mock()
                    self.assertEqual(run(argv + ["--private-history-receipt", str(root), str(repo), base, base,
                                                  "2" * 32]), baseline)
                    save.assert_not_called()
                self.assertNotIn(first, got[1] + got[2])
                self.assertNotIn("one/.env", got[1] + got[2])
                # Exercise the actual per-owner post-review path using inert policy
                # outcomes. The production classifier and authority are never changed.
                from types import SimpleNamespace as Bag
                cap = self.scanner._PrivateHistoryReceipt()
                cap.source, cap.destination, cap.rows = head, base, {}
                seen = set()
                def settled(_raw, path, _finder, **scope):
                    seen.add(path)
                    if path != "remaining-demo.txt":
                        return []
                    return [self.scanner.Finding("PS-FINDING-CONTENT", "history-blob", path, 1, "fixture")]
                ordinary = self.scanner._scan_range("origin", "main", lambda _line: [], source_revision="candidate",
                    review_evaluation=Bag(scan_text_subject=settled), private_receipt=cap)
                self.assertEqual(ordinary.kind, "findings")
                self.assertTrue({"approved-demo.txt", "remaining-demo.txt"} <= seen)
                actual = {row[1] for row in cap.rows.values()}
                self.assertIn(digest("remaining-demo.txt"), actual)
                self.assertNotIn(digest("approved-demo.txt"), actual)

    def test_complete_capture_witness_is_private_and_requires_exact_material(self):
        import copy
        s = self.scanner
        with tempfile.TemporaryDirectory() as td:
            root = private_root(td)
            repo, home, receiver = root / "repo", root / "home", root / "receiver.git"
            repo.mkdir()
            home.mkdir()
            env = {"HOME": str(home), "USERPROFILE": str(home),
                   "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
            with mock.patch.dict(os.environ, env), contextlib.chdir(repo):
                git(repo, "init", "-q", "-b", "candidate")
                (repo / "seed.txt").write_text("safe fixture\n", encoding="ascii")
                git(repo, "add", ".")
                git(repo, "commit", "-qm", "seed")
                base = git(repo, "rev-parse", "HEAD")
                git(repo, "branch", "main")
                git(repo, "clone", "-q", "--bare", str(repo), str(receiver))
                git(repo, "remote", "add", "origin", str(receiver))
                lines = ["/".join(("C:", "Use" + "rs", f"inert-fixture-{i}", "sample.txt"))
                         for i in range(35)]
                (repo / "fixture.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
                (repo / "clean.bin").write_bytes(b"\0inert graphics")
                git(repo, "add", "fixture.txt", "clean.bin")
                git(repo, "commit", "-qm", "inert history")
                head = git(repo, "rev-parse", "HEAD")
                nonce = "9" * 32
                args = (root, repo, head, base, nonce)
                kwargs = dict(remote="origin", destination="main", source="candidate")
                with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                    prepared = s.prepare_private_history_capture(*args, **kwargs)
                    self.assertEqual(prepared["status"], "prepared")
                    self.assertFalse(prepared["publicationAuthority"])
                    material = prepared["material"]
                    witness = prepared["witness"]
                    self.assertEqual(len(material["packet"]["occurrences"]), 35)
                    self.assertEqual(witness["material"]["occurrences"], 35)
                    self.assertFalse(witness["publicationAuthority"])
                    self.assertEqual(witness["scope"]["sourceOid"], head)
                    self.assertEqual(witness["scope"]["destinationOid"], base)
                    self.assertEqual(witness["settlement"], "complete")
                    def receive(supplied=material, expected=args):
                        return s.read_private_history_capture(*expected, supplied, **kwargs)
                    actual = receive()
                    self.assertEqual(actual["status"], "identity-matched")
                    self.assertFalse(actual["publicationAuthority"])
                    self.assertEqual(actual["witness"], witness)
                    self.assertEqual(receive(None)["status"], "unavailable")
                    bad = copy.deepcopy(material)
                    bad["packet"]["packetId"] = "1" * 64
                    self.assertEqual(receive(bad)["status"], "unavailable")
                    bad = copy.deepcopy(material)
                    content = next(iter(bad["content"].values()))
                    content["rawBase64"] = "aW5lcnQ="
                    self.assertEqual(receive(bad)["status"], "unavailable")
                    bad = copy.deepcopy(material)
                    bad["content"].clear()
                    self.assertEqual(receive(bad)["status"], "unavailable")
                    bad = copy.deepcopy(material)
                    bad["content"]["1" * 40] = next(iter(bad["content"].values()))
                    self.assertEqual(receive(bad)["status"], "unavailable")
                    bad = copy.deepcopy(material)
                    bad["unsupported"] = ["inert-incomplete-fixture"]
                    self.assertEqual(receive(bad)["status"], "unavailable")
                    self.assertEqual(receive(expected=(root, repo, base, base, nonce))["status"], "unavailable")
                    self.assertEqual(receive(expected=(root, repo, head, "1" * 40, nonce))["status"], "unavailable")
                    self.assertIsNone(s.read_private_reviewed_range(*args, **kwargs))
                    owner = load("_complete_capture_owner_validation", OWNER)
                    self.assertTrue(owner._valid_private_capture_witness(witness))
                    self.assertFalse(owner._valid_private_history_receipt(witness))
                    self.assertFalse(owner._valid_private_capture_witness(dict(witness, publicationAuthority=True)))
                    self.assertFalse(owner._valid_private_capture_witness(dict(witness, rawMaterial="inert")))
                    with mock.patch.object(s, "capture_history_review") as no_replay:
                        self.assertEqual(s.prepare_private_history_capture(*args, **kwargs)["status"], "unavailable")
                        no_replay.assert_not_called()
                    leaf = root / ".orche-private-history" / (nonce + ".json")
                    wire = leaf.read_bytes()
                    self.assertLessEqual(len(wire), 16384)
                    self.assertNotIn(b"rawBase64", wire)
                    self.assertNotIn(b"rawPathBase64", wire)
                    self.assertNotIn(b"fixture.txt", wire)
                    self.assertNotIn(lines[0].encode("ascii"), wire)
                    self.assertNotIn(str(repo).encode("ascii"), wire)
                    # Advance only this inert local bare receiver, without a transfer.
                    tree = git(receiver, "rev-parse", base + "^{tree}")
                    newer = git(receiver, "commit-tree", tree, "-p", base, "-m", "receiver-only fixture")
                    git(receiver, "update-ref", "refs/heads/main", newer)
                    self.assertEqual(receive()["status"], "unavailable")
                self.assertEqual(out.getvalue(), "")
                self.assertEqual(err.getvalue(), "")

    def test_explicit_durable_capture_recovers_only_the_exact_owner_original(self):
        s = self.scanner
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, home, receiver = root / "repo", root / "home", root / "receiver.git"
            repo.mkdir()
            (home / ".agents" / "publication").mkdir(parents=True)
            env = {"HOME": str(home), "USERPROFILE": str(home),
                   "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
            with mock.patch.dict(os.environ, env), contextlib.chdir(repo):
                git(repo, "init", "-q", "-b", "candidate")
                git(repo, "commit", "--allow-empty", "-qm", "seed")
                base = git(repo, "rev-parse", "HEAD")
                git(repo, "branch", "main")
                git(repo, "clone", "-q", "--bare", str(repo), str(receiver))
                git(repo, "remote", "add", "origin", str(receiver))
                inert = "/".join(("C:", "Use" + "rs", "inert-custody", "sample.txt"))
                (repo / "fixture.txt").write_text(inert + "\n", encoding="ascii")
                git(repo, "add", "fixture.txt")
                git(repo, "commit", "-qm", "inert fixture only")
                head = git(repo, "rev-parse", "HEAD")
                nonce = "a" * 32
                args = root, repo, head, base, nonce
                refs = dict(remote="origin", destination="main", source="candidate")
                directory = root / ".orche-private-history"
                leaf, original = directory / (nonce + ".json"), directory / (nonce + ".original.json")
                with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                    prepared = s.prepare_private_history_capture(*args, durable_custody=True, **refs)
                    self.assertEqual(prepared["status"], "prepared", prepared.get("stage"))
                    self.assertFalse(prepared["publicationAuthority"])
                    witness = prepared["witness"]
                    material = prepared["material"]
                    self.assertEqual(set(directory.iterdir()), {leaf, original})
                    self.assertLessEqual(leaf.stat().st_size, 16384)
                    self.assertNotIn(b"rawBase64", leaf.read_bytes())
                    self.assertNotIn(b"rawPathBase64", leaf.read_bytes())
                    self.assertTrue(original.is_file())
                    owner = load("_durable_capture_owner", OWNER)
                    self.assertTrue(owner._valid_private_capture_witness(witness))
                    if os.name == "nt":
                        owner.WindowsPrivateObjectOwnerV1.verify_existing(original, directory=False)
                    else:
                        self.assertEqual(original.stat().st_mode & 0o777, 0o600)
                    # The old reader neither accepts nor discloses the companion.
                    self.assertEqual(s.read_private_history_capture(*args, material, **refs)["status"], "unavailable")
                    self.assertIsNone(s.read_private_reviewed_range(*args, **refs))
                    def recover(expected=args):
                        return s.recover_private_history_custody(*expected, **refs)
                    with mock.patch.object(s, "capture_history_review") as no_replay:
                        custody = recover()
                        self.assertIsInstance(custody, s.PrivateReviewCustody)
                        self.assertEqual(custody.material, material)
                        self.assertNotIn("rawBase64", repr(custody))
                        self.assertIsNone(recover((root, repo, head, base, "b" * 32)))
                        self.assertEqual(s.prepare_private_history_capture(*args, durable_custody=True, **refs)["status"], "unavailable")
                        no_replay.assert_not_called()
                    self.assertEqual(s.read_private_history_capture(*args, material, durable_custody=True, **refs)["status"], "identity-matched")
                    # The existing in-process preview uses that same recovered original;
                    # these callback bytes and references belong only to the inert fixture.
                    def receive(supplied):
                        self.assertEqual(supplied, material)
                        packet = supplied["packet"]
                        decisions = [dict(id=row["id"], verdict="approve", reason="synthetic fixture")
                                     for row in packet["occurrences"]]
                        return (json.dumps(dict(packetId=packet["packetId"], decisions=decisions,
                                                removalCondition="fixture expires")).encode(),
                                "inert-fixture-run", "inert-fixture-artifact")
                    self.assertEqual(s.preview_private_history_review(
                        *args, custody=custody, receive=receive, durable_custody=True, **refs),
                        dict(status="preview", effect="not-applied", publicationAuthority=False,
                             occurrences=1, rejected=0))
                    wire = original.read_bytes()
                    tampered = json.loads(wire)
                    next(iter(tampered["material"]["content"].values()))["rawBase64"] = "aW5lcnQ="
                    original.write_bytes(owner._receipt_wire(tampered))
                    self.assertIsNone(recover())
                    original.write_bytes(wire)
                    alias = root / "inert-original-alias"
                    os.link(original, alias)
                    try:
                        self.assertIsNone(recover())
                    finally:
                        alias.unlink()
                    # Loss of the companion does not let the durable route reuse a witness alone.
                    hidden = root / "inert-displaced-original"
                    original.rename(hidden)
                    try:
                        self.assertIsNone(recover())
                    finally:
                        hidden.rename(original)
                    self.assertIsNotNone(recover())
                    # A bounded write refusal and an unsettled new pair must never be receipts.
                    fresh = root / "bounded"
                    fresh.mkdir()
                    with mock.patch.object(owner, "_MAX_PRIVATE_ORIGINAL_BYTES", 1):
                        self.assertFalse(owner.write_private_capture_custody(fresh, repo, witness, material))
                        self.assertFalse((fresh / ".orche-private-history").exists())
                        self.assertIsNone(owner.read_private_capture_custody(root, repo, nonce, witness["scope"]))
                    if os.name == "nt":
                        with mock.patch.object(owner, "_verified_current_windows_owner", return_value=False):
                            self.assertIsNone(owner.read_private_capture_custody(root, repo, nonce, witness["scope"]))
                    if os.name == "nt":
                        wrong = root / "wrong-name"
                        with owner.publication_private_namespace(wrong):
                            parent = owner.WindowsPrivateObjectOwnerV1._open_verified_handle(
                                wrong, directory=True, share_delete=False)
                            try:
                                for name, typed in (
                                    ("b" * 32 + ".original.json", {}),
                                    ("b" * 32 + ".original.json", {"original_nonce": nonce}),
                                    ("b" * 32 + ".json", {"original_nonce": "b" * 32}),
                                ):
                                    with self.assertRaises(ValueError):
                                        owner._receipt_windows_file(parent, name, **typed)
                            finally:
                                owner._close_windows_handle(parent, "fixture parent")
                        self.assertEqual(list(wrong.iterdir()), [])
                    unsettled = root / "unsettled"
                    unsettled.mkdir()
                    old_write = owner._receipt_write_verified
                    def fail_original(stream, data):
                        if b"orche.private-history-original.v1" in data:
                            raise OSError("inert original write interrupted")
                        return old_write(stream, data)
                    with mock.patch.object(owner, "_receipt_write_verified", side_effect=fail_original):
                        self.assertFalse(owner.write_private_capture_custody(unsettled, repo, witness, material))
                    self.assertIsNone(owner.read_private_capture_custody(unsettled, repo, nonce, witness["scope"]))
                    # Only this inert local receiver changes; no capture or send follows.
                    tree = git(receiver, "rev-parse", base + "^{tree}")
                    newer = git(receiver, "commit-tree", tree, "-p", base, "-m", "receiver-only fixture")
                    git(receiver, "update-ref", "refs/heads/main", newer)
                    self.assertIsNone(recover())
                self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))

    def test_private_preview_binds_whole_mixed_range_and_never_replays(self):
        self._exercise_mixed_history(local_windows=False)

    @unittest.skipUnless(os.environ.get("ORCHE_TEST_DISPATCHER"), "requires the source-built native dispatcher")
    def test_private_local_windows_qualify_only_an_independently_received_result(self):
        self._exercise_mixed_history(local_windows=True)

    def _check_local_windows(self, resume, material, expected, sample):
        owner = load("_local_receiver", ROOT / "scripts" / "maintenance" / "private_review.py")
        wire, run, artifact = sample(material)
        full = json.loads(wire)
        packet_id = full["packetId"]
        dispatcher = Path(os.environ["ORCHE_TEST_DISPATCHER"])

        def window(original, start, stop):
            self.assertIs(original, material)
            return json.dumps(dict(full, decisions=full["decisions"][start:stop]))

        def accept(identity, assembled):
            self.assertEqual(identity, packet_id)
            self.assertEqual(json.loads(assembled), full)
            return assembled, run, artifact

        session = mock.Mock()
        session.admitted_local.return_value = True
        session.review_window.side_effect = window
        receiver = mock.Mock(side_effect=accept)

        def bind():
            return owner.local_review_receiver(self.scanner, dispatcher=dispatcher,
                                               session=session, receive_result=receiver)

        # The session may still hold the object passed to its first window.
        # A changed capture during a later admission must not cross that boundary.
        for interval, sent in (((12, 24), 1), ((0, 188), 16)):
            with self.subTest(drift_at=interval):
                def admit(identity, start, stop):
                    if (start, stop) == interval:
                        material["unsupported"].append("changed")
                    return True

                session.admitted_local.side_effect = admit
                callback = bind()
                try:
                    self.assertEqual(resume(callback)["stage"], "review")
                    self.assertEqual(session.review_window.call_count, sent)
                    receiver.assert_not_called()
                finally:
                    material["unsupported"].clear()
                    session.admitted_local.side_effect = None
                    session.review_window.reset_mock()
                    receiver.reset_mock()

        callback = bind()
        self.assertEqual(resume(callback), expected)
        self.assertEqual(resume(callback), expected)
        self.assertEqual(session.review_window.call_count, 16)
        with self.assertRaisesRegex(ValueError, "private-review-drift"):
            callback(copy.deepcopy(material))
        receiver.assert_called_once()
        session.review_window.reset_mock()
        receiver.reset_mock()
        session.admitted_local.return_value = False
        self.assertEqual(resume(bind())["stage"], "review")
        session.review_window.assert_not_called()
        session.admitted_local.return_value = True
        for failure in (TimeoutError(), KeyboardInterrupt(), CancelledError(), SystemExit("private"), "{}", "trailing"):
            callback = bind()
            session.review_window.side_effect = [failure]
            self.assertEqual(resume(callback)["stage"], "review")
            self.assertEqual(resume(callback)["stage"], "review")
            session.review_window.assert_called_once()
            session.review_window.reset_mock()
        receiver.assert_not_called()
        session.review_window.side_effect = window
        session.admitted_local.side_effect = [True, False]
        callback = bind()
        self.assertEqual(resume(callback)["stage"], "review")
        session.review_window.assert_called_once()
        receiver.assert_not_called()
        session.admitted_local.side_effect = None
        self.assertEqual(resume(callback), expected)
        self.assertEqual([call.args[1] for call in session.review_window.call_args_list],
                         list(range(0, 188, 12)))
        receiver.assert_called_once()
        receiver.reset_mock()

        # Drift while the independent owner is returning a matching result
        # must leave an uncertain receipt, even if the input is later restored.
        def change_during_receipt(identity, assembled):
            material["unsupported"].append("changed")
            return accept(identity, assembled)

        receiver.side_effect = change_during_receipt
        callback = bind()
        try:
            first = resume(callback)
        finally:
            material["unsupported"].clear()
        with self.assertRaisesRegex(ValueError, "private-review-reconciliation-required"):
            callback(material)
        retry = resume(callback)
        self.assertEqual((first["stage"], retry["stage"]), ("review", "review"))
        receiver.assert_called_once()
        receiver.reset_mock()

        receiver.side_effect = lambda identity, assembled: (assembled + b" ", run, artifact)
        callback = bind()
        self.assertEqual(resume(callback)["stage"], "review")
        self.assertEqual(resume(callback)["stage"], "review")
        receiver.assert_called_once()

    def _exercise_mixed_history(self, *, local_windows):
        s = self.scanner
        with tempfile.TemporaryDirectory() as td:
            root = private_root(td)
            repo, home, receiver = root / "repo", root / "home", root / "receiver.git"
            repo.mkdir()
            (home / ".agents" / "publication").mkdir(parents=True)
            env = {"HOME": str(home), "USERPROFILE": str(home),
                   "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
            with mock.patch.dict(os.environ, env), contextlib.chdir(repo):
                git(repo, "init", "-q", "-b", "candidate")
                git(repo, "commit", "--allow-empty", "-qm", "seed")
                base = git(repo, "rev-parse", "HEAD")
                git(repo, "branch", "main")
                git(repo, "clone", "-q", "--bare", str(repo), str(receiver))
                git(repo, "remote", "add", "origin", str(receiver))
                lines = ["/".join(("C:", "Use" + "rs", f"inert-fixture-{i}", "sample.txt"))
                         for i in range(188)]
                (repo / "a.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
                binary = repo / "z.bin"
                binary.write_bytes(b"\0inert")
                git(repo, "add", ".")
                git(repo, "commit", "-qm", "mixed history")
                head = git(repo, "rev-parse", "HEAD")
                args = root, repo, head, base, "8" * 32
                refs = dict(remote="origin", destination="main", source="candidate")
                retained = []

                def receive(material):
                    retained.append(material)
                    packet = material["packet"]
                    decisions = [dict(id=row["id"], verdict="approve" if i < 135 else "reject",
                                      reason="synthetic fixture") for i, row in enumerate(packet["occurrences"])]
                    wire = json.dumps(dict(packetId=packet["packetId"], decisions=decisions,
                                           removalCondition="fixture expires")).encode()
                    return wire, "inert-run", "inert-artifact"

                with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                    custody = s.PrivateReviewCustody()
                    def resume(callback):
                        return s.preview_private_history_review(*args, receive=callback, custody=custody, **refs)

                    untouched = mock.Mock()
                    with mock.patch.object(s, "read_private_history_capture", side_effect=KeyboardInterrupt):
                        self.assertEqual(resume(untouched)["stage"], "before-review")
                    untouched.assert_not_called()
                    self.assertNotIn("rawBase64", repr(custody))
                    self.assertIsNotNone(custody.material)
                    with mock.patch.object(s, "capture_history_review") as no_replay:
                        result = resume(receive)
                        no_replay.assert_not_called()
                    self.assertEqual(result, dict(status="preview", effect="not-applied",
                                                  publicationAuthority=False, occurrences=188, rejected=53))
                    self.assertEqual(len(retained), 1)
                    self.assertEqual(len(retained[0]["content"]), 1)
                    if local_windows:
                        self._check_local_windows(resume, custody.material, result, receive)
                        self.assertFalse(any(home.rglob("*.json")))
                        self.assertEqual(out.getvalue(), "")
                        self.assertEqual(err.getvalue(), "")
                        return
                    self.assertFalse(any(home.rglob("*.json")))
                    def incomplete(material):
                        wire, run, reference = receive(material)
                        body = json.loads(wire)
                        body["decisions"].pop()
                        return json.dumps(body).encode(), run, reference
                    def interrupted(material):
                        raise KeyboardInterrupt
                    with mock.patch.object(s, "capture_history_review") as no_replay:
                        self.assertEqual(resume(incomplete)["stage"], "preview")
                        self.assertEqual(resume(interrupted)["stage"], "review")
                        self.assertEqual(resume(receive), result)
                        def advance(material):
                            git(repo, "commit", "--allow-empty", "-qm", "changed source")
                            return receive(material)
                        self.assertEqual(resume(advance)["stage"], "after-review")
                        self.assertEqual(resume(untouched)["stage"], "before-review")
                        untouched.assert_not_called()
                        no_replay.assert_not_called()
                    # The ordinary display filled on a.txt. A later binary finding
                    # must still prevent review, without printing its contents.
                    binary.write_bytes(b"\0" + lines[0].encode("ascii") + b"\0")
                    git(repo, "commit", "-qam", "unsupported binary")
                    other = private_root(root)
                    blocked = s.preview_private_history_review(
                        other, repo, git(repo, "rev-parse", "HEAD"), base, "7" * 32,
                        custody=s.PrivateReviewCustody(), receive=untouched, **refs)
                    self.assertEqual(blocked, dict(status="unavailable", publicationAuthority=False,
                                                   stage="binary-finding"))
                    untouched.assert_not_called()
                self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))

    def test_optional_preflight_cannot_consume_the_ordinary_scan_budget(self):
        from types import SimpleNamespace as Bag
        s = self.scanner
        moments = []
        now = [0]
        def slow(*_args):
            moments.append("preflight")
            now[0] += 100
            return None
        original_budget = s._new_scan_budget
        def budget(*args, **kwargs):
            moments.append(("ordinary-budget", now[0]))
            return original_budget(*args, **kwargs)
        outcome = s.ScanOutcome("up-to-date", "range")
        cmd = ["--range", "origin", "main", "--range-source", "HEAD", "--private-history-receipt",
               ".", ".", "a" * 40, "b" * 40, "c" * 32]
        with contextlib.ExitStack() as stack:
            for obj, name, replacement in (
                    (s._PrivateHistoryReceipt, "begin", slow), (s, "_new_scan_budget", budget),
                    (s, "_repo_root", lambda: Path.cwd()), (s, "_path_finder", lambda *_: None),
                    (s, "_prepare_review_evaluation", lambda *_: (Bag(read=Bag(usable_records=())), [])), (s, "_scan_range", lambda *a, **kw: outcome)):
                stack.enter_context(mock.patch.object(obj, name, replacement))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            self.assertEqual(s.main(cmd), 3)
        self.assertEqual(moments, ["preflight", ("ordinary-budget", 100)])

    def test_workspace_must_be_explicit_local_and_outside_repositories(self):
        owner = load("_private_history_workspace", OWNER)
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            repo = base / "repo"
            repo.mkdir()
            (repo / ".git").mkdir()
            self.assertFalse(owner._history_receipt_workspace(Path("."), repo))
            self.assertFalse(owner._history_receipt_workspace(repo, repo))
            self.assertFalse(owner._history_receipt_workspace(repo, base / "different"))
            if os.name == "nt":
                with mock.patch.object(owner, "_verified_current_windows_owner", return_value=False):
                    self.assertFalse(owner._history_receipt_workspace(base, repo))
            self.assertFalse((base / ".orche-private-history").exists())

    def test_unsettled_or_partial_or_drifted_evidence_is_not_a_receipt(self):
        from types import SimpleNamespace as Bag
        s = self.scanner
        oid, old, digest = "a" * 40, "b" * 40, "f" * 64
        r = s.Finding("PS-FINDING-CONTENT", "history-blob", "opaque", 1, "fixture")
        cap = s._PrivateHistoryReceipt()
        cap.workspace, cap.nonce = Path.cwd(), "a" * 32
        cap.source, cap.destination = oid, old
        cap.repository, cap.rows = {"status": "captured", "repository": {}}, {}
        cap.observe([r], oid, b"ordinary")
        coverage = s.CoverageProof(*([(oid,)] * 4), *([((oid, 1),)] * 4), 1, 1, 1, 1, digest)
        selection = s.RangeSelection("origin", "main", "candidate", oid, (oid,),
                                     destination_oid=old, destination_endpoint_sha256=digest)
        hist = Bag(commit_ids=(oid,), commit_set=digest, object_set=digest, subject_set=digest, path_set=digest)
        child = Bag(complete=True, returncode=0)
        outcome = s.ScanOutcome("findings", "range", findings=(r,), selection=selection,
                                coverage=coverage, history=hist, reap_certificate=child)
        read = Bag(snapshot={"status": "captured"}, snapshot_id=digest, issues=())
        policy = Bag(resolve_trusted_origin=lambda: None, read_policy_snapshot=lambda *_: read,
                     repository_digest=lambda _: digest)
        evaluation = Bag(policy=policy, read=read)
        budget = Bag(remaining=lambda: 9)
        with mock.patch.object(s, "_capture_review_repository", return_value=(cap.repository, ())), \
                mock.patch.object(cap, "_selection_current", return_value=True), \
                mock.patch.object(s, "_save_private_history_receipt") as save:
            cap.finish(outcome, evaluation, Path.cwd(), budget)
            save.assert_called_once()
            save.reset_mock()
            for changes in ({"kind":"clean"}, {"kind":"refusal"}, {"coverage":None},
                            {"reap_certificate":Bag(complete=False)}, {"history":None},
                            {"selection":dataclasses.replace(selection, tip=old)},
                            {"findings":(r,) * s._MAX_FINDINGS},
                            {"findings":(dataclasses.replace(r),)}):
                with self.subTest(changes=tuple(changes)):
                    cap.finish(dataclasses.replace(outcome, **changes), evaluation, Path.cwd(), budget)
                    save.assert_not_called()
            cap.finish(outcome, evaluation, Path.cwd(), Bag(remaining=lambda: 0))
            save.assert_not_called()
            with mock.patch.object(cap, "_selection_current", return_value=False):
                cap.finish(outcome, evaluation, Path.cwd(), budget)
                save.assert_not_called()
            with mock.patch.object(policy, "read_policy_snapshot", return_value=Bag(snapshot=read.snapshot,
                    snapshot_id="0" * 64, issues=())):
                cap.finish(outcome, evaluation, Path.cwd(), budget)
                save.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "native Windows creation descriptor")
    def test_private_creation_explicitly_owns_objects_as_the_sole_trustee(self):
        # A successful create with a user-default token can hide a missing owner.
        owner = load("_private_history_creation", OWNER)
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        free = ctypes.WinDLL("kernel32", use_last_error=True).LocalFree
        free.argtypes = [ctypes.c_void_p]
        sid, acl, ace = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        defaulted, present = ctypes.wintypes.BOOL(), ctypes.wintypes.BOOL()
        descriptor, _ = owner.WindowsPrivateObjectOwnerV1.current_user_security_descriptor()
        try:
            self.assertTrue(adv.GetSecurityDescriptorOwner(
                descriptor, ctypes.byref(sid), ctypes.byref(defaulted)))
            self.assertTrue(sid)
            self.assertFalse(defaulted.value)
            self.assertTrue(adv.GetSecurityDescriptorDacl(
                descriptor, ctypes.byref(present), ctypes.byref(acl), ctypes.byref(defaulted)))
            self.assertTrue(present.value and acl)
            self.assertTrue(adv.GetAce(acl, 0, ctypes.byref(ace)))
            # ACCESS_ALLOWED_ACE starts with a four-byte header and four-byte mask.
            self.assertTrue(adv.EqualSid(sid, ctypes.c_void_p(ace.value + 8)))
        finally:
            free(descriptor)

    @unittest.skipUnless(os.name == "nt", "Windows receipt namespace")
    def test_empty_private_slot_requires_its_own_owner_check(self):
        owner = load("_private_history_slot", OWNER)
        with tempfile.TemporaryDirectory() as td:
            root = private_root(td)
            directory = root / ".orche-private-history"
            with owner.publication_private_namespace(directory):
                pass
            # Simulate a valid outer owner and a different inner owner.
            with mock.patch.object(owner, "_verified_current_windows_owner",
                                   side_effect=[True, False]):
                self.assertFalse(owner.private_capture_slot_available(root, ROOT))
            self.assertEqual(list(directory.iterdir()), [])

    def test_fresh_private_slot_and_owner_does_not_replace_a_receipt(self):
        owner = load("_private_history_namespace", OWNER)
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td) / "dedicated"
            nonce = "a" * 32
            def store(request):
                return owner._write_private_publication_receipt(
                    directory, request, b'{"synthetic":true}\n',
                )
            self.assertTrue(store(nonce))
            leaf = directory / (nonce + ".json")
            self.assertEqual(leaf.read_bytes(), b'{"synthetic":true}\n')
            if os.name == "nt":
                owner.WindowsPrivateObjectOwnerV1.verify_existing(leaf, directory=False)
            else:
                self.assertEqual(leaf.stat().st_mode & 0o777, 0o600)
            self.assertEqual(owner._receipt_read_bytes(directory, nonce), b'{"synthetic":true}\n')
            self.assertIsNone(owner._receipt_read_bytes(directory, "../wrong"))
            self.assertFalse(store(nonce))
            self.assertFalse(store("b" * 32))
            self.assertFalse((directory / ("b" * 32 + ".json")).exists())
            self.assertEqual(list(directory.iterdir()), [leaf])


    def test_effect_unknown_only_reconciles_after_fresh_qualified_owner_read(self):
        owner = load("_private_history_reconcile", OWNER)
        nonce, sha, oid = "8" * 32, "e" * 64, "7" * 40
        scope = {k: sha for k in ("repositorySha256", "endpointSha256", "policySha256", "sourceRefSha256",
                 "destinationRefSha256", "remoteSha256", "coverageSha256", "commitSetSha256", "objectSetSha256",
                 "subjectSetSha256", "pathSetSha256")}
        scope.update(sourceOid=oid, destinationOid="6" * 40)
        receipt = {"schema": "orche.private-reviewed-history.v1", "publicationAuthority": False,
                   "requestId": nonce, "scope": scope, "settlement": "complete", "readerExitCode": 0,
                   "rows": [{"blobOid": oid, "pathSha256": sha, "class": "file-name", "decision": "unresolved"}]}
        with tempfile.TemporaryDirectory() as td:
            root = private_root(td)
            repo = root / "repo"
            repo.mkdir()
            def receive(rid=nonce, current=scope):
                return owner.read_private_history_receipt(root, repo, rid, current)
            self.assertIsNone(receive())
            self.assertFalse((root / ".orche-private-history").exists())
            original = owner.publication_private_namespace
            @contextlib.contextmanager
            def failed_read_close(path, **kwargs):
                with original(path, **kwargs) as qualified:
                    yield qualified
                if kwargs.get("existing_only"):
                    raise OSError("inert independently reopened read lease did not settle")
            with mock.patch.object(owner, "publication_private_namespace", failed_read_close):
                self.assertFalse(owner.write_private_history_receipt(root, repo, receipt))
                self.assertTrue((root / ".orche-private-history" / (nonce + ".json")).exists())
                self.assertIsNone(receive())
            self.assertIsNone(receive("9" * 32))
            self.assertIsNone(receive(current=dict(scope, sourceOid="9" * 40)))
            self.assertIsNone(receive(current={}))
            self.assertEqual(receive(), receipt)
            self.assertFalse(owner.write_private_history_receipt(root, repo, receipt))
            with mock.patch.object(owner, "_receipt_read_bytes", return_value=b'{"unreviewed":true}'):
                self.assertIsNone(receive())

    @unittest.skipUnless(os.name == "posix" and hasattr(os, "mkfifo"), "native POSIX special-file fixture")
    def test_nonregular_private_receipt_is_unknown_without_waiting(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td) / "private"
            directory.mkdir(mode=0o700)
            nonce = "f" * 32
            os.mkfifo(directory / (nonce + ".json"), 0o600)
            # An ordinary read without nonblocking/type qualification would
            # hang on this FIFO. Isolate the regression so RED is bounded too.
            child = (
                "import pathlib,runpy,sys; "
                "owner=runpy.run_path(sys.argv[1]); "
                "result=owner['_receipt_read_bytes'](pathlib.Path(sys.argv[2]),sys.argv[3]); "
                "raise SystemExit(0 if result is None else 1)"
            )
            result = subprocess.run([sys.executable, "-I", "-B", "-c", child, str(OWNER),
                                     str(directory), nonce], capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))


    @unittest.skipUnless(os.name == "nt", "native Windows disposition and settlement")
    def test_failed_final_namespace_close_leaves_no_receivable_name(self):
        owner = load("_private_history_close_fault", OWNER)
        original = owner.publication_private_namespace
        @contextlib.contextmanager
        def fail_after_actual_close(path):
            with original(path) as root:
                yield root
            raise OSError("inert final close refusal")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "dedicated"
            nonce = "d" * 32
            with mock.patch.object(owner, "publication_private_namespace", fail_after_actual_close), \
                    mock.patch.object(owner, "_receipt_write_verified", wraps=owner._receipt_write_verified) as wrote:
                self.assertFalse(owner._write_private_publication_receipt(root, nonce, b"fixture"))
                wrote.assert_called_once()
            self.assertFalse((root / (nonce + ".json")).exists())
            self.assertIsNone(owner._receipt_read_bytes(root, nonce))


if __name__ == "__main__":
    unittest.main()

"""The reviewed Codex document installer can refresh one stock subclause."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import re
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from _module_loading_support import load_module

ROOT = Path(__file__).resolve().parents[1]
SHARED = Path("shared/AGENTS.shared.md")
ADAPTER = Path("src.codex/AGENTS.codex.md")
installer = load_module(ROOT / "scripts/production_installer.py", "rule_only_installer")


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ReviewedRules(unittest.TestCase):
    def test_residual_preview_requires_exact_insertions_and_receipted_stock(self):
        with tempfile.TemporaryDirectory() as folder:
            arena = Path(folder).resolve()
            home, source = arena / "home", arena / "previous"
            target = home / ".codex"
            target.mkdir(parents=True)
            (home / ".agents/skills").mkdir(parents=True)
            current = (ROOT / SHARED).read_text(encoding="utf-8")
            rule, = [line for line in current.splitlines() if line.startswith("  **QA/correction.** ")]
            old = "  **QA/correction.** Previous stock text."
            previous = current.replace(rule, old)
            codex = (ROOT / ADAPTER).read_text(encoding="utf-8")
            for relative, content in ((SHARED, previous), (ADAPTER, codex)):
                (source / relative).parent.mkdir(parents=True)
                (source / relative).write_bytes(content.encode())
            document = target / "AGENTS.md"
            pack, _ = installer._codex_instruction_pack(ROOT, document, previous, codex, prefer_global=False)
            configuration = installer._provider_configuration_module(ROOT)
            stock = configuration.block_digest(pack, "codex", installer._markdown_document_context)
            receipt = target / installer._PROVIDER_RECEIPT_NAME
            receipt.write_bytes(installer._provider_ownership_module(ROOT).encode_record(
                {}, "codex", "global", configs={".codex/AGENTS.md": {
                    "kind": "block", "blockKind": "codex", "sha256": stock}}))
            pos = pack[:pack.index(old)].count("\n") + 1
            inside = "\nLocal check — café.\n"
            prefix, suffix = "Local prefix.\r\n", "\nLocal appendix.\r\n"
            active = pack.replace(old, inside + rule).rstrip("\n")
            before = (prefix + active + suffix).encode()
            document.write_bytes(before)
            settings = {
                "schema": "orche.codex-residual.v1", "previousSourceRoot": str(source),
                "previousSharedSha256": digest(previous.encode()), "previousCodexSha256": digest(codex.encode()),
                "documentSha256": digest(before), "retainedLines": [pos, pos + 1],
                "reviewedRules": ["QA/correction"],
            }
            manifest = arena / "selection.json"

            def observe(apply=False, **changes):
                manifest.write_bytes(json.dumps({**settings, **changes}).encode())
                output = io.StringIO()
                with patch.object(installer, "_resolve_global_home", return_value=home), redirect_stdout(output):
                    self.assertEqual(installer._reviewed_codex_documents(
                        ROOT, manifest, "0" * 64 if apply else None, apply=apply), 0)
                self.assertNotIn("Local", output.getvalue())
                return json.loads(output.getvalue())

            inventory = {p: p.read_bytes() for p in home.rglob("*") if p.is_file()}
            preview = observe()
            retained = (prefix + inside + suffix).encode()
            self.assertEqual(preview["retainedSha256"], digest(retained))
            self.assertEqual(preview["retainedBytes"], len(retained))
            self.assertFalse(preview["authorizing"])
            with self.assertRaises(installer._InstallFailure) as omitted:
                observe(retainedLines=[pos])
            self.assertIn("context=reviewed-document-residual", installer._installer_failure_text(omitted.exception))
            for changes in ({"apply": True}, {"retainedLines": [True]},
                            {"retainedLines": [pos, pos]}, {"retainedLines": [pos + 1, pos]},
                            {"reviewedRules": []}, {"documentSha256": "0" * 64},
                            {"previousSharedSha256": "0" * 64}):
                with self.subTest(changes=changes), self.assertRaises(installer._InstallFailure):
                    observe(**changes)
            self.assertEqual({p: p.read_bytes() for p in home.rglob("*") if p.is_file()}, inventory)
            # A linked document can share its backing folder with a receipt
            # from another installation. Only the logical profile can attest it.
            receipt.rename(arena / "other-receipt")
            with self.assertRaises(installer._InstallFailure) as missing:
                observe()
            self.assertIn("context=reviewed-receipt-missing", installer._installer_failure_text(missing.exception))
            self.assertFalse(receipt.exists())
            unrelated = installer._provider_ownership_module(ROOT).encode_record(
                {".codex/contracts/ui-transition-continuity.md": "a" * 64}, "codex", "global")
            receipt.write_bytes(unrelated)
            with self.assertRaises(installer._InstallFailure) as unclaimed:
                observe()
            self.assertIn("context=reviewed-receipt-unclaimed", installer._installer_failure_text(unclaimed.exception))
            self.assertEqual(receipt.read_bytes(), unrelated)
            self.assertEqual(document.read_bytes(), before)
            wrong = installer._provider_ownership_module(ROOT).encode_record(
                {}, "codex", "global", configs={".codex/AGENTS.md": {
                    "kind": "block", "blockKind": "codex", "sha256": "0" * 64}})
            receipt.write_bytes(wrong)
            with self.assertRaisesRegex(installer._InstallFailure, "does not corroborate"):
                observe()
            self.assertEqual(receipt.read_bytes(), wrong)
            receipt.write_bytes(inventory[receipt])
            drift = before.replace(rule.encode(), b"  **QA/correction.** Unreviewed change.")
            document.write_bytes(drift)
            with self.assertRaisesRegex(installer._InstallFailure, "unverified stock amendment"):
                observe(documentSha256=digest(drift))
            self.assertEqual(document.read_bytes(), drift)

    def test_subclause_can_apply_without_adopting_or_touching_ui_and_receipts(self):
        self._exercise_reviewed_refresh(section=False)

    def test_stock_section_can_apply_only_into_an_exact_active_stock_gap(self):
        self._exercise_reviewed_refresh(section=True)

    def _exercise_reviewed_refresh(self, *, section):
        with tempfile.TemporaryDirectory() as folder:
            arena = Path(folder).resolve()
            home, source = arena / "home", arena / "previous"
            target = home / ".codex"
            skills = home / ".agents/skills"
            target.mkdir(parents=True)
            skills.mkdir(parents=True)
            current = (ROOT / SHARED).read_text(encoding="utf-8")
            if section:
                stock = re.search(r"(?m)^## Remote execution\n[\s\S]*?(?=^## Role index$)", current)
                self.assertIsNotNone(stock)
                old_line = "## Role index"
                new_line = stock.group() + old_line
                previous = current.replace(new_line, old_line, 1)
                selection = {"insertSection": "Remote execution"}
            else:
                old_line = "  **QA/correction.** Previous stock decision text."
                lines = [line for line in current.splitlines()
                         if line.startswith("  **QA/correction.** ")]
                self.assertEqual(len(lines), 1)
                new_line = lines[0]
                previous = current.replace(new_line, old_line, 1)
                selection = {"rule": "QA/correction"}
            codex = (ROOT / ADAPTER).read_text(encoding="utf-8")
            for relative, content in ((SHARED, previous), (ADAPTER, codex)):
                (source / relative).parent.mkdir(parents=True, exist_ok=True)
                (source / relative).write_bytes(content.encode("utf-8"))
            document = target / "AGENTS.md"
            pack, _ = installer._codex_instruction_pack(
                ROOT, document, previous, codex, prefer_global=False)
            if section:
                # Keep an unrelated live edit, the CRLF stock gap and look-alikes
                # outside the managed block and inside an inactive comment.
                live = pack.replace("## Common skills",
                                    "<!--\n## Role index\n-->\n\n"
                                    "Independent local guidance.\n\n## Common skills", 1)
                live = live.replace("\n", "\r\n")
                before = (live + "\r\n## Role index\r\n\r\nLocal appendix.\r\n").encode("utf-8")
                expected = before.replace(old_line.encode(), new_line.replace("\n", "\r\n").encode(), 1)
            else:
                before = ("Local preface.\r\n" + pack.replace(
                    old_line, "Independent local guidance.\r\n" + old_line, 1)
                    + "\r\nLocal appendix.\r\n").encode("utf-8")
                expected = before.replace(old_line.encode(), new_line.encode(), 1)
            document.write_bytes(before)
            stock = installer._provider_configuration_module(ROOT).block_digest(
                pack, "codex", installer._markdown_document_context)
            self.assertIsNotNone(stock)
            receipt = target / installer._PROVIDER_RECEIPT_NAME
            claim = {"kind": "block", "blockKind": "codex", "sha256": stock}
            receipt.write_bytes(installer._provider_ownership_module(ROOT).encode_record(
                {}, "codex", "global", configs={".codex/AGENTS.md": claim}))
            canonical_receipt = skills / installer._NONLEAD_RECEIPT_NAME
            canonical_receipt.write_bytes(b"unselected canonical receipt\n")
            ui_local = target / installer.UI_CONTINUITY_CONTRACT_TARGET
            ui_local.parent.mkdir()
            ui_local.write_bytes(b"unselected local UI instructions\r\n")
            ui_shared = home / ".agents" / installer.UI_CONTINUITY_CONTRACT_TARGET
            config = target / "config.toml"
            config.write_bytes(b"unselected configuration\n")
            untouched = {p: p.read_bytes() for p in (
                receipt, canonical_receipt, ui_local, config)}
            manifest = arena / "selection.json"
            manifest.write_text(json.dumps({
                "schema": "orche.codex-documents.v1",
                "previousSourceRoot": str(source),
                "previousSharedSha256": digest((source / SHARED).read_bytes()),
                "previousCodexSha256": digest((source / ADAPTER).read_bytes()),
                **selection, "adoptCanonicalUi": False,
            }), encoding="utf-8")

            def observe(apply=False, token=None):
                output = io.StringIO()
                with patch.object(installer, "_resolve_global_home", return_value=home):
                    with redirect_stdout(output):
                        self.assertEqual(installer._reviewed_codex_documents(
                            ROOT, manifest, token, apply=apply), 0, output.getvalue())
                return json.loads(output.getvalue())

            original_inventory = set(home.rglob("*"))
            if not section:
                archived_rule = before.replace(old_line.encode(),
                                               b"<!--\n" + old_line.encode() + b"\n-->", 1)
                document.write_bytes(archived_rule)
                with self.assertRaisesRegex(installer._InstallFailure, "absent or ambiguous"):
                    observe()
                self.assertEqual(document.read_bytes(), archived_rule)
                self.assertEqual(set(home.rglob("*")), original_inventory)
                document.write_bytes(before)
            if section:
                self.assertEqual(set(observe()["files"]), {".codex/AGENTS.md"})
                left = current[:current.index(new_line)].rstrip("\n").rsplit("\n", 1)[-1]
                raw_gap = (left + "\r\n\r\n" + old_line).encode()
                self.assertEqual(before.count(raw_gap), 1)
                html = before.replace(raw_gap, b"<pre>\r\n" + raw_gap + b"\r\n</pre>", 1)
                document.write_bytes(html)
                with self.assertRaisesRegex(installer._InstallFailure, "anchor is absent or ambiguous") as gap:
                    observe()
                self.assertIn("context=reviewed-document-section", installer._installer_failure_text(gap.exception))
                self.assertEqual(document.read_bytes(), html)
                self.assertEqual(set(home.rglob("*")), original_inventory)
                configuration = installer._provider_configuration_module(ROOT)
                visible = before.decode("utf-8")
                frame = configuration.owned_block(visible, "codex", installer._markdown_document_context)
                for underline in ("----", "===="):
                    with self.subTest(setext=underline):
                        changed_source = current.replace(
                            old_line, "Unrelated section\n" + underline + "\n\n" + old_line, 1)
                        with self.assertRaisesRegex(ValueError, "no exact neighboring anchors"):
                            configuration.reviewed_section_insertion(
                                previous, changed_source, visible, frame,
                                "Remote execution", installer._markdown_top_level_blocks)
                for refusal, candidate in (
                    ("stock gap changed", before.replace(old_line.encode(),
                     b"Local material in stock gap.\r\n\r\n" + old_line.encode(), 1)),
                    ("anchor is absent or ambiguous", before.replace(old_line.encode(),
                     b"<!--\r\n" + old_line.encode() + b"\r\n-->", 1)),
                    ("anchor is absent or ambiguous", before.replace(old_line.encode(),
                     old_line.encode() + b"\r\n\r\n" + old_line.encode(), 1)),
                    ("section already present", expected),
                ):
                    with self.subTest(refusal=refusal):
                        document.write_bytes(candidate)
                        with self.assertRaisesRegex(installer._InstallFailure, refusal):
                            observe()
                        self.assertEqual(document.read_bytes(), candidate)
                        self.assertEqual(set(home.rglob("*")), original_inventory)
                document.write_bytes(before)
            samefile = Path.samefile

            def observe_peer_alias(path, other):
                if path == peer and other == document:
                    return True
                return samefile(path, other)

            # Inject an aliased file identity without requiring privilege to
            # create a Windows file symlink in the test environment.
            for peer in (ui_local, target / ".agents-mode.yaml"):
                with patch.object(Path, "samefile", observe_peer_alias):
                    with self.assertRaisesRegex(installer._InstallFailure, "reviewed-document-alias"):
                        observe()
                self.assertEqual(document.read_bytes(), before)
                self.assertEqual(set(home.rglob("*")), original_inventory)
            preview = observe()
            self.assertEqual(set(preview["files"]), {".codex/AGENTS.md"})
            self.assertEqual(document.read_bytes(), before)
            self.assertEqual(set(home.rglob("*")), original_inventory)
            original = document.stat()
            applied = observe(apply=True, token=preview["selectionSha256"])
            self.assertEqual(applied["status"], "applied")
            self.assertEqual(document.read_bytes(), expected)
            current_identity = document.stat()
            self.assertEqual((current_identity.st_dev, current_identity.st_ino),
                             (original.st_dev, original.st_ino))
            self.assertFalse(ui_shared.exists())
            self.assertEqual({p: p.read_bytes() for p in untouched}, untouched)


if __name__ == "__main__":
    unittest.main()

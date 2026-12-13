"""The reviewed Codex document installer can refresh one stock subclause."""
from contextlib import redirect_stdout
import hashlib
import io
import json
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
    def test_subclause_can_apply_without_adopting_or_touching_ui_and_receipts(self):
        with tempfile.TemporaryDirectory() as folder:
            arena = Path(folder).resolve()
            home, source = arena / "home", arena / "previous"
            target = home / ".codex"
            skills = home / ".agents/skills"
            target.mkdir(parents=True)
            skills.mkdir(parents=True)
            current = (ROOT / SHARED).read_text(encoding="utf-8")
            old_line = "  **QA/correction.** Previous stock decision text."
            lines = [line for line in current.splitlines()
                     if line.startswith("  **QA/correction.** ")]
            self.assertEqual(len(lines), 1)
            new_line = lines[0]
            previous = current.replace(new_line, old_line, 1)
            codex = (ROOT / ADAPTER).read_text(encoding="utf-8")
            for relative, content in ((SHARED, previous), (ADAPTER, codex)):
                (source / relative).parent.mkdir(parents=True, exist_ok=True)
                (source / relative).write_bytes(content.encode("utf-8"))
            document = target / "AGENTS.md"
            pack, _ = installer._codex_instruction_pack(
                ROOT, document, previous, codex, prefer_global=False)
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
                "rule": "QA/correction", "adoptCanonicalUi": False,
            }), encoding="utf-8")

            def observe(apply=False, token=None):
                output = io.StringIO()
                with patch.object(installer, "_resolve_global_home", return_value=home):
                    with redirect_stdout(output):
                        self.assertEqual(installer._reviewed_codex_documents(
                            ROOT, manifest, token, apply=apply), 0, output.getvalue())
                return json.loads(output.getvalue())

            original_inventory = set(home.rglob("*"))
            archived_rule = before.replace(old_line.encode(),
                                           b"<!--\n" + old_line.encode() + b"\n-->", 1)
            document.write_bytes(archived_rule)
            with self.assertRaisesRegex(installer._InstallFailure, "absent or ambiguous"):
                observe()
            self.assertEqual(document.read_bytes(), archived_rule)
            self.assertEqual(set(home.rglob("*")), original_inventory)
            document.write_bytes(before)
            samefile = Path.samefile

            def observe_ui_alias(path, other):
                if path == ui_local and other == document:
                    return True
                return samefile(path, other)

            # Inject an aliased file identity without requiring privilege to
            # create a Windows file symlink in the test environment.
            with patch.object(Path, "samefile", observe_ui_alias):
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

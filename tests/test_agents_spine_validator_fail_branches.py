"""Fail-closed branch coverage for scripts/validate-agents-spine.py.

The existing tests/test_agents_spine_validator.py proves the HAPPY path (the real
spine passes) plus ONE failure branch (an absurd `--size-cap` trips the size
check). The validator has THREE other independent fail-closed branches that were
unexercised — a regression that disabled any of them would have shipped green:

  (1) missing-manifest-token   (validate(): the per-group "FAIL: missing N/M"
                                loop, validate-agents-spine.py:206-216)
  (2) dead reference pointer    (the shared/references/...md pointer-resolution
                                check, validate-agents-spine.py:220-229)
  (3) orphaned discipline card  (the extract bold-name -> spine-card parity
                                check, validate-agents-spine.py:235-249)

These tests drive each branch with SYNTHETIC FAILING INPUT and assert the
validator FAILS CLOSED (ok is False / CLI exit is non-zero) with the matching
diagnostic. They do NOT weaken the validator — every mutation is applied to a
THROWAWAY COPY of the real spine subtree in a tempdir; the real
shared/AGENTS.shared.md is never touched.

Harness design (why copy-and-mutate rather than hand-author a spine):
  - validate() reads the spine from disk AND resolves pointers relative to
    `spine_path.resolve().parent.parent` AND reads the discipline extract at
    `spine_path.parent / references / spine / verification-and-decision-discipline.md`.
    A valid synthetic spine would therefore have to reproduce the entire ~40k-char
    governance file plus the whole shared/references/ tree. Instead we copy the
    REAL shared/ subtree into a tempdir (so the baseline copy PASSES, proving the
    harness is faithful) and then mutate exactly ONE thing per test.
  - Every mutated token / pointer / card name is DISCOVERED AT RUNTIME from the
    validator's own manifest or from the real spine/extract content, never
    hardcoded. So a future legitimate manifest reword does not rot these tests —
    they always mutate something that is currently present and currently checked.

Gate safety (this file is itself scanned by the publication gate): the source
contains NO machine-local-path literal. The only absolute path used is the real
repo root, which is derived at runtime from this file's own location via
`Path(__file__).resolve()`, not written as a literal.
"""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
VALIDATOR = REPO_ROOT / "scripts" / "validate-agents-spine.py"
REAL_SHARED = REPO_ROOT / "shared"
EXTRACT_REL = Path("references") / "spine" / "verification-and-decision-discipline.md"


def _load_validator() -> ModuleType:
    """Import validate-agents-spine.py as a module (its filename has hyphens, so a
    normal import statement cannot reach it)."""
    spec = importlib.util.spec_from_file_location("_vspine", str(VALIDATOR))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def _copy_spine_tree(dst_root: Path) -> Path:
    """Copy the real shared/ subtree under dst_root and return the spine path.

    The copy passes the validator (it is a byte copy of the real, passing spine
    plus its real references), so any later FAIL is provably caused by the single
    mutation a test then applies — not by a faithfulness gap in the harness."""
    shutil.copytree(REAL_SHARED, dst_root / "shared")
    return dst_root / "shared" / "AGENTS.shared.md"


def _run_cli(spine: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(VALIDATOR), "--spine", str(spine), *args],
        capture_output=True, text=True, encoding="utf-8",
    )


class TestSpineValidatorHarness(unittest.TestCase):
    """Sanity baseline: an unmutated COPY of the real spine subtree must PASS,
    both via the imported validate() and via the real --spine CLI. If this fails,
    the copy-and-mutate harness is unfaithful and the fail-branch assertions below
    would be meaningless."""

    def test_unmutated_copy_passes_via_import(self) -> None:
        mod = _load_validator()
        with tempfile.TemporaryDirectory() as td:
            spine = _copy_spine_tree(Path(td))
            ok, messages = mod.validate(spine)
            self.assertTrue(ok, f"baseline copy must PASS; messages:\n" + "\n".join(messages))
            self.assertTrue(messages[0].startswith("INFO: spine size"), messages)
            self.assertIn("no local size budget selected", messages[0])

    def test_selected_budget_boundaries_preserve_api_and_cli_contract(self) -> None:
        mod = _load_validator()
        with tempfile.TemporaryDirectory() as td:
            spine = _copy_spine_tree(Path(td))
            text = spine.read_text(encoding="utf-8")
            size = max(len(text), len(text.encode("utf-8")))
            self.assertGreater(len(text.encode("utf-8")), len(text))
            for budget, expected in ((size - 1, False), (size, True), (size + 1, True), (0, False), (-1, False)):
                with self.subTest(budget=budget):
                    ok, messages = mod.validate(spine, budget)
                    self.assertEqual(ok, expected, messages)
                    self.assertTrue(messages[0].startswith("PASS: spine size" if expected else "FAIL: spine size"), messages)
                    result = _run_cli(spine, "--size-cap", str(budget))
                    self.assertEqual(result.returncode, 0 if expected else 1, result.stdout)
                    self.assertIn("RESULT: PASS" if expected else "RESULT: FAIL", result.stdout)
            with self.assertRaises(TypeError):
                mod.validate(spine, "not-an-integer")
            result = _run_cli(spine, "--size-cap", "not-an-integer")
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("invalid int value", result.stderr)
            self.assertNotIn("RESULT: PASS", result.stdout)

    def test_unmutated_copy_passes_via_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spine = _copy_spine_tree(Path(td))
            p = _run_cli(spine)
            self.assertEqual(p.returncode, 0, f"baseline copy CLI must exit 0:\n{p.stdout}\n{p.stderr}")
            self.assertIn("RESULT: PASS", p.stdout, p.stdout)


class TestRenderedBudgets(unittest.TestCase):
    def test_clean_budgets_match_written_documents_and_follow_shared_changes(self):
        with patch.object(sys, "path", [str(VALIDATOR.parent), *sys.path]):
            from production_installer import _merge_claude_docs, _merge_codex_agents

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spine = _copy_spine_tree(root)
            for name in ("src.codex/AGENTS.codex.md", "adapters/claude/CLAUDE.md"):
                (root / name).parent.mkdir(parents=True)
                shutil.copyfile(REPO_ROOT / name, root / name)

            codex = root / "AGENTS.md"
            claude = root / ".claude" / "CLAUDE.md"
            imported = claude.with_name("AGENTS.md")
            _merge_codex_agents(root, root / "src.codex", codex, False, project_scope=True)
            _merge_claude_docs(root, root / "adapters/claude", claude, False, project_scope=True)
            limits = ("--codex-budget", str(codex.stat().st_size),
                      "--claude-budget", str(claude.stat().st_size + imported.stat().st_size))
            codex.write_bytes(b"local user rules")
            result = _run_cli(spine, *limits)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(f"{claude.name}={claude.stat().st_size}", result.stdout)
            self.assertIn(f".claude/AGENTS.md={imported.stat().st_size}", result.stdout)

            result = _run_cli(spine, "--rendered", "--codex-budget", "0")
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("FAIL: Codex standalone", result.stdout)
            self.assertIn("INFO: Claude with import", result.stdout)

            with spine.open("ab") as stream:
                stream.write("Я\r\n".encode("utf-8"))
            result = _run_cli(spine, *limits)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("FAIL: Codex standalone", result.stdout)
            self.assertIn("FAIL: Claude with import", result.stdout)
            self.assertEqual(result.stdout.count("over by 3 bytes"), 2, result.stdout)
            self.assertEqual(codex.read_bytes(), b"local user rules")

    def test_project_budgets_include_preserved_bytes_without_writing(self):
        with patch.object(sys, "path", [str(VALIDATOR.parent), *sys.path]):
            from production_installer import _merge_claude_docs, _merge_codex_agents

        with tempfile.TemporaryDirectory() as td:
            project = Path(td)
            spine = REAL_SHARED / "AGENTS.shared.md"
            codex = project / "AGENTS.md"
            entry = project / ".claude/CLAUDE.md"
            shared = entry.with_name("AGENTS.md")
            entry.parent.mkdir()
            for path in (codex, entry, shared):
                path.write_bytes("private Я\r\n".encode())
            args = ("--project", str(project))
            first = _run_cli(spine, *args)
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            for path in (codex, entry, shared):
                self.assertEqual(path.read_bytes(), "private Я\r\n".encode())

            _merge_codex_agents(REPO_ROOT, REPO_ROOT / "src.codex", codex, False, project_scope=True)
            _merge_claude_docs(REPO_ROOT, REPO_ROOT / "adapters/claude", entry, False, project_scope=True)
            for path in (codex, entry, shared):
                self.assertIn(f"{path.name}={path.stat().st_size}", first.stdout)
            self.assertNotIn("private Я", first.stdout)
            limits = ("--codex-budget", str(codex.stat().st_size),
                      "--claude-budget", str(entry.stat().st_size + shared.stat().st_size))
            same = _run_cli(spine, *args, *limits)
            self.assertEqual(same.returncode, 0, same.stdout + same.stderr)
            for path in (codex, shared):
                with path.open("ab") as stream:
                    stream.write("Я\r\n".encode())
            over = _run_cli(spine, *args, *limits)
            self.assertEqual(over.returncode, 1, over.stdout + over.stderr)
            self.assertEqual(over.stdout.count("over by 4 bytes"), 2, over.stdout)

    def test_project_refuses_ambiguous_or_unreadable_inputs_without_disclosing_rules(self):
        with tempfile.TemporaryDirectory() as td:
            project = Path(td) / "private-project"
            spine = REAL_SHARED / "AGENTS.shared.md"
            args = ("--project", str(project), "--codex-budget", "1000000")
            self.assertEqual(_run_cli(spine, *args).returncode, 1)
            self.assertFalse(project.exists())
            project.mkdir()
            current = project / "AGENTS.md"
            for contents in (b"# Shared Governance\nprivate rules", b"private rules\xff"):
                current.write_bytes(contents)
                result = _run_cli(spine, *args)
                self.assertEqual(result.returncode, 1)
                self.assertNotIn("private-project", result.stdout)
                self.assertNotIn("private rules", result.stdout)
                self.assertEqual(result.stderr, "")
                self.assertEqual(current.read_bytes(), contents)
            self.assertFalse((project / ".claude").exists())

    def test_project_rejects_linked_documents_only_for_the_selected_client(self):
        with tempfile.TemporaryDirectory() as td:
            project = Path(td) / "project"
            project.mkdir()
            outside = Path(td) / "outside"
            outside.mkdir()
            (outside / "AGENTS.md").write_bytes(b"private rules")
            with patch.object(sys, "path", [str(VALIDATOR.parent), *sys.path]):
                from production_installer import _create_directory_projection

            linked = project / ".claude"
            _create_directory_projection(outside, linked)
            self.assertTrue(linked.samefile(outside))
            spine = REAL_SHARED / "AGENTS.shared.md"
            args = ("--project", str(project))
            codex = _run_cli(spine, *args, "--codex-budget", "1000000")
            self.assertEqual(codex.returncode, 0, codex.stdout)
            self.assertNotIn("Claude with import", codex.stdout)
            both = _run_cli(spine, *args)
            self.assertEqual(both.returncode, 1, both.stdout)
            self.assertIn("E_PROJECT_DOCUMENT_DIRECTORY", both.stdout)
            self.assertNotIn("private rules", both.stdout + both.stderr)
            self.assertTrue(linked.samefile(outside))
            self.assertEqual((outside / "AGENTS.md").read_bytes(), b"private rules")

    def test_claude_render_rejects_broken_import_and_ignores_unselected_codex(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spine = _copy_spine_tree(root)
            entry = root / "adapters/claude/CLAUDE.md"
            entry.parent.mkdir(parents=True)
            entry.write_bytes(b"No import\n")
            result = _run_cli(spine, "--claude-budget", "1000000")
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("E_CLAUDE_DOC_SOURCE_SHAPE", result.stdout)
            self.assertNotIn("Codex standalone", result.stdout)


class TestMissingManifestTokenFailsClosed(unittest.TestCase):
    """Branch (1): if an enforceable protection token (banned-phrase, gate name,
    probe, status label, ...) is silently dropped from the spine, the validator
    must FAIL CLOSED. We delete a real, currently-present manifest token from a
    throwaway copy and assert the missing-token diagnostic fires."""

    def _pick_token(self, mod: ModuleType) -> str:
        # Take the first banned-reasoning phrase from the validator's OWN manifest
        # so the test cannot drift out of sync with the pinned vocabulary.
        tok = mod.BANNED_REASONING_PHRASES[0]
        return tok

    def test_removed_token_fails_via_import(self) -> None:
        mod = _load_validator()
        tok = self._pick_token(mod)
        with tempfile.TemporaryDirectory() as td:
            spine = _copy_spine_tree(Path(td))
            text = spine.read_text(encoding="utf-8")
            self.assertIn(tok, text, "precondition: token present in real spine")
            spine.write_text(text.replace(tok, "XX-TOKEN-DELETED-XX"), encoding="utf-8")
            ok, messages = mod.validate(spine)
            self.assertFalse(ok, "deleting a manifest token must FAIL the validator")
            joined = "\n".join(messages)
            self.assertIn("FAIL: missing", joined, joined)
            self.assertIn("banned reasoning phrases", joined, joined)
            self.assertTrue(messages[0].startswith("INFO: spine size"), messages)
            self.assertGreater(max(len(text), len(text.encode("utf-8"))), 1000)
            explicit_ok, explicit_messages = mod.validate(spine, 1000)
            self.assertFalse(explicit_ok)
            self.assertTrue(explicit_messages[0].startswith("FAIL: spine size"), explicit_messages)
            self.assertIn("FAIL: missing", "\n".join(explicit_messages))

    def test_removed_token_fails_via_cli(self) -> None:
        mod = _load_validator()
        tok = self._pick_token(mod)
        with tempfile.TemporaryDirectory() as td:
            spine = _copy_spine_tree(Path(td))
            text = spine.read_text(encoding="utf-8")
            spine.write_text(text.replace(tok, "XX-TOKEN-DELETED-XX"), encoding="utf-8")
            p = _run_cli(spine)
            self.assertEqual(p.returncode, 1, f"expected non-zero exit:\n{p.stdout}")
            self.assertIn("RESULT: FAIL", p.stdout, p.stdout)
            self.assertIn("FAIL: missing", p.stdout, p.stdout)
            # guard: the failure is the MUTATION, not an accidental file-not-found
            self.assertNotIn("not found", p.stdout, p.stdout)

    def test_multiple_removed_tokens_all_reported(self) -> None:
        # Removing tokens from two different groups must report BOTH groups, not
        # short-circuit on the first — proves the loop checks every group.
        mod = _load_validator()
        t_reason = mod.BANNED_REASONING_PHRASES[0]
        t_gate = mod.GATE_AND_DISCIPLINE_NAMES[0]
        with tempfile.TemporaryDirectory() as td:
            spine = _copy_spine_tree(Path(td))
            text = spine.read_text(encoding="utf-8")
            self.assertIn(t_reason, text)
            self.assertIn(t_gate, text)
            text = text.replace(t_reason, "XX1").replace(t_gate, "XX2")
            spine.write_text(text, encoding="utf-8")
            ok, messages = mod.validate(spine)
            self.assertFalse(ok)
            joined = "\n".join(messages)
            self.assertIn("banned reasoning phrases", joined, joined)
            self.assertIn("gate / discipline names", joined, joined)

    def test_each_performance_profile_tooth_fails_via_cli(self) -> None:
        mod = _load_validator()
        for index, token in enumerate(mod.PERFORMANCE_PROFILE_TEETH, start=1):
            with self.subTest(tooth=token):
                with tempfile.TemporaryDirectory() as td:
                    spine = _copy_spine_tree(Path(td))
                    text = spine.read_text(encoding="utf-8")
                    self.assertIn(token, text)
                    spine.write_text(
                        text.replace(token, f"XX{index}", 1),
                        encoding="utf-8",
                    )
                    result = _run_cli(spine)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn("[performance-profile teeth]", result.stdout)


class TestTextualRevisionTeethFailClosed(unittest.TestCase):
    def test_deleted_supersession_tooth_fails_via_import(self) -> None:
        mod = _load_validator()
        token = mod.TEXTUAL_REVISION_TEETH[0]
        with tempfile.TemporaryDirectory() as td:
            spine = _copy_spine_tree(Path(td))
            text = spine.read_text(encoding="utf-8")
            self.assertIn(token, text)
            spine.write_text(text.replace(token, "deleted-current-truth"), encoding="utf-8")
            ok, messages = mod.validate(spine)
            self.assertFalse(ok)
            self.assertIn("[textual-revision teeth]", "\n".join(messages))

    def test_mutated_supersession_tooth_fails_via_cli(self) -> None:
        mod = _load_validator()
        token = mod.TEXTUAL_REVISION_TEETH[1]
        with tempfile.TemporaryDirectory() as td:
            spine = _copy_spine_tree(Path(td))
            text = spine.read_text(encoding="utf-8")
            self.assertIn(token, text)
            spine.write_text(text.replace("supersedes", "supplements", 1), encoding="utf-8")
            result = _run_cli(spine)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("[textual-revision teeth]", result.stdout)


class TestDeadReferencePointerFailsClosed(unittest.TestCase):
    """Branch (2): if the spine names a shared/references/...md pointer that no
    longer resolves to a file (a moved/renamed/deleted extract), the validator
    must FAIL CLOSED. We delete the pointed-to file from a throwaway copy while
    leaving the pointer text in the spine."""

    def _first_pointer(self, spine: Path) -> str:
        text = spine.read_text(encoding="utf-8")
        pointers = sorted(set(re.findall(r"shared/references/[A-Za-z0-9_./-]+\.md", text)))
        self.assertTrue(pointers, "precondition: spine names at least one reference pointer")
        return pointers[0]

    def test_dead_pointer_fails_via_import(self) -> None:
        mod = _load_validator()
        with tempfile.TemporaryDirectory() as td:
            spine = _copy_spine_tree(Path(td))
            pointer = self._first_pointer(spine)
            repo_root = spine.resolve().parent.parent  # matches validate()'s own resolution
            victim = repo_root / pointer
            self.assertTrue(victim.is_file(), f"precondition: {pointer} exists in the copy")
            victim.unlink()
            ok, messages = mod.validate(spine)
            self.assertFalse(ok, "a dead reference pointer must FAIL the validator")
            joined = "\n".join(messages)
            self.assertIn("resolve to no file", joined, joined)
            self.assertIn(pointer, joined, joined)

    def test_dead_pointer_fails_via_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spine = _copy_spine_tree(Path(td))
            pointer = self._first_pointer(spine)
            victim = spine.resolve().parent.parent / pointer
            victim.unlink()
            p = _run_cli(spine)
            self.assertEqual(p.returncode, 1, f"expected non-zero exit:\n{p.stdout}")
            self.assertIn("RESULT: FAIL", p.stdout, p.stdout)
            self.assertIn("resolve to no file", p.stdout, p.stdout)


class TestOrphanedDisciplineCardFailsClosed(unittest.TestCase):
    """Branch (3): every bold rule-lead in the verification extract must still
    have its bold card in the spine (so an edit cannot drop a rule from the
    always-loaded spine while leaving it in the on-demand extract). We remove a
    real card's bold marker from a throwaway copy and assert the parity check
    fires."""

    def _pick_card(self, mod: ModuleType, spine: Path) -> str:
        extract = spine.parent / EXTRACT_REL
        self.assertTrue(extract.is_file(), f"precondition: extract present at {extract}")
        names = re.findall(r"(?m)^- \*\*([^*]+?):\*\*", extract.read_text(encoding="utf-8"))
        # Skip any card deliberately folded into another spine card.
        merged = getattr(mod, "MERGED_INTO_SPINE", set())
        candidate = next((n for n in names if n not in merged), None)
        self.assertIsNotNone(candidate, "precondition: extract has a non-merged bold card")
        return candidate  # type: ignore[return-value]

    def test_orphaned_card_fails_via_import(self) -> None:
        mod = _load_validator()
        with tempfile.TemporaryDirectory() as td:
            spine = _copy_spine_tree(Path(td))
            card = self._pick_card(mod, spine)
            text = spine.read_text(encoding="utf-8")
            self.assertIn(f"**{card}", text, f"precondition: spine has the '{card}' card")
            # Break only the bold marker so the spine card no longer exists, while
            # the extract still leads the rule -> orphan.
            spine.write_text(text.replace(f"**{card}", f"CARD-GONE_{card}"), encoding="utf-8")
            ok, messages = mod.validate(spine)
            self.assertFalse(ok, "an orphaned discipline card must FAIL the validator")
            joined = "\n".join(messages)
            self.assertIn("no spine card", joined, joined)
            self.assertIn(card, joined, joined)

    def test_orphaned_card_fails_via_cli(self) -> None:
        mod = _load_validator()
        with tempfile.TemporaryDirectory() as td:
            spine = _copy_spine_tree(Path(td))
            card = self._pick_card(mod, spine)
            text = spine.read_text(encoding="utf-8")
            spine.write_text(text.replace(f"**{card}", f"CARD-GONE_{card}"), encoding="utf-8")
            p = _run_cli(spine)
            self.assertEqual(p.returncode, 1, f"expected non-zero exit:\n{p.stdout}")
            self.assertIn("RESULT: FAIL", p.stdout, p.stdout)
            self.assertIn("no spine card", p.stdout, p.stdout)


class TestMissingSpineFileFailsClosed(unittest.TestCase):
    """validate() also fails closed when the spine path does not exist at all
    (the `is_file()` guard, validate-agents-spine.py:191-192). Cheap to lock in."""

    def test_nonexistent_spine_fails(self) -> None:
        mod = _load_validator()
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "does-not-exist" / "AGENTS.shared.md"
            ok, messages = mod.validate(missing)
            self.assertFalse(ok)
            self.assertTrue(any("not found" in m for m in messages), messages)

    def test_invalid_utf8_remains_an_acquisition_failure(self) -> None:
        mod = _load_validator()
        with tempfile.TemporaryDirectory() as td:
            spine = Path(td) / "AGENTS.shared.md"
            spine.write_bytes(b"\xff")
            with self.assertRaises(UnicodeDecodeError):
                mod.validate(spine)
            result = _run_cli(spine)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("UnicodeDecodeError", result.stderr)
            self.assertNotIn("RESULT: PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()

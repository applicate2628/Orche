import json
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from itertools import permutations
from pathlib import Path
from unittest.mock import patch

from _module_loading_support import load_module

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-B", str(ROOT / "scripts/resolve-agents-mode.py"), "--provider", "codex", "--json"]
ENTRIES = [
    {"id": "pack:review", "name": "review", "description": "General review of diffs", "source": "pack", "group": "architecture", "available": True},
    {"id": "plugin:review", "name": "review", "description": "Architecture review of API boundaries", "source": "plugin", "group": "architecture", "available": True},
    {"id": "off:review", "name": "API architecture review", "description": "API architecture review", "source": "plugin", "group": "architecture", "available": False},
]
RESOLVE = ["--ordinary-native-action", "resolve", "--task-class", "exploration", "--role", "analyst",
           "--host-controls", "explicit", "--caller-rationale", "Inspect only.", "--approved-scope-json", '{"read":true}']


def run(*args, catalog=ENTRIES):
    return json.loads(subprocess.check_output([*CLI, *args], input=json.dumps(catalog).encode(), cwd=ROOT))


class SkillChoicesTests(unittest.TestCase):
    def test_external_can_rank_first_and_duplicates_are_distinct(self):
        result = run("--skill-query", "architecture API review", "--skill-group", "architecture")
        self.assertEqual(result["status"], "available")
        self.assertEqual([row["id"] for row in result["skills"]], ["plugin:review", "pack:review"])
        self.assertEqual({row["source"] for row in result["skills"]}, {"pack", "plugin"})
        self.assertNotIn("invocation", result)

    def test_metadata_search_is_independent_of_native_dispatch(self):
        resolver = load_module(ROOT / "scripts/resolve-agents-mode.py", "skill_catalog_cli")

        def invoke(*args):
            out = StringIO()
            with (
                patch.object(sys, "argv", ["resolver", "--json", *args]),
                patch.object(sys, "stdin", StringIO(json.dumps(ENTRIES))),
                patch.object(resolver, "_source_layout_root", side_effect=AssertionError("carrier lookup")),
                redirect_stdout(out), redirect_stderr(StringIO()),
            ):
                self.assertEqual(resolver.main(), 0)
            return json.loads(out.getvalue())

        query = ("--skill-query", "architecture API review", "--skill-group", "architecture")
        ranked = invoke(*query)
        self.assertEqual(set(ranked), {"status", "skills"})
        self.assertEqual([s["id"] for s in ranked["skills"]], ["plugin:review", "pack:review"])
        for provider in ("codex", "claude"):
            self.assertEqual(invoke("--provider", provider, *query), ranked)
        for args in ((), (*query, "--worker-skill-id", "pack:review"),
                     (*query, "--provider", "codex", "--resolve-role-dispatch"),
                     (*query, "--resolve-external-dispatch"), (*query, "--user-approved-launch"),
                     (*query, "--critical-checkpoint-json", "null"),
                     (*query, "--astra-task-authorization-json", "null"),
                     (*query, "--host-model-list-json", "-")):
            with self.subTest(args=args), self.assertRaises(SystemExit) as error:
                invoke(*args)
            self.assertEqual(error.exception.code, 2)

    def test_unknown_and_unavailable_catalog_are_distinct(self):
        self.assertEqual(run("--skill-query", "nonexistent")["skills"], [])
        self.assertEqual(run("--skill-query", "review", catalog=None)["status"], "unavailable")

    def test_selection_changes_only_that_invocation(self):
        base = run(*RESOLVE)
        self.assertNotIn("taskSkill", base["invocation"])
        ranked = run("--skill-query", "architecture API review")["skills"]
        self.assertEqual(ranked[0]["id"], "plugin:review")
        selected = run(*RESOLVE, "--worker-skill-id", "pack:review")
        self.assertEqual(selected["invocation"].pop("taskSkill"),
                         {"id": "pack:review", "source": "pack", "name": "review"})
        self.assertEqual(selected, base)
        self.assertEqual(run(*RESOLVE), base)

    def test_missing_receiver_skill_does_not_fall_back_by_name(self):
        base = run(*RESOLVE)
        result = run(*RESOLVE, "--worker-skill-id", "plugin:review", catalog=ENTRIES[:1])
        self.assertEqual(result.pop("taskSkillStatus"), "unavailable")
        self.assertEqual(result, base)

    def test_conflicting_identity_is_not_suggested_or_attached(self):
        entries = [*ENTRIES, {**ENTRIES[1], "source": "other"}]
        result = run("--skill-query", "review", catalog=entries)
        self.assertEqual([row["id"] for row in result["skills"]], ["pack:review"])
        decision = run(*RESOLVE, "--worker-skill-id", "plugin:review", catalog=entries)
        self.assertEqual(decision["taskSkillStatus"], "unavailable")
        self.assertNotIn("taskSkill", decision["invocation"])

    def test_incomplete_duplicate_never_selects_ambiguous_id(self):
        incomplete = {"id": "plugin:review", "source": "other", "group": "qt", "available": False}
        catalog = [*ENTRIES, incomplete]
        with self.subTest(surface="search"):
            result = run("--skill-query", "review", "--skill-group", "architecture", catalog=catalog)
            self.assertEqual([row["id"] for row in result["skills"]], ["pack:review"])
        with self.subTest(surface="assignment"):
            decision = run(*RESOLVE, "--worker-skill-id", "plugin:review", catalog=catalog)
            self.assertEqual(decision.pop("taskSkillStatus", None), "unavailable")
            self.assertNotIn("taskSkill", decision["invocation"])
            self.assertEqual(decision, run(*RESOLVE))
        unaffected = run(*RESOLVE, "--worker-skill-id", "pack:review", catalog=catalog)
        self.assertEqual(unaffected["invocation"]["taskSkill"]["source"], "pack")

    def test_duplicate_identity_does_not_depend_on_row_order_or_category(self):
        resolver = load_module(ROOT / "scripts/resolve-agents-mode.py", "skill_catalog_permutation")
        unique, chosen, _ = ENTRIES
        wanted = chosen["id"]
        collisions = (
            {"id": wanted},
            {"id": wanted, "source": "other", "name": None, "group": "qt", "available": True},
            {**chosen, "group": "qt", "description": ""},
            {**chosen, "group": "rust", "description": "   "},
            {**chosen, "group": "rust", "available": False, "description": False},
        )
        for form, collision in enumerate(collisions):
            for order, catalog in enumerate(permutations([unique, chosen, collision])):
                with self.subTest(form=form, order=order):
                    snapshot = list(catalog)
                    for group, expected in ((None, ["pack:review"]), ("ARCHITECTURE", ["pack:review"]),
                                            ("qt", []), ("rust", [])):
                        found = resolver._search_skill_catalog(snapshot, "review", group)
                        self.assertEqual(found["status"], "available")
                        self.assertEqual([row["id"] for row in found["skills"]], expected)
                    decision = {"status": "resolved", "invocation": {}}
                    resolver._apply_worker_skill(decision, wanted, snapshot)
                    self.assertEqual(decision, {"status": "resolved", "invocation": {},
                                                "taskSkillStatus": "unavailable"})

    def test_uncorrelatable_rows_and_missing_catalog_do_not_poison_other_work(self):
        resolver = load_module(ROOT / "scripts/resolve-agents-mode.py", "skill_catalog_sparse")
        ungrouped = {k: v for k, v in ENTRIES[0].items() if k != "group"}
        malformed = {**ungrouped, "group": ["architecture"]}
        for matches in ([], [ENTRIES[1]]):
            with self.subTest(matches=matches):
                hits = [{k: v for k, v in row.items() if k != "available"} for row in matches]
                expected = {"status": "available", "skills": hits}
                self.assertEqual(resolver._search_skill_catalog([ungrouped, *matches], "review", "architecture"),
                                 expected)
                self.assertEqual(resolver._search_skill_catalog([malformed, *matches], "review", "architecture"),
                                 {**expected, "incomplete": True})
        hit = {k: v for k, v in ungrouped.items() if k != "available"}
        self.assertEqual(resolver._search_skill_catalog([malformed], "review", None),
                         {"status": "available", "skills": [hit], "incomplete": True})
        for valid in ([ENTRIES[2]], [ENTRIES[0]]):
            with self.subTest(valid=valid):
                self.assertEqual(resolver._search_skill_catalog(valid, "nonexistent", None),
                                 {"status": "available", "skills": []})
        for omitted in (None, {}, "no-catalog", [], [None], [{"id": "pack:review", "available": True}],
                        [ENTRIES[0], ENTRIES[0]]):
            with self.subTest(omitted=omitted):
                expected = "available" if omitted == [] else "unavailable"
                self.assertEqual(resolver._search_skill_catalog(omitted, "review", None),
                                 {"status": expected, "skills": []})
                pending = {"status": "resolved", "invocation": {}}
                resolver._apply_worker_skill(pending, "pack:review", omitted)
                self.assertEqual(pending, {"status": "resolved", "invocation": {},
                                           "taskSkillStatus": "unavailable"})
        unrelated_inputs = (
            None, {}, {"id": None}, {"id": False}, {"id": []}, {"id": "  "},
            {"id": "PLUGIN:review"}, {"id": "plugin:review "},
            {"id": "elsewhere:review", "name": "review"},
        )
        source_skill = ENTRIES[1]
        selector = source_skill["id"]
        for rows in permutations((source_skill, *unrelated_inputs[:2])):
            catalog = [*rows, *unrelated_inputs[2:]]
            with self.subTest(catalog=catalog):
                found = resolver._search_skill_catalog(catalog, "review", "architecture")
                self.assertTrue(found["incomplete"])
                self.assertEqual([row["id"] for row in found["skills"]], [selector])
                decision = {"status": "resolved", "invocation": {}}
                resolver._apply_worker_skill(decision, selector, catalog)
                self.assertEqual(decision["invocation"]["taskSkill"],
                                 {"id": selector, "source": "plugin", "name": "review"})

    def test_group_only_search_does_not_expand_worker_prompt(self):
        rows = run("--skill-group", "ARCHITECTURE")["skills"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(run("--skill-group", "unrelated")["skills"], [])
        self.assertEqual(run(*RESOLVE)["invocation"]["promptPreamble"],
                         run(*RESOLVE, "--worker-skill-id", "plugin:review")["invocation"]["promptPreamble"])

    def test_disabled_exact_receiver_entry_never_selects_same_name(self):
        lead = run("--skill-query", "architecture API review")["skills"]
        selected = lead[0]
        self.assertEqual(selected["id"], "plugin:review")
        receiving = [{**row, "available": False} if row["id"] == selected["id"] else row
                     for row in ENTRIES]
        decision = run(*RESOLVE, "--worker-skill-id", selected["id"], catalog=receiving)
        self.assertEqual(decision.pop("taskSkillStatus"), "unavailable")
        self.assertEqual(decision, run(*RESOLVE))

    def test_denied_invocation_is_unchanged(self):
        opts = (*RESOLVE, "--host-controls", "unavailable")
        self.assertEqual(run(*opts, "--worker-skill-id", "plugin:review"), run(*opts))


    def test_live_pack_descriptions_surface_the_owner_for_natural_tasks(self):
        catalog = []
        for path in sorted((ROOT / "src.codex" / "skills").glob("*/SKILL.md")):
            for line in path.read_text(encoding="utf-8-sig").splitlines()[:8]:
                if line.startswith("description: "):
                    catalog.append({
                        "id": f"pack:{path.parent.name}", "name": path.parent.name,
                        "description": line.removeprefix("description: ").strip('"'),
                        "source": "pack", "available": True,
                    })
                    break
        self.assertGreater(len(catalog), 30)
        for skill, query in [
            ("review-changes", "Review this change: the serializer now writes null for "
             "missing measurements, and its tests pass. An unchanged report view "
             "still coerces its measurement input to a number. What should you "
             "check before accepting the change?"),
            ("review-changes", "Audit a commit range and trace unchanged downstream "
             "callers whose parser still assumes the old output contract."),
            ("repo-cleanup", "Clean redundant worktree artifacts and list which "
             "files can be removed."),
            ("repo-cleanup", "Prepare this repository for transfer; classify stale "
             "local worktrees and their artifacts without deleting files."),
        ]:
            with self.subTest(skill=skill, query=query):
                hits = run("--skill-query", query, catalog=catalog)["skills"]
                self.assertEqual(hits[0]["id"], f"pack:{skill}")


if __name__ == "__main__":
    unittest.main()

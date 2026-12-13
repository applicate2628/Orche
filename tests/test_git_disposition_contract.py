"""Source-contract checks for the Lead Git-disposition checkpoint.

The current host entrypoints share one authored Lead instruction. These checks
do not claim installed projection parity or actual agent behavior.
"""

from __future__ import annotations

import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
LEAD_SKILL = "src.codex/skills/lead/SKILL.md"
CHECKPOINT_POLICY_SURFACES = (
    "shared/AGENTS.shared.md",
    LEAD_SKILL,
    "adapters/claude/skills/lead/SKILL.md",  # Frozen migration witness only.
    "src.codex/skills/lead/operating-model.md",
    "adapters/claude/agents/contracts/operating-model.md",
)
ROLLBACK_SAFETY_SURFACES = (
    "shared/AGENTS.shared.md",
    "src.codex/AGENTS.codex.md",
    "shared/references/spine/verification-and-decision-discipline.md",
)
RULE_LABEL = "**Git disposition checkpoint:**"

SCENARIO_FRAGMENTS = {
    "user-stop": (
        "the user explicitly parks it",
        "preserved state and a concrete resume point",
    ),
    "missing-approval": (
        "Missing approval is reported once",
        "blocks only dependent actions",
        "independent ready work continues",
    ),
    "rescue-route": (
        "offline or dirty rescue",
        "never forces publication when rescue was explicitly chosen",
    ),
    "same-repository-non-ancestor-fallback": (
        "Treat positive exact commit reachability as identity-preserving settlement evidence.",
        "Otherwise compare the intended target's patch/tree/content; non-ancestry alone cannot prove absence.",
    ),
    "scope-and-authority-negative-controls": (
        "Do not automatically admit unrelated open pull requests or backlog.",
        "Classify each admitted delta/commit group as ",
        "A local-only target may finish at its accepted checkpoint without publication",
        "if publication is required, missing human authority leaves that dependent outcome pending",
        "grants no authority",
        "creates no approval marker",
        "non-ancestry alone cannot prove absence",
    ),
}


def _read(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def _rule(text: str) -> str:
    matches = [line for line in text.splitlines() if RULE_LABEL in line]
    if len(matches) != 1:
        raise AssertionError(
            f"expected exactly one {RULE_LABEL!r} rule, found {len(matches)}"
        )
    rule = matches[0]
    opening = (
        f"- {RULE_LABEL} Before closing a change-producing task or final transfer, "
        "Lead reconciles the admitted work's dirty and staged changes, local commits, "
        "intended target, pull-request review, and required commit/push/merge obligations."
    )
    if not rule.startswith(opening):
        raise AssertionError("both closure events must reconcile the same admitted scope")
    return rule


class GitDispositionContractTests(unittest.TestCase):
    def test_provider_entries_delegate_to_the_shared_lead(self) -> None:
        # The installer owns projection parity. A historical source copy is not
        # a second live policy owner (see docs/new-session-guide.md).
        self.assertIn("\nname: lead\n", _read(LEAD_SKILL).split("---", 2)[1])
        for path, activation in (
            ("src.codex/AGENTS.codex.md", "`$lead`"),
            ("adapters/claude/agents/lead.md", "initialPrompt: /lead"),
        ):
            with self.subTest(path=path):
                text = _read(path)
                self.assertIn(activation, text)
                self.assertNotIn(RULE_LABEL, text)

    def test_rejects_missing_event_or_widened_scope_even_with_detached_copy(self) -> None:
        rule = _rule(_read(LEAD_SKILL))
        for before, after in (
            ("closing a change-producing task or ", ""),
            (" or final transfer", ""),
            ("the admitted work's", "the repository's"),
        ):
            with self.subTest(before=before):
                decoy = rule.replace(RULE_LABEL, "Example:")
                with self.assertRaisesRegex(AssertionError, "same admitted scope"):
                    _rule(rule.replace(before, after, 1) + "\n" + decoy)

    def test_rule_covers_required_scenarios_and_negative_controls(self) -> None:
        rule = _rule(_read(LEAD_SKILL))
        for scenario, fragments in SCENARIO_FRAGMENTS.items():
            with self.subTest(scenario=scenario):
                for fragment in fragments:
                    self.assertIn(fragment, rule)

    def test_open_gate_blocks_only_dependent_checkpoint_work(self) -> None:
        full_projection = (
            "Lead creates a timely local Git commit checkpoint",
            "coherent and separable",
            "staging only that scope",
            "Any open gate blocks its dependent changes",
            "unrelated ready work and eligible checkpoints continue",
            "neither completion nor publication",
            "Human review, leak checking, and explicit publication authority still govern push and release",
        )
        compact_shared_projection = (
            "Lead promptly checkpoints verified/accepted coherent separable scopes locally",
            "stage only that scope",
            "Hold only dependent actions; never manufacture a global stop while independent authorized work is ready",
            "Checkpoint is not completion/publication",
            "push/release needs human review/leak/authority",
        )
        for path in CHECKPOINT_POLICY_SURFACES:
            text = _read(path)
            required = full_projection
            if path == "shared/AGENTS.shared.md":
                required = compact_shared_projection
            with self.subTest(path=path):
                for fragment in required:
                    self.assertIn(fragment, text)
                self.assertNotIn(
                    "Do not begin install validation, commit, push, publication",
                    text,
                )
                self.assertNotIn(
                    "while primary review/verification is open, no install validation/commit/push/publication",
                    text,
                )

    def test_shared_rule_preserves_continuation_and_no_false_completion_tail(self) -> None:
        shared = _read("shared/AGENTS.shared.md")
        self.assertIn("Record slices/reopen plan/continue next or state blocker", shared)
        self.assertIn("Full Goal checkpoint/ordinary close is not final eligibility", shared)

    def test_destructive_history_rewrite_requires_preservation_preconditions(self) -> None:
        required = (
            "explicit user authority",
            "fresh dirty/index census",
            "`git reset --hard HEAD~N`",
            "no other work depends on them",
        )
        for path in ROLLBACK_SAFETY_SURFACES:
            with self.subTest(path=path):
                text = _read(path)
                for fragment in required:
                    self.assertIn(fragment, text)
                preservation = (
                    "preservation of all unrelated working-tree bytes/staged changes"
                    if path == "shared/AGENTS.shared.md" else
                    "preservation of every unrelated working-tree byte and staged change"
                )
                reversible = (
                    "nondestructive reversible route" if path == "src.codex/AGENTS.codex.md"
                    else "nondestructive, reversible route"
                )
                self.assertIn(preservation, text)
                self.assertIn(reversible, text)


if __name__ == "__main__":
    unittest.main()

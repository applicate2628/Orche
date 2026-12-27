"""Combined local preflight for both source packs on one unchanged checkout.

One shared verdict and two provider-specific verdicts. This command cannot
replace independent detached, installed or release qualification.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import runpy
import subprocess
import sys

if __package__:
    from .validation_inputs import ROOT, snapshot
else:
    from validation_inputs import ROOT, snapshot

PACKS = {
    "codex": "src.codex/skills/lead/scripts/validate-skill-pack.py",
    "claude": "adapters/claude/agents/scripts/validate-skill-pack.py",
}


def load(name):
    source = runpy.run_path(str(ROOT / PACKS[name]))
    runtime = source["_ENGINE"]
    layout = runtime.detect_layout(source["SCRIPT"], name, ROOT)
    if (not layout.dev_repo or layout.standalone or layout.root != ROOT
            or source["PROVIDER"] != name
            or Path(runtime.__file__) != ROOT / "scripts/skill_pack_validator_runtime.py"):
        raise ValueError(f"{name} requires the full development checkout")
    return source, list(runtime._applicable_actions(source["ACTIONS"], layout))


def partition(left, right):
    """Only these actions consume the repository root independently of the client."""
    common = []
    first, second = list(left), list(right)
    for action in left:
        if action[0] in {
            "check_agent_run_ledger_contract",
            "check_arch_layering_slices",
            "check_normalizer_rejects_removed_providers",
        } or action[:2] == ("direct", "agents_contract"):
            if action in second:
                common.append(action)
                first.remove(action)
                second.remove(action)
    return common, first, second


def check(name, source, actions):
    print(f"=== {name} ===")
    result = source["validate_pack"](
        script=source["SCRIPT"], provider=source["PROVIDER"], root=ROOT,
        actions=actions, enforce_reusable_instruction_boundaries=name != "shared",
        maintainer_only_shared_reference_names=source["MAINTAINER_ONLY_SHARED_REFERENCE_NAMES"],
        utility_skills=source["UTILITY_SKILLS"], curated_role_skills=source["CURATED_ROLE_SKILLS"],
    )
    print(f"{name} checks={result.checks} passed={result.passed} "
          f"warnings={result.warnings} errors={result.errors}")
    return not result.errors and not result.process_failure_id


def main(argv=None):
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        before = snapshot()
        codex, left = load("codex")
        claude, right = load("claude")
        common, left, right = partition(left, right)
        outcomes = [
            check("shared", codex, common),
            check("codex", codex, left),
            check("claude", claude, right),
        ]
        if snapshot() != before:
            print("Source or environment changed. Discard results and rerun.", file=sys.stderr)
            return 1
        return 0 if all(outcomes) else 1
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Source pack preflight failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

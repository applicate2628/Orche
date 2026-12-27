"""Estimate remaining work, preview checks or run the linked pytest tests.

Only use one batch for a single source, target and environment. The report
covers mapped checks only. It cannot decide acceptance or retire obligations.
"""
from __future__ import annotations

import argparse
import csv
import re
import subprocess
import sys
from decimal import Decimal
from graphlib import TopologicalSorter
from pathlib import Path

if __package__:
    from .validation_inputs import ROOT, snapshot
else:
    from validation_inputs import ROOT, snapshot

DOCS = ROOT / "docs"


def _index(name: str, key: str) -> dict[str, dict[str, str]]:
    rows = {}
    with (DOCS / f"orche-2.0-{name}.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, strict=True):
            value = row[key]
            if None in row or None in row.values():
                raise ValueError(f"Malformed row in {name}: {value!r}")
            if not value or value in rows:
                raise ValueError(f"Missing or duplicate {key} in {name}: {value!r}")
            rows[value] = row
    return rows


def select(tasks: list[str]) -> tuple[dict[str, list[str]], list[str], list[str]]:
    work = _index("work", "task")
    requirements = _index("requirements", "id")
    checks: dict[str, list[str]] = {}
    missing = []
    brief = []
    for task in dict.fromkeys(tasks):
        item = work[task]
        brief.append(
            f"{task} · {item['scope']} · {item['owner']} · {item['anchor']}\n"
            f"  Requires {item['requires'] or 'no listed task'}. {item['deliverable']}\n"
            f"  Acceptance · {item['acceptance']}"
        )
        ids = item["open_ids"].split()
        if not ids:
            missing.append(f"{task} (no open ID)")
        for key in ids:
            row = requirements[key]
            support = row["support"]
            origin = f"{task}/{key} ({support})"
            if support == "none" and not row["test"] and not row["test_case"]:
                missing.append(origin)
                continue
            # Pass only concrete test functions, never options or bare directories.
            path, _, line = row["test"].rpartition(":")
            name = row["test_case"]
            if (support not in {"direct", "related"} or not line.isdecimal()
                    or not re.fullmatch(r"tests/test_\w+\.py", path)
                    or not re.fullmatch(r"(?:\w+::)*test_\w+", name)):
                raise ValueError(f"Invalid test reference for {origin}")
            checks.setdefault(f"{path}::{name}", []).append(origin)
    # Keep selectors from one module together so its shared setup runs once.
    return dict(sorted(checks.items())), missing, brief


def estimate(tasks: list[str]) -> str:
    """Count reachable tasks with fixed estimates once, stopping at accepted work."""
    work = _index("work", "task")
    pending = tasks.copy()
    graph = {}
    while pending:
        key = pending.pop()
        item = work[key]
        if key in graph or item["scope"] == "Windows accepted":
            continue
        if item["scope"] in {"Decision", "Unit"}:
            raise ValueError(f"{key} needs a separate decision or quantity")
        dependencies = item["requires"].split()
        graph[key] = dependencies
        pending.extend(dependencies)

    low = high = Decimal(0)
    # Reject a cycle before reporting any subtotal. Accepted leaves have no cost.
    for key in TopologicalSorter(graph).static_order():
        if key not in graph:
            continue
        bounds = (work[key]["total_low"], work[key]["total_high"])
        if not all(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value) for value in bounds):
            raise ValueError(f"Missing or invalid estimate for {key}")
        lo, hi = map(Decimal, bounds)
        if hi < lo:
            raise ValueError(f"Reversed estimate for {key}")
        low += lo
        high += hi
    return f"{len(graph)} open tasks | {low}–{high} person-days"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks", nargs="+", help="Task IDs from docs/orche-2.0-work.csv")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--estimate", action="store_true",
                      help="Sum remaining person-days including shared prerequisites once")
    mode.add_argument("--brief", action="store_true",
                      help="Show the task handoff without listing individual tests")
    mode.add_argument("--run", action="store_true", help="Run the listed checks in this checkout")
    args = parser.parse_args(argv)
    try:
        if args.estimate:
            print(estimate(args.tasks))
            return 0
        if args.run:
            before = snapshot()
        checks, missing, brief = select(args.tasks)
    except (OSError, csv.Error, ValueError, KeyError, subprocess.SubprocessError) as exc:
        parser.error(f"Cannot resolve task {'estimate' if args.estimate else 'checks'}: {exc}")
    print(f"Linked selectors only ({len(checks)}). No task acceptance implied.")
    if args.brief:
        print(*brief, sep="\n")
    else:
        for node, refs in checks.items():
            print(node, " ".join(refs))
    for ref in missing:
        print("Unmapped:", ref)
    if not args.run:
        return 0
    if not checks or Path.cwd().resolve() != ROOT:
        parser.error("Run from the repository root with at least one linked test")
    import pytest
    result = pytest.main(["-q", "-rs", *checks])
    try:
        if snapshot() != before:
            print("Source or environment changed. Discard results and rerun.", file=sys.stderr)
            return result or 1
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Cannot confirm task inputs: {exc}", file=sys.stderr)
        return result or 1
    return result


if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
    raise SystemExit(main())

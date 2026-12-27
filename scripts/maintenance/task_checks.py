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


def _bounds(item: dict[str, str], field: str) -> tuple[Decimal, Decimal]:
    values = (item[field + "_low"], item[field + "_high"])
    if not all(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value) for value in values):
        raise ValueError(f"Missing or invalid {field} estimate for {item['task']}")
    low, high = map(Decimal, values)
    if high < low:
        raise ValueError(f"Reversed {field} estimate for {item['task']}")
    return low, high


def _interval(bounds: list[tuple[Decimal, Decimal]]) -> str:
    low = sum((v[0] for v in bounds), Decimal(0))
    high = sum((v[1] for v in bounds), Decimal(0))
    return f"{low.normalize():f}–{high.normalize():f}"


def estimate(tasks: list[str], *, breakdown: bool = False) -> str:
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

    totals, changes, checks = {}, {}, {}
    groups: dict[str, list[str]] = {}
    # Reject a cycle before reporting any subtotal. Accepted leaves have no cost.
    for key in TopologicalSorter(graph).static_order():
        if key not in graph:
            continue
        item = work[key]
        totals[key] = _bounds(item, "total")
        if breakdown or any(col in item for col in ("change_low", "change_high", "check_low", "check_high")):
            changes[key] = _bounds(item, "change")
            checks[key] = _bounds(item, "check")
            if any(changes[key][i] + checks[key][i] != totals[key][i] for i in (0, 1)):
                raise ValueError(f"Changes and checks do not match the total for {key}")
        if breakdown:
            if not item["work"].strip():
                raise ValueError(f"Missing work type for {key}")
            groups.setdefault(item["work"], []).append(key)

    summary = f"{len(graph)} open tasks | {_interval(list(totals.values()))} person-days"
    if not breakdown:
        return summary

    def row(label: str, keys: list[str]) -> str:
        costs = [_interval([column[k] for k in keys]) for column in (changes, checks, totals)]
        return " | ".join([label, str(len(keys)), *costs])

    ready = sorted(key for key, deps in graph.items() if graph.keys().isdisjoint(deps))
    return "\n".join([
        summary,
        "Work type | Tasks | Changes | Checks and review | Total",
        *(row(name, keys) for name, keys in sorted(groups.items())),
        row("Total", list(graph)),
        "No open prerequisites | " + (", ".join(ready) or "none"),
    ])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks", nargs="+", help="Task IDs from docs/orche-2.0-work.csv")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--estimate", action="store_true",
                      help="Sum remaining person-days including shared prerequisites once")
    mode.add_argument("--breakdown", action="store_true",
                      help="Show remaining effort by work type and tasks with no open prerequisites")
    mode.add_argument("--brief", action="store_true",
                      help="Show the task handoff without listing individual tests")
    mode.add_argument("--run", action="store_true", help="Run the listed checks in this checkout")
    args = parser.parse_args(argv)
    try:
        if args.estimate or args.breakdown:
            print(estimate(args.tasks, breakdown=args.breakdown))
            return 0
        if args.run:
            before = snapshot()
        checks, missing, brief = select(args.tasks)
    except (OSError, csv.Error, ValueError, KeyError, subprocess.SubprocessError) as exc:
        parser.error(f"Cannot resolve task {'estimate' if args.estimate or args.breakdown else 'checks'}: {exc}")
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

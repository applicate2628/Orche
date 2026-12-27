"""Paired source checks must keep the independent failures visible."""
from collections import Counter

import pytest

from scripts.maintenance import validate_source_packs as packs


def test_pair_only_shares_identical_repository_actions():
    shared = ("check_agent_run_ledger_contract", "verify")
    per_pack = ("check_file", "@PACK/file", "own input")
    different = (shared[0], "different contract")
    left = [shared, per_pack, different]
    right = [shared, per_pack]
    common, a, b = packs.partition(left, right)
    assert common == [shared]
    assert Counter(common + a) == Counter(left)
    assert Counter(common + b) == Counter(right)


@pytest.mark.parametrize("failed", ["shared", "codex", "claude", "drift"])
def test_pair_never_masks_failed_or_stale_result(monkeypatch, failed):
    snapshots = iter(["before", "after" if failed == "drift" else "before"])
    monkeypatch.setattr(packs, "snapshot", lambda: next(snapshots))
    monkeypatch.setattr(packs, "load", lambda name: ({}, []))
    seen = []

    def check(name, source, actions):
        seen.append(name)
        return name != failed

    monkeypatch.setattr(packs, "check", check)
    assert packs.main([]) == 1
    assert seen == ["shared", "codex", "claude"]


def test_no_silent_validation_of_the_wrong_checkout(monkeypatch):
    monkeypatch.setattr(packs, "snapshot", lambda: pytest.fail("unexpected local validation"))
    with pytest.raises(SystemExit, match="2"):
        packs.main(["--root", "elsewhere"])

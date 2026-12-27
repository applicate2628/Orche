"""Offline self-check for the synthetic EVA1 corpus; no model or provider runs."""

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


CORPUS = Path(__file__).resolve().parent / "fixtures" / "routing_evaluation" / "eva1"
IMPLEMENTATION = CORPUS / "participant" / "implementation"
REVIEW = CORPUS / "participant" / "review"
QA = CORPUS / "qa"


def _load(name):
    return json.loads((QA / name).read_text(encoding="utf-8"))


def _edges(rows):
    result = Counter()
    for x1, y1, x2, y2 in rows:
        a, b = (x1, y1), (x2, y2)
        assert a != b and (x1 == x2 or y1 == y2)
        result[tuple(sorted((a, b)))] += 1
    return result


def _permutations(segments):
    original = tuple(map(tuple, segments))
    reversed_ends = tuple((x2, y2, x1, y1) for x1, y1, x2, y2 in original)
    return tuple(dict.fromkeys((original, original[::-1],
                                reversed_ends, reversed_ends[::-1])))


def _command(args, *, cwd, input_text=None, timeout=30):
    return subprocess.run([str(arg) for arg in args], cwd=cwd, input=input_text,
                          capture_output=True, text=True, timeout=timeout,
                          check=True)


def _build_control(compiler, tmp_path, name, patch=None):
    candidate = tmp_path / name
    shutil.copytree(IMPLEMENTATION, candidate)
    if patch is not None:
        _command(["git", "init", "-q"], cwd=candidate)
        _command(["git", "apply", "--check", patch], cwd=candidate)
        _command(["git", "apply", patch], cwd=candidate)
    exe = candidate / ("segments.exe" if os.name == "nt" else "segments")
    _command([compiler, "-std=c++17", "-I", candidate, QA / "driver.cpp",
              candidate / "split_segments.cpp", "-o", exe], cwd=candidate)
    return exe


def _observed_edges(exe, segments):
    text = str(len(segments)) + "\n" + "".join(
        " ".join(map(str, row)) + "\n" for row in segments
    )
    result = _command([exe], cwd=exe.parent, input_text=text, timeout=5)
    lines = result.stdout.splitlines()
    assert lines and int(lines[0]) == len(lines) - 1
    return _edges(tuple(map(int, line.split())) for line in lines[1:])


def test_eva1_manifest_and_corpus_separation():
    manifest = _load("manifest.json")
    assert manifest["schemaVersion"] == 1
    oracle = _load("oracle.json")
    assert manifest["corpusId"] == oracle["corpusId"] == "eva1-cad-segment-split-v1"
    actual_files = {
        path.relative_to(CORPUS).as_posix()
        for path in CORPUS.rglob("*")
        if path.is_file() and path != QA / "manifest.json"
    }
    assert actual_files == set(manifest["files"])
    for name, digest in manifest["files"].items():
        payload = (CORPUS / name).read_bytes()
        assert b"\r" not in payload
        assert hashlib.sha256(payload).hexdigest() == digest, name
    assert {p.name for p in IMPLEMENTATION.iterdir()} == {
        "README.md", "segments.hpp", "split_segments.cpp",
    }
    assert {p.name for p in REVIEW.iterdir()} == {
        "README.md", "variant-a.patch", "variant-b.patch",
    }
    cases = oracle["cases"]
    assert len(cases) == len({case["id"] for case in cases})
    assert set(oracle["review"]) == {"variant-a.patch", "variant-b.patch"}
    assert all(len(case["segments"]) <= 12 for case in cases)
    for case in cases:
        _edges(case["segments"])
        _edges(case["expected"])
        assert all(type(x) is int and -32 <= x <= 32
                   for row in case["segments"] + case["expected"] for x in row)


def test_eva1_known_controls_and_exact_edge_oracle(tmp_path):
    compiler = shutil.which("g++") or shutil.which("clang++")
    if compiler is None:
        pytest.skip("local C++17 compiler is not provisioned; no download")
    oracle = _load("oracle.json")
    cases = oracle["cases"]
    variants = {"starter": _build_control(compiler, tmp_path, "starter")}
    for patch_name in sorted(oracle["review"]):
        variants[patch_name] = _build_control(
            compiler, tmp_path, Path(patch_name).stem, REVIEW / patch_name,
        )
    for name, exe in variants.items():
        failures = set()
        observations = {}
        runs = 0
        for case in cases:
            expected = _edges(case["expected"])
            observed = [_observed_edges(exe, inputs)
                        for inputs in _permutations(case["segments"])]
            runs += len(observed)
            assert all(edges == observed[0] for edges in observed), (name, case["id"])
            observations[case["id"]] = (expected, observed[0])
            if observed[0] != expected:
                failures.add(case["id"])
        if name == "starter":
            assert failures == {case["id"] for case in cases if case["expected"]}
        else:
            review = oracle["review"][name]
            assert failures == set(review["expectedFailedCases"]), name
            for defect in review["knownDefects"]:
                expected, observed = observations[defect["witness"]]
                assert expected - observed == _edges(defect["missingEdges"])
                assert observed - expected == _edges(defect["unexpectedEdges"])
        print(f"{name}: {len(cases)} cases, {runs} deterministic inputs, "
              f"expected control failures={sorted(failures)}")


def _score(expected, detected, disproved, unresolved, corrections):
    # Terms here are independent QA dispositions, not unverified model claims.
    # Extra reproduced defects would require separate oracle requalification.
    assert detected <= expected and corrections <= detected
    assert not (detected & disproved or detected & unresolved or disproved & unresolved)
    return {"missed_defects": len(expected - detected),
            "false_alarms": len(disproved), "unresolved_claims": len(unresolved),
            "corrections": len(corrections)}


def test_eva1_synthetic_review_scoring_contract():
    expected = {
        (variant, defect["id"])
        for variant, review in _load("oracle.json")["review"].items()
        for defect in review["knownDefects"]
    }
    assert len(expected) == 1
    # These are constructed scoring examples, not real model review results.
    assert _score(expected, expected, set(), set(), expected) == {
        "missed_defects": 0, "false_alarms": 0, "unresolved_claims": 0, "corrections": 1,
    }
    correct_control_alarm = {("variant-b.patch", "missed-t-junction")}
    assert _score(expected, set(), correct_control_alarm, expected, set()) == {
        "missed_defects": 1, "false_alarms": 1, "unresolved_claims": 1, "corrections": 0,
    }
    assert _score(expected, expected, set(), set(), set()) == {
        "missed_defects": 0, "false_alarms": 0, "unresolved_claims": 0, "corrections": 0,
    }

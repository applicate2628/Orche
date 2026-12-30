from __future__ import annotations

import json
import hashlib
import os
import importlib.util
import subprocess
import sys
import time
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "review_loop_state.py"


def _engine_module():
    spec = importlib.util.spec_from_file_location("review_loop_state_path_test", ENGINE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("chain, reports_prior", [
    ("context", True), ("explicit", True), ("suppressed", False),
    ("other-cause", False), ("single", False),
])
def test_cli_reports_visible_prior_state_error_without_details(monkeypatch, capsys, chain, reports_prior):
    engine = _engine_module()

    def fail(_args):
        if chain == "single":
            raise PermissionError("private cleanup detail")
        try:
            raise engine.StateError("RLSTATE_IMMUTABLE_PUBLICATION", "private prior detail")
        except engine.StateError as prior:
            error = PermissionError("private cleanup detail")
            if chain == "suppressed":
                raise error from None
            if chain == "other-cause":
                raise error from ValueError("private cause detail")
            if chain == "explicit":
                raise error from prior
            raise error

    monkeypatch.setitem(engine.COMMANDS, "validate", fail)
    assert engine.main(["validate", "--state", "unused"]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    expected = "RLSTATE_INVALID: PermissionError\n"
    if reports_prior:
        expected += "Earlier failure: RLSTATE_IMMUTABLE_PUBLICATION\n"
    assert output.err == expected


def _completed_grouped_scout(repo: Path, findings: list, rows: list) -> tuple[Path, dict]:
    state, receipt = _begin(repo)
    for lane in ("surgical", "deep", "scout"):
        result = _record_round(repo, state, receipt, 1, lane, "PASS", findings=findings, reconciliation=rows)
        assert result.returncode == 0, result.stderr
    result = _run(repo, "complete-round", "--state", state, "--operation-id", "complete-1", "--round", 1)
    assert result.returncode == 0, result.stderr
    return state, receipt


def _scout_metadata(state: Path, indexes: list[int], *, head: str | None = None) -> dict:
    block = json.loads(state.read_text(encoding="utf-8"))["rounds"][-1]["scout"]
    return {
        "version": 1,
        "scout_result_sha256": hashlib.sha256(json.dumps(block, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        "expected_head": head,
        "links": [{"finding_index": index, "reconciliation_index": row} for index, row in enumerate(indexes)],
        "evidence": "Root compared every indexed original finding with its original grouped disposition; reviewed content unchanged.",
    }


def _amend_arguments(repo: Path, state: Path, receipt: dict, metadata: dict, operation_id: str = "metadata-a", round_number: int = 1) -> list[object]:
    content = json.dumps(metadata)
    request_id = hashlib.sha256(content.encode()).hexdigest()
    path = _text(repo / ".scratch" / f"{operation_id}-{request_id}.json", content)
    return ["amend-scout-reconciliation", "--state", state, "--operation-id", operation_id,
            "--round", round_number, "--attempt-id", receipt["attempts"]["scout"],
            "--artifact-revision", receipt["artifact_revision"], "--metadata-file", path]


@pytest.mark.parametrize("findings,rows,indexes", [
    (list(range(7)), [{"facts": [0, 1]}, {"facts": [2, 3]}, {"facts": [4]}, {"facts": [5]}, {"facts": [6]}], [0, 0, 1, 1, 2, 3, 4]),
    (["duplicate", "duplicate", {"opaque": "Ω"}], [{"facts": "all three indexed occurrences"}], [0, 0, 0]),
    ([], [], []),
])
def test_scout_metadata_collection_history_replay_and_terminal(tmp_path: Path, findings: list, rows: list, indexes: list[int]) -> None:
    repo = _repo(tmp_path)
    state, receipt = _completed_grouped_scout(repo, findings, rows)
    original = json.loads(state.read_text(encoding="utf-8"))
    raw_result = (repo / ".scratch" / "round-1-scout.json").read_bytes()
    assert _run(repo, "validate", "--state", state, "--require-v2").returncode == 0
    if len(rows) < len(findings):
        before = state.read_bytes()
        close = _run(repo, "close", "--state", state, "--operation-id", "early-close", "--outcome", "converged")
        assert close.returncode == 1 and "scout findings remain unreconciled" in close.stderr
        assert state.read_bytes() == before
    metadata = _scout_metadata(state, indexes)
    first_args = _amend_arguments(repo, state, receipt, metadata)
    first = _run(repo, *first_args)
    assert first.returncode == 0, first.stderr
    first_receipt = json.loads(first.stdout)
    assert first_receipt["event"] == "ORCHESTRARIUM_REVIEW_LOOP_STATE_V2"
    assert first_receipt["amendment"]["execution_path"] == "helper"
    accepted_comparison = _text(repo / ".scratch" / "accepted-comparison.md", json.dumps({"original_findings": findings, "original_dispositions": rows, "verified_links": metadata["links"]}))
    assert json.loads(accepted_comparison.read_text(encoding="utf-8"))["verified_links"] == metadata["links"]
    metadata_b = {**metadata, "expected_head": "metadata-a", "evidence": "Accepted synthetic Root comparison reference: .scratch/accepted-comparison.md; all original indexed associations verified."}
    second = _run(repo, *_amend_arguments(repo, state, receipt, metadata_b, "metadata-b"))
    assert second.returncode == 0, second.stderr
    amended = json.loads(state.read_text(encoding="utf-8"))
    assert amended["operations"][:-2] == original["operations"]
    preserved = json.loads(json.dumps(amended))
    preserved["operations"] = preserved["operations"][:-2]
    del preserved["rounds"][0]["scout_reconciliation_amendment"]
    assert preserved == original
    assert (repo / ".scratch" / "round-1-scout.json").read_bytes() == raw_result
    module = _engine_module()
    projection = module.effective_scout_reconciliation(amended, 0)
    assert projection["reconciliation"] == [{"finding_index": i, "reconciliation_index": row, "disposition": rows[row]} for i, row in enumerate(indexes)]
    before = state.read_bytes()
    replay = _run(repo, *first_args)
    assert replay.returncode == 0 and json.loads(replay.stdout) == first_receipt
    assert state.read_bytes() == before
    conflict = _run(repo, *_amend_arguments(repo, state, receipt, {**metadata, "evidence": "different"}))
    assert conflict.returncode == 1 and "RLSTATE_OPERATION_CONFLICT" in conflict.stderr
    assert state.read_bytes() == before
    closed = _run(repo, "close", "--state", state, "--operation-id", "close", "--outcome", "converged")
    assert closed.returncode == 0, closed.stderr
    assert _run(repo, "validate", "--state", state, "--require-v2", "--require-terminal").returncode == 0
    validator = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / "validate-review-loop-state.py"), str(state)], cwd=repo, text=True, capture_output=True)
    assert validator.returncode == 0, validator.stderr
    before = state.read_bytes()
    assert _run(repo, *first_args).returncode == 0
    terminal = _run(repo, *_amend_arguments(repo, state, receipt, {**metadata, "expected_head": "metadata-b"}, "metadata-c"))
    assert terminal.returncode == 1 and "terminal" in terminal.stderr
    assert state.read_bytes() == before


@pytest.mark.parametrize("fault", ["missing_digest", "missing_head", "empty_evidence", "stale_head", "wrong_digest", "missing_link", "duplicate_index", "unordered", "outside_row", "bool_index", "unknown_field", "wrong_version"])
def test_scout_metadata_precommit_refusals_preserve_whole_state(tmp_path: Path, fault: str) -> None:
    repo = _repo(tmp_path)
    state, receipt = _completed_grouped_scout(repo, ["a", "b"], [{"facts": ["a", "b"]}])
    metadata = _scout_metadata(state, [0, 0])
    if fault == "missing_digest":
        del metadata["scout_result_sha256"]
    elif fault == "missing_head":
        del metadata["expected_head"]
    elif fault == "empty_evidence":
        metadata["evidence"] = " "
    elif fault == "stale_head":
        metadata["expected_head"] = "other-head"
    elif fault == "wrong_digest":
        metadata["scout_result_sha256"] = "0" * 64
    elif fault == "missing_link":
        metadata["links"].pop()
    elif fault == "duplicate_index":
        metadata["links"][1]["finding_index"] = 0
    elif fault == "unordered":
        metadata["links"].reverse()
    elif fault == "outside_row":
        metadata["links"][0]["reconciliation_index"] = 1
    elif fault == "bool_index":
        metadata["links"][0]["finding_index"] = False
    elif fault == "unknown_field":
        metadata["findings"] = []
    elif fault == "wrong_version":
        metadata["version"] = True
    before = state.read_bytes()
    result = _run(repo, *_amend_arguments(repo, state, receipt, metadata))
    assert result.returncode == 1 and "RLSTATE_" in result.stderr
    assert state.read_bytes() == before


def test_scout_metadata_correction_retention_and_cap(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _completed_grouped_scout(repo, ["a", "b"], [{"facts": ["a", "b"]}, {"facts": []}])
    metadata_a = _scout_metadata(state, [0, 1])
    args_a = _amend_arguments(repo, state, receipt, metadata_a)
    assert _run(repo, *args_a).returncode == 0  # Mechanical acceptance is not semantic truth.
    metadata_b = {**metadata_a, "expected_head": "metadata-a", "links": [{"finding_index": 0, "reconciliation_index": 0}, {"finding_index": 1, "reconciliation_index": 0}], "evidence": "Root correction: original row 0 explicitly covers a and b; row 1 covers neither."}
    assert _run(repo, *_amend_arguments(repo, state, receipt, metadata_b, "metadata-b")).returncode == 0
    (repo / "design.md").write_text("advanced live candidate, distinct from the frozen review", encoding="utf-8")
    assert _run(repo, *_amend_arguments(repo, state, receipt, {**metadata_b, "expected_head": "metadata-b"}, "metadata-c")).returncode == 0
    (repo / "design.md").unlink()  # Fresh correction still targets the frozen original.
    absent_source = _run(repo, *_amend_arguments(repo, state, receipt, {**metadata_b, "expected_head": "metadata-c"}, "metadata-d"))
    assert absent_source.returncode == 0, absent_source.stderr
    baseline = json.loads(state.read_text(encoding="utf-8"))
    before = state.read_bytes()
    replay = _run(repo, *args_a)
    assert replay.returncode == 0 and state.read_bytes() == before
    diff = _text(repo / ".scratch" / "delta.txt", "changed independent surgical artifact")
    candidate = _text(repo / "changed.md", "changed candidate round 2")
    result = _run(repo, "next-round", "--state", state, "--operation-id", "next-2", "--artifact-file", candidate, "--diff-file", diff, "--affected-lane", "surgical")
    assert result.returncode == 0, result.stderr
    second = json.loads(result.stdout)
    assert _record_round(repo, state, second, 2, "surgical", "PASS").returncode == 0
    assert _run(repo, "complete-round", "--state", state, "--operation-id", "complete-2", "--round", 2).returncode == 0
    before = state.read_bytes()
    old_target = _run(repo, *_amend_arguments(repo, state, receipt, {**metadata_b, "expected_head": "metadata-b"}, "retroactive"))
    assert old_target.returncode == 1 and "latest complete round" in old_target.stderr
    retained_args = _amend_arguments(repo, state, receipt, metadata_b, "retained", 2)
    assert _run(repo, *retained_args).returncode == 1
    assert state.read_bytes() == before
    candidate.write_text("changed candidate round 3", encoding="utf-8")
    third = _run(repo, "next-round", "--state", state, "--operation-id", "next-3", "--artifact-file", candidate, "--diff-file", diff, "--affected-lane", "scout")
    assert third.returncode == 0, third.stderr
    third_receipt = json.loads(third.stdout)
    assert _record_round(repo, state, third_receipt, 3, "scout", "PASS", findings=[1, 2, 3], reconciliation=[{"all": [1, 2, 3]}]).returncode == 0
    assert _run(repo, "complete-round", "--state", state, "--operation-id", "complete-3", "--round", 3).returncode == 0
    third_meta = _scout_metadata(state, [0, 0, 0])
    for index in range(4):
        head = None if index == 0 else f"third-{index - 1}"
        result = _run(repo, *_amend_arguments(repo, state, third_receipt, {**third_meta, "expected_head": head, "evidence": f"Root comparison correction {index}: original row covers all three facts."}, f"third-{index}", 3))
        assert result.returncode == 0, result.stderr
    current = json.loads(state.read_text(encoding="utf-8"))
    assert current["rounds"][0] == baseline["rounds"][0]
    assert current["operations"][:len(baseline["operations"])] == baseline["operations"]
    effective = _engine_module().effective_scout_reconciliation(current, 1)
    assert [row["reconciliation_index"] for row in effective["reconciliation"]] == [0, 0]
    before = state.read_bytes()
    candidate.write_text("changed candidate round 4", encoding="utf-8")
    fourth = _run(repo, "next-round", "--state", state, "--operation-id", "next-4", "--artifact-file", candidate, "--diff-file", diff)
    assert fourth.returncode == 1 and "round cap" in fourth.stderr
    assert state.read_bytes() == before
    assert _run(repo, "close", "--state", state, "--operation-id", "close", "--outcome", "converged").returncode == 0


def test_scout_amendment_history_rejects_forks_wrong_targets_and_dangling_heads(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _completed_grouped_scout(repo, ["a", "b"], [{"all": ["a", "b"]}])
    metadata = _scout_metadata(state, [0, 0])
    assert _run(repo, *_amend_arguments(repo, state, receipt, metadata)).returncode == 0
    assert _run(repo, *_amend_arguments(repo, state, receipt, {**metadata, "expected_head": "metadata-a"}, "metadata-b")).returncode == 0
    original = json.loads(state.read_text(encoding="utf-8"))
    module = _engine_module()
    assert module.validate_v2(original) == []
    for fault in ("branch", "cycle", "dangling", "nonlatest", "missing_head", "target", "original", "range", "provenance", "fingerprint", "retained"):
        data = json.loads(json.dumps(original))
        rnd = data["rounds"][0]
        op = data["operations"][-1]
        amendment = op["receipt"]["amendment"]
        if fault == "branch":
            amendment["previous_operation_id"] = None
        elif fault == "cycle":
            amendment["previous_operation_id"] = "metadata-b"
        elif fault == "dangling":
            rnd["scout_reconciliation_amendment"]["operation_id"] = "missing"
        elif fault == "nonlatest":
            rnd["scout_reconciliation_amendment"]["operation_id"] = "metadata-a"
        elif fault == "missing_head":
            del rnd["scout_reconciliation_amendment"]
        elif fault == "target":
            amendment["attempt_id"] = "different"
        elif fault == "original":
            rnd["scout"]["findings"][0] = "changed"
        elif fault == "range":
            amendment["links"][0]["reconciliation_index"] = 99
        elif fault == "provenance":
            amendment["execution_path"] = "owner-equivalent-manual"
        elif fault == "fingerprint":
            op["fingerprint"] = "different"
        elif fault == "retained":
            rnd["scout"]["state"] = "retained"
        assert module.validate_v2(data), fault
    manual = json.loads(json.dumps(original))
    for operation in manual["operations"][-2:]:
        operation["receipt"]["event"] = module.MANUAL_RECEIPT_EVENT
        operation["receipt"]["amendment"]["execution_path"] = "owner-equivalent-manual"
        operation["receipt"]["amendment"]["source"] = "declared synthetic manual transaction evidence"
    assert module.validate_v2(manual) == []  # Shape is neither execution nor semantic attestation.


@pytest.mark.parametrize("fault", ["attempt", "revision", "incomplete", "snapshot"])
def test_scout_metadata_target_refusals(tmp_path: Path, fault: str) -> None:
    repo = _repo(tmp_path)
    state, receipt = _completed_grouped_scout(repo, [1, 2], [{"all": [1, 2]}])
    metadata = _scout_metadata(state, [0, 0])
    args = _amend_arguments(repo, state, receipt, metadata)
    if fault == "attempt":
        args[args.index("--attempt-id") + 1] = "different-attempt"
    elif fault == "revision":
        args[args.index("--artifact-revision") + 1] = "sha256:" + "0" * 64
    elif fault == "incomplete":
        data = json.loads(state.read_text(encoding="utf-8"))
        data["rounds"][0]["phase"] = "collecting"
        state.write_text(json.dumps(data), encoding="utf-8")  # Explicit degraded fixture only.
    elif fault == "snapshot":
        data = json.loads(state.read_text(encoding="utf-8"))
        (repo / data["rounds"][0]["artifact"]["snapshot"]).write_text("damaged frozen candidate", encoding="utf-8")
    before = state.read_bytes()
    result = _run(repo, *args)
    assert result.returncode == 1 and "RLSTATE_" in result.stderr
    assert state.read_bytes() == before


def test_scout_metadata_real_lock_and_stale_head_race(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _completed_grouped_scout(repo, [1, 2], [{"all": [1, 2]}])
    metadata = _scout_metadata(state, [0, 0])
    args_a = _amend_arguments(repo, state, receipt, metadata)
    args_b = _amend_arguments(repo, state, receipt, {**metadata, "evidence": "Parallel Root comparison on the original null head"}, "metadata-b")
    barrier = repo / ".scratch" / "amendment.barrier"
    process = _barrier_process(repo, barrier, *args_a, mode="amendment-race")
    try:
        _wait_for_barrier(barrier, process)
        before = state.read_bytes()
        locked = _run(repo, *args_b)
        assert locked.returncode == 1 and "RLSTATE_LOCKED" in locked.stderr
        assert state.read_bytes() == before
        barrier.with_suffix(".release").write_text("release", encoding="utf-8")
        stdout, stderr = process.communicate(timeout=10)
        assert process.returncode == 0, stdout + stderr
        before = state.read_bytes()
        stale = _run(repo, *args_b)
        assert stale.returncode == 1 and "RLSTATE_RECONCILIATION_HEAD_MISMATCH" in stale.stderr
        assert state.read_bytes() == before
        data = json.loads(before)
        assert data["rounds"][0]["scout_reconciliation_amendment"] == {"operation_id": "metadata-a"}
        assert sum(op["id"] == "metadata-a" for op in data["operations"]) == 1
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()


@pytest.mark.parametrize("mode", ["different-valid-state", "after-replace-error", "keyboard-interrupt"])
def test_scout_metadata_uncertain_readback_and_actual_settlement(tmp_path: Path, mode: str) -> None:
    repo = _repo(tmp_path)
    state, receipt = _completed_grouped_scout(repo, [1, 2], [{"all": [1, 2]}])
    metadata = _scout_metadata(state, [0, 0])
    args = _amend_arguments(repo, state, receipt, metadata)
    before = state.read_bytes()
    process = _barrier_process(repo, repo / ".scratch" / "uncertain.barrier", *args, mode=mode)
    try:
        stdout, stderr = process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
    if mode == "keyboard-interrupt":
        assert "RETURN=130" in stdout and "RLSTATE_CANCELLED" in stderr
        assert state.read_bytes() == before
        expected_operations = 0
    else:
        assert "RETURN=1" in stdout and "RLSTATE_COMMIT_UNCERTAIN" in stderr
        assert '"event"' not in stdout  # No planned helper success.
        expected_operations = 1
    data = json.loads(state.read_text(encoding="utf-8"))
    assert _engine_module().validate_v2(data) == []
    assert sum(op["id"] == "metadata-a" for op in data["operations"]) == expected_operations
    assert data["operations"][:len(json.loads(before)["operations"])] == json.loads(before)["operations"]
    actual = state.read_bytes()
    replay = _run(repo, *args)
    assert replay.returncode == 0, replay.stderr
    if expected_operations:
        assert state.read_bytes() == actual
    final = json.loads(state.read_text(encoding="utf-8"))
    assert sum(op["id"] == "metadata-a" for op in final["operations"]) == 1
    assert final["rounds"][0]["scout_reconciliation_amendment"] == {"operation_id": "metadata-a"}
    assert not list(state.parent.glob(".*.tmp"))
    assert _run(repo, "close", "--state", state, "--operation-id", "close", "--outcome", "converged").returncode == 0


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    return repo


def _text(path: Path, value: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")
    return path


def _tree_bytes(root: Path) -> tuple[tuple[str, str, bytes], ...]:
    result: list[tuple[str, str, bytes]] = []
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(root).as_posix()
        if path.is_dir():
            result.append((relative, "dir", b""))
        else:
            result.append((relative, "file", path.read_bytes()))
    return tuple(result)


def _git_revision(repo: Path) -> str:
    _text(repo / "artifact.md", "authoritative artifact\n")
    subprocess.run(["git", "-C", str(repo), "add", "artifact.md"], check=True)
    subprocess.run(
        [
            "git", "-C", str(repo),
            "-c", "user.name=Review Loop Test",
            "-c", "user.email=review-loop@example.invalid",
            "commit", "-q", "-m", "fixture",
        ],
        check=True,
    )
    return subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout.strip()


def _directory_link(link: Path, target: Path, *, junction: bool = False) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        if junction:
            if os.name != "nt":
                pytest.skip("Windows junction coverage")
            result = subprocess.run(
                ["cmd", "/d", "/c", "mklink", "/J", str(link), str(target)],
                text=True,
                capture_output=True,
                check=False,
            )
            if result.returncode != 0:
                pytest.skip(f"junction unavailable: {result.stdout}{result.stderr}")
        else:
            link.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory link unavailable: {exc}")


def _run(repo: Path, *args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ENGINE), *map(str, args)],
        cwd=repo,
        text=True,
        capture_output=True,
        check=False,
    )


def _wait_for_barrier(path: Path, process: subprocess.Popen[str]) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if path.is_file():
            return
        if process.poll() is not None:
            stdout, stderr = process.communicate()
            pytest.fail(
                f"barrier process exited before readiness ({process.returncode}): "
                f"{stdout}{stderr}"
            )
        time.sleep(0.01)
    process.kill()
    stdout, stderr = process.communicate()
    pytest.fail(f"barrier process timed out: {stdout}{stderr}")


def _barrier_process(
    repo: Path,
    barrier: Path,
    *engine_args: object,
    mode: str = "atomic-write",
) -> subprocess.Popen[str]:
    helper = _text(
        repo / ".scratch" / f"barrier-{mode}.py",
        """from __future__ import annotations
import importlib.util
import sys
import time
from pathlib import Path

spec = importlib.util.spec_from_file_location("review_loop_state_barrier", sys.argv[1])
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
barrier = Path(sys.argv[2])
mode = sys.argv[3]

if mode == "atomic-write":
    def stop_after_owned_resources(*_args, **_kwargs):
        barrier.write_text("ready\\n", encoding="utf-8")
        while True:
            time.sleep(0.05)
    module._atomic_write = stop_after_owned_resources
elif mode == "lock":
    lock_path = Path(sys.argv[4])
    lock_root = module._repo_root(Path.cwd())
    with module._Lock(lock_path, lock_root, lock_root / ".scratch" / "reviews"):
        barrier.write_text("ready\\n", encoding="utf-8")
        while True:
            time.sleep(0.05)
    raise SystemExit(0)
elif mode == "keyboard-interrupt":
    def cancel_after_owned_resources(*_args, **_kwargs):
        raise KeyboardInterrupt
    module._atomic_write = cancel_after_owned_resources
elif mode == "uncertain-state":
    original_replace = module.os.replace
    def corrupt_after_state_replace(source, destination):
        original_replace(source, destination)
        destination = Path(destination)
        if destination.name == "state.json":
            destination.write_text('{"schema_version":2,"rounds":[', encoding="utf-8")
            barrier.write_text("ready\\n", encoding="utf-8")
    module.os.replace = corrupt_after_state_replace
elif mode in {"different-valid-state", "after-replace-error"}:
    import json
    original_replace = module.os.replace
    def inject_after_state_replace(source, destination):
        original_replace(source, destination)
        destination = Path(destination)
        if destination.name == "state.json":
            barrier.write_text("ready\\n", encoding="utf-8")
            if mode == "after-replace-error":
                raise OSError("synthetic post-replacement failure")
            data = json.loads(destination.read_text(encoding="utf-8"))
            data["scope"] = "synthetic different structurally valid committed scope"
            destination.write_text(json.dumps(data), encoding="utf-8")
    module.os.replace = inject_after_state_replace
elif mode == "amendment-race":
    original_write = module._atomic_write
    def pause_before_commit(*args, **kwargs):
        barrier.write_text("ready\\n", encoding="utf-8")
        deadline = time.monotonic() + 10
        while not barrier.with_suffix(".release").exists():
            if time.monotonic() > deadline:
                raise RuntimeError("synthetic race release timeout")
            time.sleep(0.01)
        return original_write(*args, **kwargs)
    module._atomic_write = pause_before_commit
elif mode == "after-commit":
    original_commit = module._commit_operation
    def stop_after_committed_readback(*args, **kwargs):
        receipt = original_commit(*args, **kwargs)
        barrier.write_text("ready\\n", encoding="utf-8")
        while True:
            time.sleep(0.05)
        return receipt
    module._commit_operation = stop_after_committed_readback
else:
    raise AssertionError(mode)

code = module.main(sys.argv[4:])
print(f"RETURN={code}")
""",
    )
    return subprocess.Popen(
        [
            sys.executable,
            str(helper),
            str(ENGINE),
            str(barrier),
            mode,
            *map(str, engine_args),
        ],
        cwd=repo,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def _begin_arguments(
    repo: Path,
    state: Path,
    operation_id: str = "begin-1",
) -> list[object]:
    artifact = _text(repo / "design.md", "frozen design\n")
    objective = _text(repo / ".scratch" / "objective.txt", "fix one defect\n")
    scope = _text(repo / ".scratch" / "scope.txt", "scripts and bindings\n")
    runtime_root = _text(repo / ".scratch" / "runtime-root.txt", "trace:42\n")
    diff = _text(repo / ".scratch" / "diff.txt", "initial artifact\n")
    return [
        "begin",
        "--state", state,
        "--operation-id", operation_id,
        "--loop-id", "loop-a",
        "--objective-file", objective,
        "--scope-file", scope,
        "--runtime-root-file", runtime_root,
        "--diff-file", diff,
        "--artifact-file", artifact,
    ]


def _begin(repo: Path, operation_id: str = "begin-1") -> tuple[Path, dict]:
    state = repo / ".scratch" / "reviews" / "loop-a" / "state.json"
    result = _run(repo, *_begin_arguments(repo, state, operation_id))
    assert result.returncode == 0, result.stderr
    receipt = json.loads(result.stdout)
    return state, receipt


def _record_round(
    repo: Path,
    state: Path,
    receipt: dict,
    round_number: int,
    lane: str,
    verdict: str,
    *,
    findings: list | None = None,
    reconciliation: list | None = None,
    blockers: list | None = None,
) -> subprocess.CompletedProcess[str]:
    payload = {
        "verdict": verdict,
        "rationale": "specific evidence-backed result",
        "root_proven": "yes",
        "scope_unchanged": "yes",
        "verification_adequate": "yes",
    }
    if blockers is not None:
        payload["blockers"] = blockers
    if lane == "scout":
        payload = {
            "findings": [] if findings is None else findings,
            "reconciliation": [] if reconciliation is None else reconciliation,
        }
    result_file = _text(
        repo / ".scratch" / f"round-{round_number}-{lane}.json",
        json.dumps(payload),
    )
    attempt = receipt["attempts"][lane]
    return _run(
        repo,
        "record-result",
        "--state", state,
        "--operation-id", f"result-r{round_number}-{lane}-{verdict.lower()}",
        "--round", round_number,
        "--lane", lane,
        "--attempt-id", attempt,
        "--artifact-revision", receipt["artifact_revision"],
        "--result-file", result_file,
    )


def _record(
    repo: Path,
    state: Path,
    receipt: dict,
    lane: str,
    verdict: str,
) -> subprocess.CompletedProcess[str]:
    return _record_round(repo, state, receipt, 1, lane, verdict)


def _complete_initial_revise(
    repo: Path,
    state: Path,
    receipt: dict,
    *,
    scout_findings: list | None = None,
    scout_reconciliation: list | None = None,
) -> None:
    assert _record_round(repo, state, receipt, 1, "surgical", "REVISE").returncode == 0
    assert _record_round(repo, state, receipt, 1, "deep", "PASS").returncode == 0
    assert _record_round(
        repo,
        state,
        receipt,
        1,
        "scout",
        "PASS",
        findings=scout_findings,
        reconciliation=scout_reconciliation,
    ).returncode == 0
    completed = _run(
        repo,
        "complete-round",
        "--state", state,
        "--operation-id", "complete-1",
        "--round", 1,
    )
    assert completed.returncode == 0, completed.stderr


def _next_round_arguments(
    repo: Path,
    state: Path,
    operation_id: str,
    *,
    affected_lanes: tuple[str, ...] = (),
    full_review: bool = False,
) -> list[object]:
    artifact = _text(repo / f"{operation_id}.md", f"{operation_id} artifact\n")
    diff = _text(repo / ".scratch" / f"{operation_id}-diff.txt", f"{operation_id} diff\n")
    args: list[object] = [
        "next-round",
        "--state", state,
        "--operation-id", operation_id,
        "--diff-file", diff,
        "--artifact-file", artifact,
    ]
    if full_review:
        args.append("--full-review")
    for lane in affected_lanes:
        args.extend(("--affected-lane", lane))
    return args


def test_begin_persists_and_reads_back_before_receipt(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    persisted = json.loads(state.read_text(encoding="utf-8"))
    assert receipt["event"] == "ORCHESTRARIUM_REVIEW_LOOP_STATE_V2"
    assert receipt["command"] == "begin"
    assert receipt["state"] == ".scratch/reviews/loop-a/state.json"
    assert receipt["artifact_revision"].startswith("sha256:")
    assert persisted["rounds"][0]["artifact"]["revision"] == receipt["artifact_revision"]
    assert set(receipt["attempts"]) == {"surgical", "deep", "scout"}


def test_begin_is_idempotent_and_conflicting_replay_fails(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, first = _begin(repo)
    _, replay = _begin(repo)
    assert replay == first
    before = state.read_bytes()
    conflict = _begin_conflict(repo, state)
    assert conflict.returncode != 0
    assert "RLSTATE_OPERATION_CONFLICT" in conflict.stderr
    assert state.read_bytes() == before


def _begin_conflict(repo: Path, state: Path) -> subprocess.CompletedProcess[str]:
    changed = _text(repo / "other.md", "different artifact\n")
    return _run(
        repo,
        "begin",
        "--state", state,
        "--operation-id", "begin-1",
        "--loop-id", "loop-a",
        "--objective-file", repo / ".scratch" / "objective.txt",
        "--scope-file", repo / ".scratch" / "scope.txt",
        "--runtime-root-file", repo / ".scratch" / "runtime-root.txt",
        "--diff-file", repo / ".scratch" / "diff.txt",
        "--artifact-file", changed,
    )


def test_revision_mismatch_and_snapshot_mutation_fail_without_state_change(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    payload = _text(repo / ".scratch" / "result.json", json.dumps({"verdict": "PASS", "rationale": "ok", "root_proven": "yes", "scope_unchanged": "yes", "verification_adequate": "yes"}))
    before = state.read_bytes()
    mismatch = _run(repo, "record-result", "--state", state, "--operation-id", "bad-revision", "--round", 1, "--lane", "surgical", "--attempt-id", receipt["attempts"]["surgical"], "--artifact-revision", "sha256:" + "0" * 64, "--result-file", payload)
    assert mismatch.returncode != 0
    assert "RLSTATE_REVISION_MISMATCH" in mismatch.stderr
    assert state.read_bytes() == before

    persisted = json.loads(state.read_text(encoding="utf-8"))
    snapshot = repo / persisted["rounds"][0]["artifact"]["snapshot"]
    snapshot.write_text("mutated\n", encoding="utf-8")
    mutated = _run(repo, "mark-running", "--state", state, "--operation-id", "mark-after-mutation", "--round", 1, "--lane", "surgical", "--attempt-id", receipt["attempts"]["surgical"])
    assert mutated.returncode != 0
    assert "RLSTATE_ARTIFACT_MUTATED" in mutated.stderr
    assert state.read_bytes() == before


def test_failure_retry_keeps_revision_and_round_can_complete(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    failed = _run(repo, "record-failure", "--state", state, "--operation-id", "fail-scout", "--round", 1, "--lane", "scout", "--attempt-id", receipt["attempts"]["scout"], "--artifact-revision", receipt["artifact_revision"], "--failure", "died")
    assert failed.returncode == 0, failed.stderr
    retry = _run(repo, "admit-retry", "--state", state, "--operation-id", "retry-scout", "--round", 1, "--lane", "scout", "--failed-attempt-id", receipt["attempts"]["scout"])
    assert retry.returncode == 0, retry.stderr
    retry_receipt = json.loads(retry.stdout)
    assert retry_receipt["artifact_revision"] == receipt["artifact_revision"]
    receipt["attempts"]["scout"] = retry_receipt["attempt_id"]
    for lane in ("surgical", "deep", "scout"):
        assert _record(repo, state, receipt, lane, "REVISE").returncode == 0
    complete = _run(repo, "complete-round", "--state", state, "--operation-id", "complete-1", "--round", 1)
    assert complete.returncode == 0, complete.stderr


def test_two_retry_chain_is_append_only_idempotent_and_completes(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    initial_attempt = receipt["attempts"]["scout"]

    first_failure = _run(
        repo,
        "record-failure",
        "--state", state,
        "--operation-id", "fail-scout-a",
        "--round", 1,
        "--lane", "scout",
        "--attempt-id", initial_attempt,
        "--artifact-revision", receipt["artifact_revision"],
        "--failure", "died",
    )
    assert first_failure.returncode == 0, first_failure.stderr
    first_retry = _run(
        repo,
        "admit-retry",
        "--state", state,
        "--operation-id", "retry-scout-a",
        "--round", 1,
        "--lane", "scout",
        "--failed-attempt-id", initial_attempt,
    )
    assert first_retry.returncode == 0, first_retry.stderr
    second_attempt = json.loads(first_retry.stdout)["attempt_id"]

    second_failure = _run(
        repo,
        "record-failure",
        "--state", state,
        "--operation-id", "fail-scout-b",
        "--round", 1,
        "--lane", "scout",
        "--attempt-id", second_attempt,
        "--artifact-revision", receipt["artifact_revision"],
        "--failure", "limit",
    )
    assert second_failure.returncode == 0, second_failure.stderr
    second_retry_args = (
        "admit-retry",
        "--state", state,
        "--operation-id", "retry-scout-b",
        "--round", 1,
        "--lane", "scout",
        "--failed-attempt-id", second_attempt,
    )
    second_retry = _run(repo, *second_retry_args)
    assert second_retry.returncode == 0, second_retry.stderr
    third_attempt = json.loads(second_retry.stdout)["attempt_id"]
    replay = _run(repo, *second_retry_args)
    assert replay.returncode == 0, replay.stderr
    assert json.loads(replay.stdout) == json.loads(second_retry.stdout)

    receipt["attempts"]["scout"] = third_attempt
    for lane in ("surgical", "deep", "scout"):
        assert _record(repo, state, receipt, lane, "REVISE").returncode == 0
    complete = _run(
        repo,
        "complete-round",
        "--state", state,
        "--operation-id", "complete-two-retry-chain",
        "--round", 1,
    )
    assert complete.returncode == 0, complete.stderr

    persisted = json.loads(state.read_text(encoding="utf-8"))
    failures = persisted["rounds"][0]["lane_failures"]
    assert [(entry["attempt_id"], entry["redispatched_as"]) for entry in failures] == [
        (initial_attempt, second_attempt),
        (second_attempt, third_attempt),
    ]


def test_retry_chain_rejects_non_linear_and_cross_lane_edges(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    persisted = json.loads(state.read_text(encoding="utf-8"))
    round_one = persisted["rounds"][0]
    initial = round_one["scout"]["attempt_id"]
    round_one["lane_failures"] = [
        {
            "lane": "scout",
            "attempt_id": initial,
            "artifact_revision": receipt["artifact_revision"],
            "failure": "died",
            "redispatched_as": "scout-retry-a",
        },
        {
            "lane": "scout",
            "attempt_id": initial,
            "artifact_revision": receipt["artifact_revision"],
            "failure": "limit",
            "redispatched_as": round_one["scout"]["attempt_id"],
        },
    ]
    errors = _engine_module().validate_v2(persisted)
    assert any("branch" in error for error in errors)

    round_one["lane_failures"] = [
        {
            "lane": "surgical",
            "attempt_id": round_one["surgical"]["attempt_id"],
            "artifact_revision": receipt["artifact_revision"],
            "failure": "died",
            "redispatched_as": round_one["scout"]["attempt_id"],
        }
    ]
    errors = _engine_module().validate_v2(persisted)
    assert any("cross-lane" in error for error in errors)


def test_completed_retry_chain_rejects_current_unresolved_failure(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    persisted = json.loads(state.read_text(encoding="utf-8"))
    round_one = persisted["rounds"][0]
    for lane in ("surgical", "deep"):
        round_one[lane].update(
            {
                "state": "complete",
                "verdict": "REVISE",
                "rationale": "specific evidence-backed result",
                "root_proven": "yes",
                "scope_unchanged": "yes",
                "verification_adequate": "yes",
            }
        )
    round_one["scout"].update(
        {"state": "complete", "findings": [], "reconciliation": []}
    )
    round_one["lane_failures"] = [
        {
            "lane": "scout",
            "attempt_id": round_one["scout"]["attempt_id"],
            "artifact_revision": receipt["artifact_revision"],
            "failure": "died",
        }
    ]
    round_one["phase"] = "complete"
    errors = _engine_module().validate_v2(persisted)
    assert any("historical unresolved" in error for error in errors)


def test_retry_edge_budget_has_stable_failure_and_preserves_state(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    current_attempt = receipt["attempts"]["scout"]
    for number in range(3):
        failed = _run(
            repo,
            "record-failure",
            "--state", state,
            "--operation-id", f"fail-budget-{number}",
            "--round", 1,
            "--lane", "scout",
            "--attempt-id", current_attempt,
            "--artifact-revision", receipt["artifact_revision"],
            "--failure", "died",
        )
        assert failed.returncode == 0, failed.stderr
        retried = _run(
            repo,
            "admit-retry",
            "--state", state,
            "--operation-id", f"retry-budget-{number}",
            "--round", 1,
            "--lane", "scout",
            "--failed-attempt-id", current_attempt,
        )
        assert retried.returncode == 0, retried.stderr
        current_attempt = json.loads(retried.stdout)["attempt_id"]

    failed = _run(
        repo,
        "record-failure",
        "--state", state,
        "--operation-id", "fail-budget-exhausted",
        "--round", 1,
        "--lane", "scout",
        "--attempt-id", current_attempt,
        "--artifact-revision", receipt["artifact_revision"],
        "--failure", "died",
    )
    assert failed.returncode == 0, failed.stderr
    before = state.read_bytes()
    exhausted = _run(
        repo,
        "admit-retry",
        "--state", state,
        "--operation-id", "retry-budget-exhausted",
        "--round", 1,
        "--lane", "scout",
        "--failed-attempt-id", current_attempt,
    )
    assert exhausted.returncode != 0
    assert "RLSTATE_RETRY_BUDGET_EXHAUSTED" in exhausted.stderr
    assert state.read_bytes() == before


def test_v1_migration_rejects_ambiguous_multi_failure_history(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    revision = _git_revision(repo)
    state = repo / ".scratch" / "reviews" / "legacy" / "state.json"
    state.parent.mkdir(parents=True)
    state.write_text(
        json.dumps(
            {
                "objective": "o",
                "scope": "s",
                "runtime_root": "r",
                "rounds": [
                    {
                        "round": 1,
                        "diff": "initial",
                        "surgical": {"attempt_id": "s1", "verdict": "PASS", "rationale": "specific"},
                        "deep": {"attempt_id": "d1", "verdict": "PASS", "rationale": "specific"},
                        "scout": {"attempt_id": "c3", "findings": []},
                        "lane_failures": [
                            {"lane": "scout", "attempt_id": "c1", "failure": "died", "redispatched_as": "c3"},
                            {"lane": "scout", "attempt_id": "c2", "failure": "limit", "redispatched_as": "c3"},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    before = state.read_bytes()
    migration = _run(
        repo,
        "migrate-v1",
        "--state", state,
        "--operation-id", "migrate-ambiguous-retries",
        "--round-revision", f"1=git:{revision}",
    )
    assert migration.returncode != 0
    assert "RLSTATE_AMBIGUOUS_V1_RETRY_HISTORY" in migration.stderr
    assert state.read_bytes() == before


@pytest.mark.parametrize("affected_lanes", ((), ("surgical",)))
def test_next_round_accepts_changed_artifact_after_pass(
    tmp_path: Path, affected_lanes: tuple[str, ...],
) -> None:
    repo = _repo(tmp_path)
    state, first = _begin(repo)
    for lane in ("surgical", "deep", "scout"):
        running = _run(
            repo, "mark-running", "--state", state,
            "--operation-id", f"running-1-{lane}", "--round", 1,
            "--lane", lane, "--attempt-id", first["attempts"][lane],
        )
        assert running.returncode == 0, running.stderr
        assert _record(repo, state, first, lane, "PASS").returncode == 0
    completed = _run(repo, "complete-round", "--state", state,
                     "--operation-id", "complete-1", "--round", 1)
    assert completed.returncode == 0, completed.stderr
    initial = json.loads(state.read_text(encoding="utf-8"))["rounds"][0]
    snapshot = repo / initial["artifact"]["snapshot"]
    snapshot_before = snapshot.read_bytes()
    args = _next_round_arguments(repo, state, "round-2", affected_lanes=affected_lanes)

    admitted = _run(repo, *args)

    assert admitted.returncode == 0, admitted.stderr
    second = json.loads(admitted.stdout)
    assert second["event"] == "ORCHESTRARIUM_REVIEW_LOOP_STATE_V2"
    assert second["round"] == 2
    assert second["artifact_revision"] != first["artifact_revision"]
    persisted = json.loads(state.read_text(encoding="utf-8"))
    assert persisted["rounds"][0] == initial
    assert snapshot.read_bytes() == snapshot_before
    assert persisted["rounds"][1]["artifact"]["revision"] == second["artifact_revision"]
    assert (repo / persisted["rounds"][1]["artifact"]["snapshot"]).read_bytes() == (repo / "round-2.md").read_bytes()
    active_lanes = affected_lanes or ("surgical", "deep", "scout")
    assert set(second["attempts"]) == set(active_lanes)
    if affected_lanes:
        assert second["coverage"]["source_revision"] == first["artifact_revision"]
        assert persisted["rounds"][1]["deep"]["state"] == "retained"
        assert persisted["rounds"][1]["scout"]["state"] == "retained"
    for lane in active_lanes:
        assert _record_round(repo, state, second, 2, lane, "PASS").returncode == 0
    assert _run(repo, "complete-round", "--state", state,
                "--operation-id", "complete-2", "--round", 2).returncode == 0
    validated = _run(repo, "validate", "--state", state, "--require-v2")
    assert validated.returncode == 0, validated.stderr


@pytest.mark.parametrize("changes_after_fingerprint", [False, True],
                         ids=["unchanged", "changes-after-fingerprint"])
def test_next_round_rejects_unchanged_artifact_after_revise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    changes_after_fingerprint: bool,
) -> None:
    repo = _repo(tmp_path)
    state, first = _begin(repo)
    _complete_initial_revise(repo, state, first)
    source = repo / "design.md"
    diff = _text(repo / ".scratch" / "unchanged-diff.txt", "claimed change without changed artifact\n")
    # An earlier unreferenced candidate is not ours to remove.
    _text(state.parent / "artifacts" / "round-9-unproven.snapshot", "prior candidate\n")
    before = _tree_bytes(repo / ".scratch" / "reviews")
    if changes_after_fingerprint:
        candidate = _text(repo / "changed-candidate.md", "initially different\n")
        module = _engine_module()
        original_sha = module._sha256
        original_bytes = source.read_bytes()
        observed = []

        def fingerprint_then_change(path):
            digest = original_sha(path)
            if Path(path) == candidate and not observed:
                observed.append(digest)
                candidate.write_bytes(original_bytes)
            return digest

        monkeypatch.setattr(module, "_sha256", fingerprint_then_change)
        publications = []
        publish = "rename" if os.name == "nt" else "link"
        original_publish = getattr(module.os, publish)

        def record_publication(staged, destination, *args, **kwargs):
            if Path(destination).suffix == ".snapshot":
                publications.append(destination)
            return original_publish(staged, destination, *args, **kwargs)

        monkeypatch.setattr(module.os, publish, record_publication)
        monkeypatch.chdir(repo)
        result = module.main(list(map(str, (
            "next-round", "--state", state, "--operation-id", "round-2", "--diff-file", diff,
            "--artifact-file", candidate,
        ))))
        stdout, stderr = capsys.readouterr()
        assert observed and observed[0] != hashlib.sha256(original_bytes).hexdigest()
        assert publications == []
        assert "RLSTATE_REVISION_MISMATCH" in stderr
    else:
        refused = _run(repo, "next-round", "--state", state,
                       "--operation-id", "round-2", "--diff-file", diff,
                       "--artifact-file", source)
        result, stdout, stderr = refused.returncode, refused.stdout, refused.stderr
        assert "next round requires a changed artifact revision" in stderr

    assert result != 0 and stdout == ""
    assert _tree_bytes(repo / ".scratch" / "reviews") == before


@pytest.mark.parametrize("affected_lanes", ((), ("surgical",)), ids=["full", "delta"])
def test_next_round_rejects_distinct_git_commit_with_identical_tree(
    tmp_path: Path, affected_lanes: tuple[str, ...],
) -> None:
    repo = _repo(tmp_path)
    prior_commit = _git_revision(repo)
    state = repo / ".scratch" / "reviews" / "loop-a" / "state.json"
    begin_args = _begin_arguments(repo, state)
    begin_args[-2:] = ["--git-revision", prior_commit]
    begun = _run(repo, *begin_args)
    assert begun.returncode == 0, begun.stderr
    first = json.loads(begun.stdout)
    _complete_initial_revise(repo, state, first)
    initial = json.loads(state.read_text(encoding="utf-8"))["rounds"][0]

    def commit(message: str, *, allow_empty: bool = False) -> str:
        args = [
            "git", "-C", str(repo), "-c", "user.name=Review Loop Test",
            "-c", "user.email=review-loop@example.invalid", "commit", "-q", "-m", message,
        ]
        if allow_empty:
            args.append("--allow-empty")
        subprocess.run(args, check=True)
        return subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()

    def tree_oid(commit_oid: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "--verify", f"{commit_oid}^{{tree}}"],
            text=True,
        ).strip()

    unchanged = commit("metadata-only follow-up", allow_empty=True)
    assert unchanged != prior_commit
    assert tree_oid(unchanged) == tree_oid(prior_commit)

    diff = _text(repo / ".scratch" / "git-diff.txt", "claimed correction\n")
    unproven = _text(state.parent / "artifacts" / "round-9-unproven.snapshot", "prior candidate\n")
    unproven_before = unproven.read_bytes()
    previous = _tree_bytes(repo / ".scratch" / "reviews")
    args = [
        "next-round", "--state", state, "--operation-id", "round-2",
        "--diff-file", diff, "--git-revision", unchanged,
    ]
    for lane in affected_lanes:
        args.extend(("--affected-lane", lane))

    refused = _run(repo, *args)

    assert refused.returncode == 1, refused.stdout
    assert refused.stdout == ""
    assert "identical Git tree" in refused.stderr
    assert _tree_bytes(repo / ".scratch" / "reviews") == previous

    _text(repo / "artifact.md", "corrected artifact contents\n")
    subprocess.run(["git", "-C", str(repo), "add", "artifact.md"], check=True)
    changed = commit("substantive artifact correction")
    assert tree_oid(changed) != tree_oid(prior_commit)
    args[args.index("--git-revision") + 1] = changed
    accepted = _run(repo, *args)
    assert accepted.returncode == 0, accepted.stderr
    second = json.loads(accepted.stdout)
    assert second["round"] == 2
    assert second["artifact_revision"] == f"git:{changed}"
    persisted = json.loads(state.read_text(encoding="utf-8"))
    assert len(persisted["rounds"]) == 2 and persisted["rounds"][0] == initial
    assert unproven.read_bytes() == unproven_before


def test_next_round_accepts_new_frozen_revision_after_revise(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    for lane in ("surgical", "deep", "scout"):
        assert _record(repo, state, receipt, lane, "REVISE").returncode == 0
    assert _run(repo, "complete-round", "--state", state, "--operation-id", "complete-1", "--round", 1).returncode == 0
    revised = _text(repo / "design-v2.md", "corrected design\n")
    diff = _text(repo / ".scratch" / "diff-v2.txt", "answers round one\n")
    next_round = _run(repo, "next-round", "--state", state, "--operation-id", "round-2", "--diff-file", diff, "--artifact-file", revised)
    assert next_round.returncode == 0, next_round.stderr
    second = json.loads(next_round.stdout)
    assert second["round"] == 2
    assert second["artifact_revision"] != receipt["artifact_revision"]
    persisted = json.loads(state.read_text(encoding="utf-8"))
    assert persisted["rounds"][0]["artifact"]["revision"] == receipt["artifact_revision"]


def test_full_next_round_replay_preserves_legacy_shape_and_fingerprint(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state, first = _begin(repo)
    _complete_initial_revise(repo, state, first)
    args = _next_round_arguments(repo, state, "round-2-full")

    created = _run(repo, *args)

    assert created.returncode == 0, created.stderr
    receipt = json.loads(created.stdout)
    assert set(receipt["attempts"]) == {"surgical", "deep", "scout"}
    assert "coverage" not in receipt
    persisted = json.loads(state.read_text(encoding="utf-8"))
    assert "coverage" not in persisted["rounds"][1]
    assert all(
        persisted["rounds"][1][lane]["state"] == "admitted"
        for lane in ("surgical", "deep", "scout")
    )

    replay = _run(repo, *args, "--full-review")

    assert replay.returncode == 0, replay.stderr
    assert json.loads(replay.stdout) == receipt


def test_delta_round_retains_passed_lanes_and_closes_from_effective_results(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state, first = _begin(repo)
    _complete_initial_revise(repo, state, first)
    created = _run(
        repo,
        *_next_round_arguments(
            repo,
            state,
            "round-2-delta",
            affected_lanes=("surgical",),
        ),
    )

    assert created.returncode == 0, created.stderr
    second = json.loads(created.stdout)
    assert set(second["attempts"]) == {"surgical"}
    persisted = json.loads(state.read_text(encoding="utf-8"))
    round_two = persisted["rounds"][1]
    assert "coverage" not in persisted["rounds"][0]
    expected_coverage = {
        "mode": "delta",
        "affected_lanes": ["surgical"],
        "source_round": 1,
        "source_revision": first["artifact_revision"],
    }
    assert second["coverage"] == expected_coverage
    assert round_two["coverage"] == expected_coverage
    for lane in ("deep", "scout"):
        assert round_two[lane] == {
            "state": "retained",
            "applies_to_revision": second["artifact_revision"],
            "retained_from": {
                "round": 1,
                "artifact_revision": first["artifact_revision"],
            },
        }

    before = state.read_bytes()
    retained_attempt = _run(
        repo,
        "mark-running",
        "--state", state,
        "--operation-id", "run-retained-deep",
        "--round", 2,
        "--lane", "deep",
        "--attempt-id", first["attempts"]["deep"],
    )
    assert retained_attempt.returncode != 0
    assert "RLSTATE_ATTEMPT_MISMATCH" in retained_attempt.stderr
    assert state.read_bytes() == before

    assert _record_round(repo, state, second, 2, "surgical", "PASS").returncode == 0
    completed = _run(
        repo,
        "complete-round",
        "--state", state,
        "--operation-id", "complete-2",
        "--round", 2,
    )
    assert completed.returncode == 0, completed.stderr
    closed = _run(
        repo,
        "close",
        "--state", state,
        "--operation-id", "close-delta",
        "--outcome", "converged",
    )
    assert closed.returncode == 0, closed.stderr


def test_delta_round_rejects_retaining_revise_or_unreconciled_scout(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state, first = _begin(repo)
    _complete_initial_revise(
        repo,
        state,
        first,
        scout_findings=[{"id": "finding-1"}],
        scout_reconciliation=[],
    )
    before = state.read_bytes()

    retained_revise = _run(
        repo,
        *_next_round_arguments(
            repo,
            state,
            "round-2-retain-revise",
            affected_lanes=("deep",),
        ),
    )
    retained_scout = _run(
        repo,
        *_next_round_arguments(
            repo,
            state,
            "round-2-retain-scout",
            affected_lanes=("surgical",),
        ),
    )

    assert retained_revise.returncode != 0
    assert "RLSTATE_INVALID" in retained_revise.stderr
    assert retained_scout.returncode != 0
    assert "RLSTATE_INVALID" in retained_scout.stderr
    assert state.read_bytes() == before


@pytest.mark.parametrize(
    "affected_lanes",
    (
        ("surgical", "deep", "scout"),
        ("surgical", "surgical"),
    ),
)
def test_delta_round_requires_unique_nonempty_strict_subset(
    tmp_path: Path,
    affected_lanes: tuple[str, ...],
) -> None:
    repo = _repo(tmp_path)
    state, first = _begin(repo)
    _complete_initial_revise(repo, state, first)
    before = state.read_bytes()

    result = _run(
        repo,
        *_next_round_arguments(
            repo,
            state,
            "round-2-invalid-coverage",
            affected_lanes=affected_lanes,
        ),
    )

    assert result.returncode != 0
    assert "RLSTATE_INVALID" in result.stderr
    assert state.read_bytes() == before


def test_delta_coverage_validation_rejects_copied_or_mismatched_retention(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state, first = _begin(repo)
    _complete_initial_revise(repo, state, first)
    created = _run(
        repo,
        *_next_round_arguments(
            repo,
            state,
            "round-2-valid-for-validation",
            affected_lanes=("surgical",),
        ),
    )
    assert created.returncode == 0, created.stderr
    valid = json.loads(state.read_text(encoding="utf-8"))
    module = _engine_module()
    assert module.validate_v2(valid) == []

    mutations = (
        ("coverage: expected object", lambda rnd: rnd.__setitem__("coverage", None)),
        ("source_revision", lambda rnd: rnd["coverage"].__setitem__("source_revision", "sha256:" + "0" * 64)),
        ("retained_from", lambda rnd: rnd["deep"]["retained_from"].__setitem__("round", 0)),
        ("applies_to_revision", lambda rnd: rnd["deep"].__setitem__("applies_to_revision", "sha256:" + "0" * 64)),
        ("unexpected field", lambda rnd: rnd["deep"].__setitem__("verdict", "PASS")),
    )
    for expected, mutate in mutations:
        candidate = json.loads(json.dumps(valid))
        mutate(candidate["rounds"][1])
        assert any(expected in error for error in module.validate_v2(candidate))


@pytest.mark.parametrize(
    ("target", "value", "expected"),
    (
        ("lane_failures", None, "lane_failures: expected list"),
        ("coverage_round", True, "coverage.source_round"),
        ("coverage_round", 1.0, "coverage.source_round"),
        ("retained_round", True, "deep.retained_from"),
        ("retained_round", 1.0, "deep.retained_from"),
    ),
    ids=("null-failures", "coverage-bool", "coverage-float", "retained-bool", "retained-float"),
)
def test_delta_validation_rejects_null_failures_and_round_lookalikes(
    tmp_path: Path,
    target: str,
    value: object,
    expected: str,
) -> None:
    repo = _repo(tmp_path)
    state, first = _begin(repo)
    _complete_initial_revise(repo, state, first)
    created = _run(
        repo,
        *_next_round_arguments(
            repo,
            state,
            "round-2-malformed-validation",
            affected_lanes=("surgical",),
        ),
    )
    assert created.returncode == 0, created.stderr
    candidate = json.loads(state.read_text(encoding="utf-8"))
    round_two = candidate["rounds"][1]
    if target == "lane_failures":
        round_two["lane_failures"] = value
    elif target == "coverage_round":
        round_two["coverage"]["source_round"] = value
    else:
        round_two["deep"]["retained_from"]["round"] = value

    errors = _engine_module().validate_v2(candidate)

    assert any(expected in error for error in errors)


def test_delta_round_keeps_three_round_cap(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, first = _begin(repo)
    _complete_initial_revise(repo, state, first)
    previous = first
    for round_number in (2, 3):
        created = _run(
            repo,
            *_next_round_arguments(
                repo,
                state,
                f"round-{round_number}-delta",
                affected_lanes=("surgical",),
            ),
        )
        assert created.returncode == 0, created.stderr
        previous = json.loads(created.stdout)
        assert _record_round(
            repo,
            state,
            previous,
            round_number,
            "surgical",
            "REVISE",
        ).returncode == 0
        completed = _run(
            repo,
            "complete-round",
            "--state", state,
            "--operation-id", f"complete-{round_number}",
            "--round", round_number,
        )
        assert completed.returncode == 0, completed.stderr

    before = state.read_bytes()
    fourth = _run(
        repo,
        *_next_round_arguments(
            repo,
            state,
            "round-4-delta",
            affected_lanes=("surgical",),
        ),
    )
    assert fourth.returncode != 0
    assert "round cap exceeded" in fourth.stderr
    assert state.read_bytes() == before


def test_v1_read_compat_and_explicit_migration_required(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state = repo / ".scratch" / "reviews" / "legacy" / "state.json"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"objective": "o", "scope": "s", "runtime_root": "r", "rounds": [{"round": 1, "diff": "initial", "surgical": {"attempt_id": "s1", "verdict": "PASS", "rationale": "specific"}, "deep": {"attempt_id": "d1", "verdict": "PASS", "rationale": "specific"}, "scout": {"attempt_id": "c1", "findings": []}, "lane_failures": []}]}), encoding="utf-8")
    valid = _run(repo, "validate", "--state", state)
    assert valid.returncode == 0
    assert "RLSTATE_V1_READ_ONLY" in valid.stderr
    before = state.read_bytes()
    mutate = _run(repo, "close", "--state", state, "--operation-id", "close-legacy", "--outcome", "converged")
    assert mutate.returncode != 0
    assert "RLSTATE_MIGRATION_REQUIRED" in mutate.stderr
    assert state.read_bytes() == before


@pytest.mark.parametrize("ledger_encoding", ["utf-8", "utf-8-sig"])
def test_v1_migration_is_explicit_and_byte_exact_rollback_is_available(tmp_path: Path, ledger_encoding: str) -> None:
    repo = _repo(tmp_path)
    artifact = _text(repo / "artifact.md", "authoritative historical artifact\n")
    subprocess.run(["git", "-C", str(repo), "add", "artifact.md"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Review Loop Test",
            "-c",
            "user.email=review-loop@example.invalid",
            "commit",
            "-q",
            "-m",
            "fixture",
        ],
        check=True,
    )
    revision = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout.strip()
    state = repo / ".scratch" / "reviews" / "legacy" / "state.json"
    state.parent.mkdir(parents=True)
    state.write_text(
        json.dumps(
            {
                "objective": "o",
                "scope": "s",
                "runtime_root": "r",
                "rounds": [
                    {
                        "round": 1,
                        "diff": "initial",
                        "surgical": {"attempt_id": "s1", "verdict": "PASS", "rationale": "specific"},
                        "deep": {"attempt_id": "d1", "verdict": "PASS", "rationale": "specific"},
                        "scout": {"attempt_id": "c1", "findings": []},
                        "lane_failures": [],
                    }
                ],
            },
            indent=2,
        )
        + "\n",
        encoding=ledger_encoding,
    )
    original = state.read_bytes()
    observed = _run(repo, "validate", "--state", state)
    assert observed.returncode == 0 and "RLSTATE_V1_READ_ONLY" in observed.stderr, observed.stderr
    assert state.read_bytes() == original
    args = ("migrate-v1", "--state", state, "--operation-id", "migration-1",
            "--round-revision", f"1=git:{revision}")
    legacy = json.loads(original)
    for blockers in (["Unresolved finding."], "Unresolved finding.", {"finding": "Unresolved finding."}):
        legacy["rounds"][0]["deep"]["blockers"] = blockers
        contradictory = json.dumps(legacy).encode(ledger_encoding)
        state.write_bytes(contradictory)
        assert _run(repo, "validate", "--state", state).returncode == 0
        denied = _run(repo, *args)
        assert denied.returncode == 1 and "RLSTATE_INVALID" in denied.stderr
        assert state.read_bytes() == contradictory
        assert not state.with_name(state.name + ".v1-backup").exists()
        assert "migrate-v1" in denied.stderr and "PASS cannot include blockers" in denied.stderr

    state.write_bytes(original)
    migrated = _run(repo, *args)
    assert migrated.returncode == 0, migrated.stderr
    receipt = json.loads(migrated.stdout)
    assert json.loads(state.read_text(encoding="utf-8"))["schema_version"] == 2
    receipt_file = _text(repo / ".scratch" / "migration-receipt.json", json.dumps(receipt))
    rolled_back = _run(
        repo,
        "rollback-migration",
        "--state",
        state,
        "--migration-receipt",
        receipt_file,
    )
    assert rolled_back.returncode == 0, rolled_back.stderr
    assert state.read_bytes() == original


def test_state_path_must_be_below_repository_scratch_reviews(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    escaped = repo / "state.json"
    result = _run(repo, "validate", "--state", escaped)
    assert result.returncode != 0
    assert "RLSTATE_PATH_ESCAPE" in result.stderr


def test_state_path_must_not_cross_a_link_boundary(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    link = repo / ".scratch" / "reviews" / "linked"
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory symlink unavailable: {exc}")
    result = _run(repo, "validate", "--state", link / "state.json")
    assert result.returncode != 0
    assert "RLSTATE_PATH_ESCAPE" in result.stderr

    outside_state = _text(
        outside / "legacy.json",
        json.dumps(
            {
                "objective": "o",
                "scope": "s",
                "runtime_root": "r",
                "rounds": [
                    {
                        "round": 1,
                        "diff": "d",
                        "surgical": {"attempt_id": "s", "verdict": "PASS", "rationale": "r"},
                        "deep": {"attempt_id": "d", "verdict": "PASS", "rationale": "r"},
                        "scout": {"attempt_id": "c", "findings": []},
                        "lane_failures": [],
                    }
                ],
            }
        ),
    )
    state_link = repo / ".scratch" / "reviews" / "file-link" / "state.json"
    state_link.parent.mkdir()
    state_link.symlink_to(outside_state)
    linked_file = _run(repo, "validate", "--state", state_link)
    assert linked_file.returncode != 0
    assert "RLSTATE_PATH_ESCAPE" in linked_file.stderr


@pytest.mark.parametrize(
    "junction",
    (
        False,
        pytest.param(True, marks=pytest.mark.skipif(os.name != "nt", reason="Windows junction")),
    ),
)
def test_begin_rejects_derived_artifact_link_without_external_mutation(
    tmp_path: Path,
    junction: bool,
) -> None:
    repo = _repo(tmp_path)
    state = repo / ".scratch" / "reviews" / "loop-a" / "state.json"
    state.parent.mkdir(parents=True)
    external = tmp_path / ("junction-target" if junction else "symlink-target")
    external.mkdir()
    _text(external / "sentinel.bin", "external bytes\n")
    before = _tree_bytes(external)
    _directory_link(state.parent / "artifacts", external, junction=junction)

    result = _run(repo, *_begin_arguments(repo, state))

    assert result.returncode != 0
    assert "RLSTATE_PATH_ESCAPE" in result.stderr
    assert _tree_bytes(external) == before
    assert not state.exists()


def test_begin_rejects_derived_lock_symlink_without_external_mutation(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state = repo / ".scratch" / "reviews" / "loop-a" / "state.json"
    state.parent.mkdir(parents=True)
    external_lock = _text(tmp_path / "external-lock.bin", "external lock bytes\n")
    before = external_lock.read_bytes()
    try:
        state.with_name(state.name + ".lock").symlink_to(external_lock)
    except OSError as exc:
        pytest.skip(f"file symlink unavailable: {exc}")

    result = _run(repo, *_begin_arguments(repo, state))

    assert result.returncode != 0
    assert "RLSTATE_PATH_ESCAPE" in result.stderr
    assert external_lock.read_bytes() == before
    assert not state.exists()


def test_recovery_rejects_derived_artifact_link_without_external_cleanup(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state = repo / ".scratch" / "reviews" / "loop-a" / "state.json"
    revision = _git_revision(repo)
    begin_args = _begin_arguments(repo, state)
    begin_args[-2:] = ["--git-revision", revision]
    begun = _run(repo, *begin_args)
    assert begun.returncode == 0, begun.stderr
    receipt = json.loads(begun.stdout)
    external = tmp_path / "recovery-target"
    external.mkdir()
    _text(external / ("round-9-" + "0" * 64 + ".snapshot"), "owned elsewhere\n")
    _text(external / "sentinel.bin", "external bytes\n")
    before = _tree_bytes(external)
    _directory_link(state.parent / "artifacts", external)

    result = _run(
        repo,
        "mark-running",
        "--state", state,
        "--operation-id", "linked-recovery",
        "--round", 1,
        "--lane", "surgical",
        "--attempt-id", receipt["attempts"]["surgical"],
    )

    assert result.returncode != 0
    assert "RLSTATE_PATH_ESCAPE" in result.stderr
    assert _tree_bytes(external) == before


@pytest.mark.skipif(os.name != "nt", reason="Windows junction")
def test_snapshot_backed_recovery_preserves_path_escape_and_external_tree(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    before_state = state.read_bytes()
    persisted = json.loads(before_state)
    snapshot = repo / persisted["rounds"][0]["artifact"]["snapshot"]
    snapshot_bytes = snapshot.read_bytes()
    snapshot_name = snapshot.name
    artifact_dir = snapshot.parent
    snapshot.unlink()
    artifact_dir.rmdir()
    external = tmp_path / "snapshot-recovery-target"
    external.mkdir()
    (external / snapshot_name).write_bytes(snapshot_bytes)
    _text(external / "sentinel.bin", "external bytes\n")
    before_external = _tree_bytes(external)
    _directory_link(artifact_dir, external, junction=True)

    result = _run(
        repo,
        "mark-running",
        "--state", state,
        "--operation-id", "snapshot-linked-recovery",
        "--round", 1,
        "--lane", "surgical",
        "--attempt-id", receipt["attempts"]["surgical"],
    )

    assert result.returncode != 0
    assert result.stdout == ""
    assert result.stderr.startswith("RLSTATE_PATH_ESCAPE:")
    assert "RLSTATE_RECOVERY_REQUIRED" not in result.stderr
    assert state.read_bytes() == before_state
    assert _tree_bytes(external) == before_external


def test_migration_rejects_derived_backup_symlink_without_external_mutation(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    revision = _git_revision(repo)
    state = repo / ".scratch" / "reviews" / "legacy" / "state.json"
    state.parent.mkdir(parents=True)
    state.write_text(
        json.dumps(
            {
                "objective": "o",
                "scope": "s",
                "runtime_root": "r",
                "rounds": [
                    {
                        "round": 1,
                        "diff": "initial",
                        "surgical": {"attempt_id": "s", "verdict": "PASS", "rationale": "r"},
                        "deep": {"attempt_id": "d", "verdict": "PASS", "rationale": "r"},
                        "scout": {"attempt_id": "c", "findings": []},
                        "lane_failures": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    external_backup = _text(tmp_path / "external-v1.bin", "external V1 bytes\n")
    before = external_backup.read_bytes()
    try:
        state.with_name(state.name + ".v1-backup").symlink_to(external_backup)
    except OSError as exc:
        pytest.skip(f"file symlink unavailable: {exc}")

    result = _run(
        repo,
        "migrate-v1",
        "--state", state,
        "--operation-id", "migration-linked-backup",
        "--round-revision", f"1=git:{revision}",
    )

    assert result.returncode != 0
    assert "RLSTATE_PATH_ESCAPE" in result.stderr
    assert external_backup.read_bytes() == before


def test_cleanup_rejects_linked_candidate_without_external_mutation(
    tmp_path: Path,
) -> None:
    module = _engine_module()
    repo = _repo(tmp_path)
    reviews = repo / ".scratch" / "reviews"
    state = reviews / "loop-a" / "state.json"
    state.parent.mkdir(parents=True)
    external = tmp_path / "cleanup-target"
    external.mkdir()
    external_candidate = _text(external / "round-1-candidate.snapshot", "outside\n")
    before = _tree_bytes(external)
    artifacts = state.parent / "artifacts"
    artifacts.mkdir()
    linked_candidate = artifacts / external_candidate.name
    try:
        linked_candidate.symlink_to(external_candidate)
    except OSError as exc:
        pytest.skip(f"file symlink unavailable: {exc}")

    with pytest.raises(module.StateError, match="RLSTATE_PATH_ESCAPE"):
        module._recover_owned_resources(state, repo, reviews, allow_absent=True)

    assert linked_candidate.is_symlink()

    assert _tree_bytes(external) == before


def test_begin_rejects_linked_artifacts_directory_without_external_mutation(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    reviews = repo / ".scratch" / "reviews"
    state = reviews / "loop-a" / "state.json"
    state.parent.mkdir(parents=True)
    external = tmp_path / "cleanup-target"
    external.mkdir()
    _text(external / "round-1-candidate.snapshot", "outside\n")
    _text(external / "sentinel.bin", "unrelated bytes\n")
    before = _tree_bytes(external)
    link = state.parent / "artifacts"
    _directory_link(link, external, junction=os.name == "nt")

    result = _run(repo, *_begin_arguments(repo, state))
    assert result.returncode != 0 and result.stdout == ""
    assert result.stderr.startswith("RLSTATE_PATH_ESCAPE:")
    assert not state.exists() and link.is_dir()
    assert _tree_bytes(external) == before


@pytest.mark.parametrize("precreate_loop_root", (False, True))
def test_absent_or_empty_loop_root_remains_admissible(
    tmp_path: Path,
    precreate_loop_root: bool,
) -> None:
    repo = _repo(tmp_path)
    state = repo / ".scratch" / "reviews" / "loop-a" / "state.json"
    if precreate_loop_root:
        state.parent.mkdir(parents=True)
        assert tuple(state.parent.iterdir()) == ()

    result = _run(repo, *_begin_arguments(repo, state))

    assert result.returncode == 0, result.stderr
    assert state.is_file()


def test_late_lock_link_after_state_context_is_rejected_before_open(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = _engine_module()
    repo = _repo(tmp_path)
    state = repo / ".scratch" / "reviews" / "loop-a" / "state.json"
    args = _begin_arguments(repo, state)
    external_lock = _text(tmp_path / "late-external-lock.bin", "late bytes\n")
    before = external_lock.read_bytes()
    original = module._state_context

    def context_then_replace(state_arg: str | Path):
        root, reviews, admitted_state = original(state_arg)
        admitted_state.parent.mkdir(parents=True, exist_ok=True)
        admitted_state.with_name(admitted_state.name + ".lock").symlink_to(external_lock)
        return root, reviews, admitted_state

    monkeypatch.setattr(module, "_state_context", context_then_replace)
    monkeypatch.chdir(repo)
    try:
        result = module.main([str(item) for item in args])
    except OSError as exc:
        pytest.skip(f"file symlink unavailable: {exc}")

    captured = capsys.readouterr()
    assert result == 1
    assert "RLSTATE_PATH_ESCAPE" in captured.err
    assert external_lock.read_bytes() == before


def test_completed_attempt_cannot_later_be_reclassified_as_failure(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    assert _record(repo, state, receipt, "surgical", "PASS").returncode == 0
    before = state.read_bytes()
    failure = _run(
        repo,
        "record-failure",
        "--state",
        state,
        "--operation-id",
        "late-failure",
        "--round",
        1,
        "--lane",
        "surgical",
        "--attempt-id",
        receipt["attempts"]["surgical"],
        "--artifact-revision",
        receipt["artifact_revision"],
        "--failure",
        "died",
    )
    assert failure.returncode != 0
    assert "RLSTATE_INVALID" in failure.stderr
    assert state.read_bytes() == before


def test_deeply_nested_result_json_has_bounded_path_free_failure(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    before = state.read_bytes()
    depth = 1800
    nested = '{"x":' * depth + "{}" + "}" * depth
    result_file = repo / ".scratch" / "nested-result.json"
    result_file.write_text(
        '{"verdict":"PASS","rationale":"specific","blockers":['
        + nested
        + '],"root_proven":"yes","scope_unchanged":"yes",'
        + '"verification_adequate":"yes"}',
        encoding="utf-8",
    )

    result = _run(
        repo,
        "record-result",
        "--state", state,
        "--operation-id", "deep-result",
        "--round", 1,
        "--lane", "surgical",
        "--attempt-id", receipt["attempts"]["surgical"],
        "--artifact-revision", receipt["artifact_revision"],
        "--result-file", result_file,
    )

    assert result.returncode != 0
    assert result.stdout == ""
    assert result.stderr == "RLSTATE_INVALID: result JSON nesting exceeds the supported limit\n"
    assert "Traceback" not in result.stderr
    assert str(ENGINE) not in result.stderr
    assert state.read_bytes() == before


def test_terminal_state_rejects_new_operations_but_replays_close(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    for lane in ("surgical", "deep", "scout"):
        assert _record(repo, state, receipt, lane, "PASS").returncode == 0
    assert _run(repo, "complete-round", "--state", state, "--operation-id", "complete-1", "--round", 1).returncode == 0
    closed = _run(repo, "close", "--state", state, "--operation-id", "close-1", "--outcome", "converged")
    assert closed.returncode == 0, closed.stderr
    assert _run(repo, "close", "--state", state, "--operation-id", "close-1", "--outcome", "converged").stdout == closed.stdout
    before = state.read_bytes()
    second = _run(repo, "close", "--state", state, "--operation-id", "close-2", "--outcome", "converged")
    assert second.returncode != 0
    assert "RLSTATE_INVALID" in second.stderr
    assert state.read_bytes() == before

    validate = ("validate", "--state", state, "--require-v2")
    assert _run(repo, *validate, "--require-terminal").returncode == 0
    snapshot = repo / json.loads(before)["rounds"][-1]["artifact"]["snapshot"]
    snapshot.write_text("changed after closure\n", encoding="utf-8")
    assert _run(repo, *validate).returncode == 0  # Structural history remains readable.
    stale = _run(repo, *validate, "--require-terminal")
    assert stale.returncode == 1 and "RLSTATE_ARTIFACT_MUTATED" in stale.stderr
    assert state.read_bytes() == before


def test_stable_lock_file_is_not_ownership_and_kernel_lock_releases_on_death(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    lock = state.with_name(state.name + ".lock")
    assert lock.is_file()
    barrier = repo / ".scratch" / "lock-held"
    holder = _barrier_process(repo, barrier, lock, mode="lock")
    _wait_for_barrier(barrier, holder)
    blocked = _run(
        repo,
        "mark-running",
        "--state", state,
        "--operation-id", "mark-after-live-lock",
        "--round", 1,
        "--lane", "surgical",
        "--attempt-id", receipt["attempts"]["surgical"],
    )
    assert blocked.returncode != 0
    assert "RLSTATE_LOCKED" in blocked.stderr
    holder.kill()
    holder.communicate(timeout=10)
    recovered = _run(
        repo,
        "mark-running",
        "--state", state,
        "--operation-id", "mark-after-owner-death",
        "--round", 1,
        "--lane", "surgical",
        "--attempt-id", receipt["attempts"]["surgical"],
    )
    assert recovered.returncode == 0, recovered.stderr
    assert lock.is_file()


def test_hard_termination_reuses_exact_snapshot_and_preserves_pending(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state = repo / ".scratch" / "reviews" / "loop-a" / "state.json"
    begin_args = _begin_arguments(repo, state)
    barrier = repo / ".scratch" / "snapshot-finalized"
    process = _barrier_process(repo, barrier, *begin_args)
    _wait_for_barrier(barrier, process)
    orphaned = tuple((state.parent / "artifacts").glob("*.snapshot"))
    assert len(orphaned) == 1
    process.kill()
    process.communicate(timeout=10)
    pending = _text(state.parent / f".{state.name}.orphan.tmp", "pending\n")
    assert not state.exists()
    retry = _run(repo, *begin_args)
    assert retry.returncode == 0, retry.stderr
    assert "RLSTATE_RECOVERY_RETAINED" in retry.stderr
    assert pending.read_text(encoding="utf-8") == "pending\n"
    persisted = json.loads(state.read_text(encoding="utf-8"))
    referenced = repo / persisted["rounds"][0]["artifact"]["snapshot"]
    snapshots = tuple((state.parent / "artifacts").glob("*.snapshot"))
    assert snapshots == (referenced,)


def test_hard_termination_preserves_unproven_migration_backup(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    _text(repo / "artifact.md", "historical artifact\n")
    subprocess.run(["git", "-C", str(repo), "add", "artifact.md"], check=True)
    subprocess.run(
        [
            "git", "-C", str(repo),
            "-c", "user.name=Review Loop Test",
            "-c", "user.email=review-loop@example.invalid",
            "commit", "-q", "-m", "fixture",
        ],
        check=True,
    )
    revision = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout.strip()
    state = repo / ".scratch" / "reviews" / "legacy" / "state.json"
    state.parent.mkdir(parents=True)
    state.write_text(
        json.dumps(
            {
                "objective": "o",
                "scope": "s",
                "runtime_root": "r",
                "rounds": [
                    {
                        "round": 1,
                        "diff": "initial",
                        "surgical": {"attempt_id": "s1", "verdict": "PASS", "rationale": "r"},
                        "deep": {"attempt_id": "d1", "verdict": "PASS", "rationale": "r"},
                        "scout": {"attempt_id": "c1", "findings": []},
                        "lane_failures": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    args = [
        "migrate-v1",
        "--state", state,
        "--operation-id", "migration-1",
        "--round-revision", f"1=git:{revision}",
    ]
    barrier = repo / ".scratch" / "backup-finalized"
    process = _barrier_process(repo, barrier, *args)
    _wait_for_barrier(barrier, process)
    backup = state.with_name(state.name + ".v1-backup")
    assert backup.is_file()
    process.kill()
    process.communicate(timeout=10)
    original = backup.read_bytes()
    retry = _run(repo, *args)
    assert retry.returncode != 0
    assert "RLSTATE_OPERATION_CONFLICT" in retry.stderr
    assert "RLSTATE_RECOVERY_RETAINED" in retry.stderr
    assert state.read_bytes() == backup.read_bytes() == original


def test_corrupt_state_requires_operator_recovery_and_preserves_candidates(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state = repo / ".scratch" / "reviews" / "loop-a" / "state.json"
    state.parent.mkdir(parents=True)
    state.write_text('{"schema_version":2,"rounds":[', encoding="utf-8")
    artifact_dir = state.parent / "artifacts"
    artifact_dir.mkdir()
    orphan_snapshot = _text(
        artifact_dir / ("round-1-" + "0" * 64 + ".snapshot"),
        "candidate\n",
    )
    orphan_backup = _text(state.with_name(state.name + ".v1-backup"), "candidate\n")
    pending = _text(state.parent / f".{state.name}.candidate.tmp", "candidate\n")
    result = _run(
        repo,
        "close",
        "--state", state,
        "--operation-id", "close-corrupt",
        "--outcome", "deadlock",
    )
    assert result.returncode != 0
    assert "RLSTATE_RECOVERY_REQUIRED" in result.stderr
    assert orphan_snapshot.is_file()
    assert orphan_backup.is_file()
    assert pending.is_file()


def test_keyboard_interrupt_preserves_published_snapshot_and_returns_cancelled(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state = repo / ".scratch" / "reviews" / "loop-a" / "state.json"
    args = _begin_arguments(repo, state)
    result = _barrier_process(
        repo,
        repo / ".scratch" / "unused",
        *args,
        mode="keyboard-interrupt",
    ).communicate(timeout=20)
    stdout, stderr = result
    assert "RETURN=130" in stdout
    assert "RLSTATE_CANCELLED" in stderr
    assert not state.exists()
    snapshots = tuple((state.parent / "artifacts").glob("*.snapshot"))
    assert len(snapshots) == 1
    retry = _run(repo, *args)
    assert retry.returncode == 0, retry.stderr
    assert tuple((state.parent / "artifacts").glob("*.snapshot")) == snapshots


def test_uncertain_commit_requires_operator_recovery_and_preserves_snapshot(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state = repo / ".scratch" / "reviews" / "loop-a" / "state.json"
    args = _begin_arguments(repo, state)
    barrier = repo / ".scratch" / "state-replaced-corrupt"
    process = _barrier_process(repo, barrier, *args, mode="uncertain-state")
    stdout, stderr = process.communicate(timeout=20)
    assert process.returncode == 0, stdout + stderr
    assert barrier.is_file()
    assert "RETURN=1" in stdout
    assert "RLSTATE_COMMIT_UNCERTAIN" in stderr
    snapshots = tuple((state.parent / "artifacts").glob("*.snapshot"))
    assert len(snapshots) == 1

    retry = _run(repo, *args)
    assert retry.returncode != 0
    assert "RLSTATE_RECOVERY_REQUIRED" in retry.stderr
    assert tuple((state.parent / "artifacts").glob("*.snapshot")) == snapshots


def test_hard_termination_after_commit_replays_receipt_and_keeps_reference(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    state = repo / ".scratch" / "reviews" / "loop-a" / "state.json"
    args = _begin_arguments(repo, state)
    barrier = repo / ".scratch" / "state-committed"
    process = _barrier_process(repo, barrier, *args, mode="after-commit")
    _wait_for_barrier(barrier, process)
    committed = json.loads(state.read_text(encoding="utf-8"))
    snapshot = repo / committed["rounds"][0]["artifact"]["snapshot"]
    assert snapshot.is_file()
    process.kill()
    process.communicate(timeout=10)

    replay = _run(repo, *args)
    assert replay.returncode == 0, replay.stderr
    receipt = json.loads(replay.stdout)
    assert receipt == committed["operations"][0]["receipt"]
    assert snapshot.is_file()


@pytest.mark.parametrize("outcome", ("drift", "deadlock"))
def test_nonconverged_close_requires_a_complete_revise_round(
    tmp_path: Path,
    outcome: str,
) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    before = state.read_bytes()
    result = _run(
        repo,
        "close",
        "--state",
        state,
        "--operation-id",
        f"early-{outcome}",
        "--outcome",
        outcome,
    )
    assert result.returncode != 0
    assert "RLSTATE_INVALID" in result.stderr
    assert state.read_bytes() == before

    _complete_initial_revise(repo, state, receipt)
    closed = _run(repo, "close", "--state", state, "--operation-id", f"complete-{outcome}", "--outcome", outcome)
    assert closed.returncode == 0, closed.stderr
    assert "unstarted" not in json.loads(closed.stdout)


def _unstarted_close_arguments(state: Path, receipt: dict, outcome: str = "drift") -> list[object]:
    return ["close", "--state", state, "--operation-id", "stop-unstarted", "--outcome", outcome,
            "--round", receipt["round"], "--artifact-revision", receipt["artifact_revision"],
            "--reason", "The selected scope no longer covers the required correction."]


@pytest.mark.parametrize("outcome", ("drift", "deadlock"))
@pytest.mark.parametrize("shape", ("first", "next", "delta"))
def test_unstarted_close_preserves_admission_history_and_bound_replay(tmp_path: Path, outcome: str, shape: str) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    if shape != "first":
        _complete_initial_revise(repo, state, receipt)
        created = _run(repo, *_next_round_arguments(repo, state, "round-two", affected_lanes=("surgical",) if shape == "delta" else ()))
        assert created.returncode == 0, created.stderr
        receipt = json.loads(created.stdout)
    before = json.loads(state.read_text(encoding="utf-8"))
    snapshots = {p: p.read_bytes() for p in (state.parent / "artifacts").glob("*.snapshot")}
    args = _unstarted_close_arguments(state, receipt, outcome)
    closed = _run(repo, *args)
    assert closed.returncode == 0, closed.stderr
    stop = json.loads(closed.stdout)
    assert stop["unstarted"]["attempts"] == receipt["attempts"]
    after = json.loads(state.read_text(encoding="utf-8"))
    assert after["status"] == outcome
    assert after["rounds"] == before["rounds"]
    assert after["operations"][:-1] == before["operations"]
    assert after["operations"][-1]["receipt"] == stop
    assert {p: p.read_bytes() for p in snapshots} == snapshots
    assert _run(repo, "validate", "--state", state, "--require-v2", "--require-terminal").returncode == 0
    persisted = state.read_bytes()
    assert _run(repo, *args).stdout == closed.stdout
    changed = [*args[:-1], "A different reason."]
    assert "RLSTATE_OPERATION_CONFLICT" in _run(repo, *changed).stderr
    for command in (
        ["mark-running", "--state", state, "--operation-id", "late-start", "--round", receipt["round"],
         "--lane", "surgical", "--attempt-id", receipt["attempts"]["surgical"]],
        _next_round_arguments(repo, state, "late-round"),
        ["admit-retry", "--state", state, "--operation-id", "late-retry", "--round", receipt["round"],
         "--lane", "surgical", "--failed-attempt-id", receipt["attempts"]["surgical"]],
    ):
        assert "terminal review-loop state is immutable" in _run(repo, *command).stderr
    assert state.read_bytes() == persisted


@pytest.mark.parametrize("fault", ("round", "revision", "empty-reason", "missing-reason", "converged", "snapshot"))
def test_unstarted_close_rejects_unbound_or_changed_inputs(tmp_path: Path, fault: str) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    args = _unstarted_close_arguments(state, receipt)
    if fault == "round":
        args[args.index("--round") + 1] = 2
    elif fault == "revision":
        args[args.index("--artifact-revision") + 1] = "sha256:" + "0" * 64
    elif fault == "empty-reason":
        args[-1] = " "
    elif fault == "missing-reason":
        args = args[:-2]
    elif fault == "converged":
        args[args.index("--outcome") + 1] = "converged"
    else:
        data = json.loads(state.read_text(encoding="utf-8"))
        (repo / data["rounds"][0]["artifact"]["snapshot"]).write_text("changed", encoding="utf-8")
    before = state.read_bytes()
    result = _run(repo, *args)
    assert result.returncode != 0 and not result.stdout
    assert state.read_bytes() == before


@pytest.mark.parametrize("activity", ("start", "result", "failure", "retry", "reset-start-fields"))
def test_unstarted_close_rejects_actual_activity_even_after_state_reset(tmp_path: Path, activity: str) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    base = ["--state", state, "--round", 1, "--lane", "surgical", "--attempt-id", receipt["attempts"]["surgical"]]
    if activity == "result":
        result = _record(repo, state, receipt, "surgical", "REVISE")
    elif activity in {"failure", "retry"}:
        result = _run(repo, "record-failure", *base, "--operation-id", "failed", "--artifact-revision", receipt["artifact_revision"], "--failure", "error")
        assert result.returncode == 0, result.stderr
        if activity == "retry":
            result = _run(repo, "admit-retry", "--state", state, "--operation-id", "retry", "--round", 1,
                          "--lane", "surgical", "--failed-attempt-id", receipt["attempts"]["surgical"])
    else:
        result = _run(repo, "mark-running", *base, "--operation-id", "started")
    assert result.returncode == 0, result.stderr
    if activity == "reset-start-fields":
        data = json.loads(state.read_text(encoding="utf-8"))
        data["rounds"][0]["phase"] = "admitted"
        data["rounds"][0]["surgical"]["state"] = "admitted"
        state.write_text(json.dumps(data), encoding="utf-8")
    before = state.read_bytes()
    result = _run(repo, *_unstarted_close_arguments(state, receipt))
    assert result.returncode != 0 and not result.stdout
    assert state.read_bytes() == before


def test_unstarted_close_validator_rejects_forged_explicit_stop_provenance(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    assert _run(repo, *_unstarted_close_arguments(state, receipt)).returncode == 0
    original = json.loads(state.read_text(encoding="utf-8"))
    module = _engine_module()
    for fault in ("reason", "attempts", "fingerprint", "revision", "converged", "later-operation", "admission"):
        data = json.loads(json.dumps(original))
        stop = data["operations"][-1]
        if fault == "reason":
            stop["receipt"]["unstarted"]["reason"] = "changed"
        elif fault == "attempts":
            stop["receipt"]["unstarted"]["attempts"]["surgical"] = "another-attempt"
        elif fault == "fingerprint":
            stop["fingerprint"] = "different"
        elif fault == "revision":
            stop["receipt"]["artifact_revision"] = "sha256:" + "0" * 64
        elif fault == "converged":
            data["status"] = stop["receipt"]["outcome"] = "converged"
        elif fault == "later-operation":
            data["operations"].append({"id": "late", "fingerprint": "x", "receipt": {}})
        else:
            data["operations"][0]["receipt"]["attempts"]["surgical"] = "different-admission"
        assert module.validate_v2(data), fault


@pytest.mark.parametrize("outcome", ("drift", "deadlock"))
def test_legacy_terminal_admission_without_new_receipt_remains_readable(tmp_path: Path, outcome: str) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    data = json.loads(state.read_text(encoding="utf-8"))
    data["status"] = outcome  # A historical shape admitted by the pre-extension validator.
    state.write_text(json.dumps(data), encoding="utf-8")
    before = state.read_bytes()
    assert _engine_module().validate_v2(data, require_terminal=True) == []
    assert _run(repo, "validate", "--state", state, "--require-v2", "--require-terminal").returncode == 0
    result = _run(repo, *_unstarted_close_arguments(state, receipt, outcome))
    assert result.returncode != 0 and not result.stdout
    assert "terminal review-loop state is immutable" in result.stderr
    assert state.read_bytes() == before


def test_legacy_readability_cannot_authorize_a_new_stop_replay(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    args = _unstarted_close_arguments(state, receipt)
    assert _run(repo, *args).returncode == 0
    data = json.loads(state.read_text(encoding="utf-8"))
    del data["operations"][-1]["receipt"]["unstarted"]
    state.write_text(json.dumps(data), encoding="utf-8")
    before = state.read_bytes()
    assert _engine_module().validate_v2(data) == []  # Absence is legacy-compatible, never execution proof.
    result = _run(repo, *args)
    assert result.returncode != 0 and not result.stdout
    assert "unstarted close replay lacks its bound receipt" in result.stderr
    assert state.read_bytes() == before


def test_unstarted_close_serializes_with_start_and_preserves_fault_outcomes(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    args = _unstarted_close_arguments(state, receipt)
    barrier = repo / ".scratch" / "stop-held"
    process = _barrier_process(repo, barrier, *args, mode="amendment-race")
    try:
        _wait_for_barrier(barrier, process)
        started = _run(repo, "mark-running", "--state", state, "--operation-id", "concurrent-start", "--round", 1,
                       "--lane", "surgical", "--attempt-id", receipt["attempts"]["surgical"])
        assert "RLSTATE_LOCKED" in started.stderr
        barrier.with_suffix(".release").write_text("release", encoding="utf-8")
        stdout, stderr = process.communicate(timeout=10)
        assert "RETURN=0" in stdout, stderr
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
    data = json.loads(state.read_text(encoding="utf-8"))
    assert data["status"] == "drift" and data["rounds"][0]["surgical"]["state"] == "admitted"
    assert all(op["id"] != "concurrent-start" for op in data["operations"])


@pytest.mark.parametrize("mode", ("keyboard-interrupt", "different-valid-state", "after-replace-error"))
def test_unstarted_close_uses_existing_atomic_recovery(tmp_path: Path, mode: str) -> None:
    repo = _repo(tmp_path)
    state, receipt = _begin(repo)
    args = _unstarted_close_arguments(state, receipt)
    before = state.read_bytes()
    process = _barrier_process(repo, repo / ".scratch" / "stop-fault", *args, mode=mode)
    try:
        stdout, stderr = process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
    if mode == "keyboard-interrupt":
        assert "RETURN=130" in stdout and "RLSTATE_CANCELLED" in stderr
        assert state.read_bytes() == before
    else:
        assert "RETURN=1" in stdout and "RLSTATE_COMMIT_UNCERTAIN" in stderr
        assert '"event"' not in stdout
    replay = _run(repo, *args)
    assert replay.returncode == 0, replay.stderr
    data = json.loads(state.read_text(encoding="utf-8"))
    assert sum(op["id"] == "stop-unstarted" for op in data["operations"]) == 1
    assert data["rounds"] == json.loads(before)["rounds"]
    assert not list(state.parent.glob(".*.tmp"))


def test_runtime_engine_is_projected_and_observability_record_is_current() -> None:
    installer = (ROOT / "scripts" / "production_installer.py").read_text(encoding="utf-8")
    live_surfaces = (
        ROOT / "shared" / "references" / "review-loop-methodology.md",
        ROOT / "shared" / "references" / "ru" / "review-loop-methodology.md",
        ROOT / 'adapters/claude' / "agents" / "contracts" / "review-loop.md",
        ROOT / 'adapters/claude' / "commands" / "agents-review-loop.md",
        ROOT / "src.codex" / "skills" / "review-loop" / "SKILL.md",
    )
    old_bug = "work-items/bugs/2026-07-26-nothing-observes-a-review-loop-that-ran-without-a-ledger.md"
    archived_bug = "work-items/bugs/archive/2026-08/2026-07-26-nothing-observes-a-review-loop-that-ran-without-a-ledger.md"
    assert '"review_loop_state.py"' in installer
    for surface in live_surfaces:
        text = surface.read_text(encoding="utf-8")
        assert old_bug not in text
        assert archived_bug not in text
    codex = live_surfaces[-1].read_text(encoding="utf-8")
    claude = live_surfaces[-2].read_text(encoding="utf-8")
    assert "ORCHESTRARIUM_REVIEW_LOOP_STATE_V2" in codex
    assert "ORCHESTRARIUM_REVIEW_LOOP_STATE_V2" in claude
    common_step = next(line for line in codex.splitlines() if line.startswith("4. **Admit the frozen round.**"))
    command_step = next(line for line in claude.splitlines() if line.startswith("4. **Use the state owner"))
    assert "`../lead/scripts/review_loop_state.py`" in common_step
    assert "`/agents-review-loop`" in common_step
    assert "same selected Claude installation root" in command_step
    assert "`agents/scripts/review_loop_state.py`" in command_step
    assert "not permission to switch" in command_step
    assert "same Claude installation root as the selected command and this contract" in live_surfaces[-3].read_text(encoding="utf-8")
    assert "absence observer" not in codex
    assert "only launchable attempt IDs" not in claude


@pytest.mark.parametrize(
    ("provider", "script", "installed"),
    (
        ("codex", "install-codex.py", Path(".agents/skills/lead/scripts/review_loop_state.py")),
        ("claude", "install-claude.py", Path(".claude/agents/scripts/review_loop_state.py")),
    ),
)
def test_runtime_engine_is_copied_by_production_installers(
    tmp_path: Path,
    provider: str,
    script: str,
    installed: Path,
) -> None:
    project = tmp_path / provider
    project.mkdir()
    env = os.environ.copy()
    if provider == "codex":
        env["CODEX_BIN"] = str(ROOT / "tests" / "fixtures" / "fake_codex_hooks_host.py")
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / script),
            "--target",
            str(project),
            "--force",
            "--allow-unsafe-target",
        ],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
        timeout=240,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (project / installed).read_bytes() == ENGINE.read_bytes()


def test_empty_scout_can_receive_new_dispositions_without_rewriting_result(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt = _completed_grouped_scout(repo, ["finding-a", "finding-b"], [])
    original = json.loads(state.read_text(encoding="utf-8"))
    original_file = (repo / ".scratch" / "round-1-scout.json").read_bytes()
    metadata = {
        **_scout_metadata(state, [0, 1]),
        "version": 2,
        "reconciliation": [
            {"finding": "finding-a", "disposition": "Independently checked; no candidate change required."},
            {"finding": "finding-b", "disposition": "Accepted comparison confirms existing implementation."},
        ],
        "evidence": "Synthetic independently verified Root dispositions, received now; original scout had no rows.",
    }
    arguments = _amend_arguments(repo, state, receipt, metadata, "receive-empty-scout")
    result = _run(repo, *arguments)
    assert result.returncode == 0, result.stderr
    after = json.loads(state.read_text(encoding="utf-8"))
    assert after["rounds"][0]["scout"] == original["rounds"][0]["scout"]
    assert after["operations"][:-1] == original["operations"]
    assert (repo / ".scratch" / "round-1-scout.json").read_bytes() == original_file
    effective = _engine_module().effective_scout_reconciliation(after, 0)
    assert [row["disposition"] for row in effective["reconciliation"]] == metadata["reconciliation"]
    before = state.read_bytes()
    assert _run(repo, *arguments).returncode == 0
    assert state.read_bytes() == before
    assert _run(repo, "close", "--state", state, "--operation-id", "close-after-receiving",
                "--outcome", "converged").returncode == 0
    assert _run(repo, "validate", "--state", state, "--require-v2", "--require-terminal").returncode == 0


@pytest.mark.parametrize("fault", ["missing_rows", "empty_rows", "missing_finding", "wrong_digest",
                                  "missing_evidence", "replace_original_rows"])
def test_empty_scout_disposition_receiving_rejects_unqualified_input(tmp_path: Path, fault: str) -> None:
    repo = _repo(tmp_path)
    original_rows = ["original disposition"] if fault == "replace_original_rows" else []
    state, receipt = _completed_grouped_scout(repo, ["a", "b"], original_rows)
    metadata = {**_scout_metadata(state, [0, 1]), "version": 2,
                "reconciliation": ["verified a", "verified b"]}
    if fault == "missing_rows":
        del metadata["reconciliation"]
    elif fault == "empty_rows":
        metadata["reconciliation"] = []
    elif fault == "missing_finding":
        metadata["links"].pop()
    elif fault == "wrong_digest":
        metadata["scout_result_sha256"] = "0" * 64
    elif fault == "missing_evidence":
        metadata["evidence"] = ""
    before = state.read_bytes()
    result = _run(repo, *_amend_arguments(repo, state, receipt, metadata, "invalid-new-rows"))
    assert result.returncode == 1 and "RLSTATE_" in result.stderr
    assert state.read_bytes() == before



def _bind_loop_receiving_sources(item: Path, data: dict, receipt: dict, events: list[dict], metadata: dict):
    block = data["rounds"][0]["deep"]
    original = {key: block[key] for key in _engine_module().VERDICT_RESULT_FIELDS if key in block}
    original_path = item / "original-result.json"
    original_path.write_text(json.dumps(original), encoding="utf-8")
    claims = block.get("blockers") or [block["rationale"]]
    summary = {
        "target": {"role": "architecture-reviewer", "scope": events[0]["scope"],
                   "angle": "architecture-deep", "artifact_revision": receipt["artifact_revision"],
                   "verdict": "REVISE", "text": "Original independent-input procedural refusal."},
        "replacement": {"role": "architecture-reviewer", "scope": events[1]["scope"],
                        "angle": "architecture-deep", "artifact_revision": receipt["artifact_revision"],
                        "verdict": "PASS", "claims": [
                            {"id": f"finding-{i}", "verdict": "verified",
                             "text": "Fresh independent review explicitly reverified this original obligation."}
                            for i in range(len(claims))]},
        "native": {"authorRunId": "separate-artifact-author", "reviewerRunId": events[1]["runId"]},
    }
    (item / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    def anchor(ref, path):
        return {"source": {"kind": "artifact", "ref": ref},
                "sourceSha256": hashlib.sha256((item / ref).read_bytes()).hexdigest(),
                "selector": {"kind": "json-value", "path": path}}
    field = "blockers" if original.get("blockers") else "rationale"
    subject = {"artifactKey": data["rounds"][0]["artifact"]["snapshot"],
               "revision": receipt["artifact_revision"]}
    proof = {
        "version": 2,
        "target": {"runId": events[0]["runId"], "rawLineSha256": hashlib.sha256(json.dumps(events[0]).encode()).hexdigest()},
        "reviewerPass": {"runId": events[1]["runId"], "rawLineSha256": hashlib.sha256(json.dumps(events[1]).encode()).hexdigest()},
        "reports": {"targetSha256": anchor("summary.json", [])["sourceSha256"],
                    "passSha256": anchor("summary.json", [])["sourceSha256"]},
        "subject": {"before": subject, "after": subject},
        "bindingEvidence": {
            "scope": {"relation": "same", "sources": [anchor("summary.json", ["target", "scope"]), anchor("summary.json", ["replacement", "scope"])]},
            "angle": {"value": "architecture-deep", "sources": [anchor("summary.json", ["target", "angle"]), anchor("summary.json", ["replacement", "angle"])]},
            "lineage": {"sources": [anchor("summary.json", ["target", "artifact_revision"]), anchor("summary.json", ["replacement", "artifact_revision"])]},
            "nativeReceiving": {"facts": [{"kind": "review", "ref": "summary.json", "result": "Actual synthetic Root receiving, not a recovered transcript."}],
                                "sources": [anchor("summary.json", ["native"])]},
        },
        "findingEvidence": {"completeTargetFindings": anchor("original-result.json", [field])},
        "rootSemanticReceiving": {"version": 1, "action": "receive-independent-review-claims",
            "findings": [{"findingId": f"finding-{i}",
                          "targetFinding": anchor("original-result.json", [field, i] if field == "blockers" else [field]),
                          "reviewerClaimUnit": anchor("summary.json", ["replacement", "claims", i]),
                          "reviewedRevision": receipt["artifact_revision"],
                          "meaning": "reviewer-explicitly-reverified-corrected-finding"} for i in range(len(claims))]},
    }
    metadata["version"] = 2
    metadata["source_binding"] = {
        "version": 1, "action": "receive-original-loop-review-association",
        "loop": {"loopId": data["loop_id"], "round": 1, "lane": "deep",
                 "attemptId": receipt["attempts"]["deep"], "artifactRevision": receipt["artifact_revision"]},
        "reviewedRole": "architecture-reviewer",
        "originalResult": anchor("original-result.json", []),
        "targetSummary": anchor("summary.json", ["target"]),
        "reviewerSummary": anchor("summary.json", ["replacement"]),
        "evidenceLimitations": "Synthetic retained canonical summary; not a recovered full input-access transcript.",
        "proof": proof,
    }
    return metadata


def _completed_revise_with_ledger(repo: Path, *, scout_findings=(), surgical_verdict="PASS", deep_retries=0, deep_blockers=None):
    state, receipt = _begin(repo)
    for index in range(deep_retries):
        attempt = receipt["attempts"]["deep"]
        failure = _run(repo, "record-failure", "--state", state, "--operation-id", f"failure-{index}",
                       "--round", 1, "--lane", "deep", "--attempt-id", attempt,
                       "--artifact-revision", receipt["artifact_revision"], "--failure", "error")
        assert failure.returncode == 0, failure.stderr
        retry = _run(repo, "admit-retry", "--state", state, "--operation-id", f"retry-{index}",
                     "--round", 1, "--lane", "deep", "--failed-attempt-id", attempt)
        assert retry.returncode == 0, retry.stderr
        receipt["attempts"]["deep"] = json.loads(retry.stdout)["attempt_id"]
    for lane in ("surgical", "deep", "scout"):
        verdict = "REVISE" if lane == "deep" else surgical_verdict if lane == "surgical" else "PASS"
        extra = {"findings": list(scout_findings), "reconciliation": []} if lane == "scout" else {}
        if lane == "deep" and deep_blockers is not None:
            extra["blockers"] = deep_blockers
        result = _record_round(repo, state, receipt, 1, lane, verdict, **extra)
        assert result.returncode == 0, result.stderr
    assert _run(repo, "complete-round", "--state", state, "--operation-id", "complete-revise",
                "--round", 1).returncode == 0
    item = repo / "work-items/active/review-fixture"
    item.mkdir(parents=True)
    (item / "status.md").write_text("# Status\n\n## Current state\nopen\n", encoding="utf-8")
    data = json.loads(state.read_text(encoding="utf-8"))
    (item / "design.md").write_bytes((repo / data["rounds"][0]["artifact"]["snapshot"]).read_bytes())
    base = {
        "schemaVersion": 2, "workItem": "review-fixture", "role": "architecture-reviewer",
        "executionRole": "internal", "scope": ["Original architecture deep review"],
        "artifact": "summary.json", "effort": "xhigh", "provider": "codex",
        "startedAt": "2026-10-29T10:00:00Z", "updatedAt": "2026-10-29T10:00:00Z",
    }
    target = {**base, "runId": "original-procedural-review", "status": "revise", "gate": "REVISE",
              "findingClass": "correctness"}
    closer = {**base, "runId": "independent-same-artifact-review", "status": "completed", "gate": "PASS",
              "scope": ["Independent same-subject re-verification"], "closesRunIds": [target["runId"]],
              "evidence": [{"kind": "review", "ref": "synthetic independent review of unchanged frozen artifact"}]}
    (item / "agent-runs.jsonl").write_text("\n".join(json.dumps(e) for e in (target, closer)) + "\n", encoding="utf-8")
    metadata = {
        "version": 1, "original_result_sha256": _engine_module()._value_sha256(data["rounds"][0]["deep"]),
        "expected_head": None, "work_item": "work-items/active/review-fixture",
        "target_run_id": target["runId"], "closer_run_id": closer["runId"],
        "ledger_lane": "architecture-deep",
        "evidence": "Synthetic Root association of the actual original deep result and its independently qualified recorded-equivalent closure.",
    }
    metadata = _bind_loop_receiving_sources(item, data, receipt, [target, closer], metadata)
    return state, receipt, item, metadata


def _verdict_closure_arguments(repo: Path, state: Path, receipt: dict, metadata: dict, operation="receive-closure"):
    path = _text(repo / ".scratch" / (operation + "-closure.json"), json.dumps(metadata))
    return ["receive-verdict-closure", "--state", state, "--operation-id", operation,
            "--round", 1, "--lane", "deep", "--attempt-id", receipt["attempts"]["deep"],
            "--artifact-revision", receipt["artifact_revision"], "--metadata-file", path]


def test_same_artifact_qualified_closure_preserves_original_revise_and_replays(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    before = json.loads(state.read_text(encoding="utf-8"))
    ledger_before = (item / "agent-runs.jsonl").read_bytes()
    args = _verdict_closure_arguments(repo, state, receipt, metadata)
    result = _run(repo, *args)
    assert result.returncode == 0, result.stderr
    after = json.loads(state.read_text(encoding="utf-8"))
    assert after["rounds"][0]["deep"] == before["rounds"][0]["deep"]
    assert after["rounds"][0]["deep"]["verdict"] == "REVISE"
    assert after["rounds"][0]["lane_failures"] == before["rounds"][0]["lane_failures"]
    assert after["operations"][:-1] == before["operations"]
    assert (item / "agent-runs.jsonl").read_bytes() == ledger_before
    assert _engine_module().effective_verdict(after, 0, "deep") == "PASS"
    image = state.read_bytes()
    assert _run(repo, *args).returncode == 0
    assert state.read_bytes() == image
    close = _run(repo, "close", "--state", state, "--operation-id", "close-reverified", "--outcome", "converged")
    assert close.returncode == 0, close.stderr
    result = _run(repo, "validate", "--state", state, "--require-v2", "--require-terminal")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["effective_verdicts"] == {"surgical": "PASS", "deep": "PASS"}


@pytest.mark.parametrize("fault", ["wrong_revision", "wrong_lane", "wrong_role", "wrong_scope",
                                  "missing_relation", "unknown_target", "wrong_result", "empty_evidence"])
def test_verdict_closure_rejects_unqualified_replacements_without_effects(tmp_path: Path, fault: str) -> None:
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    ledger = item / "agent-runs.jsonl"
    events = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    if fault == "wrong_revision":
        events[1]["artifactRevision"] = "sha256:" + "0" * 64
    elif fault == "wrong_lane":
        events[1]["lane"] = "different-angle"
    elif fault == "wrong_role":
        events[1]["role"] = "qa-engineer"
    elif fault == "wrong_scope":
        events[1]["scope"] = ["different task"]
    elif fault == "missing_relation":
        events[1].pop("closesRunIds")
    elif fault == "unknown_target":
        metadata["target_run_id"] = "unrelated-review"
    elif fault == "wrong_result":
        metadata["original_result_sha256"] = "0" * 64
    elif fault == "empty_evidence":
        metadata["evidence"] = ""
    ledger.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    before = state.read_bytes()
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode != 0
    assert state.read_bytes() == before


@pytest.mark.parametrize("pending", ["surgical", "scout"])
def test_receiving_one_verdict_does_not_clear_other_obligations(tmp_path: Path, pending: str) -> None:
    repo = _repo(tmp_path)
    state, receipt, _item, metadata = _completed_revise_with_ledger(
        repo, scout_findings=["unreconciled"] if pending == "scout" else [],
        surgical_verdict="REVISE" if pending == "surgical" else "PASS")
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode == 0, result.stderr
    before = state.read_bytes()
    close = _run(repo, "close", "--state", state, "--operation-id", "not-converged", "--outcome", "converged")
    assert close.returncode == 1
    assert state.read_bytes() == before


def test_verdict_closure_rechecks_current_source_before_convergence(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode == 0, result.stderr
    ledger = item / "agent-runs.jsonl"
    events = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    events[1]["gate"] = "REVISE"
    events[1]["status"] = "revise"
    events[1].pop("closesRunIds")
    ledger.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    before = state.read_bytes()
    result = _run(repo, "close", "--state", state, "--operation-id", "stale-close", "--outcome", "converged")
    assert result.returncode == 1 and "RLSTATE_CLOSURE_UNQUALIFIED" in result.stderr
    assert state.read_bytes() == before


def test_verdict_receiving_does_not_reset_retry_budget(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt, _item, metadata = _completed_revise_with_ledger(repo, deep_retries=3)
    before = state.read_bytes()
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode == 1 and "budget" in result.stderr
    assert state.read_bytes() == before


def test_received_verdict_history_rejects_malformed_and_dangling_receipts(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt, _item, metadata = _completed_revise_with_ledger(repo)
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode == 0, result.stderr
    original = json.loads(state.read_text(encoding="utf-8"))
    module = _engine_module()
    for fault in ("closer_type", "head", "fingerprint", "original"):
        data = json.loads(json.dumps(original))
        if fault == "closer_type":
            data["operations"][-1]["receipt"]["verdict_closure"]["closer_run_id"] = []
        elif fault == "head":
            data["rounds"][0]["verdict_closures"]["deep"]["operation_id"] = "not-present"
        elif fault == "fingerprint":
            data["operations"][-1]["fingerprint"] = "0" * 64
        else:
            data["rounds"][0]["deep"]["rationale"] = "rewritten original"
        assert module.validate_v2(data), fault


def _refresh_proof_row_hashes(metadata, events):
    proof = metadata["source_binding"]["proof"]
    for key, event in zip(("target", "reviewerPass"), events):
        proof[key] = {"runId": event["runId"], "rawLineSha256": hashlib.sha256(json.dumps(event).encode()).hexdigest()}


def _rewrite_bound_source(value, old_ref, new_ref, payload, *, prose=False):
    if isinstance(value, dict):
        if set(value) == {"source", "sourceSha256", "selector"} and value["source"]["ref"] == old_ref:
            value["source"]["ref"] = new_ref
            value["sourceSha256"] = hashlib.sha256(payload).hexdigest()
            if prose:
                value["selector"] = {"kind": "utf8-range", "start": 0, "end": len(payload)}
        else:
            for child in value.values():
                _rewrite_bound_source(child, old_ref, new_ref, payload, prose=prose)
    elif isinstance(value, list):
        for child in value:
            _rewrite_bound_source(child, old_ref, new_ref, payload, prose=prose)


def test_current_receiving_rejects_coherent_wrong_pair_and_angle(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    ledger = item / "agent-runs.jsonl"
    events = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    for event in events:
        event.update(role="qa-engineer", lane="unrelated-angle", scope=["unrelated task"])
    metadata["ledger_lane"] = "unrelated-angle"
    metadata["source_binding"]["reviewedRole"] = "qa-engineer"
    metadata["source_binding"]["proof"]["bindingEvidence"]["angle"]["value"] = "unrelated-angle"
    _refresh_proof_row_hashes(metadata, events)
    ledger.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    before = state.read_bytes()
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode == 1 and "RLSTATE_CLOSURE_UNQUALIFIED" in result.stderr
    assert state.read_bytes() == before


@pytest.mark.parametrize("source", ["summary.json", "original-result.json"])
def test_received_source_content_drift_cannot_converge(tmp_path: Path, source: str) -> None:
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode == 0, result.stderr
    (item / source).write_text('{"unrelated": "replacement bytes"}', encoding="utf-8")
    before = state.read_bytes()
    close = _run(repo, "close", "--state", state, "--operation-id", "drift-close", "--outcome", "converged")
    assert close.returncode == 1 and "RLSTATE_CLOSURE_UNQUALIFIED" in close.stderr
    assert state.read_bytes() == before


def test_original_source_must_equal_recorded_result_even_with_fresh_labels(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    path = item / "original-result.json"
    original = json.loads(path.read_text(encoding="utf-8"))
    original["rationale"] = "Different original review"
    path.write_text(json.dumps(original), encoding="utf-8")
    _rewrite_bound_source(metadata, path.name, path.name, path.read_bytes())
    before = state.read_bytes()
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode == 1 and "RLSTATE_CLOSURE_UNQUALIFIED" in result.stderr
    assert state.read_bytes() == before


def test_retained_prose_summary_needs_no_fabricated_historical_fields(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    ledger = item / "agent-runs.jsonl"
    events = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    assert "artifactRevision" not in events[0] and "lane" not in events[0]
    assert events[0]["scope"] != events[1]["scope"]
    text = ("Original architecture deep review refused acceptance for input contamination. "
            "The fresh independent architecture reviewer explicitly reverified that procedural "
            "obligation on unchanged " + receipt["artifact_revision"] +
            " and returned design-only PASS. Runtime/contact holds remain. "
            "This is a retained canonical summary, not a recovered full input-access transcript.\n")
    payload = text.encode("utf-8")
    (item / "status.md").write_bytes(payload)
    for event in events:
        event["artifact"] = "status.md"
    _refresh_proof_row_hashes(metadata, events)
    _rewrite_bound_source(metadata, "summary.json", "status.md", payload, prose=True)
    proof = metadata["source_binding"]["proof"]
    proof["reports"] = {"targetSha256": hashlib.sha256(payload).hexdigest(),
                        "passSha256": hashlib.sha256(payload).hexdigest()}
    ledger.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    before = ledger.read_bytes()
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode == 0, result.stderr
    assert ledger.read_bytes() == before
    result = _run(repo, "close", "--state", state, "--operation-id", "prose-close", "--outcome", "converged")
    assert result.returncode == 0, result.stderr


def test_explicit_immutable_summary_capture_preserves_current_receiving(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    payload = (item / "summary.json").read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    ref = "review-artifact-custody/" + digest
    capture = item / ref
    capture.parent.mkdir()
    capture.write_bytes(payload)  # Actual present source captured now, no invented old transcript.
    _rewrite_bound_source(metadata, "summary.json", ref, payload)
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode == 0, result.stderr
    # An unrelated live status update cannot alter the explicitly retained reviewed summary.
    (item / "summary.json").write_text('{"later_status": "independent progress"}', encoding="utf-8")
    result = _run(repo, "close", "--state", state, "--operation-id", "captured-close", "--outcome", "converged")
    assert result.returncode == 0, result.stderr
    capture.write_text("changed authoritative capture", encoding="utf-8")
    result = _run(repo, "validate", "--state", state, "--require-v2", "--require-terminal")
    assert result.returncode == 1 and "RLSTATE_CLOSURE_UNQUALIFIED" in result.stderr


def test_unrelated_capture_cannot_replace_actual_summary_at_receiving(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    payload = b'{"unrelated": "not the actual current summary"}'
    digest = hashlib.sha256(payload).hexdigest()
    ref = "review-artifact-custody/" + digest
    capture = item / ref
    capture.parent.mkdir()
    capture.write_bytes(payload)
    _rewrite_bound_source(metadata, "summary.json", ref, payload)
    metadata["source_binding"]["proof"]["reports"] = {"targetSha256": digest, "passSha256": digest}
    before = state.read_bytes()
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode == 1 and "RLSTATE_CLOSURE_UNQUALIFIED" in result.stderr
    assert state.read_bytes() == before

@pytest.mark.parametrize("fault", ["wrong_claim_id", "wrong_claim_finding_id", "negative_sibling", "negative_claim", "bare_pass", "wrong_parent_id", "hidden_dispositions", "scalar_summary_wrong_id", "scalar_summary_negative", "nested_pass_negative", "nested_pass_wrong_id"])
def test_receiving_rejects_exposed_finding_contradictions(tmp_path: Path, fault: str) -> None:
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    source = item / "summary.json"
    summary = json.loads(source.read_text(encoding="utf-8"))
    claim = summary["replacement"]["claims"][0]
    if fault in {"wrong_claim_id", "wrong_parent_id", "scalar_summary_wrong_id", "nested_pass_wrong_id"}:
        claim["id"] = "different-obligation"
    elif fault == "wrong_claim_finding_id":
        claim["findingId"] = "different-obligation"
    elif fault in {"negative_sibling", "hidden_dispositions", "scalar_summary_negative", "nested_pass_negative"}:
        summary["replacement"]["priorFindingDispositions"] = [
            {"id": "finding-0", "verdict": "not-verified", "text": "The original obligation remains."}]
    elif fault == "negative_claim":
        claim["verdict"] = "not-verified"
    else:
        summary["replacement"]["claims"][0] = "PASS"
    if fault == "wrong_parent_id":
        metadata["source_binding"]["proof"]["rootSemanticReceiving"]["findings"][0]["reviewerClaimUnit"]["selector"]["path"].append("text")
    if fault == "hidden_dispositions":
        metadata["source_binding"]["reviewerSummary"]["selector"]["path"] = ["replacement", "claims", 0]
    if fault.startswith("nested_pass_"):
        claim["nested"] = {"verdict": "PASS", "text": "Selected positive subreport."}
        metadata["source_binding"]["reviewerSummary"]["selector"]["path"] = ["replacement", "claims", 0, "nested"]
        metadata["source_binding"]["proof"]["rootSemanticReceiving"]["findings"][0]["reviewerClaimUnit"]["selector"]["path"] = ["replacement", "claims", 0, "nested", "text"]
    if fault.startswith("scalar_summary_"):
        metadata["source_binding"]["reviewerSummary"]["selector"]["path"] = ["replacement", "claims", 0, "text"]
        metadata["source_binding"]["proof"]["rootSemanticReceiving"]["findings"][0]["reviewerClaimUnit"]["selector"]["path"] = ["replacement", "claims", 0, "text"]
    payload = json.dumps(summary).encode()
    source.write_bytes(payload)
    _rewrite_bound_source(metadata, "summary.json", "summary.json", payload)
    proof = metadata["source_binding"]["proof"]
    proof["reports"]["targetSha256"] = proof["reports"]["passSha256"] = hashlib.sha256(payload).hexdigest()
    before = state.read_bytes()
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode == 1 and "RLSTATE_CLOSURE_UNQUALIFIED" in result.stderr
    assert state.read_bytes() == before

@pytest.mark.parametrize("blocker", [
    {"findingId": "actual-original", "text": "Original obligation."},
    {"id": "finding-0", "findingId": "actual-original", "text": "Conflicting original identities."},
    {"id": "actual-original", "findingId": "finding-0", "text": "Conflicting original identities."},
])
def test_receiving_preserves_original_typed_finding_identity(tmp_path: Path, blocker: dict) -> None:
    repo = _repo(tmp_path)
    state, receipt, _item, metadata = _completed_revise_with_ledger(repo, deep_blockers=[blocker])
    before = state.read_bytes()
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode == 1 and "RLSTATE_CLOSURE_UNQUALIFIED" in result.stderr
    assert state.read_bytes() == before


def test_selected_closure_preserves_unrelated_launch_diagnostic(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    ledger = item / "agent-runs.jsonl"
    base = {"schemaVersion": 2, "workItem": item.name, "role": "analyst",
            "executionRole": "internal", "gate": "none", "scope": ["old diagnostic"],
            "startedAt": "2026-09-08T00:00:00Z", "updatedAt": "2026-09-08T00:00:01Z"}
    historical = [{**base, "runId": "unrelated-launch", "eventKind": "launch", "status": "running"},
                  {**base, "runId": "unrelated-terminal", "eventKind": "terminal", "status": "cancelled",
                   "launchRunId": "unrelated-launch", "scope": ["different old diagnostic"]}]
    ledger.write_bytes(b"".join(json.dumps(row).encode() + b"\n" for row in historical) + ledger.read_bytes())
    before = ledger.read_bytes()
    engine = _engine_module()
    owner = engine._ledger_closure_owner()
    context = owner.load_effective_ledger_view(repo, item, ledger.relative_to(repo).as_posix())
    diagnostics = list(context.observation.diagnostics)
    owner.derive_event_validity(context.rows, item, diagnostics, context=context)
    assert any("WI-LEDGER-LAUNCH-BINDING" in message and "differs in scope" in message for message in diagnostics)
    received = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert received.returncode == 0, received.stderr
    assert ledger.read_bytes() == before
    assert json.loads(state.read_text(encoding="utf-8"))["rounds"][0]["deep"]["verdict"] == "REVISE"
    close = _run(repo, "close", "--state", state, "--operation-id", "close-selected", "--outcome", "converged")
    assert close.returncode == 0, close.stderr
    assert ledger.read_bytes() == before


@pytest.mark.parametrize("fault", ["malformed-ledger", "duplicate-target", "casefold-target",
                                   "casefold-closer", "target-launch", "closer-launch", "casefold-target-launch",
                                   "casefold-closer-launch", "pending-invalidation"])
def test_selected_closure_still_rejects_unqualified_authority(tmp_path: Path, fault: str) -> None:
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    ledger = item / "agent-runs.jsonl"
    events = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    if fault in {"duplicate-target", "casefold-target", "casefold-closer"}:
        event = dict(events[1 if fault == "casefold-closer" else 0])
        if fault != "duplicate-target":
            event["runId"] = event["runId"].upper()
        events.append(event)
    elif fault in {"target-launch", "closer-launch", "casefold-target-launch", "casefold-closer-launch"}:
        selected = events[0 if "target" in fault else 1]
        launch = {**selected, "runId": "selected-own-launch", "eventKind": "launch",
                  "status": "running", "gate": "none",
                  "scope": selected["scope"] if fault.startswith("casefold") else ["wrong launch scope"]}
        for field in ("closesRunIds", "findingClass", "evidence"):
            launch.pop(field, None)
        selected.update(eventKind="terminal", launchRunId=launch["runId"])
        metadata = _bind_loop_receiving_sources(item, json.loads(state.read_text(encoding="utf-8")), receipt, events, metadata)
        events.insert(0, launch)
        if fault.startswith("casefold"):
            events.append({**launch, "runId": launch["runId"].upper()})
    elif fault == "pending-invalidation":
        digest = hashlib.sha256(json.dumps(events[1]).encode()).hexdigest()
        events.append({"schemaVersion": 2, "runId": "pending-closer-invalidation", "workItem": item.name,
                       "role": "lead", "executionRole": "main", "status": "completed", "gate": "none",
                       "scope": ["ledger-recovery:closure-invalidation"], "eventKind": "closure-invalidation",
                       "invalidatesRunId": events[1]["runId"], "invalidatesEventSha256": digest,
                       "evidence": [{"kind": "manual-check", "ref": events[1]["runId"] + " " + digest}],
                       "startedAt": "2026-10-29T11:00:00Z", "updatedAt": "2026-10-29T11:00:00Z"})
    ledger.write_text("\n".join(json.dumps(row) for row in events) + "\n" + ("{broken\n" if fault == "malformed-ledger" else ""), encoding="utf-8")
    before, history = state.read_bytes(), ledger.read_bytes()
    result = _run(repo, *_verdict_closure_arguments(repo, state, receipt, metadata))
    assert result.returncode != 0, fault
    assert state.read_bytes() == before and ledger.read_bytes() == history


def test_positive_closure_output_clears_stale_map_on_context_refusal(tmp_path: Path) -> None:
    from dataclasses import replace
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    owner = _engine_module()._ledger_closure_owner()
    context = owner.load_effective_ledger_view(repo, item, (item / "agent-runs.jsonl").relative_to(repo).as_posix())
    validity = owner.derive_event_validity(context.rows, item, [], context=context)
    closed = {metadata["target_run_id"]: metadata["closer_run_id"]}
    errors = []
    owner.validate_closure(context.rows, errors, validity=validity,
                           context=replace(context, invocation_token=object()), closed_relations_out=closed)
    assert errors and not closed


def test_selected_closure_rechecks_source_after_report_receiving(tmp_path: Path, monkeypatch) -> None:
    repo = _repo(tmp_path)
    state, receipt, item, metadata = _completed_revise_with_ledger(repo)
    engine = _engine_module()
    owner = engine._ledger_closure_owner()
    receive = owner.qualify_review_loop_receiving_sources_v1
    ledger = item / "agent-runs.jsonl"
    before = state.read_bytes()
    def changed_after_receiving(*args, **kwargs):
        result = receive(*args, **kwargs)
        ledger.write_bytes(ledger.read_bytes() + b"{changed-during-receiving\n")
        return result
    monkeypatch.setattr(owner, "qualify_review_loop_receiving_sources_v1", changed_after_receiving)
    with pytest.raises(engine.StateError, match="RLSTATE_CLOSURE_UNQUALIFIED"):
        engine._qualify_ledger_closure(repo, metadata, receipt["artifact_revision"],
                                      data=json.loads(before), round_number=1, lane="deep",
                                      attempt_id=receipt["attempts"]["deep"])
    assert state.read_bytes() == before
def test_recovery_requests_no_deletion_with_an_unresolved_sibling_state(tmp_path, monkeypatch):
    engine = _engine_module()
    reviews = tmp_path / ".scratch" / "reviews"
    loop = reviews / "loop-a"
    state = loop / "state.json"
    sibling = _text(loop / "previous-state.dat", "unresolved sibling state")
    snapshot = _text(loop / "artifacts" / "round-1-owned.snapshot", "preserved fixture")
    calls = []
    monkeypatch.setattr(Path, "unlink", lambda path: calls.append(path))
    with pytest.raises(engine.StateError, match="ambiguous"):
        engine._recover_owned_resources(state, tmp_path, reviews, allow_absent=True)
    assert calls == []
    assert sibling.read_text(encoding="utf-8") == "unresolved sibling state"
    assert snapshot.read_text(encoding="utf-8") == "preserved fixture"


def test_recovery_retains_single_legacy_named_state_and_uses_the_loop_lock(tmp_path, monkeypatch):
    engine = _engine_module()
    reviews = tmp_path / ".scratch" / "reviews"
    state = reviews / "loop-a" / "legacy-state.json"
    snapshot = _text(state.parent / "artifacts" / "round-1-owned.snapshot", "fixture")
    _text(state.with_suffix(".json.lock"), "legacy lock")
    calls = []
    monkeypatch.setattr(Path, "unlink", lambda path: calls.append(path))
    assert engine._loop_lock_path(state, reviews) == engine._loop_lock_path(
        state.with_name("state.json"), reviews
    )
    result = engine._recover_owned_resources(state, tmp_path, reviews, allow_absent=True)
    assert result["snapshots"] == 1
    assert calls == []
    assert snapshot.is_file()


def test_recovery_does_not_request_deletion_for_a_misplaced_record(tmp_path, monkeypatch):
    engine = _engine_module()
    reviews = tmp_path / ".scratch" / "reviews"
    state = reviews / "loop-a" / "state.json"
    _text(state.parent / "artifacts" / "round-1-owned.snapshot", "preserved fixture")
    monkeypatch.setattr(engine, "_recovery_record", lambda *_args, **_kwargs: {
        "schema_version": 2, "loop_id": "other-loop"
    })
    calls = []
    monkeypatch.setattr(Path, "unlink", lambda path: calls.append(path))
    with pytest.raises(engine.StateError, match="loop identity"):
        engine._recover_owned_resources(state, tmp_path, reviews, allow_absent=False)
    assert calls == []


def test_recovery_preserves_unowned_pending_and_backup_even_if_names_match(tmp_path, monkeypatch):
    engine = _engine_module()
    reviews = tmp_path / ".scratch" / "reviews"
    state = reviews / "loop-a" / "state.json"
    pending = _text(state.parent / ".state.json.uncertain.tmp", "pending")
    backup = _text(state.with_name(state.name + ".v1-backup"), "backup")
    calls = []
    monkeypatch.setattr(Path, "unlink", lambda path: calls.append(path))
    result = engine._recover_owned_resources(state, tmp_path, reviews, allow_absent=True)
    assert result == {"pending": 1, "snapshots": 0, "backups": 1}
    assert calls == []
    assert pending.is_file() and backup.is_file()


def test_custom_state_lock_respects_a_live_previous_helper(tmp_path):
    engine = _engine_module()
    reviews = tmp_path / ".scratch" / "reviews"
    state = reviews / "loop-a" / "legacy.json"
    state.parent.mkdir(parents=True)
    with engine._Lock(state.with_name(state.name + ".lock"), tmp_path, reviews):
        with pytest.raises(engine.StateError) as caught:
            with engine._lock_loop_state(state, tmp_path, reviews):
                pytest.fail("entered mutation despite a held previous-version lock")
        assert caught.value.failure_id == "RLSTATE_LOCKED"
    with engine._lock_loop_state(state, tmp_path, reviews):
        pass


@pytest.mark.parametrize("matching", [False, True])
def test_snapshot_publication_never_replaces_occupied_immutable_name(tmp_path, monkeypatch, matching):
    engine = _engine_module()
    reviews = tmp_path / ".scratch" / "reviews"
    source = _text(tmp_path / "source", "expected")
    artifacts = reviews / "loop-a" / "artifacts"
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    path = _text(artifacts / f"round-1-{digest}.snapshot", "expected" if matching else "other")
    prior = path.stat()
    operation = "rename" if os.name == "nt" else "link"
    real_publish = getattr(os, operation)
    targets = []

    def occupied(staged, destination):
        targets.append(destination)
        return real_publish(staged, destination)

    monkeypatch.setattr(os, operation, occupied)
    if matching:
        outcome = engine._freeze_snapshot(source, tmp_path, reviews, "loop-a", 1, expected_digest=digest)
        assert outcome["snapshot"] == path.relative_to(tmp_path).as_posix()
    else:
        with pytest.raises(engine.StateError, match="incumbent retained"):
            engine._freeze_snapshot(source, tmp_path, reviews, "loop-a", 1, expected_digest=digest)
    assert targets == [path]
    assert path.read_text(encoding="utf-8") == ("expected" if matching else "other")
    assert path.stat().st_ino == prior.st_ino


def test_snapshot_rejects_source_change_after_fingerprinting(tmp_path):
    engine = _engine_module()
    reviews = tmp_path / ".scratch" / "reviews"
    source = _text(tmp_path / "source", "expected")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    source.write_text("changed", encoding="utf-8")
    artifacts = reviews / "loop-a" / "artifacts"
    _text(artifacts / "round-1-previous.snapshot", "keep")
    before = _tree_bytes(artifacts)
    with pytest.raises(engine.StateError, match="RLSTATE_REVISION_MISMATCH"):
        engine._freeze_snapshot(source, tmp_path, reviews, "loop-a", 2, expected_digest=digest)
    assert _tree_bytes(artifacts) == before


def test_snapshot_noreplace_unavailable_does_not_fall_back_to_overwrite(tmp_path, monkeypatch):
    engine = _engine_module()
    reviews = tmp_path / ".scratch" / "reviews"
    source = _text(tmp_path / "source", "expected")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    operation = "rename" if os.name == "nt" else "link"
    monkeypatch.setattr(os, operation, lambda *_: (_ for _ in ()).throw(OSError("unavailable")))
    calls = []
    monkeypatch.setattr(os, "replace", lambda *paths: calls.append(paths))
    with pytest.raises(engine.StateError, match="original input retained"):
        engine._freeze_snapshot(source, tmp_path, reviews, "loop-a", 1, expected_digest=digest)
    assert calls == []
    assert source.read_text(encoding="utf-8") == "expected"


def test_migration_backup_exclusive_refusal_requests_no_unlink(tmp_path, monkeypatch):
    engine = _engine_module()
    reviews = tmp_path / ".scratch" / "reviews"
    backup = reviews / "loop-a" / "state.json.v1-backup"
    backup.parent.mkdir(parents=True)
    real_open = os.open
    calls = []

    def fail_exclusive(path, flags, *args, **kwargs):
        if Path(path) == backup and flags & os.O_EXCL:
            raise FileExistsError("concurrent backup already created")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", fail_exclusive)
    monkeypatch.setattr(Path, "unlink", lambda path: calls.append(path))
    with pytest.raises(engine.StateError) as caught:
        engine._write_migration_backup(backup, b"original", tmp_path, reviews)
    assert caught.value.failure_id == "RLSTATE_OPERATION_CONFLICT"
    assert calls == []

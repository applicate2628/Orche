import json
import hashlib
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "scripts" / "agent-run-ledger.py"
VALIDATOR = ROOT / "scripts" / "validate-work-item-state.py"


def run_ledger(work_item: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(LEDGER), "--work-item", str(work_item), *args],
        text=True,
        capture_output=True,
    )


def run_validator(work_item: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(VALIDATOR), "--work-item", str(work_item)],
        text=True,
        capture_output=True,
    )


def custody_fixture(tmp_path: Path) -> tuple[Path, Path, str, str, str]:
    parent = tmp_path / "parent"
    parent.mkdir()
    subprocess.run(["git", "init", "-q", str(parent)], check=True)
    subprocess.run(["git", "-C", str(parent), "config", "user.name", "Fixture"], check=True)
    subprocess.run(["git", "-C", str(parent), "config", "user.email", "fixture@example.invalid"], check=True)
    (parent / "seed.txt").write_text("seed\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(parent), "add", "seed.txt"], check=True)
    subprocess.run(["git", "-C", str(parent), "commit", "-qm", "seed"], check=True)
    source = tmp_path / "source"
    subprocess.run(["git", "-C", str(parent), "worktree", "add", "-q", "-b", "source", str(source)], check=True)
    item = prepare_valid_work_item(parent)
    key = "work-items/active/front/review.md"
    source_artifact = source / key
    source_artifact.parent.mkdir(parents=True)
    source_artifact.write_bytes(b"reviewer-approved W bytes\n")
    decoy = parent / "work-items" / "archive" / "2026-09" / "front" / "review.md"
    decoy.parent.mkdir(parents=True)
    decoy.write_bytes(b"different P archive bytes\n")
    target = {
        "schemaVersion": 2, "runId": "run-custody-target-001", "workItem": item.name,
        "role": "architecture-reviewer", "executionRole": "internal", "status": "revise",
        "gate": "REVISE", "scope": ["review"], "artifact": key, "lane": "architecture",
        "effort": "medium", "provider": "codex", "startedAt": "2026-09-28T00:00:00Z",
        "updatedAt": "2026-09-28T00:00:00Z",
    }
    raw = json.dumps(target, separators=(",", ":")).encode("utf-8")
    (item / "agent-runs.jsonl").write_bytes(raw + b"\n")
    worktree_id = Path(subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "--absolute-git-dir"], text=True,
    ).strip()).name
    return item, source, key, hashlib.sha256(raw).hexdigest(), worktree_id


def custody_append(item: Path, source: Path, key: str, target_sha: str, worktree_id: str,
                   approved_sha: str, *, effort: str = "medium",
                   target_id: str = "run-custody-target-001",
                   closer_id: str = "run-custody-closer-001") -> subprocess.CompletedProcess:
    return run_ledger(
        item, "append", "--run-id", closer_id, "--role", "architecture-reviewer",
        "--execution-role", "internal", "--status", "completed", "--gate", "PASS",
        "--scope", "review", "--artifact", key, "--event-kind", "standalone",
        "--closes", target_id, "--artifact-revision", approved_sha,
        "--lane", "architecture", "--effort", effort, "--provider", "codex",
        "--evidence", "review:independent review", "--source-worktree", str(source),
        "--expected-source-worktree-id", worktree_id,
        "--expected-reviewed-sha256", approved_sha,
        "--expected-ledger-sha256", hashlib.sha256((item / "agent-runs.jsonl").read_bytes()).hexdigest(),
        "--target-raw-line-sha256", target_sha,
    )


def test_custody_uses_approved_w_bytes_not_parent_archive(tmp_path: Path) -> None:
    item, source, key, target_sha, worktree_id = custody_fixture(tmp_path)
    approved = (source / key).read_bytes()
    approved_sha = hashlib.sha256(approved).hexdigest()
    before = (item / "agent-runs.jsonl").read_bytes()
    result = custody_append(item, source, key, target_sha, worktree_id, approved_sha)
    assert result.returncode == 0, result.stderr
    events = [json.loads(line) for line in (item / "agent-runs.jsonl").read_text(encoding="utf-8").splitlines()]
    custody = events[-1]["reviewArtifactCustody"]
    assert (item / custody["snapshot"]).read_bytes() == approved
    assert events[-1]["artifact"] == key
    assert (item / "agent-runs.jsonl").read_bytes().startswith(before)
    assert run_validator(item).returncode == 0


def test_custody_two_targets_reuse_one_exact_snapshot(tmp_path: Path) -> None:
    item, source, key, first_sha, worktree_id = custody_fixture(tmp_path)
    ledger = item / "agent-runs.jsonl"
    first = json.loads(ledger.read_text(encoding="utf-8"))
    second = {**first, "runId": "run-custody-target-002"}
    second_raw = json.dumps(second, separators=(",", ":")).encode("utf-8")
    ledger.write_bytes(ledger.read_bytes() + second_raw + b"\n")
    prefix = ledger.read_bytes()
    approved_sha = hashlib.sha256((source / key).read_bytes()).hexdigest()
    first_result = custody_append(item, source, key, first_sha, worktree_id, approved_sha)
    assert first_result.returncode == 0, first_result.stderr
    second_result = custody_append(
        item, source, key, hashlib.sha256(second_raw).hexdigest(), worktree_id,
        approved_sha, target_id=second["runId"], closer_id="run-custody-closer-002",
    )
    assert second_result.returncode == 0, second_result.stderr
    assert ledger.read_bytes().startswith(prefix)
    events = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    assert [row["reviewArtifactCustody"]["targetRunId"] for row in events[2:]] == [first["runId"], second["runId"]]
    assert events[2]["reviewArtifactCustody"]["snapshot"] == events[3]["reviewArtifactCustody"]["snapshot"]
    assert len(list((item / "review-artifact-custody").iterdir())) == 1
    assert run_validator(item).returncode == 0
    (source / key).unlink()
    assert run_validator(item).returncode == 0


def historical_pass_h1_fixture(tmp_path: Path, state: str):
    fixture_path = ROOT / "tests" / "test_ledger_h1_effective_view.py"
    spec = importlib.util.spec_from_file_location("custody_h1_fixtures", fixture_path)
    fixtures = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixtures)
    validator = load_ledger_module().load_validator()
    root = tmp_path / state
    artifacts, items, paths, _ = fixtures.synthetic_artifacts(
        validator, root, sealed_closer_artifact="target.md",
    )
    if state == "revoked":
        artifacts = fixtures.revoked_artifacts(validator, artifacts)
    fixtures.materialize_live_artifacts(root, artifacts)
    item = items[0]
    (item / "status.md").write_text(valid_status(), encoding="utf-8")
    source = root / "original-copy.md"
    source.write_bytes((item / "target.md").read_bytes())
    raw = (item / "agent-runs.jsonl").read_bytes()
    target_raw = raw.splitlines()[3]
    target = json.loads(target_raw)
    return validator, root, item, source, raw, target_raw, target, paths[0]


@pytest.mark.parametrize("missing_before_apply", [False, True], ids=["present-at-apply", "missing-at-apply"])
@pytest.mark.parametrize("state", ["active", "revoked"])
def test_historical_pass_custody_preserves_live_and_revoked_h1_authority(
    tmp_path: Path, state: str, missing_before_apply: bool,
) -> None:
    validator, root, item, source, raw, target_raw, target, path = historical_pass_h1_fixture(tmp_path, state)
    baseline_context = validator.load_effective_ledger_view(root, item, path)
    baseline_errors = []
    baseline = validator.derive_event_validity(
        baseline_context.rows, item, baseline_errors, context=baseline_context,
    )
    if missing_before_apply:
        (item / "target.md").unlink()
    result = subprocess.run([
        sys.executable, str(ROOT / "scripts" / "mutate-work-item.py"),
        "retain-pass-artifact", "--root", str(root), "--slug", item.name,
        "--run-id", target["runId"], "--raw-line-ordinal", "4",
        "--expected-raw-line-sha256", hashlib.sha256(target_raw).hexdigest(),
        "--expected-ledger-sha256", hashlib.sha256(raw).hexdigest(),
        "--source-artifact", "original-copy.md", "--expected-original-sha256",
        hashlib.sha256(source.read_bytes()).hexdigest(), "--apply",
    ], capture_output=True, text=True)
    assert result.returncode == 0, (state, result.stdout, result.stderr)
    if not missing_before_apply:
        (item / "target.md").unlink()
    context = validator.load_effective_ledger_view(root, item, path)
    assert context.observation.activation_state == state, context.observation.diagnostics
    errors = []
    actual = validator.derive_event_validity(context.rows, item, errors, context=context)
    assert (actual, errors) == (baseline, baseline_errors)
    assert (item / "agent-runs.jsonl").read_bytes() == raw
    assert context.historical_pass_custody
    # Once retained, replay uses the durable association even without the source.
    source.unlink()
    replay = subprocess.run(result.args, capture_output=True, text=True)
    assert replay.returncode == 0, (replay.stdout, replay.stderr)
    assert (item / "agent-runs.jsonl").read_bytes() == raw


@pytest.mark.parametrize("state", ["active", "revoked"])
@pytest.mark.parametrize("invalid", ["source-digest", "ledger-digest", "resource-cap"])
def test_historical_pass_missing_original_rejects_invalid_admission(tmp_path, state, invalid):
    _, root, item, source, raw, target_raw, target, _ = historical_pass_h1_fixture(tmp_path, state)
    (item / "target.md").unlink()
    command = [
        sys.executable, str(ROOT / "scripts" / "mutate-work-item.py"),
        "retain-pass-artifact", "--root", str(root), "--slug", item.name,
        "--run-id", target["runId"], "--raw-line-ordinal", "4",
        "--expected-raw-line-sha256", hashlib.sha256(target_raw).hexdigest(),
        "--expected-ledger-sha256", "0" * 64 if invalid == "ledger-digest" else hashlib.sha256(raw).hexdigest(),
        "--source-artifact", "original-copy.md", "--expected-original-sha256",
        "0" * 64 if invalid == "source-digest" else hashlib.sha256(source.read_bytes()).hexdigest(),
        "--apply",
    ]
    if invalid == "resource-cap":
        command += ["--ledger-max-events", "1", "--ledger-max-bytes", "1"]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode != 0
    expected = {"source-digest": "WI-LEDGER-CUSTODY-SOURCE-DRIFT",
                "ledger-digest": "WI-LEDGER-CUSTODY-STALE-TARGET",
                "resource-cap": "WI-LEDGER-RESOURCE-INCOMPLETE"}[invalid]
    assert expected in result.stdout + result.stderr
    assert (item / "agent-runs.jsonl").read_bytes() == raw
    assert not (item / "review-artifact-custody" / "historical-pass").exists()


def test_custody_refuses_dirty_w_drift_at_unchanged_head(tmp_path: Path) -> None:
    item, source, key, target_sha, worktree_id = custody_fixture(tmp_path)
    approved_sha = hashlib.sha256((source / key).read_bytes()).hexdigest()
    before = (item / "agent-runs.jsonl").read_bytes()
    (source / key).write_bytes(b"different dirty W bytes\n")
    result = custody_append(item, source, key, target_sha, worktree_id, approved_sha)
    assert result.returncode != 0
    assert "WI-LEDGER-CUSTODY-SOURCE-DRIFT" in result.stderr
    assert (item / "agent-runs.jsonl").read_bytes() == before
    assert not (item / "review-artifact-custody").exists()


def test_custody_rejects_stale_target_and_wrong_source_identity(tmp_path: Path) -> None:
    item, source, key, target_sha, worktree_id = custody_fixture(tmp_path)
    approved_sha = hashlib.sha256((source / key).read_bytes()).hexdigest()
    before = (item / "agent-runs.jsonl").read_bytes()
    stale = custody_append(item, source, key, "0" * 64, worktree_id, approved_sha)
    assert stale.returncode != 0 and "WI-LEDGER-CUSTODY-STALE-TARGET" in stale.stderr
    wrong_source = custody_append(item, source, key, target_sha, "other-worktree", approved_sha)
    assert wrong_source.returncode != 0 and "WI-LEDGER-CUSTODY-SOURCE-DRIFT" in wrong_source.stderr
    assert (item / "agent-runs.jsonl").read_bytes() == before
    assert not (item / "review-artifact-custody").exists()


def test_custody_rejects_escaping_source_link_even_with_approved_bytes(tmp_path: Path) -> None:
    item, source, key, target_sha, worktree_id = custody_fixture(tmp_path)
    approved = (source / key).read_bytes()
    approved_sha = hashlib.sha256(approved).hexdigest()
    external = tmp_path / "external-review.md"
    external.write_bytes(approved)
    (source / key).unlink()
    try:
        (source / key).symlink_to(external)
    except OSError:
        pytest.skip("host does not permit synthetic file symlink creation")
    before = (item / "agent-runs.jsonl").read_bytes()
    result = custody_append(item, source, key, target_sha, worktree_id, approved_sha)
    assert result.returncode != 0 and "WI-LEDGER-CUSTODY-SOURCE-DRIFT" in result.stderr
    assert (item / "agent-runs.jsonl").read_bytes() == before
    assert not (item / "review-artifact-custody").exists()


def test_custody_accepts_in_worktree_link_with_approved_bytes(tmp_path: Path) -> None:
    item, source, key, target_sha, worktree_id = custody_fixture(tmp_path)
    approved = (source / key).read_bytes()
    approved_sha = hashlib.sha256(approved).hexdigest()
    linked_target = source / "review-bytes.md"
    linked_target.write_bytes(approved)
    (source / key).unlink()
    try:
        (source / key).symlink_to(linked_target)
    except OSError:
        pytest.skip("host does not permit synthetic file symlink creation")
    result = custody_append(item, source, key, target_sha, worktree_id, approved_sha)
    assert result.returncode == 0, result.stderr
    assert run_validator(item).returncode == 0


def test_custody_failed_candidate_cleans_only_new_snapshot(tmp_path: Path) -> None:
    item, source, key, target_sha, worktree_id = custody_fixture(tmp_path)
    approved_sha = hashlib.sha256((source / key).read_bytes()).hexdigest()
    # A profession mismatch reaches candidate validation after snapshot creation.
    event = json.loads((item / "agent-runs.jsonl").read_text().splitlines()[0])
    event["role"] = "analyst"
    raw = (json.dumps(event) + "\n").encode()
    (item / "agent-runs.jsonl").write_bytes(raw)
    target_sha = hashlib.sha256(raw.rstrip(b"\n")).hexdigest()
    before = (item / "agent-runs.jsonl").read_bytes()
    result = custody_append(item, source, key, target_sha, worktree_id, approved_sha, effort="low")
    assert result.returncode != 0 and "C3" in result.stderr and "authority" in result.stderr
    assert (item / "agent-runs.jsonl").read_bytes() == before
    assert not (item / "review-artifact-custody" / approved_sha).exists()


def test_custody_snapshot_tamper_and_replay_fail_closed(tmp_path: Path) -> None:
    item, source, key, target_sha, worktree_id = custody_fixture(tmp_path)
    approved_sha = hashlib.sha256((source / key).read_bytes()).hexdigest()
    first = custody_append(item, source, key, target_sha, worktree_id, approved_sha)
    assert first.returncode == 0, first.stderr
    ledger_after = (item / "agent-runs.jsonl").read_bytes()
    repeated = custody_append(item, source, key, target_sha, worktree_id, approved_sha)
    assert repeated.returncode != 0 and "WI-LEDGER-CUSTODY-STALE-TARGET" in repeated.stderr
    assert (item / "agent-runs.jsonl").read_bytes() == ledger_after
    (item / "review-artifact-custody" / approved_sha).write_bytes(b"tampered\n")
    validated = run_validator(item)
    assert validated.returncode != 0
    assert "WI-LEDGER-CUSTODY-SNAPSHOT-MISMATCH" in validated.stdout


def load_ledger_module():
    spec = importlib.util.spec_from_file_location("agent_run_ledger", LEDGER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def valid_status() -> str:
    return "\n".join(
        [
            "# Status",
            "",
            "## Current state",
            "**Primary task status**: open",
            "Track agent execution automation.",
            "",
            "## Active agents",
            "- none",
            "",
            "## Completed agents",
            "- none",
            "",
            "## Next action",
            "Continue from ledger helper validation.",
            "",
        ]
    )


def minimal_quick_fix_status() -> str:
    return """---
template: quick-fix
status: active
started: 2026-07-30 10:00
updated: 2026-07-30 10:00
---

- **Task**: Correct quick-fix recovery.
- **Current step**: Initialize the execution ledger.
- **Last result**: Quick-fix admitted.
- **Next action**: Run the implementation lane.
"""


def minimal_staged_status() -> str:
    return """---
template: staged
status: active
started: 2026-07-31T10:00:00Z
updated: 2026-07-31T10:05:00Z
---

Task: Keep the staged ledger contract aligned.
Current step: Record the implementation run.
Last result: Staged work item admitted.
Next action: Append the implementation verdict.
Scope boundary: Work-item lifecycle scripts and focused tests.
Owner: toolchain-engineer
Integration owner: lead
Evidence gate: Focused and full lifecycle suites.
"""


def prepare_valid_work_item(tmp_path: Path) -> Path:
    item = tmp_path / "work-items" / "active" / "ledger-helper"
    (item / "reviews").mkdir(parents=True)
    (item / "status.md").write_text(valid_status(), encoding="utf-8")
    (item / "reviews" / "qa.md").write_text("PASS\n", encoding="utf-8")
    return item


def append_unclassified_revise(item: Path) -> subprocess.CompletedProcess:
    return run_ledger(
        item,
        "append",
        "--run-id",
        "run-security-revise-001",
        "--role",
        "security-reviewer",
        "--execution-role",
        "internal",
        "--status",
        "revise",
        "--gate",
        "REVISE",
        "--scope",
        "scripts/validate-work-item-state.py",
        "--artifact",
        "reviews/qa.md",
        "--event-kind",
        "standalone",
        "--started-at",
        "2026-07-18T10:00:00Z",
        "--updated-at",
        "2026-07-18T10:05:00Z",
    )


def test_observe_source_duplicate_refuses_before_staging(tmp_path, monkeypatch, capsys):
    item = prepare_valid_work_item(tmp_path)
    ledger = item / "agent-runs.jsonl"
    module = load_ledger_module()
    validator = module.load_validator()
    monkeypatch.setattr(module, "load_validator", lambda: validator)
    target = validator.load_lifecycle_owner().LifecycleWriteTarget
    create = target.create_qualified_candidate
    staged = []

    def record(self, path, data):
        assert (item / "agent-runs.jsonl.lock").exists()
        staged.append(len(data))
        return create(self, path, data)

    monkeypatch.setattr(target, "create_qualified_candidate", record)
    command = ["--work-item", str(item), "observe-source", "--source", "opaque",
               "--receipt-sha256", "a" * 64, "--scope", "one"]
    assert module.main(command) == 0
    first = ledger.read_bytes()
    assert staged == [len(first)]
    capsys.readouterr()
    assert module.main([*command, "--ledger-max-events", "1", "--ledger-max-bytes", "65536"]) == 1
    assert "WI-LEDGER-RESOURCE-INCOMPLETE" in capsys.readouterr().err
    case_variant = command.copy()
    case_variant[case_variant.index("--source") + 1] = "Opaque"
    for duplicate in (command, [*command[:-1], "different"], case_variant):
        assert module.main(duplicate) == 1
        output = capsys.readouterr()
        assert "duplicate runId" in output.err and "RECORDED" not in output.out
        assert ledger.read_bytes() == first
        assert staged == [len(first)]
    assert module.main([*command[:-3], "b" * 64, "--scope", "one"]) == 0
    assert staged == [len(first), ledger.stat().st_size]


def test_observe_source_keeps_unrelated_run_and_revise_open(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)
    status_before = (item / "status.md").read_bytes()
    assert append_unclassified_revise(item).returncode == 0
    pending = run_ledger(
        item, "append", "--run-id", "run-pending-001", "--role", "qa-engineer",
        "--execution-role", "internal", "--status", "running", "--gate", "none",
        "--scope", "provider evidence", "--event-kind", "launch",
    )
    assert pending.returncode == 0, pending.stderr
    earlier_source = run_ledger(
        item, "append", "--run-id", "run-legacy-source-001", "--role", "source-observation",
        "--execution-role", "none", "--status", "completed", "--gate", "none",
        "--scope", "provider evidence", "--event-kind", "standalone",
        "--notes", f"source-observation: source=legacy; receipt-sha256={'a' * 64}; origin=unverified",
        "--started-at", "2026-07-18T10:00:00Z", "--updated-at", "2026-07-18T10:00:00Z",
    )
    assert earlier_source.returncode == 0, earlier_source.stderr
    ledger = item / "agent-runs.jsonl"
    prefix = ledger.read_bytes()
    scope = ["provider evidence", "scripts/agent-run-ledger.py"]
    for label in ("copilot-cli", "previously-unknown-source"):
        digest = hashlib.sha256(label.encode("ascii")).hexdigest()
        args = (
            "observe-source", "--source", label, "--receipt-sha256", digest.upper(),
            "--scope", scope[0], "--scope", scope[1],
        )
        result = run_ledger(item, *args)
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "RESULT: RECORDED source-observation"
        recorded = ledger.read_bytes()
        event = json.loads(recorded.splitlines()[-1])
        assert {key: event[key] for key in ("schemaVersion", "eventKind", "role",
            "executionRole", "status", "gate", "scope", "workItem")} == {
            "schemaVersion": 2, "eventKind": "standalone", "role": "source-observation",
            "executionRole": "none", "status": "completed", "gate": "none",
            "scope": scope, "workItem": item.name,
        }
        assert event["notes"] == f"source-observation: source={label}; receipt-sha256={digest}; origin=unverified"
        assert set(event) == {"schemaVersion", "eventKind", "role", "executionRole",
            "status", "gate", "scope", "workItem", "runId", "notes", "startedAt", "updatedAt"}
        duplicate = run_ledger(item, *args)
        assert duplicate.returncode != 0
        assert "duplicate runId" in duplicate.stderr
        assert ledger.read_bytes() == recorded

    assert (item / "status.md").read_bytes() == status_before
    assert ledger.read_bytes().startswith(prefix)
    observed = subprocess.run(
        [sys.executable, str(VALIDATOR), "--work-item", str(item), "--obligations-json"],
        text=True, capture_output=True,
    )
    assert observed.returncode == 1, observed.stdout
    obligations = json.loads(observed.stdout)["obligations"]
    assert [row["runId"] for row in obligations["openLaunches"]] == ["run-pending-001"]
    assert [row["runId"] for row in obligations["openRevises"]] == ["run-security-revise-001"]
    rollup = run_ledger(item, "rollup", "--json")
    assert rollup.returncode == 0, rollup.stderr
    data = json.loads(rollup.stdout)
    assert data["totalRuns"] == 3 and data["perItem"] == {item.name: 3}
    # An older ordinary row can resemble a receipt note; only the exact observed identity is excluded.
    assert data["byRole"]["source-observation"] == 1
    assert data["byStatus"] == {"revise": 1, "running": 1, "completed": 1}
    assert data["byGate"] == {"REVISE": 1, "none": 2}


@pytest.mark.parametrize("label,digest,scope,extra", [
    ("invalid label", "a" * 64, "review", ()),
    ("x" * 65, "a" * 64, "review", ()),
    ("copilot-cli", "short-digest", "review", ()),
    ("copilot-cli", "a" * 64, "multi\nline", ()),
    ("copilot-cli", "a" * 64, "review", ("--scope", "review") * 64),
    ("copilot-cli", "a" * 64, "review", ("--gate", "PASS")),
], ids=["label-shape", "label-length", "digest-shape", "one-line-scope", "scope-count", "no-gate-argument"])
def test_observe_source_refuses_unusable_metadata_without_writing(tmp_path, label, digest, scope, extra):
    item = prepare_valid_work_item(tmp_path)
    assert append_unclassified_revise(item).returncode == 0
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes()
    result = run_ledger(item, "observe-source", "--source", label, "--receipt-sha256", digest,
                        "--scope", scope, *extra)
    assert result.returncode != 0
    assert "RESULT: RECORDED" not in result.stdout
    assert ledger.read_bytes() == before


def test_append_records_event_and_validator_passes(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)

    result = run_ledger(
        item,
        "append",
        "--run-id",
        "run-append-001",
        "--role",
        "qa-engineer",
        "--execution-role",
        "internal",
        "--status",
        "completed",
        "--gate",
        "PASS",
        "--scope",
        "scripts/agent-run-ledger.py",
        "--artifact",
        "reviews/qa.md",
        "--evidence",
        "command:pytest tests/test_agent_run_ledger.py -q",
        "--started-at",
        "2026-05-03T10:00:00Z",
        "--updated-at",
        "2026-05-03T10:05:00Z",
    )

    assert result.returncode == 0, result.stderr
    marker = load_ledger_module().APPEND_SUCCESS_MARKER
    assert marker == "RESULT: PASS append"
    assert result.stdout == f"{marker} ({item / 'agent-runs.jsonl'})\n"
    assert result.stderr == ""
    validator = run_validator(item)
    assert validator.returncode == 0, validator.stderr
    lines = (item / "agent-runs.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    event = json.loads(lines[0])
    assert event["runId"] == "run-append-001"
    assert event["evidence"][0]["kind"] == "command"


def test_append_lock_timeout_fails_loud_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    ledger = load_ledger_module()
    item = prepare_valid_work_item(tmp_path)
    lock = item / "agent-runs.jsonl.lock"
    lock.write_text("pid=fixture-append\n", encoding="utf-8")
    args = ledger.build_parser().parse_args(
        [
            "--work-item", str(item), "append", "--run-id", "lock-append-001",
            "--role", "qa-engineer", "--execution-role", "internal",
            "--status", "completed", "--gate", "none", "--scope", "lock diagnostic",
            "--event-kind", "standalone",
        ]
    )
    before = (item / "agent-runs.jsonl").read_bytes() if (item / "agent-runs.jsonl").exists() else b""
    monkeypatch.setattr(ledger.time, "sleep", lambda _seconds: None)

    assert ledger.command_append(args) == 1

    captured = capsys.readouterr()
    assert ledger.APPEND_SUCCESS_MARKER not in captured.out
    assert "FAIL: ledger locked" in captured.err
    after = (item / "agent-runs.jsonl").read_bytes() if (item / "agent-runs.jsonl").exists() else b""
    assert after == before
    assert lock.read_text(encoding="utf-8") == "pid=fixture-append\n"


def test_settle_lock_timeout_fails_loud_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    ledger = load_ledger_module()
    item = prepare_valid_work_item(tmp_path)
    launch = run_ledger(
        item, "append", "--run-id", "lock-launch-001", "--role", "qa-engineer",
        "--execution-role", "internal", "--status", "running", "--gate", "none",
        "--scope", "lock diagnostic", "--event-kind", "launch",
    )
    assert launch.returncode == 0, launch.stderr
    lock = item / "agent-runs.jsonl.lock"
    lock.write_text("pid=fixture-settle\n", encoding="utf-8")
    args = ledger.build_parser().parse_args(
        [
            "--work-item", str(item), "settle-launch", "--launch-run-id", "lock-launch-001",
            "--run-id", "lock-terminal-001", "--status", "completed", "--gate", "none",
            "--started-at", "2026-09-13T00:00:00Z", "--updated-at", "2026-09-13T00:01:00Z",
        ]
    )
    before = (item / "agent-runs.jsonl").read_bytes()
    monkeypatch.setattr(ledger.time, "sleep", lambda _seconds: None)

    assert ledger.command_settle_launch(args) == 1

    captured = capsys.readouterr()
    assert ledger.SETTLE_SUCCESS_MARKER not in captured.out
    assert ledger.SETTLE_ALREADY_MARKER not in captured.out
    assert "FAIL: ledger locked" in captured.err
    assert (item / "agent-runs.jsonl").read_bytes() == before
    assert lock.read_text(encoding="utf-8") == "pid=fixture-settle\n"


def test_kimi_unsupported_effort_is_durable_and_validator_accepted(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)
    common = (
        "--role", "qa-engineer",
        "--execution-role", "external-reviewer",
        "--assigned-role", "qa-engineer",
        "--provider", "kimi",
        "--model", "kimi-code/k3",
        "--effort", "unsupported",
        "--status", "completed",
        "--gate", "PASS",
        "--scope", "provider provenance fixture",
        "--artifact", "reviews/qa.md",
        "--evidence", "command:provider-provenance-fixture",
        "--started-at", "2026-08-27T10:00:00Z",
        "--updated-at", "2026-08-27T10:00:00Z",
    )
    launch = run_ledger(
        item,
        "append",
        "--run-id", "dispatch-kimi-unsupported",
        "--event-kind", "launch",
        *common,
        "--status", "running",
        "--gate", "none",
    )
    assert launch.returncode == 0, launch.stderr
    terminal = run_ledger(
        item,
        "append",
        "--run-id", "evidence-kimi-unsupported",
        "--event-kind", "terminal",
        "--launch-run-id", "dispatch-kimi-unsupported",
        "--terminal-class", "external-nonauthorizing",
        "--authorizing", "false",
        "--actual-execution-path", "direct-external-cli",
        "--artifact-identity", "sha256:" + "a" * 64,
        "--external-dispatch-id", "dispatch-kimi-unsupported",
        "--external-evidence-run-id", "evidence-kimi-unsupported",
        "--effort-mapping-loss", "no-native-effort-control",
        "--evidence", "command:provider-result-envelope-flushed",
        *common,
    )
    assert terminal.returncode == 0, terminal.stderr
    validator = run_validator(item)
    assert validator.returncode == 0, validator.stderr
    events = [
        json.loads(line)
        for line in (item / "agent-runs.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [event["effort"] for event in events] == ["unsupported", "unsupported"]


def test_kimi_configured_max_with_empty_flags_is_durable_and_validator_accepted(
    tmp_path: Path,
):
    item = prepare_valid_work_item(tmp_path)
    common = (
        "--role", "qa-engineer",
        "--execution-role", "external-reviewer",
        "--assigned-role", "qa-engineer",
        "--provider", "kimi",
        "--model", "kimi-code/k3",
        "--effort", "max",
        "--status", "completed",
        "--gate", "PASS",
        "--scope", "provider configured effort fixture",
        "--artifact", "reviews/qa.md",
        "--evidence", "command:provider-configured-effort-fixture",
        "--started-at", "2026-09-14T10:00:00Z",
        "--updated-at", "2026-09-14T10:00:00Z",
        "--launch-flags-json", "[]",
    )
    launch = run_ledger(
        item,
        "append",
        "--run-id", "dispatch-kimi-configured-max",
        "--event-kind", "launch",
        *common,
        "--status", "running",
        "--gate", "none",
    )
    assert launch.returncode == 0, launch.stderr
    terminal = run_ledger(
        item,
        "append",
        "--run-id", "evidence-kimi-configured-max",
        "--event-kind", "terminal",
        "--launch-run-id", "dispatch-kimi-configured-max",
        "--terminal-class", "external-nonauthorizing",
        "--authorizing", "false",
        "--actual-execution-path", "direct-external-cli",
        "--artifact-identity", "sha256:" + "b" * 64,
        "--external-dispatch-id", "dispatch-kimi-configured-max",
        "--external-evidence-run-id", "evidence-kimi-configured-max",
        "--effort-mapping-loss", "none",
        "--evidence", "command:provider-result-envelope-flushed",
        *common,
    )
    assert terminal.returncode == 0, terminal.stderr
    validator = run_validator(item)
    assert validator.returncode == 0, validator.stderr


def test_staged_init_and_append_preserve_status_bytes(tmp_path: Path):
    item = tmp_path / "work-items" / "active" / "staged-ledger"
    (item / "reviews").mkdir(parents=True)
    status_path = item / "status.md"
    original = minimal_staged_status().encode("utf-8")
    status_path.write_bytes(original)
    (item / "reviews" / "qa.md").write_text("PASS\n", encoding="utf-8")

    initialized = run_ledger(item, "init")

    assert initialized.returncode == 0, initialized.stderr
    assert status_path.read_bytes() == original
    appended = run_ledger(
        item,
        "append",
        "--run-id",
        "run-staged-append-001",
        "--role",
        "qa-engineer",
        "--execution-role",
        "internal",
        "--status",
        "completed",
        "--gate",
        "PASS",
        "--scope",
        "scripts/agent-run-ledger.py",
        "--artifact",
        "reviews/qa.md",
        "--evidence",
        "command:pytest tests/test_agent_run_ledger.py -q",
        "--started-at",
        "2026-07-31T10:00:00Z",
        "--updated-at",
        "2026-07-31T10:05:00Z",
    )

    assert appended.returncode == 0, appended.stderr
    assert status_path.read_bytes() == original
    validator = run_validator(item)
    assert validator.returncode == 0, validator.stderr


def test_append_rolls_back_invalid_pass_without_evidence(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)

    result = run_ledger(
        item,
        "append",
        "--run-id",
        "run-invalid-001",
        "--role",
        "qa-engineer",
        "--execution-role",
        "internal",
        "--status",
        "completed",
        "--gate",
        "PASS",
        "--scope",
        "scripts/agent-run-ledger.py",
        "--artifact",
        "reviews/qa.md",
        "--started-at",
        "2026-05-03T10:00:00Z",
        "--updated-at",
        "2026-05-03T10:05:00Z",
    )

    assert result.returncode == 1
    assert "PASS gate requires evidence" in result.stderr
    assert not (item / "agent-runs.jsonl").exists()


def test_append_writes_valid_terminal_scratch_evidence(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)
    launch = run_ledger(
        item,
        "append",
        "--run-id", "scratch-launch-001",
        "--role", "platform-engineer",
        "--execution-role", "internal",
        "--status", "running",
        "--gate", "none",
        "--scope", "scratch lifecycle",
        "--event-kind", "launch",
        "--started-at", "2026-08-09T00:00:00Z",
        "--updated-at", "2026-08-09T00:00:00Z",
    )
    assert launch.returncode == 0, launch.stderr
    entry = {
        "entryId": "capture",
        "path": ".scratch/work-items/ledger-helper/scratch-terminal-001/capture",
        "disposition": "retain",
        "reason": "Explicitly retained test evidence.",
        "canonicalPointer": "reviews/qa.md",
    }
    terminal = run_ledger(
        item,
        "append",
        "--run-id", "scratch-terminal-001",
        "--role", "platform-engineer",
        "--execution-role", "internal",
        "--status", "completed",
        "--gate", "PASS",
        "--scope", "scratch lifecycle",
        "--artifact", "reviews/qa.md",
        "--evidence", "command:focused scratch test",
        "--event-kind", "terminal",
        "--launch-run-id", "scratch-launch-001",
        "--scratch-evidence-json", json.dumps(entry),
        "--started-at", "2026-08-09T00:01:00Z",
        "--updated-at", "2026-08-09T00:01:00Z",
    )
    assert terminal.returncode == 0, terminal.stderr
    events = [json.loads(line) for line in (item / "agent-runs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert events[-1]["schemaVersion"] == 2
    assert events[-1]["scratchEvidence"] == [entry]


def test_append_rejects_duplicate_keys_in_scratch_evidence_json(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)
    result = run_ledger(
        item,
        "append",
        "--run-id", "scratch-terminal-duplicate",
        "--role", "platform-engineer",
        "--execution-role", "internal",
        "--status", "completed",
        "--gate", "PASS",
        "--scope", "scratch lifecycle",
        "--artifact", "reviews/qa.md",
        "--evidence", "command:focused scratch test",
        "--event-kind", "terminal",
        "--launch-run-id", "scratch-launch-001",
        "--scratch-evidence-json",
        '{"entryId":"capture","entryId":"shadow","path":"x","disposition":"retain","reason":"r","canonicalPointer":"reviews/qa.md"}',
        "--started-at", "2026-08-09T00:01:00Z",
        "--updated-at", "2026-08-09T00:01:00Z",
    )

    assert result.returncode == 1
    assert "duplicate JSON key" in result.stderr
    assert not (item / "agent-runs.jsonl").exists()


def test_append_rejects_nested_duplicate_keys_in_scratch_evidence_json(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)
    result = run_ledger(
        item,
        "append",
        "--run-id", "scratch-terminal-nested-duplicate",
        "--role", "platform-engineer",
        "--execution-role", "internal",
        "--status", "completed",
        "--gate", "PASS",
        "--scope", "scratch lifecycle",
        "--artifact", "reviews/qa.md",
        "--evidence", "command:focused scratch test",
        "--event-kind", "terminal",
        "--launch-run-id", "scratch-launch-001",
        "--scratch-evidence-json",
        '{"entryId":"capture","path":"x","disposition":"delete","reason":"r","canonicalPointer":"reviews/qa.md","proof":{"kind":"git-object-set","kind":"accepted-artifact"}}',
        "--started-at", "2026-08-09T00:01:00Z",
        "--updated-at", "2026-08-09T00:01:00Z",
    )

    assert result.returncode == 1
    assert "duplicate JSON key: kind" in result.stderr
    assert not (item / "agent-runs.jsonl").exists()


def test_scratch_evidence_raw_utf8_bytes_are_bounded_before_json_parse():
    ledger = load_ledger_module()
    validator = ledger.load_validator()
    maximum = validator.MAX_SCRATCH_EVIDENCE_JSON_BYTES
    raw = '{"entryId":"' + ("é" * ((maximum // 2) + 1))

    assert len(raw) < maximum
    assert len(raw.encode("utf-8")) > maximum
    with pytest.raises(ValueError, match=r"maximum raw UTF-8 length"):
        ledger.parse_scratch_evidence_json(raw, validator)


def test_append_accepts_security_reviewer_waiver_and_discharges_revise(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)
    revise = append_unclassified_revise(item)
    assert revise.returncode == 0, revise.stderr

    waiver = run_ledger(
        item,
        "append",
        "--run-id",
        "run-security-waiver-001",
        "--role",
        "security-reviewer",
        "--execution-role",
        "internal",
        "--status",
        "completed",
        "--gate",
        "WAIVED:security-reviewer",
        "--scope",
        "scripts/validate-work-item-state.py",
        "--artifact",
        "reviews/qa.md",
        "--closes",
        "run-security-revise-001",
        "--evidence",
        "manual-check:security-reviewer waives run-security-revise-001",
        "--started-at",
        "2026-07-18T10:10:00Z",
        "--updated-at",
        "2026-07-18T10:15:00Z",
    )

    assert waiver.returncode == 0, waiver.stderr
    validator = run_validator(item)
    assert validator.returncode == 0, validator.stdout + validator.stderr
    events = [
        json.loads(line)
        for line in (item / "agent-runs.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [event["gate"] for event in events] == ["REVISE", "WAIVED:security-reviewer"]


def test_malformed_security_reviewer_waiver_rolls_back_atomically(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)
    revise = append_unclassified_revise(item)
    assert revise.returncode == 0, revise.stderr
    ledger = item / "agent-runs.jsonl"
    original = ledger.read_bytes()
    base = (
        "append",
        "--role",
        "security-reviewer",
        "--execution-role",
        "internal",
        "--gate",
        "WAIVED:security-reviewer",
        "--scope",
        "scripts/validate-work-item-state.py",
        "--started-at",
        "2026-07-18T10:10:00Z",
        "--updated-at",
        "2026-07-18T10:15:00Z",
    )
    cases = (
        (
            "run-security-no-closes",
            ("--status", "completed", "--evidence", "manual-check:security-reviewer waiver"),
            "requires closesRunIds",
        ),
        (
            "run-security-no-manual",
            ("--status", "completed", "--closes", "run-security-revise-001"),
            "requires a manual-check evidence entry",
        ),
        (
            "run-security-wrong-status",
            (
                "--status",
                "cancelled",
                "--closes",
                "run-security-revise-001",
                "--evidence",
                "manual-check:security-reviewer waives run-security-revise-001",
            ),
            "requires completed status",
        ),
    )

    for run_id, extra, expected in cases:
        result = run_ledger(item, *base, "--run-id", run_id, *extra)

        assert result.returncode == 1, (run_id, result.stdout, result.stderr)
        assert expected in result.stderr, (run_id, result.stderr)
        assert ledger.read_bytes() == original, run_id
        assert not ledger.with_suffix(".jsonl.tmp").exists(), run_id
        assert not (item / "agent-runs.jsonl.lock").exists(), run_id


def run_rollup_root(root: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(LEDGER), "rollup", "--root", str(root), *extra],
        text=True, capture_output=True,
    )


def append_valid(item: Path, run_id: str) -> subprocess.CompletedProcess:
    return run_ledger(
        item, "append",
        "--run-id", run_id,
        "--role", "qa-engineer", "--execution-role", "internal",
        "--status", "completed", "--gate", "PASS",
        "--scope", "scripts/agent-run-ledger.py", "--artifact", "reviews/qa.md",
        "--evidence", "command:pytest",
        "--started-at", "2026-05-03T10:00:00Z", "--updated-at", "2026-05-03T10:05:00Z",
    )


def test_init_and_append_reject_non_active_lifecycle_paths_without_mutation(tmp_path: Path):
    archived = tmp_path / "work-items" / "archive" / "2026-08" / "archived-ledger"
    nested = tmp_path / "work-items" / "active" / "active-ledger" / "nested"
    for item in (archived, nested):
        (item / "reviews").mkdir(parents=True)
        status_path = item / "status.md"
        original_status = valid_status().encode("utf-8")
        status_path.write_bytes(original_status)
        (item / "reviews" / "qa.md").write_text("PASS\n", encoding="utf-8")

        initialized = run_ledger(item, "init")
        assert initialized.returncode == 1, (item, initialized.stdout, initialized.stderr)
        assert "current work-items/active/<item> directory" in initialized.stderr
        assert status_path.read_bytes() == original_status
        assert not (item / "agent-runs.jsonl").exists()

        appended = append_valid(item, f"reject-{item.name}")
        assert appended.returncode == 1, (item, appended.stdout, appended.stderr)
        assert "current work-items/active/<item> directory" in appended.stderr
        assert status_path.read_bytes() == original_status
        assert not (item / "agent-runs.jsonl").exists()


def make_second_item(tmp_path: Path, name: str) -> Path:
    item = tmp_path / "work-items" / "active" / name
    (item / "reviews").mkdir(parents=True)
    (item / "status.md").write_text(valid_status(), encoding="utf-8")
    (item / "reviews" / "qa.md").write_text("PASS\n", encoding="utf-8")
    return item


# --- B3: ledger rollup -------------------------------------------------------

def test_rollup_single_item_counts_events(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)
    assert append_valid(item, "rollup-001").returncode == 0
    assert append_valid(item, "rollup-002").returncode == 0
    result = run_ledger(item, "rollup")
    assert result.returncode == 0, result.stderr
    assert "total runs: 2" in result.stdout
    assert "PASS=2" in result.stdout
    assert "evidence coverage: 2/2" in result.stdout


def test_rollup_all_active_aggregates(tmp_path: Path):
    i1 = prepare_valid_work_item(tmp_path)
    assert append_valid(i1, "rollup-i1-01").returncode == 0
    i2 = make_second_item(tmp_path, "item-two")
    assert append_valid(i2, "rollup-i2-01").returncode == 0
    result = run_rollup_root(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "2 active items" in result.stdout
    assert "total runs: 2" in result.stdout
    assert "per-item runs:" in result.stdout


def test_rollup_json_shape(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)
    assert append_valid(item, "rollup-001").returncode == 0
    result = run_rollup_root(tmp_path, "--json")
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["totalRuns"] == 1
    assert data["byGate"]["PASS"] == 1
    assert data["evidenceCoverage"] == {"withEvidence": 1, "total": 1}


def test_rollup_distinguishes_missing_from_inaccessible(tmp_path, monkeypatch, capsys):
    item = prepare_valid_work_item(tmp_path)
    ledger = item / "agent-runs.jsonl"
    ledger.unlink(missing_ok=True)
    module = load_ledger_module()
    command = ["--work-item", str(item), "rollup", "--json"]
    assert module.main(command) == 0
    assert json.loads(capsys.readouterr().out)["totalRuns"] == 0

    lstat = module.os.lstat

    def deny_ledger(path, *args, **kwargs):
        if str(path) == str(ledger):
            raise PermissionError("denied")
        return lstat(path, *args, **kwargs)

    monkeypatch.setattr(module.os, "lstat", deny_ledger)
    assert module.main(command) == 1
    captured = capsys.readouterr()
    assert not captured.out and "WI-LEDGER-RESOURCE-DRIFT" in captured.err


def test_rollup_refuses_replacement_between_count_and_validation(tmp_path, monkeypatch, capsys):
    item = prepare_valid_work_item(tmp_path)
    assert append_valid(item, "rollup-001").returncode == 0
    ledger = item / "agent-runs.jsonl"
    module = load_ledger_module()
    validator = module.load_validator()
    monkeypatch.setattr(module, "load_validator", lambda: validator)
    validate = validator.validate_work_item

    def replace_before_validation(*args, **kwargs):
        row = ledger.read_bytes()
        replacement = tmp_path / "new-ledger"
        replacement.write_bytes(row + row.replace(b"rollup-001", b"rollup-002"))
        replacement.replace(ledger)
        return validate(*args, **kwargs)

    command = ["--work-item", str(item), "rollup", "--json"]
    monkeypatch.setattr(validator, "validate_work_item", replace_before_validation)
    assert module.main(command) == 1
    captured = capsys.readouterr()
    assert not captured.out and "WI-LEDGER-RESOURCE-DRIFT" in captured.err

    monkeypatch.setattr(validator, "validate_work_item", validate)
    assert module.main(command) == 0
    assert json.loads(capsys.readouterr().out)["totalRuns"] == 2


def test_rollup_empty_ledger(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)
    (item / "agent-runs.jsonl").write_text("", encoding="utf-8")
    result = run_ledger(item, "rollup")
    assert result.returncode == 0, result.stderr
    assert "total runs: 0" in result.stdout


def test_rollup_surfaces_malformed_ledger_lines(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)
    assert append_valid(item, "rollup-001").returncode == 0
    with (item / "agent-runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("{ this is not valid json\n")
    result = run_ledger(item, "rollup")
    assert result.returncode == 0, result.stderr
    assert "malformed lines: 1" in result.stdout
    assert "total runs: 1" in result.stdout  # the one valid event is still counted


def test_rollup_counts_duplicate_key_ledger_line_as_malformed(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)
    (item / "agent-runs.jsonl").write_text(
        '{"runId":"first","runId":"second"}\n',
        encoding="utf-8",
    )

    result = run_ledger(item, "rollup")

    assert result.returncode == 0, result.stderr
    assert "malformed lines: 1" in result.stdout
    assert "total runs: 0" in result.stdout


# --- RUN4: scope-bound read projection shared by CLI and desktop ----------------

def read_overview(root, item=None):
    args = [sys.executable, "-B", str(LEDGER)]
    if item is not None:
        args += ["--work-item", str(item)]
    return subprocess.run(args + ["overview", "--root", str(root)], text=True, capture_output=True)


def overview_event(item):
    return {
        "schemaVersion": 1, "runId": "fixture-old-run", "workItem": item.name,
        "role": "qa-engineer", "executionRole": "internal", "status": "completed",
        "gate": "PASS", "scope": ["fixture"], "artifact": "reviews/qa.md",
        "evidence": [{"kind": "command", "ref": "fixture-private-command"}],
        "startedAt": "2026-05-03T10:00:00Z", "updatedAt": "2026-05-03T10:05:00Z",
    }


def overview_snapshot(root):
    return {path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None
            for path in root.rglob("*")}


def test_overview_distinguishes_absent_and_empty_sources(tmp_path):
    result = read_overview(tmp_path)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["state"] == "missing" and data["itemCount"] is None and data["totalRuns"] is None
    active = tmp_path / "work-items" / "active"
    active.mkdir(parents=True)
    data = json.loads(read_overview(tmp_path).stdout)
    assert data["state"] == "empty" and data["itemCount"] == 0 and data["totalRuns"] == 0
    item = prepare_valid_work_item(tmp_path)
    data = json.loads(read_overview(tmp_path, item).stdout)
    assert data["state"] == "missing" and data["items"][0]["totalRuns"] is None
    (item / "agent-runs.jsonl").write_bytes(b"")
    before = overview_snapshot(tmp_path)
    data = json.loads(read_overview(tmp_path, item).stdout)
    assert data["state"] == "empty" and data["itemCount"] == 1 and data["totalRuns"] == 0
    assert overview_snapshot(tmp_path) == before


@pytest.mark.parametrize("command", ("overview", "rollup"))
def test_read_only_json_reports_unicode_item_through_legacy_pipe(tmp_path, monkeypatch, command):
    item = tmp_path / "work-items" / "active" / "task-\u7ba1\u7406"
    item.mkdir(parents=True)
    (item / "agent-runs.jsonl").write_bytes(b"")
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252:strict")
    args = [sys.executable, "-B", str(LEDGER), "--work-item", str(item),
            command, "--root", str(tmp_path)]
    if command == "rollup":
        args.append("--json")
    result = subprocess.run(args, capture_output=True)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    if command == "overview":
        assert data["scope"]["workItem"] == data["items"][0]["workItem"] == item.name
        assert data["state"] == "empty"
    else:
        assert data["perItem"] == {item.name: 0}


def test_overview_incomplete_source_never_reports_zero_as_complete(tmp_path):
    item = prepare_valid_work_item(tmp_path)
    ledger = item / "agent-runs.jsonl"
    ledger.write_text(json.dumps(overview_event(item)) + "\n{truncated", encoding="utf-8")
    before = overview_snapshot(tmp_path)
    data = json.loads(read_overview(tmp_path).stdout)
    assert data["state"] == "incomplete" and data["totalRuns"] is None
    row = data["items"][0]
    assert row["state"] == "incomplete" and row["totalRuns"] is None and row["evidenceLinks"] == []
    assert overview_snapshot(tmp_path) == before


def test_overview_historical_event_is_fresh_observation_and_links_stay_scoped(tmp_path):
    from datetime import UTC, datetime

    root = tmp_path / "a"
    item = prepare_valid_work_item(root)
    (item / "agent-runs.jsonl").write_text(json.dumps(overview_event(item)) + "\n", encoding="utf-8")
    other = prepare_valid_work_item(tmp_path / "b")
    (other / "agent-runs.jsonl").write_text(json.dumps(overview_event(other)) + "\n", encoding="utf-8")
    before = overview_snapshot(tmp_path)
    result = read_overview(root)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["schemaVersion"] == 1 and data["scope"]["root"] == str(root.resolve())
    assert data["scope"]["host"] and data["source"] == "agent-runs.jsonl"
    assert data["state"] == "complete" and data["itemCount"] == 1 and data["totalRuns"] == 1
    row = data["items"][0]
    assert row["state"] == "complete" and row["totalRuns"] == row["withEvidence"] == 1
    fixture = json.loads((ROOT / "tests/fixtures/agent-run-ledger/overview-v1.json").read_text(encoding="utf-8"))
    fixture["scope"].update(host=data["scope"]["host"], root=str(root.resolve()))
    fixture["observedAt"] = data["observedAt"]
    fixture["items"][0]["observedAt"] = row["observedAt"]
    assert data == fixture
    assert "fixture-private-command" not in result.stdout
    assert abs((datetime.now(UTC) - datetime.fromisoformat(data["observedAt"])).total_seconds()) < 60
    assert data["observedAt"] != overview_event(item)["updatedAt"]
    scoped = read_overview(root, other)
    assert scoped.returncode != 0
    assert overview_snapshot(tmp_path) == before


def test_overview_preserves_complete_item_when_another_journal_is_missing(tmp_path):
    good = prepare_valid_work_item(tmp_path)
    missing = make_second_item(tmp_path, "missing-journal")
    (good / "agent-runs.jsonl").write_text(json.dumps(overview_event(good)) + "\n", encoding="utf-8")
    before = overview_snapshot(tmp_path)
    data = json.loads(read_overview(tmp_path).stdout)
    assert data["state"] == "incomplete" and data["itemCount"] == 2 and data["totalRuns"] is None
    rows = {row["workItem"]: row for row in data["items"]}
    assert rows[good.name]["state"] == "complete" and rows[good.name]["totalRuns"] == 1
    assert rows[missing.name]["state"] == "missing" and rows[missing.name]["totalRuns"] is None
    assert overview_snapshot(tmp_path) == before


def test_overview_preserves_utf8_rows_when_an_item_name_cannot_be_encoded(tmp_path):
    good = prepare_valid_work_item(tmp_path)
    (good / "agent-runs.jsonl").write_text(json.dumps(overview_event(good)) + "\n", encoding="utf-8")
    active = good.parent
    unicode_item = active / "task-\u7ba1\u7406-\U0001f680"
    unicode_item.mkdir()
    (unicode_item / "agent-runs.jsonl").write_bytes(b"")
    try:
        (active / "unpaired-\udc80").mkdir()
    except (OSError, UnicodeEncodeError):
        pytest.skip("filesystem does not support the unpaired name fixture")

    selected = read_overview(tmp_path, active / "unpaired-\udc80")
    assert selected.returncode == 1 and not selected.stdout
    assert "overview scope cannot be represented in UTF-8" in selected.stderr

    result = read_overview(tmp_path)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert (data["state"], data["cause"]) == ("incomplete", "source-read-failed")
    assert data["itemCount"] is data["totalRuns"] is data["withEvidence"] is None
    rows = {row["workItem"]: row for row in data["items"]}
    assert set(rows) == {good.name, unicode_item.name}
    assert rows[good.name]["state"] == "complete" and rows[good.name]["totalRuns"] == 1
    assert rows[good.name]["evidenceLinks"] == [f"work-items/active/{good.name}/reviews/qa.md"]
    assert rows[unicode_item.name]["state"] == "empty" and rows[unicode_item.name]["totalRuns"] == 0
    assert rows[unicode_item.name]["source"] == f"work-items/active/{unicode_item.name}/agent-runs.jsonl"


@pytest.mark.parametrize("failure, expected_state, expected_cause", (
    ("unavailable-child", "incomplete", "source-read-failed"),
    ("vanished-child", "stale", "active-directory-changed"),
    ("vanished-child-parent-unavailable", "stale", "active-directory-changed"),
    ("interrupted-listing", "incomplete", "source-read-failed"),
))
def test_overview_preserves_qualified_rows_when_active_enumeration_is_incomplete(
        tmp_path, monkeypatch, capsys, failure, expected_state, expected_cause):
    good = prepare_valid_work_item(tmp_path)
    unavailable = make_second_item(tmp_path, "unavailable-sibling")
    (good / "agent-runs.jsonl").write_text(json.dumps(overview_event(good)) + "\n", encoding="utf-8")
    active = good.parent.resolve()
    good = good.resolve()
    unavailable = unavailable.resolve()
    ledger = load_ledger_module()
    before = overview_snapshot(tmp_path)
    real_lstat, real_iterdir = Path.lstat, Path.iterdir
    real_overview_item = ledger._overview_item
    parent_recheck_failures = []
    row_observed = False

    def observed_item(*args, **kwargs):
        nonlocal row_observed
        result = real_overview_item(*args, **kwargs)
        row_observed = True
        return result

    def failed_child(path, *args, **kwargs):
        if path == active and row_observed and failure == "vanished-child-parent-unavailable":
            parent_recheck_failures.append(path)
            raise PermissionError("inert final active directory metadata unavailable")
        if path == unavailable:
            if failure in {"vanished-child", "vanished-child-parent-unavailable"}:
                raise FileNotFoundError("inert sibling vanished during enumeration")
            raise PermissionError("inert sibling metadata unavailable")
        return real_lstat(path, *args, **kwargs)

    def interrupted_listing(path):
        if path == active:
            yield good
            raise PermissionError("inert listing interrupted after one observed child")
        yield from real_iterdir(path)

    with monkeypatch.context() as patch:
        if failure == "interrupted-listing":
            patch.setattr(Path, "iterdir", interrupted_listing)
        else:
            patch.setattr(Path, "lstat", failed_child)
        if failure == "vanished-child-parent-unavailable":
            patch.setattr(ledger, "_overview_item", observed_item)
        assert ledger.main(["overview", "--root", str(tmp_path)]) == 0
        data = json.loads(capsys.readouterr().out)
    if failure == "vanished-child-parent-unavailable":
        assert parent_recheck_failures == [active]
    assert data["state"] == expected_state and data["cause"] == expected_cause
    assert data["itemCount"] is None
    assert data["totalRuns"] is None and data["withEvidence"] is None
    rows = {row["workItem"]: row for row in data["items"]}
    assert set(rows) == {good.name}
    assert rows[good.name]["state"] == "complete" and rows[good.name]["totalRuns"] == 1
    assert rows[good.name]["withEvidence"] == 1
    assert overview_snapshot(tmp_path) == before


@pytest.mark.parametrize("change", ("size", "same-size", "unavailable", "parent-unavailable"))
def test_overview_detected_source_change_is_stale_not_a_new_count(tmp_path, monkeypatch, capsys, change):
    item = prepare_valid_work_item(tmp_path)
    ledger_path = item / "agent-runs.jsonl"
    event = overview_event(item)
    ledger_path.write_text(json.dumps(event) + "\n", encoding="utf-8")
    ledger = load_ledger_module()
    validator = ledger.load_validator()
    owner = validator.load_lifecycle_owner()
    validate = validator.validate_work_item
    initial = ledger_path.stat()
    verify = owner._verify_captured_file
    parent_failures = []

    def verification_unavailable(*args, **kwargs):
        try:
            raise PermissionError("fixture read unavailable")
        except PermissionError as exc:
            raise owner.LifecycleError("WI-LEDGER-RESOURCE-DRIFT", "verification unavailable") from exc

    def parent_verification_unavailable(snapshot, *args, **kwargs):
        lstat = Path.lstat

        def deny_parent(path, *stat_args, **stat_kwargs):
            if path == snapshot.path.parent:
                raise PermissionError("fixture parent observation unavailable")
            return lstat(path, *stat_args, **stat_kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(Path, "lstat", deny_parent)
            try:
                return verify(snapshot, *args, **kwargs)
            except owner.LifecycleError as exc:
                parent_failures.append(dict(exc.detail.fields)["predicate"])
                raise

    def replace_during_validation(*args, **kwargs):
        result = validate(*args, **kwargs)
        if change == "unavailable":
            monkeypatch.setattr(owner, "_verify_captured_file", verification_unavailable)
        elif change == "parent-unavailable":
            monkeypatch.setattr(owner, "_verify_captured_file", parent_verification_unavailable)
        else:
            run_id = "fixture-new-run" if change == "same-size" else "fixture-new-run-and-size"
            ledger_path.write_text(json.dumps({**event, "runId": run_id}) + "\n", encoding="utf-8")
            if change == "same-size":
                ledger.os.utime(ledger_path, ns=(initial.st_atime_ns, initial.st_mtime_ns))
                assert ledger_path.stat().st_size == initial.st_size
        return result

    monkeypatch.setattr(ledger, "load_validator", lambda: validator)
    monkeypatch.setattr(validator, "validate_work_item", replace_during_validation)
    assert ledger.main(["overview", "--root", str(tmp_path)]) == 0
    data = json.loads(capsys.readouterr().out)
    if change == "parent-unavailable":
        assert parent_failures == ["parent-observation-unavailable"]
    expected = "incomplete" if change in ("unavailable", "parent-unavailable") else "stale"
    assert data["state"] == expected and data["totalRuns"] is None
    assert data["items"][0]["state"] == expected
    assert data["items"][0]["totalRuns"] is None and data["items"][0]["evidenceLinks"] == []


# --- F25: one main-conversation identity on the wire --------------------------

def test_append_rejects_legacy_execution_role_lead(tmp_path: Path):
    # NEW writes must use "main": the retired main|lead duality survives only as
    # the validator's READ-mapping for pre-existing ledgers, never on a new line.
    item = prepare_valid_work_item(tmp_path)
    result = run_ledger(
        item, "append",
        "--run-id", "legacy-write-001",
        "--role", "lead", "--execution-role", "lead",
        "--status", "completed", "--gate", "PASS",
        "--scope", "scripts/agent-run-ledger.py", "--artifact", "reviews/qa.md",
        "--evidence", "command:pytest",
        "--started-at", "2026-07-11T10:00:00Z", "--updated-at", "2026-07-11T10:05:00Z",
    )
    assert result.returncode == 1
    assert "retired legacy value" in result.stderr
    assert "'main'" in result.stderr
    assert not (item / "agent-runs.jsonl").exists()


def test_rollup_maps_legacy_lead_into_main_bucket(tmp_path: Path):
    # ONE owner rolls up into ONE audit bucket even when old ledger lines still
    # carry the legacy "lead" value (read-mapping lead -> main).
    item = prepare_valid_work_item(tmp_path)
    legacy = {
        "schemaVersion": 1, "runId": "legacy-lead-0001", "workItem": "ledger-helper",
        "role": "lead", "executionRole": "lead", "status": "completed", "gate": "none",
        "scope": ["status.md"], "startedAt": "2026-05-03T10:00:00Z", "updatedAt": "2026-05-03T10:05:00Z",
    }
    current = dict(legacy, runId="current-main-0001", executionRole="main")
    (item / "agent-runs.jsonl").write_text(
        json.dumps(legacy) + "\n" + json.dumps(current) + "\n", encoding="utf-8"
    )
    result = run_rollup_root(tmp_path, "--json")
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["byExecutionRole"] == {"main": 2}


def test_init_requires_work_item_guard():
    result = subprocess.run([sys.executable, str(LEDGER), "init"], text=True, capture_output=True)
    assert result.returncode == 1
    assert "init requires --work-item" in result.stderr


def test_init_adds_missing_status_sections_without_clobbering_existing_text(tmp_path: Path):
    item = tmp_path / "work-items" / "active" / "legacy-item"
    item.mkdir(parents=True)
    original = "# Legacy status\n\nKeep this operator note.\n"
    (item / "status.md").write_text(original, encoding="utf-8")

    result = run_ledger(
        item,
        "init",
        "--primary-task",
        "Migrate legacy work item.",
        "--stage",
        "Recovery",
    )

    assert result.returncode == 0, result.stderr
    text = (item / "status.md").read_text(encoding="utf-8")
    assert original.strip() in text
    for heading in (
        "## Current state",
        "## Active agents",
        "## Completed agents",
        "## Next action",
    ):
        assert heading in text
    assert (item / "agent-runs.jsonl").exists()


def test_init_rejects_each_malformed_quick_fix_field_without_modifying_status(tmp_path: Path):
    required_lines = (
        "template: quick-fix",
        "status: active",
        "started: 2026-07-30 10:00",
        "updated: 2026-07-30 10:00",
        "- **Task**: Correct quick-fix recovery.",
        "- **Current step**: Initialize the execution ledger.",
        "- **Last result**: Quick-fix admitted.",
        "- **Next action**: Run the implementation lane.",
    )
    for index, required_line in enumerate(required_lines):
        item = tmp_path / "work-items" / "active" / f"malformed-quick-fix-{index}"
        item.mkdir(parents=True)
        status = minimal_quick_fix_status().replace(required_line + "\n", "", 1)
        (item / "status.md").write_text(status, encoding="utf-8")

        result = run_ledger(item, "init")

        assert result.returncode == 1, (required_line, result.stdout, result.stderr)
        assert "quick-fix status.md" in result.stderr
        assert (item / "status.md").read_text(encoding="utf-8") == status
        assert not (item / "agent-runs.jsonl").exists()


def test_init_rejects_wrong_quick_fix_template_without_modifying_status(tmp_path: Path):
    item = tmp_path / "work-items" / "active" / "wrong-quick-fix-template"
    item.mkdir(parents=True)
    status = minimal_quick_fix_status().replace(
        "template: quick-fix",
        "template: full-delivery",
        1,
    )
    (item / "status.md").write_text(status, encoding="utf-8")

    result = run_ledger(item, "init")

    assert result.returncode == 1, (result.stdout, result.stderr)
    assert "lifecycle field template must be quick-fix" in result.stderr
    assert (item / "status.md").read_text(encoding="utf-8") == status
    assert not (item / "agent-runs.jsonl").exists()


def test_init_rejects_quick_fix_quartet_with_full_headings_and_bad_template_atomically(
    tmp_path: Path,
):
    cases = {
        "missing-template": minimal_quick_fix_status().replace(
            "template: quick-fix\n",
            "",
            1,
        ),
        "wrong-template": minimal_quick_fix_status().replace(
            "template: quick-fix",
            "template: full-delivery",
            1,
        ),
    }
    full_headings = "\n## Current state\n\n## Active agents\n\n## Completed agents\n\n## Next action\n"
    for name, status in cases.items():
        item = tmp_path / "work-items" / "active" / f"quick-fix-quartet-init-{name}"
        item.mkdir(parents=True)
        status += full_headings
        status_path = item / "status.md"
        status_path.write_text(status, encoding="utf-8")
        ledger = item / "agent-runs.jsonl"

        result = run_ledger(item, "init")

        assert result.returncode == 1, (name, result.stdout, result.stderr)
        assert "quick-fix status.md" in result.stderr, (name, result.stderr)
        assert status_path.read_text(encoding="utf-8") == status, name
        assert not ledger.exists(), name
        assert not ledger.with_suffix(".jsonl.tmp").exists(), name
        assert not (item / "agent-runs.jsonl.lock").exists(), name


def test_append_rejects_malformed_quick_fix_without_modifying_ledger(tmp_path: Path):
    item = tmp_path / "work-items" / "active" / "malformed-quick-fix-append"
    (item / "reviews").mkdir(parents=True)
    (item / "status.md").write_text(
        minimal_quick_fix_status() + "## Research\nUnexpected.\n",
        encoding="utf-8",
    )
    (item / "reviews" / "qa.md").write_text("PASS\n", encoding="utf-8")
    ledger = item / "agent-runs.jsonl"
    ledger.write_text("", encoding="utf-8")

    result = append_valid(item, "malformed-quick-fix-append-001")

    assert result.returncode == 1, (result.stdout, result.stderr)
    assert "quick-fix status.md unexpected nonblank content" in result.stderr
    assert ledger.read_text(encoding="utf-8") == ""
    assert not ledger.with_suffix(".jsonl.tmp").exists()
    assert not (item / "agent-runs.jsonl.lock").exists()


def test_append_rejects_quick_fix_quartet_with_full_headings_and_bad_template_atomically(
    tmp_path: Path,
):
    cases = {
        "missing-template": minimal_quick_fix_status().replace(
            "template: quick-fix\n",
            "",
            1,
        ),
        "wrong-template": minimal_quick_fix_status().replace(
            "template: quick-fix",
            "template: full-delivery",
            1,
        ),
    }
    full_headings = "\n## Current state\n\n## Active agents\n\n## Completed agents\n\n## Next action\n"
    for name, status in cases.items():
        item = tmp_path / "work-items" / "active" / f"quick-fix-quartet-append-{name}"
        (item / "reviews").mkdir(parents=True)
        status += full_headings
        status_path = item / "status.md"
        status_path.write_text(status, encoding="utf-8")
        (item / "reviews" / "qa.md").write_text("PASS\n", encoding="utf-8")
        ledger = item / "agent-runs.jsonl"
        ledger.write_text("", encoding="utf-8")
        original_ledger = ledger.read_bytes()

        result = append_valid(item, f"quick-fix-quartet-append-{name}-001")

        assert result.returncode == 1, (name, result.stdout, result.stderr)
        assert "quick-fix status.md" in result.stderr, (name, result.stderr)
        assert status_path.read_text(encoding="utf-8") == status, name
        assert ledger.read_bytes() == original_ledger, name
        assert not ledger.with_suffix(".jsonl.tmp").exists(), name
        assert not (item / "agent-runs.jsonl.lock").exists(), name


def test_minimal_quick_fix_status_operates_through_ledger_qa_and_archive(tmp_path: Path):
    slug = "quick-fix-recovery"
    item = tmp_path / "work-items" / "active" / slug
    (item / "reviews").mkdir(parents=True)
    status_text = minimal_quick_fix_status()
    (item / "status.md").write_text(status_text, encoding="utf-8")
    (item / "reviews" / "qa.md").write_text("Gate: PASS\n", encoding="utf-8")

    initialized = run_ledger(item, "init")
    assert initialized.returncode == 0, initialized.stderr
    assert (item / "status.md").read_text(encoding="utf-8") == status_text

    implemented = run_ledger(
        item,
        "append",
        "--run-id",
        "run-quick-fix-implementer-001",
        "--role",
        "platform-engineer",
        "--execution-role",
        "external-worker",
        "--assigned-role",
        "platform-engineer",
        "--status",
        "completed",
        "--gate",
        "none",
        "--scope",
        "scripts/agent-run-ledger.py",
        "--started-at",
        "2026-07-30T10:01:00Z",
        "--updated-at",
        "2026-07-30T10:05:00Z",
    )
    assert implemented.returncode == 0, implemented.stderr

    reviewed = run_ledger(
        item,
        "append",
        "--run-id",
        "run-quick-fix-qa-001",
        "--role",
        "qa-engineer",
        "--execution-role",
        "external-reviewer",
        "--assigned-role",
        "qa-engineer",
        "--status",
        "completed",
        "--gate",
        "PASS",
        "--scope",
        "quick-fix lifecycle",
        "--artifact",
        "reviews/qa.md",
        "--evidence",
        "command:focused lifecycle tests",
        "--started-at",
        "2026-07-30T10:06:00Z",
        "--updated-at",
        "2026-07-30T10:08:00Z",
    )
    assert reviewed.returncode == 0, reviewed.stderr
    assert (item / "status.md").read_text(encoding="utf-8") == status_text

    active_validation = run_validator(item)
    assert active_validation.returncode == 0, active_validation.stdout
    assert "RESULT: PASS" in active_validation.stdout

    (item / "closure.md").write_text(
        "# Closure\n\nOutcome: delivered\n\nClosed: 2026-07-30\n",
        encoding="utf-8",
    )
    archived_item = tmp_path / "work-items" / "archive" / "2026-07" / slug
    archived_item.parent.mkdir(parents=True)
    shutil.move(str(item), str(archived_item))

    archived_validation = run_validator(archived_item)
    assert archived_validation.returncode == 0, archived_validation.stdout
    assert "RESULT: PASS" in archived_validation.stdout
    assert len((archived_item / "agent-runs.jsonl").read_text(encoding="utf-8").splitlines()) == 2


def _prepare_recovery_writer_item(tmp_path: Path) -> tuple[Path, bytes, str]:
    item = prepare_valid_work_item(tmp_path)
    revise = {
        "schemaVersion": 2, "runId": "run-writer-revise", "workItem": item.name,
        "role": "architecture-reviewer", "executionRole": "external-reviewer",
        "status": "revise", "gate": "REVISE", "scope": ["fixture"],
        "artifact": "reviews/qa.md", "lane": "architecture", "effort": "high",
        "provider": "codex", "findingClass": "correctness",
        "startedAt": "2026-08-17T00:00:00Z", "updatedAt": "2026-08-17T00:00:00Z",
    }
    bad = {
        "schemaVersion": 2, "runId": "run-writer-invalid-closer", "workItem": item.name,
        "role": "architecture-reviewer", "executionRole": "main",
        "status": "completed", "gate": "PASS", "scope": ["fixture"],
        "artifact": "reviews/qa.md", "lane": "architecture", "effort": "high",
        "provider": "codex", "closesRunIds": [revise["runId"]],
        "evidence": [{"kind": "review", "ref": "author self-close"}],
        "startedAt": "2026-08-17T00:01:00Z", "updatedAt": "2026-08-17T00:01:00Z",
    }
    revise_line = json.dumps(revise, ensure_ascii=False, separators=(",", ":")).encode()
    bad_line = json.dumps(bad, ensure_ascii=False, separators=(",", ":")).encode()
    old = revise_line + b"\n" + bad_line + b"\n"
    (item / "agent-runs.jsonl").write_bytes(old)
    return item, old, hashlib.sha256(bad_line).hexdigest()


def _run_recovery(item: Path, digest: str, *extra: str) -> subprocess.CompletedProcess:
    return run_ledger(
        item,
        "recover-invalid-closure",
        "--run-id", "run-writer-recovery-control",
        "--target-run-id", "run-writer-invalid-closer",
        "--target-event-sha256", digest,
        "--evidence", f"manual-check:run-writer-invalid-closer {digest}",
        "--started-at", "2026-08-17T00:02:00Z",
        "--updated-at", "2026-08-17T00:02:00Z",
        *extra,
    )


def test_recover_invalid_closure_preserves_exact_prefix_and_phase_failures(tmp_path: Path):
    item, old, digest = _prepare_recovery_writer_item(tmp_path)
    wrong = _run_recovery(item, "0" * 64)
    assert wrong.returncode != 0
    assert (item / "agent-runs.jsonl").read_bytes() == old
    assert "ledger-recovery:target-digest-mismatch" in wrong.stdout
    result = _run_recovery(item, digest)
    current = (item / "agent-runs.jsonl").read_bytes()
    assert result.returncode == 0, result.stdout
    assert current.startswith(old) and len(current) > len(old)
    assert result.stdout.count("RESULT: PASS recover-invalid-closure (") == 1
    assert not (item / "agent-runs.jsonl.lock").exists()
    assert not (item / "agent-runs.jsonl.tmp").exists()


def test_closure_recovery_v3_coexistence_and_writer_refusal(tmp_path: Path):
    item, old, digest = _prepare_recovery_writer_item(tmp_path)
    v3 = {"schemaVersion": 3, "eventId": "v3-event", "operationId": "v3-operation", "fingerprint": "1" * 64, "priorHead": "GENESIS", "recordedAt": "2026-08-17T00:00:00Z", "eventType": "solution-bootstrap", "payload": {}}
    before = old + json.dumps(v3, separators=(",", ":")).encode() + b"\n"
    (item / "agent-runs.jsonl").write_bytes(before)
    result = _run_recovery(item, digest)
    assert result.returncode != 0
    assert "legacy V1/V2 writer refuses a ledger containing schemaVersion 3" in result.stdout
    assert (item / "agent-runs.jsonl").read_bytes() == before


def test_recover_invalid_closure_marker_requires_exact_readback(tmp_path: Path):
    item, old, digest = _prepare_recovery_writer_item(tmp_path)
    result = _run_recovery(item, digest, "--inject-failure", "post-replace-readback")
    assert result.returncode != 0
    assert "ledger-recovery:post-commit-readback-indeterminate" in result.stdout
    assert "RESULT: PASS recover-invalid-closure (" not in result.stdout
    committed = (item / "agent-runs.jsonl").read_bytes()
    assert committed.startswith(old) and len(committed) > len(old)


def test_append_persists_typed_external_nonauthorizing_terminal(tmp_path: Path):
    """Provider evidence cannot be mistaken for an authorizing lifecycle close."""

    item = prepare_valid_work_item(tmp_path)
    result = run_ledger(
        item,
        "append",
        "--run-id", "run-external-evidence-001",
        "--role", "external-reviewer",
        "--execution-role", "external-reviewer",
        "--assigned-role", "qa-engineer",
        "--provider", "kimi",
        "--status", "completed",
        "--gate", "PASS",
        "--scope", "provider evidence",
        "--artifact", "reviews/qa.md",
        "--evidence", "artifact:reviews/qa.md",
        "--terminal-class", "external-nonauthorizing",
        "--authorizing", "false",
        "--actual-execution-path", "direct-external-cli",
        "--artifact-identity", "sha256:" + "a" * 64,
        "--external-dispatch-id", "dispatch-external-001",
        "--external-evidence-run-id", "run-external-evidence-001",
        "--effort-mapping-loss", "no-native-effort-control",
        "--started-at", "2026-08-24T10:00:00Z",
        "--updated-at", "2026-08-24T10:00:00Z",
    )

    assert result.returncode == 0, result.stderr
    event = json.loads((item / "agent-runs.jsonl").read_text(encoding="utf-8"))
    assert event["terminalClass"] == "external-nonauthorizing"
    assert event["authorizing"] is False
    assert event["closesRunIds"] == []
    assert event["assignedRole"] == "qa-engineer"
    assert event["artifactIdentity"] == "sha256:" + "a" * 64
    assert event["externalDispatchId"] == "dispatch-external-001"
    assert event["externalEvidenceRunId"] == "run-external-evidence-001"
    assert event["effortMappingLoss"] == "no-native-effort-control"
    validated = run_validator(item)
    assert validated.returncode == 0, validated.stdout


def test_append_accepts_codex_external_terminal_without_extended_provenance_ids(tmp_path: Path):
    """Codex evidence is the actual terminal/launch pair, not a fabricated dispatch id."""

    item = prepare_valid_work_item(tmp_path)
    common = [
        "--work-item", str(item), "append", "--role", "external-reviewer",
        "--execution-role", "external-reviewer", "--assigned-role", "qa-engineer",
        "--provider", "codex", "--model", "gpt-5.6-sol", "--effort", "high",
        "--scope", "provider evidence", "--artifact", "reviews/qa.md",
    ]
    launch = run_ledger(
        item,
        *common,
        "--run-id", "run-codex-launch-001", "--status", "running", "--gate", "none",
        "--event-kind", "launch",
    )
    terminal = run_ledger(
        item,
        *common,
        "--run-id", "run-codex-terminal-001", "--status", "completed", "--gate", "PASS",
        "--event-kind", "terminal", "--launch-run-id", "run-codex-launch-001",
        "--terminal-class", "external-nonauthorizing", "--authorizing", "false",
        "--actual-execution-path", "direct-external-cli", "--artifact-identity", "sha256:" + "c" * 64,
        "--evidence", "artifact:reviews/qa.md",
    )

    assert launch.returncode == 0, launch.stderr
    assert terminal.returncode == 0, terminal.stderr
    events = [json.loads(line) for line in (item / "agent-runs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert "externalDispatchId" not in events[-1]
    assert "externalEvidenceRunId" not in events[-1]
    assert events[-1]["runId"] == "run-codex-terminal-001"
    assert events[-1]["launchRunId"] == "run-codex-launch-001"
    validated = run_validator(item)
    assert validated.returncode == 0, validated.stdout


@pytest.mark.parametrize("scope", ["provider evidence", "provider\u0085evidence\u2028line\u2029paragraph"])
def test_settle_launch_derives_launch_identity_and_replays_exactly(tmp_path: Path, scope: str):
    """A terminal settles one launch without reconstructing its dispatch metadata."""
    item = prepare_valid_work_item(tmp_path)
    launch = run_ledger(
        item,
        "append",
        "--run-id", "run-settle-launch-001",
        "--role", "external-reviewer",
        "--execution-role", "external-reviewer",
        "--assigned-role", "qa-engineer",
        "--provider", "codex",
        "--model", "gpt-5.6-sol",
        "--effort", "high",
        "--status", "running",
        "--gate", "none",
        "--scope", scope,
        "--event-kind", "launch",
        "--started-at", "2026-09-12T10:00:00Z",
        "--updated-at", "2026-09-12T10:00:00Z",
    )
    assert launch.returncode == 0, launch.stderr
    settle = [
        "settle-launch",
        "--launch-run-id", "run-settle-launch-001",
        "--run-id", "run-settle-terminal-001",
        "--status", "completed",
        "--gate", "PASS",
        "--artifact", "reviews/qa.md",
        "--evidence", "command:pytest tests/test_agent_run_ledger.py -q",
        "--notes", "observed terminal outcome",
        "--terminal-class", "external-nonauthorizing",
        "--authorizing", "false",
        "--actual-execution-path", "direct-external-cli",
        "--artifact-identity", "sha256:" + "d" * 64,
        "--started-at", "2026-09-12T10:05:00Z",
        "--updated-at", "2026-09-12T10:05:00Z",
    ]

    result = run_ledger(item, *settle)
    assert result.returncode == 0, result.stderr
    # Record terminators are not Unicode separator characters inside JSON strings.
    with (item / "agent-runs.jsonl").open(encoding="utf-8", newline="") as rows:
        events = [json.loads(line) for line in rows]
    terminal = events[-1]
    assert terminal["eventKind"] == "terminal"
    assert terminal["launchRunId"] == "run-settle-launch-001"
    assert terminal["role"] == "external-reviewer"
    assert terminal["executionRole"] == "external-reviewer"
    assert terminal["assignedRole"] == "qa-engineer"
    assert terminal["provider"] == "codex"
    assert terminal["model"] == "gpt-5.6-sol"
    assert terminal["scope"] == [scope]
    assert terminal["artifact"] == "reviews/qa.md"
    assert "externalDispatchId" not in terminal
    assert "externalEvidenceRunId" not in terminal
    assert run_validator(item).returncode == 0

    before = (item / "agent-runs.jsonl").read_bytes()
    replay = run_ledger(item, *settle)
    assert replay.returncode == 0, replay.stderr
    assert "already-settled" in replay.stdout
    assert (item / "agent-runs.jsonl").read_bytes() == before

    conflicting_settle = [*settle]
    conflicting_settle[conflicting_settle.index("--notes") + 1] = "different outcome"
    conflict = run_ledger(item, *conflicting_settle)
    assert conflict.returncode != 0
    assert "WI-LEDGER-SETTLE-CONFLICT" in conflict.stderr
    assert (item / "agent-runs.jsonl").read_bytes() == before


def test_settle_migrated_launch_neutrally_replays_and_refuses_drift(tmp_path: Path):
    """Physical migrated terminals cannot block settlement or authorize a new verdict."""
    from tests.test_mixed_current_ledger_recovery import _mixed_candidate, _line, _sha

    item = tmp_path / "work-items" / "active" / "mixed-item"
    _before, candidate, _revise, _orphan = _mixed_candidate(item)
    (item / "status.md").write_text(valid_status(), encoding="utf-8")
    ledger = item / "agent-runs.jsonl"
    ledger.write_bytes(candidate)
    settle = [
        "settle-launch", "--launch-run-id", "review-launch-001",
        "--run-id", "neutral-terminal-001", "--status", "completed", "--gate", "none",
        "--started-at", "2026-09-08T00:04:00Z", "--updated-at", "2026-09-08T00:04:00Z",
    ]
    result = run_ledger(item, *settle)
    assert result.returncode == 0, result.stderr
    settled = ledger.read_bytes()
    assert settled.startswith(candidate)
    assert len(settled.splitlines()) == len(candidate.splitlines()) + 1
    replay = run_ledger(item, *settle)
    assert replay.returncode == 0 and "already-settled" in replay.stdout, replay.stderr
    assert ledger.read_bytes() == settled
    conflict = run_ledger(item, *settle, "--notes", "different outcome")
    assert conflict.returncode != 0 and "WI-LEDGER-SETTLE-CONFLICT" in conflict.stderr
    assert ledger.read_bytes() == settled
    collision = {
        "schemaVersion": 2, "runId": "neutral-terminal-001", "workItem": item.name,
        "role": "lead", "executionRole": "main", "eventKind": "standalone",
        "status": "completed", "gate": "none", "scope": ["unrelated result"],
        "startedAt": "2026-09-08T00:05:00Z", "updatedAt": "2026-09-08T00:05:00Z",
    }
    for collision_id in ("neutral-terminal-001", "NEUTRAL-TERMINAL-001"):
        collided = settled + _line({**collision, "runId": collision_id})
        ledger.write_bytes(collided)
        duplicate = run_ledger(item, *settle)
        assert duplicate.returncode != 0, collision_id
        assert ledger.read_bytes() == collided

    rows = [json.loads(line) for line in candidate.splitlines()]
    for mode in ("missing", "digest", "replacement", "revoked"):
        changed = json.loads(json.dumps(rows))
        if mode == "missing":
            changed.pop(3)
        elif mode == "digest":
            changed[3]["migratesEventSha256"] = "0" * 64
        elif mode == "replacement":
            changed[3]["replacementEvent"]["lane"] = "different-lane"
        else:
            anchor = changed[3]
            digest = _sha(_line(anchor).rstrip(b"\n"))
            revoke = {key: value for key, value in anchor.items() if key not in {
                "migratesRunId", "migratesEventSha256", "replacementEvent", "normalizationKind",
            }}
            revoke.update(runId="migration-revoke-001", migrationAction="revoke",
                          revokesMigrationRunId=anchor["runId"], revokesMigrationEventSha256=digest,
                          evidence=[{"kind": "manual-check", "ref": f"revoke {anchor['runId']} {digest}"}])
            changed.append(revoke)
        raw = b"".join(map(_line, changed))
        ledger.write_bytes(raw)
        refused = run_ledger(item, *settle)
        assert refused.returncode != 0, mode
        assert ledger.read_bytes() == raw, mode
        assert not (item / "agent-runs.jsonl.tmp").exists()
        assert not (item / "agent-runs.jsonl.lock").exists()


@pytest.mark.parametrize(
    ("status", "gate", "needs_artifact"),
    (
        ("completed", "none", False),
        ("completed", "PASS", True),
        ("completed", "REVISE", False),
        ("revise", "REVISE", False),
        ("blocked", "none", False),
        ("blocked", "BLOCKED:prerequisite", False),
        ("cancelled", "none", False),
    ),
)
def test_settle_launch_accepts_existing_terminal_status_gate_pairs(
    tmp_path: Path, status: str, gate: str, needs_artifact: bool
):
    """Settlement admits the validator's terminal states rather than inventing failed."""
    item = prepare_valid_work_item(tmp_path)
    launch = run_ledger(
        item,
        "append",
        "--run-id", "run-terminal-state-launch",
        "--role", "qa-engineer",
        "--execution-role", "internal",
        "--status", "running",
        "--gate", "none",
        "--scope", "lifecycle settlement",
        "--event-kind", "launch",
    )
    assert launch.returncode == 0, launch.stderr
    settle = [
        "settle-launch",
        "--launch-run-id", "run-terminal-state-launch",
        "--run-id", "run-terminal-state-result",
        "--status", status,
        "--gate", gate,
        "--started-at", "2026-09-12T10:05:00Z",
        "--updated-at", "2026-09-12T10:05:00Z",
    ]
    if needs_artifact:
        settle.extend(
            [
                "--artifact", "reviews/qa.md",
                "--evidence", "command:focused lifecycle settlement",
            ]
        )

    result = run_ledger(item, *settle)
    assert result.returncode == 0, result.stderr


def test_settle_launch_rejects_unknown_launch_without_writing(tmp_path: Path):
    item = prepare_valid_work_item(tmp_path)
    launch = run_ledger(
        item,
        "append",
        "--run-id", "run-known-launch",
        "--role", "qa-engineer",
        "--execution-role", "internal",
        "--status", "running",
        "--gate", "none",
        "--scope", "lifecycle settlement",
        "--event-kind", "launch",
    )
    assert launch.returncode == 0, launch.stderr
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes()

    result = run_ledger(
        item,
        "settle-launch",
        "--launch-run-id", "run-missing-launch",
        "--run-id", "run-missing-terminal",
        "--status", "completed",
        "--gate", "PASS",
        "--artifact", "reviews/qa.md",
        "--evidence", "command:unknown launch rejection",
        "--started-at", "2026-09-12T10:05:00Z",
        "--updated-at", "2026-09-12T10:05:00Z",
    )

    assert result.returncode != 0
    assert "launch must identify one V2 launch event" in result.stderr
    assert ledger.read_bytes() == before


@pytest.mark.parametrize("status", ("planned", "running", "failed"))
def test_settle_launch_rejects_nonterminal_status_without_writing(
    tmp_path: Path, status: str
):
    """A caller cannot encode an in-flight or invented terminal outcome."""
    item = prepare_valid_work_item(tmp_path)
    launch = run_ledger(
        item,
        "append",
        "--run-id", "run-nonterminal-launch",
        "--role", "qa-engineer",
        "--execution-role", "internal",
        "--status", "running",
        "--gate", "none",
        "--scope", "lifecycle settlement",
        "--event-kind", "launch",
    )
    assert launch.returncode == 0, launch.stderr
    before = (item / "agent-runs.jsonl").read_bytes()

    result = run_ledger(
        item,
        "settle-launch",
        "--launch-run-id", "run-nonterminal-launch",
        "--run-id", "run-nonterminal-result",
        "--status", status,
        "--gate", "none",
        "--started-at", "2026-09-12T10:05:00Z",
        "--updated-at", "2026-09-12T10:05:00Z",
    )
    assert result.returncode != 0
    assert (item / "agent-runs.jsonl").read_bytes() == before


def test_settle_launch_refuses_incomplete_external_provenance_without_writing(
    tmp_path: Path,
):
    """External terminal identity remains caller-observed instead of writer-invented."""
    item = prepare_valid_work_item(tmp_path)
    launch = run_ledger(
        item,
        "append",
        "--run-id", "run-provenance-launch",
        "--role", "external-reviewer",
        "--execution-role", "external-reviewer",
        "--assigned-role", "qa-engineer",
        "--provider", "codex",
        "--status", "running",
        "--gate", "none",
        "--scope", "provider evidence",
        "--event-kind", "launch",
    )
    assert launch.returncode == 0, launch.stderr
    before = (item / "agent-runs.jsonl").read_bytes()

    result = run_ledger(
        item,
        "settle-launch",
        "--launch-run-id", "run-provenance-launch",
        "--run-id", "run-provenance-terminal",
        "--status", "completed",
        "--gate", "PASS",
        "--artifact", "reviews/qa.md",
        "--evidence", "command:focused lifecycle settlement",
        "--terminal-class", "external-nonauthorizing",
        "--started-at", "2026-09-12T10:05:00Z",
        "--updated-at", "2026-09-12T10:05:00Z",
    )
    assert result.returncode != 0
    assert "typed terminal requires authorizing" in result.stderr
    assert (item / "agent-runs.jsonl").read_bytes() == before


@pytest.mark.parametrize(
    "encoded",
    (
        "{\"not\":\"an-array\"}",
        "[\"--model\", 7]",
        "[\"--prompt\", \"secret body\"]",
        "[\"--api-key=secret\"]",
    ),
)
def test_append_rejects_malformed_or_unsafe_launch_flag_binding(
    tmp_path: Path, encoded: str
) -> None:
    item = prepare_valid_work_item(tmp_path)
    result = run_ledger(
        item,
        "append",
        "--run-id", "run-launch-flags-invalid-001",
        "--role", "external-reviewer",
        "--execution-role", "external-reviewer",
        "--assigned-role", "qa-engineer",
        "--provider", "codex",
        "--model", "gpt-5.6-sol",
        "--effort", "high",
        "--status", "running",
        "--gate", "none",
        "--scope", "provider evidence",
        "--event-kind", "launch",
        "--launch-flags-json", encoded,
    )

    assert result.returncode != 0
    ledger = item / "agent-runs.jsonl"
    assert not ledger.exists() or ledger.read_text(encoding="utf-8") == ""


def test_claude_explicit_empty_tools_roundtrips_public_writer_and_reader(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("empty_tools_producer_fixture", ROOT / "scripts/provider_prompt.py")
    producer = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = producer
    spec.loader.exec_module(producer)
    control = producer.parse_control([
        "fixture-text-only", "-p", "--output-format", "text", "--model", "opus",
        "--effort", "xhigh", "--tools", "",
    ], provider="claude")
    flags, model, effort = producer.resolved_profile("claude", control.provider_flags)
    item = prepare_valid_work_item(tmp_path)
    common = [
        "--role", "external-reviewer", "--execution-role", "external-reviewer",
        "--assigned-role", "qa-engineer", "--provider", "claude", "--model", model,
        "--effort", effort, "--scope", "synthetic empty-tool ledger contract",
        "--artifact", "reviews/qa.md", "--launch-flags-json", json.dumps(flags),
    ]
    launch = run_ledger(
        item, "append", *common, "--run-id", "fixture-empty-tools-launch",
        "--status", "running", "--gate", "none", "--event-kind", "launch",
    )
    assert launch.returncode == 0, launch.stdout + launch.stderr
    terminal = run_ledger(
        item, "append", *common, "--run-id", "fixture-empty-tools-terminal",
        "--status", "completed", "--gate", "PASS", "--event-kind", "terminal",
        "--launch-run-id", "fixture-empty-tools-launch", "--terminal-class", "external-nonauthorizing",
        "--authorizing", "false", "--actual-execution-path", "direct-external-cli",
        "--artifact-identity", "sha256:" + hashlib.sha256((item / "reviews/qa.md").read_bytes()).hexdigest(),
        "--evidence", "artifact:reviews/qa.md",
    )
    assert terminal.returncode == 0, terminal.stdout + terminal.stderr
    events = [json.loads(line) for line in (item / "agent-runs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [event["launchFlags"] for event in events] == [flags, flags]
    assert all(event["launchFlags"][event["launchFlags"].index("--tools") + 1] == "" for event in events)
    assert events[1]["authorizing"] is False and events[1]["launchRunId"] == events[0]["runId"]
    reader = run_validator(item)
    assert reader.returncode == 0, reader.stdout + reader.stderr


@pytest.mark.parametrize("flag", ("--tools", "--allowedTools", "--allowed-tools", "--disallowedTools", "--disallowed-tools"))
def test_persisted_claude_nonempty_tool_lists_preserve_exact_profile(flag: str) -> None:
    validator = load_ledger_module().load_validator()
    flags = ["-p", "--model", "opus", "--effort", "xhigh", flag, "Read,Grep"]
    assert validator.validate_launch_profile("claude", flags) == (tuple(flags), "opus", "xhigh")


@pytest.mark.parametrize(
    "selection",
    (
        ("--allowedTools", ""), ("--allowed-tools", ""),
        ("--disallowedTools", ""), ("--disallowed-tools", ""),
        ("--tools", " "), ("--tools", ","), ("--tools", "Read,"),
        ("--tools", "Read,,Grep"), ("--tools", "Read;Bash"),
        ("--tools", "--permission-mode"), ("--tools",), ("--tools=",),
    ),
)
def test_persisted_claude_other_empty_flags_and_malformed_tools_refuse(selection) -> None:
    validator = load_ledger_module().load_validator()
    with pytest.raises(ValueError, match="invalid launch flags"):
        validator.validate_launch_profile("claude", ["-p", "--model", "opus", "--effort", "xhigh", *selection])


def test_terminal_launch_flags_must_match_the_referenced_launch(tmp_path: Path) -> None:
    item = prepare_valid_work_item(tmp_path)
    common = [
        "--work-item", str(item), "append", "--role", "external-reviewer",
        "--execution-role", "external-reviewer", "--assigned-role", "qa-engineer",
        "--provider", "codex", "--model", "gpt-5.6-sol", "--effort", "high",
        "--scope", "provider evidence", "--artifact", "reviews/qa.md",
    ]
    base_flags = [
        "--model", "gpt-5.6-sol", "-c", "model_reasoning_effort=high", "--sandbox",
    ]
    launch = run_ledger(
        item,
        *common,
        "--run-id", "run-flags-launch-001", "--status", "running", "--gate", "none",
        "--event-kind", "launch", "--launch-flags-json",
        json.dumps([*base_flags, "read-only"]),
    )
    terminal = run_ledger(
        item,
        *common,
        "--run-id", "run-flags-terminal-001", "--status", "completed", "--gate", "PASS",
        "--event-kind", "terminal", "--launch-run-id", "run-flags-launch-001",
        "--terminal-class", "external-nonauthorizing", "--authorizing", "false",
        "--actual-execution-path", "direct-external-cli",
        "--artifact-identity", "sha256:" + "d" * 64,
        "--evidence", "artifact:reviews/qa.md", "--launch-flags-json",
        json.dumps([*base_flags, "workspace-write"]),
    )

    assert launch.returncode == 0, launch.stderr
    assert terminal.returncode != 0
    events = [
        json.loads(line)
        for line in (item / "agent-runs.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [event["runId"] for event in events] == ["run-flags-launch-001"]


def test_internal_final_closer_binds_one_external_evidence_tuple(tmp_path: Path):
    """Only a distinct internal final reviewer can discharge the matching gate."""

    item = prepare_valid_work_item(tmp_path)
    work_item = item.name
    events = [
        {
            "schemaVersion": 2, "runId": "run-open-internal-gate-001",
            "workItem": work_item, "role": "qa-engineer", "executionRole": "internal",
            "status": "revise", "gate": "REVISE", "scope": ["provider evidence review"],
            "artifact": "reviews/qa.md", "lane": "provider-evidence", "effort": "high",
            "startedAt": "2026-08-24T10:00:00Z", "updatedAt": "2026-08-24T10:00:00Z",
        },
        {
            "schemaVersion": 2, "runId": "run-external-evidence-002",
            "workItem": work_item, "role": "external-reviewer", "executionRole": "external-reviewer",
            "assignedRole": "qa-engineer", "provider": "kimi", "status": "completed", "gate": "PASS",
            "scope": ["provider evidence"], "artifact": "reviews/qa.md",
            "terminalClass": "external-nonauthorizing", "authorizing": False,
            "actualExecutionPath": "direct-external-cli", "artifactIdentity": "sha256:" + "b" * 64,
            "externalDispatchId": "dispatch-external-002",
            "externalEvidenceRunId": "run-external-evidence-002", "closesRunIds": [],
            "effortMappingLoss": "no-native-effort-control",
            "evidence": [{"kind": "artifact", "ref": "reviews/qa.md"}],
            "startedAt": "2026-08-24T10:01:00Z", "updatedAt": "2026-08-24T10:01:00Z",
        },
        {
            "schemaVersion": 2, "runId": "run-internal-closer-001",
            "workItem": work_item, "role": "architecture-reviewer", "executionRole": "internal",
            "assignedRole": "architecture-reviewer", "status": "completed", "gate": "PASS",
            "scope": ["provider evidence review"], "artifact": "reviews/qa.md",
            "lane": "provider-evidence", "effort": "high",
            "terminalClass": "internal-authorizing", "authorizing": True,
            "actualExecutionPath": "internal", "artifactIdentity": "sha256:" + "b" * 64,
            "externalDispatchId": "dispatch-external-002",
            "externalEvidenceRunId": "run-external-evidence-002",
            "closerRunId": "run-internal-closer-001",
            "targetTuple": {
                "workItem": work_item, "assignedInternalRole": "qa-engineer",
                "artifactIdentity": "sha256:" + "b" * 64,
                "externalDispatchId": "dispatch-external-002",
            },
            "closesRunIds": ["run-open-internal-gate-001"],
            "evidence": [{"kind": "review", "ref": "reviews/qa.md"}],
            "startedAt": "2026-08-24T10:02:00Z", "updatedAt": "2026-08-24T10:02:00Z",
        },
    ]
    (item / "agent-runs.jsonl").write_text(
        "".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events),
        encoding="utf-8",
    )

    validated = run_validator(item)
    assert validated.returncode == 0, validated.stdout


def _append_external_review_revise(
    item: Path,
    *,
    professional_role: str,
    artifact_identity: str,
    scope: str = "workflow-coherence",
    artifact: str = "reviews/external-review.md",
) -> subprocess.CompletedProcess:
    report = item / artifact
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("REVISE\n", encoding="utf-8")
    return run_ledger(
        item,
        "append",
        "--run-id", "external-review-revise-001",
        "--role", "external-reviewer",
        "--execution-role", "external-reviewer",
        "--assigned-role", professional_role,
        "--provider", "kimi",
        "--model", "kimi-code/k3",
        "--effort", "unsupported",
        "--status", "revise",
        "--gate", "REVISE",
        "--scope", scope,
        "--artifact", artifact,
        "--artifact-identity", artifact_identity,
        "--terminal-class", "external-nonauthorizing",
        "--authorizing", "false",
        "--actual-execution-path", "direct-external-cli",
        "--external-dispatch-id", "external-review-dispatch-001",
        "--external-evidence-run-id", "external-review-revise-001",
        "--effort-mapping-loss", "no-native-effort-control",
        "--evidence", f"review:{artifact}",
        "--started-at", "2026-09-11T10:00:00Z",
        "--updated-at", "2026-09-11T10:00:00Z",
    )


def _append_internal_professional_launch(
    item: Path,
    *,
    professional_role: str,
    scope: str,
    artifact: str,
) -> subprocess.CompletedProcess:
    return run_ledger(
        item,
        "append",
        "--run-id", "native-review-launch-001",
        "--role", professional_role,
        "--execution-role", "internal",
        "--assigned-role", professional_role,
        "--status", "running",
        "--gate", "none",
        "--event-kind", "launch",
        "--scope", scope,
        "--artifact", artifact,
        "--started-at", "2026-09-11T10:00:30Z",
        "--updated-at", "2026-09-11T10:00:30Z",
    )


def _append_internal_professional_closer(
    item: Path,
    *,
    professional_role: str,
    artifact_identity: str,
    scope: str = "workflow-coherence",
    artifact: str = "reviews/native-review.md",
    closer_role: str | None = None,
    event_kind: str = "standalone",
    target_run_id: str = "external-review-revise-001",
) -> subprocess.CompletedProcess:
    report = item / artifact
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("PASS\n", encoding="utf-8")
    args = [
        item,
        "append",
        "--run-id", "native-review-pass-001",
        "--role", closer_role or professional_role,
        "--execution-role", "internal",
        "--assigned-role", professional_role,
        "--status", "completed",
        "--gate", "PASS",
        "--event-kind", event_kind,
        "--scope", scope,
        "--artifact", artifact,
        "--artifact-identity", artifact_identity,
        "--closes", target_run_id,
        "--evidence", f"review:{artifact}",
        "--started-at", "2026-09-11T10:01:00Z",
        "--updated-at", "2026-09-11T10:01:00Z",
    ]
    if event_kind == "terminal":
        args.extend(("--launch-run-id", "native-review-launch-001"))
    return run_ledger(*args)


def test_internal_backend_closer_discharges_external_worker_revise_terminal(
    tmp_path: Path,
) -> None:
    item = prepare_valid_work_item(tmp_path)
    identity = "sha256:" + "a" * 64
    worker_report = "reviews/worker-report.md"
    native_report = "reviews/native-backend-qa.md"
    (item / worker_report).write_text("REVISE\n", encoding="utf-8")
    external_launch = run_ledger(
        item,
        "append",
        "--run-id", "external-worker-launch-001",
        "--role", "external-worker",
        "--execution-role", "external-worker",
        "--assigned-role", "backend-engineer",
        "--provider", "kimi",
        "--model", "kimi-code/k3",
        "--effort", "unsupported",
        "--status", "running",
        "--gate", "none",
        "--event-kind", "launch",
        "--scope", "artifact-worker",
        "--artifact", worker_report,
        "--started-at", "2026-09-11T11:00:00Z",
        "--updated-at", "2026-09-11T11:00:00Z",
    )
    target = run_ledger(
        item,
        "append",
        "--run-id", "external-worker-revise-001",
        "--role", "external-worker",
        "--execution-role", "external-worker",
        "--assigned-role", "backend-engineer",
        "--provider", "kimi",
        "--model", "kimi-code/k3",
        "--effort", "unsupported",
        "--status", "revise",
        "--gate", "REVISE",
        "--event-kind", "terminal",
        "--launch-run-id", "external-worker-launch-001",
        "--scope", "artifact-worker",
        "--artifact", worker_report,
        "--artifact-identity", identity,
        "--terminal-class", "external-nonauthorizing",
        "--authorizing", "false",
        "--actual-execution-path", "direct-external-cli",
        "--external-dispatch-id", "external-worker-launch-001",
        "--external-evidence-run-id", "external-worker-revise-001",
        "--effort-mapping-loss", "no-native-effort-control",
        "--evidence", f"review:{worker_report}",
        "--started-at", "2026-09-11T11:00:30Z",
        "--updated-at", "2026-09-11T11:00:30Z",
    )
    native_launch = _append_internal_professional_launch(
        item,
        professional_role="backend-engineer",
        scope="artifact-worker",
        artifact=native_report,
    )
    closer = _append_internal_professional_closer(
        item,
        professional_role="backend-engineer",
        artifact_identity=identity,
        scope="artifact-worker",
        artifact=native_report,
        event_kind="terminal",
        target_run_id="external-worker-revise-001",
    )

    for result in (external_launch, target, native_launch):
        assert result.returncode == 0, result.stdout + result.stderr
    assert closer.returncode == 0, closer.stdout + closer.stderr
    validated = run_validator(item)
    assert validated.returncode == 0, validated.stdout + validated.stderr


@pytest.mark.parametrize(
    ("professional_role", "event_kind"),
    (("qa-engineer", "terminal"), ("architecture-reviewer", "standalone")),
)
def test_internal_professional_closer_discharges_external_reviewer_revise(
    tmp_path: Path, professional_role: str, event_kind: str
) -> None:
    item = prepare_valid_work_item(tmp_path)
    identity = "sha256:" + "a" * 64

    target = _append_external_review_revise(
        item,
        professional_role=professional_role,
        artifact_identity=identity,
    )
    launch = None
    if event_kind == "terminal":
        launch = _append_internal_professional_launch(
            item,
            professional_role=professional_role,
            scope="workflow-coherence",
            artifact="reviews/native-review.md",
        )
    closer = _append_internal_professional_closer(
        item,
        professional_role=professional_role,
        artifact_identity=identity,
        event_kind=event_kind,
    )

    assert target.returncode == 0, target.stdout + target.stderr
    if launch is not None:
        assert launch.returncode == 0, launch.stdout + launch.stderr
    assert closer.returncode == 0, closer.stdout + closer.stderr
    validated = run_validator(item)
    assert validated.returncode == 0, validated.stdout + validated.stderr


@pytest.mark.parametrize(
    ("closer_changes", "diagnostic"),
    (
        ({"closer_role": "architecture-reviewer"}, "C3-external-profession-fail"),
        ({"artifact_identity": "sha256:" + "b" * 64}, "C3-external-artifact-identity-fail"),
        ({"scope": "different-review-scope"}, "C3-external-scope-fail"),
        ({"artifact": "reviews/external-review.md"}, "C3-external-report-fail"),
    ),
)
def test_external_reviewer_revise_rejects_unbound_internal_closer(
    tmp_path: Path, closer_changes: dict[str, str], diagnostic: str
) -> None:
    item = prepare_valid_work_item(tmp_path)
    identity = "sha256:" + "a" * 64
    professional_role = "qa-engineer"
    target = _append_external_review_revise(
        item,
        professional_role=professional_role,
        artifact_identity=identity,
    )
    closer_args = {
        "professional_role": professional_role,
        "artifact_identity": identity,
    }
    closer_args.update(closer_changes)
    closer = _append_internal_professional_closer(item, **closer_args)

    assert target.returncode == 0, target.stdout + target.stderr
    assert closer.returncode != 0
    assert diagnostic in closer.stdout + closer.stderr


def test_internal_closer_binds_actual_codex_terminal_and_launch_without_extended_ids(tmp_path: Path):
    """A Codex closer uses the terminal ledger identity, never a dispatch-shaped alias."""

    item = prepare_valid_work_item(tmp_path)
    work_item = item.name
    artifact = "sha256:" + "d" * 64
    events = [
        {
            "schemaVersion": 2, "runId": "run-codex-open-gate-001", "workItem": work_item,
            "role": "qa-engineer", "executionRole": "internal", "status": "revise",
            "gate": "REVISE", "scope": ["provider evidence review"], "artifact": "reviews/qa.md",
            "lane": "provider-evidence", "effort": "high",
            "startedAt": "2026-08-25T10:00:00Z", "updatedAt": "2026-08-25T10:00:00Z",
        },
        {
            "schemaVersion": 2, "runId": "run-codex-launch-002", "workItem": work_item,
            "role": "external-reviewer", "executionRole": "external-reviewer", "assignedRole": "qa-engineer",
            "provider": "codex", "status": "running", "gate": "none", "eventKind": "launch",
            "scope": ["provider evidence"], "artifact": "reviews/qa.md", "effort": "high",
            "startedAt": "2026-08-25T10:01:00Z", "updatedAt": "2026-08-25T10:01:00Z",
        },
        {
            "schemaVersion": 2, "runId": "run-codex-terminal-002", "workItem": work_item,
            "role": "external-reviewer", "executionRole": "external-reviewer", "assignedRole": "qa-engineer",
            "provider": "codex", "status": "completed", "gate": "PASS", "eventKind": "terminal",
            "launchRunId": "run-codex-launch-002", "scope": ["provider evidence"], "artifact": "reviews/qa.md",
            "effort": "high", "terminalClass": "external-nonauthorizing", "authorizing": False,
            "actualExecutionPath": "direct-external-cli", "artifactIdentity": artifact, "closesRunIds": [],
            "evidence": [{"kind": "artifact", "ref": "reviews/qa.md"}],
            "startedAt": "2026-08-25T10:02:00Z", "updatedAt": "2026-08-25T10:02:00Z",
        },
        {
            "schemaVersion": 2, "runId": "run-codex-closer-002", "workItem": work_item,
            "role": "architecture-reviewer", "executionRole": "internal", "assignedRole": "architecture-reviewer",
            "status": "completed", "gate": "PASS", "scope": ["provider evidence review"],
            "artifact": "reviews/qa.md", "lane": "provider-evidence", "effort": "high",
            "terminalClass": "internal-authorizing", "authorizing": True, "actualExecutionPath": "internal",
            "artifactIdentity": artifact, "externalEvidenceRunId": "run-codex-terminal-002",
            "closerRunId": "run-codex-closer-002",
            "targetTuple": {"workItem": work_item, "assignedInternalRole": "qa-engineer", "artifactIdentity": artifact},
            "closesRunIds": ["run-codex-open-gate-001"], "evidence": [{"kind": "review", "ref": "reviews/qa.md"}],
            "startedAt": "2026-08-25T10:03:00Z", "updatedAt": "2026-08-25T10:03:00Z",
        },
    ]
    (item / "agent-runs.jsonl").write_text(
        "".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events), encoding="utf-8"
    )

    validated = run_validator(item)

    assert validated.returncode == 0, validated.stdout
    events[2]["status"] = "revise"
    events[2]["gate"] = "REVISE"
    (item / "agent-runs.jsonl").write_text(
        "".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events), encoding="utf-8"
    )
    revised = run_validator(item)
    assert revised.returncode != 0
    assert "internal closer does not bind" in revised.stdout



def _independent_decision_fixture(root: Path, *, mixed: bool = False):
    """Reuse decision owners' admitted producers in the public writer's root."""
    status = root / "work-items" / "active" / "ledger-helper" / "status.md"
    status.write_text("status: active\n" + status.read_text(encoding="utf-8"), encoding="utf-8")
    spec = importlib.util.spec_from_file_location(
        "ledger_decision_fixtures", ROOT / "tests" / "test_mutate_work_item.py"
    )
    assert spec is not None and spec.loader is not None
    fixtures = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = fixtures
    spec.loader.exec_module(fixtures)
    owner = fixtures.load_module()
    entries = []
    count = 1 if mixed else 13
    for index in range(count):
        path = root / "work-items" / "decisions" / f"2026-07-{index + 1:02d}-public-h1-{index:02d}.md"
        fixtures.write(
            path,
            fixtures._legacy_h1_decision_record(
                mode="bold" if mixed or index >= 7 else "plain",
                status="proposed (deferred)" if mixed or index in {7, 8} else "accepted (frozen)",
            ),
        )
        entries.append(
            {"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest().upper(), "state": "admitted"}
        )
    fixtures._write_decision_h1_manifest(root, entries)
    if mixed:
        path = root / "work-items" / "decisions" / "2026-06-30-public-v0.md"
        fixtures.write(path, fixtures._legacy_v0_decision_record(identity_line=f"id: {path.stem}"))
        fixtures._write_decision_v0_manifest(
            root,
            [{"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest().upper(), "state": "admitted"}],
        )
        assert len(owner._preflight_current_decision_v0(root)) == 1
    assert len(owner._preflight_current_decision_h1(root)) == count
    assert len(owner.audit_categories(root)) == count + int(mixed)
    frozen = {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in (root / "work-items" / "decisions").glob("*.md")
    }
    for name in ("decision-h1-compatibility.json", "decision-v0-compatibility.json"):
        path = root / "work-items" / name
        if path.exists():
            frozen[path.relative_to(root).as_posix()] = path.read_bytes()
    return owner, frozen


def _decision_public_launch(item: Path):
    return run_ledger(
        item, "append",
        "--run-id", "decision-h1-launch",
        "--role", "qa-engineer",
        "--execution-role", "internal",
        "--status", "running",
        "--gate", "none",
        "--scope", "lifecycle settlement",
        "--event-kind", "launch",
        "--started-at", "2026-09-12T10:00:00Z",
        "--updated-at", "2026-09-12T10:00:00Z",
    )


def _decision_public_settlement(item: Path, *, result_id: str = "decision-h1-result"):
    return run_ledger(
        item, "settle-launch",
        "--launch-run-id", "decision-h1-launch",
        "--run-id", result_id,
        "--status", "completed",
        "--gate", "PASS",
        "--artifact", "reviews/qa.md",
        "--evidence", "command:focused lifecycle settlement",
        "--started-at", "2026-09-12T10:05:00Z",
        "--updated-at", "2026-09-12T10:05:00Z",
    )


def _assert_decision_public_custody(root: Path, item: Path, frozen) -> None:
    assert all((root / relative).read_bytes() == raw for relative, raw in frozen.items())
    assert not (item / "agent-runs.jsonl.lock").exists()
    assert not (item / "agent-runs.jsonl.tmp").exists()


def _assert_decision_public_readback(root: Path, item: Path, owner, frozen) -> None:
    path = item / "agent-runs.jsonl"
    rows = [json.loads(raw) for raw in path.read_bytes().splitlines()]
    assert len(rows) == 2
    launch, terminal = rows
    assert launch["schemaVersion"] == 2 and launch["eventKind"] == "launch"
    assert launch["runId"] == "decision-h1-launch" and launch["gate"] == "none"
    assert launch["status"] == "running" and launch["role"] == "qa-engineer"
    assert terminal["schemaVersion"] == 2 and terminal["runId"] == "decision-h1-result"
    assert terminal["launchRunId"] == launch["runId"]
    assert terminal["status"] == "completed" and terminal["gate"] == "PASS"
    for field in ("role", "executionRole", "scope"):
        assert terminal[field] == launch[field]
    assert owner.resolve_ledger_h1_artifact_set_location(root) is None
    validator = load_ledger_module().load_validator()
    context = validator.load_effective_ledger_view(root, item, path.absolute().relative_to(root.absolute()).as_posix())
    assert context.observation.activation_state == "inactive", context.observation.diagnostics
    assert not context.observation.failure_ids, context.observation.diagnostics
    checked = run_validator(item)
    assert checked.returncode == 0, (checked.stdout, checked.stderr)
    _assert_decision_public_custody(root, item, frozen)


def test_public_append_accepts_independent_decision_h1(tmp_path: Path):
    root = tmp_path / "repo"
    item = prepare_valid_work_item(root)
    owner, frozen = _independent_decision_fixture(root)
    result = _decision_public_launch(item)
    if result.returncode != 0:
        assert not (item / "agent-runs.jsonl").exists()
        _assert_decision_public_custody(root, item, frozen)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert "RESULT: PASS append" in result.stdout
    rows = [json.loads(raw) for raw in (item / "agent-runs.jsonl").read_bytes().splitlines()]
    assert len(rows) == 1 and rows[0]["eventKind"] == "launch"
    settled = _decision_public_settlement(item)
    assert settled.returncode == 0, (settled.stdout, settled.stderr)
    assert "RESULT: PASS settle-launch" in settled.stdout
    _assert_decision_public_readback(root, item, owner, frozen)


def test_public_settle_accepts_independent_decision_h1_after_launch(tmp_path: Path):
    root = tmp_path / "repo"
    item = prepare_valid_work_item(root)
    launch = _decision_public_launch(item)
    assert launch.returncode == 0, (launch.stdout, launch.stderr)
    ledger = item / "agent-runs.jsonl"
    launch_bytes = ledger.read_bytes()
    rows = [json.loads(raw) for raw in launch_bytes.splitlines()]
    assert len(rows) == 1 and rows[0]["eventKind"] == "launch"
    owner, frozen = _independent_decision_fixture(root)
    settled = _decision_public_settlement(item)
    if settled.returncode != 0:
        assert ledger.read_bytes() == launch_bytes
        _assert_decision_public_custody(root, item, frozen)
    assert settled.returncode == 0, (settled.stdout, settled.stderr)
    assert "RESULT: PASS settle-launch" in settled.stdout
    _assert_decision_public_readback(root, item, owner, frozen)
    terminal_bytes = ledger.read_bytes()
    replay = _decision_public_settlement(item)
    assert replay.returncode == 0 and "already-settled" in replay.stdout
    assert ledger.read_bytes() == terminal_bytes
    conflict = _decision_public_settlement(item, result_id="decision-h1-conflicting-result")
    assert conflict.returncode != 0 and "WI-LEDGER-OPERATION-EFFECT" in conflict.stderr
    assert ledger.read_bytes() == terminal_bytes
    _assert_decision_public_custody(root, item, frozen)


def test_public_ledger_accepts_mixed_v0_h1_decision_cohort(tmp_path: Path):
    root = tmp_path / "repo"
    item = prepare_valid_work_item(root)
    owner, frozen = _independent_decision_fixture(root, mixed=True)
    launch = _decision_public_launch(item)
    if launch.returncode != 0:
        assert not (item / "agent-runs.jsonl").exists()
        _assert_decision_public_custody(root, item, frozen)
    assert launch.returncode == 0, (launch.stdout, launch.stderr)
    settled = _decision_public_settlement(item)
    assert settled.returncode == 0, (settled.stdout, settled.stderr)
    _assert_decision_public_readback(root, item, owner, frozen)
    for name in ("legacy-ledger-projection-manifests", "legacy-ledger-projections.jsonl", "legacy-ledger-projection-receipts"):
        assert not (root / "work-items" / name).exists()


@pytest.mark.parametrize("participant", ("manifest", "registry", "receipt"))
def test_public_ledger_independent_decision_cannot_mask_typed_partial(
    tmp_path: Path, participant: str
):
    root = tmp_path / "repo"
    item = prepare_valid_work_item(root)
    seeded = _decision_public_launch(item)
    assert seeded.returncode == 0, (seeded.stdout, seeded.stderr)
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes()
    owner, frozen = _independent_decision_fixture(root)
    partials = {
        "manifest": ("legacy-ledger-projection-manifests/partial.json", {"schemaVersion": 2, "policyDecision": owner._SEALED_PREFIX_POLICY}),
        "registry": ("legacy-ledger-projections.jsonl", {"schemaVersion": 2, "profileId": owner._SEALED_PREFIX_PROFILE}),
        "receipt": ("legacy-ledger-projection-receipts/partial-v2.json", {"schemaVersion": 2, "ledgerManifestPath": "work-items/legacy-ledger-projection-manifests/partial.json"}),
    }
    relative, payload = partials[participant]
    path = root / "work-items" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    frozen[path.relative_to(root).as_posix()] = path.read_bytes()
    appended = run_ledger(
        item, "append", "--run-id", "decision-h1-refused-extra-launch",
        "--role", "qa-engineer", "--execution-role", "internal",
        "--status", "running", "--gate", "none", "--scope", "lifecycle settlement",
        "--event-kind", "launch", "--started-at", "2026-09-12T10:01:00Z",
        "--updated-at", "2026-09-12T10:01:00Z",
    )
    assert appended.returncode != 0 and "WI-LEDGER-COMPAT-SET-TOPOLOGY" in appended.stderr
    assert ledger.read_bytes() == before
    _assert_decision_public_custody(root, item, frozen)
    settled = _decision_public_settlement(item)
    assert settled.returncode != 0 and "WI-LEDGER-COMPAT-SET-TOPOLOGY" in settled.stderr
    assert ledger.read_bytes() == before
    _assert_decision_public_custody(root, item, frozen)

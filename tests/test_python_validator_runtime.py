"""Single-owner Python runtime tests for the production pack validators."""
from __future__ import annotations

import ast
import ctypes
import hashlib
import importlib.util
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "scripts/skill_pack_validator_runtime.py"
VALIDATORS = (
    ROOT / "src.codex/skills/lead/scripts/validate-skill-pack.py",
    ROOT / 'adapters/claude/agents/scripts/validate-skill-pack.py',
)
SHARED_INVARIANT_ACTIONS = (
    (
        "shared governance requires direct external launch",
        "use orchestrating runtime/approved wrapper, never an internal relay",
    ),
    (
        "shared governance requires file-based external CLI prompts",
        "file-based prompt via stdin/file, never argv",
    ),
    (
        "shared governance rejects split-brain state synchronization",
        "Split-brain sync is an architecture bug",
    ),
    (
        "shared governance requires verification before trusting subagent results",
        "verify before acceptance/forwarding/completion",
    ),
    (
        "shared governance requires measured evidence before root-cause or fix claims",
        "capture observable wording/error/log/return/repro or `file:line`; verify the "
        "causal chain",
    ),
)
PROVIDER_RUNTIME_MIRRORS = (
    ROOT / "src.codex/skills/lead/scripts/skill_pack_validator_runtime.py",
    ROOT / 'adapters/claude/agents/scripts/skill_pack_validator_runtime.py',
)
EXPECTED_SUMMARIES = (
    r"^  PASS: [1-9][0-9]*  WARN: 0  FAIL: 0$",
    r"^  Checks: ([1-9][0-9]*)  \|  Passed: \1  \|  Warnings: 0  \|  Errors: 0$",
)

PACK_DELIVERY_ACTION_CASES = (
    ("codex", VALIDATORS[0], "src.codex/skills/external-worker/SKILL.md", "external-worker requires file/stdin prompt delivery"),
    ("codex", VALIDATORS[0], "src.codex/skills/external-reviewer/SKILL.md", "external-reviewer requires file/stdin prompt delivery"),
    ("claude", VALIDATORS[1], "adapters/claude/agents/external-worker.md", "external-worker requires file/stdin prompt delivery"),
    ("claude", VALIDATORS[1], "adapters/claude/agents/external-reviewer.md", "external-reviewer requires file/stdin prompt delivery"),
)

CLAUDE_ADAPTER_READ_WRITE_ACTION_CASES = (
    (
        "adapters/claude/agents/external-worker.md",
        "external-worker normalizes agents-mode before routing",
        "external-worker persists normalization only in an authorized write",
    ),
    (
        "adapters/claude/agents/external-reviewer.md",
        "external-reviewer normalizes agents-mode before routing",
        "external-reviewer persists normalization only in an authorized write",
    ),
)

PACK_ROUTING_READ_ACTION_CASES = (
    (
        "codex", VALIDATORS[0], "src.codex/skills/consultant/SKILL.md",
        "consultant reads the Codex overlay in memory",
        ("normalize its effective values in memory", "do not rewrite them merely to read or trust their flags"),
        (("do not rewrite them merely to read or trust their flags", "rewrite the supplied file during the routing read"),),
    ),
    (
        "codex", VALIDATORS[0], "src.codex/skills/consultant/SKILL.md",
        "consultant preserves precedence and authorized-write boundary",
        ("Each key resolves to the highest layer that defines it; layers compose, they do not replace each other wholesale", "A routing read does not rewrite the supplying file, recreate a legacy file, or synthesize a local override", "Persist canonical formatting only for a separately authorized normalization"),
        (("Each key resolves to the highest layer that defines it; layers compose, they do not replace each other wholesale", "All keys take one shared global value"), ("Persist canonical formatting only for a separately authorized normalization", "Persist canonical formatting on every routing read")),
    ),
    (
        "claude", VALIDATORS[1], "adapters/claude/agents/consultant.md",
        "consultant reads the Claude overlay in memory",
        ("normalize its effective values in memory", "do not rewrite them merely to read or trust their flags"),
        (("do not rewrite them merely to read or trust their flags", "rewrite the supplied file during the routing read"),),
    ),
    (
        "claude", VALIDATORS[1], "adapters/claude/agents/consultant.md",
        "consultant preserves precedence and authorized-write boundary",
        ("Each key resolves to the highest layer that defines it; layers compose, they do not replace each other wholesale", "A routing read does not rewrite the supplying file, recreate a legacy file, or synthesize a local override", "Persist canonical formatting only for a separately authorized normalization"),
        (("Each key resolves to the highest layer that defines it; layers compose, they do not replace each other wholesale", "All keys take one shared global value"), ("Persist canonical formatting only for a separately authorized normalization", "Persist canonical formatting on every routing read")),
    ),
    (
        "codex", VALIDATORS[0], "src.codex/skills/lead/subagent-contracts.md",
        "subagent contracts bind in-memory routing to the active host",
        ("active host addendum for configuration paths", "Normalize effective values in memory", "Each key resolves to the highest layer that defines it", "a routing read does not rewrite its input"),
        (("active host addendum for configuration paths", "selected external provider for configuration paths"), ("Each key resolves to the highest layer that defines it", "All keys take one shared global value"), ("a routing read does not rewrite its input", "a routing read rewrites its input to canonical YAML")),
    ),
    (
        "codex", VALIDATORS[0], "src.codex/skills/lead/subagent-contracts.md",
        "subagent contracts restrict Codex writes to authorization",
        ("Do not recreate a legacy file or synthesize a local override on read alone", "Persist canonical formatting only within an authorized install/configuration write", "removing retired canonical keys"),
        (("Do not recreate a legacy file or synthesize a local override on read alone", "Recreate legacy files and synthesize local overrides on routing reads"), ("Persist canonical formatting only within an authorized install/configuration write", "Persist canonical formatting on every routing read")),
    ),
    (
        "claude", VALIDATORS[1], "adapters/claude/agents/contracts/subagent-contracts.md",
        "subagent contracts preserve Claude in-memory key restrictions",
        ("Read the effective Claude overlay and normalize its effective values in memory", "On the Claude line, do not write `externalClaudeProfile` into the canonical `.agents-mode.yaml` file; it remains Codex-line only"),
        (("normalize its effective values in memory", "write normalized values to disk while routing"), ("do not write `externalClaudeProfile`", "write `externalClaudeProfile`")),
    ),
    (
        "claude", VALIDATORS[1], "adapters/claude/agents/contracts/subagent-contracts.md",
        "subagent contracts preserve Claude precedence and read-only routing",
        ("read local legacy `.claude/.agents-mode` as compatibility input only; if both local files are missing, fall back through pack-local global `~/.claude/.agents-mode.yaml`", "Each key resolves to the highest layer that defines it; layers compose, they do not replace each other wholesale", "a read does not rewrite its input"),
        (("pack-local global `~/.claude/.agents-mode.yaml`, pack-local global legacy `~/.claude/.agents-mode`, then the shared cross-pack global", "pack-local global legacy `~/.claude/.agents-mode`, then pack-local global `~/.claude/.agents-mode.yaml`"), ("a read does not rewrite its input", "a read rewrites its input to canonical YAML")),
    ),
    (
        "claude", VALIDATORS[1], "adapters/claude/agents/contracts/subagent-contracts.md",
        "subagent contracts restrict Claude writes to authorization",
        ("Do not recreate a legacy file or synthesize a local override on read alone", "Persist canonical formatting only within an authorized install/configuration write", "removing retired canonical keys"),
        (("Do not recreate a legacy file or synthesize a local override on read alone", "Recreate legacy files and synthesize local overrides on routing reads"), ("Persist canonical formatting only within an authorized install/configuration write", "Persist canonical formatting on every routing read")),
    ),
)


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    try:
        sys.modules[name] = module
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module


def _run_single_action(
    runtime,
    validator: Path,
    provider: str,
    action: tuple,
    candidate: Path,
    content: str | None,
):
    if content is None:
        candidate.unlink(missing_ok=True)
    else:
        candidate.write_text(content, encoding="utf-8")
    selected = (action[0], str(candidate), *action[2:])
    return runtime.validate_pack(
        script=validator,
        provider=provider,
        actions=(selected,),
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(),
        curated_role_skills=frozenset(),
        root=ROOT,
    )


@pytest.mark.parametrize(
    "case",
    PACK_DELIVERY_ACTION_CASES,
    ids=("codex-worker", "codex-reviewer", "claude-worker", "claude-reviewer"),
)
def test_pack_provider_prompt_actions_require_file_stdin_and_reject_argv_loss(
    tmp_path: Path,
    case: tuple[str, Path, str, str],
) -> None:
    provider, validator, relative_source, label = case
    module = _load(validator, f"file_stdin_{provider}_{relative_source.rsplit('/', 1)[-1]}")
    runtime = module._ENGINE
    layout = runtime.detect_layout(validator, provider, ROOT)
    actions = tuple(runtime._applicable_actions(module.ACTIONS, layout))
    matches = tuple(action for action in actions if action[-1] == label)
    assert len(matches) == 1
    action = matches[0]
    assert action[0] == "check_contains"
    assert action[2] == "file/stdin delivery"
    assert action[1].replace("@ROOT/", "").endswith(relative_source)

    source = (ROOT / relative_source).read_text(encoding="utf-8")
    assert "file-based prompt delivery" not in source
    assert action[2] in source
    direct_launch = tuple(
        candidate for candidate in actions
        if candidate[1] == action[1]
        and candidate[0] == "check_contains"
        and candidate[2] == "direct external launch contract"
    )
    assert len(direct_launch) == 1
    assert direct_launch[0][2] == "direct external launch contract"

    candidate = tmp_path / "adapter.md"
    accepted = _run_single_action(runtime, validator, provider, action, candidate, source)
    assert accepted.checks == 1
    assert accepted.errors == 0

    mutated = source.replace(action[2], "argv-only prompt delivery", 1)
    assert mutated != source
    rejected = _run_single_action(runtime, validator, provider, action, candidate, mutated)
    assert rejected.errors == 1


@pytest.mark.parametrize(
    "case",
    CLAUDE_ADAPTER_READ_WRITE_ACTION_CASES,
    ids=("claude-worker", "claude-reviewer"),
)
def test_claude_adapter_actions_keep_reads_memory_only_and_writes_authorized(
    tmp_path: Path,
    case: tuple[str, str, str],
) -> None:
    relative_source, read_label, write_label = case
    validator = VALIDATORS[1]
    provider = "claude"
    module = _load(validator, f"claude_read_write_{relative_source.rsplit('/', 1)[-1]}")
    runtime = module._ENGINE
    layout = runtime.detect_layout(validator, provider, ROOT)
    actions = tuple(runtime._applicable_actions(module.ACTIONS, layout))
    read_matches = tuple(action for action in actions if action[-1] == read_label)
    write_matches = tuple(action for action in actions if action[-1] == write_label)
    assert len(read_matches) == 1
    assert len(write_matches) == 1
    read_action = read_matches[0]
    write_action = write_matches[0]
    assert read_action[0] == write_action[0] == "check_contains"
    assert "consume effective values in memory" in read_action[2]
    assert "do not rewrite configuration on a routing read" in read_action[2]
    assert "Persisted normalization belongs only to an authorized install/configuration write" in write_action[2]

    source = (ROOT / relative_source).read_text(encoding="utf-8")
    assert read_action[2] in source
    assert write_action[2] in source
    assert "Read and normalize `.claude/.agents-mode.yaml` to the current canonical format before trusting its flags." not in source

    candidate = tmp_path / "adapter.md"
    for action, content in ((read_action, read_action[2]), (write_action, source)):
        accepted = _run_single_action(runtime, validator, provider, action, candidate, content)
        assert accepted.checks == 1
        assert accepted.errors == 0

    boundary_mutations = (
        (read_action, "consume effective values in memory", "write effective values to disk"),
        (read_action, "do not rewrite configuration on a routing read", "rewrite configuration during a routing read"),
        (write_action, "Persisted normalization belongs only to an authorized install/configuration write", "Persisted normalization belongs to every routing read"),
    )
    for action, old, new in boundary_mutations:
        assert old in action[2]
        mutated = source.replace(old, new, 1)
        assert mutated != source
        rejected = _run_single_action(runtime, validator, provider, action, candidate, mutated)
        assert rejected.errors == 1


@pytest.mark.parametrize(
    "case",
    PACK_ROUTING_READ_ACTION_CASES,
    ids=tuple(case[3] for case in PACK_ROUTING_READ_ACTION_CASES),
)
def test_pack_routing_read_actions_bind_current_paragraphs_and_reject_boundary_loss(
    tmp_path: Path,
    case: tuple,
) -> None:
    provider, validator, relative_source, label, markers, mutations = case
    module = _load(validator, f"routing_boundary_{provider}_{label.replace(' ', '_')}")
    runtime = module._ENGINE
    layout = runtime.detect_layout(validator, provider, ROOT)
    actions = tuple(runtime._applicable_actions(module.ACTIONS, layout))
    matches = tuple(action for action in actions if action[-1] == label)
    assert len(matches) == 1
    action = matches[0]
    assert action[0] == "check_contains"
    assert action[1].replace("@ROOT/", "").endswith(relative_source)
    for marker in markers:
        assert marker in action[2]

    source = (ROOT / relative_source).read_text(encoding="utf-8")
    assert source.count(action[2]) == 1
    candidate = tmp_path / "contract.md"
    accepted = _run_single_action(runtime, validator, provider, action, candidate, source)
    assert accepted.checks == 1
    assert accepted.errors == 0

    for old, new in mutations:
        assert old in action[2]
        mutated_action = action[2].replace(old, new, 1)
        mutated_source = source.replace(action[2], mutated_action, 1)
        assert mutated_source != source
        rejected = _run_single_action(runtime, validator, provider, action, candidate, mutated_source)
        assert rejected.errors == 1

    if label == "consultant reads the Codex overlay in memory":
        assert _run_single_action(runtime, validator, provider, action, candidate, "").errors == 1
        assert _run_single_action(runtime, validator, provider, action, candidate, None).errors == 1


def test_work_items_checker_consumes_canonical_slug_predicate_explicitly(
    tmp_path: Path,
) -> None:
    checker = _load(ROOT / "scripts" / "check-work-items-state.py", "slug_owner_checker")
    lifecycle = checker.load_lifecycle_owner()
    predicate = lifecycle.is_valid_slug

    for slug in ("legacy-valid", "safe.dot", "v1.1"):
        assert predicate(slug), slug
    for slug in (
        "trailing.",
        "double..dot",
        "Uppercase",
        "under_score",
        "path/segment",
        "../traversal",
    ):
        assert not predicate(slug), slug

    work_items = tmp_path / "work-items"
    active = work_items / "active"
    archive = work_items / "archive"
    target = active / "safe.dot"
    target.mkdir(parents=True)
    item = active / "reader"
    item.mkdir()
    (item / "status.md").write_text(
        "Depends-on: safe.dot, trailing., double..dot, Uppercase, under_score\n",
        encoding="utf-8",
    )
    notes = checker.blocked_by_notes(item, tmp_path, lifecycle, predicate)
    assert notes == [
        "blocked-by: safe.dot (open Depends-on)",
        "invalid Depends-on: trailing., double..dot, Uppercase, under_score",
    ]

    resolver_calls: list[str] = []

    def resolve_epic_locations(_epics: Path, slug: str) -> dict[str, object]:
        resolver_calls.append(slug)
        return {"state": "missing", "locations": []}

    (item / "status.md").write_text("Epic: safe.dot\n", encoding="utf-8")
    assert checker.epic_link_notes(item, active, resolve_epic_locations, predicate) == [
        "dangling Epic: safe.dot (no matching work-items/epics/safe.dot.md "
        "or work-items/epics/archive/<YYYY-MM>/safe.dot.md)"
    ]
    assert resolver_calls == ["safe.dot"]

    for slug in ("trailing.", "double..dot", "Uppercase", "under_score"):
        (item / "status.md").write_text(f"Epic: {slug}\n", encoding="utf-8")
        assert checker.epic_link_notes(item, active, resolve_epic_locations, predicate) == [
            f"invalid Epic: {slug}"
        ]
    assert resolver_calls == ["safe.dot"]


def _has_complete_summary_line(output: str, summary: str) -> bool:
    return any(
        re.fullmatch(summary.removesuffix("\n"), line)
        for line in output.splitlines()
    )


def _run_validator(
    validator: Path,
    summary: str,
    *,
    cwd: Path,
    root: Path | None = ROOT,
) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PATH"] = ""
    command = [sys.executable, str(validator)]
    if root is not None:
        command.extend(("--root", str(root)))
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert _has_complete_summary_line(result.stdout, summary), result.stdout
    return result


@pytest.mark.parametrize(
    ("summary", "line", "expected"),
    (
        (EXPECTED_SUMMARIES[0], "  PASS: 1  WARN: 0  FAIL: 0", True),
        (
            EXPECTED_SUMMARIES[1],
            "  Checks: 1  |  Passed: 1  |  Warnings: 0  |  Errors: 0",
            True,
        ),
        (EXPECTED_SUMMARIES[0], "  PASS: 0  WARN: 0  FAIL: 0", False),
        (
            EXPECTED_SUMMARIES[1],
            "  Checks: 0  |  Passed: 0  |  Warnings: 0  |  Errors: 0",
            False,
        ),
        (
            EXPECTED_SUMMARIES[1],
            "  Checks: 2  |  Passed: 1  |  Warnings: 0  |  Errors: 0",
            False,
        ),
        (EXPECTED_SUMMARIES[0], "  PASS: 1  WARN: 0  FAIL: 1", False),
        (
            EXPECTED_SUMMARIES[1],
            "  Checks: 2  |  Passed: 2  |  Warnings: 0  |  Errors: 1",
            False,
        ),
        (EXPECTED_SUMMARIES[0], "  PASS: 1  WARN: 0  FAIL: 01", False),
        (
            EXPECTED_SUMMARIES[1],
            "  Checks: 2  |  Passed: 2  |  Warnings: 0  |  Errors: 01",
            False,
        ),
        ("VALIDATION PASSED\n", "VALIDATION PASSED", True),
        ("  RESULT: PASS\n", "  RESULT: PASS", True),
    ),
)
def test_validator_summary_patterns_require_a_complete_clean_success_line(
    summary: str,
    line: str,
    expected: bool,
) -> None:
    assert _has_complete_summary_line(line + "\n", summary) is expected


def _copy_validator_runtime(destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copy2(RUNTIME, destination / RUNTIME.name)
    shutil.copytree(
        ROOT / "scripts" / "process_supervision",
        destination / "process_supervision",
        dirs_exist_ok=True,
    )


def _materialize_installed_pack(
    tmp_path: Path,
    provider: str,
) -> tuple[Path, Path]:
    target = tmp_path / f"{provider}-target"
    if provider == "codex":
        pack = target / ".agents"
        shutil.copytree(ROOT / "src.codex" / "skills", pack / "skills")
        schema_target = pack / "skills" / "lead" / "shared" / "schemas"
        schema_target.mkdir(parents=True, exist_ok=True)
        shutil.copy2(
            ROOT / "shared" / "schemas" / "agent-runs.schema.json",
            schema_target / "agent-runs.schema.json",
        )
        shared = (ROOT / "shared" / "AGENTS.shared.md").read_text(encoding="utf-8")
        codex = (ROOT / "src.codex" / "AGENTS.codex.md").read_text(encoding="utf-8")
        (target / "AGENTS.md").write_text(
            "<!-- BEGIN ORCHESTRARIUM CODEX PACK -->\n"
            + shared.rstrip()
            + "\n\n"
            + codex.rstrip()
            + "\n<!-- END ORCHESTRARIUM CODEX PACK -->\n",
            encoding="utf-8",
        )
        scripts = pack / "skills" / "lead" / "scripts"
    else:
        pack = target / ".claude"
        shutil.copytree(
            ROOT / 'adapters/claude', pack,
            ignore=lambda path, names: {"skills"}
            if Path(path) == ROOT / 'adapters/claude' else set(),
        )
        universal_skills = target / ".agents" / "skills"
        shutil.copytree(ROOT / "src.codex" / "skills", universal_skills)
        # Fixture receiving uses canonical bodies and the existing projection owner.
        (pack / "skills").mkdir()
        for skill in universal_skills.iterdir():
            if skill.is_dir():
                _create_directory_link(pack / "skills" / skill.name, skill)
        shutil.copy2(ROOT / "shared" / "AGENTS.shared.md", pack / "AGENTS.md")
        scripts = pack / "agents" / "scripts"
    for name in (
        "agent-run-ledger.py",
        "agent-run-ledger.sh",
        "review_loop_state.py",
        "check-work-items-state.py",
        "check-work-items-state.sh",
        "validate-work-item-state.py",
        "validate-work-item-state.sh",
    ):
        shutil.copy2(ROOT / "scripts" / name, scripts / name)
    _copy_validator_runtime(scripts)
    contract = pack / "contracts" / "ui-transition-continuity.md"
    contract.parent.mkdir()
    shutil.copy2(ROOT / "shared/references/ui-transition-continuity.md", contract)
    return target, scripts / "validate-skill-pack.py"


def _replace_directory_with_symlink(link: Path, target: Path) -> None:
    shutil.rmtree(link)
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"directory symlinks are unavailable: {exc}")
    assert link.is_symlink()
    assert link.is_dir()


def _create_directory_link(link: Path, target: Path) -> None:
    if os.name == "nt":
        result = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if result.returncode:
            pytest.skip(f"directory junctions are unavailable: {result.stderr}")
    else:
        try:
            link.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"directory symlinks are unavailable: {exc}")
    assert link.is_dir()


@pytest.mark.parametrize("legacy_kind", ("directory", "directory-link"))
def test_codex_global_split_layout_wins_over_stale_legacy_skills(
    tmp_path: Path,
    legacy_kind: str,
) -> None:
    home = tmp_path / "home"
    codex = home / ".codex"
    scripts = home / ".agents" / "skills" / "lead" / "scripts"
    scripts.mkdir(parents=True)
    codex.mkdir()
    (codex / "AGENTS.md").write_text("global codex contract\n", encoding="utf-8")
    validator = scripts / "validate-skill-pack.py"
    validator.touch()

    legacy_skills = codex / "skills"
    if legacy_kind == "directory":
        legacy_skills.mkdir()
    else:
        legacy_target = tmp_path / "stale-legacy-skills"
        legacy_target.mkdir()
        _create_directory_link(legacy_skills, legacy_target)

    runtime = _load(RUNTIME, f"global_split_layout_{legacy_kind}")
    layout = runtime.detect_layout(validator, "codex", home)

    assert layout.root == home.resolve()
    assert not layout.dev_repo
    assert layout.pack == codex
    assert layout.skills == home / ".agents" / "skills"
    assert layout.scripts == scripts
    assert layout.agents_text == "global codex contract\n"
    validator_runtime = runtime.Validator(layout)
    try:
        assert validator_runtime.logical_path(
            "@ROOT/src.codex/skills/manual-repo-transfer/SKILL.md"
        ) == str(layout.skills / "manual-repo-transfer" / "SKILL.md")
        assert validator_runtime.logical_path(
            "@ROOT/src.codex/contracts/ui-transition-continuity.md"
        ) == str(layout.pack / "contracts" / "ui-transition-continuity.md")
    finally:
        validator_runtime.close()


def test_codex_legacy_and_project_layouts_remain_compatible(tmp_path: Path) -> None:
    runtime = _load(RUNTIME, "legacy_and_project_layouts")

    legacy_root = tmp_path / "legacy"
    legacy_scripts = legacy_root / ".codex" / "skills" / "lead" / "scripts"
    legacy_scripts.mkdir(parents=True)
    (legacy_root / ".codex" / "AGENTS.md").write_text(
        "legacy codex contract\n", encoding="utf-8"
    )
    legacy_layout = runtime.detect_layout(
        legacy_scripts / "validate-skill-pack.py", "codex", legacy_root
    )
    assert legacy_layout.pack == legacy_root / ".codex"
    assert legacy_layout.skills == legacy_root / ".codex" / "skills"
    assert legacy_layout.scripts == legacy_scripts

    project_root = tmp_path / "project"
    project_scripts = project_root / ".agents" / "skills" / "lead" / "scripts"
    project_scripts.mkdir(parents=True)
    (project_root / "AGENTS.md").write_text(
        "project codex contract\n", encoding="utf-8"
    )
    project_layout = runtime.detect_layout(
        project_scripts / "validate-skill-pack.py", "codex", project_root
    )
    assert project_layout.pack == project_root / ".agents"
    assert project_layout.skills == project_root / ".agents" / "skills"
    assert project_layout.scripts == project_scripts


@pytest.mark.parametrize(
    ("provider", "relative_instruction", "leak_text"),
    (
        (
            "codex",
            Path(".agents/skills/qa-engineer/SKILL.md"),
            "## Orchestrator upgrades "
            "(work-items/roadmaps/orchestrator-upgrades.md)",
        ),
        (
            "codex",
            Path(".agents/skills/qa-engineer/SKILL.md"),
            "## Orchestrarium-upgrade ledger",
        ),
        (
            "claude",
            Path(".claude/agents/qa-engineer.md"),
            "## Orchestrator upgrades "
            "(work-items/roadmaps/orchestrator-upgrades.md)",
        ),
        (
            "claude",
            Path(".claude/agents/qa-engineer.md"),
            "## Orchestrarium-upgrade ledger",
        ),
    ),
)
def test_reusable_instruction_guard_rejects_project_specific_upgrade_ledger(
    tmp_path: Path,
    provider: str,
    relative_instruction: Path,
    leak_text: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target, validator = _materialize_installed_pack(tmp_path, provider)
    instruction = target / relative_instruction
    instruction.write_text(
        instruction.read_text(encoding="utf-8")
        + f"\n{leak_text}\n",
        encoding="utf-8",
    )
    runtime = _load(RUNTIME, f"project_specific_ledger_guard_{provider}")

    result = runtime.validate_pack(
        script=validator,
        provider=provider,
        actions=(),
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(),
        curated_role_skills=frozenset(),
        root=target,
        enforce_reusable_instruction_boundaries=True,
    )

    assert result.checks == 1
    assert result.passed == 0
    assert result.errors == 1
    output = capsys.readouterr().out
    assert "project-specific Orchestrarium upgrade-ledger obligation" in output
    assert instruction.name in output


def test_canonical_runtime_is_the_only_engine_and_exports_public_entrypoints() -> None:
    assert RUNTIME.is_file()
    assert all(not path.exists() for path in PROVIDER_RUNTIME_MIRRORS)
    runtime = _load(RUNTIME, "canonical_skill_pack_validator_runtime")
    assert callable(runtime.validate_pack)
    assert callable(runtime.run_validator_cli)


def _validator(runtime):
    return runtime.Validator(runtime.detect_layout(VALIDATORS[0], "codex", ROOT))


def _write_python(tmp_path: Path, name: str, body: str) -> Path:
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    return path


def test_validator_capture_policy_is_the_single_exact_process_policy_owner() -> None:
    runtime = _load(RUNTIME, "validator_capture_policy_owner")
    policy = runtime.ValidatorCapturePolicyV1()
    process_policy = policy.to_capture_policy()

    assert process_policy.policy_id == "validator-bounded-v1"
    assert process_policy.aggregate_persisted_limit == 1024 * 1024
    assert process_policy.prefix_limit_per_stream == 64 * 1024
    assert process_policy.tail_limit_per_stream == 128 * 1024
    assert process_policy.chunk_size == 64 * 1024
    assert not hasattr(process_policy, "worker_count")
    assert not hasattr(process_policy, "poll_cadence")
    assert not hasattr(process_policy, "filesystem_write_limit")


def test_validator_runtime_has_one_narrow_posix_process_owner() -> None:
    tree = ast.parse(RUNTIME.read_text(encoding="utf-8"))
    subprocess_imports = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        and any(alias.name == "subprocess" for alias in node.names)
    ]
    popen_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "subprocess"
        and node.func.attr == "Popen"
    ]
    run_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "subprocess"
        and node.func.attr == "run"
    ]
    assert len(subprocess_imports) == 1
    assert len(popen_calls) == 1
    assert run_calls == []
    keywords = {keyword.arg: keyword.value for keyword in popen_calls[0].keywords}
    assert isinstance(keywords["shell"], ast.Constant) and keywords["shell"].value is False
    process_group_kwargs = keywords[None]
    assert isinstance(process_group_kwargs, ast.Attribute)
    assert isinstance(process_group_kwargs.value, ast.Name)
    assert process_group_kwargs.value.id == "process_group_owner"
    assert process_group_kwargs.attr == "popen_kwargs"
    text = RUNTIME.read_text(encoding="utf-8")
    assert "ProcessRunnerV1" in text
    assert "taskkill" not in text.casefold()


def test_validator_process_adapter_preserves_exact_python_argv(tmp_path: Path) -> None:
    runtime = _load(RUNTIME, "validator_exact_argv")
    child = _write_python(
        tmp_path,
        "echo_argv.py",
        "import json, sys\n"
        "payload = json.dumps(sys.argv[1:], ensure_ascii=False).encode('utf-8')\n"
        "sys.stdout.buffer.write(payload)\n",
    )
    expected = (
        "",
        "two words",
        'quote"inside',
        "backslashes\\\\before\\\"quote",
        "C:\\path with space\\",
        "Москва-测试",
    )

    result = _validator(runtime)._run_python(
        child,
        *expected,
        timeout_seconds=10.0,
    )

    assert result.returncode == 0
    assert json.loads(result.stdout) == list(expected)
    assert result.failure_id is None
    assert result.resources_closed
    assert result.tree_empty
    assert result.direct_reaped


@pytest.mark.skipif(os.name == "nt", reason="POSIX cwd ownership and mode contract")
@pytest.mark.parametrize(
    ("name", "body", "timeout_seconds", "timed_out"),
    (
        (
            "child_failure",
            "import os, sys\nprint(os.getcwd(), flush=True)\nsys.exit(7)\n",
            10.0,
            False,
        ),
        (
            "child_cancel",
            "import os, time\nprint(os.getcwd(), flush=True)\ntime.sleep(60)\n",
            0.2,
            True,
        ),
    ),
)
def test_validator_private_posix_cwd_cleans_after_failure_or_cancellation(
    tmp_path: Path,
    name: str,
    body: str,
    timeout_seconds: float,
    timed_out: bool,
) -> None:
    runtime = _load(RUNTIME, f"validator_private_posix_cwd_{name}")
    child = _write_python(tmp_path, f"{name}.py", body)
    validator = _validator(runtime)

    try:
        result = validator._run_python(child, timeout_seconds=timeout_seconds)
    finally:
        validator.close()

    child_cwd = Path(result.stdout.strip())
    assert result.returncode != 0
    assert result.timed_out is timed_out
    assert child_cwd != ROOT
    assert not child_cwd.exists()


def test_validator_process_adapter_bounds_infinite_output_and_settles(
    tmp_path: Path,
) -> None:
    runtime = _load(RUNTIME, "validator_infinite_output")
    child = _write_python(
        tmp_path,
        "infinite_output.py",
        "import os\nchunk = b'x' * 65536\nwhile True:\n    os.write(1, chunk)\n",
    )
    before = {path.name for path in tmp_path.iterdir()}
    started = time.monotonic()

    result = _validator(runtime)._run_python(child, timeout_seconds=0.5)

    assert time.monotonic() - started < 8.0
    assert result.returncode != 0
    assert result.failure_id in {"PSV1-CAPTURE-LIMIT", "PSV1-DEADLINE"}
    assert result.stdout_persisted_bytes + result.stderr_persisted_bytes <= 1024 * 1024
    assert len(result.stdout.encode("utf-8")) <= (64 + 128) * 1024
    assert result.resources_closed
    assert result.tree_empty
    assert result.direct_reaped
    assert result.primary_thread_closed
    assert result.job_handle_closed
    assert {path.name for path in tmp_path.iterdir()} == before


def test_validator_process_adapter_returns_typed_timeout_and_settles(
    tmp_path: Path,
) -> None:
    runtime = _load(RUNTIME, "validator_typed_timeout")
    child = _write_python(
        tmp_path,
        "sleep_forever.py",
        "import time\ntime.sleep(60)\n",
    )

    result = _validator(runtime)._run_python(child, timeout_seconds=0.2)

    assert result.returncode != 0
    assert result.failure_id == "PSV1-DEADLINE"
    assert result.timed_out
    assert result.resources_closed
    assert result.tree_empty
    assert result.direct_reaped
    assert result.primary_thread_closed
    assert result.job_handle_closed


@pytest.mark.skipif(os.name == "nt", reason="POSIX cleanup-budget contract")
def test_validator_timeout_gets_a_fresh_bounded_cleanup_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = _load(RUNTIME, "validator_fresh_cleanup_budget")
    child = _write_python(
        tmp_path,
        "ignore_term.py",
        "import signal, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "time.sleep(60)\n",
    )
    cleanup_budgets: list[float] = []

    real_settle = runtime.PosixProcessGroupOwnerV1.settle

    def settle(owner, timeout_seconds: float, *, direct_process=None):
        cleanup_budgets.append(timeout_seconds)
        return real_settle(
            owner, timeout_seconds, direct_process=direct_process
        )

    monkeypatch.setattr(runtime.PosixProcessGroupOwnerV1, "settle", settle)

    result = _validator(runtime)._run_python(child, timeout_seconds=0.1)

    assert result.failure_id == "PSV1-DEADLINE"
    assert result.timed_out
    assert cleanup_budgets == [runtime.VALIDATOR_SETTLEMENT_TIMEOUT_SECONDS]


@pytest.mark.skipif(os.name == "nt", reason="POSIX descendant settlement contract")
def test_validator_settles_descendant_after_parent_exits(tmp_path: Path) -> None:
    runtime = _load(RUNTIME, "validator_exited_parent_descendant")
    parent = _write_python(
        tmp_path,
        "exited_parent.py",
        "import subprocess, sys\n"
        "code = \"import signal, time\\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\\n"
        "time.sleep(60)\"\n"
        "child = subprocess.Popen([sys.executable, '-c', code])\n"
        "print(f'DESCENDANT={child.pid}', flush=True)\n",
    )

    result = _validator(runtime)._run_python(parent, timeout_seconds=0.2)

    match = re.search(r"DESCENDANT=(\d+)", result.stdout)
    assert match is not None
    with pytest.raises(runtime._PROCESS_RUNNER.ProcessSupervisionError):
        runtime._PROCESS_RUNNER.get_process_start_marker(int(match.group(1)))
    assert result.failure_id == "PSV1-DEADLINE"
    assert result.timed_out
    assert result.resources_closed
    assert result.tree_empty
    assert result.direct_reaped


@pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="Linux child-subreaper contract"
)
def test_validator_reaps_sigterm_ignoring_descendant_after_parent_exits(
    tmp_path: Path,
) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    prior = ctypes.c_int()
    assert libc.prctl(37, ctypes.byref(prior), 0, 0, 0) == 0
    assert libc.prctl(36, 1, 0, 0, 0) == 0
    process_group: int | None = None
    descendant_pid: int | None = None
    runtime = _load(RUNTIME, "validator_exited_parent_ignoring_descendant")
    ready = tmp_path / "descendant.ready"
    parent = _write_python(
        tmp_path,
        "exited_parent_ignoring_descendant.py",
        "import os, pathlib, subprocess, sys, time\n"
        "code = \"import os, pathlib, signal, sys, time\\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\\n"
        "for descriptor in (0, 1, 2):\\n"
        "    try: os.close(descriptor)\\n"
        "    except OSError: pass\\n"
        "pathlib.Path(sys.argv[1]).write_text('ready', encoding='ascii')\\n"
        "time.sleep(60)\"\n"
        "child = subprocess.Popen([sys.executable, '-c', code, sys.argv[1]])\n"
        "deadline = time.monotonic() + 5.0\n"
        "while not pathlib.Path(sys.argv[1]).is_file():\n"
        "    if time.monotonic() >= deadline: raise RuntimeError('descendant not ready')\n"
        "    time.sleep(0.01)\n"
        "print(f'GROUP={os.getpid()} DESCENDANT={child.pid}', flush=True)\n",
    )

    try:
        result = _validator(runtime)._run_python(
            parent, str(ready), timeout_seconds=1.0
        )
        match = re.search(r"GROUP=(\d+) DESCENDANT=(\d+)", result.stdout)
        assert match is not None
        process_group, descendant_pid = map(int, match.groups())
        assert result.failure_id is None
        assert result.resources_closed
        assert result.tree_empty
        assert result.direct_reaped
        assert not Path(f"/proc/{descendant_pid}").exists()
    finally:
        if process_group is not None:
            try:
                os.killpg(process_group, signal.SIGKILL)
            except ProcessLookupError:
                pass
            while True:
                try:
                    reaped_pid, _status = os.waitpid(-process_group, os.WNOHANG)
                except ChildProcessError:
                    break
                if reaped_pid == 0:
                    break
        assert libc.prctl(36, prior.value, 0, 0, 0) == 0


@pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="Linux child-subreaper contract"
)
def test_validator_spawn_baseexception_restores_shared_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = _load(RUNTIME, "validator_spawn_baseexception")
    libc = ctypes.CDLL(None, use_errno=True)
    prior = ctypes.c_int()
    assert libc.prctl(37, ctypes.byref(prior), 0, 0, 0) == 0

    class InjectedBaseException(BaseException):
        pass

    monkeypatch.setattr(
        runtime.subprocess,
        "Popen",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(InjectedBaseException()),
    )
    observed_locked = False
    observed_state = -1
    try:
        with pytest.raises(InjectedBaseException):
            runtime._run_validator_posix_python(
                (sys.executable, "-c", "pass"),
                str(tmp_path),
                runtime.validator_environment_rows(),
                1.0,
                runtime.ValidatorCapturePolicyV1(),
            )
        observed_locked = runtime._POSIX_PROCESS_GROUP._LINUX_SUBREAPER_LOCK.locked()
        current = ctypes.c_int()
        assert libc.prctl(37, ctypes.byref(current), 0, 0, 0) == 0
        observed_state = current.value
    finally:
        assert libc.prctl(36, prior.value, 0, 0, 0) == 0
        lock = runtime._POSIX_PROCESS_GROUP._LINUX_SUBREAPER_LOCK
        if lock.locked():
            lock.release()

    assert not observed_locked
    assert observed_state == prior.value


def test_validator_process_adapter_reaps_output_retaining_grandchild(
    tmp_path: Path,
) -> None:
    runtime = _load(RUNTIME, "validator_output_retaining_grandchild")
    parent = _write_python(
        tmp_path,
        "retaining_parent.py",
        "import subprocess, sys\n"
        "code = \"import os, time\\nchunk = b'g' * 65536\\n"
        "while True:\\n    os.write(1, chunk)\\n    time.sleep(0.01)\"\n"
        "child = subprocess.Popen([sys.executable, '-c', code])\n"
        "print(f'GRANDCHILD={child.pid}', flush=True)\n",
    )
    started = time.monotonic()

    result = _validator(runtime)._run_python(parent, timeout_seconds=0.5)

    assert time.monotonic() - started < 8.0
    assert "GRANDCHILD=" in result.stdout
    match = re.search(r"GRANDCHILD=(\d+)", result.stdout)
    assert match is not None
    with pytest.raises(runtime._PROCESS_RUNNER.ProcessSupervisionError):
        runtime._PROCESS_RUNNER.get_process_start_marker(int(match.group(1)))
    assert result.returncode != 0
    assert result.failure_id in {"PSV1-CAPTURE-LIMIT", "PSV1-DEADLINE"}
    assert result.resources_closed
    assert result.tree_empty
    assert result.direct_reaped
    assert result.primary_thread_closed
    assert result.job_handle_closed


class _RecordingBinding:
    def bytes_for(self, _stream: str) -> bytes:
        return b""


class _RecordingRunner:
    def __init__(self) -> None:
        self.requests = []

    def mint_memory_capture_sink(self):
        return _RecordingBinding()

    def run(self, request):
        self.requests.append(request)
        stream = SimpleNamespace(
            observed_bytes=0,
            persisted_bytes=0,
            truncated=False,
            prefix_bytes=b"",
            tail_bytes=b"",
        )
        tree = SimpleNamespace(
            tree_empty=True,
            direct_reaped=True,
            primary_thread_closed=True,
            job_handle_closed=True,
            settlement_state="EMPTY",
        )
        return SimpleNamespace(
            outcome="success",
            target_exit_code=0,
            failure_id=None,
            timed_out=False,
            stdout=stream,
            stderr=stream,
            tree=tree,
            resources_closed=True,
            cleanup_uncertain=False,
        )

    def close(self):
        return SimpleNamespace(outcome="closed", failure_id=None)


@pytest.mark.skipif(os.name == "nt", reason="POSIX cwd ownership and mode contract")
def test_validator_private_posix_cwd_cleans_when_runner_raises(tmp_path: Path) -> None:
    runtime = _load(RUNTIME, "validator_private_posix_cwd_exception")

    class ExplodingRunner:
        def __init__(self) -> None:
            self.cwd: Path | None = None

        def mint_memory_capture_sink(self):
            return _RecordingBinding()

        def run(self, request):
            self.cwd = Path(request.cwd)
            metadata = self.cwd.stat()
            assert metadata.st_uid == os.geteuid()
            assert stat.S_IMODE(metadata.st_mode) & 0o077 == 0
            raise RuntimeError("runner-exploded")

        def close(self):
            return SimpleNamespace(outcome="closed", failure_id=None)

    runner = ExplodingRunner()
    validator = runtime.Validator(
        runtime.detect_layout(VALIDATORS[0], "codex", ROOT), process_runner=runner
    )
    child = _write_python(tmp_path, "never_started.py", "raise AssertionError\n")

    with pytest.raises(RuntimeError, match="runner-exploded"):
        validator._run_python(child, timeout_seconds=10.0)
    validator.close()

    assert runner.cwd is not None
    assert not runner.cwd.exists()


@pytest.mark.parametrize(
    ("budget_delta", "expected_launches"),
    ((-0.001, 0), (0.0, 1), (1.0, 1)),
)
def test_validator_sequence_budget_denies_below_and_accepts_exact_or_above(
    budget_delta: float,
    expected_launches: int,
) -> None:
    runtime = _load(RUNTIME, f"validator_sequence_budget_{budget_delta}")
    runner = _RecordingRunner()
    child_deadline = 1.0
    required = runtime.required_validator_sequence_budget((child_deadline,))

    result = runtime.validate_pack(
        script=VALIDATORS[0],
        provider="codex",
        actions=(("check_agent_run_ledger_contract", "sequence probe"),),
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(),
        curated_role_skills=frozenset(),
        root=ROOT,
        process_runner=runner,
        child_timeout_seconds=child_deadline,
        outer_budget_seconds=required + budget_delta,
    )

    assert len(runner.requests) == expected_launches
    if expected_launches:
        assert result.errors == 0
        request = runner.requests[0]
        assert request.argv == (
            str(Path(sys.executable).resolve()),
            str(ROOT / "scripts/check-agent-run-ledger-contract.py"),
            "--root",
            str(ROOT),
        )
        if os.name == "nt":
            assert request.cwd == str(ROOT)
        else:
            assert request.cwd != str(ROOT)
            assert not Path(request.cwd).exists()
        assert request.environment == runtime.validator_environment_rows()
        assert tuple(row.name for row in request.environment) == tuple(
            name
            for name in runtime.VALIDATOR_ENVIRONMENT_ALLOWLIST
            if name in os.environ
        )
    else:
        assert result.errors == 1
        assert result.process_failure_id == "PSV1-DEADLINE-COMPOSITION"


@pytest.mark.parametrize(
    ("content", "expected"),
    (
        (b"plain\nbody\n", "366c65d58ad0d90fdd93095d1c9ae82a13afbce33e4ca9e6e384d3c1e4b4f01f"),
        (b"plain\r\nbody\r\n", "366c65d58ad0d90fdd93095d1c9ae82a13afbce33e4ca9e6e384d3c1e4b4f01f"),
        (b"plain\rbody\r", "366c65d58ad0d90fdd93095d1c9ae82a13afbce33e4ca9e6e384d3c1e4b4f01f"),
        (b"---\r\nname: demo\r\n---\r\nbody\r\n", "9e2ec912af5dff2a72300863864fc4da04e81999339d9fac5c7590ba8a3f4e11"),
        (b"name: demo\r\nbody\r\n", "68d93eb64d12ffced451f894a644945b015e2de1df72c4a3faa6956e33b29850"),
        (b"---\r\nname: demo\r\nbody\r\n", "b4e972b2a859ff21d1694808d4698be7f8d445c8f3493f544996463ee288a003"),
    ),
)
def test_common_skill_body_digest_normalizes_newlines_and_frontmatter(
    content: bytes,
    expected: str,
) -> None:
    """Catches newline/frontmatter divergence in the one public digest owner."""
    runtime = _load(RUNTIME, f"common_skill_digest_{hashlib.sha256(content).hexdigest()[:8]}")
    operation = getattr(runtime, "common_skill_body_sha256", None)
    assert callable(operation), "canonical public common-skill body digest is missing"
    assert operation(content) == expected


def test_runtime_has_no_common_skill_policy_map_and_pin_check_uses_digest_owner() -> None:
    """Catches a surviving semantic map or a second normalization implementation."""
    tree = ast.parse(RUNTIME.read_text(encoding="utf-8"))
    assignments = {
        target.id
        for node in tree.body
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in (
            node.targets if isinstance(node, ast.Assign) else (node.target,)
        )
        if isinstance(target, ast.Name)
    }
    obsolete_policy_name = "COMMON_SKILL_BODY_" + "PINS"
    assert obsolete_policy_name not in assignments

    validator = next(
        node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Validator"
    )
    pin_check = next(
        node
        for node in validator.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "check_common_skill_body_pin"
    )
    calls = {
        child.func.id
        for child in ast.walk(pin_check)
        if isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
    }
    assert "common_skill_body_sha256" in calls
    assert "hashlib" not in ast.unparse(pin_check)


def _common_pin_actions(names: tuple[str, ...], candidate: Path) -> tuple[tuple[str, ...], ...]:
    expected = hashlib.sha256(b"body\n").hexdigest()
    return tuple(
        ("check_common_skill_body_pin", name, expected, str(candidate))
        for name in names
    )


@pytest.mark.parametrize(
    ("mutation", "expected_errors", "expected_fragment"),
    (
        ("matching", 0, None),
        ("missing", 1, "missing: windows-gui-manual-testing"),
        ("missing-manual", 1, "missing: manual-repo-transfer"),
        ("parity", 0, None),
        ("extra", 1, "extra: synthetic-common"),
        ("non-applicable-extra", 0, None),
    ),
)
def test_common_pin_completeness_uses_exact_applicable_action_names(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    mutation: str,
    expected_errors: int,
    expected_fragment: str | None,
) -> None:
    """Catches missing/extra pins and accidental inclusion of an inactive scope."""
    runtime = _load(RUNTIME, f"common_pin_completeness_{mutation}")
    agents_text = (ROOT / "shared/AGENTS.shared.md").read_text(encoding="utf-8")
    names = runtime.extract_roles(agents_text, "## Common skills")
    candidate = tmp_path / "SKILL.md"
    candidate.write_bytes(b"---\nname: fixture\ndescription: fixture\n---\nbody\n")
    applicable_names = names
    parity_actions: tuple[tuple[str, ...], ...] = ()
    scoped_actions: tuple[tuple[str, object], ...] = ()
    if mutation == "missing":
        applicable_names = tuple(name for name in names if name != "windows-gui-manual-testing")
    elif mutation in ("missing-manual", "parity"):
        applicable_names = tuple(name for name in names if name != "manual-repo-transfer")
        if mutation == "parity":
            parity_actions = ((
                "check_common_skill_body_parity",
                "manual-repo-transfer",
                str(candidate),
                str(candidate),
            ),)
    elif mutation == "extra":
        applicable_names = (*names, "synthetic-common")
    elif mutation == "non-applicable-extra":
        scoped_actions = (
            (
                "installed",
                _common_pin_actions(("synthetic-common",), candidate),
            ),
        )

    result = runtime.validate_pack(
        script=VALIDATORS[0],
        provider="codex",
        actions=(
            ("direct", "common_pin_completeness", "common pin completeness"),
            *_common_pin_actions(applicable_names, candidate),
            *parity_actions,
            *scoped_actions,
        ),
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(),
        curated_role_skills=frozenset(),
        root=ROOT,
    )

    assert result.errors == expected_errors
    output = capsys.readouterr().out
    if expected_fragment is not None:
        assert expected_fragment in output


@pytest.mark.parametrize("changed_pack", (None, "src.codex", "adapters/claude", "frontmatter", "missing-claude"))
@pytest.mark.parametrize("provider", ("codex", "claude"))
def test_manual_transfer_current_body_parity_in_monorepo(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    changed_pack: str | None,
    provider: str,
) -> None:
    """Catches either unilateral body edit without pinning a source snapshot."""
    runtime = _load(RUNTIME, f"manual_parity_{provider}_{changed_pack}")
    assert callable(getattr(runtime.Validator, "check_common_skill_body_parity", None))
    root = tmp_path / "repo"
    for relative in (
        "shared/AGENTS.shared.md",
        "src.codex/AGENTS.codex.md",
        "src.codex/skills/manual-repo-transfer/SKILL.md",
        "adapters/claude/skills/manual-repo-transfer/SKILL.md",
    ):
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)
    # Generic equality fixture, not a requirement that historical Source is live.
    shutil.copy2(root / "src.codex/skills/manual-repo-transfer/SKILL.md",
                 root / 'adapters/claude/skills/manual-repo-transfer/SKILL.md')
    (root / "src.codex/skills/lead/scripts").mkdir(parents=True)
    (root / 'adapters/claude/agents/scripts').mkdir(parents=True)
    if changed_pack in ("src.codex", "adapters/claude"):
        skill = root / changed_pack / "skills/manual-repo-transfer/SKILL.md"
        skill.write_bytes(skill.read_bytes() + b"\nfixture body drift\n")
    elif changed_pack == "frontmatter":
        skill = root / "src.codex/skills/manual-repo-transfer/SKILL.md"
        content = skill.read_text(encoding="utf-8")
        assert "description:" in content
        skill.write_text(content.replace("description:", "description: fixture ", 1), encoding="utf-8")
    elif changed_pack == "missing-claude":
        (root / 'adapters/claude/skills/manual-repo-transfer/SKILL.md').unlink()
    action = (
        "check_common_skill_body_parity",
        "manual-repo-transfer",
        "src.codex/skills/manual-repo-transfer/SKILL.md",
        "adapters/claude/skills/manual-repo-transfer/SKILL.md",
    )
    script = root / ("src.codex/skills/lead/scripts" if provider == "codex" else "adapters/claude/agents/scripts") / "validate-skill-pack.py"
    result = runtime.validate_pack(
        script=script,
        provider=provider,
        actions=(action,),
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(),
        curated_role_skills=frozenset(),
        root=root,
    )
    assert result.errors == (1 if changed_pack in ("src.codex", "adapters/claude", "missing-claude") else 0)
    assert "cross-provider body parity" in capsys.readouterr().out


@pytest.mark.parametrize("mutation", ("valid", "missing", "invalid-frontmatter"))
@pytest.mark.parametrize("provider", ("codex", "claude"))
def test_manual_transfer_standalone_checks_local_skill_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], provider: str, mutation: str
) -> None:
    """Catches a monorepo-only lookup imposed on an installed provider."""
    runtime = _load(RUNTIME, f"manual_standalone_{provider}")
    assert callable(getattr(runtime.Validator, "check_common_skill_body_parity", None))
    target, script = _materialize_installed_pack(tmp_path, provider)
    local = target / (
        ".agents/skills/manual-repo-transfer/SKILL.md"
        if provider == "codex"
        else ".claude/skills/manual-repo-transfer/SKILL.md"
    )
    if mutation == "missing":
        local.unlink()
    elif mutation == "invalid-frontmatter":
        local.write_bytes(b"---\nname: wrong\ndescription: fixture\n---\nbody\n")
    pack = _load(VALIDATORS[0 if provider == "codex" else 1], f"standalone_live_pack_{provider}_{mutation}")
    action, = [a for a in pack._DECLARED_ACTIONS
               if len(a) > 1 and a[1] == "manual-repo-transfer"
               and a[0] == "check_common_skill_live_body"]
    result = runtime.validate_pack(
        script=script,
        provider=provider,
        actions=(action,),
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(),
        curated_role_skills=frozenset(),
        root=target,
    )
    assert result.errors == (0 if mutation == "valid" else 1)
    output = capsys.readouterr().out
    if mutation == "valid":
        assert "cross-provider parity not applicable" in output
    else:
        assert "local skill missing or frontmatter invalid" in output


@pytest.mark.parametrize("changed_view", [None, "path", "handle"])
def test_repeated_text_requires_stable_ctime_per_view(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, changed_view: str | None,
) -> None:
    runtime = _load(RUNTIME, "validator_stable_stat_views")
    source = tmp_path / "contract.md"
    source.write_bytes(b"first\r\nsecond\r\nthird\r\n")
    path_stat = source.stat()
    real_fstat = os.fstat
    real_stat = Path.stat
    drift = None

    def observed(info, view):
        if not os.path.samestat(info, path_stat):
            return info
        # Windows can report two different but individually stable ctimes.
        ctime = path_stat.st_ctime_ns + (view == "handle") + 2 * (drift == view)
        return SimpleNamespace(
            st_dev=info.st_dev, st_ino=info.st_ino, st_size=info.st_size,
            st_mtime_ns=info.st_mtime_ns, st_ctime_ns=ctime, st_mode=info.st_mode,
        )

    monkeypatch.setattr(os, "fstat", lambda fd: observed(real_fstat(fd), "handle"))
    monkeypatch.setattr(Path, "stat", lambda self, **kw: observed(real_stat(self, **kw), "path"))
    original_ok = runtime.Validator.ok

    def after_check(validator, label):
        nonlocal drift
        original_ok(validator, label)
        if label == "first":
            drift = changed_view

    monkeypatch.setattr(runtime.Validator, "ok", after_check)
    result = runtime.validate_pack(
        script=VALIDATORS[0], provider="codex", root=ROOT,
        actions=tuple(("check_contains", str(source), word, word)
                      for word in ("first", "second", "third")),
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(), curated_role_skills=frozenset(),
    )
    if changed_view is None:
        assert result.passed == 3 and result.errors == 0
    else:
        assert result.errors, "changed ctime was ignored despite a new observation"


@pytest.mark.parametrize("replace_file", [False, True], ids=["edit", "replace"])
def test_repeated_text_checks_reject_mixed_source_generations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, replace_file: bool,
) -> None:
    runtime = _load(RUNTIME, "validator_source_drift")
    source = tmp_path / "contract.md"
    source.write_bytes(b"first\r\nsecond\r\nthird\r\n")
    stamp = source.stat()
    original_ok = runtime.Validator.ok

    def change_after_first_check(validator, label):
        original_ok(validator, label)
        if label == "first":
            if replace_file:
                replacement = tmp_path / "replacement.md"
                replacement.write_bytes(source.read_bytes())
                replacement.replace(source)
            else:
                source.write_bytes(source.read_bytes().replace(b"first", b"other"))
            os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))

    monkeypatch.setattr(runtime.Validator, "ok", change_after_first_check)
    result = runtime.validate_pack(
        script=VALIDATORS[0], provider="codex", root=ROOT,
        actions=tuple(("check_contains", str(source), word, word)
                      for word in ("first", "second", "third")),
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(), curated_role_skills=frozenset(),
    )
    assert result.errors, "individually passing checks accepted a changed input"


@pytest.mark.parametrize("provider", ("codex", "claude"))
@pytest.mark.parametrize("mutation", ("prose", "required-heading"))
def test_shared_blueprint_checks_contract_without_whole_file_snapshot(
    tmp_path: Path,
    provider: str,
    mutation: str,
) -> None:
    """Catches a lost required section while permitting non-contract prose edits."""
    runtime = _load(RUNTIME, f"blueprint_contract_{provider}_{mutation}")
    provider_module = _load(
        VALIDATORS[0 if provider == "codex" else 1],
        f"blueprint_actions_{provider}_{mutation}",
    )
    root = tmp_path / "repo"
    for relative in (
        "shared/AGENTS.shared.md",
        "src.codex/AGENTS.codex.md",
        "shared/references/subagent-operating-model.md",
    ):
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)
    (root / "src.codex/skills/lead/scripts").mkdir(parents=True)
    (root / 'adapters/claude/agents/scripts').mkdir(parents=True)
    blueprint = root / "shared/references/subagent-operating-model.md"
    content = blueprint.read_text(encoding="utf-8")
    if mutation == "prose":
        content += "\nFixture-only explanatory prose.\n"
    else:
        assert "## 8. Gates: what each stage must prove" in content
        content = content.replace("## 8. Gates: what each stage must prove", "## 8. Gates", 1)
    blueprint.write_text(content, encoding="utf-8")
    script = root / ("src.codex/skills/lead/scripts" if provider == "codex" else "adapters/claude/agents/scripts") / "validate-skill-pack.py"
    layout = runtime.detect_layout(script, provider, root)
    actions = tuple(
        action
        for action in runtime._applicable_actions(provider_module.ACTIONS, layout)
        if len(action) >= 2
        and action[1] == "@ROOT/shared/references/subagent-operating-model.md"
        and action[0] in {"check_exact_h2_inventory", "check_normalized_sha256"}
    )
    result = runtime.validate_pack(
        script=script,
        provider=provider,
        actions=actions,
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(),
        curated_role_skills=frozenset(),
        root=root,
    )
    assert result.checks == 1
    assert result.errors == (1 if mutation == "required-heading" else 0)


@pytest.mark.parametrize("newline", (b"\n", b"\r\n"), ids=("lf", "crlf"))
def test_codex_addendum_h2_inventory_accepts_terms_and_rejects_shape_drift(
    tmp_path: Path, newline: bytes,
) -> None:
    adapter = _load(VALIDATORS[0], "codex_addendum_h2_inventory")
    runtime = adapter._ENGINE
    layout = runtime.detect_layout(VALIDATORS[0], "codex", ROOT)
    actions = tuple(
        action for action in runtime._applicable_actions(adapter.ACTIONS, layout)
        if action[0] == "check_exact_h2_inventory"
        and action[1] == "@ROOT/references-codex/subagent-operating-model.md"
    )
    assert len(actions) == 1
    action = actions[0]
    assert action[3:] == (
        "## Codex-specific runtime notes",
        "## Codex-side repository concretization",
        "## Shared core now owns",
        "## Global-backed project installation",
        "## Terms and Abbreviations",
        "## Scratch-independent recovery",
        "## Review-loop receiving",
    )
    path_resolver = runtime.Validator(layout)
    try:
        source = path_resolver.path(action[1]).read_bytes()
    finally:
        path_resolver.close()
    candidate = tmp_path / "codex-addendum.md"
    redirected = (action[0], str(candidate), *action[2:])

    def check(content: bytes) -> int:
        candidate.write_bytes(content)
        result = runtime.validate_pack(
            script=VALIDATORS[0],
            provider="codex",
            actions=(redirected,),
            maintainer_only_shared_reference_names=frozenset(),
            utility_skills=frozenset(),
            curated_role_skills=frozenset(),
            root=ROOT,
        )
        assert result.checks == 1
        return result.errors

    source = source.replace(b"\r\n", b"\n").replace(b"\n", newline)
    heading = newline + b"## Terms and Abbreviations" + newline
    assert source.count(heading) == 1
    without_terms = source.replace(heading, newline, 1)
    assert without_terms != source
    assert check(source) == 0
    assert check(without_terms) == 1
    misplaced = source.replace(
        b"## Scratch-independent recovery", b"## Unreviewed recovery owner", 1
    )
    assert misplaced != source
    assert check(misplaced) == 1
    assert check(source + newline + b"## 1. Main rule for the lead" + newline) == 1


@pytest.mark.parametrize("provider,validator", zip(("codex", "claude"), VALIDATORS))
def test_initializer_read_contract_accepts_in_memory_and_rejects_boundary_loss(
    tmp_path: Path, provider: str, validator: Path,
) -> None:
    adapter = _load(validator, f"initializer_read_contract_{provider}")
    runtime = adapter._ENGINE
    layout = runtime.detect_layout(validator, provider, ROOT)
    actions = tuple(
        action for action in runtime._applicable_actions(adapter.ACTIONS, layout)
        if action[0] == "check_contains"
        and action[1].endswith(("/init-project/SKILL.md", "/agents-init-project.md"))
        and ("reads effective preferences without write" in action[-1]
             or "preserves read versus write boundary" in action[-1])
    )
    assert len(actions) == 2
    text = (ROOT / actions[0][1].removeprefix("@ROOT/")).read_text(encoding="utf-8")
    candidate = tmp_path / "initializer.md"
    selected = tuple((action[0], str(candidate), *action[2:]) for action in actions)

    def check(content: str | None):
        if content is None:
            candidate.unlink(missing_ok=True)
        else:
            candidate.write_text(content, encoding="utf-8")
        result = runtime.validate_pack(
            script=validator, provider=provider, actions=selected,
            maintainer_only_shared_reference_names=frozenset(),
            utility_skills=frozenset(), curated_role_skills=frozenset(), root=ROOT,
        )
        assert result.checks == 2
        return result

    accepted = check(text)
    assert accepted.errors == 0
    assert accepted.passed == 2
    losses = (
        ("effective read order to inspect only", "effective read order to rewrite"),
        ("without creating or rewriting any file", "after rewriting the configuration file"),
        ("inspection grants no write", "inspection grants a write"),
        ("explicitly selected authorized project configuration", "project configuration"),
    )
    for clause, replacement in losses:
        assert clause in text
        assert check(text.replace(clause, replacement)).errors > 0
    assert check("").errors == 2
    assert check(None).errors == 2


@pytest.mark.parametrize("provider,validator", zip(("codex", "claude"), VALIDATORS))
@pytest.mark.parametrize("surface", (
    "gui-body", "post-spawn-cleanup-body", "provider-addendum", "ui-source", "ui-installed",
))
def test_current_provider_currency_pins_accept_source_and_reject_protected_drift(
    tmp_path: Path, provider: str, validator: Path, surface: str,
) -> None:
    ui_contract = surface in {"ui-source", "ui-installed"}
    root = ROOT
    if surface == "ui-installed":
        root, validator = _materialize_installed_pack(tmp_path, provider)
    adapter = _load(validator, f"currency_pin_{provider}_{surface}")
    runtime = adapter._ENGINE
    layout = runtime.detect_layout(validator, provider, root)
    assert layout.dev_repo is (surface != "ui-installed")
    actions = tuple(
        action for action in runtime._applicable_actions(adapter.ACTIONS, layout)
        if (surface == "gui-body" and action[0] == "check_common_skill_body_pin"
            and action[1] == "windows-gui-manual-testing")
        or (surface == "post-spawn-cleanup-body" and action[0] == "check_common_skill_body_pin"
            and action[1] == "post-spawn-cleanup")
        or (surface == "provider-addendum" and action[0] == "check_normalized_sha256"
            and action[1].endswith("/subagent-operating-model.md"))
        or (ui_contract and action[0] == "check_normalized_sha256"
            and action[1].endswith("/ui-transition-continuity.md"))
    )
    assert len(actions) == 1
    action = actions[0]
    file_index = 3 if surface in {"gui-body", "post-spawn-cleanup-body"} else 1
    path_resolver = runtime.Validator(layout)
    try:
        data = path_resolver.path(action[file_index]).read_bytes()
    finally:
        path_resolver.close()
    candidate = tmp_path / "protected.md"
    redirected = list(action)
    redirected[file_index] = str(candidate)

    def check(content: bytes | None):
        if content is None:
            candidate.unlink(missing_ok=True)
        else:
            candidate.write_bytes(content)
        result = runtime.validate_pack(
            script=validator, provider=provider, actions=(tuple(redirected),),
            maintainer_only_shared_reference_names=frozenset(),
            utility_skills=frozenset(), curated_role_skills=frozenset(), root=root,
        )
        assert result.checks == 1
        return result

    assert check(data).errors == 0
    if ui_contract:
        assert data == (ROOT / "shared/references/ui-transition-continuity.md").read_bytes()
        assert check(b"!" + data[1:]).errors == 1
        return
    clause = (b"found-by: windows-gui-manual-testing" if surface == "gui-body"
              else b"Apply shared recovery rules; do not bypass an active host denial."
              if surface == "post-spawn-cleanup-body"
              else b"persistence limited to authorized install/configuration writes")
    assert clause in data
    assert check(data.replace(clause, b"[removed protected contract]")).errors == 1
    if surface == "post-spawn-cleanup-body":
        assert check(b"").errors == 1
    if surface == "provider-addendum":
        normalized = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        assert check(normalized.replace(b"\n", b"\r\n")).errors == 0
    assert check(None).errors == 1


@pytest.mark.parametrize("provider,validator", zip(("codex", "claude"), VALIDATORS))
def test_initializer_sparse_writes_remain_guarded_by_existing_actions(
    tmp_path: Path, provider: str, validator: Path,
) -> None:
    adapter = _load(validator, f"initializer_sparse_contract_{provider}")
    runtime = adapter._ENGINE
    layout = runtime.detect_layout(validator, provider, ROOT)
    actions = tuple(
        action for action in runtime._applicable_actions(adapter.ACTIONS, layout)
        if action[0] == "check_contains"
        and "init-project sparse preference writes" in action[-1]
    )
    assert len(actions) == 3
    text = (ROOT / actions[0][1].removeprefix("@ROOT/")).read_text(encoding="utf-8")
    candidate = tmp_path / "selected-preferences.md"
    selected = tuple((action[0], str(candidate), *action[2:]) for action in actions)
    for content, errors in (
        (text, 0),
        (text.replace("If neither mode key changes, leave", "Always rewrite"), 1),
        (text.replace("Preserve all unrelated bytes", "Normalize the full file"), 1),
        (text.replace("Init itself does not launch external providers", "Init launches external providers"), 1),
    ):
        candidate.write_text(content, encoding="utf-8")
        result = runtime.validate_pack(
            script=validator, provider=provider, actions=selected,
            maintainer_only_shared_reference_names=frozenset(),
            utility_skills=frozenset(), curated_role_skills=frozenset(), root=ROOT,
        )
        assert result.checks == 3
        assert result.errors == errors


def test_layering_codex_derives_common_names_from_the_spine(tmp_path: Path) -> None:
    """Catches a layering exclusion still coupled to a stale runtime name map."""
    target, validator = _materialize_installed_pack(tmp_path, "codex")
    agents = target / "AGENTS.md"
    text = agents.read_text(encoding="utf-8")
    text, replacements = re.subn(
        r"(## Common skills.*?\bSet:\s*)",
        r"\1`$synthetic-common`, ",
        text,
        count=1,
        flags=re.DOTALL,
    )
    assert replacements == 1
    agents.write_text(text, encoding="utf-8")
    skill = target / ".agents/skills/synthetic-common/SKILL.md"
    skill.parent.mkdir()
    skill.write_text("B1 B2 B3\n", encoding="utf-8")

    runtime = _load(RUNTIME, "layering_codex_spine_common")
    result = runtime.validate_pack(
        script=validator,
        provider="codex",
        actions=(("direct", "layering_codex", "layering codex"),),
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset({"synthetic-common"}),
        curated_role_skills=frozenset(),
        root=target,
    )
    assert result.errors == 0


@pytest.mark.parametrize("validator", VALIDATORS)
def test_provider_adapter_has_no_bash_or_duplicated_engine_logic(
    validator: Path,
) -> None:
    text = validator.read_text(encoding="utf-8")
    assert "bash_runtime" not in text
    assert "resolve_bash" not in text
    assert "validate-skill-pack.sh" not in text
    assert 'with_suffix(".sh")' not in text
    assert "def _verdict" not in text
    assert "def _direct" not in text
    assert "validate_pack" in text
    assert "run_validator_cli" in text
    assert "validator-engine-not-found" in text


@pytest.mark.parametrize(
    ("validator", "summary"),
    tuple(zip(VALIDATORS, EXPECTED_SUMMARIES, strict=True)),
)
def test_source_validator_runs_directly_without_bash_on_path(
    validator: Path,
    summary: str,
) -> None:
    _run_validator(validator, summary, cwd=ROOT)


@pytest.mark.parametrize(
    ("validator", "summary"),
    tuple(zip(VALIDATORS, EXPECTED_SUMMARIES, strict=True)),
)
def test_extracted_style_source_loader_runs_with_root_canonical_engine(
    tmp_path: Path,
    validator: Path,
    summary: str,
) -> None:
    extracted = tmp_path / "extracted"
    adapter = extracted / validator.relative_to(ROOT)
    adapter.parent.mkdir(parents=True)
    shutil.copy2(validator, adapter)
    engine = extracted / "scripts" / RUNTIME.name
    engine.parent.mkdir(parents=True)
    _copy_validator_runtime(engine.parent)
    _run_validator(adapter, summary, cwd=extracted)


@pytest.mark.parametrize(
    ("validator", "summary"),
    tuple(zip(VALIDATORS, EXPECTED_SUMMARIES, strict=True)),
)
def test_installed_sibling_loader_runs_fresh_validator(
    tmp_path: Path,
    validator: Path,
    summary: str,
) -> None:
    scripts = tmp_path / "installed" / validator.parts[-5] / "scripts"
    scripts.mkdir(parents=True)
    adapter = scripts / validator.name
    shutil.copy2(validator, adapter)
    _copy_validator_runtime(scripts)
    _run_validator(adapter, summary, cwd=scripts)


@pytest.mark.parametrize(
    ("provider", "validator"),
    tuple(zip(("codex", "claude"), VALIDATORS, strict=True)),
)
def test_missing_engine_fails_with_stable_identifier(
    provider: str,
    validator: Path,
) -> None:
    scratch = ROOT / ".scratch"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=f"validator-engine-collision-{provider}-",
        dir=scratch,
    ) as temporary:
        isolated = Path(temporary)
        collision_depth = 2 if provider == "codex" else 1
        for index in range(collision_depth):
            isolated /= f"level-{index}"
        isolated.mkdir(parents=True)
        adapter = isolated / validator.name
        shutil.copy2(validator, adapter)
        source_depth = 4 if provider == "codex" else 3
        derived_source_root = adapter.resolve().parents[source_depth]
        assert derived_source_root == ROOT.resolve()
        assert (derived_source_root / "scripts" / RUNTIME.name).is_file()
        assert adapter.resolve() != validator.resolve()
        result = subprocess.run(
            [sys.executable, str(adapter), "--root", str(ROOT)],
            cwd=isolated,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    assert result.returncode != 0
    assert "validator-engine-not-found" in result.stdout + result.stderr


@pytest.mark.parametrize("validator", VALIDATORS)
def test_mutable_action_seam_detects_missing_required_content(
    tmp_path: Path,
    validator: Path,
) -> None:
    module = _load(validator, f"validator_negative_{validator.parent.parent.name}")
    candidate = tmp_path / "candidate.md"
    candidate.write_text("present but incomplete\n", encoding="utf-8")
    original_actions = module.ACTIONS
    module.ACTIONS = (
        (
            "check_contains",
            str(candidate),
            "required invariant",
            "representative required-content branch",
        ),
    )
    try:
        result = module.validate(ROOT)
    finally:
        module.ACTIONS = original_actions
    assert result.checks == 2
    assert result.passed == 1
    assert result.errors == 1


@pytest.mark.parametrize("validator", VALIDATORS)
def test_scoped_action_registry_keeps_source_only_maintainer_checks_out_of_installed_layout(
    validator: Path,
) -> None:
    module = _load(validator, f"validator_scope_inventory_{validator.parent.parent.name}")
    assert tuple(scope for scope, _ in module.ACTIONS) == (
        "all",
        "dev_repo",
        "dev_repo_nonstandalone",
        "dev_repo_monorepo",
        "installed",
    )
    source_only_actions = tuple(
        action
        for scope, actions in module.ACTIONS
        if scope in ("dev_repo", "dev_repo_nonstandalone", "dev_repo_monorepo")
        for action in actions
        if module._is_source_only_maintainer_action(action)
    )
    assert source_only_actions
    # Both registries project the same source-only guides. Check the actual
    # owner and text, not just the presence of a declaration at some index.
    runbook = "docs/work-item-execution-tracking.md"
    for relative, token in (
        ("docs/README.md", "](work-item-execution-tracking.md)"),
        ("INSTALL.md", "Empty input or `q` cancels; there is no default."),
        (runbook, "scripts/validate-work-item-state.py --work-item"),
        (runbook, "scripts/agent-run-ledger.py --work-item"),
        (runbook, "scripts/check-work-items-state.py --root"),
    ):
        key = ("check_contains", f"@ROOT/{relative}", token)
        assert [scope for scope, actions in module.ACTIONS for action in actions if action[:3] == key] == ["dev_repo"]
        assert token in (ROOT / relative).read_text(encoding="utf-8")
    assert any(
        any(str(value).startswith("@ROOT/docs/") for value in action)
        for action in source_only_actions
    )
    assert (
        "check_contains",
        "@ROOT/docs/agents-mode-reference.md",
        "## Canonical maintenance",
        "agents-mode reference defines canonical maintenance",
    ) in source_only_actions
    assert (
        "check_contains",
        "@ROOT/docs/agents-mode-reference.md",
        "Substantive task prompts are file-based by default",
        "agents-mode reference documents file-based external CLI prompts",
    ) in source_only_actions
    installed_actions = tuple(
        action
        for scope, actions in module.ACTIONS
        if scope in ("all", "installed")
        for action in actions
    )
    assert any(
        action[:2] == ("check_common_skill_body_pin", "post-spawn-cleanup")
        and action[3] == "@SKILLS/post-spawn-cleanup/SKILL.md"
        for action in installed_actions
    )
    assert not any(
        module._is_source_only_maintainer_action(action)
        for action in installed_actions
    )


@pytest.mark.parametrize("validator", VALIDATORS)
def test_work_item_helper_root_actions_are_owned_by_source_only_scope(
    validator: Path,
) -> None:
    """Catches source helper checks leaking installed layout after slice shifts."""
    module = _load(validator, f"work_item_helper_scope_{validator.parent.parent.name}")
    source_prefixes = (
        "@ROOT/scripts/check-work-items-state",
        "@ROOT/scripts/validate-work-item-state",
    )
    source_helper_actions = tuple(
        action
        for action in module._DECLARED_ACTIONS
        if any(
            str(value).startswith(source_prefixes)
            for value in action
        )
    )

    assert source_helper_actions
    assert all(
        module._is_source_only_maintainer_action(action)
        for action in source_helper_actions
    )


@pytest.mark.parametrize(
    ("provider", "expected_clean_result"),
    (
        ("codex", "VALIDATION PASSED\n"),
        ("claude", "  RESULT: PASS\n"),
    ),
)
def test_materialized_installed_validator_routes_work_item_helpers_to_installed_scripts(
    tmp_path: Path,
    provider: str,
    expected_clean_result: str,
) -> None:
    target, validator = _materialize_installed_pack(tmp_path, provider)
    environment = os.environ.copy()
    environment["PATH"] = ""

    result = subprocess.run(
        [sys.executable, str(validator)],
        cwd=target,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert expected_clean_result in result.stdout
    assert "file missing: @ROOT/scripts/check-work-items-state" not in output
    assert "file missing: @ROOT/scripts/validate-work-item-state" not in output
    assert "installed check-work-items-state.py" in result.stdout
    assert "installed check-work-items-state.sh" in result.stdout
    assert "installed validate-work-item-state.py" in result.stdout
    assert "installed validate-work-item-state.sh" in result.stdout


@pytest.mark.parametrize(
    ("provider", "expected_clean_result", "installed_label"),
    (
        (
            "codex",
            "VALIDATION PASSED\n",
            "installed work-item state validator enforces evidence for PASS",
        ),
        (
            "claude",
            "  RESULT: PASS\n",
            "installed work-item state validator enforces evidence for PASS",
        ),
    ),
)
@pytest.mark.parametrize("cwd_mode", ("source", "target"))
def test_installed_validator_uses_script_layout_and_runs_installed_actions(
    tmp_path: Path,
    provider: str,
    expected_clean_result: str,
    installed_label: str,
    cwd_mode: str,
) -> None:
    target, validator = _materialize_installed_pack(tmp_path, provider)
    cwd = ROOT if cwd_mode == "source" else target
    environment = os.environ.copy()
    environment["PATH"] = ""
    result = subprocess.run(
        [sys.executable, str(validator)],
        cwd=cwd,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert expected_clean_result in result.stdout
    assert installed_label in result.stdout
    assert "dev repo validator unavailable in installed layout" not in result.stdout
    assert "agents-mode reference defines canonical maintenance" not in result.stdout
    assert "root Python installer default dispatch is Codex plus Claude only" not in result.stdout


@pytest.mark.parametrize(
    ("skill_name", "owned", "expected_warnings", "expected_errors"),
    (
        ("user-added-invalid", False, 1, 0),
        ("owned-invalid", True, 0, 1),
    ),
)
def test_installed_codex_layering_checks_only_orchestrarium_owned_skills(
    tmp_path: Path,
    skill_name: str,
    owned: bool,
    expected_warnings: int,
    expected_errors: int,
) -> None:
    target, validator = _materialize_installed_pack(tmp_path, "codex")
    adapter = _load(validator, f"installed_ownership_adapter_{skill_name}")
    skill = target / ".agents" / "skills" / skill_name / "SKILL.md"
    skill.parent.mkdir()
    skill.write_text("B1 B2 B3\n", encoding="utf-8")

    runtime = _load(RUNTIME, f"layering_ownership_{skill_name}")
    passed, unresolved = runtime.layering_ids_resolve(skill)
    assert not passed
    assert unresolved == ("B1", "B2", "B3")
    utility_skills = adapter.UTILITY_SKILLS
    if owned:
        utility_skills |= frozenset({skill_name})

    result = runtime.validate_pack(
        script=validator,
        provider="codex",
        actions=(
            ("direct", "orphan_codex", "orphan_codex"),
            ("direct", "layering_codex", "layering_codex"),
        ),
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=utility_skills,
        curated_role_skills=frozenset(),
        root=target,
    )

    assert result.warnings == expected_warnings
    assert result.errors == expected_errors


@pytest.mark.parametrize(
    ("body", "expected_passed", "expected_unresolved"),
    (
        (
            "- **Coherent locality (A4/A7/M):** one combined law.\n"
            "A4 A7 M govern this role.\n",
            True,
            (),
        ),
        (
            "- **Coherent locality (A4/A7):** incomplete combined law.\n"
            "A4 A7 M govern this role.\n",
            False,
            ("M",),
        ),
        (
            "A4 A7 M govern this role.\n"
            "Ordinary prose mentions (A4/A7/M) without defining the laws.\n",
            False,
            ("A4", "A7", "M"),
        ),
    ),
)
def test_layering_ids_resolve_only_from_bold_labeled_definitions(
    tmp_path: Path,
    body: str,
    expected_passed: bool,
    expected_unresolved: tuple[str, ...],
) -> None:
    skill = tmp_path / "SKILL.md"
    skill.write_text(body, encoding="utf-8")
    runtime = _load(RUNTIME, f"grouped_layering_ids_{len(body)}")

    passed, unresolved = runtime.layering_ids_resolve(skill)

    assert passed is expected_passed
    assert unresolved == expected_unresolved


@pytest.mark.parametrize(
    ("provider", "validator"),
    tuple(zip(("codex", "claude"), VALIDATORS, strict=True)),
)
@pytest.mark.parametrize(("label", "required_clause"), SHARED_INVARIANT_ACTIONS)
def test_provider_shared_invariant_actions_bind_current_clause_and_reject_removal(
    tmp_path: Path,
    provider: str,
    validator: Path,
    label: str,
    required_clause: str,
) -> None:
    adapter = _load(validator, f"shared_invariant_adapter_{provider}_{len(label)}")
    matches = tuple(action for action in adapter._DECLARED_ACTIONS if action[-1] == label)
    assert len(matches) == 1
    declared = matches[0]
    assert declared[0] == "check_contains"
    assert declared[2] == required_clause

    shared_text = (ROOT / "shared/AGENTS.shared.md").read_text(encoding="utf-8")
    assert shared_text.count(required_clause) == 1
    candidate = tmp_path / f"{provider}-{len(label)}.md"
    candidate.write_text(shared_text, encoding="utf-8")
    action = ("check_contains", str(candidate), required_clause, label)
    runtime = _load(RUNTIME, f"shared_invariant_runtime_{provider}_{len(label)}")

    accepted = runtime.validate_pack(
        script=validator,
        provider=provider,
        actions=(action,),
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(),
        curated_role_skills=frozenset(),
        root=ROOT,
    )
    assert accepted.errors == 0

    candidate.write_text(
        shared_text.replace(required_clause, "[removed shared invariant]"),
        encoding="utf-8",
    )
    rejected = runtime.validate_pack(
        script=validator,
        provider=provider,
        actions=(action,),
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(),
        curated_role_skills=frozenset(),
        root=ROOT,
    )
    assert rejected.errors == 1


@pytest.mark.parametrize(
    (
        "provider",
        "linked_subtree",
        "root_document",
        "required_marker",
        "stale_marker",
        "expected_clean_result",
        "expected_label",
    ),
    (
        (
            "codex",
            "skills",
            "AGENTS.md",
            "## Role index",
            "## Stale role index",
            "VALIDATION PASSED\n",
                "installable skill/agent instructions contain no project-specific Orchestrarium upgrade-ledger obligation",
        ),
        (
            "claude",
            "agents",
            ".claude/CLAUDE.md",
            ".claude/commands/agents-help.md",
            ".claude/commands/agents-stale-help.md",
            "  RESULT: PASS\n",
            "CLAUDE.md points to the installed command index",
        ),
    ),
)
def test_installed_validator_prefers_logical_root_across_provider_subtree_symlink(
    tmp_path: Path,
    provider: str,
    linked_subtree: str,
    root_document: str,
    required_marker: str,
    stale_marker: str,
    expected_clean_result: str,
    expected_label: str,
) -> None:
    logical_home = tmp_path / "logical"
    physical_home = tmp_path / "physical"
    logical_home.mkdir()
    physical_home.mkdir()
    logical_root, logical_validator = _materialize_installed_pack(
        logical_home,
        provider,
    )
    physical_root, physical_validator = _materialize_installed_pack(
        physical_home,
        provider,
    )
    pack_name = ".agents" if provider == "codex" else ".claude"
    logical_subtree = logical_root / pack_name / linked_subtree
    physical_subtree = physical_root / pack_name / linked_subtree
    _replace_directory_with_symlink(logical_subtree, physical_subtree)
    try:
        logical_document = logical_root / root_document
        physical_document = physical_root / root_document
        assert required_marker in logical_document.read_text(encoding="utf-8")
        physical_text = physical_document.read_text(encoding="utf-8")
        assert required_marker in physical_text
        physical_document.write_text(
            physical_text.replace(required_marker, stale_marker),
            encoding="utf-8",
        )
        assert required_marker not in physical_document.read_text(encoding="utf-8")
        assert logical_validator.absolute() != logical_validator.resolve()
        assert logical_validator.resolve() == physical_validator.resolve()

        runtime = _load(RUNTIME, f"logical_layout_runtime_{provider}")
        layout = runtime.detect_layout(logical_validator, provider)
        assert layout.root == logical_root.resolve()
        assert layout.pack == logical_root / pack_name

        result = _run_validator(
            logical_validator,
            expected_clean_result,
            cwd=ROOT,
            root=None,
        )
        assert expected_label in result.stdout
        assert f"FAIL  {expected_label}" not in result.stdout
    finally:
        logical_subtree.unlink(missing_ok=True)


@pytest.mark.parametrize(
    ("provider", "source_validator"),
    tuple(zip(("codex", "claude"), VALIDATORS, strict=True)),
)
@pytest.mark.parametrize("requested_layout", ("source", "installed"))
def test_explicit_root_wins_over_conflicting_script_ancestry(
    tmp_path: Path,
    provider: str,
    source_validator: Path,
    requested_layout: str,
) -> None:
    target, installed_validator = _materialize_installed_pack(tmp_path, provider)
    runtime = _load(RUNTIME, f"explicit_installed_runtime_{provider}")
    if requested_layout == "source":
        script = installed_validator
        requested_root = ROOT
        expected_root = ROOT
        expected_dev_repo = True
    else:
        script = source_validator
        requested_root = target
        expected_root = target
        expected_dev_repo = False
    layout = runtime.detect_layout(script, provider, requested_root)
    assert layout.root == expected_root.resolve()
    assert layout.dev_repo is expected_dev_repo


@pytest.mark.parametrize("provider", ("codex", "claude"))
def test_extracted_provider_source_is_detected_as_standalone(
    tmp_path: Path,
    provider: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    extracted = tmp_path / provider
    shared = extracted / "shared" / "AGENTS.shared.md"
    shared.parent.mkdir(parents=True)
    shutil.copy2(ROOT / "shared" / "AGENTS.shared.md", shared)
    if provider == "codex":
        scripts = extracted / "src.codex" / "skills" / "lead" / "scripts"
        scripts.mkdir(parents=True)
        shutil.copy2(ROOT / "src.codex" / "AGENTS.codex.md", scripts.parents[2] / "AGENTS.codex.md")
    else:
        scripts = extracted / 'adapters/claude' / "agents" / "scripts"
        scripts.mkdir(parents=True)
    validator = scripts / "validate-skill-pack.py"
    validator.touch()
    runtime = _load(RUNTIME, f"standalone_runtime_{provider}")
    layout = runtime.detect_layout(validator, provider)
    assert layout.root == extracted.resolve()
    assert layout.dev_repo
    assert layout.standalone
    cross_provider_target = extracted / "cross-provider-present.txt"
    cross_provider_target.write_text("must remain unobserved\n", encoding="utf-8")
    result = runtime.validate_pack(
        script=validator,
        provider=provider,
        actions=(
            (
                "dev_repo_nonstandalone",
                (
                    (
                        "check_absent",
                        str(cross_provider_target),
                        "must remain unobserved",
                        "cross-provider standalone exclusion sentinel",
                    ),
                ),
            ),
        ),
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(),
        curated_role_skills=frozenset(),
    )
    assert result.checks == 0
    assert "cross-provider standalone exclusion sentinel" not in capsys.readouterr().out


def test_provider_extractor_includes_canonical_runtime() -> None:
    extractor = _load(
        ROOT / "scripts/extract-provider-branch.py",
        "validator_runtime_extractor_test",
    )
    for provider in ("codex", "claude"):
        assert extractor.include_from_main(
            "scripts/skill_pack_validator_runtime.py",
            provider,
        )


def test_production_installer_runtime_inventory_owns_canonical_engine() -> None:
    installer = _load(
        ROOT / "scripts/production_installer.py",
        "validator_runtime_installer_test",
    )
    assert RUNTIME.name in installer.RUNTIME_HELPERS


def test_installer_copies_windows_job_owner_from_canonical_runtime(
    tmp_path: Path,
) -> None:
    installer = _load(
        ROOT / "scripts/production_installer.py",
        "windows_job_owner_installer_test",
    )
    root = tmp_path / "source"
    source = root / "scripts/process_supervision/windows_job.py"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"WINDOWS_JOB_SENTINEL = True\n")
    target = tmp_path / "installed/process_supervision/windows_job.py"

    destinations = installer._runtime_file_destinations(root, target.parents[1])
    assert (source, target) in destinations
    installer._install_runtime_files(
        root, target.parents[1], False, destinations=((source, target),)
    )
    assert target.read_bytes() == b"WINDOWS_JOB_SENTINEL = True\n"


@pytest.mark.parametrize(
    "launcher",
    (
        ROOT / "src.codex/skills/lead/scripts/validate-skill-pack.sh",
        ROOT / 'adapters/claude/agents/scripts/validate-skill-pack.sh',
    ),
)
def test_retained_posix_surface_is_only_a_thin_python_launcher(
    launcher: Path,
) -> None:
    text = launcher.read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 20
    assert "validate-skill-pack.py" in text
    assert 'exec "$PYTHON_CMD"' in text
    assert "check_contains" not in text
    assert "check_absent" not in text



def _minimal_claude_skill_layout(tmp_path: Path):
    """Synthetic bodies only; never copies or executes lifecycle Source."""
    module = _load(VALIDATORS[1], "current_claude_skill_owner")
    runtime = module._ENGINE
    root = tmp_path / "repo"
    contents = {
        "shared/AGENTS.shared.md": "## Role index\n- `$lead`.\n## Common skills\n- `$lead`.\n",
        "src.codex/AGENTS.codex.md": "fixture provider addendum\n",
        "adapters/claude/agents/lead.md": "fixture Claude wrapper\n",
        "adapters/claude/commands/agents-status.md": "fixture Claude command\n",
        "adapters/claude/CLAUDE.md": (ROOT / 'adapters/claude/CLAUDE.md').read_text(encoding="utf-8"),
        "src.codex/skills/lead/SKILL.md": (
            "---\nname: lead\ndescription: fixture\n---\n"
            "Hold `$lead` in the main orchestration session. Root owns global admission,\n"
            "apply the current-owner reuse check\n"
            "<!-- APAT-BLOCK:LEAD-ROUTING:BEGIN -->\n"
            "is not a universal Architect prelude\n"
        ),
        "src.codex/skills/lead/subagent-contracts.md": (
            "An accepted plan is an input, not proof the capability is still missing\n"
        ),
        "adapters/claude/skills/lead/SKILL.md": (
            "---\nname: lead\ndescription: historical fixture\n---\n"
            "hold the Lead role AS the main conversation\n"
        ),
    }
    for relative, content in contents.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    (root / "src.codex/skills/lead/scripts").mkdir()
    scripts = root / 'adapters/claude/agents/scripts'
    scripts.mkdir()
    return module, runtime, root, scripts / "validate-skill-pack.py"


@pytest.mark.parametrize(
    "mutation", ("healthy", "main-context", "reuse", "handoff", "missing", "missing-root", "historical-decoy")
)
def test_claude_current_body_actions_use_canonical_owner_and_fail_visibly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mutation: str
) -> None:
    module, runtime, root, script = _minimal_claude_skill_layout(tmp_path)
    body = root / "src.codex/skills/lead/SKILL.md"
    if mutation == "missing":
        body.unlink()
    elif mutation == "missing-root":
        shutil.rmtree(root / "src.codex/skills")
    elif mutation in ("main-context", "reuse"):
        pattern = (
            "Hold `$lead` in the main orchestration session. Root owns global admission,"
            if mutation == "main-context" else "apply the current-owner reuse check"
        )
        body.write_text(body.read_text(encoding="utf-8").replace(pattern, "fixture removed"), encoding="utf-8")
    elif mutation == "handoff":
        (body.parent / "subagent-contracts.md").write_text("fixture removed\n", encoding="utf-8")
    elif mutation == "historical-decoy":
        (root / 'adapters/claude/skills/lead/SKILL.md').write_text("unrelated historical body\n", encoding="utf-8")
    actions = tuple(
        (scope, tuple(action for action in group if
            action[1].startswith("@SKILLS/lead/")
            or action[:2] == ("direct", "exists") and action[2].startswith("@SKILLS/lead/")
        ))
        for scope, group in module.ACTIONS
    )
    layout = runtime.detect_layout(script, "claude", root)
    assert layout.skills == root / "src.codex/skills"
    assert not layout.standalone
    observed = tuple(runtime._applicable_actions(actions, layout))
    assert any("Hold `$lead` in the main orchestration session. Root owns global admission," in action for action in observed)
    assert any("apply the current-owner reuse check" in action for action in observed)
    assert any("An accepted plan is an input, not proof the capability is still missing" in action for action in observed)
    exit_code = runtime.run_validator_cli(
        script=script, provider="claude", actions=actions,
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(), curated_role_skills=module.CURATED_ROLE_SKILLS,
        argv=["--root", str(root)],
    )
    failed = mutation not in ("healthy", "historical-decoy")
    assert exit_code == int(failed)
    output = capsys.readouterr().out
    assert ("  RESULT: FAIL" if failed else "  RESULT: PASS") in output
    assert "Warnings: 0" in output


@pytest.mark.parametrize("kind", ("skill_frontmatter", "role_index_claude", "layering_claude"))
def test_claude_body_enumerators_observe_canonical_mutation(
    tmp_path: Path, kind: str
) -> None:
    module, runtime, root, script = _minimal_claude_skill_layout(tmp_path)
    body = root / "src.codex/skills/lead/SKILL.md"
    if kind == "skill_frontmatter":
        body.write_text("---\nname: wrong\ndescription: fixture\n---\n", encoding="utf-8")
    elif kind == "role_index_claude":
        body.unlink()
    else:
        body.write_text(body.read_text(encoding="utf-8") + "\nC1\n", encoding="utf-8")
    result = runtime.validate_pack(
        script=script, provider="claude", actions=(("direct", kind, kind),), root=root,
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(), curated_role_skills=module.CURATED_ROLE_SKILLS,
    )
    assert result.errors == 1


@pytest.mark.parametrize("mutation", ("healthy-extra-body", "omitted", "extra", "empty", "both-empty", "missing", "unquoted-extra"))
def test_claude_curated_registry_uses_actual_provider_clause(
    tmp_path: Path, mutation: str
) -> None:
    module, runtime, root, script = _minimal_claude_skill_layout(tmp_path)
    extra = root / "src.codex/skills/backend-engineer/SKILL.md"
    extra.parent.mkdir()
    extra.write_text("---\nname: backend-engineer\ndescription: fixture\n---\n", encoding="utf-8")
    clause = root / 'adapters/claude/CLAUDE.md'
    content = clause.read_text(encoding="utf-8")
    if mutation == "missing":
        clause.unlink()
    elif mutation == "omitted":
        clause.write_text(content.replace("`lead`, `product-manager`,", "`lead`,", 1), encoding="utf-8")
    elif mutation in ("extra", "unquoted-extra"):
        extra_name = "`backend-engineer`" if mutation == "extra" else "backend-engineer"
        clause.write_text(content.replace("and `planner`.", f"`planner`, and {extra_name}.", 1), encoding="utf-8")
    elif mutation in ("empty", "both-empty"):
        clause.write_text(re.sub(r"(- The curated inline role identities are exactly )[^\n.]*", r"\1", content), encoding="utf-8")
    result = runtime.validate_pack(
        script=script, provider="claude", actions=(("direct", "curated_registry", "curated_registry"),), root=root,
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(),
        curated_role_skills=frozenset() if mutation == "both-empty" else module.CURATED_ROLE_SKILLS,
    )
    assert result.errors == int(mutation != "healthy-extra-body")
    assert result.checks == 1
    validator = runtime.Validator(result.layout)
    try:
        assert validator.path("@PACK/agents/lead.md") == root / 'adapters/claude/agents/lead.md'
        assert validator.path("@PACK/commands/agents-status.md") == root / 'adapters/claude/commands/agents-status.md'
        assert validator.path("@SCRIPTS/validate-skill-pack.py") == script
    finally:
        validator.close()


def test_claude_extracted_source_keeps_local_body_and_historical_main_context(
    tmp_path: Path,
) -> None:
    module, runtime, root, script = _minimal_claude_skill_layout(tmp_path)
    shutil.rmtree(root / "src.codex")
    layout = runtime.detect_layout(script, "claude", root)
    assert layout.standalone
    assert layout.skills == root / 'adapters/claude/skills'
    applicable = tuple(runtime._applicable_actions(module.ACTIONS, layout))
    assert not any(action in applicable for action in module._CURRENT_SKILL_ACTIONS)
    historical = tuple(action for action in applicable if
        action[0] == "check_contains" and "hold the Lead role AS the main conversation" in action
    )
    assert len(historical) == 1
    result = runtime.validate_pack(
        script=script, provider="claude", actions=historical, root=root,
        maintainer_only_shared_reference_names=frozenset(),
        utility_skills=frozenset(), curated_role_skills=module.CURATED_ROLE_SKILLS,
    )
    assert result.passed == 1
    assert result.errors == 0


@pytest.mark.parametrize("validator", VALIDATORS)
def test_current_owner_reuse_actions_cover_current_source_and_installed_scopes(
    validator: Path,
) -> None:
    module = _load(validator, f"current_reuse_scope_{validator.parent.parent.name}")
    patterns = (
        "apply the current-owner reuse check",
        "An accepted plan is an input, not proof the capability is still missing",
    )
    for pattern in patterns:
        selected = tuple((scope, action) for scope, group in module.ACTIONS
                         for action in group if pattern in action)
        assert selected
        assert all(action[0] == "check_contains" and action[1].startswith("@SKILLS/lead/")
                   for _, action in selected)
        assert {scope for scope, _ in selected} == (
            {"all"} if module.PROVIDER == "codex" else {"dev_repo_nonstandalone", "installed"}
        )

@pytest.mark.parametrize('provider,index', [('codex', 0), ('claude', 1)])
@pytest.mark.parametrize('mutation', ['current', 'drift', 'missing', 'frontmatter'])
def test_manual_transfer_live_action_uses_canonical_source(tmp_path, provider, index, mutation):
    runtime = _load(RUNTIME, f'live_transfer_{provider}_{mutation}')
    pack = _load(VALIDATORS[index], f'live_transfer_pack_{provider}_{mutation}')
    action, = [a for a in pack._DECLARED_ACTIONS
               if len(a) > 1 and a[1] == 'manual-repo-transfer'
               and a[0] in ('check_common_skill_body_parity', 'check_common_skill_live_body')]
    assert action[0] == 'check_common_skill_live_body'
    root = tmp_path / 'repo'
    for relative in ('shared/AGENTS.shared.md', 'src.codex/AGENTS.codex.md',
                     'src.codex/skills/manual-repo-transfer/SKILL.md',
                     'adapters/claude/skills/manual-repo-transfer/SKILL.md'):
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)
    historical = root / 'adapters/claude/skills/manual-repo-transfer/SKILL.md'
    before = historical.read_bytes()
    for directory in ('src.codex/skills/lead/scripts', 'adapters/claude/agents/scripts'):
        (root / directory).mkdir(parents=True)
    live = root / 'src.codex/skills/manual-repo-transfer/SKILL.md'
    if mutation == 'drift':
        live.write_bytes(live.read_bytes() + b'\nchanged live body\n')
    elif mutation == 'missing':
        live.unlink()
    elif mutation == 'frontmatter':
        live.write_text(live.read_text().replace('description:', 'description: fixture ', 1))
    script = root / VALIDATORS[index].relative_to(ROOT)
    result = runtime.validate_pack(script=script, provider=provider, actions=(action,),
        maintainer_only_shared_reference_names=frozenset(), utility_skills=frozenset(),
        curated_role_skills=frozenset(), root=root)
    assert result.errors == (1 if mutation in ('drift', 'missing') else 0)
    assert historical.read_bytes() == before

@pytest.mark.parametrize('provider,index', [('codex', 0), ('claude', 1)])
def test_manual_transfer_standalone_source_preserves_local_body_contract(tmp_path, provider, index):
    runtime = _load(RUNTIME, f'transfer_source_{provider}')
    pack = _load(VALIDATORS[index], f'transfer_source_pack_{provider}')
    action, = [a for a in pack._DECLARED_ACTIONS
               if len(a) > 1 and a[0] == 'check_common_skill_live_body'
               and a[1] == 'manual-repo-transfer']
    root = tmp_path / 'source'
    paths = ['shared/AGENTS.shared.md', ('src.codex/skills/manual-repo-transfer/SKILL.md' if provider == 'codex' else 'adapters/claude/skills/manual-repo-transfer/SKILL.md')]
    if provider == 'codex':
        paths.append('src.codex/AGENTS.codex.md')
    for relative in paths:
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)
    script = root / VALIDATORS[index].relative_to(ROOT)
    script.parent.mkdir(parents=True, exist_ok=True)
    local = root / ('src.codex/skills/manual-repo-transfer/SKILL.md' if provider == 'codex' else 'adapters/claude/skills/manual-repo-transfer/SKILL.md')
    local.write_bytes(local.read_bytes() + b'\nStandalone local customization.\n')
    result = runtime.validate_pack(script=script, provider=provider, actions=(action,),
        maintainer_only_shared_reference_names=frozenset(), utility_skills=frozenset(),
        curated_role_skills=frozenset(), root=root)
    assert result.errors == 0

@pytest.mark.parametrize("validator", VALIDATORS)
@pytest.mark.parametrize("operation", (
    "check_agent_run_ledger_contract", "check_arch_layering_slices",
))
def test_declared_behavioral_source_gates_are_selected_exactly_once(
    validator: Path, operation: str,
) -> None:
    module = _load(validator, f"behavioral_source_gate_{validator.parent.parent.name}_{operation}")
    declared = tuple(action for action in module._DECLARED_ACTIONS if action[0] == operation)
    assert len(declared) == 1
    selected = tuple(
        (scope, action) for scope, group in module.ACTIONS
        for action in group if action[0] == operation
    )
    scope = "dev_repo_monorepo" if operation == "check_agent_run_ledger_contract" else "dev_repo"
    assert selected == ((scope, declared[0]),)


@pytest.mark.parametrize("provider,validator", tuple(zip(("codex", "claude"), VALIDATORS)))
@pytest.mark.parametrize("kind", ("monorepo", "export", "installed"))
def test_behavioral_source_gate_applicability_uses_detected_layout(
    tmp_path: Path, provider: str, validator: Path, kind: str,
) -> None:
    module = _load(validator, f"behavioral_layout_{provider}_{kind}")
    extractor = _load(ROOT / "scripts/extract-provider-branch.py", f"gate_export_{provider}_{kind}")
    root = tmp_path / kind
    if kind == "installed":
        files = (
            {".agents/skills/lead/SKILL.md": "fixture", ".codex/AGENTS.md": "fixture"}
            if provider == "codex"
            else {".claude/agents/lead.md": "fixture", ".claude/AGENTS.md": "fixture"}
        )
        script = root / (".agents/skills/lead/scripts/validate-skill-pack.py" if provider == "codex"
                         else ".claude/agents/scripts/validate-skill-pack.py")
    else:
        files = {
            "shared/AGENTS.shared.md": "fixture shared policy",
            "src.codex/AGENTS.codex.md": "fixture Codex addendum",
            "adapters/claude/CLAUDE.md": "fixture Claude entrypoint",
            "src.codex/skills/lead/SKILL.md": "fixture canonical skill",
            "src.codex/agents/orchestrarium-role-manifest.json": "{}",
            "src.codex/skills/lead/scripts/validate-skill-pack.py": "",
            "adapters/claude/agents/scripts/validate-skill-pack.py": "",
        }
        if kind == "export":
            files = {path: body for path, body in files.items()
                     if extractor.include_from_main(path, provider)}
            assert not extractor.include_from_main("tests/fixtures/agent-run-ledger/example.json", provider)
        script = root / validator.relative_to(ROOT)
    for relative, body in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    script.parent.mkdir(parents=True, exist_ok=True)
    layout = module._ENGINE.detect_layout(script, provider, root)
    assert layout.root == root.resolve()
    assert layout.dev_repo is (kind != "installed")
    if provider == "claude" and kind == "export":
        assert not layout.standalone  # Canonical body ownership is unchanged.
        assert layout.skills == root / "src.codex/skills"
    assert not (root / "tests").exists()  # Missing fixtures must not disable a monorepo gate.
    selected = tuple(module._ENGINE._applicable_actions(module.ACTIONS, layout))
    for operation, expected in (
        ("check_agent_run_ledger_contract", kind == "monorepo"),
        ("check_arch_layering_slices", kind != "installed"),
    ):
        matches = tuple(action for action in selected if action[0] == operation)
        assert len(matches) == int(expected)

    headings = tuple(a for a in selected if a[:2] == ("direct", "agents_heading"))
    assert len(headings) == len(set(headings)) == (
        4 if layout.dev_repo or provider == "claude" else 0
    )
    if layout.dev_repo:
        shared = root / "shared/AGENTS.shared.md"
        policy = "## Role index\n## Engineering hygiene\n## Core delegation principles\n"
        if provider == "codex":
            (root / "src.codex/AGENTS.codex.md").write_text(
                "## Publication safety scan\n", encoding="utf-8",
            )
        for suffix, errors in (("", 0), (" scan", 1)):
            shared.write_text(policy + f"## Publication safety{suffix}\n", encoding="utf-8")
            result = module._ENGINE.validate_pack(
                script=script, provider=provider, root=root, actions=headings,
                maintainer_only_shared_reference_names=frozenset(),
                utility_skills=frozenset(), curated_role_skills=frozenset(),
            )
            assert (result.checks, result.errors) == (4, errors)


@pytest.mark.parametrize("validator", VALIDATORS)
def test_state_contract_declarations_have_source_scope(validator: Path) -> None:
    module = _load(validator, f"state_contract_registration_{validator.parent.parent.name}")
    declarations = module._SOURCE_STATE_CONTRACT_ACTIONS
    assert len(declarations) == (5 if module.PROVIDER == "codex" else 12)
    for declaration in declarations:
        registrations = tuple(scope for scope, group in module.ACTIONS
                              for action in group if action == declaration)
        assert registrations == ("dev_repo",), declaration


@pytest.mark.parametrize(
    "skill",
    [
        "github-pr-review-bot", "implementation-to-theory", "post-spawn-cleanup",
        "repo-cleanup", "scientific-software-engineer", "vcpkg-ports-updater", "future-skill",
    ],
)
@pytest.mark.parametrize(
    ("dev_repo", "owned", "blocked"),
    [(True, False, True), (False, True, True), (False, False, False)],
    ids=("source-discovery", "installed-owned", "installed-foreign"),
)
def test_codex_skill_metadata_checks_catalog_without_claiming_foreign_skills(
    tmp_path, skill, dev_repo, owned, blocked,
):
    from dataclasses import replace

    module = _load(VALIDATORS[0], "codex_metadata_catalog")
    runtime = module._ENGINE
    layout = runtime.detect_layout(VALIDATORS[0], "codex", ROOT)
    agents_text = f"## Common skills\n\n- ${skill}\n" if owned else ""
    layout = replace(layout, skills=tmp_path, agents_text=agents_text, dev_repo=dev_repo)
    validator = runtime.Validator(layout)
    folder = tmp_path / skill
    folder.mkdir()
    (folder / "SKILL.md").write_text(
        f"---\nname: {skill}\ndescription: |\n  multiline.\n---\n", encoding="utf-8"
    )
    actions = tuple(runtime._applicable_actions(module.ACTIONS, layout))
    for action in actions:
        if action[:2] == ("direct", "codex_skill_metadata"):
            runtime._direct(
                validator, *action[1:], maintainer_only_shared_reference_names=frozenset(),
                utility_skills=frozenset(), curated_role_skills=frozenset(),
                common_skill_pin_names=frozenset(),
            )
    assert validator.checks == 4
    assert (validator.errors > 0) == blocked


@pytest.mark.parametrize(
    "path",
    (
        ROOT / "src.codex/skills/second-opinion/SKILL.md",
        ROOT / "adapters/claude/commands/agents-second-opinion.md",
    ),
)
def test_consultant_reporting_uses_memory_only_normalization(path):
    text = path.read_text(encoding="utf-8")
    assert "Otherwise rewrite the effective file" not in text
    assert "When reading, creating, or rewriting" not in text
    assert "normalize it to the current canonical format in the same scope" not in text
    assert "Do not change configuration files when reporting status." in text
    assert "each key resolves to the highest-priority layer that defines it" in text


@pytest.mark.parametrize(
    "frontmatter",
    [
        "---\nname: fixture\ndescription: false\n---\n",
        "---\nname: fixture\ndescription: null\n---\n",
        "---\nname: fixture\ndescription: [x]\n---\n",
        "---\nname: fixture\ndescription: {x: y}\n---\n",
        "---\nname: fixture\ndescription: 24\n---\n",
        "---\nname: fixture\ndescription: whitespace --- fake fence\n",
        "---\nname: fixture\ndescription: real\n--- trailing text\n",
        "--- title\nname: fixture\ndescription: real\n---\n",
        "---\nname: fixture\ndescription: first\ndescription: second\n---\n",
    ],
)
def test_skill_metadata_requires_exact_fences_and_string_fields(tmp_path, frontmatter):
    module = _load(VALIDATORS[0], "codex_bad_metadata")
    path = tmp_path / "SKILL.md"
    path.write_text(frontmatter, encoding="utf-8")
    assert not module._ENGINE.skill_frontmatter_valid(path, "fixture")


def test_codex_description_budget_uses_the_fenced_quoted_value(tmp_path):
    from dataclasses import replace

    module = _load(VALIDATORS[0], "codex_quoted_metadata")
    runtime = module._ENGINE
    layout = runtime.detect_layout(VALIDATORS[0], "codex", ROOT)
    folder = tmp_path / "fixture"
    folder.mkdir()
    body = folder / "SKILL.md"
    body.write_text(
        '---\nname: fixture\ndescription: "alpha --- beta" # comment\n---\n'
        'description: not metadata\n', encoding="utf-8"
    )
    assert runtime.skill_frontmatter_valid(body, "fixture")
    validator = runtime.Validator(replace(layout, skills=tmp_path))
    validator.check_skill_frontmatter_yaml("fixture")
    validator.check_skill_description_budget("14", "14", "fixture")
    assert validator.checks == 4
    assert validator.errors == 0


@pytest.mark.parametrize(
    "content",
    [
        b"---\nname: fixture\ndescription:no separator\n---\n",
        b"---\nname: fixture\ndescription: valid\nlicense: [\n---\n",
        b"---\nname: fixture\vdescription: valid\n---\n",
        b"---\nname: fixture\ndescription: broken \xff utf-8\n---\n",
    ],
)
def test_skill_metadata_rejects_malformed_physical_bytes(tmp_path, content):
    module = _load(VALIDATORS[0], "codex_malformed_metadata_bytes")
    path = tmp_path / "SKILL.md"
    path.write_bytes(content)
    assert not module._ENGINE.skill_frontmatter_valid(path, "fixture")


def test_skill_metadata_accepts_crlf_and_optional_metadata(tmp_path):
    module = _load(VALIDATORS[0], "codex_optional_metadata")
    path = tmp_path / "SKILL.md"
    path.write_bytes(
        b'---\r\nname: fixture\r\ndescription: "description"\r\n'
        b'license: Apache-2.0\r\nversion: 2\r\nmetadata: {"label": "probe"}\r\n---\r\n'
    )
    assert module._ENGINE.skill_frontmatter_valid(path, "fixture")

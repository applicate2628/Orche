from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
from pathlib import Path
import subprocess
import sys

import pytest

from _module_loading_support import load_module


ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / "src.codex/skills/qa-engineer/SKILL.md"
CLAUDE_AGENT = ROOT / "adapters/claude/agents/qa-engineer.md"
OWNER = ROOT / "scripts/mutate-work-item.py"
VALIDATOR = ROOT / "scripts/validate-work-item-state.py"
PRODUCER_DOC = ROOT / "docs/work-item-execution-tracking.md"
INSTALL = ROOT / "scripts/production_installer.py"
ROLE_HELPER = "create-current-bug-record"
OWNER_LINK = "../skills/qa-engineer/SKILL.md#bug-registry"


def _registry(text: str) -> str:
    return text.split("## Bug registry\n", 1)[1].split("## Bug status lifecycle\n", 1)[0]


def test_qa_default_creation_route_has_one_owner_and_preserves_existing_authority():
    common = _registry(COMMON.read_text(encoding="utf-8"))
    claude = _registry(CLAUDE_AGENT.read_text(encoding="utf-8"))
    assert ROLE_HELPER in common
    assert ROLE_HELPER not in claude
    assert claude.count(OWNER_LINK) == 1
    assert "dispatcher explicitly grants registry-write authority" in common
    assert "dispatcher explicitly grants registry-write authority" in claude
    assert "prefer the create-only lifecycle owner" in common
    assert "only for new open records" in common
    assert "actual selected helper" in common and "--help" in common
    assert "canonical" in common and "configured registry" in common
    assert "unavailable" in common and "existing authorized direct-write" in common
    assert "uncertain" in common and "do not retry by direct write" in common
    assert "does not authorize an edit, rebind, rename, removal, status transition" in common
    assert "boardProjection" in common and "completeContextInventory" in common
    assert "--expected-sha256" not in common


@pytest.mark.parametrize(
    ("provider", "pack", "roles"),
    (
        ("codex", ".agents", (
            ("src.codex/skills/ui-test-engineer/SKILL.md", "skills/ui-test-engineer/SKILL.md",
             "ui-test-engineer", "../qa-engineer/SKILL.md#bug-registry"),
            ("src.codex/skills/windows-gui-manual-testing/SKILL.md",
             "skills/windows-gui-manual-testing/SKILL.md", "windows-gui-manual-testing",
             "../qa-engineer/SKILL.md#bug-registry"),
        )),
        ("claude", ".claude", (
            ("adapters/claude/agents/ui-test-engineer.md", "agents/ui-test-engineer.md",
             "ui-test-engineer", OWNER_LINK),
            ("adapters/claude/agents/windows-gui-manual-testing.md",
             "agents/windows-gui-manual-testing.md", "windows-gui-manual-testing", OWNER_LINK),
            ("src.codex/skills/windows-gui-manual-testing/SKILL.md",
             "skills/windows-gui-manual-testing/SKILL.md", "windows-gui-manual-testing",
             "../qa-engineer/SKILL.md#bug-registry"),
        )),
    ),
)
def test_ui_registry_roles_resolve_one_canonical_creation_procedure(tmp_path, provider, pack, roles):
    # Exercise ordinary provider-relative file publication and links only.
    # Claude projects the actual canonical common skill from src.codex; its
    # dedicated historical witness is not an installed source owner.
    # The independently checked common procedure owns the actual create command.
    installer = load_module(INSTALL, f"ui_create_guidance_installer_{provider}")
    root = tmp_path / provider
    root.mkdir()
    common = Path(pack) / "skills/qa-engineer/SKILL.md"
    tx = installer._InstallTransaction([], enabled=True)
    with tx:
        owner = installer._CreateOnlyMutablePath(root, tx, dry_run=False)
        owner.create_file(common, COMMON.read_bytes())
        for source, role, _, _ in roles:
            owner.create_file(Path(pack) / role, (ROOT / source).read_bytes())
        tx.commit()

    for source, role, found_by, link in roles:
        installed = root / pack / role
        assert installed.read_bytes() == (ROOT / source).read_bytes()
        text = installed.read_text(encoding="utf-8")
        assert text.count(link) == 1
        procedure = (installed.parent / link.split("#", 1)[0]).resolve()
        assert procedure == (root / common).resolve()
        assert procedure.read_bytes() == COMMON.read_bytes()
        assert "prefer the create-only lifecycle owner" in _registry(procedure.read_text(encoding="utf-8"))
        assert f"found-by: {found_by}" in text
        assert "dispatcher explicitly grants registry-write authority" in text
        assert "sandbox permits that path" in text
        assert "before selecting its creation route" in text
        assert "existing authorized before-effect direct-write fallback" in text
        assert "never retry by direct write after a refusal or uncertain effect" in text
        assert ROLE_HELPER not in text  # The current selected helper belongs to the common QA procedure.

    if provider == "claude":
        selected = root / pack / "skills/windows-gui-manual-testing/SKILL.md"
        historical = ROOT / "adapters/claude/skills/windows-gui-manual-testing/SKILL.md"
        assert selected.read_bytes() != historical.read_bytes()


@pytest.mark.parametrize(
    ("provider", "pack", "helper_from_skill"),
    (
        ("codex", ".agents", "../lead/scripts/mutate-work-item.py"),
        ("claude", ".claude", "../../agents/scripts/mutate-work-item.py"),
    ),
)
def test_ordinary_qa_copy_resolves_actual_creation_helper_without_runtime_reference_docs(
    tmp_path: Path, provider: str, pack: str, helper_from_skill: str,
):
    # Exercise the existing ordinary-file publication owner only on controlled
    # synthetic pack paths; this is not a live installation or a new installer route.
    installer = load_module(INSTALL, f"qa_create_discovery_installer_{provider}")
    assert OWNER.name in installer.RUNTIME_HELPERS and VALIDATOR.name in installer.RUNTIME_HELPERS
    root = tmp_path / provider
    root.mkdir()
    relative_skill = Path(pack) / "skills/qa-engineer"
    helper = (
        Path(pack) / "skills/lead/scripts/mutate-work-item.py"
        if provider == "codex" else Path(pack) / "agents/scripts/mutate-work-item.py"
    )
    transaction = installer._InstallTransaction([], enabled=True)
    with transaction:
        owner = installer._CreateOnlyMutablePath(root, transaction, dry_run=False)
        owner.create_tree(relative_skill, COMMON.parent)
        owner.create_file(helper, OWNER.read_bytes())
        owner.create_file(helper.with_name(VALIDATOR.name), VALIDATOR.read_bytes())
        schema = Path("shared/schemas/agent-runs.schema.json")
        owner.create_file(helper.parent.parent / schema, (ROOT / schema).read_bytes())
        if provider == "claude":
            owner.create_file(Path(pack) / "agents/qa-engineer.md", CLAUDE_AGENT.read_bytes())
        transaction.commit()

    skill = root / relative_skill / "SKILL.md"
    installed_common = skill.read_bytes()
    assert installed_common == COMMON.read_bytes()
    assert not skill.is_symlink()
    text = _registry(installed_common.decode("utf-8"))
    assert helper_from_skill in text
    selected_helper = (skill.parent / helper_from_skill).resolve()
    assert selected_helper == (root / helper).resolve()
    assert selected_helper.read_bytes() == OWNER.read_bytes()
    if provider == "claude":
        entry = root / pack / "agents/qa-engineer.md"
        assert OWNER_LINK in _registry(entry.read_text(encoding="utf-8"))
        assert (entry.parent / OWNER_LINK.split("#", 1)[0]).resolve() == skill.resolve()
    assert not (root / "docs").exists()
    assert not (root / "shared/references").exists()
    result = subprocess.run(
        [sys.executable, "-B", str(selected_helper), ROLE_HELPER, "--help"],
        cwd=root, env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert ROLE_HELPER in result.stdout
    assert "--record-file" in result.stdout and "--apply" in result.stdout
    assert "--expected-sha256" not in result.stdout

    commands = [
        command for command in re.findall(r"`(python <helper> [^`]+)`", text)
        if "--apply" in command
    ]
    assert len(commands) == 1, "one canonical applied creation command"
    _exercise_documented_creation(commands[0], root, selected_helper)


def _exercise_documented_creation(command: str, root: Path, helper: Path) -> None:
    # Execute the published argv order, substituting only its example values.
    bugs = root / "work-items" / "bugs"
    bugs.mkdir(parents=True)
    scratch = root / ".scratch"
    scratch.mkdir()
    proposal = scratch / "proposed.md"
    slug = "qa-created"
    expected = (
        "# Bug: qa-created\n\n"
        "- id: qa-created\n"
        "- context: task-a\n"
        "- status: open\n"
        "- severity: medium\n"
        "Synthetic documented command.\n"
    ).encode("utf-8")
    proposal.write_bytes(expected)
    replacements = {
        "<helper>": str(helper),
        "<repository>": str(root),
        "<id>": slug,
        "<bug-slug>": slug,
        "<proposal>": str(proposal),
        "<proposed-markdown>": str(proposal),
    }
    argv = shlex.split(command)
    assert argv[0] == "python"
    result = subprocess.run(
        [sys.executable, "-B", *(replacements.get(token, token) for token in argv[1:])],
        cwd=root, env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    receipt = json.loads(result.stdout)
    assert receipt["state"] == "created"
    assert receipt["afterContext"] == "task-a"
    assert receipt["afterSha256"] == hashlib.sha256(expected).hexdigest()
    assert receipt["boardProjection"] == "not-refreshed"
    assert receipt["completeContextInventory"] is False
    assert (bugs / f"{slug}.md").read_bytes() == expected


def test_producer_docs_example_creates_canonical_record(tmp_path: Path):
    # Exercise the exact repository-relative helper and root used by the example.
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    helper = scripts / OWNER.name
    helper.write_bytes(OWNER.read_bytes())
    (scripts / VALIDATOR.name).write_bytes(VALIDATOR.read_bytes())
    schema = Path("shared/schemas/agent-runs.schema.json")
    (tmp_path / schema).parent.mkdir(parents=True)
    (tmp_path / schema).write_bytes((ROOT / schema).read_bytes())
    command = re.search(
        r"^python scripts/mutate-work-item\.py [^\r\n]*create-current-bug-record[^\r\n]*--apply$",
        PRODUCER_DOC.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert command is not None
    _exercise_documented_creation(command.group(), tmp_path, helper)

"""Offline contract checks for the planning-only Antigravity role preview."""
import json
from pathlib import Path
import tomllib

import pytest

from _module_loading_support import load_module

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = load_module(ROOT / "scripts/installation/antigravity_roles.py", "agy_roles_preview")


def test_preview_keeps_the_canonical_planner_and_declares_only_the_messaging_tool():
    role = tomllib.loads((ROOT / "src.codex/agents/planner.toml").read_text(encoding="utf-8"))
    skill = (ROOT / "src.codex/skills/planner/SKILL.md").read_text(encoding="utf-8")
    frontmatter, body = ADAPTER.render_planner(ROOT).removeprefix("---\n").split("\n---\n", 1)

    assert frontmatter.splitlines() == [
        "name: orche-planner",
        f"description: {json.dumps(role['description'], ensure_ascii=False)}",
        "mainAgent: false",
        "subagent: true",
        "excludeDefaultComponents: true",
        "inheritMcp: false",
        "inheritCustomizations: false",
        'commandExecutionPolicy: "off"',
        "tools:",
        "  - send_message",
    ]
    assert "send_message" in body
    assert body.endswith(skill.split("\n---\n", 1)[1])


def test_preview_refuses_a_writable_planner_registration(tmp_path):
    source = tmp_path / "src.codex/agents/planner.toml"
    source.parent.mkdir(parents=True)
    source.write_text(
        'name = "planner"\ndescription = "Planner"\nsandbox_mode = "workspace-write"\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="read-only planner"):
        ADAPTER.render_planner(tmp_path)

"""Offline qualification of the installed-scope Antigravity packet roles."""

import json
from pathlib import Path

import pytest

from _module_loading_support import load_module

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = load_module(ROOT / "scripts/installation/antigravity_roles.py", "agy_packet_roles")


PACKETS = {
    "algorithm-scientist": ("algorithm-design", "One bounded formal problem and its accepted assumptions."),
    "computational-scientist": ("modeling", "Modeling only; scientific conformance review is outside this slice."),
    "product-analyst": ("product-brief", "Only approved evidence excerpts and their metric context."),
    "ux-designer": ("static-ux-design", "Dynamic UX requires the supplied canonical UI continuity contract and is not qualified here."),
    "security-engineer": ("defensive-design", "Require redacted trust boundaries and control requirements, not credentials."),
    "reliability-engineer": ("reliability-design", "Unexercised recovery remains unverified, not observed."),
}
SECTIONS = ("Input contract", "Return exactly one artifact", "Gate")


@pytest.mark.parametrize("role", PACKETS)
def test_packet_role_narrows_dispatch_and_uses_canonical_sections(role):
    mode, scope = PACKETS[role]
    catalog = json.loads((ROOT / "shared/role-routing-policy.v1.json").read_text(encoding="utf-8"))
    output = ADAPTER.render_packet_role(ROOT, catalog, role, mode)
    header, prompt = output.removeprefix("---\n").split("\n---\n", 1)
    canonical = (ROOT / "src.codex/skills" / role / "SKILL.md").read_text(encoding="utf-8")
    description = json.loads(next(line for line in canonical.splitlines()
                                  if line.startswith("description: ")).removeprefix("description: "))
    assert header.splitlines() == [
        f"name: orche-{role}",
        f"description: {json.dumps(f'Only for an assigned {mode} packet. {description}', ensure_ascii=False)}",
        "mainAgent: false",
        "subagent: true",
        "excludeDefaultComponents: true",
        "inheritMcp: false",
        "inheritCustomizations: false",
        'commandExecutionPolicy: "off"',
        "tools:",
        "  - send_message",
    ]
    assert prompt.count(scope) == 1 and f"Required mode: {mode}" in prompt
    assert "Return BLOCKED if the mode or required inputs are missing" in prompt
    assert "Do not fetch evidence, run commands, edit files, or delegate" in prompt
    assert "planned checks are not observed results" in prompt
    if role == "algorithm-scientist":
        assert "scoped verdict" not in prompt, "the design packet must not instruct the agent to issue a review verdict"
    for heading in SECTIONS:
        block = canonical.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0].strip()
        assert f"## {heading}\n\n{block}" in prompt


def test_bundle_is_deterministic_and_contains_only_enabled_packet_roles():
    files = ADAPTER.plugin_payloads(ROOT, "orchestrarium-roles")
    expected = {Path("agents/orche-planner.md"), *(Path(f"agents/orche-{role}.md") for role in PACKETS)}
    assert set(files) == {Path("plugin.json"), *expected}
    assert tuple(files)[-1] == Path("plugin.json")
    assert json.loads(files[Path("plugin.json")])["version"] == "0.2.0"
    assert all(b"\nsubagent: true\n" in files[role] for role in expected)
    assert ADAPTER.plugin_payloads(ROOT, "orchestrarium-roles") == files


@pytest.mark.parametrize(
    ("role", "mode"),
    [
        ("external-worker", "packet"),
        ("consultant", "packet"),
        ("../planner", "packet"),
        ("ux-designer", "dynamic-ux-design"),
        ("computational-scientist", "scientific-conformance-review"),
    ],
)
def test_outside_packet_scope_is_rejected_before_reading_sources(tmp_path, role, mode):
    with pytest.raises(ValueError, match="unsupported packet role or mode"):
        ADAPTER.render_packet_role(tmp_path, {}, role, mode)


@pytest.mark.parametrize(
    ("catalog", "skill", "reason"),
    [
        ({"roles": {}, "skillOnlyRoles": {}}, "", "canonical catalog"),
        (
            {"roles": {"algorithm-scientist": {}}, "skillOnlyRoles": {"algorithm-scientist": {}}},
            "",
            "canonical catalog",
        ),
        (
            {"roles": {"algorithm-scientist": {}}, "skillOnlyRoles": {}},
            '---\nname: unrelated\ndescription: "Unexpected owner"\n---\n',
            "canonical skill identity",
        ),
        (
            {"roles": {"algorithm-scientist": {}}, "skillOnlyRoles": {}},
            '---\nname: algorithm-scientist\ndescription: "Valid identity"\n---\n',
            "canonical packet sections",
        ),
    ],
)
def test_ambiguous_or_incomplete_source_contract_is_not_projected(tmp_path, catalog, skill, reason):
    canonical = tmp_path / "src.codex/skills/algorithm-scientist/SKILL.md"
    canonical.parent.mkdir(parents=True)
    canonical.write_text(skill, encoding="utf-8")
    with pytest.raises(ValueError, match=reason):
        ADAPTER.render_packet_role(tmp_path, catalog, "algorithm-scientist", "algorithm-design")

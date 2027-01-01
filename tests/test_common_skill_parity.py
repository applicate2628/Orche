"""Canonical live skill ownership and frozen historical snapshot contracts."""
from __future__ import annotations

import importlib
import re
import shutil
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
LIVE_PACKS = ("adapters/claude", "src.codex")
GENERALIZE_SKILL = "generalize-from-instance"
GENERALIZE_BODY_SHA256 = "c55e0d9389abce424e778c41816127c76948d67d92233e9afb26ab4d92cfaf97"
IMPLEMENTATION_TO_THEORY_SKILL = "implementation-to-theory"
IMPLEMENTATION_TO_THEORY_SHA256 = "eeadb535e12e4102a43291cb7544f9d1396a6fcfa4c9bf5079e41334299b58ae"
IMPLEMENTATION_TO_THEORY_BODY_SHA256 = (
    "2a62f5489701d38a7252a9f3964a8b31f7fd064893075b95da34d17a5855bb78"
)

ACCEPTED_CANONICAL_WITH_FROZEN_MIGRATION_WITNESS = {
    'bug-hunting': {
        'adapters/claude': '56c6ed8a5a590559bdf29409102b2b8b654bf73c7be2b4ef23c4d2c74e019232',
        'src.codex': '44be3608e385047e891fc63b96e196b3980fed3775c37aa0d3b096c40f106e6a',
    },
    'analyzing-video-bugs': {
        'adapters/claude': '5998cc2273e3c2f0994f2d1ae6dd22dbc7916bf1689ece5f5ea8ef7034cde603',
        'src.codex': '2346f3f55e327877552e5db2a6c57f1475a23aeb46c46d44340104ad187d996f',
    },
    'repo-cleanup': {
        'adapters/claude': '942d2eed5941b4468b28fcb8c89d3ac03416d963c598613c0e8e3cb5553b2616',
        'src.codex': '6da4714557cae88de6ac967e52e7fc89ad852d8e279e441fcdef70b7432f231f',
    },
    'vak-dissertation-review': {
        'adapters/claude': 'e259d114a1ea2372d9152a07445aeba82c51493b9caf7b39f3b6b96678e9b261',
        'src.codex': 'f90272c29b7cb3cc61c38cd82627aec3c36fcd82066ab5ee7e39354c9827658b',
    },
    'vcpkg-builder': {
        'adapters/claude': '72208f4bec6ebf30eb49e99da12cc4e3cef6ef2572bb1583232a5fb1ebe791dc',
        'src.codex': '0b250657452a93a77bcb73a3796f2d6795ba727e239bf47676639016467f0cc0',
    },
    'vcpkg-ports-updater': {
        'adapters/claude': '17aedafce43a1de5c0917e2a14cba131fcd5dcccca67902ad42852108d90816f',
        'src.codex': 'bd1ca0e83dafd29a4cb2b2486ee2e9058764f396702f7bd45b72dfe719711734',
    },
    'windows-gui-manual-testing': {
        'adapters/claude': '7dd186bbeee1fab2eb44e2d4f1c4772ffea87d918605efdcc00a5a8fb3c272b8',
        'src.codex': '73039fa8c432172e3c24924ecc5c4ab70db1593896411f3b23c2e1d65de0264c',
    },
}


# Migration evidence is frozen. Adding a live skill does not create a past
# version of it. Keep checking every witness present before that separation.
HISTORICAL_COMMON_SKILLS = frozenset(ACCEPTED_CANONICAL_WITH_FROZEN_MIGRATION_WITNESS) | {
    "post-spawn-cleanup", "mathtype-book-page", "manual-repo-transfer",
    "github-pr-review-bot", "explain-simply", GENERALIZE_SKILL,
    IMPLEMENTATION_TO_THEORY_SKILL, "scientific-exposition",
}


def _source_packs(name: str) -> tuple[str, ...]:
    return LIVE_PACKS if name in HISTORICAL_COMMON_SKILLS else ("src.codex",)


def _runtime():
    return importlib.import_module("scripts.skill_pack_validator_runtime")


def _common_skills(root: Path = ROOT) -> tuple[str, ...]:
    """Return live membership from its sole owner: the shared spine."""
    spine = (root / "shared/AGENTS.shared.md").read_text(encoding="utf-8")
    match = re.search(r"^## Common skills\b.*?\bSet:\s*(.+?)\.", spine, re.S | re.M)
    assert match, "could not find the '## Common skills' Set: line in the spine"
    names = re.findall(r"`\$([a-z][a-z0-9-]+)`", match.group(1))
    assert names, "no `$skill` tokens parsed from the spine Common skills Set line"
    return tuple(names)


def _skill(root: Path, pack: str, name: str) -> Path:
    return root / pack / "skills" / name / "SKILL.md"


def _assert_frontmatter(path: Path, label: str) -> None:
    head = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n").decode(
        "utf-8", "replace"
    )
    assert head.startswith("---\n"), f"{label}: missing YAML frontmatter"
    parts = head.split("\n---\n", 1)
    assert len(parts) == 2, f"{label}: unterminated YAML frontmatter"
    frontmatter = parts[0]
    assert "name:" in frontmatter and "description:" in frontmatter, (
        f"{label}: frontmatter needs name + description"
    )


def _live_common_skill_hashes(root: Path = ROOT) -> dict[str, dict[str, str]]:
    digest = getattr(_runtime(), "common_skill_body_sha256", None)
    assert callable(digest), "canonical public common-skill body digest is missing"
    result: dict[str, dict[str, str]] = {}
    for name in _common_skills(root):
        hashes: dict[str, str] = {}
        for pack in _source_packs(name):
            path = _skill(root, pack, name)
            assert path.is_file(), f"live common-skill {name} missing from {pack}"
            _assert_frontmatter(path, f"{pack}/{name}")
            hashes[pack] = digest(path.read_bytes())
        # These source-owned updates retain exact historical migration witnesses.
        # Do not overwrite those witnesses or accept an unpinned body difference.
        accepted = ACCEPTED_CANONICAL_WITH_FROZEN_MIGRATION_WITNESS.get(name)
        if accepted is not None:
            assert hashes == accepted, f"{name} canonical or historical body drifted: {hashes}"
            result[name] = hashes
            continue
        result[name] = hashes
    return result


def _assert_authoritative_status(root: Path = ROOT) -> None:
    readme = (root / "README.md").read_text(encoding="utf-8")
    install = (root / "INSTALL.md").read_text(encoding="utf-8")
    assert "](INSTALL.md#quick-install)" in readme
    header = "| Client | Setup |"
    assert readme.splitlines().count(header) == 1, "README needs one client setup table"
    section = readme.partition(f"\n{header}\n")[2]
    table = [header, *section.partition("\n\n")[0].splitlines()]
    assert table[1:2] == ["| --- | --- |"]
    expected = {
        "Antigravity": "INSTALL.md#antigravity-native-startup",
        "Claude Code": "INSTALL.md#claude-code-install-details",
        "Codex": "INSTALL.md#codex-install-details",
    }
    for row in table[2:]:
        match = re.fullmatch(r"\| ([^|]+) \| \[([^\[\]|]+)\]\(([^()|]+)\) \|", row)
        assert match, f"README client membership drifted: {row}"
        client, label, destination = match.groups()
        assert expected.pop(client, None) == destination, f"README client membership drifted: {row}"
        # Setup copy can vary, but it must not assign a primary role.
        assert label.strip() and not re.search(r"\bprimary\b", label, re.I), (
            f"README client membership drifted: {row}"
        )
    assert not expected, f"README client membership drifted: missing {sorted(expected)}"
    for heading in ("Quick install", "Antigravity native startup", "Claude Code install details", "Codex install details"):
        assert f"## {heading}" in install.splitlines(), f"missing INSTALL destination: {heading}"
    assert _runtime().installer_choices_are_supported_production_packs(root), (
        "installer client membership drifted"
    )


def _copy_contract_tree(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    for relative_path in (
        "shared/AGENTS.shared.md",
        "README.md",
        "INSTALL.md",
        "install.py",
        "scripts/installation/clients.py",
    ):
        source = ROOT / relative_path
        target = root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    for name in _common_skills():
        for pack in _source_packs(name):
            source = _skill(ROOT, pack, name)
            target = _skill(root, pack, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    return root


def _add_live_name(root: Path, name: str) -> None:
    spine = root / "shared/AGENTS.shared.md"
    text = spine.read_text(encoding="utf-8")
    text, replacements = re.subn(
        r"(## Common skills.*?\bSet:\s*)",
        rf"\1`${name}`, ",
        text,
        count=1,
        flags=re.DOTALL,
    )
    assert replacements == 1
    spine.write_text(text, encoding="utf-8")


def test_common_skill_sources_are_present_and_well_formed() -> None:
    hashes = _live_common_skill_hashes()
    assert tuple(hashes) == _common_skills()
    assert HISTORICAL_COMMON_SKILLS <= hashes.keys()


def test_generalize_from_instance_is_registered_on_every_common_surface() -> None:
    assert GENERALIZE_SKILL in _common_skills()

    for pack in LIVE_PACKS:
        assert _skill(ROOT, pack, GENERALIZE_SKILL).is_file()
    install = (ROOT / "INSTALL.md").read_text(encoding="utf-8")
    token = f"`${GENERALIZE_SKILL}`"
    assert token in install


def test_generalize_from_instance_bodies_match_the_source_pin() -> None:
    digest = _runtime().common_skill_body_sha256
    bodies = {
        pack: _skill(ROOT, pack, GENERALIZE_SKILL).read_bytes()
        for pack in LIVE_PACKS
    }
    assert len(set(bodies.values())) == 1
    assert {digest(body) for body in bodies.values()} == {GENERALIZE_BODY_SHA256}


def test_generalize_from_instance_has_no_private_case_or_absolute_path_anchor() -> None:
    body = _skill(ROOT, "src.codex", GENERALIZE_SKILL).read_text(encoding="utf-8")
    assert "vfem" not in body.casefold()
    private_absolute_paths = re.findall(
        r"(?im)(?:\b[a-z]:[\\/]|/(?:home|users)/[^/\s]+/)",
        body,
    )
    assert not private_absolute_paths


def test_implementation_to_theory_import_is_provider_neutral_and_catalogued() -> None:
    digest = _runtime().common_skill_body_sha256
    paths = {
        pack: _skill(ROOT, pack, IMPLEMENTATION_TO_THEORY_SKILL)
        for pack in LIVE_PACKS
    }
    for pack, path in paths.items():
        assert path.is_file(), f"{pack}/{IMPLEMENTATION_TO_THEORY_SKILL} missing"
        _assert_frontmatter(path, f"{pack}/{IMPLEMENTATION_TO_THEORY_SKILL}")

    payloads = {pack: path.read_bytes() for pack, path in paths.items()}
    assert len(set(payloads.values())) == 1
    assert {__import__("hashlib").sha256(body).hexdigest() for body in payloads.values()} == {
        IMPLEMENTATION_TO_THEORY_SHA256
    }
    assert {digest(body) for body in payloads.values()} == {
        IMPLEMENTATION_TO_THEORY_BODY_SHA256
    }

    body = payloads["src.codex"].decode("utf-8")
    assert not re.findall(
        r"(?im)(?:\b[a-z]:[\\/]|/(?:home|users)/[^/\s]+/|vfem|nabla|dima_|onedrive|orchestrator)",
        body,
    )
    token = f"`${IMPLEMENTATION_TO_THEORY_SKILL}`"
    assert token in (ROOT / "shared/references/spine/common-skills.md").read_text(
        encoding="utf-8"
    )
    assert token in (ROOT / "INSTALL.md").read_text(encoding="utf-8")


def test_live_add_changes_only_live_membership(tmp_path: Path) -> None:
    root = _copy_contract_tree(tmp_path)
    _add_live_name(root, "fixture-live")
    path = _skill(root, "src.codex", "fixture-live")
    path.parent.mkdir(parents=True)
    path.write_text(
        "---\nname: fixture-live\ndescription: new fixture\n---\nbody\n",
        encoding="utf-8",
    )
    assert "fixture-live" in _live_common_skill_hashes(root)


def test_missing_historical_witness_is_not_a_new_skill(tmp_path: Path) -> None:
    root = _copy_contract_tree(tmp_path)
    _skill(root, "adapters/claude", "explain-simply").unlink()
    with pytest.raises(AssertionError, match="explain-simply missing from adapters/claude"):
        _live_common_skill_hashes(root)


def _projection_plan(root: Path, target: Path):
    from test_hook_runtime_transactions import production_installer as installer
    canonical = root / "src.codex/skills"
    projection = target / ".claude/skills"
    plan = installer._preflight_claude_skill_projections(
        canonical, root / 'adapters/claude/skills', target / ".agents/skills", projection,
    )
    return installer, canonical, projection, plan


def test_current_claude_projection_consumes_canonical_skill_source(tmp_path: Path) -> None:
    root = _copy_contract_tree(tmp_path)
    installer, canonical, projection, plan = _projection_plan(root, tmp_path / "target")
    assert {item.name for item in plan} == set(_common_skills(root))
    for item in plan:
        assert item.canonical_digest == installer._tree_sha256(canonical / item.name)
        assert item.canonical_target == tmp_path / "target/.agents/skills" / item.name
        assert item.action == "create"
    installer._assert_skill_projection_plan_current(
        plan, canonical, projection, failure_id="TEST-PROJECTION-DRIFT",
    )


@pytest.mark.parametrize("pack", LIVE_PACKS)
def test_canonical_mutation_invalidates_plan_but_historical_body_is_not_live(
    tmp_path: Path, pack: str,
) -> None:
    root = _copy_contract_tree(tmp_path)
    installer, canonical, projection, plan = _projection_plan(root, tmp_path / "target")
    path = _skill(root, pack, "mathtype-book-page")
    path.write_bytes(path.read_bytes() + b"\nmutated source body\n")
    if pack == "src.codex":
        with pytest.raises(ValueError, match="TEST-PROJECTION-DRIFT: preflight drift mathtype-book-page"):
            installer._assert_skill_projection_plan_current(
                plan, canonical, projection, failure_id="TEST-PROJECTION-DRIFT",
            )
    else:
        installer._assert_skill_projection_plan_current(
            plan, canonical, projection, failure_id="TEST-PROJECTION-DRIFT",
        )


@pytest.mark.parametrize(
    ("pack", "relative_path", "validator"),
    (
        ("src.codex", "skills/bug-hunting/SKILL.md", _live_common_skill_hashes),
    ),
)
def test_class_specific_frontmatter_fails_in_its_own_owner(
    tmp_path: Path,
    pack: str,
    relative_path: str,
    validator,
) -> None:
    root = _copy_contract_tree(tmp_path)
    path = root / pack / relative_path
    text = path.read_text(encoding="utf-8")
    text, replacements = re.subn(r"^description:.*$", "", text, count=1, flags=re.MULTILINE)
    assert replacements == 1
    path.write_text(text, encoding="utf-8")
    with pytest.raises(AssertionError, match="frontmatter needs name \\+ description"):
        validator(root)


def test_authoritative_status_preserves_production_class() -> None:
    _assert_authoritative_status()


@pytest.mark.parametrize(
    ("relative_path", "needle", "replacement", "failure"),
    (
        (
            "README.md",
            "| Codex | [Install](INSTALL.md#codex-install-details) |",
            "| Codex | [Install](INSTALL.md#claude-code-install-details) |",
            "README client membership drifted",
        ),
        (
            "README.md",
            "| Claude Code | [Install]",
            "| Other | [Install]",
            "README client membership drifted",
        ),
        (
            "scripts/installation/clients.py",
            '"id": "claude", "label": "Claude Code", "primary": False,',
            '"id": "claude", "label": "Claude Code", "primary": True,',
            "installer client membership drifted",
        ),
        (
            "scripts/installation/clients.py",
            '"id": "antigravity", "label": "Antigravity", "command": "agy", "primary": False,',
            '"id": "antigravity", "label": "Antigravity", "command": "agy", "primary": True,',
            "installer client membership drifted",
        ),
        (
            "README.md",
            "| Antigravity | [Native startup]",
            "| Antigravity | [Primary]",
            "README client membership drifted",
        ),
        (
            "INSTALL.md",
            "## Codex install details",
            "## Renamed details",
            "missing INSTALL destination",
        ),
        (
            "README.md",
            "| Client | Setup |\n| --- | --- |",
            "| Client | Setup |\n| --- | --- |\n| Other | [Install](INSTALL.md#codex-install-details) |",
            "README client membership drifted",
        ),
    ),
)
def test_authoritative_status_mutation_does_not_redefine_production_membership(
    tmp_path: Path,
    relative_path: str,
    needle: str,
    replacement: str,
    failure: str,
) -> None:
    root = _copy_contract_tree(tmp_path)
    path = root / relative_path
    text = path.read_text(encoding="utf-8")
    if relative_path == "README.md":
        # Give these mutation fixtures stable labels independent of current copy.
        for client, label in (("Antigravity", "Native startup"), ("Claude Code", "Install"), ("Codex", "Install")):
            text, count = re.subn(rf"^\| {client} \| \[[^\]]+\]", f"| {client} | [{label}]", text, flags=re.M)
            assert count == 1
        path.write_text(text, encoding="utf-8")
    _assert_authoritative_status(root)
    assert needle in text
    path.write_text(text.replace(needle, replacement, 1), encoding="utf-8")
    with pytest.raises(AssertionError, match=failure):
        _assert_authoritative_status(root)


def test_doc_common_skill_lists_match_the_spine_owner() -> None:
    names = _common_skills()
    assert len(names) == len(set(names)), "duplicate skill in the shared catalog"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Currently shipped:" not in readme
    assert not re.search(r"^- `\$[a-z][a-z0-9-]+`", readme, re.M), (
        "the storefront must not duplicate the shared skill inventory"
    )

    claude_md = (ROOT / 'adapters/claude/CLAUDE.md').read_text(encoding="utf-8")
    assert "## Common skills" not in claude_md
    assert not re.search(
        r"common-skills \((`\$[a-z0-9-]+`(?:,\s*`\$[a-z0-9-]+`)*)\)", claude_md
    ), "the Claude delta must import the shared common-skill inventory"


@pytest.mark.parametrize("catalog", [
    "CLIENTS = ((\"codex\", \"Codex\"),)",
    "CLIENTS = ((\"grok\", \"Grok\"),)",
    "CLIENTS = load_clients()",
    "CLIENTS = ((\"codex\", \"Codex\"), (\"claude\", \"Claude Code\"))\nCLIENTS = ()",
    "CLIENTS = (",
])
def test_installer_catalog_rejects_missing_dynamic_or_duplicate_inventory(tmp_path, catalog):
    (tmp_path / "install.py").write_text(catalog, encoding="utf-8")
    assert not _runtime().installer_choices_are_supported_production_packs(tmp_path)


def test_installer_catalog_inspection_does_not_execute_entrypoint(tmp_path):
    (tmp_path / "install.py").write_text(
        'CLIENTS = (("codex", "Codex"), ("claude", "Claude Code"))\n'
        'raise AssertionError("entrypoint must not run during inspection")\n',
        encoding="utf-8",
    )
    assert _runtime().installer_choices_are_supported_production_packs(tmp_path)

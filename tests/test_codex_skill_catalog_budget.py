"""Check skill-catalog estimates and verified runtime observations.

Historical estimates are non-binding risk diagnostics. Direct runtime evidence
may establish omitted identities or shortened descriptions; unavailable runtime
evidence remains unverified. The live test requires explicit authorization.
"""

from __future__ import annotations

import hashlib
import os
import runpy
import subprocess
import sys
import json
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
VALIDATOR = REPO_ROOT / "scripts" / "validate-codex-skill-catalog-budget.py"
REPO_SKILLS = REPO_ROOT / "src.codex" / "skills"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(VALIDATOR), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _module():
    return runpy.run_path(str(VALIDATOR))


def _write_skill(root: Path, name: str, description: str) -> Path:
    skill_dir = root / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_md = skill_dir / "SKILL.md"
    skill_md.write_text(
        f"---\nname: {name}\ndescription: \"{description}\"\n---\n\n# {name}\n",
        encoding="utf-8",
    )
    return skill_md


def _prompt_input(skills_text: str) -> str:
    return json.dumps(
        [
            {
                "role": "developer",
                "content": [{"type": "input_text", "text": skills_text}],
            }
        ]
    )


def _skills_text(root: Path, rows: list[tuple[str, str]]) -> str:
    rendered = [
        "<skills_instructions>",
        "## Skills",
        "### Skill roots",
        f"- `r0` = `{root.as_posix()}`",
        "### Available skills",
    ]
    rendered.extend(
        f"- {name}: {description} (file: r0/{name}/SKILL.md)"
        for name, description in rows
    )
    rendered.append("</skills_instructions>")
    return "\n".join(rendered)


def test_validator_script_exists() -> None:
    assert VALIDATOR.is_file(), f"validator missing: {VALIDATOR}"


def test_shipped_pack_has_required_runtime_metadata() -> None:
    module = _module()
    identities = module["_pack_identities"](REPO_SKILLS)
    assert identities
    assert identities == {name: name for name in module["_pack_names"](REPO_SKILLS)}


def test_runtime_observation_distinguishes_shortening_from_identity_omission(
    tmp_path: Path,
) -> None:
    repo_skills = tmp_path / "repo-skills"
    installed = tmp_path / "installed"
    _write_skill(repo_skills, "alpha", "full alpha description")
    _write_skill(repo_skills, "beta", "full beta description")
    _write_skill(installed, "alpha", "full alpha description")
    _write_skill(installed, "beta", "full beta description")
    module = _module()

    observed = module["parse_runtime_prompt_input"](
        _prompt_input(
            _skills_text(
                installed,
                [("alpha", "short alpha"), ("beta", "full beta description")],
            )
        ),
        repo_skills,
        installed,
    )

    assert observed.status == "shortened"
    assert observed.total_entries == 2
    assert observed.pack_expected == 2
    assert observed.pack_rendered == 2
    assert observed.shortened_count == 1
    assert observed.omitted_pack == ()

    # At a tight budget Codex 0.180 emits "name: (file: ...)".
    # A visible identity with no description must not mask a missing sibling.
    rendered = _skills_text(installed, [("alpha", "")]).replace("alpha:  (file:", "alpha: (file:")
    check = module["parse_runtime_prompt_input"]
    empty = check(_prompt_input(rendered), repo_skills, installed)
    assert empty.status == "omitted-pack"
    assert empty.omitted_pack == ("beta",)
    assert empty.shortened_count == 1
    assert empty.shortened_chars == len("full alpha description")
    for label in ("alpha", "other:", "plugin:alpha:"):
        wrong = rendered.replace("alpha: (file:", label + " (file:")
        assert check(_prompt_input(wrong), repo_skills, installed).status == "binding-failure"


def test_runtime_observation_fails_when_pack_identity_is_omitted(tmp_path: Path) -> None:
    repo_skills = tmp_path / "repo-skills"
    installed = tmp_path / "installed"
    _write_skill(repo_skills, "alpha", "alpha description")
    _write_skill(repo_skills, "beta", "beta description")
    _write_skill(installed, "alpha", "alpha description")
    module = _module()

    observed = module["parse_runtime_prompt_input"](
        _prompt_input(_skills_text(installed, [("alpha", "alpha description")])),
        repo_skills,
        installed,
    )

    assert observed.status == "omitted-pack"
    assert observed.omitted_pack == ("beta",)


def test_runtime_observation_does_not_credit_plugin_or_renamed_identity_collision(
    tmp_path: Path,
) -> None:
    repo_skills = tmp_path / "repo-skills"
    plugin = tmp_path / "plugin"
    pack_runtime = tmp_path / "pack-runtime"
    pack_runtime.mkdir()
    renamed = tmp_path / "renamed"
    _write_skill(repo_skills, "alpha", "pack alpha")
    _write_skill(plugin, "alpha", "plugin alpha")
    _write_skill(renamed, "alpha", "renamed alpha")
    (renamed / "alpha" / "SKILL.md").write_text(
        '---\nname: substitute\ndescription: "renamed alpha"\n---\n',
        encoding="utf-8",
    )
    module = _module()

    plugin_text = _skills_text(plugin, [("plugin:alpha", "plugin alpha")]).replace(
        "plugin:alpha/SKILL.md", "alpha/SKILL.md"
    )
    plugin_collision = module["parse_runtime_prompt_input"](
        _prompt_input(plugin_text),
        repo_skills,
        pack_runtime,
    )
    assert plugin_collision.status == "omitted-pack"
    assert plugin_collision.omitted_pack == ("alpha",)

    renamed_collision = module["parse_runtime_prompt_input"](
        _prompt_input(_skills_text(renamed, [("substitute", "renamed alpha")])),
        repo_skills,
        renamed,
    )
    assert renamed_collision.status == "binding-failure"
    assert renamed_collision.diagnostic == "CATALOG-RUNTIME-BINDING"


def test_runtime_observer_uses_exact_direct_argv_and_typed_execution_failure(
    tmp_path: Path,
) -> None:
    repo_skills = tmp_path / "repo-skills"
    repo_skills.mkdir()
    calls: list[tuple[list[str], dict]] = []

    def runner(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 7, "", "injected failure")

    observed = _module()["observe_runtime_catalog"](
        "codex", repo_skills, repo_skills, runner=runner
    )

    assert calls[0][0] == ["codex", "debug", "prompt-input"]
    assert calls[0][1]["shell"] is False
    assert observed.status == "execution-failure"
    assert observed.diagnostic == "CATALOG-RUNTIME-EXECUTION"


def test_runtime_observation_rejects_ambiguous_or_duplicate_catalogs(tmp_path: Path) -> None:
    repo_skills = tmp_path / "repo-skills"
    installed = tmp_path / "installed"
    _write_skill(repo_skills, "alpha", "alpha description")
    _write_skill(installed, "alpha", "alpha description")
    module = _module()
    block = _skills_text(installed, [("alpha", "alpha description")])

    ambiguous_payload = json.dumps(
        [
            {
                "role": "developer",
                "content": [
                    {"type": "input_text", "text": block},
                    {"type": "input_text", "text": block},
                ],
            }
        ]
    )
    ambiguous = module["parse_runtime_prompt_input"](
        ambiguous_payload, repo_skills, installed
    )
    assert ambiguous.status == "malformed"
    assert ambiguous.diagnostic == "CATALOG-RUNTIME-MALFORMED"

    duplicate = module["parse_runtime_prompt_input"](
        _prompt_input(
            _skills_text(
                installed,
                [("alpha", "alpha description"), ("alpha", "alpha description")],
            )
        ),
        repo_skills,
        installed,
    )
    assert duplicate.status == "binding-failure"
    assert duplicate.diagnostic == "CATALOG-RUNTIME-BINDING"

    traversal = block.replace("r0/alpha/SKILL.md", "r0/../alpha/SKILL.md")
    escaped = module["parse_runtime_prompt_input"](
        _prompt_input(traversal), repo_skills, installed
    )
    assert escaped.status == "binding-failure"
    assert escaped.diagnostic == "CATALOG-RUNTIME-BINDING"


def test_runtime_observer_timeout_is_typed_and_fail_closed(tmp_path: Path) -> None:
    repo_skills = tmp_path / "repo-skills"
    repo_skills.mkdir()

    def runner(argv, **_kwargs):
        raise subprocess.TimeoutExpired(argv, 20)

    observed = _module()["observe_runtime_catalog"](
        "codex", repo_skills, repo_skills, runner=runner
    )
    assert observed.status == "execution-failure"
    assert observed.diagnostic == "CATALOG-RUNTIME-EXECUTION"


@pytest.mark.parametrize("unreadable_surface", ("source", "installed"))
def test_runtime_observation_rejects_unreadable_skill_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    unreadable_surface: str,
) -> None:
    repo_skills = tmp_path / "repo-skills"
    installed = tmp_path / "installed"
    source = _write_skill(repo_skills, "alpha", "alpha description")
    runtime = _write_skill(installed, "alpha", "alpha description")
    unreadable = source if unreadable_surface == "source" else runtime
    original_read = Path.read_text

    def read_text(path, *args, **kwargs):
        if path == unreadable:
            raise PermissionError("injected unreadable skill")
        return original_read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    # An empty rendered description must not match invented empty metadata
    # when the installed file cannot actually be read.
    description = "alpha description" if unreadable_surface == "source" else ""
    observed = _module()["parse_runtime_prompt_input"](
        _prompt_input(_skills_text(installed, [("alpha", description)])),
        repo_skills,
        installed,
    )

    assert observed.status == "binding-failure"
    assert observed.diagnostic == "CATALOG-RUNTIME-BINDING"


@pytest.mark.parametrize("invalid_surface", ("source", "installed"))
def test_runtime_observation_rejects_invalid_utf8_skill_evidence(
    tmp_path: Path,
    invalid_surface: str,
) -> None:
    repo_skills = tmp_path / "repo-skills"
    installed = tmp_path / "installed"
    source = _write_skill(repo_skills, "alpha", "alpha description")
    runtime = _write_skill(installed, "alpha", "alpha description")
    invalid = source if invalid_surface == "source" else runtime
    invalid.write_bytes(b"---\nname: alpha\ndescription: alpha\xff\n---\n")
    description = "alpha description" if invalid_surface == "source" else "alpha\ufffd"
    observed = _module()["parse_runtime_prompt_input"](
        _prompt_input(_skills_text(installed, [("alpha", description)])),
        repo_skills,
        installed,
    )

    assert observed.status == "binding-failure"
    assert observed.diagnostic == "CATALOG-RUNTIME-BINDING"


@pytest.mark.parametrize("invalid_surface", ("source", "installed"))
@pytest.mark.parametrize("field", ("name", "description"))
def test_runtime_observation_rejects_duplicate_metadata_fields(
    tmp_path: Path, invalid_surface: str, field: str,
) -> None:
    module = _module()
    repo_skills = tmp_path / "repo-skills"
    installed = tmp_path / "installed"
    source = _write_skill(repo_skills, "alpha", "alpha description")
    runtime = _write_skill(installed, "alpha", "alpha description")
    invalid = source if invalid_surface == "source" else runtime
    # Both the final value and rendered row are valid: last-value-wins must
    # not turn ambiguous metadata into evidence of provider loading.
    invalid.write_text(
        f"---\n{field}: first value\nname: alpha\n"
        "description: alpha description\n---\n",
        encoding="utf-8",
    )
    observed = module["parse_runtime_prompt_input"](
        _prompt_input(_skills_text(installed, [("alpha", "alpha description")])),
        repo_skills,
        installed,
    )
    assert observed.status == "binding-failure"
    assert observed.diagnostic == "CATALOG-RUNTIME-BINDING"


def test_runtime_metadata_duplicate_guard_preserves_scalar_bodies_and_estimates(
    tmp_path: Path,
) -> None:
    path = _write_skill(tmp_path, "alpha", "alpha description")
    read_metadata = _module()["_read_name_description"]
    path.write_text(
        "---\nname: alpha\ndescription: |-\n"
        "  name: literal body\n  description: literal body\n---\n",
        encoding="utf-8",
    )
    assert read_metadata(path, strict=True) == (
        "alpha", "name: literal body description: literal body",
    )
    path.write_text(
        "---\nname: first\nname: alpha\n"
        "description: first\ndescription: alpha description\n---\n",
        encoding="utf-8",
    )
    # Historical estimates keep their non-binding tolerant behavior.
    assert read_metadata(path) == ("alpha", "alpha description")


@pytest.mark.parametrize("invalid_surface", ("source", "installed"))
@pytest.mark.parametrize(
    ("metadata", "fallback_description"),
    (
        ("# No frontmatter\n", ""),
        ("---\nname: alpha\n---\n", ""),
        ('---\nname: alpha\ndescription: ""\n---\n', ""),
        ('---\nname: alpha\ndescription: null\n---\n', "null"),
        ('---\nname: alpha\ndescription: # comment\n---\n', "# comment"),
        ('---\nname: alpha\ndescription: "" # comment\n---\n', '"" # comment'),
        ('---\nname: alpha\ndescription: >-\nmetadata: abc\n---\n', "metadata: abc"),
    ),
    ids=("no-frontmatter", "no-description", "empty-description", "null-description",
         "comment-only", "quoted-empty-with-comment", "empty-block"),
)
def test_runtime_observation_requires_actual_skill_metadata(
    tmp_path: Path,
    invalid_surface: str,
    metadata: str,
    fallback_description: str,
) -> None:
    repo_skills = tmp_path / "repo-skills"
    installed = tmp_path / "installed"
    source = _write_skill(repo_skills, "alpha", "alpha description")
    runtime = _write_skill(installed, "alpha", "alpha description")
    invalid = source if invalid_surface == "source" else runtime
    invalid.write_text(metadata, encoding="utf-8")
    description = "alpha description" if invalid_surface == "source" else fallback_description
    observed = _module()["parse_runtime_prompt_input"](
        _prompt_input(_skills_text(installed, [("alpha", description)])),
        repo_skills,
        installed,
    )

    assert observed.status == "binding-failure"
    assert observed.diagnostic == "CATALOG-RUNTIME-BINDING"


@pytest.mark.parametrize(
    "name_field",
    ("", "name: null\n", "name: ~\n", 'name: ""\n', 'name: "  "\n',
     "name: # comment\n"),
    ids=("absent", "null", "tilde", "empty", "blank", "comment-only"),
)
def test_runtime_observation_accepts_provider_default_skill_name(
    tmp_path: Path, name_field: str
) -> None:
    # Pinned Codex parser_tests.rs uses_default_name_and_requires_description;
    # the host loader supplies the sanitized parent directory as default_name.
    repo_skills = tmp_path / "repo-skills"
    installed = tmp_path / "installed"
    for root in (repo_skills, installed):
        path = _write_skill(root, "alpha", "alpha description")
        path.write_text(
            f'---\n{name_field}description: "alpha description"\n---\n',
            encoding="utf-8",
        )
    observed = _module()["parse_runtime_prompt_input"](
        _prompt_input(_skills_text(installed, [("alpha", "alpha description")])),
        repo_skills,
        installed,
    )

    assert observed.status == "complete"
    assert observed.diagnostic == "CATALOG-COMPLETE"


def test_runtime_metadata_preserves_quoted_null_and_sanitizes_whitespace(
    tmp_path: Path,
) -> None:
    path = _write_skill(tmp_path, "alpha", "alpha description")
    path.write_text('---\nname: "null"\ndescription: "  alpha   description  "\n---\n', encoding="utf-8")
    read_metadata = _module()["_read_name_description"]
    assert read_metadata(path, strict=True) == ("null", "alpha description")
    assert read_metadata(path) == ("null", "  alpha   description  ")
    path.write_text('---\nname: alpha\ndescription: "null"\n---\n', encoding="utf-8")
    assert read_metadata(path, strict=True) == ("alpha", "null")
    path.write_text('---\nname: alpha\ndescription: "keep # content" # comment\n---\n', encoding="utf-8")
    assert read_metadata(path, strict=True) == ("alpha", "keep # content")
    path.write_text('---\nname: alpha\ndescription: >- # comment\n  alpha\n  description\nmetadata: abc\n---\n', encoding="utf-8")
    assert read_metadata(path, strict=True) == ("alpha", "alpha description")


def test_runtime_observation_accepts_provider_whitespace_fences(tmp_path: Path) -> None:
    repo_skills = tmp_path / "repo-skills"
    installed = tmp_path / "installed"
    for root in (repo_skills, installed):
        path = _write_skill(root, "alpha", "alpha description")
        path.write_text('  --- \t\nname: alpha\ndescription: alpha description\n\t---  \n', encoding="utf-8")
    observed = _module()["parse_runtime_prompt_input"](
        _prompt_input(_skills_text(installed, [("alpha", "alpha description")])),
        repo_skills,
        installed,
    )
    assert observed.status == "complete"


@pytest.mark.parametrize(
    ("observation", "expected_code", "expected_marker"),
    (
        (
            ("shortened", "CATALOG-DESCRIPTION-SHORTENED"),
            0,
            "WARNING: CATALOG-DESCRIPTION-SHORTENED",
        ),
        (
            ("omitted-pack", "CATALOG-PACK-IDENTITY-OMITTED"),
            1,
            "FAIL: CATALOG-PACK-IDENTITY-OMITTED",
        ),
        (
            ("unavailable", "CATALOG-RUNTIME-UNAVAILABLE"),
            1,
            "FAIL: CATALOG-RUNTIME-UNAVAILABLE",
        ),
        (
            ("binding-failure", "CATALOG-RUNTIME-BINDING"),
            1,
            "FAIL: CATALOG-RUNTIME-BINDING",
        ),
    ),
)
def test_main_runtime_policy_warns_on_shortening_and_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    observation: tuple[str, str],
    expected_code: int,
    expected_marker: str,
) -> None:
    codex_home = tmp_path / "codex-home"
    (codex_home / "skills").mkdir(parents=True)
    repo_skills = tmp_path / "repo-skills"
    _write_skill(repo_skills, "alpha", "alpha description")
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("ORCHE_ALLOW_LIVE_CODEX_DIAGNOSTIC", "1")
    module = _module()
    runtime_globals = module["main"].__globals__
    original_which = runtime_globals["shutil"].which
    runtime_globals["DEFAULT_REPO_SKILLS"] = repo_skills
    runtime_globals["discover_entries"] = lambda *_args: []
    runtime_globals["estimate_catalog"] = lambda *_args, **_kwargs: ["STATIC"]
    status, diagnostic = observation
    runtime_globals["observe_runtime_catalog"] = lambda *_args: module[
        "RuntimeCatalogObservation"
    ](
        status=status,
        diagnostic=diagnostic,
        total_entries=1,
        pack_expected=1,
        pack_rendered=0 if status == "omitted-pack" else 1,
        shortened_count=1 if status == "shortened" else 0,
        shortened_chars=5 if status == "shortened" else 0,
        omitted_pack=("alpha",) if status == "omitted-pack" else (),
    )

    with monkeypatch.context() as runtime_patch:
        runtime_patch.setattr(runtime_globals["shutil"], "which", lambda _name: "codex")
        code = module["main"]([])
        output = capsys.readouterr().out

    assert code == expected_code
    assert expected_marker in output
    assert f"RESULT: {'PASS' if expected_code == 0 else 'FAIL'}" in output
    assert runtime_globals["shutil"].which is original_which


# --- Historical estimate diagnostics ---------------------------------------


def test_historical_estimate_metadata_keeps_lossy_read_fallbacks(tmp_path: Path) -> None:
    module = _module()
    missing = tmp_path / "alpha" / "SKILL.md"
    assert module["_read_name_description"](missing) == ("alpha", "")

    invalid = _write_skill(tmp_path, "beta", "beta description")
    invalid.write_bytes(b"---\nname: beta\ndescription: beta\xff\n---\n")
    assert module["_read_name_description"](invalid) == ("beta", "beta\ufffd")


@pytest.mark.parametrize(
    ("metadata", "estimate"),
    (
        ("# No frontmatter\n", ("alpha", "")),
        ("---\nname: alpha\n---\n", ("alpha", "")),
        ('---\nname: alpha\ndescription: "  "\n---\n', ("alpha", "  ")),
        ('---\nname: alpha\ndescription: null\n---\n', ("alpha", "null")),
    ),
    ids=("no-frontmatter", "no-description", "blank-description", "null-description"),
)
def test_required_metadata_is_strict_only_for_runtime_evidence(
    tmp_path: Path, metadata: str, estimate: tuple[str, str]
) -> None:
    skill_md = _write_skill(tmp_path, "alpha", "alpha description")
    skill_md.write_text(metadata, encoding="utf-8")
    read_metadata = _module()["_read_name_description"]

    assert read_metadata(skill_md) == estimate
    with pytest.raises(ValueError):
        read_metadata(skill_md, strict=True)


def test_large_estimate_warns_without_runtime_failure(tmp_path: Path) -> None:
    """A high historical estimate warns without claiming runtime omission."""
    codex_home = tmp_path / "codex_home"
    skills_root = codex_home / "skills"
    repo_skills = tmp_path / "repo_skills"
    repo_skills.mkdir(parents=True)
    agents_skills = tmp_path / "agents_skills"

    # A small context window keeps the ceiling tiny (0.08125 * 2000 ~= 162
    # chars) so a handful of realistic-sized entries reliably overflow it.
    context_window = 2_000
    for i in range(15):
        name = f"forced-overflow-skill-{i:02d}"
        _write_skill(repo_skills, name, "x" * 40)
        _write_skill(skills_root, name, "x" * 40)

    result = _run(
        "--codex-home", str(codex_home),
        "--agents-skills-home", str(agents_skills),
        "--repo-skills", str(repo_skills),
        "--context-window", str(context_window),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "RESULT: ESTIMATE" in result.stdout
    assert "WARNING: historical estimate" in result.stdout
    assert "runtime visibility is not verified" in result.stdout


def test_small_synthetic_catalog_stays_quiet(tmp_path: Path) -> None:
    """A small catalog yields an estimate, not a claim about runtime visibility."""
    codex_home = tmp_path / "codex_home"
    skills_root = codex_home / "skills"
    repo_skills = tmp_path / "repo_skills"
    repo_skills.mkdir(parents=True)
    agents_skills = tmp_path / "agents_skills"

    for i in range(3):
        name = f"tiny-skill-{i}"
        _write_skill(repo_skills, name, "short description")
        _write_skill(skills_root, name, "short description")

    result = _run(
        "--codex-home", str(codex_home),
        "--agents-skills-home", str(agents_skills),
        "--repo-skills", str(repo_skills),
        "--context-window", "272000",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "RESULT: ESTIMATE" in result.stdout


def test_warn_band_is_inclusive_and_non_failing(tmp_path: Path) -> None:
    """The historical warning band is visible without imposing a product rule."""
    codex_home = tmp_path / "codex_home"
    skills_root = codex_home / "skills"
    repo_skills = tmp_path / "repo_skills"
    repo_skills.mkdir(parents=True)
    agents_skills = tmp_path / "agents_skills"

    # tmp_path depth varies by OS/test-runner, so the fixed (name + path +
    # overhead) portion of a single entry's cost is not knowable in advance.
    # Measure it directly, then choose a context window large enough that the
    # fixed portion is a small slice of the ceiling, and size the description
    # to land the total precisely in the middle of the warn band (80%-90%).
    ceiling_ratio = _module()["CEILING_RATIO"]
    per_entry_overhead = _module()["PER_ENTRY_OVERHEAD_CHARS"]
    probe_path = skills_root / "w" / "SKILL.md"
    fixed = len("w") + len(str(probe_path)) + per_entry_overhead

    ceiling = fixed * 8  # fixed alone is 12.5% of ceiling, plenty of room
    context_window = round(ceiling / ceiling_ratio)
    ceiling = round(context_window * ceiling_ratio)  # re-derive exactly what the script will compute
    target_total = round(ceiling * 0.85)  # middle of the [80%, 90%) warn band
    desc_len = max(0, target_total - fixed)

    _write_skill(repo_skills, "w", "d" * desc_len)
    _write_skill(skills_root, "w", "d" * desc_len)

    result = _run(
        "--codex-home", str(codex_home),
        "--agents-skills-home", str(agents_skills),
        "--repo-skills", str(repo_skills),
        "--context-window", str(context_window),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "RESULT: ESTIMATE" in result.stdout
    assert "WARNING: historical estimate" in result.stdout


# --- Ownership attribution --------------------------------------------------


def _write_provider_receipt(profile: Path, members: list[Path], *, provider: str = "codex") -> None:
    codec = _module()["ownership"]
    paths = {p.relative_to(profile).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in members}
    home = profile / ".codex"
    home.mkdir(exist_ok=True)
    (home / codec.RECEIPT_NAME).write_bytes(codec.encode_record(paths, provider, "global"))


def test_canonical_only_and_mixed_catalogs_use_exact_installed_members(tmp_path: Path) -> None:
    source, canonical, home = tmp_path / "source", tmp_path / ".agents" / "skills", tmp_path / ".codex"
    _write_skill(source, "review-loop", "pack review")
    member = _write_skill(canonical, "review-loop", "pack review")
    _write_provider_receipt(tmp_path, [member])
    _write_skill(canonical, "personal", "foreign skill")
    result = _run("--codex-home", str(home), "--agents-skills-home", str(canonical),
                  "--repo-skills", str(source), "--context-window", "272000")
    assert result.returncode == 0 and "RESULT: ESTIMATE" in result.stdout
    assert "pack             :    1 entries" in result.stdout
    assert "Total: 2 entries" in result.stdout

    duplicate_name = _write_skill(home / "skills", "review-loop", "personal, same directory name")
    personal = _write_skill(home / "skills", "legacy-personal", "user content")
    entries = _module()["discover_entries"](home, canonical, source)
    assert {e.path: e.group for e in entries} == {
        member: "pack", canonical / "personal" / "SKILL.md": "cross-tool",
        duplicate_name: "other-codex-home", personal: "other-codex-home",
    }


def _saved_audit(profile: Path, source: Path, rendered: str, *, config: Path | None = None,
                 live: bool = True, during_discovery=None, before_parse=None, during=None) -> tuple[int, str]:
    """Exercise the normal CLI selection with a captured frame, never a subprocess."""
    from contextlib import redirect_stdout
    from io import StringIO
    from unittest.mock import patch

    m = _module()
    discover = m["discover_entries"]
    def discover_fixture(*args):
        entries = discover(*args)
        if during_discovery is not None:
            during_discovery()
        return entries

    def saved(_exe, ref, binding):
        assert live
        if before_parse is not None:
            before_parse()
        observation = m["parse_runtime_prompt_input"](rendered, ref, binding)
        if during is not None:
            during()
        return observation

    console = StringIO()
    env = {"CODEX_HOME": str(config or profile / ".codex"), "HOME": str(profile),
           "USERPROFILE": str(profile), "ORCHE_ALLOW_LIVE_CODEX_DIAGNOSTIC": "1" if live else "0"}
    with (patch.dict(os.environ, env),
          patch.dict(m["main"].__globals__, {"DEFAULT_REPO_SKILLS": source, "observe_runtime_catalog": saved,
                                                "discover_entries": discover_fixture}),
          patch.object(m["shutil"], "which", return_value="fixture", side_effect=None if live else
                       AssertionError("offline estimate resolved an executable")),
          patch("subprocess.Popen", side_effect=AssertionError("process launch forbidden")),
          redirect_stdout(console)):
        code = m["main"]([])
    return code, console.getvalue()


def test_runtime_selection_uses_saved_observation_without_calling_codex(tmp_path: Path) -> None:
    source, canonical, home = tmp_path / "source", tmp_path / ".agents" / "skills", tmp_path / ".codex"
    _write_skill(source, "review-loop", "pack review")
    member = _write_skill(canonical, "review-loop", "pack review")
    _write_provider_receipt(tmp_path, [member])
    rendered = _prompt_input(_skills_text(canonical, [("review-loop", "pack review")]))
    assert "RESULT: ESTIMATE" in _saved_audit(tmp_path, source, rendered, live=False)[1]
    personal = _write_skill(home / "skills", "my-skill", "mine")
    assert "RESULT: ESTIMATE" in _saved_audit(tmp_path, source, rendered, live=False)[1]
    absent = _prompt_input(_skills_text(personal.parent.parent, [("my-skill", "mine")]))
    assert "PASS: CATALOG-COMPLETE" in _saved_audit(tmp_path, source, rendered)[1]
    assert "FAIL: CATALOG-PACK-IDENTITY-OMITTED" in _saved_audit(tmp_path, source, absent)[1]
    def change():
        member.write_text(member.read_text(encoding="utf-8") + "drift", encoding="utf-8")
    assert "FAIL: CATALOG-RUNTIME-BINDING" in _saved_audit(tmp_path, source, absent, during=change)[1]
    assert "FAIL: CATALOG-RUNTIME-BINDING" in _saved_audit(tmp_path, source, rendered)[1]


def test_runtime_cannot_shrink_the_original_expected_source_set(tmp_path: Path) -> None:
    source, canonical = tmp_path / "source", tmp_path / ".agents/skills"
    members = []
    for name in ("alpha", "beta"):
        _write_skill(source, name, name)
        members.append(_write_skill(canonical, name, name))
    _write_provider_receipt(tmp_path, members)
    only_alpha = _prompt_input(_skills_text(canonical, [("alpha", "alpha")]))
    def move_beta():
        (source / "beta").rename(tmp_path / "retained-beta")
    code, output = _saved_audit(tmp_path, source, only_alpha, before_parse=move_beta)
    assert code == 1 and "FAIL: CATALOG-RUNTIME-BINDING" in output


def test_one_source_snapshot_covers_installed_discovery_and_runtime(tmp_path: Path) -> None:
    for change in ("removed", "renamed"):
        profile = tmp_path / change
        source, canonical = profile / "source", profile / ".agents/skills"
        members = []
        for name in ("alpha", "beta"):
            _write_skill(source, name, name)
            members.append(_write_skill(canonical, name, name))
        rows = [("alpha", "alpha")]
        if change == "renamed":
            members[1].write_text(members[1].read_text(encoding="utf-8").replace(
                "name: beta", "name: replacement"), encoding="utf-8")
            rows.append(("replacement", "beta"))
        _write_provider_receipt(profile, members)
        frame = _skills_text(canonical, rows).replace("r0/replacement/", "r0/beta/")
        def change_source():
            if change == "removed":
                (source / "beta").rename(profile / "retained-beta")
            else:
                (source / "beta/SKILL.md").write_bytes(members[1].read_bytes())
        code, output = _saved_audit(profile, source, _prompt_input(frame), during_discovery=change_source)
        assert code == 1 and "FAIL: CATALOG-RUNTIME-BINDING" in output, change


def test_unresolved_profile_is_not_evidence_that_a_catalog_is_absent(tmp_path: Path) -> None:
    from contextlib import redirect_stdout
    from io import StringIO
    from unittest.mock import patch

    profile, conflicting = tmp_path / "profile", tmp_path / "other"
    conflicting.mkdir()
    canonical = profile / ".agents/skills"
    source = tmp_path / "source"
    _write_skill(source, "alpha", "alpha")
    _write_provider_receipt(profile, [_write_skill(canonical, "alpha", "alpha")])
    m = _module()
    scope = {"DEFAULT_REPO_SKILLS": source}
    if os.name != "nt":
        # The production selector's disagreement rule is Windows-specific.
        def unresolved():
            raise ValueError("E_GLOBAL_HOME_AMBIGUOUS")
        scope["_global_home"] = unresolved
    env = {"USERPROFILE": str(profile), "HOME": str(conflicting),
           "CODEX_HOME": str(profile / ".codex"), "ORCHE_ALLOW_LIVE_CODEX_DIAGNOSTIC": "0"}
    def audit(expected_code=0):
        out = StringIO()
        with (patch.dict(os.environ, env), patch.dict(m["main"].__globals__, scope),
              patch.object(m["shutil"], "which", side_effect=AssertionError("offline")),
              patch("subprocess.Popen", side_effect=AssertionError("offline")),
              redirect_stdout(out)):
            assert m["main"]([]) == expected_code
        return out.getvalue()
    unknown = audit()
    assert "RESULT: UNVERIFIED" in unknown and "RESULT: SKIP" not in unknown
    _write_skill(profile / ".codex/skills", "user-only", "mine")
    partial = audit()
    assert "RESULT: ESTIMATE" in partial and "UNVERIFIED: canonical" in partial
    assert "Total: 1 entries" in partial and "pack             :    0 entries" in partial
    env["ORCHE_ALLOW_LIVE_CODEX_DIAGNOSTIC"] = "1"
    assert "RESULT: UNVERIFIED" in audit(1)  # explicit live request, no proof and no launch


def test_unrelated_codex_home_preserves_the_canonical_profile_witness(tmp_path: Path) -> None:
    source, canonical = tmp_path / "source", tmp_path / ".agents" / "skills"
    _write_skill(source, "review-loop", "pack")
    member = _write_skill(canonical, "review-loop", "pack")
    _write_provider_receipt(tmp_path, [member])
    rendered = _prompt_input(_skills_text(canonical, [("review-loop", "pack")]))
    for other in (tmp_path / "different-profile" / ".codex", tmp_path / ".codex" / "native-config"):
        personal = _write_skill(other / "skills", "review-loop", "personal copy")
        entries = _module()["discover_entries"](other, canonical, source)
        assert {e.path: e.group for e in entries} == {member: "pack", personal: "other-codex-home"}
        assert "PASS: CATALOG-COMPLETE" in _saved_audit(tmp_path, source, rendered, config=other)[1]


def test_a_receipted_legacy_duplicate_cannot_substitute_for_the_canonical_slot(tmp_path: Path) -> None:
    source, canonical, legacy = tmp_path / "source", tmp_path / ".agents/skills", tmp_path / ".codex/skills"
    _write_skill(source, "alpha", "pack")
    new = _write_skill(canonical, "alpha", "pack")
    old = _write_skill(legacy, "alpha", "old")
    _write_provider_receipt(tmp_path, [new, old])
    rendered_old = _prompt_input(_skills_text(legacy, [("alpha", "old")]))
    assert "FAIL: CATALOG-PACK-IDENTITY-OMITTED" in _saved_audit(tmp_path, source, rendered_old)[1]
    m = _module()
    known, _ = m["_catalog_ownership"](legacy.parent, canonical, {"alpha"})
    new.write_text("changed", encoding="utf-8")
    assert "FAIL: CATALOG-RUNTIME-BINDING" in _saved_audit(tmp_path, source, rendered_old)[1]
    # A changed file between the ownership check and metadata read is not pack-owned.
    entries = m["discover_entries"](legacy.parent, canonical, source, known)
    assert next(e for e in entries if e.path == new).group == "cross-tool"
    _write_provider_receipt(tmp_path, [old])
    assert "PASS: CATALOG-COMPLETE" in _saved_audit(tmp_path, source, rendered_old)[1]


def test_unproven_paths_are_visible_but_not_pack_owned(tmp_path: Path) -> None:
    source, canonical, home = tmp_path / "source", tmp_path / ".agents" / "skills", tmp_path / ".codex"
    _write_skill(source, "review-loop", "pack review")
    member = _write_skill(canonical, "review-loop", "pack review")
    m = _module()

    def groups(root):
        return {entry.path: entry.group for entry in m["discover_entries"](home, root, source)}

    assert groups(canonical) == {member: "cross-tool"}  # no ownership receipt
    _write_provider_receipt(tmp_path, [], provider="claude")
    assert groups(canonical) == {member: "cross-tool"}  # different client
    _write_provider_receipt(tmp_path, [member])
    custom = tmp_path / "alternate"
    copy = _write_skill(custom, "review-loop", "pack review")
    assert groups(custom) == {copy: "cross-tool"}  # equal bytes at a different explicit root
    member.write_text(member.read_text(encoding="utf-8") + "modified", encoding="utf-8")
    assert groups(canonical) == {member: "cross-tool"}  # correct name, wrong installed bytes


def _directory_alias(target: Path, link: Path) -> None:
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def test_aliases_do_not_duplicate_files_or_grant_ownership(tmp_path: Path) -> None:
    source, canonical, home = tmp_path / "source", tmp_path / ".agents" / "skills", tmp_path / ".codex"
    _write_skill(source, "review-loop", "pack review")
    member = _write_skill(canonical, "review-loop", "pack review")
    _write_provider_receipt(tmp_path, [member])
    _directory_alias(canonical, home / "skills")
    discover = _module()["discover_entries"]
    entries = discover(home, canonical, source)
    assert len(entries) == 1 and entries[0].group == "pack"
    other = tmp_path / "foreign"
    _write_skill(other, "review-loop", "pack review")
    member.parent.rename(tmp_path / "original")
    _directory_alias(other / "review-loop", member.parent)
    assert not any(e.group == "pack" for e in discover(home, canonical, source))


def test_receipt_through_foreign_provider_root_cannot_claim_profile_bytes(tmp_path: Path) -> None:
    source = tmp_path / "source"
    local, foreign = tmp_path / "A", tmp_path / "B"
    _write_skill(source, "review-loop", "same")
    leaf = _write_skill(local / ".agents/skills", "review-loop", "same")
    other = _write_skill(foreign / ".agents/skills", "review-loop", "same")
    _write_provider_receipt(foreign, [other])
    _directory_alias(foreign / ".codex", local / ".codex")
    result = _module()["discover_entries"](local / ".codex", local / ".agents/skills", source)
    assert {e.path: e.group for e in result} == {leaf: "cross-tool"}


def test_ownership_attribution_separates_pack_from_external(tmp_path: Path) -> None:
    codex_home = tmp_path / ".codex"
    skills_root = codex_home / "skills"
    repo_skills = tmp_path / "repo_skills"
    repo_skills.mkdir(parents=True)
    agents_skills = tmp_path / "agents_skills"

    # The selected Codex receipt covers this exact legacy path and content.
    _write_skill(repo_skills, "owned-skill", "pack description")
    member = _write_skill(skills_root, "owned-skill", "pack description")
    _write_provider_receipt(tmp_path, [member])

    # Personal/marketplace skill installed under CODEX_HOME but NOT shipped by
    # the pack -- must be attributed as "other-codex-home", not "pack".
    _write_skill(skills_root, "personal-skill", "not shipped by the pack")

    # Runtime-created built-in under .system -- must be "system-builtin".
    _write_skill(skills_root / ".system", "imagegen", "built-in, not pack-owned")

    # Cross-tool alias root -- must be "cross-tool".
    _write_skill(agents_skills, "shared-tool-skill", "owned by another tool entirely")

    module = _module()
    entries = module["discover_entries"](codex_home, agents_skills, repo_skills)
    groups = {e.dir_name: e.group for e in entries}

    assert groups["owned-skill"] == "pack"
    assert groups["personal-skill"] == "other-codex-home"
    assert groups["imagegen"] == "system-builtin"
    assert groups["shared-tool-skill"] == "cross-tool"


def test_falsify_entry_set_a_decoy_directory_without_skill_md_is_rejected(tmp_path: Path) -> None:
    """Falsify the entry-set determination: a directory that looks like a skill
    but has no SKILL.md must NOT be counted as an entry."""
    codex_home = tmp_path / "codex_home"
    skills_root = codex_home / "skills"
    repo_skills = tmp_path / "repo_skills"
    repo_skills.mkdir(parents=True)
    agents_skills = tmp_path / "agents_skills"

    _write_skill(repo_skills, "real-skill", "has a SKILL.md")
    _write_skill(skills_root, "real-skill", "has a SKILL.md")

    decoy = skills_root / "decoy-not-a-skill"
    decoy.mkdir(parents=True)
    (decoy / "README.md").write_text("not a SKILL.md", encoding="utf-8")

    module = _module()
    entries = module["discover_entries"](codex_home, agents_skills, repo_skills)
    names = {e.dir_name for e in entries}

    assert "real-skill" in names
    assert "decoy-not-a-skill" not in names
    assert len(entries) == 1


# --- Frontmatter parsing (must match how the SKILL.md files in this repo,
#     and in the cross-tool root, actually declare name/description) --------


def test_quoted_single_line_description_is_parsed() -> None:
    module = _module()
    fm = module["_parse_frontmatter_scalars"]('name: foo\ndescription: "hello world"\n')
    assert fm["name"] == "foo"
    assert fm["description"] == "hello world"


def test_folded_block_scalar_description_matches_yaml_folding() -> None:
    """Regression anchor for the exact calibration this session verified against
    a live ~/.agents/skills root (see the script's module docstring): folded
    block scalars (`description: >-`) must join continuation lines with a
    single space each, matching real cross-tool SKILL.md files."""
    module = _module()
    text = (
        "name: qt-cpp-docs\n"
        "description: >-\n"
        "  Generates standalone Markdown reference documentation for any Qt/C++ source files\n"
        "  Qt Widgets classes, Qt Quick backends, Qt/C++ modules.\n"
    )
    fm = module["_parse_frontmatter_scalars"](text)
    assert fm["description"] == (
        "Generates standalone Markdown reference documentation for any Qt/C++ source files "
        "Qt Widgets classes, Qt Quick backends, Qt/C++ modules."
    )


def test_literal_block_scalar_preserves_newlines() -> None:
    module = _module()
    text = "name: foo\ndescription: |-\n  line one\n  line two\n"
    fm = module["_parse_frontmatter_scalars"](text)
    assert fm["description"] == "line one\nline two"


# --- Fail-closed / SKIP behavior -------------------------------------------


def test_missing_repo_skills_reference_fails_closed(tmp_path: Path) -> None:
    codex_home = tmp_path / "codex_home"
    (codex_home / "skills").mkdir(parents=True)
    missing_repo_skills = tmp_path / "does-not-exist"

    result = _run(
        "--codex-home", str(codex_home),
        "--agents-skills-home", str(tmp_path / "agents"),
        "--repo-skills", str(missing_repo_skills),
    )

    assert result.returncode == 1, result.stdout + result.stderr
    assert "FAIL: repo-skills ownership reference not found" in result.stdout
    assert "RESULT: FAIL" in result.stdout


def test_missing_codex_home_skips_rather_than_fails(tmp_path: Path) -> None:
    """An environment where Codex was never installed/run has nothing to
    measure -- that is not a pack defect, so this must SKIP (exit 0), not FAIL."""
    codex_home = tmp_path / "never-installed"

    result = _run(
        "--codex-home", str(codex_home),
        "--agents-skills-home", str(tmp_path / "agents"),
        "--repo-skills", str(REPO_SKILLS),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "SKIP: no installed Codex skills catalog found" in result.stdout
    assert "RESULT: SKIP" in result.stdout


# --- Real-world checks -------------------------------------------------


def test_pack_own_skill_set_produces_estimate(tmp_path: Path) -> None:
    """Report a non-binding estimate for the source skill set."""
    result = _run(
        "--codex-home", str(REPO_SKILLS.parent),
        "--agents-skills-home", str(tmp_path / "no-agents-skills-here"),
        "--repo-skills", str(REPO_SKILLS),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "RESULT: ESTIMATE" in result.stdout, result.stdout


def test_live_installed_environment_when_present_stays_quiet() -> None:
    """Optional live check: when this machine has an actual installed Codex
    catalog (canonical or legacy skills exist), run the real validator against it and
    confirm production stays quiet -- the "confirm it stays quiet on the real
    one" half of fail-first verification, using genuine installed data instead
    of a synthetic stand-in. Skips when no live install is present (that is an
    environment fact, not a validator defect)."""
    if os.environ.get("ORCHE_ALLOW_LIVE_CODEX_DIAGNOSTIC") != "1":
        pytest.skip("live Codex diagnostic requires explicit authorization and opt-in")
    home = Path.home()
    codex_home = Path(os.environ.get("CODEX_HOME", str(home / ".codex")))
    if not (codex_home / "skills").is_dir() and not (home / ".agents" / "skills").is_dir():
        pytest.skip("neither a canonical nor a legacy skill catalog is installed")

    result = _run(
        "--codex-home", str(codex_home),
        "--agents-skills-home", str(home / ".agents" / "skills"),
        "--repo-skills", str(REPO_SKILLS),
    )
    assert result.returncode in (0, 1), result.stdout + result.stderr
    assert "RESULT: SKIP" not in result.stdout
    # Report the live number for maintainer visibility without asserting an
    # exact figure (it varies with whatever personal/marketplace skills and
    # runtime built-ins happen to be installed on this machine).
    assert "Fraction of ceiling:" in result.stdout


def test_live_and_created_tracked_text_files_are_lf_only() -> None:
    for path in (VALIDATOR, Path(__file__)):
        raw = path.read_bytes()
        assert b"\r" not in raw, f"tracked text file is not LF-only: {path}"
        raw.decode("utf-8", errors="strict")

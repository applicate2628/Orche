#!/usr/bin/env python3
"""Report historical estimates and observed Codex skill-catalog visibility.

The static calculation uses a historical calibration: approximately 22,100
rendered characters at a 272,000-token context and about 14 characters of
overhead per entry, observed with older Codex clients. The 2% string was
observed in a 0.145.0 executable; the ceiling and per-entry overhead came from
older experiments and catalog measurements. These are historical observations,
not version gates or evidence of the current session's effective limits.
Estimates are diagnostic only: a high estimate warns but
does not require changing skill descriptions or establish actual omission.

Offline estimation is the default. ORCHE_ALLOW_LIVE_CODEX_DIAGNOSTIC=1
enables an explicitly authorized installed-runtime inspection of
the selected client's prompt-input output. A successfully parsed observation
reports actual missing pack identities as failure and description shortening
as a warning. Unavailable or malformed observation is unverified and fails
closed; it is not evidence of omission. Selecting an executable does not prove
its identity or authorize launching it.

Synthetic/offline estimates return RESULT: ESTIMATE. Missing inputs remain
errors or skips. The optional live test must not be run without authorization.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

try:
    from installation import ownership
    from installation.clients import get_client
except ModuleNotFoundError as error:
    if error.name != "installation":
        raise
    from scripts.installation import ownership
    from scripts.installation.clients import get_client


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REPO_SKILLS = REPO_ROOT / "src.codex" / "skills"

# --- Calibrated constants (see module docstring for provenance) -----------

REFERENCE_CONTEXT_WINDOW_TOKENS = 272_000
REFERENCE_CEILING_CHARS = 22_100
# 22100 / 272000 == 13/160 == 0.08125 exactly.
CEILING_RATIO = REFERENCE_CEILING_CHARS / REFERENCE_CONTEXT_WINDOW_TOKENS

PER_ENTRY_OVERHEAD_CHARS = 14

WARN_FRACTION = 0.80
HIGH_WARNING_FRACTION = 0.90

FRONTMATTER_RE = re.compile(r"^---\r?\n(.*?)\r?\n---", re.DOTALL)
KEY_RE = re.compile(r"^([A-Za-z0-9_-]+):\s*(.*)$")
BLOCK_INDICATORS = (">", ">-", ">+", "|", "|-", "|+")


def _parse_frontmatter_scalars(
    fm_text: str, *, runtime_metadata: bool = False
) -> dict[str, str]:
    """Minimal YAML frontmatter scalar parser.

    Handles plain/quoted single-line values and ``>``/``>-``/``>+``/``|``/
    ``|-``/``|+`` block scalars with standard folding and chomping. This
    repository's SKILL.md frontmatter is flat ``key: value`` pairs only, so
    a full YAML parser is not required (and this repo takes no third-party
    Python dependency -- see scripts/normalize-agents-mode.py and
    scripts/resolve-agents-mode.py, which hand-parse for the same reason).
    """
    lines = fm_text.split("\n")
    result: dict[str, str] = {}
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        if not line.strip() or line.startswith("#"):
            i += 1
            continue
        m = KEY_RE.match(line)
        if not m:
            i += 1
            continue
        key, rest = m.group(1), m.group(2).rstrip("\r")
        if runtime_metadata and key in ("name", "description") and key in result:
            # Codex deserializes these singular fields, not a last-value-wins
            # mapping. Ambiguous metadata cannot bind runtime evidence.
            raise ValueError(f"Duplicate skill metadata field: {key}")
        rest_stripped = rest.strip()
        if runtime_metadata:
            # Keep quoted # characters, but do not count a YAML comment as
            # evidence that an optional string field has a value.
            quoted = re.fullmatch(
                r'''("(?:[^"\\]|\\.)*"|'(?:[^']|'')*')(?:\s+\#.*)?''',
                rest_stripped,
            )
            if quoted:
                rest_stripped = quoted.group(1)
            elif not rest_stripped.startswith(("'", '"')):
                rest_stripped = re.split(r"(?:^|\s+)#", rest_stripped, maxsplit=1)[0]
        if rest_stripped in BLOCK_INDICATORS:
            style, chomp = rest_stripped[0], rest_stripped[1:]
            block_lines: list[str] = []
            i += 1
            indent: int | None = None
            while i < n:
                bl = lines[i]
                if bl.strip() == "":
                    block_lines.append("")
                    i += 1
                    continue
                cur_indent = len(bl) - len(bl.lstrip(" "))
                if runtime_metadata and cur_indent == 0:
                    break
                if indent is None:
                    indent = cur_indent
                if cur_indent < indent:
                    break
                block_lines.append(bl[indent:])
                i += 1
            if style == ">":
                parts, buf = [], []
                for bl in block_lines:
                    if bl == "":
                        if buf:
                            parts.append(" ".join(buf))
                            buf = []
                        parts.append("\n")
                    else:
                        buf.append(bl)
                if buf:
                    parts.append(" ".join(buf))
                value = "".join(parts)
            else:
                value = "\n".join(block_lines)
            if chomp == "-":
                value = value.rstrip("\n")
            elif chomp == "+":
                pass
            else:
                value = value.rstrip("\n")
            result[key] = value
            continue
        val = rest_stripped
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        elif runtime_metadata and val in ("~", "null", "Null", "NULL"):
            val = ""
        result[key] = val
        i += 1
    return result


def _read_name_description(skill_md: Path, *, strict: bool = False,
                           expected_digest: str | None = None) -> tuple[str, str]:
    """Read metadata; runtime evidence needs readable frontmatter/description.

    Strict mode is not a general YAML validator. It prevents the historical
    estimator's absent-description defaults from becoming runtime evidence.
    Codex 0.167 permits missing/blank names and uses the directory name:
    openai/codex@086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a,
    codex-rs/skills/src/parser.rs and codex-rs/ext/skills/src/loader/host.rs.
    """
    try:
        if expected_digest is None:
            text = skill_md.read_text(encoding="utf-8", errors="strict" if strict else "replace")
        else:
            payload = skill_md.read_bytes()
            if hashlib.sha256(payload).hexdigest() != expected_digest:
                raise ValueError("Catalog member changed from the installation receipt")
            text = payload.decode("utf-8", errors="strict" if strict else "replace").replace("\r\n", "\n").replace("\r", "\n")
    except OSError:
        if strict or expected_digest is not None:
            raise
        return skill_md.parent.name, ""
    if strict:
        # The provider trims each fence line; an exact-prefix regular
        # expression would reject otherwise valid whitespace-padded fences.
        lines = text.split("\n")
        closing = next((i for i, line in enumerate(lines[1:], 1)
                        if line.strip() == "---"), None)
        if lines[0].strip() != "---" or closing is None:
            raise ValueError("Skill metadata frontmatter is unavailable")
        frontmatter = "\n".join(lines[1:closing])
    else:
        match = FRONTMATTER_RE.search(text)
        if not match:
            return skill_md.parent.name, ""
        frontmatter = match.group(1)
    fm = _parse_frontmatter_scalars(frontmatter, runtime_metadata=strict)
    if strict:
        name = " ".join(fm.get("name", "").split())
        name = name or " ".join(skill_md.parent.name.split()) or "skill"
        description = " ".join(fm.get("description", "").split())
        if not description:
            raise ValueError("Skill description is unavailable or empty")
        return name, description
    name = fm.get("name", skill_md.parent.name)
    description = fm.get("description", "")
    return name, description


@dataclass(frozen=True)
class CatalogEntry:
    dir_name: str
    group: str  # "pack" | "other-codex-home" | "system-builtin" | "cross-tool"
    name: str
    description: str
    path: Path
    owner: tuple[Path, str] | None = None

    @property
    def cost(self) -> int:
        return len(self.name) + len(self.description) + len(str(self.path)) + PER_ENTRY_OVERHEAD_CHARS


@dataclass(frozen=True)
class RuntimeBinding:
    identities: dict[str, str]
    members: dict[Path, str]


@dataclass(frozen=True)
class RuntimeCatalogObservation:
    status: str
    diagnostic: str
    total_entries: int = 0
    pack_expected: int = 0
    pack_rendered: int = 0
    shortened_count: int = 0
    shortened_chars: int = 0
    omitted_pack: tuple[str, ...] = ()


ROOT_LINE_RE = re.compile(r"^- `(?P<alias>r\d+)` = `(?P<path>[^`]+)`$", re.MULTILINE)
ENTRY_LINE_RE = re.compile(
    r"^- (?P<header>[^\r\n]+) \(file: (?P<alias>r\d+)/(?P<relative>[^\r\n]+/SKILL\.md)\)$",
    re.MULTILINE,
)


def _runtime_failure(status: str, diagnostic: str) -> RuntimeCatalogObservation:
    return RuntimeCatalogObservation(status=status, diagnostic=diagnostic)


def parse_runtime_prompt_input(
    encoded: str, repo_skills: Path, pack_runtime_root: Path | RuntimeBinding
) -> RuntimeCatalogObservation:
    def unique_fields(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError("Duplicate runtime evidence field")
            value[key] = item
        return value

    try:
        payload = json.loads(encoded, object_pairs_hook=unique_fields)
    except (TypeError, ValueError, RecursionError):
        return _runtime_failure("malformed", "CATALOG-RUNTIME-MALFORMED")
    if not isinstance(payload, list):
        return _runtime_failure("malformed", "CATALOG-RUNTIME-MALFORMED")

    skill_blocks: list[str] = []
    for message in payload:
        if not isinstance(message, dict) or not isinstance(message.get("content"), list):
            continue
        for item in message["content"]:
            if (
                isinstance(item, dict)
                and item.get("type") == "input_text"
                and isinstance(item.get("text"), str)
                and "<skills_instructions>" in item["text"]
            ):
                skill_blocks.append(item["text"])
    if len(skill_blocks) != 1:
        return _runtime_failure("malformed", "CATALOG-RUNTIME-MALFORMED")

    skills_text = skill_blocks[0]
    frame_markers = list(re.finditer(
        r"^[ \t]*(?P<tag></?skills_instructions>)[ \t]*\r?$",
        skills_text, re.MULTILINE))
    if [match.group("tag") for match in frame_markers] != [
        "<skills_instructions>", "</skills_instructions>"
    ]:
        return _runtime_failure("malformed", "CATALOG-RUNTIME-MALFORMED")
    skills_text = skills_text[frame_markers[0].end():frame_markers[1].start()]
    root_matches = list(ROOT_LINE_RE.finditer(skills_text))
    roots = {
        match.group("alias"): Path(match.group("path"))
        for match in root_matches
    }
    if not roots or len(roots) != len(root_matches):
        return _runtime_failure("malformed", "CATALOG-RUNTIME-MALFORMED")

    try:
        if isinstance(pack_runtime_root, Path):
            expected_pack = _pack_identities(repo_skills)
            # Explicit parser input binds a known root (e.g. an isolated fixture).
            root = pack_runtime_root.resolve(strict=True)
            if not root.is_dir():
                return _runtime_failure("binding-failure", "CATALOG-RUNTIME-BINDING")
            members = {root / directory / "SKILL.md": None for directory in expected_pack}
        else:
            expected_pack = pack_runtime_root.identities
            members = pack_runtime_root.members
            if set(expected_pack) != {p.parent.name for p in members}:
                # A missing ownership witness is not an observed runtime omission.
                return _runtime_failure("binding-failure", "CATALOG-RUNTIME-BINDING")
    except (OSError, UnicodeError, ValueError):
        return _runtime_failure("binding-failure", "CATALOG-RUNTIME-BINDING")
    if not expected_pack:
        return _runtime_failure("binding-failure", "CATALOG-RUNTIME-BINDING")
    rendered_pack: set[str] = set()
    seen_paths: set[Path] = set()
    shortened_count = 0
    shortened_chars = 0
    total_entries = 0
    entry_matches = list(ENTRY_LINE_RE.finditer(skills_text))
    declared_entry_lines = sum(
        1
        for line in skills_text.splitlines()
        if line.startswith("- ") and " (file: r" in line
    )
    if len(entry_matches) != declared_entry_lines:
        return _runtime_failure("malformed", "CATALOG-RUNTIME-MALFORMED")
    for match in entry_matches:
        root = roots.get(match.group("alias"))
        if root is None:
            return _runtime_failure("binding-failure", "CATALOG-RUNTIME-BINDING")
        relative = Path(match.group("relative"))
        if relative.is_absolute() or ".." in relative.parts:
            return _runtime_failure("binding-failure", "CATALOG-RUNTIME-BINDING")
        root_resolved = root.resolve()
        path = (root_resolved / relative).resolve()
        try:
            path.relative_to(root_resolved)
        except ValueError:
            return _runtime_failure("binding-failure", "CATALOG-RUNTIME-BINDING")
        if path in seen_paths or not path.is_file():
            return _runtime_failure("binding-failure", "CATALOG-RUNTIME-BINDING")
        seen_paths.add(path)
        try:
            name, source_description = _read_name_description(
                path, strict=True, expected_digest=members.get(path))
        except (OSError, UnicodeError, ValueError):
            return _runtime_failure("binding-failure", "CATALOG-RUNTIME-BINDING")
        header = match.group("header")
        prompt_description: str | None = None
        plugin_entry = False
        prefix = f"{name}: "
        # Codex can omit descriptions completely when its skill budget is full.
        if header == f"{name}:":
            prompt_description = ""
        elif header.startswith(prefix):
            prompt_description = header[len(prefix):]
        if prompt_description is None:
            plugin_match = re.match(rf"^[^:]+:{re.escape(name)}:(?: (.*))?$", header)
            if plugin_match:
                prompt_description = plugin_match.group(1) or ""
                plugin_entry = True
        if prompt_description is None:
            return _runtime_failure("binding-failure", "CATALOG-RUNTIME-BINDING")
        total_entries += 1
        skill_directory = path.parent.name
        if path in members and skill_directory in expected_pack:
            if (plugin_entry or name != expected_pack[skill_directory]
                    or root_resolved / relative != path):
                return _runtime_failure("binding-failure", "CATALOG-RUNTIME-BINDING")
            rendered_pack.add(skill_directory)
        if prompt_description != source_description:
            if len(prompt_description) >= len(source_description):
                return _runtime_failure("description-mismatch", "CATALOG-DESCRIPTION-MISMATCH")
            shortened_count += 1
            shortened_chars += max(0, len(source_description) - len(prompt_description))

    if total_entries == 0:
        return _runtime_failure("malformed", "CATALOG-RUNTIME-MALFORMED")
    omitted = tuple(sorted(set(expected_pack) - rendered_pack))
    if omitted:
        status = "omitted-pack"
        diagnostic = "CATALOG-PACK-IDENTITY-OMITTED"
    elif shortened_count:
        status = "shortened"
        diagnostic = "CATALOG-DESCRIPTION-SHORTENED"
    else:
        status = "complete"
        diagnostic = "CATALOG-COMPLETE"
    return RuntimeCatalogObservation(
        status=status,
        diagnostic=diagnostic,
        total_entries=total_entries,
        pack_expected=len(expected_pack),
        pack_rendered=len(rendered_pack),
        shortened_count=shortened_count,
        shortened_chars=shortened_chars,
        omitted_pack=omitted,
    )


def observe_runtime_catalog(
    codex_executable: str,
    repo_skills: Path,
    pack_runtime_root: Path | RuntimeBinding,
    *,
    runner=subprocess.run,
    timeout_seconds: float = 20.0,
) -> RuntimeCatalogObservation:
    argv = [codex_executable, "debug", "prompt-input"]
    try:
        completed = runner(
            argv,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _runtime_failure("execution-failure", "CATALOG-RUNTIME-EXECUTION")
    except (OSError, UnicodeError):
        return _runtime_failure("unavailable", "CATALOG-RUNTIME-UNAVAILABLE")
    if completed.returncode != 0:
        return _runtime_failure("execution-failure", "CATALOG-RUNTIME-EXECUTION")
    return parse_runtime_prompt_input(
        completed.stdout, repo_skills, pack_runtime_root
    )


EXTERNAL_GROUPS = ("other-codex-home", "system-builtin", "cross-tool")
ALL_GROUPS = ("pack",) + EXTERNAL_GROUPS


def _pack_names(repo_skills: Path) -> set[str]:
    if not repo_skills.is_dir():
        return set()
    return {
        child.name
        for child in repo_skills.iterdir()
        if child.is_dir() and (child / "SKILL.md").is_file()
    }


def _pack_identities(repo_skills: Path) -> dict[str, str]:
    identities: dict[str, str] = {}
    for directory in sorted(repo_skills.iterdir()):
        skill_md = directory / "SKILL.md"
        if directory.is_dir() and skill_md.is_file():
            name, _description = _read_name_description(skill_md, strict=True)
            identities[directory.name] = name
    return identities


def _global_home() -> Path:
    # Use the installer's read-only profile selection. CODEX_HOME selects
    # client configuration, not the profile that owns the canonical skills.
    try:
        from production_installer import _resolve_global_home
    except ModuleNotFoundError as error:
        if error.name != "production_installer":
            raise
        from scripts.production_installer import _resolve_global_home
    return _resolve_global_home()


def _catalog_ownership(codex_home: Path, agents_skills_home: Path | None,
                       pack_names: set[str]) -> tuple[dict[Path, tuple[Path, str]], dict[Path, str]]:
    """Bind exact regular members to one profile; prefer the declared canonical slot."""
    client = get_client("codex")
    canonical_suffix = Path(client["canonical_runtime"]).parent
    canonical = agents_skills_home.absolute() if agents_skills_home is not None else None
    legacy = codex_home.absolute() / "skills"
    base = legacy.parent.parent
    if canonical is not None:
        base = next((p for p in canonical.parents if p / canonical_suffix == canonical), base)
    # Do not bind explicit nonstandard skills directories, or a different
    # CODEX_HOME, to the real profile by directory or filename coincidence.
    roots = {base / path for pair in client["legacy_shared_roots"] for path in pair} & {legacy, canonical}
    if not roots:
        return {}, {}
    provider = base / client["provider_root"]
    receipt = provider / ownership.RECEIPT_NAME
    try:
        if (not receipt.is_file()
                or receipt.resolve(strict=True) != base.resolve(strict=True) / client["provider_root"] / receipt.name):
            return {}, {}
        with receipt.open("rb") as src:
            record = ownership.decode_record(src.read(ownership.MAX_BYTES + 1), "codex", "global")
    except (OSError, RuntimeError, ValueError):
        return {}, {}

    owned: dict[Path, tuple[Path, str]] = {}
    selected: dict[str, Path] = {}
    for relative, digest in record["files"].items():
        path = base / relative
        root, name = path.parent.parent, path.parent.name
        if path.name != "SKILL.md" or name not in pack_names or root not in roots:
            continue
        if name not in selected or root == canonical:
            # A stale declared canonical slot is not a license to substitute
            # a surviving legacy copy for it in a runtime visibility verdict.
            selected[name] = path
        try:
            physical = path.resolve(strict=True)
            if (physical == root.resolve(strict=True) / name / path.name and physical.is_file()
                    and hashlib.sha256(physical.read_bytes()).hexdigest() == digest):
                owned[path] = (physical, digest)
        except (OSError, RuntimeError):
            continue
    return owned, dict(owned[path] for path in selected.values() if path in owned)


def discover_entries(
    codex_home: Path, agents_skills_home: Path | None, repo_skills: Path,
    owned: dict[Path, tuple[Path, str]] | None = None,
) -> list[CatalogEntry]:
    if owned is None:
        owned, _ = _catalog_ownership(codex_home, agents_skills_home, _pack_names(repo_skills))
    entries: dict[Path, CatalogEntry] = {}

    def add(skill_dir: Path, group: str) -> None:
        path = skill_dir / "SKILL.md"
        if not path.is_file():
            return
        key = path.resolve()
        witness = owned.get(path.absolute())
        if witness is not None and witness[0] != key:
            witness = None
        if key in entries and (witness is None or entries[key].owner is not None):
            return
        try:
            if witness is None:
                name, desc = _read_name_description(path)
            else:
                name, desc = _read_name_description(key, expected_digest=witness[1])
        except (OSError, ValueError):
            witness = None
            name, desc = _read_name_description(path)
        entries[key] = CatalogEntry(skill_dir.name, "pack" if witness else group,
                                    name, desc, path, witness)

    for root, group in ((codex_home / "skills", "other-codex-home"), (agents_skills_home, "cross-tool")):
        if root is None or not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            if child.name == ".system" and group == "other-codex-home":
                for sub in sorted(child.iterdir()):
                    add(sub, "system-builtin")
            else:
                add(child, group)
    return list(entries.values())


def estimate_catalog(
    entries: list[CatalogEntry],
    context_window: int = REFERENCE_CONTEXT_WINDOW_TOKENS,
    warn_fraction: float = WARN_FRACTION,
    high_fraction: float = HIGH_WARNING_FRACTION,
) -> list[str]:
    ceiling_chars = round(context_window * CEILING_RATIO)
    totals = {group: 0 for group in ALL_GROUPS}
    counts = {group: 0 for group in ALL_GROUPS}
    for entry in entries:
        totals[entry.group] += entry.cost
        counts[entry.group] += 1

    total_chars = sum(totals.values())
    total_count = sum(counts.values())
    external_chars = sum(totals[g] for g in EXTERNAL_GROUPS)
    external_count = sum(counts[g] for g in EXTERNAL_GROUPS)
    fraction = (total_chars / ceiling_chars) if ceiling_chars else float("inf")

    messages = [
        f"Context window: {context_window} tokens (historical reference: {REFERENCE_CONTEXT_WINDOW_TOKENS})",
        f"Estimated ceiling: {ceiling_chars} rendered chars (historical ratio {CEILING_RATIO:.5f})",
        "Runtime visibility is not verified by this estimate.",
        "",
        f"pack             : {counts['pack']:4d} entries, {totals['pack']:7d} chars (pack-owned, can shrink)",
        f"other-codex-home : {counts['other-codex-home']:4d} entries, {totals['other-codex-home']:7d} chars (no matching pack ownership evidence)",
        f"system-builtin   : {counts['system-builtin']:4d} entries, {totals['system-builtin']:7d} chars (no matching pack ownership evidence)",
        f"cross-tool       : {counts['cross-tool']:4d} entries, {totals['cross-tool']:7d} chars (no matching pack ownership evidence)",
        f"external (sum)   : {external_count:4d} entries, {external_chars:7d} chars",
        "",
        f"Total: {total_count} entries, {total_chars} rendered chars",
        f"Fraction of ceiling: {fraction * 100:.2f}%  (warning >= {warn_fraction * 100:.0f}%, high warning >= {high_fraction * 100:.0f}%)",
    ]

    if fraction >= high_fraction:
        messages.append(
            f"WARNING: historical estimate is {fraction * 100:.2f}% of the estimated ceiling "
            f"({total_chars}/{ceiling_chars} chars); runtime visibility is not verified. "
            "Check the actual client and catalog before deciding whether changes are needed."
        )
    elif fraction >= warn_fraction:
        messages.append(
            f"WARNING: historical estimate is {fraction * 100:.2f}% of the estimated ceiling "
            f"({total_chars}/{ceiling_chars} chars); runtime visibility is not verified."
        )
    else:
        messages.append(
            f"ESTIMATE: {fraction * 100:.2f}% of the historical estimated ceiling; "
            "runtime visibility is not verified."
        )
    return messages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--codex-home",
        type=Path,
        default=Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))),
        help="Client configuration and any personal or legacy skills/ (default: $CODEX_HOME or ~/.codex). "
        "This does not relocate the canonical installation.",
    )
    parser.add_argument(
        "--agents-skills-home",
        type=Path,
        default=None,
        help="Canonical Codex skills root, which may also contain external skills (default: ~/.agents/skills).",
    )
    parser.add_argument(
        "--repo-skills",
        type=Path,
        default=DEFAULT_REPO_SKILLS,
        help="This repository's own Codex skill source tree, used to attribute ownership "
        "(default: src.codex/skills).",
    )
    parser.add_argument(
        "--context-window",
        type=int,
        default=None,
        help=f"Model context window in tokens (default: {REFERENCE_CONTEXT_WINDOW_TOKENS}, "
        "a historical calibration, not necessarily the current runtime value).",
    )
    parser.add_argument("--warn-fraction", type=float, default=None)
    parser.add_argument(
        "--high-fraction", "--fail-fraction", dest="high_fraction", type=float,
        default=None,
        help="Historical high-warning threshold; the legacy --fail-fraction alias does not impose a failure.",
    )
    args = parser.parse_args(argv)
    # Explicit calibration requests are offline estimates even when their
    # numeric values equal defaults. Let argparse own aliases/equals syntax.
    explicit_estimate = any(value is not None for value in (
        args.context_window, args.warn_fraction, args.high_fraction))
    if args.context_window is None:
        args.context_window = REFERENCE_CONTEXT_WINDOW_TOKENS
    if args.warn_fraction is None:
        args.warn_fraction = WARN_FRACTION
    if args.high_fraction is None:
        args.high_fraction = HIGH_WARNING_FRACTION

    live_opt_in = os.environ.get("ORCHE_ALLOW_LIVE_CODEX_DIAGNOSTIC") == "1"
    default_agents_home = None
    if args.agents_skills_home is None or (live_opt_in and not explicit_estimate):
        try:
            default_agents_home = _global_home() / ".agents" / "skills"
        except (OSError, ValueError):
            pass  # Unresolved profile is not evidence for attributing files.
    if args.agents_skills_home is None:
        args.agents_skills_home = default_agents_home

    print(f"=== Codex skill catalog budget validation ===")
    print(f"CODEX_HOME: {args.codex_home}")
    print(f"agents-skills-home: {args.agents_skills_home}")
    print(f"repo-skills (expected identities): {args.repo_skills}")

    if not args.repo_skills.is_dir():
        print(f"FAIL: repo-skills ownership reference not found: {args.repo_skills}")
        print("RESULT: FAIL")
        return 1

    codex_skills_root = args.codex_home / "skills"
    default_codex_home = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
    live_requested = (live_opt_in and not explicit_estimate
                      and args.codex_home.resolve() == default_codex_home.resolve()
                      and args.repo_skills.resolve() == DEFAULT_REPO_SKILLS.resolve())
    if args.agents_skills_home is None:
        print("UNVERIFIED: canonical installation profile could not be resolved; "
              "only the selected client directory can be estimated.")
        if not codex_skills_root.is_dir():
            print("RESULT: UNVERIFIED")
            return 1 if live_requested else 0
    if not codex_skills_root.is_dir() and not (args.agents_skills_home and args.agents_skills_home.is_dir()):
        print(f"SKIP: no installed Codex skills catalog found at {codex_skills_root} or {args.agents_skills_home}")
        print("RESULT: SKIP")
        return 0

    runtime_target = (live_requested and default_agents_home is not None
                      and args.agents_skills_home.resolve() == default_agents_home.resolve())
    identities = None
    if runtime_target:
        try:
            identities = _pack_identities(args.repo_skills)
        except (OSError, ValueError):
            pass
        expected_names = set(identities or {})
    else:
        expected_names = _pack_names(args.repo_skills)

    def binding():
        if args.agents_skills_home is None:
            return {}, {}
        return _catalog_ownership(args.codex_home, args.agents_skills_home, expected_names)

    owned, selected = binding()
    entries = discover_entries(args.codex_home, args.agents_skills_home, args.repo_skills, owned)
    messages = estimate_catalog(
        entries,
        context_window=args.context_window,
        warn_fraction=args.warn_fraction,
        high_fraction=args.high_fraction,
    )
    ok = True
    if runtime_target:
        before = RuntimeBinding(identities, selected) if identities is not None else None
        if before is None:
            observation = _runtime_failure("binding-failure", "CATALOG-RUNTIME-BINDING")
        else:
            executable = shutil.which("codex")
            observation = (observe_runtime_catalog(executable, args.repo_skills, before)
                           if executable else _runtime_failure("unavailable", "CATALOG-RUNTIME-UNAVAILABLE"))
            if observation.status in {"complete", "shortened", "omitted-pack"}:
                try:
                    after = RuntimeBinding(_pack_identities(args.repo_skills), binding()[1])
                except (OSError, ValueError):
                    after = None
                if after != before:
                    observation = _runtime_failure("binding-failure", "CATALOG-RUNTIME-BINDING")
        messages.extend(
            (
                "",
                f"Runtime catalog: status={observation.status}, "
                f"entries={observation.total_entries}, "
                f"pack={observation.pack_rendered}/{observation.pack_expected}, "
                f"shortened={observation.shortened_count}, "
                f"removed-chars={observation.shortened_chars}, "
                f"description-length-difference={observation.shortened_chars} "
                "(removed-chars is a deprecated length-difference alias, not removal evidence)",
            )
        )
        if observation.status == "complete":
            ok = True
            messages.append(
                "PASS: CATALOG-COMPLETE; the authoritative model-visible catalog "
                "contains every expected pack identity with complete descriptions."
            )
        elif observation.status == "shortened":
            ok = True
            messages.append(
                "WARNING: CATALOG-DESCRIPTION-SHORTENED; the authoritative "
                "model-visible catalog retains every expected pack identity but "
                f"{observation.shortened_count} descriptions are shorter by "
                f"{observation.shortened_chars} characters in total; "
                "description content and provenance are unverified. "
                "Without version-pinned runtime and render-source binding, "
                "the cause of the difference cannot be established."
            )
        elif observation.status == "omitted-pack":
            ok = False
            messages.append(
                "FAIL: CATALOG-PACK-IDENTITY-OMITTED; missing expected pack skills: "
                + ", ".join(observation.omitted_pack)
            )
        else:
            ok = False
            messages.append(
                f"FAIL: {observation.diagnostic}; authoritative Codex runtime "
                "catalog evidence is unavailable or invalid."
            )
    for message in messages:
        print(message)
    if live_requested and args.agents_skills_home is None:
        print("RESULT: UNVERIFIED")
        return 1
    print("RESULT:", ("PASS" if ok else "FAIL") if runtime_target else "ESTIMATE")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

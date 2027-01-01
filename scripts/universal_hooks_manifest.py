"""Single-owner manifest + drift detection for the scripts/universal-hooks/
canon: which mirrored names are canon-tracked, which pack-owned files are
declared exceptions with no canon counterpart, and how to detect drift.

Deliberately dependency-free: no dataclasses, no subprocess, no argparse, no
shutil. This module exists specifically so that importing it — which
tests/test_universal_hook_surfaces.py does, to avoid re-declaring this same
data and risking the two-owners-drift class this repository has spent a lot
of effort repairing elsewhere — can never be broken by a defect in the CLI or
mutation logic of scripts/sync-universal-hooks.py (which imports THIS module,
not the reverse). A bug in that tool's git integration, argparse setup, or
reporting logic must never be able to take down the parity gate's ability to
even COLLECT; only a bug in this small, stable data contract can, and that
surface is intentionally kept tiny and auditable.

(History: an earlier version of this manifest lived inside
scripts/sync-universal-hooks.py itself, keyed to a `@dataclass(frozen=True)`
DriftEntry. Under this machine's Python 3.14, `dataclasses` resolves
stringified annotations via `sys.modules[cls.__module__]`, which is `None`
until the loading module is registered in `sys.modules` BEFORE `exec_module`
runs — an easy thing to get wrong when loading a hyphenated scripts/ file via
importlib, and exactly what happened here. Splitting the manifest out here
does two independent things: it uses `NamedTuple` instead of `dataclass`
(verified empirically to need no such registration), AND it removes the
larger tool's argparse/subprocess/git-integration code from the parity test's
import path entirely, so a *different* future bug in that larger, more
volatile file can no longer take the parity gate down with it either.)
"""

from __future__ import annotations

import filecmp
import ast
from pathlib import Path
from typing import NamedTuple

# Registered hooks and the canonical/mirrored hook implementation are Python.
# Public POSIX launchers are catalogued by the production-entrypoint contract;
# they are deliberately not part of this mirror set.
HOOK_EXTS = (".py",)
# Literal declaration doubles as the sealed retained catalog wire contract.
REGISTERED_PYTHON_HOOK_FLAGS = ("-B",)

# Python-owned production entrypoints that intentionally retain a thin POSIX
# launcher but are not registered runtime hooks.  Hook health and wrapper
# reclaim must classify these identically: they remain installed files and
# never become registration prerequisites.
NON_REGISTERED_ENTRYPOINT_STEMS = frozenset({
    "await-codex-dispatch",
    "check-publication-safety",
    "invoke-claude-api",
    "invoke-claude-prompt",
    "invoke-codex-prompt",
    "validate-skill-pack",
})

# ---------------------------------------------------------------------------
# Canon-derived name lists + declared pack-only exceptions.
# ---------------------------------------------------------------------------

PACK_ONLY_SCRIPTS = {
    "adapters/claude/agents/scripts": frozenset({
        # Provider-specialized SessionStart context hook: walks the CLAUDE-line
        # .agents-mode.yaml read-order (./.claude/, ~/.claude/) and speaks
        # Agent-tool dispatch idiom; the codex twin walks ./.agents/ + ~/.codex/
        # and speaks role/skill-activation idiom — intentionally different.
        "agents-mode-reminder.py",
        # Neutral Claude scalar-precedence support consumed by the delegation
        # reminder and MCP-force adapter; it is support, not a hook entrypoint.
        "agents_mode_runtime.py",
        # Claude's root force-mode binding uses the universal classifier and
        # has no Codex search-audit counterpart.
        "check-mcp-momentum.py",
        # Claude-line provider transport wrappers (no codex/canon analog).
        "invoke-claude-api.py",
        "invoke-claude-prompt.py",
        "invoke-codex-prompt.py",
        # Claude-line active watcher emitted by the Codex dispatch wrappers;
        # it is provider-specific and has no Codex/canon mirror.
        "await-codex-dispatch.py",
        # Per-pack validator (content differs per pack by design).
        "validate-skill-pack.py",
    }),
    "src.codex/skills/lead/scripts": frozenset({
        "agents-mode-reminder.py",  # see above
        # Codex first-match scalar support shared by its pack-only reminders.
        "agents_mode_runtime.py",
        "validate-skill-pack.py",
    }),
}

PACK_ONLY_HOOKS = {
    "adapters/claude/agents/hooks": frozenset({
        # Claude-only typed-routing audit: keys on the subagent-dispatch tool
        # (captured tool_name "Agent"). Codex CLI exposes no analogous
        # subagent-dispatch tool, so there is no Codex/canon mirror.
        "check-typed-routing.py",
        # Dispatch-time invariant registry (round-depth observer,
        # work-items/active/2026-07-26-registry-bug-sweep/
        # design-round-cap-observer.md), imported by check-typed-routing.py
        # above -- not a registered hook entry itself (no shell wrapper),
        # so it carries no hooks.json/installer obligation. Single-tree for
        # the same reason as its adapter: it keys on the Agent dispatch tool,
        # which Codex CLI has no analog for.
        "dispatch_sentinels.py",
    }),
    "src.codex/skills/lead/hooks": frozenset({
        # Codex root-only, agents-mode-aware mid-turn reminder. Claude has its
        # own provider runtime and no accepted equivalent in this change.
        "check-parallel-mcp-momentum.py",
    }),
}

# Single source of truth for the Python targets that are registered as hooks.
# Canon files such as hook_common.py and check-publication-safety.py are support
# or manual-command surfaces, not hook registrations. Provider-only files are
# similarly registered only when this mapping names them.
REGISTERED_HOOK_STEMS_BY_PLATFORM = {
    "claude": frozenset({
        "agents-mode-reminder",
        "check-bugfix-discipline",
        "check-git-push-gate",
        "check-machine-local-path",
        "check-mcp-momentum",
        "check-no-trash-in-repo",
        "check-passive-polling-stop",
        "check-repository-orientation",
        "check-scratch-valuables",
        "check-stale-relation-residue",
        "check-typed-routing",
        "mcp-usage-reminder",
        "turn-anchor-reminder",
    }),
    "codex": frozenset({
        "agents-mode-reminder",
        "check-bugfix-discipline",
        "check-git-push-gate",
        "check-machine-local-path",
        "check-no-trash-in-repo",
        "check-parallel-mcp-momentum",
        "check-passive-polling-stop",
        "check-repository-orientation",
        "check-scratch-valuables",
        "check-stale-relation-residue",
        "mcp-usage-reminder",
        "turn-anchor-reminder",
    }),
}

HOOK_METADATA = (
    ("check-bugfix-discipline", "scripts", "PreToolUse", "Edit|Write|NotebookEdit|apply_patch"),
    ("check-git-push-gate", "scripts", "PreToolUse", "Bash|PowerShell"),
    ("check-passive-polling-stop", "scripts", "Stop", None),
    ("check-machine-local-path", "hooks", "PreToolUse", "Edit|Write|NotebookEdit|apply_patch"),
    ("check-no-trash-in-repo", "hooks", "PreToolUse", "Edit|Write|NotebookEdit|apply_patch|Bash|PowerShell"),
    ("check-parallel-mcp-momentum", "hooks", "PreToolUse", "Edit|Write|NotebookEdit|apply_patch|Bash|PowerShell|shell_command|exec_command"),
    ("check-stale-relation-residue", "hooks", "PreToolUse", "Edit|Write|NotebookEdit|apply_patch"),
    ("check-repository-orientation", "hooks", "PreToolUse", "Edit|Write|NotebookEdit|apply_patch|Bash|PowerShell|shell_command|exec_command"),
    ("check-mcp-momentum", "hooks", "PreToolUse", "Grep|Bash|PowerShell|shell_command|exec_command"),
    ("mcp-usage-reminder", "scripts", "SessionStart", None),
    ("check-typed-routing", "hooks", "PreToolUse", "Agent"),
    ("agents-mode-reminder", "scripts", "SessionStart", None),
    ("check-scratch-valuables", "scripts", "SessionStart", None),
    ("turn-anchor-reminder", "scripts", "UserPromptSubmit", None),
)
HOOK_DIRECTORY_OVERRIDES = {("claude", "check-mcp-momentum"): "scripts"}
HOOK_SCRIPT_OVERRIDES = {"check-git-push-gate": "check-git-push-gate-runner.py"}


def hook_artifact_target(platform: str, installed_root: Path, marker: str) -> Path | None:
    return next((path for _, path, _, _ in _catalog_specs(
        platform, installed_root, {marker}, HOOK_METADATA, HOOK_DIRECTORY_OVERRIDES,
        HOOK_SCRIPT_OVERRIDES, require_complete=False)), None)


def _catalog_specs(platform, root, membership, metadata, directories, scripts, *, require_complete=True):
    specs = []
    for stem, directory, event, matcher in metadata:
        if stem in membership:
            directory = directories.get((platform, stem), directory)
            script = scripts.get(stem, f"{stem}.py")
            if (directory not in {"hooks", "scripts"} or not script.endswith(".py")
                    or any(c in script for c in "/\\:") or any(ord(c) < 32 for c in script)):
                raise ValueError("invalid registered hook path")
            specs.append((stem, root / directory / script, event, matcher))
    if require_complete and (len(specs) != len(membership) or {stem for stem, *_ in specs} != membership):
        raise ValueError("registered hook membership did not resolve uniquely")
    return specs


def registered_hook_specs(platform: str, installed_root: Path):
    return _catalog_specs(platform, installed_root, registered_hook_stems(platform),
                          HOOK_METADATA, HOOK_DIRECTORY_OVERRIDES, HOOK_SCRIPT_OVERRIDES)


def retained_hook_specs(catalog: Path, platform: str, installed_root: Path):
    return retained_hook_contract(catalog, platform, installed_root)[1]


def retained_hook_contract(catalog: Path, platform: str, installed_root: Path):
    """Read exact invocation flags and hook specs as data; never import retained code."""
    names = {"REGISTERED_PYTHON_HOOK_FLAGS", "REGISTERED_HOOK_STEMS_BY_PLATFORM", "HOOK_METADATA",
             "HOOK_DIRECTORY_OVERRIDES", "HOOK_SCRIPT_OVERRIDES"}
    with catalog.open("rb") as stream:
        source = stream.read(65537)
    if len(source) > 65536:
        raise ValueError("retained hook catalog is oversized")
    values = {}
    try:
        for node in ast.parse(source).body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                target = node.targets[0]
                if isinstance(target, ast.Name) and target.id in names:
                    if target.id in values:
                        raise ValueError("duplicate retained hook catalog declaration")
                    values[target.id] = node.value
        table = values.pop("REGISTERED_HOOK_STEMS_BY_PLATFORM")
        if not isinstance(table, ast.Dict):
            raise ValueError("retained membership is not a literal mapping")
        member, = (value for key, value in zip(table.keys, table.values)
                   if isinstance(key, ast.Constant) and key.value == platform)
        if (not isinstance(member, ast.Call) or not isinstance(member.func, ast.Name)
                or member.func.id != "frozenset" or len(member.args) != 1 or member.keywords):
            raise ValueError("retained membership is not a literal frozenset")
        # Earlier stock catalogs have no flag declaration. A present declaration
        # must describe the supported stock format, never operator-selected flags.
        flags = ()
        if "REGISTERED_PYTHON_HOOK_FLAGS" in values:
            flags = ast.literal_eval(values["REGISTERED_PYTHON_HOOK_FLAGS"])
            if flags != REGISTERED_PYTHON_HOOK_FLAGS:
                raise ValueError("unsupported retained Python hook flags")
        return flags, _catalog_specs(
            platform, installed_root, frozenset(ast.literal_eval(member.args[0])),
            *(ast.literal_eval(values[name]) for name in
              ("HOOK_METADATA", "HOOK_DIRECTORY_OVERRIDES", "HOOK_SCRIPT_OVERRIDES")),
        )
    except (AttributeError, KeyError, SyntaxError, TypeError, ValueError) as exc:
        raise ValueError("invalid retained hook catalog") from exc

MIRROR_SCRIPT_DIRS = ("adapters/claude/agents/scripts", "src.codex/skills/lead/scripts")
MIRROR_HOOK_DIRS = ("adapters/claude/agents/hooks", "src.codex/skills/lead/hooks")

# A universal implementation may be specialized by one provider at a different
# source-hygiene placement.  Exclusions are explicit and path-scoped so a
# provider cannot silently drop an otherwise universal file.
MIRROR_EXCLUSIONS = {
    "adapters/claude/agents/hooks": frozenset({"check-mcp-momentum.py"}),
}


def canon_root(root: Path) -> Path:
    return root / "scripts" / "universal-hooks"


def canon_names(root: Path, subdir: str) -> tuple[str, ...]:
    """Derive the required-name list by GLOB of the canon dir itself — never a
    hardcoded tuple, so a new universal hook/script is picked up automatically
    and a stale name disappears automatically."""
    d = canon_root(root) / subdir
    return tuple(sorted(
        p.name for p in d.iterdir()
        if p.is_file() and p.suffix in HOOK_EXTS
    ))


def registered_hook_stems(platform: str) -> frozenset[str]:
    """Return the complete hook-registration set for one production provider."""
    try:
        return REGISTERED_HOOK_STEMS_BY_PLATFORM[platform]
    except KeyError as exc:
        raise ValueError(f"unsupported platform: {platform}") from exc


def mirror_names(root: Path, subdir: str, mirror_rel_dir: str) -> tuple[str, ...]:
    """Return the canon-derived names owned by one concrete mirror."""
    excluded = MIRROR_EXCLUSIONS.get(mirror_rel_dir, frozenset())
    return tuple(name for name in canon_names(root, subdir) if name not in excluded)


# ---------------------------------------------------------------------------
# Drift detection (shared by the --check CLI surface and the parity test).
# ---------------------------------------------------------------------------

class DriftEntry(NamedTuple):
    canon_path: Path
    mirror_path: Path
    mirror_rel: str  # e.g. "adapters/claude/agents/scripts/check-foo.py", posix-style


def find_drift(root: Path) -> list[DriftEntry]:
    drift: list[DriftEntry] = []
    for subdir, mirror_dirs in (("scripts", MIRROR_SCRIPT_DIRS), ("hooks", MIRROR_HOOK_DIRS)):
        c_dir = canon_root(root) / subdir
        for mirror_rel_dir in mirror_dirs:
            names = mirror_names(root, subdir, mirror_rel_dir)
            m_dir = root / Path(mirror_rel_dir)
            for name in names:
                c_path = c_dir / name
                m_path = m_dir / name
                if not m_path.is_file() or not filecmp.cmp(c_path, m_path, shallow=False):
                    drift.append(DriftEntry(
                        canon_path=c_path,
                        mirror_path=m_path,
                        mirror_rel=f"{mirror_rel_dir}/{name}",
                    ))
    return drift

# Repository Source Hygiene — Reference

This is a reference document for the source-tree organization rule `Directory-level entity separation` and the artifact disposition rule `Artifact disposition and project hygiene`, both defined in `shared/AGENTS.shared.md` under `### Scope and ownership discipline`. It is **NOT** installed into target projects — it is a methodology reference plus repo-local concretization for this monorepo.

## Rules summary

Two rules govern source-tree hygiene:

1. **Directory-level entity separation** — every source directory has one primary entity type and ownership/lifecycle contract; the directory's purpose must be expressible in one sentence; new files placed by classifying owner/lifecycle + I/O contract.
2. **Artifact disposition and project hygiene** - producers promptly move confirmed unnecessary, quiescent artifacts to trash under the shared trash-first rule, without a failed-deletion prerequisite. Trash is safe for complete manual emptying, never required evidence or recovery storage. Preserve unknown, valuable and active material outside it; ownership, authority, no-overwrite and current readback remain required. Permanent deletion is a distinct authorized action only from trash; the coordinator stays read-only.

## Scratch-independent recovery

The shared **Artifact disposition and project hygiene** rule remains the owner.
Important edits, unpublished commits and required acceptance/recovery evidence
cannot exist only in `.scratch/` or another disposable area. Existing canonical
source and artifact storage outside that area is sufficient; do not create a
second backup registry, lifecycle engine or mandatory archive for trivial work.

- At meaningful checkpoints and before pause, handoff, acceptance or cleanup,
  preserve staged, unstaged, and required untracked changes under that owner.
  A named Git ref is useful only when its Git common directory and required
  objects are outside disposable storage. Check missing objects and Git
  alternates; a worktree outside scratch can still depend on a Git store inside it.
  Conversely, a temporary worktree may use an independent common store with a
  retained named ref; its uncommitted changes still need separate preservation.
- For required evidence or patches, copy into the existing canonical artifact
  location and re-read the destination to verify the content or inventory. A
  pointer, filename, commit label, `.gitignore` entry or remembered tool output
  does not make scratch archival. Durable complete supported tool returns remain
  acceptable evidence under the existing resource-lifecycle contract.
- Keep raw/private evidence local and ignored. Preservation does not authorize publication
  or force committing sensitive logs, generated payloads or unrelated user files.
  Preserve user changes and never overwrite another artifact to create a checkpoint.
- Reproducible caches, test fixtures and rebuildable tools may remain temporary.
  If the only required copy is still there, retain it until preservation succeeds
  and recovery from the authorized destination is verified. If recovery is blocked,
  record the hold and keep the copy. A local commit does not satisfy a required
  remote handoff. Do not delete scratch as a test.
- This guarantees independence from disposal of the temporary workspace, not off-site backup
  or survival of a disk failure. Do not claim stronger durability than was checked.

The SessionStart watchdog remains a cheap advisory: existing blobs and ignored
log/cache patterns do not prove that cleanup is safe. The existing owned-tree
cleanup proof separately checks current raw bytes without Git filters or a
stat-only hash cache, retained branch/tag reachability, and an independent Git
common store without alternates. It runs for the selected disposition, not for
every command. Unknown proof retains that entry while independently ready work
continues. Blob matching preserves bytes, not an otherwise unrecorded directory
layout or metadata; canonical artifact promotion still owns those requirements.

## Instruction scope across work areas

The shared **Repository orientation; Mechanism inventory before new paths** rule owns instruction discovery for every additional directory/repository, including parallel assignments. Resolve that target's applicable local instruction chain before operating there; startup guidance for another working directory is not a substitute, and deeper policies stay scoped to their subtree. Apply **Context handoff economy**: reuse applicable unchanged guidance only when it is already in the receiver's actual context, and supply missing or uncertain target instructions through the existing trusted input path before relying on them. Reading or forwarding instructions does not expand permissions. This is Orchestrarium guidance, not a guarantee of automatic host loading or a registry of machine paths or special-case folders.

## What counts as an "entity type"

An entity type is the **kind of work the file does**, classified by:

- **Actor or lifecycle that owns or invokes it.** Runtime hook (PreToolUse/Stop, called by Claude/Codex CLI); agent-side wrapper (called by agent during session via tool); installer (called by maintainer during `--global` install); validator (called by CI or maintainer); gate (deny-on-fail check before publication action); skill/command (called by agent via Skill or slash-command); runtime helper (called by user or scripts in target projects after install).

- **Input/output contract or side effects.** What the file consumes (stdin envelope / argv / config file / file-system state) and produces (structured-deny JSON / exit code / written file / git ref / log entry). Two files with the same contract are the same entity type; two files with different contracts are not.

Language variants of the same command with the same contract count as **one entity**, not multiple. In this monorepo's Codex/Claude production surfaces, Python owns executable-script logic: a `.py` sibling holds all executable decision logic. A `.sh` sibling is permitted only as a thin unconditional launcher that locates Python and `exec`s that named `.py` owner while forwarding stdin, arguments, and exit status. It must not parse inputs, read configuration, implement decisions, or be retained as a rollback copy. `.ps1` implementations and rollback copies are not retained in those production surfaces. This is an Orchestrarium repository policy, not a rule installed into arbitrary target repositories.

## Executable-script ownership (Orchestrarium only)

The owner boundary is **implementation logic**, not filename extension. Python owns the logic so Windows and POSIX execute one maintained decision path. A launcher may do only the platform-neutral mechanics needed to find and `exec` its Python sibling; it cannot acquire fallback policy, duplicate validation, a configuration parser, or any separate behavior.

When an admitted maintenance change finds an independent `.sh` or `.ps1` implementation in a Codex/Claude production surface, it migrates that behavior into the existing Python owner or deletes the dead file in the same change. Do not preserve the old file as a rollback profile: version control already preserves recoverable source history. This rule intentionally does not authorize a mechanical mass rewrite of unrelated files.

## This repo's grandfathered exceptions

`shared/AGENTS.shared.md` `Directory-level entity separation` requires directories to organize around one primary entity type. The Orchestrarium monorepo has **three deliberately co-located directories** that serve a documented design constraint and are exempt from the per-entity-type split:

- `adapters/claude/agents/scripts/` — Claude pack: co-locates blocking-enforcement hooks (`check-bugfix-discipline.*`, `check-git-push-gate.*`, `check-passive-polling-stop.*`, plus the shared `hook_common.py`), SessionStart context hooks (`mcp-usage-reminder.*`, `agents-mode-reminder.*`), provider invocation wrappers (`invoke-claude-api.*`, `invoke-claude-prompt.*`, `invoke-codex-prompt.*`), publication gates (`check-publication-safety.*`), and pack validators (`validate-skill-pack.*`).

- `src.codex/skills/lead/scripts/` — Codex pack: same entity-type co-location pattern (without locally authored prompt-invocation wrappers; the installer projects the canonical wrappers from `scripts/` into both runtimes).

- `scripts/` (repo root) — co-locates production installer entrypoints (`install-{claude,codex}.py` plus thin `.sh` launchers and `install-hypothesis-hook.py`), agents-mode helpers (`normalize-agents-mode.py`, `sync-agents-mode-docs.py`, `validate-agents-mode-{contract,installers}.py`), work-item helpers (`agent-run-ledger.*`, `check-agent-run-ledger-contract.py`, `check-work-items-state.*`, `validate-work-item-state.*`), and the publication gate (`check-publication-gate.py` plus its thin `.sh` launcher).

**Rationale.** These directories ship as flat units to user projects via `scripts/install-{claude,codex}.{sh,ps1}`. Install scripts hardcode the source-tree paths and the destination-tree paths. User documentation, hooks.json command paths, settings.json command paths, and operator memory of "where things live" all point at these paths. Splitting the directories into per-entity-type subdirectories would force:

- Every existing user install to migrate to a new layout (no clean rollover path for already-installed packs).
- Every Codex/Claude hook entry to update its command path (forcing re-trust on Codex side).
- Every documentation reference and example invocation across `INSTALL.md`, `CLAUDE.md`, `AGENTS.codex.md`, `README.md`, and pack-internal docs to update.

The cost-vs-benefit of forcing this refactor on every existing operator install does not justify the gain from cleaner per-entity-type filesystem layout, because the existing naming convention (`check-*` / `invoke-*` / `validate-*` / `install-*` / etc.) already provides per-entity-type discoverability.

**The exception is grandfathered for wrappers, validators, and installers — and AMENDED for hooks** (decision `work-items/decisions/2026-07-11-hook-placement-gate-semantics.md`). Hook placement follows **gate semantics**, not the generic new-entity-type rule:

- A **warn-only audit hook** (contract: reads its own call's `tool_input`, writes a stderr warning, ALWAYS allows, fails open) → the typed `agents/hooks/` / `skills/lead/hooks/` dir, byte-identical to its `scripts/universal-hooks/hooks/` canon source (set-equality-gated by `tests/test_universal_hook_surfaces.py`).
- A **blocking-enforcement hook** (PreToolUse `permissionDecision: deny` / Stop `decision: block` payloads) or a **SessionStart context hook** → the co-located `agents/scripts/` / `skills/lead/hooks/`-sibling `scripts/` dir beside `hook_common.py`. A universal one is byte-identical to its `scripts/universal-hooks/scripts/` canon source; a provider-specialized one (per-provider config paths or directive wording, e.g. `agents-mode-reminder.*`) carries NO canon copy and is instead DECLARED, with a justification, in the gate's per-pack allowlist (`PACK_ONLY_SCRIPTS` in `tests/test_universal_hook_surfaces.py`). An undeclared scripts/-dir hook fails the gate.
- A new wrapper → typed subdirectory under `agents/wrappers/`, NOT alongside the co-located legacy dir.
- A new validator → typed subdirectory under `validators/`, NOT into root `scripts/` if its lifecycle differs from existing co-located items.
- Byte-identical canon status is enforced by `tests/test_universal_hook_surfaces.py` but was never PROPAGATED by anything — every lane had to hand-copy to the other two trees from memory (`work-items/bugs/2026-07-26-mirror-parity-is-detected-but-never-propagated.md`). `scripts/sync-universal-hooks.py --sync` now propagates the canon dir to both provider mirrors, refusing (never guessing) a file whose mirror copy carries uncommitted local changes it cannot safely overwrite; `--check` is the fast, standalone pre-report drift check for a lane's own targeted pass. Edit the canon copy, never a mirror directly.

Rationale for the hook amendment: proximity to `hook_common.py` is a placement convention, not an import necessity — the audit hooks in `agents/hooks/` import `hook_common` across directories via an explicit `sys.path` shim. The axis that actually held in practice is gate semantics: `agents/hooks/` is the coherent warn-only-audit family (one identical I/O contract), while blocking and session-context hooks share the envelope-consuming runtime family in `agents/scripts/`. When in doubt, evaluate per the Rule 1 classification test (owner/lifecycle + I/O contract). The presence of these co-located directories is NOT permission to add a fourth co-located dir, nor to grow them with entity types other than the hook classes named above.

## Per-rule worked examples

### Rule 1 — Directory-level entity separation

**Example: adding a new structural-enforcement hook.**

A future maintainer wants to add `check-active-probe-discipline.{py,sh,ps1}` (catches "agent claimed X is unavailable without probe"). The classification:

- Actor/lifecycle: Stop event runtime hook, fired by Claude/Codex CLI's PreToolUse/Stop hook surface.
- I/O contract: reads PreToolUse Stop envelope from stdin; writes `{"decision":"block","reason":"..."}` to stdout or exits 0.

This matches the existing hook entity family (same owner: runtime hook system; same contract: stdin JSON envelope → stdout block payload). **Per the amended placement law**, gate semantics decide the dir: this hook BLOCKS (emits `{"decision":"block"}`), so it belongs in the co-located `agents/scripts/` / `skills/lead/scripts/` dir beside `hook_common.py`, with a byte-identical canon copy added to `scripts/universal-hooks/scripts/` (the parity test picks it up automatically — the name lists are glob-derived from the canon dir).

Had the same hook been a warn-only audit instead (stderr warning, always allow), it would belong in the typed `agents/hooks/` / `skills/lead/hooks/` dir with its canon copy in `scripts/universal-hooks/hooks/`. And had it been provider-specialized (different config paths or directive text per provider, like `agents-mode-reminder.*`), it would ship per-pack in `scripts/` with NO canon copy and a justified entry in the gate's `PACK_ONLY_SCRIPTS` allowlist.

### Rule 2 — Trash hygiene and archival

**Example: replacing a script.**

A maintainer rewrites `scripts/validate-agents-mode-contract.py` into `scripts/validate-agents-mode-contract-v2.py` because the v2 changes the public CLI surface and adopters need migration time.

- If the v1 file is preserved in `git log` and migration docs reference both versions for ~1 release → keep v1 in place temporarily with a `# DEPRECATED: replaced by validate-agents-mode-contract-v2.py — remove after 2026-Q3` header comment.
- If v1 has no callers and serves only history, move the obsolete working copy to trash under the shared rule; Git history preserves the file. Any required, authorized permanent deletion happens later only from trash.
- If v1 captures a hard-won bug fix logic that v2 might lose → move to `scripts/archive/validate-agents-mode-contract-v1.py` with a one-line breadcrumb in `scripts/README.md` explaining why archived.

Subject to `Worktree safety`: do not delete or move v1 files that aren't part of the v2-replacement task. Restrict archival to files inside the admitted change surface.

## Local Git exclusion maintenance

The code-fix diagnostic hook does not treat a write to the repository's verified local Git ignore file, `info/exclude`, as a code fix. It grants no write authority. The Git-operation owner follows [Temporary-file hygiene](../AGENTS.shared.md#operational-and-environment-safety); repository, tool and publication boundaries still apply. Other Git metadata, ambiguous inputs and patches that also touch code keep their normal checks.

## Cross-references

- Shared rules: `shared/AGENTS.shared.md` `### Scope and ownership discipline`.
- Per-pack maintenance overlays: `AGENTS.md` (Codex maintainer overlay), `CLAUDE.md` (Claude maintainer overlay) — both point at this reference.
- Related rules: `Worktree safety` (`shared/AGENTS.shared.md` `### Operational and environment safety`), `Change-surface minimization`, `Ownership / extension-seam hygiene`, `Interface and encapsulation hygiene`.

## Terms and Abbreviations

- **Entity type**: the kind of work a source file does, classified by actor/lifecycle plus input/output contract.
- **Grandfathered exception**: a documented co-located directory that exists for a deliberate design constraint, exempt from the per-entity-type split; for hooks the placement register is the gate-semantics law above, for other entity types the exception is closed to new contents.
- **Worktree safety**: the existing rule against modifying files outside the admitted change surface (`shared/AGENTS.shared.md` `### Operational and environment safety`).
- **Classification test**: the two-signal placement check (actor/lifecycle + I/O contract) applied before adding or moving any source file.
- **Repo-local concretization**: per-repo extension of a shared rule, declared in `AGENTS.md` / `CLAUDE.md` or in a repo-specific shared reference like this document.

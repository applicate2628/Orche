# New Session Guide

Use this guide at the start of a new Orchestrarium maintenance session. Its purpose is to prevent the same orientation questions from being re-answered in chat.

## First Principles

| Rule | Operational meaning |
|---|---|
| This repository is the source of truth | Fix Orchestrarium source first: `shared/`, `src.codex/`, `adapters/claude/`, `scripts/`, `docs/`, and root docs. |
| Installed copies are runtime outputs | `$HOME/.agents/skills/` is Codex's installed skill tree; `.claude/skills/` is an independent ordinary copy for that selected adapter. Shared installed links are legacy migration inputs, not the current output layout. `$HOME/.agents/contracts/` remains the live canonical global Codex contract surface; skill-body mapping does not establish other contract-file origins. `$HOME/.codex/` holds Codex configuration and runtime metadata. `~/.claude/`, project `.agents/`, and project `.claude/` are also installed/runtime surfaces. Patch them only after the source owner is updated, and only when current sessions need the behavior before reinstall. |
| Do not treat stale installs as canon | A broken or stale global/local install can explain a symptom, but the durable fix belongs in the owning source file unless the problem is purely local state. |
| Do not create source from runtime guesses | Before adding a new path or mechanism, identify the owning source surface and installer propagation path. |
| Keep provider boundaries explicit | Codex-specific runtime metadata belongs in `src.codex/`; Claude Agent-tool wrappers belong in `adapters/claude/`; shared semantics belong in `shared/` plus affected provider addenda. |

## Start-of-Session Checklist

1. Confirm the current directory is the Orchestrarium checkout root: it contains `shared/AGENTS.shared.md`, `src.codex/`, and `adapters/claude/`. Do not work from a parent container directory or a standalone provider checkout by accident.
2. Run `git status --short -uall` before editing. Preserve unrelated local changes.
Before pausing or handing off, keep important source changes, unpublished commits and required evidence outside disposable storage under the existing canonical owner. Verify the Git common directory/object availability or destination bytes, not only a path or ref name; follow the shared artifact-disposition rule. Do not delete temporary data to test recovery.

3. Classify the surface before changing it:
   - shared governance or cross-provider behavior -> `shared/AGENTS.shared.md` and `shared/references/`
   - Codex runtime pack -> `src.codex/`
   - Claude Code runtime pack -> `adapters/claude/`
   - operator docs -> `docs/`, `README.md`, `INSTALL.md`
   - release-relevant tracked change -> `RELEASE_NOTES.md`
4. For a user-reported defect, capture the concrete symptom, the source `file:line`, and the hypothesis chain before the first edit.
5. If the symptom is visible only in an installed runtime, inspect the installed copy, then backtrack to the source owner and installer path.
6. After source changes, sync the live installed copy only when immediate current-session behavior matters. Say explicitly that the live edit is a runtime sync, not the canonical fix.
7. Run the narrowest relevant validators first, then broader pack validators before closeout.
8. Apply the shared session persistence rule: with an active work-item, write only its canonical artifact and root ledger result; trivial work writes nothing; a meaningful standalone result with no active item may use one `.reports/` summary, while an explicitly requested standalone plan may use one `.plans/` snapshot. Raw logs and task memory remain local-only.

## Source Map

| Need | Primary source |
|---|---|
| Shared governance loaded into installed `AGENTS.md` | `shared/AGENTS.shared.md` |
| Shared design-only methodology | `shared/references/` |
| Canonical runtime skill bodies | Canonical runtime skill bodies for the current Codex/Claude monorepo install: `src.codex/skills/<name>/SKILL.md`; verify the installer materialization edge for the selected layout. |
| Codex skill UI metadata | `src.codex/skills/<name>/agents/openai.yaml` |
| Codex platform addendum and hooks | `src.codex/AGENTS.codex.md`, `src.codex/skills/lead/scripts/`, `src.codex/skills/lead/hooks/` |
| Claude role entrypoints | Claude Agent entrypoints/bootstrap: `adapters/claude/agents/<role>.md`. Wrappers activate installed skill entrypoints; their canonical skill body comes from the Source row above. In this production route, `adapters/claude/skills/` is historical migration-comparison input, not a separate live skill-body owner. `agents/lead.md` activates `/lead` with main-agent `initialPrompt` and rejects stale dispatch; the other wrappers retain provider routing authority. |
| Claude slash commands | `adapters/claude/commands/agents-*.md` |
| Claude common-skill projections | The secondary adapter receives independent skill copies from the common source through the production installer; historical Source comparison trees stay protected unless compatibility migration is explicitly admitted. |
| Provider-specific addenda | `references-codex/`, `adapters/claude/references/` |
| Agents-mode schema and defaults | `shared/agents-mode.schema.json`, `shared/agents-mode.presets.json`, `shared/agents-mode.defaults.yaml` |
| Installers | Python entry points `install.py`, `scripts/install-codex.py`, and `scripts/install-claude.py`; matching `.sh` files are thin POSIX launchers. |
| Release log | `RELEASE_NOTES.md` |

## Runtime Map

| Runtime surface | Meaning |
|---|---|
| `$HOME/.agents/skills/` | Codex-owned installed skill tree. A selected secondary adapter has independent ordinary skill copies under its own client root; legacy shared projections require explicit migration. |
| `$HOME/.agents/contracts/` | Live canonical global Codex contract surface. |
| `$HOME/.codex/` | Codex configuration, hooks, native-role metadata, and retained provider-root compatibility outputs; not the canonical skills/contracts tree. |
| `~/.claude/` | Global installed Claude Code pack and live Claude runtime state. |
| `.agents/` in a target project | Project-local installed Codex runtime output. Not normally committed. |
| `.claude/` in a target project | Project-local installed Claude Code runtime output. Not normally committed except project policy files when intentionally initialized. |

Inside this monorepo, a missing project-local `.agents/` tree is not a misconfiguration. Maintainers may rely on the global `$HOME/.agents/` skill/contract tree plus `$HOME/.codex/` configuration while editing source.

## Common Maintenance Patterns

| Symptom | Correct first move |
|---|---|
| Codex skill label, trigger, or default prompt is wrong | Edit `src.codex/skills/<skill>/SKILL.md` and/or `agents/openai.yaml`; then sync `$HOME/.agents/skills/<skill>/` only if immediate behavior is needed. |
| Common skill behavior is wrong across providers | Edit the canonical body once in `src.codex/skills/<skill>/SKILL.md`. Change a provider wrapper or addendum only for provider-specific behavior, and verify each affected installed projection. Update shared docs/indexes when the public contract changes. |
| Claude behavior relies on `Agent` or slash-command mechanics | Keep that change in `adapters/claude/`; do not rewrite it for Codex unless there is a Codex-native owner. |
| Codex behavior lacks a direct Agent tool | Check available Codex subagent or MCP tooling in the current runtime; if unavailable, record the gap honestly instead of pretending the Claude mechanism exists. |
| Installed runtime has stale behavior | Verify the live installed file, patch source first, then reinstall or explicitly sync the installed file as a temporary live-runtime update. |
| Editing a script/hook shared by `scripts/universal-hooks/`, `adapters/claude/agents/`, and `src.codex/skills/lead/` | Edit ONLY the copy under `scripts/universal-hooks/{scripts,hooks}/` — it is the stated canon (`tests/test_universal_hook_surfaces.py:10-11`), never a mirror. Then run `python scripts/sync-universal-hooks.py --sync` to propagate, and `--check` before reporting a result — do not rely on remembering "the other two trees"; that manual-memory step is exactly what produced a false-green test run in a prior session (`work-items/bugs/2026-07-26-mirror-parity-is-detected-but-never-propagated.md`). |
| Shared governance changes | Update `shared/AGENTS.shared.md`, affected `shared/references/`, provider addenda, validator fingerprints if required, and `RELEASE_NOTES.md`. |
| Context compaction loses active work | Restore active task, next unchecked step and open evidence gates; reconcile current authority under shared **Goal resumption and hold currency**, rather than reviving fulfilled one-off parking/no-Goal requests from recovery. Ordinary or unenrolled/no-Goal tasks retain their existing workflow. |
| User says to stop closeout and work | Treat it as a continue-working correction, not a request for acknowledgement. Take the next concrete action in the active task immediately unless a real blocker prevents action. |

## Validation

Run the smallest useful check first, then the affected pack checks.

- When a failure recurs, use the existing bug-hunting and review-loop owners to find which invariant or verification step let the class recur. Add the smallest regression check at that boundary instead of another workflow.
- For independent verification, give the reviewer the frozen input and acceptance criteria before sharing the author's conclusion. Reconcile findings and conclusions against that same input afterward.
- Release installation and rollback evidence names the exact source commit, platform, installed target and result of each scenario. A changed candidate, a dry run or a neighboring platform does not inherit that acceptance.

| Change surface | Checks |
|---|---|
| Shared spine and affected derived consumers | `python scripts\validate-agents-spine.py --spine shared\AGENTS.shared.md`; follow existing producer/manifest dependencies and run each affected consumer's check (provider-prompt source parity: `python scripts/validate-provider-prompt-projections.py --require --scope source --source-root .`). For interactive authoring, add `--authoring-diagnostic` to that command: on a source digest mismatch it reports the already-observed SHA-256 as UNVERIFIED. The check still fails, changes no files and does not establish an accepted pin. The ordinary command and build checks remain unchanged. |
| Codex pack | `bash src.codex/skills/lead/scripts/validate-skill-pack.sh` |
| Claude pack | `bash adapters/claude/agents/scripts/validate-skill-pack.sh` |
| Agents-mode docs/schema | `python scripts\sync-agents-mode-docs.py --root . --check` |
| universal-hooks canon vs. mirrors (run before reporting any change to a mirrored script/hook) | `python scripts\sync-universal-hooks.py --check` |
| Installer behavior | `python scripts\validate-agents-mode-installers.py --root .` |
| Diff hygiene | `git diff --check` |
| Publication safety before push/release | `python scripts/check-publication-gate.py` or `bash scripts/check-publication-gate.sh` |

### Refreshing selected Lead source projections

After composing managed Lead source changes, refresh the derived successor
hashes once before final source review. Use an exact candidate source commit,
the independently reviewed admission-base commit, and any previously reviewed
stock companion-pair commit required for a retained cohort. Run from an
approved isolated development checkout:

```sh
python -B -m scripts.maintenance.refresh_selected_lead_role_projection --candidate <exact-source-commit> --admitted-base <exact-reviewed-commit> --historical-pair <exact-reviewed-stock-commit> --target windows-x64 --retained-copy no --output selected-lead-supplier.json
```

Repeat `--historical-pair` only for additional admitted stock pairs. The
command extracts the exact candidate source into private checkout `.scratch`,
materializes the application members using that candidate's bundle selection,
and runs its canonical Lead stage on those selected bytes. Supply the actual
bundle target and `--retained-copy yes` only for a bundle containing the
native retained-copy member (`no` for the ordinary bundle); neither is inferred
from the authoring machine. It emits a create-only table artifact under
`.scratch`. Omit `--output` for raw table bytes on standard output. Retain the
printed candidate, admission-base, target, retained-copy profile and artifact digest
with the result. The source owner verifies the bound candidate and explicitly
incorporates the proposed table into the final reviewed change. The tool
never overwrites the source table. It derives only destination tree hashes
while preserving the reviewed origin and companion-pair decisions. If a previously accepted release adds a new origin, its exact
source authorization is separately authored and reviewed before generation
uses it as a base. A source commit hash identifies bytes, not authorization.
Do not use a workstation's installed tree to admit an origin. Final review,
bundle qualification and installer receipt checks remain unchanged.

### Combining development checks

Use the [plan](orchestrarium-2.0-plan.md#december-27-implementation-and-remaining-effort)
to select compatible work. In the full Git checkout, use the project's Python
environment and run from the repository root. Put test reports outside the tree.

```sh
python -B scripts/maintenance/task_checks.py --brief CFG1 CFG2 CFG3
python -B scripts/maintenance/task_checks.py CFG1 CFG2 CFG3
python -B scripts/maintenance/task_checks.py --run CFG1 CFG2 CFG3
python -B scripts/maintenance/validate_source_packs.py
```

The first command prints owners, dependencies, deliverables and acceptance
from the task sheet. Add the actual revision, target, changed inputs and
unresolved findings when handing off. Send only the delta when inherited
context is known to be current. The second command joins the historical
task and requirement tables, preserving indirect and missing evidence.
Only `--run` launches pytest. It exercises the current checkout once per
distinct selector with all its parameters. Remove collection-only and
filtering options from `PYTEST_ADDOPTS`. Check actual case identities,
failures and skips. Cover unmapped cases and changed neighbors separately.
A historical task can still be selected for regression checks.

The last command runs four matching repository checks once and reports
each client's own checks separately. Require all three results. Both
execution commands reject detected changes to tracked or nonignored files
or the environment between entry and exit. This comparison cannot lock the
tree or cover ignored inputs. Use separate runs for different revisions,
targets, credentials, deadlines, environments or isolation requirements.
Keep independent pack, detached, installed, recovery and release checks.
Reuse review evidence only for an unaffected passed lane on a traceable
revision. Inspect an existing [build candidate](../scripts/distribution/README.md#assembly-and-use)
before rebuilding it. A changed input invalidates the affected evidence.

## Do Not

- Do not patch only `~/.codex/`, `~/.claude/`, `.agents/`, or `.claude/` for behavior that belongs to Orchestrarium source.
- Do not treat sibling provider checkouts such as `../codex` or `../claude` as the monorepo unless the user explicitly names them.
- Do not move Claude-specific `Agent`/slash-command behavior into Codex by analogy.
- Do not assume a stale local install proves a source defect; inspect both installed and source files.
- Do not skip `RELEASE_NOTES.md` for tracked changes that affect installed behavior, governance, routing, role contracts, install surface, or operator workflow.
- Do not close a semantic control-plane change without the required independent reviewer gate; if the runtime cannot launch that reviewer, record the gate as open.

## Terms and Abbreviations

- `AGENTS.md`: Codex-readable governance entrypoint assembled from shared and Codex-specific source.
- `agents-mode`: Orchestrarium operator configuration overlay for delegation, provider routing, MCP use, and parallelism.
- `canon`: the tracked source of truth that survives reinstall and publication.
- `Codex`: OpenAI Codex runtime and the production Codex provider line in this repository.
- `Claude Code`: Anthropic Claude Code runtime and the production Claude provider line in this repository.
- `common skill`: workflow-focused skill shipped across provider packs, such as `windows-gui-manual-testing`.
- `control-plane`: governance, routing, role, gate, validator, install, and workflow policy surfaces that control how agents operate.
- `MCP`: Model Context Protocol, a tool/resource integration protocol for agent runtimes.
- `provider pack`: one provider-specific source tree under `src.<provider>/`.
- `runtime output`: installed files generated from this repo, used by an agent runtime but not the canonical source.
- `source owner`: the source file or directory that owns the behavior and should be edited before installed copies.

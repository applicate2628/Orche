# Orchestrarium Monorepo — Codex Development Overlay

Use this repository-only overlay with [shared governance](shared/AGENTS.shared.md).
Read the [session guide](docs/new-session-guide.md) at startup before nontrivial
edits. Fix the source here before syncing installed outputs. Codex lives in
`src.codex/`, Claude Code in `adapters/claude/`. This overlay stays out of user projects.

Missing local `.agents/` is normal. For ordinary reads fall back from
`.agents/.agents-mode.yaml` to `~/.codex/.agents-mode.yaml`. Only create a
project install on explicit request, using [the installer](INSTALL.md).
Explain this choice. Never hand-build or commit installed state.

## Codex-side maintenance

- Validate each destination independently before copying, moving, renaming,
  merging or propagating changes. Check platform execution, parallelism,
  invocation, paths, capabilities, ownership and behavior.
- Keep `shared/AGENTS.shared.md` authoritative across packs and aligned with
  installed global policy. Update role `SKILL.md` for contracts, artifacts
  or gates and `agents/openai.yaml` for trigger or prompt changes.
- Governance, protocol, gate and routing changes require matching
  `shared/references/` methodology and affected `references-codex/` guidance.
  Keep [one shared model](shared/references/subagent-operating-model.md)
  with a [Codex addendum](references-codex/subagent-operating-model.md).
  For shared operating-model or subagent-contracts edits, use the
  [reconciliation map](shared/references/cross-pack-reconciliation.md)
  and update both packs.
- Update Lead's `operating-model.md` for orchestration or gates, and
  `external-dispatch.md` for agents-mode schema, provider paths, provenance
  or external roles. Update [mode help](docs/agents-mode-reference.md) and
  affected provider help for eligibility, unsupported routes and refusals.
  Keep consultant policy in its skill aligned with shared dispatch.
- Pack structure, skill count, install targets or entry points require
  matching `README.md` and `INSTALL.md` changes in the same batch.
- In chat and docs explain unfamiliar terms, abbreviations, roles, models
  and workflow labels on first use. End terminology-heavy docs with
  definitions. Distinguish official provider behavior, Orche convention
  and observed runtime. Use official docs when available. Verify both
  authoritative documentation and installed results for install changes.
- Apply [source hygiene](shared/references/repository-source-hygiene.md).
  New entity types need typed directories or canonical homes. Do not extend
  legacy co-location in `scripts/`, `src.codex/skills/lead/scripts/` or
  `adapters/claude/agents/scripts/`.
- **Python owns executable-script logic** for Orche production scripts here.
  This is not shared installed governance for arbitrary target projects.
  Keep one canonical `.py`. A `.sh` may only be a thin unconditional launcher
  locating Python and executing its named sibling with `exec`, forwarding
  stdin, arguments and exit status. No parsing, config, decisions or
  rollback copy in shell. No production PowerShell implementations or rollback copies.
  Migrate or delete an independent shell implementation encountered in scope
  in the same change.

## Roles and providers

`$lead` coordinates delivery, routing, artifact acceptance and gates.
`$product-manager` owns priorities and roadmap admission. Prefer
`$toolchain-engineer` for build/install and `$qa-engineer` for acceptance.
Use `$knowledge-archivist` for docs, references, canon, reports and hygiene.
`$architecture-reviewer` checks structural or semantic control changes.
Require independent architecture review before completing or publishing
semantic control changes prepared by the archivist. Pure hygiene is exempt.
`$consultant` is optional independent advice. Local consultant checks stay
advisory. Disabled mode waives consultant closeout.

Before selecting or changing connections, read [provider access](docs/provider-access-policy.md).
Account, spending and safety limits still apply. Follow explicit routing or
`.agents/.agents-mode.yaml`. Use `$external-worker` for eligible non-owner,
non-review work and `$external-reviewer` for review and quality assurance.

- Auto uses the active priority profile (default `balanced`) with Codex or
  Claude only. Kimi requires explicit selection and its canonical wrapper
  for admitted read-only research/review or scoped engineering mapped to
  external-worker. It cannot authorize. Grok is unavailable in 1.x.
  Gemini and Qwen fail with `E_EXTERNAL_PROVIDER_REMOVED`.
- `reserve` supplements Claude and Codex independently, last and read-only,
  for advice or review. Bind `reserveResolver` to `claude-sonnet`,
  `claude-wrapper`, `wrapper:<command>` or `disabled`. Use PATH or a
  repo-relative wrapper in tracked config and record the resolved path.
  Code generation, edits, mutations and publication require an allowed
  primary path or an unavailable result.
- Deliver substantive external consultant, worker and reviewer prompts via
  temporary file and standard input or supported file input. Keep arguments
  to flags, options and paths. Record any inline exception, limited to tiny
  smoke checks or a documented provider limitation.

## Repository task memory

Keep admitted work and archive history local in ignored `work-items/`.
A clone omits it. Transfer needed records via the verified selective
`$manual-repo-transfer` overlay. Keep accepted artifacts near their code.
Promote durable results to owning tracked docs, references or code. Never
land known stale or false claims without recording the residual there.
`.plans/` is legacy only.

- With local memory enabled, recovery-tracked or multi-stage routes require
  `roadmap.md` (product manager for explicit intake, Lead records direct
  requests), `brief.md` and live `status.md` (Lead). Only admitted Plan
  stages require the planner's `plan.md` before implementation or review.
  Specialists own their artifacts. The archivist maintains recovery entry,
  templates and archive hygiene.
- After interruption recover from the entry point, then status, then brief.
  Stop dependent delivery for missing or stale prerequisites. Restore or
  return to the owning stage. Use `notes.md` or `notes/` for follow-ups,
  `design.md` or `adr.md` for durable decisions. Require `closure.md` before
  archiving. Keep completed, cancelled and superseded work in the local
  archive. Publish a distilled artifact only on explicit human request.
- Every admitted `quick-fix` creates only `work-items/active/<slug>/status.md`
  before first mutation with lifecycle fields, task, step, result and next
  action. No roadmap, brief, research, design, plan, consultant, preliminary
  review or report is required first. Enrich the same item on reclassification.
  Close and archive immediately on delivery.

## Repository publication safety

Apply [publication policy](shared/references/repository-publication-safety.md)
and [shared publication safety](shared/AGENTS.shared.md#publication-safety).
Keep logs, transcripts, private paths, identities, credentials and local
artifacts outside tracked content. Respect `/.scratch/`, `/.plans/`,
`/.reports/` and `/work-items/`. Machine-specific examples must be intentional,
public and synthetic. For forks distinguish [visibility and reachability](docs/target-local-publication.md#local-history-diagnostics)
from authorship.

1. Update `RELEASE_NOTES.md` in the same change for behavior, governance,
   routing, role, install, developer or operator workflow changes. Append
   under today's `## YYYY-MM-DD` in reverse date order. Explain what changed,
   why and who benefits. No Unreleased bucket. Only explicit reviewer
   determination exempts purely non-semantic work.
2. Before publication review, Lead runs `python scripts/check-publication-gate.py`
   on the staged change. Require a clean leak check and explanatory notes
   or explicit exemption. Follow the [technical review contract](shared/references/repository-publication-safety.md#review-and-publication).
   Commission a qualified nonauthor through an admitted read-only review
   route separate from acceptance. Archivist stewardship cannot satisfy it.
3. Human review before `git push`, release, or equivalent publication must include a leak-check of staged changes.
   Require explicit user publication consent separately. Self-review cannot
   substitute. Only `$security-reviewer` may approve a safety exception.
4. Follow the [target-local procedure](docs/target-local-publication.md).
   Manual scans never authorize a push. Require current target, receiver,
   ten code roles and fresh bounded native Version 3 history and Version 4
   disclosure proofs. Only the exact single new annotated tag case defined
   in shared policy uses Version 4 alone. Qualified findings require Root
   to receive the actual security decision, independently trusted policy,
   exact scope and fresh authority checks. Never reuse a receipt. Incomplete
   coverage, drift, failed checks or unresolved findings mean `BLOCKED`.

## Repository periodic controls

Use the [Codex matrix](references-codex/periodic-control-matrix.md) for stale
items, drift, archive hygiene, consistency and publication regressions.
Keep it pack-local. It cannot replace mandatory gates or human review.

<!-- graft:start -->
## Graft — repo context graph

For source context start with the applicable graph. New here, run `graft map`.
Use `graft ask "<question>" --source` with literal identifiers, `--in <scope>/`
to narrow, `--full` for definitions. Cite `covers:` spans. Read exact missing
or truncated ranges before concluding. For exhaustive indexed search use
`graft grep "<literal>"`, for unindexed gaps raw search. Use `graft skeleton <file>`
for signatures, `graft callers <symbol>` for edges (`--direction out`, `--depth N`)
or browse `graft/INDEX.md`. Refresh material changes with `graft build` under
the precedence below.
<!-- graft:end -->

## Local source-navigation precedence

Follow explicit user instructions first, including conditional CodeGraph
when indexed on the selected target. Otherwise use Graft for source and
Graphify for explicit requests or broader corpus analysis. Apply
[MCP continuity](shared/references/mcp-continuity.md). Use actual local
help/version. Verify root and coverage. Read source directly for gaps.
No duplicate queries, setup, upgrades, skill sync or model downloads from
inherited triggers.

Immediately before each Graphify command signal activity from the verified
repository root. In PowerShell use

```powershell
New-Item -ItemType Directory -Force -Path 'graphify-out' | Out-Null
New-Item -ItemType File -Force -Path 'graphify-out/.graphify-activity' | Out-Null
```

Correct a wrong root first. Refresh only on request, required missing,
corrupt or empty index, or proven relevant drift, in that order. Reuse
otherwise. Age, minor edits, pending enrichment or zero hits alone do not
suffice. Try known identifiers or a fitting tool. For existing Graphify
indexes use verified in-scope `graphify update .`. No automatic deep or model
build. If authorized structural recovery is unavailable use verified
alternatives and report coverage gaps.

## Terms and Abbreviations

- MCP means Model Context Protocol, the tool connection interface.
- PATH lists command search directories. Standard input (stdin) carries
  input to a process. YAML is the format of the mode settings file.
- An ADR records an architecture decision. A pack supplies one client's
  skills, rules and supporting tools.

# External Worker & External Reviewer — Design Spec

**Date:** 2026-04-09
**Status:** Approved
**Scope:** Orchestrarium skill-pack routing canon across the production Codex/Claude core plus explicit example integrations

**Current production note:** Shipped production `externalProvider: auto` routing remains limited to the Codex/Claude pair. Kimi Code is an explicit-only Windows route through the canonical fixed `kimi-code/k3` file-prompt wrapper for policy-admitted read-only work or engineering whose task eligibility and assigned profession map to `external-worker`. Omitting the capability file keeps tools, Model Context Protocol servers and subagents empty with permission `reject`; a validated selected file can supply admitted read tools/servers or caller-scoped worker tools under the existing mutation class and role mapping, not authority or a sandbox. Normal launch does not require executable enrollment, remains independently verified and nonauthorizing, and does not attest the actual server-side model. Grok remains unavailable in 1.x. Neither participates in shipped production profiles.

## Original problem

Before this design, the role architecture had no universal implementer or reviewer that works through an external CLI provider. Every implementation task requires selecting a domain-specific specialist (backend-engineer, frontend-engineer, etc.), even when the task is simple/mechanical or the external CLI is better suited. There is no "economy mode" toggle to prefer external dispatch for cost or workflow reasons.

## Decision

Introduce two new roles and a shared dispatch module:

- `$external-worker` — universal worker-side adapter via external CLI
- `$external-reviewer` — universal reviewer/QA via external CLI
- `external-dispatch.md` — shared CLI dispatch protocol (DRY, used by consultant + both new roles)

## Adapter roles

### `$external-worker`

| Property | Value |
|----------|-------|
| File | `src.claude/agents/external-worker.md` |
| Stages | full worker-side lane |
| Replaces | Any eligible non-owner, non-review role, including research, design, planning, specialist-constraint, implementation, and repository-hygiene lanes |
| Interaction type | `DIRECT` (standard worker-side role) |
| Input contract | Accepted upstream artifacts and the assigned internal worker-role label — same as the replaced role |
| Output contract | Role-appropriate worker artifact + standard gate (`PASS \| REVISE \| BLOCKED`) |
| Execution | External CLI dispatch only. No internal fallback. If CLI unavailable — role is disabled. |
| Domain scope | Unrestricted. Works in any domain — determined by the task. |

### `$external-reviewer`

| Property | Value |
|----------|-------|
| File | `src.claude/agents/external-reviewer.md` |
| Stages | `review` + `QA` |
| Replaces | Domain-specific reviewers (architecture-reviewer, performance-reviewer, security-reviewer, ux-reviewer, accessibility-reviewer, ui-test-engineer) + qa-engineer |
| Interaction type | `DIRECT` (standard reviewer) |
| Input contract | Implementation artifact from the implement stage |
| Output contract | Review findings / QA verdict + standard gate (`PASS \| REVISE \| BLOCKED`) |
| Execution | External CLI dispatch only. No internal fallback. If CLI unavailable — role is disabled. |
| Separation of concerns | Worker implements, reviewer verifies. No conflict of interest. |

## Shared dispatch module

### File

| Pack | Path |
|------|------|
| Claude Code | `src.claude/agents/contracts/external-dispatch.md` |
| Codex | Corresponding location in `src.codex/` (e.g., `skills/lead/external-dispatch.md`) |

### Consumers

- `consultant.md` — refactored to reference this module instead of inline dispatch
- `external-worker.md` — references this module
- `external-reviewer.md` — references this module

### Contents

Full value-by-value operator semantics now live in [`agents-mode-reference.md`](agents-mode-reference.md). Keep this design spec at the decision level and let the dedicated reference own the complete `value | meaning` tables.

1. **Project configuration location**

   | Platform | Path |
   |----------|------|
   | Claude Code | `.claude/.agents-mode.yaml` |
   | Codex | `.agents/.agents-mode.yaml` |

2. **Illustrative configuration (not installer defaults)**

   ```
   consultantMode: external
   delegationMode: manual
   parallelMode: auto
   mcpMode: auto
   preferExternalWorker: true
   preferExternalReviewer: true
   externalProvider: auto
   externalPriorityProfile: balanced
   reserveResolver: claude-sonnet
   externalPriorityProfiles:
     balanced:
       advisory.repo-understanding: [claude, codex, reserve]
       advisory.design-adr: [claude, codex, reserve]
       design.ui-ux-structure: [codex, claude]
       worker.reasoning-constraints: [claude, codex]
       worker.default-implementation: [codex, claude]
       worker.systems-performance-implementation: [claude, codex]
       worker.ui-implementation: [claude, codex]
       worker.visual-graphics-visualization: [claude, codex]
       review.pre-pr: [claude, codex, reserve]
       review.security: [claude, codex, reserve]
       review.performance-architecture: [codex, claude, reserve]
       review.ui-visual-correctness: [codex, claude, reserve]
   externalOpinionCounts:
     advisory.repo-understanding: 1
     advisory.design-adr: 1
     design.ui-ux-structure: 1
     worker.reasoning-constraints: 1
     worker.default-implementation: 1
     worker.systems-performance-implementation: 1
     worker.ui-implementation: 1
     worker.visual-graphics-visualization: 1
     review.pre-pr: 1
     review.security: 1
     review.performance-architecture: 1
     review.ui-visual-correctness: 1
   externalModelMode: runtime-default
   externalCodexProfile: default
   externalClaudeProfile: opus-xhigh
   ```

   - `consultantMode` — consultant-only mode: `external`, `internal`, `disabled`
   - `delegationMode` — `manual`, `auto`, or `force` team delegation
   - `parallelMode` — `manual`, `auto`, or `force` general helper parallelism across internal and external lanes
   - `mcpMode` — `auto` vs `force` MCP routing policy
   - `preferExternalWorker` — external-worker as default on eligible worker-side lanes
   - `preferExternalReviewer` — external-reviewer as default on `review` + `QA` stages
   - `externalProvider` — `auto` resolves only to Codex and Claude. See the operator reference and the production note above for explicit routes and unavailable values.
   - `externalPriorityProfile` — active named provider-order profile used only when `externalProvider: auto`
   - `reserveResolver` — concrete read-only resolver for symbolic `reserve`: `disabled`, `claude-sonnet`, `claude-wrapper`, or `wrapper:<command>`
   - `externalPriorityProfiles` — per-profile lane matrix with ordered provider lists; the shipped production profile set stays on Codex plus Claude provider families, with `reserve` only as the supplemental advisory/review candidate
   - `externalOpinionCounts` — per-lane number of distinct external opinions required under `externalProvider: auto`; not a global cap on helper multiplicity
   - `externalModelMode` — shared production model policy: `runtime-default` leaves the resolved provider on its runtime default model/profile, while `pinned-top-pro` starts on the strongest documented provider-native model/profile and allows one named same-provider fallback on retryable provider exhaustion
   - The shipped `sol-latest-xhigh` and speed preset `sol-latest-high` select the newest admitted Sol that the selected external Codex host reports at that effort. If the host reports a newer same-effort Sol absent from the catalogue, selection is unresolved (`newer-model-not-admitted`), not an automatic predecessor launch. Resolve the profile against that host's complete `model/list` capture and pass the returned concrete flags. `default` inherits `externalModelMode`; a versioned profile keeps its exact model and effort. Max retains its separate approval.
   - `reserve` — symbolic supplemental candidate that may appear only in advisory/review profile orders; it is not a scalar provider key, not a primary `claude` retry, and not available to worker-side implementation/editing lanes
   - `externalClaudeProfile` — Codex-line only optional Claude CLI execution profile: `sonnet-high`, `opus-xhigh` (shipped default), `opus-max` (max-depth escalation), or `fable-xhigh` (current flagship-family best-effort tier; the `fable` flagship alias as of 2026-07)
   - Each toggle is independent
   - First-creation defaults come from the [operator schema and presets](agents-mode-reference.md); the values in this example are illustrative overrides.

3. **Dispatch protocol (platform-dependent)**

| Profile | Lane | `externalProvider: auto` priority |
|---------|---------|---------|
| `balanced` | `advisory.repo-understanding` | `claude > codex > reserve` |
|  | `advisory.design-adr` | `claude > codex > reserve` |
|  | `design.ui-ux-structure` | `codex > claude` |
|  | `worker.reasoning-constraints` | `claude > codex` |
|  | `worker.default-implementation` | `codex > claude` |
|  | `worker.systems-performance-implementation` | `claude > codex` |
|  | `worker.ui-implementation` | `claude > codex` |
|  | `worker.visual-graphics-visualization` | `claude > codex` |
|  | `review.pre-pr` | `claude > codex > reserve` |
|  | `review.security` | `claude > codex > reserve` |
|  | `review.performance-architecture` | `codex > claude > reserve` |
|  | `review.ui-visual-correctness` | `codex > claude > reserve` |

   `externalProvider: auto` is pack-neutral and resolves through the active named profile instead of a line-default provider mapping, but the shipped production profile remains limited to Codex plus Claude provider families, with `reserve` only as the supplemental advisory/review candidate. The profile follows the release-backed `12 + 1` routing read in [`docs/routing/full-v2-hard-r2-routing-evidence-2026-05-01.md`](routing/full-v2-hard-r2-routing-evidence-2026-05-01.md); the `L00 owner/control` line is documented there but is not an external profile lane. Currency: `ASSUMPTION (UNVERIFIED — lane priorities carried over from the gpt-5.5/opus-4.7 release, pending re-benchmark)`; the benchmarked models are retired, and per the standing rule in the external-dispatch contracts a model-family migration invalidates the routing-evidence `PASS` until re-benchmarked or explicitly re-affirmed on the current families. Explicit self-provider selection is allowed only as an override for isolation, transport, profile, or an intentionally independent rerun.

4. **Common rules**
   - CLI availability check before dispatch (`which codex` / `where codex` on Claude Code, `claude` / `claude.exe` on Codex)
   - Under `externalModelMode: runtime-default`, keep the selected provider on its runtime default model/profile.
   - Under `externalModelMode: pinned-top-pro`, hard tasks start on the strongest documented production provider-native path: the selected external Codex host's `sol-latest-xhigh` resolution, or `opus-max` / `--model opus --effort max` on Claude CLI. Example-provider model behavior stays provider-local and is intentionally outside this production design spec.
   - The shipped `sol-latest-xhigh` and speed preset `sol-latest-high` select the newest admitted Sol that the selected external Codex host reports at that effort. If the host reports a newer same-effort Sol absent from the catalogue, selection is unresolved (`newer-model-not-admitted`), not an automatic predecessor launch. Resolve the profile against that host's complete `model/list` capture and pass the returned concrete flags. `default` inherits `externalModelMode`; a versioned profile keeps its exact model and effort. Max retains its separate approval.
   - On advisory and review lanes, `reserve` is the supplemental symbolic profile candidate after primary candidates such as `claude` and `codex`. `reserveResolver` binds it to an approved read-only transport such as the installed secret-backed Claude wrapper, a smaller production model, or another local read-only source, but the execution record must name the actual resolved path. `reserve` is independent of primary `claude`; it is not a retry path for primary Claude and is unavailable for worker-side implementation, code-generation, file-editing, installer, publication, or write-producing repository-hygiene routes.
   - `externalPriorityProfile` selects the named provider-order map only when `externalProvider: auto`; unknown profile names fail closed instead of silently falling back.
   - `externalOpinionCounts` controls how many distinct external opinions a lane must collect under `auto`. Missing counts mean `1`; shortfalls keep the lane `BLOCKED`.
   - Reusing the same provider across multiple different brigade items is allowed when the scopes are independent; that is separate from satisfying one lane's distinct-opinion requirement.
   - Multi-opinion advisory or review lanes aggregate fail-closed: any returned `REVISE` or `BLOCKED` verdict blocks progression unless a stricter repo-local rule overrides it explicitly.
   - Timeout: 5-15 minutes before treating a run as stalled
   - Independent eligible external lanes may run in parallel when their scopes do not overlap and the selected provider runtimes support concurrent non-interactive execution.
   - If native internal slot limits would otherwise block additional independent eligible lanes, prefer the available external adapters instead of silently serializing or dropping them.
   - Execution record mandatory for all three roles:
     - **Execution role:** `<consultant | external-worker | external-reviewer>`
     - **Assigned / replaced internal role:** `<eligible internal role label | none>`
     - **Requested provider:** `<internal | codex | claude | kimi | grok>`
     - **Resolved provider:** `<provider selected after routing/default resolution | none>`
     - **Actual execution path:** `<internal consultant | external CLI (provider name) | role disabled | role-play (violation)>`
     - **Model / profile used:** `<actual profile or model when known | runtime default | unspecified by runtime>`
     - **Deviation reason:** `<none | external unavailable: [reason]>`
   - Provider-backed consultant execution in `external` mode and both external adapter roles must use direct external launch from the orchestrating runtime or an approved transport wrapper script. If the host runtime cannot launch the selected provider directly, the route is `role disabled`.
   - Reporting rule: if the operator or caller left provider selection at runtime default behavior, artifacts must record `Requested provider: internal` and put the real provider choice in `Resolved provider`; do not emit `auto` in the execution record.
   - Work-item ledger rule: when task memory is enabled, the execution record maps directly to `agent-runs.jsonl`: `Execution role` becomes `executionRole`; `Assigned / replaced internal role` becomes `assignedRole`; `Resolved provider` becomes `provider`; `Model / profile used` becomes `model`; and the publication-safe execution path becomes `actualExecutionPath`. The V2 external-nonauthorizing mapping is owned by the approved wrapper contract, not by this design note. Adapter closeout is incomplete until the ledger has the event, artifact, gate, and evidence.

### Practical launch rules

| Situation | Rule |
|---|---|
| Claude CLI is selected and already authenticated | Use the plain Claude CLI path first. |
| Claude CLI is unauthenticated, or the repository intentionally carries auth in `.claude/SECRET.md` | Do not convert a primary `claude` route into a wrapper-backed run. Advisory/review lanes may still reach the independent `reserve` candidate later in the profile order when enabled. |
| Python Claude API transport | Use `python .claude/agents/scripts/invoke-claude-api.py`. It accepts `--print-secret-path`, forwards remaining Claude flags unchanged, and preserves the provider exit code. |
| Bash / Git Bash Claude API launcher | Use `.claude/agents/scripts/invoke-claude-api.sh`; it delegates to the same Python transport. If the active environment cannot see the provider binary, set `CLAUDE_BIN` explicitly. |
| External provider CLI prompt payload | Use the approved thin wrapper owner in `agents/contracts/external-dispatch.md`; it owns file/stdin prompt delivery, the strict V2 parser, full external-nonauthorizing tuple, and untrusted/potentially-sensitive resultText contract. No raw, transport-neutral, or inline substantive prompt chain is an alternative. |
| Codex commit review transport | Use `codex review --commit <sha>` without a free-form prompt. If custom review instructions are needed, prefer a narrower `codex exec` run on the admitted scope instead of mixing text with `review --commit`. |
| Wide release or parity audits | Split by admitted repo, file set, or lane. Do not default to one mega neutral-dir prompt over the whole pack family. |
| Neutral workdir default | Keep `external<Provider>WorkdirMode: neutral` unless the external run truly needs in-place filesystem execution or repo-local instruction surfaces, and always pass the exact repo, commit, file, or artifact scope explicitly. |

## Routing rules

### When toggles are ON

The orchestrator (the main conversation, as Lead) **prefers** external roles by default:

- `consultantMode: external | internal | disabled` — consultant-only behavior
- `delegationMode: manual | auto | force` — `manual` keeps explicit-request behavior, `auto` leaves ordinary delegation enabled by routing judgment, and `force` makes delegation a standing instruction whenever a matching specialist and viable tool path exist
- `parallelMode: manual | auto | force` — `manual` keeps ordinary parallel fan-out explicit-only, `auto` parallelizes safe independent lanes by routing judgment, and `force` makes safe parallel launch a standing instruction across internal and external helper lanes
- `mcpMode: auto | force` — `auto` uses MCP by judgment; `force` treats relevant MCP use as an explicit standing instruction
- `preferExternalWorker: true` — `$external-worker` on eligible worker-side lanes
- `preferExternalReviewer: true` — `$external-reviewer` on eligible `review` + `QA` stages
- `externalProvider: auto | codex | claude | kimi | grok` — `auto` resolves through the shipped Codex/Claude profile; Kimi is explicit-only Windows no-tools bundle review and Grok is unavailable in 1.x
- `externalPriorityProfile: balanced | quality-first | <custom>` — select which ordered provider map `auto` uses
- `reserveResolver: disabled | claude-sonnet | claude-wrapper | wrapper:<command>` — choose the concrete read-only resolver for symbolic `reserve`; `wrapper:<command>` is a PATH-resolved command or repo-relative wrapper path
- `externalPriorityProfiles` — maintain the per-profile lane matrix; the shipped production profiles stay on the Codex/Claude pair plus advisory/review-only `reserve`
- `externalOpinionCounts` — raise specific lanes above `1` when the orchestrator should collect multiple independent external opinions
- `parallelMode` is the general fan-out rule for any helper lane; `externalOpinionCounts` and brigade semantics remain the external-specific overlay on top
- `externalModelMode: runtime-default | pinned-top-pro` — shared production model policy; `runtime-default` keeps provider runtime selection, while `pinned-top-pro` asks each production provider for its strongest documented native path with one named same-provider fallback on retryable provider exhaustion
- `externalCodexProfile: default | sol-latest-high | sol-latest-xhigh | gpt-6.2-sol-high | gpt-6.2-sol-xhigh | gpt-6.2-sol-max` — shared Codex-specific profile override.
  Codex selection uses GPT-6 Luna, GPT-6.1 Terra, GPT-6.2 Sol and the Astra generation admitted by the role policy for the observed host and effort. Existing user configuration is preserved, but a retired choice is not executable and must be replaced by an explicitly selected current profile; no silent fallback is allowed.
- `reserve` in `externalPriorityProfiles` — advisory/review-only supplemental candidate bound by `reserveResolver`; it is independent of primary `claude`, not a scalar provider key, and not available to worker or mutating routes
- `externalClaudeProfile: sonnet-high | opus-xhigh | opus-max | fable-xhigh` — Codex-line only.
  When Codex dispatches to Claude CLI, prefer the matching model/effort profile instead of the provider default or the broader shared model policy; `fable-xhigh` maps to `--model fable --effort xhigh` (the current flagship-family best-effort tier; the `fable` flagship alias as of 2026-07, recorded from the installed model list rather than a verified capability ranking)

Domain specialist is selected instead only when:

1. Task objectively requires deep domain expertise (algorithms, geometry, security-sensitive)
2. Template **mandates** a specific reviewer (e.g., `security-reviewer` in `security-sensitive` template — safety gate, not replaceable)
3. Orchestrator explicitly justifies the choice

### When toggles are OFF

Standard behavior. External roles available only by explicit user request.

### Selection criteria for orchestrator

| Criterion | Route to |
|-----------|----------|
| Task is simple / mechanical | `$external-worker` / `$external-reviewer` |
| External CLI better suited for the task | `$external-worker` / `$external-reviewer` |
| User explicitly requested | `$external-worker` / `$external-reviewer` |
| Deep domain expertise required | Domain specialist |

### User override

Always available in both directions, regardless of toggle state.

### CLI unavailable

Normal routing fallback to domain specialist. Not an error — standard routing behavior.

## Original implementation scope

| File | Change |
|------|--------|
| `src.claude/agents/external-worker.md` | **New** — worker-side external adapter role |
| `src.claude/agents/external-reviewer.md` | **New** — reviewer/QA role |
| `src.claude/agents/contracts/external-dispatch.md` | **New** — shared CLI dispatch |
| `src.claude/agents/consultant.md` | **Refactor** — inline CLI dispatch replaced with reference to external-dispatch.md |
| `src.claude/CLAUDE.md` | **Update** — role index + routing rules + delegation decision tree |
| `src.claude/agents/contracts/operating-model.md` | **Update** — routing rules for external roles |
| `src.claude/agents/contracts/subagent-contracts.md` | **Update** — mention new roles |
| Team templates (JSON) | **No change** — substitution via routing decision, not template entries |
| `src.codex/` (mirror) | **Analogous changes** — external-worker SKILL.md, external-reviewer SKILL.md, dispatch protocol, consultant refactor, governance updates |

## Constraints

- `$external-worker` and `$external-reviewer` must never be the same agent instance on the same task (separation of concerns)
- Mandatory reviewers in risk-sensitive templates (`security-reviewer` in `security-sensitive`, `performance-reviewer` in `performance-sensitive`) are NOT replaceable by `$external-reviewer`
- No internal agent/helper/subagent host for provider-backed external roles — either direct external transport works or the role is disabled
- Explicit self-provider selection is override-only; ordinary `auto` must not silently self-bounce into the same host provider line
- The retired consultant-only overlay fallback is removed. Operator state must live only in the canonical `agents-mode` file for the current provider line, and validation should fail residual retired-overlay references instead of silently migrating them.

## Non-goals

- Changing team template JSON structure
- Replacing the consultant's advisory-only contract
- Adding new interaction types to the operating model
- Auto-detection of when external worker is "better" — orchestrator uses explicit criteria

## Terms and Abbreviations

- `agents-mode`: Orchestrarium operator configuration overlay for delegation, external provider routing, MCP use, and parallelism.
- `agent-runs.jsonl`: JSONL execution ledger stored beside `status.md` for machine-readable work-item state.
- `argv`: command-line argument vector passed to a process.
- `reserve`: symbolic supplemental read-only candidate for advisory/review lanes only; it is separate from primary providers and not valid for worker or mutating routes.
- `reserveResolver`: scalar `agents-mode` key that binds symbolic `reserve` to a concrete read-only resolver such as `claude-sonnet`, `claude-wrapper`, or `wrapper:<command>`.
- `CLI`: Command-Line Interface; a provider or tool invoked from a shell.
- `evidence`: concrete verification data such as a command result, artifact path, review result, log summary, or observed output supporting a gate.
- `JSON`: JavaScript Object Notation; structured data format used by Claude team templates.
- `JSONL`: JSON Lines; one JSON object per line, used here for append-only execution events.
- `L00`: owner/control routing line in the release-backed `12 + 1` read; it is documented evidence but not an external provider profile lane.
- `ledger`: append-only record of agent runs, gates, artifacts, and evidence for a work item.
- `MCP`: Model Context Protocol; protocol for exposing tools and resources to agent runtimes.
- `QA`: Quality Assurance; verification work for tests, regressions, and acceptance criteria.
- `12 + 1`: twelve external routing lines plus one owner/control line from the release-backed RF12 interpretation.
- `stdin`: standard input stream for a process.
- `status.md`: human-readable recovery summary for the active work item.

# Agents-Mode Reference

> **Deprecated for new development in the proposed architecture.** Existing
> installations still use this format. Leave files in place. See the
> [migration and compatibility plan](orchestrarium-2.0-plan.md#retiring-agents-mode).

Canonical value-by-value operator reference for pack-local `agents-mode` files. Keep full `value | meaning` semantics here and let root manuals or provider contracts link here instead of duplicating the same tables in multiple places.

## Native Luna mechanical policy

Luna is not an agents-mode key, external-provider enum, preset or automatic provider choice. Native `mechanical-scout` and `mechanical-worker` consume the shared role policy for `micro`, `mechanical-read` and `mechanical` tasks, with `gpt-6-luna` Extra high and zero decision authority. Enabled feature plus a valid exact caller contract returns `native-required`; disabled state returns `E_NATIVE_V2_DISABLED`. The caller owns exact tools, root/no-follow preflight, plan/facts oracle and worker exact patch with pre/post hashes; host rejection is nonauthorizing and has no fallback. Ordinary producer Luna profiles remain separate at their exact exploration/engineering task-role intersection through ordinary discovery and selection. Follow the shared Task-first dispatch economics owner: Luna 6 Extra high for bounded mechanics, Terra 6.1 High as a task-fit candidate, Sol 6.2 High for ordinary coding, and Astra High/Extra high directly for admitted scientific formulation, complex audit, architecture or security. Supported Astra Medium, High and Extra high need no separate model-choice or cost confirmation within an already authorized task and spending scope; Max retains exact-attempt approval. Separate launch/spending permissions and current user/host controls remain binding. Sol Max is neither a prerequisite nor an automatic substitute for Astra.

OpenAI's [GPT-6 Sol and Luna launch announcement](https://openai.com/index/introducing-gpt-6-sol-and-luna/) lists both models as available in Codex and launch-time API prices of $2/$10 per million input/output tokens for Sol and $0.10/$0.50 for Luna. Those API list prices are launch context only: they do not guarantee Codex plan quotas, capacity, billing treatment, or future pricing, and they do not alter this repository's routing authority or effort floors.

## Provider surfaces

| Provider | Canonical file | Provider-specific note |
|---|---|---|
| Codex | `.agents/.agents-mode.yaml` | Shares the provider universe `auto | codex | claude | kimi | grok`, plus the advisory/review-only supplemental `reserve` profile candidate. `auto` resolves by lane type through the active named production profile below; explicit `codex` is a self-provider override only, never the ordinary `auto` result. Kimi is explicit-only through the canonical fixed `kimi-code/k3` wrapper for policy-admitted read-only exploration/research/planning/review or mapped `external-worker` engineering. Its optional validated capability file may select admitted read tools/Model Context Protocol servers or scoped worker tools; omission preserves empty tools/servers/subagents and permission `reject`. Every result is independently verified, nonauthorizing, and outside `auto`. Grok remains unavailable in 1.x. Decision-driving reads resolve Codex overlay state in this order: local `.agents/.agents-mode.yaml`, local legacy `.agents/.agents-mode`, global `~/.codex/.agents-mode.yaml`, global legacy `~/.codex/.agents-mode`, then the shared cross-pack global `~/.agents-mode.yaml` (legacy `~/.agents-mode` only when the canonical pathname is absent). Follow [Canonical maintenance](#canonical-maintenance) for read-only resolution and authorized writes. `reserveResolver` binds the symbolic reserve candidate to a concrete read-only resolver. Codex-line config may store the shared `externalModelMode` and `externalCodexProfile`, plus optional `externalClaudeProfile` when Codex dispatches to primary Claude. |
| Claude Code | `.claude/.agents-mode.yaml` | Shares the provider universe `auto | codex | claude | kimi | grok`, plus the advisory/review-only supplemental `reserve` profile candidate. `auto` resolves by lane type through the active named production profile below; explicit `claude` is a self-provider override only, never the ordinary `auto` result. Kimi is explicit-only through the canonical fixed `kimi-code/k3` wrapper for policy-admitted read-only exploration/research/planning/review or mapped `external-worker` engineering. Its optional validated capability file may select admitted read tools/Model Context Protocol servers or scoped worker tools; omission preserves empty tools/servers/subagents and permission `reject`. Every result is independently verified, nonauthorizing, and outside `auto`. Grok remains unavailable in 1.x. Decision-driving reads resolve Claude overlay state in this order: local `.claude/.agents-mode.yaml`, local legacy `.claude/.agents-mode`, global `~/.claude/.agents-mode.yaml`, global legacy `~/.claude/.agents-mode`, then the shared cross-pack global `~/.agents-mode.yaml` (legacy `~/.agents-mode` only when the canonical pathname is absent). Follow [Canonical maintenance](#canonical-maintenance) for read-only resolution and authorized writes. `reserveResolver` binds the symbolic reserve candidate to a concrete read-only resolver and is not a separate scalar provider. Claude-line config may store the shared `externalModelMode` and `externalCodexProfile`. |

Canonical operator-overlay output is now `.agents-mode.yaml` on every provider line. Legacy extensionless `.agents-mode` files remain compatibility input only and must not be recreated as the preferred output.

## Kimi per-run thinking

The explicit Kimi wrapper accepts `--kimi-effort high|max`, with `high` as the omission default. This is a per-run wrapper control, not a new `agents-mode` key. Agent Client Protocol (ACP) model and thinking options are set and read back before the prompt; user-global configuration is not rewritten. Receipts retain empty provider CLI launch flags and record the selected session effort; historical `unsupported` receipts remain readable. This is session-configuration evidence, not hidden model-use attestation, and it does not change role authority, tools or publication gates.

## Codex review-loop route

The installed Codex `review-loop` skill has a narrow local route that does not alter these global defaults. Before dispatch, select and freeze one supported initial route per fresh lane under actual user constraints, effective policy and observed host/tools; ordinary native/host dispatch is eligible when external execution is not required, while explicit external-only selection remains external-only. Prefer the working state helper; a defective helper alone does not exclude valid declared owner-equivalent execution under the shared assistance contract, with identical guarantees and truthful manual provenance, never a fabricated helper receipt. Unsupported external realization is not made valid by manual equivalence; host-policy denial stops its affected action, and a failed launch does not permit a route switch. Require actual terminal results, independent receiving checks and route-appropriate canonical settlement/readback; state acceptance does not attest execution or requested/resolved controls. For the selected external Codex route, surgical and deep verdicts are separate fresh external Codex processes with explicit `externalProvider: codex`, separate prompt files, attempt IDs, and receipts. Those external lanes never use `auto`, Claude, `fast`, `priority`, or `ultrafast`; standard speed applies. Claude is available there only when the user explicitly selects an approved API-key route, never as fallback. Explicit Kimi may supply the deep/wide read-only nonauthorizing angle; a failed Kimi lane remains UNVERIFIED. Route selection changes neither the Claude-line review-loop binding nor ordinary `agents-mode` provider profile contracts, global defaults or actual-runtime reporting.

The exemplar shared default lives in `shared/agents-mode.defaults.yaml`. The machine-readable contract for allowed scalar keys, production provider sets, shared priority lanes, opinion counts, and init-time preset expansions lives in `shared/agents-mode.schema.json` plus `shared/agents-mode.presets.json`; `scripts/validate-agents-mode-contract.py` checks those sources against this reference, current init selection snippets, raised-count lists, and canonical-shape snippets. In the monorepo, the resolver supplies built-in defaults from this exemplar and schema; install does not create or expand overrides. Standalone pack roots still ship one canonical pack-root seed file so those repositories remain self-contained outside the monorepo.

The shipped shared exemplar is intentionally a quiet baseline for first install:
- consultant disabled by default
- delegation by routing judgment by default
- parallel routing by judgment by default
- MCP automatic by default
- no standing preference for external worker or reviewer lanes
- `balanced` as the default named external priority profile
- provider runtime defaults by default, with an opt-in shared `pinned-top-pro` model policy for stronger production-provider runs
- neutral workdirs and an advisory/review-only `reserve` supplemental candidate available after primary Claude/Codex through `reserveResolver: claude-sonnet`

## Canonical maintenance

- For routing or operator-mode decisions, normalize the effective values in memory before using them. A read, including a status check, must not create or modify an overlay.
- Resolve each config key through the read order (highest to lowest precedence, per-key resolution): provider-local `.agents-mode.yaml` first, then legacy extensionless `.agents-mode` in the same provider directory as compatibility input, then the matching pack-local global provider overlay (`~/.codex/.agents-mode.yaml` or `~/.claude/.agents-mode.yaml`) and its legacy extensionless sibling, then the shared cross-pack global `~/.agents-mode.yaml` (legacy `~/.agents-mode` only when the canonical pathname is absent), then built-in defaults. Each key resolves to the highest layer that defines it; layers compose, they do not replace each other wholesale. Use `scripts/resolve-agents-mode.py --provider <provider> --json` as the executable reference for this read-order contract.
- The shared-global layer selects `~/.agents-mode.yaml` when that pathname exists; only an absent canonical pathname selects the legacy `~/.agents-mode`. This is one whole-file selection, so an empty or partial canonical file excludes every legacy key and any legacy wrapper confirmation. Both choices keep `shared-global` provenance, and reads never rename or rewrite either file.
- For legacy read comparison from a source checkout, use `python -B scripts/resolve-agents-mode.py --compare-agents-mode --json --project-root <project> --home <home>`. This read-only mode uses the same resolver for Codex and Claude Code: the report identifies each selected input path and its read/absent/not-file status, effective and shadowed known keys, effective values and source rank/path, and the existing reserve resolver trust result. Explicit disabled/manual preferences and named model pins are identified as stored intent, not new authorization. Unknown inputs are counted without exposing their names or values; custom, unrecognized or executable-bearing values are redacted. The six historical presets are reference expansions from the shared catalog only: none is applied. No preferences or missing paths are created, and provider or dispatch inputs cannot be combined with this comparison. A separate migration proposal and approved writer own any future disposition or change.
- Installation does not create preference files or copy defaults into them. Project and shared-global preferences keep their exact bytes and filenames. Global installation checks and, where admitted, migrates only the selected provider's existing preferences. Read-only resolution interprets `externalClaudeApiMode: disabled` as `reserveResolver: disabled` at its original layer unless that layer explicitly defines `reserveResolver`; higher layers retain precedence. Unset values continue to inherit.
- In the monorepo, edit the shared YAML exemplar plus the matching machine-readable contract files together: `shared/agents-mode.defaults.yaml`, `shared/agents-mode.schema.json`, and `shared/agents-mode.presets.json`. Do not reintroduce provider-local `src.<provider>/agents-mode.defaults.yaml` duplicates.
- Run `python scripts/validate-agents-mode-contract.py --root .` after changing scalar keys, provider sets, priority profiles, opinion counts, or historical preset data; the pack validators call the same contract check in source-mode validation.
- Run `python scripts/sync-agents-mode-docs.py --root . --write` after changing preset or schema JSON when generated historical reference tables or current init selection snippets should be refreshed. Use `--check` in review or CI-style validation to fail on drift without rewriting files.
- Runtime normalization also reads `shared/agents-mode.schema.json` next to the shared YAML template for production providers, supplemental advisory/review candidates, and provider-scoped scalar defaults. Keep the JSON schema updated with the YAML exemplar rather than adding provider/lane policy constants directly to `scripts/normalize-agents-mode.py`.
- Treat comment-free files, partially populated files, older layouts, and stale shipped profile blocks as valid compatibility input for reads; leave their bytes in place.
- For an authorized canonical write, normalization preserves the effective values of known keys, preserves unknown keys, fills missing canonical keys with current defaults, removes retired canonical keys and retired profile lanes, strips `reserve` from non-advisory/non-review lanes or whenever `reserveResolver: disabled`, refreshes inline comments on every canonical scalar key plus every shipped profile/count entry, rewrites the shipped `externalPriorityProfiles` and `externalOpinionCounts` blocks to the current pack version, and restores canonical key order.
- Full normalization is a separate, explicit maintenance action. Ordinary reads never create or modify overlays.
- If neither local nor global overlay exists for the active provider line, the effective state is `no file`; skills may then apply their documented no-file semantics or first-write defaults honestly.

## Init preferences and historical presets

Project init writes only explicitly selected local `consultantMode` (`external` preferred or `disabled`) and/or `mcpMode` (`auto` or `force`). Force requires actual use of selected relevant, available skills, plugins and MCP, but creates no tool count or installation, network, spending or launch permission. An omitted choice remains inherited or unchanged; init never expands a preset or rewrites unrelated bytes.

The historical tables below describe inputs for interpreting existing files, not choices or execution instructions for current init.

### Available presets

| Preset | Role | When to use |
|---|---|---|
| `default` | safe-init only | First-time bootstrap; quiet shared baseline with no standing external preference |
| `absolute-balance` | true everyday center | Daily operation with moderate delegation, internal consultant availability, and external review preference |
| `external-aggressive` | aggressive external use | Maximize external execution on preferred lanes while keeping the stored file canonical |
| `correctness-first` | no-time-limit correctness | Favor deeper validation, forced delegation, forced MCP use, and multi-opinion advisory or review lanes |
| `power-mode` | hardest-task maximum result | Start from quality-first provider priority, then add top model policy, forced delegation, forced MCP, parallel fan-out, external adapters, and multi-opinion review for maximum useful output on complex work |
| `max-speed` | lowest-friction throughput | Minimize latency and ceremony; prefer project workdirs and no extra opinion overhead |

`absolute-balance` is intentionally named differently from `externalPriorityProfile: balanced` so the init-time preset and the persisted provider-order profile do not get conflated.

### Preset expansion table

| Key | `default` | `absolute-balance` | `external-aggressive` | `correctness-first` | `power-mode` | `max-speed` |
|---|---|---|---|---|---|---|
| `consultantMode` | `disabled` | `internal` | `external` | `external` | `external` | `disabled` |
| `delegationMode` | `auto` | `auto` | `force` | `force` | `force` | `auto` |
| `parallelMode` | `auto` | `auto` | `force` | `auto` | `force` | `force` |
| `mcpMode` | `auto` | `auto` | `auto` | `force` | `force` | `auto` |
| `preferExternalWorker` | `false` | `false` | `true` | `true` | `true` | `false` |
| `preferExternalReviewer` | `false` | `true` | `true` | `true` | `true` | `false` |
| `externalProvider` | `auto` | `auto` | `auto` | `auto` | `auto` | `auto` |
| `externalPriorityProfile` | `balanced` | `balanced` | `balanced` | `balanced` | `quality-first` | `balanced` |
| `reserveResolver` | `claude-sonnet` | `claude-sonnet` | `claude-sonnet` | `claude-sonnet` | `claude-sonnet` | `claude-sonnet` |
| `externalOpinionCounts` | all `1` | all `1` | all `1` | advisory+review `2`, others `1` | advisory+review `2`, others `1` | all `1` |
| workdir modes | all `neutral` | all `neutral` | all `neutral` | all `neutral` | all `neutral` | all `project` |
| `externalModelMode` | `runtime-default` | `runtime-default` | `runtime-default` | `pinned-top-pro` | `pinned-top-pro` | `runtime-default` |
| `externalCodexProfile` | `sol-latest-xhigh` | `default` | `default` | `sol-latest-xhigh` | `sol-latest-xhigh` | `sol-latest-high` |
| `externalClaudeProfile` (Codex-line only) | `opus-xhigh` | `sonnet-high` | `sonnet-high` | `opus-max` | `opus-max` | `sonnet-high` |

`correctness-first` and `power-mode` lane-specific opinion counts:
- `advisory.repo-understanding: 2`
- `advisory.design-adr: 2`
- `review.pre-pr: 2`
- `review.security: 2`
- `review.performance-architecture: 2`
- `review.ui-visual-correctness: 2`
- all other lanes: `1`

### Routing conventions (not persisted)

- **same-host fast-path**: under `external-aggressive` and `max-speed`, when neutral isolation is not required, allow per-invocation explicit self-provider override. The stored file stays canonical; this is a routing rule, not a persisted key.
- **overflow means spill, not serialize**: under `external-aggressive`, internal slot saturation pushes independent eligible lanes into `$external-worker`, `$external-reviewer`, or `$external-brigade` by default. Current rules already allow this; the preset makes it the expected interpretation.
- **power-mode means hardest-task maximum useful result**: start from the `quality-first` provider-priority profile, then combine `correctness-first` validation density with `external-aggressive` fan-out, while keeping neutral workdirs and production-only `auto` routing so the extra power does not become a hidden project-state or example-provider shortcut.

## Shared keys

### `consultantMode`

| Value | Meaning | Ordinary optional consultant use | Batch-close consultant behavior |
|---|---|---|---|
| `external` | External-only consultant | Use the selected external CLI only. If it is unavailable or fails, return an unavailable advisory memo and keep routing honest. | If the lead or repo-local lane policy explicitly asks for a closeout consultant sweep, run it externally. Do not downgrade to internal fallback. |
| `internal` | Internal-only consultant | Use the internal consultant path for ordinary optional second-opinion work. | If the lead or repo-local lane policy explicitly asks for a closeout consultant sweep, run it internally. Do not invent an external-only requirement from `consultantMode` itself. |
| `disabled` | Consultant disabled | Skip ordinary optional second-opinion use. | Skip consultant closeout and do not block batch closure on consultant alone. |

Notes:
- No config file behaves like consultant-disabled for ordinary optional consultant use.
- `consultantMode` governs consultant behavior only. It does not replace reviewer, QA, or human publication gates, and `external` never authorizes an internal fallback.
- `consultantMode` governs consultant availability itself. `consultantMode: disabled` disables consultant use entirely, including any default closeout sweep.
- If a repository wants consultant input at closeout, it must request that policy explicitly; do not infer a hidden consultant blocker from the default contract.

### `delegationMode`

| Value | Meaning | Expected behavior |
|---|---|---|
| `manual` | Explicit delegation only | Do not treat ordinary delegation as pre-authorized. Delegate when the user or the governing workflow explicitly requests it. |
| `auto` | Delegation by routing judgment | Treat ordinary delegation as enabled, but still choose locally vs delegated execution based on routing, scope, and specialist fit. |
| `force` | Delegation whenever feasible | Treat delegation as a standing instruction whenever a matching specialist and viable tool path exist. If the tool path is unavailable, say so explicitly instead of pretending the forced delegation happened locally. |

Notes:
- Claude Code and Codex do NOT parse `.agents-mode.yaml` natively; `delegationMode` is Orchestrator-pack governance. The production installers register an `agents-mode-reminder` `SessionStart` hook that reads the effective value from this read-order and surfaces the active posture into the main conversation at every session start and after every compaction. It emits an imperative directive on `auto`/`force` and is SILENT on `manual` and on the no-file/unresolved state (fail-safe). Because the shipped default is now `auto`, a default install surfaces the auto delegation directive automatically, without a manual reminder or an `/agents-init-project` run. On Codex the hook must be trusted once via the TUI before it fires (see INSTALL.md).

### `parallelMode`

| Value | Meaning | Expected behavior |
|---|---|---|
| `manual` | Explicit parallelism only | Do not treat ordinary parallel fan-out as pre-authorized. Launch helper or subagent lanes in parallel only when the user, the governing workflow, or a repo-local policy explicitly asks for that parallel bundle. |
| `auto` | Parallelism by routing judgment | Treat safe parallelism as available. Launch independent lanes together when dependencies are satisfied, scopes are disjoint, and merge or integration cost is justified. |
| `force` | Parallelize whenever safe | Treat safe parallel launch as a standing instruction across both internal and external lanes. When two or more independent lanes or slices are ready, prefer launching them together instead of serializing, while still respecting dependency order, disjoint ownership, integration, and runtime limits. |

Notes:
- `parallelMode` is the general orchestrator fan-out rule for any helper or subagent lane, not only for external adapters.
- In every mode, including `force`, apply [capacity discovery and refill](../shared/references/subagent-operating-model.md#10-rules-for-parallel-work). When availability is unknown, admit eligible tasks one at a time and recheck after each launch. A waiting task releases only confirmed free resources.
- `parallelMode: manual` does not waive an explicit user-requested or repo-policy-required parallel bundle; it only disables ordinary judgment-based parallel fan-out as the default.
- External-specific controls remain overlays on top of `parallelMode`: `externalOpinionCounts` governs same-lane external distinct-opinion requirements, and `external-brigade` governs one bounded parallel external helper set.
- When work-item tracking is enabled, each admitted actual execution in a parallel helper lane, external-opinion lane, or brigade item uses one matching launch/terminal pair through the selected Root-owned route: Root records native and already-admitted direct external owner-equivalent executions; a supported provider wrapper records on Root's behalf only when it executes. Direct external equivalence remains under the [external-dispatch contract](../src.codex/skills/lead/external-dispatch.md), never with manufactured wrapper IDs. Do not require a wrapper, add a duplicate Root pair, or record polling/progress/readback/status acknowledgment as another execution. A separate substantive review or Root/internal acceptance remains recorded where required; managed callers use Lead step 3's finite demand-derived budget and carry it to receiving.

### `mcpMode`

| Value | Meaning | Expected behavior |
|---|---|---|
| `auto` | MCP by judgment | Use relevant MCP tools when they are useful, but do not treat MCP usage as mandatory on every step. |
| `force` | MCP whenever relevant | Treat relevant available MCP usage as an explicit standing instruction rather than an optional convenience. If a relevant MCP is unavailable or broken, disclose that constraint explicitly. |

### `preferExternalWorker`

| Value | Meaning | Expected routing effect |
|---|---|---|
| `false` | No default worker preference | Eligible worker-side roles may still route to `$external-worker` when explicitly requested or otherwise justified, but there is no standing preference. |
| `true` | Prefer external worker adapter | Eligible non-owner, non-review roles should prefer `$external-worker` as the default routing choice. |

### `preferExternalReviewer`

| Value | Meaning | Expected routing effect |
|---|---|---|
| `false` | No default reviewer preference | Eligible review or QA roles may still route to `$external-reviewer` when explicitly requested or otherwise justified, but there is no standing preference. |
| `true` | Prefer external review adapter | Eligible review and QA roles should prefer `$external-reviewer` as the default routing choice. |

### `externalProvider`

| Value | Meaning | Expected behavior |
|---|---|---|
| `auto` | Resolve the external provider by lane type through the active named production priority profile | `auto` is pack-neutral. It uses the active production profile below, explicit user override, and any documented repo-local routing heuristic. Ordinary `auto` must not silently resolve to the same provider as the current host line. |
| `claude` | Route provider-backed external work to primary Claude CLI | Valid wherever Claude CLI is installed. When this value is selected or `auto` resolves to Claude, honor `externalModelMode`; Codex may additionally honor `externalClaudeProfile` as a narrower override. The `reserve` candidate does not change this primary provider run. |
| `codex` | Route provider-backed external work to Codex CLI | Valid wherever Codex CLI is installed. If selected from the Codex line, treat it as an explicit self-provider override only. When this value is selected or `auto` resolves to Codex, honor `externalCodexProfile`; `default` inherits `externalModelMode`. |
| `externalProvider: kimi` | Kimi explicit-only wrapper route | Windows only; policy admits read-only exploration/research/planning/review and mapped `external-worker` engineering through fixed `kimi-code/k3`. A validated capability file may select admitted read tools/Model Context Protocol servers or scoped worker tools; omission keeps tools/servers/subagents empty with permission `reject`. Every result is independently verified, nonauthorizing, and never part of `auto`. |
| `grok` | Grok policy classifier name | Unavailable and disabled in 1.x. `resolve_external_dispatch` may describe the non-executing policy result but does not authorize a launcher or probe. |

Notes:
- `externalProvider` selects the external CLI for provider-backed consultant, `$external-worker`, and `$external-reviewer` execution.
- If the selected provider is unavailable, the role does not pretend the same provider-backed run succeeded locally; the orchestrator must disclose the failure and reroute explicitly.
- Provider-backed consultant execution in `external` mode and both external adapter roles must use direct external launch from the orchestrating runtime or an approved transport wrapper script. Do not satisfy that route by spawning an internal agent/helper/subagent host.
- Any spawned internal subagent is still an internal execution path. For `$external-worker` and `$external-reviewer`, `external` means the real provider CLI or approved transport wrapper only.
- `auto` uses the active named production provider-order profile and must not silently self-bounce into the same provider line.
- Explicit-only Kimi and unavailable Grok must not appear in shipped or repo-local `auto` production profiles.
- Grok policy resolution is non-executing. Kimi execution requires explicit selection and the canonical fixed `kimi-code/k3` wrapper; capability selection is explicit and omission preserves the empty-capability `reject` default. It does not require executable enrollment, and neither provider is selected by `auto`.
- An `external-required` resolver result means only that the named task and role meet the policy classifier. It is not executable availability and must not cause prompt reading, launcher preparation, probing, or a provider process.
- Explicit self-provider selection is allowed only as an override for isolation, profile, transport, or an intentionally independent rerun. External Consultant is excluded from this generic override by its role policy: it requires both a different model and a provider different from the orchestrating host provider. A same-host external provider is excluded by that role rule, not evidence that no different model exists. Internal Consultant retains the existing actual-model exclusion and admitted ordinary selection independently; this external provider rule does not redefine it.
- `reserve` is a symbolic supplemental profile candidate for advisory/review lanes only. It is independent of primary `claude` and `codex`, appears after them in shipped advisory/review orders, and is not a scalar `externalProvider` value.
- Explicit user override and documented repo-local task-domain heuristics beat the ordinary `auto` meaning.

### `externalPriorityProfile`

| Value | Meaning | Expected behavior |
|---|---|---|
| `balanced` | Default shared routing profile | Keeps the quiet shared lane priorities that ship by default. |
| `quality-first` | Quality-first shared routing profile | Biases near-tie advisory, source-bound implementation, and review lanes toward Codex while preserving Claude-first lanes where benchmark evidence gives Claude a clearer compact or visual-worker edge. |
| `<custom name>` | Repo-local named production profile | Must exist under `externalPriorityProfiles`; otherwise fail closed instead of silently falling back to another profile. Custom profiles must keep `auto` routes within the supported production profile rules. |

Notes:
- Missing `externalPriorityProfile` means `balanced`.
- `externalPriorityProfile` matters only when `externalProvider: auto`. Explicit scalar provider overrides remain single-provider.

### `reserveResolver`

| Value | Meaning | Expected behavior |
|---|---|---|
| `claude-sonnet` | Default weaker/broader reserve | Bind `reserve` to the approved Claude Sonnet-style read-only advisory/review path for the active runtime. |
| `claude-wrapper` | Use the installed Claude transport | Bind `reserve` to the pack-approved Python transport `.claude/agents/scripts/invoke-claude-api.py` (or its thin POSIX launcher), if present. |
| `wrapper:<command>` | Use a specific wrapper command | Bind `reserve` to a PATH-resolved command or repo-relative wrapper path. Keep it as one command token; if arguments are needed, create a small wrapper script. |
| `disabled` | Reserve disabled | Remove or ignore `reserve` even if profile orders contain it. Normalization strips `reserve` from advisory/review lanes in the canonical output. |

Notes:
- `reserveResolver` is not a provider selector. `externalProvider` still controls primary provider-backed execution, and `reserve` remains only a supplemental advisory/review candidate in profile orders.
- `wrapper:<command>` accepts a command name such as `reserve-review` or a repo-relative path such as `tools/reserve-review.ps1` or `.claude/agents/scripts/invoke-claude-api.py`. Avoid workstation-specific absolute paths in shared or tracked configuration.
- **Layer-provenance trust gate (binding).** `wrapper:<command>` is executable-bearing: it names code the agent then runs, and the highest-precedence project-local `.agents-mode.yaml` can arrive inside a cloned repository — an untrusted source. An executable-bearing value is honored without further confirmation only when a user-global layer (`~/.claude/.agents-mode.yaml` / `~/.codex/.agents-mode.yaml`, their legacy siblings, or the shared-global file selected under [Canonical maintenance](#canonical-maintenance)) defines it or defines the identical value. `scripts/resolve-agents-mode.py` emits the machine-readable flag `reserveResolverTrust`: `user-global` (defined or identically confirmed at a user-global layer — honored), `project-UNCONFIRMED` (supplied only by a project-local layer — MUST NOT launch before explicit first-use user confirmation, e.g. `AskUserQuestion` on the Claude line), or `not-executable` (symbolic values such as `claude-sonnet`, `claude-wrapper`, `disabled` — no gate applies). Record a first-use approval durably by writing the approved value into a user-global layer; that write is what flips subsequent resolutions to `user-global`. An "approved" wrapper anywhere in this pack's guidance means exactly this mechanism — defined or confirmed at a user-global layer, never a repo-supplied value alone.
- The wrapper must support file-based prompt delivery through stdin or a supported file input. Inline substantive prompts in argv remain disallowed except for a fixed synthetic non-substantive smoke token.
- The resolved wrapper stays read-only/advisory-review only. It must not perform implementation, file edits, code generation, publication, or other mutating work.
- Legacy `claude-secret` profile entries normalize to `reserve`; legacy `externalClaudeApiMode: disabled` normalizes to `reserveResolver: disabled`.

### `externalPriorityProfiles`

Shape:

```yaml
externalPriorityProfiles:
  <profile-name>:
    <lane>: [claude, codex]
```

Guardrails:
- Keep the nesting capped at `profile -> lane -> ordered provider list`.
- Provider names in production worker `auto` profiles are limited to the Codex/Claude pair; advisory and review profiles may additionally include `reserve` as the last supplemental candidate.
- Kimi is explicit-only, uses the canonical Windows wrapper without prior executable enrollment, and is not a profile entry; Grok remains an unavailable policy classifier and is not a profile entry.
- These structured blocks are the approved multi-line exception to older flat one-key-per-line guidance and should be preserved verbatim by update tools.

Recommended shipped profiles:

| Profile | Lane | Priority |
|---|---|---|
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
| `quality-first` | `advisory.repo-understanding` | `codex > claude > reserve` |
|  | `advisory.design-adr` | `codex > claude > reserve` |
|  | `design.ui-ux-structure` | `codex > claude` |
|  | `worker.reasoning-constraints` | `claude > codex` |
|  | `worker.default-implementation` | `codex > claude` |
|  | `worker.systems-performance-implementation` | `codex > claude` |
|  | `worker.ui-implementation` | `claude > codex` |
|  | `worker.visual-graphics-visualization` | `claude > codex` |
|  | `review.pre-pr` | `codex > claude > reserve` |
|  | `review.security` | `codex > claude > reserve` |
|  | `review.performance-architecture` | `codex > claude > reserve` |
|  | `review.ui-visual-correctness` | `codex > claude > reserve` |

Notes:
- `balanced` is the implicit default profile and should always be available.
- `quality-first` is a shipped alternate production profile, not an init-time preset. It favors maximum result quality by shifting source-bound and review-heavy near-ties toward Codex while preserving Claude-first lanes with clearer Claude evidence.
- Repo-local heuristics may refine lane classification, but production `auto` profiles must keep worker lanes to the Codex/Claude pair; advisory/review lanes may use `reserve` only as the supplemental last candidate.
- The profile follows the `full-v2-hard-r2` `12 + 1` routing read in [`docs/routing/full-v2-hard-r2-routing-evidence-2026-05-01.md`](routing/full-v2-hard-r2-routing-evidence-2026-05-01.md). `L00 owner/control` is documented there but is not an external profile lane because owner roles have no generic external adapter.
- Use `design.ui-ux-structure` for pre-implementation UI/UX structure, `worker.ui-implementation` for UI code work, and `review.ui-visual-correctness` for screenshot, visual, accessibility, and UX regression review.
- Use `worker.visual-graphics-visualization` for non-UI visual execution such as geometry, rendering, graphics, visualization, raster/code patching, and original-pixel localization.
- Use `worker.systems-performance-implementation` for systems/perf-sensitive implementation and media-pipeline work; keep `worker.default-implementation` for ordinary worker-side implementation.
- Use `review.performance-architecture` for performance/architecture review and hot-path cross-checks instead of overloading `review.pre-pr`.

### `externalOpinionCounts`

| Value | Meaning | Expected behavior |
|---|---|---|
| omitted or `1` | Single external opinion | Keep current single-provider behavior after the provider order resolves. |
| `2+` | Multi-opinion fan-out on the lane | Walk the ordered provider list, skip unavailable providers and ordinary self-bounce, and collect distinct eligible external opinions until the requested count is satisfied or fail closed. |

Notes:
- Missing `externalOpinionCounts[lane]` means `1`.
- Multi-opinion fan-out applies only when `externalProvider: auto`.
- If the requested opinion count cannot be satisfied from the resolved provider order, the lane stays `BLOCKED`; partial collection is evidence, not success.
- For multi-opinion advisory or review lanes, any returned `REVISE` or `BLOCKED` verdict blocks gate advancement unless a stricter repo-local rule overrides it explicitly.
- `externalOpinionCounts` is a same-lane distinct-opinion contract, not a global concurrency cap. It does not prevent the lead from running multiple same-provider helper instances in parallel on different disjoint lanes or slices.
- When a lane asks for `2+` opinions, treat that as a distinct-opinion requirement whenever the provider order and availability make that possible. Reusing one provider repeatedly does not satisfy the opinion count for that same lane unless a repo-local rule says otherwise.
- `parallelMode` is still the general rule for whether helper lanes should be parallelized by judgment at all; `externalOpinionCounts` only changes how many external opinions one lane must collect once that lane is active.
- When bounded parallel same-provider reuse is needed, route that helper set through `/agents-external-brigade` instead of treating opinion counts as a concurrency control.
- With task memory enabled, same-lane opinions and brigade items remain incomplete until their ledger events include role, execution role, artifact, gate, and evidence.

### `external<Provider>WorkdirMode`

| Value | Meaning | Expected behavior |
|---|---|---|
| `neutral` | Fresh neutral empty working directory | Launch the resolved provider in a fresh empty neutral directory by default and pass project context explicitly through the prompt, admitted artifacts, or attached paths instead of inheriting repo-local instruction surfaces implicitly. |
| `project` | Current project or worktree directory | Launch the resolved provider in the current project or worktree when the external run must directly see repo-local files, tools, or instruction surfaces in place. |

Keys:
- `externalCodexWorkdirMode`
- `externalClaudeWorkdirMode`

Notes:
- These keys are provider-specific execution-directory policies, not provider selectors and not transport selectors.
- `neutral` is the first-write default for both production-provider keys.
- The ordinary default should be a neutral empty directory so comparative or external runs do not accidentally inherit repo-local instruction overlays by cwd alone.
- When the resolved provider is `codex`, honor `externalCodexWorkdirMode`; when it is `claude`, honor `externalClaudeWorkdirMode`.

### `externalModelMode`

| Value | Meaning | Effective provider behavior |
|---|---|---|
| `runtime-default` | The caller obtains the installed runtime's observed supported model and effort and passes them explicitly at launch; if not observed, the route is unavailable | Do not inject a stronger pinned model path just because the provider resolved externally. Transport keys still apply, and narrower provider-specific overrides may still win where they exist. |
| `pinned-top-pro` | Use the strongest documented model/profile path for the resolved provider | Start on the strongest documented provider-native model/profile and report quota or capability failure without a retired-model fallback. |

Notes:
- This is the shared cross-provider model-selection policy. It applies only after provider resolution.
- `runtime-default` is the first-write default where this key exists.
- `pinned-top-pro` means:
- Codex: use `sol-latest-xhigh` and pass the selected exact model plus `-c model_reasoning_effort=xhigh`. Quota exhaustion does not change the selected family or effort.
- Claude: `opus-max` for the primary `claude` candidate. `reserve` is not a fallback from that candidate; it is a separate symbolic advisory/review candidate that the profile order may reach after primary `claude` and `codex`.
- Supplemental candidates apply only where their lane policy allows them. `reserve` is advisory/review-only and does not affect primary Claude model/profile selection.
- Codex-line `externalClaudeProfile`, when explicitly set, remains a narrower override for Claude model/profile selection than the shared `externalModelMode`.
- Repo-local policy treats these named fallback paths as alternate limit or budget pools when runtime observation shows that they exhaust independently. They are not quality-equivalent substitutes for the primary path.
- Treat `reserve` differently from provider fallback pools: it is a separate advisory/review candidate, not a primary-Claude retry path and not a worker, implementation, editing, or publication path.

### `externalCodexProfile`

Bounded `medium` is native-only through the ordinary role/task selector. External Sol profile settings are `high`, `xhigh`, or approval-gated `max`; the global operator profile does not admit `medium`.


| Value | Meaning | Effective Codex behavior |
|---|---|---|
| `default` | Inherit the shared model policy | When the resolved provider is Codex, apply `externalModelMode` unchanged. Balance-oriented presets may choose this value deliberately; omitted-key and first-write values instead use `sol-latest-xhigh`. With `default` plus `runtime-default`, retain the runtime-observed model and effort; this does not force Sol 6.2 or rewrite an explicit versioned profile. |
| `sol-latest-high` | Speed preset | Use the latest resolved Sol on the selected external Codex host at high effort. |
| `sol-latest-xhigh` | Shipped default | Use the latest resolved Sol on that host at extra-high effort. |
| `gpt-6.2-sol-high` | Explicit version pin | When the resolved provider is Codex, request model `gpt-6.2-sol` with `model_reasoning_effort = "high"` regardless of `externalModelMode`. |
| `gpt-6.2-sol-xhigh` | Explicit version pin | When the resolved provider is Codex, request model `gpt-6.2-sol` with `model_reasoning_effort = "xhigh"` regardless of `externalModelMode`. |
| `gpt-6.2-sol-max` | Explicit higher-effort Codex request for higher-complexity/hard lanes | When the resolved provider is Codex, request model `gpt-6.2-sol` with `model_reasoning_effort = "max"`. Max remains approval-gated. This is NOT `gpt-6.2-sol-ultra` — no `ultra` route is shipped on a subagent lane. |

Notes:
- This is a shared `agents-mode` key because any host line may route an external lane to Codex.
- For a managed CLI or SDK launch, read the configured family profile, then run `resolve-agents-mode.py --provider codex --resolve-external-codex-profile sol-latest-xhigh --host-model-list-json <capture> --json` (use `sol-latest-high` for high). Supply the complete, current model list from the **external Codex host selected for this launch**. Pass its returned `providerFlags` array as individual arguments to the normal wrapper. This read-only selection is not launch approval. When a newer same-family pair is observed but not admitted, the resolver returns nonzero with `reason: newer-model-not-admitted`, `observedModel` and `effort`, and no launch flags. Update the trusted catalogue for that successor before automatically selecting it; deliberate existing admitted pins remain exact. The legacy no-flags wrapper preference has no evidence of host availability.
- The key applies only after provider resolution. It has no effect when the resolved provider is Claude, Kimi, or `reserve`.
- `default` is intentionally different from every version-named token: it preserves `externalModelMode`, while omitted-key and first-write values use `sol-latest-xhigh`.
- Codex selection uses GPT-6 Luna, GPT-6.1 Terra, GPT-6.2 Sol and the Astra generation admitted by the role policy for the observed host and effort. Existing user configuration is preserved, but a retired choice is not executable and must be replaced by an explicitly selected current profile; no silent fallback is allowed.

## Skill discovery results

Skill search (`--json` with `--skill-query` or `--skill-group`) ranks only the host metadata supplied on standard input. It accepts a recognized provider label for compatibility, not dispatch inputs.

A successful search with no matches returns `available` and an empty list. Explicitly disabled skills are not errors. Malformed or ambiguous entries make the search incomplete: if usable entries remain, the result includes `incomplete: true`; otherwise it reports `unavailable`. Do not infer absence from incomplete discovery. The receiver still needs the selected skill's exact identity and source.

For ordinary native resolution, pass `--worker-skill-selection-json` with `{"id":"?","source":"?","required":false}` and the receiver's catalog on standard input. The selection comes from the admitted task, not the recommendations catalogue. The old `--worker-skill-id` option remains optional and preserves its existing result shape. Use one selector, not together; neither combines with `--task-action`.

The typed result distinguishes an exact selection absent from a complete catalog, incomplete discovery that cannot establish absence, and a same-ID but different-source entry. Unconfirmed optional selections leave the ordinary invocation unchanged and report a diagnostic. An unconfirmed required selection returns a denial without an invocation. A confirmed selection carries its exact identity, source and requirement, but still requires the worker's actual read before dependent work. No selection grants launch permission.

## Ordinary native caller limits

For the Python interface, keep the original result of role discovery
unchanged until resolution. Editing the task, profession instructions,
options or default profile invalidates the selection even without an
explicit caller limit. Run discovery again to select a different task.
A saved JSON report can explain a choice but cannot authorize a launch.
The resolver checks the discovered role and profession files again
before returning a command. After a command-line skill selection, the
final check also covers the attached task procedure. If a file changed
during selection, repeat discovery. The launcher still owns checks at
execution time.

For ordinary Codex resolution, a file supplied to `--host-model-list-json`
must be a stable regular file. A symbolic link or Windows reparse point
at the file itself is refused. If the file is removed, replaced or edited
during skill selection, capture the model list again and repeat resolution.
Reading the list from standard input and describing options are unchanged.

When resolving an ordinary Codex role, pass the approved scope through
`--approved-scope-json` or the Python argument `approved_execution_scope`.
For example, a caller can restrict one review to read-only work at a
specified minimum tier and reasoning effort.

```json
{"readOnly":true,"routingConstraints":{"requiredModelTier":"frontier","requiredEffort":"high"}}
```

Either `readOnly: true` or `write: false` excludes a task that permits
writes. These flags must be boolean when present. Their inverse values
grant no rights. A general `read: true` does not imply read-only access.
The optional `routingConstraints` object takes one or both fields shown
above. Use the [role policy](../shared/role-routing-policy.v1.json)
`modelTierOrder` and `effortOrder` respectively. Both limits apply to the
effective choice, including defaults, pinned versions and checkpoints.
The resolver checks each label separately. It makes no claim about
equivalent quality across models.

An invalid or unmet limit yields a `caller-scope` diagnostic and no
invocation. Duplicate JSON keys or repeated scope arguments cause an argument error. Successful
selection preserves the original scope. The host remains responsible for
enforcing permissions at launch.

## Model upgrade invariant

A model upgrade replaces the implementation of an unpinned route, not the route's task,
provider, required effort, execution scope, budget, or approval. The existing model-routing
policy owns which successors belong to an admitted family and their preference order.
A model ID, version number, benchmark, or provider catalogue entry cannot admit a successor.

For an unpinned Astra request, the default is `latest`: the newest admitted generation
in the selected host's complete, current catalogue at the requested effort. No factory
generation is assumed. An older pair can be the newest available on that route; stale
cache entries and incomplete results cannot establish that. If the complete report shows
a newer same-family model at that effort outside the admitted lineage, the automatic
default is unresolved (`newer-model-not-admitted`), not the observed predecessor.
The existing model-routing policy must admit the new successor before selection; an
admitted predecessor remains an explicit choice. An explicit model/effort
pin stays exact and subject to existing admission and authorization. If no applicable
pair is confirmed, report why that assignment cannot start and continue unrelated work.

For an unpinned ordinary Codex route with no host catalogue, the authored role policy may declare `codexUnobservedPreferences`: a profile ID mapped to an admitted forward successor at that profile's exact effort. The resolver reports it separately as `unobservedPreference` and leaves `defaultInvocation` null; existing options are not hidden. This is not an agents-mode setting or a launchable choice. Follow the [native Lead consumer contract](../src.codex/skills/lead/operating-model.md#native-astra-task-dependent-route). The stock policy does not declare this field.

Revalidate the effective pair and its authority before dispatch. A predecessor's grant,
a different task's grant, and previous benchmark evidence do not carry over to a successor.
A refusal, an unknown outcome, or an exhausted quota does not authorize retrying another
model or changing an in-flight assignment. Existing provider and attempt rules still apply.

## External role eligibility

Resolve external routing in this order: `role eligibility -> provider selection -> CLI availability`.

The explicit external decision from `resolve-agents-mode.py --resolve-external-dispatch` uses schema v2. Only `external-eligible` identifies a candidate route; `executionAuthorized` is always false. This is not a launch grant or a change to role-policy versions. The invoking host must establish the permitted action, authorization method, current capability, scope, spending limits and required approvals independently.

Update the resolver and its sibling wrapper together. A complete v1 decision is not reusable: the current wrapper reports `E_EXTERNAL_DISPATCH_CONTRACT_MISMATCH`; the previous wrapper rejects v2 with `E_EXTERNAL_DISPATCH_POLICY_DENIED`. Restore a matching pair and resolve again, preserving explicit model identities and independent verification.

| Requested role family | External path | Meaning |
|---|---|---|
| Advisory second opinion | `$consultant` | Advisory-only. Never becomes a worker lane, reviewer, or approver. |
| Eligible worker-side role | `$external-worker` | Valid only after routing has already classified the slot as non-owner, non-review work. This includes research, design, planning, scientist or constraint, implementation, and repository-hygiene roles. The supplemental `reserve` candidate is not available to worker-side lanes. |
| Eligible review or QA-side role | `$external-reviewer` | Valid only after routing has already classified the slot as review or QA work. |
| Roles mapped to `none` by `external-role-taxonomy.v1.json` | unsupported | Fail fast before probing provider Command-Line Interface (CLI) availability. The current mapping includes `$product-manager`, `$lead`, `$knowledge-archivist`, `$external-worker`, and `$external-reviewer`; the taxonomy remains authoritative. |

Notes:
- An explicit user request for `external` does not create a new adapter type. Owner roles stay unsupported unless a repository defines a dedicated external owner adapter explicitly.
- Worker-side specialist lanes such as `analyst`, `architect`, `planner`, `algorithm-scientist`, `computational-scientist`, `security-engineer`, `performance-engineer`, and `reliability-engineer` stay eligible for `$external-worker` when routing selects external substitution. `$knowledge-archivist` keeps its taxonomy `none` disposition and is not silently remapped.
- The canonical native role's `nativeReviewEligible: true` metadata admits only its explicitly selected ordinary read-only `review` task through the native selector. It does not alter the common `taskRoleEligibility` map, external provider eligibility, final authorizers or model/profile constraints. The Lead still owns the declared domain-review need and independent assignment; the selector does not infer them from project text.
- `reserve` is advisory/review-only. It must not be used for worker-side lanes, even when the worker artifact is read-only.

### `reserve`

`reserve` is a symbolic profile candidate, not a provider family and not a scalar config key. Its presence in an `advisory.*` or `review.*` provider order means the runtime may try one approved supplemental read-only transport after the earlier primary candidates are unavailable or insufficient for the lane's required opinion count.

Guardrails:
- `reserve` is valid only in `advisory.*` and `review.*` profile orders.
- `reserve` must not appear in worker, implementation, file-editing, installer, publication, or repository-hygiene lanes.
- `reserve` does not replace primary `claude` or `codex`; it is a separate candidate reached by profile order.
- The concrete reserve resolver comes from `reserveResolver`. It may point to a secret-backed Claude wrapper, a smaller production model, a local model, or another approved read-only source — where "approved" means the layer-provenance trust gate in the `reserveResolver` section: defined or identically confirmed at a user-global config layer, never a repo-supplied value alone — and the execution record must name the actual resolved path.
- Normalization maps legacy `claude-secret` profile entries to `reserve` and moves `reserve` to the last eligible position after primary `claude`/`codex` entries.
- Legacy `externalClaudeApiMode` is normalization-only compatibility. `disabled` strips `reserve` from normalized profile orders to preserve the old no-secret-candidate intent; `auto` and `force` collapse to the profile-based `reserve` model. New canonical files should omit the scalar key and use profile orders to express `reserve`.

## Practical launch rules

| Situation | Rule |
|---|---|
| `externalCodexProfile: default` and Codex is the chosen provider | Inherit `externalModelMode`; under `runtime-default`, pass the runtime-observed model and effort explicitly, and under `pinned-top-pro`, use the documented top Codex path. |
| `sol-latest-high` or `sol-latest-xhigh` and Codex is the chosen provider | Resolve the latest admitted exact pair on the selected external host; report a newer unadmitted observed pair, with no silent effort or family change. |
| `externalCodexProfile: gpt-6.2-sol-high` and Codex is the chosen provider | Request model `gpt-6.2-sol` with `model_reasoning_effort = "high"`. If unsupported or ambiguous, disclose the shortfall instead of silently falling back. |
| `externalCodexProfile: gpt-6.2-sol-xhigh` and Codex is the chosen provider | Request model `gpt-6.2-sol` with `model_reasoning_effort = "xhigh"`. If unsupported or ambiguous, disclose the shortfall in the execution record instead of silently falling back to an unrelated profile. |
| `externalCodexProfile: gpt-6.2-sol-max` and Codex is the chosen provider | Request model `gpt-6.2-sol` with `model_reasoning_effort = "max"` for higher-complexity/hard lanes; max remains approval-gated. If unsupported or ambiguous, disclose the shortfall in the execution record instead of silently falling back to an unrelated profile. |
| `externalModelMode: pinned-top-pro` and Codex is the chosen provider | Use the `sol-latest-xhigh` resolution through the supported path. Report unavailability or quota exhaustion without a retired-model fallback. |
| `externalModelMode: pinned-top-pro` and Claude is the chosen provider | Try primary `claude` on `opus-max`. Do not retry primary Claude through the secret-backed wrapper. Advisory/review lanes may later collect the separate `reserve` candidate if their profile order and opinion count reach it. |
| Claude CLI is the chosen provider and is already authenticated | Use the plain Claude CLI path first. |
| Claude CLI is not logged in, or auth is intentionally repo-local | Do not convert a primary `claude` route into a wrapper-backed run. Advisory/review lanes may still reach `reserve` as an independent later candidate when the runtime has a resolver for it. |
| Reserve resolver uses Python Claude transport | Use `python .claude/agents/scripts/invoke-claude-api.py`. It accepts `--print-secret-path`, forwards remaining Claude flags unchanged, and preserves the provider exit code. |
| Reserve resolver uses Bash / Git Bash launcher | Use `.claude/agents/scripts/invoke-claude-api.sh`; it delegates to the same Python transport. If the active environment cannot see the provider binary, set `CLAUDE_BIN` explicitly. |
| External provider CLI prompt payload | Use the approved thin wrapper owner in the installed external-dispatch contract; it owns file/stdin prompt delivery, the strict V2 parser, full external-nonauthorizing tuple, and untrusted/potentially-sensitive resultText contract. No raw, transport-neutral, or inline substantive prompt chain is an alternative. |
| Codex commit review | Use `codex review --commit <sha>` without an extra free-form prompt. If custom review instructions are required, prefer a narrower `codex exec` run on the admitted scope instead of mixing text with `review --commit`. |
| Wide release or parity audit | Split by admitted repo, file set, or lane. Do not default to one mega neutral-dir prompt over the whole pack family. |
| Neutral workdir mode | Keep `external<Provider>WorkdirMode: neutral` by default and pass the exact repo, commit, file, or artifact scope explicitly. Switch to `project` only when the external run truly needs in-place filesystem execution or repo-local instruction surfaces. |

## Codex-only key

### `externalClaudeProfile`

| Value | Meaning | Effective Claude CLI mapping |
|---|---|---|
| `sonnet-high` | Balanced Codex-to-Claude external profile | `--model sonnet --effort high` |
| `opus-xhigh` | Shipped-default Codex-to-Claude external profile (xhigh effort) | `--model opus --effort xhigh` |
| `opus-max` | Maximum-depth escalation for especially hard tasks at caller discretion | `--model opus --effort max` |
| `fable-xhigh` | Current Claude flagship-family best-effort profile | `--model fable --effort xhigh` |

Notes:
- This key is Codex-line only.
- If it appears in Claude-line legacy state, ignore it and do not carry it into canonical Claude-line `agents-mode`.
- `fable-xhigh` names the `fable` flagship alias as of 2026-07. That is recorded from the installed model list, not a verified capability ranking — the Claude CLI lists models but does not rank them. A later flagship-family change updates this value in `shared/agents-mode.schema.json` first; the enum-copy drift guard then flags every stale copy.

## First-write defaults

| Provider | `consultantMode` | `delegationMode` | `parallelMode` | `mcpMode` | `preferExternalWorker` | `preferExternalReviewer` | `externalProvider` | `reserveResolver` | `externalCodexWorkdirMode` | `externalClaudeWorkdirMode` | `externalModelMode` | `externalCodexProfile` | `externalClaudeProfile` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Codex | `disabled` | `auto` | `auto` | `auto` | `false` | `false` | `auto` | `claude-sonnet` | `neutral` | `neutral` | `runtime-default` | `sol-latest-xhigh` | `opus-xhigh` unless explicitly overridden |
| Claude Code | `disabled` | `auto` | `auto` | `auto` | `false` | `false` | `auto` | `claude-sonnet` | `neutral` | `neutral` | `runtime-default` | `sol-latest-xhigh` | not part of canonical Claude-line config |

Structured defaults written alongside the scalar keys:

| Key | Default |
|---|---|
| `externalPriorityProfile` | `balanced` |
| `reserveResolver` | `claude-sonnet` |
| `externalPriorityProfiles` | ship `balanced` and `quality-first` |
| `externalOpinionCounts` | all documented lanes default to `1` unless repo-local policy explicitly raises a lane |

Default-comment guidance:
- In the canonical exemplar, every shipped scalar default should include both the `allowed` set and the explicit `default: ...` value in the inline comment so the first-write value is visible directly in the file.
- `balanced` should stay marked as the default shared routing profile inside the `externalPriorityProfiles` block; `quality-first` stays a shipped alternate production profile, not an init-time preset.

## Task continuity

Follow the shared **Primary-task continuity and side work** rule in AGENTS.md. Brief questions receive an inline answer. Promptly delegate eligible substantive admitted side work under existing authority, capacity, full resource surfaces and gates; continue the next ready primary action in the same turn without waiting for the side result. Defer conflicting side work with its owner/resume point or use already-authorized validated isolation. Explicit user/manual/native holds remain authoritative.

After context compaction or resume from a summary, restore the active task, next unchecked step, and open evidence gates before acting. Continue from that point unless the user or persisted status says the task is parked, blocked, or complete.

An active review or verification task remains non-preemptible by ordinary side clarification unless the user explicitly changes priority.

## Execution continuity

After an accepted phase, continue directly to the next clear phase or verification step unless a real gate blocks progression.

Do not stop only because one local batch of work is complete if the next concrete step is already clear.

If the user corrects the session with `stop closeout`, `завязывай с closeout`, `работай`, `дальше`, `go`, `продолжай`, `по плану`, or an equivalent continue-working signal, take the next concrete action inside the active task immediately instead of only acknowledging the correction.

`PASS` advances immediately. Pause only on `REVISE`, `BLOCKED`, explicit user reprioritization, or a required human approval point.

## Completion integrity

Before declaring the current task, batch, or closeout complete, reconcile the result against the original user request, the accepted scope, and any still-open required follow-up.

If a concrete required next action is already known and still inside the current task, keep the task open and continue instead of stopping at a partial sub-batch.

When a non-trivial task is interrupted, record a durable resume point: current stage, last accepted artifact, and next concrete step in the owning status surface when available; otherwise state it explicitly in the handoff or closeout.

## Interpretation notes

| Rule | Meaning |
|---|---|
| Explicit user override | An explicit user role or routing request can override the standing toggle state in either direction unless a higher-priority platform or policy rule forbids it. |
| General parallelism mode | `parallelMode` governs whether ordinary helper/subagent fan-out stays explicit-only (`manual`), judgment-based (`auto`), or a standing instruction whenever safe (`force`) across both internal and external lanes. |
| External routing order | Check role eligibility first. Only supported external buckets proceed to provider resolution and CLI availability checks. |
| External parallelism | If `parallelMode` permits it and independent eligible external lanes are ready, multiple external adapters may run concurrently. Internal native slot limits are not a reason to drop or silently serialize otherwise-ready external lanes. |
| Same-provider fan-out | Parallel external work is not capped at one instance per helper or provider. Multiple simultaneous `consultant`, `external-worker`, or `external-reviewer` runs may target the same provider when each run owns a different admitted artifact or disjoint slice. |
| External adapter availability | `$external-worker` and `$external-reviewer` do not silently fall back inside the role. If the external CLI is unavailable, the adapter is disabled and the orchestrator reroutes explicitly. |
| Direct external launch | Provider-backed consultant execution in `external` mode and both external adapter roles must launch the selected external transport directly. If the host runtime cannot do that, the route is disabled rather than proxied through an internal helper. |
| External CLI prompt delivery | Substantive task prompts are file-based by default: create a temporary prompt file and feed it through stdin or a provider-supported file-input mechanism instead of putting the full prompt in argv. |
| External workdir mode | `externalCodexWorkdirMode` and `externalClaudeWorkdirMode` choose whether each production external provider runs in a fresh neutral empty directory or in the current project/worktree. The ordinary default is `neutral`. |
| Shared external model policy | for `externalModelMode: runtime-default`, the caller obtains the installed runtime's observed supported model and effort and passes them explicitly; if not observed, the route is unavailable; `pinned-top-pro` pins the strongest documented model/profile for the resolved provider and reports quota exhaustion without a retired-model fallback. |
| Codex external profile | The shipped `sol-latest-xhigh` and speed preset `sol-latest-high` select the newest admitted Sol that the selected external Codex host reports at that effort. If the host reports a newer same-effort Sol absent from the catalogue, selection is unresolved (`newer-model-not-admitted`), not an automatic predecessor launch. Resolve the profile against that host's complete `model/list` capture and pass the returned concrete flags. `default` inherits `externalModelMode`; a versioned profile keeps its exact model and effort. Max retains its separate approval. |
| Reserve candidate | `reserve` is the advisory/review-only supplemental candidate after primary `claude` and `codex`. It is symbolic, bound by `reserveResolver`, independent of primary providers, and must not be used for worker or mutating work. |
| Active priority profile | `externalPriorityProfile` selects the named provider-order map used only when `externalProvider: auto`. Unknown profile names fail closed. |
| Multi-opinion routing | `externalOpinionCounts` controls how many distinct external opinions a lane must collect under `auto`. Missing counts mean `1`; shortfalls keep the lane `BLOCKED`. It does not replace the general `parallelMode` rule. |
| External brigade | A brigade is a bounded parallel set of external helper runs. It may mix providers or reuse one provider many times, but each brigade item still owns one execution role, one admitted artifact, and one gate, and it remains an external-specific overlay on top of the general `parallelMode` rule. |
| Production provider universe | Production `auto` routing uses `codex | claude`. |
| Shared lane matrix | `externalProvider: auto` resolves by lane type through the active production priority profile instead of by host pack identity. |
| Self-provider rule | Ordinary `auto` must not resolve to the same provider as the host line. Self-provider is explicit-override only. This is a repo-local routing rule, not an official provider-wide ban on invoking the same CLI. |
| Unknown keys | Tools that update `agents-mode` should preserve unknown keys and keep the file in expanded multi-key form rather than collapsing it back to a consultant-only shape. |

## Terms and Abbreviations

- `agents-mode`: Orche operator configuration overlay for delegation, external provider routing, MCP use, and parallelism.
- `agent-runs.jsonl`: JSONL execution ledger stored beside `status.md` for machine-readable work-item state.
- `argv`: command-line argument vector passed to a process.
- `externalCodexProfile`: shared `agents-mode` key that controls optional Codex-specific profile selection after external provider resolution chooses Codex.
- `reserve`: symbolic supplemental read-only candidate for advisory/review lanes only; it is separate from primary providers and not valid for worker or mutating routes.
- `reserveResolver`: scalar `agents-mode` key that binds symbolic `reserve` to a concrete read-only resolver such as `claude-sonnet`, `claude-wrapper`, or `wrapper:<command>`.
- `CLI`: Command-Line Interface; a provider or tool invoked from a shell.
- `Codex`: the OpenAI Codex runtime and production provider line.
- `evidence`: concrete verification data such as a command result, artifact path, review result, log summary, or observed output supporting a gate.
- `JSON`: JavaScript Object Notation; structured data format used here for machine-readable contract files.
- `JSONL`: JSON Lines; one JSON object per line, used here for append-only execution events.
- `L00`: owner/control routing line in the release-backed `12 + 1` read; it is documented evidence but not an external provider profile lane.
- `ledger`: append-only record of agent runs, gates, artifacts, and evidence for a work item.
- `MCP`: Model Context Protocol; protocol for exposing tools and resources to agent runtimes.
- `power-mode`: historical init preset for hardest tasks where maximum useful result matters more than latency; expands through `quality-first` provider priority plus forced delegation, forced parallelism, forced MCP use, top production-provider policy, and multi-opinion advisory/review lanes.
- `quality-first`: production provider-order profile that favors Codex on source-bound and review-heavy near-ties while keeping Claude first on lanes where the evidence gives Claude a clearer compact or visual-worker edge.
- `12 + 1`: twelve external routing lines plus one owner/control line from the release-backed RF12 interpretation.
- `schema`: structured contract describing allowed keys, values, defaults, provider sets, and routing shapes.
- `stdin`: standard input stream for a process.
- `status.md`: human-readable recovery summary for the active work item.

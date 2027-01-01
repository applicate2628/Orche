# External Dispatch Contract

Apply the shared **Assistance and owner-equivalent execution (binding)** contract. Working helpers remain preferred; a defective helper permits declared owner-equivalent execution with the same actual data, ownership, serialization, preimages, rollback, truthful provenance, independent readback and resource guarantees. No fabricated helper receipts or host-denial bypass.

External selection stays binding. A manual equivalent establishes the admitted direct provider launch, actual capability/identity, safe file/stdin prompt delivery, creator-owned bounded resources, cancellation/timeout, real terminal oracle, nonauthorizing provenance and exact terminal-ledger readback. It records real manual evidence rather than impersonating `ORCHESTRARIUM_PROVIDER_RESULT_V2` or a strict wrapper tuple. Wrapper-specific parser/receipt instructions below apply to actual wrapper execution; a helper defect does not prove provider unavailability.

Shared dispatch contract for `$consultant`, `$external-worker` and `$external-reviewer`. The active host addendum binds the local paths and invocation mechanism; the chosen external provider does not change that binding.

Follow the shared external routing rule: `external-eligible` classifies a route without granting execution. Keep the resolver and wrapper together; the invoking host owns launch authorization.

## Explicit Codex SDK review opt-in

The repository-local `--sdk-review-binding <path>` option selects the direct Codex
software development kit (SDK) path only for a policy-admitted `external-reviewer`
invocation. Omission preserves that Codex provider's legacy command-line interface
(CLI) route; this option does not migrate a worker or Consultant. The same invoking Host
(the existing orchestration session) retains authority. The bounded binding file
supplies selected account/scope/artifact and resource constraints, never permission,
a new coordinator, automatic fallback or separate API billing. Current containment
is Windows-only; this bridge selects an empty Model Context Protocol (MCP) scope.

The installer-managed helpers do not provision dependencies or establish native
qualification. Diagnostic recovery is implemented; its native qualification and
current installed-bridge qualification remain pending. Older native observations
are not evidence for this candidate.
Source details, the strict binding schema and separate ledger/event/capture/memory
bounds are in the repository's `docs/sdk-execution.md`. No provider execution or
installation is authorized by this contract.

This opt-in uses `direct-external-sdk`, selected configuration and a Version 3 (V3)
result, not fabricated CLI launch flags or the legacy V2 finalizer below. Existing
artifact, ledger, receiving, process and terminal-receipt owners remain responsible;
SDK evidence remains nonauthorizing. A runtime-confirmed preworker failure exports
selected-only blocked evidence. An uncertain post-worker failure must not become
that no-worker result or trigger automatic replay; receiving failure remains open.

Binding version 3 explicitly selects fresh review or selected-context handoff.
Supply only authorized task evidence; handoff is not native history cloning.
The choice stays bound to the existing request/result, without adding authority.
Versions 1/2 remain fresh; public new-turn resume/fork is not yet implemented.

## Explicit Copilot SDK from a Codex Host

Here Codex is the calling Host, not the selected provider. For an explicitly
admitted GitHub Copilot SDK assignment, use the selected `invoke-copilot-prompt.py`
entrypoint with exactly one binding:

- `--sdk-review-binding` selects a fresh, prompt-only `$external-reviewer`.
- `--sdk-task-binding` selects a supported Consultant task or a version-4
  `$external-worker` with a separately admitted write workspace.

The invoking Lead supplies the binding from the accepted assignment: selected
account context, scope, artifact identity and limits. The same Host owns approval
for the launch, data disclosure and billing; the file and provider profile grant
none of those. If the binding, approved data scope or qualified runtime is missing,
report that dependency. Do not guess a binding or automatically fall back from
SDK to CLI or another provider. On `E_COPILOT_CLI_INSTALL_REQUIRED`, ask the user
to select a compatible CLI already on that computer, or download and install
the official GitHub Copilot CLI there and select its absolute `COPILOT_CLI_PATH`.
Do not provision it from the SDK task, ask for secrets or retry automatically.

Separately authorized Copilot CLI work can proceed as CLI. Preserve the actual
source and received result; record an unverified receipt as a journal observation
rather than SDK evidence. The existing review owner still determines whether a
received result meets the applicable scope, independence and acceptance rules.

This explicit route is outside `externalProvider` and `auto`; it uses the existing
SDK admission and Version 3 (V3) receiving, not legacy wrapper flags or a V2 result.
See the source repository's `docs/sdk-execution.md`, under Explicit Copilot read-only
execution and Copilot scoped Host file tools. Source support is not installed or
native qualification.

## Canonical config

Use the per-key order in `subagent-contracts.md` with the paths in the active host addendum. Each key resolves to the highest layer that defines it; layers compose, they do not replace each other wholesale. Legacy files are compatibility input only. A read grants no configuration-write authority. Do not recreate any legacy file or synthesize a local override on read alone.

Full value-by-value operator semantics live in `docs/agents-mode-reference.md` in the source repository (maintainer reference; not installed at runtime).

Canonical schema (apply only fields admitted by the active host; `externalClaudeProfile` is Codex-line only):

```yaml
consultantMode: external  # allowed: external | internal | disabled; default: disabled
delegationMode: auto  # allowed: manual | auto | force; default: auto
parallelMode: auto  # allowed: manual | auto | force; default: auto
mcpMode: auto  # allowed: auto | force; default: auto
preferExternalWorker: true  # allowed: false | true; default: false
preferExternalReviewer: true  # allowed: false | true; default: false
externalProvider: auto  # allowed here: auto | codex | claude | kimi | grok; default: auto; kimi is explicit wrapper execution/nonauthorizing and may use validated capabilities; grok is unavailable in 1.x
externalPriorityProfile: balanced  # allowed: balanced | quality-first | <repo-local production profile>; default: balanced
reserveResolver: claude-sonnet  # allowed: disabled | claude-sonnet | claude-wrapper | wrapper:<command>; default: claude-sonnet
externalPriorityProfiles: {}  # allowed: structured profile map
externalOpinionCounts: {}  # allowed: structured lane-count map
externalCodexWorkdirMode: neutral  # allowed: neutral | project
externalClaudeWorkdirMode: neutral  # allowed: neutral | project
externalModelMode: runtime-default  # allowed: runtime-default | pinned-top-pro; default: runtime-default
externalCodexProfile: sol-latest-xhigh  # allowed: default | sol-latest-high | sol-latest-xhigh | gpt-6.2-sol-high | gpt-6.2-sol-xhigh | gpt-6.2-sol-max; default: sol-latest-xhigh
externalClaudeProfile: opus-xhigh  # allowed: sonnet-high | opus-xhigh | opus-max | fable-xhigh; default: opus-xhigh
```

- `consultantMode` controls `$consultant` behavior.
- `delegationMode: manual` keeps explicit user-request behavior, `auto` leaves ordinary delegation enabled by routing judgment, and `force` makes delegation a standing instruction whenever a matching specialist and viable tool path exist.
- `parallelMode: manual` keeps ordinary parallel fan-out explicit-only, `auto` parallelizes safe independent lanes by routing judgment, and `force` makes safe parallel launch a standing instruction whenever scopes are independent and the merge cost is justified.
- `mcpMode: auto` lets the agent decide when available MCP tools are appropriate; `force` makes relevant MCP usage a standing explicit instruction.
- `preferExternalWorker` routes eligible worker-side roles through `$external-worker` by default.
- `preferExternalReviewer` routes eligible reviewer/QA roles through `$external-reviewer` by default.
- `externalProvider` uses the shared provider universe `auto | codex | claude | kimi | grok`.
- `externalProvider: auto` resolves by lane type through the active production priority profile and opinion-count policy below instead of by host-pack identity. Ordinary `auto` must not silently self-bounce into the current host line's own provider and must not select explicit-only or unavailable providers.
- Legacy `externalProvider: gemini` and `externalProvider: qwen` values are removed and fail closed with `E_EXTERNAL_PROVIDER_REMOVED`; they never authorize a launch.
- `externalPriorityProfile` chooses which named production routing profile to apply when `externalProvider: auto` is in effect. `balanced` is the quiet default, and `quality-first` is the shipped alternate for maximum result quality. Repo-local custom profiles must keep explicit-only and unavailable providers out of production `auto`.
- `reserveResolver` binds the symbolic `reserve` candidate to one concrete read-only resolver: `disabled`, `claude-sonnet`, `claude-wrapper`, or `wrapper:<command>`. `wrapper:<command>` is a PATH-resolved command or repo-relative wrapper path, not an argv prompt channel.
- **Layer-provenance trust gate for executable-bearing values (binding).** `wrapper:<command>` names an arbitrary executable, and the highest-precedence project-local configuration can arrive inside a cloned repository — an untrusted source that must never silently select code the agent then executes. An executable-bearing value is honored without further confirmation only when a user-global layer in the active binding (host global, its legacy input, or shared global) defines it or defines the identical value. A project-local `wrapper:<command>` absent from every such user-global layer resolves as `reserveResolverTrust: project-UNCONFIRMED` (the machine-readable flag emitted by `scripts/resolve-agents-mode.py`, the executable reference in the source repository) and MUST NOT be launched until the user explicitly confirms it on first use. Record the approval durably by writing the approved value into an authorized user-global layer of that binding — that write is what flips subsequent resolutions to `reserveResolverTrust: user-global`. "Approved" wrapper anywhere in this pack's guidance means exactly this mechanism: defined or confirmed at a user-global layer, never a repo-supplied value alone.
- `externalPriorityProfiles` stores the ordered provider lists for each named profile. The shipped profiles live in the structured block below.
- `externalOpinionCounts` stores how many distinct external opinions each lane should collect. Missing lane entries default to `1`.
- `externalCodexWorkdirMode` and `externalClaudeWorkdirMode` choose whether each production-provider external run starts in a fresh neutral empty directory or in the current project/worktree. The ordinary default is `neutral`.
- `externalModelMode` is the shared cross-provider model-selection policy. `runtime-default` must be resolved to the installed runtime's observed supported model/effort and passed as explicit launch flags before launch — it does NOT leave the provider on an ambient config default. `pinned-top-pro` starts on the strongest documented provider-native model/profile and does not authorize a retired-model fallback on usage-limit or quota exhaustion.
- The shipped `sol-latest-xhigh` and speed preset `sol-latest-high` select the newest admitted Sol that the selected external Codex host reports at that effort. If the host reports a newer same-effort Sol absent from the catalogue, selection is unresolved (`newer-model-not-admitted`), not an automatic predecessor launch. Resolve the profile against that host's complete `model/list` capture and pass the returned concrete flags. `default` inherits `externalModelMode`; a versioned profile keeps its exact model and effort. Max retains its separate approval.
- For the selected external Codex host only: `resolve-agents-mode.py --provider codex --resolve-external-codex-profile <profile> --host-model-list-json <capture> --json`. Pass the returned `providerFlags` as separate arguments to the selected CLI or SDK wrapper. Do not substitute a native host list, local model cache or an earlier account's capture.
- For internal Codex consultation, follow `Native Astra task-dependent route`: request the latest compatible Astra by default and use the selected host's current model/effort pairs, not a model ID copied from this guide or a CLI cache.
- Before Consultant transport, call `describe_ordinary_native_role_options` for `planning`, `review`, or `critical-design`, consciously choose an admissible model and effort informed by the task, genuine user controls and default suggestion, and pass both to `resolve_ordinary_native_dispatch` with a nonempty approved scope and rationale when deciding by task. This includes choosing the suggested `frontier-high` candidate, which is not a universal floor. Without an active unobserved preference, an omitted pair resolves to the default pair only if discovery returns an admissible `defaultInvocation`. A partial pair fails. When the requested model or reasoning effort differs from the effective recommendation, put the reason in the existing selection call's separate preference-deviation-reason argument. Keep the returned reason with the existing dispatch evidence; it grants no authority. The selector does not classify rationale; supported Astra Medium, High and Extra high are ordinary choices within already authorized scope and spending bounds; Max requires exact-attempt agreement. Internal/native consumes the generic skill-only invocation after excluding the orchestrator's actual model. External Codex converts `resolvedModel`/`resolvedEffort` directly to complete wrapper flags. External Claude uses the returned `modelTier` and effort without passing a Codex model token: an explicit admissible `externalClaudeProfile` wins, otherwise selected `frontier`/`high` maps to `sonnet-high`; a missing mapping is unavailable with no fallback. Kimi uses its fixed model with wrapper-owned configured session effort. Root checks the applicable genuine authorization at every managed external Codex/Claude/other admitted wrapper call after normalizing its actual tuple and route. The native selector and managed `provider_prompt.launch` share `model_routing/launch_policy.py`; `--user-approved-launch` is consumed before receipt/auth/prompt/process effects, not forwarded to providers. Root retains the genuine applicable authorization; roleless direct-user CLI compatibility is not a managed-adapter exemption. No Low or below-table-floor choice is admitted through another carrier. Optional `--astra-task-authorization-json` preserves legacy genuine task-scope evidence `{taskClass, scope, approvalReference, model}` when applicable; current bounds and revocation are caller-checked before each covered repeat. Honor the original exact model of a genuine grant, including a legacy grant with an omitted model. Such evidence does not select the default model or extend the grant to a successor. This evidence does not authorize Max or waive separate task, provider, subscription or spending consent. No new authority store is introduced.
- `reserve` is a symbolic supplemental read-only candidate that may appear only in advisory and review profile orders after primary `claude`/`codex`. It is independent of the primary `claude` candidate, not a scalar provider key, not a primary-provider retry, and not an implementation or editing fallback. The concrete resolver comes from `reserveResolver` and must be recorded in the execution artifact.
- Treat named fallback paths as alternate limit or budget pools only when runtime observation shows they exhaust independently. That is repo-local operator policy, not an official provider guarantee.
- Every provider-backed run MUST carry the resolved model/profile and effort as explicit launch flags in that invocation, even when they equal configured defaults; never rely on provider config defaults. Kimi is the narrow exception: its fixed child argv remains `acp`, while the wrapper records the resolved `--kimi-effort high|max` session configuration with empty launch flags after ACP readback. Resolve `runtime-default` to the installed runtime's observed supported model/effort before launch, or report the route unavailable if it cannot be made explicit. Record the exact flags or Kimi session configuration in the execution artifact.
- Kimi uses explicit wrapper execution for policy-admitted read-only exploration/research/planning/review and bounded-write engineering. On Windows the canonical wrapper resolves the fixed per-user executable afresh for each run; `ProcessRunnerV1` binds the executable it opens, accepts an absent optional caller binding, and supports a junction or file symlink whose final ordinary executable has a different name. Ordinary launch does not consult enrollment, a version/hash allowlist, a live manifest, high-water state, or offline admission policy. The enrollment-named maintenance commands are optional non-writing version/help diagnostics only. The wrapper invokes fixed `kimi-code/k3` text output under an OS-temp private run directory; omitting `--kimi-capabilities-file` keeps tools, Model Context Protocol servers, and subagents empty with permission `reject`, while a validated file may select read tools/servers for admitted read-only work. The wrapper exposes `--kimi-effort high|max` per run, defaults it to high, and requires ACP `thinking` readback before prompting; this records configured session effort, not actual server-side use attestation. It remains independently verified and nonauthorizing and never enters shipped `auto`. The configured model identifier is not independent server-side model attestation, and this contract does not promise compatibility with an arbitrary future breaking Kimi command-line interface change. A selected `cwd` is a requested working directory, not a sandbox. Grok remains an unavailable policy name in 1.x: do not launch or probe it.
- **Behavioral read-only boundary:** For `mutationClass: read-only`, read-only constrains the assigned work and expected operations, not the runtime effects of selected tools, Model Context Protocol servers, `cwd`, or permission. Those selections are caller-owned task inputs, not a sandbox or separate mutation authority. The caller is responsible for authorizing nonmutating operations and postchecking their results; write intent requires the existing `engineering` mutation class and external-worker mapping. Every external result remains nonauthorizing and independently verified.
- Explicit Kimi `engineering` is admitted only when existing task eligibility and the external-role taxonomy resolve the assigned profession to `external-worker`. A validated capability file may then select caller-scoped worker tools, including edit/write operations, for the selected cwd and artifact; mutation authority comes from the `engineering` mutation class plus that role mapping, never from the wrapper disposition alone. The integration owner independently verifies the result, and the external result remains nonauthorizing.
- The wrapper projects selected tools as an upper bound in a private regular `config.toml` without modifying the user source. Empty selection uses native allow-minus-deny composition. `subagents:[]` keeps both dispatch tools off; `subagents:["*"]` requires at least one explicitly selected `Agent`/`AgentSwarm` tool and permits only child types the active native profile already allows. Every other child list fails before launch with `E_KIMI_CHILD_SELECTION_UNSUPPORTED`; ON is permission intent, not a guarantee that any or all child types exist. An existing user `[tools]` table is copied byte-for-byte only when exact-token set comparison proves its nonempty enabled set is a subset of the caller projection and its disabled set is a superset of required denials; any broader, malformed, empty-enabled, pattern-incomparable, or extra-key policy fails with `E_KIMI_CAPABILITIES_CONFIG_CONFLICT` rather than overriding user policy.
- The root-authored `provider_prompt.py` remains the canonical implementation and provider transport-contract owner; prefer its working helper, or establish the same guarantees through declared owner-equivalent launch when defective. Its governance capsule is authored at `shared/external-prompt-governance.md` and projected into installed wrapper directories as `scripts/external-prompt-governance.md`; canonical and Claude-host projections must retain byte parity. Actual Kimi wrapper execution uses that transport and `ProcessRunnerV1` lifecycle. Declared owner-equivalent execution preserves the same creator-owned lifecycle guarantees under the existing contract; it introduces no new adapter spawn mechanism, smoke process or fallback.
- Automated Claude launches load only the user filesystem setting source (`--setting-sources user`) plus Claude Code's always-loaded managed tier; callers may not pass `--setting-sources` or `--settings`. Explicit `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, Amazon Bedrock, Google Vertex AI, and the existing subscription override are selected and conflict-checked before any settings lookup, so they do not require `HOME` or `CLAUDE_CONFIG_DIR`. A supplied `CLAUDE_CONFIG_DIR` is validated only when the transport actually forwards or inspects it. With no explicit mode, the transport inspects only the exact bounded, structurally parsed, no-follow user `settings.json` selected by a validated `CLAUDE_CONFIG_DIR`, Windows `USERPROFILE`, or POSIX `HOME`; any `apiKeyHelper` key is refused as `E_EXTERNAL_PROVIDER_API_KEY_HELPER_UNSUPPORTED` before prompt capture or provider lookup and is never executed or interposed. Project/local settings and every managed delivery channel (file, registry, mobile device management, or server) remain non-authorizing in 1.x.
- The complete 33-role external provenance mapping is owned by `shared/external-role-taxonomy.v1.json` and projected beside installed wrappers. Runtime provenance loads only that structured taxonomy after its exact bytes match the generated SHA-256 digest literal; even roleless launches attest the snapshot. Any explicitly assigned role whose taxonomy disposition is `none` fails as `E_EXTERNAL_PROVENANCE_ROLE_UNSUPPORTED` before authentication, prompt capture, provider lookup, ledger mutation, or launch; only an omitted role produces `none/none`. Build-time projection validation extracts the digest literal from Python syntax without executing the runtime, and never imports the native-role resolver or derives external eligibility from the smaller native ranking manifest. Amazon Bedrock and Google Vertex AI launches retain only their selected mode's validated control variables and secret values, so file/profile-backed credentials keep working without cross-mode environment leakage.
- `externalClaudeProfile` is Codex-line only and selects or overrides the Claude CLI execution profile when `externalProvider` resolves to Claude. Supported values: `sonnet-high` (`--model sonnet --effort high`), `opus-xhigh` (`--model opus --effort xhigh`, the shipped default), `opus-max` (`--model opus --effort max`, max-depth escalation at caller discretion for especially hard tasks), and `fable-xhigh` (`--model fable --effort xhigh`, the current Claude flagship-family best-effort tier — the `fable` flagship alias as of 2026-07, recorded from the installed model list, not a verified capability ranking). For Consultant routing this is an explicit provider-specific override only after the ordinary task/profile admission above; absent that override, a selected `frontier-high` candidate maps to `sonnet-high`.
- The preference flags are independent.
- Any write to this file must preserve unknown keys and the other known keys.
- Routing reads normalize effective values in memory through the existing per-key resolver. Valid sparse, comment-free, or older-layout overlays and ad-hoc local overrides require no config mutation; persist canonical formatting only for a separately authorized normalization.
- During authorized installer normalization, write only the canonical `.yaml` file in the same scope. Keep each key on its own line and add an inline YAML comment that enumerates the allowed values for that key.
- A Second Opinion toggle writes only the local `consultantMode` key. If the canonical local file is absent, create a one-key override. Keep other local fields (including unknown keys) unchanged, leave inherited keys inherited, and read back the effective mode through the per-key resolver. Do not copy a lower layer, add other defaults, or rewrite legacy or global files.
- Authorized installer normalization is separate. Only an explicitly authorized installer or full-configuration normalization may fill missing canonical keys with defaults, migrate retired keys, refresh inline comments and shipped profile/count blocks, or restore canonical key order. A sparse toggle or status request is not that authorization.

## Routing model

- `$external-worker` and `$external-reviewer` are bidirectional external adapters, not new narrow professions.
- `externalProvider: auto` resolves by lane type through the active production profile and opinion-count policy below instead of by host-pack identity.
- When the resolved provider is Codex, honor `externalCodexWorkdirMode`; when it is Claude, honor `externalClaudeWorkdirMode`.
- Explicit user or Lead override may choose Kimi only for a policy-admitted read-only task or mapped `external-worker` engineering task; capability selection is caller-explicit, independently verified, and nonauthorizing. Grok remains unavailable and must not be launched or probed in 1.x.
- Only an explicit provider selection can request a self-provider override on the active host. Ordinary `auto` must not silently self-bounce into the current host line's own provider (the host-line-relative self-bounce rule).
- The shipped `sol-latest-xhigh` and speed preset `sol-latest-high` select the newest admitted Sol that the selected external Codex host reports at that effort. If the host reports a newer same-effort Sol absent from the catalogue, selection is unresolved (`newer-model-not-admitted`), not an automatic predecessor launch. Resolve the profile against that host's complete `model/list` capture and pass the returned concrete flags. `default` inherits `externalModelMode`; a versioned profile keeps its exact model and effort. Max retains its separate approval.
- `externalModelMode: pinned-top-pro` uses the same `sol-latest-xhigh` resolution for Codex and `opus-max` for primary Claude. Retired-model fallback is not admitted; `reserve` remains a separate advisory/review candidate.
- Codex selection uses the Luna, Terra, Sol and Astra families admitted by the role policy for the observed host and effort. An older model can remain supported. Preserve user configuration and report a retired profile rather than silently substituting another model. Current role/task membership, host capability and launch approvals still apply. Apply the shared Task-first dispatch economics owner: Sol High for ordinary coding, Luna Extra high for eligible bounded mechanics, Terra High as a task-fit candidate, and Astra High/Extra high directly for admitted scientific formulation, complex audit, architecture or security. Current exact profile membership and host controls determine availability, not a model name alone. Supported Astra Medium, High and Extra high require no separate model-choice agreement within authorized task and spending bounds; Max remains exact-attempt approved. Separate launch, spending, provider and parent permissions still bind. Preserve genuine user controls and migrate only positively identified old-generation factory controls with noncontrol bytes unchanged.
- Treat `reserve` differently from primary production providers: it is a supplemental advisory/review candidate only. It never grants permission to run implementation, worker-side execution, or editing work through the resolved transport.
- `reserve` is considered only when an advisory or review profile order reaches it after primary `claude`/`codex`; it does not skip earlier primary profile candidates.
- When an advisory or review route resolves to `reserve`, bind it through `reserveResolver`. `claude-sonnet` means the approved Sonnet-style read-only reserve path; `claude-wrapper` means the approved installed `invoke-claude-api` wrapper; `wrapper:<command>` means a PATH-resolved command or repo-relative wrapper path, subject to the layer-provenance trust gate above (a `project-UNCONFIRMED` value must not be launched before first-use user confirmation); `disabled` strips or ignores `reserve`. If the chosen resolver is unavailable, disclose that as a dependency/config failure.
- If the plain Claude CLI path is selected and fails, do not silently convert that same primary `claude` run to the wrapper. Advisory/review lanes may later collect `reserve` as a separate profile candidate when enabled; worker or mutating routes must report Claude unavailable or reroute honestly.
- Use `invoke-claude-api.py` from PowerShell or `invoke-claude-api.sh` from Bash or Git Bash only at the approved installed wrapper location for a resolved `reserve` advisory/review candidate. Set `CLAUDE_BIN` explicitly when the active shell PATH differs from the PowerShell PATH.
- On Windows, a native Codex or Claude executable needs an accepted parser-family declaration from the trusted installed integration or explicit operator composition. For native Codex, the shared prompt owner supplies its Source-owned `msvcrt-v1/wide-utf16-v1/msvcrt-v1` declaration when the caller omits one, including through the ordinary thin wrapper. This installed-integration operating premise is supported by Codex rust-v0.162.0-alpha.17.2 and Rust 1.95.0 parser sources; it is not installed-build or observed-child-argument attestation. An explicit declaration is never replaced by the default. The runner binds the declaration to the acquired executable and exact arguments before prompt consumption; missing or incompatible declarations fail that action with a typed parser error. Parser compatibility is not inferred from executable name or path. A Python composition caller can supply the accepted declaration to `launch`; report the actual execution path and declaration basis. Do not retry a separately host-refused action through another shell, provider, or API. Kimi's fixed route and supported POSIX execution keep their own contracts.
- Every substantive external provider task normally uses an approved thin wrapper, `invoke-<provider>-prompt`; a defective helper permits only declared owner-equivalent execution under the shared assistance contract with the same actual execution guarantees. The legacy CLI wrapper owns file/stdin prompt delivery, capsule inclusion, capture lifecycle, the strict V2 parser, the full external-nonauthorizing tuple, untrusted/potentially-sensitive resultText, and the terminal oracle; unvalidated raw CLI, transport-neutral, inline, and caller-sidecar prompt chains are unsupported; a declared manual equivalent must establish every admitted launch/terminal guarantee and cannot impersonate wrapper execution.
- For Kimi, prefer the working `invoke-kimi-prompt` launch helper, which owns provider argument construction for actual wrapper execution. If it is defective, declared owner-equivalent launch under the shared assistance contract must establish the same admitted provider protocol, exact fixed `kimi-code/k3` model, authentication/capability controls, unchanged file/stdin prompt and governance inputs, output/resource bounds, timeout/cancellation and real terminal oracle. Manual execution uses actual manual provenance, never a reserved wrapper frame. Direct `kimi`/`kimi.exe` invocation is permitted only when those guarantees are established; task prompts in argv (`kimi --prompt`) and independently invented `--auto` controls remain prohibited.
- For Codex hooks only, follow the Codex hook procedure in `operating-model.md` after interactive Trust. Prove runnable trust for the selected hook target with the installed `check-hook-health.py` helper in `--codex-trust-mode require` mode. It reconciles each current owned registration one-to-one with Codex `hooks/list`; `untrusted`, `modified`, missing, duplicate, malformed, or unavailable host state fails. The production installer uses `report` only for identities created or replaced by that same transaction and prints `PENDING_MANUAL_TRUST` until the interactive action is complete.
- For wide release or parity audits, split the admitted scope by repo, file set, or lane instead of launching one mega neutral-dir prompt across the whole pack family.
- When the resolved provider is Claude and `externalClaudeProfile` is present, honor that profile instead of the shared model policy after confirming it is admissible for the Consultant task when Consultant routing applies.
- Provider-backed consultant execution in `external` mode plus `$external-worker` and `$external-reviewer` must use direct external launch from the orchestrating runtime or an approved transport wrapper script. Do not proxy them through an internal agent/helper/subagent host.
- A spawned internal subagent is still an internal execution path even if the prompt assigns it an external-provider label. That shape does not satisfy `$external-worker` or `$external-reviewer`.
- The external adapter may be selected by the preference flags or by explicit user / lead override.
- `parallelMode` is the general orchestrator rule for whether independent helper lanes should be parallelized by judgment at all; external adapter fan-out is one overlay on top of that rule.
- Multiple external adapters may run in parallel when their scopes are independent, `parallelMode` permits ordinary parallel fan-out, and the selected provider runtimes support concurrent non-interactive execution.
- Do not cap that fan-out at one instance per helper or provider: the same external helper and the same resolved provider may be launched multiple times concurrently when each run owns a different admitted artifact or disjoint slice.
- `externalOpinionCounts` governs distinct-provider opinions for one lane; it does not replace the general `parallelMode` rule or forbid brigade-style reuse of the same provider across different independent lanes or slices.
- If the active priority profile requests multiple opinions for a lane, collect them fail-closed: partial collection is evidence, not success, and the lane stays blocked until the requested opinion count is satisfied.
- If internal native slot limits would otherwise block more independent eligible lanes, prefer available external adapters instead of silently serializing or dropping those lanes.
- When multiple independent external lanes should launch together, prefer the pack-local `external-brigade` surface so the lead records one bounded brigade plan instead of scattering ad hoc parallel helper launches.

## Prompt-content contract

For source Codex review or resume on Windows, `--staged-launch` precedes
`--launch-action`. Bind each procedure to the approved project route before
echoing the frame. Send the JSON task after the final echo. Require the same
hook trust, launch policy, terminal receipt and independent acceptance.
The option has no publication route.

For a file-based external Command-Line Interface (CLI) handoff, supply all required governance through the prompt file. Before launch it must:

- Remain a raw, caller-authored handoff. The provider-neutral `provider_prompt.py::launch` wrapper seam snapshots and prefixes the installed `scripts/external-prompt-governance.md` projection in memory; its sole authored source is `shared/external-prompt-governance.md`. Role and provider documents must reference this seam and must not copy its policy text. Prefer the working approved thin `invoke-<provider>-prompt` wrapper for substantive provider tasks. If it is defective, declared owner-equivalent launch must preserve the same snapshot and inclusion of the canonical governance projection and unchanged handoff, alongside every admitted prompt/authentication/capability/process/output/terminal guarantee; unvalidated raw provider Command-Line Interface (CLI) prompt routes remain unsupported. Record actual manual provenance without impersonating the wrapper.
- Include the complete handoff template verbatim from the owning `subagent-contracts.md`, including its mandatory pre-dispatch fill rule and defect-class completeness trigger; this contract cites that owner and does not reproduce its field list.
- State the assigned role's gate vocabulary and one-artifact requirement.
- Include a provenance-header echo instruction using this contract's header fields.
- Include the evidence-citation discipline verbatim from the owning `Evidence discipline:` handoff field; this contract does not create a second copy.
- For an adversarial review strategy, carry the reviewable artifact and review scope together with original admission and genuine user amendments, accepted contracts/owner claims and their immutable revision, protected surfaces, named guard and required implementation evidence through the existing complete handoff's `Approved inputs`. Keep accepted contract-bearing artifacts unchanged; do not remove governing inputs or reconstruct authority from the builder's artifact. Exclude unaccepted builder persuasion/self-review and prior reviewer verdicts to avoid anchoring. When no upstream claim set exists, use accepted criteria instead of inventing claims. Retain the required remainder with Root as owner and its next action; the assigned review slice does not narrow the original outcome. Separately admitted blind artifact-only exploration is advisory and cannot replace the contract-aware gate.

## Run-completion oracle

- Every provider launch requires a caller-declared absolute `--terminal-receipt <path>`. The wrapper exclusively reserves that caller-owned path before provider, private-capture, or ledger side effects; the caller owns its retention and deletion. On the legacy CLI route, after process settlement and secure capture cleanup, the wrapper builds one Version 2 (V2) envelope, safety-scans the complete serialized line for every provider, durably commits and exactly reads back the receipt, writes and flushes the identical line to standard output exactly once, then appends the optional path-free terminal ledger event. A finding on selected public text or the complete outgoing envelope, invalid context/provenance, or unavailable/failed checks withholds child text and produces a visible nonzero failure; a minimal replacement is committed only when the same complete actual-line checks succeed. Publication admission covers the complete eligible selected text and the exact whole serialized envelope, including every emitted dynamic field, with unchanged credential/path detectors, actual output context and validated provenance. Sensitivity confined to existing controlled non-consumer private transport is not an independent publication veto ONLY when eligible selection, unchanged completion criteria, all selected/envelope checks and complete bounded private custody pass. This is an explicit operational migration, not a privacy/publication exception or private retention/export grant. Preserve genuine execution, cancellation, timeout, overflow, capture/mismatch, parse/size/empty, native terminal, anchored GATE and cleanup failures as visible nonzero/non-PASS; safe text cannot override them. Codex completion additionally requires a coherent successfully completed native turn and eligible final agent text from the same complete newline-delimited JSON (JSONL) parse; missing, failed, interrupted or contradictory completion and top-level fatal errors remain nonclean. Only for Codex with validated native completion, stderr ERROR markers remain exact positive counts and visible adverse diagnostic health rather than an independent task-completion veto. Item-level warnings and operation outcomes retain their distinct meanings; completion does not prove a required operation succeeded or recovered. Claude/Kimi and other provider selectors, marker vetoes and defaults remain unchanged. The existing scanned note and primaryOutcome.note may report producer-owned emitted observations for parse/turn state, operation-record and unknown-record counts, classification quality, diagnostics and materialization, without raw payloads or native identifiers. Preserve truthful available facts; never substitute zeroes for unavailable observations. Such note formatting and ancillary classification are optional diagnostics under the existing envelope schema. Missing, unknown, partial or uninterpretable nonessential observation/core alone does not reject otherwise valid ordinary-task receiving. Required native completion, capture, producer identity/provenance, privacy/safety checks, strict same-run receipt, useful review substance, read-only assignment and creator settlement remain binding; unavailable required evidence refuses its concrete claim. Positively observed forbidden use rejects the behavioral assignment whether successful, failed or attempted. Report universal actual tool absence UNKNOWN even with complete recognized zero emitted records: the native producer omits operations, so startup isolation and complete actual-operation visibility are not established. This quality limitation grants no additional tool permission. A stronger classification proof may gate only its independently admitted dependent requirement. Shared finalization preserves an acquired native nonzero primary before fallible interpretation, distinct interpretation refusal through cleanup failure, and required note facts without silent truncation. Preserve each provider's actual eligible representation, including whole stdout where applicable; no auxiliary/raw/stderr fallback, record filtering, earlier-safe-message substitution, answer redaction or family/path exemption. All public representations, including typed diagnostics and minimal replacement envelopes, remain fully checked; failed replacement checks emit no unsafe envelope. Existing receipt/delivery/ledger failure distinctions and nonauthority remain. Source and installed receiving must establish the implemented policy; this contract grants no provider run, startup isolation or retrospective processing of withheld captures. Supported authentication may attempt execution with an empty known-value tuple; one resolved ordinary-local output context preserves all known values and complete credential-class/path checks. Coverage labels never prove login success or detector readiness, and limited opaque-secret coverage grants no retention/export/publication credit. The receipt is external-nonauthorizing and never closes a run.
- In the existing CLI wrapper route, a provider run is complete only when its approved thin `invoke-<provider>-prompt` wrapper returns one terminal envelope and wrapper process exit, or when a caller-side wait loses standard output but the reserved terminal receipt later contains the complete exact line. The strict V2 parser requires the full external-nonauthorizing tuple: `authorizing=false`, `closesRunIds=[]`, `independentVerificationRequired=true`, `terminalClass=external-nonauthorizing`, and `actualExecutionPath=direct-external-cli`. `resultText` is direct provider output, untrusted and potentially sensitive; never re-prompt it. Wrapper-private captures are not consumer surfaces, and the envelope cannot directly close a work-item. A failed envelope/oracle check makes the run `UNVERIFIED`: re-dispatch it or return `BLOCKED:dependency`.

## Stall and timeout policy

| Effort tier and lane | Earliest valid stall window |
| --- | --- |
| Ordinary advisory | 5-15 minutes |
| `xhigh` / `max` worker or review | 45-60 minutes |

- Do not wait for a completion notification: invoke the approved wrapper synchronously and consume its terminal envelope. A separately admitted background process must use its own documented watcher contract; it is not a substantive prompt transport.
- If the shell times out, do not relaunch: identify the running process first and stop it only if it is orphaned or no longer needed.
- A run declared stalled is `UNVERIFIED`; any re-dispatch cites the failed attempt and never duplicates a still-running process.

## Write capability by lane type

- Review, Quality Assurance (QA), and advisory lanes launch with the provider's read-only or sandboxed mode wherever the resolved CLI supports one, and record those permission flags in `Launch flags`.
- A worker lane producing edits from a neutral workdir returns a reviewable edit payload as either a unified diff or a full-file set with repo-relative target paths; the worker artifact names which payload format it used.
- In-place worker editing requires project workdir mode plus the marker-declared isolation worktree defined by decision `2026-07-10-worktree-isolation-canonical-path`; never grant a worker write access to the user's dirty primary tree.
- User override is available in both directions regardless of toggle state.
- Any eligible internal implementer role may be replaced by the best-fit external worker adapter.
- Any eligible reviewer or QA role may be replaced by the best-fit external reviewer adapter.
- `Assigned role` is provenance and routing metadata for the internal role being replaced. It does not narrow the universality of the external adapter.
- QA belongs on the reviewer side.

### `externalPriorityProfiles`

| Profile | Lane | Priority |
| --- | --- | --- |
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

### `externalOpinionCounts`

| Lane value | Meaning |
| --- | --- |
| omitted or `1` | Single external opinion |
| `2+` | Collect that many distinct external opinions, fail closed if the active profile and available providers cannot satisfy the count |

Rules:

- These counts apply to one lane's opinion requirement, not to general external concurrency.
- The lead may still run multiple same-provider helper instances in parallel for different disjoint brigade items even when the opinion count for each lane is `1`.

## Role behavior

- `$consultant` stays advisory-only and continues to use the `consultantMode` field.
- `$external-worker` covers the full worker-side lane.
- `$external-reviewer` covers review and QA on the reviewer side.
- If the external CLI is unavailable for either external role, report that role unavailable; do not silently substitute an internal specialist.
- There is no internal fallback inside the external role itself.

## Eligibility gate

Resolve external dispatch in this order: `role eligibility -> provider selection -> CLI availability`.

| Requested role family | External path | Required result |
| --- | --- | --- |
| Advisory second opinion | `$consultant` | Advisory-only. Never becomes a worker or review lane. |
| Eligible worker-side role | `$external-worker` | Valid only after routing has already classified the work as non-owner, non-review work. This includes research, design, planning, scientist or constraint, implementation, and repository-hygiene roles. |
| Eligible review or QA-side role | `$external-reviewer` | Valid only after routing has already classified the work as review or QA. |
| Roles mapped to `none` by `external-role-taxonomy.v1.json` | unsupported | Fail fast before provider resolution. The current mapping includes `$product-manager`, `$lead`, `$knowledge-archivist`, `$external-worker`, and `$external-reviewer`; the taxonomy, not this example list, owns policy. |

Rules:

- An explicit request for `external` does not create a new adapter type.
- Unsupported external role requests must stop with an unsupported-route explanation and an honest reroute suggestion instead of probing provider availability as if a missing adapter might exist.
- Worker-side specialist lanes such as `analyst`, `architect`, `planner`, `algorithm-scientist`, `computational-scientist`, `security-engineer`, `performance-engineer`, and `reliability-engineer` remain eligible for `$external-worker` when routing selects external substitution. Do not remap `$knowledge-archivist`; its current taxonomy disposition is `none`.
- Before honoring `reserve`, classify the selected lane name. Only `advisory.*` and `review.*` profile lanes may retain `reserve`; worker, implementation, repository-hygiene, installer, publication, or other lanes must strip or ignore it.

## Shared lane-priority matrix

| Lane | Priority |
| --- | --- |
| `advisory.repo-understanding` | `claude > codex > reserve` |
| `advisory.design-adr` | `claude > codex > reserve` |
| `design.ui-ux-structure` | `codex > claude` |
| `worker.reasoning-constraints` | `claude > codex` |
| `worker.default-implementation` | `codex > claude` |
| `worker.systems-performance-implementation` | `claude > codex` |
| `worker.ui-implementation` | `claude > codex` |
| `worker.visual-graphics-visualization` | `claude > codex` |
| `review.pre-pr` | `claude > codex > reserve` |
| `review.security` | `claude > codex > reserve` |
| `review.performance-architecture` | `codex > claude > reserve` |
| `review.ui-visual-correctness` | `codex > claude > reserve` |

Rules:

- `auto` resolves against this matrix, not against the host-pack name.
- This matrix follows the `full-v2-hard-r2` release-backed `12 + 1` routing read. The `L00 owner/control` line is not encoded here because owner roles have no generic external adapter. Currency: `ASSUMPTION (UNVERIFIED — lane priorities carried over from the gpt-5.5/opus-4.7 release, pending re-benchmark)`; the benchmarked models are retired and the lane orders have not been re-validated on the current families.
- Model-family migration invalidates routing evidence (standing rule): whenever a migration of `externalCodexProfile` or `externalClaudeProfile` retires, renames, or replaces the model family behind any routed lane, the routing-evidence `PASS` is invalidated in the same change — the shipped lane priorities become `ASSUMPTION (UNVERIFIED)`, carried over from the last benchmarked release, until the routing evidence is re-benchmarked or explicitly re-affirmed on the current model families. This is the routing-evidence form of the material-upstream-revision rule: a materially revised accepted upstream artifact marks its dependent downstream artifacts for re-review.
- Repo-local heuristics may refine the lane choice, but they must not invent a different provider universe.
- Ordinary `auto` must not resolve to the same provider as the current host line.

## Provenance header

For the explicit Codex SDK review exception, record `direct-external-sdk` and
selected/observed SDK configuration separately; do not manufacture `Launch flags`.
The CLI examples below continue to apply to legacy routes.

Every external or consultant memo/report should record one explicit execution record with these separate fields:

- `Execution role: <consultant | external-worker | external-reviewer>`
- `Assigned / replaced internal role: <eligible internal role label | none>`
- `Requested provider: <internal | codex | claude | kimi | grok>`
- `Resolved provider: <Codex CLI | Claude CLI | Kimi Code | none>`
- `Requested consultant mode: <external | internal | disabled>` when consultant routing is relevant; otherwise `not-applicable`
- `Actual execution path: <internal consultant | external CLI (Codex CLI) | external CLI (Claude CLI) | canonical Kimi wrapper | role unavailable>`
- `Model / profile used: <actual profile or model when known | runtime default | unspecified by runtime>`
- `Launch flags: <exact argv model / effort / sandbox flags>`
- `Run record: <started and finished timestamps or duration; wrapper exit; terminal ledger runId when tracked>`
- `Deviation reason: <none | external unavailable: [reason] | explicit override>`

Rules:

- Kimi may be selected only for policy-admitted read-only exploration/research/planning/review or mapped `external-worker` engineering with the exact canonical fixed `kimi-code/k3` model, normally through its working wrapper or declared owner-equivalent launch preserving all admitted guarantees when defective. Omission of the capability file keeps the prior no-tools/no-servers/no-subagents `reject` behavior; a validated file may select admitted read tools/servers or scoped worker tools. Every result remains nonauthorizing and independently verified. Kimi never enters `auto`. Grok remains unavailable and must never be selected, executed, or recorded as a realized provider in 1.x.
- Before declaring a route unavailable, run `command -v` or `Get-Command` for the resolved CLI in the current session and record the availability-probe output in the execution artifact; a route change requires the probe result plus a populated `Deviation reason`. A missing approved prompt wrapper is a direct dependency failure; an older failed run does not prove the CLI is unavailable.
- Keep `Execution role` and `Assigned / replaced internal role` on separate lines. Do not merge them into one ambiguous label.
- `Requested provider: internal` means no explicit external provider was requested by the caller and routing/default resolution picked the provider. It must not be rendered as `auto` in the artifact.
- `internal consultant` is valid only for the consultant role when `consultantMode: internal`.
- Provider-backed consultant execution in `external` mode plus `$external-worker` and `$external-reviewer` must show a direct external transport path. An internal agent/helper/subagent host means the route failed the contract and must be reported as disabled or rerouted.
- This legacy prompt-wrapper worker route remains CLI or disabled. Separately selected SDK Worker and Reviewer routes follow the provider-specific admission and receiving described above and in the source repository's `docs/sdk-execution.md`. They do not imply an internal relay, fallback, new grant, or native qualification.
- `Actual execution path: internal subagent (provider-labeled)` is always invalid for external adapter roles and must be treated as a routing violation, not as partial success.
- If a run is blocked because the provider is unavailable, report that explicitly and let the orchestrator reroute.

## Terms and Abbreviations

- `SDK`: Software Development Kit; an explicitly selected transport, not a new policy owner.
- `Host`: existing invoking orchestration session that retains authorization.
- `V3` / `V2`: version-three SDK / version-two legacy CLI provider-result envelopes.
- `API`: Application Programming Interface; no new billing route is selected by the SDK opt-in.

- `agents-mode`: Orchestrarium operator configuration overlay for delegation, external provider routing, MCP use, and parallelism.
- `reserve`: symbolic supplemental read-only candidate for advisory/review lanes only; it is separate from primary providers and not valid for worker or mutating routes.
- `reserveResolver`: scalar `agents-mode` key that binds symbolic `reserve` to a concrete read-only resolver such as `claude-sonnet`, `claude-wrapper`, or `wrapper:<command>`.
- `CLI`: Command-Line Interface; a provider or tool invoked from a shell.
- `L00`: owner/control routing line in the release-backed `12 + 1` read; it is documented evidence but not an external provider profile lane.
- `MCP`: Model Context Protocol; protocol for exposing tools and resources to agent runtimes.
- `QA`: Quality Assurance; verification work for tests, regressions, and acceptance criteria.
- `12 + 1`: twelve external routing lines plus one owner/control line from the release-backed RF12 interpretation.
- `stdin`: standard input stream for a process.
- `terminal receipt`: mandatory caller-owned durable result file; the legacy CLI route emits V2, while the explicit SDK route uses its separate V3 receiving/commit ordering.

Public launchers retain their selected lexical script argument before importing P and pass the call-local `runtime_namespace` through `launch`/`kimi_main` to the shared rule. P correlates the actual runtime participant with that selected namespace. Direct P library calls without a launcher use the selected P module origin, never process argv0 or cwd. There is no provider/user namespace flag, search or physical-parent fallback; genuine task authority, package/native currentness and one-attempt user receiving remain separate.

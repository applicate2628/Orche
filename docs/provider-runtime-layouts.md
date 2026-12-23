# Provider Runtime Layouts

This document records the installed runtime layout for the provider lines used by Orche today, including provider source trees that already exist in the monorepo. It is an install/runtime reference, not a source-layout reference.

## Installed Python role selection

From the project root, import `<project>/.agents/skills/lead/scripts/resolve-agents-mode.py` for a project installation, or `<home>/.agents/skills/lead/scripts/resolve-agents-mode.py` for a global installation (`HOME` on POSIX, `USERPROFILE` on Windows). Call `describe_ordinary_native_role_options(role, task_class, host_observation)` without `repo_root` (that argument selects a source tree). Pass the host's actual `explicitModelControl` and `explicitReasoningEffortControl` flags, `reportedAgentTypes` when available, and `reportedModelEfforts` mapping each model ID to its reported efforts. Do not invent pairs or combine that map with flat inventories.

For source-mode calls, supply the selected source root explicitly (`repo_root` for Python or `--repo-root` on the command line). The stock CLI also recognizes its canonical script when launched from the root of its Git checkout; use an explicit root for source archives or other working directories. The installed entry point does not discover a source tree when the selected installation is unavailable.

Pass the returned selection itself to the same module's `resolve_ordinary_native_dispatch`, not a serialized copy. The selected installation supplies the manifest, native roles and `default` carrier, including for skill-only professions. A missing or ambiguous layout, changed inputs or conflicting controls cannot authorize a fallback. Neither call launches a model.

## Codex native mechanical roles

Codex installs the exact role set in the validated Native role manifest as create-only TOML payloads under the target `.codex/agents/` directory and registers each manifest name under `[agents.<name>]` in `.codex/config.toml`; `mechanical-scout` and `mechanical-worker` are the two Luna members. The factory name, description and `agents/<relativePath>` mapping come from the validated Source TOML; compatible user descriptions and extra native registration settings are preserved. The factory `default` role does not pin a model or effort. Ordinary named/skill-only selection uses `describe_ordinary_native_role_options` then `resolve_ordinary_native_dispatch`. Native policy uses the capability tier `mechanical` and the default `luna-xhigh` profile, with explicit compatible `luna-high` retained; `micro-low`, `fast-medium`, and `fast-high` are removed historical names, not aliases. The verified policy's current `luna-xhigh` binding requires exact `gpt-6-luna` with `xhigh` as the named-corridor default; supported model-local effort names do not widen its profile. The profile carries model and reasoning effort only. It does not select execution speed, `RoleDispatchPolicyV1` emits no requested-speed or service-tier field, and Luna callers retain standard service without fast, priority, or ultrafast injection. Its shared eligibility is native policy rather than an agents-mode model option. `RoleDispatchPolicyV1` is resolved only when considering `mechanical-scout` or `mechanical-worker` and accepts no host/provider result or result file: enabled plus a valid exact plan is `native-required`, while disabled is `E_NATIVE_V2_DISABLED`. Luna has zero decision authority; the caller owns exact tools, root, plan/facts oracle, and the worker's one existing-file exact patch with pre/post hashes and an executable exact-root/no-follow preflight. No external, Terra, Sol, runtime-default, or other fallback is permitted; host rejection is nonauthorizing `E_LUNA_UNAVAILABLE`. A Codex reinstall may replace the prior stock policy and its exactly matching stock manifest only as one rollback-safe pair; either customized file or any one-byte drift fails before target mutation, and native role TOMLs plus config mappings remain unchanged.

Repository policy tests use inline requests and consume no tracked provider-result or runtime-result fixture. `scripts/validate-slice-a-detached.py` applies only the explicitly admitted overlay to one real detached candidate worktree, supervises every focused child, settles worktree cleanup, and only then publishes an always-nonauthorizing bounded manifest. Attempt logs and receipts are local evidence only.

Production auto-routing in the root integration contract is limited to Codex plus Claude Code. Kimi Code is explicit-only through the canonical fixed `kimi-code/k3` wrapper for policy-admitted read-only exploration/research/planning/review or mapped `external-worker` engineering. Omitting the capability file keeps tools, Model Context Protocol servers, and subagents empty with permission `reject`; a validated file may select admitted read tools/servers or scoped worker tools. Every result remains independently verified and nonauthorizing. Capability-file reads compare descriptor and pathname metadata before and after acquisition and reject drift. Selected Model Context Protocol (MCP) environment and header values are private by default; the existing public environment controls `PATH`, `LANG`, `TIMEOUT` and headers `Accept-Language`, `X-Region`, `X-Timeout` retain their behavior. Structured authorization/cookie payloads, values carried by credential-named Model Context Protocol command options, and URL user-info, non-service path segments, fragments, and query values, including URLs in environment values and arguments, are also checked. Raw and JSON-escaped echoes cannot enter public results or receipts; public endpoint text and ordinary non-credential command arguments remain public controls. This does not read provider authentication storage or change tool permissions. Grok remains unavailable in 1.x. `resolve_external_dispatch` must not use either in `auto`.

Supported authentication transports may attempt a task without known exact credential values; selecting a mode proves neither login success nor detector availability. The provider-prompt owner resolves one ordinary-local output context, requires complete settled acquisition, and checks the selected public result with all known injected and selected private values, credential classes and machine paths. Bare credential assignments under the existing label family use colon or equals delimiters with line-local empty/null/template semantics. Quoted JSON labels retain JSON whitespace, multiline values and visible required-parse failures, including actual nested JSON strings. Unknown context, unavailable detectors, invalid decoding and incomplete acquisition withhold child text and remain visible failures. These checks provide limited coverage even when exact values are known: arbitrary opaque, refreshed or transformed secrets are not proved absent, and local output supplies no retention/export/publication credit.

Known injected and selected private values are checked unchanged in selected public text. For the final terminal envelope, the builder owns validated field provenance: caller/provider-derived data is checked recursively for exact known echoes, while proved fixed protocol values and capture metadata computed from actual runner observations receive contextual treatment only for that exact check. Generic credential checks visit the complete actual serialized result and all parsed/nested strings; only validated control slots interpret closed protocol tokens as control metadata. Machine-path checks inspect the entire actual public line and parsed/nested strings with no provenance exemption. Unknown fields or invalid source claims fail visibly. The actual checked line is committed/read back before identical stdout, and replacement lines receive the same checks. This distinction is not a minimum-secret-length exemption.

For command-line interface (CLI) transport, [`run_provider_process`](../scripts/provider_prompt.py) acquires raw stdout and stderr through the runner's [`BoundedMemoryCaptureSinkV1`](../scripts/process_supervision/process_runner.py). `materialize_terminal` selects the completed Codex assistant message or the other CLI provider's stdout as result text; private stderr contributes closed diagnostics and marker counts without becoming public result text. `finalize_reserved_run_once` checks the selected text, settles prompt-capture cleanup through `ReservedExternalRunV1.cleanup_once`, and checks the actual terminal line before `commit_reserved_terminal` commits and delivers it. A credential confined to discarded private transport therefore does not invalidate a safe selected result; cleanup failures remain visible. Software development kit (SDK) observations published to a caller are separate public representations: for example, [`CopilotExecutor._publish_observations`](../scripts/sdk_execution/copilot.py) checks the complete observation payloads and cumulative ordered content before invoking its record callback. The CLI selection rule does not exempt those published observations.

For a positively established pre-child setup failure, finalization scans explicit empty streams and preserves the stable setup-failure identifier. An attempted process with missing observations is an acquisition failure, never a pre-child failure. This does not waive scanner availability or permit unverified post-launch output; actual child/capture failures and cleanup uncertainty remain visible. Default and configured prompt captures share one creator-owned namespace: safe automatic roots and protected workspaces remain useful; unsafe or unestablished bindings fail before disk capture. Pending acquisition and interrupted promotion retain one cleanup owner, and native prompt/child handles close before capture removal. Windows prompt creation records its original native opening and file identity before verification or descriptor conversion. A positively stored descriptor becomes the sole close owner; its transferred raw alias is retired before descriptor closure. An unobserved conversion outcome retains its original association and nonclean settlement without guessing whether to close a native handle or descriptor. An interrupted close with unknown effect retains its original association and a nonclean cached result; its numeric handle is never retried as proved ownership. A bookkeeping interruption after positively observed closure retains the closed effect separately and never repeats the native close. Independently safe resources still close, the first interruption remains primary, and reserved-context exit always attempts receipt closure after capture settlement without replacing an earlier body failure.

Do not confuse these runtime surfaces with the monorepo authoring trees `src.codex/` and `adapters/claude/`.

Native role manifest version 2 retains exact factory hashes and adds `developerInstructionsSha256`, calculated from the exact UTF-8 parsed instruction string. Runtime settings are parsed from one captured snapshot and owned name/instructions are checked separately from model/effort policy. No setting allowlist or TOML rewrite is introduced. All 18 factory role TOMLs ship `[features] apps=false` and `plugins=false`; compatible user tuning remains supported, main-session settings stay unchanged, and these flags do not establish selective MCP-server startup isolation. V1 accepts exact stock bytes only; configured V1 inputs require the exact-stock manifest upgrade. The existing installer preserves compatible role and registration bytes, including user guidance and extra settings, and verifies them through the same transaction. A configured tuple is a candidate, not observed native execution; role-file sandbox, approval, provider and MCP settings cannot enlarge the parent scope. Missing target-host metadata stays unobserved. Use the existing public describe/resolve operation again at the last pre-launch check; serialized descriptions retain known carrier conflicts but do not carry a live filesystem binding.

Architecture note: on the Codex line, the installed `AGENTS.md` is intentionally the compact universal minimum. Detailed installed role contracts and runtime guidance belong in the installed `skills/<role>/SKILL.md` files; the Native role manifest binds exact factory provenance and the owned parsed instruction contract, while role TOMLs remain create-only, configuration-preserving targets without a general adoption/update/reclaim authority in 1.x. The installer appends missing manifest mappings without reserializing `.codex/config.toml`, preserves unrelated bytes and the thread limit, rejects same-name mapping collisions, and gives an absent config `multi_agent_v2 = true` plus all mappings. It accepts exactly five hash-pinned stock-role upgrades, while the frozen legacy `luna_mechanical` config/file pair is a separate bounded mapping migration; legacy fixture bytes remain historical migration inputs. Codex and Claude compose the installed Lead tree from the same authored
`src.codex/skills/lead/` source, but own independent outputs in
`.agents/skills/lead` and `.claude/skills/lead` respectively. Legacy shared
links are migration inputs. Codex hook inventory is mutable evidence outside the
skill tree and is authoritative only beside the final resolved ordinary
`hooks.json`. Shared and provider reference trees are source-maintainer canon,
not install payloads. Claude's `CLAUDE.md` stays short; its native agent
entrypoints keep provider-specific routing under `.claude/agents/`. The Lead
main-agent activates `/lead` with `initialPrompt`; other curated wrappers retain
dispatch authority without owning a second common role body.

Installer tree identity uses the versioned `orchestrarium.tree-manifest.sha256.v2` member manifest: relative paths retain their directory or file-content identity. New Lead receipts use `orchestrarium.canonical-lead-install.v2`; newly written non-Lead managed-member records contain complete members, while compatible legacy string entries remain preserved. When replacement relies on a legacy digest, that digest is a lookup key rather than structural ownership proof and requires an independently materialized factory witness; independently qualified Lead-v2 receipts or non-Lead member evidence do not require that legacy witness. The authenticated 1560 factory bridge is supported; other selected historical generations without a witness refuse with `E_LEGACY_TREE_WITNESS_UNAVAILABLE`, preserving that target. Existing 64-character backup names remain lookup-only and are checked against the selected source structure; new names use `tree-v2-`, and explicit strong adoption uses `tree-v2:<sha256>`. Rollback restores original receipt bytes. Native identity preservation depends on the selected recovery path; file reconstruction can restore bytes with a new identity. Downgrading requires a coherent older code/receipt pair; an old reader is not promised new receipt compatibility.

Read the tables with three layers in mind:

- `Official provider behavior` means the provider's own documented runtime surface or configuration model.
- `Orche runtime contract` means the install shape and conventions introduced by this repository.
- `Observed installed behavior` means the result verified in an installed target.

Do not collapse those layers into one claim. When a row is Orche-owned rather than provider-native, the notes call that out explicitly.

## Scope legend

| Scope | Meaning |
| --- | --- |
| `Global` | User-level installed runtime surface, usually under the provider's home directory |
| `Local` | Project-level installed runtime surface inside the current repository or target project |

## Codex

Both installer entrypoints use one canonical Lead receipt lifecycle for repository,
explicit-target and global materialization. The existing compact receipt binds the
actual final authored tree after verification and declared reclamation; it grants
no historical producer, signer, native hook trust or publication claim.

A supported predecessor transport generation is admitted through its scoped
receipt, complete authored tree, ordered manifest codec and matching ordinary
members. Its captured old digests drive the existing exact migration owner
for the selected client only. A Codex install does not update an unselected
Claude transport.

Current installed Claude transport selects the ledger writer, validator, lifecycle owner and schema from its same-scope canonical Lead tree. Historical peer ledger files can remain present but cannot shadow that owner. Missing or changed canonical scope refuses the operation; working-directory helpers supply no fallback. An absent unselected peer is not created; an unknown,
customized or unsupported unselected peer remains preserved and unclaimed, while
explicit unknown overwrite still refuses. Historical example hashes are not the
general ownership rule, and independently valid safe and frozen legacy routes keep
their controls.

File and tree replacements retain their actual beforeimages and register performed
effects with the existing transaction owner. Directory recovery stays in the same
actual parent and uses one atomic no-overwrite move capability. An unsupported
required move refuses that operation before live effects. Owned staging records
actual created identities and partial bytes separately from the desired source.
Enclosing moves relocate current child and recovery addresses while preserving
their original proof and logical restoration destinations.

Rollback checks physical membership, identities, bytes, untouched snapshot
witnesses and retained recovery before restoration. It reverses actual destructive
dependencies and consumes each owned image once. Commit settles an admitted child
migration before disposing its containing image; failed children protect both the
current file and prior recovery. A direct writer preserves an image needed by an
explicitly deferred migration until that migration's owner commits or rolls back.
Foreign drift blocks affected parent snapshots, preserves current state and reports
the original failure plus settlement evidence. Installer Python children retain
their verification and trust checks with bytecode writes disabled.

Snapshot backups bind their empty creator root before copying and record each
created member and partial write. Final observation verifies that composition;
unclaimed siblings remain preserved with visible recovery. Moving a prepared
object consumes its staging role and grants no cleanup authority over a later
occupant of the vacated name.

On the tested Windows NTFS target, cleanup verifies native identity, content and
complete link metadata through one object handle before disposition. Observation
can coexist with the declared creator; mutation and disposal retain restrictive
sharing. Tested Linux cleanup uses declared member checks, parent-relative native
operations and result verification. It does not provide atomic inode-conditioned
removal against an intentional same-user replacement in the final syscall
interval. Remote and long-path Windows variants have no new verification claim.

### Global

| Installed pack root | `~/.codex/` | Global Codex pack install target |
| Governance entrypoint | `~/.codex/AGENTS.md` | Installed Codex runtime entrypoint; intentionally the compact universal minimum rather than the full role/runtime manual |
| Skill tree | `$HOME/.agents/skills/<role>/SKILL.md` | Orche Codex runtime organizes each role as a skill directory |
| Legacy skill compatibility | `~/.codex/skills/<role>` | Global Codex installs preserve the `.codex/skills` root and unrelated entries, then project each absent Orche-owned name to the canonical `$HOME/.agents/skills/<role>` tree. An ordinary same-name tree or noncanonical absolute directory symlink/junction is retained and migrated only with repeatable `--migrate-legacy-skill <role>` authority. Link retention preserves the original object and raw target without traversing its referent; relative/broken/file links and occupied backup destinations remain collisions. Project installs remain `.agents`-only, and compatibility remains a separate post-commit transaction. |
| Design-panel binding | `$HOME/.agents/skills/design-panel/SKILL.md` + `agents/openai.yaml` | Independent multi-lane design generation on one pinned problem, converged through one mandatory synthesis; no panel-state validator is installed |
| Native roles | `~/.codex/agents/<role>.toml` | Absent roles are created and identical files are no-ops. Manifest v2 preserves compatible user runtime settings and descriptions byte-for-byte while binding owned profession instructions. Incompatible instructions, names, registration shapes or file types refuse without mutation; only explicitly pinned stock migrations may replace existing role payloads. The source manifest is not installed as an ownership receipt. |
| Validation script | `$HOME/.agents/skills/lead/scripts/validate-skill-pack.sh` | Same lead script tree as the repo source |
| Publication-safety scan | `$HOME/.agents/skills/lead/scripts/check-publication-safety.sh` | PowerShell runs the sibling `.py` entrypoint with Python |
| Global operator overlay | `~/.codex/.agents-mode.yaml` | Optional user preferences; omitted keys inherit. Global installs preserve explicit choices; project installs do not write this file. |

### Local

| Item | Path or shape | Notes |
| --- | --- | --- |
| Installed pack root | `<project>/.agents/skills/` | Role skills are copied here |
| Governance entrypoint | `<project>/AGENTS.md` | Codex pack section is merged into the project-root `AGENTS.md`; the installed Codex section stays intentionally compact and defers detailed installed role/runtime guidance to the skill tree |
| Skill tree | `<project>/.agents/skills/<role>/SKILL.md` | Mirrors the global `skills/` structure |
| Design-panel binding | `<project>/.agents/skills/design-panel/SKILL.md` + `agents/openai.yaml` | Project-level mirror of the global design-panel binding; no panel-state validator is installed |
| Native roles | `<project>/.codex/agents/<role>.toml` | Absent roles are created and identical files are no-ops. Manifest v2 preserves compatible user runtime settings and descriptions byte-for-byte while binding owned profession instructions. Incompatible instructions, names, registration shapes or file types refuse without mutation; only explicitly pinned stock migrations may replace existing role payloads. The source manifest is not installed as an ownership receipt. |
| Local config | `<project>/.agents/.agents-mode.yaml` | Optional user preferences; omitted keys inherit. Global installs preserve explicit choices; project installs do not write this file. |
| Validation script | `<project>/.agents/skills/lead/scripts/validate-skill-pack.sh` | Run from the target project root after install |
| Publication-safety scan | `<project>/.agents/skills/lead/scripts/check-publication-safety.sh` | PowerShell runs the sibling `.py` entrypoint with Python |

## Claude Code

### Global

| Item | Path or shape | Notes |
| --- | --- | --- |
| Global context file | `~/.claude/CLAUDE.md` | Official user-level Claude Code instruction file; intentionally short while detailed role behavior lives under `~/.claude/agents/`. Curated common role bodies are installed as ordinary copies in `~/.claude/skills/<role>/SKILL.md` from the shared authored catalog. `~/.claude/agents/lead.md` activates `/lead` through its main-agent `initialPrompt` and rejects stale dispatch; the other wrappers retain dispatch authority. |
| Global personal skills | `~/.claude/skills/<skill-name>/SKILL.md` | Official preferred user-level extension surface |
| Global personal subagents | `~/.claude/agents/*.md` | Official user-level custom subagent surface |
| Design-panel binding | `~/.claude/agents/contracts/design-panel.md` + `~/.claude/commands/agents-design-panel.md` | Independent multi-lane design generation on one pinned problem, converged through one mandatory synthesis; no panel-state validator is installed |
| Global legacy commands | `~/.claude/commands/*.md` | Still supported, but Claude docs now recommend skills as the preferred model |
| Global operator overlay | `~/.claude/.agents-mode.yaml` | Optional user preferences; omitted keys inherit. Global installs preserve explicit choices; project installs do not write this file. |

### Local

| Item | Path or shape | Notes |
| --- | --- | --- |
| Project context file | `<project>/.claude/CLAUDE.md` or `<project>/CLAUDE.md` | Official project-level Claude instruction entrypoints; keep the entrypoint short and the detailed role files under `.claude/agents/`. Curated common role bodies are installed as ordinary copies in `.claude/skills/<role>/SKILL.md` from the shared authored catalog. `.claude/agents/lead.md` activates `/lead` through its main-agent `initialPrompt` and rejects stale dispatch; the other wrappers retain dispatch authority. |
| Local personal override | `<project>/CLAUDE.local.md` | Official personal, uncommitted project override layer |
| Project skills | `<project>/.claude/skills/<skill-name>/SKILL.md` | Official preferred project-level extension surface |
| Project subagents | `<project>/.claude/agents/*.md` | Official project-level custom subagent surface |
| Design-panel binding | `<project>/.claude/agents/contracts/design-panel.md` + `<project>/.claude/commands/agents-design-panel.md` | Project-level mirror of the global design-panel binding; no panel-state validator is installed |
| Legacy commands | `<project>/.claude/commands/*.md` | Still work, but lose precedence to a skill with the same name |
| Orche shared governance copy | `<project>/.claude/AGENTS.md` | Repo-local overlay copied by Orche install scripts; not a Claude-native runtime requirement |
| Orche local config | `<project>/.claude/.agents-mode.yaml` | Optional user preferences; omitted keys inherit. Global installs preserve explicit choices; project installs do not write this file. |

## Quick comparison

| Provider | Global runtime root | Local runtime root | Native instruction entrypoint |
| --- | --- | --- | --- |
| Codex | `~/.codex/` | `<project>/.agents/` plus root `AGENTS.md` | `AGENTS.md` |
| Claude Code | `~/.claude/` | `<project>/.claude/` and optional root `CLAUDE.md` | `CLAUDE.md` |

## Sources

- Orche install and runtime contracts: `INSTALL.md`, `docs/agents-mode-reference.md`, `install.py`, `install.sh`, `src.codex/AGENTS.codex.md`, `src.codex/skills/consultant/SKILL.md`, `adapters/claude/CLAUDE.md`, `adapters/claude/agents/consultant.md`, `scripts/install-codex.py`, `scripts/install-codex.sh`, `scripts/install-claude.py`, `scripts/install-claude.sh`
- Claude Code documentation:
  - Memory and `CLAUDE.md` locations: <https://code.claude.com/docs/en/memory>
  - Skills and legacy commands: <https://code.claude.com/docs/en/slash-commands>
  - Subagents: <https://code.claude.com/docs/en/sub-agents>

## Terms and Abbreviations

- `AGENTS.md`: agent governance file used directly by Codex and installed as a shared-governance module for supported packs.
- `agents-mode`: Orche routing and operator overlay file for provider preferences and execution policy.
- `CLI`: Command-Line Interface, a terminal command surface for a provider runtime.
- `Codex`: OpenAI Codex runtime and production provider line.
- `Claude Code`: Anthropic's Claude runtime and production provider line.
- `extension`: provider-supported package directory that can bundle context, skills, agents, commands, or manifests.
- `local`: project-level install scope under a target repository.
- `MCP`: Model Context Protocol; a mechanism for exposing tool and resource servers to agent runtimes.
- `runtime root`: provider-facing directory where installed context, skills, agents, commands, or overlays live.

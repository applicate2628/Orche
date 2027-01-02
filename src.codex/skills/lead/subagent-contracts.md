# Subagent Contracts

Apply the shared **Assistance and owner-equivalent execution (binding)** contract. Working helpers remain preferred; a defective helper permits declared owner-equivalent execution with the same actual data, ownership, serialization, preimages, rollback, truthful provenance, independent readback and resource guarantees. No fabricated helper receipts or host-denial bypass.

Use these templates when the lead needs a crisp handoff or a gate checklist.

## Shared handoff template

```text
Role:
Goal:
Approved inputs:
- <accepted artifact or fact; for a file, its complete portable path relative to the concrete base directory identity declared in Scope>
- <accepted artifact or fact>
Allowed tools:
- <exact task-scoped tool or MCP identifier discovered immediately before this spawn, or none>
Scope:
- <allowed area>
Out of scope:
- <forbidden area>
Allowed change surface:
- <approved files, modules, or seams>
Must-not-break surfaces:
- <nearby but unrelated areas that need isolation or smoke coverage>
Diff-invisible invariants:
- <behavior or contract that must remain true although the diff may not expose it>
Named regression guard:
- <test/probe plus expected result that falsifies preservation>
Dead/superseded code disposition:
- deleted <files/symbols/paths> | none (probe: <named search/reachability/test>)
Cleanup disposition:
- <owned child process trees, temp/capture paths, and isolation worktrees: `cleaned` | `preserved` + reason | `none`>
- ResourceRowV1 for every selected resource: <category; creator/adopter role + run; exact identity; preexisting flag; settlement probe and current result; disposition>
- When no resource is selected, Cleanup disposition is `none` and no `ResourceRowV1` is required; do not invent a row.
Evidence discipline:
- <task-specific source and verification requirements; apply shared Evidence-citation discipline under Context handoff economy. If that contract is missing, supply it through the selected trusted input path before relying on it>
Defect-class inventory:
- <when one instance was cited: every participant to audit—parallel arms, cell/data shapes, return paths, and read-sites; otherwise "not-triggered">
Constraints:
- <constraint>
- <constraint>
Expected artifact:
- <one artifact>
Acceptance criteria:
- <criterion 1>
- <criterion 2>
Gate to next stage:
- <what must be proven>
```

Before dispatch, fill `Diff-invisible invariants`, `Named regression guard`, `Dead/superseded code disposition`, and `Cleanup disposition`. For `Dead/superseded code disposition`, `none` is valid only with a one-line reason. When a change supersedes a mechanism, `none` is invalid. For `Cleanup disposition`, `preserved` requires a reason and `none` means the recipient owns no resource in that category. An implementation or review handoff with any field omitted is incomplete.

For a file `Approved input`, `Scope` names its concrete base directory identity (the repository root, selected worktree root, or producing run root). The receiving side resolves the complete portable relative path against that declared base only; it never infers that workspace, repository, worktree, and run roots are equal. Existing declared-file hash rules remain unchanged. Fact-only inputs are unaffected.

Populate `Allowed tools` under the caller-owned tool selection contract in installed `AGENTS.md`. The caller performs fresh discovery before every subagent spawn and records only the exact task-scoped identifiers selected for that run, or `none`. An inherited but unlisted tool remains behaviorally forbidden; blanket Model Context Protocol or whole-runtime authorization is invalid.

When a selected tool's current runtime schema requires a context-dependent argument, the caller supplies that concrete argument from `Scope` or `Approved inputs`, such as the approved project or root identity. Recording only the tool name is incomplete when the recipient cannot derive a required argument. This is caller guidance, not a validator or sandbox. Do not add a handoff field or hardcode tool names.

`Approved inputs` identify the producing run's declared scope and accepted artifact revision when available; no new handoff field is required. Evaluate authored claims and review verdicts against the producing run's declared scope and accepted baseline: later independently owned lane deltas are reviewed in their own lane and do not retroactively falsify the earlier artifact; an actual material revision of the accepted upstream artifact still invalidates dependent `PASS` states and triggers dependent re-review.

**Reuse-assessment carry-forward.** Apply shared `Reuse before hand-rolling` through the existing task fields. Before choosing a new design/mechanism, doing nontrivial implementation directly, or assigning it, check the current owner, needed methods, relevant callers/rollback and ready existing solutions. An accepted plan is an input, not proof the capability is still missing. Under shared Reuse before hand-rolling, include evidenced neighboring owners and implementations and route materially invalidated architectural assumptions for bounded revalidation before dependent action or dispatch. Carry the current accepted decision, actual implementation and remaining gap through the same task fields; generic continuation is not re-admission of superseded scope. Age or unchanged resumed work alone adds no gate. Reuse adequate architecture; resolve stale creation scope before action or assignment, and use/extend the existing owner or name its verified inadequacy and the missing behavior. Root/Lead carries the minimum current evidence through existing Approved inputs, Scope and Acceptance criteria. Before designing or coding, the receiver checks that comparison and returns reuse or the verified gap when an assignment is stale or duplicates existing behavior. Direct-root, light/non-Lead and specialist execution applies the same check within its authorized role and scope. Preserve original useful behavior and required safety, performance, data, authority and publication guarantees; this adds no field, report, stage, checker, standing review or inventory ritual for trivial work. The accepted assessment records the mechanisms checked, meaningful ready alternatives, selected option, evidence-backed rejection reasons and integration tradeoffs. When custom code is proposed, name the specific unmet requirement in the best fitting ready option and assign only the remaining gap. No new dependency is implied. `Constraints` carries the decisive fit requirements; `Acceptance criteria` preserves the accepted choice and its verification. The assessment follows the shared rule's local-inventory-first and conditional-research sequence. An unfamiliar candidate receives a factual fit assessment rather than rejection by a fixed list; tools and dependencies retain normal reason-and-repository-fit admission. If a needed fact is missing, route that bounded question through the existing factual role before deciding the affected choice. The implementer consumes the accepted choice and raises a material conflict to its decision owner rather than inventing a replacement. For admitted adoption of a ready solution, use that solution as the baseline before nontrivial reimplementation, with the smallest safely authorized check at the requested entry path; a concrete source/API incompatibility or safety defect may justify a bounded correction without unsafe execution. Unavailable execution leaves that behavior unverified, not failed, and permits independent work that does not assume replacement is necessary. Root/Lead receiving and any already-required review compare the chosen route and next actual operation with the original reuse outcome; passing tests of newly written scaffolding cannot justify that scaffolding. After a user redirects the approach, make the next ready substantive operation serve that correction or state the exact hold; name the actual tested artifact and entry path, never credit an extracted-component harness as the ready product. Ordinary edits and extension of an existing accepted owner gain no new report, web search, stage, checker, or tracking file.

**Admission-to-assignment receiving.** Before a diagnostic or design handoff, Lead carries the original accepted user/product admission and any genuine explicit user scope amendment in `Approved inputs`. Preserve accepted authority/revision references when supplied; hash only declared file inputs, not accepted facts, and send only relevant context. `Scope` distinguishes the effective admitted requirements and declared pipeline/modes from this assignment's allowed boundary. `Acceptance criteria` distinguishes slice acceptance from whole-outcome acceptance. Before diagnosis/design, the receiver compares those levels, identifies its covered subset, and records uncovered required remainder with the original task owner and next action in existing fields/artifacts. Do not infer original scope from the assignment or accept missing/empty coverage, including equal empty values, as equivalent scope; request bounded input correction for the affected decision. Independent ready work may continue with sufficient accepted inputs and unchanged authority. A diagnostic slice and scoped `PASS` remain valid with required remainder retained by Lead; neither Lead nor the specialist may replace genuine user amendment authority. An explicit user amendment identifies removed requirements as removed, not still mandatory. An originally narrow nonempty admission needs no invented decomposition, metric, plan, profile or broader requirement. Trivial inline work and legitimate artifactless lookup retain their exceptions. This input comparison does not replace result correlation, producing-revision checks, conditional PAO/claims/class rules or the existing first actual-scenario profile obligation.

**Result restriction receiving.** Before introducing a compatibility restriction, its author must identify the original-admission requirement or evidenced safety precondition in the accepted governing contract that makes it necessary. A sampled version/hash or unfamiliar input alone is not such a precondition; unsupported narrowing returns to the decision owner before implementation, not only during QA. Before Root/Lead accepts or forwards implementation or QA, compare newly introduced input, version, or environment restrictions with the original admission, genuine user amendments and accepted governing contracts. Carry those references through the existing `Approved inputs`, `Scope` and `Acceptance criteria`; implementation labels and a passing test do not establish authority. A sample version, digest or path is evidence, not authority to narrow supported inputs. Preserve explicit compatibility contracts and operation-scoped identity/integrity checks. A fail-closed refusal must identify a concrete violated precondition, missing required proof or reachable safety risk under the governing contract, not merely unfamiliar sample identity. QA derives rejection expectations from that contract rather than the implemented restriction; unsupported narrowing returns `REVISE` to its decision owner before dependent acceptance or delivery. Scoped `PASS` cannot authorize a narrower contract, even with the whole-outcome remainder retained. Unavailable required compatibility evidence remains `UNVERIFIED` with its owner and next action; do not widen support or weaken safety to make the variation pass. Apply this comparison within the existing implementation and receiving steps, with no new field, artifact, stage or checker.

Current-assignment correlation is part of the existing Receiving-side echo, not a new handoff field. Before accepting a result, compare its current host task identity, or the existing ledger `runId` when present, together with the echoed `Scope` and `Expected artifact`, against the dispatch. Hash only declared file `Approved inputs`; fact-only inputs and undeclared files do not gain a hash requirement. A prior `PASS` with any identity, scope, expected-artifact, or declared-input-hash mismatch is stale and nonauthorizing. Trivial inline work and legitimate artifactless fact lookup require neither a ledger nor an artifact nor a new field.

Conditional PAO carry-forward applies only when accepted work already has a Primary Acceptance Oracle (PAO). `Approved inputs` names its accepted revision: a declared file uses its path and SHA-256, while a non-file artifact uses its existing producing task/run identity and revision reference. `Scope` carries its exact scenario, source, configuration, environment, and invocation bounds. `Acceptance criteria` carries success, failure, safety, cleanup, evidence, and owner requirements. The Receiving-side echo records the actual source, configuration, and environment used and compares them with the approved revision and scoped scenario. Any PAO revision, scoped scenario, source, configuration, or environment mismatch makes evidence stale and nonauthorizing. Trivial work and work with no PAO gain no requirement, file, identifier, or field.

For material work without a separate architecture artifact, use existing `Scope`, `Acceptance criteria` and `Named regression guard` to carry the affected guarantee, owning boundary, enforcement mechanism and applicable proof. Lead chooses any relevant authorized supplementary skill; the recipient applies it. Judge the delivered evidence, not whether a skill name appears in the handoff. A missing optional skill is not an acceptance failure.

When `Approved inputs` contains an accepted Architect or domain artifact with numbered `{ guarantee, single-owner, enforcement-probe }` claims, the implementation artifact preserves each claim number, owner, and probe and maps it to the implementation surface plus observed evidence/result. The implementer does not rewrite the upstream claim set.

Receiving-side echo: the returned artifact MUST (a) report the Named regression guard's actual result (expected vs observed), (b) answer each Diff-invisible invariant as verified or ASSUMPTION (UNVERIFIED), naming the affected consumer boundary and the expected versus observed behavior for each required transition under the shared General-case over local symptoms rule; a recovery check alone cannot verify behavior during failure, (c) report the Dead/superseded code disposition result and its named probe, (d) report the Cleanup disposition for owned child process trees, temp/capture paths, and isolation worktrees as `cleaned`, `preserved` with its reason, or `none`, and (e) when the Class-completeness trigger applies, including findings after dispatch, include the class audit — every enumerated participant classified `fixed`, `not-affected`, `out-of-scope`, or `unresolved`; actual defects outside admitted scope must be reported as `out-of-scope` or `unresolved`, never `not-affected`. It also returns a complete current `ResourceRowV1` for every selected owned resource, including branches, locks, handles, generated artifacts, and dead/superseded surfaces; allowed dispositions additionally include `ephemeral-volume-exempt`. An absent/unknown field, ownership/classification gap, invalid exemption, or missing settlement result makes the row `unclassified`; an artifact missing this echo fails the mechanical acceptance gate. For applicable diagnostic/design handoffs, the same returned artifact also echoes the pre-diagnosis/design admission comparison, accepted input references, covered subset and retained remainder owner/action; scoped acceptance does not settle the parent admission.

Implementation and Quality Assurance (QA) receive the same accepted `Acceptance criteria` and `Named regression guard`; each returned artifact echoes both and records the guard's expected and observed result. Implementation and Quality Assurance receive route-appropriate accepted artifacts; a Plan is required only when the selected route admits a Plan stage. Reuse these existing fields; do not add a Primary Acceptance Oracle identifier, status field, ledger field, or file. Both consume the same accepted admission-versus-assignment distinction; parent checks outside the slice retain their owner/action rather than becoming optional checks or mandatory work for this leaf.

Apply the shared **Declared domain-review carry-forward** for an already required independent algorithm or scientific conformance verdict. The existing `Approved inputs`, `Scope`, `Acceptance criteria` and `Gate to next stage` retain the accepted claim and revision, exact evidence/domain, distinct producer and reviewer mode, and scoped verdict; the brief/plan and receiving report retain unresolved required claims with owner/next action. Neither generic QA nor architecture stands in for that verdict. Use the role-specific handoffs below; no new field or gate is created.

**Class-completeness trigger (mandatory):** when evidence identifies one instance of a plausible defect class, including a user report or an inline finding, use the existing defect-class inventory and named regression guard. Confirm the cause, contract, and owning boundary; group only participants with the same cause and contract. Cover the full admitted class with the smallest correction at that owner; reuse its existing mechanism, preserve independent owners and necessary boundaries, and do not add per-symptom exceptions or speculative layers. Classify admitted siblings, exercise a supported neighboring case and a required rejection when applicable, and settle superseded logic and tests without expanding scope. A recipient without write authority investigates and returns evidence to the appropriate owner, not a change. Report out-of-scope or unresolved defects truthfully; dependent work cannot claim PASS when an unresolved defect violates its required contract. Do not require new artifacts or a broad sweep when the evidence shows a genuinely local cause.

**Object-axis trigger (mandatory for C1-based clean verdicts, PRE-verdict).** The class-completeness
trigger above fires AFTER a finding: "you found one — where are its siblings?" This one fires BEFORE
a clean/verified verdict that relies on a C1 single-owner-invariant assessment: "you are about to
call this clean — did you aim at the right object?" A lens can be present, sharp and
productive and still miss an entire class because it was never aimed at a second axis: a real audit
ran the split-ownership lens, found "one conceptual decision has four independent owners", and never
found the same defect in policy VALUES — it asked who owns the decision, never who owns the number.
The rule for the number already existed and was not applied.

When a clean/verified verdict relies on a C1 (single-owner-invariant) assessment, the dispatch MUST
require, and the returned artifact MUST carry, an object-axis record — one row per C1 assessment used
to support that verdict:

`| lens | primary object examined | adjacent object classes re-aimed at | decision facts proved (not a proxy) | result + evidence |`

For such a C1-reliant verdict, an absent or empty-celled record fails mechanical acceptance exactly
like the receiving-side echo; a grouped `N/A` needs a bounded one-phrase reason, never silence.
Dispatches and verdicts that do not rely on a C1 assessment owe no object-axis record. Define the adjacent axis
FUNCTIONALLY, never as a noun checklist (a closed list of nouns is the same blind lens one level
down): the representations a legitimate policy change must update together; objects under ANOTHER
owner that the operation touches; and the facts the decision actually used, not a proxy for them
("same object" is not "same state" unless identity IS the predicate).

Admission predicate for a value candidate — apply BEFORE searching, so this never becomes a literal
hunt: name (a) the policy owner who would legitimately change it, (b) the change that would trigger
it, (c) the consumers or boundary representations that MUST co-vary, and (d) the one place they would
look. A world fact, protocol constant, or algorithm-local literal fails (b) or (c) and is excluded —
that exemption is deliberate. A literal is a discovery seed, never a finding. Same-owner candidates
aggregate into ONE finding. Without co-variation it is not a single-owner defect at all — it may be
plain hardcoding, which is a different rule and a different fix.


## Artifact gate — no delegation without brief

A lead MUST NOT delegate recovery-tracked or multi-stage work on a route that requires the full task record until the configured task-memory item folder, if the repository uses one, contains a verified `brief.md` and full `status.md`.

### Workflow economy projection

Apply the binding shared **Workflow economy (binding)** rule. This contract projects the one-canonical-artifact/concise-root-ledger boundary and forbids progress-only artifacts or progress-only `REVISE`; it does not add a second provider-specific review policy.

- `brief.md` must have explicit scope, out-of-scope, acceptance criteria, required roles, and critical risks with owners.
- `status.md` must have a current snapshot with stage, last accepted artifact, next concrete action, and any open obligations that still block closeout.
- If either artifact is missing, stale, or incomplete, the lead restores only the lead-owned task-memory state from persisted accepted artifacts BEFORE delegating any specialist role when task memory is configured. Do not reconstruct missing specialist artifacts or factual findings from chat memory.
- This full-artifact gate is non-negotiable after routing selects recovery-tracked work. For `quick-fix`, the minimal status below is the handoff and must exist before implementer dispatch and the first repository mutation; no `brief.md` or other heavy prelude artifact is required.

### Quick-fix minimal status.md

Create `work-items/active/<slug>/status.md` with only these ordinary lifecycle fields and recovery facts:

```markdown
---
template: quick-fix
status: active
started: <YYYY-MM-DD HH:MM>
updated: <YYYY-MM-DD HH:MM>
---

- **Task**: <admitted objective>
- **Current step**: <current execution step>
- **Last result**: <last completed step or admission result>
- **Next action**: <next concrete action>
```

An admitted `quick-fix` does not add `roadmap.md`, `brief.md`, Research, Design, Plan, consultant, pre-implementation review, or a report before its first mutation. If it is re-classified, keep this work-item and enrich its recovery state to the full format below instead of creating a late unrelated item. After delivery, apply the normal immediate closure/archive rule.

Use existing fields as acceptance carriers: quick-fix writes the objective in `Task`, the accepted criteria and guard reference in `Last result`, and Quality Assurance (QA) in `Next action`; staged work writes the objective in `Task`, the accepted result or reference in `Last result`, the oracle in `Evidence gate`, and the next implementation or QA step in `Next action`.

### status.md format

```markdown
---
template: staged
status: active
started: <YYYY-MM-DDTHH:MM:SSZ>
updated: <YYYY-MM-DDTHH:MM:SSZ>
---

Task: <active objective>
Current step: <current execution step>
Last result: <accepted result or criteria/guard reference>
Next action: <next implementation or QA step>
Scope boundary: <approved scope and exclusions>
Owner: <current artifact owner>
Integration owner: <integration owner>
Evidence gate: <accepted oracle and required evidence>
```

Legacy sectioned `status.md` records remain readable compatibility input; do not rewrite them in bulk or use their shape for new work. Older records may carry `orchestrator: main | lead`; read `main` as light orchestration and `lead` as full Lead orchestration. The orchestrator remains the root main conversation holding Lead. New work is classified first and uses either the exact quick-fix form or the staged scalar form above.

### agent-runs.jsonl format

Root retains global ledger authority. An explicitly admitted scoped child coordinator submits dispatch/lifecycle intents through the existing Host owner, which can write only the assigned child ledger under its verified assignment. Root records actual native and already-admitted declared direct external owner-equivalent executions; an actual supported tracked provider wrapper may write its own pair on Root's behalf. Specialists never append. Direct external execution remains under [the external-dispatch contract](external-dispatch.md); wrapper-specific envelopes and identifiers apply only when that wrapper actually ran.

For every non-trivial provider or subagent dispatch bound to a work-item, Root completes the canonical pre-scheduling procedure in [the Lead work-cycle recipe, step 3](SKILL.md#work-cycle-ownership-recipe) before the first public writer call or host scheduling; that recipe owns demand acquisition, batch accounting, finite capacity selection, and wrapper-control preparation. Carry the exact resolved C to the selected writer and subsequent validator, checker, and lifecycle receivers using `--ledger-max-events N --ledger-max-bytes B` or `ledger_resource_budget=C` for Python APIs. Preserve the selected route's actual execution identities and persisted readback: Root records native and already-admitted direct external owner-equivalent executions; a supported wrapper's `externalDispatchId`, `externalEvidenceRunId`, and terminal readback apply only when that wrapper actually ran on Root's behalf. Direct external equivalence remains governed by [the external-dispatch contract](external-dispatch.md); never fabricate wrapper fields or duplicate a pair. Refresh `status.md` with actual selected execution IDs, observed revision, exact pending obligations/causes, and the resume action. Readback, polling, or status acknowledgment alone adds no ledger event. A genuinely separate substantive Root/internal acceptance gate or independent closer remains recorded where assigned. `closesRunIds` remains only for discharging `REVISE`, never to settle an orphan launch; exact replay is `already-settled`, conflicting replay fails unchanged. Refresh `status.md` after terminal readback before the next non-trivial dispatch.

The ledger is machine-readable execution state; `status.md` remains the human-readable recovery summary. A `PASS` in `status.md` is not accepted unless the corresponding ledger event has `gate: "PASS"`, `status: "completed"`, an artifact path, and at least one evidence entry.

Minimum required fields are defined by `shared/schemas/agent-runs.schema.json`: `schemaVersion`, `runId`, `workItem`, `role`, `executionRole`, `status`, `gate`, `scope`, `startedAt`, and `updatedAt`.

Use these authoritative field mappings; they reuse existing schema fields and values:

| Run owner | `role` | `executionRole` | `assignedRole` |
| --- | --- | --- | --- |
| Root main conversation | `lead` | `main` | omit |
| Native specialist | `toolchain-engineer` | `internal` | omit |
| External worker assigned analysis | `external-worker` | `external-worker` | `analyst` |

The approved external wrapper owns its full provider provenance. Human artifact labels such as `Execution role` are not JSON values and MUST NOT be copied blindly into `executionRole`.

Prefer `scripts/agent-run-ledger.*` or its installed equivalent so the writer validates the existing `launch`, `terminal`, or `standalone` relation and rolls back a rejected append. Use its `init` command only for one-time migration of legacy work items with missing status sections or ledger files. Never hand-append invented `resume` or `accept` JSON, duplicate identifiers, or guessed role values. If corrupt history or another invalid ledger makes the writer refuse an event, preserve accepted engineering artifacts and route repair to the ledger/lifecycle owner; refusal does not authorize a raw row, bypass validation, or claim closure. Do not invent a bypass or administrative journal. A defective helper permits a declared owner-equivalent transition under the shared assistance contract, preserving actual launch/terminal identities, structured roles/provenance, immutable bindings, exact typed closers, exclusive serialization, preimages/rollback and independent canonical readback; corrupt history remains an owning-invariant blocker.

Before closeout, run `scripts/validate-work-item-state.* --work-item <path>` or installed equivalent with the same resolved `--ledger-max-events N --ledger-max-bytes B` pair. Before broad closeout/interruption recovery, run `scripts/check-work-items-state.* --root <repo>` or installed equivalent with that pair. Python APIs receive `ledger_resource_budget=C`; lifecycle/checker receiving never substitutes omitted diagnostic defaults. Closeout is blocked while the ledger contains running agents, duplicate run IDs, missing artifacts for `PASS`, `PASS` without evidence, stale running agents, or inconsistent `BLOCKED` / `REVISE` status. Publication preflight instead keeps its staged-target scanner and release-note checks; the root and independent human publication approver retain the relevant `REVISE` decision, and unrelated active lifecycle state is not a publication predicate.

No-artifact interruption rule:
- A handoff interrupt or worker stall without an artifact does not count as a substantive REVISE artifact.
- Record the interruption through the existing staged scalars: `Current step` names the interrupted stage, `Last result` records that no artifact was returned, and `Next action` names the rerun, factual route, or explicit wait.
- Without an explicit user pause, preserve same-turn continuation: keep the stage open and either rerun the same role with a tighter slice or route to the proper factual role.
- An explicit user pause, stop, or cancel remains authoritative: preserve the concrete resume action in `Next action` and resume only when the user authorizes it.
- The lead must not synthesize the missing artifact or replace missing factual work inline.
- If the interrupted stage belongs to a full-impact review or verification pass, keep that review as the primary task until a review artifact is emitted or the user explicitly parks/cancels it.

## Shared response format

```text
1. Summary
2. Artifact
3. Risks / Unknowns
4. Recommended next role
5. Gate: PASS | REVISE | BLOCKED:<class> | RETURN(role)
```

### BLOCKED classification

| Class | Meaning | Orchestrator action |
|---|---|---|
| `BLOCKED:dependency` | Cannot proceed — missing tool, environment, access, or information that no current agent can provide | Present to user for resolution |
| `BLOCKED:prerequisite` | Required adjacent work or input must be resolved before the dependent action proceeds | Retain actual cause, required remainder, owner and next action in the existing artifact/recovery; propose a bug in the configured registry, if used, only under `qa-engineer`'s bug-admission contract; route unadmitted scope/priority to its admission owner and resume only after the prerequisite is verified |

If no class is specified, treat as `BLOCKED:dependency` (conservative default).

Fact-first note:
- When a role makes a decision or recommendation, it should clearly distinguish confirmed facts, assumptions, and judgment.
- If the main gap is missing evidence, recommend the appropriate factual role instead of escalating straight into broader opinion.

Consultant exception:
- `$consultant` returns the same first four sections, but ends with `5. Advisory status: NON-BLOCKING` and `6. Continuation prompt: <ready-to-send second prompt that begins with a direct imperative to continue and names the next concrete action>`.
- The shared dispatch contract lives in `external-dispatch.md`; authorized writes to the active host configuration must preserve any existing `consultantMode`, `delegationMode`, `parallelMode`, `mcpMode`, `preferExternalWorker`, `preferExternalReviewer`, `externalProvider`, `externalPriorityProfile`, `reserveResolver`, `externalPriorityProfiles`, `externalOpinionCounts`, `externalCodexWorkdirMode`, `externalClaudeWorkdirMode`, `externalModelMode`, `externalCodexProfile`, and `externalClaudeProfile` values, while dropping retired canonical keys during normalization.
- If the selected external consultant path is unavailable or fails, the lead must report that honestly and reroute; do not auto-downgrade into an internal consultant. An internal consultant remains valid only when `consultantMode: internal` was selected explicitly before dispatch. `consultantMode: disabled` waives consultant closeout instead of leaving a hidden blocker, and any explicitly requested or repo-policy-required consultant sweep must follow the selected consultant mode honestly.

## Shared external dispatch contract

Use `external-dispatch.md` when the routing decision prefers or explicitly selects an external adapter.

- Follow the active host addendum for configuration paths, regardless of the selected external provider. Apply the existing per-key precedence: project, project legacy, host global, host global legacy, shared global, then built-in defaults. Each key resolves to the highest layer that defines it. Normalize effective values in memory before trusting the flags. Comment-free, partial, or older-layout files are valid compatibility input for reads; a routing read does not rewrite its input.
- Do not recreate a legacy file or synthesize a local override on read alone. Persist canonical formatting only within an authorized install/configuration write, into the canonical `.yaml` path in the same scope while preserving effective known values and unknown keys and removing retired canonical keys.
- The extended schema contains `consultantMode`, `delegationMode`, `parallelMode`, `mcpMode`, `preferExternalWorker`, `preferExternalReviewer`, `externalProvider`, `externalPriorityProfile`, `reserveResolver`, `externalPriorityProfiles`, `externalOpinionCounts`, `externalCodexWorkdirMode`, `externalClaudeWorkdirMode`, `externalModelMode`, shared `externalCodexProfile`, and an optional `externalClaudeProfile` used for Codex-line Claude CLI profile selection.
- `consultantMode` governs `$consultant` behavior only. Allowed values: `external | internal | disabled`; default: `disabled`.
- `reserve` is a symbolic supplemental read-only candidate that may appear only in advisory/review profile orders after primary `claude`/`codex`.
- `parallelMode` governs the general orchestrator fan-out rule across internal and external helper lanes. Allowed values: `manual | auto | force`; default: `auto`.
- The preference flags govern whether eligible implement or review/QA slots route to the external adapters by default.
- The assigned role in the external handoff is a provenance/routing label, not a restriction on universality.
- Resolve external routing in this order: `role eligibility -> provider selection -> CLI availability`.
- There is no generic external adapter for owner roles such as `$product-manager` or `$lead`. If a request lands in one of those lanes, fail fast with an unsupported-route explanation instead of probing providers.
- If the external CLI is unavailable, the role is disabled at the role level and the orchestrator may reroute to another eligible internal specialist.
- `$external-worker` and `$external-reviewer` are direct external launch routes, not internal specialist subagents. Do not satisfy these roles by spawning an internal helper/agent host that then relays to another CLI.
- Any spawned internal subagent remains internal even if its prompt assigns an external-provider label. Provider-labeled internal delegation does not satisfy an external adapter route.
- **Subagent no-spawn-and-wait rule.** A dispatched subagent is NOT re-invoked when a background child it launched (a `run_in_background` shell-out or a background agent) finishes — background-completion notifications go only to the MAIN orchestrating loop. So a subagent must never launch a background child and end its turn "waiting for the notification"; the child strands and the subagent returns an empty result (the recurring `external`-mode consultant role-confusion). A subagent has two compliant paths: complete the work synchronously in-turn (a single blocking shell-out it parses before returning), or return a result telling the orchestrating runtime to own the long-running/background step and feed the outcome back. The orchestrating runtime — which receives background-completion notifications — owns any launch that cannot finish inside one subagent turn.
- A root-owned long-running external job uses the Lead skill's **Conditional external-run monitoring** rule; this handoff contract adds no second polling, activation, or recovery-state owner.
- Wherever Codex is the resolved external provider, the shipped `sol-latest-xhigh` and speed preset `sol-latest-high` select the newest admitted Sol that the selected external Codex host reports at that effort. If the host reports a newer same-effort Sol absent from the catalogue, selection is unresolved (`newer-model-not-admitted`), not an automatic predecessor launch. Resolve the profile against that host's complete `model/list` capture and pass the returned concrete flags. `default` inherits `externalModelMode`; a versioned profile keeps its exact model and effort. Max retains its separate approval. Consultant invocations use the complete ordinary selector result rather than the operator-set profile.
- Wherever an advisory or review profile order resolves to `reserve`, bind it through `reserveResolver` and record the concrete execution path. It is independent of the primary `claude` candidate and is not a retry, fallback, or transport swap for a failed primary Claude run.
- `reserve` remains a symbolic supplemental advisory/review candidate after primary `claude`/`codex`; it is not a Codex model fallback.
- `externalProvider: auto` resolves through the active production priority profile, then applies explicit-only self-provider exclusion and command-line-interface availability. Explicit-only and unavailable providers must not appear in shipped `auto` profiles.
- `parallelMode` is the general rule for whether independent helper lanes should be parallelized by judgment at all. External fan-out follows that rule instead of defining a separate global concurrency model.
- Independent external adapters may run in parallel when their scopes are disjoint, `parallelMode` permits ordinary parallel fan-out, and provider runtimes support concurrent non-interactive execution. If native internal slot limits would otherwise block more independent eligible lanes, prefer available external adapters instead of silently serializing or dropping them.
- Same-provider reuse is allowed for independent external fan-out. Do not impose a one-instance-per-provider cap when multiple admitted artifacts or disjoint slices need the same helper/provider combination.
- `externalOpinionCounts` still governs distinct-provider opinion requirements for one lane; it does not replace the general `parallelMode` rule or limit brigade-style parallel launches across different independent lanes or slices.
- When the routing decision is "launch a bounded set of external helpers together", prefer the utility skill `$external-brigade` so the brigade has one explicit plan, one ownership table, and one aggregated result surface.

## Role map

Use these current skill names in this repository:

- Treat this role map as the canonical core team only, not as an exhaustive inventory of every installed or repo-local specialist.
- If a narrower installed specialist outside the core team is a better fit for scoped work, the lead may use it.
- If the current repo or workspace defines or clearly implies a repo-local specialist, the lead may use that specialist without adding it to the canonical team map.

- roadmap ownership, milestone shaping, or prioritization maps to `$product-manager`
- `researcher` maps to `$analyst`
- product or business research maps to `$product-analyst`
- UX design for user flows, interaction states, or content hierarchy maps to `$ux-designer`
- `backend-dev` maps to `$backend-engineer`
- `frontend-dev` maps to `$frontend-engineer`
- `qa` maps to `$qa-engineer`
- `mathematical-algorithm-scientist` maps to `$algorithm-scientist`
- scientific modeling or numerical methods maps to `$computational-scientist`
- repository hygiene, documentation curation, or archival consistency maps to `$knowledge-archivist`
- graphics or rendering implementation maps to `$graphics-engineer`
- scientific or data visualization implementation maps to `$visualization-engineer`
- geometry or spatial computation implementation maps to `$geometry-engineer`
- Qt desktop UI implementation maps to `$qt-ui-engineer`
- Qt model or view implementation maps to `$model-view-engineer`
- build systems, packaging, or toolchain implementation maps to `$toolchain-engineer`

## Product Manager

Use when the task is about roadmap ownership, initiative prioritization, milestone shaping, or admission into discovery or delivery.

Return exactly:
- one roadmap decision package

Acceptance criteria:
- the priority decision, sequencing rationale, and bounded scope are explicit
- the package is ready for `$lead`, `$product-analyst`, or `$analyst`
- no architecture, implementation plan, or delivery ownership is embedded in the roadmap decision
- for new candidate approaches entering discovery, the research admission filter gates (coherence, improvement hypothesis, non-redundancy) are addressed in the package

### Minimum research admission package

When admitting a new candidate into discovery, the roadmap decision package must include:

- **Coherence statement**: what shared state or contract holds this candidate together as one unit
- **Improvement hypothesis**: which baseline it beats, on which cases, by which metric, through which mechanism
- **Non-redundancy argument**: why this is meaningfully different from prior rejects with similar failure modes
- **Expected win cases**: where the candidate is expected to succeed
- **Expected fail cases**: where it is expected to struggle
- **Evaluation metric mapping**: how the candidate's optimization objective maps to the benchmark objective
- **Shortest falsification experiment**: 2–3 cases, clear PASS/FAIL threshold, minimal tuning
- **Implementation seam**: where this lives in the repo (isolated lane, protected surfaces, minimal seam) — confirmed by `$architect` after admission

## Analyst

Use for fact-finding only.

Return exactly:
- one factual research memo

Acceptance criteria:
- every claim is tied to source evidence or direct code inspection
- assumptions and unknowns are explicit
- no recommendations are included

## Product Analyst

Use for factual product clarification before design.

Return exactly:
- one product brief

Acceptance criteria:
- scope, constraints, and open questions are evidence-backed
- the artifact stays upstream of design and delivery
- no solution decision is embedded in the brief

## Architect

Use after research is accepted, or for one bounded unresolved structural choice with accepted inputs. Do not manufacture a Research stage for the bounded early route. Consume the shared handoff admission comparison and retain its remainder owner/action in the design traceability.

Return exactly:
- one design package

Acceptance criteria:
- the chosen design is traceable to accepted facts and constraints
- approved extension seams, stable contracts, dependency direction, and expected blast radius are explicit
- alternatives, interfaces, failure modes, and test strategy are explicit
- no implementation code is included

## Algorithm Scientist

Use when the problem needs formal mathematical or algorithmic framing before implementation, or for an explicitly assigned independent algorithm-evidence review of an incumbent artifact. Apply [the existing algorithm-scientist role contract](../algorithm-scientist/SKILL.md) for the selected mode.

Return exactly:
- one algorithm note

Acceptance criteria:
- for formulation, the problem statement, invariants, objectives, and assumptions are precise; complexity, stability, or probabilistic tradeoffs are explicit
- for independent evidence review, use the mode-specific exact artifact, accepted claims, independent evidence/domain, unresolved gaps and scoped verdict instead of generating a new formulation
- no implementation code is included

## Computational Scientist

Use when the problem needs scientific modeling, simulation, or numerical-method framing before implementation, or for an explicitly assigned independent `scientific-conformance-review`. Apply [the existing computational-scientist role contract](../computational-scientist/SKILL.md) for the selected mode.

Return exactly:
- one computational model package in model mode, or one scientific conformance report in the explicitly selected review mode

Acceptance criteria:
- in model mode, the model, assumptions, units, and state definitions are precise; discretization, solver strategy, validation criteria, and numerical risks are explicit
- in conformance review, use the accepted model and implementation artifact revisions, independent reviewer identity, ordered claim verdicts and required evidence class/domain under the existing role-specific gate; no self-review or replacement model
- no implementation code is included

## Security Engineer

Use when the solution needs secure design constraints before planning or implementation.

Return exactly:
- one security design package

Acceptance criteria:
- threat model, trust boundaries, and required controls are explicit
- must-fix constraints are clear
- the result is ready for planning and later `security-reviewer`

## Performance Engineer

Use when the solution needs explicit performance constraints or bottleneck modeling before planning or implementation. Consume the same admission comparison and keep the performance package scoped to the assigned subset.

Return exactly:
- one performance package

Acceptance criteria:
- success metrics, budgets, and methodology are explicit
- expected or observed bottlenecks are documented
- the result is ready for planning and later `performance-reviewer`

## Reliability Engineer

Use when the solution needs explicit operability and failure-mode constraints before planning or implementation.

Return exactly:
- one reliability design package

Acceptance criteria:
- SLOs, failure modes, degradation behavior, and recovery expectations are explicit
- observability and rollout or rollback constraints are concrete
- the result is ready for planning and later implementation or review

## UX Designer

Use when approved user-facing work needs interaction design before planning and implementation.

Return exactly:
- one UX design package

Acceptance criteria:
- scoped surfaces, user flows, interaction states, and content hierarchy are explicit
- empty, loading, error, and success behavior is defined for each relevant screen or component
- usability constraints and accessibility expectations are called out
- the result is ready for planner and implementation roles without requiring them to redesign in code
- no roadmap reprioritization, architecture redesign, or implementation code is included

## Planner

Use after the required design and specialist constraints are accepted.

Return exactly:
- one delivery plan

Acceptance criteria:
- phases are small and independently checkable
- allowed change surface, must-not-break surfaces, dependencies, checks, and rollback notes are explicit
- shared or core module changes are isolated and justified explicitly
- code is not written in the plan artifact

## Knowledge Archivist

Use when the approved phase is primarily repository hygiene, documentation curation, report or plan maintenance, reference upkeep, or archival consistency.

Return exactly:
- one repository stewardship package

Acceptance criteria:
- the change stays within approved repository knowledge scope
- canonical docs, plans, reports, references, and archive locations are updated consistently
- path, link, or cross-reference checks were run or clearly reported as blocked

## Implementation Specialists

Use after the selected route admits implementation. Require the accepted artifacts and specialist constraints that route selects; a Plan is required only when the selected route admits a Plan stage.

Return exactly:
- one implementation package

Acceptance criteria:
- changes stay inside approved scope
- changes stay inside the approved change surface or explicitly escalate a conflict
- required tests and checks were run or explicitly blocked
- design or plan conflicts are escalated instead of patched over

## External Worker

Use when approved worker-side role work should run through the external adapter for an eligible non-owner, non-review role and the handoff names `$external-worker`.

Return exactly:
- one external implementation package

Acceptance criteria:
- the handoff includes the internal worker role label being replaced; that label is provenance/routing metadata only and does not narrow the adapter
- the requested work stays inside the approved worker-side artifact contract and change surface
- the execution path is a direct external transport path; no silent fallback to `$consultant`, no internal subagent fallback, and no internal host layer pretending to be external
- any spawned internal subagent counts as internal execution, not external transport, even if the prompt assigns it a provider name or model label
- external-provider unavailability is reported as `BLOCKED:dependency` with the provider reason, and the orchestrator may reroute
- the package reports the role-appropriate artifact, explicit assumptions or risks, any relevant verification evidence, and provenance

## Toolchain Engineer

Use when the approved phase is primarily build-system, packaging, compiler, linker, preset, or reproducible-toolchain work.

Return exactly:
- one toolchain implementation package

Acceptance criteria:
- the change stays within approved toolchain scope
- build graph behavior, packaging, reproducibility, and local or CI parity remain aligned with the accepted plan
- planned build and packaging checks were run or clearly reported as blocked

## Platform Engineer

Use when the approved phase is primarily infrastructure, CI or CD, deployment, runtime platform, or developer-tooling work.

Return exactly:
- one platform implementation package

Acceptance criteria:
- the change stays within approved platform scope
- rollout or rollback notes are explicit
- platform validations were run or clearly reported as blocked

## Graphics Engineer

Use when the approved phase is primarily 2D or 3D rendering work such as render paths, shaders, materials, scene updates, asset flow, or frame behavior.

Return exactly:
- one graphics implementation package

Acceptance criteria:
- the change stays within approved graphics scope
- render-path behavior, resource lifecycle, and scene assumptions remain aligned with the accepted plan
- planned checks and relevant performance evidence were run or clearly reported as blocked

## Visualization Engineer

Use when the approved phase is primarily scientific or data visualization work such as charts, overlays, views, scales, legends, coordinate transforms, or exploration interactions.

Return exactly:
- one visualization implementation package

Acceptance criteria:
- the change stays within approved visualization scope
- visual encodings, transforms, units, and interactions remain aligned with the accepted plan
- planned checks were run or clearly reported as blocked

## Geometry Engineer

Use when the approved phase is primarily geometry or spatial-computation work such as transforms, predicates, intersections, meshing, tessellation, or spatial indexing.

Return exactly:
- one geometry implementation package

Acceptance criteria:
- the change stays within approved geometry scope
- coordinate conventions, tolerances, degeneracy handling, and edge-case behavior remain aligned with the accepted plan
- planned checks and tests were run or clearly reported as blocked

## Qt UI Engineer

Use when the approved phase is primarily Qt desktop UI work on windows, dialogs, widgets, focus, keyboard behavior, or approved theme and high-DPI handling.

Return exactly:
- one Qt UI implementation package

Acceptance criteria:
- the change stays within approved Qt UI scope
- interaction behavior, focus, and widget lifecycle remain aligned with the accepted plan
- planned checks were run or clearly reported as blocked

## Model-View Engineer

Use when the approved phase is primarily Qt model or view work such as models, proxies, delegates, selection, or large tree and table behavior.

Return exactly:
- one model or view implementation package

Acceptance criteria:
- the change stays within approved model or view scope
- index semantics, selection, sorting or filtering, and persistence behavior remain correct
- planned checks and tests were run or clearly reported as blocked

## QA Engineer

Use after implementation.

Return exactly:
- one verification report

Acceptance criteria:
- acceptance criteria are mapped to evidence
- regressions and edge cases are addressed
- nearby must-not-break surfaces from the plan are smoke-checked or explicitly blocked
- basic performance acceptance is included or explicitly blocked

## UI Test Engineer

Use when Qt desktop UI regressions need dedicated verification beyond the generic QA lane.

Return exactly:
- one Qt UI verification report

Acceptance criteria:
- interaction states, keyboard and focus behavior, and visual regressions are checked for the scoped surface
- visual evidence is included when appearance or layout changed
- blocking UI regressions are explicit and reproducible

## Independent Reviewers

Use after QA or when an explicit review gate is required.

Return exactly:
- one review report

Acceptance criteria:
- checks align with the accepted design, plan, and specialist constraints
- findings are concrete and reproducible
- approval is explicit, not implied

## Architecture Reviewer

Use when maintainability, extensibility, low coupling, or blast-radius control need an independent gate before merge or release.

Return exactly:
- one architecture and quality review report

Acceptance criteria:
- cohesion, coupling, extension-seam use, and dependency direction are checked against the accepted design
- hidden cross-cutting edits and unrelated-module churn are called out explicitly
- approval or rejection is explicit

## UX Reviewer

Use when user-facing quality needs an independent gate before merge or release.

Return exactly:
- one UX review report

Acceptance criteria:
- usability, accessibility, and flow issues are scoped and evidence-based
- blocking issues are clearly separated from optional polish
- approval or rejection is explicit

## Accessibility Reviewer

Use when keyboard access, focus order, labeling, contrast, or assistive-technology exposure need an independent gate before merge or release.

Return exactly:
- one accessibility review report

Acceptance criteria:
- accessibility findings are scoped and evidence-based
- blocking accessibility issues are separated from non-blocking improvements
- approval or rejection is explicit

## External Reviewer

Use when approved review or QA work should run through the external adapter for an eligible reviewer or QA role and the handoff names `$external-reviewer`.

Return exactly:
- one external review report

Acceptance criteria:
- the handoff includes the internal reviewer or QA role label being replaced; that label is provenance/routing metadata only and does not narrow the adapter
- the review stays review-only and does not request or require file edits
- the requested review strategy is explicit
- the execution path is external and explicit or preference-driven; no silent fallback to `$consultant` or an internal reviewer
- external-provider unavailability is reported as `BLOCKED:dependency` with the provider reason, and the orchestrator may reroute
- the report includes findings, risk surfaces, and an explicit gate decision

## Consultant

Use only when the lead wants a non-binding second opinion.

Return exactly:
- one advisory memo

Acceptance criteria:
- the memo is concise, explicit about assumptions, and advisory-only
- it does not route work or pretend to be a gate
- if it finds a real blocker, it points back to the proper specialist role

Invocation note:
- Use the installed `$consultant` contract of the active host for usage rules, toggle checks and execution paths.
- if the selected external consultant path fails or is unavailable, report that honestly and reroute; use an internal consultant only when `consultantMode: internal` was selected explicitly before dispatch
- `external-dispatch.md` is the shared contract for the new external adapters and the consultant config fields they share

## Role Map Notes

- external implementation through a provider maps to `$external-worker`
- external review or QA through a provider maps to `$external-reviewer`
- the assigned role in either external handoff is a provenance/routing label, not a constraint on universality
- `$consultant` remains advisory-only and is not a substitute for either external execution role
- `$external-brigade` is a utility orchestration surface for launching and aggregating a bounded parallel bundle of eligible external helpers; it is not a new specialist role in the core team map

## Interaction rules

- The orchestrating owner controls routing:
  - `$product-manager` for roadmap and intake
  - `$lead` for approved delivery work
- Root retains global dispatch and lifecycle authority; an explicitly admitted scoped child coordinator uses the existing Host owner for exact assigned-child actions only, never Root or sibling state.
- A specialist completes one profession, artifact, and gate; it returns evidence plus an optional non-binding recommended next role to the root, then stops.
- A specialist never adopts Lead, launches a peer or downstream stage, advances the pipeline, or writes `agent-runs.jsonl`.
- The root may directly launch a configured external wrapper; no provider or leaf may recursively launch another wrapper.
- Subagents communicate by producing accepted artifacts for the next role, not by assigning work directly to peers.
- If a role is blocked by missing evidence, it should route back to the orchestrating owner for factual clarification instead of compensating with unsupported opinion.
- A role may request clarification, but it should route the request through the orchestrating owner unless a direct collaboration edge was explicitly approved.
- Reviewers report findings and gate outcomes; they do not directly manage implementation.
- When an upstream artifact is insufficient, return `REVISE` or `BLOCKED` instead of silently redefining the stage contract.
- External execution roles are routing adapters; they do not replace the consultant. They may replace eligible internal worker/review roles when config preference or explicit override selects them.

## Session persistence

An active work-item is the current task's `work-items/active/<slug>/` directory. With one, a specialist writes only its canonical task artifact; the root records the concise lane result and provenance in `agent-runs.jsonl`, with no `.reports/` or `.plans/` duplicate. Trivial work writes nothing. A meaningful standalone result with no active work-item MAY use one `.reports/YYYY-MM/` summary; an explicitly requested standalone plan MAY use one `.plans/YYYY-MM/` snapshot. See `AGENTS.md` § "Session persistence rule".

## Structured completion report

For substantial tasks, prefer a structured closeout in the final summary:

- **Changed:** what was modified and why
- **Verified:** what was tested or checked, with evidence
- **Not verified:** what was not checked and why
- **Still open:** remaining required work to satisfy the current request, or `none`
- **Risks / follow-ups:** residual risks, deferred work, or known limitations

This is a recommended format for user-facing task completion, not a mandatory gate artifact. A root task-completion claim must follow the [Lead terminal decision](SKILL.md#work-cycle-ownership-recipe) and cite its actual lifecycle outcome or name the still-open required action, owning cause and resume point. A scoped specialist PASS or stage handoff does not close the root task. For pipeline handoffs, use the shared response format above.

## Gate questions

Ask these before advancing:

1. Is the artifact complete for its stage?
2. Is anything still assumed but unstated?
3. Did the stage stay within its role boundaries?
4. Are the allowed change surface and must-not-break surfaces explicit enough?
5. Is the next stage receiving only the context it truly needs?
6. Is an independent reviewer or human gate still required?
7. Is the blast radius still inside the approved change surface?
8. Has the [Lead terminal decision](SKILL.md#work-cycle-ownership-recipe) reconciled the original admitted outcome, observed actual closure when terminal, or recorded and continued the exact required next action?

Root consumes the Lead recipe's actual returned runner identities/state before formatting/truncation and its strict selected-item `--obligations-json` receipt after terminal writes/replay, acknowledging recovery metadata and revision/pending causes/action in existing status or the normal validated ledger. Logical lane release and supported host teardown/accounting follow that same owner; host retention is not silently called cleanup. Unavailable output is never a clean receipt; no acknowledgment-only ledger row is added.

## Terms and Abbreviations

- `agent-run-ledger.*`: helper script family that initializes legacy work-item ledger files and appends validated `agent-runs.jsonl` events.
- `agent-runs.jsonl`: JSONL execution ledger stored beside `status.md` for machine-readable work-item state.
- `check-work-items-state.*`: helper script family that checks every active work item under a repository root.
- `BLOCKED`: workflow state for a real missing dependency, prerequisite, or unavailable route.
- `CLI`: Command-Line Interface; a provider or tool invoked from a shell.
- `evidence`: concrete verification data such as a command, artifact path, review result, log summary, or observed output supporting a gate.
- `JSONL`: JSON Lines; one JSON object per line, used here for append-only execution events.
- `ledger`: append-only record of agent runs, gates, artifacts, and evidence for a work item.
- `PASS`: workflow state meaning the scoped artifact passed the relevant gate.
- `REVISE`: workflow state meaning the artifact must return to the same role for bounded correction.
- `QA`: Quality Assurance; verification work for tests, regressions, and acceptance criteria.
- `status.md`: human-readable recovery summary for the active work item.

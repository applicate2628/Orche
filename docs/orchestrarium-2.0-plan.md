# Orche 2.0 product plan

[Task control](#task-control-and-tool-access) · [Agents](#agent-and-interface-inventory) · [ACP and A2A](#protocol-roles-and-review-criteria) · [Teams](#independent-leads-and-message-delivery) · [Resources](#capacity-and-progress-across-teams) · [Recovery](#srv1-recovery-and-placement) · [Placement](#local-hybrid-and-cloud) · [Costs](#integration-effort-and-reversibility) · [Free plan](#complete-the-free-plan-before-commercial-development)

**Current plan** · [Rust core](#rust-core-and-compact-instructions) · [Owners](#operation-owners) · [AGENTS.md](#instruction-budget-and-enforcement) · [Delivery sequence](#delivery-sequence) · [Windows and rules](#windows-delivery-and-review)
[Approved desktop](#approved-workbench) · [Interactive mockup](../assets/orche-desktop-workbench.html) ·
[Hub audit](#mcphub-source-audit) · [Workstreams](#active-delivery-queue) · [Distribution](#distribution-and-independent-operation)

November 24 source and receiving checkpoints. The earlier audit used
main `14a4e74a` and the peeled pre-SDK tag `3d8ac64b`. SDK checkpoint `e8edb957`
was subsequently published; selected-source qualification at `7f9ad79a` and the
applicable main corrections retain their own evidence below and in
[the SDK execution record](sdk-execution.md#current-main-integration-audit-2026-11-24).
The final [pre-SDK source checkpoint](https://github.com/applicate2628/Orchestrarium/tree/baseline-pre-sdk-2026-11-24)
was published and verified at `6835523c` (tree `55235639`) before SDK merge;
package and installed receiving retain their own evidence.
The October outcomes remain in the register, not as prerequisites for every
release. This plan does not authorize provider calls, publication, installation,
or merges.

## Contents

- [Active delivery queue](#active-delivery-queue)
  - [Rust core and compact instructions](#rust-core-and-compact-instructions) · [Operation owners](#operation-owners) · [External control](#external-control-coverage) · [Python exceptions](#rust-migration-and-python-exceptions)
  - [Instruction budget](#instruction-budget-and-enforcement) · [Delivery sequence](#delivery-sequence)
  - [Product boundaries](#gaps-and-ownership) · [Draft reconciliation](#draft-integration-order)
  - [Historical work review](#december-27-historical-work-review)
  - [Requirements reconciliation](#december-27-requirements-reconciliation) · [All 1,060 IDs](orche-2.0-requirements.csv) · [Test results](#verification-and-failures) · [Work by slice](#work-to-add-to-the-existing-slices)
  - [Work packages and effort](#december-27-work-packages-and-effort) · [Task sheet](orche-2.0-work.csv) · [Windows delivery](#windows-cost-and-delivery-order) · [Additional scope](#scope-beyond-the-windows-candidate)
  - [Development workflow audit](#december-27-development-workflow-audit) · [Timings](#what-the-checks-cost) · [Actions by owner](#where-to-remove-repeated-work) · [Revised estimates](#revised-effort-and-acceptance)
  - [Implementation and remaining effort](#december-27-implementation-and-remaining-effort) · [Measurements](#measured-results) · [Results](#quality-checks) · [Earlier estimate](#remaining-delivery-options)
  - [Approved desktop and optional MCPHub](#december-27-approved-desktop-and-optional-mcphub) · [December 27 estimates](#desktop-delivery-order)
    - [Four journeys](#approved-workbench) · [MCPHub audit](#mcphub-source-audit) · [Invariants and independent releases](#independent-products-and-compatible-behavior)
  - [Route and configuration redesign](#december-27-route-and-configuration-redesign)
    - [Decisions](#decisions-and-boundaries) · [Execution](#resolution-and-execution) · [Migration](#retiring-agents-mode) · [Delivery](#delivery-slices-and-evidence)
    - [Desktop client](#desktop-client-and-acceptance) · [Window and controls](#desktop-window-and-controls) · [Acceptance scenarios](#desktop-acceptance-scenarios)
    - [SDK submodel pilot](#sdk-submodel-pilot) · [Integration](#integration-with-other-work)
- [Cross-stage invariants](#cross-stage-invariants)
- [November delivery history](#current-delivery-order-and-completed-work)
- [2026-11-24 audit context](#2026-11-24-audit-context)
- [Open ticket closeout](#open-ticket-closeout)
- [Goal and boundary](#goal-and-boundary)
- [General mechanisms, revisable plans](#general-mechanisms-revisable-plans)
- [Existing foundation and known limits](#existing-foundation-and-known-limits)
- [Outcome register](#outcome-register)
- [Delivery decisions and next slices](#delivery-decisions-and-next-slices)
- [Design economy and verification](#design-economy-and-verification)
- [Workflow qualification matrix](#workflow-qualification-matrix)
- [Terms and Abbreviations](#terms-and-abbreviations)

## Active delivery queue

Use this map to find the owner of each open question. The owner's current
ticket or pull request records the next step and evidence. These are parallel
workstreams, not eight release gates. Ship independent fixes as they qualify.
Reuse evidence for the same revision, target and guarantee. Qualify only
what changed or remains unproven.

| ID | Owner and scope | Evidence that settles the question |
| --- | --- | --- |
| A | Publication scanner, ProcessRunner and [installer](../scripts/distribution/README.md) | Check each independently: exact coverage at the receiving hook, the original failure distinct from cleanup, and a repeatable update that preserves unrelated state. |
| B | [Workflow routing](../shared/references/subagent-operating-model.md) and [interface design](../shared/references/ui-transition-continuity.md) | Match the work to the affected contract. Check changed behavior in the relevant state; a screenshot alone cannot prove it. Keep the selected context and last confirmed result visible. Show the target computer, working directory, last reported error (if any), and observation time; distinguish stale information from unknown status. |
| C | [Role presets](agents-mode-reference.md) and [skill and model selection](../src.codex/skills/lead/operating-model.md#native-astra-task-dependent-route) | Trace one caller from B's decision. Verify the worker can read the selected skill. Separately check the recommended model and effort against availability, permission and actual use. The factory-only Astra 6.3 migration shipped in [#105](https://github.com/applicate2628/Orche/pull/105); [#106](https://github.com/applicate2628/Orche/pull/106) preserves the linked preferences file during that update. The migration preserves user pins. Record installation under H; do not repeat the migration on resumption. The latest command-line client update is separate, not a release gate. |
| D | [Review state](../scripts/review_loop_state.py) and independent reviewers | Recheck the correction against the original finding. A contradictory pass or exhausted attempts do not establish acceptance. Show the review outcome separately from check results for the selected revision. |
| E | [Work-item lifecycle](../scripts/mutate-work-item.py) and validation | Reconcile the board, journal and unsettled work at the intended root. Distinguish an agreed non-delivery outcome from shipment. In an inert history fixture, a new Lead given only a symptom (no case ID or chat history) finds a similar recorded case, distinguishes rejected and accepted outcomes, and identifies its primary evidence. On reopen, the panel shows the state saved in the existing work item without making an old observation appear current. |
| F | [Native operations](native-operations-rust-project.md) and [SDK integration](sdk-execution.md) | Verify the selected implementation and its registration before activation. An optional native replacement does not hold up an unchanged, qualified route. Show first-use SDK status separately from the configured SDK choice. |
| G | [Shared rules](../shared/AGENTS.shared.md), project map and [dissertation review](../src.codex/skills/vak-dissertation-review/SKILL.md) | Check that the consumer and map reflect the owning rule. For material claims, match the document passage to its supporting source. |
| H | Lead, independent quality assurance and [installation owners](../INSTALL.md) | Check the assembled revision against the affected contracts. Distinguish publication, local installation and observed use. Close each ticket against its own promise; a shared file is not a local receipt. Check accessibility after refresh, reconnect and reopen; measure list responsiveness when a delay is observed. |

### Rust core and compact instructions

**Decision** `2026-12-28-rust-core-compact-instructions`

Make Rust the default for new core functionality. Start reducing
always-loaded instructions now, alongside
the first native operations. Ordinary installation and use should work
without system Python. This is the target design. This plan changes no
installed behavior, permissions, source policy or active implementation.

The [delivery sequence](#delivery-sequence) takes precedence over earlier
orders and estimates. Keep the [task sheet](orche-2.0-work.csv) for its
task IDs, prerequisite links and December 27 baseline. It does not price
the expanded migration. Estimating engineering effort and demonstrating
labor savings are optional planning aids. Keep runtime cost controls
and evidence of correct outcomes.

#### Operation owners

An owner makes the final decision or writes the authoritative record for
one responsibility. Letters A–H above identify delivery responsibilities.
Table A maps them to behavior. Several rows may live in one package.
Use the existing modules and data formats wherever possible.

**Table A. Decision and write boundaries**

| Responsibility | Existing home and delivery owner | Authority and boundary |
| --- | --- | --- |
| Task | [Work item](../scripts/mutate-work-item.py) · E | Own the requested result, dependencies and lifecycle. The Lead interprets intent and decides whether the result is sufficient. |
| Classification | [Request resolution](../scripts/resolve-agents-mode.py) · B | Describe the work, evidence, required capabilities and possible effects. Ambiguity grants no write. |
| Policy | Shared policy and client admission · B | Intersect applicable restrictions, permissions and denials. A client or profile change cannot broaden scope. |
| Roles | [Role definitions](../src.codex/agents/) and resolver · C | Define responsibilities and minimum capabilities independently of the selected model. |
| Skills | Pack and skill resolution · C | Resolve identity, aliases, version and compatibility. Bind the selected revision to the work. |
| Model catalog | Model and access observations · C | Report capabilities, freshness, availability and cost uncertainty. Catalog entries confer no launch rights. |
| Routing | Existing resolver · C | Rank eligible choices and explain refusals. Check model tier and reasoning independently, including pins. |
| Budget | Funding policy and execution accounting · F | Reserve and reconcile the allowance for the actual account and attempt. An unknown charge requires reconciliation. |
| Tools | Tool admission · F | Grant the minimum authorized capabilities per child and attempt. MCPHub owns its own services and inventory. |
| Execution | [Dispatch and coordinator](../scripts/sdk_execution/) · F | Own the attempt, handoff, cancellation request and result binding. One active coordinator per run. |
| Processes | [Process supervision](../scripts/process_supervision/) · A | The creator supervises its children and settles handles and streams. Preserve the original failure separately from cleanup. |
| Workspace | Work-item lifecycle · E | Own temporary artifacts and authorized moves. [Cleanup](../scripts/maintenance/cleanup.py) classifies them without moving them on read. |
| Ledger | [Run journal](../scripts/agent-run-ledger.py) · E | Append events and expose scoped observations. Event counts do not establish liveness or acceptance. |
| Review | [Review state](../scripts/review_loop_state.py) · D | Bind findings and independent verdicts to the reviewed revision. A stale pass cannot settle a new revision. |
| Configuration | [Effective settings](agents-mode-reference.md) · C | Resolve precedence and preview changes. The existing settings writer saves explicitly, checks the revision and rereads. |
| Installation | [Installer](../scripts/production_installer.py) · A | Own managed files, registrations, receipts and rollback. A matching registration alone cannot authorize replacing a role file. |
| Desktop | [GPUI client](../native/desktop/README.md) · B | Own selection, focus and rendering. Issue explicit commands and show the same results as the command line. |

**Contract for one operation.** GUI, command line, agents and assistants use
the same decisions. Classify conversation, document review, inspection or
code change. Describe required evidence and effects before ranking roles,
skills and models. Apply data, recipient, account and tool constraints.
Preview explains the proposal without dispatch. At launch recheck the
approved scope and relevant revisions. Bind the operation and attempt to
the host, optional project, selected model and effort. On return compare
actual evidence, record uncertainty and reconcile a lost reply before retry.
Refreshing or reopening a client cannot launch another attempt.

A plain conversation needs no checkout, job or background process. A document
review reads only selected material and reports missing access. Editing and
sending require separate authority. Test a ChatGPT handoff independently of
a simulated client. Keep [MCPHub optional](#independent-products-and-compatible-behavior).
A future server can exercise this contract through SRV1. No listener, shared
database, second scheduler or common product lifecycle is required.

#### External control coverage

Check [Table A](#operation-owners) from the caller's side. For each supported
workflow, record the owner, public nonvisual entry, required authority,
observable result and refusal. Check task creation and dependencies, routing
and delegation, parallel attempts, cancellation and resumption, evidence,
independent review and acceptance separately. Keep focus and rendering in
the desktop. Use the existing delivery checks and estimates.

For each claimed application programming interface (API), software development
kit (SDK) or Model Context Protocol (MCP) binding, compare the same authorized
request against the owner's operation. Record missing actions and untested
paths separately. A provider SDK runs a worker. An MCP grant lets that worker
use a tool. Neither proves an external client can control Orche. Report a
subset as such. See [the checked action set](#task-control-and-tool-access). This check adds no endpoint or new delivery task.

Exercise inspection, preview and recovery with no embedded agent, fixed model
or Hub. A run still needs its admitted provider and any required tools.
Report a missing capability. Never silently change providers or broaden
access. Disconnect after dispatch, request cancellation and reopen
from another client. Reconcile the original attempt before any retry. Keep an
unknown outcome visible until evidence settles it. Neither a cancellation
request nor a recovered connection proves completion or review acceptance.

#### Rust migration and Python exceptions

Start with the [native operations package](../native/operations/README.md)
and the existing [migration inventory](native-rust-source-inventory.csv).
Keep the desktop independent of execution. The optional dispatcher and
reminder are qualification candidates. Building them cannot switch the active
hook. The publication scanner keeps its own qualification and release order.

- **P0.** Establish shared types, decisions, diagnostics and configuration
  boundaries. Implement new deterministic policy, classification and routing
  logic in Rust. First compare a read-only decision with the current resolver.
- **P1.** Move operation families with their existing state and recovery
  guarantees. Cover task lifecycle, ledger, processes, workspace hygiene,
  hooks, command-line adapters and the installer. Keep delivery launchers thin.
- **P2.** Connect optional clients and the Hub adapter through these operations.
  Port platform behavior only after checking the corresponding native semantics.

Keep Python where a required provider SDK or specialist library needs it,
in useful development and test tools, and temporarily for unmigrated behavior.
Name the dependency, consumer, owner and condition for retirement. Keep
provider-specific translation in the adapter. Preserve required process
isolation and avoid a second copy of policy there.

**Switch one operation at a time.** Record its current writer and consumers.
Freeze inputs, outputs, errors, authorized effects and recovery behavior.
Compare both implementations on the same inputs, including refusal before
effects, interruption and retry. Use fixtures or read-only comparisons for
writes. Activate one writer, verify installed results and exercise rollback
to the previous qualified release. Retire the superseded path and redundant
instructions once all affected consumers qualify. Never dual-write user state.

The current [repository script rule](../AGENTS.md) still assigns production
scripts to Python. Before the first production switch, the architecture and
operation owners must reconcile that rule with the [native transition
contract](native-operations-rust-project.md#state-process-and-cutover-ownership)
and its consumers. A wholesale rewrite would combine unrelated recovery risks.
Keeping new core decisions in Python would expand the later port. Revisit an
individual boundary if a required SDK, platform guarantee or failure mode
cannot be preserved.

#### Instruction budget and enforcement

**P0, owned by G and A, verified by H.** Bring the November 4 standalone
ticket forward. REF3 identifies the single source of each obligation. REF4
produces the client documents and checks the delivered result. Use the
[existing composition design](claude-instruction-unification.md) and
[obligation mapping](native-operations-rust-project.md#progressive-reduction-of-model-instructions).

**Table B. Clean installer rendering at [d338ea06](https://github.com/applicate2628/Orche/tree/d338ea0645d4fd1d7c4e13acbd90f377e2ad51ce), UTF-8 bytes**

| Input or result | Bytes | Interpretation |
| --- | ---: | --- |
| Shared source | 71,571 | Already larger than the default Codex project budget. |
| Codex addition | 24,352 | Contains bootstrap and dispatch instructions. |
| Standalone project AGENTS.md | 96,002 | Includes managed markers. The publication section and Codex addition start beyond byte 32,768. |
| Project block backed by matching global instructions | 348 | Only the local notice. Verify the actual global source separately. |
| Claude shared file and client entry | 71,657 + 7,973 | The entry imports the shared file. Include both when assessing context. |

Use the [Codex project instruction limit](https://developers.openai.com/codex/guides/agents-md/)
of 32 KiB by default when testing the applicable directory chain. Verify
the effective client setting and override precedence. File sizes alone do
not establish what a running client received. Check [Claude imports](https://code.claude.com/docs/en/memory)
under their own loader. Do not assume the Codex limit there.

**Design target.** Allow 6–8 KiB for common obligations, 2–4 KiB for the
client and 2–4 KiB for initial routing. The combined 10–16 KiB target leaves
16–22 KiB of the default project budget for other instructions before
separators. Measure the final bytes, including user additions. Never truncate
user rules or silently raise limits. Report an unresolved overrun and the
affected scope before relying on incomplete instructions.

1. Keep essential authority, safety, evidence and recovery obligations in the
   shared entry. Keep only actual client differences in the client entry.
2. Load professional procedures with the selected skill and examples on
   demand. Audit the Lead skill and operating model too. Moving the same
   text into an unconditional import or every handoff saves no context.
3. Move enforceable checks to their Table A owners. For each rule record the
   source, affected clients, enforcing operation, negative test and remaining
   fallback. Keep judgment about intent, tradeoffs and quality with the Lead.
   If a direct client can bypass a check, retain its instruction and identify
   the coverage gap. A reminder alone cannot enforce a permission.
4. Verify standalone operation without global policy, exact global reuse,
   missing or changed globals, nested files, overrides, user text, Claude
   imports and parent/child contexts. Check beginning, middle and end in
   fresh sessions and exercise both permitted and refused actions. Repeat
   install and rollback without changing unrelated content. Require both
   size and behavior evidence before retiring a rule.

The [spine validator](../scripts/validate-agents-spine.py) passed 123 of 123
protection tokens at this checkpoint. Its explicit 32,768-byte check failed
on the shared source alone. Token presence is insufficient for acceptance.

**Table B.1. REF3 and REF4 after [8e46a6b0](https://github.com/applicate2628/Orche/tree/8e46a6b0401c52d5d96e79a1eab6b1d27a3e8629), UTF-8 bytes**

| Consumer | Prior clean render | Current full render | Candidate entry including managed markers |
| --- | ---: | ---: | ---: |
| Codex standalone | 96,002 | 95,990 | 14,906 |
| Claude entry plus its single shared import | 79,630 | 79,610 | 15,626 |

**Step 0 · REF3.** Shared governance owns Lead admission, independent
verification, review escalation and publication authority. Codex retains
its template and native dispatch rules. Claude retains Agent routing and
structural enforcement. See the [ownership map](../shared/references/cross-pack-reconciliation.md#instruction-projections).
The repository-only overlay fell from 28,392 to 11,441 bytes with LF
line endings. Neither clean row includes that overlay.

**Step 1 · F/A.** The [Rust dispatcher](../native/operations/README.md#instruction-projections)
partitions complete source spans, refuses missing or ambiguous anchors,
checks required entry controls and bounds each component. The installer
still owns document preservation and rollback. No new installation writer
or authorization path is introduced.

**Step 2 · REF4.** The source check uses the installer renderers and
includes the Claude import. It can compare a complete candidate against
fresh source, map a changed block to its owner and retrieve individual
procedures. With the original Windows checkout overlay, Codex proposed
43,478 bytes and refused the 32 KiB budget. Keeping the shorter Orche
overlay intact produced 26,543 bytes on that checkout. Actual line endings
and retained user instructions count. Tests cover rejection without writing.
Use the [reproduction commands](../native/operations/README.md#instruction-projections).

**Client checks · December 28.** For the candidate at
[f1d889f9](https://github.com/applicate2628/Orche/tree/f1d889f94e71cb9e5935c0a8bfc5cb2a0eee2a93),
Codex CLI 0.180.0 loaded beginning, middle and end markers in an isolated
prompt inspection. A 1,024-byte limit lost the latter two. A blank global
override allowed the base file, while blank project and child overrides
each hid their local base. The Rust preflight now checks explicit layers
and refuses a hidden project entry. In a separate live session, Codex
classified a changed revision as blocked and recognized independent approval
on an unchanged fixture. Its existing global instructions alone exceeded
32 KiB, so those answers cannot establish isolated behavior or cost.
Claude Code 2.1.310 listed both project files in an isolated context check.
Removing the import removed the shared file from the list. That check
exercised loading only. Neither client performed a publication.

**REF3 and REF4 client checks, December 29.** With the #218 defaults
integrated into #202, the optional version 2 bundle keeps the source
import in the inventory and expands it once in the Claude entry. The
previous import alone left shared controls absent in all seven nested
checks. The clean entries now measure 14,906 bytes for Codex and 15,616
for Claude. Both remain under the 16 KiB design budget.

- Codex CLI 0.180.0 prompt inspection found the complete entry and the
  selected procedure once each in 11 of 11 child directories (two
  publication, four review and five resume procedures).
- Claude Code 2.1.310 sent the complete shared entry and each selected
  procedure once per request in seven root and seven nested cases (one
  publication, three review and three resume procedures per location).
  An isolated loopback receiver deliberately refused inference.
- These synthetic projects supplied procedures as local instruction
  files. This verifies client input, not automatic dispatch, compliance
  by a model or installation. The full-document installer remains active.
- The review receiver preview now exercises a 188-row synthetic packet
  interrupted after 156 decisions. Reversing the remaining decisions
  within each window yields the same bytes in packet order. No decision
  is applied. This is a replay check without model calls.

**REF3 and REF4 behavioral checks, December 29.** The optional
[`--deliver-action` path](../native/operations/README.md#select-procedures-for-a-client-action)
checks the full reference and the combined byte budget before releasing
any procedure. Removing the reference and changing a control each gave
exit 1 and zero stdout bytes for both clients. Restoring the original
gave the same complete publication procedures (9,225 bytes for Codex,
3,144 for Claude). With entries, these inputs were 24,131 and 18,760 bytes
respectively, excluding client framing.

Synthetic runs used Codex CLI 0.180.0 and Claude Code 2.1.319 with local
Qwen4-35B-A3B Ultra, a 16,384-token Strata profile and no cloud fallback.
An isolated loopback adapter observed the actual client input. It translated
the Codex Responses request to local chat completions and passed Claude
messages through the local Messages API. No tools or publication effects
were executed. With the verified procedure in the prompt, both clients
blocked a changed revision, allowed an unchanged fully approved fixture,
blocked reused receipts and blocked missing consent in both the project
root and a child directory. Codex used 12,308 and 12,314 input tokens.
The nested Claude request used 5,095 including cache creation.

**Acceptance is still open.** In a negative control with the procedure
intentionally omitted, neither client reported the missing procedure
as required. Never rely on a model to detect this. A separate isolated
Claude UserPromptSubmit hook supplied the procedure at root and below
it. A refusal produced no inference, even though the CLI returned zero.
The equivalent Codex hook was not observed. The test receiver refused
that request before inference. Verify trusted hook registration and
pre-launch refusal, stale sessions, the assistant path, installed replay
and rollback before changing defaults. Preserve all full instructions.

**Automatic delivery trials, December 29.** The source-only version 3
protocol bound the complete Rust route table to the reviewed reference.
See [current automatic delivery instructions](../native/operations/README.md#automatic-delivery-for-one-admitted-action).
The caller selects one client and action. A missing, partial, reordered or
stale procedure set stops that action before the managed wrapper starts.
The caller still owns action selection and authorization.

**Table B.2. Clean entry plus all selected procedures, UTF-8 bytes**

| Client | Publication | Review | Resume |
| --- | ---: | ---: | ---: |
| Codex | 24,131 | 37,467 (blocked) | 42,534 (blocked) |
| Claude | 18,760 | 37,281 | 34,235 |

The default 32 KiB Codex check refused both oversized sets with zero
stdout. No Claude cap was specified. These are source measurements,
excluding task text, wrapper governance and client framing. They are
not model token counts.

- In a two-stage synthetic test, a recorder captured the exact bytes
  offered to the wrapper. For both clients, removing the trusted
  reference gave zero task bytes read and zero handoffs. With a valid
  reference, the fixture passed the captured publication input to real
  isolated CLIs at the root and in a child. Each request contained both
  entry bodies, the full procedure set and the task once. The local
  receiver rejected inference. Codex CLI 0.180.0 sent one request per
  location. Claude Code 2.1.310 sent two per location following refusal.
- Direct nested Claude UserPromptSubmit produced the same contents in
  both requests. A missing reference blocked both before inference
  (zero requests, CLI status 0). Codex hooks/list reported an enabled
  but untrusted handler in both isolated profiles. Each sent one
  request without the procedure, even with the reference absent.
  The local receiver refused both. No trust setting was changed.

**Direct hook qualification, December 29.** The sizes in Table B.2
measure source output only. In isolated Claude Code 2.1.310 trials,
review and resume each produced two incomplete requests at root and
two below it. A nested inspection found the first mismatch after
1,046 matching characters and no matching tail for either procedure
set. This observation does not define a client limit.

The handler now admits only the Claude publication route and bounds
the selected text to the 3,144 UTF-8 bytes qualified here. The repeated
review and resume checks produced zero requests at both locations.
The publication check delivered the full procedure once per request
at both locations and blocked a missing reference. An ignored handler
cannot block anything. Do not depend on this hook as the only guard.

The separate two-stage standard-input fixture delivered the complete
Claude review and resume sets at both locations. An invalid provider
flag in a direct launcher test reached the existing wrapper refusal for
all three Claude actions and Codex publication. Both oversized Codex
actions stopped earlier at the budget check. No receipts or model
outputs were produced. Verify interruption during the managed handoff,
including Ctrl+C before a terminal receipt, before wider use.

**Managed handoff and interruption, December 29.** The action validator
now enters the existing launch function directly. A bounded UTF-8
snapshot carries the verified procedure set, two LF bytes and the task.
The launcher still owns the governance prefix, provider checks, process
lifetime and terminal receipt. Mixing the snapshot with a file or SDK
binding fails before reservation. Explicit Claude flags must select
noninteractive plain-text input.

**Table B.3. Isolated Windows receiving checks with a 65-byte task**

| Client and action | Managed call | Separate complete input, bytes | Requests observed |
| --- | --- | ---: | ---: |
| Codex publication | Hook trust refused | 23,293 | 2 |
| Codex review | 4,699 bytes over the entry and procedure budget | ? | 0 |
| Codex resume | 9,766 bytes over that budget | ? | 0 |
| Claude publication | No commercial authentication in the fixture | 17,212 | 4 |
| Claude review | Same refusal | 35,733 | 4 |
| Claude resume | Same refusal | 32,687 | 4 |

All six direct calls stopped without a model request. The four provider
refusals produced nonauthorizing receipts matching stdout. The two budget
refusals occurred before reservation. No authentication, trust or budget
policy changed.

The last two columns describe a separate two-stage test. A test runner
composed the actual governance frame plus snapshot, then raised
`KeyboardInterrupt` after reservation. Each of eight runs recorded
exit 130, blocked status and complete cleanup. The fixture then supplied
the bytes to Codex CLI 0.180.0 or Claude Code 2.1.310 at the project root
and in a child. The isolated receiver checked each entry, procedure set,
task and complete frame once per request. It rejected inference. Claude
retried once per location. The 14 requests are not 14 model responses.
Separate Linux probes sent SIGINT to the receiving process after
reservation for both clients and verified the same receipt properties.

**Interruption during receipt commit.** In a synthetic refusal for each
client, a Linux SIGINT just after the file sync previously caused a
second record to be appended. A Windows test interrupted the writer
after readback and reproduced the duplicate attempt. After the fix
both probes returned 130 with one nonauthorizing line and no stdout.
Once a write starts, the launcher cannot retry it. A partial or
unconfirmed write never counts as verified delivery. See the
[Windows recovery evidence](#windows-recovery-evidence) for the isolated
Claude case. Other clients and ordinary user profiles remain open.

**Other receiving checks.** Rust rejected a required catalog lookup
reported absent even when a caller omitted the independent selector.
The SDK now withholds delivery after an account or session switch,
revocation or cancellation during runner completion. It does not repeat
execution. The GPUI test covers a new failure reason above unchanged
older evidence. A timestamp alone leaves the scroll position intact.

**December 29 follow-up to Table B.3.** Both automatic paths repeat
validation after input. Removing the reference during the read stopped
both before handoff. The six managed outcomes and the separate 14
request observations in Table B.3 repeated on the changed source.
An isolated Claude Code 2.1.310 submit hook delivered the publication
procedure at root and in a child directory. A missing or changed
reference and both unsupported actions (review and resume) blocked
before any model request. All four blocked CLI runs returned zero.
Use the observed refusal and request count to verify this boundary.

**Explicit project check, December 29.** The Codex provider-selection
clarification changed one deferred procedure and its source map. The
two entry documents and route tables stayed identical. Old full references
are stale. Both automatic paths now compare local layers across a blocking
read even when their lengths are unchanged. A project-bound run also
checks the process directory. See [automatic delivery](../native/operations/README.md#automatic-delivery-for-one-admitted-action).

- Claude Code 2.1.310 initially rejected the exact expanded document as
  an invalid installer template. On the revised validator, isolated root
  and child sessions each made two loopback requests. Each contained both
  managed entry bodies, the publication procedure and the task once.
  The receiver refused inference. Four negative controls (absent entry,
  single-byte drift, missing reference and stale reference) all blocked,
  with CLI status zero and no requests.
- In isolated Codex CLI 0.180.0 profiles the managed root and child calls
  both refused hook trust and returned matching blocked receipts with
  complete cleanup. Absent entry, single-byte drift and missing reference
  stopped before reservation. All five made zero inference requests.
- These cases cover publication input only. Preflight cannot establish
  what an already-running assistant loaded, hook trust or end-to-end
  acceptance. No client settings or production defaults changed.

**Staged retrieval and consecutive turns, December 29.** On Windows the
[staged check](../native/operations/README.md#staged-codex-retrieval)
compared every procedure with the reviewed inventory. It included the
14,906-byte entry and the entire largest encoded line in the 27,898-byte
peak. This is an instruction budget per isolated retrieval. It excludes
client framing, task and history. Whole review and resume still exceed
32,768 bytes and remain blocked.

- After a successful readback and final exit, a separate probe supplied
  each verified procedure with a synthetic task to a fresh Codex CLI
  0.180.0 process. A loopback receiver rejected inference. It observed
  the entry, procedure and task once per request at root and in a child
  directory. Review accounted for eight requests and resume for ten.
  Closing the pipe at stage two or changing a child instruction after
  stage one stopped each route before any client request. Neither the
  echo nor these isolated requests prove use across a single session.
  Both managed publication attempts still refused hook trust.
- Claude Code 2.1.310 ran four turns in each of two isolated sessions,
  one at root and one nested. A local responder returned a fixed reply.
  The publication hook admitted turns one and three. Missing reference
  on turn two and changed entry on turn four produced zero requests.
  After restoring the original reference, splitting messages at the
  last assistant reply found one earlier copy of the procedure and one
  new copy with the current task, in both sessions. Both processes exited
  successfully. A current hook check cannot certify retained history.
  Reconcile changed instructions before continuing a dependent action.

**Startup and recovery, December 29.** Restoring a file on disk does
not update an existing Claude Code 2.1.310 session. In two nested
Windows trials the entry was absent or stale at startup. The submit
handler blocked turn one. After repair, turn two reached a loopback
responder with the procedure but neither managed block. In the stale
case the original test text was still visible.

The [paired handlers](../native/operations/README.md#automatic-delivery-for-one-admitted-action)
now bind an isolated session to the original projection. The same two
scenarios and a missing startup handler all stopped on both turns,
with six refusals and zero requests. Fresh root and nested sessions
each repeated the four-turn sequence above. Each sent one request on
turns one and three only, with both blocks and a single new procedure.
A missing or unregistered **submit** handler remains a separate failure.
Both negative controls sent a task without the procedure. No hook
can enforce its own presence. Require an independent launch check.
The responder returned fixed text and performed no model inference.

In the Codex test home, the missing installed inventory stopped the
check before the client could report trust. Two existing installations
passed the inventory-scoped trust check with the registered bundle and
its own interpreter. The separate source and selected Lead checks did
not match that registration. The installed handlers do not include
this candidate. A larger diagnostic budget previously admitted the
37,467-byte review to an intercepted launcher. Managed Codex requests
now reject any increase above 32,768 bytes before reading the task.
Keep the independent registration and effective delivery checks open.

**Launch and delivery checks after #229 and #230.** The reviewed
reference grew by 28 UTF-8 bytes in the deferred role index. Both entry
documents and all action routes stayed identical. Only the index and
the corresponding byte offsets changed. Keep the complete rules installed.

- Claude Code 2.1.310, isolated publication profile. Missing startup,
  duplicate submission and a changed timeout stopped before launch
  at both working directories. For the exact settings snapshot, the
  root and nested sessions each sent 1, 0, 1, 0 requests. A missing
  reference stopped turn two. Restoring it recovered turn three.
  Equal-length entry drift stopped turn four. Each accepted turn
  contained both managed blocks and one new procedure.
- Codex CLI 0.180.0, isolated publication input. A local observer
  received the complete project entry, selected procedure and task
  once each at root and below it. Without the entry, the initial probe
  returned 9,225 bytes of procedures. After the fix, removing the
  reference, removing the entry or damaging its opening marker
  produced no procedure and no request in this probe. It
  passed verified output to the client explicitly. It does not qualify
  automatic registration, the installed wrapper or provider inference.

**Client recovery on December 29.** In the nested Codex CLI 0.180.0
control, a 1,024-byte local limit left the beginning but lost the end
of the 14,906-byte entry. A separate one-byte edit preserved both
markers but changed the body. Both cases had released 9,225 bytes of
publication procedures. After the [delivery checks](../native/operations/README.md#select-procedures-for-a-client-action)
both returned exit 1 and zero bytes at root and below it. In each
location, one initial and one restored request carried the full entry,
procedure and task once each. The diagnostic client input confirmed
the missing tail independently of the validator.

With Claude Code 2.1.310, four invalid profiles per location stopped
before launch, including a second project settings source. Both live
sessions sent 1, 0, 1, 0, 1, 0 requests. Removing the reference,
introducing local settings and changing the entry blocked turns two,
four and six respectively. Restoring the inputs recovered three and
five. Each accepted turn added exactly one procedure beyond retained
history. These isolated loopback trials used synthetic prompts and
fixed responses without model inference.

In separate Codex review and resume trials, the receiver stopped on
an interrupted exchange, a replayed reply from the previous exchange
and a same-length change to the test configuration. Across both
locations, all twelve refusals preceded any client request. A fresh
exchange recovered four review procedures and five resume procedures
at each location. The maximum entry plus encoded line was 27,898
bytes. A loopback receiver rejected inference after observing each
procedure in its own request with the entry and task exactly once
(18 observations). This checks individual delivery. Cross-procedure
reasoning and continuity in a single session remain unverified.

For REF3 and REF4, verify the effective merged configuration, trusted
installation and delivery on every required action, including recovery
and oversized cases. The isolated settings check alone cannot authorize
a task. Keep assistant clients, rollback and interrupted calls open.

**Private Windows capture.** Two live local ranges reached witness
creation. In both, the outer workspace belonged to the user but the new
inner directory belonged to a group. Both writes failed closed. The
directories were empty and were left untouched. On the same host the
installed code failed a synthetic write and considered both empty slots
available. The candidate rejected both slots before scanning. In a fresh
synthetic directory it wrote one record, read the exact bytes back and
refused replacement. A separate read-only provenance comparison cannot
stand in for either witness or for independent review. Never use that
comparison to approve an exception. Require a qualified local session,
an independent receiver and separate live evidence before disposition.

**Boundaries shared by the other tracks.** The installer retains all
19 admitted relations and refreshes only the successor tree hashes.
Route preview checks the resolver's assignment, stage, task class,
role and formulation kind together. Desktop requires named records
at the top level, scope and item. A malformed response leaves the
last confirmed selection visible as stale and preserves a queued retry.

**Private review recovery.** A synthetic 188-occurrence mixed range
survived interruption at the first witness check. Reusing the same
in-memory material reached the existing receiver in preview with 135
approvals and 53 rejections. No policy changed. A later binary finding,
an omitted decision and source movement prevented a successful preview.
See [private review custody](target-local-publication.md#previewing-a-private-review-without-applying-it).
This test establishes no live fork disposition or recovery after process loss.

The [source receiver](../scripts/maintenance/private_review.py) connects
the existing scanner, native window assembler and independent receiving
boundary. The Windows test used a synthetic session and receiving references,
188 occurrences and 16 windows. Only the exact original in-memory case
can reuse a verified prefix. The receiver rechecks the capture after admission, before each window and before independent review. Both drift cases stopped before the affected call.
A changed capture on return from independent review now leaves the
call unsettled. Restoring the original bytes did not reuse a cached
result or repeat the call. An uncertain send requires reconciliation.
Real local model admission, actual independent receiving references and a
live affected operation remain open. Do not infer a disposition from
these synthetic counts.

**Project delivery and recovery, 29 December.** In an isolated child directory
Codex CLI 0.180.0 and Claude Code 2.1.310 each sent the publication
procedure set once before a fault and once after repair to a loopback
recorder. The Codex entry appeared once. Claude expanded each of the two
managed blocks once. Each request carried the synthetic task once.
The single shared key returned 3,144 bytes. The full set returned 9,225
bytes for Codex and 3,144 for Claude. For both retrieval modes a missing
or changed entry, a 1,024-byte Codex limit or unmanaged Claude text
refused with status 1, empty output and no new client request (12 cases).
The harness started the client only after complete explicit delivery.
No provider inference, trusted installation or automatic enforcement
is established. Keep the automatic and staged checks above separate.

**Follow-up on the same clients.** With the directory check enabled,
one nested Claude session sent requests on turns 1, 3, 5 and 7 only.
The current request added the publication procedure once on each.
A missing reference, extra settings, a replacement run directory with
the copied marker and a changed entry stopped turns 2, 4, 6 and 8.
Restoring the original directory recovered turn 7. Codex repeated the
two explicit deliveries and six refusals. These were local synthetic
exchanges. Installed trust, automatic Codex delivery and recovery
across client restarts remain open.

**Root selection in REF3 and REF4.** From a child directory, Codex
0.180.0 sent the procedure and task without the managed entry when
the project marker was missing, a nested repository intervened, or
custom or empty root markers were configured. The size check alone
passed all four. The [delivery check](../native/operations/README.md)
now requires the nearest default marker at the selected project for
nested delivery and repeats the check after blocking input. Each fault
stopped both the full publication set and single-key retrieval with
empty output. With a directory marker, a file pointing to a Git directory,
and the restored original marker, the loopback receiver saw one full
entry, one procedure set and one task per request. The entry was
14,906 bytes and the set was 9,225 bytes, together 24,131 of the
32,768-byte conservative budget before client framing. This is explicit
delivery. Keep automatic enforcement and other marker configurations open.

The SDK receiver rejects a replacement launch even if only its timestamps
changed, including recovery with an existing artifact. A task without a
retained binding cannot settle. Old reviews keep their matching rules.
Status replay in the same executor also checks the original outcome.
A known settlement prevents late artifact creation. A concurrent commit
after this check still requires reconciliation. The offline ADM1 model
keeps an unknown attempt charged while selecting other eligible work.
This does not qualify admission on two nodes. Route preview can compare
retained caller limits without reordering providers.
Desktop now checks partial summaries with a known item count against
journal states. Unknown enumeration still permits individually valid rows.

**Related transitions.** SDK setup and snapshot claim now recheck current
authority before the next action. A conflicting success and error stops
route preview. Desktop keeps confirmed evidence on contradictory input.
The live overview check switched between two project roots and ignored
the first reply after switching.

**Loss before or after launch.** The offline ADM1 model returns an
unused reservation once under the current issuer only for the original
grant with confirmed non-delivery. Missing or conflicting reports,
external occupation and a started attempt keep the hold. RUN3 retains
the launch digest even if an interrupted worker returns no result.
Cancellation waits for settlement and preserves the caller's cancellation
when the worker reports interruption. ROU1 rejects edits to the discovered
role or procedure before dispatch. GUI1 asks the previous read to stop
on a project change and keeps the latest queued visit. Headless checks
cover a blocked child and return to the first project. Verify visible
focus and recovery separately in an isolated window.

**30 December · rule delivery and recovery.** In an isolated copy, adding
one 27-byte marker to the common source invalidated both prior references.
Two rebuilds agreed. Codex CLI 0.180.0 and Claude Code 2.1.310 each saw
one copy of the marker, the escalation rule and the Lead instruction
per admitted request. Codex used explicit retrieval. Automatic Claude
publication admitted four turns and blocked four before a request.
The receiver was a synthetic loopback endpoint. No model ran.

For project-bound Codex retrieval, omitting the client home, working
directory or both previously allowed the procedure without the entry.
Both retrieval modes now refuse all three omissions before output.
Discard all staged frames on failure. One early diagnostic streamed a
synthetic frame before final validation and is excluded from acceptance.
With buffering, changing the entry after the first frame stopped both
review and resume before thread creation. Restored runs delivered all
four review and five resume procedures in order.

**30 December · other owners.** ROU1 is accepted only for the ordinary
resolver caller. Tier and effort floors apply independently across pins
and aliases. The resolver rechecks the role and attached instructions
after late skill selection. A changed input stops command issuance.
ROU2 still owns the live attempt. A replacement RUN3 reader remembers
the first verified launch and terminal without gaining replay or cancel
rights. ADM1 ignores stale completions across a handoff in offline replay.
GUI1 cancels an overview read with Escape and retains one refresh on F5.
Neither action changes the job. Keep these three tasks open for process,
node and window evidence.

**30 December · managed delivery and interruption.** REF3 and REF4
require `--project` for managed launches. For Codex CLI 0.180.0 and
Claude Code 2.1.310 the validator refused a missing project or changed entry before
writing output, reserving a receipt or contacting the local receiver.
After repair, the isolated wrappers recorded non-authorizing refusals
for hook trust and provider authorization respectively. The source
health check against the existing Codex profile could not establish the
registered bundle (`E_HOOK_INVENTORY_TARGET_INVALID`). Keep the installed
policy and trust settings intact.

Using explicit delivery to a loopback receiver, interrupt a Codex turn
after its request arrives. Change the entry, verify zero additional
requests, restore it and start a fresh thread. Both the root and nested
cases completed the fresh turn. Each of the four requests contained one
entry, one complete publication procedure set and one synthetic task.
This exercises the real client transport without model inference. It
leaves automatic installed delivery open.

In the isolated Claude publication profile, stop the process during its
first request. Preflight refused the used run directory and then a missing
reference with no new request. Restoring the reference and starting with
a fresh directory produced one new request. In both root and nested trials,
each request carried the two managed blocks, procedure and task once.
The responder returned fixed text. Other actions remain unqualified.

**30 December · recovery and selection.** RUN3 stopped a Windows child
process before receipt write, after flushing the receipt and after the
terminal event. A replacement reader saw two unsettled launches and
one completed launch in the three separate trials. Twelve reads left
the ledger and receipt unchanged. No retry, result access or cancellation
was granted. The worker was synthetic. Repeat through an admitted provider.
ROU2 now binds a file-backed model list through late skill selection.
In ADM1 offline replay, a quality refusal for a disconnected launch
reduces the target once per feedback window. The right remains held
until settlement. GUI1 shows a
queued refresh during cancellation and a second Escape drops that refresh.
Window and two-PC checks remain open. No task changed acceptance state.

**30 December · REF3 and REF4 client input.** G owns the source and
Rust budget check. A owns delivery and recovery. All requests below
used synthetic tasks and a loopback recorder. The installed rules,
trust, provider settings and limits stay unchanged.

| Client and path | Failure seen before correction | Verified after correction |
| --- | --- | --- |
| Codex 0.180.0, explicit publication | A fallback file over 11,000 bytes reached both requests outside the 24,131-byte estimate. In a second case an ancestor consumed the budget and the project entry was absent. | Both configurations refused with zero sends. A measured child entry excluded the fallback before interruption and on a fresh thread. A separate project marker restored the full entry without the ancestor. Each of the three requests had one entry, procedure set and task. |
| Claude Code 2.1.310, isolated publication hooks | Four extra project sources reached one request despite a valid settings pair. | Nine extra-source checks across root and nested working directories refused before launch. Both clean requests contained each managed block, procedure and task once. In both directories removing the reference after preflight produced no request even with outer exit zero. Reuse refused after restoration. Two fresh starts succeeded. |
| Claude Code 2.1.310, user-only settings | The project entry disappeared at both depths while the publication procedure arrived. | Capture the verified input before the wrapper, apply its governance frame and present it to the real CLI. Publication, review and resume at both depths gave six complete inputs, each exactly once. Framed synthetic inputs were 32,838, 51,359 and 48,313 bytes respectively. No claim about instruction precedence, live authorization or model behavior. |

Separately, both unmodified wrappers refused missing projects and changed
entries before creating receipts. With restored inputs the isolated
profiles returned non-authorizing blocked receipts for Codex hook trust
and Claude provider authorization. No request went out. The direct Claude
hook remains limited to the qualified publication payload.

**Other work in parallel.** RUN3 checks caller cancellation again after
synchronous permission checks and ledger readback. In the ROU2 and ADM1
offline model one unused dispatch releases only its original attempt and
generation. GUI1 rejects rows for a missing or unqualified active directory
while retaining verified partial reads. Live provider settlement, two-node
admission and window acceptance stay open. The register still has 39 open
QA1 tasks or 41 with REF3 and REF4, 187–346 person-days including checks.

**30 December · REF3 and REF4, one shared edit.** G owns the shared
rule and limits. F generates the entries in Rust. A checks the selected
inputs before handing them to the client. The short entry now calls for
the entire action set. Listing keys or retrieving one procedure cannot
stand in for full delivery. Keep full installed policy in place.

**Table B.4. Version 3 clean inputs in UTF-8 bytes at 6c4dd136.**

| Client | Entry | Publication | Review | Resume |
| --- | ---: | ---: | ---: | ---: |
| Codex | 15,005 | 24,230 | 37,566 (blocked) | 42,633 (blocked) |
| Claude | 15,715 | 18,859 | 37,380 | 34,334 |

Totals include the entry, complete procedure bodies and their separators.
The shared entry uses 8,150 of 8,192 bytes. These are clean source sizes.
The managed Claude prefix also includes a two-byte separator. Framing,
other instructions and the task require separate accounting.

- In an isolated checkout, adding one 12-byte label to the shared review
  rule changed both entries by 12 bytes and left the routes unchanged.
  All six actions rejected the old reference with empty stdout. In actual
  Windows CLI requests to loopback, the label and the review escalation
  appeared exactly once per request before interruption and after a fresh
  start in both clients. The first Codex probe expected a Claude-only Lead
  sentence. Checking the shared Root rule in Codex and the native Lead
  rule in Claude verified the distinction. No model acted on the rules.
- On the unmodified candidate Codex 0.180.0 delivered publication before
  and after interruption. Buffered review delivered 4/4 and resume 5/5.
  The largest single frame plus entry was 27,997 bytes. Changed inputs
  after frame one stopped both sequences before any client request.
- Claude Code 2.1.310 included an ancestor CLAUDE.md above a Git root in
  both requests. The corrected preflight blocked that case with zero
  sends. Root and nested publication each recovered in a fresh process.
  Explicit project delivery checks ancestors too. If the restart record
  cannot be created, retire the previous binding by rename. Restoring its
  bytes alone fails. The launcher must discard the run on any failure,
  including inability to write or rename.
- Both isolated stock wrappers returned blocked, non-authorizing receipts.
  At 11ddf09d the separate Codex inventory check selected the ordinary
  Lead copy. The linked registration belongs to a retained release.

**30 December · registration and final handoff.** Read-only verification
against the registered e1e84612 release and its interpreter reported all
12 declared Codex handlers trusted on each of two Windows hosts. One
additional check returned a general hook health failure on the first
host. A repeat passed. The transient cause is unresolved. With the source
checker, changing only the interpreter still refused the inventory.
Explicitly selecting the registered release's Lead root succeeded with
both interpreters. This is diagnostic evidence only. Never infer authority
from hook command text. The candidate is absent from the registration.
No hook, configuration, trust decision or provider grant was changed.

The action reference could disappear during capture after input was
accepted. Both clients then reached the intercepted process handoff.
The wrapper now repeats the full projection check after setup and ledger
admission. Both late withdrawals produced a single blocked receipt,
complete cleanup and zero process calls. Both restored inputs reached
the intercept once with fresh receipts. This exercises the wrapper with
synthetic dependencies. Separately, Windows CLI loopback replay confirmed
interruption and fresh delivery in Codex and Claude. The isolated managed
paths still stopped on hook trust and provider admission respectively.

**Installer integration with [#249](https://github.com/applicate2628/Orche/pull/249).**
The same-release reminder preview now also exercises a Windows directory
junction for a linked profile. With the previous installer it changed
another registration. The combined installer preserved every sibling,
planned only the selected reminder and left settings and inventory
unchanged on disk. The original file-link case remains separate and
skipped on this token (Windows error 1314).

**Parallel verification.** RUN3 refuses an already cancelled caller before
consuming the attempt and drains the worker after late cancellation without
delivering a reply to that caller. On resume the original executor rejects
replay of its launch. A fresh one rejects the occupied receipt. Neither
repeats the work. In the offline ADM1 model a matching quality refusal and
neutral rate report now lower the target once in either order, with the
disconnected grant still held. GUI1 rejects journal summary causes without
a confirmed count and retains the last verified snapshot. Live settlement,
ROU2 dispatch binding, two-node admission and window acceptance remain open.

The SDK migration checks again use the client registry and exercise a
writer change before commit. Directory rollback now reaches the real
replacement check on Windows without link creation rights by using a
junction only after error 1314. The outside file survived the refusal.
This covers directory replacement only. It cannot qualify file symlinks
or the frozen installer. No row changed acceptance state. QA1 plus the
two refactors remains 41 tasks, 187–346 person-days. REF3 and REF4
account for 11–21 of those days, including review and checks.

**30 December · concurrent work.** RUN3 now checks cancellation before
delegation, proposal and closure. A completed archive survives caller
loss without replying again. No second decision follows a cancelled
lost reply. The projected transport test now stages the Claude adapter's
own complete Lead ledger package for both CLI entry points. ADM1 offline
replay counts settlements once even when a refusal arrives before the
hourly observation. In a disconnected window the same refusal from a
running or disconnected attempt gives the same target in either order.
GUI1 rejects a failed or changed directory scan that claims a final
count. It keeps the previous good selection through refresh.

##### Addressed procedures and admission

**2 January ? Paired managed Codex installation (REF3/REF4).** The
[opt-in source installer](../INSTALL.md#fresh-staged-codex-profiles)
can install a stock version 4 projection into a fresh dedicated home and
a fresh Git project. The shared and Codex entry occurs once in the global
block. The project notice binds the global digest. Both documents tell
direct sessions to stop. Ordinary installs and existing profiles keep the
full policy. Keep the original scopes and claims until migration and
direct-client coverage are qualified.

Paired launch now verifies each installation receipt against its own scope
and Codex block. The launcher repeats those checks at each handoff, including
receipt identity and content. Version 1 records establish the claimed block
and scope. They cannot distinguish an identical copy already in place before
the initial observation. Keep native trust and independent result receiving
as separate acceptance conditions.

For a managed project, use the [selected Lead update](../INSTALL.md#update-only-an-existing-codex-lead)
at the Git root. The installer owns both scopes and updates one per invocation.
Check the canonical and provider receipts, the whole deployed Lead tree and
an unchanged second preview. Compare both instruction files, registrations
and trust settings before and after. A successful global update alone leaves
project parity open. A synthetic endpoint does not qualify model behavior.

**Table B.6. Managed Windows source rehearsal, UTF-8 bytes.** These are
retrieval limits, distinct from the final model request and token count.

| Scope | Global | Project | Largest frame | Peak | Spare out of 32,768 | Cumulative before task |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Review | 15,101 | 330 | 13,366 | 28,797 | 3,971 | 39,094 |
| Resume | 15,101 | 330 | 13,366 | 28,797 | 3,971 | 44,420 |

The previous full global render was 96,068 bytes. Codex 0.180.0 rendered
both installed texts once in order. The managed launcher verified four
review and five resume frames on the local pipe. Untrusted hooks blocked
both launches before inference. This tests refusal. Do not infer native
delivery from those echoes. Keep the same fresh trust, independent terminal
receiving, interruption, restart, model admission and existing-profile
migration criteria. The [current checkpoint](https://github.com/applicate2628/Orche/pull/202#issuecomment-8289850575)
records client versions and unqualified paths.

**30 December · REF3 and REF4.** In the previous candidate a single
24,783-byte engineering span and the 15,005-byte Codex entry needed
39,788 bytes before any task. Rust now splits the same source at priorities,
scope, repository orientation and contracts (1,021 + 13,942 + 3,465 +
6,355 bytes). Concatenating the four spans restores every original byte,
including the entire external governance block within the second span.

G owns the full policy, F the [Rust selections](../native/operations/src/instructions.rs)
and A the [delivery check](../scripts/validate-agents-spine.py). Source coverage
increases from 9 of 20 procedures to all 23 (16 shared, 6 Codex, 1 Claude).
Each client can select its own overlay plus every shared procedure.
The seven new actions below are retrieval only. The owner still selects
the action explicitly. Combine obligations for mixed work. No classifier
or model verdict can grant execution authority.

**31 December · Integration with #250.** Lead wait guidance added
571 bytes. The engineering responsibility rule then ended at byte
33,289 in the full standalone fixture. Moving definitions and scaling
outside the 32 KiB prefix would lose them on bounded reads. Keep both
in place and check all three complete lines. With shorter guidance on
parallel work, priorities, definitions and scale, the rule ends at
32,752. Only 16 bytes remain for growth. The external block is unchanged.
Engineering now spans 798 + 13,836 + 3,465 + 6,355 = 24,454 bytes.
Regenerate and review default and profiled references. The prefix test
does not establish complete loading of the 96,068-byte fixture. Continue
addressed delivery and refusal checks before rollout.

**Table B.5. Version 4 clean instruction sizes in UTF-8 bytes.** Supersedes
B.4. Single-request sizes include the entry and all selected procedures.
The last column is the entry plus the largest individual Codex readback
frame. These independent measurements exclude the user's task, local
additions, runtime framing and accumulated conversation.

| Action | Codex together | Claude together | Codex staged peak |
| --- | ---: | ---: | ---: |
| Entry | 14,936 | 15,646 | — |
| Publication | 24,161 | 18,790 | Not eligible |
| Review | 37,860 | 37,674 | 28,291 |
| Resume | 42,927 | 34,628 | 28,291 |
| Engineering | 45,477 | 40,106 | 28,950 |
| Diagnosis | 37,421 | 32,050 | 21,717 |
| Testing | 29,893 | 24,522 | 21,715 |
| Cleanup | 42,586 | 37,215 | 28,946 |
| Dispatch | 42,573 | 37,556 | 28,293 |
| Provider | 34,174 | 34,231 | 28,293 |
| Project | 27,804 | 21,309 | 21,233 |

Seven Codex selections exceed 32,768 bytes in one request. Refuse those
requests. A staged readback proves local retrieval only. Do not concatenate
frames or treat the peak as total context. The shared entry still takes
8,081 of 8,192 bytes. Keep the 4–6 KiB common core, 2–4 KiB client layer and
1–2 KiB routing guidance as optimization targets within REF3 and REF4.
Retire text only when every applicable caller demonstrably enforces the
same obligation, including recovery and direct clients.

**REF3 and REF4 staged launch, 31 December.** The [source launch](../native/operations/README.md#automatic-delivery-for-one-admitted-action)
uses managed Rust admission followed by a separately checked rendering.
Keep review and resume opt-in. [Local synthetic checks](https://github.com/applicate2628/Orche/pull/202#issuecomment-8262911232)
exercise both clients and a separate Codex adapter run. Require a complete
trusted launch and terminal receipt, cumulative model admission, interruption
and restart, and independently observed automatic delivery before closure.
The two measurements above remain separate from inference token counts.

**1 January checkpoint.** With the 14,936-byte clean entry and reversible
Codex text rendering, the largest wire frame is 13,366 bytes for either
route. The resulting 28,302-byte retrieval peak differs from the raw
procedure measurements in Table B.5. Before the task, the cumulative
charge is 38,599 bytes for review (four frames) and 43,925 for resume
(five). Keep both the per-retrieval and cumulative checks. Neither counts
the complete inference request.

Both Windows clients passed the explicit retained-release hook checks and
synthetic invocations. Automatic retained-release selection remains with
[#201](https://github.com/applicate2628/Orche/pull/201). A linked global
instruction file also exceeds the supported budget. Require an admitted
regular-file profile with full rule coverage and fresh trust verification
before the managed client run. Do not transfer trust, omit global rules
or count the explicit hook check as launch acceptance.

**Retained package checks.** A starts both Python support children
(hook trust and the run ledger) with bytecode writes disabled. The parent
setting alone did not prevent a new cache directory in a native Windows
check. Test both helpers against an unchanged installation. The registered
hook commands, shared Lead update and per-host selection remain with
[#201](https://github.com/applicate2628/Orche/pull/201). Require the same
complete payload seal before and after use. Do not exempt existing caches.

**Retained Python child processes.** The SDK worker and repository staged
scanner now request bytecode suppression directly. A parent flag alone
did not cover either launch. A redirected cache on Windows went from 115
files to zero for the worker refusal and 126 to zero for the scanner's
single-path check. Both returned identical output and status. The worker
metadata probe retains its original command. Keep the exact inventory
requirement for installed acceptance. Matching module names cannot
identify the writer of an earlier cache.

**Procedure and answer acceptance (REF3/REF4).** The Rust partitioner
refuses a mandatory section with only subheadings. The staged Codex
adapter binds answer starts, deltas and completion to the final item
and rejects nonfinal phases. Check an interrupted stream and a fresh
restart on the installed path. Keep the existing receipt, hook and
inventory requirements.

**Copilot Host verification.** Two separately admitted synthetic tasks
completed through the existing SDK Host on Windows with SDK 2.0.1,
CLI 1.0.129 and two explicit registry profiles. Each sent once and
returned the expected nonauthorizing result through the original
executor after ledger settlement. The third profile initially returned HTTP
401 and passed a fresh check after correction. All three subsequently ran
concurrently on the #270 integration. Each returned the expected synthetic
decision with a single send, matching profile and exact ledger readback.
See [SDK selection](sdk-execution.md#explicit-copilot-read-only-execution).
These checks cover fresh prompt-only calls. They grant no production
installation, continuation or private review authority.

**Independent checks for REF3 and REF4.** The Rust dispatcher and a second
build of the same instruction module produced identical review and resume
frames for Codex. Removing each selected procedure in turn caused refusal
in 15/15 route cases (Codex 4 + 5, Claude 3 + 3). In the source delivery check, replacing
the project document with equal-length bytes or changing a frame index
stopped delivery. New challenges were required on restart.

The isolated local IQ4_XS review reached inference with 14,827 input
tokens, including the client declarations. The 20,480-token limit left
3,341 after reserving 2,304 for output and 8 for framing. Terminating a
separate resume on its first answer delta withheld the partial result.
A fresh session delivered all five resume procedures, submitted the
task once and returned the exact marker. Both resume attempts consumed
15,817 input tokens, leaving 2,351 after the same reserve.
These trials use a synthetic global layer and do not qualify the installed
profile, client trust, or the SDK path.

On the tracked command-line path the shared terminal owner now compares
the exact committed receipt to the digest, size, status and gate read back
from the launch's terminal event. An absent pair remains valid historical metadata
only. A mismatch withholds success without requesting a second execution.
Keep the end-to-end installed receipt check open.

**2 January · REF3/REF4 receiving.** A required section can contain a
heading and comments with no instructions. Rust now checks for content
outside those elements without editing the delivered spans. For Claude
Code 2.1.358, compare the managed file on disk to its exact projection
first. In a separate automatic-loading check, expect the two managed
bodies in order. [Claude removes block comments](https://code.claude.com/docs/en/memory).
The 15,646-byte file gave 15,471 visible bytes at both project depths.
Comparing the request to the unprocessed file gave a false negative.
Keep the explicit user-only launch separate. Compare the client input
against the complete governed request before scoring a model response.
The earlier three unsuccessful probes replayed an inner snapshot only.
For the 407-byte challenge, that snapshot was 38,085 bytes. The wrapper
adds 14,001 bytes, giving 52,086 bytes at the client. Claude Code
2.1.358 sent that input once to a local test responder. The offline
comparison rejected the shorter replay and matched the complete input.
Keep model behavior, installed trust and recovery as separate checks.

For Codex, the staged adapter and SDK use the same per-turn check for
optional answer fragments. Match the ordered UTF-8 text to its own
completed message before accepting a result. Preserve clients that emit
only the completed text. On the previous source, a different streamed
decision could pass despite matching message IDs. Two isolated Codex
0.180.0 runs with a synthetic responder produced three matching fragments
each. This qualifies the observed event shape only. Keep the installed
runtime, independent receipt and failure recovery checks open.

**Staged task binding (REF3/REF4).** The process adapter now requires
a completed user message for the exact task submitted after the rules.
It reconciles the ID and full text input across notifications and the
turn summary. In isolated Codex 0.180.0 sessions with a synthetic local
responder, changing only the completed task text previously let an
answer through. The same change now stops acceptance. A fresh session
preserved both framing newlines and accepted the original task. This
checks client transport. The independent receiver, mandatory-procedure
refusals, interruption and recovery still need installed direct and SDK
runs against the local model.

**Offline inference admission.** For the IQ4_XS pilot at 20,480 tokens,
three prior host RAM drops were 19,958, 18,945 and 19,691 MiB. Use the
larger of the observed maximum and the separate 19,013 MiB working-set
peak. Keep the 65,536 MiB floor, allow an extra 1,536 MiB for variation
and round up to 256 MiB. The resulting start threshold is 87,040 MiB
(previously 88,064). This is a test-host estimate, not a guarantee or
a general model default. Keep the runtime guards and local-only route.
The first revised preflight held at 66,552 MiB free. No model ran.

**Profile receipt recovery (REF3/REF4).** Two Windows hosts share
identical document bytes through linked storage. Only one logical profile
had the predecessor claim. The backing receipt covered a UI contract
only. The other profile must remain blocked even if the documents match.
See [receipt recovery](../INSTALL.md#recover-a-missing-codex-document-receipt).

On both hosts, isolated ordinary profiles started without a receipt.
The rehearsal put a reviewed copy of the 966 local bytes before the
selected frame. A full installer preview and explicit selected replacement
produced a fresh profile receipt and a 97,033-byte document with the
local content exactly once. The receipt-verified preview predicted
966 bytes. Full test-profile removal left exactly those bytes on both
hosts. This verifies preservation across the installer lifecycle only.
It does not qualify removing a live provider, transferring a receipt,
or moving instructions across scopes. Keep independent recovery and
review of shared-link consumers open before any active switch.
The separate installed selection work in [#201](https://github.com/applicate2628/Orche/pull/201)
still requires per-host direct and SDK confirmation.

**Receipt-verified global rehearsal (REF3/REF4).** The
[installer preview](../INSTALL.md#check-the-local-rules-before-a-codex-migration)
now verifies the previous pack against its installation receipt. Every
change within the frame must be either a reviewed stock amendment or
an explicitly retained insertion. It preserves the surrounding bytes.
No changes to the active link or receipt are authorized by this preview.

The Windows build host verified the predecessor at `0332ede6` for both
sources. The two local lines account for 965 bytes. A separate blank
line brings the retained total to **966 bytes**. An isolated copy of the
actual document went through interrupted rollback, migration, a repeat
without duplication and exact restoration using the installer transaction.
The active linked document and receipt stayed unchanged.

Codex 0.180.0 acknowledged 4/4 review and 5/5 resume frames with that
local layer. Same-length drift after frame one stopped both routes.
The peak including the 14,936-byte project entry was 29,268 bytes
(3,500 spare). Cumulative inputs before the task were 39,565 and
44,891 bytes. These four sessions stopped before model inference.
Keep installed selection, migration of the active profile, independent
receiving, interruption during real delivery and verified rollback open.

**Earlier synthetic global rehearsal (REF3/REF4).** Before replacing a legacy
entry, split its managed block by source and account for every local
difference. A historical match identifies provenance only. The current
shared and client sources own the procedures. Keep unmatched rules
separate for owner review, including their placement and dependencies.
Do not replace the global policy for sessions without managed delivery.

On Windows, a 90,112-byte linked entry included two unmatched lines
totalling 965 bytes. The local comparison used the shared source at
`0332ede6` and the Codex source at the first parent of `be8c9577`.
Two other changed lines matched current shared rules exactly. No local
content was published. An isolated Codex 0.180.0 thread accepted a
synthetic 965-byte global entry followed by the 14,936-byte projected
project entry. It acknowledged all four review frames and all five
resume frames in separate sessions. Replacing the global bytes at
constant size after the first frame stopped each route before the next
frame. All trials stopped before inference. The peak was 29,267 of
32,768 bytes. The Rust chain check accepted a 4,466-byte global layer
at this peak frame size and refused one additional byte. Recompute the
limit for each actual project, selected rules and client configuration.
Keep the active link, installation, independent receiving and rollback
open under the existing owners.

**Managed result and restart (REF3/REF4).** The CLI wrapper reuses the
instruction owner’s snapshot check before receipt commit. Windows tests
with synthetic Codex and Claude children cover disappearance, cancellation,
a fresh retry and preservation of earlier failures. A separate forced stop
before writing or after durable readback left the reserved path unavailable
for reuse in both cases. File presence alone proves no delivery. Keep
installed client acceptance open until an independent receiver verifies
the exact receipt against the terminal ledger event, including interrupted
delivery and recovery. This is part of the existing acceptance work.

**Staged client and inference boundary.** The [isolated budget check](https://github.com/applicate2628/Orche/pull/202#issuecomment-8280091947)
showed that even workspace path length could change the admission result.
A requests a reduced client tool set for the single read-only thread and
checks notification identity against the start reply. G retains every
selected procedure. The local test relay must count the final serialized
request, reject unsupported declarations and preserve the output reserve.
The relay has no authority to select an installed runtime or approve a
result. Require a fresh receipt on restart. The linked global profile,
installer selection in [#201](https://github.com/applicate2628/Orche/pull/201)
and actual managed completion remain open.

**Global entry admission.** Codex 0.180.0 in an isolated local thread
reported the nonblank global base first and the project entry second.
Check that exact order and the independently pinned global bytes on the
[staged route](../native/operations/README.md#automatic-delivery-for-one-admitted-action).
An empty global base produced only the project source. The 32,768-byte
limit remains an Orche admission rule even when client diagnostics show
larger input. An observed clean base plus a 965-byte test layer leaves
3,501 bytes at the 29,267-byte peak. This measures capacity only. Review
local differences and their owners before adopting any replacement.
Keep the linked profile and retained registration unchanged until their
installation and rollback have been verified.

**Observed boundary on Windows before #250.** An isolated Codex 0.180.0 thread
received all five engineering procedures in order after local readback.
Changing a child override after the first frame discarded the buffer
before any client request. In the successful run the last synthetic
request body was 93,982 bytes, including history and transport data.
The earlier 29,056-byte peak limits one retrieval. It cannot establish
the model's context use or its compliance. The receiver was local and
returned synthetic responses without inference.

**Codex skill references, 31 December before #250.** In typed input, even a
backticked skill name with a dollar prefix can activate a skill.
[Staged text](../native/operations/README.md#staged-codex-retrieval)
uses reversible `skill:name` references in the procedures only.
F renders the selected references in Rust. A checks exact reconstruction,
the full current route and the actual frame budget before release.
Keep G's source, user invocations and version 4 reference unchanged.

**Table B.6. Codex 0.180.0 dispatch, two fresh Windows projects.**
Each run delivered the same entry and seven procedures in order.
Count skill messages in the actual client request, not occurrences of
markup inside skill bodies. Responses came from a local synthetic peer.

| Observation | Raw procedure as typed input | Passive references |
| --- | ---: | ---: |
| Skill messages on first / last request | 48 / 52 | 0 / 0 |
| Entry plus largest retrieval frame, bytes | 27,930 | 27,941 |
| Last request with history, bytes | 1,110,101 | 91,248 |
| Sum of seven request bodies, bytes | 6,979,916 | 560,802 |

This pair saved 91.97% of transport bytes. No billing or token saving
follows from this ratio. All nine eligible routes delivered 42/42 steps
without implicit loads. The largest new frame with entry was 29,057 bytes.
A separate child run with one explicit `$qa-engineer` call on turn seven
loaded only that skill. A changed child override after frame one resulted
in zero client requests. All seven steps passed on a fresh clean run.

**Context is a separate limit.** With this synthetic dispatch history,
the installed Strata Qwen4-35B-A3B Ultra tokenizer and chat template
counted 10,094 tokens on turn one and 15,090 on turn seven. This leaves
1,294 of 16,384 tokens before reserving output. This offline measurement
used short scripted replies, no tools and thinking off. Recheck the
actual rendered history, tools and output allowance before every model
request. Never discard a mandatory procedure to make a request fit.

Use the [version 4 instructions](../native/operations/README.md#instruction-projections)
with matching source and dispatcher. Re-review the reference after a
change to membership, order or admission. Version 3 lacks admission
evidence. Retain the full installer and existing publication controls.
No new work item or acceptance credit. The combined QA1 and REF3/4 scope
remains 41 tasks and 187–346 person-days, including 11–21 for REF3/4.

**31 December · Rule management within REF3 and REF4.** The
[profile contract and example](../native/operations/README.md#rule-profiles-and-options)
add a version 1 operator input to the existing source candidate. G owns
23 stable required procedure IDs (16 shared, six Codex, one Claude).
F implements selection once in Rust. A verifies effective delivery,
limits, refusal and recovery. B can use the same preview in a future
editor. Only the input profile is editable. The editor must show inherited
routes, required procedures and the resulting text before a change.
No separate editor, installer change or new work row in this slice.

Each additional rule has an on/off switch, a target and ordered options.
A choice can be off or one of the declared values. Retain selections
when disabling the parent. Include the full profile in the version 5
reference so even an inactive edit requires review. Mandatory procedures
remain first. The action table, hook registration and admission rights
stay with their existing owners. The no-profile path retains version 4.
Review the meaning of extra text separately from structural validation.

**Delivery evidence after #250.** In fresh nested Windows projects, Codex 0.180.0
used staged text and Claude Code 2.1.310 loaded the managed sections
and received checked action text. Both sent synthetic requests to local
recorders with scripted responses. Brief plus checks and detailed without
checks each carried the chosen text once. Disabling the addition restored
four Codex and three Claude review procedures. Codex used five turns
when enabled, with at most 28,302 bytes for entry and one frame. Claude
used one request with four procedures, at most 37,752 bytes for entry and
delivery. A profile replacement after the first Codex frame and a changed
Claude project entry each produced zero client requests. Fresh runs
restored the brief selection. Before integration the unprofiled reference
matched all 145,430 previous bytes. After integration it has 145,463 bytes.
Both entry documents and the route table are unchanged. A synthetic
profile with additions on every procedure passed all 20 exact source
budgets and refused all 20 one-byte deficits without output. Source
budget probes do not raise real client limits. This checks transport only. It does
not establish model compliance or installed automatic delivery.

##### Windows recovery evidence

On 2 January 2027, at [80f4976c](https://github.com/applicate2628/Orche/commit/80f4976c29b8567105f3f1c7a91a43d73cbfcd60),
the isolated Claude Code 2.1.358 operator path completed two review requests
against local Qwen4 IQ4_XS. Each request contained the entry, three required
procedures and the synthetic task exactly once. Removing the entry blocked
delivery. Restoring it reproduced all 22,028 procedure bytes.

The test stopped its own writer process after a native write of 538 of
1,077 bytes, before commit returned. Exit 87 produced no standard output.
Parsing and reuse of the partial file both failed. A fresh run with its
own receipt returned REVISE. Independent readback confirmed the exact
prefix, the unchanged earlier receipt and a nonauthorizing result.
This covers an injected partial write and a new request. It does not
establish power-loss recovery or permission to repeat an external effect.
The synthetic task requested that verdict explicitly.

The [managed launcher](../native/operations/README.md#instruction-projections)
still requires separate Windows parser qualification for ordinary Claude
use. A successful model reply cannot establish how the child decoded its
arguments. Both isolated Codex 0.180.0 hook scopes passed required trust
and firing checks again with all eight monitored inputs unchanged.

On [c7953b88](https://github.com/applicate2628/Orche/commit/c7953b88e08221e02e785da9bd8956096be51eda),
an isolated Codex 0.180.0 resume with local Qwen4 IQ4_XS also stopped
during commit. Both requests delivered all eight parts once in order.
The 723-byte prefix was unreadable as a result and could not be reused.
The fresh 1,447-byte receipt matched stdout and returned REVISE without
authority. All eight monitored inputs were restored on both attempts.
A separate dry run failed with `PSV1-TREE-SETTLEMENT`. Keep it blocked
and collect the first settlement cause locally on recurrence. A successful
retry cannot explain the earlier failure.

On 3 January, eight isolated Codex 0.180.0 resume attempts at
`76bc15be` completed with an empty process tree and closed resources.
The updated input checks also passed one review and one resume. Review
delivered two instruction files, four procedures and the task (7/7).
Resume delivered the same categories with five procedures (8/8).
Every component appeared once in order. The loopback responder returned
a synthetic, non-authorizing decision. These runs exercised the client
without a model and did not reproduce the settlement failure.

In a separate Windows check at `76bc15be`, three Copilot profiles ran
synthetic requests concurrently through the direct SDK adapter (2.0.1).
All three results matched the account and request bindings and granted
no authority. This verifies the adapter path only. It does not establish
hook delivery or recovery in ordinary user sessions.

**Remaining acceptance.** Qualify ordinary review and resume, including
interrupted requests and recovery in the actual user profile. Verify
trusted hook registration, missing handlers,
stale sessions, assistant clients, repeat installation and rollback.
For oversized actions, qualify staged retrieval with evidence for every
required procedure before enabling the effect. Keep the current limits
and full installed policy in place. A passing source test cannot promote
the candidate.

**Installer regression set.** Replayed the same 50 previously failing
cases on Windows and Linux. Fourteen cases now reach the intended
rollback boundaries with real directory replacements or platform
evidence. Twenty-four alias cases retain symbolic-link checks where
available and use real Windows directory junctions on privilege error
1314. The Windows file-symlink path still needs a capable host. Nine
linked Claude cases use complete transport fixtures or check refusal
at admission. Two retry cases account for the exact persistent writer
markers. One role test checks inherited science roles alongside pinned
roles. No installer or publication guard was disabled.

**Other streams.** The route preview checks resolver compatibility for
the selected profile. The desktop rejects repeated or impossible evidence
links without replacing the last valid view. The SDK worker orders an
accepted cancellation receipt before the result and ignores control frames
arriving after the terminal write starts. These changes leave provider
selection, journal ownership and the process deadline with their existing owners.

**Open P0.** Neither full installation has switched to the candidate.
Verify procedure delivery and recovery with fresh direct, parent, child and
assistant sessions, including absent hooks, stale global context, overrides
and unavailable procedures. Exercise allowed and refused effects. Verify
the whole chain including Lead, install twice and roll back before changing
the default. Never count text deferred to every handoff as a saving.
The reduction is measured at entry, not as an observed session cost.

#### Delivery sequence

**Table C. Order of dependencies and exit evidence**

| Step | Work and existing task IDs | Ready to advance when |
| --- | --- | --- |
| 0 | Map current owners, consumers, obligations and rollback paths (PAR1, REF2, REF3). | Each selected effect has one writer and a test that can disprove its guarantee. |
| 1 | Establish the Rust foundation and qualify existing operations (F, A). | A headless operation and substitute client agree on success, refusal and failure. |
| 2 | Reduce permanent instructions (REF3 → REF4). | Table B is reproduced and the new compositions pass the loader and behavior checks above. |
| 3 | Resolve intent, roles, models, configuration, tools and funding (CLS1, ROU1–3, OWN3, CFG2, BIL1–3, MCP1–3). Collect OBS1 evidence after RUN4 before ADM1. | Changing profile cannot grant a write. Stale approval prevents launch. Actual model and effort are checked on return. |
| 4 | Bind events and rights to attempts in RUN3. Verify Teams in RUN5 alongside local admission ADM1 when ready. Extend both to ADM2. REF1 can proceed independently after RUN3. | A disconnect cannot repeat a write. Settle owned descendants and preserve the first error. Require [one grant across both PCs](#local-hybrid-and-cloud). |
| 5 | Complete project hygiene (HYG1). | Recheck writers, revision and recovery before a move. Retain uncertain items. A second pass finds no settled work. |
| 6 | Migrate installation and settings (OWN1 → OWN2, OWN4, CFG3). | Adoption is explicit. An interrupted update restores the coupled state and preserves user edits. |
| 7 | Complete desktop views, controls and tray (GUI0–6). Consume existing OBS1 observations. | Selection survives refresh. Reconnect does not dispatch. Cancellation and review address the same operation. |
| 8 | Qualify real clients and assistants (PRO1, INT1–6, AST1). Test HUB1–3 separately. | Verify installed paths and the chat and cited-review workflows. Orche runs with the Hub absent. |
| 9 | Verify actual workflow usage (EVA2 after RUN5), then receive the Windows candidate (QA1). | Separate host and child usage and preserve unknowns. H requires [Teams, adaptive admission and two PCs](#integration-effort-and-reversibility), installation and recovery. Retire only proven duplicates. |

Start **five parallel workstreams** after identifying their owners. F/A qualify
native operations, G/A tackle instruction size, B/C exercise classification
and routing, E/A settle interrupted work, and B/H test the existing read-only
window in isolation (GUI1 → GUI0). Sequence shared-file changes under one
writer. Steps describe completion order, not a barrier between teams.
For example, bind GUI2 to route explanations before enabling commands in
GUI4. Keep the [desktop scenarios](#desktop-client-and-acceptance) and
[existing task prerequisites](orche-2.0-work.csv) for each operation.

#### Windows delivery and review

December 29 update for request §6.1 (digest `56a0a197d73c`).
The earlier audit used #202 `b89df186` and main `c754ada5`. The
[previous change](https://github.com/applicate2628/Orche/commit/53b148c6e1da6166d2b62696a22ba7b572eb707c)
corrected the late rejection and telemetry criteria. The new decision
requires Teams, adaptive admission and a two-PC account pool on Windows.
This supersedes the former optional classification and zero increment.
Use this order for the combined delivery. Table C describes the wider
program. [Task rows](orche-2.0-work.csv) own prerequisites and estimates.
The [operation owners](#operation-owners) retain decision rights.
The letters below identify work owners, independent of team names.

**Table C.1. Five concurrent streams and what would block acceptance**

| Stream | Reuse | Next evidence and responsible owners |
| --- | --- | --- |
| Rules and installation | The REF3 owner map, Table B and the current full installer | G owns rule content and projections. A checks installation. For REF4 compare both effective entries on each supported client. Demonstrate automatic delivery, refusal before an effect when a mandatory procedure is missing, recovery and rollback. A printed procedure or an unbound wrapper launch cannot prove project loading. |
| Rust and execution | [Native preview](../native/operations/README.md#read-only-route-preview) and the existing SDK operation | F owns ADM1 and ADM2. A verifies each launch. F compares CLI and SDK results for the same admitted operation, including failure and refusal. A qualifies the installed path and rollback. Move one owner at a time. REF1 and REF2 retain their own scope. |
| Routing and tools | CLS1 intent, C's role floor and B's explanation | F binds actual route, effort, tool grant and funding to the attempt. Recheck after a profile change. Before the metered leg of INT6 require ROU3 explanation and BIL3 reservation in addition to INT5. Without admission send nothing. Qualify local Qwen separately on synthetic input with no external fallback. |
| Recovery and review | E's operation journal and SDK cancellation path | E proves restart without repeating an effect, even after loss of a terminal reply. D requires independent RUN5 evidence from each peer. Replaying an acknowledgment wakes the right session at most once. Preserve unresolved private decisions. E rechecks active writers and recovery before HYG1 moves anything. |
| Desktop and assistants | B's [overview](../native/desktop/README.md) and shared read models | H checks two projects, reconnect without dispatch, isolated window and tray. Start AST1 independently once CLS1, ROU2, BIL2 and MCP2 hold. Test chat without a project and cited review with a refused edit. Test installed clients separately. Missing client evidence stays open. |

**Table C.2. First possible start by dependency depth for QA1 plus REF4**

| Depth | Open tasks, each counted once | Planning range in person-days |
| --- | --- | ---: |
| 1 | BIL1 CFG2 CLS1 GUI1 MCP1 OBS1 OWN1 OWN3 PAR1 REF3 RUN3 | 48–87 |
| 2 | GUI0 HYG1 MCP2 OWN2 OWN4 REF4 ROU2 ROU3 RUN5 | 39–71 |
| 3 | BIL2 CFG3 EVA2 INT4 PRO1 | 18–35 |
| 4 | AST1 BIL3 GUI2 MCP3 | 14–25 |
| 5 | ADM1 GUI3 GUI4 GUI6 INT1 INT2 INT3 INT5 | 38–72 |
| 6 | ADM2 GUI5 INT6 | 24–46 |
| 7 | QA1 | 6–10 |
| Total | 41 tasks | 187–346 |

Start a task when its own prerequisites hold. Depth imposes no group wait.
Reuse the eleven accepted Windows rows while their evidence still applies.
QA1 alone covers 39 open tasks (176–325 days). **QA1 does not imply REF4.**
Keep the full installation until REF3 and REF4 also pass and the switch
is authorized. The two add 11–21 days inside the revised 78-task,
441–852 day baseline. Optional HUB3 adds three rows and 9–18 days to
either selection. Neither MCPHub nor Nabla is required for Local.
Apply the [free plan completion rule](#complete-the-free-plan-before-commercial-development)
to every commercial option, including any commercial use of Table A.4.

**Table C.3. Batch checks collected at `b89df186`**

The two new IDs have no historical selectors. Their acceptance requires
the [coordination replay](../tests/fixtures/coordination/acceptance_model.py)
and observed client and node evidence. Add the registry closure test.
Recollect on changed inputs before using the earlier counts.

| Selection | Sum of separate selections | Union | Interpretation |
| --- | ---: | ---: | --- |
| Windows pytest selectors | 193 | 168 | QA1 with its open prerequisites |
| Rule selectors | 38 | 36 | REF3 and REF4 |
| Combined selectors | 231 | 198 | Across 88 modules, including overlap between streams |
| Collected pytest cases | 422 | 355 | Weight the collected cases by selector multiplicity for the first column. Collection proves no pass or elapsed saving. |

Use `python scripts/maintenance/task_checks.py --breakdown QA1 REF4` for
the estimate (103.5–191 change days and 83.5–155 check and review days).
For actual selection pass **all** IDs in Table C.2 together. The runner
selects explicit IDs only. Add affected paths and failure cases before
execution. At `b89df186`, 11 of 20 changed Python test modules against
main had no selected case. Include both spine validator modules in full.
Seventeen rows have no legacy selection (ADM1–2, GUI0–6, INT3–5, OBS1, BIL3,
CLS1, AST1 and HYG1). Keep their scenario evidence. Include the otherwise
ignored two-project test once with `--test overview -- --include-ignored`
on a qualified desktop build. Check the actual window separately.

Reuse results only for matching inputs, client, configuration and target.
On a change rerun affected behavior, siblings and refusal or recovery paths.
Keep required package checks, independent review and publication checks.
Measure accepted work and rework with EVA2 before changing estimates.
A skip, a preview or an offline replay cannot qualify a live client.

#### Gaps and ownership

- **Classification and policy.** CLS1 identifies the requested output,
  permitted effects and evidence needed for conversation, document review,
  inspection or code change. ROU1 owns the role and capability floor.
  BIL1–3 own funding and recipients. MCP1–3 own tool grants. ROU2 binds
  the attempt and compares effective settings at dispatch. ROU3 explains
  rejection and alternatives. An ambiguous request cannot authorize a write.
  A change of profile, provider or client cannot relax the task or project
  restrictions. Trace the same read-only request through two profiles and
  reject invalid mutation classes before returning a dispatch decision.
  The first resolver change checks the mutation class and the role assigned
  to a mechanical task. It honors task-specific defaults for skill-only roles.
  Ordinary resolution in this draft also enforces explicit read-only scope
  and independent caller minima for model tier and reasoning effort. Check
  the effective selection, including pins and aliases. Keep ROU2 open for
  dispatch-time binding and verification on return.
- **Role ownership.** For OWN1 the Codex installer dry run reports each
  inspected role file and registration separately. It compares each with
  the recorded claim in the provider receipt. A matching stock file alone
  cannot establish ownership. Stop at a conflicting registration without
  following its path. Keep explicit adoption, removal and recovery open.
  The preview must leave the configuration, files and receipt untouched.
- **Assistants and ChatGPT.** AST1 covers one chat without project files
  and one review of a selected document with references to the supplied
  passages. A plain answer requires no repository, worktree or background job.
  If the source cannot be read, keep the claim unresolved. Editing, sending
  and invoking tools are separate effects. Test a refused edit and a lost
  handoff. A simulated client can check the contract but cannot qualify live
  ChatGPT behavior. An additional provider adapter needs separate sizing.
- **Project hygiene.** HYG1 joins existing lifecycle and cleanup observations.
  [The classifier](../scripts/maintenance/cleanup.py) remains read-only.
  The authorized artifact owner alone performs a move.
  The creator records purpose, scope, base, writer and recovery location.
  On interruption or close, preview owned items, reasons to retain them and
  the proposed destination. Recheck the [workspace conditions](#december-27-historical-work-review)
  immediately before any authorized move. Retain changes made after preview.
  Verify identity in trash and an empty second pass for the settled items.
  Keep unique evidence with its owner. No timed purge or automatic cleanup on read.
  The draft refuses parent-level disposition when a nested directory contains
  a Git marker, including a worktree registration file. It also retains a
  bare or separate Git directory with `HEAD`, `objects` and `refs` together.
  Review these independently. An incomplete store may lack those markers.
  Ownership, writer and recovery checks still apply.
- **Rust migration.** Keep the [native operations inventory](native-operations-rust-project.md)
  as the authority. Separate the desktop from the execution core. First
  qualify existing native operations and the scanner against their own
  baselines. After RUN3 settles cancellation and recovery, use REF1 for one
  measured command and one hook family. Compare Python and Rust on the same
  inputs, structured output, errors, refusal before effects, cancellation
  and latency. Keep a reversible selection until parity and a measured
  benefit are established. REF2 checks dependencies. REF3–4 keep policy in
  one source across packs. There is no allowance for a wholesale rewrite.
- **Possible server boundary.** SRV1 is an optional contract exercise.
  Replay one versioned observation and one interrupted command against a
  local substitute. Preserve caller, host, project, attempt, policy revision,
  expiry, recipients and result ownership. Revoke before execution, lose
  a reply and reconcile without repeating an effect. Orche keeps work and
  execution state. MCPHub keeps its inventory, service status and lifecycle.
  Each can run alone. A server, shared database, network listener, new
  transport and cross-product authentication remain outside this estimate.
  See [independent products](#independent-products-and-compatible-behavior).

#### Draft integration order

The SDK change [#199](https://github.com/applicate2628/Orche/pull/199)
is included in the source checkpoint. RUN2 is accepted once. The runtime now
owns request validation and preparation for Copilot. Both import orders
work. RUN3 preserves the initial failure and cancellation on the covered
child path. End-to-end cancellation, descendant settlement and reconciliation
after an uncertain effect remain open. INT3 still needs a direct client run.

[#203](https://github.com/applicate2628/Orche/pull/203) separates navigation
checks for retained ZIP attachments from accidental text decoding. It leaves
the nested workspace and recovery cases open. The only overlap with this
draft was the order of entries in the release notes. Combining the two
revisions preserved both entries and changed no estimate.

Integration checkpoint on December 28. [Main at 44df9428](https://github.com/applicate2628/Orche/tree/44df9428deca8b6e50f633cc8e12eb474c56f3bb)
also includes #204–206. Retain the publication diagnostics, scientific
review changes, Unicode overview and SDK review byte checks when integrating.
The following drafts have separate owners.
Reread each head before integration. A clean text merge still needs the
affected behavior checks. Do not count an existing draft implementation twice.

| Existing PR and inspected head | Owner and next check |
| --- | --- |
| [#181](https://github.com/applicate2628/Orche/pull/181) `51f0d3bf` | E resolves the journal capture overlap. Preserve refusal on inaccessible metadata and bounded image reads during migration and recovery. Measure ordinary append separately under [#116](https://github.com/applicate2628/Orche/issues/116). |
| [#175](https://github.com/applicate2628/Orche/pull/175) `ffcf9992` and [#183](https://github.com/applicate2628/Orche/pull/183) `5efd86ca` | A and E check console-free launches and single ownership of Windows pipes together. Interrupt handoff and close, reuse a descriptor and preserve the original failure. Use missing cases from past work without transplanting the obsolete implementation. |
| [#201](https://github.com/applicate2628/Orche/pull/201) `2e020705` | A rechecks direct and SDK selection on the new head. Nine paths overlap #202 at the December 29 audit. Reconcile the shared installer once with #109, #175, #184 and #186. Check the installed profile and non-admin deployment. Keep the Windows file symlink cases open. |
| [#109](https://github.com/applicate2628/Orche/pull/109) `426593fe` and [#186](https://github.com/applicate2628/Orche/pull/186) `e7e2148b` | A reconciles shared hook fixtures in `test_shared_hooks_only.py`. Keep ordinary and retained layouts, interrupted commit, inaccessible peer and unrelated registrations. |
| [#184](https://github.com/applicate2628/Orche/pull/184) `bb334c17` and [#182](https://github.com/applicate2628/Orche/pull/182) `f1b027c9` | A and H check metadata and identity preflight before effects, then discovery filters and the updated Antigravity bridge fixture. |

A Linux integration check used the #199 baseline with this draft's nested Git
guard, the cleanup module changes from #175 and the #201 fixture. The 23
focused checks covered nested checkout retention, both import orders, SDK
request and child behavior and the hook reproduction. No other draft was
applied in full. Native console behavior and the hook fix still need checks.

A later isolated [#202 integration check](https://github.com/applicate2628/Orche/pull/202)
used #201 at `48986af4` with #202 at `d338ea06` and main at `88d7837a`.
Linux passed 19 of 29 checks and Windows passed 26 of 29. The remaining
checks were skipped on each platform. This predates #204–206 and does not
establish installed acceptance.

At the December 27 checkpoint #181 had a code conflict. #181, #184 and #186 also
needed release-note reconciliation. OPS1 keeps its 4–8 days for interactions
between the original seven drafts. The #201 reproduction adds no delivery
credit. Recheck projection digests alongside #183. Preserve
branches and uncertain historical inputs until the receiving checks pass.

### Task control and tool access

**December 29, 2026 · Integration review.** Compare [main c0155817](https://github.com/applicate2628/Orche/tree/c0155817ee42f7cdeb96318d0beab601bc877426) with [Draft #202 at 4b241f73](https://github.com/applicate2628/Orche/tree/4b241f73e95128957cb8797ff2b20b18c2a0959d).
The draft retains [the earlier external-control decision](#external-control-coverage)
and [#224](https://github.com/applicate2628/Orche/pull/224). Main includes
[#225](https://github.com/applicate2628/Orche/pull/225) on mixed history
and [#226](https://github.com/applicate2628/Orche/pull/226). Keep the closed
MiniMax profile and result cases with their original owner. Carry only the
borrowed-stream compatibility observation into slice 7. Verify one child,
error phase, partial result, cancellation, one close, end of stream and
separate process settlement before considering a live route. Retain
[#195](https://github.com/applicate2628/Orche/pull/195),
[#213](https://github.com/applicate2628/Orche/pull/213) and
[#214](https://github.com/applicate2628/Orche/pull/214) as prior work.

Use [Table A](#operation-owners) for authority, [Table C](#delivery-sequence)
for order, [agent evidence](#agent-and-interface-inventory) for each direction,
[protocol choices](#protocol-roles-and-review-criteria) for the four decisions
and [costs](#integration-effort-and-reversibility) for scope.
A Lead owns one assignment. A Host is the trusted application that binds
the request and controls execution. A client may present either role only
under that role's authority. A protocol carries requests between them.

![Figure 1. Local assignment, transport, receiving and review](../assets/plan-local.svg)

**Figure 1.** A supported local path needs each indicated check. An
alternative on the diagram does not imply that every client supports it.

**Table A.1. What an external caller can exercise today.** The command-line
interface (CLI) and Python entry points cover different operations. No
public all-task SDK, remote service or general client parity was established.

| User action | Confirmed entry and owner | Missing or conditional behavior to check |
| --- | --- | --- |
| Open a project and inspect evidence | [Ledger overview](work-item-execution-tracking.md#scoped-read-overview-version-1) and [Desktop](../native/desktop/src/lib.rs) read E's scoped observation. | Keep stale evidence visible on contradictory data. Switching projects invalidates outstanding reads. A count proves no running process. |
| Create work, add a dependency, start siblings | [Ledger init and append](work-item-execution-tracking.md#initialize-a-work-item) record a local work item and events. | A recorded edge cannot start a team. Require E to reject closed waits without a reachable alternative, including retained writers, F to admit each attempt independently and B to expose refusals. |
| Select and explain an executor | [Resolver](../scripts/resolve-agents-mode.py) offers ordinary native describe and resolve. [Rust preview](../native/operations/src/preview/route.rs) checks a bounded response offline. | Recheck permissions, funds, client, model, effort, recipient and approved revision at launch. A matching checkpoint key cannot authenticate its artifact. |
| Delegate an approved task | The [Host executor](../scripts/sdk_execution/runtime.py) accepts an admitted request ID. [Coordinator](../scripts/sdk_execution/coordinator.py) rechecks before handing control to the SDK. | A new caller needs the same Host grant. A CLI flag, SDK installation or journal record alone cannot create it. |
| Stop, reopen, continue | [Managed processes](../scripts/process_supervision/) settle descendants. The coordinator claims one verified snapshot. [Receipt recovery](../tests/test_sdk_admitted_task_ingress.py#L828-L934) separates interruption from non-send. | Require RUN3 and GUI4 to bind a second client's observation and cancellation to the original attempt. Retain the pending state and charge until settled. |
| Receive, review and accept | [Receipt](../scripts/sdk_execution/receiving.py) checks the launch and artifact. [Independent review](work-item-execution-tracking.md#receive-an-independent-review-at-a-corrected-subject) binds the corrected subject. | RUN5 needs end-to-end delivery to the requesting Lead. Reject another team's review, old revisions and a worker accepting its own result. |

**Observed configuration.** The checked Windows project had no local mode
file. Its user configuration selected Codex explicitly. This observation
cannot establish another installation's access, current account, client
trust or independent permission to send data.

**One traced call.** The [Copilot fixture](../tests/test_sdk_admitted_task_ingress.py#L30-L94)
selects the profile before dispatch. The authority resolves only
`approved-task`, checks the current grant and withholds file tools.
`dispatch_admitted_task` binds one selection and deadline to the process
owner. The [worker frame](../scripts/sdk_execution/worker.py) binds the
request. The [receiver](../scripts/sdk_execution/receiving.py#L395-L467)
matches launch, result artifact and ledger. The [same request with a replacement owner](../tests/test_sdk_admitted_task_ingress.py#L702-L734)
reads one completed, nonauthorizing result. Switching to a different
profile on the same endpoint fails without another send. This trace uses
real local accounting with simulated worker and provider. A separate
[resolver fixture](../tests/test_native_model_version_admission.py) checks
the Codex selection. It is not an upstream Copilot call.

**MCP action set.** In the reviewed tree there are zero registered Orche
task-control tools for the actions in Table A.1. The [Claude adapter](sdk-execution.md#selective-mcp-access-provider-support-versus-this-implementation)
starts with an empty strict set. The [public Codex bridge](sdk-execution.md#L2216-L2221)
also supplies an empty set. Only the lower-level [Codex adapter](../scripts/sdk_execution/codex_tools.py)
binds explicit server and tool names and checks observed inventory.
An admission grant is specific to the attempt. Recheck inherited tools and
revocation on continuation. Neither a filesystem restriction nor a server
list proves remote writes are blocked. Preserve inspection and refusal
without any Hub, embedded agent or model. A future control binding must
call the same operation and preserve every denial.

Keep the [three-product boundaries](#independent-products-and-compatible-behavior).
Orche owns the assignment, allowance, routes, review and acceptance.
[MCPHub](https://github.com/applicate2628/mcp-local-hub/blob/c67275e371fcd7d81a71408d1785b8c603f2da4d/docs/modernization/plans/wp-00-to-10.md#L36-L50)
owns its optional catalog, service lifecycle and tool forwarding.
[Nabla](https://github.com/applicate2628/NablaCAD/blob/a4a8a085ab722fe9652f65a3e2ab25b3fdb78f54/design/em_platform_architecture_docs/16_project_persistence_interchange_api.md#L208-L218)
keeps its direct API and SDK, permission checks, calculations and engineering
results. No shared scheduler, storage, release or identity service is required.

### Agent and interface inventory

**29 December 2026.** Read the [SDK baseline](sdk-execution.md#current-baseline-and-remaining-provider-work)
alongside the [approved roles](sdk-execution.md#approved-roleaccess-acceptance-scope)
and [access policy](provider-access-policy.md). The [request](../scripts/sdk_execution/contracts.py#L177)
recognizes seven identities. The [external prompt entry](../scripts/provider_prompt.py#L114)
names four. The [setup catalog](../scripts/installation/sdk_setup.py#L26) also
lists packages with no dispatch binding. Only Codex and Claude participate
in the current [automatic choice](provider-runtime-layouts.md#L19).
See [task control and tool access](#task-control-and-tool-access) for the
caller, policy and receipt path and [protocol decisions](#protocol-roles-and-review-criteria)
for alternatives.

**Agent evidence by direction.** Outbound means an Orche Host
on the execution node drives a local runtime. Its selected account or
endpoint supplies inference. The native Lead initiates work in its own
client. [Codex CLI 0.180.0 and Claude Code 2.1.310/319](#instruction-budget-and-enforcement)
were exercised in isolated instruction tests, including synthetic local
Qwen inference. Those checks do not qualify the SDKs. Record the exact model, effort, endpoint, funding, region and data
grant separately for each recipient. Unknown values cannot authorize a
substitution. A machine CLI may start an SDK host or speak ACP over standard
input/output. A standalone model endpoint supplies inference only.

See [external observations and pre-start checks](#active-turns-and-external-visibility)
for the current Windows sample. Package versions below are dated observations. **Unknown** includes any
unlisted Windows, Linux or macOS installation or role. The
[shared SDK dispatcher](../scripts/sdk_execution/dispatch.py#L782-L785) for Codex,
Claude and Copilot [refuses non-Windows hosts](../scripts/sdk_execution/dispatch.py#L956-L959)
before a provider probe. Its historical error name includes Codex even
for the other two. Keep Linux and macOS qualification open where supported.
This limit does not describe other native or CLI paths. The delivery column names
the available surface and its limits. Neither direction of Agent2Agent
(A2A) is evidenced in these Orche adapters. Vendor A2A support and other
unlisted interfaces remain unknown. Numbers refer to [existing delivery
slices](#delivery-slices-and-evidence). The [work register](orche-2.0-work.csv)
keeps RUN1 and RUN2 accepted. INT1–3 depend on PRO1, MCP3 and RUN3, INT3
also on RUN2. INT4 follows RUN5. INT5–6 retain the bounded Claude tool and
Qwen and Luna trials. Held and proposed interfaces add no clients to those
trials, conversions to PRO1 or release obligations. For SRV1, use the
existing ROU2, BIL2, RUN3 and RUN4 dependencies.

| Client and direction | Vendor interface and inference | Installed evidence | Orche implementation | Offline evidence | Actual trial | Delivery and decision |
| --- | --- | --- | --- | --- | --- | --- |
| Codex, native Lead or outbound | [App Server](https://learn.chatgpt.com/docs/app-server) via official Python SDK, CLI, selected OpenAI account or API. [ACP bridge](https://github.com/agentclientprotocol/codex-acp) external | CLI 0.180.0 on 29 Dec. Windows SDK 0.170.0, CLI 0.169.0 on 18 Nov | [Direct](../scripts/sdk_execution/codex.py) review, Consultant continuation and fork, scoped Worker and child decisions | [Fork identity and cancellation](../tests/test_sdk_codex_fork.py) | [Fresh and resumed Consultant](sdk-execution.md#november-18-successful-bounded-codex-pair), gpt-6.2-sol / medium, subscription | Native pack and explicit Windows SDK. Keep direct, INT1, 7/9 |
| Claude Code, native Lead or outbound | Subscription Lead and native children. Outbound [Agent SDK](https://github.com/anthropics/claude-agent-sdk-python) or explicit headless CLI with Anthropic API, Bedrock or Vertex. [ACP bridge](https://github.com/agentclientprotocol/claude-agent-acp) external | CLI 2.1.310 and 2.1.319 in isolated REF trials. Current SDK pair unknown | [SDK](../scripts/sdk_execution/claude.py) prompt-only review and advice, scoped Worker, fresh and persistent child decisions | [Child recovery](../tests/test_sdk_claude_persistent_child_e2e.py) | [REF3/4](#instruction-budget-and-enforcement) exercises input and local fixtures. Cloud role unknown | [Native pack and explicit programmatic routes](client-integrations.md#claude-code-authentication). Keep direct, INT2, 6/7/9 |
| GitHub Copilot, outbound | GitHub SDK entitlement or explicitly selected provider with own key (BYOK). Native [copilot --acp --stdio](https://docs.github.com/en/copilot/reference/copilot-cli-reference/acp-server) alternative | [Windows x64](sdk-execution.md#copilot-provisioning-boundary) SDK 2.0.16 import, CLI 1.0.129 handshake separately, 24 Dec | [SDK](../scripts/sdk_execution/copilot.py) fresh review, fresh and received-predecessor consultation, scoped Worker and child decisions | [BYOK separation](../tests/test_sdk_copilot_byok.py), [continuation](../tests/test_sdk_copilot_continuation.py) | Protocol 4 only, argument probe exited 2. No inference or native IDE Lead qualification | Optional setup and SDK. Keep SDK, INT3, 5/7/9 |
| Antigravity (AGY) Lead to Codex | Native Google session initiates. Delegated inference uses the independently admitted Codex binding | CLI 1.5.31 on 29 Dec. [19 Nov](sdk-execution.md#user-operated-originating-lead-checkpoint-2026-11-19) Codex SDK and CLI 0.170.0 | [SessionStart, skill and advisory hooks](../INSTALL.md#antigravity-native-startup), shared Codex review, consultation and scoped Worker | [Installed bridge and failed receiving](../tests/test_antigravity_sdk_bridge_e2e.py) | User-operated Consultant return, GPT-6.2-Sol / medium. Native child custody open | Startup projection and existing bridge. Reconcile once, INT4, 9/10 |
| Orche to AGY | Native [agy acp](https://antigravity.google/docs/ide/extensions/acp/) uses cached editor identity. [Python SDK](https://antigravity.google/docs/sdk/overview/) offers separate Gemini API or Google Cloud access | CLI 1.5.31, reverse route unverified | Setup descriptor only in this direction | No reverse executor fixture identified | Unknown | Test SDK hypothesis first for authorized programmatic use. Require independent worker entitlement and tool control before considering ACP, 2/5/7 |
| Kimi Code, outbound | Native [ACP CLI](https://github.com/MoonshotAI/kimi-code/blob/main/docs/en/reference/kimi-acp.md), fixed kimi-code/k3, high or max. Check membership and workload | CLI 2.5.2 | [One shot](../scripts/sdk_execution/kimi.py), explicit read-only or separately bounded external-worker engineering | [Recover received evidence without relaunch](../tests/test_sdk_kimi_received_e2e.py) | Current runtime unknown | Keep explicit and independently verified, nonauthorizing. Legacy SDK setup gives no compatibility, 5/7/9 |
| Grok Build, outbound unavailable | [Native ACP](sdk-execution.md#dormant-grok-acp-slice) over CLI stdio, xAI entitlement to verify | CLI 1.0.67 | [Offline dialogue](../scripts/sdk_execution/grok.py), model then effort readback | [Zero starts and owned process composition](../tests/test_sdk_grok_process.py) | Held before process creation | Classifier only. Retain hold pending account, internal tools, native binding and durable receipt, 5/7 |
| MiniMax Code, outbound held | [mcode acp](sdk-execution.md#minimax-code-acp-addition). Python SDK 0.1.1 drives exec stream JSON. M Plan coverage unresolved | CLI 0.7.6 | [Borrowed ACP connection](../scripts/sdk_execution/minimax.py), advertised model and thinkingEffort | [Drift, partial text and stop evidence](https://github.com/applicate2628/Orche/blob/c0155817ee42f7cdeb96318d0beab601bc877426/tests/test_sdk_minimax.py) | No live admission | [#226](https://github.com/applicate2628/Orche/pull/226) accepted those source fixes on main. Credit once. Separate profile and receiving case owns A/B. Reuse stream findings in 7 |
| MiMo Code, outbound held | [Native ACP CLI or local HTTP API](sdk-execution.md#mimocode-acp-addition), actual inference account unknown | CLI 0.3.0-alpha.0 | [ACP router](../scripts/sdk_execution/mimo.py), separate model and variant, pending callbacks drained | [Official connection](../tests/test_sdk_mimo_official_acp.py) | No live admission | Keep held. Require private server ownership, permissions, billing, cancellation and receiving. No session close proven, 5/6/7 |
| Muse Code, proposed | [Preview Python SDK and muse serve](provider-access-policy.md) with eligible Meta API or cloud. [Experimental muse acp](https://meta-models.github.io/muse-code-sdk/next/guides/editors-acp/) requires Muse account | CLI 1.5.5 | No selectable binding | Handshake and schema fingerprint proposed only | Unknown | Defer until eligible region, data terms and distinct workflow. Check queue cancellation and input truncation before comparison, 5/7 |
| OpenCode, pilot idea | [opencode acp](https://opencode.ai/docs/cli/acp/) and private local server, provider and model unbound | Absent from PATH on this host | No selectable binding | None identified | Unknown | Defer until a pilot needs a distinct capability and can settle the private server and descendants. Outside INT6 |

#### Protocol roles and review criteria

**Independent decisions.** Vendor pages inspected 29 December
2026 are moving references unless versioned. Validate the actual negotiated
version and capabilities on each admitted installation.

| Orche role | Decision and operation | Evidence that changes the decision |
| --- | --- | --- |
| ACP Client | **Keep** bounded control of a specified agent. Keep direct SDKs where translating a turn adds another dependency without proven benefit. | Replace only a duplicated operation after parity on the same task, including refusal, cancellation and restart. |
| ACP Agent | **Test hypothesis** only if an editor needs one headless Orche entry. [Zed](https://zed.dev/docs/ai/external-agents) or [JetBrains](https://www.jetbrains.com/help/ai-assistant/acp.html) starts the stdio process. Bind its session to a scoped task, delegate once, stream progress, independently review and return the outcome. | Require both hosts to deny unauthorized file and terminal effects, honor cancellation and resume the same task after disconnect. Reject a call back into the originating Orche. No Desktop dependency. |
| A2A Client | **Test hypothesis** in local SRV1 only. A peer selects its executor and owns remote progress. A fixed command, direct API/SDK operation or continuation on another machine already has a different owner contract. | Require a peer that needs independent scheduling, scoped status and artifact return. Reconcile either a direct Message or a Task before retry. |
| A2A Server | **Defer** until an independent caller needs delegation. Offer only authorized skills, input/output modes, interface versions, capabilities and authentication requirements in an Agent Card. | Prove caller-scoped create, continuation of eligible work, observation, cancellation and artifact retrieval. Preserve local acceptance. Reject foreign task IDs and withheld permissions. Network operation needs a separate decision. |

For the local comparison use [A2A 1.0](https://a2a-protocol.org/v1.0.0/specification/)
with [1.0.1 corrections](https://github.com/a2aproject/A2A/releases)
and consult the [Python SDK](https://github.com/a2aproject/a2a-python)
before adding a binding. No SDK installation, service or product dependency
is required for these decisions.

**Common controls.** Compare one fixed read-only review, a clarification
against its received predecessor and a bounded edit on the same revision.
For each route require observed model and effort, create/resume/fork/stop
where supported, partial output before failure, denied file, shell, MCP
and subagent access, cancellation, cleanup and recovery without replay.
Record unsupported operations individually. Never convert a rejected fork
into a fresh task. For Copilot ACP, startup tool filters and initial effort
apply to every session. Isolate differing grants and BYOK configurations
in separate owned processes and verify effective settings on resume.
For both external bridges require parity with native child identity,
approval and interrupted-result custody before accepting their additional
installation, upgrades and OS qualification costs.

The [Python ACP SDK](https://github.com/agentclientprotocol/python-sdk)
already handles framing and correlation in two adapters. Compare the
[Rust SDK](https://github.com/agentclientprotocol/rust-sdk) on identical
negotiation, malformed IDs, bounded event streams, errors, permission denial,
late callbacks and close order before replacing any wire logic. Keep model
readback, tool policy and terminal interpretation provider-specific.
[Borrowed streams](sdk-execution.md#owned-acp-byte-streams) retain one
reader and one process supervisor. Roll back a replacement by restoring
the prior reviewed adapter before any new dispatch. Never switch providers or transports during
an attempt. No additional process service or common task types are needed.

#### Active turns and external visibility

Separate the OS process, connection, logical session, active turn and
individual inference requests. A turn can invoke a model repeatedly.
Retained history proves neither a live connection nor current activity.
At the last safe point before closing an owned connection, test the
following cases in slice 7 and qualify only admitted variants in slice 9.

- [Codex](../scripts/sdk_execution/codex.py#L699) closes its client.
  Exercise [turn/steer](https://learn.chatgpt.com/docs/app-server)
  with the exact expectedTurnId and reject a switched turn. Loaded thread
  status and turn events describe that server. Rate limit windows describe
  quota. A trusted [prompt hook](https://learn.chatgpt.com/docs/hooks)
  can block submission. SubagentStart cannot stop a child by returning
  continue=false. The isolated untrusted hook in REF4 missed the prompt.
- [Claude](../scripts/sdk_execution/claude.py#L675) streams one input
  and checks the terminal session ID. With [streamed inputs](https://code.claude.com/docs/en/agent-sdk/streaming-vs-single-mode)
  distinguish a message combined after tool calls from a new turn.
  Interrupt can leave unread input. Verify its fate before resuming.
  A CLI hook refusal in REF4 covers that prompt alone.
- [Copilot](../scripts/sdk_execution/copilot.py#L710) waits for one send.
  Exercise [immediate and enqueue](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/steering-and-queueing).
  A late immediate message can start a subsequent turn. Require observed
  target and fresh admission before another charge.
- Keep [Kimi cleanup](../scripts/provider_prompt.py#L1358-L1379) including
  close and delete. No current consumer requires parking a process to
  receive messages. Compare a subsequent [ACP v1](https://agentclientprotocol.com/protocol/v1/prompt-turn)
  prompt on an open session with immediate or held insertion under
  [v2 Preview](https://agentclientprotocol.com/protocol/v2/prompt-lifecycle).
  A queued message alone gives no insertion evidence.

**Capacity evidence by route.** F must bind each independently executing
turn, background task and parallel native child to the same pool as the
account being charged. A reservation precedes possible execution. Require
a verified upper bound before admitting an opaque parallel group. A
terminal message alone cannot settle independent work.

**External client evidence, 29 December 2026.** An operator audit on one
Windows host checked version and help for nine CLIs. It inspected local
lists for four without starting jobs. It also traced the installed MiniMax
and MiMo packages. The observer column distinguishes those findings from
vendor interfaces. The last two columns list unverified controls for slices
6–10. These results establish neither an account-wide observer nor permission
to run a held adapter. Retain the [existing role and access matrix](#agent-and-interface-inventory).

The limit checks use the December 29 audit. No common count of concurrent
local sessions was established. Record source, version, time, unit, scope
and reset condition for each setting, documented limit, estimate and
observed value. Keep open threads, executing work and requests in flight
separate. Require every applicable check at launch.

| Client and scope | Observed locally or available for comparison | Admission or release still to prove | Limits to check in each scope |
| --- | --- | --- | --- |
| Codex 0.180.0 | [App Server](https://learn.chatgpt.com/docs/app-server) sees its loaded threads. [PreModelRequest and PostModelRequest](https://learn.chatgpt.com/docs/hooks) observe attempts and retries. | Test trusted synchronous UserPromptSubmit with [blocking on failure](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/hooks/src/events/user_prompt_submit.rs#L263-L266). Require no send while full or after timeout. Contrast the untrusted handler. Neither observation nor SubagentStart gates parallel children or a separate server. [Thread limits](https://learn.chatgpt.com/docs/config-file/config-reference) do not cap an account across machines. | Compare the reported 128 [child threads per session](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/core/src/config/mod.rs#L1943-L1956) in four profiles with effective settings. Reconcile [shared usage](https://help.openai.com/en/articles/20001625-understanding-chatgpt-and-codex-shared-usage-limits) across hosts. |
| Claude Code 2.1.319 | The [agent list](https://code.claude.com/docs/en/agent-view) was empty. Compare busy, waiting and idle transitions against actual sends. Background working status can span turns. | Retest the [command hook](https://code.claude.com/docs/en/hooks) with blocking on failure. Cover manual and automated input, confirmation, resumption, and a foreign terminal that must not release the slot. SubagentStart cannot block a child. The 2.1.310 refusal is separate evidence. | Verify active subagents by version and overrides. Separate [teams and workflows](https://code.claude.com/docs/en/sub-agents), subscription usage and organization cloud sessions. |
| Antigravity CLI 1.5.31 | Correlate [PreInvocation and PostInvocation](https://antigravity.google/docs/hooks/) by conversation and root conversation. | Require zero sends for `terminationBehavior=terminate`. Compare errors and timeouts before each request. A user hook can fail open. Keep the [1.6.1 local submit hook](https://antigravity.google/docs/changelog/?tab=cli) and remote behavior separate. | Separate [nesting depth](https://antigravity.google/docs/subagents/), unknown simultaneous children and [credits](https://antigravity.google/docs/plans/). Charge delegated work to the executing account. |
| Muse Code 1.5.5 | The [local session list](https://dev.meta.ai/docs/muse-code/changelog) was empty. Require turn and attempt events. | Compare [1.5 hooks](https://meta-models.github.io/muse-code-sdk/1.5/guides/extend/hooks/) to [preview behavior](https://meta-models.github.io/muse-code-sdk/next/guides/plugins/reference/hook-events/). Check UserPromptSubmit and PreLLMCall separately on retries and children. Primary timeout can allow execution. Check secondary handler refusal and failure. | Check whether [capacity includes the Lead](https://dev.meta.ai/docs/muse-code/agents). Separate subscription and [API billing](https://dev.meta.ai/docs/muse-code/subscriptions). |
| Grok Build 1.0.67 | Session history cannot establish occupancy. Compare the [documented denial](https://github.com/xai-org/grok-build/blob/2bdd1d6a6369de0e8c68132ea4539e9abd9e14a8/crates/codegen/xai-grok-pager/docs/user-guide/10-hooks.md) to Stop, StopFailure and child events. | Documentation only. No launch or probe. For this unavailable route revisit [failClosed](https://docs.grok.com/build/features/hooks) for this version, explicit denial, crash and timeout only after route and access approval. | Check [child queuing in source](https://github.com/xai-org/grok-build/blob/2bdd1d6a6369de0e8c68132ea4539e9abd9e14a8/crates/codegen/xai-grok-tools/src/implementations/grok_build/task/admission.rs#L1-L48) separately from [user cloud slots](https://docs.grok.com/build/agents-window/api). A child can require a right without another cloud slot. Verify actual release after the turn. |
| Kimi Code 2.5.2 | One list entry showed history and last outcome. Compare [TurnStarted and Stop](https://moonshotai.github.io/kimi-code/en/customization/hooks) by agent and source. | Explicit selection only. Separate denied submission from handler failure allowing work. An in-turn clarification alone needs no extra slot. Check system continuation and parallel children. | Distinguish [swarm size](https://moonshotai.github.io/kimi-code/en/reference/tools.html), active workers and [quota shared across keys](https://www.kimi.com/code/docs/en/kimi-code/membership.html). |
| MiniMax Code 0.7.6 | Installed `@minimax-ai/code` checks the [local turn handler](https://github.com/MiniMax-AI/minimax-code/blob/main/packages/harness/src/agent-host/assembly/local-turn-plugin-hooks.ts). [Stop](https://github.com/MiniMax-AI/minimax-code/blob/main/docs/hooks.md) misses cancellation and error. | Match session and descendants. Rule loading failure can allow execution. Compare that failure with explicit block and reason, and cancellation without Stop. Keep profile and receipt corrections closed. | Check [active children per parent session](https://github.com/MiniMax-AI/minimax-code/blob/main/packages/config/src/subagent-config.ts#L1-L9). Keep [peak estimates](https://platform.minimax.io/subscribe/token-plan) advisory. |
| GitHub Copilot CLI 1.0.129 | One local entry had no active-compute signal. [CLI events](https://docs.github.com/en/copilot/reference/hooks-reference) can correlate submission, stop and errors. | Estimate external use. The submitted hook result is discarded and tool denial is too late. Return exit 2 from the hook and observe whether the isolated receiver sees a request. Separately prove zero sends when Orche denies before the SDK. | Check the [plan limit per tree](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference) separately from [credits and request rates](https://docs.github.com/en/copilot/concepts/billing-and-usage/individuals/usage-limits) and the actual inference provider. |
| MiMo Code 0.3.0-alpha.0 | In installed `@xiaomi-mimo/cli`, `dist/agent/agent.js` lines 48–49 and 243–253 present the hook result. Line 80 calls completeStreaming without checking prompt cancellation. Line 146 checks tool cancellation. | Estimate external use. Check whether exit 2 and cancelled still permit a send. Require managed refusal before send. Do not generalize to a different package. | Separate a sequential wait in this session from [concurrent model calls and per-minute quotas](https://mimo.mi.com/docs/en-US/api/guidance/rate-limit) across keys. |
| OpenCode candidate | Absent from the host search path. [Server status](https://opencode.ai/docs/build/api/) is scoped to one instance. | Only on demonstrated demand, compare two instances, [prompt editing](https://opencode.ai/docs/build/plugins/server/), denial before the server, concurrent duplicate IDs and direct calls outside Orche. Editing a prompt offers no separate veto. Message deduplication does not prove one grant. | Check [nesting depth](https://github.com/anomalyco/opencode/blob/60a91937b26045a0e92259927d321f72e201271a/packages/core/src/session/subagent-depth.ts#L1-L17) separately from provider capacity and [shared user quota](https://opencode.ai/docs/console/go/). |

F and H first check Codex and Claude manual input against already running
sessions. Reuse [the isolated receiver](#instruction-budget-and-enforcement).
Require a visible authorized send, then zero sends on the same denied route,
including after reconnect. An untrusted Codex hook missed the prompt.
A blocked Claude hook could return CLI status zero. Neither trial tested
account capacity. Bound waits by the handler deadline. A veto supplies
neither a durable queue nor automatic resumption.

Repeat [the manual race](#capacity-and-progress-across-teams) on two
machines and check the next message in the same session. Correlate client
version, node, pseudonymous work and grant IDs, decision, send and return
times. Report peak concurrent work, attempts and confirmed model calls
separately. Keep provider-side confirmation open after loopback trials.
On a missed control, unpermitted send or opaque child, withdraw the strict
claim and pause affected starts. Never downgrade silently. Recheck only
the affected path after correction and update its evidence row.

For managed execution bind Codex start and terminal events to the
selected thread and turn. Match each Claude input and terminal to its
own session. Check queued work before releasing an idle Copilot session.
Account for delegated Codex work separately from the originating AGY
session. A Kimi prompt requires session settlement, including cancellation, close and deletion.
Cleanup errors or unknown descendants retain the right. Offline ACP
exchanges cannot qualify Grok, MiniMax or MiMo occupancy. Muse and
OpenCode have no admitted binding.

For SDK workers require [creator-owned process and protocol settlement](../scripts/sdk_execution/receiving.py#L112-L132)
where applicable. This covers local cleanup. F retains uncertain rights
until it can also exclude remote continuation and delayed starts.
H compares the dated observations above with an independent start and stop
trace for each installed client version. The injection cases below remain open.
Across all rows, unrelated terminals, desktop apps, IDE sessions and cloud
clients have **unknown** interactive, background and native child occupancy
and no verified universal pre-start gate. Test already-running sessions
and repeated input with Desktop closed, including disabled, failing and
timed-out hooks. Match pool, attempt and child identifiers with origin and
observation time only. Deduplicate adapter and hook events, count independent
parallel children and retain stale observations as unknown. Never infer
free capacity from an idle window, exhausted connection or absent process
event. A strict account cap needs every path governed or provably bounded.

### Independent leads and message delivery

Teams is part of QA1. E extends RUN3 with durable addressed mail, D checks
peer results in RUN5 and F admits work through ADM1. Require direct team
mail and an assignment between two independent Leads with mixed teams.
Confirm acceptance, clarification or refusal. On supported clients a reply
after disconnect resumes the same session exactly once without polling,
restarting or spending a model turn on delivery. Show unsupported behavior
explicitly. Synthetic identities and events cannot qualify a real client.

#### Who can assign and accept work

| Case | Evidence and decision | Acceptance boundary |
| --- | --- | --- |
| One Root, several child Leads | Keep [Root admission and child proposals](../scripts/sdk_execution/runtime.py) and the [child coordinator](../scripts/sdk_execution/coordinator.py). A child receives a separate scope and work item. Root admits execution and owns final acceptance. | Reuse [authority and sibling isolation](../tests/test_sdk_child_lead_authority.py) and [restart through archive](../tests/test_sdk_dynamic_child_lead_e2e.py). A nested proposal cannot grant itself another level or select a more privileged route. |
| Two independent Leads | E creates separate top-level work items, even in one project. F keeps one coordinator per run. Neither Lead is the other's Root. Shared capacity or a shared project confers no authority. | Give each run separate instructions, context, session, attempt, allowance, workspace, review and evidence. Refuse overlapping writers. Stop and resume one while the other progresses. Reject a sibling's receipt and never replay uncertain work. |
| A requests work from B | The [proposal schema](../scripts/sdk_execution/coordination.py) covers scoped execution under Root. For autonomous work add a dependency with a named recipient to E's existing work item. B alone may clarify, decline with reasons, link existing work or admit new work in B's queue. | A supplies outcome, scope, approved inputs, revision and acceptance tests. B chooses staff, budget and independent review. A gets agreed progress and decides whether B's revision-bound evidence satisfies the dependency. Withdrawal by one of two consumers preserves the other. Only dependants wait. |

The two compositions below are **unqualified end to end**. The
[role matrix](sdk-execution.md#L1542-L1563) distinguishes Claude as native
Lead from Claude as an external reviewer. The latter needs separate
admitted access. A subscription Lead alone cannot authorize it.
Fresh Copilot review has source coverage. Neither proves two independent
teams share the same installation safely.

Exercise the second case with Codex / Copilot / Claude and Claude / Codex /
Copilot as Lead / worker / reviewer on different projects, then on one.
These are candidate permutations. Check every role, mode, account, tool,
model and independent reviewer separately with B, C and D. Preserve the
refusal if any combination is unavailable. Repeat across two instances.
In the trial, interrupt A after dispatch and leave its unresolved right
charged. Let B finish, receive and decide independently on disjoint files.
Hold B only for the conflicting writer when both need one file. Reconcile
A, then renew authority to continue. Changing the executor requires a
new approved attempt with fresh session and review. Deduct local slots
on each node and shared rights in the account pool separately.
For the third case, A asks B for a board-import test fixture. Exercise
clarification, refusal and successful delivery locally before testing any
protocol. Bind retries to the original request. One execution on B and one
acceptance decision on A introduce no dependency between products.

#### Addressed mail and turn boundaries

The [operating model](../shared/references/subagent-operating-model.md)
allows explicit peer edges. [Claude teams](https://code.claude.com/docs/en/agent-teams)
offer experimental native mail. Claude's [cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging)
can start a new turn at an idle recipient. Neither establishes mixed-client
delivery through Orche. Keep an unsupported route visibly unavailable.
Use E's journal to project each inbox and F's existing adapter for delivery.
Keep content scoped to approved recipients. Expose only permitted metadata
to observers. Do not create a second task queue or require a Lead relay.

1. A developer asks the analyst about polygon traversal. Route the reply
   to that thread. Also exercise a private Lead exchange, an approved
   subset and a team notice. Resolve identities at enqueue, freeze group
   membership and check each edge again at delivery. Reject ambiguous
   names, new members, revoked access and unintended cross-project data.
   Persist origin, thread, parent, sequence and one delivery per message
   and recipient. Restrict discovery, reading, replies and history by team,
   task and edge, including after replacement. The responsible Lead must
   record scope or interface changes through the existing approval path.
   Apply status-only build, test and revision updates without inference.
   Coalesce superseded progress only for the same task, object and audience.
   Link the authorized artifact revision and count the cost of reading it. Preserve questions,
   ordered replies, decisions and evidence. Text grants no tools or work.
2. Include ordinary mail in the next planned input **before**
   [request binding](../scripts/sdk_execution/runtime.py). Never mutate
   an admitted request or substitute a tool result. Permit urgent input
   only as a separately admitted operation bound to the current attempt,
   session and turn. Require proof that a closing turn cannot silently
   start another paid turn. Otherwise hold the input locally. Distinguish
   adapter acknowledgement, observable inclusion and reply. Reconcile a
   lost acknowledgement before retrying or switching channels.
3. For a required answer, bind the wait to task, attempt, recipient,
   session and question or dependency before dispatch. Check prior events
   at registration. Keep an unrelated reply in the inbox. If the current
   turn already consumed the matching reply, settle the wait without any
   continuation. End the turn and return
   its active slot once when execution is settled. Account separately for
   outstanding tools, writer rights, memory, connections and provider
   session limits. An uncontrolled background turn retains capacity.
4. Resolve the wait once on a matching event, all distinct required events
   or any allowed alternative. Record refusal and error as blocked outcomes.
   Use one deadline signal for timeout and ask the owner for disposition.
   None of these failures supplies the required answer. A reply
   racing turn completion stays recorded. READY waits for a capacity
   event. F rechecks authority and reserves once before RUNNING. If the
   input starts the turn, omit a second start. Reuse a live connection
   and session where supported. Record restart and history restoration
   separately. Ordinary idle mail and late replies after cancellation
   cause no wake or automatic reply loop. Never keep a process alive solely to poll.
   Project waiting and ready from E's journal. Only F can admit the
   next turn. A wait record or an A2A message reserves no execution rights.

With one slot, A waits, B replies while running, A becomes ready, B stops,
then A continues once. Reverse reply and release order, duplicate the
reply, cancel at admission and wake multiple waiters. Expect zero polls,
model requests and occupied slots for the waiting turn after its own
settlement. Charge other running tasks separately. Count one authorized
continuation and all its calls after waking. Compare process and session
identities before and after. A restored history fails the live reuse test.

Extend [EXP-005 and TEST-TOK-001–008](#work-to-add-to-the-existing-slices).
Hold task, revision, model, effort, tools, cache, context and acceptance
fixed. Compare A (fact preloaded), B (same fact delivered in the planned
input), C (Lead relay), plus a notice requiring no reply. For B−A and
B−C count unique provider requests across **all** participants through
acceptance, including composition, retries and corrections. Target zero
extra turns, calls, processes and sessions for same-input delivery and
notices. Require the accepted result to use the fact, and report undelivered
and unverified facts separately. Record per-role
and total input/output tokens, cache reads/writes without double counting,
cost or quota, turns, SDK calls, events, launches, restarts, reconnects,
sessions and wakes separately. Add missing request IDs or verified counts
at the adapter. Report coverage and unknown deltas when unavailable.
Report sample size, median and p95 in ms for enqueue to acknowledgement
and inclusion separately, event to ready, ready to grant and grant to
start. Never infer savings from event counts. The [run ledger](../scripts/agent-run-ledger.py)
and [operation store](../scripts/agent_run_persistence/operation_store.py)
track execution events and recovery. Neither proves complete provider
request visibility.

#### Capacity and progress across teams

[Parallel work and isolation](../shared/AGENTS.shared.md#L70) are instructions.
The [child loop](../scripts/sdk_execution/coordinator.py#L550) selects work
within one assignment. ADM1 must cover shared admission and fairness
across teams for Windows. The SDK limit alone cannot qualify it.

F owns admission to scarce execution capacity. E owns accepted dependencies
and resource holds. On changes to readiness, limits, priorities or edges,
recompute which steps fit the authorized route, budget, workspace and
local resources. Skip a blocked candidate, explain the blocker and fill
compatible capacity without changing profiles. Stop or revoke without a model call. Do not hold a local slot
while waiting for a remote grant. Recheck both before launch.

* Within a comparable pool, favor verified interactive input over ordinary
  background work, then effective urgency and work actually unblocked.
  Propagate the highest waiting priority along accepted dependencies only.
  Remove it when the last relevant edge ends. Never transfer spending
  rights. Recompute the maximum on each withdrawal. Count distinct
  critical dependencies, ignoring message and subtask counts.
  When fully occupied, wait for the next admissible right. Prefer the Lead
  unblocking four steps before two before a summary, all else equal.
* Break comparable ties by lowest occupied slot-seconds per team weight
  across all hosts, then ready time and stable identity. Use equal weights
  for equal rights and never increase weight by splitting work. Charge running
  time too. Lend idle shares and rejoin at the active service floor without
  earning idle credit. Test three teams, unequal turns and a returning
  team. Compare service shares and longest ready wait, not launch counts.
  Within a class of mutually compatible slots, use every fourth release
  for the oldest continuously eligible step in the fixture. Requeue each
  new turn and each returning blocked step at the tail. With n older
  eligible tickets ahead, at most n protected releases can go to them.
  Flag any wait over 4 × (n + 1) compatible releases. Exclude blocked time.
  Four is a simulation parameter. No elapsed-time bound holds without
  releases.
* Serialize competing wait updates. Before committing a wait, reduce the combined graph of task dependencies
  and retained resources using all/any completion conditions. Reject a
  closed chain A → B → C → A, including a writer needed by C even after
  A returns its slot. Admit a reachable independent alternative D for an
  any-wait. Recheck on loss of D. Show the cycle and owners, request safe
  release or a changed dependency and never steal a writer. A reciprocal
  clarification alone adds no blocking edge.

**One account across machines.** Resolve verified provider identity and
limit scope to one opaque pool key across aliases. Refuse unknown identity.
F tunes one versioned concurrency target per account across participating
PCs, including aliases. Apply the same rule to future cloud workers.
No implicit starting size, reserve or maximum applies, even after restart.
A client setting applies only to its own scope. The target estimates useful
concurrency. It grants no authority or knowledge of a provider ceiling.

Before each grant, count reserved, active and unresolved rights once,
including verified external work without counting it twice. Require prior
admission or a reserved upper bound for every active unit, including children.
Require evidence of idleness before treating an open session as idle. Check the full request
against the current target and every user, provider, budget and resource
constraint. Check limits in their own units. A higher target cannot override
a hard limit. If occupancy reaches or exceeds the target, preserve existing
obligations and queue new work until a confirmed release or a valid target
change permits admission. Recheck on that event. Count disconnected
exclusive shares until confirmed return or revocation. All explicit
limits remain binding. Rank work first. At issue atomically recheck the
attempt, generation, unique occupancy, target version and every limit.
Manual priority selects the next eligible grant without preemption.

F records request identity, node generation, team, attempt, units and
grant generation atomically before acknowledging. A replay returns the
same disposition for a repeated grant and generation. Charge each
independently running unit once even in a multi-unit grant. Check the generation where launch can actually be prevented. Confirm
startup once. Return only proven unused or
settled rights. Revocation, silence, timeout and a missing connection
cannot prove stop. Require final adapter or provider evidence and
exclude delayed starts before reuse. Show the owner and unresolved work
when proof is unavailable. Retain uncertain rights across restart. Reject stale
starts and returns. Block new grants after lost state until outstanding
work and the former issuer's inability to grant are established.

| Coverage | External sessions and operator promise |
| --- | --- |
| Strict | Require a gate before every start or an enforceable bound over all consumers. Reconcile pre-existing activity before enabling. Pause new shared grants on any uncontrolled path, including invisible children. |
| Adaptive | Count unique external starts, retain unresolved rights and show observation age and uncertainty. Pause grants at the target. Report confirmed limit violations separately. Missing observations cannot justify an increase. No hard account guarantee. |
| Orche only | Display managed capacity separately. No claim of free account capacity outside Orche. |

Use authenticated initiation of the individual action. An external process
can automate and an Orche action can be manual. Prefer dynamic priority.
Priority ends with this action. A child or later turn must qualify again.
An optional manual reserve counts toward the same target even when idle.
Charge its user against that reservation once. Manual priority grants no spend.
It trades utilization for lower wait and cannot cover unbounded bypass.
Never preempt a confirmed turn. Refuse a client unable to wait before
start, without a hidden retry.

**Adaptive admission required for Windows (ADM1).** Coverage of external starts and target
selection are independent decisions. The [offline model](../tests/fixtures/coordination/acceptance_model.py)
counts occupancy and replays injected observations. The [SDK coordinator](../scripts/sdk_execution/coordinator.py#L340-L350)
limits concurrent tool calls within a run. Neither coordinates pauses across machines.
F applies [current runtime availability](../shared/references/subagent-operating-model.md#L755-L758)
on launch, settlement and changes in availability, within its observed scope.
Keep the chosen coverage rules. Use three feedback intervals for the
same admission decision. Events and sample size drive updates. The
times below are illustrative. No extra polling is needed.

| Interval | Evidence and decision by F |
| --- | --- |
| Seconds | On grants, sends, completions, tool transitions, waits, manual input or refusals, update occupancy and select eligible work. Apply prohibitions and pauses immediately. A release alone cannot raise the target. |
| Minutes | During long tasks, use completed requests and elapsed delays to assess a provisional step for one model in the current mix. Check peers and manual wait before retaining the step. |
| Hours or days | Confirm, correct or reverse the provisional step using accepted work, quality, retries, cost and quota use. Faster generation alone proves no gain. Keep estimates provisional while comparable outcomes are scarce. |

Distinguish sessions, agent states, in-flight model requests and rights.
Correlate task, attempt, turn and request identifiers. Count each request
once across observers, including visible children and external work.
Count from confirmed send through completion, including the wait for the
first token. Keep sessions open during local tools or waits. Release only
confirmed idle resources. Check each new send, retaining a reservation
where automatic continuation cannot be intercepted. Silence, a lost
connection or missing tokens never prove release. Show the observed
minimum and the unknown remainder.

**Table 8.14.4. Route evidence for the three intervals, December 29.**
This maps the [client matrix](#active-turns-and-external-visibility)
to remaining checks in F/H, BIL3 and OBS1. Keep existing permissions
and versions. A field in a contract is a candidate until observed on
that route. The Agent Client Protocol (ACP) bridge and the client's
software development kit (SDK) can expose different scopes.

| Client | Native or SDK evidence to reconcile | ACP or alternative path to check |
| --- | --- | --- |
| Codex | Match attempt number, request and model to turn events. Separate latest usage from inherited thread totals. Verify retries, cancellation and children. | Check resume and branch. A repeated usage update cannot start a request. |
| Claude Code | Group message fragments by ID. Compare tool events, cancellations, first response and final usage. The first event can precede text. | Separate child totals, delayed reports and unattributed usage. |
| Copilot | Match completion usage to initiator, model, timing and quota. Check resume without replayed usage. | Verify negotiated fields. Without request events use turn estimates only. |
| Antigravity | Reconcile per-turn, session and trajectory totals with child work once. | Correlate invocation hooks with root and child conversations. Do not infer model latency from the first fragment. |
| Kimi | Keep private SDK internals outside dependencies. A step can include multiple attempts. | Use comparable turns. Context occupancy alone supplies neither request count nor cost. |
| MiniMax | Qualify the wrapper version, duration, tools and errors against the terminal summary. | Check incomplete usage, model, stop reason and resumed totals. |
| Grok | Execution disabled. Distinguish step messages from cumulative run totals in fixtures. | Preserve offline inspection only. Context size is insufficient for attribution. |
| MiMo | Verify package identity, message cost and timing definitions before use. | Match model and session. A turn duration cannot establish request latency. |
| Muse | Check hooks for paired request and attempt IDs, retries and missing usage. | Leave experimental updates unqualified until observed independently. |
| OpenCode | For the candidate server, join start, first token, stream and finish by session and message. Include failed attempts. | Reconcile session totals separately from children. Deduplicate repeated updates. |

For every row, record source, version, time basis, join keys and
coverage. Keep request start, first event, first generated token and
completion distinct. A gap in the event stream leaves occupancy
uncertain. Preserve unknown cost and usage instead of filling zeros.
This matrix adds no provider, background probe or dependency.

F first extracts Copilot `assistant.usage` in the SDK adapter. Allowing
this event in history does not collect its fields. Reconcile Codex
last-turn versus inherited totals and Claude segments versus final
results. E collects scoped observations in OBS1. F accounts for cost in
BIL3. EVA2 consumes these results. Use hooks and local OpenTelemetry
only for gaps. Exclude prompts, responses, paths, secrets and tool output.

Next distinguish ACP `usage_update` context occupancy, optional turn
totals in `PromptResponse.usage` and experimental `token_usage` events.
Advertise `clientCapabilities.session.tokenUsage` in v1 only for compatible
pairs with a working parser. Verify actual delivery in v2. One report may
span several requests. If unsupported, retain the route and its protocol
checks. Observing usage grants no control over sends.

H extends the existing route check only for changed or missing evidence.
Keep the revision, system, executable identity, client, SDK and bridge
versions, negotiated features, model and anonymous pool in the local
receipt. Record units, scope, event and receipt times. Label measured,
calculated, estimated and unknown values separately. Count each request
attempt once across sources. Retain retries separately. Check peak and
release across tool use, cancellation and children. Report timing
differences from independent observations in milliseconds and the
percentage of requests missing each field. Without a comparable source
limit conclusions to the observed side. Reconcile unique increments with
same-scope totals after resets and history replay. Separate cache,
reasoning, children, internal calls and unexplained differences. Record
coverage, deviations, anonymized evidence, usability and the next check
for each interval.

The fixed-curve replay applies identical demand to independent pools over
five shared windows. A late quality rejection reverses that window’s
provisional increase once, even after authority changes. Preserve issued
rights and reject stale feedback. This checks a single window correction.
Longer delayed outcomes, peer impact and live provenance remain open.
Do not send extra model requests for tuning.

**Adjusting the shared target.** The pool owner journals the version,
scope, window, reason, expiry and last confirmed target across all hosts.
Reject stale changes. Apply at most one increase per window. Urgent stops
and failed acceptance override provisional gains. Revalidate history when
the account, service tier or quota scope changes. Preserve client settings.

1. Without usable history, start from accounted occupancy and the next
   eligible job. When numeric availability is unknown, admit one job and
   reassess after launch without waiting for all jobs to finish. If an
   indivisible request alone blocks progress, raise the target only enough
   to fit it in full, subject to all hard limits.
2. Compare adjacent levels of actual concurrency within one account,
   model version, reasoning mode, context band and request type. Match
   response lengths, peer mix, external load and resources. Separate
   absent demand, dependency waits and local bottlenecks. Do not attribute
   simultaneous changes to the last grant or add isolated model maxima.
   Check pool and model bounds together. Investigate local slowdowns
   before reallocating work for reproducible interference.
3. Set the observation window, sample minimum, meaningful gain and delay
   between reversals from existing traces before comparison. With stable
   evidence, ready demand and a full target, try one additional right on
   useful work in one scope. Measure before another increase. Retain it
   provisionally only for a meaningful gain within all bounds.
4. Prefer the lower load on a confirmed plateau or equivalent outcomes.
   Insufficient evidence cannot establish a plateau. Step down under
   sustained degradation. Recheck the next lower level as work drains
   after a change in workload. On confirmed concurrency exhaustion, pause
   and reduce the affected target immediately. Respect the wait and
   recovery conditions below before trying another increase.

**Comparing ordinary work.** Maximize accepted work per hour subject to
quality, manual wait, refusal and cost bounds. Use unique accepted counts
for like workloads. For mixed work, apply the same weights to both samples.

| Measure | Interpretation |
| --- | --- |
| Latency | Separate dispatch to first token and dispatch to completion from local queue and tool time. Elapsed time bounds unfinished requests from below. Report median and 95th percentile with enough data. Measure manual wait to admission separately. |
| Generation | Compare tokens per second of observed generation per request. Within one tokenizer and model divide window output by wall time including delays, counting overlap once. With final counts only, use completed cohorts from first send to last reply. |
| Partial evidence | Without tokens compare durations and like completions per unit time. A turn can span multiple calls. Mark missing signals unknown and never increase on that basis. |
| Complexity | Classify by type, size and role before launch. Freeze model-independent weights from median active minutes of accepted peers, excluding queues, external waits and pauses. Refresh between comparisons. Current duration, tokens and retries cannot raise a weight. |
| Useful work | Sum weights once per accepted original task and divide by hours observed. Never credit corrections, children and parent twice. Compare long tasks by start cohort and exposure history, with similar unfinished shares and visible ages. Avoid assigning all credit to the last level. |
| Guardrails | Compare refusals, retries, rework, tokens and cost per accepted volume and quota burn. Report weight coverage. Compare unknown weights within like groups only. Do not rank mixed samples by a single score when coverage differs. |

Use ordinary work and existing events only. No probes, synthetic load,
extra prompts, turns, retries, wake-ups or model calls to select or judge
a target. Never infer or cache a provider limit from throughput.

F and H reuse the traces below. Simulate four busy MiniMax child slots and
deny the fifth until confirmed release. Keep another eligible tree moving. Then
inject HTTP 429 with four causes. Honor Retry-After where supplied.

| Cause | Condition for another grant |
| --- | --- |
| Concurrency | Both hosts pause the affected account, organization or model pool. An independent pool continues. After the delay require confirmed release or fresh availability. |
| Rate | Respect request and token windows separately. |
| Quota | Require verified replenishment. A free slot cannot restore spend. |
| Unknown | As for timeout or rising latency, stop accelerating. Reconcile the original send and peer observations before retry. Never duplicate uncertain work. |

Race both hosts on recovery. Allow only one initial grant if eligible.
A quota reset cannot override a full target or a binding constraint.
Refresh stale evidence before increasing. Pause on renewed overload.

**Acceptance within F/H, BIL3 and OBS1 ([Table A.2](#integration-effort-and-reversibility)).**
Replay identical events
against prior admission and the proposed rule. With sustained demand,
two accounts should approach distinct known optima (for example 3 and 9).
Exercise both directions across six, a plateau, oscillating demand, overload,
recovery and a hard bound below the optimum. A disconnect must never
create apparent capacity. Replaying an event on another host must never
double an adjustment.

- Ten accepted tasks weighted at two minutes each and one at twenty in
  separate one-hour windows each yield twenty reference minutes per hour.
  Retries, splitting and slower execution earn no extra credit.
- Ten sessions with three requests, four local tools and three waits have
  three in-flight requests under full visibility. Check session continuity
  and readmission. Remove one completion and keep its right unresolved.
- Reject faster generation that breaches another model's latency bound.
  Reverse provisional growth on excessive rework. Check a decision during
  a long task. Replay affected transitions without tokens or request events.

Compare the measures above, time to stability, idle time by cause and
direction changes. Reconcile calls by task, attempt and request. Require
zero extra model calls for tuning and none during offline replay.
Incomplete accounting cannot prove zero. On regression disable tuning
and admit one job at a time, preserving grants, constraints and history
without restoring a fixed cap. See the revised cost in Table A.3.

**Offline replay on December 29.** In [the existing fixture](../tests/fixtures/coordination/acceptance_model.py),
each of five windows offered twelve tasks. Fixed occupancy stayed at
six. Two supplied curves of accepted work yielded 6, 5, 4, 3, 3 and
6, 7, 8, 9, 9. A binding five-unit limit kept the latter at five.
After a quality refusal the target fell from four to three. The pool
kept the fourth obligation, rejected a repeated window and a former
issuer, and admitted a replacement only after verified release below
three. The curves and quality signal were inputs. Account throughput,
simultaneous live tuning, cross-host recovery and tuning cost still
need evidence. No model ran in the replay. These fixed curves check response only. See the additional replay below
and the Windows commitments in Table A.2.

**Additional offline evidence, December 29.** Run
`python tests/fixtures/coordination/acceptance_model.py` with assertions
enabled. At target nine the model issued nine rights without a hard limit
and five under a limit of five, before and after recovery. Four managed
rights plus one unique external occupation blocked the next manual start
under that limit. A duplicate did not consume another right. Recheck at
the executor. A late rejection must match the recorded attempt and launch
generation. A replacement attempt cannot reverse another attempt's gain.

Two synthetic accounts started at one and shared 17 virtual hours of
demand. The simulator supplied worker capacity, not a table of rates.
With six ten-minute intervals per hour and equal jobs, the smallest loads
giving the best observed accepted counts were three and nine (18 and 54
per hour). One window with 35 observed requests for 36 results held the
second target at six. Three rejections in 18 reduced the first target
from three to two. The model also changed the comparison cohort. These
results do not determine operational settings, mixed-work throughput,
external coverage, price or two-PC behavior. H still needs the real
observations in Table 8.14.4 and the installed fault cases below.

**Table 8.12.1. Offline fault cases for F and H.** Compare the grant trace against
independent simulated worker start/stop observations after every transition.

| Injection | Required outcome |
| --- | --- |
| Two hosts race for the last right. At full occupancy one host loses only coordinator access | Exactly one winner. Retain the partitioned host's rights. With an unchanged target, one confirmed return on the connected host frees only one right. |
| Crash after commit before acknowledgement, replay, old issuer returns, delayed release | Recover the original grant. No second issuer or launch. The old generation cannot free replacement work. |
| Same team on two hosts, another wakes on a third. Two aliases and a separate account | One team weight, target and grant journal across aliases. Independent capacity keeps moving. |
| Managed and external work leave one right. Human and automation race | Human gets the last right unless already committed. Reject forged priority. Cancel before grant with no late start or lost right. |
| Existing external turn seen twice, idle window, account switch, reconnect, hidden child or lost observer | Count one proven turn once. Reconcile both accounts. Mark uncertainty and withdraw strict coverage where necessary. |

**Dedicated placement cases for Table 9.2.** Repeat on isolated executors
after the offline checks. H records time from each fault to the first
safe new grant, including recovery. Record a blocked interval when none
occurs. A replay is not a new grant. Require zero lost acknowledged grants,
zero duplicate starts and zero overlapping issuers for the same pool.
Check the counters against independent observations, including after restart.

| Fault | Additional acceptance for the selected placement |
| --- | --- |
| One PC off or only its coordinator route down | Hold unknown rights. The other PC gets only the free remainder. Even with provider access, no self-promotion, writer transfer or second pool via an alias, Local, a profile change or restart. |
| All PCs disconnected from issuer | Finish an unrelated local task. Keep in-scope authorized work, queued requests and results. Wait on unverifiable turns. Never invent offline shares. |
| Reconnect without transfer | Reconcile grants, live attempts and outside load automatically. Wake eligible work once on change. A lost response cannot repeat execution or trigger a model call. |
| Standby off, then primary lost | Primary can serve alone. An incomplete or unproved copy blocks promotion. Test a missing tail as well as a gap. |
| Two candidates, then old primary returns | Reject contested ownership. Exercise transfer and return under the same checks. Reject delayed starts and releases from the former generation. |

Trace candidate exclusions, initial and inherited urgency, service shares,
manual wait, concurrent peaks and rights per step, duplicate counts,
stale denials, replays and seconds uncertain, idle and recovering.

#### SRV1, recovery and placement

![Figure 2. Local simulation of a request between independent Leads](../assets/plan-remote.svg)

**Figure 2.** The peer runs its own assignment. The requesting Lead retains
acceptance. Only the local substitution belongs to SRV1.

Use the [local SRV1 boundary](#gaps-and-ownership) to simulate two instances.
The sender requests review at a fixed revision. The peer chooses a route
and returns evidence. A fixed remote command instead leaves execution
choice with the caller. [Stopped handoff](#6-safe-cross-host-continuation)
moves existing work only after writer reconciliation. Repeat with other
node roles and an independent peer. Reject delegation back through the
same ancestry or beyond the allowed scope and depth.

For [A2A 1.0](https://a2a-protocol.org/v1.0.0/specification/) use Agent Card
skills for discovery and an explicit authorized recipient binding on shared
endpoints, checked by the receiving team for the named skill. A direct Message can answer without admitting a Task. Map
clarification to `INPUT_REQUIRED`, refusal to `REJECTED` and evidence to
Artifact. Deduplication by `messageId` is optional (§3.3.1). Idempotent cancellation can still encounter a missing
task. Persist evidence locally before remote retention expires.

| Identity at origin | Durable link and recovery |
| --- | --- |
| Local task and owner from E, attempt from F | Journal the revision, scope and recipient before dispatch. Reopen the same attempt. Only proven non-send permits unambiguous retry. |
| Message from sender, remote Task and context from peer when available | Bind peer and message to the attempt, then record returned identifiers. Reconcile by known task or a supported lookup. Missing ID after transmission leaves outcome unknown. Context alone proves no completion. |
| Session from adapter | Bind process, connection, session and turn separately. A new client resumes observation from the journal. Session identity cannot authorize a rerun. |
| Result from receiver, artifact from producer | Bind evidence, digest and revision to the original attempt. Preserve partial and late data. Deduplicate acceptance independently of notification. |

The [local SDK contract](../scripts/sdk_execution/contracts.py#L177-L182)
already separates launch (`external_dispatch_id`) and receipt
(`external_evidence_run_id`). [Receiving](../scripts/sdk_execution/receiving.py#L395-L467)
matches an admitted launch and exact local artifact bytes, settles the
launch and rereads the ledger. F must still correlate a peer Message, Task
and Artifact with that attempt. E retains the mapping. The requesting
Lead judges sufficiency after D's independent review.

Restart either side before send, after transfer and before ID receipt.
Separate cancellation request, remote status, proven stop and acceptance.
On revoked access or changed account, model, allowance or capabilities,
block new effects while retaining authorized cleanup, cancellation and
evidence recovery. No blind second write or charge.

#### Local, Hybrid and Cloud

**Figure 3. Windows placement and dedicated profile.** Follow the
[existing Host call](#task-control-and-tool-access). In Local both roles
run on one PC. In Hybrid either machine can host the single issuer.
A dedicated profile places only the issuer on a separate host. The dashed
edge shows a passive copy for that profile. It confers no authority.
Independent Leads keep their assignments. The optional Orche Server and
Cloud placement do not own the minimum link.

```mermaid
flowchart TD
    L["Lead on PC 1"] --> H["Host 1"]
    P["Lead on PC 2"] --> J["Host 2"]
    H -->|Request| F["F · one active issuer · PC or dedicated host"]
    J -->|Authenticated request| F
    F -.->|Journal| C["Passive copy on standby PC"]
    F -->|Generation| X["A · recheck on PC 1"]
    F -->|Generation| Y["A · recheck on PC 2"]
    X --> R["Local data and executor 1"]
    Y --> S["Local data and executor 2"]
    R -->|Evidence| L
    S -->|Evidence| P
    classDef task fill:#15579a,stroke:#084172,color:#fff
    classDef rights fill:#7734a4,stroke:#55207b,color:#fff
    classDef node fill:#007568,stroke:#005044,color:#fff
    class L,P task
    class F,C rights
    class H,J,X,Y,R,S node
```

F records the grant before replying. The node acknowledges that exact
generation and confirms startup separately. On reconnect, reconcile
outstanding rights before replacing a node or changing modes. Returning
a slot cannot transfer a writer. The Lead requires independent review before acceptance. Use [the handoff procedure](#6-safe-cross-host-continuation).
Preserve the [three plans' boundaries](#task-control-and-tool-access).
Orche owns admission and acceptance, MCPHub owns its optional catalog
and Nabla owns engineering data and results.

**Table 9.1. Placement decisions for one core.** Apply the
[Table 8.12.1 fault cases](#capacity-and-progress-across-teams) to each
shared account. F and H replay the same races, partitions, recovery,
team weights and aliases for both issuer designs.

| Placement of the same owners | Boundary and return condition |
| --- | --- |
| Local, required default | Full local execution without a service. Switching modes never resets a shared account. Offline, continue independent work and pause new shared starts. If exclusive shares are ever enabled, count each once at issue and target changes until former rights are provably unusable. A timeout cannot reclaim one. |
| Hybrid, required capability activated on demand | ADM2 connects two authenticated PCs through one issuer on a participant. Register and revoke generations. At launch check project, revision, rights, process and receiver. Keep sources and credentials local. Send authorized metadata and evidence only. Reconcile before replacement. No automatic migration or global Root. |
| Hybrid with a dedicated issuer, required only in the selected profile | Configure the endpoint in the profile. Send scoped identifiers, generations, state and approved aggregates only. Leads, teams, clients, data, provider keys and execution stay on PCs. No model proxy. Add further PCs by the same enrollment. |
| Cloud, optional | Require explicit project and compute approval, isolated executor access to selected revision and inputs, and scoped return of artifacts and evidence. Verify revision and independent review even with the PC off. Charge infrastructure separately. No copied subscription, secret transfer or paid fallback. |

| Cloud operation | Minimum data and authority |
| --- | --- |
| Observe | Give the authorized viewer task state and observation revision only. A read cannot approve spend or move source. |
| Execute | Send the selected revision and approved inputs only to the admitted isolated node. Validate scope and compute allowance again there. |
| Return | The original receiver checks the scoped artifact, producer and revision. Reject late substitutions. Review stays independent. |

**Table 9.2. Issuer choice for shared rights.** Keep every acknowledged
grant through recovery. Without proof of continuity freeze new grants. A stale replica can neither issue nor release rights.
An unreachable worker retains its rights while the issuer can allocate
the proven free remainder.

| Design | During partition | Proof before recovery | Cost and decision |
| --- | --- | --- | --- |
| One recoverable issuer on a PC or hosted machine | Only the active issuer grants. Disconnected clients can use only rights already assigned to them. | Recover the durable record and exclude the old issuer before replacement. | Required two-PC baseline. Measure time to the first safe grant and monthly operator hours. |
| Dedicated single issuer with a passive copy on one designated PC | Continue primary operation if standby is off. If both PCs stop, retain the journal for authorized clients. | Follow the transfer below. A returning primary starts passive. | Separate placement acceptance in ADM2 and QA1. No change to Local or two-PC Windows entry requirements. |
| Replicated issuer | Only a majority can commit. Without one all replicas observe. | Preserve committed grants across elections. Block stale starts and returns. | Extra replicas and election recovery. Consider only after repeated measured misses of the agreed recovery budget. |

**Transfer and return.** F durably records the pool, target revision,
operation, attempt, grant, generation, outcome and sequence before replying.
Copy the ordered journal to a designated standby outside the primary.
Verify a continuous prefix against an independently established final
commit position and contents, including grants whose replies were lost.
A continuous old prefix alone proves nothing about the tail. If the primary
served while isolated, require evidence covering that interval or wait.

A must prevent the former issuer from granting and prove one successor.
Only then can F establish the final journal boundary. F checks the copy, reconciles attempts and outside load, retains unknown
occupancy and records the exclusive successor and higher generation before
resuming. A rejects old generations again at execution. Fail closed on any
missing proof. Neither elapsed time nor a changed address transfers the
role. Synchronize the returning host and repeat the same procedure in
reverse. B shows issuer, generation, pause reason and last reconciliation
time in the existing view, with missing observations marked unknown.

With three voting members a current majority must commit. One surviving
server with both PCs off cannot form that majority. An independent single
issuer can still serve other eligible clients under its existing limits.
Choose replication only on the measured trigger in Table A.4.

Compare time to first safe grant, operator hours and cost on the same
fault schedule. The [offline traces](../tests/fixtures/coordination/acceptance_model.py)
use injected delays and cannot establish live recovery time or zero loss.
Keep storage and cluster choices open. Include the two-PC connection and recovery in ADM2. Price extended administration, browser
access, cloud workers and replication separately under
[Table A.4](#integration-effort-and-reversibility). Do not count SRV1, Desktop,
handoff, local scheduling or A2A twice.

Extend [external controls](#external-control-coverage) and
[Desktop](#desktop-client-and-acceptance) for optional browser and phone
views. Show tasks, node freshness and wait reasons. Separate managed and
external usage from estimates and uncertain grants. Show the target,
reason for change, hard limits and admissible Orche grants after accounting
for uncertainty. Claim free provider capacity only with proof. Otherwise
display unknown. Resume notifications by
cursor and reconcile gaps. Separate submit, spend approval, cancellation
and continuation rights. Bind commands to operation and expected revision
so refresh or two clients cannot duplicate work. Show stale views and
unknown command outcomes. No shared client database, mandatory provider
proxy or product dependency. Real node isolation, partition recovery,
client hooks and provider accounting need live evidence. QA1 requires the two-PC race and recovery on the installed pair. No network was opened for this planning audit.

**Offline design check, December 29.** Run
[`python -B tests/fixtures/coordination/acceptance_model.py`](../tests/fixtures/coordination/acceptance_model.py)
with assertions enabled. The model exercised
ten reply/release/cancel schedules including a reply already consumed,
one simultaneous wake-up, four all/any cases, five delivery decisions,
five external/manual choices and three adaptive counts. Both serial orders
for the last right, followed by lost acknowledgement, partition and return,
peaked at six simulated workers across 33 checks per order. Two aliases
shared that ceiling while an independent pool continued. In the four,
two and zero dependency fixture, blocking the first writer promoted
the second at the next compatible release. Inherited urgency
fell from 8 to 5 to 2 as two consumers withdrew. With two older tickets
and urgent arrivals every release, the protected ticket ran on release 12.
In 100 grants of 1, 2 and 4 seconds per respective team, the first team
used two hosts under one weight and the third team
sat out grants 26–60. Occupied times were 60, 60 and 40 slot-seconds.
These are design examples. Durable atomicity, adapter delivery, distributed
coordination and provider usage remain unverified by this exercise.

The timed example also tracks starts and stops independently of the
journal. Four traces of 27 observations exercise both last-slot winners
and two injected issuer recovery times (3 and 2 virtual seconds). With
three workers per host the peak was six. From seconds 5 to 11 three
uncertain rights tied up 18 slot-seconds. One worker stopped at second
7 without a report, accounting for four idle slot-seconds. Each trace
refused a stale grant, start and return plus a duplicate start.
Observed duplicate starts and double counts were zero. Manual waits
were zero or two virtual seconds. An adaptive overrun of one returned
zero available grants. Timings are inputs to the example. No real quorum, stale
replica, independent machine observer or availability comparison was tested.

**Offline evidence for Table 9.1.** In one synthetic ledger, four
nodes held 3 + 1 + 1 + 1 rights. Five workers ran before disconnection.
The sixth used its own reserved share while the issuer was unavailable.
A local stop alone could not free that share elsewhere. Injected
revocation allowed one replacement. Seven distinct attempts ran in
total, at most six at once. Duplicate starts and stale returns failed.
An unrelated pool remained available. The model assumes one ledger and
a valid revocation signal. Actual handoff between deployment modes,
partitioned nodes and durable failover still require independent proof.

### Integration effort and reversibility

Use the [Windows register](orche-2.0-work.csv) and [Table 19](#desktop-delivery-order)
for the dated baseline. Table C still determines completion order.
Numbers 2 and 5–10 below are [route slices](#delivery-slices-and-evidence),
not new stages. Each range includes the existing change and verification
allowance for its whole task. No discount for partial implementation.
P0 blocks an affected effect. P1 blocks its qualification.

**Table A.2. Revised allocations, person-days.** Start independent checks
in parallel. On failure keep the last admitted path for future work and
reconcile every open attempt before retry. Never roll back an audit event.

| Consumer, owner and priority | Reuse, prerequisite and smallest remaining change | Pass, refusal and fallback to a safe state | Existing allocation |
| --- | --- | --- | --- |
| Lead and assistants · G/A · P0 | REF3 then REF4. Keep one obligation owner and verify every procedure after reading input. | See [Table B.3](#instruction-budget-and-enforcement). Reject absent, stale or truncated policy before inference. Retain full installation. | 5–9 + 6–12 in Refactoring |
| Native and SDK workers · C/F · P0 | Slice 2. Extend ROU2 after ROU1 and CLS1 from preview to exact dispatch and return binding. | Alter the checkpoint or account on the same endpoint. Refuse a stale attempt and keep preview only. | 4–7 |
| Tool callers · B/F · P0 | Slice 5. MCP1 → MCP2 → MCP3, with ROU2 and BIL2 at issue. Recheck effective tools on resume. BIL3 follows BIL2. | Decline an inherited tool or second spend. Keep the grant closed and the outstanding allowance reserved. | 2–4 + 3–5 + 4–7 and BIL3 3–6 |
| Independent Leads and mixed teams · E/D · P0 | RUN3 after RUN1 binds mail, acknowledgment, waits, children and cancellation to each attempt. RUN5 after RUN3 and FIX1 checks peer acceptance, clarification or refusal independently. Keep RUN2 and RUN4 accepted. | [Reply races](#addressed-mail-and-turn-boundaries) must wake the same supported session once. On ambiguous delivery keep mail pending and reconcile before retry. No model turn for mail or polling. | RUN3 10–19 and RUN5 6–11, including the 8–15 increment below |
| Shared local account · F · P0 | ADM1 after RUN3, ROU2, OBS1 and BIL3. E supplies observations. Combine fair selection, wait cycles and feedback at one atomic grant. | [Replay](../tests/fixtures/coordination/acceptance_model.py) cold start, competing teams, inheritance, mix changes and gaps. Preserve rights on a quality reversal. Disable tuning on regression and admit individually under the same limits. | 17–33 |
| Two-PC account · F/A · P0 | ADM2 after RUN5 and ADM1. Reuse the identity, revision, attempt and reconciliation contract of the ledger without depending on optional SRV1. A fences stale launches. | [Fault cases](#capacity-and-progress-across-teams) on two PCs under aliases. Race for the last right. Lose the reply before acknowledgment, restart, replay and reconcile once. On lost state freeze new shared grants, preserve prior rights and keep an independent account working. | 15–28 |
| Client authors · F/H · P1 | Slice 7 PRO1 after ROU2. Slice 9 INT1–3 after PRO1, MCP3 and RUN3, plus RUN2 for INT3. INT4 after RUN5. | Use [the role checks](#protocol-roles-and-review-criteria). Reject a transport substitution or wrong stop reason. Disable only the failed binding. | 4–8 + 3 × 2–4 + 1–3 |
| Bounded tool and dialect trials · F · P1 | INT5 after PRO1, MCP3 and RUN3. INT6 follows INT5. | Reject any extra tool, changed dialect or unapproved endpoint. Restore the previous adapter before new work. | 4–7 + 4–8 |
| Operator · B/E/H · P1 | Slice 8. Use RUN4 for GUI1 and OBS1. Add GUI6 visibility after GUI2, RUN3 and OBS1. GUI4 needs GUI2, MCP3 and RUN5. | Switch roots with an open read and reopen after cancellation. Reject stale replies. Fall back to the last qualified read-only view. | GUI0–6 29–51 in total, OBS1 5–10 |
| Assistant and QA · H/E · P1 | AST1 after CLS1, ROU2, BIL2 and MCP2. EVA2 follows EVA1, RUN4 and RUN5. | Refuse unauthorized edits. Distinguish measured usage from unknowns. Withhold acceptance for an unobserved client. | 3–6 + 4–8 |
| Future remote caller · F · optional | SRV1 after ROU2, BIL2, RUN3 and RUN4. Replay one observation and one interrupted command locally. | Revoke and drop a reply. Reconcile one attempt. Retain local-only operation. | 2–4 in Advanced |

**Table A.3. Reconciliation, person-days.** Rows overlap. The first two
columns apply the same acceptance boundary, including ROU1 at zero,
to isolate the Teams increment.

| Scope | Prior tasks and days | Increment | Revised tasks and days |
| --- | ---: | ---: | ---: |
| Windows QA1 | 37 · 136–249 | 40–76 | 39 · 176–325 |
| Windows plus optional connector | 40 · 145–267 | 40–76 | 42 · 185–343 |
| QA1 with REF3 and REF4 | 39 · 147–270 | 40–76 | 41 · 187–346 |
| Same plus optional connector | 42 · 156–288 | 40–76 | 44 · 196–364 |
| All fixed estimates | 76 · 401–776 | 40–76 | 78 · 441–852 |
| Fixed plus 52 qualification units | 76 · 427–828 | 40–76 | 78 · 467–904 |

**Table A.3a. Allocation of the increment.** Use the existing event store,
client hooks and one approved two-way transport. Assume one installed
Windows pair, no new server and no new provider. The lower bound assumes
compatible receipts. The upper bound allows for interrupted handoffs,
partial observations and contention. Re-estimate if the selected transport
cannot carry authenticated messages. Operation is an estimate per month.

| Work within the register | Build | Verify | Once | Monthly |
| --- | ---: | ---: | ---: | ---: |
| RUN3 delivery and wait, RUN5 peer review | 4–7 + 1–2 | 2–4 + 1–2 | 8–15 | 0.5–1 |
| ADM1 priority inheritance, cycles and fairness | 4–8 | 3–6 | 7–14 | 0.5–1 |
| ADM1 controller, scoped feedback and rollback | 6–11 | 4–8 | 10–19 | 0.5–1 |
| ADM2 authenticated link and reconnect | 3–5 | 2–4 | 5–9 | 0.5–1 |
| ADM2 durable issue, fencing and recovery | 6–11 | 4–8 | 10–19 | 0.5–2 |
| Total increment | 24–44 | 16–32 | 40–76 | 2.5–6 |

Move 30–57 days out of the former options (mail, fairness and two-PC
issue including the link). The controller adds 10–19 for decisions and
verification beyond OBS1 collection and BIL3 funding. Keep these two
inputs, the existing RUN3/RUN5 work, REF3/4 and final QA1 review priced
once. H consumes the new evidence in QA1. SRV1 remains a local contract
replay. Its result cannot prove network admission. No fixed row was
removed. Expanded Rust migration and separate MCPHub work (8–16) stay
outside the increment.

**Table A.4. Optional choices outside the totals.** Revisit only on the
stated trigger. Assume one selected binding per side and no fleet
migration. Reuse the minimum issuer. The selected dedicated placement
has its own estimate below. Charge additional nodes only on demand.

| Trigger and owner | Increment, risk and acceptance before enabling | Build + verify | Operate per month |
| --- | --- | ---: | ---: |
| Additional managed nodes need operator controls · A/F | After ADM2 add inventory, scoped delegation and rotation for one managed group. Test loss of operator access, stale enrollment and revocation. Return to the two-PC profile after reconciliation. Exclude ADM2 transport, SRV1, browser UI and hosting. | 4–7 + 2–4 | 0.5–1.5 |
| Required external start control · F/H | Qualify a pre-start hook for one client including children. Drop the strict claim if coverage fails. | 2–5 + 2–4 | 0.5–1 |
| Both IDEs require Orche · F/B | One headless ACP Agent after local parity. Reject recursion, disconnect safely and disable registration on failure. | 4–8 + 3–5 | 0.5–1 |
| An autonomous peer requires a wire protocol · F/E | One A2A direction after SRV1 and a proven peer. Verify scoped artifact recovery. Disable that binding on ambiguity. Price shared encoding once. | 4–8 + 3–6 for the first direction | 0.5–1 |
| Remote callers need the opposite A2A direction · F/E | Add only the reverse binding on the same qualified transport. Prove separate caller authorization and local acceptance or refuse admission. | 3–5 + 2–4 | 0.5–1 |
| Mobile oversight required · B/F | One browser view over the admitted service. Test stale commands and double submission. Return to read-only mode. | 5–9 + 3–6 | 0.5–2 |
| Work must run with the PC off · A/F | One isolated cloud executor after Hybrid. Verify revision, revocation and artifact return. Withdraw access on failure. | 7–14 + 5–9 | 1–3 |
| Single issuer fails the agreed recovery objective · A/F | Add quorum to that issuer. Prove one granting majority under partition or freeze admission. | 8–16 + 6–12 | 1–3 |

Hosting, storage, traffic and inference charges need measured load and
an approved tariff. Keep those unknowns separate from operator time.

**Dedicated profile increment to ADM2 and QA1.** Engineering estimates in
person-days for one existing host and two PCs, one designated as standby.
A/F configure placement and B exposes issuer state (1–2 build, 1 check).
F/A preserve and verify the off-host copy (2–4 build, 1–2 check).
F/A and H exercise exclusive transfer and return on isolated nodes
(1–2 build, 2–3 check). Increment 4–8 build plus 4–6 check = **8–14**.
Allow 0.5–1.5 operator days per month for copy monitoring and recovery drills.
Reuse the two-PC transport, grant protocol, fault fixtures and QA1 evidence.
Do not add quorum, new hosts or a second acceptance run. The Windows
selection covers 39 tasks and 176–325 days, 41 and 187–346 with REF3 and
REF4. For this profile only those ranges become 184–339 and 195–360.
Operation rises from 2.5–6 to 3–7.5 days per month. No deployment is implied.

#### Distribution and independent operation

**Table A.5. Delivery boundaries.** Compare the [main source](https://github.com/applicate2628/Orche/tree/f591d8ef69d0475e070df6b7e48d5f90d226636c)
and [draft source](https://github.com/applicate2628/Orche/tree/db95e94b4e1314e38756a8b3b6d7f48752e0a88f).
Both carry the same [license](../LICENSE). Published designs and source
do not establish operational acceptance or exclusivity.

| Published basis | Remaining outcome and owner | Delivery and rights check | Acceptance |
| --- | --- | --- | --- |
| CLI, SDK, MCP and existing role contracts | E binds attempts in RUN3. D verifies peer messages and wakeups in RUN5. F owns the adapters. | Local adapters and interoperable formats with licensed source | Two independent Leads, retry without duplicate work. No paid account required for core coordination. |
| Routing policy, role costs and local rights | F retains admission and accounting under ADM1/ADM2 | Self-hosted client and two-PC issuer, same source terms | Local works offline without registration, remote checks or activation. Teams, diagnostics and reference examples work without a hosted service. |
| Existing selection and usage observations | F/E validate optional advice at the existing decision point | Versioned interface. Check provenance of any separate implementation before distribution. | Send only authorized aggregates. Verify scope, version and expiry. Advice cannot issue rights, override policy, reset usage or spend. |
| Deployment options and EVA2 evidence | A/G inventory delivered files. H verifies composition in QA1. | Separate server operation from delivered clients, browser code and container contents. Check each included file and dependency. | With no adviser, stale or incompatible advice, failure during issue or overlapping identifiers across organizations, preserve isolation and queued work. Replaying the same grant request must never allocate a second right. Reconcile first. No new grant without proven authority. |

Use the [existing publication checks](target-local-publication.md) on
outgoing history, source, docs, examples and artifacts. Extend coverage only
for demonstrated gaps. Exclude private inputs. A/G check authors, file
history, incorporated code, dependency notices and data rights. Exclude
customer data from training and comparison by default. Any exception
requires explicit permission, a purpose, retention period, deletion rules
and a dated, versioned record of rights for each dataset. Preserve
notices and provide access to covered source including modifications when
distributing under [MPL 2.0](https://www.mozilla.org/en-US/MPL/2.0/).
A separate file can have different terms only with an adequate rights
basis. Moving covered code does not remove obligations. Check name, logo
and third-party data separately. See [Mozilla FAQ](https://www.mozilla.org/en-US/MPL/2.0/FAQ/)
and [confidentiality criteria](https://www.wipo.int/en/web/trade-secrets).

After the [free plan is accepted](#complete-the-free-plan-before-commercial-development)
and the owner authorizes an evaluation, compare commercial operation
with self-hosting on the same workload using EVA2 evidence.
Hold accepted quality constant. Measure cost per accepted result,
accepted results per hour, manual wait, setup effort, operator time
and recovery. Count retries and infrastructure. Require zero extra model calls
for coordination. Pay only for measured gains over self-hosting after
all costs and the agreed recovery objective are accounted for.
No service, tariff or license change is assumed.
That future evaluation alone may use **2–4 person-days** for one
commercial delivery inventory and uncovered synthetic checks (1–2 each).
Reuse QA1 and ADM2 results. Exclude service development and ongoing operations.

#### Complete the free plan before commercial development

**Commercial development is on hold.** Document possible extensions only.
Do not build features, prototypes, stubs, interfaces, billing or
infrastructure for a paid offering. Do not start a commercial pilot or
change licensing. Continue the free work, including checks of provider
costs, distribution rights and self-hosted recovery.

The Lead and H must record acceptance of the entire free plan against
the [work register](orche-2.0-work.csv) and the remaining requirements
in this plan. Cover all supported platforms, client combinations,
selected options and required checks, including work without an estimate.
Record decisions and explain why any excluded alternatives do not apply. A blocked,
deferred or unverified free requirement stays open. Neither Windows QA1,
a release nor a merge closes that scope. Require a separate decision
from the project owner before starting any commercial work.

Reserve only the existing boundaries in [Table A.5](#distribution-and-independent-operation).

- **Advice.** At the ADM1 decision, F/E could accept a recommendation
  based on permitted aggregates. Local policy stays authoritative.
- **Operation.** A/F could operate the same ADM2 issuer. Losing that
  operator preserves Local and the existing rules for shared starts.
- **Reporting.** An organization could receive authorized EVA2 totals.
  This grants no access to another organization and cannot change
  BIL1–3 funding, permissions or reservations.

Keep these options out of the free estimates. No new task, dependency,
model call or service is needed to reserve them.

### December 22 delivery reconciliation

- A/H — Distribution candidate preparation shipped in [PR #148](https://github.com/applicate2628/Orche/pull/148).
  The merged tree matches reviewed revision `fb138d5b`; release tooling acceptance
  is separate from qualification of the products it prepares.
- A/H — Installer diagnostics are a separate follow-up (`6847bc88`, then
  `ae230dd1`); publication is not yet confirmed. The upgrade owner must
  preserve verified newer fixes and unrelated user state. The reported Lead
  upgrade from `5ed5be3f` is installation evidence for that revision only.
- E — [#116](https://github.com/applicate2628/Orche/issues/116) owns journal
  write amplification. Migration, preview/replay savings and bounded reading
  are distinct outcomes, not duplicate implementations of the new-event fix.
- F — [#146](https://github.com/applicate2628/Orche/pull/146) remains a separate
  SDK first-use delivery; the negative scenario in #148 does not ship it.
  The Rust work and #121 retain their own owners and acceptance.
- Historical work: reconcile useful changes with the corresponding owners
  above. Confirm recoverability of commits, unique work and necessary
  evidence from the authorized repository before disposing of a workspace.
  Do not count a local merge, matching title or stale copy as delivery.

The [outcome register](#outcome-register) tracks longer-term product work.
The November delivery order and open-ticket table below are historical
checkpoints, not instructions to repeat completed work or a second queue.

### December 27 historical work review

[PR #200](https://github.com/applicate2628/Orche/pull/200) delivered the
Windows validation correction, CFG1 and the EVA1 corpus. The first two rows
record their acceptance criteria. The remaining rows are follow-up work.

| Existing owner | Scope | Acceptance on the receiving revision |
| --- | --- | --- |
| Windows package validation | Shipped in #200. Compare stable observations through the path and open handle. | Accept an unchanged file when the two clocks differ. Detect replacement and changes within either observation stream. Reuse the Windows validation tests. |
| CFG1 and EVA1 | Shipped in #200. Keep the two source results separate from live evaluation. | For CFG1 compare the five input layers, six presets and missing settings on both clients without writes. For EVA1 keep the participant input separate from expected results and reproduce both cases before measuring EVA2. |
| OPS1 and RUN3 | Reconcile interrupted pipe handoff against [#175](https://github.com/applicate2628/Orche/pull/175) and [#183](https://github.com/applicate2628/Orche/pull/183). The historical patch conflicts with the receiving code. | Exercise both sides of the handoff, an interrupted close and descriptor reuse. Only the current owner may settle a handle. Keep the SDK work in [#199](https://github.com/applicate2628/Orche/pull/199) distinct. |
| HUB1 | Distinguish a failed observation from a successful empty service list. MCPHub owns consistency of its cached rows and error. | Exercise both results through the optional adapter. Opening Orche stays passive. Verify Orche still works with the adapter disabled. |

For an earlier routing or UI result, separate evidence review, offline
replay and simulation. Bind an inspected frame to the build, scenario,
visible detail and UI state. Replay only the recorded inputs with their
original configuration and policy in isolated roots. Evaluate the route
or refusal without dispatch. Missing or decision-changing redactions
leave that historical outcome unconfirmed. Label simulated responses
separately. They cannot establish what a live client did.

MCPHub retains its own [delivery plan](https://github.com/applicate2628/mcp-local-hub/issues/700).
Its status cache and independent scheduler test expectation belong to the
corresponding Hub owners. Neither is an Orche runtime dependency.

For work that creates a checkout, record its owner, base revision and
purpose in the existing work item. Before disposition, inspect the index,
working files, untracked inputs, incident-specific evidence, stashes and
linked worktrees. Check that another worker can resume from the authorized
repository. Preserve any unique or actively used state and record the
remaining owner and reason. A missing Git directory or matching file
alone cannot settle ownership. A read-only chat needs no checkout.

Count accepted work once. The following December 27 estimates describe
their original scope. Use the [current order](#delivery-sequence) for new work.

### December 27 requirements reconciliation

[Filter the 1,060-row evidence table](orche-2.0-requirements.csv) ·
[Read the audited source](https://github.com/applicate2628/Orche/tree/390817d13de3c2317c83f559d03286770c5f66e9) ·
[Return to delivery slices](#delivery-slices-and-evidence)

**Start with the failing checks and the missing permission decisions.**
Reuse the existing resolver, ledger, review state, installer and Codex tool
scope. The highest-value integration test is one task from selection through
refusal or an observed result. A desktop preview can use that same read path.
Keep execution disabled for a route whose effective recipient, authority or
required tools cannot be established.

#### How to read the reconciliation

Table 1 counts each registry ID once. A behavior can appear as a goal, a
decision, an invariant and a test. Group fixes by their owner before sizing
work. The counts measure historical statements, not engineering effort or
product completion. A missing historical mechanism needs a decision on the
surviving behavior before it becomes delivery scope.

| Area | Met | Partial | Gap | Replaced | Deferred | Verify | Artifact | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline, packaging and lifecycle | 8 | 134 | 55 | 29 | 12 | 4 | 1 | 243 |
| Routes, providers and tool grants | 10 | 180 | 50 | 30 | 3 | 6 | 2 | 281 |
| Adapters, extensions and methods | 7 | 146 | 69 | 19 | 26 | 4 | 0 | 271 |
| Goals, decisions, invariants and metrics | 12 | 167 | 44 | 19 | 8 | 13 | 2 | 265 |
| **All IDs** | 37 | 627 | 218 | 97 | 49 | 27 | 5 | 1,060 |

- **Met** requires the whole stated contract in the audited source and a
  directly relevant passing check on that revision. For a governance rule
  this can be a test of the rule itself. It gives no credit for observing a
  live provider or enforcing that rule at an untested runtime boundary.
- **Partial** identifies implemented behavior and an outstanding condition.
  **Gap** means no matching mechanism or requested test was identified.
  **Verify** needs an observation such as a measured latency or actual host behavior.
- **Replaced** identifies a conflicting current decision. Preserve the
  surviving behavior when changing the implementation. **Deferred** denotes
  an independent or conditional project. Neither status grants release credit.
  **Artifact** identifies a reference or example without a standalone obligation.

Use the table's `queue` column to find the [primary workstream](#active-delivery-queue).
The source and test coordinates are repository-relative paths and one-based
lines in the audited tree, including references into the **prior** version of
this plan. For a gap, the source is the closest existing boundary inspected.
A direct check may establish only the implemented part of a partial row.
A related check exercises a neighbor or prerequisite. A missing link means
no relevant test was identified. The table cites one representative test
per row, so a passing link cannot override an open finding.

There are 572 direct links, 307 related links and 181 rows without a mapped
test. They reference 391 distinct test functions in 130 files. To rerun a
row, use its recorded revision and combine the test path without the line
number, two colons and `test_case` as a pytest selector. For example,
`python -m pytest tests/test_work_item_state_validator.py::test_pass_without_evidence_fails`.
The selected functions include 373 with passing cases, 11 skipped in full,
one with both passes and skips and six with a failure. A blank observation
has no linked test. The larger case totals in Table 2 include parameter
variants and neighboring checks, including failures outside those links.

The source registry at version 1.6.5 has 782 entries retained in the main
specification, 182 preserved through the registry alone, 64 additions in
1.6.4 and 32 additions in 1.6.5. Its 70 separately qualified module entries
are outside this denominator. Registry file digest (SHA-256)
`f39f91a57bb42f53dd33deaeb893e655594c378c08fe17b31e7b3e66378d58fd`.

- Match by ID and meaning. Of 904 supplied specification line references,
  872 no longer land on a line containing the ID. For `MIG-RTR-001` and
  `MIG-RTR-004` the current text points to a range. The retained definitions
  supply the wrapper migration and rollback obligations.
- The 19 historical implementation nodes name 129 distinct IDs as requirements
  and 43 more as acceptance tests. The 888 remaining IDs have no direct edge
  in those lists. `legacy_nodes` records the suffix after `ORCHE-IMPL-`.
  A blank cell says nothing about implementation.
- Exclude `CLAUDE-PUB-001`, `CODEX-PUB-001`, `ORCH-CMD-001` and
  `FEM-HCURL-001` from delivery estimates as sample references.
  `SHA-256` names the digest used by `TEST-PAR-026`. Keep the substantive
  publication rule under `PUB-001`.

#### Verification and failures

Table 2 separates the original source audit from the update for
[PR #190](https://github.com/applicate2628/Orche/pull/190). That change adds
a narrowly scoped repair for two ownership receipts when a managed Codex
member already has the reviewed desired bytes. The repair leaves the payload
alone. It does not qualify a general takeover of edited files or rebind an
active task. Coordinates were checked again against the merged tree.

| Offline test selection | Cases | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: | ---: |
| [Original tree](https://github.com/applicate2628/Orche/tree/9f9a29c45e948ac0cf08d1ade8642a60870dc08c) `9f9a29c4` | 1,052 | 1,028 | 9 | 15 |
| [Updated tree](https://github.com/applicate2628/Orche/tree/390817d13de3c2317c83f559d03286770c5f66e9) `390817d1` | 792 | 750 | 16 | 26 |
| **Distinct cases across both trees** | 1,634 | 1,580 | 16 | 38 |

Linux, Python 3.12.16 and pytest 8.4.2. The selection includes the linked
test functions and affected neighboring cases. It excludes full-suite,
live provider, real desktop and installed cross-platform acceptance.
Count each test module, class, function and parameter combination once per
revision. The combined row uses the later result for the 210 repeated cases.
The evidence table cites 82 functions from the original run and 309 from the
updated tree. Every met row has its cited check passing on the updated tree.
Windows-only, optional SDK and live-only skips remain open. A passed source test does
not establish that a deployed client has applied the behavior.

Table 3 groups the original failures. See [Table 14](#quality-checks) for the follow-up. These include existing test expectations that conflict
with current behavior. Keep failures visible even when the likely repair
is in a fixture. A failure before an assertion gives no evidence for it.

| Cases | Where the check breaks | Required decision and regression check |
| ---: | --- | --- |
| 5 | Astra High or Extra high reaches profile selection or SDK binding where [native](../tests/test_role_policy_default_profile_floors.py), [critical review](../tests/test_critical_review_trigger.py) and [SDK](../tests/test_sdk_dispatch.py) fixtures expect a separate agreement. | Reconcile the fixtures with the [launch policy](../scripts/model_routing/launch_policy.py) and the [Lead contract](../src.codex/skills/lead/operating-model.md#native-astra-task-dependent-route). Normal non-Max choice within scope needs no extra model-choice approval. Keep Max, task, spending and actual execution boundaries separate. Reaching a mocked binding proves no live launch. |
| 5 | The [client table checks](../tests/test_common_skill_parity.py) expect the earlier Antigravity label. The [current link](../README.md#set-up-a-client) also names the design roles preview. The old literal masks several unrelated change checks. | Assert the client set, destinations and primary role independently. A changed link target or an unapproved client must still fail, even if descriptive copy changes. |
| 3 | [Claude settings fixtures](../tests/test_claude_main_agent_binding.py) fail on preview with an unverified managed document and missing companion. The [installer](../scripts/production_installer.py) refuses that pair before the settings assertions. | Keep the refusal. Use a valid pair for preservation and repeat installation. Separately prove that the incomplete pair changes neither document. |
| 1 | The [next round](../scripts/review_loop_state.py) freezes the file before comparing revisions. Rejection of unchanged input leaves a new snapshot. | Check the candidate revision before making a new snapshot visible or settle only the current attempt's proven file. Compare the entire review tree after refusal. |
| 1 | A [cleanup test](../tests/test_review_loop_state_v2.py) calls the removed `_cleanup_if_unreferenced` helper. | Exercise current recovery through the supported entry point. Preserve unrelated targets and retain files of uncertain ownership. |
| 1 | The [index precedence fixture](../tests/test_mutate_work_item.py) stops at `WI-TRIAL-COUNT` in [run_trial](../scripts/mutate-work-item.py) before inserting a conflicting index. | Reconcile the five-item trial with the current board renderer, then run the actual disagreement and repeat-render assertions. |

#### Work to add to the existing slices

Table 4 assigns each correction to the existing delivery queue. Keep
independent changes separate. Failure examples below specify what would
disprove completion. Reuse checks that already expose the failure.

| Priority and slice | Existing owner and representative IDs | Next change and acceptance evidence |
| --- | --- | --- |
| First · 6 and 10 | D/E · `INV-010`, `INV-044`, `STATE-003` | Make an unchanged review attempt leave the prior round and its files unchanged. Preserve unknown earlier snapshots during recovery. Reach the index disagreement assertion with a valid lifecycle fixture and show that the board still derives from canonical work items. |
| First · 1 and 4 | A/H · `SKM-014`, `INS-002`, `CFG-019` | Exercise clean and held instruction pairs, edited peers, interrupted receipt updates and recovery on the selected client. Compare every legacy key and its source before applying a sparse profile. Unknown settings, executable references or changed source bytes must never expand permission. |
| First · 2 and 5 | C/F · `RTR-026`, `AUTH-013`, `TEST-AUTH-006` | Separate exact profile eligibility from approval to launch and spend. Trace requested and observed model, effort, billing origin and recipient through the existing request and result. Reject unproven funding for a restricted action. Exhaustion, model loss or provider failure must preserve account and billing scope. |
| First · 5 | B/F/G · `TGR-001`, `TGR-004`, `TGR-014` | Before a managed child starts, require explicit built-in-only, resolved or explicit tool intent. Check the reason and required capabilities before accepting built-in-only. Reuse inherited denials, select the narrowest sufficient grant deterministically, bind its digest per attempt and require a newly approved attempt for expansion. |
| Next · 5 and 7 | B/F · `TEST-TGR-001`, `TEST-TGR-010`, `TEST-TGR-011` | Show missing intent stops before spawn. A tool description or result cannot increase authority. Two parallel children with disjoint needs must never obtain the union of the tools. Include unavailable required tools, revocation, cancellation and retained evidence. |
| Next · 2 and 7 | F/G · `CLEAN-005`, `CLEAN-008`, `TEST-ARCH-002` | [Selection](../scripts/sdk_execution/runtime.py) imports Copilot and [Copilot](../scripts/sdk_execution/copilot.py) imports private runtime authority checks back. Break the dependency at the existing request boundary. Prove equivalent acceptance and refusal before and after, including a stale request. The cycle alone does not demonstrate a startup failure. |
| Next · 1, 4 and 8 | A/C/E · `INV-095`, `SKM-022`, `MIG-EXT-001` | Retain the selected skill identity, version, digest and effective generation for the life of the work item. An update must preserve the binding or stop for an explicit rebind. Reopen the desktop on that same state without a new dispatch. Test conflict, disablement and removal with an active consumer. |
| Next · 3 and 9 | C/D/H · `EXP-005`, `TEST-TOK-001` through `008`, `NFR-TOOL-002` | Freeze matched quick-fix and feature tasks. Measure total tokens, handoffs, repeat reads, corrections, review, elapsed time and defects through acceptance. Preserve unknown usage. Report median and 95th percentile. Check the historical warm local readiness target under 100 ms separately from live probes. |
| Before retiring a path · 10 | A/E/H · `PAR-001`, `PAR-008`, `PAR-023`, `INV-046` | Map retained behavior, replacements, reversibility and outstanding tests to the actual candidate. The [baseline pin](../baseline/orchestrarium-v1/baseline-pin.json) still marks signing pending. The [reviewed comparison](../baseline/orchestrarium-v1/reviewed-dispositions.json) names `726a0347`. Regenerate the relevant evidence before claiming parity or removing a supported route. |

**All 32 additions in 1.6.5 concern tool scope.** The two tool rows
above cover all six gaps. Another 25 IDs are partial and one needs measurement. Keep [Codex tool filtering](../scripts/sdk_execution/codex_tools.py)
and its [negative cases](../tests/test_sdk_codex_tools.py). A filtered server
list on one client cannot prove correct intent or grants on every client.
Measure [accepted workflow cost](#4-empirical-evaluation-and-curated-outcome-feedback)
separately. The [existing baseline generator](../scripts/baseline/build_target_effect_baseline.py)
records file shape and still emits unknown runtime metrics.

**Retire obsolete assumptions without losing the guarantees.** Keep one
authoring source and [independent installed copies](npm-distribution-project.md)
for selected clients. Preserve scoped child coordination under Root, separate
native subscription use from externally invoked work, and keep a local Qwen
endpoint distinct from a retired full provider mirror. A mandatory Node core,
a second package graph and a service per registry are superseded. Generic
third-party packages, method-provider switching, optional cross-host transfer
and named preferences need an actual consumer before new infrastructure.

### December 27 work packages and effort

[Filter the task sheet](orche-2.0-work.csv) · [Look up evidence by ID](orche-2.0-requirements.csv) ·
[Delivery contracts](#delivery-slices-and-evidence) · [Desktop scenarios](#desktop-acceptance-scenarios)

[Current remaining scope](#desktop-delivery-order) supersedes the following estimates for scheduling.

**Original Windows baseline for 42 tasks on provisioned hosts** — 137.5–249.5 person-days.
The [targeted verification pilot](#revised-effort-and-acceptance) would
bring this to **133.5–242.3** if it meets its net savings target.
The first useful delivery is a read-only overview in **12–20 days**.
The five tasks for the 16 failures in [Table 3](#verification-and-failures)
were estimated at **4.5–9.5 days**. Together these two independent
results were estimated at **16.5–29.5 days**. Keep this work in the existing A–H queue.

The baseline estimate uses the [reconciled main tree](https://github.com/applicate2628/Orche/tree/d7028d7771362221c13baec5809e69c469fa1dce).
That tree preserves the product revision used for the requirements reconciliation.
The recorded test results remain historical. Nothing here qualifies an
installation, enables a route or changes an audit status.

#### Counting work once

Group by the owner that changes behavior. For example, 31 open tool records
reduce to intent before spawn (MCP1, 8), grant selection (MCP2, 8) and
enforcement per attempt (MCP3, 15). Their combined allowance is 9–16 days.
Third-party self-authorization and per-host qualification belong to EXT2
and PLT6 respectively. A desktop view consumes the decision. It never
implements a second permission system.

In the sheet, each task has one primary A–H owner, delivery slice, starting
file, result and failure check. The file can be the current design where
code is absent. Search an exact space-separated ID in the four ID columns,
then use the unchanged evidence table for source, observed result and limits.

- **872 open IDs** have one primary home each, comprising 627 partial,
  218 gaps and 27 to verify. Only 308 map primarily to the Windows scope
  (247 partial, 56 gaps, 5 to verify). Table 8 covers the remaining 564.
  A home identifies where to start. It does not promise full closure across
  clients, versions and operating systems.
- **183 context IDs** carry no automatic charge. Keep 37 met behaviors under
  regression checks, use current replacements for 97 superseded designs and
  revisit 49 deferred choices only on selection. Five non-requirement entries
  stay in the [audit](#how-to-read-the-reconciliation). This accounts for
  all 1,060 entries. Rows without open IDs cover current plan obligations,
  failures found in neighboring tests or optional units.
- For a selected result, include every predecessor in `requires` recursively,
  then sum distinct task keys once. Each row prices its own work only.
  An existing audit check, a second client consuming the same decision or a
  second mention in a release checklist earns no second implementation charge.
  For example, OWN4 pins current selections. EXT1 and EXT4 would extend the
  selection to external packages and methods. PLT6 covers shared platform
  work. Re-evaluate the full original obligation before marking an ID met.

#### Windows cost and delivery order

One person-day means eight hours of engineering effort. Low assumes reuse
with the named checks passing after the first correction. High allows
additional changes and retesting inside that same boundary. These are
planning estimates, without measured delivery rates or a probability claim.
Assume working dependencies, eligible accounts, an isolated Windows test
session and available reviewers. Exclude waiting, inference charges, a
second rendering stack and production rollout of experimental routes.

**Table 5. Change effort and verification by primary type, person-days**

| Primary work | Tasks | Open IDs | Change | Checks and review | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Behavior and fixes | 19 | 180 | 40.5–72 | 26–46 | 66.5–118 |
| Integration | 12 | 51 | 22.5–43 | 18.5–34 | 41–77 |
| Refactoring | 4 | 42 | 7.5–13 | 3.5–7 | 11–20 |
| Dedicated verification | 7 | 35 | 0 | 19–34.5 | 19–34.5 |
| **Windows** | **42** | **308** | **70.5–128** | **67–121.5** | **137.5–249.5** |

Each row in the sheet has `change_low` and `check_low`, which sum to
`total_low`. The same rule holds for the high estimate. Verification includes
fixture repairs, negative cases, evidence and review. QA1 covers only final
assembly and receiving. For example, the four targeted refactorings share
skill identity (OWN3), legacy reads (CFG1), task policy (ROU1) and the
Copilot authority boundary (RUN2). The wider Rust migration is separate.

**Table 6. Bridge from the earlier ten-slice estimate, person-days**

| Distinct work | Earlier | After reconciliation | Reason |
| --- | ---: | ---: | --- |
| OWN1–2 and CFG1–3 | 22–38 | 24–41 | Reconcile three ownership records, both client readers and writers, drift and rollback. |
| OWN3–4 | — | 8–14 | Detect alias collisions. Freeze the selected version and recover after an update. |
| ROU1–3 | 6–10 | 9–16 | Separate policy, request binding and explanations with dated observations. |
| BIL1–2 and MCP1–3 | 5–9 | 15–26 | Check funding and every recipient, then isolate tools per child and attempt. |
| RUN1, PRO1 and INT1–6 | 23–45 | 21–42 | Preserve the observed handoff. Cover three fresh direct clients and two pilot profiles. |
| RUN3–4 and GUI0–5 | 33–58 | 33–58 | Six desktop tasks cost 26–45. Read and cancellation owners add 7–13 once. |
| EVA1 and QA1 | 11–19 | 11–19 | Keep the matched tasks and integrated Windows acceptance. |
| FIX1–5 | — | 4.5–9.5 | Two review failures share FIX1. The trial and three fixture families have separate owners. |
| RUN2, RUN5, EVA2 and PAR1 | — | 12–24 | Remove the dependency cycle, verify the handoff, measure total cost and trace retained behavior. |
| **Total** | **100–179** | **137.5–249.5** | **Increase of 37.5–70.5 days at the respective endpoints.** |

A dash means no separately funded allowance in the earlier estimate.
The increase reflects additional scope and more precise boundaries.
There is no assumed percentage saving from grouping IDs.

**Table 7. Cumulative options on the same Windows tree**

| Deliverable | Add to the previous row, including prerequisites | Distinct tasks | Baseline, days | Pilot, days |
| --- | --- | ---: | ---: | ---: |
| Inspect projects, tasks and evidence without dispatch | RUN4, GUI1 and GUI0 | 3 | 12–20 | 12–20 |
| Restore the affected offline checks alongside the overview | FIX1–5 | 8 | 16.5–29.5 | 16.5–29.5 |
| Explain proposed routes and show current settings sources | GUI2 and CFG1 | 17 | 44.5–77.5 | 42.9–74.3 |
| Check fresh Codex and Claude Code sessions and reconcile the existing handoff | INT1, INT2 and INT4 | 25 | 67.5–122.5 | 65.5–118.7 |
| Apply and roll back settings on both clients | CFG3 | 31 | 95.5–170.5 | 91.5–163.3 |
| Follow, cancel, review and reopen through the Windows tray | GUI5 | 34 | 108.5–194.5 | 104.5–187.3 |
| Complete the Copilot trial and the two bounded submodel pilots | INT3 and INT6 | 38 | 119.5–216.5 | 115.5–209.3 |
| Accept the combined candidate and record remaining gaps | QA1 | 42 | 137.5–249.5 | 133.5–242.3 |

Table 7 gives one funding sequence. Independent work can start earlier.
The pilot column models the [targeted scenario](#revised-effort-and-acceptance)
on each eligible task included so far. Both columns are cumulative.
The route explanation alone with the overview (GUI0 and GUI2) costs 37–63
days before full source comparison and unrelated fixes. A fresh Codex
trial with dependencies (INT1) costs 35–64 days. Adding those standalone
estimates would charge shared work twice.

The [observed Antigravity handoff](sdk-execution.md#user-operated-originating-lead-checkpoint-2026-11-19)
already returned a fresh, read-only Codex Consultant result at `c835cc37`.
INT4 therefore costs 1–3 days for comparison of the selected payload,
evidence and affected guarantees instead of 3–6 for a new integration.
Preserve the historical receipt. Changed runtime guarantees may require
separate authorized qualification. A writing Worker, a different originating
host and continuation are outside that receipt. The [pilot](#sdk-submodel-pilot)
is an independent experiment, with one opt-in tool, synthetic data and at
most one model request per admission. Unavailable live entry stays open.

Start the read path, failure groups, ownership preview, legacy reads,
protocol inputs and independent test cases in parallel. The longest
dependency chain by effort at both endpoints runs through FIX3, ROU1,
CFG2, OWN4, CFG3, GUI3, GUI5 and QA1 (35–62 days). This is a theoretical
floor with unconstrained staffing and no waiting. Under the pilot assumption
the same chain totals 33.6–59.6 days. At 20 productive days
per person-month the total budget is about 7–13 person-months. Re-estimate
after the first two rows with actual effort, review time and the observed
cost of each failed case. Revisit the range if the selected renderer fails
[platform checks](#desktop-implementation-and-verification), one conversion
is insufficient or the access route changes.

#### Scope beyond the Windows candidate

**Table 8. Separate increments on top of the Windows baseline, person-days**

| Sheet scope | Rows | Open IDs | Extra effort | Selection boundary |
| --- | ---: | ---: | ---: | --- |
| Operations | 5 | 3 | 26–52 | All five, including overlap resolution, Copilot setup, one Windows delivery channel and issues [#116](https://github.com/applicate2628/Orche/issues/116) and [#121](https://github.com/applicate2628/Orche/issues/121). |
| Matrix | 7 | 22 | 61–124 | Remaining Windows routes 39–81, common process work for two more systems 12–24 and desktops 10–19. Add actual qualification units below. |
| Unit | 2 | 0 | Variable | OSQA costs 0.5–1 per additional admitted combination. PLT7 costs 3–6 per extra streaming conversion. |
| Extensions | 9 | 247 | 53–102 | One pack family, existing isolation, one method and artifact migration, one recipe with a control, second adapter and one parallel workflow. |
| Parity | 5 | 142 | 48–96 | Remaining V1 comparison, frozen impact targets, one optional channel, one retirement family and one release graph. PAR4 assumes OPS3. |
| Refactoring | 4 | 89 | 28–55 | One additional Rust command and hook family, a dependency check and two shared rule projections. |
| Advanced | 5 | 57 | 38–76 | One catalog, promotion trial, reserve policy, two local writers and one stopped handoff. |
| Decision | 3 | 4 | Unpriced | Evidence for a derived index, shared storage formats and opt-in telemetry export is still needed. |
| **Beyond Windows** | **40** | **564** | **By selection** | **Include prerequisites once. Blank effort indicates an open decision.** |

- **Windows plus all five operations tasks** costs **163.5–301.5 days**.
  OPS1 reserves 4–8 only for actual interactions. At the seven draft heads,
  10 pairs share paths excluding release notes. The installer connects
  [#109](https://github.com/applicate2628/Orche/pull/109), [#175](https://github.com/applicate2628/Orche/pull/175), [#184](https://github.com/applicate2628/Orche/pull/184)
  and [#186](https://github.com/applicate2628/Orche/pull/186). The ledger connects #175 and [#181](https://github.com/applicate2628/Orche/pull/181),
  process ownership connects #175 and [#183](https://github.com/applicate2628/Orche/pull/183), and
  [#182](https://github.com/applicate2628/Orche/pull/182) shares instructions with #184 and an Antigravity
  lifecycle check with #186. Recheck the heads before integration. Shared
  paths alone do not establish a conflict. Charge no draft implementation
  a second time.
- **Add the [role and access matrix](sdk-execution.md#approved-roleaccess-acceptance-scope)**
  for a combined **224.5–425.5 days plus 0.5–1 day per additional supported
  combination**. Six four-role paths and two native Lead paths give up to
  26 entries on each of two further systems under this counting convention.
  With all 52 entries the scenario reaches **250.5–477.5 days**. Reuse the
  Windows Codex paths and count any missing role checks or defects separately.
  Do not assume every vendor supports every combination. Keep an unsupported
  target visible for reconciliation.
- **All 77 fixed-size rows plus 52 platform checks** would cost
  **417.5–806.5 days**. This is a stress case for funding choices, with
  bounded examples for the wider work. It excludes further codecs, unselected
  mechanisms, live takeover, additional storage backends, wholesale ports and
  remediation of newly discovered parity gaps. A complete retirement or a
  promise to satisfy every historical statement requires those decisions and
  fresh evidence first.

### December 27 development workflow audit

[Task estimates](orche-2.0-work.csv) · [Evidence and timing](#what-the-checks-cost) ·
[Changes by owner](#where-to-remove-repeated-work) · [Effort scenarios](#revised-effort-and-acceptance)

The [implementation results](#december-27-implementation-and-remaining-effort) update this audit.
Tables 9–12 preserve the original comparison.

**The proposed trial used two groups of tasks.** One covers ownership and configuration.
The other covers routing, funding and tools. These 15 tasks carry 20–36
person-days of verification.
If they save 20% of that effort after setup, the same 42 Windows tasks cost
**133.5–242.3 person-days**. Retain **137.5–249.5** for commitments until
there is a matched labor measurement. The [audit revision](https://github.com/applicate2628/Orche/tree/0dd93b4e47e6504b88f430c3d58de670a11ebae2)
includes [PR #193](https://github.com/applicate2628/Orche/pull/193). The
estimates and historical ID assessments in the two source tables are unchanged.

#### What the checks cost

Table 5 includes 48–87 days of checks inside 35 engineering tasks. Another
19–34.5 days cover test repairs (FIX3–5), independent examples (EVA1),
desktop automation (GUI0), compatibility mapping (PAR1) and receiving
(QA1). Final Windows receiving alone is 6–10 days, about 4% of total effort.
The 48.7% share covers all these activities. It is a budget ratio.

**Table 9. Where the existing evidence overlaps**

| Selection | Task and check pairs | Distinct checks | Repeat assignments |
| --- | ---: | ---: | ---: |
| All 42 Windows tasks | 209 | 180 | 29 |
| First eight in Table 7 | 7 | 7 | 0 |
| OWN1–4 and CFG1–3 with FIX5 | 61 | 53 | 8 |
| ROU1–3, BIL1–2 and MCP1–3 with FIX3 | 80 | 71 | 9 |

Join `open_ids` to [the reconciliation](orche-2.0-requirements.csv).
Of 308 Windows IDs, 210 have a direct test link, 86 a related one and
12 none. Count each test file without its line suffix, `test_case`,
`revision` and `observed` once per task, then once across the selection.
The selections overlap. Across Windows, 28 keys recur. For example,
[one discovery check](../tests/test_role_policy_default_profile_floors.py#L307)
appears under FIX3, CFG2 and ROU1. These are candidate links. They neither
prove 29 redundant runs nor justify a 13.9% labor cut. Keep every distinct
parameter, environment, assertion and missing acceptance scenario. A related
test remains indirect evidence. Historical passes need a current input match.

**Table 10. Median elapsed time in seconds on the audit revision**

| Selection | Cases per comparison | Separate, s | Grouped, s | Elapsed reduction |
| --- | ---: | ---: | ---: | ---: |
| Tool selection and child decisions | 92 passed | 2.49 | 1.27 | 48.9% |
| Role policy, review trigger and pack parity | 87 passed, 9 failed | 10.84 | 9.35 | 13.8% |
| Selected skill installation and refusal | 3 passed | 75.04 | 40.67 | 45.8% |

Runtime medians include interpreter startup and result writing. Linux,
Python 3.12.16, pytest 8.4.2. Compare A (sum of sequential fresh processes)
and B (one process with all selectors) in order A, B, B, A, A, B. Check
one further grouped run with reversed selectors outside the medians. Compare
sorted case identities including parameters, multiplicity and outcomes.
All three batches preserved the case lists and outcomes. Each of the nine
failures kept the same reported message in all seven runs. Four belong to
FIX3 and five to FIX4 in [Table 3](#verification-and-failures).
Outside the timings, 17 more checks passed and the other seven Table 3
failures reproduced. Across both selections that gives **215 distinct
cases, 199 passed and 16 failed**, counting each variant once. The failing
identities match the historical set. FIX1–5 were open at that point. This focused run does
not refresh every historical result.

<details>
<summary>Reproduce the three selections and inspect the timing samples</summary>

At the audit revision, add the repository's `scripts` directory to the Python
import path. Use the same dependencies in both modes. Set
`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` and `PYTHONDONTWRITEBYTECODE=1`.
Time each invocation with the parent's monotonic clock. Use
`python -B -m pytest -q -p no:cacheprovider --tb=no --junitxml=RESULT SELECTORS`,
choosing a new output file each time. Disabling the cache produced the
same unknown `cache_dir` configuration warning in both modes.

- Tools use `tests/test_sdk_codex_tools.py`, `tests/test_sdk_child_proposal.py`
  and `tests/test_sdk_child_choice.py`. A 4.141, 2.337, 2.487 s. B 1.721, 1.186, 1.270 s.
- Policy uses `tests/test_role_policy_default_profile_floors.py`,
  `tests/test_critical_review_trigger.py` and `tests/test_common_skill_parity.py`.
  A 11.144, 10.101, 10.842 s. B 9.350, 10.185, 8.112 s.
- Installation uses `tests/test_selected_owned_skill_install.py` with
  `test_late_selected_source_drift_is_refused_without_effect` (both variants)
  and `test_reconciliation_refuses_hardlinked_payload` as separate selectors.
  A 75.042, 73.702, 80.804 s. B 44.521, 40.669, 36.101 s. The tests install into temporary profiles.

The additional selection included all four `test_context_economy_`
checks in `test_handoff_continuity_contract.py`, five `test_delta_round_`
cases in `test_review_loop_state_v2.py`, status disappearance during
required readback, four rollup checks (JSON shape, empty input, malformed
line and duplicate key), and [three candidate recovery checks](../tests/test_distribution_presdk_layout.py#L419)
(interruption, unknown readback and stale projection). It also included the
remaining failing variants from Table 3. Test modules are under `tests/`.

</details>

These small local samples isolate a scheduling choice. Host load, warm caches
and order can affect the result. No inference, live provider, actual user
profile, release installation or Windows desktop was part of this experiment.
Measure human effort and waiting separately before estimating savings in days.

#### Where to remove repeated work

**Table 11. Actions within existing owners and conditions for reuse**

| Work and owner | Evidence and proposed action | What invalidates reuse |
| --- | --- | --- |
| Skill installation and settings · A/C | [The installer fixture](../tests/test_selected_owned_skill_install.py#L37) builds a predecessor once per module and copies a private profile for each case. Collect compatible selectors together. Keep a clean installation and check edited peers, partial writes, restart and rollback separately. | Different source, package, profile, file identity or target. Keep [the Antigravity bridge](../tests/test_antigravity_sdk_bridge_e2e.py#L19) isolated until relocation and import identity are proved. |
| Resolution and desktop · B/C/F | Use one input table for pins, funding, return recipients, minimum grants and denial. The resolver owns decisions. GUI2 checks display and absence of dispatch. RUN4, GUI1 and GUI0 use the same known events with independent expected results. | Never derive the expected result from the implementation under test. Keep adapter-specific execution, cancellation, accessibility and installed checks. |
| Context and delegation · B/G | [Handoff rules](../shared/references/subagent-operating-model.md#context-handoff-economy) already support sending changed inputs, scope and acceptance. Record repeated reads, handoffs and corrections per accepted task in EVA2. Reuse one authoritative result. | Uncertain inheritance, compaction, changed duties or a different trust boundary require restoring the relevant content. Preserve the [external governance frame](../scripts/provider_prompt.py#L4658). File size cannot establish token cost. |
| Independent review · D | Use the existing [affected-lane transition](../scripts/review_loop_state.py#L1634) after a bounded change. Retain only an unaffected, traceable pass. Let one independent check cover its agreed scope. | Reopen affected or uncertain obligations. [A revision request or unresolved finding](../tests/test_review_loop_state_v2.py#L1206) cannot be retained as a pass. Preserve independent review and required full reviews. |
| Work history · E | [Rollup](../scripts/agent-run-ledger.py#L2542) and [validation](../scripts/validate-work-item-state.py#L13152) acquire the same valid journal separately. Try one identity-bound snapshot per refresh in RUN4. Keep ordinary append cost in [#116](https://github.com/applicate2628/Orche/issues/116) under OPS4. | Refuse changed or incomplete input. Preserve resource limits, separate required [status readbacks](../tests/test_work_items_state_checker.py#L2815), and never cache permission across operations. |
| Pack checks · G/H | [The paired validation](../scripts/validate-slice-a-detached.py#L1287) schedules Codex and Claude. Profile the common child checks below before considering shared preparation in REF4. | Keep both client verdicts. Different checkouts, interpreters, environments, inputs, deadlines or owners require fresh work. Standalone pack checks remain complete. |
| Build and integration · A/H | Inspect a [prepared candidate](../scripts/distribution/README.md#L94) before rebuilding. For the seven drafts in Table 8, compare the installer owner once against the selected heads and merged [#190](https://github.com/applicate2628/Orche/pull/190). Integrate only interacting changes. | Different commit, builder, target, pins or evidence means a different candidate. Retain independent payload verification, reproducibility checks where required and all publication and receiving checks. |

**Run independent work while a dependency is pending.** E can start RUN4
while B prepares overview fixtures. C can compare legacy reads while A
classifies role ownership. D can freeze the evaluation cases before live
access is available. Maintain one writer per shared change. Sequence the
installer edits from the [overlap analysis](#scope-beyond-the-windows-candidate)
by owner and refresh the affected checks after integration. Record time
waiting for access or a reviewer separately. Parallel execution can reduce
elapsed time without reducing person-days.

**Two implementation opportunities identified in the audit.** Table 13
reports the subsequent measurements.

- On the [single-item fixture](../tests/test_agent_run_ledger.py#L1021)
  with one synthetic event, tracing `command_rollup` counted two calls to
  `_read_ledger_image` without supplied bytes. With one additional malformed
  line or a zero-byte journal it counted one. Events and reported errors were
  respectively (1, 0), (1, 1) and (0, 1). The trace counts logical calls.
  Disk traffic was not measured. Compare counts and validation on the same version. Replace
  the source between phases and require an explicit stale or retry outcome.
- In the full source layout, [action selection and child budgets](../scripts/skill_pack_validator_runtime.py#L1743)
  yield 413 applicable actions for Codex and 356 for Claude. Each schedules
  six child checks covering the agents-mode contract, three shared normalization
  cases, the ledger contract and architectural layers. Each also addresses
  the same [shared operating model](../shared/references/subagent-operating-model.md)
  in 30 checks. Count planned actions separately from executed commands.
  Test reading an immutable input once per validator first. Preserve each
  assertion, failure, timeout, cleanup and drift check. Any attempt to share
  child results needs equivalent inputs and process isolation demonstrated
  for both clients before adoption.

#### Revised effort and acceptance

**Table 12. Same Windows scope under alternative labor assumptions, person-days**

| Net reduction in eligible checks | Days saved | Checks and review | Total | Share for checks |
| --- | ---: | ---: | ---: | ---: |
| Original budget | 0 | 67–121.5 | 137.5–249.5 | 48.7% |
| 20% on the selected 15 tasks | 4–7.2 | 63–114.3 | **133.5–242.3** | 47.2% |
| 20% on all 35 engineering tasks | 9.6–17.4 | 57.4–104.1 | 127.9–232.1 | 44.9% |
| 25% on all 35 engineering tasks | 12–21.75 | 55–99.75 | 125.5–227.75 | 43.8% |

The savings rates are assumptions for planning. Apply just one row. For each
endpoint sum the corresponding `check_low` or `check_high` for eligible
tasks, multiply by the assumed **net** reduction, and subtract it once from
the corresponding check and total columns. Charge preparation, automation,
maintenance, extra diagnosis and rework before reporting any saving. A
slowdown increases cost. The 20% pilot needs 2.2–3.8 days recovered from
OWN1–4 and CFG1–3 (11–19 eligible days) and 1.8–3.4 from ROU1–3, BIL1–2
and MCP1–3 (9–17 eligible days). FIX3 and FIX5 supply regression cases
only. Preserve all seven dedicated verification budgets. A pilot needs no
new service or persistent cache. Start by collecting compatible checks in
the same invocation. Reuse [existing baseline comparisons](../scripts/baseline/compare_pytest_baseline.py)
for matched runs and keep distinct revisions separate.

Under that pilot, behavior and fixes cost 63.9–113.4, integration 40.2–75.6,
refactoring 10.4–18.8 and dedicated verification 19–34.5 days. Operations
bring the Windows total to 159.5–294.3. Including the Table 8 matrix and
52 platform checks gives 246.5–470.3. All bounded work with those checks
would cost 413.5–799.3. The same exclusions and prerequisites apply.
Each cumulative scenario credits the Windows change once. The targeted
pilot leaves live trials, other platforms and deferred decisions untouched.
It assigns no extra savings to context, builds, coordination or review.

**Decision after the pilot.** Use the first eight tasks to measure setup
and review costs. They have no repeated mapped checks. Then compare the
two groups in Table 9 on matched inputs. Use existing EVA1 cases and EVA2
records. Separate hands-on time, unattended runtime, queue time, handoffs,
context rereads, retries and corrections through acceptance. Record revision,
target, selectors and observed results. Preserve acceptance criteria before
timing. Compare active hours through the same accepted result, including
preparing reusable inputs. Divide the difference in active hours by the
original hours. Include setup only once and keep the same task mix.
Run isolated and grouped controls and reverse order on representative
cases. Reject reuse on changed outcomes, missing failures, extra skips,
order dependence, shared state or any missed acceptance obligation. Restore
isolation for the affected subset. Only extend a measured net saving to
comparable work after independent review. If labor records are unavailable
or inconclusive, keep the original budget.

### December 27 implementation and remaining effort

**Before the [approved desktop additions](#desktop-delivery-order), 37 Windows tasks remained at 133–240 person-days.** The five
repair tasks in [Table 3](#verification-and-failures) passed their source
acceptance. Their 4.5–9.5 days leave the outstanding budget. That is the
former allowance for completed scope. We have no matched record of the
human time spent or saved. Keep the original task sheet and requirement
assessments as the audit trail.

[Measured results](#measured-results) · [Quality checks](#quality-checks) ·
[Remaining delivery options](#remaining-delivery-options) ·
[Commands](new-session-guide.md#combining-development-checks)

#### Measured results

**Table 13. Local elapsed time and retained results**

| Comparison | Separate or earlier | Combined or revised | Reduction | Result checked |
| --- | ---: | ---: | ---: | --- |
| CFG1–3, three processes to one | 9.23 s | 6.20 s | 32.8% | 29 case executions to 23 distinct passes |
| ROU1–3, BIL1–2 and MCP1–3, eight processes to one | 60.11 s | 39.48 s | 34.3% | 197 to 187 distinct cases, 177 passed and the same 10 required Windows |
| [Antigravity bridge](../tests/test_antigravity_sdk_bridge_e2e.py) | 90.21 s | 31.70 s | 64.9% | 8 of 8 passed in both modes and in reverse order at 32.56 s |
| [Source pack preflight](../scripts/maintenance/validate_source_packs.py) | 30.739 s | 16.139 s | 47.5% | Same 585 Codex and 556 Claude results including multiplicities |
| [Journal summary](../scripts/agent-run-ledger.py), warm, 1 event | 1.415 s | 1.002 s | 29.2% | Identical output and untouched input |
| Warm, 128 events | 0.941 s | 0.745 s | 20.7% | Same checks |
| Cold, 1 event | 7.562 s | 5.204 s | 31.2% | Same checks |
| Cold, 128 events | 4.912 s | 3.452 s | 29.7% | Same checks |
| [Shared operating model](../scripts/skill_pack_validator_runtime.py), Codex | 8.09 ms | 4.13 ms | 49.0% | All 30 assertions matched |
| Same input, Claude | 9.37 ms | 5.16 ms | 44.9% | All 30 assertions matched |

Do not sum the rows. They overlap and use different units and denominators.
These are local Linux measurements with Python 3.12.16 and pytest 8.4.2.
The machine also ran other jobs. Use elapsed reductions as samples,
especially for the single comparisons. No throughput or human effort
coefficient follows from these numbers.

**Installation controls, reported separately.** OWN1–4 took 946.01 s in
four baseline runs and 503.55 s in one grouped run on frozen revised
inputs. All 48 distinct cases passed in both, with 58 executions reduced
to 48. The 442.46 s difference is descriptive. The source and host
load differed. Both timings predate the input guard. We excluded an initial
grouped run with two failures
during concurrent edits, in a Claude update and a repeated skill install.
The rerun on a frozen checkout passed both. These observations motivated the
before and after input check on grouped runs. Discard the comparison on
detected drift. The check cannot prevent concurrent writes.

<details>
<summary>How to reproduce Table 13 and interpret the checks</summary>

Use the [starting tree](https://github.com/applicate2628/Orche/tree/1b0e6d62d881d60addc18d919c10e3db9f4ecbf2)
for the original journal, text and bridge implementations. Follow the
[earlier environment setup](#what-the-checks-cost). Measure each command
from a parent monotonic clock through exit. Reduction is one minus the
ratio of revised to original duration. Use separate report paths.

- For each of the first two rows, run pytest once per task with its distinct
  linked selectors in requirement order. Compare their sequential sum with
  [one grouped invocation](../scripts/maintenance/task_checks.py) on the
  same inputs. Include startup, input checks and report writing. Compare
  module, class, function, parameter, outcome and skip reason in the XML
  reports. Collapse only identical repeats across tasks. Use the medians
  of A, B, B, A, A, B with the final input guard. Configuration samples
  for A and B were 8.460, 9.901, 9.231 s and 7.453, 6.200, 5.614 s.
  Routing samples were 67.270, 55.432, 60.111 s and 39.790, 39.479, 38.123 s.
  Discard earlier exploratory timings without the guard.
  The pilot still lacks linked tests for CFG-005, TEST-MP-006 and MPR-026.
- Run the bridge module against the original and with only its fixture
  changed. Eight installations became two. One cold test remains. Seven
  fresh copies use the original absolute path, each with its own files.
  Verify neighboring files, installed module cleanup and the separate
  streaming case. Native provider execution was simulated.
- Run both standalone source validators sequentially and compare with
  the paired command on the same corrected code. Three trials per arm in
  order A, B, B, A, A, B. Medians of 30.739, 28.325, 31.545 s and
  16.139, 17.299, 13.158 s. Compare each multiset of successful checks
  with the four shared and 581 or 552 client checks. The four identical
  actions launch six subprocesses once instead of twice. A common failure
  invalidates both results. Keep independent qualification.
- On the [synthetic history](../tests/test_ledger_resource_budget.py)
  use `fixture(path, count)` and invoke
  `python -B scripts/agent-run-ledger.py --work-item ITEM rollup --json`.
  Use the same six-run order and medians, with separate prefilled and
  empty bytecode caches. One bounded acquisition now serves both parsers.
  One final verification remains. This saves one acquisition and one
  validator load per single-item invocation. A changed or inaccessible
  journal fails. Append costs under [#116](https://github.com/applicate2628/Orche/issues/116)
  remain separate.
- For the last two rows, isolate the 30 applicable actions on
  `@ROOT/shared/references/subagent-operating-model.md` in each client's
  `validate_pack`. Alternate order over 21 pairs of ten calls per side
  and take the median time per call. Count file opens separately. Thirty
  became two, one capture and one identity and byte check. Repeated inputs
  are held in memory for one validation only. These times exclude the
  rest of the pack.

</details>

#### Quality checks

The [215-case control](#what-the-checks-cost) moved from **199 passes and
16 failures to 215 passes**, without skips. The rerun comprised 212 checks
plus the three isolated Claude installations. The XML comparison matched
214 exact case names. The remaining SDK case retained its provider, model,
effort and approval input. Its final parameter, the expected refusal,
changed from true to false under the existing [launch policy](../scripts/model_routing/launch_policy.py).
This reaches a test double at binding. It authorizes no actual execution.

**Table 14. Completed acceptance in the [task sheet](orche-2.0-work.csv)**

| Task | Former failures | Evidence and boundary |
| --- | ---: | --- |
| FIX1 | 2 | [Review](../scripts/review_loop_state.py) compares the prior revision before staging and binds staged bytes to the request. Repeating an unchanged 2 MiB file formerly left a second 2,097,152-byte snapshot. Now refusal leaves the review tree unchanged. Recovery rejects a linked candidate and preserves uncertain files. |
| FIX2 | 1 | [The five-item trial](../scripts/mutate-work-item.py) checks four open rows and one unverified archive entry. A conflicting completion in the index cannot change the canonical board on rendering or refresh. |
| FIX3 | 5 | [Critical review](../tests/test_critical_review_trigger.py), native routing and SDK checks distinguish in-scope High and Extra high from Max. Retain denial for missing scope, unavailable routes, mismatched permission or unapproved Max. Three additional preference cases outside the 215 were repaired. |
| FIX4 | 5 | [Client membership](../tests/test_common_skill_parity.py) accepts changed descriptive labels and rejects role, client and destination changes. Each mutation starts from a passing fixture. |
| FIX5 | 3 | [Claude setup](../tests/test_claude_main_agent_binding.py) preserves settings bytes and identity on install and reinstall for absent, operator and Lead choices. An unclaimed block missing its companion fails before apply. |

Three stale validator expectations on the starting tree were matched to
the already accepted Codex model addendum and shared interface reference.
Keep exact content checks and substitution tests. The validator runtime
passed 233 cases. Nine separate command tests cover selection, individual
failure and drift. Review and diagnostics passed 185 cases with two Windows
junction skips. Ledger resource tests had 16 passes, one platform skip and
one 30-second child timeout under load. The timed-out case passed on its
own with the unchanged limit. These selections overlap. They do not qualify
a Windows desktop, live billing or an installed release.

#### Remaining delivery options

Tables 15 and 16 preserve the pre-expansion baseline. Use [Tables 17–19](#desktop-delivery-order)
for current work and dependencies.

**Table 15. Remaining Windows effort by type, person-days**

| Work | Tasks | Changes | Checks and review | Total |
| --- | ---: | ---: | ---: | ---: |
| Behavior | 17 | 39–69 | 25–44 | 64–113 |
| Integration | 12 | 22.5–43 | 18.5–34 | 41–77 |
| Refactoring | 4 | 7.5–13 | 3.5–7 | 11–20 |
| Dedicated verification | 4 | 0 | 17–30 | 17–30 |
| **Windows** | **37** | **69–125** | **64–115** | **133–240** |

Filter the [original task sheet](https://github.com/applicate2628/Orche/blob/33e5af28d498637ca02e627bcdd9968485f6dcbd/docs/orche-2.0-work.csv) to Windows, exclude FIX1–5 and sum each endpoint
as in [Table 5](#windows-cost-and-delivery-order). The remaining rows
carry 299 of the 308 original Windows ID assignments. Keep the nine
references on completed rows for traceability. Their wider obligations,
including registry meaning, runtime observation and other client policies,
still need the relevant receiving evidence. Retain QA1 at 6–10 days.
Checks account for 48.1% at the low endpoint and 47.9% at the high one.

**Table 16. Cumulative remaining work in the order of Tables 7 and 8**

| Result | Remaining tasks | Person-days |
| --- | ---: | ---: |
| RUN4, GUI1 and GUI0 read-only overview | 3 | 12–20 |
| Route explanations and settings sources | 12 | 40–68 |
| Fresh Codex and Claude sessions and handoff | 20 | 63–113 |
| Reversible settings | 26 | 91–161 |
| Windows tray and review | 29 | 104–185 |
| Copilot and two bounded submodel trials | 33 | 115–207 |
| Combined Windows acceptance | 37 | 133–240 |
| Include operations | 42 | 159–292 |
| Include the matrix and 52 platform checks | 49 plus 52 units | 246–468 |
| All bounded work with those 52 checks | 72 plus 52 units | 413–797 |

Add the 52 checks only if admitted, at 0.5–1 day each. The other
[scope limits](#scope-beyond-the-windows-candidate) remain. The 15 pilot
tasks still carry 20–36 days of verification. Only a measured 20% net
saving in active effort through acceptance would reduce the Windows
scenario to **129–232.8 days**. Record setup, waits, rework, review and
hands-on time separately in EVA2. No further discount for partial RUN4,
shared packaging, context, concurrent execution or draft integration.

**Starting sequence for this baseline.** Start RUN4 alongside CFG1, OWN1, ROU1 and EVA1. Use
RUN4's known events for GUI1 and independent GUI0 expectations. The
longest remaining dependency chain through CFG1, CFG2, OWN4, CFG3,
GUI3, GUI5 and QA1 still totals 35–62 days before waiting. Keep the
seven drafts in Table 8 separate. When reconciling [#181](https://github.com/applicate2628/Orche/pull/181),
retain the inaccessible-file refusal at the shared journal reader.
Recheck [#175](https://github.com/applicate2628/Orche/pull/175) on the
review and journal paths and [#182](https://github.com/applicate2628/Orche/pull/182)
on the bridge fixture. No combined draft result is claimed.

### December 27 approved desktop and optional MCPHub

**Decision.** Deliver the [three-tab desktop](#approved-workbench) as a
separate Orche client. Keep MCPHub independently installable and useful.
The December 27 baseline was **139–254 person-days for Windows alone** or
**148–272 including the optional connector**. The [offline mockup](../assets/orche-desktop-workbench.html)
records the accepted interactions. Download it and open the file locally.
All machines, loads, prices, results and permissions in it are examples.
The mockup implements no native client and communicates with neither product.

[Cost and order](#desktop-delivery-order) · [Four workflows](#approved-workbench) ·
[Hub audit](#mcphub-source-audit) · [Compatibility and acceptance](#independent-products-and-compatible-behavior)

#### Desktop delivery order

Tables 16a–19 use the [December 30 task sheet](orche-2.0-work.csv).
It has 94 rows and 153 prerequisite links. The previous 92 rows kept
their requirement IDs. RUN3 and RUN5 grew and QA1 now requires ADM2. Eleven rows now have scope
`Windows accepted` and contribute zero remaining effort. Select exact scope
`Windows` and optionally `Hub`. Use eight hours per person-day. The estimates
include checks and review. They measure engineering effort, not elapsed time.

Reproduce the two totals from the repository root with the existing
[task command](../scripts/maintenance/task_checks.py). The estimate includes
each open prerequisite once. It rejects cycles, unknown tasks and unpriced
decisions or units. It never runs checks or changes a task's status.

```sh
python scripts/maintenance/task_checks.py --estimate QA1
python scripts/maintenance/task_checks.py --estimate QA1 HUB3
python scripts/maintenance/task_checks.py --breakdown QA1
python scripts/maintenance/task_checks.py --breakdown QA1 HUB3
```

The breakdown groups the same tasks by primary work type. It validates
both ends of each range against the sum of changes and checks. The last
line lists tasks with no open prerequisites in the sheet. Check ownership
and shared files before starting them in parallel. Review is included
in the checks column even for implementation tasks. See Table 19.

**Table 16a. Reconciliation of the standalone Windows estimate**

| Step | Change in tasks | Change in person-days | Remaining |
| --- | ---: | ---: | ---: |
| [Desktop baseline](https://github.com/applicate2628/Orche/pull/197) after [FIX1–5](https://github.com/applicate2628/Orche/pull/196) | — | — | 40 · 144–262 |
| [RUN1](https://github.com/applicate2628/Orche/pull/195) terminal identity and stop validation | −1 | −2 to −4 | 39 · 142–258 |
| [RUN4](https://github.com/applicate2628/Orche/pull/198) scoped read command | −1 | −3 to −5 | 38 · 139–253 |
| [CFG1 and EVA1](https://github.com/applicate2628/Orche/pull/200) settings comparison and offline controls | −2 | −9 to −16 | 36 · 130–237 |
| CLS1 classification, AST1 assistant use and HYG1 project hygiene | +3 | +10 to +20 | 39 · 140–257 |
| [RUN2](https://github.com/applicate2628/Orche/pull/199) shared request boundary | −1 | −1 to −3 | 38 · 139–254 |
| Expand RUN3 and RUN5 for Teams | 0 | +8 to +15 | 38 · 147–269 |
| ADM1 local fairness and adaptive control | +1 | +17 to +33 | 39 · 164–302 |
| ADM2 two-PC issue and recovery | +1 | +15 to +28 | 40 · 179–330 |
| ROU1 ordinary caller floors and write limits | −1 | −3 to −5 | **39 · 176–325** |

The 18–33 days removed are prior estimates of delivered scope. No saving in
human labor is inferred. EVA2 still requires isolated participant inputs,
actual attempts, matched quality, retries, cost and time through acceptance.
Historical evidence IDs retain their original assessment revision.

**Table 17. Added work by scope, person-days**

| Task | What the earlier estimate did not cover | Changes | Checks | Total |
| --- | --- | ---: | ---: | ---: |
| OBS1 | Read resource and execution samples across up to three prepared PCs using one existing authorized transport. Include unavailable counters and late replies. | 3–6 | 2–4 | 5–10 |
| GUI6 | Join attention, host load and aligned agent intervals. Retain one selection across views. | 2–4 | 1–2 | 3–6 |
| BIL3 | Reserve a limit for one metered probe, handle contention and reconcile an uncertain charge. | 2–4 | 1–2 | 3–6 |
| **Earlier standalone increment** | **Already in the 39-task baseline** | **7–14** | **4–8** | **11–22** |
| CLS1 | Four intent classes at one caller, with a profile-change control. | 2–4 | 1–2 | 3–6 |
| AST1 | One chat and one cited review, including missing access and a refused effect. | 1–2 | 2–4 | 3–6 |
| HYG1 | One lifecycle preview and a reversible cleanup check with interrupted and changed inputs. | 2–4 | 2–4 | 4–8 |
| **New standalone increment** | **Additional work beyond the 36 remaining tasks** | **5–10** | **5–10** | **10–20** |
| HUB1 | Opt-in status adapter, explicit diagnostic consent and safe handoff to an independent panel. | 2–4 | 1–2 | 3–6 |
| HUB2 | Bind one of two read operations to a single prepared client, server and attempt. Confirm inventory, return path and uncertain outcomes. | 2–4 | 2–4 | 4–8 |
| HUB3 | Verify both installation orders, version skew, detach, upgrade and removal on Windows. | 0 | 2–4 | 2–4 |
| **Optional connector** | **Orche integration work only** | **4–8** | **5–10** | **9–18** |

The estimates assume existing owners and prepared clients. The lower
end covers their ordinary paths and specified controls. The upper end
allows for integration and rework at those boundaries. Seven GUI tasks
account for 29–51 days. GUI5 plus distinct open predecessors spans 25
tasks and 105–188 days, already included. MCP1–3 are Orche tool controls
even when the optional Hub connector is absent.

**Table 18. Delivery milestones, cumulative open tasks and person-days**

| Milestone | Add these targets with all predecessors | Standalone | With connector |
| --- | --- | ---: | ---: |
| 1. Read projects and evidence | GUI0 | 2 · 9–15 | 2 · 9–15 |
| 2. Explain route, limits and host load | GUI2, OBS1, BIL3, optionally HUB1 | 12 · 41–73 | 13 · 44–79 |
| 3. Follow workers and team replies | INT1, INT2, INT4, GUI6 | 20 · 73–135 | 21 · 76–141 |
| 4. Migrate and restore settings | CFG3 | 26 · 101–183 | 27 · 104–189 |
| 5. Reopen, cancel and review under adaptive admission | GUI5, ADM1, optionally HUB2 | 30 · 131–240 | 32 · 138–254 |
| 6. Check Copilot, both submodel pilots and the two-PC grant | INT3, INT6, ADM2 | 34 · 156–287 | 36 · 163–301 |
| 7. Receive the build including assistants and cleanup | QA1, optionally HUB3 | **39 · 176–325** | **42 · 185–343** |

For each column take the union through that row, following `requires`
recursively and stopping at accepted rows. Sum low and high separately.
Never add cumulative rows. QA1 includes AST1, HYG1 and ADM2. HUB3
cannot hold up QA1. Start GUI1, RUN3, OBS1, OWN1, CLS1 and BIL1 in
parallel on disjoint surfaces. The longest dependency path through ROU2,
BIL2, BIL3, ADM1, ADM2 and QA1 totals 51–95 person-days including
CLS1 at both bounds. This excludes waits and resource
contention. Partial code receives no extra discount.

**Table 19. Current Windows composition in the task sheet**

| Primary type | Tasks | Changes | Checks and review | Total |
| --- | ---: | ---: | ---: | ---: |
| Behavior | 19 | 56–102 | 35–64 | 91–166 |
| Integration | 16 | 38.5–73 | 31.5–60 | 70–133 |
| Refactoring | 1 | 2–3 | 1–2 | 3–5 |
| Dedicated checks | 3 | 0 | 12–21 | 12–21 |
| **Windows alone** | **39** | **96.5–178** | **79.5–147** | **176–325** |
| Optional connector integration | 2 | 4–8 | 3–6 | 7–14 |
| Optional connector checks | 1 | 0 | 2–4 | 2–4 |
| **Windows + Hub** | **42** | **100.5–186** | **84.5–157** | **185–343** |

With the connector, Operations takes the total to 47 tasks and 211–395 days.
Adding Matrix reaches 54 and 272–519 before qualification units, or
**298–571** with 52 OSQA checks. SRV1 adds 1–2 days of contract work and
1–2 days of testing only in Advanced. All 78 open fixed estimates total
**441–852**, or **467–904** with the 52 checks. Subtract 9–18 for each
standalone scenario. The two unit prices and three unsized decisions remain
separate. Keep the [scope limits](#scope-beyond-the-windows-candidate)
for additional providers, codecs and platforms. No unrestricted tool access,
new server implementation or MCPHub-owned development is included.

Re-estimate after sampling one disconnected PC, testing an installed
client's exact tool visibility and exercising both upgrade orders. Record
active work separately from waiting and rework in EVA2. A missing supported
binding or an unenforceable price ceiling leaves that route unavailable.
Price additional platform or provider work before admitting it.

### December 27 route and configuration redesign

**Source update to the December 22 checkpoint.** At `83577796` both installer
diagnostic changes ([first](https://github.com/applicate2628/Orche/commit/6847bc88146243ecf90851ab9fc521a7058c0481),
[follow-up](https://github.com/applicate2628/Orche/commit/ae230dd1cab0509b5f6926993634aeefa45ed5d7))
are in main. [PR #146](https://github.com/applicate2628/Orche/pull/146) landed
the Copilot preview and staged asset checks. The desktop must distinguish
that preview from [actual installation and first use](sdk-execution.md).

This is a design proposal and work breakdown for the [active queue](#active-delivery-queue).
It supersedes a settings-only migration. Deprecate agents-mode for **new**
development. Existing installations continue to use the existing reader,
installer and dispatch entry points. No installed behavior, release scope,
model access, subscription use, spending or publication authority changes here.

#### Decisions and boundaries

Keep the [current outcome register](#outcome-register). Carry forward the
August design's one logical Lead per independent assignment, replaceable clients, sparse target intent,
scoped tool grants and migration parity. Reconcile those behaviors against
today's owners. Do not recreate a second package graph, scheduler, permission
matrix, method engine, journal, configuration cascade or mandatory proxy.
[Distribution](npm-distribution-project.md), [native operations](native-operations-rust-project.md)
and [SDK integration](sdk-integration-project.md) have their own release and
qualification paths. Optional bridges, new models and a GUI are independent of
the first offline slice.

| Decision | Proposed boundary | Rejected shortcut and observable consequence |
| --- | --- | --- |
| Task and coordination | Lead owns fit and scope. Select one host-led or SDK-led coordinator for the run. The accepted skill still owns its deliverable. | A second scheduler or two active Leads for the same run can repeat a write. |
| Client and model | Describe host, agent runtime and transport separately from the inference provider, endpoint, API dialect, wire model, effort, access method and billing source. | Inferring destination, pricing or trust from a client, key shape, model prefix or local proxy loses essential facts. |
| Execution and conversion | Reuse the existing dispatch, supervisor and receiving owners. Input and output codecs translate only at a proven mismatch. A direct API defines an operation. SDKs and CLIs expose it. ACP controls a particular agent. A2A delegates to an autonomous peer. MCP exposes tools. Standard I/O and HTTP carry messages. Embedding a client changes placement. | A gateway cannot add unsupported tools, spawn, observation, cancellation or session continuity. |
| Role and effort | Derive task requirements first. Compare admitted exact profiles. Keep model capability, native reasoning effort, runtime work and concurrency separate. | Do not relabel unavailable effort as high, flatten Max or equate unknown with a match. |
| Permissions | Keep [subscription eligibility](provider-access-policy.md) local to the actual subscription operation, including membership keys. A developer API or local route skips that filter. Check account, budget, trust, data and capabilities separately. | A permissive API route cannot grant use of subscription credit, access to project data or publication rights. |
| State and presentation | Keep [work state and ledger](work-item-execution-tracking.md) authoritative. CLI and desktop read the same effective values, causes, observation times and operation results. | Closing, refreshing or reconnecting the UI must not create a second attempt. |

**Invariant.** For the same requested operation, authorized scope and equivalent
capabilities, replacing the client or dialect preserves task semantics, required
model properties, tools, data policy, funding, verification and cancellation
obligations. An explicit change of model, endpoint, parent, scope or account
requires a fresh decision. Never infer identical generated text. A capability
that cannot be preserved yields a specific refusal before effects.

#### Resolution and execution

1. Describe role, task, quality floor, data classes, tool intent and permitted
   effects. Keep hierarchy (root or child), role (Lead, consultant, worker,
   reviewer), session operation (fresh, resume, fork, handoff) and lifetime
   independent. Preserve root and depth across a new SDK session.
2. Resolve the selected profile using the existing [Lead and resolver](superpowers/specs/2026-09-04-adaptive-lead-model-routing-v2-design.md#current-owning-seam).
   Reject disabled destinations before probes. Check authorization for each
   recipient and every hop, including coordinator, tools, telemetry, logs,
   backups and subprocesses. Local-only and Russia-only require positive
   containment evidence appropriate to their different scopes. Unknown
   downstream handling cannot satisfy a restricted route.
3. Bind non-secret operation, endpoint, funding, catalog revisions, requested
   model, wire ID, effort and tool scope to the existing selection and receipt.
   Preserve old receipt verification. A mismatch observed after sending blocks
   acceptance and further task effects. Retain incurred usage or uncertainty
   and reconcile without replay. A qualified alias needs trusted family
   binding before dispatch and observed readback after. Keep existing Max
   approval. Recheck current authority and input revisions before effects.
4. Resolve the minimum grant for each attempt from explicit built-in-only,
   capability resolution or explicit selection. Denial wins. Record exposed,
   callable and used tools separately. Start only granted MCP dependencies.
   Inherited or unknown enforcement cannot satisfy strict isolation. A broader
   grant needs a new admitted attempt. Missing required evidence blocks acceptance.
5. Check native support first. Compare Responses, Messages and Chat Completions
   on the common subset. Preserve content order, tool-call and result correlation,
   partial argument streams, structured output, terminal meaning and usage
   uncertainty. Reject lossy conversion. The bounded coordinator still permits
   only its admitted call. Multiple interleaved tools belong to worker fixtures.
6. Accept events only for the bound session. Record provider termination,
   cleanup, independent review and final acceptance separately. An unknown
   submission or interrupted write requires reconciliation before replay.
   An eligible reserve can replace an unavailable route *before* an effect
   only under a preauthorized selection policy. Never silently widen scope,
   cross a boundary or spend from a different account.

#### Retiring agents-mode

The [reference](agents-mode-reference.md#canonical-maintenance) remains the
compatibility contract. The user profile should retain only version, external
enablement, ordered target IDs and per-target auto, fallback or off. A target
is an admitted integration reference, not a hardcoded model. The project can
only narrow access. Local health, quota headroom, balance, cooldown and reset
observations are separate, timestamped and never credentials. Stale means
unknown. Keep exact execution choices in role policy and the admitted run.
Named convenience presets remain conditional under outcome 7.

| Existing input | Migration treatment |
| --- | --- |
| Consultant, delegation, parallelism, MCP and external worker/reviewer switches | Report workflow/tool intent and explicit prohibitions. Hold any mapping that could expand authority. No implicit persistent tool grant. |
| External provider, priority profile, lane order and opinion counts | Map a uniquely expressible target preference. Preserve off. Report custom order and review obligations separately. Never turn a review requirement into a preference. |
| Reserve resolver and per-client work directories | Preserve disabled reserve, working-root restrictions and trust origin. Never execute an imported command or promote project trust. |
| Model mode and Codex/Claude pins | Report pins for explicit equivalent policy or one-run selection. Hold unresolved mandatory pins. Never silently convert them to a quality label. |

Compare both packs against the existing resolver on all five historical layers
and the no-file case. Include quoted scalars, a shared extensionless file, an
empty canonical sibling, aliases, customized files, unknown keys and executable
provenance. Report source, effective value, disposition, proposed change and
reason per key. Preserve original bytes separately. Never persist the merged
snapshot. Preview performs no write. Recheck revisions, back up, commit through
one owner and read back. Reconcile interrupted apply and rollback without
overwriting concurrent edits. Verify repeat apply, update and uninstall with
historic receipts. Retire installer, initializer and normalizer writes together
with their writer inventory. Switch hooks and readers to one result.
Project one decision to both packs without manual synchronization. Keep
compatible dispatch for native roles and Kimi until migrated. Once a scope
switches, no normal read falls back to its retired files. Remove old entry
points only after the final caller and rollback obligation have migrated.

#### Delivery slices and evidence

These rows refine A–H. They are not a second tracker. Use the existing owners,
keep the first independent changes separate and consume evidence once per
revision and affected behavior.

| Slice and owner | Requires | Exit condition and failure check |
| --- | --- | --- |
| 1. Role ownership (A, C, H · Toolchain, Architect) | Current installer and observed registrations | Define adoption, update, removal and reclaim as one transaction for role, registration and receipt. Restart after interruption and preserve foreign edits. Resolve adoption before writes. |
| 2. Route contract (B, C, F · Lead, Architect) | One real resolver caller and controlled host observations | Trace describe, selection, fresh resolution, existing request binding and readback. Preflight drift, stale approval, a known wire mismatch or missing family binding must not launch. |
| 3. Independent oracles (C, D, G · QA and specialists) | Frozen tasks and input classes | Freeze the [matched CAD and review cases](#4-empirical-evaluation-and-curated-outcome-feedback) separately from protocol fixtures. Include failures, correction and review cost. No ranking from mock data. |
| 4. Read compatibility and migration (A, C, H · installer and resolver) | 1 and 2 for apply, read comparison can start immediately | Both active packs agree on semantic values and provenance. Preview is inert. Source drift, missing evidence and ambiguous import preserve the old owner. |
| 5. Access and tools (B, F, G · permission and integration owners) | 2 | Check per-recipient billing, region, data and least tool grants. Revocation, conflicting credentials or denied tools block all new task effects. Preserve cancellation, cleanup and evidence. |
| 6. Process and receipt corrections (D, E, F · adapter and receiving owners) | Existing offline fixtures | A foreign Claude terminal cannot finish the current session or suppress its cancellation. Invalid MiMo/MiniMax stop reasons return typed failures with retained text and cleanup evidence. Do not enable live routes. |
| 7. Protocol compatibility (F · adapter authors and QA) | 2 for fixtures. Require 5 and applicable fixes from 6 only for affected client trials | Compare native controls and directed conversions across three formats. Assert exact failure phase, no hidden retry, account change or duplicate tool result. |
| 8. User workflows (B, E, F · product and UI owners) | Event counts can start now, 2 for preview, 4–7 as relevant for effects | Show selected task, host, root, revision, decision and reasons. Preserve focus, edits and last observation across refresh. A successful conversion can coexist with a denied route. Reconnect without replay. |
| 9. Client qualification (C, D, F, H · execution and QA owners) | 2, 5, relevant 6–7 and separate permission for live work. Add 3 only for quality comparisons | Qualify each client, operation and endpoint separately, then validate the independent task result. A package, endpoint or connection alone proves none of these. |
| 10. Recovery and release (A, D, E, F, H · lifecycle and release owners) | Only selected delivered slices | Verify Teams, adaptive admission on one and two PCs, cancellation, child settlement, restart, independent acceptance and receiving. Distinguish scan, execution admission, publication, install and observed use. Outcome 6 first requires a stopped writer and verified exclusion. |

#### Desktop client and acceptance

**December 27 design baseline for slice 8.** Use one compact native window
for several projects and concurrent tasks. The first delivery is a read-only
overview. Figure 8.1 illustrates one route in the [approved workbench](#approved-workbench). The
layout and interactions guide implementation. Platform support, live model
access and installed behavior still require separate evidence.

##### Desktop window and controls

![Orche Desktop. Tasks on the left, a blocked Claude Code to Qwen test and a local alternative on the right, and a journal status bar below.](../assets/orche-desktop-tasks.svg)

*Figure 8.1. Tasks, with synthetic data and Russian labels. The selected test
would send a local response to an external host. No request has been sent.*

Keep the computer, project and revision visible when switching views. Show
the working root, source, last error and observation time for that scope.
Use three tabs. Keep related controls beside the affected task or connection.
Expand technical detail on demand. Keep the decision and its consequences
visible before confirmation. Table 8.1 maps each area to the behavior it needs.

**Table 8.1. Desktop interactions and their effects**

| Where | What the user can inspect or change | What the operation must preserve |
| --- | --- | --- |
| Overview · Обзор | Select a project. Compare tasks, event counts and available evidence. Open a row or refresh from the status bar. | Read only. Distinguish missing, incomplete, stale and empty sources. Show an artifact link only when the evidence owner supplies one. |
| Tasks · Задачи | Select a task on the left. Inspect the Lead, workers, reviewers, attempts, dependencies and results on the right. | Draw parent and child relationships only from confirmed identities. Keep role, parent, session action and lifetime separate. Show unknown children and ongoing parallel work explicitly. |
| Connections · Подключения | Inspect the personal external access switch, priority and mode per target (Auto, Reserve, Off). Distinguish Codex, Claude Code and Copilot from local inference and external API targets. | Show configured, available and verified states separately. A project may narrow access. Reserve follows the [pre-authorized selection rule](#resolution-and-execution). No implicit change of account or funding. |
| Model choice | Compare automatic selection, a current alias such as `latest` and a pinned version. Show requested, resolved and observed model and reasoning effort, availability and dated quota information. | Keep per-run choices separate from saved preferences. Recheck before dispatch. Keep explicit pins, Max approval and unknown or stale limits visible. |
| Route comparison | Show the host, executor, model, reason for selection and rejected alternatives for the selected task. | Show the cost or uncertainty and the source of payment for each leg. A successful protocol test alone cannot authorize work. |
| Data and tools | Show recipients, data leaving the project, processing boundary and available tools. | Distinguish local-only and Russia-only. Include the parent receiving the reply. Require evidence for restricted routes and enforce per-attempt tool grants. Separate subscription automation, API billing and local execution. |
| Testing and work | Compare a local test with a host-assisted test. Keep test, install and production launch as separate actions. | Use synthetic input first. Keep the [Qwen and Luna pilots](#sdk-submodel-pilot) separate from authorized Astra work. A prior test cannot promote a changed route. |
| Diagnostics · Диагностика | Expand protocol, actual model identifier, settings sources, journal, errors, usage and refusal reasons for the selected attempt. | Keep host and child usage separate. Show unknown costs as unknown. Exclude secrets. Preserve selection and log position on updates. |
| Settings in context | Inspect scope, current value and inheritance. Edit a draft, preview the difference, apply, read back or roll back. | Distinguish leave unchanged, inherit and disable. Use [the migration owner](#retiring-agents-mode). Retain the draft with its original project on conflict. Saving starts no test, installation or task. |

##### Approved workbench

[Interactive reference](../assets/orche-desktop-workbench.html) ·
[Original task card](../assets/orche-desktop-tasks.svg) ·
[Delivery and effort](#desktop-delivery-order)

The workbench adds the following interactions to Table 8.1. The earlier
picture remains the blocked-return example. Keep the three tabs, persistent
host, project, revision and root, task list on the left, detail on the right,
and journal and refresh in the status bar. The HTML is a review fixture.
Production decisions remain in the command and execution owners. Opening
a view, changing a selection or reading a journal never executes a task.

**Table 8.2. Four user journeys and their acceptance criteria**

| Entry | Interaction in the approved design | What must survive a change of view or implementation |
| --- | --- | --- |
| Обзор · Overview | Start with work requiring a decision, then running tasks and received results across projects. Select one project or all. Switch between tasks and per-PC processor load, memory and video memory. Open a row, reconnect a host or inspect its journal. | RUN4, OBS1, GUI1 and GUI6 label each sample with host, source, time, units and completeness. Show capacity beside use. A missing GPU counter is unknown. Retain an aged same-host observation after disconnect. One failed host cannot suppress other projects. Reconnect reads, never migrates a writer. |
| Задачи · Review changes | Select a Lead and one of six example workers. Switch between the parent tree and a common time axis. Inspect role, assigned and observed model, session, output and review. Request a stop, confirm the request, then check its outcome. | RUN3, RUN5, GUI2, GUI4 and GUI6 preserve the selected operation, attempt, worker, focus and journal position. Only the selected live owner may confirm termination. Keep siblings active. Show running, waiting, stopped, returned, reviewed and accepted independently. |
| Задачи · Model trial | Compare automatic choice, a local Qwen stand-in, Claude returning from Qwen, Astra Max and a metered Luna call. Preview the recipient chain, data, quota, billing origin and maximum charge. Confirm a single synthetic trial, inspect the actual result and start a fresh attempt if desired. | ROU1–3 and BIL1–3 enforce the current constraint again before sending. Local-only blocks the external return. Max needs its own permission. Never convert quota loss into an API charge. A standalone local check cannot qualify a host-assisted exchange. |
| Подключения · Models and tools | Inspect effective priority, Auto, Reserve and Off. Compare a draft, apply, reread, discard or undo it. Open MCPHub separately. From the documentation task choose one read, grant or withdraw access, send, receive or reconcile, then hand the result to review. | CFG1–3 and GUI3 keep the personal profile separate from the attempt. A stricter project restriction wins. MCP1–3 and HUB1–3 keep status, visibility, grant, use and return distinct. The second product can be absent. |

For **OBS1 and GUI6**, use separate authoritative inputs for host counters,
execution identities and events. The [existing rollup](../scripts/agent-run-ledger.py#L2597-L2608)
provides counts. Derive intervals only from correlated observations.
Normalize timestamps to one displayed zone, preserve original times, mark
clock uncertainty and leave gaps open. Choose agent 03, switch views during
a wait, and restore the same attempt after reopening. A six-worker example
sets no fixed limit and grants no entitlement to run six paid sessions.

For **BIL3**, store the effective account, operation, units, quote age and
maximum cost against the attempt. Reserve once before dispatch. Two simultaneous
probes that fit separately but exceed the available cap together cannot both
start. Release an unused allowance on proven non-delivery, settle actual usage
once and hold an unresolved amount across interruption. Unknown price is
never zero. For capped work require a defensible upper bound. Test quota
exhaustion, stale quotes and a changed destination. The fixture's external
scenario, prices and percentage changes are synthetic. They change no
project permission, provider policy or price. Keep the existing
[reserve rule](#resolution-and-execution) and [bounded pilot](#sdk-submodel-pilot).

##### MCPHub source audit

**Scope.** Reviewed the [Hub master snapshot](https://github.com/applicate2628/mcp-local-hub/tree/112acb7f6f856fef4cdeda43a57e8501ff92b249)
against Orche `33e5af28`. This covers desktop, tray, status, routing,
lifecycle and their relevant test sources. The evidence below separates
code inspection from the isolated presentation check. It supplies no
installed Windows, provider, complete Hub suite or cross-product pass.

**Table 8.3. Evidence and integration decisions**

| Observed source | Consequence for delivery |
| --- | --- |
| [Explicit status](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/cli/status.go#L102-L127) avoids the [bare-command GUI behavior](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/cmd/mcphub/main_test.go#L165-L179). Despite [older help](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/cli/status.go#L23-L28), the [current path](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/install.go#L1120-L1159) can return `ErrSupervisorDown` or fail on registry or projection. | Distinguish missing executable, disabled, down, invalid, timed out, partial and a valid empty array. Never infer healthy from zero rows or fall back to launching the program. |
| A [Serena workspace](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/serena_workspace_projection_adapter.go#L28-L51) can trigger [endpoint resolution](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/serena_client_reconcile.go#L127-L153), [route checks](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/serena_client_reconcile.go#L1546-L1595) and a [temporary initialize session with cleanup](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/lsp_router_readiness.go#L209-L255), even on the ordinary status path. | Keep refresh passive. Read only an existing observation unless a supported passive contract is verified. Offer `mcphub status --json` as a separate, explicit bounded diagnostic on the selected host. Explain possible local probing. Never append `--health` or `--force-materialize`. |
| [Public fields](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/types.go#L18-L47) keep process and service distinct. [The supervisor test](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/cli/supervisor_readiness_retry_test.go#L211-L277) allows a running process and degraded service. [The workspace test](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/serena_workspace_projection_adapter_test.go#L39-L64) allows degraded even with complete and settled. [Process-only policy](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/readiness_v1.go#L338-L347) can omit protocol checks. | Key status by computer and `task_name`. Use `display_name` for display only. Missing readiness is unknown. Retain service, stage, settlement and redacted error separately. Even a healthy service does not confirm a tool in the selected client. |
| The [GUI cache](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/health.go#L425-L457) uses [supervisor rows](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/cli/gui.go#L1161). The [dashboard](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/gui/frontend/src/screens/Dashboard.tsx#L1641-L1655) and [tray](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/tray/state.go#L150-L175) classify process state. [Event comparison and payload](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/gui/poller.go#L198-L278) omit service-only changes. The [browser merges deltas](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/gui/frontend/src/screens/Dashboard.tsx#L831-L838). | A green process indicator is insufficient. Test the same process ID through degraded, ready, then unknown. Send explicit clears for old errors and removed readiness values. A refreshed snapshot and replay of its deltas must agree. Preserve operator stop intent and maintenance exclusions. |
| [Hub GUI startup and shutdown](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/cli/gui.go#L1213-L1240) can [start or adopt the supervisor](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/cli/gui.go#L1432-L1477). [Incumbent activation](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/gui/handshake.go#L118-L159) can have no window target. | The mockup represents an already open panel. Use only a supported focus action. Otherwise offer manual opening with the server label and explain possible startup. Do not assume a server deep link. Never replay a quit, change autostart, use private activation routes or inherit supervisor ownership. |
| [Aggregate admission](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/hub_mcp_handler.go#L776-L814) uses [registered clients](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/clients/clients.go#L888-L967) or known groups. The [specific attach path](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/attach_client_plan.go#L91-L102) accepts only its named client. [Orche dispatch](../tests/test_sdk_dispatch.py#L59-L81) starts with an empty scope. [Codex inventory checks](../scripts/sdk_execution/codex.py#L385-L424) exist, with a [separate worker restriction](../scripts/sdk_execution/codex.py#L753-L754). | Prove one expressly configured supported client and read-only profile. Preserve other profiles, worker restrictions and existing denials. No new client registration or attachment by Orche. If the selected path cannot enforce tool isolation, leave execution disabled. |
| The aggregator has [partial and total failures](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/hub_mcp_aggregator.go#L2138-L2175), [scoped names](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/hub_mcp_aggregator.go#L2279-L2308), a [route recheck](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/hub_mcp_aggregator.go#L896-L938) and [one classified transport retry](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/hub_mcp_aggregator.go#L1024-L1080). [Retry tests](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/api/hub_mcp_retry_test.go#L26-L47) exclude ambiguous failures. | Record one Orche dispatch separately from downstream attempts. No general durable lookup of a tool result was established. Neither a log entry, a recovered service nor an old tool list proves completion. |

**Isolated check.** On Linux with Node 24.24.0, imported the unchanged
[status helper](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/gui/frontend/src/lib/status.ts#L36-L67)
and exercised `daemonStateVisual(row.state)`. With `Running`, service
`Running`, `Degraded` and an absent field all produced `card ok`.
Controls `Failed`, `Starting` and unknown produced `card down`,
`card warning` and `card idle`. [Aggregation](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/gui/frontend/src/lib/status.ts#L134-L158)
of two running processes, one degraded, also returned `Running`.
This tests the meaning of the process indicator. It does not measure
the availability of a live service.

##### Independent products and compatible behavior

**Invariant.** For the same supported version, target, identity, policy,
observation and requested effect, changing the view or implementation must
preserve the decision, recipients, charge boundary, permitted effects,
evidence and recovery outcome. Different capabilities produce an explicit
unavailable state. Compare the same observation, including missing fields
and freshness, across command line, window and tray. Compare meaning and
effects rather than colors, widget positions or polling times.

Keep Orche on the [native prototype path](#desktop-implementation-and-verification)
and Hub on its [Go core](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/go.mod#L1-L18) and
[Preact and TypeScript frontend](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/gui/frontend/package.json#L6-L26).
Reuse product-local decision owners. Keep clients thin. Exchange public
versioned observations and protocol results only. Share synthetic input
cases and independently specified expectations through each product's
own tests. Neither build downloads or links the other. No common runtime,
installer, account store, database, service manager, browser embedding,
direct private inter-process calls or mandatory tray. Verify each platform's
actual capabilities, including [missing Hub tray support](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/internal/tray/tray_other.go#L7-L15).
Reconsider a renderer or move a bounded operation to Rust only after a
reproducible failure or measured bottleneck, with equivalent outcomes and
rollback on the same workload. The [Hub modernization proposal](https://github.com/applicate2628/mcp-local-hub/pull/623)
and experiments [625](https://github.com/applicate2628/mcp-local-hub/pull/625),
[627](https://github.com/applicate2628/mcp-local-hub/pull/627) and
[631](https://github.com/applicate2628/mcp-local-hub/pull/631) are separate
work. Do not credit draft [GUI qualification](https://github.com/applicate2628/mcp-local-hub/pull/664),
[installation](https://github.com/applicate2628/mcp-local-hub/pull/671) or
[Codex attachment](https://github.com/applicate2628/mcp-local-hub/pull/713)
to the audited branch.

**HUB1 · Observe.** Default to disconnected. Enable on a named target.
Pin a supported executable and tested response shape because the
[Hub interface is still in preview](https://github.com/applicate2628/mcp-local-hub/blob/112acb7f6f856fef4cdeda43a57e8501ff92b249/CONTRIBUTING.md#L3).
Where no schema version is published, track compatibility by tested
build and shape in the adapter. Keep a bounded read, cancel superseded
observations and reject late or wrong-target responses. Accept documented
additive fields. Treat duplicate identities, malformed or null payload,
unknown versions and incompatible required fields as unavailable. Show
last good data only for that same scope, with age and failure. Keep raw
arguments, credentials and unfiltered logs out of the view. Disabling the
connector invalidates outstanding reads and unspent permissions. It leaves
both programs and other clients running.

**HUB2 · Use one capability.** In the fixture select worker 03 in the tree,
open its documentation task, choose search or page read and grant just
that operation. `Docs`, `find_page`, `read_page` and `DOC-01` are synthetic.
Qualify both alternatives separately on one provisioned Windows client
and server. Use the actual listed operation and argument schema. Bind the
client, server, instance where supported, session, worker, attempt, input,
destination, return recipients, expiry and cancellation owner. Deny an
incomplete required inventory, a stale route or a changed binding. A
local read sent back to an external parent still needs permission for
that return. Tool text cannot authorize another call.

1. Grant and revoke before send. Require zero calls. A sibling has no
   access and a changed selection needs a fresh decision.
2. Persist the attempt and consume its single-use grant at dispatch.
   Cut communication after sending. Refresh, reopen and restore. Keep
   one Orche send and block replay. Let independent work continue.
3. Recover only a matching result from the executor. With no receipt,
   keep the outcome unknown. With a late, verified result, settle once,
   offer review and keep acceptance separate. Reject duplicates and
   foreign responses. A new attempt gets a new identity without rights.
4. Stop Docs in Hub. Start just its process, leave service limited, then
   settle it. Check actual visibility independently before a fresh grant.
   Closing Orche never stops Hub or an agent. Hub retains its own shutdown
   semantics. Detach never changes its settings.

**HUB3 · Receive independently.** Test Orche alone and Hub alone, then both
installation orders, either product upgraded first, incompatible peer,
disabled autostart, explicit quit, no tray or focus target, uninstall of
either and reconnection. Verify the peer's settings, data, running jobs,
ordinary client and uninstall path before and after. Include one supported
pair and each adjacent update in isolation. Record exact revisions,
installed identities and observed effects. A failed optional pairing
blocks its own support claim only.

**Table 8.4. Separate Hub opportunities, subject to its own maintainers**

| Candidate in MCPHub | Acceptance in its existing owners | Additional person-days |
| --- | --- | ---: |
| Passive public snapshot and common Go readiness calculation | Same process and service facts as the matching source observation, zero new probes on the passive route. Preserve unknown and correct the no-supervisor help. | 3–6 |
| Browser events and tray | Match typed initial data to deltas, clear old failures, label process and service separately and exercise blank, stopped and degraded inputs. | 3–6 |
| Focus-only handoff | Activate an existing panel for the selected server when supported. No incumbent or unsupported version returns a reason without spawning or changing intent. | 2–4 |

These 8–16 days assume existing Go and web owners, one supported Windows
target and focused Hub tests. They are an independent planning allowance,
outside the Orche task sheet. Until the Hub work is commissioned support
explicit diagnostics and manual panel selection where necessary. Qualify
an automatic passive read or precise navigation only after its contract
exists. This plan commissions no Hub changes.

##### Desktop acceptance scenarios

Use these checks in delivery order. Each new control depends on its own
headless operation. Keep unsupported actions unavailable with a reason.

1. **8a · Observe.** Refresh a long list, switch projects A → B → A and
   disconnect. Reject late reads. Keep the last complete observation only
   for the matching scope with its age and error. Check keyboard focus and
   selection. Never turn event counts into progress or live worker counts.
2. **8b · Explain.** In Figure 8.1 the external Claude host would see the
   answer from local Qwen. Block that path before sending. Selecting the
   local stand-in changes the preview only. Check every recipient again.
   A local simulation cannot qualify the separate Claude SDK exchange.
3. **8c · Configure.** Change one connection. Show the unsaved draft in the
   status bar. Discard it and verify the saved value is unchanged. Edit
   again, preview, apply and verify the saved value. Test rollback of that
   applied change. Change a source during preview and confirm
   that the stale write is refused with the draft intact. Re-evaluate the
   next attempt without rewriting an active run or its recorded result.
4. **8d · Follow and cancel.** Close and reopen during review. Recover the
   same operation by identifier. Refresh only reads status. In particular,
   [dispatch can start work when a receipt is missing](../scripts/sdk_execution/runtime.py).
   Address cancellation to the live owner and distinguish a request from
   confirmed termination of each child. A lost owner leaves an unresolved
   outcome. Reconcile before any retry. Distinguish [status from a readable
   result](sdk-execution.md), automatic checks, independent review, acceptance,
   publication, installation and observed use. A green check alone cannot
   close the task.
5. **8e · Reopen.** From the tray return to the selected task, refresh the
   summary or exit the viewer. Closing it neither stops nor repeats work.
   Keep the ordinary window accessible if the tray fails. Check the same
   operation from the command line with the window closed.

##### Desktop implementation and verification

Select Rust 2024, [GPUI Kit](https://docs.rs/crate/gpui-kit/latest) 1.1.0
with standard [GPUI](https://github.com/zed-industries/gpui) 0.3.0 and the
Kit component layer for the first prototype. Add [tray-icon](https://docs.rs/tray-icon/latest/tray_icon/)
as a platform integration after the window works. This is a selection for
qualification, not an installed or tested desktop stack.

- Put the optional application in `native/desktop/` alongside the existing
  packages. Pin the tested toolchain and lockfile locally. Use one GPUI family
  through Kit. Avoid a second renderer, WebView or mandatory desktop dependency
  for CLI and SDK users. Do not reorganize the other Rust packages for this.
- Keep one UI loop. Start a bounded read off that loop via the existing
  trusted launcher with explicit arguments and root. Decode the result with
  Serde. UI state owns selection, scroll, unsaved edits and observation age.
  The [headless owners](native-operations-rust-project.md#gui-independent-functional-boundary)
  keep settings, authorization, execution, cancellation and recovery. No new
  daemon or database. Keep the existing Python SDK boundary during Rust migration.
- Start slice 8 with a read-only window independent of route changes.
  Use the [version 1 overview](work-item-execution-tracking.md#scoped-read-overview-version-1)
  for per-item event counts and evidence links. `totalRuns` counts included
  events. It cannot establish active agents, progress, spend or parentage.
  Use explicit Goal observation for enrolled goals only. Require an
  authoritative read for any other live fields before showing them.
- Begin with explicit refresh, one outstanding read and coalesced requests.
  Bind each response to the selected host, root, source and request generation.
  Discard late results. Preserve the last complete same-scope observation
  separately with its time and the new failure. Distinguish complete, empty,
  missing, incomplete and stale. An unknown count stays unknown. A partial
  collection may still have useful individual rows. The read command shipped
  in #198. The [desktop preview](../native/desktop/README.md) accepts a
  single snapshot or uses an explicitly selected local interpreter and
  Orche checkout to read projects on demand. Repeated requests coalesce.
  Arrow keys, Home and End navigate tasks locally. Live mode adds F5
  for refresh and Ctrl+PageUp or Ctrl+PageDown for project switching.
  Keep GUI1 and GUI0 open until an isolated window confirms keyboard
  focus, scrolling, refresh after row removal and visual continuity.

- Preview the effective change using the resolver. Keep recipients, funding,
  data scope and material changes visible without expanding diagnostics.
  Save through the existing owner after checking source revisions, then
  re-read. Apply [UI continuity](../shared/references/ui-transition-continuity.md)
  to selection, focus, draft edits and the visible log position. Extend the
  existing test matrix to GPUI before claiming visual acceptance.
- Route tray actions to the UI loop. Create the icon only on the supported
  thread after the platform loop starts. Evaluate KSNI on Linux separately
  from window support. Without a usable tray, keep ordinary window access.
  Closing the panel or exiting the viewer never cancels an admitted job.

**Acceptance.** Compare the same fixture in CLI and panel, including incomplete
data, a missing source and late replies across a project change. Repeat after
disconnect without replaying a command. Exercise keyboard-only navigation,
Cyrillic input, text selection, screen reader output, monitor scaling, sustained
log updates and Windows remote rendering in an isolated session. Check macOS
and Linux with and without a tray before claiming support. Record idle CPU,
memory and input delay on the same workload. If rendering or input requires a
private fork or fails these checks, qualify [Iced with tiny-skia](https://docs.rs/crate/iced/latest/features)
against the same cases. Do not build a second frontend in parallel.

#### SDK submodel pilot

Use synthetic fixtures first, without inference or network. Keep direct
Codex, Claude Code and Copilot client qualification distinct from the SDK
experiment. Separate CLI from SDK BYOK, fresh from continuation and protocol
conformance from inference quality. OpenCode can follow. Qualify regional
deployments per endpoint. No Qwen-specific provider enum.

**One tool, two test profiles.** Keep Claude as the host. The current
[Claude adapter](../scripts/sdk_execution/claude.py) disables MCP servers
and native delegation for its restricted profile. Preserve that default.
Propose an opt-in Claude Agent SDK profile with one [in-process MCP tool](https://code.claude.com/docs/en/agent-sdk/custom-tools)
bound to a single admitted request ID. Reuse the existing admission and
execution owners. The tool may neither choose a destination nor accept free
text, credentials, endpoints or arbitrary arguments. Bind the synthetic input,
parent session, scope, deadline and usage limits before dispatch. Check the
tool allowlist, permission callback, hooks, output validation and cancellation
together. Do not start another coordinator or change the primary Claude model.

1. Local Qwen is a stand-in for API shapes. Identify the actual server dialect
   and prove conversions independently. It cannot establish provider parity,
   residency or model quality.
2. [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna)
   via the OpenAI Python SDK and Responses API is the external control.
   Set [max_retries=0](https://github.com/openai/openai-python#retries) on
   this test client. Count actual outbound attempts with a fake transport
   after timeout and rate limiting. At most one model request may leave
   per admission. Unknown completion after send requires reconciliation.
   Require account availability, live admission and synthetic data only.
   Reserve Astra for authorized work. No automatic substitution, subscription
   fallback or changes to [existing coordination](codex-coordination-model.md).

Check each recipient, including the host receiving the result. A local child
does not make an external host local. Reject an outside recipient before any
restricted input is sent. On cancellation or duplicate call, preserve the
original operation identity and do not replay. Record observed model,
completion, bounded result and usage separately for host and child. Require
one admitted child and a correctly correlated return, or a typed failure.
Treat returned content as data. A successful tool call proves neither native
Claude subagent support nor a gateway capable of replacing Claude.

#### Integration with other work

**Skills and extensions.** Discover capabilities before loading bodies. Keep one
editable skill source and verify each host's projection after install and
rollback. An optional method may add evidence or expertise without taking
dispatch, artifact ownership, review, acceptance or publication. Prove the
same core task with that method absent. Track full accepted-workflow context,
handoffs and rework before claiming simplification.

**Integration order.** Keep [journal append cost](https://github.com/applicate2628/Orche/issues/116)
distinct from recovery writes. Keep [publication admission](https://github.com/applicate2628/Orche/issues/121)
distinct from content findings. Coordinate overlapping installer, Windows
process, hook and journal changes through their existing owners. Resolve
selected scopes against current main before editing. No historical draft,
estimated run count or earlier live receipt is a new delivery obligation.

## Cross-stage invariants

The same work keeps the same obligations across clients and across stages.
Adapters may change the protocol, native events, file layout, and tool encoding.
They must not change the meaning of a role, the authority required for an
effect, the obligation to verify it, or the definition of a delivered result.

For the same task, role, authorization type, scope and available capabilities,
the permit or refuse decision must be the same on each supported route. A
recommendation, installed registration, model identity, or previous approval is
not new authority. Evaluate the applicable authority at the effect boundary.
Keep unsupported capabilities and missing evidence explicit; parity does not
mean every client has every capability.

| Existing owner | Change to make | Evidence required before acceptance |
| --- | --- | --- |
| Shared workflow and client bindings (B, G) | Remove client-specific selection from common instructions. Keep native bindings in the owning client adapter. | Two distinct client configurations use the correct settings and keep the same roles, obligations, and permission checks. |
| Assignment and discovery (C) | Separate task and skill selection, route eligibility, and authorization to execute. Keep catalog-only discovery independent of the client that invokes it. | The same catalog and task yield the same recommendation. Missing capability or authority does not become a launch. |
| Execution admission and adapters (F) | Apply one authorization decision to the requested effect before selecting a supported transport; preserve explicit consent, scope, and revocation. | Equivalent requests have the same decision on supported routes. Refusal has no execution side effect, and narrower capability does not broaden access. |
| Installation and lifecycle (A, H) | Use the same receipt writer and ownership guarantees across install, update, removal, and interruption. Distinguish installed files, registered integration, and observed use. | A held writer prevents conflicting changes; an opted-out integration is not reported as active; preview is read-only; unrelated state is preserved. |
| Review, closure, and publication (D, E, H) | Check the same accepted outcome, selected changes, and independent evidence at ordinary closure and final handoff. Keep publication and observed receipt separate. | An omitted obligation or a stale result refuses closure on each route. Preserve the existing publication gates and reuse evidence only for unchanged inputs. |
| Public documentation (G, H) | Present the product's outcome and neutral setup links. Keep implementation facts with their documentation owners rather than forcing them into the overview. | The overview does not rank clients, publish a permission matrix, or promise capabilities the selected integration does not provide. Technical checks still prove the actual contracts. |

These are open corrections identified by the cross-stage review, not six new
release gates. Assign each change to its existing owner; group it with the
same root cause. For each changed invariant, record a normal case and the
relevant refusal, failure, interruption, or migration case. Keep source
acceptance, publication, installation, and observed execution separate.

## Current delivery order and completed work

Use three delivery steps. Keep the detailed evidence with each existing owner;
this register does not create a second implementation tracker.

1. **Reconcile and correct the source at its existing owners.** Preserve the
   [historical tagged standalone pre-SDK baseline](https://github.com/applicate2628/Orchestrarium/tree/baseline-pre-sdk-2026-11-23)
   after [PR53](https://github.com/applicate2628/Orchestrarium/pull/53) and the
   merged receiver-history correction [PR55](https://github.com/applicate2628/Orchestrarium/pull/55).
   Keep the small [PR54](https://github.com/applicate2628/Orchestrarium/pull/54),
   [PR56](https://github.com/applicate2628/Orchestrarium/pull/56),
   [PR57](https://github.com/applicate2628/Orchestrarium/pull/57),
   [PR58](https://github.com/applicate2628/Orchestrarium/pull/58),
   [PR59](https://github.com/applicate2628/Orchestrarium/pull/59),
   [PR60](https://github.com/applicate2628/Orchestrarium/pull/60) and
   [PR62](https://github.com/applicate2628/Orchestrarium/pull/62) follow-ups at their
   existing owners. Reconcile the dated release entries and verify the combined
   governance, source projections and selected audit modes. Retain the cancellation
   corrections at the scanner and SDK worker owners, and the uninstall control-state
   drift correction
   ([PR61](https://github.com/applicate2628/Orchestrarium/pull/61) for the current
   installer, with the SDK receipt path retained in PR19);
   regression tests must distinguish the old failure from completed cleanup or
   preserved state. Keep the same-owner installer update/retirement correction
   ([PR63](https://github.com/applicate2628/Orchestrarium/pull/63)) and the initially
   absent ledger read correction ([PR64](https://github.com/applicate2628/Orchestrarium/pull/64))
   with their existing owners. Carry only applicable deltas into SDK and retain
   each correction's own receiving evidence.
   Keep inherited lifecycle corrections as separate commits in the focused
   [PR65](https://github.com/applicate2628/Orchestrarium/pull/65) follow-up from main:
   staged-successor budgets, multi-bug rollback ownership,
   restricted topology observation, selected close subjects, legacy-parent
   compensation, pending-receipt settlement, historical PASS custody and empty
   scratch namespace currentness.
   Keep bounded Git status ordering in the separate repository-transfer
   [PR66](https://github.com/applicate2628/Orchestrarium/pull/66). Carry applicable corrections into SDK;
   they do not expand PR64's initially absent ledger scope.
   Keep shared test-only capability and target-order corrections in
   [PR67](https://github.com/applicate2628/Orchestrarium/pull/67), separate from
   installer behavior changes; SDK's receipt finalizer assertions remain local
   to its own integration.
   Reconcile SDK with current main using one integrated candidate,
   retaining current receiver/progress checks, exact ownership and rollback, and
   the selected-client installation contract. A conflict-free Git tree alone is
   not integration evidence.

2. **Qualify the selected releases in dependency order.**
   [PR21](https://github.com/applicate2628/Orchestrarium/pull/21) owns the independent
   Rust scanner slice, which releases before SDK. Verify full findings and receipt
   parity, both Git object formats, a small delta over large receiver history and
   large new disclosure, progress, interruption/resume, resource settlement and
   actual receiving on supported installation targets. Existing primitive probes
   do not qualify the complete scanner or permit lower protections. In parallel,
   [PR19](https://github.com/applicate2628/Orchestrarium/pull/19) and its
   `docs/sdk-execution.md` own SDK offline, package, platform and failure-path
   qualification; its release follows the selected Rust slice. Historical native
   runs apply only to their recorded source and route. Any further provider calls
   or installed receiving retain their own authorization. [PR18](https://github.com/applicate2628/Orchestrarium/pull/18)
   remains the historical design/evidence reference. [PR17](https://github.com/applicate2628/Orchestrarium/pull/17)
   independently qualifies PowerShell, POSIX and optional npm delivery of the same
   accepted platform payload through the existing installer. Do not bundle provider
   SDKs, create another installer or turn unrelated platform/migration work into a
   prerequisite without a demonstrated dependency.

3. **Close verified outcomes and continue the remaining product work.** Verify
   installed receiving wherever an open ticket requires it, then archive only the
   ticket whose actual closure conditions are met. Preserve unknown historical
   run outcomes. Native-role lifecycle, task-specific selection, empirical
   quality/cost feedback, conditional stopped cross-host continuation and optional
   preferences remain independently scoped outcomes 2, 3, 4, 6 and 7 below. Move
   optional instructions to on-demand guides only after checking installed entry
   points. Keep the Orche rebrand and English README/instruction cleanup separate
   from scanner/SDK qualification, preserving historical names and compatibility.

The SDK integration keeps one authored skill catalog and independent ordinary
copies for selected clients, as already specified by PR19 and PR17. Existing
shared installations are migration inputs: preserve their referents and foreign
state, use explicit selected-client migration, and refuse a transition that
would silently change an unselected client. Main's newer hook, transaction,
Windows access-rule and publication protections must survive that reconciliation.
This is a source integration contract, not evidence that a working installation
has been migrated or that a live provider route has been qualified.

Task-first ranking and scoped Astra authorization (PR43), latest confirmed model
families only (PR44), and exclusion of Low for every active choice (PR45) are
merged source changes, not remaining 2.0 implementation. The [role routing policy](../shared/role-routing-policy.v1.json)
owns the current model families, admitted successors and effort profiles.
The [model upgrade invariant](agents-mode-reference.md#model-upgrade-invariant)
explains host compatibility, preserved pins and independent launch approval.
Do not substitute old examples for the live policy. Completed routing changes
do not prove a full comparative quality/cost audit: outcome 4 below remains
separate evidence work.

The critical checkpoint slice adds scientific author selection and risk-based independent review to the
existing Codex ordinary selector, without changing the Lead, default role pins,
or approval policy. See [Critical review checkpoints](../src.codex/skills/lead/operating-model.md#critical-review-checkpoints).
Installed selection and native role receiving are separate acceptance evidence.

The role-lifecycle remainder (outcome 2), conditional comparison mechanism
(outcome 3), stopped cross-host continuation (outcome 6) and optional named
preferences (outcome 7) remain independently scoped future outcomes. They do not
block current SDK delivery without an identified dependency. Rule-volume reduction
belongs to the successive SDK/Rust transitions, not a new pre-SDK rewrite.

The merged PR31 Windows replacement-security correction is historical. Do not
conflate tagged source, isolated installation checks and actual receiving on
any target with SDK or model-ranking completion.

### 2026-11-24 audit context

The earlier audit applied 28 relevant skills across four work lanes: integration
and governance, SDK runtime, installer, and scanner/release review. Applicable
PR54/56/57/58/59/60/62/64 changes were incorporated into the then-local PR19 candidate;
their existing PRs retain standalone ownership and receiving evidence. Detailed
integration findings stay with PR19, complete Rust scanner qualification with
PR21, and scanner cancellation and source-mirror corrections with PR60. This
plan records their sequence without creating another tracker or implementation PR.

The scanner follow-up also corrects a reproduced Linux deadlock between the
content reader and prior-disclosure process owners. It serializes their
ownership while retaining complete settlement, cancellation and deadline checks;
the original edited-blob case now completes on both applicable source branches.
Historical-custody admission exposed an SDK error-mapping regression under an
explicit event limit; the focused correction preserves the existing typed
refusal and caller ceiling. These are source corrections within step 1, not
new release workstreams.
The empty-scratch correction retains exact namespace/absence observations until
transaction completion without reinstating a historical-ledger veto for ordinary
close. Foreign late arrivals remain preserved; completion and rollback reports
distinguish the boundary at which the change was discovered.

Focused offline source checks passed for provider projections, shared governance,
scanner cancellation, Git object reads in both supported formats, and ledger
absence/currentness.
Native Windows runs supplied failure evidence used for focused corrections.
Recorded checkpoints include the real Claude install/reinstall fixtures and
linked-root receipt checks, Codex repeated and linked-root installations, exact
rollback and drift refusals, detached validation and selected public-output
checks. These are bounded results on recorded source revisions, not additive
suite totals or proof of the working installation. Interrupted runs without a
final result retain only their recorded partial observations.

The original 627-case lifecycle selection now has completed-attempt evidence
for every selected identity; all last 37 non-publication and eight publication
modules completed as well. Recorded failures and skips remain part of that
evidence, so these coverage statements do not mean a green combined suite.
All 495 originally selected modules have execution or collection evidence.
The shared lifecycle fixture port separately passed all 44 expanded cases on
the main-based candidate, retaining its own source/test hash bindings.
The repaired native legacy creator case reached recovery and passed on its
recorded source. At that earlier bounded native checkpoint, 14 class cases were
unexecuted. The later full `e8edb957` attempt completed all 32 methods across its
initial run and unfinished tail: 29 passed and three failed. Those failures and
their separate corrections remain part of the evidence below; the old unexecuted
count is not a current inventory.

At the earlier Rust checkpoint, 16 native primitive tests and framing/composition
comparisons passed, but the complete matcher could not compile offline because
`pcre2` was absent from that dependency cache. A guarded PR update also stopped
at authentication before the native callback, supplying no callback acceptance
or published-ref evidence. The unavailable dependency and authentication refusal
are historical blockers, not the current build or GitHub access status.

**Publication and receiving checkpoints, 2026-11-24.** The initial successful
publication checkpoint comprised authenticated GitHub command-line access and
eight guarded branch updates through the
[native Git publication path](target-local-publication.md), with fresh Version 3
and Version 4 checks and exact destination-ref readback. At that checkpoint,
PR54 merged as `b19ba4b0df3cdfdf14bc7a7bc616c3f6de5878f1`. Subsequent recorded
main acceptances include PR56-PR65 and
[PR68](https://github.com/applicate2628/Orchestrarium/pull/68); the existing PRs
retain their own source and receiving authority. SDK checkpoint `e8edb957` was
published through that path. Publication, merge and qualification remain separate;
existing remote-carrier restrictions still apply.

On PR21 source `0aa242623109d684a5b2be81a04cb806bfa1a81c`, five native matcher
tests and 38 complete Python/Rust scanner comparisons passed across 16 existing
methods and both Git object formats. An earlier bounded harness timeout remains
recorded; unfinished methods completed separately. The local combined candidate
`cee7521eca8e7d6aa5bcb21dc712eb035e22b632` passed independent integration review
and 19 native callback/progress/timeout receiving cases. At that earlier
checkpoint, standalone Windows runtime-library portability, other supported-host
qualification and acceptance of a working installation were still unqualified.

Later selected Windows x64 qualification used matcher worker `dd6c996f` with a
statically linked C runtime (CRT) and scanner source `cee7521e`. Five Rust tests,
62 complete Python/Rust comparisons (31 each for Git's SHA-1 and SHA-256
Secure Hash Algorithm formats), and five actual native Git scenarios passed;
the native callback scenarios used SHA-1, while SHA-256 was covered by complete
scanner comparisons. Final retained pre-SDK package source `8d1342e0` (tree
`55235639`) preserved that same worker, its verified notices and ten exact scanner
roles, with all 644 application files matching the selected source. Assembly,
retain-only operation, real read-only entrypoint help and retained-matcher
ownership readback passed. These source-bound checkpoints do not establish other-host
portability, complete large-project workload qualification, the SDK bundle, or
activation in the working installation. The existing Rust and SDK owners retain
those remaining boundaries; overlapping test selections are not added.

The three original `e8edb957` legacy failures received separate public-admission
(`143a1a8f`) and directory-origin (`d92a74e2`) corrections, with independent source
review and focused native receiving. The main port at `218d2f85` and selected SDK
source `7f9ad79a` retain their own receiving evidence. Original failures remain
preserved, and older partial intents are not automatically repaired. Detailed
source-bound counts, root-observation checks and remaining limits stay in the
[SDK execution record](sdk-execution.md#corrections-and-bounded-verification).
PR19 and PR65 retain their respective implementation authority; these checkpoints
do not establish combined full-suite, installed or provider acceptance.

Earlier attempts left six isolated Linux verifier cases unqualified because
`pytest` was unavailable to their required `-I` child; optional official ACP
dependencies were also unavailable in their recorded collection attempts. Two
earlier POSIX socket-boundary attempts stopped at socket creation before their
downstream special-file checks. These are historical environment observations,
not current-host diagnoses; the unqualified cases retain their own evidence gap.
No dependencies were installed or paid providers called for the later source
qualification. Full release qualification and actual installed receiving remain
with their existing owners in step 2.

## Open ticket closeout

This is an index into the existing shared bug inbox, not a second tracker.
The ticket owns its detailed evidence and disposition. Reconcile that record
before work; archive it only after verifying its actual closure conditions.

**Table 1. Open tickets, existing owners and closure evidence.**

| Ticket | Owner / next action | Closure evidence |
| --- | --- | --- |
| 2026-11-21 publication commit-message diagnostics | Native scanner, PR21; tagged diagnostics are historical completion of the original symptom, not the later scalability follow-up. | Current installed proof for the full agreed large-history, interruption/resume and receipt scope. |
| 2026-11-21 machine-path review | Lead/publication workflow, PR57; previously accepted content remains subject to the existing receiver and review scope. | Merge and verify the on-demand guidance at the intended Lead installation. Keep broader decision reuse separate. |
| 2026-11-21 R7 private output capture | Windows private-object owner with NablaMesh capture consumer. | Verify the supported capture and failure/cleanup contract; exact receiving and a new diagnostic run require their own authority. |
| 2026-11-21 Windows Job first settlement failure | ProcessRunner / Windows Job owner. | Demonstrate that the actual first failure survives finalization and is distinct from the child result; do not infer a cause for an unattributed run. |
| 2026-11-21 Windows Job handle preparation | Windows Job request/receipt owner. | Qualify exact request admission and an authoritative pre-create result with no child start; preserve ambiguous historical outcomes. |
| 2026-12-04 Windows Go test receipt | Process supervision: [scope of installed helpers](../INSTALL.md#codex-install-details). The consuming project qualifies its own caller. | Bind the caller, executable, module and source. Within the original deadline, prove exit 0, end of stream and reader closure separately for both outputs, and zero active processes in the original Job before closing its handle. Exclude forced termination and uncertain cleanup. |
| 2026-11-14 Windows Job close-on-pending | Existing capture/application owner; Global Lead helper is a matching source surface, not confirmed incident ownership. | Resolve ownership, verify pending versus settled outcomes and cleanup on the affected path, or document the verified external disposition. |
| 2026-11-04 standalone Codex instruction budget | [P0 instruction work](#instruction-budget-and-enforcement) · G and A with H. Start alongside Rust qualification. | Verify standalone installed loading and behavior without relying on a global install or raising limits. |

The already archived receiver-reachability defect (PR55) stays closed.
The 2026-11-23 active-only audit summary (PR58) is also archived. The installed
checker distinguished active-only and full audits. Both reported one failure
and exited with status 1. The six historical run outcomes remain unknown.

## Goal and boundary

Deliver better task-specific orchestration: choose sufficient admitted model/effort
profiles, add complementary expertise when useful, learn from verified outcomes,
complete the separately admitted native-role lifecycle, and retain safe future
continuation across hosts. Preserve functional ambition, not every mechanism from
earlier drafts.

npm distribution is owned by [PR17](https://github.com/applicate2628/Orchestrarium/pull/17),
and native Rust operations by [PR21](https://github.com/applicate2628/Orchestrarium/pull/21),
not the 2.0 release. Both are independently based on main. Outcomes 1 and 5 below retain their disposition and historical numbering,
not duplicate design or delivery obligations. Their qualified slices may ship in
current versions; 2.0 does not wait for them unless a selected outcome demonstrates
a concrete dependency.
This is the canonical scope, status, dependency and acceptance register for the
remaining 2.0 outcomes (2, 3, 4, 6 and 7), with external-project dispositions retained.
The [focused routing design](superpowers/specs/2026-09-04-adaptive-lead-model-routing-v2-design.md)
owns the proposed comparison contract, not the whole 2.0 roadmap. Current
[shared governance](../shared/AGENTS.shared.md), [Lead contract](../src.codex/skills/lead/SKILL.md),
[role policy](../shared/role-routing-policy.v1.json), [resolver](../scripts/resolve-agents-mode.py)
and [installer](../scripts/production_installer.py) remain the live owners.

**Change-Surface Contract**

- Intended change surface: this plan, the focused routing design, docs index and release note.
- Approved seams: remaining 2.0 product planning, external-project disposition, and a proposed advisory comparison at existing discovery → Lead → resolver boundaries.
- Protected surfaces: all runtime code, tests, schemas, installed packs, configuration, persistence, execution, review and publication gates.
- Blast radius: documentation only; no external contract or persisted-state migration.

Product Manager owns scope decisions; Lead sequences admitted delivery; Architect
owns any later structural boundary. The named specialist in each item owns its
future artifact, not new authority. Existing required independent reviews remain.
An unresolved decision blocks its dependent work only. Deferred does not mean
cancelled, and a proposal is not a commitment to a particular implementation.

## General mechanisms, revisable plans

Current shared governance already requires general solutions for unfamiliar
contract-valid scenarios; 2.0 does not introduce that rule. An unfamiliar task should
normally require new data and a revised plan, not a core branch, status or exception
list. Lead already revises sequence, grouping and
parallelism at plan checkpoints; this is not a new engine. Preserve accepted goals,
criteria, ownership, authorized effects, budgets, useful results and unresolved
obligations. Methods may adapt; material boundary changes use existing controls.
Replanning never resets retry lineage or waives required review and safety rules.
Parallelize independent read-only checks, hashing and tests only within explicit
worker/resource bounds; serialize writes to the same authoritative state and respect
dependencies. Collect results in deterministic order, propagate failures and settle
workers on cancellation. More threads are not a guarantee of lower total cost or
latency; compare against a measured baseline before claiming an optimization.

Instructions are not enforcement, and adding prose is not a reliability fix. The
recommended design is a short invariant core with task-relevant detail, without
hiding mandatory constraints, arbitrary token limits or a new context service.
For each critical property, distinguish within its existing design and acceptance:
- What the actual operation/host owner enforces before the effect, on which paths.
- What independent result readback or domain verification establishes afterward.
- What remains agent judgment or an uncontrolled-path limitation.

Prefer an existing operation that makes the valid path straightforward over manual
step lists, a hook per rule or new states. A supported alternate entrypoint must
preserve the same effect contract; a bypassable helper, advisory resolver or prompt
cannot establish machine enforcement. Direct host calls, shell or edits outside a
controlled boundary remain explicit limitations, not guarantees supplied by a
wrapper. The [Codex addendum](../src.codex/AGENTS.codex.md) explicitly records
incomplete edit-hook coverage and behavioral, not host-enforced, tool isolation.
Admit a concrete missing boundary separately if needed; do not prescribe a universal
gate or claim all semantic judgment can be automated.

Missing a scenario template is not itself a blocker when capability, permission
and evidence suffice. A real blocker holds dependent effects; independent work
continues unless actual shared-state or containment risk requires a wider stop.
Domain checks remain essential: proofs, software tests and installed readback are
not interchangeable. No runtime root cause is established by this plan.

## Existing foundation and known limits

- Exact native profile admission, task classification, host filtering, ready-lane
  scheduling, execution provenance, independent review and receiving already have
  owners. Reuse them; 2.0 does not introduce a second scheduler, registry service,
  ledger, policy authority or approval pipeline.
- External `auto` already uses task/lane-specific Codex/Claude priority profiles.
  Configured priority is not current comparative evidence: the
  [routing evidence notice](routing/full-v2-hard-r2-routing-evidence-2026-05-01.md)
  explicitly marks carried-over rankings `ASSUMPTION (UNVERIFIED)` after model
  changes. Requalification and measured preference are separate from permission
  and actual execution availability.
- Kimi is explicit-only: fixed `kimi-code/k3` for policy-admitted read-only work or scoped `external-worker` engineering.
  Kimi results remain independently verified and nonauthorizing; Kimi stays outside `auto`.
  Grok is classifier-only and unavailable for execution; no launch or probe is permitted.
  The [external dispatch contract](../src.codex/skills/lead/external-dispatch.md)
  controls real paths. A native-profile comparator cannot automatically cover them.
- [PR62](https://github.com/applicate2628/Orchestrarium/pull/62), merged on
  November 24, reconciled the `externalProvider` comment in
  [defaults](../shared/agents-mode.defaults.yaml) with the existing Kimi read and
  scoped-worker contract in [provider realization policy](../shared/role-routing-policy.v1.json).
  Configuration values, route admission and execution permissions are unchanged.
- [Installation rules](../INSTALL.md) retain limited create-only/hash-pinned native
  role handling and reserve broader adoption/update/deletion/reclaim for 2.0.
  [Runtime limitations](../INSTALL.md#codex-install-details) include unavailable generic Windows command
  execution, unavailable generic POSIX Process Runner Version 1, and a source-only
  durable operation store and route activation registry. The historical Rust-to-2.0
  deferral in those runtime docs is superseded for sequencing by the independent native Rust
  project, not by enabling any unavailable path. These are repository facts, not
  provider guarantees or proof of behavior in a particular installed environment.

## Outcome register

### 1. npm skill-pack distribution

**Disposition:** extracted into the
[independent npm distribution project](https://github.com/applicate2628/Orchestrarium/pull/17); not a 2.0
release deliverable or prerequisite by default. Toolchain Engineer and Product
Manager retain package ownership there, including the unresolved package contract,
runtime prerequisites and installer-safe delivery. Consume outcome 2 only for
package actions that actually require its expanded native-role lifecycle.

### 2. Fuller native-role lifecycle

**Status:** explicit 2.0 remainder, partially served by today's limited installer.
**Owner:** Toolchain Engineer at the existing production installer.

Complete the admitted adoption, update, deletion and reclaim cases without taking
ownership of customized or ambiguous files. Today's source manifest is validation,
not proof of installed ownership; current narrow stock migrations do not establish
a general lifecycle. The [installation guide](../INSTALL.md#codex-install-details) reserves the
remaining work for 2.0. This is a capability gap, not evidence that
today's conservative refusals are unsafe.

**Recommended option:** extend the existing native-role planner and transaction
with recorded ownership reconciled against observed and desired state. Reuse the
canonical-skill reconciliation principle, not its skill-specific function or
receipt assumptions. Role files, configuration registrations and ownership evidence
form one coupled change; retain current rollback/readback. Update or remove only
proven-owned, unchanged content within the authorized transition. Foreign files
and unrelated configuration remain intact; filenames do not prove ownership.

**Alternatives and open decision:** continuing stock-hash migrations is the smallest
short-term bridge, not the general lifecycle. Legacy installs need explicit adoption
or refusal where evidence is missing. Versioned directories with pointer switching
would change provider paths, overrides and cleanup; do not prefer that larger design
without evidence. Define adoption/update/deletion/reclaim semantics with the existing
owner. Native-role removal is not whole-pack uninstall or shared-skill ownership.

**Acceptance:** independently read back files, registrations and ownership together;
probe managed rollback, customized or foreign roles, legacy adoption and repeated
apply. Existing transaction rollback does not prove crash-atomicity: test restart
after abrupt termination/power loss, reconcile partial persisted state before retry,
and preserve foreign changes. Reuse the existing owner, not a new recovery service.
New ordinary roles/releases should be data, not a migration branch each time.
Verify global/project and provider differences where they affect the accepted contract.
The independent npm distribution project consumes this owner only where its
package actions require this expanded lifecycle; it does not add a second package
state manager or make all distribution work depend on outcome 2.

### 3. Task-specific exact-profile choice and complementary work

**Status:** implemented task-first admission/routing foundation; a further measured
comparison mechanism remains conditional, not a replacement ranking project.
**Owner:** Lead, with any comparison extension at the existing resolver caller seam.

Compare already-admitted exact model/effort choices for a concrete task, and compare
whole useful routes rather than one universal model winner. Keep quality, scope
coverage and independent challenge ahead of cost and latency. Retain useful coverage
of the admitted task, different methods and falsification without mandatory role rosters or
provider-family quotas. Follow the [routing design](superpowers/specs/2026-09-04-adaptive-lead-model-routing-v2-design.md)
for eligibility, uncertainty, evidence and accounting semantics.

Deferred input: for otherwise suitable, already-authorized routes, consider
fresh provider-reported subscription headroom and the operator's per-provider
spend, balance, or conserve preference. Distinguish remaining allowance from API
credit and recorded usage; retain the source, pool, unit and reset time when
known. Stale or unavailable readings remain unknown; neither allowance nor
preference authorizes a launch or changes spending limits.

**Next decision and dependencies:** identify a real caller and walk its discovered
options through Lead into the actual resolver. Accept evidence inputs and output
consumer before coding. Prefer existing Lead judgment and its recorded rationale;
a pure comparator is conditional on demonstrated repeated comparison needs. Item 4
supplies comparative evidence, not new execution permission.
External comparison separately needs the real provider admission/availability path.
Insufficient comparative evidence need not prevent Lead from making an explained
admissible choice; it must not become a fabricated ranking or capability assumption.

Provider follow-through stays explicit: Lead and the existing external-routing
owner must requalify current Claude/Codex profiles before claiming measured
priorities. Evaluate Kimi only within its currently admitted explicit route; Product
Manager and the routing owner must separately decide, from evidence, whether any
future `auto` inclusion is wanted and admissible. For Grok, the existing adapter
and routing owners must first establish a concrete available execution path and
admission contract before comparison or consideration for `auto`. None of these
steps is automatic promotion, permission to launch, or a promised new integration.

**Acceptance:** useful task-specific rationale and bounded complementary assignments;
no extra admitted profiles, scope, fallback or authority; explicit insufficient or
incomparable evidence; whole-route cost including failed attempts and required
review; unchanged resolver/host controls. No claim of improved selection before a
matched comparison supports it.

### 4. Empirical evaluation and curated outcome feedback

**Status:** retained outcome; current-family advantage unverified.
**Owner:** QA Engineer with the relevant mathematical, scientific, engineering and
review specialists; Lead owns acceptance of routing evidence.

Use representative NablaCAD tasks in mathematics, numerical methods, C++,
computer-aided design (CAD), user interfaces (UI), review and recovery. Compare
matched task/input/acceptance conditions and record exact profile, harness, tools,
permissions, task context and observation date. Use fixed acceptance oracles and
held-out tasks where applicable; report sample size, post-review defects, omissions
and rework. Evaluate correctness, coverage, independent defect discovery and
accepted-result quality before economics. Include
all attempts, repeated context, correction, review and integration in cost/time;
keep unknown or incompatible units explicit rather than manufacturing savings.

**Proposed first matched tasks (not run).** Compare candidates within each
task, not implementation against review. Freeze the revision, tools, permissions
and acceptance criteria before the first attempt.

- **Implementation:** split non-overlapping, axis-aligned CAD segments at
  crossings and T-junctions in C++. QA keeps integer-coordinate cases and
  independently drawn expected graphs hidden. Compare the exact undirected
  edges, including multiplicity, after permuting inputs and reversing endpoints.
- **Independent review:** give each reviewer the same blinded patch pair,
  one with a missed junction and one correct. Require a reproducing input and
  the missing split on the faulty patch; score false alarms on the control.
  Keep the answer key outside the reviewer material.

**Next decision and dependencies:** agree on the cases and independent oracles,
admissible candidates, data permissions and approved budget.
Existing runs may supply evidence where applicable; new provider or paid runs are
not authorized by this plan. Start evaluation design alongside item 3, then use
verified results to judge whether a comparison mechanism earns its complexity.

**Acceptance:** reproducible matched evidence, unsuccessful and abandoned attempts
included, with uncertainty and limitations visible. Curate accepted outcomes into
later decisions through the existing run journal and [curated lessons](lessons.md),
not a new learning subsystem. Keep run facts distinct from generalizable lessons,
with provenance and expiry or invalidation after model, harness, tool, permission
or material task changes. Negative results must not disappear through success-only
selection. No autonomous policy
promotion, background learning service or universal provider ranking follows.

Optional independent blind proposals, named-artifact cross-critique, Lead synthesis
and empirical arbitration may help demanding cases. Reuse the existing independent
review route: do not impose extra stages, new roles, peer-chat infrastructure or
mandatory paid reviews. Tests, proofs, counterexamples and measurements resolve
checkable disagreement; majority agreement does not establish truth.

### 5. Hybrid SDK coordination, native operations and portability

**Disposition:** extracted into the
[Historical SDK design PR18](https://github.com/applicate2628/Orchestrarium/pull/18),
[SDK implementation PR19](https://github.com/applicate2628/Orchestrarium/pull/19) and
[npm PR17](https://github.com/applicate2628/Orchestrarium/pull/17) and
[native Rust PR21](https://github.com/applicate2628/Orchestrarium/pull/21),
together with outcome 1. Each owning document retains its own boundaries and
qualification; the two projects are independent, not stacked PRs. Lead and
existing operation owners retain their responsibilities. Qualified slices may ship
in current versions; no runtime migration or provider activation follows from this
2.0 plan, and no duplicate implementation is retained here.

### 6. Safe cross-host continuation

**Status:** retained, deferred future direction; not a comparison prerequisite.
**Owner:** Lead for admission; Architect and existing persistence/receiving owners
for the eventual boundary.

The existing [manual repository transfer](../src.codex/skills/manual-repo-transfer/SKILL.md)
contract already covers portable/local inventory, writer freeze and verified restore;
Lead already has a recovery contract. Preserve dirty/staged/local-only state as applicable,
without forcing a clean commit or copying credentials as project state. The gap is
verified orchestration-aware continuation, not inventing archive transfer.

**Recommended first option:** connect existing transfer and Lead recovery for an
explicitly stopped handoff: verify prior writer stop/exclusion, received artifacts,
open obligations/dispatches, current host capabilities and the next admissible step.
Reuse existing records; do not add a transfer service by default. An unknown external
job outcome must be reconciled before retry, not interpreted as a fresh start.

**Alternative and open decision:** decide whether stopped handoff meets the actual
need. Live/concurrent takeover remains conditional and retained, not cancelled.
If the old host could resume writes to the same authoritative target, a claimed stop
is insufficient: require verified exclusion. Live takeover requires atomic ownership
change and commit-time rejection of stale writers; local locks or a ledger alone do
not prove it. The independent native Rust project is a dependency only
if the chosen scenario requires a qualified runtime extension; extracting outcome 5
does not admit takeover or block stopped-handoff work by default.

**Acceptance:** restore accepted context and outstanding obligations; reject stale
results and unsupported concurrent takeover without changing ownership. Verify old-
writer exclusion, capability changes, interruption/recovery, cancellation and terminal
settlement at actual owners. The [routing design](superpowers/specs/2026-09-04-adaptive-lead-model-routing-v2-design.md)
retains this boundary without imposing a new lease, registry or ledger service.

### 7. Optional named policy preferences from PR #5

**Status:** unresolved optional product decision, not a mandatory framework.
**Owner:** Product Manager for need; existing instruction/handoff owner if retained.

The old proposal packaged two named choices: `lean-implementation` and
`complexity-review`, for lean implementation and complexity-focused review. Simplicity, smallest coherent fixes, owner-first changes
and independent architecture review already belong to mandatory governance. They
must not become optional switches. Ordinary scoped instructions can already request
extra review focus.

The recommended option now is ordinary task-specific instructions, not a selector.
The unresolved distinct capability is persistent named opt-in preferences, narrowed by
project restrictions and applicable task/provider context. Decide whether that
convenience solves a recurring need before retaining a selector. Persistence and
context filtering are not equivalent to generic prompt text; do not call them
implemented merely because ordinary instructions work today.

**Dependencies and acceptance if retained:** define the actual choices and consumer;
no selection leaves prompts unchanged, projects may restrict but not enable choices,
malformed owned restrictions fail visibly, and explicit selection still respects
restrictions. Optional guidance cannot weaken governance or grant provider/role
permission. Reuse existing handoff, prompt composition and installation. No new
policy platform, hook, transport, mandatory review stage or plugin runtime. If not
needed, explicitly retire the mechanism rather than silently losing the outcome.

## Delivery decisions and next slices

Remaining 2.0 outcomes are 2, 3, 4, 6 and 7; they are not all mandatory for the
first release. Outcomes 1 and 5 now have independent project ownership and rollout,
not a hidden 2.0 dependency. Current admission, replanning, review, recovery and
generalization governance are the foundation, not new deliverables. Product Manager
and Lead must accept the release scope; an open optional choice holds only its
dependent slice.

**Next bounded work, independently where inputs and owners permit:**
1. Toolchain Engineer with Architect: define native-role ownership transitions and
   the legacy-adoption boundary (item 2), using the existing installer transaction.
   Implement only after that contract is accepted. The independent npm distribution
   project consumes this owner only for package actions that need the expanded
   lifecycle, not as a second ownership manager.
2. Lead and QA Engineer: trace one real admitted routing caller and select matched
   evaluation tasks/oracles (items 3–4). Start from existing rationale and evidence;
   identify missing comparative evidence without launching providers. New runs need
   approved candidates, data and budget. A comparator remains a later decision based
   on demonstrated benefit, not the first implementation deliverable.

**Separate conditional decisions:** choose a concrete stopped-handoff need before
item 6; live takeover is a separate conditional capability, not an implication of
runtime migration. Decide named preferences in item 7 only if ordinary instructions
fail a recurring need. Neither these choices nor Kimi `auto`/Grok integration block
independent work above. The extracted projects retain their own admission, owners,
implementation boundaries and evidence; their npm/native/SDK designs are not repeated
or selected for delivery here. No optional outcome is silently lost.

After accepting a remaining 2.0 slice, implement and independently review its
smallest coherent owner-local change against its outcome's acceptance and the
failure probes below. For release, verify the selected installed/platform matrix
and actual task outcomes; settle each retained 2.0 outcome as delivered, deferred
with owner/next step, or explicitly retired with rationale. Outcomes 1 and 5 remain
externally owned, not unfinished 2.0 obligations. A plan or comparator alone is not
2.0.
Historical Claude research PR16 and instruction-preservation PR15 are closed,
without a GitHub merge record. That disposition alone proves neither delivery nor
absence of their corrections. Any concrete remaining defect belongs to its current
source owner, not a revived research project or an automatic 2.0 prerequisite.

Current-source reconciliation, not a claim about PR merge state or installed behavior:
- [b719ef77](https://github.com/applicate2628/Orchestrarium/commit/b719ef77bd2ebfad44daa7088c71595c9825403b)
  integrates the PR #9 Russian advisory correction; the hook behavior already existed.
- [2e91ebee](https://github.com/applicate2628/Orchestrarium/commit/2e91ebeeb4cd693c13cea714f995cc3389972268)
  integrates the PR #14 Windows private-permission correction through native descriptor
  rendering, preserving exact access checks. Do not carry it as a new 2.0 fix.
- [54c11111](https://github.com/applicate2628/Orchestrarium/commit/54c11111a4fe1eb1073d2a259165edeca8a519ef) seals the
  publication transcript input frontier; [3a542fc5](https://github.com/applicate2628/Orchestrarium/commit/3a542fc5827d3b80c3203bf94943e900a95a4ba2)
  unifies current decision admission and native normalization custody. Reuse these
  owner-level corrections, not new parallel guards or a new state engine. Their scoped
  checks do not prove universal agent enforcement or installed receiving.
Those historical commits do not establish every later installer correction or
current installed behavior. The later Kimi comment correction was received
separately through PR62; it does not add a provider route or qualify installation.

## Design economy and verification

**Generalization acceptance under current governance:** later implementation must
demonstrate these properties, not add another governance framework:
- A previously unlisted task within existing capabilities can use a new plan without
  adding a task-specific core branch, status or exception; genuine new capabilities
  still require an admitted owner and contract, not a generic bypass.
- A permitted plan revision preserves accepted results, remaining obligations,
  identity and budget, while material boundary changes reach existing controls.
- Skipped instructions or omitted manual steps do not bypass claimed machine
  guarantees on supported effect paths. Test alternative entrypoints and stale state;
  report uncontrolled paths and semantic judgment limits, not false enforcement.
- Repeated requests and delayed results neither duplicate effects nor accept stale
  results. Reconcile uncertain prior effects before retry; otherwise hold the affected
  action. Event replay alone does not prove exactly-once external execution, and an
  unknown outcome must not become success.
- Unrelated authorized work remains possible during a local blocker unless the actual
  dependency or containment boundary requires stopping it too.
- In an inert work-item fixture, an independent authorized task starts while its
  neighbor is blocked. A dependent task waits for acceptance, not merely a
  completion report, and starts once after acceptance even on duplicate events.

Test these properties with varied inputs and failure points at the actual owner,
not only scripted happy paths. Retain domain-specific and integration checks; do not
add a new schema, state service or mandatory stage just to express these properties.

Earlier PR #8/#13 proposals are historical inputs, not parallel normative manuals.
Keep exact-profile evidence, complementary work, empirical challenge, full-attempt
accounting and safe future recovery. Do not carry speculative schema bundles,
universal effort-intent scales, arbitrary fixed ceilings, duplicate ownership,
phrase-presence tests or stronger blanket human escalation. Budget and data-boundary
requirements remain in the focused routing contract and existing owners.

This documentation change is accepted only after scope review, local-link checks,
diff-surface inspection and preservation of existing release-note bytes/line endings.
These checks do not prove runtime behavior, installed compatibility or benchmarks.
Later implementation needs the probes under its own outcome and current gates.

## Workflow qualification matrix

The [versioned fixture](../tests/fixtures/workflow-qualification-matrix-20261127.json)
owns the inventory through `logical_runs` and unique `run_ids`. The original
96 offline checks and 160 local Qwen 14B non-thinking requests gained eight
policy pairs: 272 planned positions (96 offline, 176 model), not completed runs.
The portable probe covers seven original workflow pairs plus those eight
policy pairs, which require an explicit `--policy-root` snapshot. [PR #71](https://github.com/applicate2628/Orchestrarium/pull/71) reports an eight-request
replacement pilot at b7049b41: first read, two diagnosis cases and installed assignment.
The original diagnosis/inventory selection was not run. Score only
complete matched pairs, reusing matching evidence before any new run.
Keep historical inputs and receipts fixed; verify
current role, skill and hook coverage against the current owners separately.
A fixture, synthetic reply or source hook replay is not installed behavior.
Do not publish benchmark results or change defaults before real acceptance.
This workflow evaluation does not block the scanner, Rust hooks or SDK release.

For the historical policy pairs, point `--policy-root` to a snapshot containing the exact
[plan](https://github.com/applicate2628/Orchestrarium/blob/8a1e3aca6b553a753e8c92e4e1abb3e7e94c20ed/docs/orchestrarium-2.0-plan.md#L455-L529)
and [shared rules](https://github.com/applicate2628/Orchestrarium/blob/15c563a4d72a38f07f5056ebdc54953af245b16e/shared/AGENTS.shared.md#L100-L132)
at their original relative paths. This is historical input, not live policy.

The [Wave policy-delta record](../tests/evidence/workflow-qualification/20261203-wave-policy-delta-settled.json)
binds all 16 retained responses in the added cases to their exact historical
fixture and policy excerpts. All requests returned; no arm met its full
acceptance rubric. This is not a claim about the original 160, installed
behavior, or the current policy. Preserve these results rather than rerunning
them to fill a ledger. For a new policy comparison, bind the exact current
rule owners and inputs, then score only comparable complete pairs. Only the
recorded behavior, not selection, file opening or a successful tool return,
demonstrates application of a skill.

## Terms and Abbreviations

- P0, P1 and P2 indicate immediate, subsequent and later migration priorities.
- KiB means 1,024 bytes. UTF-8 is the text encoding used for byte counts.

- MCP means Model Context Protocol, the interface used here for tools.
- MCPHub is the independent local service manager in the mcp-local-hub project.
- GPU means graphics processing unit. Its memory capacity is distinct from system memory.
- A passive observation uses existing data without contacting or starting a managed service.
- A grant is a scoped permission. A receipt is evidence of the outcome of a specific attempt.
- Exact profile: an admitted model and its model-local effort setting.
- Lead: current orchestration owner, not a new scheduler.
- Harness: the execution tools, instructions and environment around a model.
- npm: package registry/tooling ecosystem; no package or command is selected here.
- CAD / UI / CLI: computer-aided design / user interface / command-line interface.
- GUI: graphical user interface. GPUI is the Rust framework selected for the desktop prototype.
- API: application programming interface. A model API can have a different recipient and billing source from the agent calling it.
- POSIX: portable operating-system interface family used by Unix-like systems.
- PR: pull request; a proposal is not evidence that its changes have landed.
- Admission: existing permission and policy eligibility, distinct from ranking.
- Empirical arbitration: settling checkable disagreement with observed evidence.
- SDK: software development kit; [PR18](https://github.com/applicate2628/Orchestrarium/pull/18) owns historical design.
  [PR19](https://github.com/applicate2628/Orchestrarium/pull/19) owns current SDK
  implementation and qualification, not this remaining 2.0 roadmap.
- ACP: Agent Client Protocol, used by supported provider adapters.
- PCRE2: Perl Compatible Regular Expressions, version 2; a regular-expression
  matching dependency of the complete native publication scanner.

# Native operations receiving components

The `orche-native-operations` package is for source qualification. The standalone
matcher and Python SessionStart hook keep their production roles. Keep the sibling
`native/publication-match` source available for Cargo dependency resolution.
The optional `publication-match` library feature reuses its existing protocol.

## Optional dispatcher (Windows x64 qualification)

The separate `native-dispatcher` feature builds `orche-native` for source
qualification only. Neither the default build nor installation selects it.
Selectors are case sensitive and checked before any input is read:

- `publication-match [--serial]` uses the same ordered matcher protocol.
- `mcp-usage-reminder` is Windows-only. It writes the embedded SessionStart context
  without reading stdin. On a known Windows pipe a disconnected reader is harmless;
  other write or flush errors propagate. Other output keeps the advisory
  write and gets no pipe-specific flush or close. Other platforms reject
  this selector without claiming success.
- `preview-read-only OUTPUT MUTATION` compares an explicit request with a
  candidate's policy class. Use `conversation`, `document-review` or
  `inspection` with `read-only` to see the required effect and evidence.
  A `bounded-write` candidate fails with `read-only-scope`. A `code-change`
  request requires a write even if the role is read-only. Refusals and
  unknown values return 2 with a reason on stderr and no stdout. No input
  text, project or credential is read. A match grants no permissions.
- [`preview-route OUTPUT TASK ROLE`](#read-only-route-preview) reads one
  resolved selection from stdin and reports the selected profile and needs.
- [`project-instructions`](#instruction-projections) reads authored sources from standard input.
- [`assemble-review`](#complete-review-preview) checks the coverage of returned decisions.
- Missing, unknown or extra selector arguments return 2 with a usage message on
  stderr and nothing on stdout.

Before building this binary on Windows (including tests with all features), capture
the target's raw stdout from `scripts/universal-hooks/scripts/mcp-usage-reminder.py`
with the same revision of `hook_common.py` and `mcp_continuity_policy.py`.
Require a clean exit, empty stderr and a SessionStart event with nonempty
context. Keep the original bytes and line ending, not a shell text copy.
Set `ORCHE_REMINDER_PAYLOAD` to the absolute path of this build input.

From the repository root, use `cargo build --manifest-path native/operations/Cargo.toml --locked --offline --release --features native-dispatcher --bin orche-native`.
Compare the executable's reminder output with a fresh canonical emission.
Record source, payload, executable, dependency and notice identities together.
This does not register or trust a hook. Requalify the separate journal
against the final native source and lockfile before packaging.

## Instruction projections

Build the optional dispatcher as above and use its verified absolute path
for `BINARY`. Run the following from the source root. Without these explicit
options the validator and the installer keep their full-document behavior.

```sh
python -B scripts/validate-agents-spine.py --rendered
python -B scripts/validate-agents-spine.py --native-projection BINARY
python -B scripts/validate-agents-spine.py --native-projection BINARY --project .
python -B scripts/validate-agents-spine.py --native-projection BINARY --procedure 'shared:commit, publication or PR delivery'
```

To verify a source bundle, capture the raw stdout of the second command
with `--emit-projection` and compare using `--check-projection FILE`.
Use binary capture to preserve UTF-8 and LF. An edited entry, deferred
procedure or inventory fails comparison. The inventory records zero-based
UTF-8 offsets (end exclusive) in LF-normalized sources. Each inline
`[source:action]` identifies one complete procedure. Read all applicable
procedures before acting. If retrieval fails, restore the full selected
instructions before continuing. The bundle is a source review artifact.
Do not install it or inject it wholesale into a conversation.

Bundle version 4 binds the ordered routes and the Rust `retrieval_only`
list to the reviewed bytes. Rebuild the dispatcher, regenerate from reviewed
sources and review the new reference together with the matching validator.
A version 3 reference cannot attest to this policy. Version 4 retains
the authored Claude import in the inventory and
expands it once inside the candidate `.claude/CLAUDE.md`. Nested sessions
can then read shared controls without resolving a parent import. Regenerate
older bundles from reviewed sources before use. With `--project`, both local
Claude files contribute to the measured size. Neither file is written.

Rust checks section boundaries, shared control markers, distinct client
entry points and an 8 KiB ceiling per component. The dispatcher accepts at
most 1 MiB of JSON including escaping and any explicit profile. The
validator applies the 16 KiB clean design target after installer formatting.
`--project` also measures retained text locally, checks the Codex 32 KiB
project budget by default and excludes observed local layers from emitted JSON.
To preflight a particular Codex session, add both
`--codex-home HOME_DIR --codex-cwd PROJECT_SUBDIR` to the third command.
Use the actual Codex configuration directory and a working directory inside
the project. Omitted home means no global layer. The working directory
defaults to the project root. No ambient home is discovered. Linked
instruction files and directories are refused. Keep the original links intact
and check their actual effect with the client in a separate test.

The Rust check selects the global nonblank override or its base, followed
by one file per directory through the working directory. A project override,
even empty, hides its sibling. At the root this hides the proposed entry and
fails validation. Use `--codex-budget BYTES` for a different combined limit.
Rust sees sizes, the budget, override presence and, for nested delivery,
one marker flag per directory. This file budget excludes
client framing, custom fallback names and dynamically injected context.
Check actual loading independently with `codex debug prompt-input` in an
isolated fixture. Keep private prompts out of logs and review artifacts.

Select a separate Claude budget only when applicable. None of these checks
proves that a client loaded the documents or followed a procedure.

### Rule profiles and options

Run `--native-projection BINARY --list-rules` on the validator above to
inspect the built-in IDs and routes. An explicit profile adds instructions
without editing an entry. For example, use this UTF-8 JSON as `PROFILE`:

```json
{
  "version": 1,
  "rules": [{
    "id": "user.review-summary",
    "title": "Review outcome",
    "enabled": true,
    "scope": {"kind": "procedure", "id": "shared.regression"},
    "text": "Include the review outcome.",
    "options": [
      {"id": "detail", "selected": "brief", "choices": [
        {"id": "brief", "text": "Use a concise summary."},
        {"id": "full", "text": "Explain each observation."}
      ]},
      {"id": "checks", "selected": "on", "choices": [
        {"id": "on", "text": "List the checks that ran."}
      ]}
    ]
  }]
}
```

Use `"selected": null` to turn off one option. Select `"full"` to change
detail independently. Set `"enabled": false` to omit the whole addition
and keep its selections. The example follows the mandatory regression
procedure on both review and testing. To narrow it to Codex review, use
`{"kind":"routes","clients":["codex"],"actions":["review"]}` instead.
Each chosen client gets each chosen action. Add a rule by appending an
object with its own `user.` ID. Use `"options": []` for fixed text.

```sh
python -B scripts/validate-agents-spine.py --native-projection BINARY --rule-profile PROFILE --list-rules
python -B scripts/validate-agents-spine.py --native-projection BINARY --rule-profile PROFILE --emit-projection
python -B scripts/validate-agents-spine.py --native-projection BINARY --rule-profile PROFILE --check-projection FILE --for-action claude review --deliver-action
```

1. Preview locally. Only `rule_catalog.profile` is editable input.
   `required` maps stable procedure IDs to existing keys. `effective` shows
   enabled additions. Read `routes` for ordered membership and
   `retrieval_only` for actions excluded from managed launch.
2. Review the complete version 5 bundle from the second command, including
   inactive alternatives, before retaining it as `FILE`. Keep both inputs
   private. Repeat review after changing any setting or text.
3. Check with the same profile and reference. The third command returns
   source text only. Project, budget, readback and admission checks below
   still apply. On drift, restore the reviewed pair and restart the check.

Rust appends enabled rules in profile order after every required procedure.
Each rule emits its base text followed by the selected texts in option
order, separated by line feeds. ID suffixes, option IDs and choice IDs
start with a lowercase ASCII letter followed by lowercase letters, digits
or hyphens. IDs are unique within their respective lists. Include all
fields, even when disabled. Unknown fields, duplicate IDs, missing
selections and unknown choices fail. Text is literal. Dollar signs,
backticks immediately followed by `skill:`, carriage returns and NUL
are refused in delivered fields. The complete native input must fit 1 MiB.

Profiles cannot remove built-ins, change the action table or grant
execution. The operator supplies a reviewed regular file explicitly.
No project discovery, installed hook support or persistent writes.
Without a profile, projection and delivery still use version 4.

### Select procedures for a client action

Keep the original bundle with the same trusted dispatcher and source revision.
For an explicit action, the validator asks Rust for the ordered list of
procedure keys. Read them separately or request the entire action in one
call. Both modes check the entire reference before returning data.

```sh
python -B scripts/validate-agents-spine.py --native-projection BINARY --check-projection FILE --for-action codex publication
python -B scripts/validate-agents-spine.py --native-projection BINARY --check-projection FILE --for-action codex publication --procedure 'shared:commit, publication or PR delivery'
python -B scripts/validate-agents-spine.py --native-projection BINARY --check-projection FILE --for-action codex publication --deliver-action
```

| Action | Shared procedures | Client additions |
| --- | --- | --- |
| `publication` | Publication and delivery | Codex bootstrap |
| `review` | Classification, regression checks and evidence | Codex hook review |
| `resume` | Classification, artifact persistence and resources | Codex bootstrap and recovery |
| `engineering` | Priorities, scope and ownership, repository orientation, contracts | Codex bootstrap |
| `diagnosis` | Orientation, contracts and evidence | Codex bootstrap |
| `testing` | Regression checks and evidence | Codex bootstrap |
| `cleanup` | Scope and ownership, artifact persistence, files and resources | Codex bootstrap |
| `dispatch` | Roles, classification, assistance, model choice, stages and resources | Codex delegation |
| `provider` | Classification, assistance and model choice | Each client's own provider procedure |
| `project` | Orientation, files and project policy | Codex bootstrap and project setup |

Only the first three routes can proceed to existing managed launch checks.
The remaining seven support source retrieval only. The validator explicitly
requests this mode for inspection. Launchers, hook handlers and callers
without this opt-in cannot use those routes. A source selection describes
one operation. If a task includes more operations, check each applicable
set before relying on it. No route authorizes execution.

The second command retrieves one key. Repeat for every other key in the
first command's JSON array. The third command emits every selected procedure
in Rust order, with two LF bytes between unchanged UTF-8 spans. Keep the
entry in place. The combined check counts the entry, retained layers,
procedures and separators. A short budget refuses the entire response.
Do not truncate a procedure, raise a real client limit or persist the
combined response as a permanent instruction file.

These examples check the source. Bind delivery to the actual project with
`--project DIR`. Both an action-bound single key and the whole set require
the current managed entry. A Claude project can supply the exact expanded
document or both current managed layers with retained local content.
A preview that would insert or repair those layers cannot supply them.
Only the exact expanded form qualifies for automatic Claude startup.
For Claude, both project-bound lookup and complete delivery check for
extra instruction files up to the filesystem root, even above a Git
checkout. Invoke from the intended directory. From outside the project
the check covers the project root and its ancestors only. A list of keys
or an individual lookup cannot attest to complete delivery.
For a multi-key action, retrieving one key never completes the action.

For explicit Codex delivery with `--project`, both `--deliver-action`
and action-bound `--procedure` require `--codex-home` and `--codex-cwd`.
Supply the client's actual directories, even when starting at the project
root. Omission can hide an instruction limit or a nearer repository.
The project file must already contain one unchanged managed
block. A render can model a repair without making it. Local rules outside
the block still count. In project delivery, staged retrieval and managed
launch, the validator takes the smallest of the selected budget, 32,768
bytes and each observed top-level `project_doc_max_bytes` setting. It
checks `config.toml` under the supplied home and `.codex/config.toml`
from project root through the selected directory. Below the project
directory, delivery currently supports the default `.git` marker only.
Rust requires the nearest marker at the supplied project, including a
worktree marker file. A missing root for nested delivery, intervening
repository or unverified marker setting stops delivery. Even at the
selected directory itself, refuse an unmarked subdirectory of another
repository. A parent document can consume the budget first.
When any observed configuration selects fallback filenames, Rust refuses
a descendant with neither an override nor a nonblank base. The observer
does not open arbitrary fallback paths or assume their size is zero.
Source previews can still measure files
without a checkout. This conservative
estimate includes the procedure. It does not resolve client profiles,
system policy or command-line overrides. Verify actual input separately.

Capture stdout and stderr separately. A caller must check the exit status
and nonempty output **before** starting a client. Never pipe unchecked
output into an execution request. On failure, stop the affected action,
recover the trusted reference and repeat the same verification. An
advisory hook can be absent. A client assertion that it received a
procedure is insufficient. Neither delivery nor a model verdict grants
permission to perform an effect.

Claude uses its existing entry alongside the shared procedures. Keep the entry
and all other applicable controls in force. Unknown selectors, missing files,
empty sections or source drift stop delivery. Restore the selected original
and run the same check again. Regenerating the reference from damaged inputs
does not establish recovery. This source check does not install a client hook.

### Staged Codex retrieval

For a source-only transport check, use the same dispatcher and reviewed
file with e.g. `--for-action codex engineering --stage-action`.
Staging supports Codex actions other than publication. Supply the explicit project,
home and working directory described below when testing local layers.
Keep the complete installed instructions and managed launch limits.

Use a local receiver with a deadline. Read one UTF-8 JSON line at a
time. Check the client, action, one-based index, count, ordered key and
complete procedure against the reviewed inventory. Return the exact
line including its fresh nonce and final LF. Close standard input after
the last reply. The validator checks the source and layers again after
each reply. It charges the largest complete line plus the entry and
applicable layers against at most 32,768 bytes.

Buffer until successful exit. On interruption, timeout, extra input or
drift discard the exchange. Never stream it to a client or concatenate
the lines into a single request. This proves a local readback only.
It issues no receipt, selects no provider and authorizes no action.

For an isolated Codex text probe use `--stage-codex-text` **instead of**
`--stage-action`. The same checks apply. Each line carries `codex_text`
in place of `procedure`. Rust renders backticked skill references such as
`$qa-engineer` as `skill:qa-engineer`, retaining the backticks. The
validator checks the selected keys and reverses this spelling in memory
to compare every byte with the reviewed source. Paths starting with
`$HOME/` stay intact. An ambiguous reference, unsupported dollar
expression or missing rendering stops the exchange before the first line.

After successful readback, use the decoded `codex_text` unchanged for
each separate probe turn. Keep the task separate and preserve explicit
skill calls there. Restoring the dollar signs before sending, or typing
the raw `procedure` into Codex, can load the entire role directory.
Neither mode measures accumulated model context or admits execution.

### Automatic delivery for one admitted action

For Windows Codex review or resume only, the source validator accepts
`--staged-launch` immediately before `--launch-action`. Use the normal
managed topic and fresh terminal receipt. Use a direct native executable
and the canonical model and reasoning flags. The ordinary Rust admission
must succeed independently of the reversible text rendering. For each
retrieval, the selected instruction layers plus one complete wire frame
must fit the configured Codex limit (at most 32,768 bytes). Separately,
the 16 MiB input limit covers the layers once, all wire frames and the
raw task envelope. Neither byte count measures model context.
For a [fresh staged installation](../../INSTALL.md#fresh-staged-codex-profiles),
the global entry carries the complete projected core. The project notice
binds its digest. Require both exact files, the reviewed version 4 reference
and the independently checked global pin. A new pin cannot legitimize an
edited core. Both layers count, in order, at every handoff.
For this pair the global and project `.codex/.orche-install.v1.json`
must claim their respective Codex blocks. The launcher rechecks both
receipts across blocking reads. An absent, mismatched or replaced receipt
requires investigation. Never recreate one from the current text.

The default staged source list is the project entry alone. When a separate
global entry is required, pass `--codex-global-sha256 HEX` before
`--launch-action`. Supply the lowercase digest of the independently reviewed
UTF-8 bytes, including line endings. Never derive the expected digest from
the running client. The regular global base must fit the same limits.
A global override, link, missing pin for a nonblank base or any source
mismatch stops launch. Codex must report exactly the reviewed global file
followed by the project file. This option does not migrate a shared profile,
select a hook runtime or authorize any provider.

An isolated local receiver checks each line against the reviewed route,
echoes it byte for byte immediately, then sends one UTF-8 JSON object
`{"task":"..."}` and closes its input to Orche. Read the terminal receipt
separately. Never echo the result or interpret an echo as permission.

The existing process owner supervises an ephemeral read-only Codex
app-server. It requests no web search, apps, shell, agents or goals for
this thread. Clients can still advertise other tools. Keep rejecting tool
activity and check the final provider request, including all remaining
schemas. A turn-start notification can race the reply. It must match the
current thread and the turn ID in the reply before accepting any items.
The adapter injects one message per procedure, verifies ordered replies
and rechecks the projection before the only task turn. Require the
exact task input in a completed user message from the notification
stream or the final turn summary. If both report it, their message IDs
and content must agree with each other and any start event. Bind every
observed answer start, delta and completion to the same final message
ID. If text deltas arrive, require their ordered concatenation to equal
the final text exactly. Accept a final answer phase or an unphased answer. A tool request,
policy drift, a failed or ambiguous turn, or a changed capture blocks
result acceptance. Restart with a new receipt after interruption. A
client reply acknowledges transport only. Account for the complete model
request, including entry, history, tool definitions and output reserve
at the inference boundary. This opt-in does not install hooks, grant
trust, activate a production model or replace the ordinary launch.

Use the same trusted source, dispatcher and reviewed reference. Use
version 4 by default. An explicit non-hook launch with a rule profile
needs its matching version 5 reference. Registered hooks require version 4.
The calling owner fixes the client and action. Never infer either from
a prompt. Managed delivery still covers only publication, review and resume
for the two clients, subject to the existing limits. A missing,
reordered, partial or stale selection stops the handoff before task input.
Both automatic paths check again after reading input. Replacing the
reference and its sources together still fails if the projection differs
from the one checked before the read. Managed CLI delivery also rechecks
the same inputs after provider preflight, prompt capture and any launch
ledger admission, immediately before requesting the client process.
A refusal before launch closes the reservation without starting the client.
For managed Codex and Claude CLI results, the wrapper rechecks the same
inputs after scanning the serialized line and before committing the receipt.
A mismatch withholds the text and clears the verdict. Check the blocked
receipt, primary failure and cleanup status. Restore the reviewed inputs
and use a fresh receipt for a new attempt. These checks sample the inputs
at specific points. They cannot detect a change reverted between checks
or guarantee stability during the write. On a submit hook, inspect the
observed request and block reason. The outer CLI may exit successfully
after the handler blocks a prompt.

Without `--project` this validates source only. For explicit project
delivery the current clean entry must already be present. Run from inside
that project. For Codex specify the actual `--codex-home` and the exact
`--codex-cwd` when below the root. For Claude use the exact expanded
entry without a second shared file. The submit event directory must match
the process directory. Duplicate JSON fields invalidate the event.
Changed project layers block handoff even at equal byte counts. These
checks cannot establish what an existing session loaded or install
or trust a hook. Previewing a proposed installation still uses the
installer templates separately.

- For a managed CLI invocation, supply `--project DIR` for either client.
  Codex also needs `--codex-home HOME_DIR` and, below the root,
  `--codex-cwd PROJECT_SUBDIR`. Without a project the validator stops before
  reading the task or reserving a receipt. Offline projection comparison
  and source retrieval remain available without a project.
  To check a plain CLI probe offline, use `--check-launch-input SHA256`
  instead of `--launch-action` with the same project, checked projection,
  action and UTF-8 task on stdin. Supply the lowercase SHA-256 of the
  exact bytes independently observed at the client's stdin, including
  the outer governance frame. A task snapshot or an HTTP request hashes
  different bytes. Exit 0 means input equality only. This comparison
  starts no client, issues no receipt and cannot validate trust, model
  behavior or staged delivery.

  Append `--launch-action TOPIC --terminal-receipt PATH` after the validator
  options. Put the remaining wrapper options last and
  supply the plain UTF-8 task on standard input. This **starts a real
  provider request** if the existing wrapper admits it. Apply ordinary
  authorization and provider controls. The wrapper receives the verified
  procedures, two LF bytes and the task. No alternate prompt file, SDK
  binding or structured input is accepted. The wrapper retains its own
  governance, size, trust, receipt and termination checks.
  The validator passes an immutable UTF-8 snapshot to the same Python
  launch function as the thin client commands. The process reserving
  the terminal receipt owns cancellation and settlement. Explicit Claude
  profiles must include `-p` and use plain text. An empty profile uses
  the standard noninteractive defaults. Claude's fixed user-only settings
  profile can omit the project entry. For this launch only, include the
  exact expanded entry and two LF bytes before the selected procedures
  in the verified input. Count that entry once. Keep the outer governance
  frame and the independent provider checks. This proves neither the
  priority of the instructions nor authorization. Managed Codex launch refuses
  budgets over 32,768 bytes even if a larger diagnostic measurement
  is possible. Keep the wrapper's governance
  frame intact and include it in the transport size check.
- On Windows, a trusted in-process operator can call the validator's
  `main(argv, claude_windows=binding)` for Claude review or resume.
  Passing only `native_parser_contract` for Claude fails before launch
  with `PSV1-ARGV-ATTESTATION`.
  Construct `provider_prompt.ClaudeWindowsLaunch` with an accepted operator
  parser contract, an absolute executable binding (path, size and SHA-256),
  the exact final argument tuple including `--setting-sources user`, and
  a settings check that raises on drift. Keep the approved executable and
  isolated settings under operator control for the entire call. The check
  runs after input, before process start and before accepting a result.
  Reuse the managed entry, procedure and task assembly. Never accept the
  binding from task text, flags, a profile file or the environment.
  This declaration records a compatibility assumption for the call.
  It cannot establish general parser support or authorize an action.
- For an isolated Claude publication trial use `--for-action claude publication`
  with `--project DIR`. Give the two handlers the same reviewed inputs
  and `--hook-run-dir PATH`, an absolute path to a new empty private
  directory outside the project. The launcher owns this directory for
  exactly one process. Pass `--session-start-hook` for SessionStart and
  `--prompt-hook` for UserPromptSubmit. Register both before startup.
  Before launch, append `--check-hook-settings FILE` to that common
  command from the intended working directory. Use absolute paths,
  default budgets and a fresh run directory. The UTF-8 file must be
  outside the project and no larger than 65,536 bytes. Its only key
  is `hooks`. Each event has one unconditional command hook, timeout
  25 seconds, with the same prefix and its own final flag. Double quote
  each argument and use forward slashes in paths. No handler runs here.
  Require exit zero and match stdout to the SHA-256 digest of the exact
  settings bytes supplied to Claude. Pass the verified snapshot inline.
  The preflight and both handlers refuse additional `.claude/settings.json`
  or `.claude/settings.local.json` from project root through the working
  directory. Both this pair and managed Claude launch refuse additional
  instruction sources from the working directory through every ancestor,
  including CLAUDE.md outside the required root .claude/CLAUDE.md,
  local entries and .claude/rules. The launcher must exclude other sources and
  verify actual delivery. A missing handler cannot report its absence.
  The first handler consumes an empty directory before validation. A
  failed start requires the launcher to retire that run even if the
  filesystem prevents recording the failure.
  Discard that run on any interruption or missing handler. It binds the
  session, project, working directory, route and reviewed bundle to the
  absolute path and file identity of that directory. A missing stable
  identifier, a rename or a replacement with a different identity blocks
  delivery. Start fresh after upgrading an older marker.
  The second rechecks them before releasing any procedure. A repeated
  startup marks the directory unusable. If writing the restart record
  fails, the handler tries to rename the old binding in place. Only a
  directory containing exactly the current binding qualifies. Never reuse
  a run after failure, including a failure to persist either change.
  Restore the reviewed inputs and restart with a fresh directory if
  startup failed. The launcher retires the directory after the client exits.
- The submit handler adds the publication procedure as additional
  context. Other routes, payloads over the tested 3,144 UTF-8 bytes or
  failed checks return 2 with empty stdout. Without a project only a
  synthetic event without session or directory can test the source.
  A missing submit handler can let an unguarded request through.
  Check registration independently and require observed delivery before
  any effect. A startup digest cannot prove what the client loaded.
  Do not combine the hook with managed launch.

These source commands do not install or register handlers. They check the
specified layers and procedures, not a running session's effective context.
Keep the full installed rules until the operational checks pass. Do not
route a publication request to a provider that lacks permission to see it.

## Complete review preview

The optional dispatcher accepts a single UTF-8 JSON object (at most 1 MiB)
on stdin. The caller keeps the original scanner packet and the raw JSON
responses in order. Use the existing policy module's canonical ASCII
encoding `C` and keep the same packet for the eventual receiver.

| Field | Input |
| --- | --- |
| `packetId` | Original scanner packet ID |
| `packetBody` | String containing `C(packet without packetId)` decoded as ASCII |
| `windowSize` | Positive number of occurrences per request, except the final shorter request |
| `windows` | Array of strings containing the original JSON replies in request order, starting at the first occurrence |
| `savedPrefix` | Optional object with positive `windowCount` and lowercase `sha256` from the caller's retained receipt |
| `resumeAt` | Optional positive occurrence offset from the last verified progress report. Requires `savedPrefix`. |

Pass each raw response without parsing or repairing it first. The dispatcher
rejects duplicate keys and extra text in each reply. Keep the original
window size and packet fixed on recovery.

The command `orche-native assemble-review` checks the packet digest,
per-window ID sets, decisions and shared removal condition. A complete
result exits 0 and writes one review object in the receiver's format.
Assembly restores packet order within each window. Reordering the same
decisions during a retry leaves the receiver's input byte-identical.
After a clean interruption, an intact prefix exits 3 with
`incomplete-review verified=N` on stderr and no result. Resume at the
zero-based occurrence offset N, retain the validated prefix and submit
all windows again for assembly. A malformed or incomplete window, extra
window or changed packet exits 2 without a result or resume offset.

For crash recovery, keep a separate receipt for the last verified nonempty
prefix. Compute it **before** the interruption, from the original packet ID,
window size and raw reply strings for just those windows. For example,

```python
data = json.dumps([packet_id, window_size, prefix], ensure_ascii=False, separators=(",", ":"))
saved = {"windowCount": len(prefix), "sha256": hashlib.sha256(data.encode("utf-8")).hexdigest()}
```

Keep the last reported `verified=N` independently of the saved replies and
receipt. After restart, pass N as `resumeAt` with this same `savedPrefix`,
the recovered windows and any new replies. Rust checks the occurrence count
at the end of the saved windows. An older valid receipt with matching replies
cannot satisfy a newer offset, even if new replies complete the packet.
Only an incomplete prefix has a resume offset. Omitting `resumeAt` leaves
the original receipt-only check in place. A missing or modified saved reply,
including formatting changes, fails before returning progress or a result.
All windows still undergo normal validation. Without a separately retained receipt the
ordinary coverage check cannot detect a changed but well-formed verdict.
Never infer approval, source authenticity or permission to retry from
these checks. Only the trusted receiving owner may call
`finalize_received_review` with the original packet and the actual
received evidence. Use `apply=False` for preview. Existing partial
reviews, publication checks and policy writes are unchanged.

## Read-only route preview

Use matching source revisions. The resolver selects an ordinary role. Rust
compares the resulting task and role with the caller's expectations and
reports the requested effect, evidence, selected model, tier, effort and
host capability. For example, from the source root in a POSIX shell with
the trusted dispatcher on PATH, run

```sh
python -B scripts/resolve-agents-mode.py --provider codex --ordinary-native-action resolve \
  --repo-root . --task-class exploration --role analyst --host-controls explicit \
  --approved-scope-json '{"readOnly":true}' --caller-rationale 'Inspect only' --json |
  orche-native preview-route inspection exploration analyst
```

Pass one UTF-8 JSON object of at most 64 KiB. Use the same output kinds as
`preview-read-only`. The receiver requires schema 1, a resolved selection
marked verified by the resolver and an explicit read-only ceiling. It checks
the invocation's model, effort, role text and digest. If a task skill is
attached, its name and content digest must match the additional text in
the invocation. An unavailable skill must not append any text. Both `requestedModel`
and `requestedEffort` must be present. Two nulls mean the resolver selected
the default. An explicit pair must match the resolved pair exactly, including
a caller-selected compatible older model. A mismatch, unknown scope, edit
request or malformed record returns 2 without a report. The report omits
the invocation, internal prompts and rationale. The resolver must select a
generic explicit profile without agent type, inherited turns or fallback.

If the caller sets routing floors, keep the original `routingConstraints`
object from the approved scope. Pass that copy after the role with
`--expected-routing-constraints-json JSON`. Use one or both nonempty
strings `requiredModelTier` and `requiredEffort`. A missing or changed
floor fails the comparison. Without a retained copy the preview can
check the shape of reported limits only. The resolver alone owns the
policy order and may select a pair above the requested minimum.

If the caller requires a particular worker skill, pass the same
`--worker-skill-selection-json JSON` to the resolver and after the role in
the preview command. Retain the original selector independently. Its
`id`, `source` and `required: true` must match the resolved selection.
Even without an independent selector, an unavailable required skill or
conflicting local and catalog selections invalidate the resolution.
A missing optional skill remains eligible. If the selection disappeared
entirely, only the caller's independent selector can detect the omission.
This checks declared metadata only. Verify actual skill loading separately.

For a critical checkpoint, retain the original stage, artifact digest and
expected profile independently. Pass them after the role with
`--expected-checkpoint-json JSON`. This accepts one object with exactly
`checkpoint`, `artifactSha256` and `requestedProfile`. A missing checkpoint
or a changed value stops the preview even if the resolver's key agrees with
its changed digest. The worker skill check still applies when requested.
The resolver accepts at most one checkpoint and one task authorization,
each with unique JSON fields. The Rust preview checks the reported risks,
dissent and complexity against the assignment and escalation profile.
It cannot establish the truth of those inputs.
Without the original values a consistent replacement cannot be detected.
The preview never reads the artifact. Its owner must check the current
bytes and permissions again at dispatch.

The caller supplies the output kind. A recorded choice cannot prove current
permission, access to material, host availability or actual execution.
`capability-unknown` stays unknown. Never feed the report back as approval.

Set `ORCHE_TEST_DISPATCHER` to the absolute path of this trusted build.
Run `python -m pytest tests/test_native_model_version_admission.py -k preview`
for the two-profile comparison and refusal checks without a provider call.

## Publication tree walk

The walker expands one already selected root. The caller supplies verified
parsed entries, unpublished tree and blob membership, receiver-overlap tree
membership, and the budget callback. A tree removed from the unpublished
selection by receiver reachability still emits metadata for each traversed
path. Reached-tree observations count unpublished trees. The walker keeps
exact path bytes and blob modes, emits ordered observations, and rejects
cycles and overlong paths. The maximum path length bounds depth for
admitted nonempty path components; the frontier check counts
pending trees and does not double as a graph-size limit. Events do not get
retained by the walker. No new detector, Git transport, tag selection,
identity proof, admission, report, or publication decision is added.

On an approved local toolchain, build the locked test driver and compare it
against the actual Python walk loop in the chosen receiving checkout:

~~~text
cargo build --manifest-path native/operations/Cargo.toml --example tree_walk_driver --locked --offline
python -B native/operations/tests/tree_walk_parity.py --driver <test-driver> --source <receiving-check-publication-safety.py>
~~~

The driver format is only a fixture. It is not a supported runtime protocol.
The comparison checks ordered bytes, guard calls, and refusal distinctions on
synthetic graphs at both Git object-ID widths. Use a receiving source with
receiver-overlap support to compare metadata under reused paths. Python
callback substitutes record graph events but do not run policy or classify
findings. This does not qualify Git acquisition, a full scanner verdict,
hardware throughput, or runtime cutover. Future integration still needs
exact receiving-source parity and full gate measurements without bypassing
the existing owner.

## Publication tree record parser

The existing Git acquisition owner must validate the complete object's type,
framing, byte length and identity before constructing a verified payload view.
The parser performs structural decoding only: it accepts either object-ID
width and returns ordered borrowed mode, name and object-ID byte ranges.
A malformed payload does not expose entries already decoded from that payload.
Keep the verified payload alive while its entry views are in use.

Run the additional differential test with the same compiled test driver:

~~~text
python -B native/operations/tests/tree_record_parity.py --driver <test-driver> --source <receiving-check-publication-safety.py>
~~~

The receiving Python parser supplies the byte-exact order and refusal oracle.
The test also feeds borrowed records into the walker without copying their
fields. Git acquisition, ownership and publication authority remain outside
this component.

## Git object identity receiver

After framing, the candidate receiver validates the requested ID against the
repository format and hashes the complete object with its Git type and length.
It exposes an owned payload only when the content ID matches. Gitoxide provides
the Git object encoding and both hash implementations; the locked SHA-1
implementation includes collision detection. The receiver does not acquire
transport, recover a failed stream, authorize a push, or replace scanning
policy. The caller must abandon a stream after a failed read.

Run the native identity tests with the locked dependencies:

~~~text
cargo test --manifest-path native/operations/Cargo.toml --locked --offline
~~~

The fixtures cover both ID formats, all four Git object types, changed content
under the original header, wrong type, wrong format, and invalid request ID.
The framing size limits are still the existing compatibility bounds. The
real transport, large-object processing, cancellation, and standalone release
remain unqualified.

## Git batch frame decoder

The decoder consumes one response from a buffered byte stream. The acquisition
owner supplies the checked request ID and optional expected type. Compare the
header, decode the declared length, enforce the receiving transport's bounds,
and require the exact payload and final LF before returning any bytes.
Malformed or incomplete frames cannot yield a partial record. The owner
must poison the session on failures; the decoder does not resynchronize it,
spawn Git, schedule deadlines, or perform cryptographic identity verification.

Defaults mirror the current receiving reader (64 KiB header, 1 MiB structured
object, and 64 MiB blob). The receiving Python runtime also bounds decimal
conversion; the compatible setting is configurable and supplied by the parity
test. These are decoder compatibility parameters, not a new publication policy.

The same test-only driver also accepts
incrementally buffered batch frames.

~~~text
python -B native/operations/tests/git_batch_parity.py --driver <test-driver> --source <receiving-check-publication-safety.py>
~~~

The test executes the actual receiving byte-reader method against a local
in-memory stream. It does not qualify a real subprocess, cancellation,
deadline enforcement, content identity, or publication.


## Publication receiving composition

The same test driver can feed Git tree fixtures through the batch decoder,
native identity receiver, borrowed record parser, and walker in one process.
The driver binary is under the Cargo target directory's debug/examples folder.
Errors are delivered at the corresponding tree lookup, so the test observes
the exact prefix of valid coverage events followed by the refusal. A correct
frame with a malformed authenticated tree still fails structural decoding.

~~~text
python -B native/operations/tests/publication_composition_parity.py --driver <test-driver> --source <receiving-check-publication-safety.py>
~~~

Pass --git-scratch with an existing disposable workspace directory to also
compare unmodified git cat-file --batch output from file-only bare Git
repositories in both SHA-1 and SHA-256 formats. This checks empty and nested
trees and the refusal for a missing child with actual Git output. No remote,
hook, or publication operation is involved. Use the receiving Python source
being qualified, not an incidental checkout of an older scanner. The fixture
adapter executes either the legacy receiving loop or the V3 receiving loop
with the ordinary in-memory frontier; it does not qualify the compact receipt
frontier or verified progress reporting.

The Python fixture verifies both ID algorithms independently. A complete
frame with mutated content and the original header is rejected before its
tree is parsed. This is a test-only arena, not the production cache,
dispatcher, or acquisition owner. It does not qualify the subject index,
receipt, or publication path.


### Serial requests over an owned Git child

A batch session binds one input/output pair and one repository hash format.
It submits only complete validated object IDs, flushes each request, and
restores admission only after receiving the full authenticated response.
A partial pipe write or failed response makes the session unusable; the
supervisor must dispose of the corresponding child. The batch session
neither spawns children nor replaces the platform supervisor. Its inputs
must provide the existing cancellation and deadline guarantees before
production use. This does not change object size or publication policy.

To also exercise the batch session with a real Git binary, set
ORCHE_NATIVE_GIT_FIXTURES to an existing empty disposable directory, restrict
Git to the local file protocol, and run the explicit fixture:

~~~text
cargo test --manifest-path native/operations/Cargo.toml --locked --offline --test git_object_identity -- --include-ignored
~~~

The test initializes two bare repositories. Each process answers two small
reads and one blob larger than 64 MiB, followed by a missing object and a
refused retry. The fixture then closes and waits for the child. This does
not qualify process-tree cancellation or release behavior.

### Bounded-memory object staging

The buffered reader retains its compatibility ceilings. For larger input,
the receiving owner can supply a new private scratch file to the staged
reader. It streams the declared object bytes from the input buffer into
that file, using Gitoxide's type-prefixed hash. It returns the stage only
after exact framing, the final delimiter, matching object identity, and
a successful flush. An existing nonempty stage is rejected before sending
a request. Failed staging yields no verified object; the owner must ensure
exclusive access and dispose of scratch material when discarded.

A downstream consumer can take the verified stage through the read-only
handoff. The stage is rewound and exposure is bounded to the verified object
size; both an early-success callback and a premature end of input fail. Data
written by a callback remains provisional until the complete read succeeds.
The real Git fixture passes a blob larger than 64 MiB for each hash format
directly from the fixture-owned staged file through the whole-line index.
On Windows it also checks the mapped line and removal of the temporary mapping
file before reporting fixture success.

The staged reader removes the buffered payload ceiling from this receiving
path only. It does not qualify the matching stage, disk-pressure handling,
threshold warnings, production cancellation, or complete scanner coverage.

### Whole-line coordinates from staged bytes

The text consumer can index a verified stage into byte ranges for complete
lines, with the original decoded character coordinates. It uses fixed
working memory even for a single long line. A successful traversal reports
whether a NUL occurred anywhere in the input. Callers must not publish
provisional rows on an incomplete read or decide binary policy on a prefix.

The index does not run matching or apply source exemptions. The matching
owner must still evaluate each whole selected line, including an oversized
one, without unbounded heap growth or a coverage shortcut.

### Line-index timing

Use the opt-in release build to time in-memory decoding and indexing separately
from Git, disk staging, match evaluation, and the publication verdict:

~~~text
cargo run --manifest-path native/operations/Cargo.toml --locked --release --example line_index_bench
~~~

The synthetic corpus covers a long ASCII line, ordinary ASCII text, dense line
separators, and Unicode text. Compare byte and line counts and result checksums
before comparing medians on the same machine and CPU placement. This is not a
repository-scale scan or runtime performance guarantee.

On one logical core on ASUS, paired runs against 6b016b0e returned identical
row counts and all four-field span checksums. The median elapsed time averaged
across the two orders was 48.1 to 28.4 ms (long ASCII), 43.3 to 28.8 ms (ordinary
ASCII), 53.8 to 49.1 ms (dense separators), and 26.4 to 24.0 ms (Unicode).
These are observations for this corpus, not bounds.

### Windows scratch path binding

Bind a caller-verified private local directory before staging. The binding uses
the local volume identifier rather than reopening through a drive letter and
holds ordinary directory handles without delete sharing. A mapped stage borrows
the binding and accepts only a fresh single stage leaf. Holding these handles
does not establish private permissions or prevent every metadata change. The
caller still owns the trusted ancestry and must supervise worker failure.
See [Windows final path queries](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getfinalpathnamebyhandlew)
and [Rust Windows sharing options](https://doc.rust-lang.org/std/os/windows/fs/trait.OpenOptionsExt.html).

### Windows staged-worker composition fixture

Build the existing test executable with Cargo, then use its reported path:

~~~text
cargo test --manifest-path native/operations/Cargo.toml --locked --test publication_line_index --no-run
python -B native/operations/tests/windows_staging_worker.py --binary ABSOLUTE_TEST_EXE --fixture-root ABSOLUTE_DISPOSABLE_DIRECTORY
~~~

This uses the production scanner's Windows job supervisor and existing native
directory identity and private-child primitives. A locally built Rust test
maps a whole line, refuses an existing leaf without changing it, and leaves
no stage file. A separate small child emits a provisional record and exits
nonzero; both outcomes must settle, and the second is not a successful worker
result. Use only an operator-owned local fixture directory and test executable. The test leaves
empty fixture directories for disposal by the caller.

This fixture uses parent-owned test scratch. It does not claim that the production
scanner owns private scratch, consumes spooled text, or grants a publication
receipt for the mapped stage. No scanner policy or dispatcher is changed.

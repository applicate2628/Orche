# Target-local native publication

## Scope

Orche provides the following entry for an authorized publication executed on
the selected target machine:

    check-git-push-gate.py --target-local-push [--dry-run] [--expect-target PLATFORM HOSTNAME] REPOSITORY REMOTE SOURCE_OID DESTINATION_REF

REPOSITORY must be an absolute repository root; REMOTE is a configured named
remote; SOURCE_OID is a full immutable object ID; DESTINATION_REF is a full
`refs/heads/` reference. Arbitrary Git flags, shell commands, executables,
callback configuration and scan receipts are not accepted.

For a named target, supply the intended platform and hostname before dispatch.
`PLATFORM` is `win32`, `linux` or `darwin`; `HOSTNAME` uses ASCII hostname
labels without a trailing dot. The publisher compares the platform and
operating system hostname from its own process before it inspects the
repository or resolves Git. Windows hostname case is ignored; other platforms
use exact case. There is no alias expansion or environment fallback. For
example, an expectation of `win32` rejects a Linux process in Windows
Subsystem for Linux before Git. Omitting the option keeps the existing local
interface. The assertion catches accidental routing errors. A match does not
authenticate a device or authorize publication.

The entry constructs one argument vector, registers the existing command-scoped native Git pre-push callback, qualifies it locally, and executes that same vector with `shell=False`. Git remains the owner of the actual transfer and callback input. The callback still requires fresh Version 3 range and Version 4 native-object scans, current target identity and fail-closed findings. A callback failure produces a nonzero command exit. No force push or verification bypass is added.

## Internal ZIP member inspection (not admission)

A bounded source-only inspection stage can observe small immutable ordinary
ZIP archives. It records the exact container digest and size, the observed
member count, and typed direct member observations bound to their ordinal,
name digest and payload digest. The representation label UTF-8 text describes
only inspected bytes, not semantic type, origin, or binary completeness. It
uses the existing lexical classifiers without Git source or history review
allowances. The supported central-directory records are structurally counted
against the exact extent and member bound before the archive library may
materialize its roster. The stock ZIP reader sees only the verified ordinary
end, locator and central metadata regions. Immutable bytes and the held local
fixture use the same bounded read-at inspector; every underlying read is
chunked and short reads are incomplete. The parse read budget is the local
extent plus twice the central extent and the exact supported end/locator
overhead. A missing optional archive backend leaves inspection incomplete
without changing the existing Git and path scanner entry points.
The bounded verified member bytes feed the canonical incremental strict
UTF-8 logical-record framer and detector. Chunk boundaries never define match
subjects; record and completion bounds derive from the exact member byte
count. An incomplete byte stream, invalid final decode or incomplete record
framing leaves the member unresolved, without promoting partial body
findings. Deflated member input is decoded from bounded encoded chunks and
must prove exact expanded size, CRC and stream completion. Decoded member
bytes and the stock central roster remain bounded by the existing small ZIP
profile; this is not a large-archive or binary qualification.
It never extracts member paths, executes content, recurses into nested
archives, obtains credentials, contacts any receiver or emits a publication
receipt. Unsupported representations, ambiguous or incomplete membership,
integrity failure, findings and exhausted bounds cannot establish safety.
The member finding list is a bounded sample, not an occurrence inventory.

Even `completed-no-findings` is only an inspection observation: every
result has publication state `hold`. This stage has no command-line entry,
Release admission, upload, private asset retrieval or package-manager
integration. It has not qualified any actual asset or binary review.
A future authorized Release transfer needs an independently accepted
exact asset admission and a receiving contract; Git branch and tag receipts
cannot substitute for them.

### Internal Windows fixture intake

A separate internal diagnostic can inspect a preselected ordinary leaf in a
dedicated, existing private local fixture workspace. The actual fixture
producer must first settle its writer and independently pin native file
generation (volume, file identity and creation time), exact byte size and
SHA-256 digest. The existing private namespace owner holds and revalidates
the directory chain; the no-recall metadata witness and exclusive read-only
data handle bind the same immediate entry. Other object types, reparse or
recall entries, unknown identity, mismatching owner or pins, and unavailable
sharing are refused rather than redirected.

The fixture parent, metadata and data output slots own cleanup before their
native opens. The reader borrows the data handle directly, without transferring
ownership to a CRT descriptor or Python stream. The first bounded digest and
end-of-file pass verifies the producer's pins without retaining a container
copy. The live borrowed reader and observed digest go to the common internal
ZIP inspector while the native holds remain live. A second bounded same-stream
digest and end-of-file pass verifies currentness after inspection; held
identity, type, size, write time, ownership and private access control are
revalidated. Both digest passes have their own exact byte bounds and share
the same deadline as inspection. The borrowed view is invalidated before
slot closure and the observation returns only after successful settlement.
Failure or interruption cannot promote a partial or earlier observation.

This qualification is Windows-only and for a benign private fixture. It
adds no public path entry, permission, credential handling, actual Release
subject, publication or package-manager receiving authority. The ordinary
small profile is unchanged. Every observation still has publication state
`hold`.

### Fixed internal scale-calibration diagnostic (not qualified)

A separate fixed experiment can use the same held fixture owner and
canonical inspector with an internal envelope: 44,055 ordinary members,
256 MiB raw and expanded each, 8 MiB central metadata, 8 KiB per member,
80-byte encoded names, 256-byte logical record bodies, 40 records per
member and 1,500,000 total records. The remaining aggregate allowance
bounds the same framer before any record can be emitted. Actual complete
records are charged before detector selection. An excess aggregate
record leaves the archive incomplete without processing later members;
zero-record members are still possible at an exact aggregate count.
The reported count is diagnostic and partial on incomplete observations. The central byte and actual roster
bounds precede stock metadata allocation; compressed reads and the two
held digest passes retain the exact same extent and EOF requirements.
One shared 1,200-second cooperative deadline covers native intake,
inspection and final currentness. The ordinary small entry keeps its
4 MiB/2,048-member/1 MiB member/30-second profile and size-derived text
framing. Neither a caller-selected arbitrary profile nor a CLI, config,
environment, permission or publishing route is introduced.

The experiment is source-only until a one-time separately contained benign
regular-text fixture proves its actual full roster, raw and decoded bytes,
records, exact ordered member observations, resource budget, owner
currentness and settlement. The proposed test uses a separate supervised
child with an enforced whole-Job committed-memory and wall deadline,
measured final user-plus-kernel CPU and peak working-set qualification
ceilings, and a storage reserve; there is no extraction or hard CPU-time
claim. No
partial observation, smaller fixture, metadata-only measurement or numeric
extrapolation qualifies scale; a resource or containment failure leaves it
unqualified. No opaque binary, nested archive, real asset, or package
receiver is qualified by this experiment.

## Requirements and installation

Use Python 3.13 or newer and Git supporting command-scoped hooks and `git hook list -z --show-scope pre-push`. The local Linux integration was verified with Python 3.15.2 and Git 2.56.0; Git 2.52.0 did not support that query and was not qualified. This is observed compatibility, not an inferred minimum Git release. The command must fail rather than downgrade its checks on unsupported Git. If the hook inventory query cannot be verified, the refusal names the exact read-only query using the selected Git. This identifies the failed step without treating every query failure as an unsupported Git version or exposing Git diagnostics.

The universal source is `scripts/universal-hooks/scripts/`. Run the existing `scripts/sync-universal-hooks.py --sync` and `--check`, then use the normal pack installer. Do not hand-create an alternative callback or edit an installed copy instead of source. This change alone does not install or activate a runtime.

## Transport boundary

The product requirement is the same target-local Git qualification and
mandatory native pre-push callback for an authorized publication, regardless
of how the selected target is reached. The invoking platform owns its session
lifecycle and its access and authorization requirements; Orche adds no
separate session confirmation. Orche validates the intended target,
repository and exact transfer through its existing target-local checks.
Actual tool-platform permissions remain applicable and unchanged.

The current Orche client preflight implementation has a transport-dependent
refusal: `PGG-REMOTE-EXECUTION-UNBOUND` can stop a recognized remote
publication request, including the fixed publisher's entry, before dispatch.
This is a limitation of the current client rule, not evidence that the
invoking platform denied access or that target Git failed. This diagnostic change
does not remove the existing refusal or change the mandatory target checks;
the transport-neutral owner integration remains unresolved.

A working connection or read-only repository query proves access, not
approval to publish or execution of the target callback. A
[package seal](../scripts/distribution/README.md#detached-payload-seal)
checked against an independently trusted digest proves matching bytes, not
who built them or may activate them. A command name, device/account field,
previous push or successful preview does not establish the actual target
publisher's result for another invocation. Do not disguise or redirect a
denied invocation or treat the diagnostic as authorization.

For an ordinary authorized target-local preview, verify the selected host
and repository and use that installation's interpreter and gate to preview
the exact transfer:

    python -B "PATH_TO_INSTALLED_GATE" --target-local-push --dry-run --expect-target win32 TARGET-HOST "ABSOLUTE_REPOSITORY" NAMED_REMOTE FULL_SOURCE_OID refs/heads/DESTINATION_BRANCH

Use the verified interpreter for that installation in place of `python` if
needed. Use `-B` before the script for both preview and transfer. This prevents
Python from creating bytecode caches while another check is reading the same
installation. Substitute the expected target's platform and hostname, exact
repository, configured remote, full source object ID, and destination. Preview
contacts the configured receiver but does not update its refs. A successful
preview is not authorization or a retry of a refused invocation. Keep the
actual outcome of any refusal; do not retry or reroute it on the basis of
this diagnostic.

Recognizing a local publisher invocation leaves qualification to the
existing native entry and its callback; recognition does not establish an
actual result. The client's supported literal Git dry-run is a no-send
diagnostic, not a scan receipt. Even the installed publisher preview cannot
authorize a later send.
[Human review and consent](../shared/references/repository-publication-safety.md#human-publication-consent)
must cover that exact transfer; the sending Git callback must obtain its own
fresh V3 and V4 results. The receiver still enforces its branch protections.

For an existing pull request, apply the
[authorization continuity rule](../shared/references/github-pr-review-bot-protocol.md#authorization-continuity)
before asking again. Do not duplicate a request for a decision already
received for the reviewed publication: ordinary corrections covered by the
active same-PR grant remain within that scope. An unreviewed delta, changed
target, revoked consent or later no-push instruction remains subject to the
existing rules. Required human review, publication checks and receiver
approvals remain separate.

For an installed Codex hook, identify the registered runner and its actual
owner before selecting the health-check input. A retained release and the
ordinary installed Lead files can be different. Follow the existing
[retained-hook verification rule](../scripts/distribution/README.md#shared-codex-hook-file)
for the positively identified registration and linked inventory. Do not
infer a broken publisher from a check against the wrong logical root; a
successful static registration check still does not prove client trust or
the actual dispatch of a particular publication request.

### Where did this attempt stop?

- If the connection failed and the command is known not to have been
  dispatched, record that it was not dispatched. A timeout or disconnect alone
  does not establish a refusal or a change in permission. Restored connectivity
  alone establishes neither authorization nor successful execution. Continue
  through the existing authorized workflow with all applicable checks. If
  dispatch cannot be ruled out, treat the result as unconfirmed below.
- The current client transport-dependent refusal stops before dispatch:
  content check not run for that invocation; target-local pre-push callback
  not run; Git transfer not started. This is not a target scanner failure,
  evidence of disconnected access or evidence that the invoking platform
  denied access. Tool-platform permissions are not assessed by this result.
  Record the actual returned code. A separate read-only check may still report
  content findings for the same immutable inputs and policy, but neither that
  result nor a connection authorizes a send.
- `PGG-NATIVE-TARGET-MISMATCH` or `PGG-NATIVE-TARGET-UNAVAILABLE` means the
  publisher stopped locally before inspecting the repository or starting Git.
  Verify the selected target; do not infer a transfer or tool permission.
- If the target publisher ran, record the first failing step and its actual
  diagnostic (for example, the native hook inventory query or a callback
  finding). A later cleanup error does not change the first failure.
- If a send may have started and its result is lost, do not repeat it. Read
  the exact ref at the configured receiver, not the local tracking ref. If
  it points to the requested object, no further send is needed; that read
  alone does not identify who updated it. If it is absent, different or
  unreadable, record that result. Compare it with the pre-send observation
  if available. Do not infer a rollback or retry until the first operation
  is settled and the intended update is still authorized.
- Record confirmed success only with the actual successful publisher result,
  the corresponding required native checks and exact receiver readback.
  See the verification evidence below.

## Verification evidence

Unit coverage includes exact argv dispatch, malformed arguments, native qualification refusal, Git identity/PATH drift, failure propagation, old-entry compatibility and rejection of nested/decorated DIRECT_ARGV provenance. A real isolated Linux test used a synthetic sender and local bare receiver: clean content produced fresh V3/V4 receipts and the exact requested destination object; a synthetic machine-path finding stopped the callback and left the receiver unchanged. No network, model or production repository was used. Windows receiving was independently repeated on 2026-11-11 with Git 2.56.0.windows.4, both a full Python 3.15 runtime and the candidate bundled minimal Python: clean transfer produced fresh V3/V4 results and the exact requested receiver OID; a following synthetic machine-path finding was refused and left the receiver unchanged. These isolated source-entry tests do not establish that a particular connected client invocation reached the target, installed hook dispatch, deployment readiness, or eliminate all filesystem replacement races.

**Did the client run the hook?** A direct `--target-local-push` can run Git's
`pre-push` callback without a client `PreToolUse` event. Neither the callback
result, a hook registration nor a synthetic check proves client dispatch.

For one authorized invocation, match the verified `PreToolUse` event on the
selected host, profile and session to the trusted registered runner and the
process that executed it. Use the resolved interpreter and runner paths
plus launch identity, not a process ID alone. Check that invocation's first
terminal gate result: the client hook can return `deny` with exit status
zero. If any link is missing, mark client dispatch unverified. Do not change
trust or replay the operation just to collect evidence.

For a successful branch scan, use only the corresponding Git callback's
fresh V3 and V4 receipts. On refusal or cancellation, distinguish the observed
phase and first cause from the cleanup outcome. Mark missing details unknown.
Use only nonsecret evidence. Keep raw messages and local paths out of
published reports.

## Terms and Abbreviations

- OID: immutable Git object identifier.
- argv: process argument vector, not shell text.
- DIRECT_ARGV: parser-owned direct argument-vector provenance.
- V3/V4: existing range and native-object scan receipt versions.

## Local history diagnostics

Use the same repository, remote, destination and source as the standalone
range scan you are investigating:

```text
python PATH_TO_SCANNER --range origin main --range-source WORKING_REF --history-diagnostics
```

Use a local terminal; keep the JSON within the review scope. It lists the
full commit object ID for message findings and a verified blob ID plus a path
digest for each shown historical machine-path content finding, with line and
class. Different blobs at the same path and line remain distinguishable.
The report separately counts shown historical machine-path content findings
without verified blob locators. It does this without
printing the message, the matching text, local filesystem paths or the
configured remote URL. The scope binds the checked repository, source commit,
destination endpoint digest and ref, and observed destination commit (null
for a new ref). The report is local, but the existing read-only range
discovery contacts the configured receiver. It describes the range checked
at selection time, not a later remote state. `externalApiVisibility` is
`not-checked`: a public destination does not make IDs from the outgoing
range public, and asking a service about an ID discloses it to that service.

Use independently obtained evidence, or a separately authorized inspection
limited to one exact object ID and one verified public repository. Bind an
observation to the repository, object type and ID, and observation time;
verify the object length and hash from the Git object bytes. An anonymous
response establishes only that the verified endpoint served those bytes at that
time. Absence, refusal, and a response from the wrong repository leave visibility
unverified. Do not use such evidence as Git ref reachability, author attribution,
safety, review credit or grounds to remove anything from scan coverage.
A native pre-push callback
checks the actual ref updates and receiver evidence it was given. A standalone
report does not reproduce that callback or authorize a retry.
`reportComplete: false` means the report reached its display limit, not that
the listed rows are the complete set. Other finding types remain redacted;
only aggregate detector-class counts are shown. Diagnostic output is
unreviewed and counts history-file findings per path and blob. Ordinary
publication evaluation checks reviewed text per commit. Its display groups
repeated unresolved locations within the same path and blob before applying
the output limit, without changing the review decision. Neither report
authorizes a push.

**When syncing a fork:** comparing the current fork and parent trees does not
describe every version in the history proposed to the receiver. A clean diff
or an edit at the tip does not change an older commit.

In the private case record, keep origin separate from disposition. A historical
finding may carry a blob ID and path digest without a commit ID or raw path.
The digest alone does not establish the actual path or the commit. Unless an
authorized private record independently establishes the exact commit and path
binding for the finding, record origin as **unverified**.

- **Inherited, unchanged at that path:** verify the fork's relationship to
  the public parent and pin the parent ref to a commit ID. Verify the bound
  historical commit is reachable from that tip and its tree has the exact
  path and blob. A matching filename, a blob at a different path, or a public
  API response alone does not establish that origin.
- **Added or changed in the fork:** identify the fork-side change to the path
  or content. If neither attribution is established, record **unverified**.

State what each count measures: displayed findings, distinct verified blobs
and paths, or reviewed and unresolved cases. If the full population is
unknown, do not infer it from the sample. Even proven inheritance does not
mean the receiver already has the object or that the finding is harmless.
Keep unresolved findings in the ordinary confidential review; no origin label
changes scan coverage or authorizes publication.

A finding still exits with status 1; an unqualified scan exits with status 2
without a locations report. No history, hook, policy or remote ref is changed.
This JSON is for diagnosis, not a clean-scan receipt, approval, or transfer
authorization. The separate diagnostic mode does not change the ordinary
publication check or its output.

### Commissioning a private reviewed-range receipt

For one explicitly commissioned, non-sending investigation, use the **ordinary**
standalone reviewed range, not `--history-diagnostics`. Use the selected local
checkout, an existing owner-controlled local workspace outside repositories and
sync folders, the two independently observed full commit IDs, and a **new**
128-bit random request ID (32 lowercase hex digits). The workspace selects
storage; it grants no permission. No profile, environment or current-directory
fallback selects a destination.

```text
python PATH_TO_SCANNER --range REMOTE DEST_REF --range-source SOURCE_REF --private-history-receipt LOCAL_WORKSPACE CHECKOUT SOURCE_OID DEST_OID NEW_REQUEST_ID
```

Ordinary output and exit status are unchanged. The private receiver verifies a
single closed receipt under `LOCAL_WORKSPACE/.orche-private-history/NEW_REQUEST_ID.json`.
The receipt binds the repository, selected refs and receiver, observed source
and destination, current policy, exact coverage and settled reader. Rows
contain only a verified blob ID, a digest of the raw repository-relative path,
a coarse class and the final unresolved decision. The reader's recorded exit
code is an observation, not an assertion that the child exited normally.
The normal range discovery still contacts the configured receiver read-only;
no objects, requests or reports are published.

A missing or ambiguous receipt is **unavailable**, not clean or permission to
send. An existing filename alone is not a confirmed result. Do not consume
another invocation's receipt or a partial file. A local operator can reconcile the
fresh commission by invoking this supported **in-process** reader on the same
standalone scanner module, while in the commissioned checkout:

```python
result = scanner.read_private_reviewed_range(
    workspace, checkout, source_oid, destination_oid, new_request_id,
    remote=remote_name, destination=destination_ref, source=source_ref,
)
```

Do not print or forward the private result. Only a returned, validated non-null
result is a receipt. The reader opens only that existing nonce, verifies current
private ownership and the closed schema, and binds the original commission to
the local repository, source, configured remote endpoint and policy; it does
not rescan history or query the remote. The destination ID is the independent
observation supplied in the commission, not a new claim about the remote tip.
If an earlier write or its readback had an unknown effect, a later qualified
read can reconcile it. A failed read/close, stale binding or missing result
remains unknown. A collision never authorizes reusing an old request ID.

Refusal, timeout, drift, a full
display sample, any unmatched finding, an unsafe workspace, collision or
uncertain storage produces no definitive attribution. On Windows, the newly
created private file denies other handles and remains delete-pending until
write, readback and namespace settlement complete. The local owner removes the
verified receipt after use; only one outstanding receipt is kept. Inspect any
interrupted preparation separately rather than replacing it or sending it to
a synchronized folder. No account, policy, exception or authorization changes.
A receipt explains **this** range observation, never an earlier push or a native
callback that was not captured. Known redirects and unqualified filesystems
are rejected; the operator must select a workspace that is not synchronized.

### Preparing a complete private history-review case

The finding display and the reviewed-range receipt above are diagnostic
views, not complete review assignments. In particular, the 32-row display
limit is not the scope of a complete capture. For one explicitly commissioned
owner-private case, the standalone scanner supports the in-process
`prepare_private_history_capture` boundary. It uses the existing complete
capture and requires the explicit checkout, local private workspace,
independently observed source and destination commit IDs, selected refs and
a fresh request ID. It does not run a reviewer.

The preparation returns review material only to the in-process private owner.
By default the existing private namespace retains a bounded identity witness,
not the captured contents or a copy of the findings. A witness for a complete capture
requires qualified selection and coverage, settled resources, matching
repository, range and receiver bindings, and successful private storage
readback. Unsupported, incomplete or unavailable evidence is not a complete
case. The capture remains subject to its existing resource bounds.

The owner can reconcile the existing request and the independently retained
material through `read_private_history_capture`. It checks the identity of
the supplied complete material against the private witness, rechecks the
local binding and independently observes the configured receiver endpoint
and exact destination ref with a bounded read-only query. That observation
must match the expected destination and the witness. No history traversal
or object transfer is repeated. A match describes the observed state only;
any inability to verify it leaves reconciliation unavailable. It does not
establish future currentness.
Keep the material and witness private; do not print either or copy them into
a repository or synchronized folder. A previously saved packet without its
own verified witness is unverified material, not a receipted capture.

A complete witness describes the observed capture identity and scope only.
Material availability must be verified separately. It does not establish
authorship, upstream origin, safety, a reviewer disposition, or authority to
publish. Resolve remaining cases through the existing confidential independent
review. Only the actual review received by its authorized owner can support
a scoped disposition. Ordinary publication coverage, currentness, consent
and receiver checks remain unchanged.

### Retaining a newly commissioned original

An explicitly commissioned **new** owner-local case may opt in to durable
original custody with the existing in-process preparation:

`scanner.prepare_private_history_capture(..., durable_custody=True)`.

Select the same qualified, owner-controlled local workspace outside repositories
and synchronization. The existing compact, non-authorizing witness remains
`LOCAL_WORKSPACE/.orche-private-history/REQUEST_ID.json` in the unchanged
version-1 format and size bound. A distinct `REQUEST_ID.original.json` in that
same protected one-request namespace holds the original material, bound to
the exact witness bytes. It is privately created, has a separate 160 MiB
wire-size bound, and is not a report, witness, reviewed-range receipt or
review result. Only the complete verified pair after native owner settlement
counts as a durable original. The ordinary witness-only reader never opens
or discloses the companion. Do not sync, publish, print or export either file.

If the original process is lost, the trusted in-process owner may call
`scanner.recover_private_history_custody` with the same workspace, checkout,
source and destination commit IDs, request ID and selected remote/ref
arguments. A returned `PrivateReviewCustody` holds the original in memory;
`None` is unavailable. The owner verifies the exact original packet and
blob bytes, witness binding, private storage, actual receiver and current
repository and policy through the existing reconciliation path. It does not
traverse history or reconstruct material. A witness-only, partial, changed
or unavailable pair cannot recover a durable original. Preserve an uncertain
case for reconciliation; do not overwrite it or recapture in its slot.

### Previewing a private review without applying it

Use the standalone scanner from a trusted installation. The trusted
receiving owner keeps one `PrivateReviewCustody()` in memory per request.
Pass it as `custody` to `preview_private_history_review` with the same
commission arguments as `prepare_private_history_capture`. If preparation
already succeeded, initialize custody with `material=prepared["material"]`.
The owner supplies `receive(material)`. It must return the original
review bytes, actual receiving reference and artifact reference as a
tuple. Only use a reviewer authorized for that private content. Never
load a callback from the selected checkout or fabricate a receipt.

A fresh case keeps its material in custody before the first reconciliation.
The scanner verifies the original witness and observes the receiver before
and after review. Supply the same custody to retry an interrupted check.
The owner should return an existing exact review when available. A new
callback invocation need not repeat reviewer work. A lost process cannot
reconstruct material from a witness. For a separately commissioned durable
case, use the recovered custody and `durable_custody=True` in the preview;
the original is revalidated before and after the callback. Durable original
custody retains no independent reviewer result or receiving authority. A
recovered original is not proof that no reviewer request was submitted. The
receiving owner must reconcile any prior uncertain submission or receipt
before invoking a reviewer; do not use recovery to repeat an unknown effect.
After an uncertain write, inspect the original case separately. Do not clear
the slot or recapture to retry.

The optional [source callback](../scripts/maintenance/private_review.py)
binds a prequalified native dispatcher, a trusted in-process session
and an independent receiving owner before the first send. This is a
source fixture boundary. It installs no provider and changes no hook.
The session must enforce local-only execution, bounded context, deadline,
cancellation and no content logging. Its admission check covers each
half-open occurrence interval and the whole packet before receiving.
The recipient verifies the exact assembled bytes and supplies both
references. The callback cannot mint references or apply a decision.

Keep the same callback and custody together. A refusal before sending
the next window preserves the verified prefix. A timeout, interruption
during submission or uncertain receipt requires reconciliation outside
this callback. Never rebind to clear that uncertainty. A completed callback
may return its exact review only to the same capture. Scanner reconciliation
and policy preview still run. Windows coverage uses a synthetic session
and synthetic receiving references with real assembly and policy checks.
Do not send live history until those independent owners are qualified.

For an independently admitted managed assembly, Root may bind the separate
`managed_review_receiver` callback before the attempt is claimed. The actual
capture owner selects the frozen `capture_sha256` using
`managed_review_capture_sha256` for the original scanner material, and the
same exact complete original request. The callback never launches or claims
an attempt. It reads one actual settled owner record in a separately admitted
read context, passes the exact compact native bytes to the independent receiver,
and requires its actual references. Keep one callback and custody together for
the commissioned attempt; uncertain readback or receiving requires owner
reconciliation, not a new claim or callback. The scanner preview is unchanged.

The display cap does not limit binary inspection. Binary objects with no
detected finding are outside the text packet. A binary finding stops the
private handoff with stage `binary-finding`. Other unavailable stages
distinguish commission, slot, capture, coverage, material, currentness,
witness, review and preview failures without exposing private bytes.
A complete result needs one verdict per occurrence. The trusted policy
owner still rejects invalid inputs and cannot promote an all-rejected set.
Only `preview` with `effect=not-applied` reports counts. Nothing here
authorizes publication or changes the ordinary scanner's display limit.

## Large full-history checks

New native branches may require a conservative full-history scan. Blob identity is verified during acquisition. Large blobs are read in bounded chunks, and the private staged bytes used for classification must match the verified object. Each path keeps its own classification and review context; the scanner does not retain all raw blob payloads in memory. Every selected object still receives the existing coverage and cleanup checks.

For an explicitly initiated full-history run, set `ORCHE_PUBLICATION_SCAN_SECONDS` before launching the gate process, for that invocation only (for example, `900`). Do not mutate it inside an already-loaded gate process. Canonical decimal integers from `240` to `3600` are accepted; absent means `240`. Invalid values fail closed. Git object reads use this same deadline. A shorter explicit reader deadline still takes precedence; a reader without a scan owner retains its short fallback. The supervising gate permits 60 additional seconds for settlement. Do not persist this as a live client setting. The budget never supplies scan credit, changes graph selection, suppresses findings or skips currentness checks. Both fresh V3 and V4 evidence remain mandatory before Git transfers.

## What the scanner limits protect

`PS-MSG-LIMIT` denotes a resource refusal, not specifically a long commit
message. A category describes which boundary stopped that run; a refusal
without a category does not establish the cause. No partial scan qualifies
publication, and display truncation of findings is not permission to continue.

| Resource | Categories | Why the boundary exists |
| --- | --- | --- |
| Git subprocess input and selection output | `selection-bytes`, `bytes`, `count` | Bound revision input, framed output and the in-memory selection or union. Fixed-width object IDs tie the output byte envelope to its row budget; malformed output still must not grow the buffer. |
| Remote advertisement | `destination-ref`, `remote-ref-count` | Bound individual names and accumulated ref records before using the advertisement as evidence. |
| Individual non-blob objects | `commit-bytes`, `tree-bytes`, `tag-bytes` | Bound acquisition that still requires an individual in-memory object. |
| Blob acquisition | In-memory or private staged storage | Crossing the in-memory blob threshold selects bounded staged I/O instead of a size-only refusal. Full Git framing and identity are required, and the held staged bytes are verified before classification. Storage or verification failure leaves the scan incomplete. |
| Text processing | `message` | Bound individual commit-message decoding. An admitted object is checked without an independent line-size refusal. Whole subjects outside the native batching unit use the complete local detector; an actual native matcher failure remains incomplete. Each path still receives its own detector and review context. Object, framing, coverage, and scan lifecycle requirements remain in force. |
| Tree traversal | tree-frontier | Bound simultaneously pending paths. Cache capacity evicts entries, not evidence; a repeated tree at a different path keeps its own path evidence. |
| Paths and scanned blobs | path-bytes, blob-count | Bound an individual expanded path and the current unique blob inventory. Exact coverage rows and distinct path/blob pairs do not have a cardinality ceiling. |

Historical coverage and path ownership are indexed in scan-owned temporary SQLite
storage rather than retained in Python collections. The index streams exact
ordered rows to the existing receipt digest and closes before a receipt is
emitted. Temporary storage errors mean incomplete coverage, not a finding.
Tree payload retention is a bounded eviction cache, not admission policy. A
cache miss reloads and verifies the Git object's identity. The single scan
deadline still bounds elapsed work. When the bounded Git selection owner
observes a timeout at the output, input-completion or direct-child exit phase,
its refusal now records that phase and the separately observed owned child and
input settlement results. Unconfirmed settlement is not evidence that a
process remains running; confirmed settlement is not scan completion. A
generic deadline from another owner still does not identify the phase or
establish the selection child's settlement.

A `PGG-SCAN-IDENTITY-DRIFT` during the native range scan concerns the gate's
own scanner files, containing directories or interpreter, not necessarily a
changed Git ref. New post-child refusals report the failed comparison, or an
unavailable observation, without paths or scanner output. `child=settled`
and its exit code describe only that supervised child; even exit zero is
not a clean scan receipt or authority to push. An older refusal without
these details does not identify which comparison failed or the child's exit.

These are distinct resource concerns, not proof that every current numeric
default is appropriate for supported repositories. Before changing a default,
identify the rejecting category, measure normal and worst-case work on a
representative fixture, and show that the replacement preserves bounded work
and complete coverage. A qualified receiver may exclude only history it has
proved belongs to that same transfer; a local branch name or tracking ref
never substitutes for that evidence.

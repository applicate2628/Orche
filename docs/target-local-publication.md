# Target-local native publication

## Scope

Orche provides `check-git-push-gate.py --target-local-push REPOSITORY REMOTE SOURCE_OID DESTINATION_REF` for an already admitted local execution context. REPOSITORY must be an absolute repository root; REMOTE is a configured named remote; SOURCE_OID is a full immutable object ID; DESTINATION_REF is a full `refs/heads/` reference. Arbitrary Git flags, shell commands, executables, callback configuration and scan receipts are not accepted.

The entry constructs one argument vector, registers the existing command-scoped native Git pre-push callback, qualifies it locally, and executes that same vector with `shell=False`. Git remains the owner of the actual transfer and callback input. The callback still requires fresh Version 3 range and Version 4 native-object scans, current target identity and fail-closed findings. A callback failure produces a nonzero command exit. No force push or verification bypass is added.

## Requirements and installation

Use Python 3.13 or newer and Git supporting command-scoped hooks and `git hook list -z --show-scope pre-push`. The local Linux integration was verified with Python 3.15.2 and Git 2.56.0; Git 2.52.0 did not support that query and was not qualified. This is observed compatibility, not an inferred minimum Git release. The command must fail rather than downgrade its checks on unsupported Git. If the hook inventory query cannot be verified, the refusal names the exact read-only query using the selected Git. This identifies the failed step without treating every query failure as an unsupported Git version or exposing Git diagnostics.

The universal source is `scripts/universal-hooks/scripts/`. Run the existing `scripts/sync-universal-hooks.py --sync` and `--check`, then use the normal pack installer. Do not hand-create an alternative callback or edit an installed copy instead of source. This change alone does not install or activate a runtime.

## Transport boundary

Desktop Commander can provide access to the machine that runs an admitted,
installed target-owned publisher. Its interpreter, repository, Git and native
callback run on that verified target. This is not generic remote-shell send
admission: `PGG-REMOTE-EXECUTION-UNBOUND` remains in force. A wrapper name, device
or account field, or caller-supplied token does not qualify the target or grant
permission. Do not disguise a denied generic push as the installed entry.

A permitted target read does not establish send admission. The
separately qualified Commander preview is one literal `git push --dry-run`
to a named remote, with an explicit known shell and no other operation. Target
reads and this preview supply neither native V3/V4 publication receipts nor
permission to send.

If the hook actually emits `PGG-REMOTE-EXECUTION-UNBOUND`, the publication
preflight refused this invocation before invoking Git. Nothing was sent. This
can also be a refusal of an unqualified preview; it is not evidence that a send
was attempted, the connection failed, or Git returned an error. Keep the
original tool identity and do not retry this invocation through the unbound
carrier.

First verify the actual target host, session, repository, installed interpreter
and gate. Use the admitted receiver, full source object ID and destination ref.
If the publisher and required approval are already verified, use the publisher
directly; no failed generic push is a prerequisite. If a required fact cannot
be verified, report that first missing fact and stop. Otherwise preview the
exact transfer:

    python -B "PATH_TO_INSTALLED_GATE" --target-local-push --dry-run "ABSOLUTE_REPOSITORY" NAMED_REMOTE FULL_SOURCE_OID refs/heads/DESTINATION_BRANCH

Use the verified interpreter for that installation in place of `python` if
needed. Use `-B` before the script for both preview and transfer. This prevents
Python from creating bytecode caches while another check is reading the same
installation. Substitute the exact repository, configured remote, full source object
ID, and destination. The native preview contacts the configured receiver but
does not update its refs or authorize a send. An authorized send requires fresh
V3/V4 receipts from its own native callback and exact destination-ref readback.
Commander access does not require a separate manual or physical terminal once
the target-owned route is qualified. A connection alone is not that qualification.
Do not retry the refused invocation or switch tools to bypass it.

| Report | Observed evidence |
| --- | --- |
| Not attempted | No send or preview was submitted. Target reads or missing admission alone do not show that a refusal occurred. |
| Preview-only | The observed result belongs to a no-send preview, not a transfer. Report a preview failure as such. |
| Actually refused | An attempted operation emitted a refusal. Report the exact code and phase, not an inferred connection or Git failure. |
| Sent and verified | The authorized send used the required callback proofs, completed successfully, and readback found the exact source object at the destination ref. |

## Verification evidence

Unit coverage includes exact argv dispatch, malformed arguments, native qualification refusal, Git identity/PATH drift, failure propagation, old-entry compatibility and rejection of nested/decorated DIRECT_ARGV provenance. A real isolated Linux test used a synthetic sender and local bare receiver: clean content produced fresh V3/V4 receipts and the exact requested destination object; a synthetic machine-path finding stopped the callback and left the receiver unchanged. No network, model or production repository was used. Windows receiving was independently repeated on 2026-11-11 with Git 2.56.0.windows.4, both a full Python 3.15 runtime and the candidate bundled minimal Python: clean transfer produced fresh V3/V4 results and the exact requested receiver OID; a following synthetic machine-path finding was refused and left the receiver unchanged. These isolated source-entry tests do not establish remote-carrier admission, installed hook dispatch, deployment readiness, or eliminate all filesystem replacement races.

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

A finding still exits with status 1; an unqualified scan exits with status 2
without a locations report. No history, hook, policy or remote ref is changed.
This JSON is for diagnosis, not a clean-scan receipt, approval, or transfer
authorization. The separate diagnostic mode does not change the ordinary
publication check or its output.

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
deadline still bounds elapsed work and its generic refusal does not identify
which phase used the time.

These are distinct resource concerns, not proof that every current numeric
default is appropriate for supported repositories. Before changing a default,
identify the rejecting category, measure normal and worst-case work on a
representative fixture, and show that the replacement preserves bounded work
and complete coverage. A qualified receiver may exclude only history it has
proved belongs to that same transfer; a local branch name or tracking ref
never substitutes for that evidence.

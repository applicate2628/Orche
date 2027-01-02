# Native resident host: placement and initial delivery boundary

Status: accepted placement and initial distribution contract. No resident
host implementation, installation, activation, or protected operation is accepted
by this decision.

## Ownership decision

Use a dedicated `native/resident-host/` package for the ordinary local interactive
resident host. It is not the optional `native/desktop/` read-only viewer, the pure
`native/windows-entry/` value library, the fixed `native/operations/` dispatcher,
or the publication matcher. Maintain the [GUI-independent functional boundary](native-operations-rust-project.md#gui-independent-functional-boundary):
presentation does not confer authority. Do not introduce a generic runner,
listener, background service, credential broker, new protected route, or
competing lifecycle/settlement owner.

The [existing resident controller contract](../scripts/process_supervision/managed_review_controller.py)
already requires an independently authenticated owner and a genuine selected
resource, admitted local session, current operator verification, and durable
settlement. The resident host must satisfy that contract using the actual
platform and existing distribution and custody owners. A fabricated owner,
inert package, receipt, prior session, test fixture, or write acknowledgement
cannot satisfy it.

## Windows desktop consent decision

For the eventual qualified ordinary Windows desktop host, use Microsoft's
documented
[IUserConsentVerifierInterop desktop interoperability API](https://learn.microsoft.com/en-us/windows/win32/api/userconsentverifierinterop/nf-userconsentverifierinterop-iuserconsentverifierinterop-requestverificationforwindowasync).
It targets an active application window; its documented minimum Windows build
is 22000. This is the desktop interop, not the UWP-only request path. Follow the
[official WinRT desktop UI ownership contract](https://learn.microsoft.com/en-us/windows/apps/develop/ui/display-ui-objects).
The official result confirms the currently logged-on user's device verification;
it does not establish the project's owner, deployment authority, a release
grant, or a reusable credential. Availability and API success are not successful
user verification. Use the official
[verification result](https://learn.microsoft.com/en-us/uwp/api/windows.security.credentials.ui.userconsentverificationresult?view=winrt-26100)
and
[availability](https://learn.microsoft.com/en-us/uwp/api/windows.security.credentials.ui.userconsentverifieravailability?view=winrt-26100)
contracts. All unavailable, non-verified, canceled or uncertain outcomes leave
protected admission unchanged. Never capture or retain credential material.
Do not force a change in package format, privilege, Windows policy or the
ordinary CLI on the strength of this API choice. Actual platform support and
ordinary deployment must be qualified independently.

## Ordinary lifetime source entry

The default lifecycle build of orche-resident-host.exe has only one admitted
invocation is the sole literal argument run. The real supervising parent
owns the process and its lifetime-only standard-input pipe. The entry
requires an inherited pipe, not a console or ordinary file. Holding the
pipe keeps the local process alive; EOF is ordinary shutdown. Incoming
payload is refused without accepting a command or echoing data. Unavailable
or failed lifetime observation, unsupported platform or invocation, and
non-pipe input refuse. The entry does not start another process or accept
network/IPC requests. It has no consent, credential, or protected work path.

Fixed resident-host-lifecycle-v1 diagnostics only report the local
lifetime observation, including protected-unavailable; they do not attest
owner identity, readiness, or settlement. The actual supervising owner
observes cancellation or completion using its own process handle and waits
for the terminal outcome. Neither a pipe nor a successful exit is an
authority source. The first isolated native qualification uses only
benign child processes controlled by the test owner, never a real
interactive session or protected operation.

## Optional foreground observation source phase

The later **operator-observation** Cargo feature adds a distinct source-build
variant of the same resident executable. The feature is disabled by default.
The default `run` entry and its inherited lifetime-only pipe remain unchanged;
the optional Windows build recognizes a separate sole literal
`run-interactive` entry. It requires the same inherited pipe and an ordinary
local active console session. It creates its own foreground window, not a
detached credential dialog or a request channel. Closing that window or the
owner's lifetime pipe discards the local observation and requests cancellation
of any outstanding operation. This does not attest cancellation completion
inside Windows. Input bytes remain refused; the exit code describes lifetime,
never consent.

The fixed observation-button notification in this window is the only path
that can begin the WinRT desktop request. The host matches the notification's
control identifier and child window handle. The notification can come from
ordinary pointer, keyboard or accessibility interaction; matching it does not
independently authenticate the input origin or establish a physical human
gesture. There is no internal automatic prompt, retry or second request.
The host uses the official Windows Rust bindings for the documented desktop
interoperability API. Its checks of the local session, window owner and active
application window at request and result are point-in-time observations.
The message loop also observes window/session availability and session-change
notifications; observed context loss invalidates or discards the result. These
checks do not independently prove continuous foreground or session identity.
Only the official verified result in a still-current context displays a
positive **observation**; non-verified, stale or uncertain results remain
canceled, unavailable or failed. This does not establish an independently
authenticated operator, local session authority or deployment owner.
No external caller configures the message, no credential is captured, and the
result is only a visible in-process status: it is not serialized into
diagnostics, emitted as a token, persisted, or used to authorize or start any
operation. The optional foreground observation has no managed review owner or
protected route.

This source variant deliberately has no installation or package-selection
route. The original schema-11 component is only the noninteractive lifecycle
asset, and its existing build qualification does not apply to a changed
manifest, lockfile, source tree or feature-enabled build. A separately
qualified future distribution must identify this variant, its exact new
inputs, dependency notices, interactive owner and observed native behavior.
The normal distribution verifier and activation remain unchanged. Separate
native acceptance uses an expressly authorized ordinary interactive test
session, including successful and canceled verification, unavailable platform,
device/policy refusal, lifetime loss and window/session changes. Compile and
non-UI state/refusal tests are source evidence only, not native verification
or authorization.

## Initial component: ordinary inert build qualification

Own one coherent slice in the new native package and the existing
`scripts/distribution/` build and verification owner. The first component may
observe and report its own ordinary local lifecycle and diagnostic outcome
only. It cannot request consent, launch a protected operation, execute a
caller-selected program, or accept an authority-bearing request. No independent
authority or real host deployment is implied by a successful benign lifecycle
observation. Do not create an unused diagnostic wrapper or simulated owner.

The current bundle verifier admits only specified schema versions and exact
field sets; current `nativeOperations` is a fixed, independently qualified
dispatcher asset, with separate retention and development rules. A resident host
is not that dispatcher, a matcher, or a native journal. Do not add its files to
an existing asset set or relax the exact manifest member check.

## Distribution-owner decision: bundle schema 11

Reserve bundle schema version **11** for the first resident-host package. It is
a Windows x64 development package for inert retention only, not an installed or
launchable host. Ordinary installation and launch always reject this schema. Only the trusted
data receiver may interpret it, with an independently selected candidate ID,
complete payload-seal digest and build-record digest supplied by that actor.
A release label or a record from the candidate itself never establishes
qualification.

**Manifest.** Version 11 has the exact base version-3 fields, plus a required
`residentHost` object with exactly one member, `buildRecordSha256`.
`release` is `development`, `target` is `windows-x64`, and the bundled
interpreter is `python/python.exe`. Existing runtime evidence remains required.
The digest is the lowercase 64-hex SHA-256 of the complete externally qualified
build-record bytes. A missing, null or empty component is not version 11:
without it, the producer keeps the previous exact manifest. Existing versions
3, 4, 6, 7, 9 and 10 do not gain a new field. This first shape cannot be
combined with a matcher, native operations, native journal or copy adapter.

**Members.** The component occupies `native/resident-host/` in the bundle.
That directory contains exactly three direct ordinary files, with no
additional entries:

- `orche-resident-host.exe`: the fixed ordinary Windows x64 executable;
- `RESIDENT-HOST-NOTICES.txt`: the complete notices for that actual build;
- `resident-host-build.json`: the build record named by the independent pin.

The record uses the existing bounded native-build-record encoding: canonical
sorted, compact UTF-8 JSON and one LF, at most 4,096 bytes, with the exact
keys below. It contains no paths, argument vectors, session identifiers,
credentials, links to fetch, or authority claims.

| Key | Required value |
| --- | --- |
| `schemaVersion` | Integer `1` (the component record, not the bundle version) |
| `target`, `profile`, `feature` | `windows-x64`, `release`, `resident-host-lifecycle` |
| `nativeSourceSha256` | Existing distributor's canonical ordinary Cargo-input inventory for the exact committed `native/resident-host/` crate |
| `cargoLockSha256` | Raw SHA-256 of that crate's `Cargo.lock` |
| `executableSha256`, `noticesSha256` | Raw SHA-256 of the two named files |

The source inventory includes the crate manifest, lockfile and full `src/`
tree, including `src/main.rs`. The native build qualifier must establish the
actual locked compiler inputs; it must not omit a build script, workspace/path
dependency, or generated source from the evidence. If this inventory cannot
represent the selected build, it is not qualified under this initial contract.

**Preparation and receipt.** The external build qualifier supplies the pinned
record and verifies the actual target, inputs, executable and notices. The
distribution implementation must consume that pin and check exact membership,
ordinary file identity, the existing Windows x64 executable-format check, and
all recorded digests. Use the publisher's exact source commit and the
`resident_host_build_sha256` candidate-input pin; preserve the existing
complete candidate identity and detached payload seal. A retained copy must
preserve the original candidate inputs and exact component bytes. Verification
does not run the executable. A caller-controlled digest, an internally
consistent test fixture, or an observed child exit is not an independent
build qualification.

Absent or mismatched qualification, an unknown field or extra/missing
component member refuses preparation before creating candidate-store or bundle
output. Recheck the copied bytes before reporting successful retention. On
interruption Orche neither selects nor starts a partial copy. Earlier manifest
versions keep their accepted behavior and bytes unchanged. No installer,
activation, protected selection or host-start route is added by this schema.
Reconfirm the schema allocation against the current base before publication.

Work items have one owner per lifetime. For the first real product slice,
qualify the actual build and verification consumer with complete accepted
ordinary artifact identity, absence, exact input/member checks, isolated benign
ordinary lifecycle and settled cancellation, and unchanged existing bundle
behavior. Source tests alone are not native effect acceptance. Do not display
UI on the operator's desktop or start Windows Hello during this qualification.
The later authenticated resident host, actual platform consent, and independent
E/D result custody have their separate native acceptance. Use only the ordinary
guarded publication and installation route after applicable review. The deny-only
route registry, existing fixed native assets, and all protected admission checks
remain unchanged.

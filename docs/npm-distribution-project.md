# Orche distribution: bundled Python and thin delivery channels

Status: channel design for the standalone Orche installer. Optional software
development kit (SDK) execution and its qualification belong to
[pull request #19](https://github.com/applicate2628/Orchestrarium/pull/19).
This PR does not publish an npm package, an internet bootstrap, a signed release,
or a supported-platform declaration.

## One operation owner, staged implementation

The [current product plan](https://github.com/applicate2628/Orchestrarium/blob/debdf7b9cf8f0078b62dd5d40f45318655572677/docs/orchestrarium-2.0-plan.md#current-delivery-order-and-completed-work) starts from the
[tagged pre-SDK baseline](https://github.com/applicate2628/Orchestrarium/tree/baseline-pre-sdk-2026-11-23).
The selected independent Rust scanner release in
[pull request #21](https://github.com/applicate2628/Orchestrarium/pull/21) precedes
SDK delivery. SDK qualification can run in parallel. Qualification of the
standalone installer payload and its delivery channels proceeds independently
unless a concrete dependency is demonstrated.

The canonical Python installer owns selection, installation, updates, receipts,
hook registration, preservation, rollback and uninstall. npm, PowerShell and POSIX
shell are thin acquisition/dispatch channels. They must not reproduce these
decisions or invent another policy, inventory, ledger or recovery owner.
Later migration covers qualified operations one at a time. Each explicit Rust
cutover atomically replaces its Python operation. At every stage, the selected
implementation is the operation's sole writer.

The product name is **Orche**. The planned public command is `orche`; registry
package names, publisher ownership and any compatibility alias require release-time
verification. Select the next release from the repository's established version
history and retain the tagged pre-SDK boundary as the baseline.

## Common payload and launch contract

Every channel delivers the same versioned, platform-specific release:
- A minimal, qualified standalone CPython 3.15 runtime with its standard
  library. Freeze interpreter source, exact version and digest per target.
- The common installer, selected-client resources, schemas, validators and other
  dynamically loaded files required by that release.
- A bundle-relative manifest and thin entrypoint. Resolve executable and resource
  paths relative to the installed bundle, never to a developer machine, current
  working directory, ambient PATH or a system Python installation.

The base launcher is installer-only. The [provider installation boundary in PR19](https://github.com/applicate2628/Orchestrarium/blob/c444277e0faa4f3875adc7c11252f29064ecf092/docs/sdk-execution.md#provider-installation-boundary)
requires a separate, optional provider environment using official installation.
Qualify the complete dependency closure of each admitted SDK route there, with
hashes, licenses and provenance. Retain any vendor CLI and runtime required by
that route in its supported installation; the base bundle does not repackage them.

The [local distribution guide](../scripts/distribution/README.md) describes
`scripts/distribution/build.py` for assembly and `scripts/distribution/launch.py`
for bundle-relative launch and retention. The client-selection entry delegates to
the existing installer.

Internal payload paths are relative. Where a host hook schema requires absolute
paths, derive them from the admitted retained installation at registration time;
never ship workstation paths. Qualify quoting, Unicode, spaces and exact argument
boundaries independently on each supported host.

Selected clients receive independent ordinary copies of their owned payload.
Do not recreate shared skill links, junctions or peer-owned copies. Legacy link
conversion is explicit, selected-client-only and preserves the referent.
Updating or removing one client must not mutate the unselected peer.

## Acquisition and authenticity

All channels must:
1. Resolve an explicitly selected release and supported target from the official
   release origin. Unknown targets fail before changing installed state.
2. Authenticate the release manifest and verify every payload digest before
   executing its interpreter or entrypoint. A checksum beside an untrusted payload
   is not independent publisher authentication. Signing trust, key rotation and
   publisher ownership remain release gates; this plan provisions no keys.
3. Bound download size, extraction size/count and time. Reject traversal, absolute
   archive members, conflicting entries and escaping links/reparse points.
   Do not treat local quiescent-tree checks as a hostile-archive extractor.
4. Use exclusively owned staging, preserve the last working release on failure,
   and never execute a partial or mixed-version payload.
5. Forward exact arguments and exit status to the same operation owner.
   No automatic elevation, execution-policy changes, certificate bypass or
   provider activation is permitted.

The existing standalone bundle uses PowerShell on Windows and a thin POSIX entry
on Linux and macOS. The requested `irm` convenience is an acquisition surface,
not a trust mechanism. Instructions must not require blindly executing
unverified downloaded code.

### Planned native Windows entry

A future official Windows release should provide one signed, bundle-relative
native executable for first-time retention and subsequent ordinary global,
local and project pack operations, without a shell-based public entry dependency.
It is a distribution entry, not a second installer or policy owner: the existing
builder owns assembly and the current launcher and installer own retention,
selection, transactions and rollback.
The PowerShell compatibility entry and other platforms remain unchanged.

The release owner supplies the independently qualified final signed executable
as an immutable, target-specific assembly input. The prepared candidate's
detached payload seal covers that file; retained assembly must preserve the
exact qualified bytes and their identity, not rebuild or re-sign them.
The authenticated release record also binds the exact source, target, candidate,
signed member, complete detached seal and archive. A valid executable signature
alone does not authenticate its neighboring runtime or resources. Authenticate
the complete release before executing bundled code, and preserve existing
ownership and retained-state checks on subsequent use.

This is a design requirement, not a current installation route. A trusted
publisher and approved signing workflow, exact final release artifact and
independent clean Windows acceptance are prerequisites; their availability and
qualification are not established here. No automatic elevation, change to OS
policy or trust, alternative authorization or fallback around a refusal is
permitted. Current installed releases are not modified by this plan.

### Declarative Windows Installer data recipe

The distribution source owner can render a deterministic WiX (Windows
Installer XML) v5-or-newer recipe using
`scripts/distribution/wix_data_recipe.py` and an exact controlled prepared
candidate. It consumes independently selected source, target, release,
candidate ID, complete detached seal and MSI product-version pins. The
product version is supplied by release metadata, not guessed from a
development label. The authoring API emits XML and its exact candidate/profile
identity only. It has no public command, tool installation or package build.

The source-only release artifact owner in `scripts/distribution/release_manifest.py`
can create a canonical record from the independently verified recipe, selected Git
tag, complete detached seal bytes and independently observed MSI metadata. It binds
the exact source, candidate and target, fixed target-specific asset names, sizes
and SHA-256 values, MSI product and package codes, version and architecture.
The receiver checks the independently authenticated manifest digest and exact
source/tag/target, and checks the detached seal digest and size before decoding
its existing ordinary member inventory. The actual MSI observations must match.
Authentication of the manifest and its release provenance, actual MSI table and
payload qualification, and complete retained-tree verification remain with their
existing owners. This data record cannot authenticate itself, acquire a release,
grant deployment authority or start the installer.

For official GitHub release verification, the source-only data consumer
`scripts/distribution/github_release_binding.py` checks the settled qualified
`gh release verify` JSON result against independently selected repository, tag,
tag-ref object, peeled source commit, candidate, target and manifest digest.
The manifest is named orche-<target>.release-manifest.json; each selected
manifest, MSI and detached-seal name and digest must be present uniquely in
the verified release statement. The tag ref and peeled source must already be
qualified independently: an annotated tag need not be the commit object.
The existing manifest verifier checks the actual artifact observations.
This consumer reads the verified result projection, not unverified bundle
claims. It does not invoke GitHub CLI, authenticate the caller, acquire
artifacts or grant deployment authority. The official tool version, protected
execution and publisher/release qualification remain separate prerequisites.
The observed format is described by [GitHub CLI release verify](https://cli.github.com/manual/gh_release_verify)
and its [release verifier source](https://github.com/cli/cli/blob/v2.108.0/pkg/cmd/release/verify/verify.go).

The recipe uses the standard 64-bit Program Files directory and a single
fixed `Orche/releases/<candidate-id>` leaf, per-machine scope, independent
product/component identities per candidate, no major-upgrade strategy, and
embedded cabinets. It declares each sealed ordinary file or empty directory
explicitly, with one named **build-time** payload binding. No harvesting,
custom actions, services, tasks, shortcuts, ACL rows, user-selected destination
properties or execution of bundle members are authored. This is one possible
standard data-delivery implementation of the existing distribution owner, not
an alternate public installer or activation route.

Windows Installer can install into occupied paths and perform maintenance;
neither XML nor a matching digest provides a no-replace primitive or grants
deployment authority. Before any real delivery, a separately authenticated,
preauthorized managed Windows deployment actor must own a protected fixed
release root, serialize ownership of the definite fresh candidate leaf, establish
that the candidate ProductCode has no existing product registration or prior
installation custody, refuse occupied/uncertain/foreign ownership even with
equal bytes, and admit the exact source/profile/CID/seal plus authentic final
MSI and its embedded cabinet. An absent directory alone does not establish a
fresh MSI product; never use a registered product as a first-time delivery.
The package producer must use exactly one absolute verified bundle directory
with a trailing separator for the named build-time `OrchePayload` bind input,
verify the compiler architecture and final MSI tables against the recipe,
and reject additional files, transforms, extra actions or path overrides.
A successful installation return alone is insufficient: verify the exact
retained directory and original complete payload seal before any trusted
execution. Do not use repair, upgrade or uninstall on an occupied candidate
leaf or older release; preserve partial/uncertain effects and use the existing
runtime lifetime owner. Normal installation/registration stays unchanged until
its existing acceptance passes.

For a future managed local review, the same authenticated deployment owner
must independently select a protected runtime for the fixed `assemble-review`
purpose; retained schema-9 data and development schema-10 metadata do not
provide that authority. The source-only composition in
`scripts/process_supervision/managed_review_controller.py` accepts one
frozen invocation from an already authenticated resident owner; it does not
create that owner, a consent credential, or a durable attempt journal.
The actual owner must hold its current selected resource, admitted local
session, platform operator verification and atomic durable claim; its
revocation lease spans the existing Windows process creation, assignment and
resume. Unavailable or uncertain input/settlement is never a retry grant.
The private owner settlement binds the full frozen invocation and, only for
a settled attempt, its exact typed observation bytes, exit code, output digests
and run token. A write acknowledgement is not retained readback. The
controller returns only a separately read, exact settled observation while
the selected owner remains current. Lost, partial or changed readback does
not overwrite the settlement or replay a claim. A later historical read is
the resident owner's separately admitted read context; the recorded
binding and historical deadline confer no launch or receiving authority.
The resident startup and in-process Windows Hello adapter must be
independently qualified before any real invocation. The independent
capture and receiving owners remain separate from this process observation.
See the [resident-host placement and qualification decision](resident-host-project.md).

Source references: [WiX Package](https://docs.firegiant.com/wix/schema/wxs/package/),
[WiX MediaTemplate](https://docs.firegiant.com/wix/schema/wxs/mediatemplate/),
[Windows Installer component rules](https://learn.microsoft.com/en-us/windows/win32/msi/organizing-applications-into-components),
[Windows Installer best practices](https://learn.microsoft.com/en-us/windows/win32/msi/windows-installer-best-practices).
The source recipe and synthetic tests do not establish a compiler installation,
MSI artifact, signature, publisher identity, elevated receiver or working
installation. Native build, authenticated acquisition and actual ordinary
and elevated acceptance remain open.

## npm channel

npm distributes the same target-qualified bundle through a thin JavaScript
dispatcher and exact-version platform payload packages. Platform selection may
use optional dependencies, but absence of the selected platform must fail clearly.
No postinstall model calls, downloads, compilation, Python setup, login, hook
registration or project mutation.

The npm payload supplies the base installer's Python; no system Python or
provider dependency download is needed to run the installer. Optional SDK setup
happens separately through the provider's supported installation, not in npm
postinstall or on the base installer's first run.

Use the common installer's current selection and lifecycle semantics rather than
introducing a second npm-only command language. The eventual entrypoint maps to
the same selected-client, global/target, preview, migration and uninstall options.
The exact public syntax must be checked against that release's actual help.

npm update changes the distribution, not applied packs. Applying an update is an
explicit operation. npm uninstall removes the npm distribution only and must not
break already applied hooks or executors. Managed-pack uninstall is a separate,
ownership-checked operation implemented by the common installer.

## Applied runtime lifetime and uninstall

Retain an admitted release outside mutable npm caches, temporary downloads and
`node_modules` before registering consumers. The existing installer/lifetime owner
records the selected release and content identity. Do not register against PATH,
mutable latest links or a disposable acquisition directory.

Selected-client uninstall deactivates owned registrations, removes exact unchanged
owned payload and configuration portions, and preserves user additions, modified
content and other clients. Unknown or inconsistent ownership is preserved and
reported, not treated as empty. Verify rollback and repeated uninstall.

Applied runtime cleanup is distinct from removing client payload. Retain a runtime
while any verified consumer may reference it; unknown references preserve it.
Initial delivery retains old runtimes. Automatic last-consumer garbage collection
is not implemented or promised. Any later cleanup must use existing ownership and
registration evidence, not guessed reference counts or a new daemon.

## Qualification and release gates

- Windows and Linux: test actual assembled bundles without a checkout, including
  relocation, unavailable system Python/PATH, dependency imports, selected install,
  reapply/update, migration, hook registration/health, rollback and uninstall.
- Check unselected peer bytes, user-file preservation, interrupted acquisition,
  mixed versions, missing dependencies, invalid targets and failed verification.
- Compare npm, PowerShell and POSIX delivery by payload identity, arguments, exit
  status and installed effects, not only matching command names.
- Qualify the planned native Windows entry separately on a clean, already
  permitted target. Compare received and retained signed member bytes and the
  original independently pinned payload seal; exercise first retention and
  subsequent use of the retained entry, preview, exact arguments and exit status,
  interruption, replacement, rollback and uninstall. A corrupt or mismatched
  payload must not start installation; actual OS refusal remains a refusal.
  Validate equivalent owned effects without changes to security controls.
- macOS: documentation/static review only until a real macOS runner is available.
  Never report Windows/Linux results as macOS execution evidence.
- Architecture and operating-system tuples are qualification candidates, not a
  claim that every archive exists. State the Linux libc floor for the base
  runtime and qualify each optional provider environment separately against its
  complete wheel/runtime closure; Alpine/musl requires separate evidence.
- Complete license inventory and measured minimization before release. Preserve
  required parsers/validators and runtime resources rather than weakening checks.
- Installer qualification does not authorize model/API calls, activate SDK routes,
  verify billing or establish complete provider lifecycle support.

The local assembly and lifecycle results recorded in PR19 are scoped evidence.
Authenticated remote release delivery, channel packaging, final versions and
publisher/name ownership remain open until independently verified.
No package publication, model launch or GitHub Actions dispatch follows from this
design. The [installer guide](../INSTALL.md) governs manual hook trust.

## Terms and Abbreviations

- SDK: software development kit used behind the common execution contract.
- CLI: command-line interface; some SDKs still depend on a provider CLI.
- npm: optional package distribution channel, not an installer-policy owner.
- Bootstrap: bounded acquisition, verification and dispatch entrypoint.
- Retained runtime: applied interpreter/resources kept independently of caches.
- CPython: the Python implementation bundled with this release.

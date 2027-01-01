# Local Orche distribution

The optional builder packages the existing installers and an independently
qualified standalone CPython runtime. It does not fetch Python, run a package
manager, activate a provider, or install either client. The ordinary source
installer does not require this bundle.

## SDK integration boundary

Selected clients receive independent ordinary copies. New installations do not
use a shared skill directory or client-to-client projection links. Explicit legacy
migration converts only the selected client's historical links; uninstall uses
that client's ownership records and must not remove another client's files.

This branch packages the selected-client SDK layout: `src.codex`,
`adapters/claude`, shared resources and branding. The root selector supports
`--clients` and `--list-clients`; installer lifecycle and ownership remain in
the common installer rather than the distribution wrapper.

The same standard-library base profile applies to this layout. Native
pre-SDK receiving evidence is not native acceptance of this revision.
The retained interpreter lifetime remains independent of any client uninstall.
Provider SDKs, when deliberately prepared via the separate official provider
setup, must use a separate environment. Do not modify the qualified retained
Python or use historical wheel locks to prepare a provider environment.

## Runtime profile and evidence

Use the cpython-stdlib-only profile: a standalone CPython 3.15 runtime with its
standard library, no installed third-party packages or startup extension files,
and the matching target notices. The builder rejects populated package locations,
linked package locations, installed package metadata, path extensions and virtual
environments before creating output. It does not filter particular model
providers or automatically remove software from the supplied runtime. A stock
standard-library component such as _dbm is not omitted: decide its admission
and required notices during independent target qualification.

Supply the independent qualification result as --runtime-evidence. The new
record has exactly these top-level fields:

- schemaVersion: 2
- target: the selected operating system and architecture
- runtimeProfile: cpython-stdlib-only
- runtime: exact relative-path inventory of the selected Python runtime
- notices: exact relative-path inventory of the selected CPython notice tree

Both inventories use the existing directory, link-string and file digest/mode
records. Relative paths for notices start below the distribution notices
directory. As with the prior builder, disposable cache entries are not packaged.
Record bytes are carried unchanged and bound by the bundle manifest. Compare
the runtime with its authenticated upstream source, verify the import/runtime
layout and applicable notices independently, and use a new record for the new
profile. A matching inventory alone does not authenticate its producer or
establish license completeness. The builder's layout checks are not a sandbox
against a malicious interpreter or concurrent writer.

The repository currently has target-specific CPython notice trees for Linux
x64, macOS x64, and Windows x64. Each target still requires matching notices
and independently qualified runtime bytes before the builder can assemble a
bundle. Ordinary source installs do not use these notice trees.

## Assembly and use

Invoke the local builder with --runtime, --runtime-evidence, --target, --release,
and --output. Prepare all inputs independently before assembly. The destination
must be new, and assembly does not change the source or runtime inputs.

For an exact release build, pass `--source REPOSITORY` and
`--source-commit FULL_COMMIT_ID`. Use the same admitted commit, runtime evidence
and optional native-component pins on all hosts. The builder uses the local
Git object database, not the working tree. It honors committed export
attributes, excludes machine-local Git configuration, replacement refs and
attributes, and refuses export substitutions on included files. Use trusted,
settled object storage, including any alternates. A missing commit, invalid
archive or mismatched provider projection stops the build before it creates
the bundle.

Use an output path outside the source repository and runtime. Windows and
macOS archive checks reject pathname aliases before extraction, including
canonical Unicode aliases on macOS. With `--source-commit`, [the builder](build.py)
creates a temporary source archive on the output volume. Use ordinary local
storage that supports hard links. `--output` names the new bundle directory,
not an archive. Git resolves the repository containing the `--source` path.
Omit `--source-commit` only for directory-based development assembly.

The source contract owner prepares the source candidate before Distribution
builds a package. When changing a covered transport file, update the catalog's
SHA-256 entry for the intended bytes in the same source commit and run
`python -B scripts/validate-provider-prompt-projections.py --require --scope source --source-root .`
on the proposed source. Distribution independently repeats that check on the
exported commit, not on the checkout. A stale catalog refuses the source before
assembly, even if the current checkout is clean; the builder never refreshes it.

For release-candidate preparation, put `prepare-candidate` before the same
options and supply `--source-commit`. Here `--output` is a candidate store.
The sealed input record binds the exact commit, target, release label,
runtime-evidence bytes and optional native pins, plus the local builder,
its launcher helper and source validator by SHA-256, and the preparation Python
and Git versions. Use a trusted, unchanged builder checkout during assembly.
Changing those builder inputs selects a new candidate even for the same source
commit. A candidate identity binds the declared inputs; only the detached seal
identifies the exact output bytes, not a promise of byte-identical rebuilds on
other hosts. Existing records remain readable without inventing builder
provenance for records made before this binding.

The start record captures the attempt's inputs. For a later reported failure,
the builder attempts to commit the stage and reason to `failed.json`. If that
write or rename fails, standard error preserves the original failure and reports
the diagnostic storage error separately. An incomplete `failed.pending` is not
a failure record. Errors before the start record exists may be reported only
on standard error. A started attempt with neither a failure record nor a matching
preparation record did not record completion; an abrupt process loss cannot
record its cause. The completed bundle, detached seal and preparation record
are committed together under `prepared/` and read back before reporting success.

After interruption, use `inspect-candidate STORE CANDIDATE_ID` (the identifier
is also in the attempt's `started.json`). `prepared` confirms the local record
and sealed bytes. `not-prepared` means no committed output is visible, not that
the last attempt reported a failure. Exit 3 means the state could not be
confirmed; restore access and inspect again rather than overwriting it. If no
completed candidate exists, repeat with the same inputs after addressing the
failure. Incomplete attempts are not reused. Changed inputs select a different
candidate, and an already prepared candidate is not rebuilt. No preparation
record is a qualification or approval.

The independent receiver verifies `prepared/bundle` and
`prepared/payload-seal.json` using `verify-payload BUNDLE SEAL EXPECTED_SHA256
--candidate-id EXPECTED_ID`. Obtain both expected values through the trusted
release handoff, not from the received copy. This checks the sealed candidate
identity as well as the bytes; it does not replace any target qualification or
installation authorization. Publication is a separate decision and transfer
under the existing [publication policy](../../shared/references/repository-publication-safety.md);
neither preparation nor seal verification authorizes it.

Launch the bundle with its generated shell or PowerShell entry. The launcher
checks bundle-relative identity and evidence consistency before passing arguments
to the existing installer. POSIX replaces the launcher process. Windows uses
an argument sequence without a shell, waits, and returns the child exit status.
On Windows, a prepared bundle's ordinary pack apply with explicit client selection defaults to the native
LocalAppData Known Folder, under `Programs/Orche/releases/<candidate-id>`.
A leading `--runtime-scope machine` selects the native Program Files Known
Folder under `Orche/releases/<candidate-id>` instead; `--runtime-scope user`
selects the default explicitly. The scope is mutually exclusive with
explicit runtime lifetime options and selects no provider scope or authority.
The version directory uses the exact prepared candidate inputs SHA-256, not
a display release label. It remains a placement identity, not a replacement
for authenticating and verifying the released package. An absent or malformed
candidate record, unavailable Known Folder, or failed retention does not
start the installer or select another location. Existing releases are never
adopted, overwritten or removed by automatic placement. This is initial
placement, not automatic reuse: after independently verifying the retained
candidate against the original trusted seal and confirming its local owner,
start its launcher with `--permanent-runtime` for subsequent ordinary client
or project installs, and for retry after a known failed installer dispatch.
That route does not copy the runtime. An occupied default directory results
in actionable guidance, not a claim that the existing tree was verified.
Preserve unknown or incomplete copies; settle uncertain installer effects
before retrying. On Windows, the launcher uses the calling account's existing
token, whether ordinary or already elevated. Elevation itself is neither
requested nor an eligibility check, and the launcher does not change existing
access permissions. Existing runtime ownership and destination checks still
apply. A matching seal does not establish that a producer or retained
directory is protected from lower-privilege writers for elevated execution.
Other applies, including separate maintenance and SDK operations, shared
hook registration, unprepared bundles and non-Windows hosts, require explicit
--retain-to ABSOLUTE_DIRECTORY or --permanent-runtime; retain the selected
interpreter while installed hooks reference it. For a prepared candidate, retention
preserves the original sealed candidate-inputs record so the same independent
candidate identity and payload seal remain applicable to the retained copy.
A read-only request (including help, client listing and explicitly selected
lifecycle previews) needs no runtime lifetime and never creates a retained
copy, even when given a retention destination. Invalid installer arguments are
reported before retention or dispatch. An interactive menu requires an
explicit runtime lifetime, since it may cancel after preview. For shared-hook
previews, use
--permanent-runtime as described below.

### Detached payload seal

After the build, before launching its interpreter, run
`python -B scripts/distribution/build.py seal-payload BUNDLE` from a trusted
source checkout. Save standard output as bytes in a detached file outside
the bundle. Bind the exact source commit and seal's SHA-256 to the release
record. Give the receiver the expected digest through an independently
trusted channel, not from the received seal itself.

On the receiving host, run `python -B scripts/distribution/build.py
verify-payload BUNDLE SEAL EXPECTED_SHA256` from an independently admitted
verifier checkout. Check the transferred bundle and any retained copy
separately, before activation. Use settled, exclusively controlled storage:
this verifies whole-tree payload equality without running bundle code or
modifying it, not ownership permissions, alternate data streams or protection
from concurrent writers. Regular members and the detached seal must be direct
single-link files; internal POSIX symbolic links are checked by their link text.
Use `-B` for the interpreter during retention so Python caches cannot change
the verified payload.

A matching seal does not establish publisher identity, runtime or client
trust, permission to activate, recovery after interruption, or a successful
native installation.

The distribution owner also has an internal data-only receiving stage,
`stage_received_candidate_data`. A separately trusted receiver must already
hold an exclusively controlled, settled local candidate store. The routine
uses only `STORE/<candidate-id>/prepared/{bundle,payload-seal.json}` and one
receiver-issued attempt ID. It verifies the independently supplied candidate
and seal pins, copies inert payload bytes into a fresh
`receive-attempt-<id>/bundle`, then verifies the entire copied payload
against the original seal. It does not load the candidate's Python, installer
or native modules. Failed attempts and previous releases remain untouched.
For the same known attempt, the owner's explicit read-only recovery verifies
the existing staged bundle and detached seal; it does not rebuild the input
or overwrite an occupied path. An incomplete attempt must remain separate
from a new attempt.

This stage is not protected acquisition. The internal Windows receiving
operation `retain_staged_candidate_data` accepts the same known attempt and
independent pins from the trusted distribution owner. The owner must also
have selected and qualified its existing ordinary `Orche/releases` root
outside the candidate store. The candidate ID names the fixed release leaf,
as for ordinary automatic candidate placement. The trusted receiver uses its
own stock assembler, not the transferred builder, on the staged application
and runtime data. It verifies the original complete payload seal before a
same-parent, no-replace directory move and again at the resulting release.
An incompatible builder or changed payload is not retained under that seal.
The preparation record binds the exact independently verified directory
generation to that attempt before the move, using the existing native Windows
volume serial, file index and creation-time witness. Read-only recovery checks
that same available generation and complete seal, not merely an occupied
directory that has equal bytes. Preserve an incomplete attempt rather than
overwriting another release.

The trusted receiving owner can compose these operations using the internal
`receive_candidate_data` entry. Its typed handoff has only the candidate ID,
independent seal pin, owner-issued attempt ID and fresh/recover intent; the
qualified actor supplies the fixed store and releases roots separately.
Fresh receiving stages and retains inert bytes. Explicit recovery with a
promotion record performs exact readback only; without a record, the
retention owner must verify its fixed destination, pending path and record
are absent and bind the independently verified existing staged bytes before
any new effect. Only definite missing-path observations count as absence;
unavailable observations preserve the attempt and do not authorize another
effect or confirm a final receipt. A partial or uncertain attempt is preserved.
The returned data receipt is not activation authority, and the typed handoff
cannot authenticate or authorize itself.

These internal operations are not public launch options or privileged
acquisition mechanisms, and neither starts package code or activation. The
existing ordinary installation is unchanged. A separately qualified trusted
starting receiver and appropriately controlled local storage are prerequisites
for deployment and elevated receiving acceptance. Neither is implied by a
matching seal, a conventional directory name or a successful synthetic test.
The current machine-scope placement option is not an authenticated deployment
actor. A separately authorized standard managed Windows deployment must
qualify the resident receiver and its complete startup inputs, the controlled
store, and the intended retained root before the entry can be used on a real
PC. The ordinary and elevated caller modes then share the same data-only
contract; keep existing registrations unchanged until normal activation
checks pass.
### Optional Windows x64 publication matcher

An independently built and qualified Windows x64 matcher can be selected with
--publication-matcher FILE and --publication-matcher-sha256 SHA256, together
with --publication-matcher-notices FILE and --publication-matcher-notices-sha256
SHA256. The pack contains the executable at native/orche-publication-match.exe
and its qualified notice file at native/THIRD-PARTY-NOTICES.txt. The Rust
toolchain and source tree are not
packaged and no build runs during installation. This is an application
component rather than a Python module or an SDK.

The builder checks its image type and SHA-256 before and after copy. A bundle
with no selection remains manifest version 3. Version 4 binds both the matcher
and its notice file. The notice is verified before and after copy, independently
of CPython runtime evidence. Predecessor manifests remain readable without
opening the old matcher;
active launch and retention reject a declared member that is absent, linked,
or different. Retention passes the original identity to the same builder.

A passing package check is not build provenance, publisher authentication,
dependency license evidence, or actual activation. Release qualification must
establish the executable and its applicable notices independently. The
existing stock hook registration and Python runtime lifetime do not change.

### Optional Windows x64 private retention

A Windows x64 build may include an independently qualified retained-copy module
and its notices. Supply all four producer inputs: `--retained-copy FILE`,
`--retained-copy-sha256 SHA256`, `--retained-copy-notices FILE`, and
`--retained-copy-notices-sha256 SHA256`. Manifest version 6 binds the selected
copy component. Without it, the ordinary version 3 and matcher version 4
formats and retention commands stay unchanged.

The optional launcher operation is separate from installation:

```powershell
.\orche.ps1 --retain-private-slot PREPARATION_NEW_DIR RECEIVER_NEW_DIR DETACHED_SEAL EXPECTED_SHA256
```

All three path arguments must be ordinary absolute Windows drive paths on
direct local volumes. Universal Naming Convention (UNC) paths, mapped drives
and substituted drives are not accepted. The preparation and receiver
directories must be absent, on two distinct supported local volumes, and
under existing private parents owned by the current user outside the original
bundle. The detached seal must be an ordinary file on a direct local drive;
it does not need a third volume. Use the independently received expected
digest, as above. The operation creates a verified retained copy without moving the
original bundle, installing a pack, or registering hooks. It accepts no
installer options. Preserve any reported incomplete private attempt for
diagnosis. An isolated source fixture is not native qualification for the
exact assembled bundle or a working profile.

## Shared Codex hook file

Use this only when multiple global Codex profiles already link to a synchronized
`hooks.json`. Keep the bundle local, in the same absolute directory on each host
of the same platform. Select an ordinary, permanent directory managed by the
local installation owner, not a synchronized folder or an arbitrary workspace. For explicit Windows shared
retention under the positively identified native ProgramData Known Folder at
Orche/releases/<release>, the launcher creates a new Orche root using the actual
installation account's policy at creation and verifies it before exclusive
same-parent promotion. A failed verification leaves only its noncanonical
diagnostic directory. The standard assembler exclusively creates each release
under that inheritable policy. A replaceable parent prevents
initial managed provisioning. Existing roots retain the prior owner-managed
contract; the launcher does not independently qualify or change their ownership
or permissions.

On Windows the selected directory must satisfy the installer’s direct-command
path grammar. No interpreter is found through `PATH`.

Run the bundle launcher with `--retain-only ABSOLUTE_DIRECTORY` on every host
first. This stages the checked release without changing any provider profile.
For a registration-only update, preview from the existing retained bundle with
`--permanent-runtime --global --shared-hook-runtime --hooks-only --dry-run`.
For an upgrade from a different retained bundle, supply
--previous-retained-release ABSOLUTE_DIRECTORY with the already trusted bundle
that owns the current registrations. Use the same selection for preview and apply;
the previous bundle is inspected, never launched. Repeating the same update
cannot rewrite an already matched registration. An unchanged registration is
not evidence of Codex trust; complete any pending approval natively before
expecting a successful health check on a repeat run.
On the host owning publication of the common file, remove only `--dry-run` to
apply. This requires the current shared file and its neighboring installer
inventory to agree with the current retained release or with a receipt-verified
ordinary installation. The older interpreter may be missing, but its complete
owned registration and script paths must still be independently identifiable.
Each retained release supplies its own hook catalog. The installer can add,
update or retire its own entries without moving unrelated native handler slots.
Only those registrations and the generated portable inventory can change.

### Select a verified runtime for shared Codex hooks

The shared Codex Lead consumer must also be current. A `--hooks-only` update
does not project its runtime helpers. If the canonical owned Lead is older,
use the existing [owned Lead update](../../INSTALL.md#update-only-an-existing-codex-lead)
on its single synchronized owner, not concurrent writers on receiving hosts.
Preview and apply that normal scope; preserve its existing ownership-receipt
checks. On each receiving host, verify that the same updated Lead and its
runtime helper projection have arrived (including the hook-health, provider
prompt and retained-selection owners plus their distribution helpers). A
matching shared hooks file alone is not evidence that the installed consumer
has been updated.

After the updated Lead and shared registration pair have arrived, select the
verified retained hooks on **each Windows host**, including the publisher.
Use the launcher of a trusted current retained installer, independently verified
against its original seal with its local installation owner confirmed, not an
entry point discovered in the shared file. From that verified installer root:

```powershell
.\orche.ps1 --permanent-runtime --clients codex --global --select-shared-hook-runtime $RETAINED_DIRECTORY $DETACHED_SEAL $SEAL_SHA256 $CANDIDATE_ID --dry-run
```

Set the two path variables to absolute paths and obtain both digest variables
from the independent release handoff. The selected retained package may be the
same release as the verified installer. The generated launcher uses isolated
Python with bytecode writing disabled for the launcher and installer; do not
invoke the retained `app/install.py` directly. Remove only `--dry-run` to apply the
previewed selection. This installer step writes only the active local selection
under the Windows LocalAppData known folder. It does not publish hooks, copy a
package, or approve a provider operation; the selector inspects the selected
release as data, not as a source of executable authority. Ordinary Codex launches
need no extra argument and no special working directory. They check the original
whole-package pin, the selected
release's catalog and exact shared registrations, then query Codex's own trust.
A changed or disabled native registration is not authorized by installation.
The shared registration and native-trust checks are the existing common contract.
This host-local selector is implemented for Windows; it does not change the
existing explicit or adjacent-bundle routes on other platforms, or establish
implicit selection for detached, synchronized POSIX installations.
A failed pre-activation recheck leaves the previous selection unchanged.
An interrupted or unverified temporary object is preserved for inspection, not
adopted as an active selection.
The installer preserves the Codex profile link, unrelated hooks, skills,
roles, documents, settings and trust. Legacy commands outside the qualified
inventory are not part of this operation.


Omit `--hooks-only` for the existing full Codex pack installation with shared
hook registration. It selects Codex without the provider menu. The shared
registrations point at the selected retained Python and script paths; the
portable inventory carries the expected commands across different local
sync and profile paths.

Do not run the apply step before all consumers have the same verified retained
release. Review changed definitions in Codex’s native `/hooks` interface on
each applicable host; the package does not transfer hook trust. To verify the
retained route explicitly, pass its `app/src.codex/skills/lead` directory as the
health checker’s `--installed-root`. Retain the release as long as any hook
references it. This mode initially migrates the installer’s ordinary installed
hooks; re-running the same release is supported. Changing to a different
retained root requires requalifying the predecessor, not editing the shared file.

Earlier distribution assets and qualification records are preserved in the
[original pre-SDK checkpoint](https://github.com/applicate2628/Orchestrarium/tree/082d46cd83324117abcb965842005d3c15ab99ed/scripts/distribution).
The last historical SDK wheel locks, notices and receipts are preserved at
`31a68a50c15e2d5066da9970c91369b69a125ea3:scripts/distribution`.
The retired assets and records in those snapshots are not current build inputs
and do not qualify new runtimes.
Do not relabel earlier records or rewrite historical releases.

### Shared upgrade contract

The installer owns the transition: the verified previous release identifies
which existing registrations may be changed; the desired release supplies the
replacement. Preview and apply evaluate the same selection. An already matched
registration needs no rewrite. Hook trust is separate and remains owned by
Codex; an unchanged registration does not establish that trust.

The regression probe runs the normal entry point for A-to-B upgrade, wrong
predecessor, and repeat. Check the shared files and unrelated profile state,
not just the exit code. Keep product-native health distinct from fixture
results; a repeat while Codex approval is pending is not proof of readiness.

For design background, see [Effective ML Revisited](https://blog.janestreet.com/effective-ml-revisited/#make-illegal-states-unrepresentable),
[Parse, Don't Validate](https://lexi-lambda.github.io/blog/2019/11/05/parse-don-t-validate/),
and [Applying Design by Contract](https://www.kth.se/social/files/59526bfb56be5b4f17000807/meyer-92-contracts.pdf).
[Hypothesis stateful testing](https://hypothesis.readthedocs.io/en/latest/stateful.html)
describes a way to explore longer operation sequences if focused probes cease
to cover the risk; it is not a dependency of this installer.

### Optional Windows x64 hotfix journal asset

The stock release builder accepts an independently qualified release
asset directory and its pinned build record using
`--journal-assets` and `--journal-build-sha256`. Bundle schema 7 protects
the capability's fixed names, exact DLL and notices digests, ABI
version, and the build record for the exact admitted Cargo sources
and lock file. Existing bundles and other targets do not need these
arguments. The ordinary retained assembler copies and revalidates
the same files. This checks local consistency; it is not publisher
authentication.

With that optional asset, the retained Windows launcher uses the Rust
journal for a mutating selected Codex skill update
(`--global --update-owned-skill NAME`). The selected installer alone
publishes the file and its two receipts and confirms their readback
before requesting Commit. Preview and an already-current selection do
not start a journal. Older bundles and other installer operations use
the existing transaction without this optional native capability.
If acknowledgment is uncertain, confirmed originals and the journal
remain available for diagnosis; do not retry blindly. A later preview
reports current bytes, not settlement of an earlier operation.

### Optional Windows x64 native operations retention

Use --native-operations-assets and --native-operations-build-sha256 with an
independently qualified build record for the static Windows x64 dispatcher.
Its record binds the executable and its notices to the exact Cargo inputs,
matcher sources, original Python reminder sources and captured Windows
reminder output. Keep the qualification receipt outside the package.

For an exact-commit `prepare-candidate`, optionally provide the detached
version-1 PCRE2 source-evidence file with `--native-operations-pcre2-evidence`
and its separately supplied `--native-operations-pcre2-evidence-sha256`.
Preparation matches this ordinary file (at most 64 KiB) to the commit and
tree, four native source inputs, executable digest and size (including the
verified assembled copy), notices and
stock build-record digest. The record must name the external package receipt
and link evidence by digest; preparation does not follow or qualify these
references. Only the evidence-file digest enters the sealed candidate identity; the file and its local paths are not copied. A copy of its
exact bytes supplied as a payload member is refused. This does not establish
independent qualification, static linkage, reviewer identity or permission to
select a receiver.

This produces schema 9. Use only --retain-only with a new absolute directory;
it retains and verifies the package without installing it or starting the
dispatcher. The existing standalone matcher cannot be added to this format.
An optional journal must match the same operations source and Cargo lock.
Existing packages still use their declared formats. This is not publisher
authentication, an installed hook, or permission for the matcher callback.

### Isolated native consumer qualification

The internal Windows x64 development builder can create schema 10 for isolated
consumer tests. Qualify both the dispatcher and the matching journal, bind a new
detached seal, and use the bundle interpreter. The package selects neither an
installed reminder registration nor client trust by itself. The ordinary
publication check still owns the decision, including its existing coverage
requirements. The public builder continues to produce retention-only schema 9
for these dispatcher assets; retention never promotes it to schema 10.

Do not use the development package to update a working profile. Local package
or preview checks do not establish that a client ran the registered hook.

## Terms and abbreviations

- CPython: the reference implementation of the Python interpreter.
- NTFS: New Technology File System, a native Windows filesystem.
- SHA-256: the 256-bit Secure Hash Algorithm used for content digests.

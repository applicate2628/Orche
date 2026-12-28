# Provider receipt planning contract

This is the source contract for `scripts/installation/receipt_plan.py`, the first pure part of the existing document/managed-instruction ownership work. It reuses the local `ownership.py` and `configuration.py` modules in `scripts/installation/` and the same provider receipt identity. These shared modules do not require a provider SDK (software development kit). It is not a second installer, a durable binding protocol, or a live migration command. The installer imports the shared pure contracts for Codex and Claude preparation. It bootstraps an absent provider receipt from positively received fresh payload-file creations. Explicit exact-current selections can also replace selected Claude instruction files or a Codex document span and update their receipt entries, without treating old receipt hashes as historical authority. This planner offers no automatic receipt-driven updates, removal or document adoption in the ordinary install path; the separate ownership-aware uninstall route is documented in [INSTALL.md](../INSTALL.md).

## Inputs and results

`plan_changes(receipt, provider, scope, outcomes, document_context)` accepts exact prior receipt bytes or explicit absence, artifact byte preimages, proposed rendered outcomes, and the existing bundled Markdown context function. File payloads and document blocks share one plan. Each immutable artifact result contains its route, exact before/after SHA-256 fingerprints and outstanding acquisition requirements. Changes contain only validated file/config entry deltas, not a serialized receipt.

- An unrecorded ordinary update stays on the legacy route and acquires nothing, even if its resulting content contains familiar markers.
- An ordinary update or removal of a claimed artifact must match its recorded semantic digest. Missing, changed or ambiguous content is preserved without changing its entry or falling back to legacy overwrite.
- A positive creation outcome may propose ownership only for a new file or a newly inserted block that leaves all original text intact.
- Adoption must select the exact current artifact bytes. Marked blocks retain exact outside slices; unmarked Codex adoption additionally selects a reviewed, line-bounded span under the existing SDK boundary contract. The digest and span are not user consent.
- Update and removal of a claimed document preserve exact outside text. File payload digests remain byte-exact. Other legacy artifacts are not blocked merely because a receipt exists or a different artifact is preserved.

`apply_delta(receipt, plan)` produces only an in-memory validated record projection. It rechecks the exact input receipt fingerprint, including JSON whitespace, and preserves unrelated files, directories, configuration entries and the presence/value of `layout`. A previously absent record has no layout injected. The function performs no filesystem write, serialization or publication and grants no authority to perform them. Public dataclasses are constructible: this projection validates schema/currentness, not provenance that `plan_changes` produced the supplied plan. Integrations must retain the original `Outcome`, exact adoption boundaries and separate approval evidence, rather than authorize using plan fingerprints or requirement strings alone.

`serialize_delta(receipt, plan)` validates the projection and returns candidate bytes using the common codec's `serialize_record`, which preserves layout presence/value and enforces the existing 4 MiB encoded limit. A no-op retains the exact original bytes or absence. The original `encode_record` still constructs its existing copy-layout record; both entry points share one serializer. Candidate bytes are neither persisted ownership nor permission to write.

## Compatibility and integration boundaries

The common SDK encoder currently asserts `provider-owned-copies-v1`. This hotfix has not established that layout, so the planner deliberately does not call it. No v1 field extension, new receipt schema, installation UUID or claimed persistent identity is invented here. The reused client metadata differs only in the pre-SDK Claude source/reference paths; it does not activate another host or provider.

A matching v1 digest proves only a semantic match at its logical name. It does not prove historical physical-root continuity. Every recorded proposal retains that outstanding requirement. Fresh/adoption proposals retain acquisition and exact user-approval requirements. All changes still need current artifact and receipt inputs and one atomic commit/rollback through the existing transaction owner. The plan is not a capability, and callers must not clear those requirements by trusting flags, labels or the plan itself.

Before any live integration, one owner must bind receipt and target inputs, receive actual production outcomes, preserve currentness through content-plus-receipt commit, and share the resulting record with repeat install, update and uninstall. Serialization and truthful layout are covered only as pure byte operations here. The existing transaction's commit flag and exception recovery do not establish crash-atomic multi-file publication. Link retargeting, identity reuse and filesystem-chain safety remain separate unresolved gates. Pure tests do not qualify those operations or waive their restrictions.

The general receipt planner is not enabled for automatic updates or removal. Fresh-file bootstrap and the explicit selected-current replacement routes below are connected. This is not a fix claimed complete or a reason to archive the existing ownership tickets. The [proposed native-role lifecycle](#proposed-native-role-lifecycle-outcome-2) identifies the distinct paired role and registration ownership gap and its qualification boundary.

## Exact document outcomes and provider preparation

The pure document_outcomes.render_documents adapter accepts the complete provider document preimage set and the existing producer as a caller-supplied pure callback. It retains original UTF-8 bytes separately from renderer input, returns immutable proposed outputs, and never reads or writes a target. Both providers receive exact text. The Claude renderer matches its established universal-newline view internally and maps only its chosen replacement boundaries back to the original text. Original prefixes, suffixes and unchanged documents retain their newline bytes; offset mapping does not grant ownership.

All document inputs are validated and decoded before rendering. Both Claude documents must render successfully before a result tuple is returned. This is an all-or-error in-memory result, not atomic storage publication; callback purity remains a caller obligation. The callbacks must use the existing producer owners, not a competing renderer.

Conversion to the existing planner always uses update intent. Neither an absent preimage, familiar markers, nor successful rendering is a positively received creation or adoption event. The adapter does not select adoption spans or grant permission. Exact bytes remain available for the planner to reject an outside-text change, including unintended newline normalization. Public result dataclasses are not trusted capabilities.

Codex preparation now uses the common adapter. The read-only _prepare_codex_agents function retains the previous source-read and exact-newline target-read order, and returns a DocumentResult before any write. Its project_scope argument selects logical metadata: project AGENTS.md or global .codex/AGENTS.md; it does not infer authority from the physical path. The existing _merge_codex_agents wrapper calls preparation once and retains its warning, dry-run, writer and None-return contract. The writer still receives the same rendered text through the existing owner. Preparation results are proposals, not observed writes or capabilities.

Claude preparation now uses the single-document render_document adapter. It validates the logical path against the provider/scope map and shares decoding/rendering helpers with the batch API. The batch API still validates and decodes its complete input set before any callback; the single-document API lets _prepare_claude_docs retain the existing sequence: read and validate sources, read/render CLAUDE.md, then read/render AGENTS.md. Both immutable proposals are returned before the wrapper can write either. The wrapper retains its None return, dry-run output and Claude-first writer order. Exact input bytes reach the renderer, which transports its existing normalized selection back to original offsets and preserves unchanged documents byte-for-byte. project_scope selects logical scope explicitly; neither an absent input nor a successful render acquires ownership. Document receipt planning/persistence, historical storage authority, physical creation receiving, coupled writes and repeat lifecycle acceptance remain future work under the existing restrictions. Tests use AST-isolated source functions and memory-only input transport with the real pure adapter/parser, never a full installer import or physical-chain execution.

## Existing transaction-derived receipt outcomes

The existing Lead finalizer and ordinary non-Lead tuple receipt verification share _admitted_tree_manifest. For enabled transactions it reads included payload bytes through the admitted/composed image using the existing _image_file_bytes reader. It retains the existing no-follow manifest traversal and runtime-cache exclusions. Lead compares that manifest with the admitted stage minus exact proven reclamations, then hashes the same compared manifest using the existing tree-manifest codec. Non-Lead tuple verification compares the returned manifest with its already selected receipt entry before the existing serialization/writer. It does not change managed-member selection, retained unselected entries, legacy-entry refusal or receipt schema.

The pure _canonical_lead_expected_manifest helper preserves the prior reclamation calculation. Lead dry-run returns before manifest work; non-Lead tuple verification remains under its existing not-dry-run guard. Disabled direct-operation transactions retain the existing default reader rather than gaining a new full-image census. Receipt format, no-op handling and create/replace writers are unchanged. These are connected improvements to existing receipt producers, not provider-receipt persistence or proof of historical root identity.

The managed-member postcondition also binds included payload reads to its existing composed current image when an enabled transaction is present. This image retains the function's original, migrated, effect and creator witness checks; it is not replaced with the generic transaction snapshot. Calls without a transaction, including both projection validators, and disabled direct-operation transactions retain their existing default reader. The existing before-state return, cache exclusions, expected-manifest construction and final comparison are unchanged. The callback uses the existing file-identity/content refusal behavior; no new exception translation or ownership claim is introduced.

Qualification of this change is limited to pure manifest semantics, static source wiring and independent source review. The shared reader, receipt producers, physical image reader, complete directory/chain custody, cache races, transaction settlement and rollback have not been executed or qualified by those checks. Their existing restrictions remain in force; pure tests must not be represented as live lifecycle acceptance.

## Fresh payload receipt bootstrap

When the selected provider receipt is absent, the installer admits that leaf to the existing transaction and tracks successful explicit fresh branches of ordinary copy, byte-write and create-file operations. The witness retains the actual completed file node plus the owning anchor and parent identities captured before creation. Failed operations, equal-byte no-ops, preexisting files, replacements, trees and migrations do not become fresh-file claims. Linked owners are excluded rather than assigned an inferred logical mapping.

The finalizer runs after the existing Lead receipt and before transaction.commit. It selects only provider payload paths, excluding documents/configuration, runtime caches, temporary custody and the receipt itself. It reuses serialize_record through serialize_fresh_payloads without adding layout, configurations or directories. On the default route, existing receipts, including invalid records or other leaf types, are preserved without decoding or merging. A receipt that appears before or during admission is not adopted.

The receipt is created by the same mutable owner. A successful fresh-creation witness is required even if create_file could otherwise return an equal-byte no-op. Payload witnesses are checked before and after receipt publication, and the receipt is read back through its bound file witness. Failure before commit enters the existing transaction recovery path; no new inverse, deletion participant or rollback owner is added. This is exception-coupled recovery, not crash-atomic multi-file publication or a guarantee of successful recovery under identity drift.

Qualification is pure codec/filter behavior and static wiring review only. Physical writer, receipt publication, directory-chain, race and recovery execution remain unqualified under the existing restrictions. Historical storage continuity, repeat update/removal, existing-receipt refresh and document ownership remain open. An unchanged or matching receipt is not newly granted authority.

## Explicit selected-current Claude replacement

The repeatable --replace-claude-instruction PATH=SHA256 option selects existing source-listed Claude instructions for this invocation: agents/NAME.md at the top level or commands/...md. PATH is provider-relative, while the receipt key is explicitly .claude/PATH relative to the project or home. The digest selects the reviewed current file bytes; it is not evidence of historical ownership. No grant is inferred from a source name, matching receipt, source equality or --force. Omitting the option retains existing instruction preservation.

For instruction files, the shared planner's replace intent requires before/after bytes, the exact current selection digest, no document span, separate current-replacement approval and selected-storage acquisition. It can replace a stale file claim without treating that claim as authority. Existing update/create/adopt/remove semantics and schema, category and alias checks remain. The common serializer preserves unrelated receipt entries and existing layout presence/value.

All selections, source bytes, target beforeimages and receipt input are validated before content writes. Global selected agents/commands under declared linked roots reuse their already-bound physical mutable owner; each selected replacement retains that owner, while the logical provider receipt keeps its original owner in the same transaction. Wrong-root or wrong-transaction owners and nonordinary file leaves refuse. Project linked roots remain outside the existing global linked-root contract. Invalid or incompatible receipts block only the requested selected operation; the default route continues preserving them. Selected instructions reuse replace_exact_file under the existing transaction. Equal intended/current bytes need no content write, but any receipt acquisition still depends on the explicit current selection and binding.

The finalizer receives every selected outcome, rechecks sources and actual target bytes, combines eligible fresh creations through the same planner, and writes one receipt before commit. Every combined outcome must have its expected proposal route. A conflicting old claim for a freshly recreated unselected file therefore fails the explicit selected batch before receipt publication and enters existing transaction recovery; it is never silently retained with a stale digest or treated as historical authority. This does not alter the default preservation route. An absent receipt still requires a positively received new creation; an existing receipt is replaced only against its exact bound preimage. Payload and receipt readback are rechecked after publication. Existing recovery remains the sole inverse owner. Neither this source integration nor its pure/static checks qualify physical replacement, directory-chain safety, race behavior, exception recovery, crash atomicity or later automatic update/uninstall.

## Receipt-selected current Claude migration

The optional --replace-claude-receipted-instructions RECEIPT_SHA256 selects one exact existing receipt as input to an explicitly authorized current replacement batch. It is available for Claude global and project scope and cannot be combined with individual --replace-claude-instruction grants. The digest covers all raw receipt bytes, including JSON whitespace. Supplying the option authorizes the bounded current operation described here; a receipt digest, receipt presence or familiar filename alone never establishes ownership or approval.

The pure selector reuses the existing SDK-derived v1 decoder and exact instruction-name parser. Only files entries whose exact names occur in the current source instruction catalog participate: top-level agents/NAME.md and commands/...md. It excludes configuration/document records, unrelated payloads, removed source names and unrecorded current instructions. Casefold collisions or spelling aliases refuse rather than silently selecting another path. Invalid input, duplicate options or an empty eligible set also refuse.

The installer binds the selected receipt's admitted node, parent identities and raw bytes through its existing owner. It expands those entries into the existing exact-current instruction grants, then independently verifies every selected current file against the recorded raw digest, captures source witnesses and preplans the common receipt. Selected global linked subroots require their already-bound physical owners; missing bindings refuse before individual preimages. The returned receipt binding must match the original selection and is rechecked before content writes. The established selected writer and common finalizer retain effect-time source/content/receipt checks and the sole transaction recovery owner.

A changed, absent or nonordinary selected member refuses the entire explicit batch before content writes; this route does not silently skip a modified member and update the rest. Unselected existing custom instructions remain under the ordinary preservation route. Ordinary fresh writes outside the selected batch retain the existing behavior and combined receipt conflict checks. The no-option route is unchanged. This migration provides an explicit current operation for historical instruction sets, not persistent authority for later unattended updates, historical storage ownership or uninstall.

The SDK coordinator's owner-supplied resume authority and nonauthorizing execution receipts are not installer storage authority. No installation identifier, schema extension or root-continuity claim is introduced here. Pure selector and AST checks qualify selection semantics and source wiring only; physical installer, directory-chain, writer, race and recovery execution remain unqualified.

## Shared selected-document rendering

The pure configuration component now shares one exact-current document selection validator between the selected renderer and the receipt planner's legacy-span check. The digest is SHA-256 of the complete original UTF-8 document, without newline normalization. The span uses Python string character offsets into that exact decoded text, not UTF-8 byte offsets. These caller-supplied values are preconditions, not consent or historical storage authority.

For a marked document, the selected span must equal the single parser-visible managed frame. Literal end markers inside closed Markdown examples do not truncate that frame. Incomplete, ambiguous or code-hidden framing refuses without falling back to a raw end marker. An unmarked selection is allowed only for Codex, using the existing SDK line-boundary, code-span and legacy-heading contract. Boolean or non-integer offsets and a boundary splitting CRLF are invalid.

The selected renderer builds a fresh frame through the existing shared merger, replaces only the validated span, preserves the exact outside prefix and suffix, and revalidates the resulting frame in its surrounding document context. Marked replacement retains the old outside newline bytes; unmarked legacy replacement includes the fresh frame's terminal LF. Invalid source payloads or a frame swallowed by surrounding code refuse.

The explicit Codex selection route below now uses this helper. The ordinary Codex renderer retains its compatible raw-END behavior, and document adapters still produce update-only outcomes. Existing claims still refuse adoption. A separately selected Codex block replacement requires the full current preimage and span, verifies exact outside slices, and couples content with receipt publication through the existing owner. It does not acquire historical authority or qualify physical lifecycle behavior.

## Explicit selected-current Codex document replacement

The single --replace-codex-document SHA256:START:END option selects a reviewed interval of the current Codex document for this invocation. The logical path is AGENTS.md for project installs or .codex/AGENTS.md for global installs. The digest covers the complete raw UTF-8 document, including outside text and original newlines. START and END are canonical nonnegative ASCII decimal Python-string character offsets, not UTF-8 byte offsets, UTF-16 code units or line numbers. Repeated options, stale digests, invalid spans or non-Codex use refuse. No selection is inferred from --force, markers or receipt presence.

A marked selection must be exactly the sole parser-visible managed frame, excluding its outside line ending. An unmarked Codex selection uses the shared SDK legacy-span contract. Closed examples containing a literal END do not shorten the selected frame. Malformed or ambiguous selection never falls back to the ordinary raw-END renderer. The default no-selection route remains unchanged.

Preparation binds the ordinary destination's admitted preimage and parents, captures both source Markdown files with exact raw-byte witnesses, and renders their established universal-newline text view through the common strict renderer. The block replace outcome includes the exact selection digest and span. It may replace a stale config claim as a new selected acquisition; adoption still cannot override an existing claim, and no old digest is treated as historical authority. The common selected batch preplans one receipt before content writes, uses the existing exact-file writer, verifies actual afterimages and both source witnesses, and finalizes content and receipt within the existing transaction. Project installs retain the same complete UTF-8 document budget warning.

Existing receipts retain full parent and raw-preimage binding. For an absent receipt, parent evidence reuses covered original snapshot entries, including known absence; parents outside that coverage are bound at selection preflight. Empty leaf snapshots never invent parent absence. A missing parent that later appears must satisfy the existing transaction creator-proof checks. Receipt creation requires a unique new fresh-file witness and exact readback, with original parent evidence rechecked. The mutable receipt is not registered as a read-only dependency. Unrelated receipt entries and layout remain preserved semantically.

Selected symlink/reparse or other nonordinary document routes are outside this acquisition path. Preflight conflicts refuse before content writes; later binding or combined-receipt conflicts enter existing recovery. The physical writer, directory-chain, race and recovery behavior has not been executed or qualified by this source integration and its pure/static tests. Historical automatic updates, general adoption, uninstall and release acceptance remain open.

## Proposed native-role lifecycle (Outcome 2)

**Status: the pure classification slice is implemented; the operational lifecycle remains a design proposal.**
This section proposes the bounded Codex native-role remainder in
[Outcome 2](orchestrarium-2.0-plan.md#2-fuller-native-role-lifecycle). It does not
authorize an operation, install a role, change a current registration, or enable
automatic receipt-driven replacement or removal. Preserve the existing normal
install, preview, configuration-preserving and pinned stock-migration paths.
Provider invocation and SDK first-use, hook ownership, publication and whole-pack
uninstall retain their separate contracts.

### Existing owner and gap

The current production installer already has a native-role planner and writer:
`_preflight_codex_native_roles`, `_install_codex_native_roles` and
`_reconcile_codex_native_config` in
[production_installer.py](../scripts/production_installer.py).
It validates the authored role manifest and parsed profession contract, binds
current target file and configuration storage, creates missing files/mappings,
preserves compatible user controls and custom descriptions, and admits only the
existing bounded stock migrations and frozen Luna retirement. A matching authored
manifest, filename or configured role is not an installed ownership receipt.

The existing [provider codec](../scripts/installation/ownership.py) already
represents native role files in `files` by raw digest and the selected
`.codex/config.toml` in `configs` with kind `native-roles`, role mappings and
owned feature entries. The production receipt producer `_record_provider_install`
and `_capture_provider_configs` receive actual payload and mapping outcomes.
The latter walks current source registrations; it is not a general old/desired
role reconciler and does not itself retain unresolved retired mapping claims.
The [configuration owner](../scripts/installation/configuration.py) has exact
generated-table removal and feature-removal helpers used by
[ownership-aware uninstall](../scripts/installation/uninstall.py). They are
useful existing mechanisms, not authority to reclaim a native role from a
normal upgrade or to apply whole-pack removal semantics to one role. Today
whole-pack uninstall plans owned payload removal and registration edits
separately. A newly owned payload can have a retained compatible unowned
registration; that receipt combination needs a shared role-dependency decision
before any payload removal.

The missing piece is one coupled role transition plan and verified receiving, not
a second registry or installer. The current planner distinguishes payload
compatibility and registration compatibility, but neither alone proves
ownership of both. The pure receipt planner can classify the coupled proposal
from supplied observations, without executing or receiving that transition.
A version-one receipt digest does not establish historical physical-root
continuity; the ordinary transaction's exception recovery is not proof of
restart settlement after process loss.

### Bounded transition contract

**Invariant:** for a selected role at an admitted provider and installation scope,
only positively authorized, verified fresh creations or positively owned or
explicitly selected current content required by that transition may change.
The resulting role file, selected registration and receipt must agree;
unrelated content, valid user choices and unresolved prior claims
must survive. Merely discovering a role, matching stock bytes or seeing a
receipt cannot acquire authority. An unproven selected transition remains
unsettled without stopping independently admissible work.

Extend the existing role planner and receipt projection rather than duplicating
the manifest or adding another receipt. Plan against the union of desired source
roles and prior recorded role claims. Bind the logical role identity, selected
scope, current storage owner, exact payload, parsed registration and selected
configuration bytes, and the receipt preimage. Keep payload and registration
ownership separate where they genuinely differ. Use the manifest/policy as the
desired contract, not as history; the existing role resolver remains the selector.
A missing record is not a claim, a matching record is not storage authority,
and a changed name is not a proved successor. Do not grant broad ownership of a
configuration file to acquire one child table. Preserve existing source-pinned
migration rules while generalizing only the admitted ordinary transitions.

Use one selected-payload dependency decision for all receipt consumers that
update or retire native-role files, including the existing native-role part of
whole-pack uninstall; other uninstall behavior is unchanged. Before a payload
update, withdrawal or reclaim, obtain the actual parsed mapping targets of all
registrations that will remain, including unknown source names, unowned names
and aliases. Use the selected configuration's path semantics and existing
storage-owner bindings to compare the targets' physical identity, not just
their names or path strings. Include known, admitted peer configurations when
their independently bound logical role roots share the same physical storage.
Recheck the pertinent mapping and target witnesses before the payload effect
and at receiving. This is the bounded existing owner/consumer scope, not a
global project search or a new reference registry.

A payload update must remain compatible with its retained consumers and be
authorized for the actual shared-storage effect; unchanged compatible
registrations do not need to be re-owned. A preserved live reference blocks
physical retirement of that payload. An unresolved relevant peer or target
identity leaves only the affected shared payload effect unsettled; an
independently admitted safe mapping withdrawal or unrelated role transition
can still proceed. Preserve the surviving mappings, actual file and unsettled
ownership claim, and report that partial disposition truthfully.

| Selected transition | Proposed ordinary and refusal behavior |
| --- | --- |
| Create or repeat | Create genuinely missing desired members through the existing owner. Record only positively received creations; a compatible preexisting user file or mapping stays unowned and byte-exact. Exact repeated apply has no new effect. A missing half may be completed only if the retained half is compatible, present/absent status is verified, and the resulting pair is valid. |
| Legacy adoption | A separate explicitly approved exact-current selection of an ordinary exact stock role file and its canonical generated mapping can acquire the selected unchanged content after binding the actual storage and verifying the source contract. A digest is a precondition, not approval. Equal bytes alone do not authorize adoption; this bounded whole-file adoption does not acquire customized or ambiguous roles or user-owned controls. Missing or stale evidence leaves the existing role and mapping intact. |
| Owned update | Update only the exact owned current member whose required transition is authorized and whose historical storage authority is established. An unchanged compatible user-owned mapping need not block an owned payload update; a mapping change requiring unestablished authority holds that role instead of producing an incoherent pair. Preserve user pins and unrelated bytes; changed or incompatible claimed content stays preserved with its prior claim and reason. Explicit current replacement, where separately admitted, remains distinct from automatic historic ownership. |
| Delete or reclaim | Deletion is a selected withdrawal; reclaim is the same ownership-based removal for a prior role retired by an authorized source update, not a namespace sweep. Keep modified/customized pairs and unresolved claims; never remove a file still referenced by a preserved registration in the selected configuration, or deactivate a user-managed mapping merely because an authored role disappeared. For an admitted successor, verify the new role and mapping before retiring the old ones. Confirm absence and settle the applicable old claims only after receiving. |
| Shared feature and unrelated work | Preserve `multi_agent_v2` and other configuration/feature values that remaining roles or users depend on. A feature may be retired only through its existing independently owned scope, not because one role was removed. A conflict in one role does not authorize a wider hold or rewrite; use the smallest safely independent selected operation. |

### Owner-local delivery and recovery

1. Extend the pure planning and receipt-delta seam with the selected role
   outcome and existing ownership representation. Retain prior claims for
   unresolved or still-owned roles outside the desired catalog; do not drop
   them just because a renderer iterates current source names. A role claim
   must be received from the actual paired plan, not reconstructed by a
   whole-directory scan. For a historical receipt without independently
   established storage authority, use only an explicitly approved current
   selection where admitted; do not loosen the current default route or
   require a second approval for a genuinely qualified ordinary owned update.
2. Use the existing configuration storage selection, exact role-file writer,
   provider receipt writer lease and `_InstallTransaction`. Bind actual
   parent/leaf and linked-root identities through their supported owners.
   Cooperating writers with distinct known participating receipt domains
   must use existing supported owner coordination for the same actual shared
   payload or configuration effect through verified outcome receiving;
   recheck the selected beforeimages under that coordination. Independent
   work requires disjoint affected resources. If shared-effect coordination
   is unavailable, hold only that mutation, not preview or unrelated ordinary
   operations. No global lock or new coordination service is proposed.
   Preserve all unselected files and exact configuration bytes outside the
   admitted edit. Create a missing payload before publishing its new
   registration; for approved retirement, deactivate the exact owned mapping
   before retiring its now-unused payload. Read back the actual role and
   registration at their owner boundary, derive and publish the receipt only
   for received outcomes, then read back all three before commit. This is a
   proposed recoverable multi-file transaction, not a
   guarantee of atomic visibility to arbitrary readers.
3. Qualify failure and restart disposition separately from ordinary exception
   rollback. For a changed lifecycle transition in this proposed slice, bind
   an unresolved-operation identifier and durably retain the selected storage
   binding, role/registration and receipt beforeimages (including verified
   absence), relevant retained-consumer witnesses, and intended afterimages
   or retirement disposition before its first changed effect. An
   unacknowledged preparation cannot start that selected change. Reuse
   existing beforeimage custody, writer exclusion and operation-binding
   mechanisms. A no-op or preview starts no new
   mutating operation; unchanged supported routes keep their existing behavior.
   Preserve both useful images and the actual acknowledgment state while
   unsettled. After interruption, distinguish the original, a verified
   acknowledged intended result, partial persistence, and a foreign or
   uncertain replacement before retry or retirement. Settle the operation
   only after durable receipt of its verified outcome. Visible bytes, a
   commit flag or disappearance of a process do not settle an uncertain
   operation. The optional selected-skill Hot Ship journal has its own
   selected binding and does not qualify native-role restart recovery.
   Reuse durable owner support only after it proves this exact role,
   configuration and receipt transition; otherwise retain the unresolved
   operation and its evidence. No universal journal, new background service
   or optional Rust replacement is a prerequisite.

### Proposed acceptance and reuse

Reuse existing native-role Slice A tests and receipt-planning checks for
unchanged preflight, registration, linked storage, byte preservation, collision,
stock migration and rollback guarantees. A previous provider-free role
description/selection proves only the matching selector and installed inputs,
not adoption or removal. Use isolated ordinary fixtures at the actual owner
for the distinct missing cases below; choose new regression cases only where
existing checks would miss the changed contract.

| Scenario | Decisive observation on the exact candidate |
| --- | --- |
| Fresh, repeat, mixed ownership | Both file and mapping receive their intended current values; the receipt records only the actual acquired components. Repeat is a no-op. Compatible preexisting user choices and unrelated configuration bytes remain unchanged. |
| Current selection and owned upgrade | Approved exact legacy acquisition and valid recorded update succeed with actual afterimage/receipt readback. Wrong/stale selection, customized or nonordinary member, incompatible mapping or unresolved storage authority preserves the affected role and evidence; no implicit adoption. |
| Removed source role and explicit withdrawal | Only positively owned, unchanged, no-longer-referenced selected members and mappings retire; modified or foreign pairs and remaining references stay valid, with unresolved claims retained. Independent authorized role work proceeds. Exact old/desired identity and receipt readback distinguishes retirement from an omitted role. |
| Mixed ownership and shared payload consumers | Create an owned payload under a compatible unowned registration. For both selected retirement and whole-pack uninstall, preserve that payload, the unowned mapping and the unsettled payload claim. In a varied fixture include a foreign alias/name resolving to the same actual file and two known admitted peer configurations with different configuration paths but the same payload storage. An authorized compatible shared payload update preserves both live mappings; a conflicting or unresolved peer retains the payload. With either live mapping remaining, physical retirement stays unsettled; an independently authorized mapping withdrawal may still settle. An unshared, exact owned role update/retirement proceeds as the ordinary control. Read back the remaining actual mappings, payload bytes or absence, and receipt claims; do not infer a complete reference set from matching names or the receipt alone. |
| Exception and interrupted settlement | Verify durable selected binding, operation identity, beforeimages and intent ahead of the first changed effect. Inject failure at the materially changed role, configuration and receipt boundaries and verify existing rollback and preserved unowned content. Terminate an isolated admitted operation before and after its durable acknowledgment; on restart reconcile original, acknowledged new, partial and foreign states through the actual owner. Preserve unresolved evidence and require durable receiving for settlement; no blind replay or false completion. Preview and exact repeat create no extra mutating operation. |
| Coordination and target variants | Cooperating writers for the same actual affected resource serialize through verified receiving under existing owner coordination, including distinct receipt domains bound to shared physical payload/control effects. Two competing admitted operations with conflicting intended afterimages cannot both settle from the same stale beforeimage; the later operation observes the settled result and replans or refuses. Disjoint effects proceed; unavailable shared coordination holds only the affected mutation. A retargeted or stale selected binding does not authorize writes. Check the relevant supported global/project and Windows/POSIX or linked-storage differences through the existing owner; do not generalize a simulated result to an unqualified platform. |

Acceptance requires exact source plus the changed physical owner outcomes,
including interrupted settlement, for the selected supported slice.
Installation receipt, registered role, provider-free receiving, and observed
provider execution remain different facts. No model call, SDK provisioning,
hook registration change, publication or real profile modification is authorized
by this proposal. Independent design review precedes implementation.

## Terms and Abbreviations

- Provider receipt: the version-one Orchestrarium record of claimed artifact paths and content digests.
- SDK: Software Development Kit; here, the existing SDK integration branch supplying the shared source contracts.
- SHA-256: Secure Hash Algorithm with a 256-bit digest; a content fingerprint, not proof of consent or storage identity.
- Legacy route: the existing update path for an artifact without a claimed receipt entry.
- Projection: an in-memory record after applying validated entry changes, without filesystem mutation.
- Layout: the receipt's claim about the installation arrangement; its absence must not be converted into a claim.
- Storage authority: independently established permission and identity continuity for the actual target, beyond its logical path or matching bytes.

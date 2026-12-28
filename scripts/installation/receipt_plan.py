"""Pure semantic receipt deltas, never acquisition authority or persisted receipts.

The existing physical transaction must separately receive every outstanding
requirement before applying content and receipt together. This module performs
no I/O, invents no storage binding, and never calls the layout-asserting encoder.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
import tomllib

from .clients import get_client
from . import configuration, ownership


@dataclass(frozen=True)
class Outcome:
    path: str
    kind: str  # file or block
    before: bytes | None
    after: bytes | None
    intent: str = "update"  # update, create, adopt, remove, replace
    adoption_sha256: str | None = None
    adoption_span: tuple[int, int] | None = None


@dataclass(frozen=True)
class ArtifactPlan:
    path: str
    route: str
    before_sha256: str | None
    after_sha256: str | None
    reason: str
    requirements: tuple[str, ...]


@dataclass(frozen=True)
class Change:
    category: str
    path: str
    expected_json: str | None
    proposed_json: str | None


@dataclass(frozen=True)
class ReceiptPlan:
    provider: str
    scope: str
    receipt_sha256: str | None  # None means absent, never an empty record.
    artifacts: tuple[ArtifactPlan, ...]
    changes: tuple[Change, ...]


def _digest(value: bytes | None) -> str | None:
    return None if value is None else hashlib.sha256(value).hexdigest()


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _record(payload, provider, scope):
    get_client(provider)
    if scope not in {"global", "project"}:
        raise ValueError("E_RECEIPT_PLAN_SCOPE")
    if payload is not None and type(payload) is not bytes:
        raise ValueError("E_RECEIPT_PLAN_INPUT")
    return (ownership.decode_record(payload, provider, scope) if payload is not None
            else {"schema": ownership.SCHEMA, "provider": provider, "scope": scope, "files": {}})


def _index(record):
    result = {}
    for category in ("files", "configs"):
        for path, spec in record.get(category, {}).items():
            result[path.casefold()] = (category, path, spec)
    for path in record.get("directories", []):
        result[path.casefold()] = ("directories", path, None)
    return result


def _block(payload: bytes, kind, context):
    text = payload.decode("utf-8")
    bounds = configuration.owned_block(text, kind, context)
    if bounds is None:
        raise ValueError("missing managed block")
    return text, bounds, configuration.block_digest(text, kind, context)


def _same_outside(before, after, old, new):
    if before[:old[0]] != after[:new[0]] or before[old[1]:] != after[new[1]:]:
        raise ValueError("outside text changed")


def _legacy_selection(before, after, bounds, span, context, document_digest):
    # Renderer and planner use one exact-current boundary contract. The digest
    # is still only a precondition, never evidence of permission or acquisition.
    start, end = configuration.validate_selected_document(
        before, "codex", context, document_digest=document_digest, span=span)
    suffix = before[end:]
    replacement_end = len(after) - len(suffix)
    if (replacement_end < bounds[1] or after[:start] != before[:start]
            or after[replacement_end:] != suffix or bounds[0] != start
            or after[bounds[1]:replacement_end] not in {"", "\n"}):
        raise ValueError("outside reviewed span changed")


def _proposed_spec(outcome, claim, block_kind, context):
    """Validate the rendered outcome, not the caller's right to publish it."""
    if outcome.after is None and outcome.intent != "remove":
        raise ValueError("missing rendered outcome")
    if outcome.kind == "file":
        if outcome.intent == "remove":
            if outcome.after is not None:
                raise ValueError("file removal still has content")
            return None
        return _digest(outcome.after)
    if outcome.intent == "remove":
        before = outcome.before.decode("utf-8")
        expected = configuration.remove_owned_block(before, block_kind, claim["sha256"], context)
        if outcome.after is None or outcome.after.decode("utf-8") != expected:
            raise ValueError("outside removed block changed")
        return None
    after, new, digest = _block(outcome.after, block_kind, context)
    before = None if outcome.before is None else outcome.before.decode("utf-8")
    if outcome.intent == "create":
        if before is None:
            if new[0] != 0 or after[new[1]:] not in {"", "\n"}:
                raise ValueError("invalid created document")
        else:
            if configuration.owned_block(before, block_kind, context) is not None:
                raise ValueError("creation would adopt existing block")
            if new[0] != 0 or after[new[1]:] not in {"\n\n" + before, "\n" + before}:
                raise ValueError("creation changed original document")
    elif outcome.intent == "replace":
        selected = configuration.validate_selected_document(
            before, block_kind, context, document_digest=outcome.adoption_sha256,
            span=outcome.adoption_span)
        # The new frame must be strict too; malformed marker prefixes outside
        # an otherwise valid pair are not a valid rendered replacement.
        configuration.validate_selected_document(
            after, block_kind, context, document_digest=_digest(outcome.after), span=new)
        old = configuration.owned_block(before, block_kind, context)
        if old is not None:
            _same_outside(before, after, selected, new)
        else:
            _legacy_selection(before, after, new, selected, context,
                              outcome.adoption_sha256)
    elif outcome.intent == "adopt":
        old = configuration.owned_block(before, block_kind, context)
        if old is not None:
            if outcome.adoption_span is not None and outcome.adoption_span != old:
                raise ValueError("adoption selection differs from marked block")
            _same_outside(before, after, old, new)
        elif block_kind == "codex":
            _legacy_selection(before, after, new, outcome.adoption_span, context,
                              outcome.adoption_sha256)
        else:
            raise ValueError("unmarked adoption is not qualified for this document")
    else:
        old = configuration.owned_block(before, block_kind, context)
        _same_outside(before, after, old, new)
    return {"kind": "block", "blockKind": block_kind, "sha256": digest}


def plan_changes(receipt: bytes | None, provider: str, scope: str,
                 outcomes: tuple[Outcome, ...], document_context) -> ReceiptPlan:
    """Return conditional per-artifact deltas while retaining legacy behavior."""
    record = _record(receipt, provider, scope)
    client, index = get_client(provider), _index(record)
    artifacts, changes, seen = [], [], set()
    for item in outcomes:
        if (type(item) is not Outcome or item.kind not in {"file", "block"}
                or item.intent not in {"update", "create", "adopt", "remove", "replace"}
                or item.before is not None and type(item.before) is not bytes
                or item.after is not None and type(item.after) is not bytes):
            raise ValueError("E_RECEIPT_PLAN_OUTCOME")
        ownership.validate_path(item.path, provider, scope)
        key = item.path.casefold()
        if key in seen:
            raise ValueError("E_RECEIPT_PLAN_ALIAS")
        seen.add(key)
        category = "files" if item.kind == "file" else "configs"
        block_kind = client["documents"][scope].get(item.path)
        if (item.kind == "file" and not any(item.path.startswith(root + "/") for root in client["payload_roots"])
                or item.kind == "block" and block_kind is None):
            raise ValueError("E_RECEIPT_PLAN_ARTIFACT")
        existing = index.get(key)
        if existing is not None and (existing[0] != category or existing[1] != item.path):
            raise ValueError("E_RECEIPT_PLAN_ALIAS")
        claim = existing[2] if existing is not None else None
        if item.intent not in {"adopt", "replace"} and (item.adoption_sha256 is not None or item.adoption_span is not None):
            raise ValueError("E_RECEIPT_PLAN_UNUSED_SELECTION")
        def result(route, reason, requirements=()):
            return ArtifactPlan(item.path, route, _digest(item.before), _digest(item.after),
                                reason, tuple(requirements))
        if claim is None and item.intent == "update":
            artifacts.append(result("legacy", "No claimed entry; no ownership acquired."))
            continue
        if claim is None and item.intent == "remove":
            artifacts.append(result("preserve", "Unrecorded removal is not planned."))
            continue
        try:
            if item.intent == "replace":
                # Exact-current selection is separate from historical ownership.
                # Its digest is a precondition, never approval or a capability.
                if item.kind == "file" and item.adoption_span is not None:
                    raise ValueError("selected replacement requires a complete file")
                if item.kind == "block" and (provider != "codex" or block_kind != "codex"):
                    raise ValueError("selected replacement requires a Codex document")
                if item.before is None or item.adoption_sha256 != _digest(item.before):
                    raise ValueError("selected replacement preimage changed")
            elif claim is not None:
                if item.intent != "update" and item.intent != "remove":
                    raise ValueError("creation or adoption cannot override a claim")
                if item.before is None:
                    raise ValueError("claimed artifact missing")
                actual = (_digest(item.before) if item.kind == "file"
                          else _block(item.before, block_kind, document_context)[2])
                expected = claim if item.kind == "file" else claim["sha256"]
                if actual != expected:
                    raise ValueError("claimed artifact changed")
            elif item.intent == "create":
                if item.kind == "file" and item.before is not None:
                    raise ValueError("file creation would adopt existing bytes")
                if item.adoption_sha256 is not None or item.adoption_span is not None:
                    raise ValueError("unexpected creation selection")
            elif item.intent == "adopt":
                if (item.adoption_span is not None and
                        (type(item.adoption_span) is not tuple or len(item.adoption_span) != 2
                         or any(type(index) is not int for index in item.adoption_span))):
                    raise ValueError("invalid adoption selection")
                if item.before is None or item.adoption_sha256 != _digest(item.before):
                    raise ValueError("reviewed artifact preimage changed")
                if item.kind == "file" and item.adoption_span is not None:
                    raise ValueError("file adoption requires complete preimage")
            proposed = _proposed_spec(item, claim, block_kind, document_context)
        except (ValueError, RuntimeError, KeyError) as error:
            artifacts.append(result("preserve", str(error)))
            continue
        requirements = ["artifact-and-receipt-currentness", "atomic-owner-commit-and-rollback"]
        if item.intent == "replace":
            requirements.extend(("exact-current-replacement-approval", "selected-storage-acquisition"))
        elif claim is not None:
            requirements.append("historical-storage-authority")
        elif item.intent == "adopt":
            requirements.extend(("exact-user-adoption-approval", "selected-storage-acquisition"))
        else:
            requirements.append("fresh-creation-acquisition")
        route = {"update": "recorded-proposal", "create": "creation-proposal",
                 "adopt": "adoption-proposal", "remove": "removal-proposal",
                 "replace": "selected-replacement-proposal"}[item.intent]
        artifacts.append(result(route, "Semantic proposal only; acquisition is outstanding.", requirements))
        changes.append(Change(category, item.path, None if claim is None else _json(claim),
                              None if proposed is None else _json(proposed)))
    plan = ReceiptPlan(provider, scope, _digest(receipt), tuple(artifacts), tuple(changes))
    apply_delta(receipt, plan)  # Validate combined aliases and schema, without persistence.
    return plan


def apply_delta(receipt: bytes | None, plan: ReceiptPlan) -> dict | None:
    """Apply only to an in-memory record; preserve layout, never call encoder."""
    if type(plan) is not ReceiptPlan:
        raise ValueError("E_RECEIPT_PLAN_STALE")
    record = _record(receipt, plan.provider, plan.scope)
    if _digest(receipt) != plan.receipt_sha256:
        raise ValueError("E_RECEIPT_PLAN_STALE")
    if not plan.changes:
        return record if receipt is not None else None
    seen = set()
    for change in plan.changes:
        if type(change) is not Change or change.category not in {"files", "configs"}:
            raise ValueError("E_RECEIPT_PLAN_CHANGE")
        ownership.validate_path(change.path, plan.provider, plan.scope)
        if change.path.casefold() in seen:
            raise ValueError("E_RECEIPT_PLAN_ALIAS")
        seen.add(change.path.casefold())
        entries = record.setdefault(change.category, {})
        old = entries.get(change.path)
        if (None if old is None else _json(old)) != change.expected_json:
            raise ValueError("E_RECEIPT_PLAN_STALE")
        if change.proposed_json is None:
            if old is None:
                raise ValueError("E_RECEIPT_PLAN_STALE")
            del entries[change.path]
        else:
            entries[change.path] = json.loads(change.proposed_json)
    return ownership.validate_record(record, plan.provider, plan.scope)


def serialize_delta(receipt: bytes | None, plan: ReceiptPlan) -> bytes | None:
    """Return candidate bytes only; no persistence or acquisition authority.

    A no-op preserves the original receipt exactly, including its absence.
    Capacity validation happens before any future owner starts writing.
    """
    record = apply_delta(receipt, plan)
    if not plan.changes:
        return receipt
    return ownership.serialize_record(record, plan.provider, plan.scope)


@dataclass(frozen=True)
class NativeRoleDesired:
    name: str
    description: str
    config_file: str
    payload: bytes


@dataclass(frozen=True)
class NativeRoleReference:
    """An owner-supplied mapping target observation, not a storage binding."""
    configuration: str
    name: str
    target_identity: str | None
    possible_payload_paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class NativeRoleFileObservation:
    before: bytes | None
    available: bool
    identity: str | None
    references: tuple[NativeRoleReference, ...] = ()
    references_complete: bool = False
    compatible_with_desired: bool = False
    retained_update_compatible: bool = False


@dataclass(frozen=True)
class NativeRoleComponentPlan:
    key: str
    ownership: str
    route: str
    reason: str
    retained_references: tuple[NativeRoleReference, ...] = ()
    unresolved_references: tuple[NativeRoleReference, ...] = ()
    references_complete: bool = False
    before_sha256: str | None = None
    desired_sha256: str | None = None
    recorded_sha256: str | None = None
    physical_identity: str | None = None
    # Known selected logical members of one physical effect, not separate
    # write authorizations. Identical proposals describe one shared effect.
    shared_effect_paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class NativeRolePlan:
    """Semantic observations and conditional proposals; no receipt deltas."""
    scope: str
    receipt_sha256: str | None
    config_sha256: str | None
    configuration_identity: str
    config_known: bool
    files: tuple[NativeRoleComponentPlan, ...]
    mappings: tuple[NativeRoleComponentPlan, ...]


def _native_component_ownership(current, claimed, known: bool) -> str:
    if not known:
        return "unobserved"
    if current is None:
        return "unrecorded-absent" if claimed is None else "recorded-absent"
    if claimed is None:
        return "unrecorded-present"
    return "recorded-current" if current == claimed else "recorded-drift"


def _native_component(key, current, claimed, desired, known, compatible=False):
    state = _native_component_ownership(current, claimed, known)
    if state in {"unobserved", "recorded-absent"}:
        route, reason = "unresolved", "Current ownership or observation is incomplete."
    elif state == "recorded-drift":
        if desired is not None and (current == desired or compatible):
            route, reason = "preserve-compatible", "Retain changed compatible content and prior claim."
        else:
            route, reason = "unresolved", "Recorded preimage differs; retain content and prior claim."
    elif desired is None:
        if state == "recorded-current":
            route, reason = "retirement-proposal", "Exact recorded member is a retirement candidate."
        else:
            route, reason = "preserve", "Unrecorded content is not selected for retirement."
    elif current == desired:
        route, reason = "unchanged", "Current content matches; acquire nothing."
    elif state == "unrecorded-absent":
        route, reason = "creation-proposal", "Observed absence; fresh acquisition remains required."
    elif state == "recorded-current":
        route, reason = "update-proposal", "Exact recorded preimage; storage authority remains required."
    elif compatible:
        route, reason = "preserve-compatible", "Retain compatible unowned content."
    else:
        route, reason = "unresolved", "Existing unowned content is not a replacement selection."
    return NativeRoleComponentPlan(key, state, route, reason)


def _held_native(row, reason):
    return replace(row, route="unresolved", reason=reason)


def plan_native_roles(receipt: bytes | None, scope: str,
                      desired: tuple[NativeRoleDesired, ...], config_before: bytes | None,
                      config_identity: str, observed_files: dict[str, NativeRoleFileObservation],
                      *, config_known: bool = True,
                      compatible_mappings: tuple[str, ...] = ()) -> NativeRolePlan:
    """Classify selected role files and mappings without authorizing any effect.

    The caller supplies actual configuration bytes, selected file observations,
    opaque physical identities and the existing owner's bounded reference
    observations. Local mapping targets are reconciled with the actual parsed
    configuration; peer evidence is scoped to the observed shared payload.
    An incomplete reference is distinct from absence. This function does not
    resolve paths, acquire storage, adopt, delete, coordinate writers, or
    produce a new receipt. All effect proposals still require the existing
    owner, exact currentness, authority, durable receiving and rollback.
    """
    record = _record(receipt, "codex", scope)
    config_path = get_client("codex")["native_config"]
    root = config_path.rsplit("/", 1)[0]
    file_prefix = root + "/agents/"
    if (type(config_known) is not bool or not isinstance(config_identity, str)
            or not config_identity or (config_before is not None and type(config_before) is not bytes)
            or not config_known and config_before is not None or type(desired) is not tuple
            or type(observed_files) is not dict):
        raise ValueError("E_RECEIPT_PLAN_NATIVE_INPUT")
    desired_mappings, desired_files = {}, {}
    for item in desired:
        if type(item) is not NativeRoleDesired or type(item.payload) is not bytes:
            raise ValueError("E_RECEIPT_PLAN_NATIVE_INPUT")
        if item.name in desired_mappings:
            raise ValueError("E_RECEIPT_PLAN_ALIAS")
        fields = {"description": item.description, "config_file": item.config_file}
        ownership.validate_config(config_path, {"kind": "native-roles", "roles": {item.name: fields}},
                                  "codex", scope)
        path = root + "/" + item.config_file
        digest = _digest(item.payload)
        if path in desired_files and desired_files[path] != digest:
            raise ValueError("E_RECEIPT_PLAN_ALIAS")
        desired_mappings[item.name] = fields
        desired_files[path] = digest

    claimed_config = record.get("configs", {}).get(config_path)
    native_claim = claimed_config is not None and claimed_config["kind"] == "native-roles"
    claimed_mappings = claimed_config["roles"] if native_claim else {}
    def native_file(path):
        return path.startswith(file_prefix) and "/" not in path[len(file_prefix):] and path.endswith(".toml")
    claimed_files = {path: digest for path, digest in record["files"].items() if native_file(path)}
    paths = set(desired_files) | set(claimed_files)
    paths.update(root + "/" + fields["config_file"] for fields in claimed_mappings.values())
    # A path collision is not identity evidence or permission to change either name.
    folded = {}
    for path in paths:
        folded.setdefault(path.casefold(), []).append(path)
    aliases = {path for group in folded.values() if len(group) > 1 for path in group}
    actual = {}
    if config_known and config_before is not None:
        try:
            actual = tomllib.loads(config_before.decode("utf-8")).get("agents", {})
            if type(actual) is not dict:
                raise ValueError("Invalid native mappings")
        except (ValueError, UnicodeError):
            config_known, actual = False, {}

    identity_paths = {}
    for path, observation in observed_files.items():
        if (not isinstance(path, str) or not native_file(path)
                or type(observation) is not NativeRoleFileObservation
                or any(type(value) is not bool for value in (
                    observation.available, observation.references_complete,
                    observation.compatible_with_desired, observation.retained_update_compatible))
                or observation.before is not None and type(observation.before) is not bytes
                or not observation.available and observation.before is not None
                or observation.identity is not None and (
                    not isinstance(observation.identity, str) or not observation.identity)
                or type(observation.references) is not tuple):
            raise ValueError("E_RECEIPT_PLAN_NATIVE_OBSERVATION")
        ownership.validate_path(path, "codex", scope)
        if observation.identity is not None:
            identity_paths.setdefault(observation.identity, set()).add(path)
    inconsistent_identities = {identity for identity, members in identity_paths.items()
                               if len({observed_files[member].before for member in members
                                       if observed_files[member].available}) > 1}
    files, mappings = {}, {}
    for path in sorted(paths):
        observation = observed_files.get(path)
        known = observation is not None and observation.available
        current = _digest(observation.before) if known else None
        row = _native_component(path, current, claimed_files.get(path), desired_files.get(path),
                                known, compatible=known and observation.compatible_with_desired)
        files[path] = replace(row, before_sha256=current, desired_sha256=desired_files.get(path),
                              recorded_sha256=claimed_files.get(path),
                              physical_identity=observation.identity if known else None)
        if path in aliases:
            files[path] = _held_native(files[path], "Aliased logical payload paths.")

    for name in sorted(set(desired_mappings) | set(claimed_mappings)):
        current, wanted = actual.get(name), desired_mappings.get(name)
        compatible = (name in compatible_mappings and isinstance(current, dict) and wanted is not None
                      and current.get("config_file") == wanted["config_file"])
        row = _native_component(name, current, claimed_mappings.get(name), wanted,
                                config_known, compatible=compatible)
        if claimed_config is not None and not native_claim and row.route not in {"unchanged", "preserve-compatible"}:
            row = _held_native(row, "Existing configuration claim has a different ownership kind.")
        if row.route == "retirement-proposal":
            path = root + "/" + claimed_mappings[name]["config_file"]
            if files[path].ownership == "recorded-current" and path not in aliases:
                row = replace(row, route="withdrawal-proposal",
                              reason="Conditional withdrawal of an exact recorded mapping.")
            else:
                row = _held_native(row, "The associated role payload is not presently recorded-current.")
        mappings[name] = row

    # The owner supplies targets, including unknown names and peers. A local
    # name's presence in the config is not proof of a resolved physical target.
    local = {}
    shared = {}
    unknown_by_path = {}
    for carrier_path, observation in observed_files.items():
        if type(observation) is not NativeRoleFileObservation:
            raise ValueError("E_RECEIPT_PLAN_NATIVE_OBSERVATION")
        for ref in observation.references:
            if (type(ref) is not NativeRoleReference
                    or not isinstance(ref.configuration, str) or not ref.configuration
                    or not isinstance(ref.name, str) or not ref.name
                    or ref.target_identity is not None and (
                        not isinstance(ref.target_identity, str) or not ref.target_identity)
                    or type(ref.possible_payload_paths) is not tuple
                    or any(not isinstance(path, str) for path in ref.possible_payload_paths)):
                raise ValueError("E_RECEIPT_PLAN_NATIVE_REFERENCE")
            if ref.configuration == config_identity:
                local.setdefault(ref.name, set()).add(ref)
            if ref.target_identity is not None:
                shared.setdefault(ref.target_identity, set()).add(ref)
            elif ref.possible_payload_paths or observation.identity is None:
                # An explicit uncertain target belongs to the named paths,
                # independently of which observation carried that evidence.
                for possible in ref.possible_payload_paths or (carrier_path,):
                    unknown_by_path.setdefault(possible, set()).add(ref)
            else:
                shared.setdefault(observation.identity, set()).add(ref)

    effect_routes = {"creation-proposal", "update-proposal", "retirement-proposal"}
    intentions = {path: row.route for path, row in files.items() if row.route in effect_routes}
    for path, row in tuple(files.items()):
        observation = observed_files.get(path)
        identity = observation.identity if observation is not None else None
        physical_paths = identity_paths.get(identity, {path})
        selected_paths = physical_paths & paths
        wanted_names = {name for name, spec in desired_mappings.items()
                        if root + "/" + spec["config_file"] in selected_paths}
        if row.route in {"creation-proposal", "update-proposal"} and any(
                mappings[name].route == "unresolved" for name in wanted_names):
            row = _held_native(row, "A required mapping transition remains unresolved.")
        if row.route not in {"update-proposal", "retirement-proposal"}:
            files[path] = row
            continue
        candidates = set(shared.get(identity, ()))
        for possible in physical_paths:
            candidates.update(unknown_by_path.get(possible, ()))
        # Check actual local mapping coverage, not only selected role names.
        unresolved = set()
        for name, fields in actual.items():
            if not isinstance(fields, dict) or "config_file" not in fields:
                continue
            refs = local.get(name, ())
            if len(refs) != 1:
                unresolved.add(NativeRoleReference(config_identity, name, None))
                continue
            ref, = refs
            directly_named = any(fields.get("config_file") == member[len(root) + 1:]
                                 for member in physical_paths)
            if ref.target_identity is None:
                if (directly_named or not ref.possible_payload_paths
                        or not physical_paths.isdisjoint(ref.possible_payload_paths)):
                    unresolved.add(ref)
            elif ref.target_identity == identity:
                candidates.add(ref)
            elif directly_named:
                # A directly named target with conflicting physical evidence
                # cannot establish absence of a live reference.
                unresolved.add(ref)
        retained = set()
        for ref in candidates:
            if ref.target_identity != identity or identity is None:
                if not ref.possible_payload_paths or not physical_paths.isdisjoint(ref.possible_payload_paths):
                    unresolved.add(ref)
            elif ref.configuration == config_identity:
                if ref.name not in actual or not isinstance(actual[ref.name], dict) or "config_file" not in actual[ref.name]:
                    unresolved.add(ref)
                elif ref.name not in mappings or mappings[ref.name].route != "withdrawal-proposal":
                    retained.add(ref)
            else:
                retained.add(ref)
        def order(ref):
            return (ref.configuration != config_identity, ref.configuration, ref.name,
                    ref.target_identity or "", ref.possible_payload_paths)
        views = tuple(observed_files[member] for member in physical_paths)
        consistent = identity not in inconsistent_identities
        complete = (config_known and bool(identity) and observation.references_complete
                    and not unresolved and consistent
                    and all(view.available and view.references_complete for view in views))
        row = replace(row, retained_references=tuple(sorted(retained, key=order)),
                      unresolved_references=tuple(sorted(unresolved, key=order)),
                      references_complete=complete)
        if not consistent:
            row = _held_native(row, "Physical payload observations disagree.")
        elif not complete:
            row = _held_native(row, "Physical consumer observation is incomplete.")
        elif row.route == "retirement-proposal" and retained:
            row = _held_native(row, "A preserved mapping still references this payload.")
        elif row.route == "update-proposal" and not observation.retained_update_compatible and any(
                ref.configuration != config_identity or ref.name not in wanted_names for ref in retained):
            row = _held_native(row, "Compatibility of retained shared consumers is unresolved.")
        files[path] = row

    # A proven physical identity can serve multiple selected logical claims.
    # Their payload effects cannot settle separately or contradict one another.
    # Keep mapping dispositions independent, including a safe old withdrawal.
    for identity, physical_paths in identity_paths.items():
        members = tuple(sorted(physical_paths & paths))
        if len(members) > 1:
            for member in members:
                files[member] = replace(files[member], shared_effect_paths=members)
        changed = tuple(member for member in members if member in intentions)
        proposed_images = {None if intentions[member] == "retirement-proposal"
                           else files[member].desired_sha256 for member in changed}
        retained_images = {files[member].before_sha256 for member in members
                           if files[member].route in {"unchanged", "preserve", "preserve-compatible"}}
        if identity in inconsistent_identities:
            reason = "Physical payload observations disagree."
        elif len(proposed_images) > 1:
            reason = "Selected shared payload has conflicting proposed afterimages."
        elif proposed_images and not retained_images.issubset(proposed_images):
            reason = "A selected preserved member needs its current shared payload image."
        elif any(files[member].route == "unresolved" for member in members):
            reason = "A shared physical effect has an unresolved selected member."
        else:
            continue
        for member in changed:
            if files[member].route in effect_routes:
                files[member] = _held_native(files[member], reason)

    for name, wanted in desired_mappings.items():
        row = mappings[name]
        path = root + "/" + wanted["config_file"]
        if row.route not in {"creation-proposal", "update-proposal"}:
            continue
        observation = observed_files.get(path)
        if observation is not None and observation.identity in inconsistent_identities:
            mappings[name] = _held_native(row, "The needed physical payload observations disagree.")
        elif files[path].route == "unresolved" and not (
                observation is not None and observation.available and observation.before is not None
                and (_digest(observation.before) == desired_files[path] or observation.compatible_with_desired)):
            mappings[name] = _held_native(row, "The needed payload transition remains unresolved.")
    return NativeRolePlan(scope, _digest(receipt), _digest(config_before), config_identity, config_known,
                          tuple(files[path] for path in sorted(files)),
                          tuple(mappings[name] for name in sorted(mappings)))

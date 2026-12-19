"""Lossless, selected-client legacy link conversion; no install or adoption.

Conversion is an explicit transaction before normal installation. It preserves
all copied user data and never grants uninstall ownership over unreceipted files.
"""

from contextlib import ExitStack
import hashlib
import stat
from pathlib import Path


def _is_link(path):
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(metadata.st_mode) or bool(
        getattr(metadata, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def _bound_synced_layout(backend, root, anchor, provider, mode):
    """Admit only a selected global consumer rooted beside its canonical owner."""
    roots = backend.get_client(provider)["legacy_shared_roots"]
    if mode != "global" or len(roots) != 1:
        return None
    logical, dependency = map(Path, roots[0])
    target, shared = anchor / logical, anchor / dependency
    if not (_is_link(target) and _is_link(shared.parent)):
        return None
    authority = backend._linked_runtime_subroots_module(root).LinkedRuntimeSubrootAuthority

    def bind(path, context):
        # Report the rejected binding, never infer its cause from exception text.
        try:
            owner = authority.bind(path, scope=mode, trusted_global_roots=(path,))
        except ValueError as exc:
            # The authority wraps link I/O errors once. Preserve the safe
            # filesystem diagnostic without looking at exception text.
            cause = BaseException.__cause__.__get__(exc)
            if type(exc) is ValueError and issubclass(type(cause), OSError):
                raise cause from None
            raise backend._InstallFailure("E_PROVIDER_PROJECTION_MIGRATION_COLLISION", context) from exc
        if owner is None:
            raise backend._InstallFailure("E_PROVIDER_PROJECTION_MIGRATION_COLLISION", context)
        return owner

    source_owner = bind(shared.parent, "migration-source-root")
    target_owner = bind(target, "migration-target-root")
    source_root = source_owner.resolved_root / shared.name
    backing = source_owner.resolved_root
    for _ in dependency.parent.parts:
        backing = backing.parent
    if (source_owner.resolved_root != backing / dependency.parent
        or target_owner.resolved_root != backing / logical
        or backend._contains_reparse(source_root)
        or not source_root.is_dir()):
        raise backend._InstallFailure("E_PROVIDER_PROJECTION_MIGRATION_COLLISION", "migration-backing-roots")
    return target_owner, source_owner, source_root


def plan(backend, anchor, provider, *, linked=None):
    result = []
    roots = [(anchor / logical, anchor / dependency)
             for logical, dependency in backend.get_client(provider)["legacy_shared_roots"]]
    if linked is not None:
        target_owner, _source_owner, source_root = linked
        roots = [(target_owner.resolved_root, source_root)]
    for target, shared in roots:
        # Scan ordinary roots, or exactly bound physical roots. An old whole
        # root alias remains one candidate and is not traversed in discovery.
        if backend._contains_reparse(target.parent):
            raise ValueError("E_PROVIDER_PROJECTION_MIGRATION_COLLISION: linked parent")
        candidates = [target]
        if target.is_dir() and not _is_link(target):
            candidates = sorted(target.iterdir())
        for candidate in candidates:
            if not _is_link(candidate):
                continue
            source = candidate.resolve(strict=True)
            if (backend._contains_reparse(shared) or not shared.is_dir()
                or not source.is_dir()
                or not (source == shared or source.parent == shared)):
                raise ValueError("E_PROVIDER_PROJECTION_MIGRATION_COLLISION: unexpected referent")
            if linked is not None and (source.parent != shared or source.name != candidate.name):
                raise ValueError("E_PROVIDER_PROJECTION_MIGRATION_COLLISION: unexpected inner referent")
            if any(_is_link(member) for member in source.rglob("*")):
                raise ValueError("E_PROVIDER_PROJECTION_MIGRATION_COLLISION: nested link")
            digest = backend._tree_sha256(source, ignore_runtime_cache=True)
            if digest is None:
                raise ValueError("E_PROVIDER_PROJECTION_MIGRATION_COLLISION: invalid source tree")
            result.append((candidate, source, digest))
    return result



def _receipt_roots(backend, anchor, provider, linked):
    client = backend.get_client(provider)
    skills = (anchor / client["canonical_runtime"]).parent
    sources = {anchor / source for _target, source in client["legacy_shared_roots"]}
    if skills in sources:
        return None, sources  # Retiring a source owner's alias does not write its map.
    if linked is not None:
        target_owner, _source_owner, source_root = linked
        return target_owner.resolved_root, {source_root}
    return skills, sources


def receipt_plan(backend, skills, sources, entries):
    """Carry only the old receipts whose same-named skill links were converted."""
    converted = {target.name: source for target, source, _digest in entries
                 if target.parent == skills and source.parent in sources
                 and target.name == source.name and source.parent != skills}
    if not converted:
        return []  # Whole-root copies already carry receipts; retired aliases own no new copy.
    parents = {source.parent for source in converted.values()}
    if len(parents) != 1:
        raise ValueError("E_PROVIDER_PROJECTION_MIGRATION_COLLISION: mixed receipt owners")
    source_root = next(iter(parents))
    receipts = []
    if "lead" in converted:
        source = source_root / backend._LEAD_RECEIPT_NAME
        prior = backend._read_lead_receipt(source)
        if prior is not None:
            if backend._lead_receipt_identity_v2(prior, converted["lead"]) != backend._tree_sha256(converted["lead"], ignore_runtime_cache=True):
                raise ValueError("E_CANONICAL_LEAD_RECEIPT_DRIFT")
            receipts.append((source, skills / source.name, prior[0], prior[0]))
    source = source_root / backend._NONLEAD_RECEIPT_NAME
    prior = backend._read_nonlead_receipt(source)
    if prior is not None:
        selected = {}
        for name, value in prior.entries:
            if name not in converted:
                continue
            if isinstance(value, str):
                # Legacy receipts identify a whole authenticated factory tree,
                # not a member manifest. Qualification returns its strong hash.
                backend._qualify_legacy_tree(name, converted[name], value)
            else:
                observed = dict(backend._stage_tree_manifest(converted[name], ignore_runtime_cache=True))
                if any(observed.get(path) != digest for path, digest in value):
                    raise ValueError("E_CANONICAL_SKILLS_RECEIPT_DRIFT")
            selected[name] = value if isinstance(value, str) else {"members": dict(value)}
        if selected:
            payload = backend._nonlead_receipt_bytes(selected, schema=prior.schema)
            receipts.append((source, skills / source.name, prior.payload, payload))
    for _source, target, _before, payload in receipts:
        if _is_link(target) or target.exists() and (not target.is_file() or target.read_bytes() != payload):
            raise ValueError("E_PROVIDER_PROJECTION_MIGRATION_COLLISION: existing receipt")
    return receipts


def run(backend, root, provider, args):
    mode, target, project = backend._target(provider, args)
    anchor = target.parent if mode == "global" else project
    linked = _bound_synced_layout(backend, root, anchor, provider, mode)
    selected = {} if linked is None else {"linked": linked}
    entries = plan(backend, anchor, provider, **selected)
    effect_anchor, logical_anchor = anchor, anchor
    if linked is not None:
        target_owner, source_owner, source_root = linked
        effect_anchor, logical_anchor = target_owner.resolved_root, target_owner.logical_root
        target_owner.assert_current()
        source_owner.assert_current()
    apply = bool(args.apply and not args.dry_run)
    if not entries:
        print("RESULT: no selected legacy skill links; nothing changed")
        return 0
    skills, source_roots = _receipt_roots(backend, anchor, provider, linked)
    # Always serialize a change to this provider's namespace. A materialized
    # inner leaf also changes the physical consumer shared by other profiles,
    # even without a transferable receipt entry. A whole-root alias still
    # resolves to the source: never use it as the consumer's canonical slot.
    slots = [target / backend._PROVIDER_RECEIPT_NAME]
    if skills is not None and any(dest.parent == skills for dest, _source, _digest in entries):
        slots.append(skills / backend._NONLEAD_RECEIPT_NAME)
    if any(backend._contains_reparse(slot.parent) for slot in slots):
        raise ValueError("E_PROVIDER_PROJECTION_MIGRATION_DRIFT: receipt writer owner")
    with ExitStack() as held:
        writer_check = held.enter_context(backend._install_receipt_writers(root, slots, dry_run=not apply))
        writer_check()
        if linked is not None:
            source_owner.assert_current()
            target_owner.assert_current()
        receipts = receipt_plan(backend, skills, source_roots, entries)
        links = tuple(dest for dest, _src, _digest in entries)
        sources = tuple(dict.fromkeys([*(src for _dest, src, _digest in entries),
                                       *(src for src, _dest, _before, _payload in receipts)]))
        transaction = held.enter_context(backend._InstallTransaction(
            [*sources, *links, *(dest for _src, dest, _before, _payload in receipts)],
            enabled=apply, link_object_paths=links, readonly_paths=sources,
        ))
        binding = {} if linked is None else {"linked_authority": target_owner}
        owner = backend._CreateOnlyMutablePath(
            effect_anchor, transaction, dry_run=not apply, **binding)
        readonly_owner = owner
        client = backend.get_client(provider)
        payloads = tuple(anchor / path for path in client["payload_roots"])
        if linked is not None:
            readonly_owner = backend._CreateOnlyMutablePath(
                source_root, transaction, dry_run=True, linked_authority=source_owner)
            shared = anchor / client["legacy_shared_roots"][0][1]
            if shared in payloads:
                payloads += (source_root,)
        copy_scope = {} if linked is None else {"readonly_owner": readonly_owner}
        for target, source, digest in entries:
            relative = target.relative_to(effect_anchor)
            already_owned = any(source == path or path in source.parents for path in payloads)
            if already_owned:
                # This client already owns the ordinary source. Retire only the
                # obsolete alias, rather than creating a second installed copy.
                dependency = transaction.bind_readonly_path(readonly_owner, source)
                original = backend._admitted_mutation_image(transaction, target)
                if (len(original) != 1 or target not in original
                    or original[target].kind not in {"link", "reparse"}
                    or not backend._projection_resolves_to(target, source)
                    or transaction.readonly_tree_digest(dependency, ignore_runtime_cache=True) != digest):
                    raise ValueError("E_PROVIDER_PROJECTION_MIGRATION_DRIFT")
                owner.retain_path(relative, original,
                                  readonly_dependencies=(dependency,))
                action = "RETIRED ALIAS: "
            else:
                owner.materialize_exact_projection(relative, source, digest, **copy_scope)
                action = "MATERIALIZED: "
            print((action if apply else "PREVIEW " + action)
                  + (logical_anchor / relative).relative_to(anchor).as_posix())
        for source, target, before, payload in receipts:
            dependency = transaction.bind_readonly_path(readonly_owner, source)
            image = dict(dependency.image)
            if source not in image or image[source].kind != "file" or image[source].data != hashlib.sha256(before).hexdigest():
                raise ValueError("E_PROVIDER_PROJECTION_MIGRATION_DRIFT: receipt source")
            transaction.assert_readonly_path(dependency, check_content=True)
            owner.create_file(target.relative_to(effect_anchor), payload)
            transaction.assert_readonly_path(dependency, check_content=True)
        if linked is not None:
            source_owner.assert_current()
            target_owner.assert_current()
        if apply:
            writer_check()
            transaction.commit()
    print("RESULT: selected copies settled; source data and other clients preserved"
          if apply else "RESULT: preview only; use --apply to convert these links")
    return 0

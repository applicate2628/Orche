"""Antigravity startup projection using the qualified installer transaction owner.

Discovery: https://antigravity.google/docs/customization-discovery/
Hook wire: https://antigravity.google/docs/hooks/
No provider process, account, tool approval or native lifecycle execution.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shlex
import sys

try:
    from installation.clients import antigravity_role_plugin_root
except ModuleNotFoundError as error:
    if error.name not in {"installation", "installation.clients"}:
        raise
    from scripts.installation.clients import antigravity_role_plugin_root


class _RolePluginHeld(ValueError):
    """An independent plugin collision or drift, without user path disclosure."""


def validate_maintenance_options(args) -> None:
    if any(value for name, value in vars(args).items()
           if name.startswith(("replace_", "migrate_", "enroll_"))):
        raise ValueError("Selected maintenance option belongs to another client")


def _verify_plugin_members(owner, directories, files, owned_directories):
    """Inspect only expected names. A foreign plugin is not an installer input."""
    transaction = owner.transaction
    # These exact owned scratch objects are removed by the existing transaction.
    transient = {path for path in (transaction._temporary, *transaction._migration_retention) if path is not None}
    allowed = {path.relative_to(owner.anchor).as_posix() for path in (*directories, *files)}
    for directory in directories:
        relative = directory.relative_to(owner.anchor)
        directory = owner.destination(relative)
        if directory.exists():
            if relative.as_posix() not in owned_directories or not directory.is_dir():
                raise _RolePluginHeld("unowned directory")
            if any(child not in transient and child.relative_to(owner.anchor).as_posix() not in allowed
                   for child in directory.iterdir()):
                raise _RolePluginHeld("unexpected bundle member")


def _plan_role_plugin(backend, owner, directories, payloads, previous_files, previous_directories):
    try:
        _verify_plugin_members(owner, directories, payloads, previous_directories)
        planned = {}
        for path, payload in payloads.items():
            relative = path.relative_to(owner.anchor)
            selected = owner.destination(relative)
            expected = previous_files.get(relative.as_posix())
            if expected is None and selected.exists():
                raise _RolePluginHeld("unowned file")
            current = backend._read_owned_text(selected, owner, preserve_newlines=True)
            old = None if current is None else current.encode("utf-8")
            if old is not None and expected != hashlib.sha256(old).hexdigest():
                raise _RolePluginHeld("file differs from its receipt")
            planned[path] = (old, payload)
        return planned, None
    except _RolePluginHeld as error:
        return None, str(error)
    except (OSError, ValueError):
        # A pre-existing unsafe or unreadable plugin does not own startup setup.
        return None, "existing bundle could not be read safely"


def run(backend, root: Path, args, *, register_hooks: bool) -> int:
    validate_maintenance_options(args)
    mode, target, project = backend._target("antigravity", args)
    scope = "global" if mode == "global" else "project"
    anchor = backend._resolve_global_home() if project is None else project
    if not anchor.is_dir():
        raise ValueError("Selected project/home directory does not exist")
    codec = backend._provider_ownership_module(root)
    config = backend._provider_configuration_module(root)
    source = root / "adapters/antigravity"
    payloads = {target / name: (source / name).read_bytes() for name in (
        "runtime/session_start.py", "runtime/pre_tool_use.py", "runtime/command_advisory.py", "skills/orchestrarium-lead/SKILL.md",
        "rules/orchestrarium.md", "AGENTS.antigravity.md")}
    payloads[target / "AGENTS.shared.md"] = (root / "shared/AGENTS.shared.md").read_bytes()
    for relative in ("hooks/check-machine-local-path.py", "hooks/check-no-trash-in-repo.py",
                     "scripts/hook_common.py", "scripts/git_push_gate_preflight.py"):
        payloads[target / "runtime/shared" / relative] = (root / "scripts/universal-hooks" / relative).read_bytes()
    # The shared transport is an ordinary, independently owned copy, never a
    # lookup through another client's skills or global installation.
    for runtime_source, runtime_target in backend._runtime_file_destinations(root, target / "scripts"):
        payloads[runtime_target] = runtime_source.read_bytes()
    # Output safety uses the same adjacent classifier contract as other packs.
    for relative in ("hooks/check-machine-local-path.py", "scripts/hook_common.py"):
        payloads[target / relative] = (root / "scripts/universal-hooks" / relative).read_bytes()
    base = target.parent
    discovery_base = target.relative_to(anchor).as_posix() if project is not None else target.name
    argv = [sys.executable, str(target / "runtime/session_start.py")]
    command = backend._hook_health_module(root).serialize_windows_hook_command(argv) if os.name == "nt" else shlex.join(argv)
    tool_argv = [sys.executable, str(target / "runtime/pre_tool_use.py")]
    tool_command = backend._hook_health_module(root).serialize_windows_hook_command(tool_argv) if os.name == "nt" else shlex.join(tool_argv)
    audit_argv = [sys.executable, str(target / "runtime/command_advisory.py")]
    audit_command = backend._hook_health_module(root).serialize_windows_hook_command(audit_argv) if os.name == "nt" else shlex.join(audit_argv)
    specs = {
        base / "hooks.json": {"kind": "json-projection", "members": {
            "orchestrarium-session-start": {"SessionStart": [{"type": "command", "command": command}]},
            "orchestrarium-machine-local-path": {"PreToolUse": [{"matcher": "^(write_to_file|replace_file_content)$",
                "hooks": [{"type": "command", "command": tool_command}]}]},
            "orchestrarium-stray-artifact": {"PreToolUse": [{"matcher": "^run_command$",
                "hooks": [{"type": "command", "command": audit_command}]}]}}, "entries": []},
        base / "skills.json": {"kind": "json-projection", "members": {}, "entries": [{"path": discovery_base + "/skills"}]},
        base / "rules.json": {"kind": "json-projection", "members": {}, "entries": [{"path": discovery_base + "/rules"}]},
    }
    if not register_hooks:
        specs.pop(base / "hooks.json")
    roles = backend._load_module_from_path("orche_antigravity_roles", root / "scripts/installation/antigravity_roles.py")
    plugin_root = anchor / antigravity_role_plugin_root(scope)
    plugin_directories = (plugin_root, plugin_root / "agents")
    plugin_payloads = {plugin_root / relative: data
                       for relative, data in roles.plugin_payloads(root, plugin_root.name).items()}
    receipt = target / codec.RECEIPT_NAME
    # The persistent writer marker beside the receipt is not a payload or a
    # rollback target. Read the prior receipt before snapshotting plugin files.
    children = {target / path.relative_to(target).parts[0] for path in payloads}
    reader = backend._CreateOnlyMutablePath(anchor, backend._InstallTransaction([receipt], enabled=False), dry_run=True)
    reader.destination(receipt.relative_to(anchor))
    with backend._install_receipt_writers(root, (receipt,), dry_run=args.dry_run,
                                          fresh_allowed=True) as writer_check:
        text = backend._read_owned_text(receipt, reader, preserve_newlines=True)
        receipt_before = None if text is None else text.encode("utf-8")
        prior = None if receipt_before is None else codec.decode_record(receipt_before, "antigravity", scope)
        previous_files = {} if prior is None else prior["files"]
        previous_configs = {} if prior is None else prior.get("configs", {})
        previous_directories = set() if prior is None else set(prior.get("directories", ()))
        plugin_plan, plugin_held = _plan_role_plugin(backend, reader, plugin_directories, plugin_payloads,
                                                    previous_files, previous_directories)
        plugin_paths = tuple(plugin_plan or ())
        # Snapshot the selected leaf itself, never a link's referent.
        transaction = backend._InstallTransaction(
            [receipt, *children, *specs, *plugin_paths],
            enabled=not args.dry_run, link_object_paths=plugin_paths,
        )
        owner = backend._CreateOnlyMutablePath(anchor, transaction, dry_run=args.dry_run)
        with transaction:
            if backend._read_owned_text(receipt, owner, preserve_newlines=True) != text:
                raise ValueError("Antigravity ownership record changed during planning")
            if plugin_plan is not None:
                _verify_plugin_members(owner, plugin_directories, plugin_plan, previous_directories)
            planned = {}
            for path, payload in payloads.items():
                relative = path.relative_to(anchor).as_posix()
                current = backend._read_owned_text(path, owner, preserve_newlines=True)
                old = None if current is None else current.encode("utf-8")
                if old is not None and previous_files.get(relative) != hashlib.sha256(old).hexdigest():
                    raise ValueError("Unowned or modified Antigravity payload preserved")
                planned[path] = (old, payload)
            config_records = {}
            # A previously installed hook remains owned when hook installation is disabled.
            for relative, spec in previous_configs.items():
                if anchor / relative not in specs:
                    config_records[relative] = spec
            for path, spec in specs.items():
                relative = path.relative_to(anchor).as_posix()
                current = backend._read_owned_text(path, owner, preserve_newlines=True)
                old = None if current is None else current.encode("utf-8")
                planned[path] = (old, config.json_projection(old, previous_configs.get(relative), spec))
                config_records[relative] = spec
            file_records = dict(previous_files)
            file_records.update({path.relative_to(anchor).as_posix(): hashlib.sha256(data).hexdigest()
                                 for path, data in payloads.items()})
            directory_records = set(previous_directories)
            if plugin_plan is not None:
                file_records.update({path.relative_to(anchor).as_posix(): hashlib.sha256(data).hexdigest()
                                     for path, data in plugin_payloads.items()})
                directory_records.update(path.relative_to(anchor).as_posix() for path in plugin_directories)
                planned.update(plugin_plan)
            receipt_bytes = codec.encode_record(file_records, "antigravity", scope, configs=config_records,
                                                directories=sorted(directory_records) if directory_records else None)
            planned[receipt] = (receipt_before, receipt_bytes)
            if not args.dry_run:
                writer_check()
                for path, (old, payload) in planned.items():
                    relative = path.relative_to(anchor)
                    if plugin_plan is not None and path in {plugin_root / "plugin.json", receipt}:
                        created = {row.leaf_path.relative_to(anchor).as_posix()
                                   for row in transaction._slice_a_created if row.kind == "directory"}
                        _verify_plugin_members(owner, plugin_directories, plugin_plan, previous_directories | created)
                    if old is None:
                        owner.create_file(relative, payload, require_absent=path in (plugin_plan or ()))
                    elif old != payload:
                        owner.replace_exact_file(relative, hashlib.sha256(old).hexdigest(), payload)
                    if backend._read_owned_text(path, owner, preserve_newlines=True).encode("utf-8") != payload:
                        raise ValueError("Antigravity projection readback failed")
                writer_check()
                transaction.commit()
    result = "preview only" if args.dry_run else "Antigravity files and discovery installed"
    if register_hooks:
        hooks = "SessionStart and PreToolUse " + ("planned" if args.dry_run else "registered")
    else:
        hooks = "hook registration skipped (SessionStart and PreToolUse)"
        if (base / "hooks.json").relative_to(anchor).as_posix() in previous_configs:
            hooks += "; previous ownership retained; registration not checked"
    if plugin_plan is None:
        roles_status = f"roles plugin preserved ({plugin_held})"
    else:
        roles_status = "roles plugin planned" if args.dry_run else "roles plugin installed"
    print(f"RESULT: {result}; {hooks}; {roles_status}; activation not verified; no native agent launched")
    return 0

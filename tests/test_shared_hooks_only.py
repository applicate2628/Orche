"""Isolated shared hooks-only registration transaction. No native trust mutation."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
from types import SimpleNamespace

import pytest

from _filesystem_fixture_support import _make_file_symlink
from _module_loading_support import load_module
from test_hook_runtime_installers import HELPER, PRODUCTION_INSTALLER as PI, ROOT


@pytest.fixture
def shared_prior(tmp_path, monkeypatch, request):
    fixture = getattr(request, "param", False)
    if fixture is True:
        original_specs = PI._hook_specs

        def specs_with_tool_pair(provider, lead):
            specs = original_specs(provider, lead)
            selected = sorted(stem for stem, _, event, matcher in specs
                              if event == "SessionStart" and matcher is None)[:2]
            assert len(selected) == 2
            return [(stem, script, "PostToolUse", "OldTool") if stem in selected
                    else (stem, script, event, matcher)
                    for stem, script, event, matcher in specs]

        monkeypatch.setattr(PI, "_hook_specs", specs_with_tool_pair)

    home = tmp_path / "operator-home"
    profile = home / ".codex"
    profile.mkdir(parents=True)
    sync = tmp_path / "shared"
    sync.mkdir()
    alias = profile / "hooks.json"
    common = alias if fixture == "ordinary" else sync / "hooks.json"
    owned_lead = home / ".agents/skills/lead"
    owned_lead.mkdir(parents=True)
    retained = tmp_path / "retained/lead"
    retained.mkdir(parents=True)
    health = PI._hook_health_module(ROOT)
    host = "windows" if os.name == "nt" else "posix"
    missing_python = str(tmp_path / ("python.exe" if host == "windows" else "python"))
    old_executable = Path(missing_python)
    old_executable.write_bytes(b"not invoked")
    old_executable.chmod(0o755)
    specs = PI._hook_specs("codex", owned_lead)
    # Keep a foreign first slot in the same event as a managed registration.
    event = specs[0][2]
    foreign = {"hooks": [{"type": "command", "command": "foreign-user-handler"}]}
    data = {"hooks": {event: [foreign]}}
    for stem, script, current_event, matcher in specs:
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("pass\n", encoding="utf-8")
        replacement = retained / script.relative_to(owned_lead)
        replacement.parent.mkdir(parents=True, exist_ok=True)
        replacement.write_text("pass\n", encoding="utf-8")
        old_target = HELPER.resolve_hook_target(str(script), host, "codex",
                                                python_executable=missing_python)
        data["hooks"].setdefault(current_event, []).append(
            HELPER.build_codex_entry(old_target, host, current_event, matcher,
                                     PI._CODEX_HOOK_STATUS_MESSAGES[stem])
        )
    old_executable.unlink()
    common.write_bytes(HELPER.encode_hook_config(data))
    if common != alias:
        _make_file_symlink(alias, common)
    owner_receipt = owned_lead.parent / PI._LEAD_RECEIPT_NAME
    owner_receipt.write_bytes(PI._lead_receipt_bytes(PI._tree_sha256(owned_lead)))
    settings = profile / "config.toml"
    settings.write_text("# User settings and native trust are out of scope.\n", encoding="utf-8")
    sidecar = common.parent / health.INVENTORY_NAME
    health.write_codex_inventory(target=alias, specs=specs, inventory_path=sidecar, host_os=host)
    calls = []
    monkeypatch.setattr(PI, "_retained_codex_hook_root", lambda *args: retained)
    monkeypatch.setattr(PI, "_resolve_global_home", lambda: home)
    monkeypatch.setattr(PI, "_run", lambda *_args, **_kwargs: SimpleNamespace(returncode=0))
    monkeypatch.setattr(health, "resolve_codex_command", lambda *_args: ["local-fixture"])
    monkeypatch.setattr(PI, "_hook_health_module", lambda _root: health)
    def checker(args, _root, trusted):
        assert Path(args[0]) == trusted == ROOT / "scripts/check-hook-health.py"
        assert args[args.index("--codex-trust-mode") + 1] == "report"
        calls.append(args)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(PI, "_run_hook_health_bounded", checker)
    before = {p: p.read_bytes() for p in (common, sidecar, settings, owner_receipt)}
    return SimpleNamespace(**locals())


def test_scoped_preview_and_apply_preserve_foreign_profile_and_link(shared_prior):
    s = shared_prior
    args = ["--global", "--shared-hook-runtime", "--hooks-only"]
    assert PI.install("codex", [*args, "--dry-run"]) == 0
    assert not s.calls and all(p.read_bytes() == value for p, value in s.before.items())
    assert PI.install("codex", args) == 0
    assert len(s.calls) == 2
    assert json.loads(s.sidecar.read_bytes())["schemaVersion"] == 2
    assert json.loads(s.common.read_bytes())["hooks"][s.event][0] == s.foreign
    assert s.alias.is_symlink() and s.alias.resolve() == s.common
    assert all(p.read_bytes() == s.before[p] for p in (s.settings, s.owner_receipt))
    published = {p: (p.read_bytes(), p.stat().st_ino) for p in (s.common, s.sidecar)}
    assert PI.install("codex", args) == 0
    assert all((p.read_bytes(), p.stat().st_ino) == before for p, before in published.items())


def test_registered_shared_route_refusal_names_supported_full_preview(shared_prior, monkeypatch, capsys):
    s = shared_prior
    # Ordinary schema-1 inventory is not classified as a retained shared profile.
    # Stop at the next real planning boundary, not an installation target.
    planning = []
    def stop_at_ordinary_plan(*args):
        planning.append(args)
        raise ValueError("stop at the isolated ordinary planning boundary")
    monkeypatch.setattr(PI, "_source_codex_role_manifest", stop_at_ordinary_plan)
    assert PI.install("codex", ["--global", "--dry-run"]) == 1
    assert len(planning) == 1
    assert "retained-shared-profile" not in capsys.readouterr().err

    s.health.write_codex_inventory(target=s.alias, specs=s.specs,
                                   inventory_path=s.sidecar, host_os=s.host, portable=True)
    before = {path: path.read_bytes() for path in s.before}
    assert PI.install("codex", ["--global", "--dry-run"]) == 1
    diagnostic = capsys.readouterr().err
    assert "E_SHARED_HOOK_RUNTIME | context=route-selection | cause=retained-shared-profile" in diagnostic
    assert "verified retained bundle" in diagnostic
    assert "launch.py" in diagnostic and "preview only" in diagnostic
    advertised = re.search(r"--permanent-runtime --global --shared-hook-runtime --dry-run", diagnostic)
    assert advertised is not None
    flags = advertised.group().split()
    launcher = load_module(ROOT / "scripts/distribution/launch.py", "supplier_route_preview_launch")
    python, install = Path("python"), Path("install.py")
    monkeypatch.setattr(launcher, "resolve_launch", lambda *_args: (python, install))
    dispatch = []
    monkeypatch.setattr(launcher, "_exec_child", lambda *args: dispatch.append(args) or 0)
    assert launcher.main(flags[1:]) == 2  # Installer-only flags are insufficient at launch.
    assert not dispatch
    assert launcher.main(flags) == 0
    assert dispatch[0][1] == [str(python), "-I", "-B", str(install), *flags[1:]]
    assert len(planning) == 1
    assert not s.calls
    assert {path: path.read_bytes() for path in before} == before


def test_failed_postpublish_health_restores_both_files(shared_prior, monkeypatch):
    s = shared_prior
    observations = []
    def reject(*_args):
        observations.append(json.loads(s.sidecar.read_bytes())["schemaVersion"])
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr(PI, "_run_hook_health_bounded", reject)
    assert PI.install("codex", ["--global", "--shared-hook-runtime", "--hooks-only"]) == 1
    assert observations == [2]
    assert s.alias.is_symlink() and s.alias.resolve() == s.common
    assert all(p.read_bytes() == value for p, value in s.before.items())


@pytest.mark.parametrize("shared_prior", ["ordinary"], indirect=True)
def test_committed_hooks_only_finalization_reports_uncertain_application(shared_prior, monkeypatch, capsys):
    import tempfile

    import hashlib

    s = shared_prior
    monkeypatch.setattr(tempfile, "tempdir", str(s.tmp_path))
    dispose = PI._InstallTransaction._dispose_image
    retained = []
    registration = dict(s.data, fixture="received")
    inventory = dict(json.loads(s.before[s.sidecar]), schemaVersion=2)
    intended = {s.common: HELPER.encode_hook_config(registration),
                s.sidecar: json.dumps(inventory).encode("utf-8")}

    def settle_fixture_hooks(_root, provider, target, _runtime, scope, sidecar,
                             *, transaction, mutable_owner, hooks_only_recheck, **_rest):
        # No file-symlink privilege is required to exercise this transaction's
        # terminal reporter. Keep the real transaction and its owned writes.
        assert (provider, target, scope, sidecar) == ("codex", s.alias, "global", s.sidecar)
        assert not transaction.committed
        hooks_only_recheck()
        for path, payload in intended.items():
            mutable_owner.replace_exact_file(path.relative_to(s.home),
                hashlib.sha256(s.before[path]).hexdigest(), payload)

    monkeypatch.setattr(PI, "_install_hooks", settle_fixture_hooks)

    def fail_cleanup(transaction, path, image):
        if transaction.committed and path == transaction._temporary:
            retained.append(path)
            raise PermissionError(13, "fixture committed hook registration cleanup")
        return dispose(transaction, path, image)

    monkeypatch.setattr(PI._InstallTransaction, "_dispose_image", fail_cleanup)
    assert PI.install("codex", ["--global", "--shared-hook-runtime", "--hooks-only"]) == 1
    result = capsys.readouterr()
    assert len(retained) == 1 and retained[0].is_dir(), result.err
    assert not s.calls
    assert s.alias == s.common and not s.alias.is_symlink()
    assert all(path.read_bytes() == payload for path, payload in intended.items())
    assert all(path.read_bytes() == s.before[path] for path in (s.settings, s.owner_receipt))
    assert "registrations updated" not in result.out
    assert "E_ROLLBACK_SETTLEMENT_FAILED" in result.err
    assert "E_INSTALL_POSTCOMMIT_UNRESOLVED" in result.err
    assert "Installation may be applied. Do not retry blindly." in result.err


def test_scope_does_not_accept_drifted_receipt_or_pack_flags(shared_prior, monkeypatch):
    s = shared_prior
    selected = s.specs[0][1]
    selected.write_text("different\n", encoding="utf-8")
    args = ["--global", "--shared-hook-runtime", "--hooks-only"]
    assert PI.install("codex", args) == 1
    assert all(p.read_bytes() == value for p, value in s.before.items())
    monkeypatch.setattr(PI, "_target", lambda *_args: pytest.fail("target must not be reached"))
    assert PI.install("codex", [*args, "--force"]) == 1
    assert PI.install("codex", ["--hooks-only", "--uninstall", "--apply"]) == 1


def test_foreign_link_retarget_is_not_adopted(shared_prior, monkeypatch):
    s = shared_prior
    alternate = s.sync / "foreign-hooks.json"
    alternate.write_bytes(s.before[s.common])
    original = alternate.read_bytes()

    def swap_alias(_root, _installer, registration, _provider, _mode, stage):
        if stage == "sync":
            registration.unlink()
            _make_file_symlink(registration, alternate)

    monkeypatch.setattr(PI, "_checkpoint", swap_alias)
    assert PI.install("codex", ["--global", "--shared-hook-runtime", "--hooks-only"]) == 1
    assert s.alias.resolve() == alternate
    assert alternate.read_bytes() == original
    assert all(p.read_bytes() == value for p, value in s.before.items())
    assert not s.calls


def test_refuses_custom_predecessor_arguments_even_when_inventory_matches(shared_prior, capsys):
    s = shared_prior
    payload = json.loads(s.common.read_bytes())
    first_owned = payload["hooks"][s.specs[0][2]][1]["hooks"][0]
    first_owned["command"] += " --operator-defined"
    s.common.write_bytes(HELPER.encode_hook_config(payload))
    s.health.write_codex_inventory(
        target=s.alias, specs=s.specs, inventory_path=s.sidecar, host_os=s.host,
    )
    before = (s.common.read_bytes(), s.sidecar.read_bytes())
    args = ["--global", "--shared-hook-runtime", "--hooks-only"]
    assert PI.install("codex", [*args, "--dry-run"]) == 1
    assert PI.install("codex", args) == 1
    assert "E_SHARED_HOOK_RUNTIME" in capsys.readouterr().err
    assert (s.common.read_bytes(), s.sidecar.read_bytes()) == before
    assert not s.calls

def test_update_between_retained_releases_is_idempotent_and_never_adopts_wrong_owner(shared_prior, monkeypatch):
    s = shared_prior
    args = ["--global", "--shared-hook-runtime", "--hooks-only"]
    assert PI.install("codex", args) == 0
    registered = (s.common.read_bytes(), s.sidecar.read_bytes())
    _stems, identities = s.health._load_codex_inventory(s.sidecar, target=s.alias, host_os=s.host)
    old_python = Path(json.loads(next(iter(identities)))["command"].split("\0")[0])
    replacement = s.tmp_path / "other-release" / "lead"
    previous_specs = PI._hook_specs("codex", s.retained)
    retired, moved = previous_specs[:2]
    desired_specs = [
        (stem, replacement / script.relative_to(s.retained),
         "PostToolUse" if stem == moved[0] else event, matcher)
        for stem, script, event, matcher in previous_specs if stem != retired[0]
    ]
    added = "new-release-hook"
    desired_specs.append((added, replacement / "hooks" / f"{added}.py", "SessionStart", None))
    monkeypatch.setitem(PI._CODEX_HOOK_STATUS_MESSAGES, added, "Fixture hook")
    original_specs = PI._hook_specs
    monkeypatch.setattr(PI, "_hook_specs", lambda provider, lead:
                        desired_specs if lead == replacement else original_specs(provider, lead))
    for _stem, script, _event, _matcher in desired_specs:
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("pass\n", encoding="utf-8")
    monkeypatch.setattr(PI, "_retained_codex_hook_root", lambda *_args: replacement)

    def select(_root, package):
        return s.retained, (old_python if package == s.retained.parent else old_python.with_name("wrong")), previous_specs
    monkeypatch.setattr(PI, "_previous_retained_hook_root", select)

    chosen = [*args, "--previous-retained-release", str(s.retained.parent)]
    wrong = [*args, "--previous-retained-release", str(replacement.parent)]
    assert PI.install("codex", wrong) == 1
    assert (s.common.read_bytes(), s.sidecar.read_bytes()) == registered
    with monkeypatch.context() as fault:
        fault.setattr(PI, "_run_hook_health_bounded", lambda *_args: SimpleNamespace(returncode=1))
        assert PI.install("codex", chosen) == 1
    assert (s.common.read_bytes(), s.sidecar.read_bytes()) == registered
    assert all(p.read_bytes() == s.before[p] for p in (s.settings, s.owner_receipt))
    select_targets = s.health._selected_hook_targets

    def select_non_direct(specs):
        targets, witnesses = select_targets(specs)
        stem = next(iter(witnesses))
        script, (resolved, _chain, node) = witnesses[stem]
        witnesses[stem] = (script, (resolved, ("non-direct-fixture",), node))
        return targets, witnesses

    with monkeypatch.context() as fault:
        fault.setattr(s.health, "_selected_hook_targets", select_non_direct)
        assert PI.install("codex", chosen) == 1
    assert (s.common.read_bytes(), s.sidecar.read_bytes()) == registered
    assert PI.install("codex", [*chosen, "--dry-run"]) == 0
    assert (s.common.read_bytes(), s.sidecar.read_bytes()) == registered
    assert PI.install("codex", chosen) == 0
    assert json.loads(s.common.read_bytes())["hooks"][s.event][0] == s.foreign
    assert (s.common.read_bytes(), s.sidecar.read_bytes()) != registered
    items = json.loads(s.common.read_bytes())
    targets, _ = s.health._selected_hook_targets(previous_specs)
    assert list(s.health._iter_owned_hooks(items, {stem for stem, *_ in previous_specs},
                                          "codex", s.host, targets)) == []
    assert items["hooks"]["PostToolUse"]
    assert any(added + ".py" in handler["command"]
               for group in items["hooks"]["SessionStart"] for handler in group["hooks"])

    published = {p: (p.read_bytes(), p.stat().st_ino) for p in (s.common, s.sidecar)}
    assert PI.install("codex", chosen) == 0
    assert all((p.read_bytes(), p.stat().st_ino) == before for p, before in published.items())
@pytest.mark.parametrize("member", ["bundle.json", "runtime-evidence.json", "app/install.py"])
def test_previous_release_rejects_non_direct_package_evidence(tmp_path, member):
    package = tmp_path / "previous"
    selected = package / member
    selected.parent.mkdir(parents=True)
    elsewhere = tmp_path / "not-in-package"
    elsewhere.write_text("not package evidence", encoding="utf-8")
    _make_file_symlink(selected, elsewhere)
    with pytest.raises(ValueError, match="redirected package evidence"):
        PI._previous_retained_hook_root(ROOT, package)

@pytest.mark.parametrize("shared_prior", [False, True], indirect=True, ids=["remove", "matcher-change"])
@pytest.mark.parametrize("foreign_between", [False, True])
def test_shared_upgrade_retires_joint_owned_group_without_shifting_foreign(
    shared_prior, monkeypatch, capsys, foreign_between,
):
    s = shared_prior
    args = ["--global", "--shared-hook-runtime", "--hooks-only"]
    assert PI.install("codex", args) == 0
    previous = PI._hook_specs("codex", s.retained)
    matcher_change = any(matcher == "OldTool" for _, _, _, matcher in previous)
    affected_event, old_matcher = ("PostToolUse", "OldTool") if matcher_change else ("SessionStart", None)
    selected = {stem for stem, _, event, matcher in previous
                if (event, matcher) == (affected_event, old_matcher)}
    selected = set(sorted(selected)[:2])
    assert len(selected) == 2
    data = json.loads(s.common.read_bytes())
    targets, _ = s.health._selected_hook_targets(previous)
    rows = list(s.health._owned_records(data, selected, "codex", s.host, targets))
    assert len(rows) == 2
    first, second = rows
    groups = data["hooks"][affected_event]
    foreign = {"type": "command", "command": "unrelated-operator-hook"}
    owners = [first[4], second[4]]
    groups[first[1]]["hooks"] = ([owners[0], foreign, owners[1]]
                                  if foreign_between else [foreign, *owners])
    groups[second[1]]["hooks"] = []
    s.common.write_bytes(HELPER.encode_hook_config(data))
    before = (s.common.read_bytes(), s.sidecar.read_bytes(), s.settings.read_bytes())
    alias = (s.alias.lstat().st_ino, os.readlink(s.alias))
    _, identities = s.health._load_codex_inventory(s.sidecar, target=s.alias, host_os=s.host)
    old_python = Path(json.loads(next(iter(identities)))["command"].split("\0")[0])
    replacement = s.tmp_path / "next-release" / "lead"
    desired = [(stem, replacement / script.relative_to(s.retained), event,
                "NewTool" if matcher_change and stem in selected else matcher)
               for stem, script, event, matcher in previous
               if matcher_change or stem not in selected]
    for _, script, _, _ in desired:
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("pass\n", encoding="utf-8")
    original_specs = PI._hook_specs
    monkeypatch.setattr(PI, "_hook_specs", lambda provider, lead:
                        desired if lead == replacement else original_specs(provider, lead))
    monkeypatch.setattr(PI, "_retained_codex_hook_root", lambda *_args: replacement)
    monkeypatch.setattr(PI, "_previous_retained_hook_root",
                        lambda *_args: (s.retained, old_python, previous))
    chosen = [*args, "--previous-retained-release", str(s.retained.parent)]

    expected = int(foreign_between)
    assert PI.install("codex", [*chosen, "--dry-run"]) == expected
    assert (s.common.read_bytes(), s.sidecar.read_bytes(), s.settings.read_bytes()) == before
    assert PI.install("codex", chosen) == expected
    assert (s.alias.lstat().st_ino, os.readlink(s.alias)) == alias
    assert s.settings.read_bytes() == before[2]
    if foreign_between:
        assert (s.common.read_bytes(), s.sidecar.read_bytes()) == before[:2]
        assert "E_CODEX_HOOK_SLOT_SHIFT" in capsys.readouterr().err
    else:
        result = json.loads(s.common.read_bytes())
        assert result["hooks"][affected_event][first[1]]["hooks"] == [foreign]
        assert not list(s.health._owned_records(result, selected, "codex", s.host, targets))
        desired_targets, _ = s.health._selected_hook_targets(desired)
        registered = list(s.health._owned_records(result, selected, "codex", s.host, desired_targets))
        assert {row[5].marker for row in registered} == (selected if matcher_change else set())
        assert all(row[0] == affected_event and row[3].get("matcher") == "NewTool"
                   for row in registered)
        published = (s.common.read_bytes(), s.sidecar.read_bytes())
        assert PI.install("codex", chosen) == 0
        assert (s.common.read_bytes(), s.sidecar.read_bytes()) == published


@pytest.mark.parametrize("shared_prior", [True], indirect=True)
@pytest.mark.parametrize("owned_count, retirement", [
    (1, None), (2, None), (1, "customized"), (2, "first"), (2, "last"),
], ids=["single-matcher-change", "joint-matcher-change", "permanent-retirement",
        "retire-before-move", "move-before-retire"])
def test_shared_upgrade_preserves_customized_handlers_or_refuses_retirement(
    shared_prior, monkeypatch, capsys, owned_count, retirement,
):
    s = shared_prior
    args = ["--global", "--shared-hook-runtime", "--hooks-only"]
    assert PI.install("codex", args) == 0
    previous = PI._hook_specs("codex", s.retained)
    selected = set(sorted(stem for stem, _, event, matcher in previous
                          if (event, matcher) == ("PostToolUse", "OldTool"))[:owned_count])
    assert len(selected) == owned_count
    data = json.loads(s.common.read_bytes())
    targets, _ = s.health._selected_hook_targets(previous)
    rows = list(s.health._owned_records(data, selected, "codex", s.host, targets))
    assert len(rows) == owned_count
    retiring = ({rows[0 if retirement != "last" else -1][5].marker}
                if retirement is not None else set())
    extras = {}
    for index, (_, _, _, _, handler, record) in enumerate(rows):
        if retirement in {"first", "last"} and record.marker in retiring:
            continue
        extras[record.marker] = {"timeout": 91 + index,
                                 "customMetadata": {"owner": record.marker, "labels": ["keep", index]}}
        handler.update(extras[record.marker])
    first = rows[0]
    foreign = {"type": "command", "command": "unrelated-operator-hook", "timeout": 7}
    groups = data["hooks"]["PostToolUse"]
    groups[first[1]]["groupMetadata"] = {"operator": "keep"}
    groups[first[1]]["hooks"] = [foreign, *(row[4] for row in rows)]
    for row in rows[1:]:
        groups[row[1]]["hooks"] = []
    s.common.write_bytes(HELPER.encode_hook_config(data))
    before = {p: (p.read_bytes(), p.stat().st_ino) for p in s.before}
    alias = (s.alias.lstat().st_ino, os.readlink(s.alias))
    _, identities = s.health._load_codex_inventory(s.sidecar, target=s.alias, host_os=s.host)
    old_python = Path(json.loads(next(iter(identities)))["command"].split("\0")[0])
    replacement = s.tmp_path / "next-release" / "lead"
    desired = [(stem, replacement / script.relative_to(s.retained), event,
                "NewTool" if stem in selected else matcher)
               for stem, script, event, matcher in previous
               if stem not in retiring]
    for _, script, _, _ in desired:
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("pass\n", encoding="utf-8")
    original_specs = PI._hook_specs
    monkeypatch.setattr(PI, "_hook_specs", lambda provider, lead:
                        desired if lead == replacement else original_specs(provider, lead))
    monkeypatch.setattr(PI, "_retained_codex_hook_root", lambda *_args: replacement)
    monkeypatch.setattr(PI, "_previous_retained_hook_root",
                        lambda *_args: (s.retained, old_python, previous))
    chosen = [*args, "--previous-retained-release", str(s.retained.parent)]

    expected = int(retirement == "customized")
    assert PI.install("codex", [*chosen, "--dry-run"]) == expected
    assert all((p.read_bytes(), p.stat().st_ino) == value for p, value in before.items())
    assert PI.install("codex", chosen) == expected
    assert (s.alias.lstat().st_ino, os.readlink(s.alias)) == alias
    assert all((p.read_bytes(), p.stat().st_ino) == before[p]
               for p in (s.settings, s.owner_receipt))
    if retirement == "customized":
        assert all((p.read_bytes(), p.stat().st_ino) == value for p, value in before.items())
        assert "cause=validation-failed" in capsys.readouterr().err
        assert len(s.calls) == 2
        return

    result = json.loads(s.common.read_bytes())
    assert result["hooks"][s.event][0] == s.foreign
    assert result["hooks"]["PostToolUse"][first[1]] == {
        "matcher": "OldTool", "groupMetadata": {"operator": "keep"}, "hooks": [foreign],
    }
    assert not list(s.health._owned_records(result, selected, "codex", s.host, targets))
    desired_targets, _ = s.health._selected_hook_targets(desired)
    registered = list(s.health._owned_records(result, selected, "codex", s.host, desired_targets))
    assert len(registered) == owned_count - len(retiring)
    assert {row[5].marker for row in registered} == selected - retiring
    for event, _, _, group, handler, record in registered:
        assert event == "PostToolUse" and group["matcher"] == "NewTool"
        assert {key: handler[key] for key in extras[record.marker]} == extras[record.marker]
        assert handler["statusMessage"] == PI._CODEX_HOOK_STATUS_MESSAGES[record.marker]
    published = {p: (p.read_bytes(), p.stat().st_ino) for p in (s.common, s.sidecar)}
    assert PI.install("codex", chosen) == 0
    assert all((p.read_bytes(), p.stat().st_ino) == value for p, value in published.items())


def test_retained_catalog_reads_its_own_literals_without_executing(tmp_path):
    catalog = tmp_path / "universal_hooks_manifest.py"
    catalog.write_text(
        'raise RuntimeError("past release must not run")\n'
        'REGISTERED_HOOK_STEMS_BY_PLATFORM = {"codex": frozenset({"old-hook"})}\n'
        'HOOK_METADATA = (("old-hook", "hooks", "Stop", None),)\n'
        'HOOK_DIRECTORY_OVERRIDES = {("codex", "old-hook"): "scripts"}\n'
        'HOOK_SCRIPT_OVERRIDES = {"old-hook": "other.py"}\n',
        encoding="utf-8",
    )
    assert PI._HOOK_MANIFEST.retained_hook_specs(catalog, "codex", tmp_path) == [
        ("old-hook", tmp_path / "scripts" / "other.py", "Stop", None),
    ]

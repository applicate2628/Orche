"""Retained-hook selection must be independent of the caller's project.

This fixture uses the real health/catalog/registration owners. The selected
package and native trust response are synthetic; no hook or SDK process runs.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys

import pytest

from _filesystem_fixture_support import _make_directory_junction, _make_file_symlink
from test_hook_health import ROOT
from test_distribution_payload_seal import payload_seal
from scripts import production_installer as installer
from test_hook_runtime_installers import HELPER


@pytest.mark.parametrize("link_shape", [
    pytest.param("explicit", id="explicit-owner"),
    pytest.param("file", id="ordinary-verified-installation",
                 marks=pytest.mark.skipif(os.name != "nt", reason="local Windows retained deployment")),
    pytest.param("parent", id="ordinary-linked-home",
                 marks=pytest.mark.skipif(os.name != "nt", reason="local Windows retained deployment")),
    pytest.param("parent-selection", id="ordinary-junction-selection",
                 marks=pytest.mark.skipif(os.name != "nt", reason="local Windows retained deployment")),
])
def test_retained_hook_selection_from_both_projects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys, link_shape
) -> None:
    local_selection = link_shape != "explicit"
    host = "windows" if os.name == "nt" else "posix"
    profile = tmp_path / "profile"
    logical = profile / ".agents" / "skills" / "lead"
    retained = tmp_path / "retained" / "app" / "src.codex" / "skills" / "lead"
    # Use the real installer projection, not a source import with an explicit package root.
    scripts = logical / "scripts"
    needed = {*(scripts / p for p in installer.CODEX_RUNTIME_HELPERS), scripts / "private_object_namespace.py"}
    for source, destination in installer._runtime_file_destinations(ROOT, scripts, include_codex_helpers=True):
        if destination in needed:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
    spec = importlib.util.spec_from_file_location("installed_shared_hook_health", scripts / "check-hook-health.py")
    checker = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, checker)
    spec.loader.exec_module(checker)
    manifest = checker._hook_manifest(logical)
    package = tmp_path / "retained"
    if local_selection:
        catalog = package / "app/scripts/universal_hooks_manifest.py"
        catalog.parent.mkdir(parents=True)
        original = (ROOT / "scripts/universal_hooks_manifest.py").read_text(encoding="utf-8")
        # Deliberate version skew: one registered script moved between catalog-owned directories.
        catalog.write_text("raise AssertionError('retained catalog code must not run')\n" + original.replace(
            'HOOK_DIRECTORY_OVERRIDES = {', 'HOOK_DIRECTORY_OVERRIDES = {("codex", "check-git-push-gate"): "hooks", '), encoding="utf-8")
        specs = manifest.retained_hook_specs(catalog, "codex", retained)
    else:
        specs = manifest.registered_hook_specs("codex", retained)
    # Synthetic executable and scripts are never launched by this test.
    python = (tmp_path / "retained" / "python" /
              ("python.exe" if host == "windows" else "python3"))
    python.parent.mkdir(parents=True)
    python.write_bytes(b"synthetic interpreter fixture")
    python.chmod(0o755)
    config = {"hooks": {}}
    records = []
    registered = tmp_path / "shared" / "hooks.json"
    registered.parent.mkdir()
    for _stem, path, _event, _matcher in manifest.registered_hook_specs("codex", logical):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("raise AssertionError('fixture hook must not run')\n", encoding="utf-8")
    for stem, script, event, matcher in specs:
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("raise AssertionError('fixture hook must not run')\n", encoding="utf-8")
        selected = HELPER.resolve_hook_target(str(script), host, "codex",
                                              python_executable=str(python))
        entry = HELPER.build_codex_entry(selected, host, event, matcher)
        config["hooks"].setdefault(event, []).append(entry)
        records.append({
            "eventName": event, "matcher": entry.get("matcher"), "handlerType": "command",
            "command": entry["hooks"][0]["command"], "sourcePath": str(registered),
            "enabled": True, "trustStatus": "trusted", "currentHash": "sha256:fixture",
        })
    registered.write_bytes(HELPER.encode_hook_config(config))
    target = profile / ".codex" / "hooks.json"
    if link_shape in ("parent", "parent-selection"):
        _make_directory_junction(target.parent, registered.parent)
    else:
        _make_file_symlink(target, registered)
    inventory = registered.with_name(checker.INVENTORY_NAME)
    checker.write_codex_inventory(target=target, specs=specs, inventory_path=inventory,
                                  host_os=host, portable=True)
    before = registered.read_bytes(), inventory.read_bytes()
    calls = []
    monkeypatch.setattr(checker, "_codex_hooks_list",
                        lambda **kwargs: calls.append(kwargs) or records)
    project_a, project_b = tmp_path / "project-a", tmp_path / "unrelated" / "project-b"
    project_a.mkdir()
    project_b.mkdir(parents=True)
    local = tmp_path / "local-data"
    local.mkdir()
    monkeypatch.setattr(checker, "_retained_selection_home", lambda: local)
    kwargs = dict(target=target, platform="codex", host_os=host, repo_root=logical,
                  verify_fires=False, inventory_path=inventory, codex_trust_mode="require",
                  codex_command=[str(python)], codex_home=target.parent)

    # The shared pair must never itself imply local authority. No installed
    # selection or trust lookup exists yet, including for the skewed catalog.
    with pytest.raises(checker._HookHealthFailure) as failure:
        checker.verify_config(**kwargs, query_cwd=project_a)
    assert failure.value.stable_id == "E_HOOK_INVENTORY_TARGET_INVALID"
    assert not calls and not list(local.iterdir())
    if not local_selection:
        # Preserve the original separately supported explicit route, including
        # POSIX where there is no detached-platform selection implementation.
        for cwd in (project_a, project_b):
            monkeypatch.chdir(cwd)
            previous = len(calls)
            messages = checker.verify_config(**kwargs, installed_root=retained, query_cwd=cwd)
            assert sum(m.startswith("PASS codex ") for m in messages) == len(specs)
            assert len(calls) == previous + 1 and calls[-1]["query_cwd"] == cwd
        records[0]["enabled"] = False
        with pytest.raises(ValueError, match="CODEX_HOOK_TRUST_DISABLED"):
            checker.verify_config(**kwargs, installed_root=retained, query_cwd=project_b)
        assert (registered.read_bytes(), inventory.read_bytes()) == before
        return

    entry = package / "app/install.py"
    entry.write_text("raise AssertionError('selected installer must never execute')\n", encoding="utf-8")
    evidence = b"synthetic CPython evidence"
    (package / "runtime-evidence.json").write_bytes(evidence)
    (package / "candidate-inputs.json").write_bytes(b"independent candidate identity")
    candidate = hashlib.sha256((package / "candidate-inputs.json").read_bytes()).hexdigest()
    marker = dict(schemaVersion=3, product="Orche", release="fixture", target="windows-x64",
                  python="python/python.exe", entry="app/install.py", runtimeProfile="cpython-stdlib-only",
                  runtimeEvidence="runtime-evidence.json", runtimeEvidenceSha256=hashlib.sha256(evidence).hexdigest())
    (package / "bundle.json").write_text(json.dumps(marker), encoding="utf-8")
    authority = tmp_path / "independent-seal.json"
    authority.write_bytes(payload_seal(package))
    pin = hashlib.sha256(authority.read_bytes()).hexdigest()
    monkeypatch.setattr(installer, "_hook_health_module", lambda root: checker)
    monkeypatch.setenv("HOME", str(profile))
    monkeypatch.setenv("USERPROFILE", str(profile))
    argv = ["--global", "--select-shared-hook-runtime", str(package), str(authority), pin, candidate]
    if link_shape == "parent":
        assert installer.install("codex", argv) == 0
        _exercise_linked_home_wrapper(tmp_path, monkeypatch, capsys, checker, target,
                                      scripts, records, calls, project_a, project_b)
        assert (registered.read_bytes(), inventory.read_bytes()) == before
        return

    select = lambda digest=pin: installer._select_shared_hook_runtime(
        ROOT, target.parent, (str(package), str(authority), digest, candidate), dry_run=False)
    # Bad builder proof and mutually consistent, but wrong shared commands must
    # never create a local binding (nor invoke a model or rewrite shared data).
    with pytest.raises(ValueError):
        select("0" * 64)
    prior_records = registered.read_bytes(), inventory.read_bytes()
    wrong = json.loads(registered.read_bytes())
    first = next(group for groups in wrong["hooks"].values() for group in groups)
    other = tmp_path / "unselected" / "python.exe"
    other.parent.mkdir()
    other.write_bytes(b"synthetic")
    hook_argv = checker._command_argv(first["hooks"][0], "codex", host)
    first["hooks"][0]["command"] = checker.serialize_windows_hook_command((str(other), *hook_argv[1:]))
    registered.write_bytes(HELPER.encode_hook_config(wrong))
    checker.write_codex_inventory(target=target, specs=specs, inventory_path=inventory, host_os=host, portable=True)
    with pytest.raises(ValueError):
        select()
    assert not list(local.iterdir())
    registered.write_bytes(prior_records[0])
    inventory.write_bytes(prior_records[1])

    assert installer.install("codex", argv + ["--dry-run"]) == 0
    assert not list(local.iterdir())

    # Abort after the exact new private stage has been built; no active selection
    # or accumulating retry residue is allowed to survive the verified failure.
    owner = checker._retained_selection_owner()
    packet = owner.qualified(target, package, pin, candidate, seal=authority)[0]
    rechecks = []
    def changed_registration():
        rechecks.append(True)
        if len(rechecks) == 2:
            raise ValueError("changed shared registration")
    with pytest.raises(ValueError, match="changed shared registration"):
        owner.store(local, packet, changed_registration, same_path=checker._same_path)
    assert owner._read(local) is None
    assert not list(owner._base(local).glob("preparing-*"))

    assert installer.install("codex", argv) == 0
    assert installer.install("codex", argv) == 0  # idempotent handoff
    alternate = owner._wire(str(target).upper(), str(package).upper(), pin, candidate)
    owner.store(local, alternate, lambda: None, same_path=checker._same_path)
    assert owner._read(local) == packet  # logically identical target and evidence
    assert owner.selected(local, Path(str(target).upper()), same_path=checker._same_path)[0] == packet

    capsys.readouterr()
    for cwd in (project_a, project_b):
        for mode in ("require", "report"):
            monkeypatch.chdir(cwd)
            count = len(calls)
            # Ordinary require mode uses the exact provider_prompt arguments.
            # The read-only diagnostic must select the same package in report mode.
            monkeypatch.setattr(sys, "argv", [str(scripts / "check-hook-health.py"), "--target", str(target),
                "--platform", "codex", "--host-os", host, "--codex-trust-mode", mode,
                "--codex-command-json", json.dumps([str(python)]), "--codex-home", str(target.parent),
                "--query-cwd", str(cwd)])
            assert checker.main() == 0
            assert sum(m.startswith("PASS codex ") for m in capsys.readouterr().out.splitlines()) == len(specs)
            assert len(calls) == count + 1 and calls[-1]["query_cwd"] == cwd
    records[0]["enabled"] = False
    with pytest.raises(ValueError, match="CODEX_HOOK_TRUST_DISABLED"):
        checker.verify_config(**kwargs, query_cwd=project_b)
    records[0]["enabled"] = True
    # Same selected names and shared registrations no longer qualify a modified package.
    entry.write_text("raise AssertionError('changed')\n", encoding="utf-8")
    count = len(calls)
    with pytest.raises(ValueError):
        checker.verify_config(**kwargs, query_cwd=project_b)
    assert len(calls) == count and (registered.read_bytes(), inventory.read_bytes()) == before


def _exercise_linked_home_wrapper(tmp_path, monkeypatch, capsys, checker, target,
                                  scripts, records, calls, project_a, project_b):
    """Reach the ordinary wrapper's trust gate; never start a provider or hook."""
    from contextlib import redirect_stdout, redirect_stderr
    from io import StringIO
    from types import SimpleNamespace
    from test_prompt_wrapper_oracle import owner as wrapper

    # Prepare a different inert home and its junction before reducing the
    # fixture environment. Retargeting uses only these fixture-owned aliases.
    other_home = tmp_path / "other-home"
    other_home.mkdir()
    next_alias = tmp_path / "next-linked-home"
    _make_directory_junction(next_alias, other_home)

    # Only the fixture home is selected; no ambient provider credentials.
    monkeypatch.setattr(wrapper.os, "environ", {"USERPROFILE": str(target.parent.parent),
                        "HOME": str(target.parent.parent), "TEMP": str(tmp_path), "TMP": str(tmp_path)})
    command_path = (scripts / "check-hook-health.py").resolve()
    monkeypatch.setattr(wrapper, "resolve_provider_command", lambda _:
        wrapper.ResolvedProviderCommand((str(Path(sys.executable).resolve()), str(command_path)),
                                        command_path, "explicit-absolute-binding"))
    monkeypatch.setattr(wrapper, "codex_hook_health_helper", lambda _: command_path)
    probes = []
    def support(_runner, argv, **_kwargs):
        stdout, stderr = StringIO(), StringIO()
        with monkeypatch.context() as local_patch:
            local_patch.setattr(sys, "argv", argv[1:])
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = checker.main()
        probes.append((Path(argv[argv.index("--target") + 1]), code))
        return (SimpleNamespace(outcome="success" if code == 0 else "error", target_exit_code=code),
                stdout.getvalue().encode(), stderr.getvalue().encode())
    monkeypatch.setattr(wrapper, "run_support_command", support)
    monkeypatch.setattr(wrapper, "prompt_bytes", lambda *_args, **_kwargs: b"fixture")
    reached = []
    def stop_before_capture(_lifecycle, *_args, **_kwargs):
        reached.append(True)
        raise PermissionError("fixture stops before provider launch")
    monkeypatch.setattr(wrapper.RunCaptureLifecycle, "_acquire", stop_before_capture)
    monkeypatch.setattr(wrapper, "run_provider_process", lambda *_args, **_kwargs:
                        pytest.fail("provider launch is outside this fixture"))

    def launch(cwd, label, *, trusted):
        monkeypatch.chdir(cwd)
        capsys.readouterr()
        before_probe, before_native, before_capture = len(probes), len(calls), len(reached)
        assert wrapper.launch("codex", ["linked-home-fixture", "--terminal-receipt",
                                       str(tmp_path / (label + ".receipt"))]) != 0
        output = capsys.readouterr().err
        assert len(probes) == before_probe + 1
        if trusted:
            assert probes[-1] == (target, 0)
            assert len(calls) == before_native + 1
            assert calls[-1]["query_cwd"] == cwd
            assert len(reached) == before_capture + 1
            assert "E_EXTERNAL_CAPTURE_SETUP" in output
        else:
            assert probes[-1][1] != 0 and len(reached) == before_capture
            assert "E_EXTERNAL_PROVIDER_HOOK_TRUST" in output

    launch(project_a, "linked-a", trusted=True)
    launch(project_b, "linked-b", trusted=True)
    records[0]["enabled"] = False
    count = len(calls)
    launch(project_b, "native-disabled", trusted=False)
    assert len(calls) == count + 1  # actual native trust query still refuses
    records[0]["enabled"] = True
    # Physical equality is not permission to substitute a different logical home.
    monkeypatch.setenv("CODEX_HOME", str(target.parent.resolve()))
    count = len(calls)
    launch(project_a, "unbound-home", trusted=False)
    assert len(calls) == count

    # A different effective home after successful trust is not the home
    # bound into the pending provider launch.
    monkeypatch.delenv("CODEX_HOME")
    def rebind_after_trust(runner, args, **kwargs):
        answer = support(runner, args, **kwargs)
        assert answer[0].target_exit_code == 0
        assert os.path.isjunction(target.parent) and os.path.isjunction(next_alias)
        target.parent.rename(tmp_path / "previous-linked-home")
        next_alias.rename(target.parent)
        return answer
    monkeypatch.setattr(wrapper, "run_support_command", rebind_after_trust)
    count, before_capture = len(calls), len(reached)
    capsys.readouterr()
    assert wrapper.launch("codex", ["linked-home-fixture", "--terminal-receipt",
                                   str(tmp_path / "changed-home.receipt")]) != 0
    assert probes[-1] == (target, 0) and len(calls) == count + 1
    assert target.parent.resolve() == other_home.resolve()
    assert "E_EXTERNAL_PROVIDER_HOOK_TRUST" in capsys.readouterr().err
    assert len(reached) == before_capture


def test_versioned_retained_hook_uses_only_its_sealed_python_flags(tmp_path):
    # These are literal command identities, not a provider trust decision.
    from _module_loading_support import load_module
    checker = load_module(ROOT / "scripts/check-hook-health.py", "retained_flags_checker")
    source = tmp_path / "hooks.json"
    py = tmp_path / "python.exe"
    hook = tmp_path / "test-hook.py"
    from types import SimpleNamespace
    authority = SimpleNamespace(link_chain=(source,), resolved_target=source)
    def identity(flags):
        return {checker.canonical_identity("Stop", [str(py), *flags, str(hook)],
                    "windows", matcher=None, source_path=source)}
    specs = [("test-hook", hook, "Stop", None)]
    for declared in ((), ("-B",)):
        binding = (b"scoped-selection", py, hook.parent, specs, declared)
        checker._require_retained_hook_set(binding, authority, {"test-hook"}, identity(declared), "windows")
        for other in ((), ("-B",), ("-u",), ("-B", "-B")):
            if other != declared:
                with pytest.raises(checker._HookHealthFailure, match="verified retained package"):
                    checker._require_retained_hook_set(binding, authority, {"test-hook"}, identity(other), "windows")

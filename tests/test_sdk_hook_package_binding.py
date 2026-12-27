"""Explicit nonauthorizing hook package selection; no model or native process."""
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from test_sdk_runtime import fixture as runtime_fixture
from test_sdk_dispatch import binding
from sdk_execution import runtime, dispatch
import provider_prompt


def test_package_selection_is_part_of_immutable_request(tmp_path):
    request, selection = runtime_fixture(tmp_path)
    selected = replace(selection, installed_hook_root=str(tmp_path / 'installed lead'))
    assert runtime.CodexRuntimeSelection.from_dict(selected.to_dict()) == selected
    assert runtime.request_sha256(request, selected) != runtime.request_sha256(request, selection)


@pytest.mark.parametrize('root', ['', '.', 'relative/root', True, 0, '/bad\nroot', '/bad\x00root', '/bad\x7froot'])
def test_selection_rejects_nonabsolute_or_control_paths(tmp_path, root):
    _, selection = runtime_fixture(tmp_path)
    with pytest.raises(runtime.RuntimeBindingError): replace(selection, installed_hook_root=root)


def test_version_one_stays_closed_version_two_requires_package(tmp_path):
    path = tmp_path / 'binding.json'
    root = str(tmp_path / 'installed lead')
    for value in [dict(binding(), installedHookRoot=root), dict(binding(), schemaVersion=2),
                  dict(binding(), schemaVersion=3, installedHookRoot=root),
                  dict(binding(), schemaVersion=2, installedHookRoot='relative')]:
        path.write_text(json.dumps(value))
        with pytest.raises(dispatch.DispatchError): dispatch.read_binding(path)
    for value in [binding(), dict(binding(), schemaVersion=2, installedHookRoot=root)]:
        path.write_text(json.dumps(value))
        assert dispatch.read_binding(path) == value


def test_trust_owner_receives_exact_explicit_package_without_inference(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(provider_prompt, 'codex_hook_health_helper', lambda _: tmp_path / 'check-hook-health.py')
    monkeypatch.setattr(provider_prompt, 'run_support_command', lambda runner, args, **kwargs:
                        (calls.append(args) or SimpleNamespace(outcome='success', target_exit_code=0), b'', b''))
    for root in [None, tmp_path / 'selected package']:
        assert provider_prompt.require_codex_hook_trust(None, ['git-fixture'], tmp_path / 'custom-home', tmp_path,
                                                       installed_root=root) == 0
    assert '--installed-root' not in calls[0]
    assert calls[1][calls[1].index('--installed-root') + 1] == str(tmp_path / 'selected package')


@pytest.mark.parametrize("case", ["stable", "before-trust", "during-trust", "explicit-alias"])
def test_sdk_default_hook_home_keeps_witness_and_pins_worker(tmp_path, monkeypatch, case):
    from _filesystem_fixture_support import _make_directory_junction
    from test_sdk_dispatch import fixture as dispatch_fixture
    from test_hook_health import CHECKER
    from subprocess import list2cmdline
    from process_supervision import sdk_worker
    from process_supervision.process_runner import ProcessRunnerV1
    from sdk_execution import dispatch

    original_auth = provider_prompt.resolve_provider_auth_configuration
    selected, binding_file, source = dispatch_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(provider_prompt, "resolve_provider_auth_configuration", original_auth)
    physical = Path(source.pop("CODEX_HOME"))
    profile = tmp_path / "synthetic user"
    logical = profile / ".codex"
    _make_directory_junction(logical, physical)
    hook = tmp_path / "inert-hook.py"
    hook.touch()
    (physical / "hooks.json").write_text(json.dumps({"hooks": {"Stop": [{"hooks": [
        {"type": "command", "command": list2cmdline(["python.exe", str(hook)])}]}]}}))
    registered = CHECKER._inventory_authority(logical / "hooks.json", None, for_write=True)
    CHECKER.write_codex_inventory(target=logical / "hooks.json", inventory_path=registered.inventory,
                                  host_os="windows", specs=[(hook.stem, hook, "Stop", None)], portable=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: profile))
    source["OPENAI_API_KEY"] = "fixture-only-never-authenticated"
    if case == "explicit-alias":
        source["CODEX_HOME"] = str(logical)
    prepared = dispatch.prepare_dispatch(selected, binding_file, source_environment=source,
                                         cancellation_probe=lambda: False)
    assert Path(prepared.selection.codex_home) == physical
    trust, workers = [], []

    def replace_alias():
        logical.rmdir()
        other = tmp_path / "different profile"
        other.mkdir()
        _make_directory_junction(logical, other)

    def probe(_runner, args, **kwargs):
        # Run the real portable-inventory read; the native provider remains inert.
        target = Path(args[args.index("--target") + 1])
        trust.append(target)
        authority = CHECKER._inventory_authority(target, None, for_write=False)
        try:
            CHECKER._load_codex_inventory(authority.inventory, target=target, authority=authority, host_os="windows")
        except CHECKER._HookHealthFailure as error:
            return SimpleNamespace(outcome="failed", target_exit_code=1), b"", error.stable_id.encode()
        if case == "during-trust":
            replace_alias()
        return SimpleNamespace(outcome="success", target_exit_code=0), b"", b""

    def worker(_runner, _request, **kwargs):
        # The actual provider must receive only the initially selected physical home.
        workers.append(dict((row.name, row.value) for row in kwargs["environment"])["CODEX_HOME"])
        return "inert worker"

    monkeypatch.setattr(provider_prompt, "run_support_command", probe)
    monkeypatch.setattr(sdk_worker, "run_sdk_worker", worker)
    if case == "before-trust":
        replace_alias()
    with ProcessRunnerV1() as runner:
        if case == "explicit-alias":
            with pytest.raises(runtime.RuntimeBindingError, match="selected_home_environment_mismatch"):
                prepared.execute(runner)
            assert not trust and not workers
            return
        result = prepared.execute(runner)
    if case == "stable":
        assert trust == [logical / "hooks.json"]
        assert workers == [str(physical)] and result.observation == "inert worker"
    else:
        assert trust == ([] if case == "before-trust" else [logical / "hooks.json"])
        assert not workers and result.observation is None
        assert result.terminal["status"] == "blocked"


def test_sdk_worker_cannot_write_selected_default_hook_home_or_intermediate(tmp_path, monkeypatch):
    from _filesystem_fixture_support import _make_directory_junction
    from test_sdk_worker_runtime import worker_fixture

    request, selection, _ = worker_fixture(tmp_path, monkeypatch)
    physical = Path(selection.codex_home)
    pivot = Path(request.write_workspace) / "intermediate"
    logical = tmp_path / "user" / ".codex"
    _make_directory_junction(pivot, physical)
    _make_directory_junction(logical, pivot)
    selected = replace(selection, default_hook_home=str(logical))
    with pytest.raises(runtime.RuntimeBindingError, match="overlaps_protected_state"):
        runtime.validate_worker_custody(request, selected)
    logical.rmdir()
    _make_directory_junction(logical, physical)
    assert runtime.validate_worker_custody(request, selected)


@pytest.mark.parametrize("case", ["legacy", "different-default", "explicit-environment"])
def test_lower_level_sdk_never_infers_or_substitutes_logical_default(tmp_path, monkeypatch, case):
    from _filesystem_fixture_support import _make_directory_junction
    from process_supervision import sdk_worker
    from process_supervision.process_runner import ProcessRunnerV1
    import time

    request, selection = runtime_fixture(tmp_path)
    physical = Path(selection.codex_home)
    logical = tmp_path / "user" / ".codex"
    _make_directory_junction(logical, physical)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: logical.parent))
    source = {}
    if case == "different-default":
        other = tmp_path / "unselected" / ".codex"
        _make_directory_junction(other, physical)
        selection = replace(selection, default_hook_home=str(other))
    elif case == "explicit-environment":
        selection = replace(selection, default_hook_home=str(logical))
        source = {"CODEX_HOME": str(physical)}
    assert ("default_hook_home" in selection.to_dict()) == (case != "legacy")
    assert runtime.CodexRuntimeSelection.from_dict(selection.to_dict()) == selection
    trust, workers = [], []
    monkeypatch.setattr(provider_prompt, "require_codex_hook_trust",
                        lambda _r, _c, home, *_a, **_k: trust.append(home) or 0)
    monkeypatch.setattr(sdk_worker, "run_sdk_worker", lambda *_a, **_k: workers.append(1) or "inert")
    with ProcessRunnerV1() as runner:
        run = runtime.run_codex(request, selection, owner=runner, source_environment=source,
                                authority=lambda *_: None, cancellation_probe=lambda: False,
                                deadline_monotonic=time.monotonic() + 60, started_at="2026-10-23T10:00:00Z")
    if case == "legacy":
        assert trust == [physical] and workers == [1]
    else:
        assert not trust and not workers and run.terminal["status"] == "blocked"

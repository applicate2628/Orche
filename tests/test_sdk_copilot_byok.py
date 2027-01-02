"""Offline route and credential-isolation regression; no SDK or model is used."""
import asyncio
from dataclasses import replace
import os
from types import SimpleNamespace

import pytest

from test_sdk_copilot import FakeSdk, request
from test_sdk_copilot_runtime import selection
import provider_prompt as owner
from sdk_execution import copilot, runtime

ENDPOINT = "https://api.example.invalid/v1"
KEY = "fixture-provider-key"


def byok_source(**overrides):
    return {
        "COPILOT_AUTH_MODE": "byok",
        "COPILOT_BYOK_BASE_URL": ENDPOINT,
        "COPILOT_BYOK_API_KEY": KEY,
        **overrides,
    }


def test_explicit_byok_auth_reuses_existing_secret_transport_and_drops_ambient_keys():
    auth = owner.resolve_provider_auth_configuration("copilot", byok_source(
        GH_TOKEN="not selected", OPENAI_API_KEY="not selected"))
    assert auth.mode == "copilot-byok-openai"
    assert auth.child_environment["COPILOT_BYOK_API_KEY"] == KEY
    assert auth.child_environment["COPILOT_AUTH_MODE"] == "byok"
    assert auth.child_environment["COPILOT_BYOK_BASE_URL"] == ENDPOINT
    assert "GH_TOKEN" not in auth.child_environment and "OPENAI_API_KEY" not in auth.child_environment
    assert KEY.encode() in owner.resolve_provider_output_context(auth).needles


@pytest.mark.parametrize("changes", [
    {"COPILOT_AUTH_MODE": "", "COPILOT_GITHUB_TOKEN": "token"},
    {"COPILOT_AUTH_MODE": "unknown"},
    {"COPILOT_BYOK_API_KEY": "", "OPENAI_API_KEY": "not selected"},
    {"COPILOT_GITHUB_TOKEN": "other-route"},
    {"COPILOT_BYOK_BASE_URL": ""},
    {"COPILOT_BYOK_BASE_URL": "http://api.example.invalid/v1"},
    {"COPILOT_BYOK_BASE_URL": "https://private@api.example.invalid/v1"},
    {"COPILOT_BYOK_BASE_URL": ENDPOINT + "?token=private"},
    {"COPILOT_BYOK_BASE_URL": ENDPOINT + "#private"},
    {"COPILOT_BYOK_BASE_URL": ENDPOINT + "/../other"},
    {"COPILOT_BYOK_BASE_URL": "https://api.example.invalid:99999/v1"},
    {"COPILOT_BYOK_BASE_URL": ENDPOINT + "\\foo"},
    {"COPILOT_BYOK_BASE_URL": "https://other.example.invalid/" + KEY},
])
def test_invalid_or_mixed_auth_never_falls_into_the_other_route(changes):
    with pytest.raises(ValueError) as error:
        owner.resolve_provider_auth_configuration("copilot", byok_source(**changes))
    assert KEY not in str(error.value)
    assert "private" not in str(error.value)


def test_legacy_token_selection_retains_old_wire_shape(tmp_path):
    selected = selection(tmp_path)
    assert "byok_base_url" not in selected.to_dict()
    assert copilot.CopilotRuntimeSelection.from_dict(selected.to_dict()) == selected
    assert owner.resolve_provider_auth_configuration("copilot", {
        "COPILOT_GITHUB_TOKEN": "fixture-github-token"}).mode == "copilot-explicit-token"
    with pytest.raises(ValueError):
        runtime.prepare_environment(selected, byok_source())


def test_selected_endpoint_binds_request_and_receiving_context(tmp_path):
    req = request()
    base = selection(tmp_path)
    selected = replace(base, auth_mode="copilot-byok-openai", byok_base_url=ENDPOINT)
    moved = replace(selected, byok_base_url="https://other.example.invalid/v1")
    assert copilot.CopilotRuntimeSelection.from_dict(selected.to_dict()) == selected
    assert runtime.request_sha256(req, selected) != runtime.request_sha256(req, moved)
    assert runtime.continuation_context_sha256(req, selected) != runtime.continuation_context_sha256(req, moved)
    assert runtime.continuation_context_sha256(req, selected) != runtime.continuation_context_sha256(req, base)
    assert KEY not in repr(selected) and KEY not in repr(runtime.selected_sdk_execution(req, selected))
    with pytest.raises(ValueError):
        runtime.prepare_environment(moved, byok_source())


def test_registry_rejects_ambiguous_or_different_routes_before_handoff(tmp_path):
    from sdk_execution import dispatch
    from sdk_execution.contracts import json_text

    selected = replace(selection(tmp_path), auth_mode=owner.COPILOT_BYOK_AUTH_MODE, byok_base_url=ENDPOINT)
    admitted = request(account_binding="named-provider")
    path = tmp_path / "providers.json"
    provider = dict(name=admitted.account_binding, baseUrl=ENDPOINT, apiKey=KEY, wireApi="responses")
    model = dict(provider=admitted.account_binding, id=admitted.model)
    for providers, models, environment in [
        ([provider, provider], [model], {}),
        ([provider], [model, model], {}),
        ([provider], [dict(model, provider="unselected")], {}),
        ([provider], [dict(model, wireModel="other-model")], {}),
        ([dict(provider, baseUrl=ENDPOINT + "/changed")], [model], {}),
        ([dict(provider, wireApi="completions")], [model], {}),
        ([dict(provider, apiKeyCommand="never-execute")], [model], {}),
        ([dict(provider, bearerToken=os.urandom(16).hex())], [model], {}),
        ([provider], [model], {"COPILOT_GITHUB_TOKEN": os.urandom(16).hex()}),
    ]:
        path.write_text(json_text(dict(providers=providers, models=models)), encoding="utf-8")
        with pytest.raises(dispatch.DispatchError, match="^E_COPILOT_SDK_REGISTRY_PROFILE_INVALID$"):
            dispatch.resolve_copilot_registry_profile(
                admitted.account_binding, path=path, request=admitted, selection=selected,
                revision="revision-1", source_environment=environment,
            )

    # The component checker normalizes '..'. Never open a different,
    # unnormalized path (e.g. through a symlink) after checking it.
    path.write_text(json_text(dict(providers=[provider], models=[model])), encoding="utf-8")
    (tmp_path / "nested").mkdir()
    with pytest.raises(dispatch.DispatchError, match="^E_COPILOT_SDK_REGISTRY_PROFILE_INVALID$"):
        dispatch.resolve_copilot_registry_profile(
            admitted.account_binding, path=tmp_path / "nested" / ".." / path.name, request=admitted,
            selection=selected, revision="revision-1", source_environment={},
        )



def test_host_selected_registry_file_symlink_reads_same_private_profile(tmp_path):
    from sdk_execution import dispatch
    from sdk_execution.contracts import json_text
    from test_sdk_ledger import create_fixture_symlink

    selected = replace(selection(tmp_path), auth_mode=owner.COPILOT_BYOK_AUTH_MODE, byok_base_url=ENDPOINT)
    admitted = request(account_binding='named-provider')
    target = tmp_path / 'registry-data.json'
    path = tmp_path / 'providers.json'
    provider = dict(name=admitted.account_binding, baseUrl=ENDPOINT, apiKey=KEY, wireApi='responses')
    model = dict(provider=admitted.account_binding, id=admitted.model)
    target.write_text(json_text(dict(providers=[provider], models=[model])), encoding='utf-8')
    create_fixture_symlink(path, target)

    def resolve(registry):
        return dispatch.resolve_copilot_registry_profile(
            admitted.account_binding, path=registry, request=admitted, selection=selected,
            revision='revision-1', source_environment={},
        )

    direct = resolve(target)
    linked = resolve(path)
    assert linked.account_binding == direct.account_binding
    assert linked.revision == direct.revision
    assert linked.selection == direct.selection
    assert linked.request_sha256 == direct.request_sha256
    assert dict(linked._source) == dict(direct._source)
    assert KEY not in repr(linked)


def test_host_selected_registry_relative_link_is_stable_during_read(tmp_path, monkeypatch):
    from sdk_execution import dispatch
    from sdk_execution.contracts import json_text
    from test_sdk_ledger import create_fixture_symlink

    selected = replace(selection(tmp_path), auth_mode=owner.COPILOT_BYOK_AUTH_MODE, byok_base_url=ENDPOINT)
    admitted = request(account_binding='named-provider')
    directory = tmp_path / 'config'
    directory.mkdir()
    path = directory / 'providers.json'
    target = tmp_path / 'registry-data.json'
    replacement = tmp_path / 'replacement.json'
    provider = dict(name=admitted.account_binding, baseUrl=ENDPOINT, apiKey=KEY, wireApi='responses')
    model = dict(provider=admitted.account_binding, id=admitted.model)
    payload = json_text(dict(providers=[provider], models=[model]))
    target.write_text(payload, encoding='utf-8')
    replacement.write_text(payload, encoding='utf-8')
    create_fixture_symlink(path, os.path.join('..', target.name))

    def resolve(registry):
        return dispatch.resolve_copilot_registry_profile(
            admitted.account_binding, path=registry, request=admitted, selection=selected,
            revision='revision-1', source_environment={},
        )

    assert dict(resolve(path)._source) == dict(resolve(target)._source)
    original = dispatch._read_sdk_json

    def change_link_after_read(registry, limit, **kwargs):
        value = original(registry, limit, **kwargs)
        path.unlink()
        path.symlink_to(replacement)
        return value

    monkeypatch.setattr(dispatch, '_read_sdk_json', change_link_after_read)
    with pytest.raises(dispatch.DispatchError, match='^E_COPILOT_SDK_REGISTRY_PROFILE_INVALID$'):
        resolve(path)


@pytest.mark.parametrize('target_kind', ['missing', 'directory', 'another-link'])
def test_host_selected_registry_link_rejects_nonordinary_target(tmp_path, target_kind):
    from sdk_execution import dispatch
    from sdk_execution.contracts import json_text
    from test_sdk_ledger import create_fixture_symlink

    selected = replace(selection(tmp_path), auth_mode=owner.COPILOT_BYOK_AUTH_MODE, byok_base_url=ENDPOINT)
    admitted = request(account_binding='named-provider')
    target = tmp_path / 'target'
    if target_kind == 'directory':
        target.mkdir()
    elif target_kind == 'another-link':
        ordinary = tmp_path / 'registry-data.json'
        provider = dict(name=admitted.account_binding, baseUrl=ENDPOINT, apiKey=KEY, wireApi='responses')
        model = dict(provider=admitted.account_binding, id=admitted.model)
        ordinary.write_text(json_text(dict(providers=[provider], models=[model])), encoding='utf-8')
        create_fixture_symlink(target, ordinary)
    path = tmp_path / 'providers.json'
    create_fixture_symlink(path, target, target_is_directory=target_kind == 'directory')
    with pytest.raises(dispatch.DispatchError, match='^E_COPILOT_SDK_REGISTRY_PROFILE_INVALID$'):
        dispatch.resolve_copilot_registry_profile(
            admitted.account_binding, path=path, request=admitted, selection=selected,
            revision='revision-1', source_environment={},
        )


def test_host_registry_link_support_does_not_change_strict_request_binding(tmp_path):
    from sdk_execution import dispatch
    from sdk_execution.contracts import json_text
    from test_sdk_dispatch import binding
    from test_sdk_ledger import create_fixture_symlink

    target = tmp_path / 'binding-data.json'
    path = tmp_path / 'binding.json'
    target.write_text(json_text(binding()), encoding='utf-8')
    assert dispatch.read_binding(target) == binding()
    create_fixture_symlink(path, target)
    with pytest.raises(dispatch.DispatchError, match='^E_CODEX_SDK_BINDING_INVALID$'):
        dispatch.read_binding(path)


def test_host_selected_registry_rejects_stable_read_of_different_file(tmp_path, monkeypatch):
    from sdk_execution import dispatch
    from sdk_execution.contracts import json_text
    from test_sdk_ledger import create_fixture_symlink

    selected = replace(selection(tmp_path), auth_mode=owner.COPILOT_BYOK_AUTH_MODE, byok_base_url=ENDPOINT)
    admitted = request(account_binding='named-provider')
    target = tmp_path / 'registry-data.json'
    other = tmp_path / 'other-fixture.json'
    path = tmp_path / 'providers.json'
    provider = dict(name=admitted.account_binding, baseUrl=ENDPOINT, apiKey=KEY, wireApi='responses')
    model = dict(provider=admitted.account_binding, id=admitted.model)
    payload = json_text(dict(providers=[provider], models=[model]))
    target.write_text(payload, encoding='utf-8')
    other.write_text(payload, encoding='utf-8')
    create_fixture_symlink(path, target)
    original = dispatch._read_sdk_json

    # Controlled ordinary fixture: the stable reader observes another file.
    # No actual race or change to the selected link is needed.
    def different_file(registry, limit, **kwargs):
        return original(other, limit, **kwargs)

    monkeypatch.setattr(dispatch, '_read_sdk_json', different_file)
    with pytest.raises(dispatch.DispatchError, match='^E_COPILOT_SDK_REGISTRY_PROFILE_INVALID$'):
        dispatch.resolve_copilot_registry_profile(
            admitted.account_binding, path=path, request=admitted, selection=selected,
            revision='revision-1', source_environment={},
        )


def test_host_registry_expected_open_identity_refuses_before_payload(tmp_path, monkeypatch):
    from pathlib import Path
    from sdk_execution import dispatch

    target = tmp_path / 'registry-data.json'
    other = tmp_path / 'other-fixture.json'
    target.write_text('{}', encoding='utf-8')
    other.write_text('{}', encoding='utf-8')
    info = target.lstat()
    expected = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    original = Path.open

    with other.open('rb') as opened:
        class UnexpectedStream:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def fileno(self):
                return opened.fileno()

            def read(self, *args):
                pytest.fail('Mismatched opened file must not be read')

        def different_opened_file(registry, *args, **kwargs):
            if registry == target:
                return UnexpectedStream()
            return original(registry, *args, **kwargs)

        monkeypatch.setattr(Path, 'open', different_opened_file)
        with pytest.raises(ValueError):
            dispatch._read_sdk_json(target, 256, _expected_path_identity=expected)

def test_named_host_profiles_bind_distinct_private_sources_before_effect(tmp_path, monkeypatch):
    selected = replace(selection(tmp_path), auth_mode="copilot-byok-openai", byok_base_url=ENDPOINT)
    first = request(account_binding="fixture-profile-a")
    second = replace(first, account_binding="fixture-profile-b", external_dispatch_id="dispatch-b")
    other_key = os.urandom(16).hex()
    key_name = owner.COPILOT_BYOK_KEY_ENV
    first_input = byok_source()

    def record(admitted, revision, source_environment):
        return copilot.CopilotHostProfileRecord(
            account_binding=admitted.account_binding, revision=revision,
            selection=selected, source_environment=source_environment,
        )

    a = record(first, "generation-a", first_input)
    b = record(second, "generation-b", byok_source(**{key_name: other_key}))
    records = {first.account_binding: a, second.account_binding: b}
    authorized = {first, second}
    handoffs = []

    def authorize(admitted, effect):
        if admitted not in authorized:
            raise ValueError("fixture Host revoked admission")

    def prohibit_execution(*_args, **_kwargs):
        pytest.fail("Profile preparation must not launch or claim")

    monkeypatch.setattr(runtime, "claim_launch", prohibit_execution)
    monkeypatch.setattr(copilot, "_load_sdk", prohibit_execution)

    requests = {admitted.account_binding: admitted for admitted in (first, second)}
    authority = SimpleNamespace(resolve=requests.__getitem__, assert_current=authorize)

    def prepare(admitted, revision):
        result = copilot.prepare_copilot_host_profile(
            admitted.account_binding, selected, authority=authority, resolve_profile=records.__getitem__,
            expected_revision=revision,
        )
        handoffs.append(result)
        return result

    # Same endpoint, model, effort and runtime do not make B an authorized A.
    assert first.model == second.model and first.effort == second.effort
    records[first.account_binding] = b
    with pytest.raises(ValueError, match="copilot_host_profile_binding_mismatch"):
        prepare(first, "generation-a")
    records[first.account_binding] = a
    with pytest.raises(ValueError, match="copilot_host_profile_binding_mismatch"):
        prepare(first, "generation-b")
    assert not handoffs

    # Neither the caller's original dictionary nor a received copy can retarget
    # the prepared operation. A subsequent admitted request can still select B.
    first_input[key_name] = other_key
    prepared_a, prepared_b = prepare(first, "generation-a"), prepare(second, "generation-b")
    copy_a = prepared_a._source_environment_for(first, selected)
    copy_a[key_name] = other_key
    first_still_bound = prepared_a._source_environment_for(first, selected)[key_name] == KEY
    second_still_bound = prepared_b._source_environment_for(second, selected)[key_name] == other_key
    assert first_still_bound and second_still_bound
    private_repr = all(KEY not in repr(value) and other_key not in repr(value)
                       for value in (a, b, prepared_a, prepared_b))
    assert private_repr

    # A misbound private credential within the same label/revision also refuses
    # on the existing effect authorization path, not at provider readback.
    records[first.account_binding] = record(first, "generation-a", byok_source(**{key_name: other_key}))
    with pytest.raises(ValueError, match="copilot_host_profile_changed"):
        prepared_a.assert_current(first, "sdk_worker_start")
    assert prepared_b.assert_current(second, "sdk_worker_start") is None
    authorized.remove(second)
    with pytest.raises(ValueError, match="fixture Host revoked admission"):
        prepared_b.assert_current(second, "copilot_start")


@pytest.mark.parametrize("reported_provider,reported_model,can_send", [
    ("orche-byok", "qualified", True),
    ("orche-byok", "bare", True),
    ("orche-byok", "wrong", False),
    ("github", "qualified", False),
    (None, "bare", False),
    (None, "qualified", True),
    (None, "another-catalog", False),
    (None, "extra-model", False),
    (None, "changed-after", True),
    (None, "not-custom", False),
    (None, "mixed-provider", False),
    (None, "changed-shape", True),
    ("", "qualified", False),
])
def test_fresh_worker_forwards_only_one_official_backend_and_checks_the_readback(
    tmp_path, monkeypatch, reported_provider, reported_model, can_send,
):
    from types import SimpleNamespace

    selected = replace(selection(tmp_path), auth_mode="copilot-byok-openai", byok_base_url=ENDPOINT)
    req = request()
    sdk = FakeSdk()
    qualified = f"orche-byok/{req.model}"
    model = {"bare": req.model, "wrong": "different"}.get(reported_model, qualified)
    async def current(**kw):
        provider = reported_provider
        if reported_model == "changed-shape" and "send" in sdk.calls:
            provider = "orche-byok"
        return await _profile(req, provider, model)

    async def status(**kw):
        return SimpleNamespace(has_custom_provider=reported_model != "not-custom")

    sdk.rpc.model.get_current = current
    sdk.rpc.provider = SimpleNamespace(get_status=status)
    sdk.SessionModelListRequest = SimpleNamespace

    async def catalog(options, **kw):
        assert options.skip_cache is True
        assert reported_provider is None and model == qualified
        different = reported_model == "another-catalog" or (reported_model == "changed-after" and "send" in sdk.calls)
        rows = [{"id": "foreign/model" if different else qualified}]
        if reported_model == "mixed-provider":
            rows[0]["provider"] = "github"
        if reported_model == "extra-model":
            rows.append({"id": "foreign/model"})
        return SimpleNamespace(list=rows, providers=None, auto=None)

    sdk.rpc.model.list = catalog
    monkeypatch.setattr(runtime, "assert_current_launch", lambda *_: None)
    monkeypatch.setattr(copilot, "_load_sdk", lambda: sdk)
    monkeypatch.setattr(copilot, "require_supported_byok_sdk", lambda: None)
    for name, value in byok_source().items():
        monkeypatch.setenv(name, value)

    async def authorize(*_):
        pass

    executor = copilot.create_copilot_adapter(req, SimpleNamespace(authorize=authorize, record=authorize), selected)
    assert "COPILOT_BYOK_API_KEY" not in os.environ
    result = asyncio.run(executor.execute(req))
    assert sdk.client_options["github"] == {"use_logged_in_user": False}
    assert sdk.client_options["observability"] == {"log_level": "none"}
    assert sdk.options["model"] == f"orche-byok/{req.model}"
    assert sdk.options["github"] == {"capi": {"enabled": False}, "telemetry_enabled": False}
    inference = sdk.options["inference"]
    assert inference["default_provider"] == "orche-byok"
    assert inference["providers"] == [{
        "name": "orche-byok", "type": "openai", "wire_api": "responses",
        "base_url": ENDPOINT, "api_key": KEY,
    }]
    assert len(inference["models"]) == 1
    assert inference["models"][0]["id"] == req.model
    assert inference["models"][0]["provider"] == "orche-byok"
    assert "COPILOT_BYOK_API_KEY" not in sdk.runtime["env"]
    assert KEY not in repr(result.to_dict()) and KEY not in repr(selected.to_dict())
    accepted = can_send and reported_model not in ("changed-after", "changed-shape")
    assert result.status == ("completed" if accepted else "incomplete")
    assert ("send" in sdk.calls) == can_send


async def _profile(req, provider, model):
    from types import SimpleNamespace

    return SimpleNamespace(model_id=model, reasoning_effort=req.effort, provider_id=provider)


def test_byok_continuation_is_held_before_worker(tmp_path):
    from sdk_execution.contracts import NativeContinuation

    selected = replace(selection(tmp_path), auth_mode="copilot-byok-openai", byok_base_url=ENDPOINT)
    with pytest.raises(ValueError, match="copilot_byok_continuation_unqualified"):
        runtime.validate_admitted_request(request(context_mode="continuation",
            native_continuation=NativeContinuation("prior-dispatch", "prior-evidence", "a" * 64,
                                                   "native-session", "native-turn")), selected)


@pytest.mark.parametrize("selected_version,layout", [
    (None, "ordinary"), (None, "absent"), (None, "legacy"),
    (None, "module-error"), (None, "legacy-error"),
    (None, "unreadable-worker-root"), (None, "unreadable-selected-site"), (None, "visible-candidate"),
    pytest.param(None, "mapped-drive", marks=pytest.mark.skipif(os.name != "nt", reason="Windows drive types")),
    ("1.0.0", "ordinary"), ("2.0.2", "ordinary"),
    ("2.0.1", "ordinary"), ("2.0.1", "shadow"), ("2.0.1", "legacy"), ("2.0.1", "missing-record"),
])
def test_byok_sdk_gate_qualifies_exact_package_and_import_origin_without_sdk_import(
    tmp_path, monkeypatch, capsysbinary, selected_version, layout,
):
    import ctypes
    import importlib.metadata
    import importlib.util
    import sys
    import sysconfig
    from contextlib import contextmanager
    from pathlib import Path
    from types import SimpleNamespace

    from sdk_execution.worker import _probe_copilot_byok_sdk_import

    package = tmp_path / "copilot"
    origin = package / "__init__.py"
    if selected_version is not None or layout == "ordinary":
        package.mkdir()
        origin.write_text("raise AssertionError('must not import vendor')", encoding="utf-8")

    def distribution(name):
        assert name in {"microsoft-copilot-sdk", "github-copilot-sdk"}
        if name == "github-copilot-sdk":
            if layout == "legacy":
                return object()
            if layout == "legacy-error":
                raise OSError("private fixture path")
            raise importlib.metadata.PackageNotFoundError(name)
        if selected_version is None:
            raise importlib.metadata.PackageNotFoundError(name)
        return SimpleNamespace(version=selected_version,
            files=[] if layout == "missing-record" else [Path("copilot/__init__.py")],
            locate_file=lambda entry: tmp_path / entry)

    def find_spec(name):
        assert name == "copilot"
        if layout == "module-error":
            raise ImportError("private fixture path")
        if selected_version is None and layout != "ordinary":
            return None
        return SimpleNamespace(
            origin=str(origin if layout != "shadow" else tmp_path / "foreign/copilot/__init__.py"),
            submodule_search_locations=[str(package)],
        )

    monkeypatch.setattr(importlib.metadata, "distribution", distribution)
    monkeypatch.setattr(importlib.util, "find_spec", find_spec)
    if selected_version == "2.0.1" and layout == "ordinary":
        copilot.require_supported_byok_sdk()
        reason = "ready"
    else:
        reason = ("copilot_byok_sdk_version_unqualified" if selected_version != "2.0.1"
                  else "copilot_byok_sdk_import_owner_unqualified")
        with pytest.raises(copilot.CopilotError, match=f"^{reason}$"):
            copilot.require_supported_byok_sdk()

    worker_root = tmp_path / "worker-root"
    worker_site = worker_root / "Lib" / "site-packages"
    worker_site.mkdir(parents=True)
    standard_zip = worker_root / f"python{sys.version_info.major}{sys.version_info.minor}.zip"
    denied = {"unreadable-worker-root": worker_root, "unreadable-selected-site": worker_site}.get(layout)
    real_scandir = os.scandir
    scanned, drive_queries = [], []

    def drive_type(anchor):
        drive_queries.append(anchor)
        return 4 if layout == "mapped-drive" else 3

    @contextmanager
    def scandir(path):
        scanned.append(path)
        if denied is not None and Path(path) == denied:
            raise PermissionError("private worker path")
        if layout == "visible-candidate" and Path(path) == worker_site:
            # A visible import candidate can still be inaccessible to FileFinder.
            yield iter((SimpleNamespace(name="CoPiLoT"),))
            return
        with real_scandir(path) as entries:
            yield entries

    def selected_site(name):
        assert name in {"purelib", "platlib"}
        return str(worker_site)

    with monkeypatch.context() as scope:
        scope.setattr(sys, "path", [str(worker_root), str(standard_zip), str(worker_site)])
        scope.setattr(sys, "base_prefix", str(worker_root))
        scope.setattr(sysconfig, "get_path", selected_site)
        scope.setattr(os, "scandir", scandir)
        if os.name == "nt":
            scope.setattr(ctypes, "WinDLL", lambda *_args, **_kwargs: SimpleNamespace(GetDriveTypeW=drive_type))
        _probe_copilot_byok_sdk_import()
    status = "copilot_sdk_missing" if layout == "absent" else reason
    assert capsysbinary.readouterr() == (status.encode("ascii") + b"\n", b"")
    if os.name == "nt" and layout in {"absent", "mapped-drive"}:
        assert drive_queries == [worker_root.drive.upper() + "\\"]
    if layout == "mapped-drive":
        assert not scanned


def test_public_dispatch_to_receiving_retains_only_nonsecret_byok_binding(tmp_path, monkeypatch):
    from _sdk_copilot_support import simulate_byok_metadata_probe
    from process_supervision.process_runner import ProcessRunnerV1
    from test_sdk_copilot_dispatch import execute_offline, prepare

    monkeypatch.setattr(copilot, "require_supported_byok_sdk", lambda: None)
    monkeypatch.setattr(ProcessRunnerV1, "_probe_sdk_worker_import_metadata", simulate_byok_metadata_probe)
    operation = prepare(tmp_path, monkeypatch, authentication=byok_source())
    assert operation.selection.byok_base_url == ENDPOINT
    assert KEY not in repr(operation.selection.to_dict())
    sdk = FakeSdk()
    sdk.rpc.model.get_current = lambda **_: _profile(operation.request, "orche-byok", operation.request.model)
    _sdk, calls = execute_offline(operation, monkeypatch, sdk=sdk)
    result = operation.receive()
    assert len(calls) == 1
    assert result.terminal["status"] == "completed"
    assert result.terminal["sdkExecution"]["requestSha256"] == runtime.request_sha256(
        operation.request, operation.selection)
    assert KEY not in repr(result.terminal)
    assert not result.terminal["authorizing"]


def test_public_dispatch_rejects_later_private_endpoint_or_credential_drift(tmp_path, monkeypatch):
    from test_sdk_copilot_dispatch import prepare

    monkeypatch.setattr(copilot, "require_supported_byok_sdk", lambda: None)
    op = prepare(tmp_path, monkeypatch, authentication=byok_source())
    for name, changed in (
        ("COPILOT_BYOK_BASE_URL", "https://alternate.example.invalid/v1"),
        ("COPILOT_BYOK_API_KEY", "rotated-fixture-key"),
    ):
        original = op._environment[name]
        op._environment[name] = changed
        with pytest.raises(ValueError, match="E_COPILOT_SDK_AUTH_CONTEXT_CHANGED"):
            op._check_auth_context()
        op._environment[name] = original


def test_byok_sdk_client_logging_is_suppressed_and_key_not_returned_on_failure(
    tmp_path, monkeypatch, caplog,
):
    import logging
    from types import SimpleNamespace

    selected = replace(selection(tmp_path), auth_mode="copilot-byok-openai", byok_base_url=ENDPOINT)
    req = request()

    class Fault(FakeSdk):
        async def create_session(self, **options):
            logger.warning("invalid request %r", options)
            raise RuntimeError(KEY)

    logger = logging.getLogger("copilot.client")
    assert not logger.disabled
    monkeypatch.setattr(runtime, "assert_current_launch", lambda *_: None)
    monkeypatch.setattr(copilot, "_load_sdk", lambda: Fault())
    monkeypatch.setattr(copilot, "require_supported_byok_sdk", lambda: None)
    for name, value in byok_source().items():
        monkeypatch.setenv(name, value)

    async def authorize(*_):
        pass

    executor = copilot.create_copilot_adapter(req, SimpleNamespace(authorize=authorize, record=authorize), selected)
    result = asyncio.run(executor.execute(req))
    assert not logger.disabled  # Local suppression must not survive the operation.
    assert result.status == "incomplete" and result.execution_error == "copilot_sdk_failed"
    assert KEY not in caplog.text and KEY not in repr(result.to_dict())

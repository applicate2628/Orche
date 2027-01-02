"""Stable admitted task ingress; real ledger, no native worker or SDK."""
import asyncio
import json
import os
from dataclasses import replace
from functools import partial
from pathlib import Path
from secrets import token_urlsafe
from types import SimpleNamespace
from threading import Event
import time

import pytest

from _sdk_copilot_support import simulate_byok_metadata_probe, simulate_worker_process
from process_supervision import sdk_worker
from process_supervision.process_runner import ProcessRunnerV1
from sdk_execution import coordinator, copilot, receiving, runtime
from sdk_execution.contracts import json_text
from sdk_execution.worker import encode_frame, request_binding
from test_sdk_copilot_byok import ENDPOINT, _profile, byok_source
from test_sdk_coordinator import FakeModel, FakeSdk, FakeTool
from test_sdk_copilot_dispatch import prepare as prepare_consultant
from test_sdk_copilot_worker_dispatch import native, prepare


# Separate upstream Host grants, not an editor-side profile registry. Both
# synthetic profiles use the same provider endpoint and worker model.
_PROFILES = ("fixture-profile-north", "fixture-profile-south")


def _case(tmp_path, monkeypatch, *, denied=False, profile=None, fixture_credential=None,
          executor_factory=runtime.SdkReviewExecutor, actual_metadata_probe=False):
    if profile is None:
        prepared = prepare(tmp_path, monkeypatch)
    else:
        monkeypatch.setattr(copilot, "require_supported_byok_sdk", lambda: None)
        if not actual_metadata_probe:
            monkeypatch.setattr(ProcessRunnerV1, "_probe_sdk_worker_import_metadata", simulate_byok_metadata_probe)
        if fixture_credential is None:
            fixture_credential = token_urlsafe(24)
        prepared = prepare_consultant(
            tmp_path, monkeypatch,
            authentication=byok_source(COPILOT_BYOK_API_KEY=fixture_credential),
        )
    request = replace(
        prepared.request, external_dispatch_id="admitted-dispatch",
        external_evidence_run_id="admitted-evidence",
        account_binding=profile if profile is not None else prepared.request.account_binding,
    )
    sdk = native()
    if profile is not None:
        sdk.rpc.model.get_current = lambda **_: _profile(request, "orche-byok", request.model)
    sdk.content = json_text(dict(
        run_id=request.external_evidence_run_id, artifact_id=request.artifact_id,
        role=request.role, content="Admitted task fixture.",
    ))
    monkeypatch.setattr(copilot, "_load_sdk", lambda: sdk)
    calls = []
    current = [request]

    def resolve(identifier):
        assert identifier == "approved-task"
        if current[0] is None:
            raise ValueError("fixture request not admitted")
        return current[0]

    def require_current(candidate, effect):
        assert candidate == current[0]
        if denied or candidate.account_binding != request.account_binding:
            raise ValueError("fixture authority revoked or profile not granted")
        if profile is not None:
            prepared._check_auth_context()

    def require_tool(candidate, name, args):
        raise ValueError("fixture does not grant file effects")

    def executor(process, *, expected_launch_sha256=None):
        monkeypatch.setattr(process, "run", partial(simulate_worker_process, requests=calls))
        return executor_factory(
            request_id="approved-task",
            authority=SimpleNamespace(resolve=resolve, assert_current=require_current),
            selection=replace(prepared.selection, expected_launch_sha256=expected_launch_sha256),
            process_owner=process,
            source_environment=prepared._environment, artifact="ingress-result.json",
            deadline_monotonic=time.monotonic() + 120, cancellation_probe=lambda: False,
            started_at=prepared.started_at, authorize_tool=require_tool,
        )

    return executor, calls, sdk, Path(prepared.selection.work_item), current


def _initial_copilot_stdin_size(request, selection, *, allowed=False):
    wire_selection = selection.to_dict()
    assert wire_selection["expected_launch_sha256"] is None
    wire_selection["expected_launch_sha256"] = "a" * 64
    execute = encode_frame({"kind": "execute", "request": request.to_dict(),
                            "runtime_selection": wire_selection})
    cancel = encode_frame({"kind": "cancel", "run_id": request.run_id})
    first = encode_frame({
        "kind": "authority_response", "run_id": request.run_id,
        "request_sha256": request_binding(request), "sequence": 0,
        "effect": "copilot_start", "allowed": allowed,
    })
    return len(execute) + len(first) + len(cancel)


def _unqualified_byok_sdk():
    raise copilot.CopilotError("copilot_byok_sdk_version_unqualified")


def test_named_copilot_host_profile_is_the_only_private_launch_source(tmp_path, monkeypatch):
    monkeypatch.setattr(coordinator, "_load_agents_sdk",
                        lambda: pytest.fail("admitted task must not load another coordinator model"))
    from sdk_execution import dispatch

    credentials = tuple(token_urlsafe(24) for _ in _PROFILES)
    for idx, name in enumerate(_PROFILES):
        directory = tmp_path / name
        directory.mkdir()
        registry = directory / "providers.json"
        configured = {
            "providers": [dict(name=n, type="openai", wireApi="responses", baseUrl=ENDPOINT, apiKey=key)
                          for n, key in zip(_PROFILES, credentials)],
            "models": [dict(provider=n, id="selected-model", maxPromptTokens=272000)
                       for n in reversed(_PROFILES)],
        }
        registry.write_text(json_text(configured), encoding="utf-8")
        other_credential = credentials[1 - idx]
        drift = [False]
        factory_options = {}

        def compose(*, request_id, authority, selection, source_environment, **options):
            request = authority.resolve(request_id)
            other_source = {**source_environment, "COPILOT_BYOK_API_KEY": other_credential}
            original_current = authority.assert_current

            def current(candidate, effect):
                original_current(candidate, effect)
                if drift[0] and effect == "sdk_launch_admission":
                    configured["providers"][idx]["apiKey"] = other_credential
                    registry.write_text(json_text(configured), encoding="utf-8")

            authority.assert_current = current
            profile = copilot.prepare_copilot_host_profile(
                request_id, selection, authority=authority, expected_revision="fixture-r1",
                resolve_profile=partial(dispatch.resolve_copilot_registry_profile, path=registry,
                    request=captured, selection=selection, revision="fixture-r1", source_environment={}),
            )
            factory_options.update(model=object(), coordinator_binding=request.coordinator_binding,
                                   max_turns=1, copilot_profile=profile, **options)
            with pytest.raises(runtime.RuntimeBindingError, match="copilot_host_profile_legacy_overrides_forbidden"):
                coordinator.create_review_coordinator(source_environment=other_source, **factory_options)
            return profile, options

        build, calls, sdk, item, current_request = _case(directory, monkeypatch, profile=name, executor_factory=compose)
        ledger = item / "agent-runs.jsonl"

        with ProcessRunnerV1() as process:
            before = ledger.read_bytes() if ledger.exists() else None
            # Same Host revision, account and runtime, but the approved model
            # changed after the resolver captured the prior request.
            captured = current_request[0]
            current_request[0] = replace(captured, model="not-in-registry")
            with pytest.raises(copilot.CopilotError, match="copilot_host_profile_binding_mismatch"):
                build(process)
            assert (ledger.read_bytes() if ledger.exists() else None) == before
            assert not calls and "send" not in sdk.calls
            current_request[0] = captured
            profile, options = build(process)
            # A known missing dependency must not consume the admitted task.
            with monkeypatch.context() as patch:
                patch.setattr(ProcessRunnerV1, "_probe_sdk_worker_import_metadata",
                              lambda *_args, **_kwargs: b"copilot_sdk_missing\n")
                unavailable = runtime.SdkReviewExecutor(copilot_profile=profile, **options)
                with pytest.raises(copilot.CopilotError, match="^copilot_byok_sdk_version_unqualified$"):
                    asyncio.run(unavailable.dispatch_admitted_task("approved-task"))
            assert not calls and "send" not in sdk.calls
            assert (ledger.read_bytes() if ledger.exists() else None) == before
            original = registry.read_bytes()
            drift[0] = True
            with pytest.raises(copilot.CopilotError, match="copilot_host_profile_changed"):
                stale = runtime.SdkReviewExecutor(copilot_profile=profile, **options)
                asyncio.run(stale.dispatch_admitted_task("approved-task"))
            assert (ledger.read_bytes() if ledger.exists() else None) == before
            assert not calls and "send" not in sdk.calls
            drift[0] = False
            registry.write_bytes(original)

            if idx == 0:
                _, executor = coordinator.create_review_coordinator(**factory_options)
            else:
                executor = runtime.SdkReviewExecutor(copilot_profile=profile, **options)
            first = asyncio.run(executor.dispatch_admitted_task("approved-task"))
            assert first.status == "completed" and not first.authorizing
            assert sdk.options["enable_config_discovery"] is False
            selected, = sdk.options["inference"]["providers"]
            expected_private_source = selected["api_key"] == credentials[idx]
            assert expected_private_source
            assert selected["base_url"] == ENDPOINT
            assert executor.terminal["sdkExecution"]["accountBinding"] == name
            assert asyncio.run(executor.read_admitted_task_result("approved-task")).content == "Admitted task fixture."
            assert all(c.encode() not in ledger.read_bytes() for c in credentials)
            committed = ledger.read_bytes()
            # Reading a received status does not require a launchable SDK.
            monkeypatch.setattr(copilot, "require_supported_byok_sdk", _unqualified_byok_sdk)
            fresh = runtime.SdkReviewExecutor(copilot_profile=profile, **options)
            assert asyncio.run(fresh.dispatch_admitted_task("approved-task")) == first
            assert asyncio.run(executor.read_admitted_task_result("approved-task")) == executor.execution_result.task
            assert ledger.read_bytes() == committed
            assert len(calls) == sdk.calls.count("send") == 1


@pytest.mark.parametrize("drift", [
    "revision", "effective-path", "during-preflight", "during-runtime-preflight", "byok-sdk",
])
def test_named_profile_drift_before_coordinator_model_has_no_effect(tmp_path, monkeypatch, drift):
    fake_agents = FakeSdk()
    fake_agents.before_tool = lambda: pytest.fail("profile drift reached the execution tool")
    monkeypatch.setattr(coordinator, "_load_agents_sdk", lambda: (fake_agents, FakeTool))
    name = _PROFILES[0]
    observed_drift = []

    def compose(*, request_id, authority, selection, source_environment, **options):
        current = authority.resolve(request_id)
        configured = [copilot.CopilotHostProfileRecord(name, "fixture-r1", selection, source_environment)]
        profile = copilot.prepare_copilot_host_profile(
            request_id, selection, authority=authority, expected_revision="fixture-r1",
            resolve_profile=lambda binding: configured[0] if binding == name else None,
        )

        def drift_profile():
            if drift == "byok-sdk":
                monkeypatch.setattr(copilot, "require_supported_byok_sdk", _unqualified_byok_sdk)
                observed_drift.append(drift)
                return
            revision = "fixture-r1" if drift == "effective-path" else "fixture-r2"
            source = (
                {**source_environment, "PATH": str(tmp_path)} if drift == "effective-path" else source_environment
            )
            configured[0] = copilot.CopilotHostProfileRecord(name, revision, selection, source)
            observed_drift.append(drift)

        if drift == "during-preflight":
            original_target = receiving.review_artifact_target

            def target_then_drift(*args, **kwargs):
                target = original_target(*args, **kwargs)
                if fake_agents.calls and not observed_drift:
                    drift_profile()
                return target

            monkeypatch.setattr(receiving, "review_artifact_target", target_then_drift)
            executor = runtime.SdkReviewExecutor(copilot_profile=profile, **options)
            # The direct constructor must derive the same prepared binding from
            # this concrete executor, not silently use the raw Host callback.
            instance = coordinator.AgentsCoordinator(
                model=FakeModel(), coordinator_binding=current.coordinator_binding,
                authority=authority, executor=executor, max_turns=1,
            )
            return instance, executor
        if drift == "during-runtime-preflight":
            verify_runtime = runtime._verify_runtime

            def verify_then_drift(selected):
                verify_runtime(selected)
                assert fake_agents.calls and fake_agents.model_calls == 0
                drift_profile()

            monkeypatch.setattr(runtime, "_verify_runtime", verify_then_drift)
        else:
            fake_agents.before_model = drift_profile
        return coordinator.create_review_coordinator(
            model=FakeModel(), coordinator_binding=current.coordinator_binding,
            max_turns=1, copilot_profile=profile, **options,
        )

    build, process_calls, native_sdk, item, _ = _case(
        tmp_path, monkeypatch, profile=name, executor_factory=compose,
    )
    ledger = item / "agent-runs.jsonl"
    with ProcessRunnerV1() as process:
        instance, _ = build(process)
        before = ledger.read_bytes() if ledger.exists() else None
        reason = {
            "effective-path": "copilot_host_profile_changed",
            "byok-sdk": "copilot_byok_sdk_version_unqualified",
        }.get(drift, "copilot_host_profile_binding_mismatch")
        with pytest.raises(copilot.CopilotError, match=f"^{reason}$"):
            asyncio.run(instance.run("approved-task"))
    assert observed_drift == [drift]
    assert len(fake_agents.calls) == 1
    assert fake_agents.model_calls == 0
    assert not process_calls and "send" not in native_sdk.calls
    assert (ledger.read_bytes() if ledger.exists() else None) == before



@pytest.mark.skipif(os.name != "nt", reason="the installed SDK worker is Windows-only")
@pytest.mark.parametrize("location", ["user-site", "pythonpath", "worker-site"])
def test_copilot_byok_preflight_uses_only_the_fixed_worker_import_scope(tmp_path, monkeypatch, location):
    import sys
    import sysconfig
    import venv

    check_caller = copilot.require_supported_byok_sdk
    fake_agents = FakeSdk()
    monkeypatch.setattr(coordinator, "_load_agents_sdk", lambda: (fake_agents, FakeTool))
    name = _PROFILES[0]

    def compose(*, request_id, authority, selection, source_environment, **options):
        current = authority.resolve(request_id)
        system = {key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ}
        record = copilot.CopilotHostProfileRecord(name, "fixture-r1", selection, system | source_environment)
        profile = copilot.prepare_copilot_host_profile(
            request_id, selection, authority=authority, expected_revision="fixture-r1",
            resolve_profile=lambda binding: record if binding == name else None,
        )
        return coordinator.create_review_coordinator(
            model=FakeModel(), coordinator_binding=current.coordinator_binding,
            max_turns=1, copilot_profile=profile, **options,
        )

    build, calls, fake_copilot, item, _ = _case(
        tmp_path, monkeypatch, profile=name, executor_factory=compose, actual_metadata_probe=True,
    )
    builder = venv.EnvBuilder(with_pip=False)
    worker = builder.ensure_directories(str(tmp_path / "worker-python"))
    builder.create_configuration(worker)
    builder.setup_python(worker)
    monkeypatch.setattr(sys, "executable", worker.env_exe)
    if location == "user-site":
        base = tmp_path / "caller-user-base"
        monkeypatch.setenv("PYTHONUSERBASE", str(base))
        package_root = Path(sysconfig.get_path("purelib", sysconfig.get_preferred_scheme("user"),
                                              vars={"userbase": str(base)}))
    elif location == "pythonpath":
        package_root = tmp_path / "caller-pythonpath"
        monkeypatch.setenv("PYTHONPATH", str(package_root))
    else:
        package_root = Path(sysconfig.get_path("purelib", "venv",
                                              vars={"base": worker.env_dir, "platbase": worker.env_dir}))

    def fake_distribution(root, version):
        package = root / "copilot"
        metadata = root / f"microsoft_copilot_sdk-{version}.dist-info"
        package.mkdir(parents=True, exist_ok=True)
        metadata.mkdir()
        (package / "__init__.py").write_text("raise AssertionError('probe must not import vendor')\n",
                                             encoding="utf-8")
        (metadata / "METADATA").write_text(f"Name: microsoft-copilot-sdk\nVersion: {version}\n",
                                           encoding="utf-8")
        (metadata / "RECORD").write_text("copilot/__init__.py,,\n", encoding="utf-8")

    fake_distribution(package_root, "2.0.1")
    monkeypatch.setattr(copilot, "require_supported_byok_sdk", check_caller)
    if location != "worker-site":
        monkeypatch.syspath_prepend(str(package_root))
        check_caller()  # The previous Host check really accepts this synthetic installation.
        fake_agents.before_tool = lambda: pytest.fail("ambient SDK reached the model and execution tool")
    else:
        shadow = tmp_path / "caller-shadow"
        fake_distribution(shadow, "1.0.0")
        monkeypatch.syspath_prepend(str(shadow))
        with pytest.raises(copilot.CopilotError, match="^copilot_byok_sdk_version_unqualified$"):
            check_caller()
        # Only the in-process worker simulator lacks the real worker's sys.path.
        fake_agents.before_tool = lambda: monkeypatch.setattr(copilot, "require_supported_byok_sdk", lambda: None)

    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes() if ledger.exists() else None

    from subprocess import CREATE_NO_WINDOW
    from process_supervision.process_runner import _WindowsKernelV1

    api = _WindowsKernelV1()
    create = api.k32.CreateProcessW
    observed_creates = []

    def create_quietly(*args):
        # Refuse before the native call if the probe could open a console.
        assert args[5] & CREATE_NO_WINDOW, "SDK metadata probe must use CREATE_NO_WINDOW"
        observed_creates.append(1)
        return create(*args)

    monkeypatch.setattr(api.k32, "CreateProcessW", create_quietly)
    with ProcessRunnerV1(windows_api=api) as process:
        instance, executor = build(process)
        if location != "worker-site":
            with pytest.raises(copilot.CopilotError, match="^copilot_byok_sdk_version_unqualified$"):
                asyncio.run(instance.run("approved-task"))
            with pytest.raises(copilot.CopilotError, match="^copilot_byok_sdk_version_unqualified$"):
                asyncio.run(executor.dispatch_admitted_task("approved-task"))
        else:
            asyncio.run(instance.run("approved-task"))

    assert len(observed_creates) == 2
    if location != "worker-site":
        assert fake_agents.model_calls == 0 and not calls and "send" not in fake_copilot.calls
        assert (ledger.read_bytes() if ledger.exists() else None) == before
    else:
        assert fake_agents.model_calls == len(calls) == fake_copilot.calls.count("send") == 1



@pytest.mark.parametrize("denial", ["effect", "session", "worker input limit"])
def test_copilot_refuses_stale_or_denied_model_before_any_metadata_probe(tmp_path, monkeypatch, denial):
    from test_sdk_coordinator import FakeSession

    agents = FakeSdk()
    session = FakeSession()
    denied = False
    probes = []
    monkeypatch.setattr(coordinator, "_load_agents_sdk", lambda: (agents, FakeTool))
    name = _PROFILES[0]

    def change_before_model():
        nonlocal denied
        denied = denial == "effect"
        if denial == "session":
            session.session_id = "different-conversation"

    agents.before_model = change_before_model

    def compose(*, request_id, authority, selection, source_environment, **options):
        request = authority.resolve(request_id)
        allowed = authority.assert_current

        def current(candidate, effect):
            if denied and effect == "coordinator_model":
                raise PermissionError("fixture model effect not granted")
            allowed(candidate, effect)

        authority.assert_current = current
        record = copilot.CopilotHostProfileRecord(name, "fixture-r1", selection, source_environment)
        profile = copilot.prepare_copilot_host_profile(
            request_id, selection, authority=authority, expected_revision="fixture-r1",
            resolve_profile=lambda binding: record if binding == name else None,
        )
        return coordinator.create_review_coordinator(
            model=FakeModel(), coordinator_binding=request.coordinator_binding,
            max_turns=1, copilot_profile=profile, session=session, **options,
        )

    build, calls, native_sdk, item, current = _case(
        tmp_path, monkeypatch, profile=name, executor_factory=compose,
    )
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes() if ledger.exists() else None
    error, reason = {
        "effect": (PermissionError, "fixture model effect not granted"),
        "session": (coordinator.CoordinatorBindingError, "selected session identity changed"),
        "worker input limit": (runtime.RuntimeBindingError, "^sdk_worker_input_too_large$"),
    }[denial]
    if denial == "worker input limit":
        current[0] = replace(current[0], prompt=current[0].prompt + "\nCafé")

    def probe(**_):
        probes.append(True)
        if denial == "worker input limit":
            pytest.fail("oversized worker input reached the metadata probe")
        return b"ready\n"

    with ProcessRunnerV1() as process:
        instance, executor = build(process)
        if denial == "worker input limit":
            # Refuse before the probe when even an allowed first reply cannot fit.
            limit = _initial_copilot_stdin_size(current[0], executor._selection, allowed=True) - 1
            monkeypatch.setattr(sdk_worker, "MAX_STDIN_BYTES", limit)
        monkeypatch.setattr(process, "_probe_sdk_worker_import_metadata", probe)
        with pytest.raises(error, match=reason):
            asyncio.run(instance.run("approved-task"))

    assert not probes, "refused model call reached the local metadata process boundary"
    assert agents.model_calls == 0 and not calls and "send" not in native_sdk.calls
    assert (ledger.read_bytes() if ledger.exists() else None) == before

@pytest.mark.parametrize("interruption", ["cancel", "revoke"])
def test_copilot_model_probe_yields_and_drains_before_authorizing(tmp_path, monkeypatch, interruption):
    import threading

    fake_agents = FakeSdk()
    fake_agents.before_tool = lambda: pytest.fail("cancelled or stale probe reached the model or tool")
    monkeypatch.setattr(coordinator, "_load_agents_sdk", lambda: (fake_agents, FakeTool))
    name = _PROFILES[0]
    revoked = False

    def compose(*, request_id, authority, selection, source_environment, **options):
        request = authority.resolve(request_id)
        original = authority.assert_current

        def current(candidate, effect):
            if revoked:
                raise PermissionError("fixture profile grant revoked")
            original(candidate, effect)

        authority.assert_current = current
        record = copilot.CopilotHostProfileRecord(name, "fixture-r1", selection, source_environment)
        profile = copilot.prepare_copilot_host_profile(
            request_id, selection, authority=authority, expected_revision="fixture-r1",
            resolve_profile=lambda binding: record if binding == name else None,
        )
        return coordinator.create_review_coordinator(
            model=FakeModel(), coordinator_binding=request.coordinator_binding,
            max_turns=1, copilot_profile=profile, **options,
        )

    build, calls, native_sdk, item, _ = _case(
        tmp_path, monkeypatch, profile=name, executor_factory=compose,
    )
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes() if ledger.exists() else None

    async def wait_for_probe(process, instance):
        nonlocal revoked
        loop = asyncio.get_running_loop()
        loop_thread = threading.get_ident()
        entered, stopping = asyncio.Event(), asyncio.Event()
        release = threading.Event()

        def probe(*, cancellation_probe, **_):
            loop.call_soon_threadsafe(entered.set)
            assert threading.get_ident() != loop_thread, "metadata OS wait runs on the caller event loop"
            while not release.wait(0.01):
                if cancellation_probe():
                    loop.call_soon_threadsafe(stopping.set)
                    assert release.wait(4), "cancelled probe was not drained"
            # An already confirmed readiness result does not authorize a model
            # when the caller or the Host grant changed while checking it.
            return b"ready\n"

        monkeypatch.setattr(process, "_probe_sdk_worker_import_metadata", probe)
        task = asyncio.create_task(instance.run("approved-task"))
        try:
            await asyncio.wait_for(entered.wait(), 4)
            if task.done():
                await task  # Report the actual synchronous-call assertion on RED.
            assert fake_agents.model_calls == 0
            if interruption == "cancel":
                task.cancel()
                await asyncio.wait_for(stopping.wait(), 4)
                task.cancel()
                await asyncio.sleep(0)
                assert not task.done(), "model preflight detached its still-running probe"
                with pytest.raises(asyncio.CancelledError):
                    release.set()
                    await task
            else:
                revoked = True
                release.set()
                with pytest.raises(PermissionError, match="fixture profile grant revoked"):
                    await task
        finally:
            release.set()
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    with ProcessRunnerV1() as process:
        instance, _ = build(process)
        asyncio.run(wait_for_probe(process, instance))
    assert fake_agents.model_calls == 0 and not calls and "send" not in native_sdk.calls
    assert (ledger.read_bytes() if ledger.exists() else None) == before


@pytest.mark.skipif(os.name != "nt", reason="the SDK metadata probe is Windows-only")
def test_copilot_byok_refuses_compatible_but_nonquiet_cached_job_owner(tmp_path, monkeypatch):
    from process_supervision import process_runner as processes

    class CachedJobOwner:
        @classmethod
        def launch(cls, *, executable, argv, cwd, environment, create_gate, before_resume,
                   coordinator, api, job_memory_limit_bytes):
            pytest.fail("a metadata probe must not fall back to a potentially visible launch")

    monkeypatch.setattr(processes._WINDOWS_JOB, "WindowsJobOwnerV1", CachedJobOwner)
    build, calls, native_sdk, item, _ = _case(
        tmp_path, monkeypatch, profile=_PROFILES[0], actual_metadata_probe=True,
    )
    ledger = item / "agent-runs.jsonl"
    before = ledger.read_bytes() if ledger.exists() else None
    with ProcessRunnerV1() as process:
        executor = build(process)
        with pytest.raises(copilot.CopilotError, match="^copilot_byok_sdk_quiet_probe_unavailable$"):
            asyncio.run(executor.dispatch_admitted_task("approved-task"))
    assert not calls and "send" not in native_sdk.calls
    assert (ledger.read_bytes() if ledger.exists() else None) == before

@pytest.mark.parametrize("boundary", [
    "factory-revoked", "legacy-executor", "other-profile", "implicit-named-subclass",
])
def test_named_coordinator_refuses_unbound_preflight_or_executor(tmp_path, monkeypatch, boundary):
    name = _PROFILES[0]

    def compose(*, request_id, authority, selection, source_environment, **options):
        request = authority.resolve(request_id)
        record = copilot.CopilotHostProfileRecord(name, "fixture-r1", selection, source_environment)
        profile = copilot.prepare_copilot_host_profile(
            request_id, selection, authority=authority, expected_revision="fixture-r1",
            resolve_profile=lambda binding: record if binding == name else None,
        )
        model = FakeModel()
        if boundary == "factory-revoked":
            original_current = authority.assert_current

            def require_current(candidate, effect):
                original_current(candidate, effect)
                if effect == "sdk_prepare":
                    raise PermissionError("fixture SDK preparation revoked")

            authority.assert_current = require_current
            monkeypatch.setattr(receiving, "review_artifact_target", lambda *_a, **_kw: pytest.fail(
                "revoked factory inspected private artifact state",
            ))
            with pytest.raises(PermissionError, match="^fixture SDK preparation revoked$"):
                coordinator.create_review_coordinator(
                    model=model, coordinator_binding=request.coordinator_binding,
                    max_turns=1, copilot_profile=profile, **options,
                )
            return
        supplied_profile = {"copilot_profile": profile}
        if boundary == "legacy-executor":
            executor = runtime.SdkReviewExecutor(
                request_id=request_id, authority=authority, selection=selection,
                source_environment=source_environment, **options,
            )
        elif boundary == "other-profile":
            # Even equivalent fields do not establish the same prepared owner.
            executor = runtime.SdkReviewExecutor(copilot_profile=replace(profile), **options)
        else:
            class NoncanonicalExecutor(runtime.SdkReviewExecutor):
                pass

            executor = NoncanonicalExecutor(copilot_profile=profile, **options)
            supplied_profile = {}
        with pytest.raises(coordinator.CoordinatorBindingError, match="owned by the exact executor"):
            coordinator.AgentsCoordinator(
                model=model, coordinator_binding=request.coordinator_binding, authority=authority,
                executor=executor, max_turns=1, **supplied_profile,
            )

    build, process_calls, native_sdk, item, _ = _case(
        tmp_path, monkeypatch, profile=name, executor_factory=compose,
    )
    with ProcessRunnerV1() as process:
        build(process)
    assert not process_calls and "send" not in native_sdk.calls
    assert not (item / "agent-runs.jsonl").exists()


@pytest.mark.parametrize("ledger_state", ["absent", "unrelated", "matching"])
def test_revoked_receipt_authority_prevents_private_readback(tmp_path, monkeypatch, ledger_state):
    revoked = False

    def compose(*, authority, artifact, **options):
        current = authority.assert_current

        def require_current(request, effect):
            current(request, effect)
            if revoked and effect == "executor_result":
                raise PermissionError("fixture receipt access revoked")

        authority.assert_current = require_current
        if authority.resolve("approved-task").external_dispatch_id == "fresh-dispatch":
            artifact = "fresh-result.json"
        return runtime.SdkReviewExecutor(authority=authority, artifact=artifact, **options)

    build, calls, sdk, item, current = _case(tmp_path, monkeypatch, executor_factory=compose)
    ledger = item / "agent-runs.jsonl"
    existing_receipt = ledger_state != "absent"
    read_count = 0
    original_events = runtime._events

    def observe_private_reader(selection):
        nonlocal read_count
        read_count += 1
        return original_events(selection)

    with ProcessRunnerV1() as process:
        executor = build(process)
        if existing_receipt:
            first = asyncio.run(executor.dispatch_admitted_task("approved-task"))
            assert first.status == "completed"
        if ledger_state == "unrelated":
            current[0] = replace(
                current[0], external_dispatch_id="fresh-dispatch",
                external_evidence_run_id="fresh-evidence", artifact_id="fresh-artifact",
            )
            executor = build(process)
        before = ledger.read_bytes() if ledger.exists() else None
        assert (before is not None) == existing_receipt
        monkeypatch.setattr(runtime, "_events", observe_private_reader)
        revoked = True
        with pytest.raises(PermissionError, match="^fixture receipt access revoked$"):
            asyncio.run(executor.dispatch_admitted_task("approved-task"))
    assert len(calls) == sdk.calls.count("send") == int(existing_receipt)
    assert read_count == 0
    assert (ledger.read_bytes() if ledger.exists() else None) == before


@pytest.mark.parametrize("profile", (None, *_PROFILES))
def test_admitted_task_reloads_same_receipt_without_second_dispatch(tmp_path, monkeypatch, profile):
    fixture_credential = token_urlsafe(24) if profile is not None else None
    build, calls, sdk, item, current = _case(
        tmp_path, monkeypatch, profile=profile, fixture_credential=fixture_credential,
    )
    with ProcessRunnerV1() as process:
        executor = build(process)
        first = asyncio.run(executor.dispatch_admitted_task("approved-task"))
        assert first.status == "completed"
        assert first.evidence_run_id == "admitted-evidence"
        assert first.authorizing is False
        before = (item / "agent-runs.jsonl").read_bytes()
        assert asyncio.run(executor.dispatch_admitted_task("approved-task")) == first
    with ProcessRunnerV1() as replacement:
        assert asyncio.run(build(replacement).dispatch_admitted_task("approved-task")) == first
    if profile is not None:
        assert executor.terminal["sdkExecution"]["accountBinding"] == profile
        assert sdk.options["inference"]["models"] == [
            {"id": "selected-model", "provider": "orche-byok"}
        ]
        selected = sdk.options["inference"]["providers"][0]
        assert (selected["base_url"], selected["wire_api"]) == (ENDPOINT, "responses")
        if selected["api_key"] != fixture_credential:
            pytest.fail("Synthetic profile selected a different private credential.", pytrace=False)
        other = next(name for name in _PROFILES if name != profile)
        current[0] = replace(current[0], account_binding=other)
        with ProcessRunnerV1() as replacement, pytest.raises(
            ValueError, match="^fixture authority revoked or profile not granted$",
        ):
            asyncio.run(build(replacement).dispatch_admitted_task("approved-task"))
    assert (item / "agent-runs.jsonl").read_bytes() == before
    assert len(calls) == sdk.calls.count("send") == 1


def test_replacement_refuses_missing_or_malformed_task_status(tmp_path, monkeypatch):
    build, calls, sdk, item, _ = _case(tmp_path, monkeypatch)
    with ProcessRunnerV1() as process:
        first = asyncio.run(build(process).dispatch_admitted_task("approved-task"))
    assert first.status == "completed"
    ledger = item / "agent-runs.jsonl"
    original = ledger.read_bytes()
    launch, terminal = (json.loads(line) for line in original.splitlines())
    del terminal["status"]
    with ProcessRunnerV1() as replacement:
        executor = build(replacement)
        for invalid in (terminal, {**terminal, "status": []}):
            changed = ("\n".join(map(json_text, (launch, invalid))) + "\n").encode("utf-8")
            ledger.write_bytes(changed)
            with pytest.raises(runtime.RuntimeBindingError, match="^admitted_task_receipt_binding_changed$"):
                asyncio.run(executor.dispatch_admitted_task("approved-task"))
            assert ledger.read_bytes() == changed
        ledger.write_bytes(original)
        assert asyncio.run(executor.dispatch_admitted_task("approved-task")) == first
    assert len(calls) == sdk.calls.count("send") == 1


@pytest.mark.parametrize("change, receiving_loss", [
    ("launch", None), ("terminal", None), ("missing-terminal", None),
    ("terminal", "reply"), ("terminal", "readback"), ("terminal", "cleanup"),
    ("terminal", "preworker"), ("terminal", "unknown"),
])
def test_live_status_replay_requires_original_attempt(tmp_path, monkeypatch, change, receiving_loss):
    build, calls, sdk, item, _ = _case(tmp_path, monkeypatch)
    if change == "missing-terminal":
        sdk.failure = "send"
    with ProcessRunnerV1() as process:
        executor = build(process)
        dispatch = partial(executor.dispatch_admitted_task, "approved-task")
        if receiving_loss is None:
            first = asyncio.run(dispatch())
            assert first.status == ("blocked" if sdk.failure else "completed")
        else:
            def lose_readback(*args, **kwargs):
                raise RuntimeError("fixture receiving reply lost")

            receive = receiving.receive_runtime_run

            def lose_reply(*args, **kwargs):
                receive(*args, **kwargs)
                lose_readback()

            with monkeypatch.context() as patch:
                if receiving_loss == "preworker":
                    original_check = runtime.assert_current_launch

                    def deny_worker(request, selection, effect, *args, **kwargs):
                        if effect == "parent_worker_start":
                            raise runtime.RuntimeBindingError("fixture_preworker_denial")
                        return original_check(request, selection, effect, *args, **kwargs)

                    patch.setattr(runtime, "assert_current_launch", deny_worker)
                    patch.setattr(runtime._owner(), "read_back_external_terminal", lose_readback)
                elif receiving_loss == "unknown":
                    read_launch = receiving._read_receiving_launch

                    def lose_placement_check(*args, **options):
                        result = read_launch(*args, **options)
                        writer, validator = result[:2]
                        target = validator.load_lifecycle_owner().LifecycleWriteTarget
                        observe = target._observe_qualified_placement

                        def unavailable(self, record, original):
                            if self.path == item / "agent-runs.jsonl":
                                lose_readback()
                            return observe(self, record, original)

                        patch.setattr(target, "_observe_qualified_placement", unavailable)
                        patch.setattr(writer, "load_validator", lambda: validator)
                        return result

                    patch.setattr(receiving, "_read_receiving_launch", lose_placement_check)
                elif receiving_loss == "cleanup":
                    unlink = Path.unlink

                    def fail_after_unlock(path, *args, **kwargs):
                        unlink(path, *args, **kwargs)
                        if path == item / "agent-runs.jsonl.lock":
                            rows = (item / "agent-runs.jsonl").read_bytes().splitlines()
                            if rows and json.loads(rows[-1])["eventKind"] == "terminal":
                                lose_readback()

                    patch.setattr(Path, "unlink", fail_after_unlock)
                elif receiving_loss == "readback":
                    patch.setattr(receiving._provider_owner(), "read_back_external_terminal", lose_readback)
                else:
                    patch.setattr(receiving, "receive_runtime_run", lose_reply)
                with pytest.raises(RuntimeError, match="fixture receiving reply lost"):
                    asyncio.run(dispatch())
            assert executor.execution_result is None
            status = "blocked" if receiving_loss == "preworker" else "completed"
            first = runtime.AdmittedTaskStatus(status, "admitted-dispatch", "admitted-evidence")
        ledger = item / "agent-runs.jsonl"
        original = ledger.read_bytes()
        launch, terminal = (json.loads(line) for line in original.splitlines())
        # Keep the same request commitment and both run IDs. Each changed
        # ledger is independently valid but no longer the received attempt.
        if change == "launch":
            launch["startedAt"] = launch["updatedAt"] = "2025-01-01T00:00:00Z"
        elif change == "terminal":
            terminal["evidence"][0]["ref"] = "different task evidence"
        rows = [launch] if change == "missing-terminal" else [launch, terminal]
        changed = ("\n".join(map(json_text, rows)) + "\n").encode("utf-8")
        ledger.write_bytes(changed)
        runtime._events(executor._selection)
        with pytest.raises(runtime.RuntimeBindingError, match="^admitted_task_receipt_binding_changed$"):
            asyncio.run(executor.dispatch_admitted_task("approved-task"))
        assert ledger.read_bytes() == changed
        ledger.write_bytes(original)
        assert asyncio.run(executor.dispatch_admitted_task("approved-task")) == first
    assert len(calls) == sdk.calls.count("send") == (0 if receiving_loss == "preworker" else 1)


def test_live_prompt_only_result_requires_current_owner_and_unchanged_receipt(tmp_path, monkeypatch):
    build, calls, sdk, item, current = _case(tmp_path, monkeypatch, profile=_PROFILES[0])
    with ProcessRunnerV1() as process:
        executor = build(process)
        with pytest.raises(runtime.RuntimeBindingError, match="admitted_task_result_unavailable"):
            asyncio.run(executor.read_admitted_task_result("approved-task"))
        assert not calls and "send" not in sdk.calls
        first = asyncio.run(executor.dispatch_admitted_task("approved-task"))
        assert first.status == "completed"
        ledger = item / "agent-runs.jsonl"
        before = ledger.read_bytes()
        read = executor.read_admitted_task_result
        with monkeypatch.context() as patch:
            patch.setattr(runtime, "_events", lambda *_: pytest.fail("unauthorized ledger read"))
            with pytest.raises(runtime.RuntimeBindingError, match="unbound_admitted_task_identity"):
                asyncio.run(read("another-task"))
            with pytest.raises(runtime.RuntimeBindingError, match="admitted_task_result_unavailable"):
                asyncio.run(build(process).read_admitted_task_result("approved-task"))
            original = current[0]
            current[0] = replace(original, coordinator_binding="other-host")
            with pytest.raises(runtime.RuntimeBindingError, match="admitted_request_changed"):
                asyncio.run(read("approved-task"))
            current[0] = original
            patch.setattr(executor, "_external_cancel", lambda: True)
            with pytest.raises(asyncio.CancelledError):
                asyncio.run(read("approved-task"))
        with monkeypatch.context() as patch:
            patch.setattr(executor, "_selection", replace(executor._selection, work_item=str(tmp_path / item.name)))
            patch.setattr(runtime, "_events", lambda *_: pytest.fail("wrong work-item root"))
            with pytest.raises(runtime.RuntimeBindingError, match="admitted_task_result_unavailable"):
                asyncio.run(read("approved-task"))
        events = runtime._events

        def lose_owner_during_read(selection, **options):
            snapshot = events(selection, **options)
            current[0] = replace(original, coordinator_binding="other-host")
            return snapshot

        with monkeypatch.context() as patch:
            patch.setattr(runtime, "_events", lose_owner_during_read)
            with pytest.raises(runtime.RuntimeBindingError, match="admitted_request_changed"):
                asyncio.run(read("approved-task"))
        current[0] = original
        artifact = item / executor.terminal["artifact"]
        rows = [json.loads(line) for line in before.splitlines()]
        idx, = (i for i, row in enumerate(rows) if row["runId"] == first.evidence_run_id)
        received = rows[idx]
        _, validator, _ = runtime._ledger(executor._selection)
        lifecycle = validator.load_lifecycle_owner()
        capture = lifecycle._capture_file_snapshot
        path_open = Path.open

        def observe_capture(path, *args, **kwargs):
            if path == artifact:
                pytest.fail("artifact capture preceded exact task receipt qualification")
            return capture(path, *args, **kwargs)

        def observe_open(path, *args, **kwargs):
            if path == artifact:
                pytest.fail("artifact open preceded exact task receipt qualification")
            return path_open(path, *args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(lifecycle, "_capture_file_snapshot", observe_capture)
            patch.setattr(Path, "open", observe_open)
            for key, value in (("artifactRevision", "0" * 64),
                               ("artifactSizeBytes", received["artifactSizeBytes"] + 1_048_576)):
                rows[idx] = {**received, key: value}
                ledger.write_bytes(("\n".join(map(json_text, rows)) + "\n").encode("utf-8"))
                with monkeypatch.context() as receipt_patch:
                    # A caller's mutable terminal view is not a receiving witness.
                    receipt_patch.setitem(executor.terminal, key, value)
                    with pytest.raises(runtime.RuntimeBindingError, match="^admitted_task_receipt_binding_changed$"):
                        asyncio.run(read("approved-task"))
            rows[idx] = received
            for selected_id in (first.dispatch_id, first.evidence_run_id):
                selected_row, = (row for row in rows if row["runId"] == selected_id)
                alias_id = selected_id.upper()
                assert alias_id != selected_id and alias_id.casefold() == selected_id.casefold()
                alias = {**selected_row, "runId": alias_id}
                ledger.write_bytes(("\n".join(map(json_text, [*rows, alias])) + "\n").encode("utf-8"))
                with pytest.raises(runtime.RuntimeBindingError, match="^admitted_task_receipt_binding_changed$"):
                    asyncio.run(read("approved-task"))
        ledger.write_bytes(before)
        assert asyncio.run(read("approved-task")).content == "Admitted task fixture."
        artifact.write_bytes(artifact.read_bytes().replace(b"Admitted", b"Modified"))
        with pytest.raises(runtime.RuntimeBindingError, match="current_ledger_invalid"):
            asyncio.run(read("approved-task"))
        assert ledger.read_bytes() == before
        assert len(calls) == sdk.calls.count("send") == 1


@pytest.mark.parametrize("replay", [False, True])
def test_caller_cancel_during_status_check_stops_dispatch_or_reply(tmp_path, monkeypatch, replay):
    build, calls, sdk, item, _ = _case(tmp_path, monkeypatch)
    ledger = item / "agent-runs.jsonl"
    with ProcessRunnerV1() as process:
        if replay:
            asyncio.run(build(process).dispatch_admitted_task("approved-task"))
        before = ledger.read_bytes() if replay else None
        executor = build(process)
        current = executor._authority.assert_current
        replies = []

        def cancel_at_boundary(request, effect):
            current(request, effect)
            if effect == "executor_result" and (not replay or executor._bound_launch_sha256 is not None):
                asyncio.current_task().cancel()

        async def consume():
            # Code in the same task could act on a reply before the next await.
            replies.append(await executor.dispatch_admitted_task("approved-task"))

        with monkeypatch.context() as patch:
            patch.setattr(executor._authority, "assert_current", cancel_at_boundary)
            with pytest.raises(asyncio.CancelledError):
                asyncio.run(consume())
        assert not replies
        assert (ledger.read_bytes() if ledger.exists() else None) == before
        assert len(calls) == sdk.calls.count("send") == int(replay)
        assert asyncio.run(executor.dispatch_admitted_task("approved-task")).status == "completed"
        assert len(calls) == sdk.calls.count("send") == 1


def test_pending_caller_cancellation_does_not_consume_direct_execution(tmp_path, monkeypatch):
    build, calls, sdk, item, current = _case(tmp_path, monkeypatch)

    async def cancelled(executor):
        asyncio.current_task().cancel()
        await executor.execute(current[0])

    with ProcessRunnerV1() as process:
        executor = build(process)
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(cancelled(executor))
        assert not calls and "send" not in sdk.calls
        assert not (item / "agent-runs.jsonl").exists()
        assert asyncio.run(executor.execute(current[0])).status == "completed"
    assert len(calls) == sdk.calls.count("send") == 1


@pytest.mark.parametrize("direct", [False, True])
def test_admitted_task_caller_cancel_preserves_receipt_without_reply(tmp_path, monkeypatch, direct):
    build, calls, sdk, item, current = _case(tmp_path, monkeypatch)
    real_receive = receiving.receive_runtime_run
    release_receiving = Event()

    async def call_and_cancel(executor):
        loop = asyncio.get_running_loop()
        received = asyncio.Event()

        def receive_and_pause(*args, **kwargs):
            terminal = real_receive(*args, **kwargs)
            loop.call_soon_threadsafe(received.set)
            assert release_receiving.wait(15), "fixture did not release receiving"
            return terminal

        monkeypatch.setattr(receiving, "receive_runtime_run", receive_and_pause)
        operation = executor.execute(current[0]) if direct else executor.dispatch_admitted_task("approved-task")
        delivery = asyncio.create_task(operation)
        try:
            await asyncio.wait_for(received.wait(), 15)
            delivery.cancel("caller disconnected")
            await asyncio.sleep(0)
            delivery.cancel()
            await asyncio.sleep(0)
            assert not delivery.done()
        finally:
            release_receiving.set()
        with pytest.raises(asyncio.CancelledError) as caught:
            await asyncio.wait_for(delivery, 15)
        assert caught.value.args == ("caller disconnected",)
        assert executor.execution_result.status == "completed"

    with ProcessRunnerV1() as process:
        asyncio.run(call_and_cancel(build(process)))
    monkeypatch.setattr(receiving, "receive_runtime_run", real_receive)
    before = (item / "agent-runs.jsonl").read_bytes()
    with ProcessRunnerV1() as replacement:
        receipt = asyncio.run(build(replacement).dispatch_admitted_task("approved-task"))
    assert receipt == runtime.AdmittedTaskStatus(
        "completed", "admitted-dispatch", "admitted-evidence",
    )
    assert not receipt.authorizing
    assert (item / "agent-runs.jsonl").read_bytes() == before
    assert len(calls) == sdk.calls.count("send") == 1


def test_admitted_task_unsettled_launch_is_read_without_replaying_worker(tmp_path, monkeypatch):
    build, calls, sdk, item, _ = _case(tmp_path, monkeypatch)

    def interrupt_before_receiving(*args, **kwargs):
        raise RuntimeError("fixture receiving interrupted")

    monkeypatch.setattr(receiving, "receive_runtime_run", interrupt_before_receiving)
    with ProcessRunnerV1() as process, pytest.raises(RuntimeError, match="fixture receiving interrupted"):
        asyncio.run(build(process).dispatch_admitted_task("approved-task"))
    before = (item / "agent-runs.jsonl").read_bytes()
    with ProcessRunnerV1() as replacement:
        retry = asyncio.run(build(replacement).dispatch_admitted_task("approved-task"))
        assert retry == runtime.AdmittedTaskStatus("unsettled", "admitted-dispatch")
    assert (item / "agent-runs.jsonl").read_bytes() == before
    assert len(calls) == sdk.calls.count("send") == 1


def test_replacement_tracks_one_attempt_through_delayed_receiving(tmp_path, monkeypatch):
    build, calls, sdk, item, current = _case(tmp_path, monkeypatch)
    ledger = item / "agent-runs.jsonl"
    resume = None
    receive = receiving.receive_runtime_run

    def interrupt(*args, **kwargs):
        nonlocal resume
        resume = partial(receive, *args, **kwargs)
        raise RuntimeError("fixture receiving interrupted")

    with ProcessRunnerV1() as process, monkeypatch.context() as patch:
        patch.setattr(receiving, "receive_runtime_run", interrupt)
        with pytest.raises(RuntimeError, match="fixture receiving interrupted"):
            asyncio.run(build(process).dispatch_admitted_task("approved-task"))
    with ProcessRunnerV1() as process, monkeypatch.context() as patch:
        contender = build(process)
        claim = runtime.claim_launch
        hidden = ledger.rename(tmp_path / "observed-launch.jsonl")

        def observe_before_claim(*args, **kwargs):
            # A second caller on this same Host sees the winner while the
            # first caller is already past preflight. Then the ledger is lost.
            hidden.rename(ledger)
            status = asyncio.run(contender.dispatch_admitted_task("approved-task"))
            assert status.status == "unsettled"
            ledger.rename(hidden)
            return claim(*args, **kwargs)

        patch.setattr(runtime, "claim_launch", observe_before_claim)
        with pytest.raises(runtime.RuntimeBindingError, match="^admitted_task_receipt_binding_changed$"):
            asyncio.run(contender.dispatch_admitted_task("approved-task"))
        assert not ledger.exists() and len(calls) == 1
        assert asyncio.run(contender.cancel(current[0].run_id)).error == "unknown_execution"
        hidden.rename(ledger)
    with ProcessRunnerV1() as process:
        observer = build(process)
        dispatch = partial(observer.dispatch_admitted_task, "approved-task")
        # A different Host wins between the first empty read and preflight.
        # Losing this race consumes the local call but grants no cancellation.
        waiting = ledger.rename(tmp_path / "concurrent-launch.jsonl")
        preflight = observer.validate_request

        def show_competing_launch():
            waiting.rename(ledger)
            return preflight()

        with monkeypatch.context() as patch:
            patch.setattr(observer, "validate_request", show_competing_launch)
            assert asyncio.run(dispatch()) == runtime.AdmittedTaskStatus("unsettled", "admitted-dispatch")
        assert asyncio.run(observer.cancel(current[0].run_id)).error == "unknown_execution"
        saved = ledger.rename(tmp_path / "saved-launch.jsonl")
        with pytest.raises(runtime.RuntimeBindingError, match="^admitted_task_receipt_binding_changed$"):
            asyncio.run(dispatch())
        assert not ledger.exists() and not (item / "ingress-result.json").exists()
        saved.rename(ledger)
        pending = ledger.read_bytes()
        resume()
        settled = ledger.read_bytes()
        first = asyncio.run(dispatch())
        assert first == runtime.AdmittedTaskStatus("completed", "admitted-dispatch", "admitted-evidence")
        ledger.write_bytes(pending)
        with pytest.raises(runtime.RuntimeBindingError, match="^admitted_task_receipt_binding_changed$"):
            asyncio.run(dispatch())
        ledger.write_bytes(settled)
        assert asyncio.run(dispatch()) == first
    assert ledger.read_bytes() == settled
    assert len(calls) == sdk.calls.count("send") == 1


def test_occupied_artifact_without_launch_refuses_on_every_call(tmp_path, monkeypatch):
    build, calls, sdk, item, _ = _case(tmp_path, monkeypatch)
    artifact = item / "ingress-result.json"
    artifact.write_bytes(b"unrelated preexisting artifact\n")

    def assert_occupied(executor):
        with pytest.raises(ValueError, match="^E_EXTERNAL_TERMINAL_RECEIPT_EXISTS$"):
            asyncio.run(executor.dispatch_admitted_task("approved-task"))

    with ProcessRunnerV1() as process:
        executor = build(process)
        assert_occupied(executor)
        assert_occupied(executor)
    with ProcessRunnerV1() as replacement:
        assert_occupied(build(replacement))
    assert artifact.read_bytes() == b"unrelated preexisting artifact\n"
    assert not (item / "agent-runs.jsonl").exists()
    assert not calls and "send" not in sdk.calls


def test_explicit_launch_digest_must_match_before_admitted_readback(tmp_path, monkeypatch):
    build, calls, sdk, item, current = _case(tmp_path, monkeypatch)
    with ProcessRunnerV1() as process:
        executor = build(process)
        first = asyncio.run(executor.dispatch_admitted_task("approved-task"))
        claim_digest = executor.runtime_run.selection.expected_launch_sha256
    assert first.status == "completed"
    assert isinstance(claim_digest, str) and len(claim_digest) == 64
    before = (item / "agent-runs.jsonl").read_bytes()
    with ProcessRunnerV1() as replacement:
        pinned = build(replacement, expected_launch_sha256=claim_digest)
        ledger = item / "agent-runs.jsonl"
        saved = ledger.rename(tmp_path / "saved-ledger.jsonl")
        with pytest.raises(runtime.RuntimeBindingError, match="^existing_launch_is_not_replay_authority$"):
            asyncio.run(pinned.dispatch_admitted_task("approved-task"))
        assert asyncio.run(pinned.cancel(current[0].run_id)).error == "unknown_execution"
        saved.rename(ledger)
        assert asyncio.run(pinned.dispatch_admitted_task("approved-task")) == first
        wrong_digest = ("0" if claim_digest[0] != "0" else "1") + claim_digest[1:]
        mismatched = build(replacement, expected_launch_sha256=wrong_digest)
        with pytest.raises(runtime.RuntimeBindingError, match="admitted_task_receipt_binding_changed"):
            asyncio.run(mismatched.dispatch_admitted_task("approved-task"))
    assert (item / "agent-runs.jsonl").read_bytes() == before
    assert len(calls) == sdk.calls.count("send") == 1


@pytest.mark.parametrize("refusal", [
    "unbound identity", "missing admission", "revoked", "ungranted profile", "missing SDK",
    "worker input limit",
])
def test_admitted_task_refusal_never_reaches_runner(tmp_path, monkeypatch, refusal):
    check_input = refusal in {"missing SDK", "worker input limit"}
    build, calls, sdk, item, current = _case(
        tmp_path, monkeypatch, denied=refusal == "revoked",
        profile=_PROFILES[0] if check_input or refusal == "ungranted profile" else None,
    )
    reason = "unbound|not admitted|revoked"
    if check_input:
        current[0] = replace(current[0], prompt=current[0].prompt + "\nCafé")
    if refusal == "missing SDK":
        # The initial transport minimum fits; the existing missing-SDK guard still refuses.
        monkeypatch.setattr(copilot, "require_supported_byok_sdk", _unqualified_byok_sdk)
        reason = "^copilot_byok_sdk_version_unqualified$"
    if refusal == "worker input limit":
        reason = "^sdk_worker_input_too_large$"

        def unexpected_probe(**_):
            pytest.fail("oversized worker input reached the metadata probe")
    if refusal == "missing admission":
        current[0] = None
    if refusal == "ungranted profile":
        current[0] = replace(current[0], account_binding=_PROFILES[1])
    requested = "other-task" if refusal == "unbound identity" else "approved-task"
    with ProcessRunnerV1() as process:
        executor = build(process)
        if check_input:
            exact = _initial_copilot_stdin_size(current[0], executor._selection)
            limit = exact - int(refusal == "worker input limit")
            monkeypatch.setattr(sdk_worker, "MAX_STDIN_BYTES", limit)
        if refusal == "worker input limit":
            monkeypatch.setattr(process, "_probe_sdk_worker_import_metadata", unexpected_probe)
        with pytest.raises(ValueError, match=reason):
            asyncio.run(executor.dispatch_admitted_task(requested))
    assert not calls and "send" not in sdk.calls
    assert not (item / "agent-runs.jsonl").exists()
    assert not (item / "ingress-result.json").exists()


@pytest.mark.parametrize("failure", [KeyboardInterrupt, RuntimeError])
def test_unsettled_worker_status_stays_bound_to_the_claim(tmp_path, monkeypatch, failure):
    build, calls, sdk, item, _ = _case(tmp_path, monkeypatch)
    ledger = item / "agent-runs.jsonl"
    with ProcessRunnerV1() as process:
        executor = build(process)
        run = process.run

        def fail_after_terminal(*args, **kwargs):
            run(*args, **kwargs)
            raise failure()

        monkeypatch.setattr(process, "run", fail_after_terminal)
        expected_error = runtime.InterruptedRuntime if failure is KeyboardInterrupt else RuntimeError
        with pytest.raises(expected_error):
            asyncio.run(executor.dispatch_admitted_task("approved-task"))
        assert executor.terminal is executor.execution_result is None
        assert not (item / "ingress-result.json").exists()
        original = ledger.read_bytes()
        launch = json.loads(original)
        assert launch["eventKind"] == "launch"
        launch["startedAt"] = launch["updatedAt"] = "2025-01-01T00:00:00Z"
        changed = (json_text(launch) + "\n").encode("utf-8")
        ledger.write_bytes(changed)
        runtime._events(executor._selection)  # A valid launch for a different attempt.
        with pytest.raises(runtime.RuntimeBindingError, match="^admitted_task_receipt_binding_changed$"):
            asyncio.run(executor.dispatch_admitted_task("approved-task"))
        assert ledger.read_bytes() == changed
        ledger.write_bytes(original)
        status = asyncio.run(executor.dispatch_admitted_task("approved-task"))
        assert status == runtime.AdmittedTaskStatus("unsettled", "admitted-dispatch")
        assert not status.authorizing
        with pytest.raises(runtime.RuntimeBindingError, match="^admitted_task_result_unavailable$"):
            asyncio.run(executor.read_admitted_task_result("approved-task"))
    assert ledger.read_bytes() == original
    assert len(calls) == sdk.calls.count("send") == 1


def test_caller_cancellation_precedes_worker_interruption(tmp_path, monkeypatch):
    build, calls, sdk, item, _ = _case(tmp_path, monkeypatch)

    async def cancel_then_interrupt(executor, process):
        loop = asyncio.get_running_loop()
        sent = asyncio.Event()
        release = Event()
        run = process.run

        def interrupt(*args, **kwargs):
            run(*args, **kwargs)
            loop.call_soon_threadsafe(sent.set)
            assert release.wait(15)
            raise KeyboardInterrupt()

        monkeypatch.setattr(process, "run", interrupt)
        delivery = asyncio.create_task(executor.dispatch_admitted_task("approved-task"))
        try:
            await asyncio.wait_for(sent.wait(), 15)
            delivery.cancel()
            await asyncio.sleep(0)
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError) as caught:
            await delivery
        assert any("InterruptedRuntime" in note for note in caught.value.__notes__)

    with ProcessRunnerV1() as process:
        executor = build(process)
        asyncio.run(cancel_then_interrupt(executor, process))
        original = (item / "agent-runs.jsonl").read_bytes()
        assert asyncio.run(executor.dispatch_admitted_task("approved-task")) == (
            runtime.AdmittedTaskStatus("unsettled", "admitted-dispatch")
        )
        assert (item / "agent-runs.jsonl").read_bytes() == original
    assert len(calls) == sdk.calls.count("send") == 1

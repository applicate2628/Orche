"""Stable admitted task ingress; real ledger, no native worker or SDK."""
import asyncio
from dataclasses import replace
from functools import partial
from pathlib import Path
from secrets import token_urlsafe
from types import SimpleNamespace
from threading import Event
import time

import pytest

from _sdk_copilot_support import simulate_worker_process
from process_supervision.process_runner import ProcessRunnerV1
from sdk_execution import copilot, receiving, runtime
from sdk_execution.contracts import json_text
from test_sdk_copilot_byok import ENDPOINT, _profile, byok_source
from test_sdk_copilot_dispatch import prepare as prepare_consultant
from test_sdk_copilot_worker_dispatch import native, prepare


# Separate upstream Host grants, not an editor-side profile registry. Both
# synthetic profiles use the same provider endpoint and worker model.
_PROFILES = ("fixture-profile-north", "fixture-profile-south")


def _case(tmp_path, monkeypatch, *, denied=False, profile=None, fixture_credential=None):
    if profile is None:
        prepared = prepare(tmp_path, monkeypatch)
    else:
        monkeypatch.setattr(copilot, "require_supported_byok_sdk", lambda: None)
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
        return runtime.SdkReviewExecutor(
            request_id="approved-task",
            authority=SimpleNamespace(resolve=resolve, assert_current=require_current),
            selection=replace(prepared.selection, expected_launch_sha256=expected_launch_sha256),
            process_owner=process,
            source_environment=prepared._environment, artifact="ingress-result.json",
            deadline_monotonic=time.monotonic() + 120, cancellation_probe=lambda: False,
            started_at=prepared.started_at, authorize_tool=require_tool,
        )

    return executor, calls, sdk, Path(prepared.selection.work_item), current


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
            runtime.RuntimeBindingError, match="admitted_task_receipt_binding_changed",
        ):
            asyncio.run(build(replacement).dispatch_admitted_task("approved-task"))
    assert (item / "agent-runs.jsonl").read_bytes() == before
    assert len(calls) == sdk.calls.count("send") == 1


def test_admitted_task_caller_cancel_preserves_receipt_without_reply(tmp_path, monkeypatch):
    build, calls, sdk, item, _ = _case(tmp_path, monkeypatch)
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
        delivery = asyncio.create_task(executor.dispatch_admitted_task("approved-task"))
        try:
            await asyncio.wait_for(received.wait(), 15)
            delivery.cancel()
            await asyncio.sleep(0)
        finally:
            release_receiving.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(delivery, 15)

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
    build, calls, sdk, item, _ = _case(tmp_path, monkeypatch)
    with ProcessRunnerV1() as process:
        executor = build(process)
        first = asyncio.run(executor.dispatch_admitted_task("approved-task"))
        claim_digest = executor.runtime_run.selection.expected_launch_sha256
    assert first.status == "completed"
    assert isinstance(claim_digest, str) and len(claim_digest) == 64
    before = (item / "agent-runs.jsonl").read_bytes()
    with ProcessRunnerV1() as replacement:
        pinned = build(replacement, expected_launch_sha256=claim_digest)
        assert asyncio.run(pinned.dispatch_admitted_task("approved-task")) == first
        wrong_digest = ("0" if claim_digest[0] != "0" else "1") + claim_digest[1:]
        mismatched = build(replacement, expected_launch_sha256=wrong_digest)
        with pytest.raises(runtime.RuntimeBindingError, match="admitted_task_receipt_binding_changed"):
            asyncio.run(mismatched.dispatch_admitted_task("approved-task"))
    assert (item / "agent-runs.jsonl").read_bytes() == before
    assert len(calls) == sdk.calls.count("send") == 1


@pytest.mark.parametrize("refusal", ["unbound identity", "missing admission", "revoked", "ungranted profile"])
def test_admitted_task_refusal_never_reaches_runner(tmp_path, monkeypatch, refusal):
    build, calls, sdk, item, current = _case(
        tmp_path, monkeypatch, denied=refusal == "revoked",
        profile=_PROFILES[0] if refusal == "ungranted profile" else None,
    )
    if refusal == "missing admission":
        current[0] = None
    if refusal == "ungranted profile":
        current[0] = replace(current[0], account_binding=_PROFILES[1])
    requested = "other-task" if refusal == "unbound identity" else "approved-task"
    with ProcessRunnerV1() as process, pytest.raises(ValueError, match="unbound|not admitted|revoked"):
        asyncio.run(build(process).dispatch_admitted_task(requested))
    assert not calls and "send" not in sdk.calls
    assert not (item / "agent-runs.jsonl").exists()

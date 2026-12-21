"""SDK-only Copilot wrapper selection; no provider execution."""
import pytest
from test_sdk_dispatch import owner

def test_explicit_sdk_task_selector_and_profile():
    control=owner.parse_control(["topic","--sdk-task-binding","binding.json"],provider="copilot")
    assert str(control.sdk_task_binding)=="binding.json"
    assert owner.resolved_profile("copilot",["--model","selected-model","--effort","high"]) == (
        ["--model","selected-model","--effort","high"],"selected-model","high")

@pytest.mark.parametrize("args",[[]])
def test_copilot_cannot_fall_back_to_legacy_cli(args):
    with pytest.raises(ValueError):
        owner.parse_control(["topic",*args],provider="copilot")

@pytest.mark.parametrize("flags",[[],["--model","selected-model"],
    ["--model","selected-model","--effort","high","--tools","Read"],
    ["-p","--model","selected-model","--effort","high"]])
def test_profile_needs_explicit_model_effort_and_no_native_options(flags):
    with pytest.raises(ValueError):owner.resolved_profile("copilot",flags)

def test_copilot_runtime_requires_explicit_absolute_existing_path(tmp_path,monkeypatch):
    monkeypatch.delenv("COPILOT_CLI_PATH",raising=False)
    assert owner.resolve_provider_command("copilot") is None
    monkeypatch.setenv("COPILOT_CLI_PATH","relative.exe")
    assert owner.resolve_provider_command("copilot") is None
    target=tmp_path/"runtime.exe";target.write_bytes(b"offline placeholder")
    monkeypatch.setenv("COPILOT_CLI_PATH",str(target))
    resolved=owner.resolve_provider_command("copilot")
    assert resolved.target==target
    assert resolved.provenance=="explicit-absolute-binding"

def test_capture_uses_explicit_copilot_namespace(tmp_path,monkeypatch):
    monkeypatch.setenv("COPILOT_PROMPTS_DIR",str(tmp_path))
    assert owner._capture_output_path("copilot")==tmp_path

def copilot_payload():
    from test_sdk_consultant_entrypoint import consultant_payload
    from test_sdk_copilot_metadata import metadata
    data=consultant_payload()
    data.update(provider="copilot",sdkExecution=metadata())
    data["model"]=data["sdkExecution"]["model"]
    data["effort"]=data["sdkExecution"]["effort"]
    return data

def test_copilot_canonical_parser_receives_selected_sdk_not_cli_flags():
    from test_sdk_provider_result import encode
    data=copilot_payload()
    assert owner.parse_provider_result(encode(owner,data))==data

@pytest.mark.parametrize("changes",[
    {"executionRole":"external-reviewer","assignedRole":"consultant"},
    {"launchFlags":["--model","selected-model"]},
    {"authorizing":True},
])
def test_copilot_received_result_cannot_be_review_cli_or_authority(changes):
    from test_sdk_provider_result import encode
    data=copilot_payload();data.update(changes)
    with pytest.raises(ValueError):owner.parse_provider_result(encode(owner,data))

def test_public_entrypoint_refuses_legacy_before_any_native_effect(tmp_path):
    import subprocess,sys
    from pathlib import Path
    script=Path(__file__).resolve().parents[1]/"scripts/invoke-copilot-prompt.py"
    result=subprocess.run([sys.executable,str(script),"topic"],cwd=tmp_path,capture_output=True,text=True)
    assert result.returncode != 0
    assert "E_COPILOT_SDK_BINDING_REQUIRED" in result.stdout+result.stderr
    assert list(tmp_path.iterdir())==[]


@pytest.mark.parametrize(
    "arguments",
    (
        ("--help",),
        ("-h",),
        ("--help", "--sdk-task-binding", "fixture.json"),
        ("fixture", "--sdk-review-binding", "fixture.json", "-h"),
        ("fixture", "--", "--help"),
    ),
)
def test_public_help_explains_sdk_binding_without_importing_launch_owner(arguments, monkeypatch, capsys):
    import builtins
    import runpy
    import sys
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts/invoke-copilot-prompt.py"
    import_module = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name == "provider_prompt":
            raise AssertionError("local help must not enter the provider launch owner")
        return import_module(name, *args, **kwargs)

    monkeypatch.setattr(sys, "argv", [str(script), *arguments])
    monkeypatch.setattr(builtins, "__import__", guarded_import)
    with pytest.raises(SystemExit) as status:
        runpy.run_path(str(script), run_name="__main__")

    stdout, stderr = capsys.readouterr()
    assert status.value.code == 0 and not stderr
    assert "--sdk-task-binding PATH" in stdout
    assert "--sdk-review-binding PATH" in stdout
    assert "A binding is not permission" in stdout
    assert "no legacy CLI fallback" in stdout
    assert "use ./--help or ./-h" in stdout



def test_public_prompt_path_named_like_help_passes_to_launch_unchanged(monkeypatch):
    import runpy
    import sys
    from pathlib import Path
    from types import SimpleNamespace

    script = Path(__file__).resolve().parents[1] / "scripts/invoke-copilot-prompt.py"
    arguments = ["fixture", "--prompt-file", "./--help"]
    calls = []

    def launch(provider, argv, *, runtime_namespace):
        calls.append((provider, argv, runtime_namespace))
        return 0

    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(sys, "argv", [str(script), *arguments])
    monkeypatch.setitem(sys.modules, "provider_prompt", SimpleNamespace(launch=launch))
    with pytest.raises(SystemExit) as status:
        runpy.run_path(str(script), run_name="__main__")

    assert status.value.code == 0
    assert calls == [("copilot", arguments, script.parent)]



@pytest.mark.parametrize("selection", [
    "missing", "unset", "relative", "wrapper", "directory", "ancestor-denied", "owner-refused",
])
def test_public_wrapper_asks_operator_only_for_missing_selected_copilot_cli(
    tmp_path, monkeypatch, capsysbinary, selection,
):
    import json
    import os
    import runpy
    import socket
    import subprocess
    import sys
    from pathlib import Path

    from sdk_execution import dispatch
    from test_agent_run_ledger import prepare_valid_work_item
    from test_sdk_dispatch import binding

    base = tmp_path.resolve()
    item = prepare_valid_work_item(base)
    selected, prompt, receipt = (base / name for name in ("task.json", "prompt.txt", "receipt.json"))
    selected.write_text(json.dumps(binding()), encoding="utf-8")
    prompt.write_text("Summarize the synthetic input only.", encoding="utf-8")
    missing = base / "selected-private-copilot.exe"
    inspected_after_refusal = []
    if selection == "ancestor-denied":
        denied = base / "metadata-denied"
        missing = denied / "ordinary-parent" / missing.name
        missing.parent.mkdir(parents=True)
        real_lstat, real_lexists = Path.lstat, os.path.lexists

        def lstat(path):
            if path == denied:
                raise PermissionError("fixture ancestor metadata denied")
            return real_lstat(path)

        # Existence helpers may hide an access failure although the child
        # namespace can still be traversed. Absence needs a direct observation.
        monkeypatch.setattr(os.path, "lexists", lambda path: False if Path(path) == denied else real_lexists(path))
        monkeypatch.setattr(Path, "lstat", lstat)
    elif selection == "owner-refused":
        missing.write_bytes(b"Selection present before the resolver reports an unrelated refusal.")
        real_lstat = Path.lstat
        refused = False

        def lstat(path):
            if refused and path == missing:
                inspected_after_refusal.append(path)
            return real_lstat(path)

        def already_refused(*args):
            nonlocal refused
            missing.unlink()
            refused = True
            raise ValueError("fixture existing owner custody refusal")

        monkeypatch.setattr(Path, "lstat", lstat)
        monkeypatch.setattr(owner, "_resolve_launch_provider_command", already_refused)
    ambient = base / "ambient"
    ambient.mkdir()
    (ambient / "copilot.exe").write_bytes(b"Never invoke a PATH-discovered runtime.")
    credential = "fixture-" + "private-credential"
    environment = {
        "COPILOT_GITHUB_TOKEN": credential, "COPILOT_BASE_DIRECTORY": str(base),
        "COPILOT_PROMPTS_DIR": str(base), "PATH": str(ambient),
    }
    if selection == "directory":
        missing.mkdir()
    if selection != "unset":
        environment["COPILOT_CLI_PATH"] = {
            "relative": missing.name, "wrapper": str(missing.with_suffix(".cmd")),
        }.get(selection, str(missing))
    monkeypatch.setattr(os, "environ", environment)
    monkeypatch.chdir(base)
    monkeypatch.setattr(dispatch, "_require_supported_platform", lambda: None)

    def forbid_effect(*args, **kwargs):
        pytest.fail("CLI preparation must refuse before reserving, launching, or contacting a service")

    for obj, name in (
        (owner.TerminalReceiptV1, "reserve"), (owner, "ProcessRunnerV1"),
        (subprocess, "Popen"), (socket, "create_connection"), (socket, "getaddrinfo"),
    ):
        monkeypatch.setattr(obj, name, forbid_effect)

    script = Path(__file__).resolve().parents[1] / "scripts/invoke-copilot-prompt.py"
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(sys, "argv", [
        str(script), "fixture", "--prompt-file", str(prompt), "--terminal-receipt", str(receipt),
        "--sdk-task-binding", str(selected), "--ledger", str(item), "--ledger-role", "consultant",
        "--ledger-artifact", "advice.json", "--ledger-max-events", "100", "--ledger-max-bytes", "1048576",
        "--timeout-secs", "30", "--", "--model", "selected-model", "--effort", "high",
    ])
    with pytest.raises(SystemExit) as outcome:
        runpy.run_path(str(script), run_name="__main__")

    output = capsysbinary.readouterr()
    assert outcome.value.code == 1 and output.out == b""
    assert missing.name.encode() not in output.err and credential.encode() not in output.err
    assert not receipt.exists() and not (item / "agent-runs.jsonl").exists()
    official_install = b"https://github.com/github/copilot-cli#installation"
    if selection == "missing":
        assert b"E_COPILOT_CLI_INSTALL_REQUIRED" in output.err, output.err
        assert b"download and install" in output.err.lower()
        assert b"COPILOT_CLI_PATH" in output.err and official_install in output.err
    else:
        assert b"E_CODEX_SDK_PREPARATION_FAILED" in output.err, output.err
        assert official_install not in output.err
    assert not inspected_after_refusal


def _prepare_public_copilot_invocation(tmp_path, monkeypatch, auth):
    import hashlib
    import json
    import os
    import socket
    import subprocess
    import sys
    from pathlib import Path
    from types import SimpleNamespace

    from sdk_execution import dispatch
    from test_agent_run_ledger import prepare_valid_work_item
    from test_sdk_dispatch import binding

    neutral, base, capture, repo, control, sdk_site = (tmp_path.resolve() / name for name in
        ("neutral", "sdk-state", "capture", "outside-provider-repository", "control", "sdk-site"))
    for directory in (neutral, base, capture, repo, control, sdk_site):
        directory.mkdir()
    repo_marker = "fixture-repository-content-must-stay-local"
    (repo / "source.txt").write_text(repo_marker, encoding="utf-8")
    item = prepare_valid_work_item(repo)
    selected, prompt, receipt = (control / name for name in ("task.json", "prompt.txt", "receipt.json"))
    selected.write_text(json.dumps({**binding(), "scope": ["fixture text only"]}), encoding="utf-8")
    prompt_text = "Summarize this synthetic sentence only."
    prompt.write_bytes(prompt_text.encode("utf-8"))
    runtime = sdk_site / "copilot-fixture.exe"
    runtime.write_bytes(b"offline fixture, never executable")
    monkeypatch.chdir(neutral)
    monkeypatch.setattr(os, "environ", {**auth, "COPILOT_CLI_PATH": str(runtime),
        "COPILOT_BASE_DIRECTORY": str(base), "COPILOT_PROMPTS_DIR": str(capture)})

    # Exercise production capsule snapshot and SDK eligibility with fixture-only inputs.
    capsule = control / owner.EXTERNAL_GOVERNANCE_CAPSULE_NAME
    capsule_bytes = b"Fixture governance; bounded advisory evidence only.\n"
    capsule.write_bytes(capsule_bytes)
    monkeypatch.setattr(owner, "external_governance_capsule_path", lambda: capsule)
    monkeypatch.setattr(owner, "EXTERNAL_GOVERNANCE_CAPSULE_SHA256", hashlib.sha256(capsule_bytes).hexdigest())
    # Exercise the public entrypoint and the real preparation boundary offline.
    monkeypatch.setattr(dispatch, "_require_supported_platform", lambda: None)

    def forbid_effect(*args, **kwargs):
        pytest.fail("the offline public fixture must not run a process or use a network")

    for module, name in ((subprocess, "Popen"), (socket, "create_connection"), (socket, "getaddrinfo")):
        monkeypatch.setattr(module, name, forbid_effect)
    model, effort = "selected-model", "high"
    script = Path(__file__).resolve().parents[1] / "scripts/invoke-copilot-prompt.py"
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(sys, "argv", [
        str(script), "fixture", "--prompt-file", str(prompt), "--terminal-receipt", str(receipt),
        "--sdk-task-binding", str(selected), "--ledger", str(item), "--ledger-role", "consultant",
        "--ledger-artifact", "advice.json", "--ledger-max-events", "100", "--ledger-max-bytes", "1048576",
        "--timeout-secs", "30", "--", "--model", model, "--effort", effort,
    ])
    return SimpleNamespace(neutral=neutral, base=base, capture=capture, repo=repo,
        item=item, receipt=receipt, sdk_site=sdk_site, runtime=runtime, prompt_text=prompt_text,
        repo_marker=repo_marker, capsule_bytes=capsule_bytes, model=model, effort=effort,
        script=script, forbid_effect=forbid_effect)


@pytest.mark.parametrize(("auth_mode", "probe_result", "close_outcome", "expected"), [
    ("byok", b"copilot_sdk_missing\n", "closed", "ask"),
    ("github", b"copilot_sdk_missing\n", "closed", "ask"),
    ("github", b"copilot_byok_sdk_import_owner_unqualified\n", "closed", "reserve"),
    ("github", "quiet_unavailable", "closed", "reserve"),
    ("github", "probe_nonzero", "closed", "probe_failed"),
    ("github", b"copilot_sdk_missing\n", "failed-unsettled", "unsettled"),
    ("github", "cancel", "closed", "cancelled"),
])
def test_public_copilot_install_ask_requires_settled_exact_absence(
    tmp_path, monkeypatch, capsys, auth_mode, probe_result, close_outcome, expected,
):
    import runpy
    import sys
    from dataclasses import replace
    from types import SimpleNamespace

    from process_supervision.process_runner import _WindowsArgvProbeFailure
    from sdk_execution import copilot, dispatch
    from test_sdk_copilot_byok import ENDPOINT, KEY, byok_source

    token = "token"
    auth = byok_source() if auth_mode == "byok" else {"COPILOT_GITHUB_TOKEN": token}
    fixture = _prepare_public_copilot_invocation(tmp_path, monkeypatch, auth)
    ledger = fixture.item / "agent-runs.jsonl"
    before = ledger.read_bytes() if ledger.exists() else None
    prepare = dispatch.prepare_dispatch
    close = owner.ProcessRunnerV1.close
    steps = []
    observed_setup, observed_owner = [], []

    class ReachedReserve(Exception):
        """The test never lets a receipt reservation or worker start."""

    def observe_preparation(*args, **kwargs):
        operation = prepare(*args, **kwargs)
        assert operation.request.provider == "copilot"
        assert operation.request.context_mode == "fresh"
        assert operation.selection.auth_mode == (
            owner.COPILOT_BYOK_AUTH_MODE if auth_mode == "byok" else "copilot-explicit-token")
        steps.append("prepared")
        return operation

    def probe(_runner, **options):
        steps.append("probe")
        if probe_result == "quiet_unavailable":
            raise owner.ProcessSupervisionError("PSV1-SDK-WORKER-QUIET-PROBE-UNAVAILABLE",
                                                "request-validation")
        if probe_result == "probe_nonzero":
            # The native owner uses this error for a started probe with a
            # nonzero exit, even if the process tree was successfully closed.
            raise _WindowsArgvProbeFailure(SimpleNamespace(
                failure_id=None, terminal_stage="execution", target_exit_code=7,
                resources_closed=True, cleanup_uncertain=False,
            ))
        if probe_result == "cancel":
            raise KeyboardInterrupt()
        return probe_result

    def checked_close(runner):
        steps.append("close")
        result = close(runner)
        if close_outcome == "failed-unsettled":
            return replace(result, outcome="failed-unsettled",
                failure_id="PSV1-RUNNER-CLOSE-INCOMPLETE",
                unsettled_run_token_sha256=("a" * 64,))
        return result

    def reserve(*_args, **_kwargs):
        steps.append("reserve")
        raise ReachedReserve

    setup_before_reserve = owner._copilot_sdk_setup_before_reserve

    def observe_setup(operation, cancellation):
        result = setup_before_reserve(operation, cancellation)
        assert (type(result) is dispatch.CopilotSdkInstallRequired) == (expected == "ask")
        observed_setup.append(result)
        return result

    owned_launch = owner._launch_with_setup_outcome

    def observe_owned_launch(*args, **kwargs):
        result = owned_launch(*args, **kwargs)
        observed_owner.append(result)
        return result

    monkeypatch.setattr(owner, "_launch_with_setup_outcome", observe_owned_launch)
    monkeypatch.setattr(owner, "_copilot_sdk_setup_before_reserve", observe_setup)
    monkeypatch.setattr(dispatch, "prepare_dispatch", observe_preparation)
    monkeypatch.setattr(owner.ProcessRunnerV1, "_probe_sdk_worker_import_metadata", probe)
    monkeypatch.setattr(owner.ProcessRunnerV1, "close", checked_close)
    monkeypatch.setattr(owner.ProcessRunnerV1, "run", fixture.forbid_effect)
    monkeypatch.setattr(copilot, "_load_sdk", fixture.forbid_effect)
    monkeypatch.setattr(owner.TerminalReceiptV1, "reserve", reserve)
    if expected == "reserve":
        with pytest.raises(ReachedReserve):
            runpy.run_path(str(fixture.script), run_name="__main__")
        assert steps == ["prepared", "probe", "close", "reserve"]
    else:
        with pytest.raises(SystemExit) as outcome:
            runpy.run_path(str(fixture.script), run_name="__main__")
        assert outcome.value.code == (130 if expected == "cancelled" else 1)
        assert steps == ["prepared", "probe", "close"]

    assert len(observed_setup) == 1 and len(observed_owner) == (0 if expected == "reserve" else 1)
    if expected == "ask":
        assert type(observed_owner[0]) is dispatch.CopilotSdkInstallRequired
        assert observed_owner[0] is observed_setup[0]
    elif observed_owner:
        assert type(observed_owner[0]) is int

    output = capsys.readouterr()
    assert not output.out
    text = output.err.casefold().replace("\\\\", "\\")
    for private in (KEY, ENDPOINT, token, fixture.prompt_text, sys.executable,
                    str(fixture.neutral), str(fixture.sdk_site)):
        assert private.casefold() not in text
    if expected == "ask":
        assert "E_COPILOT_SDK_INSTALL_REQUIRED" in output.err and "NOT_RUN" in output.err
        assert text.count("download and install") == 1
        assert "separate setup confirmation" in text and "orche can download and install" in text
        assert "microsoft-copilot-sdk" in text and "selected worker python environment" in text
        assert ("2.0.1" in text) is (auth_mode == "byok")
        assert "--apply" not in text
    else:
        assert "download and install" not in text and "E_COPILOT_SDK_INSTALL_REQUIRED" not in output.err
        if expected == "probe_failed":
            assert "E_COPILOT_SDK_SETUP_PROBE_FAILED" in output.err
    assert not fixture.receipt.exists() and not list(fixture.capture.iterdir())
    assert not (fixture.item / "advice.json").exists()
    assert (ledger.read_bytes() if ledger.exists() else None) == before


def test_public_wrapper_delivers_one_prompt_only_byok_consultant_result(
    tmp_path, monkeypatch, capsysbinary,
):
    import importlib.util
    import json
    import runpy
    import sys
    from importlib import metadata
    from importlib.machinery import PathFinder
    from pathlib import Path
    from types import SimpleNamespace

    from _sdk_copilot_support import (
        FakeSdk, payload, simulate_byok_metadata_probe, simulate_worker_process,
    )
    from sdk_execution import copilot
    from test_sdk_copilot_byok import ENDPOINT, KEY, _profile, byok_source

    fixture = _prepare_public_copilot_invocation(tmp_path, monkeypatch, byok_source())
    neutral, base, repo, sdk_site = fixture.neutral, fixture.base, fixture.repo, fixture.sdk_site
    item, receipt, runtime = fixture.item, fixture.receipt, fixture.runtime
    prompt_text, repo_marker, capsule_bytes = fixture.prompt_text, fixture.repo_marker, fixture.capsule_bytes
    script, model, effort = fixture.script, fixture.model, fixture.effort
    package, info = sdk_site / "copilot", sdk_site / "microsoft_copilot_sdk-2.0.1.dist-info"
    package.mkdir()
    info.mkdir()
    (package / "__init__.py").touch()
    (info / "METADATA").write_text("Name: microsoft-copilot-sdk\nVersion: 2.0.1\n", encoding="utf-8")
    (info / "RECORD").write_text("copilot/__init__.py,,\n", encoding="utf-8")

    def distribution(name):
        if name != "microsoft-copilot-sdk":
            raise metadata.PackageNotFoundError(name)
        return metadata.PathDistribution(info)

    original_find_spec = importlib.util.find_spec

    def find_spec(name, package=None):
        if name == "copilot":
            return PathFinder.find_spec(name, [str(sdk_site)])
        return original_find_spec(name, package)

    monkeypatch.setattr(metadata, "distribution", distribution)
    monkeypatch.setattr(importlib.util, "find_spec", find_spec)
    monkeypatch.setitem(sys.modules, "copilot", None)
    requests = []
    sdk = FakeSdk()
    sdk.rpc.model.get_current = lambda **_: _profile(SimpleNamespace(effort=effort), "orche-byok", model)

    async def reply():
        (request,) = requests
        sdk.content = json.dumps(payload(run_id=request.external_evidence_run_id,
                                         artifact_id=request.artifact_id))

    metadata_preflight_done = False

    def metadata_boundary(runner, **options):
        nonlocal metadata_preflight_done
        result = simulate_byok_metadata_probe(runner, **options)
        metadata_preflight_done = True
        return result

    def worker_boundary(_runner, process_request, *, dialogue):
        assert metadata_preflight_done
        assert process_request.policy_id == "sdk-worker-v1"
        assert Path(process_request.cwd) == neutral
        return simulate_worker_process(process_request, dialogue=dialogue, requests=requests)

    sdk.on_send = reply
    monkeypatch.setattr(copilot, "_load_sdk", lambda: sdk)
    # The admitted runtime has a separate native metadata probe before the worker.
    monkeypatch.setattr(
        owner.ProcessRunnerV1, "_probe_sdk_worker_import_metadata", metadata_boundary,
    )
    monkeypatch.setattr(owner.ProcessRunnerV1, "run", worker_boundary)
    with pytest.raises(SystemExit) as outcome:
        runpy.run_path(str(script), run_name="__main__")

    output = capsysbinary.readouterr()
    assert outcome.value.code == 0, output.err
    (request,) = requests
    assert (request.role, request.result_kind, request.context_mode) == ("consultant", "task", "fresh")
    assert request.tool_profile == "prompt-only" and request.write_workspace is None
    assert sdk.calls.count("send") == 1 and "resume" not in sdk.calls
    assert sdk.prompt == prompt_text and list(neutral.iterdir()) == []
    assert sdk.runtime["path"] == str(runtime)
    assert sdk.runtime["working_directory"] == sdk.options["working_directory"] == str(neutral)
    assert sdk.runtime["base_directory"] == str(base)
    assert sdk.client_options["github"] == {"use_logged_in_user": False}
    options = sdk.options
    assert options["model"] == f"orche-byok/{model}" and options["inference"]["reasoning_effort"] == effort
    assert options["inference"]["providers"][0]["base_url"] == ENDPOINT and KEY not in repr(sdk.runtime)
    capsule_frame = owner.EXTERNAL_GOVERNANCE_BEGIN + capsule_bytes + owner.EXTERNAL_GOVERNANCE_END
    assert options["system_message"] == {"mode": "append", "content": capsule_frame.decode("utf-8")}
    assert options["enable_config_discovery"] is False
    assert options["tools"] == {"available_tools": []}
    assert options["mcp"] == {"servers": {}, "enable_apps": False}
    assert options["instructions"] == {"skip_custom_instructions": True, "on_demand_discovery": False, "directories": []}
    assert options["hooks"] == {"enable_repository_hooks": False, "directories": []}
    assert options["skills"] == {"enabled": False, "directories": [], "included_builtin_skills": []}

    terminal_bytes = receipt.read_bytes()
    assert output.out == terminal_bytes
    terminal = owner.parse_provider_result(terminal_bytes.decode("utf-8"))
    assert (terminal["provider"], terminal["model"], terminal["effort"]) == ("copilot", model, effort)
    assert (terminal["status"], terminal["executionRole"], terminal["gate"]) == ("completed", "consultant", "none")
    assert terminal["authorizing"] is False and terminal["closesRunIds"] == []
    assert terminal["externalEvidenceRunId"] == request.external_evidence_run_id
    artifact = (item / "advice.json").read_bytes()
    ledger = (item / "agent-runs.jsonl").read_bytes()
    assert b"Bounded advice." in artifact and KEY.encode() not in terminal_bytes + artifact + ledger
    sent_and_received = repr((sdk.runtime, sdk.options, sdk.prompt, terminal_bytes, artifact, ledger))
    sent_and_received = sent_and_received.replace("\\\\", "/").casefold()
    for forbidden in (repo.name, repo_marker, script.parents[1].as_posix()):
        assert forbidden.casefold() not in sent_and_received

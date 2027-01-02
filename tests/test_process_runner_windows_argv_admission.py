from __future__ import annotations

import dataclasses
import importlib.util
import inspect
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = ROOT / "scripts" / "process_supervision" / "process_runner.py"
CHILD = ROOT / "tests" / "fixtures" / "process_supervision" / "child_helper.py"
_AUTO_KIMI_BINDING = object()


def _load_runner():
    spec = importlib.util.spec_from_file_location(
        "process_runner_windows_argv_admission_test", RUNNER_PATH
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _request(
    module,
    owner,
    argv: tuple[str, ...],
    profile_id: str,
    *,
    cwd: Path = ROOT,
    expected_executable_binding=_AUTO_KIMI_BINDING,
):
    executable = Path(argv[0]).resolve()
    rows = tuple(
        module.EnvironmentRowV1(name, os.environ[name])
        for name in ("PATH", "SYSTEMROOT", "TEMP", "TMP")
        if name in os.environ
    )
    optional = (
        {"expected_executable_binding": expected_executable_binding}
        if expected_executable_binding is not _AUTO_KIMI_BINDING
        else {
            "expected_executable_binding": module.ExecutableBindingV1(
                str(executable),
                executable.stat().st_size,
                __import__("hashlib").sha256(executable.read_bytes()).hexdigest(),
            )
        }
        if profile_id == module.KimiWindowsProfileV1.profile_id
        else {}
    )
    return module.ProcessRequestV1(
        schema_version=1,
        argv=(str(executable), *argv[1:]),
        resolved_executable=executable,
        cwd=str(cwd),
        environment=rows,
        stdin_bytes=None,
        deadline_monotonic=time.monotonic() + 10.0,
        capture_policy=module.CapturePolicyV1(
            "windows-argv-admission-test-v1", 1024 * 1024, 0, 0, 64 * 1024
        ),
        capture_sink_binding=owner.mint_memory_capture_sink(),
        settle_policy=module.SettlePolicyV1(5.0),
        windows_argv_profile_id=profile_id,
        **optional,
    )


def _admit(module, owner, request):
    lifecycle = owner._begin_lifecycle()
    try:
        launch_owner = module._acquire_executable_launch_owner(
            request.resolved_executable,
            lifecycle,
            windows_api=owner._windows_api,
        )
        admission = owner.windows_argv_admission_owner.admit(
            lifecycle, request, launch_owner
        )
        return lifecycle, admission, launch_owner
    except BaseException:
        lifecycle.finalize_once(time.monotonic() + 1.0)
        owner._release_lifecycle(lifecycle)
        raise


def _release(owner, lifecycle) -> None:
    lifecycle.finalize_once(time.monotonic() + 1.0)
    owner._release_lifecycle(lifecycle)


def _fake_kimi(module, path: Path, payload: bytes = b"synthetic-kimi") -> Path:
    path.write_bytes(payload)
    return path


def _kimi_argv(module, executable: Path, prompt_file: Path) -> tuple[str, ...]:
    _ = prompt_file
    return (
        str(executable.resolve()),
        *module.KimiWindowsProfileV1.build_args(),
    )


@pytest.mark.skipif(os.name != "nt", reason="Windows Kimi dynamic binding contract")
def test_kimi_admission_accepts_exact_caller_binding_without_release_source_pin(
    tmp_path: Path,
) -> None:
    module = _load_runner()
    executable = _fake_kimi(module, tmp_path / "kimi.exe", b"future-unlisted-release")
    request_owner = module.ProcessRunnerV1()
    request = _request(
        module,
        request_owner,
        _kimi_argv(module, executable, tmp_path / "prompt.md"),
        module.KimiWindowsProfileV1.profile_id,
        cwd=tmp_path,
    )
    try:
        lifecycle, admission, launch_owner = _admit(module, request_owner, request)
        try:
            assert admission.executable_binding is not None
            assert admission.executable_binding.path == request.expected_executable_binding.path
            assert admission.executable_binding.size == request.expected_executable_binding.size
            assert admission.executable_binding.sha256 == request.expected_executable_binding.sha256
            request_owner.windows_argv_admission_owner.consume(
                lifecycle, request, admission, launch_owner
            )
        finally:
            _release(request_owner, lifecycle)
    finally:
        request_owner.close()


@pytest.mark.skipif(os.name != "nt", reason="Windows Kimi dynamic binding contract")
def test_kimi_admission_uses_launch_owner_binding_when_caller_omits_expected_binding(
    tmp_path: Path,
) -> None:
    module = _load_runner()
    executable = _fake_kimi(module, tmp_path / "kimi.exe", b"current-installed-kimi")
    owner = module.ProcessRunnerV1()
    request = _request(
        module,
        owner,
        _kimi_argv(module, executable, tmp_path / "prompt.md"),
        module.KimiWindowsProfileV1.profile_id,
        cwd=tmp_path,
        expected_executable_binding=None,
    )
    assert request.expected_executable_binding is None

    try:
        lifecycle, admission, launch_owner = _admit(module, owner, request)
        try:
            assert admission.executable_binding == launch_owner.binding
            assert admission.executable_binding is not None
            owner.windows_argv_admission_owner.consume(
                lifecycle, request, admission, launch_owner
            )
        finally:
            _release(owner, lifecycle)
    finally:
        owner.close()


@pytest.mark.skipif(os.name != "nt", reason="Windows Kimi resolved-link contract")
def test_kimi_profile_accepts_resolved_file_symlink_target_with_different_basename(
    tmp_path: Path,
) -> None:
    module = _load_runner()
    target = _fake_kimi(
        module, tmp_path / "current-kimi-client.exe", b"current-installed-kimi"
    )
    link = tmp_path / "kimi.exe"
    try:
        link.symlink_to(target)
    except OSError as exc:
        pytest.skip(f"file symlink unavailable: {exc}")
    owner = module.ProcessRunnerV1()
    request = _request(
        module,
        owner,
        _kimi_argv(module, link, tmp_path / "prompt.md"),
        module.KimiWindowsProfileV1.profile_id,
        cwd=tmp_path,
        expected_executable_binding=None,
    )
    assert request.resolved_executable == target.resolve()
    assert request.resolved_executable.name != "kimi.exe"

    try:
        lifecycle, admission, launch_owner = _admit(module, owner, request)
        try:
            assert admission.executable_binding == launch_owner.binding
            assert admission.executable_binding is not None
            owner.windows_argv_admission_owner.consume(
                lifecycle, request, admission, launch_owner
            )
        finally:
            _release(owner, lifecycle)
    finally:
        owner.close()


@pytest.mark.skipif(os.name != "nt", reason="Windows Kimi metadata probe contract")
@pytest.mark.parametrize("argument", ("--version", "--help"))
def test_kimi_metadata_probe_profile_allows_only_exact_bound_read_only_argv(
    tmp_path: Path, argument: str
) -> None:
    module = _load_runner()
    executable = _fake_kimi(module, tmp_path / "kimi.exe", b"future-unlisted-release")
    binding = module.ExecutableBindingV1(
        str(executable.resolve()),
        executable.stat().st_size,
        __import__("hashlib").sha256(executable.read_bytes()).hexdigest(),
    )
    owner = module.ProcessRunnerV1()
    request = _request(
        module,
        owner,
        (str(executable), argument),
        module.KimiWindowsProfileV1.probe_profile_id,
        cwd=tmp_path,
        expected_executable_binding=binding,
    )
    try:
        lifecycle, admission, launch_owner = _admit(module, owner, request)
        try:
            assert admission.probe_kind == "kimi-metadata-probe-v2"
            owner.windows_argv_admission_owner.consume(
                lifecycle, request, admission, launch_owner
            )
        finally:
            _release(owner, lifecycle)
    finally:
        owner.close()


@pytest.mark.skipif(os.name != "nt", reason="Windows Kimi metadata probe contract")
@pytest.mark.parametrize("argument", ("--version", "--help"))
def test_kimi_metadata_probe_uses_launch_owner_binding_when_caller_omits_expected_binding(
    tmp_path: Path, argument: str
) -> None:
    module = _load_runner()
    executable = _fake_kimi(module, tmp_path / "kimi.exe", b"current-installed-kimi")
    owner = module.ProcessRunnerV1()
    request = _request(
        module,
        owner,
        (str(executable), argument),
        module.KimiWindowsProfileV1.probe_profile_id,
        cwd=tmp_path,
        expected_executable_binding=None,
    )
    assert request.expected_executable_binding is None

    try:
        lifecycle, admission, launch_owner = _admit(module, owner, request)
        try:
            assert admission.executable_binding == launch_owner.binding
            assert admission.executable_binding is not None
            owner.windows_argv_admission_owner.consume(
                lifecycle, request, admission, launch_owner
            )
        finally:
            _release(owner, lifecycle)
    finally:
        owner.close()


@pytest.mark.skipif(os.name != "nt", reason="Windows Kimi binding contract")
def test_kimi_executable_binding_accepts_distinct_exact_manifest_identities(
    tmp_path: Path,
) -> None:
    module = _load_runner()
    current = b"synthetic-current-kimi"
    rollback = b"synthetic-rollback-kimi"

    current_executable = tmp_path / "current" / "kimi.exe"
    current_executable.parent.mkdir()
    current_executable.write_bytes(current)
    rollback_executable = tmp_path / "rollback" / "kimi.exe"
    rollback_executable.parent.mkdir()
    rollback_executable.write_bytes(rollback)

    owner = module.ProcessRunnerV1()
    try:
        for executable, payload in (
            (current_executable, current),
            (rollback_executable, rollback),
        ):
            request = _request(
                module,
                owner,
                _kimi_argv(module, executable, executable.parent / "prompt.md"),
                module.KimiWindowsProfileV1.profile_id,
                cwd=executable.parent,
            )
            lifecycle, admission, _launch_owner = _admit(module, owner, request)
            try:
                assert admission.executable_binding is not None
                assert admission.executable_binding.sha256 == (
                    __import__("hashlib").sha256(payload).hexdigest()
                )
            finally:
                _release(owner, lifecycle)
    finally:
        owner.close()


@pytest.mark.skipif(os.name != "nt", reason="Windows Kimi binding contract")
def test_kimi_admission_rejects_live_object_when_expected_binding_differs(
    tmp_path: Path,
) -> None:
    module = _load_runner()
    owner = module.ProcessRunnerV1()
    current = b"synthetic-current-kimi"
    rollback = b"synthetic-rollback-kimi"
    current_digest = __import__("hashlib").sha256(current).hexdigest()
    executable = tmp_path / "kimi.exe"
    executable.write_bytes(rollback)
    prompt = tmp_path / "prompt.md"
    expected = module.ExecutableBindingV1(
        str(executable.resolve()), len(current), current_digest
    )
    request = _request(
        module,
        owner,
        _kimi_argv(module, executable, prompt),
        module.KimiWindowsProfileV1.profile_id,
        cwd=tmp_path,
        expected_executable_binding=expected,
    )
    try:
        with pytest.raises(module.ProcessSupervisionError) as caught:
            _admit(module, owner, request)
        assert caught.value.failure_id == "PSV1-EXECUTABLE-UNRESOLVED"
    finally:
        owner.close()


def test_request_contract_removes_adapter_authored_attestation_fields() -> None:
    """A caller cannot supply requested-as-observed argv evidence on the request."""

    module = _load_runner()
    names = {item.name for item in dataclasses.fields(module.ProcessRequestV1)}

    assert "windows_argv_profile_id" in names
    assert "windows_argv_attestation" not in names
    assert "windows_argv_codec" not in names
    assert not hasattr(module, "WindowsArgvAttestationV1")
    assert "WindowsInternalProbeAdmissionV1" not in module.__all__
    assert hasattr(module.WindowsCreateOwnerV1, "create_internal_probe")
    assert hasattr(module.WindowsCreateOwnerV1, "create_task")


def test_admission_owner_has_no_direct_subprocess_escape_hatch() -> None:
    """Internal probes cannot bypass the lifecycle through subprocess helpers."""

    module = _load_runner()
    source = inspect.getsource(module.WindowsArgvAdmissionOwnerV1)
    assert "subprocess.run" not in source
    assert "subprocess.Popen" not in source
    assert "_bounded_probe_run" not in source


@pytest.mark.skipif(os.name != "nt", reason="Windows Kimi argv profile contract")
def test_kimi_profile_accepts_only_fixed_acp_transport(tmp_path: Path) -> None:
    module = _load_runner()
    owner = module.ProcessRunnerV1()
    neutral = tmp_path / "neutral root-Москва"
    neutral.mkdir()
    prompt = neutral / "prompt instructions.md"
    prompt.write_text("facts only\nGATE: PASS\n", encoding="utf-8")
    executable = _fake_kimi(module, tmp_path / "kimi.exe")
    request = _request(
        module,
        owner,
        _kimi_argv(module, executable, prompt),
        module.KimiWindowsProfileV1.profile_id,
        cwd=neutral,
    )

    lifecycle, admission, launch_owner = _admit(module, owner, request)
    try:
        assert admission.profile_id == "kimi-acp-one-shot-v1"
        assert admission.probe_kind == "kimi-acp-one-shot-v1"
        assert admission.prompt_file_canonical is None
        assert admission.prompt_file_identity is None
        assert admission.prompt_file_sha256 is None
        owner.windows_argv_admission_owner.consume(
            lifecycle, request, admission, launch_owner
        )
    finally:
        _release(owner, lifecycle)


@pytest.mark.skipif(os.name != "nt", reason="Windows Kimi argv profile contract")
@pytest.mark.parametrize(
    "mutate",
    (
        lambda argv: (argv[0], "ACP"),
        lambda argv: (*argv, "--extra"),
        lambda argv: (argv[0], "--help"),
        lambda argv: (argv[0], "acp", "--login"),
    ),
)
def test_kimi_profile_rejects_argv_variants_without_probe(tmp_path: Path, mutate) -> None:
    module = _load_runner()
    owner = module.ProcessRunnerV1()
    neutral = tmp_path / "neutral"
    neutral.mkdir()
    prompt = neutral / "prompt.md"
    prompt.write_text("GATE: PASS\n", encoding="utf-8")
    executable = _fake_kimi(module, tmp_path / "kimi.exe")
    request = _request(
        module,
        owner,
        tuple(mutate(_kimi_argv(module, executable, prompt))),
        module.KimiWindowsProfileV1.profile_id,
        cwd=neutral,
    )
    lifecycle = owner._begin_lifecycle()
    try:
        launch_owner = module._acquire_executable_launch_owner(
            request.resolved_executable, lifecycle, windows_api=owner._windows_api
        )
        with pytest.raises(module.ProcessSupervisionError) as caught:
            owner.windows_argv_admission_owner.admit(
                lifecycle, request, launch_owner
            )
        assert caught.value.failure_id == "PSV1-ARGV-ATTESTATION"
    finally:
        _release(owner, lifecycle)


@pytest.mark.skipif(os.name != "nt", reason="Windows Kimi argv profile contract")
def test_kimi_profile_rejects_marker_only_file_when_expected_binding_differs(tmp_path: Path) -> None:
    module = _load_runner()
    owner = module.ProcessRunnerV1()
    neutral = tmp_path / "neutral"
    neutral.mkdir()
    prompt = neutral / "prompt.md"
    prompt.write_text("GATE: PASS\n", encoding="utf-8")
    executable = _fake_kimi(
        module,
        tmp_path / "kimi.exe",
        b'KIMI_BUILD_INFO = {\n\t\tversion: optionalBuildString("0.38.0"),\n\t\tchannel:',
    )
    request = _request(
        module,
        owner,
        _kimi_argv(module, executable, prompt),
        module.KimiWindowsProfileV1.profile_id,
        cwd=neutral,
        expected_executable_binding=module.ExecutableBindingV1(
            str(executable.resolve()), executable.stat().st_size, "0" * 64
        ),
    )
    lifecycle = owner._begin_lifecycle()
    try:
        launch_owner = module._acquire_executable_launch_owner(
            request.resolved_executable, lifecycle, windows_api=owner._windows_api
        )
        with pytest.raises(module.ProcessSupervisionError) as caught:
            owner.windows_argv_admission_owner.admit(
                lifecycle, request, launch_owner
            )
        assert caught.value.failure_id == "PSV1-EXECUTABLE-UNRESOLVED"
    finally:
        _release(owner, lifecycle)


@pytest.mark.skipif(os.name != "nt", reason="Windows Kimi argv profile contract")
def test_kimi_profile_rejects_argv_mutation_between_admit_and_consume(tmp_path: Path) -> None:
    module = _load_runner()
    owner = module.ProcessRunnerV1()
    neutral = tmp_path / "neutral"
    neutral.mkdir()
    prompt = neutral / "prompt.md"
    prompt.write_text("GATE: PASS\n", encoding="utf-8")
    executable = _fake_kimi(module, tmp_path / "kimi.exe")
    request = _request(
        module,
        owner,
        _kimi_argv(module, executable, prompt),
        module.KimiWindowsProfileV1.profile_id,
        cwd=neutral,
    )
    lifecycle, admission, launch_owner = _admit(module, owner, request)
    try:
        changed = dataclasses.replace(
            request, argv=(request.argv[0], "--help")
        )
        with pytest.raises(module.ProcessSupervisionError) as caught:
            owner.windows_argv_admission_owner.consume(
                lifecycle, changed, admission, launch_owner
            )
        assert caught.value.failure_id == "PSV1-ARGV-ATTESTATION"
    finally:
        _release(owner, lifecycle)


@pytest.mark.skipif(os.name != "nt", reason="Windows worker image binding")
def test_worker_rejects_replaced_interpreter_at_same_path(tmp_path, monkeypatch):
    image = tmp_path.resolve() / "python.exe"
    image.write_bytes(b"fixture only")
    monkeypatch.setattr(sys, "executable", str(image))
    module = _load_runner()
    assert module.SdkWorkerWindowsProfileV1.build_argv()[0] == str(image)
    # Reject a redirect on the executable even if it resolves to the pinned image.
    link = image.with_name("alias.exe")
    with monkeypatch.context() as patch:
        from types import SimpleNamespace
        leaf = SimpleNamespace(st_mode=image.stat().st_mode, st_file_attributes=0x400)
        original, resolve = Path.lstat, Path.resolve
        patch.setattr(Path, "lstat", lambda path: leaf if path == link else original(path))
        patch.setattr(Path, "resolve", lambda path, **kw: image if path == link else resolve(path, **kw))
        patch.setattr(sys, "executable", str(link))
        assert not module.is_current_python_image(image)
    replacement = image.with_name("another.exe")
    replacement.write_bytes(image.read_bytes())
    replacement.replace(image)
    for build in (module.SdkWorkerWindowsProfileV1.build_argv,
                  module.SdkWorkerWindowsProfileV1.build_metadata_probe_argv):
        with pytest.raises(module.ProcessSupervisionError) as error:
            build()
        assert error.value.failure_id == "PSV1-EXECUTABLE-UNRESOLVED"


@pytest.mark.skipif(os.name != "nt", reason="real Windows argv probe contract")
def test_python_profile_uses_real_child_json_argv_echo() -> None:
    """A real child, not the request builder, must establish Python argv equality."""

    module = _load_runner()
    owner = module.ProcessRunnerV1()
    argv = (
        str(Path(sys.executable).resolve()),
        str(CHILD),
        "identity",
        "",
        "two words",
        'quote"inside',
        'backslashes\\before"quote',
        "C:\\path with space\\",
        "Москва-测试",
    )
    request = _request(module, owner, argv, "python-validator-json-echo-v1")

    lifecycle, admission, _launch_owner = _admit(module, owner, request)
    try:
        assert admission.profile_id == "python-validator-json-echo-v1"
        assert admission.probe_kind == "python-json-argv-echo-v1"
        assert admission.probe_requested_argv_sha256 == admission.probe_observed_argv_sha256
        assert admission.actual_argv_sha256 == module._json_argv_sha256(request.argv)
        assert admission.run_token_sha256 == lifecycle.token.sha256
    finally:
        _release(owner, lifecycle)


@pytest.mark.skipif(os.name != "nt", reason="real Windows argv probe contract")
def test_git_profile_uses_real_rev_parse_sq_quote_probe() -> None:
    """Git admission must parse Git's child-produced sq-quote result exactly."""

    located = shutil.which("git")
    if located is None:
        pytest.skip("Git executable is unavailable")
    module = _load_runner()
    owner = module.ProcessRunnerV1()
    argv = (
        str(Path(located).resolve()),
        "-C",
        str(ROOT),
        "status",
        "--short",
        "--",
        "two words",
        'quote"inside',
        "C:\\path with space\\",
        "Москва-测试",
    )
    request = _request(module, owner, argv, "git-rev-parse-sq-quote-v1")

    lifecycle, admission, _launch_owner = _admit(module, owner, request)
    try:
        assert admission.profile_id == "git-rev-parse-sq-quote-v1"
        assert admission.probe_kind == "git-rev-parse-sq-quote-v1"
        assert admission.probe_requested_argv_sha256 == admission.probe_observed_argv_sha256
    finally:
        _release(owner, lifecycle)


@pytest.mark.skipif(os.name != "nt", reason="Windows argv profile contract")
@pytest.mark.parametrize(
    "profile_id",
    (
        "codex-native-safe-v1",
        "claude-native-safe-v1",
        "kimi-native-safe-v1",
        "grok-native-safe-v1",
        "unknown-native-v1",
        None,
    ),
)
def test_unavailable_profiles_deny_without_probe(
    monkeypatch: pytest.MonkeyPatch, profile_id: str | None
) -> None:
    """Every native, unknown, and missing profile creates no child process."""

    module = _load_runner()
    calls = []
    monkeypatch.setattr(module.subprocess, "run", lambda *_a, **_k: calls.append(1))
    owner = module.ProcessRunnerV1()
    request = _request(
        module,
        owner,
        (str(Path(sys.executable).resolve()), str(CHILD), "identity"),
        profile_id,
    )
    lifecycle = owner._begin_lifecycle()
    try:
        launch_owner = module._acquire_executable_launch_owner(
            request.resolved_executable, lifecycle, windows_api=owner._windows_api
        )
        with pytest.raises(module.ProcessSupervisionError) as caught:
            owner.windows_argv_admission_owner.admit(
                lifecycle, request, launch_owner
            )
        assert caught.value.failure_id == "PSV1-ARGV-CODEC-UNSUPPORTED"
        assert calls == []
    finally:
        _release(owner, lifecycle)


@pytest.mark.skipif(os.name != "nt", reason="Windows declared parser contract")
def test_generic_contract_admission_has_no_child_observation_and_rejects_forgery() -> None:
    module = _load_runner()
    owner = module.ProcessRunnerV1()
    executable = str(Path(sys.executable).resolve())
    contract = module.accept_windows_parser_contract(
        family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
        basis="trusted test integration declares the Python wide CRT parser",
        origin="installed-integration",
    )
    request = dataclasses.replace(
        _request(module, owner, (executable, "-c", "pass", "two words"),
                 "native-parser-contract-v1", expected_executable_binding=None),
        windows_parser_contract=contract,
    )
    lifecycle, admission, launch_owner = _admit(module, owner, request)
    try:
        assert admission.probe_kind == "parser-contract-v1"
        assert admission.probe_requested_argv_sha256 is None
        assert admission.probe_observed_argv_sha256 is None
        assert admission._child_evidence_seal is None
        assert admission.executable_binding == launch_owner.binding
        forged = dataclasses.replace(
            admission, probe_observed_argv_sha256=admission.actual_argv_sha256
        )
        with pytest.raises(module.ProcessSupervisionError) as caught:
            owner.windows_argv_admission_owner.consume(lifecycle, request, forged, launch_owner)
        assert caught.value.failure_id == "PSV1-ARGV-ATTESTATION"
        owner.windows_argv_admission_owner.consume(lifecycle, request, admission, launch_owner)
        with pytest.raises(module.ProcessSupervisionError):
            owner.windows_argv_admission_owner.consume(lifecycle, request, admission, launch_owner)
    finally:
        _release(owner, lifecycle)
        owner.close()


@pytest.mark.skipif(os.name != "nt", reason="Windows held executable preflight")
def test_native_preparation_reuses_one_owner_and_exact_arguments(monkeypatch) -> None:
    module = _load_runner()
    owner = module.ProcessRunnerV1()
    executable = str(Path(sys.executable).resolve())
    contract = module.accept_windows_parser_contract(
        family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
        basis="trusted test integration declares the Python wide CRT parser",
        origin="installed-integration",
    )
    argv = (executable, "-c", "import json,sys;print(json.dumps(sys.argv[1:]))",
            "", "two words", 'quote"inside', "Москва-😀")
    deadline = time.monotonic() + 10.0
    prepared = owner.prepare_native_windows_launch(
        argv=argv, deadline_monotonic=deadline, parser_contract=contract
    )
    monkeypatch.setattr(module, "_acquire_executable_launch_owner",
                        lambda *_a, **_k: pytest.fail("second executable acquisition"))
    request = dataclasses.replace(
        _request(module, owner, argv, "native-parser-contract-v1",
                 expected_executable_binding=None),
        deadline_monotonic=deadline, windows_parser_contract=contract,
    )
    result = owner.run(request, prepared_native_launch=prepared)
    assert result.outcome == "success"
    assert result.target_exit_code == 0
    assert result.resources_closed and result.tree.tree_empty
    assert json.loads(request.capture_sink_binding.bytes_for("stdout")) == list(argv[3:])
    prepared.close()
    assert owner.close().unsettled_run_token_sha256 == ()


@pytest.mark.skipif(os.name != "nt", reason="Windows native preparation ownership")
@pytest.mark.parametrize("check", ("immutable", "idle-close"))
def test_native_preparation_baseline_is_immutable_and_idle_close_releases_handles(monkeypatch, check) -> None:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    module = _load_runner()
    monkeypatch.setattr(module, "RUNNER_CLOSE_TIMEOUT_SECONDS", 0.15)
    owner = module.ProcessRunnerV1()
    executable = str(Path(sys.executable).resolve())
    contract = module.accept_windows_parser_contract(
        family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
        basis="trusted test integration declares the Python wide CRT parser",
        origin="installed-integration",
    )
    argv = (executable, "-c", "pass", "original")
    prepared = owner.prepare_native_windows_launch(
        argv=argv, deadline_monotonic=time.monotonic() + 60, parser_contract=contract
    )
    held = prepared.executable_owner
    handles = [msvcrt.get_osfhandle(held.descriptor), *held.parent_handles]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetHandleInformation.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetHandleInformation.restype = wintypes.BOOL
    flags = wintypes.DWORD()
    assert handles and all(kernel.GetHandleInformation(handle, ctypes.byref(flags)) for handle in handles)
    try:
        if check == "immutable":
            for field, value in (
                ("argv", (*argv[:-1], "changed")),
                ("deadline_monotonic", prepared.deadline_monotonic + 30),
                ("parser_contract", dataclasses.replace(contract, basis="changed basis")),
            ):
                with pytest.raises(dataclasses.FrozenInstanceError):
                    setattr(prepared, field, value)
        started = time.monotonic()
        result = owner.close()
        assert result.outcome == "closed" and result.unsettled_run_token_sha256 == ()
        assert time.monotonic() - started < 0.15
        assert held.descriptor == -1 and not held.parent_handles
        assert not any(kernel.GetHandleInformation(handle, ctypes.byref(flags)) for handle in handles)
        assert prepared.lifecycle.observation.resources_closed
        assert not owner._active and prepared.lifecycle.wait_settled(time.monotonic())
        prepared.close()
        assert owner.close().outcome == "closed"
    finally:
        # Failed pre-fix observations still release this fixture's retained owners.
        held.close()
        owner._release_lifecycle(prepared.lifecycle)


@pytest.mark.skipif(os.name != "nt", reason="Windows immutable generic request")
def test_native_idle_cleanup_precedes_other_lifecycle_wait_and_preserves_uncertainty(monkeypatch) -> None:
    module = _load_runner()
    monkeypatch.setattr(module, "RUNNER_CLOSE_TIMEOUT_SECONDS", 0.15)
    owner = module.ProcessRunnerV1()
    # Controlled unsettled non-preparation lifetime; no task or worker exists in this fixture.
    other = owner._begin_lifecycle()
    executable = str(Path(sys.executable).resolve())
    contract = module.accept_windows_parser_contract(
        family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
        basis="trusted test integration declares the Python wide CRT parser",
        origin="installed-integration",
    )
    prepared = owner.prepare_native_windows_launch(
        argv=(executable, "-c", "pass"), deadline_monotonic=time.monotonic() + 60,
        parser_contract=contract,
    )
    try:
        result = owner.close()
        assert result.outcome == "failed-unsettled"
        assert result.unsettled_run_token_sha256 == (other.token.sha256,)
        assert prepared.lifecycle.token.sha256 in result.settled_run_token_sha256
        assert prepared.executable_owner.descriptor == -1 and not prepared.executable_owner.parent_handles
        assert prepared.lifecycle.observation.resources_closed
    finally:
        prepared.executable_owner.close()
        other.finalize_once(time.monotonic() + 1)
        owner._release_lifecycle(other)


@pytest.mark.skipif(os.name != "nt", reason="Windows native cleanup uncertainty")
def test_native_preparation_failed_close_remains_unsettled(monkeypatch) -> None:
    module = _load_runner()
    owner = module.ProcessRunnerV1()
    executable = str(Path(sys.executable).resolve())
    contract = module.accept_windows_parser_contract(
        family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
        basis="trusted test integration declares the Python wide CRT parser",
        origin="installed-integration",
    )
    prepared = owner.prepare_native_windows_launch(
        argv=(executable, "-c", "pass"), deadline_monotonic=time.monotonic() + 60,
        parser_contract=contract,
    )
    held = prepared.executable_owner
    close = held.close
    prepared.lifecycle.transfer_resource(
        "executable-launch:task",
        lambda *_a: (_ for _ in ()).throw(OSError("synthetic close failure")), state="OWNED",
    )
    try:
        with pytest.raises(module.ProcessSupervisionError) as caught:
            prepared.close()
        assert caught.value.failure_id == "PSV1-RESOURCE-CLOSE"
        assert held.descriptor >= 0 and held.parent_handles
        assert not prepared.lifecycle.observation.resources_closed
        assert not prepared.lifecycle.wait_settled(time.monotonic())
        assert owner._active[prepared.lifecycle.token] is prepared.lifecycle
    finally:
        # Creator-retained fixture cleanup; the failed product observation is preserved.
        close()


@pytest.mark.skipif(os.name != "nt", reason="Windows immutable generic request")
def test_generic_contract_refuses_list_backed_argv_before_acquisition(monkeypatch) -> None:
    module = _load_runner()
    owner = module.ProcessRunnerV1()
    executable = str(Path(sys.executable).resolve())
    contract = module.accept_windows_parser_contract(
        family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
        basis="trusted test integration declares the Python wide CRT parser",
        origin="installed-integration",
    )
    request = dataclasses.replace(
        _request(module, owner, (executable, "-c", "pass"), "native-parser-contract-v1",
                 expected_executable_binding=None),
        argv=[executable, "-c", "pass"], windows_parser_contract=contract,
    )
    monkeypatch.setattr(module, "_acquire_executable_launch_owner",
                        lambda *_a, **_k: pytest.fail("mutable argv acquired an executable"))
    result = owner.run(request)
    assert result.failure_id == "PSV1-REQUEST-INVALID" and result.target_exit_code is None
    assert result.resources_closed and owner.close().unsettled_run_token_sha256 == ()


@pytest.mark.skipif(os.name != "nt", reason="Windows native preflight failures")
@pytest.mark.parametrize("path", ("cancel-idle", "expire-idle", "interrupt-admission", "consumed-close", "cancel-consumed", "copied-baseline"))
def test_native_preparation_terminal_paths_keep_one_cleanup_owner(monkeypatch, path) -> None:
    module = _load_runner()
    owner = module.ProcessRunnerV1()
    executable = str(Path(sys.executable).resolve())
    contract = module.accept_windows_parser_contract(
        family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
        basis="trusted test integration declares the Python wide CRT parser",
        origin="installed-integration",
    )
    argv = (executable, "-c", "print('original')")
    deadline = time.monotonic() + (0.1 if path == "expire-idle" else 5)
    prepared = owner.prepare_native_windows_launch(
        argv=argv, deadline_monotonic=deadline, parser_contract=contract
    )
    request = dataclasses.replace(
        _request(module, owner, argv, "native-parser-contract-v1", expected_executable_binding=None),
        deadline_monotonic=deadline, windows_parser_contract=contract,
    )
    if path == "cancel-idle":
        prepared.lifecycle.request_cancel()
    elif path == "expire-idle":
        time.sleep(max(0, deadline - time.monotonic()) + 0.01)
    elif path == "interrupt-admission":
        def interrupt(*_a, **_k):
            raise KeyboardInterrupt("synthetic admission interruption")
        monkeypatch.setattr(owner.windows_argv_admission_owner, "admit", interrupt)
    elif path == "copied-baseline":
        argv = (*argv[:-1], "print('changed')")
        prepared = dataclasses.replace(prepared, argv=argv, deadline_monotonic=deadline + 30)
        request = dataclasses.replace(request, argv=argv, deadline_monotonic=deadline + 30)
    else:
        original = module._WindowsBackendV1.run
        def run(backend, *args, **kwargs):
            prepared.close()
            assert prepared.executable_owner.descriptor >= 0
            assert prepared.executable_owner.parent_handles
            assert not prepared.lifecycle.wait_settled(time.monotonic())
            replay = owner.run(request, prepared_native_launch=prepared)
            assert replay.failure_id == "PSV1-ARGV-ATTESTATION"
            assert prepared.executable_owner.descriptor >= 0
            if path == "cancel-consumed":
                prepared.lifecycle.request_cancel()
            return original(backend, *args, **kwargs)
        monkeypatch.setattr(module._WindowsBackendV1, "run", run)
    try:
        if path == "interrupt-admission":
            with pytest.raises(KeyboardInterrupt, match="synthetic admission"):
                owner.run(request, prepared_native_launch=prepared)
        else:
            result = owner.run(request, prepared_native_launch=prepared)
            assert result.resources_closed and not result.cleanup_uncertain and result.tree.tree_empty
            if path in {"cancel-idle", "cancel-consumed"}:
                assert result.failure_id == "PSV1-CANCELLED" and result.cancelled
            elif path == "expire-idle":
                assert result.failure_id == "PSV1-REQUEST-INVALID" and result.target_exit_code is None
            elif path == "copied-baseline":
                assert result.failure_id == "PSV1-ARGV-ATTESTATION" and result.target_exit_code is None
                assert not prepared.used and prepared.executable_owner.descriptor >= 0
                prepared.close()
            else:
                assert result.outcome == "success" and result.target_exit_code == 0
                assert request.capture_sink_binding.bytes_for("stdout").strip() == b"original"
        assert prepared.executable_owner.descriptor == -1 and not prepared.executable_owner.parent_handles
        assert prepared.lifecycle.observation.resources_closed and not owner._active
        assert owner.close().unsettled_run_token_sha256 == ()
    finally:
        prepared.executable_owner.close()
        owner._release_lifecycle(prepared.lifecycle)


@pytest.mark.skipif(os.name != "nt", reason="Windows native preflight failures")
def test_native_preflight_rejects_missing_tampered_and_unrepresentable_inputs() -> None:
    module = _load_runner()
    executable = str(Path(sys.executable).resolve())
    contract = module.accept_windows_parser_contract(
        family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
        basis="trusted test integration declares the Python wide CRT parser",
        origin="installed-integration",
    )
    owner = module.ProcessRunnerV1()
    bad_contract = dataclasses.replace(contract, origin="task-config")
    cases = (
        ((executable, "safe"), None, None, "PSV1-ARGV-CODEC-UNSUPPORTED"),
        ((executable, "safe"), bad_contract, None, "PSV1-ARGV-ATTESTATION"),
        ((executable, "bad\0value"), contract, None, "PSV1-REQUEST-INVALID"),
        ((executable, "\ud800"), contract, None, "PSV1-REQUEST-INVALID"),
        ((executable, "x" * module.MAX_WINDOWS_COMMAND_LINE_UNITS),
         contract, None, "PSV1-REQUEST-INVALID"),
        ((executable, "safe"), contract,
         module.ExecutableBindingV1(executable, 1, "0" * 64),
         "PSV1-EXECUTABLE-UNRESOLVED"),
    )
    for argv, declaration, expected, failure_id in cases:
        with pytest.raises(module.ProcessSupervisionError) as caught:
            owner.prepare_native_windows_launch(
                argv=argv, deadline_monotonic=time.monotonic() + 5,
                parser_contract=declaration,
                expected_executable_binding=expected,
            )
        assert caught.value.failure_id == failure_id
    assert owner.close().unsettled_run_token_sha256 == ()


@pytest.mark.skipif(os.name != "nt", reason="Windows native preparation mutation")
def test_native_preparation_rejects_changed_argv_before_create(monkeypatch) -> None:
    module = _load_runner()
    owner = module.ProcessRunnerV1()
    executable = str(Path(sys.executable).resolve())
    contract = module.accept_windows_parser_contract(
        family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
        basis="trusted test integration declares the Python wide CRT parser",
        origin="installed-integration",
    )
    argv = (executable, "-c", "pass")
    deadline = time.monotonic() + 5
    prepared = owner.prepare_native_windows_launch(
        argv=argv, deadline_monotonic=deadline, parser_contract=contract
    )
    monkeypatch.setattr(module._WindowsBackendV1, "run",
                        lambda *_a, **_k: pytest.fail("task creation after mutation"))
    request = dataclasses.replace(
        _request(module, owner, argv, "native-parser-contract-v1",
                 expected_executable_binding=None),
        argv=(*argv, "changed"), deadline_monotonic=deadline,
        windows_parser_contract=contract,
    )
    result = owner.run(request, prepared_native_launch=prepared)
    assert result.failure_id == "PSV1-ARGV-ATTESTATION"
    assert result.target_exit_code is None
    assert result.resources_closed
    assert owner.close().unsettled_run_token_sha256 == ()


@pytest.mark.skipif(os.name != "nt", reason="Windows native parser family")
def test_declared_family_roundtrip_uses_real_rust_parser_when_available(tmp_path: Path) -> None:
    compiler = shutil.which("rustc")
    if compiler is None:
        pytest.skip("Rust compiler unavailable; native fixture is optional")
    module = _load_runner()
    directory = tmp_path / "native parser fixture"
    directory.mkdir()
    executable = directory / "argv echo.exe"
    source = (
        "use std::os::windows::ffi::OsStrExt;\n"
        "fn main() { for arg in std::env::args_os() {\n"
        "for unit in arg.encode_wide() { print!(\"{unit:04x}\"); }\n"
        "println!(); } }\n"
    )
    compiled = subprocess.run(
        [compiler, "-", "--crate-name", "argv_echo", "-o", str(executable)],
        input=source, text=True, capture_output=True, timeout=30,
    )
    assert compiled.returncode == 0, compiled.stderr
    contract = module.accept_windows_parser_contract(
        family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
        basis="trusted fixture declares installed Rust std Windows argv parser",
        origin="installed-integration",
    )
    owner = module.ProcessRunnerV1()
    variable = ("", "two words", "tab\tinside", 'quote"inside',
                "C:\\path with space\\", 'slashes\\\"quote', "Москва-😀",
                "line\nbreak", "& | ; < > % !")
    argv = (str(executable), *variable)
    deadline = time.monotonic() + 10
    prepared = owner.prepare_native_windows_launch(
        argv=argv, deadline_monotonic=deadline, parser_contract=contract
    )
    request = dataclasses.replace(
        _request(module, owner, argv, "native-parser-contract-v1",
                 expected_executable_binding=None),
        deadline_monotonic=deadline, windows_parser_contract=contract,
    )
    sink = request.capture_sink_binding
    result = owner.run(request, prepared_native_launch=prepared)
    assert result.outcome == "success"
    assert result.resources_closed and result.tree.tree_empty
    received = []
    for encoded in sink.bytes_for("stdout").decode("ascii").splitlines():
        wide = b"".join(
            int(encoded[index:index + 4], 16).to_bytes(2, "little")
            for index in range(0, len(encoded), 4)
        )
        received.append(wide.decode("utf-16-le"))
    assert os.path.normcase(received[0]) == os.path.normcase(str(executable))
    assert tuple(received[1:]) == variable
    assert owner.close().unsettled_run_token_sha256 == ()


@pytest.mark.skipif(os.name != "nt", reason="Windows argv admission consume contract")
def test_create_owner_rejects_forged_stale_cross_run_and_mismatched_admissions() -> None:
    """Only the exact opaque admission from this run/request may reach creation."""

    module = _load_runner()
    owner = module.ProcessRunnerV1()
    request = _request(
        module,
        owner,
        (str(Path(sys.executable).resolve()), str(CHILD), "identity"),
        "python-validator-json-echo-v1",
    )
    lifecycle, admission, launch_owner = _admit(module, owner, request)
    calls = []
    create_owner = module.WindowsCreateOwnerV1(
        owner.windows_argv_admission_owner,
        request,
        lambda: calls.append("create") or "created",
        launch_owner,
    )
    mutations = (
        (
            dataclasses.replace(admission, _seal=object()),
            "PSV1-ARGV-ATTESTATION",
            "request-validation",
        ),
        (
            dataclasses.replace(
                admission, expires_at_monotonic=time.monotonic() - 1.0
            ),
            "PSV1-DEADLINE",
            "deadline",
        ),
        (
            dataclasses.replace(admission, run_token_sha256="0" * 64),
            "PSV1-ARGV-ATTESTATION",
            "request-validation",
        ),
        (
            dataclasses.replace(admission, resolved_executable_identity="0" * 64),
            "PSV1-ARGV-ATTESTATION",
            "request-validation",
        ),
        (
            dataclasses.replace(admission, resolved_executable_version="0" * 64),
            "PSV1-ARGV-ATTESTATION",
            "request-validation",
        ),
        (
            dataclasses.replace(admission, profile_id="git-rev-parse-sq-quote-v1"),
            "PSV1-ARGV-ATTESTATION",
            "request-validation",
        ),
        (
            dataclasses.replace(admission, actual_argv_shape_sha256="0" * 64),
            "PSV1-ARGV-ATTESTATION",
            "request-validation",
        ),
        (
            dataclasses.replace(
                admission,
                probe_observed_argv_sha256=admission.probe_requested_argv_sha256,
                _child_evidence_seal=object(),
            ),
            "PSV1-ARGV-ATTESTATION",
            "request-validation",
        ),
    )
    try:
        for invalid, failure_id, terminal_stage in mutations:
            with pytest.raises(module.ProcessSupervisionError) as caught:
                create_owner.create_task(lifecycle, request, invalid)
            assert caught.value.failure_id == failure_id
            assert caught.value.terminal_stage == terminal_stage
        changed_request = dataclasses.replace(request, argv=(*request.argv, "changed"))
        with pytest.raises(module.ProcessSupervisionError):
            create_owner.create_task(lifecycle, changed_request, admission)
        assert calls == []
        assert create_owner.create_task(lifecycle, request, admission) == "created"
        assert calls == ["create"]
    finally:
        _release(owner, lifecycle)


@pytest.mark.skipif(os.name != "nt", reason="Windows internal probe lifecycle")
def test_probe_preserves_original_task_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Admission never replaces or extends the caller's absolute deadline."""

    module = _load_runner()
    owner = module.ProcessRunnerV1()
    request = _request(
        module,
        owner,
        (str(Path(sys.executable).resolve()), str(CHILD), "identity"),
        "python-validator-json-echo-v1",
    )
    original_deadline = request.deadline_monotonic
    observed: list[float] = []

    def backend(task_request, _lifecycle, _validated_cwd, _launch_owner):
        observed.append(task_request.deadline_monotonic)
        return module._request_failure(
            task_request,
            module.ProcessSupervisionError("PSV1-INTERNAL", "execution"),
            time.monotonic(),
        )

    owner._backend_factory = lambda *_args: backend
    owner.run(request)

    assert observed == [original_deadline]


@pytest.mark.skipif(os.name != "nt", reason="Windows admission expiry classification")
def test_successful_probe_then_pre_task_expiry_is_typed_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Expiry at task consume is DEADLINE/timed_out and never starts the task."""

    module = _load_runner()
    owner = module.ProcessRunnerV1()
    marker = tmp_path / "task-started.txt"
    request = _request(
        module,
        owner,
        (
            str(Path(sys.executable).resolve()),
            str(CHILD),
            "marker",
            "--marker",
            str(marker),
        ),
        "python-validator-json-echo-v1",
    )
    original_deadline = request.deadline_monotonic
    real_monotonic = module.time.monotonic

    class OneShotClock:
        expire_next = False

        def __call__(self) -> float:
            if self.expire_next:
                self.expire_next = False
                return original_deadline + 1.0
            return real_monotonic()

    clock = OneShotClock()
    original_create_task = module.WindowsCreateOwnerV1.create_task

    def expire_before_consume(create_owner, lifecycle, task_request, admission):
        clock.expire_next = True
        return original_create_task(
            create_owner, lifecycle, task_request, admission
        )

    monkeypatch.setattr(module.time, "monotonic", clock)
    monkeypatch.setattr(
        module.WindowsCreateOwnerV1,
        "create_task",
        expire_before_consume,
    )

    result = owner.run(request)

    assert request.deadline_monotonic == original_deadline
    assert result.failure_id == "PSV1-DEADLINE"
    assert result.terminal_stage == "deadline"
    assert result.timed_out is True
    assert result.target_exit_code is None
    assert result.tree.tree_empty
    assert result.resources_closed
    assert not marker.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows internal probe lifecycle")
def test_slow_probe_respects_original_deadline_and_never_starts_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slow probe is killed and settled without borrowing a fresh timeout."""

    module = _load_runner()
    monkeypatch.setattr(
        module,
        "_PYTHON_ARGV_ECHO_HELPER",
        "import time;time.sleep(60)",
    )
    owner = module.ProcessRunnerV1()
    marker = tmp_path / "task-started.txt"
    request = _request(
        module,
        owner,
        (
            str(Path(sys.executable).resolve()),
            str(CHILD),
            "marker",
            "--marker",
            str(marker),
        ),
        "python-validator-json-echo-v1",
    )
    request = dataclasses.replace(
        request, deadline_monotonic=time.monotonic() + 0.25
    )

    started = time.monotonic()
    result = owner.run(request)

    assert time.monotonic() - started < 5.0
    assert result.failure_id == "PSV1-DEADLINE"
    assert result.tree.tree_empty
    assert result.resources_closed
    assert not marker.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows internal probe lifecycle")
def test_probe_capture_cap_is_active_and_reaps_before_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The 64 KiB probe cap terminates output instead of retaining full capture."""

    module = _load_runner()
    monkeypatch.setattr(
        module,
        "_PYTHON_ARGV_ECHO_HELPER",
        "import sys,time;sys.stdout.buffer.write(b'x'*65537);"
        "sys.stdout.buffer.flush();time.sleep(60)",
    )
    owner = module.ProcessRunnerV1()
    marker = tmp_path / "task-started.txt"
    request = _request(
        module,
        owner,
        (
            str(Path(sys.executable).resolve()),
            str(CHILD),
            "marker",
            "--marker",
            str(marker),
        ),
        "python-validator-json-echo-v1",
    )

    result = owner.run(request)

    assert result.failure_id == "PSV1-CAPTURE-LIMIT"
    assert result.tree.tree_empty
    assert result.resources_closed
    assert not marker.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows internal probe lifecycle")
def test_nonzero_probe_preserves_child_failure_evidence_and_never_starts_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A clean nonzero probe exit returns its settled evidence, not a generic shell."""

    module = _load_runner()
    monkeypatch.setattr(
        module,
        "_PYTHON_ARGV_ECHO_HELPER",
        "import sys;sys.exit(23)",
    )
    owner = module.ProcessRunnerV1()
    marker = tmp_path / "task-started.txt"
    request = _request(
        module,
        owner,
        (
            str(Path(sys.executable).resolve()),
            str(CHILD),
            "marker",
            "--marker",
            str(marker),
        ),
        "python-validator-json-echo-v1",
    )

    result = owner.run(request)

    assert result.outcome == "child-failure"
    assert result.failure_id is None
    assert result.target_exit_code == 23
    assert result.tree.backend == "windows-job-v1"
    assert result.tree.ownership_confirmed
    assert result.tree.tree_empty
    assert result.tree.direct_reaped
    assert result.resources_closed
    assert result.policy_id == "windows-internal-argv-probe-v1"
    assert result.stdout.observed_bytes == 0
    assert result.stderr.observed_bytes == 0
    assert not result.stdout.truncated
    assert not result.stderr.truncated
    assert not marker.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows internal probe settlement")
@pytest.mark.parametrize("case", ("resource-uncertain", "tree-nonempty", "truncated"))
def test_ineligible_probe_settlement_preserves_original_evidence_and_zero_task(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    """Ineligible settled probe evidence crosses the private handoff unchanged."""

    module = _load_runner()
    owner = module.ProcessRunnerV1()
    marker = tmp_path / "task-started.txt"
    request = _request(
        module,
        owner,
        (
            str(Path(sys.executable).resolve()),
            str(CHILD),
            "marker",
            "--marker",
            str(marker),
        ),
        "python-validator-json-echo-v1",
    )
    expected_tree_empty = case != "tree-nonempty"
    expected_resources_closed = case != "resource-uncertain"
    expected_uncertain = case == "resource-uncertain"
    expected_truncated = case == "truncated"
    expected_cleanup = (
        ("PSV1-RESOURCE-CLOSE",) if case == "resource-uncertain" else ()
    )

    def ineligible_result(_lifecycle, probe_request, _admission):
        base = module._request_failure(
            probe_request,
            module.ProcessSupervisionError("PSV1-INTERNAL", "execution"),
            time.monotonic(),
        )
        stdout = (
            module.StreamObservationV1(
                65537,
                65536,
                True,
                b"x",
                b"y",
                "d" * 64,
                "e" * 64,
            )
            if expected_truncated
            else module._empty_stream()
        )
        return dataclasses.replace(
            base,
            outcome="success",
            failure_id=None,
            terminal_stage="completed",
            target_exit_code=0,
            stdout=stdout,
            tree=module.TreeObservationV1(
                "windows-job-v1",
                True,
                "EMPTY" if expected_tree_empty else "NONEMPTY",
                expected_tree_empty,
                True,
                True,
                True,
            ),
            resources_closed=expected_resources_closed,
            cleanup_uncertain=expected_uncertain,
            cleanup_issues=expected_cleanup,
            policy_id="windows-internal-argv-probe-v1",
        )

    monkeypatch.setattr(
        owner.windows_argv_admission_owner,
        "_run_internal_probe",
        ineligible_result,
    )

    result = owner.run(request)

    assert result.outcome == "success"
    assert result.failure_id is None
    assert result.target_exit_code == 0
    assert result.tree.backend == "windows-job-v1"
    assert result.tree.tree_empty is expected_tree_empty
    assert result.resources_closed is expected_resources_closed
    assert result.cleanup_uncertain is expected_uncertain
    assert result.cleanup_issues == expected_cleanup
    assert result.stdout.truncated is expected_truncated
    assert result.stdout.observed_bytes == (65537 if expected_truncated else 0)
    assert result.policy_id == "windows-internal-argv-probe-v1"
    assert not marker.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows internal probe content")
def test_fully_settled_probe_content_mismatch_remains_argv_attestation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only eligible settlement reaches content parsing; malformed echo stays typed."""

    module = _load_runner()
    owner = module.ProcessRunnerV1()
    marker = tmp_path / "task-started.txt"
    request = _request(
        module,
        owner,
        (
            str(Path(sys.executable).resolve()),
            str(CHILD),
            "marker",
            "--marker",
            str(marker),
        ),
        "python-validator-json-echo-v1",
    )

    def eligible_but_empty(_lifecycle, probe_request, _admission):
        base = module._request_failure(
            probe_request,
            module.ProcessSupervisionError("PSV1-INTERNAL", "execution"),
            time.monotonic(),
        )
        return dataclasses.replace(
            base,
            outcome="success",
            failure_id=None,
            terminal_stage="completed",
            target_exit_code=0,
            tree=module.TreeObservationV1(
                "windows-job-v1", True, "EMPTY", True, True, True, True
            ),
            resources_closed=True,
            cleanup_uncertain=False,
            cleanup_issues=(),
            policy_id="windows-internal-argv-probe-v1",
        )

    monkeypatch.setattr(
        owner.windows_argv_admission_owner,
        "_run_internal_probe",
        eligible_but_empty,
    )

    result = owner.run(request)

    assert result.failure_id == "PSV1-ARGV-ATTESTATION"
    assert result.terminal_stage == "request-validation"
    assert result.outcome == "supervisor-failure"
    assert not marker.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows internal probe lifecycle")
def test_runner_close_cancels_and_reaps_active_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Runner close owns active-probe cancellation and settles within five seconds."""

    module = _load_runner()
    monkeypatch.setattr(
        module,
        "_PYTHON_ARGV_ECHO_HELPER",
        "import time;time.sleep(60)",
    )
    owner = module.ProcessRunnerV1()
    request = _request(
        module,
        owner,
        (str(Path(sys.executable).resolve()), str(CHILD), "identity"),
        "python-validator-json-echo-v1",
    )
    request = dataclasses.replace(
        request, deadline_monotonic=time.monotonic() + 30.0
    )
    results = []
    thread = threading.Thread(target=lambda: results.append(owner.run(request)))
    thread.start()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        with owner._lock:
            lifecycles = tuple(owner._active.values())
        if lifecycles and any(
            "windows-probe-handle:process" in lifecycle.resource_names
            for lifecycle in lifecycles
        ):
            break
        time.sleep(0.01)
    else:
        pytest.fail("probe process did not enter the lifecycle")

    started = time.monotonic()
    close_result = owner.close()
    thread.join(5.0)

    assert time.monotonic() - started <= 5.0
    assert not thread.is_alive()
    assert close_result.outcome == "closed"
    assert results and results[0].failure_id == "PSV1-CANCELLED"
    assert results[0].tree.tree_empty
    assert results[0].resources_closed

@pytest.mark.skipif(os.name != "nt", reason="Windows owner-bound prepared result association")
@pytest.mark.parametrize(
    "case",
    ("settled", "idle", "ordinary", "foreign-sink", "used-sink", "prefilled-sink",
     "no-start", "uncertain", "partial", "wrong-output", "wrong-binding",
     "wrong-event", "foreign-lifecycle", "missing-sink-custody"),
)
def test_prepared_settled_invocation_matches_only_actual_owner_result(
    tmp_path: Path, monkeypatch, case
) -> None:
    module = _load_runner()
    owner = module.ProcessRunnerV1()
    foreign = module.ProcessRunnerV1()
    executable = tmp_path / "inert-fixture.exe"
    executable.write_bytes(b"non-executable synthetic owner fixture")
    contract = module.accept_windows_parser_contract(
        family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
        basis="synthetic fixture for owner correspondence only",
        origin="installed-integration",
    )
    argv = (str(executable), "fixture")
    deadline = time.monotonic() + 30
    prepared = owner.prepare_native_windows_launch(
        argv=argv, deadline_monotonic=deadline, parser_contract=contract,
        _associate_settled_result=case != "ordinary",
    )
    sink = (
        foreign.mint_memory_capture_sink() if case == "foreign-sink"
        else owner.mint_memory_capture_sink()
    )
    if case == "used-sink":
        sink.close()
    if case == "prefilled-sink":
        sink.write("stdout", b"prior")
    request = dataclasses.replace(
        _request(module, owner, argv, "native-parser-contract-v1",
                 cwd=tmp_path, expected_executable_binding=None),
        environment=(module.EnvironmentRowV1("FIXTURE", "synthetic"),),
        capture_sink_binding=sink,
        deadline_monotonic=deadline, windows_parser_contract=contract,
    )
    calls = []
    other_lifecycle = foreign._begin_lifecycle() if case == "foreign-lifecycle" else None
    if case == "missing-sink-custody":
        register = prepared.lifecycle.register_resource

        def refuse_sink(name, *args, **kwargs):
            if name == "capture-sink":
                raise module.ProcessSupervisionError("PSV1-INTERNAL", "request-validation")
            return register(name, *args, **kwargs)

        monkeypatch.setattr(prepared.lifecycle, "register_resource", refuse_sink)

    def synthetic_backend(self, actual, lifecycle, cwd, executable_owner,
                          admission=None, **kwargs):
        calls.append(actual)
        assert actual is request and lifecycle is prepared.lifecycle
        assert executable_owner is prepared.executable_owner
        assert not executable_owner._closed
        # This fixture consumes the actual stock admission; never creates a child.
        self.admission_owner.consume(lifecycle, actual, admission, executable_owner)
        assert prepared._settled_invocation_cwd(request, sink, None) is None
        capture = module.BoundedCaptureV1(actual.capture_policy, actual.capture_sink_binding)
        if case == "no-start":
            raise module.ProcessSupervisionError("PSV1-CANCELLED", "cancellation")
        capture.feed("stdout", b"synthetic output")
        capture.feed("stderr", b"synthetic error")
        result = module._result_from_parts(
            actual, time.monotonic(), executable_identity_sha256=cwd.executable_identity_sha256,
            backend="windows-job-v1", capture=capture, stdin_state={},
            exit_code=0, failure_id=None, stage="execution", timed_out=False,
            cancelled=False, ownership_confirmed=True,
            settlement_state="AMBIGUOUS" if case == "uncertain" else "EMPTY",
            direct_reaped=True, primary_thread_closed=True, job_handle_closed=True,
            resources_closed=True, poisoned=False, cleanup_issues=(),
        )
        if case == "partial":
            result = dataclasses.replace(result, stdout=dataclasses.replace(result.stdout, truncated=True))
        if case == "wrong-output":
            result = dataclasses.replace(result, stdout=dataclasses.replace(result.stdout, digest="0" * 64))
        if case == "wrong-binding":
            result = dataclasses.replace(result, executable_identity_sha256="0" * 64)
        if case == "wrong-event":
            result = dataclasses.replace(result, event_id="unrelated.synthetic.event", policy_id="other")
        return result

    monkeypatch.setattr(module._WindowsBackendV1, "run", synthetic_backend)
    monkeypatch.setattr(module.subprocess, "Popen", lambda *_a, **_k: pytest.fail("child creation"))
    try:
        if case == "idle":
            prepared.close()
            assert prepared.used and prepared.lifecycle.observation.resources_closed
            assert prepared._settled_invocation_cwd(request, sink, None) is None
            assert calls == []
            return
        result = owner.run(request, prepared_native_launch=prepared, lifecycle=other_lifecycle)
        actual = prepared._settled_invocation_cwd(request, sink, result)
        if case in {"foreign-lifecycle", "missing-sink-custody"}:
            assert calls == [] and actual is None
            assert result.outcome == "supervisor-failure"
        elif case in {"foreign-sink", "used-sink", "prefilled-sink"}:
            assert calls == [] and actual is None
            assert result.failure_id == "PSV1-REQUEST-INVALID"
        elif case == "settled":
            assert calls == [request]
            assert result.outcome == "success" and actual is not None
            assert actual.canonical_absolute == str(tmp_path)
            assert actual.identity == module.bind_cwd_identity(str(tmp_path))
            assert actual.executable_identity_sha256 == result.executable_identity_sha256
            assert sink.bytes_for("stdout") == b"synthetic output"
            for replaced in (
                dataclasses.replace(request),
                dataclasses.replace(request, cwd=str(tmp_path.parent)),
                dataclasses.replace(request, environment=(module.EnvironmentRowV1("FIXTURE", "other"),)),
                dataclasses.replace(request, capture_sink_binding=owner.mint_memory_capture_sink()),
            ):
                assert prepared._settled_invocation_cwd(replaced, sink, result) is None
            assert prepared._settled_invocation_cwd(request, owner.mint_memory_capture_sink(), result) is None
            assert prepared._settled_invocation_cwd(request, sink, dataclasses.replace(result)) is None
            assert dataclasses.replace(prepared)._settled_invocation_cwd(request, sink, result) is None
            # Frozen is the supported API; deliberate fixture-only state drift
            # must not turn the same Python object into a different admission.
            rows = request.environment
            try:
                object.__setattr__(request, "environment", (module.EnvironmentRowV1("FIXTURE", "drift"),))
                assert prepared._settled_invocation_cwd(request, sink, result) is None
            finally:
                object.__setattr__(request, "environment", rows)
            duration = result.duration_seconds
            try:
                object.__setattr__(result, "duration_seconds", duration + 1)
                assert prepared._settled_invocation_cwd(request, sink, result) is None
            finally:
                object.__setattr__(result, "duration_seconds", duration)
            replay = owner.run(request, prepared_native_launch=prepared)
            assert replay.outcome == "supervisor-failure" and calls == [request]
            assert prepared._settled_invocation_cwd(request, sink, replay) is None
            assert prepared._settled_invocation_cwd(request, sink, result) == actual
            wire = module.safe_serialize_result(result)
            assert set(wire) == module._SAFE_KEYS and wire["requestSha256"] is None
            assert wire["authorizing"] is False
        else:
            assert calls == [request] and actual is None
            if case == "ordinary":
                assert result.outcome == "success"
    finally:
        prepared.close()
        if other_lifecycle is not None:
            _release(foreign, other_lifecycle)
        assert owner.close().unsettled_run_token_sha256 == ()
        assert foreign.close().unsettled_run_token_sha256 == ()

@pytest.mark.skipif(os.name != "nt", reason="Windows process owner, no child")
@pytest.mark.parametrize("case", ("ordinary", "observer-timeout", "observer-error",
                                   "observer-interrupt", "native-membership-refusal"))
def test_job_verified_optional_observer_preserves_actual_owner_outcome(
    tmp_path: Path, monkeypatch, case
) -> None:
    module = _load_runner()
    owner = module.ProcessRunnerV1(windows_api=module._WindowsKernelV1())
    image = tmp_path / "inert-observer-fixture.exe"
    image.write_bytes(b"non-executable synthetic owner fixture")
    contract = module.accept_windows_parser_contract(
        family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
        basis="synthetic fixture for callback correspondence only",
        origin="installed-integration",
    )
    argv = (str(image), "fixture")
    deadline = time.monotonic() + 30
    prepared = owner.prepare_native_windows_launch(
        argv=argv, deadline_monotonic=deadline, parser_contract=contract,
    )
    events = []

    class Port:
        def emit(self, event_id, fields):
            events.append((event_id, fields))
            if case == "observer-timeout":
                raise TimeoutError("synthetic telemetry timed out")
            if case == "observer-error":
                raise RuntimeError("synthetic telemetry failure")
            if case == "observer-interrupt":
                raise KeyboardInterrupt("synthetic explicit interruption")

    request = dataclasses.replace(
        _request(module, owner, argv, "native-parser-contract-v1",
                 cwd=tmp_path, expected_executable_binding=None),
        environment=(module.EnvironmentRowV1("FIXTURE", "synthetic"),),
        deadline_monotonic=deadline, windows_parser_contract=contract,
        diagnostic_port=Port(),
    )
    helper = module._WINDOWS_JOB

    def forbidden(*_args, **_kwargs):
        pytest.fail("inert fixture reached actual native creation")

    def fake_launch(*, create_gate, before_resume, **_kwargs):
        def create():
            events.append("created")
            return True

        assert create_gate(create)
        if case == "native-membership-refusal":
            raise helper.WindowsJobError("WJOB-MEMBERSHIP", "tree-verification")
        before_resume()
        events.append("native-resume-attempt")
        # Preserve the genuine owner's (here deliberately simulated) failure,
        # rather than silently replacing it with a diagnostic timeout.
        raise helper.WindowsJobError("WJOB-RESUME", "process-resume")

    monkeypatch.setattr(owner._windows_api.k32, "CreateProcessW", forbidden)
    monkeypatch.setattr(module.subprocess, "Popen", forbidden)
    monkeypatch.setattr(helper.WindowsJobOwnerV1, "launch", staticmethod(fake_launch))
    try:
        if case == "observer-interrupt":
            with pytest.raises(KeyboardInterrupt, match="explicit interruption"):
                owner.run(request, prepared_native_launch=prepared)
        else:
            result = owner.run(request, prepared_native_launch=prepared)
            expected = ("PSV1-TREE-VERIFICATION" if case == "native-membership-refusal"
                        else "PSV1-PROCESS-RESUME")
            assert result.failure_id == expected
            assert result.outcome != "success"
    finally:
        closed = owner.close()
        request.capture_sink_binding.close()
    assert closed.outcome == "closed"
    expected_events = ["created"]
    if case != "native-membership-refusal":
        expected_events.append(("process.supervision.windows.job-verified.v1",
                                {"ownershipConfirmed": True}))
    if case not in ("observer-interrupt", "native-membership-refusal"):
        expected_events.append("native-resume-attempt")
    assert events == expected_events

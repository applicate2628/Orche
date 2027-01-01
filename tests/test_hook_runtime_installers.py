"""Python runtime-profile, reclaim, and direct-hook contract tests."""
from __future__ import annotations

import ctypes
import inspect
import io
import json
import os
import signal
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from pathlib import Path

import pytest

from _module_loading_support import load_module as _load


ROOT = Path(__file__).resolve().parents[1]
HELPER_PATH = ROOT / "scripts/install-hypothesis-hook.py"
PRODUCTION_INSTALLER_PATH = ROOT / "scripts/production_installer.py"
INFORMATIONAL_REMINDER_HOOK_STEMS = frozenset(
    {
        "agents-mode-reminder",
        "check-scratch-valuables",
        "mcp-usage-reminder",
        "turn-anchor-reminder",
    }
)
CWD_SCANNING_HOOK_STEMS = frozenset({"check-scratch-valuables"})
INSTALL_TRUST_GUIDANCE = (
    "registration source path, event, matcher-group index, and handler index",
    "normalized definition hash, which includes the matcher, handler type, and command",
    "start `codex` interactively and choose **Trust all and continue** for the affected entries",
    "editing Python source behind an unchanged registered command does not by itself change that identity",
    "may report `PENDING_MANUAL_TRUST` only for complete identities created or replaced by that transaction",
    "pre-existing untrusted or modified identities fail closed",
    "--platform codex --codex-trust-mode require` health command",
    "`--verify-fires` alone does not prove trust",
)
CODEX_TRUST_GUIDANCE = (
    "Changed Codex hooks may be untrusted or inactive.",
    "only after the required explicit interactive trust review and supported health receiving",
)

BYPASS_TOKENS = (
    "bypass_" + "hook_trust",
    "BYPASS_" + "HOOK_TRUST",
    "dangerously-" + "bypass-hook-trust",
)


HELPER = _load(HELPER_PATH, "hook_runtime_helper")
PRODUCTION_INSTALLER = _load(
    PRODUCTION_INSTALLER_PATH, "production_installer_runtime_test"
)


def _pid_is_alive(pid: int) -> bool:
    if os.name != "nt":
        if sys.platform.startswith("linux"):
            try:
                raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
            except (FileNotFoundError, ProcessLookupError):
                return False
            state = raw[raw.rfind(")") + 2 :].split(" ", 1)[0]
            if state == "Z":
                return False
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    handle = kernel32.OpenProcess(0x00100000, False, pid)
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x102
    finally:
        kernel32.CloseHandle(handle)


def _wait_pid_gone(pid: int, timeout_seconds: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if not _pid_is_alive(pid):
            return True
        time.sleep(0.01)
    return not _pid_is_alive(pid)


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="Linux /proc zombie classification",
)
def test_pid_helper_treats_linux_zombie_as_not_alive() -> None:
    child = subprocess.Popen([sys.executable, "-c", "raise SystemExit(0)"])
    try:
        deadline = time.monotonic() + 2.0
        state = ""
        while time.monotonic() < deadline:
            raw = Path(f"/proc/{child.pid}/stat").read_text(encoding="ascii")
            state = raw[raw.rfind(")") + 2 :].split(" ", 1)[0]
            if state == "Z":
                break
            time.sleep(0.01)
        assert state == "Z"
        assert _pid_is_alive(child.pid) is False
    finally:
        child.wait(timeout=2.0)
def _provider_source_root(platform: str) -> Path:
    return ROOT / (
        "src.codex/skills/lead" if platform == "codex" else "adapters/claude/agents"
    )


def _owned_python_targets(platform: str) -> tuple[Path, ...]:
    return tuple(
        script
        for _marker, script, _event, _matcher in PRODUCTION_INSTALLER._hook_specs(
            platform, _provider_source_root(platform)
        )
    )


@pytest.mark.parametrize(("platform", "expected_count"), (("codex", 12), ("claude", 13)))
def test_hook_specs_membership_is_owned_by_universal_manifest(
    platform: str, expected_count: int
) -> None:
    manifest = PRODUCTION_INSTALLER._universal_hook_manifest_module()
    stems = tuple(
        marker
        for marker, _script, _event, _matcher in PRODUCTION_INSTALLER._hook_specs(
            platform, _provider_source_root(platform)
        )
    )
    assert len(stems) == expected_count
    assert set(stems) == manifest.registered_hook_stems(platform)


def test_hook_specs_follow_manifest_membership_and_fail_closed_on_missing_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = PRODUCTION_INSTALLER._HOOK_MANIFEST
    monkeypatch.setattr(
        manifest, "registered_hook_stems", lambda _platform: frozenset({"mcp-usage-reminder"})
    )
    specs = PRODUCTION_INSTALLER._hook_specs("codex", _provider_source_root("codex"))
    assert [marker for marker, *_rest in specs] == ["mcp-usage-reminder"]

    # A known hook without a Codex status must fail closed, even if its metadata exists.
    monkeypatch.delitem(PRODUCTION_INSTALLER._CODEX_HOOK_STATUS_MESSAGES, "mcp-usage-reminder")
    with pytest.raises(RuntimeError, match="status-message catalog is missing"):
        PRODUCTION_INSTALLER._hook_specs("codex", _provider_source_root("codex"))
    monkeypatch.setitem(PRODUCTION_INSTALLER._CODEX_HOOK_STATUS_MESSAGES, "missing-owner", "Synthetic")
    monkeypatch.setattr(
        manifest, "registered_hook_stems", lambda _platform: frozenset({"missing-owner"})
    )
    with pytest.raises(ValueError, match="membership did not resolve uniquely"):
        PRODUCTION_INSTALLER._hook_specs("codex", _provider_source_root("codex"))


def _parse_structured_stdout(data: bytes) -> object:
    """Require one UTF-8 JSON document plus JSON whitespace only."""
    return json.loads(data.decode("utf-8"))


def _assert_exact_order(text: str, lines: tuple[str, ...]) -> None:
    positions = []
    for line in lines:
        assert text.count(line) == 1, line
        positions.append(text.index(line))
    assert positions == sorted(positions)


def _bypass_is_evidence_only(line: str) -> bool:
    if not any(token in line for token in BYPASS_TOKENS):
        return True
    lowered = line.casefold()
    evidence_markers = (
        "probe",
        "measurement",
        "was passed",
        "ruling out",
        "confirmed",
    )
    enablement_markers = ("run ", "use ", "launch ", "set ", "pass ")
    return any(marker in lowered for marker in evidence_markers) and not any(
        marker in lowered for marker in enablement_markers
    )


@pytest.mark.parametrize("encoding", ("cp1251", "utf-8"))
def test_installer_help_renders_under_supported_windows_encodings(
    encoding: str,
) -> None:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = encoding
    completed = subprocess.run(
        [sys.executable, "-B", str(HELPER_PATH), "--help"],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    stdout = completed.stdout.decode(encoding)
    stderr = completed.stderr.decode(encoding)

    assert completed.returncode == 0, stderr
    assert "Supported targets:" in stdout
    assert "--platform claude" in stdout
    assert "--platform codex" in stdout
    assert "--platform generic" in stdout
    assert stderr == ""


def test_python_production_installer_owns_ordered_hook_transaction() -> None:
    source = inspect.getsource(PRODUCTION_INSTALLER._install_hooks)
    preflight = source.index("--test-transaction-preflight")
    sync = source.index('"sync"')
    register = source.index("for marker, script, event, matcher")
    verify = source.index("check-hook-health.py")
    reclaim = source.index('"reclaim"')
    assert preflight < sync < register < verify < reclaim
    assert '"--codex-trust-mode"' in source and '"report"' in source
    assert source.count("owned_definition_snapshots") == 2
    assert "touched_definition_identities" in source
    assert "write_codex_inventory" in source
    assert "post-reclaim installed hook verification failed" in source


def test_hook_health_runtime_and_inventory_are_codex_only() -> None:
    assert "check-hook-health.py" not in PRODUCTION_INSTALLER.RUNTIME_HELPERS
    assert PRODUCTION_INSTALLER.CODEX_RUNTIME_HELPERS == (
        "check-hook-health.py", "universal_hooks_manifest.py", "retained_hook_selection.py",
        "distribution/build.py", "distribution/launch.py",
    )
    source = inspect.getsource(PRODUCTION_INSTALLER.install)
    assert 'if provider == "codex":' in source
    assert "include_codex_helpers=True" in source
    assert "CODEX_RUNTIME_HELPERS" in inspect.getsource(
        PRODUCTION_INSTALLER._runtime_file_destinations
    )
    assert "codex-hook-inventory.json" not in " ".join(PRODUCTION_INSTALLER.RUNTIME_HELPERS)


@pytest.mark.parametrize("provider", ("claude", "codex"))
def test_canonical_lead_stage_delivers_installed_health_manifest(
    tmp_path: Path, provider: str
) -> None:
    (tmp_path / provider).mkdir()
    helper_target = tmp_path / provider / "skills" / "lead" / "scripts"
    destinations = {
        destination: source
        for source, destination in PRODUCTION_INSTALLER._runtime_file_destinations(
            ROOT, helper_target, include_codex_helpers=True
        )
    }
    assert destinations[helper_target / "check-hook-health.py"] == (
        ROOT / "scripts" / "check-hook-health.py"
    )
    assert destinations[helper_target / "universal_hooks_manifest.py"] == (
        ROOT / "scripts" / "universal_hooks_manifest.py"
    )
    staged = PRODUCTION_INSTALLER._stage_canonical_lead_tree(
        ROOT, ROOT / "src.codex" / "skills" / "lead", helper_target
    )
    try:
        health_path = staged.path / "scripts" / "check-hook-health.py"
        manifest_path = staged.path / "scripts" / "universal_hooks_manifest.py"
        assert health_path.is_file()
        assert manifest_path.is_file()
        assert manifest_path.read_bytes() == (
            ROOT / "scripts" / "universal_hooks_manifest.py"
        ).read_bytes()

        installed_health = _load(health_path, f"installed_health_{provider}")
        source_manifest = _load(
            ROOT / "scripts" / "universal_hooks_manifest.py",
            f"source_manifest_{provider}",
        )
        assert installed_health._manifest_stems(staged.path, provider) == set(
            source_manifest.registered_hook_stems(provider)
        )
    finally:
        shutil.rmtree(staged.path)


def test_production_installed_claude_health_uses_manifest_without_repo_root(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    install = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "install-claude.py"),
            "--target",
            str(project),
            "--force",
            "--allow-unsafe-target",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=240,
        check=False,
    )
    assert install.returncode == 0, install.stdout + install.stderr

    installed_root = project / ".claude" / "skills" / "lead"
    health_path = installed_root / "scripts" / "check-hook-health.py"
    manifest_path = installed_root / "scripts" / "universal_hooks_manifest.py"
    settings = project / ".claude" / "settings.json"
    assert health_path.is_file()
    assert manifest_path.read_bytes() == (
        ROOT / "scripts" / "universal_hooks_manifest.py"
    ).read_bytes()

    installed = subprocess.run(
        [
            sys.executable,
            "-B",
            str(health_path),
            "--target",
            str(settings),
            "--platform",
            "claude",
            "--verify-fires",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert "PASS claude" in installed.stdout

    missing_scripts = tmp_path / "missing" / "skills" / "lead" / "scripts"
    missing_scripts.mkdir(parents=True)
    missing_health = missing_scripts / health_path.name
    shutil.copy2(health_path, missing_health)
    missing = subprocess.run(
        [
            sys.executable,
            "-B",
            str(missing_health),
            "--target",
            str(settings),
            "--platform",
            "claude",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert missing.returncode == 1
    assert "hook manifest is unavailable" in missing.stderr

    source_compat = subprocess.run(
        [
            sys.executable,
            "-B",
            str(missing_health),
            "--target",
            str(settings),
            "--platform",
            "claude",
            "--repo-root",
            str(ROOT),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert source_compat.returncode == 0, source_compat.stdout + source_compat.stderr


def test_installer_derives_touched_identities_from_owned_hook_definitions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registration = tmp_path / ".codex" / "hooks.json"
    registration.parent.mkdir()
    registration.write_text('{"hooks":{}}\n', encoding="utf-8")
    installed_root = tmp_path / ".agents" / "skills" / "lead"
    specs = PRODUCTION_INSTALLER._hook_specs("codex", installed_root)
    health = PRODUCTION_INSTALLER._hook_health_module(ROOT)
    original = ((0, 0, '{"matcher":"shell"}', '{"statusMessage":"old"}'),)
    modified = ((0, 0, '{"matcher":"shell"}', '{"statusMessage":"new"}'),)
    before = {
        "unchanged-complete-identity": original,
        "matcher-old-complete-identity": original,
        "same-identity-changed-definition": original,
    }
    after = {
        "unchanged-complete-identity": original,
        "matcher-new-complete-identity": modified,
        "same-identity-changed-definition": modified,
    }

    class FakeHealth:
        calls = 0
        generated = False

        @classmethod
        def resolve_codex_command(cls, _value):
            return [str(Path(sys.executable).resolve())]

        @classmethod
        def _manifest_stems(cls, _root, _platform):
            return {marker for marker, *_rest in specs}

        @classmethod
        def _codex_inventory_sidecar(cls, target):
            return target.parent / "codex-hook-inventory.json"

        @classmethod
        def owned_definition_snapshots(cls, **kwargs):
            assert kwargs["target"] == registration and kwargs["platform"] == "codex"
            assert set(kwargs["managed_targets"]) == {marker for marker, *_ in specs}
            cls.calls += 1
            return before if cls.calls == 1 else after

        touched_definition_identities = staticmethod(health.touched_definition_identities)

        @classmethod
        def write_codex_inventory(cls, **_kwargs):
            cls.generated = True

    invocations: list[list[str]] = []
    health_invocations: list[tuple[list[str], Path]] = []
    monkeypatch.setattr(PRODUCTION_INSTALLER, "_hook_health_module", lambda _root: FakeHealth)
    monkeypatch.setattr(
        PRODUCTION_INSTALLER,
        "_run",
        lambda arguments, _cwd, **_kwargs: invocations.append(arguments)
        or SimpleNamespace(returncode=0),
    )
    monkeypatch.setattr(
        PRODUCTION_INSTALLER,
        "_run_hook_health_bounded",
        lambda arguments, _cwd, canonical_script: health_invocations.append(
            (arguments, canonical_script)
        )
        or SimpleNamespace(returncode=0),
        raising=False,
    )
    PRODUCTION_INSTALLER._install_hooks(
        ROOT, "codex", registration, installed_root, "target"
    )
    health_calls = [
        invocation
        for invocation in health_invocations
        if "--codex-trust-mode" in invocation[0]
    ]
    assert len(health_calls) == 2
    for call, canonical_script in health_calls:
        touched = [call[index + 1] for index, token in enumerate(call) if token == "--touched-identity"]
        assert touched == ["matcher-new-complete-identity", "same-identity-changed-definition"]
        assert canonical_script == ROOT / "scripts" / "check-hook-health.py"
    assert FakeHealth.calls == 2
    assert FakeHealth.generated
    assert not [call for call in invocations if "--codex-trust-mode" in call]
    retirement_calls = [
        call for call in invocations
        if "--remove" in call and "check-mcp-momentum" in call
    ]
    assert len(retirement_calls) == 1
    retirement = retirement_calls[0]
    assert retirement[retirement.index("--hook-event") + 1] == "PreToolUse"
    assert retirement[retirement.index("--script-path") + 1] == str(
        installed_root / "hooks" / "check-mcp-momentum.py"
    )
    assert retirement[retirement.index("--tool-matcher") + 1] == "Grep|Bash|PowerShell|shell_command|exec_command"
    registration_calls = [
        call
        for call in invocations
        if "--script-marker" in call and "--script-path" in call and "--remove" not in call
    ]
    assert len(registration_calls) == len(specs)
    seen_statuses = {
        call[call.index("--script-marker") + 1]: call[call.index("--status-message") + 1]
        for call in registration_calls
    }
    assert seen_statuses == PRODUCTION_INSTALLER._CODEX_HOOK_STATUS_MESSAGES


def _health_envelope(
    stable_id: str = "E_HOOK_HEALTH_FAILED",
    *,
    context: str = "health",
    cause: str = "fixture",
) -> bytes:
    return (
        json.dumps(
            {
                "schemaVersion": 1,
                "severity": "fatal",
                "stableId": stable_id,
                "context": context,
                "cause": cause,
            },
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        + b"\n"
    )


def _write_health_program(
    tmp_path: Path,
    *,
    stdout: bytes = b"",
    stderr: bytes = b"",
    returncode: int = 0,
) -> Path:
    program = tmp_path / "check-hook-health.py"
    program.write_text(
        "import sys\n"
        f"sys.stdout.buffer.write({stdout!r})\n"
        "sys.stdout.buffer.flush()\n"
        f"sys.stderr.buffer.write({stderr!r})\n"
        "sys.stderr.buffer.flush()\n"
        f"raise SystemExit({returncode})\n",
        encoding="utf-8",
    )
    return program


@pytest.mark.skipif(os.name != "nt", reason="Windows hook-health execution ownership")
@pytest.mark.parametrize("child_failure", (False, True), ids=("success", "failure"))
def test_windows_hook_health_child_uses_owned_ephemeral_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, child_failure: bool,
) -> None:
    package = tmp_path / "retained-package"
    package.mkdir()
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(PRODUCTION_INSTALLER.tempfile, "tempdir", str(scratch))
    helper = package / "check-hook-health.py"
    observation = tmp_path / "actual-child-cwd.txt"
    helper.write_text(
        "import pathlib, sys\n"
        "pathlib.Path(sys.argv[1]).write_text(str(pathlib.Path.cwd()), encoding='utf-8')\n"
        + (
            "sys.stderr.buffer.write(" + repr(_health_envelope(
                "E_HOOK_HEALTH_FAILED", context="health", cause="fixture failure"
            )) + ")\nraise SystemExit(11)\n"
            if child_failure else "print('healthy')\n"
        ),
        encoding="utf-8",
    )
    argv = [str(helper), str(observation)]
    if child_failure:
        with pytest.raises(PRODUCTION_INSTALLER._InstallFailure) as failure:
            PRODUCTION_INSTALLER._run_hook_health_bounded(argv, package, helper)
        assert failure.value.stable_id == "E_HOOK_HEALTH_FAILED"
        assert str(failure.value.cause) == "fixture failure"
    else:
        assert PRODUCTION_INSTALLER._run_hook_health_bounded(argv, package, helper).returncode == 0
    observed = Path(observation.read_text(encoding="utf-8"))
    assert observed.parent == scratch.resolve()
    assert observed != package.resolve()
    assert not observed.exists()
    assert list(scratch.iterdir()) == []


def test_hook_health_parent_exit_reaps_descendant_with_inherited_pipes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A clean direct exit cannot leave its pipe-owning descendant alive."""

    helper = tmp_path / "check-hook-health.py"
    shutil.copy2(
        ROOT / "tests/fixtures/process_supervision/child_helper.py",
        helper,
    )
    marker = tmp_path / "descendant.pid"
    monkeypatch.setattr(PRODUCTION_INSTALLER, "_HOOK_HEALTH_DEADLINE_SECONDS", 5.0)
    monkeypatch.setattr(
        PRODUCTION_INSTALLER,
        "_HOOK_HEALTH_SETTLEMENT_RESERVE_SECONDS",
        1.0,
    )
    descendant_pid: int | None = None
    try:
        with pytest.raises(PRODUCTION_INSTALLER._InstallFailure):
            PRODUCTION_INSTALLER._run_hook_health_bounded(
                [
                    str(helper),
                    "grandchild-retains-pipe",
                    "--marker",
                    str(marker),
                    "--token",
                    "PID",
                    "--sleep",
                    "30",
                ],
                tmp_path,
                helper,
            )
        marker_deadline = time.monotonic() + 2.0
        while time.monotonic() < marker_deadline and not marker.exists():
            time.sleep(0.01)
        assert marker.is_file(), "descendant never published its PID"
        descendant_pid = int(marker.read_text(encoding="utf-8"))
        assert _wait_pid_gone(descendant_pid), "hook-health descendant survived"
    finally:
        if descendant_pid is not None and _pid_is_alive(descendant_pid):
            os.kill(descendant_pid, signal.SIGTERM)


def test_hook_health_timeout_is_typed_and_deletes_spool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    helper = tmp_path / "check-hook-health.py"
    shutil.copy2(
        ROOT / "tests/fixtures/process_supervision/child_helper.py",
        helper,
    )
    monkeypatch.setattr(PRODUCTION_INSTALLER, "_HOOK_HEALTH_DEADLINE_SECONDS", 4.0)
    monkeypatch.setattr(
        PRODUCTION_INSTALLER,
        "_HOOK_HEALTH_SETTLEMENT_RESERVE_SECONDS",
        1.0,
    )
    spool_paths: list[Path] = []
    real_named_temporary = PRODUCTION_INSTALLER.tempfile.NamedTemporaryFile

    def record_spool(*args, **kwargs):
        kwargs["dir"] = tmp_path
        spool = real_named_temporary(*args, **kwargs)
        spool_paths.append(Path(spool.name))
        return spool

    monkeypatch.setattr(
        PRODUCTION_INSTALLER.tempfile,
        "NamedTemporaryFile",
        record_spool,
    )
    started = time.monotonic()
    with pytest.raises(PRODUCTION_INSTALLER._InstallFailure) as failure:
        PRODUCTION_INSTALLER._run_hook_health_bounded(
            [str(helper), "sleep", "--sleep", "30"],
            tmp_path,
            helper,
        )
    assert failure.value.stable_id == "E_HOOK_HEALTH_FAILED"
    assert "PSV1-DEADLINE" in str(failure.value.cause)
    assert time.monotonic() - started < 6.0
    assert spool_paths and all(not path.exists() for path in spool_paths)


@pytest.mark.parametrize(
    "interruption_type",
    (KeyboardInterrupt, SystemExit),
    ids=("keyboard-interrupt", "system-exit"),
)
@pytest.mark.skipif(
    os.name != "nt",
    reason="Windows ProcessRunner interruption contract",
)
def test_hook_health_preserves_interruption_after_runner_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    interruption_type: type[BaseException],
) -> None:
    cleanup_types: list[type[BaseException] | None] = []

    class FakeCapture:
        def defer_hook_health_disposal(self, _disposer) -> bool:
            return False

        def bytes_for(self, _stream: str) -> bytes:
            return b""

    class FakeOwner:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, _exc, _traceback):
            cleanup_types.append(exc_type)
            return False

        def build_hook_health_request(self, **_values):
            return SimpleNamespace(capture_sink_binding=FakeCapture())

        def run(self, _request):
            raise interruption_type()

    fake_module = SimpleNamespace(
        ProcessRunnerV1=FakeOwner,
        EnvironmentRowV1=lambda name, value: (name, value),
        ProcessRequestV1=lambda **values: SimpleNamespace(**values),
        SettlePolicyV1=lambda seconds: seconds,
        hook_health_capture_policy=lambda: "hook-health-policy",
    )
    monkeypatch.setattr(
        PRODUCTION_INSTALLER,
        "_load_module_from_path",
        lambda *_args, **_kwargs: fake_module,
    )

    with pytest.raises(interruption_type):
        PRODUCTION_INSTALLER._run_hook_health_bounded(
            [str(tmp_path / "check-hook-health.py")],
            tmp_path,
            tmp_path / "check-hook-health.py",
        )

    assert cleanup_types == [interruption_type]


@pytest.mark.skipif(os.name == "nt", reason="POSIX hook-health owner")
def test_posix_hook_health_does_not_enter_generic_process_runner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program = _write_health_program(tmp_path, stdout=b"healthy")

    def forbidden_loader(*_args, **_kwargs):
        raise AssertionError("generic ProcessRunner must remain unavailable on POSIX")

    monkeypatch.setattr(
        PRODUCTION_INSTALLER,
        "_load_module_from_path",
        forbidden_loader,
    )

    completed = PRODUCTION_INSTALLER._run_hook_health_bounded(
        [str(program)],
        tmp_path,
        program,
    )

    assert completed.returncode == 0


@pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="Linux child-subreaper owner"
)
def test_posix_hook_health_reaps_ignoring_descendant_before_stable_tree_failure(
    tmp_path: Path,
) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    prior = ctypes.c_int()
    assert libc.prctl(37, ctypes.byref(prior), 0, 0, 0) == 0
    assert libc.prctl(36, 1, 0, 0, 0) == 0
    marker = tmp_path / "hook-health.pids"
    ready = tmp_path / "hook-health.ready"
    program = tmp_path / "hook-health-descendant.py"
    program.write_text(
        "import os, pathlib, subprocess, sys, time\n"
        "code = \"import os, pathlib, signal, sys, time\\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\\n"
        "for descriptor in (0, 1, 2):\\n"
        "    try: os.close(descriptor)\\n"
        "    except OSError: pass\\n"
        "pathlib.Path(sys.argv[1]).write_text('ready', encoding='ascii')\\n"
        "time.sleep(60)\"\n"
        "child = subprocess.Popen([sys.executable, '-c', code, sys.argv[2]])\n"
        "deadline = time.monotonic() + 5.0\n"
        "while not pathlib.Path(sys.argv[2]).is_file():\n"
        "    if time.monotonic() >= deadline: raise RuntimeError('child not ready')\n"
        "    time.sleep(0.01)\n"
        "pathlib.Path(sys.argv[1]).write_text(\n"
        "    f'{os.getpid()} {child.pid}', encoding='ascii'\n"
        ")\n",
        encoding="utf-8",
    )
    process_group: int | None = None
    try:
        with pytest.raises(PRODUCTION_INSTALLER._InstallFailure) as failure:
            PRODUCTION_INSTALLER._run_hook_health_bounded(
                [str(program), str(marker), str(ready)],
                tmp_path,
                program,
            )
        process_group, descendant_pid = map(
            int, marker.read_text(encoding="ascii").split()
        )
        assert failure.value.stable_id == "E_HOOK_HEALTH_FAILED"
        assert "PSV1-TREE-NOT-EMPTY" in str(failure.value.cause)
        assert not Path(f"/proc/{descendant_pid}").exists()
    finally:
        if process_group is not None:
            try:
                os.killpg(process_group, signal.SIGKILL)
            except ProcessLookupError:
                pass
            while True:
                try:
                    reaped_pid, _status = os.waitpid(-process_group, os.WNOHANG)
                except ChildProcessError:
                    break
                if reaped_pid == 0:
                    break
        assert libc.prctl(36, prior.value, 0, 0, 0) == 0


@pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="Linux child-subreaper owner"
)
def test_posix_hook_health_spawn_baseexception_restores_shared_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program = _write_health_program(tmp_path, stdout=b"healthy")

    class InjectedBaseException(BaseException):
        pass

    monkeypatch.setattr(
        PRODUCTION_INSTALLER.subprocess,
        "Popen",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(InjectedBaseException()),
    )
    with tempfile.NamedTemporaryFile() as spool:
        with pytest.raises(InjectedBaseException):
            PRODUCTION_INSTALLER._run_posix_hook_health_child(
                [str(program)],
                tmp_path,
                program,
                os.environ.copy(),
                spool,
                time.monotonic() + 6.0,
            )

    assert not PRODUCTION_INSTALLER._POSIX_PROCESS_GROUP._LINUX_SUBREAPER_LOCK.locked()


def test_hook_health_processes_use_bounded_owner_only() -> None:
    """F5: the two health branches never route through generic _run."""

    source = inspect.getsource(PRODUCTION_INSTALLER._install_hooks)
    assert source.count("_run_hook_health_bounded(") == 2
    assert "health = _run(" not in source
    assert "installed_health = _run(" not in source


@pytest.mark.parametrize("size", (65_536, 65_537, 1024 * 1024))
def test_hook_health_success_stdout_has_no_semantic_size_cutoff(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary: pytest.CaptureFixture[bytes],
    size: int,
) -> None:
    """F5: successful stdout is temp-spooled and replayed byte-exactly."""

    runner = getattr(PRODUCTION_INSTALLER, "_run_hook_health_bounded", None)
    assert callable(runner), "bounded health runner is missing"
    program = _write_health_program(tmp_path, stdout=b"x" * size)
    spool_paths: list[Path] = []
    real_named_temporary = PRODUCTION_INSTALLER.tempfile.NamedTemporaryFile

    def record_spool(*args, **kwargs):
        spool = real_named_temporary(*args, **kwargs)
        spool_paths.append(Path(spool.name))
        return spool

    monkeypatch.setattr(
        PRODUCTION_INSTALLER.tempfile, "NamedTemporaryFile", record_spool
    )
    completed = runner([str(program)], tmp_path, program)

    assert completed.returncode == 0
    assert capsysbinary.readouterr().out == b"x" * size
    assert spool_paths and all(not path.exists() for path in spool_paths)


@pytest.mark.parametrize(
    ("stdout", "stderr", "expected_id"),
    (
        (
            b"",
            _health_envelope(
                "E_HOOK_INVENTORY_TARGET_INVALID",
                context="inventory",
                cause="",
            ),
            "E_HOOK_INVENTORY_TARGET_INVALID",
        ),
        (
            b"",
            _health_envelope(cause="x" * 2048),
            "E_HOOK_HEALTH_FAILED",
        ),
        (b"", b"x" * 4095 + b"\n", "E_HOOK_HEALTH_FAILED"),
        (b"unexpected", _health_envelope(), "E_HOOK_HEALTH_FAILED"),
        (b"", b"\xff\n", "E_HOOK_HEALTH_FAILED"),
        (b"", _health_envelope() + b"{}\n", "E_HOOK_HEALTH_FAILED"),
        (
            b"",
            b'{"schemaVersion":1,"schemaVersion":1,"severity":"fatal",'
            b'"stableId":"E_HOOK_HEALTH_FAILED","context":"health",'
            b'"cause":"duplicate"}\n',
            "E_HOOK_HEALTH_FAILED",
        ),
        (
            b"",
            _health_envelope("E_CREATE_ONLY_COLLISION"),
            "E_HOOK_HEALTH_FAILED",
        ),
    ),
    ids=(
        "inventory-minimum",
        "health-max-cause",
        "exact-4096-invalid",
        "nonempty-failure-stdout",
        "invalid-utf8",
        "second-object",
        "duplicate-key",
        "health-illegal-id",
    ),
)
def test_hook_inventory_failure_envelope_roundtrip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stdout: bytes,
    stderr: bytes,
    expected_id: str,
) -> None:
    """F5: strict failure-wire parsing preserves only two health-owned IDs."""

    runner = getattr(PRODUCTION_INSTALLER, "_run_hook_health_bounded", None)
    failure_type = getattr(PRODUCTION_INSTALLER, "_InstallFailure", None)
    assert callable(runner) and isinstance(failure_type, type)
    program = _write_health_program(
        tmp_path,
        stdout=stdout,
        stderr=stderr,
        returncode=1,
    )

    with pytest.raises(failure_type) as failure:
        runner([str(program)], tmp_path, program)
    assert failure.value.stable_id == expected_id


def test_hook_health_failure_byte_4097_terminates_kills_and_reaps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F5: byte 4097 triggers terminate, one-second wait, kill, and final reap."""

    runner = getattr(PRODUCTION_INSTALLER, "_run_hook_health_bounded", None)
    failure_type = getattr(PRODUCTION_INSTALLER, "_InstallFailure", None)
    assert callable(runner) and isinstance(failure_type, type)
    program = _write_health_program(tmp_path, stderr=b"x" * 4097, returncode=1)

    with pytest.raises(failure_type) as failure:
        runner([str(program)], tmp_path, program)
    assert failure.value.stable_id == "E_HOOK_HEALTH_FAILED"


@pytest.mark.parametrize(
    ("platform", "source"),
    (
        ("codex", ROOT / "src.codex/skills/lead/scripts/check-bugfix-discipline.py"),
        ("claude", ROOT / 'adapters/claude/agents/scripts/check-bugfix-discipline.py'),
    ),
)
def test_python_target_resolution_is_absolute_and_direct(
    tmp_path: Path, platform: str, source: Path
) -> None:
    python_executable = tmp_path / "python.exe"
    python_executable.touch()
    target = HELPER.resolve_hook_target(
        str(source), "windows", platform, python_executable=str(python_executable)
    )
    assert Path(target.executable) == python_executable.resolve()
    assert target.args[:-1] == ("-B",)
    assert Path(target.args[-1]) == source.resolve()
    assert target.args[-1].endswith(".py")


@pytest.mark.parametrize("platform", ("codex", "claude"))
def test_registered_hook_inventory_has_python_as_sole_owner(platform: str) -> None:
    targets = _owned_python_targets(platform)
    assert targets
    assert all(target.suffix == ".py" and target.is_file() for target in targets)
    assert all(not target.with_suffix(".sh").exists() for target in targets)


@pytest.mark.parametrize("platform", ("claude", "codex"))
def test_hooks_run_from_foreign_cwd(tmp_path: Path, platform: str) -> None:
    foreign_cwds = (tmp_path / "first", tmp_path / "second")
    for cwd in foreign_cwds:
        cwd.mkdir()
    for python_target in _owned_python_targets(platform):
        assert python_target.is_file(), python_target
        if python_target.stem in CWD_SCANNING_HOOK_STEMS:
            continue
        runs = [
            subprocess.run(
                [sys.executable, str(python_target)],
                input=b"{}\n",
                capture_output=True,
                cwd=cwd,
                timeout=60,
            )
            for cwd in foreign_cwds
        ]
        root_run, foreign_run = runs
        assert root_run.returncode == foreign_run.returncode, python_target
        assert root_run.stdout == foreign_run.stdout, python_target
        assert root_run.stderr == foreign_run.stderr, python_target


@pytest.mark.parametrize("platform", ("claude", "codex"))
def test_direct_invocation_fails_open(tmp_path: Path, platform: str) -> None:
    for python_target in _owned_python_targets(platform):
        for envelope in (b"", b"{malformed\n"):
            completed = subprocess.run(
                [sys.executable, str(python_target)],
                input=envelope,
                capture_output=True,
                cwd=tmp_path,
                timeout=60,
            )
            label = (python_target.stem, envelope)
            assert completed.returncode == 0, label
            assert completed.stderr == b"", label
            if (
                python_target.stem in INFORMATIONAL_REMINDER_HOOK_STEMS
                and completed.stdout
            ):
                _parse_structured_stdout(completed.stdout)
            elif python_target.stem not in INFORMATIONAL_REMINDER_HOOK_STEMS:
                assert completed.stdout == b"", label


def test_decision_parity_oracle_requires_one_utf8_json_document() -> None:
    assert _parse_structured_stdout(b' \t\r\n{"value":1}\r\n') == {"value": 1}
    with pytest.raises(json.JSONDecodeError):
        _parse_structured_stdout(b"{}\n{}")
    with pytest.raises(json.JSONDecodeError):
        _parse_structured_stdout("{}\u00a0".encode())
    with pytest.raises(UnicodeDecodeError):
        _parse_structured_stdout(b'{"value":"\xff"}')


def test_trust_guidance_contract() -> None:
    install = (ROOT / "INSTALL.md").read_text(encoding="utf-8")
    codex = (ROOT / "src.codex/AGENTS.codex.md").read_text(encoding="utf-8")
    _assert_exact_order(install, INSTALL_TRUST_GUIDANCE)
    _assert_exact_order(codex, CODEX_TRUST_GUIDANCE)
    assert "#### Codex Python workflow" in install
    assert "python .\\scripts\\install-codex.py --global --dry-run" in install
    assert "python .\\scripts\\install-codex.py --global" in install
    assert "install-codex.ps1" not in install


@pytest.mark.parametrize("mutation", ["wrong-choice", "missing-step", "reordered-steps"])
def test_trust_guidance_contract_rejects_mutations(mutation: str) -> None:
    text = (ROOT / "INSTALL.md").read_text(encoding="utf-8")
    _assert_exact_order(text, INSTALL_TRUST_GUIDANCE)
    position, definition_hash, choice, *_ = INSTALL_TRUST_GUIDANCE
    if mutation == "wrong-choice":
        mutated = text.replace(
            choice, choice.replace("Trust all and continue", "Continue without trusting"), 1
        )
    elif mutation == "missing-step":
        mutated = text.replace(definition_hash, "", 1)
    else:
        prefix, _, remaining = text.partition(position)
        mutated = prefix + definition_hash + remaining.replace(definition_hash, position, 1)
    assert mutated != text, "Mutation must change the valid original document"
    with pytest.raises(AssertionError):
        _assert_exact_order(mutated, INSTALL_TRUST_GUIDANCE)


def test_trust_bypass_classifier_accepts_prohibition_but_rejects_enablement() -> None:
    token = BYPASS_TOKENS[-1]
    assert _bypass_is_evidence_only(
        f"The controlled probe confirmed the flag `{token}` was not needed."
    )
    assert not _bypass_is_evidence_only(
        f"Run `codex {token} exec` to skip the trust prompt."
    )


@pytest.mark.skipif(not sys.platform.startswith('linux'), reason='Linux adopted child reaping')
def test_posix_hook_health_accepts_already_exited_descendants(tmp_path: Path) -> None:
    marker = tmp_path / 'exited-child.pid'
    program = tmp_path / 'health-with-exited-child.py'
    program.write_text(
        'import os, pathlib, subprocess, sys, time\n'
        'child = subprocess.Popen([sys.executable, "-c", "pass"])\n'
        'pathlib.Path(sys.argv[1]).write_text(str(child.pid))\n'
        'deadline = time.monotonic() + 5\n'
        'while time.monotonic() < deadline:\n'
        '    state = pathlib.Path(f"/proc/{child.pid}/stat").read_text().rsplit(")",1)[1].split()[0]\n'
        '    if state == "Z": os._exit(0)\n'
        '    time.sleep(0.01)\n'
        'raise RuntimeError("child did not exit")\n', encoding='utf-8',
    )
    completed = PRODUCTION_INSTALLER._run_hook_health_bounded(
        [str(program), str(marker)], tmp_path, program,
    )
    assert completed.returncode == 0
    assert not Path('/proc', marker.read_text()).exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows spool custody")
@pytest.mark.parametrize("blocked_operation", ["write", "flush", "none"])
def test_hook_health_pending_file_is_disposed_only_after_operation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, blocked_operation: str,
) -> None:
    import concurrent.futures
    import threading

    helper = tmp_path / "check-hook-health.py"
    helper.write_text(
        "import time\nprint('controlled', flush=True)\n"
        + ("time.sleep(5)\n" if blocked_operation == "write" else ""),
        encoding="utf-8",
    )
    monkeypatch.setattr(PRODUCTION_INSTALLER, "_HOOK_HEALTH_DEADLINE_SECONDS", 3.0)
    monkeypatch.setattr(PRODUCTION_INSTALLER, "_HOOK_HEALTH_SETTLEMENT_RESERVE_SECONDS", 0.6)
    real_spool = PRODUCTION_INSTALLER.tempfile.NamedTemporaryFile
    entered, release, closed = (threading.Event() for _ in range(3))
    paths, closes, flushes = [], [], []

    class ControlledSpool:
        def __init__(self, raw):
            self.raw = raw

        def _stall(self, operation):
            if operation == blocked_operation:
                entered.set()
                if not release.wait(7):
                    raise RuntimeError("fixture release guard")

        def write(self, data):
            self._stall("write")
            return self.raw.write(data)

        def flush(self):
            flushes.append(threading.current_thread())
            self._stall("flush")
            return self.raw.flush()

        def close(self):
            closes.append(threading.current_thread())
            try:
                return self.raw.close()
            finally:
                closed.set()

        def __getattr__(self, name):
            return getattr(self.raw, name)

    def open_spool(*args, **kwargs):
        raw = real_spool(*args, **{**kwargs, "dir": tmp_path})
        paths.append(Path(raw.name))
        return ControlledSpool(raw)

    monkeypatch.setattr(PRODUCTION_INSTALLER.tempfile, "NamedTemporaryFile", open_spool)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as execution:
        future = execution.submit(
            PRODUCTION_INSTALLER._run_hook_health_bounded, [str(helper)], tmp_path, helper,
        )
        if blocked_operation == "none":
            assert future.result(timeout=5).returncode == 0
            assert len(flushes) == 1
            assert len(closes) == 1 and paths and not paths[0].exists()
            return
        try:
            assert entered.wait(2), "the installer did not reach the controlled file operation"
            with pytest.raises(PRODUCTION_INSTALLER._InstallFailure) as failure:
                future.result(timeout=3.8)
            assert failure.value.stable_id == "E_HOOK_HEALTH_FAILED"
            assert "PSV1-DEADLINE" in str(failure.value.cause)
            assert not closed.is_set() and paths[0].is_file()
        finally:
            release.set()
        assert closed.wait(2.0), "the late owner did not release the output file"
    until = time.monotonic() + 2.0
    while paths[0].exists() and time.monotonic() < until:
        time.sleep(0.01)
    assert not paths[0].exists()
    assert len(closes) == 1



@pytest.mark.parametrize("binary", (False, True))
@pytest.mark.parametrize("progress", (1, 0))
def test_hook_health_parent_stdout_requires_complete_replay(monkeypatch, binary, progress):
    received = []
    class Sink:
        def write(self, value):
            received.append(value[:progress])
            return progress
        def flush(self):
            pass
    destination = Sink()
    if binary:
        destination.buffer = destination
    monkeypatch.setattr(PRODUCTION_INSTALLER.sys, "stdout", destination)
    if progress:
        PRODUCTION_INSTALLER._write_parent_stdout("\u00e9!".encode())
        assert received == ([b"\xc3", b"\xa9", b"!"] if binary else ["\u00e9", "!"])
    else:
        with pytest.raises(OSError, match="replay"):
            PRODUCTION_INSTALLER._write_parent_stdout(b"hello")


@pytest.mark.parametrize("value", ("\u00e9", "\u20ac", "\U0001f680"))
def test_hook_health_text_stdout_decodes_split_utf8(tmp_path, monkeypatch, value):
    import io
    i = PRODUCTION_INSTALLER
    program = _write_health_program(tmp_path, stdout=("A" + value + "Z").encode())
    out = io.StringIO()
    monkeypatch.setattr(i.sys, "stdout", out)
    monkeypatch.setattr(i, "_HOOK_HEALTH_CHUNK_BYTES", 1)
    result = i._run_hook_health_bounded([str(program)], tmp_path, program)
    assert result.returncode == 0
    assert out.getvalue() == "A" + value + "Z"


def test_hook_health_text_stdout_rejects_incomplete_final_utf8(tmp_path, monkeypatch):
    import io
    i = PRODUCTION_INSTALLER
    program = _write_health_program(tmp_path, stdout=b"A\xf0\x9f\x9a")
    out = io.StringIO()
    monkeypatch.setattr(i.sys, "stdout", out)
    monkeypatch.setattr(i, "_HOOK_HEALTH_CHUNK_BYTES", 1)
    with pytest.raises(i._InstallFailure) as failure:
        i._run_hook_health_bounded([str(program)], tmp_path, program)
    assert isinstance(failure.value.__cause__, UnicodeDecodeError)
    assert failure.value.__cause__.object == b"\xf0\x9f\x9a"
    assert out.getvalue() == "A"


@pytest.mark.parametrize("close_fails", [False, True])
def test_posix_hook_health_keeps_primary_and_closes_stderr(tmp_path, monkeypatch, close_fails):
    from types import SimpleNamespace
    i = PRODUCTION_INSTALLER
    program = tmp_path / "owned.py"
    program.write_text("pass", encoding="utf-8")
    primary = i._hook_health_failure("primary test failure")
    closed = []
    def bind(_pid):
        raise primary
    def close():
        closed.append(True)
        if close_fails:
            raise OSError("DO_NOT_RENDER_RAW_PATH")
    proc = SimpleNamespace(pid=1, stderr=SimpleNamespace(close=close))
    owner = SimpleNamespace(popen_kwargs={}, bind_process_group=bind,
                            settle=lambda *a, **kw: SimpleNamespace(complete=False))
    monkeypatch.setattr(i.PosixProcessGroupOwnerV1, "acquire", lambda: owner)
    monkeypatch.setattr(i.subprocess, "Popen", lambda *a, **kw: proc)
    with (tmp_path / "spool").open("w+b") as spool:
        with pytest.raises(i._InstallFailure) as exc:
            i._run_posix_hook_health_child([str(program)], tmp_path, program, {}, spool, time.monotonic() + 10)
    assert closed == [True]
    assert exc.value is primary
    exc.value.add_note("DO_NOT_RENDER_RAW_NOTE")
    message = i._installer_failure_text(exc.value)
    assert message.startswith("E_HOOK_HEALTH_FAILED | context=health |")
    expected = "process-group-unsettled"
    if close_fails:
        expected += ",stderr-close-failed"
    assert message.split(" | ").count("hook-health-cleanup=" + expected) == 1
    assert "DO_NOT_RENDER_RAW_PATH" not in message
    assert "DO_NOT_RENDER_RAW_NOTE" not in message
    assert "primary test failure" not in message


def test_hook_health_formatter_ignores_untyped_cleanup_and_renders_typed_wrapped_cause():
    i = PRODUCTION_INSTALLER
    cause = OSError("DO_NOT_RENDER_RAW_PATH")
    error = i._hook_health_failure(cause)
    cause._posix_hook_health_cleanup = "DO_NOT_RENDER_UNTYPED"
    error.add_note("DO_NOT_RENDER_RAW_NOTE")
    bare = i._installer_failure_text(error)
    assert "hook-health-cleanup=" not in bare
    assert "DO_NOT_RENDER" not in bare
    cause._posix_hook_health_cleanup = i._PosixHookHealthCleanup(False, True)
    message = i._installer_failure_text(error)
    assert message.startswith("E_HOOK_HEALTH_FAILED | context=health |")
    assert "hook-health-cleanup=stderr-close-failed" in message.split(" | ")
    assert "DO_NOT_RENDER" not in message


@pytest.mark.parametrize("scope", ["repo", "global"])
@pytest.mark.parametrize("mode", [
    "preview", "apply", "no-hooks", "ready-preview", "vanished-apply",
    "unknown-home-preview", "unknown-home-apply",
    *[pytest.param(case, marks=pytest.mark.skipif(os.name != "posix", reason="POSIX execute permission"))
      for case in ("not-executable-preview", "not-executable-apply", "executable-preview",
                   "invalid-parent-preview", "invalid-parent-apply")],
])
def test_ordinary_codex_install_checks_hook_prerequisite_before_placement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys, scope: str, mode: str
) -> None:
    home, repo = tmp_path / "home", tmp_path / "repo"
    home.mkdir()
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.delenv("ORCHESTRARIUM_NO_HYPOTHESIS_HOOK", raising=False)
    command = tmp_path / "private-codex-executable.py"
    ran = tmp_path / "provider-was-launched"
    if mode in {"ready-preview", "vanished-apply"}:
        command.write_text(f"from pathlib import Path\nPath({str(ran)!r}).touch()\n", encoding="utf-8")
    if mode.startswith("unknown-home-"):
        # os.path.expanduser leaves an unknown home unchanged on POSIX and Windows.
        token = "~private-codex-executable-no-home"
        command = Path(token) / "codex"
        expanduser = os.path.expanduser
        monkeypatch.setattr(os.path, "expanduser", lambda p: p if str(p).startswith(token) else expanduser(p))
    if mode.startswith(("not-executable-", "executable-")):
        command = tmp_path / "private-codex-executable"
        command.write_text(f"#!/bin/sh\ntouch '{ran}'\n", encoding="utf-8")
        command.chmod(0o700 if mode == "executable-preview" else 0o600)
    if mode.startswith("invalid-parent-"):
        # A missing path component must not disappear during canonicalization.
        command.write_text(f"from pathlib import Path\nPath({str(ran)!r}).touch()\n", encoding="utf-8")
        command = tmp_path / "absent" / ".." / command.name
        assert not os.path.isfile(command)
    monkeypatch.setenv("CODEX_BIN", str(command))
    watched = home if scope == "global" else repo
    if scope == "repo":
        target = watched / ".codex"
        target.mkdir()
        (target / "independent.txt").write_text("preserve", encoding="utf-8")

    def snapshot():
        return {p.relative_to(watched).as_posix(): p.read_bytes() if p.is_file() else None
                for p in watched.rglob("*") if ".git" not in p.relative_to(watched).parts}

    before = snapshot()
    expected_after = dict(before)
    domains = ()
    if mode == "vanished-apply":
        # The preflight admits both selected receipt writers before entering
        # the transaction; their ordinary service markers intentionally persist
        # when the later hook prerequisite disappears.
        lease = PRODUCTION_INSTALLER._load_module_from_path(
            "orche_prerequisite_receipt_writer_expectation",
            ROOT / "scripts/installation/receipt_writer_lease.py",
        )
        domains = tuple(lease.bind_receipt(path, fresh_allowed=True) for path in (
            watched / ".agents" / "skills" / PRODUCTION_INSTALLER._NONLEAD_RECEIPT_NAME,
            watched / ".codex" / PRODUCTION_INSTALLER._PROVIDER_RECEIPT_NAME,
        ))
        assert len({domain.lock for domain in domains}) == 2
        for domain in domains:
            relative = domain.lock.relative_to(watched).as_posix()
            assert relative not in expected_after
            expected_after[relative] = domain.payload()

    transactions = []
    original_enter = PRODUCTION_INSTALLER._InstallTransaction.__enter__
    def observe_enter(transaction):
        transactions.append(transaction.enabled)
        if transaction.enabled and mode == "vanished-apply":
            monkeypatch.setenv("CODEX_BIN", str(tmp_path / "private-codex-executable-vanished.py"))
        return original_enter(transaction)
    monkeypatch.setattr(PRODUCTION_INSTALLER._InstallTransaction, "__enter__", observe_enter)
    args = ["--global"] if scope == "global" else []
    if not mode.endswith("apply"):
        args.append("--dry-run")
    if mode == "no-hooks":
        args.append("--no-hypothesis-hook")
    result = PRODUCTION_INSTALLER.install("codex", args)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    for domain in domains:
        domain.assert_parent()
        metadata = domain.lock.lstat()
        assert stat.S_ISREG(metadata.st_mode) and metadata.st_ino and metadata.st_nlink == 1
        assert not getattr(metadata, "st_file_attributes", 0) & getattr(
            stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0
        )
    assert snapshot() == expected_after
    assert "private-codex-executable" not in output
    assert not ran.exists()
    if mode.endswith("apply"):
        assert result == 1 and "context=health-client-resolution" in output, output
        assert (True in transactions) == (mode == "vanished-apply"), transactions
    else:
        assert result == 0 and "DRY-RUN" in output, output
        assert True not in transactions
        expected_warning = mode in {"preview", "unknown-home-preview", "not-executable-preview", "invalid-parent-preview"}
        assert ("Codex hook prerequisite not met" in output) == expected_warning, output
        if expected_warning:
            assert "context=health-client-resolution" in output, output

def test_ordinary_hook_command_does_not_mask_unrelated_resolution_failure(monkeypatch):
    health = PRODUCTION_INSTALLER._hook_health_module(ROOT)

    def broken_lookup(_):
        raise RuntimeError("unexpected lookup regression")

    monkeypatch.setattr(health.shutil, "which", broken_lookup)
    with pytest.raises(RuntimeError, match="unexpected lookup regression"):
        PRODUCTION_INSTALLER._resolve_codex_hook_client(health)


@pytest.mark.skipif(os.name != "posix", reason="POSIX path component traversal")
@pytest.mark.parametrize("selector", [
    "absent/../client.PY", "regular/../client.PY", "client.PY/", "client.PY/.", "cycle", "cycle/../client.PY",
])
def test_codex_hook_command_preserves_operator_selected_path(tmp_path, selector):
    health = PRODUCTION_INSTALLER._hook_health_module(ROOT)
    client = tmp_path / "client.PY"
    client.write_bytes(b"# inert Python fixture")
    (tmp_path / "regular").write_bytes(b"not a directory")
    (tmp_path / "cycle").symlink_to("cycle")
    # Keep the supplied spelling, including trailing slashes and dots.
    raw = str(tmp_path) + "/" + selector
    assert not os.path.isfile(raw)
    with pytest.raises(ValueError, match="^FAIL CODEX_HOOK_LIST_UNAVAILABLE:"):
        health.resolve_codex_command(raw)
    (tmp_path / "exists").mkdir()
    assert health.resolve_codex_command(str(tmp_path / "exists" / ".." / client.name)) == [
        str(Path(sys.executable).resolve()), "-B", str(client.resolve())
    ]

"""The common console front door selects; existing installers own effects."""
import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]

@pytest.fixture
def installer(monkeypatch):
    spec = importlib.util.spec_from_file_location('root_selection_installer', ROOT / 'install.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls = []
    monkeypatch.setattr(module, '_run_production', lambda name, args: calls.append((name, list(args))) or 0)
    monkeypatch.setattr(module, '_has_menu_terminal', lambda: True)
    return module, calls


def answer(monkeypatch, *answers):
    values = iter(answers)
    monkeypatch.setattr('builtins.input', lambda prompt: next(values))


def test_explicit_clients_forward_existing_installer_arguments(installer):
    module, calls = installer
    assert module.main(['--clients', 'claude', 'codex', '--target', '/tmp/two words', '--dry-run']) == 0
    assert calls == [('codex', ['--target', '/tmp/two words', '--dry-run']),
                     ('claude', ['--target', '/tmp/two words', '--dry-run'])]


def test_duplicate_clients_do_not_duplicate_operations(installer):
    module, calls = installer
    assert module.main(['--clients', 'codex', 'codex', '--global']) == 0
    assert calls == [('codex', ['--global'])]


def test_shared_hook_runtime_selects_codex_without_interactive_selection(installer):
    module, calls = installer
    assert module.main(['--global', '--shared-hook-runtime', '--dry-run']) == 0
    assert calls == [('codex', ['--global', '--shared-hook-runtime', '--dry-run'])]


def test_shared_hook_runtime_rejects_other_client_selection_before_effects(installer):
    module, calls = installer
    with pytest.raises(SystemExit):
        module.main(['--clients', 'codex', 'claude', '--global', '--shared-hook-runtime'])
    assert calls == []


@pytest.mark.parametrize("missing_stdin", (False, True))
def test_noninteractive_without_selection_has_no_effect(installer, monkeypatch, missing_stdin):
    module, calls = installer
    monkeypatch.setattr(module, '_has_menu_terminal', lambda: False)
    assert module.main(['--global']) == 2
    assert not calls


@pytest.mark.parametrize('choice', ['q', '', '0', '999', '1,garbage'])
def test_cancel_or_invalid_selection_never_expands_scope(installer, monkeypatch, choice):
    module, calls = installer
    answer(monkeypatch, choice)
    assert module.main(['--global']) in (0, 2)
    assert not calls


def test_menu_previews_then_applies_exact_selected_clients(installer, monkeypatch):
    module, calls = installer
    answer(monkeypatch, '2,1', 'y')
    assert module.main(['--global']) == 0
    assert calls == [('codex', ['--global', '--dry-run']), ('claude', ['--global', '--dry-run']),
                     ('codex', ['--global']), ('claude', ['--global'])]


def test_cancel_after_preview_never_applies(installer, monkeypatch):
    module, calls = installer
    answer(monkeypatch, '1', 'n')
    assert module.main(['--global']) == 0
    assert calls == [('codex', ['--global', '--dry-run'])]


def test_preview_failure_blocks_apply(installer, monkeypatch):
    module, calls = installer
    answer(monkeypatch, '1')
    monkeypatch.setattr(module, '_run_production', lambda name, args: calls.append((name, args)) or 7)
    assert module.main(['--global']) == 7
    assert calls == [('codex', ['--global', '--dry-run'])]


def test_list_clients_never_invokes_installer(installer):
    module, calls = installer
    assert module.main(['--list-clients']) == 0
    assert not calls


def test_uninstall_menu_requires_confirmation_then_sets_apply(installer, monkeypatch):
    module, calls = installer
    answer(monkeypatch, "2", "y")
    assert module.main(["--uninstall", "--global"]) == 0
    assert calls == [("claude", ["--uninstall", "--global", "--dry-run"]),
                     ("claude", ["--uninstall", "--global", "--apply"])]


@pytest.mark.parametrize("no_bytecode", (False, True))
@pytest.mark.parametrize("platform, attached, missing", [
    ("linux", False, ()),
    ("win32", True, ()),
    ("win32", False, ()),
    ("win32", False, ("stdin", "stdout")),
])
def test_every_client_uses_one_command_entrypoint(monkeypatch, no_bytecode, platform, attached, missing):
    from types import SimpleNamespace
    spec = importlib.util.spec_from_file_location("common_client_entry_test", ROOT / "install.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    executable = module.sys.executable
    streams = {name: None if name in missing else object() for name in ("stdin", "stdout", "stderr")}
    monkeypatch.setattr(module, "sys", SimpleNamespace(executable=executable,
                        dont_write_bytecode=no_bytecode, platform=platform, **streams))
    import python_installer_bootstrap as bootstrap
    monkeypatch.setattr(bootstrap, "sys", module.sys)
    monkeypatch.setattr(bootstrap, "_windows_console_attached", lambda: attached)
    calls = []
    no_window, null = 0x08000000, object()
    def run(argv, **options):
        calls.append(argv)
        assert options.pop("env", None) is None
        if platform == "win32" and not attached:
            expected = {name: null if stream is None else stream for name, stream in streams.items()}
            assert options == {"creationflags": no_window, **expected}
        else:
            assert options == {}
        return SimpleNamespace(returncode=23)
    fake_subprocess = SimpleNamespace(run=run, CREATE_NO_WINDOW=no_window, DEVNULL=null)
    monkeypatch.setattr(module, "subprocess", fake_subprocess)
    monkeypatch.setattr(bootstrap, "subprocess", fake_subprocess)
    for name, _ in module.CLIENTS:
        assert module._run_production(name, ["--dry-run"]) == 23
    prefix = [executable, "-B"] if no_bytecode else [executable]
    assert calls == [prefix + [str(ROOT / "scripts/install-client.py"), "--client", name, "--dry-run"]
                     for name, _ in module.CLIENTS]


def test_primary_client_and_unknown_adapter_fail_closed(installer):
    module, calls = installer
    assert [name for name, client in module.CLIENT_CATALOG.items() if client["primary"]] == ["codex"]
    with pytest.raises(SystemExit):
        module.main(["--clients", "unknown-host", "--global"])
    assert calls == []


def test_partial_uninstall_reports_preserved_state_and_unattempted_clients(installer, monkeypatch, capsys):
    module, calls = installer
    monkeypatch.setattr(module, '_run_production', lambda name, args: calls.append((name,args)) or 2)
    assert module.main(['--clients','codex','claude','--global','--uninstall','--apply']) == 2
    output=capsys.readouterr().out
    assert 'STOPPED (2)' in output and 'installer report' in output.lower()
    assert 'claude: NOT ATTEMPTED' in output
    assert len(calls)==1


@pytest.mark.parametrize(("next_status", "expected_calls"), [
    (0, ("codex", "claude", "antigravity")),
    (7, ("codex", "claude")),
    (130, ("codex", "claude")),
])
def test_partial_install_has_distinct_status_and_only_true_failure_stops_next_client(
    installer, monkeypatch, capsys, next_status, expected_calls
):
    from _module_loading_support import load_module
    backend = load_module(ROOT / "scripts/production_installer.py", "partial_install_result")
    module, calls = installer

    def run(name, args):
        calls.append((name, list(args)))
        if name == "codex":
            # Use the real result producer; no provider start, write or install.
            return backend._finish_install_result(
                name, "isolated", False, True, None, None,
                held_documents=(".codex/AGENTS.md",))
        return next_status if name == "claude" else 0

    monkeypatch.setattr(module, "_run_production", run)
    result = module.main(["--clients", "codex", "claude", "antigravity", "--global"])
    assert result == (next_status or module.INSTALL_PARTIAL_EXIT)
    assert calls == [(name, ["--global"]) for name in expected_calls]
    output = capsys.readouterr().out
    assert "RESULT: PARTIAL" in output and ".codex/AGENTS.md" in output
    assert f"codex: PARTIAL ({module.INSTALL_PARTIAL_EXIT})" in output
    assert "codex: COMPLETE" not in output
    if next_status:
        assert f"claude: STOPPED ({next_status})" in output
        assert "antigravity: NOT ATTEMPTED" in output
    else:
        assert "claude: COMPLETE (0)" in output and "antigravity: COMPLETE (0)" in output


def test_preview_of_held_documents_can_still_offer_independent_apply(installer, monkeypatch, capsys):
    from _module_loading_support import load_module
    backend = load_module(ROOT / "scripts/production_installer.py", "partial_preview_result")
    module, calls = installer

    def run(name, args):
        calls.append((name, list(args)))
        return backend._finish_install_result(
            name, "isolated", True, False, None, None, held_documents=(".codex/AGENTS.md",))

    answer(monkeypatch, "1", "n")
    monkeypatch.setattr(module, "_run_production", run)
    assert module.main(["--global"]) == 0
    assert calls == [("codex", ["--global", "--dry-run"])]
    output = capsys.readouterr().out
    assert "instruction documents held: .codex/AGENTS.md" in output
    assert "codex: PREVIEW COMPLETE (0)" in output


def test_successful_preview_is_not_reported_as_applied(installer, capsys):
    module, calls=installer
    assert module.main(['--clients','codex','--global','--dry-run'])==0
    assert 'PREVIEW' in capsys.readouterr().out


def test_conflicting_lifecycle_operations_are_rejected_before_install():
    from _module_loading_support import load_module
    backend=load_module(ROOT/'scripts/production_installer.py','exclusive_lifecycle_ops')
    assert backend.install('codex', ['--uninstall','--materialize-legacy-skills','--apply']) == 2


def test_legacy_dryrun_alias_never_prompts_for_apply(installer,monkeypatch,capsys):
    module,calls=installer
    answer(monkeypatch,'1')
    assert module.main(['--global','-DryRun'])==0
    assert calls==[('codex',['--global','-DryRun'])]
    assert 'PREVIEW COMPLETE' in capsys.readouterr().out


@pytest.mark.parametrize("provider", ["codex", "claude"])
def test_project_preview_uses_callers_repository_not_installer_source(tmp_path, provider):
    """Changing the child cwd to the distribution root must not redirect installs."""
    import os
    import shutil
    import subprocess
    import sys

    git = shutil.which("git")
    if git is None:
        pytest.skip("Git required to qualify repository-root discovery")
    project = tmp_path / "user project"
    project.mkdir()
    nested = project / "nested"
    nested.mkdir()
    home = tmp_path / "isolated home"
    home.mkdir()
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
    for key in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "GIT_DIR", "GIT_WORK_TREE"):
        env.pop(key, None)
    subprocess.run([git, "init", "-q", str(project)], check=True, env=env)
    result = subprocess.run(
        [sys.executable, str(ROOT / "install.py"), "--clients", provider,
         "--dry-run", "--no-hypothesis-hook"],
        cwd=nested, env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    target_lines = [line for line in result.stdout.splitlines() if line.startswith("Target: ")]
    assert target_lines == ["Target: " + str(project.resolve() / ("." + provider))]
    assert not (project / ("." + provider)).exists()
    assert not (project / ".agents").exists()


@pytest.mark.parametrize("flag", ["--dry-run", "-DryRun"])
@pytest.mark.parametrize("statuses,expected", [((7, 0), 7), ((7, 9), 7), ((0, 9), 9), ((0, 0), 0)])
def test_dry_run_collects_each_client_result(installer, monkeypatch, capsys, flag, statuses, expected):
    module, calls = installer
    outcomes = dict(zip(("codex", "claude"), statuses))
    def run(name, args):
        calls.append((name, list(args)))
        return outcomes[name]
    monkeypatch.setattr(module, "_run_production", run)
    forwarded = ["--global", flag, "--no-hypothesis-hook"]
    assert module.main(["--clients", "codex", "claude", *forwarded]) == expected
    assert calls == [("codex", forwarded), ("claude", forwarded)]
    output = capsys.readouterr().out
    assert "NOT ATTEMPTED" not in output
    for name, status in outcomes.items():
        label = "PREVIEW COMPLETE" if status == 0 else "STOPPED"
        assert f"{name}: {label} ({status})" in output


def test_common_preview_argument_failure_is_reported_for_all_clients(installer, monkeypatch):
    module, calls = installer
    monkeypatch.setattr(module, "_run_production", lambda name, args: calls.append((name, list(args))) or 2)
    args = ["--global", "--dry-run", "--unknown-common-option"]
    assert module.main(["--clients", "codex", "claude", *args]) == 2
    assert calls == [("codex", args), ("claude", args)]


def test_menu_failed_batch_preview_never_prompts_or_applies(installer, monkeypatch):
    module, calls = installer
    answer(monkeypatch, "1,2")
    monkeypatch.setattr(module, "_run_production", lambda name, args: calls.append((name, list(args))) or (7 if name == "codex" else 0))
    assert module.main(["--global"]) == 7
    assert calls == [("codex", ["--global", "--dry-run"]), ("claude", ["--global", "--dry-run"])]


@pytest.mark.parametrize("operation", ["--uninstall", "--materialize-legacy-skills"])
@pytest.mark.parametrize("second_status", [0, 9])
def test_implicit_lifecycle_preview_collects_each_client_result(installer, monkeypatch, capsys, operation, second_status):
    module, calls = installer
    forwarded = ["--global", operation]
    monkeypatch.setattr(
        module, "_run_production",
        lambda name, args: calls.append((name, list(args))) or (7 if name == "codex" else second_status),
    )
    assert module.main(["--clients", "codex", "claude", *forwarded]) == 7
    assert calls == [("codex", forwarded), ("claude", forwarded)]
    output = capsys.readouterr().out
    assert "codex: STOPPED (7)" in output
    if second_status:
        assert f"claude: STOPPED ({second_status})" in output
    else:
        assert "claude: PREVIEW COMPLETE (0)" in output
    assert "NOT ATTEMPTED" not in output


def test_new_client_preserves_existing_menu_order_and_is_selectable(installer, monkeypatch):
    module, calls = installer
    assert [name for name, _ in module.CLIENTS] == ["codex", "claude", "antigravity"]
    answer(monkeypatch, "3")
    assert module.main(["--dry-run"]) == 0
    assert calls == [("antigravity", ["--dry-run"])]


def test_client_detection_uses_declared_native_command(installer, monkeypatch):
    module, calls = installer
    checked = []
    monkeypatch.setattr(module.shutil, "which", lambda command: checked.append(command))
    assert module.main(["--list-clients"]) == 0
    assert checked == ["codex", "claude", "agy"]
    assert not calls

"""Relative bundle launch must never fall back to ambient Python."""
from synthetic_bundle_support import build_synthetic_bundle
import importlib.util
import json
import hashlib
import os
import subprocess
import sys
from pathlib import Path
import pytest

PATH = Path(__file__).resolve().parents[1] / 'scripts/distribution/launch.py'

@pytest.fixture
def launcher(monkeypatch):
    spec = importlib.util.spec_from_file_location('orche_bundle_launcher', PATH)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    # These synthetic bundles omit the real installer. Supply its actual
    # argument owner, not a stand-in verdict that could hide a routing defect.
    original_load = m._distribution_module
    def load_fixture_member(root, relative, name):
        if relative == "app/install.py":
            return original_load(PATH.parents[2], "install.py", name)
        return original_load(root, relative, name)
    monkeypatch.syspath_prepend(str(PATH.parents[2] / "scripts"))
    monkeypatch.setattr(m, "_distribution_module", load_fixture_member)
    return m


@pytest.fixture
def interactive_menu(launcher, monkeypatch):
    # These tests exercise the argument owner, not the host test runner's stdin.
    load = launcher._distribution_module

    def load_with_menu(root, relative, name):
        owner = load(root, relative, name)
        if relative == "app/install.py":
            monkeypatch.setattr(owner, "_has_menu_terminal", lambda: True)
        return owner

    monkeypatch.setattr(launcher, "_distribution_module", load_with_menu)


def bundle(tmp_path, launcher):
    root = tmp_path / 'bundle with spaces'
    (root / 'python/bin').mkdir(parents=True)
    (root / 'app').mkdir()
    exe = root / 'python/bin/python3'
    exe.write_bytes(b'synthetic interpreter; never executed')
    (root / 'app/install.py').write_text('# synthetic entry')
    evidence = b'{}'
    (root / 'runtime-evidence.json').write_bytes(evidence)
    data = {'schemaVersion': 3, 'product': 'Orche', 'release': 'development',
            'runtimeProfile': 'cpython-stdlib-only',
            'target': launcher.current_target(), 'python': 'python/bin/python3',
            'entry': 'app/install.py',
            'runtimeEvidence': 'runtime-evidence.json',
            'runtimeEvidenceSha256': hashlib.sha256(evidence).hexdigest()}
    (root / 'bundle.json').write_text(json.dumps(data))
    return root, exe, data


def test_relative_launch_survives_relocation(launcher, tmp_path, monkeypatch):
    root, exe, _ = bundle(tmp_path, launcher)
    moved = root.with_name('moved Ω'); root.rename(moved)
    monkeypatch.chdir(tmp_path)
    python, entry = launcher.resolve_launch(moved, moved / 'python/bin/python3')
    assert python == moved / 'python/bin/python3'
    assert entry == moved / 'app/install.py'


@pytest.mark.parametrize('path', ['../outside', '/outside', 'C:/outside', r'..\outside'])
def test_manifest_escape_refused(launcher, tmp_path, path):
    root, exe, data = bundle(tmp_path, launcher)
    data['python'] = path
    (root / 'bundle.json').write_text(json.dumps(data))
    with pytest.raises(ValueError): launcher.resolve_launch(root, exe)


def test_wrong_interpreter_refused(launcher, tmp_path):
    root, exe, _ = bundle(tmp_path, launcher)
    other = tmp_path / 'python'; other.write_bytes(exe.read_bytes())
    with pytest.raises(ValueError): launcher.resolve_launch(root, other)


def test_missing_interpreter_has_no_fallback(launcher, tmp_path):
    root, exe, _ = bundle(tmp_path, launcher); exe.unlink()
    with pytest.raises((ValueError, OSError)): launcher.resolve_launch(root, exe)


def test_wrong_target_refused(launcher, tmp_path):
    root, exe, data = bundle(tmp_path, launcher); data['target'] = 'unsupported'
    (root / 'bundle.json').write_text(json.dumps(data))
    with pytest.raises(ValueError): launcher.resolve_launch(root, exe)


def test_symlink_escape_refused(launcher, tmp_path):
    root, exe, _ = bundle(tmp_path, launcher)
    outside = tmp_path / 'outside'; outside.write_bytes(exe.read_bytes())
    exe.unlink()
    try: exe.symlink_to(outside)
    except OSError as error:
        if getattr(error, 'winerror', None) == 1314: pytest.skip('Windows symlink privilege required')
        raise
    with pytest.raises(ValueError): launcher.resolve_launch(root, exe)


def test_python_environment_isolated_without_changing_other_inputs(launcher):
    source = {'PATH':'existing', 'PYTHONHOME':'bad', 'pythonpath':'bad', 'CODEX_HOME':'selected'}
    result = launcher.child_environment(source)
    assert result == {'PATH':'existing','CODEX_HOME':'selected','PYTHONNOUSERSITE':'1',
                      'PYTHONDONTWRITEBYTECODE':'1'}
    assert source['PYTHONHOME'] == 'bad'


def test_duplicate_manifest_keys_refused(launcher, tmp_path):
    root, exe, data = bundle(tmp_path, launcher)
    raw = json.dumps(data)
    (root/'bundle.json').write_text(raw[:-1] + ', "product":"Orche"}')
    with pytest.raises(ValueError): launcher.resolve_launch(root,exe)


def test_child_reexec_uses_bundle_and_preserves_argument_boundaries(launcher, tmp_path, monkeypatch, interactive_menu):
    root, exe, data = bundle(tmp_path, launcher)
    monkeypatch.setattr(launcher,'__file__',str(root/'launch.py'))
    monkeypatch.setattr(launcher.sys,'executable',str(exe))
    monkeypatch.setenv('PYTHONHOME','hostile')
    calls=[]
    monkeypatch.setattr(launcher,'_exec_child',lambda *values:(calls.append(values),0)[1])
    monkeypatch.setattr(sys.stdin, 'isatty', lambda: True)
    assert launcher.main(['--permanent-runtime','--target','path with spaces','--allow-unsafe-target'])==0
    path,args,env,options=calls[0]
    assert isinstance(options, dict) if sys.platform == 'win32' else options is None
    assert path==str(exe)
    assert args==[str(exe),'-I','-B',str(root/'app/install.py'),'--target','path with spaces','--allow-unsafe-target']
    assert 'PYTHONHOME' not in env and env['PYTHONNOUSERSITE']=='1'


def test_explicit_retention_runs_before_reexec(launcher,tmp_path,monkeypatch,interactive_menu):
    root,exe,data=bundle(tmp_path,launcher)
    destination=tmp_path/'retained'
    monkeypatch.setattr(launcher,'__file__',str(root/'launch.py'))
    monkeypatch.setattr(launcher.sys,'executable',str(exe))
    prepared=[]
    def retain(source,target):
        prepared.append((source,target))
        (target/'python/bin').mkdir(parents=True)
        (target/'python/bin/python3').write_bytes(b'not executed')
        (target/'launch.py').write_text('# retained entry')
        return target/'python/bin/python3',target/'launch.py'
    monkeypatch.setattr(launcher,'retain_bundle',retain,raising=False)
    calls=[];monkeypatch.setattr(launcher,'_exec_child',lambda *args:(calls.append(args),0)[1])
    monkeypatch.setattr(sys.stdin, 'isatty', lambda: True)
    assert launcher.main(['--retain-to',str(destination),'--global'])==0
    assert prepared==[(root,destination)]
    assert calls[0][1]==[str(destination/'python/bin/python3'),'-I','-B',str(destination/'launch.py'),'--permanent-runtime','--global']


def test_official_sdk_setup_preview_keeps_selected_worker_path(launcher, tmp_path, monkeypatch):
    root, exe, _ = bundle(tmp_path, launcher)
    monkeypatch.setattr(launcher, '__file__', str(root/'launch.py'))
    monkeypatch.setattr(launcher.sys, 'executable', str(exe))
    calls = []
    monkeypatch.setattr(launcher, '_exec_child', lambda *args: (calls.append(args), 0)[1])
    arguments = ['--sdk-setup', 'claude', '--sdk-venv', str(tmp_path/'selected worker')]
    assert launcher.main(['--permanent-runtime', *arguments]) == 0
    assert calls[0][1] == [str(exe), '-I', '-B', str(root/'app/install.py'), *arguments]
    assert not (tmp_path/'selected worker').exists()


def test_missing_retention_target_never_executes(launcher,tmp_path,monkeypatch):
    root,exe,_=bundle(tmp_path,launcher)
    monkeypatch.setattr(launcher,'__file__',str(root/'launch.py'))
    monkeypatch.setattr(launcher.sys,'executable',str(exe))
    calls=[];monkeypatch.setattr(launcher,'_exec_child',lambda *args:(calls.append(args),0)[1])
    assert launcher.main(['--retain-to'])==2
    assert not calls


def synthetic_application(builder, tmp_path):
    source = tmp_path / 'source'
    template = PATH.parents[2]
    for entry in builder.APP_INPUTS:
        selected = source / entry
        if (template / entry).is_dir():
            selected.mkdir(parents=True)
        else:
            selected.parent.mkdir(parents=True, exist_ok=True)
            selected.write_bytes((template / entry).read_bytes())
    distribution = source / 'scripts/distribution'
    distribution.mkdir()
    for name in ('build.py', 'launch.py'):
        (distribution / name).write_bytes(PATH.with_name(name).read_bytes())
    return source


def test_retention_uses_shared_builder_and_refuses_existing_target(launcher,tmp_path):
    spec=importlib.util.spec_from_file_location('build_fixture',PATH.with_name('build.py'))
    builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
    target=launcher.current_target()
    runtime=tmp_path/'runtime'
    exe=runtime/builder.TARGETS[target];exe.parent.mkdir(parents=True)
    exe.write_bytes(b'synthetic interpreter; never executed')
    source=build_synthetic_bundle(builder, synthetic_application(builder, tmp_path),runtime,tmp_path/'original',target=target,release='development')
    (tmp_path/'parent').mkdir()
    destination=tmp_path/'parent'/'..'/'permanent Ω'
    python,entry=launcher.retain_bundle(source,destination)
    assert python.read_bytes()==exe.read_bytes()
    assert entry.read_bytes()==PATH.read_bytes()
    assert (destination/'app/install.py').read_bytes()==(source/'app/install.py').read_bytes()
    marker=destination/'user';marker.write_text('keep')
    with pytest.raises(FileExistsError):launcher.retain_bundle(source,destination)
    assert marker.read_text()=='keep'


def test_relative_retention_destination_refused(launcher,tmp_path):
    root,_,_=bundle(tmp_path,launcher)
    with pytest.raises(ValueError):launcher.retain_bundle(root,Path('relative'))


def test_retention_failure_does_not_start_installer(launcher,tmp_path,monkeypatch):
    root,exe,_=bundle(tmp_path,launcher)
    monkeypatch.setattr(launcher,'__file__',str(root/'launch.py'))
    monkeypatch.setattr(launcher.sys,'executable',str(exe))
    def fail(*args):raise FileExistsError('occupied destination')
    monkeypatch.setattr(launcher,'retain_bundle',fail)
    calls=[];monkeypatch.setattr(launcher,'_exec_child',lambda *args:(calls.append(args),0)[1])
    assert launcher.main(['--retain-to',str(tmp_path/'occupied'),'--clients','codex','--global'])==2
    assert calls==[]


@pytest.mark.parametrize(('phase', 'failure', 'category'), [
    ('admission', OSError, None),
    ('copy', PermissionError, 'permission denied'),
    ('copy', FileExistsError, 'file already exists'),
    ('copy', FileNotFoundError, 'file not found'),
    ('copy', UnicodeError, 'invalid text encoding'),
    ('copy', ValueError, 'invalid bundle or destination data'),
    ('copy', OSError, 'I/O failure'),
])
def test_retain_only_failure_identifies_phase_without_disclosing_paths(
    launcher, tmp_path, monkeypatch, capsys, phase, failure, category,
):
    root, exe, _ = bundle(tmp_path, launcher)
    destination = tmp_path / 'new retained output'
    monkeypatch.setattr(launcher, '__file__', str(root / 'launch.py'))
    monkeypatch.setattr(launcher.sys, 'executable', str(exe))
    private = str(tmp_path / 'private-runtime-path')
    copies = []

    def refuse_admission(*args, retain_only=False):
        assert retain_only is True
        raise OSError(private)

    def refuse_copy(source, target):
        copies.append((source, target))
        raise failure(private)

    if phase == 'admission':
        monkeypatch.setattr(launcher, 'resolve_launch', refuse_admission)
    monkeypatch.setattr(launcher, 'retain_bundle', refuse_copy)
    monkeypatch.setattr(launcher, '_installer_intent', lambda *args: pytest.fail('installer parsed'))
    monkeypatch.setattr(launcher, '_exec_child', lambda *args: pytest.fail('installer launched'))

    assert launcher.main(['--retain-only', str(destination)]) == 2
    output = capsys.readouterr()
    assert output.out == ''
    assert private not in output.err and str(destination) not in output.err
    assert 'No pack installation started' in output.err
    assert copies == ([(root, destination)] if phase == 'copy' else [])
    assert not destination.exists()
    if phase == 'admission':
        assert 'retain-only bundle or runner admission failed' in output.err
    else:
        assert 'retain-only copy, assembly or readback not confirmed' in output.err
        assert f'Reason category: {category}.' in output.err


def test_manifest_symlink_outside_bundle_refused(launcher,tmp_path):
    root,exe,_=bundle(tmp_path,launcher)
    outside=tmp_path/'outside-manifest.json'
    (root/'bundle.json').rename(outside)
    try:(root/'bundle.json').symlink_to(outside)
    except OSError as error:
        if getattr(error,'winerror',None)==1314:pytest.skip('Windows symlink privilege required')
        raise
    with pytest.raises(ValueError):launcher.resolve_launch(root,exe)


def test_dangling_retention_name_is_not_followed(launcher, tmp_path):
    spec = importlib.util.spec_from_file_location('retention_build_test', PATH.with_name('build.py'))
    builder = importlib.util.module_from_spec(spec); spec.loader.exec_module(builder)
    runtime = tmp_path / 'runtime'
    exe = runtime / builder.TARGETS[launcher.current_target()]
    exe.parent.mkdir(parents=True); exe.write_bytes(b'synthetic; never executed')
    root = build_synthetic_bundle(builder, synthetic_application(builder, tmp_path), runtime, tmp_path / 'original',
                         target=launcher.current_target(), release='development')
    redirect = tmp_path / 'outside-selected-name'
    chosen = tmp_path / 'chosen'
    try:
        chosen.symlink_to(redirect, target_is_directory=True)
    except OSError as error:
        if getattr(error, 'winerror', None) == 1314:
            pytest.skip('Windows symlink privilege required')
        raise
    with pytest.raises((FileExistsError, ValueError)):
        launcher.retain_bundle(root, chosen)
    assert chosen.is_symlink()
    assert not redirect.exists()


def test_apply_requires_explicit_runtime_lifetime(launcher, tmp_path, monkeypatch, capsys):
    root, exe, _ = bundle(tmp_path, launcher)
    monkeypatch.setattr(launcher, '__file__', str(root / 'launch.py'))
    monkeypatch.setattr(launcher.sys, 'executable', str(exe))
    calls = []
    monkeypatch.setattr(launcher, '_exec_child', lambda *args: (calls.append(args), 0)[1])
    assert launcher.main(['--clients', 'codex']) == 2
    assert calls == []
    assert '--retain-to' in capsys.readouterr().err


@pytest.mark.parametrize('args', [['--list-clients'], ['--help'], ['--clients', 'codex', '--dry-run']])
def test_read_only_launch_needs_no_permanent_placement(launcher, tmp_path, monkeypatch, args):
    root, exe, _ = bundle(tmp_path, launcher)
    monkeypatch.setattr(launcher, '__file__', str(root / 'launch.py'))
    monkeypatch.setattr(launcher.sys, 'executable', str(exe))
    calls = []
    monkeypatch.setattr(launcher, '_exec_child', lambda *values: (calls.append(values), 0)[1])
    assert launcher.main(args) == 0
    assert calls[0][1] == [str(exe), '-I', '-B', str(root/'app/install.py'), *args]


@pytest.mark.parametrize('args', [['--list-clients'], ['--help'], ['-h'],
                                  ['--clients', 'codex', '--dry-run'],
                                  ['--clients', 'codex', '-DryRun']])
def test_read_only_launch_skips_explicit_retention(launcher, tmp_path, monkeypatch, capsys, args):
    root, exe, _ = bundle(tmp_path, launcher)
    destination = tmp_path / 'unused retention'
    monkeypatch.setattr(launcher, '__file__', str(root / 'launch.py'))
    monkeypatch.setattr(launcher.sys, 'executable', str(exe))
    def retain(source, target):
        target.mkdir()
        return exe, root / 'app/install.py'
    monkeypatch.setattr(launcher, 'retain_bundle', retain)
    calls = []
    monkeypatch.setattr(launcher, '_exec_child', lambda *values: (calls.append(values), 0)[1])
    assert launcher.main(['--retain-to', str(destination), *args]) == 0
    assert not destination.exists()
    assert calls[0][1] == [str(exe), '-I', '-B', str(root / 'app/install.py'), *args]
    assert 'not retained' in capsys.readouterr().err


@pytest.mark.parametrize('args,expected', [
    (['--clients', 'codex', '--global', '--uninstall'], 'preview'),
    (['--clients', 'codex', '--global', '--materialize-legacy-skills'], 'preview'),
    (['--clients', 'codex', '--global', '--uninstall', '--apply'], 'may-apply'),
    (['--clients', 'codex', '--global', '--materialize-legacy-skills', '--apply'], 'may-apply'),
    (['--clients', 'codex', '--target=--uninstall'], 'may-apply'),
    (['--clients', 'codex', '--', '--uninstall'], 'invalid'),
    (['--global', '--uninstall'], 'may-apply'),
    (['--clients', 'codex', '--reviewed-hook-snapshot', 'receipt.json',
      '--reviewed-hook-snapshot-sha256', 'a' * 64], 'preview'),
    (['--sdk-setup', 'claude', '--sdk-python', 'worker-python'], 'preview'),
    (['--sdk-setup', 'claude', '--sdk-venv', 'worker', '--apply'], 'may-apply'),
])
def test_bundle_intent_resolves_existing_installer_contract(launcher, monkeypatch, args, expected):
    installer = PATH.parents[2] / 'install.py'
    original_path = sys.path.copy()
    spec = importlib.util.spec_from_file_location('orche_installer_intent_test', installer)
    owner = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(owner)
        monkeypatch.setattr(owner, '_has_menu_terminal', lambda: True)
        assert owner.bundle_intent(args)[0] == expected
    finally:
        sys.path[:] = original_path


def test_windows_child_waits_and_propagates_failure(launcher, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(launcher.sys, 'platform', 'win32')
    args = ['C:/runtime with spaces/python.exe', '-I', 'C:/app space/install.py', 'value & literal']
    env = {'PATH': 'unchanged'}
    calls = []
    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        return SimpleNamespace(returncode=23)
    monkeypatch.setattr(launcher.subprocess, 'run', run)
    assert launcher._exec_child(args[0], args, env, {}) == 23
    assert calls == [(args, {'env': env})]
    with pytest.raises(ValueError, match='installer child'):
        launcher._exec_child(args[0], args, env, None)


def test_posix_child_keeps_exec_replacement(launcher, monkeypatch):
    monkeypatch.setattr(launcher.sys, 'platform', 'linux')
    args = ['/runtime/python', '-I', '/app/install.py']
    env = {'PATH': 'unchanged'}
    calls = []
    monkeypatch.setattr(launcher.os, 'execve', lambda *values: calls.append(values))
    assert launcher._exec_child(args[0], args, env) == 0
    assert calls == [(args[0], args, env)]


@pytest.mark.skipif(sys.platform != 'win32', reason='native Windows argument/exit contract')
def test_windows_child_preserves_real_argument_boundaries(launcher, tmp_path):
    script = tmp_path / 'child with spaces.py'
    result = tmp_path / 'argument result.json'
    script.write_text('import json, pathlib, sys\npathlib.Path(sys.argv[1]).write_text(json.dumps(sys.argv[2:]), encoding="utf-8")\nraise SystemExit(23)\n', encoding='utf-8')
    values = ['space value', 'Unicode Ω', 'literal & not-shell', 'quote"inside', '']
    args = [sys.executable, '-I', str(script), str(result), *values]
    installer = launcher._distribution_module(PATH.parents[2], "app/install.py", "orche_native_child_owner")
    assert launcher._exec_child(sys.executable, args, launcher.child_environment(dict(os.environ)),
                                installer.installer_child_options()) == 23
    assert json.loads(result.read_text(encoding='utf-8')) == values

def test_legacy_manifest_is_not_silently_qualified(launcher, tmp_path):
    root, exe, data = bundle(tmp_path, launcher)
    data['schemaVersion'] = 1
    data.pop('runtimeEvidence')
    data.pop('runtimeEvidenceSha256')
    (root / 'bundle.json').write_text(json.dumps(data))
    with pytest.raises(ValueError, match='Unsupported'):
        launcher.resolve_launch(root, exe)


def test_changed_expected_record_refused_before_launch(launcher, tmp_path):
    root, exe, data = bundle(tmp_path, launcher)
    (root / 'runtime-evidence.json').write_bytes(b'changed')
    with pytest.raises(ValueError):
        launcher.resolve_launch(root, exe)



@pytest.mark.parametrize("args, forwarded", [
    (["--help"], None),
    (["--clients", "claude", "--global", "--dry-run"],
     ["--client", "claude", "--global", "--dry-run"]),
])
def test_preview_executes_real_entry_without_bundle_bytecode(launcher, tmp_path, monkeypatch, args, forwarded):
    root, exe, _ = bundle(tmp_path, launcher)
    source = PATH.parents[2]
    entry = root / "app/install.py"
    entry.write_bytes((source / "install.py").read_bytes())
    scripts = root / "app/scripts"
    scripts.mkdir()
    bootstrap = "python_installer_bootstrap.py"
    (scripts / bootstrap).write_bytes((source / "scripts" / bootstrap).read_bytes())
    installation = scripts / "installation"
    installation.mkdir()
    for name in ("__init__.py", "clients.py", "sdk_setup.py"):
        (installation / name).write_bytes((source / "scripts/installation" / name).read_bytes())
    (scripts / "install-client.py").write_text(
        "import sys\nfrom installation.clients import CLIENTS\n"
        "print('DISPATCH:', repr(sys.argv[1:]))\n", encoding="utf-8")
    home = tmp_path / "home"
    home.mkdir()
    actual_python = sys.executable
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("PYTHONPYCACHEPREFIX", raising=False)
    monkeypatch.setattr(launcher, "__file__", str(root / "launch.py"))
    monkeypatch.setattr(launcher.sys, "executable", str(exe))

    observed = []
    def execute(python, argv, env, windows_options):
        # The fixture's fake bundled executable is only for manifest resolution.
        # Exercise the actual installer and CPython isolation with unchanged flags.
        assert python == argv[0] == str(exe)
        result = subprocess.run(
            [actual_python, *argv[1:]], input="",
            env=env, capture_output=True, text=True, timeout=20,
        )
        observed.append(result)
        return result.returncode

    monkeypatch.setattr(launcher, "_exec_child", execute)
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert launcher.main(args) == 0, observed[0].stderr
    if forwarded is None:
        assert "Orche client selection" in observed[0].stdout
        assert "DISPATCH:" not in observed[0].stdout
    else:
        assert "DISPATCH: " + repr(forwarded) in observed[0].stdout
    after = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert after == before
    assert list(home.iterdir()) == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows runtime placement")
def test_default_retained_destination_uses_prepared_identity(launcher, tmp_path, monkeypatch):
    root, _, manifest = bundle(tmp_path, launcher)
    data = dict(schema="orche-candidate-inputs.v2", sourceCommit="a" * 40,
                builder={"filesSha256": {"scripts/distribution/build.py": "b" * 64},
                         "python": "test", "git": "test"},
                nativePins={}, release=manifest["release"], target=manifest["target"],
                runtimeEvidenceSha256=manifest["runtimeEvidenceSha256"])
    def write_candidate():
        raw = (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
        (root / "candidate-inputs.json").write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()
    base = tmp_path / "known folder"
    monkeypatch.setattr(launcher, "_windows_known_folder", lambda scope: base, raising=False)
    identity = write_candidate()
    assert launcher._default_retained_destination(root, "user") == base / "Programs/Orche/releases" / identity
    assert launcher._default_retained_destination(root, "machine") == base / "Orche/releases" / identity
    data["sourceCommit"] = "c" * 40
    other = write_candidate()
    assert other != identity
    assert launcher._default_retained_destination(root, "user").name == other
    data["release"] = "../escape"
    write_candidate()
    with pytest.raises(ValueError):
        launcher._default_retained_destination(root, "user")
    assert not base.exists()

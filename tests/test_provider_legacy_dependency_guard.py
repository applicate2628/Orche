"""Converting links alone does not complete a legacy shared-runtime upgrade."""
from pathlib import Path
from types import SimpleNamespace
import errno,hashlib,json,os,stat,subprocess
import pytest
from _module_loading_support import load_module
ROOT=Path(__file__).resolve().parents[1]
INSTALL=load_module(ROOT/'scripts/production_installer.py','legacy_dependency_guard')
CODEC=load_module(ROOT/'scripts/installation/ownership.py','legacy_dependency_codec')


def peer(root, *, current=False):
    files={}
    for name in ('.claude/agents/scripts/provider_prompt.py',
                 '.claude/skills/lead/scripts/provider_prompt.py',
                 '.claude/agents/shared/provider-prompt-projections.v1.json'):
        p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'fixture owned bytes')
        files[name]=hashlib.sha256(p.read_bytes()).hexdigest()
    if current:
        (root/'.claude/.orche-install.v1.json').write_bytes(CODEC.encode_record(files,'claude','project',configs={}))


def check(root):
    return INSTALL._require_provider_copy_isolation(ROOT,'codex','target',root/'.codex',root)


@pytest.fixture
def posix_observer(monkeypatch):
    # Exercise the POSIX observer without changing pathlib's native path class.
    monkeypatch.setattr(INSTALL, "os", SimpleNamespace(**(vars(os) | {"name": "posix"})))


@pytest.mark.parametrize(("relative", "code"), [
    (None, None),
    (".claude/agents/shared/provider-prompt-projections.v1.json", errno.EACCES),
    (".claude/agents/shared/provider-prompt-projections.v1.json", errno.EIO),
    (".claude/skills", errno.EACCES),
    (".claude/agents/shared/provider-prompt-projections.v1.json", errno.ENOENT),
])
def test_posix_peer_namespace_observation(tmp_path, monkeypatch, posix_observer, relative, code):
    if relative is None:
        check(tmp_path)
        return
    selected = tmp_path / relative
    stat_path = Path.stat

    def fail_metadata(path, *args, **kwargs):
        if code == errno.ENOENT and path == selected.parent.parent:
            # A dangling directory link does not prove the selected name absent.
            if not kwargs.get("follow_symlinks", True):
                return SimpleNamespace(st_mode=stat.S_IFLNK)
            raise FileNotFoundError(code, "fixture unresolved peer link", str(path))
        if path == selected:
            raise OSError(code, "fixture peer metadata unavailable", str(selected))
        return stat_path(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fail_metadata)
    monkeypatch.setattr(Path, "lstat", lambda path: fail_metadata(path, follow_symlinks=False))
    # Keep the regression deterministic on Python versions before 3.14 too.
    def suppress_at_selected(predicate):
        def wrapped(path, *args, **kwargs):
            return False if path == selected else predicate(path, *args, **kwargs)
        return wrapped

    for name in ("exists", "is_symlink", "is_dir"):
        monkeypatch.setattr(Path, name, suppress_at_selected(getattr(Path, name)))
    with pytest.raises(INSTALL._InstallFailure, match="E_SHARED_LAYOUT_MIGRATION_REQUIRED") as refused:
        check(tmp_path)
    diagnostic = INSTALL._installer_failure_text(refused.value)
    assert f";errno:{code};" in diagnostic
    assert "peer-receipt=lookup-file-not-found" not in diagnostic
    assert str(selected) not in diagnostic


def test_materialized_legacy_transport_requires_full_selected_update(tmp_path):
    peer(tmp_path)
    with pytest.raises(INSTALL._InstallFailure,match='E_SHARED_LAYOUT_MIGRATION_REQUIRED'):
        check(tmp_path)


def test_completed_independent_peer_does_not_block_codex(tmp_path):
    peer(tmp_path,current=True)
    check(tmp_path)


def test_old_record_without_layout_marker_is_not_independence_proof(tmp_path):
    peer(tmp_path,current=True)
    p=tmp_path/'.claude/.orche-install.v1.json';data=json.loads(p.read_bytes());data.pop('layout',None);p.write_text(json.dumps(data))
    with pytest.raises(INSTALL._InstallFailure,match='E_SHARED_LAYOUT_MIGRATION_REQUIRED'):
        check(tmp_path)


def test_independent_peer_customization_does_not_block_another_client(tmp_path):
    peer(tmp_path,current=True)
    (tmp_path/'.claude/agents/scripts/provider_prompt.py').write_bytes(b'user customized their independent client')
    check(tmp_path)


def test_layout_refusal_has_safe_actionable_public_id(tmp_path):
    peer(tmp_path)
    with pytest.raises(INSTALL._InstallFailure) as caught:
        check(tmp_path)
    text=INSTALL._installer_failure_text(caught.value)
    assert text.startswith('E_SHARED_LAYOUT_MIGRATION_REQUIRED |')
    assert 'context=migration' in text
    assert str(tmp_path) not in text
    assert 'primary-cause=kind:filesystem-error;id:unavailable;context:unavailable;errno:2;' in text
    if os.name == 'nt':
        assert ';winerror:2' in text
        assert 'peer=claude' in text.split(' | ')
        assert 'peer-receipt=lookup-file-not-found' in text.split(' | ')
        assert 'provider-ownership-missing' not in text
    else:
        assert 'peer-receipt=' not in text
    assert not (tmp_path / '.claude/.orche-install.v1.json').exists()
    assert not (tmp_path / '.agents').exists()


@pytest.mark.parametrize(('payload', 'kind'), [
    (b'{malformed private receipt data', 'unsupported'),
    (b'{"unexpected_key":"malformed private receipt data"}', 'validation-error'),
])
def test_malformed_peer_receipt_is_not_reported_as_missing(tmp_path, payload, kind):
    peer(tmp_path)
    receipt = tmp_path / '.claude/.orche-install.v1.json'
    receipt.write_bytes(payload)
    with pytest.raises(INSTALL._InstallFailure) as caught:
        check(tmp_path)
    text = INSTALL._installer_failure_text(caught.value)
    assert text.startswith('E_SHARED_LAYOUT_MIGRATION_REQUIRED |')
    assert f'primary-cause=kind:{kind};' in text
    assert 'peer-receipt=' not in text
    assert 'malformed private receipt data' not in text and str(receipt) not in text
    assert receipt.read_bytes() == payload


@pytest.mark.parametrize('code', [errno.EACCES, errno.ENOENT])
def test_peer_receipt_read_failure_is_not_reported_as_missing(tmp_path, monkeypatch, code):
    peer(tmp_path, current=True)
    receipt = tmp_path / '.claude/.orche-install.v1.json'
    read_bytes = Path.read_bytes
    before = read_bytes(receipt)

    def fail_read(path):
        if path == receipt:
            raise OSError(code, 'private receipt read failure', str(receipt))
        return read_bytes(path)

    monkeypatch.setattr(Path, 'read_bytes', fail_read)
    with pytest.raises(INSTALL._InstallFailure) as caught:
        check(tmp_path)
    text = INSTALL._installer_failure_text(caught.value)
    assert text.startswith('E_SHARED_LAYOUT_MIGRATION_REQUIRED |')
    assert 'primary-cause=kind:filesystem-error;' in text
    assert f';errno:{code};' in text
    assert 'peer-receipt=' not in text
    assert 'private receipt read failure' not in text and str(receipt) not in text
    assert read_bytes(receipt) == before


@pytest.mark.skipif(os.name != 'nt', reason='stable Win32 path-not-found code')
def test_missing_peer_receipt_does_not_claim_win32_ancestor_loss(tmp_path, monkeypatch):
    peer(tmp_path)
    receipt = tmp_path / '.claude/.orche-install.v1.json'
    stat = Path.stat

    def missing_ancestor(path, *args, **kwargs):
        if path == receipt:
            raise FileNotFoundError(0, 'private missing path', str(receipt), 3)
        return stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'stat', missing_ancestor)
    with pytest.raises(INSTALL._InstallFailure) as caught:
        check(tmp_path)
    text = INSTALL._installer_failure_text(caught.value)
    assert text.startswith('E_SHARED_LAYOUT_MIGRATION_REQUIRED |')
    assert ';errno:2;winerror:3' in text
    assert 'peer-receipt=' not in text and str(receipt) not in text


def test_public_missing_receipt_field_accepts_only_catalog_peer(tmp_path):
    outside = tmp_path / 'private receipt material'
    error = INSTALL._InstallFailure('E_SHARED_LAYOUT_MIGRATION_REQUIRED', 'migration',
                                    FileNotFoundError(errno.ENOENT, 'private', str(outside)),
                                    peer_receipt_lookup_not_found=str(outside))
    text = INSTALL._installer_failure_text(error)
    assert 'peer-receipt=' not in text and 'peer=' not in text
    assert 'private' not in text and str(outside) not in text
    assert ';errno:2;' in text


def test_ambiguous_enoent_after_parent_disappears_does_not_claim_missing_leaf(tmp_path, monkeypatch, posix_observer):
    peer(tmp_path)
    receipt = tmp_path / '.claude/.orche-install.v1.json'
    displaced = tmp_path / 'isolated-moved-peer'
    original_reparse = INSTALL._contains_reparse
    original_stat = Path.stat
    missing = FileNotFoundError(errno.ENOENT, 'private missing ancestor', str(receipt))

    def lose_parent_after_probe(path):
        has_reparse = original_reparse(path)
        if path == receipt:
            assert not has_reparse
            receipt.parent.rename(displaced)
        return has_reparse

    def lookup_after_loss(path, *args, **kwargs):
        if path == receipt and displaced.exists():
            # Unlike WinError 2, bare ENOENT describes ancestor loss as well.
            raise missing
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(INSTALL, '_contains_reparse', lose_parent_after_probe)
    monkeypatch.setattr(Path, 'stat', lookup_after_loss)
    with pytest.raises(INSTALL._InstallFailure) as caught:
        check(tmp_path)
    text = INSTALL._installer_failure_text(caught.value)
    assert displaced.is_dir() and not receipt.parent.exists()
    assert caught.value.__cause__ is missing
    assert text.startswith('E_SHARED_LAYOUT_MIGRATION_REQUIRED |')
    assert ';errno:2;winerror:unavailable' in text
    assert 'peer-receipt=' not in text and str(receipt) not in text


@pytest.mark.skipif(os.name != "nt", reason="Windows holds the peer through receipt lookup")
def test_peer_parent_cannot_move_until_windows_observation_ends(tmp_path, monkeypatch):
    peer(tmp_path)
    receipt = tmp_path / ".claude/.orche-install.v1.json"
    displaced = tmp_path / "isolated-moved-peer"
    probe = INSTALL._contains_reparse
    denied = []

    def move_held_parent(path):
        linked = probe(path)
        if path == receipt:
            assert not linked
            with pytest.raises(PermissionError) as blocked:
                receipt.parent.rename(displaced)
            denied.append(blocked.value)
            raise blocked.value
        return linked

    monkeypatch.setattr(INSTALL, "_contains_reparse", move_held_parent)
    with pytest.raises(INSTALL._InstallFailure) as caught:
        check(tmp_path)
    assert denied == [caught.value.__cause__] and denied[0].winerror in (5, 32)
    assert receipt.parent.is_dir() and not displaced.exists()
    text = INSTALL._installer_failure_text(caught.value)
    assert text.startswith("E_SHARED_LAYOUT_MIGRATION_REQUIRED |")
    assert "peer-receipt=" not in text and str(receipt.parent) not in text
    receipt.parent.rename(displaced)
    assert displaced.is_dir() and not receipt.parent.exists()


@pytest.mark.skipif(os.name != "nt", reason="native Windows junction and lookup error")
def test_peer_receipt_reports_lookup_not_found_when_late_junction_still_exists(tmp_path, monkeypatch):
    peer(tmp_path)
    receipt = tmp_path / ".claude/.orche-install.v1.json"
    destination = tmp_path / "private junction destination"
    destination.mkdir()
    moved = tmp_path / "private moved junction destination"
    cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
    original_reparse = INSTALL._contains_reparse

    def introduce_dangling_junction(path):
        result = original_reparse(path)
        if path == receipt:
            assert not result
            subprocess.run(
                [str(cmd), "/d", "/c", "mklink", "/J", str(receipt), str(destination)],
                check=True, capture_output=True,
            )
            destination.rename(moved)
        return result

    monkeypatch.setattr(INSTALL, "_contains_reparse", introduce_dangling_junction)
    with pytest.raises(INSTALL._InstallFailure) as caught:
        check(tmp_path)

    assert receipt.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
    assert caught.value.stable_id == "E_SHARED_LAYOUT_MIGRATION_REQUIRED"
    text = INSTALL._installer_failure_text(caught.value)
    fields = text.split(" | ")
    assert "context=migration" in fields and ";errno:2;winerror:2" in text
    assert "peer=claude" in fields and "peer-receipt=lookup-file-not-found" in fields
    assert "provider-ownership-missing" not in text
    assert str(receipt) not in text and str(destination) not in text and "fixture owned bytes" not in text
    assert moved.is_dir() and not (tmp_path / ".agents").exists()

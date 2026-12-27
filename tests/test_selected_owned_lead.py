"""Narrow Lead delivery shares the installed owner; other client writes are never admitted."""
import hashlib
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_global_nonlead_receipt import _installer
from test_modified_lead_selection import _bytes_tree, state

ROOT = Path(__file__).resolve().parents[1]


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture(scope="module")
def impl():
    return _installer()


def _fixture(impl):
    codec = impl._provider_ownership_module(ROOT)
    key = ".agents/skills/lead"
    rc = ".agents/skills/" + impl._LEAD_RECEIPT_NAME
    before = (("SKILL.md", digest(b"old")), ("scripts", "directory"), ("scripts/old.py", digest(b"retired")))
    after = (("SKILL.md", digest(b"new")), ("scripts", "directory"), ("scripts/lifecycle.py", digest(b"lifecycle")))
    receipt = impl._lead_receipt_bytes(impl._tree_manifest_sha256(before))
    files = {key+"/SKILL.md": before[0][1], key+"/scripts/old.py": before[2][1],
             rc: digest(receipt), ".agents/skills/analyst/SKILL.md": digest(b"neighbor")}
    dirs = [key, key+"/scripts", ".agents/skills/analyst"]
    payload = codec.encode_record(files, "codex", "global", directories=dirs)
    return codec, key, rc, before, after, receipt, payload


def test_existing_owner_changes_only_selected_subtree_and_keeps_noop_bytes(impl):
    codec, key, rc, before, after, receipt, payload = _fixture(impl)
    update = impl._selected_lead_provider_payload
    assert update(codec, payload, key, rc, receipt, before, before) == payload
    result = codec.decode_record(update(codec, payload, key, rc, receipt, before, after), "codex", "global")
    previous = codec.decode_record(payload, "codex", "global")
    assert result["files"] == {key+"/SKILL.md": digest(b"new"), key+"/scripts/lifecycle.py": digest(b"lifecycle"),
        rc: digest(impl._lead_receipt_bytes(impl._tree_manifest_sha256(after))),
        ".agents/skills/analyst/SKILL.md": digest(b"neighbor")}
    assert {k:v for k,v in result.items() if k!="files"} == {k:v for k,v in previous.items() if k!="files"}


@pytest.mark.parametrize("fault", ["missing-file", "extra-claim", "wrong-receipt", "missing-directory"])
def test_disagreeing_joint_owners_do_not_authorize_even_identical_candidate(impl, fault):
    codec, key, rc, before, _after, receipt, payload = _fixture(impl)
    record = codec.decode_record(payload, "codex", "global")
    if fault == "missing-file":
        del record["files"][key+"/SKILL.md"]
    elif fault == "extra-claim":
        record["files"][key+"/other"] = digest(b"outside")
    elif fault == "wrong-receipt":
        record["files"][rc] = digest(b"mismatch")
    else:
        record["directories"].remove(key+"/scripts")
    with pytest.raises(ValueError, match="E_PROVIDER_RECEIPT_DRIFT"):
        impl._selected_lead_provider_payload(codec, codec.serialize_record(record, "codex", "global"),
            key, rc, receipt, before, before)


def test_multi_client_never_dispatches_selected_lead(impl):
    spec = importlib.util.spec_from_file_location("lead_selected_entry", ROOT / "install.py")
    frontend = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(frontend)
    args = ["--global", "--update-owned-lead"]
    with pytest.raises(SystemExit) as invalid:
        frontend._selection(["--clients", "codex", "claude", *args])
    assert invalid.value.code == 2
    assert frontend.bundle_selected_operation(args) is None
    assert not impl._safe_nonlead_name("lead")


def test_owned_lead_updates_without_claiming_an_absent_provider_receipt(state, monkeypatch, capsys):
    impl = state.installer
    target = state.home / ".codex"
    target.mkdir()
    record = target / impl._provider_ownership_module(ROOT).RECEIPT_NAME
    (target / "config.toml").write_bytes(b"# operator settings")
    neighbor = state.skills / "analyst"
    neighbor.mkdir()
    (neighbor / "operator-note.txt").write_bytes(b"keep")
    # Existing writer markers are durable coordination files, not receipts.
    with impl._install_receipt_writers(
            ROOT, (state.skills / impl._NONLEAD_RECEIPT_NAME, record), dry_run=False) as check:
        check()
    expected = _bytes_tree(state.home)

    leaf = state.lead / "SKILL.md"
    leaf.write_bytes(leaf.read_bytes() + b"\nOlder fixture version.\n")
    state.receipt.write_bytes(impl._lead_receipt_bytes(impl._tree_sha256(state.lead, ignore_runtime_cache=True)))
    before = _bytes_tree(state.home)

    args = ["--global", "--update-owned-lead"]
    assert impl.install("codex", [*args, "--dry-run"]) == 0
    assert "update pending" in capsys.readouterr().out
    assert _bytes_tree(state.home) == before

    # A path-not-found response is not a missing leaf. Detect it before
    # the first canonical write, not by rolling that write back afterward.
    import ctypes
    available = impl._preflight_directory_move_capabilities
    lstat = Path.lstat
    def missing_parent(path):
        if path == record:
            raise ctypes.WinError(3)
        return lstat(path)
    with monkeypatch.context() as scoped:
        def lose_parent(*a, **kw):
            result = available(*a, **kw)
            scoped.setattr(Path, "lstat", missing_parent)
            return result
        scoped.setattr(impl, "_preflight_directory_move_capabilities", lose_parent)
        scoped.setattr(impl, "_apply_canonical_skills_plan", lambda *a, **kw: pytest.fail("premature write"))
        assert impl.install("codex", args) == 1
    output = capsys.readouterr()
    assert "E_PROVIDER_RECEIPT_DRIFT" in output.out + output.err
    assert _bytes_tree(state.home) == before

    # A competing receipt arriving after the canonical write must prevent
    # commit. The rollback owns our Lead, never the other writer's receipt.
    finalize = impl._finalize_canonical_lead_receipt
    def concurrent_receipt(*a, **kw):
        result = finalize(*a, **kw)
        record.write_bytes(b"peer")
        return result
    with monkeypatch.context() as scoped:
        scoped.setattr(impl, "_finalize_canonical_lead_receipt", concurrent_receipt)
        assert impl.install("codex", args) == 1
    output = capsys.readouterr()
    assert "E_PROVIDER_RECEIPT_DRIFT" in output.out + output.err
    assert _bytes_tree(state.home) == {**before, record.relative_to(state.home).as_posix(): b"peer"}
    record.rename(state.temporary / "peer")  # Only retire the synthetic interleaving.
    assert impl.install("codex", args) == 0
    assert not record.exists()
    assert _bytes_tree(state.home) == expected
    assert impl.install("codex", args) == 0
    assert "already current" in capsys.readouterr().out
    assert _bytes_tree(state.home) == expected


@pytest.mark.parametrize("fault", ["malformed", "dangling", "denied", "missing-owner", "drift", "no-supplier"])
def test_missing_aggregate_is_not_a_fallback_for_unverified_state(state, monkeypatch, fault):
    impl = state.installer
    target = state.home / ".codex"
    target.mkdir()
    record = target / impl._provider_ownership_module(ROOT).RECEIPT_NAME
    if fault == "malformed":
        record.write_bytes(b"{")
    elif fault == "dangling":
        import _winapi
        other = state.temporary / "unavailable"
        other.mkdir()
        _winapi.CreateJunction(str(other), str(record))
        other.rename(state.temporary / "elsewhere")
    elif fault == "missing-owner":
        state.receipt.rename(state.temporary / "prior")
    elif fault == "drift":
        (state.lead / "user.txt").write_bytes(b"local edit")
    elif fault == "no-supplier":
        monkeypatch.setattr(impl, "_SELECTED_LEAD_ROLE_SUPPLIER_DIRECTORY", Path("absent-test-supplier"))
        (state.lead / impl._SELECTED_LEAD_ROLE_COMPANIONS[0]).write_bytes(b"non-stock")
        state.receipt.write_bytes(impl._lead_receipt_bytes(impl._tree_sha256(state.lead, ignore_runtime_cache=True)))
    before = _bytes_tree(state.home)
    with monkeypatch.context() as scoped:
        if fault == "denied":
            lstat = Path.lstat
            def denied(path):
                if path == record:
                    raise PermissionError("fixture receipt is inaccessible")
                return lstat(path)
            scoped.setattr(Path, "lstat", denied)
        assert impl.install("codex", ["--global", "--update-owned-lead"]) == 1
    assert _bytes_tree(state.home) == before
@pytest.mark.parametrize(("candidate", "status", "diagnostic"), [
    ("current", 0, "already current."),
    ("pending", 1, "E_CANONICAL_LEAD_POSIX_METADATA_UNSUPPORTED"),
    ("receipt-drift", 1, "E_CANONICAL_SKILLS_RECEIPT_DRIFT"),
])
def test_missing_posix_xattrs_admits_only_current_owned_lead(state, monkeypatch, capsys, candidate, status, diagnostic):
    impl, home = state.installer, state.home
    codec = impl._provider_ownership_module(ROOT)
    target = home / ".codex"
    target.mkdir()
    leaf = state.lead / "SKILL.md"
    original = leaf.read_bytes()
    if candidate == "pending":
        leaf.write_bytes(original + b"\nSynthetic older Lead.\n")
    manifest = impl._stage_tree_manifest(state.lead, ignore_runtime_cache=True)
    canonical = impl._lead_receipt_bytes(impl._tree_manifest_sha256(manifest))
    state.receipt.write_bytes(canonical)
    key = state.lead.relative_to(home).as_posix()
    record = target / codec.RECEIPT_NAME
    files = {f"{key}/{path}": sha for path, sha in manifest if sha != "directory"}
    files[state.receipt.relative_to(home).as_posix()] = digest(canonical)
    directories = [key, *(f"{key}/{path}" for path, sha in manifest if sha == "directory")]
    record.write_bytes(codec.encode_record(files, "codex", "global", directories=directories))
    if candidate == "receipt-drift":
        leaf.write_bytes(original + b"\nUnreceipted fixture drift.\n")

    # Exercise policy in the installer module while keeping the native Windows
    # filesystem and ordinary, private fixture paths. This is not macOS acceptance.
    actual_os = impl.os
    posix = SimpleNamespace(**(vars(actual_os) | {
        "name": "posix", "listxattr": None,
        "supports_dir_fd": {actual_os.open, actual_os.mkdir, actual_os.stat},
        "O_DIRECTORY": 0, "O_NOFOLLOW": 0, "fchmod": None,
    }))
    monkeypatch.setattr(impl, "os", posix)
    effects = []

    def unexpected_effect(*_args, **_kwargs):
        effects.append("installed write phase")
        raise AssertionError(effects[-1])

    for name in ("_install_receipt_writers", "_preflight_directory_move_capabilities", "_apply_canonical_skills_plan"):
        monkeypatch.setattr(impl, name, unexpected_effect)
    before = _bytes_tree(home)
    staged = tuple(state.temporary.iterdir())

    def witness():
        return tuple((metadata.st_ino, metadata.st_mode, metadata.st_mtime_ns)
                     for path in (state.lead, leaf, state.receipt, record)
                     for metadata in (path.lstat(),))

    before_identity = witness()
    args = ["--global", "--update-owned-lead"]
    assert impl.install("codex", args) == status
    output = capsys.readouterr()
    assert diagnostic in output.out + output.err
    assert not effects
    assert witness() == before_identity
    assert _bytes_tree(home) == before and tuple(state.temporary.iterdir()) == staged
    # An argument-only bundle preflight cannot prove a no-op or authorize retention.
    intent, bundle_status, detail = impl.classify_client_arguments("codex", args)
    assert (intent, bundle_status) == ("invalid", 1)
    assert "E_CANONICAL_LEAD_POSIX_METADATA_UNSUPPORTED" in detail


def test_installed_owner_updates_both_receipts_and_preserves_a_foreign_file(state, monkeypatch, capsys):
    """Exercise the existing real Windows owner. The predecessor is a synthetic old version."""
    impl, home = state.installer, state.home
    codec = impl._provider_ownership_module(ROOT)
    target = home / ".codex"
    target.mkdir()
    key = state.lead.relative_to(home).as_posix()
    rc = state.receipt.relative_to(home).as_posix()
    leaf = state.lead / "SKILL.md"
    original = leaf.read_bytes()
    leaf.write_bytes(original + b"\nOlder fixture version.\n")
    before = impl._stage_tree_manifest(state.lead, ignore_runtime_cache=True)
    state.receipt.write_bytes(impl._lead_receipt_bytes(impl._tree_manifest_sha256(before)))
    record = target / codec.RECEIPT_NAME
    files = {key+"/"+rel: value for rel, value in before if value != "directory"}
    dirs = [key, *(key+"/"+rel for rel, value in before if value == "directory")]
    files[rc] = digest(state.receipt.read_bytes())
    record.write_bytes(codec.encode_record(files, "codex", "global", directories=dirs))
    # An explicitly unselected skill need not be readable as a valid factory installation.
    other = state.skills / "analyst"
    other.mkdir()
    (other / "operator-note.txt").write_bytes(b"leave me alone")
    extra = state.lead / "independent.txt"
    extra.write_bytes(b"operator note")
    args = ["--global", "--update-owned-lead"]
    receipts = (state.receipt.read_bytes(), record.read_bytes())
    footprint = set(home.rglob("*"))
    assert impl.install("codex", args) == 1
    assert set(home.rglob("*")) == footprint
    assert extra.read_bytes() == b"operator note"
    assert (state.receipt.read_bytes(), record.read_bytes()) == receipts
    extra.unlink()  # Remove the test's own deliberate collision, not a recovery workaround.
    # A second writer arrives after observation but immediately before the lease check.
    # No transaction was admitted: reject drift without rolling back the peer.
    from contextlib import contextmanager
    from tempfile import gettempdir
    old_writers = impl._install_receipt_writers
    scratch = Path(gettempdir())
    recovery_before = set(scratch.glob("orchestrarium-install-transaction-*"))
    @contextmanager
    def peer_edit(*a, **kw):
        with old_writers(*a, **kw) as check:
            extra.write_bytes(b"peer after observation")
            yield check
    capsys.readouterr()
    with monkeypatch.context() as scoped:
        scoped.setattr(impl, "_install_receipt_writers", peer_edit)
        assert impl.install("codex", args) == 1
    result = capsys.readouterr()
    assert "E_CANONICAL_SKILLS_RECEIPT_DRIFT" in result.out + result.err
    assert "E_ROLLBACK" not in result.out + result.err
    assert (state.receipt.read_bytes(), record.read_bytes()) == receipts
    assert extra.read_bytes() == b"peer after observation"
    assert set(scratch.glob("orchestrarium-install-transaction-*")) == recovery_before
    extra.unlink()  # Remove our interleaving fixture so the genuine update can run.
    assert impl.install("codex", [*args, "--dry-run"]) == 0
    assert (state.receipt.read_bytes(), record.read_bytes()) == receipts

    # The aggregate has been written, but its canonical Lead may drift before commit.
    publish = impl._publish_bound_provider_receipt
    admitted_manifest = impl._admitted_tree_manifest
    commit = impl._InstallTransaction.commit
    published = []
    commits = []

    def publish_then_observe_drift(*a, **kw):
        result = publish(*a, **kw)
        assert record.read_bytes() != receipts[1]
        published.append(True)
        return result

    def observe_drift(transaction, path, *a, **kw):
        observed = admitted_manifest(transaction, path, *a, **kw)
        if published and path == state.lead:
            return (*observed, ("peer-note.txt", "0" * 64))
        return observed

    def watch_commit(transaction):
        commits.append(True)
        return commit(transaction)

    with monkeypatch.context() as scoped:
        scoped.setattr(impl, "_publish_bound_provider_receipt", publish_then_observe_drift)
        scoped.setattr(impl, "_admitted_tree_manifest", observe_drift)
        scoped.setattr(impl._InstallTransaction, "commit", watch_commit)
        assert impl.install("codex", args) == 1
    assert published == [True] and not commits
    assert leaf.read_bytes() == original + b"\nOlder fixture version.\n"
    assert (state.receipt.read_bytes(), record.read_bytes()) == receipts
    assert (other / "operator-note.txt").read_bytes() == b"leave me alone"

    assert impl.install("codex", args) == 0
    assert leaf.read_bytes() == original and (other / "operator-note.txt").read_bytes() == b"leave me alone"
    aggregate = codec.decode_record(record.read_bytes(), "codex", "global")["files"]
    assert aggregate[rc] == digest(state.receipt.read_bytes())
    assert aggregate[key+"/SKILL.md"] == digest(original)
    assert impl._read_lead_receipt(state.receipt)[2] == impl._tree_sha256(state.lead, ignore_runtime_cache=True)
    identical = (state.receipt.read_bytes(), record.read_bytes())
    assert impl.install("codex", args) == 0
    assert (state.receipt.read_bytes(), record.read_bytes()) == identical

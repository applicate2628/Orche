"""Narrow Lead delivery shares the installed owner; other client writes are never admitted."""
import hashlib
import importlib.util
import sys
from pathlib import Path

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


@pytest.mark.parametrize("fault", ["reparse", "oversized"])
def test_invalid_lead_metadata_stops_before_payload_or_tree_read(state, monkeypatch, capsys, fault):
    impl = state.installer
    (state.home / ".codex").mkdir()
    if fault == "oversized":
        state.receipt.write_bytes(b"x" * 257)
    before = _bytes_tree(state.home)
    lstat, original_open = Path.lstat, Path.open

    def metadata(path):
        info = lstat(path)
        if path == state.receipt and fault == "reparse":
            return type(info)(tuple(info), {"st_file_attributes": 0x80420})
        return info

    def guarded_open(path, *args, **kwargs):
        if path == state.receipt or path.is_relative_to(state.lead):
            pytest.fail("invalid receipt metadata must stop before reading installed content")
        return original_open(path, *args, **kwargs)

    with monkeypatch.context() as scoped:
        scoped.setattr(Path, "lstat", metadata)
        scoped.setattr(Path, "open", guarded_open)
        for extra in (["--dry-run"], []):
            assert impl.install("codex", ["--global", "--update-owned-lead", *extra]) == 1
            output = capsys.readouterr()
            assert "E_PROVIDER_RECEIPT_INVALID" in output.out + output.err
    assert _bytes_tree(state.home) == before


@pytest.mark.parametrize("scope", ["global", "project"])
def test_installed_owner_updates_both_receipts_and_preserves_a_foreign_file(state, monkeypatch, capsys, scope):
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
    args = ["--update-owned-lead"]
    if scope == "project":
        (home / ".git").mkdir()
        monkeypatch.chdir(home)
        monkeypatch.setattr(impl, "_git_root", lambda *, required: home)
        assert impl.install("codex", args) == 1
        assert not record.exists()
        record.write_bytes(codec.encode_record(files, "codex", "global", directories=dirs))
        wrong = record.read_bytes()
        assert impl.install("codex", args) == 1
        assert record.read_bytes() == wrong and leaf.read_bytes() != original
    else:
        args.insert(0, "--global")
    record.write_bytes(codec.encode_record(files, "codex", scope, directories=dirs))
    if scope == "project":
        with monkeypatch.context() as nested:
            nested.chdir(target)
            assert impl.install("codex", args) == 1
    # An explicitly unselected skill need not be readable as a valid factory installation.
    other = state.skills / "analyst"
    other.mkdir()
    (other / "operator-note.txt").write_bytes(b"leave me alone")
    extra = state.lead / "independent.txt"
    extra.write_bytes(b"operator note")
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
    aggregate = codec.decode_record(record.read_bytes(), "codex", scope)["files"]
    assert aggregate[rc] == digest(state.receipt.read_bytes())
    assert aggregate[key+"/SKILL.md"] == digest(original)
    assert impl._read_lead_receipt(state.receipt)[2] == impl._tree_sha256(state.lead, ignore_runtime_cache=True)
    identical = (state.receipt.read_bytes(), record.read_bytes())
    assert impl.install("codex", args) == 0
    assert (state.receipt.read_bytes(), record.read_bytes()) == identical


@pytest.mark.parametrize(("operation", "code", "expected"), [
    ("apply", 32, "operation:apply-canonical-skills;owner-slot:canonical-lead"),
    ("receipt", 32, "operation:finalize-canonical-receipt;owner-slot:canonical-lead-receipt"),
    ("receipt", 5, None),
])
def test_selected_lead_native_sharing_failure_names_operation_without_raw_path(
        state, monkeypatch, capsys, operation, code, expected):
    """Actual fixture transaction rolls back before reporting a synthetic native failure."""
    impl, home = state.installer, state.home
    target = home / ".codex"
    target.mkdir()
    leaf = state.lead / "SKILL.md"
    original = leaf.read_bytes()
    leaf.write_bytes(original + b"\nSynthetic older Lead.\n")
    manifest = impl._stage_tree_manifest(state.lead, ignore_runtime_cache=True)
    canonical = impl._lead_receipt_bytes(impl._tree_manifest_sha256(manifest))
    state.receipt.write_bytes(canonical)
    codec = impl._provider_ownership_module(ROOT)
    record = target / codec.RECEIPT_NAME
    key = state.lead.relative_to(home).as_posix()
    files = {f"{key}/{path}": sha for path, sha in manifest if sha != "directory"}
    files[state.receipt.relative_to(home).as_posix()] = digest(canonical)
    directories = [key, *(f"{key}/{path}" for path, sha in manifest if sha == "directory")]
    record.write_bytes(codec.encode_record(files, "codex", "global", directories=directories))
    with impl._install_receipt_writers(
            ROOT, (state.skills / impl._NONLEAD_RECEIPT_NAME, record), dry_run=False) as check:
        check()
    before = _bytes_tree(home)
    affected = []
    apply = impl._apply_canonical_skills_plan

    def native_failure():
        # This locator is deliberately untrusted, not the known operation slot.
        affected.append(leaf.read_bytes() == original)
        raise OSError(13, "private-never-output", str(home / "private-never-output"), code)

    def fail_apply(*args, **kwargs):
        apply(*args, **kwargs)
        native_failure()

    def fail_receipt(*args, **kwargs):
        native_failure()

    monkeypatch.setattr(impl, "_apply_canonical_skills_plan" if operation == "apply"
                        else "_finalize_canonical_lead_receipt",
                        fail_apply if operation == "apply" else fail_receipt)
    assert impl.install("codex", ["--global", "--update-owned-lead"]) == 1
    output = capsys.readouterr()
    assert affected == [True] and _bytes_tree(home) == before
    assert f"winerror:{code}" in output.err
    assert "private-never-output" not in output.out + output.err
    assert str(home) not in output.err
    if expected is None:
        assert "selected-lead-sharing=" not in output.err
    else:
        assert "selected-lead-sharing=" + expected in output.err



@pytest.mark.skipif(sys.platform != "win32", reason="native Windows sharing error projection")
@pytest.mark.parametrize("foreign_kind", ["string", "stale-observation"])
def test_selected_lead_sharing_observer_binds_exact_error(impl, foreign_kind):
    """A public-looking tag is not provenance; the nearer actual observer wins."""
    def sharing_error():
        return OSError(13, "private-observer-fixture", "private-observer-fixture", 32)

    error = sharing_error()
    if foreign_kind == "string":
        error._selected_lead_sharing_operation = "publish-provider-receipt"
    else:
        stale = sharing_error()
        with pytest.raises(OSError):
            with impl._selected_lead_sharing_operation("publish-provider-receipt"):
                raise stale
        error._selected_lead_sharing_operation = stale._selected_lead_sharing_operation
    output = impl._installer_failure_text(error)
    assert "winerror:32" in output
    assert "selected-lead-sharing=" not in output
    assert "private-observer-fixture" not in output

    with pytest.raises(OSError) as raised:
        with impl._selected_lead_sharing_operation("selected-lead-transaction"):
            with impl._selected_lead_sharing_operation("apply-canonical-skills"):
                raise error
    assert raised.value is error
    output = impl._installer_failure_text(error)
    assert "selected-lead-sharing=operation:apply-canonical-skills;owner-slot:canonical-lead" in output
    assert "publish-provider-receipt" not in output
    assert "private-observer-fixture" not in output


def test_selected_lead_sharing_observer_never_compares_foreign_exception_type(impl):
    comparisons = []

    class ForeignType(type):
        def __eq__(self, other):
            comparisons.append(True)
            raise AssertionError("foreign comparison")

        __hash__ = type.__hash__

    class ForeignError(OSError, metaclass=ForeignType):
        pass

    error = ForeignError("private-observer-fixture")
    with pytest.raises(OSError) as raised:
        with impl._selected_lead_sharing_operation("selected-lead-transaction"):
            raise error
    assert raised.value is error
    assert comparisons == []

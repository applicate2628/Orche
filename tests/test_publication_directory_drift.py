"""Windows scanner source capture tolerates one stable-directory metadata race."""
import importlib.util
import os
from pathlib import Path
import sys
from unittest import mock

import pytest

GATE = Path(__file__).resolve().parents[1] / "scripts/universal-hooks/scripts/check-git-push-gate.py"


@pytest.fixture
def gate(monkeypatch):
    monkeypatch.syspath_prepend(str(GATE.parent))
    spec = importlib.util.spec_from_file_location("directory_capture_test_gate", GATE)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


@pytest.mark.skipif(os.name != "nt", reason="native Windows directory capture")
def test_one_ordinary_directory_mtime_change_restarts_whole_capture(gate, tmp_path):
    unrelated = tmp_path / "captured"
    unrelated.mkdir()
    original_open = gate._open_windows_path
    def open_after_normal_change(path, **kwargs):
        if path == unrelated:
            meta = unrelated.stat()
            os.utime(unrelated, ns=(meta.st_atime_ns, meta.st_mtime_ns + 2_000_000_000))
        return original_open(path, **kwargs)

    captured = ((), object())
    def once():
        if probe.call_count == 1:
            with mock.patch.object(gate, "_open_windows_path", side_effect=open_after_normal_change):
                fd, _ = gate._capture_directory(unrelated)
                os.close(fd)
        return captured

    with mock.patch.object(gate, "_capture_source_closure_once", side_effect=once, create=True) as probe:
        assert gate._capture_source_closure() == captured
        assert probe.call_count == 2


@pytest.mark.skipif(os.name != "nt", reason="native Windows directory capture")
@pytest.mark.parametrize("difference", [0, 1, 2, 3, 4])
def test_other_directory_differences_do_not_retry(gate, tmp_path, difference):
    before = gate._directory_generation(tmp_path)
    assert before[1] != 0
    after = list(before); after[difference] += 1
    def once():
        with mock.patch.object(gate, "_directory_generation", return_value=before), \
             mock.patch.object(gate, "_directory_identity", return_value=tuple(after)):
            gate._capture_directory(tmp_path)
    with mock.patch.object(gate, "_capture_source_closure_once", side_effect=once, create=True) as probe:
        with pytest.raises(ValueError, match="^directory-open-identity$"):
            gate._capture_source_closure()
        assert probe.call_count == 1


def test_second_drift_and_first_failed_cleanup_remain_terminal(gate):
    error_type = gate._ScannerDirectoryMetadataDrift
    with mock.patch.object(gate, "_capture_source_closure_once", side_effect=[error_type(), error_type()]) as probe:
        with pytest.raises(error_type):
            gate._capture_source_closure()
        assert probe.call_count == 2
    error = error_type()
    error.publication_gate_descriptor_cleanup_failures = ((34, OSError("close failure")),)
    with mock.patch.object(gate, "_capture_source_closure_once", side_effect=error) as probe:
        with pytest.raises(error_type) as refusal:
            gate._capture_source_closure()
        assert refusal.value is error
        assert probe.call_count == 1


def test_native_source_capture_distinguishes_parent_identity_fields(gate, tmp_path):
    native = gate.NativePushInput("origin", "https://example.invalid/repo", b"")
    parent = tmp_path / "fixture-private-directory"
    parent.mkdir()
    expected = gate._directory_generation(parent)
    pretend_before = tuple(
        value + 1 if index == 4 else value
        for index, value in enumerate(expected)
    )

    def capture_components(_root, _paths, *, owned_fds):
        with mock.patch.object(gate, "_directory_generation", return_value=pretend_before):
            return gate._capture_directory(parent, owned_fds=owned_fds)

    with mock.patch.object(gate, "_capture_path_components", side_effect=capture_components) as capture, \
         mock.patch.object(gate, "_run_snapshot_child") as child, \
         mock.patch.object(gate, "_close_owned_descriptors", wraps=gate._close_owned_descriptors) as close:
        with pytest.raises(gate.PrRouteDenied) as denied:
            gate._run_authoritative_scan(native, "unused", "unused")
        child.assert_not_called()
        capture.assert_called_once()
        close.assert_called_once()
        assert gate._format_scanner_refusal(denied.value) == (
            " Capture step: scanner-source. The scanner child for this scan was not launched."
            " Source detail: operation=path-components kind=directory-identity changed=size cleanup=closed."
        )
    assert denied.value.failure_id == "PGG-SCAN-PROVENANCE"


@pytest.mark.parametrize("owner, operation", [
    ("_layout_for_gate", "layout"),
    ("_observe_root_locator", "root-locator"),
    ("_capture_interpreter_handle", "interpreter"),
])
def test_native_capture_substage_never_prints_error_text(gate, owner, operation):
    native = gate.NativePushInput("origin", "https://example.invalid/repo", b"")
    failure = PermissionError(13, "fixture private message", "fixture-private-path")
    with mock.patch.object(gate, owner, side_effect=failure), \
         mock.patch.object(gate, "_run_snapshot_child") as child:
        with pytest.raises(gate.PrRouteDenied) as denied:
            gate._run_authoritative_scan(native, "unused", "unused")
        child.assert_not_called()
    assert denied.value.failure_id == "PGG-SCAN-PROVENANCE"
    assert gate._format_scanner_refusal(denied.value) == (
        " Capture step: scanner-source. The scanner child for this scan was not launched."
        f" Source detail: operation={operation} kind=os-error errno=13 cleanup=closed."
    )



def test_native_source_capture_keeps_bootstrap_digest_before_interpreter(gate):
    native = gate.NativePushInput("origin", "https://example.invalid/repo", b"")
    hash_bytes = gate.hashlib.sha256
    bootstrap = gate._SCAN_BOOTSTRAP.encode("utf-8")

    def refuse_bootstrap(data=b"", **kwargs):
        if data == bootstrap:
            raise ValueError("fixture private digest failure")
        return hash_bytes(data, **kwargs)

    with mock.patch.object(gate.hashlib, "sha256", side_effect=refuse_bootstrap), \
         mock.patch.object(gate, "_capture_interpreter_handle") as capture, \
         mock.patch.object(gate, "_run_snapshot_child") as child:
        with pytest.raises(gate.PrRouteDenied) as denied:
            gate._run_authoritative_scan(native, "unused", "unused")
        capture.assert_not_called()
        child.assert_not_called()
    assert gate._format_scanner_refusal(denied.value) == (
        " Capture step: scanner-source. The scanner child for this scan was not launched."
        " Source detail: operation=source-closure kind=invalid cleanup=closed."
    )


@pytest.mark.parametrize("malformed", ["changed-fields", "cleanup"])
def test_native_source_diagnostic_checks_optional_field_type_before_formatting(gate, malformed):
    class UnusableField:
        def __bool__(self):
            raise RuntimeError("fixture private truthiness")

    changed = UnusableField() if malformed == "changed-fields" else ()
    cleanup = UnusableField() if malformed == "cleanup" else False
    detail = gate._SourceCaptureDiagnostic("path-components", None, "directory-identity",
                                           None, None, cleanup, changed)
    refusal = gate._NativeScanProvenanceDenied("scanner-source", detail)
    assert gate._format_scanner_refusal(refusal) == " Capture step: scanner-source. The scanner child for this scan was not launched."



@pytest.mark.parametrize("offset", [1, -1])
def test_native_capture_reports_directory_ordinal_without_path(gate, monkeypatch, offset):
    native = gate.NativePushInput("origin", "https://example.invalid/repo", b"")
    layout, logical = gate._layout_for_gate(GATE)
    physical = Path(gate._observe_root_locator(GATE, layout, logical).physical_root)
    components = gate._component_paths(physical, tuple(physical / rel for _role, rel in layout.role_paths))
    label, denied_directory = components[offset]
    assert denied_directory != physical
    ordinal = components.index((label, denied_directory)) + 1
    observe = gate._directory_generation

    def deny_directory(path):
        if path == denied_directory:
            raise PermissionError(13, "fixture private directory capture", str(denied_directory))
        return observe(path)

    monkeypatch.setattr(gate, "_directory_generation", deny_directory)
    with mock.patch.object(gate, "_run_snapshot_child") as child:
        with pytest.raises(gate.PrRouteDenied) as denied:
            gate._run_authoritative_scan(native, "unused", "unused")
        child.assert_not_called()
    assert denied.value.failure_id == "PGG-SCAN-PROVENANCE"
    assert gate._format_scanner_refusal(denied.value) == (
        " Capture step: scanner-source. The scanner child for this scan was not launched."
        f" Source detail: operation=path-components component={ordinal} kind=os-error errno=13 cleanup=closed."
    )



@pytest.mark.parametrize("ordinal", [0, -1, True, 2 ** 100, "fixture-private-path"])
def test_native_capture_drops_unsupported_directory_ordinal(gate, ordinal):
    diagnostic = gate._SourceCaptureDiagnostic("path-components", None, "invalid",
                                               None, None, False, component_ordinal=ordinal)
    denied = gate._NativeScanProvenanceDenied("scanner-source", diagnostic)
    assert gate._format_scanner_refusal(denied) == (
        " Capture step: scanner-source. The scanner child for this scan was not launched."
        " Source detail: operation=path-components kind=invalid cleanup=closed."
    )



def _directory_metadata_with_size(value, size):
    from types import SimpleNamespace
    # Isolate the raw lookup size reported by Windows; keep the native
    # volume, file ID, type, flags, links and modification time.
    fields = ("st_dev", "st_ino", "st_mode", "st_nlink", "st_mtime", "st_mtime_ns",
              "st_file_attributes", "st_reparse_tag")
    return SimpleNamespace(st_size=size, **{name: getattr(value, name, 0) for name in fields})


@pytest.mark.skipif(os.name != "nt", reason="native Windows directory metadata")
@pytest.mark.parametrize("wrong_size", [4096, 12288])
def test_windows_directory_capture_accepts_size_only_disagreement(gate, tmp_path, wrong_size):
    directory = tmp_path / "directory-size-witness"
    directory.mkdir()
    stored_lstat, stored_fstat = gate.os.lstat, gate.os.fstat
    actual = stored_lstat(directory)
    assert actual.st_ino != 0
    calls = {"path": 0, "descriptor": 0}

    def path_metadata(path, *args, **kwargs):
        value = stored_lstat(path, *args, **kwargs)
        if Path(path) == directory:
            calls["path"] += 1
            return _directory_metadata_with_size(value, 0)
        return value

    def descriptor_metadata(fd, *args, **kwargs):
        value = stored_fstat(fd, *args, **kwargs)
        if (value.st_dev, value.st_ino) == (actual.st_dev, actual.st_ino):
            calls["descriptor"] += 1
            return _directory_metadata_with_size(value, wrong_size)
        return value

    with mock.patch.object(gate.os, "lstat", side_effect=path_metadata), \
         mock.patch.object(gate.os, "fstat", side_effect=descriptor_metadata):
        fd, identity = gate._capture_directory(directory)
        try:
            assert identity == gate._directory_generation(directory)
            assert identity[:2] == (actual.st_dev, actual.st_ino)
        finally:
            os.close(fd)
    assert calls["path"] >= 2 and calls["descriptor"] >= 1


@pytest.mark.skipif(os.name != "nt", reason="native Windows directory metadata")
def test_windows_direct_root_locator_stays_bound_across_size_views(gate):
    layout, root = gate._layout_for_gate(GATE)
    stored_lstat = gate.os.lstat
    sizes = [0, 12288]

    def observe_with_size(size):
        def directory_lookup(path, *args, **kwargs):
            value = stored_lstat(path, *args, **kwargs)
            if Path(path) == root:
                return _directory_metadata_with_size(value, size)
            return value
        with mock.patch.object(gate.os, "lstat", side_effect=directory_lookup):
            return gate._observe_root_locator(GATE, layout, root)

    before, after = map(observe_with_size, sizes)
    assert before.kind == after.kind == "directory"
    assert before == after


@pytest.mark.skipif(os.name != "nt", reason="native Windows file metadata")
def test_windows_regular_file_identity_remains_size_sensitive(gate, tmp_path):
    target = tmp_path / "file-size-witness"
    target.write_bytes(b"control")
    stored_lstat = gate.os.lstat
    original = gate._regular_identity(target, single_link=True)

    def wrong_size(path, *args, **kwargs):
        value = stored_lstat(path, *args, **kwargs)
        if Path(path) == target:
            return _directory_metadata_with_size(value, value.st_size + 1)
        return value

    with mock.patch.object(gate.os, "lstat", side_effect=wrong_size):
        other = gate._regular_identity(target, single_link=True)
    assert [index for index, pair in enumerate(zip(original, other)) if pair[0] != pair[1]] == [4]

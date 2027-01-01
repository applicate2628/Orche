"""Synthetic passive creation-security diagnostic contract; no OS/ACL or provider I/O."""
import importlib.util
from pathlib import Path
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("_windows_creation_diagnostic_test", ROOT / "scripts/production_installer.py")
PI = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = PI
SPEC.loader.exec_module(PI)

CODE = "E_WINDOWS_SECURITY_CREATION_MISMATCH"
CONTEXT = "security-creation"
BASE = (b"PRIVATE_FIXTURE_OWNER", b"PRIVATE_FIXTURE_GROUP", b"PRIVATE_FIXTURE_DACL", 0x0404)


def make_failure(kind, desired, observed):
    factory = getattr(PI._InstallFailure, "windows_security_creation_mismatch", None)
    assert callable(factory), "missing bounded creation-security diagnostic producer"
    return factory(
        kind,
        PI._WindowsSecurityImage(b"PRIVATE_RECIPE_EXPECTED", desired),
        PI._WindowsSecurityImage(b"PRIVATE_RECIPE_CREATED", observed),
    )


def detail(kind, ordinal, matches, control_class):
    owner, group, dacl, control = ("true" if match else "false" for match in matches)
    return (
        f"windows-security-creation=node:{kind};ordinal:{ordinal};owner-equal:{owner}"
        f";group-equal:{group};ordered-dacl-equal:{dacl};control-equal:{control}"
        f";control-class:{control_class}"
    )


@pytest.mark.parametrize("kind,position,changed,control_class", [
    ("file", 0, b"PRIVATE_OTHER_OWNER", "equal"),
    ("directory", 1, b"PRIVATE_OTHER_GROUP", "equal"),
    ("file", 2, b"PRIVATE_OTHER_DACL", "equal"),
    ("directory", 3, 0x0004, "automatic-inheritance-only"),
    ("file", 3, 0x1404, "other-difference"),
])
def test_creation_mismatch_reports_exact_component_and_preserves_typed_failure(
    kind, position, changed, control_class,
):
    observed = tuple(changed if index == position else value for index, value in enumerate(BASE))
    matches = tuple(index != position for index in range(4))
    failure = make_failure(kind, BASE, observed)
    assert type(failure) is PI._InstallFailure
    assert (failure.stable_id, failure.context) == (CODE, CONTEXT)
    assert type(failure.cause) is ValueError
    initial = PI._installer_failure_text(failure)
    assert detail(kind, "unavailable", matches, control_class) in initial

    failure._record_windows_creation_ordinal(7)
    failure._record_windows_creation_ordinal(8)  # Preserve the nearest proven construction observation.
    rebound = failure._with_recovery_path(Path("PRIVATE_RECOVERY_PATH"))
    assert rebound.cause is failure.cause
    assert (rebound.stable_id, rebound.context) == (CODE, CONTEXT)
    rendered = PI._installer_failure_text(rebound)
    assert detail(kind, 7, matches, control_class) in rendered
    assert f"{CODE} | context={CONTEXT} | cause=operation-failed" in rendered
    assert "primary-cause=kind:validation-error" in rendered
    assert "PRIVATE_" not in initial and "PRIVATE_" not in rendered


@pytest.mark.parametrize("invalid_ordinal", [None, True, 0, -1, 2**31, "PRIVATE_ORDINAL"])
def test_creation_ordinal_requires_bounded_positive_integer(invalid_ordinal):
    failure = make_failure("file", BASE, (*BASE[:2], b"PRIVATE_OTHER_DACL", BASE[3]))
    failure._record_windows_creation_ordinal(invalid_ordinal)
    rendered = PI._installer_failure_text(failure)
    assert detail("file", "unavailable", (True, True, False, True), "equal") in rendered
    assert "PRIVATE_" not in rendered


def test_creation_diagnostic_requires_typed_matching_failure_and_finite_evidence():
    failure = make_failure("directory", BASE, (*BASE[:3], 0x0004))
    evidence = failure._windows_security_creation_diagnostic
    for other in (
        ValueError("PRIVATE_TEXT"),
        PI._InstallFailure("E_CREATE_ONLY_COLLISION", CONTEXT, ValueError("PRIVATE_TEXT")),
        PI._InstallFailure(CODE, "rollback", ValueError("PRIVATE_TEXT")),
    ):
        other._windows_security_creation_diagnostic = evidence
        rendered = PI._installer_failure_text(other)
        assert "windows-security-creation=" not in rendered
        assert "PRIVATE_" not in rendered

    for malformed in (
        ("PRIVATE_KIND", True, True, True, False, "automatic-inheritance-only", 1),
        ("file", True, True, True, False, "PRIVATE_CLASS", 1),
        ("file", True, True, True, False, "automatic-inheritance-only", "PRIVATE_ORDINAL"),
        ("file", True, True, True, True, "equal", 1),
        ("file", True, True, True, False, "equal", 1),
    ):
        failure._windows_security_creation_diagnostic = malformed
        rendered = PI._installer_failure_text(failure)
        assert "windows-security-creation=" not in rendered
        assert "PRIVATE_" not in rendered


def test_creation_diagnostic_does_not_infer_mismatch_from_equal_policy():
    failure = make_failure("file", BASE, BASE)
    rendered = PI._installer_failure_text(failure)
    assert "windows-security-creation=" not in rendered
    assert "PRIVATE_" not in rendered



@pytest.mark.parametrize("field", ["stable_id", "context"])
@pytest.mark.parametrize("operation", ["ordinal", "recovery"])
def test_creation_diagnostic_never_compares_nonexact_identity(field, operation):
    calls = []

    class NonExactIdentity(str):
        def __eq__(self, other):
            calls.append("eq")
            raise AssertionError("unexpected diagnostic equality")

        def __ne__(self, other):
            calls.append("ne")
            raise AssertionError("unexpected diagnostic inequality")

    failure = make_failure("file", BASE, (*BASE[:2], b"PRIVATE_OTHER_DACL", BASE[3]))
    evidence = failure._windows_security_creation_diagnostic
    domain = CODE if field == "stable_id" else CONTEXT
    setattr(failure, field, NonExactIdentity(domain))
    if operation == "ordinal":
        failure._record_windows_creation_ordinal(3)
        assert failure._windows_security_creation_diagnostic is evidence
    else:
        rebound = failure._with_recovery_path(None)
        assert not hasattr(rebound, "_windows_security_creation_diagnostic")
        assert rebound.cause is failure.cause
    assert calls == []


def test_actual_directory_creation_mismatch_binds_construction_ordinal(monkeypatch):
    from contextlib import contextmanager
    import stat
    from types import SimpleNamespace

    expected = PI._WindowsSecurityImage(b"PRIVATE_RECIPE_EXPECTED", BASE)
    observed = PI._WindowsSecurityImage(
        b"PRIVATE_RECIPE_CREATED", (*BASE[:2], b"PRIVATE_OTHER_DACL", BASE[3]))
    identity = (1, 2, stat.S_IFDIR | 0o700, 0)
    source = Path("PRIVATE_SOURCE_PARENT") / "PRIVATE_SOURCE"
    target = Path("PRIVATE_TARGET_PARENT") / "PRIVATE_TARGET"

    def unexpectedly_native(*args, **kwargs):
        pytest.fail("synthetic diagnostic fixture attempted native filesystem I/O")

    # In-memory Windows-shaped dependencies only; the production recorder and
    # both actual construction methods execute with no native path or ACL access.
    monkeypatch.setattr(PI, "os", SimpleNamespace(
        name="nt", supports_dir_fd=set(), open=unexpectedly_native,
        mkdir=unexpectedly_native, stat=unexpectedly_native, O_RDONLY=0))
    monkeypatch.setattr(PI._CreateOnlyMutablePath, "_identity", staticmethod(lambda path: identity))
    created = SimpleNamespace(
        security_image=lambda: observed,
        replay_created_dacl_inheritance=unexpectedly_native,
    )

    @contextmanager
    def create(path, *, directory, mode, parent_reference, security_image):
        assert path == target and directory is True
        assert security_image is expected
        yield created

    monkeypatch.setattr(PI._WindowsBoundNode, "create", staticmethod(create))
    transaction = object.__new__(PI._InstallTransaction)
    transaction._capture_node = lambda *args, **kwargs: PI._PhysicalNode("directory", identity, None)
    transaction._advance = lambda *args, **kwargs: None
    owner = SimpleNamespace(anchor=target.parent, destination=lambda relative: target)
    effect = SimpleNamespace(owner=owner, prepared_state={})
    before = {source: PI._PhysicalNode("directory", identity, None, security=expected)}

    with pytest.raises(PI._InstallFailure) as caught:
        transaction._construct_exclusive_tree(
            source, target, before, effect, stage=True, security={source: expected})
    failure = caught.value
    assert (failure.stable_id, failure.context) == (CODE, CONTEXT)
    assert type(failure.cause) is ValueError
    assert str(failure.cause) == "directory security creation"
    assert set(effect.prepared_state) == {target}
    assert effect.prepared_state[target].security is observed
    rebound = failure._with_recovery_path(Path("PRIVATE_RECOVERY_PATH"))
    for actual in (failure, rebound):
        rendered = PI._installer_failure_text(actual)
        assert detail("directory", 1, (True, True, False, True), "equal") in rendered
        assert f"{CODE} | context={CONTEXT} | cause=operation-failed" in rendered
        assert "PRIVATE_" not in rendered

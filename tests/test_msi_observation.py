"""MSI metadata must be observed from one independently pinned held file."""
import hashlib
import os

import pytest

from scripts.distribution import build, release_manifest, wix_data_recipe

pytestmark = pytest.mark.skipif(os.name != "nt", reason="native Windows file ownership")


@pytest.fixture
def fixture(tmp_path):
    from scripts.distribution import msi_observation

    directory = tmp_path / "owned"
    directory.mkdir()
    path = directory / "compiled.msi"
    raw = b"synthetic inert MSI metadata reader fixture"
    path.write_bytes(raw)
    pin = hashlib.sha256(raw).hexdigest()
    candidate = "1" * 64
    recipe = wix_data_recipe.WindowsInstallerRecipe(
        candidate, "2" * 64, "3" * 40, "windows-x64", "development",
        "2.0.0", "x64", b"synthetic source recipe")
    product = wix_data_recipe._guid(candidate, "product")
    package = "{22222222-2222-2222-2222-222222222222}"
    rows = [("ProductCode", product), ("ProductVersion", "2.0.0")]
    return msi_observation, path, raw, pin, recipe, rows, package


@pytest.mark.parametrize("target,architecture,template", [
    ("windows-x64", "x64", "x64;0"),
    ("windows-arm64", "arm64", "Arm64;1033"),
])
def test_exact_metadata_identity_and_hold(fixture, monkeypatch, target, architecture, template):
    owner, path, raw, pin, recipe, rows, package = fixture
    recipe = recipe._replace(target=target, architecture=architecture)
    read_calls = []
    def read(selected, size):
        assert selected == path and size == len(raw)
        read_calls.append(selected)
        # Test only our own synthetic file. No truncation or write even on failure.
        with pytest.raises(OSError):
            with selected.open("r+b"):
                pass
        with pytest.raises(OSError):
            selected.rename(selected.with_name("replacement.msi"))
        with pytest.raises(OSError):
            selected.parent.rename(selected.parent.with_name("replacement-owner"))
        return rows, package, template
    monkeypatch.setattr(owner, "_read_msi_metadata", read)
    result = owner.observe_msi(path, recipe=recipe, expected_sha256=pin, expected_size=len(raw))
    assert result == release_manifest.MsiObservation(
        pin, len(raw), rows[0][1], package, "2.0.0", architecture)
    assert read_calls == [path]
    assert path.read_bytes() == raw
    # All handles are released after the observation.
    with path.open("r+b"):
        pass


@pytest.mark.parametrize("change", ["digest", "size", "bool_size", "wrong_recipe"])
def test_invalid_pin_or_recipe_does_not_open_database(fixture, monkeypatch, change):
    owner, path, raw, pin, recipe, _, _ = fixture
    def unexpected(*args):
        pytest.fail("database was opened before independent artifact/recipe identity")
    monkeypatch.setattr(owner, "_read_msi_metadata", unexpected)
    kwargs = dict(recipe=recipe, expected_sha256=pin, expected_size=len(raw))
    kwargs.update({
        "digest": {"expected_sha256": "f" * 64},
        "size": {"expected_size": len(raw) + 1},
        "bool_size": {"expected_size": True},
        "wrong_recipe": {"recipe": recipe._replace(architecture="arm64")},
    }[change])
    with pytest.raises(ValueError):
        owner.observe_msi(path, **kwargs)
    assert path.read_bytes() == raw


@pytest.mark.parametrize("change", ["missing", "duplicate", "foreign", "product", "version",
                                     "invalid_package", "target", "ambiguous_template", "syntax"])
def test_invalid_native_metadata_not_observation(fixture, monkeypatch, change):
    owner, path, raw, pin, recipe, rows, package = fixture
    template = "x64;"
    if change == "missing":
        rows = rows[:1]
    elif change == "duplicate":
        rows = [rows[0], rows[0], rows[1]]
    elif change == "foreign":
        rows = rows[:1] + [("Other", "2.0.0")]
    elif change == "product":
        rows = [("ProductCode", "{33333333-3333-3333-3333-333333333333}"), rows[1]]
    elif change == "version":
        rows = [rows[0], ("ProductVersion", "2.0.1")]
    elif change == "invalid_package":
        package = "not a package GUID"
    elif change == "target":
        template = "Arm64;0"
    elif change == "ambiguous_template":
        template = "Intel,x64;0"
    else:
        template = "x64;0;extra"
    monkeypatch.setattr(owner, "_read_msi_metadata", lambda *_: (rows, package, template))
    with pytest.raises(ValueError):
        owner.observe_msi(path, recipe=recipe, expected_sha256=pin, expected_size=len(raw))
    assert path.read_bytes() == raw


def test_alias_refused_before_database(fixture, monkeypatch):
    owner, path, raw, pin, recipe, _, _ = fixture
    path.with_name("alias.msi").hardlink_to(path)
    monkeypatch.setattr(owner, "_read_msi_metadata", lambda *_: pytest.fail("aliased database opened"))
    with pytest.raises(ValueError):
        owner.observe_msi(path, recipe=recipe, expected_sha256=pin, expected_size=len(raw))


def test_source_only_observer_not_stock_runtime():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    selection = build._application_selection(root, "windows-x64")
    assert selection(root / "scripts/distribution", ["msi_observation.py", "launch.py"]) == {
        "msi_observation.py"}

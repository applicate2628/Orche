"""Only declarative source is emitted; no package tool or installer execution."""
import hashlib
import json
import xml.etree.ElementTree as ET

import pytest

from scripts.distribution import build, wix_data_recipe


@pytest.fixture
def sealed(tmp_path):
    target = build._launcher_module().current_target()
    if target not in wix_data_recipe.ARCHITECTURES:
        pytest.skip("native Windows profile verification")
    version = "2.1.7"
    source_commit = "1" * 40
    evidence = b"{}\n"
    inputs = dict(schema="orche-candidate-inputs.v2", sourceCommit=source_commit,
                  builder=dict(filesSha256={"fixture": "2" * 64}, python="fixture", git="fixture"),
                  target=target, release="development", nativePins={},
                  runtimeEvidenceSha256=hashlib.sha256(evidence).hexdigest())
    raw = build._candidate_json(inputs)
    cid = hashlib.sha256(raw).hexdigest()
    store = tmp_path / "store"
    prepared = store / cid / "prepared"
    bundle = prepared / "bundle"
    (bundle / "app" / "empty" / "nested").mkdir(parents=True)
    (bundle / "python").mkdir()
    (bundle / "app" / "install.py").write_bytes(b'raise RuntimeError("never execute fixture")\n')
    (bundle / "python" / "python.exe").write_bytes(b"synthetic executable bytes")
    (bundle / "app" / "space & name.txt").write_bytes(b"fixture")
    (bundle / "launch.py").write_bytes(b'raise RuntimeError("never execute fixture")\n')
    (bundle / "runtime-evidence.json").write_bytes(evidence)
    (bundle / build.CANDIDATE_INPUTS).write_bytes(raw)
    (bundle / "bundle.json").write_text(json.dumps(dict(schemaVersion=3, product="Orche",
        release="development", target=target, runtimeProfile="cpython-stdlib-only",
        python="python/python.exe", entry="app/install.py", runtimeEvidence="runtime-evidence.json",
        runtimeEvidenceSha256=inputs["runtimeEvidenceSha256"])), encoding="ascii")
    seal = build.payload_seal(bundle)
    pin = hashlib.sha256(seal).hexdigest()
    (prepared / "payload-seal.json").write_bytes(seal)
    build._write_candidate_record(prepared / "preparation.json",
        dict(candidateId=cid, inputs=inputs, status="prepared", attempt="attempt-fixture", sealSha256=pin))
    return store, cid, pin, dict(source_commit=source_commit, target=target,
        release="development", product_version=version), bundle, seal


def test_exact_data_recipe_is_deterministic_and_has_no_executable_actions(sealed, monkeypatch):
    store, cid, pin, profile, bundle, seal = sealed
    # A receipt is not an installer. The only allowed effects of this function are reads.
    monkeypatch.setattr("subprocess.run", lambda *a, **k: pytest.fail("must not invoke tool"))
    first = wix_data_recipe.create_recipe(store, cid, pin, **profile)
    assert first == wix_data_recipe.create_recipe(store, cid, pin, **profile)
    assert first.candidate_id == cid and first.seal_sha256 == pin
    assert first.source_commit == profile["source_commit"] and first.target == profile["target"]
    assert first.product_version == profile["product_version"]
    assert first.architecture == profile["target"].split("-")[1]
    root = ET.fromstring(first.wxs)
    ns = {"w": "http://wixtoolset.org/schemas/v4/wxs"}
    tag = lambda e: e.tag.rsplit("}", 1)[-1]
    assert {tag(e) for e in root.iter()} <= {"Wix", "Package", "MediaTemplate",
        "StandardDirectory", "Directory", "Component", "File", "CreateFolder", "Feature", "ComponentRef"}
    package = root.find("w:Package", ns)
    assert package.attrib["Scope"] == "perMachine" and package.attrib["UpgradeStrategy"] == "none"
    assert package.attrib["Version"] == profile["product_version"]
    # Windows Installer ProductName is limited to 63 characters (ICE16).
    assert 0 < len(package.attrib["Name"]) <= 63
    assert package.attrib["Compressed"] == "yes" and package.attrib["ShortNames"] == "no"
    assert root.find(".//w:MediaTemplate", ns).attrib == {"EmbedCab": "yes"}
    location = root.find(".//w:StandardDirectory", ns)
    assert location.attrib == {"Id": "ProgramFiles64Folder"}
    chain = location
    for name in ["Orche", "releases", cid]:
        chain = chain.find("w:Directory", ns)
        assert chain.attrib["Name"] == name
    manifest = json.loads(seal)["members"]
    seen_files, seen_dirs = {}, set()
    def visit(directory, prefix=""):
        for child in directory.findall("w:Directory", ns):
            p = prefix + child.attrib["Name"]
            seen_dirs.add(p)
            visit(child, p + "/")
        for component in directory.findall("w:Component", ns):
            assert component.attrib["Bitness"] == "always64"
            file = component.find("w:File", ns)
            if file is not None:
                p = prefix + file.attrib["Name"]
                assert file.attrib["KeyPath"] == "yes" and file.attrib["Vital"] == "yes"
                assert file.attrib["Source"] == "!(bindpath.OrchePayload)" + p.replace("/", "\\")
                assert p not in seen_files
                seen_files[p] = file.attrib["Id"]
            else:
                assert component.find("w:CreateFolder", ns) is not None
    visit(chain)
    assert set(seen_files) == {p for p, row in manifest.items() if row[0] == "file"}
    assert seen_dirs == {p for p, row in manifest.items() if row[0] == "directory"}
    assert len(set(seen_files.values())) == len(seen_files)
    assert len(root.findall(".//w:CreateFolder", ns)) == 1
    components = {c.attrib["Id"] for c in root.findall(".//w:Component", ns)}
    assert components == {c.attrib["Id"] for c in root.findall(".//w:ComponentRef", ns)}
    assert build.payload_seal(bundle) == seal


def test_distinct_candidate_products_do_not_share_component_identity(sealed):
    _, cid, _, profile, _, seal = sealed
    ns = {"w": "http://wixtoolset.org/schemas/v4/wxs"}
    members = json.loads(seal)["members"]
    first = ET.fromstring(wix_data_recipe._xml(cid, profile["product_version"], members))
    second = ET.fromstring(wix_data_recipe._xml("9" * 64, profile["product_version"], members))
    assert first.find("w:Package", ns).attrib["ProductCode"] != second.find("w:Package", ns).attrib["ProductCode"]
    assert {c.attrib["Guid"] for c in first.findall(".//w:Component", ns)}.isdisjoint(
        {c.attrib["Guid"] for c in second.findall(".//w:Component", ns)})
    assert first.find(".//w:Directory[@Id='dir_candidate']", ns).attrib["Name"] == cid
    assert second.find(".//w:Directory[@Id='dir_candidate']", ns).attrib["Name"] == "9" * 64


@pytest.mark.parametrize("field,value", [("source_commit", "3" * 40), ("target", "linux-x64"),
    ("release", "another"), ("product_version", "256.1.0"), ("product_version", "1.0.65536"),
    ("product_version", "development")])
def test_mixed_profile_or_invalid_msi_version_refuses(sealed, field, value):
    store, cid, pin, profile, bundle, seal = sealed
    with pytest.raises(ValueError):
        wix_data_recipe.create_recipe(store, cid, pin, **dict(profile, **{field: value}))
    assert build.payload_seal(bundle) == seal


def test_seal_and_payload_drift_refused(sealed):
    store, cid, pin, profile, bundle, seal = sealed
    with pytest.raises(ValueError):
        wix_data_recipe.create_recipe(store, cid, "0" * 64, **profile)
    (bundle / "app/install.py").write_bytes(b"changed")
    with pytest.raises(ValueError):
        wix_data_recipe.create_recipe(store, cid, pin, **profile)


@pytest.mark.parametrize("members", [
    {"../escape": ["file", "1" * 64, False]},
    {"file.py": ["file", "1" * 64, False], "FILE.PY": ["file", "2" * 64, False]},
    {"inside": ["link", "elsewhere"]},
    {"dir/trailing.": ["file", "1" * 64, False], "dir": ["directory"]},
    {"dir/a$(var.name)": ["file", "1" * 64, False], "dir": ["directory"]},
    {"without-parent/leaf": ["file", "1" * 64, False]},
    {"CON.txt": ["file", "1" * 64, False]},
])
def test_unsupported_msi_member_spellings_cannot_enter_recipe(members):
    with pytest.raises(ValueError):
        wix_data_recipe._member_paths(members)

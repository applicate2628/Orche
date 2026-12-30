"""Read-only compiled data-table qualification: no MSI actions or CAB bytes."""
from contextlib import contextmanager
import copy
import hashlib
import json
import os
import struct

import pytest

from scripts.distribution import build, msi_observation, release_manifest, wix_data_recipe

pytestmark = pytest.mark.skipif(os.name != "nt", reason="native Windows artifact hold")

# The same standard data-package action profile established by the controlled
# WiX qualification. Tests build rows independently of the new verifier.
ACTIONS = {
    "InstallExecuteSequence": "ValidateProductID CostInitialize FileCost CostFinalize InstallValidate InstallInitialize ProcessComponents UnpublishFeatures RemoveFiles RemoveFolders CreateFolders InstallFiles RegisterUser RegisterProduct PublishFeatures PublishProduct InstallFinalize",
    "InstallUISequence": "ValidateProductID CostInitialize FileCost CostFinalize ExecuteAction",
    "AdminExecuteSequence": "CostInitialize FileCost CostFinalize InstallValidate InstallInitialize InstallAdminPackage InstallFiles InstallFinalize",
    "AdminUISequence": "CostInitialize FileCost CostFinalize ExecuteAction",
    "AdvtExecuteSequence": "CostInitialize CostFinalize InstallValidate InstallInitialize PublishFeatures PublishProduct InstallFinalize",
}


# Deterministic inert contents with the same declared lengths as the table fixture.
CONTENTS = {
    build.CANDIDATE_INPUTS: b"candidate!",
    "bundle.json": b"b" * 20,
    "app/file name.txt": b"c" * 30,
}


def compiled_feature(**changes):
    # Model the fixed native projection: an omitted safety-relevant column
    # cannot distinguish a changed database row from the authored feature.
    feature = {"Feature": "RetainedData", "Feature_Parent": "", "Level": "1",
               "Directory_": "", "Attributes": "0"}
    feature.update(changes)
    return [tuple(feature[key] for key in msi_observation._COLUMNS["Feature"])]


@pytest.fixture
def data_msi(tmp_path):
    owner = tmp_path / "owned"
    owner.mkdir()
    path = owner / "compiled.msi"
    path.write_bytes(b"synthetic table reader input")
    pin = hashlib.sha256(path.read_bytes()).hexdigest()
    cid = hashlib.sha256(CONTENTS[build.CANDIDATE_INPUTS]).hexdigest()
    members = {
        **{ref: ["file", hashlib.sha256(content).hexdigest(), False]
           for ref, content in CONTENTS.items()},
        "app": ["directory"],
        "app/empty": ["directory"],
    }
    seal = build._candidate_json({"schema": "orche-bundle-payload-seal.v1", "members": members})
    seal_pin = hashlib.sha256(seal).hexdigest()
    recipe = wix_data_recipe.WindowsInstallerRecipe(cid, seal_pin, "3" * 40,
        "windows-x64", "development", "2.0.0", "x64",
        wix_data_recipe._xml(cid, "2.0.0", members))
    product = wix_data_recipe._guid(cid, "product")
    observation = release_manifest.MsiObservation(pin, path.stat().st_size, product,
        "{22222222-2222-2222-2222-222222222222}", "2.0.0", "x64")

    def key(name):
        return hashlib.sha256(name.encode("utf-8")).hexdigest()

    def did(name):
        return "d_" + key(name) if name else "dir_candidate"

    refs = (build.CANDIDATE_INPUTS, "bundle.json", "app/file name.txt")
    files = [("f_" + key(ref), "c_" + key(ref), ref.rsplit("/", 1)[-1],
              str(index * 10), str(index), "512", "") for index, ref in enumerate(refs, 1)]
    component_rows = [("c_" + key(ref), wix_data_recipe._guid(cid, "component:" + ref),
                       did(ref.rpartition("/")[0]), "256", "", "f_" + key(ref)) for ref in refs]
    empty = "app/empty"
    component_rows.append(("c_" + key(empty), wix_data_recipe._guid(cid, "component:" + empty),
                           did(empty), "256", "", ""))
    data = {
        "Property": list({"ALLUSERS": "1", "Manufacturer": "Orche",
            "ProductCode": product, "ProductLanguage": "0", "ProductName": "Orche data " + cid[:16],
            "ProductVersion": "2.0.0"}.items()),
        "Directory": [("TARGETDIR", "", "SourceDir"), ("ProgramFiles64Folder", "TARGETDIR", "PFiles64"),
            ("dir_orche", "ProgramFiles64Folder", "Orche"), ("dir_releases", "dir_orche", "releases"),
            ("dir_candidate", "dir_releases", cid), (did("app"), "dir_candidate", "app"),
            (did(empty), did("app"), "empty")],
        "File": files,
        "Component": component_rows,
        "CreateFolder": [(did(empty), "c_" + key(empty))],
        "Feature": compiled_feature(),
        "FeatureComponents": [("RetainedData", row[0]) for row in component_rows],
        "Media": [("1", "3", "#cab1.cab", "")],
        "MsiFileHash": [(files[0][0], "0")],
        "_Streams": [("cab1.cab",), ("\x05SummaryInformation",)],
        # Neither SQL row order nor absolute action sequence numbers are contractual.
        **{name: list(reversed([(action, "", str(index * index + 3))
                                for index, action in enumerate(actions.split(), 1)]))
           for name, actions in ACTIONS.items()},
    }
    data["_Tables"] = [(name,) for name in sorted((set(data) - {"_Streams"}) | {"_Validation"})]
    return path, recipe, seal, observation, data


def test_compiled_tables_use_existing_observation_and_held_file(data_msi, monkeypatch):
    path, recipe, seal, observation, data = data_msi
    calls = []
    def read(selected, size, layout):
        assert selected == path and size == observation.size
        calls.append(selected)
        with pytest.raises(OSError):
            with selected.open("r+b"):
                pass
        with pytest.raises(OSError):
            selected.rename(selected.with_name("replacement.msi"))
        return data, 2
    monkeypatch.setattr(msi_observation, "_read_msi_tables", read)
    monkeypatch.setattr(msi_observation, "_read_msi_metadata",
                        lambda *_: pytest.fail("metadata re-query is unnecessary"))
    result = msi_observation.qualify_msi_tables(path, recipe=recipe, detached_seal=seal,
                                                observation=observation)
    assert result == msi_observation.MsiTableObservation(
        observation, recipe.candidate_id, recipe.seal_sha256, 3, 2, 4, 60, 1)
    assert calls == [path]
    with path.open("r+b"):
        pass


def test_multiple_embedded_cabs_and_optional_compiler_hash_metadata(data_msi, monkeypatch):
    path, recipe, seal, observation, data = data_msi
    data["Media"] = [("1", "1", "#one.cab", ""), ("2", "3", "#two.cab", "")]
    data["_Streams"] = [("one.cab",), ("two.cab",), ("\x05SummaryInformation",)]
    data["_Tables"].remove(("MsiFileHash",))
    del data["MsiFileHash"]
    monkeypatch.setattr(msi_observation, "_read_msi_tables", lambda *_: (data, 2))
    result = msi_observation.qualify_msi_tables(path, recipe=recipe, detached_seal=seal,
                                                observation=observation)
    assert result.embedded_cabinet_count == 2 and result.declared_file_bytes == 60


@pytest.mark.parametrize("defect", ["extra_effect_table", "missing_table", "wrong_property", "wrong_dir",
    "wrong_file", "noncompressed", "wrong_component", "wrong_feature", "empty_dir",
    "duplicate_file", "extra_action", "action_condition", "external_media", "uncovered_files",
    "foreign_stream", "foreign_hash_row"])
def test_compiled_table_contract_refuses_mismatches(data_msi, monkeypatch, defect):
    path, recipe, seal, observation, original = data_msi
    data = copy.deepcopy(original)
    if defect == "extra_effect_table":
        data["_Tables"].append(("CustomAction",))
    elif defect == "missing_table":
        data["_Tables"].remove(("File",))
    elif defect == "wrong_property":
        data["Property"].append(("TARGETDIR", "other"))
    elif defect == "wrong_dir":
        data["Directory"][-1] = (data["Directory"][-1][0], "TARGETDIR", "empty")
    elif defect == "wrong_file":
        data["File"][0] = data["File"][0][:2] + ("different.txt",) + data["File"][0][3:]
    elif defect == "noncompressed":
        data["File"][0] = data["File"][0][:5] + (str(512 | 8192), "")
    elif defect == "wrong_component":
        data["Component"][0] = data["Component"][0][:-2] + ("condition", data["Component"][0][-1])
    elif defect == "wrong_feature":
        data["FeatureComponents"].pop()
    elif defect == "empty_dir":
        data["CreateFolder"].clear()
    elif defect == "duplicate_file":
        data["File"].append(data["File"][0])
    elif defect == "extra_action":
        data["InstallExecuteSequence"].append(("Unexpected", "", "9000"))
    elif defect == "action_condition":
        action, _, sequence = data["InstallExecuteSequence"][0]
        data["InstallExecuteSequence"][0] = (action, "1", sequence)
    elif defect == "external_media":
        data["Media"] = [("1", "3", "cab1.cab", "other")]
    elif defect == "uncovered_files":
        data["Media"] = [("1", "2", "#cab1.cab", "")]
    elif defect == "foreign_stream":
        data["_Streams"].append(("Unexpected",))
    else:
        data["MsiFileHash"] = [("foreign", "0")]
    monkeypatch.setattr(msi_observation, "_read_msi_tables", lambda *_: (data, 2))
    with pytest.raises(ValueError):
        msi_observation.qualify_msi_tables(path, recipe=recipe, detached_seal=seal,
                                           observation=observation)


@pytest.mark.parametrize(("table", "first", "second"), [
    ("InstallExecuteSequence", "ProcessComponents", "InstallFinalize"),
    ("InstallUISequence", "CostInitialize", "ExecuteAction"),
    ("AdminExecuteSequence", "InstallInitialize", "InstallAdminPackage"),
    ("AdminUISequence", "FileCost", "CostFinalize"),
    ("AdvtExecuteSequence", "PublishProduct", "InstallFinalize"),
])
def test_effect_action_order(data_msi, table, first, second):
    _, recipe, seal, _, data = data_msi
    by_name = {name: sequence for name, _, sequence in data[table]}
    by_name[first], by_name[second] = by_name[second], by_name[first]
    data[table] = [(name, condition, by_name[name]) for name, condition, _ in data[table]]
    with pytest.raises(ValueError, match="standard action"):
        msi_observation._verify_tables(msi_observation._layout(recipe, seal), data, 2)


@pytest.mark.parametrize("directory", ["TARGETDIR", "ProgramFiles64Folder"])
def test_effect_directory_anchor(data_msi, directory):
    _, recipe, seal, _, data = data_msi
    data["Directory"] = [(key, parent, "Unexpected" if key == directory else name)
                         for key, parent, name in data["Directory"]]
    with pytest.raises(ValueError, match="directory"):
        msi_observation._verify_tables(msi_observation._layout(recipe, seal), data, 2)


@pytest.mark.parametrize("changes", [
    {"Feature_Parent": "Other"}, {"Directory_": "TARGETDIR"}, {"Attributes": "1"},
])
def test_effect_feature_projection(data_msi, changes):
    _, recipe, seal, _, data = data_msi
    data["Feature"] = compiled_feature(**changes)
    with pytest.raises(ValueError, match="feature"):
        msi_observation._verify_tables(msi_observation._layout(recipe, seal), data, 2)


# Exercise the real table projection and validation using inert data, with no
# Windows Installer database or CAB payload access in these synthetic tests.
@pytest.mark.parametrize(("word_count", "flags", "accept"), [
    (0, 512, False), (2, 512, True), (0, 512 | 16384, True),
    (2, 512 | 8192, False), (2, 512 | 8192 | 16384, False),
])
def test_effective_source_compression(data_msi, monkeypatch, word_count, flags, accept):
    path, recipe, seal, observation, data = data_msi
    data["File"] = [row[:5] + (str(flags),) + row[6:] for row in data["File"]]
    summaries = install_fake_database(monkeypatch, data, word_count)
    def qualify():
        return msi_observation.qualify_msi_tables(path, recipe=recipe, detached_seal=seal,
                                                  observation=observation)
    if accept:
        assert qualify().embedded_cabinet_count == 1
    else:
        with pytest.raises(ValueError, match="file owner, target or media"):
            qualify()
    assert summaries == [15]


@pytest.mark.parametrize(("name_case", "version_case", "accept"), [
    ("colon", "", False), ("extra_separator", "", False),
    ("empty_alias", "", False), ("ordinary", "companion", False),
    ("short_long", "1.00.2.0", True), ("ordinary", "1", True),
    ("ordinary", "", True),
])
def test_file_target_and_key_path_version(data_msi, monkeypatch, name_case, version_case, accept):
    path, recipe, seal, observation, data = data_msi
    row = data["File"][0]
    names = {"colon": row[2] + ":source", "extra_separator": "S|T|" + row[2],
             "empty_alias": "|" + row[2], "short_long": "SHORT~1|" + row[2],
             "ordinary": row[2]}
    data["File"][0] = row[:2] + (names[name_case],) + row[3:]
    version = data["File"][1][0] if version_case == "companion" else version_case
    install_fake_database(monkeypatch, data, 2, {row[0]: version})
    if accept:
        assert msi_observation.qualify_msi_tables(path, recipe=recipe, detached_seal=seal,
                                                      observation=observation).file_count == 3
    else:
        with pytest.raises(ValueError):
            msi_observation.qualify_msi_tables(path, recipe=recipe, detached_seal=seal,
                                               observation=observation)


def install_fake_database(monkeypatch, data, word_count, versions=None):
    versions = versions or {}
    summaries = []
    @contextmanager
    def database(_selected, _size):
        def rows(key, limit):
            values = data[key]
            assert len(values) <= limit
            if key != "File":
                return values
            source_fields = ("File", "Component_", "FileName", "FileSize", "Sequence", "Attributes")
            result = []
            for row in values:
                fields = dict(zip(source_fields, row[:6], strict=True))
                fields["Version"] = versions.get(row[0], "")
                result.append(tuple(fields[col] for col in msi_observation._COLUMNS["File"]))
            return result
        def summary(property_id):
            summaries.append(property_id)
            assert property_id == 15
            return word_count
        yield rows, summary, lambda *_: pytest.fail("cabinet data read by structural check")
    monkeypatch.setattr(msi_observation, "_read_database", database)
    return summaries


@pytest.mark.parametrize("defect", ["seal", "recipe", "product", "size", "digest"])
def test_independent_pins_and_canonical_recipe_precede_native_read(data_msi, monkeypatch, defect):
    path, recipe, seal, observation, _ = data_msi
    if defect == "seal":
        seal += b"\n"
    elif defect == "recipe":
        recipe = recipe._replace(wxs=b"another recipe")
    elif defect == "product":
        observation = observation._replace(product_code="{33333333-3333-3333-3333-333333333333}")
    elif defect == "size":
        observation = observation._replace(size=observation.size + 1)
    else:
        observation = observation._replace(sha256="0" * 64)
    monkeypatch.setattr(msi_observation, "_read_msi_tables",
                        lambda *_: pytest.fail("table read before artifact identity"))
    with pytest.raises(ValueError):
        msi_observation.qualify_msi_tables(path, recipe=recipe, detached_seal=seal,
                                           observation=observation)

def synthetic_payload_plan(data_msi, *, empty_file=False):
    _, recipe, seal, _, data = data_msi
    contents = dict(CONTENTS)
    if empty_file:
        ref = "app/file name.txt"
        contents[ref] = b""
        members = json.loads(seal)["members"]
        members[ref][1] = hashlib.sha256(b"").hexdigest()
        seal = build._candidate_json({"schema": "orche-bundle-payload-seal.v1", "members": members})
        recipe = recipe._replace(seal_sha256=hashlib.sha256(seal).hexdigest())
        row = data["File"][2]
        data["File"][2] = row[:3] + ("0",) + row[4:]
    # Table fetch order is irrelevant; Media.LastSequence defines cabinet
    # membership, and sequence position defines exact decompressed file order.
    data["File"].reverse()
    data["Media"] = [("2", "3", "#last.cab", ""), ("1", "2", "#first.cab", "")]
    data["_Streams"] = [("last.cab",), ("first.cab",), ("\x05SummaryInformation",)]
    declared_bytes, plan = msi_observation._verify_tables(msi_observation._layout(recipe, seal), data, 2)
    independent_members = tuple(("f_" + hashlib.sha256(ref.encode()).hexdigest(),
                                 len(content), hashlib.sha256(content).hexdigest())
                                for ref, content in contents.items())
    assert declared_bytes == sum(map(len, contents.values()))
    assert plan == (("first.cab", independent_members[:2]),
                    ("last.cab", independent_members[2:]))
    return plan, tuple(contents.values())


def test_payload_plan_binds_seal_hashes_to_verified_sequence_ranges(data_msi):
    synthetic_payload_plan(data_msi)


def test_payload_digest_verifies_multiple_cabinets_and_empty_file_without_extraction(data_msi):
    plan, contents = synthetic_payload_plan(data_msi, empty_file=True)
    proof = msi_observation._PayloadDigestCheck(plan)
    bodies = iter(contents)
    for name, members in plan:
        proof.begin_cabinet(name)
        for identifier, size, _ in members:
            body = next(bodies)
            proof.begin_member(identifier, size)
            proof.write(body[:2])
            proof.write(body[2:])
            proof.end_member()
        proof.end_cabinet()
    assert proof.finish() == (3, 30, 2)


@pytest.mark.parametrize("defect", [
    "foreign_cabinet", "wrong_order", "foreign_member", "wrong_declared_size",
    "overlong", "short", "different_hash", "duplicate_member",
    "missing_member", "missing_cabinet", "duplicate_cabinet", "interrupted",
])
def test_payload_digest_refuses_incorrect_or_incomplete_callbacks(data_msi, defect):
    plan, contents = synthetic_payload_plan(data_msi)
    proof = msi_observation._PayloadDigestCheck(plan)
    cabinet, members = plan[0]
    first, size, _ = members[0]
    second, second_size, _ = members[1]

    with pytest.raises(ValueError):
        if defect == "foreign_cabinet":
            proof.begin_cabinet("other.cab")
        else:
            proof.begin_cabinet(cabinet)
            if defect == "wrong_order":
                proof.begin_member(second, second_size)
            elif defect == "foreign_member":
                proof.begin_member("f_unknown", size)
            elif defect == "wrong_declared_size":
                proof.begin_member(first, size + 1)
            elif defect == "missing_member":
                proof.end_cabinet()
            else:
                proof.begin_member(first, size)
                if defect == "overlong":
                    proof.write(contents[0] + b"!")
                elif defect == "short":
                    proof.write(contents[0][:-1])
                    proof.end_member()
                elif defect == "different_hash":
                    proof.write(b"x" * size)
                    proof.end_member()
                elif defect == "interrupted":
                    proof.finish()
                else:
                    proof.write(contents[0])
                    proof.end_member()
                    if defect == "duplicate_member":
                        proof.begin_member(first, size)
                    else:
                        proof.begin_member(second, second_size)
                        proof.write(contents[1])
                        proof.end_member()
                        proof.end_cabinet()
                        if defect == "missing_cabinet":
                            proof.finish()
                        else:
                            proof.begin_cabinet(cabinet)
    # Even a corrected later callback cannot turn the failed invocation into
    # an accepted receipt.
    with pytest.raises(ValueError):
        proof.finish()

def benign_cabinet(entries):
    """One ordinary uncompressed CAB test fixture; no cabinet parser or extractor."""
    file_rows, offset = [], 0
    for identifier, body in entries:
        file_rows.append(struct.pack("<IIHHHH", len(body), offset, 0, 0, 0, 32)
                         + identifier.encode("ascii") + b"\0")
        offset += len(body)
    body = b"".join(data for _, data in entries)
    assert 0 < len(body) < 32768
    # Standard one-folder CAB with one uncompressed data block; zero means no
    # optional block checksum. The maintained Windows decoder owns all parsing.
    file_table = b"".join(file_rows)
    data_offset = 36 + 8 + len(file_table)
    data_block = struct.pack("<IHH", 0, len(body), len(body)) + body
    header = struct.pack("<4s5I2B5H", b"MSCF", 0, data_offset + len(data_block), 0,
                         44, 0, 3, 1, 1, len(entries), 0, 17, 0)
    folder = struct.pack("<IHH", data_offset, 1, 0)
    return bytearray(header + folder + file_table + data_block)


def synthetic_native_cabinets(data_msi):
    path, recipe, seal, observation, data = data_msi
    # The instrumented database represents a held MSI large enough to contain
    # these two synthetic embedded streams.
    path.write_bytes(b"synthetic held MSI".ljust(4096, b"\0"))
    observation = observation._replace(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                       size=path.stat().st_size)
    contents = dict(CONTENTS)
    last = "app/file name.txt"
    contents[last] = b""
    members = json.loads(seal)["members"]
    members[last][1] = hashlib.sha256(b"").hexdigest()
    seal = build._candidate_json({"schema": "orche-bundle-payload-seal.v1", "members": members})
    recipe = recipe._replace(seal_sha256=hashlib.sha256(seal).hexdigest())
    row = data["File"][2]
    data["File"][2] = row[:3] + ("0",) + row[4:]
    data["File"].reverse()
    data["Media"] = [("2", "3", "#last.cab", ""), ("1", "1", "#first.cab", "")]
    data["_Streams"] = [("first.cab",), ("last.cab",), ("\x05SummaryInformation",)]
    ordered = [("f_" + hashlib.sha256(ref.encode()).hexdigest(), body)
               for ref, body in contents.items()]
    return path, recipe, seal, observation, data, {
        "first.cab": ordered[:1], "last.cab": ordered[1:],
    }


@pytest.mark.parametrize("defect", [
    None, "wrong_hash", "missing_member", "foreign_member", "wrong_order",
    "size_mismatch", "trailing_byte", "no_decoder_callbacks",
])
def test_system_cabinet_decoder_qualifies_only_exact_held_synthetic_payload(data_msi, monkeypatch, defect):
    path, recipe, seal, observation, data, entries = synthetic_native_cabinets(data_msi)
    if defect == "wrong_hash":
        key, body = entries["first.cab"][0]
        entries["first.cab"][0] = (key, b"x" * len(body))
    elif defect == "missing_member":
        entries["last.cab"].pop()
    elif defect == "foreign_member":
        key, body = entries["first.cab"][0]
        entries["first.cab"][0] = ("f_other", body)
    elif defect == "wrong_order":
        entries["last.cab"].reverse()
    elif defect == "size_mismatch":
        key, body = entries["first.cab"][0]
        entries["first.cab"][0] = (key, body + b"!")
    cabinets = {name: benign_cabinet(rows) for name, rows in entries.items()}
    if defect == "trailing_byte":
        cabinets["first.cab"].append(0)
    calls = []
    @contextmanager
    def database(selected, size):
        assert selected == path and size == observation.size
        calls.append("database")
        def rows(name, limit):
            assert len(data[name]) <= limit
            return data[name]
        def summary(prop):
            assert prop == 15
            calls.append("word_count")
            return 2
        def cabinet(name):
            calls.append(name)
            with pytest.raises(OSError):
                with selected.open("r+b"):
                    pass
            return cabinets[name]
        yield rows, summary, cabinet
    monkeypatch.setattr(msi_observation, "_read_database", database)
    if defect == "no_decoder_callbacks":
        monkeypatch.setattr(msi_observation._cabinet_reader, "_decode", lambda *_: None)
    before = list(path.parent.iterdir())
    if defect is None:
        result = msi_observation.qualify_msi_payload(path, recipe=recipe, detached_seal=seal,
                                                     observation=observation)
        assert result.tables.msi == observation
        assert (result.verified_file_count, result.verified_file_bytes,
                result.verified_cabinet_count) == (3, 30, 2)
        assert calls == ["database", "word_count", "first.cab", "last.cab"]
    else:
        with pytest.raises(ValueError):
            msi_observation.qualify_msi_payload(path, recipe=recipe, detached_seal=seal,
                                                observation=observation)
    # No CAB member was extracted, even for non-matching data.
    assert list(path.parent.iterdir()) == before

@pytest.mark.parametrize(("name", "flags"), [
    (b"other.cab", 0), (b"*", 0), (b"selected.cab", 1),
])
def test_cabinet_virtual_open_never_accepts_external_spill_or_writable_input(name, flags):
    reader = msi_observation._cabinet_reader
    state = reader._Callbacks(bytearray(b"inert"), None)
    # The guarded callback is tested with an identity signature, so no
    # native parser is asked to process a malformed or hostile cabinet.
    open_input = state.guard(lambda callback: callback, state.open_input, -1)
    assert open_input(name, flags, 0) == -1 and state.failure == "open_input"
    assert not state.positions
    assert open_input(reader._CAB, 0, 0) == -1


@pytest.mark.parametrize("notification", [1, 4])  # partial file / next cabinet
def test_cabinet_continuation_callbacks_abort_without_opening_another_object(notification):
    reader = msi_observation._cabinet_reader
    state = reader._Callbacks(bytearray(b"inert"), None)
    notify = state.guard(lambda callback: callback, state.notify, -1)
    assert notify(notification, None) == -1 and state.failure == "notify"
    assert not state.positions


def test_cabinet_hash_write_checks_budget_before_native_buffer_copy(data_msi, monkeypatch):
    plan, _ = synthetic_payload_plan(data_msi)
    proof = msi_observation._PayloadDigestCheck(plan)
    reader = msi_observation._cabinet_reader
    state = reader._Callbacks(bytearray(b"inert"), proof)
    cabinet, entries = plan[0]
    identifier, size, _ = entries[0]
    proof.begin_cabinet(cabinet)
    proof.begin_member(identifier, size)
    state.output = identifier
    # No memory read is attempted for an oversized callback.
    monkeypatch.setattr(reader.c, "string_at", lambda *_: pytest.fail("native memory copy before byte bound"))
    write = state.guard(lambda callback: callback, state.write, 0xffffffff)
    assert write(reader._OUTPUT, 1, size + 1) == 0xffffffff
    assert state.failure == "write"
    with pytest.raises(ValueError):
        proof.finish()

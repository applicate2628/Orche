"""Source-only generation keeps reviewed origins and role-pair decisions unchanged."""
import json

import pytest

from scripts.maintenance import refresh_selected_lead_role_projection as author
from test_selected_lead_role_projection import endpoint, pair, sha, supplier, tree, wire
from test_global_nonlead_receipt import _installer


def input_data():
    impl = _installer()
    packaged, retained, previous, stock = pair("package"), pair("retained"), pair("prior"), pair("stock")
    origins = (tree(previous, b"first"), tree(packaged, b"second"), tree(retained, b"third"))
    old_stock = tree(stock, b"old managed helper")
    new_stock = tree(stock, b"new managed helper")
    old = wire(supplier(impl, (origins[0], tree(packaged, b"old managed helper")),
                        (origins[1], tree(packaged, b"old managed helper")),
                        (origins[2], tree(retained, b"old managed helper"))))
    return impl, packaged, retained, origins, old_stock, new_stock, old


def test_exact_source_authoring_changes_only_derived_trees_and_is_idempotent():
    impl, packaged, retained, origins, old_stock, new_stock, old = input_data()
    assert author.derive(old, old, old_stock, packaged, [retained]) == old
    generated = author.derive(old, old, new_stock, packaged, [retained])
    rows = json.loads(generated)["relations"]
    before = json.loads(old)["relations"]
    assert [r["predecessor"] for r in rows] == [r["predecessor"] for r in before]
    assert [(r["successor"]["policySha256"], r["successor"]["manifestSha256"]) for r in rows] == [
        (r["successor"]["policySha256"], r["successor"]["manifestSha256"]) for r in before]
    assert [r["successor"] for r in rows] == [
        endpoint(impl, tree(packaged, b"new managed helper")),
        endpoint(impl, tree(packaged, b"new managed helper")),
        endpoint(impl, tree(retained, b"new managed helper"))]
    assert author.derive(generated, old, new_stock, packaged, [retained]) == generated


@pytest.mark.parametrize("fault", ["unknown-origin", "changed-origin-pair", "changed-destination-pair",
                                   "duplicate-origin", "bad-structure", "duplicate-key",
                                   "missing-retained-bytes", "wrong-retained-bytes", "bad-companion-binding"])
def test_source_authoring_refuses_unapproved_or_ambiguous_inputs(fault):
    _, packaged, retained, _, _, stock, old = input_data()
    candidate = json.loads(old)
    rows = candidate["relations"]
    historical = [retained]
    if fault == "unknown-origin":
        rows[0]["predecessor"]["treeSha256"] = sha(b"unknown")
    elif fault == "changed-origin-pair":
        rows[0]["predecessor"]["policySha256"] = sha(b"unknown policy")
    elif fault == "changed-destination-pair":
        rows[0]["successor"]["policySha256"] = sha(b"unknown destination")
    elif fault == "duplicate-origin":
        rows.append(rows[0])
    elif fault == "bad-structure":
        candidate["not-a-supplier-field"] = 0
    elif fault == "missing-retained-bytes":
        historical = []
    elif fault == "wrong-retained-bytes":
        historical = [pair("unadmitted")]
    elif fault == "bad-companion-binding":
        historical = [(retained[0], packaged[1])]
    raw = b'{"schema":0,' + wire(candidate)[1:] if fault == "duplicate-key" else wire(candidate)
    with pytest.raises(ValueError):
        author.derive(raw, old, stock, packaged, historical)


def test_live_source_pair_cannot_be_invented_from_a_matching_predecessor_digest():
    _, packaged, retained, _, _, stock, old = input_data()
    bad = json.loads(old)
    bad["relations"][0]["successor"] = bad["relations"][2]["successor"].copy()
    with pytest.raises(ValueError):
        author.derive(wire(bad), old, stock, packaged, [retained])


def test_authoring_uses_exact_commit_not_live_checkout_or_pending_supplier_file(tmp_path, monkeypatch):
    import subprocess

    _, packaged, retained, _, _, _, old = input_data()
    repo = tmp_path / "source-author"
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.STDOUT).strip()

    def put(relative, data):
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    git("init", "--quiet", "--template=")
    put(author.TABLE, old)
    for path, value in zip(author.PACKAGE_PAIR, packaged):
        put(path, value)
    for path, value in zip(author.STOCK_PAIR, retained):
        put(path, value)
    put("src.codex/skills/lead/helper.txt", b"old managed helper")
    git("add", ".")
    # These are synthetic content-addressed fixtures, not repository publication.
    base_tree = git("write-tree").decode()
    env = {"GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
           "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid"}
    import os
    def commit(tree_id, parent=None):
        args = ["git", "-C", str(repo), "commit-tree", tree_id, "-m", "fixture"]
        if parent is not None:
            args += ["-p", parent]
        return subprocess.check_output(args, env=dict(os.environ, **env)).strip().decode()
    base = commit(base_tree)
    put("src.codex/skills/lead/helper.txt", b"new managed helper")
    git("add", ".")
    candidate = commit(git("write-tree").decode(), base)
    put("src.codex/skills/lead/helper.txt", b"DIFFERENT STAGED INPUT")
    git("add", "src.codex/skills/lead/helper.txt")
    put("src.codex/skills/lead/helper.txt", b"DIRTY LIVE INPUT")
    put(".git/info/exclude", b"src.codex/skills/lead/ignored.py\n")
    put("src.codex/skills/lead/ignored.py", b"ignored")
    put("src.codex/skills/lead/untracked.py", b"untracked")
    pending = repo / author.SLOT / ".pending-other-author"
    pending.write_bytes(b"leave this alone")
    live_before = {p.name: (p.read_bytes(), p.stat().st_mode) for p in (repo / author.SLOT).iterdir()}
    real = tree(retained, b"new managed helper")
    seen = []

    def stage(source, private_scratch, target, retained_copy):
        assert target == "windows-x64" and retained_copy is False
        assert source.is_relative_to(repo / ".scratch")
        assert private_scratch.is_relative_to(repo / ".scratch")
        assert (source / "src.codex/skills/lead/helper.txt").read_bytes() == b"new managed helper"
        assert not (source / "src.codex/skills/lead/ignored.py").exists()
        assert not (source / "src.codex/skills/lead/untracked.py").exists()
        assert not (source / author.SLOT / pending.name).exists()
        seen.append(private_scratch)
        return real

    monkeypatch.setattr(author, "_stage_manifest", stage)
    before, output = author.refresh(repo, candidate, base, [base], target="windows-x64", retained_copy=False)
    assert before == old and output != old
    assert seen and all(not path.exists() for path in seen)
    assert {p.name: (p.read_bytes(), p.stat().st_mode) for p in (repo / author.SLOT).iterdir()} == live_before

    def interrupted(source, private_scratch, target, retained_copy):
        stage(source, private_scratch, target, retained_copy)
        raise RuntimeError("simulated interruption")
    monkeypatch.setattr(author, "_stage_manifest", interrupted)
    with pytest.raises(RuntimeError, match="simulated interruption"):
        author.refresh(repo, candidate, base, [base], target="windows-x64", retained_copy=False)
    assert {p.name: (p.read_bytes(), p.stat().st_mode) for p in (repo / author.SLOT).iterdir()} == live_before

    altered = json.loads(old)
    altered["relations"][0]["predecessor"]["treeSha256"] = sha(b"not admitted")
    put(author.TABLE, wire(altered))
    git("add", author.TABLE.as_posix())
    unadmitted = commit(git("write-tree").decode(), candidate)
    calls = len(seen)
    with pytest.raises(ValueError, match="decision changed"):
        author.refresh(repo, unadmitted, base, [base], target="windows-x64", retained_copy=False)
    assert len(seen) == calls


def test_committed_stage_uses_bundle_selected_members_and_explicit_scratch(tmp_path):
    import os
    from pathlib import Path
    import shutil
    import subprocess
    import tarfile

    from scripts.distribution import build
    from test_global_nonlead_receipt import ROOT

    root = tmp_path / ".scratch"
    root.mkdir()
    repo = root / "candidate"
    repo.mkdir()
    for name in build.APP_INPUTS:
        path = repo / name
        if (ROOT / name).is_dir():
            path.mkdir(parents=True, exist_ok=True)
            (path / "fixture.txt").write_bytes(b"fixture")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
    builder = repo / "scripts/distribution/build.py"
    builder.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(build.__file__, builder)
    for target in ("windows-x64", "linux-x64"):
        notice = repo / "scripts/distribution/notices/python-build-standalone" / (target + "-cp315") / "note.txt"
        notice.parent.mkdir(parents=True)
        notice.write_bytes(target.encode())
    (builder.parent / "native_retained_output.py").write_bytes(b"selected native retained member")
    module = repo / "scripts/production_installer.py"
    module.write_text("""
import hashlib, json, pathlib, tempfile
from types import SimpleNamespace
def _stage_canonical_lead_tree(root, lead, helper):
    scratch = helper.parents[1]
    assert pathlib.Path(tempfile.gettempdir()) == scratch
    stage = pathlib.Path(tempfile.mkdtemp())
    assert stage.parent == scratch
    selected = [(p.relative_to(lead).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest())
                for p in lead.rglob("*") if p.is_file()]
    dist = root / "scripts/distribution"
    selected += [(p.relative_to(dist).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest())
                 for p in (dist / "notices").rglob("*.txt")]
    retained = dist / "native_retained_output.py"
    if retained.exists():
        selected.append((retained.name, hashlib.sha256(retained.read_bytes()).hexdigest()))
    members = tuple(sorted(selected))
    digest = hashlib.sha256(json.dumps(["orchestrarium.tree-manifest.sha256.v2", members],
        ensure_ascii=True, separators=(",", ":")).encode("ascii")).hexdigest()
    return SimpleNamespace(path=stage, manifest=members, digest=digest)
""", encoding="utf-8")
    lead = repo / "src.codex/skills/lead"
    lead.mkdir(parents=True)
    (lead / "helper.txt").write_bytes(b"ordinary managed bytes")
    (lead / ".DS_Store").write_bytes(b"excluded by bundle")
    (lead / "standalone.pyc").write_bytes(b"excluded by bundle")

    def git(*args, env=None):
        return subprocess.check_output(["git", "-C", str(repo), *args], env=env).strip()

    git("init", "--quiet", "--template=")
    git("add", "-f", ".")
    env = dict(os.environ, GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid")
    commit = git("commit-tree", git("write-tree").decode(), "-m", "fixture", env=env).decode()
    archive = root / "candidate.tar"
    source = root / "source"
    build.archive_committed_source(repo, commit, archive)
    with tarfile.open(archive, "r:") as admitted:
        admitted.extractall(source, filter="data")
    assert (source / "src.codex/skills/lead/.DS_Store").is_file()
    assert (source / "src.codex/skills/lead/standalone.pyc").is_file()
    helper = ("helper.txt", sha(b"ordinary managed bytes"))
    notice = "notices/python-build-standalone/{target}-cp315/note.txt"
    windows = (helper, (notice.format(target="windows-x64"), sha(b"windows-x64")))
    assert author._stage_manifest(source, root, "windows-x64", False) == windows
    linux = (helper, ("native_retained_output.py", sha(b"selected native retained member")),
             (notice.format(target="linux-x64"), sha(b"linux-x64")))
    assert author._stage_manifest(source, root, "linux-x64", True) == linux
    assert not list(root.glob("tmp*"))
    assert not list(root.glob("orche-selected-app-*"))


def test_cli_emits_artifact_without_supplier_overwrite(tmp_path, monkeypatch, capsys):
    target = tmp_path / author.TABLE
    target.parent.mkdir(parents=True)
    target.write_bytes(b"original source")
    monkeypatch.setattr(author, "ROOT", tmp_path)
    monkeypatch.setattr(author, "refresh", lambda *_, **__: (b"old source", b"new source"))
    base_flags = ["--candidate", "fixture", "--admitted-base", "fixture"]
    with pytest.raises(SystemExit):
        author.main(base_flags)
    flags = [*base_flags, "--target", "windows-x64", "--retained-copy", "no"]
    assert author.main(flags) == 0
    captured = capsys.readouterr()
    assert captured.out == "new source"
    assert "candidate=fixture" in captured.err
    assert "target=windows-x64 retained-copy=no" in captured.err
    with pytest.raises(SystemExit):
        author.main([*flags, "--write"])
    with pytest.raises(SystemExit):
        author.main([*flags, "--output", "../unsafe.json"])
    assert author.main([*flags, "--output", "supplier.json"]) == 0
    assert (tmp_path / ".scratch/supplier.json").read_bytes() == b"new source"
    with pytest.raises(SystemExit):
        author.main([*flags, "--output", "supplier.json"])
    assert target.read_bytes() == b"original source"
    assert list(target.parent.iterdir()) == [target]

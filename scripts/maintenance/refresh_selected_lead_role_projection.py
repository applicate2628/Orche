"""Refresh derived selected-Lead successor hashes before source review.

An already reviewed source commit supplies the origin and role-pair decisions.
This command neither admits new origins nor qualifies or installs a bundle.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tarfile

from scripts import production_installer as installer
from scripts.distribution import build as bundle_source
from .validation_inputs import ROOT

SLOT = Path("shared/selected-lead-role-projection")
TABLE = SLOT / "selected-lead-role-projections.v1.json"
PACKAGE_PAIR = (SLOT / "role-routing-policy.v1.json", SLOT / "orchestrarium-role-manifest.json")
STOCK_PAIR = (Path("shared/role-routing-policy.v1.json"),
              Path("src.codex/agents/orchestrarium-role-manifest.json"))
FIELDS = ("treeSha256", "policySha256", "manifestSha256")
COMPANIONS = installer._SELECTED_LEAD_ROLE_COMPANIONS
SCHEMA = installer._SELECTED_LEAD_ROLE_PROJECTION_SCHEMA


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicate supplier key")
    return value


def _object(raw):
    if not raw or len(raw) > 65536:
        raise ValueError("Invalid supplier object size")
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if type(value) is not dict:
        raise ValueError("Invalid supplier object")
    return value


def _endpoint(value):
    if (type(value) is not dict or set(value) != set(FIELDS)
            or any(type(value[k]) is not str or not re.fullmatch(r"[0-9a-f]{64}", value[k])
                   for k in FIELDS)):
        raise ValueError("Invalid supplier endpoint")
    return tuple(value[k] for k in FIELDS)


def _relations(raw):
    table = _object(raw)
    if (set(table) != {"schema", "relations"} or table["schema"] != SCHEMA
            or type(table["relations"]) is not list or not table["relations"]):
        raise ValueError("Invalid supplier relation table")
    origins, successors = {}, {}
    for row in table["relations"]:
        if type(row) is not dict or set(row) != {"predecessor", "successor"}:
            raise ValueError("Invalid supplier relation")
        before, after = _endpoint(row["predecessor"]), _endpoint(row["successor"])
        if before[0] in origins or successors.setdefault(after[0], after) != after:
            raise ValueError("Ambiguous supplier relation")
        origins[before[0]] = before, after[1:]
    if origins.keys() & successors.keys():
        raise ValueError("Ambiguous supplier relation")
    return table, origins


def _pair_hashes(pair):
    policy, manifest = pair
    _object(policy)
    hashes = tuple(hashlib.sha256(raw).hexdigest() for raw in pair)
    value = _object(manifest)
    if (set(value) != {"schemaVersion", "packRevision", "policySha256", "roles"}
            or type(value["schemaVersion"]) is not int or value["schemaVersion"] not in (1, 2)
            or type(value["packRevision"]) is not str or not value["packRevision"]
            or type(value["roles"]) is not dict or value["policySha256"] != hashes[0]):
        raise ValueError("Invalid companion policy binding")
    return hashes


def derive(candidate, admitted, stock_manifest, packaged, historical):
    """Derive only destination tree hashes from an unchanged admission map."""
    table, origins = _relations(candidate)
    _, admitted_origins = _relations(admitted)
    if origins != admitted_origins:
        raise ValueError("Supplier origin or destination role-pair decision changed")
    package_hashes = _pair_hashes(packaged)
    approved_pairs = {after for _, after in origins.values()}
    if package_hashes not in approved_pairs:
        raise ValueError("Package companion pair is not admitted")
    available = {package_hashes, *(_pair_hashes(pair) for pair in historical)}
    if available != approved_pairs:
        raise ValueError("Expected exactly the admitted destination companion pairs")
    if any(after != package_hashes and after != before[1:]
           for before, after in origins.values()):
        raise ValueError("A retained cohort cannot change its companion pair")
    members = dict(stock_manifest)
    if len(members) != len(stock_manifest) or not all(
            isinstance(members.get(name), str) and re.fullmatch(r"[0-9a-f]{64}", members[name])
            for name in COMPANIONS):
        raise ValueError("Missing or ambiguous stock companion members")
    endpoints = {}
    for after in approved_pairs:
        replacements = dict(zip(COMPANIONS, after))
        manifest = tuple((path, replacements.get(path, value)) for path, value in stock_manifest)
        endpoints[after] = installer._tree_manifest_sha256(manifest)
    if origins.keys() & endpoints.values() or len(set(endpoints.values())) != len(endpoints):
        raise ValueError("Ambiguous derived supplier endpoints")
    changed = False
    for row in table["relations"]:
        target = row["successor"]
        expected = endpoints[_endpoint(target)[1:]]
        if target["treeSha256"] != expected:
            target["treeSha256"] = expected
            changed = True
    output = (json.dumps(table, indent=2) + "\n").encode("utf-8") if changed else candidate
    _relations(output)
    return output


def _committed(root, revision, paths):
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision):
        raise ValueError("An exact reviewed Git commit ID is required")
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1")
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], env=env)
    if git("cat-file", "-t", revision).strip() != b"commit":
        raise ValueError("Expected a committed source object")
    return tuple(git("show", revision + ":" + path.as_posix()) for path in paths)


def _scratch(root):
    scratch = root / ".scratch"
    scratch.mkdir(exist_ok=True)
    return bundle_source._ordinary_directory_path(scratch)


# Use the candidate's stage owner, not a living checkout's imports. The child
# can allocate only within the source-authoring scratch for this stage.
_STAGE_SOURCE = """
import json
from pathlib import Path
import shutil
import stat
import sys
import tempfile

source, scratch = map(Path, sys.argv[1:3])
target, retained_copy = sys.argv[3], sys.argv[4] == "yes"
tempfile.tempdir = str(scratch)
sys.path.insert(0, str(source))
from scripts.distribution import build as package_owner

if target not in package_owner.TARGETS:
    raise ValueError("Candidate does not support the requested bundle target")
ignore_app = package_owner._application_selection(source, target, retained_copy=retained_copy)
with tempfile.TemporaryDirectory(prefix="orche-selected-app-", dir=scratch) as prepared:
    app = Path(prepared) / "app"
    app.mkdir()
    # Use the candidate builder's application selection and copy functions.
    # The canonical stage must see the package's selected bytes, not the archive.
    for name in package_owner.APP_INPUTS:
        item = source / name
        if stat.S_ISDIR(item.lstat().st_mode):
            shutil.copytree(item, app / name, symlinks=True, ignore=ignore_app,
                            copy_function=package_owner._copy_leaf)
        else:
            package_owner._copy_leaf(item, app / name)
    sys.path[0] = str(app)
    from scripts import production_installer as owner
    if Path(owner.__file__).resolve() != (app / "scripts/production_installer.py").resolve():
        raise ValueError("Canonical stage owner did not come from the selected application")
    stage = owner._stage_canonical_lead_tree(
        app, app / "src.codex/skills/lead", scratch / "never-installed" / "scripts")
    try:
        if not stage.path.is_relative_to(scratch):
            raise ValueError("Canonical Lead stage escaped source-authoring scratch")
        print(json.dumps([stage.manifest, stage.digest]))
    finally:
        shutil.rmtree(stage.path)
"""


def _stage_manifest(source, scratch, target, retained_copy):
    result = subprocess.check_output(
        [sys.executable, "-I", "-B", "-S", "-c", _STAGE_SOURCE, str(source), str(scratch),
         target, "yes" if retained_copy else "no"],
        cwd=source,
    )
    observed, digest = json.loads(result)
    manifest = tuple(tuple(member) for member in observed)
    if installer._tree_manifest_sha256(manifest) != digest:
        raise ValueError("Candidate stage manifest identity differs from the authoring contract")
    return manifest

def refresh(root, candidate, base, historical_revisions, *, target, retained_copy):
    admitted, *prior_pair = _committed(root, base, (TABLE, *PACKAGE_PAIR))
    expected, *package_pair = _committed(root, candidate, (TABLE, *PACKAGE_PAIR))
    if package_pair != prior_pair:
        raise ValueError("Reviewed package companion pair changed")
    if _relations(expected)[1] != _relations(admitted)[1]:
        raise ValueError("Supplier origin or destination role-pair decision changed")
    historical = [_committed(root, revision, STOCK_PAIR) for revision in historical_revisions]
    with tempfile.TemporaryDirectory(prefix="orche-supplier-authoring-", dir=_scratch(root)) as temp:
        scratch = Path(temp)
        archive = scratch / "candidate.tar"
        source = scratch / "source"
        bundle_source.archive_committed_source(root, candidate, archive)
        with tarfile.open(archive, "r:") as admitted_archive:
            expected_paths = bundle_source._check_portable_archive_paths(
                admitted_archive, windows=target.startswith("windows-") or os.name == "nt",
                macos=target.startswith("macos-") or sys.platform == "darwin")
            admitted_archive.extractall(source, filter="data")
        if {path.relative_to(source).as_posix() for path in source.rglob("*")} != expected_paths:
            raise ValueError("Extracted candidate source paths differ from the archive")
        read = installer._InstallTransaction([], enabled=False)
        supplier = installer._bind_selected_lead_role_supplier(source, read)
        if supplier is None or supplier.record != expected or supplier.pair != tuple(package_pair):
            raise ValueError("Candidate archived supplier differs from committed bytes")
        manifest = _stage_manifest(source, scratch, target, retained_copy)
        output = derive(supplier.record, admitted, manifest, supplier.pair, historical)
        supplier.assert_current()
        return supplier.record, output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, help="Exact candidate source commit")
    parser.add_argument("--admitted-base", required=True, help="Exact already reviewed source commit")
    parser.add_argument("--historical-pair", action="append", default=[],
                        help="Exact previously reviewed stock-pair source commit; repeat if needed")
    parser.add_argument("--target", required=True, help="Exact bundle target (for example windows-x64)")
    parser.add_argument("--retained-copy", choices=("yes", "no"), required=True,
                        help="Whether the bundle includes the native retained-copy member")
    parser.add_argument("--output", metavar="NAME",
                        help="Create a separate artifact in checkout .scratch, without replacement")
    args = parser.parse_args(argv)
    try:
        if args.output is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", args.output):
            raise ValueError("Output must be a plain artifact name in checkout .scratch")
        _, output = refresh(ROOT, args.candidate, args.admitted_base, args.historical_pair,
                            target=args.target, retained_copy=args.retained_copy == "yes")
        if args.output is None:
            sys.stdout.buffer.write(output)
        else:
            with (_scratch(ROOT) / args.output).open("xb") as stream:
                stream.write(output)
        print(f"candidate={args.candidate} admitted-base={args.admitted_base} "
              f"target={args.target} retained-copy={args.retained_copy} "
              f"bytes={len(output)} sha256={hashlib.sha256(output).hexdigest()}", file=sys.stderr)
    except (OSError, ValueError, subprocess.CalledProcessError, installer._InstallFailure) as exc:
        parser.exit(1, f"Cannot author selected-Lead source table: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

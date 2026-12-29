"""Bind exact Windows release artifacts as data, not publisher or deployment authority.

The qualified release owner supplies the existing verified recipe and independently
observed MSI metadata. The receiver supplies the manifest pin and source/tag/target
from its independently authenticated release handoff, plus observations of the
actual artifacts. These helpers do not fetch, inspect MSI tables, authenticate a
release, qualify its payload or permit execution and installation.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import NamedTuple

from . import build, wix_data_recipe


SCHEMA = "orche.windows-release-artifacts.v1"
_MAX_MANIFEST_BYTES = 16384
_GUID = re.compile(r"\{[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}")


class MsiObservation(NamedTuple):
    """Metadata observed independently from the same exact compiled MSI bytes."""
    sha256: str
    size: int
    product_code: str
    package_code: str
    product_version: str
    architecture: str


def _sha256(value):
    if type(value) is not str:
        raise ValueError("Expected a lowercase SHA-256")
    build._require_payload_pin(value)


def _guid(value):
    if type(value) is not str or not _GUID.fullmatch(value):
        raise ValueError("Expected a Windows Installer GUID")
    return value.upper()


def _tag(value):
    # Exact short Git tag, not a URL, file name or user-supplied command.
    # The release owner, not this data parser, resolves the tag to its commit.
    if (type(value) is not str or not value or value.endswith(".")
            or ".." in value or "@{" in value
            or any(ord(c) <= 32 or ord(c) == 127 or c in "~^:?*[\\" for c in value)
            or any(not part or part.startswith(".") or part.endswith(".lock")
                   for part in value.split("/"))):
        raise ValueError("Expected an exact Git release tag")


def _artifact(row, name):
    if row["name"] != name or type(row["size"]) is not int or row["size"] <= 0:
        raise ValueError("Invalid release artifact identity")
    _sha256(row["sha256"])


def _msi_record(msi: MsiObservation, target):
    if type(msi) is not MsiObservation:
        raise ValueError("Expected independent MSI metadata")
    name = "orche-" + target + ".msi"
    row = dict(name=name, sha256=msi.sha256, size=msi.size,
               productCode=_guid(msi.product_code), packageCode=_guid(msi.package_code),
               productVersion=msi.product_version, architecture=msi.architecture)
    _artifact(row, name)
    wix_data_recipe._msi_version(msi.product_version)
    if type(msi.architecture) is not str or msi.architecture != wix_data_recipe.ARCHITECTURES[target]:
        raise ValueError("Observed MSI architecture differs from the selected recipe")
    return row


def _seal_record(raw, candidate_id, target, *, expected_sha256, expected_size=None):
    _sha256(expected_sha256)
    if (type(raw) is not bytes or not raw
            or (expected_size is not None and (type(expected_size) is not int or expected_size != len(raw)))
            or hashlib.sha256(raw).hexdigest() != expected_sha256):
        raise ValueError("Detached seal differs from its independent artifact pin")
    try:
        data = json.loads(raw)
        if (type(data) is not dict or set(data) != {"schema", "members"}
                or data["schema"] != "orche-bundle-payload-seal.v1"
                or type(data["members"]) is not dict or build._candidate_json(data) != raw):
            raise ValueError("Invalid complete detached seal metadata")
        wix_data_recipe._member_paths(data["members"])
        if data["members"].get("bundle.json", [None])[0] != "file":
            raise ValueError("Detached seal lacks its bundle manifest")
        build._require_sealed_candidate(raw, candidate_id)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
        raise ValueError("Detached seal does not identify the release candidate") from error
    return dict(name="orche-" + target + ".payload-seal.json",
                sha256=expected_sha256, size=len(raw))


def _validated_wire(record):
    if (type(record) is not dict or set(record) != {
            "schema", "sourceCommit", "tag", "candidateId", "target", "release", "detachedSeal", "msi"}
            or record["schema"] != SCHEMA
            or type(record["sourceCommit"]) is not str
            or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", record["sourceCommit"])
            or type(record["target"]) is not str or record["target"] not in wix_data_recipe.ARCHITECTURES
            or type(record["release"]) is not str or not record["release"].strip()):
        raise ValueError("Invalid Windows release manifest profile")
    _sha256(record["candidateId"])
    _tag(record["tag"])
    target = record["target"]
    seal, msi = record["detachedSeal"], record["msi"]
    if (type(seal) is not dict or set(seal) != {"name", "sha256", "size"}
            or type(msi) is not dict or set(msi) != {
                "name", "sha256", "size", "productCode", "packageCode", "productVersion", "architecture"}):
        raise ValueError("Invalid Windows release artifact rows")
    _artifact(seal, "orche-" + target + ".payload-seal.json")
    _artifact(msi, "orche-" + target + ".msi")
    wix_data_recipe._msi_version(msi["productVersion"])
    if (msi["architecture"] != wix_data_recipe.ARCHITECTURES[target]
            or msi["productCode"] != wix_data_recipe._guid(record["candidateId"], "product")
            or msi["packageCode"] != _guid(msi["packageCode"])):
        raise ValueError("MSI metadata does not identify the selected recipe")
    wire = build._candidate_json(record)
    if len(wire) > _MAX_MANIFEST_BYTES:
        raise ValueError("Release artifact manifest exceeds its size limit")
    return wire


def create_release_manifest(recipe: wix_data_recipe.WindowsInstallerRecipe, *,
                            tag: str, detached_seal: bytes, msi: MsiObservation) -> bytes:
    """Render one canonical manifest for a previously independently verified recipe."""
    if type(recipe) is not wix_data_recipe.WindowsInstallerRecipe:
        raise ValueError("Expected the qualified Windows recipe")
    if (type(recipe.target) is not str or recipe.target not in wix_data_recipe.ARCHITECTURES
            or recipe.architecture != wix_data_recipe.ARCHITECTURES[recipe.target]):
        raise ValueError("Invalid selected Windows recipe target")
    _sha256(recipe.candidate_id)
    seal = _seal_record(detached_seal, recipe.candidate_id, recipe.target,
                        expected_sha256=recipe.seal_sha256)
    observed = _msi_record(msi, recipe.target)
    if observed["productVersion"] != recipe.product_version:
        raise ValueError("Artifacts differ from the independently verified recipe")
    record = dict(schema=SCHEMA, sourceCommit=recipe.source_commit, tag=tag,
                  candidateId=recipe.candidate_id, target=recipe.target, release=recipe.release,
                  detachedSeal=seal, msi=observed)
    return _validated_wire(record)


def verify_release_manifest(raw: bytes, *, expected_sha256: str,
                            expected_source_commit: str, expected_tag: str, expected_target: str,
                            detached_seal: bytes, msi: MsiObservation) -> dict:
    """Check data correspondence to an independently authenticated manifest pin.

    The caller owns authentication of the manifest and its exact release context.
    The caller also owns independent observation/qualification of the actual MSI
    bytes and verification of the complete retained tree against the detached seal.
    A returned record contains no authority to install or execute.
    """
    _sha256(expected_sha256)
    if (type(raw) is not bytes or not 0 < len(raw) <= _MAX_MANIFEST_BYTES
            or hashlib.sha256(raw).hexdigest() != expected_sha256):
        raise ValueError("Release manifest does not match its independent pin")
    try:
        record = json.loads(raw)
        if _validated_wire(record) != raw:
            raise ValueError("Release artifact manifest is not canonical")
    except (ValueError, TypeError, KeyError, RecursionError) as error:
        raise ValueError("Invalid release artifact manifest") from error
    if (record["sourceCommit"], record["tag"], record["target"]) != (
            expected_source_commit, expected_tag, expected_target):
        raise ValueError("Release manifest does not match the selected source context")
    seal = record["detachedSeal"]
    _seal_record(detached_seal, record["candidateId"], record["target"],
                 expected_sha256=seal["sha256"], expected_size=seal["size"])
    if record["msi"] != _msi_record(msi, record["target"]):
        raise ValueError("Observed artifacts do not match the independently pinned manifest")
    return record

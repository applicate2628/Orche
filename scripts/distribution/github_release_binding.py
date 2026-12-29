"""Correlate a qualified official GitHub release-verifier observation with release data.

The caller owns the approved official verifier execution, successful receipt,
publisher/authority and independently verified tag-ref to peeled-source relation.
This module never invokes gh, acquires assets, verifies cryptographic signatures,
establishes that relation or grants permission to install. It consumes only the
verified statement projection from the existing official release verification.
"""
from __future__ import annotations

import json
import re
from typing import NamedTuple

from . import release_manifest, wix_data_recipe


class ExpectedRelease(NamedTuple):
    """Independently selected release, including the qualified tag/source pair."""
    repository: str
    tag: str
    tag_ref_oid: str
    source_commit: str
    candidate_id: str
    target: str
    manifest_sha256: str


class OfficialReleaseResult(NamedTuple):
    """Actual settled official release-verify receipt from the qualified caller."""
    operation: str
    repository: str
    tag: str
    returncode: int
    stdout: bytes


def _repository(value):
    if (type(value) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+", value)
            or value.split("/")[1] in (".", "..")):
        raise ValueError("Expected an exact GitHub repository name")
    return value.lower()


def _oid(value):
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", value):
        raise ValueError("Expected an independently selected Git object ID")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate field in official verification output")
        result[key] = value
    return result


def _statement(result, expected):
    # Both release commands emit one result object, not the generic attestation
    # command's result array. Use the verified projection, not raw bundle claims.
    if (type(result) is not OfficialReleaseResult or type(result.operation) is not str
            or result.operation != "release verify"
            or type(result.returncode) is not int or result.returncode != 0
            or _repository(result.repository) != _repository(expected.repository)
            or type(result.tag) is not str or result.tag != expected.tag
            or type(result.stdout) is not bytes or not result.stdout):
        raise ValueError("Expected the settled official release verification for the selected request")
    try:
        data = json.loads(result.stdout, object_pairs_hook=_unique_object)
        if (type(data) is not dict or type(data.get("attestation")) is not dict
                or type(data.get("verificationResult")) is not dict):
            raise ValueError("Missing official verified projection")
        statement = data["verificationResult"]["statement"]
        if (type(statement) is not dict or statement.get("_type") != "https://in-toto.io/Statement/v1"
                or statement.get("predicateType") not in {
                    "https://in-toto.io/attestation/release/v0.1", "https://in-toto.io/attestation/release/v0.2"}
                or type(statement.get("predicate")) is not dict
                or type(statement.get("subject")) is not list
                or any(type(row) is not dict or type(row.get("digest")) is not dict
                       for row in statement["subject"])):
            raise ValueError("Invalid verified release statement")
    except (ValueError, TypeError, KeyError, RecursionError) as error:
        raise ValueError("Invalid official release verification output") from error
    return statement


def _require_subject(subjects, field, name, algorithm, pin):
    matches = [row for row in subjects if row.get(field) == name]
    if len(matches) != 1 or matches[0]["digest"].get(algorithm) != pin:
        raise ValueError("Missing, duplicate or mismatched selected release subject")


def bind_release_verification(result: OfficialReleaseResult, expected: ExpectedRelease, *,
                              manifest: bytes, detached_seal: bytes,
                              msi: release_manifest.MsiObservation) -> dict:
    """Bind verified release evidence to exact independently selected artifacts.

    This is data correspondence only. In particular a tag ref can name an
    annotated tag object rather than the commit; the caller must independently
    qualify the exact tag/source relation before supplying both IDs.
    """
    if type(expected) is not ExpectedRelease:
        raise ValueError("Expected independently qualified release identity")
    _repository(expected.repository)
    release_manifest._tag(expected.tag)
    _oid(expected.tag_ref_oid)
    _oid(expected.source_commit)
    if len(expected.tag_ref_oid) != len(expected.source_commit):
        raise ValueError("Tag and source use different Git object formats")
    release_manifest._sha256(expected.candidate_id)
    release_manifest._sha256(expected.manifest_sha256)
    if type(expected.target) is not str or expected.target not in wix_data_recipe.ARCHITECTURES:
        raise ValueError("Expected the independently selected Windows target")
    statement = _statement(result, expected)
    predicate = statement["predicate"]
    if (_repository(predicate.get("repository")) != _repository(expected.repository)
            or predicate.get("tag") != expected.tag
            or type(predicate.get("purl")) is not str or not predicate["purl"]):
        raise ValueError("Verified release does not identify the selected repository/tag")
    subjects = statement["subject"]
    algorithm = "sha1" if len(expected.tag_ref_oid) == 40 else "sha256"
    # Match the signed release URI to its independent ref pin. Do not infer the
    # peeled source commit from the URI, tag string or manifest.
    _require_subject(subjects, "uri", predicate["purl"], algorithm, expected.tag_ref_oid)
    # A release verify-asset success alone matches a digest, not the asset name.
    manifest_name = "orche-" + expected.target + ".release-manifest.json"
    _require_subject(subjects, "name", manifest_name, "sha256", expected.manifest_sha256)
    record = release_manifest.verify_release_manifest(
        manifest, expected_sha256=expected.manifest_sha256,
        expected_source_commit=expected.source_commit, expected_tag=expected.tag,
        expected_target=expected.target, detached_seal=detached_seal, msi=msi)
    if record["candidateId"] != expected.candidate_id:
        raise ValueError("Release candidate differs from independent selection")
    for row in (record["detachedSeal"], record["msi"]):
        _require_subject(subjects, "name", row["name"], "sha256", row["sha256"])
    return record

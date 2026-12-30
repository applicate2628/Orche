"""Declarative Windows Installer source for sealed, inert Orche data.

This authoring helper neither builds an MSI nor authenticates a publisher,
acquires a destination, grants deployment rights, installs or activates.
"""
from __future__ import annotations

import hashlib
import json
import ntpath
from pathlib import Path
import re
from typing import NamedTuple
import uuid
import xml.etree.ElementTree as ET

from . import build


WIX_NAMESPACE = "http://wixtoolset.org/schemas/v4/wxs"
ARCHITECTURES = {"windows-x64": "x64", "windows-arm64": "arm64"}


class WindowsInstallerRecipe(NamedTuple):
    candidate_id: str
    seal_sha256: str
    source_commit: str
    target: str
    release: str
    product_version: str
    architecture: str
    wxs: bytes


def _msi_version(value: str) -> None:
    # ProductVersion is a three-part Windows Installer value, not a release label.
    if (type(value) is not str or not re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,5}", value)
            or any(int(part) > limit for part, limit in zip(value.split("."), (255, 255, 65535)))):
        raise ValueError("Expected the independently selected three-part MSI product version")


def _member_paths(members):
    """An exact ordinary Windows inventory, not WiX wildcard harvesting."""
    paths, aliases = {}, set()
    for ref, row in members.items():
        if type(ref) is not str or type(row) is not list:
            raise ValueError("Invalid sealed member")
        parts = tuple(ref.split("/"))
        for name in parts:
            if (not name or name in (".", "..") or ntpath.isreserved(name)
                    or name.endswith((" ", ".")) or "$(" in name or "!(" in name
                    or any(c in '<>:"\\|?*' or ord(c) < 32
                           or 0xD800 <= ord(c) <= 0xDFFF or ord(c) in (0xFFFE, 0xFFFF) for c in name)
                    or len(name.encode("utf-16-le")) // 2 > 255):
                raise ValueError("A sealed member is not an exact ordinary MSI path")
        folded = tuple(part.casefold() for part in parts)
        if folded in aliases:
            raise ValueError("Sealed members alias on Windows")
        aliases.add(folded)
        if (row != ["directory"] and (len(row) != 3 or row[0] != "file"
                or type(row[1]) is not str or not re.fullmatch(r"[0-9a-f]{64}", row[1])
                or type(row[2]) is not bool)):
            raise ValueError("Only sealed ordinary files and directories enter MSI authoring")
        paths[ref] = parts

    for parts in paths.values():
        if any(members.get("/".join(parts[:index])) != ["directory"]
               for index in range(1, len(parts))):
            raise ValueError("A sealed member lacks its exact ordinary parent")
    return paths


def _member_key(ref):
    """Exact sealed relative-path identity shared by authored and compiled data."""
    return hashlib.sha256(ref.encode("utf-8")).hexdigest()


def _guid(identity, purpose):
    return "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, "urn:orche:msi-data:" + identity + ":" + purpose)).upper() + "}"


def _xml(identity, product_version, members) -> bytes:
    paths = _member_paths(members)
    root = ET.Element("Wix", xmlns=WIX_NAMESPACE)
    # WiX v5+ explicitly disables automatic major upgrades. Different CID
    # products never share component GUIDs or their retained target directory.
    # ProductName is a display label, limited to 63 characters by MSI (ICE16).
    # Exact identity remains in ProductCode, component GUIDs and the target leaf.
    package = ET.SubElement(root, "Package", Name="Orche data " + identity[:16], Manufacturer="Orche",
                            Version=product_version, Scope="perMachine", UpgradeStrategy="none",
                            ProductCode=_guid(identity, "product"), Compressed="yes", ShortNames="no")
    ET.SubElement(package, "MediaTemplate", EmbedCab="yes")
    standard = ET.SubElement(package, "StandardDirectory", Id="ProgramFiles64Folder")
    product = ET.SubElement(standard, "Directory", Id="dir_orche", Name="Orche")
    releases = ET.SubElement(product, "Directory", Id="dir_releases", Name="releases")
    leaf = ET.SubElement(releases, "Directory", Id="dir_candidate", Name=identity)
    feature = ET.SubElement(package, "Feature", Id="RetainedData", Level="1")
    directories = {(): leaf}
    parents = {parts[:-1] for parts in paths.values()}

    def component(parent, ref):
        key = _member_key(ref)
        component_id = "c_" + key
        row = ET.SubElement(parent, "Component", Id=component_id,
                            Guid=_guid(identity, "component:" + ref), Bitness="always64")
        ET.SubElement(feature, "ComponentRef", Id=component_id)
        return row, key

    for ref, parts in sorted(paths.items(), key=lambda pair: pair[1]):
        parent = directories[parts[:-1]]
        if members[ref] == ["directory"]:
            directory = ET.SubElement(parent, "Directory",
                Id="d_" + _member_key(ref), Name=parts[-1])
            directories[parts] = directory
            if parts not in parents:
                # Empty sealed directories are real data members too.
                row, _ = component(directory, ref)
                row.set("KeyPath", "yes")
                ET.SubElement(row, "CreateFolder")
        else:
            row, key = component(parent, ref)
            # Named *build-time* bind path; not an MSI property. No harvesting
            # or runtime directory override is accepted by this authoring API.
            ET.SubElement(row, "File", Id="f_" + key, Name=parts[-1], KeyPath="yes",
                          Vital="yes", Source="!(bindpath.OrchePayload)" + "\\".join(parts))
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def create_recipe(store: Path, candidate_id: str, seal_sha256: str, *,
                  source_commit: str, target: str, release: str,
                  product_version: str) -> WindowsInstallerRecipe:
    """Render deterministic WiX source from the exact controlled prepared candidate.

    The release owner independently supplies the source/profile/CID/seal pins
    and MSI version. The store must be settled and owner-controlled.
    No running tool, MSI artifact, target mutation or authority is implied.
    """
    build._require_payload_pin(candidate_id)
    build._require_payload_pin(seal_sha256)
    _msi_version(product_version)
    if (type(source_commit) is not str or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", source_commit)
            or type(target) is not str or target not in ARCHITECTURES
            or type(release) is not str or not release.strip()):
        raise ValueError("Expected an exact selected Windows release profile")
    record = build.candidate_status(store, candidate_id)
    if record.get("status") != "prepared" or record.get("sealSha256") != seal_sha256:
        raise ValueError("Prepared candidate does not match the independent seal pin")
    inputs = record["inputs"]
    if (inputs.get("schema") != "orche-candidate-inputs.v2"
            or (inputs.get("sourceCommit"), inputs.get("target"), inputs.get("release"))
               != (source_commit, target, release)):
        raise ValueError("Prepared candidate does not match the independent source profile")
    prepared = store.absolute() / candidate_id / "prepared"
    # candidate_status already verifies the original complete payload with the
    # canonical owner; rebind the detached bytes to the independent pin.
    raw = (prepared / "payload-seal.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != seal_sha256:
        raise ValueError("Detached seal changed after preparation verification")
    seal = json.loads(raw)
    build._require_sealed_candidate(raw, candidate_id)
    launcher = build._launcher_module()
    manifest = launcher._manifest(prepared / "bundle", retain_only=True)
    if (manifest["target"], manifest["release"], manifest["runtimeEvidenceSha256"]) != (
            target, release, inputs.get("runtimeEvidenceSha256")):
        raise ValueError("Sealed bundle manifest differs from the selected candidate profile")
    return WindowsInstallerRecipe(candidate_id, seal_sha256, source_commit, target, release,
                                  product_version, ARCHITECTURES[target],
                                  _xml(candidate_id, product_version, seal["members"]))

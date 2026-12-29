"""Synthetic release data only; nothing is installed, launched or authenticated."""
import hashlib
import json
import unittest

from scripts.distribution import build, wix_data_recipe


class TestReleaseManifest(unittest.TestCase):
    def setUp(self):
        from scripts.distribution import release_manifest
        self.owner = release_manifest
        self.cid = "a" * 64
        self.commit = "1" * 40
        self.tag = "release/v2.1.7"
        self.seal = build._candidate_json({
            "schema": "orche-bundle-payload-seal.v1",
            "members": {
                build.CANDIDATE_INPUTS: ["file", self.cid, False],
                "bundle.json": ["file", "b" * 64, False],
            },
        })
        self.recipe = wix_data_recipe.WindowsInstallerRecipe(
            self.cid, self.digest(self.seal), self.commit, "windows-x64",
            "development", "2.1.7", "x64", b"synthetic recipe")
        self.msi = self.owner.MsiObservation(
            "c" * 64, 999, wix_data_recipe._guid(self.cid, "product"),
            "{12345678-9012-3456-7890-123456789ABC}", "2.1.7", "x64")

    @staticmethod
    def digest(raw):
        return hashlib.sha256(raw).hexdigest()

    def produce(self, **changes):
        arguments = dict(tag=self.tag, detached_seal=self.seal, msi=self.msi)
        arguments.update(changes)
        return self.owner.create_release_manifest(self.recipe, **arguments)

    def verify(self, raw, **changes):
        arguments = dict(expected_sha256=self.digest(raw), expected_source_commit=self.commit,
                         expected_tag=self.tag, expected_target=self.recipe.target,
                         detached_seal=self.seal, msi=self.msi)
        arguments.update(changes)
        return self.owner.verify_release_manifest(raw, **arguments)

    def test_exact_record_and_canonical_wire(self):
        expected = {
            "schema": "orche.windows-release-artifacts.v1",
            "sourceCommit": self.commit, "tag": self.tag,
            "candidateId": self.cid, "target": "windows-x64",
            "release": "development",
            "detachedSeal": {"name": "orche-windows-x64.payload-seal.json",
                             "sha256": self.digest(self.seal), "size": len(self.seal)},
            "msi": {"name": "orche-windows-x64.msi",
                    "sha256": self.msi.sha256, "size": self.msi.size,
                    "productCode": self.msi.product_code, "packageCode": self.msi.package_code,
                    "productVersion": "2.1.7", "architecture": "x64"},
        }
        wire = self.produce()
        self.assertEqual(wire, build._candidate_json(expected))
        self.assertEqual(wire, self.produce())
        self.assertEqual(self.verify(wire), expected)

    def test_producer_binds_exact_detached_seal(self):
        changed = self.seal.replace(b"b", b"d", 1)
        self.assertEqual(len(changed), len(self.seal))
        with self.assertRaises(ValueError):
            self.produce(detached_seal=changed)
        wrong_candidate_seal = self.seal.replace(self.cid.encode(), b"d" * 64)
        recipe = self.recipe._replace(seal_sha256=self.digest(wrong_candidate_seal))
        with self.assertRaises(ValueError):
            self.owner.create_release_manifest(recipe, tag=self.tag,
                detached_seal=wrong_candidate_seal, msi=self.msi)

    def test_detached_seal_pin_precedes_decode(self):
        from unittest.mock import patch
        wire = self.produce()
        record = json.loads(wire)
        wrong_size = build._candidate_json(dict(record, detachedSeal=dict(
            record["detachedSeal"], size=len(self.seal) + 1)))
        changed = self.seal.replace(b"b", b"d", 1)
        original_loads = json.loads
        cases = [
            ("producer digest", changed, lambda: self.produce(detached_seal=changed)),
            ("receiver digest", changed, lambda: self.verify(wire, detached_seal=changed)),
            ("receiver size", self.seal, lambda: self.verify(wrong_size)),
        ]
        for name, unqualified, action in cases:
            def decode(raw, *args, **kwargs):
                self.assertNotEqual(raw, unqualified, "unqualified seal was decoded")
                return original_loads(raw, *args, **kwargs)
            with self.subTest(case=name), patch.object(self.owner.json, "loads", decode):
                with self.assertRaises(ValueError):
                    action()

    def test_reject_mismatched_observed_msi(self):
        bad = {
            "product_code": "{33333333-3333-3333-3333-333333333333}",
            "package_code": "not-a-guid", "product_version": "2.2.0",
            "architecture": "arm64", "size": True, "sha256": "C" * 64,
        }
        for key, value in bad.items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.produce(msi=self.msi._replace(**{key: value}))
        with self.assertRaises(ValueError):
            self.produce(msi=self.msi._replace(size=0))

    def test_msi_observation_has_exact_type_and_guid_identity(self):
        with self.assertRaises(ValueError):
            self.produce(msi=None)
        with self.assertRaises(ValueError):
            self.verify(self.produce(), msi=None)
        equivalent = self.msi._replace(product_code=self.msi.product_code.lower(),
                                       package_code=self.msi.package_code.lower())
        self.assertEqual(self.produce(msi=equivalent), self.produce())

    def test_source_only_data_owner_not_stock_runtime(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        dist = root / "scripts/distribution"
        names = ["build.py", "launch.py", "README.md", "notices",
                 "wix_data_recipe.py", "release_manifest.py"]
        selection = build._application_selection(root, "windows-x64")
        self.assertEqual(selection(dist, names), {"wix_data_recipe.py", "release_manifest.py"})

    def test_exact_release_context_and_authenticated_manifest_pin(self):
        wire = self.produce()
        for changes in ({"expected_source_commit": "3" * 40},
                        {"expected_tag": "release/v2.1.8"},
                        {"expected_target": "windows-arm64"},
                        {"expected_sha256": "0" * 64}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.verify(wire, **changes)

    def test_actual_observations_must_match_manifest(self):
        wire = self.produce()
        for changed in (self.msi._replace(size=1000), self.msi._replace(sha256="d" * 64),
                        self.msi._replace(package_code="{22222222-2222-2222-2222-222222222222}")):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.verify(wire, msi=changed)
        with self.assertRaises(ValueError):
            self.verify(wire, detached_seal=self.seal + b" ")

    def test_verify_requires_exact_observation_size_type(self):
        wire = self.produce()
        with self.assertRaises(ValueError):
            self.verify(wire, msi=self.msi._replace(size=999.0))
        one = self.msi._replace(size=1)
        wire = self.produce(msi=one)
        with self.assertRaises(ValueError):
            self.verify(wire, msi=one._replace(size=True))

    def test_observation_version_and_architecture_are_exact_values(self):
        class Text(str):
            pass
        wire = self.produce()
        for observed in (self.msi._replace(product_version=Text("2.1.7")),
                         self.msi._replace(architecture=Text("x64"))):
            with self.subTest(observed=observed), self.assertRaises(ValueError):
                self.verify(wire, msi=observed)

    def test_malformed_seal_metadata_is_not_a_release_artifact(self):
        data = json.loads(self.seal)
        wire = self.produce()
        manifest = json.loads(wire)
        malformed = [
            json.dumps(data, indent=2).encode(),
            b'{"schema":"orche-bundle-payload-seal.v1",' + self.seal[1:],
            build._candidate_json(dict(data, members={
                build.CANDIDATE_INPUTS: ["file", self.cid],
                "bundle.json": ["file", "b" * 64, False]})),
            build._candidate_json(dict(data, members={
                build.CANDIDATE_INPUTS: ["file", self.cid, False]})),
            build._candidate_json(dict(data, members={
                build.CANDIDATE_INPUTS: ["file", self.cid, False],
                "bundle.json": ["directory"]})),
            build._candidate_json(dict(data, members={
                **data["members"], "Missing/entry": ["file", "b" * 64, False]})),
        ]
        for raw in malformed:
            with self.subTest(raw=raw[:80]):
                recipe = self.recipe._replace(seal_sha256=self.digest(raw))
                with self.assertRaises(ValueError):
                    self.owner.create_release_manifest(recipe, tag=self.tag, detached_seal=raw, msi=self.msi)
                changed = build._candidate_json(dict(manifest, detachedSeal=dict(
                    manifest["detachedSeal"], sha256=self.digest(raw), size=len(raw))))
                with self.assertRaises(ValueError):
                    self.verify(changed, detached_seal=raw)

    def test_actual_builder_canonical_seal_roundtrip(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            bundle = Path(directory)
            inputs = build._candidate_json({"sourceCommit": self.commit, "target": self.recipe.target,
                                            "release": self.recipe.release})
            cid = self.digest(inputs)
            (bundle / build.CANDIDATE_INPUTS).write_bytes(inputs)
            (bundle / "bundle.json").write_bytes(b'{"schemaVersion":3}\n')
            (bundle / "empty").mkdir()
            (bundle / "caf\u00e9.txt").write_bytes(b"ordinary file")
            seal = build.payload_seal(bundle)
            self.assertEqual(seal, build._candidate_json(json.loads(seal)))
            recipe = self.recipe._replace(candidate_id=cid, seal_sha256=self.digest(seal))
            observed = self.msi._replace(product_code=wix_data_recipe._guid(cid, "product"))
            wire = self.owner.create_release_manifest(recipe, tag=self.tag,
                detached_seal=seal, msi=observed)
            self.assertEqual(self.verify(wire, detached_seal=seal, msi=observed)["candidateId"], cid)

    def test_reject_noncanonical_or_extra_wire_fields(self):
        wire = self.produce()
        record = json.loads(wire)
        invalid = [
            json.dumps(record, indent=2).encode(),
            b'{"schema":"orche.windows-release-artifacts.v1",' + wire[1:],
            build._candidate_json(dict(record, publicationAuthority=True)),
            build._candidate_json(dict(record, tag="https://example.invalid")),
            build._candidate_json(dict(record, sourceCommit="1" * 41)),
            build._candidate_json(dict(record, msi=dict(record["msi"], size=True))),
            build._candidate_json(dict(record, msi=dict(record["msi"], name="../foreign.msi"))),
            build._candidate_json(dict(record, detachedSeal=dict(record["detachedSeal"], size=0))),
        ]
        for bad in invalid:
            with self.subTest(bad=bad[:50]), self.assertRaises(ValueError):
                self.verify(bad)

    def test_tag_is_a_tag_not_an_address_or_invalid_ref(self):
        for tag in ("", "https://example.invalid", "x/../y", "x//y", "x/@{y", "x.lock/y",
                    "x y", "/x", "x/", "x.", ".x", "x\\y"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                self.produce(tag=tag)
        self.assertEqual(json.loads(self.produce(tag="preview/next"))["tag"], "preview/next")

    def test_distinct_target_and_product_identity(self):
        arm_cid = "d" * 64
        arm_seal = self.seal.replace(self.cid.encode(), arm_cid.encode())
        recipe = self.recipe._replace(candidate_id=arm_cid, seal_sha256=self.digest(arm_seal),
                                      target="windows-arm64", architecture="arm64")
        arm = self.msi._replace(architecture="arm64",
                                product_code=wix_data_recipe._guid(arm_cid, "product"))
        wire = self.owner.create_release_manifest(recipe, tag=self.tag,
            detached_seal=arm_seal, msi=arm)
        result = self.verify(wire, expected_target="windows-arm64", detached_seal=arm_seal, msi=arm)
        self.assertEqual(result["msi"]["name"], "orche-windows-arm64.msi")
        self.assertEqual(result["target"], "windows-arm64")


if __name__ == "__main__":
    unittest.main()

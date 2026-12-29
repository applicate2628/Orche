"""Synthetic official receipt data, never a real GitHub verification or grant."""
import copy
import hashlib
import json
import unittest

from scripts.distribution import build, release_manifest, wix_data_recipe


class TestGitHubReleaseBinding(unittest.TestCase):
    def setUp(self):
        from scripts.distribution import github_release_binding
        self.owner = github_release_binding
        self.commit = "1" * 40
        self.ref = "2" * 40  # Annotated tag ref is deliberately distinct.
        self.cid = "a" * 64
        self.tag = "v2.1.7"
        self.repo = "owner/Orche"
        self.target = "windows-x64"
        self.seal = build._candidate_json({"schema": "orche-bundle-payload-seal.v1",
            "members": {build.CANDIDATE_INPUTS: ["file", self.cid, False],
                        "bundle.json": ["file", "b" * 64, False]}})
        self.msi = release_manifest.MsiObservation("c" * 64, 100,
            wix_data_recipe._guid(self.cid, "product"),
            "{12345678-9012-3456-7890-123456789ABC}", "2.1.7", "x64")
        recipe = wix_data_recipe.WindowsInstallerRecipe(self.cid, self.digest(self.seal),
            self.commit, self.target, "development", "2.1.7", "x64", b"synthetic recipe")
        self.manifest = release_manifest.create_release_manifest(
            recipe, tag=self.tag, detached_seal=self.seal, msi=self.msi)
        self.record = json.loads(self.manifest)
        self.expected = self.owner.ExpectedRelease(self.repo, self.tag, self.ref, self.commit,
            self.cid, self.target, self.digest(self.manifest))
        purl = "pkg:github/owner/orche@v2.1.7"
        # Shape matches cli/cli official release fixture and verified statement
        # projection; values here are illustrative, not cryptographic evidence.
        self.data = {"attestation": {"fixtureOnly": True},
            "verificationResult": {"statement": {
                "_type": "https://in-toto.io/Statement/v1",
                "predicateType": "https://in-toto.io/attestation/release/v0.1",
                "predicate": {"repository": self.repo, "tag": self.tag, "purl": purl},
                "subject": [
                    {"uri": purl, "digest": {"sha1": self.ref}},
                    {"name": "orche-windows-x64.release-manifest.json",
                     "digest": {"sha256": self.expected.manifest_sha256}},
                    {"name": self.record["detachedSeal"]["name"],
                     "digest": {"sha256": self.record["detachedSeal"]["sha256"]}},
                    {"name": self.record["msi"]["name"],
                     "digest": {"sha256": self.record["msi"]["sha256"]}},
                    {"name": "other-target.zip", "digest": {"sha256": "f" * 64}},
                ]}}}

    @staticmethod
    def digest(raw):
        return hashlib.sha256(raw).hexdigest()

    def observed(self, data=None, **changes):
        if data is None:
            data = self.data
        result = dict(operation="release verify", repository=self.repo, tag=self.tag,
                      returncode=0, stdout=json.dumps(data).encode("utf-8"))
        result.update(changes)
        return self.owner.OfficialReleaseResult(**result)

    def bind(self, result=None, expected=None, **changes):
        args = dict(manifest=self.manifest, detached_seal=self.seal, msi=self.msi)
        args.update(changes)
        return self.owner.bind_release_verification(
            self.observed() if result is None else result,
            self.expected if expected is None else expected, **args)

    def test_exact_annotated_ref_and_source_distinct(self):
        self.assertNotEqual(self.expected.tag_ref_oid, self.expected.source_commit)
        self.assertEqual(self.bind(), self.record)
        data = copy.deepcopy(self.data)
        data["verificationResult"]["statement"]["predicateType"] = (
            "https://in-toto.io/attestation/release/v0.2")
        self.assertEqual(self.bind(self.observed(data)), self.record)
        # A lightweight tag may point directly to the source commit.
        data["verificationResult"]["statement"]["subject"][0]["digest"]["sha1"] = self.commit
        self.assertEqual(self.bind(self.observed(data),
            self.expected._replace(tag_ref_oid=self.commit)), self.record)

    def test_sha256_ref_and_source_format(self):
        commit, ref = "1" * 64, "2" * 64
        recipe = wix_data_recipe.WindowsInstallerRecipe(self.cid, self.digest(self.seal),
            commit, self.target, "development", "2.1.7", "x64", b"synthetic recipe")
        manifest = release_manifest.create_release_manifest(
            recipe, tag=self.tag, detached_seal=self.seal, msi=self.msi)
        expected = self.expected._replace(source_commit=commit, tag_ref_oid=ref,
                                          manifest_sha256=self.digest(manifest))
        data = copy.deepcopy(self.data)
        subjects = data["verificationResult"]["statement"]["subject"]
        subjects[0]["digest"] = {"sha256": ref}
        subjects[1]["digest"]["sha256"] = expected.manifest_sha256
        self.assertEqual(self.bind(self.observed(data), expected, manifest=manifest),
                         json.loads(manifest))

    def test_exact_independent_context_and_candidate(self):
        for field, value in (("repository", "other/Orche"), ("tag", "release/other"),
                             ("tag_ref_oid", "3" * 40), ("source_commit", "4" * 40),
                             ("candidate_id", "d" * 64), ("manifest_sha256", "e" * 64),
                             ("target", "windows-arm64")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.bind(expected=self.expected._replace(**{field: value}))

    def test_requires_settled_official_release_result_not_other_formats(self):
        changes = [
            {"operation": "release verify-asset"}, {"returncode": 1}, {"returncode": False},
            {"repository": "other/Orche"}, {"tag": "other"}, {"stdout": b""},
            {"stdout": b"[]"}, {"stdout": b'{"attestation":{}}'},
            {"stdout": b'{"attestation":{},"verificationResult":null}'},
        ]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.bind(self.observed(**change))

    def test_signed_repository_tag_and_ref_are_independent_checks(self):
        for field, value in (("repository", "other/Orche"), ("tag", "v9"), ("purl", "other")):
            data = copy.deepcopy(self.data)
            data["verificationResult"]["statement"]["predicate"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.bind(self.observed(data))
        data = copy.deepcopy(self.data)
        subjects = data["verificationResult"]["statement"]["subject"]
        subjects.append(copy.deepcopy(subjects[0]))
        with self.assertRaises(ValueError):
            self.bind(self.observed(data))
        data = copy.deepcopy(self.data)
        data["verificationResult"]["statement"]["predicateType"] = "not-a-release"
        with self.assertRaises(ValueError):
            self.bind(self.observed(data))

    def test_exact_named_assets_not_digest_membership_only(self):
        for index in (1, 2, 3):
            # A different name with the same digest cannot stand for the asset.
            for change in ("rename", "hash", "missing", "duplicate"):
                data = copy.deepcopy(self.data)
                subjects = data["verificationResult"]["statement"]["subject"]
                if change == "rename":
                    subjects[index]["name"] = "other-name"
                elif change == "hash":
                    subjects[index]["digest"]["sha256"] = "0" * 64
                elif change == "missing":
                    subjects.pop(index)
                else:
                    subjects.append(copy.deepcopy(subjects[index]))
                with self.subTest(asset=index, change=change), self.assertRaises(ValueError):
                    self.bind(self.observed(data))

    def test_duplicate_json_key_or_raw_bundle_is_not_verified_projection(self):
        wire = json.dumps(self.data).encode()
        duplicate = b'{"attestation":{},' + wire[1:]
        with self.assertRaises(ValueError):
            self.bind(self.observed(stdout=duplicate))
        data = {"attestation": self.data["verificationResult"], "verificationResult": {}}
        with self.assertRaises(ValueError):
            self.bind(self.observed(data))

    def test_local_artifacts_still_checked_by_existing_manifest_owner(self):
        for changes in ({"manifest": self.manifest + b" "},
                        {"detached_seal": self.seal + b" "},
                        {"msi": self.msi._replace(sha256="d" * 64)},
                        {"msi": self.msi._replace(size=True)}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.bind(**changes)

    def test_github_data_binding_remains_source_only(self):
        self.assertNotIn("github_release_binding.py", build.ACTIVE_DISTRIBUTION_FILES)


if __name__ == "__main__":
    unittest.main()

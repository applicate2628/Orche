"""Selected POSIX Lead preserves admitted modes before publishing its whole tree."""
from contextlib import contextmanager
import hashlib
import importlib.util
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / "scripts/production_installer.py"
spec = importlib.util.spec_from_file_location("selected_lead_posix_modes_impl", ORIGINAL)
assert spec is not None and spec.loader is not None
impl = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = impl
sys.path.insert(0, str(ORIGINAL.parent))
try:
    spec.loader.exec_module(impl)
finally:
    sys.path.pop(0)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def modes(root):
    return {node.relative_to(root): stat.S_IMODE(node.lstat().st_mode)
            for node in (root, *root.rglob("*"))}


@contextmanager
def selected_fixture():
    with TemporaryDirectory(prefix="selected-lead-posix-") as tmp:
        home = Path(tmp) / "home"
        provider = home / ".codex"
        provider.mkdir(parents=True)
        skills = home / ".agents/skills"
        skills.mkdir(parents=True)
        lead = skills / "lead"
        stage = impl._stage_canonical_lead_tree(ROOT, ROOT / "src.codex/skills/lead", lead / "scripts")
        os.rename(stage.path, lead)
        changed = lead / "SKILL.md"
        exact_next = changed.read_bytes()
        changed.write_bytes(exact_next + b"\nSynthetic earlier owned Lead.\n")
        lead.chmod(0o700)
        (lead / "scripts").chmod(0o750)
        changed.chmod(0o600)
        (lead / "scripts/resolve-agents-mode.py").chmod(0o640)
        manifest = impl._stage_tree_manifest(lead, ignore_runtime_cache=True)
        receipt = skills / impl._LEAD_RECEIPT_NAME
        receipt.write_bytes(impl._lead_receipt_bytes(impl._tree_manifest_sha256(manifest)))
        codec = impl._provider_ownership_module(ROOT)
        key = lead.relative_to(home).as_posix()
        canonical_key = receipt.relative_to(home).as_posix()
        records = {key + "/" + leaf: value for leaf, value in manifest if value != "directory"}
        records[canonical_key] = sha(receipt.read_bytes())
        owned = provider / codec.RECEIPT_NAME
        owned.write_bytes(codec.encode_record(records, "codex", "global",
            directories=[key, *(key + "/" + leaf for leaf, value in manifest if value == "directory")]))
        foreign = provider / "operator-note.txt"
        foreign.write_text("Unowned fixture content.\n", encoding="utf-8")
        with patch.dict(os.environ, {"HOME":str(home),"CODEX_HOME":str(provider),"USERPROFILE":""}):
            yield lead, changed, exact_next, receipt, owned, foreign


@unittest.skipUnless(sys.platform.startswith("linux") and hasattr(os, "listxattr"),
                    "ordinary descriptor-bound Linux mode witness")
class SelectedLeadModes(unittest.TestCase):
    args = ["--global", "--update-owned-lead"]

    def test_private_modes_preserved_at_publish_and_after(self):
        with selected_fixture() as (lead, changed, next_bytes, canonical, owned, foreign):
            initial = modes(lead)
            receipts = (canonical.read_bytes(), owned.read_bytes())
            foreign_bytes = foreign.read_bytes()
            original = impl._CreateOnlyMutablePath._replace_prepared
            observed = []

            def observe(owner, target, staged, *args, **kw):
                if target == lead:
                    observed.append(modes(staged))
                return original(owner, target, staged, *args, **kw)

            with patch.object(impl._CreateOnlyMutablePath, "_replace_prepared", observe):
                self.assertEqual(impl.install("codex", [*self.args, "--dry-run"]), 0)
                self.assertEqual(observed, [])
                self.assertEqual(modes(lead), initial)
                self.assertEqual((canonical.read_bytes(), owned.read_bytes()), receipts)
                self.assertEqual(impl.install("codex", self.args), 0)
            self.assertEqual(len(observed), 1)
            self.assertEqual(observed[0], initial)
            self.assertEqual(modes(lead), initial)
            self.assertEqual(changed.read_bytes(), next_bytes)
            self.assertEqual(foreign.read_bytes(), foreign_bytes)
            self.assertNotEqual((canonical.read_bytes(), owned.read_bytes()), receipts)


    @contextmanager
    def observe_directory_fallback(self, lead, *, fail_selected_child=False):
        transaction = impl._InstallTransaction
        native = transaction._native_publish_no_replace
        create = transaction._create_owned_directory
        copy = transaction._copy_owned_file
        fallback_targets = []
        observations = []
        failed = False

        def no_directory_rename(source, target, **kwargs):
            if source.is_dir() and (source == lead or target == lead):
                fallback_targets.append(target)
                return False
            return native(source, target, **kwargs)

        def observe_birth(owner, path, *args, **kwargs):
            result = create(owner, path, *args, **kwargs)
            if path == lead:
                self.assertFalse(any(path.iterdir()))
                observations.append((kwargs.get("mode", 0o777), stat.S_IMODE(path.stat().st_mode)))
            return result

        def observe_copy(owner, source, target, *args, **kwargs):
            nonlocal failed
            if lead in target.parents:
                self.assertEqual(stat.S_IMODE(lead.stat().st_mode), 0o700)
                if fail_selected_child and not failed and target.name == "SKILL.md":
                    failed = True
                    raise OSError("inert selected Lead publication fixture failure")
            return copy(owner, source, target, *args, **kwargs)

        with patch.object(transaction, "_native_publish_no_replace", staticmethod(no_directory_rename)), \
             patch.object(transaction, "_create_owned_directory", observe_birth), \
             patch.object(transaction, "_copy_owned_file", observe_copy):
            yield fallback_targets, observations

    def test_exclusive_directory_fallback_preserves_private_birth_and_final_modes(self):
        with selected_fixture() as (lead, changed, next_bytes, canonical, owned, foreign):
            lead.chmod(0o750)
            initial = modes(lead)
            before = (canonical.read_bytes(), owned.read_bytes(), foreign.read_bytes())
            with self.observe_directory_fallback(lead) as (fallback, observed):
                self.assertEqual(impl.install("codex", self.args), 0)
            self.assertEqual(fallback.count(lead), 1)
            self.assertEqual(observed, [(0o700, 0o700)])
            self.assertEqual(modes(lead), initial)
            self.assertEqual(changed.read_bytes(), next_bytes)
            self.assertNotEqual((canonical.read_bytes(), owned.read_bytes()), before[:2])
            self.assertEqual(foreign.read_bytes(), before[2])

    def test_exclusive_directory_fallback_restores_privately_after_child_failure(self):
        with selected_fixture() as (lead, changed, _, canonical, owned, foreign):
            lead.chmod(0o750)
            initial = modes(lead)
            protected = (changed, canonical, owned, foreign)
            before = tuple(path.read_bytes() for path in protected)
            names = tuple(sorted(p.name for p in lead.parent.iterdir()))
            with self.observe_directory_fallback(lead, fail_selected_child=True) as (fallback, observed):
                self.assertEqual(impl.install("codex", self.args), 1)
            self.assertEqual(fallback.count(lead), 2)
            self.assertEqual(observed, [(0o700, 0o700), (0o700, 0o700)])
            self.assertEqual(modes(lead), initial)
            self.assertEqual(tuple(path.read_bytes() for path in protected), before)
            self.assertEqual(tuple(sorted(p.name for p in lead.parent.iterdir())), names)

    def test_missing_posix_descriptor_backend_refuses_before_target_resolution(self):
        with patch.object(os, "supports_dir_fd", os.supports_dir_fd - {os.open}), \
             patch.object(impl, "_resolve_global_home",
                          side_effect=AssertionError("resolved target before backend admission")), \
             patch("builtins.print") as report:
            self.assertEqual(impl.install("codex", self.args), 1)
        self.assertTrue(any("E_CANONICAL_LEAD_POSIX_METADATA_UNSUPPORTED" in str(call)
                            for call in report.call_args_list))

    def test_unsupported_special_mode_refuses_before_publish(self):
        with selected_fixture() as (lead, changed, _, canonical, owned, foreign):
            (lead / "scripts").chmod(0o1750)
            initial = modes(lead)
            images = (changed.read_bytes(), canonical.read_bytes(), owned.read_bytes(), foreign.read_bytes())
            with patch.object(impl._CreateOnlyMutablePath, "_replace_prepared",
                              side_effect=AssertionError("attempted publication with an unsupported mode")):
                self.assertEqual(impl.install("codex", self.args), 1)
            self.assertEqual(modes(lead), initial)
            self.assertEqual((changed.read_bytes(), canonical.read_bytes(), owned.read_bytes(), foreign.read_bytes()), images)


if __name__ == "__main__":
    unittest.main()

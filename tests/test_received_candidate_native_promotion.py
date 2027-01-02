"""Native same-parent promotion of one receiver-owned ordinary fixture only."""
import os
from pathlib import Path
import tempfile
import unittest

from scripts.distribution import build
from synthetic_bundle_support import receiver_fixture


@unittest.skipUnless(os.name == 'nt', 'Windows native receiving owner')
class ReceiverPromotionTests(unittest.TestCase):
    def test_selected_generation_is_held_and_promoted_without_replacement(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            store = base / 'store'
            releases = base / 'Orche/releases'
            identity = 'a' * 64
            pin = 'b' * 64
            (store / identity).mkdir(parents=True)
            releases.mkdir(parents=True)
            selected = build._receiver_promotion_coordinates(store, releases, identity, pin, 'ordinary')
            selected.pending.mkdir()
            (selected.pending / 'marker').write_bytes(b'ordinary selected data')
            older = releases / 'older'
            older.mkdir()
            (older / 'keep').write_bytes(b'unrelated previous data')
            launcher = build._launcher_module()
            namespace = launcher._distribution_module(
                Path(build.__file__).resolve().parents[2], 'scripts/private_object_namespace.py',
                'test_receiver_native_namespace')
            with build._held_receiver_parent(selected, launcher, namespace) as bound:
                with bound.hold_pending() as pending:
                    generation = pending.generation
                    with self.assertRaises(OSError):
                        selected.pending.rename(releases / 'different-owned-fixture')
                    self.assertTrue(selected.pending.is_dir())
                    pending.promote()
                    self.assertEqual(pending.generation, generation)
                    self.assertEqual(bound.destination_generation(), generation)
                    self.assertFalse(selected.pending.exists())
                    self.assertEqual((selected.destination / 'marker').read_bytes(), b'ordinary selected data')
                    self.assertEqual((older / 'keep').read_bytes(), b'unrelated previous data')
            with self.assertRaises(ValueError):
                pending.promote()
            with self.assertRaises(ValueError):
                bound.check_parent()
            self.assertEqual(build._receiver_directory_generation(
                selected.destination, launcher, namespace), generation)

    def test_occupied_leaf_is_preserved_and_pending_is_not_moved(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            store = base / 'store'
            releases = base / 'Orche/releases'
            identity = 'e' * 64
            (store / identity).mkdir(parents=True)
            releases.mkdir(parents=True)
            selected = build._receiver_promotion_coordinates(store, releases, identity, 'f' * 64, 'occupied')
            selected.pending.mkdir()
            (selected.pending / 'marker').write_bytes(b'owned pending')
            selected.destination.mkdir()
            (selected.destination / 'foreign').write_bytes(b'foreign fixture')
            launcher = build._launcher_module()
            namespace = launcher._distribution_module(
                Path(build.__file__).resolve().parents[2], 'scripts/private_object_namespace.py',
                'test_receiver_native_namespace')
            with build._held_receiver_parent(selected, launcher, namespace) as bound:
                with bound.hold_pending() as pending:
                    with self.assertRaises(OSError):
                        pending.promote()
                    self.assertEqual((selected.pending / 'marker').read_bytes(), b'owned pending')
                    self.assertEqual((selected.destination / 'foreign').read_bytes(), b'foreign fixture')

    def test_stock_owner_retains_and_recovers_exact_held_copy(self):
        with tempfile.TemporaryDirectory() as temporary:
            store, releases, identity, pin, seal, staged = receiver_fixture(build, Path(temporary), stage=False)
            request = build.ReceiverHandoff(identity, pin, 'test', 'fresh')
            result = build.receive_candidate_data(store, releases, request)
            self.assertEqual(result.retained, releases / identity)
            self.assertEqual(result.activation, 'not-attempted')
            self.assertEqual(build.payload_seal(result.retained), seal)
            recover = build.ReceiverHandoff(identity, pin, 'test', 'recover')
            self.assertEqual(build.receive_candidate_data(store, releases, recover), result)
            self.assertEqual((releases / 'older-release/keep').read_bytes(), b'old release remains')
            self.assertEqual(build.payload_seal(staged), seal)

    def test_recovery_holds_the_selected_destination_generation(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            store = base / 'store'
            releases = base / 'Orche/releases'
            identity = 'c' * 64
            (store / identity).mkdir(parents=True)
            releases.mkdir(parents=True)
            selected = build._receiver_promotion_coordinates(store, releases, identity, 'd' * 64, 'recover')
            selected.destination.mkdir()
            (selected.destination / 'marker').write_bytes(b'ordinary retained data')
            launcher = build._launcher_module()
            namespace = launcher._distribution_module(
                Path(build.__file__).resolve().parents[2], 'scripts/private_object_namespace.py',
                'test_receiver_native_namespace')
            expected = build._receiver_directory_generation(selected.destination, launcher, namespace)
            with build._held_receiver_parent(selected, launcher, namespace) as bound:
                with bound.hold_destination() as observed:
                    self.assertEqual(observed, expected)
                    self.assertEqual(bound.destination_generation(), expected)
                    self.assertEqual((selected.destination / 'marker').read_bytes(), b'ordinary retained data')
            self.assertEqual(build._receiver_directory_generation(selected.destination, launcher, namespace), expected)


if __name__ == '__main__':
    unittest.main()

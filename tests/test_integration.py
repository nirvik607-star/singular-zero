"""No network, credentials, microphone or desktop."""
import unittest
from tests.test_scenes import fixture_raw, overlay_raw
from zero_core.scenes import normalize_scene
from zero_core.revisions import Revisions, Revoked


class Integration(unittest.TestCase):
    def test_native_scene_and_modal_round_trip(self):
        before = normalize_scene(fixture_raw())
        covered = normalize_scene(overlay_raw())
        self.assertTrue(before.elements)
        self.assertNotEqual(before.content_hash, covered.content_hash)
        rev = Revisions(before)
        ticket, _ = rev.begin()
        rev.publish(covered)
        rev.publish(before)
        with self.assertRaises(Revoked):
            rev.consume_step(ticket)
        rev.consume_step(rev.begin()[0])

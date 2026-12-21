import copy
import json
import unittest

from tests.test_scenes import fixture_raw
from zero_core.guidance import GAP, MARGIN, MAX_BUBBLE_TEXT, guidance_for
from zero_core.scenes import SceneError, normalize_scene


class GuidanceGeometryTests(unittest.TestCase):
    def setUp(self):
        self.scene = normalize_scene(fixture_raw())
        self.open_n = next(el["n"] for el in self.scene.elements if el["label"] == "Open")

    def _with_target(self, frame, target_n=None, text="Try this control"):
        raw = fixture_raw()
        el = next(e for e in raw["windows"][0]["elements"] if e["ref"] == "left.open")
        el["frame"] = frame
        scene = normalize_scene(raw)
        return guidance_for(scene, target_n or self.open_n, text)

    def test_fixture_target_gets_outline_anchor_and_bubble_above(self):
        g = guidance_for(self.scene, self.open_n, "Click here to open")
        self.assertEqual(g.target, (130, 180, 96, 32))
        self.assertEqual(g.outline, (127, 177, 102, 38))
        self.assertEqual(g.anchor, (178, 196))
        self.assertEqual(g.bubble.side, "above")
        self.assertLessEqual(g.bubble.y + g.bubble.h, 180 - GAP + 1)
        self.assertGreaterEqual(g.bubble.x, MARGIN)
        self.assertGreaterEqual(g.bubble.y, MARGIN)
        self.assertLessEqual(g.bubble.x + g.bubble.w, g.display_points[0] - MARGIN)
        self.assertLessEqual(g.bubble.y + g.bubble.h, g.display_points[1] - MARGIN)
        self.assertEqual(g.coordinate_space, "screen_points")
        json.dumps(g.to_dict())  # renderer input is plain JSON

    def test_top_target_places_bubble_below(self):
        g = self._with_target([300, 5, 96, 32])
        self.assertEqual(g.bubble.side, "below")
        self.assertGreaterEqual(g.bubble.y, 5 + 32 + GAP)
        self.assertLessEqual(g.bubble.y + g.bubble.h, 900 - MARGIN)

    def test_bottom_target_places_bubble_above(self):
        g = self._with_target([300, 850, 96, 32])
        self.assertEqual(g.bubble.side, "above")
        self.assertLessEqual(g.bubble.y + g.bubble.h, 850 - GAP + 1)

    def test_tall_target_uses_right_then_left_then_clamped_inside(self):
        right = self._with_target([100, 5, 200, 890], text="Volume")
        self.assertEqual(right.bubble.side, "right")
        self.assertGreaterEqual(right.bubble.x, 100 + 200 + GAP)
        left = self._with_target([1200, 5, 220, 890], text="Volume")
        self.assertEqual(left.bubble.side, "left")
        self.assertLessEqual(left.bubble.x + left.bubble.w, 1200 - GAP + 1)
        inside = self._with_target([100, 5, 1320, 890], text="Volume")
        self.assertEqual(inside.bubble.side, "inside")
        for g in (right, left, inside):
            self.assertGreaterEqual(g.bubble.x, MARGIN)
            self.assertGreaterEqual(g.bubble.y, MARGIN)
            self.assertLessEqual(g.bubble.x + g.bubble.w, 1440 - MARGIN)
            self.assertLessEqual(g.bubble.y + g.bubble.h, 900 - MARGIN)

    def test_long_or_multiline_text_is_clipped_and_single_line(self):
        g = guidance_for(self.scene, self.open_n, "Show\nthis control\tright here " + "x" * 100)
        self.assertLessEqual(len(g.bubble.text), MAX_BUBBLE_TEXT)
        self.assertTrue(g.bubble.text.endswith("…"))
        self.assertNotIn("\n", g.bubble.text)
        self.assertNotIn("\t", g.bubble.text)
        blank = guidance_for(self.scene, self.open_n, " \n\t ")
        self.assertEqual(blank.bubble.text, "Here")

    def test_secure_disabled_and_missing_targets_get_no_guidance(self):
        passcode = next(el["n"] for el in self.scene.elements if el["label"] == "Passcode")
        save = next(el["n"] for el in self.scene.elements if el["label"] == "Save")
        for n in (passcode, save, 99):
            with self.assertRaises(SceneError):
                guidance_for(self.scene, n, "Look here")

    def test_outline_is_clamped_to_display_for_edge_target(self):
        g = self._with_target([0, 0, 96, 32])
        self.assertEqual(g.outline, (0, 0, 102, 38))
        self.assertGreaterEqual(g.bubble.x, MARGIN)
        self.assertGreaterEqual(g.bubble.y, MARGIN)


if __name__ == "__main__":
    unittest.main()

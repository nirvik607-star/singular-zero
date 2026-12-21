import copy
import unittest

from tests.test_scenes import fixture_raw, overlay_raw
from zero_core.changes import compare_scenes
from zero_core.scenes import normalize_scene


class SceneDeltaTests(unittest.TestCase):
    def setUp(self):
        self.before = normalize_scene(fixture_raw())

    def test_identical_scene_is_unchanged(self):
        delta = compare_scenes(self.before, normalize_scene(fixture_raw()))
        self.assertFalse(delta.changed)
        self.assertEqual(delta.summary(), "unchanged")
        self.assertEqual(delta.notes(), ())

    def test_overlay_transition_reports_removed_added_and_moved_secure_field(self):
        delta = compare_scenes(self.before, normalize_scene(overlay_raw()))
        self.assertTrue(delta.changed)
        self.assertEqual(sorted(n.after["label"] for n in delta.added),
                         ["Dismiss", "Transient notice"])
        self.assertEqual(sorted(n.before["label"] for n in delta.removed),
                         ["Open", "Open", "Save", "Search invented notes"])
        # The overlay's own Passcode field is paired with the old one by label
        # and reported as moved; its secure value is never included.
        self.assertEqual([(n.before["label"], n.after["label"]) for n in delta.moved],
                         [("Passcode", "Passcode")])
        self.assertEqual(len(delta.state), 0)
        self.assertTrue(delta.focus_changed)
        self.assertTrue(delta.frame_seq_changed)
        self.assertIn("removed=4", delta.summary())
        self.assertIn("added=2", delta.summary())
        for note in delta.notes():
            text = note.text() + " " + note.detail
            self.assertNotIn("invented-secret", text)
            self.assertNotIn("overlay-secret", text)

    def test_moving_window_is_a_moved_note_with_screen_point_delta(self):
        after_raw = fixture_raw()
        after_raw["windows"][0]["frame"][0] += 30
        delta = compare_scenes(self.before, normalize_scene(after_raw))
        self.assertTrue(delta.changed)
        self.assertEqual(len(delta.moved), 1)
        self.assertEqual(delta.added, ())
        self.assertEqual(delta.removed, ())
        note = delta.moved[0]
        self.assertEqual((note.before["role"], note.after["role"]), ("window", "window"))
        self.assertIn("x=30", note.detail)
        self.assertFalse(delta.focus_changed)

    def test_one_duplicate_label_moves_without_matching_the_other(self):
        after_raw = fixture_raw()
        right = next(e for e in after_raw["windows"][0]["elements"] if e["ref"] == "right.open")
        right["frame"][0] += 50
        delta = compare_scenes(self.before, normalize_scene(after_raw))
        self.assertEqual(delta.added, ())
        self.assertEqual(delta.removed, ())
        self.assertEqual(len(delta.moved), 1)
        note = delta.moved[0]
        self.assertEqual((note.before["x"], note.before["y"], note.before["w"], note.before["h"]),
                         (430, 180, 96, 32))
        self.assertEqual((note.after["x"], note.after["y"], note.after["w"], note.after["h"]),
                         (480, 180, 96, 32))
        self.assertIn("x=50", note.detail)

    def test_enabled_and_nonsecure_value_changes_are_state_only(self):
        after_raw = fixture_raw()
        for el in after_raw["windows"][0]["elements"]:
            if el["ref"] == "disabled.save":
                el["enabled"] = True
            if el["ref"] == "search":
                el["value"] = "private looking phrase"
        delta = compare_scenes(self.before, normalize_scene(after_raw))
        self.assertEqual(delta.moved, ())
        self.assertEqual(delta.added, ())
        self.assertEqual(delta.removed, ())
        self.assertEqual(len(delta.state), 2)
        save = next(n for n in delta.state if n.after["label"] == "Save")
        self.assertIn("enabled False->True", save.detail)
        search = next(n for n in delta.state if n.after["label"] == "Search invented notes")
        self.assertEqual(search.detail, "value changed")
        self.assertNotIn("private looking phrase", " ".join(n.text() + n.detail for n in delta.notes()))

    def test_focus_only_and_display_only_are_reported(self):
        after_raw = fixture_raw()
        after_raw["focus"]["element"] = "left.open"
        delta = compare_scenes(self.before, normalize_scene(after_raw))
        self.assertTrue(delta.changed)
        self.assertTrue(delta.focus_changed)
        self.assertFalse(delta.display_changed)
        self.assertEqual(delta.notes(), ())
        self.assertIn("focus", delta.summary())

        after_raw = fixture_raw()
        after_raw["display"]["pixels"] = [2560, 1600]
        after_raw["display"]["scale"] = 1.0
        delta = compare_scenes(self.before, normalize_scene(after_raw))
        self.assertTrue(delta.display_changed)
        self.assertFalse(delta.focus_changed)
        self.assertEqual(delta.notes(), ())
        self.assertIn("display", delta.summary())

    def test_secure_value_change_does_not_leak_or_count_as_scene_change(self):
        after_raw = copy.deepcopy(fixture_raw())
        for el in after_raw["windows"][0]["elements"]:
            if el["ref"] == "w1.passcode":
                el["value"] = "another invented secret"
        delta = compare_scenes(self.before, normalize_scene(after_raw))
        self.assertFalse(delta.changed)
        self.assertNotIn("another invented secret", delta.summary())


if __name__ == "__main__":
    unittest.main()

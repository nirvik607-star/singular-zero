from evaluation.mac_decisions import decide_and_act
import copy
import json
import unittest

from macos.scenes import (
    RAW_SCHEMA, DecisionResult, Proposal, SceneError, SceneUnavailable, StaleScene,
    check_proposal, normalize_scene,
)


def fixture_raw():
    """Invented raw snapshot matching macos/AXScene.swift --fixture."""
    return {
        "schema": RAW_SCHEMA,
        "status": "ok",
        "table": "mac-fixture",
        "frame_seq": 1,
        "display": {"points": [1440, 900], "pixels": [2880, 1800], "scale": 2.0, "index": 0},
        "app": {"frontmost": True},
        "focus": {"window": "w1", "element": "w1.passcode"},
        "windows": [{
            "ref": "w1", "role": "AXWindow", "title": "Zero Fixture (invented)",
            "frame": [100, 100, 720, 420], "main": True, "focused": True, "layer": "normal",
            "elements": [
                {"ref": "left.open", "role": "AXButton", "title": "Open",
                 "frame": [130, 180, 96, 32], "enabled": True, "secure": False},
                {"ref": "right.open", "role": "AXButton", "title": "Open",
                 "frame": [430, 180, 96, 32], "enabled": True, "secure": False},
                {"ref": "w1.passcode", "role": "AXTextField", "subrole": "AXSecureTextField",
                 "title": "Passcode", "value": "invented-secret-0000", "secure": True,
                 "frame": [130, 230, 240, 24], "enabled": True},
                {"ref": "search", "role": "AXTextField", "title": "Search invented notes",
                 "value": "moth notes", "secure": False,
                 "frame": [130, 270, 240, 24], "enabled": True},
                {"ref": "hidden.archive", "role": "AXButton", "title": "Archive",
                 "frame": [430, 230, 96, 32], "enabled": True, "hidden": True},
                {"ref": "unknown.widget", "role": "AXUnknown", "title": "Mystery widget",
                 "frame": [430, 270, 96, 32], "enabled": True},
                {"ref": "disabled.save", "role": "AXButton", "title": "Save",
                 "frame": [130, 320, 96, 32], "enabled": False},
            ],
        }],
    }


def overlay_raw():
    raw = fixture_raw()
    raw["frame_seq"] = 2
    raw["focus"] = {"window": "w2", "element": "w2.dismiss"}
    for el in raw["windows"][0]["elements"]:
        if el["role"] == "AXButton":
            el["enabled"] = False  # underlying controls are covered and disabled
    raw["windows"].append({
        "ref": "w2", "role": "AXDialog", "title": "Transient notice",
        "frame": [300, 220, 320, 160], "main": False, "focused": True, "layer": "overlay",
        "elements": [
            {"ref": "w2.dismiss", "role": "AXButton", "title": "Dismiss",
             "frame": [500, 320, 96, 32], "enabled": True, "secure": False},
            {"ref": "w2.passcode", "role": "AXTextField", "title": "Passcode",
             "value": "overlay-secret", "secure": True,
             "frame": [340, 270, 200, 24], "enabled": True},
        ],
    })
    return raw


class NormalizeSceneTests(unittest.TestCase):
    def test_duplicate_labels_survive_with_distinct_ids_and_screen_points(self):
        scene = normalize_scene(fixture_raw())
        opens = [el for el in scene.elements if el["label"] == "Open"]
        self.assertEqual(len(opens), 2)
        self.assertNotEqual(opens[0]["n"], opens[1]["n"])
        self.assertNotEqual(opens[0]["x"], opens[1]["x"])
        self.assertEqual(scene.coordinate_space, "screen_points")
        self.assertEqual(scene.display["points"], [1440, 900])
        self.assertEqual(scene.display["pixels"], [2880, 1800])
        self.assertEqual(scene.display["scale"], 2.0)
        window = next(el for el in scene.elements if el["role"] == "window")
        self.assertEqual((window["x"], window["y"], window["w"], window["h"]), (100, 100, 720, 420))
        self.assertTrue(scene.app["frontmost"])
        self.assertEqual(scene.focus["window"], window["n"])
        self.assertEqual(scene.focus["element"], next(el["n"] for el in scene.elements
                                                     if el["label"] == "Passcode"))

    def test_sensitive_value_excluded_and_unknown_and_hidden_have_no_ids(self):
        scene = normalize_scene(fixture_raw())
        text = json.dumps(scene.to_dict(), sort_keys=True)
        self.assertNotIn("invented-secret-0000", text)
        self.assertNotIn("Archive", text)
        self.assertNotIn("Mystery widget", text)
        labels = [el["label"] for el in scene.elements]
        self.assertIn("Search invented notes", labels)
        passcode = next(el for el in scene.elements if el["label"] == "Passcode")
        self.assertTrue(passcode["secure"])
        self.assertNotIn("value", passcode)
        self.assertNotIn("Archive", labels)
        self.assertNotIn("Mystery widget", labels)

    def test_overlay_takes_authority_from_controls_behind_it(self):
        scene = normalize_scene(overlay_raw())
        labels = [el["label"] for el in scene.elements]
        self.assertIn("Transient notice", labels)
        self.assertIn("Dismiss", labels)
        for behind in ("Open", "Search invented notes", "Save"):
            self.assertNotIn(behind, labels)
        self.assertEqual(labels.count("Passcode"), 1)  # only the overlay's secure field remains
        text = json.dumps(scene.to_dict(), sort_keys=True)
        self.assertNotIn("overlay-secret", text)
        dismiss = next(el for el in scene.elements if el["label"] == "Dismiss")
        self.assertEqual(scene.focus["element"], dismiss["n"])

    def test_focus_and_display_changes_change_binding(self):
        base = normalize_scene(fixture_raw()).binding
        for change in ("focus", "frontmost", "display", "position"):
            raw = fixture_raw()
            if change == "focus":
                raw["focus"]["element"] = "left.open"
            elif change == "frontmost":
                raw["app"]["frontmost"] = False
            elif change == "display":
                raw["display"]["pixels"] = [2560, 1600]
                raw["display"]["scale"] = 1.0
            else:
                raw["windows"][0]["frame"][1] += 1
            self.assertNotEqual(normalize_scene(raw).binding, base, change)

    def test_missing_authorization_is_reported_not_prompted(self):
        raw = {"schema": RAW_SCHEMA, "status": "not-authorized",
               "message": "Accessibility permission not granted; no prompt was shown"}
        with self.assertRaises(SceneUnavailable) as ctx:
            normalize_scene(raw)
        self.assertEqual(ctx.exception.status, "not-authorized")
        self.assertIn("no prompt", ctx.exception.message)

    def test_display_roles_are_pointable_for_teaching_but_not_activatable(self):
        raw = fixture_raw()
        raw["windows"][0]["elements"] += [
            {"ref": "caption", "role": "AXStaticText", "title": "", "value": "Quarterly chart",
             "frame": [130, 360, 220, 20], "enabled": True},
            {"ref": "legend", "role": "AXImage", "title": "Legend icon",
             "frame": [430, 360, 24, 24], "enabled": True},
            {"ref": "container", "role": "AXGroup", "title": "Outer container",
             "frame": [120, 160, 640, 220], "enabled": True},
        ]
        scene = normalize_scene(raw)
        caption = next(el for el in scene.elements if el["label"] == "Quarterly chart")
        self.assertEqual(caption["role"], "statictext")
        self.assertNotIn("value", caption)  # text became the label, not a duplicate value
        legend = next(el for el in scene.elements if el["label"] == "Legend icon")
        self.assertEqual(legend["role"], "image")
        self.assertNotIn("Outer container", [el["label"] for el in scene.elements])
        for target in (caption["n"], legend["n"]):
            self.assertIsNotNone(check_proposal(scene, Proposal(scene.binding, "point", target)))
            with self.assertRaises(SceneError):
                check_proposal(scene, Proposal(scene.binding, "activate", target))

    def test_secure_or_disabled_targets_lack_authority(self):
        scene = normalize_scene(fixture_raw())
        passcode = next(el for el in scene.elements if el["label"] == "Passcode")
        save = next(el for el in scene.elements if el["label"] == "Save")
        for target in (passcode["n"], save["n"], 99):
            proposal = Proposal(scene.binding, "point", target)
            with self.assertRaises(SceneError):
                check_proposal(scene, proposal)


class ChangingScreenTests(unittest.TestCase):
    def _model(self, wanted):
        seen = []

        def propose(scene):
            seen.append(scene.binding)
            label = wanted if any(e["label"] == wanted and e["enabled"] and not e["secure"]
                                  for e in scene.elements) else "Dismiss"
            el = next(e for e in scene.elements if e["label"] == label and e["enabled"] and not e["secure"])
            return Proposal(scene.binding, "activate", el["n"])

        return propose, seen

    def test_change_during_decode_rereads_and_acts_on_fresh_evidence(self):
        scenes = [normalize_scene(fixture_raw()), normalize_scene(overlay_raw())]
        reads = []

        def observe():
            value = scenes[min(len(reads), len(scenes) - 1)]
            reads.append(value)
            return value

        propose, seen = self._model("Open")
        acted = []
        result = decide_and_act(observe, propose, acted.append, max_rereads=1)
        self.assertIsInstance(result, DecisionResult)
        self.assertEqual(result.status, "acted")
        self.assertTrue(result.acted)
        self.assertEqual(result.rereads, 1)
        self.assertEqual(len(acted), 1)
        self.assertEqual(acted[0].target, next(e["n"] for e in scenes[1].elements if e["label"] == "Dismiss"))
        self.assertEqual(acted[0].binding, scenes[1].binding)
        self.assertEqual(seen, [scenes[0].binding, scenes[1].binding])
        self.assertNotEqual(result.before.binding, seen[0])
        self.assertEqual(result.before.binding, result.after.binding)

    def test_change_during_decode_is_rejected_without_reread(self):
        before, after = normalize_scene(fixture_raw()), normalize_scene(overlay_raw())
        sequence = iter([before, after])
        propose, _ = self._model("Open")
        acted = []
        result = decide_and_act(lambda: next(sequence), propose, acted.append, max_rereads=0)
        self.assertEqual(result.status, "stale")
        self.assertFalse(result.acted)
        self.assertEqual(result.rereads, 0)
        self.assertEqual(acted, [])

    def test_continuous_change_never_executes_a_stale_proposal(self):
        counter = {"n": 0}
        reads = []

        def observe():
            raw = fixture_raw()
            raw["frame_seq"] = counter["n"]
            counter["n"] += 1
            scene = normalize_scene(raw)
            reads.append(scene)
            return scene

        propose, seen = self._model("Open")
        acted = []
        result = decide_and_act(observe, propose, acted.append, max_rereads=1)
        self.assertEqual(result.status, "stale")
        self.assertFalse(result.acted)
        self.assertEqual(result.rereads, 1)
        self.assertEqual(acted, [])
        self.assertEqual(len(reads), 4)
        self.assertEqual(seen, [reads[0].binding, reads[2].binding])

    def test_stable_screen_acts_once_without_reread(self):
        scene = normalize_scene(fixture_raw())
        propose, _ = self._model("Open")
        acted = []
        result = decide_and_act(lambda: scene, propose, acted.append, max_rereads=1)
        self.assertEqual(result.status, "acted")
        self.assertEqual(result.rereads, 0)
        self.assertEqual(len(acted), 1)
        self.assertEqual(acted[0].action, "activate")

    def test_stale_proposal_cannot_pass_check(self):
        before, after = normalize_scene(fixture_raw()), normalize_scene(overlay_raw())
        stale = Proposal(before.binding, "activate", 2)  # left Open in the old scene
        with self.assertRaises(StaleScene):
            check_proposal(after, stale)
        # The old numeric id now names a different scene entry (the overlay window).
        self.assertEqual(after.get(2)["role"], "dialog")

    def test_invalid_or_disabled_target_is_rejected_not_acted(self):
        scene = normalize_scene(fixture_raw())
        save = next(el for el in scene.elements if el["label"] == "Save")
        acted = []
        result = decide_and_act(lambda: scene,
                                lambda s: Proposal(s.binding, "activate", save["n"]),
                                acted.append)
        self.assertEqual(result.status, "rejected")
        self.assertFalse(result.acted)
        self.assertEqual(acted, [])
        self.assertIn("disabled", result.reason)


if __name__ == "__main__":
    unittest.main()

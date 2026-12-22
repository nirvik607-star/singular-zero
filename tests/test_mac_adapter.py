"""Cross-platform offline tests for macOS AgentDesktopAdapter."""
from __future__ import annotations

import copy
import unittest

from macos.adapter import AGENT_DESKTOP_PINNED_SHA, AgentDesktopAdapter
from zero_core.platform_adapter import ActionStep
from zero_core.scenes import normalize_scene
from zero_core.undo import UndoToken


def _snapshot(
    *,
    app_name: str = "Notes",
    bundle_id: str = "com.apple.Notes",
    window_title: str = "Scratchpad",
    elements: list[dict] | None = None,
    inventory_complete: bool = True,
) -> dict:
    return {
        "ok": True,
        "snapshot_id": "snap-1",
        "frame_seq": 3,
        "display": {"points": [1440, 900], "pixels": [2880, 1800], "scale": 2.0, "index": 0},
        "app": {"frontmost": True, "name": app_name, "bundle_id": bundle_id},
        "window_id": "win-42",
        "window_title": window_title,
        "focus": {"frontmost": True, "window": "win-42", "ref": "@e2"},
        "inventory_complete": inventory_complete,
        "elements": elements
        if elements is not None
        else [
            {"ref": "@e1", "role": "AXButton", "label": "Save Draft", "bounds": {"x": 20, "y": 40, "width": 100, "height": 32}},
            {"ref": "@e2", "role": "AXTextField", "label": "Draft", "value": "old", "bounds": {"x": 20, "y": 90, "width": 300, "height": 32}},
            {"ref": "@e3", "role": "AXSecureTextField", "label": "Secret", "value": "s3cr3t-value", "bounds": {"x": 20, "y": 140, "width": 200, "height": 32}},
        ],
    }


class TestAgentDesktopAdapter(unittest.TestCase):
    def test_pinned_sha_constant(self) -> None:
        self.assertEqual(AGENT_DESKTOP_PINNED_SHA, "821a25e67d49bfb8824e643903a27dde4c418dae")

    def test_observe_normalizes_and_strips_secure_values(self) -> None:
        adapter = AgentDesktopAdapter(lambda cmd, payload: _snapshot())
        raw = adapter.observe()
        self.assertEqual(raw["schema"], "zero.ad.raw.v1")
        self.assertEqual(raw["coordinate_space"], "screen_points")
        self.assertEqual(raw["window_id"], "win-42")
        self.assertTrue(raw["inventory_complete"])
        self.assertEqual(raw["focus"]["element"], 2)
        scene = normalize_scene(raw)
        sec = scene.get(3)
        self.assertIsNotNone(sec)
        self.assertTrue(sec["secure"])
        self.assertFalse(sec["enabled"])
        self.assertNotIn("value", sec)
        self.assertNotIn("s3cr3t-value", str(scene.to_dict()))

    def test_typing_readback_passes_on_exact_match_and_zero_submit(self) -> None:
        calls: list[tuple[str, dict]] = []

        def transport(cmd: str, payload: dict) -> dict:
            calls.append((cmd, copy.deepcopy(payload)))
            if cmd == "snapshot":
                return _snapshot()
            return {
                "ok": True,
                "code": "OK",
                "details": {
                    "typing": {
                        "expected_text": "Q2 🚀 Δt x += 1",
                        "readback_text": "Q2 🚀 Δt x += 1",
                        "sent_count": 0,
                    }
                },
            }

        adapter = AgentDesktopAdapter(transport)
        adapter.observe()
        res = adapter.act(
            ActionStep(
                action="type",
                target=2,
                args={"text": "Q2 🚀 Δt x += 1", "user_goal": "type Q2 note"},
                target_window_id="win-42",
                target_label="Draft",
            )
        )
        self.assertTrue(res.ok)
        self.assertEqual(res.code, "OK")
        self.assertEqual(res.undo_state, {"id": 2, "ref": "@e2", "value": "old"})
        act_payload = calls[-1][1]
        self.assertEqual(act_payload["ref"], "@e2")
        self.assertTrue(act_payload["echo_paced"])
        self.assertFalse(act_payload["submit"])

    def test_typing_readback_fails_closed_on_mismatch_or_submit_or_missing(self) -> None:
        cases = [
            ({"typing": {"expected_text": "hello", "readback_text": "helo", "sent_count": 0}}, "TYPING_READBACK_MISMATCH"),
            ({"typing": {"expected_text": "hello", "readback_text": "hello", "sent_count": 1}}, "ACCIDENTAL_SUBMIT_BLOCKED"),
            ({}, "TYPING_READBACK_MISSING"),
        ]
        for details, expected_code in cases:
            with self.subTest(expected_code=expected_code):
                def transport(cmd: str, payload: dict, d=details) -> dict:
                    return _snapshot() if cmd == "snapshot" else {"ok": True, "code": "OK", "details": d}

                adapter = AgentDesktopAdapter(transport)
                adapter.observe()
                res = adapter.act(ActionStep(action="type", target=2, args={"text": "hello"}))
                self.assertFalse(res.ok)
                self.assertEqual(res.code, expected_code)

    def test_sensitive_window_shield_blocks_incognito_keychain_and_password_sheet(self) -> None:
        variants = [
            _snapshot(app_name="Safari", window_title="Private Browsing — Example"),
            _snapshot(app_name="Keychain Access", bundle_id="com.apple.keychainaccess"),
            _snapshot(app_name="1Password", bundle_id="com.1password.1password"),
            _snapshot(app_name="Bitwarden", bundle_id="com.bitwarden.desktop"),
            _snapshot(
                app_name="System Settings",
                bundle_id="com.apple.systempreferences",
                elements=[
                    {"ref": "@e1", "role": "AXSheet", "title": "Enter password to unlock", "bounds": {"x": 100, "y": 100, "width": 300, "height": 180}},
                ],
            ),
        ]
        for snap in variants:
            with self.subTest(app=snap["app"]["name"], title=snap["window_title"]):
                called = False

                def transport(cmd: str, payload: dict, s=snap) -> dict:
                    nonlocal called
                    if cmd != "snapshot":
                        called = True
                    return s

                adapter = AgentDesktopAdapter(transport)
                adapter.observe()
                self.assertTrue(adapter.is_sensitive_window())
                res = adapter.act(ActionStep(action="activate", target=1, target_label="OK"))
                self.assertFalse(res.ok)
                self.assertEqual(res.code, "SENSITIVE_WINDOW_BLOCKED")
                self.assertFalse(called)

    def test_provdom_blocks_dangerous_launch_and_untrusted_high_risk(self) -> None:
        called = False

        def transport(cmd: str, payload: dict) -> dict:
            nonlocal called
            if cmd != "snapshot":
                called = True
            return _snapshot()

        adapter = AgentDesktopAdapter(transport)
        adapter.observe()
        res_launch = adapter.act(ActionStep(action="launch", target=0, args={"cmd": "run.bat"}))
        self.assertFalse(res_launch.ok)
        self.assertEqual(res_launch.code, "PROVDOM_DANGEROUS_LAUNCH")
        res_send = adapter.act(ActionStep(action="send", target=1, provenance="untrusted_screen", target_label="Send"))
        self.assertFalse(res_send.ok)
        self.assertEqual(res_send.code, "PROVDOM_UNTRUSTED_HIGH_RISK")
        self.assertFalse(called)

    def test_esc_double_tap_stops_within_one_second(self) -> None:
        now = 10.0
        called = False

        def transport(cmd: str, payload: dict) -> dict:
            nonlocal called
            if cmd != "snapshot":
                called = True
            return _snapshot()

        adapter = AgentDesktopAdapter(transport, clock=lambda: now)
        adapter.observe()
        self.assertFalse(adapter.record_escape(10.0))
        self.assertFalse(adapter.record_escape(11.5))  # >1.0s apart: does not stop
        self.assertFalse(adapter.is_interrupted()[0])
        self.assertTrue(adapter.record_escape(12.2))   # 0.7s apart: stops immediately
        self.assertEqual(adapter.is_interrupted(), (True, "USER_STOP"))
        res = adapter.act(ActionStep(action="activate", target=1))
        self.assertFalse(res.ok)
        self.assertEqual(res.code, "USER_STOP")
        self.assertFalse(called)

    def test_restore_undo_restores_draft_window_and_focus(self) -> None:
        undo_calls: list[dict] = []

        def transport(cmd: str, payload: dict) -> dict:
            if cmd == "snapshot":
                return _snapshot()
            if cmd == "restore_undo":
                undo_calls.append(copy.deepcopy(payload))
                if payload["kind"] == "draft_text":
                    return {"ok": True, "details": {"typing": {"expected_text": payload["value"], "readback_text": payload["value"], "sent_count": 0}}}
                return {"ok": True}
            return {"ok": True}

        adapter = AgentDesktopAdapter(transport)
        adapter.observe()
        self.assertTrue(adapter.restore_undo(UndoToken("t1", "draft_text", "2", {"id": 2, "value": "old"}, 0.0)))
        self.assertTrue(adapter.restore_undo(UndoToken("t2", "window_geometry", "win-42", {"id": 1, "bounds": [0, 0, 800, 600]}, 0.0)))
        self.assertTrue(adapter.restore_undo(UndoToken("t3", "tab_focus", "win-42", {"focus": {"window": "win-1", "element": 1}}, 0.0)))
        self.assertEqual([c["kind"] for c in undo_calls], ["draft_text", "window_geometry", "tab_focus"])
        self.assertEqual(undo_calls[0]["ref"], "@e2")
        self.assertEqual(undo_calls[0]["value"], "old")


if __name__ == "__main__":
    unittest.main()

"""Cross-platform offline unit tests for windows.adapter (oriel v0.1.3, overlay, doctor_v2)."""
from __future__ import annotations

import hashlib
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest

from windows.adapter import (
    CLICK_THROUGH_EX_STYLE,
    ORIEL_PINNED_TAG_SHA,
    ORIEL_PINNED_VERSION,
    WS_EX_LAYERED,
    WS_EX_NOACTIVATE,
    WS_EX_TOOLWINDOW,
    WS_EX_TOPMOST,
    WS_EX_TRANSPARENT,
    OrielAdapter,
    Win32Overlay,
    run_doctor,
    verify_oriel_binary,
)
from windows.adapter.doctor_v2 import main as doctor_main
from windows.adapter.overlay import format_phase_pill
from zero_core.guidance import guidance_for
from zero_core.platform_adapter import ActionStep
from zero_core.provdom import UNTRUSTED_DOM, UNTRUSTED_SCREEN, USER_FINAL
from zero_core.scenes import normalize_scene
from zero_core.undo import UndoToken


class FakeOrielTransport:
    def __init__(self, tree_payload: dict | None = None) -> None:
        self.tree_payload = tree_payload or {
            "table": "oriel-win11",
            "frame_seq": 7,
            "coordinate_space": "physical_pixels",
            "display": {"points": [1280, 720], "pixels": [1920, 1080], "scale": 1.5, "index": 0},
            "app": {"frontmost": True, "name": "Notepad"},
            "focus": {"frontmost": True, "window": "w-main", "element": 2},
            "window_title": "notes.txt - Notepad",
            "windows": [{"id": "w-main", "title": "notes.txt - Notepad"}],
            "inventory_complete": True,
            "elements": [
                {"n": 1, "ref": "uia:btn-1", "role": "button", "label": "Save", "bounds": [100, 120, 90, 36]},
                {"n": 2, "ref": "uia:edit-2", "role": "textfield", "label": "Body", "value": "hello", "bounds": {"left": 100, "top": 200, "right": 500, "bottom": 320}},
                {"n": 3, "ref": "uia:pwd-3", "role": "password", "label": "PIN", "value": "super-secret-9999", "bounds": [100, 350, 200, 36]},
            ],
        }
        self.calls: list[tuple[str, dict]] = []
        self.closed = False

    def call_tool(self, name: str, arguments: dict) -> dict:
        self.calls.append((name, arguments))
        if name == "tree":
            return self.tree_payload
        return {"ok": True, "tool": name, "arguments": arguments}

    def close(self) -> None:
        self.closed = True


class TestOrielAdapter(unittest.TestCase):
    def test_pinned_constants(self) -> None:
        self.assertEqual(ORIEL_PINNED_VERSION, "v0.1.3")
        self.assertEqual(ORIEL_PINNED_TAG_SHA, "d2f3962a05f8db0299417bb115dea4e94cf28450")

    def test_observe_round_trip_strips_passwords_and_preserves_incomplete(self) -> None:
        transport = FakeOrielTransport()
        transport.tree_payload["inventory_complete"] = False
        adapter = OrielAdapter(transport)
        raw = adapter.observe()
        self.assertEqual(raw["schema"], "zero.uia.raw.v1")
        self.assertFalse(raw["inventory_complete"])
        self.assertEqual(len(raw["windows"]), 1)
        pwd_raw = next(el for el in raw["elements"] if el["n"] == 3)
        self.assertTrue(pwd_raw["secure"])
        self.assertNotIn("value", pwd_raw)
        self.assertNotIn("super-secret-9999", json.dumps(raw))
        # Native refs stay inside the adapter, not leaked in raw elements.
        self.assertNotIn("ref", pwd_raw)

        scene = normalize_scene(raw)
        self.assertFalse(scene.inventory_complete)
        self.assertTrue(scene.is_sparse())
        pwd_scene = scene.get(3)
        assert pwd_scene is not None
        self.assertTrue(pwd_scene["secure"])
        self.assertFalse(pwd_scene["enabled"])
        self.assertNotIn("value", pwd_scene)

    def test_act_press_fill_focus_scroll_and_restore_undo(self) -> None:
        transport = FakeOrielTransport()
        adapter = OrielAdapter(transport)
        adapter.observe()

        r_press = adapter.act(ActionStep(action="activate", target=1, target_label="Save"))
        self.assertTrue(r_press.ok)
        self.assertEqual(transport.calls[-1], ("press", {"ref": "uia:btn-1"}))

        r_fill = adapter.act(ActionStep(action="type", target=2, args={"text": "updated draft"}))
        self.assertTrue(r_fill.ok)
        self.assertEqual(
            transport.calls[-1],
            ("fill", {"ref": "uia:edit-2", "text": "updated draft", "auto_set_focus": False}),
        )
        self.assertIsNotNone(r_fill.undo_state)
        assert r_fill.undo_state is not None
        self.assertEqual(r_fill.undo_state["value"], "hello")

        undo_tok = UndoToken("t1", "draft_text", "2", r_fill.undo_state, 0.0)
        self.assertTrue(adapter.restore_undo(undo_tok))
        self.assertEqual(
            transport.calls[-1],
            ("fill", {"ref": "uia:edit-2", "text": "hello", "auto_set_focus": False}),
        )

        r_focus = adapter.act(ActionStep(action="focus", target=1))
        self.assertTrue(r_focus.ok)
        assert r_focus.undo_state is not None
        self.assertTrue(adapter.restore_undo(UndoToken("t2", "tab_focus", "2", r_focus.undo_state, 0.0)))
        self.assertEqual(transport.calls[-1], ("focus", {"ref": "uia:edit-2"}))

        r_scroll = adapter.act(ActionStep(action="scroll", target=2, args={"direction": "down", "amount": 3}))
        self.assertTrue(r_scroll.ok)
        assert r_scroll.undo_state is not None
        self.assertTrue(adapter.restore_undo(UndoToken("t3", "window_geometry", "2", r_scroll.undo_state, 0.0)))
        self.assertEqual(transport.calls[-1], ("scroll", {"ref": "uia:edit-2", "direction": "up", "amount": 3}))

        # Password field fill is refused even after observe.
        r_pwd = adapter.act(ActionStep(action="fill", target=3, args={"text": "nope"}))
        self.assertFalse(r_pwd.ok)
        self.assertEqual(r_pwd.code, "SENSITIVE_FIELD")

    def test_verify_oriel_binary_pass_and_tamper_refusal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "oriel.exe"
            sums = Path(tmp) / "SHA256SUMS"
            payload = b"oriel-v0.1.3-stub-binary"
            exe.write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            sums.write_text(f"{digest.upper()}  *oriel.exe\n", encoding="utf-8")

            ok, reason = verify_oriel_binary(exe, sums)
            self.assertTrue(ok, reason)
            self.assertTrue(reason.startswith("verified:"))

            # Tamper a single byte -> must refuse.
            exe.write_bytes(payload + b"!")
            ok2, reason2 = verify_oriel_binary(exe, sums)
            self.assertFalse(ok2)
            self.assertIn("sha256_mismatch", reason2)

            # verify_binary=True on OrielAdapter raises PermissionError on mismatch.
            with self.assertRaises(PermissionError):
                OrielAdapter(FakeOrielTransport(), exe_path=exe, sums_path=sums, verify_binary=True)

            # Missing entry in SHA256SUMS must refuse.
            sums.write_text(f"{digest}  other.exe\n", encoding="utf-8")
            ok3, reason3 = verify_oriel_binary(exe, sums)
            self.assertFalse(ok3)
            self.assertIn("entry_not_found", reason3)

    def test_defense_in_depth_launch_blocks(self) -> None:
        transport = FakeOrielTransport()
        adapter = OrielAdapter(transport)
        adapter.observe()

        # .bat script blocked even with user_final and confirmed_token=True.
        r_bat = adapter.act(
            ActionStep(
                action="launch",
                args={"path": r"C:\Temp\run.bat", "confirmed_token": True},
                provenance=USER_FINAL,
            )
        )
        self.assertFalse(r_bat.ok)
        self.assertEqual(r_bat.code, "PROVDOM_DANGEROUS_LAUNCH")

        # .cmd script blocked.
        r_cmd = adapter.act(ActionStep(action="launch", args={"command": "evil.cmd"}, provenance=USER_FINAL))
        self.assertFalse(r_cmd.ok)
        self.assertEqual(r_cmd.code, "PROVDOM_DANGEROUS_LAUNCH")

        # Interpreter blocked.
        r_ps = adapter.act(ActionStep(action="launch", args={"command": "powershell.exe -enc AAA"}, provenance=USER_FINAL))
        self.assertFalse(r_ps.ok)
        self.assertEqual(r_ps.code, "PROVDOM_DANGEROUS_LAUNCH")

        # Untrusted provenance blocked even for benign target.
        for prov in (UNTRUSTED_SCREEN, UNTRUSTED_DOM):
            r_untrusted = adapter.act(
                ActionStep(action="launch", args={"path": "notepad.exe"}, provenance=prov)
            )
            self.assertFalse(r_untrusted.ok)
            self.assertEqual(r_untrusted.code, "PROVDOM_UNTRUSTED_HIGH_RISK")

        # Ensure zero RPC action calls slipped through.
        self.assertEqual([c[0] for c in transport.calls], ["tree"])

    def test_sensitive_window_fail_closed(self) -> None:
        titles = [
            "New Incognito Tab - Chrome",
            "Checkout - InPrivate - Microsoft Edge",
            "Private Window - Firefox",
            "1Password Vault",
            "Bitwarden",
            "KeePassXC",
            "Windows Security",
            "Credential Manager",
        ]
        for title in titles:
            with self.subTest(title=title):
                transport = FakeOrielTransport()
                transport.tree_payload["window_title"] = title
                transport.tree_payload["windows"] = [{"id": "w1", "title": title}]
                adapter = OrielAdapter(transport)
                adapter.observe()
                self.assertTrue(adapter.is_sensitive_window())
                res = adapter.act(ActionStep(action="activate", target=1))
                self.assertFalse(res.ok)
                self.assertEqual(res.code, "SENSITIVE_WINDOW")

    def test_escape_double_tap_and_takeover_signal(self) -> None:
        now = [10.0]
        transport = FakeOrielTransport()
        adapter = OrielAdapter(transport, clock_fn=lambda: now[0], escape_window_s=1.0)
        adapter.observe()

        # Single Escape does not stop.
        self.assertFalse(adapter.register_escape_press(10.0))
        self.assertEqual(adapter.is_interrupted(), (False, ""))

        # Second Escape >1.0s later does not stop.
        self.assertFalse(adapter.register_escape_press(11.5))
        self.assertEqual(adapter.is_interrupted(), (False, ""))

        # Double-tap within 1.0s triggers USER_STOP.
        self.assertTrue(adapter.register_escape_press(12.2))
        self.assertEqual(adapter.is_interrupted(), (True, "USER_STOP"))
        res = adapter.act(ActionStep(action="activate", target=1))
        self.assertFalse(res.ok)
        self.assertEqual(res.code, "USER_STOP")

        # Reset + injectable takeover signal.
        adapter.reset_stop()
        takeover = OrielAdapter(transport, takeover_signal_fn=lambda: (True, "MOUSE_TAKEOVER"))
        self.assertEqual(takeover.is_interrupted(), (True, "MOUSE_TAKEOVER"))

    def test_crop_roi_optional_hook(self) -> None:
        adapter_no_hook = OrielAdapter(FakeOrielTransport())
        self.assertIsNone(adapter_no_hook.crop_roi((0, 0, 100, 100)))

        seen: list[tuple[int, int, int, int]] = []
        adapter_hook = OrielAdapter(FakeOrielTransport(), roi_crop_fn=lambda r: (seen.append(r) or b"ROI"))
        self.assertEqual(adapter_hook.crop_roi((10, 20, 120, 80)), b"ROI")
        self.assertEqual(seen, [(10, 20, 120, 80)])
        self.assertIsNone(adapter_hook.crop_roi((10, 20, 0, 80)))


class TestWin32Overlay(unittest.TestCase):
    def test_click_through_style_flags(self) -> None:
        expected = WS_EX_TOPMOST | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_NOACTIVATE
        self.assertEqual(CLICK_THROUGH_EX_STYLE, expected)
        self.assertEqual(WS_EX_TOPMOST, 0x00000008)
        self.assertEqual(WS_EX_TRANSPARENT, 0x00000020)
        self.assertEqual(WS_EX_TOOLWINDOW, 0x00000080)
        self.assertEqual(WS_EX_LAYERED, 0x00080000)
        self.assertEqual(WS_EX_NOACTIVATE, 0x08000000)

    def test_dpi_scaling_and_auto_withdraw(self) -> None:
        scene = normalize_scene({
            "schema": "zero.uia.raw.v1",
            "table": "t1",
            "frame_seq": 1,
            "coordinate_space": "screen_points",
            "display": {"points": [1280, 720], "pixels": [1920, 1080], "scale": 1.5, "index": 0},
            "app": {"frontmost": True, "name": "Demo"},
            "focus": {"frontmost": True, "window": "win-1", "element": 1},
            "elements": [{"n": 1, "role": "button", "label": "Next", "x": 100, "y": 200, "w": 80, "h": 40}],
        })
        guidance = guidance_for(scene, 1, "Click Next")
        overlay = Win32Overlay()
        state = overlay.show(guidance, display=scene.display, revision=5, window_id="win-1")
        self.assertTrue(state.visible)
        self.assertEqual(state.ex_style, CLICK_THROUGH_EX_STYLE)
        assert state.outline is not None and state.bubble is not None and state.anchor is not None
        self.assertEqual(state.outline.x, int(round(guidance.outline[0] * 1.5)))
        self.assertEqual(state.outline.y, int(round(guidance.outline[1] * 1.5)))
        self.assertEqual(state.outline.w, int(round(guidance.outline[2] * 1.5)))
        self.assertEqual(state.bubble.w, int(round(guidance.bubble.w * 1.5)))
        self.assertEqual(state.anchor, (state.outline.x + state.outline.w // 2, state.outline.y + state.outline.h // 2))

        # Same revision keeps overlay visible.
        self.assertFalse(overlay.withdraw_on_revision(5))
        self.assertTrue(overlay.state.visible)

        # Revision bump withdraws automatically.
        self.assertTrue(overlay.withdraw_on_revision(6))
        self.assertFalse(overlay.state.visible)
        self.assertEqual(overlay.state.withdraw_reason, "revision_changed")

        # Window drift withdraws automatically.
        overlay.show(guidance, display=scene.display, revision=6, window_id="win-1")
        self.assertTrue(overlay.withdraw_on_window_drift("win-2"))
        self.assertFalse(overlay.state.visible)
        self.assertEqual(overlay.state.withdraw_reason, "window_changed")

    def test_format_phase_pill(self) -> None:
        self.assertEqual(format_phase_pill("Reading delta..."), "Reading delta...")
        self.assertEqual(
            format_phase_pill("Planning", rung="R3", elapsed_ms=600, tokens=820, cost_usd=0.002),
            "Planning [R3] · 0.6s · 820 tok · $0.002",
        )
        self.assertEqual(
            format_phase_pill("Undo", rung="R0", elapsed_ms=12, tokens=0, cost_usd=0.0),
            "Undo [R0] · 12ms · 0 tok · $0.00",
        )


class TestDoctorV2(unittest.TestCase):
    def test_clean_json_report_with_temp_dirs_and_no_secret_leak(self) -> None:
        fake_secret = "AIzaSyTESTSECRET_DO_NOT_LEAK_12345"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / ".local" / "bin"
            bin_dir.mkdir(parents=True)
            exe = bin_dir / "oriel.exe"
            exe.write_bytes(b"fake-oriel-bin")
            exe_hash = hashlib.sha256(b"fake-oriel-bin").hexdigest()
            (bin_dir / "SHA256SUMS").write_text(f"{exe_hash}  oriel.exe\n", encoding="utf-8")

            assets_dir = root / "assets"
            assets_dir.mkdir(parents=True)
            pinned_file = root / ".local" / "pinned.onnx"
            pinned_file.write_bytes(b"onnx-data")
            pinned_hash = hashlib.sha256(b"onnx-data").hexdigest()
            manifest = {
                "schema_version": "1.0.0",
                "models": [
                    {
                        "id": "unpinned-model",
                        "license": "MIT",
                        "files": [{"target_path": ".local/missing.onnx", "sha256": "PENDING_OWNER_PIN"}],
                    },
                    {
                        "id": "pinned-model",
                        "license": "Apache-2.0",
                        "files": [{"target_path": ".local/pinned.onnx", "sha256": pinned_hash}],
                    },
                ],
            }
            (assets_dir / "voice-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

            report = run_doctor(root, env={"GEMINI_API_KEY": fake_secret})
            serialized = json.dumps(report)
            self.assertTrue(report["ok"])
            self.assertEqual(report["checks"]["oriel_binary"]["status"], "ok")
            self.assertTrue(report["checks"]["oriel_binary"]["verified"])
            self.assertTrue(report["checks"]["cloud_api_keys"]["available"]["GEMINI_API_KEY"])
            self.assertFalse(report["checks"]["cloud_api_keys"]["available"]["OPENAI_API_KEY"])
            self.assertNotIn(fake_secret, serialized)
            self.assertNotIn("TESTSECRET", serialized)
            self.assertNotIn("comet", serialized.lower())
            self.assertNotIn("codex", serialized.lower())
            self.assertNotIn("lmstudio", serialized.lower())
            mf_files = report["checks"]["voice_manifest"]["files"]
            self.assertEqual(mf_files[0]["status"], "pending_owner_pin")
            self.assertEqual(mf_files[1]["status"], "verified")

            # Tampered oriel binary fails doctor.
            exe.write_bytes(b"tampered")
            bad_report = run_doctor(root, env={})
            self.assertFalse(bad_report["ok"])
            self.assertEqual(bad_report["checks"]["oriel_binary"]["status"], "fail")

            # CLI --json works and returns non-zero on tampered binary.
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = doctor_main(["--json", "--root", str(root)])
            self.assertEqual(code, 1)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["schema"], "zero.doctor.v2")


if __name__ == "__main__":
    unittest.main()

"""Offline tests for zero_core.{planner,skills,executor,app}."""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from zero_core.app import run_doctor, run_dry_run, run_replay
from zero_core.delta_prompt import DeltaPromptCompiler
from zero_core.executor import SingleExecutor
from zero_core.planner import DripFeedRouter, PlannerError, call_provider, parse_micro_plan
from zero_core.platform_adapter import ActionResult, ActionStep, MockDesktopAdapter, RiskTier
from zero_core.provdom import UNTRUSTED_SCREEN, USER_FINAL
from zero_core.scenes import normalize_scene
from zero_core.skills import SkillCache
from zero_core.spend import BudgetExceeded, SpendLedger
from zero_core.telemetry import TelemetryLog
from zero_core.undo import UndoLedger


def _raw_scene(
    *, frame_seq: int = 1, window_id: str = "w1", app_name: str = "DemoApp",
    elements: list[dict] | None = None, sparse: bool = False,
) -> dict:
    if elements is None:
        if sparse:
            elements = [{"n": 1, "role": "AXImage", "label": "Canvas", "x": 0, "y": 0, "w": 640, "h": 480, "enabled": True}]
        else:
            elements = [
                {"n": 1, "role": "AXButton", "label": "Save", "x": 40, "y": 40, "w": 80, "h": 30, "enabled": True},
                {"n": 2, "role": "AXTextField", "label": "Draft", "value": "old", "x": 40, "y": 90, "w": 240, "h": 30, "enabled": True},
                {"n": 3, "role": "AXButton", "label": "Send", "x": 140, "y": 40, "w": 80, "h": 30, "enabled": True},
            ]
    return {
        "schema": "zero.ax.raw.v1", "table": f"t_{frame_seq}", "frame_seq": frame_seq,
        "coordinate_space": "screen_points", "window_id": window_id, "inventory_complete": not sparse,
        "display": {"points": [1280, 720], "pixels": [2560, 1440], "scale": 2.0, "index": 0},
        "app": {"frontmost": True, "name": app_name},
        "focus": {"frontmost": True, "window": window_id, "element": 2},
        "elements": elements,
    }


class _NormMockAdapter(MockDesktopAdapter):
    """MockDesktopAdapter emitting zero.ax.raw.v1 dicts compatible with normalize_scene."""

    def __init__(self, scene: dict, *, hooks: dict | None = None) -> None:
        super().__init__(scene, roi_bytes=b"\x89PNG\r\n\x1a\nmock")
        self._hooks = hooks or {}

    def observe(self) -> dict:
        if "on_observe" in self._hooks:
            self._hooks["on_observe"](self)
        return copy.deepcopy(self._scene)

    def _find(self, target: int) -> dict | None:
        return next((e for e in self._scene.get("elements", ()) if e.get("n") == target), None)

    def act(self, step: ActionStep) -> ActionResult:
        res = super().act(step)
        if "after_act" in self._hooks:
            self._hooks["after_act"](self, step)
        return res

    def restore_undo(self, token) -> bool:
        ok = super().restore_undo(token)
        if "after_undo" in self._hooks:
            self._hooks["after_undo"](self, token)
        return ok


class _FakeResp:
    def __init__(self, status: int, body: bytes) -> None:
        self.status, self._body = status, body

    def read(self, n: int = -1) -> bytes:
        return self._body if n < 0 else self._body[:n]


class _FakeConn:
    def __init__(self, resp: _FakeResp, sink: list[dict]) -> None:
        self._resp, self._sink = resp, sink

    def request(self, method: str, path: str, body: bytes, headers: dict) -> None:
        self._sink.append({"method": method, "path": path, "body": json.loads(body), "headers": headers})

    def getresponse(self) -> _FakeResp:
        return self._resp

    def close(self) -> None:
        pass


class TestPlanner(unittest.TestCase):
    def test_parse_micro_plan_valid_and_tiers(self) -> None:
        raw = json.dumps({"steps": [
            {"action": "point", "target": 1},
            {"action": "type", "target": 2, "args": {"text": "hi"}},
            {"action": "send", "target": 3},
        ]})
        steps = parse_micro_plan(raw)
        self.assertEqual([s.risk_tier for s in steps], [
            RiskTier.READ_ONLY.value, RiskTier.REVERSIBLE_LOCAL.value, RiskTier.IRREVERSIBLE_EXTERNAL.value,
        ])

    def test_parse_micro_plan_rejects_bad_inputs(self) -> None:
        cases = [
            '{"steps":[]}',
            json.dumps({"steps": [{"action": "wait"}] * 7}),
            '{"steps":[{"action":"wait"}],"steps":[{"action":"skip"}]}',
            '{"steps":[{"action":"skip"}]} trailing',
            '{"steps":[{"action":"rm_rf"}]}',
            '{"steps":[{"action":"wait","extra":1}]}',
            'x' * 17000,
            '{"steps":[{"action":"focus","target":true}]}',
        ]
        for bad in cases:
            with self.subTest(bad=bad[:32]):
                with self.assertRaises(PlannerError):
                    parse_micro_plan(bad)

    def test_router_r0_r4_and_privacy_modes(self) -> None:
        comp = DeltaPromptCompiler()
        dense_pkt = comp.compile(normalize_scene(_raw_scene()), goal="Save", intent_epoch=1)
        sparse_pkt = DeltaPromptCompiler().compile(normalize_scene(_raw_scene(sparse=True)), goal="Click", intent_epoch=1)
        router = DripFeedRouter()
        self.assertEqual(router.select_rung(dense_pkt), ("R2", "gemini-3.5-flash-lite", "MINIMAL", False))
        self.assertEqual(router.select_rung(sparse_pkt), ("R3", "gemini-helium", "LOW", False))
        self.assertEqual(router.select_rung(dense_pkt, prior_failures=1), ("R3", "gemini-helium", "LOW", False))
        self.assertEqual(router.select_rung(dense_pkt, complexity_hint="multi_step"), ("R3", "gemini-helium", "LOW", False))
        self.assertEqual(router.select_rung(dense_pkt, prior_failures=2), ("R4", "gemini-4-neon", "MEDIUM", True))
        self.assertEqual(router.select_rung(dense_pkt, complexity_hint="hard"), ("R4", "gemini-4-neon", "MEDIUM", True))
        self.assertEqual(router.select_rung(dense_pkt, privacy_mode="local_only"), ("R1", "local", "MINIMAL", False))
        self.assertEqual(router.select_rung(sparse_pkt, privacy_mode="local_only"), ("R1", "local", "MINIMAL", False))

    def test_router_promotes_one_rung_and_strips_roi_in_text_only(self) -> None:
        calls: list[tuple[str, str, str | None]] = []

        def fake_transport(prov, model, system, prompt, **kw):
            calls.append((prov, model, kw.get("roi_image_b64")))
            if model == "gemini-3.5-flash-lite":
                return "not-json", {}
            return json.dumps({"steps": [{"action": "focus", "target": 2}], "rationale_code": "OK"}), {"input_tokens": 100}

        pkt = DeltaPromptCompiler().compile(normalize_scene(_raw_scene()), goal="Focus Draft", intent_epoch=1)
        router = DripFeedRouter(transport_fn=fake_transport)
        plan = router.plan(pkt, roi_image_b64="AAAA", privacy_mode="text_only")
        self.assertEqual(plan.rung, "R3")
        self.assertEqual(calls, [("gemini", "gemini-3.5-flash-lite", None), ("gemini", "gemini-helium", None)])

    def test_call_provider_gemini_headers_cache_and_ledger(self) -> None:
        sink: list[dict] = []
        payload = json.dumps({
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": '{"steps":[{"action":"wait"}]}'}]}}],
            "usageMetadata": {"promptTokenCount": 400, "candidatesTokenCount": 20, "thoughtsTokenCount": 5, "cachedContentTokenCount": 300},
        }).encode("utf-8")
        ledger = SpendLedger(cap_usd=1.0, now_utc=lambda: datetime(2027, 1, 15, tzinfo=timezone.utc))
        with patch("http.client.HTTPSConnection", return_value=_FakeConn(_FakeResp(200, payload), sink)):
            text, usage = call_provider(
                "gemini", "gemini-4-neon", "STATIC", "USER", key="test-key",  # fake-secret-fixture
                thinking_level="MEDIUM", cache_write_opt_out=True, roi_image_b64="QUJD", ledger=ledger,
            )
        self.assertIn("wait", text)
        self.assertEqual(usage["cached_tokens"], 300)
        self.assertEqual(sink[0]["headers"]["x-goog-cache-write-opt-out"], "true")
        self.assertEqual(sink[0]["body"]["generationConfig"]["thinkingConfig"]["thinkingLevel"], "MEDIUM")
        self.assertEqual(len(sink[0]["body"]["contents"][0]["parts"]), 2)
        self.assertGreater(ledger.spent_usd, 0.0)


class TestSkills(unittest.TestCase):
    def test_compile_after_3_varied_params_opt_in_and_stale_on_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = SkillCache(Path(tmp) / "skills.json", min_verifications=3)
            tpl = [{"action": "type", "role": "textfield", "label": "Draft", "args": {"text": "{body}"}}]
            pre = [{"role": "textfield", "label": "Draft", "enabled": True}]
            r1 = cache.record_verified_run("draft note", {"body": "a"}, "DemoApp", tpl, pre, user_opt_in=True)
            r2 = cache.record_verified_run("draft note", {"body": "b"}, "DemoApp", tpl, pre, user_opt_in=True)
            self.assertFalse(r1.compiled or r2.compiled)
            r3 = cache.record_verified_run("draft note", {"body": "c"}, "DemoApp", tpl, pre, user_opt_in=True)
            self.assertTrue(r3.compiled)
            cache.save()

            reloaded = SkillCache(Path(tmp) / "skills.json", min_verifications=3)
            reloaded.load()
            scene = normalize_scene(_raw_scene())
            hit = reloaded.match("draft note", {"body": "hello"}, scene)
            self.assertIsNotNone(hit)
            assert hit is not None
            self.assertEqual(hit[1][0].args["text"], "hello")
            self.assertEqual(hit[1][0].target, 2)

            mutated = normalize_scene(_raw_scene(elements=[
                {"n": 1, "role": "AXButton", "label": "Save", "x": 40, "y": 40, "w": 80, "h": 30, "enabled": True},
                {"n": 9, "role": "AXTextField", "label": "RenamedBox", "x": 40, "y": 90, "w": 240, "h": 30, "enabled": True},
            ]))
            self.assertIsNone(reloaded.match("draft note", {"body": "world"}, mutated))
            self.assertTrue(hit[0].stale)

    def test_rejects_pixel_coordinates_in_template(self) -> None:
        cache = SkillCache()
        with self.assertRaises(ValueError):
            cache.record_verified_run("bad", {"a": "1"}, "DemoApp", [{"action": "activate", "x": 10, "y": 20}], [])


class TestExecutor(unittest.TestCase):
    def test_midflight_modal_aborts_stale_zero_wrong_clicks(self) -> None:
        def after_act(ad: _NormMockAdapter, step: ActionStep) -> None:
            if step.action == "focus":
                ad._scene["elements"].append({"n": 99, "role": "AXDialog", "layer": "modal", "label": "Alert", "x": 10, "y": 10, "w": 300, "h": 200, "enabled": True})

        adapter = _NormMockAdapter(_raw_scene(), hooks={"after_act": after_act})
        plan_json = json.dumps({"steps": [
            {"action": "focus", "target": 2, "target_label": "Draft", "target_window_id": "w1"},
            {"action": "activate", "target": 1, "target_label": "Save", "target_window_id": "w1"},
        ]})
        router = DripFeedRouter(transport_fn=lambda *a, **k: (plan_json, {}))
        exec_ = SingleExecutor(adapter, router, telemetry=TelemetryLog())
        rep = exec_.run_goal("Focus Draft then Save")
        self.assertEqual(rep.outcome, "stale")
        self.assertEqual(rep.steps_executed, 1)
        self.assertEqual(rep.failure_code, "STALE_REF")

    def test_cover_and_reveal_and_escx2_stop(self) -> None:
        obs_count = [0]

        def on_observe(ad: _NormMockAdapter) -> None:
            obs_count[0] += 1
            if obs_count[0] == 2:
                ad._scene["frame_seq"] += 2  # external cover-and-reveal

        ad1 = _NormMockAdapter(_raw_scene(), hooks={"on_observe": on_observe})
        r1 = DripFeedRouter(transport_fn=lambda *a, **k: (json.dumps({"steps": [{"action": "activate", "target": 1}]}), {}))
        rep1 = SingleExecutor(ad1, r1).run_goal("Click Save")
        self.assertEqual(rep1.outcome, "stale")
        self.assertEqual(rep1.steps_executed, 0)

        ad2 = _NormMockAdapter(_raw_scene())
        ad2.inject_interrupt("USER_STOP")
        rep2 = SingleExecutor(ad2, r1).run_goal("Click Save")
        self.assertEqual(rep2.outcome, "stopped")
        self.assertEqual(rep2.failure_code, "USER_STOP")

    def test_cross_window_ref_and_provdom_and_confirmation_gate(self) -> None:
        ad = _NormMockAdapter(_raw_scene())
        r_cross = DripFeedRouter(transport_fn=lambda *a, **k: (json.dumps({"steps": [{"action": "activate", "target": 1, "target_window_id": "other_win"}]}), {}))
        self.assertEqual(SingleExecutor(ad, r_cross).run_goal("Click Save").failure_code, "STALE_REF_CROSS_WINDOW")

        r_inj = DripFeedRouter(transport_fn=lambda *a, **k: (json.dumps({"steps": [{"action": "send", "target": 3, "provenance": UNTRUSTED_SCREEN}]}), {}))
        rep_inj = SingleExecutor(ad, r_inj).run_goal("Send draft")
        self.assertEqual(rep_inj.outcome, "blocked")
        self.assertEqual(rep_inj.failure_code, "PROVDOM_BLOCKED")

        r_send = DripFeedRouter(transport_fn=lambda *a, **k: (json.dumps({"steps": [{"action": "send", "target": 3, "provenance": USER_FINAL}]}), {}))
        rep_refused = SingleExecutor(ad, r_send, confirmation_cb=lambda req: "wrong").run_goal("Send draft")
        self.assertEqual(rep_refused.outcome, "needs_confirmation")
        self.assertEqual(rep_refused.steps_executed, 0)
        assert rep_refused.confirmation is not None
        self.assertEqual(rep_refused.confirmation.timeout_s, 45.0)
        self.assertEqual(rep_refused.confirmation.default_focus, "cancel")

        rep_ok = SingleExecutor(ad, r_send, confirmation_cb=lambda req: req.single_use_token).run_goal("Send draft")
        self.assertEqual(rep_ok.outcome, "unverified")  # no evidence for this mock dispatch
        self.assertEqual(rep_ok.steps_executed, 1)

    def test_instant_undo_under_100ms(self) -> None:
        ad = _NormMockAdapter(_raw_scene())
        undo = UndoLedger()
        r = DripFeedRouter(transport_fn=lambda *a, **k: (json.dumps({"steps": [
            {"action": "type", "target": 2, "args": {"text": "new draft"}, "expected_postcondition": {"value": "new draft"}},
        ]}), {}))
        ex = SingleExecutor(ad, r, undo_ledger=undo)
        rep1 = ex.run_goal("Type new draft")
        self.assertEqual(rep1.outcome, "observed")
        self.assertTrue(rep1.undo_token_id)
        rep2 = ex.run_goal("undo that")
        self.assertEqual(rep2.outcome, "undone")
        self.assertEqual(rep2.rung, "R0")
        self.assertEqual(rep2.cost_usd, 0.0)
        self.assertLess(rep2.t0_t3_ms, 100.0)
        self.assertEqual(ad._find(2)["value"], "old")

    def test_skill_cache_execution_and_budget_cap(self) -> None:
        ad = _NormMockAdapter(_raw_scene())
        cache = SkillCache(min_verifications=3)
        tpl = [{"action": "type", "role": "textfield", "label": "Draft", "args": {"text": "{body}"}}]
        pre = [{"role": "textfield", "label": "Draft", "enabled": True}]
        for b in ("1", "2", "3"):
            cache.record_verified_run("write draft", {"body": b}, "DemoApp", tpl, pre, user_opt_in=True)
        ex = SingleExecutor(ad, None, skill_cache=cache)
        rep = ex.run_goal("write draft", intent_params={"body": "compiled!"})
        self.assertEqual(rep.outcome, "observed")
        self.assertTrue(rep.skill_used)
        self.assertEqual(rep.rung, "R0")
        self.assertEqual(ad._find(2)["value"], "compiled!")

        # Budget cap
        def over_budget(*a, **k):
            raise BudgetExceeded("cap")

        rep_cap = SingleExecutor(ad, DripFeedRouter(transport_fn=over_budget)).run_goal("something else")
        self.assertEqual(rep_cap.outcome, "budget_capped")
        self.assertEqual(rep_cap.failure_code, "BUDGET_CAPPED")

    def test_prefetch_readonly_and_sensitive_window(self) -> None:
        ad = _NormMockAdapter(_raw_scene())
        ex = SingleExecutor(ad, None)
        s1, d1 = ex.prefetch_readonly()
        self.assertIsNone(d1)
        ad._scene["frame_seq"] = 2
        ad._scene["elements"][1]["value"] = "changed"
        _, d2 = ex.prefetch_readonly()
        self.assertIsNotNone(d2)
        assert d2 is not None
        self.assertTrue(d2.changed)
        ad.set_sensitive(True)
        self.assertEqual(ex.run_goal("Read secret").outcome, "blocked")


class TestAppCLI(unittest.TestCase):
    def test_dry_run_doctor_and_cli_subprocess(self) -> None:
        dry = run_dry_run()
        self.assertEqual(dry["mode"], "dry_run")
        self.assertEqual(dry["network_calls"], 0)
        doc = run_doctor()
        self.assertFalse(doc["mic_opened"])
        self.assertFalse(doc["desktop_opened"])
        code, _ = run_replay()
        self.assertIn(code, (0, 2))
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "zero_core.app", "--dry-run"],
            capture_output=True, text=True, check=True,
        )
        out = json.loads(proc.stdout)
        self.assertEqual(out["mode"], "dry_run")


if __name__ == "__main__":
    unittest.main()

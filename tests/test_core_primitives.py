"""Unit tests for SpendLedger, TelemetryLog, UndoLedger, and PlatformAdapter."""
from datetime import date, datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from zero_core.platform_adapter import (
    ActionStep, ConfirmationRequest, MockDesktopAdapter, RiskTier,
)
from zero_core.spend import (
    BudgetExceeded, MODEL_PRICING, SpendLedger, estimate_cost, register_model,
)
from zero_core.telemetry import ALLOWED_KEYS, FAILURE_CODES, TelemetryLog
from zero_core.undo import UndoLedger


class SpendTests(unittest.TestCase):
    def test_jan1_and_jan12_pricing_cliffs(self):
        # gemini-3.8-flash doubles starting 2027-01-01.
        before_j1 = estimate_cost("gemini-3.8-flash", input_tokens=1_000_000, output_tokens=1_000_000,
                                  at_date=date(2026, 12, 31))
        on_j1 = estimate_cost("gemini-3.8-flash", input_tokens=1_000_000, output_tokens=1_000_000,
                              at_date=date(2027, 1, 1))
        self.assertAlmostEqual(before_j1, 0.75 + 3.75, places=6)
        self.assertAlmostEqual(on_j1, 1.50 + 7.50, places=6)

        # gemini-helium & gemini-4-neon charge 1.25x on uncached input starting 2027-01-12 unless opted out.
        for model, inp, out, cache in (("gemini-helium", 1.50, 7.50, 0.075), ("gemini-4-neon", 3.00, 15.00, 0.15)):
            before_j12 = estimate_cost(model, input_tokens=1_000_000, output_tokens=0,
                                       cached_tokens=200_000, at_date=date(2027, 1, 11))
            on_j12 = estimate_cost(model, input_tokens=1_000_000, output_tokens=0,
                                   cached_tokens=200_000, at_date=date(2027, 1, 12))
            opt_out = estimate_cost(model, input_tokens=1_000_000, output_tokens=0,
                                    cached_tokens=200_000, cache_write_opt_out=True, at_date=date(2027, 1, 12))
            self.assertAlmostEqual(before_j12, 0.8 * inp + 0.2 * cache, places=6)
            self.assertAlmostEqual(on_j12, 0.8 * inp * 1.25 + 0.2 * cache, places=6)
            self.assertAlmostEqual(opt_out, before_j12, places=6)
        self.assertEqual(estimate_cost("local", input_tokens=100_000, output_tokens=50_000), 0.0)

    def test_safety_buffer_retries_and_register_model(self):
        with self.assertRaises(ValueError):
            SpendLedger(cap_usd=5.0, max_retries=1)
        ledger = SpendLedger(cap_usd=10.0, safety_buffer=0.20,
                             now_utc=lambda: datetime(2026, 12, 22, tzinfo=timezone.utc))
        self.assertAlmostEqual(ledger.effective_cap_usd, 8.0, places=6)
        with self.assertRaises(BudgetExceeded):
            ledger.reserve("gemini-4-neon", 3_000_000, 0)  # $9 > $8 effective cap
        rid = ledger.reserve("gemini-3.5-flash-lite", 1_000_000, 0)
        rec = ledger.commit(rid, input_tokens=1_000_000, output_tokens=0, cached_tokens=500_000)
        self.assertAlmostEqual(rec.cost_usd, 0.165, places=6)
        summary = ledger.summary()
        self.assertEqual(summary["calls"], 1)
        self.assertAlmostEqual(summary["cache_hit_ratio"], 0.5, places=6)
        self.assertEqual(summary["reserved_usd"], 0.0)

        rid2 = ledger.reserve("gemini-helium", 100_000, 10_000)
        ledger.release(rid2, billed_on_timeout=True)
        self.assertEqual(ledger.summary()["calls"], 2)
        self.assertGreater(ledger.spent_usd, rec.cost_usd)

        register_model("test-custom-model", input=1.0, output=2.0, cached_read=0.1, family="custom")
        try:
            self.assertAlmostEqual(
                estimate_cost("test-custom-model", input_tokens=1_000_000, output_tokens=1_000_000), 3.0, places=6
            )
        finally:
            MODEL_PRICING.pop("test-custom-model", None)


class TelemetryTests(unittest.TestCase):
    def test_leak_refusal_and_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "diag.jsonl"
            log = TelemetryLog(path)
            self.assertIn("provenance_tag", ALLOWED_KEYS)
            self.assertIn("PROVDOM_BLOCKED", FAILURE_CODES)
            for bad in (
                {"transcript": "hello"},
                {"event": "contains spaces"},
                {"event": "x" * 65},
                {"model": "sk-proj-fakekeyvalue123"},  # fake-secret-fixture
                {"model": "AIzaSyFakeKeyFixtureValue"},  # fake-secret-fixture
                {"failure_code": "MADE_UP"},
            ):
                with self.assertRaises(ValueError):
                    log.record(**bad)
            log.record(event="turn", t0_t1_ms=100, failure_code="NONE", provenance_tag="[REPLAY]")
            log.record(event="turn", t0_t1_ms=200, failure_code="STALE_REF")
            log.record(event="turn", t0_t1_ms=300, failure_code="STALE_REF")
            self.assertEqual(log.cluster_failures(), {"STALE_REF": 2})
            self.assertEqual(log.latency_stats("t0_t1_ms"), {"n": 3, "p50": 200.0, "p95": 300.0, "failures": 2})
            lines = path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 3)
            self.assertEqual(json.loads(lines[0])["provenance_tag"], "[REPLAY]")


class UndoAndAdapterTests(unittest.TestCase):
    def test_undo_ledger_and_mock_adapter(self):
        ledger = UndoLedger(maxlen=2)
        empty = ledger.undo_last(lambda t: True)
        self.assertFalse(empty.ok)
        self.assertEqual(empty.reason, "empty")

        adapter = MockDesktopAdapter()
        self.assertFalse(adapter.is_sensitive_window())
        res = adapter.act(ActionStep(action="type", target=2, args={"text": "hello"}))
        self.assertTrue(res.ok)
        self.assertEqual(res.undo_state, {"id": 2, "value": ""})
        tok = ledger.record("draft_text", "el:2", res.undo_state)
        self.assertEqual(adapter.observe()["elements"][1]["value"], "hello")

        undo_res = ledger.undo_last(
            adapter.restore_undo,
            verify_fn=lambda t: adapter.observe()["elements"][1]["value"] == "",
        )
        self.assertTrue(undo_res.ok)
        self.assertTrue(undo_res.verified)
        self.assertEqual(undo_res.token_id, tok.token_id)

        # Window geometry and focus undo + interruption + ROI + sensitive window.
        g_res = adapter.act(ActionStep(action="move_window", target=1, args={"bounds": [0, 0, 50, 20]}))
        g_tok = ledger.record("window_geometry", "el:1", g_res.undo_state)
        self.assertTrue(adapter.restore_undo(g_tok))
        self.assertEqual(adapter.observe()["elements"][0]["bounds"], [100, 100, 80, 32])

        adapter.inject_interrupt("USER_TAKEOVER")
        stopped = adapter.act(ActionStep(action="activate", target=1))
        self.assertFalse(stopped.ok)
        self.assertEqual(stopped.code, "USER_TAKEOVER")
        self.assertEqual(adapter.crop_roi((0, 0, 100, 100)), b"MOCKPNG")
        self.assertEqual(adapter.roi_requests, [(0, 0, 100, 100)])

        adapter.set_sensitive(True)
        self.assertTrue(adapter.is_sensitive_window())
        req = ConfirmationRequest("r1", "Send email", "Send", single_use_token="t1")
        self.assertEqual(req.timeout_s, 45.0)
        self.assertEqual(req.default_focus, "cancel")
        self.assertEqual(RiskTier.READ_ONLY.value, "read_only")

        # Irreversible token refused; maxlen bounded.
        ledger.record("connector", "c1", {"a": 1})
        ledger.record("connector", "c2", {"a": 2})
        ledger.record("connector", "c3", {"a": 3}, reversible=False)
        self.assertEqual(len(ledger), 2)
        irrev = ledger.undo_last(lambda t: True)
        self.assertFalse(irrev.ok)
        self.assertEqual(irrev.reason, "irreversible")

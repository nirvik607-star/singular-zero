import unittest
from unittest.mock import patch

from evaluation.paired import pair, Meter, LIMIT
from evaluation.providers import ProviderError


class Budget(unittest.TestCase):
    def test_no_repeat_or_fallback(self):
        rows = []
        with patch("evaluation.paired.request", side_effect=ProviderError("http_429")) as api:
            self.assertEqual(pair("gemini", "gemini-3.8-flash", key="fixture", spacing=0,
                                  emit=rows.append), 2)
        api.assert_called_once()
        self.assertEqual(rows[-1]["calls"], 1)
        self.assertFalse(rows[-1]["complete"])
        self.assertNotIn("fixture", str(rows))

    def test_budget_and_usage(self):
        meter = Meter("gemini", "gemini-3.8-flash", "fixture", 0)
        with patch("evaluation.paired.request", return_value=("{}", {"input_tokens": 4,
                                                                    "output_tokens": 6})) as api:
            for _ in range(LIMIT):
                meter.invoke("rules", "task")
            with self.assertRaises(ProviderError):
                meter.invoke("rules", "task")
        self.assertEqual(api.call_count, 18)
        self.assertEqual(meter.usage, dict(input_tokens=72, output_tokens=108))

    def test_full_run_with_fake_provider(self):
        rows = []
        def reply(provider, model, system, prompt, key):
            target = 4 if '"Close panel"' in prompt else 8
            return ('{"action":"activate","target":%d}' % target, dict(input_tokens=1, output_tokens=1))
        with patch("evaluation.paired.request", side_effect=reply):
            self.assertEqual(pair("gemini", "gemini-3.8-flash", spacing=0, emit=rows.append), 1)
        self.assertEqual(rows[-1]["calls"], 18)
        self.assertTrue(rows[-1]["complete"])
        self.assertEqual([row["result"] for row in rows if row.get("case") == "two_turns"],
                         ["observed", "observed"])
        self.assertIn("estimated_cost_usd", rows[-1])
        self.assertEqual(rows[-1]["cached_tokens"], 0)

    def test_budget_cap_and_cost_reporting(self):
        rows = []
        def reply(provider, model, system, prompt, **kwargs):
            self.assertEqual(kwargs.get("thinking_level"), "MINIMAL")
            self.assertIsNotNone(kwargs.get("ledger"))
            ledger = kwargs["ledger"]
            rid = ledger.reserve(model, 200, 64)
            ledger.commit(rid, input_tokens=200, output_tokens=20, cached_tokens=150)
            return ('{"action":"ask","target":0}', dict(input_tokens=200, output_tokens=20, cached_tokens=150))
        with patch("evaluation.paired.request", side_effect=reply):
            code = pair("gemini", "gemini-helium", spacing=0, emit=rows.append,
                        thinking_level="MINIMAL", budget_usd=1.0)
        self.assertEqual(code, 1)
        self.assertEqual(rows[-1]["calls"], 16)
        self.assertTrue(rows[-1]["complete"])
        self.assertEqual(rows[-1]["cached_tokens"], 16 * 150)
        self.assertGreater(rows[-1]["estimated_cost_usd"], 0.0)

        capped_rows = []
        with patch("evaluation.paired.request") as api:
            from zero_core.spend import BudgetExceeded
            api.side_effect = BudgetExceeded("budget_exceeded")
            code = pair("gemini", "gemini-helium", spacing=0, emit=capped_rows.append, budget_usd=0.001)
        self.assertEqual(code, 2)
        api.assert_called_once()
        self.assertEqual(capped_rows[-1]["error"], "budget_exceeded")


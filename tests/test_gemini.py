import json
import unittest
from unittest.mock import patch

from evaluation.providers import request


class Gemini(unittest.TestCase):
    def test_google_request_and_usage(self):
        answer = '{"action":"point","target":2}'
        with patch("http.client.HTTPSConnection") as factory:
            conn = factory.return_value
            response = conn.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps({
                "candidates": [{"finishReason": "STOP", "content": {"parts": [
                    {"thought": True, "text": "ignored"}, {"text": answer}]}}],
                "usageMetadata": {"promptTokenCount": 131, "candidatesTokenCount": 11,
                                  "thoughtsTokenCount": 8, "totalTokenCount": 150}
            }).encode()
            text, usage = request("gemini", "gemini-3.8-flash", "rule", "fixture", key="fake-key")
            self.assertEqual(text, answer)
            self.assertEqual(usage, dict(input_tokens=131, output_tokens=19, thinking_tokens=8))
            factory.assert_called_once_with("generativelanguage.googleapis.com", timeout=30)
            _, path, body, headers = conn.request.call_args.args
            self.assertEqual(path, "/v1beta/models/gemini-3.8-flash:generateContent")
            self.assertEqual(headers["x-goog-api-key"], "fake-key")
            self.assertNotIn("fake-key", str(body))
            self.assertEqual(json.loads(body)["generationConfig"]["thinkingConfig"]["thinkingLevel"], "LOW")
            with self.assertRaises(ValueError):
                request("gemini", "../wrong", "rule", "fixture", key="fake-key")
            self.assertEqual(conn.request.call_count, 1)

    def test_refuse_truncation_and_redirect(self):
        with patch("http.client.HTTPSConnection") as factory:
            response = factory.return_value.getresponse.return_value
            response.read.return_value = b'{"candidates":[{"finishReason":"MAX_TOKENS"}]}'
            for status in (200, 302, 429):
                response.status = status
                with self.assertRaises(ValueError):
                    request("gemini", "gemini-3.8-flash", "rule", "fixture", key="fixture")
            self.assertEqual(factory.return_value.request.call_count, 3)

    def test_models_cached_tokens_and_opt_out(self):
        from zero_core.spend import BudgetExceeded, SpendLedger
        answer = '{"action":"ask","target":0}'
        for model in ("gemini-helium", "gemini-3.5-flash-lite", "gemini-4-neon"):
            ledger = SpendLedger(cap_usd=1.0)
            with patch("http.client.HTTPSConnection") as factory:
                conn = factory.return_value
                response = conn.getresponse.return_value
                response.status = 200
                response.read.return_value = json.dumps({
                    "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": answer}]}}],
                    "usageMetadata": {"promptTokenCount": 1000, "cachedContentTokenCount": 800,
                                      "candidatesTokenCount": 20, "thoughtsTokenCount": 5}
                }).encode()
                text, usage = request("gemini", model, "rule", "fixture", key="fake-key",
                                      thinking_level="HIGH", cache_write_opt_out=True,
                                      max_output_tokens=128, ledger=ledger)
                self.assertEqual(text, answer)
                self.assertEqual(usage, dict(input_tokens=1000, cached_tokens=800,
                                             output_tokens=25, thinking_tokens=5))
                _, path, body, headers = conn.request.call_args.args
                self.assertEqual(path, f"/v1beta/models/{model}:generateContent")
                self.assertEqual(headers.get("x-goog-cache-write-opt-out"), "true")
                cfg = json.loads(body)["generationConfig"]
                self.assertEqual(cfg["thinkingConfig"]["thinkingLevel"], "HIGH")
                self.assertEqual(cfg["maxOutputTokens"], 128)
                self.assertEqual(ledger.summary()["calls"], 1)
                self.assertGreater(ledger.spent_usd, 0.0)
                self.assertEqual(ledger.reserved_usd, 0.0)

        tight = SpendLedger(cap_usd=0.00001)
        with patch("http.client.HTTPSConnection") as factory:
            with self.assertRaises(BudgetExceeded):
                request("gemini", "gemini-4-neon", "rule", "fixture", key="fake-key", ledger=tight)
            factory.assert_not_called()


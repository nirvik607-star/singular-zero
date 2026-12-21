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

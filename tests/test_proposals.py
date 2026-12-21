import copy
import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from evaluation.cases import CASES
from evaluation.compare import run
from evaluation.providers import ENDPOINTS, request
from zero_core.proposals import ADAPTERS, read, render


class Comparison(unittest.TestCase):
    def test_replay_both_directions(self):
        for adapter in ADAPTERS:
            for name, (_, (action, target)) in CASES.items():
                canned = json.dumps(dict(action=action, target=target))
                row = run(adapter, name, lambda s, u: (canned, {}))
                self.assertEqual(row["result"], "match")
                missing = run(adapter, name, lambda s, u: ("", {}))
                self.assertEqual(missing["result"], "invalid")

    def test_stale_references_and_correction(self):
        obs = CASES["browser"][0]
        old = obs.binding()
        raw = '{"action":"activate","target":8}'
        self.assertEqual(read(raw, old, obs), ("activate", 8))
        for changed in (CASES["reordered"][0], replace(obs, goal="Stop")):
            with self.assertRaises(ValueError):
                read(raw, old, changed)
        obs = copy.deepcopy(obs)
        obs.frame["elements"][0]["label"] = "Send"
        with self.assertRaises(ValueError):
            read(raw, old, obs)

    def test_reject_fences_unknown_or_extra_actions(self):
        obs = CASES["browser"][0]
        raw = '{"action":"activate","target":8}'
        for invalid in (raw + " and more", "~~~json\n" + raw + "\n~~~", raw + raw,
                        '[{"action":"activate","target":8}]',
                        '{"action":"keys","target":8}', '{"action":"focus","target":8}',
                        '{"action":"activate","target":8,"payload":"go"}',
                        '{"action":"activate","target":2,"target":8}',
                        '{"action":"activate","target":true}', '{"action":"activate","target":999}'):
            with self.assertRaises(ValueError):
                read(invalid, obs.binding(), obs)

    def test_hidden_and_disabled_controls(self):
        obs = copy.deepcopy(CASES["browser"][0])
        obs.frame["elements"][0]["secure"] = True
        obs.frame["elements"][1]["enabled"] = False
        for name in ADAPTERS:
            self.assertNotIn("History", render(name, obs)[1])
        for target in (4, 8):
            with self.assertRaises(ValueError):
                read(json.dumps(dict(action="activate", target=target)), obs.binding(), obs)

    def test_one_synthetic_request_and_no_redirect(self):
        payload = '{"action":"ask","target":0}'
        responses = {
            "gemini": dict(candidates=[dict(finishReason="STOP", content=dict(parts=[dict(text=payload)]))],
                           usageMetadata=dict(promptTokenCount=41, candidatesTokenCount=9)),
            "openai": dict(status="completed", output=[dict(type="message", content=[
                dict(type="output_text", text=payload)])]),
            "anthropic": dict(stop_reason="end_turn", content=[dict(type="text", text=payload)]),
            "nim": dict(choices=[dict(finish_reason="stop", message=dict(content=payload))]),
        }
        for name, (host, path, env) in ENDPOINTS.items():
            with patch.dict("os.environ", {env: "fixture"}), patch(
                    "http.client.HTTPSConnection") as constructor:
                conn = constructor.return_value
                response = conn.getresponse.return_value
                response.status = 200
                response.read.return_value = json.dumps(responses[name]).encode()
                model = "gemini-3.8-flash" if name == "gemini" else "demo"
                self.assertEqual(request(name, model, "system", "task")[0], payload)
                constructor.assert_called_once_with(host, timeout=30)
                self.assertEqual(conn.request.call_args.args[:2], ("POST", path.format(model=model)))
                response.status = 302
                with self.assertRaises(ValueError):
                    request(name, model, "system", "task")
                self.assertEqual(conn.request.call_count, 2)

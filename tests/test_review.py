import unittest
from math import nan, inf
from zero_core.executor import _check_post
from zero_core.platform_adapter import ActionStep
from zero_core.spend import SpendLedger
from zero_core.app import _synthetic_raw_scene
from zero_core.scenes import normalize_scene
from zero_core.planner import parse_micro_plan, PlannerError


class Review(unittest.TestCase):
    def test_empty_and_invented_evidence(self):
        scene = normalize_scene(_synthetic_raw_scene())
        for post in ({}, {"success": True}, {"target": 1}, {"value": "not there"}):
            self.assertFalse(_check_post(ActionStep("activate", 1, expected_postcondition=post), scene))
        self.assertTrue(_check_post(ActionStep("focus", 2, expected_postcondition={"focus_element": 2}), scene))

    def test_spend(self):
        for cap in (nan, inf, -1):
            with self.assertRaises(ValueError):
                SpendLedger(cap_usd=cap)
        self.assertEqual(SpendLedger(cap_usd=0.5).effective_cap_usd, .4)

    def test_model_cannot_supply_confirmation(self):
        with self.assertRaises(PlannerError):
            parse_micro_plan('{"steps":[{"action":"activate","target":2,"args":{"confirmed_token":true}}]}')
        self.assertEqual(parse_micro_plan('{"steps":[{"action":"scroll","target":2}]}')[0].target, 2)

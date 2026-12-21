"""Recording-only integration probes. No runtime, credentials or native input."""
import unittest
from unittest.mock import Mock

from evaluation.cases import CASES
from evaluation.compare import run
from evaluation.loop_trial import run_trial
from zero_core.proposals import ADAPTERS
from zero_core.revisions import Revisions, Revoked


class LoopTrial(unittest.TestCase):
    def test_interleaved_publications_on_real_comparison_path(self):
        first = CASES["browser"][0]
        revision = Revisions(first)
        answer = '{"action":"activate","target":8}'

        def delayed(system, prompt):
            revision.publish(CASES["reordered"][0])
            revision.publish(first)
            return answer, {}

        for adapter in ADAPTERS:
            self.assertEqual(run(adapter, "browser", delayed, revisions=revision)["result"], "stale")
        previous, _ = revision.begin()
        current, _ = revision.begin()
        with self.assertRaises(Revoked):
            revision.consume(previous, answer)
        self.assertEqual(revision.consume(current, answer), ("activate", 8))
        with self.assertRaises(Revoked):
            revision.consume(current, answer)
        self.assertEqual(run("jump", "browser", None, revisions=revision)["result"], "disabled")
        with self.assertRaises(Revoked):
            revision.begin()

    def test_each_turn_receives_the_new_view(self):
        for adapter in ADAPTERS:
            choose = Mock(side_effect=['{"action":"activate","target":8}',
                                       '{"action":"activate","target":4}'])
            result = run_trial(adapter, "two_turns", choose)
            self.assertEqual((result.outcome, result.recorded, result.proposals), ("observed", 2, 2))
            self.assertIn('"Audio tools"', choose.call_args_list[0].args[1])
            self.assertIn('"Meter"', choose.call_args_list[1].args[1])
            self.assertNotIn('"Audio tools"', choose.call_args_list[1].args[1])
            wrong = Mock(return_value='{"action":"activate","target":4}')
            self.assertEqual(run_trial(adapter, "two_turns", wrong).outcome, "wrong")
            wrong.assert_called_once()
            disabled = Mock(side_effect=AssertionError("planner was enabled"))
            self.assertEqual(run_trial(adapter, "disabled", disabled).recorded, 0)
            disabled.assert_not_called()
            offline = Mock(side_effect=OSError("no service"))
            result = run_trial(adapter, "steady", offline)
            self.assertEqual((result.outcome, result.recorded), ("provider_error", 0))
            offline.assert_called_once()

    def test_screen_can_change_then_return_while_planning(self):
        for adapter in ADAPTERS:
            with self.subTest(adapter):
                result = run_trial(adapter, "cover_return")
                self.assertEqual((result.outcome, result.recorded), ("stale", 0))
                steady = run_trial(adapter, "steady")
                self.assertEqual((steady.outcome, steady.recorded), ("observed", 1))

    def test_unverified_and_interrupted(self):
        for adapter in ADAPTERS:
            for case, outcome, recorded in [
                ("no_change", "unverified", 1), ("wrong_change", "unverified", 1),
                ("lost_evidence", "unverified", 1), ("cancel", "stopped", 0),
                ("corrected", "stale", 0), ("unknown_tool", "invalid", 0),
                ("disabled", "disabled", 0), ("takeover", "stopped", 0),
                ("reused_id", "stale", 0), ("false_done", "unverified", 0),
            ]:
                with self.subTest(adapter=adapter, case=case):
                    result = run_trial(adapter, case)
                    self.assertEqual((result.outcome, result.recorded), (outcome, recorded))
                    if case == "disabled":
                        self.assertEqual(result.proposals, 0)

    def test_reobserve_between_actions(self):
        for adapter in ADAPTERS:
            result = run_trial(adapter, "two_turns")
            self.assertEqual((result.outcome, result.recorded), ("observed", 2))
            result = run_trial(adapter, "new_dialog")
            self.assertEqual((result.outcome, result.recorded), ("stale", 1))

    def test_queued_action_must_be_rebound(self):
        result = run_trial("localdive", "queued")
        self.assertEqual((result.outcome, result.recorded, result.proposals), ("stale", 1, 1))

    def test_claim_does_not_override_independent_evidence(self):
        result = run_trial("localdive", "wrong_change")
        self.assertEqual(result.native, "done")
        self.assertEqual(result.outcome, "unverified")

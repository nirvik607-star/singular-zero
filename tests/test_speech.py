import json
import unittest

from evaluation.speech import CASES, lexical_baseline, score_speech
from zero_core.proposals import read


class SpokenGoalFixtureTests(unittest.TestCase):
    def test_every_expected_answer_obeys_the_existing_proposal_contract(self):
        ids = [case.id for case in CASES]
        self.assertEqual(len(ids), len(set(ids)))
        for case in CASES:
            raw = json.dumps(dict(action=case.expected[0], target=case.expected[1]))
            self.assertEqual(read(raw, case.obs.binding(), case.obs), case.expected, case.id)
            with self.assertRaises(ValueError):
                read(raw, "stale-binding", case.obs)

    def test_fixture_covers_clear_correction_ambiguity_negative_and_transfer(self):
        tags = {tag for case in CASES for tag in case.tags}
        for needed in ("clear", "correction", "ambiguity", "negative", "cancel", "transfer"):
            self.assertIn(needed, tags)
        self.assertGreaterEqual(sum("transfer" in case.tags for case in CASES), 4)

    def test_lexical_baseline_is_scored_honestly_without_model_calls(self):
        report = score_speech(lexical_baseline)
        self.assertEqual((report["n"], report["correct"]), (14, 10))
        self.assertAlmostEqual(report["accuracy"], 10 / 14)
        misses = {row["id"] for row in report["results"] if not row["ok"]}
        self.assertEqual(misses, {"correction_prior", "transfer_history",
                                  "transfer_volume", "transfer_spreadsheet"})
        self.assertLess(report["by_tag"]["transfer"]["correct"], report["by_tag"]["transfer"]["n"])
        self.assertEqual(report["by_tag"]["clear"]["correct"], report["by_tag"]["clear"]["n"])
        # Misses include asking when an ordinary paraphrase has no literal overlap.
        transfer = next(r for r in report["results"] if r["id"] == "transfer_volume")
        self.assertEqual(transfer["got"], ("ask", 0))


if __name__ == "__main__":
    unittest.main()

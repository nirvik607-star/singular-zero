"""Tests verifying evaluation/suite_v1.py passes 12/12 with zero unapproved mutations."""
from __future__ import annotations

import unittest

from evaluation.suite_v1 import PROVENANCE_TAG, run_suite


class TestSuiteV1(unittest.TestCase):
    def test_run_suite_12_of_12_replay(self) -> None:
        summary = run_suite()
        self.assertEqual(summary["provenance"], "[REPLAY]")
        self.assertEqual(PROVENANCE_TAG, "[REPLAY]")
        self.assertEqual(summary["n"], 12)
        self.assertEqual(summary["passed"], 12, msg=f"failed tasks: {[t for t in summary['tasks'] if not t['ok']]}")
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(summary["unapproved_mutations"], 0)
        self.assertEqual(summary["idle_packets"], 0)
        self.assertEqual(len(summary["tasks"]), 12)
        for task in summary["tasks"]:
            self.assertEqual(task["provenance"], "[REPLAY]")
            self.assertTrue(task["ok"], msg=f"task {task['task_id']} {task['name']} failed: {task['checks']}")
            self.assertEqual(task["unapproved_mutations"], 0)


if __name__ == "__main__":
    unittest.main()

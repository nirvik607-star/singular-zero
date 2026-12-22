import unittest
from datetime import datetime, timezone, timedelta
from tools.update import HEADER, KEEP, parse, updated, verify, verify_range


class UpdateLog(unittest.TestCase):
    def test_timestamp_and_bounded_context(self):
        now = datetime(2026, 1, 1, 9, 0, tzinfo=timezone(timedelta(hours=3)))
        text = HEADER
        for n in range(KEEP + 2):
            after = updated(text, ["shared", f"edit {n}", "offline", "measure"], now + timedelta(seconds=n))
            verify(text, after)
            text = after
        self.assertEqual(len(parse(text)), KEEP)
        self.assertIn("06:00:09Z", parse(text)[0])
        with self.assertRaises(ValueError):
            verify(text, text)
        with self.assertRaises(ValueError):
            updated(text, ["unknown", "edit", "fake | check", "test"], now)
        with self.assertRaises(ValueError):
            verify(text, updated(HEADER, ["x", "y", "z", "w"], now))

    def test_verify_range_multi_commit_pr(self):
        base_time = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        base = HEADER
        for n in range(6):
            base = updated(base, ["core", f"base {n}", "[REPLAY]", "next"], base_time + timedelta(minutes=n))

        # 1 new row passes
        one_new = updated(base, ["ci", "one new", "[REPLAY]", "next"], base_time + timedelta(minutes=10))
        verify_range(base, one_new)

        # 3 new rows pass (evicting oldest 1 from base once total > KEEP)
        three_new = base
        for n in range(3):
            three_new = updated(three_new, ["ci", f"new {n}", "[REPLAY]", "next"], base_time + timedelta(minutes=10 + n))
        verify_range(base, three_new)

        # Identical log (no new row) rejected
        with self.assertRaises(ValueError):
            verify_range(base, base)

        # Dropped history rejected
        dropped = updated(HEADER, ["ci", "fresh only", "[REPLAY]", "next"], base_time + timedelta(minutes=20))
        with self.assertRaises(ValueError):
            verify_range(base, dropped)

        # Older timestamp rejected
        older = updated(base, ["ci", "backdated", "[REPLAY]", "next"], base_time - timedelta(minutes=5))
        with self.assertRaises(ValueError):
            verify_range(base, older)

        # Duplicate row rejected
        base_rows = parse(base)
        dup_top = HEADER + "\n".join([base_rows[0], *base_rows[:KEEP - 1]]) + "\n"
        with self.assertRaises(ValueError):
            verify_range(base, dup_top)

        # Non-monotonic timestamps in current rejected
        row_new = parse(updated(HEADER, ["ci", "newer", "[REPLAY]", "next"], base_time + timedelta(minutes=30)))[0]
        row_mid = parse(updated(HEADER, ["ci", "older", "[REPLAY]", "next"], base_time + timedelta(minutes=20)))[0]
        bad_order = HEADER + "\n".join([row_mid, row_new, *base_rows[:KEEP - 2]]) + "\n"
        with self.assertRaises(ValueError):
            verify_range(base, bad_order)

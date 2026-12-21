import unittest
from datetime import datetime, timezone, timedelta
from tools.update import HEADER, KEEP, parse, updated, verify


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

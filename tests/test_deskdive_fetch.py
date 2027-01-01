import tempfile
import unittest
from pathlib import Path

from integration.deskdive import fetch


class DeskDivePinTests(unittest.TestCase):
    def test_pin_names_full_sha_repository_and_license(self):
        pin = fetch.load_pin()
        self.assertEqual(pin["repository"], "https://github.com/lymvista/DeskDive.git")
        self.assertEqual(pin["commit"], "49f84c1a414c021e6101989fbe41bdb88480428e")
        self.assertEqual(pin["license"], "MIT OR Apache-2.0")
        self.assertIn("proposed", pin["approach"].lower())

    def test_rejects_short_or_non_hex_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "PIN.json"
            path.write_text('{"repository":"https://example.invalid/r.git",'
                            '"commit":"49f84c1a414c021e6101989fbe41b88480428e",'
                            '"license":"MIT"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                fetch.load_pin(path)

    def test_installed_test_and_fixtures_are_removable_and_do_not_touch_upstream_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "deskdive"
            (dest / "tests" / "fixtures").mkdir(parents=True)
            upstream = dest / "tests" / "fixture_upstream.rs"
            upstream.write_text("// upstream\n", encoding="utf-8")
            fetch.install_tests(dest)
            self.assertEqual((dest / fetch.TEST_TARGET_REL).read_bytes(),
                             fetch.TEST_SOURCE.read_bytes())
            fixtures = dest / fetch.FIXTURES_TARGET_REL
            self.assertTrue((fixtures / "full_loop.json").is_file())
            self.assertTrue((fixtures / "failure_cases.json").is_file())
            fetch.remove_installed(dest)
            self.assertFalse((dest / fetch.TEST_TARGET_REL).exists())
            self.assertFalse(fixtures.exists())
            self.assertEqual(upstream.read_text(encoding="utf-8"), "// upstream\n")


if __name__ == "__main__":
    unittest.main()

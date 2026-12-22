# fake-secret-fixture
import json
from pathlib import Path
import tempfile
import unittest

from tools.check_repo import (
    check_forbidden_extensions,
    check_markdown_links,
    check_secrets,
    check_upstream_attribution,
    check_voice_manifest,
    check_zero_core_loc,
)


class CheckRepoTests(unittest.TestCase):
    def test_markdown_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "docs" / "real.md").write_text("# Real\n", encoding="utf-8")
            (root / "README.md").write_text(
                "Good [link](docs/real.md#real)\n"
                "External [web](https://example.com)\n"
                "Code `[ignored](missing.md)`\n"
                "```\n[fenced](also_missing.md)\n```\n",
                encoding="utf-8",
            )
            self.assertEqual(check_markdown_links(root, ["README.md", "docs/real.md"]), [])

            (root / "docs" / "bad.md").write_text("Broken [x](nope.md#sec)\n", encoding="utf-8")
            errs = check_markdown_links(root, ["docs/bad.md"])
            self.assertEqual(len(errs), 1)
            self.assertIn("nope.md#sec", errs[0])

    def test_zero_core_loc_budget_excludes_upstream(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "zero_core" / "upstream").mkdir(parents=True)
            (root / "zero_core" / "mod.py").write_text("x = 1\n" * 10, encoding="utf-8")
            (root / "zero_core" / "upstream" / "big.py").write_text("y = 2\n" * 5000, encoding="utf-8")
            total, errs = check_zero_core_loc(root, max_loc=20)
            self.assertEqual(total, 10)
            self.assertEqual(errs, [])
            total, errs = check_zero_core_loc(root, max_loc=5)
            self.assertEqual(total, 10)
            self.assertEqual(len(errs), 1)

    def test_forbidden_extensions(self):
        self.assertEqual(check_forbidden_extensions(["zero_core/app.py", "docs/note.md"]), [])
        bad = check_forbidden_extensions(["model.onnx", ".env", ".env.local", "key.dpapi", "out.wav", "setup.msi"])
        self.assertEqual(len(bad), 6)

    def test_secret_scanner_and_fixture_marker(self):
        fake_google = "AIza" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r"
        fake_ghp = "ghp_" + "a" * 36
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "clean.py").write_text("TOKEN = 'not-a-real-key'\n", encoding="utf-8")
            (root / "leaked.py").write_text(f"K = '{fake_google}'\nG = '{fake_ghp}'\n", encoding="utf-8")
            (root / "fixture.py").write_text(f"# fake-secret-fixture\nK = '{fake_google}'\n", encoding="utf-8")
            self.assertEqual(check_secrets(root, ["clean.py", "fixture.py"]), [])
            errs = check_secrets(root, ["leaked.py"])
            self.assertEqual(len(errs), 2)

    def test_upstream_attribution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "THIRD_PARTY.md").write_text("Uses helper.py and widget.js.\n", encoding="utf-8")
            paths = [
                "zero_core/upstream/helper.py",
                "windows/preview_1221_6/upstream/widget.js",
                "zero_core/upstream/unlisted.py",
            ]
            errs = check_upstream_attribution(root, paths)
            self.assertEqual(len(errs), 1)
            self.assertIn("unlisted.py", errs[0])

    def test_voice_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(check_voice_manifest(root), [])
            assets = root / "assets"
            assets.mkdir()
            (assets / "voice-manifest.json").write_text(
                json.dumps({"assets": [{"name": "kokoro", "license": "Apache-2.0", "sha256": "abc123"}]}),
                encoding="utf-8",
            )
            self.assertEqual(check_voice_manifest(root), [])
            (assets / "voice-manifest.json").write_text(
                json.dumps({"assets": [{"name": "kokoro", "license": "Apache-2.0"}]}),
                encoding="utf-8",
            )
            self.assertEqual(len(check_voice_manifest(root)), 1)
            (assets / "voice-manifest.json").write_text(
                json.dumps({
                    "models": [{
                        "id": "parakeet",
                        "license": "CC-BY-4.0",
                        "files": [{"target_path": ".local/enc.onnx", "sha256": "PENDING_OWNER_PIN"}],
                    }]
                }),
                encoding="utf-8",
            )
            self.assertEqual(check_voice_manifest(root), [])
            (assets / "voice-manifest.json").write_text(
                json.dumps({
                    "models": [{
                        "id": "parakeet",
                        "license": "CC-BY-4.0",
                        "files": [{"target_path": ".local/enc.onnx"}],
                    }]
                }),
                encoding="utf-8",
            )
            self.assertEqual(len(check_voice_manifest(root)), 1)


if __name__ == "__main__":
    unittest.main()

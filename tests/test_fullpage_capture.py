import argparse
import tempfile
import unittest
from pathlib import Path

from fullpage_capture import default_name, validate_auth, validate_url


class FullPageCaptureTests(unittest.TestCase):
    def test_validate_url_accepts_http_and_https(self):
        self.assertEqual(
            validate_url("https://example.com/report"),
            "https://example.com/report",
        )

    def test_validate_url_rejects_relative_url(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            validate_url("/dashboard")

    def test_default_name_sanitizes_url(self):
        self.assertEqual(
            default_name("https://example.com/a/b?id=1", "png"),
            "example.com_a_b_id_1.png",
        )

    def test_validate_auth_accepts_storage_state_object(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "auth.json"
            path.write_text('{"cookies": [], "origins": []}', encoding="utf-8")
            self.assertEqual(validate_auth(path), path)

    def test_validate_auth_rejects_invalid_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "auth.json"
            path.write_text("{", encoding="utf-8")
            with self.assertRaises(argparse.ArgumentTypeError):
                validate_auth(path)


if __name__ == "__main__":
    unittest.main()

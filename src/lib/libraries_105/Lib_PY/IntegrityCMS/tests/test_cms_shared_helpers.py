import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Lib_PY.IntegrityCMS import (
    bejson_cms_promote_staging_dir,
    bejson_cms_safe_next_url,
    bejson_cms_sanitize_html,
)


class TestCMSSharedHelpers(unittest.TestCase):
    def test_sanitize_html_strips_scripts_events_and_unsafe_urls(self):
        dirty = '<p onclick="evil()">Hello</p><script>alert(1)</script><a href="javascript:alert(2)">Bad</a><a href="https://example.com">Good</a>'
        clean = bejson_cms_sanitize_html(dirty)
        self.assertNotIn("<script", clean)
        self.assertNotIn("onclick", clean)
        self.assertNotIn("javascript:", clean)
        self.assertIn("Hello", clean)
        self.assertIn('href="https://example.com"', clean)

    def test_safe_next_url_blocks_open_redirects_and_control_chars(self):
        self.assertEqual(bejson_cms_safe_next_url("/media"), "/media")
        self.assertEqual(bejson_cms_safe_next_url("//evil.com"), "/")
        self.assertEqual(bejson_cms_safe_next_url("/\\evil.com"), "/")
        self.assertEqual(bejson_cms_safe_next_url("/ok\r\nHeader: 1"), "/")

    def test_promote_staging_dir_swaps_atomically(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            live = root / "public"
            staging = root / ".build_staging_test"
            live.mkdir()
            (live / "index.html").write_text("OLD", encoding="utf-8")
            staging.mkdir()
            (staging / "index.html").write_text("NEW", encoding="utf-8")
            bejson_cms_promote_staging_dir(staging, live)
            self.assertEqual((live / "index.html").read_text(encoding="utf-8"), "NEW")
            self.assertFalse(staging.exists())


if __name__ == "__main__":
    unittest.main()

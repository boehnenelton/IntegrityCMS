#!/usr/bin/env python3
"""
Name: test_ebook_extensions_curl.py
Description: Unit tests for lib_bejson_EBook_extensions_curl.py.
Version: 1.0.0
Date Created: 2026-12-15
Author Credit: Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
RELATIONAL_ID: b2d3f4a5-6c7e-4890-9a1b-2c3d4e5f6a7b
License: PolyForm-Noncommercial-1.0.0
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

EBOOK_LIB_DIR: Path = Path(__file__).resolve().parent.parent
if str(EBOOK_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(EBOOK_LIB_DIR))

from lib_bejson_EBook_extensions_curl import (  # noqa: E402
    ebook_ext_build_carousel_html,
    ebook_ext_parsed_html_to_ebook_doc,
    ebook_ext_render_mirror_page,
)


class TestEBookExtensionsCurl(unittest.TestCase):
    """Tests for EBook curl-mirror adapter and image carousel extension."""

    def test_parsed_html_to_ebook_doc_and_render(self) -> None:
        payload = {
            "source_url": "https://example.com/guide",
            "title": "Example Guide",
            "body_blocks": [
                {"tag": "h2", "text": "Overview"},
                {"tag": "p", "text": "Canonical EBook rendering test."},
            ],
            "links": [
                {"url": "https://example.com/next", "label": "Next Page", "is_external": False}
            ],
            "images": [
                {"url": "https://example.com/a.png", "src": "https://example.com/a.png", "alt": "Diagram A"}
            ],
        }
        ebook_doc = ebook_ext_parsed_html_to_ebook_doc(payload)
        self.assertEqual(ebook_doc["title"], "Example Guide")
        self.assertGreaterEqual(len(ebook_doc["sections"]), 2)

        rendered_html = ebook_ext_render_mirror_page(payload, theme="light")
        self.assertIn("Example Guide", rendered_html)
        self.assertIn("carousel-panel", rendered_html)
        self.assertIn("Diagram A", rendered_html)
        self.assertIn("https://example.com/next", rendered_html)

    def test_empty_images_returns_empty_carousel(self) -> None:
        self.assertEqual(ebook_ext_build_carousel_html([]), "")


if __name__ == "__main__":
    unittest.main()

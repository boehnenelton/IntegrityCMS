"""
Library:         test_ebook.py
Family:          EBook
Description:     Baseline unit tests for Lib_PY/EBook error codes (480-489), schema definitions, and validator.
Version:         2.0.0
Release_Version: 320
Date:            2026-12-06
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
RELATIONAL_ID:   4e69f0b1-2c5e-4a9f-a68d-3e0f1a2b3c57
License:         PolyForm-Noncommercial-1.0.0
"""
from __future__ import annotations
from pathlib import Path
import sys
import unittest

_EBOOK_DIR = Path(__file__).resolve().parent.parent
if str(_EBOOK_DIR) not in sys.path:
    sys.path.insert(0, str(_EBOOK_DIR))

import lib_bejson_EBook_bejson_errors as ebook_errors  # noqa: E402


class TestEBookFamily(unittest.TestCase):
    def test_error_range_480_to_489(self) -> None:
        self.assertEqual(ebook_errors.E_EBOOK_VALIDATION_FAILED, 480)
        self.assertEqual(ebook_errors.E_EBOOK_ROUTING_FAILED, 489)
        err = ebook_errors.EBookError("test failure", ebook_errors.E_EBOOK_MANIFEST_INVALID)
        self.assertEqual(err.code, 481)

    def test_ebook_modules_import(self) -> None:
        for mod_file in sorted(_EBOOK_DIR.glob("lib_bejson_EBook_*.py")):
            __import__(mod_file.stem)


    def test_mobile_compact_hub_no_wide_table(self) -> None:
        from lib_bejson_EBook_core import EBookEntityRecord
        from lib_bejson_EBook_renderer import render_master_hub_html

        rec = EBookEntityRecord(
            slug="api-errors",
            title="API Errors & Recovery Guide",
            taxonomy="api_reference",
            subpage_rel_path="pages/api-errors/index.html",
            word_count=981,
            reading_time_minutes=5,
            sections_count=4,
            excerpt="Standard error codes and retry semantics.",
        )
        html_out = render_master_hub_html([rec], portal_title="Test Webbook", layout="book")
        self.assertIn("becss-book-toc", html_out)
        self.assertIn("becss-chapter-meta-row", html_out)
        self.assertIn("981 words", html_out)
        self.assertIn("~5 min", html_out)
        self.assertNotIn('class="hub-nav-card"', html_out)
        self.assertNotIn('class="becss-card-btn"', html_out)
        self.assertNotIn("<table", html_out)
        self.assertNotIn("min-width: 600px", html_out)
        self.assertIn("overflow-x: hidden", html_out)

    def test_subpage_book_reading_layout_mobile_safe(self) -> None:
        from lib_bejson_EBook_renderer import render_subpage_html

        parsed = {
            "title": "Chapter One: Architecture",
            "word_count": 1200,
            "reading_time_minutes": 6,
            "sections": [
                {
                    "title": "Overview",
                    "anchor": "sec-1",
                    "blocks": [{"type": "paragraph", "text": "Clean book prose."}],
                }
            ],
            "speakers": [],
        }
        html_out = render_subpage_html(parsed, slug="ch1", current_index=1, total_count=5)
        self.assertIn("Chapter 01 of 05", html_out)
        self.assertIn("1,200 words", html_out)
        self.assertNotIn("0px minmax(0, 1fr) 0px", html_out)
        self.assertNotIn("min-width: 600px", html_out)
        self.assertIn("max-width: 100%", html_out)

    def test_orchestrator_end_to_end_cms_book(self) -> None:
        import tempfile
        from lib_bejson_EBook_orchestrator import orchestrate_ebook_compilation

        with tempfile.TemporaryDirectory() as tmp:
            src_dir = Path(tmp) / "src"
            out_dir = Path(tmp) / "webbook"
            src_dir.mkdir()
            (src_dir / "ch1.md").write_text("# Chapter One\n\n## Intro\n\nClean **CMS** prose.\n\n> [!NOTE] Callout works.\n\n| A | B |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
            (src_dir / "ch2.md").write_text("# Chapter Two\n\n## Details\n\n```python\nprint(1)\n```\n", encoding="utf-8")
            res = orchestrate_ebook_compilation(
                markdown_files=sorted(src_dir.glob("*.md")),
                ebook_root_dir=out_dir,
                portal_title="Test CMS Book",
                taxonomy="api_reference",
                theme="dark",
            )
            hub = Path(res["master_hub"]).read_text(encoding="utf-8")
            self.assertIn("becss-book-toc", hub)
            self.assertIn("#050505", hub)
            self.assertIn("#DE2626", hub)
            self.assertNotIn("min-width: 600px", hub)
            self.assertNotIn("0px minmax(0, 1fr) 0px", hub)
            sub = (out_dir / "api_reference" / "pages" / "chapter-one" / "index.html").read_text(encoding="utf-8")
            self.assertIn("Chapter 01 of 02", sub)
            self.assertIn("#050505", sub)
            self.assertIn('<article class="bejson-cms-article">', sub)
            self.assertIn('class="callout callout-note"', sub)
            self.assertIn('class="table-container"', sub)

if __name__ == "__main__":
    unittest.main()

"""Regression tests for v4.4.9 page feed author placeholder, Pacific YYYY-MM-DD timestamps, and sort combo box."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from src.domain.dom_card_renderer import format_pacific_date, render_feed_card
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder


class TestV449FeedAuthorPacificSort(unittest.TestCase):
    """Verify Pacific Time YYYY-MM-DD formatting, author placeholder, and sort combo box."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_format_pacific_date_handles_utc_rollover_and_empty_default(self) -> None:
        empty_date, empty_epoch = format_pacific_date("")
        self.assertEqual(empty_date, "0000-00-00")
        self.assertEqual(empty_epoch, 0)

        invalid_date, invalid_epoch = format_pacific_date("not-a-timestamp")
        self.assertEqual(invalid_date, "0000-00-00")
        self.assertEqual(invalid_epoch, 0)

        # PDT (UTC-7): 2026-07-02T02:30:00Z is 2026-07-01 19:30 PDT
        pdt_date, pdt_epoch = format_pacific_date("2026-07-02T02:30:00Z")
        self.assertEqual(pdt_date, "2026-07-01")
        self.assertGreater(pdt_epoch, 0)

        # PST (UTC-8): 2026-01-15T05:00:00Z is 2026-01-14 21:00 PST
        pst_date, pst_epoch = format_pacific_date("2026-01-15T05:00:00Z")
        self.assertEqual(pst_date, "2026-01-14")
        self.assertGreater(pst_epoch, 0)
        self.assertGreater(pdt_epoch, pst_epoch)

    def test_render_feed_card_includes_author_placeholder_pacific_date_and_sort_attrs(self) -> None:
        html_default = render_feed_card(
            title="Alpha Post",
            href="blog/alpha.html",
            category_label="Blog",
            excerpt="Summary text.",
            timestamp_iso="2026-07-02T02:30:00Z",
        )
        self.assertIn('class="becss-card__byline"', html_default)
        self.assertIn('<span class="becss-card__author">Author</span>', html_default)
        self.assertIn('datetime="2026-07-01" title="2026-07-01 PT">Jul 1, 2026</time>', html_default)
        self.assertIn('data-date="2026-07-01"', html_default)
        self.assertIn('data-author="author"', html_default)
        self.assertIn('data-title="alpha post"', html_default)
        self.assertIn('data-timestamp="', html_default)

        html_named = render_feed_card(
            title="Beta Post",
            href="blog/beta.html",
            category_label="Blog",
            excerpt="Another summary.",
            author_name="Elton Boehnen",
            timestamp_iso="",
        )
        self.assertIn('<span class="becss-card__author">Elton Boehnen</span>', html_named)
        self.assertNotIn('0000-00-00 PT', html_named)
        self.assertIn('data-timestamp="0"', html_named)

    def test_static_build_emits_sort_combo_default_zero_and_newest_first_order(self) -> None:
        crud = EntityCRUDService(self.paths)
        author = crud.create_record(
            "AuthorProfile",
            {
                "author_display_name": "Elton Boehnen",
                "author_bio": "Creator of IntegrityCMS",
                "author_avatar_asset_fk": None,
            },
        )
        cat = crud.create_record(
            "Category",
            {
                "cat_name": "Updates",
                "cat_slug": "updates",
                "cat_parent_uuid_fk": None,
                "cat_description": "Release updates",
                "cat_order": 1,
                "cat_active": True,
                "cat_archetype_id": "editorial",
            },
        )
        crud.create_record(
            "PageRecord",
            {
                "page_title": "Older Release Note",
                "page_slug": "older-release",
                "page_type": "blog",
                "page_status": "published",
                "page_excerpt": "Older entry.",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_author_uuid_fk": None,
                "page_og_asset_fk": None,
                "page_created_at": "2026-01-15T05:00:00Z",
                "page_updated_at": "2026-01-15T05:00:00Z",
            },
        )
        crud.create_record(
            "PageRecord",
            {
                "page_title": "Newer Release Note",
                "page_slug": "newer-release",
                "page_type": "blog",
                "page_status": "published",
                "page_excerpt": "Newer entry.",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_author_uuid_fk": author["record_uuid"],
                "page_og_asset_fk": None,
                "page_created_at": "2026-07-02T02:30:00Z",
                "page_updated_at": "2026-07-02T02:30:00Z",
            },
        )

        result = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(result["ok"], msg=str(result.get("log")))

        build_dir = self.paths.builds_dir
        for rel_path in ("index.html", "blog/index.html", "category/updates/index.html"):
            feed_html = (build_dir / rel_path).read_text(encoding="utf-8")
            self.assertIn('id="becss-feed-sort"', feed_html, msg=rel_path)
            self.assertIn('<option value="0" selected>Timestamp (Newest First)</option>', feed_html, msg=rel_path)
            self.assertIn('value="timestamp_asc"', feed_html, msg=rel_path)
            self.assertIn('value="title_asc"', feed_html, msg=rel_path)
            self.assertIn('value="author_asc"', feed_html, msg=rel_path)
            self.assertIn("data-becss-feed-grid", feed_html, msg=rel_path)
            self.assertIn("Jul 1, 2026", feed_html, msg=rel_path)
            self.assertIn("Jan 14, 2026", feed_html, msg=rel_path)
            self.assertIn("elton boehnen", feed_html.lower(), msg=rel_path)
            if rel_path != "index.html":
                self.assertIn(">Author<", feed_html, msg=rel_path)
            else:
                self.assertIn('data-sort-author="author"', feed_html, msg=rel_path)
            # Server-side default sort: newest first
            self.assertLess(
                feed_html.index("Newer Release Note"),
                feed_html.index("Older Release Note"),
                msg=f"Expected newest-first ordering in {rel_path}",
            )

        js_text = (build_dir / "becss-site.js").read_text(encoding="utf-8")
        self.assertIn("initFeedSort", js_text)
        self.assertIn("data-becss-feed-sort", js_text)
        self.assertIn("data-becss-feed-grid", js_text)


if __name__ == "__main__":
    unittest.main()

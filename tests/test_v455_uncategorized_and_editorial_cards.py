"""Regression tests for v4.5.5 first-class Uncategorized category, redesigned editorial cards, and flat seamless zero-halo CSS."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from src.domain.dom_card_renderer import format_pacific_display_date, render_feed_card
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_entity_crud import DEFAULT_EDITORIAL_CATEGORY_SLUG
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from tests._test_env_guard import scrub_admin_token_env
from src.web.app import create_app


class TestV455UncategorizedAndEditorialCards(unittest.TestCase):
    """Verify real Uncategorized default category, modern editorial cards, and flat seamless zero-halo CSS."""

    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_uncategorized_seeded_and_assigned_by_default_to_unassigned_pages(self) -> None:
        crud = EntityCRUDService(self.paths)
        categories = crud.list_records("Category")
        uncat_matches = [cat for cat in categories if cat.get("cat_slug") == DEFAULT_EDITORIAL_CATEGORY_SLUG]
        self.assertEqual(len(uncat_matches), 1)
        uncat = uncat_matches[0]
        self.assertEqual(uncat["cat_name"], "Uncategorized")
        self.assertEqual(uncat["cat_archetype_id"], "editorial")

        # Creating a PageRecord without page_cat_uuid_fk auto-assigns Uncategorized and timestamps
        created = crud.create_record(
            "PageRecord",
            {
                "page_slug": "unassigned-post",
                "page_title": "Unassigned Post",
                "page_type": "blog",
                "page_cat_uuid_fk": None,
                "page_status": "published",
                "page_excerpt": "Automatically lands in Uncategorized.",
            },
            body_markdown="# Hello\n\nBody text.",
        )
        self.assertEqual(created["page_cat_uuid_fk"], uncat["record_uuid"])
        self.assertTrue(bool(created.get("page_created_at")))
        self.assertTrue(bool(created.get("page_updated_at")))

        # Static build emits /blog/uncategorized/unassigned-post/index.html and /category/uncategorized/index.html
        result = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(result["ok"], msg=str(result.get("log")))
        self.assertTrue((self.paths.builds_dir / "blog" / "uncategorized" / "unassigned-post" / "index.html").exists())
        uncat_feed = (self.paths.builds_dir / "category" / "uncategorized" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Unassigned Post", uncat_feed)
        self.assertIn("Uncategorized", uncat_feed)

    def test_uncategorized_cannot_be_deleted_or_hidden_via_admin(self) -> None:
        app = create_app(paths=self.paths)
        app.config["TESTING"] = True
        client = app.test_client()
        client.get("/")
        with client.session_transaction() as sess:
            csrf_tok = sess.get("_cms_csrf_token", "")
        headers = {"Origin": "http://localhost", "X-CSRF-Token": csrf_tok}

        crud = EntityCRUDService(self.paths)
        uncat = crud.ensure_default_editorial_category()

        del_resp = client.post(
            f"/editorial/categories/delete/{uncat['record_uuid']}",
            data={"_csrf_token": csrf_tok},
            headers=headers,
            follow_redirects=True,
        )
        self.assertIn(b"cannot be deleted", del_resp.data)
        self.assertIsNotNone(crud.get_record("Category", uncat["record_uuid"]))

        toggle_resp = client.post(
            f"/editorial/categories/toggle/{uncat['record_uuid']}",
            data={"_csrf_token": csrf_tok},
            headers=headers,
            follow_redirects=True,
        )
        self.assertIn(b"must stay active", toggle_resp.data)
        self.assertTrue(crud.get_record("Category", uncat["record_uuid"])["cat_active"])

    def test_redesigned_editorial_card_hierarchy_clean_date_and_no_duplicate_title(self) -> None:
        self.assertEqual(format_pacific_display_date("2026-07-02T02:30:00Z"), "Jul 1, 2026")
        self.assertEqual(format_pacific_display_date(""), "")

        card = render_feed_card(
            title="Flat Seamless Editorial Design",
            href="blog/uncategorized/flat-seamless/index.html",
            category_label="Uncategorized",
            excerpt="Clean typography and spacing.",
            author_name="Elton Boehnen",
            timestamp_iso="2026-07-02T02:30:00Z",
        )
        # Title appears once as visible text (not duplicated in overlay)
        self.assertNotIn("becss-card__overlay-title", card)
        # Canonical order: kicker -> title -> excerpt -> pinned byline footer
        kicker_pos = card.index('class="becss-card__kicker"')
        title_pos = card.index('class="becss-card__title"')
        excerpt_pos = card.index('class="becss-card__excerpt"')
        byline_pos = card.index('class="becss-card__byline"')
        self.assertLess(kicker_pos, title_pos)
        self.assertLess(title_pos, excerpt_pos)
        self.assertLess(excerpt_pos, byline_pos)
        # Monogram avatar + clean human-readable date
        self.assertIn('<span class="becss-card__avatar" aria-hidden="true">E</span>', card)
        self.assertIn('<time class="becss-card__date" datetime="2026-07-01" title="2026-07-01 PT">Jul 1, 2026</time>', card)

    def test_flat_seamless_zero_halo_css_tokens_and_buttons(self) -> None:
        cards_css = (self.paths.styles_dir / "skeletons" / "02_cards_grid.css").read_text(encoding="utf-8")
        tokens_css = (self.paths.styles_dir / "tokens.css").read_text(encoding="utf-8")
        admin_css = (self.tmp_root / "resources" / "scripts" / "admin-shell.css").read_text(encoding="utf-8")

        self.assertIn("--border-subtle:", tokens_css)
        self.assertIn("background-color: transparent;", cards_css)
        self.assertIn("border: 1px solid transparent;", cards_css)
        self.assertIn("border:1px solid transparent;", admin_css)


if __name__ == "__main__":
    unittest.main()

"""V486 / PKG153 tests for IntegrityCMS Timestamp Standards Library (Pacific Time YYYY-MM-DD HH:MM)
and Editable Publish Timestamps dictating deterministic feed ordering."""

from __future__ import annotations

import re
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.domain.dom_card_renderer import render_feed_card
from src.infra.inf_paths import CMSPaths
from src.infra.inf_time import (
    _USPacificTZFallback,
    effective_page_timestamp,
    format_pacific_date,
    format_pacific_display_timestamp,
    format_pacific_timestamp,
    is_canonical_pacific_timestamp,
    normalize_pacific_timestamp,
    pacific_now_str,
    pacific_sort_key,
    validate_pacific_timestamp_input,
)
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


class TestV486TimestampStandards(unittest.TestCase):
    """Verify canonical Pacific Time library, editable publish timestamps, and feed ordering."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)
        self.crud = EntityCRUDService(self.paths)
        self.app = create_app(self.paths)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _get_csrf_token(self, path: str = "/editorial") -> str:
        resp = self.client.get(path)
        self.assertEqual(resp.status_code, 200)
        match = re.search(r'name="_csrf_token" value="([^"]+)"', resp.get_data(as_text=True))
        self.assertIsNotNone(match)
        return match.group(1)

    def test_inf_time_canonical_pacific_conversion_and_validation(self) -> None:
        now_str = pacific_now_str()
        self.assertTrue(is_canonical_pacific_timestamp(now_str))

        # DST conversions: PDT (UTC-7) and PST (UTC-8)
        self.assertEqual(normalize_pacific_timestamp("2026-07-02T02:30:00Z"), "2026-07-01 19:30")
        self.assertEqual(normalize_pacific_timestamp("2026-01-15T05:00:00Z"), "2026-01-14 21:00")

        # Naive Pacific inputs (canonical, datetime-local, PT suffix, date-only)
        self.assertEqual(normalize_pacific_timestamp("2026-05-10 08:45"), "2026-05-10 08:45")
        self.assertEqual(normalize_pacific_timestamp("2026-05-10T08:45"), "2026-05-10 08:45")
        self.assertEqual(normalize_pacific_timestamp("2026-05-10 08:45 PT"), "2026-05-10 08:45")
        self.assertEqual(normalize_pacific_timestamp("2026-05-10"), "2026-05-10 00:00")

        # Display and fallback behavior
        self.assertEqual(format_pacific_display_timestamp("2026-07-01 19:30"), "2026-07-01 19:30 PT")
        self.assertEqual(format_pacific_timestamp(""), ("0000-00-00 00:00", 0))
        self.assertEqual(format_pacific_date("invalid"), ("0000-00-00", 0))
        self.assertEqual(pacific_sort_key("invalid"), 0)

        # Validation helper
        self.assertEqual(validate_pacific_timestamp_input(""), "")
        self.assertEqual(validate_pacific_timestamp_input("2026-08-15 11:20"), "2026-08-15 11:20")
        with self.assertRaises(ValueError):
            validate_pacific_timestamp_input("not-a-real-date")

        # Card renderer includes data-pacific-timestamp
        card_html = render_feed_card(
            title="Timestamp Card",
            href="blog/test/index.html",
            timestamp_iso="2026-07-01 19:30",
        )
        self.assertIn('data-pacific-timestamp="2026-07-01 19:30"', card_html)
        self.assertIn('data-date="2026-07-01"', card_html)

    def test_us_pacific_tz_fallback_dst_boundaries(self) -> None:
        fallback_tz = _USPacificTZFallback()
        boundary_cases = [
            # (UTC timestamp, expected Pacific YYYY-MM-DD HH:MM, expected tzname, expected dst hours)
            (datetime(2026, 1, 15, 5, 0, tzinfo=timezone.utc), "2026-01-14 21:00", "PST", 0),
            (datetime(2026, 3, 8, 9, 59, tzinfo=timezone.utc), "2026-03-08 01:59", "PST", 0),
            (datetime(2026, 3, 8, 10, 0, tzinfo=timezone.utc), "2026-03-08 03:00", "PDT", 1),
            (datetime(2026, 4, 1, 16, 45, tzinfo=timezone.utc), "2026-04-01 09:45", "PDT", 1),
            (datetime(2026, 7, 2, 2, 30, tzinfo=timezone.utc), "2026-07-01 19:30", "PDT", 1),
            (datetime(2026, 11, 1, 8, 59, tzinfo=timezone.utc), "2026-11-01 01:59", "PDT", 1),
            (datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc), "2026-11-01 01:00", "PST", 0),
        ]
        for utc_dt, expected_str, expected_tzname, expected_dst_hours in boundary_cases:
            converted = utc_dt.astimezone(fallback_tz)
            self.assertEqual(converted.strftime("%Y-%m-%d %H:%M"), expected_str)
            self.assertEqual(converted.tzname(), expected_tzname)
            self.assertEqual(converted.dst(), timedelta(hours=expected_dst_hours))

    def test_crud_auto_generates_and_preserves_publish_timestamp(self) -> None:
        cat = self.crud.ensure_default_editorial_category()
        created = self.crud.create_record(
            "PageRecord",
            {
                "page_title": "Auto Timestamp Post",
                "page_slug": "auto-ts-post",
                "page_type": "blog",
                "page_status": "published",
                "page_cat_uuid_fk": cat["record_uuid"],
            },
            body_markdown="Initial body.",
        )
        self.assertTrue(is_canonical_pacific_timestamp(created["page_created_at"]))
        self.assertEqual(created["page_created_at"], created["page_updated_at"])

        # Explicit UTC ISO converts to canonical Pacific on create
        explicit = self.crud.create_record(
            "PageRecord",
            {
                "page_title": "Explicit Timestamp Post",
                "page_slug": "explicit-ts-post",
                "page_type": "blog",
                "page_status": "published",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_created_at": "2026-04-01T16:45:00Z",
            },
            body_markdown="Body.",
        )
        self.assertEqual(explicit["page_created_at"], "2026-04-01 09:45")

        # Updating body without page_created_at preserves original publish timestamp
        updated = self.crud.update_record(
            "PageRecord",
            explicit["record_uuid"],
            {"page_title": "Edited Title", "page_created_at": ""},
            body_markdown="Updated body.",
        )
        self.assertEqual(updated["page_created_at"], "2026-04-01 09:45")
        self.assertEqual(effective_page_timestamp(updated), "2026-04-01 09:45")

        # Explicitly updating page_created_at changes it
        re_dated = self.crud.update_record(
            "PageRecord",
            explicit["record_uuid"],
            {"page_created_at": "2026-11-05 13:10"},
        )
        self.assertEqual(re_dated["page_created_at"], "2026-11-05 13:10")

    def test_admin_ui_editable_timestamp_and_validation(self) -> None:
        token = self._get_csrf_token("/editorial/new")
        new_form_resp = self.client.get("/editorial/new")
        self.assertEqual(new_form_resp.status_code, 200)
        self.assertIn('name="page_created_at"', new_form_resp.get_data(as_text=True))

        cat = self.crud.ensure_default_editorial_category()

        # Invalid timestamp rejected on /editorial/new
        bad_create = self.client.post(
            "/editorial/new",
            data={
                "_csrf_token": token,
                "page_title": "Bad Date Post",
                "page_slug": "bad-date-post",
                "page_type": "blog",
                "page_status": "published",
                "page_template_key": "scaffold_blog_post.html",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_created_at": "2026-99-99 25:99",
                "body_markdown": "Body",
            },
        )
        self.assertEqual(bad_create.status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertEqual(sess.get("_cms_flash", {}).get("level"), "err")

        # Valid timestamp accepted on /editorial/new
        good_create = self.client.post(
            "/editorial/new",
            data={
                "_csrf_token": token,
                "page_title": "Admin Timed Post",
                "page_slug": "admin-timed-post",
                "page_type": "blog",
                "page_status": "published",
                "page_template_key": "scaffold_blog_post.html",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_created_at": "2026-02-14 09:30",
                "body_markdown": "Hello Pacific Time.",
            },
        )
        self.assertEqual(good_create.status_code, 302)
        pages = [row for row in self.crud.list_records("PageRecord") if row.get("page_slug") == "admin-timed-post"]
        self.assertEqual(len(pages), 1)
        page_uuid = pages[0]["record_uuid"]
        self.assertEqual(pages[0]["page_created_at"], "2026-02-14 09:30")

        # Invalid timestamp rejected on /editorial/edit/<uuid> without overwriting
        bad_edit = self.client.post(
            f"/editorial/edit/{page_uuid}",
            data={
                "_csrf_token": token,
                "page_title": "Admin Timed Post",
                "page_slug": "admin-timed-post",
                "page_type": "blog",
                "page_status": "published",
                "page_template_key": "scaffold_blog_post.html",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_created_at": "invalid-ts",
                "body_markdown": "Hello Pacific Time.",
            },
        )
        self.assertEqual(bad_edit.status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertEqual(sess.get("_cms_flash", {}).get("level"), "err")
        self.assertEqual(self.crud.get_record("PageRecord", page_uuid)["page_created_at"], "2026-02-14 09:30")

        # Valid timestamp update on /editorial/edit/<uuid>
        good_edit = self.client.post(
            f"/editorial/edit/{page_uuid}",
            data={
                "_csrf_token": token,
                "page_title": "Admin Timed Post",
                "page_slug": "admin-timed-post",
                "page_type": "blog",
                "page_status": "published",
                "page_template_key": "scaffold_blog_post.html",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_created_at": "2026-10-31 20:15",
                "body_markdown": "Updated body.",
            },
        )
        self.assertEqual(good_edit.status_code, 302)
        self.assertEqual(self.crud.get_record("PageRecord", page_uuid)["page_created_at"], "2026-10-31 20:15")

        # Editorial table displays full Pacific timestamp
        index_html = self.client.get("/editorial").get_data(as_text=True)
        self.assertIn("Published (PT)", index_html)
        self.assertIn("2026-10-31 20:15 PT", index_html)

    def test_publish_timestamp_dictates_order_across_all_feeds_and_byline(self) -> None:
        self.crud.set_site_config("base_url", "https://example.org", group="seo")
        author = self.crud.create_record(
            "AuthorProfile",
            {"author_display_name": "Elton Boehnen", "author_bio": "Creator"},
        )
        cat = self.crud.create_record(
            "Category",
            {
                "cat_name": "Dispatches",
                "cat_slug": "dispatches",
                "cat_archetype_id": "editorial",
                "cat_active": True,
                "cat_order": 1,
            },
        )
        project = self.crud.create_record(
            "ProjectShowcase",
            {
                "project_title": "Chrono Engine",
                "project_slug": "chrono-engine",
                "project_sub": "Timestamp-ordered releases",
            },
            body_markdown="Project overview.",
        )

        post_a = self.crud.create_record(
            "PageRecord",
            {
                "page_title": "Post Alpha Earliest",
                "page_slug": "post-alpha",
                "page_type": "blog",
                "page_status": "published",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_author_uuid_fk": author["record_uuid"],
                "page_project_uuid_fk": project["record_uuid"],
                "page_created_at": "2026-03-01 09:00",
            },
            body_markdown="Alpha content.",
        )
        self.crud.create_record(
            "PageRecord",
            {
                "page_title": "Post Beta Middle",
                "page_slug": "post-beta",
                "page_type": "blog",
                "page_status": "published",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_author_uuid_fk": author["record_uuid"],
                "page_project_uuid_fk": project["record_uuid"],
                "page_created_at": "2026-06-15 14:30",
            },
            body_markdown="Beta content.",
        )

        # Editing Alpha's body must NOT bump it ahead of Beta in feeds
        self.crud.update_record("PageRecord", post_a["record_uuid"], {}, body_markdown="Alpha revised body.")
        StaticSiteBuilder(self.paths).build()

        feed_files = [
            self.paths.builds_dir / "index.html",
            self.paths.builds_dir / "blog" / "index.html",
            self.paths.builds_dir / "category" / "dispatches" / "index.html",
            self.paths.builds_dir / "author" / "elton-boehnen" / "index.html",
            self.paths.builds_dir / "projects" / "chrono-engine" / "index.html",
            self.paths.builds_dir / "feed.xml",
        ]
        for feed_path in feed_files:
            content = feed_path.read_text(encoding="utf-8")
            self.assertLess(
                content.index("Post Beta Middle"),
                content.index("Post Alpha Earliest"),
                f"Expected Beta before Alpha in {feed_path.name}",
            )

        # Now edit Alpha's publish timestamp to a later Pacific date/time -> Alpha jumps ahead of Beta everywhere
        self.crud.update_record(
            "PageRecord",
            post_a["record_uuid"],
            {"page_created_at": "2026-09-20 18:15"},
        )
        StaticSiteBuilder(self.paths).build()

        for feed_path in feed_files:
            content = feed_path.read_text(encoding="utf-8")
            self.assertLess(
                content.index("Post Alpha Earliest"),
                content.index("Post Beta Middle"),
                f"Expected Alpha before Beta after timestamp edit in {feed_path.name}",
            )

        # Post page byline displays full canonical Pacific timestamp
        alpha_page_html = (self.paths.builds_dir / "blog" / "dispatches" / "post-alpha" / "index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn("2026-09-20 18:15 PT", alpha_page_html)


if __name__ == "__main__":
    unittest.main()

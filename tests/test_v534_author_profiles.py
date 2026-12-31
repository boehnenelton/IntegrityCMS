"""Regression tests for V534 / PKG207 Default Author Profile & Bulletin-Style Author Feeds."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.infra.inf_schema_fields import FIELDS
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


class TestV534AuthorProfiles(unittest.TestCase):
    """Verify default_author_uuid settings, editor, bulletin feeds, and author directory."""

    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="icms_v534_"))
        shutil.copytree(Path(__file__).resolve().parent.parent / "resources", self.tmp_dir / "resources")
        self.paths = CMSPaths(self.tmp_dir)
        self.crud = EntityCRUDService(self.paths)
        self.app = create_app(self.paths)
        self.app.testing = True
        self.client = self.app.test_client()
        with self.client.session_transaction() as sess:
            sess["_cms_csrf_token"] = "v534-csrf"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _create_author(self, name: str, bio: str) -> str:
        resp = self.client.post(
            "/editorial/authors",
            data={
                "_csrf_token": "v534-csrf",
                "author_display_name": name,
                "author_bio": bio,
                "author_links_text": "Website | https://example.com",
            },
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)
        authors = [a for a in self.crud.list_records("AuthorProfile") if a.get(FIELDS.AUTHOR_DISPLAY_NAME) == name]
        self.assertEqual(len(authors), 1)
        return authors[0][FIELDS.RECORD_UUID]

    def test_v534_system_default_author_validation_and_cleanup(self) -> None:
        author_uuid = self._create_author("Elton Boehnen", "Builder of BEJSON and IntegrityCMS.")

        # Reject nonexistent author UUID
        bad_resp = self.client.post(
            "/system/config",
            data={"_csrf_token": "v534-csrf", "default_author_uuid": "00000000-0000-0000-0000-000000000000"},
            follow_redirects=False,
        )
        self.assertEqual(bad_resp.status_code, 302)
        self.assertEqual(self.crud.get_site_config_map().get("default_author_uuid", ""), "")

        # Accept valid author UUID
        ok_resp = self.client.post(
            "/system/config",
            data={"_csrf_token": "v534-csrf", "default_author_uuid": author_uuid},
            follow_redirects=False,
        )
        self.assertEqual(ok_resp.status_code, 302)
        self.assertEqual(self.crud.get_site_config_map().get("default_author_uuid"), author_uuid)

        # /system displays the selector and /editorial/authors shows Default badge
        sys_html = self.client.get("/system").get_data(as_text=True)
        self.assertIn('name="default_author_uuid"', sys_html)
        self.assertIn("Elton Boehnen", sys_html)
        authors_html = self.client.get("/editorial/authors").get_data(as_text=True)
        self.assertIn("Active", authors_html)

        # Deleting the default author clears SiteConfig default_author_uuid
        del_resp = self.client.post(
            f"/editorial/authors/delete/{author_uuid}",
            data={"_csrf_token": "v534-csrf"},
            follow_redirects=False,
        )
        self.assertEqual(del_resp.status_code, 302)
        self.assertEqual(self.crud.get_site_config_map().get("default_author_uuid", ""), "")

    def test_v534_default_author_fallback_and_bulletin_feed_build(self) -> None:
        author_uuid = self._create_author("Default Writer", "Bio line for bulletin feed.")
        self.crud.set_site_configs({"default_author_uuid": author_uuid}, group="identity")

        cats = self.crud.list_records("Category")
        cat_uuid = cats[0][FIELDS.RECORD_UUID]
        self.crud.create_record(
            "PageRecord",
            {
                "page_title": "Unassigned Launch Note",
                "page_slug": "unassigned-launch-note",
                "page_type": "blog",
                "page_status": "published",
                "page_cat_uuid_fk": cat_uuid,
                "page_author_uuid_fk": None,
                "page_excerpt": "Short bulletin summary.",
            },
        )
        # Persist body via content_bodies helper if available

        # Edit author profile bio
        edit_resp = self.client.post(
            f"/editorial/authors/edit/{author_uuid}",
            data={
                "_csrf_token": "v534-csrf",
                "author_display_name": "Default Writer",
                "author_bio": "Updated author bio description.",
                "author_links_text": "Docs | https://example.org/docs",
            },
            follow_redirects=False,
        )
        self.assertEqual(edit_resp.status_code, 302)

        report = StaticSiteBuilder(self.paths).build()
        self.assertTrue(report["ok"])

        profile_path = self.paths.builds_dir / "author" / "default-writer" / "index.html"
        dir_path = self.paths.builds_dir / "author" / "index.html"
        self.assertTrue(profile_path.is_file())
        self.assertTrue(dir_path.is_file())

        profile_html = profile_path.read_text(encoding="utf-8")
        self.assertIn("Updated author bio description.", profile_html)
        self.assertIn("becss-author-feed", profile_html)
        self.assertIn("becss-author-entry", profile_html)
        self.assertIn("Unassigned Launch Note", profile_html)
        self.assertIn("Short bulletin summary.", profile_html)
        self.assertIn("../../blog/", profile_html)
        self.assertNotIn("author/default-writer/unassigned-launch-note", profile_html)

        dir_html = dir_path.read_text(encoding="utf-8")
        self.assertIn("default-writer/index.html", dir_html)
        self.assertIn("Default Writer", dir_html)


if __name__ == "__main__":
    unittest.main()

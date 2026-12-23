"""
V481 Verification & Hardening Suite: [F3] Authors Taxonomy
- Authors omitted from public topbar & mobile sidebar navigation
- Author profile pages render breadcrumbs, avatar, bio, sanitized external links,
  and sortable author posts feed (published only, newest-first)
- Editorial editor author picker links post -> author byline -> author profile feed
- Admin Author CRUD (/editorial/authors, /edit/<uuid>, /delete/<uuid>) with avatar FK
  validation and atomic detach of page_author_uuid_fk on delete
"""

from __future__ import annotations

import io
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_media import MediaService
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


def _make_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(222, 38, 38)).save(buf, format="PNG")
    return buf.getvalue()


class TestV481AuthorsTaxonomy(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_author_profile_not_in_sidebar_and_renders_avatar_links_breadcrumbs_and_feed(self) -> None:
        app = create_app(self.paths)
        app.config["TESTING"] = True
        client = app.test_client()

        get_authors = client.get("/editorial/authors")
        self.assertEqual(get_authors.status_code, 200)
        match = re.search(r'name="_csrf_token" value="([^"]+)"', get_authors.get_data(as_text=True))
        self.assertIsNotNone(match)
        csrf_tok = match.group(1)

        # Upload an image avatar and a non-image PDF
        media_svc = MediaService(self.paths)
        avatar_asset = media_svc.upload_bytes("elton.png", _make_png_bytes(), domain="content")["asset"]
        pdf_asset = media_svc.upload_bytes("doc.pdf", b"%PDF-1.4\n%%EOF\n", domain="download")["asset"]

        # Reject non-image avatar
        bad_avatar = client.post(
            "/editorial/authors",
            data={
                "_csrf_token": csrf_tok,
                "author_display_name": "Bad Avatar",
                "author_avatar_asset_fk": pdf_asset["record_uuid"],
            },
            follow_redirects=False,
        )
        self.assertEqual(bad_avatar.status_code, 302)
        with client.session_transaction() as sess:
            self.assertEqual(sess.get("_cms_flash", {}).get("level"), "err")

        # Create valid author with avatar & mixed valid/malicious links
        create_resp = client.post(
            "/editorial/authors",
            data={
                "_csrf_token": csrf_tok,
                "author_display_name": "Elton Boehnen",
                "author_bio": "Creator of IntegrityCMS and BEJSON.",
                "author_avatar_asset_fk": avatar_asset["record_uuid"],
                "author_links_text": "GitHub | https://github.com/boehnenelton\nEvil | javascript:alert(1)",
            },
            follow_redirects=True,
        )
        self.assertEqual(create_resp.status_code, 200)
        self.assertIn("Elton Boehnen", create_resp.get_data(as_text=True))

        crud = EntityCRUDService(self.paths)
        authors = crud.list_records("AuthorProfile")
        self.assertEqual(len(authors), 1)
        author_uuid = authors[0]["record_uuid"]

        # Create one published post and one draft post selecting this author
        crud.create_record(
            "PageRecord",
            {
                "page_slug": "authored-post-1",
                "page_title": "Authored Deep Dive",
                "page_excerpt": "Published authored article.",
                "page_status": "published",
                "page_type": "post",
                "page_author_uuid_fk": author_uuid,
            },
            body_markdown="Published authored content.",
        )
        crud.create_record(
            "PageRecord",
            {
                "page_slug": "authored-draft-1",
                "page_title": "Hidden Author Draft",
                "page_excerpt": "Should not appear.",
                "page_status": "draft",
                "page_type": "post",
                "page_author_uuid_fk": author_uuid,
            },
            body_markdown="Draft content.",
        )

        build_res = StaticSiteBuilder(self.paths).build()
        self.assertTrue(build_res["ok"], build_res)

        # Verify Authors does NOT appear in public topbar or mobile sidebar drawer
        index_html = (self.paths.builds_dir / "index.html").read_text(encoding="utf-8")
        topbar = re.search(r'<nav class="becss-topbar__nav"[^>]*>(.*?)</nav>', index_html, re.S).group(1)
        drawer = re.search(r'<nav class="becss-drawer__nav"[^>]*>(.*?)</nav>', index_html, re.S).group(1)
        self.assertNotIn("author/", topbar)
        self.assertNotIn("author/", drawer)
        self.assertNotIn(">Authors<", topbar)
        self.assertNotIn(">Authors<", drawer)

        # Verify author profile page renders breadcrumbs, avatar, bio, sanitized link, and published feed only
        profile_html = (self.paths.builds_dir / "author" / "elton-boehnen" / "index.html").read_text(encoding="utf-8")
        self.assertIn("becss-breadcrumbs", profile_html)
        self.assertIn("becss-author-avatar", profile_html)
        self.assertIn(avatar_asset["asset_filename"], profile_html)
        self.assertIn("Creator of IntegrityCMS and BEJSON.", profile_html)
        self.assertIn("https://github.com/boehnenelton", profile_html)
        self.assertNotIn("javascript:alert", profile_html)
        self.assertIn("data-becss-feed-sort", profile_html)
        self.assertIn("Authored Deep Dive", profile_html)
        self.assertNotIn("Hidden Author Draft", profile_html)

        # Edit author via admin POST
        edit_resp = client.post(
            f"/editorial/authors/edit/{author_uuid}",
            data={
                "_csrf_token": csrf_tok,
                "author_display_name": "Elton B.",
                "author_bio": "Updated bio.",
                "author_avatar_asset_fk": avatar_asset["record_uuid"],
                "author_links_text": "Site | https://example.com",
            },
            follow_redirects=True,
        )
        self.assertEqual(edit_resp.status_code, 200)
        self.assertEqual(crud.get_record("AuthorProfile", author_uuid)["author_display_name"], "Elton B.")

        # Delete author detaches page_author_uuid_fk cleanly
        del_resp = client.post(
            f"/editorial/authors/delete/{author_uuid}",
            data={"_csrf_token": csrf_tok},
            follow_redirects=True,
        )
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(crud.list_records("AuthorProfile"), [])
        for page_row in crud.list_records("PageRecord"):
            self.assertIsNone(page_row.get("page_author_uuid_fk"))


if __name__ == "__main__":
    unittest.main()

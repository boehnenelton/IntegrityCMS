"""Regression tests for V535 / PKG208 Admin Sub-Tab Views, 1-Section Authors & Active Author."""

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


class TestV535SubTabViewsAndAuthors(unittest.TestCase):
    """Verify AGENTS.md verbatim rule, sidebar cleanup, sub-tab views, and active author stamping."""

    REPO_ROOT = Path(__file__).resolve().parent.parent

    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="icms_v535_"))
        shutil.copytree(self.REPO_ROOT / "resources", self.tmp_dir / "resources")
        self.paths = CMSPaths(self.tmp_dir)
        self.crud = EntityCRUDService(self.paths)
        self.app = create_app(self.paths)
        self.app.testing = True
        self.client = self.app.test_client()
        with self.client.session_transaction() as sess:
            sess["_cms_csrf_token"] = "v535-csrf"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_v535_agents_md_contains_verbatim_subtab_and_author_spec(self) -> None:
        agents_text = (self.REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("## Admin Dashboard Sub-Tab Views & Active Author Specification", agents_text)
        self.assertIn("authors only needs 1 main section", agents_text)
        self.assertIn("sub tab switcher at the top of project section", agents_text)

    def test_v535_sidebar_and_editorial_subtabs(self) -> None:
        resp = self.client.get("/editorial")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn('href="/authors">Authors</a>', body)
        self.assertNotIn("Editorial Categories</a>", body)
        self.assertNotIn("Editorial Authors</a>", body)
        self.assertIn('aria-label="Editorial Sections"', body)
        self.assertIn('href="/editorial/categories">Categories</a>', body)

        cat_resp = self.client.get("/editorial/categories")
        self.assertEqual(cat_resp.status_code, 200)
        self.assertIn('aria-label="Editorial Sections"', cat_resp.get_data(as_text=True))

    def test_v535_projects_subtabs_isolate_sections(self) -> None:
        cats = self.crud.list_records("Category")
        proj = self.crud.create_record(
            "ProjectShowcase",
            {
                "project_title": "Tabbed Project",
                "project_slug": "tabbed-project",
                "project_cat_uuid_fk": cats[0][FIELDS.RECORD_UUID],
                "project_status": "published",
            },
        )
        pid = proj[FIELDS.RECORD_UUID]

        edit_html = self.client.get(f"/projects?project_uuid={pid}&tab=edit").get_data(as_text=True)
        self.assertIn('aria-label="Projects Sections"', edit_html)
        self.assertIn("Edit Project: Tabbed Project", edit_html)
        self.assertNotIn("Project Media Subdirectory", edit_html)
        self.assertNotIn("Project Sub-Pages", edit_html)
        self.assertNotIn("Linked Editorial Posts", edit_html)

        sub_html = self.client.get(f"/projects?project_uuid={pid}&tab=subpages").get_data(as_text=True)
        self.assertIn("Project Sub-Pages", sub_html)
        self.assertNotIn("Edit Project: Tabbed Project", sub_html)

        media_html = self.client.get(f"/projects?project_uuid={pid}&tab=media").get_data(as_text=True)
        self.assertIn("Project Media Subdirectory", media_html)
        self.assertNotIn("Project Sub-Pages", media_html)

        posts_html = self.client.get(f"/projects?project_uuid={pid}&tab=posts").get_data(as_text=True)
        self.assertIn("Linked Editorial Posts", posts_html)
        self.assertNotIn("Project Media Subdirectory", posts_html)

    def test_v535_authors_two_subtabs_and_active_author_post_linking(self) -> None:
        # Create author in sub-tab 1 (Manage & Active Author)
        create_resp = self.client.post(
            "/authors",
            data={"_csrf_token": "v535-csrf", "author_display_name": "Elton B", "author_bio": "Initial bio."},
            follow_redirects=False,
        )
        self.assertEqual(create_resp.status_code, 302)
        author_rec = self.crud.list_records("AuthorProfile")[0]
        aid = author_rec[FIELDS.RECORD_UUID]

        # Set active author in sub-tab 1
        act_resp = self.client.post(
            "/authors/active",
            data={"_csrf_token": "v535-csrf", "active_author_uuid": aid},
            follow_redirects=False,
        )
        self.assertEqual(act_resp.status_code, 302)
        self.assertEqual(self.crud.get_site_config_map().get("default_author_uuid"), aid)

        # Sub-tab 1 shows Active badge; Sub-tab 2 shows Edit Author Profile form
        manage_html = self.client.get("/authors?tab=manage").get_data(as_text=True)
        self.assertIn('aria-label="Authors Sections"', manage_html)
        self.assertIn("Manage &amp; Active Author", manage_html)
        self.assertIn("Clear Active Author", manage_html)

        profiles_html = self.client.get(f"/authors?tab=profiles&author_uuid={aid}").get_data(as_text=True)
        self.assertIn("Edit Author Profile", profiles_html)
        self.assertIn("Initial bio.", profiles_html)

        # Create a post via /editorial/new without explicit author -> auto-links to active author
        cat_uuid = self.crud.list_records("Category")[0][FIELDS.RECORD_UUID]
        post_resp = self.client.post(
            "/editorial/new",
            data={
                "_csrf_token": "v535-csrf",
                "page_title": "Active Author Post",
                "page_slug": "active-author-post",
                "page_type": "blog",
                "page_status": "published",
                "page_cat_uuid_fk": cat_uuid,
                "page_author_uuid_fk": "",
                "page_template_key": "scaffold_blog_post.html",
                "content_body": "<p>Body</p>",
            },
            follow_redirects=False,
        )
        self.assertEqual(post_resp.status_code, 302)
        created_page = next(
            p for p in self.crud.list_records("PageRecord") if p.get(FIELDS.PAGE_SLUG) == "active-author-post"
        )
        self.assertEqual(created_page.get(FIELDS.PAGE_AUTHOR_UUID_FK), aid)

        # Build static site -> post header & feed display author, profile links to canonical post URL
        rep = StaticSiteBuilder(self.paths).build()
        self.assertTrue(rep["ok"])
        profile_html = (self.paths.builds_dir / "author" / "elton-b" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Active Author Post", profile_html)
        self.assertIn("../../blog/", profile_html)


if __name__ == "__main__":
    unittest.main()

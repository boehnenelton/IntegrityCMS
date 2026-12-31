"""
V478 Verification & Hardening Suite: [F1] Projects Taxonomy
(Multi-Page Project Hub, Top Sub-Tab Switcher, Labeled External Resource Links,
Linked Published Editorial Posts, GitHub Sync Non-Clobbering, and Admin CRUD).
"""

from __future__ import annotations

import re
import shutil
import tempfile
import unittest
from pathlib import Path

from src.domain.dom_projects import (
    merge_github_stats_into_meta,
    normalize_external_links,
    normalize_sub_pages,
    parse_external_links_text,
    parse_project_meta,
    render_project_markdown,
)
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_github import GitHubPortfolioService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_projects import ProjectService
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


class TestV478ProjectsTaxonomy(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_domain_external_links_and_subpages_hardening(self) -> None:
        raw_links = (
            "Docs | https://example.com/docs\n"
            "Evil JS | javascript:alert(1)\n"
            "Evil Data | data:text/html,<script>alert(1)</script>\n"
            "Docs Dup | https://example.com/docs\n"
            "https://example.com/releases\n"
        )
        links = parse_external_links_text(raw_links)
        self.assertEqual(len(links), 2)
        self.assertEqual(links[0], {"label": "Docs", "url": "https://example.com/docs"})
        self.assertEqual(links[1]["url"], "https://example.com/releases")

        # Reserved slug & collision deduplication
        pages = normalize_sub_pages(
            [
                {"title": "Overview", "slug": "overview", "order": 2, "body_md": "One"},
                {"title": "Specs", "slug": "specs", "order": 1, "body_md": "Two"},
                {"title": "Specs Duplicate", "slug": "specs", "order": 3, "body_md": "Three"},
            ]
        )
        self.assertEqual([item["slug"] for item in pages], ["specs", "page-overview", "specs-2"])

        # XSS sanitization in project Markdown
        safe_html = render_project_markdown("# Heading\n<script>alert(1)</script><img src=x onerror=alert(2)>")
        self.assertIn('<h1 id="heading">Heading</h1>', safe_html)
        self.assertNotIn("<script", safe_html.lower())
        self.assertNotIn("onerror", safe_html.lower())

        # Cap enforcement
        many_links = normalize_external_links([{"label": f"L{idx}", "url": f"https://example.com/{idx}"} for idx in range(60)])
        self.assertEqual(len(many_links), 40)

    def test_project_hub_build_tabs_subpages_links_and_draft_isolation(self) -> None:
        svc = ProjectService(self.paths)
        crud = EntityCRUDService(self.paths)

        project = svc.create_project(
            title="Alpha Engine",
            subtitle="Deterministic 105 runtime",
            tech_stack="Python, BEJSON",
            github_url="https://github.com/boehnenelton/alpha-engine",
            demo_url="https://alpha.example.com",
            overview_md="## Overview\nCore engine overview.<script>alert(9)</script>",
            external_links=[
                {"label": "API Spec", "url": "https://docs.example.com/api"},
                {"label": "Bad Link", "url": "javascript:void(0)"},
            ],
        )
        proj_uuid = project["record_uuid"]

        svc.upsert_sub_page(proj_uuid, "Architecture", "### Architecture\nSix-tier layout.", sub_slug="architecture", order=1)
        svc.upsert_sub_page(proj_uuid, "Roadmap", "### Roadmap\nMilestone details.", sub_slug="roadmap", order=2)

        # Sync GitHub stats and confirm overview_md, external_links, and sub_pages are preserved
        gh_svc = GitHubPortfolioService(self.paths)
        sync_res = gh_svc.sync_project_stats(
            proj_uuid,
            fetcher=lambda url: {"stargazers_count": 42, "forks_count": 7, "language": "Python", "open_issues_count": 1},
        )
        self.assertTrue(sync_res["ok"])
        refreshed = crud.get_record("ProjectShowcase", proj_uuid)
        parsed_meta = parse_project_meta(refreshed["project_spec_meta_json"])
        self.assertEqual(parsed_meta["stats"]["stars"], 42)
        self.assertEqual(len(parsed_meta["sub_pages"]), 2)
        self.assertEqual(len(parsed_meta["external_links"]), 1)

        # Link one published blog post and one draft blog post to this project
        crud.create_record(
            "PageRecord",
            {
                "page_slug": "alpha-release-post",
                "page_title": "Alpha Engine 1.0 Release",
                "page_excerpt": "Release notes for Alpha.",
                "page_status": "published",
                "page_type": "post",
                "page_project_uuid_fk": proj_uuid,
            },
            body_markdown="Published release post body.",
        )
        crud.create_record(
            "PageRecord",
            {
                "page_slug": "alpha-secret-draft",
                "page_title": "Secret Unreleased Draft",
                "page_excerpt": "Should never leak.",
                "page_status": "draft",
                "page_type": "post",
                "page_project_uuid_fk": proj_uuid,
            },
            body_markdown="Draft body.",
        )

        build_res = StaticSiteBuilder(self.paths).build()
        self.assertTrue(build_res["ok"], build_res)

        feed_html = (self.paths.builds_dir / "projects" / "index.html").read_text(encoding="utf-8")
        self.assertIn("becss-breadcrumbs", feed_html)
        self.assertIn("Alpha Engine", feed_html)

        hub_html = (self.paths.builds_dir / "projects" / "alpha-engine" / "index.html").read_text(encoding="utf-8")
        self.assertIn("becss-breadcrumbs", hub_html)
        self.assertIn("data-becss-project-tabs", hub_html)
        self.assertIn('data-becss-tab-target="overview"', hub_html)
        self.assertIn('data-becss-tab-target="sub-architecture"', hub_html)
        self.assertIn('data-becss-tab-target="sub-roadmap"', hub_html)
        self.assertIn('data-becss-tab-target="resources"', hub_html)
        self.assertIn('data-becss-tab-target="posts"', hub_html)
        self.assertIn("API Spec", hub_html)
        self.assertIn("https://docs.example.com/api", hub_html)
        self.assertIn("Alpha Engine 1.0 Release", hub_html)
        self.assertNotIn("Secret Unreleased Draft", hub_html)
        self.assertNotIn("<script>alert(9)</script>", hub_html)
        self.assertIn("stars: 42", hub_html)

        # Standalone sub-page HTML exists with breadcrumbs and tab switcher
        arch_html = (self.paths.builds_dir / "projects" / "alpha-engine" / "architecture" / "index.html").read_text(encoding="utf-8")
        self.assertIn("becss-breadcrumbs", arch_html)
        self.assertIn("Six-tier layout.", arch_html)
        self.assertIn('href="../index.html"', arch_html)
        self.assertIn('href="../roadmap/index.html"', arch_html)

        # Deleting project detaches linked editorial posts cleanly
        self.assertTrue(svc.delete_project(proj_uuid))
        for page_row in crud.list_records("PageRecord"):
            self.assertIsNone(page_row.get("page_project_uuid_fk"))

    def test_admin_portfolio_routes_and_csrf_hardening(self) -> None:
        app = create_app(self.paths)
        app.config["TESTING"] = True
        client = app.test_client()

        get_new = client.get("/projects/new")
        self.assertEqual(get_new.status_code, 200)
        match = re.search(r'name="_csrf_token" value="([^"]+)"', get_new.get_data(as_text=True))
        self.assertIsNotNone(match)
        csrf_tok = match.group(1)

        # Unsigned POST rejected with 403
        unauth = client.post("/projects/new", data={"project_title": "No CSRF"})
        self.assertEqual(unauth.status_code, 403)

        # Create project via admin POST
        create_resp = client.post(
            "/projects/new",
            data={
                "_csrf_token": csrf_tok,
                "project_title": "Beta Toolkit",
                "project_sub": "CLI utilities",
                "project_tech_stack": "Python",
                "overview_md": "Overview text.",
                "external_links_text": "Manual | https://beta.example.com/manual",
            },
            follow_redirects=True,
        )
        self.assertEqual(create_resp.status_code, 200)
        self.assertIn("Beta Toolkit", create_resp.get_data(as_text=True))

        crud = EntityCRUDService(self.paths)
        projects = crud.list_records("ProjectShowcase")
        self.assertEqual(len(projects), 1)
        proj_uuid = projects[0]["record_uuid"]

        # Add sub-page via admin POST
        sub_resp = client.post(
            f"/projects/{proj_uuid}/pages/new",
            data={
                "_csrf_token": csrf_tok,
                "sub_title": "Install Guide",
                "sub_slug": "install",
                "sub_order": "1",
                "sub_body_md": "Run `pip install beta`.",
            },
            follow_redirects=True,
        )
        self.assertEqual(sub_resp.status_code, 200)
        self.assertIn("Install Guide", sub_resp.get_data(as_text=True))

        # Edit sub-page via admin POST
        edit_sub = client.post(
            f"/projects/{proj_uuid}/pages/install/edit",
            data={
                "_csrf_token": csrf_tok,
                "sub_title": "Quickstart",
                "sub_slug": "quickstart",
                "sub_order": "1",
                "sub_body_md": "Updated quickstart.",
            },
            follow_redirects=True,
        )
        self.assertEqual(edit_sub.status_code, 200)
        self.assertIn("Quickstart", edit_sub.get_data(as_text=True))

        # Delete sub-page via admin POST
        del_sub = client.post(
            f"/projects/{proj_uuid}/pages/quickstart/delete",
            data={"_csrf_token": csrf_tok},
            follow_redirects=True,
        )
        self.assertEqual(del_sub.status_code, 200)
        self.assertEqual(ProjectService(self.paths).list_sub_pages(proj_uuid), [])

        # Delete project via admin POST
        del_proj = client.post(
            f"/projects/delete/{proj_uuid}",
            data={"_csrf_token": csrf_tok},
            follow_redirects=True,
        )
        self.assertEqual(del_proj.status_code, 200)
        self.assertEqual(crud.list_records("ProjectShowcase"), [])

        # Merge helper smoke check
        merged = merge_github_stats_into_meta('{"overview_md": "Keep me"}', {"stars": 5})
        self.assertEqual(parse_project_meta(merged)["overview_md"], "Keep me")
        self.assertEqual(parse_project_meta(merged)["stats"]["stars"], 5)


if __name__ == "__main__":
    unittest.main()

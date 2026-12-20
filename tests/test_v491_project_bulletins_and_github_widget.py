"""
V491 / PKG158 Tests: Editorial-to-Project Binding & Admin Filter, Compact Project-Scoped
Bulletin Feed of Links, Enriched GitHub Repo Widget, and Home Page Widgets.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_github import GitHubPortfolioService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_projects import ProjectService
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


class TestV491ProjectBulletinsAndGithubWidget(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.root / "resources")
        self.paths = CMSPaths.from_root(self.root)
        bootstrap_cms(self.paths)
        self.crud = EntityCRUDService(self.paths)
        self.svc = ProjectService(self.paths)
        self.app = create_app(self.paths)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_project_bulletin_feed_github_widget_and_editorial_filter(self) -> None:
        proj = self.svc.create_project(
            title="Orbit CLI",
            slug="orbit-cli",
            subtitle="Fast local pipeline tool",
            bindings={"project_repo": "https://github.com/boehnenelton/orbit-cli"},
        )
        proj_uuid = proj["record_uuid"]

        # Mocked GitHub API sync enriches widget metadata
        def _fake_gh(_url: str) -> dict:
            return {
                "stargazers_count": 128,
                "forks_count": 14,
                "language": "Python",
                "open_issues_count": 3,
                "default_branch": "main",
                "license": {"spdx_id": "MIT"},
                "description": "Local-first deterministic CLI pipelines.",
                "pushed_at": "2026-12-19T12:00:00Z",
                "topics": ["bejson", "python", "cli"],
            }

        sync_res = GitHubPortfolioService(self.paths).sync_project_stats(proj_uuid, fetcher=_fake_gh)
        self.assertTrue(sync_res["ok"], sync_res)

        # Bind one published editorial post + one draft editorial post to Orbit CLI, plus one unrelated post
        self.crud.create_record(
            "PageRecord",
            {
                "page_slug": "orbit-v2-release",
                "page_title": "Orbit CLI v2.0 Shipped",
                "page_excerpt": "New streaming runner and zero-copy parser.",
                "page_status": "published",
                "page_type": "blog",
                "page_project_uuid_fk": proj_uuid,
            },
            body_markdown="Full editorial writeup for Orbit CLI v2.0.",
        )
        self.crud.create_record(
            "PageRecord",
            {
                "page_slug": "orbit-draft-note",
                "page_title": "Orbit Internal Draft",
                "page_status": "draft",
                "page_type": "blog",
                "page_project_uuid_fk": proj_uuid,
            },
            body_markdown="Hidden draft.",
        )
        self.crud.create_record(
            "PageRecord",
            {
                "page_slug": "unrelated-editorial",
                "page_title": "Unrelated Editorial Post",
                "page_status": "published",
                "page_type": "blog",
            },
            body_markdown="Not bound to Orbit.",
        )

        # Editorial admin filter by ?project=<uuid> shows only project-bound posts
        ed_resp = self.client.get(f"/editorial?project={proj_uuid}")
        self.assertEqual(ed_resp.status_code, 200)
        ed_html = ed_resp.get_data(as_text=True)
        self.assertIn("Orbit CLI v2.0 Shipped", ed_html)
        self.assertNotIn("Unrelated Editorial Post", ed_html)

        # Configure Home Page widgets: top = project_bulletin_feed, mid_left = github_repo_widget
        self.crud.set_site_configs(
            {
                "home_top_widget_type": "project_bulletin_feed",
                "home_top_widget_config": json.dumps(
                    {"heading": "Orbit Bulletins", "project_slug": "orbit-cli", "limit": "5"}
                ),
                "home_mid_left_widget_type": "github_repo_widget",
                "home_mid_left_widget_config": json.dumps(
                    {"heading": "Orbit Repo", "project_slug": "orbit-cli", "repo_url": ""}
                ),
            },
            group="home_layout",
        )

        build_res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)

        # Project hub renders both the compact project bulletin feed AND enriched GitHub repo widget
        proj_html = (self.paths.builds_dir / "projects" / "orbit-cli" / "index.html").read_text(encoding="utf-8")
        self.assertIn("becss-project-bulletins", proj_html)
        self.assertIn("becss-bulletin-box", proj_html)
        self.assertIn("Orbit CLI v2.0 Shipped", proj_html)
        self.assertNotIn("Orbit Internal Draft", proj_html)
        self.assertIn("becss-gh-widget", proj_html)
        self.assertIn("boehnenelton/orbit-cli", proj_html)
        self.assertIn("Local-first deterministic CLI pipelines.", proj_html)
        self.assertIn("MIT", proj_html)
        self.assertIn("https://github.com/boehnenelton/orbit-cli/releases", proj_html)
        self.assertIn("bejson", proj_html)

        # Home page renders both new home widgets cleanly
        home_html = (self.paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("Orbit Bulletins", home_html)
        self.assertIn("Orbit CLI v2.0 Shipped", home_html)
        self.assertIn("Orbit Repo", home_html)
        self.assertIn("https://github.com/boehnenelton/orbit-cli/issues", home_html)


if __name__ == "__main__":
    unittest.main()

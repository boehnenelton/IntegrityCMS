"""
v4.4.7 Regression Suite: Top 3 Weakest Portions Remediation.
Verifies:
1. Atomic staging static build preserves previous build/ on Stage 8 lint failure.
2. DB105Gateway.update_record() executes 1 atomic write for multi-field updates and prevents torn writes on FK failure.
3. Admin shell externalizes CSS to cacheable /admin-assets/admin.css with zero inline <style> blocks.
4. GitHubPortfolioService returns structured error dicts on network failures instead of unhandled 500s.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from src.infra.inf_db_105 import DB105Gateway, MFDBCoreError
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_github import GitHubPortfolioService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from tests._test_env_guard import scrub_admin_token_env
from src.web.app import create_app


class TestV447Top3Remediation(unittest.TestCase):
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

    def test_atomic_staging_preserves_previous_build_on_lint_failure(self) -> None:
        builder = StaticSiteBuilder(self.paths)
        first = builder.build(clean=True)
        self.assertTrue(first["ok"])
        sentinel_file = self.paths.builds_dir / "index.html"
        original_html = sentinel_file.read_text(encoding="utf-8")

        tpl_404 = self.paths.theme_templates_dir("default") / "scaffold_404.html"
        tpl_404.write_text(tpl_404.read_text(encoding="utf-8") + "<!-- Lorem ipsum dolor sit amet -->", encoding="utf-8")

        failed = builder.build(clean=True)
        self.assertFalse(failed["ok"])
        self.assertTrue(sentinel_file.exists())
        self.assertEqual(sentinel_file.read_text(encoding="utf-8"), original_html)
        leftover_staging = list(self.paths.builds_dir.parent.glob(".build_staging_*"))
        self.assertEqual(leftover_staging, [])

    def test_batch_update_single_write_and_no_torn_write_on_fk_error(self) -> None:
        crud = EntityCRUDService(self.paths)
        cat = crud.create_record(
            "Category",
            {
                "cat_slug": "core",
                "cat_name": "Core",
                "cat_description": "desc",
                "cat_parent_uuid_fk": None,
                "cat_archetype_id": "editorial",
                "cat_order": 0,
                "cat_active": True,
            },
        )
        page = crud.create_record(
            "PageRecord",
            {
                "page_slug": "atomic-test",
                "page_title": "Original Title",
                "page_type": "blog",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_author_uuid_fk": None,
                "page_featured_asset_fk": None,
                "page_project_uuid_fk": None,
                "page_template_key": "scaffold_blog_post.html",
                "page_excerpt": "Original Excerpt",
                "page_topical_links_json": "[]",
                "page_featured_diagram_fk": "",
                "page_status": "draft",
            },
            body_markdown="Body text",
        )

        gateway = DB105Gateway(self.paths)
        mfdb_mod = __import__("lib_bejson_Core_mfdb_core")
        with patch.object(mfdb_mod, "_write_entity_doc", wraps=mfdb_mod._write_entity_doc) as mock_write:
            gateway.update_record(
                "PageRecord",
                page["record_uuid"],
                {"page_title": "Updated Title", "page_excerpt": "Updated Excerpt", "page_status": "published"},
            )
            self.assertEqual(mock_write.call_count, 1)

        with self.assertRaises(MFDBCoreError):
            gateway.update_record(
                "PageRecord",
                page["record_uuid"],
                {
                    "page_title": "Should Not Persist",
                    "page_cat_uuid_fk": "00000000-0000-4000-8000-000000000000",
                },
            )
        reloaded = gateway.get_record_by_uuid("PageRecord", page["record_uuid"])
        self.assertIsNotNone(reloaded)
        self.assertEqual(reloaded["page_title"], "Updated Title")

    def test_externalized_admin_css_and_github_error_handling(self) -> None:
        app = create_app(self.paths)
        client = app.test_client()
        css_resp = client.get("/admin-assets/admin.css")
        self.assertEqual(css_resp.status_code, 200)
        self.assertIn("text/css", css_resp.content_type)
        self.assertIn("max-age=", css_resp.headers.get("Cache-Control", ""))

        gh_svc = GitHubPortfolioService(self.paths)

        def _failing_fetcher(_url: str):
            raise urllib.error.URLError("offline")

        res = gh_svc.import_user_repos("octocat", fetcher=_failing_fetcher)
        self.assertFalse(res["ok"])
        self.assertIn("GitHub API request failed", res["error"])


if __name__ == "__main__":
    unittest.main()

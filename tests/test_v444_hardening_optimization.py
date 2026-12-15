"""
Regression tests for v4.4.4 Hardening, Optimization & Refinement pass.
"""

from __future__ import annotations

import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.domain.dom_strategy_renderers import BuildContext, DocumentRenderer
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_preview_server import PreviewServerManager
from tests._test_env_guard import scrub_admin_token_env
from src.web.app import create_app


def _extract_csrf(html_text: str) -> str:
    match = re.search(r'name="_csrf_token"\s+value="([^"]+)"', html_text)
    if not match:
        match = re.search(r'value="([^"]+)"\s+name="_csrf_token"', html_text)
    return match.group(1) if match else ""


class TestV444HardeningOptimization(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        repo_root = Path(__file__).resolve().parents[1]
        shutil.copytree(repo_root / "resources", self.root / "resources")
        self.paths = CMSPaths.from_root(self.root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _make_build_ctx(self) -> BuildContext:
        return BuildContext(
            site_title="Test",
            site_description="Desc",
            theme_name="dark",
            templates_dir=self.paths.theme_templates_dir("default"),
            nav_links_builder=lambda rel: "",
            social_links_html="",
            ad_builder=lambda zone, rel: "",
            categories_by_uuid={},
            authors_by_uuid={},
            assets_by_uuid={},
            projects_by_uuid={},
            read_body=lambda uid: {"body_html": "<p>Body</p>", "body_markdown": "Body"},
            slots={},
        )

    def test_build_context_caches_loaded_templates(self) -> None:
        build_ctx = self._make_build_ctx()
        orig_read_text = Path.read_text
        call_count = 0

        def counting_read_text(path_obj: Path, *args, **kwargs) -> str:
            nonlocal call_count
            call_count += 1
            return orig_read_text(path_obj, *args, **kwargs)

        with patch.object(Path, "read_text", new=counting_read_text):
            first = build_ctx.load_template("skeletons/editorial/page.html")
            second = build_ctx.load_template("skeletons/editorial/page.html")
            self.assertEqual(first, second)
            self.assertEqual(call_count, 1)

    def test_preview_server_rejects_invalid_port(self) -> None:
        manager = PreviewServerManager(self.paths)
        bad_range = manager.start(port=99999)
        self.assertFalse(bad_range["ok"])
        bad_type = manager.start(port="not-a-port")  # type: ignore[arg-type]
        self.assertFalse(bad_type["ok"])

    def test_security_headers_include_permissions_policy_and_no_store(self) -> None:
        app = create_app(self.paths)
        client = app.test_client()
        resp = client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("Permissions-Policy"), "camera=(), microphone=(), geolocation=()")
        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
        asset_resp = client.get("/admin-assets/admin.js")
        self.assertEqual(asset_resp.status_code, 200)
        self.assertNotEqual(asset_resp.headers.get("Cache-Control"), "no-store")

    def test_social_and_ads_tables_render_actions_and_delete(self) -> None:
        app = create_app(self.paths)
        client = app.test_client()

        social_get = client.get("/social")
        csrf = _extract_csrf(social_get.get_data(as_text=True))
        client.post(
            "/social",
            data={"_csrf_token": csrf, "social_platform_name": "GitHub", "social_target_url": "https://github.com/test", "social_order": "1"},
        )
        social_html = client.get("/social").get_data(as_text=True)
        self.assertIn("<th>Actions</th><th>Platform</th><th>URL</th>", social_html)
        self.assertIn("GitHub", social_html)

        crud = EntityCRUDService(self.paths)
        social_rows = crud.list_records("SocialLink")
        self.assertEqual(len(social_rows), 1)
        client.post(
            "/social",
            data={"_csrf_token": csrf, "action": "delete", "record_uuid": social_rows[0]["record_uuid"]},
        )
        self.assertEqual(len(crud.list_records("SocialLink")), 0)

        ads_get = client.get("/ads")
        csrf = _extract_csrf(ads_get.get_data(as_text=True))
        client.post(
            "/ads",
            data={"_csrf_token": csrf, "ad_name": "Banner1", "ad_target_url": "https://example.com", "ad_zone": "header"},
        )
        ads_html = client.get("/ads").get_data(as_text=True)
        self.assertIn("<th>Actions</th><th>Name</th><th>Zone</th><th>Status</th>", ads_html)
        self.assertIn("Banner1", ads_html)

    def test_document_renderer_handles_non_numeric_toc_order_safely(self) -> None:
        build_ctx = self._make_build_ctx()
        docs = [
            {
                "record_uuid": "doc-1",
                "doc_slug": "guide-one",
                "doc_title": "Guide One",
                "doc_toc_order": "not-a-number",
                "doc_status": "published",
                "doc_cat_uuid_fk": None,
            }
        ]
        outputs = DocumentRenderer().render(build_ctx, docs, {})
        self.assertIn("docs/index.html", outputs)
        self.assertIn("Guide One", outputs["docs/index.html"])


if __name__ == "__main__":
    unittest.main()

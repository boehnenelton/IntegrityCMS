"""
V479 Red-Team Hostile Audit & Hardening Verification Suite (RTA-P01..RTA-P09):
- FK integrity validation (Category & image/gif MediaAsset only)
- Sub-page cap ValueError enforcement & exact slug return with duplicate titles
- Deterministic colliding project_slug disambiguation across PortfolioRenderer & EditorialRenderer
- Linked static page (page_type='page') routes to page/ instead of blog/
- Template token injection ({{ SITE_TITLE }}) & javascript: Markdown link neutralization
- becss-site.js zero querySelector interpolation on #tab- hash
- POST /projects/github/sync HTML redirect vs JSON negotiation
"""

from __future__ import annotations

import re
import shutil
import tempfile
import unittest
from pathlib import Path

from src.domain.dom_projects import MAX_SUB_PAGES
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_media import MediaService
from src.services.svc_projects import ProjectService
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


class TestV479ProjectsRedTeamAudit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_rta_p02_invalid_fk_and_non_image_asset_rejected(self) -> None:
        svc = ProjectService(self.paths)

        with self.assertRaises(ValueError):
            svc.create_project(title="Bad Cat", cat_uuid_fk="00000000-0000-4000-8000-000000000000")

        with self.assertRaises(ValueError):
            svc.create_project(title="Bad Asset", featured_asset_fk="00000000-0000-4000-8000-000000000001")

        # Upload a non-image PDF asset and ensure it is rejected as a project featured hero image
        media_svc = MediaService(self.paths)
        pdf_res = media_svc.upload_bytes("spec.pdf", b"%PDF-1.4\n%%EOF\n", domain="download")
        pdf_uuid = pdf_res["asset"]["record_uuid"]
        with self.assertRaises(ValueError):
            svc.create_project(title="PDF Hero", featured_asset_fk=pdf_uuid)

    def test_rta_p04_subpage_cap_and_exact_slug_return(self) -> None:
        svc = ProjectService(self.paths)
        proj = svc.create_project(title="Cap Test")
        proj_uuid = proj["record_uuid"]

        first = svc.upsert_sub_page(proj_uuid, "Notes", "Body 1", sub_slug="notes", order=1)
        second = svc.upsert_sub_page(proj_uuid, "Notes", "Body 2", sub_slug="notes", order=1)
        self.assertEqual(first["slug"], "notes")
        self.assertEqual(second["slug"], "notes-2")
        self.assertEqual(second["body_md"], "Body 2")

        for idx in range(2, MAX_SUB_PAGES):
            svc.upsert_sub_page(proj_uuid, f"Page {idx}", f"Body {idx}", order=idx)

        with self.assertRaises(ValueError):
            svc.upsert_sub_page(proj_uuid, "Overflow Page", "Should fail")

    def test_rta_p05_p06_p08_slug_collision_page_type_and_token_xss_neutralization(self) -> None:
        crud = EntityCRUDService(self.paths)
        svc = ProjectService(self.paths)

        # Create two projects directly with colliding slugs (simulating legacy/imported DB)
        p1 = crud.create_record(
            "ProjectShowcase",
            {
                "project_slug": "collide",
                "project_title": "Project One {{ SITE_TITLE }}",
                "project_sub": "Summary {{ SITE_TITLE }}",
                "project_era": "105",
                "project_tech_stack": "Python",
                "project_cat_uuid_fk": None,
                "project_featured_asset_fk": None,
                "project_github_url": "",
                "project_demo_url": "",
                "project_spec_meta_json": "{}",
            },
        )
        p2 = crud.create_record(
            "ProjectShowcase",
            {
                "project_slug": "collide",
                "project_title": "Project Two",
                "project_sub": "Second colliding project",
                "project_era": "105",
                "project_tech_stack": "BEJSON",
                "project_cat_uuid_fk": None,
                "project_featured_asset_fk": None,
                "project_github_url": "",
                "project_demo_url": "",
                "project_spec_meta_json": "{}",
            },
        )

        # Inject Markdown XSS + template token syntax into overview & sub-page
        svc.update_project(
            project_uuid=p1["record_uuid"],
            title="Project One {{ SITE_TITLE }}",
            slug="collide",
            overview_md="See [evil](javascript:alert(1)) and {{ SITE_TITLE }}",
            external_links=[{"label": "Docs {{ SITE_TITLE }}", "url": "https://example.com/docs"}],
        )
        svc.upsert_sub_page(
            p1["record_uuid"],
            "Security {{ SITE_TITLE }}",
            "Check [bad](javascript:alert(2)) and {{ PAGE_TITLE }}",
            sub_slug="security",
            order=1,
        )

        # Link a static editorial page (page_type='page') to p2
        crud.create_record(
            "PageRecord",
            {
                "page_slug": "about-p2",
                "page_title": "About Project Two",
                "page_excerpt": "Static page linked to p2.",
                "page_status": "published",
                "page_type": "page",
                "page_project_uuid_fk": p2["record_uuid"],
            },
            body_markdown="Static page content.",
        )

        build_res = StaticSiteBuilder(self.paths).build()
        self.assertTrue(build_res["ok"], build_res)
        self.assertEqual(build_res["token_violations"], {})

        # Both colliding projects exist as distinct HTML hubs
        hub_a = self.paths.builds_dir / "projects" / "collide" / "index.html"
        hub_b = self.paths.builds_dir / "projects" / "collide-2" / "index.html"
        self.assertTrue(hub_a.exists())
        self.assertTrue(hub_b.exists())

        combined = hub_a.read_text(encoding="utf-8") + hub_b.read_text(encoding="utf-8")
        self.assertNotIn("javascript:alert", combined)
        # Linked static page uses page/ prefix, not blog/
        self.assertIn("page/uncategorized/about-p2/index.html", combined)
        self.assertNotIn("blog/uncategorized/about-p2/index.html", combined)

    def test_rta_p03_becss_site_js_no_selector_interpolation(self) -> None:
        js_text = (self.project_root / "resources" / "scripts" / "becss-site.js").read_text(encoding="utf-8")
        self.assertNotIn('[data-becss-tab-panel="\' +', js_text)
        self.assertIn("function hasPanel(targetId)", js_text)

    def test_rta_p07_github_sync_html_redirect_negotiation(self) -> None:
        app = create_app(self.paths)
        app.config["TESTING"] = True
        client = app.test_client()

        get_new = client.get("/projects/new")
        match = re.search(r'name="_csrf_token" value="([^"]+)"', get_new.get_data(as_text=True))
        self.assertIsNotNone(match)
        csrf_tok = match.group(1)

        # HTML browser submit on missing project_uuid redirects with flash instead of raw JSON
        resp_html = client.post(
            "/projects/github/sync",
            data={"_csrf_token": csrf_tok, "project_uuid": "missing-uuid"},
            headers={"Accept": "text/html"},
        )
        self.assertEqual(resp_html.status_code, 302)
        with client.session_transaction() as sess:
            self.assertEqual(sess.get("_cms_flash", {}).get("level"), "err")

        # JSON API submit returns 400 JSON
        resp_json = client.post(
            "/projects/github/sync",
            data={"_csrf_token": csrf_tok, "project_uuid": "missing-uuid"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(resp_json.status_code, 400)
        self.assertFalse(resp_json.get_json()["ok"])


if __name__ == "__main__":
    unittest.main()

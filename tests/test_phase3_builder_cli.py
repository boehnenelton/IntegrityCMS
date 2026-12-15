"""
Phase 3 Exit Gate Verification Suite: Static Site Builder & Headless CLI.
Verifies:
- Full 8-stage static build works headlessly without Flask
- All enabled archetypes emit valid HTML with 0 fluff/token violations
- Stage 6 prunes unreferenced images from storage/builds/assets/ while keeping active backdrop + referenced assets
- PreviewServerManager starts on an ephemeral port, serves index.html over HTTP 200, and stops cleanly
- cms_cli.py build + lint + preview --once + deploy --dry-run work end-to-end
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_preview_server import PreviewServerManager
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_site_registry import SiteRegistryService


class TestPhase3BuilderCLI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        # Copy resources (styles, templates, default_brand_assets) into isolated test workspace
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)
        self.crud = EntityCRUDService(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _seed_sample_site(self) -> None:
        cat = self.crud.create_record(
            "Category",
            {
                "cat_slug": "systems",
                "cat_name": "Systems",
                "cat_description": "Systems engineering",
                "cat_parent_uuid_fk": None,
                "cat_archetype_id": "editorial",
                "cat_order": 1,
                "cat_active": True,
            },
        )
        cat_uuid = cat["record_uuid"]

        author = self.crud.create_record(
            "AuthorProfile",
            {
                "author_display_name": "Elton Boehnen",
                "author_bio": "BEJSON Creator",
                "author_avatar_asset_fk": None,
                "author_links_json": "[]",
            },
        )
        author_uuid = author["record_uuid"]

        proj = self.crud.create_record(
            "ProjectShowcase",
            {
                "project_slug": "bejson-105",
                "project_title": "BEJSON 105",
                "project_sub": "Integrity Era Format",
                "project_era": "105",
                "project_tech_stack": "Python, BEJSON",
                "project_cat_uuid_fk": cat_uuid,
                "project_featured_asset_fk": None,
                "project_github_url": "https://github.com/boehnenelton",
                "project_demo_url": "",
                "project_spec_meta_json": '{"release": 310}',
            },
        )
        proj_uuid = proj["record_uuid"]

        self.crud.create_record(
            "PageRecord",
            {
                "page_slug": "launch-note",
                "page_title": "Launch Note",
                "page_type": "blog",
                "page_cat_uuid_fk": cat_uuid,
                "page_author_uuid_fk": author_uuid,
                "page_featured_asset_fk": None,
                "page_project_uuid_fk": proj_uuid,
                "page_template_key": "scaffold_blog_post.html",
                "page_excerpt": "Short note",
                "page_topical_links_json": "[]",
                "page_featured_diagram_fk": "",
                "page_status": "published",
            },
            body_markdown="## Overview\n\nCompact body.",
        )

        doc = self.crud.create_record(
            "DocumentRecord",
            {
                "doc_slug": "spec-01",
                "doc_title": "Spec 01",
                "doc_format": "markdown",
                "doc_toc_level": 1,
                "doc_toc_order": 1,
                "doc_cat_uuid_fk": cat_uuid,
                "doc_parent_doc_fk": None,
                "doc_status": "published",
            },
            body_markdown="## Spec\n\nFormat 105 rules.",
        )
        self.crud.create_record(
            "SpecificationMetadata",
            {
                "spec_doc_uuid_fk": doc["record_uuid"],
                "spec_version": "1.0.0",
                "spec_relational_id": "REL-105",
                "spec_author": "Elton",
                "spec_release_ver": "310",
            },
        )

    def test_eight_stage_build_and_asset_pruning(self) -> None:
        self._seed_sample_site()
        # Plant an unreferenced dead image in storage/mfdb/assets/
        orphan = self.paths.assets_dir / "dead_unused_banner.webp"
        orphan.write_bytes(b"RIFF0000WEBP")

        builder = StaticSiteBuilder(self.paths)
        res = builder.build(clean=True, prune_unused_assets=True)
        self.assertTrue(res["ok"], f"Build failed: {res}")
        self.assertEqual(res["fluff_violations"], {})
        self.assertEqual(res["token_violations"], {})
        self.assertIn("dead_unused_banner.webp", res["pruned_assets"])
        self.assertFalse((self.paths.builds_assets_dir / "dead_unused_banner.webp").exists())
        # Active dark theme backdrop must remain
        self.assertTrue((self.paths.builds_assets_dir / "branding/feed_img_dark.webp").exists())
        # Key static outputs exist
        for rel in (
            "index.html",
            "style.css",
            "404.html",
            "sitemap.xml",
            "robots.txt",
            "blog/index.html",
            "blog/systems/launch-note/index.html",
            "docs/systems/spec-01/index.html",
            "docs/ebook/index.html",
            "projects/index.html",
            "projects/bejson-105/index.html",
            "category/systems/index.html",
        ):
            self.assertTrue((self.paths.builds_dir / rel).exists(), f"Missing build output: {rel}")

    def test_preview_server_serves_built_site(self) -> None:
        self._seed_sample_site()
        StaticSiteBuilder(self.paths).build()
        mgr = PreviewServerManager(self.paths, host="127.0.0.1", port=0)
        info = mgr.start()
        try:
            self.assertTrue(info["running"])
            with urllib.request.urlopen(info["url"], timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                body = resp.read().decode("utf-8")
                self.assertIn("Launch Note", body)
        finally:
            stop_info = mgr.stop()
            self.assertFalse(stop_info["running"])

    def test_headless_cli_commands(self) -> None:
        import json as _json

        cli = str(self.project_root / "cms_cli.py")
        p1 = subprocess.run([sys.executable, cli, "--root", str(self.tmp_root), "build"], capture_output=True, text=True)
        self.assertEqual(p1.returncode, 0, p1.stderr + p1.stdout)
        self.assertTrue(_json.loads(p1.stdout)["ok"])

        p2 = subprocess.run([sys.executable, cli, "--root", str(self.tmp_root), "lint", "--builds"], capture_output=True, text=True)
        self.assertEqual(p2.returncode, 0, p2.stderr + p2.stdout)

        p_lint_tpl = subprocess.run([sys.executable, cli, "--root", str(self.tmp_root), "lint"], capture_output=True, text=True)
        self.assertEqual(p_lint_tpl.returncode, 0, p_lint_tpl.stderr + p_lint_tpl.stdout)
        self.assertEqual(_json.loads(p_lint_tpl.stdout)["violations"], {})

        p_prev = subprocess.run(
            [sys.executable, cli, "--root", str(self.tmp_root), "preview", "--port", "0", "--once"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p_prev.returncode, 0, p_prev.stderr + p_prev.stdout)
        self.assertIn("Preview server running at http://127.0.0.1:", p_prev.stdout)

        p3 = subprocess.run([sys.executable, cli, "--root", str(self.tmp_root), "deploy", "--project", "demo", "--dry-run"], capture_output=True, text=True)
        self.assertEqual(p3.returncode, 0, p3.stderr + p3.stdout)

        p_slot2_refused = subprocess.run(
            [sys.executable, cli, "--root", str(self.tmp_root), "--site", "internal2", "build"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p_slot2_refused.returncode, 2, p_slot2_refused.stderr + p_slot2_refused.stdout)
        self.assertIn("--init", p_slot2_refused.stderr)
        self.assertFalse((self.tmp_root / "storage" / "internal2" / "data" / "site_master" / "105a.mfdb.bejson").exists())

        p_slot2 = subprocess.run(
            [sys.executable, cli, "--root", str(self.tmp_root), "--site", "internal2", "build", "--init"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p_slot2.returncode, 0, p_slot2.stderr + p_slot2.stdout)
        self.assertIn("internal2", _json.loads(p_slot2.stdout)["build_dir"])
        slot2_state = {
            slot_row["slot_key"]: slot_row["slot_is_initialized"]
            for slot_row in SiteRegistryService(CMSPaths.from_root(self.tmp_root)).list_slots("internal")
        }
        self.assertTrue(slot2_state["internal2"])

        p_rst = subprocess.run(
            [sys.executable, cli, "--root", str(self.tmp_root), "reset", "--confirm"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p_rst.returncode, 0, p_rst.stderr + p_rst.stdout)
        rst_data = _json.loads(p_rst.stdout); self.assertEqual(rst_data.get("parity_diffs"), [])


if __name__ == "__main__":
    unittest.main()

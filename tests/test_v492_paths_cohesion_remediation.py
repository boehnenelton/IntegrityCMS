"""
V492 (PKG159) Regression Tests: Paths Cohesion & Best Practices Remediation.
Covers:
  1. CMSPaths runtime dir creation + confined project_dir/asset_domain_dir/branding/ebook properties.
  2. Slot snapshot backup & restore (BEJSON 105a + ZIP) preserving isolated projects/<slug>/media/.
  3. Factory Reset stashing & clearing projects_media_dir with rollback parity.
  4. Canonical dom_routes helpers and sitemap.xml deduplication of legacy project sub-page aliases.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from src.domain.dom_routes import (
    document_route,
    editorial_page_route,
    is_legacy_project_subpage_alias,
    project_media_route,
)
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms, factory_reset
from src.services.svc_projects import ProjectService
from src.services.svc_site_builder import StaticSiteBuilder
import json
from src.services.svc_snapshot import (
    create_slot_snapshot_chunked_105,
    create_slot_snapshot_zip,
    restore_slot_snapshot,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestV492PathsCohesionRemediation(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="icms_v492_"))
        self.paths = CMSPaths(
            root=REPO_ROOT,
            site_key="v492_slot",
            site_data_dir=self.tmp_dir / "data",
            site_build_dir=self.tmp_dir / "build",
        )
        bootstrap_cms(self.paths)
        self.crud = EntityCRUDService(self.paths)
        self.proj_svc = ProjectService(self.paths)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_01_cms_paths_properties_and_confinement(self) -> None:
        self.assertTrue(self.paths.projects_media_dir.is_dir())
        self.assertEqual(self.paths.branding_assets_dir, self.paths.assets_dir / "branding")
        self.assertEqual(self.paths.ebook_compiled_dir, self.paths.builds_dir / "ebook_compiled")
        self.assertEqual(self.paths.ebook_stage_dir, self.paths.tmp_dir / "ebook_md_stage")

        proj_dir = self.paths.project_dir("My_App")
        self.assertEqual(proj_dir, self.paths.projects_media_dir / "my-app")
        self.assertEqual(self.paths.project_media_dir("My_App"), proj_dir / "media")

        dom_dir = self.paths.asset_domain_dir("editorial")
        self.assertEqual(dom_dir, self.paths.assets_dir / "editorial")

        with self.assertRaises(ValueError):
            self.paths.project_dir("!!!")
        with self.assertRaises(ValueError):
            self.paths.asset_domain_dir("...")

    def test_02_snapshot_backup_and_restore_preserves_project_media(self) -> None:
        proj = self.proj_svc.create_project(title="Alpha Kit", slug="alpha-kit", overview_md="Overview")
        self.assertIsNotNone(proj)
        media_dir = self.paths.project_media_dir("alpha-kit")
        media_dir.mkdir(parents=True, exist_ok=True)
        banner_file = media_dir / "project_banner_hero.txt"
        banner_file.write_text("BANNER_PAYLOAD_V492", encoding="utf-8")

        bejson_doc = create_slot_snapshot_chunked_105(self.paths)
        self.assertGreater(len(bejson_doc.get("Values", [])), 0)
        bejson_bytes = json.dumps(bejson_doc).encode("utf-8")
        bejson_name = "v492_slot.105a.bejson"

        zip_path = self.tmp_dir / "v492_slot.zip"
        zip_meta = create_slot_snapshot_zip(self.paths, zip_path)
        self.assertTrue(zip_path.is_file() and zip_path.stat().st_size > 0)
        zip_bytes = zip_path.read_bytes()
        zip_name = zip_path.name

        # Wipe live project media and restore from BEJSON 105a snapshot
        shutil.rmtree(self.paths.projects_media_dir)
        self.assertFalse(banner_file.exists())
        res_bejson = restore_slot_snapshot(self.paths, bejson_bytes, filename=bejson_name)
        self.assertTrue(res_bejson["ok"])
        self.assertTrue(banner_file.is_file())
        self.assertEqual(banner_file.read_text(encoding="utf-8"), "BANNER_PAYLOAD_V492")

        # Wipe live project media again and restore from ZIP snapshot
        shutil.rmtree(self.paths.projects_media_dir)
        self.assertFalse(banner_file.exists())
        res_zip = restore_slot_snapshot(self.paths, zip_bytes, filename=zip_name)
        self.assertTrue(res_zip["ok"])
        self.assertTrue(banner_file.is_file())
        self.assertEqual(banner_file.read_text(encoding="utf-8"), "BANNER_PAYLOAD_V492")

    def test_03_factory_reset_stashes_and_clears_project_media(self) -> None:
        self.proj_svc.create_project(title="Orphan Check", slug="orphan-check", overview_md="Test")
        media_dir = self.paths.project_media_dir("orphan-check")
        media_dir.mkdir(parents=True, exist_ok=True)
        orphan_file = media_dir / "project_icon_logo.txt"
        orphan_file.write_text("ICON_DATA", encoding="utf-8")

        reset_info = factory_reset(self.paths)
        self.assertEqual(reset_info["status"], "reset_complete")
        self.assertEqual(reset_info["verify_errors"], [])
        self.assertFalse(orphan_file.exists())
        self.assertFalse((self.paths.projects_media_dir / "orphan-check").exists())
        self.assertTrue(self.paths.projects_media_dir.is_dir())

        backup_dir = Path(reset_info["backup_dir"])
        stashed_file = backup_dir / "projects" / "orphan-check" / "media" / "project_icon_logo.txt"
        self.assertTrue(stashed_file.is_file())
        self.assertEqual(stashed_file.read_text(encoding="utf-8"), "ICON_DATA")

    def test_04_dom_routes_and_sitemap_deduplicates_legacy_subpage_aliases(self) -> None:
        self.assertEqual(
            editorial_page_route("blog", "News", "Launch Post", rel_prefix="../../"),
            "../../blog/news/launch-post/index.html",
        )
        self.assertEqual(
            editorial_page_route("page", "About", "Team"),
            "page/about/team/index.html",
        )
        self.assertEqual(
            document_route("Guides", "Install", rel_prefix="../"),
            "../docs/guides/install/index.html",
        )
        self.assertEqual(
            project_media_route("My App", "banner.webp", rel_prefix="../../"),
            "../../projects/my-app/media/banner.webp",
        )

        emitted_sample = {
            "projects/demo/index.html",
            "projects/demo/roadmap.html",
            "projects/demo/roadmap/index.html",
        }
        self.assertTrue(is_legacy_project_subpage_alias("projects/demo/roadmap/index.html", emitted_sample))
        self.assertFalse(is_legacy_project_subpage_alias("projects/demo/roadmap.html", emitted_sample))
        self.assertFalse(is_legacy_project_subpage_alias("projects/demo/index.html", emitted_sample))

        proj = self.proj_svc.create_project(title="Demo App", slug="demo-app", overview_md="Hello")
        self.proj_svc.upsert_sub_page(
            proj["record_uuid"],
            title="Roadmap",
            sub_slug="roadmap",
            body_md="## Plan\nShip it.",
        )

        # Ensure base_url is configured and projects archetype is enabled for build
        self.crud.set_site_config("base_url", "https://example.com")
        for arch in self.crud.list_records("ArchetypeRegistry"):
            if arch.get("arch_key") == "portfolio":
                self.crud.update_record("ArchetypeRegistry", arch["record_uuid"], {"arch_enabled": True})

        build_res = StaticSiteBuilder(self.paths).build()
        self.assertEqual(build_res.get("lint_violation_count", 0), 0)

        flat_out = self.paths.builds_dir / "projects" / "demo-app" / "roadmap.html"
        legacy_out = self.paths.builds_dir / "projects" / "demo-app" / "roadmap" / "index.html"
        self.assertTrue(flat_out.is_file())
        self.assertTrue(legacy_out.is_file())

        sitemap_xml = (self.paths.builds_dir / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("projects/demo-app/roadmap.html", sitemap_xml)
        self.assertNotIn("projects/demo-app/roadmap/index.html", sitemap_xml)


if __name__ == "__main__":
    unittest.main()

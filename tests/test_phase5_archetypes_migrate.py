"""
Phase 5 Exit Gate Verification Suite: Archetype Services & Lossless 104 -> 105 Migration Bridge.
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths
from src.services.svc_apps import StandaloneAppsService
from src.services.svc_github import GitHubPortfolioService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_migrate_104 import migrate_legacy_104_cms


class TestPhase5ArchetypesMigrate(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_standalone_apps_upload_and_delete(self) -> None:
        svc = StandaloneAppsService(self.paths)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("index.html", "<!doctype html><html><body>Demo App</body></html>")
        rec = svc.upload_app_bundle("Demo Tool", buf.getvalue(), "demo.zip", description="Test app")
        self.assertEqual(rec["app_slug"], "demo-tool")
        self.assertTrue((self.paths.standalone_apps_dir / "demo-tool" / "index.html").exists())
        self.assertTrue(svc.delete_app(rec["record_uuid"]))
        self.assertFalse((self.paths.standalone_apps_dir / "demo-tool").exists())

    def test_github_import_and_stats_sync(self) -> None:
        gh = GitHubPortfolioService(self.paths)

        def fake_list_fetcher(_url: str):
            return [
                {
                    "name": "bejson-core",
                    "description": "Format 105 core",
                    "language": "Python",
                    "html_url": "https://github.com/boehnenelton/bejson-core",
                    "homepage": "",
                    "stargazers_count": 42,
                    "forks_count": 7,
                }
            ]

        imp = gh.import_user_repos("boehnenelton", fetcher=fake_list_fetcher)
        self.assertEqual(imp["imported_count"], 1)

        proj = gh.crud.list_records("ProjectShowcase")[0]
        sync = gh.sync_project_stats(
            proj["record_uuid"],
            fetcher=lambda _u: {"stargazers_count": 50, "forks_count": 9, "language": "Python", "open_issues_count": 1},
        )
        self.assertTrue(sync["ok"])
        self.assertEqual(sync["meta"]["stars"], 50)

    def test_lossless_104_to_105_migration(self) -> None:
        legacy_dir = self.tmp_root / "legacy_bejson_cms"
        data_dir = legacy_dir / "storage" / "mfdb" / "site_master" / "data"
        pages_db = legacy_dir / "storage" / "mfdb" / "pages_db"
        data_dir.mkdir(parents=True, exist_ok=True)
        pages_db.mkdir(parents=True, exist_ok=True)

        proj_uuid = "11111111-1111-4111-8111-111111111111"
        post_uuid = "22222222-2222-4222-8222-222222222222"

        # Legacy 104 pages.bejson with 1 project row + 1 blog post row referencing it & default_page_image.webp
        pages_104 = {
            "Format": "BEJSON",
            "Format_Version": "104",
            "Format_Creator": "Elton Boehnen",
            "Records_Type": ["PageRecord"],
            "Fields": [
                {"name": "page_uuid", "type": "string"},
                {"name": "page_slug", "type": "string"},
                {"name": "page_title", "type": "string"},
                {"name": "page_type", "type": "string"},
                {"name": "page_cat_name", "type": "string"},
                {"name": "page_author_name", "type": "string"},
                {"name": "page_featured_img", "type": "string"},
                {"name": "page_project_uuid", "type": "string"},
                {"name": "page_excerpt", "type": "string"},
                {"name": "page_status", "type": "string"},
            ],
            "Values": [
                [proj_uuid, "legacy-engine", "Legacy Engine", "project", "Tools", "Elton", "default_page_image.webp", "", "Core engine", "published"],
                [post_uuid, "migrated-post", "Migrated Post", "blog", "Tools", "Elton", "default_page_image.webp", proj_uuid, "Post excerpt", "published"],
            ],
        }
        (data_dir / "pages.bejson").write_text(json.dumps(pages_104), encoding="utf-8")
        (pages_db / f"{post_uuid}.json").write_text(
            json.dumps({"markdown": "# Migrated\n\nBody text.", "html": "<h1>Migrated</h1><p>Body text.</p>"}),
            encoding="utf-8",
        )

        # Dry run first
        dry = migrate_legacy_104_cms(self.paths, legacy_dir, dry_run=True)
        self.assertTrue(dry["ok"])
        self.assertTrue(dry["dry_run"])

        # Full migration
        res = migrate_legacy_104_cms(self.paths, legacy_dir, dry_run=False)
        self.assertTrue(res["ok"], f"Migration failed: {res}")
        self.assertEqual(res["migrated_projects"], 1)
        self.assertEqual(res["migrated_pages"], 1)
        self.assertEqual(res["migrated_bodies"], 1)
        self.assertEqual(res["verify_errors"], [])

        db = DB105Gateway(self.paths)
        projects = db.load_records("ProjectShowcase")
        pages = db.load_records("PageRecord")
        self.assertEqual(projects[0]["project_slug"], "legacy-engine")
        self.assertEqual(pages[0]["page_slug"], "migrated-post")
        # Legacy default_page_image.webp cleared so dynamic feed_img_light/dark.webp applies
        self.assertIsNone(pages[0]["page_featured_asset_fk"])
        # Project FK link preserved
        self.assertEqual(pages[0]["page_project_uuid_fk"], projects[0]["record_uuid"])
        # Body migrated into content_bodies/<record_uuid>.105a.bejson
        body = db.read_content_body(pages[0]["record_uuid"])
        self.assertIn("Body text.", body["body_markdown"])
        self.assertEqual(len(body["body_checksum_sha256"]), 64)


if __name__ == "__main__":
    unittest.main()

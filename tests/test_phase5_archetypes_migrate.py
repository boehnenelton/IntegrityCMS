"""
Phase 5 Exit Gate Verification Suite: Archetype Services (Standalone Apps & GitHub Sync).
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

if __name__ == "__main__":
    unittest.main()

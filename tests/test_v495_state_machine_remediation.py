"""
V495 / PKG162 Regression Tests:
Audit #26 State Machine & Workflow Transition Remediations.
"""

from __future__ import annotations

import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.domain.dom_security import is_published_status
from src.infra.inf_db_105 import clear_db_caches
from src.infra.inf_paths import CMSPaths
from src.services.svc_apps import StandaloneAppsService
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms, factory_reset
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_site_registry import SiteRegistryService
from src.web.app import create_app


class TestV495StateMachineRemediation(unittest.TestCase):
    """Verify state transition guards, status validation, and atomic workflow rollbacks."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.paths = CMSPaths(self.root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        clear_db_caches(self.paths.manifest_path)
        self._tmp.cleanup()

    def test_is_published_status_and_page_default_draft(self) -> None:
        self.assertFalse(is_published_status(None))
        self.assertFalse(is_published_status(""))
        self.assertFalse(is_published_status("draft"))
        self.assertFalse(is_published_status("archived"))
        self.assertTrue(is_published_status("published"))
        self.assertTrue(is_published_status("  PUBLISHED "))

        crud = EntityCRUDService(self.paths)
        created = crud.create_record(
            "PageRecord",
            {
                "page_slug": "unset-status-page",
                "page_title": "Unset Status Page",
                "page_type": "blog",
            },
            body_markdown="Body text",
        )
        self.assertEqual(created.get("page_status"), "draft")

    def test_crud_rejects_invalid_status_values(self) -> None:
        crud = EntityCRUDService(self.paths)
        with self.assertRaises(ValueError):
            crud.create_record(
                "PageRecord",
                {"page_slug": "bad-p", "page_title": "Bad", "page_type": "blog", "page_status": "drfat"},
            )
        with self.assertRaises(ValueError):
            crud.create_record(
                "DocumentRecord",
                {"doc_slug": "bad-d", "doc_title": "Bad Doc", "doc_status": "unknown_state"},
            )
        with self.assertRaises(ValueError):
            crud.create_record(
                "BulletinRecord",
                {"bulletin_slug": "bad-b", "bulletin_title": "Bad Bul", "bulletin_body": "Hi", "bulletin_status": "archived"},
            )

    def test_editorial_toggle_guards_archived_terminal_state(self) -> None:
        crud = EntityCRUDService(self.paths)
        archived_page = crud.create_record(
            "PageRecord",
            {
                "page_slug": "archived-post",
                "page_title": "Archived Post",
                "page_type": "blog",
                "page_status": "archived",
            },
            body_markdown="Old post",
        )
        page_uuid = archived_page["record_uuid"]

        app = create_app(self.paths)
        client = app.test_client()
        get_resp = client.get("/editorial")
        match = re.search(r'name="_csrf_token"\s+value="([^"]+)"', get_resp.get_data(as_text=True))
        self.assertIsNotNone(match)
        csrf_tok = match.group(1)

        # Toggle from archived MUST transition to draft, never directly to published
        post_resp = client.post(f"/editorial/status/{page_uuid}", data={"_csrf_token": csrf_tok})
        self.assertIn(post_resp.status_code, (302, 303))
        updated_first = crud.get_record("PageRecord", page_uuid)
        self.assertEqual(updated_first["page_status"], "draft")

        # Second toggle from draft transitions to published
        client.post(f"/editorial/status/{page_uuid}", data={"_csrf_token": csrf_tok})
        updated_second = crud.get_record("PageRecord", page_uuid)
        self.assertEqual(updated_second["page_status"], "published")

    def test_update_record_writes_body_before_metadata(self) -> None:
        crud = EntityCRUDService(self.paths)
        page = crud.create_record(
            "PageRecord",
            {
                "page_slug": "atomic-update-page",
                "page_title": "Original Title",
                "page_type": "blog",
                "page_status": "draft",
            },
            body_markdown="Original body",
        )
        with mock.patch.object(crud.db, "write_content_body", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                crud.update_record(
                    "PageRecord",
                    page["record_uuid"],
                    {"page_title": "Updated Title", "page_status": "published"},
                    body_markdown="New body",
                )
        reloaded = crud.get_record("PageRecord", page["record_uuid"])
        self.assertEqual(reloaded["page_title"], "Original Title")
        self.assertEqual(reloaded["page_status"], "draft")

    def test_configure_build_mode_rolls_back_on_switch_failure(self) -> None:
        registry = SiteRegistryService(self.paths)
        registry.bootstrap_registry()
        with tempfile.TemporaryDirectory() as ext_tmp:
            with mock.patch.object(registry, "switch_active_slot", side_effect=RuntimeError("boom")):
                with self.assertRaises(RuntimeError):
                    registry.configure_build_mode("external", external_build_root=ext_tmp)

        cfg = registry.get_config()
        self.assertEqual(cfg.get("build_mode"), "internal")
        self.assertEqual(cfg.get("external_build_root"), "")

    def test_delete_app_restores_directory_when_db_delete_fails(self) -> None:
        app_svc = StandaloneAppsService(self.paths)
        created = app_svc.upload_app_bundle("MiniCalc", b"<!doctype html><html><body>Hi</body></html>", "index.html")
        app_dir = self.paths.resolve_confined(created["app_slug"], self.paths.standalone_apps_dir)
        self.assertTrue(app_dir.is_dir())

        with mock.patch.object(app_svc.crud, "delete_record", side_effect=RuntimeError("db fail")):
            with self.assertRaises(RuntimeError):
                app_svc.delete_app(created["record_uuid"])
        self.assertTrue(app_dir.is_dir())

        self.assertTrue(app_svc.delete_app(created["record_uuid"]))
        self.assertFalse(app_dir.exists())

    def test_factory_reset_preserves_builds_dir_on_rollback_and_builder_recovers_prev(self) -> None:
        self.paths.builds_dir.mkdir(parents=True, exist_ok=True)
        marker = self.paths.builds_dir / "index.html"
        marker.write_text("<html>keep me</html>", encoding="utf-8")

        with mock.patch("src.services.svc_lifecycle.bootstrap_cms", side_effect=RuntimeError("reset boom")):
            with self.assertRaises(RuntimeError):
                factory_reset(self.paths)
        self.assertTrue(marker.is_file())

        # Simulate crashed promotion: builds_dir absent while .build_prev_* holds prior output
        prev_dir = self.paths.builds_dir.parent / ".build_prev_crash_test"
        self.paths.builds_dir.rename(prev_dir)
        self.assertFalse(self.paths.builds_dir.exists())

        repo_resources = Path(__file__).resolve().parents[1] / "resources"
        shutil.copytree(repo_resources, self.root / "resources", dirs_exist_ok=True)

        builder = StaticSiteBuilder(self.paths)
        res = builder.build(clean=False)
        self.assertTrue(res.get("ok"))
        self.assertTrue(self.paths.builds_dir.is_dir())
        self.assertFalse(prev_dir.exists())


if __name__ == "__main__":
    unittest.main()

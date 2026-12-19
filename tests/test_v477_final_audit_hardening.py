"""
Regression test suite for V477 Final Deep Inspection Audit, Hardening & Optimization (DIA-01..DIA-06).
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_documents import (
    MAX_BATCH_DOC_FILES,
    batch_ingest_documents,
    cleanup_unused_doc_asset,
)
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app
from tests._test_env_guard import scrub_admin_token_env

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


class TestV477FinalAuditHardening(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        repo_root = Path(__file__).resolve().parents[1]
        shutil.copytree(repo_root / "resources", Path(self._tmp.name) / "resources")
        self.paths = CMSPaths(Path(self._tmp.name))
        scrub_admin_token_env(self)
        self.app = create_app(self.paths)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.active_paths = self.app.config["CMS_PATHS"]
        self.client.get("/docs-admin/new")
        with self.client.session_transaction() as sess:
            tok = sess.get("_cms_csrf_token", "")
        self.headers = {"Origin": "http://localhost", "X-CSRF-Token": tok}

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_dia01_cross_entity_asset_guard_preserves_shared_asset(self) -> None:
        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Shared Asset Doc",
                "doc_status": "published",
                "doc_file": (io.BytesIO(_MINIMAL_PDF), "shared.pdf"),
            },
            headers=self.headers,
            content_type="multipart/form-data",
        )
        crud = EntityCRUDService(self.active_paths)
        doc = [r for r in crud.list_records("DocumentRecord") if r["doc_title"] == "Shared Asset Doc"][0]
        asset_uuid = doc["doc_asset_fk"]

        # Reference the same MediaAsset from a PageRecord (simulating deduplicated reuse)
        crud.create_record(
            "PageRecord",
            {
                "page_slug": "shared-holder",
                "page_title": "Shared Holder",
                "page_type": "page",
                "page_featured_asset_fk": asset_uuid,
                "page_status": "published",
            },
            body_markdown="Holder",
        )
        # Deleting the DocumentRecord must NOT delete the MediaAsset still referenced by PageRecord
        self.client.post(f"/docs-admin/delete/{doc['record_uuid']}", headers=self.headers)
        self.assertIsNotNone(crud.get_record("MediaAsset", asset_uuid))
        self.assertFalse(cleanup_unused_doc_asset(self.active_paths, crud, asset_uuid))

    def test_dia02_batch_upload_enforces_file_count_cap(self) -> None:
        too_many = [(f"doc_{idx}.md", b"# Doc\n\nBody") for idx in range(MAX_BATCH_DOC_FILES + 1)]
        with self.assertRaises(ValueError):
            batch_ingest_documents(self.active_paths, too_many)

    def test_dia03_cli_docs_rejects_unknown_category_and_supports_parent(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        proc_bad = subprocess.run(
            [
                sys.executable,
                str(repo_root / "cms_cli.py"),
                "--root",
                self._tmp.name,
                "docs",
                "link",
                "https://example.org/spec",
                "--title",
                "Bad Cat CLI",
                "--category",
                "00000000-0000-4000-8000-000000000999",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(proc_bad.returncode, 0)
        self.assertIn("Category not found", proc_bad.stdout)

        proc_parent = subprocess.run(
            [
                sys.executable,
                str(repo_root / "cms_cli.py"),
                "--root",
                self._tmp.name,
                "docs",
                "link",
                "https://example.org/parent",
                "--title",
                "CLI Parent",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_parent.returncode, 0, proc_parent.stdout)
        parent_uuid = json.loads(proc_parent.stdout)["document"]["record_uuid"]

        proc_child = subprocess.run(
            [
                sys.executable,
                str(repo_root / "cms_cli.py"),
                "--root",
                self._tmp.name,
                "docs",
                "link",
                "https://example.org/child",
                "--title",
                "CLI Child",
                "--parent",
                parent_uuid,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_child.returncode, 0, proc_child.stdout)
        self.assertEqual(json.loads(proc_child.stdout)["document"]["doc_parent_doc_fk"], parent_uuid)

    def test_dia04_batch_ingest_allocates_unique_slugs_in_memory(self) -> None:
        summary = batch_ingest_documents(
            self.active_paths,
            [
                ("dup1.md", b"# Same Title\n\nOne"),
                ("dup2.md", b"# Same Title\n\nTwo"),
                ("dup3.md", b"# Same Title\n\nThree"),
            ],
            spec_author="Elton Boehnen",
        )
        self.assertEqual(summary["imported_count"], 3)
        slugs = [item["doc_slug"] for item in summary["results"]]
        self.assertEqual(slugs, ["same-title", "same-title-2", "same-title-3"])

    def test_dia05_ebook_build_clears_stale_stage_and_filters_drafts(self) -> None:
        stale_dir = self.active_paths.tmp_dir / "ebook_md_stage"
        stale_dir.mkdir(parents=True, exist_ok=True)
        stale_file = stale_dir / "deleted-ghost.md"
        stale_file.write_text("# Ghost", encoding="utf-8")

        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Draft Secret Doc",
                "doc_status": "draft",
                "body_markdown": "Should not compile.",
            },
            headers=self.headers,
        )
        empty_resp = self.client.post("/docs-admin/ebook/build", headers=self.headers)
        self.assertEqual(empty_resp.status_code, 400)

        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Published Chapter",
                "doc_status": "published",
                "body_markdown": "Public chapter content.",
            },
            headers=self.headers,
        )
        resp = self.client.post("/docs-admin/ebook/build", headers=self.headers)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(stale_file.exists())
        self.assertFalse((stale_dir / "draft-secret-doc.md").exists())
        self.assertTrue((stale_dir / "published-chapter.md").exists())

    def test_dia06_relational_id_rendered_in_doc_meta_panel(self) -> None:
        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Relational Spec",
                "doc_status": "published",
                "spec_version": "4.0.0",
                "spec_relational_id": "REL-477-SPEC",
                "body_markdown": "Spec body.",
            },
            headers=self.headers,
        )
        build_res = StaticSiteBuilder(self.active_paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)
        page_html = (self.active_paths.builds_dir / "docs/general/relational-spec/index.html").read_text(encoding="utf-8")
        self.assertIn("REL-477-SPEC", page_html)
        self.assertIn("<strong>ID:</strong>", page_html)


if __name__ == "__main__":
    unittest.main()

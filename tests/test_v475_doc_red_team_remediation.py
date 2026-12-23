"""
Regression test suite for V475 Document Taxonomy Red-Team Remediation (RTA-D01..RTA-D08).
"""

from __future__ import annotations

import io
import shutil
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_documents import detect_document_format
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app
from tests._test_env_guard import scrub_admin_token_env

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


class TestV475DocRedTeamRemediation(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        repo_root = Path(__file__).resolve().parents[1]
        shutil.copytree(repo_root / 'resources', Path(self._tmp.name) / 'resources')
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

    def test_rta_d01_metadata_edit_preserves_imported_html_body(self) -> None:
        html_bytes = b"<html><head><title>Imported Spec</title></head><body><p>Important preserved body.</p></body></html>"
        resp = self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_status": "published",
                "doc_file": (io.BytesIO(html_bytes), "spec.html"),
            },
            headers=self.headers,
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 302)
        crud = EntityCRUDService(self.active_paths)
        doc = [r for r in crud.list_records("DocumentRecord") if r.get("doc_title") == "Imported Spec"][0]

        edit_resp = self.client.post(
            f"/docs-admin/edit/{doc['record_uuid']}",
            data={
                "doc_source_mode": "import",
                "doc_title": "Imported Spec Updated",
                "doc_format": "html",
                "doc_status": "published",
                "doc_toc_level": "2",
                "body_markdown": "",
            },
            headers=self.headers,
        )
        self.assertEqual(edit_resp.status_code, 302)
        body_after = crud.read_body(doc["record_uuid"])
        self.assertIn("Important preserved body.", body_after.get("body_html") or "")

    def test_rta_d02_external_url_no_unsandboxed_iframe_and_self_csp(self) -> None:
        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "external",
                "doc_title": "External PDF Link",
                "doc_external_url": "https://example.org/docs/paper.pdf",
                "doc_status": "published",
            },
            headers=self.headers,
        )
        build_res = StaticSiteBuilder(self.active_paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)
        ext_html = (self.active_paths.builds_dir / "docs/general/external-pdf-link/index.html").read_text(encoding="utf-8")
        self.assertIn("https://example.org/docs/paper.pdf", ext_html)
        self.assertNotIn("<iframe", ext_html)
        headers_txt = (self.active_paths.builds_dir / "_headers").read_text(encoding="utf-8")
        self.assertIn("frame-src 'self' https:;", headers_txt)

    def test_rta_d03_delete_checks_existence_and_cleans_up_pdf_asset(self) -> None:
        missing_resp = self.client.post("/docs-admin/delete/00000000-0000-4000-8000-000000000099", headers=self.headers)
        self.assertEqual(missing_resp.status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertEqual(sess.get("_cms_flash", {}).get("level"), "err")

        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Disposable PDF",
                "doc_status": "published",
                "doc_file": (io.BytesIO(_MINIMAL_PDF), "disposable.pdf"),
            },
            headers=self.headers,
            content_type="multipart/form-data",
        )
        crud = EntityCRUDService(self.active_paths)
        doc = [r for r in crud.list_records("DocumentRecord") if r.get("doc_title") == "Disposable PDF"][0]
        asset_uuid = doc["doc_asset_fk"]
        self.assertIsNotNone(crud.get_record("MediaAsset", asset_uuid))

        del_resp = self.client.post(f"/docs-admin/delete/{doc['record_uuid']}", headers=self.headers)
        self.assertEqual(del_resp.status_code, 302)
        self.assertIsNone(crud.get_record("MediaAsset", asset_uuid))

    def test_rta_d04_ebook_uses_depth_two_relative_asset_paths(self) -> None:
        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Ebook PDF Chapter",
                "doc_status": "published",
                "doc_file": (io.BytesIO(_MINIMAL_PDF), "chapter.pdf"),
            },
            headers=self.headers,
            content_type="multipart/form-data",
        )
        build_res = StaticSiteBuilder(self.active_paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)
        ebook_html = (self.active_paths.builds_dir / "docs/ebook/index.html").read_text(encoding="utf-8")
        self.assertIn('src="../../assets/', ebook_html)
        self.assertNotIn('src="../../../assets/', ebook_html)

    def test_rta_d05_bejson_download_parity_and_pdf_magic_mismatch_rejected(self) -> None:
        with self.assertRaises(ValueError):
            detect_document_format("spoofed.txt", _MINIMAL_PDF)

        bejson_bytes = b'{"Format":"BEJSON","Format_Version":"105","Values":[]}'
        resp = self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Sample BEJSON Doc",
                "doc_status": "published",
                "doc_file": (io.BytesIO(bejson_bytes), "sample.bejson"),
            },
            headers=self.headers,
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 302)
        crud = EntityCRUDService(self.active_paths)
        doc = [r for r in crud.list_records("DocumentRecord") if r.get("doc_title") == "Sample BEJSON Doc"][0]
        self.assertTrue(doc.get("doc_asset_fk"))

    def test_rta_d06_clear_metadata_and_no_abs_path_in_ebook_json(self) -> None:
        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Clearable Meta Doc",
                "doc_status": "published",
                "spec_version": "3.0.0",
                "spec_author": "Elton Boehnen",
                "body_markdown": "Body text.",
            },
            headers=self.headers,
        )
        crud = EntityCRUDService(self.active_paths)
        doc = [r for r in crud.list_records("DocumentRecord") if r.get("doc_title") == "Clearable Meta Doc"][0]
        self.assertTrue(any(r.get("spec_doc_uuid_fk") == doc["record_uuid"] for r in crud.list_records("SpecificationMetadata")))

        self.client.post(
            f"/docs-admin/edit/{doc['record_uuid']}",
            data={
                "doc_source_mode": "import",
                "doc_title": "Clearable Meta Doc",
                "doc_status": "published",
                "spec_version": "",
                "spec_author": "",
                "spec_release_ver": "",
                "spec_relational_id": "",
                "body_markdown": "Body text.",
            },
            headers=self.headers,
        )
        self.assertFalse(any(r.get("spec_doc_uuid_fk") == doc["record_uuid"] for r in crud.list_records("SpecificationMetadata")))

        ebook_resp = self.client.post("/docs-admin/ebook/build", headers=self.headers)
        self.assertEqual(ebook_resp.status_code, 200)
        payload = ebook_resp.get_json()
        self.assertEqual(payload["ebook_root"], "build/ebook_compiled")
        self.assertNotIn(str(self._tmp.name), str(payload))

    def test_rta_d07_clean_spec_badge_and_toc_level_preservation(self) -> None:
        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Level Three Doc",
                "doc_status": "published",
                "doc_toc_level": "3",
                "spec_version": "1.2.0",
                "spec_release_ver": "",
                "body_markdown": "Hello",
            },
            headers=self.headers,
        )
        crud = EntityCRUDService(self.active_paths)
        doc = [r for r in crud.list_records("DocumentRecord") if r.get("doc_title") == "Level Three Doc"][0]
        self.assertEqual(doc.get("doc_toc_level"), 3)

        build_res = StaticSiteBuilder(self.active_paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)
        feed_html = (self.active_paths.builds_dir / "docs/index.html").read_text(encoding="utf-8")
        self.assertIn("v1.2.0", feed_html)
        self.assertNotIn("v1.2.0 / R<", feed_html)

    def test_rta_d08_rejects_nonexistent_category_fk(self) -> None:
        resp = self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Bad Category Doc",
                "doc_cat_uuid_fk": "00000000-0000-4000-8000-000000000999",
                "doc_status": "published",
                "body_markdown": "Test",
            },
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 302)
        with self.client.session_transaction() as sess:
            flash = sess.get("_cms_flash", {})
            self.assertEqual(flash.get("level"), "err")
            self.assertIn("category", str(flash.get("msg", "")).lower())


if __name__ == "__main__":
    unittest.main()

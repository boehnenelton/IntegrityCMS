"""
End-to-end verification tests for V476 Document Taxonomy Optimizations & CLI Parity.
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
from src.services.svc_documents import render_doc_for_ebook_markdown
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app
from tests._test_env_guard import scrub_admin_token_env

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
_SAMPLE_BEJSON = json.dumps({
    "Format": "BEJSON",
    "Format_Version": "105",
    "Records_Type": ["SpecRow"],
    "Fields": [{"name": "spec_id", "type": "string"}],
    "Values": [["uuid-1", "SPEC-001"]],
}).encode("utf-8")


class TestV476DocumentOptimizations(unittest.TestCase):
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

    def test_admin_form_has_radio_panels_parent_selector_and_js_hook(self) -> None:
        html_out = self.client.get("/docs-admin/new").get_data(as_text=True)
        self.assertIn('data-doc-panel="import"', html_out)
        self.assertIn('data-doc-panel="external"', html_out)
        self.assertIn("data-doc-detected-format", html_out)
        self.assertIn('name="doc_parent_doc_fk"', html_out)
        admin_js = (Path(self._tmp.name) / "resources/scripts/admin-shell.js").read_text(encoding="utf-8")
        self.assertIn("initDocSourceToggle", admin_js)

    def test_batch_import_mixed_documents_with_partial_failure(self) -> None:
        resp = self.client.post(
            "/docs-admin/batch-import",
            data={
                "doc_status": "published",
                "spec_author": "Elton Boehnen",
                "spec_release_ver": "320",
                "doc_files": [
                    (io.BytesIO(b"# Batch Chapter One\n\nHello world."), "chapter1.md"),
                    (io.BytesIO(_MINIMAL_PDF), "diagram.pdf"),
                    (io.BytesIO(_SAMPLE_BEJSON), "schema.bejson"),
                    (io.BytesIO(_MINIMAL_PDF), "spoofed.txt"),
                ],
            },
            headers=self.headers,
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn("3 imported, 1 failed", body)
        crud = EntityCRUDService(self.active_paths)
        titles = {row["doc_title"] for row in crud.list_records("DocumentRecord")}
        self.assertIn("Batch Chapter One", titles)
        self.assertIn("Diagram", titles)
        self.assertIn("Schema", titles)

    def test_bejson_summary_strip_and_pretty_print(self) -> None:
        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "BEJSON 105 Spec",
                "doc_status": "published",
                "doc_file": (io.BytesIO(_SAMPLE_BEJSON), "spec105.bejson"),
            },
            headers=self.headers,
            content_type="multipart/form-data",
        )
        build_res = StaticSiteBuilder(self.active_paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)
        page_html = (self.active_paths.builds_dir / "docs/general/bejson-105-spec/index.html").read_text(encoding="utf-8")
        self.assertIn("becss-doc-bejson-summary", page_html)
        self.assertIn("SpecRow", page_html)
        self.assertIn("Fields:", page_html)
        self.assertIn("Records:", page_html)

    def test_parent_hierarchy_cycle_guard_nested_toc_and_prev_next_pager(self) -> None:
        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Parent Guide",
                "doc_toc_order": "1",
                "doc_status": "published",
                "body_markdown": "Parent content.",
            },
            headers=self.headers,
        )
        crud = EntityCRUDService(self.active_paths)
        parent = [r for r in crud.list_records("DocumentRecord") if r["doc_title"] == "Parent Guide"][0]

        # Reject self-parenting on edit
        self_resp = self.client.post(
            f"/docs-admin/edit/{parent['record_uuid']}",
            data={
                "doc_source_mode": "import",
                "doc_title": "Parent Guide",
                "doc_parent_doc_fk": parent["record_uuid"],
                "doc_status": "published",
                "body_markdown": "Parent content.",
            },
            headers=self.headers,
        )
        self.assertEqual(self_resp.status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertEqual(sess.get("_cms_flash", {}).get("level"), "err")

        # Create child referencing parent
        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Child Section",
                "doc_parent_doc_fk": parent["record_uuid"],
                "doc_toc_order": "2",
                "doc_status": "published",
                "body_markdown": "Child content.",
            },
            headers=self.headers,
        )
        build_res = StaticSiteBuilder(self.active_paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)
        parent_html = (self.active_paths.builds_dir / "docs/general/parent-guide/index.html").read_text(encoding="utf-8")
        child_html = (self.active_paths.builds_dir / "docs/general/child-section/index.html").read_text(encoding="utf-8")
        self.assertIn("becss-doc-toc__item--nested", parent_html)
        self.assertIn("becss-doc-pager", parent_html)
        self.assertIn("Child Section &rarr;", parent_html)
        self.assertIn("&larr; Parent Guide", child_html)

    def test_mobile_pdf_action_bar_and_size_metadata(self) -> None:
        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Mobile Spec PDF",
                "doc_status": "published",
                "doc_file": (io.BytesIO(_MINIMAL_PDF), "mobile_spec.pdf"),
            },
            headers=self.headers,
            content_type="multipart/form-data",
        )
        build_res = StaticSiteBuilder(self.active_paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)
        pdf_html = (self.active_paths.builds_dir / "docs/general/mobile-spec-pdf/index.html").read_text(encoding="utf-8")
        self.assertIn("becss-doc-pdf-bar", pdf_html)
        self.assertIn("Open PDF in New Tab", pdf_html)
        self.assertIn("Download PDF", pdf_html)
        self.assertIn("<strong>Size:</strong>", pdf_html)

    def test_static_feed_filterbar_and_site_js_hook(self) -> None:
        self.client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "external",
                "doc_title": "Filterable External Doc",
                "doc_external_url": "https://example.org/spec",
                "doc_status": "published",
            },
            headers=self.headers,
        )
        build_res = StaticSiteBuilder(self.active_paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)
        feed_html = (self.active_paths.builds_dir / "docs/index.html").read_text(encoding="utf-8")
        self.assertIn("data-becss-doc-filterbar", feed_html)
        self.assertIn('data-doc-format="external"', feed_html)
        self.assertIn("data-doc-search=", feed_html)
        site_js = (self.active_paths.builds_dir / "becss-site.js").read_text(encoding="utf-8")
        self.assertIn("initDocFeedFilter", site_js)

    def test_non_markdown_ebook_synthesis_and_headless_cli_docs(self) -> None:
        md_ext = render_doc_for_ebook_markdown(
            {"doc_source_mode": "external", "doc_format": "external", "doc_external_url": "https://example.org/doc", "doc_summary": "External spec."},
            {"body_markdown": "", "body_html": ""},
        )
        self.assertIn("https://example.org/doc", md_ext)
        self.assertIn("External spec.", md_ext)

        repo_root = Path(__file__).resolve().parents[1]
        sample_pdf = Path(self._tmp.name) / "cli_spec.pdf"
        sample_pdf.write_bytes(_MINIMAL_PDF)

        def run_cli(*args: str) -> dict:
            proc = subprocess.run(
                [sys.executable, str(repo_root / "cms_cli.py"), "--root", self._tmp.name, *args],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"CLI failed: {proc.stdout}\n{proc.stderr}")
            return json.loads(proc.stdout)

        imp = run_cli("docs", "import", str(sample_pdf), "--title", "CLI PDF Spec", "--author", "Elton Boehnen")
        self.assertTrue(imp["ok"])
        self.assertEqual(imp["document"]["doc_format"], "pdf")

        lnk = run_cli("docs", "link", "https://example.org/rfc", "--title", "CLI External RFC")
        self.assertTrue(lnk["ok"])
        self.assertEqual(lnk["document"]["doc_source_mode"], "external")

        lst = run_cli("docs", "list", "--format", "pdf")
        self.assertGreaterEqual(lst["count"], 1)

        got = run_cli("docs", "get", "cli-pdf-spec")
        self.assertEqual(got["document"]["doc_title"], "CLI PDF Spec")

        deleted = run_cli("docs", "delete", "cli-pdf-spec", "--confirm")
        self.assertTrue(deleted["ok"])


if __name__ == "__main__":
    unittest.main()

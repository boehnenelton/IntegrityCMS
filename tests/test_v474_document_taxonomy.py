"""
V474 / PKG141 Verification Suite: Document Taxonomy Upgrade & Scope Opening.
Verifies AGENTS.md opens documents alongside pages, auto-detection & embedding of MD/PDF/HTML/TXT
uploads, external document URL radio mode, full metadata panel & table feed, and static build output.
"""

from __future__ import annotations

import io
import shutil
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_documents import detect_document_format, ingest_document_file, validate_external_doc_url
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app
from tests._test_env_guard import scrub_admin_token_env

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


class TestV474DocumentTaxonomy(unittest.TestCase):
    def setUp(self) -> None:
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmpdir = tempfile.TemporaryDirectory()
        self.work_root = Path(self.tmpdir.name)
        shutil.copytree(self.project_root / "resources", self.work_root / "resources")
        self.paths = CMSPaths.from_root(self.work_root)
        bootstrap_cms(self.paths, force_recreate=True)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_agents_md_opens_documents_taxonomy(self) -> None:
        agents = (self.project_root / "AGENTS.md").read_text(encoding="utf-8").lower()
        self.assertIn("strict scope freeze", agents)
        self.assertIn("documents", agents)
        self.assertIn("bp_docs.py", agents)

    def test_detect_document_format_and_external_url_validation(self) -> None:
        self.assertEqual(detect_document_format("spec.pdf", _MINIMAL_PDF), "pdf")
        self.assertEqual(detect_document_format("guide.md", b"# Hi"), "markdown")
        self.assertEqual(detect_document_format("manual.htm", b"<p>Hi</p>"), "html")
        self.assertEqual(detect_document_format("schema.105a.bejson", b"{}"), "bejson")
        self.assertEqual(detect_document_format("notes.txt", b"plain"), "text")

        self.assertEqual(validate_external_doc_url("https://example.org/spec.pdf"), "https://example.org/spec.pdf")
        with self.assertRaises(ValueError):
            validate_external_doc_url("javascript:alert(1)")
        with self.assertRaises(ValueError):
            validate_external_doc_url("/relative/only.pdf")

    def test_ingest_pdf_markdown_and_build_table_feed_with_embeds_and_metadata(self) -> None:
        scrub_admin_token_env(self)
        app = create_app(self.paths)
        app.config["TESTING"] = True
        client = app.test_client()

        new_html = client.get("/docs-admin/new").get_data(as_text=True)
        self.assertIn('name="doc_source_mode"', new_html)
        self.assertIn('value="import"', new_html)
        self.assertIn('value="external"', new_html)
        self.assertIn('name="spec_version"', new_html)
        self.assertIn('name="spec_author"', new_html)

        with client.session_transaction() as sess:
            csrf_tok = sess.get("_cms_csrf_token", "")
        headers = {"Origin": "http://localhost", "X-CSRF-Token": csrf_tok}

        # 1. Import a PDF document with full metadata
        resp_pdf = client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Architecture Spec PDF",
                "doc_summary": "Formal PDF specification.",
                "doc_status": "published",
                "doc_toc_order": "1",
                "spec_version": "2.1.0",
                "spec_author": "Elton Boehnen",
                "spec_release_ver": "320",
                "doc_file": (io.BytesIO(_MINIMAL_PDF), "arch_spec.pdf"),
            },
            headers=headers,
            content_type="multipart/form-data",
        )
        self.assertEqual(resp_pdf.status_code, 302)

        # 2. Import a Markdown document (auto-detects title from # Heading)
        resp_md = client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "",
                "doc_status": "published",
                "doc_toc_order": "2",
                "spec_version": "1.0.0",
                "doc_file": (io.BytesIO(b"# Quickstart Guide\n\nStep one details."), "quickstart.md"),
            },
            headers=headers,
            content_type="multipart/form-data",
        )
        self.assertEqual(resp_md.status_code, 302)

        # 3. Link an External document URL via radio mode
        resp_ext = client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "external",
                "doc_title": "External RFC Reference",
                "doc_external_url": "https://example.org/rfc/spec.pdf",
                "doc_summary": "Hosted externally.",
                "doc_status": "published",
                "doc_toc_order": "3",
                "spec_version": "1.4.0",
                "spec_author": "Standards Team",
            },
            headers=headers,
        )
        self.assertEqual(resp_ext.status_code, 302)

        # Build static site and verify table feed + individual embedded document pages + metadata
        active_paths = app.config["CMS_PATHS"]
        build_res = StaticSiteBuilder(active_paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)

        feed_html = (active_paths.builds_dir / "docs/index.html").read_text(encoding="utf-8")
        self.assertIn("Architecture Spec PDF", feed_html)
        self.assertIn("Quickstart Guide", feed_html)
        self.assertIn("External RFC Reference", feed_html)
        self.assertIn("PDF", feed_html)
        self.assertIn("EXTERNAL", feed_html)

        pdf_page = (active_paths.builds_dir / "docs/general/architecture-spec-pdf/index.html").read_text(encoding="utf-8")
        self.assertIn("becss-doc-meta", pdf_page)
        self.assertIn("Elton Boehnen", pdf_page)
        self.assertIn("v2.1.0", pdf_page)
        self.assertIn("becss-doc-embed", pdf_page)
        self.assertIn(".pdf", pdf_page)

        md_page = (active_paths.builds_dir / "docs/general/quickstart-guide/index.html").read_text(encoding="utf-8")
        self.assertIn("Step one details.", md_page)
        self.assertIn("becss-doc-meta", md_page)

        ext_page = (active_paths.builds_dir / "docs/general/external-rfc-reference/index.html").read_text(encoding="utf-8")
        self.assertIn("https://example.org/rfc/spec.pdf", ext_page)
        self.assertIn("becss-doc-external", ext_page)
        self.assertIn("Standards Team", ext_page)


if __name__ == "__main__":
    unittest.main()

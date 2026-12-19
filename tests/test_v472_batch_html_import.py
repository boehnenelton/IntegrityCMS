"""
V472 / PKG139 Verification Suite: Batch .html Document Ingestion into Pages (R-16 / #8).
Verifies title/excerpt extraction, filename fallback, XSS sanitization, unique slug allocation,
partial-failure resilience, Admin UI /editorial/import-html route, and static build output.
"""

from __future__ import annotations

import io
import shutil
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_import import batch_import_html_pages, derive_title_from_filename, extract_html_document
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app
from tests._test_env_guard import scrub_admin_token_env


class TestV472BatchHtmlImport(unittest.TestCase):
    def setUp(self) -> None:
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmpdir = tempfile.TemporaryDirectory()
        self.work_root = Path(self.tmpdir.name)
        shutil.copytree(self.project_root / "resources", self.work_root / "resources")
        self.paths = CMSPaths.from_root(self.work_root)
        bootstrap_cms(self.paths, force_recreate=True)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_extract_html_document_titles_fallbacks_and_xss_sanitization(self) -> None:
        self.assertEqual(derive_title_from_filename("release_notes-v2.htm"), "Release Notes V2")

        full_doc = (
            "<!doctype html><html><head><title>  Alpha Guide </title>"
            '<meta name="description" content="Concise meta excerpt."><style>body{color:red}</style></head>'
            '<body><h1>Ignored Heading</h1><p>Safe text.</p><script>alert(1)</script>'
            '<a href="javascript:evil()" onclick="boom()">Click</a></body></html>'
        )
        extracted = extract_html_document(full_doc, "alpha.html")
        self.assertEqual(extracted["title"], "Alpha Guide")
        self.assertEqual(extracted["excerpt"], "Concise meta excerpt.")
        self.assertIn("Safe text.", extracted["body_html"])
        self.assertNotIn("<script", extracted["body_html"].lower())
        self.assertNotIn("onclick", extracted["body_html"].lower())
        self.assertNotIn("javascript:", extracted["body_html"].lower())

        # Fragment without <title> or <h1> falls back to filename
        frag = extract_html_document("<p>Just a paragraph.</p>", "field_manual-01.htm")
        self.assertEqual(frag["title"], "Field Manual 01")
        self.assertEqual(frag["excerpt"], "Just a paragraph.")

    def test_batch_import_unique_slugs_partial_failures_and_static_build(self) -> None:
        files = [
            ("doc1.html", b"<html><head><title>Intro</title></head><body><p>First intro body.</p></body></html>"),
            ("doc2.htm", b"<html><body><h1>Intro</h1><p>Second intro body.</p></body></html>"),
            ("bad.exe", b"MZ\x00\x00binary"),
            ("empty.html", b"   "),
        ]
        report = batch_import_html_pages(
            self.paths,
            files,
            page_type="page",
            page_status="published",
            template_key="scaffold_content_page.html",
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["imported_count"], 2)
        self.assertEqual(report["failed_count"], 2)

        imported = [item for item in report["results"] if item["status"] == "imported"]
        slugs = [item["slug"] for item in imported]
        self.assertEqual(slugs, ["intro", "intro-2"])

        crud = EntityCRUDService(self.paths)
        body = crud.read_body(imported[0]["record_uuid"])
        self.assertIn("First intro body.", body.get("body_html", ""))

        # Verify static site builds cleanly with imported HTML pages
        build_res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)
        built_htmls = [p.relative_to(self.paths.builds_dir).as_posix() for p in self.paths.builds_dir.rglob("index.html")]
        self.assertTrue(any(path.endswith("intro/index.html") for path in built_htmls), built_htmls)
        self.assertTrue(any(path.endswith("intro-2/index.html") for path in built_htmls), built_htmls)

    def test_admin_editorial_import_html_route_multipart_upload(self) -> None:
        scrub_admin_token_env(self)
        app = create_app(self.paths)
        app.config["TESTING"] = True
        client = app.test_client()

        ed_html = client.get("/editorial").get_data(as_text=True)
        self.assertIn("/editorial/import-html", ed_html)

        form_html = client.get("/editorial/import-html").get_data(as_text=True)
        self.assertIn('name="html_files"', form_html)

        with client.session_transaction() as sess:
            csrf_tok = sess.get("_cms_csrf_token", "")
        headers = {"Origin": "http://localhost", "X-CSRF-Token": csrf_tok}

        resp = client.post(
            "/editorial/import-html",
            data={
                "page_type": "page",
                "page_status": "draft",
                "page_template_key": "scaffold_content_page.html",
                "html_files": [
                    (io.BytesIO(b"<h1>Batch One</h1><p>Hello world.</p>"), "batch_one.html"),
                    (io.BytesIO(b"not html"), "ignore.txt"),
                ],
            },
            headers=headers,
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn("Batch One", body)
        self.assertIn("imported", body)
        self.assertIn("ignore.txt", body)
        self.assertIn("skipped", body)


if __name__ == "__main__":
    unittest.main()

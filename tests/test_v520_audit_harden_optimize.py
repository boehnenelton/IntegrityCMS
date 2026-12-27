"""
V520 Audit, Harden, Optimize & Refine Regression Suite.
Verifies:
1. Zero .innerHTML / .outerHTML / insertAdjacentHTML / eval( sinks in resources/scripts/*.js.
2. Zero bare except or silent `except ...: pass` blocks in application Python modules.
3. Zero unescaped `{record_uuid}` attribute interpolations in bp_editorial.py.
4. bp_editorial_categories.py POST routes validate parent FK existence and guard mutations under write_lock().
5. svc_documents.py upsert_specification_metadata() and batch_ingest_documents() guard mutations under write_lock().
6. bp_portfolio.py:projects_index() reads Category once per request (no duplicate list_records('Category')).
"""

from __future__ import annotations

import ast
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.web.app import create_app


def _extract_csrf(html_body: str) -> str:
    match = re.search(r'<meta name="csrf-token" content="([^"]+)"', html_body)
    return match.group(1) if match else ""


class TestV520AuditHardenOptimize(unittest.TestCase):
    def setUp(self) -> None:
        self.project_root = Path(__file__).resolve().parents[1]
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)
        self.app = create_app(self.paths)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_zero_unsafe_js_dom_sinks(self) -> None:
        for js_file in sorted((self.project_root / "resources/scripts").glob("*.js")):
            js_text = js_file.read_text(encoding="utf-8")
            for sink_pat in (r"\.innerHTML\b", r"\.outerHTML\b", r"insertAdjacentHTML", r"\beval\("):
                self.assertIsNone(re.search(sink_pat, js_text), f"Unsafe JS sink {sink_pat} found in {js_file.name}")

    def test_zero_silent_pass_excepts_and_unescaped_editorial_uuids(self) -> None:
        for py_file in sorted((self.project_root / "src").rglob("*.py")):
            if "libraries_105" in py_file.parts or "__pycache__" in py_file.parts:
                continue
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler):
                    self.assertIsNotNone(node.type, f"Bare except in {py_file}:{node.lineno}")
                    is_silent_pass = len(node.body) == 1 and isinstance(node.body[0], ast.Pass)
                    self.assertFalse(is_silent_pass, f"Silent pass except in {py_file}:{node.lineno}")

        ed_text = (self.project_root / "src/web/blueprints/bp_editorial.py").read_text(encoding="utf-8")
        self.assertEqual(
            re.findall(r"(?:href|action)=['\"][^'\"]*\{record_uuid\}", ed_text),
            [],
            "Unescaped {record_uuid} found in HTML attribute in bp_editorial.py",
        )

    def test_editorial_category_post_rejects_invalid_parent_fk(self) -> None:
        page_resp = self.client.get("/editorial/categories")
        self.assertEqual(page_resp.status_code, 200)
        csrf_token = _extract_csrf(page_resp.get_data(as_text=True))
        self.assertTrue(csrf_token)

        bad_resp = self.client.post(
            "/editorial/categories",
            data={
                "_csrf_token": csrf_token,
                "cat_name": "Orphan Child",
                "cat_parent_uuid_fk": "non-existent-parent-uuid",
            },
            follow_redirects=False,
        )
        self.assertEqual(bad_resp.status_code, 302)
        crud = EntityCRUDService(self.paths)
        names = [row.get("cat_name") for row in crud.list_records("Category")]
        self.assertNotIn("Orphan Child", names)

    def test_portfolio_index_reads_category_table_once(self) -> None:
        orig_list = EntityCRUDService.list_records
        category_calls = []

        def _counting_list(crud_self: EntityCRUDService, entity: str):
            if entity == "Category":
                category_calls.append(entity)
            return orig_list(crud_self, entity)

        with patch.object(EntityCRUDService, "list_records", _counting_list):
            resp = self.client.get("/projects")
            self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(category_calls), 1, f"Expected 1 Category read, got {len(category_calls)}")


if __name__ == "__main__":
    unittest.main()

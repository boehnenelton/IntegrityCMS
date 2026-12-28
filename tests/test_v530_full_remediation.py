"""V530 / PKG203 Full Audit Remediation Regression Gate (R-02, S-01, S-05, S-07, S-08)."""
from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parents[1]
APP_SRC_ROOT = ROOT / "src"


def _iter_app_python_files() -> List[Path]:
    """Return all application Python files under src/, excluding vendored src/lib/."""
    files: List[Path] = []
    for py_file in sorted(APP_SRC_ROOT.rglob("*.py")):
        rel_parts = py_file.relative_to(APP_SRC_ROOT).parts
        if rel_parts and rel_parts[0] == "lib":
            continue
        files.append(py_file)
    return files


class TestV530FullRemediation(unittest.TestCase):
    """Verify all V530 / PKG203 remediations remain enforced."""

    def test_r02_shared_html_chrome_partials_used_by_all_templates(self) -> None:
        """All full-document templates must use shared chrome partials with zero duplicated header/footer."""
        partials_dir = ROOT / "resources/themes/default/partials"
        header_partial = partials_dir / "chrome_header.html"
        footer_partial = partials_dir / "chrome_footer.html"
        self.assertTrue(header_partial.is_file(), "Missing chrome_header.html partial")
        self.assertTrue(footer_partial.is_file(), "Missing chrome_footer.html partial")
        self.assertIn('class="becss-topbar"', header_partial.read_text(encoding="utf-8"))
        self.assertIn('class="becss-footer"', footer_partial.read_text(encoding="utf-8"))

        templates_dir = ROOT / "resources/themes/default/templates"
        full_doc_templates = [
            tpl
            for tpl in sorted(templates_dir.rglob("*.html"))
            if "<!DOCTYPE html>" in tpl.read_text(encoding="utf-8")
        ]
        self.assertEqual(len(full_doc_templates), 22)
        for tpl in full_doc_templates:
            content = tpl.read_text(encoding="utf-8")
            self.assertIn("{{ CHROME_HEADER }}", content, f"{tpl.name} missing CHROME_HEADER token")
            self.assertIn("{{ CHROME_FOOTER }}", content, f"{tpl.name} missing CHROME_FOOTER token")
            self.assertNotIn('<header class="becss-topbar">', content, f"{tpl.name} duplicates topbar chrome")
            self.assertNotIn('<footer class="becss-footer">', content, f"{tpl.name} duplicates footer chrome")

    def test_s01_schema_fields_registry_covers_all_105_entities(self) -> None:
        """SchemaFields/FIELDS must expose every field from dom_schema_105.ENTITY_SCHEMAS plus record_uuid."""
        from src.domain.dom_schema_105 import get_canonical_entities, get_site_registry_entities
        from src.infra.inf_schema_fields import (
            ALL_SCHEMA_FIELDS,
            FIELDS,
            SchemaFields,
            get_record_field,
            is_known_schema_field,
        )

        self.assertIs(FIELDS, SchemaFields)
        expected_fields = {"record_uuid"}
        for entity_def in get_canonical_entities() + get_site_registry_entities():
            for field_def in entity_def.get("fields", []):
                field_name = field_def.get("name") if isinstance(field_def, dict) else field_def[0]
                if field_name:
                    expected_fields.add(field_name)

        missing = sorted(expected_fields - ALL_SCHEMA_FIELDS)
        self.assertEqual(missing, [], f"SchemaFields missing fields: {missing}")
        for field_name in expected_fields:
            self.assertTrue(is_known_schema_field(field_name), f"Not recognized: {field_name}")

        sample_record = {FIELDS.RECORD_UUID: "u-1", FIELDS.DOC_TITLE: "Spec"}
        self.assertEqual(get_record_field(sample_record, FIELDS.DOC_TITLE), "Spec")
        self.assertEqual(get_record_field(sample_record, FIELDS.DOC_SLUG, "fallback"), "fallback")

    def test_s05_zero_missing_docstrings_in_app_src(self) -> None:
        """Every application function and method in src/ must have a docstring."""
        missing: List[str] = []
        for py_file in _iter_app_python_files():
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            rel_path = py_file.relative_to(ROOT).as_posix()
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if not ast.get_docstring(node):
                        missing.append(f"{rel_path}:{node.lineno}:{node.name}")
        self.assertEqual(missing, [], f"Functions missing docstrings: {missing[:10]}")

    def test_s07_zero_lines_over_120_chars_in_app_src(self) -> None:
        """No line in application src/ modules may exceed 120 characters."""
        violations: List[str] = []
        for py_file in _iter_app_python_files():
            rel_path = py_file.relative_to(ROOT).as_posix()
            for lineno, line in enumerate(py_file.read_text(encoding="utf-8").splitlines(), start=1):
                if len(line) > 120:
                    violations.append(f"{rel_path}:{lineno} ({len(line)} chars)")
        self.assertEqual(violations, [], f"Lines > 120 chars: {violations[:10]}")

    def test_s08_zero_functions_over_80_lines_and_docs_renderer_split(self) -> None:
        """No application function in src/ may exceed 80 lines; DocumentRenderer lives in dom_docs_renderer."""
        from src.domain.dom_docs_renderer import DocumentRenderer
        from src.domain.dom_strategy_renderers import STRATEGY_RENDERERS

        self.assertIn(DocumentRenderer, STRATEGY_RENDERERS)

        oversized: List[str] = []
        for py_file in _iter_app_python_files():
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            rel_path = py_file.relative_to(ROOT).as_posix()
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    end_lineno = getattr(node, "end_lineno", node.lineno) or node.lineno
                    length = end_lineno - node.lineno + 1
                    if length > 80:
                        oversized.append(f"{rel_path}:{node.lineno}:{node.name} ({length}L)")
        self.assertEqual(oversized, [], f"Functions > 80 lines: {oversized}")

    def test_readme_module_and_test_counts_in_sync(self) -> None:
        """README.md must reflect live infra/domain module counts and test module count."""
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        live_dom = len(list((ROOT / "src/domain").glob("dom_*.py")))
        live_inf = len(list((ROOT / "src/infra").glob("inf_*.py")))
        live_test_modules = len(list((ROOT / "tests").glob("test_*.py")))

        self.assertIn(f"{live_dom} dom_*.py modules", readme)
        self.assertIn(f"{live_inf} inf_*.py modules", readme)
        self.assertIn(f"{live_test_modules} unittest modules", readme)
        self.assertIn(f"**{live_test_modules}-module**", readme)


if __name__ == "__main__":
    unittest.main()

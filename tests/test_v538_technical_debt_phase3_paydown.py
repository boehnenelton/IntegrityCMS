"""Regression tests for V538 / PKG211 Technical Debt Phase 3 Paydown (TD-08 + TD-04)."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from src.services.svc_static_build_seo_and_search_emitters import (
    CMS_STATIC_SITE_PUBLIC_HEADERS,
    assemble_cms_static_site_search_index_items,
    build_cms_static_site_syndication_items,
    emit_cms_static_site_stage7_seo_artifacts,
    lint_cms_static_site_stage8_html_outputs,
)
from src.web.web_editorial_admin_view_renderers import (
    CMS_EDITORIAL_PAGE_STATUS_OPTIONS,
    CMS_EDITORIAL_PAGE_TEMPLATE_OPTIONS,
    CMS_EDITORIAL_PAGE_TYPE_OPTIONS,
    render_cms_editorial_author_profile_form,
    render_cms_editorial_html_import_results_table,
    render_cms_editorial_index_table_rows,
    render_cms_editorial_page_composer_form,
    render_cms_editorial_status_filter_tabs,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestV538TechnicalDebtPhase3Paydown(unittest.TestCase):
    """Verify TD-08 dev/ archival and TD-04 god-module decomposition."""

    def test_td08_superseded_dev_docs_archived(self) -> None:
        """Historical dev/docs/ and dev/features_pending.md live under dev/archive/."""
        archive_dir = REPO_ROOT / "dev" / "archive"
        self.assertTrue(archive_dir.is_dir())
        self.assertTrue((archive_dir / "docs" / "features.md").is_file())
        self.assertTrue((archive_dir / "docs" / "recipes" / "CMS_Master_Design_Patterns_Recipe.md").is_file())
        self.assertTrue((archive_dir / "features_pending.md").is_file())
        self.assertFalse((REPO_ROOT / "dev" / "docs").exists())
        self.assertFalse((REPO_ROOT / "dev" / "features_pending.md").exists())
        # Active living governance files remain in dev/
        for active_name in ("change-log.md", "UIPref.md", "TODO.md", "full_scope_audit_checklist.md"):
            self.assertTrue((REPO_ROOT / "dev" / active_name).is_file(), f"Missing active dev/{active_name}")

    def test_td04a_site_builder_stage7_8_extracted_and_flask_free(self) -> None:
        """Stage 7/8 SEO/search/linter emitters live in Tier 4 module with zero Flask imports."""
        emitter_path = REPO_ROOT / "src" / "services" / "svc_static_build_seo_and_search_emitters.py"
        builder_path = REPO_ROOT / "src" / "services" / "svc_site_builder.py"
        self.assertTrue(emitter_path.is_file())
        builder_lines = len(builder_path.read_text(encoding="utf-8").splitlines())
        self.assertLess(builder_lines, 1150, f"svc_site_builder.py should stay < 1150 LOC, got {builder_lines}")
        tree = ast.parse(emitter_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                self.assertFalse((node.module or "").startswith("flask"))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(alias.name.startswith("flask"))
        self.assertIn("X-Content-Type-Options: nosniff", CMS_STATIC_SITE_PUBLIC_HEADERS)
        self.assertTrue(callable(build_cms_static_site_syndication_items))
        self.assertTrue(callable(assemble_cms_static_site_search_index_items))
        self.assertTrue(callable(emit_cms_static_site_stage7_seo_artifacts))
        self.assertTrue(callable(lint_cms_static_site_stage8_html_outputs))

    def test_td04b_editorial_view_renderers_extracted_cleanly(self) -> None:
        """Editorial HTML view renderers live in Tier 5 helper while bp_editorial stays < 950 LOC."""
        renderer_path = REPO_ROOT / "src" / "web" / "web_editorial_admin_view_renderers.py"
        bp_path = REPO_ROOT / "src" / "web" / "blueprints" / "bp_editorial.py"
        self.assertTrue(renderer_path.is_file())
        bp_lines = len(bp_path.read_text(encoding="utf-8").splitlines())
        self.assertLess(bp_lines, 950, f"bp_editorial.py should stay < 950 LOC, got {bp_lines}")
        self.assertEqual(CMS_EDITORIAL_PAGE_STATUS_OPTIONS, ("published", "draft", "review", "archived"))
        self.assertEqual(CMS_EDITORIAL_PAGE_TYPE_OPTIONS, ("blog", "page", "article"))
        self.assertEqual(len(CMS_EDITORIAL_PAGE_TEMPLATE_OPTIONS), 3)
        self.assertTrue(callable(render_cms_editorial_page_composer_form))
        self.assertTrue(callable(render_cms_editorial_status_filter_tabs))
        self.assertTrue(callable(render_cms_editorial_index_table_rows))
        self.assertTrue(callable(render_cms_editorial_author_profile_form))
        self.assertTrue(callable(render_cms_editorial_html_import_results_table))
        tabs_html = render_cms_editorial_status_filter_tabs([], "")
        self.assertIn("All (0)", tabs_html)


if __name__ == "__main__":
    unittest.main()

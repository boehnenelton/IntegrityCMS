"""V546 / PKG219 Regression Suite: Light-Theme #DE2626 Emphasis, Content Auto-Styling & Table Containment Audit."""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from src.domain.dom_projects import render_project_markdown
from src.domain.dom_security import sanitize_html, wrap_html_tables_for_scroll
from src.domain.dom_theme_engine import compose_theme_css
from src.services.svc_entity_crud import EntityCRUDService, markdown_to_html
from src.services.svc_projects import ProjectService
from src.services.svc_site_builder import StaticSiteBuilder
from tests._test_helpers import stage_bootstrapped_cms_slot

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestV546LightThemeContentAndTableAudit(unittest.TestCase):
    """Verify Policy CMS-STYLE-01: light-theme #DE2626 rules, auto-styled content, and contained scrolling tables."""

    def setUp(self) -> None:
        """Stage an isolated bootstrapped CMS slot."""
        self._tmp = tempfile.TemporaryDirectory(prefix="icms_v546_")
        self.tmp_root = Path(self._tmp.name)
        self.paths = stage_bootstrapped_cms_slot(REPO_ROOT, self.tmp_root)

    def tearDown(self) -> None:
        """Clean up temporary slot directory."""
        self._tmp.cleanup()

    def test_light_theme_css_present_in_both_dark_and_light_builds_and_headers_never_red(self) -> None:
        """Compiled style.css includes html[data-theme='light'] #DE2626 bold/label rules and black header lock."""
        styles_dir = REPO_ROOT / "resources" / "themes" / "default" / "styles"
        for theme_mode in ("dark", "light"):
            css = compose_theme_css(styles_dir, theme_name=theme_mode)
            self.assertIn('html[data-theme="light"]', css)
            self.assertIn("--accent-red: #DE2626", css)
            self.assertIn("POLICY CMS-STYLE-01", css)
            # Bolds and labels use --accent-red in light theme
            self.assertRegex(
                css,
                r'html\[data-theme="light"\][^{]*strong[^{]*label[^{]*\{\s*color:\s*var\(--accent-red\);',
            )
            # Headings (including nested strong/b/a) stay strictly --fg-primary (never red)
            self.assertRegex(
                css,
                r'html\[data-theme="light"\][^{]*h1,\s*h2,\s*h3,\s*h4,\s*h5,\s*h6[^{]*\{\s*color:\s*var\(--fg-primary\);',
            )
            # Contained horizontal-scroll table wrapper & auto-styled bare tables
            self.assertIn(".becss-table-wrap", css)
            self.assertIn(".table-container", css)
            self.assertIn("h2 a:not(.becss-project-link-pill)", css)
            self.assertIn("overflow-x: auto;", css)
            self.assertIn("--surface-object-bg: #000000;", css)
            self.assertIn("--surface-object-fg: #FFFFFF;", css)
            self.assertIn(".becss-object-badge", css)
            self.assertIn("border: 1px solid var(--surface-object-border);", css)
            self.assertIn("background-color: var(--surface-object-bg);", css)
            self.assertIn(".becss-schema-box", css)
            self.assertIn("white-space: pre-wrap;", css)
            # Zero red border-top on table th headers (POL_10_6A / CMS-STYLE-01)
            self.assertIsNone(
                re.search(
                    r"\bth\b[^{}]*\{[^{}]*border-top\s*:[^;{}]*(?:var\(--accent-red\)|#de2626)",
                    css,
                    re.IGNORECASE | re.DOTALL,
                ),
                f"Red border-top found on table th in {theme_mode} theme CSS",
            )
            # Horizontal-scrolling badge/tab containers hide scrollbars
            self.assertIn("scrollbar-width: none;", css)
            self.assertIn(".becss-project-links::-webkit-scrollbar", css)
            self.assertIn(".becss-project-tabs::-webkit-scrollbar", css)

    def test_sanitize_and_markdown_auto_wrap_tables_without_double_wrapping(self) -> None:
        """Bare Markdown and HTML tables are automatically wrapped in .becss-table-wrap idempotently."""
        md_table = "## Metrics\n\n| Col A | Col B |\n| --- | --- |\n| **Val 1** | Val 2 |\n"
        html_ed = markdown_to_html(md_table)
        self.assertIn('<div class="becss-table-wrap"><table>', html_ed)
        self.assertEqual(html_ed.count("becss-table-wrap"), 1)

        html_proj = render_project_markdown(md_table)
        self.assertIn('<div class="becss-table-wrap"><table>', html_proj)
        self.assertEqual(html_proj.count("becss-table-wrap"), 1)

        # Already-wrapped table must NOT be double-wrapped
        already_wrapped = '<div class="becss-table-wrap"><table><tr><td>X</td></tr></table></div>'
        re_wrapped = wrap_html_tables_for_scroll(already_wrapped)
        self.assertEqual(re_wrapped.count("becss-table-wrap"), 1)

        # Adjacent short tables: second bare table MUST still be wrapped even within 120 chars of first wrapper
        adjacent = (
            '<div class="becss-table-wrap"><table><tr><td>1</td></tr></table></div>'
            '<p>Next:</p><table><tr><td>2</td></tr></table>'
        )
        wrapped_adj = wrap_html_tables_for_scroll(adjacent)
        self.assertEqual(wrapped_adj.count("becss-table-wrap"), 2)

        # EBook .table-container is respected without double-wrapping
        ebook_tbl = '<div class="table-container"><table><tr><td>E</td></tr></table></div>'
        self.assertEqual(wrap_html_tables_for_scroll(ebook_tbl).count("becss-table-wrap"), 0)

        # Raw HTML sanitization strips inline styles and wraps bare table
        raw_html = '<section><h2 style="color:red">Heading</h2><table><tr><th>A</th></tr><tr><td>1</td></tr></table></section>'
        clean_html = sanitize_html(raw_html)
        self.assertNotIn("style=", clean_html)
        self.assertIn('<div class="becss-table-wrap"><table>', clean_html)

    def test_built_light_theme_site_has_zero_unwrapped_tables_and_policy_docs_exist(self) -> None:
        """Full light-theme build wraps all published tables and Policy CMS-STYLE-01 is documented."""
        crud = EntityCRUDService(self.paths)
        crud.set_site_config("active_theme", "light", group="theme")
        page_rec = crud.create_record(
            "PageRecord",
            {
                "page_title": "Light Theme Table Audit Post",
                "page_slug": "light-theme-table-audit",
                "page_type": "blog",
                "page_status": "published",
            },
        )
        crud.db.write_content_body(
            page_rec["record_uuid"],
            markdown_to_html(
                "## Section Heading\n\n**Bold emphasis** and table:\n\n| Key | Value |\n| --- | --- |\n| A | B |\n"
            ),
        )
        proj_svc = ProjectService(self.paths)
        proj_svc.create_project(
            title="Audit Project",
            slug="audit-project",
            subtitle="Table containment check",
            bindings={"project_readme_md": "## Spec\n\n| Metric | Score |\n| --- | --- |\n| Purity | 100 |\n"},
        )
        res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(res.get("ok"), res)

        unwrapped_tables = []
        for html_file in sorted(self.paths.builds_dir.rglob("*.html")):
            text = html_file.read_text(encoding="utf-8")
            for match in re.finditer(r"<table\b", text, re.IGNORECASE):
                preceding = text[max(0, match.start() - 140) : match.start()]
                if "becss-table-wrap" not in preceding and "table-scroll" not in preceding:
                    unwrapped_tables.append(html_file.relative_to(self.paths.builds_dir).as_posix())
        self.assertEqual(unwrapped_tables, [], f"Unwrapped <table> elements found: {unwrapped_tables}")

        # Verify written policy doc & AGENTS.md reference exist
        policy_doc = REPO_ROOT / "dev" / "CONTENT_PUBLISHING_STANDARD.md"
        self.assertTrue(policy_doc.is_file())
        policy_text = policy_doc.read_text(encoding="utf-8")
        self.assertIn("CMS-STYLE-01", policy_text)
        self.assertIn("#DE2626", policy_text)
        self.assertIn("becss-table-wrap", policy_text)
        agents_text = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("CMS-STYLE-01", agents_text)
        self.assertIn("dev/CONTENT_PUBLISHING_STANDARD.md", agents_text)


if __name__ == "__main__":
    unittest.main()

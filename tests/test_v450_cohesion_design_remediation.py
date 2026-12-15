"""Regression tests for v4.5.0/v4.5.1 CSS cohesion, stylesheet skeletization, and design parity."""

from __future__ import annotations

import re
import shutil
import tempfile
import unittest
from pathlib import Path

from src.domain.dom_theme_engine import compose_theme_css
from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder


class TestV450CohesionDesignRemediation(unittest.TestCase):
    """Verify AGENTS.md notes, zero blueprint inline styles, CSS variables, skeletized styles, and home H1."""

    def setUp(self) -> None:
        self.project_root = Path(__file__).resolve().parents[1]
        self.styles_dir = self.project_root / "resources" / "themes" / "default" / "styles"

    def test_agents_md_records_one_at_a_time_feeds_and_css_variable_componentization(self) -> None:
        agents_text = (self.project_root / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("one at a time", agents_text.lower())
        self.assertIn("css custom properties", agents_text.lower())
        self.assertIn("componentize", agents_text.lower())

    def test_zero_inline_styles_across_all_admin_blueprints(self) -> None:
        blueprints_dir = self.project_root / "src" / "web" / "blueprints"
        offenders = [
            bp_path.name
            for bp_path in sorted(blueprints_dir.glob("*.py"))
            if 'style="' in bp_path.read_text(encoding="utf-8")
        ]
        self.assertEqual(offenders, [], msg=f"Inline style= found in blueprints: {offenders}")

    def test_admin_and_public_dark_tokens_and_css_variables_aligned(self) -> None:
        admin_css = (self.project_root / "resources" / "scripts" / "admin-shell.css").read_text(encoding="utf-8")
        tokens_css = (self.styles_dir / "tokens.css").read_text(encoding="utf-8")
        composed_dark = compose_theme_css(self.styles_dir, "dark")
        light_css = (self.styles_dir / "light.css").read_text(encoding="utf-8")

        for hex_token in ("#060606", "#0E0E10", "#161618", "#8E8E93", "#DE2626"):
            self.assertIn(hex_token, admin_css, msg=f"Missing {hex_token} in admin-shell.css")
            self.assertIn(hex_token, tokens_css, msg=f"Missing {hex_token} in tokens.css")

        for var_name in ("--font-sans:", "--font-mono:", "--space-2:", "--space-5:", "var(--font-mono)"):
            self.assertIn(var_name, admin_css, msg=f"Missing {var_name} in admin-shell.css")
            self.assertIn(var_name, composed_dark, msg=f"Missing {var_name} in composed public CSS")

        for css_text in (light_css, tokens_css):
            self.assertIn("--fg-primary: #000000;", css_text)
            self.assertIn("--fg-secondary: #27272A;", css_text)
            self.assertIn("--fg-muted: #52525B;", css_text)

        self.assertNotIn("!important", admin_css)
        self.assertIn("var(--z-drawer)", admin_css)

    def test_skeletized_public_css_covers_all_template_classes_with_zero_hardcoded_hex(self) -> None:
        skeletons_dir = self.styles_dir / "skeletons"
        expected_partials = (
            "00_base_chrome.css",
            "01_layout_headers.css",
            "02_cards_grid.css",
            "03_prose_docs_tables.css",
            "04_media_apps_ads.css",
        )
        for partial_name in expected_partials:
            partial_path = skeletons_dir / partial_name
            self.assertTrue(partial_path.is_file(), msg=f"Missing skeleton partial: {partial_name}")
            partial_text = re.sub(r"/\*.*?\*/", "", partial_path.read_text(encoding="utf-8"), flags=re.S)
            self.assertEqual(
                re.findall(r"#[0-9a-fA-F]{3,8}\b", partial_text),
                [],
                msg=f"Hardcoded hex literal found in {partial_name}",
            )

        composed_css = re.sub(r"/\*.*?\*/", "", compose_theme_css(self.styles_dir, "dark"), flags=re.S)
        defined_classes = set(re.findall(r"\.([a-zA-Z][a-zA-Z0-9_-]*)", composed_css))

        for required_cls in (
            "becss-table",
            "becss-doc-toc",
            "becss-doc-body",
            "becss-prose__body",
            "becss-bulletin__body",
        ):
            self.assertIn(required_cls, defined_classes)

        templates_dir = self.project_root / "resources" / "themes" / "default" / "templates"
        used_classes = set()
        for tpl_path in templates_dir.glob("**/*.html"):
            for match in re.finditer(r'class="([^"]+)"', tpl_path.read_text(encoding="utf-8")):
                for token in match.group(1).split():
                    if "{{" not in token and "}}" not in token:
                        used_classes.add(token)
        self.assertEqual(sorted(used_classes - defined_classes), [])

    def test_master_index_renders_semantic_h1_heading(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            shutil.copytree(self.project_root / "resources", tmp_root / "resources")
            paths = CMSPaths.from_root(tmp_root)
            bootstrap_cms(paths)
            result = StaticSiteBuilder(paths).build(clean=True)
            self.assertTrue(result["ok"], msg=str(result.get("log")))
            index_html = (paths.builds_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn('<h1 class="becss-page-header__title">', index_html)


if __name__ == "__main__":
    unittest.main()

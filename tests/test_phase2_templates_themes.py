"""
Phase 2 Exit Gate Verification Suite: 14 Active Root Tokenized Templates & Dual-Theme BECSS Engine.
Verifies:
- All 14 active root scaffold templates exist (superseded taxonomy templates live under skeletons/)
- scaffold_fluff_linter.audit_template() == 0 violations across all 14 root templates
- 0 unreplaced {{ TOKEN }} strings when rendered via dom_token_engine
- Dual-theme BECSS composition (light.css / dark.css + framework_core_layout.css)
- Native light/dark overlay cards & CSP-safe data-fallback in dom_card_renderer
- SEO sitemap.xml & robots.txt generation
"""

from __future__ import annotations

import unittest
from pathlib import Path

from src.lib import ensure_libraries_105

ensure_libraries_105()
from scaffold_fluff_linter import audit_template

from src.domain.dom_card_renderer import render_feed_card
from src.domain.dom_seo_generator import generate_robots_txt, generate_sitemap_xml
from src.domain.dom_theme_engine import compose_theme_css
from src.domain.dom_token_engine import extract_tokens, find_unreplaced_tokens, render_template
from src.infra.inf_paths import CMSPaths

EXPECTED_ROOT_TEMPLATES = [
    "scaffold_master_index.html",
    "scaffold_feed.html",
    "scaffold_category_feed.html",
    "scaffold_blog_post.html",
    "scaffold_content_page.html",
    "scaffold_document.html",
    "scaffold_consolidated_ebook.html",
    "scaffold_project_showcase.html",
    "scaffold_image_feed.html",
    "scaffold_image_lightbox.html",
    "scaffold_media_grid.html",
    "scaffold_author_profile.html",
    "scaffold_home_bulletin.html",
    "scaffold_404.html",
]


class TestPhase2TemplatesThemes(unittest.TestCase):
    def setUp(self) -> None:
        self.paths = CMSPaths.from_root()

    def test_all_root_templates_exist_and_pass_fluff_linter(self) -> None:
        tpl_dir = self.paths.templates_dir
        found = sorted(p.name for p in tpl_dir.glob("scaffold_*.html"))
        self.assertEqual(len(found), 14)
        self.assertEqual(set(found), set(EXPECTED_ROOT_TEMPLATES))

        for name in EXPECTED_ROOT_TEMPLATES:
            path = tpl_dir / name
            violations = audit_template(path)
            self.assertEqual(violations, [], f"Fluff linter violations in {name}: {violations}")

    def test_all_root_templates_render_with_zero_unreplaced_tokens(self) -> None:
        tpl_dir = self.paths.templates_dir
        for name in EXPECTED_ROOT_TEMPLATES:
            raw = (tpl_dir / name).read_text(encoding="utf-8")
            tokens = extract_tokens(raw)
            self.assertGreater(len(tokens), 0, f"Template {name} has no tokens")
            ctx = {tok: f"val_{tok.lower()}" for tok in tokens}
            rendered = render_template(raw, ctx, strict=True)
            self.assertEqual(find_unreplaced_tokens(rendered), [])

    def test_dual_theme_css_composition(self) -> None:
        dark_css = compose_theme_css(self.paths.styles_dir, "dark")
        light_css = compose_theme_css(self.paths.styles_dir, "light")
        self.assertIn("#060606", dark_css)
        self.assertIn("#DE2626", dark_css)
        self.assertIn("#F7F7F9", light_css)
        self.assertIn("#DE2626", light_css)

    def test_card_renderer_light_dark_and_onerror_fallback(self) -> None:
        light_card = render_feed_card("Spec Alpha", "/blog/spec/", "Docs", theme_name="light")
        self.assertIn("assets/branding/feed_img_light.webp", light_card)
        self.assertIn("card-theme-light", light_card)

        dark_card = render_feed_card("Spec Beta", "/blog/beta/", "Docs", theme_name="dark")
        self.assertIn("assets/branding/feed_img_dark.webp", dark_card)
        self.assertIn("card-theme-dark", dark_card)

        custom_card = render_feed_card(
            "Custom Post",
            "/blog/custom/",
            "News",
            featured_asset_filename="hero.webp",
            theme_name="dark",
            rel_prefix="../",
        )
        self.assertIn("../assets/hero.webp", custom_card)
        self.assertIn("data-fallback=", custom_card)
        self.assertNotIn("onerror=", custom_card)
        self.assertIn("card-text-overlay-fallback", custom_card)

    def test_seo_generators(self) -> None:
        xml = generate_sitemap_xml("https://example.com/", ["index.html", "blog/index.html"])
        self.assertIn("<loc>https://example.com/index.html</loc>", xml)
        self.assertIn("<loc>https://example.com/blog/index.html</loc>", xml)
        robots = generate_robots_txt("https://example.com")
        self.assertIn("Sitemap: https://example.com/sitemap.xml", robots)


if __name__ == "__main__":
    unittest.main()

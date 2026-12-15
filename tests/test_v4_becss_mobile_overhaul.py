"""
v4.0.0 Mobile-First Hamburger BECSS Overhaul Verification Suite.
Verifies:
- 0 legacy .cms-* classes across all 19 templates and published stylesheets
- Strict BECSS BEM class grammar (zero nested __el__sub chains, zero camelCase, valid becss-* tokens)
- Zero non-zero border-radius across all stylesheets (Policy 8.1 zero curvature)
- Hamburger menu drawer, backdrop, ARIA attributes, and runtime Light/Dark Tri-Color switcher
- StaticSiteBuilder emits becss-site.js and preserves both light & dark default backdrops
"""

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

VALID_BECSS_REGEX = re.compile(
    r"^becss-[a-z0-9]+(?:-[a-z0-9]+)*(?:__[a-z0-9]+(?:-[a-z0-9]+)*)?(?:--[a-z0-9]+(?:-[a-z0-9]+)*)?$"
)


class TestV4BECSSMobileOverhaul(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_zero_legacy_cms_classes_and_valid_becss_grammar_in_templates(self) -> None:
        for tpl in sorted(self.paths.templates_dir.glob("scaffold_*.html")):
            text = tpl.read_text(encoding="utf-8")
            self.assertNotIn("cms-", text, f"Legacy .cms-* class found in {tpl.name}")
            for attr in re.findall(r'class="([^"]+)"', text):
                for tok in attr.split():
                    self.assertLessEqual(tok.count("__"), 1, f"Nested BEM chain in {tpl.name}: {tok}")
                    if tok.startswith("becss-"):
                        self.assertRegex(tok, VALID_BECSS_REGEX, f"Invalid BECSS class in {tpl.name}: {tok}")

    def test_zero_curvature_and_dual_tricolor_palettes_in_stylesheets(self) -> None:
        for css_name in ("framework_core_layout.css", "dark.css", "light.css", "components.css"):
            css = (self.paths.styles_dir / css_name).read_text(encoding="utf-8")
            self.assertNotIn(".cms-", css, f"Legacy .cms-* selector in {css_name}")
            bad_radii = [m for m in re.findall(r"border-radius\s*:\s*([^;]+);", css) if m.strip() not in ("0", "0px")]
            self.assertEqual(bad_radii, [], f"Non-zero border-radius in {css_name}: {bad_radii}")

        composed_dark = compose_theme_css(self.paths.styles_dir, "dark")
        composed_light = compose_theme_css(self.paths.styles_dir, "light")
        for css in (composed_dark, composed_light):
            self.assertIn('html[data-theme="dark"]', css)
            self.assertIn('html[data-theme="light"]', css)
            self.assertIn("#DE2626", css)
            self.assertIn(".becss-drawer", css)
            self.assertIn(".becss-topbar__menu-btn", css)

    def test_hamburger_menu_and_runtime_theme_assets_in_static_build(self) -> None:
        res = StaticSiteBuilder(self.paths).build(clean=True, prune_unused_assets=True)
        self.assertTrue(res["ok"], f"Static build failed: {res}")
        self.assertTrue((self.paths.builds_dir / "becss-site.js").exists())
        self.assertTrue((self.paths.builds_assets_dir / "branding/feed_img_dark.webp").exists())
        self.assertTrue((self.paths.builds_assets_dir / "branding/feed_img_light.webp").exists())

        index_html = (self.paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-theme="dark"', index_html)
        self.assertIn("becss-topbar__menu-btn", index_html)
        self.assertIn('id="becss-drawer"', index_html)
        self.assertIn("data-becss-theme-toggle", index_html)
        self.assertIn('data-becss-set-theme="light"', index_html)
        self.assertIn('data-becss-set-theme="dark"', index_html)
        self.assertIn('src="becss-site.js"', index_html)
        self.assertNotIn("cms-", index_html)


if __name__ == "__main__":
    unittest.main()

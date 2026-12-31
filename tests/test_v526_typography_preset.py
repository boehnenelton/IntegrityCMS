# Domains: [global, python, data_bejson, branding, libraries_105]
"""
V526 / PKG197 Per-Site Typography & Persistent Font Selection Test Suite.
Covers default vs modern_blog CSS composition (zero render-blocking @import),
non-blocking <link rel='preconnect'> + <link rel='stylesheet'> HTML injection,
system zero-external-request output, persistent per-slot CLI theme fonts &
partial updates, and /build-config POST + preview strip verification.
"""

from __future__ import annotations

import io
import json
import re as regex_mod
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

PROJECT_ROOT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT_DIR))

import cms_cli  # noqa: E402
from src.domain.dom_schema_105 import default_site_config_rows  # noqa: E402
from src.domain.dom_security import is_allowed_site_config_key, sanitize_typography_preset  # noqa: E402
from src.domain.dom_theme_engine import (  # noqa: E402
    build_font_link_tags,
    build_typography_preset_css,
    compose_theme_css,
    normalize_font_choice,
    normalize_typography_preset,
)
from src.infra.inf_paths import CMSPaths  # noqa: E402
from src.services.svc_entity_crud import EntityCRUDService  # noqa: E402
from src.services.svc_lifecycle import bootstrap_cms  # noqa: E402
from src.services.svc_site_builder import StaticSiteBuilder  # noqa: E402
from src.services.svc_site_registry import SiteRegistryService  # noqa: E402
from src.web.app import create_app  # noqa: E402


class TestV526TypographyPreset(unittest.TestCase):
    """Verify per-site typography_preset and persistent font choices across domain, CLI, build, and web UI."""

    def setUp(self) -> None:
        self._temp_dir_handle = tempfile.TemporaryDirectory()
        self.root_dir = Path(self._temp_dir_handle.name) / "icms_root"
        self.root_dir.mkdir(parents=True, exist_ok=True)
        (self.root_dir / "resources").symlink_to(PROJECT_ROOT_DIR / "resources", target_is_directory=True)
        base_cms_paths = CMSPaths.from_root(self.root_dir)
        self.registry = SiteRegistryService(base_cms_paths)
        self.registry.bootstrap_registry()
        self.paths_slot1 = self.registry.resolve_slot_paths("internal1")
        self.paths_slot2 = self.registry.resolve_slot_paths("internal2")
        bootstrap_cms(self.paths_slot1)
        bootstrap_cms(self.paths_slot2)

    def tearDown(self) -> None:
        self._temp_dir_handle.cleanup()

    def _run_cli(self, site_slot_key: str, *cli_args: str) -> tuple[int, dict]:
        stdout_buffer = io.StringIO()
        stderr_buffer = io.StringIO()
        with redirect_stdout(stdout_buffer), redirect_stderr(stderr_buffer):
            exit_code = cms_cli.main(["--root", str(self.root_dir), "--site", site_slot_key, *cli_args])
        raw_stdout_text = stdout_buffer.getvalue().strip()
        parsed_payload = (
            json.loads(raw_stdout_text)
            if raw_stdout_text.startswith("{")
            else {"raw": raw_stdout_text, "stderr": stderr_buffer.getvalue()}
        )
        return exit_code, parsed_payload

    def test_schema_and_security_helpers(self) -> None:
        for config_key_name in ("typography_preset", "font_heading", "font_body", "font_mono"):
            self.assertTrue(is_allowed_site_config_key(config_key_name))
            self.assertTrue(
                any(
                    site_config_row["sys_key"] == config_key_name
                    and site_config_row["sys_value"] == "default"
                    and site_config_row["sys_group"] == "theme"
                    for site_config_row in default_site_config_rows()
                )
            )
        self.assertEqual(sanitize_typography_preset("default"), "default")
        self.assertEqual(sanitize_typography_preset("MODERN_BLOG"), "modern_blog")
        self.assertEqual(sanitize_typography_preset("unknown_preset"), "default")
        self.assertEqual(normalize_typography_preset(None), "default")
        self.assertEqual(normalize_font_choice("lora", kind="sans"), "Lora")
        self.assertEqual(normalize_font_choice("invalid_font", kind="sans"), "default")
        self.assertEqual(normalize_font_choice("fira code", kind="mono"), "Fira Code")
        self.assertEqual(build_typography_preset_css("default"), "")
        self.assertIn("--measure-prose: 65ch;", build_typography_preset_css("modern_blog"))

    def test_css_composition_no_import_and_link_tag_generation(self) -> None:
        theme_styles_dir = PROJECT_ROOT_DIR / "resources" / "themes" / "default" / "styles"
        default_css_text = compose_theme_css(theme_styles_dir, theme_name="dark", typography_preset="default")
        default_light_css = compose_theme_css(theme_styles_dir, theme_name="light", typography_preset="default")
        modern_css_text = compose_theme_css(
            theme_styles_dir,
            theme_name="dark",
            typography_preset="modern_blog",
            font_heading="Lora",
            font_body="Inter",
            font_mono="Fira Code",
        )

        self.assertNotIn("Typography Preset: modern_blog", default_css_text)
        self.assertIn("/* Dark-theme exported site & body/post emphasis: headers are white; ONLY labels get #DE2626 */", default_css_text)
        self.assertNotIn(".becss-prose strong,", default_css_text)
        self.assertIn(".becss-prose label,", default_css_text)
        self.assertIn("/* Light-theme exported site & body/post emphasis: ONLY bold, labels, and links in #DE2626; headers are black */", default_light_css)
        self.assertIn(".becss-prose strong,", default_light_css)
        self.assertIn(".becss-prose__body a:not(.becss-project-link-pill)", default_light_css)

        # No render-blocking @import emitted by compose_theme_css for modern_blog / custom fonts
        self.assertNotIn("@import url('https://fonts.googleapis.com/css2?family=Lora", modern_css_text)
        self.assertIn("Typography Preset: modern_blog", modern_css_text)
        self.assertIn("--measure-prose: 65ch;", modern_css_text)
        self.assertIn("font-optical-sizing: auto;", modern_css_text)
        self.assertIn("font-variant-numeric: tabular-nums;", modern_css_text)
        self.assertIn("--leading-prose: 1.70;", modern_css_text)
        self.assertIn("--font-heading: 'Lora'", modern_css_text)
        self.assertIn("--font-mono: 'Fira Code'", modern_css_text)

        # Conditional <link> tag builder
        self.assertEqual(build_font_link_tags("default", "default", "default", "default"), "")
        self.assertEqual(build_font_link_tags("default", "system", "system", "system"), "")
        link_tags_html = build_font_link_tags("modern_blog", "Lora", "Inter", "Fira Code")
        self.assertIn('rel="preconnect" href="https://fonts.googleapis.com"', link_tags_html)
        self.assertIn('rel="preconnect" href="https://fonts.gstatic.com" crossorigin', link_tags_html)
        self.assertIn("family=Lora:", link_tags_html)
        self.assertIn("family=Fira+Code:", link_tags_html)

    def test_cli_theme_typography_and_partial_fonts_per_slot(self) -> None:
        exit_code, status_initial_payload = self._run_cli("internal1", "status")
        self.assertEqual(exit_code, 0)
        self.assertEqual(status_initial_payload["typography_preset"], "default")
        self.assertEqual(status_initial_payload["font_heading"], "default")

        exit_code, set_preset_payload = self._run_cli("internal1", "theme", "typography", "modern_blog")
        self.assertEqual(exit_code, 0)
        self.assertEqual(set_preset_payload["typography_preset"], "modern_blog")

        exit_code, set_fonts_payload = self._run_cli(
            "internal1", "theme", "fonts", "--heading", "Lora", "--body", "Inter", "--mono", "Fira Code"
        )
        self.assertEqual(exit_code, 0)
        self.assertEqual(set_fonts_payload["font_heading"], "Lora")
        self.assertEqual(set_fonts_payload["font_body"], "Inter")
        self.assertEqual(set_fonts_payload["font_mono"], "Fira Code")

        # Partial update must preserve untouched saved fonts
        exit_code, partial_fonts_payload = self._run_cli("internal1", "theme", "fonts", "--body", "DM Sans")
        self.assertEqual(exit_code, 0)
        self.assertEqual(partial_fonts_payload["font_heading"], "Lora")
        self.assertEqual(partial_fonts_payload["font_body"], "DM Sans")
        self.assertEqual(partial_fonts_payload["font_mono"], "Fira Code")

        # Slot isolation
        exit_code, status_slot2_payload = self._run_cli("internal2", "status")
        self.assertEqual(exit_code, 0)
        self.assertEqual(status_slot2_payload["typography_preset"], "default")
        self.assertEqual(status_slot2_payload["font_heading"], "default")
        self.assertEqual(status_slot2_payload["font_body"], "default")
        self.assertEqual(status_slot2_payload["font_mono"], "default")

    def test_system_fonts_build_zero_external_links_and_custom_build_injects_links(self) -> None:
        crud_slot1 = EntityCRUDService(self.paths_slot1)
        crud_slot1.set_site_configs(
            {"typography_preset": "default", "font_heading": "system", "font_body": "system", "font_mono": "system"},
            group="theme",
        )
        StaticSiteBuilder(self.paths_slot1).build(clean=True, prune_unused_assets=False)
        system_home_html = (self.paths_slot1.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("fonts.googleapis.com", system_home_html)
        self.assertNotIn("fonts.gstatic.com", system_home_html)

        crud_slot2 = EntityCRUDService(self.paths_slot2)
        crud_slot2.set_site_configs(
            {"typography_preset": "modern_blog", "font_heading": "Lora", "font_body": "Inter", "font_mono": "Fira Code"},
            group="theme",
        )
        StaticSiteBuilder(self.paths_slot2).build(clean=True, prune_unused_assets=False)
        custom_home_html = (self.paths_slot2.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn('rel="preconnect" href="https://fonts.googleapis.com"', custom_home_html)
        self.assertIn('rel="preconnect" href="https://fonts.gstatic.com" crossorigin', custom_home_html)
        self.assertIn("https://fonts.googleapis.com/css2?", custom_home_html)
        self.assertIn("family=Lora:", custom_home_html)

    def test_build_config_post_typography_and_fonts_with_preview_strip(self) -> None:
        flask_test_app = create_app(self.paths_slot1)
        flask_test_app.config["TESTING"] = True
        flask_test_client = flask_test_app.test_client()

        page_response = flask_test_client.get("/build-config?tab=theme")
        self.assertEqual(page_response.status_code, 200)
        page_html_text = page_response.get_data(as_text=True)
        self.assertIn('name="typography_preset"', page_html_text)
        self.assertIn('name="font_heading"', page_html_text)
        self.assertIn('name="font_body"', page_html_text)
        self.assertIn('name="font_mono"', page_html_text)
        self.assertIn("Active Slot Font Preview", page_html_text)

        csrf_match = regex_mod.search(r'name="_csrf_token"\s+value="([^"]+)"', page_html_text)
        self.assertIsNotNone(csrf_match)
        csrf_token_value = csrf_match.group(1)

        post_preset_response = flask_test_client.post(
            "/build-config/typography-preset",
            data={"typography_preset": "modern_blog", "_csrf_token": csrf_token_value},
            follow_redirects=False,
        )
        self.assertEqual(post_preset_response.status_code, 302)

        post_fonts_response = flask_test_client.post(
            "/build-config/fonts",
            data={
                "font_heading": "Space Grotesk",
                "font_body": "DM Sans",
                "font_mono": "JetBrains Mono",
                "_csrf_token": csrf_token_value,
            },
            follow_redirects=False,
        )
        self.assertEqual(post_fonts_response.status_code, 302)

        slot1_config_map = EntityCRUDService(self.paths_slot1).get_site_config_map()
        self.assertEqual(slot1_config_map.get("typography_preset"), "modern_blog")
        self.assertEqual(slot1_config_map.get("font_heading"), "Space Grotesk")
        self.assertEqual(slot1_config_map.get("font_body"), "DM Sans")
        self.assertEqual(slot1_config_map.get("font_mono"), "JetBrains Mono")

        slot2_config_map = EntityCRUDService(self.paths_slot2).get_site_config_map()
        self.assertEqual(slot2_config_map.get("font_heading"), "default")

        refreshed_html = flask_test_client.get("/build-config?tab=theme").get_data(as_text=True)
        self.assertIn("Heading: Space Grotesk", refreshed_html)
        self.assertIn("Body: DM Sans", refreshed_html)
        self.assertIn("Code: JetBrains Mono", refreshed_html)


if __name__ == "__main__":
    unittest.main()

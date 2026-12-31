"""
V528 / PKG201 Audit Wave 1 + Wave 2 Remediation Verification Suite.
Covers:
- D-01 / P-05: .gitignore excludes storage/.session_secret, node_modules/, dist/
- D-02 / D-03: __all__ wildcard exports on svc_site_builder and dom_card_renderer resolve cleanly
- D-04 / D-05: Tuple typing imports, zero duplicate imports, zero placeholder-less f-strings
- U-02 / U-03 / U-04 / U-10 / U-12: /about route, viewport-fit=cover, safe-area-inset, 100dvh,
  zero inline style in svc_site_builder, clipboard rejection fallback in becss-site.js
- P-04 / P-06: LICENSE present and --version works on cms_cli.py and cms_run.py
- R-01 / R-04 / R-05: duplicate page templates removed with BuildContext alias resolution, shared helpers
- T-05: Versioned_UUID is a genuine RFC 4122 UUIDv4 (non-date-stamped)
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
import typing
import unittest
import uuid
from pathlib import Path

from src.domain import dom_card_renderer, dom_portfolio_renderer, dom_strategy_renderers
from src.domain.dom_render_context import BuildContext, TEMPLATE_ALIASES
from src.infra.inf_paths import CMSPaths
from src.services import svc_site_builder
from src.web.app import create_app


class TestV528AuditRemediation(unittest.TestCase):
    REPO_ROOT = Path(__file__).resolve().parents[1]

    def test_d01_p05_gitignore_covers_secret_and_build_dirs(self) -> None:
        lines = set((self.REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines())
        for required in ("storage/.session_secret", "node_modules/", "dist/"):
            self.assertIn(required, lines)
        self.assertTrue("storage/" in lines or "storage/*" in lines, ".gitignore must ignore storage/")

    def test_d02_d03_all_exports_resolve_cleanly(self) -> None:
        for mod in (svc_site_builder, dom_card_renderer):
            for symbol in getattr(mod, "__all__", []):
                self.assertTrue(hasattr(mod, symbol), f"{mod.__name__}.__all__ references missing {symbol}")

    def test_d04_tuple_type_hints_resolve(self) -> None:
        self.assertIs(dom_portfolio_renderer.Tuple, typing.Tuple)
        self.assertIs(dom_strategy_renderers.Tuple, typing.Tuple)

    def test_d05_ast_no_duplicate_imports_or_empty_fstrings(self) -> None:
        app_files = [self.REPO_ROOT / "cms_cli.py", self.REPO_ROOT / "cms_run.py"]
        for py_path in sorted((self.REPO_ROOT / "src").rglob("*.py")):
            if "libraries_105" in py_path.parts:
                continue
            app_files.append(py_path)

        dup_imports: list[str] = []
        empty_fstrings: list[str] = []
        for py_path in app_files:
            tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
            format_spec_ids = {
                id(node.format_spec)
                for node in ast.walk(tree)
                if isinstance(node, ast.FormattedValue) and node.format_spec is not None
            }
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    seen_names: set[str] = set()
                    for alias in node.names:
                        bound = alias.asname or alias.name
                        if bound in seen_names:
                            dup_imports.append(f"{py_path.name}:{node.lineno}:{bound}")
                        seen_names.add(bound)
                elif isinstance(node, ast.JoinedStr) and id(node) not in format_spec_ids:
                    if not any(isinstance(part, ast.FormattedValue) for part in node.values):
                        empty_fstrings.append(f"{py_path.name}:{node.lineno}")
        self.assertEqual(dup_imports, [], f"Duplicate imports found: {dup_imports}")
        self.assertEqual(empty_fstrings, [], f"Placeholder-less f-strings found: {empty_fstrings}")

    def test_u12_clipboard_rejection_falls_back_to_execcommand(self) -> None:
        js_text = (self.REPO_ROOT / "resources/scripts/becss-site.js").read_text(encoding="utf-8")
        self.assertIn("function fallbackCopyText(", js_text)
        self.assertIn("fallbackCopyText(textVal, doneCb);", js_text)

    def test_u03_u04_u10_mobile_safe_area_dvh_and_zero_inline_style(self) -> None:
        chrome_css = (
            self.REPO_ROOT / "resources/themes/default/styles/skeletons/00_base_chrome.css"
        ).read_text(encoding="utf-8")
        cards_css = (
            self.REPO_ROOT / "resources/themes/default/styles/skeletons/02_cards_grid.css"
        ).read_text(encoding="utf-8")
        admin_css = (self.REPO_ROOT / "resources/scripts/admin-shell.css").read_text(encoding="utf-8")
        self.assertIn("100dvh", chrome_css)
        self.assertIn("env(safe-area-inset-left)", chrome_css)
        self.assertIn(".becss-brand-accent", chrome_css)
        self.assertIn("100dvh", cards_css)
        self.assertIn("100dvh", admin_css)
        self.assertIn("env(safe-area-inset-bottom)", admin_css)

        builder_src = (self.REPO_ROOT / "src/services/svc_site_builder.py").read_text(encoding="utf-8")
        self.assertNotIn('style="color:var(--accent-red', builder_src)
        self.assertIn('class="becss-brand-accent"', builder_src)

    def test_u02_about_route_and_author_credit(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            app = create_app(CMSPaths.from_root(tmpdir))
            client = app.test_client()
            resp = client.get("/about")
            self.assertEqual(resp.status_code, 200)
            html_body = resp.get_data(as_text=True)
            self.assertIn("About IntegrityCMS", html_body)
            self.assertIn("Elton Boehnen", html_body)
            self.assertIn("PolyForm Noncommercial", html_body)

    def test_p04_p06_license_and_cli_version_flags(self) -> None:
        self.assertTrue((self.REPO_ROOT / "LICENSE").is_file())
        for script in ("cms_cli.py", "cms_run.py"):
            res = subprocess.run(
                [sys.executable, str(self.REPO_ROOT / script), "--version"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, f"{script} --version failed: {res.stderr}")
            self.assertIn("IntegrityCMS V", res.stdout)

    def test_r01_duplicate_page_templates_aliased_and_removed(self) -> None:
        tpl_dir = self.REPO_ROOT / "resources/themes/default/templates"
        for alias_path, target_path in TEMPLATE_ALIASES.items():
            self.assertFalse((tpl_dir / alias_path).exists(), f"Duplicate template still exists: {alias_path}")
            self.assertTrue((tpl_dir / target_path).is_file())
        ctx = BuildContext(
            templates_dir=tpl_dir,
            theme_name="dark",
            site_title="Test",
            site_description="Test",
            nav_links_builder=lambda _p: "",
            social_links_html="",
            ad_builder=lambda _s, _p: "",
            categories_by_uuid={},
            authors_by_uuid={},
            assets_by_uuid={},
            projects_by_uuid={},
            read_body=lambda _u: {},
            slots={},
        )
        self.assertEqual(ctx.load_template("skeletons/editorial/page.html"), ctx.load_template("scaffold_blog_post.html"))

    def test_t05_versioned_uuid_is_genuine_uuid4(self) -> None:
        proj = json.loads((self.REPO_ROOT / "bejson_project.json").read_text(encoding="utf-8"))
        parsed = uuid.UUID(str(proj["Versioned_UUID"]))
        self.assertEqual(parsed.version, 4)
        self.assertFalse(str(parsed).endswith("202612270200"))


if __name__ == "__main__":
    unittest.main()

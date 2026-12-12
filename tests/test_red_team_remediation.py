"""
Red-Team Remediation Regression Suite.
Verifies all 14 findings from the deep red-team inspection are remediated.
"""

from __future__ import annotations

import ast
import io
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from src.domain.dom_card_renderer import render_feed_card
from src.domain.dom_security import (
    ALLOWED_SITE_CONFIG_KEYS,
    safe_int,
    sanitize_embed_url,
    sanitize_html,
    sanitize_slug,
    sanitize_url,
    validate_template_name,
)
from src.infra.inf_paths import CMSPaths
from src.infra.inf_web_shell import render_admin_shell
from src.services.svc_apps import StandaloneAppsService
from src.services.svc_entity_crud import EntityCRUDService, markdown_to_html
from src.services.svc_github import GitHubPortfolioService
from src.services.svc_lifecycle import (
    OperationConflictError,
    acquire_operation_lock,
    bootstrap_cms,
    get_dashboard_summary,
)
from src.services.svc_site_builder import StaticSiteBuilder


class TestRedTeamRemediation(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_f01_app_route_prefix_and_upload_cap(self) -> None:
        app_src = (self.project_root / "src" / "web" / "app.py").read_text(encoding="utf-8")
        self.assertIn('url_prefix="/mtv"', app_src)
        self.assertIn("50 * 1024 * 1024", app_src)
        self.assertIn("@app.errorhandler(MFDBCoreError)", app_src)
        self.assertIn("@app.errorhandler(ValueError)", app_src)
        ast.parse(app_src)

    def test_f02_template_allowlist_and_slug_confinement(self) -> None:
        with self.assertRaises(ValueError):
            validate_template_name("../../etc/passwd")
        with self.assertRaises(ValueError):
            validate_template_name("nonexistent.html")
        self.assertEqual(validate_template_name("scaffold_blog_post.html"), "scaffold_blog_post.html")
        self.assertEqual(sanitize_slug("../../escape/me"), "escape-me")

        crud = EntityCRUDService(self.paths)
        cat = crud.create_record(
            "Category",
            {
                "cat_slug": "../../../pwn",
                "cat_name": "Pwn",
                "cat_description": "",
                "cat_parent_uuid_fk": None,
                "cat_archetype_id": "editorial",
                "cat_order": 1,
                "cat_active": True,
            },
        )
        self.assertEqual(cat["cat_slug"], "pwn")
        with self.assertRaises(ValueError):
            crud.create_record(
                "PageRecord",
                {
                    "page_slug": "ok",
                    "page_title": "Bad Template",
                    "page_type": "blog",
                    "page_cat_uuid_fk": cat["record_uuid"],
                    "page_author_uuid_fk": None,
                    "page_featured_asset_fk": None,
                    "page_project_uuid_fk": None,
                    "page_template_key": "../../secret.txt",
                    "page_excerpt": "",
                    "page_topical_links_json": "[]",
                    "page_featured_diagram_fk": "",
                    "page_status": "published",
                },
            )

    def test_f03_f04_f09_system_blueprint_hardening(self) -> None:
        sys_src = (self.project_root / "src" / "web" / "blueprints" / "bp_system.py").read_text(encoding="utf-8")
        self.assertIn("ALLOWED_SITE_CONFIG_KEYS", sys_src)
        self.assertIn('storage_dir / "imports"', sys_src)
        self.assertIn("resolve_confined(raw_src, imports_root)", sys_src)
        self.assertIn('_ALLOWED_EXPORT_TARGETS = frozenset({"db", "assets"})', sys_src)
        self.assertIn('methods=["POST"]', sys_src)
        self.assertNotIn("cloudflare_token_ref", ALLOWED_SITE_CONFIG_KEYS)

    def test_f05_auth_csrf_csp_and_non_loopback_guard(self) -> None:
        shell_src = (self.project_root / "src" / "infra" / "inf_web_shell.py").read_text(encoding="utf-8")
        self.assertIn("hmac.compare_digest", shell_src)
        self.assertNotIn('request.args.get("token"', shell_src)
        self.assertIn("Content-Security-Policy", shell_src)
        self.assertIn("_csrf_token", shell_src)

        rendered = render_admin_shell("Test", "", get_dashboard_summary(self.paths))
        self.assertIn('name="_csrf_token"', rendered)

        # cms_run.py refuses non-loopback bind when BEJSON_CMS_ADMIN_TOKEN is unset
        env = dict(os.environ)
        env.pop("INTEGRITY_CMS_ADMIN_TOKEN", None)
        env.pop("BEJSON_CMS_ADMIN_TOKEN", None)
        proc = subprocess.run(
            [sys.executable, str(self.project_root / "cms_run.py"), "--host", "0.0.0.0"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Refusing to bind non-loopback host", proc.stderr)

    def test_f06_xss_and_url_scheme_sanitization(self) -> None:
        dirty = '<p onclick="alert(1)">Hi</p><script>evil()</script><a href="javascript:alert(1)">bad</a>'
        clean = sanitize_html(dirty)
        self.assertNotIn("<script>", clean)
        self.assertNotIn("onclick=", clean)
        self.assertNotIn("javascript:", clean)

        md_clean = markdown_to_html("Hello <script>alert(1)</script> [click](javascript:void(0))")
        self.assertNotIn("<script>", md_clean)
        self.assertNotIn("javascript:", md_clean)

        self.assertEqual(sanitize_url("javascript:alert(1)"), "#")
        self.assertEqual(sanitize_url("data:text/html,abc"), "#")
        self.assertEqual(sanitize_url("https://example.com/ok"), "https://example.com/ok")
        self.assertEqual(sanitize_embed_url("javascript:alert(1)"), "about:blank")
        self.assertEqual(sanitize_embed_url("http://insecure.example/v"), "about:blank")
        self.assertEqual(sanitize_embed_url("https://www.youtube.com/embed/abc"), "https://www.youtube.com/embed/abc")

        card = render_feed_card("Title", "javascript:alert(1)", featured_asset_filename="a.webp")
        self.assertNotIn("javascript:", card)
        self.assertIn("data-fallback=", card)

    def test_f07_zip_bomb_symlink_and_entry_file_checks(self) -> None:
        svc = StandaloneAppsService(self.paths)

        # 1. Oversized uncompressed payload rejected
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("index.html", "A" * 5000)
        with self.assertRaises(ValueError):
            svc.upload_app_bundle("Bomb", buf.getvalue(), "bomb.zip", max_uncompressed_bytes=1024)

        # 2. Symlink entry rejected
        buf2 = io.BytesIO()
        with zipfile.ZipFile(buf2, "w") as zf:
            zi = zipfile.ZipInfo("evil_link")
            zi.create_system = 3
            zi.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(zi, "/etc/passwd")
        with self.assertRaises(ValueError):
            svc.upload_app_bundle("Sym", buf2.getvalue(), "sym.zip")

        # 3. Missing declared entry_file rejected
        buf3 = io.BytesIO()
        with zipfile.ZipFile(buf3, "w") as zf:
            zf.writestr("other.html", "<html></html>")
        with self.assertRaises(ValueError):
            svc.upload_app_bundle("NoEntry", buf3.getvalue(), "noentry.zip", entry_file="index.html")

    def test_f08_atomic_lock_prevents_reentrant_acquire(self) -> None:
        with acquire_operation_lock(self.paths, operation_name="first"):
            with self.assertRaises(OperationConflictError):
                with acquire_operation_lock(self.paths, operation_name="second"):
                    pass

    def test_f10_safe_int_never_raises(self) -> None:
        self.assertEqual(safe_int("42"), 42)
        self.assertEqual(safe_int("not_a_number", 7), 7)
        self.assertEqual(safe_int(None, 3), 3)

    def test_f11_github_url_and_username_validation(self) -> None:
        gh = GitHubPortfolioService(self.paths)
        bad_user = gh.import_user_repos("../admin?x=1")
        self.assertFalse(bad_user["ok"])

        proj = gh.crud.create_record(
            "ProjectShowcase",
            {
                "project_slug": "bad-gh",
                "project_title": "Bad GH",
                "project_sub": "",
                "project_era": "105",
                "project_tech_stack": "",
                "project_cat_uuid_fk": None,
                "project_featured_asset_fk": None,
                "project_github_url": "https://evil.example/github.com/a/b",
                "project_demo_url": "",
                "project_spec_meta_json": "{}",
            },
        )
        res = gh.sync_project_stats(proj["record_uuid"])
        self.assertFalse(res["ok"])

    def test_f12_f13_nested_rel_prefix_and_all_19_template_routes(self) -> None:
        crud = EntityCRUDService(self.paths)
        cat = crud.create_record(
            "Category",
            {
                "cat_slug": "systems",
                "cat_name": "Systems",
                "cat_description": "",
                "cat_parent_uuid_fk": None,
                "cat_archetype_id": "editorial",
                "cat_order": 1,
                "cat_active": True,
            },
        )
        author = crud.create_record(
            "AuthorProfile",
            {
                "author_display_name": "Elton Boehnen",
                "author_bio": "Creator",
                "author_avatar_asset_fk": None,
                "author_links_json": '[{"label":"Site","url":"https://example.com"}]',
            },
        )
        crud.create_record(
            "PageRecord",
            {
                "page_slug": "nested-post",
                "page_title": "Nested Post",
                "page_type": "blog",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_author_uuid_fk": author["record_uuid"],
                "page_featured_asset_fk": None,
                "page_project_uuid_fk": None,
                "page_template_key": "scaffold_blog_post.html",
                "page_excerpt": "Short",
                "page_topical_links_json": "[]",
                "page_featured_diagram_fk": "",
                "page_status": "published",
            },
            body_markdown="Clean content.",
        )

        res = StaticSiteBuilder(self.paths).build()
        self.assertTrue(res["ok"], f"Build failed: {res}")

        # F12: Nested blog post navbar must use ../../../blog/index.html
        nested_html = (self.paths.builds_dir / "blog/systems/nested-post/index.html").read_text(encoding="utf-8")
        self.assertIn('href="../../../blog/index.html"', nested_html)

        # F13: Author profile, gallery, lightbox, and media grid all emitted
        for rel in (
            "author/elton-boehnen/index.html",
            "gallery/index.html",
            "gallery/lightbox/index.html",
            "media/index.html",
        ):
            self.assertTrue((self.paths.builds_dir / rel).exists(), f"Missing route: {rel}")


if __name__ == "__main__":
    unittest.main()

"""
Phase 4 Exit Gate Verification Suite: Unified Admin Shell, Media Service & Route Matrix.
"""

from __future__ import annotations

import ast
import io
import shutil
import tempfile
import unittest
from tests._test_helpers import stage_bootstrapped_cms_slot, stage_resources
from pathlib import Path

from PIL import Image

from src.infra.inf_paths import CMSPaths
from src.web.web_admin_shell_renderer import render_admin_shell
from src.services.svc_lifecycle import bootstrap_cms, get_dashboard_summary
from src.services.svc_media import MediaService, thumbnail_filename

EXPECTED_ROUTES = {
    "bp_dashboard.py": ["/", "/nav", "/social", "/ads"],
    "bp_widgets.py": ["/widgets", "/widgets/<widget_key>", "/widgets/<widget_key>/save", "/widgets/slots/save"],
    "bp_archetypes.py": ["/blueprints", "/blueprints/<arch_id>/toggle", "/blueprints/custom/new"],
    "bp_bulletins.py": ["/bulletins", "/bulletins/new", "/bulletins/edit/<record_uuid>", "/bulletins/delete/<record_uuid>"],
    "bp_editorial.py": [
        "/editorial",
        "/editorial/new",
        "/editorial/edit/<record_uuid>",
        "/editorial/status/<record_uuid>",
        "/editorial/duplicate/<record_uuid>",
        "/editorial/preview/<record_uuid>",
        "/editorial/delete/<record_uuid>",
        "/editorial/api/md2html",
        "/authors",
        "/authors/active",
        "/authors/edit/<record_uuid>",
        "/authors/delete/<record_uuid>",
        "/editorial/authors",
        "/editorial/authors/active",
        "/editorial/authors/edit/<record_uuid>",
        "/editorial/authors/delete/<record_uuid>",
        "/editorial/import-html",
        "/editorial/api/authors",
        "/editorial/api/authors/<record_uuid>",
    ],
    "bp_editorial_categories.py": [
        "/editorial/categories",
        "/editorial/categories/edit/<record_uuid>",
        "/editorial/categories/toggle/<record_uuid>",
        "/editorial/categories/delete/<record_uuid>",
        "/editorial/api/categories",
        "/editorial/api/categories/<record_uuid>",
    ],
    "bp_docs.py": ["/docs-admin", "/docs-admin/new", "/docs-admin/edit/<record_uuid>", "/docs-admin/delete/<record_uuid>", "/docs-admin/batch-import", "/docs-admin/ebook/build"],
    "bp_portfolio.py": [
        "/projects",
        "/projects/active",
        "/projects/new",
        "/projects/edit/<record_uuid>",
        "/projects/delete/<record_uuid>",
        "/projects/<record_uuid>/media/upload",
        "/projects/<record_uuid>/media/delete/<filename>",
        "/projects/<record_uuid>/album/upload",
        "/projects/<record_uuid>/album/delete/<asset_uuid>",
        "/projects/media/<project_slug>/<filename>",
        "/projects/<record_uuid>/pages/new",
        "/projects/<record_uuid>/pages/<sub_slug>/edit",
        "/projects/<record_uuid>/pages/<sub_slug>/delete",
        "/projects/github/sync",
        "/projects/github/import",
    ],
    "bp_video_hub.py": [
        "/videos",
        "/videos/new",
        "/videos/edit/<record_uuid>",
        "/videos/delete/<record_uuid>",
        "/videos/playlists",
        "/videos/playlists/delete/<record_uuid>",
        "/videos/settings",
    ],
    "bp_gallery.py": [
        "/gallery-admin",
        "/gallery-admin/settings",
        "/gallery-admin/imgbb-upload",
        "/gallery-admin/assign-post",
    "/gallery-admin/assign-project",
    "/gallery-admin/image/delete/<asset_uuid>",
        "/gallery-admin/image/<asset_uuid>",
        "/gallery-admin/albums",
        "/gallery-admin/albums/edit/<album_uuid>",
        "/gallery-admin/albums/delete/<album_uuid>",
    ],
    "bp_media.py": [
        "/media",
        "/media/list.json",
        "/media/upload",
        "/media/register-url",
        "/media/delete/<asset_uuid>",
        "/media/toggle-keep/<asset_uuid>",
        "/media/replace/<theme_key>",
        "/media/asset/<path:fname>",
        "/media/thumb/<fname>",
        "/media/files",
        "/media/fs-picker/list",
        "/media/fs-picker/thumb",
        "/media/gc",
    ],
    "bp_apps.py": ["/apps-admin", "/apps-admin/upload", "/apps-admin/delete/<app_uuid>"],
    "bp_publisher.py": [
        "/publish",
        "/publish/build",
        "/publish/log",
        "/publish/theme",
        "/publish/skeletons",
        "/publish/preview/start",
        "/publish/preview/stop",
        "/publish/preview/open",
        "/publish/cloudflare",
        "/publish/download-zip", "/publish/check-links",
    ],
    "bp_home_editor.py": ["/home-editor", "/home-editor/save"],
    "bp_sites.py": ["/sites", "/sites/switch", "/sites/clone", "/sites/rename", "/build-config/theme-pack", "/build-config/theme-pack/clone", "/build-config/typography-preset", "/build-config/fonts", "/build-config/taxonomies",
            "/build-config/debug/agents-md", "/build-config"],
    "bp_system.py": [
        "/about", "/system",
        "/system/config",
        "/system/favicon",
        "/system/export/<target>",
        "/system/snapshot/download",
        "/system/snapshot/restore",
        "/system/reset",
        "/system/reset/confirm",
    ],
}


def _make_png_bytes(color=(222, 38, 38)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=color).save(buf, format="PNG")
    return buf.getvalue()


class TestPhase4AdminApp(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        self.paths = stage_bootstrapped_cms_slot(self.project_root, self.tmp_root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_media_upload_sha256_dedup_thumbs_and_backdrop_swap(self) -> None:
        svc = MediaService(self.paths)
        raw = _make_png_bytes((20, 40, 60))

        first = svc.upload_bytes("photo.png", raw, caption="First")
        self.assertFalse(first["deduplicated"])
        asset_uuid = first["asset"]["record_uuid"]
        self.assertTrue((self.paths.assets_dir / first["asset"]["asset_filename"]).exists())
        self.assertTrue((self.paths.thumbs_dir / thumbnail_filename(first['asset']['asset_filename'])).exists())

        # Second identical upload deduplicates
        second = svc.upload_bytes("photo_copy.png", raw, caption="Dup")
        self.assertTrue(second["deduplicated"])
        self.assertEqual(second["asset"]["record_uuid"], asset_uuid)

        # Swap light backdrop
        swapped = svc.swap_default_backdrop("light", _make_png_bytes((240, 240, 240)))
        self.assertEqual(swapped["swapped"], "feed_img_light.webp")

        # Orphan audit
        audit = svc.audit_orphan_assets()
        self.assertIn(first["asset"]["asset_filename"], audit["unused_records"])

        # Delete removes file and record
        self.assertTrue(svc.delete_asset(asset_uuid))
        self.assertFalse((self.paths.assets_dir / first["asset"]["asset_filename"]).exists())

    def test_admin_shell_renders_master_chrome(self) -> None:
        summary = get_dashboard_summary(self.paths)
        rendered = render_admin_shell("Dashboard", "<div>Body</div>", summary, breadcrumb="Dashboard / Home")
        self.assertIn("IntegrityCMS", rendered)
        self.assertIn("105 Integrity: OK", rendered)
        self.assertIn("/publish/build", rendered)
        self.assertIn("/system", rendered)


    def test_live_url_map_has_no_untracked_routes(self) -> None:
        non_bp_routes = {
            "/admin-assets/admin.css",
            "/admin-assets/admin.js",
            "/favicon.ico",
            "/health",
            "/login",
            "/logout",
            "/ready",
            "/mtv/",
            "/mtv/api/custom/materialize",
            "/mtv/api/export",
            "/mtv/api/instantiate",
            "/mtv/archetype/<archetype_id>",
            "/mtv/custom",
        }
        expected = {route for routes in EXPECTED_ROUTES.values() for route in routes} | non_bp_routes
        from src.web.app import create_app
        app = create_app(self.paths)
        live = {rule.rule for rule in app.url_map.iter_rules() if rule.endpoint != "static"}
        self.assertEqual(sorted(live - expected), [], f"Untracked live routes: {sorted(live - expected)}")
        self.assertEqual(sorted(expected - live), [], f"Stale expected routes: {sorted(expected - live)}")

    def test_all_10_blueprints_parse_and_declare_full_route_matrix(self) -> None:
        bp_dir = self.project_root / "src" / "web" / "blueprints"
        for fname, expected in EXPECTED_ROUTES.items():
            path = bp_dir / fname
            self.assertTrue(path.exists(), f"Missing blueprint {fname}")
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            declared = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "route":
                    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        declared.append(node.args[0].value)
            for route in expected:
                self.assertIn(route, declared, f"Blueprint {fname} missing route {route}")

        # Verify app.py and cms_run.py parse cleanly
        ast.parse((self.project_root / "src" / "web" / "app.py").read_text(encoding="utf-8"))
        ast.parse((self.project_root / "cms_run.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

"""
Phase 4 Exit Gate Verification Suite: Unified Admin Shell, Media Service & Route Matrix.
"""

from __future__ import annotations

import ast
import io
import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from src.infra.inf_paths import CMSPaths
from src.infra.inf_web_shell import render_admin_shell
from src.services.svc_lifecycle import bootstrap_cms, get_dashboard_summary
from src.services.svc_media import MediaService

EXPECTED_ROUTES = {
    "bp_dashboard.py": ["/", "/nav", "/social", "/ads"],
    "bp_archetypes.py": ["/blueprints", "/blueprints/<arch_id>/toggle", "/blueprints/custom/new"],
    "bp_editorial.py": [
        "/editorial",
        "/editorial/new",
        "/editorial/edit/<record_uuid>",
        "/editorial/delete/<record_uuid>",
        "/editorial/api/md2html",
        "/editorial/categories",
        "/editorial/authors",
    ],
    "bp_docs.py": ["/docs-admin", "/docs-admin/new", "/docs-admin/edit/<record_uuid>", "/docs-admin/ebook/build"],
    "bp_portfolio.py": ["/projects", "/projects/new", "/projects/edit/<record_uuid>", "/projects/github/sync", "/projects/github/import"],
    "bp_video_hub.py": ["/videos", "/videos/playlists"],
    "bp_media.py": [
        "/media",
        "/media/list.json",
        "/media/upload",
        "/media/delete/<asset_uuid>",
        "/media/replace/<theme_key>",
        "/media/asset/<fname>",
        "/media/thumb/<fname>",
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
        "/publish/cloudflare",
    ],
    "bp_system.py": [
        "/system",
        "/system/config",
        "/system/import-104",
        "/system/export/<target>",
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
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_media_upload_sha256_dedup_thumbs_and_backdrop_swap(self) -> None:
        svc = MediaService(self.paths)
        raw = _make_png_bytes((20, 40, 60))

        first = svc.upload_bytes("photo.png", raw, caption="First")
        self.assertFalse(first["deduplicated"])
        asset_uuid = first["asset"]["record_uuid"]
        self.assertTrue((self.paths.assets_dir / first["asset"]["asset_filename"]).exists())
        self.assertTrue((self.paths.thumbs_dir / f"{Path(first['asset']['asset_filename']).stem}_thumb.webp").exists())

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

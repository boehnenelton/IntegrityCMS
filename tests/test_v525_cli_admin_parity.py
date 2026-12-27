# Domains: [global, python, data_bejson, branding, libraries_105]
"""
V525 / PKG193 Administrative CLI Parity Test Suite.
Verifies all 3 priority tiers of headless CLI commands against Tier 4 services
with zero Flask dependency, including destructive --confirm guards.
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cms_cli  # noqa: E402
from src.infra.inf_paths import CMSPaths  # noqa: E402
from src.services.svc_lifecycle import bootstrap_cms  # noqa: E402
from src.services.svc_site_registry import SiteRegistryService  # noqa: E402


class TestV525CliAdminParity(unittest.TestCase):
    """End-to-end headless CLI parity tests across all administrative domains."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root_dir = Path(self._tmp.name) / "icms_root"
        self.root_dir.mkdir(parents=True, exist_ok=True)
        (self.root_dir / "resources").symlink_to(ROOT / "resources", target_is_directory=True)
        base_paths = CMSPaths.from_root(self.root_dir)
        registry = SiteRegistryService(base_paths)
        registry.bootstrap_registry()
        self.paths = registry.resolve_slot_paths("internal1")
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run_cli(self, *cli_args: str) -> tuple[int, dict]:
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
            code = cms_cli.main(["--root", str(self.root_dir), "--site", "internal1", *cli_args])
        raw_out = stdout_buf.getvalue().strip()
        payload = json.loads(raw_out) if raw_out.startswith("{") else {"raw": raw_out, "stderr": stderr_buf.getvalue()}
        return code, payload

    def test_ops_status_config_taxonomies_sites_theme_and_export(self) -> None:
        code, status = self._run_cli("status")
        self.assertEqual(code, 0)
        self.assertTrue(status["ok"])
        self.assertEqual(status["slot_key"], "internal1")

        code, cfg_set = self._run_cli("config", "set", "site_title", "CLI Parity Site")
        self.assertEqual(code, 0)
        self.assertEqual(cfg_set["value"], "CLI Parity Site")

        code, cfg_get = self._run_cli("config", "get", "site_title")
        self.assertEqual(code, 0)
        self.assertEqual(cfg_get["value"], "CLI Parity Site")

        code, cfg_list = self._run_cli("config", "list")
        self.assertEqual(code, 0)
        self.assertEqual(cfg_list["config"]["site_title"], "CLI Parity Site")

        code, tax_list = self._run_cli("taxonomies", "list")
        self.assertEqual(code, 0)
        self.assertGreaterEqual(tax_list["count"], 1)

        first_arch = tax_list["taxonomies"][0]["arch_id"]
        code, tax_off = self._run_cli("taxonomies", "toggle", first_arch, "--disable")
        self.assertEqual(code, 0)
        self.assertFalse(tax_off["taxonomy"]["arch_enabled"])

        code, tax_on = self._run_cli("taxonomies", "toggle", first_arch, "--enable")
        self.assertEqual(code, 0)
        self.assertTrue(tax_on["taxonomy"]["arch_enabled"])

        code, theme_mode = self._run_cli("theme", "mode", "light")
        self.assertEqual(code, 0)
        self.assertEqual(theme_mode["active_theme"], "light")

        code, theme_use = self._run_cli("theme", "use", "default")
        self.assertEqual(code, 0)
        self.assertEqual(theme_use["theme_pack"], "default")

        code, renamed = self._run_cli("sites", "rename", "internal1", "Primary Ops Slot")
        self.assertEqual(code, 0)
        self.assertEqual(renamed["slot"]["slot_label"], "Primary Ops Slot")

        code, switched = self._run_cli("sites", "switch", "internal1")
        self.assertEqual(code, 0)
        self.assertEqual(switched["active_slot"], "internal1")

        code, build_res = self._run_cli("build")
        self.assertEqual(code, 0)
        self.assertTrue(build_res["ok"])

        code, log_res = self._run_cli("build-log", "--tail", "10")
        self.assertEqual(code, 0)
        self.assertTrue(log_res["ok"])

        export_path = Path(self._tmp.name) / "site_export.zip"
        code, zip_res = self._run_cli("export-zip", str(export_path))
        self.assertEqual(code, 0)
        self.assertTrue(export_path.is_file())
        self.assertGreater(zip_res["files_packed"], 0)

    def test_snapshot_export_and_restore_confirm_guard(self) -> None:
        snap_path = Path(self._tmp.name) / "slot_backup.105a.bejson"
        code, exp = self._run_cli("snapshot", "export", str(snap_path))
        self.assertEqual(code, 0)
        self.assertTrue(snap_path.is_file())
        self.assertGreater(exp["files_packed"], 0)

        code_guard, guard_payload = self._run_cli("snapshot", "restore", str(snap_path))
        self.assertEqual(code_guard, 2)
        self.assertFalse(guard_payload["ok"])

        code_ok, res_payload = self._run_cli("snapshot", "restore", str(snap_path), "--confirm")
        self.assertEqual(code_ok, 0)
        self.assertTrue(res_payload["ok"])

    def test_categories_authors_bulletins_and_pages_extended(self) -> None:
        code, cat = self._run_cli("categories", "create", "--name", "Engineering", "--description", "Core eng")
        self.assertEqual(code, 0)
        cat_uuid = cat["category"]["record_uuid"]

        code, cat_upd = self._run_cli("categories", "update", cat_uuid, "--description", "Updated eng")
        self.assertEqual(code, 0)
        self.assertEqual(cat_upd["category"]["cat_description"], "Updated eng")

        code, cat_tog = self._run_cli("categories", "toggle", cat_uuid)
        self.assertEqual(code, 0)
        self.assertFalse(cat_tog["category"]["cat_active"])

        code, author = self._run_cli("authors", "create", "--name", "Ada Lovelace", "--bio", "First programmer")
        self.assertEqual(code, 0)
        author_uuid = author["author"]["record_uuid"]

        code, page = self._run_cli(
            "pages",
            "create",
            "--title",
            "CLI Bound Page",
            "--type",
            "blog",
            "--status",
            "published",
            "--category",
            cat_uuid,
            "--author",
            author_uuid,
            "--body",
            "# Hello CLI",
        )
        self.assertEqual(code, 0)
        self.assertEqual(page["page"]["page_cat_uuid_fk"], cat_uuid)
        self.assertEqual(page["page"]["page_author_uuid_fk"], author_uuid)

        code, dup = self._run_cli("pages", "duplicate", page["page"]["record_uuid"])
        self.assertEqual(code, 0)
        self.assertEqual(dup["page"]["page_status"], "draft")
        self.assertIn("(Copy)", dup["page"]["page_title"])

        sample_html = Path(self._tmp.name) / "imported_post.html"
        sample_html.write_text("<html><head><title>Imported HTML</title></head><body><p>Body text</p></body></html>", encoding="utf-8")
        code, imp = self._run_cli("pages", "import-html", str(sample_html), "--type", "article")
        self.assertEqual(code, 0)
        self.assertEqual(imp["imported_count"], 1)

        code, bul = self._run_cli("bulletins", "create", "--title", "Release Note", "--body", "V525 CLI parity live.")
        self.assertEqual(code, 0)
        bul_uuid = bul["bulletin"]["record_uuid"]
        code, bul_upd = self._run_cli("bulletins", "update", bul_uuid, "--status", "draft")
        self.assertEqual(code, 0)
        self.assertEqual(bul_upd["bulletin"]["bulletin_status"], "draft")
        code_del_guard, _ = self._run_cli("bulletins", "delete", bul_uuid)
        self.assertEqual(code_del_guard, 2)
        code_del, _ = self._run_cli("bulletins", "delete", bul_uuid, "--confirm")
        self.assertEqual(code_del, 0)

    def test_docs_confirm_guard_update_ebook_and_projects_subpages(self) -> None:
        code, lnk = self._run_cli("docs", "link", "https://example.org/spec", "--title", "Spec One")
        self.assertEqual(code, 0)
        doc_uuid = lnk["document"]["record_uuid"]

        code, upd = self._run_cli("docs", "update", doc_uuid, "--summary", "Updated summary", "--order", "5")
        self.assertEqual(code, 0)
        self.assertEqual(upd["document"]["doc_summary"], "Updated summary")

        code, ebook = self._run_cli("docs", "ebook-build")
        self.assertEqual(code, 0)
        self.assertTrue(ebook["ok"])

        code_guard, _ = self._run_cli("docs", "delete", doc_uuid)
        self.assertEqual(code_guard, 2)
        code_ok, _ = self._run_cli("docs", "delete", doc_uuid, "--confirm")
        self.assertEqual(code_ok, 0)

        code, proj = self._run_cli("projects", "create", "--title", "Parity Engine", "--slug", "parity-engine")
        self.assertEqual(code, 0)
        proj_uuid = proj["project"]["record_uuid"]

        code, sub = self._run_cli(
            "projects",
            "subpages-upsert",
            proj_uuid,
            "--title",
            "Install Guide",
            "--sub-slug",
            "install",
            "--body",
            "Run pip install.",
        )
        self.assertEqual(code, 0)
        self.assertEqual(sub["subpage"]["slug"], "install")

        code, sub_list = self._run_cli("projects", "subpages-list", proj_uuid)
        self.assertEqual(code, 0)
        self.assertEqual(sub_list["count"], 1)

    def test_media_videos_gallery_chrome_widgets_and_apps(self) -> None:
        code, ext_media = self._run_cli("media", "register-url", "https://example.org/pic.png", "--title", "External Pic")
        self.assertEqual(code, 0)
        asset_uuid = ext_media["asset"]["record_uuid"]

        code, keep = self._run_cli("media", "toggle-keep", asset_uuid)
        self.assertEqual(code, 0)
        self.assertIn("asset_keep_unused", keep["asset"]["updated"])

        code, vid = self._run_cli(
            "videos",
            "create",
            "--title",
            "Demo Video",
            "--url",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "--platform",
            "youtube",
        )
        self.assertEqual(code, 0)
        vid_uuid = vid["video"]["record_uuid"]
        code, vid_set = self._run_cli("videos", "settings", "--feed-enabled", "on", "--hero-mode", "latest")
        self.assertEqual(code, 0)
        self.assertTrue(vid_set["settings"]["video_feed_public"])
        code, _ = self._run_cli("videos", "delete", vid_uuid, "--confirm")
        self.assertEqual(code, 0)

        code, gal_set = self._run_cli("gallery", "settings", "--feed-enabled", "on")
        self.assertEqual(code, 0)
        self.assertTrue(gal_set["settings"]["gallery_feed_public"])

        code, nav_add = self._run_cli("nav", "add", "--label", "Docs", "--url", "/docs/", "--zone", "header")
        self.assertEqual(code, 0)
        code, _ = self._run_cli("nav", "delete", nav_add["nav"]["record_uuid"], "--confirm")
        self.assertEqual(code, 0)

        code, soc_add = self._run_cli("social", "add", "--platform", "GitHub", "--url", "https://github.com/example")
        self.assertEqual(code, 0)
        code, _ = self._run_cli("social", "delete", soc_add["social"]["record_uuid"], "--confirm")
        self.assertEqual(code, 0)

        code, ad_add = self._run_cli("ads", "add", "--label", "Sponsor", "--url", "https://example.org")
        self.assertEqual(code, 0)
        code, _ = self._run_cli("ads", "delete", ad_add["ad"]["record_uuid"], "--confirm")
        self.assertEqual(code, 0)

        code, wid_list = self._run_cli("widgets", "list")
        self.assertEqual(code, 0)
        self.assertIn("widgets", wid_list)

        app_zip = Path(self._tmp.name) / "demo_app.zip"
        with zipfile.ZipFile(app_zip, "w") as archive:
            archive.writestr("index.html", "<!doctype html><html><body>Demo App</body></html>")
        code, app_up = self._run_cli("apps", "upload", str(app_zip), "--title", "CLI Demo App")
        self.assertEqual(code, 0)
        app_uuid = app_up["app"]["record_uuid"]
        code, app_list = self._run_cli("apps", "list")
        self.assertEqual(code, 0)
        self.assertGreaterEqual(app_list["count"], 1)
        code, _ = self._run_cli("apps", "delete", app_uuid, "--confirm")
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()

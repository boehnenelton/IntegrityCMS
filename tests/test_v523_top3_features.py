"""
V523 Feature Regression Suite:
- #1 Theme Pack Cloner & Scaffold Generator (svc_themes, /build-config/theme-pack/clone, cms_cli.py theme)
- #2 Build Diff & Changed-Files Manifest (.build_manifest.json, Stage 8 diff, /publish card)
- #3 Internal Link & Broken-Reference Checker (dom_link_checker, Stage 8 audit, /publish/check-links, cms_cli.py check-links)
"""

from __future__ import annotations

import io
import json
import re
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import cms_cli
from src.domain.dom_link_checker import check_build_internal_links
from src.infra.inf_paths import CMSPaths
from src.services.svc_build_assets import BUILD_MANIFEST_FILENAME, read_build_manifest
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_themes import clone_theme_pack, list_theme_packs_info
from src.web.app import create_app


def _make_isolated_root(repo_root: Path) -> Path:
    tmp_root = Path(tempfile.mkdtemp(prefix="icms_v523_"))
    shutil.copytree(repo_root / "resources", tmp_root / "resources")
    return tmp_root


def _extract_csrf(html_text: str) -> str:
    match = re.search(r'name="_csrf_token"\s+value="([^"]+)"', html_text)
    return match.group(1) if match else ""


class TestV523Top3Features(unittest.TestCase):
    def setUp(self) -> None:
        self.repo_root = Path(__file__).resolve().parents[1]
        self.tmp_root = _make_isolated_root(self.repo_root)
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    # ------------------------------------------------------------------
    # #1: Theme Pack Cloner & Scaffold Generator
    # ------------------------------------------------------------------
    def test_theme_pack_clone_service_and_guards(self) -> None:
        cloned = clone_theme_pack(self.paths, "default", "crimson_v2", activate=True)
        self.assertTrue(cloned["ok"])
        self.assertEqual(cloned["new_pack"], "crimson_v2")
        self.assertGreater(cloned["files_copied"], 5)
        self.assertTrue(cloned["activated"])
        self.assertIn("crimson_v2", self.paths.list_theme_packs())

        cfg_map = EntityCRUDService(self.paths).get_site_config_map()
        self.assertEqual(cfg_map.get("theme_pack"), "crimson_v2")

        packs_info = list_theme_packs_info(self.paths)
        names = [item["name"] for item in packs_info]
        self.assertIn("default", names)
        self.assertIn("crimson_v2", names)

        # Duplicate name rejected
        with self.assertRaises(ValueError):
            clone_theme_pack(self.paths, "default", "crimson_v2")

        # Traversal / invalid names rejected
        for bad_name in ("../escape", "bad/name", "has space", "", ".hidden"):
            with self.assertRaises(ValueError):
                clone_theme_pack(self.paths, "default", bad_name)

    def test_theme_pack_clone_web_and_cli(self) -> None:
        app = create_app(self.paths)
        client = app.test_client()

        page_resp = client.get("/build-config?tab=theme")
        self.assertEqual(page_resp.status_code, 200)
        page_html = page_resp.get_data(as_text=True)
        self.assertIn("/build-config/theme-pack/clone", page_html)
        csrf_token = _extract_csrf(page_html)
        self.assertTrue(csrf_token)

        post_resp = client.post(
            "/build-config/theme-pack/clone",
            data={
                "_csrf_token": csrf_token,
                "source_pack": "default",
                "new_theme_pack": "web_cloned_pack",
                "activate_after_clone": "1",
            },
            follow_redirects=True,
        )
        self.assertEqual(post_resp.status_code, 200)
        self.assertIn("web_cloned_pack", self.paths.list_theme_packs())

        # CLI theme clone & list
        buf = io.StringIO()
        with patch("sys.stdout", buf):
            rc_clone = cms_cli.main(["--root", str(self.tmp_root), "theme", "clone", "default", "cli_pack"])
        self.assertEqual(rc_clone, 0)
        clone_payload = json.loads(buf.getvalue())
        self.assertTrue(clone_payload["ok"])
        self.assertEqual(clone_payload["new_pack"], "cli_pack")

        buf_list = io.StringIO()
        with patch("sys.stdout", buf_list):
            rc_list = cms_cli.main(["--root", str(self.tmp_root), "theme", "list"])
        self.assertEqual(rc_list, 0)
        list_payload = json.loads(buf_list.getvalue())
        self.assertIn("cli_pack", [item["name"] for item in list_payload["themes"]])

    # ------------------------------------------------------------------
    # #2: Build Diff & Changed-Files Manifest
    # ------------------------------------------------------------------
    def test_build_diff_manifest_and_zip_exclusion(self) -> None:
        builder = StaticSiteBuilder(self.paths)
        first_res = builder.build(clean=True)
        self.assertTrue(first_res["ok"])
        first_diff = first_res["build_diff"]
        self.assertTrue(first_diff["is_initial_build"])
        self.assertGreater(first_diff["added_count"], 0)
        self.assertEqual(first_diff["modified_count"], 0)
        self.assertEqual(first_diff["removed_count"], 0)

        manifest = read_build_manifest(self.paths.builds_dir)
        self.assertEqual(manifest.get("build_hash"), first_res["build_hash"])
        self.assertIn("index.html", manifest.get("files", {}))

        # Second build with no changes -> 0 added/modified/removed
        second_res = builder.build(clean=True)
        self.assertTrue(second_res["ok"])
        second_diff = second_res["build_diff"]
        self.assertFalse(second_diff["is_initial_build"])
        self.assertEqual(second_diff["added_count"], 0)
        self.assertEqual(second_diff["modified_count"], 0)
        self.assertEqual(second_diff["removed_count"], 0)
        self.assertEqual(second_diff["unchanged_count"], len(manifest["files"]))

        # Third build after adding a published page -> added > 0
        crud = EntityCRUDService(self.paths)
        crud.create_record(
            "PageRecord",
            {
                "page_title": "Manifest Diff Test Post",
                "page_slug": "manifest-diff-test-post",
                "page_type": "blog",
                "page_status": "published",
                "page_excerpt": "Testing build diff manifest tracking.",
            },
            body_html="<p>Hello manifest diff.</p>",
        )
        third_res = builder.build(clean=True)
        self.assertTrue(third_res["ok"])
        third_diff = third_res["build_diff"]
        self.assertGreater(third_diff["added_count"], 0)
        self.assertTrue(any("manifest-diff-test-post" in path_str for path_str in third_diff["added"]))

        # Verify .build_manifest.json is excluded from /publish/download-zip and shown on /publish
        app = create_app(self.paths)
        client = app.test_client()
        pub_resp = client.get("/publish?tab=audit")
        self.assertEqual(pub_resp.status_code, 200)
        pub_html = pub_resp.get_data(as_text=True)
        self.assertIn("Build Diff &amp; Internal Link Audit", pub_html)
        self.assertIn("manifest-diff-test-post", pub_html)

        zip_resp = client.get("/publish/download-zip")
        self.assertEqual(zip_resp.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(zip_resp.data), "r") as zf:
            self.assertNotIn(BUILD_MANIFEST_FILENAME, zf.namelist())
        zip_resp.close()

    # ------------------------------------------------------------------
    # #3: Internal Link & Broken-Reference Checker
    # ------------------------------------------------------------------
    def test_internal_link_checker_clean_and_broken_detection(self) -> None:
        builder = StaticSiteBuilder(self.paths)
        res = builder.build(clean=True)
        self.assertTrue(res["ok"])
        self.assertEqual(res["link_check"]["broken_count"], 0, res["broken_links"])

        # CLI check-links on clean build -> rc=0
        buf_clean = io.StringIO()
        with patch("sys.stdout", buf_clean):
            rc_clean = cms_cli.main(["--root", str(self.tmp_root), "check-links"])
        self.assertEqual(rc_clean, 0)
        clean_payload = json.loads(buf_clean.getvalue())
        self.assertTrue(clean_payload["ok"])

        # Inject a page with valid + broken internal links into build/
        probe_html = self.paths.builds_dir / "link_probe.html"
        probe_html.write_text(
            '<!doctype html><html><body>'
            '<h1 id="intro">Intro</h1>'
            '<a href="#intro">Valid Anchor</a>'
            '<a href="#missing-sec">Broken Anchor</a>'
            '<a href="does-not-exist/index.html">Missing File</a>'
            '<a href="../../outside.html">Escape Root</a>'
            '<img src="assets/no-such-img.png" alt="Missing Image">'
            '<a href="https://example.com/external">External Ignored</a>'
            '<a href="mailto:test@example.com">Mailto Ignored</a>'
            '</body></html>',
            encoding="utf-8",
        )
        broken_report = check_build_internal_links(self.paths.builds_dir)
        self.assertFalse(broken_report["ok"])
        reasons = {item["target"]: item["reason"] for item in broken_report["broken_links"]}
        self.assertEqual(reasons.get("#missing-sec"), "missing_anchor")
        self.assertEqual(reasons.get("does-not-exist/index.html"), "missing_file")
        self.assertEqual(reasons.get("../../outside.html"), "outside_build_root")
        self.assertEqual(reasons.get("assets/no-such-img.png"), "missing_file")
        self.assertNotIn("https://example.com/external", reasons)
        self.assertNotIn("#intro", reasons)

        # CLI check-links on broken build -> rc=1
        buf_broken = io.StringIO()
        with patch("sys.stdout", buf_broken):
            rc_broken = cms_cli.main(["--root", str(self.tmp_root), "check-links"])
        self.assertEqual(rc_broken, 1)

        # Web endpoint POST /publish/check-links JSON -> 400 when broken
        app = create_app(self.paths)
        client = app.test_client()
        csrf_token = _extract_csrf(client.get("/publish").get_data(as_text=True))
        json_resp = client.post(
            "/publish/check-links",
            data={"_csrf_token": csrf_token},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(json_resp.status_code, 400)
        self.assertGreaterEqual(json_resp.get_json()["broken_count"], 4)


if __name__ == "__main__":
    unittest.main()

"""
Regression suite for Test Coverage & Quality Audit Remediation (TCQ-02, TCQ-03, TCQ-06).
Covers:
- TCQ-02: cms_run.py non-loopback auth refusal gate (rc=2) and tokenized launch path
- TCQ-03: svc_cloudflare.py full branch coverage (blank project, missing build, missing token, missing wrangler, subprocess rc=0/1)
- TCQ-06: End-to-end CSRF-authenticated HTTP POST mutations across all 8 low-coverage Flask blueprints
"""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.infra.inf_paths import CMSPaths
from src.services.svc_cloudflare import deploy_to_cloudflare_pages
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from tests._test_env_guard import scrub_admin_token_env
from src.web.app import create_app


def _extract_csrf(html_text: str) -> str:
    match = re.search(r'name="_csrf_token"\s+value="([^"]+)"', html_text)
    if not match:
        match = re.search(r'value="([^"]+)"\s+name="_csrf_token"', html_text)
    return match.group(1) if match else ""


class TestV445CoverageRemediation(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.repo_root = Path(__file__).resolve().parents[1]
        shutil.copytree(self.repo_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # --- TCQ-02: cms_run.py non-loopback auth gate ---
    def test_cms_run_refuses_non_loopback_without_admin_token(self) -> None:
        clean_env = {
            k: v
            for k, v in os.environ.items()
            if k != "INTEGRITY_CMS_ADMIN_TOKEN"
        }
        proc = subprocess.run(
            [sys.executable, str(self.repo_root / "cms_run.py"), "--host", "0.0.0.0", "--root", str(self.tmp_root)],
            env=clean_env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Refusing to bind non-loopback host", proc.stderr)

    def test_cms_run_allows_non_loopback_when_admin_token_configured(self) -> None:
        import cms_run

        fake_app = MagicMock()
        with patch.dict(os.environ, {"INTEGRITY_CMS_ADMIN_TOKEN": "test-secret-token"}, clear=False), patch(
            "src.web.app.create_app", return_value=fake_app
        ), patch.object(sys, "argv", ["cms_run.py", "--host", "0.0.0.0", "--port", "5099", "--root", str(self.tmp_root)]):
            rc = cms_run.main()
        self.assertEqual(rc, 0)
        fake_app.run.assert_called_once_with(host="0.0.0.0", port=5099, debug=False)

    # --- TCQ-03: svc_cloudflare.py full branch coverage ---
    def test_cloudflare_deploy_validation_and_execution_paths(self) -> None:
        # 1. Blank project name
        r_blank = deploy_to_cloudflare_pages(self.paths, project_name="   ")
        self.assertFalse(r_blank["ok"])
        self.assertIn("required", r_blank["error"].lower())

        # 2. Missing static build
        r_nobuild = deploy_to_cloudflare_pages(self.paths, project_name="demo-site")
        self.assertFalse(r_nobuild["ok"])
        self.assertIn("No static build", r_nobuild["error"])

        # Materialize a real build so downstream checks run
        StaticSiteBuilder(self.paths).build(clean=True, prune_unused_assets=True)

        # 3. Missing token when dry_run=False
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TEST_CF_MISSING_TOKEN", None)
            r_notok = deploy_to_cloudflare_pages(
                self.paths, project_name="demo-site", token_pointer_ref="ENV:TEST_CF_MISSING_TOKEN", dry_run=False
            )
            self.assertFalse(r_notok["ok"])
            self.assertIn("Could not resolve Cloudflare token", r_notok["error"])

        # 4. Missing wrangler CLI (without CLOUDFLARE_ACCOUNT_ID REST fallback)
        with patch.dict(
            os.environ, {"TEST_CF_TOKEN": "cf-live-tok", "CLOUDFLARE_ACCOUNT_ID": ""}, clear=False
        ), patch("shutil.which", return_value=None):
            r_nowrangler = deploy_to_cloudflare_pages(
                self.paths, project_name="demo-site", token_pointer_ref="ENV:TEST_CF_TOKEN", dry_run=False
            )
            self.assertFalse(r_nowrangler["ok"])
            self.assertIn("wrangler CLI not found", r_nowrangler["error"])

        # 5. Live subprocess.run execution (rc=0 and rc=1) with token env injection
        ok_proc = MagicMock(returncode=0, stdout="Deployed!", stderr="")
        with patch.dict(os.environ, {"TEST_CF_TOKEN": "cf-live-tok"}, clear=False), patch(
            "shutil.which", return_value="/usr/bin/wrangler"
        ), patch("subprocess.run", return_value=ok_proc) as mock_run:
            r_ok = deploy_to_cloudflare_pages(
                self.paths, project_name="demo-site", token_pointer_ref="ENV:TEST_CF_TOKEN", dry_run=False
            )
            self.assertTrue(r_ok["ok"])
            self.assertEqual(r_ok["returncode"], 0)
            called_env = mock_run.call_args.kwargs["env"]
            self.assertEqual(called_env["CLOUDFLARE_API_TOKEN"], "cf-live-tok")

        fail_proc = MagicMock(returncode=1, stdout="", stderr="auth error")
        with patch.dict(os.environ, {"TEST_CF_TOKEN": "cf-live-tok"}, clear=False), patch(
            "shutil.which", return_value="/usr/bin/wrangler"
        ), patch("subprocess.run", return_value=fail_proc):
            r_fail = deploy_to_cloudflare_pages(
                self.paths, project_name="demo-site", token_pointer_ref="ENV:TEST_CF_TOKEN", dry_run=False
            )
            self.assertFalse(r_fail["ok"])
            self.assertEqual(r_fail["returncode"], 1)

        # 6. REST API v4 fallback when wrangler is missing and CLOUDFLARE_ACCOUNT_ID is set
        def _fake_cf_api(method: str, api_path: str, bearer_token: str, payload_bytes=None, content_type=None):
            if api_path.endswith("/upload-token"):
                return 200, {"success": True, "result": {"jwt": "mock-jwt"}}
            if api_path == "/pages/assets/check-missing":
                return 200, {"success": True, "result": []}
            if api_path == "/pages/assets/upsert-hashes":
                return 200, {"success": True, "result": True}
            if api_path.endswith("/deployments"):
                return 200, {"success": True, "result": {"id": "dep-123", "url": "https://dep-123.demo-site.pages.dev"}}
            return 200, {"success": True, "result": {"name": "demo-site"}}

        with patch.dict(
            os.environ,
            {"TEST_CF_TOKEN": "cf-live-tok", "CLOUDFLARE_ACCOUNT_ID": "a1b2c3d4e5f60718293a4b5c6d7e8f90"},
            clear=False,
        ), patch("shutil.which", return_value=None), patch(
            "src.services.svc_cloudflare._cf_api_request", side_effect=_fake_cf_api
        ):
            r_rest = deploy_to_cloudflare_pages(
                self.paths, project_name="demo-site", token_pointer_ref="ENV:TEST_CF_TOKEN", dry_run=False
            )
            self.assertTrue(r_rest["ok"])
            self.assertEqual(r_rest["method"], "rest_api_v4")
            self.assertEqual(r_rest["deployment_id"], "dep-123")
            self.assertEqual(r_rest["url"], "https://dep-123.demo-site.pages.dev")

    # --- TCQ-06: End-to-end HTTP POST coverage across all 8 low-coverage blueprints ---
    def test_blueprint_http_mutations_end_to_end(self) -> None:
        app = create_app(self.paths)
        client = app.test_client()
        crud = EntityCRUDService(self.paths)

        # Acquire session CSRF token
        csrf = _extract_csrf(client.get("/").get_data(as_text=True))
        self.assertTrue(csrf)

        # 1. bp_docs: create, edit, and compile e-book
        resp = client.post(
            "/docs-admin/new",
            data={
                "_csrf_token": csrf,
                "doc_title": "HTTP Test Guide",
                "doc_slug": "http-test-guide",
                "doc_toc_order": "1",
                "body_markdown": "# HTTP Guide\\n\\nContent.",
                "spec_version": "1.2.0",
            },
        )
        self.assertEqual(resp.status_code, 302)
        docs = crud.list_records("DocumentRecord")
        self.assertEqual(len(docs), 1)
        doc_uuid = docs[0]["record_uuid"]
        self.assertEqual(client.get(f"/docs-admin/edit/{doc_uuid}").status_code, 200)
        resp_edit = client.post(
            f"/docs-admin/edit/{doc_uuid}",
            data={"_csrf_token": csrf, "doc_title": "HTTP Test Guide Updated", "doc_toc_order": "2", "body_markdown": "Updated"},
        )
        self.assertEqual(resp_edit.status_code, 302)
        resp_ebook = client.post("/docs-admin/ebook/build", data={"_csrf_token": csrf})
        self.assertEqual(resp_ebook.status_code, 200)
        ebook_payload = resp_ebook.get_json()
        self.assertTrue(ebook_payload.get("ok"), ebook_payload)

        # 2. bp_portfolio: create and edit project
        resp_proj = client.post(
            "/projects/new",
            data={
                "_csrf_token": csrf,
                "project_title": "HTTP Project",
                "project_slug": "http-project",
                "project_tech_stack": "Python",
            },
        )
        self.assertEqual(resp_proj.status_code, 302)
        projects = crud.list_records("ProjectShowcase")
        self.assertEqual(len(projects), 1)
        proj_uuid = projects[0]["record_uuid"]
        self.assertEqual(client.get(f"/projects/edit/{proj_uuid}").status_code, 200)
        self.assertEqual(
            client.post(
                f"/projects/edit/{proj_uuid}",
                data={"_csrf_token": csrf, "project_title": "HTTP Project v2", "project_tech_stack": "Python, BEJSON"},
            ).status_code,
            302,
        )

        # 3. bp_apps: upload standalone HTML5 app and delete
        resp_app = client.post(
            "/apps-admin/upload",
            data={
                "_csrf_token": csrf,
                "app_name": "Mini Calc",
                "app_description": "Test app",
                "file": (io.BytesIO(b"<!doctype html><html><body>Calc</body></html>"), "index.html"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(resp_app.status_code, 302)
        apps = crud.list_records("StandaloneApp")
        self.assertEqual(len(apps), 1)
        self.assertEqual(
            client.post(f"/apps-admin/delete/{apps[0]['record_uuid']}", data={"_csrf_token": csrf}).status_code,
            302,
        )
        self.assertEqual(len(crud.list_records("StandaloneApp")), 0)

        # 4. bp_media: upload image and delete
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (16, 16), (222, 38, 38)).save(buf, format="PNG")
        buf.seek(0)
        before_media = len(crud.list_records("MediaAsset"))
        resp_media = client.post(
            "/media/upload",
            data={"_csrf_token": csrf, "caption": "Red square", "file": (buf, "red_square.png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(resp_media.status_code, 302)
        after_assets = crud.list_records("MediaAsset")
        self.assertEqual(len(after_assets), before_media + 1)
        uploaded_uuid = next(a["record_uuid"] for a in after_assets if a.get("asset_original_name") == "red_square.png")
        self.assertEqual(client.post(f"/media/delete/{uploaded_uuid}", data={"_csrf_token": csrf}).status_code, 302)

        # 5. bp_video_hub: create video and playlist
        self.assertEqual(
            client.post(
                "/videos",
                data={
                    "_csrf_token": csrf,
                    "extmedia_title": "Demo Video",
                    "extmedia_url": "https://www.youtube.com/embed/dQw4w9WgXcQ",
                    "extmedia_duration_sec": "125",
                },
            ).status_code,
            302,
        )
        vids = crud.list_records("ExternalMedia")
        self.assertEqual(len(vids), 1)
        self.assertEqual(
            client.post(
                "/videos/playlists",
                data={
                    "_csrf_token": csrf,
                    "playlist_title": "Demo Playlist",
                    "playlist_desc": "Test",
                    "playlist_extmedia_uuids": vids[0]["record_uuid"],
                },
            ).status_code,
            302,
        )
        self.assertEqual(len(crud.list_records("MediaPlaylist")), 1)

        # 6. bp_archetypes: toggle archetype
        self.assertEqual(client.post("/blueprints/portfolio/toggle", data={"_csrf_token": csrf}).status_code, 302)

        # 7. bp_publisher: theme, skeletons, build (JSON), log, cloudflare (400 on missing project)
        self.assertEqual(client.post("/publish/theme", data={"_csrf_token": csrf, "active_theme": "light"}).status_code, 302)
        self.assertEqual(
            client.post("/publish/skeletons", data={"_csrf_token": csrf, "bulletin_title": "Live Notice"}).status_code,
            302,
        )
        build_resp = client.post("/publish/build", data={"_csrf_token": csrf}, headers={"Accept": "application/json"})
        self.assertEqual(build_resp.status_code, 200)
        self.assertTrue(build_resp.get_json()["ok"])
        log_resp = client.get("/publish/log")
        self.assertEqual(log_resp.status_code, 200)
        self.assertGreater(len(log_resp.get_json()["log"]), 0)
        cf_resp = client.post("/publish/cloudflare", data={"_csrf_token": csrf, "cloudflare_project": ""})
        self.assertEqual(cf_resp.status_code, 400)

        # 8. bp_system: config save + reset confirm
        self.assertEqual(
            client.post("/system/config", data={"_csrf_token": csrf, "site_title": "Updated IntegrityCMS"}).status_code,
            302,
        )
        self.assertEqual(crud.get_site_config_map().get("site_title"), "Updated IntegrityCMS")
        rst_resp = client.post("/system/reset/confirm", data={"_csrf_token": csrf, "confirm_reset": "yes"})
        self.assertEqual(rst_resp.status_code, 200)
        self.assertEqual(rst_resp.get_json().get("parity_diffs"), [])


if __name__ == "__main__":
    unittest.main()

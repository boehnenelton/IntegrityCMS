"""
V496 / PKG163 Regression Tests:
Audit #07 Error Handling & Resilience Remediations.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from src.infra.inf_db_105 import DB105Gateway, clear_db_caches
from src.infra.inf_paths import CMSPaths
from src.services.svc_cloudflare import deploy_to_cloudflare_pages
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_github import GitHubPortfolioService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_media import MediaService
from src.services.svc_preview_server import PreviewServerManager
from src.services.svc_projects import ProjectService
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


class _FakeHTTPResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self, _limit: int = -1) -> bytes:
        return self._payload

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        return None


class TestV496ErrorResilienceRemediation(unittest.TestCase):
    """Verify error sanitization, retry/backoff, atomic swap, and failure rollbacks."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.paths = CMSPaths(self.root)
        bootstrap_cms(self.paths)
        repo_resources = Path(__file__).resolve().parents[1] / "resources"
        shutil.copytree(repo_resources, self.root / "resources", dirs_exist_ok=True)

    def tearDown(self) -> None:
        clear_db_caches(self.paths.manifest_path)
        self._tmp.cleanup()

    def test_site_builder_propagates_corrupt_bulletin_error(self) -> None:
        builder = StaticSiteBuilder(self.paths)
        orig_load = builder.db.load_records

        def _failing_load(entity_name: str):
            if entity_name == "BulletinRecord":
                raise RuntimeError("corrupt bulletin table")
            return orig_load(entity_name)

        with mock.patch.object(builder.db, "load_records", side_effect=_failing_load):
            with self.assertRaises(RuntimeError):
                builder.build(clean=False)

    def test_github_api_retries_transient_503_and_sanitizes_errors(self) -> None:
        gh_svc = GitHubPortfolioService(self.paths)
        calls = {"count": 0}

        class _FakeOpener:
            def open(self, _req, timeout: int = 10):
                calls["count"] += 1
                if calls["count"] < 2:
                    raise urllib.error.HTTPError(
                        "https://api.github.com/repos/a/b", 503, "Service Unavailable", {"Retry-After": "0"}, None
                    )
                return _FakeHTTPResponse(b'{"stargazers_count": 7}')

        with mock.patch("urllib.request.build_opener", return_value=_FakeOpener()), mock.patch(
            "src.services.svc_github.time.sleep"
        ):
            payload = gh_svc._api_get("https://api.github.com/repos/a/b")
        self.assertEqual(calls["count"], 2)
        self.assertEqual(payload["stargazers_count"], 7)

        # Verify caller-facing error is sanitized and never exposes raw socket/path text
        def _boom(_url: str):
            raise OSError("[Errno 101] /internal/secret/socket")

        res = gh_svc.import_user_repos("octocat", fetcher=_boom)
        self.assertFalse(res["ok"])
        self.assertIn("GitHub API request failed", res["error"])
        self.assertNotIn("/internal/secret/socket", res["error"])

    def test_system_snapshot_routes_do_not_leak_oserror_paths(self) -> None:
        app = create_app(self.paths)
        client = app.test_client()
        page = client.get("/system").get_data(as_text=True)
        match = re.search(r'name="_csrf_token"\s+value="([^"]+)"', page)
        self.assertIsNotNone(match)
        csrf_tok = match.group(1)

        with mock.patch(
            "src.web.blueprints.bp_system.create_slot_snapshot_chunked_105",
            side_effect=OSError("/secret/disk/path denied"),
        ):
            resp = client.post(
                "/system/snapshot/download",
                data={"_csrf_token": csrf_tok, "format": "bejson"},
                follow_redirects=True,
            )
        body = resp.get_data(as_text=True)
        self.assertIn("storage error", body.lower())
        self.assertNotIn("/secret/disk/path", body)

        with mock.patch(
            "src.web.blueprints.bp_system.restore_slot_snapshot",
            side_effect=OSError("/secret/restore/path denied"),
        ):
            resp_restore = client.post(
                "/system/snapshot/restore",
                data={
                    "_csrf_token": csrf_tok,
                    "confirm_restore": "yes",
                    "confirm_slot_key": self.paths.site_key,
                    "snapshot_file": (io.BytesIO(b"{}"), "snap.105a.bejson"),
                },
                content_type="multipart/form-data",
                follow_redirects=True,
            )
        restore_body = resp_restore.get_data(as_text=True)
        self.assertIn("storage error", restore_body.lower())
        self.assertNotIn("/secret/restore/path", restore_body)

    def test_ebook_compile_preserves_existing_output_on_failure(self) -> None:
        crud = EntityCRUDService(self.paths)
        crud.create_record(
            "DocumentRecord",
            {"doc_slug": "guide-one", "doc_title": "Guide One", "doc_status": "published"},
            body_markdown="Chapter text",
        )
        self.paths.ebook_compiled_dir.mkdir(parents=True, exist_ok=True)
        sentinel = self.paths.ebook_compiled_dir / "index.html"
        sentinel.write_text("<html>previous ebook</html>", encoding="utf-8")

        app = create_app(self.paths)
        client = app.test_client()
        page = client.get("/docs-admin").get_data(as_text=True)
        match = re.search(r'name="_csrf_token"\s+value="([^"]+)"', page)
        self.assertIsNotNone(match)
        csrf_tok = match.group(1)

        with mock.patch(
            "src.web.blueprints.bp_docs.orchestrate_ebook_compilation",
            side_effect=RuntimeError("ebook boom"),
        ):
            resp = client.post("/docs-admin/ebook/build", data={"_csrf_token": csrf_tok})
        self.assertEqual(resp.status_code, 500)
        self.assertTrue(sentinel.is_file())
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "<html>previous ebook</html>")
        stale_stages = list(self.paths.ebook_compiled_dir.parent.glob(".ebook_stage_*"))
        self.assertEqual(stale_stages, [])

    def test_project_media_upload_rolls_back_file_when_db_update_fails(self) -> None:
        proj_svc = ProjectService(self.paths)
        created = proj_svc.crud.create_record(
            "ProjectShowcase",
            {"project_slug": "demo-proj", "project_title": "Demo Proj"},
        )
        proj_uuid = created["record_uuid"]
        media_dir = self.paths.project_media_dir("demo-proj")

        with mock.patch.object(proj_svc.crud, "update_record", side_effect=RuntimeError("db fail")):
            with self.assertRaises(RuntimeError):
                proj_svc.upload_project_media(
                    proj_uuid,
                    "project_readme_file",
                    "README.md",
                    b"# Demo\n",
                )
        self.assertFalse((media_dir / "readme.md").exists())
        self.assertEqual(list(media_dir.glob("*.part")), [])

    def test_media_upload_cleans_part_file_on_replace_failure(self) -> None:
        media_svc = MediaService(self.paths)
        with mock.patch("src.infra.inf_paths.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                media_svc.upload_bytes("sample.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n", domain="content")
        content_dir = self.paths.assets_dir / "content"
        part_files = list(content_dir.glob("*.part")) if content_dir.exists() else []
        self.assertEqual(part_files, [])

    def test_preview_and_cloudflare_sanitize_os_errors(self) -> None:
        mgr = PreviewServerManager(self.paths, port=0)
        with mock.patch("src.services.svc_preview_server._ReusableTCPServer", side_effect=OSError("raw /bind/err")):
            start_res = mgr.start(port=8123)
        self.assertFalse(start_res["ok"])
        self.assertNotIn("/bind/err", str(start_res["error"]))

        self.paths.builds_dir.mkdir(parents=True, exist_ok=True)
        (self.paths.builds_dir / "index.html").write_text("<html>ok</html>", encoding="utf-8")
        with mock.patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": "test-token"}), mock.patch(
            "shutil.which", return_value="/usr/bin/wrangler"
        ), mock.patch(
            "subprocess.run", side_effect=PermissionError("raw /usr/bin/wrangler denied")
        ):
            cf_res = deploy_to_cloudflare_pages(self.paths, "demo-site", dry_run=False)
        self.assertFalse(cf_res["ok"])
        self.assertEqual(cf_res["error"], "Failed to execute wrangler CLI.")

    def test_db_mtime_sig_records_sentinel_on_stat_oserror(self) -> None:
        db = DB105Gateway(self.paths)
        orig_stat = Path.stat

        def _flaky_stat(self_path: Path, *args, **kwargs):
            if self_path.name.endswith(".105.bejson"):
                raise OSError("stat denied")
            return orig_stat(self_path, *args, **kwargs)

        with mock.patch.object(Path, "stat", _flaky_stat):
            sig = db._site_master_mtime_sig()
        sentinels = [entry for entry in sig if entry[1] == -1 and entry[2] == -1]
        self.assertTrue(len(sentinels) > 0)


if __name__ == "__main__":
    unittest.main()

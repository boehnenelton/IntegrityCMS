# Domains: [global, python, security, tests]
"""V501 Server-Side Root-Whitelisted File Picker Tests (B-09 / R-17)."""

from __future__ import annotations

import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from src.infra.inf_paths import CMSPaths
from src.services.svc_projects import ProjectService
from src.web.app import create_app


def _make_png_bytes(color: tuple[int, int, int] = (222, 38, 38)) -> bytes:
    """Create a small valid PNG byte buffer."""
    img = Image.new("RGB", (32, 32), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _extract_csrf(html_text: str) -> str:
    """Extract the hidden _csrf_token value from an admin HTML page."""
    match = re.search(r'name="_csrf_token"\s+value="([^"]+)"', html_text)
    if not match:
        raise AssertionError("CSRF token not found in HTML response")
    return match.group(1)


class TestV501ServerFilePicker(unittest.TestCase):
    """Verify server-side file picker replaces native file inputs and enforces confinement."""

    def test_zero_native_file_inputs_across_all_admin_upload_pages(self) -> None:
        """All 6 admin upload blueprints render data-file-picker widgets with zero <input type='file'>."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = CMSPaths.from_root(tmp_dir)
            app = create_app(paths)
            client = app.test_client()
            proj = ProjectService(paths).create_project(title="Mobile Picker Test", slug="mobile-picker")

            upload_pages = [
                "/media",
                "/editorial/new",
                "/editorial/import-html",
                "/docs-admin/new",
                "/docs-admin/batch-import",
                "/apps-admin",
                "/system?tab=favicon",
                "/system?tab=snapshots",
                f"/projects?project_uuid={proj['record_uuid']}&tab=media",
            ]
            for route in upload_pages:
                resp = client.get(route)
                self.assertEqual(resp.status_code, 200, f"Failed GET {route}")
                body = resp.get_data(as_text=True)
                self.assertNotIn('type="file"', body, f"Native <input type='file'> still present on {route}")
                self.assertNotIn("type='file'", body, f"Native <input type='file'> still present on {route}")
                self.assertIn('data-file-picker="1"', body, f"Server file picker missing on {route}")

    def test_fs_picker_list_and_thumb_enforce_whitelist_denylist_and_symlinks(self) -> None:
        """Listing and thumbnails respect whitelisted roots and block traversal, dotfiles, secrets, and symlinks."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            allowed_dir = tmp_root / "phone_downloads"
            allowed_dir.mkdir()
            (allowed_dir / "photo.png").write_bytes(_make_png_bytes())
            (allowed_dir / "guide.md").write_text("# Hello Guide", encoding="utf-8")
            (allowed_dir / ".env").write_text("SECRET=1", encoding="utf-8")
            (allowed_dir / "private.key").write_text("KEYDATA", encoding="utf-8")
            (allowed_dir / ".ssh").mkdir()
            (allowed_dir / ".ssh" / "id_rsa").write_text("SSHKEY", encoding="utf-8")
            (allowed_dir / "storage").mkdir()
            (allowed_dir / "storage" / "leak.txt").write_text("STORAGE", encoding="utf-8")

            outside_secret = tmp_root / "outside.txt"
            outside_secret.write_text("OUTSIDE_SECRET", encoding="utf-8")
            os.symlink(outside_secret, allowed_dir / "sym_leak.png")

            cms_root = tmp_root / "cms"
            paths = CMSPaths.from_root(cms_root)
            with patch.dict(os.environ, {"INTEGRITY_CMS_PICKER_ROOTS": str(allowed_dir)}):
                app = create_app(paths)
                client = app.test_client()

                resp = client.get("/media/fs-picker/list?root=root_1")
                self.assertEqual(resp.status_code, 200)
                data = resp.get_json()
                self.assertTrue(data["ok"])
                file_names = [item["name"] for item in data["files"]]
                dir_names = [item["name"] for item in data["dirs"]]
                self.assertEqual(file_names, ["guide.md", "photo.png"])
                self.assertEqual(dir_names, [])

                # Extension filter returns only images
                img_resp = client.get("/media/fs-picker/list?root=root_1&accept=.png,.jpg")
                self.assertEqual([item["name"] for item in img_resp.get_json()["files"]], ["photo.png"])

                # Traversal and denied directories return 400
                self.assertEqual(client.get("/media/fs-picker/list?root=root_1&path=..").status_code, 400)
                self.assertEqual(client.get("/media/fs-picker/list?root=root_1&path=.ssh").status_code, 400)
                self.assertEqual(client.get("/media/fs-picker/list?root=root_1&path=storage").status_code, 400)

                # Thumbnail endpoint serves WebP for image and rejects symlink/non-image
                thumb_resp = client.get("/media/fs-picker/thumb?token=root_1::photo.png")
                self.assertEqual(thumb_resp.status_code, 200)
                self.assertEqual(thumb_resp.mimetype, "image/webp")
                self.assertIn("sandbox", thumb_resp.headers.get("Content-Security-Policy", ""))
                self.assertEqual(client.get("/media/fs-picker/thumb?token=root_1::sym_leak.png").status_code, 404)
                self.assertEqual(client.get("/media/fs-picker/thumb?token=root_1::guide.md").status_code, 404)

    def test_server_picked_imports_work_without_multipart_files(self) -> None:
        """Media, favicon, project media, batch HTML, and batch Docs accept *_picked tokens directly."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            allowed_dir = tmp_root / "phone_files"
            allowed_dir.mkdir()
            (allowed_dir / "hero.png").write_bytes(_make_png_bytes((10, 120, 200)))
            (allowed_dir / "fav.png").write_bytes(_make_png_bytes((222, 38, 38)))
            (allowed_dir / "page_one.html").write_text("<html><title>Alpha</title><body><p>One</p></body></html>", encoding="utf-8")
            (allowed_dir / "page_two.html").write_text("<html><title>Beta</title><body><p>Two</p></body></html>", encoding="utf-8")
            (allowed_dir / "spec.md").write_text("# Spec Alpha\n\nBody text.", encoding="utf-8")

            cms_root = tmp_root / "cms"
            paths = CMSPaths.from_root(cms_root)
            with patch.dict(os.environ, {"INTEGRITY_CMS_PICKER_ROOTS": str(allowed_dir)}):
                app = create_app(paths)
                client = app.test_client()
                csrf = _extract_csrf(client.get("/media").get_data(as_text=True))

                # 1. Media Library single import via file_picked
                resp_media = client.post(
                    "/media/upload",
                    data={"_csrf_token": csrf, "file_picked": "root_1::hero.png", "caption": "Phone Hero"},
                    follow_redirects=True,
                )
                self.assertEqual(resp_media.status_code, 200)
                self.assertIn("hero", resp_media.get_data(as_text=True).lower())

                # 2. Site Favicon via file_picked
                resp_fav = client.post(
                    "/system/favicon",
                    data={"_csrf_token": csrf, "file_picked": "root_1::fav.png"},
                    follow_redirects=True,
                )
                self.assertEqual(resp_fav.status_code, 200)
                self.assertIn("Updated site favicon", resp_fav.get_data(as_text=True))

                # 3. Project Media via file_picked
                proj = ProjectService(paths).create_project(title="Picked Proj", slug="picked-proj")
                resp_proj = client.post(
                    f"/projects/{proj['record_uuid']}/media/upload",
                    data={"_csrf_token": csrf, "slot_key": "project_banner", "file_picked": "root_1::hero.png"},
                    follow_redirects=True,
                )
                self.assertEqual(resp_proj.status_code, 200)
                self.assertIn("Uploaded", resp_proj.get_data(as_text=True))

                # 4. Batch HTML import via multi-line html_files_picked
                resp_html = client.post(
                    "/editorial/import-html",
                    data={
                        "_csrf_token": csrf,
                        "html_files_picked": "root_1::page_one.html\nroot_1::page_two.html",
                        "page_type": "page",
                        "page_status": "published",
                    },
                )
                self.assertEqual(resp_html.status_code, 200)
                self.assertIn("Imported 2 HTML page(s)", resp_html.get_data(as_text=True))

                # 5. Batch Docs import via doc_files_picked
                resp_docs = client.post(
                    "/docs-admin/batch-import",
                    data={"_csrf_token": csrf, "doc_files_picked": "root_1::spec.md", "doc_status": "published"},
                )
                self.assertEqual(resp_docs.status_code, 200)
                self.assertIn("1 imported", resp_docs.get_data(as_text=True))

    def test_builtin_server_file_browser_page_and_zero_browser_fs_api(self) -> None:
        """Built-in /media/files page works server-side and codebase uses zero browser File System API."""
        repo_root = Path(__file__).resolve().parent.parent
        forbidden_apis = ("showOpenFilePicker", "showDirectoryPicker", "showSaveFilePicker", "webkitdirectory")
        for js_file in (repo_root / "resources" / "scripts").glob("*.js"):
            js_src = js_file.read_text(encoding="utf-8")
            for api_name in forbidden_apis:
                self.assertNotIn(api_name, js_src, f"Forbidden browser File System API {api_name} found in {js_file.name}")

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            allowed_dir = tmp_root / "phone_pics"
            (allowed_dir / "album").mkdir(parents=True)
            (allowed_dir / "album" / "shot.png").write_bytes(_make_png_bytes((30, 200, 90)))
            cms_root = tmp_root / "cms"
            paths = CMSPaths.from_root(cms_root)
            with patch.dict(os.environ, {"INTEGRITY_CMS_PICKER_ROOTS": str(allowed_dir)}):
                app = create_app(paths)
                client = app.test_client()
                resp_root = client.get("/media/files?root=root_1")
                self.assertEqual(resp_root.status_code, 200)
                body_root = resp_root.get_data(as_text=True)
                self.assertIn("Built-In Server File Browser", body_root)
                self.assertIn("album", body_root)
                self.assertNotIn('type="file"', body_root)

                resp_sub = client.get("/media/files?root=root_1&path=album")
                self.assertEqual(resp_sub.status_code, 200)
                body_sub = resp_sub.get_data(as_text=True)
                self.assertIn("shot.png", body_sub)
                self.assertIn("Import to Media", body_sub)


    def test_v503_red_team_remediation_roots_fifo_loop_bomb_and_bounds(self) -> None:
        """FP-01..FP-05: block system roots & secrets, reject FIFOs, prevent /media/files 302 loops, catch bombs, bound query params."""
        from src.services import svc_file_picker

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            allowed_dir = tmp_root / "safe_media"
            allowed_dir.mkdir()
            (allowed_dir / "ok.png").write_bytes(_make_png_bytes((50, 150, 220)))
            (allowed_dir / "credentials.json").write_text('{"k":"v"}', encoding="utf-8")
            (allowed_dir / "app.sqlite").write_text("SQLITE", encoding="utf-8")
            (allowed_dir / "bejson_project.json").write_text("{}", encoding="utf-8")

            # FP-02: Create a FIFO named pipe inside allowed_dir
            fifo_path = allowed_dir / "hang_pipe.png"
            os.mkfifo(fifo_path)

            cms_root = tmp_root / "cms"
            paths = CMSPaths.from_root(cms_root)

            # FP-01: Default roots must never include raw home, android_shared, or project root
            with patch.dict(os.environ, {"INTEGRITY_CMS_PICKER_ROOTS": ""}):
                default_ids = {entry["id"] for entry in svc_file_picker.get_allowed_picker_roots(paths)}
                self.assertNotIn("home", default_ids)
                self.assertNotIn("android_shared", default_ids)
                self.assertNotIn("project", default_ids)

            # FP-01: System roots in INTEGRITY_CMS_PICKER_ROOTS are stripped
            env_mix = os.pathsep.join(["/", "/etc", "/proc", str(allowed_dir)])
            with patch.dict(os.environ, {"INTEGRITY_CMS_PICKER_ROOTS": env_mix}):
                roots = svc_file_picker.get_allowed_picker_roots(paths)
                self.assertEqual(len(roots), 1)
                self.assertEqual(roots[0]["path"], allowed_dir.resolve())

                app = create_app(paths)
                client = app.test_client()

                # Sensitive files and FIFO are hidden from listing
                list_resp = client.get(f"/media/fs-picker/list?root={roots[0]['id']}")
                self.assertEqual(list_resp.status_code, 200)
                list_data = list_resp.get_json()
                self.assertEqual([item["name"] for item in list_data["files"]], ["ok.png"])
                self.assertFalse(list_data["truncated"])

                # FP-02: FIFO cannot be read or thumbnailed and does not hang
                with self.assertRaises(ValueError):
                    svc_file_picker.resolve_picker_token(paths, f"{roots[0]['id']}::hang_pipe.png")
                self.assertEqual(
                    client.get(f"/media/fs-picker/thumb?token={roots[0]['id']}::hang_pipe.png").status_code,
                    404,
                )

                # FP-04: Thumbnail header enforces no-store and catches DecompressionBombError cleanly
                ok_thumb = client.get(f"/media/fs-picker/thumb?token={roots[0]['id']}::ok.png")
                self.assertEqual(ok_thumb.status_code, 200)
                self.assertEqual(ok_thumb.headers.get("Cache-Control"), "no-store")

                (allowed_dir / "bomb.png").write_bytes(_make_png_bytes((200, 10, 10)))
                with patch.object(svc_file_picker.Image, "open", side_effect=Image.DecompressionBombError("bomb")):
                    bomb_resp = client.get(f"/media/fs-picker/thumb?token={roots[0]['id']}::bomb.png")
                    self.assertEqual(bomb_resp.status_code, 404)

                # FP-03: OSError from scandir does not leak raw server path
                with patch.object(svc_file_picker.os, "scandir", side_effect=PermissionError(13, "Denied", str(allowed_dir))):
                    err_resp = client.get(f"/media/fs-picker/list?root={roots[0]['id']}")
                    self.assertEqual(err_resp.status_code, 400)
                    self.assertNotIn(str(allowed_dir), err_resp.get_json()["error"])

                # FP-05: Overlong query parameters return 400
                self.assertEqual(client.get(f"/media/fs-picker/list?accept={'.png,' * 80}").status_code, 400)
                self.assertEqual(client.get(f"/media/fs-picker/list?q={'a' * 200}").status_code, 400)
                self.assertEqual(client.get(f"/media/fs-picker/list?path={'a/' * 300}").status_code, 400)

            # FP-03: /media/files with zero valid roots renders inline error (200) with no 302 loop
            with patch.dict(os.environ, {"INTEGRITY_CMS_PICKER_ROOTS": "/nonexistent_picker_dir_v503"}):
                app_empty = create_app(paths)
                client_empty = app_empty.test_client()
                resp_empty = client_empty.get("/media/files", follow_redirects=False)
                self.assertEqual(resp_empty.status_code, 200)
                self.assertIn("No whitelisted picker roots", resp_empty.get_data(as_text=True))

if __name__ == "__main__":
    unittest.main()

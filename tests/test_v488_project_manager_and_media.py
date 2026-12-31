"""
V488 / PKG155 Tests: Project Manager Combo-Box Workspace, Isolated Per-Project Media Subdirs
(outside global Media Library), and All Optional Project Bindings.
"""

from __future__ import annotations

import io
import shutil
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from src.domain.dom_projects import parse_project_meta
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_projects import ProjectService
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


def _make_tiny_png() -> bytes:
    """Build a valid 1x1 RGB PNG in memory without external fixtures."""
    sig = b"\x89PNG\r\n\x1a\n"

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    raw_scanline = b"\x00\xde\x26\x26"
    idat = zlib.compress(raw_scanline)
    return sig + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _get_csrf(client) -> str:
    client.get("/projects")
    with client.session_transaction() as sess:
        return sess.get("_cms_csrf_token", "")


class TestV488ProjectManagerAndMedia(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.root / "resources")
        self.paths = CMSPaths.from_root(self.root)
        bootstrap_cms(self.paths)
        self.crud = EntityCRUDService(self.paths)
        self.svc = ProjectService(self.paths)
        self.app = create_app(self.paths)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.png_bytes = _make_tiny_png()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_combo_box_manager_bindings_and_inline_subpages(self) -> None:
        doc_rec = self.crud.create_record(
            "DocumentRecord",
            {
                "doc_title": "Core Engine Spec",
                "doc_slug": "core-engine-spec",
                "doc_format": "markdown",
                "doc_status": "published",
            },
        )
        token = _get_csrf(self.client)

        resp_new = self.client.post(
            "/projects/new",
            data={
                "_csrf_token": token,
                "project_title": "BEJSON Engine",
                "project_slug": "bejson-engine",
                "project_sub": "Zero-dependency local engine",
                "project_era": "105",
                "project_tech_stack": "Python, BEJSON",
                "project_link": "https://example.com/bejson",
                "project_page_link": "/projects/bejson-engine/index.html",
                "project_repo": "https://github.com/boehnenelton/bejson-engine",
                "project_path": "/opt/projects/bejson-engine",
                "project_version": "v5.9.25",
                "project_video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "project_documentation_url": "https://docs.example.com/bejson",
                "project_doc_uuid_fk": doc_rec["record_uuid"],
                "project_readme_md": "# Engine README\n\nFast local-first format.",
                "overview_md": "## Overview\n\nBuilt for integrity.",
            },
            follow_redirects=False,
        )
        self.assertEqual(resp_new.status_code, 302)
        projects = self.crud.list_records("ProjectShowcase")
        self.assertEqual(len(projects), 1)
        proj = projects[0]
        proj_uuid = proj["record_uuid"]

        meta = parse_project_meta(proj["project_spec_meta_json"])
        bindings = meta["bindings"]
        self.assertEqual(bindings["project_link"], "https://example.com/bejson")
        self.assertEqual(bindings["project_page_link"], "/projects/bejson-engine/index.html")
        self.assertEqual(bindings["project_repo"], "https://github.com/boehnenelton/bejson-engine")
        self.assertEqual(proj["project_github_url"], "https://github.com/boehnenelton/bejson-engine")
        self.assertEqual(bindings["project_path"], "/opt/projects/bejson-engine")
        self.assertEqual(bindings["project_version"], "v5.9.25")
        self.assertEqual(
            bindings["project_video_url"],
            "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
        )
        self.assertEqual(bindings["project_documentation_url"], "https://docs.example.com/bejson")
        self.assertEqual(bindings["project_doc_uuid_fk"], doc_rec["record_uuid"])
        self.assertIn("# Engine README", bindings["project_readme_md"])

        # Combo-box load on /projects?project_uuid=<uuid>
        mgr_resp = self.client.get(f"/projects?project_uuid={proj_uuid}")
        self.assertEqual(mgr_resp.status_code, 200)
        mgr_html = mgr_resp.get_data(as_text=True)
        self.assertIn('id="project_manager_select"', mgr_html)
        self.assertIn("Edit Project: BEJSON Engine", mgr_html)
        media_tab_html = self.client.get(f"/projects?project_uuid={proj_uuid}&tab=media").get_data(as_text=True)
        self.assertIn("projects/bejson-engine/media/", media_tab_html)
        sub_tab_html = self.client.get(f"/projects?project_uuid={proj_uuid}&tab=subpages").get_data(as_text=True)
        self.assertIn('id="subpage_manager_select"', sub_tab_html)

        # Add sub-page via inline form and load via sub_slug combo-box
        add_sub = self.client.post(
            f"/projects/{proj_uuid}/pages/new",
            data={
                "_csrf_token": token,
                "sub_title": "Architecture",
                "sub_slug": "architecture",
                "sub_order": "1",
                "sub_body_md": "Layered 6-tier architecture.",
            },
            follow_redirects=False,
        )
        self.assertEqual(add_sub.status_code, 302)
        sub_mgr = self.client.get(f"/projects?project_uuid={proj_uuid}&sub_slug=architecture")
        self.assertEqual(sub_mgr.status_code, 200)
        sub_html = sub_mgr.get_data(as_text=True)
        self.assertIn("Layered 6-tier architecture.", sub_html)
        self.assertIn("Save Sub-Page", sub_html)

    def test_isolated_project_media_subdir_build_rename_and_delete(self) -> None:
        proj = self.svc.create_project(
            title="Isolated Media Proj",
            slug="isolated-proj",
            subtitle="Uses per-project media subdir",
            bindings={
                "project_version": "v2.4.0",
                "project_path": "repos/isolated-proj",
                "project_video_url": "https://youtu.be/dQw4w9WgXcQ",
            },
        )
        proj_uuid = proj["record_uuid"]
        token = _get_csrf(self.client)

        initial_media_count = len(self.crud.list_records("MediaAsset"))

        # Upload all 5 image slots + README file into isolated subdir
        slot_files = [
            ("project_banner", "banner.png", self.png_bytes),
            ("project_icon", "icon.png", self.png_bytes),
            ("project_logo", "logo.png", self.png_bytes),
            ("project_page_header", "header.png", self.png_bytes),
            ("project_sep_image", "sep.png", self.png_bytes),
            ("project_readme_file", "README.md", b"# Uploaded README\n\nStored in project subdir."),
        ]
        for slot_key, fname, content in slot_files:
            up_resp = self.client.post(
                f"/projects/{proj_uuid}/media/upload",
                data={
                    "_csrf_token": token,
                    "slot_key": slot_key,
                    "file": (io.BytesIO(content), fname),
                },
                content_type="multipart/form-data",
                follow_redirects=False,
            )
            self.assertEqual(up_resp.status_code, 302)

        # Must NOT create any global MediaAsset records
        self.assertEqual(len(self.crud.list_records("MediaAsset")), initial_media_count)

        # Files exist inside isolated projects/<slug>/media/
        media_dir = self.paths.project_media_dir("isolated-proj")
        for slot_key, fname, _ in slot_files:
            self.assertTrue((media_dir / f"{slot_key}__{fname}").is_file())

        # Admin serve route works with sandbox security headers
        serve_resp = self.client.get("/projects/media/isolated-proj/project_banner__banner.png")
        self.assertEqual(serve_resp.status_code, 200)
        self.assertEqual(serve_resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(serve_resp.headers.get("Content-Security-Policy"), "sandbox")
        serve_resp.close()

        # Static site build copies isolated media and renders bindings + README + video
        build_res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(build_res["ok"])
        self.assertEqual(build_res.get("violations", []), [])

        build_media_dir = self.paths.builds_dir / "projects" / "isolated-proj" / "media"
        self.assertTrue((build_media_dir / "project_banner__banner.png").is_file())
        self.assertTrue((build_media_dir / "project_page_header__header.png").is_file())
        self.assertTrue((build_media_dir / "project_readme_file__README.md").is_file())

        proj_html = (self.paths.builds_dir / "projects" / "isolated-proj" / "index.html").read_text(encoding="utf-8")
        self.assertIn("../../projects/isolated-proj/media/project_page_header__header.png", proj_html)
        self.assertIn("../../projects/isolated-proj/media/project_icon__icon.png", proj_html)
        self.assertIn("../../projects/isolated-proj/media/project_logo__logo.png", proj_html)
        self.assertIn("../../projects/isolated-proj/media/project_sep_image__sep.png", proj_html)
        self.assertIn("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ", proj_html)
        self.assertIn('data-becss-tab-panel="readme"', proj_html)
        self.assertIn("Uploaded README", proj_html)
        self.assertIn("v2.4.0", proj_html)

        index_html = (self.paths.builds_dir / "projects" / "index.html").read_text(encoding="utf-8")
        self.assertIn("../projects/isolated-proj/media/project_banner__banner.png", index_html)
        self.assertNotIn("../assets/projects/isolated-proj", index_html)

        # Renaming slug relocates the isolated media subdir
        self.svc.update_project(
            project_uuid=proj_uuid,
            title="Isolated Media Proj",
            slug="renamed-proj",
            subtitle="Renamed",
        )
        self.assertFalse((self.paths.projects_media_dir / "isolated-proj").exists())
        self.assertTrue((self.paths.project_media_dir("renamed-proj") / "project_banner__banner.png").is_file())

        # Deleting a single media file removes it and unbinds the slot
        del_media = self.client.post(
            f"/projects/{proj_uuid}/media/delete/project_sep_image__sep.png",
            data={"_csrf_token": token},
            follow_redirects=False,
        )
        self.assertEqual(del_media.status_code, 302)
        self.assertFalse((self.paths.project_media_dir("renamed-proj") / "project_sep_image__sep.png").exists())
        updated_rec = self.crud.get_record("ProjectShowcase", proj_uuid)
        self.assertNotIn("project_sep_image", parse_project_meta(updated_rec["project_spec_meta_json"])["bindings"])

        # Deleting the project removes the entire isolated project subdir
        self.assertTrue(self.svc.delete_project(proj_uuid))
        self.assertFalse((self.paths.projects_media_dir / "renamed-proj").exists())

    def test_project_media_security_validation(self) -> None:
        proj = self.svc.create_project(title="Security Proj", slug="sec-proj")
        proj_uuid = proj["record_uuid"]

        # Reject invalid slot
        with self.assertRaises(ValueError):
            self.svc.upload_project_media(proj_uuid, "evil_slot", "x.png", self.png_bytes)

        # Reject HTML file in image slot
        with self.assertRaises(ValueError):
            self.svc.upload_project_media(proj_uuid, "project_banner", "xss.html", b"<script>alert(1)</script>")

        # Reject fake PNG bytes in image slot
        with self.assertRaises(ValueError):
            self.svc.upload_project_media(proj_uuid, "project_icon", "fake.png", b"not-a-real-png")

        # Reject binary/non-md file in README slot
        with self.assertRaises(ValueError):
            self.svc.upload_project_media(proj_uuid, "project_readme_file", "readme.png", self.png_bytes)

        # Reject private/loopback video URL (SSRF hardening)
        with self.assertRaises(ValueError):
            self.svc.create_project(
                title="Bad Video",
                bindings={"project_video_url": "http://127.0.0.1:8080/video.mp4"},
            )

        # Reject path traversal on serve route
        resp_trav = self.client.get("/projects/media/sec-proj/..%2F..%2Fconfig.105a.bejson")
        self.assertEqual(resp_trav.status_code, 404)


if __name__ == "__main__":
    unittest.main()

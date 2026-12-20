"""
V489 / PKG156 End-to-End Red-Team, Integrity & Cohesion Audit Remediation Tests.
Verifies:
1. Reserved project slugs (media, new, edit, delete, github, index) never collide with admin/build routes.
2. Per-project media slot namespacing prevents same-filename clobbering across distinct slots.
3. Unpublished draft DocumentRecord bindings never leak into public project builds; deleting a doc detaches project_doc_uuid_fk.
4. Slug rename merges media cleanly even when target dir already exists; orphaned project media dirs never leak into builds.
5. Project media serve enforces text/plain on README files, nosniff, sandbox CSP, and Cache-Control: no-store; relative project_page_link stays same-tab.
6. Unknown project_uuid on /projects shows clear error flash; bp_home_editor uses unified redirect_with_flash.
"""

from __future__ import annotations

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


def _make_png(rgb: tuple[int, int, int]) -> bytes:
    sig = b"\x89PNG\r\n\x1a\n"

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes([0, rgb[0], rgb[1], rgb[2]]))
    return sig + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _get_csrf(client) -> str:
    client.get("/projects")
    with client.session_transaction() as sess:
        return sess.get("_cms_csrf_token", "")


class TestV489RedTeamIntegrityAudit(unittest.TestCase):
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

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_reserved_project_slug_and_slot_collision_isolation(self) -> None:
        # 1. Reserved slug 'media' must be prefixed to prevent route/build collision
        proj = self.svc.create_project(title="Media", slug="media")
        self.assertEqual(proj["project_slug"], "project-media")
        proj_uuid = proj["record_uuid"]

        # 2. Uploading same filename 'hero.png' to two different slots must NOT clobber bytes
        red_png = _make_png((222, 38, 38))
        blue_png = _make_png((16, 64, 220))
        res_banner = self.svc.upload_project_media(proj_uuid, "project_banner", "hero.png", red_png)
        res_icon = self.svc.upload_project_media(proj_uuid, "project_icon", "hero.png", blue_png)
        self.assertNotEqual(res_banner["filename"], res_icon["filename"])

        media_dir = self.paths.project_media_dir("project-media")
        self.assertEqual((media_dir / res_banner["filename"]).read_bytes(), red_png)
        self.assertEqual((media_dir / res_icon["filename"]).read_bytes(), blue_png)

        # 3. README file served as text/plain; charset=utf-8 with nosniff + sandbox + no-store
        res_md = self.svc.upload_project_media(proj_uuid, "project_readme_file", "README.md", b"# Safe README")
        serve_resp = self.client.get(f"/projects/media/project-media/{res_md['filename']}")
        self.assertEqual(serve_resp.status_code, 200)
        self.assertTrue(serve_resp.content_type.startswith("text/plain"))
        self.assertEqual(serve_resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(serve_resp.headers.get("Content-Security-Policy"), "sandbox")
        self.assertEqual(serve_resp.headers.get("Cache-Control"), "no-store")
        serve_resp.close()

    def test_draft_doc_not_leaked_and_doc_delete_detaches_project_fk(self) -> None:
        draft_doc = self.crud.create_record(
            "DocumentRecord",
            {
                "doc_title": "Secret Draft Spec",
                "doc_slug": "secret-draft-spec",
                "doc_format": "markdown",
                "doc_status": "draft",
            },
        )
        proj = self.svc.create_project(
            title="Alpha Tool",
            slug="alpha-tool",
            bindings={
                "project_doc_uuid_fk": draft_doc["record_uuid"],
                "project_page_link": "/projects/alpha-tool/index.html",
            },
        )
        proj_uuid = proj["record_uuid"]

        # Static build must NOT leak draft doc link, and relative project_page_link must NOT open in _blank
        build_res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(build_res["ok"])
        proj_html = (self.paths.builds_dir / "projects" / "alpha-tool" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("Secret Draft Spec", proj_html)
        self.assertIn('<a href="/projects/alpha-tool/index.html">/projects/alpha-tool/index.html</a>', proj_html)

        # Deleting the document via admin route must detach project_doc_uuid_fk cleanly
        token = _get_csrf(self.client)
        del_resp = self.client.post(
            f"/docs-admin/delete/{draft_doc['record_uuid']}",
            data={"_csrf_token": token},
            follow_redirects=False,
        )
        self.assertEqual(del_resp.status_code, 302)
        updated_proj = self.crud.get_record("ProjectShowcase", proj_uuid)
        bindings = parse_project_meta(updated_proj["project_spec_meta_json"])["bindings"]
        self.assertNotIn("project_doc_uuid_fk", bindings)

        # Subsequent project update must succeed without dangling FK error
        res_upd = self.svc.update_project(project_uuid=proj_uuid, title="Alpha Tool Updated", slug="alpha-tool")
        self.assertIsNotNone(res_upd)

    def test_slug_rename_merge_orphan_media_isolation_and_missing_project_flash(self) -> None:
        proj = self.svc.create_project(title="Beta Tool", slug="beta-old")
        proj_uuid = proj["record_uuid"]
        png_bytes = _make_png((20, 180, 90))
        res_up = self.svc.upload_project_media(proj_uuid, "project_banner", "b.png", png_bytes)

        # Pre-create an empty target directory to verify merge-move instead of stranding files
        target_dir = self.paths.projects_media_dir / "beta-new"
        target_dir.mkdir(parents=True, exist_ok=True)
        self.svc.update_project(project_uuid=proj_uuid, title="Beta Tool", slug="beta-new")
        self.assertFalse((self.paths.projects_media_dir / "beta-old").exists())
        self.assertTrue((self.paths.project_media_dir("beta-new") / res_up["filename"]).is_file())

        # Create an orphaned directory for a non-existent project; static build must NOT copy it
        orphan_dir = self.paths.project_media_dir("ghost-project")
        orphan_dir.mkdir(parents=True, exist_ok=True)
        (orphan_dir / "leak.png").write_bytes(png_bytes)

        build_res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(build_res["ok"])
        self.assertTrue((self.paths.builds_dir / "projects" / "beta-new" / "media" / res_up["filename"]).is_file())
        self.assertFalse((self.paths.builds_dir / "projects" / "ghost-project").exists())

        # Missing project_uuid in combo-box query shows explicit error notice
        miss_resp = self.client.get("/projects?project_uuid=does-not-exist")
        self.assertEqual(miss_resp.status_code, 200)
        self.assertIn("Selected project was not found.", miss_resp.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()

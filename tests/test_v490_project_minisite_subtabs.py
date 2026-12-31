"""
V490 / PKG157 Tests: Project Mini-Site Flat Sub-Page URLs (/projects/<project>/<page_slug>.html),
Persistent Project Banner + Links Strip Below Site Header, and Top Subtabs on All Project Pages.
"""

from __future__ import annotations

import shutil
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_projects import ProjectService
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


def _make_png() -> bytes:
    sig = b"\x89PNG\r\n\x1a\n"

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xde\x26\x26")
    return sig + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


class TestV490ProjectMinisiteSubtabs(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.root / "resources")
        self.paths = CMSPaths.from_root(self.root)
        bootstrap_cms(self.paths)
        self.svc = ProjectService(self.paths)
        self.app = create_app(self.paths)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_flat_project_subpage_html_persistent_banner_links_and_subtabs(self) -> None:
        proj = self.svc.create_project(
            title="Nova Engine",
            slug="nova-engine",
            subtitle="Local-first rendering engine",
            demo_url="https://demo.example.com/nova",
            external_links=[{"label": "API Reference", "url": "https://docs.example.com/nova-api"}],
            bindings={
                "project_repo": "https://github.com/boehnenelton/nova-engine",
                "project_link": "https://example.com/nova",
                "project_version": "v3.1.0",
            },
        )
        proj_uuid = proj["record_uuid"]
        banner_res = self.svc.upload_project_media(proj_uuid, "project_banner", "hero.png", _make_png())
        self.svc.upsert_sub_page(proj_uuid, title="Quickstart", body_md="Run `nova init`.", sub_slug="quickstart", order=1)
        self.svc.upsert_sub_page(proj_uuid, title="Roadmap", body_md="Next milestone.", sub_slug="roadmap", order=2)

        # Admin manager shows exact /projects/nova-engine/quickstart.html path
        mgr_resp = self.client.get(f"/projects?project_uuid={proj_uuid}&tab=subpages")
        self.assertEqual(mgr_resp.status_code, 200)
        self.assertIn("/projects/nova-engine/quickstart.html", mgr_resp.get_data(as_text=True))

        build_res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)

        hub_path = self.paths.builds_dir / "projects" / "nova-engine" / "index.html"
        qs_path = self.paths.builds_dir / "projects" / "nova-engine" / "quickstart.html"
        rm_path = self.paths.builds_dir / "projects" / "nova-engine" / "roadmap.html"
        self.assertTrue(hub_path.is_file())
        self.assertTrue(qs_path.is_file())
        self.assertTrue(rm_path.is_file())

        qs_html = qs_path.read_text(encoding="utf-8")
        # Persistent banner + links strip appear BEFORE subtabs on the flat sub-page
        banner_pos = qs_html.find('class="becss-project-banner"')
        tabs_pos = qs_html.find('class="becss-project-tabs"')
        self.assertGreater(banner_pos, 0)
        self.assertGreater(tabs_pos, banner_pos)

        # Banner image, version, and all added links appear right in the mini-site header
        self.assertIn(f"../../projects/nova-engine/media/{banner_res['filename']}", qs_html)
        self.assertIn("v3.1.0", qs_html)
        self.assertIn("API Reference", qs_html)
        self.assertIn("https://github.com/boehnenelton/nova-engine", qs_html)
        self.assertIn("https://demo.example.com/nova", qs_html)

        # Top subtabs link cleanly to index.html and sibling .html sub-pages
        self.assertIn('href="index.html"', qs_html)
        self.assertIn('href="quickstart.html"', qs_html)
        self.assertIn('href="roadmap.html"', qs_html)
        self.assertIn("nova init", qs_html)


if __name__ == "__main__":
    unittest.main()

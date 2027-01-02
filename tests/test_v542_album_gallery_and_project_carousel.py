"""V542 / PKG215 Regression Suite: Update 1 - Album-Based Image Gallery & Project Album Carousel."""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from src.infra.inf_schema_fields import FIELDS
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_gallery import ImageGalleryService
from src.services.svc_projects import ProjectService
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app
from tests._test_helpers import stage_bootstrapped_cms_slot

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_png_bytes(color: tuple[int, int, int] = (222, 38, 38)) -> bytes:
    """Create a valid minimal PNG image in memory."""
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color=color).save(buf, format="PNG")
    return buf.getvalue()


class TestV542AlbumGalleryAndProjectCarousel(unittest.TestCase):
    """Verify album-based images/<album>/<file>, unsorted default, project albums, decoupling, and carousel."""

    def setUp(self) -> None:
        """Stage an isolated bootstrapped CMS slot."""
        self._tmp = tempfile.TemporaryDirectory(prefix="icms_v542_")
        self.tmp_root = Path(self._tmp.name)
        self.paths = stage_bootstrapped_cms_slot(REPO_ROOT, self.tmp_root)

    def tearDown(self) -> None:
        """Clean up temporary slot directory."""
        self._tmp.cleanup()

    def test_album_directory_structure_and_builtin_unsorted_album(self) -> None:
        """Gallery stores images under images/<album>/<file> and protects the built-in 'unsorted' album."""
        gal = ImageGalleryService(self.paths)
        albums = gal.list_albums()
        slugs = [str(alb.get(FIELDS.PLAYLIST_SLUG) or "") for alb in albums]
        self.assertIn("unsorted", slugs)
        unsorted = next(alb for alb in albums if alb.get(FIELDS.PLAYLIST_SLUG) == "unsorted")
        self.assertEqual((unsorted.get("album_meta") or {}).get("album_dir"), "images/unsorted")

        # Built-in unsorted album cannot be deleted
        with self.assertRaises(ValueError):
            gal.delete_album(unsorted[FIELDS.RECORD_UUID])

        # Local image imported without an explicit album lands in images/unsorted/<file>
        img_default = gal._register_local_bytes(
            filename="loose_shot.png",
            raw_bytes=_make_png_bytes((10, 20, 30)),
            caption="Loose Shot",
        )
        rel_default = str(img_default.get(FIELDS.ASSET_FILENAME) or "")
        self.assertTrue(rel_default.startswith("images/unsorted/"), f"Unexpected path: {rel_default}")
        self.assertTrue((self.paths.active_data_dir / rel_default).is_file())

        # Local image imported into a named album lands in images/<album-name>/<file>
        custom_album = gal.create_album({"album_title": "Field Photos", "album_slug": "field-photos"})
        img_named = gal._register_local_bytes(
            filename="sunset.png",
            raw_bytes=_make_png_bytes((200, 120, 40)),
            caption="Sunset",
            album_uuid=custom_album[FIELDS.RECORD_UUID],
        )
        rel_named = str(img_named.get(FIELDS.ASSET_FILENAME) or "")
        self.assertTrue(rel_named.startswith("images/field-photos/"), f"Unexpected path: {rel_named}")
        self.assertTrue((self.paths.active_data_dir / rel_named).is_file())

        # Static build materializes images/<album>/<file> into build/images/
        res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(res.get("ok"), res)
        self.assertTrue((self.paths.builds_dir / rel_default).is_file())
        self.assertTrue((self.paths.builds_dir / rel_named).is_file())

    def test_project_scoped_album_ownership_feed_integration_and_decoupling(self) -> None:
        """Project albums live under projects/<slug>/album/, enforce ownership, merge in gallery, and decouple."""
        proj_svc = ProjectService(self.paths)
        gal_svc = ImageGalleryService(self.paths)

        proj_a = proj_svc.create_project(title="Alpha Engine", slug="alpha-engine", subtitle="Core")
        proj_b = proj_svc.create_project(title="Beta Tool", slug="beta-tool", subtitle="Aux")
        uid_a = proj_a[FIELDS.RECORD_UUID]
        uid_b = proj_b[FIELDS.RECORD_UUID]

        # Adding images auto-creates dedicated project album under projects/alpha-engine/album/
        img1 = proj_svc.upload_project_album_image(uid_a, "screen1.png", _make_png_bytes((222, 38, 38)), "Screen 1")
        img2 = proj_svc.upload_project_album_image(uid_a, "screen2.png", _make_png_bytes((40, 140, 220)), "Screen 2")
        rel1 = str(img1.get(FIELDS.ASSET_FILENAME) or "")
        rel2 = str(img2.get(FIELDS.ASSET_FILENAME) or "")
        self.assertTrue(rel1.startswith("projects/alpha-engine/album/"), rel1)
        self.assertTrue(rel2.startswith("projects/alpha-engine/album/"), rel2)
        self.assertTrue((self.paths.active_data_dir / rel1).is_file())

        # Registered in Image Gallery album list
        albums = gal_svc.list_albums()
        proj_album = next((a for a in albums if (a.get("album_meta") or {}).get(FIELDS.PROJECT_UUID) == uid_a), None)
        self.assertIsNotNone(proj_album)
        assert proj_album is not None
        self.assertEqual((proj_album.get("album_meta") or {}).get("owner_scope"), "project")
        self.assertEqual((proj_album.get("album_meta") or {}).get("album_dir"), "projects/alpha-engine/album")

        # Ownership lock: non-owning callers (Gallery Admin or Project B) are rejected
        with self.assertRaises(ValueError):
            gal_svc.add_assets_to_album(proj_album[FIELDS.RECORD_UUID], [img1[FIELDS.RECORD_UUID]])
        with self.assertRaises(ValueError):
            gal_svc.add_assets_to_album(
                proj_album[FIELDS.RECORD_UUID], [img1[FIELDS.RECORD_UUID]], acting_project_uuid=uid_b
            )
        with self.assertRaises(ValueError):
            gal_svc.update_album(proj_album[FIELDS.RECORD_UUID], {"album_title": "Hijacked"})
        with self.assertRaises(ValueError):
            gal_svc.delete_album(proj_album[FIELDS.RECORD_UUID])

        # Build WITH image_gallery enabled: project album appears seamlessly in Gallery feed
        res_enabled = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(res_enabled.get("ok"), res_enabled)
        gal_index = (self.paths.builds_dir / "gallery" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Alpha Engine Album", gal_index)
        proj_album_slug = str(proj_album.get(FIELDS.PLAYLIST_SLUG) or "")
        alb_page = (self.paths.builds_dir / "gallery" / "albums" / proj_album_slug / "index.html").read_text("utf-8")
        self.assertIn("projects/alpha-engine/album/", alb_page)

        # Verify Project page renders custom Carousel with arrows + clickable thumbnail filmstrip
        proj_html = (self.paths.builds_dir / "projects" / "alpha-engine" / "index.html").read_text(encoding="utf-8")
        self.assertIn("becss-project-carousel", proj_html)
        self.assertIn("data-becss-carousel", proj_html)
        self.assertIn("data-carousel-prev", proj_html)
        self.assertIn("data-carousel-next", proj_html)
        self.assertIn("becss-project-carousel__filmstrip", proj_html)
        self.assertIn("data-carousel-thumb", proj_html)
        self.assertIn("1 / 2", proj_html)
        self.assertNotIn("becss-gallery-grid", proj_html)

        # DECOUPLING CHECK: Disable image_gallery archetype and rebuild!
        crud = EntityCRUDService(self.paths)
        for arch in crud.list_records("ArchetypeRegistry"):
            if str(arch.get(FIELDS.ARCH_ID) or "") == "image_gallery":
                crud.update_record("ArchetypeRegistry", arch[FIELDS.RECORD_UUID], {"arch_enabled": False})
        res_disabled = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(res_disabled.get("ok"), res_disabled)
        self.assertFalse((self.paths.builds_dir / "gallery" / "index.html").exists())
        # Project album images and carousel MUST remain fully intact under projects/alpha-engine/
        self.assertTrue((self.paths.builds_dir / rel1).is_file())
        self.assertTrue((self.paths.builds_dir / rel2).is_file())
        proj_html_decoupled = (self.paths.builds_dir / "projects" / "alpha-engine" / "index.html").read_text("utf-8")
        self.assertIn("becss-project-carousel", proj_html_decoupled)
        self.assertIn(rel1, proj_html_decoupled)
        self.assertIn(rel2, proj_html_decoupled)

    def test_admin_gallery_shows_unsorted_and_project_album_badges(self) -> None:
        """Admin /gallery-admin/albums displays built-in Default badge and Project Album lock notice."""
        proj_svc = ProjectService(self.paths)
        proj = proj_svc.create_project(title="Gamma Suite", slug="gamma-suite", subtitle="Suite")
        proj_svc.upload_project_album_image(
            proj[FIELDS.RECORD_UUID], "hero.png", _make_png_bytes((20, 180, 90)), "Hero"
        )
        app = create_app(self.paths)
        app.testing = True
        client = app.test_client()
        resp = client.get("/gallery-admin/albums")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn("Unsorted", body)
        self.assertIn("Default", body)
        self.assertIn("Gamma Suite Album", body)
        self.assertIn("Project Album", body)
        self.assertIn("Managed by owning project", body)


    def test_hostile_audit_remediations_slug_rename_privacy_dedup_cleanup_and_lock(self) -> None:
        """Hostile audit: standard linked albums stay editable, private images never leak, slug rename works."""
        from src.domain.dom_link_checker import check_build_internal_links
        from src.services.svc_media import MediaService

        proj_svc = ProjectService(self.paths)
        gal_svc = ImageGalleryService(self.paths)
        media_svc = MediaService(self.paths)

        proj = proj_svc.create_project(title="Delta Core", slug="delta-core", subtitle="Core")
        proj_uid = proj[FIELDS.RECORD_UUID]

        # 1. Standard album with optional Linked Project must NOT lock itself out as owner_scope='project'
        std_linked = gal_svc.create_album({"album_title": "Promo Shots", "album_project_uuid": proj_uid})
        self.assertEqual((std_linked.get("album_meta") or {}).get("owner_scope"), "standard")
        updated_std = gal_svc.update_album(std_linked[FIELDS.RECORD_UUID], {"album_title": "Promo Shots v2"})
        self.assertEqual(updated_std.get(FIELDS.PLAYLIST_TITLE), "Promo Shots v2")
        self.assertTrue(gal_svc.delete_album(std_linked[FIELDS.RECORD_UUID]))

        # 2. Duplicate upload deduplication
        img_bytes = _make_png_bytes((99, 11, 22))
        dup1 = proj_svc.upload_project_album_image(proj_uid, "dup.png", img_bytes, "Dup 1")
        dup2 = proj_svc.upload_project_album_image(proj_uid, "dup.png", img_bytes, "Dup 2")
        self.assertEqual(dup1[FIELDS.RECORD_UUID], dup2[FIELDS.RECORD_UUID])

        # 3. Private images in images/ and projects/<slug>/album/ must NEVER leak into static build
        priv_std = gal_svc._register_local_bytes(
            filename="secret_std.png", raw_bytes=_make_png_bytes((1, 2, 3)), visibility="private"
        )
        priv_proj = gal_svc.add_project_album_image(
            proj_uid, "secret_proj.png", _make_png_bytes((4, 5, 6)), caption="Secret", visibility="private"
        )
        res_build = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(res_build.get("ok"), res_build)
        self.assertFalse((self.paths.builds_dir / str(priv_std[FIELDS.ASSET_FILENAME])).exists())
        self.assertFalse((self.paths.builds_dir / str(priv_proj[FIELDS.ASSET_FILENAME])).exists())
        self.assertTrue((self.paths.builds_dir / str(dup1[FIELDS.ASSET_FILENAME])).is_file())

        # 4. Project slug rename relocates album files, rewrites MediaAsset.asset_filename, and has 0 broken links
        proj_svc.update_project(proj_uid, title="Delta V2", slug="delta-v2", subtitle="Core v2")
        reloaded_dup = gal_svc.get_image(dup1[FIELDS.RECORD_UUID])
        self.assertIsNotNone(reloaded_dup)
        assert reloaded_dup is not None
        new_rel = str(reloaded_dup.get(FIELDS.ASSET_FILENAME) or "")
        self.assertTrue(new_rel.startswith("projects/delta-v2/album/"), new_rel)
        self.assertTrue((self.paths.active_data_dir / new_rel).is_file())
        res_renamed = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(res_renamed.get("ok"), res_renamed)
        link_report = check_build_internal_links(self.paths.builds_dir)
        self.assertEqual(link_report.get("broken_count", 0), 0, link_report)

        # 5. Deleting a standard album image cleans up the disk file under data/images/
        std_disk_path = self.paths.active_data_dir / str(priv_std[FIELDS.ASSET_FILENAME])
        self.assertTrue(std_disk_path.is_file())
        self.assertTrue(media_svc.delete_asset(priv_std[FIELDS.RECORD_UUID]))
        self.assertFalse(std_disk_path.exists())

        # 6. Direct GET /gallery-admin/albums/edit/<project_album_uuid> is blocked (302 redirect)
        proj_album = gal_svc.get_project_album(proj_uid)
        self.assertIsNotNone(proj_album)
        assert proj_album is not None
        app = create_app(self.paths)
        app.testing = True
        client = app.test_client()
        resp = client.get(f"/gallery-admin/albums/edit/{proj_album[FIELDS.RECORD_UUID]}")
        self.assertEqual(resp.status_code, 302)


    def test_v544_cohesion_private_album_items_backlink_and_delete_cleanup(self) -> None:
        """Private items stay off album pages (0 broken links), project albums link back, delete cleans assets."""
        from src.domain.dom_link_checker import check_build_internal_links

        proj_svc = ProjectService(self.paths)
        gal_svc = ImageGalleryService(self.paths)
        proj = proj_svc.create_project(title="Epsilon Lab", slug="epsilon-lab", subtitle="Lab")
        proj_uid = proj[FIELDS.RECORD_UUID]

        pub_img = proj_svc.upload_project_album_image(proj_uid, "pub.png", _make_png_bytes((10, 90, 200)), "Public Shot")
        priv_img = gal_svc.add_project_album_image(
            proj_uid, "priv.png", _make_png_bytes((200, 10, 10)), caption="Hidden Shot", visibility="private"
        )
        res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(res.get("ok"), res)
        link_report = check_build_internal_links(self.paths.builds_dir)
        self.assertEqual(link_report.get("broken_count", 0), 0, link_report)

        proj_album = gal_svc.get_project_album(proj_uid)
        self.assertIsNotNone(proj_album)
        assert proj_album is not None
        alb_slug = str(proj_album.get(FIELDS.PLAYLIST_SLUG) or "")
        alb_html = (self.paths.builds_dir / "gallery" / "albums" / alb_slug / "index.html").read_text("utf-8")
        self.assertIn("Public Shot", alb_html)
        self.assertNotIn("Hidden Shot", alb_html)
        self.assertIn("../../../projects/epsilon-lab/index.html", alb_html)

        # Deleting project cleans up its project-scoped album and MediaAsset rows
        self.assertTrue(proj_svc.delete_project(proj_uid))
        self.assertIsNone(gal_svc.get_project_album(proj_uid))
        self.assertIsNone(gal_svc.get_image(pub_img[FIELDS.RECORD_UUID]))
        self.assertIsNone(gal_svc.get_image(priv_img[FIELDS.RECORD_UUID]))


    def test_v545_full_sweep_no_bad_flash_kwargs_and_agents_md_documented(self) -> None:
        """All blueprints use positional flash_level and AGENTS.md documents Update 1 + hardening."""
        import re as _re

        agents_md = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("Image Gallery Update 1: Album-Based Image Gallery & Project Album Carousel", agents_md)
        self.assertIn("images/<album-name>/<image_file>", agents_md)
        self.assertIn("unsorted", agents_md)
        self.assertIn("Hardening & Lifecycle Invariants (V543-V545)", agents_md)

        bad_calls = []
        for bp_file in sorted((REPO_ROOT / "src" / "web" / "blueprints").glob("*.py")):
            src_txt = bp_file.read_text(encoding="utf-8")
            if _re.search(r"redirect_with_flash\([^)]*\blevel\s*=", src_txt, flags=_re.DOTALL):
                bad_calls.append(bp_file.name)
        self.assertEqual(bad_calls, [], f"Invalid level= kwarg in redirect_with_flash: {bad_calls}")

    def test_v551_gallery_update2_albums_first_then_selected_album_image_feed(self) -> None:
        """Update 2: /gallery/index.html renders albums first; selecting an album renders its paginated image feed."""
        from src.domain.dom_link_checker import check_build_internal_links

        gal_svc = ImageGalleryService(self.paths)
        custom_album = gal_svc.create_album(
            {"album_title": "Field Expedition", "album_slug": "field-expedition", "album_desc": "Field photos"}
        )
        for idx in range(6):
            gal_svc._register_local_bytes(
                filename=f"exp_{idx}.png",
                raw_bytes=_make_png_bytes((20 + idx * 30, 80, 140)),
                caption=f"Expedition Shot {idx}",
                album_uuid=custom_album[FIELDS.RECORD_UUID],
            )
        res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(res.get("ok"), res)

        gal_index = (self.paths.builds_dir / "gallery" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Gallery Albums", gal_index)
        self.assertIn("Field Expedition", gal_index)
        self.assertIn("albums/field-expedition/index.html", gal_index)
        self.assertIn("Album - 6 Images", gal_index)
        self.assertNotIn("Expedition Shot 0", gal_index)

        alb_page_1 = (self.paths.builds_dir / "gallery" / "albums" / "field-expedition" / "index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn("All Albums", alb_page_1)
        self.assertIn("Field Expedition", alb_page_1)
        self.assertIn("Expedition Shot 0", alb_page_1)
        self.assertTrue(
            (self.paths.builds_dir / "gallery" / "albums" / "field-expedition" / "page" / "2" / "index.html").is_file()
        )
        link_report = check_build_internal_links(self.paths.builds_dir)
        self.assertEqual(link_report.get("broken_count", 0), 0, link_report)

    def test_v552_icon_and_brand_imagery_hidden_from_project_galleries_and_site_images(self) -> None:
        """Icon, logo, favicon, and branding assets never leak into project galleries or /media/ site images."""
        from src.services.svc_media import MediaService

        proj_svc = ProjectService(self.paths)
        media_svc = MediaService(self.paths)
        proj = proj_svc.create_project(title="Zeta Engine", slug="zeta-engine", subtitle="Core")
        proj_uid = proj[FIELDS.RECORD_UUID]

        # Upload a real project screenshot AND icon/logo/branding assets linked to the project
        proj_svc.upload_project_album_image(proj_uid, "dashboard.png", _make_png_bytes((20, 120, 200)), "Dashboard")
        media_svc.upload_bytes(
            "zeta_icon.png",
            _make_png_bytes((222, 38, 38)),
            domain="branding",
            assoc_entity="ProjectShowcase",
            assoc_uuid=proj_uid,
            caption="Zeta Icon",
        )
        media_svc.upload_bytes(
            "app_icon.png",
            _make_png_bytes((10, 10, 10)),
            domain="content",
            assoc_entity="ProjectShowcase",
            assoc_uuid=proj_uid,
            caption="App Icon",
        )
        res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(res.get("ok"), res)

        proj_html = (self.paths.builds_dir / "projects" / "zeta-engine" / "index.html").read_text(encoding="utf-8")
        self.assertIn("dashboard", proj_html)
        self.assertNotIn("zeta_icon.png", proj_html)
        self.assertNotIn("app_icon.png", proj_html)

        media_html = (self.paths.builds_dir / "media" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Dashboard", media_html)
        self.assertNotIn("zeta_icon.png", media_html)
        self.assertNotIn("app_icon.png", media_html)

        lightbox_html = (self.paths.builds_dir / "gallery" / "lightbox" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("zeta_icon.png", lightbox_html)
        self.assertNotIn("app_icon.png", lightbox_html)

    def test_v553_bulletin_body_auto_links_https_and_root_paths_safely(self) -> None:
        """Bulletins auto-link https:// and root-relative /paths safely while rejecting XSS schemes."""
        from src.domain.dom_bulletins import render_bulletin_body_html

        raw = (
            "Check https://github.com/boehnenelton/IntegrityCMS and /projects/integrity-cms/ "
            "plus /feed.xml and javascript:alert(1) <script>x</script>"
        )
        rendered = render_bulletin_body_html(raw, rel_prefix="../../")
        self.assertIn('href="https://github.com/boehnenelton/IntegrityCMS"', rendered)
        self.assertIn('target="_blank" rel="noopener noreferrer"', rendered)
        self.assertIn('href="../../projects/integrity-cms/index.html"', rendered)
        self.assertIn('href="../../feed.xml"', rendered)
        self.assertNotIn('href="javascript:', rendered)
        self.assertNotIn("<script>", rendered)


if __name__ == "__main__":
    unittest.main()

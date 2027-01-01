"""
V514 Regression Suite: Image Gallery Taxonomy, ImgBB Upload API & Tracking,
Editorial Post Asset Assignment, and Album Creation (External Links & File Imports).
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_gallery import ImageGalleryService
from src.services.svc_imgbb import upload_bytes_to_imgbb, upload_url_to_imgbb
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_videos import VideoHubService
from src.web.app import create_app


def _make_png_bytes(color: tuple[int, int, int] = (222, 38, 38)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (120, 80), color=color).save(buf, format="PNG")
    return buf.getvalue()


class _FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self, _limit: int = -1) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _imgbb_success_payload(img_id: str = "abc123XY", name: str = "demo") -> dict:
    return {
        "success": True,
        "status": 200,
        "data": {
            "id": img_id,
            "title": name,
            "url_viewer": f"https://ibb.co/{img_id}",
            "url": f"https://i.ibb.co/{img_id}/{name}.png",
            "display_url": f"https://i.ibb.co/{img_id}/{name}.png",
            "width": 1200,
            "height": 675,
            "size": 42000,
            "expiration": 0,
            "image": {"mime": "image/png", "extension": "png"},
            "thumb": {"url": f"https://i.ibb.co/{img_id}/thumb.png"},
            "medium": {"url": f"https://i.ibb.co/{img_id}/med.png"},
            "delete_url": f"https://ibb.co/{img_id}/delete-secret",
        },
    }


class TestV514ImageGalleryImgBB(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        shutil.copytree(Path(__file__).resolve().parents[1] / "resources", self.root / "resources")
        self.paths = CMSPaths.from_root(self.root)
        bootstrap_cms(self.paths)
        self.crud = EntityCRUDService(self.paths)
        self.gallery = ImageGalleryService(self.paths)
        self.videos = VideoHubService(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _stage_picker_image(self, filename: str, color: tuple[int, int, int] = (222, 38, 38)) -> str:
        """Write a PNG into the slot's media root and return a valid server-picker token."""
        target = self.paths.root / "imports" / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_make_png_bytes(color=color))
        return f"imports::{filename}"

    def test_imgbb_client_upload_and_key_redaction(self) -> None:
        with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(_imgbb_success_payload("id99", "hero"))):
            res = upload_bytes_to_imgbb(_make_png_bytes(), api_key="secret-key-xyz", name="hero")
        self.assertEqual(res["imgbb_id"], "id99")
        self.assertEqual(res["display_url"], "https://i.ibb.co/id99/hero.png")
        self.assertEqual(res["width"], 1200)

        with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(_imgbb_success_payload("id100", "ext"))):
            res_url = upload_url_to_imgbb("https://cdn.example.org/pic.png", api_key="secret-key-xyz")
        self.assertEqual(res_url["imgbb_id"], "id100")

        with self.assertRaises(ValueError):
            upload_url_to_imgbb("http://127.0.0.1/internal.png", api_key="secret-key-xyz")

        fail_payload = {"success": False, "error": {"message": "Bad key secret-key-xyz"}}
        with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(fail_payload)):
            with self.assertRaises(RuntimeError) as ctx:
                upload_bytes_to_imgbb(_make_png_bytes(), api_key="secret-key-xyz")
        self.assertNotIn("secret-key-xyz", str(ctx.exception))
        self.assertIn("[REDACTED]", str(ctx.exception))

    def test_imgbb_track_and_assign_to_editorial_post(self) -> None:
        token = self._stage_picker_image("sample_upload.png")
        with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(_imgbb_success_payload("trk01", "banner"))):
            tracked = self.gallery.upload_file_to_imgbb_and_track(
                token,
                caption="Tracked ImgBB Banner",
                tags="release, ui",
                visibility="public",
                is_featured=True,
                explicit_api_key="demo-key",
            )
        self.assertEqual(tracked["asset_filename"], "https://i.ibb.co/trk01/banner.png")
        self.assertEqual(tracked["gallery_meta"]["source_mode"], "imgbb")
        self.assertEqual(tracked["gallery_meta"]["imgbb_id"], "trk01")
        self.assertEqual(tracked["gallery_meta"]["imgbb_url_viewer"], "https://ibb.co/trk01")

        # Assign tracked ImgBB image as Editorial post Featured Asset + OG Image
        page = self.crud.create_record(
            "PageRecord",
            {
                "page_slug": "imgbb-post",
                "page_title": "ImgBB Post",
                "page_type": "blog",
                "page_status": "published",
            },
        )
        self.gallery.assign_image_to_post(tracked["record_uuid"], page["record_uuid"], slot="featured")
        self.gallery.assign_image_to_post(tracked["record_uuid"], page["record_uuid"], slot="og")
        updated_page = self.crud.get_record("PageRecord", page["record_uuid"])
        self.assertEqual(updated_page["page_featured_asset_fk"], tracked["record_uuid"])
        self.assertEqual(updated_page["page_og_asset_fk"], tracked["record_uuid"])

    def test_album_creation_from_external_links_and_file_imports_and_video_isolation(self) -> None:
        tok_one = self._stage_picker_image("import_one.png", color=(10, 120, 220))
        tok_two = self._stage_picker_image("import_two.png", color=(20, 200, 80))

        album = self.gallery.create_album(
            {
                "album_title": "Mixed Source Album",
                "album_desc": "External links plus server file imports",
                "album_visibility": "public",
                "album_external_urls": "https://cdn.example.org/a.webp\nhttps://cdn.example.org/b.png",
                "album_tags": "photos, showcase",
            },
            picker_tokens_raw=f"{tok_one}\n{tok_two}",
        )
        self.assertEqual(album["playlist_slug"], "mixed-source-album")
        self.assertEqual(len(album["items"]), 4)

        # Video Hub playlists must stay isolated from Image Gallery albums
        self.videos.create_playlist({"playlist_title": "Devlogs Playlist"})
        video_playlists = self.videos.list_playlists()
        self.assertEqual(len(video_playlists), 1)
        self.assertEqual(video_playlists[0]["playlist_title"], "Devlogs Playlist")

    def test_static_build_pagination_hide_toggle_shortcodes_and_privacy(self) -> None:
        # Create 6 public images (1 hero + 5 grid -> 2 pages at 2x2=4/page) and 1 private image
        created_uuids = []
        created_slugs = []
        for idx in range(6):
            rec = self.gallery.import_external_image_and_track(
                f"https://cdn.example.org/gal-{idx}.webp",
                caption=f"Public Shot {idx}",
                visibility="public",
                is_featured=(idx == 2),
            )
            created_uuids.append(rec["record_uuid"])
            created_slugs.append(rec["gallery_slug"])

        private_rec = self.gallery.import_external_image_and_track(
            "https://cdn.example.org/secret-private.webp",
            caption="Secret Private Shot",
            visibility="private",
        )
        album = self.gallery.create_album(
            {
                "album_title": "Public Showcase",
                "album_visibility": "public",
                "album_external_urls": "https://cdn.example.org/alb1.webp",
            },
            existing_asset_uuids=created_uuids,
        )
        # Create an editorial post embedding [[image:...]], [[gallery:...]], and a private [[image:...]]
        post = self.crud.create_record(
            "PageRecord",
            {
                "page_slug": "gallery-embed-post",
                "page_title": "Gallery Embed Post",
                "page_type": "blog",
                "page_status": "published",
            },
        )
        self.crud.db.write_content_body(
            post["record_uuid"],
            f"Check this:\n\n[[image:{created_slugs[0]}]]\n\n[[gallery:{album['playlist_slug']}]]\n\n[[image:{private_rec['gallery_slug']}]]",
        )

        # 1) Public feed ON + featured hero mode
        self.gallery.save_gallery_settings(
            {"gallery_feed_public": "1", "gallery_feed_hero_mode": "featured", "imgbb_api_key_ref": "ENV:IMGBB_API_KEY"}
        )
        builder = StaticSiteBuilder(self.paths)
        res_on = builder.build()
        self.assertTrue(res_on["ok"])
        out_dir = self.paths.builds_dir
        gal_index = (out_dir / "gallery" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Public Showcase", gal_index)
        self.assertIn("albums/public-showcase/index.html", gal_index)
        self.assertNotIn("Secret Private Shot", gal_index)
        self.assertTrue((out_dir / "gallery" / "albums" / "public-showcase" / "index.html").exists())
        alb_index = (out_dir / "gallery" / "albums" / "public-showcase" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Public Shot 2", alb_index)
        self.assertNotIn("Secret Private Shot", alb_index)
        self.assertTrue((out_dir / "gallery" / "albums" / "public-showcase" / "page" / "2" / "index.html").exists())

        post_html = (out_dir / "blog" / "uncategorized" / "gallery-embed-post" / "index.html").read_text(encoding="utf-8")
        self.assertIn("https://cdn.example.org/gal-0.webp", post_html)
        self.assertIn("Public Showcase", post_html)
        self.assertNotIn("secret-private.webp", post_html)

        # 2) Public feed OFF -> /gallery/index.html removed, nav hides Gallery, embeds & post assets still work
        self.gallery.save_gallery_settings(
            {"gallery_feed_hero_mode": "latest", "imgbb_api_key_ref": "ENV:IMGBB_API_KEY"}
        )
        res_off = builder.build()
        self.assertTrue(res_off["ok"])
        self.assertFalse((out_dir / "gallery" / "index.html").exists())
        home_html = (out_dir / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('href="gallery/index.html"', home_html)
        post_html_off = (out_dir / "blog" / "uncategorized" / "gallery-embed-post" / "index.html").read_text(encoding="utf-8")
        self.assertIn("https://cdn.example.org/gal-0.webp", post_html_off)

    def test_admin_gallery_routes_and_no_native_file_input(self) -> None:
        app = create_app(self.paths)
        client = app.test_client()
        resp = client.get("/gallery-admin")
        self.assertEqual(resp.status_code, 200)
        html_body = resp.get_data(as_text=True)
        self.assertIn("Gallery Feed &amp; ImgBB API Settings", html_body)
        self.assertNotIn('type="file"', html_body)
        self.assertNotIn("style=", html_body)

        resp_alb = client.get("/gallery-admin/albums")
        self.assertEqual(resp_alb.status_code, 200)
        alb_html = resp_alb.get_data(as_text=True)
        self.assertIn("Create Image Album", alb_html)
        self.assertNotIn('type="file"', alb_html)


if __name__ == "__main__":
    unittest.main()

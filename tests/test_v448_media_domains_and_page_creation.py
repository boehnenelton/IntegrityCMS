"""v4.4.8 Regression Tests: Media Domain/Type Separation, Stage 6 Retention, & Page Creation Inline Upload."""

from __future__ import annotations

import io
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_media import MediaService
from src.services.svc_site_builder import StaticSiteBuilder
from tests._test_env_guard import scrub_admin_token_env
from src.web.app import create_app


def _make_png_bytes(color: tuple[int, int, int] = (222, 38, 38)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=color).save(buf, format="PNG")
    return buf.getvalue()


def _make_gif_bytes() -> bytes:
    buf = io.BytesIO()
    frames = [Image.new("RGB", (16, 16), color=(222, 38, 38)), Image.new("RGB", (16, 16), color=(10, 10, 12))]
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], loop=0)
    return buf.getvalue()


def _extract_csrf(html_doc: str) -> str:
    match = re.search(r'name="csrf-token"\s+content="([^"]+)"', html_doc)
    if not match:
        raise AssertionError("CSRF token meta tag missing")
    return match.group(1)


class TestV448MediaDomainsAndPageCreation(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_domain_separation_media_types_and_cross_domain_dedup(self) -> None:
        svc = MediaService(self.paths)
        png_bytes = _make_png_bytes((20, 40, 60))
        gif_bytes = _make_gif_bytes()

        brand_res = svc.upload_bytes("logo.png", png_bytes, domain="branding", role="logo")
        content_res = svc.upload_bytes("logo.png", png_bytes, domain="content", role="featured")
        dup_content = svc.upload_bytes("logo_copy.png", png_bytes, domain="content")
        gif_res = svc.upload_bytes("spinner.gif", gif_bytes, domain="site", role="hero")
        font_res = svc.upload_bytes("inter.woff2", b"wOF2mockfontbytes", domain="theme")
        zip_res = svc.upload_bytes("release.zip", b"PK\x05\x06" + b"\x00" * 18, domain="download")

        self.assertFalse(brand_res["deduplicated"])
        self.assertFalse(content_res["deduplicated"])
        self.assertTrue(dup_content["deduplicated"])

        self.assertEqual(brand_res["asset"]["asset_filename"], "branding/logo.png")
        self.assertEqual(brand_res["asset"]["asset_domain"], "branding")
        self.assertEqual(brand_res["asset"]["asset_media_type"], "image")
        self.assertTrue(brand_res["asset"]["asset_keep_unused"])

        self.assertEqual(content_res["asset"]["asset_filename"], "content/logo.png")
        self.assertEqual(content_res["asset"]["asset_domain"], "content")
        self.assertFalse(content_res["asset"]["asset_keep_unused"])

        self.assertEqual(gif_res["asset"]["asset_media_type"], "gif")
        self.assertEqual(font_res["asset"]["asset_media_type"], "font")
        self.assertEqual(zip_res["asset"]["asset_media_type"], "archive")

        self.assertTrue((self.paths.assets_dir / "branding/logo.png").exists())
        self.assertTrue((self.paths.assets_dir / "content/logo.png").exists())
        self.assertTrue((self.paths.assets_dir / "site/spinner.gif").exists())

    def test_stage6_retains_domains_pins_and_associations_while_pruning_unpinned_content(self) -> None:
        svc = MediaService(self.paths)
        svc.upload_bytes("og_card.png", _make_png_bytes((10, 10, 10)), domain="seo", role="og_default")
        svc.upload_bytes("fav.ico", _make_png_bytes((255, 0, 0)), domain="seo", role="favicon")
        svc.upload_bytes("pinned.gif", _make_gif_bytes(), domain="content", keep_unused=True)
        svc.upload_bytes(
            "assoc_doc.pdf",
            b"%PDF-1.4\n%%EOF\n",
            domain="content",
            keep_unused=False,
            assoc_entity="PageRecord",
            assoc_uuid="11111111-1111-4111-8111-111111111111",
        )
        svc.upload_bytes("orphan.pdf", b"%PDF-1.4\n%orphan\n%%EOF\n", domain="content", keep_unused=False)

        result = StaticSiteBuilder(self.paths).build(clean=True, prune_unused_assets=True)
        self.assertTrue(result["ok"])
        out_assets = self.paths.builds_assets_dir

        self.assertTrue((out_assets / "branding/bejson_brand_3_icon.jpeg").exists())
        self.assertTrue((out_assets / "seo/og_card.png").exists())
        self.assertTrue((self.paths.builds_dir / "favicon.ico").exists())
        self.assertTrue((out_assets / "content/pinned.gif").exists())
        self.assertTrue((out_assets / "content/assoc_doc.pdf").exists())
        self.assertFalse((out_assets / "content/orphan.pdf").exists())
        self.assertIn("content/orphan.pdf", result["pruned_assets"])
        gallery_html = (self.paths.builds_dir / "media/index.html").read_text(encoding="utf-8")
        self.assertNotIn("seo/og_card.png", gallery_html)

    def test_editorial_inline_upload_og_picker_unique_slug_and_media_routes(self) -> None:
        app = create_app(self.paths)
        client = app.test_client()
        csrf = _extract_csrf(client.get("/editorial/new").get_data(as_text=True))

        crud = EntityCRUDService(self.paths)
        cat = crud.create_record(
            "Category",
            {
                "cat_slug": "news",
                "cat_name": "News",
                "cat_description": "News",
                "cat_parent_uuid_fk": None,
                "cat_archetype_id": "editorial",
                "cat_order": 0,
                "cat_active": True,
            },
        )

        resp1 = client.post(
            "/editorial/new",
            data={
                "_csrf_token": csrf,
                "page_title": "Launch Post",
                "page_slug": "launch-post",
                "page_type": "blog",
                "page_status": "published",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_template_key": "scaffold_blog_post.html",
                "body_markdown": "Hello world",
                "inline_media_target": "featured",
                "inline_media_file": (io.BytesIO(_make_png_bytes((1, 2, 3))), "hero.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(resp1.status_code, 302)

        resp2 = client.post(
            "/editorial/new",
            data={
                "_csrf_token": csrf,
                "page_title": "Launch Post Duplicate",
                "page_slug": "launch-post",
                "page_type": "blog",
                "page_status": "published",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_template_key": "scaffold_blog_post.html",
                "body_markdown": "Second post",
                "inline_media_target": "og",
                "inline_media_file": (io.BytesIO(_make_png_bytes((4, 5, 6))), "social.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(resp2.status_code, 302)

        pages = {row["page_title"]: row for row in crud.list_records("PageRecord")}
        self.assertEqual(pages["Launch Post"]["page_slug"], "launch-post")
        self.assertEqual(pages["Launch Post Duplicate"]["page_slug"], "launch-post-2")
        self.assertTrue(pages["Launch Post"]["page_featured_asset_fk"])
        self.assertTrue(pages["Launch Post Duplicate"]["page_og_asset_fk"])

        media_page = client.get("/media?domain=seo")
        self.assertEqual(media_page.status_code, 200)
        self.assertIn("seo/social.png", media_page.get_data(as_text=True))

        asset_resp = client.get("/media/asset/seo/social.png")
        self.assertEqual(asset_resp.status_code, 200)
        self.assertEqual(asset_resp.headers.get("X-Content-Type-Options"), "nosniff")
        asset_resp.close()


if __name__ == "__main__":
    unittest.main()

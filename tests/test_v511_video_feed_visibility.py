"""V511 Video Hub Feed Layout (Hero + 2x2 Paginated Grid), Feed Visibility, Per-Video Visibility & Editorial Featured Video tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_site_registry import SiteRegistryService
from src.services.svc_videos import VideoHubService
from src.web.app import create_app


class TestV511VideoFeedVisibility(unittest.TestCase):
    def _make_slot_paths(self, tmp_dir: str) -> CMSPaths:
        tmp_root = Path(tmp_dir)
        (tmp_root / "resources").symlink_to(
            Path(__file__).resolve().parent.parent / "resources",
            target_is_directory=True,
        )
        base_paths = CMSPaths.from_root(tmp_root)
        registry = SiteRegistryService(base_paths)
        registry.bootstrap_registry()
        return registry.resolve_startup_paths()

    def test_hero_latest_and_featured_with_2x2_paginated_grid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            slot_paths = self._make_slot_paths(tmp_dir)
            svc = VideoHubService(slot_paths)

            created_ids = []
            for idx in range(1, 7):
                vid = svc.create_video(
                    {
                        "video_form_full": "1",
                        "extmedia_title": f"Episode {idx}",
                        "extmedia_type": "youtube",
                        "extmedia_url": f"https://youtu.be/abc1234567{idx}",
                        "video_visibility": "public",
                        "is_featured": "1" if idx == 2 else "",
                        "show_description": "1",
                        "video_description": f"Episode {idx} notes.",
                    }
                )
                created_ids.append(vid)

            # Default mode: latest -> Episode 6 is top hero, remaining 5 paginate 4 on page 1 + 1 on page 2
            res = StaticSiteBuilder(slot_paths).build()
            self.assertTrue(res["ok"], res)
            build_dir = Path(res["build_dir"])
            feed_p1 = (build_dir / "videos" / "index.html").read_text(encoding="utf-8")
            feed_p2 = (build_dir / "videos" / "page" / "2" / "index.html").read_text(encoding="utf-8")

            self.assertIn("becss-video-hero", feed_p1)
            self.assertIn("becss-video-grid-2x2", feed_p1)
            self.assertIn("LATEST", feed_p1)
            self.assertIn("Episode 6", feed_p1)
            self.assertIn("page/2/index.html", feed_p1)
            self.assertIn("Videos - Page 2", feed_p2)
            self.assertNotIn("becss-video-hero", feed_p2)

            # Switch to Featured mode -> Episode 2 (flagged is_featured) becomes hero
            svc.save_feed_settings(
                {
                    "video_feed_public": "1",
                    "video_feed_hero_mode": "featured",
                    "video_feed_featured_uuid": "",
                }
            )
            res_feat = StaticSiteBuilder(slot_paths).build()
            self.assertTrue(res_feat["ok"], res_feat)
            feat_p1 = (Path(res_feat["build_dir"]) / "videos" / "index.html").read_text(encoding="utf-8")
            self.assertIn("FEATURED", feat_p1)
            self.assertIn("abc12345672", feat_p1)

    def test_disable_feed_and_per_video_visibility_with_editorial_featured_video(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            slot_paths = self._make_slot_paths(tmp_dir)
            svc = VideoHubService(slot_paths)
            crud = EntityCRUDService(slot_paths)

            pub_vid = svc.create_video(
                {
                    "video_form_full": "1",
                    "extmedia_title": "Public Release Video",
                    "extmedia_slug": "public-release-video",
                    "extmedia_type": "youtube",
                    "extmedia_url": "https://youtu.be/pub12345678",
                    "video_visibility": "public",
                    "show_description": "1",
                    "video_description": "Public video.",
                }
            )
            unlisted_vid = svc.create_video(
                {
                    "video_form_full": "1",
                    "extmedia_title": "Unlisted Demo Clip",
                    "extmedia_slug": "unlisted-demo-clip",
                    "extmedia_type": "direct",
                    "extmedia_url": "https://cdn.example.com/unlisted.mp4",
                    "video_visibility": "unlisted",
                    "show_description": "1",
                    "video_description": "Unlisted video.",
                }
            )
            private_vid = svc.create_video(
                {
                    "video_form_full": "1",
                    "extmedia_title": "Private Draft Video",
                    "extmedia_slug": "private-draft-video",
                    "extmedia_type": "youtube",
                    "extmedia_url": "https://youtu.be/prv12345678",
                    "video_visibility": "private",
                    "show_description": "1",
                    "video_description": "Private video.",
                }
            )

            # Hide public /videos/ feed while keeping video sourcing active on Editorial posts
            svc.save_feed_settings(
                {
                    "video_feed_public": "",
                    "video_feed_hero_mode": "latest",
                    "video_feed_featured_uuid": "",
                }
            )

            cats = crud.list_records("Category")
            post = crud.create_record(
                "PageRecord",
                {
                    "page_slug": "post-with-featured-video",
                    "page_title": "Post With Featured Video",
                    "page_type": "blog",
                    "page_cat_uuid_fk": cats[0]["record_uuid"],
                    "page_author_uuid_fk": None,
                    "page_featured_asset_fk": None,
                    "page_og_asset_fk": None,
                    "page_project_uuid_fk": None,
                    "page_template_key": "scaffold_blog_post.html",
                    "page_excerpt": "Editorial post embedding videos.",
                    "page_topical_links_json": "[]",
                    "page_featured_diagram_fk": "",
                    "page_status": "published",
                },
                body_markdown="Inline unlisted embed:\n\n[[video:unlisted-demo-clip]]\n\nBlocked private embed:\n\n[[video:private-draft-video]]",
                body_html="<p>Inline unlisted embed:</p><p>[[video:unlisted-demo-clip]]</p><p>[[video:private-draft-video]]</p>",
            )
            svc.set_editorial_featured_video(post["record_uuid"], pub_vid["record_uuid"])

            res = StaticSiteBuilder(slot_paths).build()
            self.assertTrue(res["ok"], res)
            build_dir = Path(res["build_dir"])

            # Feed is hidden; private page is NOT emitted; public & unlisted pages still exist
            self.assertFalse((build_dir / "videos" / "index.html").exists())
            self.assertFalse((build_dir / "videos" / "private-draft-video" / "index.html").exists())
            self.assertTrue((build_dir / "videos" / "public-release-video" / "index.html").exists())
            self.assertTrue((build_dir / "videos" / "unlisted-demo-clip" / "index.html").exists())

            # Editorial post shows compact Featured Video player + inline unlisted video, but NOT private video
            cat_slug = cats[0]["cat_slug"]
            post_html = (build_dir / "blog" / cat_slug / "post-with-featured-video" / "index.html").read_text(encoding="utf-8")
            self.assertIn("becss-editorial-featured-video", post_html)
            self.assertIn("pub12345678", post_html)
            self.assertIn("https://cdn.example.com/unlisted.mp4", post_html)
            self.assertNotIn("prv12345678", post_html)
            self.assertNotIn("videos/index.html", post_html)

    def test_admin_video_settings_and_editorial_featured_video_ui(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            slot_paths = self._make_slot_paths(tmp_dir)
            app = create_app(paths=CMSPaths.from_root(Path(tmp_dir)))
            app.config["TESTING"] = True
            client = app.test_client()

            vid_resp = client.get("/videos")
            self.assertEqual(vid_resp.status_code, 200)
            vid_html = vid_resp.get_data(as_text=True)
            self.assertIn("Feed Layout &amp; Public Visibility", vid_html)
            self.assertIn("Publish Public /videos/ Feed", vid_html)
            self.assertIn("Top Main Video Mode", vid_html)

            ed_resp = client.get("/editorial/new")
            self.assertEqual(ed_resp.status_code, 200)
            ed_html = ed_resp.get_data(as_text=True)
            self.assertIn("page_featured_video_fk", ed_html)
            self.assertIn("Featured Video (compact player on post)", ed_html)

    def test_youtube_media_asset_as_editorial_featured_video(self) -> None:
        from src.services.svc_media import MediaService

        with tempfile.TemporaryDirectory() as tmp_dir:
            slot_paths = self._make_slot_paths(tmp_dir)
            media_svc = MediaService(slot_paths)
            vid_svc = VideoHubService(slot_paths)
            crud = EntityCRUDService(slot_paths)

            reg = media_svc.register_external_url(
                "https://www.youtube.com/watch?v=ytMedia1234",
                title="YouTube Media Library Clip",
                domain="content",
                role="featured",
                media_type="youtube",
            )
            asset_uuid = reg["asset"]["record_uuid"]
            cats = crud.list_records("Category")
            post = crud.create_record(
                "PageRecord",
                {
                    "page_slug": "post-with-yt-media-asset",
                    "page_title": "Post With YT Media Asset",
                    "page_type": "blog",
                    "page_cat_uuid_fk": cats[0]["record_uuid"],
                    "page_author_uuid_fk": None,
                    "page_featured_asset_fk": None,
                    "page_og_asset_fk": None,
                    "page_project_uuid_fk": None,
                    "page_template_key": "scaffold_blog_post.html",
                    "page_excerpt": "Editorial post using a YouTube MediaAsset.",
                    "page_topical_links_json": "[]",
                    "page_featured_diagram_fk": "",
                    "page_status": "published",
                },
                body_markdown="Body text.",
                body_html="<p>Body text.</p>",
            )
            vid_svc.set_editorial_featured_video(post["record_uuid"], f"asset:{asset_uuid}")

            res = StaticSiteBuilder(slot_paths).build()
            self.assertTrue(res["ok"], res)
            cat_slug = cats[0]["cat_slug"]
            post_html = (Path(res["build_dir"]) / "blog" / cat_slug / "post-with-yt-media-asset" / "index.html").read_text(encoding="utf-8")
            self.assertIn("becss-editorial-featured-video", post_html)
            self.assertIn("youtube-nocookie.com/embed/ytMedia1234", post_html)

    def test_video_linked_to_project_and_project_owned_media_asset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            slot_paths = self._make_slot_paths(tmp_dir)
            vid_svc = VideoHubService(slot_paths)
            crud = EntityCRUDService(slot_paths)

            proj = crud.create_record(
                "ProjectShowcase",
                {
                    "project_slug": "demo-project",
                    "project_title": "Demo Project",
                    "project_status": "published",
                    "project_github_url": "",
                    "project_featured_asset_fk": None,
                    "project_spec_meta_json": "{}",
                },
            )
            vid = vid_svc.create_video(
                {
                    "video_form_full": "1",
                    "extmedia_title": "Project Demo Video",
                    "extmedia_slug": "project-demo-video",
                    "extmedia_type": "youtube",
                    "extmedia_url": "https://youtu.be/projVid1234",
                    "video_visibility": "public",
                    "video_project_uuid_fk": proj["record_uuid"],
                    "register_as_media_asset": "1",
                    "show_description": "1",
                    "video_description": "Project demo walkthrough.",
                }
            )
            self.assertEqual(vid["video_meta"]["project_uuid"], proj["record_uuid"])

            # Verify a project-owned MediaAsset was also created
            assets = crud.list_records("MediaAsset")
            proj_vid_assets = [
                asset_item for asset_item in assets
                if asset_item.get("asset_assoc_entity") == "ProjectShowcase"
                and asset_item.get("asset_assoc_uuid") == proj["record_uuid"]
                and asset_item.get("asset_media_type") == "youtube"
            ]
            self.assertEqual(len(proj_vid_assets), 1)

            res = StaticSiteBuilder(slot_paths).build()
            self.assertTrue(res["ok"], res)
            build_dir = Path(res["build_dir"])
            proj_html = (build_dir / "projects" / "demo-project" / "index.html").read_text(encoding="utf-8")
            vid_html = (build_dir / "videos" / "project-demo-video" / "index.html").read_text(encoding="utf-8")
            self.assertIn("Project Videos", proj_html)
            self.assertIn("youtube-nocookie.com/embed/projVid1234", proj_html)
            self.assertIn("Demo Project", vid_html)



    def test_redteam_private_video_no_project_leak_and_url_smuggling_blocked(self) -> None:
        from src.services.svc_media import MediaService

        with tempfile.TemporaryDirectory() as tmp_dir:
            slot_paths = self._make_slot_paths(tmp_dir)
            vid_svc = VideoHubService(slot_paths)
            media_svc = MediaService(slot_paths)
            crud = EntityCRUDService(slot_paths)

            proj = crud.create_record(
                "ProjectShowcase",
                {
                    "project_slug": "sec-proj",
                    "project_title": "Security Project",
                    "project_status": "published",
                    "project_github_url": "",
                    "project_featured_asset_fk": None,
                    "project_spec_meta_json": "{}",
                },
            )
            vid_svc.create_video(
                {
                    "video_form_full": "1",
                    "extmedia_title": "PRIVATE_CANARY_TITLE",
                    "extmedia_slug": "private-canary-slug",
                    "extmedia_type": "youtube",
                    "extmedia_url": "https://youtu.be/privCanary9",
                    "video_visibility": "private",
                    "video_project_uuid_fk": proj["record_uuid"],
                    "register_as_media_asset": "1",
                    "show_description": "1",
                    "video_description": "Should never leak.",
                }
            )
            res = StaticSiteBuilder(slot_paths).build()
            self.assertTrue(res["ok"], res)
            build_dir = Path(res["build_dir"])
            for artifact in build_dir.rglob("*"):
                if artifact.is_file() and artifact.suffix in (".html", ".xml", ".json", ".txt"):
                    content = artifact.read_text(encoding="utf-8", errors="ignore")
                    self.assertNotIn("PRIVATE_CANARY_TITLE", content, str(artifact))
                    self.assertNotIn("privCanary9", content, str(artifact))

            with self.assertRaises(ValueError):
                vid_svc.create_video(
                    {
                        "video_form_full": "1",
                        "extmedia_title": "Userinfo Smuggle",
                        "extmedia_type": "youtube",
                        "extmedia_url": "https://evil.com@youtube.com/watch?v=dQw4w9WgXcQ",
                    }
                )
            with self.assertRaises(ValueError):
                vid_svc.create_video(
                    {
                        "video_form_full": "1",
                        "extmedia_title": "Quote Smuggle",
                        "extmedia_type": "direct",
                        "extmedia_url": 'https://example.com/v.mp4" onerror="alert(1)',
                    }
                )
            with self.assertRaises(ValueError):
                media_svc.register_external_url('https://example.com/v.mp4" onerror="alert(1)', domain="content")



    def test_hostile_public_to_private_flip_blocks_project_and_editorial_media_assets(self) -> None:
        from src.domain.dom_security import sanitize_embed_url, sanitize_url

        self.assertEqual(sanitize_url('https://evil.com/path" onclick="alert(1)', default=""), "")
        self.assertEqual(
            sanitize_embed_url('https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ" onload="alert(1)', default=""),
            "",
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            slot_paths = self._make_slot_paths(tmp_dir)
            vid_svc = VideoHubService(slot_paths)
            crud = EntityCRUDService(slot_paths)

            proj = crud.create_record(
                "ProjectShowcase",
                {
                    "project_slug": "flip-proj",
                    "project_title": "Flip Project",
                    "project_status": "published",
                    "project_github_url": "",
                    "project_featured_asset_fk": None,
                    "project_spec_meta_json": "{}",
                },
            )
            vid = vid_svc.create_video(
                {
                    "video_form_full": "1",
                    "extmedia_title": "FLIP_CANARY_TITLE",
                    "extmedia_slug": "flip-canary",
                    "extmedia_type": "youtube",
                    "extmedia_url": "https://youtu.be/flipPriv999",
                    "video_visibility": "public",
                    "video_project_uuid_fk": proj["record_uuid"],
                    "register_as_media_asset": "1",
                }
            )
            assets = [
                item for item in crud.list_records("MediaAsset")
                if "flipPriv999" in str(item.get("asset_filename") or "")
            ]
            self.assertEqual(len(assets), 1)
            cats = crud.list_records("Category")
            post = crud.create_record(
                "PageRecord",
                {
                    "page_slug": "flip-post",
                    "page_title": "Flip Post",
                    "page_type": "blog",
                    "page_cat_uuid_fk": cats[0]["record_uuid"],
                    "page_author_uuid_fk": None,
                    "page_featured_asset_fk": None,
                    "page_og_asset_fk": None,
                    "page_project_uuid_fk": proj["record_uuid"],
                    "page_template_key": "scaffold_blog_post.html",
                    "page_excerpt": "Flip test.",
                    "page_topical_links_json": "[]",
                    "page_featured_diagram_fk": "",
                    "page_status": "published",
                },
                body_markdown="Body.",
                body_html="<p>Body.</p>",
            )
            vid_svc.set_editorial_featured_video(post["record_uuid"], f"asset:{assets[0]['record_uuid']}")

            vid_svc.update_video(
                vid["record_uuid"],
                {
                    "video_form_full": "1",
                    "extmedia_title": "FLIP_CANARY_TITLE",
                    "extmedia_slug": "flip-canary",
                    "extmedia_type": "youtube",
                    "extmedia_url": "https://youtu.be/flipPriv999",
                    "video_visibility": "private",
                    "video_project_uuid_fk": proj["record_uuid"],
                },
            )
            res = StaticSiteBuilder(slot_paths).build()
            self.assertTrue(res["ok"], res)
            build_dir = Path(res["build_dir"])
            for artifact in build_dir.rglob("*"):
                if artifact.is_file() and artifact.suffix in (".html", ".xml", ".json", ".txt"):
                    content = artifact.read_text(encoding="utf-8", errors="ignore")
                    self.assertNotIn("FLIP_CANARY_TITLE", content, str(artifact))
                    self.assertNotIn("flipPriv999", content, str(artifact))


if __name__ == "__main__":
    unittest.main()

"""V510 / PKG178 Video Hub Regression Suite (YouTube, Direct, X/Twitter, Tags & Tabbed Video Pages)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.domain.dom_videos import (
    extract_youtube_video_id,
    generate_auto_video_description,
    normalize_video_tags,
    parse_twitter_video_url,
    resolve_video_source_payload,
)
from src.infra.inf_paths import CMSPaths
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_site_registry import SiteRegistryService
from src.services.svc_videos import VideoHubService
from src.web.app import create_app

ROOT = Path(__file__).resolve().parents[1]


class TestV510VideoHub(unittest.TestCase):
    def test_agents_md_opens_videos_taxonomy(self) -> None:
        agents_text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("`videos`", agents_text)
        self.assertIn("bp_video_hub.py", agents_text)

    def test_youtube_direct_and_twitter_source_resolution(self) -> None:
        self.assertEqual(extract_youtube_video_id("https://youtu.be/dQw4w9WgXcQ"), "dQw4w9WgXcQ")
        self.assertEqual(extract_youtube_video_id("https://www.youtube.com/shorts/dQw4w9WgXcQ"), "dQw4w9WgXcQ")

        yt_payload = resolve_video_source_payload("youtube", "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(yt_payload["extmedia_url"], "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ")

        tw_url, tw_handle, tw_status = parse_twitter_video_url("https://twitter.com/boehnenelton/status/123456789012345")
        self.assertEqual(tw_url, "https://x.com/boehnenelton/status/123456789012345")
        self.assertEqual(tw_handle, "boehnenelton")
        self.assertEqual(tw_status, "123456789012345")

        direct_local = resolve_video_source_payload("direct", "", local_asset_filename="demo_clip.mp4")
        self.assertEqual(direct_local["extmedia_url"], "local:demo_clip.mp4")

        with self.assertRaises(ValueError):
            resolve_video_source_payload("twitter", "https://evil.example.com/user/status/123456")

    def test_tags_and_auto_description_generation(self) -> None:
        tags = normalize_video_tags("Python, architecture, python, BEJSON 105,  ")
        self.assertEqual(tags, ["Python", "architecture", "BEJSON 105"])
        auto_desc = generate_auto_video_description("Release Walkthrough", "youtube", tags, "04:15")
        self.assertIn("Release Walkthrough", auto_desc)
        self.assertIn("YouTube", auto_desc)
        self.assertIn("04:15", auto_desc)
        self.assertIn("BEJSON 105", auto_desc)

    def test_video_service_crud_and_optional_tabs_build(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            (tmp_root / "resources").symlink_to(Path(__file__).resolve().parent.parent / "resources", target_is_directory=True)
            base_paths = CMSPaths.from_root(tmp_root)
            registry = SiteRegistryService(base_paths)
            registry.bootstrap_registry()
            slot_paths = registry.resolve_startup_paths()
            svc = VideoHubService(slot_paths)

            yt_vid = svc.create_video(
                {
                    "video_form_full": "1",
                    "extmedia_title": "IntegrityCMS V510 Tour",
                    "extmedia_type": "youtube",
                    "extmedia_url": "https://youtu.be/dQw4w9WgXcQ",
                    "extmedia_duration_sec": "185",
                    "video_tags": "cms, youtube, walkthrough",
                    "show_description": "1",
                    "auto_generate_description": "1",
                    "show_transcript": "1",
                    "show_details": "1",
                    "video_description": "",
                    "video_transcript": "00:00 IntegrityCMS V510 walkthrough begins.\n00:30 Video Hub overview.",
                }
            )
            tw_vid = svc.create_video(
                {
                    "video_form_full": "1",
                    "extmedia_title": "X Release Clip",
                    "extmedia_type": "twitter",
                    "extmedia_url": "https://x.com/boehnenelton/status/98765432109876",
                    "video_tags": "x, clip",
                    "show_description": "1",
                    "show_transcript": "",
                    "show_details": "1",
                    "video_description": "Custom X video clip description.",
                }
            )
            direct_vid = svc.create_video(
                {
                    "video_form_full": "1",
                    "extmedia_title": "Direct MP4 Demo",
                    "extmedia_type": "direct",
                    "extmedia_url": "https://cdn.example.com/demo.mp4",
                    "video_tags": "mp4, direct",
                    "show_description": "1",
                    "show_transcript": "0",
                    "show_details": "1",
                    "video_description": "Self-hosted MP4 clip.",
                }
            )

            self.assertEqual(len(svc.list_videos()), 3)
            self.assertEqual(len(svc.list_videos(source_filter="twitter")), 1)
            self.assertEqual(len(svc.list_videos(tag_filter="walkthrough")), 1)

            build_res = StaticSiteBuilder(slot_paths).build()
            self.assertTrue(build_res["ok"], build_res)
            build_dir = Path(build_res["build_dir"])
            yt_html = (build_dir / "videos" / yt_vid["extmedia_slug"] / "index.html").read_text(encoding="utf-8")
            self.assertIn("youtube-nocookie.com/embed/dQw4w9WgXcQ", yt_html)
            self.assertIn("data-becss-project-tabs", yt_html)
            self.assertIn('data-becss-tab-target="description"', yt_html)
            self.assertIn('data-becss-tab-target="transcript"', yt_html)
            self.assertIn("00:00 IntegrityCMS V510 walkthrough begins.", yt_html)
            self.assertIn("#walkthrough", yt_html)

            tw_html = (build_dir / "videos" / tw_vid["extmedia_slug"] / "index.html").read_text(encoding="utf-8")
            self.assertIn("Watch Video on X / Twitter", tw_html)
            self.assertNotIn('data-becss-tab-target="transcript"', tw_html)

            direct_html = (build_dir / "videos" / direct_vid["extmedia_slug"] / "index.html").read_text(encoding="utf-8")
            self.assertIn("<video ", direct_html)
            self.assertIn("https://cdn.example.com/demo.mp4", direct_html)

    def test_video_hub_admin_routes_render_three_import_sections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            app = create_app(CMSPaths.from_root(Path(tmp_dir)))
            app.config["TESTING"] = True
            client = app.test_client()

            resp = client.get("/videos")
            self.assertEqual(resp.status_code, 200)
            html_body = resp.get_data(as_text=True)
            self.assertIn("YouTube Import", html_body)
            self.assertIn("Direct Video Import", html_body)
            self.assertIn("X / Twitter Link Import", html_body)
            self.assertNotIn('type="file"', html_body)

            new_resp = client.get("/videos/new?source=twitter")
            self.assertEqual(new_resp.status_code, 200)
            new_html = new_resp.get_data(as_text=True)
            self.assertIn("Enable Description Tab", new_html)
            self.assertIn("Auto-Generate Description if Blank", new_html)
            self.assertIn("Enable Transcript Tab", new_html)
            self.assertIn("Enable Details &amp; Source Tab", new_html)

    def test_video_update_and_delete_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            base_paths = CMSPaths.from_root(Path(tmp_dir))
            registry = SiteRegistryService(base_paths)
            registry.bootstrap_registry()
            slot_paths = registry.resolve_startup_paths()
            svc = VideoHubService(slot_paths)

            created = svc.create_video(
                {
                    "extmedia_title": "Original Video",
                    "extmedia_type": "youtube",
                    "extmedia_url": "https://youtu.be/dQw4w9WgXcQ",
                }
            )
            updated = svc.update_video(
                created["record_uuid"],
                {
                    "video_form_full": "1",
                    "extmedia_title": "Updated Video Title",
                    "extmedia_type": "youtube",
                    "extmedia_url": "https://youtu.be/dQw4w9WgXcQ",
                    "video_tags": "updated, v510",
                    "show_description": "1",
                    "show_transcript": "1",
                    "video_description": "Updated description.",
                    "video_transcript": "Line 1 transcript.",
                },
            )
            self.assertEqual(updated["extmedia_title"], "Updated Video Title")
            fetched = svc.get_video(created["record_uuid"])
            self.assertIsNotNone(fetched)
            self.assertEqual(fetched["video_meta"]["tags"], ["updated", "v510"])
            self.assertTrue(fetched["video_meta"]["show_transcript"])
            self.assertTrue(svc.delete_video(created["record_uuid"]))
            self.assertIsNone(svc.get_video(created["record_uuid"]))


if __name__ == "__main__":
    unittest.main()

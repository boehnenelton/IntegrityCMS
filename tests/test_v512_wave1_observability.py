"""V512 Wave 1 Silent-Failure Observability & Atomic Rollback regression tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.domain.dom_home_widgets import parse_widget_json
from src.domain.dom_projects import parse_project_meta
from src.domain.dom_videos import (
    decode_video_metadata,
    expand_video_shortcodes,
    parse_editorial_featured_videos,
)
from src.domain.dom_widgets import parse_widget_settings
from src.infra.inf_paths import CMSPaths
from src.services.svc_build_assets import copy_storage_assets_and_favicon
from src.services.svc_build_feeds import render_author_links
from src.services.svc_site_registry import SiteRegistryService
from src.services.svc_videos import VideoHubService


class TestV512Wave1Observability(unittest.TestCase):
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

    def test_malformed_json_parsers_emit_warnings(self) -> None:
        with self.assertLogs("src.domain.dom_videos", level="WARNING"):
            res = decode_video_metadata({"body_markdown": "{bad json"})
            self.assertEqual(res["description"], "{bad json")
        with self.assertLogs("src.domain.dom_videos", level="WARNING"):
            self.assertEqual(parse_editorial_featured_videos("{bad json"), {})
        with self.assertLogs("src.domain.dom_projects", level="WARNING"):
            meta = parse_project_meta("{bad json")
            self.assertEqual(meta["stats"], {})
        with self.assertLogs("src.domain.dom_home_widgets", level="WARNING"):
            self.assertEqual(parse_widget_json("{bad json", {"key": "val"}), {"key": "val"})
        with self.assertLogs("src.domain.dom_widgets", level="WARNING"):
            self.assertIsInstance(parse_widget_settings({"widget_cfg_social_strip": "{bad"}, "social_strip"), dict)
        with self.assertLogs("src.services.svc_build_feeds", level="WARNING"):
            self.assertEqual(render_author_links("{bad json"), "")

    def test_expand_video_shortcodes_records_unresolved_slugs(self) -> None:
        unresolved: list[str] = []
        with self.assertLogs("src.domain.dom_videos", level="WARNING"):
            rendered = expand_video_shortcodes(
                "<p>Before [[video:missing-clip]] after</p>",
                videos_by_slug={},
                unresolved_sink=unresolved,
            )
        self.assertEqual(unresolved, ["missing-clip"])
        self.assertNotIn("[[video:missing-clip]]", rendered)

    def test_copy_favicon_logs_warning_on_unconfined_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            slot_paths = self._make_slot_paths(tmp_dir)
            out_root = Path(tmp_dir) / "out"
            out_assets = out_root / "assets"
            out_assets.mkdir(parents=True, exist_ok=True)
            with self.assertLogs("src.services.svc_build_assets", level="WARNING"):
                copy_storage_assets_and_favicon(
                    slot_paths,
                    out_root,
                    out_assets,
                    [{"asset_role": "favicon", "asset_filename": "../../etc/passwd"}],
                )

    def test_dual_write_failure_sets_media_asset_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            slot_paths = self._make_slot_paths(tmp_dir)
            vid_svc = VideoHubService(slot_paths)
            with patch("src.services.svc_videos.MediaService.register_external_url", side_effect=OSError("disk full")):
                with self.assertLogs("src.services.svc_videos", level="WARNING"):
                    created = vid_svc.create_video(
                        {
                            "video_form_full": "1",
                            "extmedia_title": "Dual Write Test",
                            "extmedia_type": "youtube",
                            "extmedia_url": "https://youtu.be/dualWarn123",
                            "video_visibility": "public",
                            "register_as_media_asset": "1",
                        }
                    )
            self.assertIn("media_asset_warning", created)
            self.assertIn("disk full", created["media_asset_warning"])

    def test_project_media_rollback_uses_atomic_write(self) -> None:
        src = Path("src/services/svc_projects.py").read_text(encoding="utf-8")
        self.assertNotIn("target_path.write_bytes(prev_bytes)", src)
        self.assertIn("write_bytes_atomic(target_path, prev_bytes)", src)


if __name__ == "__main__":
    unittest.main()

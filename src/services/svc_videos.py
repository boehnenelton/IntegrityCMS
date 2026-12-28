# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Application Service: Video Hub CRUD, source-type validation (YouTube,
Direct Video, X / Twitter), tags, optional Description/Transcript/Details tabs,
and MediaPlaylist orchestration.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations
import logging

import json
from typing import Any, Dict, List, Optional, Tuple

from src.domain.dom_security import safe_int, sanitize_slug
from src.domain.dom_gallery import is_image_album_body
from src.domain.dom_videos import (
    decode_video_metadata,
    encode_video_metadata,
    generate_auto_video_description,
    normalize_video_hero_mode,
    normalize_video_source_type,
    normalize_video_tags,
    normalize_video_visibility,
    parse_editorial_featured_videos,
    resolve_video_source_payload,
)
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_media import MediaService
from src.infra.inf_schema_fields import FIELDS


LOGGER = logging.getLogger(__name__)

from src.domain.dom_security import is_form_checked as _is_checked


class VideoHubService:
    """Tier 4 service managing ExternalMedia video pages and MediaPlaylists."""

    def __init__(self, paths: CMSPaths) -> None:
        """Initialize VideoHubService."""
        self.paths = paths
        self.crud = EntityCRUDService(paths)

    def _resolve_local_asset_filename(self, asset_uuid: str) -> str:
        """Resolve an uploaded MediaAsset UUID to its stored filename."""
        if not asset_uuid:
            return ""
        asset_row = self.crud.get_record("MediaAsset", asset_uuid)
        return str((asset_row or {}).get(FIELDS.ASSET_FILENAME) or "").strip()

    def list_videos(
        self,
        source_filter: Optional[str] = None,
        tag_filter: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """List all ExternalMedia videos hydrated with decoded metadata."""
        rows = self.crud.list_records("ExternalMedia")
        hydrated: List[Dict[str, Any]] = []
        norm_source = normalize_video_source_type(source_filter) if source_filter else None
        norm_tag = str(tag_filter or "").strip().lower()

        for row in rows:
            meta = decode_video_metadata(self.crud.read_body(row[FIELDS.RECORD_UUID]))
            item = dict(row)
            item["video_meta"] = meta
            row_source = normalize_video_source_type(row.get(FIELDS.EXTMEDIA_TYPE))
            if norm_source and row_source != norm_source:
                continue
            if norm_tag and norm_tag not in [tag_val.lower() for tag_val in meta.get("tags") or []]:
                continue
            hydrated.append(item)
        return hydrated

    def get_video(self, record_uuid: str) -> Optional[Dict[str, Any]]:
        """Return a single ExternalMedia record hydrated with video_meta."""
        row = self.crud.get_record("ExternalMedia", record_uuid)
        if not row:
            return None
        item = dict(row)
        item["video_meta"] = decode_video_metadata(self.crud.read_body(record_uuid))
        return item

    @staticmethod
    def _resolve_tab_flags(form_data: Dict[str, Any]) -> Tuple[bool, bool, bool, bool]:
        """Resolve optional tab checkboxes with sensible defaults for minimal quick-add forms."""
        flag_keys = (
            "show_description",
            "auto_generate_description",
            "show_transcript",
            "show_details",
            "video_form_full"
        )
        if not any(flag_key in form_data for flag_key in flag_keys):
            return True, True, False, True
        return (
            _is_checked(form_data, "show_description", default=False),
            _is_checked(form_data, "auto_generate_description", default=False),
            _is_checked(form_data, "show_transcript", default=False),
            _is_checked(form_data, "show_details", default=False),
        )

    def _build_record_and_meta(self, form_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Validate form fields and assemble ExternalMedia row fields + video_meta."""
        title = str(form_data.get(FIELDS.EXTMEDIA_TITLE) or "").strip()
        if not title:
            raise ValueError("Video title is required.")

        source_type = normalize_video_source_type(form_data.get(FIELDS.EXTMEDIA_TYPE))
        local_asset_fk = str(form_data.get("local_asset_fk") or "").strip()
        local_filename = self._resolve_local_asset_filename(local_asset_fk)
        source_payload = resolve_video_source_payload(
            source_type=source_type,
            raw_url=str(form_data.get(FIELDS.EXTMEDIA_URL) or ""),
            local_asset_filename=local_filename,
        )

        dur_sec = max(0, safe_int(form_data.get(FIELDS.EXTMEDIA_DURATION_SEC), 0))
        mins, secs = divmod(dur_sec, 60)
        duration_formatted = f"{mins:02d}:{secs:02d}"
        tags = normalize_video_tags(form_data.get("video_tags"))
        show_description, auto_gen, show_transcript, show_details = self._resolve_tab_flags(form_data)

        description = str(form_data.get("video_description") or "").strip()
        if not description and auto_gen:
            description = generate_auto_video_description(
                title=title,
                source_type=source_payload[FIELDS.EXTMEDIA_TYPE],
                tags=tags,
                duration_formatted=duration_formatted,
                author_handle=source_payload["author_handle"],
            )

        record_fields = {
            "extmedia_slug": sanitize_slug(str(form_data.get(FIELDS.EXTMEDIA_SLUG) or "").strip() or title),
            "extmedia_title": title,
            "extmedia_type": source_payload[FIELDS.EXTMEDIA_TYPE],
            "extmedia_url": source_payload[FIELDS.EXTMEDIA_URL],
            "extmedia_duration_sec": dur_sec,
            "extmedia_duration_formatted": duration_formatted,
            "extmedia_cat_uuid_fk": str(form_data.get(FIELDS.EXTMEDIA_CAT_UUID_FK) or "").strip() or None,
            "extmedia_thumb_asset_fk": str(form_data.get(FIELDS.EXTMEDIA_THUMB_ASSET_FK) or "").strip() or None,
        }
        video_meta = {
            "description": description,
            "transcript": str(form_data.get("video_transcript") or "").strip(),
            "tags": tags,
            "show_description": show_description,
            "auto_generate_description": auto_gen,
            "show_transcript": show_transcript,
            "show_details": show_details,
            "source_url": source_payload["source_url"],
            "author_handle": source_payload["author_handle"],
            "status_id": source_payload["status_id"],
            "local_asset_fk": local_asset_fk,
            "visibility": normalize_video_visibility(form_data.get("video_visibility")),
            "is_featured": _is_checked(form_data, "is_featured", default=False),
            "project_uuid": str(form_data.get("video_project_uuid_fk") or "").strip(),
        }
        return record_fields, video_meta

    def _maybe_register_media_asset(
        self,
        form_data: Dict[str, Any],
        record_uuid: str,
        record_fields: Dict[str, Any],
        video_meta: Dict[str, Any],
    ) -> Optional[str]:
        """Optionally register a YouTube or Direct HTTPS video as a MediaAsset (owned by linked project if set)."""
        if not _is_checked(form_data, "register_as_media_asset", default=False):
            return None
        if str(video_meta.get("visibility") or "public").strip().lower() == "private":
            return None
        src_type = str(record_fields.get(FIELDS.EXTMEDIA_TYPE) or "")
        src_url = str(video_meta.get("source_url") or record_fields.get(FIELDS.EXTMEDIA_URL) or "").strip()
        if src_type not in ("youtube", "direct") or not src_url.lower().startswith("https://"):
            return None
        proj_uuid = str(video_meta.get(FIELDS.PROJECT_UUID) or "").strip()
        try:
            MediaService(self.paths).register_external_url(
                src_url,
                title=str(record_fields.get(FIELDS.EXTMEDIA_TITLE) or "Video"),
                domain="content",
                role="featured" if video_meta.get("is_featured") else "unassigned",
                media_type="youtube" if src_type == "youtube" else "video",
                assoc_entity="ProjectShowcase" if proj_uuid else "ExternalMedia",
                assoc_uuid=proj_uuid or record_uuid,
            )
            return None
        except (OSError, ValueError) as exc:
            warning_msg = f"Video saved, but MediaAsset registration failed: {exc}"
            LOGGER.warning("Partial dual-store write for video %s: %s", record_uuid, exc)
            return warning_msg

    def create_video(self, form_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new ExternalMedia video record and persist its tabbed metadata body."""
        with self.crud.db.write_lock():
            record_fields, video_meta = self._build_record_and_meta(form_data)
            created = self.crud.create_record(
                "ExternalMedia",
                record_fields,
                body_markdown=encode_video_metadata(video_meta),
                body_html="",
            )
            media_warning = self._maybe_register_media_asset(
                form_data,
                created[FIELDS.RECORD_UUID],
                record_fields,
                video_meta
            )
            if media_warning:
                created["media_asset_warning"] = media_warning
            created["video_meta"] = video_meta
            return created

    def update_video(self, record_uuid: str, form_data: Dict[str, Any]) -> Dict[str, Any]:
        """Update an existing ExternalMedia video record and its metadata body."""
        with self.crud.db.write_lock():
            record_fields, video_meta = self._build_record_and_meta(form_data)
            updated = self.crud.update_record(
                "ExternalMedia",
                record_uuid,
                record_fields,
                body_markdown=encode_video_metadata(video_meta),
                body_html="",
            )
            media_warning = self._maybe_register_media_asset(form_data, record_uuid, record_fields, video_meta)
            if media_warning:
                updated["media_asset_warning"] = media_warning
            updated["video_meta"] = video_meta
            return updated

    def _cleanup_video_references_unlocked(self, record_uuid: str) -> None:
        """Strip a deleted ExternalMedia UUID from playlists and SiteConfig pointers."""
        cfg_updates: Dict[str, str] = {}
        cfg = self.crud.get_site_config_map()
        if str(cfg.get("video_feed_featured_uuid") or "").strip() == record_uuid:
            cfg_updates["video_feed_featured_uuid"] = ""
        feat_map = parse_editorial_featured_videos(cfg.get("editorial_featured_videos_json"))
        cleaned_map = {page_uid: vid_uid for page_uid, vid_uid in feat_map.items() if vid_uid != record_uuid}
        if len(cleaned_map) != len(feat_map):
            cfg_updates["editorial_featured_videos_json"] = json.dumps(cleaned_map, ensure_ascii=False)
        if cfg_updates:
            self.crud.set_site_configs(cfg_updates, group="video_hub")

        for playlist_row in self.list_playlists():
            try:
                uuids = json.loads(str(playlist_row.get(FIELDS.PLAYLIST_EXTMEDIA_UUIDS_JSON) or "[]"))
            except (ValueError, TypeError):
                continue
            if isinstance(uuids, list) and record_uuid in uuids:
                remaining = [uid for uid in uuids if uid != record_uuid]
                self.crud.update_record(
                    "MediaPlaylist",
                    playlist_row[FIELDS.RECORD_UUID],
                    {"playlist_extmedia_uuids_json": json.dumps(remaining)},
                )

    def delete_video(self, record_uuid: str) -> bool:
        """Delete an ExternalMedia record, its ContentBody, and dangling playlist/config references."""
        with self.crud.db.write_lock():
            deleted = self.crud.delete_record("ExternalMedia", record_uuid)
            if deleted:
                self._cleanup_video_references_unlocked(record_uuid)
            return deleted

    def get_feed_settings(self) -> Dict[str, Any]:
        """Return Video Hub public feed visibility and hero selection settings from SiteConfig."""
        cfg = self.crud.get_site_config_map()
        feed_public = str(cfg.get("video_feed_public", "true")).strip().lower() not in ("0", "false", "no", "off")
        hero_mode = normalize_video_hero_mode(cfg.get("video_feed_hero_mode", "latest"))
        featured_uuid = str(cfg.get("video_feed_featured_uuid") or "").strip()
        return {
            "video_feed_public": feed_public,
            "video_feed_hero_mode": hero_mode,
            "video_feed_featured_uuid": featured_uuid,
        }

    def save_feed_settings(self, form_data: Dict[str, Any]) -> Dict[str, Any]:
        """Persist Video Hub public feed toggle, hero mode (latest/featured), and pinned video."""
        feed_public = _is_checked(form_data, "video_feed_public", default=False)
        hero_mode = normalize_video_hero_mode(form_data.get("video_feed_hero_mode", "latest"))
        featured_uuid = str(form_data.get("video_feed_featured_uuid") or "").strip()
        self.crud.set_site_configs(
            {
                "video_feed_public": "true" if feed_public else "false",
                "video_feed_hero_mode": hero_mode,
                "video_feed_featured_uuid": featured_uuid,
            },
            group="video_hub",
        )
        return {
            "video_feed_public": feed_public,
            "video_feed_hero_mode": hero_mode,
            "video_feed_featured_uuid": featured_uuid,
        }

    def get_editorial_featured_video_map(self) -> Dict[str, str]:
        """Return the {page_uuid: video_uuid} mapping for editorial featured videos."""
        cfg = self.crud.get_site_config_map()
        return parse_editorial_featured_videos(cfg.get("editorial_featured_videos_json"))

    def get_editorial_featured_video(self, page_uuid: str) -> str:
        """Return the attached ExternalMedia UUID for a PageRecord, or empty string."""
        return self.get_editorial_featured_video_map().get(str(page_uuid or "").strip(), "")

    def set_editorial_featured_video(self, page_uuid: str, video_uuid: Optional[str]) -> None:
        """Attach or clear a featured ExternalMedia video on an Editorial PageRecord atomically."""
        clean_page = str(page_uuid or "").strip()
        if not clean_page:
            return
        with self.crud.db.write_lock():
            mapping = self.get_editorial_featured_video_map()
            clean_video = str(video_uuid or "").strip()
            if clean_video:
                mapping[clean_page] = clean_video
            else:
                mapping.pop(clean_page, None)
            self.crud.set_site_config(
                "editorial_featured_videos_json",
                json.dumps(mapping, ensure_ascii=False),
                group="video_hub",
            )

    def list_playlists(self) -> List[Dict[str, Any]]:
        """Return all Video Hub MediaPlaylist records (excluding Image Gallery albums)."""
        return [
            row
            for row in self.crud.list_records("MediaPlaylist")
            if not is_image_album_body(self.crud.read_body(row[FIELDS.RECORD_UUID]))
        ]

    def create_playlist(self, form_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new MediaPlaylist record."""
        title = str(form_data.get(FIELDS.PLAYLIST_TITLE) or "").strip()
        if not title:
            raise ValueError("Playlist title is required.")
        raw_uuids = str(form_data.get("playlist_extmedia_uuids") or "")
        uuids = [item.strip() for item in raw_uuids.split(",") if item.strip()]
        with self.crud.db.write_lock():
            return self.crud.create_record(
                "MediaPlaylist",
                {
                    "playlist_slug": sanitize_slug(title),
                    "playlist_title": title,
                    "playlist_desc": str(form_data.get(FIELDS.PLAYLIST_DESC) or "").strip(),
                    "playlist_extmedia_uuids_json": json.dumps(uuids),
                },
            )

    def delete_playlist(self, record_uuid: str) -> bool:
        """Delete a Video Hub MediaPlaylist record, refusing Image Gallery albums."""
        with self.crud.db.write_lock():
            row = self.crud.get_record("MediaPlaylist", record_uuid)
            if not row or is_image_album_body(self.crud.read_body(record_uuid)):
                return False
            return self.crud.delete_record("MediaPlaylist", record_uuid)

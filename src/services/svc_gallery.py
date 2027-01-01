# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Application Service: Image Gallery Taxonomy, ImgBB Upload & Tracking,
Editorial/Project Asset Assignment, and Album Creation (from External Links or File Imports).
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import hashlib
from pathlib import Path
import io
import mimetypes
from PIL import Image

from src.domain.dom_gallery import (
    DEFAULT_UNSORTED_ALBUM_SLUG,
    DEFAULT_UNSORTED_ALBUM_TITLE,
    decode_album_metadata,
    decode_image_metadata,
    encode_album_metadata,
    encode_image_metadata,
    image_slug_for_asset,
    is_image_album_body,
    normalize_gallery_hero_mode,
    normalize_gallery_source_mode,
    normalize_gallery_tags,
    normalize_gallery_visibility,
    parse_bulk_image_urls,
    validate_external_image_url,
)
from src.domain.dom_security import sanitize_filename_stem, safe_int, sanitize_slug
from src.infra.inf_paths import CMSPaths, write_bytes_atomic
from src.infra.inf_time import utc_now_iso
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_file_picker import resolve_picker_token, resolve_picker_tokens
from src.services.svc_imgbb import resolve_imgbb_api_key, upload_bytes_to_imgbb, upload_url_to_imgbb
from src.services.svc_media import (
    ALLOWED_RASTER_EXTENSIONS,
    MediaService,
    generate_thumbnail,
    thumbnail_filename,
    validate_media_upload,
)
from src.infra.inf_schema_fields import FIELDS

LOGGER = logging.getLogger(__name__)


from src.domain.dom_security import is_form_checked as _is_checked


def _format_aspect_ratio(width: int, height: int) -> str:
    """Return a clean aspect ratio label from pixel dimensions."""
    if width <= 0 or height <= 0:
        return "auto"
    ratio = width / float(height)
    if abs(ratio - 16 / 9) < 0.08:
        return "16:9"
    if abs(ratio - 4 / 3) < 0.08:
        return "4:3"
    if abs(ratio - 1.0) < 0.06:
        return "1:1"
    return f"{width}x{height}"


class ImageGalleryService:
    """Tier 4 service managing tracked ImgBB/gallery images and Image Albums."""

    def __init__(self, paths: CMSPaths) -> None:
        """Initialize ImageGalleryService."""
        self.paths = paths
        self.crud = EntityCRUDService(paths)
        self.media = MediaService(paths)

    # ------------------------------------------------------------------
    # Feed & ImgBB Settings
    # ------------------------------------------------------------------
    def get_gallery_settings(self) -> Dict[str, Any]:
        """Return public gallery feed settings and ImgBB configuration status."""
        cfg = self.crud.get_site_config_map()
        resolved_key = resolve_imgbb_api_key(cfg)
        return {
            "gallery_feed_public": str(cfg.get(
                "gallery_feed_public",
                "true"
            )).strip().lower() not in ("false", "0", "no", "off"),
            "gallery_feed_hero_mode": normalize_gallery_hero_mode(cfg.get("gallery_feed_hero_mode")),
            "gallery_feed_featured_uuid": str(cfg.get("gallery_feed_featured_uuid") or "").strip(),
            "imgbb_api_key_ref": str(cfg.get("imgbb_api_key_ref") or "ENV:IMGBB_API_KEY").strip(),
            "imgbb_default_expiration": max(0, safe_int(cfg.get("imgbb_default_expiration"), 0)),
            "imgbb_configured": bool(resolved_key),
        }

    def save_gallery_settings(self, form_data: Dict[str, Any]) -> Dict[str, Any]:
        """Persist gallery feed visibility, hero mode, and ImgBB API key pointer."""
        is_public = _is_checked(form_data, "gallery_feed_public", default=False)
        hero_mode = normalize_gallery_hero_mode(form_data.get("gallery_feed_hero_mode"))
        featured_uuid = str(form_data.get("gallery_feed_featured_uuid") or "").strip()
        key_ref = str(form_data.get("imgbb_api_key_ref") or "ENV:IMGBB_API_KEY").strip() or "ENV:IMGBB_API_KEY"
        if not re.match(r"^ENV:[A-Z][A-Z0-9_]{1,63}$", key_ref):
            raise ValueError(
                "ImgBB API key reference must use ENV:<VAR_NAME> pointer format (never store raw API keys)."
            )
        default_exp = max(0, safe_int(form_data.get("imgbb_default_expiration"), 0))
        self.crud.set_site_config("gallery_feed_public", "true" if is_public else "false", group="image_gallery")
        self.crud.set_site_config("gallery_feed_hero_mode", hero_mode, group="image_gallery")
        self.crud.set_site_config("gallery_feed_featured_uuid", featured_uuid, group="image_gallery")
        self.crud.set_site_config("imgbb_api_key_ref", key_ref, group="image_gallery")
        self.crud.set_site_config("imgbb_default_expiration", str(default_exp), group="image_gallery")
        return self.get_gallery_settings()

    # ------------------------------------------------------------------
    # Tracked Images (MediaAsset + gallery_meta sidecar)
    # ------------------------------------------------------------------
    def _hydrate_asset(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """Attach decoded gallery_meta and derived slug to a MediaAsset record."""
        item = dict(row)
        meta = decode_image_metadata(self.crud.read_body(row[FIELDS.RECORD_UUID]))
        raw_fname = str(row.get(FIELDS.ASSET_FILENAME) or "")
        if not meta.get("imgbb_id") and raw_fname.lower().startswith(("https://", "http://")):
            if meta["source_mode"] == "local":
                meta["source_mode"] = "external"
        item["gallery_meta"] = meta
        item["gallery_slug"] = image_slug_for_asset(item, meta)
        return item

    def list_images(
        self,
        source_filter: Optional[str] = None,
        visibility_filter: Optional[str] = None,
        tag_filter: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """List all non-brand image/gif MediaAssets hydrated with ImgBB/gallery metadata."""
        rows = self.crud.list_records("MediaAsset")
        norm_source = normalize_gallery_source_mode(source_filter) if source_filter else None
        norm_vis = normalize_gallery_visibility(visibility_filter) if visibility_filter else None
        norm_tag = str(tag_filter or "").strip().lower()
        results: List[Dict[str, Any]] = []
        for row in rows:
            if row.get(FIELDS.ASSET_IS_BRAND_DEFAULT):
                continue
            media_type = str(row.get(FIELDS.ASSET_MEDIA_TYPE) or "").strip().lower()
            if media_type not in ("image", "gif"):
                continue
            item = self._hydrate_asset(row)
            meta = item["gallery_meta"]
            if norm_source and meta["source_mode"] != norm_source:
                continue
            if norm_vis and meta["visibility"] != norm_vis:
                continue
            if norm_tag and norm_tag not in [tag_val.lower() for tag_val in meta.get("tags") or []]:
                continue
            results.append(item)
        results.sort(key=lambda rec: str(rec.get(FIELDS.ASSET_UPLOADED_AT) or ""), reverse=True)
        return results

    def get_image(self, asset_uuid: str) -> Optional[Dict[str, Any]]:
        """Return a single hydrated MediaAsset image or None."""
        row = self.crud.get_record("MediaAsset", asset_uuid)
        if not row:
            return None
        return self._hydrate_asset(row)

    def _validate_optional_project_uuid(self, project_uuid: str) -> str:
        """Validate optional ProjectShowcase FK and return normalized UUID or empty string."""
        clean_project = str(project_uuid or "").strip()
        if clean_project and not self.crud.get_record("ProjectShowcase", clean_project):
            raise ValueError("Project not found.")
        return clean_project

    @staticmethod
    def _build_imgbb_meta(
        asset_row: Dict[str, Any],
        imgbb_data: Dict[str, Any],
        visibility: str,
        is_featured: bool,
        tags: Any,
        project_uuid: str,
    ) -> Dict[str, Any]:
        """Construct normalized ImgBB gallery sidecar metadata dict."""
        return {
            "slug": image_slug_for_asset(asset_row, {"slug": ""}),
            "source_mode": "imgbb",
            "visibility": normalize_gallery_visibility(visibility),
            "is_featured": bool(is_featured),
            "tags": normalize_gallery_tags(tags),
            "project_uuid": project_uuid,
            "imgbb_id": imgbb_data.get("imgbb_id") or "",
            "imgbb_display_url": imgbb_data["display_url"],
            "imgbb_url_viewer": imgbb_data.get("url_viewer") or "",
            "imgbb_thumb_url": imgbb_data.get("thumb_url") or "",
            "imgbb_delete_url": imgbb_data.get("delete_url") or "",
            "imgbb_expiration": max(0, safe_int(imgbb_data.get("expiration"), 0)),
            "width": max(0, safe_int(imgbb_data.get("width"), 0)),
            "height": max(0, safe_int(imgbb_data.get("height"), 0)),
            "uploaded_at": utc_now_iso(),
        }

    @staticmethod
    def _dedupe_asset_uuids(raw_uuids: List[str]) -> List[str]:
        """Return ordered unique non-empty MediaAsset UUID strings."""
        combined: List[str] = []
        seen: Set[str] = set()
        for uid in raw_uuids:
            clean_uid = str(uid or "").strip()
            if clean_uid and clean_uid not in seen:
                seen.add(clean_uid)
                combined.append(clean_uid)
        return combined

    def _register_imgbb_result(
        self,
        imgbb_data: Dict[str, Any],
        original_name: str,
        caption: str = "",
        tags: Any = "",
        visibility: str = "public",
        is_featured: bool = False,
        project_uuid: str = "",
        album_uuid: str = "",
        role: str = "featured",
    ) -> Dict[str, Any]:
        """Persist an ImgBB upload response as a tracked MediaAsset with full sidecar metadata."""
        display_url = imgbb_data["display_url"]
        ext_type = "gif" if imgbb_data.get("extension") == "gif" else "image"
        title_str = original_name or imgbb_data.get("title") or imgbb_data.get("imgbb_id") or "ImgBB Image"
        caption_str = caption or original_name or imgbb_data.get("title") or ""
        with self.crud.db.write_lock():
            clean_project = self._validate_optional_project_uuid(project_uuid)
            reg = self.media.register_external_url(
                raw_url=display_url,
                title=title_str,
                caption=caption_str,
                media_type=ext_type,
                domain="external",
                role=role or "featured",
                keep_unused=True,
                assoc_entity="ProjectShowcase" if clean_project else "ImageGallery",
                assoc_uuid=clean_project,
            )
            asset_row = reg["asset"]
            asset_uuid = asset_row[FIELDS.RECORD_UUID]
            updates: Dict[str, Any] = {
                "asset_aspect_ratio": _format_aspect_ratio(imgbb_data.get("width", 0), imgbb_data.get("height", 0)),
                "asset_file_size": max(0, safe_int(imgbb_data.get("size"), 0)),
                "asset_mime_type": imgbb_data.get("mime_type") or asset_row.get(FIELDS.ASSET_MIME_TYPE) or "image/png",
            }
            if caption:
                updates[FIELDS.ASSET_CAPTION] = caption
            self.crud.update_record("MediaAsset", asset_uuid, updates)
            meta = self._build_imgbb_meta(asset_row, imgbb_data, visibility, is_featured, tags, clean_project)
            self.crud.db.write_content_body(asset_uuid, encode_image_metadata(meta))
            if album_uuid:
                self.add_assets_to_album(album_uuid, [asset_uuid])
            return self.get_image(asset_uuid) or self._hydrate_asset(asset_row)

    def upload_file_to_imgbb_and_track(
        self,
        picker_token: str,
        caption: str = "",
        tags: Any = "",
        visibility: str = "public",
        is_featured: bool = False,
        project_uuid: str = "",
        album_uuid: str = "",
        expiration: int = 0,
        explicit_api_key: str = "",
    ) -> Dict[str, Any]:
        """Read a root-confined server file via picker token, upload to ImgBB, and track as MediaAsset."""
        filename, raw_bytes = resolve_picker_token(
            self.paths,
            picker_token,
            allowed_exts=sorted(ALLOWED_RASTER_EXTENSIONS),
        )
        cfg = self.crud.get_site_config_map()
        api_key = resolve_imgbb_api_key(cfg, explicit_key=explicit_api_key)
        exp_val = expiration if expiration > 0 else safe_int(cfg.get("imgbb_default_expiration"), 0)
        imgbb_data = upload_bytes_to_imgbb(raw_bytes, api_key=api_key, name=filename, expiration=exp_val)
        return self._register_imgbb_result(
            imgbb_data=imgbb_data,
            original_name=filename,
            caption=caption or filename,
            tags=tags,
            visibility=visibility,
            is_featured=is_featured,
            project_uuid=project_uuid,
            album_uuid=album_uuid,
        )

    def upload_url_to_imgbb_and_track(
        self,
        raw_url: str,
        caption: str = "",
        tags: Any = "",
        visibility: str = "public",
        is_featured: bool = False,
        project_uuid: str = "",
        album_uuid: str = "",
        expiration: int = 0,
        explicit_api_key: str = "",
    ) -> Dict[str, Any]:
        """Upload an external image URL to ImgBB and track the hosted result as a MediaAsset."""
        valid_url = validate_external_image_url(raw_url)
        cfg = self.crud.get_site_config_map()
        api_key = resolve_imgbb_api_key(cfg, explicit_key=explicit_api_key)
        exp_val = expiration if expiration > 0 else safe_int(cfg.get("imgbb_default_expiration"), 0)
        name_hint = caption or valid_url.rsplit("/", 1)[-1].split("?", 1)[0]
        imgbb_data = upload_url_to_imgbb(valid_url, api_key=api_key, name=name_hint, expiration=exp_val)
        return self._register_imgbb_result(
            imgbb_data=imgbb_data,
            original_name=name_hint or "imgbb-import",
            caption=caption or name_hint,
            tags=tags,
            visibility=visibility,
            is_featured=is_featured,
            project_uuid=project_uuid,
            album_uuid=album_uuid,
        )

    def import_external_image_and_track(
        self,
        raw_url: str,
        caption: str = "",
        tags: Any = "",
        visibility: str = "public",
        is_featured: bool = False,
        project_uuid: str = "",
        album_uuid: str = "",
    ) -> Dict[str, Any]:
        """Register an external image URL directly (without ImgBB) as a tracked gallery MediaAsset."""
        valid_url = validate_external_image_url(raw_url)
        name_hint = caption or valid_url.rsplit("/", 1)[-1].split("?", 1)[0] or "external-image"
        ext_type = "gif" if valid_url.lower().split("?", 1)[0].endswith(".gif") else "image"
        with self.crud.db.write_lock():
            clean_project = self._validate_optional_project_uuid(project_uuid)
            reg = self.media.register_external_url(
                raw_url=valid_url,
                title=name_hint,
                caption=caption or name_hint,
                media_type=ext_type,
                domain="external",
                role="featured",
                keep_unused=True,
                assoc_entity="ProjectShowcase" if clean_project else "ImageGallery",
                assoc_uuid=clean_project,
            )
            asset_row = reg["asset"]
            asset_uuid = asset_row[FIELDS.RECORD_UUID]
            meta = decode_image_metadata(self.crud.read_body(asset_uuid))
            meta.update(
                {
                    "slug": meta.get("slug") or image_slug_for_asset(asset_row, meta),
                    "source_mode": "imgbb" if "ibb.co" in valid_url.lower() else "external",
                    "visibility": normalize_gallery_visibility(visibility),
                    "is_featured": bool(is_featured),
                    "tags": normalize_gallery_tags(tags) or meta.get("tags") or [],
                    "project_uuid": str(clean_project or meta.get(FIELDS.PROJECT_UUID) or "").strip(),
                    "uploaded_at": meta.get("uploaded_at") or utc_now_iso(),
                }
            )
            self.crud.db.write_content_body(asset_uuid, encode_image_metadata(meta))
            if album_uuid:
                self.add_assets_to_album(album_uuid, [asset_uuid])
            return self.get_image(asset_uuid) or self._hydrate_asset(asset_row)

    def import_local_file_and_track(
        self,
        picker_token: str,
        caption: str = "",
        tags: Any = "",
        visibility: str = "public",
        is_featured: bool = False,
        project_uuid: str = "",
        album_uuid: str = "",
    ) -> Dict[str, Any]:
        """Import a root-confined local server image into MediaAsset and attach gallery metadata."""
        filename, raw_bytes = resolve_picker_token(
            self.paths,
            picker_token,
            allowed_exts=sorted(ALLOWED_RASTER_EXTENSIONS),
        )
        return self._register_local_bytes(
            filename=filename,
            raw_bytes=raw_bytes,
            caption=caption,
            tags=tags,
            visibility=visibility,
            is_featured=is_featured,
            project_uuid=project_uuid,
            album_uuid=album_uuid,
        )

    def update_image_metadata(self, asset_uuid: str, form_data: Dict[str, Any]) -> Dict[str, Any]:
        """Update caption, visibility, featured flag, slug, tags, and project link for a tracked image."""
        with self.crud.db.write_lock():
            existing = self.crud.get_record("MediaAsset", asset_uuid)
            if not existing:
                raise ValueError("Image asset not found.")
            clean_project = self._validate_optional_project_uuid(str(form_data.get(FIELDS.PROJECT_UUID) or ""))
            meta = decode_image_metadata(self.crud.read_body(asset_uuid))
            caption = str(form_data.get(FIELDS.ASSET_CAPTION) or "").strip()
            raw_slug = str(form_data.get("gallery_slug") or "").strip()
            meta["slug"] = sanitize_slug(raw_slug) if raw_slug else (meta.get("slug")
                or image_slug_for_asset(existing, meta))
            meta["visibility"] = normalize_gallery_visibility(form_data.get("gallery_visibility"))
            meta["is_featured"] = _is_checked(form_data, "is_featured", default=False)
            meta["tags"] = normalize_gallery_tags(form_data.get("gallery_tags"))
            meta[FIELDS.PROJECT_UUID] = clean_project
            self.crud.update_record(
                "MediaAsset",
                asset_uuid,
                {
                    "asset_caption": caption or existing.get(FIELDS.ASSET_CAPTION) or "",
                    "asset_assoc_entity": (
                        "ProjectShowcase" if clean_project
                        else (existing.get(FIELDS.ASSET_ASSOC_ENTITY) or "ImageGallery")
                    ),
                    "asset_assoc_uuid": clean_project,
                },
            )
            self.crud.db.write_content_body(asset_uuid, encode_image_metadata(meta))
            return self.get_image(asset_uuid) or self._hydrate_asset(existing)

    def assign_image_to_post(self, asset_uuid: str, page_uuid: str, slot: str = "featured") -> Dict[str, Any]:
        """Assign a tracked ImgBB/gallery MediaAsset as an Editorial PageRecord Featured or OG image."""
        with self.crud.db.write_lock():
            asset = self.crud.get_record("MediaAsset", asset_uuid)
            if not asset:
                raise ValueError("Image asset not found.")
            page = self.crud.get_record("PageRecord", page_uuid)
            if not page:
                raise ValueError("Editorial page not found.")
            target_field = "page_og_asset_fk" if str(slot or "").strip().lower() == "og" else "page_featured_asset_fk"
            self.crud.update_record("PageRecord", page_uuid, {target_field: asset_uuid})
            return {"page_uuid": page_uuid, "asset_uuid": asset_uuid, "slot": target_field}

    def assign_image_to_project(
        self,
        asset_uuid: str,
        project_uuid: str,
        slot: str = "featured",
    ) -> Dict[str, Any]:
        """Link a tracked ImgBB/gallery MediaAsset to a ProjectShowcase (and optionally set as project banner)."""
        with self.crud.db.write_lock():
            asset = self.crud.get_record("MediaAsset", asset_uuid)
            if not asset:
                raise ValueError("Image asset not found.")
            project = self.crud.get_record("ProjectShowcase", project_uuid)
            if not project:
                raise ValueError("Project not found.")
            meta = decode_image_metadata(self.crud.read_body(asset_uuid))
            meta[FIELDS.PROJECT_UUID] = project_uuid
            self.crud.db.write_content_body(asset_uuid, encode_image_metadata(meta))
            self.crud.update_record(
                "MediaAsset",
                asset_uuid,
                {"asset_assoc_entity": "ProjectShowcase", "asset_assoc_uuid": project_uuid},
            )
            norm_slot = str(slot or "featured").strip().lower()
            if norm_slot != "gallery":
                self.crud.update_record("ProjectShowcase", project_uuid, {"project_featured_asset_fk": asset_uuid})
            return {"project_uuid": project_uuid, "asset_uuid": asset_uuid, "slot": norm_slot}

    def delete_image(self, asset_uuid: str) -> bool:
        """Delete a tracked gallery MediaAsset and strip its UUID from all Image Albums."""
        with self.crud.db.write_lock():
            existing = self.crud.get_record("MediaAsset", asset_uuid)
            if not existing:
                return False
            for album_row, _ in self._iter_raw_album_rows():
                uuids = self._parse_uuid_list(str(album_row.get(FIELDS.PLAYLIST_EXTMEDIA_UUIDS_JSON) or "[]"))
                if asset_uuid in uuids:
                    cleaned = [uid for uid in uuids if uid != asset_uuid]
                    self.crud.update_record(
                        "MediaPlaylist",
                        album_row[FIELDS.RECORD_UUID],
                        {"playlist_extmedia_uuids_json": json.dumps(cleaned)},
                    )
            return bool(self.media.delete_asset(asset_uuid))

    # ------------------------------------------------------------------
    # Image Albums (MediaPlaylist records marked with kind="image_album")
    # ------------------------------------------------------------------
    def _parse_uuid_list(self, raw_json: str) -> List[str]:
        """Parse uuid list."""
        try:
            parsed = json.loads(raw_json or "[]")
            if isinstance(parsed, list):
                return [str(val).strip() for val in parsed if str(val).strip()]
        except (ValueError, TypeError) as exc:
            LOGGER.warning("Malformed album asset UUID list JSON: %s", type(exc).__name__)
        return []

    def _iter_raw_album_rows(self) -> List[Tuple[Dict[str, Any], Dict[str, str]]]:
        """Return (row, body_dict) pairs for Image Albums, reading each sidecar once without hydrating images."""
        album_pairs: List[Tuple[Dict[str, Any], Dict[str, str]]] = []
        for row in self.crud.list_records("MediaPlaylist"):
            body_dict = self.crud.read_body(row[FIELDS.RECORD_UUID])
            if is_image_album_body(body_dict):
                album_pairs.append((row, body_dict))
        return album_pairs

    def _hydrate_album(
        self,
        row: Dict[str, Any],
        assets_by_uuid: Dict[str, Dict[str, Any]],
        body_dict: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Perform hydrate album on ImageGalleryService."""
        item = dict(row)
        raw_body = body_dict if body_dict is not None else self.crud.read_body(row[FIELDS.RECORD_UUID])
        meta = decode_album_metadata(raw_body)
        asset_uuids = self._parse_uuid_list(str(row.get(FIELDS.PLAYLIST_EXTMEDIA_UUIDS_JSON) or "[]"))
        resolved_items = [assets_by_uuid[uid] for uid in asset_uuids if uid in assets_by_uuid]
        item["album_meta"] = meta
        item["asset_uuids"] = asset_uuids
        item["items"] = resolved_items
        return item

    @staticmethod
    def _assert_album_write_allowed(
        album_meta: Dict[str, Any],
        acting_project_uuid: str = "",
    ) -> None:
        """Enforce that project-scoped albums can only be modified or imported to by their owning project."""
        if str(album_meta.get("owner_scope") or "standard") == "project":
            owner_uuid = str(album_meta.get(FIELDS.PROJECT_UUID) or "").strip()
            if not acting_project_uuid or acting_project_uuid != owner_uuid:
                raise ValueError(
                    "Project-scoped albums can only be modified or imported to by their owning project."
                )

    def ensure_default_unsorted_album(self) -> Dict[str, Any]:
        """Ensure the built-in default 'unsorted' album (images/unsorted/) exists."""
        self.paths.album_images_dir(DEFAULT_UNSORTED_ALBUM_SLUG).mkdir(parents=True, exist_ok=True)
        for row, body in self._iter_raw_album_rows():
            meta = decode_album_metadata(body)
            slug = sanitize_slug(str(row.get(FIELDS.PLAYLIST_SLUG) or ""))
            if slug == DEFAULT_UNSORTED_ALBUM_SLUG or meta.get("is_default_unsorted"):
                return self.get_album(row[FIELDS.RECORD_UUID]) or row
        with self.crud.db.write_lock():
            for row, body in self._iter_raw_album_rows():
                slug = sanitize_slug(str(row.get(FIELDS.PLAYLIST_SLUG) or ""))
                if slug == DEFAULT_UNSORTED_ALBUM_SLUG:
                    return self.get_album(row[FIELDS.RECORD_UUID]) or row
            created = self.crud.create_record(
                "MediaPlaylist",
                {
                    "playlist_slug": DEFAULT_UNSORTED_ALBUM_SLUG,
                    "playlist_title": DEFAULT_UNSORTED_ALBUM_TITLE,
                    "playlist_desc": "Built-in default album for unsorted gallery images.",
                    "playlist_extmedia_uuids_json": "[]",
                },
            )
            album_meta = {
                "visibility": "public",
                "is_featured": False,
                "cover_asset_uuid": "",
                "project_uuid": "",
                "project_slug": "",
                "owner_scope": "standard",
                "album_dir": f"images/{DEFAULT_UNSORTED_ALBUM_SLUG}",
                "is_default_unsorted": True,
                "tags": [],
            }
            self.crud.db.write_content_body(created[FIELDS.RECORD_UUID], encode_album_metadata(album_meta))
            return self.get_album(created[FIELDS.RECORD_UUID]) or created

    def get_project_album(self, project_uuid: str) -> Optional[Dict[str, Any]]:
        """Return the dedicated project-scoped album for project_uuid if it exists."""
        clean_uid = str(project_uuid or "").strip()
        if not clean_uid:
            return None
        for row, body in self._iter_raw_album_rows():
            meta = decode_album_metadata(body)
            if meta.get("owner_scope") == "project" and meta.get(FIELDS.PROJECT_UUID) == clean_uid:
                return self.get_album(row[FIELDS.RECORD_UUID])
        return None

    def ensure_project_album(self, project_uuid: str) -> Dict[str, Any]:
        """Auto-create and register a project-scoped album under projects/<slug>/album/."""
        clean_uid = str(project_uuid or "").strip()
        proj = self.crud.get_record("ProjectShowcase", clean_uid)
        if not proj:
            raise ValueError(f"Project not found: {clean_uid}")
        proj_slug = sanitize_slug(proj.get(FIELDS.PROJECT_SLUG), fallback=sanitize_slug(clean_uid))
        proj_title = str(proj.get(FIELDS.PROJECT_TITLE) or proj_slug).strip()
        self.paths.project_album_dir(proj_slug).mkdir(parents=True, exist_ok=True)
        existing = self.get_project_album(clean_uid)
        if existing:
            return existing
        with self.crud.db.write_lock():
            existing = self.get_project_album(clean_uid)
            if existing:
                return existing
            album_slug = self._unique_album_slug(f"project-{proj_slug}")
            created = self.crud.create_record(
                "MediaPlaylist",
                {
                    "playlist_slug": album_slug,
                    "playlist_title": f"{proj_title} Album",
                    "playlist_desc": f"Project-scoped image album for {proj_title}.",
                    "playlist_extmedia_uuids_json": "[]",
                },
            )
            album_meta = {
                "visibility": "public",
                "is_featured": False,
                "cover_asset_uuid": "",
                "project_uuid": clean_uid,
                "project_slug": proj_slug,
                "owner_scope": "project",
                "album_dir": f"projects/{proj_slug}/album",
                "is_default_unsorted": False,
                "tags": [proj_slug],
            }
            self.crud.db.write_content_body(created[FIELDS.RECORD_UUID], encode_album_metadata(album_meta))
            return self.get_album(created[FIELDS.RECORD_UUID]) or created

    def _write_album_image_file(
        self,
        original_name: str,
        raw_bytes: bytes,
        album_slug: str,
        project_slug: str = "",
    ) -> Tuple[str, str, str, str]:
        """Validate and atomically write image bytes to images/<album>/ or projects/<slug>/album/."""
        if not raw_bytes:
            raise ValueError("Uploaded image is empty.")
        ext = Path(original_name).suffix.lower()
        if ext not in ALLOWED_RASTER_EXTENSIONS:
            raise ValueError(f"Unsupported image extension: {ext}")
        validate_media_upload(original_name, raw_bytes)
        stem = sanitize_filename_stem(Path(original_name).stem, fallback="image")
        sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
        safe_name = f"{stem}_{sha256_hex[:8]}{ext}"
        if project_slug:
            target_dir = self.paths.project_album_dir(project_slug)
            rel_filename = f"projects/{project_slug}/album/{safe_name}"
        else:
            clean_album_slug = sanitize_slug(album_slug, fallback=DEFAULT_UNSORTED_ALBUM_SLUG)
            target_dir = self.paths.album_images_dir(clean_album_slug)
            rel_filename = f"images/{clean_album_slug}/{safe_name}"
        target_dir.mkdir(parents=True, exist_ok=True)
        dest_path = self.paths.resolve_confined(safe_name, target_dir)
        write_bytes_atomic(dest_path, raw_bytes)
        aspect_ratio = ""
        with Image.open(io.BytesIO(raw_bytes)) as opened_image:
            width, height = opened_image.size
            aspect_ratio = _format_aspect_ratio(width, height)
            generate_thumbnail(opened_image, self.paths.thumbs_dir, rel_filename)
        return rel_filename, sha256_hex, aspect_ratio, ext

    def _store_album_image_bytes(
        self,
        original_name: str,
        raw_bytes: bytes,
        album_slug: str,
        caption: str = "",
        tags: Any = "",
        visibility: str = "public",
        is_featured: bool = False,
        project_uuid: str = "",
        project_slug: str = "",
        album_uuid: str = "",
        acting_project_uuid: str = "",
    ) -> Dict[str, Any]:
        """Store raster image bytes and register tracked MediaAsset + gallery metadata."""
        rel_filename, sha256_hex, aspect_ratio, ext = self._write_album_image_file(
            original_name=original_name,
            raw_bytes=raw_bytes,
            album_slug=album_slug,
            project_slug=project_slug,
        )
        existing_asset = next(
            (
                row
                for row in self.crud.list_records("MediaAsset")
                if str(row.get(FIELDS.ASSET_FILENAME) or "") == rel_filename
            ),
            None,
        )
        if existing_asset is not None:
            existing_uid = existing_asset[FIELDS.RECORD_UUID]
            if album_uuid:
                self.add_assets_to_album(album_uuid, [existing_uid], acting_project_uuid=acting_project_uuid)
            return self.get_image(existing_uid) or self._hydrate_asset(existing_asset)
        mime_type = mimetypes.guess_type(rel_filename)[0] or "image/png"
        asset_row = self.crud.create_record(
            "MediaAsset",
            {
                "asset_filename": rel_filename,
                "asset_original_name": original_name,
                "asset_file_hash": sha256_hex,
                "asset_file_size": len(raw_bytes),
                "asset_mime_type": mime_type,
                "asset_aspect_ratio": aspect_ratio,
                "asset_caption": caption or original_name,
                "asset_is_brand_default": False,
                "asset_domain": "content",
                "asset_media_type": "gif" if ext == ".gif" else "image",
                "asset_role": "featured",
                "asset_keep_unused": True,
                "asset_assoc_entity": "ProjectShowcase" if project_uuid else "ImageGallery",
                "asset_assoc_uuid": project_uuid or "",
            },
        )
        asset_uuid = asset_row[FIELDS.RECORD_UUID]
        meta = decode_image_metadata(self.crud.read_body(asset_uuid))
        meta.update(
            {
                "slug": meta.get("slug") or image_slug_for_asset(asset_row, meta),
                "source_mode": "local",
                "visibility": normalize_gallery_visibility(visibility),
                "is_featured": bool(is_featured),
                "tags": normalize_gallery_tags(tags) or meta.get("tags") or [],
                "project_uuid": str(project_uuid or "").strip(),
                "uploaded_at": meta.get("uploaded_at") or utc_now_iso(),
            }
        )
        self.crud.db.write_content_body(asset_uuid, encode_image_metadata(meta))
        if album_uuid:
            self.add_assets_to_album(album_uuid, [asset_uuid], acting_project_uuid=acting_project_uuid)
        return self.get_image(asset_uuid) or self._hydrate_asset(asset_row)

    def add_project_album_image(
        self,
        project_uuid: str,
        original_name: str,
        raw_bytes: bytes,
        caption: str = "",
        tags: Any = "",
        visibility: str = "public",
    ) -> Dict[str, Any]:
        """Add an image into a project's dedicated album under projects/<slug>/album/."""
        with self.crud.db.write_lock():
            proj = self.crud.get_record("ProjectShowcase", project_uuid)
            if not proj:
                raise ValueError("Project not found.")
            proj_slug = sanitize_slug(proj.get(FIELDS.PROJECT_SLUG), fallback=sanitize_slug(project_uuid))
            album = self.ensure_project_album(project_uuid)
            return self._store_album_image_bytes(
                original_name=original_name,
                raw_bytes=raw_bytes,
                album_slug=str(album.get(FIELDS.PLAYLIST_SLUG) or f"project-{proj_slug}"),
                caption=caption or original_name,
                tags=tags or [proj_slug],
                visibility=visibility,
                is_featured=False,
                project_uuid=project_uuid,
                project_slug=proj_slug,
                album_uuid=album[FIELDS.RECORD_UUID],
                acting_project_uuid=project_uuid,
            )

    def delete_project_album_image(self, project_uuid: str, asset_uuid: str) -> bool:
        """Delete an image belonging to the owning project's album from disk and MFDB."""
        with self.crud.db.write_lock():
            album = self.get_project_album(project_uuid)
            if not album or asset_uuid not in (album.get("asset_uuids") or []):
                return False
            asset_row = self.crud.get_record("MediaAsset", asset_uuid)
            remaining = [uid for uid in album.get("asset_uuids", []) if uid != asset_uuid]
            self.crud.update_record(
                "MediaPlaylist",
                album[FIELDS.RECORD_UUID],
                {"playlist_extmedia_uuids_json": json.dumps(remaining)},
            )
            if asset_row:
                rel_name = str(asset_row.get(FIELDS.ASSET_FILENAME) or "").strip()
                if rel_name.startswith("projects/"):
                    sub = rel_name[len("projects/"):]
                    try:
                        disk_path = self.paths.resolve_confined(sub, self.paths.projects_media_dir)
                        disk_path.unlink(missing_ok=True)
                    except ValueError as exc:
                        LOGGER.warning("Skipping out-of-bounds project album file %s: %s", rel_name, exc)
                (self.paths.thumbs_dir / thumbnail_filename(rel_name)).unlink(missing_ok=True)
                self.crud.delete_record("MediaAsset", asset_uuid)
            return True

    def list_albums(self) -> List[Dict[str, Any]]:
        """Return all Image Albums (including built-in 'unsorted' and project-scoped albums)."""
        album_pairs = self._iter_raw_album_rows()
        has_unsorted = any(
            sanitize_slug(str(row.get(FIELDS.PLAYLIST_SLUG) or "")) == DEFAULT_UNSORTED_ALBUM_SLUG
            for row, _ in album_pairs
        )
        if not has_unsorted:
            self.ensure_default_unsorted_album()
            album_pairs = self._iter_raw_album_rows()
        if not album_pairs:
            return []
        assets_by_uuid = {img[FIELDS.RECORD_UUID]: img for img in self.list_images()}
        albums = [self._hydrate_album(row, assets_by_uuid, body_dict=body_dict) for row, body_dict in album_pairs]
        albums.sort(
            key=lambda rec: (
                0 if sanitize_slug(str(rec.get(FIELDS.PLAYLIST_SLUG) or "")) == DEFAULT_UNSORTED_ALBUM_SLUG else 1,
                str(rec.get(FIELDS.PLAYLIST_CREATED_AT) or ""),
            ),
            reverse=False,
        )
        return albums

    def get_album(self, album_uuid: str) -> Optional[Dict[str, Any]]:
        """Return a single hydrated Image Album or None, hydrating only its referenced assets."""
        row = self.crud.get_record("MediaPlaylist", album_uuid)
        if not row:
            return None
        body_dict = self.crud.read_body(album_uuid)
        if not is_image_album_body(body_dict):
            return None
        asset_uuids = self._parse_uuid_list(str(row.get(FIELDS.PLAYLIST_EXTMEDIA_UUIDS_JSON) or "[]"))
        assets_by_uuid: Dict[str, Dict[str, Any]] = {}
        for uid in asset_uuids:
            asset_row = self.crud.get_record("MediaAsset", uid)
            if asset_row:
                assets_by_uuid[uid] = self._hydrate_asset(asset_row)
        return self._hydrate_album(row, assets_by_uuid, body_dict=body_dict)

    def _ingest_album_sources(
        self,
        external_urls_raw: str,
        picker_tokens_raw: str,
        upload_to_imgbb: bool,
        visibility: str,
        tags: List[str],
        project_uuid: str,
        album_slug_override: str = "",
    ) -> List[str]:
        """Ingest external image links and/or server-picked files for an album, returning created asset UUIDs."""
        collected: List[str] = []
        urls = parse_bulk_image_urls(external_urls_raw)
        for url in urls:
            if upload_to_imgbb:
                rec = self.upload_url_to_imgbb_and_track(
                    url, tags=tags, visibility=visibility, project_uuid=project_uuid
                )
            else:
                rec = self.import_external_image_and_track(
                    url, tags=tags, visibility=visibility, project_uuid=project_uuid
                )
            collected.append(rec[FIELDS.RECORD_UUID])

        if picker_tokens_raw and picker_tokens_raw.strip():
            files = resolve_picker_tokens(
                self.paths,
                picker_tokens_raw,
                allowed_exts=sorted(ALLOWED_RASTER_EXTENSIONS),
            )
            cfg = self.crud.get_site_config_map() if upload_to_imgbb else {}
            api_key = resolve_imgbb_api_key(cfg) if upload_to_imgbb else ""
            exp_val = safe_int(cfg.get("imgbb_default_expiration"), 0) if upload_to_imgbb else 0
            for fname, raw_bytes in files:
                if upload_to_imgbb:
                    imgbb_data = upload_bytes_to_imgbb(raw_bytes, api_key=api_key, name=fname, expiration=exp_val)
                    rec = self._register_imgbb_result(
                        imgbb_data=imgbb_data,
                        original_name=fname,
                        caption=fname,
                        tags=tags,
                        visibility=visibility,
                        project_uuid=project_uuid,
                    )
                else:
                    rec = self._register_local_bytes(
                        filename=fname,
                        raw_bytes=raw_bytes,
                        caption=fname,
                        tags=tags,
                        visibility=visibility,
                        project_uuid=project_uuid,
                    )
                collected.append(rec[FIELDS.RECORD_UUID])
        return collected

    def _register_local_bytes(
        self,
        filename: str,
        raw_bytes: bytes,
        caption: str = "",
        tags: Any = "",
        visibility: str = "public",
        is_featured: bool = False,
        project_uuid: str = "",
        album_uuid: str = "",
        album_slug_override: str = "",
        acting_project_uuid: str = "",
    ) -> Dict[str, Any]:
        """Persist local image bytes into images/<album-name>/<file> (defaulting to 'unsorted')."""
        with self.crud.db.write_lock():
            clean_project = self._validate_optional_project_uuid(project_uuid)
            target_album_uuid = str(album_uuid or "").strip()
            target_album_slug = sanitize_slug(album_slug_override) if album_slug_override else ""
            if target_album_uuid:
                album_rec = self.get_album(target_album_uuid)
                if not album_rec:
                    raise ValueError("Target album not found.")
                self._assert_album_write_allowed(album_rec.get("album_meta") or {}, acting_project_uuid)
                target_album_slug = sanitize_slug(
                    str(album_rec.get(FIELDS.PLAYLIST_SLUG) or DEFAULT_UNSORTED_ALBUM_SLUG)
                )
            elif not target_album_slug:
                unsorted_album = self.ensure_default_unsorted_album()
                target_album_uuid = unsorted_album[FIELDS.RECORD_UUID]
                target_album_slug = DEFAULT_UNSORTED_ALBUM_SLUG
            return self._store_album_image_bytes(
                original_name=filename,
                raw_bytes=raw_bytes,
                album_slug=target_album_slug,
                caption=caption or filename,
                tags=tags,
                visibility=visibility,
                is_featured=is_featured,
                project_uuid=clean_project,
                project_slug="",
                album_uuid=target_album_uuid,
                acting_project_uuid=acting_project_uuid,
            )

    def _unique_album_slug(self, desired_slug: str, exclude_uuid: str = "") -> str:
        """Ensure album slugs never collide with another Image Album."""
        base = sanitize_slug(desired_slug) or "album"
        used = {
            sanitize_slug(str(alb_row.get(FIELDS.PLAYLIST_SLUG) or ""))
            for alb_row, _ in self._iter_raw_album_rows()
            if alb_row.get(FIELDS.RECORD_UUID) != exclude_uuid
        }
        if base not in used:
            return base
        idx = 2
        while f"{base}-{idx}" in used:
            idx += 1
        return f"{base}-{idx}"

    def _parse_album_form_fields(self, form_data: Dict[str, Any], fallback_title: str = "") -> Dict[str, Any]:
        """Extract and normalize common album form inputs."""
        title = str(form_data.get("album_title") or fallback_title).strip()
        if not title:
            raise ValueError("Album title is required.")
        return {
            "title": title,
            "raw_slug": str(form_data.get("album_slug") or "").strip(),
            "desc": str(form_data.get("album_desc") or "").strip(),
            "visibility": normalize_gallery_visibility(form_data.get("album_visibility")),
            "is_featured": _is_checked(form_data, "is_featured", default=False),
            "upload_to_imgbb": _is_checked(form_data, "upload_to_imgbb", default=False),
            "project_uuid": str(form_data.get("album_project_uuid") or "").strip(),
            "tags": normalize_gallery_tags(form_data.get("album_tags")),
            "external_urls_raw": str(form_data.get("album_external_urls") or ""),
            "cover_raw": str(form_data.get("cover_asset_uuid") or "").strip(),
        }

    def create_album(
        self,
        form_data: Dict[str, Any],
        picker_tokens_raw: str = "",
        existing_asset_uuids: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Create a standard Image Album under images/<album-name>/ from links, local files, or assets."""
        parsed = self._parse_album_form_fields(form_data)
        slug = self._unique_album_slug(parsed["raw_slug"] or parsed["title"])
        self.paths.album_images_dir(slug).mkdir(parents=True, exist_ok=True)
        ingested_uuids = self._ingest_album_sources(
            external_urls_raw=parsed["external_urls_raw"],
            picker_tokens_raw=picker_tokens_raw,
            upload_to_imgbb=parsed["upload_to_imgbb"],
            visibility=parsed["visibility"],
            tags=parsed["tags"],
            project_uuid=parsed[FIELDS.PROJECT_UUID],
            album_slug_override=slug,
        )
        combined = self._dedupe_asset_uuids(list(existing_asset_uuids or []) + ingested_uuids)
        cover_uuid = parsed["cover_raw"] or (combined[0] if combined else "")
        with self.crud.db.write_lock():
            created = self.crud.create_record(
                "MediaPlaylist",
                {
                    "playlist_slug": slug,
                    "playlist_title": parsed["title"],
                    "playlist_desc": parsed["desc"],
                    "playlist_extmedia_uuids_json": json.dumps(combined),
                },
            )
            album_meta = {
                "visibility": parsed["visibility"],
                "is_featured": parsed["is_featured"],
                "cover_asset_uuid": cover_uuid,
                "project_uuid": parsed[FIELDS.PROJECT_UUID],
                "project_slug": "",
                "owner_scope": "standard",
                "album_dir": f"images/{slug}",
                "is_default_unsorted": False,
                "tags": parsed["tags"],
            }
            self.crud.db.write_content_body(created[FIELDS.RECORD_UUID], encode_album_metadata(album_meta))
            return self.get_album(created[FIELDS.RECORD_UUID]) or created

    def update_album(
        self,
        album_uuid: str,
        form_data: Dict[str, Any],
        picker_tokens_raw: str = "",
        selected_asset_uuids: Optional[List[str]] = None,
        acting_project_uuid: str = "",
    ) -> Dict[str, Any]:
        """Update album metadata and optionally append newly imported external links or server files."""
        existing = self.get_album(album_uuid)
        if not existing:
            raise ValueError("Image album not found.")
        self._assert_album_write_allowed(existing.get("album_meta") or {}, acting_project_uuid)
        parsed = self._parse_album_form_fields(form_data, fallback_title=str(existing.get(FIELDS.PLAYLIST_TITLE) or ""))
        ingested = self._ingest_album_sources(
            external_urls_raw=parsed["external_urls_raw"],
            picker_tokens_raw=picker_tokens_raw,
            upload_to_imgbb=parsed["upload_to_imgbb"],
            visibility=parsed["visibility"],
            tags=parsed["tags"],
            project_uuid=parsed[FIELDS.PROJECT_UUID],
        )
        with self.crud.db.write_lock():
            live_existing = self.get_album(album_uuid)
            if not live_existing:
                raise ValueError("Image album not found.")
            slug_seed = parsed["raw_slug"] or str(live_existing.get(FIELDS.PLAYLIST_SLUG) or parsed["title"])
            slug = self._unique_album_slug(slug_seed, exclude_uuid=album_uuid)
            base_uuids = (
                list(selected_asset_uuids)
                if selected_asset_uuids is not None else list(live_existing.get("asset_uuids") or [])
            )
            combined = self._dedupe_asset_uuids(base_uuids + ingested)
            cover_uuid = parsed["cover_raw"] or (combined[0] if combined else "")
            self.crud.update_record(
                "MediaPlaylist",
                album_uuid,
                {
                    "playlist_slug": slug,
                    "playlist_title": parsed["title"],
                    "playlist_desc": parsed["desc"],
                    "playlist_extmedia_uuids_json": json.dumps(combined),
                },
            )
            album_meta = {
                "visibility": parsed["visibility"],
                "is_featured": parsed["is_featured"],
                "cover_asset_uuid": cover_uuid,
                "project_uuid": parsed[FIELDS.PROJECT_UUID],
                "tags": parsed["tags"],
            }
            self.crud.db.write_content_body(album_uuid, encode_album_metadata(album_meta))
            return self.get_album(album_uuid) or live_existing

    def add_assets_to_album(
        self,
        album_uuid: str,
        asset_uuids: List[str],
        acting_project_uuid: str = "",
    ) -> bool:
        """Append one or more MediaAsset UUIDs to an existing Image Album atomically."""
        with self.crud.db.write_lock():
            row = self.crud.get_record("MediaPlaylist", album_uuid)
            body = self.crud.read_body(album_uuid)
            if not row or not is_image_album_body(body):
                return False
            self._assert_album_write_allowed(decode_album_metadata(body), acting_project_uuid)
            existing_uuids = self._parse_uuid_list(str(row.get(FIELDS.PLAYLIST_EXTMEDIA_UUIDS_JSON) or "[]"))
            combined = self._dedupe_asset_uuids(existing_uuids + list(asset_uuids))
            self.crud.update_record("MediaPlaylist", album_uuid, {"playlist_extmedia_uuids_json": json.dumps(combined)})
            return True

    def delete_album(self, album_uuid: str, acting_project_uuid: str = "") -> bool:
        """Delete an Image Album record (protects built-in 'unsorted' and project-scoped albums)."""
        with self.crud.db.write_lock():
            row = self.crud.get_record("MediaPlaylist", album_uuid)
            body = self.crud.read_body(album_uuid)
            if not row or not is_image_album_body(body):
                return False
            meta = decode_album_metadata(body)
            slug = sanitize_slug(str(row.get(FIELDS.PLAYLIST_SLUG) or ""))
            if slug == DEFAULT_UNSORTED_ALBUM_SLUG or meta.get("is_default_unsorted"):
                raise ValueError("The built-in 'unsorted' album cannot be deleted.")
            self._assert_album_write_allowed(meta, acting_project_uuid)
            return self.crud.delete_record("MediaPlaylist", album_uuid)

"""
Tier 4 Service: Media Library, SHA-256 Deduplication, Shared Thumbnails, Backdrop Swapper & Diagrams.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import hashlib
import io
import mimetypes
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image, UnidentifiedImageError

from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService

THUMB_MAX_SIZE = (360, 240)
THUMB_QUALITY = 80

ALLOWED_RASTER_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
ALLOWED_NON_RASTER_MEDIA_EXTENSIONS = frozenset({".mp4", ".webm", ".mp3", ".wav", ".ogg", ".pdf", ".json", ".bejson"})
ALLOWED_MEDIA_EXTENSIONS = ALLOWED_RASTER_EXTENSIONS | ALLOWED_NON_RASTER_MEDIA_EXTENSIONS
FORBIDDEN_ACTIVE_EXTENSIONS = frozenset(
    {".html", ".htm", ".xhtml", ".svg", ".svgz", ".xml", ".js", ".mjs", ".cjs", ".css", ".php", ".jsp", ".asp", ".aspx"}
)


def _safe_filename(original_name: str) -> str:
    base = Path(original_name or "asset.bin").name
    cleaned = re.sub(r"[^A-Za-z0-9._\-]+", "_", base).strip("._")
    return cleaned or "asset.bin"


def _validate_media_upload(safe_name: str, raw_bytes: bytes) -> None:
    """Enforce extension allowlist and verify raster image magic bytes to block stored XSS."""
    ext = Path(safe_name).suffix.lower()
    if ext in FORBIDDEN_ACTIVE_EXTENSIONS or ext not in ALLOWED_MEDIA_EXTENSIONS:
        raise ValueError(f"Unsupported or disallowed media file extension: {ext or '(none)'!r}")
    if ext in ALLOWED_RASTER_EXTENSIONS:
        try:
            with Image.open(io.BytesIO(raw_bytes)) as probe:
                probe.verify()
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError(f"Uploaded file '{safe_name}' is not a valid raster image.") from exc


def generate_thumbnail(image: Image.Image, thumbs_dir: Path, stem: str) -> Path:
    """Write a standardized 360x240 WEBP thumbnail into thumbs_dir."""
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    thumb_path = thumbs_dir / f"{stem}_thumb.webp"
    thumb_copy = image.copy()
    thumb_copy.thumbnail(THUMB_MAX_SIZE)
    thumb_copy.save(thumb_path, "WEBP", quality=THUMB_QUALITY)
    return thumb_path


class MediaService:
    """Manages MediaAsset Format 105 records, SHA-256 dedup, _thumbs/, and brand backdrops."""

    def __init__(self, paths: CMSPaths) -> None:
        self.paths = paths
        self.db = DB105Gateway(paths)
        self.crud = EntityCRUDService(paths)

    def list_assets(self) -> List[Dict[str, Any]]:
        return self.db.load_records("MediaAsset")

    def upload_bytes(self, original_name: str, raw_bytes: bytes, caption: str = "") -> Dict[str, Any]:
        """Validate extension/magic bytes, deduplicate by SHA-256, store file + thumbnail, and register MediaAsset."""
        safe_name = _safe_filename(original_name)
        _validate_media_upload(safe_name, raw_bytes)

        self.paths.assets_dir.mkdir(parents=True, exist_ok=True)
        self.paths.thumbs_dir.mkdir(parents=True, exist_ok=True)

        sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
        for existing_asset in self.db.load_records("MediaAsset"):
            if existing_asset.get("asset_file_hash") == sha256_hex:
                return {"deduplicated": True, "asset": existing_asset}

        dest_path = self.paths.resolve_confined(safe_name, self.paths.assets_dir)
        if dest_path.exists():
            safe_name = f"{dest_path.stem}_{sha256_hex[:8]}{dest_path.suffix}"
            dest_path = self.paths.resolve_confined(safe_name, self.paths.assets_dir)

        dest_path.write_bytes(raw_bytes)
        mime_type, _ = mimetypes.guess_type(safe_name)
        aspect_ratio = ""

        if dest_path.suffix.lower() in ALLOWED_RASTER_EXTENSIONS:
            with Image.open(io.BytesIO(raw_bytes)) as opened_image:
                width, height = opened_image.size
                aspect_ratio = f"{width}:{height}"
                generate_thumbnail(opened_image, self.paths.thumbs_dir, dest_path.stem)

        asset_record = self.crud.create_record(
            "MediaAsset",
            {
                "asset_filename": safe_name,
                "asset_original_name": original_name,
                "asset_file_hash": sha256_hex,
                "asset_file_size": len(raw_bytes),
                "asset_mime_type": mime_type or "application/octet-stream",
                "asset_aspect_ratio": aspect_ratio,
                "asset_caption": caption,
                "asset_is_brand_default": False,
                "asset_uploaded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        )
        return {"deduplicated": False, "asset": asset_record}

    def delete_asset(self, asset_uuid: str) -> bool:
        asset_record = self.db.get_record_by_uuid("MediaAsset", asset_uuid)
        if not asset_record:
            return False
        filename = asset_record.get("asset_filename")
        self.db.delete_record("MediaAsset", asset_uuid)
        if filename:
            target = self.paths.resolve_confined(filename, self.paths.assets_dir)
            target.unlink(missing_ok=True)
            thumb_path = self.paths.thumbs_dir / f"{Path(filename).stem}_thumb.webp"
            thumb_path.unlink(missing_ok=True)
        return True

    def swap_default_backdrop(self, theme_name: str, raw_bytes: bytes) -> Dict[str, Any]:
        """Swap feed_img_light.webp or feed_img_dark.webp in resources and storage + refresh thumb."""
        backdrop_name = "feed_img_light.webp" if (theme_name or "").lower() == "light" else "feed_img_dark.webp"
        self.paths.default_brand_assets_dir.mkdir(parents=True, exist_ok=True)
        self.paths.assets_dir.mkdir(parents=True, exist_ok=True)

        with Image.open(io.BytesIO(raw_bytes)) as opened_image:
            rgb_image = opened_image.convert("RGB")
            resource_target = self.paths.default_brand_assets_dir / backdrop_name
            rgb_image.save(resource_target, "WEBP", quality=88)
            storage_target = self.paths.assets_dir / backdrop_name
            shutil.copy2(resource_target, storage_target)
            generate_thumbnail(rgb_image, self.paths.thumbs_dir, Path(backdrop_name).stem)

        return {"swapped": backdrop_name, "path": str(storage_target)}

    def audit_orphan_assets(self) -> Dict[str, List[str]]:
        """Find unregistered files on disk and unreferenced MediaAsset records."""
        records = self.db.load_records("MediaAsset")
        registered = {row.get("asset_filename") for row in records if row.get("asset_filename")}
        on_disk = (
            {asset_path.name for asset_path in self.paths.assets_dir.iterdir() if asset_path.is_file()}
            if self.paths.assets_dir.exists()
            else set()
        )
        unregistered_files = sorted(on_disk - registered)

        referenced_uuids = set()
        fk_sources = (
            ("AuthorProfile", "author_avatar_asset_fk"),
            ("AdUnit", "ad_banner_asset_fk"),
            ("PageRecord", "page_featured_asset_fk"),
            ("ProjectShowcase", "project_featured_asset_fk"),
            ("ExternalMedia", "extmedia_thumb_asset_fk"),
            ("StandaloneApp", "app_featured_asset_fk"),
        )
        for entity_name, fk_col in fk_sources:
            for row in self.db.load_records(entity_name):
                fk_val = row.get(fk_col)
                if fk_val:
                    referenced_uuids.add(fk_val)

        unused_records = [
            row["asset_filename"]
            for row in records
            if not row.get("asset_is_brand_default") and row["record_uuid"] not in referenced_uuids
        ]
        return {"unregistered_files": unregistered_files, "unused_records": sorted(unused_records)}


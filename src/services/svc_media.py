# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Media Library, Domain/Type Separation, SHA-256 Deduplication, Thumbnails & Backdrops.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import hashlib
import io
import ipaddress
import json
import mimetypes
import os
import re
import tempfile
import warnings
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from src.domain.dom_security import sanitize_filename_stem, sanitize_slug, sanitize_url
from src.domain.dom_service_payload_contracts import (
    Cms_Media_Asset_External_Url_Registration_Contract,
    Cms_Media_Asset_Upload_Registration_Contract,
)
from src.domain.dom_videos import extract_youtube_video_id
from src.infra.inf_time import utc_now_iso

from PIL import Image, ImageOps, UnidentifiedImageError

from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths, fsync_file, restore_bytes_or_unlink, write_bytes_atomic
from src.services.svc_entity_crud import EntityCRUDService
from src.infra.inf_schema_fields import FIELDS

THUMB_MAX_SIZE = (360, 240)
THUMB_QUALITY = 80
Image.MAX_IMAGE_PIXELS = 25_000_000

MEDIA_DOMAINS = ("branding", "seo", "site", "content", "theme", "download", "external")
RETAINED_DOMAINS = frozenset({"branding", "seo", "site", "theme", "download", "external"})
MEDIA_TYPES = ("image", "gif", "video", "audio", "font", "document", "diagram", "archive", "youtube", "embed")
_EXTERNAL_BLOCKED_HOSTS = frozenset({"localhost", "localhost.localdomain", "0.0.0.0", "127.0.0.1", "::1"})
MEDIA_ROLES = (
    "unassigned",
    "logo",
    "favicon",
    "og_default",
    "backdrop_light",
    "backdrop_dark",
    "hero",
    "featured",
    "inline",
    "avatar",
    "ad_banner",
    "attachment",
)

ALLOWED_RASTER_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".avif"})
ALLOWED_VIDEO_EXTENSIONS = frozenset({".mp4", ".webm"})
ALLOWED_AUDIO_EXTENSIONS = frozenset({".mp3", ".wav", ".ogg"})
ALLOWED_FONT_EXTENSIONS = frozenset({".woff2", ".woff"})
ALLOWED_DOCUMENT_EXTENSIONS = frozenset({".pdf"})
ALLOWED_DIAGRAM_EXTENSIONS = frozenset({".json", ".bejson"})
ALLOWED_ARCHIVE_EXTENSIONS = frozenset({".zip"})
ALLOWED_NON_RASTER_MEDIA_EXTENSIONS = (
    ALLOWED_VIDEO_EXTENSIONS
    | ALLOWED_AUDIO_EXTENSIONS
    | ALLOWED_FONT_EXTENSIONS
    | ALLOWED_DOCUMENT_EXTENSIONS
    | ALLOWED_DIAGRAM_EXTENSIONS
    | ALLOWED_ARCHIVE_EXTENSIONS
)
ALLOWED_MEDIA_EXTENSIONS = ALLOWED_RASTER_EXTENSIONS | ALLOWED_NON_RASTER_MEDIA_EXTENSIONS
FORBIDDEN_ACTIVE_EXTENSIONS = frozenset(
    {".html", ".htm", ".xhtml", ".svg", ".svgz", ".xml", ".js", ".mjs", ".cjs", ".css", ".php", ".jsp", ".asp", ".aspx"}
)


def normalize_media_domain(raw_domain: str) -> str:
    """Normalize media domain."""
    candidate = (raw_domain or "content").strip().lower()
    if candidate not in MEDIA_DOMAINS:
        raise ValueError(f"Unsupported media domain: {raw_domain!r}. Allowed: {', '.join(MEDIA_DOMAINS)}")
    return candidate


def normalize_media_role(raw_role: str) -> str:
    """Normalize media role."""
    candidate = (raw_role or "unassigned").strip().lower()
    if candidate not in MEDIA_ROLES:
        return "unassigned"
    return candidate


def is_external_media_url(value: Optional[str]) -> bool:
    """Return True when value is an http(s) external media URL rather than a local relative path."""
    cleaned = str(value or "").strip().lower()
    return cleaned.startswith("https://") or cleaned.startswith("http://")


def _is_disallowed_external_host(hostname: str) -> bool:
    """Return whether disallowed external host."""
    host = (hostname or "").strip().lower().strip("[]")
    if not host or host in _EXTERNAL_BLOCKED_HOSTS or host.endswith(".local"):
        return True
    try:
        ip_obj = ipaddress.ip_address(host)
        return (
            bool(ip_obj.is_private
            or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_unspecified)
        )
    except ValueError:
        return False


def _infer_external_type_and_mime(ext: str) -> Tuple[str, str]:
    """Infer external type and mime."""
    if ext == ".gif":
        return ("gif", "image/gif")
    if ext in ALLOWED_RASTER_EXTENSIONS:
        return ("image", mimetypes.guess_type(f"asset{ext}")[0] or "image/webp")
    if ext in ALLOWED_VIDEO_EXTENSIONS:
        return ("video", mimetypes.guess_type(f"asset{ext}")[0] or "video/mp4")
    if ext in ALLOWED_AUDIO_EXTENSIONS:
        return ("audio", mimetypes.guess_type(f"asset{ext}")[0] or "audio/mpeg")
    if ext in ALLOWED_DOCUMENT_EXTENSIONS:
        return ("document", "application/pdf")
    return ("embed", "text/uri-list")


def normalize_external_media_url(raw_url: str, requested_type: str = "") -> Tuple[str, str, str, str]:
    """Validate and normalize an external media
        or YouTube URL into (canonical_url, media_type, mime_type, aspect_ratio)."""
    raw_stripped = str(raw_url or "").strip()
    if any(char.isspace() or char in "\"'<>`\\" or ord(char) < 32 for char in raw_stripped):
        raise ValueError("External media URL contains disallowed whitespace or quote characters.")
    cleaned = sanitize_url(raw_stripped, allow_relative=False, default="")
    if not cleaned:
        raise ValueError("External media URL must be a valid http:// or https:// URL.")
    parsed = urlparse(cleaned)
    if parsed.username or parsed.password:
        raise ValueError("External media URL must not include embedded credentials.")
    if _is_disallowed_external_host(parsed.hostname or ""):
        raise ValueError("External media URL cannot target localhost, loopback, or private network addresses.")

    yt_id = extract_youtube_video_id(cleaned)
    if yt_id:
        return (
            f"https://www.youtube-nocookie.com/embed/{yt_id}",
            "youtube",
            "text/html; profile=youtube-embed",
            "16:9",
        )

    ext = Path(parsed.path or "").suffix.lower()
    inferred_type, inferred_mime = _infer_external_type_and_mime(ext)
    explicit = (requested_type or "").strip().lower()
    if explicit in ("image", "gif", "video", "audio", "document", "embed"):
        inferred_type = explicit
    return (cleaned, inferred_type, inferred_mime, "")


def _safe_filename(original_name: str) -> str:
    """Perform safe filename."""
    base = Path(original_name or "asset.bin").name
    ext = Path(base).suffix.lower()
    stem = sanitize_filename_stem(Path(base).stem if ext else base, fallback="asset")
    return f"{stem}{ext}" if ext else stem


def _has_valid_signature(ext: str, head: bytes, raw_bytes: bytes) -> bool:
    """Magic-byte check for non-raster uploads so a mislabeled/polyglot file cannot masquerade as media."""
    if ext == ".pdf":
        return head.startswith(b"%PDF-")
    if ext == ".mp4":
        return head[4:8] == b"ftyp"
    if ext == ".webm":
        return head.startswith(b"\x1a\x45\xdf\xa3")
    if ext == ".mp3":
        return head.startswith(b"ID3") or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)
    if ext == ".wav":
        return head[:4] == b"RIFF" and head[8:12] == b"WAVE"
    if ext == ".ogg":
        return head.startswith(b"OggS")
    if ext == ".woff2":
        return head.startswith(b"wOF2")
    if ext == ".woff":
        return head.startswith(b"wOFF")
    if ext == ".zip":
        return head.startswith(b"PK")
    if ext in (".json", ".bejson"):
        try:
            json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return False
    return True


def _validate_raster_bytes(safe_name: str, raw_bytes: bytes) -> None:
    """Validate raster bytes."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)  # 25M-50M px: reject, don't just warn
            with Image.open(io.BytesIO(raw_bytes)) as probe:
                probe.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning, OSError) as exc:
        raise ValueError(f"Uploaded file '{safe_name}' is not a valid raster image.") from exc


def _validate_avif_bytes(safe_name: str, raw_bytes: bytes) -> None:
    """Validate avif bytes."""
    header = raw_bytes[:32]
    is_avif_brand = any(brand in header[8:32] for brand in (b"avif", b"avis", b"mif1"))
    if len(header) < 12 or header[4:8] != b"ftyp" or not is_avif_brand:
        raise ValueError(f"Uploaded file '{safe_name}' is not a valid AVIF image.")


_EXIF_STRIP_FORMATS = {
    ".jpg": ("JPEG", {"quality": 92, "optimize": True}),
    ".jpeg": ("JPEG", {"quality": 92, "optimize": True}),
    ".png": ("PNG", {"optimize": True}),
    ".webp": ("WEBP", {"quality": 90}),
}


def strip_raster_exif_bytes(safe_name: str, raw_bytes: bytes) -> bytes:
    """Strip EXIF, GPS, and camera metadata from JPEG/PNG/WebP uploads while preserving visual orientation."""
    ext_lower = Path(safe_name).suffix.lower()
    fmt_spec = _EXIF_STRIP_FORMATS.get(ext_lower)
    if fmt_spec is None:
        return raw_bytes
    pil_format, save_kwargs = fmt_spec
    with Image.open(io.BytesIO(raw_bytes)) as src_img:
        transposed = ImageOps.exif_transpose(src_img)
        if pil_format == "JPEG" and transposed.mode not in ("RGB", "L"):
            transposed = transposed.convert("RGB")
        clean_img = transposed.copy()
        clean_img.info.clear()
        buf = io.BytesIO()
        clean_img.save(buf, format=pil_format, **save_kwargs)
        return buf.getvalue()


def validate_media_upload(safe_name: str, raw_bytes: bytes) -> None:
    """Enforce extension allowlist and verify magic bytes/structure to block stored XSS and mislabeled files."""
    ext = Path(safe_name).suffix.lower()
    if ext in FORBIDDEN_ACTIVE_EXTENSIONS or ext not in ALLOWED_MEDIA_EXTENSIONS:
        raise ValueError(f"Unsupported or disallowed media file extension: {ext or '(none)'!r}")
    if ext == ".avif":
        _validate_avif_bytes(safe_name, raw_bytes)
    elif ext in ALLOWED_RASTER_EXTENSIONS:
        _validate_raster_bytes(safe_name, raw_bytes)
    elif not _has_valid_signature(ext, raw_bytes[:16], raw_bytes):
        raise ValueError(f"Uploaded file '{safe_name}' content does not match its {ext} extension.")


def _is_animated_webp(raw_bytes: bytes) -> bool:
    """Return whether animated webp."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            return bool(getattr(opened, "is_animated", False))
    except (UnidentifiedImageError, OSError):
        return False


def classify_media_type(safe_name: str, raw_bytes: bytes) -> str:
    """Classify validated upload into a semantic media type (detecting animated GIF/WEBP)."""
    ext = Path(safe_name).suffix.lower()
    if ext == ".gif" or (ext == ".webp" and _is_animated_webp(raw_bytes)):
        return "gif"
    if ext in ALLOWED_RASTER_EXTENSIONS:
        return "image"
    if ext in ALLOWED_VIDEO_EXTENSIONS:
        return "video"
    if ext in ALLOWED_AUDIO_EXTENSIONS:
        return "audio"
    if ext in ALLOWED_FONT_EXTENSIONS:
        return "font"
    if ext in ALLOWED_DOCUMENT_EXTENSIONS:
        return "document"
    if ext in ALLOWED_DIAGRAM_EXTENSIONS:
        return "diagram"
    if ext in ALLOWED_ARCHIVE_EXTENSIONS:
        return "archive"
    return "document"


def thumbnail_filename(rel_filename: str) -> str:
    """Return a collision-free thumbnail filename scoped by domain and extension (FS-01)."""
    normalized = str(rel_filename or "").replace("\\", "/").strip("/")
    safe_key = re.sub(r"[^A-Za-z0-9._-]+", "__", normalized.replace("/", "__"))
    return f"{safe_key}_thumb.webp"


def generate_thumbnail(image: Image.Image, thumbs_dir: Path, rel_filename: str) -> Path:
    """Write a standardized 360x240 WEBP thumbnail into thumbs_dir."""
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    thumb_path = thumbs_dir / thumbnail_filename(rel_filename)
    with image.copy() as thumb_copy:
        thumb_copy.thumbnail(THUMB_MAX_SIZE)
        thumb_copy.save(thumb_path, "WEBP", quality=THUMB_QUALITY)
    return thumb_path


class MediaService:
    """Manages domain-separated MediaAsset Format 105 records, SHA-256 dedup, _thumbs/, and brand backdrops."""

    def __init__(self, paths: CMSPaths) -> None:
        """Initialize MediaService."""
        self.paths = paths
        self.db = DB105Gateway(paths)
        self.crud = EntityCRUDService(paths)

    def list_assets(self, domain: str = "", media_type: str = "") -> List[Dict[str, Any]]:
        """List assets."""
        assets = self.db.load_records("MediaAsset")
        norm_domain = domain.strip().lower()
        norm_type = media_type.strip().lower()
        if norm_domain:
            assets = [row for row in assets if (row.get(FIELDS.ASSET_DOMAIN) or "content") == norm_domain]
        if norm_type:
            assets = [row for row in assets if (row.get(FIELDS.ASSET_MEDIA_TYPE) or "") == norm_type]
        return assets

    def upload_bytes(
        self,
        original_name: str,
        raw_bytes: bytes,
        caption: str = "",
        domain: str = "content",
        role: str = "unassigned",
        keep_unused: bool | None = None,
        assoc_entity: str = "",
        assoc_uuid: str = "",
        strip_exif: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Validate extension/magic bytes, dedup by (SHA-256, domain), store under assets/<domain>/, and register."""
        clean_domain = normalize_media_domain(domain)
        clean_role = normalize_media_role(role)
        safe_name = _safe_filename(original_name)
        validate_media_upload(safe_name, raw_bytes)
        should_strip = strip_exif
        if should_strip is None:
            cfg_val = str(self.crud.get_site_config_map().get("strip_exif_on_upload", "false") or "").strip().lower()
            should_strip = cfg_val in ("1", "true", "yes", "on")
        if should_strip:
            raw_bytes = strip_raster_exif_bytes(safe_name, raw_bytes)
        media_type = classify_media_type(safe_name, raw_bytes)
        retain_flag = (clean_domain in RETAINED_DOMAINS) if keep_unused is None else bool(keep_unused)

        domain_dir = self.paths.asset_domain_dir(clean_domain)
        domain_dir.mkdir(parents=True, exist_ok=True)
        self.paths.thumbs_dir.mkdir(parents=True, exist_ok=True)

        sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
        ext_lower = Path(safe_name).suffix.lower()
        aspect_ratio = ""
        is_raster = ext_lower in ALLOWED_RASTER_EXTENSIONS and ext_lower != ".avif"

        with self.db.write_lock():
            for existing_asset in self.db.load_records("MediaAsset"):
                if (
                    existing_asset.get(FIELDS.ASSET_FILE_HASH) == sha256_hex
                    and (existing_asset.get(FIELDS.ASSET_DOMAIN) or "content") == clean_domain
                ):
                    return {"deduplicated": True, "asset": existing_asset}

            dest_path = self.paths.resolve_confined(f"{clean_domain}/{safe_name}", self.paths.assets_dir)
            if dest_path.exists():
                safe_name = f"{dest_path.stem}_{sha256_hex[:8]}{dest_path.suffix}"
                dest_path = self.paths.resolve_confined(f"{clean_domain}/{safe_name}", self.paths.assets_dir)

            write_bytes_atomic(dest_path, raw_bytes)
            rel_filename = f"{clean_domain}/{safe_name}"
            mime_type, _ = mimetypes.guess_type(safe_name)

            if is_raster:
                with Image.open(io.BytesIO(raw_bytes)) as opened_image:
                    width, height = opened_image.size
                    aspect_ratio = f"{width}:{height}"
                    generate_thumbnail(opened_image, self.paths.thumbs_dir, rel_filename)

            upload_registration_contract = Cms_Media_Asset_Upload_Registration_Contract(
                media_asset_relative_filename=rel_filename,
                media_asset_original_filename=original_name,
                media_asset_sha256_digest=sha256_hex,
                media_asset_raw_payload_bytes=raw_bytes,
                media_asset_mime_type=mime_type,
                media_asset_aspect_ratio=aspect_ratio,
                media_asset_caption_text=caption,
                media_asset_storage_domain=clean_domain,
                media_asset_media_type=media_type,
                media_asset_usage_role=clean_role,
                media_asset_retain_unused_flag=retain_flag,
                media_asset_associated_entity_name=assoc_entity,
                media_asset_associated_record_uuid=assoc_uuid,
            )
            try:
                asset_record = self._register_upload(upload_registration_contract)
            except Exception:
                dest_path.unlink(missing_ok=True)
                (self.paths.thumbs_dir / thumbnail_filename(rel_filename)).unlink(missing_ok=True)
                raise
        return {"deduplicated": False, "asset": asset_record}

    def _register_upload(
        self,
        upload_registration_contract: Cms_Media_Asset_Upload_Registration_Contract,
    ) -> Dict[str, Any]:
        """Register an uploaded MediaAsset record from a frozen taxonomy contract."""
        storage_domain = upload_registration_contract.media_asset_storage_domain
        usage_role = upload_registration_contract.media_asset_usage_role
        return self.crud.create_record(
            "MediaAsset",
            {
                "asset_filename": upload_registration_contract.media_asset_relative_filename,
                "asset_original_name": upload_registration_contract.media_asset_original_filename,
                "asset_file_hash": upload_registration_contract.media_asset_sha256_digest,
                "asset_file_size": len(upload_registration_contract.media_asset_raw_payload_bytes),
                "asset_mime_type": upload_registration_contract.media_asset_mime_type or "application/octet-stream",
                "asset_aspect_ratio": upload_registration_contract.media_asset_aspect_ratio,
                "asset_caption": upload_registration_contract.media_asset_caption_text,
                "asset_is_brand_default": storage_domain == "branding" and usage_role in (
                    "backdrop_light",
                    "backdrop_dark",
                    "logo",
                ),
                "asset_domain": storage_domain,
                "asset_media_type": upload_registration_contract.media_asset_media_type,
                "asset_role": usage_role,
                "asset_keep_unused": upload_registration_contract.media_asset_retain_unused_flag,
                "asset_assoc_entity": (upload_registration_contract.media_asset_associated_entity_name or "").strip(),
                "asset_assoc_uuid": (upload_registration_contract.media_asset_associated_record_uuid or "").strip(),
                "asset_uploaded_at": utc_now_iso(),
            },
        )

    def register_external_url_from_contract(
        self,
        external_url_registration_contract: Cms_Media_Asset_External_Url_Registration_Contract,
    ) -> Dict[str, Any]:
        """Register an external media URL using a frozen taxonomy contract."""
        return self.register_external_url(
            raw_url=external_url_registration_contract.media_asset_external_url,
            title=external_url_registration_contract.media_asset_title_text,
            caption=external_url_registration_contract.media_asset_caption_text,
            domain=external_url_registration_contract.media_asset_storage_domain,
            role=external_url_registration_contract.media_asset_usage_role,
            media_type=external_url_registration_contract.media_asset_media_type,
            keep_unused=external_url_registration_contract.media_asset_retain_unused_flag,
            assoc_entity=external_url_registration_contract.media_asset_associated_entity_name,
            assoc_uuid=external_url_registration_contract.media_asset_associated_record_uuid,
            also_add_to_video_hub=external_url_registration_contract.media_asset_also_add_to_video_hub_flag,
        )

    def register_external_url(
        self,
        raw_url: str,
        title: str = "",
        caption: str = "",
        domain: str = "external",
        role: str = "unassigned",
        media_type: str = "",
        keep_unused: bool = True,
        assoc_entity: str = "",
        assoc_uuid: str = "",
        also_add_to_video_hub: bool = False,
    ) -> Dict[str, Any]:
        """Validate, normalize, deduplicate, and register an external media or YouTube embed URL in MediaAsset."""
        clean_domain = normalize_media_domain(domain)
        clean_role = normalize_media_role(role)
        canonical_url, resolved_type, resolved_mime, aspect_ratio = normalize_external_media_url(
            raw_url, requested_type=media_type
        )
        sha256_hex = hashlib.sha256(f"external:{canonical_url}".encode("utf-8")).hexdigest()
        parsed = urlparse(canonical_url)
        clean_title = (title or "").strip()
        fallback_name = Path(parsed.path).name or parsed.hostname or canonical_url
        original_name = clean_title or fallback_name
        with self.db.write_lock():
            for existing_asset in self.db.load_records("MediaAsset"):
                if (
                    existing_asset.get(FIELDS.ASSET_FILE_HASH) == sha256_hex
                    and (existing_asset.get(FIELDS.ASSET_DOMAIN) or "content") == clean_domain
                ):
                    return {"deduplicated": True, "asset": existing_asset, "video_hub_added": False}
            asset_record = self.crud.create_record(
                "MediaAsset",
                {
                    "asset_filename": canonical_url,
                    "asset_original_name": original_name,
                    "asset_file_hash": sha256_hex,
                    "asset_file_size": 0,
                    "asset_mime_type": resolved_mime,
                    "asset_aspect_ratio": aspect_ratio,
                    "asset_caption": (caption or "").strip() or clean_title,
                    "asset_is_brand_default": False,
                    "asset_domain": clean_domain,
                    "asset_media_type": resolved_type,
                    "asset_role": clean_role,
                    "asset_keep_unused": bool(keep_unused),
                    "asset_assoc_entity": (assoc_entity or "").strip(),
                    "asset_assoc_uuid": (assoc_uuid or "").strip(),
                    "asset_uploaded_at": utc_now_iso(),
                },
            )
            video_hub_added = (
                self._sync_external_to_video_hub(canonical_url, resolved_type, clean_title or original_name, sha256_hex)
                if also_add_to_video_hub and resolved_type in ("youtube", "video", "embed")
                else False
            )
        return {"deduplicated": False, "asset": asset_record, "video_hub_added": video_hub_added}

    def _sync_external_to_video_hub(
        self, canonical_url: str, resolved_type: str, video_title: str, sha256_hex: str
    ) -> bool:
        """Synchronize external to video hub."""
        existing_videos = self.db.load_records("ExternalMedia")
        if any((row.get(FIELDS.EXTMEDIA_URL) or "").strip() == canonical_url for row in existing_videos):
            return False
        self.crud.create_record(
            "ExternalMedia",
            {
                "extmedia_slug": sanitize_slug(video_title, fallback=f"ext-{sha256_hex[:8]}"),
                "extmedia_title": video_title,
                "extmedia_type": "youtube" if resolved_type == "youtube" else "embed",
                "extmedia_url": canonical_url,
                "extmedia_duration_sec": 0,
                "extmedia_duration_formatted": "00:00",
                "extmedia_cat_uuid_fk": None,
                "extmedia_thumb_asset_fk": None,
            },
        )
        return True

    def update_asset_metadata(self, asset_uuid: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Update retention, role, caption, or entity association on an existing MediaAsset."""
        allowed_keys = {
            "asset_caption",
            "asset_role",
            "asset_keep_unused",
            "asset_assoc_entity",
            "asset_assoc_uuid",
        }
        filtered: Dict[str, Any] = {}
        for key, value in updates.items():
            if key not in allowed_keys:
                continue
            if key == "asset_role":
                filtered[key] = normalize_media_role(str(value))
            elif key == "asset_keep_unused":
                filtered[key] = bool(value)
            else:
                filtered[key] = str(value or "").strip()
        if not filtered:
            return {"record_uuid": asset_uuid, "updated": []}
        return self.db.update_record("MediaAsset", asset_uuid, filtered)

    def _resolve_media_disk_path(self, filename: str) -> Path:
        """Resolve confined on-disk path for images/, projects/, or assets/ media records."""
        clean_rel = str(filename or "").lstrip("/")
        if clean_rel.startswith("images/"):
            return self.paths.resolve_confined(clean_rel[len("images/"):], self.paths.images_dir)
        if clean_rel.startswith("projects/"):
            return self.paths.resolve_confined(clean_rel[len("projects/"):], self.paths.projects_media_dir)
        return self.paths.resolve_confined(clean_rel, self.paths.assets_dir)

    def delete_asset(self, asset_uuid: str) -> bool:
        """Delete asset."""
        with self.db.write_lock():
            asset_record = self.db.get_record_by_uuid("MediaAsset", asset_uuid)
            if not asset_record:
                return False
            if asset_record.get(FIELDS.ASSET_IS_BRAND_DEFAULT):
                raise ValueError("Default brand assets cannot be deleted.")
            filename = asset_record.get(FIELDS.ASSET_FILENAME)
            self.db.delete_record("MediaAsset", asset_uuid)
            if filename and not is_external_media_url(filename):
                still_referenced = any(
                    row.get(FIELDS.ASSET_FILENAME) == filename for row in self.db.load_records("MediaAsset")
                )
                if not still_referenced:
                    target = self._resolve_media_disk_path(filename)
                    target.unlink(missing_ok=True)
                    thumb_path = self.paths.thumbs_dir / thumbnail_filename(filename)
                    thumb_path.unlink(missing_ok=True)
        return True

    def get_site_favicon(self) -> Optional[Dict[str, Any]]:
        """Return the active site favicon MediaAsset row, if configured."""
        for asset_row in self.db.load_records("MediaAsset"):
            if (asset_row.get(FIELDS.ASSET_ROLE) or "") == "favicon" and asset_row.get(FIELDS.ASSET_FILENAME):
                return asset_row
        return None

    def _upsert_favicon_record_unlocked(
        self,
        rel_filename: str,
        safe_name: str,
        sha256_hex: str,
        file_size: int,
        now_iso: str,
    ) -> Dict[str, Any]:
        """Perform upsert favicon record unlocked on MediaService."""
        existing_favicon_row = None
        for asset_row in self.db.load_records("MediaAsset"):
            if asset_row.get(FIELDS.ASSET_FILENAME) == rel_filename:
                existing_favicon_row = asset_row
            elif (asset_row.get(FIELDS.ASSET_ROLE) or "") == "favicon":
                self.db.update_record("MediaAsset", asset_row[FIELDS.RECORD_UUID], {"asset_role": "unassigned"})

        meta_fields = {
            "asset_original_name": safe_name,
            "asset_file_hash": sha256_hex,
            "asset_file_size": file_size,
            "asset_mime_type": "image/x-icon",
            "asset_aspect_ratio": "1:1",
            "asset_caption": "Site Favicon",
            "asset_is_brand_default": True,
            "asset_domain": "branding",
            "asset_media_type": "image",
            "asset_role": "favicon",
            "asset_keep_unused": True,
            "asset_assoc_entity": "SiteConfig",
            "asset_assoc_uuid": "",
            "asset_uploaded_at": now_iso,
        }
        if existing_favicon_row is not None:
            self.db.update_record("MediaAsset", existing_favicon_row[FIELDS.RECORD_UUID], meta_fields)
            return self.db.get_record_by_uuid(
                "MediaAsset",
                existing_favicon_row[FIELDS.RECORD_UUID]
            ) or existing_favicon_row
        return self.db.add_record("MediaAsset", {"asset_filename": rel_filename, **meta_fields})

    def set_site_favicon(self, original_name: str, raw_bytes: bytes) -> Dict[str, Any]:
        """Validate, convert to multi-size ICO, atomically store under assets/branding/favicon.ico, and register."""
        safe_name = _safe_filename(original_name or "favicon.png")
        ext = Path(safe_name).suffix.lower()
        if ext not in ALLOWED_RASTER_EXTENSIONS or ext == ".avif":
            raise ValueError("Favicon must be a PNG, ICO, WebP, JPG, or GIF image.")
        validate_media_upload(safe_name, raw_bytes)

        branding_dir = self.paths.branding_assets_dir
        branding_dir.mkdir(parents=True, exist_ok=True)
        self.paths.thumbs_dir.mkdir(parents=True, exist_ok=True)
        storage_target = branding_dir / "favicon.ico"
        rel_filename = "branding/favicon.ico"

        tmp_handle = tempfile.NamedTemporaryFile(dir=str(branding_dir), prefix=".favicon_", suffix=".ico", delete=False)
        tmp_path = Path(tmp_handle.name)
        tmp_handle.close()
        try:
            thumb_rgb: Optional[Image.Image] = None
            try:
                with Image.open(io.BytesIO(raw_bytes)) as opened_image:
                    with opened_image.convert("RGBA") as rgba_image:
                        rgba_image.save(tmp_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
                        thumb_rgb = rgba_image.convert("RGB")
            except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
                raise ValueError("Uploaded favicon is not a valid image.") from exc
            saved_bytes = tmp_path.read_bytes()
            sha256_hex = hashlib.sha256(saved_bytes).hexdigest()
            file_size = len(saved_bytes)
            now_iso = utc_now_iso()
            try:
                fsync_file(tmp_path)
                with self.db.write_lock():
                    prior_bytes = storage_target.read_bytes() if storage_target.is_file() else None
                    os.replace(tmp_path, storage_target)
                    asset_record = self._finalize_favicon_unlocked(
                        storage_target, prior_bytes, thumb_rgb, rel_filename, safe_name, sha256_hex, file_size, now_iso
                    )
            finally:
                if thumb_rgb is not None:
                    thumb_rgb.close()
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

        return {"asset": asset_record, "path": str(storage_target), "file_hash": sha256_hex, "file_size": file_size}

    def _finalize_favicon_unlocked(
        self,
        storage_target: Path,
        prior_bytes: Optional[bytes],
        thumb_rgb: Optional[Image.Image],
        rel_filename: str,
        safe_name: str,
        sha256_hex: str,
        file_size: int,
        now_iso: str,
    ) -> Dict[str, Any]:
        """Generate favicon thumbnail and upsert MediaAsset, rolling back disk file on failure."""
        try:
            generate_thumbnail(thumb_rgb, self.paths.thumbs_dir, rel_filename)
            return self._upsert_favicon_record_unlocked(rel_filename, safe_name, sha256_hex, file_size, now_iso)
        except Exception:
            restore_bytes_or_unlink(storage_target, prior_bytes)
            raise

    def _finalize_backdrop_unlocked(
        self,
        storage_target: Path,
        prior_bytes: Optional[bytes],
        saved_bytes: bytes,
        rel_filename: str,
        sha256_hex: str,
        file_size: int,
    ) -> None:
        """Generate backdrop thumbnail and sync MediaAsset row, rolling back disk file on failure."""
        try:
            with Image.open(io.BytesIO(saved_bytes)) as final_img:
                with final_img.convert("RGB") as final_rgb:
                    generate_thumbnail(final_rgb, self.paths.thumbs_dir, rel_filename)
            for asset_row in self.db.load_records("MediaAsset"):
                if asset_row.get(FIELDS.ASSET_FILENAME) == rel_filename:
                    self.db.update_record(
                        "MediaAsset",
                        asset_row[FIELDS.RECORD_UUID],
                        {
                            "asset_file_hash": sha256_hex,
                            "asset_file_size": file_size,
                            "asset_uploaded_at": utc_now_iso(),
                        },
                    )
                    break
        except Exception:
            restore_bytes_or_unlink(storage_target, prior_bytes)
            raise

    def swap_default_backdrop(self, theme_name: str, raw_bytes: bytes) -> Dict[str, Any]:
        """Atomically swap feed_img_light.webp or feed_img_dark.webp under write_lock + sync metadata (FS-05)."""
        backdrop_name = "feed_img_light.webp" if (theme_name or "").lower() == "light" else "feed_img_dark.webp"
        branding_dir = self.paths.branding_assets_dir
        branding_dir.mkdir(parents=True, exist_ok=True)
        storage_target = branding_dir / backdrop_name
        rel_filename = f"branding/{backdrop_name}"

        tmp_handle = tempfile.NamedTemporaryFile(
            dir=str(branding_dir),
            prefix=".backdrop_",
            suffix=".webp",
            delete=False
        )
        tmp_path = Path(tmp_handle.name)
        tmp_handle.close()
        try:
            with Image.open(io.BytesIO(raw_bytes)) as opened_image:
                with opened_image.convert("RGB") as rgb_image:
                    rgb_image.save(tmp_path, "WEBP", quality=88)
            saved_bytes = tmp_path.read_bytes()
            sha256_hex = hashlib.sha256(saved_bytes).hexdigest()
            file_size = len(saved_bytes)
            fsync_file(tmp_path)
            with self.db.write_lock():
                prior_bytes = storage_target.read_bytes() if storage_target.is_file() else None
                os.replace(tmp_path, storage_target)
                self._finalize_backdrop_unlocked(
                    storage_target, prior_bytes, saved_bytes, rel_filename, sha256_hex, file_size
                )
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
            tmp_path.unlink(missing_ok=True)
            raise ValueError("Uploaded backdrop is not a valid image.") from exc
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

        return {"swapped": backdrop_name, "path": str(storage_target), "file_hash": sha256_hex, "file_size": file_size}

    def _scan_assets_on_disk(self) -> Set[str]:
        """Perform scan assets on disk on MediaService."""
        if not self.paths.assets_dir.exists():
            return set()
        found: Set[str] = set()
        for asset_path in self.paths.assets_dir.rglob("*"):
            if not asset_path.is_file() or asset_path.name.startswith("."):
                continue
            rel_posix = asset_path.relative_to(self.paths.assets_dir).as_posix()
            if not rel_posix.startswith("_thumbs/"):
                found.add(rel_posix)
        return found

    def _collect_referenced_asset_uuids(self) -> Set[str]:
        """Collect referenced asset uuids."""
        referenced_uuids: Set[str] = set()
        fk_sources = (
            ("AuthorProfile", ("author_avatar_asset_fk",)),
            ("AdUnit", ("ad_banner_asset_fk",)),
            ("PageRecord", ("page_featured_asset_fk", "page_og_asset_fk")),
            ("ProjectShowcase", ("project_featured_asset_fk",)),
            ("ExternalMedia", ("extmedia_thumb_asset_fk",)),
            ("StandaloneApp", ("app_featured_asset_fk",)),
        )
        for entity_name, fk_cols in fk_sources:
            for row in self.db.load_records(entity_name):
                referenced_uuids.update(row.get(col) for col in fk_cols if row.get(col))
        return referenced_uuids

    def audit_orphan_assets(self) -> Dict[str, List[str]]:
        """Find unregistered files on disk and unreferenced, unpinned content MediaAsset records."""
        records = self.db.load_records("MediaAsset")
        registered = {
            row.get(FIELDS.ASSET_FILENAME)
            for row in records
            if row.get(FIELDS.ASSET_FILENAME) and not is_external_media_url(row.get(FIELDS.ASSET_FILENAME))
        }
        on_disk = self._scan_assets_on_disk()
        referenced_uuids = self._collect_referenced_asset_uuids()
        unused_records = [
            row[FIELDS.ASSET_FILENAME]
            for row in records
            if not (row.get(FIELDS.ASSET_IS_BRAND_DEFAULT) or row.get(FIELDS.ASSET_KEEP_UNUSED))
            and (row.get(FIELDS.ASSET_DOMAIN) or "content") not in RETAINED_DOMAINS
            and not (row.get(FIELDS.ASSET_ASSOC_UUID) or "").strip()
            and row[FIELDS.RECORD_UUID] not in referenced_uuids
        ]
        return {
            "unregistered_files": sorted(on_disk - registered),
            "unused_records": sorted(unused_records),
            "missing_files": sorted(registered - on_disk),
        }

    def _collect_all_entity_uuids(self) -> Set[str]:
        """Collect all entity uuids."""
        active_uuids: Set[str] = set()
        for entity_name in self.db.list_entity_names():
            for row in self.db.load_records(entity_name):
                rec_uuid = str(row.get(FIELDS.RECORD_UUID) or "").strip()
                if rec_uuid:
                    active_uuids.add(rec_uuid)
        return active_uuids

    def _scan_orphaned_bodies(self) -> List[str]:
        """Perform scan orphaned bodies on MediaService."""
        bodies_dir = self.paths.content_bodies_dir
        if not bodies_dir.exists() or bodies_dir.is_symlink():
            return []
        active_uuids = self._collect_all_entity_uuids()
        orphans: List[str] = []
        suffix = ".105a.bejson"
        for body_path in bodies_dir.iterdir():
            if body_path.is_symlink() or not body_path.is_file() or body_path.name.startswith("."):
                continue
            if not body_path.name.endswith(suffix):
                continue
            owner_uuid = body_path.name[: -len(suffix)]
            if owner_uuid not in active_uuids:
                orphans.append(body_path.name)
        return sorted(orphans)

    def _scan_orphaned_thumbs(self, on_disk: Set[str]) -> List[str]:
        """Perform scan orphaned thumbs on MediaService."""
        thumbs_dir = self.paths.thumbs_dir
        if not thumbs_dir.exists() or thumbs_dir.is_symlink():
            return []
        valid_thumbs = {thumbnail_filename(rel_name) for rel_name in on_disk}
        valid_thumbs.update(f"{Path(rel_name).stem}_thumb.webp" for rel_name in on_disk)
        orphans: List[str] = []
        for thumb_path in thumbs_dir.iterdir():
            if thumb_path.is_symlink() or not thumb_path.is_file() or thumb_path.name.startswith("."):
                continue
            if thumb_path.name not in valid_thumbs:
                orphans.append(thumb_path.name)
        return sorted(orphans)

    def audit_orphaned_storage(self) -> Dict[str, Any]:
        """Audit unregistered asset files, unused records, missing files, orphaned content bodies,
            and orphaned thumbs."""
        base_audit = self.audit_orphan_assets()
        on_disk = self._scan_assets_on_disk()
        orphaned_bodies = self._scan_orphaned_bodies()
        orphaned_thumbs = self._scan_orphaned_thumbs(on_disk)

        reclaimable_bytes = 0
        for rel_file in base_audit["unregistered_files"]:
            candidate = self.paths.resolve_confined(rel_file, self.paths.assets_dir)
            if candidate.is_file() and not candidate.is_symlink():
                reclaimable_bytes += candidate.stat().st_size
        for body_name in orphaned_bodies:
            candidate = self.paths.resolve_confined(body_name, self.paths.content_bodies_dir)
            if candidate.is_file() and not candidate.is_symlink():
                reclaimable_bytes += candidate.stat().st_size
        for thumb_name in orphaned_thumbs:
            candidate = self.paths.resolve_confined(thumb_name, self.paths.thumbs_dir)
            if candidate.is_file() and not candidate.is_symlink():
                reclaimable_bytes += candidate.stat().st_size

        return {
            "unregistered_files": base_audit["unregistered_files"],
            "unused_records": base_audit["unused_records"],
            "missing_files": base_audit["missing_files"],
            "orphaned_bodies": orphaned_bodies,
            "orphaned_thumbs": orphaned_thumbs,
            "reclaimable_bytes": reclaimable_bytes,
        }

    def _unlink_confined_files(self, names: List[str], root_dir: Path, dry_run: bool) -> Tuple[List[str], int]:
        """Perform unlink confined files on MediaService."""
        removed: List[str] = []
        freed = 0
        for rel_name in names:
            target = self.paths.resolve_confined(rel_name, root_dir)
            if not target.is_file() or target.is_symlink():
                continue
            file_size = target.stat().st_size
            if not dry_run:
                target.unlink(missing_ok=True)
            removed.append(rel_name)
            freed += file_size
        return removed, freed

    def garbage_collect_orphans(
        self,
        remove_unregistered: bool = True,
        remove_orphaned_bodies: bool = True,
        remove_orphaned_thumbs: bool = True,
        remove_unused_records: bool = False,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Reclaim orphaned media files, content_bodies, thumbnails, and optionally unreferenced MediaAsset rows."""
        with self.db.write_lock():
            audit = self.audit_orphaned_storage()
            freed_bytes = 0
            removed_unregistered: List[str] = []
            removed_bodies: List[str] = []
            removed_thumbs: List[str] = []
            removed_unused: List[str] = []

            if remove_unregistered:
                removed_unregistered, bytes_unreg = self._unlink_confined_files(
                    audit["unregistered_files"], self.paths.assets_dir, dry_run
                )
                freed_bytes += bytes_unreg
            if remove_orphaned_bodies:
                removed_bodies, bytes_bodies = self._unlink_confined_files(
                    audit["orphaned_bodies"], self.paths.content_bodies_dir, dry_run
                )
                freed_bytes += bytes_bodies
            if remove_orphaned_thumbs:
                removed_thumbs, bytes_thumbs = self._unlink_confined_files(
                    audit["orphaned_thumbs"], self.paths.thumbs_dir, dry_run
                )
                freed_bytes += bytes_thumbs
            if remove_unused_records and audit["unused_records"]:
                unused_set = set(audit["unused_records"])
                for asset_row in self.db.load_records("MediaAsset"):
                    filename = str(asset_row.get(FIELDS.ASSET_FILENAME) or "")
                    if filename not in unused_set:
                        continue
                    freed_bytes += int(asset_row.get(FIELDS.ASSET_FILE_SIZE) or 0)
                    if not dry_run:
                        self.delete_asset(asset_row[FIELDS.RECORD_UUID])
                    removed_unused.append(filename)

            total_removed = (
                len(removed_unregistered)
                + len(removed_bodies)
                + len(removed_thumbs)
                + len(removed_unused)
            )
            return {
                "dry_run": dry_run,
                "removed_unregistered": removed_unregistered,
                "removed_orphaned_bodies": removed_bodies,
                "removed_orphaned_thumbs": removed_thumbs,
                "removed_unused_records": removed_unused,
                "freed_bytes": freed_bytes,
                "total_removed": total_removed,
            }

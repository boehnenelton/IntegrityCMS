# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: ProjectShowcase Hub, Sub-Pages, Isolated Per-Project Media Subdirs & Optional Bindings.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from src.domain.dom_projects import (
    MAX_BODY_CHARS,
    MAX_SUB_PAGES,
    MAX_TITLE_LEN,
    PROJECT_IMAGE_SLOT_KEYS,
    PROJECT_MEDIA_SLOT_KEYS,
    RESERVED_PROJECT_SLUGS,
    RESERVED_SUB_SLUGS,
    normalize_external_links,
    normalize_project_bindings,
    normalize_project_status,
    normalize_sub_pages,
    parse_project_meta,
    serialize_project_meta,
)
from src.domain.dom_security import safe_int, sanitize_filename_stem, sanitize_slug, sanitize_url
from src.domain.dom_service_payload_contracts import (
    Cms_Project_Portfolio_Create_Payload_Contract,
    Cms_Project_Portfolio_Update_Payload_Contract,
)
from src.infra.inf_paths import CMSPaths, write_bytes_atomic
from src.infra.inf_time import utc_now_iso
from src.services.svc_entity_crud import EntityCRUDService
from src.domain.dom_gallery import encode_album_metadata
from src.services.svc_gallery import ImageGalleryService
from src.services.svc_media import thumbnail_filename
from src.services.svc_media import (
    ALLOWED_RASTER_EXTENSIONS,
    validate_media_upload,
    normalize_external_media_url,
)
from src.infra.inf_schema_fields import FIELDS

_ALLOWED_HERO_MEDIA_TYPES = frozenset({"image", "gif"})
_ALLOWED_README_EXTENSIONS = frozenset({".md", ".txt", ".markdown"})
_MAX_SUBTITLE_LEN = 500
_MAX_ERA_LEN = 32
_MAX_STACK_LEN = 300
_MAX_SLUG_LEN = 120


def _clean_project_media_filename(original_name: str, slot_key: str) -> str:
    """Perform clean project media filename."""
    raw_base = Path(original_name or "file.bin").name
    stem = sanitize_filename_stem(Path(raw_base).stem, fallback="asset")
    ext = Path(raw_base).suffix.lower()
    prefix = f"{slot_key}__"
    if stem.startswith(prefix):
        return f"{stem[:80]}{ext}"
    return f"{prefix}{stem[:64]}{ext}"


class ProjectService:
    """High-level manager for ProjectShowcase hubs, isolated media subdirs, sub-pages, and bindings."""

    def __init__(self, paths: CMSPaths) -> None:
        """Initialize ProjectService."""
        self.paths = paths
        self.crud = EntityCRUDService(paths)

    def _validate_fks(
        self,
        cat_uuid_fk: Optional[str],
        featured_asset_fk: Optional[str],
        doc_uuid_fk: Optional[str] = None,
    ) -> None:
        """Validate fks."""
        if cat_uuid_fk and not self.crud.get_record("Category", cat_uuid_fk):
            raise ValueError("Selected category does not exist.")
        if featured_asset_fk:
            asset = self.crud.get_record("MediaAsset", featured_asset_fk)
            if not asset:
                raise ValueError("Selected featured image asset does not exist.")
            media_type = str(asset.get(FIELDS.ASSET_MEDIA_TYPE) or "").lower()
            if media_type and media_type not in _ALLOWED_HERO_MEDIA_TYPES:
                raise ValueError("Featured project asset must be an image or GIF.")
        if doc_uuid_fk and not self.crud.get_record("DocumentRecord", doc_uuid_fk):
            raise ValueError("Selected documentation record does not exist.")

    def _unique_project_slug(self, candidate: str, exclude_uuid: Optional[str] = None) -> str:
        """Perform unique project slug on ProjectService."""
        base = sanitize_slug(str(candidate or "")[:_MAX_SLUG_LEN], fallback="project")
        if base in RESERVED_PROJECT_SLUGS:
            base = f"project-{base}"
        existing = {
            sanitize_slug(row.get(FIELDS.PROJECT_SLUG), fallback="")
            for row in self.crud.list_records("ProjectShowcase")
            if row[FIELDS.RECORD_UUID] != exclude_uuid
        }
        if base not in existing:
            return base
        suffix = 2
        while f"{base}-{suffix}" in existing:
            suffix += 1
        return f"{base}-{suffix}"

    @staticmethod
    def _assign_unique_sub_slug(candidate: str, used_slugs: Set[str]) -> str:
        """Perform assign unique sub slug on ProjectService."""
        base = sanitize_slug(str(candidate or "")[:_MAX_SLUG_LEN], fallback="page")
        if base in RESERVED_SUB_SLUGS:
            base = f"page-{base}"
        if base not in used_slugs:
            return base
        suffix = 2
        while f"{base}-{suffix}" in used_slugs:
            suffix += 1
        return f"{base}-{suffix}"

    @staticmethod
    def _prepare_bindings(raw_bindings: Optional[Dict[str, Any]], github_url: str) -> Dict[str, str]:
        """Perform prepare bindings on ProjectService."""
        merged = dict(raw_bindings or {})
        raw_video = str(merged.get("project_video_url") or "").strip()
        if raw_video:
            canonical_video, _, _, _ = normalize_external_media_url(raw_video)
            merged["project_video_url"] = canonical_video
        if github_url and not str(merged.get("project_repo") or "").strip():
            merged["project_repo"] = github_url
        return normalize_project_bindings(merged)

    @classmethod
    def _merge_bindings(
        cls,
        existing_bindings: Optional[Dict[str, Any]],
        incoming_bindings: Optional[Dict[str, Any]],
        github_url: str,
    ) -> Dict[str, str]:
        """Merge bindings."""
        merged = dict(existing_bindings or {})
        if incoming_bindings is not None:
            for badge_key, badge_value in incoming_bindings.items():
                if badge_key in PROJECT_MEDIA_SLOT_KEYS and not str(badge_value or "").strip():
                    continue
                merged[badge_key] = badge_value
        return cls._prepare_bindings(merged, github_url)

    def create_project_from_contract(
        self,
        project_create_payload_contract: Cms_Project_Portfolio_Create_Payload_Contract,
    ) -> Dict[str, Any]:
        """Create a portfolio Project record from a frozen taxonomy payload contract."""
        return self.create_project(
            title=project_create_payload_contract.project_title_text,
            slug=project_create_payload_contract.project_url_slug,
            subtitle=project_create_payload_contract.project_subtitle_text,
            era=project_create_payload_contract.project_bejson_era_label,
            tech_stack=project_create_payload_contract.project_technology_stack_text,
            cat_uuid_fk=project_create_payload_contract.project_category_taxonomy_fk_uuid,
            featured_asset_fk=project_create_payload_contract.project_featured_media_asset_fk_uuid,
            github_url=project_create_payload_contract.project_github_repository_url,
            demo_url=project_create_payload_contract.project_live_demo_url,
            overview_md=project_create_payload_contract.project_overview_markdown_text,
            external_links=project_create_payload_contract.project_external_link_records,
            bindings=project_create_payload_contract.project_metadata_bindings_map,
            project_status=project_create_payload_contract.project_publication_status,
        )

    def update_project_from_contract(
        self,
        project_update_payload_contract: Cms_Project_Portfolio_Update_Payload_Contract,
    ) -> Dict[str, Any]:
        """Update a portfolio Project record from a frozen taxonomy payload contract."""
        return self.update_project(
            project_uuid=project_update_payload_contract.project_record_uuid,
            title=project_update_payload_contract.project_title_text,
            slug=project_update_payload_contract.project_url_slug,
            subtitle=project_update_payload_contract.project_subtitle_text,
            era=project_update_payload_contract.project_bejson_era_label,
            tech_stack=project_update_payload_contract.project_technology_stack_text,
            cat_uuid_fk=project_update_payload_contract.project_category_taxonomy_fk_uuid,
            featured_asset_fk=project_update_payload_contract.project_featured_media_asset_fk_uuid,
            github_url=project_update_payload_contract.project_github_repository_url,
            demo_url=project_update_payload_contract.project_live_demo_url,
            overview_md=project_update_payload_contract.project_overview_markdown_text,
            external_links=project_update_payload_contract.project_external_link_records,
            bindings=project_update_payload_contract.project_metadata_bindings_map,
            project_status=project_update_payload_contract.project_publication_status,
        )

    def create_project(
        self,
        title: str,
        slug: str = "",
        subtitle: str = "",
        era: str = "105",
        tech_stack: str = "",
        cat_uuid_fk: Optional[str] = None,
        featured_asset_fk: Optional[str] = None,
        github_url: str = "",
        demo_url: str = "",
        overview_md: str = "",
        external_links: Optional[List[Dict[str, str]]] = None,
        bindings: Optional[Dict[str, Any]] = None,
        project_status: str = "published",
    ) -> Dict[str, Any]:
        """Create project."""
        clean_title = str(title or "").strip()[:MAX_TITLE_LEN]
        if not clean_title:
            raise ValueError("Project title is required.")
        prepared_bindings = self._prepare_bindings(bindings, github_url)
        resolved_github = sanitize_url(
            github_url or prepared_bindings.get("project_repo", ""), allow_relative=False, default=""
        )
        with self.crud.db.write_lock():
            self._validate_fks(cat_uuid_fk, featured_asset_fk, prepared_bindings.get("project_doc_uuid_fk"))
            final_slug = self._unique_project_slug(slug or clean_title)
            meta_json = serialize_project_meta(
                {
                    "overview_md": overview_md,
                    "external_links": normalize_external_links(external_links or []),
                    "sub_pages": [],
                    "bindings": prepared_bindings,
                    "stats": {},
                }
            )
            return self.crud.create_record(
                "ProjectShowcase",
                {
                    "project_slug": final_slug,
                    "project_title": clean_title,
                    "project_sub": str(subtitle or "").strip()[:_MAX_SUBTITLE_LEN],
                    "project_era": (str(era or "105").strip() or "105")[:_MAX_ERA_LEN],
                    "project_tech_stack": str(tech_stack or "").strip()[:_MAX_STACK_LEN],
                    "project_cat_uuid_fk": cat_uuid_fk or None,
                    "project_featured_asset_fk": featured_asset_fk or None,
                    "project_github_url": resolved_github,
                    "project_demo_url": sanitize_url(demo_url, allow_relative=False, default=""),
                    "project_spec_meta_json": meta_json,
                    "project_created_at": utc_now_iso(),
                    "project_status": normalize_project_status(project_status),
                },
            )

    def _relocate_project_media_dir(self, old_slug: str, new_slug: str) -> None:
        """Perform relocate project media dir on ProjectService."""
        if not old_slug or not new_slug or old_slug == new_slug:
            return
        old_dir = self.paths.project_dir(old_slug)
        new_dir = self.paths.project_dir(new_slug)
        if not old_dir.exists() or old_dir.is_symlink():
            return
        if not new_dir.exists():
            new_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old_dir), str(new_dir))
            return
        for sub_name in ("media", "album"):
            old_sub = old_dir / sub_name
            new_sub = new_dir / sub_name
            if old_sub.exists() and not old_sub.is_symlink():
                new_sub.mkdir(parents=True, exist_ok=True)
                for src_file in sorted(old_sub.iterdir()):
                    if src_file.is_file() and not src_file.is_symlink():
                        shutil.move(str(src_file), str(new_sub / src_file.name))
        shutil.rmtree(old_dir, ignore_errors=True)

    def _relocate_project_album_records(self, project_uuid: str, old_slug: str, new_slug: str) -> None:
        """Rewrite project album MediaAsset paths and album_meta after a project slug rename."""
        if not old_slug or not new_slug or old_slug == new_slug:
            return
        old_prefix = f"projects/{old_slug}/album/"
        new_prefix = f"projects/{new_slug}/album/"
        asset_updates: Dict[str, Dict[str, Any]] = {}
        for asset in self.crud.list_records("MediaAsset"):
            fname = str(asset.get(FIELDS.ASSET_FILENAME) or "")
            if fname.startswith(old_prefix):
                updated_fname = new_prefix + fname[len(old_prefix):]
                asset_updates[asset[FIELDS.RECORD_UUID]] = {"asset_filename": updated_fname}
                old_thumb = self.paths.thumbs_dir / thumbnail_filename(fname)
                new_thumb = self.paths.thumbs_dir / thumbnail_filename(updated_fname)
                if old_thumb.is_file():
                    shutil.move(str(old_thumb), str(new_thumb))
        if asset_updates:
            self.crud.db.batch_update_records("MediaAsset", asset_updates)
        gal_svc = ImageGalleryService(self.paths)
        proj_album = gal_svc.get_project_album(project_uuid)
        if proj_album:
            meta = dict(proj_album.get("album_meta") or {})
            meta["project_slug"] = new_slug
            meta["album_dir"] = f"projects/{new_slug}/album"
            self.crud.db.write_content_body(proj_album[FIELDS.RECORD_UUID], encode_album_metadata(meta))

    def update_project(
        self,
        project_uuid: str,
        title: str,
        slug: str = "",
        subtitle: str = "",
        era: str = "105",
        tech_stack: str = "",
        cat_uuid_fk: Optional[str] = None,
        featured_asset_fk: Optional[str] = None,
        github_url: str = "",
        demo_url: str = "",
        overview_md: str = "",
        external_links: Optional[List[Dict[str, str]]] = None,
        bindings: Optional[Dict[str, Any]] = None,
        project_status: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Update project."""
        clean_title = str(title or "").strip()[:MAX_TITLE_LEN]
        if not clean_title:
            raise ValueError("Project title is required.")
        with self.crud.db.write_lock():
            existing = self.crud.get_record("ProjectShowcase", project_uuid)
            if not existing:
                return None
            meta = parse_project_meta(existing.get(FIELDS.PROJECT_SPEC_META_JSON) or "")
            prepared_bindings = self._merge_bindings(meta.get("bindings"), bindings, github_url)
            resolved_github = sanitize_url(
                github_url or prepared_bindings.get("project_repo", ""), allow_relative=False, default=""
            )
            self._validate_fks(cat_uuid_fk, featured_asset_fk, prepared_bindings.get("project_doc_uuid_fk"))
            meta["overview_md"] = overview_md
            meta["bindings"] = prepared_bindings
            if external_links is not None:
                meta["external_links"] = normalize_external_links(external_links)
            old_slug = sanitize_slug(existing.get(FIELDS.PROJECT_SLUG), fallback="")
            final_slug = (
                self._unique_project_slug(slug, exclude_uuid=project_uuid)
                if str(slug or "").strip()
                else existing.get(FIELDS.PROJECT_SLUG) or self._unique_project_slug(
                    clean_title,
                    exclude_uuid=project_uuid
                )
            )
            self._relocate_project_media_dir(old_slug, final_slug)
            self._relocate_project_album_records(project_uuid, old_slug, final_slug)
            return self.crud.update_record(
                "ProjectShowcase",
                project_uuid,
                {
                    "project_slug": final_slug,
                    "project_title": clean_title,
                    "project_sub": str(subtitle or "").strip()[:_MAX_SUBTITLE_LEN],
                    "project_era": (str(era or "105").strip() or "105")[:_MAX_ERA_LEN],
                    "project_tech_stack": str(tech_stack or "").strip()[:_MAX_STACK_LEN],
                    "project_cat_uuid_fk": cat_uuid_fk or None,
                    "project_featured_asset_fk": featured_asset_fk or None,
                    "project_github_url": resolved_github,
                    "project_demo_url": sanitize_url(demo_url, allow_relative=False, default=""),
                    "project_spec_meta_json": serialize_project_meta(meta),
                    "project_status": normalize_project_status(
                        project_status if project_status is not None else existing.get(FIELDS.PROJECT_STATUS)
                    ),
                },
            )

    def delete_project(self, project_uuid: str) -> bool:
        """Delete a project, detach linked editorial pages, and remove its isolated media subdir."""
        with self.crud.db.write_lock():
            existing = self.crud.get_record("ProjectShowcase", project_uuid)
            if not existing:
                return False
            proj_slug = sanitize_slug(existing.get(FIELDS.PROJECT_SLUG), fallback="")
            page_detach_batch = {
                page_row[FIELDS.RECORD_UUID]: {"page_project_uuid_fk": None}
                for page_row in self.crud.list_records("PageRecord")
                if page_row.get(FIELDS.PAGE_PROJECT_UUID_FK) == project_uuid
            }
            if page_detach_batch:
                self.crud.db.batch_update_records("PageRecord", page_detach_batch)
            gal_svc = ImageGalleryService(self.paths)
            proj_album = gal_svc.get_project_album(project_uuid)
            if proj_album:
                for asset_uid in list(proj_album.get("asset_uuids") or []):
                    gal_svc.delete_project_album_image(project_uuid, asset_uid)
                gal_svc.delete_album(proj_album[FIELDS.RECORD_UUID], acting_project_uuid=project_uuid)
            deleted = self.crud.delete_record("ProjectShowcase", project_uuid)
            if deleted and proj_slug:
                proj_dir = self.paths.project_dir(proj_slug)
                if proj_dir.exists() and not proj_dir.is_symlink():
                    shutil.rmtree(proj_dir, ignore_errors=True)
            return deleted

    def detach_deleted_document(self, doc_uuid: str) -> int:
        """Clear project_doc_uuid_fk on any ProjectShowcase referencing a deleted DocumentRecord."""
        if not doc_uuid:
            return 0
        with self.crud.db.write_lock():
            proj_updates: Dict[str, Dict[str, Any]] = {}
            for proj in self.crud.list_records("ProjectShowcase"):
                meta = parse_project_meta(proj.get(FIELDS.PROJECT_SPEC_META_JSON) or "")
                bindings = dict(meta.get("bindings") or {})
                if bindings.get("project_doc_uuid_fk") != doc_uuid:
                    continue
                bindings.pop("project_doc_uuid_fk", None)
                meta["bindings"] = normalize_project_bindings(bindings)
                proj_updates[proj[FIELDS.RECORD_UUID]] = {"project_spec_meta_json": serialize_project_meta(meta)}
            if proj_updates:
                self.crud.db.batch_update_records("ProjectShowcase", proj_updates)
        return len(proj_updates)

    # ------------------------------------------------------------------
    # Isolated Per-Project Media Subdirectory Management (NOT Media Library)
    # ------------------------------------------------------------------
    def list_project_media(self, project_uuid: str) -> List[Dict[str, Any]]:
        """List files stored in this project's isolated media subdir (never touching MediaAsset)."""
        proj = self.crud.get_record("ProjectShowcase", project_uuid)
        if not proj:
            return []
        proj_slug = sanitize_slug(proj.get(FIELDS.PROJECT_SLUG), fallback=sanitize_slug(project_uuid))
        media_dir = self.paths.project_media_dir(proj_slug)
        if not media_dir.exists():
            return []
        meta = parse_project_meta(proj.get(FIELDS.PROJECT_SPEC_META_JSON) or "")
        bindings = meta.get("bindings") or {}
        slot_by_file: Dict[str, List[str]] = {}
        for slot_key in PROJECT_MEDIA_SLOT_KEYS:
            bound_name = bindings.get(slot_key)
            if bound_name:
                slot_by_file.setdefault(bound_name, []).append(slot_key)

        items: List[Dict[str, Any]] = []
        for file_path in sorted(media_dir.iterdir()):
            if not file_path.is_file() or file_path.is_symlink() or file_path.name.startswith("."):
                continue
            ext = file_path.suffix.lower()
            kind = (
                "image" if ext in ALLOWED_RASTER_EXTENSIONS
                else ("readme" if ext in _ALLOWED_README_EXTENSIONS else "file")
            )
            items.append(
                {
                    "filename": file_path.name,
                    "size": file_path.stat().st_size,
                    "kind": kind,
                    "slots": slot_by_file.get(file_path.name, []),
                    "project_slug": proj_slug,
                }
            )
        return items

    def upload_project_media(
        self,
        project_uuid: str,
        slot_key: str,
        original_name: str,
        raw_bytes: bytes,
    ) -> Dict[str, Any]:
        """Validate and store a project media file inside projects/<slug>/media/ and bind it to slot_key."""
        clean_slot = str(slot_key or "").strip().lower()
        if clean_slot not in PROJECT_MEDIA_SLOT_KEYS:
            raise ValueError(f"Unsupported project media slot: {slot_key!r}")
        if not raw_bytes:
            raise ValueError("Uploaded file is empty.")

        safe_name = _clean_project_media_filename(original_name, clean_slot)
        ext = Path(safe_name).suffix.lower()
        readme_text = ""
        if clean_slot in PROJECT_IMAGE_SLOT_KEYS:
            if ext not in ALLOWED_RASTER_EXTENSIONS:
                raise ValueError(f"Project image slot '{clean_slot}' requires a raster "
                f"image ({', '.join(sorted(ALLOWED_RASTER_EXTENSIONS))}).")
            validate_media_upload(safe_name, raw_bytes)
        else:
            if ext not in _ALLOWED_README_EXTENSIONS:
                raise ValueError("Project README file must be a .md or .txt file.")
            if len(raw_bytes) > MAX_BODY_CHARS:
                raise ValueError("Project README file exceeds 512 KB ceiling.")
            try:
                readme_text = raw_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError("Project README file must be valid UTF-8 text.") from exc

        with self.crud.db.write_lock():
            proj = self.crud.get_record("ProjectShowcase", project_uuid)
            if not proj:
                raise ValueError("Project not found.")
            proj_slug = sanitize_slug(proj.get(FIELDS.PROJECT_SLUG), fallback=sanitize_slug(project_uuid))
            media_dir = self.paths.project_media_dir(proj_slug)
            media_dir.mkdir(parents=True, exist_ok=True)

            target_path = self.paths.resolve_confined(safe_name, media_dir)
            prev_bytes = target_path.read_bytes() if target_path.is_file() else None
            write_bytes_atomic(target_path, raw_bytes)

            meta = parse_project_meta(proj.get(FIELDS.PROJECT_SPEC_META_JSON) or "")
            bindings = dict(meta.get("bindings") or {})
            bindings[clean_slot] = safe_name
            if clean_slot == "project_readme_file" and readme_text.strip():
                bindings["project_readme_md"] = readme_text
            meta["bindings"] = normalize_project_bindings(bindings)
            try:
                self.crud.update_record(
                    "ProjectShowcase",
                    project_uuid,
                    {"project_spec_meta_json": serialize_project_meta(meta)},
                )
            except Exception:
                if prev_bytes is not None:
                    write_bytes_atomic(target_path, prev_bytes)
                else:
                    target_path.unlink(missing_ok=True)
                raise
            return {
                "filename": safe_name,
                "slot": clean_slot,
                "project_slug": proj_slug,
                "size": len(raw_bytes),
            }

    def delete_project_media(self, project_uuid: str, filename: str) -> bool:
        """Delete a confined file from projects/<slug>/media/ and unbind any slots pointing to it."""
        clean_name = Path(str(filename or "").strip()).name
        if not clean_name:
            return False
        with self.crud.db.write_lock():
            proj = self.crud.get_record("ProjectShowcase", project_uuid)
            if not proj:
                return False
            proj_slug = sanitize_slug(proj.get(FIELDS.PROJECT_SLUG), fallback=sanitize_slug(project_uuid))
            media_dir = self.paths.project_media_dir(proj_slug)
            target_path = self.paths.resolve_confined(clean_name, media_dir)
            existed = target_path.exists()
            target_path.unlink(missing_ok=True)

            meta = parse_project_meta(proj.get(FIELDS.PROJECT_SPEC_META_JSON) or "")
            bindings = dict(meta.get("bindings") or {})
            changed = False
            for slot_key in PROJECT_MEDIA_SLOT_KEYS:
                if bindings.get(slot_key) == clean_name:
                    bindings.pop(slot_key, None)
                    changed = True
            if changed:
                meta["bindings"] = normalize_project_bindings(bindings)
                self.crud.update_record(
                    "ProjectShowcase",
                    project_uuid,
                    {"project_spec_meta_json": serialize_project_meta(meta)},
                )
            return existed or changed

    def list_project_album_images(self, project_uuid: str) -> List[Dict[str, Any]]:
        """Return ordered image records from the owning project's dedicated album."""
        album = ImageGalleryService(self.paths).get_project_album(project_uuid)
        if not album:
            return []
        return list(album.get("items") or [])

    def upload_project_album_image(
        self,
        project_uuid: str,
        original_name: str,
        raw_bytes: bytes,
        caption: str = "",
    ) -> Dict[str, Any]:
        """Auto-create the project's album if needed and store an image under projects/<slug>/album/."""
        return ImageGalleryService(self.paths).add_project_album_image(
            project_uuid=project_uuid,
            original_name=original_name,
            raw_bytes=raw_bytes,
            caption=caption or original_name,
        )

    def delete_project_album_image(self, project_uuid: str, asset_uuid: str) -> bool:
        """Delete an image from the owning project's dedicated album."""
        return ImageGalleryService(self.paths).delete_project_album_image(project_uuid, asset_uuid)

    def list_sub_pages(self, project_uuid: str) -> List[Dict[str, Any]]:
        """List sub pages."""
        proj = self.crud.get_record("ProjectShowcase", project_uuid)
        if not proj:
            return []
        return parse_project_meta(proj.get(FIELDS.PROJECT_SPEC_META_JSON) or "")["sub_pages"]

    def get_sub_page(self, project_uuid: str, sub_slug: str) -> Optional[Dict[str, Any]]:
        """Return sub page."""
        target = sanitize_slug(sub_slug, fallback="")
        for item in self.list_sub_pages(project_uuid):
            if item["slug"] == target:
                return item
        return None

    def upsert_sub_page(
        self,
        project_uuid: str,
        title: str,
        body_md: str,
        sub_slug: str = "",
        order: Optional[int] = None,
        original_slug: str = "",
    ) -> Optional[Dict[str, Any]]:
        """Perform upsert sub page on ProjectService."""
        clean_title = str(title or "").strip()[:MAX_TITLE_LEN]
        if not clean_title:
            raise ValueError("Sub-page title is required.")
        with self.crud.db.write_lock():
            proj = self.crud.get_record("ProjectShowcase", project_uuid)
            if not proj:
                return None
            meta = parse_project_meta(proj.get(FIELDS.PROJECT_SPEC_META_JSON) or "")
            pages = list(meta["sub_pages"])
            orig_clean = sanitize_slug(original_slug, fallback="") if original_slug else ""
            filtered = [page_item for page_item in pages if not orig_clean or page_item["slug"] != orig_clean]
            if len(filtered) >= MAX_SUB_PAGES:
                raise ValueError(f"Maximum of {MAX_SUB_PAGES} sub-pages per project reached.")
            used_slugs = {page_item["slug"] for page_item in filtered}
            assigned_slug = self._assign_unique_sub_slug(str(sub_slug or clean_title).strip(), used_slugs)
            next_order = max(0, min(9999, safe_int(order, default=len(filtered) + 1)))
            filtered.append(
                {
                    "slug": assigned_slug,
                    "title": clean_title,
                    "order": next_order,
                    "body_md": str(body_md or ""),
                }
            )
            normalized = normalize_sub_pages(filtered)
            meta["sub_pages"] = normalized
            self.crud.update_record(
                "ProjectShowcase",
                project_uuid,
                {"project_spec_meta_json": serialize_project_meta(meta)}
            )
            return next((page_item for page_item in normalized if page_item["slug"] == assigned_slug), None)

    def delete_sub_page(self, project_uuid: str, sub_slug: str) -> bool:
        """Delete sub page."""
        with self.crud.db.write_lock():
            proj = self.crud.get_record("ProjectShowcase", project_uuid)
            if not proj:
                return False
            meta = parse_project_meta(proj.get(FIELDS.PROJECT_SPEC_META_JSON) or "")
            target = sanitize_slug(sub_slug, fallback="")
            before = len(meta["sub_pages"])
            meta["sub_pages"] = [page_item for page_item in meta["sub_pages"] if page_item["slug"] != target]
            if len(meta["sub_pages"]) == before:
                return False
            self.crud.update_record(
                "ProjectShowcase",
                project_uuid,
                {"project_spec_meta_json": serialize_project_meta(meta)}
            )
            return True

    def list_linked_posts(self, project_uuid: str) -> List[Dict[str, Any]]:
        """Return editorial PageRecord entries linked to this project."""
        return [
            page_row
            for page_row in self.crud.list_records("PageRecord")
            if page_row.get(FIELDS.PAGE_PROJECT_UUID_FK) == project_uuid
        ]

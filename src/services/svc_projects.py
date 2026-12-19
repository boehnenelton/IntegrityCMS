"""
Tier 4 Service: ProjectShowcase Hub, Sub-Pages, Labeled External Links & Linked Posts.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.domain.dom_projects import (
    MAX_SUB_PAGES,
    MAX_TITLE_LEN,
    RESERVED_SUB_SLUGS,
    normalize_external_links,
    normalize_sub_pages,
    parse_project_meta,
    serialize_project_meta,
)
from src.domain.dom_security import safe_int, sanitize_slug, sanitize_url
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService

_ALLOWED_HERO_MEDIA_TYPES = frozenset({"image", "gif"})
_MAX_SUBTITLE_LEN = 500
_MAX_ERA_LEN = 32
_MAX_STACK_LEN = 300
_MAX_SLUG_LEN = 120


class ProjectService:
    """High-level manager for ProjectShowcase hubs, sub-pages, and resource links."""

    def __init__(self, paths: CMSPaths) -> None:
        self.paths = paths
        self.crud = EntityCRUDService(paths)

    def _validate_fks(self, cat_uuid_fk: Optional[str], featured_asset_fk: Optional[str]) -> None:
        if cat_uuid_fk:
            if not self.crud.get_record("Category", cat_uuid_fk):
                raise ValueError("Selected category does not exist.")
        if featured_asset_fk:
            asset = self.crud.get_record("MediaAsset", featured_asset_fk)
            if not asset:
                raise ValueError("Selected featured image asset does not exist.")
            media_type = str(asset.get("asset_media_type") or "").lower()
            if media_type and media_type not in _ALLOWED_HERO_MEDIA_TYPES:
                raise ValueError("Featured project asset must be an image or GIF.")

    def _unique_project_slug(self, candidate: str, exclude_uuid: Optional[str] = None) -> str:
        base = sanitize_slug(str(candidate or "")[:_MAX_SLUG_LEN], fallback="project")
        existing = {
            sanitize_slug(row.get("project_slug"), fallback="")
            for row in self.crud.list_records("ProjectShowcase")
            if row["record_uuid"] != exclude_uuid
        }
        if base not in existing:
            return base
        suffix = 2
        while f"{base}-{suffix}" in existing:
            suffix += 1
        return f"{base}-{suffix}"

    @staticmethod
    def _assign_unique_sub_slug(candidate: str, used_slugs: set[str]) -> str:
        base = sanitize_slug(str(candidate or "")[:_MAX_SLUG_LEN], fallback="page")
        if base in RESERVED_SUB_SLUGS:
            base = f"page-{base}"
        if base not in used_slugs:
            return base
        suffix = 2
        while f"{base}-{suffix}" in used_slugs:
            suffix += 1
        return f"{base}-{suffix}"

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
    ) -> Dict[str, Any]:
        clean_title = str(title or "").strip()[:MAX_TITLE_LEN]
        if not clean_title:
            raise ValueError("Project title is required.")
        with self.crud.db.write_lock():
            self._validate_fks(cat_uuid_fk, featured_asset_fk)
            final_slug = self._unique_project_slug(slug or clean_title)
            meta_json = serialize_project_meta(
                {
                    "overview_md": overview_md,
                    "external_links": normalize_external_links(external_links or []),
                    "sub_pages": [],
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
                    "project_github_url": sanitize_url(github_url, allow_relative=False, default=""),
                    "project_demo_url": sanitize_url(demo_url, allow_relative=False, default=""),
                    "project_spec_meta_json": meta_json,
                },
            )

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
    ) -> Optional[Dict[str, Any]]:
        clean_title = str(title or "").strip()[:MAX_TITLE_LEN]
        if not clean_title:
            raise ValueError("Project title is required.")
        with self.crud.db.write_lock():
            existing = self.crud.get_record("ProjectShowcase", project_uuid)
            if not existing:
                return None
            self._validate_fks(cat_uuid_fk, featured_asset_fk)
            meta = parse_project_meta(existing.get("project_spec_meta_json") or "")
            meta["overview_md"] = overview_md
            if external_links is not None:
                meta["external_links"] = normalize_external_links(external_links)
            final_slug = (
                self._unique_project_slug(slug, exclude_uuid=project_uuid)
                if str(slug or "").strip()
                else existing.get("project_slug") or self._unique_project_slug(clean_title, exclude_uuid=project_uuid)
            )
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
                    "project_github_url": sanitize_url(github_url, allow_relative=False, default=""),
                    "project_demo_url": sanitize_url(demo_url, allow_relative=False, default=""),
                    "project_spec_meta_json": serialize_project_meta(meta),
                },
            )

    def delete_project(self, project_uuid: str) -> bool:
        """Delete a project and atomically detach any editorial pages linked to it."""
        with self.crud.db.write_lock():
            existing = self.crud.get_record("ProjectShowcase", project_uuid)
            if not existing:
                return False
            for page_row in self.crud.list_records("PageRecord"):
                if page_row.get("page_project_uuid_fk") == project_uuid:
                    self.crud.update_record("PageRecord", page_row["record_uuid"], {"page_project_uuid_fk": None})
            return self.crud.delete_record("ProjectShowcase", project_uuid)

    def list_sub_pages(self, project_uuid: str) -> List[Dict[str, Any]]:
        proj = self.crud.get_record("ProjectShowcase", project_uuid)
        if not proj:
            return []
        return parse_project_meta(proj.get("project_spec_meta_json") or "")["sub_pages"]

    def get_sub_page(self, project_uuid: str, sub_slug: str) -> Optional[Dict[str, Any]]:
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
        clean_title = str(title or "").strip()[:MAX_TITLE_LEN]
        if not clean_title:
            raise ValueError("Sub-page title is required.")
        with self.crud.db.write_lock():
            proj = self.crud.get_record("ProjectShowcase", project_uuid)
            if not proj:
                return None
            meta = parse_project_meta(proj.get("project_spec_meta_json") or "")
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
            self.crud.update_record("ProjectShowcase", project_uuid, {"project_spec_meta_json": serialize_project_meta(meta)})
            return next((page_item for page_item in normalized if page_item["slug"] == assigned_slug), None)

    def delete_sub_page(self, project_uuid: str, sub_slug: str) -> bool:
        with self.crud.db.write_lock():
            proj = self.crud.get_record("ProjectShowcase", project_uuid)
            if not proj:
                return False
            meta = parse_project_meta(proj.get("project_spec_meta_json") or "")
            target = sanitize_slug(sub_slug, fallback="")
            before = len(meta["sub_pages"])
            meta["sub_pages"] = [page_item for page_item in meta["sub_pages"] if page_item["slug"] != target]
            if len(meta["sub_pages"]) == before:
                return False
            self.crud.update_record("ProjectShowcase", project_uuid, {"project_spec_meta_json": serialize_project_meta(meta)})
            return True

    def list_linked_posts(self, project_uuid: str) -> List[Dict[str, Any]]:
        """Return editorial PageRecord entries linked to this project."""
        return [
            page_row
            for page_row in self.crud.list_records("PageRecord")
            if page_row.get("page_project_uuid_fk") == project_uuid
        ]

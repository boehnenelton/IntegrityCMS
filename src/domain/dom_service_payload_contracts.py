"""Tier 3 Domain Contracts: Frozen Taxonomy-Style Service Payload DTOs.

Centralizes immutable, domain-scoped payload contracts to eliminate high-arity
parameter lists across media, project, and static-site-builder service layers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set


@dataclass(frozen=True)
class Cms_Media_Asset_Upload_Registration_Contract:
    """Immutable taxonomy contract for registering an uploaded MediaAsset record."""

    media_asset_relative_filename: str
    media_asset_original_filename: str
    media_asset_sha256_digest: str
    media_asset_raw_payload_bytes: bytes
    media_asset_mime_type: str
    media_asset_aspect_ratio: str
    media_asset_caption_text: str
    media_asset_storage_domain: str
    media_asset_media_type: str
    media_asset_usage_role: str
    media_asset_retain_unused_flag: bool
    media_asset_associated_entity_name: str = ""
    media_asset_associated_record_uuid: str = ""


@dataclass(frozen=True)
class Cms_Media_Asset_External_Url_Registration_Contract:
    """Immutable taxonomy contract for registering an external-URL MediaAsset record."""

    media_asset_external_url: str
    media_asset_title_text: str = ""
    media_asset_caption_text: str = ""
    media_asset_storage_domain: str = "external"
    media_asset_usage_role: str = "unassigned"
    media_asset_media_type: str = ""
    media_asset_retain_unused_flag: bool = True
    media_asset_associated_entity_name: str = ""
    media_asset_associated_record_uuid: str = ""
    media_asset_also_add_to_video_hub_flag: bool = False


@dataclass(frozen=True)
class Cms_Project_Portfolio_Create_Payload_Contract:
    """Immutable taxonomy contract for creating a portfolio Project record."""

    project_title_text: str
    project_url_slug: str = ""
    project_subtitle_text: str = ""
    project_bejson_era_label: str = "105"
    project_technology_stack_text: str = ""
    project_category_taxonomy_fk_uuid: Optional[str] = None
    project_featured_media_asset_fk_uuid: Optional[str] = None
    project_github_repository_url: str = ""
    project_live_demo_url: str = ""
    project_overview_markdown_text: str = ""
    project_external_link_records: Optional[List[Dict[str, str]]] = None
    project_metadata_bindings_map: Optional[Dict[str, Any]] = None
    project_publication_status: str = "published"


@dataclass(frozen=True)
class Cms_Project_Portfolio_Update_Payload_Contract:
    """Immutable taxonomy contract for updating an existing portfolio Project record."""

    project_record_uuid: str
    project_title_text: Optional[str] = None
    project_url_slug: Optional[str] = None
    project_subtitle_text: Optional[str] = None
    project_bejson_era_label: Optional[str] = None
    project_technology_stack_text: Optional[str] = None
    project_category_taxonomy_fk_uuid: Optional[str] = None
    project_featured_media_asset_fk_uuid: Optional[str] = None
    project_github_repository_url: Optional[str] = None
    project_live_demo_url: Optional[str] = None
    project_overview_markdown_text: Optional[str] = None
    project_external_link_records: Optional[List[Dict[str, str]]] = None
    project_metadata_bindings_map: Optional[Dict[str, Any]] = None
    project_publication_status: Optional[str] = None


@dataclass(frozen=True)
class Cms_Static_Site_Build_Stage3_Context_Contract:
    """Immutable taxonomy contract for Stage 3 read-only BuildContext assembly."""

    build_theme_pack_name: str
    build_active_theme_mode: str
    build_site_configuration_map: Dict[str, str]
    build_loaded_entity_tables_map: Dict[str, Any]
    build_media_assets_by_uuid_map: Dict[str, Dict[str, Any]]
    build_videos_by_slug_map: Dict[str, Dict[str, Any]]
    build_private_video_urls_set: Set[str]
    build_gallery_image_records_list: List[Dict[str, Any]]
    build_gallery_albums_by_slug_map: Dict[str, Any]
    build_gallery_images_by_slug_map: Dict[str, Any]
    build_navigation_visibility_gates_map: Dict[str, bool]
    build_unresolved_video_slugs_list: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class Cms_Static_Site_Build_Theme_Asset_Materialization_Contract:
    """Immutable taxonomy contract for Stage 2 theme and asset materialization."""

    build_clean_output_directory_flag: bool
    build_active_theme_mode: str
    build_log_lines_buffer: List[str]
    build_log_append_callback: Callable[[List[str], str], None]
    build_theme_pack_name: str = "default"
    build_standalone_apps_enabled_flag: bool = True
    build_target_output_directory: Optional[Path] = None
    build_media_asset_records_list: Optional[List[Dict[str, Any]]] = None
    build_active_project_slugs_set: Optional[Set[str]] = None
    build_typography_preset_name: str = "default"
    build_heading_font_family: str = "default"
    build_body_font_family: str = "default"
    build_monospace_font_family: str = "default"

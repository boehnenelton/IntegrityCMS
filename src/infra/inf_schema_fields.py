# Domains: [global, python, data_bejson]
"""
Tier 1 Infra: Canonical Format 105 Schema Field Registry & Accessors.
Centralizes every BEJSON Format 105 entity field identifier so domain,
service, and web layers reference typed registry constants instead of
raw string literals.
"""

from __future__ import annotations

from typing import Any, FrozenSet, Mapping


class SchemaFields:
    """Canonical Format 105 schema field name constants across all CMS entities."""

    AD_ACTIVE: str = "ad_active"
    AD_BANNER_ASSET_FK: str = "ad_banner_asset_fk"
    AD_NAME: str = "ad_name"
    AD_TARGET_URL: str = "ad_target_url"
    AD_UUID: str = "ad_uuid"
    AD_ZONE: str = "ad_zone"
    APP_CREATED_AT: str = "app_created_at"
    APP_DESCRIPTION: str = "app_description"
    APP_ENTRY_FILE: str = "app_entry_file"
    APP_FEATURED_ASSET_FK: str = "app_featured_asset_fk"
    APP_NAME: str = "app_name"
    APP_SLUG: str = "app_slug"
    APP_UUID: str = "app_uuid"
    ARCH_ENABLED: str = "arch_enabled"
    ARCH_ID: str = "arch_id"
    ARCH_MANIFEST_PATH: str = "arch_manifest_path"
    ARCH_NAME: str = "arch_name"
    ARCH_ROUTE_PREFIX: str = "arch_route_prefix"
    ASSET_ASPECT_RATIO: str = "asset_aspect_ratio"
    ASSET_ASSOC_ENTITY: str = "asset_assoc_entity"
    ASSET_ASSOC_UUID: str = "asset_assoc_uuid"
    ASSET_CAPTION: str = "asset_caption"
    ASSET_DOMAIN: str = "asset_domain"
    ASSET_FILE_HASH: str = "asset_file_hash"
    ASSET_FILE_SIZE: str = "asset_file_size"
    ASSET_FILENAME: str = "asset_filename"
    ASSET_IS_BRAND_DEFAULT: str = "asset_is_brand_default"
    ASSET_KEEP_UNUSED: str = "asset_keep_unused"
    ASSET_MEDIA_TYPE: str = "asset_media_type"
    ASSET_MIME_TYPE: str = "asset_mime_type"
    ASSET_ORIGINAL_NAME: str = "asset_original_name"
    ASSET_ROLE: str = "asset_role"
    ASSET_UPLOADED_AT: str = "asset_uploaded_at"
    ASSET_UUID: str = "asset_uuid"
    AUTHOR_AVATAR_ASSET_FK: str = "author_avatar_asset_fk"
    AUTHOR_BIO: str = "author_bio"
    AUTHOR_DISPLAY_NAME: str = "author_display_name"
    AUTHOR_LINKS_JSON: str = "author_links_json"
    AUTHOR_UUID: str = "author_uuid"
    BULLETIN_BODY: str = "bulletin_body"
    BULLETIN_CREATED_AT: str = "bulletin_created_at"
    BULLETIN_PROJECT_UUID_FK: str = "bulletin_project_uuid_fk"
    BULLETIN_SLUG: str = "bulletin_slug"
    BULLETIN_STATUS: str = "bulletin_status"
    BULLETIN_TITLE: str = "bulletin_title"
    BULLETIN_UPDATED_AT: str = "bulletin_updated_at"
    BULLETIN_UUID: str = "bulletin_uuid"
    CAT_ACTIVE: str = "cat_active"
    CAT_ARCHETYPE_ID: str = "cat_archetype_id"
    CAT_DESCRIPTION: str = "cat_description"
    CAT_NAME: str = "cat_name"
    CAT_ORDER: str = "cat_order"
    CAT_PARENT_UUID_FK: str = "cat_parent_uuid_fk"
    CAT_SLUG: str = "cat_slug"
    CAT_UUID: str = "cat_uuid"
    CONFIG_KEY: str = "config_key"
    CONFIG_VAL: str = "config_val"
    DESCRIPTION: str = "description"
    DOC_ASSET_FK: str = "doc_asset_fk"
    DOC_CAT_UUID_FK: str = "doc_cat_uuid_fk"
    DOC_CREATED_AT: str = "doc_created_at"
    DOC_EXTERNAL_URL: str = "doc_external_url"
    DOC_FORMAT: str = "doc_format"
    DOC_PARENT_DOC_FK: str = "doc_parent_doc_fk"
    DOC_PROJECT_UUID_FK: str = "doc_project_uuid_fk"
    DOC_SLUG: str = "doc_slug"
    DOC_SOURCE_MODE: str = "doc_source_mode"
    DOC_STATUS: str = "doc_status"
    DOC_SUMMARY: str = "doc_summary"
    DOC_TITLE: str = "doc_title"
    DOC_TOC_LEVEL: str = "doc_toc_level"
    DOC_TOC_ORDER: str = "doc_toc_order"
    DOC_UUID: str = "doc_uuid"
    EXTMEDIA_CAT_UUID_FK: str = "extmedia_cat_uuid_fk"
    EXTMEDIA_CREATED_AT: str = "extmedia_created_at"
    EXTMEDIA_DURATION_FORMATTED: str = "extmedia_duration_formatted"
    EXTMEDIA_DURATION_SEC: str = "extmedia_duration_sec"
    EXTMEDIA_SLUG: str = "extmedia_slug"
    EXTMEDIA_THUMB_ASSET_FK: str = "extmedia_thumb_asset_fk"
    EXTMEDIA_TITLE: str = "extmedia_title"
    EXTMEDIA_TYPE: str = "extmedia_type"
    EXTMEDIA_URL: str = "extmedia_url"
    EXTMEDIA_UUID: str = "extmedia_uuid"
    NAV_DISPLAY_LABEL: str = "nav_display_label"
    NAV_ORDER: str = "nav_order"
    NAV_TARGET_URL: str = "nav_target_url"
    NAV_UUID: str = "nav_uuid"
    NAV_ZONE: str = "nav_zone"
    PAGE_AUTHOR_UUID_FK: str = "page_author_uuid_fk"
    PAGE_CAT_UUID_FK: str = "page_cat_uuid_fk"
    PAGE_CREATED_AT: str = "page_created_at"
    PAGE_EXCERPT: str = "page_excerpt"
    PAGE_FEATURED_ASSET_FK: str = "page_featured_asset_fk"
    PAGE_FEATURED_DIAGRAM_FK: str = "page_featured_diagram_fk"
    PAGE_OG_ASSET_FK: str = "page_og_asset_fk"
    PAGE_PROJECT_UUID_FK: str = "page_project_uuid_fk"
    PAGE_SLUG: str = "page_slug"
    PAGE_STATUS: str = "page_status"
    PAGE_TEMPLATE_KEY: str = "page_template_key"
    PAGE_TITLE: str = "page_title"
    PAGE_TOPICAL_LINKS_JSON: str = "page_topical_links_json"
    PAGE_TYPE: str = "page_type"
    PAGE_UPDATED_AT: str = "page_updated_at"
    PAGE_UUID: str = "page_uuid"
    PLAYLIST_CREATED_AT: str = "playlist_created_at"
    PLAYLIST_DESC: str = "playlist_desc"
    PLAYLIST_EXTMEDIA_UUIDS_JSON: str = "playlist_extmedia_uuids_json"
    PLAYLIST_SLUG: str = "playlist_slug"
    PLAYLIST_TITLE: str = "playlist_title"
    PLAYLIST_UUID: str = "playlist_uuid"
    POINTER_REF: str = "pointer_ref"
    PROJECT_CAT_UUID_FK: str = "project_cat_uuid_fk"
    PROJECT_CREATED_AT: str = "project_created_at"
    PROJECT_DEMO_URL: str = "project_demo_url"
    PROJECT_ERA: str = "project_era"
    PROJECT_FEATURED_ASSET_FK: str = "project_featured_asset_fk"
    PROJECT_GITHUB_URL: str = "project_github_url"
    PROJECT_SLUG: str = "project_slug"
    PROJECT_SPEC_META_JSON: str = "project_spec_meta_json"
    PROJECT_STATUS: str = "project_status"
    PROJECT_SUB: str = "project_sub"
    PROJECT_TECH_STACK: str = "project_tech_stack"
    PROJECT_TITLE: str = "project_title"
    PROJECT_UUID: str = "project_uuid"
    RECORD_UUID: str = "record_uuid"
    REG_KEY: str = "reg_key"
    REG_UPDATED_AT: str = "reg_updated_at"
    REG_VALUE: str = "reg_value"
    SERVICE_NAME: str = "service_name"
    SLOT_BUILD_DIR: str = "slot_build_dir"
    SLOT_CREATED_AT: str = "slot_created_at"
    SLOT_DATA_DIR: str = "slot_data_dir"
    SLOT_IS_INITIALIZED: str = "slot_is_initialized"
    SLOT_KEY: str = "slot_key"
    SLOT_LABEL: str = "slot_label"
    SLOT_LAST_OPENED_AT: str = "slot_last_opened_at"
    SLOT_MODE: str = "slot_mode"
    SOCIAL_ORDER: str = "social_order"
    SOCIAL_PLATFORM_NAME: str = "social_platform_name"
    SOCIAL_TARGET_URL: str = "social_target_url"
    SOCIAL_UUID: str = "social_uuid"
    SPEC_AUTHOR: str = "spec_author"
    SPEC_DOC_UUID_FK: str = "spec_doc_uuid_fk"
    SPEC_RELATIONAL_ID: str = "spec_relational_id"
    SPEC_RELEASE_VER: str = "spec_release_ver"
    SPEC_UUID: str = "spec_uuid"
    SPEC_VERSION: str = "spec_version"
    SYS_GROUP: str = "sys_group"
    SYS_KEY: str = "sys_key"
    SYS_UPDATED_AT: str = "sys_updated_at"
    SYS_VALUE: str = "sys_value"


FIELDS = SchemaFields

ALL_SCHEMA_FIELDS: FrozenSet[str] = frozenset(
    val for key, val in SchemaFields.__dict__.items() if key.isupper() and isinstance(val, str)
)


def get_record_field(record: Mapping[str, Any], field_key: str, default: Any = None) -> Any:
    """Return a validated schema field value from a record mapping."""
    if field_key not in ALL_SCHEMA_FIELDS:
        raise KeyError(f"Unknown Format 105 schema field: {field_key!r}")
    return record.get(field_key, default)


def is_known_schema_field(field_key: str) -> bool:
    """Return True when field_key is registered in the canonical Format 105 schema."""
    return field_key in ALL_SCHEMA_FIELDS


__all__ = [
    "ALL_SCHEMA_FIELDS",
    "FIELDS",
    "SchemaFields",
    "get_record_field",
    "is_known_schema_field",
]

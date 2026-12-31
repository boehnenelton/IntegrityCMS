# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Unified Format 105 Entity Schema & Anti-Regression Blueprint.
Defines all 16 IntegrityCMS entities (9 Core + 7 Archetype packs) using
Lib_PY/IntegrityCMS bejson_105_construct_field_descriptor() with deterministic UUIDv5
field_uuid values and explicit MFDB v1.40 FK on_delete policies.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List, Optional, Tuple

from src.infra.inf_version import get_project_version

from src.lib import ensure_libraries_105

ensure_libraries_105()
from lib_bejson_IntegrityCMS_mtv_core import bejson_105_construct_field_descriptor


def _det_uuid4(key: str) -> str:
    """Deterministic RFC 4122 Version 4 UUID derived from a stable schema key."""
    import hashlib
    raw = bytearray(hashlib.sha256(f"bejson_cms_105:{key}".encode("utf-8")).digest()[:16])
    raw[6] = (raw[6] & 0x0F) | 0x40
    raw[8] = (raw[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(raw)))


BLUEPRINT_FIELDS = [
    bejson_105_construct_field_descriptor(
        "bp_entity_name", "string", _det_uuid4("blueprint.bp_entity_name")
    ),
    bejson_105_construct_field_descriptor(
        "bp_primary_key", "string", _det_uuid4("blueprint.bp_primary_key")
    ),
    bejson_105_construct_field_descriptor(
        "bp_description", "string", _det_uuid4("blueprint.bp_description")
    ),
    bejson_105_construct_field_descriptor(
        "bp_file_path", "string", _det_uuid4("blueprint.bp_file_path")
    ),
    bejson_105_construct_field_descriptor(
        "bp_schema_version", "string", _det_uuid4("blueprint.bp_schema_version")
    ),
    bejson_105_construct_field_descriptor(
        "bp_fields_json", "string", _det_uuid4("blueprint.bp_fields_json")
    ),
]


def _field_descriptor(
    entity: str,
    name: str,
    ftype: str = "string",
    fk_target: Optional[str] = None,
    fk_on_delete: Optional[str] = None,
    desc: str = "",
) -> Dict[str, Any]:
    """Perform field descriptor."""
    field_uuid = _det_uuid4(f"{entity}.{name}")
    descriptor = bejson_105_construct_field_descriptor(
        field_name_identifier=name,
        field_primitive_type=ftype,
        field_uuid_identifier=field_uuid,
        foreign_key_target_entity=fk_target,
        foreign_key_on_delete_behavior=fk_on_delete,
        field_description_text=desc,
    )
    # Remove None optional keys so MFDB v1.40 validator sees clean descriptors
    return {key: val for key, val in descriptor.items() if val is not None}


def _core_system_entity_specs() -> List[Tuple[str, str, str, List[Dict[str, Any]]]]:
    """Return SiteConfig, ArchetypeRegistry, and MediaAsset Format 105 entity specs."""
    return [
        # ---- Core CMS Entities (9) ----
        (
            "SiteConfig",
            "sys_key",
            "Global site identity, theme, SEO, and runtime settings",
            [
                _field_descriptor("SiteConfig", "sys_key", "string"),
                _field_descriptor("SiteConfig", "sys_value", "string"),
                _field_descriptor("SiteConfig", "sys_group", "string"),
                _field_descriptor("SiteConfig", "sys_updated_at", "string"),
            ],
        ),
        (
            "ArchetypeRegistry",
            "arch_id",
            "Installed and toggleable MTV archetypes",
            [
                _field_descriptor("ArchetypeRegistry", "arch_id", "string"),
                _field_descriptor("ArchetypeRegistry", "arch_name", "string"),
                _field_descriptor("ArchetypeRegistry", "arch_enabled", "boolean"),
                _field_descriptor("ArchetypeRegistry", "arch_route_prefix", "string"),
                _field_descriptor("ArchetypeRegistry", "arch_manifest_path", "string"),
            ],
        ),
        (
            "MediaAsset",
            "asset_uuid",
            "Deduplicated media assets and brand default backdrops",
            [
                _field_descriptor("MediaAsset", "asset_uuid", "string"),
                _field_descriptor("MediaAsset", "asset_filename", "string"),
                _field_descriptor("MediaAsset", "asset_original_name", "string"),
                _field_descriptor("MediaAsset", "asset_file_hash", "string"),
                _field_descriptor("MediaAsset", "asset_file_size", "integer"),
                _field_descriptor("MediaAsset", "asset_mime_type", "string"),
                _field_descriptor("MediaAsset", "asset_aspect_ratio", "string"),
                _field_descriptor("MediaAsset", "asset_caption", "string"),
                _field_descriptor("MediaAsset", "asset_is_brand_default", "boolean"),
                _field_descriptor("MediaAsset", "asset_domain", "string"),
                _field_descriptor("MediaAsset", "asset_media_type", "string"),
                _field_descriptor("MediaAsset", "asset_role", "string"),
                _field_descriptor("MediaAsset", "asset_keep_unused", "boolean"),
                _field_descriptor("MediaAsset", "asset_assoc_entity", "string"),
                _field_descriptor("MediaAsset", "asset_assoc_uuid", "string"),
                _field_descriptor("MediaAsset", "asset_uploaded_at", "string"),
            ],
        ),
    ]


def _core_taxonomy_entity_specs() -> List[Tuple[str, str, str, List[Dict[str, Any]]]]:
    """Return Category, AuthorProfile, NavLink, and SocialLink Format 105 entity specs."""
    return [
        (
            "Category",
            "cat_uuid",
            "Hierarchical site taxonomy categories",
            [
                _field_descriptor("Category", "cat_uuid", "string"),
                _field_descriptor("Category", "cat_slug", "string"),
                _field_descriptor("Category", "cat_name", "string"),
                _field_descriptor("Category", "cat_description", "string"),
                _field_descriptor("Category", "cat_parent_uuid_fk", "string", "Category", "null"),
                _field_descriptor("Category", "cat_archetype_id", "string"),
                _field_descriptor("Category", "cat_order", "integer"),
                _field_descriptor("Category", "cat_active", "boolean"),
            ],
        ),
        (
            "AuthorProfile",
            "author_uuid",
            "Site authors and contributor bios",
            [
                _field_descriptor("AuthorProfile", "author_uuid", "string"),
                _field_descriptor("AuthorProfile", "author_display_name", "string"),
                _field_descriptor("AuthorProfile", "author_bio", "string"),
                _field_descriptor("AuthorProfile", "author_avatar_asset_fk", "string", "MediaAsset", "null"),
                _field_descriptor("AuthorProfile", "author_links_json", "string"),
            ],
        ),
        (
            "NavLink",
            "nav_uuid",
            "Header and footer navigation links",
            [
                _field_descriptor("NavLink", "nav_uuid", "string"),
                _field_descriptor("NavLink", "nav_display_label", "string"),
                _field_descriptor("NavLink", "nav_target_url", "string"),
                _field_descriptor("NavLink", "nav_order", "integer"),
                _field_descriptor("NavLink", "nav_zone", "string"),
            ],
        ),
        (
            "SocialLink",
            "social_uuid",
            "Social media links",
            [
                _field_descriptor("SocialLink", "social_uuid", "string"),
                _field_descriptor("SocialLink", "social_platform_name", "string"),
                _field_descriptor("SocialLink", "social_target_url", "string"),
                _field_descriptor("SocialLink", "social_order", "integer"),
            ],
        ),
    ]


def _core_integration_entity_specs() -> List[Tuple[str, str, str, List[Dict[str, Any]]]]:
    """Return AdUnit, ExternalConfig, and ProjectShowcase Format 105 entity specs."""
    return [
        (
            "AdUnit",
            "ad_uuid",
            "Zone-scoped advertisement or promo banners",
            [
                _field_descriptor("AdUnit", "ad_uuid", "string"),
                _field_descriptor("AdUnit", "ad_name", "string"),
                _field_descriptor("AdUnit", "ad_banner_asset_fk", "string", "MediaAsset", "null"),
                _field_descriptor("AdUnit", "ad_target_url", "string"),
                _field_descriptor("AdUnit", "ad_zone", "string"),
                _field_descriptor("AdUnit", "ad_active", "boolean"),
            ],
        ),
        (
            "ExternalConfig",
            "config_key",
            "External service integration config and vault pointers",
            [
                _field_descriptor("ExternalConfig", "service_name", "string"),
                _field_descriptor("ExternalConfig", "config_key", "string"),
                _field_descriptor("ExternalConfig", "config_val", "string"),
                _field_descriptor("ExternalConfig", "pointer_ref", "string"),
                _field_descriptor("ExternalConfig", "description", "string"),
            ],
        ),
        # ---- Archetype Entity Packs (7) ----
        (
            "ProjectShowcase",
            "project_uuid",
            "Portfolio project showcases and GitHub metadata",
            [
                _field_descriptor("ProjectShowcase", "project_uuid", "string"),
                _field_descriptor("ProjectShowcase", "project_slug", "string"),
                _field_descriptor("ProjectShowcase", "project_title", "string"),
                _field_descriptor("ProjectShowcase", "project_sub", "string"),
                _field_descriptor("ProjectShowcase", "project_era", "string"),
                _field_descriptor("ProjectShowcase", "project_tech_stack", "string"),
                _field_descriptor("ProjectShowcase", "project_cat_uuid_fk", "string", "Category", "restrict"),
                _field_descriptor("ProjectShowcase", "project_featured_asset_fk", "string", "MediaAsset", "null"),
                _field_descriptor("ProjectShowcase", "project_github_url", "string"),
                _field_descriptor("ProjectShowcase", "project_demo_url", "string"),
                _field_descriptor("ProjectShowcase", "project_spec_meta_json", "string"),
                _field_descriptor("ProjectShowcase", "project_created_at", "string"),
            _field_descriptor("ProjectShowcase", "project_status", "string"),
            ],
        ),
    ]


def _core_cms_entity_specs() -> List[Tuple[str, str, str, List[Dict[str, Any]]]]:
    """Return the core system, media, navigation, and taxonomy Format 105 entity specs."""
    return (
        _core_system_entity_specs()
        + _core_taxonomy_entity_specs()
        + _core_integration_entity_specs()
    )


def _archetype_editorial_specs() -> List[Tuple[str, str, str, List[Dict[str, Any]]]]:
    """Return BulletinRecord and PageRecord Format 105 entity specs."""
    return [
        (
            "BulletinRecord",
            "bulletin_uuid",
            "Short tweet-length news bulletins and site updates",
            [
                _field_descriptor("BulletinRecord", "bulletin_uuid", "string"),
                _field_descriptor("BulletinRecord", "bulletin_slug", "string"),
                _field_descriptor("BulletinRecord", "bulletin_title", "string"),
                _field_descriptor("BulletinRecord", "bulletin_body", "string"),
                _field_descriptor("BulletinRecord", "bulletin_status", "string"),
                _field_descriptor("BulletinRecord", "bulletin_created_at", "string"),
                _field_descriptor("BulletinRecord", "bulletin_updated_at", "string"),
            _field_descriptor("BulletinRecord", "bulletin_project_uuid_fk", "string", "ProjectShowcase", "null"),
            ],
        ),
        (
            "PageRecord",
            "page_uuid",
            "Editorial blog posts, pages, and articles",
            [
                _field_descriptor("PageRecord", "page_uuid", "string"),
                _field_descriptor("PageRecord", "page_slug", "string"),
                _field_descriptor("PageRecord", "page_title", "string"),
                _field_descriptor("PageRecord", "page_type", "string"),
                _field_descriptor("PageRecord", "page_cat_uuid_fk", "string", "Category", "restrict"),
                _field_descriptor("PageRecord", "page_author_uuid_fk", "string", "AuthorProfile", "null"),
                _field_descriptor("PageRecord", "page_featured_asset_fk", "string", "MediaAsset", "null"),
                _field_descriptor("PageRecord", "page_og_asset_fk", "string", "MediaAsset", "null"),
                _field_descriptor("PageRecord", "page_project_uuid_fk", "string", "ProjectShowcase", "null"),
                _field_descriptor("PageRecord", "page_template_key", "string"),
                _field_descriptor("PageRecord", "page_excerpt", "string"),
                _field_descriptor("PageRecord", "page_topical_links_json", "string"),
                _field_descriptor("PageRecord", "page_featured_diagram_fk", "string"),
                _field_descriptor("PageRecord", "page_status", "string"),
                _field_descriptor("PageRecord", "page_created_at", "string"),
                _field_descriptor("PageRecord", "page_updated_at", "string"),
            ],
        ),
    ]


def _archetype_doc_specs() -> List[Tuple[str, str, str, List[Dict[str, Any]]]]:
    """Return DocumentRecord and SpecificationMetadata Format 105 entity specs."""
    return [
        (
            "DocumentRecord",
            "doc_uuid",
            "Technical documentation pages and e-book chapters",
            [
                _field_descriptor("DocumentRecord", "doc_uuid", "string"),
                _field_descriptor("DocumentRecord", "doc_slug", "string"),
                _field_descriptor("DocumentRecord", "doc_title", "string"),
                _field_descriptor("DocumentRecord", "doc_format", "string"),
                _field_descriptor("DocumentRecord", "doc_toc_level", "integer"),
                _field_descriptor("DocumentRecord", "doc_toc_order", "integer"),
                _field_descriptor("DocumentRecord", "doc_cat_uuid_fk", "string", "Category", "restrict"),
                _field_descriptor("DocumentRecord", "doc_parent_doc_fk", "string", "DocumentRecord", "null"),
                _field_descriptor("DocumentRecord", "doc_source_mode", "string"),
                _field_descriptor("DocumentRecord", "doc_external_url", "string"),
                _field_descriptor("DocumentRecord", "doc_asset_fk", "string", "MediaAsset", "null"),
                _field_descriptor("DocumentRecord", "doc_summary", "string"),
                _field_descriptor("DocumentRecord", "doc_status", "string"),
                _field_descriptor("DocumentRecord", "doc_created_at", "string"),
            _field_descriptor("DocumentRecord", "doc_project_uuid_fk", "string", "ProjectShowcase", "null"),
            ],
        ),
        (
            "SpecificationMetadata",
            "spec_uuid",
            "Formal specification metadata cascaded to DocumentRecord",
            [
                _field_descriptor("SpecificationMetadata", "spec_uuid", "string"),
                _field_descriptor("SpecificationMetadata", "spec_doc_uuid_fk", "string", "DocumentRecord", "cascade"),
                _field_descriptor("SpecificationMetadata", "spec_version", "string"),
                _field_descriptor("SpecificationMetadata", "spec_relational_id", "string"),
                _field_descriptor("SpecificationMetadata", "spec_author", "string"),
                _field_descriptor("SpecificationMetadata", "spec_release_ver", "string"),
            ],
        ),
    ]


def _archetype_media_app_specs() -> List[Tuple[str, str, str, List[Dict[str, Any]]]]:
    """Return ExternalMedia, MediaPlaylist, and StandaloneApp Format 105 entity specs."""
    return [
        (
            "ExternalMedia",
            "extmedia_uuid",
            "Video hub external streaming media records",
            [
                _field_descriptor("ExternalMedia", "extmedia_uuid", "string"),
                _field_descriptor("ExternalMedia", "extmedia_slug", "string"),
                _field_descriptor("ExternalMedia", "extmedia_title", "string"),
                _field_descriptor("ExternalMedia", "extmedia_type", "string"),
                _field_descriptor("ExternalMedia", "extmedia_url", "string"),
                _field_descriptor("ExternalMedia", "extmedia_duration_sec", "integer"),
                _field_descriptor("ExternalMedia", "extmedia_duration_formatted", "string"),
                _field_descriptor("ExternalMedia", "extmedia_cat_uuid_fk", "string", "Category", "restrict"),
                _field_descriptor("ExternalMedia", "extmedia_thumb_asset_fk", "string", "MediaAsset", "null"),
                _field_descriptor("ExternalMedia", "extmedia_created_at", "string"),
            ],
        ),
        (
            "MediaPlaylist",
            "playlist_uuid",
            "Curated playlists referencing ExternalMedia UUIDs",
            [
                _field_descriptor("MediaPlaylist", "playlist_uuid", "string"),
                _field_descriptor("MediaPlaylist", "playlist_slug", "string"),
                _field_descriptor("MediaPlaylist", "playlist_title", "string"),
                _field_descriptor("MediaPlaylist", "playlist_desc", "string"),
                _field_descriptor("MediaPlaylist", "playlist_extmedia_uuids_json", "string"),
                _field_descriptor("MediaPlaylist", "playlist_created_at", "string"),
            ],
        ),
        (
            "StandaloneApp",
            "app_uuid",
            "Standalone HTML5 web applications",
            [
                _field_descriptor("StandaloneApp", "app_uuid", "string"),
                _field_descriptor("StandaloneApp", "app_name", "string"),
                _field_descriptor("StandaloneApp", "app_slug", "string"),
                _field_descriptor("StandaloneApp", "app_description", "string"),
                _field_descriptor("StandaloneApp", "app_entry_file", "string"),
                _field_descriptor("StandaloneApp", "app_featured_asset_fk", "string", "MediaAsset", "null"),
                _field_descriptor("StandaloneApp", "app_created_at", "string"),
            ],
        ),
    ]


def _archetype_entity_specs() -> List[Tuple[str, str, str, List[Dict[str, Any]]]]:
    """Return the archetype content, documentation, video, and app Format 105 entity specs."""
    return (
        _archetype_editorial_specs()
        + _archetype_doc_specs()
        + _archetype_media_app_specs()
    )


def get_canonical_entities() -> List[Dict[str, Any]]:
    """Return the 16 canonical Format 105 entity definitions for site_master."""
    specs = _core_cms_entity_specs() + _archetype_entity_specs()
    entities: List[Dict[str, Any]] = []
    for name, primary_key, desc, fields in specs:
        entities.append(
            {
                "name": name,
                "file_path": f"data/{name.lower()}.105.bejson",
                "description": desc,
                "primary_key": primary_key,
                "schema_version": "1.0",
                "format_version": "105",
                "fields": fields,
            }
        )
    return entities


def build_schema_blueprint_doc(entities: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Serialize entity schema definitions into a Format 105a anti-regression blueprint."""
    rows: List[List[Any]] = []
    for ent in entities:
        row_uuid = _det_uuid4(f"blueprint.row.{ent['name']}")
        rows.append(
            [
                row_uuid,
                ent["name"],
                ent.get("primary_key", ""),
                ent.get("description", ""),
                ent.get("file_path", f"data/{ent['name'].lower()}.105.bejson"),
                ent.get("schema_version", "1.0"),
                json.dumps(ent["fields"], separators=(",", ":")),
            ]
        )
    return {
        "Format": "BEJSON",
        "Format_Version": "105a",
        "Format_Creator": "Elton Boehnen",
        "Records_Type": ["SchemaBlueprint"],
        "Schema_Version": "1.0.0",
        "Release_Version": get_project_version(),
        "Fields": BLUEPRINT_FIELDS,
        "Values": rows,
    }


def parse_schema_blueprint_doc(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Deserialize a Format 105a schema blueprint document into entity dicts."""
    entities: List[Dict[str, Any]] = []
    for row in doc.get("Values", []):
        # Index 0 is record_uuid; fields follow at 1..6
        entities.append(
            {
                "name": row[1],
                "primary_key": row[2] or "",
                "description": row[3] or "",
                "file_path": row[4] or f"data/{str(row[1]).lower()}.105.bejson",
                "schema_version": row[5] or "1.0",
                "format_version": "105",
                "fields": json.loads(row[6]),
            }
        )
    return entities


def union_merge_entities(
    base_entities: List[Dict[str, Any]],
    live_entities: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Union-merge canonical/blueprint entities with live introspected entities and field_uuids."""
    merged: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []

    def _absorb(ent: Dict[str, Any]) -> None:
        """Perform absorb."""
        name = ent["name"]
        if name not in merged:
            order.append(name)
            merged[name] = {
                "name": name,
                "primary_key": ent.get("primary_key", ""),
                "description": ent.get("description", ""),
                "file_path": ent.get("file_path", f"data/{name.lower()}.105.bejson"),
                "schema_version": ent.get("schema_version", "1.0"),
                "format_version": "105",
                "fields": list(ent.get("fields", [])),
            }
            return

        existing = merged[name]
        existing_by_name = {field_def["name"]: field_def for field_def in existing["fields"]}
        for field in ent.get("fields", []):
            fname = field["name"]
            if fname not in existing_by_name:
                existing["fields"].append(field)
                existing_by_name[fname] = field
            else:
                # Preserve live field_uuid / FK metadata if present
                if field.get("field_uuid") and not existing_by_name[fname].get("field_uuid"):
                    existing_by_name[fname]["field_uuid"] = field["field_uuid"]
                if field.get("fk_target_entity") and not existing_by_name[fname].get("fk_target_entity"):
                    existing_by_name[fname]["fk_target_entity"] = field["fk_target_entity"]
                if field.get("fk_on_delete") and not existing_by_name[fname].get("fk_on_delete"):
                    existing_by_name[fname]["fk_on_delete"] = field["fk_on_delete"]

    for ent in base_entities:
        _absorb(ent)
    for ent in live_entities:
        _absorb(ent)

    return [merged[entity_name] for entity_name in order]


def default_site_config_rows() -> List[Dict[str, str]]:
    """Default SiteConfig entries seeded on bootstrap and Factory Reset."""
    return [
        {"sys_key": "site_title", "sys_value": "IntegrityCMS", "sys_group": "identity"},
        {
            "sys_key": "site_description",
            "sys_value": "Integrity Era Static CMS built on BEJSON 105 & BEHTML",
            "sys_group": "identity"
        },
        {"sys_key": "site_creator", "sys_value": "Elton Boehnen", "sys_group": "identity"},
        {"sys_key": "base_url", "sys_value": "http://127.0.0.1:8000", "sys_group": "seo"},
        {"sys_key": "active_theme", "sys_value": "dark", "sys_group": "theme"},
        {"sys_key": "theme_pack", "sys_value": "default", "sys_group": "theme"},
        {"sys_key": "typography_preset", "sys_value": "default", "sys_group": "theme"},
        {"sys_key": "font_heading", "sys_value": "default", "sys_group": "theme"},
        {"sys_key": "font_body", "sys_value": "default", "sys_group": "theme"},
        {"sys_key": "font_mono", "sys_value": "default", "sys_group": "theme"},
        {"sys_key": "robots_policy", "sys_value": "User-agent: *\nAllow: /", "sys_group": "seo"},
        {"sys_key": "home_slot", "sys_value": "scaffold_master_index.html", "sys_group": "skeletons"},
        {"sys_key": "article_slot", "sys_value": "scaffold_blog_post.html", "sys_group": "skeletons"},
        {"sys_key": "category_slot", "sys_value": "scaffold_category_feed.html", "sys_group": "skeletons"},
        {"sys_key": "projects_slot", "sys_value": "scaffold_project_showcase.html", "sys_group": "skeletons"},
        {"sys_key": "bulletin_enabled", "sys_value": "false", "sys_group": "bulletin"},
        {"sys_key": "bulletin_mode", "sys_value": "announcement", "sys_group": "bulletin"},
        {"sys_key": "bulletin_title", "sys_value": "", "sys_group": "bulletin"},
        {"sys_key": "bulletin_body", "sys_value": "", "sys_group": "bulletin"},
        {"sys_key": "bulletin_url", "sys_value": "", "sys_group": "bulletin"},
        {"sys_key": "cloudflare_project", "sys_value": "", "sys_group": "deploy"},
        {"sys_key": "cloudflare_token_ref", "sys_value": "ENV:CLOUDFLARE_API_TOKEN", "sys_group": "deploy"},
    ]


def default_archetype_rows() -> List[Dict[str, Any]]:
    """Default MTV archetype registrations seeded on bootstrap and Factory Reset."""
    return [
        {
            "arch_id": "editorial",
            "arch_name": "Editorial Multi-Author Publication",
            "arch_enabled": True,
            "arch_route_prefix": "/blog",
            "arch_manifest_path": "blueprints/editorial/blueprint_manifest.bejson",
        },
        {
            "arch_id": "documentation",
            "arch_name": "Technical Documentation & E-Book Compendium",
            "arch_enabled": True,
            "arch_route_prefix": "/docs",
            "arch_manifest_path": "blueprints/documentation/blueprint_manifest.bejson",
        },
        {
            "arch_id": "portfolio",
            "arch_name": "Creative Portfolio & Digital Showcase",
            "arch_enabled": True,
            "arch_route_prefix": "/projects",
            "arch_manifest_path": "blueprints/portfolio/blueprint_manifest.bejson",
        },
        {
            "arch_id": "video_hub",
            "arch_name": "Video Hub & Streaming Archive",
            "arch_enabled": True,
            "arch_route_prefix": "/videos",
            "arch_manifest_path": "blueprints/video_hub/blueprint_manifest.bejson",
        },
        {
            "arch_id": "image_gallery",
            "arch_name": "Image Gallery & ImgBB Albums",
            "arch_enabled": True,
            "arch_route_prefix": "/gallery",
            "arch_manifest_path": "blueprints/image_gallery/blueprint_manifest.bejson",
        },
        {
            "arch_id": "apps",
            "arch_name": "Standalone HTML5 Applications",
            "arch_enabled": True,
            "arch_route_prefix": "/apps",
            "arch_manifest_path": "",
        },
    ]


# ------------------------------------------------------------------
# Site Registry MFDB v1.40 Schema (Multi-Site Router: internal1-5 / external1-5)
# ------------------------------------------------------------------
def get_site_registry_entities() -> List[Dict[str, Any]]:
    """Return canonical Format 105 entity definitions for storage/site_registry MFDB."""
    return [
        {
            "name": "SiteRegistryConfig",
            "description": "Global build mode (internal/external), external root, and active site slot key",
            "primary_key": "reg_key",
            "schema_version": "1.0",
            "fields": [
                _field_descriptor("SiteRegistryConfig", "reg_key", "string"),
                _field_descriptor("SiteRegistryConfig", "reg_value", "string"),
                _field_descriptor("SiteRegistryConfig", "reg_updated_at", "string"),
            ],
        },
        {
            "name": "SiteSlot",
            "description": "Fixed 5-slot site directory routing table for internal and external builds",
            "primary_key": "slot_key",
            "schema_version": "1.0",
            "fields": [
                _field_descriptor("SiteSlot", "slot_key", "string"),
                _field_descriptor("SiteSlot", "slot_label", "string"),
                _field_descriptor("SiteSlot", "slot_mode", "string"),
                _field_descriptor("SiteSlot", "slot_data_dir", "string"),
                _field_descriptor("SiteSlot", "slot_build_dir", "string"),
                _field_descriptor("SiteSlot", "slot_is_initialized", "boolean"),
                _field_descriptor("SiteSlot", "slot_created_at", "string"),
                _field_descriptor("SiteSlot", "slot_last_opened_at", "string"),
            ],
        },
    ]

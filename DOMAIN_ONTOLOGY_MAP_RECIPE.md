# Domain Vocabulary & Ontology Extraction Map & Recipe

- **Target**: `IntegrityCMS` (`.`, `all` first-party modules, V460 / PKG126)
- **Generated**: `2026-12-13`
- **Scope**: `49` first-party Python modules (`cms_cli.py`, `cms_run.py`, `src/domain/*.py`, `src/infra/*.py`, `src/services/*.py`, `src/web/**/*.py`), excluding `.git`, `node_modules`, `__pycache__`, `dist`, `build`, `tests/`, and vendored `libraries_105`.

## 1. Executive Summary
- **Key Findings / Extracted Units**: `18` canonical MFDB v1.40 / BEJSON 105 entities (`16` `site_master` + `2` `site_registry`), `16` declarative foreign-key relationships (`15` enforced `fk_target_entity` + `1` unconstrained soft `_fk`), `5` default site archetypes, `7` Home Page widget types, `6` media storage domains, `8` media types, `12` media roles, `10` fixed site storage slots (`5` internal + `5` external), and `8` concrete terminology drift hotspots.
- **Primary Goal**: Establish a ground-truth domain glossary, entity-relationship ontology, drift audit, and step-by-step alignment recipe for IntegrityCMS across code, schemas, routes, and documentation.

## 2. Standardized Map Table
| ID | Source (`file:line`) | Symbol / Concept | Category / Role | Target / Action | Dependencies / Notes |
|---|---|---|---|---|---|
| M-01 | `src/domain/dom_schema_105.py:78` | `SiteConfig` | Core Entity (`sys_key`) | `data/siteconfig.105.bejson` | Key-value site/theme/home_layout settings; `4` fields |
| M-02 | `src/domain/dom_schema_105.py:89` | `ArchetypeRegistry` | Core Entity (`arch_id`) | `data/archetyperegistry.105.bejson` | Enables/disables the `5` publishing verticals (`editorial`, `documentation`, `portfolio`, `video_hub`, `apps`) |
| M-03 | `src/domain/dom_schema_105.py:101` | `MediaAsset` | Core Entity (`asset_uuid`) | `data/mediaasset.105.bejson` | Domain-scoped local file metadata (`asset_domain`, `asset_media_type`, `asset_role`, `asset_keep_unused`); `16` fields |
| M-04 | `src/domain/dom_schema_105.py:124` | `Category` | Taxonomy Entity (`cat_uuid`) | `data/category.105.bejson` | Hierarchical self-FK `cat_parent_uuid_fk -> Category` (`on_delete: null`); scoped by `cat_domain` |
| M-05 | `src/domain/dom_schema_105.py:139` | `AuthorProfile` | Core Entity (`author_uuid`) | `data/authorprofile.105.bejson` | `author_avatar_asset_fk -> MediaAsset` (`on_delete: null`); fallback display name `"Author"` |
| M-06 | `src/domain/dom_schema_105.py:151` | `NavLink` | Core Entity (`nav_uuid`) | `data/navlink.105.bejson` | Topbar/drawer navigation items; `5` fields |
| M-07 | `src/domain/dom_schema_105.py:163` | `SocialLink` | Core Entity (`social_uuid`) | `data/sociallink.105.bejson` | Site footer/header social links; `4` fields |
| M-08 | `src/domain/dom_schema_105.py:174` | `AdUnit` | Core Entity (`ad_uuid`) | `data/adunit.105.bejson` | `ad_banner_asset_fk -> MediaAsset` (`on_delete: null`); `6` fields |
| M-09 | `src/domain/dom_schema_105.py:187` | `ExternalConfig` | Core Entity (`config_key`) | `data/externalconfig.105.bejson` | Secret pointer references (`ENV:...`) for GitHub/Cloudflare integrations |
| M-10 | `src/domain/dom_schema_105.py:200` | `ProjectShowcase` | Archetype Entity (`project_uuid`) | `data/projectshowcase.105.bejson` | `project_cat_uuid_fk -> Category` (`restrict`), `project_featured_asset_fk -> MediaAsset` (`null`) |
| M-11 | `src/domain/dom_schema_105.py:225` | `PageRecord` | Archetype Entity (`page_uuid`) | `data/pagerecord.105.bejson` | `5` enforced FKs (`Category`, `AuthorProfile`, `MediaAsset` x2, `ProjectShowcase`) + `1` unconstrained `page_featured_diagram_fk` |
| M-12 | `src/domain/dom_schema_105.py:248` | `DocumentRecord` | Archetype Entity (`doc_uuid`) | `data/documentrecord.105.bejson` | `doc_cat_uuid_fk -> Category` (`restrict`), `doc_parent_doc_fk -> DocumentRecord` (`null`) |
| M-13 | `src/domain/dom_schema_105.py:265` | `SpecificationMetadata` | Archetype Entity (`spec_uuid`) | `data/specificationmetadata.105.bejson` | `spec_doc_uuid_fk -> DocumentRecord` (`cascade`) |
| M-14 | `src/domain/dom_schema_105.py:278` | `ExternalMedia` | Archetype Entity (`extmedia_uuid`) | `data/externalmedia.105.bejson` | `extmedia_cat_uuid_fk -> Category` (`restrict`), `extmedia_thumb_asset_fk -> MediaAsset` (`null`) |
| M-15 | `src/domain/dom_schema_105.py:295` | `MediaPlaylist` | Archetype Entity (`playlist_uuid`) | `data/mediaplaylist.105.bejson` | Video Hub playlist groupings; `6` fields |
| M-16 | `src/domain/dom_schema_105.py:308` | `StandaloneApp` | Archetype Entity (`app_uuid`) | `data/standaloneapp.105.bejson` | `app_featured_asset_fk -> MediaAsset` (`null`); single-file HTML5 apps |
| M-17 | `src/domain/dom_schema_105.py:510` | `SiteRegistryConfig` | Registry Entity (`reg_key`) | `storage/site_registry/` MFDB | Stores global active slot key and external root configuration |
| M-18 | `src/domain/dom_schema_105.py:521` | `SiteSlot` | Registry Entity (`slot_key`) | `storage/site_registry/` MFDB | Tracks `internal1..5` and `external1..5` slot paths, labels, and initialization state |
| M-19 | `src/domain/dom_home_widgets.py:342` | `HOME_WIDGET_REGISTRY` | Domain Registry | `bp_home_editor.py` / `svc_site_builder.py` | `7` widget IDs (`news_latest_bulletin_feed`, `bulletin_banner`, `cta_card`, `category_spotlight`, `quick_links`, `custom_html_card`, `none`) |
| M-20 | `src/services/svc_media.py` | `MEDIA_DOMAINS` / `MEDIA_TYPES` / `MEDIA_ROLES` | Media Taxonomy | `assets/<domain>/<filename>` | `6` domains (`5` retained in Stage 6), `8` types, `12` roles, `14` forbidden active extensions |
| M-21 | `src/domain/dom_strategy_renderers.py:33` | `TAXONOMY_SKELETONS` | Render Contract | `resources/themes/<pack>/templates/skeletons/` | Maps each archetype strategy (`EditorialRenderer`, `DocumentRenderer`, `PortfolioRenderer`, `VideoHubRenderer`, `AppsRenderer`) to feed/page skeletons |
| M-22 | `src/services/svc_site_builder.py` | `StaticSiteBuilder` | Tier 4 Orchestrator | `svc_build_assets.py` + `svc_build_feeds.py` | 8-stage atomic staging build pipeline emitting HTML, RSS, JSON Feed, sitemap, and `.build_hash.sha256` |

## 3. Categorized Lists & Contracts

### 3.1 Canonical Domain Glossary
| Term | Literal Definition | Aliases / Collisions | Source (`file:line`) |
|---|---|---|---|
| **Site Master (`site_master`)** | Per-slot MFDB v1.40 database containing `16` BEJSON 105 entity tables for one website. | "Site DB", "Active Slot Store" | `src/domain/dom_schema_105.py:73-324` |
| **Site Registry (`site_registry`)** | Global MFDB v1.40 catalog tracking the `10` fixed storage slots (`SiteSlot`) and active selection (`SiteRegistryConfig`). | "Slot Registry", "Site Manager DB" | `src/domain/dom_schema_105.py:506-536` |
| **Site Slot (`SiteSlot`)** | One of `10` fixed storage containers (`internal1..5`, `external1..5`) holding an isolated `data/` + `build/` tree. | `slot_key` vs `site_key` (`cms_cli.py --site`) | `src/domain/dom_schema_105.py:521`, `src/services/svc_site_registry.py` |
| **Archetype (`ArchetypeRegistry`)** | Pluggable publishing vertical enabled per site (`editorial`, `documentation`, `portfolio`, `video_hub`, `apps`) with a route prefix and strategy renderer. | "Blueprint" (`/blueprints` UI, `bp_archetypes.py`), "Vertical", "Taxonomy" | `src/domain/dom_schema_105.py:89,462` |
| **Page (`PageRecord`)** | Editorial content unit stored in `pagerecord.105.bejson` with markdown/HTML body, slug, status, Pacific timestamp, category, and author. | "Article" (`article_slot`), "Post" (`home_featured_posts`), "Editorial" (`/editorial`) | `src/domain/dom_schema_105.py:225`, `src/domain/dom_security.py:58` |
| **Category (`Category`)** | Hierarchical classification node (`cat_uuid`, `cat_slug`, `cat_domain`, `cat_parent_uuid_fk`) scoped to an owning archetype domain. | "Taxonomy" (`TAXONOMY_SKELETONS`), "Section" | `src/domain/dom_schema_105.py:124`, `src/web/blueprints/bp_editorial_categories.py` |
| **Uncategorized** | Seeded, protected default editorial `Category` (`cat_slug='uncategorized'`) auto-assigned to unassigned pages and fallback target on category deletion. | `"None"` (removed legacy label) | `src/services/svc_lifecycle.py:293-298` |
| **Media Asset (`MediaAsset`)** | Locally uploaded file stored under `assets/<domain>/<filename>` with SHA-256 deduplication, domain retention, and role metadata. | "Asset", "Upload", "Gallery Item" (only `content` domain images appear in public gallery) | `src/domain/dom_schema_105.py:101`, `src/services/svc_media.py` |
| **Media Domain (`MEDIA_DOMAINS`)** | Storage partition (`branding`, `seo`, `site`, `content`, `theme`, `download`); all except `content` belong to `RETAINED_DOMAINS` immune to Stage 6 pruning. | "Asset Domain" | `src/services/svc_media.py` |
| **Home Widget (`HOME_WIDGET_REGISTRY`)** | Declarative pure-CSS widget rendered into the top `8x3` or dual `4x4` home page slots (`news_latest_bulletin_feed`, `bulletin_banner`, `cta_card`, `category_spotlight`, `quick_links`, `custom_html_card`, `none`). | "Bulletin", "CTA Widget" | `src/domain/dom_home_widgets.py:342` |
| **Theme Pack (`theme_pack`)** | Self-contained directory under `resources/themes/<pack>/{styles,templates}` composing `tokens.css` + `skeletons/*.css` + `components.css` for `light` and `dark` modes. | "Theme" (collides with `light`/`dark` `VALID_THEMES`) | `src/domain/dom_theme_engine.py:13`, `src/domain/dom_security.py:297` |
| **Skeleton (`TAXONOMY_SKELETONS`)** | Per-archetype HTML template pair (`feed.html` / `page.html`) resolved inside the active theme pack and checked by `scaffold_fluff_linter`. | "Template", "Scaffold" | `src/domain/dom_strategy_renderers.py:33`, `src/domain/dom_security.py:17` |
| **Token (`TOKEN_PATTERN`)** | Uppercase `{{ TOKEN_NAME }}` placeholder interpolated by `dom_token_engine.py` and verified empty/resolved in Stage 8 lint. | "Slot Token", "Template Variable" | `src/domain/dom_token_engine.py:11` |
| **Standalone App (`StandaloneApp`)** | Self-contained HTML5 application managed by `svc_apps.py` and rendered under `/apps`. | "App Asset", "HTML5 App" | `src/domain/dom_schema_105.py:308`, `src/services/svc_apps.py` |
| **Document (`DocumentRecord`)** | Hierarchical documentation page (`doc_parent_doc_fk`) optionally paired with `SpecificationMetadata` and compiled into e-books. | "Doc", "E-Book Chapter" | `src/domain/dom_schema_105.py:248,265` |
| **External Media (`ExternalMedia`)** | Video Hub item referencing an external stream/embed URL, categorized and optionally grouped by `MediaPlaylist`. | "Video", "Stream" | `src/domain/dom_schema_105.py:278,295` |
| **Admin Token** | Optional shared secret enforced on non-loopback binds (`X-Admin-Token` / Bearer) with per-app sliding-window rate limiting (`AuthRateLimiter`). | `INTEGRITY_CMS_ADMIN_TOKEN` (canonical) vs `BEJSON_CMS_ADMIN_TOKEN` (legacy fallback) | `src/infra/inf_web_shell.py:129-142`, `cms_run.py:4,42` |

### 3.2 Entity-Relationship Map
- **Editorial & Taxonomy Graph**:
  - `Category` --[`cat_parent_uuid_fk` (`on_delete: null`)]--> `Category` (`src/domain/dom_schema_105.py:124`)
  - `PageRecord` --[`page_cat_uuid_fk` (`on_delete: restrict`)]--> `Category` (`src/domain/dom_schema_105.py:225`)
  - `PageRecord` --[`page_author_uuid_fk` (`on_delete: null`)]--> `AuthorProfile` (`src/domain/dom_schema_105.py:225`)
  - `PageRecord` --[`page_featured_asset_fk` (`on_delete: null`)]--> `MediaAsset` (`src/domain/dom_schema_105.py:225`)
  - `PageRecord` --[`page_og_asset_fk` (`on_delete: null`)]--> `MediaAsset` (`src/domain/dom_schema_105.py:225`)
  - `PageRecord` --[`page_project_uuid_fk` (`on_delete: null`)]--> `ProjectShowcase` (`src/domain/dom_schema_105.py:225`)
  - `PageRecord` --[`page_featured_diagram_fk` (unconstrained soft ref, no `fk_target_entity`)]--> `MediaAsset` (`NEEDS_VERIFICATION`: intended target is diagram `MediaAsset` or legacy diagram ID; `src/domain/dom_schema_105.py:225`)
- **Documentation Graph**:
  - `DocumentRecord` --[`doc_cat_uuid_fk` (`on_delete: restrict`)]--> `Category` (`src/domain/dom_schema_105.py:248`)
  - `DocumentRecord` --[`doc_parent_doc_fk` (`on_delete: null`)]--> `DocumentRecord` (`src/domain/dom_schema_105.py:248`)
  - `SpecificationMetadata` --[`spec_doc_uuid_fk` (`on_delete: cascade`)]--> `DocumentRecord` (`src/domain/dom_schema_105.py:265`)
- **Portfolio, Video Hub, Apps & Site Chrome Graph**:
  - `ProjectShowcase` --[`project_cat_uuid_fk` (`on_delete: restrict`)]--> `Category` (`src/domain/dom_schema_105.py:200`)
  - `ProjectShowcase` --[`project_featured_asset_fk` (`on_delete: null`)]--> `MediaAsset` (`src/domain/dom_schema_105.py:200`)
  - `ExternalMedia` --[`extmedia_cat_uuid_fk` (`on_delete: restrict`)]--> `Category` (`src/domain/dom_schema_105.py:278`)
  - `ExternalMedia` --[`extmedia_thumb_asset_fk` (`on_delete: null`)]--> `MediaAsset` (`src/domain/dom_schema_105.py:278`)
  - `StandaloneApp` --[`app_featured_asset_fk` (`on_delete: null`)]--> `MediaAsset` (`src/domain/dom_schema_105.py:308`)
  - `AuthorProfile` --[`author_avatar_asset_fk` (`on_delete: null`)]--> `MediaAsset` (`src/domain/dom_schema_105.py:139`)
  - `AdUnit` --[`ad_banner_asset_fk` (`on_delete: null`)]--> `MediaAsset` (`src/domain/dom_schema_105.py:174`)
- **Multi-Site Registry & Configuration Graph**:
  - `SiteRegistryConfig` --[selects active `slot_key` (logical ref)]--> `SiteSlot` (`src/domain/dom_schema_105.py:510,521`)
  - `SiteSlot` --[owns filesystem root `slot_data_dir` / `slot_build_dir`]--> `site_master` MFDB (`src/services/svc_site_registry.py`)
  - `SiteConfig` (`group='home_layout'`) --[parameterizes]--> `HOME_WIDGET_REGISTRY` (`src/domain/dom_home_widgets.py:19,342`)

### 3.3 Terminology Drift Hotspots
- **Drift-01: `Archetype` vs `Blueprint` (High)** -- Schema entity is `ArchetypeRegistry` (`dom_schema_105.py:89`), Python module is `bp_archetypes.py:2`, and sidebar group is `"Archetypes"` (`inf_web_shell.py:37`), yet the admin route is `/blueprints` (`bp_archetypes.py:20`), sidebar label is `"Blueprints (MTV)"` (`inf_web_shell.py:34`), and manifest field is `arch_manifest_path: "blueprints/..."` (`dom_schema_105.py:468`). Meanwhile "blueprint" also collides with Flask `Blueprint` (`src/web/blueprints/`).
- **Drift-02: `PageRecord` vs `Article` vs `Post` vs `Editorial` (High)** -- Entity is `PageRecord` (`dom_schema_105.py:225`), admin URL is `/editorial` (`bp_editorial.py`), public route prefix is `/blog` (`dom_schema_105.py:467`), skeleton config key is `article_slot` (`dom_security.py:58`), and Home Page Editor calls them `Featured Posts` (`dom_home_widgets.py:51`).
- **Drift-03: `slot_key` vs `site_key` (Medium)** -- Registry entity `SiteSlot` uses `slot_key` (`dom_schema_105.py:521`), while `CMSPaths` uses `site_key` (`bp_publisher.py:181`), and `cms_cli.py:42` exposes `--site <slot>`.
- **Drift-04: `Theme` vs `Theme Pack` (Medium)** -- `VALID_THEMES = ("light", "dark")` (`dom_theme_engine.py:13`) refers to color mode, while `theme_pack` (`dom_security.py:297`) refers to the stylesheet/template bundle directory under `resources/themes/<pack>/`.
- **Drift-05: `IntegrityCMS` vs legacy `BEJSON_CMS` (Low - Transitional)** -- Legacy `BEJSON_CMS_ADMIN_TOKEN` fallback remains in `src/infra/inf_web_shell.py:132` and `cms_run.py:4`; `cms_cli.py:145-146` and `svc_migrate_104.py:2,356` retain `BEJSON_CMS` appropriately for legacy 104 migration context.
- **Drift-06: `Category` vs `Taxonomy` (Medium)** -- Database table is `Category` (`dom_schema_105.py:124`), while `dom_strategy_renderers.py:33` uses `TAXONOMY_SKELETONS` to mean archetype template bundles rather than category hierarchies.
- **Drift-07: Unconstrained `_fk` Suffix on `PageRecord.page_featured_diagram_fk` (Medium)** -- Field name follows the `_fk` foreign-key suffix convention (`dom_schema_105.py:225`), but omits `fk_target_entity` and `fk_on_delete`, creating ambiguity between relational FK enforcement and soft string pointers.
- **Drift-08: `Skeleton` vs `Template` vs `Scaffold` (Low)** -- `ALLOWED_TEMPLATES` (`dom_security.py:17`), `ALLOWED_SKELETON_SLOT_KEYS` (`dom_security.py:58`), and `scaffold_fluff_linter` (`cms_cli.py:142`) all refer to HTML files inside `resources/themes/<pack>/templates/`.

## 4. Ordered Execution / Synthesis Recipe (Ontology Alignment)
1. **Step 1 - Freeze Canonical Lexicon in `AGENTS.md` / Glossary**: Adopt one primary term per concept (`SiteSlot` / `slot_key`, `Archetype` for verticals vs Flask `Blueprint` for HTTP modules, `PageRecord` / `Page` for editorial units, `Color Mode` for `light`/`dark` vs `Theme Pack` for `resources/themes/<pack>`). -> **Verify**: `grep -n "Archetype\|Theme Pack\|SiteSlot" AGENTS.md DOMAIN_ONTOLOGY_MAP_RECIPE.md`
2. **Step 2 - Resolve `page_featured_diagram_fk` Schema Contract**: Decide whether `page_featured_diagram_fk` (`src/domain/dom_schema_105.py:225`) formally targets `MediaAsset` (`fk_target_entity="MediaAsset"`, `fk_on_delete="null"`) or should be renamed/documented as an unconstrained reference during the next schema bump. -> **Verify**: `python3 -c "from src.domain.dom_schema_105 import get_canonical_entities; print([f for e in get_canonical_entities() if e['name']=='PageRecord' for f in e['fields'] if f['name'].endswith('_fk')])"`
3. **Step 3 - Disambiguate `Archetype` vs `Blueprint` Labels**: Keep `/blueprints` route compatibility if external bookmarks exist (or migrate cleanly per zero-shim policy when ready), and rename UI copy `"Blueprints (MTV)"` (`src/infra/inf_web_shell.py:34`) to `"Archetypes"` so Flask blueprints and CMS archetypes never collide in developer docs. -> **Verify**: `grep -rn "Blueprints (MTV)" src/`
4. **Step 4 - Clarify `Color Mode` vs `Theme Pack` Naming**: Document `active_theme` (`light`/`dark`) explicitly as `Color Mode` in UI labels and `SiteConfig` descriptions while reserving `Theme Pack` exclusively for `theme_pack` bundle directories. -> **Verify**: `grep -rn "active_theme\|theme_pack" src/domain/ src/web/`
5. **Step 5 - Standardize `slot_key` Across CLI & Paths**: Document `--site <slot_key>` help text in `cms_cli.py` to state `Target SiteSlot key (internal1..5, external1..5)` and align `CMSPaths.site_key` docstrings with `SiteSlot.slot_key`. -> **Verify**: `python3 cms_cli.py --help`
6. **Step 6 - Retire Legacy `BEJSON_CMS_ADMIN_TOKEN` After Deprecation Window**: Once all host environments migrate to `INTEGRITY_CMS_ADMIN_TOKEN`, remove the `BEJSON_CMS_ADMIN_TOKEN` fallback in `src/infra/inf_web_shell.py:132` and `cms_run.py:4` (preserving `BEJSON_CMS` references strictly inside `svc_migrate_104.py` and `migrate-104` CLI help). -> **Verify**: `grep -rn "BEJSON_CMS_ADMIN_TOKEN" cms_run.py src/`

## 5. Verification & Readiness Gates
- [ ] `python3 -c "from src.domain.dom_schema_105 import get_canonical_entities, get_site_registry_entities; assert len(get_canonical_entities()) == 16 and len(get_site_registry_entities()) == 2; print('SCHEMA_OK')"`
- [ ] `python3 -m unittest discover -s tests -p "test_*.py"` (`125` tests discovered, `0` failures)
- [ ] `python3 cms_cli.py build && python3 cms_cli.py lint` (`0` template or token violations)
- [ ] Every `_fk` field in `src/domain/dom_schema_105.py` has an explicit `fk_target_entity` and `fk_on_delete` policy (or is documented in the ontology exceptions list).
- [ ] `DOMAIN_ONTOLOGY_MAP_RECIPE.md` exists at repository root and matches live V460 symbol names and `file:line` citations.

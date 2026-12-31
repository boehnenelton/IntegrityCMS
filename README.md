# IntegrityCMS
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`

IntegrityCMS is a multi-site static site generator and local web content management system built on Python 3.10+, Flask, and BEJSON 105 / MFDB v1.40 multi-file databases. It manages up to ten isolated site slots (five internal, five external), compiles five content archetypes plus short-form bulletins through a deterministic eight-stage static build pipeline, and ships with a unified mobile-first admin interface alongside a Flask-free headless CLI.

![Version](https://img.shields.io/badge/version-538-000000?style=flat-square)
![Package](https://img.shields.io/badge/package-PKG211-DE2626?style=flat-square)
![Python](https://img.shields.io/badge/python-3.10%2B-000000?style=flat-square)
![Tests](https://img.shields.io/badge/tests-463%20discovered-000000?style=flat-square)
![License](https://img.shields.io/badge/license-PolyForm--Noncommercial--1.0.0-DE2626?style=flat-square)

---

## Table of Contents

- [Prerequisites & Environment Setup](#prerequisites--environment-setup)
- [Installation & Quick Start](#installation--quick-start)
- [Core Features & Content Workflows](#core-features--content-workflows)
- [Visual Interface Tour](#visual-interface-tour)
- [Six-Tier Layered Architecture](#six-tier-layered-architecture)
- [Repository Directory Layout](#repository-directory-layout)
- [Storage & MFDB v1.40 Schema Topology](#storage--mfdb-v140-schema-topology)
- [Multi-Site 5+5 Slotted Storage & Recovery](#multi-site-55-slotted-storage--recovery)
- [Deterministic 8-Stage Static Build Pipeline](#deterministic-8-stage-static-build-pipeline)
- [Unified Theme Bundles & BECSS Design System](#unified-theme-bundles--becss-design-system)
- [Admin Web Interface & Route Matrix](#admin-web-interface--route-matrix)
- [Headless CLI & Launcher Reference](#headless-cli--launcher-reference)
- [Security Hardening Controls](#security-hardening-controls)
- [Testing & Verification](#testing--verification)
- [Attribution & License](#attribution--license)

---

## Prerequisites & Environment Setup

### Runtime Requirements

| Component | Requirement | Notes |
| --- | --- | --- |
| Python | `3.10+` | Set `PYTHONDONTWRITEBYTECODE=1` to avoid bytecode caches |
| Flask / Werkzeug | `>=3.0,<4.0` | Required for `cms_run.py` admin UI; not required by `cms_cli.py` |
| Markdown (`markdown`) | `>=3.5,<4.0` | Renders editorial and documentation Markdown bodies to sanitized HTML |
| Pillow (`PIL`) | `>=10.0,<12.0` | Validates media uploads, converts favicons, and generates thumbnails |
| Bundled BEJSON 105 Core | Included under `src/lib/` | Self-contained local bundle (BEJSON 105SF, MFDB v1.40, `scaffold_fluff_linter`) |
| Playwright (Optional) | `termux-playwright` or Playwright | Only required for browser E2E tests (`tests/test_playwright_e2e.py`) |
| Wrangler CLI (Optional) | `npx wrangler` | Only required for live Cloudflare Pages deployment (`--dry-run` works offline) |

### Environment Variables

All external secrets are referenced via `ENV:<VAR_NAME>` pointers and resolved at runtime through `SecretVaultResolver` (`src/infra/inf_secrets.py`). No credentials are stored in database tables or configuration files.

```bash
# Required ONLY when binding cms_run.py to a non-loopback host (e.g. 0.0.0.0)
export INTEGRITY_CMS_ADMIN_TOKEN="replace-with-high-entropy-token"

# Optional comma-separated Host header allowlist for wildcard binds
export INTEGRITY_CMS_TRUSTED_HOSTS="192.168.1.50,cms.local"

# Optional custom Flask session signing secret (auto-persisted if omitted)
export MTV_SCAFFOLD_SECRET_KEY="replace-with-64-hex-chars"

# Optional HTTPS-only cookie flag when served behind TLS
export INTEGRITY_CMS_SECURE_COOKIES="true"

# Required ONLY when deploying to Cloudflare Pages via cms_cli.py deploy or /publish/cloudflare
export CLOUDFLARE_API_TOKEN="replace-with-cloudflare-pages-token"
```

---

## Installation & Quick Start

IntegrityCMS is self-contained and anchors all relative paths to the repository root (`$PROJECT_ROOT`).

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Launch the Unified Admin Interface

```bash
cd "$PROJECT_ROOT"
PYTHONDONTWRITEBYTECODE=1 python3 cms_run.py
```

By default, the admin server binds to `http://127.0.0.1:5001`. On first launch, `SiteRegistryService.bootstrap_registry()` initializes `storage/site_registry/105a.mfdb.bejson`, seeds the fixed 5+5 slot table, bootstraps `storage/internal1/data/site_master/105a.mfdb.bejson`, and runs referential integrity verification.

### 3. Run a Static Build & Local Preview from the CLI

```bash
# Run the deterministic 8-stage static build on the active site slot
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py build

# Serve the generated static output at http://127.0.0.1:8000
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py preview --host 127.0.0.1 --port 8000
```

### 4. Target a Specific Site Slot or Lint Templates

```bash
# Initialize and build internal slot 2 without switching the active slot
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py --site internal2 build --init

# Lint the active theme pack templates for structural or placeholder violations
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py lint

# Perform headless CRUD without starting Flask
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py pages list
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py docs list
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py media audit
```

---

## Core Features & Content Workflows

1. **Five Modular Content Archetypes & Short Bulletins**:
   - **Editorial** (`bp_editorial.py`, `bp_editorial_categories.py`, `EditorialRenderer`): Articles, blog posts, static pages, protected `Uncategorized` default category, hierarchical taxonomy categories with cycle detection, author profiles, draft/published lifecycle, duplication, Markdown-to-HTML conversion, and batch `.html`/`.htm` ingestion (`/editorial/import-html`).
   - **Documentation** (`bp_docs.py`, `DocumentRenderer`): Multi-format technical documents (`markdown`, `pdf`, `html`, `text`, `bejson`, `json`, `external`), radio-toggled local upload vs external URL linking, parent-child TOC hierarchy with cycle protection, specification metadata panels, batch multi-document upload (`/docs-admin/batch-import`), and consolidated e-book compilation.
   - **Portfolio** (`bp_portfolio.py`, `PortfolioRenderer`): Project showcase hubs with top sub-tab navigation (`Overview`, `Sub-Pages`, `Resources`, `Posts`), standalone sub-pages, per-project media galleries, linked editorial posts, and non-clobbering GitHub repository import and synchronization.
   - **Video Hub** (`bp_video_hub.py`, `VideoHubRenderer`): External video catalog with HTTPS embed enforcement and ordered playlists.
   - **Standalone Apps** (`bp_apps.py`, `AppsRenderer`): Self-contained HTML5/JS application ZIP uploads with atomic staging, auto-flattening, case-collision rejection, entry-file verification, and sandboxed output under `standalone_apps/`.
   - **Bulletins** (`bp_bulletins.py`, `dom_bulletins.py`): Short-form site updates (up to 280 characters) displayed in a compact collapsible homepage component with a paginated `/bulletins/` archive and permalinks.
2. **Home Page Editor & Reusable Widgets**:
   - **Home Page Editor** (`bp_home_editor.py`, `dom_home_widgets.py`): Configure the top `8x3` widget zone (e.g., Bulletins Compact Collapsible Feed), custom homepage HTML / published article section (`Zone 1B`), mid-row CTA cards, and featured posts ordering.
   - **Reusable Widgets** (`bp_widgets.py`, `dom_widgets.py`): Configure reusable slim post/page bars once and assign them to slots (`post_below`, `page_below`) with strict URL and HTML sanitization.
3. **Multi-Site 5+5 Slotted Storage & Slot Snapshots**:
   - Manage five internal slots (`internal1`..`internal5`) under `storage/` and five external slots (`external1`..`external5`) under a validated user-defined external directory.
   - Export and restore per-slot MFDB snapshots (`svc_snapshot.py`) as `.105a.bejson` or streamed ZIP packages with SHA-256 verification, Zip-Slip/symlink guards, pre-swap `deep_verify()`, and automatic rollback.
4. **Domain-Separated Media Library**:
   - Organizes uploaded assets under `assets/<domain>/<filename>` (`branding`, `seo`, `site`, `content`, `theme`, `download`) with SHA-256 deduplication, magic-byte inspection, favicon ICO conversion (`/system/favicon`), retention toggles (`keep_unused`), external media URL registration, and orphan/missing-file auditing.
5. **Checkbox-Gated Taxonomy Inclusion & Unified Theme Bundles**:
   - Enable or disable individual archetypes from `/build-config` to exclude their pages, navigation pills, feeds, and standalone apps from static builds without deleting stored records.
   - Package CSS stylesheets and HTML templates together under `resources/themes/<pack_name>/{styles,templates}`.

---

## Visual Interface Tour

All captures below were rendered via headless Chromium across Desktop (`1280x800`) and Mobile Portrait (`360x780`) viewports with zero horizontal overflow (`scrollWidth === innerWidth`), then aspect-ratio scaled to a maximum dimension of `420px`.

![Admin Dashboard Desktop](images/01_admin_dashboard_desktop.png)
*_Figure 1: IntegrityCMS Admin Dashboard (Desktop 1280x800) with sidebar slot switcher and entity KPI cards_*

![Admin Editorial Manager Desktop](images/02_admin_editorial_desktop.png)
*_Figure 2: Editorial Manager workspace (`/editorial`) for articles, pages, categories, authors, and batch HTML import_*

![Admin Build Configuration Desktop](images/03_admin_build_config_desktop.png)
*_Figure 3: Build Configuration (`/build-config`) with internal/external build modes, theme bundle selector, and taxonomy gates_*

![Admin Home Page Editor Desktop](images/04_admin_home_editor_desktop.png)
*_Figure 4: Home Page Editor (`/home-editor`) configuring Zone 1 top widget, Zone 1B custom HTML/article, and featured posts_*

![Admin Dashboard Mobile](images/05_admin_dashboard_mobile.png)
*_Figure 5: Admin Dashboard (Mobile Portrait 360x780) using hamburger drawer navigation and responsive two-column KPI grid_*

![Public Static Portal Desktop](images/06_public_portal_desktop.png)
*_Figure 6: Generated static portal (`index.html`, Desktop 1280x800) rendered in default dark mode with Bulletins, CTAs, and category filters_*

![Public Static Portal Mobile](images/07_public_portal_mobile.png)
*_Figure 7: Generated static portal (Mobile Portrait 360x780) with collapsed navigation drawer, stacked CTAs, and feed sort control_*

![Public Editorial Feed Desktop](images/08_public_editorial_feed_desktop.png)
*_Figure 8: Generated editorial feed (`/blog/index.html`, Desktop 1280x800) with breadcrumbs, category filter pills, and sort control_*

---

## Six-Tier Layered Architecture

IntegrityCMS enforces a strict six-tier architecture verified by automated AST tests (`tests/test_phase6_hardening.py` and `tests/test_ast_code_quality.py`). No module below Tier 5 imports `flask` (aside from the explicit web shell helper `src/infra/inf_web_shell.py`), allowing the entire database, rendering, and build stack to run headlessly.

```mermaid
flowchart TD
    T6["Tier 6: Entrypoints (cms_run.py, cms_cli.py, src/web/app.py)"]
    T5["Tier 5: Web Blueprints (16 CMS bp_*.py + 3 /mtv)"]
    T4["Tier 4: Application Services (22 svc_*.py modules)"]
    T3["Tier 3: Domain Engines & Schemas (18 dom_*.py modules)"]
    T2["Tier 2: Infrastructure & Gateways (8 inf_*.py modules)"]
    T1["Tier 1: Bundled BEJSON 105 / MFDB v1.40 Core (src/lib/)"]

    T6 --> T5
    T6 --> T4
    T5 --> T4
    T4 --> T3
    T4 --> T2
    T3 --> T1
    T2 --> T1
```

### Layer Responsibilities & Module Counts

| Tier | Directory / Entrypoints | Modules | Responsibilities | Strict Boundary |
| --- | --- | ---: | --- | --- |
| **Tier 1** | `src/lib/` | 8 vendored families | Bundled BEJSON 105SF core, MFDB v1.40 engine, `ResilientPIDLock`, `scaffold_fluff_linter`, e-book & graphics helpers | Zero application imports |
| **Tier 2** | `src/infra/` | 7 | `CMSPaths` confinement, `DB105Gateway`, `inf_logging`, `SecretVaultResolver`, `inf_time` (UTC/Pacific), `inf_version`, `inf_web_shell` | No business/build orchestration |
| **Tier 3** | `src/domain/` | 17 | 17-entity `site_master` + 2-entity `site_registry` schemas, security sanitizers, bulletins, projects, home/reusable widgets, strategy renderers, SEO/theme/token engines | Zero Flask imports; pure domain logic |
| **Tier 4** | `src/services/` | 22 | Multi-site slot router, 8-stage static builder (`svc_site_builder`, `svc_build_assets`, `svc_build_feeds`), CRUD, CLI CRUD, documents, projects, media, apps, import, snapshot, GitHub, Cloudflare, preview server, lifecycle | Zero Flask imports; lock-guarded I/O |
| **Tier 5** | `src/web/blueprints/` | 16 (+ 3 `/mtv`) | 16 CMS admin blueprints + 3 bundled `/mtv` scaffold blueprints (136 total routes including 7 app-level endpoints) | Delegates all mutations to Tier 4 |
| **Tier 6** | `cms_run.py`, `cms_cli.py`, `src/web/app.py` | 3 | Process bootstrap, non-loopback auth gate, Flask app factory, CLI argument parsing and dispatch | Thin composition roots |

---

## Repository Directory Layout

```text
.
├── .beignore
├── .gitignore
├── .nomedia
├── README.md                          # Architecture, visual tour & operator reference
├── bejson_project.json                # Solid integer version & PKG# tracker + changelog
├── cms_cli.py                         # Headless CLI (build, preview, deploy, reset, lint, pages, media, docs)
├── cms_run.py                         # Unified Flask Admin launcher (default 127.0.0.1:5001)
├── config.105a.bejson                 # Canonical BEJSON 105a runtime configuration table
├── requirements.txt                   # flask, markdown, Pillow
├── blueprints/                        # Declarative archetype packs (documentation, editorial, portfolio, video_hub)
├── images/                            # 420p aspect-ratio-scaled Playwright UI captures (8 PNG files)
├── resources/
│   ├── scripts/                       # admin-shell.css, admin-shell.js, becss-site.js
│   └── themes/
│       └── default/
│           ├── styles/                # tokens.css, framework_core_layout.css, components.css, dark.css, light.css
│           │   └── skeletons/         # 00_base_chrome.css .. 05_home_widgets.css
│           └── templates/             # 14 root scaffold_*.html + skeletons/<taxonomy>/{feed,page}.html
├── src/
│   ├── domain/                        # Tier 3: 18 dom_*.py modules
│   ├── infra/                         # Tier 2: 8 inf_*.py modules
│   ├── lib/                           # Tier 1: Bundled libraries_105 (8 families)
│   ├── services/                      # Tier 4: 22 svc_*.py modules
│   └── web/
│       ├── app.py                     # Tier 6: Flask app factory & error handlers
│       ├── ui_components.py           # Shared table, flash & content-negotiation helpers
│       └── blueprints/                # Tier 5: 16 admin blueprints (bp_*.py)
├── storage/                           # Runtime data (auto-bootstrapped per slot)
│   ├── exports/                       # Transient export staging
│   └── tmp/                           # Logs & lock files
└── tests/                             # 93 unittest modules (463 discovered test methods)
```

---

## Storage & MFDB v1.40 Schema Topology

IntegrityCMS persists all structured data in **BEJSON 105 / MFDB v1.40** multi-file databases with UUIDv4 column-0 `record_uuid` keys, immutable field-level UUID headers (`field_uuid`), O(1) field-map indexing, and enforced foreign-key referential integrity (`restrict`, `null`, `cascade`).

### Runtime Configuration (`config.105a.bejson`)

The root configuration file follows the canonical BEJSON 105a envelope:

```json
{
  "Format": "BEJSON",
  "Format_Version": "105a",
  "Format_Creator": "Elton Boehnen",
  "Records_Type": ["ScriptConfig"],
  "Schema_Version": "1.0.0",
  "Release_Version": 320,
  "Fields": [
    { "name": "cfg_key", "type": "string", "field_uuid": "2a49c0e1-9f32-4a71-8c10-105a00000001" },
    { "name": "cfg_value", "type": "string", "field_uuid": "2a49c0e1-9f32-4a71-8c10-105a00000002" },
    { "name": "cfg_type", "type": "string", "field_uuid": "2a49c0e1-9f32-4a71-8c10-105a00000003" },
    { "name": "cfg_description", "type": "string", "field_uuid": "2a49c0e1-9f32-4a71-8c10-105a00000004" }
  ],
  "Values": [
    ["a1050000-0000-4000-8000-000000000001", "admin_host", "127.0.0.1", "string", "Unified Flask Admin bind host"],
    ["a1050000-0000-4000-8000-000000000002", "admin_port", "5001", "integer", "Unified Flask Admin port"]
  ]
}
```

### Site Master Entities (`site_master/105a.mfdb.bejson` - 17 Entities)

| Entity | Primary Key | Fields | Primary Purpose |
| --- | --- | ---: | --- |
| `SiteConfig` | `sys_key` | 4 | Key-value site identity, theme, `base_url`, `robots_policy`, `theme_pack`, home layout & widget settings |
| `ArchetypeRegistry` | `arch_id` | 5 | Enabled/disabled status, route prefix, and manifest path for each content taxonomy |
| `MediaAsset` | `asset_uuid` | 16 | SHA-256 deduplicated assets with `asset_domain`, `asset_media_type`, `asset_role`, `asset_keep_unused`, associations, and brand defaults |
| `Category` | `cat_uuid` | 8 | Hierarchical taxonomy categories (`cat_parent_uuid_fk`), ordering, and active toggle |
| `AuthorProfile` | `author_uuid` | 5 | Author display name, bio, avatar asset FK, and serialized social/external links |
| `NavLink` | `nav_uuid` | 5 | Navigation links ordered by zone (`header`, `footer`, etc.) |
| `SocialLink` | `social_uuid` | 4 | Ordered external social profile links |
| `AdUnit` | `ad_uuid` | 6 | Banner asset FK, target URL, placement zone, and active toggle |
| `ExternalConfig` | `config_key` | 5 | External service settings using `ENV:<VAR>` pointer references |
| `ProjectShowcase` | `project_uuid` | 12 | Portfolio items with era, tech stack, GitHub/demo URLs, and specification/sub-page metadata JSON |
| `BulletinRecord` | `bulletin_uuid` | 7 | Short-form news bulletins (`<= 280` chars) with slug, title, body, status, and timestamps |
| `PageRecord` | `page_uuid` | 16 | Editorial articles/pages linking category, author, featured asset, OG asset, project, and diagram FKs |
| `DocumentRecord` | `doc_uuid` | 14 | Documentation entries with format, TOC level/order, parent FK, asset/URL reference, and status |
| `SpecificationMetadata` | `spec_uuid` | 6 | Version, relational ID, author, and release version attached to a `DocumentRecord` |
| `ExternalMedia` | `extmedia_uuid` | 10 | Video hub entries with type, HTTPS embed URL, duration, category FK, and thumbnail FK |
| `MediaPlaylist` | `playlist_uuid` | 6 | Ordered playlists storing serialized lists of `ExternalMedia` UUIDs |
| `StandaloneApp` | `app_uuid` | 7 | Uploaded HTML5 app metadata, slug, verified entry HTML file, and featured asset FK |

### Site Registry Entities (`site_registry/105a.mfdb.bejson` - 2 Entities)

| Entity | Fields | Fields List |
| --- | ---: | --- |
| `SiteRegistryConfig` | 3 | `reg_key`, `reg_value`, `reg_updated_at` (`build_mode`, `external_build_root`, `active_site_key`) |
| `SiteSlot` | 8 | `slot_key`, `slot_label`, `slot_mode`, `slot_data_dir`, `slot_build_dir`, `slot_is_initialized`, `slot_created_at`, `slot_last_opened_at` |

### Two-Tier Content Body Storage

Large HTML and Markdown bodies for `PageRecord` and `DocumentRecord` are stored outside the tabular MFDB rows in per-slot content files (`data/content_bodies/<record_uuid>.html`), keeping entity tables compact while preserving atomic read/write round-trips through `EntityCRUDService` and `DocumentService`.

---

## Multi-Site 5+5 Slotted Storage & Recovery

`SiteRegistryService` (`src/services/svc_site_registry.py`) routes all runtime operations across ten fixed slots:

- **Internal Slots (`internal1`..`internal5`)**: Stored under portable relative paths `storage/<slot_key>/{data,build}`.
- **External Slots (`external1`..`external5`)**: Stored under `<EXTERNAL_BUILD_ROOT>/<slot_key>/{data,build}` when external build mode is configured.

```mermaid
flowchart LR
    Boot["create_app() / cms_cli.py"] --> Reg["SiteRegistryService.bootstrap_registry()"]
    Reg --> Check{"Validate active slot & external_build_root"}
    Check -->|Valid & Writable| Active["Return Active Slot CMSPaths"]
    Check -->|Forbidden / Unmounted / OSError| Rec["Fallback to internal1 + Set recovery_notice"]
    Rec --> Banner["Render Recovery Notice on /build-config"]
```

### Concurrency & Recovery Guarantees

- **Operation Lock (`ResilientPIDLock`)**: Serializes builds, slot switches, snapshot restores, e-book builds, and factory resets per slot with self-healing stale lock detection; conflicting concurrent operations return HTTP `409 Conflict`.
- **In-Process State Lock (`CMS_STATE_LOCK`)**: `threading.RLock()` attached to Flask `app.config` protects active slot rebinding (`CMS_PATHS`, `PREVIEW_MANAGER`, `MTV_OUTPUT_ROOT`) across request threads.
- **Database Write Lock (`DB105Gateway.write_lock()`)**: Thread-local re-entrant locking guards multi-step MFDB read-modify-write sequences.
- **Graceful Startup Recovery**: If an external build root is unmounted, read-only, or points to a disallowed system directory at boot, `resolve_startup_paths()` falls back cleanly to `internal1` and surfaces a recovery notice on `/build-config`.

---

## Deterministic 8-Stage Static Build Pipeline

`StaticSiteBuilder.build()` (`src/services/svc_site_builder.py`) compiles the active slot into an isolated staging directory under an exclusive `static_build` operation lock and atomically promotes it on success, delegating assets to `svc_build_assets.py` and secondary feeds to `svc_build_feeds.py`.

```mermaid
flowchart LR
    S1["1. MFDB Deep Verify"] --> S2["2. Asset & Theme Materialization"]
    S2 --> S3["3. Snapshot Load"]
    S3 --> S4["4. Archetype Strategy Renderers"]
    S4 --> S5["5. Portal Index, Bulletins & Feeds"]
    S5 --> S6["6. Unreferenced Asset Pruning"]
    S6 --> S7["7. SEO & Syndication Emitters"]
    S7 --> S8["8. Secret Scrub & Fluff/Token Lint"]
```

| Stage | Behavior |
| --- | --- |
| **Stage 1** | Runs `mfdb_core_deep_verify()` across all 17 `site_master` tables; aborts immediately on any structural or FK error. |
| **Stage 2** | Materializes domain-separated assets (`assets/<domain>/`), favicon ICO, composed `style.css`, `_headers` CSP rules, and `standalone_apps/` (when enabled). |
| **Stage 3** | Loads an immutable in-memory snapshot of site config, enabled archetypes, categories, authors, pages, docs, bulletins, projects, videos, playlists, apps, nav, social, and ad units. |
| **Stage 4** | Invokes strategy renderers (`EditorialRenderer`, `DocumentRenderer`, `PortfolioRenderer`, `VideoHubRenderer`, `AppsRenderer`) with per-build template caching (`BuildContext.load_template()`). |
| **Stage 5** | Emits the master portal index (`index.html`), `/bulletins/` archive & permalinks, paginated category feeds, author profile pages, image gallery/lightbox, and `404.html`. |
| **Stage 6** | Scans emitted HTML for asset references and prunes unreferenced media files unless protected by domain, pin, or `asset_keep_unused` (disable with `--no-prune`). |
| **Stage 7** | Emits `sitemap.xml`, `robots.txt`, `rss.xml`, and `feed.json` respecting disabled taxonomy gates and public `base_url` validation (never advertising loopback URLs). |
| **Stage 8** | Scrubs accidental secret leakage across output assets and runs `scaffold_fluff_linter.audit_template()` plus `find_unreplaced_tokens()` on every emitted HTML file. |

---

## Unified Theme Bundles & BECSS Design System

Themes are packaged as self-contained bundles under `resources/themes/<theme_pack>/`:

```text
resources/themes/default/
├── styles/
│   ├── tokens.css                    # Canonical CSS custom properties (colors, spacing, type scale)
│   ├── framework_core_layout.css     # Responsive grid, 360px mobile portrait breakpoints, .table-scroll
│   ├── components.css                # Theme-pack override layer
│   ├── dark.css                      # Tri-Color Dark palette tokens
│   ├── light.css                     # Tri-Color Light palette tokens
│   └── skeletons/
│       ├── 00_base_chrome.css        # Base shell, topbar, drawer, footer
│       ├── 01_layout_headers.css     # Section headers & breadcrumbs
│       ├── 02_cards_grid.css         # Cards, grids & metadata rows
│       ├── 03_prose_docs_tables.css  # Prose, document TOC, tables
│       ├── 04_media_apps_ads.css     # Gallery, video hub, apps & ads
│       └── 05_home_widgets.css       # Home widget slots, bulletins & slim post bars
└── templates/
    ├── scaffold_*.html               # 14 shared root templates (index, 404, author, bulletin, ebook, etc.)
    └── skeletons/
        ├── apps/{feed,page}.html
        ├── documentation/{feed,page}.html
        ├── editorial/{feed,page}.html
        ├── portfolio/{feed,page}.html
        └── video_hub/{feed,page}.html
```

### Visual & Layout Invariants

- **Tri-Color Palette**: High-contrast monochrome surfaces (`#FFFFFF` / `#000000` / dark canvas ramp `#060606`-`#161618`) paired with a single primary red accent (`#DE2626`).
- **Zero-Curvature Geometry**: Sharp architectural edges (`border-radius: 0`) verified by automated CSS tests.
- **Mobile Portrait Discipline**: All admin data tables use `render_scroll_table()` inside `.table-scroll` wrappers so actions remain reachable on `360x780` viewports without horizontal page overflow.
- **Symlink Confinement**: Theme packs auto-discovered on `/build-config` are validated against symlink escapes before CSS composition or template loading.

---

## Admin Web Interface & Route Matrix

`create_app()` (`src/web/app.py`) exposes **136 routes** (excluding Flask `static`): 7 app-level endpoints, 16 CMS admin blueprints, and 3 bundled `/mtv` scaffold builder blueprints.

| Group | Module | Routes | Primary Responsibilities |
| --- | --- | ---: | --- |
| App Core | `src/web/app.py` | 7 | `/health`, `/ready`, `/login`, `/logout`, `/favicon.ico`, `/admin-assets/admin.css`, `/admin-assets/admin.js` |
| Dashboard | `bp_dashboard.py` | 4 | `/` KPI overview, `/nav`, `/social`, `/ads` CRUD |
| Sites & Build Config | `bp_sites.py` | 10 | `/sites`, `/sites/switch`, `/sites/clone`, `/sites/rename`, `/build-config`, `/build-config/theme-pack`, `/build-config/theme-pack/clone`, `/build-config/taxonomies` |
| Archetypes | `bp_archetypes.py` | 3 | `/blueprints`, `/blueprints/<arch_id>/toggle`, `/blueprints/custom/new` |
| Bulletins | `bp_bulletins.py` | 4 | `/bulletins`, `/bulletins/new`, `/bulletins/edit/<record_uuid>`, `/bulletins/delete/<record_uuid>` |
| Editorial & Authors | `bp_editorial.py` | 17 | `/editorial` CRUD/status/duplicate/preview/delete, `/editorial/api/md2html`, `/editorial/import-html`, `/editorial/authors/*` |
| Editorial Categories | `bp_editorial_categories.py` | 4 | `/editorial/categories`, `/editorial/categories/edit/<record_uuid>`, `toggle`, `delete` |
| Home Page Editor | `bp_home_editor.py` | 2 | `/home-editor`, `/home-editor/save` |
| Widgets | `bp_widgets.py` | 4 | `/widgets`, `/widgets/<widget_key>`, `/widgets/<widget_key>/save`, `/widgets/slots/save` |
| Documentation | `bp_docs.py` | 6 | `/docs-admin`, `new`, `edit/<record_uuid>`, `delete/<record_uuid>`, `batch-import`, `ebook/build` |
| Portfolio | `bp_portfolio.py` | 12 | `/projects` CRUD, GitHub sync/import, sub-pages CRUD, per-project media upload/serve/delete |
| Video Hub | `bp_video_hub.py` | 2 | `/videos`, `/videos/playlists` |
| Image Gallery | `bp_gallery.py` | 10 | `/gallery-admin`, ImgBB upload API, 1-click post/project assignment, bulk link & file-import albums |
| Standalone Apps | `bp_apps.py` | 3 | `/apps-admin`, `/apps-admin/upload`, `/apps-admin/delete/<app_uuid>` |
| Media Library | `bp_media.py` | 13 | `/media`, `list.json`, `upload`, `register-url`, `toggle-keep`, `delete`, `gc`, `replace/<theme_key>`, `asset/<path:fname>`, `thumb/<fname>` |
| Publisher | `bp_publisher.py` | 11 | `/publish`, `build`, `log`, `download-zip`, `theme`, `skeletons`, `preview/{start,stop,open}`, `cloudflare` |
| System | `bp_system.py` | 9 | `/about`, `/system`, `config`, `favicon`, `export/<target>`, `snapshot/{download,restore}`, `reset`, `reset/confirm` |
| MTV Blueprints | `blueprints_bp` (`/mtv`) | 3 | `/mtv/`, `/mtv/archetype/<archetype_id>`, `/mtv/api/instantiate` |
| MTV Custom Builder | `custom_builder_bp` (`/mtv`) | 2 | `/mtv/custom`, `/mtv/api/custom/materialize` |
| MTV Exporter | `exporter_bp` (`/mtv`) | 1 | `/mtv/api/export` |

---

## Headless CLI & Launcher Reference

### Admin Launcher (`cms_run.py`)

```bash
python3 cms_run.py [--host HOST] [--port PORT] [--root DIR] [--debug]
```

| Flag | Default | Description |
| --- | --- | --- |
| `--host` | `127.0.0.1` | Bind interface. Non-loopback hosts require `INTEGRITY_CMS_ADMIN_TOKEN` and forbid `--debug` (exits `2`). |
| `--port` | `5001` | Listening TCP port. |
| `--root` | `$PROJECT_ROOT` | Override project root directory. |
| `--debug` | `false` | Enable Flask debug mode (loopback development only). |

### Headless CLI (`cms_cli.py`)

```bash
python3 cms_cli.py [--root DIR] [--site SLOT_KEY] <subcommand> [options]
```

| Subcommand | Actions / Options | Description |
| --- | --- | --- |
| `build` | `--incremental`, `--no-prune`, `--init` | Run the 8-stage static build on the target slot and print JSON summary. |
| `preview` | `--host 127.0.0.1`, `--port 8000`, `--once` | Serve the slot's `build/` directory locally (`--once` starts and stops for smoke checks). |
| `deploy` | `--project NAME`, `--token-ref ENV:CLOUDFLARE_API_TOKEN`, `--dry-run` | Deploy the slot's `build/` output to Cloudflare Pages. |
| `reset` | `--confirm` | Execute scoped Factory Reset on the target slot (exits `2` without `--confirm`). |
| `lint` | `--builds` | Run `scaffold_fluff_linter` against active theme templates (or slot `build/` with `--builds`). |
| `pages` | `list`, `get`, `create`, `update`, `delete` | Headless CRUD for editorial `PageRecord` entries without Flask. |
| `media` | `list`, `upload`, `delete`, `audit` | Headless CRUD and missing/unregistered file auditing for `MediaAsset`. |
| `docs` | `list`, `get`, `import`, `link`, `update`, `ebook-build`, `delete --confirm` | Headless CRUD, import, linking, e-book build, and confirmed deletion for `DocumentRecord`. |
| `projects` | `list`, `get`, `create`, `update`, `github-sync`, `subpages-list`, `subpages-upsert`, `delete --confirm` | Headless ProjectShowcase management, GitHub sync, and sub-pages. |
| `status` / `build-log` / `export-zip` | `--tail N`, `<output.zip>` | Active slot health & deep-verify status, build log tail, and clean build ZIP export. |
| `config` / `snapshot` / `taxonomies` | `list|get|set`, `export|restore --confirm`, `list|toggle` | Headless SiteConfig management, per-slot MFDB snapshot backup/restore, and taxonomy gates. |
| `sites` / `theme` | `list|clone|switch|rename|build-mode`, `list|clone|use|mode` | Multi-site slot management and theme pack / color mode switching. |
| `categories` / `authors` / `bulletins` | `list`, `create`, `update`, `toggle`, `delete --confirm` | Headless CRUD for editorial categories, author profiles, and bulletins. |
| `videos` / `gallery` / `widgets` / `apps` | `list`, `create`/`upload`, `assign-*`, `settings`, `slots`, `delete --confirm` | Headless Video Hub, Image Gallery, Reusable Widgets, and Standalone Apps management. |
| `nav` / `social` / `ads` | `list`, `add`, `delete --confirm` | Headless site chrome navigation, social links, and ad units management. |

### Exit Codes

| Code | Meaning |
| ---: | --- |
| `0` | Command succeeded with zero errors or lint violations |
| `1` | Build failure, deployment error, CRUD error, or lint violations detected |
| `2` | Safety refusal (missing `--confirm` on `reset`, uninitialized `--site` without `--init`, or non-loopback `cms_run.py` without admin token / with `--debug`) |

---

## Security Hardening Controls

IntegrityCMS implements defense-in-depth protections verified by dedicated security test modules (`test_red_team_remediation.py`, `test_rta_security_hardening.py`, `test_v463_red_team_hardening.py`, `test_v462_red_team_remediation.py`, `test_v468_audit_hardening.py`, `test_v483_redteam_top3_hardening.py`, `test_v489_redteam_integrity_audit.py`, and `test_v500_red_team_remediation.py`):

- **Non-Loopback Auth Gate & Rate Limiting**: `cms_run.py` refuses non-loopback binding without `INTEGRITY_CMS_ADMIN_TOKEN` and refuses `--debug` on non-loopback hosts. Auth failures are throttled per Flask app via a bounded `AuthRateLimiter`.
- **DNS-Rebinding & Host Validation**: Configures `TRUSTED_HOSTS` automatically for the bind host (and local interfaces on wildcard binds); untrusted `Host` headers return HTTP `400`.
- **CSRF & Origin Validation**: All state-changing POST routes enforce per-session CSRF tokens plus `Origin`/`Referer` validation; verified by AST test coverage.
- **Strict CSP & Security Headers**: Admin and generated static sites emit `Content-Security-Policy` (no `unsafe-inline` styles on admin), `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` on admin responses, and `HttpOnly; SameSite=Lax` cookies.
- **Sandboxed Media & Magic-Byte Validation**: Uploaded media files undergo magic-byte inspection (including AVIF ISO-BMFF and strict PDF extension parity), decompression-bomb caps (`Image.MAX_IMAGE_PIXELS`), atomic writes, and sandboxed serving headers.
- **HTML, URL & Template-Token Sanitization**: `dom_security.py` strips disallowed tags/attributes, neutralizes `{{ }}` template tokens, guards against DOM clobbering, blocks `javascript:`/`data:`/`vbscript:` schemes, and enforces `http:`/`https:` allowlists.
- **Archive & Path Confinement**: Standalone app ZIP uploads, batch document imports, and slot snapshot restores enforce streamed decompression ceilings, Zip-Slip/symlink/case-collision rejection, and `validate_external_build_root()` checks before and after symlink resolution.
- **Opaque Error Handling & Secret Redaction**: Unhandled errors correlate via `X-Request-ID` without leaking tracebacks or filesystem paths; `inf_logging.py` rotates logs to `tmp/integrity_cms.log` with `redact_secret()`.

---

## Testing & Verification

Run the complete **93-module** test suite (**463** discovered unittest methods) from the repository root:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

### Key Test Categories

| Category | Representative Modules | What Is Verified |
| --- | --- | --- |
| **AST & Code Quality** | `test_ast_code_quality.py`, `test_phase6_hardening.py`, `test_v497_code_quality_remediation.py` | Zero Flask imports below Tier 5, zero single-letter local variables, zero unused imports, CSRF on all POST forms, `render_scroll_table` on all tables, complexity ceilings |
| **Core Schema & MFDB** | `test_phase1_infra_schema.py`, `test_v320_sf_and_becss.py`, `test_current_state_contract.py` | MFDB v1.40 deep verification, FK enforcement, BEJSON 105SF compatibility, version-ledger parity, current-state release contract |
| **Templates, Themes & Builder** | `test_phase2_templates_themes.py`, `test_phase3_builder_cli.py`, `test_v4_becss_mobile_overhaul.py`, `test_v463_cohesion_design_remediation.py`, `test_v484_cohesion_design_and_breadcrumbs.py` | Theme CSS composition, zero-curvature BECSS compliance, 8-stage static build, asset pruning, SEO feeds, universal breadcrumbs, CLI commands |
| **Content Archetypes & Widgets** | `test_v472_batch_html_import.py`, `test_v473_cli_crud.py`, `test_v474_document_taxonomy.py`, `test_v478_projects_taxonomy.py`, `test_v480_bulletins_widget_only_nav.py`, `test_v481_authors_taxonomy.py`, `test_v482_home_custom_html_article.py`, `test_v485_reusable_widgets_and_post_slot.py` | Editorial batch import, headless CLI CRUD, documents taxonomy & e-book build, projects multi-page hubs, bulletins widget, author profiles, reusable widgets |
| **Security & Hardening** | `test_red_team_remediation.py`, `test_rta_security_hardening.py`, `test_v463_red_team_hardening.py`, `test_v462_red_team_remediation.py`, `test_v468_audit_hardening.py`, `test_v489_redteam_integrity_audit.py`, `test_v500_red_team_remediation.py` | CSRF, CSP, XSS, ZIP bombs, symlink confinement, atomic locks, recovery mode, secret redaction, snapshot backup/restore safety |
| **Browser E2E** | `test_playwright_e2e.py`, `test_ui_tables_taxonomies_browser.py` | Live Chromium verification across Desktop (`1280x800`) and Mobile Portrait (`360x780`), zero console/page errors, zero HTTP >= 400, zero horizontal overflow |

---

## Attribution & License

- **Author**: Elton Boehnen · `boehnenelton2024@gmail.com` · `boehnenelton2024.pages.dev` · `github.com/boehnenelton`
- **License**: **PolyForm Noncommercial License 1.0.0** (`PolyForm-Noncommercial-1.0.0`)
- **Tracker Metadata**: `IntegrityCMS` · Version `538` · Package `PKG211`

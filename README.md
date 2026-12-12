# IntegrityCMS

IntegrityCMS is a multi-site static site generator and local web content management system built on Python 3.10+, Flask, and BEJSON 105 / MFDB v1.40 multi-file databases. It manages up to ten isolated site slots (five internal, five external), compiles five content archetypes through a deterministic eight-stage static build pipeline, and ships with a unified mobile-first admin interface alongside a Flask-free headless CLI.

![Version](https://img.shields.io/badge/version-446-000000?style=flat-square)
![Package](https://img.shields.io/badge/package-PKG111-DE2626?style=flat-square)
![Python](https://img.shields.io/badge/python-3.10%2B-000000?style=flat-square)
![Tests](https://img.shields.io/badge/tests-88%20passing-000000?style=flat-square)
![License](https://img.shields.io/badge/license-PolyForm--Noncommercial--1.0.0-DE2626?style=flat-square)

---

## Table of Contents

- [Prerequisites & Environment Setup](#prerequisites--environment-setup)
- [Installation & Quick Start](#installation--quick-start)
- [Core Features & Content Workflows](#core-features--content-workflows)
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
| Python | `3.10+` | Tested on Python 3.10–3.14; set `PYTHONDONTWRITEBYTECODE=1` to keep trees clean |
| Flask / Werkzeug | `3.x` | Required for `cms_run.py` admin UI; not required by `cms_cli.py` |
| Pillow (`PIL`) | `10.x+` | Used for media upload validation, SHA-256 deduplication, and thumbnail generation |
| Bundled BEJSON 105 Core | Included under `src/lib/` | Self-contained local bundle (BEJSON 105SF, MFDB v1.40, `scaffold_fluff_linter`) |
| Playwright (Optional) | `termux-playwright` or Playwright | Only required to execute the browser E2E test module (`tests/test_playwright_e2e.py`) |
| Wrangler CLI (Optional) | `npx wrangler` | Only required for live Cloudflare Pages deployment (`--dry-run` works offline) |

### Environment Variables

All external secrets are referenced via `ENV:<VAR_NAME>` pointers and resolved at runtime through `SecretVaultResolver` (`src/infra/inf_secrets.py`). No credentials are stored in database tables or configuration files.

```bash
# Required ONLY when binding cms_run.py to a non-loopback host (e.g. 0.0.0.0)
export INTEGRITY_CMS_ADMIN_TOKEN="replace-with-high-entropy-token"

# Optional custom Flask session signing secret (auto-generated per boot if omitted)
export MTV_SCAFFOLD_SECRET_KEY="replace-with-64-hex-chars"

# Required ONLY when deploying to Cloudflare Pages via cms_cli.py deploy or /publish/cloudflare
export CLOUDFLARE_API_TOKEN="replace-with-cloudflare-pages-token"
```

---

## Installation & Quick Start

IntegrityCMS is self-contained and anchors all relative paths to the repository root (`$PROJECT_ROOT`).

### 1. Launch the Unified Admin Interface

```bash
cd "$PROJECT_ROOT"
PYTHONDONTWRITEBYTECODE=1 python3 cms_run.py
```

By default, the admin server binds to `http://127.0.0.1:5001`. On first launch, `SiteRegistryService.bootstrap_registry()` automatically initializes `storage/site_registry/105a.mfdb.bejson`, seeds the fixed 5+5 slot table, bootstraps `storage/internal1/data/site_master/105a.mfdb.bejson`, and verifies referential integrity.

### 2. Run a Static Build & Local Preview from the CLI

```bash
# Run the deterministic 8-stage static build on the active site slot
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py build

# Serve the generated static output at http://127.0.0.1:8000
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py preview --host 127.0.0.1 --port 8000
```

### 3. Target a Specific Site Slot

```bash
# Build internal slot 2 without switching the global active slot
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py --site internal2 build

# Lint the active theme pack templates for structural or placeholder violations
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py lint
```

---

## Core Features & Content Workflows

1. **Five Modular Content Archetypes**:
   - **Editorial** (`bp_editorial.py`, `EditorialRenderer`): Articles, pages, hierarchical categories with cycle detection, author profiles, draft/published lifecycle, duplication, and Markdown-to-HTML conversion.
   - **Documentation** (`bp_docs.py`, `DocumentRenderer`): Hierarchical technical specifications, ordered tables of contents, specification metadata, and consolidated e-book compilation.
   - **Portfolio** (`bp_portfolio.py`, `PortfolioRenderer`): Project showcases with tech stacks, eras, GitHub repository import, and repository metadata synchronization.
   - **Video Hub** (`bp_video_hub.py`, `VideoHubRenderer`): External video catalog with HTTPS embed enforcement and ordered playlists.
   - **Standalone Apps** (`bp_apps.py`, `AppsRenderer`): Self-contained HTML5/JS application ZIP uploads with atomic staging, entry-file verification, and sandboxed output under `standalone_apps/`.
2. **Multi-Site 5+5 Slotted Storage**:
   - Manage five internal slots (`internal1`..`internal5`) under `storage/` and five external slots (`external1`..`external5`) under a validated user-defined external directory.
   - Switch active slots atomically under operation locks, rename slot labels, and run scoped factory resets without affecting other slots or the site registry.
3. **Checkbox-Gated Taxonomy Inclusion**:
   - Enable or disable individual archetypes (`editorial`, `documentation`, `portfolio`, `video_hub`, `apps`) from `/build-config`. Disabled taxonomies are excluded from static builds, home navigation pills, RSS/JSON feeds, and standalone app copying without deleting stored database records.
4. **Unified Theme Bundles**:
   - Stylesheets and HTML templates live together in `resources/themes/<pack_name>/{styles,templates}` with per-taxonomy skeleton subfolders (`skeletons/<taxonomy>/{feed,page}.html`).
5. **Lossless Legacy 104 Migration**:
   - Import legacy BEJSON 104 CMS databases into IntegrityCMS Format 105 / MFDB v1.40 via `cms_cli.py migrate-104 --source <legacy_dir>` or `/system/import-104` (supports `--dry-run`).
6. **Cloudflare Pages Deployment**:
   - Publish compiled static artifacts from the active slot's `build/` directory directly to Cloudflare Pages via `cms_cli.py deploy` or `/publish/cloudflare`.

---

## Six-Tier Layered Architecture

IntegrityCMS enforces a strict six-tier architecture verified by automated AST tests (`tests/test_phase6_hardening.py` and `tests/test_ast_code_quality.py`). No module below Tier 5 may import `flask`, allowing the entire database, rendering, and build stack to run headlessly.

```mermaid
flowchart TD
    T6["Tier 6: Entrypoints (cms_run.py, cms_cli.py, src/web/app.py)"]
    T5["Tier 5: Web Blueprints (src/web/blueprints/bp_*.py)"]
    T4["Tier 4: Application Services (src/services/svc_*.py)"]
    T3["Tier 3: Domain Engines & Schemas (src/domain/dom_*.py)"]
    T2["Tier 2: Infrastructure & Storage Gateways (src/infra/inf_*.py)"]
    T1["Tier 1: Bundled BEJSON 105 / MFDB v1.40 Core (src/lib/)"]

    T6 --> T5
    T6 --> T4
    T5 --> T4
    T4 --> T3
    T4 --> T2
    T3 --> T1
    T2 --> T1
```

### Layer Responsibilities & Import Boundaries

| Tier | Directory / Entrypoints | Responsibilities | Strict Boundary |
| --- | --- | --- | --- |
| **Tier 1** | `src/lib/` | Bundled BEJSON 105SF core, MFDB v1.40 engine, `ResilientPIDLock`, `scaffold_fluff_linter`, e-book & diagram helpers | Zero application imports |
| **Tier 2** | `src/infra/` | `CMSPaths` path confinement, `DB105Gateway` CRUD/verify wrapper, `SecretVaultResolver`, Flask auth/CSRF/CSP shell helpers (`inf_web_shell.py`) | No business/build orchestration |
| **Tier 3** | `src/domain/` | 16-entity `site_master` + 2-entity `site_registry` schemas, security sanitizers, token/theme/card/strategy renderers, SEO generators | Zero Flask imports; pure domain logic |
| **Tier 4** | `src/services/` | Multi-site slot router, 8-stage static builder, entity CRUD, media/app pipelines, GitHub sync, Cloudflare deploy, preview server, 104 migration | Zero Flask imports; lock-guarded I/O |
| **Tier 5** | `src/web/blueprints/` | 11 Flask blueprints exposing 62 admin routes and `/mtv` scaffold builder integration | Delegates all mutations to Tier 4 |
| **Tier 6** | `cms_run.py`, `cms_cli.py`, `src/web/app.py` | Process bootstrap, non-loopback auth gate, app factory, CLI argument parsing and dispatch | Thin composition roots |

---

## Repository Directory Layout

```text
.
├── .gitignore
├── .nomedia
├── README.md                          # Architecture & operator reference
├── bejson_project.json                # Solid integer version & PKG# tracker + changelog
├── cms_cli.py                         # Headless CLI (build, preview, deploy, reset, lint, migrate-104)
├── cms_run.py                         # Unified Flask Admin launcher (default 127.0.0.1:5001)
├── config.105a.bejson                 # Canonical BEJSON 105a runtime configuration table
├── blueprints/                        # Declarative archetype blueprint manifests & starter schemas
│   ├── documentation/
│   ├── editorial/
│   ├── portfolio/
│   └── video_hub/
├── resources/
│   └── themes/
│       └── default/
│           ├── styles/                # framework_core_layout.css, components.css, dark.css, light.css
│           └── templates/             # Root scaffold_*.html + skeletons/<taxonomy>/{feed,page}.html
├── src/
│   ├── domain/                        # Tier 3: dom_schema_105, dom_security, dom_*_renderer, dom_*_engine
│   ├── infra/                         # Tier 2: inf_paths, inf_db_105, inf_secrets, inf_web_shell
│   ├── lib/                           # Tier 1: Bundled libraries_105 (BEJSON 105SF, MFDB v1.40, CMS)
│   ├── services/                      # Tier 4: svc_site_registry, svc_site_builder, svc_entity_crud, ...
│   └── web/
│       ├── app.py                     # Tier 6: Flask app factory & error handlers
│       └── blueprints/                # Tier 5: 11 admin blueprints (bp_*.py)
├── storage/                           # Runtime data (auto-bootstrapped per slot)
│   ├── site_registry/                 # MFDB v1.40 multi-site slot registry
│   ├── internal1/                     # Default active internal slot ({data/, build/})
│   └── internal2..5/                  # Additional internal slots
└── tests/                             # 18 unittest modules (88 total tests)
```

---

## Storage & MFDB v1.40 Schema Topology

IntegrityCMS persists all structured data in **BEJSON 105 / MFDB v1.40** multi-file databases with UUIDv4 column-0 `record_uuid` keys, field-level UUID headers (`field_uuid`), O(1) field-map indexing, and enforced foreign-key referential integrity (`RESTRICT`, `CASCADE`, `SET_NULL`).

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

### Site Master Entities (`site_master/105a.mfdb.bejson` — 16 Entities)

| Entity | Fields | Primary Purpose |
| --- | ---: | --- |
| `SiteConfig` | 4 | Key-value site identity, theme, `base_url`, `og_image_mode`, `robots_policy`, `theme_pack` |
| `ArchetypeRegistry` | 5 | Enabled/disabled status, route prefix, and manifest path for each content taxonomy |
| `MediaAsset` | 10 | SHA-256 deduplicated media metadata, dimensions/aspect ratio, MIME type, brand defaults |
| `Category` | 8 | Hierarchical taxonomy categories (`cat_parent_uuid_fk`), ordering, and active status |
| `AuthorProfile` | 5 | Author display name, bio, avatar asset FK, and serialized social links |
| `NavLink` | 5 | Navigation links ordered by zone (`header`, `footer`, etc.) |
| `SocialLink` | 4 | Ordered external social profile links |
| `AdUnit` | 6 | Banner asset FK, target URL, placement zone, and active toggle |
| `ExternalConfig` | 5 | External service settings using `ENV:<VAR>` pointer references |
| `ProjectShowcase` | 12 | Portfolio items with era, tech stack, GitHub/demo URLs, and specification JSON |
| `PageRecord` | 15 | Editorial articles/pages linking category, author, featured asset, project, and diagram FKs |
| `DocumentRecord` | 10 | Documentation pages with format, TOC level/order, parent document FK, and status |
| `SpecificationMetadata` | 6 | Version, relational ID, author, and release version attached to a `DocumentRecord` |
| `ExternalMedia` | 10 | Video hub entries with type, HTTPS embed URL, duration, category FK, and thumbnail FK |
| `MediaPlaylist` | 6 | Ordered playlists storing serialized lists of `ExternalMedia` UUIDs |
| `StandaloneApp` | 7 | Uploaded HTML5 app metadata, slug, verified entry HTML file, and featured asset FK |

### Site Registry Entities (`site_registry/105a.mfdb.bejson` — 2 Entities)

| Entity | Fields | Fields List |
| --- | ---: | --- |
| `SiteRegistryConfig` | 3 | `reg_key`, `reg_value`, `reg_updated_at` (`build_mode`, `external_build_root`, `active_site_key`) |
| `SiteSlot` | 8 | `slot_key`, `slot_label`, `slot_mode`, `slot_data_dir`, `slot_build_dir`, `slot_is_initialized`, `slot_created_at`, `slot_last_opened_at` |

### Two-Tier Content Body Storage

Large HTML and Markdown bodies for `PageRecord` and `DocumentRecord` are stored outside the tabular MFDB rows in per-slot content files (`data/content_bodies/<record_uuid>.html`), keeping MFDB entity tables compact while preserving atomic read/write round-trips through `EntityCRUDService`.

---

## Multi-Site 5+5 Slotted Storage & Recovery

`SiteRegistryService` (`src/services/svc_site_registry.py`) routes all runtime operations across ten fixed slots:

- **Internal Slots (`internal1`..`internal5`)**: Located under `storage/<slot_key>/{data,build}`.
- **External Slots (`external1`..`external5`)**: Located under `<EXTERNAL_BUILD_ROOT>/<slot_key>/{data,build}` when external build mode is configured.

```mermaid
flowchart LR
    Boot["create_app() / cms_cli.py"] --> Reg["SiteRegistryService.bootstrap_registry()"]
    Reg --> Check{"Validate active slot & external_build_root"}
    Check -->|Valid & Writable| Active["Return Active Slot CMSPaths"]
    Check -->|Forbidden Path / Unmounted / OSError| Rec["Fallback to internal1 + Set recovery_notice"]
    Rec --> Banner["Render Recovery Notice on /build-config"]
```

### Concurrency & Recovery Guarantees

- **Operation Lock (`ResilientPIDLock`)**: Serializes builds, slot switches, and factory resets per slot; concurrent conflicting operations return HTTP `409 Conflict` (`OperationConflictError`).
- **In-Process State Lock (`CMS_STATE_LOCK`)**: `threading.RLock()` attached to Flask `app.config` protects active slot rebinding (`CMS_PATHS`, `PREVIEW_MANAGER`, `MTV_OUTPUT_ROOT`) across request threads.
- **Graceful Startup Recovery**: If an external build root is unmounted, read-only, or points to a disallowed system directory at boot, `bootstrap_registry()` and `resolve_startup_paths()` fall back cleanly to `internal1`, preserve `recovery_notice`, and surface a recovery banner on `/build-config`.

---

## Deterministic 8-Stage Static Build Pipeline

`StaticSiteBuilder.build()` (`src/services/svc_site_builder.py`) compiles the active slot under an exclusive `static_build` operation lock.

```mermaid
flowchart LR
    S1["1. MFDB Deep Verify"] --> S2["2. Asset & Theme Materialization"]
    S2 --> S3["3. Snapshot Load"]
    S3 --> S4["4. Archetype Strategy Renderers"]
    S4 --> S5["5. Portal Index, Categories & Feeds"]
    S5 --> S6["6. Unreferenced Asset Pruning"]
    S6 --> S7["7. SEO & Syndication Emitters"]
    S7 --> S8["8. Fluff & Unreplaced Token Lint"]
```

| Stage | Method | Behavior |
| --- | --- | --- |
| **Stage 1** | `_stage1_verify` | Runs `mfdb_core_deep_verify()` across all 16 `site_master` tables; aborts build immediately if any structural or FK error is detected. |
| **Stage 2** | `_stage2_materialize_assets` | Cleans `build/` (unless `--incremental`), copies uploaded assets and brand defaults into `build/assets/`, compiles `style.css` via `dom_theme_engine.py`, and copies `standalone_apps/` when enabled. |
| **Stage 3** | `_stage3_load_snapshot` | Loads an immutable in-memory snapshot of site config, enabled archetypes, categories, authors, pages, docs, projects, videos, playlists, apps, nav, social, and ad units. |
| **Stage 4** | `_stage4_render_archetypes` | Invokes strategy renderers (`EditorialRenderer`, `DocumentRenderer`, `PortfolioRenderer`, `VideoHubRenderer`, `AppsRenderer`) with per-build template caching (`BuildContext.load_template()`). |
| **Stage 5** | `_stage5_render_portal_and_feeds` | Emits the master portal index (`index.html`), paginated category feeds (12 items/page), author profiles, and `404.html`. |
| **Stage 6** | `_stage6_prune_assets` | Scans emitted HTML for `assets/<filename>` references and deletes unreferenced media files from `build/assets/` (disable with `--no-prune`). |
| **Stage 7** | `_stage7_emit_seo` | Generates `sitemap.xml`, `robots.txt`, `rss.xml`, and `feed.json` respecting disabled taxonomy gates. |
| **Stage 8** | `_stage8_lint_outputs` | Runs `scaffold_fluff_linter.audit_template()` and `find_unreplaced_tokens()` on every emitted HTML file; returns `"ok": false` on any violation. |

---

## Unified Theme Bundles & BECSS Design System

Themes are packaged as self-contained bundles under `resources/themes/<theme_pack>/`:

```text
resources/themes/default/
├── styles/
│   ├── framework_core_layout.css     # Responsive grid, 360px mobile portrait breakpoints, .table-scroll
│   ├── components.css                # Cards, forms, compact buttons, hamburger drawer, badges
│   ├── dark.css                      # Tri-Color Dark palette tokens
│   └── light.css                     # Tri-Color Light palette tokens
└── templates/
    ├── scaffold_*.html               # 14 shared root templates (index, 404, author, ebook, lightbox, etc.)
    └── skeletons/
        ├── editorial/{feed,page}.html
        ├── documentation/{feed,page}.html
        ├── portfolio/{feed,page}.html
        ├── video_hub/{feed,page}.html
        └── apps/{feed,page}.html
```

### Visual & Layout Invariants

- **Tri-Color Palette**: High-contrast monochrome surfaces (`#FFFFFF` / `#000000` / dark canvas `#0C0C10`) paired with a single primary red accent (`#DE2626`).
- **Zero-Curvature Geometry**: Sharp architectural edges (`border-radius: 0`) verified by `tests/test_v4_becss_mobile_overhaul.py`.
- **Mobile Portrait Discipline**: All admin data tables are rendered via `render_scroll_table()` inside `.table-scroll` wrappers with left-aligned row action columns so primary actions remain reachable on `360x780` viewports without horizontal page overflow.
- **Symlink Confinement**: Custom theme packs auto-discovered on `/build-config` are validated against symlink escapes before CSS composition or template loading.

---

## Admin Web Interface & Route Matrix

`create_app()` (`src/web/app.py`) mounts 11 admin blueprints (62 routes) plus the bundled MTV scaffold builder under `/mtv` so root `/` is never shadowed.

| Blueprint | Module | Routes | Primary Responsibilities |
| --- | --- | ---: | --- |
| Dashboard | `bp_dashboard.py` | 4 | `/` KPI overview, `/nav`, `/social`, `/ads` CRUD |
| Sites & Build Config | `bp_sites.py` | 6 | `/sites`, `/sites/switch`, `/sites/rename`, `/build-config`, `/build-config/theme-pack`, `/build-config/taxonomies` |
| Archetypes | `bp_archetypes.py` | 3 | `/blueprints`, `/blueprints/<arch_id>/toggle`, `/blueprints/custom/new` |
| Editorial | `bp_editorial.py` | 13 | `/editorial` filters/CRUD/status/duplicate/preview/delete, `/editorial/api/md2html`, `/editorial/categories/*`, `/editorial/authors` |
| Documentation | `bp_docs.py` | 4 | `/docs-admin`, `/docs-admin/new`, `/docs-admin/edit/<record_uuid>`, `/docs-admin/ebook/build` |
| Portfolio | `bp_portfolio.py` | 5 | `/projects`, `/projects/new`, `/projects/edit/<record_uuid>`, `/projects/github/sync`, `/projects/github/import` |
| Video Hub | `bp_video_hub.py` | 2 | `/videos`, `/videos/playlists` |
| Standalone Apps | `bp_apps.py` | 3 | `/apps-admin`, `/apps-admin/upload`, `/apps-admin/delete/<app_uuid>` |
| Media Library | `bp_media.py` | 7 | `/media`, `/media/list.json`, `/media/upload`, `/media/delete/<asset_uuid>`, `/media/replace/<theme_key>`, `/media/asset/<fname>`, `/media/thumb/<fname>` |
| Publisher | `bp_publisher.py` | 9 | `/publish`, `/publish/build`, `/publish/log`, `/publish/theme`, `/publish/skeletons`, `/publish/preview/{start,stop,open}`, `/publish/cloudflare` |
| System | `bp_system.py` | 6 | `/system`, `/system/config`, `/system/import-104`, `/system/export/<target>`, `/system/reset`, `/system/reset/confirm` |

---

## Headless CLI & Launcher Reference

### Admin Launcher (`cms_run.py`)

```bash
python3 cms_run.py [--host HOST] [--port PORT] [--root DIR] [--debug]
```

| Flag | Default | Description |
| --- | --- | --- |
| `--host` | `127.0.0.1` | Bind interface. Non-loopback hosts require `INTEGRITY_CMS_ADMIN_TOKEN` (exits `2` if missing). |
| `--port` | `5001` | Listening TCP port. |
| `--root` | `$PROJECT_ROOT` | Override project root directory. |
| `--debug` | `false` | Enable Flask debug mode (local development only). |

### Headless CLI (`cms_cli.py`)

```bash
python3 cms_cli.py [--root DIR] [--site SLOT_KEY] <subcommand> [options]
```

| Subcommand | Options | Description |
| --- | --- | --- |
| `build` | `--incremental`, `--no-prune`, `--init` | Run the 8-stage static build on the target slot and print JSON summary. |
| `preview` | `--host 127.0.0.1`, `--port 8000`, `--once` | Serve the slot's `build/` directory locally (`--once` starts and stops for smoke checks). |
| `deploy` | `--project NAME`, `--token-ref ENV:CLOUDFLARE_API_TOKEN`, `--dry-run` | Deploy the slot's `build/` output to Cloudflare Pages. |
| `reset` | `--confirm` | Execute scoped Factory Reset on the target slot (exits `2` without `--confirm`). |
| `lint` | `--builds` | Run `scaffold_fluff_linter` against active theme templates (or slot `build/` with `--builds`). |
| `migrate-104` | `--source PATH`, `--dry-run` | Losslessly migrate a legacy BEJSON 104 CMS directory into Format 105 / MFDB v1.40. |

### Exit Codes

| Code | Meaning |
| ---: | --- |
| `0` | Command succeeded with zero errors or lint violations |
| `1` | Build failure, deployment error, migration error, or lint violations detected |
| `2` | Safety refusal (missing `--confirm` on `reset`, or non-loopback `cms_run.py` without admin token) |

---

## Security Hardening Controls

IntegrityCMS implements defense-in-depth protections verified by `tests/test_red_team_remediation.py` and `tests/test_rta_security_hardening.py`:

- **Non-Loopback Auth Gate**: `cms_run.py` refuses non-loopback host binding unless `INTEGRITY_CMS_ADMIN_TOKEN` (or legacy `BEJSON_CMS_ADMIN_TOKEN`) is configured.
- **CSRF & Origin Validation**: All state-changing POST routes enforce per-session CSRF tokens plus `Origin`/`Referer` scheme and host checks; verified by AST test `test_all_blueprint_post_forms_include_csrf_input`.
- **Hardened HTTP Headers**: Sets `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store`, and `HttpOnly; SameSite=Lax` session cookies.
- **Sandboxed Media Serving**: Uploaded media files are restricted to a verified image allowlist (magic-byte checked via Pillow, rejecting SVG/HTML/polyglots) and served with `Content-Security-Policy: default-src 'none'; sandbox`.
- **HTML & URL Sanitization**: `dom_security.py` strips disallowed tags/attributes via `HTMLParser`, blocks `javascript:`/`data:`/`vbscript:` URL schemes, and requires `https://` for video embeds.
- **ZIP Bomb & Symlink Guards**: Standalone HTML5 app uploads enforce a 50 MiB upload ceiling, reject path traversal and symlinks inside archives, validate entry HTML files, and stage atomically so existing apps are preserved on failure.
- **External Build Root Confinement**: `validate_external_build_root()` rejects relative paths, sensitive user directories (`.ssh`, `.gnupg`, `.aws`, `.kube`, `.docker`, `.config`), CMS-internal paths, and POSIX/Android system subtrees (`/apex`, `/bin`, `/boot`, `/dev`, `/etc`, `/lib`, `/lib64`, `/odm`, `/proc`, `/root`, `/run`, `/sbin`, `/sys`, `/system`, `/usr`, `/var`, `/vendor`) both before and after symlink resolution.

---

## Testing & Verification

Run the complete 18-module test suite (88 tests) from the repository root:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

### Test Coverage Breakdown

| Category | Modules | What Is Verified |
| --- | --- | --- |
| **AST & Code Quality** | `test_ast_code_quality.py`, `test_phase6_hardening.py` | Zero Flask imports below Tier 5, zero single-letter local variables, zero unused imports, zero silent broad `except` swallows, CSRF input on all POST forms, `render_scroll_table` on all tables, complexity ceilings |
| **Core Schema & MFDB** | `test_phase1_infra_schema.py`, `test_v320_sf_and_becss.py` | MFDB v1.40 deep verification, FK `RESTRICT`/`CASCADE`/`SET_NULL`, BEJSON 105SF migration, 2-tier content bodies, secret vault pointer resolution |
| **Templates, Themes & Builder** | `test_phase2_templates_themes.py`, `test_phase3_builder_cli.py`, `test_v4_becss_mobile_overhaul.py`, `test_ui_tables_taxonomies_browser.py` | Dual-theme CSS composition, zero-curvature BECSS compliance, 8-stage static build, asset pruning, SEO feeds, theme pack redirection, taxonomy checkbox gates, headless CLI commands |
| **Admin UI & Multi-Site** | `test_phase4_admin_app.py`, `test_phase5_archetypes_migrate.py`, `test_step1_integritycms_admin_ui.py`, `test_step2_multisite_registry.py`, `test_v4_advanced_page_category_mgmt.py`, `test_v445_coverage_remediation.py` | Full blueprint route matrix, 5+5 slot isolation, scoped factory resets, GitHub import/sync, standalone app uploads, lossless 104->105 migration, Cloudflare deployment branches |
| **Security Hardening** | `test_red_team_remediation.py`, `test_rta_security_hardening.py`, `test_v444_hardening_optimization.py` | RTA-01..RTA-14 & F01..F13 regressions: CSRF, CSP, XSS, ZIP bombs, symlink confinement, atomic locks, recovery mode, port bounds, template caching |
| **Browser E2E** | `test_playwright_e2e.py` | Live Chromium verification across Desktop (`1280x800`) and Mobile Portrait (`360x780`), zero console/page errors, zero HTTP >= 400, zero horizontal overflow, interactive build-to-preview flow |

---

## Attribution & License

- **Author**: Elton Boehnen · `boehnenelton2024@gmail.com` · `boehnenelton2024.pages.dev` · `github.com/boehnenelton`
- **License**: **PolyForm Noncommercial License 1.0.0** (`PolyForm-Noncommercial-1.0.0`)
- **Tracker Metadata**: `IntegrityCMS` · Version `446` · Package `PKG111`

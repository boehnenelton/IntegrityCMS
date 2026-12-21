# IntegrityCMS - Hierarchical Feature Inventory (`v4.4.6` / `PKG110`)
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`

## 1. Core Architecture & Storage Engine
- **1.1 Six-Tier Layered Architecture**
  - Tier 1 (`src/lib/`): Bundled `libraries_105` (BEJSON 105SF, MFDB v1.40, `ResilientPIDLock`, `scaffold_fluff_linter`, E-Book builder, MTV CMS scaffolds)
  - Tier 2 (`src/infra/`): Path confinement (`CMSPaths`), `DB105Gateway`, `SecretVaultResolver` (`ENV:<VAR>` pointers), and Flask admin shell/auth/CSRF helpers (`inf_web_shell.py`)
  - Tier 3 (`src/domain/`): Pure domain schemas, security sanitizers, token/theme/card/strategy renderers, and SEO/syndication emitters (zero Flask imports)
  - Tier 4 (`src/services/`): Lock-guarded application services (multi-site registry, 8-stage static builder, CRUD, media, apps, GitHub, Cloudflare, preview server, 104 migration; zero Flask imports)
  - Tier 5 (`src/web/blueprints/`): 11 Flask admin blueprints (62 routes) + `/mtv` scaffold builder mount
  - Tier 6 (`cms_run.py`, `cms_cli.py`, `src/web/app.py`): Process launchers, non-loopback auth gate, app factory, and headless CLI
- **1.2 BEJSON 105 / MFDB v1.40 Persistence**
  - Canonical `config.105a.bejson` runtime configuration
  - 16-entity `site_master/105a.mfdb.bejson` database with deterministic RFC 4122 v4 `field_uuid` headers and column-0 `record_uuid` keys
  - Referential integrity enforcement (`RESTRICT`, `CASCADE`, `SET_NULL`) and `mfdb_core_deep_verify()` pre-build gates
  - Two-tier content body storage (`data/content_bodies/<record_uuid>.html`) keeping MFDB tables compact
- **1.3 Multi-Site 5+5 Slotted Storage & Recovery (`bp_sites.py`, `svc_site_registry.py`)**
  - 2-entity `storage/site_registry/105a.mfdb.bejson` (`SiteRegistryConfig`, `SiteSlot`)
  - 5 internal slots (`internal1`..`internal5`) under `storage/<slot>/{data,build}`
  - 5 external slots (`external1`..`external5`) under a validated user-configured external build root
  - Atomic slot switching, slot label renaming, and scoped per-slot factory resets
  - Graceful startup recovery fallback to `internal1` with persistent recovery banner on `/build-config` if an external root is unmounted, read-only, or forbidden
  - Cross-process `ResilientPIDLock` (HTTP `409 Conflict` on contention) and in-process `CMS_STATE_LOCK` (`threading.RLock`)

## 2. Content Archetypes & Authoring Workflows
- **2.1 Editorial (`bp_editorial.py`, `EditorialRenderer`)**
  - Article and page CRUD (`PageRecord`) with `draft`, `review`, `published`, and `archived` lifecycle states
  - Status count filter tabs, multi-field search/filter (`q`, `category`, `type`, `status`), quick status toggle, draft duplication, and instant preview
  - Live Markdown-to-HTML conversion API (`/editorial/api/md2html`)
  - Hierarchical `Category` management with parent nesting, ancestor cycle detection, `cat_order` sorting, active/hidden toggle, and FK-safe deletion
  - `AuthorProfile` management with bio, avatar asset FK, and serialized social links
- **2.2 Documentation (`bp_docs.py`, `DocumentRenderer`)**
  - Structured technical documents (`DocumentRecord`) with parent nesting, TOC level, and `doc_toc_order` sorting
  - Attached `SpecificationMetadata` (version, relational ID, author, release version)
  - Consolidated e-book compilation (`/docs-admin/ebook/build`) via `Lib_PY/EBook`
- **2.3 Portfolio (`bp_portfolio.py`, `PortfolioRenderer`)**
  - Project showcase CRUD (`ProjectShowcase`) with era, tech stack, GitHub/demo URLs, and specification JSON
  - GitHub repository import (`/projects/github/import`) and repository metadata sync (`/projects/github/sync`) via `svc_github.py`
- **2.4 Video Hub (`bp_video_hub.py`, `VideoHubRenderer`)**
  - External video catalog (`ExternalMedia`) with strict HTTPS embed URL enforcement, duration, category FK, and thumbnail FK
  - Ordered video playlists (`MediaPlaylist`) storing serialized `ExternalMedia` UUID lists
- **2.5 Standalone Apps (`bp_apps.py`, `AppsRenderer`, `svc_apps.py`)**
  - Self-contained HTML5/JS ZIP bundle uploads (`StandaloneApp`) with atomic staging and entry-file verification
  - Sandboxed static emission under `build/standalone_apps/`
- **2.6 Blueprint & Taxonomy Controls (`bp_archetypes.py`, `bp_sites.py`)**
  - Declarative archetype registry (`ArchetypeRegistry`) with blueprint listing, toggling, and custom blueprint creation (`/blueprints/*`)
  - Checkbox-gated taxonomy build inclusion on `/build-config` (excludes disabled taxonomies from static output, home pills, RSS/JSON feeds, and standalone app copying without deleting stored data)

## 3. Site Chrome, Media & Asset Pipeline
- **3.1 Navigation, Social & Ad Units (`bp_dashboard.py`)**
  - Dashboard KPI overview (`/`)
  - Ordered `NavLink` management by zone (`header`, `footer`)
  - Ordered `SocialLink` management
  - `AdUnit` management with banner asset FK, target URL, zone placement, and active toggle
- **3.2 Media Library (`bp_media.py`, `svc_media.py`)**
  - Pillow magic-byte verified image uploads (rejects SVG, HTML, and polyglots)
  - SHA-256 content deduplication and automatic `_thumbs/` thumbnail generation
  - JSON media picker endpoint (`/media/list.json`)
  - Light/Dark brand backdrop replacement (`/media/replace/<theme_key>`)
  - Sandboxed asset and thumbnail serving (`/media/asset/<fname>`, `/media/thumb/<fname>`)

## 4. Static Build Pipeline, Themes & Publishing
- **4.1 Deterministic 8-Stage Static Build Pipeline (`svc_site_builder.py`)**
  - Stage 1: `mfdb_core_deep_verify()` structural and FK verification gate
  - Stage 2: Asset/brand materialization, `style.css` compilation, and gated `standalone_apps/` copy (`--incremental` supported)
  - Stage 3: Immutable read-only in-memory site snapshot load
  - Stage 4: Archetype strategy rendering with per-build in-memory template caching (`BuildContext.load_template()`)
  - Stage 5: Master portal index (`index.html`), paginated category feeds (12 items/page), author profiles, and `404.html`
  - Stage 6: Automatic pruning of unreferenced media from `build/assets/` (`--no-prune` supported)
  - Stage 7: SEO and syndication emitters (`sitemap.xml`, `robots.txt`, `feed.xml` / RSS 2.0, `feed.json` / JSON Feed 1.1)
  - Stage 8: Output gate running `scaffold_fluff_linter` and unreplaced `{{ TOKEN }}` checks across all emitted HTML
- **4.2 Unified Theme Bundles & BECSS Design System (`dom_theme_engine.py`, `dom_token_engine.py`, `dom_card_renderer.py`)**
  - Self-contained theme packs under `resources/themes/<theme_pack>/{styles,templates}` with auto-discovery and selection on `/build-config`
  - 14 active root `scaffold_*.html` templates + 10 per-taxonomy skeletons (`skeletons/{editorial,documentation,portfolio,video_hub,apps}/{feed,page}.html`)
  - Dual Tri-Color Light/Dark palette (`dark.css`, `light.css`) with zero-curvature (`border-radius: 0`) BECSS layout (`framework_core_layout.css`, `components.css`)
  - Runtime Light/Dark switcher (`becss-site.js`) with `localStorage` persistence and live backdrop image swap
  - Mobile-first admin shell: single-row logo topbar, slide-over hamburger drawer, collapsible desktop sidebar, `.table-scroll` tables via `render_scroll_table()`, left-aligned row actions, and compact row/file controls
- **4.3 Preview & Publishing (`bp_publisher.py`, `svc_preview_server.py`, `svc_cloudflare.py`)**
  - One-click static build trigger, live build log viewer, theme toggle, and skeleton inspection (`/publish/*`)
  - Thread-safe local HTTP preview server (`start`/`stop`) with strict `0-65535` port validation
  - One-click Open Browser launcher (`am start` Chrome on Android/Termux with desktop `webbrowser` fallback)
  - Cloudflare Pages deployment (`/publish/cloudflare` and `cms_cli.py deploy`, supporting `--dry-run` and `ENV:CLOUDFLARE_API_TOKEN`)

## 5. Headless CLI, Migration & System Administration
- **5.1 Unified Admin Launcher (`cms_run.py`)**
  - Configurable `--host`, `--port`, `--root`, and `--debug` flags
  - Mandatory `INTEGRITY_CMS_ADMIN_TOKEN` (or legacy `BEJSON_CMS_ADMIN_TOKEN`) enforcement for non-loopback binds (exit code `2` if missing)
- **5.2 Headless CLI (`cms_cli.py`)**
  - Global `--root` and `--site <slot_key>` targeting
  - Subcommands: `build` (`--incremental`, `--no-prune`), `preview` (`--host`, `--port`, `--once`), `deploy` (`--project`, `--token-ref`, `--dry-run`), `reset` (`--confirm`), `lint` (`--builds`), `migrate-104` (`--source`, `--dry-run`)
- **5.3 System Administration & Legacy Migration (`bp_system.py`, `svc_lifecycle.py`, `svc_migrate_104.py`)**
  - Allowlisted site configuration updates (`ALLOWED_SITE_CONFIG_KEYS`)
  - Lossless BEJSON 104 -> Format 105 / MFDB v1.40 importer (`/system/import-104`, confined to `storage/imports/`)
  - Allowlisted ZIP exports for `db` and `assets` (`/system/export/<target>`) with 5-file retention pruning
  - Lock-protected, confirmation-gated Factory Reset (`/system/reset`, `/system/reset/confirm`)

## 6. Security Hardening & Quality Verification
- **6.1 Security Controls (`dom_security.py`, `inf_web_shell.py`)**
  - Non-loopback token auth (`hmac.compare_digest`), per-session synchronizer CSRF tokens, and `Origin`/`Referer` validation
  - Hardened HTTP headers (`Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store`, `HttpOnly; SameSite=Lax` cookies)
  - Parser-based HTML sanitization, URL/embed scheme filtering, and template allowlisting (`ALLOWED_TEMPLATES`)
  - Symlink confinement on theme packs, CSS composition, external build roots (blocking POSIX/Android system trees and sensitive user dirs before and after resolution), and ZIP bomb/traversal guards (500 files / 50 MiB)
- **6.2 Automated Verification Suite (`tests/` - 18 Modules, 88 Tests)**
  - AST static gates: zero Flask imports below Tier 5, zero single-letter locals, zero unused imports, zero silent broad `except` swallows, CSRF on every POST form, `render_scroll_table()` on every blueprint table, complexity/nesting ceilings
  - End-to-end unit/integration tests across MFDB schema, templates/themes, 8-stage builder, headless CLI, all 11 admin blueprints, multi-site slots, security regressions (`F01`-`F14`, `RTA-01`-`RTA-16`), and optional Playwright desktop/mobile E2E (`test_playwright_e2e.py`)

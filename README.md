# IntegrityCMS

**Offline-first, zero-SQL, daemonless static site generator and headless CMS backed by BEJSON 105 / MFDB v1.40.**

[![Repository: IntegrityCMS](https://img.shields.io/badge/Repo-IntegrityCMS-black.svg)](https://github.com/boehnenelton/IntegrityCMS)
[![Version: V541 (PKG214)](https://img.shields.io/badge/Version-V541%20PKG214-de2626.svg)](bejson_project.json)
[![Core: BEJSON 105 (R350)](https://img.shields.io/badge/BEJSON__105-Release__350-black.svg)](https://github.com/boehnenelton/BEJSON_105)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm__Noncommercial__1.0.0-black.svg)](LICENSE)

### Plain-Language Summary

`IntegrityCMS` (`V541` / `PKG214`, hosted at [github.com/boehnenelton/IntegrityCMS](https://github.com/boehnenelton/IntegrityCMS)) is a self-contained static publishing platform and headless CMS that runs entirely on local files with no database server, no background daemon, and no runtime backend required in production. You author articles, technical documentation, project showcases, bulletins, galleries, video hubs, and standalone HTML5 apps through either a local Flask admin UI (`cms_run.py`) or a scriptable headless CLI (`cms_cli.py`). All content is stored in validated, Git-diffable **BEJSON 105 / MFDB v1.40** flat files, compiled through a deterministic **8-stage static build pipeline**, audited for broken links and leaked secrets, and deployed directly to static edge hosts such as Cloudflare Pages.

---

## Table of Contents

- [1. Offline, Serverless, Daemonless Publishing (Call to Action)](#1-offline-serverless-daemonless-publishing-call-to-action)
- [2. Prerequisites, Installation, and Quick Start](#2-prerequisites-installation-and-quick-start)
- [3. Core Features, 5 Archetypes, and Content Workflows](#3-core-features-5-archetypes-and-content-workflows)
- [4. Multi-Site 5+5 Slotted Storage and Snapshot Recovery](#4-multi-site-55-slotted-storage-and-snapshot-recovery)
- [5. Headless CLI Reference (`cms_cli.py` and `cms_run.py`)](#5-headless-cli-reference-cms_clipy-and-cms_runpy)
- [6. Six-Tier Layered Architecture and Repository Layout](#6-six-tier-layered-architecture-and-repository-layout)
- [7. Storage and MFDB v1.40 Schema Topology](#7-storage-and-mfdb-v140-schema-topology)
- [8. Deterministic 8-Stage Static Build Pipeline](#8-deterministic-8-stage-static-build-pipeline)
- [9. BECSS Design System, Visual Interface Tour, and Admin Web UI](#9-becss-design-system-visual-interface-tour-and-admin-web-ui)
- [10. Security Hardening, Testing, and Honest Pitfalls](#10-security-hardening-testing-and-honest-pitfalls)
- [11. Verifiable Ecosystem Repositories, Support, License, and Changelog](#11-verifiable-ecosystem-repositories-support-license-and-changelog)

> **Documentation Classification (`POL_WGLB_1A`):** Sections 1 through 5 serve as **USER_DOCUMENTATION** (offline/serverless value proposition, setup, workflows, multi-site slots, and CLI operations). Sections 6 through 10 serve as the **DEVELOPER_MANUAL** (6-tier boundaries, MFDB v1.40 schema topology, 8-stage static builder, BECSS theme system, and security/testing). This file acts as the **PROJECT_HUB** index.

---

## 1. Offline, Serverless, Daemonless Publishing (Call to Action)

Most content management systems force you to choose between heavy server infrastructure and bare-bones Markdown folders. Dynamic CMS platforms require a live database daemon, a continuously patched application server, and recurring hosting bills just to serve read-only pages. Conversely, raw static site generators drop you into hand-edited frontmatter files with no relational integrity, no media deduplication, and no structured admin interface.

`IntegrityCMS` eliminates that trade-off with an **offline-first, serverless, daemonless architecture** built on [BEJSON_105](https://github.com/boehnenelton/BEJSON_105):

### Why Offline, Serverless, and Daemonless Wins

- **100% Offline-First Authoring and Builds:** Every workflow (creating posts, managing taxonomies, uploading media, validating links, running the 8-stage build, and previewing the rendered site) works with zero internet connectivity on Linux, macOS, Windows, or Android/Termux. Network access is only needed when you choose to sync GitHub repo stats or deploy to Cloudflare Pages.
- **Zero Database Daemons or Background Services:** There is no MySQL, PostgreSQL, MongoDB, or Redis process to install, tune, or secure. `IntegrityCMS` stores 17 relational `site_master` tables and 2 `site_registry` tables directly on disk as validated **BEJSON 105 / MFDB v1.40** flat files with enforced foreign keys and crash-safe POSIX atomic writes.
- **Zero Production Server Attack Surface:** Your published site is pure static HTML, CSS, JavaScript, RSS/JSON feeds, and CSP `_headers`. There is no live PHP, Node.js, or Python runtime exposed to the public internet, no admin login endpoint on your public host, and zero SQL injection surface.
- **Zero-Cost Static Edge Hosting:** Drop the deterministic `storage/<slot>/build/` output onto Cloudflare Pages, GitHub Pages, Netlify, or any static file server for zero database or compute hosting fees.
- **Full Admin UI Plus Scriptable Headless CLI:** Unlike raw SSGs, you get both a local browser-based Admin Dashboard (`cms_run.py`) and a 66-command headless CLI (`cms_cli.py`) designed for shell automation and AI agents.

### IntegrityCMS vs. Other CMS Platforms

| Capability | IntegrityCMS (`V541`) | Dynamic CMS (WordPress / Drupal) | Headless DB CMS (Strapi / Ghost) | Raw Markdown SSGs (Hugo / Jekyll) |
| --- | --- | --- | --- | --- |
| **Database Daemon Required** | No (flat-file MFDB v1.40) | Yes (MySQL / MariaDB / Postgres) | Yes (SQL / SQLite server process) | No (flat files) |
| **100% Offline Authoring & Build** | Yes (including Android/Termux) | Requires local LAMP/Docker stack | Requires local Node + DB stack | Yes |
| **Relational Foreign Keys & Integrity** | Yes (17-table MFDB v1.40 + `deep_verify`) | Yes (SQL engine) | Yes (SQL / ORM) | No (unvalidated frontmatter) |
| **Built-In Admin UI + Headless CLI** | Yes (`cms_run.py` + `cms_cli.py`) | Admin UI (CLI via plugins) | Admin UI + REST/GraphQL API | CLI only (no built-in admin UI) |
| **Production Runtime Attack Surface** | Zero (static HTML/CSS/JS only) | High (PHP runtime + plugins + DB) | Moderate (Node runtime + API) | Zero (static files) |
| **Git-Diffable Structured State** | Yes (plain-text `.bejson` tables) | No (opaque SQL dumps) | No (opaque DB state) | Yes (Markdown files) |
| **Built-In Link, Secret & Fluff Audit** | Yes (Stage 8 + `check-links`) | External plugins required | External tooling required | External tooling required |
| **Native Termux/ARM64 Edge Deploy** | Yes (Cloudflare Pages REST v4) | Manual server/FTP deploy | Docker/VPS or cloud hosting | External `wrangler`/CI needed |

### Call to Action: Build Your First Zero-SQL Site in 60 Seconds

1. **Clone and inspect health:**
   ```bash
   git clone https://github.com/boehnenelton/IntegrityCMS.git
   cd IntegrityCMS
   pip install -r requirements.txt
   PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py status
   ```
2. **Run a deterministic 8-stage static build and verify zero broken links:**
   ```bash
   PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py build
   PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py check-links
   ```
3. **Preview locally or launch the offline Admin Dashboard:**
   ```bash
   PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py preview --port 8000
   PYTHONDONTWRITEBYTECODE=1 python3 cms_run.py
   ```
4. **Deploy directly to Cloudflare Pages (including on Android/Termux ARM64):**
   ```bash
   PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py deploy --project <your-pages-project>
   ```

### Operational Cost and Reliability Comparison

| Operational Factor | IntegrityCMS (`V541`) | Typical Dynamic CMS Hosting |
| --- | --- | --- |
| **Monthly Database & Compute Cost** | `$0` on static edge hosts (Cloudflare Pages, GitHub Pages, Netlify) | `$10-$50+/mo` for managed DB + application container |
| **Backup and Disaster Recovery** | Single off-repo ZIP via `cms_cli.py snapshot export` or `git push` | Scheduled SQL dumps + media volume sync + secret rotation |
| **Cold Start / Server Downtime** | None (pre-rendered static HTML served from edge CDN) | Subject to DB restarts, PHP/Node OOMs, and plugin crashes |
| **Mobile / Air-Gapped Editing** | Full local editing, builds, and link audits on Termux/laptop offline | Blocked without remote admin network access |
| **Auditability** | Every table row, build log, and link check is plain text and inspectable | Opaque binary DB tables and server-side plugin state |

### Typical Offline-to-Edge Publishing Loop

1. **Draft offline** using either the local Admin Dashboard (`cms_run.py`) or headless CLI (`cms_cli.py pages`, `projects`, `docs`, `bulletins`).
2. **Build deterministically** (`cms_cli.py build`) to validate all 17 MFDB tables, render pages, prune unused assets, and scrub secrets.
3. **Verify locally** (`cms_cli.py check-links` + `cms_cli.py preview`) confirming `0` broken links and clean mobile/desktop rendering.
4. **Snapshot and publish** (`cms_cli.py snapshot export` + `cms_cli.py deploy --project <name>`) when ready to push live.

---

## 2. Prerequisites, Installation, and Quick Start

### Requirements

- **Python 3.10+** (verified on Linux and Android Termux ARM64).
- **Minimal Python dependencies:** Installed via `pip install -r requirements.txt` (Flask for the local admin UI; `src/domain/`, `src/infra/`, `src/services/`, and `cms_cli.py` run completely headlessly without Flask).
- **Bundled BEJSON Core:** `src/lib/libraries_105/` ships revendored `BEJSON_105` `V5.9.26` / `PKG177` (`Release_Version: 350`) with zero external database drivers.

### Optional Environment Variables

```bash
# Required ONLY when binding cms_run.py to a non-loopback interface (e.g. 0.0.0.0)
export INTEGRITYCMS_ALLOW_NON_LOOPBACK=1

# Optional comma-separated Host header allowlist for non-loopback binds
export INTEGRITYCMS_ALLOWED_HOSTS="cms.local,192.168.1.50"

# Optional custom Flask session signing secret (auto-generated and persisted if omitted)
export INTEGRITYCMS_SECRET_KEY="<random-hex-secret>"

# Optional HTTPS-only session cookie flag when served behind TLS
export INTEGRITYCMS_COOKIE_SECURE=1

# Required ONLY when deploying to Cloudflare Pages via cms_cli.py deploy
export CLOUDFLARE_ACCOUNT_ID="<account-id>"
export CLOUDFLARE_API_TOKEN="<pages-edit-token>"
```

### Quick Start Commands

```bash
# Check active slot health, entity counts, and MFDB deep_verify status
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py status

# List all 10 slots (internal1..5 and external1..5) and enabled archetypes
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py sites list
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py taxonomies list

# Build slot internal2 without switching the active slot
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py --site internal2 build

# Export a self-contained static build ZIP
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py export-zip storage/exports/site_build.zip
```

---

## 3. Core Features, 5 Archetypes, and Content Workflows

IntegrityCMS organizes publishing around **5 checkbox-gated archetype blueprints** under `blueprints/` (`documentation`, `editorial`, `image_gallery`, `portfolio`, `video_hub`) plus site-wide bulletins, standalone HTML5 apps, and reusable widgets:

1. **Editorial (`bp_editorial.py`, `EditorialRenderer`):** Articles, blog posts, static pages, protected `Uncategorized` default category, hierarchical categories with cycle detection, author profiles, draft/published lifecycle, duplication, Markdown-to-HTML conversion with GitHub-compatible heading anchor IDs, and batch `.html`/`.htm` ingestion (`/editorial/import-html`).
2. **Documentation (`bp_docs.py`, `DocumentRenderer`):** Multi-format technical documents (`markdown`, `pdf`, `html`, `text`, `bejson`, `json`, `external`), local upload vs. external URL linking, parent-child TOC hierarchy with cycle protection, batch multi-document upload (`/docs-admin/batch-import`), and consolidated e-book compilation (`cms_cli.py docs ebook-build`).
3. **Portfolio (`bp_portfolio.py`, `PortfolioRenderer`):** Project showcase hubs with top sub-tab navigation (`Overview`, `Sub-Pages`, `Resources`, `Posts`), nested sub-pages emitted at both 2-level (`projects/<slug>/<sub-slug>.html`) and 3-level (`projects/<slug>/<sub-slug>/index.html`) paths, per-project media galleries, privacy-enhanced YouTube video embeds, linked editorial posts, and non-clobbering GitHub metadata sync (`cms_cli.py projects github-sync`).
4. **Video Hub (`bp_video_hub.py`, `VideoHubRenderer`):** External video catalog with strict HTTPS embed enforcement and ordered playlists.
5. **Image Gallery (`bp_gallery.py`, `GalleryRenderer`) and Standalone Apps (`bp_apps.py`, `AppsRenderer`):** Album-organized galleries with lightbox rendering, plus self-contained HTML5/JS app ZIP uploads with atomic staging, auto-flattening, case-collision rejection, and sandboxed output under `standalone_apps/`.
6. **Bulletins and Reusable Widgets (`bp_bulletins.py`, `bp_home_editor.py`, `bp_widgets.py`):** Short-form updates (up to 280 characters) in a collapsible homepage component with `/bulletins/` archive and permalinks, configurable homepage widget zones (`Zone 1B`, CTA cards, featured posts), and sanitized reusable post/page bars (`post_below`, `page_below`).
7. **Domain-Separated Media Library:** Assets organized under `assets/<domain>/<filename>` (`branding`, `seo`, `site`, `content`, `theme`, `download`) with SHA-256 deduplication, magic-byte inspection, favicon ICO conversion (`/system/favicon`), `--keep-unused` retention flags, external URL registration, and orphan auditing.

### Project Showcase Quality Standard

Every published `ProjectShowcase` hub is structured around five auditable deliverables:

1. **Overview / README Page:** Verified project summary, version badge, repository link, and architecture grounded in live source files.
2. **Technical Documentation:** Dedicated documentation records or nested project sub-pages covering schemas, APIs, and architecture.
3. **Feature Pages & Interface Tour:** Dedicated sub-pages and uploaded desktop/mobile screenshots referenced via root-relative `/assets/content/<file>` paths.
4. **Usage Guide:** Runnable installation, CLI, and workflow examples verified against the live codebase.
5. **Update Feeds:** Linked bulletins, release notes, and GitHub repository sync metadata (`cms_cli.py projects github-sync`).

---

## 4. Multi-Site 5+5 Slotted Storage and Snapshot Recovery

IntegrityCMS manages up to **10 isolated site slots** from a single installation:

- **5 Internal Slots (`internal1`..`internal5`):** Stored under `storage/internal<N>/`, each with its own independent 17-table `site_master` MFDB v1.40 database, media library, and `build/` directory.
- **5 External Slots (`external1`..`external5`):** Stored under a validated user-defined external directory (such as removable storage or a separate mount). System directories are strictly rejected as external roots.
- **Safe Recovery Mode:** If an external build root is unmounted or unavailable at startup, `SiteRegistryService` boots cleanly into recovery mode on `internal1` instead of crashing or corrupting data, allowing recovery via `/build-config` or `cms_cli.py sites`.
- **Restore-Ready Slot Snapshots (`svc_snapshot.py`):** Export and restore complete per-slot MFDB + asset snapshots as `.105a.bejson` or streamed ZIP archives with SHA-256 verification, Zip-Slip/symlink guards, pre-swap `mfdb_core_deep_verify()`, and automatic rollback on failure:

```bash
# Export an off-repo backup snapshot before major content or git operations
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py --site internal1 snapshot export --format zip ~/backups/integritycms/internal1_backup.zip

# Restore a verified snapshot archive into a target slot
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py --site internal2 snapshot restore ~/backups/integritycms/internal1_backup.zip
```

### Slotted Storage Layout

```text
storage/
├── site_registry/
│   ├── 105a.mfdb.bejson          # 2-entity registry manifest (active slot & external root)
│   └── data/                     # Slot configuration and external mount records
├── internal1/                    # Active default internal slot (internal1..internal5)
│   ├── site_master/
│   │   ├── 105a.mfdb.bejson      # 17-entity MFDB v1.40 manifest for this slot
│   │   └── data/                 # Validated Format 105 entity tables
│   ├── assets/                   # Domain-separated media (branding, seo, site, content, theme, download)
│   └── build/                    # Atomic promoted static output ready for preview or edge deploy
└── exports/                      # Optional ZIP exports from cms_cli.py export-zip
```

Each slot is completely isolated: switching active slots or resetting `internal2` never touches `internal1` or any `external1..5` mount.

---

## 5. Headless CLI Reference (`cms_cli.py` and `cms_run.py`)

`cms_cli.py` exposes **66 subcommands and sub-actions** so every CMS operation can run headlessly in scripts, CI pipelines, or AI agent workflows without starting Flask. Global flags `--root <dir>` and `--site <internal1..5|external1..5>` work across all commands.

| Command Group | Key Commands | Purpose |
| --- | --- | --- |
| **Health & Slots** | `status`, `sites list`, `sites switch`, `sites mode`, `sites reset` | Inspect slot health, run `deep_verify`, switch active slot, or reset a slot cleanly |
| **Taxonomies & Config** | `taxonomies list`, `taxonomies toggle`, `config`, `settings`, `nav`, `social`, `ads` | Enable/disable archetypes in builds, manage site metadata, navigation, and ad units |
| **Editorial & Pages** | `pages list/create/update/delete/duplicate`, `pages import-html`, `authors`, `categories`, `bulletins` | Full CRUD for articles, static pages, categories, authors, and 280-char bulletins |
| **Project Showcases** | `projects list/create/update/delete`, `projects subpages-upsert`, `projects subpages-list`, `projects github-sync` | Manage `ProjectShowcase` hubs, nested sub-pages, and non-clobbering GitHub sync |
| **Docs, Media & Hubs** | `docs`, `docs ebook-build`, `media upload --domain content --keep-unused`, `media audit/gc`, `gallery`, `videos`, `playlists`, `apps` | Upload deduplicated assets, build consolidated e-books, manage galleries, videos, and HTML5 apps |
| **Theme & Widgets** | `theme`, `typography`, `fonts`, `widgets`, `lint` | Switch theme packs, manage typography/fonts, configure reusable widgets, and lint templates |
| **Build, Audit & Deploy** | `build`, `check-links`, `preview`, `export-zip`, `snapshot`, `deploy --project <name>` | Run the 8-stage static build, audit internal/anchor links, preview locally, export ZIPs, and deploy natively to Cloudflare Pages via REST API v4 |

### Headless Project Showcase Workflow Example

```bash
# 1. Create a published ProjectShowcase
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py projects create \
  --title "BEJSON_105" --slug "bejson-105" \
  --repo "https://github.com/boehnenelton/BEJSON_105" \
  --status published --overview "Zero-daemon BEJSON 105 & MFDB v1.40 library ecosystem."

# 2. Upload content screenshots protected from unused-asset pruning
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py media upload \
  --domain content --keep-unused --caption "Dashboard" ./images/01_admin_dashboard_desktop.png

# 3. Upsert a nested sub-page (/projects/bejson-105/architecture/)
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py projects subpages-upsert bejson-105 \
  --title "Architecture" --sub-slug "architecture" --order 1 --body-file ./architecture.md

# 4. Sync GitHub stats, build, verify 0 broken links, and deploy
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py projects github-sync --project bejson-105
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py build
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py check-links
```

### Additional Headless CLI Workflows

```bash
# Editorial: create a published article from a Markdown file and assign a category
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py pages create \
  --title "Inside BEJSON 105" --slug "inside-bejson-105" \
  --status published --body-file ./article.md
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py categories assign-post \
  --slug "inside-bejson-105" --category "architecture"

# Documentation: list technical docs and compile a consolidated HTML e-book
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py docs list
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py docs ebook-build

# Bulletins: publish a short <=280-character site update
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py bulletins create \
  --text "Synced IntegrityCMS V541 / PKG214 with BEJSON_105 Release_Version 350."

# Media hygiene: audit orphaned/missing assets and garbage-collect unreferenced files
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py media audit
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py media gc

# Theme linting and native Cloudflare Pages Direct Upload deploy (REST API v4)
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py lint
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py deploy --project my-static-site
```

---

## 6. Six-Tier Layered Architecture and Repository Layout

IntegrityCMS enforces a strict six-tier layered architecture verified continuously by AST tests (`tests/test_phase6_hardening.py` and `tests/test_ast_code_quality.py`). No module below Tier 5 imports `flask`, guaranteeing that the database, domain logic, rendering engines, and static builder run headlessly.

```mermaid
flowchart TD
    T6["Tier 6: Entrypoints (cms_run.py, cms_cli.py, src/web/app.py)"]
    T5["Tier 5: Web Blueprints & Admin Views (src/web/)"]
    T4["Tier 4: Application Services (24 modules in src/services/)"]
    T3["Tier 3: Domain Engines & Schemas (20 modules in src/domain/)"]
    T2["Tier 2: Infrastructure & Gateways (8 modules in src/infra/)"]
    T1["Tier 1: Bundled BEJSON 105 / MFDB v1.40 Core (src/lib/)"]

    T6 --> T5
    T6 --> T4
    T5 --> T4
    T4 --> T3
    T4 --> T2
    T3 --> T1
    T2 --> T1
```

### Layer Responsibilities and Verified `V541` Module Counts

| Tier | Directory / Entrypoints | Modules | Responsibilities | Strict Boundary |
| --- | --- | --- | --- | --- |
| **Tier 1** | `src/lib/libraries_105/` | `7` vendored families | Revendored `BEJSON_105` `V5.9.26` / `PKG177` (`Release_Version: 350`) Core, MFDB v1.40, `ResilientPIDLock`, fluff linter, e-book, and graphics helpers | Zero application imports |
| **Tier 2** | `src/infra/` | `8` (`inf_*.py`) | `CMSPaths` confinement, `DB105Gateway` (`inf_db_105.py`), `inf_logging`, `inf_secrets`, `inf_schema_fields`, `inf_time`, `inf_version` | No build or business orchestration |
| **Tier 3** | `src/domain/` | `20` (`dom_*.py`) | 17-entity `site_master` + 2-entity `site_registry` schemas, `dom_service_payload_contracts.py`, security sanitizers, bulletins, projects, widgets, link checker, SEO, and strategy renderers | Zero Flask imports; pure domain logic |
| **Tier 4** | `src/services/` | `24` (`svc_*.py`) | Multi-site slot router, 8-stage static builder (`svc_site_builder`, `svc_build_assets`, `svc_build_feeds`), CRUD, CLI CRUD, documents, projects, media, apps, snapshot, GitHub, native Cloudflare Pages v4 deploy, preview server | Zero Flask imports; lock-guarded I/O |
| **Tier 5** | `src/web/` | `6` + blueprints | Flask admin blueprints, `web_admin_shell_renderer.py`, `web_editorial_admin_view_renderers.py`, CSRF and Host validation | Thin controllers; zero direct `.bejson` writes |
| **Tier 6** | Root entrypoints | `2` CLIs + `app.py` | `cms_run.py` (local admin UI launcher) and `cms_cli.py` (66-command headless CLI) | Orchestration entrypoints only |

### Repository Layout

```text
IntegrityCMS/ (https://github.com/boehnenelton/IntegrityCMS)
├── cms_cli.py                   # 66-command headless CLI (CRUD, build, check-links, snapshot, deploy)
├── cms_run.py                   # Local Flask Admin Dashboard launcher (loopback-first)
├── config.105a.bejson           # Global CMS configuration (BEJSON 105a)
├── bejson_project.json          # Project manifest (V541, PKG214, 2026-12-31)
├── blueprints/                  # 5 archetype blueprints (documentation, editorial, image_gallery, portfolio, video_hub)
├── resources/                   # schema_blueprint.105a.bejson, default_brand_assets/, scripts/, themes/default/
├── src/
│   ├── lib/libraries_105/       # Revendored BEJSON 105 V5.9.26 / PKG177 (Release_Version 350)
│   ├── infra/                   # 8 infrastructure modules (inf_db_105.py, inf_paths.py, inf_secrets.py, ...)
│   ├── domain/                  # 20 domain engines, schemas, renderers, link checker, and contracts
│   ├── services/                # 24 headless services (builder, snapshot, github, cloudflare, media, ...)
│   └── web/                     # Flask app factory, admin blueprints, and shell renderers
├── storage/                     # Runtime multi-site slots (internal1..5) and build/ outputs
├── images/                      # 8 verified desktop & mobile screenshots for the visual tour
├── tests/                       # 102 test files (Phases 1-6, AST quality, Playwright E2E, red-team)
├── typography.md                # BECSS typography specification
└── LICENSE                      # PolyForm Noncommercial License 1.0.0
```

---

## 7. Storage and MFDB v1.40 Schema Topology

All persistent CMS state flows through [src/infra/inf_db_105.py](src/infra/inf_db_105.py) (`DB105Gateway`) backed by **BEJSON 105 / MFDB v1.40**:

- **Site Registry (`site_registry`):** A 2-entity MFDB tracking all 10 slots (`internal1..5`, `external1..5`), active slot selection, and external root validation.
- **Per-Slot Site Master (`site_master`):** A 17-entity MFDB per slot defined by [resources/schema_blueprint.105a.bejson](resources/schema_blueprint.105a.bejson) covering site settings, enabled taxonomies, authors, categories, pages/articles, documentation records, project showcases, project sub-pages, bulletins, gallery albums/items, videos, playlists, standalone apps, navigation links, social links, media assets, reusable widgets, and ad units.
- **Exclusive `Core -> Validator` Write Path:** Every write acquires an exclusive lock (`ResilientPIDLock`, with automatic fallback when Android FUSE storage returns `Errno 38` on `fcntl.flock`), validates against Format 105 / 105a rules, and persists via two-phase POSIX atomic staging (`.tmp.<pid>` -> `fsync` -> atomic `rename`).
- **Zero Hand-Editing Rule:** Never hand-edit `.bejson` files inside `storage/<slot>/`. Always mutate content via `cms_cli.py`, the Admin UI, or `DB105Gateway` so `record_uuid`, `field_uuid`, `Parent_Hierarchy`, and `record_count` remain synchronized.

### 17-Entity `site_master` Schema Catalog (`resources/schema_blueprint.105a.bejson`)

| Entity (`bp_entity_name`) | Domain Group | Role |
| --- | --- | --- |
| `SiteConfig` | Core Site | Global site title, tagline, `base_url`, active theme pack, and homepage layout settings |
| `ArchetypeRegistry` | Core Site | Checkbox-gated enable/disable state for the 5 content archetypes |
| `ExternalConfig` | Core Site | External integration settings (GitHub sync, Cloudflare Pages project defaults) |
| `MediaAsset` | Media | Domain-separated asset registry (`branding`, `seo`, `site`, `content`, `theme`, `download`), SHA-256 hashes, and `keep_unused` flags |
| `Category` | Editorial | Hierarchical editorial taxonomy categories with cycle protection and protected `Uncategorized` default |
| `AuthorProfile` | Editorial | Author display metadata, bio, avatar binding, and profile pages |
| `PageRecord` | Editorial | Articles, blog posts, and standalone static pages (`draft`/`published` lifecycle) |
| `BulletinRecord` | Editorial | Short-form updates (up to 280 characters) rendered in homepage feed and `/bulletins/` archive |
| `DocumentRecord` | Documentation | Multi-format technical documents (`markdown`, `pdf`, `html`, `text`, `bejson`, `json`, `external`) with parent-child TOC hierarchy |
| `SpecificationMetadata` | Documentation | Structured specification version, status, and conformance metadata panels |
| `ProjectShowcase` | Portfolio | Project hub records (repo URL, GitHub stats, video URL, media bindings, overview, and sub-pages) |
| `ExternalMedia` | Video / Gallery | HTTPS-validated external video records and gallery media items |
| `MediaPlaylist` | Video / Gallery | Ordered video playlists and image gallery albums |
| `StandaloneApp` | Apps | Sandboxed HTML5/JS standalone web application archives |
| `NavLink` | Chrome & Monetization | Primary header and footer navigation entries |
| `SocialLink` | Chrome & Monetization | Verified external social and repository profile links |
| `AdUnit` | Chrome & Monetization | Configured sponsor or advertisement placement slots |

### Global Configuration (`config.105a.bejson`)

Runtime defaults are stored in a strict Format `105a` primitive table (`Records_Type: ["ScriptConfig"]`):

```json
{
  "Format": "BEJSON",
  "Format_Version": "105a",
  "Format_Creator": "Elton Boehnen",
  "Records_Type": ["ScriptConfig"],
  "Schema_Version": "1.0.0",
  "Fields": [
    {"name": "cfg_key", "type": "string", "field_uuid": "2a49c0e1-9f32-4a71-8c10-105a00000001"},
    {"name": "cfg_value", "type": "string", "field_uuid": "2a49c0e1-9f32-4a71-8c10-105a00000002"},
    {"name": "cfg_type", "type": "string", "field_uuid": "2a49c0e1-9f32-4a71-8c10-105a00000003"},
    {"name": "cfg_description", "type": "string", "field_uuid": "2a49c0e1-9f32-4a71-8c10-105a00000004"}
  ],
  "Values": [
    ["a1000000-0000-4000-8000-000000000001", "Is_Debug_Enabled", "false", "boolean", "Toggle verbose diagnostic logging"]
  ]
}
```

---

## 8. Deterministic 8-Stage Static Build Pipeline

`StaticSiteBuilder.build()` (`src/services/svc_site_builder.py`) compiles the active slot into an isolated staging directory under an exclusive `static_build` operation lock and atomically promotes it to `storage/<slot>/build/` only when all 8 stages succeed:

```mermaid
flowchart LR
    S1["1. MFDB Deep Verify"] --> S2["2. Asset & Theme Materialization"]
    S2 --> S3["3. Immutable Snapshot Load"]
    S3 --> S4["4. Archetype Strategy Renderers"]
    S4 --> S5["5. Portal Index, Bulletins & Feeds"]
    S5 --> S6["6. Unreferenced Asset Pruning"]
    S6 --> S7["7. SEO, Favicon & Syndication"]
    S7 --> S8["8. Secret Scrub & Fluff/Token Lint"]
```

| Stage | Behavior |
| --- | --- |
| **Stage 1** | Runs `mfdb_core_deep_verify()` across all 17 `site_master` tables; aborts immediately on any structural or foreign-key integrity error. |
| **Stage 2** | Materializes domain-separated assets (`assets/<domain>/`), favicon ICO, composed `style.css`, strict CSP `_headers`, and `standalone_apps/` (when enabled). |
| **Stage 3** | Loads an immutable in-memory snapshot of site config, enabled archetypes, categories, authors, pages, docs, bulletins, projects, videos, playlists, apps, nav, social, and ad units. |
| **Stage 4** | Invokes strategy renderers (`EditorialRenderer`, `DocumentRenderer`, `PortfolioRenderer`, `VideoHubRenderer`, `AppsRenderer`) with GitHub-compatible heading anchor IDs (`#section-slug`) and 2-/3-level sub-page emission. |
| **Stage 5** | Emits the master portal index (`index.html`), `/bulletins/` archive and permalinks, paginated category feeds, author profiles, gallery/lightbox pages, and `404.html`. |
| **Stage 6** | Scans emitted HTML for asset references and prunes unreferenced media files unless protected by domain, pin, or `asset_keep_unused` (override with `--no-prune`). |
| **Stage 7** | Emits root `favicon.ico`, `sitemap.xml`, `robots.txt`, `rss.xml`, and `feed.json` respecting disabled taxonomy gates and public `base_url` validation (never advertising loopback URLs). |
| **Stage 8** | Scrubs accidental secret leakage across output assets and runs `scaffold_fluff_linter.audit_template()` plus `find_unreplaced_tokens()` on every emitted HTML file. |

### Post-Build Verification and Native Cloudflare Pages Deploy

After Stage 8 promotes `storage/<slot>/build/`, run two verification and deployment gates:

1. **Link and Anchor Integrity (`cms_cli.py check-links`):** Walks every generated HTML page, verifies internal routes, asset references, and `#section-slug` heading anchors, and reports `broken_count: 0` on clean builds.
2. **Headless Playwright Visual Verification:** `tests/test_playwright_e2e.py` (and manual Playwright Chromium checks on `390x844` mobile and `1280x800` desktop) verifies zero HTTP `>= 400` responses, zero horizontal overflow, and `complete === true && naturalWidth > 0` for every rendered image across dark and light themes.
3. **Native Cloudflare Pages Direct Upload (`src/services/svc_cloudflare.py`):** Because `wrangler` (`workerd`) does not run on Android ARM64/Termux, `cms_cli.py deploy --project <name>` implements the Cloudflare Pages Direct Upload REST API v4 natively (`upload-token` -> `check-missing` -> `upload` -> `upsert-hashes` -> `deployments`), uploading only changed assets by hash.

```bash
# Full post-build verification and native edge deploy
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py build
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py check-links
PYTHONDONTWRITEBYTECODE=1 python3 cms_cli.py deploy --project <pages-project-name>
```

---

## 9. BECSS Design System, Visual Interface Tour, and Admin Web UI

### BECSS Theme System (`resources/themes/default/`)

IntegrityCMS ships a unified **BECSS** theme bundle pairing modular stylesheets (`tokens.css`, `framework_core_layout.css`, `components.css`, `skeletons/00..05*.css`) with HTML templates:

- **Tri-Color Sharp `0px` Geometry:** Built around `#000000` (Black), `#FFFFFF` (White), and `#DE2626` (Crimson accent), sharp `0px` corners, smooth TOC anchor scrolling (`scroll-margin-top`), and dark/light theme parity.
- **Responsive Table Containment:** Published HTML tables are wrapped in `.becss-table-wrap` horizontal-scroll regions, and multi-column grids collapse cleanly to single-column layouts at `<= 768px`.
- **Typography Specification:** Documented in [typography.md](typography.md) pairing geometric sans-serif UI typography with monospace code and telemetry blocks.

### Visual Interface Tour

All captures below were rendered via headless Chromium across Desktop (`1280x800`) and Mobile Portrait (`360x780`) viewports with zero horizontal overflow:

![Admin Dashboard Desktop](https://raw.githubusercontent.com/boehnenelton/IntegrityCMS/main/images/01_admin_dashboard_desktop.png)
*Figure 1: Admin Dashboard (Desktop 1280x800) with sidebar slot switcher and entity KPI cards.*

![Admin Editorial Manager Desktop](https://raw.githubusercontent.com/boehnenelton/IntegrityCMS/main/images/02_admin_editorial_desktop.png)
*Figure 2: Editorial Manager (`/editorial`) for articles, pages, categories, authors, and batch HTML import.*

![Admin Build Configuration Desktop](https://raw.githubusercontent.com/boehnenelton/IntegrityCMS/main/images/03_admin_build_config_desktop.png)
*Figure 3: Build Configuration (`/build-config`) with 5+5 slot switching, taxonomy toggles, and snapshot controls.*

![Admin Home Editor Desktop](https://raw.githubusercontent.com/boehnenelton/IntegrityCMS/main/images/04_admin_home_editor_desktop.png)
*Figure 4: Home Page Editor (`/home-editor`) for widget zones, Bulletins feed, and CTA cards.*

![Admin Dashboard Mobile](https://raw.githubusercontent.com/boehnenelton/IntegrityCMS/main/images/05_admin_dashboard_mobile.png)
*Figure 5: Admin Dashboard (Mobile Portrait 360x780) with responsive drawer navigation.*

![Public Static Portal Desktop](https://raw.githubusercontent.com/boehnenelton/IntegrityCMS/main/images/06_public_portal_desktop.png)
*Figure 6: Generated static portal (`index.html`, Desktop 1280x800) in dark mode with Bulletins, CTAs, and category filters.*

![Public Static Portal Mobile](https://raw.githubusercontent.com/boehnenelton/IntegrityCMS/main/images/07_public_portal_mobile.png)
*Figure 7: Generated static portal (Mobile Portrait 360x780) with collapsed drawer and stacked CTAs.*

![Public Editorial Feed Desktop](https://raw.githubusercontent.com/boehnenelton/IntegrityCMS/main/images/08_public_editorial_feed_desktop.png)
*Figure 8: Generated editorial feed (`/blog/index.html`, Desktop 1280x800) with breadcrumbs and sort controls.*

### Admin Web Interface Route Matrix (`cms_run.py`)

| Route Prefix | Blueprint Module | Capabilities |
| --- | --- | --- |
| `/` | Dashboard | Active slot KPIs, quick build trigger, recovery banner, and slot switcher |
| `/editorial` | `bp_editorial.py`, `bp_editorial_categories.py` | Articles, pages, categories, authors, Markdown preview, and `/editorial/import-html` batch ingestion |
| `/docs-admin` | `bp_docs.py` | Multi-format technical documents, TOC tree, `/docs-admin/batch-import`, and e-book compilation |
| `/portfolio` | `bp_portfolio.py` | Project showcases, nested sub-pages, media bindings, video embeds, and GitHub sync |
| `/bulletins` | `bp_bulletins.py` | Short-form 280-character updates and archive management |
| `/videos`, `/gallery`, `/apps` | `bp_video_hub.py`, `bp_gallery.py`, `bp_apps.py` | Video catalogs/playlists, image albums, and sandboxed HTML5 app ZIP uploads |
| `/home-editor`, `/widgets` | `bp_home_editor.py`, `bp_widgets.py` | Homepage widget zones (`8x3`, `Zone 1B`, CTA cards) and reusable `post_below`/`page_below` bars |
| `/media` | `bp_media.py` | Domain-separated uploads, SHA-256 deduplication, retention flags, and orphan audit |
| `/build-config`, `/system/*` | `bp_system.py` | 5+5 slot switching, taxonomy checkboxes, favicon ICO conversion (`/system/favicon`), snapshots, and `/publish/cloudflare` |

---

## 10. Security Hardening, Testing, and Honest Pitfalls

### Security Controls

- **Loopback-First Admin Binding:** `cms_run.py` binds strictly to `127.0.0.1` unless `INTEGRITYCMS_ALLOW_NON_LOOPBACK=1` is explicitly set, with optional `INTEGRITYCMS_ALLOWED_HOSTS` Host-header validation.
- **CSRF, CSP, and Allowlist HTML Sanitization:** All mutating Flask routes enforce CSRF tokens; published HTML is allowlist-sanitized, CSP-clean (zero inline scripts/styles), and emits `_headers`.
- **Path, Upload, and Zip-Slip Protection:** `CMSPaths` and `bejson_path_guard` confine all file reads/writes; uploads enforce magic-byte inspection and SHA-256 deduplication; standalone app and snapshot ZIPs reject Zip-Slip and symlink escapes.
- **Secret Scrubbing:** Stage 8 scans generated static outputs to block accidental credential leakage, and Cloudflare credentials are resolved from environment variables or secure env files without echoing secrets.

| Security Control | Enforcement Module | Automated Verification |
| --- | --- | --- |
| **Loopback & Host Allowlist** | `cms_run.py`, `src/web/app.py` | `tests/test_rta_security_hardening.py` |
| **CSRF & Allowlist HTML Sanitization** | `src/domain/dom_security.py`, `src/web/` | `tests/test_red_team_remediation.py` |
| **Path Confinement & Zip-Slip Guard** | `src/infra/inf_paths.py`, `svc_snapshot.py`, `svc_apps.py` | `tests/test_phase6_hardening.py` |
| **Layer Boundary & AST Hygiene** | `src/domain/`, `src/services/`, `src/infra/` | `tests/test_ast_code_quality.py` |
| **Stage 8 Secret Scrub & Link Integrity** | `svc_site_builder.py`, `dom_link_checker.py` | `tests/test_phase3_builder_cli.py`, `tests/test_playwright_e2e.py` |

### Running the Test Suite (`102` Test Files)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p "test_*.py"
```

The `tests/` directory covers Phases 1-6 (infrastructure, schemas, templates, builder, CLI, admin routes, archetypes, migrations, and hardening), AST code-quality enforcement (`test_ast_code_quality.py`), red-team security remediation (`test_red_team_remediation.py`, `test_rta_security_hardening.py`), and headless Playwright E2E checks (`test_playwright_e2e.py`).

### Honest Pitfalls and Constraints

1. **Always pass `PYTHONDONTWRITEBYTECODE=1` on shared Android storage:** Prevents `__pycache__` clutter inside `/storage/emulated/0/` and FUSE permission issues.
2. **Use root-relative `/assets/content/<file>` in project sub-pages:** Because project sub-pages emit at both 2-level (`projects/<slug>/<sub-slug>.html`) and 3-level (`projects/<slug>/<sub-slug>/index.html`) paths, relative `../` image links break on one of the depths.
3. **Pass `--keep-unused` when uploading screenshots before referencing them:** Otherwise Stage 6 unused-asset pruning will remove newly uploaded media during the next build.
4. **Never hand-edit slot `.bejson` files:** Bypassing `cms_cli.py` or `inf_db_105.py` can desynchronize `record_count` or `Parent_Hierarchy` and cause Stage 1 `mfdb_core_deep_verify()` to abort the build.
5. **Cloudflare deploy on Termux/ARM64:** Use `cms_cli.py deploy --project <name>` (native Direct Upload REST API v4 in `svc_cloudflare.py`) rather than `wrangler`, because `workerd` does not run on Android ARM64.

---

## 11. Verifiable Ecosystem Repositories, Support, License, and Changelog

### Verifiable BEJSON Ecosystem Repositories

| Repository | Verified URL | Relationship to IntegrityCMS |
| --- | --- | --- |
| **`IntegrityCMS`** | [github.com/boehnenelton/IntegrityCMS](https://github.com/boehnenelton/IntegrityCMS) | This repository: offline-first, zero-SQL static publishing CMS (`V541` / `PKG214`) |
| **`BEJSON_105` (`libraries_105`)** | [github.com/boehnenelton/BEJSON_105](https://github.com/boehnenelton/BEJSON_105) | Core 33-family BEJSON 105 / MFDB v1.40 library ecosystem revendored into `src/lib/` (`V5.9.26` / `PKG177`) |
| **`CLI_Bejson`** | [github.com/boehnenelton/CLI_Bejson](https://github.com/boehnenelton/CLI_Bejson) | Command-line BEJSON `105`/`105a`/`105SF`/`MFDB` operator and validation suite |
| **`cli_chunker_105`** | [github.com/boehnenelton/cli_chunker_105](https://github.com/boehnenelton/cli_chunker_105) | BEJSON 105 project chunker, deterministic rebuilder, and web workstation (`v3.0.0`) |
| **`Chat105`** | [github.com/boehnenelton/Chat105](https://github.com/boehnenelton/Chat105) | BEJSON 105 profile chat and AI interface built on `Core`, `AI_Core`, and `AI_Extensions` |
| **`Modern_Agent`** | [github.com/boehnenelton/Modern_Agent](https://github.com/boehnenelton/Modern_Agent) | Config-routed, fail-closed agent runtime with process supervision and hash-chained sessions |
| **`NewAgent`** | [github.com/boehnenelton/NewAgent](https://github.com/boehnenelton/NewAgent) | Async agent terminal client with dual REST and Interactions engines (`v4.1.0`) |
| **`Canvas_Suite`** | [github.com/boehnenelton/Canvas_Suite](https://github.com/boehnenelton/Canvas_Suite) | BEJSON-backed Canvas, Graphics, and Flowchart studio suite |
| **`Indexer`** | [github.com/boehnenelton/Indexer](https://github.com/boehnenelton/Indexer) | BEJSON file/image deduplication, indexing, viewer, and CLI (`v2.4.0`) |
| **`GSorter`** | [github.com/boehnenelton/GSorter](https://github.com/boehnenelton/GSorter) | BEJSON-backed automated file and document sorting utility |

### Author and License

Created by **Elton Boehnen** (`boehnenelton2024@gmail.com` - [boehnenelton2024.pages.dev](https://boehnenelton2024.pages.dev) - [github.com/boehnenelton](https://github.com/boehnenelton)).

Released under the [PolyForm Noncommercial License 1.0.0](LICENSE).

### Changelog

- `2026-12-29 (V537 / PKG210)`: Relocated `inf_web_shell.py` out of `src/infra/` during Phase 2 technical debt paydown.
- `2026-12-29 (V538 / PKG211)`: Archived superseded `dev/docs/` during Phase 3 technical debt paydown and added native Termux Cloudflare Pages REST API v4 deploy, root `favicon.ico` emission, and GitHub-compatible TOC heading anchors.
- `2026-12-29 (V539 / PKG212)`: Completed dead-code cleanup (`0` unused `src/` definitions) and compressed changelog timeline.
- `2026-12-31 (V540 / PKG213)`: Reconciled `V538`/`PKG211` and `V539`/`PKG212` into a unified `V540`/`PKG213` baseline with `dom_service_payload_contracts.py`.
- `2026-12-31 (V541 / PKG214)`: Revendored latest `libraries_105` `V5.9.26` / `PKG177` (`Release_Version: 350`) across all 7 vendored families and pruned obsolete vendored files.

*Author: Elton Boehnen - License: PolyForm Noncommercial 1.0.0*

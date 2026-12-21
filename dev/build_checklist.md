# BEJSON_CMS_105 Build Checklist
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`

**Plan Source:** `BEHTML_MTV_CMS_105_Master_Architecture_Plan.md`
**Target Project:** `BEJSON_CMS_105` (Unified Admin Flask CMS & Static Site Builder on `libraries_105` Release 310)
**Current Status:** COMPLETE (Phases 1-6 Verified)
**Active Phase:** All Phases Complete (Ready for Deployment / Live Flask Run)
**Last Updated:** 2026-12-05

---

## Phase 1: Core 105 Infra & Schema
- [x] **P1.1** Project directory topology, `config.105a.bejson`, `src/lib/` bridge to `libraries_105`, and upgraded Format 105 `blueprints/`
- [x] **P1.2** Tier 2 `src/infra/inf_paths.py` (portable `$SCRIPT_PATH` resolution, confined path guard via `Lib_PY/CMS`)
- [x] **P1.3** Tier 2 `src/infra/inf_db_105.py` (MFDB v1.40 wrapper over `Lib_PY/Core`: `ResilientPIDLock`, `bejson_core_transaction`, `bejson_core_atomic_write`, `mfdb_core_*_105`, `mfdb_core_enable_ref_integrity`, `mfdb_core_deep_verify`, `mfdb_core_self_heal`, two-tier `content_bodies/<uuid>.105a.bejson` I/O)
- [x] **P1.4** Tier 2 `src/infra/inf_secrets.py` (wraps `Lib_PY/AI_Core/lib_bejson_AI_Core_env_vault.py` for `ENV:` and `secureenv` resolution)
- [x] **P1.5** Tier 3 `src/domain/dom_schema_105.py` (16 unified Format 105 entity definitions: 9 Core + 7 Archetype packs with `field_uuid`, FK `restrict`/`cascade`/`null`, and `resources/schema_blueprint.105a.bejson` generator)
- [x] **P1.6** Tier 4 `src/services/svc_lifecycle.py` (bootstrap MFDB v1.40, default brand assets `feed_img_light.webp` & `feed_img_dark.webp` seeding, `snapshot_live_schema_to_blueprint()`, Protected Factory Reset with `409` lock check + `verify_reset_schema_parity()`)
- [x] **P1.7** Phase 1 Exit Gate Tests (`tests/test_phase1_infra_schema.py`): `mfdb_core_deep_verify() == 0 errors`, synthetic-entity Factory Reset parity `== []`, FK `restrict`/`cascade`/`null` verified

## Phase 2: 19 Tokenized Templates & Dual-Theme BECSS Engine
- [x] **P2.1** `resources/styles/` (`framework_core_layout.css` from `Lib_PY/CMS/templates/`, `light.css`, `dark.css`)
- [x] **P2.2** Default brand assets in `resources/default_brand_assets/` (`feed_img_light.webp`, `feed_img_dark.webp`, `bejson_brand_3_icon.jpeg`)
- [x] **P2.3** Tokenize all 13 existing MTV `scaffold_*.html` templates with strict `{{ TOKEN }}` slots and `<link rel="stylesheet" href="{{ REL_PREFIX }}style.css">`
- [x] **P2.4** Create 6 new CMS templates (`scaffold_projects_feed.html`, `scaffold_author_profile.html`, `scaffold_apps_feed.html`, `scaffold_app_runner.html`, `scaffold_home_bulletin.html`, `scaffold_404.html`)
- [x] **P2.5** Tier 3 `src/domain/dom_token_engine.py`, `src/domain/dom_theme_engine.py`, `src/domain/dom_card_renderer.py` (native light/dark title-overlay fallback cards), `src/domain/dom_seo_generator.py`
- [x] **P2.6** Phase 2 Exit Gate Tests (`tests/test_phase2_templates_themes.py`): 0 unreplaced `{{ TOKEN }}` strings, `scaffold_fluff_linter.audit_template()` == 0 violations across all 19 templates

## Phase 3: Static Site Builder & Headless CLI
- [x] **P3.1** Tier 3 `src/domain/dom_strategy_renderers.py` (`EditorialRenderer`, `DocumentRenderer` + `Lib_PY/EBook`, `PortfolioRenderer`, `VideoHubRenderer`, `AppsRenderer`)
- [x] **P3.2** Tier 4 `src/services/svc_entity_crud.py` (typed Format 105 CRUD + two-tier content body sync + FK validation)
- [x] **P3.3** Tier 4 `src/services/svc_site_builder.py` (Deterministic 8-stage static site builder: MFDB verify, asset/theme copy, read-only index/join snapshot, polymorphic rendering, portal/feeds, unused build-asset pruning, SEO emission, fluff & token linter gate)
- [x] **P3.4** Tier 4 `src/services/svc_preview_server.py` (local preview server manager on `:8000`) & `src/services/svc_cloudflare.py` (Cloudflare Pages deploy via `inf_secrets`)
- [x] **P3.5** Headless CLI `cms_cli.py` (`build`, `preview`, `deploy`, `migrate-104`, `reset`, `lint`)
- [x] **P3.6** Phase 3 Exit Gate Tests (`tests/test_phase3_builder_cli.py`): headless build + preview without Flask, 0 unreferenced assets in `storage/builds/assets/`, 0 fluff/token violations

## Phase 4: Unified Admin Flask App (Core Control Plane)
- [x] **P4.1** Tier 2 `src/infra/inf_web_shell.py` (Master Admin HTML shell, `register_auth_guard(app)`, same-origin CSRF guard, `bejson_cms_resolve_confined_path`)
- [x] **P4.2** Tier 4 `src/services/svc_media.py` (upload queue, SHA-256 deduplication, `_thumbs/` auto-thumbnails, `feed_img_light/dark.webp` backdrop swapper, orphan audit, `Lib_PY/Graphics` diagram loader)
- [x] **P4.3** Tier 5/6 `src/web/app.py` (`create_app(paths)` extending `Lib_PY/CMS/web/Scaffold_Admin_Entry.py` on port `5001`) + `cms_run.py`
- [x] **P4.4** Core Blueprints: `bp_dashboard.py` (`/`, `/nav`, `/social`, `/ads`), `bp_archetypes.py` (`/blueprints/*`), `bp_editorial.py` (`/editorial/*` + `/editorial/api/md2html`), `bp_media.py` (`/media/*`), `bp_publisher.py` (`/publish/*`), `bp_system.py` (`/system/*`)
- [x] **P4.5** Phase 4 Exit Gate Tests (`tests/test_phase4_admin_app.py`): routes, CSRF/auth guard, build/preview/reset endpoints verified

## Phase 5: Full Archetype Suite & Lossless 104 -> 105 Importer
- [x] **P5.1** Tier 4 `src/services/svc_github.py` (GitHub stats & repo import) & `src/services/svc_apps.py` (standalone HTML5 apps upload/delete with confined path guard)
- [x] **P5.2** Tier 4 `src/services/svc_migrate_104.py` (wraps `Lib_PY/Core/lib_bejson_Core_bejson_upgrade.py`: dry-run preview, 104->105 upgrade, FK mapping, `page_type == "project"` split to `ProjectShowcase`, `pages_db/*.json` -> `content_bodies/*.105a.bejson` + SHA-256, `default_page_image.webp` cleanup)
- [x] **P5.3** Archetype Blueprints: `bp_docs.py` (`/docs-admin/*` + `Lib_PY/EBook`), `bp_portfolio.py` (`/projects/*`), `bp_video_hub.py` (`/videos/*`), `bp_apps.py` (`/apps-admin/*`)
- [x] **P5.4** Phase 5 Exit Gate Tests (`tests/test_phase5_archetypes_migrate.py`): lossless 104 -> 105 migration with 100% slug/permalink parity and `mfdb_core_deep_verify() == 0`

## Phase 6: Hardening, Tier-Isolation Audit & Release Packaging
- [x] **P6.1** AST Tier-Isolation Audit test (`tests/test_phase6_hardening.py`): 0 Flask imports below Tier 5 (`src/lib/`, `src/domain/`, `src/services/`, and `src/infra/` except `inf_web_shell.py`)
- [x] **P6.2** Concurrency lock test (active build vs Factory Reset `409 Conflict`)
- [x] **P6.3** Full regression test sweep across `tests/` and `Lib_PY/CMS/tests/`
- [x] **P6.4** Clean single-tier release ZIP packaging (`BEJSON_CMS_105.zip`) + `dev/change-log.md` + presentation via `google:show_file`

## Red-Team Security & Reliability Remediation Pass
- [x] **RT.1** Findings #1-#2: Fixed `/` route shadowing (`/mtv` prefix), 50 MiB upload cap, 19-template allowlist, slug & build-output confinement
- [x] **RT.2** Findings #3-#6: Confined `/system/import-104`, allowlisted POST `/system/export/<target>` + retention pruning, hardened auth/CSRF/CSP + non-loopback guard, HTML/URL/iframe XSS sanitization
- [x] **RT.3** Findings #7-#11: ZIP bomb/symlink caps in `svc_apps.py`, atomic `O_EXCL` lock in `svc_lifecycle.py`, `SiteConfig` allowlist, `safe_int()` + 409/400 error handlers, GitHub URL/username regex validation
- [x] **RT.4** Findings #12-#14: Per-page `rel_prefix` for nav/ads, wired all 19 templates (`author/`, `gallery/`, `gallery/lightbox/`, `media/`), confined `bp_docs.py` e-book staging
- [x] **RT.5** Regression Suite (`tests/test_red_team_remediation.py`): 33/33 CMS tests + 8/8 `Lib_PY/CMS` tests passing (41/41 total)

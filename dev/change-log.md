## V517 / PKG185 (2026-12-25) - Full Audit Remediation (Security, Concurrency, Efficiency, BEJSON & Governance)
- **H-01 & E-02 (`src/services/svc_imgbb.py`)**: Added `_ImgBBOnlyRedirectHandler` pre-flight redirect blocker (refusing cross-host or non-HTTPS redirects before sending `api_key`/payload), bounded `HTTPError` reads to `65536` bytes, and switched upload payload encoding to `multipart/form-data` to avoid base64 percent-encoding memory amplification.
- **H-02 & E-05 (`src/services/svc_gallery.py`, `src/services/svc_videos.py`)**: Wrapped all mutating methods in `db.write_lock()`, added `ProjectShowcase` FK validation in `update_image_metadata()` and image registration paths, added full reference cleanup in `VideoHubService.delete_video()` (clearing `editorial_featured_videos_json`, `video_feed_featured_uuid`, and `MediaPlaylist` entries), guarded `VideoHubService.delete_playlist()` with `is_image_album_body()` to block cross-taxonomy deletion of Image Gallery albums, and decomposed `update_album()`, `_register_imgbb_result()`, and `_build_record_and_meta()` below `CC=15`.
- **E-01 (`src/services/svc_gallery.py`)**: Added `_iter_raw_album_rows()` reading each album sidecar once; eliminated full `list_images()` disk hydration from `get_album()`, `_unique_album_slug()`, and `delete_image()`.
- **E-03 (`src/services/svc_site_builder.py`)**: Added Stage 5 SHA-256 unchanged-HTML skip on incremental builds.
- **E-04 (`src/lib/libraries_105/Lib_PY/`)**: Pruned 9 dead vendored upstream `tests/` and `Graphics/exports/` directories.
- **B-01 (`blueprints/*/blueprint_manifest.bejson`)**: Upgraded all 5 archetype blueprint manifests to valid BEJSON `105a` (`Records_Type`, `Fields` with `field_uuid`, `Values` with `record_uuid`).
- **G-01 & L-01**: Synced `bejson_project.json`, `src/infra/inf_version.py`, `resources/schema_blueprint.105a.bejson`, and `README.md` to V517/PKG185; added `LOGGER.debug()` instrumentation to 4 silent `except ...: pass` blocks.
- **Verification**: Added `tests/test_v517_full_audit_remediation.py` (6 regression tests); `373` total tests.

## V516 / PKG184 (2026-12-24)
- **Second-Pass External-Asset & Project-Gallery Cohesion Remediation**:
  - `src/services/svc_build_feeds.py`: routed AuthorProfile avatar `<img>` through `resolve_asset_public_src()` so ImgBB/external avatar URLs render directly without `../../assets/` prefix corruption.
  - `src/services/svc_site_builder.py`: routed AdUnit banner `<img>` through `resolve_asset_public_src()` and exposed `private_gallery_asset_uuids` on `BuildContext`.
  - `src/domain/dom_render_context.py` & `src/domain/dom_portfolio_renderer.py`: added `PortfolioRenderer._build_project_linked_images_html()` to render non-private project-owned image `MediaAsset`s in a **Project Gallery** grid on static Project pages while excluding private gallery images and avoiding hero banner duplication.
  - `tests/test_v515_gallery_cohesion_redteam.py`: added V516 end-to-end regression test covering external author avatars, external ad banners, and project gallery visibility filtering (`367` total tests).

## V515 / PKG183 (2026-12-24) - End-to-End Follow-Through & Red-Team Cohesion Remediation

- **External/ImgBB Render Follow-Through**: Fixed `PortfolioRenderer` (`dom_portfolio_renderer.py`) and `EditorialRenderer` (`dom_strategy_renderers.py`) so external/ImgBB `MediaAsset` URLs render directly in project banners and `og:image` meta tags instead of prepending `assets/`.
- **Admin CSP & Preview Parity**: Updated `inf_web_shell.py` admin CSP `img-src` to `'self' data: https:` so ImgBB and external thumbnails display cleanly in `/gallery-admin` and `/media`, and added `.icms-thumb` previews to the `/gallery-admin` ledger.
- **Red-Team Security Hardening (`svc_imgbb.py`, `svc_gallery.py`)**: Removed plaintext API key fallback from `resolve_imgbb_api_key()`, enforced `^ENV:[A-Z][A-Z0-9_]{1,63}$` pointer validation in `save_gallery_settings()`, capped ImgBB JSON responses at 2 MB, and blocked redirects away from `api.imgbb.com`.
- **Admin Follow-Through & Hygiene (`bp_gallery.py`, `svc_gallery.py`, `blueprints/image_gallery/`)**: Added `blueprints/image_gallery/blueprint_manifest.bejson`, 1-click `POST /gallery-admin/assign-project` (sets `project_featured_asset_fk` + project link), `POST /gallery-admin/image/delete/<asset_uuid>` (cleans up dangling album UUIDs), duplicate album slug deduplication, and single-pass server-picker ingestion (eliminating double disk reads on Termux).
- **Verification**: Added `tests/test_v515_gallery_cohesion_redteam.py` (5 regression tests); all 366 tests pass across 74 modules.

## V514 / PKG182 (2026-12-24) - Image Gallery Taxonomy & ImgBB Upload API

- **Unlocked `image_gallery` Taxonomy**: Opened `image_gallery` in `AGENTS.md`, `default_archetype_rows()`, `dom_render_context.py`, `dom_security.py`, and `inf_web_shell.py` (`Archetypes -> Image Gallery`) while preserving the 17 canonical MFDB entities (storing Image Albums in `MediaPlaylist` with sidecar `"kind": "image_album"` and ImgBB/gallery metadata in `MediaAsset` sidecar JSON).
- **ImgBB Upload API v1 (`src/services/svc_imgbb.py`)**: Pure-stdlib `urllib.request` client supporting server-file base64 uploads and external HTTPS URL transfers, SSRF/loopback host rejection, `ENV:IMGBB_API_KEY` secret vault resolution, and `[REDACTED]` key scrubbing in errors and logs.
- **Image Gallery Service & Admin UI (`src/services/svc_gallery.py`, `src/web/blueprints/bp_gallery.py`)**:
  - Track ImgBB uploads, external image URLs, and local server file imports in `MediaAsset` with full ImgBB metadata (`imgbb_id`, `display_url`, `thumb_url`, `medium_url`, `url_viewer`, `delete_url`, `visibility`, `tags`, `featured`).
  - 1-click assignment of any tracked image as an Editorial post `Featured` or `OG` asset, or as a Portfolio Project asset.
  - Album creation and editing from bulk external links (one URL per line), multi-selected server file imports via `render_server_file_picker()`, or existing tracked images, with zero native `<input type="file">` controls.
- **Static Build & Shortcodes (`src/domain/dom_gallery.py`, `src/services/svc_build_feeds.py`, `src/services/svc_site_builder.py`)**:
  - Top main hero (`latest` or `featured` mode) + 2x2 paginated grid (`/gallery/index.html`, `/gallery/page/<n>/index.html`), album detail pages (`/gallery/albums/<slug>/index.html`), image detail pages, and lightbox.
  - Hide/disable public `/gallery/` feed toggle (`gallery_feed_public`) removes public gallery pages and nav links while keeping `[[gallery:slug]]`, `[[image:slug]]`, and Editorial/Project asset references active.
  - Enforced `public` / `unlisted` / `private` visibility rules across feeds, albums, and shortcodes.
- **Verification**: Added `tests/test_v514_image_gallery_imgbb.py` (5 tests) and verified all 361 tests across 73 modules (zero AST/CC/CSRF/security violations).

## V513 / PKG181 (2026-12-24)
- **Coherency & Clean-Code Audit Remediation:**
  - Deduplicated `extract_youtube_video_id()` in `src/services/svc_media.py` to re-export the hardened `src.domain.dom_videos.extract_youtube_video_id` implementation and dropped unused `parse_qs` import and duplicate regex/host constants.
  - Refactored `src/web/blueprints/bp_editorial.py:_render_page_form()` (`_build_page_form_options()`) and `src/web/blueprints/bp_video_hub.py:_render_video_editor_form()` (`_build_video_editor_selects()`) from `CC=20` down below `CC=15`.
  - Tokenized the 6 remaining literal hex colors in `resources/themes/default/styles/components.css` (`var(--accent-red)`, `var(--accent-red-fg)`, `var(--overlay-bg)`) and `resources/themes/default/styles/skeletons/05_home_widgets.css` (`var(--accent-red-fg)`).
  - Replaced the 3 `innerHTML = ""` container clears in `resources/scripts/admin-shell.js` with `.replaceChildren()`.

## V512 / PKG180 (2026-12-24)
- **Wave 1 Silent-Failure Observability & Atomic Rollback Remediation:**
  - Added `LOGGER.warning(...)` across all 10 JSON decode fallback sites (`dom_videos.py`, `dom_projects.py`, `dom_home_widgets.py`, `dom_widgets.py`, `svc_build_feeds.py`, `svc_documents.py`, `bp_editorial.py`).
  - Added confinement-skip warnings in `svc_build_assets.py` for dropped assets and favicons.
  - Added `unresolved_sink` tracking in `expand_video_shortcodes()` (`dom_videos.py`) and Stage 4 build-log warnings (`svc_site_builder.py`) for dangling or private `[[video:<slug>]]` shortcodes.
  - Upgraded `upload_project_media()` rollback restoration (`svc_projects.py`) to `write_bytes_atomic()`.
  - Added `media_asset_warning` reporting in `svc_videos.py` and error flash propagation in `bp_video_hub.py` on partial dual-store writes.
  - Added `OSError` warnings in `inf_db_105.py` cache stat checks and `svc_lifecycle.py` lock release reads.
  - Added `tests/test_v512_wave1_observability.py` (5 regression tests); full suite now 356 tests.

## V511 / PKG179 (2026-12-24)
- Video Hub V511: top main video hero (Latest or Featured) with 2x2 paginated grid below, public /videos/ feed disable/hide toggle, per-video Public/Unlisted/Private visibility, [[video:slug]] cross-page embeds, and compact Featured Video attachment on Editorial posts.

## V510 / PKG178 - Video Hub Opened: YouTube, Direct & X/Twitter Imports with Tabbed Video Pages (2026-12-24)

- **Versioned_UUID:** `72cb7419-d566-4fb8-a650-89eacdb82e29`
- **Scope Opened (`AGENTS.md`):** Explicitly opened `videos` (`video_hub` / `ExternalMedia` / `bp_video_hub.py`) alongside `editorial`, `documents`, and `projects`.
- **Tier 3 Video Domain Engine (`src/domain/dom_videos.py`):** Added YouTube ID extraction (`youtube-nocookie.com/embed/<id>`), Direct Video (local `MediaAsset` or HTTPS URL -> HTML5 `<video controls>`), and X/Twitter status link normalization (`x.com/<handle>/status/<id>` -> zero-tracking static video card), plus tag normalization, auto-description generator, and optional Description/Transcript/Details tab switcher renderer.
- **Tier 4 Video Service (`src/services/svc_videos.py`):** Added `VideoHubService` managing `ExternalMedia` CRUD, BEJSON 105a `ContentBody` metadata persistence, source/tag filtering, and `MediaPlaylist` CRUD.
- **Tier 5 Admin UI (`src/web/blueprints/bp_video_hub.py`):** Added three dedicated source-type import cards (YouTube, Direct Video, X/Twitter), `/videos/new`, `/videos/edit/<record_uuid>`, `/videos/delete/<record_uuid>`, and `/videos/playlists/delete/<record_uuid>` with optional tab checkboxes (`Enable Description Tab`, `Auto-Generate Description if Blank`, `Enable Transcript Tab`, `Enable Details & Source Tab`) and zero `<input type="file">` controls.
- **Static Build (`VideoHubRenderer` & `video_hub/page.html`):** Compiled dedicated `/videos/<slug>/index.html` pages with player, source badge, tag pills, and accessible `becss-site.js` tabbed Description/Transcript/Details panels.
- **Regression Gate:** Added `tests/test_v510_video_hub.py` (`70` unittest modules / `344` discovered tests).

## V509 / PKG177 - Hostile Audit Hygiene Remediation (2026-12-22)

- **Versioned_UUID:** `03e96a43-4b88-4ab8-bcfd-2a04d0035925`
- **Lifecycle Cleanup (`src/services/svc_lifecycle.py`):** Removed redundant no-op self-assignment `RESET_BACKUP_DIRNAME = RESET_BACKUP_DIRNAME` left over from V507.
- **CLI Stderr Deduplication (`cms_run.py`):** Removed duplicate `print(notice, file=sys.stderr)` after `LOGGER.warning(notice)` when `configure_logging(..., enable_stream=True)` is active.
- **Error Log Correlation Deduplication (`src/web/app.py`):** Removed redundant inline `req_id=%s slot=%s` placeholders from `_log_error()` and `_handle_unexpected_error()` now that `inf_logging._ContextFilter` injects `req=<id> slot=<slot>` automatically.
- **README Architecture Parity (`README.md`):** Updated live module and route counts (`14 dom_*.py modules`, `7 app-level endpoints`, `105 total routes`).
- **Regression Gate:** Added `tests/test_v509_hostile_audit_fixes.py` (`69` unittest modules / `338` discovered tests).

## V508 / PKG176 - Self-Describing Variable Name Remediation (Categories A-D) (2026-12-21)

- **Versioned_UUID:** `e052f49b-d9b1-4d1f-8d3f-93a645c3f367`
- **Category A (`cms_cli.py`):** Renamed all 13 two-character subparser variables (`pl`, `pg`, `pc`, `pu`, `pd`, `ml`, `mu`, `md`, `dl`, `dg`, `di`, `dk`, `dd`) and 9 single-letter-prefixed subparser variables (`p_build`, `p_prev`, `p_dep`, `p_rst`, `p_lint`, `p_pages`, `p_media`, `p_docs`, `p_projects`) to full descriptive `*_parser` names.
- **Category B (`resources/scripts/becss-site.js`):** Replaced non-index single-letter JS variables (`q`, `k`, `b`, `p`, `t`) with `queryText`, `buttonIdx`, `barIdx`, `panelIdx`, and `tabIdx`.
- **Category C (`src/`):** Replaced cryptic 2-character locals (`ch` -> `char`, `st` -> `manifest_stat`/`file_stat`, `pk` -> `primary_key`, `fd` -> `file_descriptor`, `fp` -> `response_stream`).
- **Category D (`src/`):** Replaced single-letter-prefixed locals (`b_title`/`b_body`/`b_date`, `b_key`/`b_val`, `p_item`, `d_dir`/`b_dir`, `w_key`/`w_spec`) with full domain nouns.
- **Regression Gate:** Added `tests/test_v508_descriptive_var_names.py` (`68` unittest modules / `334` discovered tests).

## V507 / PKG175 - Cohesion Audit & Top-3 Weakest Parts Remediation (COH-01..COH-03) (2026-12-21)

- **Versioned_UUID:** `f0ce5aad-ab5d-4834-9c87-89b1818d2858`
- **COH-01 (God-Module Decomposition):** Extracted `BuildContext`/`TAXONOMY_SKELETONS`/shared render helpers into `src/domain/dom_render_context.py` and isolated the 604-line `PortfolioRenderer` into `src/domain/dom_portfolio_renderer.py` (re-exported via `src/domain/dom_strategy_renderers.py` `__all__` for 100% backward compatibility), reducing `dom_strategy_renderers.py` from `1,389` lines to `671` lines with zero circular imports.
- **COH-02 (Zero Private Cross-Module Imports):** Promoted 7 cross-module private (`_`) helpers to public contracts (`RESET_BACKUP_DIRNAME`, `stash_for_reset`, `restore_from_stash`, `prune_reset_backups` in `svc_lifecycle.py`; `validate_media_upload` in `svc_media.py`; `safe_local_redirect_target` in `ui_components.py`; `resolve_admin_token` in `inf_web_shell.py`) and updated all production callers (`svc_snapshot.py`, `svc_projects.py`, `app.py`, `cms_run.py`).
- **COH-03 (Tier 5 -> Tier 1 Bypass Removal & CC Headroom):** Moved E-Book staging/compilation orchestration (`compile_ebook_for_slot`) into Tier 4 `src/services/svc_documents.py` and MTV catalog lookup (`list_mtv_archetypes`) into Tier 4 `src/services/svc_lifecycle.py`, eliminating all direct `src.lib` / `lib_bejson_*` imports from Tier 5 blueprints; refactored `svc_import.py:batch_import_html_pages` (CC `20` -> `7`) and `bp_editorial.py:_filter_page_records` (CC `19` -> `6`).
- **Regression Suite:** Added `tests/test_v507_cohesion_remediation.py` enforcing all 3 architectural invariants (`67` unittest modules / `331` discovered tests).

## V506 / PKG174 - Audit #13 Logging, Observability & Diagnostics Remediation (OBS-01..OBS-08) (2026-12-21)

- **Versioned_UUID:** `29562db9-a224-4150-8070-97e2f79a690a`
- **OBS-01 & OBS-08 (`src/infra/inf_logging.py`):** Switched log formatter converter to `time.gmtime` so `Z` timestamps are genuine UTC, added `contextvars`-backed `req_id` and `slot` log correlation (`set_log_context()` / `reset_log_context()` / `_ContextFilter`), and set `pkg_logger.propagate = False`.
- **OBS-02 (`src/web/app.py`):** Added `GET /ready` operational readiness probe checking active slot manifest readability, `tmp/` writability, recovery mode, and active operation lock state (HTTP `200` when ready, `503` when degraded), while preserving `GET /health`.
- **OBS-03 (`src/web/app.py`):** Added per-request `X-Response-Time-Ms` latency headers, request-scoped `req_id`/`slot` log context binding, and structured warning/error access logs for slow (`>= 500ms`) and 4xx/5xx non-static responses.
- **OBS-04 (`src/services/svc_site_builder.py`):** Added structured `LOGGER.info` build start/completion telemetry (`slot`, `ok`, `duration_ms`, `pages`, `pruned`) and `LOGGER.warning` Stage 1 / Stage 8 abort telemetry.
- **OBS-05 & OBS-07 (`src/services/svc_file_picker.py`, `src/infra/inf_db_105.py`):** Aggregated forbidden picker root skips into a single `LOGGER.debug` summary, aggregated entity stat failures into one summary `LOGGER.warning`, and sanitized `_scan_directory_entries()` `OSError` logs to exception class + `errno` without raw absolute server paths.
- **OBS-06 (`cms_run.py`, `cms_cli.py`):** Logged startup bind refusals and wildcard notices to the structured logger alongside stderr in `cms_run.py` and initialized file logging (`enable_stream=False`) with `cli:<command>` context in `cms_cli.py`.
- **OBS-08 (`src/infra/inf_version.py`, `src/web/app.py`, `src/services/svc_site_registry.py`):** Added diagnostic logs on version manifest fallback, local IP probe failures, and slot manifest stat failures.
- **Regression Suite:** Added `tests/test_v506_observability_diagnostics.py` and registered `/ready` in `tests/test_phase4_admin_app.py` (`66` unittest modules / `327` discovered tests).

## V505 / PKG173 - Editable Video Embed Host Allowlist (2026-12-21)

- **Versioned_UUID:** `1d9297a0-dec4-484f-8b4a-05d4bec189ff`
- **Expanded Built-In Video Hosts (`src/domain/dom_security.py`):** Added `rumble.com`, `odysee.com`, `player.twitch.tv`, and `dailymotion.com` (`geo.dailymotion.com`) alongside YouTube, `youtube-nocookie.com`, and Vimeo.
- **Editable `/system` SiteConfig Field (`src/web/blueprints/bp_system.py`, `src/domain/dom_strategy_renderers.py`):** Added `video_embed_hosts` (`normalize_video_embed_hosts()`) in `/system` Global SiteConfig and passed per-site extra hosts into project and Video Hub iframe renderers.

## V504 / PKG172 - Security & Privacy Polish Wave (2026-12-21)

- **Versioned_UUID:** `73a4ae0e-aca5-4d78-9eac-65572c459574`
- **Browser `/login` & `/logout` Session Auth (`src/infra/inf_web_shell.py`, `src/web/app.py`):** Added `/login` (GET/POST) and `/logout` (POST) routes exchanging `INTEGRITY_CMS_ADMIN_TOKEN` into an HMAC-SHA256 session marker with `AuthRateLimiter`, CSRF token rotation, and automatic browser redirect while preserving `401` for API clients.
- **Session-Backed Flash Messages (`src/infra/inf_web_shell.py`, `src/web/ui_components.py`):** Replaced `?msg=` / `?level=` query-string redirects with signed Flask session storage (`set_session_flash()` / `pop_session_flash()`), ignoring untrusted URL query-string flash banners.
- **Opt-In Media EXIF/GPS Stripping (`src/services/svc_media.py`, `src/domain/dom_security.py`, `src/web/blueprints/bp_system.py`):** Added `strip_raster_exif_bytes()` (orientation-safe via `ImageOps.exif_transpose()` with clean metadata stripping) and the `strip_exif_on_upload` SiteConfig setting in `/system`.
- **Video Embed Host Allowlist (`src/domain/dom_security.py`):** Restricted `sanitize_embed_url()` to `ALLOWED_VIDEO_EMBED_HOSTS` (YouTube, `youtube-nocookie.com`, Vimeo) with optional `INTEGRITY_CMS_EMBED_HOSTS` extension.
- **Regression Suite:** Added `tests/test_v504_security_privacy_polish.py` (`65` unittest modules / `319` discovered tests).

## V503 / PKG171 - File Picker Red-Team Audit Remediation (FP-01..FP-05) (2026-12-20)

- **Versioned_UUID:** `7d7af07c-122a-4d91-8057-6e10f9d21bfc`
- **FP-01 (High - Root Scope & System Root Denylist):** Removed broad catch-all default roots (`home`, `android_shared`, `project`) from `src/services/svc_file_picker.py` (keeping scoped media folders plus `imports/`), blocked sensitive OS subtrees (`/`, `/etc`, `/proc`, `/sys`, `/dev`, `/boot`, `/root`, `/apex`, `/odm`, `/system`, `/vendor`) even when passed via `INTEGRITY_CMS_PICKER_ROOTS`, and expanded denied filenames/extensions (`credentials.json`, `secrets.json`, `bejson_project.json`, `config.105a.bejson`, `.db`, `.sqlite`, `.sqlite3`, `.keystore`, `.jks`).
- **FP-02 (High - Atomic Regular-File Reads):** Added `_open_regular_file_bytes()` using `os.open(..., O_RDONLY | O_NOFOLLOW | O_NONBLOCK)` and `stat.S_ISREG(os.fstat(fd).st_mode)` in `resolve_picker_token()` and `generate_picker_thumbnail()`, closing TOCTOU symlink-swap windows and preventing FIFO/device worker hangs.
- **FP-03 (Medium - `/media/files` Loop & Path Leak Fix):** Rendered an inline empty/error state card on `GET /media/files` when no whitelisted roots are available (preventing infinite 302 redirect loops) and replaced raw `OSError` strings in `_scan_directory_entries()` with generic client-safe errors while logging details server-side.
- **FP-04 (Medium - Bounded Android RAM Scan & Thumbnail Hardening):** Switched `_scan_directory_entries()` to streaming `with os.scandir(...)` capped at `_MAX_SCAN_ENTRIES = 2000` / `_MAX_LIST_ITEMS = 500` with a `truncated` flag, caught `Image.DecompressionBombError`, persisted thumbnails atomically via `NamedTemporaryFile` + `os.replace()`, and set `Cache-Control: no-store` on `/media/fs-picker/thumb`.
- **FP-05 (Low - Input Length Caps & Truncation Notices):** Added length limits for `root`, `path`, `accept`, and `q` parameters and surfaced truncation notices in both `/media/files` and the inline picker modal (`resources/scripts/admin-shell.js`).
- **Regression Suite:** Expanded `tests/test_v501_server_file_picker.py` with full FP-01..FP-05 coverage (`64` unittest modules / `315` discovered tests).

## V502 / PKG170 - Built-In Server-Rendered File Browser (/media/files) (2026-12-20)

- **Versioned_UUID:** `885d8635-7337-4270-89b7-4811f26eacfa`
- **Built-In Admin File Browser (`GET /media/files`):** Added a dedicated server-rendered File Browser page linked in the Admin sidebar under Assets & Site (`src/infra/inf_web_shell.py`, `src/web/blueprints/bp_media.py`) with clickable root tabs, breadcrumbs, folder navigation links, filename filtering, server-generated WebP thumbnails, and one-click CSRF-protected Import to Media buttons.
- **Zero Browser File System API Guarantee:** Verified zero `showOpenFilePicker`, `showDirectoryPicker`, `showSaveFilePicker`, `webkitdirectory`, or `<input type="file">` usage anywhere in `src/` or `resources/scripts/` (`64` unittest modules / `314` discovered tests).

## V501 / PKG169 - Server-Side Root-Whitelisted File Picker (#15 / B-09 / R-17) (2026-12-20)

- **Versioned_UUID:** `90928cbd-b704-42f6-8a30-0cb22a4327f7`
- **Android / Termux Foreground-Safe File Selection:** Replaced every native `<input type="file">` control across all 6 admin upload blueprints (`bp_media.py`, `bp_editorial.py`, `bp_docs.py`, `bp_portfolio.py`, `bp_apps.py`, `bp_system.py`) with a reusable Flask-backed inline modal file browser (`render_server_file_picker()`), keeping the browser and Flask server in the foreground so Android LMK never kills Termux when importing images or documents.
- **Tier 4 Service (`src/services/svc_file_picker.py`):** Implemented root-whitelisted directory browsing (`INTEGRITY_CMS_PICKER_ROOTS` override + Android `/storage/emulated/0/{Download,DCIM,Pictures,Documents}` and Desktop defaults), strict `resolve_confined()` path confinement, symlink rejection, secret-directory/file denylist (`.ssh`, `.git`, `storage`, `.env`, `*.key`, `*.pem`, dotfiles), extension/search filtering, and a pruned `200`-file WebP thumbnail cache.
- **API & Upload Parity (`bp_media.py`, `src/web/ui_components.py`):** Added `GET /media/fs-picker/list` and `GET /media/fs-picker/thumb` (sandboxed `image/webp`), plus `extract_single_upload()` and `extract_multi_uploads()` accepting both server-picked `*_picked` tokens and multipart `request.files` with bounded byte reads.
- **Frontend Modal (`resources/scripts/admin-shell.js`, `admin-shell.css`):** Added CSP-compliant `initServerFilePicker()` supporting root switcher pills, breadcrumbs, filename search, lazy image thumbnails, single-tap and multi-select modes, and tokenized BECSS modal styling (`--z-modal`).
- **Regression Suite:** Added `tests/test_v501_server_file_picker.py` (`64` unittest modules / `313` discovered tests).

## V500 / PKG168 - Red-Team Security Audit & Remediation (2026-12-20)

- **Versioned_UUID:** `4cca0d0e-e8df-427f-af9b-740c880f35b1`
- **RT-01 (High - Shell Command Injection in Copy Clone Command):** Hardened `build_git_clone_command()` in `src/domain/dom_projects.py` with strict RFC hostname validation, port validation, path allowlist (`^/[A-Za-z0-9._/~-]+$`), traversal rejection (`..`), and rejection of embedded credentials, queries, fragments, and shell metacharacters.
- **RT-02 (High - Protocol-Relative Backslash Redirect, DEL Control Char & Credential URLs):** Hardened `sanitize_url()` and `sanitize_embed_url()` in `src/domain/dom_security.py` to reject DEL (`0x7f`), backslash-based protocol-relative redirects (`/\evil.com`, `\evil.com`), and embedded authority credentials (`user:pass@host`).
- **RT-03 (High - Static Build Symlink Traversal & Unconfined Favicon Path):** Replaced `shutil.copytree(..., symlinks=False)` in `src/services/svc_build_assets.py` with `_copy_tree_confined_no_symlinks()` (using `os.walk(..., followlinks=False)` and `resolve_confined()`), enforced `resolve_confined()` on `favicon.ico` lookup, and hardened `_iter_slot_files()` in `src/services/svc_snapshot.py` against symlinked subdirectories.
- **RT-04 (Medium - Bounded Project Upload Read & Attachment Enforcement):** Bounded `projects_media_upload()` in `src/web/blueprints/bp_portfolio.py` to `read(limit + 1)` (`512 KB` README / `10 MiB` raster) and enforced `as_attachment=True` in `projects_media_serve()` for any non-raster, non-README extension.
- **RT-05 (Medium - Open Redirect Defense-in-Depth):** Added `_safe_local_redirect_target()` guard to `redirect_with_flash()` in `src/web/ui_components.py` so flash redirects are strictly confined to local paths.
- **Regression Suite:** Added `tests/test_v500_red_team_remediation.py` (`5` adversarial exploit tests; `63` unittest modules / `310` discovered tests).

## V499 / PKG167 (2026-12-20) - Projects Integration Remediation (P1-P4) & Copy Clone Repo Command

- **Project Lifecycle Status (`src/domain/dom_schema_105.py`, `src/domain/dom_projects.py`, `src/services/svc_projects.py`, `src/web/blueprints/bp_portfolio.py`, `src/services/svc_site_builder.py`):** Added `project_status` (`published` / `draft` / `archived`, legacy blank = published) and `project_created_at` stamping on creation; excluded draft/archived projects from public hubs, `/projects/index.html`, staged project media, and homepage widgets; added Status selector and table column in `/projects`.
- **Headless CLI Parity (`cms_cli.py`, `src/services/svc_cli_crud.py`):** Added `cms_cli.py projects list|get|create|update|delete` (reusing `ProjectService`) and `--project <slug-or-uuid>` on `cms_cli.py pages create|update`.
- **Homepage Project Widgets (`src/domain/dom_home_widgets.py`, `src/web/blueprints/bp_home_editor.py`):** Registered `featured_projects` widget (`8x3` / `4x4`), filtered project widgets to published projects, and replaced free-text `project_slug` inputs with a live `<select>` (`project_select`) dropdown in `/home-editor`.
- **Relational Docs, Bulletins & Sitemap `lastmod` (`src/domain/dom_schema_105.py`, `src/web/blueprints/bp_docs.py`, `src/web/blueprints/bp_bulletins.py`, `src/domain/dom_strategy_renderers.py`, `src/services/svc_site_builder.py`):** Added `doc_project_uuid_fk` and `bulletin_project_uuid_fk` (`on_delete="null"`), exposed Linked Project selectors in `/docs-admin` and `/bulletins`, rendered bound docs and bulletins on project hubs, and emitted `<lastmod>` for published project hubs and sub-pages in `sitemap.xml`.
- **Copy Clone Repo Command (`src/domain/dom_projects.py`, `src/domain/dom_strategy_renderers.py`, `resources/scripts/becss-site.js`, `resources/themes/default/styles/skeletons/03_prose_docs_tables.css`):** Added CSP-safe `git clone <url>` bar with Copy button (`data-copy-text`, clipboard API + fallback) in project banners and GitHub repo widgets whenever a repository link is configured.
- **Tests & Contract Sync (`tests/test_v499_projects_integration.py`, `tests/test_current_state_contract.py`):** Updated `test_w06` to validate unique monotonic `(version, package_version)` pairs and added 4 regression tests covering all P1-P4 remediations and the copy-clone button (`62` modules / `305` discovered tests).

## V498 / PKG166 (2026-12-20) - DST Fallback Test, Mobile Topbar Clipping Fix & README Visual Tour

- **US Pacific DST Fallback & Boundary Test (`src/infra/inf_time.py`, `tests/test_v486_timestamp_standards.py`):** Added `_USPacificTZFallback` (`_nth_sunday` post-2007 US DST rule) when `ZoneInfo("America/Los_Angeles")` is unavailable, plus `test_us_pacific_tz_fallback_dst_boundaries()` covering winter PST, March spring-forward, April/July PDT, and November fall-back boundaries.
- **Mobile Topbar Title Clipping Fix (`resources/themes/default/styles/skeletons/00_base_chrome.css`):** Added `min-width: 0` on `.becss-topbar__brand` and a `@media (max-width: 480px)` rule tightening topbar gaps, padding, and brand font size/tracking so longer site titles fit cleanly on `360px` mobile portrait screens.
- **Runtime Storage Hygiene (`.gitignore`):** Ignored `storage/internal*/` and `storage/site_registry/` and untracked runtime state from git.
- **README & Visual Tour (`README.md`, `images/`):** Rewrote `README.md` with V498 ground-truth architecture (17 `site_master` entities, 99 routes across 15 CMS + 3 `/mtv` blueprints, CLI CRUD subcommands, 61 test modules / 301 tests) and embedded 8 aspect-ratio-scaled 420p Playwright screenshots.

## V498 / PKG165 (2026-12-20) - Re-vendor libraries_105 V5.9.25 / PKG167 (Release 320)

- **Vendored Library Refresh (`src/lib/libraries_105/Lib_PY/`):** Cleanly replaced `Lib_PY/__init__.py` and all 8 vendored families (`AI_Core`, `Core`, `EBook`, `Graphics`, `IntegrityCMS`, `Standards`, `Tax_Scaffolds`, `Taxonomies`) from `libraries_105` V5.9.25 / PKG167 (`Versioned_UUID: b0e19d8a-98bd-4425-bd66-029560c832d1`, Release 320) - `191` files total (`+7` added, `-2` removed, `40` modified across `AI_Core`, `Core`, `EBook`, `Graphics`, `IntegrityCMS`, and `Standards`).
- **Verification:** Confirmed zero compatibility regressions across all 300 unit tests, `cms_cli.py lint`, and `cms_cli.py build`.

## V497 / PKG164 (2026-12-20) - Audit #04 Code Quality & Static Hygiene Remediations

- **Dead Import Removal (`src/domain/dom_card_renderer.py`, `src/services/svc_site_builder.py`, `src/services/svc_projects.py`):** Removed all 3 dead imports (`PACIFIC_TZ`, `ASSET_REF_RE`, `CATEGORY_FEED_PAGE_SIZE`) plus post-refactor unused imports while preserving verified re-exports (`MFDBCoreError`, `TAXONOMY_SKELETONS`).
- **Complexity & Nesting Reduction (`src/services/svc_media.py`, `src/services/svc_site_builder.py`, `src/web/blueprints/bp_docs.py`, `src/infra/inf_db_105.py`, `src/infra/inf_logging.py`, `src/services/svc_lifecycle.py`, `src/services/svc_build_assets.py`, `src/services/svc_documents.py`, `src/domain/dom_widgets.py`, `src/web/blueprints/bp_system.py`):** Decomposed `audit_orphan_assets()` (`CC=21 -> <=10`), `build()` (`CC=20 / 101 LOC -> <=12`), and `docs_batch_import()` (`CC=17 -> <=10`) and flattened genuine 4-level nesting across Tier 2-5 modules.
- **Shared Helpers & Named Constants (`src/domain/dom_security.py`, `src/infra/inf_paths.py`, `src/domain/dom_strategy_renderers.py`, `src/services/svc_documents.py`, `src/services/svc_media.py`, `src/services/svc_projects.py`, `src/web/blueprints/bp_publisher.py`, `src/web/blueprints/bp_system.py`):** Consolidated duplicate byte-size formatting into `format_byte_size()`, atomic `.part` writes into `write_bytes_atomic()`, and spooled ZIP caps into `ZIP_SPOOL_MAX_BYTES`.
- **Public Type Annotations (`src/services/svc_github.py`, `src/services/svc_preview_server.py`, Blueprints & Services):** Added missing parameter annotations on overridden methods (`redirect_request`, `list_directory`) and return annotations across all 92 public functions lacking them.
- **Regression Coverage:** Added `tests/test_v497_code_quality_remediation.py` and logged Audit #04 in `dev/audit-report-v492.md`.

## V496 / PKG163 (2026-12-20) - Audit #07 Error Handling & Resilience Remediations

- **Narrowed Bulletin Load Guard (`src/services/svc_site_builder.py`):** Replaced bare `except Exception: bulletins = []` with `(FileNotFoundError, KeyError)` plus a server warning so corrupt BEJSON or MFDB read failures abort the build instead of silently wiping bulletins.
- **GitHub API Retry/Backoff & Error Sanitization (`src/services/svc_github.py`):** Added bounded 3-attempt retry with exponential backoff (respecting `Retry-After` capped at 5s) for transient `429`/`5xx`/timeout errors and sanitized caller-facing error messages while logging full diagnostics server-side.
- **Snapshot & Preview/Cloudflare Error Hygiene (`src/web/blueprints/bp_system.py`, `src/services/svc_preview_server.py`, `src/services/svc_cloudflare.py`):** Separated user-facing `ValueError` validation messages from `(OSError, RuntimeError)` storage faults with `LOGGER.error(..., exc_info=exc)` logging, sanitized preview bind/browser launch errors, and caught `OSError` around `wrangler` `subprocess.run()`.
- **Atomic E-Book & Media Writes (`src/web/blueprints/bp_docs.py`, `src/services/svc_projects.py`, `src/services/svc_media.py`, `src/infra/inf_db_105.py`):** Added staged atomic directory swap for e-book compilation plus `is_published_status()` filtering, `.part` cleanup on write failures, project media rollback on DB update failure, and sentinel stat logging in `_site_master_mtime_sig()`.
- **Regression Coverage:** Added `tests/test_v496_error_resilience_remediation.py` (8 tests) and logged Audit #07 in `dev/audit-report-v492.md`.

## V495 / PKG162 (2026-12-20) - Audit #26 State Machine & Workflow Transition Remediation
- Added canonical status sets (`VALID_PAGE_STATUSES`, `VALID_DOC_STATUSES`, `VALID_BULLETIN_STATUSES`) and `is_published_status()` in `src/domain/dom_security.py`, eliminating the split-brain empty-status default across `svc_site_builder.py`, `dom_strategy_renderers.py`, `dom_home_widgets.py`, and `svc_build_feeds.py`.
- Enforced status enum validation in `EntityCRUDService._normalize_payload()` (plus default `page_status = "draft"` on `PageRecord` create) and replaced silent invalid-status coercion to `"published"` in `bp_bulletins.py` and `bp_docs.py` with explicit errors.
- Guarded `POST /editorial/status/<uuid>` (`bp_editorial.py`) with an explicit transition map so `archived` records unarchive to `draft` instead of jumping directly to `published`.
- Hardened multi-step workflow atomicity: `SiteRegistryService.configure_build_mode()` rolls back `build_mode`/`external_build_root` if slot switch fails; `StandaloneAppService.delete_app()` stashes `app_dir` under `write_lock()` before DB delete with rollback; `EntityCRUDService.update_record()` writes content body before metadata; `factory_reset()` removes `builds_dir` only after `bootstrap_cms()` + parity verify succeed; and `StaticSiteBuilder.build()` recovers `.build_prev_*` if `builds_dir` is missing after a crashed promotion.
- Added `tests/test_v495_state_machine_remediation.py` and logged Audit #26 results in `dev/audit-report-v492.md`.

## V494 / PKG161 (2026-12-20) - Audit #06 Memory & Resource Leak Remediation
- Converted `_ENTITY_READ_CACHE` and `_VERIFY_CACHE` in `src/infra/inf_db_105.py` to bounded `OrderedDict` LRU caches (`128` entity entries / `32` verify entries), added `clear_db_caches(manifest_path=None)`, and wired eviction into `factory_reset()` (`svc_lifecycle.py`) and `restore_slot_snapshot()` (`svc_snapshot.py`).
- Fixed `src/web/blueprints/bp_system.py` snapshot restore lookup from `"CMS_PREVIEW_MANAGER"` to `"PREVIEW_MANAGER"` so live preview server sockets and threads are cleanly stopped before wiping `builds_dir`.
- Added a weakref-backed `atexit` shutdown hook to `PreviewServerManager.start()` (`src/services/svc_preview_server.py`) and replaced unreaped `subprocess.Popen` for `am start` with `subprocess.run(..., timeout=5, check=False)`.
- Wrapped derived Pillow `Image` objects in `with` / `try-finally` blocks in `src/services/svc_media.py` (`generate_thumbnail`, `replace_favicon`, `swap_default_backdrop`) and guarded raw `fd` cleanup on `os.fdopen` failure in `src/infra/inf_secrets.py`.
- Added `tests/test_v494_resource_leak_remediation.py` and logged Audit #06 results in `dev/audit-report-v492.md`.

## V493 / PKG160 (2026-12-20) - Dead Code, Concurrency & Locking, and Performance / I/O Remediation
- **Audit #17 (Dead Code, Bloat & Redundancy):**
  - Removed unreferenced `render_card()` helper from `src/web/ui_components.py` and dead `CMSPaths.mfdb_root` property from `src/infra/inf_paths.py`.
  - Deleted 4 obsolete legacy 104a schema directories (`blueprints/{editorial,documentation,portfolio,video_hub}/schemas/`, 16 `.bejson` files) while keeping all `blueprint_manifest.bejson` files intact.
  - Consolidated duplicated filename-stem sanitization into `sanitize_filename_stem()` in `src/domain/dom_security.py` and wired it across `svc_media.py` and `svc_projects.py`.
- **Audit #08 (Concurrency, Locking & Race Conditions):**
  - Fixed same-thread cross-instance `DB105Gateway.write_lock()` self-deadlock by migrating lock depth tracking to a module-level `threading.local()` keyed by resolved lock path.
  - Fixed stale operation lock unlink TOCTOU in `src/services/svc_lifecycle.py` with inode-verified `_evict_stale_lock_if_unchanged()`.
  - Wrapped `StaticSiteBuilder` Stage 1 verify + Stage 3 snapshot load inside `db.write_lock()` to prevent torn multi-table reads during concurrent writes.
  - Added thread-safe `PreviewServerManager.rebind(new_paths)` under `self._lock` and request-scoped `g.cms_paths` / `g.preview_manager` snapshotting under `CMS_STATE_LOCK` in `src/web/app.py`.
  - Wrapped `MediaService.upload_media()`, `register_external_url()`, and `delete_asset()` in `db.write_lock()` with still-referenced filename protection before unlinking on disk.
- **Performance & I/O Efficiency Audit:**
  - Added thread-safe `(mtime_ns, size)`-keyed read cache (`_ENTITY_READ_CACHE` + `_VERIFY_CACHE`), `O(1)` UUID lookup in `get_record_by_uuid()`, `deep_verify_cached()`, and single-write `batch_update_records()` in `src/infra/inf_db_105.py`.
  - Switched `get_dashboard_summary()` to `db.deep_verify_cached()`, eliminated redundant `PageRecord` reads in `audit_media_integrity()`, eliminated redundant HTML re-reads in `_stage8_lint_outputs()`, and switched `write_build_hash_digest()` to 64 KiB streaming reads.
  - Replaced per-row `update_record()` loops with `batch_update_records()` in `svc_projects.py`, `bp_editorial.py`, `bp_editorial_categories.py`, and `bp_sites.py`.
  - Added `paginate_items()` and `render_pagination_bar()` to `src/web/ui_components.py` and wired pagination into `/bulletins`, `/videos`, and `/media`.
- **Verification:** Added `tests/test_v493_audit_remediation.py`; all unit tests, AST quality checks, and CLI lint/build checks pass cleanly.

## 2026-12-12 - v4.5.2 (V452-PKG117): Pages-Scoped Categories & Standalone Categories Nav Removal
- Added strict scope freeze (no modifying non-page taxonomies/archetypes until pages categories & feeds are verified) and category ownership rule to `AGENTS.md`.
- Removed standalone `Categories` (`categories/index.html`) link from public topbar/drawer navigation and removed detached `categories/index.html` hub emission in `src/services/svc_site_builder.py`.
- Embedded `All` + active `editorial` category pills directly inside `blog/index.html` (`EditorialRenderer`, `skeletons/editorial/feed.html`) and `index.html` (`_render_home_category_bar`), mirroring `BEJSON_CMS`.
- Updated `editorial` category feeds (`category/<slug>/index.html`) to use `Home / Blog / <Category>` breadcrumbs and sibling `editorial` category pills with `is-active` state.
- Left all other taxonomies/archetypes untouched and added `tests/test_v452_pages_scoped_categories.py` (105 tests discovered: 104 passed, 1 skipped).

## 2026-12-12 - v4.5.1 (V451-PKG116): CSS Deep Cohesion Remediation & Stylesheet Skeletization
- Skeletized `resources/themes/default/styles/components.css` into `tokens.css`, 5 modular partials in `resources/themes/default/styles/skeletons/` (`00_base_chrome.css`, `01_layout_headers.css`, `02_cards_grid.css`, `03_prose_docs_tables.css`, `04_media_apps_ads.css`), and a lean `components.css` override layer.
- Extended `src/domain/dom_theme_engine.compose_theme_css()` to compose `tokens.css`, `framework_core_layout.css`, active theme tokens, sorted `skeletons/*.css`, and `components.css` with symlink and path-confinement checks.
- Added canonical BECSS styles for all 5 previously unstyled public template classes (`becss-table`, `becss-doc-toc`, `becss-doc-body`, `becss-prose__body`, `becss-bulletin__body`).
- Eliminated all hardcoded hex colors outside token blocks, raw `z-index` literals, and `!important` across `admin-shell.css` and `skeletons/*.css`, wired `--text-*` and `--space-*` variables, and removed 5 unused `.fw-*` classes from `framework_core_layout.css` (103 tests discovered: 102 passed, 1 skipped).

## 2026-12-12 - v4.5.0 (V450-PKG115): Design Cohesion, CSS Variable Tokenization, & Componentization
- Added 1-at-a-time feed design cadence note and mandatory CSS custom properties / componentization rule to `AGENTS.md`.
- Aligned Admin (`resources/scripts/admin-shell.css`) and Public (`resources/themes/default/styles/components.css`, `dark.css`) dark surface/border/muted tokens (`#060606`, `#0E0E10`, `#161618`, `#242428`, `#3C3C42`, `#8E8E93`, `#DE2626`) and tokenized `--font-sans`, `--font-mono`, and `--space-1..6` variables.
- Upgraded Light Mode text hierarchy in `light.css` and `components.css` from flat `#000000` to 3-tier monochrome (`#000000`, `#27272A`, `#52525B`).
- Replaced all 80 inline `style="..."` attributes across `src/web/blueprints/*.py` with reusable `.icms-*` component/utility classes in `admin-shell.css`.
- Added semantic `<h1 class="becss-page-header__title">{{ SITE_TITLE }}</h1>` to `scaffold_master_index.html` and regression suite `tests/test_v450_cohesion_design_remediation.py` (102 tests discovered: 101 passed, 1 skipped).

## 2026-12-12 - v4.4.9 (V449-PKG114): Page Feed Author Placeholder, Pacific Time YYYY-MM-DD, & Sort Combo Box
- Added `format_pacific_date()` in `src/domain/dom_card_renderer.py` normalizing timestamps to `America/Los_Angeles` (PST/PDT) `YYYY-MM-DD PT` with `0000-00-00` (`data-timestamp="0"`) fallback.
- Extended `render_feed_card()` with `.becss-card__byline` (`Author` placeholder fallback when unassigned, or `AuthorProfile.author_display_name`) and `data-timestamp`, `data-date`, `data-title`, `data-author` attributes.
- Added `.becss-feed-controls` `<select id="becss-feed-sort" data-becss-feed-sort>` with `<option value="0" selected>Timestamp (Newest First)</option>` default plus `timestamp_asc`, `title_asc`, `title_desc`, and `author_asc` across `scaffold_feed.html`, `skeletons/editorial/feed.html`, `scaffold_category_feed.html`, and `scaffold_master_index.html`.
- Wired server-side newest-first ordering and author/timestamp propagation in `EditorialRenderer`, `PortfolioRenderer`, and `StaticSiteBuilder`, plus progressive client-side `initFeedSort()` in `resources/scripts/becss-site.js`.
- Added `tests/test_v449_feed_author_pacific_sort.py` (98 tests discovered: 97 passed, 1 skipped).

## 2026-12-12 - v4.4.8 (V448-PKG113): Media Domain/Type Separation & Page Creation Inline Upload Remediation
- **Schema (`dom_schema_105.py`):** Added `asset_domain`, `asset_media_type`, `asset_role`, `asset_keep_unused`, `asset_assoc_entity`, `asset_assoc_uuid` to `MediaAsset` and `page_og_asset_fk` to `PageRecord`.
- **Media Service (`svc_media.py`):** Enforced strict `assets/<domain>/<filename>` storage (no legacy flat shims), auto-classified `image`/`gif` (including animated WEBP)/`video`/`audio`/`font`/`document`/`diagram`/`archive`, expanded safe allowlist with `.ico`, `.avif`, `.woff2`, `.woff`, `.zip`, scoped SHA-256 dedup by `(hash, domain)`, and added `update_asset_metadata()`.
- **Build & Pruning (`svc_site_builder.py`):** Stage 2 copies domain subdirs and emits `favicon.ico` when a `favicon` role exists; Stage 6 preserves retained domains (`branding`, `seo`, `site`, `theme`, `download`), `asset_is_brand_default`, `asset_keep_unused`, and `asset_assoc_uuid` assets even when unreferenced in HTML; public gallery scoped strictly to `content` images/GIFs.
- **Admin UI (`bp_media.py`, `bp_editorial.py`):** Added `/media` domain/type filters, thumbnail previews, retention pin toggle (`/media/toggle-keep/<uuid>`), nested `/media/asset/<path:fname>` serving; upgraded `/editorial/new` and `/editorial/edit` with `multipart/form-data` inline upload & attach (`featured`, `og`, `companion`), domain-grouped pickers, `page_og_asset_fk`, and unique `(page_type, page_slug)` enforcement.

## 2026-12-12 - v4.4.7 (V447-PKG112): Top 3 Weakest Portions Remediation & libraries_105 PKG160 Two-Way Sync
- **Atomic Staging Build & Swap (`src/services/svc_site_builder.py`):** Stages builds into `.build_staging_<pid>` and promotes live output only after Stage 8 passes with 0 violations, preserving the last known-good site on any build or lint failure.
- **Batch 105 Updates & Unified Lock Scope (`src/infra/inf_db_105.py`, `src/services/svc_entity_crud.py`):** Added re-entrant `DB105Gateway.write_lock()`, delegated `update_record()` to `libraries_105` Core `mfdb_core_update_entity_record_batch_105()`, and added MFDB rollback on body-write `OSError`.
- **Externalized Admin CSS (`resources/scripts/admin-shell.css`, `src/infra/inf_web_shell.py`, `src/web/app.py`):** Extracted ~540 lines of inline `<style>` CSS to a cacheable `/admin-assets/admin.css` route.
- **GitHub Sync Resilience (`src/services/svc_github.py`):** Handled `URLError`, `TimeoutError`, `JSONDecodeError`, and `OSError` gracefully.
- **Two-Way `libraries_105` PKG160 Sync:** Synced updated `Lib_PY/Core` and renamed `Lib_PY/IntegrityCMS` (replacing `Lib_PY/CMS`) with byte-for-byte parity across all 8 vendored families; verified 92 tests (91 passed, 1 skipped).

## 2026-12-05 - Initial Build (Phases 1-6 Complete)
- **Phase 1 (Core 105 Infra & Schema):** Built portable `src/lib/` bridge to `libraries_105` (Release 310), `src/infra/inf_paths.py`, `src/infra/inf_db_105.py` (MFDB v1.40, `ResilientPIDLock`, atomic writes, two-tier `content_bodies/<uuid>.105a.bejson`), `src/infra/inf_secrets.py` (`AIEnvVault`), `src/domain/dom_schema_105.py` (16 Format 105 entities with deterministic RFC 4122 v4 `field_uuid`s and FK `restrict`/`cascade`/`null`), and `src/services/svc_lifecycle.py` (anti-regression `resources/schema_blueprint.105a.bejson` + `409 Conflict` Protected Factory Reset).
- **Phase 2 (19 Tokenized Templates & Dual-Theme BECSS):** Built `resources/styles/{framework_core_layout.css,dark.css,light.css}`, seeded `resources/default_brand_assets/{feed_img_light.webp,feed_img_dark.webp,bejson_brand_3_icon.jpeg}`, tokenized all 13 MTV templates + 6 new CMS templates (0 fluff violations, 0 unreplaced tokens), and built `dom_token_engine.py`, `dom_theme_engine.py`, `dom_card_renderer.py`, and `dom_seo_generator.py`.
- **Phase 3 (Static Site Builder & Headless CLI):** Built `dom_strategy_renderers.py`, `svc_entity_crud.py`, 8-stage `svc_site_builder.py` (with automatic build-asset pruning and fluff/token gate), `svc_preview_server.py`, `svc_cloudflare.py`, and headless `cms_cli.py`.
- **Phase 4 (Unified Admin Flask App):** Built `inf_web_shell.py` (Master Admin Shell, auth & same-origin CSRF guard), `svc_media.py` (SHA-256 dedup, `_thumbs/`, backdrop swapper, `Lib_PY/Graphics` SVG diagram loader), `src/web/app.py` (extending `Lib_PY/CMS/web/Scaffold_Admin_Entry.py`), `cms_run.py`, and core blueprints (`bp_dashboard`, `bp_archetypes`, `bp_editorial`, `bp_media`, `bp_publisher`, `bp_system`).
- **Phase 5 (Full Archetype Suite & 104->105 Importer):** Built `svc_github.py`, `svc_apps.py`, `svc_migrate_104.py` (`bejson_core_upgrade_to_105`), and archetype blueprints (`bp_docs` with `Lib_PY/EBook`, `bp_portfolio`, `bp_video_hub`, `bp_apps`).
- **Phase 6 (Hardening & Release Packaging):** Verified AST tier-isolation (0 Flask imports below Tier 5), 409 lock protection, 23/23 `tests/` + 8/8 `Lib_PY/CMS/tests/test_cms_mtv.py` passing, and packaged `BEJSON_CMS_105.zip`.

## 2026-12-05 - Red-Team Security & Reliability Remediation (All 14 Findings Fixed)
- **F1:** Mounted `Lib_PY/CMS` blueprints under `/mtv` in `src/web/app.py` so `/` is never shadowed; raised `MAX_CONTENT_LENGTH` to 50 MiB; registered `MFDBCoreError` (409), `OperationConflictError` (409), and `ValueError` (400) handlers.
- **F2 & F14:** Added `src/domain/dom_security.py` with 19-template allowlist (`ALLOWED_TEMPLATES`), strict `sanitize_slug()`, confined template loading in `dom_strategy_renderers.py`, confined static writes in `svc_site_builder.py`, and confined e-book staging in `bp_docs.py`.
- **F3 & F4 & F9:** Confined `/system/import-104` to `storage/imports/` and skipped symlinks in `svc_migrate_104.py`; allowlisted `/system/export/<target>` to `{"db", "assets"}` with `POST` and 5-file retention pruning; enforced `ALLOWED_SITE_CONFIG_KEYS` on `POST /system/config`.
- **F5:** Hardened `inf_web_shell.py` with `hmac.compare_digest()`, removed query-string token support, added per-session synchronizer CSRF tokens and CSP headers, and blocked non-loopback `cms_run.py` binds without `BEJSON_CMS_ADMIN_TOKEN`.
- **F6:** Added `sanitize_html()`, `sanitize_url()`, and `sanitize_embed_url()`, switched card fallback to `data-fallback`, and added iframe `sandbox` attributes.
- **F7:** Added ZIP bomb limits (500 files, 50 MiB uncompressed), symlink rejection, chunked extraction, and `entry_file` verification in `svc_apps.py`.
- **F8:** Replaced TOCTOU lock check in `svc_lifecycle.py` with atomic `os.open(..., O_CREAT | O_EXCL | O_WRONLY)`.
- **F10 & F11:** Added `safe_int()` across blueprints and strict GitHub hostname/owner/repo/username regex validation in `svc_github.py`.
- **F12 & F13:** Fixed nested `rel_prefix` for `NAV_LINKS` and `AD_HEADER`/`AD_FOOTER` and wired the remaining 4 templates (`author/`, `gallery/`, `gallery/lightbox/`, `media/`) into `svc_site_builder.py`.
- **Verification:** Added `tests/test_red_team_remediation.py`; `41/41` tests passing (`33/33` CMS + `8/8` `Lib_PY/CMS`).

## 2026-12-05 - AST Code Quality & Refactoring Pass (RF.1-RF.9 Complete)
- **CSS Deduplication:** Extracted 57 shared component rules into `resources/styles/components.css`; reduced `dark.css` and `light.css` to 13-line pure `:root` token files.
- **Overlap Removal:** Centralized `unpack_105_records()` and `get_site_config_map()` in `inf_db_105.py` and `generate_thumbnail()` in `svc_media.py`.
- **Complexity & Nesting Decomposition:** Split `StaticSiteBuilder.build()` (`CC=104` -> 8 stage methods), `migrate_legacy_104_cms()` (`CC=70` -> 6 focused helpers), `StandaloneAppsService.upload_app_bundle()` (nesting `7` -> `<=3`), and `dom_strategy_renderers.py` (`CC<=20`).
- **Cleanups & CSRF:** Removed all 7 unused imports, deleted discarded `build_index` call, narrowed all silent `except Exception` swallows, renamed `_f()` -> `_field_descriptor()`, injected `csrf_input()` into all 31 blueprint `POST` forms, and guarded `record_uuid` form lookups in `bp_dashboard.py`.
- **Verification:** Added `tests/test_ast_code_quality.py`; `46/46` tests passing (`38/38` CMS + `8/8` `Lib_PY/CMS`).

## v4.0.0 — Mobile-First Hamburger BECSS & Dual Tri-Color Palette Overhaul (2026-12-10)
- Cloned `BUILD/v3` to `BUILD/v4` as the isolated v4 workspace.
- Replaced all legacy `.cms-*` selectors and markup with strict BECSS BEM (`becss-<block>__<element>--<modifier>`) across all 19 HTML templates, `dom_card_renderer.py`, `dom_strategy_renderers.py`, `svc_site_builder.py`, and stylesheets.
- Enforced Policy 8.1 zero-curvature geometry (`border-radius: 0px`) and 5 Defensive Overflow Laws across `framework_core_layout.css`, `dark.css`, `light.css`, and `components.css`.
- Implemented mobile-first sticky topbar (`64px`, Z-Layer 4) with hamburger menu trigger, opaque slide-over navigation drawer (`#becss-drawer`), keyboard Escape/backdrop handling, and runtime Light/Dark Tri-Color palette switching (`resources/scripts/becss-site.js` + `localStorage` persistence + live `feed_img_light.webp` / `feed_img_dark.webp` backdrop swap).
- Added `tests/test_v4_becss_mobile_overhaul.py` regression suite (45/45 tests passing, 0 fluff violations, 0 BECSS grammar violations).

## v4.1.0 — Advanced Page, Category & Feed Management (2026-12-11)
- **Advanced Page Management (`src/web/blueprints/bp_editorial.py`):** Added status count filter tabs (`All`, `published`, `draft`, `review`, `archived`), multi-field search/filter (`q`, `category`, `type`, `status`), quick status toggle (`POST /editorial/status/<uuid>`), page duplication as draft (`POST /editorial/duplicate/<uuid>`), instant page preview (`GET /editorial/preview/<uuid>`), and unified full-field page editor exposing `page_type`, `page_status`, `page_template_key`, hierarchical `page_cat_uuid_fk`, `page_author_uuid_fk`, `page_featured_asset_fk`, and `page_project_uuid_fk`.
- **Advanced Category Management (`src/web/blueprints/bp_editorial.py`):** Exposed full `Category` metadata (`cat_description`, `cat_parent_uuid_fk`, `cat_archetype_id`, `cat_order`, `cat_active`), depth-indented category hierarchy table with bound page counts, category editing (`GET/POST /editorial/categories/edit/<uuid>`) with server-side ancestor cycle detection, active/hidden toggle (`POST /editorial/categories/toggle/<uuid>`), and FK-safe deletion (`POST /editorial/categories/delete/<uuid>`).
- **Category Feeds, Pagination & Syndication (`src/services/svc_site_builder.py`, `src/domain/dom_seo_generator.py`):** Added `categories/index.html` directory hub, `cat_order` sorting, published-only filtering, `page/` vs `blog/` URL routing, static pagination (`category/<slug>/page/<n>/index.html`, 12 items/page), and Stage 7 syndication feeds (`feed.xml` RSS 2.0 + `feed.json` JSON Feed 1.1).
- **Verification:** Added `tests/test_v4_advanced_page_category_mgmt.py`; all AST code quality, admin, static build, lint, and Playwright E2E tests passing.

## v4.2.0 - Step 1: Complete IntegrityCMS Rebranding & Sleek Mobile-First Admin Shell (2026-12-11)
- **Complete Rebranding to IntegrityCMS:** Renamed v4 workspace to `IntegrityCMS` and replaced all active `BEJSON_CMS_105` branding across `inf_web_shell.py`, `app.py`, `cms_cli.py`, `cms_run.py`, `config.105a.bejson`, `dom_schema_105.py`, `dom_seo_generator.py`, `inf_db_105.py`, `inf_paths.py`, `svc_github.py`, `svc_lifecycle.py`, `svc_site_builder.py`, `bp_docs.py`, styles/scripts, and `storage/mfdb/site_master/` (preserving `bejson_cms_105:` deterministic UUID seeds and `BEJSON_CMS_ADMIN_TOKEN` env fallback for backward compatibility).
- **Clean Logo-Focused Admin Header (`src/infra/inf_web_shell.py`):** Replaced cluttered multi-chip header with a single-row 56px topbar focused on the geometric isometric Tri-Color `IntegrityCMS` SVG logo mark, hamburger toggle, and `Build` / `Publish` actions. Moved site/theme/integrity telemetry cleanly into the sidebar footer.
- **Hamburger Slide-Over Drawer & Collapsible Desktop Sidebar (`resources/scripts/admin-shell.js`, `src/web/app.py`):** Added CSP-compliant same-origin `/admin-assets/admin.js` driving a mobile off-canvas slide-over drawer (`<= 1024px`, backdrop + Escape + close button) and a persistent collapsible sidebar on desktop (`> 1024px`), plus active-route red left-bar highlighting.
- **Sleek Mobile-Optimized Dashboard (`src/web/blueprints/bp_dashboard.py`):** Replaced generic rounded BEJSON_CMS boxes with zero-curvature Policy 8.1 BECSS styling (`#060606` canvas, `#0C0C0E` surfaces, `#DE2626` accents), a workspace hero bar with quick actions, and a clickable 2-column mobile / 3-column desktop KPI grid.
- **Python 3.11 Compatibility Fix (`src/web/blueprints/bp_editorial.py`):** Removed backslash escapes inside f-string expressions on lines 305 and 570.
- **Verification:** Added `tests/test_step1_integritycms_admin_ui.py` and verified all unit, AST code quality, security, and static build tests pass.

## v4.3.0 - Step 2: Multi-Site Slotted Storage, Site Registry MFDB & Build Configuration (2026-12-11)
- **Slotted Path Architecture (`src/infra/inf_paths.py`, `src/domain/dom_security.py`):** Split `CMSPaths` into CMS-global paths (`storage/site_registry/`, `resources/`, `exports/`) and active-slot paths (`storage/internal1..5/{data,build}` for Internal mode and `<EXTERNAL_BUILD_ROOT>/external1..5/{data,build}` for External mode), with `validate_external_build_root()` guarding against relative, system, and CMS-internal paths.
- **Site Registry MFDB v1.40 (`src/domain/dom_schema_105.py`, `src/services/svc_site_registry.py`):** Added `SiteRegistryConfig` and `SiteSlot` Format 105 entities under `storage/site_registry/105a.mfdb.bejson`, fixed 5-slot provisioning (`internal1`-`internal5` and `external1`-`external5`), automatic legacy `storage/mfdb` + `storage/builds` migration into `storage/internal1/{data,build}`, atomic slot switching with `409 Conflict` lock guard, and automatic `PreviewServerManager` rebinding.
- **Sidebar & Multi-Site Admin UI (`src/infra/inf_web_shell.py`, `src/web/blueprints/bp_sites.py`, `src/web/app.py`):** Added top **Site Manager** sidebar section with embedded active-site combo-box switcher (`/sites`, `/sites/switch`, `/sites/rename`), added **Build** sidebar group containing **Build Configuration** (`/build-config` with Internal/External radio box and `EXTERNAL_BUILD_ROOT` path director) and **Publish & Deploy** moved to the bottom of the **Build** section, and wired `cms_cli.py --site <slot_key>`.
- **Verification:** Added `tests/test_step2_multisite_registry.py`; 56/56 unit, AST code quality, security, and static build tests passing.

## v4.3.1 (V431-PKG101) - Red Team Audit Remediation & Version Bump (2026-12-11)
- **RTA-01:** Hardened `validate_external_build_root()` (`src/domain/dom_security.py`) with system subtree ancestor containment, sensitive dot-dir blocking, and full `cms_root` containment checks.
- **RTA-02:** Added extension allowlist and raster image magic-byte validation in `src/services/svc_media.py`; added `Content-Security-Policy: default-src 'none'; sandbox` and attachment disposition for non-raster assets in `src/web/blueprints/bp_media.py`.
- **RTA-03:** Added `CMS_STATE_LOCK` (`threading.RLock`) in `src/web/app.py` and `src/web/blueprints/bp_sites.py`; replaced non-atomic lock probes in `src/services/svc_site_registry.py` with atomic `acquire_operation_lock()` guards.
- **RTA-04:** Added graceful startup recovery fallback to `internal1` in `SiteRegistryService.bootstrap_registry()` / `resolve_startup_paths()` when external build roots are unmounted or invalid.
- **RTA-05:** Enforced scheme + netloc `Origin`/`Referer` validation and unconditional synchronizer CSRF token checks on session-authenticated mutating requests in `src/infra/inf_web_shell.py`; added `SESSION_COOKIE_HTTPONLY` and `SESSION_COOKIE_SAMESITE='Lax'` in `src/web/app.py`.
- **RTA-06:** Scoped export archives and retention pruning per `site_key` in `src/web/blueprints/bp_system.py`.
- **RTA-07:** Reused `_resolve_admin_token()` in `cms_run.py` to restore legacy `BEJSON_CMS_ADMIN_TOKEN` fallback parity.
- **RTA-08:** Hardened `_safe_next_url()` in `src/web/blueprints/bp_sites.py` to reject backslashes, control characters, and non-empty `scheme`/`netloc`.
- **RTA-09:** Replaced regex `sanitize_html()` with stdlib `HTMLParser` allowlist sanitizer in `src/domain/dom_security.py` and applied render-time sanitization in `/editorial/preview/<record_uuid>`.
- **RTA-10:** Refactored `StandaloneAppsService.upload_app_bundle()` to extract into a temporary staging directory and reject slug collisions without deleting existing app files.
- **Verification:** Added `tests/test_rta_security_hardening.py`; 66/66 unit, AST, and security tests passing.
- **Release Metadata:** Bumped `Project_Version` to `431` (`v4.3.1`) and `Package_Version` to `101` (`Versioned_UUID`: `62497a75-5c85-4cc5-8082-c34d3ce3f6a5`, archive: `IntegrityCMS-V431-PKG101.zip`); synchronized `bejson_project.json` and entrypoint `VERSION`/`RELATIONAL_ID` headers.

## v4.4.0 (V440-PKG102) - Table Scroll, Left-Aligned Actions, Compact Inputs, Taxonomy Skeletons, Build Gates & Chrome Launcher (2026-12-11)
- **Horizontal Table Scroll Containers (`src/infra/inf_web_shell.py`, all 9 table-bearing admin blueprints):** Wrapped all 16 dashboard tables in `.table-scroll` (`overflow-x: auto; max-width: 100%; width: max-content; min-width: 100%`) so wide tables (including Media Library) scroll cleanly inside their container without spilling over or stretching page width.
- **Left-Aligned Row Action Columns (`bp_media.py`, `bp_sites.py`, `bp_editorial.py`, `bp_docs.py`, `bp_portfolio.py`, `bp_video_hub.py`, `bp_apps.py`, `bp_archetypes.py`, `bp_dashboard.py`):** Moved `Actions` to column 1 (leftmost) across all dashboard tables with per-row action buttons wrapped in `.row-actions`.
- **Compact Row Buttons & File Inputs (`src/infra/inf_web_shell.py`):** Tightened `td .btn` / `.row-actions .btn` (`min-height: 0; padding: 2px 7px; font-size: 11px; line-height: 1.15`) to match adjacent row text height and styled `input[type=file]` / `::file-selector-button` so the Media Library "Choose File" button is compact and aligned.
- **Per-Taxonomy Skeleton Subfolders (`resources/templates/skeletons/{editorial,documentation,portfolio,video_hub,apps}/{feed.html,page.html}`, `src/domain/dom_strategy_renderers.py`, `src/services/svc_site_builder.py`, `src/domain/dom_security.py`):** Separated taxonomy feed vs. page skeletons into dedicated subfolders (including a structured TOC + spec table `documentation/feed.html` rather than blog cards) while preserving all 19 flat legacy templates for backward compatibility.
- **Checkbox-Gated Taxonomy Build Inclusion (`src/web/blueprints/bp_sites.py`, `src/services/svc_site_builder.py`):** Added **Taxonomy Build Gates** checkboxes on `/build-config` (`POST /build-config/taxonomies`) toggling `ArchetypeRegistry.arch_enabled`; unchecking excludes that taxonomy's pages, feeds, and nav links from static builds without deleting any MFDB records.
- **Open Browser Button (`src/services/svc_preview_server.py`, `src/web/blueprints/bp_publisher.py`):** Added `PreviewServerManager.open_in_browser()` invoking Android/Termux `am start -a android.intent.action.VIEW -d <url> -n com.android.chrome/com.google.android.apps.chrome.Main` (with desktop `webbrowser.open` fallback) and wired `POST /publish/preview/open` next to the Start/Stop controls on `/publish`.
- **Verification:** Added `tests/test_ui_tables_taxonomies_browser.py`; 71/71 unit, AST code quality, security, and static build tests passing (`Versioned_UUID`: `950f8acb-b423-4418-ad30-9c2401cc1160`).

## v4.4.1 (V441-PKG103) - Unified Theme Bundle Folder Architecture (`resources/themes/default/`) (2026-12-11)
- **Merged Styles & Skeletons into `resources/themes/default/`:** Moved `resources/styles/` and `resources/templates/` (including all 19 flat scaffolds and all 10 per-taxonomy `skeletons/<taxonomy>/{feed,page}.html` files) into `resources/themes/default/{styles,templates}/` so a theme is a single self-contained directory. No additional themes were created.
- **Dynamic Theme Bundle Path Resolution (`src/infra/inf_paths.py`, `src/domain/dom_security.py`, `src/domain/dom_schema_105.py`):** Added `themes_dir`, `theme_dir()`, `theme_styles_dir()`, `theme_templates_dir()`, `list_theme_packs()`, `sanitize_theme_pack()`, and `SiteConfig.theme_pack` (default `"default"`). Existing `paths.styles_dir` and `paths.templates_dir` now resolve cleanly into `resources/themes/default/`.
- **Build Redirection & Dashboard Selector (`src/services/svc_site_builder.py`, `src/web/blueprints/bp_sites.py`):** Redirected Stage 2 CSS composition and Stage 3/4/5 template loading to the active `theme_pack` bundle folder, and added a **Theme Bundle** selector (`POST /build-config/theme-pack`) on `/build-config` that auto-discovers any future theme folder placed under `resources/themes/<name>/`.
- **Verification:** Added `test_theme_bundle_default_folder_and_custom_pack_redirection` to `tests/test_ui_tables_taxonomies_browser.py`; 72/72 tests passing (`Versioned_UUID`: `ff32707c-abb8-44b6-8e8e-0948df300e98`).

## v4.4.2 (V442-PKG104) - Red Team Audit Remediation (RTA-11 through RTA-16) (2026-12-11)
- **RTA-11 (`src/domain/dom_security.py`):** Added missing `Optional` typing import so `typing.get_type_hints(sanitize_theme_pack)` resolves cleanly.
- **RTA-12 (`src/infra/inf_paths.py`, `src/domain/dom_theme_engine.py`):** Hardened `theme_dir()`, `list_theme_packs()`, and `compose_theme_css()` with strict `^[a-z0-9][a-z0-9_-]{0,47}$` validation, symlink rejection, and `resolve().is_relative_to(...)` confinement.
- **RTA-13 (`src/services/svc_site_builder.py`):** Gated home category pills (`_render_home_category_bar`), RSS/JSON syndication feeds (`_build_syndication_items`), and Stage 2 `standalone_apps` copying by `ArchetypeRegistry.arch_enabled` so unchecked taxonomies never leak into built outputs.
- **RTA-14 (`src/services/svc_preview_server.py`, `src/web/blueprints/bp_publisher.py`):** Added `threading.RLock` synchronization across `PreviewServerManager` lifecycle methods, caught `OSError` cleanly without unhandled 500s, and removed raw local binary `"cmd"` path disclosure from JSON responses.
- **RTA-15 (`src/web/blueprints/bp_sites.py`):** Wrapped `POST /build-config/theme-pack` and `POST /build-config/taxonomies` in `CMS_STATE_LOCK` (`_get_state_lock()`).
- **RTA-16 (`src/services/svc_site_builder.py`, `cms_cli.py`):** Removed duplicate `sanitize_theme_pack` import and updated `cms_cli.py lint` to lint the active slot's configured `theme_pack`.
- **Verification:** Added `RTA-11` through `RTA-14` regression tests in `tests/test_rta_security_hardening.py`; 76/76 tests passing (`Versioned_UUID`: `752c23e3-ea60-4578-b1ae-1c77bcf9a43f`).

## v4.4.3 - Cohesion & Variable Naming Audit Remediation (2026-12-12)
- **Cohesive Scroll-Table Helper (`src/infra/inf_web_shell.py`):** Added `render_scroll_table(headers, body_rows_html, empty_message)` and adopted it across `bp_editorial.py`, `bp_sites.py`, `bp_apps.py`, `bp_archetypes.py`, `bp_dashboard.py`, `bp_docs.py`, `bp_media.py`, `bp_portfolio.py`, and `bp_video_hub.py` to remove duplicated `.table-scroll` table markup.
- **Hotspot Decomposition:** Split `DocumentationRenderer.render()` in `src/domain/dom_strategy_renderers.py` into `_spec_badge()`, `_build_toc_html()`, `_render_document_pages()`, `_render_docs_index()`, and `_render_consolidated_ebook()`; decomposed `editorial_index()` and `editorial_categories()` in `src/web/blueprints/bp_editorial.py` into `_build_editorial_status_tabs()`, `_build_editorial_table_rows()`, and `_build_category_table_rows()`; extracted `_render_slot_preview_cards()` from `build_config()` in `src/web/blueprints/bp_sites.py`.
- **Self-Describing Variable Naming:** Eliminated all 34 single-letter local/parameter variables (excluding `_`, `i`, `j`) across `cms_cli.py` and `src/**/*.py`, and expanded cryptic abbreviations (`cfg`, `res`, `mgr`, `val`, `prev_status`, `ext_root`, `int_preview`, `ext_preview`) to clear domain nouns.
- **AST Regression Gate (`tests/test_ast_code_quality.py`):** Added `test_zero_single_letter_local_variables` enforcing 0 single-letter locals across all application modules (`77/77` unit tests passing, 0 lint/fluff/token violations).
- **Release Packaging:** Dual-version bump to `V443-PKG105` (`IntegrityCMS-V443-PKG105.zip`) with refreshed `Versioned_UUID` and entrypoint `RELATIONAL_ID` fingerprints.

## v4.4.4 - Deep Audit, Hardening, Optimization & Refinement (2026-12-12)
- **Build Optimization (`src/domain/dom_strategy_renderers.py`, `src/web/blueprints/bp_publisher.py`):** Added per-build in-memory `_template_cache` to `BuildContext.load_template()` eliminating redundant filesystem reads across pages/feeds during static builds; eliminated duplicate `get_site_config_map()` disk read in `publish_cloudflare()` and replaced `request.form[key]` with `request.form.get(key, "")`.
- **Security Hardening (`src/infra/inf_web_shell.py`, `src/services/svc_preview_server.py`):** Decomposed `register_auth_guard()` (`CC=19` -> focused `_verify_admin_token_header()`, `_matches_request_origin()`, and `_verify_csrf_request()` helpers), added `Permissions-Policy: camera=(), microphone=(), geolocation=()` and `Cache-Control: no-store` on non-asset admin responses, and hardened `PreviewServerManager.start()` with strict integer and `0-65535` port range validation.
- **Defensive Type Resilience (`dom_strategy_renderers.py`, `svc_site_builder.py`, `svc_migrate_104.py`, `bp_docs.py`):** Replaced all remaining unguarded `int(...)` sort/order casts (`doc_toc_order`, `nav_order`, `social_order`, `cat_order`) with `safe_int(..., 0)` so malformed order values never crash static builds or e-book compilation.
- **100% Cohesive Table Adoption (`bp_dashboard.py`, `bp_editorial.py`, `tests/test_ast_code_quality.py`):** Migrated the last 3 raw `.table-scroll` tables (`SocialLink`, `AdUnit`, `AuthorProfile`) to `render_scroll_table()`, wired left-aligned CSRF-protected `Delete` action forms into `SocialLink` and `AdUnit` tables, and added `test_all_blueprint_tables_use_render_scroll_table` AST enforcement.
- **Verification & Release Packaging:** Added `tests/test_v444_hardening_optimization.py` (`83/83` unit tests passing, 0 lint/fluff/token violations) and bumped to `V444-PKG106` (`IntegrityCMS-V444-PKG106.zip`).

## v4.4.5 - Test Coverage & Quality Audit Remediation (TCQ-01 through TCQ-07) (2026-12-12)
- **TCQ-01 (`tests/test_playwright_e2e.py`):** Guarded `termux_playwright` import with `try/except ImportError` and `@unittest.skipUnless(_HAS_TERMUX_PLAYWRIGHT, ...)` so standard `python3 -m unittest discover -s tests -p "test_*.py"` runs cleanly on any host.
- **TCQ-02 & TCQ-03 (`tests/test_v445_coverage_remediation.py`):** Added automated tests for `cms_run.py` non-loopback auth refusal (`returncode == 2`) and tokenized startup, plus full branch coverage for `svc_cloudflare.py:deploy_to_cloudflare_pages()` (blank project, missing build, missing token, missing `wrangler`, and `subprocess.run` env injection + `rc=0/1`).
- **TCQ-04 (`tests/test_v444_hardening_optimization.py`):** Isolated test root completely inside `TemporaryDirectory` by copying `resources/` so `SiteRegistryService` never touches live `storage/site_registry/`.
- **TCQ-05 (`tests/test_ui_tables_taxonomies_browser.py`):** Aligned `open_in_browser()` mock schema to real `{"ok": True/False, ...}` contract and added error-redirect assertions for `ok=False`.
- **TCQ-06 & Real Bug Fix (`tests/test_v445_coverage_remediation.py`, `src/web/blueprints/bp_docs.py`):** Added end-to-end CSRF-authenticated HTTP `POST` tests across all 8 low-coverage blueprints (`bp_docs`, `bp_portfolio`, `bp_apps`, `bp_media`, `bp_video_hub`, `bp_archetypes`, `bp_publisher`, `bp_system`), which caught and fixed a `NameError` (`cfg` -> `site_config`) in `bp_docs.py:docs_ebook_build()`.
- **TCQ-07 (`tests/test_phase3_builder_cli.py`):** Expanded `test_headless_cli_commands()` to cover `lint` (default theme pack), `preview --port 0 --once`, `--site internal2 build`, and `reset --confirm`.
- **Verification & Release Packaging:** `python3 -m unittest discover -s tests -p "test_*.py"` passes (`88` discovered, `87` passed, `1` skipped, `0` errors/failures) and bumped to `V445-PKG107` (`IntegrityCMS-V445-PKG107.zip`).

## v4.4.6 - Dead Code & Redundancy Audit Remediation (2026-12-12)
- **DCR-01 (Orphaned Media Cleanup):** Removed orphaned `images/` directory containing 12 legacy v4.0.0 screenshots (~368 KB) with zero active references.
- **DCR-02 (Superseded Template Pruning):** Removed 5 superseded root `scaffold_*.html` templates (`scaffold_app_runner.html`, `scaffold_apps_feed.html`, `scaffold_projects_feed.html`, `scaffold_video_feed.html`, `scaffold_video_player.html`) replaced by per-taxonomy `skeletons/<taxonomy>/{feed,page}.html`, updated `ALLOWED_TEMPLATES` in `src/domain/dom_security.py`, and updated `tests/test_phase2_templates_themes.py` (`EXPECTED_ROOT_TEMPLATES`, 14 active root templates).
- **DCR-03 (`DB105Gateway` Dead Wrappers):** Removed 4 uncalled wrapper methods (`self_heal`, `smart_repair`, `query_entity`, `build_index`) and their 4 unused `mfdb_core_*` imports plus unused `Callable` import in `src/infra/inf_db_105.py`.
- **DCR-04 (Uncalled Service & Path Members):** Removed uncalled `MediaService.load_diagram()` (plus unused `json`, `src.lib`, and `render_diagram_svg` imports) in `src/services/svc_media.py`, `SiteRegistryService.get_slot()` in `src/services/svc_site_registry.py`, and `CMSPaths.{config_file,blueprints_dir,dev_dir}` in `src/infra/inf_paths.py`.
- **DCR-05 (Logic Deduplication):** Extracted `_handle_delete_post()` and `_render_delete_action_cell()` in `src/web/blueprints/bp_dashboard.py` (preserving CSRF parity) and unified `_ensure_category()` / `_ensure_author()` via `_ensure_named_entity()` in `src/services/svc_migrate_104.py`.
- **Verification:** `python3 -m unittest discover -s tests -p "test_*.py"` (`88` discovered, `87` passed, `1` skipped), `python3 cms_cli.py build` (`0` fluff/token violations), and `python3 cms_cli.py lint` (`0` violations).

## v4.4.6 (PKG111) - Lazy Slot Dormancy Guard, Live Disk Sync & Feature Docs (2026-12-12)
- **Live Disk-State Slot Reporting (`src/services/svc_site_registry.py`):** Added `_slot_manifest_exists()` and updated `list_slots()` to verify `site_master/105a.mfdb.bejson` directly on disk so manually removed slots immediately report `EMPTY` instead of stale `READY`. Exposed public `mark_slot_initialized()`.
- **CLI Dormant Slot Guard (`cms_cli.py`):** Refused `cms_cli.py --site <slot> build` on uninitialized slots with exit code `2` unless `--init` is explicitly passed; when initialized via `--init`, synced `SiteSlot.slot_is_initialized` and `slot_last_opened_at` in `site_registry`.
- **Feature Inventory & Ranked Roadmap (`dev/docs/features.md`, `dev/docs/suggested-features.md`):** Added hierarchical feature catalog and Ease/Benefit ranked 25-feature roadmap.
- **Verification:** Added `test_lazy_slot_dormancy_and_live_disk_state_sync` and updated CLI `--site internal2` tests (`89` discovered, `88` passed, `1` skipped, `0` lint/fluff/token violations).

## V492 / PKG159 (2026-12-20) - Paths Cohesion & Best Practices Remediation
- Added `projects` (`paths.projects_media_dir`) to `CMSPaths.ensure_runtime_dirs()`, `svc_snapshot.py` (`_ALLOWED_SLOT_ROOTS` and `_slot_dir_pairs`), and `svc_lifecycle.py` (`_reset_wipe_dirs`) so isolated per-project media is preserved across Chunked-105a/ZIP snapshots and properly stashed/cleared during Factory Reset.
- Added confined `CMSPaths.project_dir(slug)`, `CMSPaths.branding_assets_dir`, `CMSPaths.asset_domain_dir(domain)`, `CMSPaths.ebook_compiled_dir`, and `CMSPaths.ebook_stage_dir`, eliminating ad-hoc path joins in `svc_projects.py`, `svc_lifecycle.py`, and `bp_docs.py`.
- Created `src/domain/dom_routes.py` as the single source of truth for editorial, documentation, and project media relative URLs across `dom_bulletins.py`, `dom_home_widgets.py`, `dom_projects.py`, and `dom_strategy_renderers.py`, replacing duplicated f-strings and hardcoded `../../../docs/...` prefixes.
- Updated Stage 7 `sitemap.xml` generation in `svc_site_builder.py` to exclude legacy `projects/<slug>/<sub_slug>/index.html` compatibility aliases while indexing canonical flat `projects/<slug>/<sub_slug>.html` URLs.
- Added `tests/test_v492_paths_cohesion_remediation.py`.

## V491 / PKG158 (2026-12-19) - Project-Scoped Bulletin Feed, Enriched GitHub Repo Widget & Editorial Project Filter
- Added compact scrollable project-scoped bulletin link feed (`render_project_bulletin_feed` in `src/domain/dom_projects.py`) rendered automatically on project hubs for published project-bound editorial posts and registered as the `project_bulletin_feed` Home Page widget (`src/domain/dom_home_widgets.py`).
- Added compact GitHub repository widget (`render_github_repo_widget`) with offline `owner/repo` + Repo/Issues/Releases links and enriched live sync metadata (`default_branch`, `license`, `description`, `pushed_at`, `topics`) in `src/services/svc_github.py`, rendered on project hubs and registered as the `github_repo_widget` Home Page widget.
- Added `Project` filter dropdown (`?project=<uuid>`) and `Project` column to the `/editorial` admin list (`src/web/blueprints/bp_editorial.py`).
- Added `tests/test_v491_project_bulletins_and_github_widget.py`.

## V490 / PKG157 (2026-12-19) - Project Mini-Site Flat Sub-Page URLs, Persistent Banner & Top Subtabs
- Emitted canonical flat project sub-page URLs at `projects/<project_slug>/<page_slug>.html` (while retaining backwards-compatible `<page_slug>/index.html` aliases) and updated top subtabs and Project Manager table links to target `<page_slug>.html` directly (`src/domain/dom_strategy_renderers.py`, `src/web/blueprints/bp_portfolio.py`).
- Elevated the project banner, icon/logo, title, version badge, and all added project links into a persistent `{{ PROJECT_BANNER }}` mini-site header rendered directly below the site header and above the `{{ PROJECT_TABS }}` subtab bar on both `projects/<project_slug>/index.html` and every `projects/<project_slug>/<page_slug>.html` sub-page (`resources/themes/default/templates/scaffold_project_showcase.html`, `skeletons/portfolio/page.html`, `03_prose_docs_tables.css`).
- Added `tests/test_v490_project_minisite_subtabs.py`.

## V489 / PKG156 (2026-12-19) - End-to-End Red-Team, Integrity & Cohesion Audit Remediation
- Reserved collision-prone project slugs (`index`, `media`, `new`, `edit`, `delete`, `github`) in `src/domain/dom_projects.py` and `src/services/svc_projects.py`.
- Namespaced per-project media uploads by slot (`<slot_key>__<stem><ext>`) to eliminate cross-slot filename clobbering on disk.
- Prevented unpublished draft `DocumentRecord` links from leaking onto built project pages (`src/domain/dom_strategy_renderers.py`) and added automatic `project_doc_uuid_fk` detachment on document deletion (`src/services/svc_projects.py`, `src/web/blueprints/bp_docs.py`, `src/services/svc_cli_crud.py`).
- Hardened slug-rename project media relocation to merge safely when target directories exist and filtered static build project media copies to active project slugs only (`src/services/svc_build_assets.py`, `src/services/svc_site_builder.py`).
- Hardened `/projects/media/<slug>/<filename>` with explicit `text/plain; charset=utf-8` on README files plus `Cache-Control: no-store`, kept relative `project_page_link` links same-tab, added missing-project flash feedback on `/projects?project_uuid=...`, and unified `bp_home_editor.py` onto `redirect_with_flash`.
- Added `tests/test_v489_redteam_integrity_audit.py`.

## V488 / PKG155 (2026-12-19) - Project Manager Combo-Box Workspace, Isolated Project Media Subdirs & Optional Project Bindings
- Upgraded `/projects` (`src/web/blueprints/bp_portfolio.py`) into a unified Project Manager with a `<select name="project_uuid">` combo-box loader and inline sub-page combo-box editor (`sub_slug`) while preserving all `/projects/new`, `/projects/edit/<uuid>`, and `/projects/<uuid>/pages/...` routes.
- Isolated per-project media uploads into `projects/<project_slug>/media/` (`src/infra/inf_paths.py`, `src/services/svc_projects.py`, `POST /projects/<uuid>/media/upload`, `POST /projects/<uuid>/media/delete/<filename>`, confined sandboxed `GET /projects/media/<project_slug>/<filename>`) without creating global `MediaAsset` records; relocated on slug rename, copied into static builds (`src/services/svc_build_assets.py`), and cleaned up on project delete.
- Added all optional project bindings (`project_banner`, `project_icon`, `project_logo`, `project_page_header`, `project_sep_image`, `project_readme_file`, `project_link`, `project_page_link`, `project_repo`, `project_path`, `project_version`, `project_video_url` with YouTube embed normalization, `project_readme_md`, `project_documentation_url`, `project_doc_uuid_fk`) in `src/domain/dom_projects.py`, `src/domain/dom_card_renderer.py`, and `src/domain/dom_strategy_renderers.py`.
- Added `tests/test_v488_project_manager_and_media.py` and updated `tests/test_phase4_admin_app.py`.

## V487 / PKG154 (2026-12-19) - #14 External Media & YouTube URL Registration (M-08)
- **External Media & YouTube Normalization (`src/services/svc_media.py`)**: Added `external` media domain, `youtube`/`embed` media types, `is_external_media_url()`, `extract_youtube_video_id()`, `normalize_external_media_url()`, and `MediaService.register_external_url()` with strict `http://`/`https://` + SSRF/loopback/private-IP blocking, automatic YouTube normalization to `https://www.youtube-nocookie.com/embed/<11-char-id>`, SHA-256 deduplication, optional Video Hub (`ExternalMedia`) sync, safe DB-only deletion, and orphan-audit exclusion.
- **Media Library UI & Route (`src/web/blueprints/bp_media.py`)**: Added `POST /media/register-url` (CSRF-protected) and the `Register External Media / YouTube URL` card on `/media`, updated table rows to render external URLs and YouTube badges cleanly, and added graceful error-flash handling to `/media/upload`.
- **Static Build External URL Rendering (`dom_card_renderer.py`, `dom_strategy_renderers.py`, `svc_build_feeds.py`)**: Ensured external `https://` media assets render directly in editorial cards, post heroes, document links, and gallery lightboxes without prepending `assets/`.
- **Verification (`tests/test_v487_external_media_registration.py`, `tests/test_phase4_admin_app.py`)**: Added full unit/integration tests and tracked `/media/register-url` in the route parity matrix.

## V486 / PKG153 (2026-12-19) - [F6] IntegrityCMS Timestamp Standards Library (Pacific Time) & Editable Publish Timestamps
- **Canonical Pacific Time Standards Library (`src/infra/inf_time.py`)**: Added full Pacific Time (`America/Los_Angeles`) normalization, validation, display, and epoch-key helpers (`pacific_now_str`, `parse_pacific_datetime`, `normalize_pacific_timestamp`, `validate_pacific_timestamp_input`, `is_canonical_pacific_timestamp`, `format_pacific_timestamp`, `format_pacific_date`, `format_pacific_display_date`, `format_pacific_display_timestamp`, `pacific_sort_key`, `effective_page_timestamp`) standardizing post/feed timestamps to `YYYY-MM-DD HH:MM` Pacific Time with automatic DST (PDT/PST) conversion while preserving `utc_now_iso` and `utc_stamp_compact`.
- **Editable Publish Timestamps & Non-Clobber Persistence (`src/services/svc_entity_crud.py`, `src/web/blueprints/bp_editorial.py`)**: Auto-generates canonical `YYYY-MM-DD HH:MM` Pacific `page_created_at` on `PageRecord` creation, preserves `page_created_at` across body/title edits unless explicitly modified, adds a validated `Publish Timestamp (Pacific Time, YYYY-MM-DD HH:MM)` input in `/editorial/new` and `/editorial/edit/<uuid>`, and displays `YYYY-MM-DD HH:MM PT` sorted newest-first in the `/editorial` table.
- **Deterministic Feed Ordering & Display Across All Feeds (`dom_card_renderer.py`, `dom_seo_generator.py`, `dom_strategy_renderers.py`, `dom_home_widgets.py`, `svc_build_feeds.py`, `svc_site_builder.py`)**: Unified Home, Blog, Category, Author, Project, and RSS (`feed.xml`) sorting to `pacific_sort_key(effective_page_timestamp(page))`, emitted `data-pacific-timestamp` on editorial cards, and displayed full `YYYY-MM-DD HH:MM PT` on post and homepage article bylines.
- **Verification (`tests/test_v486_timestamp_standards.py`)**: Added dedicated unit and integration tests covering DST conversion, validation/fallback, CRUD non-clobbering, admin UI editing/error flash, byline rendering, and cross-feed reordering across all 6 feeds. Completed all 7 roadmap items `[F1]`-`[F7]`.

## V485 / PKG152 (2026-12-19) - [F5] Wide Thin Post Widget Slot + Reusable Widget Settings & Termux/Py3.14 Test Hygiene
- Added Tier 3 `src/domain/dom_widgets.py` with reusable widget registry (`social_strip`, `slim_cta_bar`, `slim_links_bar`, `slim_custom_html`), `SiteConfig`-backed per-widget settings (`widget_settings`) and page slot assignments (`widget_slots`), strict HTML/URL sanitization, and zero-JS static share pills.
- Added Tier 5 `src/web/blueprints/bp_widgets.py` (`/widgets`, `/widgets/<widget_key>`, `/widgets/<widget_key>/save`, `/widgets/slots/save`) and registered `Widgets` in the admin sidebar (`src/infra/inf_web_shell.py`) and `src/web/app.py`.
- Injected `{{ POST_BELOW_WIDGET }}` below `</article>` in `scaffold_blog_post.html`, `skeletons/editorial/page.html`, and `scaffold_content_page.html`, wired in `EditorialRenderer._render_single_page()` and `StaticSiteBuilder._stage3_load_snapshot()`, and styled `.becss-slim-widget` in `resources/themes/default/styles/skeletons/05_home_widgets.css`.
- Fixed Termux/Python 3.14 test hygiene: ephemeral `port=0` for `PreviewServerManager` in `tests/test_v457_audit_remediation.py` and explicit `HTTPError.close()` in `tests/test_v468_audit_hardening.py`.
- Added `tests/test_v485_reusable_widgets_and_post_slot.py`.

## V484 / PKG151 (2026-12-19)
- **Cohesion, Coherence & Professional Design Audit Remediation (+ [F7] Universal Breadcrumbs):**
  - **WP-1 Admin Navigation & Feedback (`inf_web_shell.py`, `bp_dashboard.py`, `bp_apps.py`, `bp_archetypes.py`, `bp_video_hub.py`):** Added unified `.icms-subnav` tab bar (`Navigation Links` | `Social Links` | `Ad Units`) across `/nav`, `/social`, and `/ads` with sidebar active-state tracking, and wired `flash_msg`/`flash_level` + `redirect_with_flash` across Apps, Blueprints, and Video Hub.
  - **WP-2 Button Hierarchy, Accessibility & Token Cleanup (`admin-shell.css`, `framework_core_layout.css`, admin blueprints):** Established 3-tier button hierarchy (`.btn-primary`, `.btn`, `.btn-danger`) with uniform `.btn-danger` on destructive Delete controls, added comprehensive `:focus-visible` keyboard focus rings across all admin controls, and removed duplicate hardcoded hex fallbacks from `framework_core_layout.css`.
  - **WP-3 / [F7] Universal Public Breadcrumbs (12 public templates, `dom_strategy_renderers.py`, `svc_build_feeds.py`, `svc_site_builder.py`):** Added canonical `<nav class="becss-breadcrumbs" aria-label="Breadcrumb">{{ BREADCRUMBS }}</nav>` to all 12 missing public templates (22/22 full-page templates covered) and populated hierarchical breadcrumb trails across Docs, Consolidated E-Book, Video Hub, Apps, Gallery, Lightbox, Media, and 404 (`tests/test_v484_cohesion_design_and_breadcrumbs.py`).

## V483 / PKG150 (2026-12-19)
- **Intermediate Hostile Red-Team Audit (Top 3 Weakest Points Hardened):**
  - **WP-1 HTML Sanitizer (`dom_security.py`):** Upgraded `_AllowlistHTMLSanitizer` with an open-tag balancing stack (drops stray closing tags, unwinds mismatched inner tags, auto-closes unclosed tags in LIFO order), per-tag attribute deduplication, and `becss-`/`icms-` reserved `id` stripping to prevent DOM clobbering.
  - **WP-2 Editorial Write Path & Preview API (`bp_editorial.py`):** Sanitized `/editorial/api/md2html` via `sanitize_html()`, added `_validate_editorial_form()` (`validate_template_name()`, `PAGE_TYPE_OPTIONS`, `PAGE_STATUS_OPTIONS`, and FK checks for Category/Author/Project/MediaAsset) on `/editorial/new` and `/editorial/edit`, wrapped `editorial_edit` slug uniqueness + update under `db.write_lock()`, atomically cleared `home_article_page_uuid` on `editorial_delete`, fixed `/editorial/import-html` to show `author_display_name`, and wired error flash rendering on edit/new forms.
  - **WP-3 Global Chrome & GitHub Batch Import (`bp_dashboard.py`, `svc_github.py`):** Enforced write-time `sanitize_url()`, closed zone allowlists, and `MediaAsset` FK validation on `/nav`, `/social`, and `/ads` (with flash error rendering); wrapped `import_user_repos()` under `db.write_lock()` with `Category` FK validation and canonical `merge_github_stats_into_meta()` metadata (`tests/test_v483_redteam_top3_hardening.py`).

## V482 / PKG149 (2026-12-19)
- **[F4] Custom Homepage HTML & Homepage Article Section (`dev/roadmap_checklist_v478.md`):**
  - **SiteConfig & Domain Rendering (`dom_security.py`, `dom_home_widgets.py`):** Allowlisted `home_custom_section_mode`, `home_custom_section_heading`, `home_custom_html`, and `home_article_page_uuid`. Added `render_home_custom_section()` supporting `disabled`, `custom_html`, `article`, and `both` modes with 64 KB cap, strict `sanitize_html()` XSS/token neutralization, and published-only article isolation.
  - **Home Editor & Public Master Index (`bp_home_editor.py`, `svc_site_builder.py`, `scaffold_master_index.html`, `05_home_widgets.css`):** Added Zone 1B Custom Homepage HTML & Homepage Article card in `/home-editor` with `PageRecord` FK validation on save and `{{ HOME_CUSTOM_SECTION }}` rendering on `index.html` (`tests/test_v482_home_custom_html_article.py`).

## V481 / PKG148 (2026-12-18)
- **[F3] Authors Taxonomy (Profile Pages + Author Posts Feed, Omitted from Sidebar):**
  - **Public Author Profiles (`scaffold_author_profile.html`, `svc_build_feeds.py`):** Added breadcrumbs (`Home / Author / <Name>`), avatar rendering (`author_avatar_asset_fk`), strict `http`/`https` external link filtering (`target="_blank" rel="noopener noreferrer"`), deterministic newest-first published posts feed with client-side sort selector, and empty-state copy.
  - **Admin Author CRUD (`bp_editorial.py`):** Upgraded `/editorial/authors` and added `/editorial/authors/edit/<uuid>` + `/editorial/authors/delete/<uuid>` with image/GIF avatar FK validation, labeled profile links (`Label | https://...`), post counts, and atomic `db.write_lock()` detaching of `page_author_uuid_fk` on delete (`tests/test_v481_authors_taxonomy.py`).

## V480 / PKG147 (2026-12-18)
- **[F2] Bulletins Sidebar Removal (Widget-Only Entry):**
  - Removed `Bulletins` from default public topbar and mobile sidebar drawer navigation in `StaticSiteBuilder._render_nav_html()`.
  - Updated the Bulletins home widget link to `View all bulletins ->` (`/bulletins/index.html`) while preserving full `/bulletins/` archive pagination and `/bulletins/<slug>/index.html` permalinks (`tests/test_v480_bulletins_widget_only_nav.py`).

## V479 / PKG146 (2026-12-18)
- **Hostile Red-Team Audit & Hardening Remediation (`RTA-P01..RTA-P09`):**
  - **RTA-P01 (Concurrency Atomicity):** Wrapped all multi-step read-modify-write paths in `ProjectService` and `GitHubPortfolioService.sync_project_stats()` in `db.write_lock()` (keeping external GitHub HTTP fetches outside the lock).
  - **RTA-P02 (FK & Media Type Integrity):** Validated `project_cat_uuid_fk` against `Category` and `project_featured_asset_fk` against `MediaAsset` (`image`/`gif` only) in `ProjectService`, and filtered the `/projects` hero image picker accordingly.
  - **RTA-P03 (`becss-site.js` Hash Selector Injection):** Replaced `querySelector('[data-becss-tab-panel="' + ... + '"]')` with linear `hasPanel()` attribute comparison, preventing uncaught `DOMException` crashes on crafted `#tab-` hashes.
  - **RTA-P04 (Sub-Page Cap & Deterministic Return):** Enforced `MAX_SUB_PAGES` (30) via explicit `ValueError` instead of silent drop, bounded text fields, and tracked exact `assigned_slug` return in `upsert_sub_page()`.
  - **RTA-P05 (Deterministic Project Slug Deduplication):** Added cached `BuildContext.project_slug()` shared by `PortfolioRenderer` and `EditorialRenderer` so colliding project slugs never overwrite each other or desync links.
  - **RTA-P06 (Linked Static Page 404 Fix):** Fixed `PortfolioRenderer` linked page URLs to route `page_type == "page"` to `page/<cat>/<slug>/index.html` instead of hardcoding `blog/`.
  - **RTA-P07 (GitHub Sync UX & Negotiation):** Added `Sync GitHub Stats` CSRF button on `/projects/edit/<uuid>` and HTML flash redirect negotiation on `POST /projects/github/sync` (`tests/test_v479_projects_redteam_audit.py`).

## V478 / PKG145 (2026-12-18)
- **Taxonomy Governance & Roadmap (`AGENTS.md`, `dev/roadmap_checklist_v478.md`):** Opened `editorial`, `documents`, and `projects` taxonomies in `AGENTS.md` and established the 7-feature sequential implementation and hardening checklist (`[F1]`..`[F7]`).
- **[F1] Projects Taxonomy Hub (`dom_projects.py`, `svc_projects.py`, `bp_portfolio.py`, `PortfolioRenderer`, `becss-site.js`):**
  - **Multi-Page Hubs & Top Sub-Tab Switcher:** Added project sub-pages (`Overview`, ordered sub-pages, `Resources`, `Posts`) rendered both as CSP-compliant top sub-tabs (`data-becss-project-tabs`, `#tab-<id>` hash persistence, keyboard Arrow navigation) on `projects/<slug>/index.html` and as standalone deep-linkable URLs at `projects/<slug>/<sub_slug>/index.html` with breadcrumbs.
  - **Labeled External Resource Links:** Added `Label | https://...` parsing, strict `http`/`https` sanitization (blocking `javascript:`/`data:`), deduplication, and 40-link cap.
  - **Linked Blog Posts & Draft Isolation:** Fixed `StaticSiteBuilder._group_published_pages_by_project()` so only `published` editorial posts (`page_project_uuid_fk`) appear on a project's `Posts` tab (sorted newest-first), and detaching `page_project_uuid_fk` cleanly on project deletion.
  - **Non-Clobbering GitHub Sync & Admin CRUD:** Preserved `overview_md`, `external_links`, and `sub_pages` during `GitHubPortfolioService.sync_project_stats()`; added `POST /projects/delete/<uuid>` and `/projects/<uuid>/pages/{new,<sub_slug>/edit,<sub_slug>/delete}` with CSRF protection (`tests/test_v478_projects_taxonomy.py`).

## V477 / PKG144 (2026-12-18)
- **Final Deep Inspection Audit, Hardening & Optimization (`DIA-01..DIA-06`):**
  - **DIA-01 (Cross-Entity Asset Guard):** `cleanup_unused_doc_asset()` now checks all 7 `MediaAsset`-referencing entities (`DocumentRecord`, `PageRecord`, `ProjectShowcase`, `AdUnit`, `AuthorProfile`, `ExternalMedia`, `StandaloneApp`) before deleting a deduplicated asset.
  - **DIA-02 (Bounded Document Upload Caps):** Enforced `MAX_SINGLE_DOC_BYTES` (10 MiB), `MAX_BATCH_DOC_FILES` (50 files), and `MAX_BATCH_DOC_BYTES` (25 MiB cumulative) with bounded stream reads in `bp_docs.py` and `svc_documents.py`.
  - **DIA-03 (CLI `docs` FK & Size Hardening):** Added `Category` FK verification, `MAX_SINGLE_DOC_BYTES` pre-read check, and `--parent` hierarchy flag with cycle validation in `cms_cli.py docs`.
  - **DIA-04 (Batch I/O Optimization):** Eliminated $O(N^2)$ full-table disk scans in `batch_ingest_documents()` via in-memory slug set tracking and direct `SpecificationMetadata` creation.
  - **DIA-05 (E-Book Lock & Clean Staging):** `POST /docs-admin/ebook/build` now holds `acquire_operation_lock('ebook_build')`, clears stale staged `.md` files, filters strictly to `published` documents, and returns `400` when none exist.
  - **DIA-06 (`spec_relational_id` Display & Auth Guard CC Headroom):** Displayed `spec_relational_id` in `DOC_META_PANEL` and extracted `_is_trusted_host()` in `inf_web_shell.py` (`register_auth_guard` CC `20 -> 11`) (`tests/test_v477_final_audit_hardening.py`).

## V476 / PKG143 (2026-12-18)
- **Document Taxonomy Optimizations & CLI Parity (`svc_documents.py`, `bp_docs.py`, `DocumentRenderer`, `admin-shell.js`, `becss-site.js`, `cms_cli.py docs`):**
  - **Admin Radio Toggle & Format Preview (`admin-shell.js`, `bp_docs.py`):** Dynamically switches Import vs. External panels, toggles `required` on external URL, and previews detected format on file selection.
  - **Batch Multi-Document Import (`GET/POST /docs-admin/batch-import`):** Mixed `.pdf`, `.md`, `.html`, `.txt`, `.bejson`, `.json` upload with auto-incrementing `doc_toc_order`, shared category/status/metadata defaults, and per-file result table.
  - **Parent Hierarchy, Nested TOC & Prev/Next Pager:** Exposed `doc_parent_doc_fk` with cycle/self-parent validation, indented nested TOC items, and Previous/Next chapter links (`{{ DOC_PREV_NEXT }}`).
  - **Mobile-Safe PDF Bar & File Size Metadata:** Added byte-size readout to `DOC_META_PANEL` and an Open/Download PDF action bar above the inline PDF `<iframe>`.
  - **Native BEJSON Document Viewer:** Pretty-prints valid JSON/BEJSON and prepends a `.becss-doc-bejson-summary` header strip (`Format`, `Version`, `Records_Type`, field count, record count).
  - **Static Table Feed Filter (`becss-site.js`, `documentation/feed.html`):** Client-side format pills (`All`, `PDF`, `Markdown`, `HTML`, `BEJSON`, `Text`, `External`) + live text search.
  - **Non-Markdown E-Book Synthesis & Headless CLI (`cms_cli.py docs`):** Synthesizes Markdown chapters for HTML/BEJSON/PDF/External docs in `/docs-admin/ebook/build`, and adds Flask-free `cms_cli.py docs` (`list`, `get`, `import`, `link`, `delete`) (`tests/test_v476_document_optimizations.py`).

## V475 / PKG142 (2026-12-18)
- **Document Taxonomy Red-Team Remediation (`RTA-D01..RTA-D08`):**
  - **RTA-D01 (Body Preservation):** Metadata-only edits on imported `html`, `bejson`, `text`, `pdf`, and `file` documents now preserve existing `body_html` instead of overwriting it with empty Markdown.
  - **RTA-D02 (Safe External Links & CSP):** Removed unsandboxed third-party `<iframe>` rendering for external URLs; updated `_headers` CSP to `frame-src 'self' https:;` so local imported PDFs render reliably.
  - **RTA-D03 (Asset Cleanup & Checked Delete):** Switched document uploads to `keep_unused=False`, added `cleanup_unused_doc_asset()` on replace/delete, and rejected non-existent UUIDs in `POST /docs-admin/delete/<record_uuid>`.
  - **RTA-D04 (E-Book Relative Paths):** Rendered consolidated E-Book chapter embeds with `../../` depth instead of `../../../`.
  - **RTA-D05 (`.bejson` Parity & Extension/Magic-Byte Guard):** Attached `.bejson` files via `MediaService` alongside `.json` and rejected non-`.pdf` files carrying `%PDF-` magic bytes.
  - **RTA-D06 (Clearable Metadata & No Path Leak):** Submitting blank `spec_*` fields now clears `SpecificationMetadata`; `/docs-admin/ebook/build` returns relative `build/ebook_compiled` instead of an absolute server path.
  - **RTA-D07 & RTA-D08 (Badge, TOC Level, Category Validation):** Cleaned `_spec_badge()` to eliminate dangling `/ R`, added `doc_toc_level` input and preservation, fixed `svc_documents.py` docstring, and validated `doc_cat_uuid_fk` against `Category` (`tests/test_v475_doc_red_team_remediation.py`).

## V474 / PKG141 (2026-12-18)
- **Governance Scope Update (`AGENTS.md`):** Lifted the pages-only freeze for the `documents` taxonomy (`DocumentRecord` / `bp_docs.py`), opening both `pages` and `documents` for active development while keeping remaining secondary archetypes untouched unless opened.
- **Document Taxonomy Upgrade (`src/services/svc_documents.py`, `bp_docs.py`, `DocumentRenderer`, `svc_build_feeds.py`):**
  - Extended `DocumentRecord` (Format 105 + `resources/schema_blueprint.105a.bejson`) with `doc_source_mode` (`import` | `external`), `doc_external_url`, `doc_asset_fk` (FK -> `MediaAsset`), and `doc_summary`.
  - Upgraded `/docs-admin/new` and `/docs-admin/edit/<record_uuid>` with a radio toggle to choose **Import / Upload Document** or **Link External Document URL**, automatic format detection (`markdown`, `pdf`, `html`, `txt`, `bejson`, `json`), and always-visible metadata fields (`SpecificationMetadata` + `DocumentRecord`). Added `POST /docs-admin/delete/<record_uuid>`.
  - Upgraded static `documentation/feed.html` (4-column table: `Order | Document | Format | Metadata`) and `documentation/page.html` / `scaffold_document.html` with `{{ DOC_META_PANEL }}` and format-aware document embedding (inline PDF `<iframe>`, external document link card + PDF preview, sanitized Markdown/HTML/TXT/BEJSON rendering, and asset download link). Added `tests/test_v474_document_taxonomy.py` (200 total tests: 199 passing, 1 skipped).

## V473 / PKG140 (2026-12-17)
- **Headless CLI CRUD Parity (`#16` / `M-09` / `R-18`):** Added Tier 4 `src/services/svc_cli_crud.py` and wired `cms_cli.py pages` (`list`, `get`, `create`, `update`, `delete` by UUID or slug) and `cms_cli.py media` (`list`, `upload`, `delete`, `audit`) directly over `EntityCRUDService` and `MediaService` with zero Flask imports (`tests/test_v473_cli_crud.py`).

## V472 / PKG139 (2026-12-17)
- **Batch `.html` Document Ingestion into Pages (`#8` / `R-16`):** Added Tier 4 `src/services/svc_import.py` and `GET/POST /editorial/import-html` in `bp_editorial.py`. Supports multi-file `.html`/`.htm` upload strictly into `PageRecord` with `<title>` -> `<h1>` -> filename fallback titles, `<meta name="description">` / text excerpts, XSS sanitization via `sanitize_html()`, unique slug allocation, partial-failure resilience, and per-file result reporting (`tests/test_v472_batch_html_import.py`).

## V471 / PKG138 (2026-12-17)
- **End-to-End Snapshot Audit Remediation (`EA-01..EA-05`):**
  - **EA-01 (Streamed ZIP Bomb Cap):** Replaced `info.file_size` header checks in `svc_snapshot.py` with chunked `archive.open()` reads enforcing `_MAX_SNAPSHOT_BYTES` on actual decompressed bytes.
  - **EA-02 (Restore Write-Lock Parity):** Held `DB105Gateway(paths).write_lock()` alongside `acquire_operation_lock()` during stash, atomic directory swap, and post-restore `deep_verify()`.
  - **EA-03 (Streamed ZIP Snapshot Download):** Switched `/system/snapshot/download` (`format=zip`) to `SpooledTemporaryFile` + `response.call_on_close(buffer.close)` so downloads never leave unpruned `.zip` files in `exports/`.
  - **EA-04 (Same-Second Backup Collision Guard):** Added `_unique_backup_root()` suffix loop for `pre_restore_*` stash directories.
  - **EA-05 (README Route Matrix Sync):** Updated `README.md` System blueprint row from `5` to `8` routes (`/system/favicon`, `/system/snapshot/download`, `/system/snapshot/restore`).

## V470 / PKG137 (2026-12-17)
- **Pending Features Checklist (`dev/features_pending.md`):** Added structured Markdown checklist tracking completed V470 snapshot work, remaining Ready Queue items (`#8`, `#14`, `#15`, `#16`), held item (`#18`), and open security/UX decisions.
- **Per-Slot MFDB Snapshot Backup & Validated Restore (`#5` / `R-12`):** Added Tier 4 `src/services/svc_snapshot.py` and `/system/snapshot/download` + `/system/snapshot/restore` routes in `bp_system.py`. Supports **CLI_Chunker_105-compatible BEJSON `Chunked-105a`** (`.105a.bejson`, `Records_Type: ["105_Chunk"]`, UUIDv4 `field_uuid`/`record_uuid`, SHA-256 `File_Hash`, base64 `Is_Binary` assets) and `.zip` snapshots, with staged `mfdb_core_deep_verify()`, Zip-Slip/symlink/case-collision/tamper rejection, and automatic rollback via `tmp/reset_backups/`.

## V469 / PKG136 (2026-12-17)
- **Metadata & Version Ledger Sync:** Normalized all `bejson_project.json` `Change_Log` entries to solid integers for both `version` and `package_version`, corrected V468 test-count phrasing (`187` tests: `186` passing, `1` optional Playwright E2E skipped), and synced `README.md` badges, directory layout test counts (`34` modules / `187` tests), test runner note, and footer tracker metadata to `V469 / PKG136`.
- **Streamed ZIP Resource Hygiene:** Added exception-path `buffer.close()` protection around `SpooledTemporaryFile` creation in `src/web/blueprints/bp_publisher.py` and closed `/publish/download-zip` test responses via context managers in `tests/test_v453_pages_categories_sidebar_and_zip.py` and `tests/test_v456_red_team_hardening.py` (eliminating all `ResourceWarning`s).
- **Contract Drift Gate:** Extended `test_w06_version_ledger_unique_monotonic_and_synced` in `tests/test_current_state_contract.py` to enforce solid-int `Change_Log` types plus `README.md`, `resources/schema_blueprint.105a.bejson`, and `dev/change-log.md` version/package parity.

## V468 / PKG135 (2026-12-16)
- **Deep Audit / Hardening / Red-Team (AH-01..AH-16)** - see `dev/security-audit-v468.md` for findings, severity and residual risk.
  - **AH-01** `normalize_base_url()` fail-closed validator (quotes/angle/space/userinfo/query rejected); `resolve_public_base_url()` and `/system/config` use it. The V462 RT-03 fix accepted `https://x/\"><script>`.
  - **AH-02** `is_operation_locked()` heals empty/corrupt/dead/over-age locks, treats EPERM as alive; release only removes a lock carrying our nonce.
  - **AH-03** `factory_reset()` moves content to `tmp/reset_backups/<stamp>/` (keep 2) and rolls back if bootstrap/parity fails.
  - **AH-04** wrangler runs with an allowlisted env (no admin/GitHub/AI secrets).
  - **AH-05** GitHub: no cross-host redirect (bearer replay), 2 MiB cap, response-shape checks, imported URLs sanitized, text clipped.
  - **AH-06** preview server threaded, no directory listing, loopback Host only, nosniff/no-store.
  - **AH-07** app ZIPs: write-locked slug check+publish (no nested/clobbered bundles), single-root-folder flatten, `__MACOSX` skip, case-collision reject.
  - **AH-08** media: magic-byte/JSON validation for pdf/mp4/webm/mp3/wav/ogg/woff/woff2/zip/json, decompression-bomb warning rejected, atomic `.part` writes, orphan cleanup.
  - **AH-09** site ZIP streamed via SpooledTemporaryFile; `promote_staging_dir` never deletes the only surviving copy.
  - **AH-10** build emits `_headers` (public CSP `script-src 'self'`, nosniff, referrer, permissions; looser CSP only for `/standalone_apps/*`).
  - **AH-11** persistent 0600 `storage/.session_secret`; **AH-12** opaque catch-all 500 with request-id; **AH-13** admin CSP adds base-uri/form-action/object-src, COOP/CORP; **AH-14** flash level closed set + 300-char cap; **AH-15** log-forging neutralized; **AH-16** 13 regression tests (`tests/test_v468_audit_hardening.py`).

## V467 / PKG134 (2026-12-15)
- **Bulletins Simplified News Taxonomy:** Added `BulletinRecord` BEJSON 105 entity (7 fields, tweet-length `<= 280` chars, completely separate from Editorial `PageRecord`), `/bulletins` admin workspace (`bp_bulletins.py`), paginated full-text archive (`bulletins/index.html`, `bulletins/page/<n>/index.html`, 10/page), and individual bulletin permalink pages (`bulletins/<slug>/index.html`).
- **Main Page Bulletins & Featured Posts Redesign:** Replaced the bloated 8x3 lead+rail card with a compact, bounded scrollable 2-column `<details>/<summary>` Bulletins table (latest 10, Title | Date, click to expand full bulletin + `Read bulletin ->` link). Redesigned Main Page Featured Posts to share the exact same compact 2-column table-list container with direct `<a href>` links.
- **Restrained Buttons, Badges & Dividers:** Restyled `.becss-badge` to flat muted monochrome eyebrow text (removing loud red pill fills on `UNCATEGORIZED`, `GET STARTED`, `HIGHLIGHT`), replaced giant red CTA buttons with flat/inverted buttons and simple underlined `.becss-inline-link` text links, and tightened red divider vertical padding to half-row cadence.

## V466 / PKG133 (2026-12-15)
- **Site Favicon Editor (`/system/favicon`):** Added `MediaService.get_site_favicon()` and `MediaService.set_site_favicon()` (atomic multi-size `.ico` conversion under `write_lock`, automatic `domain="branding"`, `role="favicon"`, `keep_unused=True`, `assoc_entity="SiteConfig"`), plus a dedicated **Site Favicon** upload & preview card on `/system`.
- **Media Library UX Simplification (`/media`):** Simplified the primary `/media` upload form to File + Caption + "Keep even if unused in HTML" (defaulting silently to `content` / `unassigned`) and moved raw Domain, Role, Assoc Entity, and Assoc UUID controls into a collapsed `<details class="icms-advanced-box">` disclosure.

## V465 / PKG132 (2026-12-15)
- **HA-01 (Portable Internal Slot Paths):** `SiteRegistryService` now serializes internal `SiteSlot` directories as project-relative POSIX paths (`storage/internalN/{data,build}`), resolves relative paths against `project_root`, and auto-normalizes existing absolute internal rows on bootstrap so packaged archives contain zero build-host paths.
- **HA-02 (Atomic Locked Backdrop Swap):** `MediaService.swap_default_backdrop()` now writes to a temp file and atomically swaps via `os.replace()` inside `self.db.write_lock()` alongside thumbnail refresh and `MediaAsset` metadata sync.
- **HA-03 (Closed Service Config Allowlist):** Replaced open `home_`/`taxonomy_`/`bulletin_` prefix matching in `dom_security.is_allowed_site_config_key()` with an exact closed `frozenset` of canonical keys.
- **HA-04 (SEO Spec Compliance & Single Base-URL Helper):** Validated `<lastmod>` via `_parse_iso_datetime()` in `generate_sitemap_xml()`, preserved required RSS 2.0 `<link>/</link>` when `base_url` is unset, and routed `dom_strategy_renderers._is_public_base_url()` through `resolve_public_base_url()`.
- **HA-05 (Full Manifest Normalization):** Preserved `file_path`, `description`, `schema_version`, and `primary_key` when hydrating raw list manifest rows in `DB105Gateway.normalize_manifest_entries()` and removed the dead dual-shape branch from `svc_lifecycle.introspect_live_entities()`.
- **HA-06 (Orphan Audit Dotfile Skip):** Excluded `.nomedia` and other dotfiles from `MediaService.audit_orphan_assets()` so clean slots report `0` unregistered files.
- **HA-07 (Immediate JS Image Fallback):** Attached the capture-phase `error` listener immediately in `becss-site.js` and swept `img[data-fallback]` for already-failed images on `boot()`.

## V464 / PKG131 (2026-12-15)
- **W-01 (Wildcard-Bind Host Trust):** Added `_enumerate_local_bind_hosts()` in `src/web/app.py` so `--host 0.0.0.0` / `::` auto-trusts local interface IPs and hostname while still rejecting untrusted external `Host` headers (`400`).
- **W-02 (Gateway Manifest Normalization):** Added `DB105Gateway.normalize_manifest_entries()` and normalized `DB105Gateway.load_manifest() -> List[Dict[str, Any]]` at the Tier 2 boundary; simplified `svc_lifecycle.bootstrap_cms()`.
- **W-04 / N-26 (Uniform SEO Public Base URL & RSS Stability):** Added `resolve_public_base_url()` in `src/domain/dom_seo_generator.py` across sitemap, robots, RSS, and JSON Feed (never emitting localhost URLs when `base_url` is empty/loopback); removed daily `utc_today_iso()` sitemap churn in favor of record `updated_at`; upgraded RSS to `urn:uuid` `<guid isPermaLink="false">`, `atom:link rel="self"`, and deterministic `<lastBuildDate>`.
- **C-1 / C-2 (Media Audit & Backdrop Sync):** Added `missing_files` detection to `MediaService.audit_orphan_assets()` and surfaced it in `/media`; updated `swap_default_backdrop()` to sync `asset_file_hash`, `asset_file_size`, and `asset_uploaded_at` under `write_lock`.
- **M-07 (Service-Level Config Allowlist):** Added `is_allowed_site_config_key()` in `src/domain/dom_security.py` and enforced it in `EntityCRUDService.set_site_configs()`.
- **C-4 (Atomic Registry Config Write):** Switched `SiteRegistryService._set_config_unlocked()` to single-write `mfdb_core_update_entity_record_batch_105()`.
- **C-5 (CSP-Safe Image Fallback):** Removed inline `onerror=` from `dom_card_renderer.py` and added a capture-phase `error` listener in `resources/scripts/becss-site.js`.
- **W-06 / W-08 / C-6 / C-7 / D-03 (Ledger, Docs & Contract Gate):** Deduplicated historical `bejson_project.json` `Change_Log` versions, refreshed `Last_Updated`, synced `FALLBACK_PROJECT_VERSION = 464`, archived `dev/refactor_checklist.md`, updated `README.md`, cleaned `test_phase2_templates_themes.py` side-effect import, and added `tests/test_current_state_contract.py`.

## V463 / PKG130 (2026-12-15T01:18:42Z)
- **Pure BEJSON 105 Simplification & Final Deep-Inspection Remediation (`DR-01`..`DR-03`)**:
  - **DR-01**: Removed the unused legacy 104 migration stack (`src/services/svc_migrate_104.py`, `POST /system/import-104` in `bp_system.py`, `cms_cli.py migrate-104`, and corresponding README/test hooks), eliminating ~400 LOC of legacy surface.
  - **DR-02**: Wrapped `MediaService.swap_default_backdrop()` (`src/services/svc_media.py`) in `(UnidentifiedImageError, Image.DecompressionBombError, OSError)` -> `ValueError` handling with flash-redirect feedback in `bp_media.py`.
  - **DR-03**: Guarded `MediaService.delete_asset()` against deleting `asset_is_brand_default` assets and wired `redirect_with_flash()` banners into `bp_media.py` (`/media`, `/media/delete/<uuid>`, `/media/replace/<theme_key>`).
- **Verification**: Full unittest suite (clean + token-env), `cms_cli.py build`, and `cms_cli.py lint` all green with `0` violations.

## V462 / PKG129 (2026-12-14T08:08:16Z)
- **Red-Team Audit & Bug Uprooting Remediation (`RT-01`..`RT-08`)**:
  - **RT-01**: Removed HTML5 void element `embed` from `_DROP_CONTENT_TAGS` in `src/domain/dom_security.py` so `<embed>` tags are stripped cleanly without permanently truncating subsequent article body HTML.
  - **RT-02**: Required non-empty `parsed.netloc` for `http`/`https` schemes in `sanitize_url()` (`src/domain/dom_security.py`), blocking malformed `http:javascript:alert(1)` payloads.
  - **RT-03**: Validated `base_url` (strict `http://`/`https://` or empty) and stripped control characters from `robots_policy` on `POST /system/config` (`bp_system.py`), and added defensive `_safe_seo_base_url()` and `_safe_robots_policy()` guards in `src/domain/dom_seo_generator.py` (plus restored `timezone` import for naive ISO dates in RSS generation).
  - **RT-04**: Added ISO-BMFF `ftyp` (`avif`/`avis`/`mif1`) magic-byte verification for `.avif` uploads and set `Image.MAX_IMAGE_PIXELS = 25_000_000` in `src/services/svc_media.py`.
  - **RT-05**: Enforced `^[a-z0-9][a-z0-9-]{0,62}$` on Cloudflare Pages `project_name` in `src/services/svc_cloudflare.py` to block CLI flag injection.
  - **RT-06**: Wrapped `StandaloneAppsService.upload_app_bundle()` DB creation in `try/except` to roll back `app_dir` on failure (`src/services/svc_apps.py`).
  - **RT-07**: Added non-editorial FK pre-check (`DocumentRecord`, `ProjectShowcase`, `ExternalMedia`) in `bp_editorial_categories.py` before reassigning `PageRecord` rows or clearing child category links.
  - **RT-08**: Unified all `bp_sites.py` redirects onto `redirect_with_flash()` (with query-string-safe `?`/`&` joining in `src/web/ui_components.py`), synced `resources/schema_blueprint.105a.bejson` to `Release_Version: 462`, and closed the `/system/export/db` stream in `tests/test_v459_wave_abc_remediation.py` to eliminate the `ResourceWarning`.
- **Verification**: Added `tests/test_v462_red_team_remediation.py` (`7` regression tests). `161` tests discovered (`160` passed, `1` skipped, `0` failures, `0` warnings in both clean and leaked-token runs), `cms_cli.py build` + `cms_cli.py lint` `0` violations.

## V461 / PKG128 (2026-12-14T07:20:34Z)
- **Cohesion, Pattern & Naming Consistency, Cleanliness & Redundancy Pass**:
  - **Dead Code & Legacy Shim Removal**: Removed legacy `BEJSON_CMS_ADMIN_TOKEN` fallback shim across `cms_run.py`, `src/infra/inf_web_shell.py`, `src/services/svc_site_builder.py`, `README.md`, and test guards (`INTEGRITY_CMS_ADMIN_TOKEN` is now the sole canonical env var). Removed dead `og_image_mode` seed/allowlist key from `dom_schema_105.py`, `dom_security.py`, and `README.md`.
  - **Shared Utilities & Naming Consistency**: Added `src/infra/inf_time.py` (`utc_now_iso`, `utc_today_iso`, `utc_stamp_compact`) replacing `12` scattered inline `datetime.now(timezone.utc)` calls and `_utc_now()`. Removed redundant `slugify()` alias from `svc_entity_crud.py` and switched all callers to `sanitize_slug()`. Standardized `cms_paths` -> `paths` in `bp_editorial.py` and `bp_editorial_categories.py`, and `site_base_url` -> `base_url` in `BuildContext` and `svc_site_builder.py`.
  - **Blueprint Flash & Error Negotiation**: Added `wants_html_response()` to `src/web/ui_components.py`. Migrated `bp_system.py` off `session["_sys_flash"]` and `bp_publisher.py` off hand-rolled `quote(...)` redirects onto canonical `redirect_with_flash(..., "err" / "info")`, and added HTML flash negotiation to `bp_portfolio.py` GitHub import.
  - **Structural Cohesion**: Extracted `_register_error_handlers()` and `_register_blueprints()` from `create_app()` in `src/web/app.py`. Moved canonical `ensure_default_editorial_category()` from `svc_lifecycle.py` into `svc_entity_crud.py` to remove the function-local lazy import. Collapsed duplicate `manifest_path` properties in `inf_db_105.py` and `svc_site_registry.py` onto private string helpers so `CMSPaths.manifest_path` is the single public property.
- **Verification**: `154` tests discovered (`153` passed, `1` skipped, `0` failures in both clean and leaked-token runs), `cms_cli.py build` (`12` pages, `0` violations) + `cms_cli.py lint` (`0` violations).

## V460 / PKG127 (2026-12-14T02:33:37Z)
- **Self-Audit Remediation (`SA-01`..`SA-05`)**:
  - **SA-01 (M-10)**: Implemented `_negotiated_error()` in `src/web/app.py` across `MFDBCoreError`, `OperationConflictError`, and `ValueError` handlers so browser navigations (`Accept: text/html`) receive styled HTML error pages while API clients retain JSON responses.
  - **SA-02 (N-08 / L-12)**: Updated `_purge_legacy_flat_brand_rows()` to unlink legacy flat brand files on disk when `branding/<fname>` exists, and removed the 3 orphan flat files from `storage/internal1/data/assets/`.
  - **SA-03 (N-12)**: Guarded `<link rel="canonical">` and `<meta property="og:url">` behind `is_public` alongside `og:image` in `EditorialRenderer._build_meta_head_tags()` so loopback/empty `base_url` never emits invalid relative canonical/OG URLs.
  - **SA-04 (N-09)**: Added `/publish/preview/open` to `EXPECTED_ROUTES` and added bidirectional `test_live_url_map_has_no_untracked_routes()` in `tests/test_phase4_admin_app.py`.
  - **SA-05 (D-01)**: Updated `README.md` version/package/test badges and runtime dependencies (`markdown`), and added a stderr notice in `cms_run.py` when binding `0.0.0.0`/`::` without `INTEGRITY_CMS_TRUSTED_HOSTS`.
- **Verification**: `154` tests discovered (`153` passed, `1` skipped, `0` failures in both clean and leaked-token runs), `cms_cli.py build` + `cms_cli.py lint` 0 violations.

## V460 / PKG126 (2026-12-14T02:13:57Z)
- **Step 1 (Wave D1 - Regressions)**:
  - **N-01 / N-19**: Updated `/system` Protected Factory Reset form with typed active slot-key confirmation (`confirm_slot_key`) + `confirm_reset=yes` checkbox and HTML flash-redirect negotiation for browser submits (preserving JSON responses for API clients).
  - **N-02 / N-15**: Auto-trusted configured `--host` (`bind_host`) in `create_app()` / `cms_run.py` so token-authenticated LAN deployments work without manual env overrides; gated `"testserver"` to `app.config["TESTING"]` only.
  - **N-03**: Aligned `.chip`, `.flash-info`, `.flash-err`, and `.muted` in `resources/scripts/admin-shell.css` to admin tokens (`--elev`, `--surf`, `--red`, `--bdr`, `--muted`) and `.becss-card__tag` in `02_cards_grid.css` to `--accent-red`.
  - **N-05**: Added `{{ META_HEAD_TAGS }}` to `resources/themes/default/templates/scaffold_content_page.html` so standalone `page_type="page"` outputs emit canonical, RSS alternate, OpenGraph, and Twitter Card tags.
  - **N-21**: Added dual-shape (dict and raw list/tuple row) manifest parsing in `svc_lifecycle.bootstrap_cms()`.
- **Step 2 (Wave D2 - Half-Fixes, Security & Data Hygiene)**:
  - **N-06 / RTA-32**: Added shared `escape_user_text()` in `src/domain/dom_security.py` and applied it across metadata, cards, home widgets, nav, and feed emitters so metadata-borne `{{ TOKEN }}` strings never abort builds.
  - **N-07 / RTA-31**: Removed `staging_dir/standalone_apps` during incremental builds whenever the `apps` archetype gate is disabled.
  - **N-04 / N-18**: Added deterministic UUID-sorted `BuildContext.author_slug()` shared by both `EditorialRenderer._build_author_byline()` and `render_author_profiles()`, plus `record_uuid` fallback on author-archive card slugs.
  - **N-08 / L-12**: Backfilled NULL `asset_domain`, `asset_media_type`, `asset_role`, and `asset_keep_unused` on existing brand `MediaAsset` rows and purged the 3 legacy flat duplicate brand rows from live `internal1`.
  - **N-12 / N-13 / N-16 / N-17**: Omitted `og:image` when `base_url` is empty/loopback, added strict unknown-field validation to `SiteRegistryService._add_record()`, locked page slug uniqueness check + insert under `db.write_lock()`, and ran secret scrubbing before Stage 8 lint across `.html`/`.xml`/`.json`/`.js`/`.css`/`.txt`.
- **Step 3 (Wave D3 & D4 - Polish, Systems, Tests & Docs)**:
  - **N-09 / Q-04, N-10, N-11**: Updated `EXPECTED_ROUTES` in `tests/test_phase4_admin_app.py`, fixed V456 wording in `dev/change-log.md`, and wired dynamic `Release_Version` (`get_project_version()`) into `build_schema_blueprint_doc()`.
  - **M-10, L-05, L-14, Feed Polish**: Added HTML error negotiation on app error handlers, rebound rotating log sink on slot switch in `bp_sites.py`, added `requirements.txt`, stabilized JSON Feed `urn:uuid:` item IDs while omitting empty `date_published`, added RSS autodiscovery on home and editorial feed templates, and updated `README.md` / `DOMAIN_ONTOLOGY_MAP_RECIPE.md` headers.

## V459 / PKG125 (2026-12-13T11:49:44Z)
- **Pages-Feed Scoped Deep Audit & Red-Team Follow-Up Remediation (Wave A - Critical & High)**:
  - **C-01 & M-09**: Upgraded `DB105Gateway.write_lock()` to thread-local re-entrant tracking, added `sync_entity_schema()` and strict `_validate_known_fields()` raising `ValueError` on unknown keys, wired `bootstrap_cms()` to sync missing tables/fields on existing DBs, and migrated live `storage/internal1` (`MediaAsset` and `PageRecord`, `verify_errors: []`).
  - **C-02 & M-11**: Wrapped `factory_reset()` in `acquire_operation_lock(paths, "factory_reset")` (`409` on contention), preserved `tmp/` during selective wipe, and enforced mandatory `confirm_reset=yes` checkbox (`400` without).
  - **H-01 & H-10**: Added `_is_trusted_host()` DNS-rebinding protection in `src/infra/inf_web_shell.py` (`400` on untrusted `Host` header) and refused `--debug` on non-loopback hosts in `cms_run.py` (exit `2`).
  - **H-02 & M-02**: Gated `render_author_profiles()` on `archetypes["editorial"]`, filtered strictly to `page_status == "published"`, respected `page/` vs `blog/` prefix, and deduplicated colliding `author_slug` values (`-2..`).
  - **H-03**: Neutralized `{{` / `}}` to `&#123;&#123;` / `&#125;&#125;` in `src/domain/dom_security.py:sanitize_html()` so prose containing double braces never aborts Stage 8 builds.
  - **H-04**: Updated `/system/export/db` in `src/web/blueprints/bp_system.py` to pack both `site_master/` and `content_bodies/`.
  - **H-05**: Made `_seed_brand_assets_into_storage()` idempotent so existing customized brand assets and thumbnails are never overwritten.
  - **H-06**: Routed `editorial_duplicate()` through `_ensure_unique_page_slug()` and preserved `page_og_asset_fk`.
  - **H-07**: Formatted RSS 2.0 `<pubDate>` as RFC-822 via `email.utils.format_datetime()` in `src/domain/dom_seo_generator.py`.
  - **H-08**: Added `{{ META_HEAD_TAGS }}` to editorial page/post templates emitting `<link rel="canonical">`, RSS `<link rel="alternate">`, OpenGraph (`og:type`, `og:title`, `og:description`, `og:url`, `og:image` with `page_og_asset_fk -> page_featured_asset_fk -> branded backdrop` fallback), and `twitter:card`.
  - **H-09**: Extracted `_copy_incremental_safe()` (skipping symlinks/dotfiles) and `_prune_stale_incremental_html()` (deleting stale `.html` while preserving `standalone_apps/`).
- **Wave B & C - Medium, Low, Test Integrity & Drift**:
  - **M-01 & M-06**: Added `_cat_active_present=1` hidden input so unchecking `cat_active` creates an inactive category (`False`), plus UI warning when editing category slugs.
  - **M-05**: Kept Home Zone 3 (`_build_home_featured_cards()`) strictly pages-only (removed mixed `ProjectShowcase` cards).
  - **M-08**: Added `timeout=600` + `TimeoutExpired` handling to Cloudflare `wrangler` subprocess in `src/services/svc_cloudflare.py`.
  - **M-14**: Added Stage 8 `_scrub_emitted_secrets()` redacting resolved vault secrets from emitted `.html`/`.xml`/`.json` files.
  - **M-15**: Filtered Featured & OG asset pickers to `asset_media_type in ("image", "gif")`.
  - **L-01, L-06, L-15**: Defined missing CSS classes (`.chip`, `.flash-info`, `.flash-err`, `.row`, `.muted`, `.becss-card__tag`), returned exit `1` from `cms_cli.py reset` on verify errors, and removed unused `LOGGER` declarations.
  - **Q-01..Q-06 & D-04**: Fixed vacuous Policy 10.6 test, removed ghost non-schema fields from tests, clarified V456 audit summary wording, and added `tests/test_v459_wave_abc_remediation.py` (10 regression tests).
- **Verification**: `140` unit tests (`139` passed, `1` skipped, `0` failures in both clean and leaked-token runs), `cms_cli.py build` + `cms_cli.py lint` 0 violations.

## V458 / PKG124 (2026-12-13T10:46:54Z)
- **Termux Pagination Test Determinism Fix**: Assigned explicit descending `page_created_at`/`page_updated_at` timestamps (`2026-06-01T12:19:00Z` down to `12:06:00Z`) in `tests/test_v4_advanced_page_category_mgmt.py:test_static_build_categories_hub_pagination_and_syndication_feeds` so `Release Note 1..12` always sort onto Page 1 and `Release Note 13..14` onto Page 2 regardless of disk speed or wall-clock tick boundaries.

## V458 / PKG123 (2026-12-13T08:41:30Z)
- **Logging & Observability Audit Remediation (`LOG-01`..`LOG-06`)**:
  - **LOG-01**: Created `src/infra/inf_logging.py` (`configure_logging`, `RotatingFileHandler` at `tmp/integrity_cms.log`, `redact_secret`) wired into `cms_run.py` and `src/web/app.py`.
  - **LOG-02**: Added `LOGGER.warning` security audit logging before `abort(401)`, `abort(403)`, and `abort(429)` in `src/infra/inf_web_shell.py`.
  - **LOG-03**: Added `X-Request-ID` correlation headers, logged app-level `MFDBCoreError`/`OperationConflictError`/`ValueError` handlers, and exposed `GET /health` in `src/web/app.py`.
  - **LOG-04**: Moved `build.log` truncation inside `acquire_operation_lock` in `src/services/svc_site_builder.py`, upgraded log stamps to ISO-8601 UTC + `[slot=...]`, and added bounded tail reads in `src/web/blueprints/bp_publisher.py`.
  - **LOG-05 & LOG-06**: Instrumented caught exceptions in `inf_secrets.py`, `svc_lifecycle.py`, `svc_github.py`, `svc_preview_server.py`, and `svc_cloudflare.py`, and redacted `CLOUDFLARE_API_TOKEN` from `wrangler` `stdout`/`stderr`.
- **File System & Storage Hygiene Audit Remediation (`FS-01`..`FS-06`)**:
  - **FS-01**: Scoped thumbnail filenames by domain + filename via `thumbnail_filename()` in `src/services/svc_media.py`, `bp_media.py`, and `svc_lifecycle.py` (eliminating cross-domain/extension collisions and cross-deletions).
  - **FS-02**: Replaced PID-only staging/prev dirs with unique `tempfile.mkdtemp` / nonce names and stale `.build_staging_*`/`.build_prev_*` cleanup on build.
  - **FS-03**: Added root `.beignore`, updated `.gitignore` for per-slot `build/` and `data/tmp/`, and removed stale `storage/tmp/build.log`.
  - **FS-04**: Upgraded `/system/export/<target>` in `bp_system.py` to nonce-suffixed atomic temp-file ZIP writes with guaranteed failure cleanup.
  - **FS-05**: Scoped `MediaService.swap_default_backdrop()` strictly to active slot `assets/branding/` so `resources/` remains immutable at runtime.
  - **FS-06**: Added `.nomedia` marker creation in `bootstrap_cms()` for slot `assets/` and `builds_dir.parent` (and skipped dotfiles during asset copy).
- **Verification**: `130` unit tests (`129` passed, `1` skipped, `0` failures in both clean and leaked-token runs), `cms_cli.py build` + `cms_cli.py lint` 0 violations.

## V457 / PKG122 (2026-12-13T08:13:47Z)
- **Technical Debt & Maintainability Audit Remediation (`TDM-01`..`TDM-06`)**:
  - **TDM-01**: Decomposed `src/services/svc_site_builder.py` (`1,041` LOC -> `576` LOC) by extracting `src/services/svc_build_assets.py` (asset copying, unused asset pruning, `.build_hash.sha256`, atomic staging swap) and `src/services/svc_build_feeds.py` (category feeds, pagination, author profiles, gallery/media).
  - **TDM-02**: Split `src/web/blueprints/bp_editorial.py` (`900` LOC -> `524` LOC) by extracting `/editorial/categories*` routes into `src/web/blueprints/bp_editorial_categories.py` (registered in `src/web/app.py`).
  - **TDM-03**: Created single-source-of-truth `src/infra/inf_version.py` (`get_project_version()` reading `bejson_project.json`) and wired `VERSION = get_project_version()` into `cms_cli.py`, `cms_run.py`, and `src/web/app.py`.
  - **TDM-04**: Scoped `AuthRateLimiter` per Flask app instance at `app.extensions["cms_auth_rate_limiter"]` in `src/infra/inf_web_shell.py` (removing process-global rate-limit state).
  - **TDM-05**: Added `ensure_libraries_105()` in `src/lib/__init__.py` and eliminated all `13` implicit `import src.lib  # noqa: F401` side-effect imports across first-party modules.
  - **TDM-06**: Extracted shared admin UI helpers into `src/web/ui_components.py` and partitioned `get_canonical_entities()` in `src/domain/dom_schema_105.py` into `_core_cms_entity_specs()` and `_archetype_entity_specs()`.
- **Test Coverage & Quality Audit Remediation (`TCQ-01`..`TCQ-06`)**:
  - **TCQ-01**: Created `tests/_test_env_guard.py` (`scrub_admin_token_env`) and wired it across all Flask test suites, eliminating all `30` host-env `INTEGRITY_CMS_ADMIN_TOKEN` leakage `401` failures.
  - **TCQ-02**: Added `tests/test_v457_audit_remediation.py` covering all `15` previously zero-hit admin routes (`bp_editorial`, `bp_system`, `bp_media`, `bp_portfolio`, `bp_archetypes`, `bp_publisher`, `bp_sites`).
  - **TCQ-03**: Added `_AllowlistHTMLSanitizer` regression tests for self-closing tags, named entities, and numeric character references (`dom_security.py`).
  - **TCQ-04**: Added render and XSS/URL sanitization tests for all 4 secondary home page widgets (`bulletin_banner`, `category_spotlight`, `quick_links`, `custom_html_card`).
  - **TCQ-05**: Strengthened `tests/test_v445_coverage_remediation.py:165` e-book assertion from `assertIn("ok", ...)` to `assertTrue(ebook_payload.get("ok"), ebook_payload)`.
  - **TCQ-06**: Added standard `playwright.sync_api` fallback in `tests/test_playwright_e2e.py` when `termux_playwright` is unavailable.
- **Verification**: `125` unit tests (`124` passed, `1` skipped, `0` failures in both clean and leaked-token environments), `cms_cli.py build` + `cms_cli.py lint` 0 violations, `0` residual `# noqa: F401` imports.

## V456 / PKG121 (2026-12-13T06:30:35Z)
- **Red Team Adversarial Security Audit & Hardening** (Initial Score: `44/100 FAIL` -> Post-Refactor: `controls verified PASS`):
  - Wrapped `EntityCRUDService.set_site_config()` in `self.db.write_lock()` and added atomic batched `set_site_configs()` across `bp_home_editor.py` and `bp_system.py` to eliminate site-config TOCTOU races.
  - Synchronized `POST /system/export/<target>` behind `acquire_operation_lock` + `DB105Gateway.write_lock()` via `_write_locked_export_zip()` to prevent torn ZIP snapshots during concurrent writes.
  - Added `file_path.is_symlink()` guard in `GET /publish/download-zip` (`bp_publisher.py`) to block symlink traversal leaks.
  - Removed all 5 residual inline `style='margin:0;'` attributes across `bp_apps.py`, `bp_archetypes.py`, `bp_dashboard.py`, and `bp_media.py` (replaced with `icms-inline-form`) and tightened Admin CSP to `style-src 'self'` (removed `'unsafe-inline'`).
  - Added opt-in `INTEGRITY_CMS_SECURE_COOKIES` toggle for `SESSION_COOKIE_SECURE` (`src/web/app.py`) and bounded `_AUTH_FAIL_WINDOWS` at `4096` tracked IPs with stale/oldest eviction (`src/infra/inf_web_shell.py`).
  - Synchronized `VERSION = 456` across `src/web/app.py` and `cms_run.py` and added debug/warning logging on caught exception handlers (`inf_web_shell.py`, `svc_lifecycle.py`, `dom_home_widgets.py`).
  - Added 5 red-team regression tests in `tests/test_v456_red_team_hardening.py`.
- **Verification**: `120` unit tests (`119` passed, `1` skipped), `cms_cli.py build` + `cms_cli.py lint` 0 violations.

## V455 / PKG120 (2026-12-13T06:22:22Z)
- Promoted `Uncategorized` (`cat_slug='uncategorized'`) to a first-class, seeded, protected default editorial `Category` record; unassigned pages auto-assign to `Uncategorized`, timestamps always populate on page creation, and deleting any other editorial category reassigns its pages to `Uncategorized`.
- Redesigned editorial blog post cards (`dom_card_renderer.py`, `02_cards_grid.css`) with clean top-to-bottom hierarchy (category kicker -> clamped headline -> clamped excerpt -> pinned bottom footer), removed duplicate title/category overlay clutter, replaced raw `YYYY-MM-DD PT` / `0000-00-00 PT` text with clean human-readable Pacific dates (e.g. `Jul 1, 2026`), and added monogram author chips.
- Applied Elton's flat seamless, zero-halo-border, restrained-background UI standard across public theme tokens/skeletons (`tokens.css`, `00..05.css`) and Admin UI buttons (`admin-shell.css`), and recorded the directive in `AGENTS.md` and `dev/UIPref.md`.
- Verification: 115 unit tests (`114` passed, `1` skipped), `cms_cli.py build` + `cms_cli.py lint` 0 violations.

## V454 / PKG119 (2026-12-12)
- **Home Page Widget System & Schema-Driven Home Page Editor**:
  - Added Tier 3 declarative widget registry `src/domain/dom_home_widgets.py` (`HOME_WIDGET_REGISTRY`) with slot-size compatibility (`8x3` vs `4x4`), zero-CDN pure-CSS BECSS output, strict HTML/URL sanitization, Pacific `YYYY-MM-DD PT` dates, and Author placeholder fallbacks.
  - Built default Top `8x3` `news_latest_bulletin_feed` widget (5-lane lead story + 3-lane recent headlines rail + fallback bulletin), default Left & Right `4x4` customizable Call-to-Action (`cta_card`) widgets (plus swappable `category_spotlight`, `quick_links`, `custom_html_card`, `bulletin_banner`, `none`), and configurable Featured Posts feed below (`home_featured_*` + lead-post deduplication).
  - Added modular `resources/themes/default/styles/skeletons/05_home_widgets.css` + `--home-row-unit` / `--home-widget-gap` tokens in `tokens.css` (zero hardcoded hex, zero curvature, responsive stacking at `<= 768px`).
  - Added Tier 5 `/home-editor` & `/home-editor/save` blueprint (`src/web/blueprints/bp_home_editor.py`) with auto-generated param forms, Save / Save & Build actions, and sidebar navigation link.
- **Periodic Backlog #4 Completed (`dev/TODO.md` updated)**:
  - Added sliding-window per-IP auth failure rate limiter (429 after 10 failures/60s, cleared on valid auth) in `src/infra/inf_web_shell.py`, removed inline `style="margin:0;"`, and removed `#4` from `dev/TODO.md`.
- **Verification**: `111` unit tests (`110` passed, `1` skipped), `cms_cli.py build` + `cms_cli.py lint` zero violations.

## V453 / PKG118 (2026-12-12)
- **Pages & Categories Hardening (Pages-Only Scope Freeze)**:
  - Scoped Admin Page form, Page filter, and `/editorial/categories` strictly to `editorial` categories (`bp_editorial.py`), added non-empty `cat_name` validation and `_ensure_unique_category_slug`, and replaced `"None"` with `"Uncategorized"`.
  - Upgraded single-page breadcrumbs in `dom_strategy_renderers.py` to clickable `category/<slug>/index.html` links (with `Uncategorized` fallback), wired automatic 3-card same-category `RELATED_CARDS` (excluding self), added hierarchical parent-child category breadcrumbs, and added `.becss-empty-state` for empty category feeds.
- **Sidebar Scrolling Containers**:
  - Fixed desktop sticky `.sidebar` (`height:calc(100vh - var(--header-h)); max-height:calc(100dvh - var(--header-h)); overflow:hidden`) and flex scroll trap (`flex:1 1 0%; min-height:0; overflow-y:auto; overscroll-behavior:contain`) across Admin (`admin-shell.css`) and Public drawer (`00_base_chrome.css`).
- **Periodic Backlog #3 Completed (`dev/TODO.md` updated)**:
  - Added deterministic `.build_hash.sha256` digest emission at Stage 8 in `svc_site_builder.py` and lock-synced dotfile-free `/publish/download-zip` export in `bp_publisher.py`. Removed `#3` and already-implemented `#9` from `dev/TODO.md`.
- **Verification**: `108` unit tests (`107` passed, `1` skipped), `cms_cli.py build` + `cms_cli.py lint` zero violations.

# IntegrityCMS Change Log

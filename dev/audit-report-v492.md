# IntegrityCMS V492 / PKG159 - Consolidated Audit Report
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`

Generated: 2026-12-20
Baseline: `IntegrityCMS` `V492 / PKG159` (`266` tests: `265` passed, `1` skipped Playwright E2E; `0` lint violations; `13` pages built with `0` fluff/token violations)

## Summary Status

| Audit | Scope | Status | Open Findings |
| --- | --- | --- | --- |
| Paths Cohesion & Best Practices | `CMSPaths`, snapshots, reset, route builders, `sitemap.xml` | **Remediated in V492 / PKG159** | 0 critical/high (3 remaining `svc_media.py` joins tracked under Audit #17) |
| Audit #17: Dead Code, Bloat & Redundancy | Unreferenced symbols, legacy schemas, duplicates, caches | **Logged - Ready for V493** | 7 actionable items + 2 held (templates, `libraries_105`) |
| Audit #08: Concurrency, Locking & Race Conditions | Locks, TOCTOU, deadlocks, slot switching, idempotency | **Logged - Ready for V493** | 4 High, 2 Medium, 1 Low |
| Performance & I/O Efficiency | N+1 reads, redundant decodes/writes, streaming, pagination | **Logged - Ready for V493** | 4 High, 3 Medium, 1 Low |

## 1. Paths Cohesion & Best Practices (Remediated in V492 / PKG159)

- Added `projects` (`paths.projects_media_dir`) to `CMSPaths.ensure_runtime_dirs()`, `svc_snapshot.py` (`_ALLOWED_SLOT_ROOTS` + `_slot_dir_pairs`), and `svc_lifecycle.py` (`_reset_wipe_dirs`).
- Added confined `CMSPaths.project_dir(slug)`, `CMSPaths.branding_assets_dir`, `CMSPaths.asset_domain_dir(domain)`, `CMSPaths.ebook_compiled_dir`, and `CMSPaths.ebook_stage_dir` (`src/infra/inf_paths.py`).
- Created `src/domain/dom_routes.py` as single source of truth for editorial, documentation, and project media relative URLs across `dom_bulletins.py`, `dom_home_widgets.py`, `dom_projects.py`, and `dom_strategy_renderers.py`.
- Deduplicated legacy `projects/<slug>/<sub_slug>/index.html` compatibility aliases from `sitemap.xml` in `src/services/svc_site_builder.py` while keeping flat canonical `projects/<slug>/<sub_slug>.html` indexed.
- Verified with `tests/test_v492_paths_cohesion_remediation.py`.

## 2. Audit #17: Dead Code, Bloat & Redundancy Manifest

| Order | Category | Path / Symbol | Size / LOC | Proof Unused or Duplicated | Safe Action |
| ---: | --- | --- | --- | --- | --- |
| 1 | Cache bloat | `**/__pycache__/*.pyc` (137 files) | 2,392,749 B (34.3% of working tree) | Generated Python bytecode caches; already excluded from release ZIPs. | Delete all `__pycache__` dirs; enforce `PYTHONDONTWRITEBYTECODE=1`. |
| 2 | Runtime bloat | `storage/internal1/` (56 files + `tmp/build.log`) | 179,256 B | Ephemeral runtime build + slot state; excluded from release ZIPs. | Keep ignored; wipe before archival if cleaning working tree. |
| 3 | Dead symbol | `src/web/ui_components.py:59` `render_card()` | 4 LOC | 0 references in `src/` and 0 references in `tests/`. | Delete function directly. |
| 4 | Dead property | `src/infra/inf_paths.py:190` `CMSPaths.mfdb_root` | 2 LOC | 0 references in `src/` and 0 references in `tests/`; legacy alias for `active_data_dir`. | Delete property directly. |
| 5 | Dead legacy schemas | `blueprints/{editorial,documentation,portfolio,video_hub}/schemas/**` (16 `.bejson` files) | 17,169 B | 0 references to `104a.mfdb.bejson` or `schemas/data/` in `src/` or `tests/`. Only `blueprint_manifest.bejson` is referenced (`dom_schema_105.py:489-510`). | Delete the 4 `schemas/` subdirectories; keep the 4 `blueprint_manifest.bejson` files. |
| 6 | Duplicate path joins | `src/services/svc_media.py:312,543,577` | 3 call sites | Duplicates `CMSPaths.asset_domain_dir()` (`inf_paths.py:221`) and `CMSPaths.branding_assets_dir` (`inf_paths.py:217`). | Replace direct `paths.assets_dir / ...` joins with `CMSPaths` helpers. |
| 7 | Duplicate regex logic | `svc_media.py:167,261`, `svc_projects.py:48` | 3 helpers | Separate `re.sub(r"[^A-Za-z0-9._-]+", ...)` sanitizers alongside `dom_security.sanitize_slug()`. | Consolidate into one shared filename-stem sanitizer in `dom_security.py`. |
| 8 | Duplicate templates | `scaffold_{document,blog_post,project_showcase}.html` vs `skeletons/{documentation,editorial,portfolio}/page.html` | 10,273 B duplicated (3 pairs) | Identical SHA-256 hashes (`6a0f20998ddb`, `129475513337`, `0b18bf66d669`); both sets referenced in `src/` and `tests/`. | Hold for dedicated template-unification pass with test updates. |
| 9 | Vendored library overhead | `src/lib/libraries_105/Lib_PY/{Graphics,Standards,Tax_Scaffolds,Taxonomies}/` (30 `.py` files) | 606,049 B source (995,194 B w/ `__pycache__`) | 0 direct imports from `src/` (only `Core`, `IntegrityCMS`, `EBook`, `AI_Core` imported). | Hold per standing `libraries_105` immutability rule unless explicitly authorized. |

Verified clean surfaces: `0` unused CLI flags, `0` unused CSS class selectors (exact-token check), `0` orphaned Flask blueprints/routes, `0` unreferenced HTML templates, `0` stale `.zip`/`.bak`/screenshot files in source trees.

## 3. Audit #08: Concurrency, Locking & Race Condition Table

| Severity | File:Line | Competing Actors | Failure Interleaving | Exact Synchronization Fix |
| --- | --- | --- | --- | --- |
| **HIGH** | `src/services/svc_lifecycle.py:89,92,96` | Two processes/threads calling `acquire_operation_lock()` on a stale lock file. | Actor A detects dead PID, pauses before `unlink()`; Actor B evicts stale lock and creates a live `O_EXCL` lock; Actor A resumes and unlinks Actor B's live lock, allowing Actor C concurrent entry. | Verify `(st_dev, st_ino)` or atomically rename stale lock before unlinking (or serialize eviction under a short `ResilientPIDLock`). |
| **HIGH** | `src/services/svc_media.py:317-349, 395-431` | Two Flask threads uploading the same file or registering the same external URL. | Both call `load_records("MediaAsset")` without `write_lock()`, miss SHA-256 dedup, race on `dest_path.exists()` -> `os.replace()`, and insert duplicate `MediaAsset` / `ExternalMedia` rows. | Keep validation/hashing outside lock; wrap dedup check, collision check, `os.replace`, and record creation inside `with self.db.write_lock():`. |
| **HIGH** | `src/services/svc_media.py:477-490` | Thread A calling `delete_asset(uuid)` vs Thread B calling `upload_media()` with the same filename. | Thread A deletes DB row (L484); Thread B uploads same filename and inserts new DB row; Thread A unlinks Thread B's new file (L487), leaving a dangling DB record. | Hold `with self.db.write_lock():` across delete + unlink, and skip `unlink()` if another `MediaAsset` row references the filename. |
| **HIGH** | `src/services/svc_site_builder.py:160-165` | `StaticSiteBuilder.build()` (`active_operation.lock`) vs concurrent Admin CRUD writes (`site_master.lock`). | Stage 1 verify and Stage 3 snapshot read 16 tables sequentially without `db.write_lock()`, risking torn cross-table reads or false FK failures on concurrent writes. | Acquire `with self.db.write_lock():` around Stage 1 + Stage 3 snapshot load; release before Stage 4+ rendering/disk I/O. |
| **MEDIUM** | `src/infra/inf_db_105.py:72,79-96` | Two distinct `DB105Gateway(paths)` instances in the same thread for the same `db_lock_path`. | Instance 1 sets `self._lock_state.depth = 1` on its own `threading.local()`; Instance 2 sees `depth == 0` and self-deadlocks until 10s timeout. | Move re-entrancy depth to a module-level `threading.local()` dict keyed by `str(self.paths.db_lock_path.resolve())`. |
| **MEDIUM** | `src/web/blueprints/bp_sites.py:39-53,193-199`, `src/services/svc_site_registry.py:304-310` | Thread A posting `/sites/switch` vs Thread B serving any other blueprint route. | Other blueprints read `current_app.config["CMS_PATHS"]` without `CMS_STATE_LOCK`, and `_rebind_preview()` mutates `preview_manager.paths` without `preview_manager._lock`. | Add `PreviewServerManager.rebind(new_paths)` under `self._lock`; snapshot `(CMS_PATHS, PREVIEW_MANAGER)` into `flask.g` under `CMS_STATE_LOCK` in `before_request`. |
| **LOW** | `bp_editorial.py:402`, `bp_docs.py:317`, `bp_bulletins.py:133`, `bp_projects.py:397` | Duplicate POST submissions (double-click / network retry). | Session-scoped CSRF passes on both POSTs, creating duplicate records (`-2` slugs or duplicate bulletins). | Add single-use submission nonce consumed atomically on POST plus client-side submit lock in `becss-site.js`. |

## 4. Performance & I/O Efficiency Audit - Hot-Path Table

| Severity | File:Line | Bottleneck Pattern | Complexity / I/O Impact | Concrete Optimization |
| --- | --- | --- | --- | --- |
| **HIGH** | `src/infra/inf_db_105.py:233-243` (`load_records`, `get_record_by_uuid`) | Uncached full-file disk read + JSON parse + linear scan on every `get_record_by_uuid()` / `load_records()` call (e.g., `bp_editorial.py:78` loops `get_record()` per FK). | `O(N)` disk read + JSON decode per lookup; `O(K * N)` on FK validation loops. | Add an `(mtime_ns, size)`-keyed in-memory read cache per `(manifest_path, entity_name)` storing both the row list and an `O(1)` `{record_uuid: row}` map, invalidated on writes under `write_lock()`. |
| **HIGH** | `src/services/svc_lifecycle.py:537-573` (`get_dashboard_summary`) | Synchronous full `db.deep_verify()` (all 16 MFDB tables + FK graph) plus 9 separate `load_records()` + `get_site_config_map()` + `ArchetypeRegistry` on every `/` dashboard GET. | 27+ full BEJSON file reads and JSON parses per dashboard render. | Memoize `deep_verify()` keyed by max mtime across `site_master/data/*.bejson` and compute counts from the same cached table reads. |
| **HIGH** | `src/services/svc_site_builder.py:124, 644-656` (`_scrub_emitted_secrets`, `_stage8_lint_outputs`) | Redundant 3x disk re-read of every emitted HTML file: written at L196, re-read at L124 (secret scrub), re-read at L648 (`audit_template`), and re-read at L653 (`find_unreplaced_tokens(html_file.read_text())`). | `3 * P` redundant disk reads for `P` generated pages on every build. | Run secret scrubbing and `find_unreplaced_tokens()` directly on the in-memory `emitted[route]` strings before writing to disk. |
| **HIGH** | `src/services/svc_projects.py:269-271, 285-295`, `bp_editorial.py:792-794`, `bp_editorial_categories.py:368-378`, `bp_sites.py:262-266` | Per-row `update_record()` inside `for` loops when detaching `K` linked records or toggling archetypes. | `O(K)` full BEJSON file read-serialize-atomic-replace cycles per bulk operation. | Add `DB105Gateway.batch_update_records(entity_name, updates_by_uuid)` to apply all row updates in memory and perform 1 atomic write per entity table. |
| **MEDIUM** | `src/services/svc_build_assets.py:41`, `svc_snapshot.py:136,292`, `bp_publisher.py:202`, `bp_system.py:233,257`, `bp_apps.py:50` | Full-file `read_bytes()` / `uploaded.read()` / in-memory `io.BytesIO` ZIP buffers (up to 50-128 MiB uncompressed). | 2-3x payload RAM spikes on mobile/Termux during hashing, snapshot export/restore, or large app uploads. | Stream SHA-256 hashing in 64 KiB chunks, stream uploads via `SpooledTemporaryFile`, and stream ZIP downloads from a temporary file with `send_file()`. |
| **MEDIUM** | `src/services/svc_media.py:203, 230, 337` (`_validate_raster_bytes`, `_is_animated_webp`, `upload_media`) | Raster images opened and decoded by Pillow 2-3 times per upload (verify, animated-WebP check, then size/thumbnail generation). | 2-3x redundant image decode CPU and memory per upload. | Extract `(width, height, is_animated)` and generate the thumbnail in a single post-verify `Image.open()` pass. |
| **MEDIUM** | `src/services/svc_media.py:638-651` (`audit_media_integrity`) | `PageRecord` loaded and parsed twice consecutively (L641 `page_featured_asset_fk`, L642 `page_og_asset_fk`). | 2x redundant full `PageRecord` table read + parse per integrity audit. | Group `fk_sources` by entity (`("PageRecord", ("page_featured_asset_fk", "page_og_asset_fk"))`) so each table is read once. |
| **LOW** | `bp_bulletins.py:79`, `bp_video_hub.py:22`, `bp_media.py:136`, `bp_editorial_categories.py:220` | Unpaginated admin list routes render all rows into one HTML response. | Linear DOM and response-size growth as collections scale. | Reuse a shared `?page=&per_page=50` pagination helper in `ui_components.py` across those 4 blueprints. |


## Remediation Status (V493 / PKG160)
- **Status:** All actionable items from Audit #17 (Dead Code/Bloat), Audit #08 (Concurrency/Locking), and Performance & I/O Efficiency Audit have been remediated in **V493 / PKG160**.
- **Intentional Holds Preserved:** `src/lib/libraries_105/` kept 100% intact; 3 duplicate template pairs kept untouched to preserve existing template test parity.
- **Regression Coverage:** Verified by `tests/test_v493_audit_remediation.py` plus full test suite, `cms_cli.py lint`, and `cms_cli.py build`.


## Audit #06: Memory & Resource Leak Audit (Remediated in V494 / PKG161)
- **High (`src/infra/inf_db_105.py:68-69, 255, 305`):** Converted unbounded `_ENTITY_READ_CACHE` and `_VERIFY_CACHE` to bounded `OrderedDict` LRU caches (`128`/`32`) with `clear_db_caches()` wired into `factory_reset()` and `restore_slot_snapshot()`.
- **High (`src/web/blueprints/bp_system.py:256`):** Fixed `CMS_PREVIEW_MANAGER` typo to `PREVIEW_MANAGER` so snapshot restore stops the live preview server before deleting `builds_dir`.
- **High (`src/services/svc_preview_server.py:96-103`):** Added weakref-backed `atexit` shutdown hook in `PreviewServerManager.start()` to close the TCP socket and join the background thread on process exit.
- **Medium (`src/services/svc_preview_server.py:151`):** Replaced unreaped `subprocess.Popen` for Android `am start` with `subprocess.run(..., timeout=5, check=False)`.
- **Low (`src/services/svc_media.py:270-273, 567-569, 599-600`):** Closed derived Pillow `Image` buffers deterministically via `with` / `try-finally`.
- **Low (`src/infra/inf_secrets.py:38-55`):** Guarded raw `fd` with `os.close(fd)` if `os.fdopen()` raises before taking ownership.
- **Verified Clean:** `AuthRateLimiter` (`4096` IP cap), `RotatingFileHandler` teardown in `inf_logging.py`, `SpooledTemporaryFile` `call_on_close`, `system_export` `_MAX_RETAINED_EXPORTS` pruning, staging `finally: rmtree`, `urllib` `with` + 2 MiB cap, and static JS listeners/debounced resize timer.


## Audit #26: State Machine & Workflow Transition Audit (Remediated in V495 / PKG162)
- **High (`src/services/svc_site_registry.py:417-424`):** Added rollback of `(build_mode, external_build_root)` when `switch_active_slot()` fails inside `configure_build_mode()`.
- **High (`svc_site_builder.py`, `dom_strategy_renderers.py`, `dom_home_widgets.py`, `svc_build_feeds.py`):** Standardized `is_published_status(..., default='draft')` across all page emitters, feeds, and widgets, and defaulted unset `PageRecord.page_status` to `'draft'` on creation.
- **High (`src/web/blueprints/bp_editorial.py:530-539`):** Replaced binary toggle ternary with an explicit transition map so `archived` unarchives to `draft` rather than jumping straight to `published`.
- **Medium (`src/services/svc_apps.py:164-174`):** Wrapped `delete_app()` in `write_lock()` with rename-stash before DB delete and automatic restore on failure.
- **Medium (`svc_entity_crud.py`, `bp_bulletins.py`, `bp_docs.py`):** Centralized status enum validation in `EntityCRUDService._normalize_payload()` and rejected invalid status strings instead of silently coercing them to `'published'`.
- **Medium (`svc_lifecycle.py:534-549`, `svc_site_builder.py:170-174`):** Deferred `builds_dir` deletion in `factory_reset()` until after `bootstrap_cms()` + parity verification succeed, and added `.build_prev_*` crash recovery when `builds_dir` is absent.
- **Low (`src/services/svc_entity_crud.py:176-183`):** Reordered `update_record()` to write content body files before committing metadata updates.


---

## Audit #07 - Error Handling & Resilience Audit (Remediated in V496 / PKG163)

| # | Severity | Location | Finding | Status |
|---|---|---|---|---|
| 1 | High | `src/services/svc_site_builder.py:285-288` | Bare `except Exception: bulletins = []` silently masked corrupt BEJSON/MFDB faults. | Remediated (V496) |
| 2 | Medium | `src/services/svc_github.py:69-80, 93-97, 134-138` | Missing retry/backoff on transient `429`/`5xx`/timeout and raw `urllib` exception leaked to callers. | Remediated (V496) |
| 3 | Medium | `src/web/blueprints/bp_system.py:242-243, 260-261` | Snapshot download/restore flashed raw `OSError`/`RuntimeError` paths without server logging. | Remediated (V496) |
| 4 | Medium | `src/web/blueprints/bp_docs.py:485-521` | E-book compilation mutated `build/ebook_compiled` in place and defaulted unset `doc_status` to `"published"`. | Remediated (V496) |
| 5 | Medium | `src/services/svc_projects.py:377-391`, `src/services/svc_media.py:335-338` | Uncleaned `.part` files on write failure and orphaned project media when DB update fails. | Remediated (V496) |
| 6 | Low | `src/services/svc_preview_server.py:106-110, 170-172` | Raw OS/subprocess `str(exc)` echoed to UI/API responses. | Remediated (V496) |
| 7 | Low | `src/services/svc_cloudflare.py:74-78` | `subprocess.run()` caught `TimeoutExpired` but not `OSError`. | Remediated (V496) |
| 8 | Low | `src/infra/inf_db_105.py:253-258` | Silent `except OSError: continue` in `_site_master_mtime_sig()`. | Remediated (V496) |


---

## Audit #04 - Code Quality & Static Hygiene Audit (Remediated in V497 / PKG164)

| Priority | Category | Location | Status |
|---|---|---|---|
| P1 | Unused Imports | `dom_card_renderer.py:20`, `svc_site_builder.py:49,56` | Remediated (V497) |
| P1 | Complexity & Nesting Ceiling | `svc_media.py:audit_orphan_assets` (`CC=21`), `svc_site_builder.py:build` (`CC=20`), `bp_docs.py:docs_batch_import` (`CC=17`) | Remediated (V497) |
| P2 | Duplicated Logic & Magic Numbers | Shared `format_byte_size()`, `write_bytes_atomic()`, `ZIP_SPOOL_MAX_BYTES` | Remediated (V497) |
| P3 | Deep Nesting Flattening | `dom_widgets.py`, `inf_db_105.py`, `inf_logging.py`, `svc_build_assets.py`, `svc_documents.py`, `svc_lifecycle.py`, `svc_site_builder.py`, `bp_system.py` | Remediated (V497) |
| P3 | Public Type Annotations | `svc_github.py:redirect_request`, `svc_preview_server.py:list_directory`, 92 public functions | Remediated (V497) |

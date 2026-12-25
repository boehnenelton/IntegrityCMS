# IntegrityCMS Pending Features Checklist
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`

Authoritative checklist of remaining approved features, held items, and open architectural/security decisions for IntegrityCMS (V516 / PKG184+). All implementations must obey `AGENTS.md` (Tier 1-6 boundaries, pure BEJSON 105 / MFDB v1.40, zero inline `style="..."`, CSS custom properties, flat seamless zero-halo-border UI standard, and the active taxonomy scope (`editorial`, `documents`, `projects`, and `videos` open)).

## Completed in Current Wave (V470-V473 / PKG137-PKG140)
- [x] **#5 - One-Click Per-Slot MFDB Snapshot Backup & Validated Restore (`R-12`)**
  - Lock-synced per-slot snapshot export in both **CLI_Chunker_105-compatible BEJSON `Chunked-105a`** (`.105a.bejson`, `Records_Type: ["105_Chunk"]`, UUIDv4 `field_uuid`/`record_uuid`, SHA-256 `File_Hash`, base64 `Is_Binary` media) and standard `.zip`.
  - Validated staged restore supporting `.105a.bejson` / `.105a.bejson.txt` / `.105sf.bejson` and `.zip` with path-confinement, Zip-Slip/symlink/case-collision guards, SHA-256 verification, pre-swap `mfdb_core_deep_verify()`, and automatic rollback via `tmp/reset_backups/`.
  - Exposed in Admin UI (`/system` -> `/system/snapshot/download`, `/system/snapshot/restore`) with typed slot confirmation.
- [x] **#8 - Batch `.html` Document Ingestion into Pages (`R-16` / V472)**
  - Implemented Tier 4 `src/services/svc_import.py` and `/editorial/import-html` in `bp_editorial.py` for multi-file `.html`/`.htm` upload strictly into `PageRecord`, with `<title>` -> `<h1>` -> filename title fallback, `<meta name="description">` excerpt extraction, XSS body sanitization, collision-safe unique slugs, and per-file result reporting.
- [x] **#16 - Headless CLI CRUD Parity (`M-09` / `R-18` / V473)**
  - Implemented Tier 4 `src/services/svc_cli_crud.py` and `cms_cli.py pages` (`list`, `get`, `create`, `update`, `delete`) + `cms_cli.py media` (`list`, `upload`, `delete`, `audit`) running completely without Flask.

## Approved Ready Queue (Implement One at a Time)
- [x] **#14 - External Media & YouTube URL Registration (`M-08`, COMPLETED & HARDENED in V491 / PKG158)**
  - Target: `src/services/svc_media.py`, `src/web/blueprints/bp_media.py`, `src/domain/dom_card_renderer.py`, `src/domain/dom_strategy_renderers.py`, `src/services/svc_build_feeds.py`
  - Scope: Registered external media URLs and privacy-enhanced YouTube embeds (`youtube-nocookie.com/embed/<id>`) alongside local domain-scoped assets with SSRF/scheme validation, SHA-256 deduplication, optional Video Hub sync, and clean static build rendering.
- [x] **#15 - Root-Whitelisted Inline Asset File Picker (`B-09` / `R-17`, COMPLETED in V503 / PKG171)**
  - Target: `src/web/blueprints/bp_media.py`, `resources/scripts/admin-shell.js`
  - Scope: Reusable modal file picker constrained to explicit whitelisted roots, secret-directory denylist, and pruned thumbnail cache.

## On Hold (Do Not Start Without User Spec)
- [ ] **#18 - Bounded Userspace Notes/Bookmarks/Todos (`M-10`)**
  - Target: Isolated MFDB 105 store + dedicated blueprint (shares admin auth shell, zero leakage into publishable CMS tables).
  - Status: Blocked pending user design details.

## Open Security & UX Decisions (Pending Approval)
- [x] **Browser `/login` Session Auth (COMPLETED in V504 / PKG172)** - Exchange `INTEGRITY_CMS_ADMIN_TOKEN` via a `/login` form into a signed session cookie so browsers can authenticate without a header-injecting proxy.
- [x] **Session-Backed Flash Messages (COMPLETED in V504 / PKG172)** - Move admin flash messages from URL query strings to Flask session storage to prevent link-spoofed banner text.
- [x] **Opt-In Media EXIF/GPS Stripping (COMPLETED in V504 / PKG172)** - Orientation-safe EXIF/GPS metadata removal on uploaded photos prior to static publishing.
- [x] **Video Embed Host Allowlist (COMPLETED in V504 / PKG172)** - Restrict sandboxed video iframes to explicit hosts (e.g., YouTube/Vimeo) instead of any `https://` origin.
- [ ] **M-04 - Uncategorized Pill Visibility Policy** - Decide whether the `Uncategorized` category label is hidden or shown on editorial cards and lists.
- [ ] **M-06 - Category-Rename Permalink Stability Policy** - Decide whether renaming a category slug keeps legacy URLs / emits redirects or moves permalinks immediately.

# IntegrityCMS Approved Feature & Remediation To-Do List

Derived from the deduplicated Master CMS Design Patterns Recipe (`dev/docs/recipes/CMS_Master_Design_Patterns_Recipe.md`) and deep audit reports. All items must follow `AGENTS.md` (Tier 1-6 boundaries, BEJSON 105 / MFDB v1.40, zero inline `style="..."`, CSS custom properties, flat seamless zero-halo-border UI standard, and the active pages-only taxonomy/archetype scope freeze).

## Ready Queue (Implement Periodically One at a Time & Remove When Done)
- [ ] **#5 -- One-Click Per-Slot MFDB Snapshot Backup & Validated Restore (`R-12`)**
  - Target: `src/services/svc_lifecycle.py`, `src/web/blueprints/bp_system.py`
  - Scope: Lock-synced per-slot MFDB ZIP snapshot creation, download, and Zip-Slip/symlink-verified restore inside Admin UI.
- [ ] **#8 -- Batch `.html` Document Ingestion into Pages (`R-16`)**
  - Target: `src/services/svc_import.py`, `src/web/blueprints/bp_editorial.py`
  - Scope: Multi-file `.html`/`.htm` upload into `pages` only, deriving fallback titles from filenames, sanitizing HTML bodies, and reporting per-file results.
- [ ] **#14 -- External Media & YouTube URL Registration (`M-08`)**
  - Target: `src/services/svc_media.py`, `src/web/blueprints/bp_media.py`
  - Scope: Register external media URLs and YouTube embeds alongside local domain-scoped assets with uniform metadata.
- [ ] **#15 -- Root-Whitelisted Inline Asset File Picker (`B-09` / `R-17`)**
  - Target: `src/web/blueprints/bp_media.py`, `resources/scripts/admin-shell.js`
  - Scope: Reusable modal file picker constrained to explicit whitelisted roots, secret-directory denylist, and pruned thumbnail cache.
- [ ] **#16 -- Headless CLI CRUD Parity (`M-09` / `R-18`)**
  - Target: `cms_cli.py`
  - Scope: Direct terminal CRUD commands (`pages`, `media`) calling `EntityCRUDService` and `MediaService` directly with zero HTTP server dependency.

## On Hold (DO NOT START)
- [ ] **#18 -- Bounded Userspace Notes/Bookmarks/Todos (`M-10`) [HOLD -- DO NOT START UNTIL USER PROVIDES MORE DETAILS]**
  - Target: Isolated MFDB 105 store + dedicated blueprint (shares admin auth shell, zero leakage into publishable CMS tables).
  - Status: Blocked pending user design details.

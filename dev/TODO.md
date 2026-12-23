# IntegrityCMS Approved Feature & Remediation To-Do List
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`

Derived from the deduplicated Master CMS Design Patterns Recipe (`dev/docs/recipes/CMS_Master_Design_Patterns_Recipe.md`) and deep audit reports. All items must follow `AGENTS.md` (Tier 1-6 boundaries, BEJSON 105 / MFDB v1.40, zero inline `style="..."`, CSS custom properties, flat seamless zero-halo-border UI standard, and the active taxonomy scope (`editorial`, `documents`, and `projects` open)).

## Ready Queue (Implement Periodically One at a Time & Remove When Done)
- [x] **#14 -- External Media & YouTube URL Registration (`M-08`, V491)**
  - Target: `src/services/svc_media.py`, `src/web/blueprints/bp_media.py`
  - Scope: Register external media URLs and YouTube embeds alongside local domain-scoped assets with uniform metadata.
- [x] **#15 -- Root-Whitelisted Inline Asset File Picker (`B-09` / `R-17`, V501)**
  - Target: `src/web/blueprints/bp_media.py`, `resources/scripts/admin-shell.js`
  - Scope: Reusable modal file picker constrained to explicit whitelisted roots, secret-directory denylist, and pruned thumbnail cache.
## On Hold (DO NOT START)
- [ ] **#18 -- Bounded Userspace Notes/Bookmarks/Todos (`M-10`) [HOLD -- DO NOT START UNTIL USER PROVIDES MORE DETAILS]**
  - Target: Isolated MFDB 105 store + dedicated blueprint (shares admin auth shell, zero leakage into publishable CMS tables).
  - Status: Blocked pending user design details.

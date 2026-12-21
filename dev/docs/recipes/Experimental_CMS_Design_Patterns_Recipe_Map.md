# Design Concept & Pattern Semantic Extraction Map & Recipe
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`

- **Target**: `Experimental_CMS` (`ExpCMS` v3.11.0 / PKG33)
- **Generated**: `2026-12-12`
- **Scope**: `EXPCMS.py`, `EXPCMS_Builder.py`, `HTML_Skeletons/`, `templates/_widget_picker.html`, `templates/import_html.html`, `templates/backups.html`, `docs/EXPCMS_Taxonomy_Remapping_Overhaul_Report.md`

## 1. Executive Summary
- **Key Findings / Extracted Units**: `9` core design patterns and contracts across Zero-CDN Widget Composition, Batch HTML Ingestion, Sibling Content Discovery, Dual-MFDB Separation, Snapshot Backup/Restore, and Schema Integrity Governance.
- **Primary Goal**: Extract reusable architectural design concepts and synthesis recipes from `Experimental_CMS` for clean-room transfer into `IntegrityCMS` without copying code.

## 2. Standardized Map Table
| ID | Source (`file:line`) | Symbol / Concept | Category / Role | Target / Action | Dependencies / Notes |
|---|---|---|---|---|---|
| E-01 | `EXPCMS.py:462-473`, `templates/_widget_picker.html` | `widgets_picker`, `widgets_render` | `Interfaces_And_Interaction` / Zero-CDN Widget Snippet Insertion | Serve modal picker HTML fragment and render parameterized widgets as raw `text/plain` HTML snippets inserted into editor textarea | Zero runtime JS/CDN dependencies in compiled static pages |
| E-02 | `EXPCMS.py:474-526`, `templates/import_html.html` | `import_html_index`, `import_html_submit` | `Data_Models_And_Persistence` / Batch HTML Document Ingestion | Accept multi-file `.html`/`.htm` uploads, derive fallback titles from filenames, assign category/author, and report per-file outcomes | Uses temporary staging file with guaranteed cleanup |
| E-03 | `EXPCMS_Builder.py:21-23`, `EXPCMS_Builder.py:460-478` | `_build_page` sibling related block | `Architecture_And_System_Design` / Automatic Sibling Discovery | Compute up to 3 newest published sibling pages in the same category and inject into `related_block` ("More from `<category>`") | Eliminates dead-end article pages without manual curation |
| E-04 | `EXPCMS_Builder.py:120-205`, `EXPCMS_Builder.py:307-387` | `build_site`, `_build_category` | `Architecture_And_System_Design` / Deterministic Static Compilation | Render category feeds and page views from pure template skeletons with defensive fallback to `uncategorized` | Excludes `uncategorized` from public top category pill lists (`EXPCMS_Builder.py:202`) |
| E-05 | `EXPCMS.py:827-875`, `templates/backups.html` | `backups`, `backup_create`, `backup_restore`, `backup_download` | `Reliability_And_Security` / Self-Service Snapshot & Restore | Provide one-click MFDB ZIP snapshot creation, download, and restore directly inside the admin UI | Pairs with `repack_system` (`EXPCMS.py:232`) for clean archive maintenance |
| E-06 | `EXPCMS.py:274-376` | `media_upload`, `_sanitize_folder_label`, `serve_media`, `media_delete` | `Data_Models_And_Persistence` / Folder-Scoped Media Hygiene | Sanitize user-supplied folder labels before nesting media assets and serve via path-confined route | Prevents directory traversal in grouped media storage |
| E-07 | `EXPCMS.py:738-825`, `templates/preview_manager.html` | Preview Server Lifecycle Controls (`/srv/start`, `/srv/stop`, `/preview/<uuid>`) | `Control_Flow_And_Concurrency` / Managed Local Preview | Expose explicit start/stop controls for static preview server alongside single-page draft preview | Gives single-operator visibility into preview server state |
| E-08 | `Data/global_master.mfdb.zip`, `Data/content_master.mfdb.zip` | Dual-MFDB Split (`global` vs `content`) | `Data_Models_And_Persistence` / Configuration vs Content Separation | Partition global site settings/authors/navigation from mutable editorial content records | Enables content-only backups or resets without wiping site config |
| E-09 | `docs/EXPCMS_Taxonomy_Remapping_Overhaul_Report.md:1-60` | Immutable UUIDv4 PK + Explicit `on_delete` + Single Write-Owner | `Architecture_And_System_Design` / Relational Integrity Contract | Enforce UUIDv4 primary keys, `_fk` foreign-key suffixes with `CASCADE`/`SET NULL`/`SET DEFAULT`/`RESTRICT`, and one Write-Owner per entity | Directly documents the pitfalls of mutable text-slug primary keys |

## 3. Categorized Lists & Contracts
- **Interfaces & Interaction**:
  - **Server-Rendered Widget Snippet Picker (`E-01`)** -- Modal form posts widget parameters to `/widgets/render/<key>`, receives a self-contained HTML snippet (`text/plain`), and inserts it at the cursor in the page body editor.
  - **Managed Preview Controls (`E-07`)** -- Combines single-record live preview (`/preview/<uuid>`) with explicit start/stop controls for the built static preview server.
- **Architecture & System Design**:
  - **Automatic Same-Category Sibling Discovery (`E-03`)** -- Every published article automatically displays up to 3 newest same-category sibling cards (`related_block`), excluding itself.
  - **Orphan-Safe Default Category Routing (`E-04`)** -- Pages with empty category selection route deterministically to `uncategorized` while keeping `uncategorized` hidden from curated category bars.
  - **Immutable UUIDv4 + Single Write-Owner Governance (`E-09`)** -- Bans mutable slug primary keys and ad-hoc route writes in favor of UUIDv4 PKs and centralized write owners.
- **Data Models & Persistence**:
  - **Batch HTML Ingestion Pipeline (`E-02`)** -- Multi-file upload validates `.html`/`.htm` extensions, derives human-readable fallback titles from filenames, sanitizes/extracts body content, and aggregates per-file success/error feedback.
  - **Global vs. Content MFDB Partitioning (`E-08`)** -- Keeps site-wide configuration decoupled from high-churn editorial content stores.
- **Reliability & Security**:
  - **Admin Snapshot Backup & Restore (`E-05`)** -- Creates timestamped ZIP snapshots of the data store, validates archive safety before restore, and supports direct download.

## 4. Semantic Gaps & Drift Observed
- **Direct Route Mutations in `EXPCMS.py`:** As documented in its own `EXPCMS_Taxonomy_Remapping_Overhaul_Report.md`, `EXPCMS.py` still contains direct MFDB reads/writes inside Flask route handlers rather than delegating through a service/CRUD layer. `IntegrityCMS` already solves this via `EntityCRUDService` (Tier 4).
- **Mutable Slug PKs in Legacy Stores:** Legacy `Category` records keyed by `category_slug` broke parent-child links on rename. `IntegrityCMS` already enforces immutable `record_uuid` PKs under BEJSON 105 / MFDB v1.40.

## 5. Ordered Execution / Synthesis Recipe (Transfer to IntegrityCMS)
1. **Step 1 (Automatic Same-Category `RELATED_CARDS` for Pages)**: Populate `RELATED_CARDS` in `EditorialRenderer._render_single_page()` (`src/domain/dom_strategy_renderers.py`) with up to 3 newest published sibling pages sharing `page_cat_uuid_fk` (excluding current `record_uuid`) -> **Verify**: Build test confirms 3 sibling cards render in `blog/<cat>/<slug>/index.html` and self-card is excluded.
2. **Step 2 (Zero-CDN BECSS Widget Snippet Picker for Pages)**: Add a widget registry in `src/domain/dom_widgets.py` (callout, spec table, code card, diagram embed) + `/editorial/widgets/picker` and `/editorial/widgets/render/<key>` routes in `bp_editorial.py` -> **Verify**: POST returns sanitized zero-CDN BECSS HTML snippet (`text/plain`) with CSRF enforcement.
3. **Step 3 (Batch HTML Ingestion into Pages)**: Add `/editorial/import` (GET/POST) in `bp_editorial.py` delegating HTML extraction/sanitization to `src/services/svc_import.py` and record creation to `EntityCRUDService` -> **Verify**: Multi-file `.html` upload creates published/draft `PageRecord`s with derived titles and sanitized bodies.
4. **Step 4 (Per-Slot Admin Backup/Restore UI)**: Add snapshot create/download/restore actions in `bp_sites.py` / `bp_system.py` scoped to the active slot (`storage/<slot>/data`), protected by `OperationLock` and Zip-Slip validation -> **Verify**: Snapshot roundtrip restores deleted records cleanly and rejects symlink/traversal ZIPs.

## 6. Verification & Readiness Gates
- [ ] Respects `AGENTS.md` strict scope freeze: Steps 1-3 apply strictly to `pages` (`editorial`) without modifying any other taxonomy or archetype.
- [ ] All widget HTML outputs use canonical BECSS CSS variables (`var(--...)`) with zero inline styles and zero external CDN links.
- [ ] All imports and backup restores enforce CSRF, path confinement, and Zip-Slip checks.
- [ ] Zero code copied verbatim from `Experimental_CMS`; all implementations follow `IntegrityCMS` Tier 1-6 boundaries and BEJSON 105 / MFDB v1.40 conventions.

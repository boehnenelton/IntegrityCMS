# Design Concept & Pattern Semantic Extraction Map & Recipe
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`

- **Target**: `Management_CMS` (v5.10.0 / PKG128)
- **Generated**: `2026-12-12`
- **Scope**: `app.py`, `CLI/Website/site_cli.py`, `CLI/Notes/notes_cli.py`, `CLI/cli_helpers.py`, `data/component_map.bejson`, `data/skeleton_store.bejson`, `data/taxonomytype.bejson`, `Export/.build_hash.sha256`

## 1. Executive Summary
- **Key Findings / Extracted Units**: `10` core design patterns and contracts across Auth/Security, Component/Skeleton Override Persistence, Build/Export Concurrency, Dual-Access CLI/Web Parity, Media Pipeline, and Scoped Domain Isolation.
- **Primary Goal**: Extract reusable architectural design concepts and synthesis recipes from `Management_CMS` for clean-room transfer into `IntegrityCMS` without copying code.

## 2. Standardized Map Table
| ID | Source (`file:line`) | Symbol / Concept | Category / Role | Target / Action | Dependencies / Notes |
|---|---|---|---|---|---|
| M-01 | `app.py:167-290` | `_load_or_create_admin_token`, `_is_auth_rate_limited`, `_require_admin_token` | `Reliability_And_Security` / Auth Gate | Apply single-bearer-token gate with in-memory per-IP brute-force rate limiting | Prunes expired failure windows under lock (`app.py:258`) |
| M-02 | `app.py:116` | `_add_security_headers` | `Reliability_And_Security` / HTTP Hardening | Attach uniform security headers and `SameSite=Strict` cookie posture on every response | Central response hook prevents per-route drift |
| M-03 | `app.py:357-444`, `data/component_map.bejson`, `data/skeleton_store.bejson` | `ensure_scaffold_deployed`, `_ensure_cms_components_registered` | `Architecture_And_System_Design` / Override Store | Separate per-app customized HTML/CSS/JS skeletons from factory defaults via local-first lookup | Must guard startup seeding with exists-check so restarts never overwrite user edits (`app.py:659-675`) |
| M-04 | `data/taxonomytype.bejson` | `TaxonomyType` relational registry | `Data_Models_And_Persistence` / Taxonomy Scoping | Bind `taxonomy`, `type`, `category`, and `label` in a declarative registry rather than flat global lists | Keeps Pages and Posts category trees independent |
| M-05 | `app.py:1869-1966` | `_build_log`, `_build_set`, `_run_build_in_background`, `build_status` | `Control_Flow_And_Concurrency` / Async Build State | Execute static site compilation on a background worker with lock-protected progress log and polling status endpoint | Prevents HTTP request timeouts on large builds |
| M-06 | `app.py:1981-2028`, `Export/.build_hash.sha256` | `download_homepage`, `.build_hash.sha256` | `Control_Flow_And_Concurrency` / Atomic Export & Digest | Synchronize full-site ZIP export with `_BUILD_LOCK`, exclude internal dotfiles, and emit build hash digest | Eliminates torn ZIP downloads during atomic `Export/` swaps |
| M-07 | `app.py:2029-2066` | `_rewrite_preview_html`, `serve_preview` | `Interfaces_And_Interaction` / Scoped Live Preview | Serve built static output inside the admin app by rewriting relative links under a preview prefix | Lets single-operator preview built HTML without spawning a second port |
| M-08 | `app.py:1600-1709` | `upload_media`, `serve_media_file`, `delete_media`, `add_external_media` | `Data_Models_And_Persistence` / Ownership-Tracked Media | Verify uploads via magic-byte MIME check, generate `.webp` siblings, and cascade-delete owned files on record removal | Supports local upload, external URL, and YouTube embed uniformly |
| M-09 | `CLI/Website/site_cli.py`, `CLI/Notes/notes_cli.py`, `CLI/cli_helpers.py` | Dual-Access Terminal CLIs | `Interfaces_And_Interaction` / Headless Parity | Expose full CRUD against the same on-disk BEJSON store with shared prompt/table/action helpers and zero HTTP dependency | Shares the identical content-safety pipeline with web routes |
| M-10 | `app.py:802-973` | `get_links`, `get_notes`, `get_todos` | `Architecture_And_System_Design` / Bounded Userspace Isolation | Isolate personal utilities in separate BEJSON stores that share auth but never leak into CMS publishable content | Prevents schema pollution of the public site model |

## 3. Categorized Lists & Contracts
- **Reliability & Security**:
  - **Rate-Limited Bearer Gate (`M-01`)** -- Auto-provisions a local token on first boot, validates constant-time, and throttles repeated failures per IP in a sliding window.
  - **Centralized Security Headers (`M-02`)** -- Every Flask response passes through one after-request hook enforcing defensive headers.
- **Architecture & System Design**:
  - **Local-First Skeleton Override Hierarchy (`M-03`)** -- Runtime renderer checks the site's local `ComponentMap`/`SkeletonStore` first and falls back to canonical defaults only when absent; startup seeders strictly no-op on existing entries.
  - **Bounded Context Isolation (`M-10`)** -- Auxiliary tools share the host process and auth gate but maintain independent persistence manifests.
- **Control Flow & Concurrency**:
  - **Lock-Synchronized Background Build & ZIP Export (`M-05`, `M-06`)** -- Builds run asynchronously with a shared state lock, publish a `.build_hash.sha256` digest, and hold the same lock during full-site ZIP packaging so readers never observe half-swapped output.
- **Data Models & Persistence**:
  - **Declarative Scoped Taxonomy Registry (`M-04`)** -- Categories are scoped by `(taxonomy, type)` rather than flattened globally, with orphan-safe reference clearing on delete.
  - **Ownership-Tracked Media Pipeline (`M-08`)** -- Tracks primary file and generated `.webp` sibling per media record so deletes leave zero orphaned files on disk.
- **Interfaces & Interaction**:
  - **Headless CLI / Web Parity (`M-09`)** -- Terminal tools and web routes call the same domain/storage layer directly rather than duplicating validation or requiring a running web server.
  - **Prefix-Rewritten Inline Preview (`M-07`)** -- Rewrites built static links on the fly when serving preview routes inside the admin server.

## 4. Semantic Gaps & Drift Observed
- **Startup Seeder Overwrite Trap (`app.py:659-675`):** Unconditional component registration on startup repeatedly clobbered user-customized skeletons until guarded by an explicit exists-check. Any transfer into `IntegrityCMS` must treat idempotency as a hard day-1 invariant.
- **Monolithic `app.py` (2,100+ lines):** Routes, auth, build orchestration, preview rewriting, and userspace CRUD coexist in one file. When transferring patterns to `IntegrityCMS`, place each pattern in its proper Tier 2-6 module (`infra`, `domain`, `services`, `web/blueprints`).

## 5. Ordered Execution / Synthesis Recipe (Transfer to IntegrityCMS)
1. **Step 1 (Build Digest & Lock-Synced ZIP Export)**: Add `.build_hash.sha256` emission at the end of Stage 8 in `svc_site_builder.py` and a lock-synchronized full-site ZIP download route in `bp_publisher.py` excluding dotfiles -> **Verify**: Concurrent build + download test confirms atomic ZIP integrity and zero dotfiles.
2. **Step 2 (Auth Rate-Limiting Guard)**: Add an in-memory per-IP sliding-window failure limiter to the admin token gate in `src/web/app.py` -> **Verify**: Unit test triggers 429 after threshold failures and clears after window expiry.
3. **Step 3 (WebP Sibling Generation)**: Extend `MediaService.upload_bytes()` in `svc_media.py` to optionally generate a `.webp` sibling under `assets/<domain>/` and remove both files on delete -> **Verify**: Upload/delete regression test confirms sibling creation and zero orphan files.
4. **Step 4 (Idempotent Per-Slot Skeleton Overrides)**: If in-admin skeleton editing is added later, resolve `storage/<slot>/skeletons/` before `resources/themes/<pack>/styles/skeletons/` and guard seeding with an explicit exists-check -> **Verify**: Restart test confirms customized skeleton survives reboot untouched.

## 6. Verification & Readiness Gates
- [ ] Every transferred pattern respects `IntegrityCMS` Tier 1-6 boundaries (zero Flask imports below Tier 5).
- [ ] Startup seeders are provably idempotent across repeated boots.
- [ ] All build and ZIP-export operations synchronize on the same operation lock.
- [ ] Zero code copied verbatim from `Management_CMS`; all implementations follow `IntegrityCMS` BEJSON 105 / MFDB v1.40 conventions.

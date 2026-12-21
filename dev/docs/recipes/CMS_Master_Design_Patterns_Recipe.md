# Master CMS Design Patterns Recipe (Deduplicated & Ranked)
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`

- **Merged Sources**: `Management_CMS` (v5.10.0 / PKG128, 10 patterns `M-01`..`M-10`), `Experimental_CMS` (v3.11.0 / PKG33, 9 patterns `E-01`..`E-09`), `BEJSON_CMS` (V1901 / PKG10, 12 patterns `B-01`..`B-12`)
- **Deduplication Result**: `31` raw patterns consolidated into `18` non-overlapping canonical patterns (`R-01`..`R-18`); `13` duplicate/overlapping entries merged.
- **Target System**: `IntegrityCMS` (BEJSON 105 / MFDB v1.40, 6-Tier Architecture)
- **Generated**: `2026-12-12`

## 1. Deduplication & Overlap Resolution Log
| Canonical ID | Consolidated Source IDs | Overlap Eliminated |
|---|---|---|
| R-01 | `M-04`, `E-04`, `B-07` (category dock) | Unified declarative scoped taxonomy, orphan-safe `uncategorized` routing, and feed-embedded category pill docks into one contract. |
| R-02 | `E-09`, `B-01` | Combined immutable UUIDv4 PK/FK governance with monotonic append-only schema blueprints and post-reset parity verification. |
| R-03 | `M-05`, `M-06`, `B-08` | Merged background build worker, lock-guarded ring-buffer log snapshots, `.build_hash.sha256` digest, and lock-synced atomic ZIP export. |
| R-04 | `B-02`, `E-08`, `M-10` | Unified process-wide reentrant MFDB write mutex with config-vs-content store partitioning and bounded userspace isolation. |
| R-05 | `M-01`, `M-02`, `B-03` | Merged single-token admin auth, per-IP brute-force rate limiting, centralized HTTP security headers, and same-origin mutation CSRF checks. |
| R-07 | `B-10`, `E-06` (path confinement) | Merged XML-namespace-aware SVG allowlist sanitization, canonical root-contained path joins, and Zip-Slip/symlink extraction guards. |
| R-08 | `M-03`, `B-05` | Unified local-first skeleton override hierarchy, slot prefix discovery, and idempotent startup seeding (exists-check invariant). |
| R-09 | `M-08`, `E-06` (media hygiene) | Combined magic-byte MIME validation, sanitized folder scoping, `.webp` sibling generation, and cascade-delete zero-orphan cleanup. |
| R-15 | `M-07`, `E-07` | Merged prefix-rewritten inline preview routes with managed local preview server start/stop lifecycle controls. |
| R-18 | `M-09`, `B-11`, `B-12` | Grouped headless CLI/Web parity, approval-gated multi-part AI authoring jobs, and isolated external sync/lineage adapters under Ecosystem Extensions. |

## 2. Ranked Master Pattern Catalog (Best Concepts First)
*Scoring rubric (0-100): Architectural Leverage (30) + Reliability/Security Impact (30) + IntegrityCMS Fit (25) + Clean-Room Transferability (15).*

| Rank | ID | Concept Name | Score | Sources | Category | IntegrityCMS Status |
|---|---|---|---|---|---|---|
| 1 | R-02 | Monotonic Schema Blueprint, Immutable UUIDv4 PKs & Reset Parity Guard | 98 | `B-01`, `E-09` | `Data_Models_And_Persistence` | Partial (UUIDv4 PKs done; blueprint parity guard net-new) |
| 2 | R-03 | Lock-Synced Async Build, Ring-Buffer Logs & Atomic Digest/ZIP Export | 96 | `M-05`, `M-06`, `B-08` | `Control_Flow_And_Concurrency` | Partial (sync build done; digest + lock-synced ZIP net-new) |
| 3 | R-05 | Unified Auth Gate, Per-IP Rate Limiting, Same-Origin CSRF & Security Headers | 95 | `M-01`, `M-02`, `B-03` | `Reliability_And_Security` | Partial (CSRF/headers partial; per-IP limiter + origin guard net-new) |
| 4 | R-07 | Allowlist SVG Sanitizer & Canonical Path / Zip-Slip Containment | 94 | `B-10`, `E-06` | `Reliability_And_Security` | Partial (path guard exists; strict SVG allowlist + zip guard to audit) |
| 5 | R-01 | Feed-Owned Scoped Categories & Orphan-Safe Fallback | 93 | `M-04`, `E-04`, `B-07` | `Architecture_And_System_Design` | Implemented for Pages in V452 (frozen for other taxonomies) |
| 6 | R-06 | Indirected Secrets Vault & Post-Build Output Token Scrubbing | 92 | `B-04` | `Reliability_And_Security` | Net-new (post-build token scrubber high priority) |
| 7 | R-10 | Zero-CDN Server-Rendered BECSS Widget Snippet Picker | 90 | `E-01` | `Interfaces_And_Interaction` | Net-new (high editorial value for Pages) |
| 8 | R-11 | Automatic Same-Category Sibling Discovery (`RELATED_CARDS`) | 89 | `E-03` | `Architecture_And_System_Design` | Net-new (high reader retention for Pages) |
| 9 | R-12 | One-Click Lock-Synced MFDB Snapshot Backup & Validated Restore | 88 | `E-05` | `Reliability_And_Security` | Net-new (high single-operator safety) |
| 10 | R-09 | Ownership-Tracked Media Pipeline with WebP Siblings & Cascade Delete | 87 | `M-08`, `E-06` | `Data_Models_And_Persistence` | Partial (domain/type split done in V448; WebP siblings net-new) |
| 11 | R-04 | Process-Wide Reentrant MFDB Write Mutex & Bounded Store Isolation | 86 | `B-02`, `E-08`, `M-10` | `Control_Flow_And_Concurrency` | Partial (OperationLock exists; strict store split optional) |
| 12 | R-08 | Slot-Driven Skeleton Registry & Idempotent Local-First Overrides | 85 | `M-03`, `B-05` | `Architecture_And_System_Design` | Partial (CSS skeletons done in V451; per-slot HTML overrides net-new) |
| 13 | R-13 | Theme-Aware Procedural Fallback Card Media (Pure-CSS Overlay) | 82 | `B-07` | `Interfaces_And_Interaction` | Net-new (replace inline styles with BECSS classes) |
| 14 | R-14 | Polymorphic Page-Type Renderer Dispatch | 81 | `B-06` | `Architecture_And_System_Design` | Implemented (`dom_strategy_renderers.py`) |
| 15 | R-16 | Batch HTML Document Ingestion with Fallback Titles & Per-File Report | 79 | `E-02` | `Data_Models_And_Persistence` | Net-new (useful for bulk Pages migration) |
| 16 | R-15 | Unified Inline Prefix-Rewritten & Managed Local Preview | 78 | `M-07`, `E-07` | `Interfaces_And_Interaction` | Partial (preview exists; inline rewrite avoids second port) |
| 17 | R-17 | Root-Whitelisted Inline File Picker with Secret-Dir Denylist | 76 | `B-09` | `Interfaces_And_Interaction` | Net-new (useful once local asset browsing is needed) |
| 18 | R-18 | Headless CLI/Web Parity, Approval-Gated AI Jobs & External Sync Adapters | 74 | `M-09`, `B-11`, `B-12` | `Architecture_And_System_Design` | Partial (`cms_cli.py` exists; BKS jobs & external sync future phase) |

## 3. Top-Ranked Concept Deep Contracts (Tier S & Tier A)
- **Tier S -- Foundation & Hardening (`R-02`, `R-03`, `R-05`, `R-07`, `R-01`, `R-06`)**:
  - **Schema Parity Guard (`R-02`)**: Snapshot live BEJSON 105 entity schemas monotonically (append-only field union) and block any factory reset or migration whose rebuilt schema diverges from the snapshot.
  - **Atomic Build + Digest + ZIP (`R-03`)**: Run static site compilation under a shared build lock with a bounded `deque` log buffer, emit `.build_hash.sha256` on Stage 8 completion, and hold the same lock during full-site ZIP download (stripping dotfiles).
  - **Defense-in-Depth Admin Shell (`R-05`, `R-06`, `R-07`)**: Combine constant-time bearer auth, per-IP sliding-window rate limiting, same-origin mutation validation, centralized HTTP security headers, allowlist SVG sanitization, canonical path/Zip-Slip guards, and a post-build secret-token scrubber across all emitted text files.
  - **Scoped Category Ownership (`R-01`)**: Every taxonomy/archetype owns its own category registry and inline category dock; never surface a global standalone `Categories` sidebar hub, and keep `uncategorized` as an internal fallback hidden from curated pills.
- **Tier A -- High-Leverage Editorial & Operator UX (`R-10`, `R-11`, `R-12`, `R-09`, `R-04`, `R-08`)**:
  - **Zero-CDN Widget Snippets (`R-10`)**: Admin modal posts parameters to a server renderer that returns sanitized, pure-CSS BECSS HTML snippets (`text/plain`) inserted directly into the page editor with zero runtime JS or CDN links.
  - **Automatic Sibling Discovery (`R-11`)**: Automatically render up to 3 newest published sibling pages sharing the same category (`RELATED_CARDS`, excluding self) at the bottom of every article.
  - **Self-Service Slot Snapshots (`R-12`)**: One-click ZIP backup, download, and Zip-Slip-verified restore of the active slot's MFDB data under the process write lock.
  - **WebP Media Siblings (`R-09`)**: Generate a `.webp` sibling alongside uploaded raster images under `assets/<domain>/` and cascade-delete both files when the media record is removed.
  - **Idempotent Override Resolution (`R-08`)**: Resolve per-slot overrides before canonical theme defaults, and enforce an explicit exists-check on every startup seeder so restarts never clobber user edits.

## 4. Anti-Patterns Rejected Across All Three Codebases
- **Monolithic Route/Editor Files**: Rejected `app.py` (2,100+ lines in `Management_CMS`), direct MFDB writes in `EXPCMS.py` routes, and 2,900-line web editors in `BEJSON_CMS`. All transferred logic must respect `IntegrityCMS` Tier 1-6 boundaries.
- **Unconditional Startup Seeders**: Rejected startup routines that overwrite existing user-edited templates or configs (`Management_CMS` `app.py:659-675`).
- **Inline `style="..."` Escape Hatches**: Rejected inline style attributes in card/component renderers (`BEJSON_CMS` `dom_card_renderer.py:159`). All styling must use tokenized CSS custom properties (`var(--...)`) and reusable classes.
- **Mutable Slug Primary Keys & 104a Legacy Storage**: Rejected text-slug PKs and 104a storage in favor of `IntegrityCMS` BEJSON 105 `record_uuid` / `field_uuid` and MFDB v1.40.

## 5. Master Ordered Synthesis Recipe for IntegrityCMS
1. **Wave 1 -- Security & Build Integrity (`R-03`, `R-05`, `R-06`, `R-07`)**:
   - Emit `.build_hash.sha256` and post-build secret scrubbing at the end of `svc_site_builder.py`; add lock-synced dotfile-free ZIP export in `bp_publisher.py`.
   - Add per-IP sliding-window auth rate limiting and same-origin mutation guard in `src/infra/inf_web_shell.py` / `src/web/app.py`.
   - Audit/harden allowlist SVG sanitization and Zip-Slip containment across upload/import paths.
   - **Verify**: Concurrency, 429 rate-limit, cross-origin 403, token-redaction, and malicious SVG/ZIP regression tests pass.
2. **Wave 2 -- Data Safety & Recovery (`R-02`, `R-12`)**:
   - Add Format 105 monotonic schema blueprint snapshotting and post-reset parity verification in `src/domain/`.
   - Add per-slot lock-synced MFDB snapshot backup, download, and validated restore endpoints in `bp_system.py`.
   - **Verify**: Schema parity test catches dropped fields; snapshot roundtrip restores deleted records cleanly.
3. **Wave 3 -- Pages Editorial & Reader UX (`R-11`, `R-10`, `R-13`, `R-16`)** *(strictly scoped to `pages` per `AGENTS.md` freeze)*:
   - Wire automatic 3-card same-category `RELATED_CARDS` into `EditorialRenderer._render_single_page()`.
   - Add zero-CDN BECSS widget snippet picker (`/editorial/widgets/picker`, `/editorial/widgets/render/<key>`) and pure-CSS theme-aware fallback card overlay.
   - Add batch `.html` ingestion into `pages` via `src/services/svc_import.py`.
   - **Verify**: `cms_cli.py build`, `cms_cli.py lint`, and CSS audit confirm zero inline styles, zero CDN links, and zero changes to non-page taxonomies.
4. **Wave 4 -- Media & Operator Polish (`R-09`, `R-08`, `R-15`)**:
   - Add optional `.webp` sibling generation + cascade-delete in `svc_media.py`.
   - Add idempotent per-slot HTML skeleton override lookup and optional inline prefix-rewritten preview.
   - **Verify**: Zero orphaned media files on delete; customized skeletons survive restarts untouched.

## 6. Verification & Readiness Gates
- [ ] All 18 canonical patterns are mutually exclusive (zero duplicate contracts).
- [ ] Every wave enforces `IntegrityCMS` Tier 1-6 boundaries (zero Flask below Tier 5 except `inf_web_shell.py`).
- [ ] Active `AGENTS.md` scope freeze is honored: Waves 1-4 do not modify any non-page taxonomy or archetype.
- [ ] Zero inline `style="..."` attributes; all UI patterns use tokenized CSS custom properties (`var(--...)`).
- [ ] Full `unittest`, `cms_cli.py build`, and `cms_cli.py lint` pass after each wave.

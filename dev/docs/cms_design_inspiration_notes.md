# CMS Design Inspiration Notes (Management_CMS & Experimental_CMS)
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`

> **Purpose:** Original architectural notes from studying `Management_CMS` (v5.10.0 / PKG128) and `Experimental_CMS` (v3.11.0 / PKG33). Zero code copied - captured strictly as design inspiration and gotcha lessons for future `IntegrityCMS` milestones.

---

## 1. Standout Patterns from Management_CMS

1. **Per-App-First Component & Skeleton Override Store (`ComponentMap` + `SkeletonStore`)**
   - **Why it is well-designed:** Separates factory defaults from site-local customized HTML/CSS/JS skeletons by checking the local app manifest first before falling back to canonical library defaults.
   - **Critical gotcha learned:** Startup seeding MUST be idempotent (`user_customized` / exists-check guard) so restarts never overwrite user-customized skeletons back to factory defaults.
   - **IntegrityCMS angle:** Aligns naturally with our new skeletized `styles/skeletons/*.css` and `templates/skeletons/` architecture if we later add in-admin skeleton editing per site slot.

2. **Build Fingerprint Hash (`.build_hash.sha256`) & Lock-Synchronized Full-Site ZIP Export**
   - **Why it is well-designed:** Writing a build digest alongside the static output lets the admin UI detect stale vs. up-to-date builds at a glance, while synchronizing full-site ZIP downloads with `_BUILD_LOCK` prevents tearing during an atomic swap (and strips internal dotfiles from user downloads).
   - **IntegrityCMS angle:** Adding a build digest + lock-synchronized "Download Full Built Site (.zip)" button in the Publisher tab would make static deployment frictionless.

3. **Shared Content-Safety Pipeline Across Web UI and Headless CLIs**
   - **Why it is well-designed:** Both the Flask admin console and standalone terminal CLIs invoke the exact same extraction-based pipeline (HTML lint -> sanitize -> optional Markdown render) against the same on-disk BEJSON store with zero HTTP server dependency.
   - **IntegrityCMS angle:** Worth keeping as a strict invariant as `cms_cli.py` grows editorial CRUD commands.

4. **Automatic WebP Sibling Generation & Magic-Byte Upload Verification**
   - **Why it is well-designed:** Raster uploads automatically produce an optimized `.webp` sibling while preserving the original, and ownership tracking cleans up generated siblings when a media record is deleted.
   - **IntegrityCMS angle:** Fits directly into our `v4.4.8` domain-separated `MediaService` (`assets/<domain>/`) to shrink static build payloads without losing originals.

5. **Scoped Category Trees Per Content Type & Auth Brute-Force Rate Limiting**
   - **Why it is well-designed:** Pages and Posts maintain separate category trees rather than dumping every taxonomy into one flat global list, and the bearer-token gate tracks per-IP failure windows in memory.
   - **IntegrityCMS angle:** Reinforces our `AGENTS.md` category ownership rule and suggests adding lightweight per-IP rate limiting to `IntegrityCMS`'s admin token gate.

---

## 2. Standout Patterns from Experimental_CMS

1. **Zero-CDN Embeddable Widget Framework (`/widgets/picker` + `/widgets/render/<key>`)**
   - **Why it is well-designed:** Instead of a heavy JavaScript WYSIWYG editor, the editor opens a lightweight modal picker, submits widget parameters, and receives a self-contained HTML snippet (`text/plain`) inserted straight into the page textarea. Zero runtime CDN dependencies on the built site.
   - **IntegrityCMS angle:** Ideal for inserting BECSS callouts, diagram embeds, spec tables, or code cards into editorial pages cleanly.

2. **Batch HTML Document Ingestion (`/import`)**
   - **Why it is well-designed:** Lets an author upload one or more existing `.html`/`.htm` files, auto-derives fallback titles from filenames, assigns a target category and author, and imports them directly as CMS pages with per-file error reporting.
   - **IntegrityCMS angle:** Huge productivity win for migrating standalone HTML guides or generated reports into `IntegrityCMS` pages.

3. **Automatic Sibling Discovery ("More from `<category>`")**
   - **Why it is well-designed:** Automatically computes up to 3 sibling pages sharing the same category and injects them into the article footer (`RELATED_CARDS`), turning dead-end articles into cohesive reading trails without manual curation.
   - **IntegrityCMS angle:** `IntegrityCMS` already has a `RELATED_CARDS` token in `EditorialRenderer` (currently `""`); populating it with 3 same-category siblings is a clean, high-value upgrade for pages.

4. **Automatic Slug Collision Resolution (`slug`, `slug-2`) & Orphan-Safe Defaulting**
   - **Why it is well-designed:** Rather than only rejecting collisions or leaving orphaned pages unreachable, slugs can optionally auto-increment cleanly and empty categories fall back deterministically to `uncategorized`.

5. **Built-In Snapshot Backup, Restore, & Repack UI (`/backups`)**
   - **Why it is well-designed:** Gives a single-operator admin one-click ZIP snapshots of the MFDB data layer, downloadable archives, and in-place restore without dropping to a terminal.
   - **IntegrityCMS angle:** Pairs cleanly with our multi-slot architecture (`internal1..5`, `external1..5`) for per-slot snapshot & restore.

---

## 3. Shared Architectural Takeaways for IntegrityCMS

- **Keep categories owned by their taxonomy/archetype** (never detached in the top-level sidebar/nav).
- **Prefer server-rendered, zero-CDN progressive components** (widget snippet insertion, static feeds, BECSS CSS variables) over heavy client-side frameworks.
- **Guard every destructive or startup-seeding operation** with locks and idempotency checks so user customizations and live builds can never be clobbered.
- **Avoid coupling personal utilities** (bookmarks/notes/todos) into the core CMS content schema - if ever added, isolate them in separate stores.

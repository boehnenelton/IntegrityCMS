# IntegrityCMS - Ranked Suggested Features (`v4.4.6+` Roadmap)
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`
**Scoring Rubric:**
- **Ease (1-10):** `10` = surgical drop-in reusing existing endpoints/locks with zero MFDB schema changes; `1` = cross-tier schema + renderer + UI overhaul.
- **Benefit (1-10):** `10` = highest day-to-day operator leverage or static-site value; `1` = niche convenience.
- **Score (/20):** `Ease + Benefit` (sorted descending by Score, then Benefit, then Ease).

Select features to plan or build by replying with their ranked numbers or ranges (e.g., "1-5, 8, 14").

## Tier 1 - Quick Wins & Highest ROI (`17-19 / 20`)

1. **Theme Pack Cloner & Scaffold Generator** - `Score: 19/20` (`Ease: 10/10` | `Benefit: 9/10`)
   Add a `/build-config` action and `cms_cli.py theme clone <source> <new_name>` command that duplicates `resources/themes/default/` into a validated new theme pack using existing `sanitize_theme_pack` and `_is_valid_theme_dir` guards.
2. **Build Diff & Changed-Files Manifest** - `Score: 18/20` (`Ease: 9/10` | `Benefit: 9/10`)
   Track SHA-256 hashes of emitted files in `build/.build_manifest.json` during Stage 8 so `/publish` and `cms_cli.py build` report exact added, modified, and removed pages per build.
3. **Internal Link & Broken-Reference Checker** - `Score: 18/20` (`Ease: 9/10` | `Benefit: 9/10`)
   Add a Stage 8 HTML audit pass and `cms_cli.py check-links` subcommand to flag dead internal `/blog/`, `/docs/`, `/assets/`, and anchor references before publishing.
4. **Interactive Markdown Split-Pane Editor & Media Picker Modal** - `Score: 17/20` (`Ease: 8/10` | `Benefit: 9/10`)
   Upgrade `/editorial` and `/docs-admin` forms with live Markdown split preview (reusing `/editorial/api/md2html`) and an inline media picker modal (reusing `/media/list.json`) to insert images or links at the cursor.
5. **Client-Side Static Full-Text Search Index** - `Score: 17/20` (`Ease: 8/10` | `Benefit: 9/10`)
   Emit a lightweight `search-index.json` during Stage 7 covering titles, slugs, excerpts, and categories, paired with a zero-dependency vanilla JS search modal in `becss-site.js`.
6. **Scheduled Local Backups & Snapshot Retention** - `Score: 17/20` (`Ease: 8/10` | `Benefit: 9/10`)
   Extend `/system/export/<target>` into full-slot timestamped snapshots (MFDB + content bodies + assets) on pre-build or CLI trigger with configurable retention and one-click restore.
7. **Slot Cloning & Cross-Slot Content Migration** - `Score: 17/20` (`Ease: 8/10` | `Benefit: 9/10`)
   Clone an existing slot (`internal1` -> `internal2` or `external1`) with all 16 MFDB tables, content bodies, and assets intact under `ResilientPIDLock`, or selectively copy categories and pages between slots.
8. **Unused Media & Orphaned Content Body Garbage Collector** - `Score: 17/20` (`Ease: 9/10` | `Benefit: 8/10`)
   Add a `/media` and `/system` audit tool that flags unreferenced `MediaAsset` rows and orphaned files in `content_bodies/` or `_thumbs/` for one-click cleanup.

## Tier 2 - High-Value Core Upgrades (`15-16 / 20`)

9. **Markdown Frontmatter Bulk Importer & Exporter** - `Score: 16/20` (`Ease: 7/10` | `Benefit: 9/10`)
   Import a folder of `.md` files with YAML/JSON frontmatter into `PageRecord` or `DocumentRecord` rows, and export any slot's content back to portable Markdown archives.
10. **Bulk Editorial & Media Actions** - `Score: 16/20` (`Ease: 8/10` | `Benefit: 8/10`)
    Add row selection checkboxes and batch actions (publish, unpublish, archive, reassign category, delete) on `/editorial` and `/media` tables while preserving left-aligned row actions and CSRF protection.
11. **Live Theme Token Customizer** - `Score: 16/20` (`Ease: 8/10` | `Benefit: 8/10`)
    Expose a BECSS palette and typography override panel (`accent_color`, `font_scale`, `max_width`) stored in `SiteConfig` and injected into `style.css` via `dom_theme_engine.py`.
12. **Code Syntax Highlighting & Copy-Code Blocks** - `Score: 16/20` (`Ease: 8/10` | `Benefit: 8/10`)
    Add build-time server-side code block formatting (zero external CDN scripts) with language badges and a one-click copy button in `becss-site.js` for Editorial and Documentation pages.
13. **Theme Pack Import & Export (ZIP)** - `Score: 16/20` (`Ease: 8/10` | `Benefit: 8/10`)
    Package any `resources/themes/<pack>/` bundle into a verifiable ZIP archive with a manifest and allow uploading new theme packs through `/build-config` reusing `svc_apps.py` ZIP bomb and symlink guards.
14. **Static Site Performance & Accessibility Audit Gate** - `Score: 16/20` (`Ease: 9/10` | `Benefit: 7/10`)
    Add an optional Stage 8 check verifying image `alt` text presence, heading hierarchy (`h1`-`h3`), asset size budgets, and zero missing `<meta description>` tags.
15. **Automatic Image Optimization & Responsive `srcset` Generation** - `Score: 15/20` (`Ease: 6/10` | `Benefit: 9/10`)
    Convert uploaded PNG/JPEG assets into WebP variants at multiple widths (`480w`, `960w`, `1600w`) via Pillow and emit responsive `<img srcset>` attributes across cards and pages.
16. **Scheduled Publishing & Embargo Dates** - `Score: 15/20` (`Ease: 7/10` | `Benefit: 8/10`)
    Add `publish_at` UTC timestamps to `PageRecord` and `DocumentRecord` so Stage 3/5 builds automatically exclude future-dated items until due and expose a scheduled queue tab.
17. **Custom URL Redirects & Alias Table** - `Score: 15/20` (`Ease: 7/10` | `Benefit: 8/10`)
    Add a `RedirectRule` MFDB entity (`from_path`, `to_url`, `status_code`) that emits Cloudflare `_redirects` files and static meta-refresh HTML stubs for moved slugs.
18. **Content Revision History & Diff Viewer** - `Score: 15/20` (`Ease: 7/10` | `Benefit: 8/10`)
    Snapshot previous `content_bodies/<uuid>.html` versions into per-slot revision folders on save, with a stdlib `difflib` admin diff viewer and one-click rollback.
19. **Static OpenGraph & Social Preview Card Generator** - `Score: 15/20` (`Ease: 7/10` | `Benefit: 8/10`)
    Automatically render Tri-Color BECSS OpenGraph PNG/WebP cards via Pillow during Stage 2 for pages lacking a custom featured image, using the page title, category, and site brand mark.
20. **Live-Reload Dev Watch Mode (`cms_cli.py watch`)** - `Score: 15/20` (`Ease: 8/10` | `Benefit: 7/10`)
    Watch the active slot's MFDB data, content bodies, and theme pack files via stdlib polling to automatically trigger incremental builds during local theme development.

## Tier 3 - Deeper Architectural Expansions (`13-14 / 20`)

21. **Tag & Cross-Archetype Taxonomy System** - `Score: 14/20` (`Ease: 5/10` | `Benefit: 9/10`)
    Add a first-class `Tag` entity and cross-archetype tag mapping across Editorial, Documentation, Portfolio, Video Hub, and Standalone Apps, emitting static `/tags/<slug>/index.html` feeds.
22. **Activity Audit Log (`AuditEvent` Entity)** - `Score: 14/20` (`Ease: 7/10` | `Benefit: 7/10`)
    Record timestamped admin mutations (builds, slot switches, publishes, resets, deletes, imports) in a bounded BEJSON 105 table surfaced on `/` and `/system`.
23. **Live Skeleton & Template Editor with Fluff Lint Preview** - `Score: 14/20` (`Ease: 7/10` | `Benefit: 7/10`)
    Provide an in-admin code editor for `resources/themes/<pack>/templates/` files that runs `scaffold_fluff_linter` and token verification before saving changes.
24. **Multi-Target Static Deployment Adapters** - `Score: 13/20` (`Ease: 5/10` | `Benefit: 8/10`)
    Extend `svc_cloudflare.py` into a pluggable publisher supporting GitHub Pages (`gh-pages` push), Netlify CLI, S3/R2 bucket sync, and local rsync/SFTP targets alongside Cloudflare Pages.
25. **Local REST/JSON Export API & Webhook Hooks** - `Score: 13/20` (`Ease: 7/10` | `Benefit: 6/10`)
    Expose read-only token-authenticated JSON endpoints for slot entities and configurable post-build/post-deploy webhooks (`ENV:WEBHOOK_URL`) to trigger external automation or Termux notifications.

**Reply with the numbers or ranges of the features you want to plan and build (e.g., "1-5, 8, 14").**

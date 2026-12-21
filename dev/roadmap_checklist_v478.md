# IntegrityCMS Feature Roadmap & Hardening Checklist (V478+)
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`

Execute and harden **one feature at a time**, running the full test suite, static build, and lint gate before checking off each item and moving to the next.

## Active Scope
- `AGENTS.md` updated: `editorial`, `documents`, and `projects` taxonomies are open for modification.
- Hard hold remains on `#18` in `dev/TODO.md`.

---

## Feature Checklist

- [x] **[F1] Projects Taxonomy (COMPLETED & HARDENED in V478 / PKG145) (PRIORITY #1 - Multi-Page Hub, Top Sub-Tab Switcher, Labeled External Links, Linked Blog Posts Feed)**
  - [x] Domain helper `src/domain/dom_projects.py` for structured `project_spec_meta_json` (`overview_md`, `external_links`, `sub_pages`, GitHub `stats` preservation).
  - [x] Service layer `src/services/svc_projects.py` with project CRUD, sub-page CRUD, labeled external links normalization, safe project deletion (clears `page_project_uuid_fk` on linked posts), and GitHub stats merge preservation in `src/services/svc_github.py`.
  - [x] Admin UI in `src/web/blueprints/bp_portfolio.py` (project create/edit with overview Markdown, labeled external resource links, category/media selectors, sub-pages CRUD routes, linked editorial posts view, and project delete with CSRF).
  - [x] Public `PortfolioRenderer` + `scaffold_project_showcase.html` + `skeletons/portfolio/page.html` + `skeletons/portfolio/feed.html` + `becss-site.js` top sub-tab switcher (`Overview`, each sub-page tab, `Resources`, `Posts`) + standalone sub-page URLs (`projects/<slug>/<sub_slug>/index.html`) + breadcrumbs.
  - [x] Draft-leak fix in `src/services/svc_site_builder.py` so `pages_by_project` includes only `published` editorial posts sorted newest-first.
  - [x] Hardening & verification tests in `tests/test_v478_projects_taxonomy.py` (XSS sanitization, URL scheme filtering, slug collision/reserved slug handling, GitHub sync non-clobbering, linked posts draft isolation, 404/CSRF checks).

- [x] **[F2] Bulletins Sidebar Removal (Widget-Only Entry) (COMPLETED & HARDENED in V480 / PKG147)**
  - [x] Remove Bulletins from default sidebar/topbar navigation links while keeping `/bulletins/index.html` generation and Bulletins widget "View all bulletins" link intact.
  - [x] Harden and verify with dedicated unit tests.

- [x] **[F3] Authors Taxonomy (Profile Pages + Author Posts Feed, Not in Sidebar) (COMPLETED & HARDENED in V481 / PKG148)**
  - [x] Ensure Authors do not appear in sidebar navigation and do not own a separate posts table.
  - [x] Render dedicated author profile pages (`/authors/<slug>/index.html`) displaying author bio, avatar, links, and an author posts feed (published posts linked via `page_author_uuid_fk`).
  - [x] Verify author selector in editorial post editor and harden with unit tests.

- [x] **[F4] Custom Homepage HTML / Homepage Article Section (COMPLETED & HARDENED in V482 / PKG149)**
  - [x] Add dedicated custom HTML editor section and/or homepage article selector in Home Editor (`bp_home_editor.py`) and render cleanly on the main page (`index.html`) with strict HTML sanitization.
  - [x] Harden and verify with unit tests (`tests/test_v482_home_custom_html_article.py`).

- [x] **[F5] Wide Vertically Thin Widget Slot Below Posts + Reusable Widget Settings (COMPLETED & HARDENED in V485 / PKG152)**
  - [x] Added wide, vertically thin `{{ POST_BELOW_WIDGET }}` slot below blog posts and static content pages (`scaffold_blog_post.html`, `skeletons/editorial/page.html`, `scaffold_content_page.html`, `.becss-slim-widget` in `05_home_widgets.css`).
  - [x] Added dedicated backend Dashboard Widget Settings section (`/widgets`, `/widgets/<widget_key>`, `/widgets/slots/save` via `bp_widgets.py` + `dom_widgets.py`) to configure each reusable widget once (`social_strip`, `slim_cta_bar`, `slim_links_bar`, `slim_custom_html`) and assign configured widgets to page slots (`post_below`, `page_below`).
  - [x] Hardened and verified with unit tests (`tests/test_v485_reusable_widgets_and_post_slot.py`), plus Termux/Python 3.14 test fixes (ephemeral preview port + closed mocked `HTTPError`).

- [x] **[F6] IntegrityCMS Timestamp Standards Library (`YYYY-MM-DD HH:MM` Pacific Standard Time) + Editable Publish Timestamps (COMPLETED & HARDENED in V486 / PKG153)**
  - [x] Built canonical Pacific Time standards library (`src/infra/inf_time.py`) normalizing, validating, and formatting timestamps to `YYYY-MM-DD HH:MM` Pacific (`America/Los_Angeles`) with automatic DST (PDT/PST) handling and epoch sort keys.
  - [x] Auto-generated canonical Pacific publish timestamps on post creation, added editable `page_created_at` input with validation in `bp_editorial.py`, preserved publish timestamps across body edits, displayed `YYYY-MM-DD HH:MM PT` in admin table and post bylines, and enforced deterministic publish-timestamp feed ordering across Home, Blog, Category, Author, Project, and RSS feeds.
  - [x] Hardened and verified with dedicated unit and integration tests (`tests/test_v486_timestamp_standards.py`).

- [x] **[F7] Universal Breadcrumbs Across All Page & Post Templates (COMPLETED & HARDENED in V484 / PKG151)**
  - [x] Ensure all 22 non-root/non-partial public templates render `<nav class="becss-breadcrumbs" aria-label="Breadcrumb">{{ BREADCRUMBS }}</nav>` with valid hierarchical links.
  - [x] Harden and verify with automated template coverage tests across every template and rendered page (`tests/test_v484_cohesion_design_and_breadcrumbs.py`).

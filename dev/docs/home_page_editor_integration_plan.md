# IntegrityCMS Home Page Editor Integration Plan
- **Domains**: `[global, document, data_bejson, branding, libraries_105]`

- **Target System**: `IntegrityCMS` (V453+ / BEJSON 105 / MFDB v1.40 / 6-Tier Architecture)
- **Status**: Architecture & Integration Plan Only (No Code Implemented)
- **Scope Compliance**: Respects `AGENTS.md` Tier 1-6 boundaries, zero inline `style="..."`, CSS custom properties (`var(--...)`), zero external CDNs, and the active `pages` (`editorial`) taxonomy scope freeze.

## 1. Layout Topology (BEHTML 8-Lane Spatial Structure)
The home page (`index.html` via `scaffold_master_index.html`) is organized into three deterministic stacked zones inside `.becss-main`:

1. **Zone 1 -- Top `8x3` Widget Space (`HOME_TOP_WIDGET_8X3`)**
   - Full 8-lane span (`grid-column: span 8`) x 3 quantized vertical units (`min-height: calc(var(--home-row-unit) * 3)`).
   - **Default Widget**: `news_latest_bulletin_feed` (News / Latest Bulletin Post Feed built specifically for the `8x3` aspect ratio).
   - Can be toggled off or switched to another `8x3`-compatible widget (e.g., `bulletin_banner`) from the Home Page Editor.
2. **Zone 2 -- Two-Column `4x4` Widget Space (`HOME_MID_LEFT_4X4` + `HOME_MID_RIGHT_4X4`)**
   - Two equal 4-lane x 4-unit widget containers side by side (`grid-template-columns: repeat(2, minmax(0, 1fr))` on desktop, collapsing to 1 column at `<= 768px`).
   - **Default Widgets (Left & Right)**: Both slots default to **`cta_card`** (Customizable Call-to-Action Widget), independently editable or swappable to any other `4x4`-compatible widget (`category_spotlight`, `pinned_page_card`, `quick_links`, `custom_markdown_card`, or `none`).
   - If both `4x4` slots are disabled / set to `none`, the Zone 2 wrapper is omitted cleanly with zero empty whitespace.
3. **Zone 3 -- Featured Posts Feed (`HOME_CATEGORY_BAR` + `FEATURED_GRID`)**
   - Sits directly below the `4x4` widget row.
   - Retains the existing pages-scoped category pill bar (`All` + active `editorial` categories), sort combo box (`#becss-feed-sort` defaulting to `value="0"` Timestamp Newest First), and canonical BECSS feed cards (author placeholder + Pacific Time `YYYY-MM-DD PT`).
   - Configurable in the Home Page Editor for feed mode (`latest_published` or `category_filtered`), max card limit (default `12`), and optional deduplication of the `8x3` lead post.

## 2. Design Lessons Adopted from `Experimental_CMS` Widgets (Clean-Room)
Studying `Experimental_CMS`'s widget subsystem (`lib_bejson_ExpCMS_widgets.py` and `_widget_picker.html`) surfaces four strong design principles to adopt, plus two anti-patterns to replace:

- **Adopt -- Declarative Parameter-Schema Registry**: Every widget declares `key`, `label`, `description`, `compatible_slots`, `params` (`name`, `label`, `type`, `default`, `options`), and a pure `render(slot_id, params, build_ctx, snapshot) -> (html, consumed_uuids)` function. The Admin Home Editor **auto-generates** each slot's form directly from `params`, so adding a new widget never requires hand-coding blueprint HTML.
- **Adopt -- First-Class Customizable CTA Widget**: Mirrors `Experimental_CMS`'s clean `cta_box` parameter model (`heading`, `body`, `button_text`, `button_url`) expanded with a BECSS eyebrow badge, optional secondary link, and tokenized theme accent variant.
- **Adopt -- Strict Output Escaping & URL Sanitization**: Every user-supplied field passes through `html.escape(..., quote=True)` and `sanitize_url(..., allow_relative=True)` (plus `sanitize_html()` for markdown/rich blocks).
- **Adopt -- Zero-CDN Static Output & Slot Isolation**: Zero external network calls or runtime JS required; each slot carries a deterministic `data-home-slot="<slot_id>"` scope so Left and Right CTA cards never collide.
- **Improve (Do NOT Copy from `Experimental_CMS`)**:
  - Reject per-instance inline `<style>` tags and inline `style="..."` attributes (`_widget_picker.html`). All widget styling lives in `resources/themes/default/styles/skeletons/05_home_widgets.css` driven strictly by `tokens.css` variables so Dark and Light themes stay 100% cohesive with zero curvature (`border-radius: 0`).
  - Enforce slot-size filtering (`"8x3"` vs `"4x4"`) so wide news banners and square CTA cards only appear in matching geometry.

## 3. Built-In Default Widget Specifications

### A. Top `8x3` Default: `news_latest_bulletin_feed`
Purpose-built for the wide, compact `8x3` banner footprint:
- **Desktop Internal Split (8 lanes -> 5 + 3)**:
  - **Left 5 Lanes (Lead Bulletin / Latest News Story)**: Category/status badge, clickable headline (`<h2>`), author placeholder + `YYYY-MM-DD PT` timestamp, 2-line clamped excerpt (`-webkit-line-clamp: 2`), and `Read ->` link.
  - **Right 3 Lanes (Recent Bulletin Rail)**: Compact stacked list of the next 3 newest matching posts (title + `YYYY-MM-DD PT` date per row, zero thumbnails so height stays locked to 3 units).
- **Mobile Collapse (`<= 768px`)**: Stacks Lead Story above the Recent Bulletin Rail inside one bordered container.
- **Data Fallback Chain**: (1) Published `PageRecord` items in selected `editorial` category UUID -> (2) Latest published `editorial` pages site-wide -> (3) Configured fallback bulletin title/body.
- **Declarative `params`**: `heading`, `category_uuid` (optional `editorial` category select), `rail_count` (`0..4`, default `3`), `fallback_title`, `fallback_body`.

### B. Left & Right `4x4` Default: `cta_card` (Customizable Call-to-Action)
Purpose-built for the balanced `4x4` half-width footprint:
- **Anatomy**:
  - Top eyebrow/badge (`<span class="becss-badge">`)
  - Bold title (`<h2 class="becss-home-cta__title">`)
  - Concise description/value proposition (`<p class="becss-home-cta__body">`)
  - Action footer pinned to the bottom of the `4x4` card (`margin-top: auto`): primary CTA button (`.becss-btn--primary` or `.becss-btn--accent`) + optional secondary text link.
- **Declarative `params`**:
  - `badge` (`text`, e.g., `"FEATURED"` / `"COMMUNITY"`)
  - `heading` (`text`, required when enabled)
  - `body` (`textarea`, concise 1-3 sentences)
  - `button_text` (`text`, e.g., `"Explore Guides"`)
  - `button_url` (`text`, relative like `blog/index.html` or sanitized `https://...`)
  - `secondary_text` (`text`, optional)
  - `secondary_url` (`text`, optional)
  - `variant` (`select`: `"surface"` | `"accent-border"` | `"high-contrast"` -- mapped strictly to CSS classes using `tokens.css` variables)
- **Additional Swappable `4x4` Widgets in Registry**: `category_spotlight`, `pinned_page_card`, `quick_links`, `custom_markdown_card`, `none`.

## 4. Persistence Model (BEJSON 105 / Zero-Migration `SiteConfig`)
Store all home layout settings inside the existing `SiteConfig` BEJSON 105 table under `config_group = "home_layout"`:

| `config_key` | Default Value | Purpose |
|---|---|---|
| `home_top_enabled` | `"true"` | Show/hide the `8x3` top widget zone |
| `home_top_widget_type` | `"news_latest_bulletin_feed"` | Registered `8x3` widget key |
| `home_top_widget_config` | `"{}"` | Validated JSON params for `8x3` slot |
| `home_mid_left_widget_type` | `"cta_card"` | Registered `4x4` widget key (default CTA) |
| `home_mid_left_widget_config` | `"{...}"` | Validated JSON params for Left `4x4` CTA |
| `home_mid_right_widget_type` | `"cta_card"` | Registered `4x4` widget key (default CTA) |
| `home_mid_right_widget_config` | `"{...}"` | Validated JSON params for Right `4x4` CTA |
| `home_featured_heading` | `"Featured Posts"` | Section heading above the feed |
| `home_featured_mode` | `"latest_published"` | `latest_published` or `category_filtered` |
| `home_featured_category_uuid` | `""` | Optional `editorial` category filter |
| `home_featured_limit` | `"12"` | Max cards rendered in `FEATURED_GRID` |
| `home_exclude_top_ids` | `"true"` | Avoid duplicating `8x3` lead post in feed |

## 5. Tier 1-6 Integration Map
1. **Tier 3 Domain -- `src/domain/dom_home_widgets.py` (New, Pure Python, Zero Flask)**:
   - Houses `HOME_WIDGET_REGISTRY`, schema-driven param validation/defaults, `news_latest_bulletin_feed`, `cta_card`, and additional `4x4` widget renderers.
   - Reuses `format_pacific_date`, `sanitize_url`, `sanitize_html`, and `Author` fallback. Zero inline styles.
2. **Tier 4 Service -- `src/services/svc_site_builder.py`**:
   - Updates `_render_master_index()` to render `HOME_TOP_8X3`, `HOME_MID_4X4_ROW`, `HOME_CATEGORY_BAR`, and `FEATURED_GRID` into `scaffold_master_index.html`.
   - Omits `HOME_MID_4X4_ROW` when both `4x4` slots resolve to empty/disabled.
3. **Tier 5 Web Blueprint -- `src/web/blueprints/bp_home_editor.py` (`/home-editor`)**:
   - Visual wireframe editor mirroring the exact `8x3` -> `4x4 | 4x4` -> `Featured Feed` layout.
   - Dynamically renders each slot's form inputs from `HOME_WIDGET_REGISTRY[widget_type]["params"]` (using `admin-shell.css` component classes, zero inline styles, CSRF on all POSTs).
   - Provides **Save Layout** and **Save & Build** actions.
4. **Public CSS Skeleton -- `resources/themes/default/styles/skeletons/05_home_widgets.css`**:
   - Auto-composed by `dom_theme_engine.compose_theme_css()`.
   - Defines `.becss-home-zone--8x3`, `.becss-home-news-widget` (5/3 split -> 1-col stack), `.becss-home-zone--4x4-row` (2-col -> 1-col stack at `<= 768px`), and `.becss-home-cta` + `.becss-home-cta--accent-border` / `.becss-home-cta--high-contrast` using `tokens.css` variables exclusively.

## 6. Phased Implementation Checklist (When Approved to Build)
1. **Phase 1 -- Domain Registry & CSS Skeleton**: Implement `src/domain/dom_home_widgets.py` (`news_latest_bulletin_feed`, `cta_card`, and `4x4` widgets), add `05_home_widgets.css`, and wire `scaffold_master_index.html` + `_render_master_index()`.
2. **Phase 2 -- Schema-Driven Admin Home Editor**: Add `src/web/blueprints/bp_home_editor.py` (`/home-editor`), sidebar nav entry, and dynamic param form rendering for `8x3`, Left `4x4`, Right `4x4`, and Featured Feed controls.
3. **Phase 3 -- Verification**: Add unit tests for `news_latest_bulletin_feed` fallback chain, default Left/Right `cta_card` rendering and escaping, slot omission when disabled, zero inline styles, AST ceilings (`CC <= 20`, nesting `<= 4`), `cms_cli.py build`, and `cms_cli.py lint`.

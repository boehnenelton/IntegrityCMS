"""
Library:         lib_bejson_EBook_renderer.py
Family:          EBook
Module Purpose:  Modern semantic HTML5 and BECSS Tri-Color layout renderer for EBook library family (strictly no html3).
Architecture:    BEJSON 104 Presentation Layer enforcing WCAG AAA Tri-Color contrast, responsive typography, and subpage routing.
Version:         2.1.0
Release_Version: 320
Date:            2026-12-06
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   6b81b2d3-4e7a-4c1b-c80f-5a2b3c4d5e79
License:         PolyForm-Noncommercial-1.0.0
"""

from datetime import datetime, timezone
import html as html_escape_module
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

try:
    from .lib_bejson_EBook_core import (
        EBookEntityRecord,
        format_inline_markdown,
    )
except ImportError:
    from lib_bejson_EBook_core import (
        EBookEntityRecord,
        format_inline_markdown,
    )

try:
    from .lib_bejson_EBook_md2html import (
        convert_markdown_to_cms_html,
        extract_toc_headings,
    )
except ImportError:
    from lib_bejson_EBook_md2html import (
        convert_markdown_to_cms_html,
        extract_toc_headings,
    )

AUTHOR_CREDIT: str = "Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton"


def get_shared_becss_tokens() -> str:
    """Return authoritative CMS-matched Dark & Light Reader CSS (Inter + Source Code Pro, #050505/#FFFFFF/#DE2626)."""
    return """
    html { font-size: 92%; max-width: 100%; overflow-x: hidden; }

    :root, [data-theme="dark"] {
      --primary-color: #DE2626;
      --accent-red: #DE2626;
      --accent-red-hover: #EF4444;
      --accent-blue: #3B82F6;
      --bg-base: #050505;
      --bg-nav: rgba(10, 10, 10, 0.95);
      --bg-surface: #0F0F0F;
      --bg-elevated: #141414;
      --border-color: #1A1A1A;
      --border-subtle: #151515;
      --fg-primary: #FFFFFF;
      --fg-secondary: rgba(255, 255, 255, 0.88);
      --fg-muted: #888888;
      --chip-bg: #121212;
      --code-bg: #0A0A0A;
      --code-text: #E0E0E0;
      --quote-bg: #140A0A;
      --radius-sm: 4px;
      --radius-main: 4px;
      --font-body: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      --font-heading: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      --font-mono: 'Source Code Pro', "JetBrains Mono", Menlo, Consolas, monospace;
    }

    [data-theme="light"] {
      --primary-color: #DE2626;
      --accent-red: #DE2626;
      --accent-red-hover: #B91C1C;
      --accent-blue: #2563EB;
      --bg-base: #FFFFFF;
      --bg-nav: rgba(255, 255, 255, 0.96);
      --bg-surface: #F7F7F7;
      --bg-elevated: #EFEFEF;
      --border-color: #E2E2E2;
      --border-subtle: #ECECEC;
      --fg-primary: #0A0A0A;
      --fg-secondary: #1F1F1F;
      --fg-muted: #555555;
      --chip-bg: #F2F2F2;
      --code-bg: #F4F4F4;
      --code-text: #111111;
      --quote-bg: #FDF2F2;
    }

    * { box-sizing: border-box; margin: 0; padding: 0; }

    body {
      background-color: var(--bg-base);
      color: var(--fg-primary);
      font-family: var(--font-body);
      font-size: 15px;
      line-height: 1.75;
      min-height: 100vh;
      max-width: 100%;
      overflow-x: hidden;
      -webkit-font-smoothing: antialiased;
      padding: 0 0 72px 0;
      transition: background-color 0.2s ease, color 0.2s ease;
    }

    img { max-width: 100% !important; height: auto !important; display: block; border-radius: var(--radius-sm); }

    .becss-portal-shell {
      width: 100%;
      max-width: 860px;
      min-width: 0;
      margin: 0 auto;
      padding: 18px 24px 0 24px;
    }

    /* Sticky CMS Header Bar */
    .becss-header-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      padding: 12px 0;
      background: var(--bg-nav);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--border-color);
      margin-bottom: 24px;
      position: sticky;
      top: 0;
      z-index: 100;
    }

    .becss-brand-wrap {
      display: flex;
      align-items: center;
      gap: 10px;
      min-width: 0;
      flex: 1 1 auto;
    }

    .becss-cube-icon {
      width: 14px;
      height: 14px;
      background: var(--primary-color);
      display: inline-block;
      flex-shrink: 0;
    }

    .becss-brand-title {
      font-family: var(--font-heading);
      font-size: clamp(0.95rem, 3.6vw, 1.25rem);
      font-weight: 900;
      letter-spacing: -0.5px;
      text-transform: uppercase;
      color: var(--fg-primary);
      text-decoration: none;
      overflow-wrap: anywhere;
    }

    .becss-brand-title:hover { color: var(--primary-color); }

    .becss-theme-toggle {
      background: var(--bg-surface);
      border: 1px solid var(--border-color);
      color: var(--fg-primary);
      font-family: var(--font-mono);
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      padding: 5px 10px;
      border-radius: var(--radius-sm);
      cursor: pointer;
    }

    .becss-theme-toggle:hover {
      border-color: var(--primary-color);
      color: var(--primary-color);
    }

    /* Breadcrumbs */
    .becss-breadcrumbs {
      display: flex;
      align-items: center;
      gap: 8px;
      font-family: var(--font-mono);
      font-size: 11.5px;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--fg-muted);
      margin-bottom: 16px;
      flex-wrap: wrap;
    }

    .becss-crumb-link { color: var(--fg-muted); text-decoration: none; }
    .becss-crumb-link:hover { color: var(--primary-color); }
    .becss-crumb-sep { color: var(--fg-muted); opacity: 0.5; }
    .becss-crumb-active { color: var(--primary-color); font-weight: 700; }

    /* Compact Book Metrics Strip */
    .becss-telemetry-banner {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 130px), 1fr));
      gap: 8px;
      margin-bottom: 20px;
      width: 100%;
    }

    .telemetry-card {
      min-width: 0;
      background: var(--bg-surface);
      border: 1px solid var(--border-color);
      border-left: 3px solid var(--primary-color);
      border-radius: var(--radius-sm);
      padding: 8px 12px;
    }

    .telemetry-label {
      font-family: var(--font-mono);
      font-size: 10px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--fg-muted);
    }

    .telemetry-val {
      font-size: 1.05rem;
      font-weight: 900;
      color: var(--fg-primary);
      line-height: 1.25;
    }

    /* Search Input */
    .becss-search-wrap { margin-bottom: 20px; }
    .becss-search-input {
      width: 100%;
      padding: 10px 14px;
      background: var(--bg-surface);
      border: 1px solid var(--border-color);
      border-radius: var(--radius-sm);
      color: var(--fg-primary);
      font-family: var(--font-body);
      font-size: 14px;
      outline: none;
    }
    .becss-search-input:focus { border-color: var(--primary-color); }

    /* CMS-Styled Book Table of Contents (Single-Page Width, Hairline Rules) */
    .becss-book-toc {
      width: 100%;
      border-top: 2px solid var(--primary-color);
      border-bottom: 1px solid var(--border-color);
      margin-bottom: 36px;
    }

    .becss-chapter-row {
      display: block;
      text-decoration: none;
      color: inherit;
      padding: 12px 6px;
      border-bottom: 1px solid var(--border-color);
      width: 100%;
      min-width: 0;
      transition: background-color 0.12s ease;
    }

    .becss-chapter-row:last-child { border-bottom: none; }
    .becss-chapter-row:hover { background: var(--bg-surface); }
    .becss-chapter-row:hover .becss-chapter-link { color: var(--primary-color); }

    .becss-chapter-row-top {
      display: flex;
      align-items: baseline;
      gap: 10px;
      min-width: 0;
    }

    .becss-chapter-num {
      font-family: var(--font-mono);
      font-size: 12px;
      font-weight: 800;
      color: var(--primary-color);
      flex: 0 0 auto;
      min-width: 28px;
    }

    .becss-chapter-link {
      font-family: var(--font-heading);
      font-size: 1.02rem;
      font-weight: 800;
      letter-spacing: -0.3px;
      color: var(--fg-primary);
      line-height: 1.3;
      overflow-wrap: anywhere;
    }

    .becss-chapter-meta-row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 4px 8px;
      margin-top: 4px;
      padding-left: 38px;
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--fg-muted);
    }

    .becss-chapter-meta-sep { opacity: 0.45; }

    /* Subpage Action & Paging Bars */
    .becss-subpage-action-bar,
    .becss-chapter-paging-bar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      padding: 10px 0;
      margin-bottom: 16px;
      border-bottom: 1px solid var(--border-color);
    }

    .becss-nav-btn {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 6px 12px;
      background: var(--bg-surface);
      border: 1px solid var(--border-color);
      border-radius: var(--radius-sm);
      color: var(--fg-primary);
      text-decoration: none;
      font-size: 12px;
      font-family: var(--font-mono);
      font-weight: 700;
    }

    .becss-nav-btn:hover:not(.disabled) {
      border-color: var(--primary-color);
      color: var(--primary-color);
    }

    .becss-nav-btn.disabled { opacity: 0.35; pointer-events: none; }
    .becss-tracker-pill { font-family: var(--font-mono); font-size: 11px; color: var(--fg-muted); text-transform: uppercase; }

    /* CMS Article / Book Reading Typography */
    .becss-cover-card {
      padding: 12px 0 22px 0;
      margin-bottom: 28px;
      border-bottom: 2px solid var(--border-color);
      width: 100%;
      min-width: 0;
    }

    .becss-badge-eyebrow {
      font-family: var(--font-mono);
      font-size: 11px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.14em;
      color: var(--primary-color);
      margin-bottom: 8px;
    }

    .becss-cover-title {
      font-family: var(--font-heading);
      font-size: clamp(1.65rem, 5.5vw, 2.75rem);
      font-weight: 900;
      letter-spacing: -1.2px;
      line-height: 1.1;
      color: var(--fg-primary);
      margin-bottom: 10px;
      overflow-wrap: anywhere;
    }

    .becss-cover-sub { font-size: 0.95rem; color: var(--fg-muted); margin-bottom: 12px; }

    /* In-Chapter TOC */
    .becss-toc-card {
      padding: 0 0 20px 0;
      margin-bottom: 28px;
      border-bottom: 1px solid var(--border-color);
      width: 100%;
      min-width: 0;
    }

    .becss-toc-title {
      font-family: var(--font-mono);
      font-size: 11px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.12em;
      color: var(--primary-color);
      margin-bottom: 12px;
    }

    .becss-toc-list { list-style: none; display: flex; flex-direction: column; gap: 8px; }
    .becss-toc-item { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; font-size: 13.5px; }
    .becss-toc-link { color: var(--fg-primary); text-decoration: none; font-weight: 600; overflow-wrap: anywhere; }
    .becss-toc-link:hover { color: var(--primary-color); }
    .becss-toc-leader { flex: 1; border-bottom: 1px dotted var(--border-color); }
    .becss-toc-page { font-family: var(--font-mono); font-size: 11px; color: var(--fg-muted); flex-shrink: 0; }

    /* Sections & Reading Prose (Exact CMS dark.css / light.css Rules) */
    .becss-section-article {
      width: 100%;
      min-width: 0;
      margin-bottom: 36px;
      padding-bottom: 24px;
      border-bottom: 1px solid var(--border-color);
    }

    .section-header { margin-bottom: 18px; }
    .section-eyebrow {
      font-family: var(--font-mono);
      font-size: 10.5px;
      font-weight: 800;
      color: var(--primary-color);
      text-transform: uppercase;
      letter-spacing: 0.12em;
    }

    .section-title {
      font-family: var(--font-heading);
      font-size: clamp(1.3rem, 4vw, 1.85rem);
      font-weight: 900;
      letter-spacing: -0.6px;
      line-height: 1.18;
      color: var(--fg-primary);
      border-left: 5px solid var(--primary-color);
      padding-left: 14px;
      margin-top: 6px;
      overflow-wrap: anywhere;
    }

    .section-timestamp { font-family: var(--font-mono); font-size: 11px; color: var(--fg-muted); margin-top: 4px; }

    .becss-paragraph {
      margin-bottom: 20px;
      font-size: 1.06rem;
      line-height: 1.8;
      color: var(--fg-secondary);
      overflow-wrap: break-word;
    }

    .becss-paragraph strong, .becss-paragraph b, .becss-list-item strong { color: var(--primary-color); font-weight: 700; }
    .becss-paragraph a, .becss-list-item a { color: var(--primary-color); text-decoration: underline; }
    .becss-paragraph code, .becss-list-item code {
      font-family: var(--font-mono);
      background: var(--code-bg);
      color: var(--code-text);
      padding: 0.12em 0.35em;
      border-radius: 3px;
      font-size: 0.88em;
      border: 1px solid var(--border-color);
    }

    .becss-blockquote {
      background: var(--quote-bg);
      border-left: 4px solid var(--primary-color);
      padding: 14px 18px;
      margin: 20px 0;
      color: var(--fg-muted);
      border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
    }

    .becss-code-block {
      background: var(--code-bg);
      color: var(--code-text);
      border: 1px solid var(--border-color);
      border-left: 4px solid var(--primary-color);
      border-radius: var(--radius-sm);
      padding: 16px;
      margin: 20px 0;
      max-width: 100%;
      overflow-x: auto;
      -webkit-overflow-scrolling: touch;
      font-family: var(--font-mono);
      font-size: 0.9rem;
      line-height: 1.55;
    }

    .becss-list-item { margin-left: 22px; margin-bottom: 8px; font-size: 1.02rem; color: var(--fg-secondary); }
    .meta-chip { font-family: var(--font-mono); font-size: 11px; color: var(--fg-muted); }

    .becss-portal-footer {
      text-align: center;
      margin-top: 48px;
      padding-top: 20px;
      border-top: 1px solid var(--border-color);
      font-size: 11.5px;
      color: var(--fg-muted);
      font-family: var(--font-mono);
    }


    /* Exact CMS .bejson-cms-article Semantic Content Rules (MD_To_HTML v3.1.0 Parity) */
    .bejson-cms-article { width: 100%; min-width: 0; font-size: 1.06rem; line-height: 1.8; color: var(--fg-secondary); overflow-wrap: break-word; }
    .bejson-cms-article h1 { margin: 36px 0 18px 0; font-size: 1.95rem; font-weight: 900; letter-spacing: -1px; color: var(--fg-primary); line-height: 1.15; overflow-wrap: anywhere; }
    .bejson-cms-article h2 { margin: 44px 0 18px 0; font-size: 1.55rem; font-weight: 900; letter-spacing: -0.6px; color: var(--fg-primary); border-left: 5px solid var(--primary-color); padding-left: 16px; line-height: 1.18; overflow-wrap: anywhere; }
    .bejson-cms-article h3, .bejson-cms-article h4, .bejson-cms-article h5, .bejson-cms-article h6 { margin: 28px 0 12px 0; font-weight: 900; color: var(--primary-color); line-height: 1.25; overflow-wrap: anywhere; }
    .bejson-cms-article h3 { font-size: 1.28rem; }
    .bejson-cms-article h4 { font-size: 1.1rem; }
    .bejson-cms-article p { margin-bottom: 20px; }
    .bejson-cms-article a { color: var(--primary-color); text-decoration: underline; overflow-wrap: anywhere; }
    .bejson-cms-article strong, .bejson-cms-article b { color: var(--primary-color); font-weight: 700; }
    .bejson-cms-article ul { list-style-type: disc; padding-left: 1.5rem; margin: 0 0 20px 0; }
    .bejson-cms-article ol { list-style-type: decimal; padding-left: 1.5rem; margin: 0 0 20px 0; }
    .bejson-cms-article li { margin: 0.35rem 0; }
    .bejson-cms-article .task-list { list-style: none !important; padding-left: 0 !important; margin: 0 0 20px 0; }
    .bejson-cms-article .task-item { display: flex; align-items: center; gap: 0.6rem; margin-bottom: 0.45rem; }
    .bejson-cms-article .task-item input[type="checkbox"] { accent-color: var(--primary-color); width: 16px; height: 16px; }
    .bejson-cms-article code { font-family: var(--font-mono); background: var(--code-bg); color: var(--code-text); padding: 0.14em 0.38em; border-radius: 3px; font-size: 0.87em; border: 1px solid var(--border-color); overflow-wrap: anywhere; }
    .bejson-cms-article pre { background: var(--code-bg); color: var(--code-text); padding: 16px 18px; border-radius: 4px; border: 1px solid var(--border-color); border-left: 4px solid var(--primary-color); margin: 20px 0 26px 0; font-family: var(--font-mono); font-size: 0.88rem; line-height: 1.55; max-width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; white-space: pre; }
    .bejson-cms-article pre code { background: none; border: none; padding: 0; font-size: inherit; }
    .bejson-cms-article blockquote { border-left: 4px solid var(--primary-color); padding: 12px 18px; margin: 20px 0; background: var(--quote-bg); color: var(--fg-muted); border-radius: 0 4px 4px 0; }
    .bejson-cms-article blockquote p:last-child { margin-bottom: 0; }
    .bejson-cms-article .callout { border-left: 4px solid var(--primary-color); padding: 12px 18px; margin: 20px 0; background: var(--bg-surface); color: var(--fg-primary); border-radius: 0 4px 4px 0; }
    .bejson-cms-article .callout-note { border-left-color: #2563EB; }
    .bejson-cms-article .callout-tip { border-left-color: #16A34A; }
    .bejson-cms-article .callout-important { border-left-color: #7C3AED; }
    .bejson-cms-article .callout-warning { border-left-color: #D97706; }
    .bejson-cms-article .callout-caution { border-left-color: #DC2626; }
    .bejson-cms-article hr { border: none; border-top: 1px solid var(--border-color); margin: 32px 0; }
    .bejson-cms-article del { color: var(--fg-muted); text-decoration: line-through; }
    .bejson-cms-article .table-container { width: 100%; max-width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; margin: 20px 0 28px 0; border: 1px solid var(--border-color); border-radius: 4px; background: var(--bg-surface); }
    .bejson-cms-article table { width: 100%; border-collapse: collapse; margin: 0; font-size: 0.9rem; text-align: left; }
    .bejson-cms-article th, .bejson-cms-article td { padding: 10px 14px; border-bottom: 1px solid var(--border-color); border-right: 1px solid var(--border-color); line-height: 1.45; }
    .bejson-cms-article th { font-family: var(--font-mono); font-size: 0.78rem; font-weight: 800; text-transform: uppercase; color: var(--primary-color); background: var(--bg-elevated); }
    .bejson-cms-article th:last-child, .bejson-cms-article td:last-child { border-right: none; }
    .bejson-cms-article tr:last-child td { border-bottom: none; }

    @media (max-width: 640px) {
      .becss-portal-shell { padding: 10px 14px 0 14px; }
      .becss-toc-leader { display: none; }
      .becss-chapter-paging-bar { flex-direction: column; align-items: stretch; }
      .becss-nav-btn { justify-content: center; }
    }

    @media print {
      body { background: #FFFFFF !important; color: #000000 !important; padding: 0 !important; }
      .becss-theme-toggle, .becss-search-wrap, .becss-breadcrumbs, .becss-subpage-action-bar, .becss-chapter-paging-bar { display: none !important; }
    }
    """

def render_master_hub_html(
    manifest_records: List[EBookEntityRecord],
    portal_title: str = "Publications & E-Book Portal",
    portal_subtitle: str = "Semantic Multi-Page Navigation Hub & Subpage Directory",
    theme: str = "dark",
    taxonomy_name: str = "transcripts",
    layout: str = "book",
) -> str:
    """
    Renders the Master Navigation Hub (index.html).
    Strictly complies with the Multi-Page Web Architecture & Subpage Routing Invariant:
      - Master index serves exclusively as a navigation directory
      - Displays telemetry counters, search filter, and 2-column card grid
      - Merging or concatenating full entity bodies inline on index is STRICTLY PROHIBITED.
    """
    total_records = len(manifest_records)
    total_words = sum(r.word_count for r in manifest_records)
    total_minutes = sum(r.reading_time_minutes for r in manifest_records)
    total_sections = sum(r.sections_count for r in manifest_records)
    today_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    cards_html: List[str] = []
    for idx, rec in enumerate(manifest_records, 1):
        safe_title = html_escape_module.escape(rec.title)
        safe_excerpt = html_escape_module.escape(rec.excerpt)
        subpage_url = html_escape_module.escape(rec.subpage_rel_path)

        search_tokens = html_escape_module.escape(f"{rec.title} {rec.slug} {rec.excerpt}".lower())

        if layout in ("book", "compact"):
            tax_label = html_escape_module.escape(rec.taxonomy.replace("_", " ").title())
            cards_html.append(f"""
        <a href="{subpage_url}" class="becss-chapter-row" data-search="{search_tokens}">
          <div class="becss-chapter-row-top">
            <span class="becss-chapter-num">{idx:02d}.</span>
            <span class="becss-chapter-link">{safe_title}</span>
          </div>
          <div class="becss-chapter-meta-row">
            <span>{tax_label}</span>
            <span class="becss-chapter-meta-sep">&middot;</span>
            <span>{rec.word_count:,} words</span>
            <span class="becss-chapter-meta-sep">&middot;</span>
            <span>~{rec.reading_time_minutes} min</span>
            <span class="becss-chapter-meta-sep">&middot;</span>
            <span>{rec.sections_count} sec</span>
          </div>
        </a>
        """)
            continue

        cards_html.append(f"""
        <article class="hub-nav-card" data-search="{search_tokens}">
          <div>
            <div class="hub-card-badge">Document #{idx:02d} · {html_escape_module.escape(rec.taxonomy.upper())}</div>
            <h2 class="hub-card-title"><a href="{subpage_url}">{safe_title}</a></h2>
            <div class="hub-card-meta">
              <span class="meta-chip">📖 {rec.word_count:,} words</span>
              <span class="meta-chip">⏱️ ~{rec.reading_time_minutes} min read</span>
              <span class="meta-chip">📑 {rec.sections_count} sections</span>
            </div>
            <p class="hub-card-excerpt">{safe_excerpt}</p>
          </div>
          <div style="margin-top: 14px;">
            <a href="{subpage_url}" class="becss-card-btn">Open Subpage &rarr;</a>
          </div>
        </article>
        """)

    theme_attr = "dark" if theme.lower() == "dark" else "light"

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="{theme_attr}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html_escape_module.escape(portal_title)}</title>
  <meta name="description" content="{html_escape_module.escape(portal_subtitle)}">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800;900&family=Source+Code+Pro:wght@400;600;700&display=swap" rel="stylesheet">
  <style>
{get_shared_becss_tokens()}
  </style>
</head>
<body>
  <div class="becss-portal-shell">
    <header class="becss-header-row">
      <div class="becss-brand-wrap">
        <span class="becss-cube-icon" aria-hidden="true"></span>
        <a href="index.html" class="becss-brand-title">{html_escape_module.escape(portal_title)}</a>
      </div>
      <button class="becss-theme-toggle" onclick="toggleTheme()" aria-label="Toggle dark/light theme">🌓 Theme</button>
    </header>

    <section class="becss-telemetry-banner" aria-label="Portal Metrics">
      <div class="telemetry-card">
        <div class="telemetry-label">Total Documents</div>
        <div class="telemetry-val">{total_records}</div>
      </div>
      <div class="telemetry-card">
        <div class="telemetry-label">Reading Time</div>
        <div class="telemetry-val">~{total_minutes} min</div>
      </div>
      <div class="telemetry-card">
        <div class="telemetry-label">Total Words</div>
        <div class="telemetry-val">{total_words:,}</div>
      </div>
      <div class="telemetry-card">
        <div class="telemetry-label">Semantic Sections</div>
        <div class="telemetry-val">{total_sections}</div>
      </div>
    </section>

    <section class="becss-search-wrap">
      <input type="text" id="searchInput" class="becss-search-input" placeholder="Instant filter documents by title, keyword, or slug..." onkeyup="filterHubCards()" aria-label="Filter documents">
    </section>

    <main class="{'becss-book-toc' if layout in ('book', 'compact') else 'hub-card-grid'}" id="hubGrid">
      {"".join(cards_html)}
    </main>

    <footer class="becss-portal-footer">
      <p>{AUTHOR_CREDIT}</p>
      <p>Compiled by lib_bejson_ebook · PolyForm Noncommercial 1.0.0 · {today_date}</p>
    </footer>
  </div>

  <script>
    function toggleTheme() {{
      const htmlEl = document.documentElement;
      const current = htmlEl.getAttribute('data-theme') || 'dark';
      const nextTheme = current === 'dark' ? 'light' : 'dark';
      htmlEl.setAttribute('data-theme', nextTheme);
      localStorage.setItem('bejson_ebook_theme', nextTheme);
    }}

    function filterHubCards() {{
      const query = document.getElementById('searchInput').value.toLowerCase().trim();
      const cards = document.querySelectorAll('.hub-nav-card, .becss-chapter-row');
      cards.forEach(card => {{
        const searchData = card.getAttribute('data-search') || '';
        card.style.display = searchData.includes(query) ? '' : 'none';
      }});
    }}

    (function() {{
      const saved = localStorage.getItem('bejson_ebook_theme');
      if (saved) {{
        document.documentElement.setAttribute('data-theme', saved);
      }}
    }})();
  </script>
</body>
</html>
"""


def render_subpage_html(
    parsed_doc: Dict[str, Any],
    slug: str,
    current_index: int,
    total_count: int,
    taxonomy: str = "transcripts",
    prev_record: Optional[EBookEntityRecord] = None,
    next_record: Optional[EBookEntityRecord] = None,
    relative_hub_path: str = "../../index.html",
    relative_taxonomy_path: str = "../index.html",
    theme: str = "dark",
    raw_markdown: Optional[str] = None,
) -> str:
    """
    Renders an individual modular subpage (<domain>/<taxonomy>/pages/<slug>/index.html).
    Complies with the Subpage Invariant:
      - Backward breadcrumb rail to Hub & Taxonomy
      - Prev / Next chapter chaining
      - Full semantic document content with zero truncation
      - Table of Contents with dotted leader lines
    """
    title = html_escape_module.escape(parsed_doc.get("title", "Untitled Document"))
    word_count = parsed_doc.get("word_count", 0)
    reading_time = parsed_doc.get("reading_time_minutes", 1)
    sections = parsed_doc.get("sections", [])
    speakers = parsed_doc.get("speakers", [])
    today_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # If raw_markdown is provided, render via CMS MD_To_HTML v3.1.0 engine
    toc_items: List[str] = []
    if raw_markdown is not None:
        cms_headings = extract_toc_headings(raw_markdown)
        for h_idx, (h_lvl, h_title, h_slug) in enumerate(cms_headings, 1):
            indent = ' style="padding-left: 14px;"' if h_lvl == 3 else ""
            toc_items.append(
                f'<li class="becss-toc-item"{indent}>'
                f'<a href="#{html_escape_module.escape(h_slug)}" class="becss-toc-link">{html_escape_module.escape(h_title)}</a>'
                f'<span class="becss-toc-leader"></span>'
                f'<span class="becss-toc-page">&sect; {h_idx}</span></li>'
            )
        cms_body_html = convert_markdown_to_cms_html(raw_markdown)
        main_content_html = f'<article class="bejson-cms-article">\n{cms_body_html}\n</article>'
    else:
        for idx, sec in enumerate(sections, 1):
            sec_title = html_escape_module.escape(sec.get("title", f"Section {idx}"))
            anchor = html_escape_module.escape(sec.get("anchor", f"sec-{idx}"))
            start_ts = html_escape_module.escape(sec.get("start_time", ""))
            ts_label = start_ts if start_ts else f"&sect; {idx}"
            toc_items.append(
                f'<li class="becss-toc-item">'
                f'<a href="#{anchor}" class="becss-toc-link">{sec_title}</a>'
                f'<span class="becss-toc-leader"></span>'
                f'<span class="becss-toc-page">{ts_label}</span></li>'
            )

        sections_html: List[str] = []
        for idx, sec in enumerate(sections, 1):
            sec_title = html_escape_module.escape(sec.get("title", f"Section {idx}"))
            anchor = html_escape_module.escape(sec.get("anchor", f"sec-{idx}"))
            start_ts = sec.get("start_time", "")
            ts_html = f'<div class="section-timestamp">Starts at {html_escape_module.escape(start_ts)}</div>' if start_ts else ""
            blocks_html: List[str] = []
            for blk in sec.get("blocks", []):
                btype = blk.get("type", "paragraph")
                if btype == "paragraph":
                    blocks_html.append(f'<p class="becss-paragraph">{format_inline_markdown(blk.get("text", ""))}</p>')
                elif btype == "blockquote":
                    blocks_html.append(f'<blockquote class="becss-blockquote">{format_inline_markdown(blk.get("text", ""))}</blockquote>')
                elif btype == "code":
                    blocks_html.append(f'<pre class="becss-code-block"><code>{html_escape_module.escape(blk.get("content", ""))}</code></pre>')
                elif btype == "list_item":
                    blocks_html.append(f'<li class="becss-list-item">{format_inline_markdown(blk.get("text", ""))}</li>')
                elif btype == "heading3":
                    blocks_html.append(f'<h3 style="margin: 20px 0 10px 0; font-family: var(--font-heading); font-size: 1.35rem; font-weight: 900; color: var(--primary-color);">{html_escape_module.escape(blk.get("title", ""))}</h3>')
                elif btype == "dialogue_turn":
                    spk = html_escape_module.escape(blk.get("speaker", "Speaker"))
                    ts = html_escape_module.escape(blk.get("timestamp", ""))
                    txt = format_inline_markdown(blk.get("text", ""))
                    blocks_html.append(
                        f'<article class="becss-turn-card">'
                        f'<div class="turn-header"><span class="turn-speaker-badge">{spk}</span><span class="turn-timestamp">{ts}</span></div>'
                        f'<div class="turn-body">{txt}</div></article>'
                    )
            sections_html.append(
                f'<article class="becss-section-article" id="{anchor}">'
                f'<header class="section-header"><div class="section-eyebrow">Section {idx:02d}</div>'
                f'<h2 class="section-title">{sec_title}</h2>{ts_html}</header>'
                f'<div class="section-body">{"".join(blocks_html)}</div></article>'
            )
        main_content_html = "".join(sections_html)

    # Navigation buttons
    prev_btn_html = (
        f'<a href="../{prev_record.slug}/index.html" class="becss-nav-btn">&larr; {html_escape_module.escape(prev_record.title)}</a>'
        if prev_record else '<span class="becss-nav-btn disabled">&larr; First Document</span>'
    )
    next_btn_html = (
        f'<a href="../{next_record.slug}/index.html" class="becss-nav-btn">{html_escape_module.escape(next_record.title)} &rarr;</a>'
        if next_record else '<span class="becss-nav-btn disabled">Last Document &rarr;</span>'
    )

    speaker_chips = "".join(
        f'<span class="meta-chip chip-speaker">🎙️ {html_escape_module.escape(s)}</span>'
        for s in speakers
    )

    theme_attr = "dark" if theme.lower() == "dark" else "light"

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="{theme_attr}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title} · E-Book</title>
  <meta name="description" content="Dedicated e-book subpage: {title}">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800;900&family=Source+Code+Pro:wght@400;600;700&display=swap" rel="stylesheet">
  <style>
{get_shared_becss_tokens()}
  </style>
</head>
<body>
  <div class="becss-portal-shell">
    <nav class="becss-breadcrumbs" aria-label="Breadcrumb Trail">
      <a href="{relative_hub_path}" class="becss-crumb-link">E-Book Hub</a>
      <span class="becss-crumb-sep">/</span>
      <a href="{relative_taxonomy_path}" class="becss-crumb-link">{html_escape_module.escape(taxonomy.title())}</a>
      <span class="becss-crumb-sep">/</span>
      <span class="becss-crumb-active">{title}</span>
    </nav>

    <div class="becss-subpage-action-bar">
      <a href="{relative_hub_path}" class="becss-nav-btn">&larr; Back to Hub</a>
      <span class="becss-tracker-pill">Document {current_index} of {total_count}</span>
      <button class="becss-theme-toggle" onclick="toggleTheme()" aria-label="Toggle dark/light theme">🌓 Theme</button>
    </div>

    <div class="becss-chapter-paging-bar">
      {prev_btn_html}
      {next_btn_html}
    </div>

    <header class="becss-cover-card">
      <div class="becss-badge-eyebrow">lib_bejson_ebook · Subpage Edition</div>
      <h1 class="becss-cover-title">{title}</h1>
      <p class="becss-cover-sub">Structured Semantic Publication Record</p>
      <div class="becss-chapter-meta-row" style="padding-left: 0; margin-top: 8px;">
        <span>Chapter {current_index:02d} of {total_count:02d}</span>
        <span class="becss-chapter-meta-sep">&middot;</span>
        <span>{word_count:,} words</span>
        <span class="becss-chapter-meta-sep">&middot;</span>
        <span>~{reading_time} min</span>
        <span class="becss-chapter-meta-sep">&middot;</span>
        <span>{len(sections)} sections</span>
        <span class="becss-chapter-meta-sep">&middot;</span>
        <span>{today_date}</span>
        {speaker_chips}
      </div>
    </header>

    <section class="becss-toc-card">
      <h2 class="becss-toc-title">Table of Contents</h2>
      <ul class="becss-toc-list">
        {"".join(toc_items)}
      </ul>
    </section>

    <main>
      {main_content_html}
    </main>

    <div class="becss-chapter-paging-bar">
      {prev_btn_html}
      <a href="{relative_hub_path}" class="becss-nav-btn">Hub</a>
      {next_btn_html}
    </div>

    <footer class="becss-portal-footer">
      <p>{AUTHOR_CREDIT}</p>
      <p>Compiled by lib_bejson_ebook · PolyForm Noncommercial 1.0.0 · {today_date}</p>
    </footer>
  </div>

  <script>
    function toggleTheme() {{
      const htmlEl = document.documentElement;
      const current = htmlEl.getAttribute('data-theme') || 'dark';
      const nextTheme = current === 'dark' ? 'light' : 'dark';
      htmlEl.setAttribute('data-theme', nextTheme);
      localStorage.setItem('bejson_ebook_theme', nextTheme);
    }}

    (function() {{
      const saved = localStorage.getItem('bejson_ebook_theme');
      if (saved) {{
        document.documentElement.setAttribute('data-theme', saved);
      }}
    }})();
  </script>
</body>
</html>
"""

#!/usr/bin/env python3
"""
Library:         lib_bejson_EBook_md2html.py
Family:          EBook
Module Purpose:  CMS-Parity Markdown-to-HTML5 Converter Engine (adapted from MD_To_HTML v3.1.0)
Architecture:    Semantic <article class="bejson-cms-article"> Fragment & Heading Extractor
Version:         2.1.0
Release_Version: 320
Date:            2026-12-08
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   5a70a1c2-3d6f-4b0a-b79e-4f1a2b3c4d68
License:         PolyForm-Noncommercial-1.0.0
"""

from __future__ import annotations

import re
from typing import List, Tuple

_DEVSITE_ATTR_RE = re.compile(r"\s*\{[%#][^}]*\}\s*$")


def escape_html(text: str) -> str:
    """Escape characters that are special in HTML content."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def slugify_heading(text: str) -> str:
    """Generate clean URL anchor slugs from heading text."""
    cleaned = _DEVSITE_ATTR_RE.sub("", text).strip()
    slug = re.sub(r"[^\w\s-]", "", cleaned).strip().lower()
    return re.sub(r"[-\s]+", "-", slug) or "section"


def _inline_spans(text: str) -> str:
    """Handle images, links, bold/italic, and strikethrough."""
    text = re.sub(
        r"!\[([^\]]*)\]\(([^)]+)\)",
        lambda m: f'<img src="{m.group(2)}" alt="{escape_html(m.group(1))}" loading="lazy">',
        text,
    )
    text = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)",
        lambda m: f'<a href="{m.group(2)}">{escape_html(m.group(1))}</a>',
        text,
    )
    text = re.sub(r"\*\*\*(.+?)\*\*\*", r"<strong><em>\1</em></strong>", text)
    text = re.sub(r"___(.+?)___", r"<strong><em>\1</em></strong>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"__(.+?)__", r"<strong>\1</strong>", text)
    text = re.sub(r"\*(.+?)\*", r"<em>\1</em>", text)
    text = re.sub(r"(?<!\w)_([^_\s][^_]*)_(?!\w)", r"<em>\1</em>", text)
    text = re.sub(r"~~(.+?)~~", r"<del>\1</del>", text)
    return text


def render_inline_md(text: str) -> str:
    """Convert inline Markdown elements while preserving raw code literals."""
    parts: List[str] = []
    last = 0
    for m in re.finditer(r"`([^`]+)`", text):
        parts.append(_inline_spans(text[last:m.start()]))
        parts.append(f"<code>{escape_html(m.group(1))}</code>")
        last = m.end()
    parts.append(_inline_spans(text[last:]))
    return "".join(parts)


def _is_table_separator(line: str) -> bool:
    return bool(re.match(r"^\|?[\s\-:|]+[\|\-:]+[\s\-:|]*\|?$", line.strip()))


def _is_table_row(line: str) -> bool:
    return "|" in line


def _parse_table(lines: List[str]) -> str:
    """Convert Markdown table lines into responsive HTML wrapped in .table-container."""
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in lines]
    if len(rows) < 2:
        return "<p>" + render_inline_md(" ".join(lines)) + "</p>"

    out = ['<div class="table-container">', "<table>", "<thead>", "<tr>"]
    for cell in rows[0]:
        out.append(f"  <th>{render_inline_md(cell)}</th>")
    out += ["</tr>", "</thead>", "<tbody>"]
    for row in rows[2:]:
        out.append("<tr>")
        for cell in row:
            out.append(f"  <td>{render_inline_md(cell)}</td>")
        out.append("</tr>")
    out += ["</tbody>", "</table>", "</div>"]
    return "\n".join(out)


def sanitize_html(html_str: str) -> str:
    """Strip MS Word/Office XML tags and inline mso-* styles."""
    html_str = re.sub(r"</?o:p[^>]*>", "", html_str, flags=re.IGNORECASE)
    html_str = re.sub(r'style="[^"]*mso-[^"]*"', "", html_str, flags=re.IGNORECASE)
    return html_str


def convert_markdown_to_cms_html(md_text: str) -> str:
    """
    Convert full Markdown document to semantic HTML5 matching BEJSON CMS MD_To_HTML v3.1.0:
    - Fenced code blocks (``` / ~~~) with class="language-{lang}"
    - Tables wrapped in <div class="table-container">
    - ATX headings with id slugs (stripping DevSite {% id=... %} noise)
    - GitHub callouts (> [!NOTE|TIP|IMPORTANT|WARNING|CAUTION])
    - Task lists (- [ ] / - [x]), ordered/unordered lists, nested blockquotes, <hr>
    """
    lines = md_text.splitlines()
    output: List[str] = []
    para_buf: List[str] = []
    i = 0

    def flush_paragraph() -> None:
        if para_buf:
            output.append(f"<p>{render_inline_md(' '.join(para_buf))}</p>")
            para_buf.clear()

    while i < len(lines):
        line = lines[i]

        # Fenced code block
        fence_match = re.match(r"^\s*(`{3,}|~{3,})\s*([^\s`~]*)", line)
        if fence_match:
            flush_paragraph()
            fence_char = fence_match.group(1)
            lang = fence_match.group(2).strip().lower()
            lang_attr = f' class="language-{escape_html(lang)}"' if lang else ""
            code_lines: List[str] = []
            i += 1
            while i < len(lines):
                if re.match(rf"^\s*{re.escape(fence_char[:3])}+\s*$", lines[i]):
                    break
                code_lines.append(escape_html(lines[i]))
                i += 1
            joined_code = "\n".join(code_lines)
            output.append(f"<pre><code{lang_attr}>{joined_code}</code></pre>")
            i += 1
            continue

        # Horizontal rule
        if re.match(r"^(\*{3,}|-{3,}|_{3,})\s*$", line.strip()):
            flush_paragraph()
            output.append("<hr>")
            i += 1
            continue

        # ATX Headings
        heading_match = re.match(r"^(#{1,6})\s+(.*)", line)
        if heading_match:
            flush_paragraph()
            level = len(heading_match.group(1))
            heading_raw = _DEVSITE_ATTR_RE.sub("", heading_match.group(2).strip()).strip()
            slug = slugify_heading(heading_raw)
            output.append(f'<h{level} id="{slug}">{render_inline_md(heading_raw)}</h{level}>')
            i += 1
            continue

        # GitHub-style Callouts / Alerts
        callout_match = re.match(
            r"^>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*(.*)",
            line,
            flags=re.IGNORECASE,
        )
        if callout_match:
            flush_paragraph()
            kind = callout_match.group(1).lower()
            extra = callout_match.group(2).strip()
            bq_lines: List[str] = [extra] if extra else []
            i += 1
            while i < len(lines) and lines[i].startswith(">"):
                clean_line = lines[i].lstrip("> ").rstrip()
                if clean_line:
                    bq_lines.append(clean_line)
                i += 1
            inner = render_inline_md(" ".join(bq_lines)) if bq_lines else ""
            output.append(
                f'<blockquote class="callout callout-{kind}"><p><strong>{kind.title()}:</strong> {inner}</p></blockquote>'
            )
            continue

        # Standard Blockquote
        if line.startswith(">"):
            flush_paragraph()
            bq_lines = []
            while i < len(lines) and lines[i].startswith(">"):
                bq_lines.append(lines[i].lstrip("> ").rstrip())
                i += 1
            inner = convert_markdown_to_cms_html("\n".join(bq_lines))
            output.append(f"<blockquote>\n{inner}\n</blockquote>")
            continue

        # Task list
        if re.match(r"^\s*[\*\-\+]\s+\[([ xX])\]\s+(.*)", line):
            flush_paragraph()
            output.append('<ul class="task-list">')
            while i < len(lines):
                tm = re.match(r"^\s*[\*\-\+]\s+\[([ xX])\]\s+(.*)", lines[i])
                if not tm:
                    break
                checked = ' checked="checked"' if tm.group(1).lower() == "x" else ""
                output.append(
                    f'<li class="task-item"><input type="checkbox" disabled{checked}> <span>{render_inline_md(tm.group(2).strip())}</span></li>'
                )
                i += 1
            output.append("</ul>")
            continue

        # Unordered list
        if re.match(r"^\s*[\*\-\+]\s+(.*)", line):
            flush_paragraph()
            output.append("<ul>")
            while i < len(lines) and re.match(r"^\s*[\*\-\+]\s+(.*)", lines[i]):
                if re.match(r"^\s*[\*\-\+]\s+\[([ xX])\]\s+", lines[i]):
                    break
                m = re.match(r"^\s*[\*\-\+]\s+(.*)", lines[i])
                if m:
                    output.append(f"<li>{render_inline_md(m.group(1).strip())}</li>")
                i += 1
            output.append("</ul>")
            continue

        # Ordered list
        if re.match(r"^\s*\d+\.\s+(.*)", line):
            flush_paragraph()
            output.append("<ol>")
            while i < len(lines) and re.match(r"^\s*\d+\.\s+(.*)", lines[i]):
                m = re.match(r"^\s*\d+\.\s+(.*)", lines[i])
                if m:
                    output.append(f"<li>{render_inline_md(m.group(1).strip())}</li>")
                i += 1
            output.append("</ol>")
            continue

        # Table
        if _is_table_row(line) and i + 1 < len(lines) and _is_table_separator(lines[i + 1]):
            flush_paragraph()
            table_lines: List[str] = []
            while i < len(lines) and _is_table_row(lines[i]):
                table_lines.append(lines[i])
                i += 1
            output.append(_parse_table(table_lines))
            continue

        if line.strip() == "":
            flush_paragraph()
            i += 1
            continue

        para_buf.append(line.strip())
        i += 1

    flush_paragraph()
    return sanitize_html("\n".join(output))


def extract_toc_headings(md_text: str) -> List[Tuple[int, str, str]]:
    """Extract (level, title, slug) for H2/H3 headings outside fenced code blocks."""
    headings: List[Tuple[int, str, str]] = []
    in_fence = False
    for line in md_text.splitlines():
        if re.match(r"^\s*(`{3,}|~{3,})", line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r"^(#{2,3})\s+(.*)", line)
        if m:
            lvl = len(m.group(1))
            title = _DEVSITE_ATTR_RE.sub("", m.group(2).strip()).strip()
            if title:
                headings.append((lvl, title, slugify_heading(title)))
    return headings

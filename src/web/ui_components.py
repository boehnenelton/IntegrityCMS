# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Web UI Component Helpers: Reusable Admin HTML Form, Card & Action Primitives.
Centralizes repeated Admin form/select/card/action markup (TDM-06).
Zero inline style attributes permitted.
"""

from __future__ import annotations

import html
from typing import Any, List, Optional, Sequence, Tuple
from urllib.parse import urlencode

from flask import redirect, request

from src.infra.inf_web_shell import csrf_input


def wants_html_response() -> bool:
    """Return True when the active request prefers an HTML response over JSON."""
    accept_hdr = request.headers.get("Accept", "").lower()
    return "text/html" in accept_hdr and not request.is_json


def redirect_with_flash(target_url: str, message_text: str, flash_level: str = "info") -> Any:
    """Redirect to target_url with URL-encoded flash query parameters."""
    query_string = urlencode({"msg": message_text, "level": flash_level})
    sep = "&" if "?" in target_url else "?"
    return redirect(f"{target_url}{sep}{query_string}")


def render_select_options(
    option_pairs: Sequence[Tuple[str, str]],
    selected_value: Optional[str] = None,
) -> str:
    """Render escaped <option> elements from (value, label) pairs."""
    rendered_parts: List[str] = []
    for option_value, option_label in option_pairs:
        selected_attr = " selected" if selected_value and option_value == selected_value else ""
        rendered_parts.append(
            f'<option value="{html.escape(option_value)}"{selected_attr}>{html.escape(option_label)}</option>'
        )
    return "".join(rendered_parts)


def render_inline_post_button(
    action_url: str,
    button_label: str,
    button_class: str = "btn",
) -> str:
    """Render a CSRF-protected inline POST action button with zero inline styles."""
    return (
        f"<form method='post' action='{html.escape(action_url, quote=True)}' class='icms-inline-form'>"
        f"{csrf_input()}"
        f"<button class='{html.escape(button_class, quote=True)}' type='submit'>{html.escape(button_label)}</button>"
        "</form>"
    )


def paginate_items(items: Sequence[Any], page: int = 1, per_page: int = 50) -> tuple[list[Any], int, int, int]:
    """Slice a sequence into a 1-indexed page; returns (page_items, safe_page, total_pages, total_items)."""
    total_items = len(items)
    safe_per_page = max(1, min(200, int(per_page or 50)))
    total_pages = max(1, (total_items + safe_per_page - 1) // safe_per_page)
    safe_page = max(1, min(total_pages, int(page or 1)))
    start = (safe_page - 1) * safe_per_page
    return list(items[start : start + safe_per_page]), safe_page, total_pages, total_items


def render_pagination_bar(base_url: str, page: int, total_pages: int, total_items: int) -> str:
    """Render a compact BECSS pagination bar when total_pages > 1."""
    if total_pages <= 1:
        return ""
    sep = "&" if "?" in base_url else "?"
    prev_html = (
        f'<a class="btn" href="{html.escape(base_url, quote=True)}{sep}page={page - 1}">&larr; Prev</a>'
        if page > 1
        else '<span class="btn icms-cursor-default">Prev</span>'
    )
    next_html = (
        f'<a class="btn" href="{html.escape(base_url, quote=True)}{sep}page={page + 1}">Next &rarr;</a>'
        if page < total_pages
        else '<span class="btn icms-cursor-default">Next</span>'
    )
    return (
        '<div class="icms-row icms-mt-12">'
        f"{prev_html}"
        f'<span class="badge">Page {page} / {total_pages} ({total_items} total)</span>'
        f"{next_html}"
        "</div>"
    )

"""
Tier 5 Web UI Component Helpers: Reusable Admin HTML Form, Card & Action Primitives.
Centralizes repeated Admin form/select/card/action markup (TDM-06).
Zero inline style attributes permitted.
"""

from __future__ import annotations

import html
from typing import List, Optional, Sequence, Tuple
from urllib.parse import urlencode

from flask import redirect, request

from src.infra.inf_web_shell import csrf_input


def wants_html_response() -> bool:
    """Return True when the active request prefers an HTML response over JSON."""
    accept_hdr = request.headers.get("Accept", "").lower()
    return "text/html" in accept_hdr and not request.is_json


def redirect_with_flash(target_url: str, message_text: str, flash_level: str = "info"):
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


def render_card(heading_text: str, body_html: str) -> str:
    """Wrap body HTML in a standard Admin card container."""
    heading_html = f"<h2>{html.escape(heading_text)}</h2>" if heading_text else ""
    return f'<div class="card">{heading_html}{body_html}</div>'

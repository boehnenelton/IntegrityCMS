# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Web UI Component Helpers: Reusable Admin HTML Form, Card & Action Primitives.
Centralizes repeated Admin form/select/card/action markup (TDM-06).
Zero inline style attributes permitted.
"""

from __future__ import annotations

import html
from typing import Any, Dict, List, Optional, Sequence, Tuple
from flask import redirect, request

from src.infra.inf_paths import CMSPaths
from src.web.web_admin_shell_renderer import csrf_input, set_session_flash
from src.services.svc_file_picker import resolve_picker_token, resolve_picker_tokens


def wants_html_response() -> bool:
    """Return True when the active request prefers an HTML response over JSON."""
    accept_hdr = request.headers.get("Accept", "").lower()
    return "text/html" in accept_hdr and not request.is_json


def safe_local_redirect_target(target_url: str) -> str:
    """Ensure redirect targets stay strictly local (single leading '/', no '//', '/\\', or schemes)."""
    raw = str(target_url or "").strip()
    if not raw or any(ord(char) < 32 or ord(char) == 127 for char in raw):
        return "/"
    if not raw.startswith("/") or raw.startswith(("//", "/\\")) or "\\" in raw:
        return "/"
    return raw


def redirect_with_flash(target_url: str, message_text: str, flash_level: str = "info") -> Any:
    """Store flash banner in Flask session and redirect cleanly to a verified local target_url."""
    safe_target = safe_local_redirect_target(target_url)
    set_session_flash(message_text, flash_level)
    return redirect(safe_target)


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


def paginate_items(items: Sequence[Any], page: int = 1, per_page: int = 50) -> Tuple[List[Any], int, int, int]:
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


def render_server_file_picker(
    field_name: str,
    *,
    label: str = "",
    accept: str = "",
    multiple: bool = False,
    required: bool = False,
    button_label: str = "Browse Server Files",
) -> str:
    """Render an inline Flask-backed file selector with zero native OS <input type='file'>."""
    esc_field = html.escape(field_name, quote=True)
    esc_accept = html.escape(accept, quote=True)
    esc_btn = html.escape(button_label)
    multi_flag = "1" if multiple else "0"
    req_flag = "1" if required else "0"
    label_html = f"<label>{html.escape(label)}</label>" if label else ""
    return (
        f"{label_html}"
        f'<div class="icms-file-picker" data-file-picker="1" data-field-name="{esc_field}" '
        f'data-accept="{esc_accept}" data-multiple="{multi_flag}" data-required="{req_flag}">'
        f'<input type="hidden" name="{esc_field}_picked" value="" data-picker-input>'
        '<div class="icms-row--sm icms-row--center">'
        f'<button type="button" class="btn" data-picker-open>{esc_btn}</button>'
        '<button type="button" class="btn icms-picker-clear" data-picker-clear hidden>Clear</button>'
        '<span class="icms-picker-summary muted" data-picker-summary>No file selected</span>'
        "</div></div>"
    )


def extract_single_upload(
    paths: CMSPaths,
    field_name: str,
    *,
    allowed_exts: Optional[Sequence[str]] = None,
    max_bytes: int = 50 * 1024 * 1024,
) -> Optional[Tuple[str, bytes]]:
    """Extract one file from server-side picker token (`<field>_picked`) or multipart `request.files`."""
    picked_token = (request.form.get(f"{field_name}_picked") or "").strip()
    if picked_token:
        return resolve_picker_token(paths, picked_token, allowed_exts=allowed_exts, max_bytes=max_bytes)
    uploaded = request.files.get(field_name)
    if not uploaded or not uploaded.filename:
        return None
    raw_bytes = uploaded.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise ValueError(f"Uploaded file '{uploaded.filename}' exceeds maximum allowed size.")
    return uploaded.filename, raw_bytes


def extract_multi_uploads(
    paths: CMSPaths,
    field_name: str,
    *,
    allowed_exts: Optional[Sequence[str]] = None,
    max_bytes_per_file: int = 10 * 1024 * 1024,
    max_total_bytes: int = 25 * 1024 * 1024,
    max_files: int = 50,
) -> List[Tuple[str, bytes]]:
    """Extract multiple files from server-side picker tokens (`<field>_picked`) or multipart `request.files`."""
    picked_raw = (request.form.get(f"{field_name}_picked") or "").strip()
    if picked_raw:
        return resolve_picker_tokens(
            paths,
            picked_raw,
            allowed_exts=allowed_exts,
            max_bytes_per_file=max_bytes_per_file,
            max_total_bytes=max_total_bytes,
            max_files=max_files,
        )
    uploads = [item for item in request.files.getlist(field_name) if item and item.filename]
    if not uploads:
        return []
    if len(uploads) > max_files:
        raise ValueError(f"Maximum {max_files} files per batch.")
    file_pairs: List[Tuple[str, bytes]] = []
    running_bytes = 0
    for item in uploads:
        chunk = item.read(max_bytes_per_file + 1)
        if len(chunk) > max_bytes_per_file:
            raise ValueError(f"Uploaded file '{item.filename}' exceeds maximum per-file size.")
        running_bytes += len(chunk)
        if running_bytes > max_total_bytes:
            raise ValueError("Batch upload exceeds cumulative size limit.")
        file_pairs.append((item.filename or "", chunk))
    return file_pairs


def render_visibility_options(
    visibilities: Tuple[str, ...] | List[str],
    labels: Dict[str, str],
    selected: str = "public",
) -> str:
    """Render shared visibility <option> tags for gallery and video blueprints."""
    return "".join(
        f'<option value="{vis}"{" selected" if vis == selected else ""}>'
        f"{html.escape(labels[vis])}</option>"
        for vis in visibilities
    )

def render_section_subnav(
    tabs: List[Tuple[str, str, str]],
    active_key: str,
    aria_label: str = "Section Sub-Navigation",
    disabled_keys: Optional[Sequence[str]] = None,
) -> str:
    """Render a consistent top sub-tab switcher bar (.icms-subnav)."""
    disabled_set = set(disabled_keys or ())
    items: List[str] = []
    for tab_key, href, label in tabs:
        is_active = tab_key == active_key
        if tab_key in disabled_set and not is_active:
            items.append(
                f'<span class="icms-subnav__tab is-disabled" aria-disabled="true">'
                f"{html.escape(label)}</span>"
            )
            continue
        cls = "icms-subnav__tab is-active" if is_active else "icms-subnav__tab"
        aria_curr = ' aria-current="page"' if is_active else ""
        items.append(
            f'<a class="{cls}" href="{html.escape(href, quote=True)}"{aria_curr}>'
            f"{html.escape(label)}</a>"
        )
    return f'<nav class="icms-subnav" aria-label="{html.escape(aria_label, quote=True)}">{"".join(items)}</nav>'
def render_system_subnav(active_key: str) -> str:
    """Render top sub-tab switcher for Site Settings, Snapshots, Reset, and Blueprints."""
    return render_section_subnav(
        [
            ("config", "/system", "Site Config"),
            ("favicon", "/system?tab=favicon", "Site Favicon"),
            ("snapshots", "/system?tab=snapshots", "Slot Snapshots"),
            ("reset", "/system?tab=reset", "Factory Reset"),
            ("blueprints", "/blueprints", "Blueprints (MTV)"),
            ("custom_blueprint", "/blueprints/custom/new", "Custom Blueprint"),
        ],
        active_key,
        aria_label="Settings Sections",
    )

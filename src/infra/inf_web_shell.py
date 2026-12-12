"""
Tier 2 Infrastructure (Web Shell): IntegrityCMS Master Admin HTML Shell, Auth & Hardened CSRF Guard.
This is the ONLY module below Tier 5 permitted to import Flask.
- Uses hmac.compare_digest() for token comparison (no query-string token acceptance)
- Enforces same-origin Origin/Referer validation plus per-session synchronizer CSRF token
- Sets strict security headers including Content-Security-Policy
"""

from __future__ import annotations

import hmac
import html
import secrets
from typing import Any, Dict, Tuple
from urllib.parse import urlparse

from src.infra.inf_paths import CMSPaths
from src.infra.inf_secrets import SecretVaultResolver

_NAV_GROUPS: Tuple[Tuple[str, Tuple[Tuple[str, str], ...]], ...] = (
    (
        "Site Manager",
        (("/sites", "Site Manager"),),
    ),
    (
        "Core",
        (
            ("/", "Dashboard"),
            ("/blueprints", "Blueprints (MTV)"),
        ),
    ),
    (
        "Archetypes",
        (
            ("/editorial", "Editorial"),
            ("/docs-admin", "Documentation"),
            ("/projects", "Projects & GitHub"),
            ("/videos", "Video Hub"),
            ("/apps-admin", "Standalone Apps"),
        ),
    ),
    (
        "Assets & Site",
        (
            ("/media", "Media Library"),
            ("/nav", "Navigation & Ads"),
            ("/system", "System & Reset"),
        ),
    ),
    (
        "Build",
        (
            ("/build-config", "Build Configuration"),
            ("/publish", "Publish & Deploy"),
        ),
    ),
)

_DEFAULT_SLOT_OPTIONS: Tuple[Dict[str, str], ...] = tuple(
    {"slot_key": f"internal{idx}", "slot_label": f"Internal {idx}"} for idx in range(1, 6)
)

_LOGO_SVG = (
    '<svg class="brand-mark" width="26" height="26" viewBox="0 0 28 28" fill="none" '
    'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
    '<polygon points="14,2 25,8 14,14 3,8" fill="#DE2626"/>'
    '<polygon points="3,8 14,14 14,26 3,20" fill="#18181B" stroke="#FFFFFF" stroke-width="1.2"/>'
    '<polygon points="25,8 14,14 14,26 25,20" fill="#0A0A0C" stroke="#FFFFFF" stroke-width="1.2"/>'
    '<polygon points="14,5.5 20.5,9 14,12.5 7.5,9" fill="#FFFFFF"/>'
    "</svg>"
)


def get_csrf_token() -> str:
    """Return or mint a per-session CSRF token when inside a Flask request context."""
    try:
        from flask import session

        tok = session.get("_cms_csrf_token")
        if not tok:
            tok = secrets.token_hex(32)
            session["_cms_csrf_token"] = tok
        return str(tok)
    except (ImportError, RuntimeError):
        return ""


def _current_request_path() -> str:
    """Return active Flask request path or '/' when invoked outside a request context."""
    try:
        from flask import request

        return str(request.path or "/")
    except (ImportError, RuntimeError):
        return "/"


def _current_site_context() -> Dict[str, Any]:
    """Return active site slot & mode options from Flask app context or standalone defaults."""
    try:
        from flask import current_app

        registry = current_app.config.get("SITE_REGISTRY")
        active_paths = current_app.config.get("CMS_PATHS")
        if registry is not None:
            return registry.get_shell_context(active_paths)
    except (ImportError, RuntimeError):
        pass
    return {
        "active_site_key": "internal1",
        "build_mode": "internal",
        "external_build_root": "",
        "mode_slots": list(_DEFAULT_SLOT_OPTIONS),
    }


def csrf_input() -> str:
    """Return a hidden HTML input carrying the active session CSRF token."""
    return f'<input type="hidden" name="_csrf_token" value="{html.escape(get_csrf_token(), quote=True)}">'


def _resolve_admin_token(resolver: SecretVaultResolver) -> str:
    """Resolve IntegrityCMS admin token with legacy BEJSON_CMS fallback."""
    return (
        resolver.resolve_pointer("ENV:INTEGRITY_CMS_ADMIN_TOKEN")
        or resolver.resolve_pointer("ENV:BEJSON_CMS_ADMIN_TOKEN")
        or ""
    )


def _verify_admin_token_header(request_obj: Any, expected_token: str) -> bool:
    """Validate optional admin token header using constant-time comparison."""
    if not expected_token:
        return False
    supplied = (
        request_obj.headers.get("X-Admin-Token")
        or request_obj.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        or ""
    )
    return bool(supplied and hmac.compare_digest(supplied, expected_token))


def _matches_request_origin(request_obj: Any, header_val: str) -> bool:
    parsed = urlparse(header_val)
    return parsed.netloc == request_obj.host and parsed.scheme == request_obj.scheme


def _verify_csrf_request(request_obj: Any, session_obj: Any, token_authenticated: bool) -> bool:
    """Enforce same-origin Origin/Referer and synchronizer CSRF token on mutating HTTP methods."""
    origin = request_obj.headers.get("Origin")
    referer = request_obj.headers.get("Referer")
    if origin and not _matches_request_origin(request_obj, origin):
        return False
    if not origin and referer and not _matches_request_origin(request_obj, referer):
        return False
    if token_authenticated:
        return True
    session_tok = session_obj.get("_cms_csrf_token", "")
    provided_tok = request_obj.headers.get("X-CSRF-Token") or request_obj.form.get("_csrf_token") or ""
    return bool(session_tok and provided_tok and hmac.compare_digest(provided_tok, session_tok))


def register_auth_guard(app: Any, paths: CMSPaths) -> None:
    """Register unified auth token check, hardened CSRF guard, and security headers."""
    from flask import abort, request, session

    resolver = SecretVaultResolver()

    @app.before_request
    def _cms_security_guard():
        expected_token = _resolve_admin_token(resolver)
        token_authenticated = False
        if expected_token:
            if not _verify_admin_token_header(request, expected_token):
                abort(401)
            token_authenticated = True

        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if not _verify_csrf_request(request, session, token_authenticated):
                abort(403)

    @app.after_request
    def _cms_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'",
        )
        if not request.path.startswith("/admin-assets/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def _build_site_switcher_html(site_ctx: Dict[str, Any], active_path: str, csrf_token: str) -> str:
    """Render compact active-site combo-box switcher at the top of the sidebar."""
    active_key = str(site_ctx.get("active_site_key", "internal1"))
    slots = site_ctx.get("mode_slots") or _DEFAULT_SLOT_OPTIONS
    options = []
    for slot in slots:
        key = str(slot.get("slot_key", ""))
        label = str(slot.get("slot_label", key))
        sel = " selected" if key == active_key else ""
        options.append(f'<option value="{html.escape(key)}"{sel}>{html.escape(label)} ({html.escape(key)})</option>')
    return (
        '<div class="sidebar-switcher">'
        '<form method="post" action="/sites/switch" class="switcher-form">'
        f'<input type="hidden" name="_csrf_token" value="{csrf_token}">'
        f'<input type="hidden" name="next" value="{html.escape(active_path, quote=True)}">'
        '<label for="icms-slot-select" class="switcher-label">Active Site Slot</label>'
        '<div class="switcher-row">'
        f'<select id="icms-slot-select" name="slot_key" class="switcher-select">{"".join(options)}</select>'
        '<button class="btn switcher-btn" type="submit">Load</button>'
        "</div></form></div>"
    )


def _build_nav_html(active_path: str, site_ctx: Dict[str, Any], csrf_token: str) -> str:
    """Render grouped sidebar navigation with Site Manager at top and Build section with Publisher at bottom."""
    chunks = []
    for group_label, links in _NAV_GROUPS:
        chunks.append(f'<div class="nav-group">{html.escape(group_label)}</div>')
        if group_label == "Site Manager":
            chunks.append(_build_site_switcher_html(site_ctx, active_path, csrf_token))
        for href, label in links:
            is_active = active_path == href if href == "/" else active_path.startswith(href)
            cls = "nav-link is-active" if is_active else "nav-link"
            aria_curr = ' aria-current="page"' if is_active else ""
            chunks.append(f'<a class="{cls}" href="{href}"{aria_curr}>{html.escape(label)}</a>')
    return "".join(chunks)


def render_admin_shell(
    title: str,
    body_html: str,
    summary: Dict[str, Any],
    breadcrumb: str = "Dashboard",
    flash_msg: str = "",
    flash_level: str = "info",
) -> str:
    """Render the sleek IntegrityCMS Master Admin Shell with hamburger drawer & multi-site sidebar."""
    site_title = html.escape(str(summary.get("site_title", "IntegrityCMS")))
    theme_label = html.escape(str(summary.get("active_theme", "dark")).title())
    integrity_ok = bool(summary.get("integrity_ok", True))
    integrity_badge = "105 Integrity: OK" if integrity_ok else f"105 Integrity: {summary.get('integrity_error_count', 1)} ERR"
    integrity_cls = "status-ok" if integrity_ok else "status-err"
    csrf_token = html.escape(get_csrf_token(), quote=True)
    active_path = _current_request_path()
    site_ctx = _current_site_context()
    slot_key = html.escape(str(site_ctx.get("active_site_key", "internal1")))
    build_mode = html.escape(str(site_ctx.get("build_mode", "internal")).upper())
    nav_html = _build_nav_html(active_path, site_ctx, csrf_token)
    flash_block = (
        f'<div class="admin-flash flash-{html.escape(flash_level)}">{html.escape(flash_msg)}</div>'
        if flash_msg
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="csrf-token" content="{csrf_token}">
  <title>{html.escape(title)} | IntegrityCMS</title>
  <link rel="stylesheet" href="/admin-assets/admin.css">
</head>
<body>
  <header class="topbar">
    <div class="topbar-left">
      <button id="icms-menu-toggle" class="menu-toggle" type="button" aria-label="Toggle navigation" aria-controls="icms-sidebar" aria-expanded="false">
        <span class="menu-bars" aria-hidden="true">
          <span class="menu-bar"></span>
          <span class="menu-bar"></span>
          <span class="menu-bar"></span>
        </span>
      </button>
      <a class="brand" href="/">
        {_LOGO_SVG}
        <span>Integrity<span class="brand-accent">CMS</span></span>
      </a>
    </div>
    <div class="topbar-right">
      <form method="post" action="/publish/build" style="margin:0;">
        <input type="hidden" name="_csrf_token" value="{csrf_token}">
        <button class="btn btn-red" type="submit">Build</button>
      </form>
      <a class="btn" href="/publish">Publish</a>
    </div>
  </header>
  <div id="icms-backdrop" class="drawer-backdrop" aria-hidden="true"></div>
  <div class="layout">
    <aside id="icms-sidebar" class="sidebar" aria-label="Admin navigation">
      <div>
        <div class="sidebar-head">
          <span class="brand">{_LOGO_SVG}<span>Integrity<span class="brand-accent">CMS</span></span></span>
          <button id="icms-sidebar-close" class="sidebar-close" type="button" aria-label="Close navigation">&times;</button>
        </div>
        <nav class="sidebar-nav">
          {nav_html}
        </nav>
      </div>
      <div class="sidebar-footer">
        <div class="sidebar-meta-row">
          <span>SLOT</span>
          <span class="sidebar-meta-val">{slot_key} ({build_mode})</span>
        </div>
        <div class="sidebar-meta-row">
          <span>SITE</span>
          <span class="sidebar-meta-val">{site_title}</span>
        </div>
        <div class="sidebar-meta-row">
          <span>THEME</span>
          <span class="sidebar-meta-val">{theme_label}</span>
        </div>
        <div class="status-pill {integrity_cls}">
          <span class="status-dot" aria-hidden="true"></span>
          <span>{integrity_badge}</span>
        </div>
      </div>
    </aside>
    <main class="main">
      <div class="page-bar">
        <div>
          <div class="breadcrumbs">{html.escape(breadcrumb)}</div>
          <h1 class="page-heading">{html.escape(title)}</h1>
        </div>
      </div>
      {flash_block}
      {body_html}
    </main>
  </div>
  <script src="/admin-assets/admin.js" defer></script>
</body>
</html>
"""

def render_scroll_table(headers: list[str], body_rows_html: str, empty_message: str = "No records yet.") -> str:
    """Render a horizontally scrollable table container with consistent header/empty-state handling."""
    header_cells = "".join(f"<th>{html.escape(label)}</th>" for label in headers)
    col_span = max(1, len(headers))
    rows_content = body_rows_html or f"<tr><td colspan={col_span}>{html.escape(empty_message)}</td></tr>"
    return (
        '<div class="table-scroll">'
        f"<table><thead><tr>{header_cells}</tr></thead><tbody>{rows_content}</tbody></table>"
        "</div>"
    )

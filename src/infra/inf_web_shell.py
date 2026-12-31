# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 2 Infrastructure (Web Shell): IntegrityCMS Master Admin HTML Shell, Auth & Hardened CSRF Guard.
This is the ONLY module below Tier 5 permitted to import Flask.
- Uses hmac.compare_digest() for token comparison (no query-string token acceptance)
- Enforces same-origin Origin/Referer validation plus per-session synchronizer CSRF token
- Sets strict security headers including Content-Security-Policy
"""

from __future__ import annotations

import hashlib
import hmac
import os
import html
import logging
import secrets
import threading
import time
from typing import Any, Dict, List, Tuple
from urllib.parse import urlparse

from src.infra.inf_paths import CMSPaths
from src.infra.inf_secrets import SecretVaultResolver
from src.infra.inf_schema_fields import FIELDS

LOGGER = logging.getLogger(__name__)

_FLASH_LEVEL_ALIASES = {"info": "info", "err": "err", "error": "err"}  # closed set: only styled levels are emitted
_FLASH_MAX_CHARS = 300
_ADMIN_CSP = (
    "default-src 'self'; style-src 'self'; img-src 'self' data: https:; "
    "base-uri 'none'; form-action 'self'; object-src 'none'; frame-ancestors 'none'"
)


def _log_safe(value: Any, limit: int = 200) -> str:
    """Neutralize CR/LF and control characters in attacker-influenced values before logging (log forging)."""
    cleaned = "".join(char if char.isprintable() else (" " if char in "\r\n\t" else "?") for char in str(value))
    return cleaned[:limit]


_NAV_GROUPS: Tuple[Tuple[str, Tuple[Tuple[str, str], ...]], ...] = (
    (
        "Site Manager",
        (("/sites", "Site Manager"),),
    ),
    (
        "Core",
        (
            ("/", "Dashboard"),
        ),
    ),
    (
        "Archetypes",
        (
            ("/bulletins", "Bulletins"),
            ("/editorial", "Editorial"),
            ("/authors", "Authors"),
            ("/docs-admin", "Documentation"),
            ("/projects", "Projects & GitHub"),
            ("/videos", "Video Hub"),
            ("/gallery-admin", "Image Gallery"),
            ("/apps-admin", "Standalone Apps"),
        ),
    ),
    (
        "Assets & Site",
        (
            ("/home-editor", "Home Page Editor"),
            ("/widgets", "Widgets"),
            ("/media", "Media Library"),
            ("/media/files", "File Browser"),
            ("/nav", "Navigation & Ads"),
            ("/system", "Site Settings"),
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
    except (ImportError, RuntimeError) as exc:
        LOGGER.debug('Site context lookup outside Flask request: %s', exc)
    return {
        "active_site_key": "internal1",
        "build_mode": "internal",
        "external_build_root": "",
        "mode_slots": list(_DEFAULT_SLOT_OPTIONS),
    }


def csrf_input() -> str:
    """Return a hidden HTML input carrying the active session CSRF token."""
    return f'<input type="hidden" name="_csrf_token" value="{html.escape(get_csrf_token(), quote=True)}">'


def set_session_flash(message_text: str, flash_level: str = "info") -> None:
    """Store a bounded, sanitized flash message in the signed Flask session cookie."""
    try:
        from flask import session

        safe_level = _FLASH_LEVEL_ALIASES.get(str(flash_level).strip().lower(), "info")
        session["_cms_flash"] = {
            "msg": _log_safe(message_text, _FLASH_MAX_CHARS),
            "level": safe_level,
        }
    except (ImportError, RuntimeError):
        return


def pop_session_flash() -> Tuple[str, str]:
    """Pop and return (message, level) from the signed Flask session, or ('', 'info')."""
    try:
        from flask import session

        payload = session.pop("_cms_flash", None)
        if isinstance(payload, dict) and payload.get("msg"):
            safe_level = _FLASH_LEVEL_ALIASES.get(str(payload.get("level", "info")).strip().lower(), "info")
            return str(payload.get("msg", "")), safe_level
    except (ImportError, RuntimeError) as exc:
        LOGGER.debug("Skipping session flash pop outside active request context: %s", type(exc).__name__)
    return "", "info"


def _compute_session_auth_sig(expected_token: str) -> str:
    """Derive an HMAC-SHA256 session marker bound to the active admin token."""
    return hmac.new(expected_token.encode("utf-8"), b"integrity-cms-session-v1", hashlib.sha256).hexdigest()


def is_session_authenticated(session_obj: Any, expected_token: str) -> bool:
    """Verify whether the current Flask session carries a valid signed admin login marker."""
    if not expected_token:
        return False
    stored = str(session_obj.get("_cms_admin_auth_sig", "") or "")
    if not stored:
        return False
    return hmac.compare_digest(stored, _compute_session_auth_sig(expected_token))


def mark_session_authenticated(session_obj: Any, expected_token: str) -> None:
    """Establish an authenticated admin browser session and rotate the CSRF token."""
    session_obj["_cms_admin_auth_sig"] = _compute_session_auth_sig(expected_token)
    session_obj["_cms_csrf_token"] = secrets.token_hex(32)
    session_obj.permanent = False


def clear_session_authentication(session_obj: Any) -> None:
    """Clear admin browser authentication state and rotate the CSRF token."""
    session_obj.pop("_cms_admin_auth_sig", None)
    session_obj["_cms_csrf_token"] = secrets.token_hex(32)


def resolve_admin_token(resolver: SecretVaultResolver) -> str:
    """Resolve IntegrityCMS admin token."""
    return resolver.resolve_pointer("ENV:INTEGRITY_CMS_ADMIN_TOKEN") or ""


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
    """Perform matches request origin."""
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


AUTH_RATE_LIMIT_MAX_FAILS = 10
AUTH_RATE_LIMIT_WINDOW_SEC = 60.0
AUTH_RATE_LIMIT_MAX_TRACKED_IPS = 4096


class AuthRateLimiter:
    """Per-Flask-app bounded sliding-window IP auth failure tracker (TDM-04)."""

    def __init__(
        self,
        max_fails: int = AUTH_RATE_LIMIT_MAX_FAILS,
        window_sec: float = AUTH_RATE_LIMIT_WINDOW_SEC,
        max_tracked_ips: int = AUTH_RATE_LIMIT_MAX_TRACKED_IPS,
    ) -> None:
        """Initialize AuthRateLimiter."""
        self.max_fails = max_fails
        self.window_sec = window_sec
        self.max_tracked_ips = max_tracked_ips
        self._lock = threading.Lock()
        self._windows: Dict[str, List[float]] = {}

    def reset(self) -> None:
        """Reset AuthRateLimiter."""
        with self._lock:
            self._windows.clear()

    def tracked_count(self) -> int:
        """Perform tracked count on AuthRateLimiter."""
        with self._lock:
            return len(self._windows)

    def is_limited(self, client_ip: str) -> bool:
        """Return whether limited."""
        now = time.monotonic()
        cutoff = now - self.window_sec
        with self._lock:
            recent = [stamp for stamp in self._windows.get(client_ip, []) if stamp >= cutoff]
            if recent:
                self._windows[client_ip] = recent
            else:
                self._windows.pop(client_ip, None)
            return len(recent) >= self.max_fails

    def record_failure(self, client_ip: str) -> None:
        """Perform record failure on AuthRateLimiter."""
        now = time.monotonic()
        cutoff = now - self.window_sec
        with self._lock:
            if len(self._windows) >= self.max_tracked_ips and client_ip not in self._windows:
                stale_ips = [ip for ip, stamps in self._windows.items() if not any(stamp >= cutoff for stamp in stamps)]
                for ip in stale_ips:
                    self._windows.pop(ip, None)
                if len(self._windows) >= self.max_tracked_ips:
                    oldest_ip = min(self._windows.items(), key=lambda item: item[1][-1] if item[1] else 0.0)[0]
                    self._windows.pop(oldest_ip, None)
            recent = [stamp for stamp in self._windows.get(client_ip, []) if stamp >= cutoff]
            recent.append(now)
            self._windows[client_ip] = recent

    def clear_failures(self, client_ip: str) -> None:
        """Clear failures."""
        with self._lock:
            self._windows.pop(client_ip, None)


def reset_auth_rate_limits(app: Any = None) -> None:
    """Clear per-app in-memory auth failure windows when an app instance is supplied."""
    if app is not None:
        limiter = getattr(app, "extensions", {}).get("cms_auth_rate_limiter")
        if isinstance(limiter, AuthRateLimiter):
            limiter.reset()


def _is_trusted_host(app: Any, host_header: str) -> bool:
    """Return whether trusted host."""
    raw_host = (host_header or "").strip().lower()
    if not raw_host:
        return False
    hostname = (raw_host.split("]", 1)[0] + "]") if raw_host.startswith("[") else raw_host.split(":", 1)[0]
    allowed = {"localhost", "127.0.0.1", "::1", "[::1]"}
    if app.config.get("TESTING"):
        allowed.add("testserver")
    for item in os.environ.get("INTEGRITY_CMS_TRUSTED_HOSTS", "").split(","):
        clean_item = item.strip().lower()
        if clean_item:
            allowed.add(clean_item)
    for item in (app.config.get("TRUSTED_HOSTS") or ()):
        clean_item = str(item).strip().lower()
        if clean_item:
            allowed.add(clean_item)
    return hostname in allowed


def register_auth_guard(app: Any, paths: CMSPaths) -> None:
    """Register unified auth token check, per-app IP rate limiting, hardened CSRF guard, and security headers."""
    from flask import abort, request, session

    resolver = SecretVaultResolver()
    rate_limiter = AuthRateLimiter()
    app.extensions["cms_auth_rate_limiter"] = rate_limiter

    def _check_admin_authentication(expected_token: str) -> bool:
        """Check admin authentication."""
        from flask import redirect
        from urllib.parse import urlencode

        if request.path in ("/login", "/logout", "/favicon.ico") or request.path.startswith("/admin-assets/"):
            return False
        if is_session_authenticated(session, expected_token):
            return False
        client_ip = str(request.remote_addr or "unknown")
        if rate_limiter.is_limited(client_ip):
            LOGGER.warning(
                "Auth rate-limited ip=%s method=%s path=%s",
                client_ip,
                request.method,
                _log_safe(request.path)
            )
            abort(429)
        if _verify_admin_token_header(request, expected_token):
            rate_limiter.clear_failures(client_ip)
            return True
        if request.method == "GET" and "text/html" in request.headers.get("Accept", "").lower():
            next_qs = urlencode({"next": request.full_path.rstrip("?")})
            abort(redirect(f"/login?{next_qs}"))
        rate_limiter.record_failure(client_ip)
        LOGGER.warning(
            "Auth token rejected ip=%s method=%s path=%s",
            client_ip,
            request.method,
            _log_safe(request.path)
        )
        abort(401)

    @app.before_request
    def _cms_security_guard() -> None:
        """Perform cms security guard."""
        if not _is_trusted_host(app, request.host):
            LOGGER.warning(
                "Untrusted Host header rejected host=%s ip=%s path=%s",
                _log_safe(request.host),
                request.remote_addr or "unknown",
                _log_safe(request.path)
            )
            abort(400)
        expected_token = resolve_admin_token(resolver)
        token_authenticated = _check_admin_authentication(expected_token) if expected_token else False
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if not _verify_csrf_request(request, session, token_authenticated):
                LOGGER.warning(
                    "CSRF rejected ip=%s method=%s path=%s",
                    request.remote_addr or "unknown",
                    request.method,
                    _log_safe(request.path)
                )
                abort(403)

    @app.after_request
    def _cms_security_headers(response: Any) -> Any:
        """Perform cms security headers."""
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Content-Security-Policy", _ADMIN_CSP)
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if not request.path.startswith("/admin-assets/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def _build_site_switcher_html(site_ctx: Dict[str, Any], active_path: str, csrf_token: str) -> str:
    """Render compact active-site combo-box switcher at the top of the sidebar."""
    active_key = str(site_ctx.get("active_site_key", "internal1"))
    slots = site_ctx.get("mode_slots") or _DEFAULT_SLOT_OPTIONS
    options = []
    for slot in slots:
        key = str(slot.get(FIELDS.SLOT_KEY, ""))
        label = str(slot.get(FIELDS.SLOT_LABEL, key))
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


def _is_nav_link_active(href: str, active_path: str) -> bool:
    """Return True when sidebar link href matches active_path without prefix collisions."""
    if href == "/":
        return active_path == "/"
    if href == "/nav":
        return active_path.startswith(("/nav", "/social", "/ads"))
    if href == "/authors":
        return active_path.startswith(("/authors", "/editorial/authors"))
    if href == "/editorial":
        return active_path.startswith("/editorial") and not active_path.startswith("/editorial/authors")
    if href == "/system":
        return active_path.startswith(("/system", "/blueprints"))
    return active_path.startswith(href)


def _build_nav_html(active_path: str, site_ctx: Dict[str, Any], csrf_token: str) -> str:
    """Render grouped sidebar navigation with Site Manager at top and Build section with Publisher at bottom."""
    chunks = []
    for group_label, links in _NAV_GROUPS:
        chunks.append(f'<div class="nav-group">{html.escape(group_label)}</div>')
        if group_label == "Site Manager":
            chunks.append(_build_site_switcher_html(site_ctx, active_path, csrf_token))
        for href, label in links:
            is_active = _is_nav_link_active(href, active_path)
            cls = "nav-link is-active" if is_active else "nav-link"
            aria_curr = ' aria-current="page"' if is_active else ""
            chunks.append(f'<a class="{cls}" href="{href}"{aria_curr}>{html.escape(label)}</a>')
    return "".join(chunks)


def _resolve_admin_flash_and_logout(
    flash_msg: str, flash_level: str, csrf_token: str
) -> Tuple[str, str]:
    """Resolve the session/query flash banner HTML and optional admin logout form."""
    session_msg, session_level = pop_session_flash()
    effective_msg = session_msg
    effective_level = session_level
    if not effective_msg and flash_msg:
        query_msg = ""
        try:
            from flask import request as active_req

            query_msg = active_req.args.get("msg", "")
        except (ImportError, RuntimeError):
            query_msg = ""
        if not query_msg or flash_msg != query_msg:
            effective_msg = flash_msg
            effective_level = flash_level
    safe_flash_level = _FLASH_LEVEL_ALIASES.get(str(effective_level).strip().lower(), "info")
    flash_block = (
        f'<div class="admin-flash flash-{safe_flash_level}">'
        f"{html.escape(_log_safe(effective_msg, _FLASH_MAX_CHARS))}</div>"
        if effective_msg
        else ""
    )
    logout_block = ""
    try:
        from flask import session as active_session

        if active_session.get("_cms_admin_auth_sig"):
            logout_block = (
                '<form class="icms-inline-form" method="post" action="/logout">'
                f'<input type="hidden" name="_csrf_token" value="{csrf_token}">'
                '<button class="btn" type="submit">Logout</button></form>'
            )
    except (ImportError, RuntimeError):
        logout_block = ""
    return flash_block, logout_block


def _render_admin_sidebar_html(
    nav_html: str,
    slot_key: str,
    build_mode: str,
    site_title: str,
    theme_label: str,
    integrity_cls: str,
    integrity_badge: str,
) -> str:
    """Render the Master Admin Shell sidebar navigation drawer and metadata footer."""
    return f"""    <aside id="icms-sidebar" class="sidebar" aria-label="Admin navigation">
      <div class="sidebar-head">
        <span class="brand">{_LOGO_SVG}<span>Integrity<span class="brand-accent">CMS</span></span></span>
        <button id="icms-sidebar-close" class="sidebar-close" type="button"
          aria-label="Close navigation">&times;</button>
      </div>
      <nav class="sidebar-nav">
        {nav_html}
      </nav>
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
        <div class="sidebar-meta-row">
          <a href="/about">About</a>
          <span class="sidebar-meta-val">Elton Boehnen</span>
        </div>
      </div>
    </aside>"""


def _render_admin_topbar_html(csrf_token: str, logout_block: str) -> str:
    """Render the Master Admin Shell top navigation bar."""
    return f"""  <header class="topbar">
    <div class="topbar-left">
      <button id="icms-menu-toggle" class="menu-toggle" type="button" aria-label="Toggle navigation"
        aria-controls="icms-sidebar" aria-expanded="false">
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
      <form class="icms-inline-form" method="post" action="/publish/build">
        <input type="hidden" name="_csrf_token" value="{csrf_token}">
        <button class="btn btn-red" type="submit">Build</button>
      </form>
      <a class="btn" href="/publish">Publish</a>
      {logout_block}
    </div>
  </header>"""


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
    integrity_badge = (
        "105 Integrity: OK"
        if integrity_ok
        else f"105 Integrity: {summary.get('integrity_error_count', 1)} ERR"
    )
    integrity_cls = "status-ok" if integrity_ok else "status-err"
    csrf_token = html.escape(get_csrf_token(), quote=True)
    active_path = _current_request_path()
    site_ctx = _current_site_context()
    slot_key = html.escape(str(site_ctx.get("active_site_key", "internal1")))
    build_mode = html.escape(str(site_ctx.get("build_mode", "internal")).upper())
    nav_html = _build_nav_html(active_path, site_ctx, csrf_token)
    flash_block, logout_block = _resolve_admin_flash_and_logout(flash_msg, flash_level, csrf_token)
    topbar_html = _render_admin_topbar_html(csrf_token, logout_block)
    sidebar_html = _render_admin_sidebar_html(
        nav_html, slot_key, build_mode, site_title, theme_label, integrity_cls, integrity_badge
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
  <meta name="csrf-token" content="{csrf_token}">
  <title>{html.escape(title)} | IntegrityCMS</title>
  <link rel="stylesheet" href="/admin-assets/admin.css">
</head>
<body>
{topbar_html}
  <div id="icms-backdrop" class="drawer-backdrop" aria-hidden="true"></div>
  <div class="layout">
{sidebar_html}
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

def render_scroll_table(headers: List[str], body_rows_html: str, empty_message: str = "No records yet.") -> str:
    """Render a horizontally scrollable table container with consistent header/empty-state handling."""
    header_cells = "".join(f"<th>{html.escape(label)}</th>" for label in headers)
    col_span = max(1, len(headers))
    rows_content = body_rows_html or f"<tr><td colspan={col_span}>{html.escape(empty_message)}</td></tr>"
    return (
        '<div class="table-scroll">'
        f"<table><thead><tr>{header_cells}</tr></thead><tbody>{rows_content}</tbody></table>"
        "</div>"
    )


def render_login_page(next_path: str = "/", token_configured: bool = True) -> str:
    """Render the minimal BECSS admin login page for browser session authentication."""
    csrf_token = html.escape(get_csrf_token(), quote=True)
    flash_msg, flash_level = pop_session_flash()
    safe_level = _FLASH_LEVEL_ALIASES.get(flash_level, "info")
    flash_block = (
        f'<div class="admin-flash flash-{safe_level}">{html.escape(_log_safe(flash_msg, _FLASH_MAX_CHARS))}</div>'
        if flash_msg
        else ""
    )
    if token_configured:
        card_html = (
            '<form method="post" action="/login">'
            f'<input type="hidden" name="_csrf_token" value="{csrf_token}">'
            f'<input type="hidden" name="next" value="{html.escape(next_path, quote=True)}">'
            '<label for="icms-admin-token">Admin Token</label>'
            '<input id="icms-admin-token" type="password" name="admin_token" autocomplete="current-password" '
            'required autofocus>'
            '<button class="btn btn-red" type="submit">Sign In</button>'
            "</form>"
        )
    else:
        card_html = (
            '<p class="muted">INTEGRITY_CMS_ADMIN_TOKEN is not configured; local loopback mode is open.</p>'
            '<a class="btn btn-red" href="/">Continue to Dashboard</a>'
        )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
  <title>Sign In | IntegrityCMS</title>
  <link rel="stylesheet" href="/admin-assets/admin.css">
</head>
<body>
  <main class="main">
    <div class="card">
      <h1 class="page-heading">IntegrityCMS Sign In</h1>
      {flash_block}
      {card_html}
    </div>
  </main>
</body>
</html>
"""

# @bejson:mod id=ai_core_local_guard deps=bejson_path_guard
"""
Library:         lib_bejson_AI_Core_local_guard.py
Family:          AI_Core
Module Purpose:  Reusable hardening for local (loopback) Flask AI apps: loopback-bind enforcement, Host/Origin request
                 guard (DNS-rebinding + CSRF), SSRF-safe URL fetch, secret redaction, safe filenames, capped debug log.
Architecture:    BEJSON 105 Multi-AI Gateway (Tier 2 support). Pure stdlib, no Flask import and no Core import (family
                 validator rules): install_flask_guard() receives Flask's `request`/`jsonify` from the caller, and path
                 confinement mirrors lib_bejson_Core_bejson_path_guard.bejson_safe_join semantics locally.
Version:         1.0.0
Release_Version: 320
Date:            2026-11-27
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   b4afb3c6-efdb-4d5d-ac7b-079d23966d5b

Changelog:
  1.0.0 (2026-11-27) -- Initial release, extracted from the Chat105 audit/harden pass so apps stop hand-rolling these gates
        (the CMS admin and Doc_Chunker each carried their own loopback/origin checks).
        * is_loopback_host / enforce_loopback_bind: fail closed on 0.0.0.0, "::" and any non-loopback interface.
        * check_local_request / install_flask_guard: Host must be loopback (DNS rebinding), Origin must be loopback with the
          same port (CSRF), Sec-Fetch-Site cross-site refused on writes, MAX_CONTENT_LENGTH, nosniff/frame/referrer headers.
        * safe_fetch_text: SSRF-safe fetch. Validation happens at connect time on the resolved address (no TOCTOU), every
          redirect hop is re-checked, proxies are ignored, userinfo and non-http(s) schemes are refused.
        * redact_secrets / redact_structure: superset of AI_Core redact_provider_error_text for log and telemetry sinks.
        * validate_simple_filename / safe_child_path: allow-list filenames and confine joins to a base directory (local
          containment check: AI_Core may not import Core, so bejson_safe_join is mirrored, not imported).
        * append_capped_log: 0600-created, size-capped, single-backup log writer.
"""
from __future__ import annotations

import http.client
import ipaddress
import logging
import os
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import (
    Any,
    Dict,
    Optional,
    Tuple,
)

VERSION = "1.0.0"
_LOGGER_INSTANCE = logging.getLogger("lib_bejson_AI_Core_local_guard")

LOCAL_HOSTNAMES = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_MAX_CONTENT_LENGTH = 16 * 1024 * 1024
DEFAULT_FETCH_MAX_BYTES = 250_000
DEFAULT_FETCH_TIMEOUT_SECONDS = 12
MAX_FETCH_REDIRECTS = 3
_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class LocalGuardError(ValueError):
    """Raised when a guard refuses an input (bind host, URL, filename, path)."""


# ─── Loopback bind / request guard ────────────────────────────────────────────
def hostname_of(host_header: str) -> str:
    """Return the lower-case hostname of a Host header value ('[::1]:5050' -> '::1')."""
    if not host_header:
        return ""
    try:
        return (urllib.parse.urlsplit("//" + str(host_header).strip()).hostname or "").lower()
    except ValueError:
        return ""


def is_loopback_host(host: str) -> bool:
    """True only for localhost or a loopback IP literal. '0.0.0.0', '::' and '' are NOT loopback."""
    name = hostname_of(host) if host else ""
    if not name:
        return False
    if name in LOCAL_HOSTNAMES:
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def enforce_loopback_bind(host: str) -> str:
    """Return host unchanged when loopback, else raise LocalGuardError (fail closed)."""
    if not is_loopback_host(host):
        raise LocalGuardError(
            f"Refusing to bind to '{host}': this server holds live API keys and has no authentication, "
            "so it may only bind to a loopback interface (127.0.0.1 / localhost / ::1)."
        )
    return host


def check_local_request(
    method: str,
    host_header: str,
    origin_header: Optional[str] = None,
    sec_fetch_site: Optional[str] = None,
) -> Optional[str]:
    """
    Pure request check. Returns None when allowed, otherwise a short refusal reason.
    - Host must be loopback for every method (blocks DNS-rebinding reads).
    - A present Origin must be loopback and use the same port as Host (blocks CSRF from other local ports/sites).
    - Writes with Sec-Fetch-Site cross-site are refused.
    """
    if not is_loopback_host(host_header):
        return "Requests are accepted for localhost only"
    if origin_header is not None:
        origin_text = str(origin_header).strip()
        try:
            origin_parts = urllib.parse.urlsplit(origin_text)
            origin_port = origin_parts.port
        except ValueError:
            return "Cross-origin request rejected"
        if not is_loopback_host(origin_parts.hostname or ""):
            return "Cross-origin request rejected"
        try:
            host_port = urllib.parse.urlsplit("//" + str(host_header).strip()).port
        except ValueError:
            return "Cross-origin request rejected"
        if origin_port != host_port:
            return "Cross-origin request rejected"
    if method.upper() in _WRITE_METHODS and (sec_fetch_site or "").lower() == "cross-site":
        return "Cross-origin request rejected"
    return None


def install_flask_guard(
    flask_app: Any,
    request: Any,
    jsonify: Any,
    *,
    max_content_length: int = DEFAULT_MAX_CONTENT_LENGTH,
    content_security_policy: Optional[str] = None,
) -> None:
    """
    Install the Host/Origin guard, upload cap and security headers on a Flask app. Idempotent.
    The caller passes flask's `request` proxy and `jsonify` (this library never imports Flask).
    """
    if flask_app.extensions.get("bejson_local_guard"):
        return
    flask_app.extensions["bejson_local_guard"] = True
    flask_app.config["MAX_CONTENT_LENGTH"] = int(max_content_length)

    @flask_app.before_request
    def _bejson_local_guard_before_request():
        refusal_reason = check_local_request(
            request.method,
            request.host,
            request.headers.get("Origin"),
            request.headers.get("Sec-Fetch-Site"),
        )
        if refusal_reason:
            return jsonify({"error": refusal_reason}), 403
        return None

    @flask_app.after_request
    def _bejson_local_guard_after_request(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if content_security_policy:
            response.headers.setdefault("Content-Security-Policy", content_security_policy)
        return response


# ─── SSRF-safe fetch ──────────────────────────────────────────────────────────
def is_public_address(ip_text: str) -> bool:
    """True only for globally routable unicast addresses (not private, loopback, link-local, CGNAT, multicast)."""
    try:
        address = ipaddress.ip_address(ip_text.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return bool(address.is_global and not address.is_multicast)


def validate_fetch_url(url: str, *, allow_private: bool = False) -> urllib.parse.SplitResult:
    """Syntactic and literal-IP checks. Hostnames are checked at connect time by safe_fetch_text."""
    candidate = (url or "").strip()
    try:
        parts = urllib.parse.urlsplit(candidate)
        parts.port  # noqa: B018 - raises ValueError on a malformed port
    except ValueError as exc:
        raise LocalGuardError(f"Invalid URL: {exc}") from exc
    if parts.scheme not in ("http", "https"):
        raise LocalGuardError("Only http and https URLs are allowed")
    if not parts.hostname:
        raise LocalGuardError("URL has no host")
    if parts.username is not None or parts.password is not None:
        raise LocalGuardError("URLs with embedded credentials are not allowed")
    if not allow_private:
        try:
            ipaddress.ip_address(parts.hostname)
        except ValueError:
            return parts  # a hostname: resolved and checked at connect time
        if not is_public_address(parts.hostname):
            raise LocalGuardError("Fetching private, loopback or link-local addresses is blocked")
    return parts


def _guarded_create_connection(
    address: Tuple[str, int],
    timeout: Any = socket._GLOBAL_DEFAULT_TIMEOUT,  # type: ignore[attr-defined]
    source_address: Optional[Tuple[str, int]] = None,
    *,
    allow_private: bool,
) -> socket.socket:
    host_text, port_number = address
    resolved_entries = socket.getaddrinfo(host_text, port_number, type=socket.SOCK_STREAM)
    if not resolved_entries:
        raise OSError(f"Could not resolve {host_text}")
    if not allow_private:
        for _family, _type, _proto, _canon, socket_address in resolved_entries:
            if not is_public_address(str(socket_address[0])):
                raise LocalGuardError("Fetching private, loopback or link-local addresses is blocked")
    last_error: Optional[OSError] = None
    for family, socket_type, protocol, _canon, socket_address in resolved_entries:
        candidate_socket = socket.socket(family, socket_type, protocol)
        try:
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:  # type: ignore[attr-defined]
                candidate_socket.settimeout(timeout)
            if source_address:
                candidate_socket.bind(source_address)
            candidate_socket.connect(socket_address)
            return candidate_socket
        except OSError as exc:
            last_error = exc
            candidate_socket.close()
    raise last_error or OSError(f"Could not connect to {host_text}")


def _make_connection_classes(allow_private: bool) -> Tuple[type, type]:
    def _bind(connection: Any) -> None:
        connection._create_connection = lambda address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None: (  # type: ignore[attr-defined]
            _guarded_create_connection(address, timeout, source_address, allow_private=allow_private)
        )

    class GuardedHTTPConnection(http.client.HTTPConnection):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            _bind(self)

    class GuardedHTTPSConnection(http.client.HTTPSConnection):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            _bind(self)

    return GuardedHTTPConnection, GuardedHTTPSConnection


class _RedirectGuard(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_FETCH_REDIRECTS

    def __init__(self, allow_private: bool) -> None:
        super().__init__()
        self._allow_private = allow_private

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:  # type: ignore[override]
        absolute_url = urllib.parse.urljoin(req.full_url, newurl)
        try:
            validate_fetch_url(absolute_url, allow_private=self._allow_private)
        except LocalGuardError as exc:
            raise urllib.error.URLError(f"Redirect blocked: {exc}") from exc
        return super().redirect_request(req, fp, code, msg, headers, absolute_url)


def _build_guarded_opener(allow_private: bool) -> urllib.request.OpenerDirector:
    plain_connection_class, tls_connection_class = _make_connection_classes(allow_private)
    tls_context = ssl.create_default_context()

    class _HTTP(urllib.request.HTTPHandler):
        def http_open(self, req: Any) -> Any:  # type: ignore[override]
            return self.do_open(plain_connection_class, req)

    class _HTTPS(urllib.request.HTTPSHandler):
        def https_open(self, req: Any) -> Any:  # type: ignore[override]
            return self.do_open(tls_connection_class, req, context=tls_context)

    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),  # a proxy would hide the real destination from the connect-time check
        _HTTP(),
        _HTTPS(),
        _RedirectGuard(allow_private),
    )


def safe_fetch_text(
    url: str,
    *,
    allow_private: bool = False,
    timeout: float = DEFAULT_FETCH_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_FETCH_MAX_BYTES,
    user_agent: str = "Mozilla/5.0 (compatible; BEJSON-AI-Core/1.0)",
) -> Tuple[str, str]:
    """
    Fetch a page as text without letting the URL reach private networks. Returns (text, content_type).
    Raises LocalGuardError when blocked; urllib.error.URLError / OSError for network failures.
    """
    validate_fetch_url(url, allow_private=allow_private)
    opener = _build_guarded_opener(allow_private)
    request_object = urllib.request.Request(url.strip(), headers={"User-Agent": user_agent})
    try:
        with opener.open(request_object, timeout=timeout) as response_object:
            content_type_text = response_object.headers.get("Content-Type", "")
            raw_bytes = response_object.read(max(1, int(max_bytes)))
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, LocalGuardError):
            raise exc.reason from exc
        raise
    return raw_bytes.decode("utf-8", errors="replace"), content_type_text


# ─── Secret redaction ─────────────────────────────────────────────────────────
_SECRET_PATTERNS: Tuple[Tuple["re.Pattern[str]", str], ...] = (
    (re.compile(r"AIza[0-9A-Za-z\-_]{20,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bgsk_[A-Za-z0-9]{16,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bxai-[A-Za-z0-9]{16,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bhf_[A-Za-z0-9]{20,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b(?:ghp|gho|ghs|ghu)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"), "[REDACTED_TOKEN]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=\-]{16,}"), "Bearer [REDACTED_TOKEN]"),
    (re.compile(r"(?i)\b((?:api[_-]?)?key|token|secret|password|authorization)=([^&\s\"']{4,})"), r"\1=[REDACTED]"),
)
_SENSITIVE_KEY_RE = re.compile(r"(?i)(api[_-]?key|token|secret|password|passwd|authorization|credential)")
DEFAULT_REDACT_MAX_CHARS = 2000


def redact_secrets(raw_text: Any, max_chars: int = DEFAULT_REDACT_MAX_CHARS) -> str:
    """Redact key/token-shaped substrings and cap length. Superset of redact_provider_error_text."""
    text_value = str(raw_text)
    for pattern, replacement in _SECRET_PATTERNS:
        text_value = pattern.sub(replacement, text_value)
    if len(text_value) > max_chars:
        return text_value[:max_chars] + " [truncated]"
    return text_value


def redact_structure(value: Any, max_chars: int = 500, _depth: int = 0) -> Any:
    """Recursively redact a JSON-like structure; values under sensitive-looking keys are masked entirely."""
    if _depth > 6:
        return "[max depth]"
    if isinstance(value, dict):
        cleaned: Dict[str, Any] = {}
        for key, item in value.items():
            if _SENSITIVE_KEY_RE.search(str(key)):
                cleaned[str(key)] = "[REDACTED]"
            else:
                cleaned[str(key)] = redact_structure(item, max_chars, _depth + 1)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [redact_structure(item, max_chars, _depth + 1) for item in list(value)[:50]]
    if isinstance(value, str):
        return redact_secrets(value, max_chars)
    return value


# ─── Filenames and path confinement ───────────────────────────────────────────
_SIMPLE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,127}$")


def validate_simple_filename(name: Any, *, required_suffix: Optional[str] = None) -> str:
    """Allow-list a bare filename (no separators, no leading dot, no '..'). Returns the name or raises."""
    candidate = name if isinstance(name, str) else ""
    if not _SIMPLE_FILENAME_RE.fullmatch(candidate) or ".." in candidate:
        raise LocalGuardError("Invalid filename")
    if required_suffix and not candidate.endswith(required_suffix):
        raise LocalGuardError(f"Filename must end with {required_suffix}")
    return candidate


def slugify_filename_stem(text: Any, default: str = "item", max_len: int = 64) -> str:
    """Lower-case a display name into a safe filename stem."""
    slug_text = re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")[:max_len].strip("_")
    return slug_text or default


def safe_child_path(base_dir: Any, filename: str) -> Path:
    """Join a validated bare filename onto base_dir and confirm the resolved result stays inside it."""
    safe_name = validate_simple_filename(filename)
    base_path = Path(base_dir).resolve()
    target_path = (base_path / safe_name).resolve()
    if target_path != base_path and base_path not in target_path.parents:
        raise LocalGuardError("Path traversal detected")
    return target_path


# ─── Capped debug log ─────────────────────────────────────────────────────────
DEFAULT_LOG_MAX_BYTES = 2_000_000


import threading as _lg_threading

_APPEND_LOG_LOCK_GUARD = _lg_threading.Lock()
_APPEND_LOG_LOCKS: Dict[str, _lg_threading.Lock] = {}

def _get_append_log_lock(key: str) -> _lg_threading.Lock:
    with _APPEND_LOG_LOCK_GUARD:
        lk = _APPEND_LOG_LOCKS.get(key)
        if lk is None:
            lk = _lg_threading.Lock()
            _APPEND_LOG_LOCKS[key] = lk
        return lk

def append_capped_log(log_path: Any, line_text: str, *, max_bytes: int = DEFAULT_LOG_MAX_BYTES) -> None:
    """Append one line; rotate to '<name>.1' at max_bytes under thread + file lock."""
    target_path = Path(log_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = target_path.with_name(target_path.name + ".rotatelock")
    payload = (line_text.rstrip("\n") + "\n").encode("utf-8", errors="replace")
    with _get_append_log_lock(str(target_path.resolve())):
        lock_fd = None
        try:
            lock_fd = os.open(str(lock_path), os.O_WRONLY | os.O_CREAT, 0o600)
            try:
                import fcntl
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
            except (ImportError, OSError):
                pass
            try:
                if target_path.exists() and target_path.stat().st_size >= max_bytes:
                    os.replace(target_path, target_path.with_name(target_path.name + ".1"))
            except OSError as exc:
                _LOGGER_INSTANCE.warning("Log rotation failed for %s: %s", target_path, exc)
            file_descriptor = os.open(str(target_path), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(file_descriptor, payload)
            finally:
                os.close(file_descriptor)
        finally:
            if lock_fd is not None:
                try:
                    import fcntl
                    fcntl.flock(lock_fd, fcntl.LOCK_UN)
                except (ImportError, OSError):
                    pass
                try:
                    os.close(lock_fd)
                except OSError:
                    pass

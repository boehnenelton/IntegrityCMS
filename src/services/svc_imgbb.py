# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Application Service: ImgBB Upload API v1 Client.
Uses Python stdlib urllib.request (zero third-party HTTP dependencies, zero Flask).
Resolves API key via SiteConfig ('imgbb_api_key_ref', default 'ENV:IMGBB_API_KEY')
and SecretVaultResolver without ever leaking raw keys in logs or error messages.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from src.domain.dom_gallery import validate_external_image_url
from src.domain.dom_security import safe_int, sanitize_url
from src.infra.inf_secrets import SecretVaultResolver

LOGGER = logging.getLogger(__name__)

IMGBB_UPLOAD_ENDPOINT = "https://api.imgbb.com/1/upload"
IMGBB_API_HOST = "api.imgbb.com"
IMGBB_MAX_BYTES = 32 * 1024 * 1024
IMGBB_MAX_ERROR_BYTES = 65536
IMGBB_USER_AGENT = "IntegrityCMS-ImgBB-Client/1.0"


class _ImgBBOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse cross-host or non-HTTPS redirects before transmitting the API key or payload."""

    def redirect_request(
        self,
        req: Any,
        response_stream: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Any:  # type: ignore[override]
        """Perform redirect request on _ImgBBOnlyRedirectHandler."""
        target = urllib.parse.urlparse(newurl)
        if target.scheme.lower() != "https" or (target.hostname or "").lower() != IMGBB_API_HOST:
            raise urllib.error.HTTPError(
                newurl,
                code,
                "ImgBB upload redirected to an unexpected host.",
                headers,
                response_stream,
            )
        return super().redirect_request(req, response_stream, code, msg, headers, newurl)


_STDLIB_URLOPEN = urllib.request.urlopen
_IMGBB_OPENER = urllib.request.build_opener(_ImgBBOnlyRedirectHandler())


def _open_imgbb_request(req: urllib.request.Request, timeout: int) -> Any:
    """Dispatch request via redirect-hardened opener in production, preserving test urlopen patches."""
    if urllib.request.urlopen is _STDLIB_URLOPEN:
        return _IMGBB_OPENER.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


def _build_multipart_form_body(form_fields: Dict[str, str]) -> Tuple[bytes, str]:
    """Encode form fields as multipart/form-data to avoid percent-encoding expansion on base64 payloads."""
    boundary = f"----IntegrityCMSImgBB{secrets.token_hex(12)}"
    parts: List[bytes] = []
    boundary_bytes = boundary.encode("ascii")
    for field_name, field_value in form_fields.items():
        parts.append(
            b"--"
            + boundary_bytes
            + b'\r\nContent-Disposition: form-data; name="'
            + field_name.encode("ascii")
            + b'"\r\n\r\n'
            + field_value.encode("utf-8")
            + b"\r\n"
        )
    parts.append(b"--" + boundary_bytes + b"--\r\n")
    body = b"".join(parts)
    parts.clear()
    return body, f"multipart/form-data; boundary={boundary}"


def _redact_key(message: str, api_key: str) -> str:
    """Ensure the ImgBB API key never appears in log messages or raised errors."""
    if api_key and api_key in message:
        return message.replace(api_key, "[REDACTED]")
    return message


def resolve_imgbb_api_key(
    site_config: Optional[Dict[str, str]] = None,
    explicit_key: str = "",
) -> str:
    """Resolve the ImgBB API key from explicit override, SiteConfig ref, vault, or IMGBB_API_KEY env."""
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    config_ref = str((site_config or {}).get("imgbb_api_key_ref") or "ENV:IMGBB_API_KEY").strip()
    resolver = SecretVaultResolver()
    resolved = resolver.resolve_pointer(config_ref, default="") or ""
    if resolved.strip():
        return resolved.strip()
    env_fallback = os.environ.get("IMGBB_API_KEY", "").strip()
    if env_fallback:
        return env_fallback
    return ""


def _safe_str(mapping: Dict[str, Any], key: str, default: str = "") -> str:
    """Perform safe str."""
    val = mapping.get(key)
    return str(val).strip() if val else default


def _safe_https_url(mapping: Dict[str, Any], key: str, default: str = "") -> str:
    """Perform safe https url."""
    raw = _safe_str(mapping, key, default)
    return sanitize_url(raw, allow_relative=False, default=default)


def _sub_dict(mapping: Dict[str, Any], key: str) -> Dict[str, Any]:
    """Perform sub dict."""
    val = mapping.get(key)
    return val if isinstance(val, dict) else {}


def _parse_imgbb_response(raw_body: str, api_key: str) -> Dict[str, Any]:
    """Parse and normalize ImgBB JSON response payload."""
    try:
        payload = json.loads(raw_body)
    except (ValueError, TypeError) as exc:
        raise RuntimeError("ImgBB API returned invalid JSON.") from exc

    if not isinstance(payload, dict) or not payload.get("success"):
        err_obj = _sub_dict(payload, "error") if isinstance(payload, dict) else {}
        err_msg = _safe_str(err_obj, "message", "Upload rejected by ImgBB.")
        raise RuntimeError(_redact_key(err_msg, api_key))

    data = _sub_dict(payload, "data")
    display_url = _safe_https_url(data, "display_url") or _safe_https_url(data, "url")
    if not display_url:
        raise RuntimeError("ImgBB response did not include a valid image URL.")

    thumb_obj = _sub_dict(data, "thumb")
    medium_obj = _sub_dict(data, "medium")
    image_obj = _sub_dict(data, "image")

    return {
        "imgbb_id": _safe_str(data, "id"),
        "title": _safe_str(data, "title"),
        "display_url": display_url,
        "url": _safe_https_url(data, "url", display_url),
        "url_viewer": _safe_https_url(data, "url_viewer"),
        "thumb_url": _safe_https_url(thumb_obj, "url"),
        "medium_url": _safe_https_url(medium_obj, "url"),
        "delete_url": _safe_https_url(data, "delete_url"),
        "width": max(0, safe_int(data.get("width"), 0)),
        "height": max(0, safe_int(data.get("height"), 0)),
        "size": max(0, safe_int(data.get("size"), 0)),
        "expiration": max(0, safe_int(data.get("expiration"), 0)),
        "mime_type": _safe_str(image_obj, "mime", "image/png"),
        "extension": _safe_str(image_obj, "extension").lower(),
    }


def _post_imgbb_payload(
    image_field_value: str,
    api_key: str,
    name: str = "",
    expiration: int = 0,
    timeout: int = 30,
) -> Dict[str, Any]:
    """Execute the ImgBB v1 multipart POST request and return normalized response data."""
    if not api_key or not api_key.strip():
        raise ValueError(
            "ImgBB API key is not configured. Set IMGBB_API_KEY or configure it in Image Gallery Settings."
        )
    clean_key = api_key.strip()
    form_fields: Dict[str, str] = {
        "key": clean_key,
        "image": image_field_value,
    }
    clean_name = str(name or "").strip()[:120]
    if clean_name:
        form_fields["name"] = clean_name
    exp_sec = max(0, safe_int(expiration, 0))
    if exp_sec >= 60:
        form_fields["expiration"] = str(min(exp_sec, 15552000))

    encoded_body, content_type = _build_multipart_form_body(form_fields)
    form_fields.clear()
    req = urllib.request.Request(
        IMGBB_UPLOAD_ENDPOINT,
        data=encoded_body,
        headers={
            "Content-Type": content_type,
            "User-Agent": IMGBB_USER_AGENT,
        },
        method="POST",
    )
    del encoded_body
    try:
        with _open_imgbb_request(req, timeout=timeout) as resp:
            final_url = resp.geturl() if hasattr(resp, "geturl") else IMGBB_UPLOAD_ENDPOINT
            if final_url and urllib.parse.urlparse(str(final_url)).hostname not in (None, "", IMGBB_API_HOST):
                raise RuntimeError("ImgBB upload redirected to an unexpected host.")
            raw_bytes = resp.read(2 * 1024 * 1024 + 1)
            if len(raw_bytes) > 2 * 1024 * 1024:
                raise ValueError("ImgBB response exceeded 2 MiB safety limit.")
            raw_body = raw_bytes.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read(IMGBB_MAX_ERROR_BYTES).decode("utf-8", errors="replace")[:300]
        except OSError:
            err_body = ""
        safe_msg = _redact_key(f"ImgBB HTTP {exc.code}: {err_body or exc.reason}", clean_key)
        LOGGER.warning("ImgBB upload HTTP failure: %s", safe_msg)
        raise RuntimeError(safe_msg) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        safe_msg = _redact_key(f"ImgBB upload network error: {type(exc).__name__}", clean_key)
        LOGGER.warning("%s", safe_msg)
        raise RuntimeError(safe_msg) from exc

    return _parse_imgbb_response(raw_body, clean_key)


def upload_bytes_to_imgbb(
    raw_bytes: bytes,
    api_key: str,
    name: str = "",
    expiration: int = 0,
    timeout: int = 30,
) -> Dict[str, Any]:
    """Upload raw image bytes (base64-encoded) to ImgBB API v1 and return normalized metadata."""
    if not raw_bytes:
        raise ValueError("Image payload is empty.")
    if len(raw_bytes) > IMGBB_MAX_BYTES:
        raise ValueError("Image exceeds ImgBB 32 MB upload limit.")
    b64_payload = base64.b64encode(raw_bytes).decode("ascii")
    return _post_imgbb_payload(b64_payload, api_key=api_key, name=name, expiration=expiration, timeout=timeout)


def upload_url_to_imgbb(
    image_url: str,
    api_key: str,
    name: str = "",
    expiration: int = 0,
    timeout: int = 30,
) -> Dict[str, Any]:
    """Upload an external http(s) image URL to ImgBB API v1 and return normalized metadata."""
    valid_url = validate_external_image_url(image_url)
    return _post_imgbb_payload(valid_url, api_key=api_key, name=name, expiration=expiration, timeout=timeout)

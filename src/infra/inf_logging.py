# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 2 Infrastructure: Structured Application Logging & Secret Redaction (LOG-01 / LOG-06 / OBS-01 / OBS-08).
Configures a rotating file sink under per-slot tmp/integrity_cms.log plus stderr output,
with UTC timestamps (time.gmtime), contextvars-backed req_id/slot correlation, automatic
credential redaction on all handlers, and idempotent setup across repeated create_app() calls.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import logging
import os
import re
import time
from contextvars import ContextVar, Token
from logging.handlers import RotatingFileHandler
from typing import Optional, Tuple

from src.infra.inf_paths import CMSPaths

DEFAULT_LOG_MAX_BYTES = 2 * 1024 * 1024
DEFAULT_LOG_BACKUP_COUNT = 3
LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] req=%(req_id)s slot=%(slot)s %(message)s"
LOG_DATEFMT = "%Y-%m-%dT%H:%M:%SZ"
_HANDLER_MARKER = "_integrity_cms_handler"
_FILTER_MARKER = "_integrity_cms_context_filter"
_REDACT_FILTER_MARKER = "_integrity_cms_redact_filter"

_LOG_REQ_ID: ContextVar[str] = ContextVar("integrity_cms_req_id", default="-")
_LOG_SLOT: ContextVar[str] = ContextVar("integrity_cms_slot", default="-")

_SENSITIVE_PATTERNS = (
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}"), r"\1[REDACTED]"),
    (
        re.compile(r'(?i)((?:api[_-]?key|token|password|passwd|secret|access_token|key)\s*[=:]\s*)'
                   r'[^\s&;,"\x27]+'),
        r"\1[REDACTED]",
    ),
    (re.compile(r"(?i)((?:Cookie|Set-Cookie|Authorization|X-API-Key)\s*:\s*)[^\r\n]+"), r"\1[REDACTED]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{16,}\b"), "[REDACTED]"),
)


def redact_sensitive_text(text: str) -> str:
    """Scrub common credentials, bearer tokens, cookies, and API keys from diagnostic strings."""
    if not text:
        return text
    cleaned = text
    for pattern, replacement in _SENSITIVE_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


class _ContextFilter(logging.Filter):
    """Inject active request ID and site slot into every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Filter _ContextFilter."""
        record.req_id = _LOG_REQ_ID.get()
        record.slot = _LOG_SLOT.get()
        return True


class _SecretRedactionFilter(logging.Filter):
    """Scrub sensitive tokens, cookies, and API keys from formatted log records before emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Redact sensitive values from log record message and formatted exception text."""
        try:
            rendered = record.getMessage()
        except (TypeError, ValueError, KeyError, IndexError):
            rendered = str(record.msg)
        redacted = redact_sensitive_text(rendered)
        if redacted != rendered:
            record.msg = redacted
            record.args = None
        if record.exc_text:
            record.exc_text = redact_sensitive_text(record.exc_text)
        return True


def set_log_context(req_id: str = "-", slot: str = "-") -> Tuple[Token[str], Token[str]]:
    """Bind request ID and site slot to the active execution context for structured logs."""
    return (_LOG_REQ_ID.set(req_id or "-"), _LOG_SLOT.set(slot or "-"))


def reset_log_context(tokens: Optional[Tuple[Token[str], Token[str]]]) -> None:
    """Restore previous logging contextvar bindings."""
    if not tokens:
        return
    req_token, slot_token = tokens
    _LOG_REQ_ID.reset(req_token)
    _LOG_SLOT.reset(slot_token)


def redact_secret(text: str, secret: Optional[str]) -> str:
    """Scrub a known secret value from subprocess or diagnostic text."""
    if not text or not secret:
        return text
    return text.replace(secret, "[REDACTED]")


def _close_handler_quietly(handler: logging.Handler) -> None:
    """Perform close handler quietly."""
    try:
        handler.close()
    except OSError:
        return


def _build_utc_formatter() -> logging.Formatter:
    """Build utc formatter."""
    formatter = logging.Formatter(LOG_FORMAT, datefmt=LOG_DATEFMT)
    formatter.converter = time.gmtime
    return formatter


def _ensure_filters(target: logging.Logger | logging.Handler) -> None:
    """Attach idempotent context and secret-redaction filters to a logger or handler."""
    if not any(getattr(flt, _FILTER_MARKER, False) for flt in target.filters):
        ctx_filter = _ContextFilter()
        setattr(ctx_filter, _FILTER_MARKER, True)
        target.addFilter(ctx_filter)
    if not any(getattr(flt, _REDACT_FILTER_MARKER, False) for flt in target.filters):
        redact_filter = _SecretRedactionFilter()
        setattr(redact_filter, _REDACT_FILTER_MARKER, True)
        target.addFilter(redact_filter)


def _sync_handler_levels(pkg_logger: logging.Logger, numeric_level: int) -> None:
    """Synchronize log levels across all managed IntegrityCMS handlers."""
    for handler in pkg_logger.handlers:
        if getattr(handler, _HANDLER_MARKER, ""):
            handler.setLevel(numeric_level)


def _attach_file_handler(
    pkg_logger: logging.Logger,
    paths: CMSPaths,
    numeric_level: int,
    formatter: logging.Formatter,
) -> None:
    """Attach or swap the per-slot rotating file handler on pkg_logger."""
    paths.tmp_dir.mkdir(parents=True, exist_ok=True)
    target_log = str((paths.tmp_dir / "integrity_cms.log").resolve())
    existing_file_handlers = [
        handler for handler in pkg_logger.handlers
        if getattr(handler, _HANDLER_MARKER, "") == "file"
    ]
    if any(getattr(handler, "baseFilename", "") == target_log for handler in existing_file_handlers):
        return
    for old_handler in existing_file_handlers:
        pkg_logger.removeHandler(old_handler)
        _close_handler_quietly(old_handler)
    file_handler = RotatingFileHandler(
        target_log,
        maxBytes=DEFAULT_LOG_MAX_BYTES,
        backupCount=DEFAULT_LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setLevel(numeric_level)
    file_handler.setFormatter(formatter)
    _ensure_filters(file_handler)
    setattr(file_handler, _HANDLER_MARKER, "file")
    pkg_logger.addHandler(file_handler)


def configure_logging(
    paths: Optional[CMSPaths] = None,
    level: Optional[str] = None,
    enable_stream: bool = True,
) -> logging.Logger:
    """Configure the IntegrityCMS package logger with rotating file + stream handlers."""
    resolved_level_name = (
        level
        or os.environ.get("INTEGRITY_CMS_LOG_LEVEL")
        or "INFO"
    ).strip().upper()
    numeric_level = getattr(logging, resolved_level_name, logging.INFO)

    pkg_logger = logging.getLogger("src")
    pkg_logger.setLevel(numeric_level)
    pkg_logger.propagate = False
    _ensure_filters(pkg_logger)
    formatter = _build_utc_formatter()

    has_stream = any(
        getattr(handler, _HANDLER_MARKER, "") == "stream"
        for handler in pkg_logger.handlers
    )
    if enable_stream and not has_stream:
        stream_handler = logging.StreamHandler()
        stream_handler.setLevel(numeric_level)
        stream_handler.setFormatter(formatter)
        _ensure_filters(stream_handler)
        setattr(stream_handler, _HANDLER_MARKER, "stream")
        pkg_logger.addHandler(stream_handler)

    if paths is not None:
        _attach_file_handler(pkg_logger, paths, numeric_level, formatter)

    _sync_handler_levels(pkg_logger, numeric_level)
    return pkg_logger

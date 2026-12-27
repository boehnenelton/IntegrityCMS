# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 2 Infrastructure: Structured Application Logging & Secret Redaction (LOG-01 / LOG-06 / OBS-01 / OBS-08).
Configures a rotating file sink under per-slot tmp/integrity_cms.log plus stderr output,
with UTC timestamps (time.gmtime), contextvars-backed req_id/slot correlation, and
idempotent setup across repeated create_app() invocations.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import logging
import os
import time
from contextvars import ContextVar, Token
from logging.handlers import RotatingFileHandler
from typing import Optional

from src.infra.inf_paths import CMSPaths

DEFAULT_LOG_MAX_BYTES = 2 * 1024 * 1024
DEFAULT_LOG_BACKUP_COUNT = 3
LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] req=%(req_id)s slot=%(slot)s %(message)s"
LOG_DATEFMT = "%Y-%m-%dT%H:%M:%SZ"
_HANDLER_MARKER = "_integrity_cms_handler"
_FILTER_MARKER = "_integrity_cms_context_filter"

_LOG_REQ_ID: ContextVar[str] = ContextVar("integrity_cms_req_id", default="-")
_LOG_SLOT: ContextVar[str] = ContextVar("integrity_cms_slot", default="-")


class _ContextFilter(logging.Filter):
    """Inject active request ID and site slot into every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.req_id = _LOG_REQ_ID.get()
        record.slot = _LOG_SLOT.get()
        return True


def set_log_context(req_id: str = "-", slot: str = "-") -> tuple[Token[str], Token[str]]:
    """Bind request ID and site slot to the active execution context for structured logs."""
    return (_LOG_REQ_ID.set(req_id or "-"), _LOG_SLOT.set(slot or "-"))


def reset_log_context(tokens: Optional[tuple[Token[str], Token[str]]]) -> None:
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
    try:
        handler.close()
    except OSError:
        return


def _build_utc_formatter() -> logging.Formatter:
    formatter = logging.Formatter(LOG_FORMAT, datefmt=LOG_DATEFMT)
    formatter.converter = time.gmtime
    return formatter


def _ensure_context_filter(target: logging.Logger | logging.Handler) -> None:
    has_filter = any(getattr(flt, _FILTER_MARKER, False) for flt in target.filters)
    if not has_filter:
        ctx_filter = _ContextFilter()
        setattr(ctx_filter, _FILTER_MARKER, True)
        target.addFilter(ctx_filter)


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
    _ensure_context_filter(pkg_logger)
    formatter = _build_utc_formatter()

    has_stream = any(
        getattr(handler, _HANDLER_MARKER, "") == "stream"
        for handler in pkg_logger.handlers
    )
    if enable_stream and not has_stream:
        stream_handler = logging.StreamHandler()
        stream_handler.setLevel(numeric_level)
        stream_handler.setFormatter(formatter)
        _ensure_context_filter(stream_handler)
        setattr(stream_handler, _HANDLER_MARKER, "stream")
        pkg_logger.addHandler(stream_handler)

    if paths is not None:
        paths.tmp_dir.mkdir(parents=True, exist_ok=True)
        target_log = str((paths.tmp_dir / "integrity_cms.log").resolve())
        existing_file_handlers = [
            handler for handler in pkg_logger.handlers
            if getattr(handler, _HANDLER_MARKER, "") == "file"
        ]
        already_attached = any(
            getattr(handler, "baseFilename", "") == target_log
            for handler in existing_file_handlers
        )
        if already_attached:
            return pkg_logger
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
        _ensure_context_filter(file_handler)
        setattr(file_handler, _HANDLER_MARKER, "file")
        pkg_logger.addHandler(file_handler)

    return pkg_logger

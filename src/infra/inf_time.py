"""
Tier 2 Infrastructure: Canonical UTC Timestamp Helpers.
Single source of truth for ISO-8601 UTC timestamps, dates, and compact archive stamps.
"""

from __future__ import annotations

from datetime import datetime, timezone


def utc_now_iso() -> str:
    """Return current UTC timestamp in canonical ISO-8601 format (YYYY-MM-DDTHH:MM:SSZ)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_today_iso() -> str:
    """Return current UTC date in ISO-8601 format (YYYY-MM-DD)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def utc_stamp_compact() -> str:
    """Return current UTC timestamp in compact filename-safe format (YYYYMMDD_HHMMSS)."""
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

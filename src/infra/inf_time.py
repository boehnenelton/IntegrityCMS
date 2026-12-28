# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 2 Infrastructure (Time Standards): IntegrityCMS Canonical Pacific Time Library.
Standardizes all post/feed timestamps to `YYYY-MM-DD HH:MM` in Pacific Time (`America/Los_Angeles`),
supporting automatic DST (PDT/PST) conversion from legacy UTC/offset ISO-8601 inputs, safe fallbacks,
and deterministic epoch-based feed sorting. Also preserves UTC helpers for system/audit metadata.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any, Dict, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from src.infra.inf_schema_fields import FIELDS

PACIFIC_TZ_NAME = "America/Los_Angeles"
PACIFIC_TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M"
PACIFIC_DATE_FORMAT = "%Y-%m-%d"


def _nth_sunday(year_num: int, month_num: int, occurrence: int) -> datetime:
    """Return midnight datetime for the Nth Sunday (1-indexed) of the given month."""
    first_of_month = datetime(year_num, month_num, 1)
    days_to_sunday = (6 - first_of_month.weekday()) % 7
    return first_of_month + timedelta(days=days_to_sunday + 7 * (occurrence - 1))


class _USPacificTZFallback(tzinfo):
    """US Pacific (PST/PDT) tzinfo fallback when system tzdata is unavailable.

    Follows the post-2007 US DST rule:
    - Starts: 2nd Sunday in March at 02:00 PST (10:00 UTC)
    - Ends:   1st Sunday in November at 02:00 PDT (09:00 UTC)
    """

    def _dst_bounds_local(self, year_num: int) -> Tuple[datetime, datetime]:
        """Perform dst bounds local on _USPacificTZFallback."""
        dst_start = _nth_sunday(year_num, 3, 2).replace(hour=2)
        dst_end = _nth_sunday(year_num, 11, 1).replace(hour=2)
        return dst_start, dst_end

    def _dst_bounds_utc(self, year_num: int) -> Tuple[datetime, datetime]:
        """Perform dst bounds utc on _USPacificTZFallback."""
        dst_start_utc = _nth_sunday(year_num, 3, 2).replace(hour=10)
        dst_end_utc = _nth_sunday(year_num, 11, 1).replace(hour=9)
        return dst_start_utc, dst_end_utc

    def _is_dst(self, target_datetime: Optional[datetime]) -> bool:
        """Return whether dst."""
        if target_datetime is None or target_datetime.year < 2007:
            return False
        naive_local = target_datetime.replace(tzinfo=None)
        dst_start, dst_end = self._dst_bounds_local(target_datetime.year)
        if dst_start <= naive_local < dst_end:
            if target_datetime.fold == 1 and (dst_end - timedelta(hours=1)) <= naive_local < dst_end:
                return False
            return True
        return False

    def fromutc(self, target_datetime: datetime) -> datetime:
        """Perform fromutc on _USPacificTZFallback."""
        naive_utc = target_datetime.replace(tzinfo=None)
        if naive_utc.year < 2007:
            return (naive_utc - timedelta(hours=8)).replace(tzinfo=self, fold=0)
        dst_start_utc, dst_end_utc = self._dst_bounds_utc(naive_utc.year)
        is_pdt = dst_start_utc <= naive_utc < dst_end_utc
        offset_hours = -7 if is_pdt else -8
        fold_flag = 1 if (not is_pdt and dst_end_utc <= naive_utc < dst_end_utc + timedelta(hours=1)) else 0
        return (naive_utc + timedelta(hours=offset_hours)).replace(tzinfo=self, fold=fold_flag)

    def utcoffset(self, target_datetime: Optional[datetime]) -> timedelta:
        """Perform utcoffset on _USPacificTZFallback."""
        return timedelta(hours=-7 if self._is_dst(target_datetime) else -8)

    def dst(self, target_datetime: Optional[datetime]) -> timedelta:
        """Perform dst on _USPacificTZFallback."""
        return timedelta(hours=1 if self._is_dst(target_datetime) else 0)

    def tzname(self, target_datetime: Optional[datetime]) -> str:
        """Perform tzname on _USPacificTZFallback."""
        return "PDT" if self._is_dst(target_datetime) else "PST"


try:
    PACIFIC_TZ: tzinfo = ZoneInfo(PACIFIC_TZ_NAME)
except ZoneInfoNotFoundError:
    PACIFIC_TZ = _USPacificTZFallback()

_TZ_SUFFIX_RE = re.compile(r"\s+(?:PT|PST|PDT)$", re.IGNORECASE)
_HAS_EXPLICIT_OFFSET_RE = re.compile(r"(?:Z|[+-]\d{2}:?\d{2})$", re.IGNORECASE)
_CANONICAL_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format (`YYYY-MM-DDTHH:MM:SSZ`)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_stamp_compact() -> str:
    """Return compact UTC timestamp (`YYYYMMDDTHHMMSSZ`) for filenames and snapshots."""
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def pacific_now() -> datetime:
    """Return current timezone-aware datetime in America/Los_Angeles."""
    return datetime.now(PACIFIC_TZ)


def pacific_now_str() -> str:
    """Return current Pacific Time formatted as canonical `YYYY-MM-DD HH:MM`."""
    return pacific_now().strftime(PACIFIC_TIMESTAMP_FORMAT)


def parse_pacific_datetime(raw_timestamp: Optional[str]) -> Optional[datetime]:
    """Parse canonical Pacific (`YYYY-MM-DD HH:MM`), datetime-local, date-only, or ISO-8601 UTC/offset
    timestamps into a timezone-aware `America/Los_Angeles` datetime. Returns None on empty/invalid input.
    """
    raw = str(raw_timestamp or "").strip()
    if not raw:
        return None

    has_offset = bool(_HAS_EXPLICIT_OFFSET_RE.search(raw))
    cleaned = _TZ_SUFFIX_RE.sub("", raw).strip()
    if cleaned.endswith(("Z", "z")):
        cleaned = cleaned[:-1] + "+00:00"

    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError:
        return None

    if parsed.tzinfo is None:
        if has_offset:
            parsed = parsed.replace(tzinfo=timezone.utc)
        else:
            parsed = parsed.replace(tzinfo=PACIFIC_TZ)
    return parsed.astimezone(PACIFIC_TZ)


def normalize_pacific_timestamp(raw_timestamp: Optional[str], fallback_now: bool = False) -> str:
    """Normalize any supported timestamp string into canonical `YYYY-MM-DD HH:MM` Pacific Time."""
    parsed = parse_pacific_datetime(raw_timestamp)
    if parsed is None:
        return pacific_now_str() if fallback_now else ""
    return parsed.strftime(PACIFIC_TIMESTAMP_FORMAT)


def validate_pacific_timestamp_input(raw_timestamp: Optional[str]) -> str:
    """Validate user-entered timestamp input from admin forms.
    Returns '' for blank input, normalized `YYYY-MM-DD HH:MM` for valid input, or raises ValueError.
    """
    raw = str(raw_timestamp or "").strip()
    if not raw:
        return ""
    parsed = parse_pacific_datetime(raw)
    if parsed is None:
        raise ValueError("Invalid publish timestamp. Use YYYY-MM-DD HH:MM (Pacific Time).")
    return parsed.strftime(PACIFIC_TIMESTAMP_FORMAT)


def is_canonical_pacific_timestamp(raw_timestamp: Optional[str]) -> bool:
    """Return True when value strictly matches `YYYY-MM-DD HH:MM` and parses as a valid calendar time."""
    raw = str(raw_timestamp or "").strip()
    return bool(_CANONICAL_TS_RE.match(raw)) and parse_pacific_datetime(raw) is not None


def format_pacific_timestamp(raw_timestamp: Optional[str]) -> Tuple[str, int]:
    """Return (`YYYY-MM-DD HH:MM`, unix_epoch_seconds) in Pacific Time, or ('0000-00-00 00:00', 0)."""
    parsed = parse_pacific_datetime(raw_timestamp)
    if parsed is None:
        return ("0000-00-00 00:00", 0)
    return (parsed.strftime(PACIFIC_TIMESTAMP_FORMAT), int(parsed.timestamp()))


def format_pacific_date(raw_timestamp: Optional[str]) -> Tuple[str, int]:
    """Return (`YYYY-MM-DD`, unix_epoch_seconds) in Pacific Time, or ('0000-00-00', 0)."""
    parsed = parse_pacific_datetime(raw_timestamp)
    if parsed is None:
        return ("0000-00-00", 0)
    return (parsed.strftime(PACIFIC_DATE_FORMAT), int(parsed.timestamp()))


def format_pacific_display_date(raw_timestamp: Optional[str]) -> str:
    """Return concise human-readable Pacific date (e.g. 'Jul 1, 2026'), or '' when invalid/empty."""
    parsed = parse_pacific_datetime(raw_timestamp)
    if parsed is None:
        return ""
    return f"{parsed.strftime('%b')} {parsed.day}, {parsed.year}"


def format_pacific_display_timestamp(raw_timestamp: Optional[str]) -> str:
    """Return full display timestamp (`YYYY-MM-DD HH:MM PT`), or '' when invalid/empty."""
    parsed = parse_pacific_datetime(raw_timestamp)
    if parsed is None:
        return ""
    return f"{parsed.strftime(PACIFIC_TIMESTAMP_FORMAT)} PT"


def pacific_sort_key(raw_timestamp: Optional[str]) -> int:
    """Return deterministic integer Unix epoch sort key (0 when empty/invalid)."""
    return format_pacific_timestamp(raw_timestamp)[1]


def effective_page_timestamp(page_record: Dict[str, Any]) -> str:
    """Return the authoritative publish timestamp that dictates feed display and sort order."""
    return str(page_record.get(FIELDS.PAGE_CREATED_AT) or page_record.get(FIELDS.PAGE_UPDATED_AT) or "").strip()

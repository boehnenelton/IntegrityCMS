"""
Library:         lib_bejson_AI_Core_key_rotator.py
Family:          AI_Core
Module Purpose:  Tier 3 Key Rotation, Cooldown, Quarantine & BEJSON 105a State Tracker
Architecture:    BEJSON 105 Multi-AI Gateway (Tier 3: Service Callers & Security)
Version:         2.1.0
Release_Version: 320
Date:            2026-12-05
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   10a16bdb-4c1c-4da3-b1f6-21ea80233d57

Changelog:
  2.1.0 (2026-12-05) -- Added key `flags` metadata and `required_flags` / `excluded_flags` rotation filtering (e.g. paid-only key rotation).
  2.0.0 (2026-11-17) -- AI family renamed to AI_Core (was lib_bejson_ai_*). BEJSON read/write now via Core bridge where applicable.
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from lib_bejson_AI_Core_errors import AIException, ERR_AI_KEY_EXHAUSTED  # noqa: E402
from lib_bejson_AI_Core_core_bridge import (  # noqa: E402
    core_add_record,
    core_load,
    core_new_document,
    core_quarantine,
    core_rows_as_dicts,
    core_pid_lock,
    core_save,
)

_LOGGER_INSTANCE = logging.getLogger("lib_bejson_AI_Core_key_rotator")

VERSION = "2.1.0"


def _normalize_flags_tuple(raw_flags_input: Any) -> List[str]:
    if isinstance(raw_flags_input, (list, tuple)):
        candidate_tokens = [str(flag_entry).strip().lower() for flag_entry in raw_flags_input if str(flag_entry).strip()]
    elif isinstance(raw_flags_input, str):
        candidate_tokens = [flag_part.strip().lower() for flag_part in raw_flags_input.split(",") if flag_part.strip()]
    else:
        candidate_tokens = []
    seen_tokens = set()
    normalized_tokens: List[str] = []
    for flag_token_str in candidate_tokens:
        if flag_token_str not in seen_tokens:
            seen_tokens.add(flag_token_str)
            normalized_tokens.append(flag_token_str)
    return normalized_tokens


@dataclass
class KeyHealthRecord:
    provider: str
    key_name: str
    masked_key: str
    uses: int = 0
    successes: int = 0
    rate_limits: int = 0
    errors: int = 0
    quarantined: bool = False
    last_used_epoch: Optional[float] = None
    cooldown_until_epoch: float = 0.0
    flags: List[str] = field(default_factory=list)


class KeyRotator:
    """
    Stateful round-robin key rotation & health tracker.
    Tracks only `(provider, key_name, masked_key, flags)` and telemetry — never raw secrets.
    Optionally persists rotation state as a BEJSON 105a document.
    """

    def __init__(
        self,
        cooldown_seconds: float = 60.0,
        state_path: Optional[Path] = None,
    ) -> None:
        self.cooldown_seconds = cooldown_seconds
        self.state_path = Path(state_path).resolve() if state_path else None
        self._lock = threading.Lock()
        self._cursors: Dict[str, int] = {}
        self._records: Dict[Tuple[str, str], KeyHealthRecord] = {}
        if self.state_path and self.state_path.is_file():
            self._load_state(self.state_path)

    def select_next(
        self,
        provider: str,
        candidates: List[Tuple[str, str]],
        mask_fn: Any,
        required_flags: Optional[List[str]] = None,
        excluded_flags: Optional[List[str]] = None,
        key_flags_map: Optional[Dict[str, List[str]]] = None,
    ) -> Tuple[str, str]:
        """
        Select the next healthy, non-cooled-down, non-quarantined `(key_name, raw_value)`
        from `candidates` matching `required_flags` and not matching `excluded_flags`.
        """
        prov = provider.lower()
        now_epoch = time.time()
        required_set = set(_normalize_flags_tuple(required_flags or []))
        excluded_set = set(_normalize_flags_tuple(excluded_flags or []))

        with self._lock:
            start_idx = self._cursors.get(prov, 0) % len(candidates)
            for offset in range(len(candidates)):
                idx = (start_idx + offset) % len(candidates)
                key_name, raw_val = candidates[idx]
                explicit_flags = _normalize_flags_tuple((key_flags_map or {}).get(key_name, []))
                key_health_record = self._records.setdefault(
                    (prov, key_name),
                    KeyHealthRecord(
                        provider=prov,
                        key_name=key_name,
                        masked_key=mask_fn(raw_val),
                        flags=explicit_flags,
                    ),
                )
                if key_flags_map is not None and key_name in key_flags_map:
                    key_health_record.flags = explicit_flags
                record_flags_set = set(key_health_record.flags)
                if required_set and not required_set.issubset(record_flags_set):
                    continue
                if excluded_set and not excluded_set.isdisjoint(record_flags_set):
                    continue
                if key_health_record.quarantined:
                    continue
                if now_epoch >= key_health_record.cooldown_until_epoch:
                    self._cursors[prov] = (idx + 1) % len(candidates)
                    key_health_record.uses += 1
                    key_health_record.last_used_epoch = now_epoch
                    _snapshot_doc = self.export_bejson_105a_state() if self.state_path is not None else None
                    _result = (key_name, raw_val)
                    break
            else:
                _snapshot_doc = None
                _result = None
        if _result is not None:
            if _snapshot_doc is not None:
                self._persist_state_doc(_snapshot_doc)
            return _result

        filter_detail = f" matching flags={sorted(required_set)}" if required_set else ""
        raise AIException(
            ERR_AI_KEY_EXHAUSTED,
            f"All {len(candidates)} key(s) for provider '{provider}'{filter_detail} are in cooldown, quarantined, or excluded.",
        )

    def record_success(self, provider: str, key_name: str) -> None:
        _snapshot_doc = None
        with self._lock:
            key_health_record = self._records.get((provider.lower(), key_name))
            if key_health_record is not None:
                key_health_record.successes += 1
                if self.state_path is not None:
                    _snapshot_doc = self.export_bejson_105a_state()
        if _snapshot_doc is not None:
            self._persist_state_doc(_snapshot_doc)

    def record_error(self, provider: str, key_name: str) -> None:
        _snapshot_doc = None
        with self._lock:
            key_health_record = self._records.get((provider.lower(), key_name))
            if key_health_record is not None:
                key_health_record.errors += 1
                if self.state_path is not None:
                    _snapshot_doc = self.export_bejson_105a_state()
        if _snapshot_doc is not None:
            self._persist_state_doc(_snapshot_doc)

    def mark_rate_limited(
        self,
        provider: str,
        key_name: str,
        cooldown_override: Optional[float] = None,
    ) -> None:
        duration = cooldown_override if cooldown_override is not None else self.cooldown_seconds
        with self._lock:
            key_health_record = self._records.get((provider.lower(), key_name))
            if key_health_record is not None:
                key_health_record.rate_limits += 1
                _LOGGER_INSTANCE.warning("Key '%s' (%s) rate limited; cooldown %.0fs.", key_name, provider, duration)
                key_health_record.cooldown_until_epoch = time.time() + duration
                self._maybe_save_state()

    def quarantine_key(self, provider: str, key_name: str) -> None:
        """Permanently skip a key for this session/state after HTTP 401/403 auth failure."""
        with self._lock:
            key_health_record = self._records.get((provider.lower(), key_name))
            if key_health_record is not None:
                key_health_record.errors += 1
                key_health_record.quarantined = True
                _LOGGER_INSTANCE.warning("Key '%s' (%s) quarantined after auth failure.", key_name, provider)
                self._maybe_save_state()

    def get_stats(self, provider: Optional[str] = None) -> List[Dict[str, Any]]:
        now_epoch = time.time()
        with self._lock:
            stats_records_list = []
            for key_health_record in self._records.values():
                if provider and key_health_record.provider != provider.lower():
                    continue
                stats_records_list.append(
                    {
                        "provider": key_health_record.provider,
                        "key_name": key_health_record.key_name,
                        "masked_key": key_health_record.masked_key,
                        "uses": key_health_record.uses,
                        "successes": key_health_record.successes,
                        "rate_limits": key_health_record.rate_limits,
                        "errors": key_health_record.errors,
                        "quarantined": key_health_record.quarantined,
                        "last_used_epoch": key_health_record.last_used_epoch,
                        "in_cooldown": now_epoch < key_health_record.cooldown_until_epoch,
                        "flags": list(key_health_record.flags),
                    }
                )
            return stats_records_list

    _STATE_FIELDS = (
        ("provider", "string"), ("key_name", "string"), ("masked_key", "string"),
        ("uses", "integer"), ("successes", "integer"), ("rate_limits", "integer"),
        ("errors", "integer"), ("quarantined", "boolean"), ("cooldown_until_epoch", "number"),
        ("flags", "string"),
    )

    def export_bejson_105a_state(self) -> Dict[str, Any]:
        """Export masked rotation telemetry as a Format 105a BEJSON document built through Core."""
        state_document = core_new_document("105a", "AIKeyRotationState", self._STATE_FIELDS)
        for key_health_record in self._records.values():
            core_add_record(state_document, {
                "provider": key_health_record.provider,
                "key_name": key_health_record.key_name,
                "masked_key": key_health_record.masked_key,
                "uses": key_health_record.uses,
                "successes": key_health_record.successes,
                "rate_limits": key_health_record.rate_limits,
                "errors": key_health_record.errors,
                "quarantined": key_health_record.quarantined,
                "cooldown_until_epoch": float(key_health_record.cooldown_until_epoch),
                "flags": ",".join(key_health_record.flags),
            })
        return state_document

    def _persist_state_doc(self, state_doc: Dict[str, Any]) -> None:
        if self.state_path is None:
            return
        with core_pid_lock(self.state_path, timeout_seconds=5):
            core_save(self.state_path, state_doc)

    def _maybe_save_state(self) -> None:
        if self.state_path is None:
            return
        self._persist_state_doc(self.export_bejson_105a_state())

    def _load_state(self, path: Path) -> None:
        try:
            serialized_state_document = core_load(path)
        except AIException as state_load_exception:
            _LOGGER_INSTANCE.warning("Key rotation state unreadable (%s); preserving and starting fresh.", state_load_exception)
            core_quarantine(path, state_load_exception)
            return
        for state_row_field_map in core_rows_as_dicts(serialized_state_document):
            target_provider_name = str(state_row_field_map.get("provider") or "")
            target_key_identifier_name = str(state_row_field_map.get("key_name") or "")
            if not target_provider_name or not target_key_identifier_name:
                continue
            self._records[(target_provider_name, target_key_identifier_name)] = KeyHealthRecord(
                provider=target_provider_name,
                key_name=target_key_identifier_name,
                masked_key=str(state_row_field_map.get("masked_key") or "***"),
                uses=int(state_row_field_map.get("uses") or 0),
                successes=int(state_row_field_map.get("successes") or 0),
                rate_limits=int(state_row_field_map.get("rate_limits") or 0),
                errors=int(state_row_field_map.get("errors") or 0),
                quarantined=bool(state_row_field_map.get("quarantined") or False),
                cooldown_until_epoch=float(state_row_field_map.get("cooldown_until_epoch") or 0.0),
                flags=_normalize_flags_tuple(state_row_field_map.get("flags")),
            )

"""
Library:         lib_bejson_AI_Core_session_logger.py
Family:          AI_Core
Module Purpose:  Tier 2 Physical BEJSON 105a Session Chat Logger & Post-Dispatch Extension Parser.
                 Logs chat turns to history/<profile>/<session>/<yy-mm-dd>_.bejson (per-profile)
                 or history/<session>/<yy-mm-dd>_.bejson (global) using Core locking & atomic writes.
Architecture:    BEJSON 105a Integrity Era (ResilientPIDLock + bejson_core_add_record_105 + atomic_write).
Version:         1.0.0
Release_Version: 320
Date:            2026-12-05
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
License:         PolyForm-Noncommercial-1.0.0
RELATIONAL_ID:   c7b9e312-4a56-48d2-9f1c-82a3b4c5d6e7
"""
from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_CURRENT_MODULE_DIR = Path(__file__).resolve().parent
if str(_CURRENT_MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(_CURRENT_MODULE_DIR))

from lib_bejson_AI_Core_core_bridge import (  # noqa: E402
    core_add_record,
    core_atomic_write_json,
    core_define_field,
    core_field_map,
    core_load_json,
    core_lock,
    core_validate,
)
from lib_bejson_AI_Core_extension_parser import BaseExtensionModuleParser  # noqa: E402
from lib_bejson_AI_Core_local_guard import redact_secrets  # noqa: E402

VERSION = "1.0.0"

LOGGER = logging.getLogger("lib_bejson_AI_Core_session_logger")

CHAT_LOG_RECORDS_TYPE = ["Chat_Session_Log"]
CHAT_LOG_SCHEMA_FIELDS = (
    ("session_id", "string"),
    ("profile", "string"),
    ("sent", "string"),
    ("received", "string"),
    ("token_usage", "string"),
    ("timestamp", "string"),
    ("debug_errors", "string"),
    ("debug_log", "string"),
    ("tool_calls", "string"),
)

_SAFE_SEGMENT_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_path_segment(raw_value: Optional[str], fallback: str = "default") -> str:
    """Sanitize a profile slug or session identifier into a safe single path segment."""
    cleaned_value = str(raw_value or "").strip()
    if not cleaned_value:
        return fallback
    cleaned_value = _SAFE_SEGMENT_RE.sub("_", cleaned_value)
    cleaned_value = re.sub(r"_+", "_", cleaned_value).strip("._-")
    if not cleaned_value or cleaned_value in (".", ".."):
        return fallback
    return cleaned_value[:96]


def profile_slug_from_filename(profile_filename: Optional[str]) -> str:
    """Derive a clean profile folder slug from a profile filename (e.g. default.105.bejson -> default)."""
    raw_name = str(profile_filename or "").strip()
    if not raw_name:
        return "default"
    for suffix_token in (".105a.bejson", ".105.bejson", ".105a.bejson", ".104.bejson", ".bejson"):
        if raw_name.lower().endswith(suffix_token):
            raw_name = raw_name[: -len(suffix_token)]
            break
    return sanitize_path_segment(raw_name, fallback="default")


def resolve_session_dir(
    history_root: Path,
    session_id: str,
    profile_filename: Optional[str] = None,
    per_profile: bool = True,
) -> Path:
    """Resolve physical session directory: history/<profile>/<session> or history/<session>."""
    root_path = Path(history_root)
    safe_session = sanitize_path_segment(session_id, fallback="default")
    if per_profile:
        safe_profile = profile_slug_from_filename(profile_filename)
        return root_path / safe_profile / safe_session
    return root_path / safe_session


def resolve_session_log_path(
    history_root: Path,
    session_id: str,
    profile_filename: Optional[str] = None,
    per_profile: bool = True,
    started_date_str: Optional[str] = None,
) -> Path:
    """
    Resolve the session's BEJSON 105a log file path:
      - Per-profile: history/<profile>/<session>/<yy-mm-dd>_.bejson
      - Global:      history/<session>/<yy-mm-dd>_.bejson
    Reuses the earliest existing *_.bejson file in the session folder so a session
    that spans midnight continues writing to its start-date file.
    """
    session_dir = resolve_session_dir(
        history_root,
        session_id=session_id,
        profile_filename=profile_filename,
        per_profile=per_profile,
    )
    if session_dir.is_dir():
        existing_files = sorted(session_dir.glob("*_.bejson"))
        if existing_files:
            return existing_files[0]
    target_date = started_date_str or datetime.now().strftime("%y-%m-%d")
    safe_date = sanitize_path_segment(target_date, fallback=datetime.now().strftime("%y-%m-%d"))
    return session_dir / f"{safe_date}_.bejson"


def create_session_chat_log_document(
    session_id: str,
    started_date: str,
    session_scope: str = "profile",
    profile_slug: str = "default",
) -> Dict[str, Any]:
    """Create a new BEJSON 105a session chat log document with canonical field UUIDs."""
    document_dict: Dict[str, Any] = {
        "Format": "BEJSON",
        "Format_Version": "105a",
        "Format_Creator": "Elton Boehnen",
        "Records_Type": list(CHAT_LOG_RECORDS_TYPE),
        "Session_Scope": session_scope,
        "Profile_Slug": profile_slug if session_scope == "profile" else "",
        "Session_Id": session_id,
        "Started_Date": started_date,
        "Fields": [],
        "Values": [],
    }
    for field_name, field_type in CHAT_LOG_SCHEMA_FIELDS:
        core_define_field(document_dict, field_name, field_type)
    return document_dict


def _serialize_structured_field(raw_value: Any, fallback_value: Any) -> str:
    """Serialize token_usage, tool_calls, or debug_log deterministically with secret redaction."""
    normalized_value = raw_value if raw_value is not None else fallback_value
    if isinstance(normalized_value, str):
        return redact_secrets(normalized_value.strip())
    try:
        serialized_json = json.dumps(normalized_value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        serialized_json = json.dumps(fallback_value, ensure_ascii=False)
    return redact_secrets(serialized_json)


def _infer_scope_from_doc_and_path(
    document_dict: Dict[str, Any],
    file_path: Path,
    history_root: Path,
) -> Dict[str, str]:
    """Resolve session_scope, profile_slug, session_id, and started_date from header + path."""
    header_scope = str(document_dict.get("Session_Scope") or "").strip().lower()
    header_profile = str(document_dict.get("Profile_Slug") or "").strip()
    header_session = str(document_dict.get("Session_Id") or "").strip()
    header_started = str(document_dict.get("Started_Date") or "").strip()

    try:
        rel_parts = file_path.relative_to(history_root).parts
    except ValueError:
        rel_parts = ()

    if not header_scope:
        if len(rel_parts) >= 3:
            header_scope = "profile"
            header_profile = header_profile or rel_parts[0]
            header_session = header_session or rel_parts[1]
        else:
            header_scope = "global"
            header_profile = ""
            header_session = header_session or (rel_parts[0] if len(rel_parts) >= 2 else "default")

    if not header_started:
        stem_name = file_path.name
        if stem_name.endswith("_.bejson"):
            header_started = stem_name[: -len("_.bejson")]

    scope_key = f"profile:{header_profile}" if header_scope == "profile" and header_profile else "global"
    return {
        "scope_key": scope_key,
        "session_scope": header_scope or "global",
        "profile_slug": header_profile if header_scope == "profile" else "",
        "session_id": header_session or "default",
        "started_date": header_started,
    }


def append_session_chat_log(
    history_root: Path,
    *,
    session_id: str,
    sent: str,
    received: str = "",
    token_usage: Any = None,
    debug_errors: str = "",
    debug_log: Any = None,
    debug_enabled: bool = False,
    tool_calls: Any = None,
    profile_filename: Optional[str] = None,
    per_profile: bool = True,
    started_date_str: Optional[str] = None,
    timestamp_str: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Append one chat turn record to the physical BEJSON 105a session file using
    ResilientPIDLock, O(1) field mapping, strict 105 integrity checks, and atomic writes.
    Populates `debug_log` only when `debug_enabled` is True.
    """
    history_root_path = Path(history_root)
    safe_session = sanitize_path_segment(session_id, fallback="default")
    safe_profile = profile_slug_from_filename(profile_filename)
    session_scope = "profile" if per_profile else "global"

    log_file_path = resolve_session_log_path(
        history_root_path,
        session_id=safe_session,
        profile_filename=profile_filename,
        per_profile=per_profile,
        started_date_str=started_date_str,
    )
    log_file_path.parent.mkdir(parents=True, exist_ok=True)
    started_date = (
        log_file_path.name[: -len("_.bejson")]
        if log_file_path.name.endswith("_.bejson")
        else (started_date_str or datetime.now().strftime("%y-%m-%d"))
    )

    utc_now_iso = timestamp_str or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    debug_log_serialized = ""
    if debug_enabled and debug_log is not None and debug_log != "":
        debug_log_serialized = _serialize_structured_field(debug_log, {})

    record_payload = {
        "session_id": safe_session,
        "profile": safe_profile,
        "sent": redact_secrets(str(sent or "")),
        "received": redact_secrets(str(received or "")),
        "token_usage": _serialize_structured_field(token_usage, {}),
        "timestamp": utc_now_iso,
        "debug_errors": redact_secrets(str(debug_errors or "")),
        "debug_log": debug_log_serialized,
        "tool_calls": _serialize_structured_field(tool_calls, []),
    }

    lock_file_path = log_file_path.with_suffix(".bejson.lock")
    with core_lock(lock_file_path, timeout_seconds=5):
        if log_file_path.is_file():
            loaded_document = core_load_json(str(log_file_path))
            if not isinstance(loaded_document, dict):
                raise ValueError(f"Unable to load existing BEJSON session log: {log_file_path}")
            document_dict = loaded_document
            existing_names = {
                str(field_definition_dict.get("name") or "")
                for field_definition_dict in document_dict.get("Fields", [])
                if isinstance(field_definition_dict, dict)
            }
            for field_name, field_type in CHAT_LOG_SCHEMA_FIELDS:
                if field_name not in existing_names:
                    core_define_field(document_dict, field_name, field_type)
        else:
            document_dict = create_session_chat_log_document(
                session_id=safe_session,
                started_date=started_date,
                session_scope=session_scope,
                profile_slug=safe_profile,
            )

        record_values_by_name = {
            str(field_definition_dict.get("name") or ""): record_payload.get(str(field_definition_dict.get("name") or ""), "")
            for field_definition_dict in document_dict.get("Fields", [])
            if isinstance(field_definition_dict, dict)
        }
        record_uuid = core_add_record(document_dict, record_values_by_name)
        validation_errors = core_validate(document_dict)
        if validation_errors:
            raise ValueError(f"Session chat log failed BEJSON validation: {validation_errors}")
        core_atomic_write_json(log_file_path, document_dict)

    return {
        "record_uuid": record_uuid,
        "file_path": str(log_file_path),
        "started_date": started_date,
        "scope_key": f"profile:{safe_profile}" if per_profile else "global",
        "session_scope": session_scope,
        "profile_slug": safe_profile,
        "session_id": safe_session,
        "timestamp": utc_now_iso,
    }


def _iter_history_log_files(history_root: Path) -> List[Path]:
    """Discover all physical *_.bejson session log files under history_root."""
    root_path = Path(history_root)
    if not root_path.is_dir():
        return []
    return sorted(root_path.rglob("*_.bejson"))


def _read_doc_safely(file_path: Path) -> Optional[Dict[str, Any]]:
    try:
        parsed_doc = core_load_json(str(file_path))
        if isinstance(parsed_doc, dict) and isinstance(parsed_doc.get("Values"), list):
            return parsed_doc
    except Exception as exc:
        LOGGER.warning("Failed to read session log %s: %s", file_path, exc)
    return None


def list_history_scopes(history_root: Path) -> List[Dict[str, str]]:
    """List available history scopes ('profile:<slug>' and/or 'global') found on disk."""
    root_path = Path(history_root)
    scopes_map: Dict[str, Dict[str, str]] = {}
    for file_path in _iter_history_log_files(root_path):
        doc_dict = _read_doc_safely(file_path)
        if doc_dict is None:
            continue
        scope_meta = _infer_scope_from_doc_and_path(doc_dict, file_path, root_path)
        scope_key = scope_meta["scope_key"]
        if scope_key not in scopes_map:
            scope_label = (
                f"Profile: {scope_meta['profile_slug']}"
                if scope_meta["session_scope"] == "profile" and scope_meta["profile_slug"]
                else "Global Sessions"
            )
            scopes_map[scope_key] = {
                "scope": scope_key,
                "label": scope_label,
                "session_scope": scope_meta["session_scope"],
                "profile_slug": scope_meta["profile_slug"],
            }
    return sorted(
        scopes_map.values(),
        key=lambda scope_entry_dict: (scope_entry_dict["scope"] != "global", scope_entry_dict["scope"]),
    )


def list_history_sessions(history_root: Path, scope: Optional[str] = None) -> List[Dict[str, Any]]:
    """List physical session log files, optionally filtered by scope ('global' or 'profile:<slug>')."""
    root_path = Path(history_root)
    sessions_list: List[Dict[str, Any]] = []
    for file_path in _iter_history_log_files(root_path):
        doc_dict = _read_doc_safely(file_path)
        if doc_dict is None:
            continue
        scope_meta = _infer_scope_from_doc_and_path(doc_dict, file_path, root_path)
        if scope and scope_meta["scope_key"] != scope:
            continue
        field_map = core_field_map(doc_dict)
        ts_index = field_map.get("timestamp")
        table_rows = doc_dict.get("Values", [])
        latest_ts = ""
        if ts_index is not None and table_rows:
            last_row = table_rows[-1]
            latest_ts = str(last_row[ts_index] or "") if len(last_row) > ts_index else ""
        sessions_list.append({
            "session_id": scope_meta["session_id"],
            "scope": scope_meta["scope_key"],
            "session_scope": scope_meta["session_scope"],
            "profile_slug": scope_meta["profile_slug"],
            "started_date": scope_meta["started_date"],
            "entry_count": len(table_rows),
            "latest_timestamp": latest_ts,
            "file_path": str(file_path),
            "_mtime": file_path.stat().st_mtime if file_path.exists() else 0.0,
        })
    sessions_list.sort(
        key=lambda session_entry_dict: (session_entry_dict["latest_timestamp"], session_entry_dict["_mtime"]),
        reverse=True,
    )
    for session_entry_dict in sessions_list:
        session_entry_dict.pop("_mtime", None)
    return sessions_list


def read_session_chat_logs(
    history_root: Path,
    *,
    session_id: Optional[str] = None,
    scope: Optional[str] = None,
    profile_filename: Optional[str] = None,
    per_profile: Optional[bool] = None,
) -> List[Dict[str, Any]]:
    """
    Read BEJSON 105a session chat log records using O(1) field mapping,
    optionally filtered by scope and/or session_id.
    """
    root_path = Path(history_root)
    resolved_scope = scope
    if not resolved_scope and per_profile is not None:
        resolved_scope = f"profile:{profile_slug_from_filename(profile_filename)}" if per_profile else "global"

    safe_target_session = sanitize_path_segment(session_id) if session_id else None
    collected_entries: List[Dict[str, Any]] = []

    for file_path in _iter_history_log_files(root_path):
        doc_dict = _read_doc_safely(file_path)
        if doc_dict is None:
            continue
        scope_meta = _infer_scope_from_doc_and_path(doc_dict, file_path, root_path)
        if resolved_scope and scope_meta["scope_key"] != resolved_scope:
            continue
        if safe_target_session and scope_meta["session_id"] != safe_target_session:
            continue

        field_map = core_field_map(doc_dict)
        uuid_index = field_map.get("record_uuid", 0)
        for table_row_record in doc_dict.get("Values", []):
            if not isinstance(table_row_record, list):
                continue
            entry_dict: Dict[str, Any] = {
                "record_uuid": table_row_record[uuid_index] if len(table_row_record) > uuid_index else "",
                "scope": scope_meta["scope_key"],
                "session_scope": scope_meta["session_scope"],
                "profile_slug": scope_meta["profile_slug"],
                "started_date": scope_meta["started_date"],
                "file_path": str(file_path),
            }
            for field_name, _ in CHAT_LOG_SCHEMA_FIELDS:
                col_index = field_map.get(field_name)
                entry_dict[field_name] = (
                    table_row_record[col_index]
                    if col_index is not None and len(table_row_record) > col_index
                    else ""
                )
            if not entry_dict.get("session_id"):
                entry_dict["session_id"] = scope_meta["session_id"]
            collected_entries.append(entry_dict)

    collected_entries.sort(key=lambda log_entry_dict: str(log_entry_dict.get("timestamp") or ""))
    return collected_entries


class SessionLogExtensionParser(BaseExtensionModuleParser):
    """
    Tier 2 AI_Core Extension Parser hook that persists completed turns to the
    physical BEJSON 105a session logger after outbound postprocessing.
    """

    extension_module_name: str = "session_log_extension"

    def __init__(self, history_root: Optional[Path] = None) -> None:
        self.history_root: Optional[Path] = Path(history_root) if history_root else None

    def parse_extension_pre(
        self,
        incoming_request_payload_dict: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Pass inbound payload through untouched."""
        return incoming_request_payload_dict

    def parse_extension_post(
        self,
        incoming_response_envelope_dict: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Persist response turn when `_session_log_context` is attached to the envelope."""
        log_context = incoming_response_envelope_dict.get("_session_log_context")
        if not isinstance(log_context, dict):
            return incoming_response_envelope_dict
        target_root = Path(log_context.get("history_root") or self.history_root or Path("history"))
        try:
            log_result = append_session_chat_log(
                target_root,
                session_id=str(log_context.get("session_id") or "default"),
                sent=str(log_context.get("sent") or ""),
                received=str(incoming_response_envelope_dict.get("text") or ""),
                token_usage=incoming_response_envelope_dict.get("usage") or {},
                debug_errors=str(log_context.get("debug_errors") or ""),
                debug_log=log_context.get("debug_log"),
                debug_enabled=bool(log_context.get("debug_enabled", False)),
                tool_calls=incoming_response_envelope_dict.get("tool_calls") or [],
                profile_filename=log_context.get("profile_filename"),
                per_profile=bool(log_context.get("per_profile", True)),
            )
            incoming_response_envelope_dict["_session_log_result"] = log_result
        except Exception as exc:
            LOGGER.warning("SessionLogExtensionParser failed to log turn: %s", exc)
        return incoming_response_envelope_dict

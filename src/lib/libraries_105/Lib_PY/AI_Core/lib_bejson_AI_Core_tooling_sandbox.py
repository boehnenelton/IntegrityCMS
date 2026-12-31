"""
Library:         lib_bejson_AI_Core_tooling_sandbox.py
Family:          AI_Core
Module Purpose:  Tier 2 Boolean-Gated Mediated Sandbox Tooling, On-Demand Context/Meta Tooling,
                 Composite Tooling Aggregator, and Per-Session Sibling Tool Output Logger (105a).
Architecture:    BEJSON 105 Multi-AI Gateway (Tier 2: Model Features & Gates).
                 Uses exclusively lib_bejson_AI_Core_core_bridge for all BEJSON I/O (never imports Core directly)
                 and lib_bejson_AI_Core_local_guard for SSRF/secret redaction.
Version:         1.0.0
Release_Version: 350
Date:            2026-12-08
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
License:         PolyForm-Noncommercial-1.0.0
RELATIONAL_ID:   e8a9c41f-7b23-4d61-9f32-11c4b8e72a05
"""
from __future__ import annotations

import html
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import uuid
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional, Sequence

_CURRENT_MODULE_DIR = Path(__file__).resolve().parent
if str(_CURRENT_MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(_CURRENT_MODULE_DIR))

from lib_bejson_AI_Core_context_files import (  # noqa: E402
    ai_attachment_files_list,
    ai_attachment_files_read,
    ai_context_files_list,
    ai_context_files_read,
)
from lib_bejson_AI_Core_core_bridge import (  # noqa: E402
    core_add_record,
    core_load,
    core_load_json,
    core_lock,
    core_new_document,
    core_rows_as_dicts,
    core_save,
    core_validate,
    core_write_text_file,
)
from lib_bejson_AI_Core_local_guard import (  # noqa: E402
    LocalGuardError,
    redact_secrets,
    safe_fetch_text,
)
from lib_bejson_AI_Core_session_logger import (  # noqa: E402
    profile_slug_from_filename,
    read_session_chat_logs,
    resolve_session_dir,
)
from lib_bejson_AI_Core_tooling_base import BaseToolingSystem  # noqa: E402
from lib_bejson_AI_Core_tooling_registry import AIGlobalConfigManager, ToolingRegistry  # noqa: E402

VERSION = "1.0.0"
_LOGGER = logging.getLogger("lib_bejson_AI_Core_tooling_sandbox")

SandboxZone = Literal["inbox", "workspace", "outbox"]
AccessMode = Literal["read", "write", "delete"]

SANDBOX_ZONES = ("inbox", "workspace", "outbox")
ZONE_PERMISSIONS: Dict[str, frozenset[str]] = {
    "inbox": frozenset({"read"}),
    "workspace": frozenset({"read", "write", "delete"}),
    "outbox": frozenset({"read", "write"}),
}
DENIED_SECRET_NAME_TOKENS = (".env", "secret", "secureenv", "id_rsa", ".pem", ".key")

SANDBOX_AUDIT_FIELDS = (
    ("timestamp", "string"),
    ("tool_name", "string"),
    ("zone", "string"),
    ("rel_path", "string"),
    ("action", "string"),
    ("status", "string"),
    ("detail", "string"),
)

TOOL_SESSION_OUTPUT_FIELDS = (
    ("session_id", "string"),
    ("profile", "string"),
    ("interaction_id", "string"),
    ("turn", "integer"),
    ("call_id", "string"),
    ("tool_name", "string"),
    ("arguments_json", "string"),
    ("result_output", "string"),
    ("is_error", "boolean"),
    ("timestamp", "string"),
)


class SandboxGuardError(ValueError):
    """Raised when a sandbox tool requests a disallowed path, zone, symlink, or quota violation."""


class SandboxGuard:
    """
    Path, symlink, zone, quota, and subprocess containment barrier for Chat105/sandbox/.
    The host user has full OS access to sandbox/{inbox,workspace,outbox}/ while the AI
    interacts exclusively through jailed tool handlers validated by this guard.
    """

    def __init__(
        self,
        sandbox_root: Path,
        *,
        max_read_bytes: int = 65_536,
        max_write_bytes: int = 524_288,
        max_total_bytes: int = 50 * 1024 * 1024,
        max_audit_rows: int = 500,
    ) -> None:
        self.sandbox_root: Path = Path(sandbox_root).resolve()
        self.max_read_bytes: int = int(max_read_bytes)
        self.max_write_bytes: int = int(max_write_bytes)
        self.max_total_bytes: int = int(max_total_bytes)
        self.max_audit_rows: int = max(1, int(max_audit_rows))
        self.audit_log_path: Path = self.sandbox_root / "audit.105a.bejson"
        self.ensure_layout()

    def ensure_layout(self) -> None:
        """Create sandbox/{inbox,workspace,outbox}/ and root .nomedia if missing."""
        self.sandbox_root.mkdir(parents=True, exist_ok=True)
        for zone_name in SANDBOX_ZONES:
            (self.sandbox_root / zone_name).mkdir(parents=True, exist_ok=True)
        nomedia_path = self.sandbox_root / ".nomedia"
        if not nomedia_path.exists():
            try:
                core_write_text_file(nomedia_path, "")
            except OSError:
                pass

    def resolve_zone_root(self, zone: str) -> Path:
        clean_zone = str(zone or "").strip().lower()
        if clean_zone not in ZONE_PERMISSIONS:
            raise SandboxGuardError(f"Unknown sandbox zone '{zone}'. Allowed: {', '.join(SANDBOX_ZONES)}.")
        return (self.sandbox_root / clean_zone).resolve()

    def resolve_zone_path(self, zone: str, relative_path: str, mode: AccessMode) -> Path:
        clean_zone = str(zone or "").strip().lower()
        if clean_zone not in ZONE_PERMISSIONS or mode not in ZONE_PERMISSIONS[clean_zone]:
            raise SandboxGuardError(f"Operation '{mode}' is forbidden in zone '{clean_zone}'.")

        raw_clean = str(relative_path or "").strip()
        if not raw_clean or "\x00" in raw_clean or raw_clean.startswith(("/", "\\")):
            raise SandboxGuardError("Relative path required; absolute paths and null bytes are rejected.")
        if len(raw_clean) > 240:
            raise SandboxGuardError("Relative path exceeds 240-character limit.")

        normalized_rel = raw_clean.replace("\\", "/")
        rel_obj = Path(normalized_rel)
        if rel_obj.is_absolute() or any(part in ("..", "") for part in rel_obj.parts):
            raise SandboxGuardError("Parent directory traversal ('..') is forbidden.")
        if len(rel_obj.parts) > 8:
            raise SandboxGuardError("Path nesting exceeds maximum depth (8).")

        lower_name = rel_obj.name.lower()
        if any(token in lower_name for token in DENIED_SECRET_NAME_TOKENS):
            raise SandboxGuardError(f"Filename '{rel_obj.name}' matches a protected secret pattern.")

        zone_root = self.resolve_zone_root(clean_zone)
        probe_path = zone_root
        for segment in rel_obj.parts:
            probe_path = probe_path / segment
            if probe_path.exists() and probe_path.is_symlink():
                raise SandboxGuardError("Symlinks are forbidden inside the sandbox.")

        resolved_target = (zone_root / rel_obj).resolve()
        try:
            is_inside = resolved_target.is_relative_to(zone_root)
        except AttributeError:
            is_inside = zone_root == resolved_target or zone_root in resolved_target.parents
        if not is_inside or resolved_target == zone_root:
            raise SandboxGuardError("Resolved path escapes the assigned sandbox zone.")
        return resolved_target

    def total_used_bytes(self) -> int:
        total = 0
        for zone_name in SANDBOX_ZONES:
            zone_dir = self.sandbox_root / zone_name
            if not zone_dir.exists():
                continue
            for item in zone_dir.rglob("*"):
                if item.is_file() and not item.is_symlink():
                    try:
                        total += item.stat().st_size
                    except OSError:
                        pass
        return total

    _FAIL_CLOSED_ACTIONS = frozenset({"WRITE", "DELETE", "EXEC"})

    def record_audit(
        self,
        tool_name: str,
        zone: str,
        rel_path: str,
        action: str,
        status: str,
        detail: str = "",
        *,
        fail_closed: Optional[bool] = None,
    ) -> None:
        """Append an auditable BEJSON 105a record to sandbox/audit.105a.bejson via core_bridge."""
        strict = str(action).upper() in self._FAIL_CLOSED_ACTIONS if fail_closed is None else bool(fail_closed)
        try:
            with core_lock(self.audit_log_path):
                if self.audit_log_path.is_file():
                    doc = core_load(self.audit_log_path)
                    if len(doc.get("Values", [])) >= self.max_audit_rows:
                        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                        archive_name = f"audit_archive_{stamp}_{uuid.uuid4().hex[:8]}.105a.bejson"
                        self.audit_log_path.replace(self.sandbox_root / archive_name)
                        doc = core_new_document("105a", "Sandbox_Audit_Log", SANDBOX_AUDIT_FIELDS)
                else:
                    doc = core_new_document("105a", "Sandbox_Audit_Log", SANDBOX_AUDIT_FIELDS)
                core_add_record(doc, {
                    "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "tool_name": str(tool_name)[:64],
                    "zone": str(zone)[:32],
                    "rel_path": str(rel_path)[:240],
                    "action": str(action)[:32],
                    "status": str(status)[:32],
                    "detail": redact_secrets(detail, 400),
                })
                core_save(self.audit_log_path, doc)
        except Exception as exc:
            _LOGGER.error(
                "Sandbox audit log append failed action=%s tool=%s strict=%s: %s",
                action,
                tool_name,
                strict,
                exc,
            )
            if strict:
                raise SandboxGuardError(
                    f"Security audit trail failure ({type(exc).__name__}); sandbox action blocked."
                ) from exc

    def list_zone_files(self, zone: Optional[str] = None, *, limit: int = 2000) -> List[Dict[str, Any]]:
        target_zones = [zone] if zone else list(SANDBOX_ZONES)
        max_items = max(1, int(limit))
        entries: List[Dict[str, Any]] = []
        for zone_name in target_zones:
            if len(entries) >= max_items:
                break
            zone_root = self.resolve_zone_root(zone_name)
            for root_dir, dirnames, filenames in os.walk(zone_root, followlinks=False):
                dirnames[:] = sorted(d for d in dirnames if not (Path(root_dir) / d).is_symlink())
                for filename in sorted(filenames):
                    if len(entries) >= max_items:
                        return entries
                    item = Path(root_dir) / filename
                    if item.is_symlink() or not item.is_file():
                        continue
                    try:
                        rel_str = item.relative_to(zone_root).as_posix()
                        entries.append({
                            "zone": zone_name,
                            "path": rel_str,
                            "size_bytes": item.stat().st_size,
                        })
                    except OSError:
                        continue
        return entries


# ─── Per-Session Sibling Tool Output Logger (Related to Chat Logs, NOT Merged) ─
def resolve_session_tool_log_path(
    history_root: Path,
    session_id: str,
    profile_filename: Optional[str] = None,
    per_profile: bool = True,
) -> Path:
    """
    Resolve sibling BEJSON 105a tool output log path inside the session directory:
      - Per-profile: history/<profile>/<session>/<yy-mm-dd>_tool_output.105a.bejson
      - Global:      history/<session>/<yy-mm-dd>_tool_output.105a.bejson
    Kept separate from <yy-mm-dd>_.bejson (Chat_Session_Log) so tool output is tied to
    the session without being merged into chat transcript records.
    """
    session_dir = resolve_session_dir(
        history_root,
        session_id=session_id,
        profile_filename=profile_filename,
        per_profile=per_profile,
    )
    session_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(session_dir.glob("*_tool_output.105a.bejson"))
    if existing:
        return existing[0]
    date_prefix = datetime.now(timezone.utc).strftime("%y-%m-%d")
    return session_dir / f"{date_prefix}_tool_output.105a.bejson"


def append_session_tool_output_log(
    history_root: Path,
    *,
    session_id: str,
    tool_calls: Sequence[Dict[str, Any]],
    interaction_id: str = "",
    profile_filename: Optional[str] = None,
    per_profile: bool = True,
) -> Optional[Path]:
    """Append executed tool call outputs to the session's dedicated sibling 105a log file."""
    if not tool_calls:
        return None
    target_path = resolve_session_tool_log_path(
        history_root,
        session_id=session_id,
        profile_filename=profile_filename,
        per_profile=per_profile,
    )
    profile_slug = profile_slug_from_filename(profile_filename) if per_profile else "global"
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with core_lock(target_path):
        if target_path.is_file():
            doc = core_load(target_path)
        else:
            doc = core_new_document("105a", "Tool_Session_Output_Log", TOOL_SESSION_OUTPUT_FIELDS)
        for call_entry in tool_calls:
            if not isinstance(call_entry, dict):
                continue
            raw_output = call_entry.get("result_output") or call_entry.get("result_preview") or ""
            args_payload = call_entry.get("arguments", {})
            core_add_record(doc, {
                "session_id": str(session_id),
                "profile": profile_slug,
                "interaction_id": str(interaction_id or ""),
                "turn": int(call_entry.get("turn", 1) or 1),
                "call_id": str(call_entry.get("call_id", "")),
                "tool_name": str(call_entry.get("name", "")),
                "arguments_json": redact_secrets(json.dumps(args_payload, ensure_ascii=False, default=str), 4000),
                "result_output": redact_secrets(str(raw_output), 16000),
                "is_error": bool(call_entry.get("is_error", False)),
                "timestamp": now_iso,
            })
        core_save(target_path, doc)
    return target_path


def read_session_tool_output_logs(
    history_root: Path,
    *,
    session_id: str,
    profile_filename: Optional[str] = None,
    per_profile: bool = True,
) -> List[Dict[str, Any]]:
    """Read all tool output records for a given session from its sibling *_tool_output.105a.bejson file."""
    session_dir = resolve_session_dir(
        history_root,
        session_id=session_id,
        profile_filename=profile_filename,
        per_profile=per_profile,
    )
    if not session_dir.is_dir():
        return []
    records: List[Dict[str, Any]] = []
    for log_file in sorted(session_dir.glob("*_tool_output.105a.bejson")):
        try:
            doc = core_load(log_file)
            records.extend(core_rows_as_dicts(doc))
        except Exception as exc:
            _LOGGER.warning("Skipping unreadable tool output log %s: %s", log_file, exc)
    return records


# ─── SandboxToolingSystem (BaseToolingSystem) ─────────────────────────────────
class SandboxToolingSystem(BaseToolingSystem):
    """
    Boolean-gated Tier 2 tooling system giving the AI mediated access to Chat105/sandbox/.
    Controlled at library config level by 'sandbox_tooling_enabled' and 'sandbox_exec_enabled'.
    """

    system_name: str = "sandbox_workspace_tools"

    def __init__(
        self,
        sandbox_root: Path,
        config_manager: Optional[AIGlobalConfigManager] = None,
    ) -> None:
        self.guard: SandboxGuard = SandboxGuard(sandbox_root)
        self.config_manager: AIGlobalConfigManager = config_manager or AIGlobalConfigManager()
        self._declarations: Dict[str, Dict[str, Any]] = {}
        self._handlers: Dict[str, Callable[..., Any]] = {}
        self._register_builtin_sandbox_tools()

    def is_enabled(self) -> bool:
        return bool(self.config_manager.get_setting("sandbox_tooling_enabled", True))

    def is_exec_enabled(self) -> bool:
        return bool(self.config_manager.get_setting("sandbox_exec_enabled", False))

    def register_tool(
        self,
        tool_declaration_schema_dict: Dict[str, Any],
        tool_execution_handler_callable: Optional[Callable[..., Any]] = None,
    ) -> None:
        name = str(tool_declaration_schema_dict.get("name") or "").strip()
        if name:
            self._declarations[name] = dict(tool_declaration_schema_dict)
            if tool_execution_handler_callable is not None:
                self._handlers[name] = tool_execution_handler_callable

    def list_registered_tool_names(self) -> List[str]:
        return sorted(self._declarations.keys())

    def build_provider_tools(
        self,
        requested_tool_identifiers_list: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not self.is_enabled():
            return []
        if requested_tool_identifiers_list:
            return [
                self._declarations[name]
                for name in requested_tool_identifiers_list
                if name in self._declarations
            ]
        return list(self._declarations.values())

    def execute_tool_call(self, tool_call_invocation_payload: Dict[str, Any]) -> Dict[str, Any]:
        tool_name = str(tool_call_invocation_payload.get("name") or "").strip()
        call_id = str(tool_call_invocation_payload.get("id") or tool_call_invocation_payload.get("call_id") or "")
        raw_args = tool_call_invocation_payload.get("arguments", {})
        if isinstance(raw_args, str):
            try:
                raw_args = json.loads(raw_args)
            except Exception:
                raw_args = {}
        args = raw_args if isinstance(raw_args, dict) else {}

        if not self.is_enabled():
            return self._wrap_result(tool_name, call_id, {"ok": False, "error": "sandbox_tooling_disabled"}, is_error=True)
        handler = self._handlers.get(tool_name)
        if handler is None:
            return self._wrap_result(tool_name, call_id, {"ok": False, "error": f"Unknown sandbox tool '{tool_name}'"}, is_error=True)
        try:
            outcome = handler(args)
            return self._wrap_result(tool_name, call_id, outcome, is_error=not bool(outcome.get("ok", True)))
        except SandboxGuardError as guard_exc:
            self.guard.record_audit(tool_name, str(args.get("zone", "")), str(args.get("path", "")), "DENIED", "blocked", str(guard_exc))
            return self._wrap_result(tool_name, call_id, {"ok": False, "error": str(guard_exc)}, is_error=True)
        except Exception as exc:
            self.guard.record_audit(tool_name, str(args.get("zone", "")), str(args.get("path", "")), "ERROR", "failed", str(exc))
            return self._wrap_result(tool_name, call_id, {"ok": False, "error": redact_secrets(str(exc), 400)}, is_error=True)

    @staticmethod
    def _wrap_result(name: str, call_id: str, payload: Dict[str, Any], *, is_error: bool) -> Dict[str, Any]:
        return {
            "type": "function_result",
            "name": name,
            "call_id": call_id,
            "result": [{"type": "text", "text": redact_secrets(json.dumps(payload, ensure_ascii=False), 16000)}],
            "is_error": is_error,
        }

    def _register_builtin_sandbox_tools(self) -> None:
        self.register_tool({
            "type": "function",
            "name": "sandbox_list",
            "description": "List files inside the mediated sandbox folder (zones: inbox [read-only], workspace [read/write], outbox [deliverables]).",
            "parameters": {
                "type": "object",
                "properties": {
                    "zone": {"type": "string", "enum": ["inbox", "workspace", "outbox"], "description": "Optional zone filter."},
                },
            },
        }, self._handle_list)

        self.register_tool({
            "type": "function",
            "name": "sandbox_read",
            "description": "Read a text file from sandbox inbox/, workspace/, or outbox/ with optional 1-indexed line range.",
            "parameters": {
                "type": "object",
                "properties": {
                    "zone": {"type": "string", "enum": ["inbox", "workspace", "outbox"]},
                    "path": {"type": "string", "description": "Relative file path inside the chosen zone."},
                    "start_line": {"type": "integer", "description": "Optional 1-indexed start line."},
                    "end_line": {"type": "integer", "description": "Optional 1-indexed end line."},
                },
                "required": ["zone", "path"],
            },
        }, self._handle_read)

        self.register_tool({
            "type": "function",
            "name": "sandbox_write",
            "description": "Create or overwrite a text file inside sandbox workspace/ or outbox/ (inbox/ is read-only).",
            "parameters": {
                "type": "object",
                "properties": {
                    "zone": {"type": "string", "enum": ["workspace", "outbox"]},
                    "path": {"type": "string", "description": "Relative target path inside workspace/ or outbox/."},
                    "content": {"type": "string", "description": "UTF-8 file content to write."},
                },
                "required": ["zone", "path", "content"],
            },
        }, self._handle_write)

        self.register_tool({
            "type": "function",
            "name": "sandbox_delete",
            "description": "Delete a file inside sandbox workspace/ only.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative file path inside workspace/."},
                },
                "required": ["path"],
            },
        }, self._handle_delete)

        self.register_tool({
            "type": "function",
            "name": "sandbox_search",
            "description": "Search text files across sandbox zones for a case-insensitive substring.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Substring to search for."},
                    "zone": {"type": "string", "enum": ["inbox", "workspace", "outbox"]},
                },
                "required": ["query"],
            },
        }, self._handle_search)

        self.register_tool({
            "type": "function",
            "name": "sandbox_validate_bejson",
            "description": "Validate a BEJSON 104/105 file inside the sandbox using AI_Core's Core validator bridge.",
            "parameters": {
                "type": "object",
                "properties": {
                    "zone": {"type": "string", "enum": ["inbox", "workspace", "outbox"]},
                    "path": {"type": "string", "description": "Relative path to the BEJSON file."},
                },
                "required": ["zone", "path"],
            },
        }, self._handle_validate_bejson)

        self.register_tool({
            "type": "function",
            "name": "sandbox_run_python",
            "description": "Execute a .py script inside sandbox/workspace/ in isolated mode (-I, empty env, 10s timeout). Requires sandbox_exec_enabled=true in library config.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path to a .py file inside workspace/."},
                },
                "required": ["path"],
            },
        }, self._handle_run_python)

    def _handle_list(self, args: Dict[str, Any]) -> Dict[str, Any]:
        zone = args.get("zone")
        files = self.guard.list_zone_files(str(zone) if zone else None)
        self.guard.record_audit("sandbox_list", str(zone or "all"), "", "LIST", "ok", f"{len(files)} files")
        return {"ok": True, "files": files, "count": len(files)}

    def _handle_read(self, args: Dict[str, Any]) -> Dict[str, Any]:
        zone = str(args.get("zone") or "")
        rel_path = str(args.get("path") or "")
        target = self.guard.resolve_zone_path(zone, rel_path, "read")
        if not target.is_file():
            return {"ok": False, "error": f"File not found: {zone}/{rel_path}"}
        size = target.stat().st_size
        with target.open("rb") as _fh:
            raw_text = _fh.read(self.guard.max_read_bytes).decode("utf-8", errors="replace")
        lines = raw_text.splitlines()
        start_line = max(1, int(args.get("start_line") or 1))
        end_line = int(args.get("end_line") or len(lines))
        sliced = "\n".join(lines[start_line - 1 : max(start_line - 1, end_line)])
        self.guard.record_audit("sandbox_read", zone, rel_path, "READ", "ok", f"{len(sliced)} chars")
        return {
            "ok": True,
            "zone": zone,
            "path": rel_path,
            "size_bytes": size,
            "truncated": size > self.guard.max_read_bytes,
            "content": redact_secrets(sliced, 12000),
        }

    def _handle_write(self, args: Dict[str, Any]) -> Dict[str, Any]:
        zone = str(args.get("zone") or "")
        rel_path = str(args.get("path") or "")
        content = str(args.get("content") or "")
        encoded = content.encode("utf-8")
        if len(encoded) > self.guard.max_write_bytes:
            raise SandboxGuardError(f"Write exceeds {self.guard.max_write_bytes}-byte per-file cap.")
        if self.guard.total_used_bytes() + len(encoded) > self.guard.max_total_bytes:
            raise SandboxGuardError("Sandbox aggregate quota exceeded.")
        target = self.guard.resolve_zone_path(zone, rel_path, "write")
        self.guard.record_audit("sandbox_write", zone, rel_path, "WRITE", "pending", f"{len(encoded)} bytes", fail_closed=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.with_name(target.name + ".tmp")
        core_write_text_file(tmp_path, content)
        os.replace(tmp_path, target)
        self.guard.record_audit("sandbox_write", zone, rel_path, "WRITE", "ok", f"{len(encoded)} bytes", fail_closed=True)
        return {"ok": True, "zone": zone, "path": rel_path, "bytes_written": len(encoded)}

    def _handle_delete(self, args: Dict[str, Any]) -> Dict[str, Any]:
        rel_path = str(args.get("path") or "")
        target = self.guard.resolve_zone_path("workspace", rel_path, "delete")
        if not target.is_file():
            return {"ok": False, "error": f"File not found: workspace/{rel_path}"}
        self.guard.record_audit("sandbox_delete", "workspace", rel_path, "DELETE", "pending", "deleting", fail_closed=True)
        target.unlink()
        self.guard.record_audit("sandbox_delete", "workspace", rel_path, "DELETE", "ok", "deleted", fail_closed=True)
        return {"ok": True, "deleted": f"workspace/{rel_path}"}

    def _handle_search(self, args: Dict[str, Any]) -> Dict[str, Any]:
        query = str(args.get("query") or "").strip().lower()
        if not query:
            return {"ok": False, "error": "Search query is required."}
        zone = args.get("zone")
        files = self.guard.list_zone_files(str(zone) if zone else None)
        matches: List[Dict[str, Any]] = []
        for entry in files:
            try:
                target = self.guard.resolve_zone_path(entry["zone"], entry["path"], "read")
                with target.open("rb") as _fh:
                    text = _fh.read(self.guard.max_read_bytes).decode("utf-8", errors="replace")
                for line_no, line in enumerate(text.splitlines(), 1):
                    if query in line.lower():
                        matches.append({
                            "zone": entry["zone"],
                            "path": entry["path"],
                            "line": line_no,
                            "snippet": redact_secrets(line.strip(), 220),
                        })
                        if len(matches) >= 40:
                            break
            except Exception:
                continue
            if len(matches) >= 40:
                break
        self.guard.record_audit("sandbox_search", str(zone or "all"), query[:64], "SEARCH", "ok", f"{len(matches)} matches")
        return {"ok": True, "matches": matches, "count": len(matches)}

    def _handle_validate_bejson(self, args: Dict[str, Any]) -> Dict[str, Any]:
        zone = str(args.get("zone") or "")
        rel_path = str(args.get("path") or "")
        target = self.guard.resolve_zone_path(zone, rel_path, "read")
        if not target.is_file():
            return {"ok": False, "error": f"File not found: {zone}/{rel_path}"}
        doc = core_load_json(target)
        if not isinstance(doc, dict):
            return {"ok": True, "valid": False, "errors": ["Unreadable or non-object JSON/BEJSON document"]}
        errors = core_validate(doc)
        self.guard.record_audit("sandbox_validate_bejson", zone, rel_path, "VALIDATE", "ok" if not errors else "invalid", f"{len(errors)} errors")
        return {"ok": True, "valid": len(errors) == 0, "errors": errors[:30]}

    def _handle_run_python(self, args: Dict[str, Any]) -> Dict[str, Any]:
        if not self.is_exec_enabled():
            self.guard.record_audit("sandbox_run_python", "workspace", str(args.get("path", "")), "EXEC", "disabled", "sandbox_exec_enabled=false")
            return {"ok": False, "error": "sandbox_run_python is disabled (set sandbox_exec_enabled=true in library config)."}
        rel_path = str(args.get("path") or "")
        if not rel_path.endswith(".py"):
            raise SandboxGuardError("Only .py files inside workspace/ may be executed.")
        target = self.guard.resolve_zone_path("workspace", rel_path, "read")
        if not target.is_file():
            return {"ok": False, "error": f"Script not found: workspace/{rel_path}"}
        self.guard.record_audit("sandbox_run_python", "workspace", rel_path, "EXEC", "start", "", fail_closed=True)
        workspace_root = self.guard.resolve_zone_root("workspace")
        sandbox_tmp = Path(tempfile.gettempdir()) / "chat105_sandbox_tmp"
        sandbox_tmp.mkdir(parents=True, exist_ok=True)
        isolated_env = {
            "PYTHONDONTWRITEBYTECODE": "1",
            "TMPDIR": str(sandbox_tmp),
            "PYTHONUTF8": "1",
        }
        max_stdout_bytes = 256 * 1024
        max_stderr_bytes = 128 * 1024
        preexec = self._build_posix_limits()
        proc = subprocess.Popen(
            [sys.executable, "-I", str(target)],
            cwd=str(workspace_root),
            env=isolated_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            preexec_fn=preexec,
        )
        overflow_flag = threading.Event()
        stdout_buf = bytearray()
        stderr_buf = bytearray()

        def _drain(stream, buf: bytearray, limit: int) -> None:
            try:
                while True:
                    chunk = stream.read(4096)
                    if not chunk:
                        break
                    if len(buf) + len(chunk) > limit:
                        remaining = max(0, limit - len(buf))
                        if remaining:
                            buf.extend(chunk[:remaining])
                        overflow_flag.set()
                        try:
                            proc.kill()
                        except OSError:
                            pass
                        break
                    buf.extend(chunk)
            finally:
                try:
                    stream.close()
                except OSError:
                    pass

        t_out = threading.Thread(target=_drain, args=(proc.stdout, stdout_buf, max_stdout_bytes), daemon=True)
        t_err = threading.Thread(target=_drain, args=(proc.stderr, stderr_buf, max_stderr_bytes), daemon=True)
        t_out.start()
        t_err.start()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
            t_out.join(timeout=2)
            t_err.join(timeout=2)
            self.guard.record_audit("sandbox_run_python", "workspace", rel_path, "EXEC", "timeout", "10s ceiling")
            return {"ok": False, "error": "Execution timed out after 10 seconds."}
        t_out.join(timeout=2)
        t_err.join(timeout=2)
        stdout_text = stdout_buf.decode("utf-8", errors="replace")
        stderr_text = stderr_buf.decode("utf-8", errors="replace")
        if overflow_flag.is_set():
            self.guard.record_audit("sandbox_run_python", "workspace", rel_path, "EXEC", "output_cap", "exceeded output cap")
            return {
                "ok": False,
                "error": "Execution terminated: output exceeded sandbox capture limit.",
                "stdout": redact_secrets(stdout_text, 8000),
                "stderr": redact_secrets(stderr_text, 4000),
            }
        self.guard.record_audit("sandbox_run_python", "workspace", rel_path, "EXEC", f"rc={proc.returncode}", "")
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": redact_secrets(stdout_text, 8000),
            "stderr": redact_secrets(stderr_text, 4000),
        }

    @staticmethod
    def _build_posix_limits():
        """Build optional POSIX preexec_fn applying CPU and file-size limits."""
        try:
            import resource as _res
        except ImportError:
            return None

        def _apply_limits() -> None:
            for lim, val in (
                (getattr(_res, "RLIMIT_FSIZE", None), 16 * 1024 * 1024),
                (getattr(_res, "RLIMIT_CPU", None), 12),
            ):
                if lim is not None:
                    try:
                        _res.setrlimit(lim, (val, val))
                    except (ValueError, OSError):
                        pass

        return _apply_limits


# ─── ContextAndMetaToolingSystem (BaseToolingSystem) ──────────────────────────
class ContextAndMetaToolingSystem(BaseToolingSystem):
    """
    Boolean-gated Tier 2 tooling system providing:
      - list_available_tools: dynamic tool discovery across registered systems
      - request_context: on-demand pull of attachments, context files, session history,
        sandbox tree, or SSRF-guarded URLs
    Controlled at library config level by 'context_meta_tooling_enabled'.
    """

    system_name: str = "context_meta_tools"

    def __init__(
        self,
        *,
        tooling_registry: ToolingRegistry,
        context_data_dir: Path,
        history_dir: Path,
        sandbox_guard: Optional[SandboxGuard] = None,
        config_manager: Optional[AIGlobalConfigManager] = None,
        allow_private_fetch_fn: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.tooling_registry = tooling_registry
        self.context_data_dir = Path(context_data_dir)
        self.history_dir = Path(history_dir)
        self.sandbox_guard = sandbox_guard
        self.config_manager = config_manager or tooling_registry.config_manager
        self.allow_private_fetch_fn = allow_private_fetch_fn or (lambda: False)
        self._declarations: Dict[str, Dict[str, Any]] = {}
        self._handlers: Dict[str, Callable[..., Any]] = {}
        self._register_builtin_meta_tools()

    def is_enabled(self) -> bool:
        return bool(self.config_manager.get_setting("context_meta_tooling_enabled", True))

    def register_tool(
        self,
        tool_declaration_schema_dict: Dict[str, Any],
        tool_execution_handler_callable: Optional[Callable[..., Any]] = None,
    ) -> None:
        name = str(tool_declaration_schema_dict.get("name") or "").strip()
        if name:
            self._declarations[name] = dict(tool_declaration_schema_dict)
            if tool_execution_handler_callable is not None:
                self._handlers[name] = tool_execution_handler_callable

    def list_registered_tool_names(self) -> List[str]:
        return sorted(self._declarations.keys())

    def build_provider_tools(
        self,
        requested_tool_identifiers_list: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        if not self.is_enabled():
            return []
        if requested_tool_identifiers_list:
            return [
                self._declarations[name]
                for name in requested_tool_identifiers_list
                if name in self._declarations
            ]
        return list(self._declarations.values())

    def execute_tool_call(self, tool_call_invocation_payload: Dict[str, Any]) -> Dict[str, Any]:
        tool_name = str(tool_call_invocation_payload.get("name") or "").strip()
        call_id = str(tool_call_invocation_payload.get("id") or tool_call_invocation_payload.get("call_id") or "")
        raw_args = tool_call_invocation_payload.get("arguments", {})
        if isinstance(raw_args, str):
            try:
                raw_args = json.loads(raw_args)
            except Exception:
                raw_args = {}
        args = raw_args if isinstance(raw_args, dict) else {}

        if not self.is_enabled():
            return SandboxToolingSystem._wrap_result(
                tool_name, call_id, {"ok": False, "error": "context_meta_tooling_disabled"}, is_error=True
            )
        handler = self._handlers.get(tool_name)
        if handler is None:
            return SandboxToolingSystem._wrap_result(
                tool_name, call_id, {"ok": False, "error": f"Unknown meta tool '{tool_name}'"}, is_error=True
            )
        try:
            outcome = handler(args)
            return SandboxToolingSystem._wrap_result(tool_name, call_id, outcome, is_error=not bool(outcome.get("ok", True)))
        except Exception as exc:
            return SandboxToolingSystem._wrap_result(
                tool_name, call_id, {"ok": False, "error": redact_secrets(str(exc), 400)}, is_error=True
            )

    def _register_builtin_meta_tools(self) -> None:
        self.register_tool({
            "type": "function",
            "name": "list_available_tools",
            "description": "Inspect all registered tooling systems, their enabled states, and callable tool names.",
            "parameters": {
                "type": "object",
                "properties": {
                    "include_disabled": {"type": "boolean", "description": "Include disabled tooling systems in output."},
                },
            },
        }, self._handle_list_available_tools)

        self.register_tool({
            "type": "function",
            "name": "request_context",
            "description": "Pull additional context on demand from attachments, persistent context files, session history, sandbox tree, or an SSRF-guarded URL.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {
                        "type": "string",
                        "enum": [
                            "attachment_list",
                            "attachment_read",
                            "context_file_list",
                            "context_file_read",
                            "history_search",
                            "sandbox_tree",
                            "fetch_url",
                        ],
                    },
                    "target": {"type": "string", "description": "File ID/name, search term, or http/https URL."},
                    "max_chars": {"type": "integer", "description": "Optional character cap (max 12000)."},
                },
                "required": ["source"],
            },
        }, self._handle_request_context)

    def _handle_list_available_tools(self, args: Dict[str, Any]) -> Dict[str, Any]:
        include_disabled = bool(args.get("include_disabled", False))
        systems_summary: List[Dict[str, Any]] = []
        active_name = self.config_manager.get_active_tooling_system_name()
        for sys_name in self.tooling_registry.list_tooling_systems():
            sys_obj = self.tooling_registry._registered_tooling_systems_map[sys_name]
            enabled = bool(sys_obj.is_enabled())
            if not enabled and not include_disabled:
                continue
            systems_summary.append({
                "system_name": sys_name,
                "active": sys_name == active_name,
                "enabled": enabled,
                "tools": sys_obj.list_registered_tool_names(),
            })
        return {
            "ok": True,
            "master_tooling_enabled": self.tooling_registry.is_enabled(),
            "active_tooling_system": active_name,
            "systems": systems_summary,
        }

    def _handle_request_context(self, args: Dict[str, Any]) -> Dict[str, Any]:
        source = str(args.get("source") or "").strip()
        target = str(args.get("target") or "").strip()
        max_chars = max(200, min(12000, int(args.get("max_chars") or 8000)))

        if source == "attachment_list":
            items = ai_attachment_files_list(self.context_data_dir)
            return {"ok": True, "source": source, "files": items, "count": len(items)}

        if source == "attachment_read":
            if not target:
                return {"ok": False, "error": "target file_id or filename is required."}
            content = ai_attachment_files_read(self.context_data_dir, target)
            if content is None:
                for entry in ai_attachment_files_list(self.context_data_dir):
                    if entry.get("filename") == target:
                        content = ai_attachment_files_read(self.context_data_dir, str(entry.get("file_id", "")))
                        break
            if content is None:
                return {"ok": False, "error": f"Attachment '{target}' not found."}
            return {"ok": True, "source": source, "target": target, "content": redact_secrets(content, max_chars)}

        if source == "context_file_list":
            items = ai_context_files_list(self.context_data_dir)
            return {"ok": True, "source": source, "files": items, "count": len(items)}

        if source == "context_file_read":
            if not target:
                return {"ok": False, "error": "target file_id or filename is required."}
            content = ai_context_files_read(self.context_data_dir, target)
            if content is None:
                for entry in ai_context_files_list(self.context_data_dir):
                    if entry.get("filename") == target:
                        content = ai_context_files_read(self.context_data_dir, str(entry.get("file_id", "")))
                        break
            if content is None:
                return {"ok": False, "error": f"Context file '{target}' not found."}
            return {"ok": True, "source": source, "target": target, "content": redact_secrets(content, max_chars)}

        if source == "sandbox_tree":
            if self.sandbox_guard is None:
                return {"ok": False, "error": "Sandbox guard is not configured."}
            files = self.sandbox_guard.list_zone_files()
            return {"ok": True, "source": source, "files": files, "count": len(files)}

        if source == "history_search":
            if not target:
                return {"ok": False, "error": "target search query is required."}
            needle = target.lower()
            entries = read_session_chat_logs(self.history_dir)
            hits: List[Dict[str, Any]] = []
            for row in reversed(entries):
                sent_text = str(row.get("sent") or "")
                recv_text = str(row.get("received") or "")
                if needle in sent_text.lower() or needle in recv_text.lower():
                    hits.append({
                        "session_id": row.get("session_id", ""),
                        "profile": row.get("profile", ""),
                        "timestamp": row.get("timestamp", ""),
                        "sent_excerpt": redact_secrets(sent_text, 240),
                        "received_excerpt": redact_secrets(recv_text, 360),
                    })
                    if len(hits) >= 10:
                        break
            return {"ok": True, "source": source, "matches": hits, "count": len(hits)}

        if source == "fetch_url":
            if not target or not (target.startswith("http://") or target.startswith("https://")):
                return {"ok": False, "error": "Valid http/https URL is required."}
            try:
                raw_text, _ctype = safe_fetch_text(
                    target, allow_private=bool(self.allow_private_fetch_fn()), timeout=12, max_bytes=250000
                )
            except LocalGuardError as guard_exc:
                return {"ok": False, "error": str(guard_exc)}
            cleaned = re.sub(r"<script.*?</script>", " ", raw_text, flags=re.DOTALL | re.IGNORECASE)
            cleaned = re.sub(r"<style.*?</style>", " ", cleaned, flags=re.DOTALL | re.IGNORECASE)
            cleaned = re.sub(r"<[^>]+>", " ", cleaned)
            cleaned = re.sub(r"\s+", " ", html.unescape(cleaned)).strip()
            return {"ok": True, "source": source, "url": target, "content": redact_secrets(cleaned, max_chars)}

        return {"ok": False, "error": f"Unsupported context source '{source}'."}


# ─── CompositeToolingSystem (BaseToolingSystem) ───────────────────────────────
class CompositeToolingSystem(BaseToolingSystem):
    """
    Aggregates multiple modular BaseToolingSystem backends (e.g. interactions_tools +
    sandbox_workspace_tools + context_meta_tools) while respecting each child's boolean
    is_enabled() gate. Allows swapping to any single child system or disabling everything
    through ToolingRegistry at library config level.
    """

    system_name: str = "composite_tools"

    def __init__(self, child_systems: Optional[Sequence[BaseToolingSystem]] = None) -> None:
        self._children: List[BaseToolingSystem] = list(child_systems or [])

    def add_child_system(self, child: BaseToolingSystem) -> None:
        if all(existing.system_name != child.system_name for existing in self._children):
            self._children.append(child)

    def is_enabled(self) -> bool:
        return any(child.is_enabled() for child in self._children)

    def register_tool(
        self,
        tool_declaration_schema_dict: Dict[str, Any],
        tool_execution_handler_callable: Optional[Callable[..., Any]] = None,
    ) -> None:
        if self._children:
            self._children[0].register_tool(tool_declaration_schema_dict, tool_execution_handler_callable)

    def list_registered_tool_names(self) -> List[str]:
        names: List[str] = []
        seen: set[str] = set()
        for child in self._children:
            if not child.is_enabled():
                continue
            for name in child.list_registered_tool_names():
                if name not in seen:
                    seen.add(name)
                    names.append(name)
        return sorted(names)

    def build_provider_tools(
        self,
        requested_tool_identifiers_list: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        compiled: List[Dict[str, Any]] = []
        seen_names: set[str] = set()
        for child in self._children:
            if not child.is_enabled():
                continue
            for decl in child.build_provider_tools(requested_tool_identifiers_list):
                d_name = str(decl.get("name") or decl.get("type") or "")
                if d_name and d_name not in seen_names:
                    seen_names.add(d_name)
                    compiled.append(decl)
        return compiled

    def execute_tool_call(self, tool_call_invocation_payload: Dict[str, Any]) -> Dict[str, Any]:
        target_name = str(tool_call_invocation_payload.get("name") or "").strip()
        call_id = str(tool_call_invocation_payload.get("id") or tool_call_invocation_payload.get("call_id") or "")
        for child in self._children:
            if child.is_enabled() and target_name in child.list_registered_tool_names():
                return child.execute_tool_call(tool_call_invocation_payload)
        return SandboxToolingSystem._wrap_result(
            target_name,
            call_id,
            {"ok": False, "error": f"Tool '{target_name}' is not available in any enabled tooling subsystem."},
            is_error=True,
        )


def build_compact_tool_manifest(tooling_registry: ToolingRegistry) -> str:
    """Build a compact [AVAILABLE TOOLS] manifest for injection when tool_manifest_injection_enabled=true."""
    cfg = tooling_registry.config_manager
    if not tooling_registry.is_enabled() or not bool(cfg.get_setting("tool_manifest_injection_enabled", True)):
        return ""
    active_sys = tooling_registry.get_active_system()
    if active_sys is None:
        return ""
    active_names = active_sys.list_registered_tool_names()
    if not active_names:
        return ""
    return (
        "=== [AVAILABLE TOOLS] ===\n"
        f"Active Tooling System: {active_sys.system_name}\n"
        f"Callable Tools: {', '.join(active_names)}\n"
        "You may invoke these tools directly via function_call. Use list_available_tools to inspect "
        "tool systems and request_context to pull files, history, or sandbox listings on demand."
    )


# Canonical Name_Case Aliases
Sandbox_Guard = SandboxGuard
Sandbox_Tooling_System = SandboxToolingSystem
Context_And_Meta_Tooling_System = ContextAndMetaToolingSystem
Composite_Tooling_System = CompositeToolingSystem

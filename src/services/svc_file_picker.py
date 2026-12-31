# Domains: [global, python, security, storage]
"""
Tier 4 Service: Root-Whitelisted Server-Side File Picker (B-09 / R-17 / V501-V503).
Eliminates native OS file-picker backgrounding (Android/Termux LMK kills) by
browsing explicitly whitelisted local directories directly from Flask with strict
path confinement, atomic O_NOFOLLOW/S_ISREG reads, secret-directory denylist,
bounded scandir memory limits, and atomic thumbnail caching. Zero Flask imports.
"""

from __future__ import annotations

import hashlib
import io
import logging
import os
import stat
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from PIL import Image, ImageOps

from src.infra.inf_paths import CMSPaths
from src.services.svc_media import ALLOWED_RASTER_EXTENSIONS

LOGGER = logging.getLogger(__name__)

_DENIED_DIR_NAMES = frozenset(
    {
        ".git",
        ".ssh",
        ".gnupg",
        ".aws",
        ".kube",
        ".docker",
        ".config",
        ".local",
        ".cache",
        "__pycache__",
        "node_modules",
        "venv",
        ".venv",
        "storage",
        "proc",
        "sys",
        "dev",
    }
)
_DENIED_FILE_NAMES = frozenset(
    {
        "id_rsa",
        "id_ed25519",
        "id_ecdsa",
        "shadow",
        "passwd",
        "authorized_keys",
        "credentials.json",
        "secrets.json",
        "bejson_project.json",
        "config.105a.bejson",
    }
)
_DENIED_FILE_EXTS = frozenset(
    {
        ".key",
        ".pem",
        ".p12",
        ".pfx",
        ".kdbx",
        ".env",
        ".db",
        ".sqlite",
        ".sqlite3",
        ".keystore",
        ".jks",
    }
)
_FORBIDDEN_EXACT_ROOTS = frozenset({"/", "/var", "/usr", "/bin", "/sbin"})
_FORBIDDEN_ROOT_PREFIXES = (
    "/etc",
    "/proc",
    "/sys",
    "/dev",
    "/boot",
    "/root",
    "/apex",
    "/odm",
    "/system",
    "/vendor",
)

_PICKER_THUMB_DIRNAME = "picker_thumbs"
_PICKER_THUMB_MAX_FILES = 200
_PICKER_THUMB_SIZE = (180, 120)
_MAX_LIST_ITEMS = 500
_MAX_SCAN_ENTRIES = 2000
_TOKEN_SEP = "::"

MAX_ROOT_ID_LEN = 64
MAX_REL_PATH_LEN = 512
MAX_ACCEPT_LEN = 256
MAX_QUERY_LEN = 128


def _normalize_ext_set(accept_exts: Optional[Sequence[str]]) -> Set[str]:
    """Normalize an extension filter list or comma-separated string into lowercase dotted extensions."""
    if not accept_exts:
        return set()
    raw_items: List[str] = []
    if isinstance(accept_exts, str):
        raw_items = [part.strip() for part in accept_exts.split(",")]
    else:
        for item in accept_exts:
            raw_items.extend(part.strip() for part in str(item).split(","))
    normalized: Set[str] = set()
    for token in raw_items:
        cleaned = token.strip().lower()
        if not cleaned or cleaned in ("*", "*/*"):
            return set()
        if not cleaned.startswith("."):
            cleaned = f".{cleaned}"
        normalized.add(cleaned)
    return normalized


def _is_denied_path_component(part_name: str, is_dir: bool) -> bool:
    """Return True when a single filename or directory segment is hidden or security-denied."""
    lower_name = part_name.strip().lower()
    if not lower_name or lower_name.startswith("."):
        return True
    if is_dir:
        return lower_name in _DENIED_DIR_NAMES
    if lower_name in _DENIED_FILE_NAMES or lower_name.startswith(".env"):
        return True
    return Path(lower_name).suffix.lower() in _DENIED_FILE_EXTS


def _is_forbidden_root_path(resolved: Path) -> bool:
    """Return True if a candidate picker root points at a sensitive OS or system subtree."""
    resolved_str = str(resolved).rstrip("/") or "/"
    if resolved_str in _FORBIDDEN_EXACT_ROOTS:
        return True
    for prefix in _FORBIDDEN_ROOT_PREFIXES:
        if resolved_str == prefix or resolved_str.startswith(f"{prefix}/"):
            return True
    return False


def _candidate_root_specs(paths: CMSPaths) -> List[Tuple[str, str, Path]]:
    """Return ordered candidate (root_id, label, Path) entries before existence filtering."""
    env_override = os.environ.get("INTEGRITY_CMS_PICKER_ROOTS", "").strip()
    if env_override:
        custom_specs: List[Tuple[str, str, Path]] = []
        for idx, raw_dir in enumerate(env_override.split(os.pathsep), start=1):
            cleaned = raw_dir.strip()
            if cleaned:
                candidate = Path(cleaned).expanduser()
                custom_specs.append((f"root_{idx}", candidate.name or f"Root {idx}", candidate))
        return custom_specs

    home_dir = Path.home()
    android_shared_env = os.environ.get("INTEGRITY_CMS_ANDROID_SHARED_ROOT", "").strip()
    android_shared = (
        Path(android_shared_env).expanduser()
        if android_shared_env
        else Path(os.sep, "storage", "emulated", "0")
    )
    specs: List[Tuple[str, str, Path]] = [
        ("android_download", "Downloads (Phone)", android_shared / "Download"),
        ("android_dcim", "DCIM / Camera", android_shared / "DCIM"),
        ("android_pictures", "Pictures (Phone)", android_shared / "Pictures"),
        ("android_documents", "Documents (Phone)", android_shared / "Documents"),
        ("downloads", "Downloads", home_dir / "Downloads"),
        ("pictures", "Pictures", home_dir / "Pictures"),
        ("documents", "Documents", home_dir / "Documents"),
        ("imports", "CMS Imports", paths.root / "imports"),
    ]
    return specs


def get_allowed_picker_roots(paths: CMSPaths) -> List[Dict[str, Any]]:
    """Return deduplicated, existing, non-symlinked, non-system whitelisted root directories."""
    roots: List[Dict[str, Any]] = []
    seen_resolved: Set[str] = set()
    skipped_forbidden: List[str] = []
    for root_id, label, candidate in _candidate_root_specs(paths):
        try:
            if not candidate.exists() or candidate.is_symlink() or not candidate.is_dir():
                continue
            resolved = candidate.resolve()
        except OSError:
            continue
        if _is_forbidden_root_path(resolved):
            skipped_forbidden.append(root_id)
            continue
        resolved_key = str(resolved)
        if resolved_key in seen_resolved:
            continue
        seen_resolved.add(resolved_key)
        roots.append({"id": root_id, "label": label, "path": resolved})
    if skipped_forbidden:
        LOGGER.debug(
            "Skipped %d forbidden picker root candidate(s): %s",
            len(skipped_forbidden),
            ", ".join(skipped_forbidden)
        )
    return roots


def _find_root_by_id(paths: CMSPaths, root_id: str) -> Dict[str, Any]:
    """Resolve a whitelisted root entry by its id, defaulting to the first available root if blank."""
    roots = get_allowed_picker_roots(paths)
    if not roots:
        raise ValueError("No whitelisted picker roots are available on this system.")
    clean_id = str(root_id or "").strip()
    if len(clean_id) > MAX_ROOT_ID_LEN:
        raise ValueError("Invalid picker root identifier.")
    if not clean_id:
        return roots[0]
    for entry in roots:
        if entry["id"] == clean_id:
            return entry
    raise ValueError(f"Unknown or disallowed picker root: {clean_id!r}")


def _resolve_safe_target(paths: CMSPaths, root_path: Path, rel_path: str, expect_dir: bool) -> Tuple[Path, str]:
    """Confine rel_path inside root_path while blocking symlinks and denied directory/file segments."""
    raw_rel = str(rel_path or "")
    if len(raw_rel) > MAX_REL_PATH_LEN:
        raise ValueError("Requested path exceeds the maximum allowed length.")
    cleaned = raw_rel.replace("\\", "/").strip("/")
    if not cleaned:
        if not expect_dir:
            raise ValueError("File path cannot be empty.")
        return root_path, ""

    parts = [segment for segment in cleaned.split("/") if segment]
    for idx, segment in enumerate(parts):
        if segment in (".", ".."):
            raise ValueError("Path traversal segments are forbidden.")
        is_dir_segment = expect_dir or idx < len(parts) - 1
        if _is_denied_path_component(segment, is_dir=is_dir_segment):
            raise ValueError(f"Access to restricted path segment denied: {segment!r}")

    target = paths.resolve_confined("/".join(parts), root_path)
    cursor = root_path
    for segment in parts:
        cursor = cursor / segment
        if cursor.is_symlink():
            raise ValueError("Symlinked paths are not permitted in file picker.")

    if expect_dir and not target.is_dir():
        raise ValueError("Requested directory does not exist.")
    if not expect_dir and not target.is_file():
        raise ValueError("Requested file does not exist.")
    return target, "/".join(parts)


def _open_regular_file_bytes(target: Path, max_bytes: int, size_error_msg: str) -> bytes:
    """Atomically open a non-symlink regular file without blocking on FIFOs and read bounded bytes."""
    open_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        file_desc = os.open(str(target), open_flags)
    except OSError as exc:
        LOGGER.warning("File picker open blocked for %s: %s", target.name, exc)
        raise ValueError("Unable to read the requested file.") from exc
    try:
        stat_info = os.fstat(file_desc)
        if not stat.S_ISREG(stat_info.st_mode):
            raise ValueError("Only regular files are permitted in file picker.")
        with os.fdopen(file_desc, "rb") as handle:
            file_desc = -1
            raw_bytes = handle.read(max_bytes + 1)
    finally:
        if file_desc >= 0:
            os.close(file_desc)
    if len(raw_bytes) > max_bytes:
        raise ValueError(size_error_msg)
    return raw_bytes


def _build_breadcrumbs(root_label: str, rel_path: str) -> List[Dict[str, str]]:
    """Build clickable breadcrumb segments for the current relative directory."""
    crumbs: List[Dict[str, str]] = [{"label": root_label, "path": ""}]
    if not rel_path:
        return crumbs
    running: List[str] = []
    for segment in rel_path.split("/"):
        running.append(segment)
        crumbs.append({"label": segment, "path": "/".join(running)})
    return crumbs


def _build_file_entry(
    entry: os.DirEntry[str],
    root_id: str,
    rel_dir: str,
    ext_filter: Set[str]
) -> Optional[Dict[str, Any]]:
    """Build a metadata dictionary for one regular file DirEntry, or None when filtered out."""
    ext = Path(entry.name).suffix.lower()
    if ext_filter and ext not in ext_filter:
        return None
    try:
        stat_info = entry.stat(follow_symlinks=False)
        if not stat.S_ISREG(stat_info.st_mode):
            return None
        size_bytes = stat_info.st_size
    except OSError:
        return None
    entry_rel = f"{rel_dir}/{entry.name}" if rel_dir else entry.name
    return {
        "name": entry.name,
        "rel_path": entry_rel,
        "ext": ext,
        "size": size_bytes,
        "is_image": ext in ALLOWED_RASTER_EXTENSIONS,
        "token": f"{root_id}{_TOKEN_SEP}{entry_rel}",
    }


def _classify_scan_entry(
    entry: os.DirEntry[str],
    root_id: str,
    rel_dir: str,
    ext_filter: Set[str],
    query_lower: str,
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Classify one non-symlink DirEntry into (dir_item, file_item) or (None, None)."""
    try:
        if entry.is_symlink():
            return None, None
        is_dir = entry.is_dir(follow_symlinks=False)
        is_file = entry.is_file(follow_symlinks=False)
    except OSError:
        return None, None
    if _is_denied_path_component(entry.name, is_dir=is_dir):
        return None, None
    if query_lower and query_lower not in entry.name.lower():
        return None, None
    if is_dir:
        entry_rel = f"{rel_dir}/{entry.name}" if rel_dir else entry.name
        return {"name": entry.name, "rel_path": entry_rel}, None
    if is_file:
        return None, _build_file_entry(entry, root_id, rel_dir, ext_filter)
    return None, None


def _scan_directory_entries(
    current_dir: Path,
    root_id: str,
    rel_dir: str,
    ext_filter: Set[str],
    query_lower: str,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], bool]:
    """Stream one directory non-recursively with bounded RAM usage, returning (dirs, files, truncated)."""
    dirs_out: List[Dict[str, Any]] = []
    files_out: List[Dict[str, Any]] = []
    scanned_count = 0
    truncated = False
    try:
        scan_iter = os.scandir(current_dir)
    except OSError as exc:
        LOGGER.warning(
            "Unable to read picker directory %s: %s (errno=%s)",
            current_dir.name,
            type(exc).__name__,
            getattr(exc, "errno", None)
        )
        raise ValueError("Unable to read the requested directory.") from exc

    with scan_iter:
        for entry in scan_iter:
            scanned_count += 1
            if scanned_count > _MAX_SCAN_ENTRIES or (len(dirs_out) + len(files_out)) >= _MAX_LIST_ITEMS:
                truncated = True
                break
            dir_item, file_item = _classify_scan_entry(entry, root_id, rel_dir, ext_filter, query_lower)
            if dir_item is not None:
                dirs_out.append(dir_item)
            elif file_item is not None:
                files_out.append(file_item)

    dirs_out.sort(key=lambda item: item["name"].lower())
    files_out.sort(key=lambda item: item["name"].lower())
    return dirs_out, files_out, truncated


def list_picker_entries(
    paths: CMSPaths,
    root_id: str = "",
    rel_path: str = "",
    accept_exts: Optional[Sequence[str]] = None,
    query: str = "",
) -> Dict[str, Any]:
    """Return a confined JSON-ready directory listing for the server-side file picker."""
    raw_query = str(query or "").strip()
    if len(raw_query) > MAX_QUERY_LEN:
        raise ValueError("Search filter query exceeds the maximum allowed length.")
    roots = get_allowed_picker_roots(paths)
    active_root = _find_root_by_id(paths, root_id)
    current_dir, clean_rel = _resolve_safe_target(paths, active_root["path"], rel_path, expect_dir=True)
    ext_filter = _normalize_ext_set(accept_exts)
    dirs_out, files_out, truncated = _scan_directory_entries(
        current_dir,
        active_root["id"],
        clean_rel,
        ext_filter,
        raw_query.lower(),
    )
    parent_path = "/".join(clean_rel.split("/")[:-1]) if clean_rel else ""
    return {
        "ok": True,
        "roots": [{"id": item["id"], "label": item["label"]} for item in roots],
        "active_root": active_root["id"],
        "active_label": active_root["label"],
        "rel_path": clean_rel,
        "parent_path": parent_path,
        "breadcrumbs": _build_breadcrumbs(active_root["label"], clean_rel),
        "dirs": dirs_out,
        "files": files_out,
        "truncated": truncated,
    }


def _parse_picker_token(token: str) -> Tuple[str, str]:
    """Split a `root_id::rel_path` picker token into (root_id, rel_path)."""
    raw = str(token or "").strip()
    if len(raw) > (MAX_ROOT_ID_LEN + MAX_REL_PATH_LEN + len(_TOKEN_SEP)):
        raise ValueError("Server file picker token exceeds maximum allowed length.")
    if _TOKEN_SEP not in raw:
        raise ValueError("Invalid server file picker token.")
    root_id, rel_path = raw.split(_TOKEN_SEP, 1)
    if not root_id.strip() or not rel_path.strip():
        raise ValueError("Incomplete server file picker token.")
    return root_id.strip(), rel_path.strip()


def resolve_picker_token(
    paths: CMSPaths,
    token: str,
    allowed_exts: Optional[Sequence[str]] = None,
    max_bytes: int = 50 * 1024 * 1024,
) -> Tuple[str, bytes]:
    """Validate a single picker token and read its regular file bytes within max_bytes."""
    root_id, rel_path = _parse_picker_token(token)
    root_entry = _find_root_by_id(paths, root_id)
    target, _ = _resolve_safe_target(paths, root_entry["path"], rel_path, expect_dir=False)
    ext_filter = _normalize_ext_set(allowed_exts)
    if ext_filter and target.suffix.lower() not in ext_filter:
        raise ValueError(f"Selected file type {target.suffix.lower() or '(none)'} is not allowed here.")
    raw_bytes = _open_regular_file_bytes(
        target,
        max_bytes=max_bytes,
        size_error_msg=f"Selected file '{target.name}' exceeds the maximum allowed size.",
    )
    if not raw_bytes:
        raise ValueError(f"Selected file '{target.name}' is empty.")
    return target.name, raw_bytes


def resolve_picker_tokens(
    paths: CMSPaths,
    raw_tokens: str,
    allowed_exts: Optional[Sequence[str]] = None,
    max_bytes_per_file: int = 10 * 1024 * 1024,
    max_total_bytes: int = 25 * 1024 * 1024,
    max_files: int = 50,
) -> List[Tuple[str, bytes]]:
    """Validate and read a newline-delimited list of multi-selected picker tokens."""
    tokens = [line.strip() for line in str(raw_tokens or "").splitlines() if line.strip()]
    if not tokens:
        return []
    if len(tokens) > max_files:
        raise ValueError(f"Too many files selected (maximum {max_files}).")
    results: List[Tuple[str, bytes]] = []
    running_bytes = 0
    for token in tokens:
        filename, payload = resolve_picker_token(
            paths,
            token,
            allowed_exts=allowed_exts,
            max_bytes=max_bytes_per_file,
        )
        running_bytes += len(payload)
        if running_bytes > max_total_bytes:
            raise ValueError("Combined selected files exceed the maximum batch size.")
        results.append((filename, payload))
    return results


def _prune_picker_thumb_cache(thumb_dir: Path) -> None:
    """Keep the picker thumbnail cache bounded to _PICKER_THUMB_MAX_FILES entries."""
    try:
        entries = sorted(thumb_dir.glob("*.webp"), key=lambda item: item.stat().st_mtime)
    except OSError:
        return
    overflow = len(entries) - _PICKER_THUMB_MAX_FILES
    for stale in entries[: max(0, overflow)]:
        try:
            stale.unlink(missing_ok=True)
        except OSError:
            LOGGER.debug("Skipping stale picker thumb cleanup for %s", stale.name)


def _atomic_write_thumb(thumb_dir: Path, cache_file: Path, thumb_bytes: bytes) -> None:
    """Atomically persist thumbnail bytes via temp file + os.replace to prevent torn reads."""
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(dir=thumb_dir, suffix=".tmp", delete=False) as tmp_handle:
            tmp_path = Path(tmp_handle.name)
            tmp_handle.write(thumb_bytes)
            tmp_handle.flush()
            os.fsync(tmp_handle.fileno())
        os.replace(tmp_path, cache_file)
        tmp_path = None
    except OSError as exc:
        LOGGER.debug("Atomic picker thumbnail write failed for %s: %s", cache_file.name, exc)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def generate_picker_thumbnail(paths: CMSPaths, token: str) -> bytes:
    """Return a cached WebP thumbnail for a whitelisted raster image picker token."""
    root_id, rel_path = _parse_picker_token(token)
    root_entry = _find_root_by_id(paths, root_id)
    target, _ = _resolve_safe_target(paths, root_entry["path"], rel_path, expect_dir=False)
    if target.suffix.lower() not in ALLOWED_RASTER_EXTENSIONS:
        raise ValueError("Thumbnails are only available for raster images.")

    try:
        stat_info = target.lstat()
    except OSError as exc:
        raise ValueError("Requested image is unavailable.") from exc
    if not stat.S_ISREG(stat_info.st_mode):
        raise ValueError("Only regular image files support thumbnails.")

    cache_key = hashlib.sha256(
        f"{target}:{stat_info.st_size}:{stat_info.st_mtime_ns}".encode("utf-8")
    ).hexdigest()[:24]
    thumb_dir = paths.tmp_dir / _PICKER_THUMB_DIRNAME
    thumb_dir.mkdir(parents=True, exist_ok=True)
    cache_file = thumb_dir / f"{cache_key}.webp"
    if cache_file.is_file():
        return cache_file.read_bytes()

    raw_bytes = _open_regular_file_bytes(
        target,
        max_bytes=15 * 1024 * 1024,
        size_error_msg="Image exceeds thumbnail preview size limit.",
    )
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail(_PICKER_THUMB_SIZE)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="WEBP", quality=75)
            thumb_bytes = buf.getvalue()
    except (Image.DecompressionBombError, Image.UnidentifiedImageError, OSError, ValueError) as exc:
        LOGGER.warning("Picker thumbnail decode rejected for %s: %s", target.name, exc)
        raise ValueError("Unable to decode image for thumbnail preview.") from exc

    _atomic_write_thumb(thumb_dir, cache_file, thumb_bytes)
    _prune_picker_thumb_cache(thumb_dir)
    return thumb_bytes

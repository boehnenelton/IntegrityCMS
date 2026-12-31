# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Standalone HTML5 Application Manager (Decomposed & Hardened).
Enforces ZIP bomb limits (max files, max uncompressed bytes), symlink rejection,
confined streaming extraction, atomic staging (no destructive overwrite on slug collision),
and verified entry_file presence with low nesting depth.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import io
import os
import secrets
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from src.domain.dom_security import sanitize_slug
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.infra.inf_schema_fields import FIELDS

MAX_ZIP_FILES = 500
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MiB
_CHUNK_SIZE = 65536


def _extract_member_stream(
    archive: zipfile.ZipFile,
    member: zipfile.ZipInfo,
    target_path: Path,
    running_bytes: int,
    max_uncompressed_bytes: int,
) -> int:
    """Stream one ZIP member to target_path while enforcing the cumulative byte cap."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with archive.open(member, "r") as src_stream, target_path.open("wb") as dst_stream:
        while True:
            chunk = src_stream.read(_CHUNK_SIZE)
            if not chunk:
                break
            running_bytes += len(chunk)
            if running_bytes > max_uncompressed_bytes:
                raise ValueError(f"App ZIP exceeds maximum uncompressed size ({max_uncompressed_bytes} bytes).")
            dst_stream.write(chunk)
    return running_bytes


def _is_archive_junk(member_name: str) -> bool:
    """macOS resource-fork noise that Finder-made ZIPs carry; never part of a deployable app."""
    normalized = member_name.replace("\\", "/")
    return normalized.startswith("__MACOSX/") or normalized.rsplit("/", 1)[-1] == ".DS_Store"


def _flatten_single_root_dir(stage_dir: Path) -> None:
    """Folder-zipped apps (myapp/index.html) are re-rooted so the declared entry file resolves at the bundle root."""
    entries = list(stage_dir.iterdir())
    if len(entries) != 1 or entries[0].is_symlink() or not entries[0].is_dir():
        return
    relocated = stage_dir.with_name(f"{stage_dir.name}.flat")
    os.replace(entries[0], relocated)
    shutil.rmtree(stage_dir)
    os.replace(relocated, stage_dir)


def _extract_zip_safely(
    paths: CMSPaths,
    raw_bytes: bytes,
    app_dir: Path,
    max_files: int,
    max_uncompressed_bytes: int,
) -> None:
    """Extract a ZIP archive into app_dir with symlink, file-count, and size enforcement."""
    total_bytes = 0
    file_count = 0
    seen_casefolded: Set[str] = set()
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as archive:
        for member in archive.infolist():
            if member.is_dir() or _is_archive_junk(member.filename):
                continue
            mode = (member.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise ValueError(f"Symlink entries are forbidden in app ZIPs: {member.filename}")
            folded_name = member.filename.replace("\\", "/").casefold()
            if folded_name in seen_casefolded:
                raise ValueError(f"App ZIP contains duplicate/case-colliding entry: {member.filename}")
            seen_casefolded.add(folded_name)
            file_count += 1
            if file_count > max_files:
                raise ValueError(f"App ZIP exceeds maximum file count ({max_files}).")
            target_path = paths.resolve_confined(member.filename, app_dir)
            total_bytes = _extract_member_stream(archive, member, target_path, total_bytes, max_uncompressed_bytes)


class StandaloneAppsService:
    """Manages StandaloneApp Format 105 records and confined HTML5 bundle directories."""

    def __init__(self, paths: CMSPaths) -> None:
        """Initialize StandaloneAppsService."""
        self.paths = paths
        self.crud = EntityCRUDService(paths)

    def list_apps(self) -> List[Dict[str, Any]]:
        """List apps."""
        return self.crud.list_records("StandaloneApp")

    def upload_app_bundle(
        self,
        app_name: str,
        raw_bytes: bytes,
        filename: str,
        description: str = "",
        entry_file: str = "index.html",
        featured_asset_fk: Optional[str] = None,
        max_uncompressed_bytes: int = MAX_UNCOMPRESSED_BYTES,
        max_files: int = MAX_ZIP_FILES,
    ) -> Dict[str, Any]:
        """Perform upload app bundle on StandaloneAppsService."""
        app_slug = sanitize_slug(app_name)
        clean_entry = Path(entry_file or "index.html").name
        self.paths.standalone_apps_dir.mkdir(parents=True, exist_ok=True)
        self.paths.tmp_dir.mkdir(parents=True, exist_ok=True)

        app_dir = self.paths.resolve_confined(app_slug, self.paths.standalone_apps_dir)
        existing_slugs = {row.get(FIELDS.APP_SLUG) for row in self.list_apps()}
        if app_slug in existing_slugs or app_dir.exists():
            raise ValueError(f"Standalone app slug '{app_slug}' already exists. Delete it before re-uploading.")

        with tempfile.TemporaryDirectory(prefix="app_stage_", dir=str(self.paths.tmp_dir)) as stage_root:
            stage_dir = Path(stage_root) / app_slug
            stage_dir.mkdir(parents=True, exist_ok=True)
            if filename.lower().endswith(".zip"):
                _extract_zip_safely(self.paths, raw_bytes, stage_dir, max_files, max_uncompressed_bytes)
            else:
                if len(raw_bytes) > max_uncompressed_bytes:
                    raise ValueError(f"App file exceeds maximum size ({max_uncompressed_bytes} bytes).")
                self.paths.resolve_confined(clean_entry, stage_dir).write_bytes(raw_bytes)

            entry_target = self.paths.resolve_confined(clean_entry, stage_dir)
            if not entry_target.is_file() and filename.lower().endswith(".zip"):
                _flatten_single_root_dir(stage_dir)
            if not entry_target.is_file():
                raise ValueError(f"Declared entry file '{clean_entry}' not found in uploaded app bundle.")
            # Serialize the final slug re-check + publish + DB insert so two concurrent uploads of the same slug
            # can neither nest one bundle inside the other (shutil.move into an existing dir) nor have the loser's
            # rollback delete the winner's bundle.
            with self.crud.db.write_lock():
                if app_dir.exists() or app_slug in {row.get(FIELDS.APP_SLUG) for row in self.list_apps()}:
                    raise ValueError(f"Standalone app slug '{app_slug}' already exists. Delete it before re-uploading.")
                shutil.move(str(stage_dir), str(app_dir))  # dst verified absent under the write lock
                try:
                    return self.crud.create_record(
                        "StandaloneApp",
                        {
                            "app_name": app_name,
                            "app_slug": app_slug,
                            "app_description": description,
                            "app_entry_file": clean_entry,
                            "app_featured_asset_fk": featured_asset_fk,
                        },
                    )
                except Exception:
                    shutil.rmtree(app_dir, ignore_errors=True)
                    raise

    def delete_app(self, app_uuid: str) -> bool:
        """Delete app."""
        with self.crud.db.write_lock():
            app_record = self.crud.get_record("StandaloneApp", app_uuid)
            if not app_record:
                return False
            app_slug = app_record.get(FIELDS.APP_SLUG)
            app_dir: Optional[Path] = None
            stashed_dir: Optional[Path] = None
            if app_slug:
                app_dir = self.paths.resolve_confined(app_slug, self.paths.standalone_apps_dir)
                if app_dir.exists():
                    stashed_dir = app_dir.parent / f".deleting_{app_slug}_{secrets.token_hex(4)}"
                    app_dir.rename(stashed_dir)
            try:
                self.crud.delete_record("StandaloneApp", app_uuid)
            except BaseException:
                if stashed_dir is not None and stashed_dir.exists() and app_dir is not None and not app_dir.exists():
                    stashed_dir.rename(app_dir)
                raise
            if stashed_dir is not None and stashed_dir.exists():
                shutil.rmtree(stashed_dir, ignore_errors=True)
            return True

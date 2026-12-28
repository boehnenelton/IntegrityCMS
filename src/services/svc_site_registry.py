# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Multi-Site Registry MFDB v1.40 & Slotted Build Router.
Manages storage/site_registry/105a.mfdb.bejson with fixed 5-slot routing for
Internal (storage/internal1..5/{data,build}) and External
(<EXTERNAL_BUILD_ROOT>/external1..5/{data,build}) sites.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from contextlib import ExitStack, contextmanager
from src.infra.inf_time import utc_now_iso
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from src.lib import ensure_libraries_105
from src.infra.inf_schema_fields import FIELDS

ensure_libraries_105()
from lib_bejson_Core_bejson_core import ResilientPIDLock
from lib_bejson_Core_mfdb_core import (
    mfdb_core_add_entity_record_105,
    mfdb_core_create_database,
    mfdb_core_deep_verify,
    mfdb_core_enable_ref_integrity,
    mfdb_core_get_entity_doc,
    mfdb_core_update_entity_record_105,
    mfdb_core_update_entity_record_batch_105,
)

from src.domain.dom_schema_105 import get_site_registry_entities
from src.domain.dom_security import validate_external_build_root
from src.infra.inf_db_105 import unpack_105_records
from src.infra.inf_db_105 import clear_db_caches
from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import acquire_operation_lock, bootstrap_cms

LOGGER = logging.getLogger(__name__)

INTERNAL_SLOT_KEYS: Tuple[str, ...] = ("internal1", "internal2", "internal3", "internal4", "internal5")
EXTERNAL_SLOT_KEYS: Tuple[str, ...] = ("external1", "external2", "external3", "external4", "external5")
ALL_SLOT_KEYS: Tuple[str, ...] = INTERNAL_SLOT_KEYS + EXTERNAL_SLOT_KEYS


def _default_slot_label(slot_key: str) -> str:
    """Perform default slot label."""
    if slot_key.startswith("internal"):
        return f"Internal {slot_key.removeprefix('internal')}"
    if slot_key.startswith("external"):
        return f"External {slot_key.removeprefix('external')}"
    return slot_key


class SiteRegistryService:
    """Routes IntegrityCMS across fixed 5 internal and 5 external site slots via MFDB v1.40."""

    def __init__(self, base_paths: CMSPaths, lock_timeout_seconds: int = 10) -> None:
        """Initialize SiteRegistryService."""
        self.base_paths = CMSPaths.from_root(base_paths.root)
        self.lock_timeout_seconds = lock_timeout_seconds
        self.recovery_notice: str = ""

    @property
    def _registry_manifest_str(self) -> str:
        """Return the registry manifest str property value."""
        return str(self.base_paths.site_registry_manifest_path)

    @contextmanager
    def _registry_lock(self) -> Iterator[None]:
        """Perform registry lock on SiteRegistryService."""
        self.base_paths.global_tmp_dir.mkdir(parents=True, exist_ok=True)
        lock = ResilientPIDLock(self.base_paths.site_registry_lock_path, timeout_seconds=self.lock_timeout_seconds)
        with lock:
            yield

    def _serialize_slot_dir(self, dir_path: Path, mode: str) -> str:
        """Perform serialize slot dir on SiteRegistryService."""
        if mode == "internal":
            try:
                return dir_path.resolve().relative_to(self.base_paths.root.resolve()).as_posix()
            except ValueError:
                LOGGER.debug("Slot directory is outside project root; keeping absolute path.")
        return str(dir_path)

    def _resolve_slot_dir(self, raw_dir: str) -> Optional[Path]:
        """Resolve slot dir."""
        cleaned = (raw_dir or "").strip()
        if not cleaned:
            return None
        candidate = Path(cleaned)
        if not candidate.is_absolute():
            candidate = self.base_paths.root / candidate
        return candidate.resolve()

    def _load_records(self, entity_name: str) -> List[Dict[str, Any]]:
        """Load records."""
        return unpack_105_records(mfdb_core_get_entity_doc(self._registry_manifest_str, entity_name))

    def _add_record(self, entity_name: str, field_values: Dict[str, Any]) -> None:
        """Perform add record on SiteRegistryService."""
        doc = mfdb_core_get_entity_doc(self._registry_manifest_str, entity_name)
        known = {field_def["name"] for field_def in doc.get("Fields", [])}
        unknown = sorted(set(field_values.keys()) - known)
        if unknown:
            raise ValueError(f"Unknown field(s) for {entity_name}: {unknown}")
        ordered = [field_values.get(field_def["name"]) for field_def in doc.get("Fields", [])]
        mfdb_core_add_entity_record_105(self._registry_manifest_str, entity_name, ordered, sync_count=True)

    def _set_config_unlocked(self, key: str, value: str) -> None:
        """Set config unlocked."""
        now = utc_now_iso()
        for row in self._load_records("SiteRegistryConfig"):
            if row.get(FIELDS.REG_KEY) == key:
                mfdb_core_update_entity_record_batch_105(
                    self._registry_manifest_str,
                    "SiteRegistryConfig",
                    row[FIELDS.RECORD_UUID],
                    {"reg_value": value, "reg_updated_at": now},
                )
                return
        self._add_record("SiteRegistryConfig", {"reg_key": key, "reg_value": value, "reg_updated_at": now})

    def _migrate_legacy_single_site(self) -> bool:
        """Move pre-Step-2 storage/mfdb + storage/builds into storage/internal1/{data,build} once."""
        legacy_manifest = self.base_paths.legacy_mfdb_root / "site_master" / "105a.mfdb.bejson"
        slot1_data = self.base_paths.storage_dir / "internal1" / "data"
        slot1_build = self.base_paths.storage_dir / "internal1" / "build"
        if not legacy_manifest.exists() or (slot1_data / "site_master" / "105a.mfdb.bejson").exists():
            return False

        slot1_data.mkdir(parents=True, exist_ok=True)
        for child in list(self.base_paths.legacy_mfdb_root.iterdir()):
            dest = slot1_data / child.name
            if not dest.exists():
                shutil.move(str(child), str(dest))
        if self.base_paths.legacy_mfdb_root.exists() and not any(self.base_paths.legacy_mfdb_root.iterdir()):
            self.base_paths.legacy_mfdb_root.rmdir()

        if self.base_paths.legacy_builds_dir.exists() and not slot1_build.exists():
            shutil.move(str(self.base_paths.legacy_builds_dir), str(slot1_build))
        return True

    def _seed_registry_rows_unlocked(self) -> None:
        """Perform seed registry rows unlocked on SiteRegistryService."""
        now = utc_now_iso()
        existing_config_keys = (
            {config_row.get(FIELDS.REG_KEY) for config_row in self._load_records("SiteRegistryConfig")}
        )
        defaults = {
            "build_mode": "internal",
            "external_build_root": "",
            "active_site_key": "internal1",
        }
        for config_key, default_value in defaults.items():
            if config_key not in existing_config_keys:
                self._add_record(
                    "SiteRegistryConfig",
                    {"reg_key": config_key, "reg_value": default_value, "reg_updated_at": now},
                )

        existing_slots = {slot_row.get(FIELDS.SLOT_KEY) for slot_row in self._load_records("SiteSlot")}
        existing_slot_rows = {slot_row.get(FIELDS.SLOT_KEY): slot_row for slot_row in self._load_records("SiteSlot")}
        for slot_key in INTERNAL_SLOT_KEYS:
            if slot_key in existing_slots:
                existing_row = existing_slot_rows.get(slot_key)
                rel_data = self._serialize_slot_dir(self.base_paths.storage_dir / slot_key / "data", "internal")
                rel_build = self._serialize_slot_dir(self.base_paths.storage_dir / slot_key / "build", "internal")
                if existing_row and (
                    existing_row.get(FIELDS.SLOT_DATA_DIR) != rel_data
                    or existing_row.get(FIELDS.SLOT_BUILD_DIR) != rel_build
                ):
                    mfdb_core_update_entity_record_batch_105(
                        self._registry_manifest_str,
                        "SiteSlot",
                        existing_row[FIELDS.RECORD_UUID],
                        {"slot_data_dir": rel_data, "slot_build_dir": rel_build},
                    )
                continue
            data_dir = self.base_paths.storage_dir / slot_key / "data"
            build_dir = self.base_paths.storage_dir / slot_key / "build"
            initialized = (data_dir / "site_master" / "105a.mfdb.bejson").exists()
            self._add_record(
                "SiteSlot",
                {
                    "slot_key": slot_key,
                    "slot_label": _default_slot_label(slot_key),
                    "slot_mode": "internal",
                    "slot_data_dir": self._serialize_slot_dir(data_dir, "internal"),
                    "slot_build_dir": self._serialize_slot_dir(build_dir, "internal"),
                    "slot_is_initialized": initialized,
                    "slot_created_at": now,
                    "slot_last_opened_at": now if slot_key == "internal1" else "",
                },
            )

        for slot_key in EXTERNAL_SLOT_KEYS:
            if slot_key in existing_slots:
                continue
            self._add_record(
                "SiteSlot",
                {
                    "slot_key": slot_key,
                    "slot_label": _default_slot_label(slot_key),
                    "slot_mode": "external",
                    "slot_data_dir": "",
                    "slot_build_dir": "",
                    "slot_is_initialized": False,
                    "slot_created_at": now,
                    "slot_last_opened_at": "",
                },
            )

    def bootstrap_registry(self) -> Dict[str, Any]:
        """Initialize storage/site_registry MFDB v1.40, migrate legacy data, and seed fixed 5+5 slots."""
        self.base_paths.storage_dir.mkdir(parents=True, exist_ok=True)
        self.base_paths.site_registry_dir.mkdir(parents=True, exist_ok=True)
        self.base_paths.site_registry_data_dir.mkdir(parents=True, exist_ok=True)

        migrated = False
        with self._registry_lock():
            migrated = self._migrate_legacy_single_site()
            if not self.base_paths.site_registry_manifest_path.exists():
                mfdb_core_create_database(
                    root_dir=str(self.base_paths.site_registry_dir),
                    db_name="site_registry",
                    entities=get_site_registry_entities(),
                    db_description="IntegrityCMS Multi-Site Slotted Router MFDB",
                    schema_version="1.0.0",
                    author="Elton Boehnen",
                    mfdb_version="1.40",
                )
                mfdb_core_enable_ref_integrity(self._registry_manifest_str)
            self._seed_registry_rows_unlocked()

        recovery_fallback = False
        try:
            active_paths = self.resolve_active_paths()
            bootstrap_cms(active_paths)
            self.recovery_notice = ""
        except (OSError, ValueError) as exc:
            active_paths = self._fallback_internal1_paths(exc)
            recovery_fallback = True
        self._mark_slot_initialized(active_paths.site_key)
        errors = mfdb_core_deep_verify(self._registry_manifest_str)
        return {
            "manifest_path": self._registry_manifest_str,
            "migrated_legacy": migrated,
            "active_site_key": active_paths.site_key,
            "recovery_fallback": recovery_fallback,
            "verify_errors": errors,
        }

    def _slot_manifest_exists(self, data_dir_str: str) -> bool:
        """Perform slot manifest exists on SiteRegistryService."""
        resolved = self._resolve_slot_dir(data_dir_str)
        if resolved is None:
            return False
        try:
            return (resolved / "site_master" / "105a.mfdb.bejson").exists()
        except OSError as exc:
            LOGGER.debug("Unable to stat slot manifest for %s: %s", resolved.name, type(exc).__name__)
            return False

    def mark_slot_initialized(self, slot_key: str) -> None:
        """Perform mark slot initialized on SiteRegistryService."""
        now = utc_now_iso()
        with self._registry_lock():
            for row in self._load_records("SiteSlot"):
                if row.get(FIELDS.SLOT_KEY) == slot_key:
                    mfdb_core_update_entity_record_105(
                        self._registry_manifest_str, "SiteSlot", row[FIELDS.RECORD_UUID], "slot_is_initialized", True
                    )
                    mfdb_core_update_entity_record_105(
                        self._registry_manifest_str, "SiteSlot", row[FIELDS.RECORD_UUID], "slot_last_opened_at", now
                    )
                    return

    def _mark_slot_initialized(self, slot_key: str) -> None:
        """Perform mark slot initialized on SiteRegistryService."""
        self.mark_slot_initialized(slot_key)

    def get_config(self) -> Dict[str, str]:
        """Return config."""
        if not self.base_paths.site_registry_manifest_path.exists():
            self.bootstrap_registry()
        return (
            {config_row[FIELDS.REG_KEY]: str(config_row.get(FIELDS.REG_VALUE)
            or "") for config_row in self._load_records("SiteRegistryConfig")}
        )

    def list_slots(self, mode: Optional[str] = None) -> List[Dict[str, Any]]:
        """List slots."""
        if not self.base_paths.site_registry_manifest_path.exists():
            self.bootstrap_registry()
        rows = self._load_records("SiteSlot")
        if mode in ("internal", "external"):
            rows = [slot_row for slot_row in rows if slot_row.get(FIELDS.SLOT_MODE) == mode]
        for slot_row in rows:
            slot_row[FIELDS.SLOT_IS_INITIALIZED] = (
                self._slot_manifest_exists(str(slot_row.get(FIELDS.SLOT_DATA_DIR)
                or ""))
            )
        order_map = {slot_key: idx for idx, slot_key in enumerate(ALL_SLOT_KEYS)}
        rows.sort(key=lambda slot_row: order_map.get(str(slot_row.get(FIELDS.SLOT_KEY, "")), 999))
        return rows

    def _compute_slot_dirs(self, slot_key: str, cfg: Dict[str, str]) -> Tuple[str, Path, Path]:
        """Compute slot dirs."""
        if slot_key in INTERNAL_SLOT_KEYS:
            slot_base = self.base_paths.resolve_confined(slot_key, self.base_paths.storage_dir)
            return "internal", slot_base / "data", slot_base / "build"
        if slot_key in EXTERNAL_SLOT_KEYS:
            raw_root = cfg.get("external_build_root", "").strip()
            if not raw_root:
                raise ValueError("External build root is not configured.")
            ext_root = validate_external_build_root(raw_root, self.base_paths.root)
            slot_base = self.base_paths.resolve_confined(slot_key, ext_root)
            return "external", slot_base / "data", slot_base / "build"
        raise ValueError(f"Unsupported site slot key: {slot_key!r}")

    def resolve_slot_paths(self, slot_key: Optional[str] = None) -> CMSPaths:
        """Resolve slot paths."""
        cfg = self.get_config()
        target_key = (slot_key or cfg.get("active_site_key") or "internal1").strip()
        mode, data_dir, build_dir = self._compute_slot_dirs(target_key, cfg)
        return self.base_paths.with_slot(target_key, mode, data_dir, build_dir)

    def resolve_active_paths(self) -> CMSPaths:
        """Resolve active paths."""
        return self.resolve_slot_paths(None)

    def _rebind_preview(self, preview_manager: Optional[Any], target_paths: CMSPaths) -> None:
        """Perform rebind preview on SiteRegistryService."""
        if preview_manager is None:
            return
        if hasattr(preview_manager, "rebind"):
            preview_manager.rebind(target_paths)
            return
        if hasattr(preview_manager, "stop"):
            preview_manager.stop()
        if hasattr(preview_manager, "paths"):
            preview_manager.paths = target_paths

    @contextmanager
    def _acquire_slot_lock(self, current_paths: Optional[CMSPaths], operation_name: str) -> Iterator[None]:
        """Perform acquire slot lock on SiteRegistryService."""
        if current_paths is None:
            yield
            return
        with acquire_operation_lock(current_paths, operation_name=operation_name):
            yield

    def _fallback_internal1_paths(self, reason: Exception) -> CMSPaths:
        """Perform fallback internal1 paths on SiteRegistryService."""
        self.recovery_notice = (
            f"External build root unavailable ({reason}); booted in recovery mode on internal1. "
            "Visit /build-config to restore."
        )
        LOGGER.warning("%s", self.recovery_notice)
        slot_base = self.base_paths.resolve_confined("internal1", self.base_paths.storage_dir)
        fallback_paths = self.base_paths.with_slot("internal1", "internal", slot_base / "data", slot_base / "build")
        bootstrap_cms(fallback_paths)
        return fallback_paths

    def resolve_startup_paths(self) -> CMSPaths:
        """Resolve startup paths."""
        if self.recovery_notice:
            slot_base = self.base_paths.resolve_confined("internal1", self.base_paths.storage_dir)
            return self.base_paths.with_slot("internal1", "internal", slot_base / "data", slot_base / "build")
        try:
            paths = self.resolve_active_paths()
            self.recovery_notice = ""
            return paths
        except (OSError, ValueError) as exc:
            return self._fallback_internal1_paths(exc)

    def _commit_slot_switch(self, target_key: str, mode: str, data_dir: Path, build_dir: Path) -> None:
        """Perform commit slot switch on SiteRegistryService."""
        with self._registry_lock():
            self._set_config_unlocked("active_site_key", target_key)
            self._set_config_unlocked("build_mode", mode)
            now = utc_now_iso()
            for row in self._load_records("SiteSlot"):
                if row.get(FIELDS.SLOT_KEY) == target_key:
                    mfdb_core_update_entity_record_batch_105(
                        self._registry_manifest_str,
                        "SiteSlot",
                        row[FIELDS.RECORD_UUID],
                        {
                            "slot_data_dir": self._serialize_slot_dir(data_dir, mode),
                            "slot_build_dir": self._serialize_slot_dir(build_dir, mode),
                            "slot_is_initialized": True,
                            "slot_last_opened_at": now,
                        },
                    )
                    break

    def switch_active_slot(
        self,
        slot_key: str,
        current_paths: Optional[CMSPaths] = None,
        preview_manager: Optional[Any] = None,
    ) -> CMSPaths:
        """Switch active site slot atomically under operation lock, bootstrap its MFDB, and rebind preview."""
        with self._acquire_slot_lock(current_paths, "site_switch"):
            target_key = slot_key.strip()
            cfg = self.get_config()
            mode, data_dir, build_dir = self._compute_slot_dirs(target_key, cfg)
            target_paths = self.base_paths.with_slot(target_key, mode, data_dir, build_dir)
            bootstrap_cms(target_paths)
            self._commit_slot_switch(target_key, mode, data_dir, build_dir)
            self.recovery_notice = ""
            self._rebind_preview(preview_manager, target_paths)
            return target_paths

    def _persist_external_slots(self, ext_root: Path) -> None:
        """Perform persist external slots on SiteRegistryService."""
        with self._registry_lock():
            self._set_config_unlocked("build_mode", "external")
            self._set_config_unlocked("external_build_root", str(ext_root))
            for row in self._load_records("SiteSlot"):
                key = str(row.get(FIELDS.SLOT_KEY, ""))
                if key not in EXTERNAL_SLOT_KEYS:
                    continue
                slot_base = self.base_paths.resolve_confined(key, ext_root)
                data_dir = slot_base / "data"
                build_dir = slot_base / "build"
                is_init = (data_dir / "site_master" / "105a.mfdb.bejson").exists()
                mfdb_core_update_entity_record_105(
                    self._registry_manifest_str,
                    "SiteSlot",
                    row[FIELDS.RECORD_UUID],
                    "slot_data_dir",
                    str(data_dir)
                )
                mfdb_core_update_entity_record_105(
                    self._registry_manifest_str,
                    "SiteSlot",
                    row[FIELDS.RECORD_UUID],
                    "slot_build_dir",
                    str(build_dir)
                )
                mfdb_core_update_entity_record_105(
                    self._registry_manifest_str,
                    "SiteSlot",
                    row[FIELDS.RECORD_UUID],
                    "slot_is_initialized",
                    is_init
                )

    def configure_build_mode(
        self,
        build_mode: str,
        external_build_root: str = "",
        current_paths: Optional[CMSPaths] = None,
        preview_manager: Optional[Any] = None,
    ) -> CMSPaths:
        """Set Internal or External build mode (with EXTERNAL_BUILD_ROOT) atomically under operation lock."""
        mode = build_mode.strip().lower()
        if mode not in ("internal", "external"):
            raise ValueError(f"Invalid build mode: {build_mode!r}")

        with self._acquire_slot_lock(current_paths, "build_mode_switch"):
            cfg = self.get_config()
            current_key = cfg.get("active_site_key", "internal1")
            prev_mode = cfg.get("build_mode", "internal")
            prev_ext_root = cfg.get("external_build_root", "")
            try:
                if mode == "external":
                    ext_root = validate_external_build_root(external_build_root, self.base_paths.root)
                    ext_root.mkdir(parents=True, exist_ok=True)
                    self._persist_external_slots(ext_root)
                    next_key = current_key if current_key in EXTERNAL_SLOT_KEYS else "external1"
                    return self.switch_active_slot(next_key, current_paths=None, preview_manager=preview_manager)

                with self._registry_lock():
                    self._set_config_unlocked("build_mode", "internal")
                next_key = current_key if current_key in INTERNAL_SLOT_KEYS else "internal1"
                return self.switch_active_slot(next_key, current_paths=None, preview_manager=preview_manager)
            except BaseException:
                with self._registry_lock():
                    self._set_config_unlocked("build_mode", prev_mode)
                    self._set_config_unlocked("external_build_root", prev_ext_root)
                raise

    def rename_slot(self, slot_key: str, new_label: str) -> Dict[str, Any]:
        """Update human-friendly display label for one of the fixed 5+5 slots."""
        cleaned = new_label.strip()
        if not cleaned:
            raise ValueError("Slot label cannot be empty.")
        if slot_key not in ALL_SLOT_KEYS:
            raise ValueError(f"Unknown site slot key: {slot_key!r}")
        with self._registry_lock():
            for row in self._load_records("SiteSlot"):
                if row.get(FIELDS.SLOT_KEY) == slot_key:
                    mfdb_core_update_entity_record_105(
                        self._registry_manifest_str,
                        "SiteSlot",
                        row[FIELDS.RECORD_UUID],
                        "slot_label",
                        cleaned
                    )
                    return {"slot_key": slot_key, "slot_label": cleaned}
        raise ValueError(f"Slot record not found: {slot_key!r}")

    def get_shell_context(self, active_paths: Optional[CMSPaths] = None) -> Dict[str, Any]:
        """Return active slot + mode slot options for the Admin Shell sidebar combo box."""
        cfg = self.get_config()
        mode = active_paths.build_mode if active_paths is not None else cfg.get("build_mode", "internal")
        active_key = active_paths.site_key if active_paths is not None else cfg.get("active_site_key", "internal1")
        return {
            "active_site_key": active_key,
            "build_mode": mode,
            "external_build_root": cfg.get("external_build_root", ""),
            "mode_slots": self.list_slots(mode=mode),
        }

    @staticmethod
    def _copy_slot_data_safe(source_data_dir: Path, staging_data_dir: Path) -> Tuple[int, int]:
        """Copy slot data safe."""
        skip_top_dirs = {"tmp", "logs"}
        files_copied = 0
        bytes_copied = 0
        for src_file in source_data_dir.rglob("*"):
            if src_file.is_symlink() or not src_file.is_file():
                continue
            rel_path = src_file.relative_to(source_data_dir)
            if not rel_path.parts:
                continue
            if rel_path.parts[0] in skip_top_dirs:
                continue
            if any(part.startswith(".") for part in rel_path.parts):
                continue
            if src_file.name.endswith(".lock") or src_file.name.endswith(".tmp"):
                continue
            dest_file = staging_data_dir / rel_path
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dest_file)
            files_copied += 1
            bytes_copied += src_file.stat().st_size
        return files_copied, bytes_copied

    def _promote_cloned_data_dir(self, staging_data_dir: Path, target_data_dir: Path) -> None:
        """Perform promote cloned data dir on SiteRegistryService."""
        prev_backup: Optional[Path] = None
        if target_data_dir.exists():
            prev_backup = Path(
                tempfile.mkdtemp(prefix=".slot_prev_", dir=str(target_data_dir.parent))
            )
            shutil.rmtree(prev_backup)
            target_data_dir.rename(prev_backup)
        try:
            staging_data_dir.rename(target_data_dir)
        except OSError:
            if prev_backup is not None and prev_backup.exists() and not target_data_dir.exists():
                prev_backup.rename(target_data_dir)
            raise
        if prev_backup is not None and prev_backup.exists():
            shutil.rmtree(prev_backup, ignore_errors=True)

    def clone_slot(
        self,
        source_slot_key: str,
        target_slot_key: str,
        overwrite: bool = False,
    ) -> Dict[str, Any]:
        """Clone an initialized site slot (MFDB + content_bodies + assets + apps) into another slot."""
        src_key = (source_slot_key or "").strip()
        dst_key = (target_slot_key or "").strip()
        if src_key not in ALL_SLOT_KEYS:
            raise ValueError(f"Unknown source site slot key: {src_key!r}")
        if dst_key not in ALL_SLOT_KEYS:
            raise ValueError(f"Unknown target site slot key: {dst_key!r}")
        if src_key == dst_key:
            raise ValueError("Source and target site slots must be different.")

        cfg = self.get_config()
        src_mode, src_data_dir, src_build_dir = self._compute_slot_dirs(src_key, cfg)
        dst_mode, dst_data_dir, dst_build_dir = self._compute_slot_dirs(dst_key, cfg)
        source_paths = self.base_paths.with_slot(src_key, src_mode, src_data_dir, src_build_dir)
        target_paths = self.base_paths.with_slot(dst_key, dst_mode, dst_data_dir, dst_build_dir)

        if not source_paths.manifest_path.exists():
            raise ValueError(f"Source slot {src_key!r} is not initialized.")
        if target_paths.manifest_path.exists() and not overwrite:
            raise ValueError(f"Target slot {dst_key!r} is already initialized; pass overwrite=True to replace it.")

        ordered_locks = sorted(
            [(src_key, source_paths, "slot_clone_src"), (dst_key, target_paths, "slot_clone_dst")],
            key=lambda item: item[0],
        )
        with ExitStack() as lock_stack:
            for _slot_name, slot_paths, lock_op in ordered_locks:
                lock_stack.enter_context(self._acquire_slot_lock(slot_paths, lock_op))
            with self._registry_lock():
                dst_data_dir.parent.mkdir(parents=True, exist_ok=True)
                staging_dir = Path(tempfile.mkdtemp(prefix=".slot_clone_", dir=str(dst_data_dir.parent)))
                try:
                    files_copied, bytes_copied = self._copy_slot_data_safe(src_data_dir, staging_dir)
                    staged_manifest = staging_dir / "site_master" / "105a.mfdb.bejson"
                    verify_errors = mfdb_core_deep_verify(str(staged_manifest))
                    if verify_errors:
                        raise ValueError(
                            f"Cloned MFDB verification failed with {len(verify_errors)} error(s); target "
                            "slot untouched."
                        )
                    self._promote_cloned_data_dir(staging_dir, dst_data_dir)
                finally:
                    if staging_dir.exists():
                        shutil.rmtree(staging_dir, ignore_errors=True)

                if dst_build_dir.exists() and not dst_build_dir.is_symlink():
                    shutil.rmtree(dst_build_dir, ignore_errors=True)
                target_paths.ensure_runtime_dirs()
                clear_db_caches(target_paths.manifest_path)
                now = utc_now_iso()
                for row in self._load_records("SiteSlot"):
                    if row.get(FIELDS.SLOT_KEY) == dst_key:
                        mfdb_core_update_entity_record_batch_105(
                            self._registry_manifest_str,
                            "SiteSlot",
                            row[FIELDS.RECORD_UUID],
                            {
                                "slot_data_dir": self._serialize_slot_dir(dst_data_dir, dst_mode),
                                "slot_build_dir": self._serialize_slot_dir(dst_build_dir, dst_mode),
                                "slot_is_initialized": True,
                                "slot_last_opened_at": now,
                            },
                        )
                        break

        return {
            "source_slot": src_key,
            "target_slot": dst_key,
            "files_copied": files_copied,
            "bytes_copied": bytes_copied,
            "overwrite": overwrite,
            "verify_errors": 0,
        }

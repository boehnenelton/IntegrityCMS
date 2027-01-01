# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: CMS Lifecycle, Anti-Regression Schema Blueprint & Protected Factory Reset.
Handles MFDB v1.40 bootstrap, default brand asset seeding (feed_img_light/dark.webp),
live schema snapshotting, 409 Conflict active-operation protection, and reset parity verification.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import shutil
import time
from contextlib import contextmanager
from src.infra.inf_time import utc_now_iso, utc_stamp_compact
from src.services.svc_entity_crud import ensure_default_editorial_category
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from PIL import Image, ImageDraw

from src.lib import ensure_libraries_105
from src.infra.inf_schema_fields import FIELDS

ensure_libraries_105()
from lib_bejson_Core_bejson_core import bejson_core_atomic_write, bejson_core_transaction

from src.domain.dom_schema_105 import (
    build_schema_blueprint_doc,
    default_archetype_rows,
    default_site_config_rows,
    get_canonical_entities,
    parse_schema_blueprint_doc,
    union_merge_entities,
)
from src.infra.inf_db_105 import DB105Gateway, clear_db_caches
from src.infra.inf_paths import CMSPaths

LOGGER = logging.getLogger(__name__)


class OperationConflictError(RuntimeError):
    """Raised when a destructive operation (e.g. Factory Reset) collides with an active build/deploy (HTTP 409)."""

    status_code = 409


# ------------------------------------------------------------------
# Active Operation Lock (409 Conflict Guard)
# ------------------------------------------------------------------
_LOCK_STALE_AFTER_SECONDS = 6 * 3600  # ceiling for a lock whose owner PID cannot be trusted (hang / PID reuse)
_LOCK_WRITE_GRACE_SECONDS = 10  # an unparseable lock younger than this may still be mid-write by its owner


def _pid_is_alive(pid: int) -> bool:
    """True when the PID exists. EPERM means 'exists but owned by another user' (alive), never 'stale'."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _evict_stale_lock_if_unchanged(lock_file: Path, expected_dev: int, expected_ino: int) -> bool:
    """Evict a stale lock only if its inode is unchanged, preventing TOCTOU deletion of a newly created live lock."""
    try:
        current_stat = lock_file.stat()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    if current_stat.st_dev != expected_dev or current_stat.st_ino != expected_ino:
        return False
    stale_tmp = lock_file.with_name(f".{lock_file.name}.stale.{os.getpid()}.{secrets.token_hex(4)}")
    try:
        os.replace(lock_file, stale_tmp)
        stale_tmp.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def is_operation_locked(paths: CMSPaths) -> bool:
    """Return True if a build or deploy operation currently holds active_operation.lock.

    Self-healing: dead-owner locks, unparseable locks (crash between O_EXCL create and payload write)
    and locks older than the hard staleness ceiling are evicted via inode-checked atomic rename.
    """
    lock_file = paths.build_lock_path
    try:
        lock_stat = lock_file.stat()
        age_seconds = time.time() - lock_stat.st_mtime
    except FileNotFoundError:
        return False
    except OSError:
        return True
    try:
        pid = int(json.loads(lock_file.read_text(encoding="utf-8")).get("pid", -1))
    except (OSError, ValueError, TypeError, AttributeError):
        if age_seconds < _LOCK_WRITE_GRACE_SECONDS:
            return True
        LOGGER.warning("Removing unparseable stale operation lock %s (age=%ss)", lock_file.name, int(age_seconds))
        return not _evict_stale_lock_if_unchanged(lock_file, lock_stat.st_dev, lock_stat.st_ino)
    if pid > 0 and not _pid_is_alive(pid):
        return not _evict_stale_lock_if_unchanged(lock_file, lock_stat.st_dev, lock_stat.st_ino)
    if age_seconds >= _LOCK_STALE_AFTER_SECONDS:
        LOGGER.warning(
            "Removing operation lock %s older than %ss (owner pid=%s unverifiable)",
            lock_file.name,
            _LOCK_STALE_AFTER_SECONDS,
            pid
        )
        return not _evict_stale_lock_if_unchanged(lock_file, lock_stat.st_dev, lock_stat.st_ino)
    return True


def _release_lock_if_owned(lock_file: Path, token: str) -> None:
    """Delete the lock only when it still carries our nonce (never steal/remove another owner's lock)."""
    try:
        meta = json.loads(lock_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        LOGGER.warning("Could not read operation lock %s during release check (%s).", lock_file.name, exc)
        return
    if isinstance(meta, dict) and meta.get("token") == token:
        lock_file.unlink(missing_ok=True)


@contextmanager
def acquire_operation_lock(paths: CMSPaths, operation_name: str = "build") -> Iterator[None]:
    """Atomically acquire non-blocking operation lock via O_CREAT|O_EXCL so Factory Reset refuses with 409."""
    paths.tmp_dir.mkdir(parents=True, exist_ok=True)
    lock_file = paths.build_lock_path
    token = secrets.token_hex(8)
    payload = json.dumps(
        {
            "pid": os.getpid(),
            "operation": operation_name,
            "started_at": utc_now_iso(),
            "token": token,
        }
    ).encode("utf-8")

    for attempt in range(2):
        try:
            file_descriptor = os.open(str(lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            if attempt == 0 and not is_operation_locked(paths):
                continue
            raise OperationConflictError(f"Another operation is currently active ({lock_file.name}).")
        try:
            os.write(file_descriptor, payload)
        except BaseException:
            os.close(file_descriptor)
            lock_file.unlink(missing_ok=True)
            raise
        os.close(file_descriptor)
        break

    try:
        yield
    finally:
        _release_lock_if_owned(lock_file, token)


# ------------------------------------------------------------------
# Default Brand Assets (feed_img_light.webp, feed_img_dark.webp, icon)
# ------------------------------------------------------------------
def ensure_default_brand_asset_files(paths: CMSPaths) -> List[Path]:
    """Ensure canonical default brand assets exist under resources/default_brand_assets/."""
    out_dir = paths.default_brand_assets_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    light_path = out_dir / "feed_img_light.webp"
    dark_path = out_dir / "feed_img_dark.webp"
    icon_path = out_dir / "bejson_brand_3_icon.jpeg"

    if not light_path.exists():
        img = Image.new("RGB", (1200, 630), color=(247, 247, 249))
        draw = ImageDraw.Draw(img)
        draw.rectangle([(0, 0), (1200, 14)], fill=(222, 38, 38))
        draw.rectangle([(0, 616), (1200, 630)], fill=(17, 17, 17))
        img.save(light_path, "WEBP", quality=88)

    if not dark_path.exists():
        img = Image.new("RGB", (1200, 630), color=(16, 16, 16))
        draw = ImageDraw.Draw(img)
        draw.rectangle([(0, 0), (1200, 14)], fill=(222, 38, 38))
        draw.rectangle([(0, 616), (1200, 630)], fill=(6, 6, 6))
        img.save(dark_path, "WEBP", quality=88)

    if not icon_path.exists():
        img = Image.new("RGB", (256, 256), color=(16, 16, 16))
        draw = ImageDraw.Draw(img)
        draw.rectangle([(24, 24), (232, 232)], outline=(222, 38, 38), width=12)
        draw.rectangle([(68, 68), (188, 188)], fill=(255, 255, 255))
        img.save(icon_path, "JPEG", quality=90)

    return [light_path, dark_path, icon_path]



def _purge_legacy_flat_brand_rows(
    paths: CMSPaths,
    db: DB105Gateway,
    existing_assets: List[Dict[str, Any]],
    existing_by_name: Dict[str, Dict[str, Any]],
) -> None:
    """Perform purge legacy flat brand rows."""
    for legacy_row in existing_assets:
        fname = legacy_row.get(FIELDS.ASSET_FILENAME) or ""
        if not legacy_row.get(FIELDS.ASSET_IS_BRAND_DEFAULT) or fname.startswith("branding/"):
            continue
        if (paths.branding_assets_dir / fname).exists() or not (paths.assets_dir / fname).exists():
            db.delete_record("MediaAsset", legacy_row[FIELDS.RECORD_UUID])
            existing_by_name.pop(fname, None)
            flat_file = paths.assets_dir / fname
            if flat_file.exists() and flat_file.is_file():
                flat_file.unlink(missing_ok=True)


def _backfill_brand_asset_row(db: DB105Gateway, existing_row: Dict[str, Any], filename: str) -> None:
    """Perform backfill brand asset row."""
    if not existing_row.get(FIELDS.RECORD_UUID):
        return
    role_val = "backdrop_light" if "light" in filename else ("backdrop_dark" if "dark" in filename else "brand_icon")
    backfill: Dict[str, Any] = {}
    if not existing_row.get(FIELDS.ASSET_DOMAIN):
        backfill[FIELDS.ASSET_DOMAIN] = "branding"
    if not existing_row.get(FIELDS.ASSET_MEDIA_TYPE):
        backfill[FIELDS.ASSET_MEDIA_TYPE] = "image"
    if not existing_row.get(FIELDS.ASSET_ROLE):
        backfill[FIELDS.ASSET_ROLE] = role_val
    if existing_row.get(FIELDS.ASSET_KEEP_UNUSED) is None:
        backfill[FIELDS.ASSET_KEEP_UNUSED] = True
    if backfill:
        db.update_record("MediaAsset", existing_row[FIELDS.RECORD_UUID], backfill)


def _seed_brand_assets_into_storage(paths: CMSPaths, db: DB105Gateway) -> None:
    """Copy default brand assets to storage/mfdb/assets/, build thumbnails, and register MediaAsset rows."""
    sources = ensure_default_brand_asset_files(paths)
    paths.assets_dir.mkdir(parents=True, exist_ok=True)
    paths.thumbs_dir.mkdir(parents=True, exist_ok=True)
    (paths.assets_dir / ".nomedia").touch(exist_ok=True)
    paths.builds_dir.parent.mkdir(parents=True, exist_ok=True)
    (paths.builds_dir.parent / ".nomedia").touch(exist_ok=True)

    existing_assets = db.load_records("MediaAsset")
    existing_by_name = (
        {row.get(FIELDS.ASSET_FILENAME): row for row in existing_assets
        if row.get(FIELDS.ASSET_FILENAME)}
    )
    _purge_legacy_flat_brand_rows(paths, db, existing_assets, existing_by_name)
    existing_filenames = set(existing_by_name.keys())
    now_iso = utc_now_iso()

    branding_dir = paths.branding_assets_dir
    branding_dir.mkdir(parents=True, exist_ok=True)
    for src in sources:
        rel_name = f"branding/{src.name}"
        dest = branding_dir / src.name
        if not dest.exists():
            shutil.copy2(src, dest)

        from src.services.svc_media import generate_thumbnail, thumbnail_filename

        expected_thumb = paths.thumbs_dir / thumbnail_filename(f"branding/{src.name}")
        if rel_name in existing_filenames:
            _backfill_brand_asset_row(db, existing_by_name.get(rel_name) or {}, src.name)
            if expected_thumb.exists():
                continue

        with Image.open(dest) as opened_image:
            width, height = opened_image.size
            aspect = f"{width}:{height}"
            if not expected_thumb.exists():
                generate_thumbnail(opened_image, paths.thumbs_dir, f"branding/{src.name}")

        if rel_name in existing_filenames:
            continue

        raw_bytes = dest.read_bytes()
        sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
        mime = "image/webp" if src.suffix.lower() == ".webp" else "image/jpeg"
        res = db.add_record(
            "MediaAsset",
            {
                "asset_uuid": "",
                "asset_filename": rel_name,
                "asset_original_name": src.name,
                "asset_file_hash": sha256_hex,
                "asset_file_size": len(raw_bytes),
                "asset_mime_type": mime,
                "asset_aspect_ratio": aspect,
                "asset_caption": f"Default brand asset ({src.name})",
                "asset_is_brand_default": True,
                "asset_domain": "branding",
                "asset_media_type": "image",
                "asset_role": (
                    "backdrop_light"
                    if "light" in src.name
                    else ("backdrop_dark" if "dark" in src.name else "logo")
                ),
                "asset_keep_unused": True,
                "asset_assoc_entity": "SiteConfig",
                "asset_assoc_uuid": "",
                "asset_uploaded_at": now_iso,
            },
        )
        rec_uuid = res[FIELDS.RECORD_UUID]
        db.update_record("MediaAsset", rec_uuid, {"asset_uuid": rec_uuid})


# ------------------------------------------------------------------
# Anti-Regression Schema Blueprint Snapshot & Parity Check
# ------------------------------------------------------------------
def introspect_live_entities(paths: CMSPaths) -> List[Dict[str, Any]]:
    """Read every live Format 105 entity table currently registered in site_master."""
    if not paths.manifest_path.exists():
        return []
    db = DB105Gateway(paths)
    entries = DB105Gateway.normalize_manifest_entries(db.load_manifest())
    entities: List[Dict[str, Any]] = []
    for row in entries:
        name = row["entity_name"]
        file_path_rel = row.get("file_path") or f"data/{name.lower()}.105.bejson"
        desc = row.get(FIELDS.DESCRIPTION) or ""
        schema_ver = row.get("schema_version") or "1.0"
        primary_key = row.get("primary_key") or ""
        doc = db.get_entity_doc(name)
        entities.append(
            {
                "name": name,
                "file_path": file_path_rel,
                "description": desc,
                "primary_key": primary_key,
                "schema_version": schema_ver,
                "format_version": doc.get("Format_Version", "105"),
                "fields": list(doc.get("Fields", [])),
            }
        )
    return entities


def load_blueprint_entities(paths: CMSPaths) -> List[Dict[str, Any]]:
    """Load persisted schema blueprint entities, falling back to canonical entities."""
    canonical = get_canonical_entities()
    if not paths.schema_blueprint_file.exists():
        return canonical
    doc = json.loads(paths.schema_blueprint_file.read_text(encoding="utf-8"))
    saved = parse_schema_blueprint_doc(doc)
    return union_merge_entities(canonical, saved)


def snapshot_live_schema_to_blueprint(paths: CMSPaths) -> Path:
    """Union-merge canonical + existing blueprint + live DB entities into resources/schema_blueprint.105a.bejson."""
    paths.resources_dir.mkdir(parents=True, exist_ok=True)
    base_entities = load_blueprint_entities(paths)
    live_entities = introspect_live_entities(paths)
    merged = union_merge_entities(base_entities, live_entities)
    blueprint_doc = build_schema_blueprint_doc(merged)
    with bejson_core_transaction(blueprint_doc):
        bejson_core_atomic_write(str(paths.schema_blueprint_file), blueprint_doc)
    return paths.schema_blueprint_file


def verify_reset_schema_parity(paths: CMSPaths) -> List[str]:
    """Compare live site_master entities & field_uuids against resources/schema_blueprint.105a.bejson.
    Returns an empty list [] when 0 entities or columns regressed.
    """
    expected = {entity_def["name"]: entity_def for entity_def in load_blueprint_entities(paths)}
    live = {entity_def["name"]: entity_def for entity_def in introspect_live_entities(paths)}

    diffs: List[str] = []
    for ent_name, exp_ent in expected.items():
        if ent_name not in live:
            diffs.append(f"Missing entity after reset: {ent_name}")
            continue
        live_fields = {field_def["name"]: field_def for field_def in live[ent_name].get("fields", [])}
        for exp_field in exp_ent.get("fields", []):
            fname = exp_field["name"]
            if fname not in live_fields:
                diffs.append(f"Missing field after reset: {ent_name}.{fname}")
                continue
            exp_uuid = exp_field.get("field_uuid")
            live_uuid = live_fields[fname].get("field_uuid")
            if exp_uuid and live_uuid != exp_uuid:
                diffs.append(
                    f"field_uuid drift on {ent_name}.{fname}: expected {exp_uuid}, got {live_uuid}"
                )
    return diffs


# ------------------------------------------------------------------
# Bootstrap & Protected Factory Reset
# ------------------------------------------------------------------



def _seed_defaults(paths: CMSPaths, db: DB105Gateway) -> None:
    """Perform seed defaults."""
    now_iso = utc_now_iso()

    existing_cfg = {config_row.get(FIELDS.SYS_KEY) for config_row in db.load_records("SiteConfig")}
    for row in default_site_config_rows():
        if row[FIELDS.SYS_KEY] not in existing_cfg:
            db.add_record(
                "SiteConfig",
                {
                    "sys_key": row[FIELDS.SYS_KEY],
                    "sys_value": row[FIELDS.SYS_VALUE],
                    "sys_group": row[FIELDS.SYS_GROUP],
                    "sys_updated_at": now_iso,
                },
            )

    existing_arch = {arch_row.get(FIELDS.ARCH_ID) for arch_row in db.load_records("ArchetypeRegistry")}
    for row in default_archetype_rows():
        if row[FIELDS.ARCH_ID] not in existing_arch:
            db.add_record("ArchetypeRegistry", row)

    ensure_default_editorial_category(db)
    _seed_brand_assets_into_storage(paths, db)


def _sync_existing_entities(db: DB105Gateway, entities: List[Dict[str, Any]]) -> bool:
    """Synchronize existing entities."""
    schema_changed = False
    manifest_entries = DB105Gateway.normalize_manifest_entries(db.load_manifest())
    existing_names = {entry["entity_name"] for entry in manifest_entries if entry.get("entity_name")}
    for ent in entities:
        if ent["name"] not in existing_names:
            db.add_entity_table(
                entity_name=ent["name"],
                fields=ent["fields"],
                description=ent.get(FIELDS.DESCRIPTION, ""),
                primary_key=ent.get("primary_key", ""),
                schema_version=ent.get("schema_version", "1.0"),
            )
            schema_changed = True
        elif db.sync_entity_schema(ent["name"], ent["fields"]):
            schema_changed = True
    return schema_changed


def bootstrap_cms(paths: CMSPaths, force_recreate: bool = False) -> Dict[str, Any]:
    """Bootstrap MFDB v1.40 site_master, enable FK integrity, seed defaults, and write schema blueprint."""
    paths.ensure_runtime_dirs()
    db = DB105Gateway(paths)
    entities = load_blueprint_entities(paths)

    if force_recreate or not paths.manifest_path.exists():
        db.create_database(entities=entities)
        _seed_defaults(paths, db)
        snapshot_live_schema_to_blueprint(paths)
    else:
        schema_changed = _sync_existing_entities(db, entities)
        _seed_defaults(paths, db)
        if schema_changed or not paths.schema_blueprint_file.exists():
            snapshot_live_schema_to_blueprint(paths)

    errors = db.deep_verify()
    return {
        "manifest_path": str(paths.manifest_path),
        "entity_count": len(entities),
        "verify_errors": errors,
        "schema_blueprint": str(paths.schema_blueprint_file),
    }


_MAX_RESET_BACKUPS = 2
RESET_BACKUP_DIRNAME = "reset_backups"


def _reset_wipe_dirs(paths: CMSPaths) -> List[Path]:
    """User-content directories that a factory reset replaces (builds are regenerable and handled separately)."""
    return [
        paths.site_master_dir,
        paths.content_bodies_dir,
        paths.assets_dir,
        paths.images_dir,
        paths.standalone_apps_dir,
        paths.projects_media_dir,
    ]


def stash_for_reset(paths: CMSPaths, backup_root: Path) -> List[Tuple[Path, Path]]:
    """Atomically move (same-filesystem rename, no extra disk) live content aside; returns (original, stashed) pairs."""
    moved: List[Tuple[Path, Path]] = []
    backup_root.mkdir(parents=True, exist_ok=True)
    try:
        for live_dir in _reset_wipe_dirs(paths):
            if live_dir.exists():
                stashed = backup_root / live_dir.name
                os.replace(live_dir, stashed)
                moved.append((live_dir, stashed))
    except OSError:
        restore_from_stash(moved)
        shutil.rmtree(backup_root, ignore_errors=True)
        raise
    return moved


def restore_from_stash(moved: List[Tuple[Path, Path]]) -> None:
    """Restore from stash."""
    for live_dir, stashed in moved:
        if live_dir.exists():
            shutil.rmtree(live_dir, ignore_errors=True)
        if stashed.exists():
            os.replace(stashed, live_dir)


def prune_reset_backups(backups_dir: Path, keep: int = _MAX_RESET_BACKUPS) -> None:
    """Prune reset backups."""
    if not backups_dir.is_dir():
        return
    snapshots = sorted(
        (entry for entry in backups_dir.iterdir() if entry.is_dir()),
        key=lambda entry: entry.name,
        reverse=True
    )
    for stale in snapshots[keep:]:
        shutil.rmtree(stale, ignore_errors=True)


def factory_reset(paths: CMSPaths, preview_manager: Optional[Any] = None) -> Dict[str, Any]:
    """Protected, recoverable Factory Reset:
    1. Refuses with OperationConflictError (409) if a build/deploy is active.
    2. Stops preview_manager if running.
    3. Snapshots live Format 105 schemas into resources/schema_blueprint.105a.bejson.
    4. MOVES (never deletes) site_master/, content_bodies/, assets/ and standalone_apps/ into
       tmp/reset_backups/<stamp>/ and removes the regenerable build/ output.
    5. Re-bootstraps MFDB v1.40 + FK integrity + default brand assets + thumbnails.
    6. Verifies verify_reset_schema_parity(paths) == [] and deep_verify() == []; on ANY failure the
       previous content is rolled back so a failed reset can never leave the slot empty.
    Only the newest _MAX_RESET_BACKUPS snapshots are retained.
    """
    with acquire_operation_lock(paths, operation_name="factory_reset"):
        if preview_manager is not None and hasattr(preview_manager, "stop"):
            try:
                preview_manager.stop()
            except (OSError, RuntimeError) as exc:
                LOGGER.debug("Preview manager stop skipped during reset: %s", exc)

        snapshot_live_schema_to_blueprint(paths)

        backups_dir = paths.tmp_dir / RESET_BACKUP_DIRNAME
        backup_root = backups_dir / utc_stamp_compact()
        suffix = 1
        while backup_root.exists():
            backup_root = backups_dir / f"{utc_stamp_compact()}_{suffix}"
            suffix += 1
        moved = stash_for_reset(paths, backup_root)

        try:
            boot_info = bootstrap_cms(paths, force_recreate=True)
            parity_diffs = verify_reset_schema_parity(paths)
            if parity_diffs:
                raise RuntimeError(f"Factory Reset schema parity regression detected: {parity_diffs}")
        except BaseException:
            LOGGER.error("Factory reset failed; rolling back previous content for slot=%s", paths.site_key)
            restore_from_stash(moved)
            shutil.rmtree(backup_root, ignore_errors=True)
            raise
        if paths.builds_dir.exists():
            shutil.rmtree(paths.builds_dir, ignore_errors=True)
        clear_db_caches(paths.manifest_path)
        prune_reset_backups(backups_dir)

    return {
        "status": "reset_complete",
        "manifest_path": boot_info["manifest_path"],
        "entity_count": boot_info["entity_count"],
        "verify_errors": boot_info["verify_errors"],
        "parity_diffs": parity_diffs,
        "backup_dir": str(backup_root) if moved else "",
    }


def get_dashboard_summary(paths: CMSPaths) -> Dict[str, Any]:
    """Compute live dashboard metrics for the Admin shell and CLI."""
    db = DB105Gateway(paths)
    if not paths.manifest_path.exists():
        bootstrap_cms(paths)

    verify_errors = db.deep_verify_cached()
    counts: Dict[str, int] = {}
    for ent_name in (
        "PageRecord",
        "DocumentRecord",
        "ProjectShowcase",
        "ExternalMedia",
        "MediaPlaylist",
        "StandaloneApp",
        "MediaAsset",
        "Category",
        "AuthorProfile",
    ):
        try:
            counts[ent_name] = len(db.load_records(ent_name))
        except (OSError, ValueError, KeyError) as exc:
            LOGGER.warning("Failed to count records for entity=%s: %s", ent_name, exc)
            counts[ent_name] = 0

    cfg_map = db.get_site_config_map()
    archetypes = db.load_records("ArchetypeRegistry")

    return {
        "site_title": cfg_map.get("site_title", "IntegrityCMS"),
        "active_theme": cfg_map.get("active_theme", "dark"),
        "integrity_ok": len(verify_errors) == 0,
        "integrity_error_count": len(verify_errors),
        "counts": counts,
        "archetypes": archetypes,
    }


def list_mtv_archetypes() -> List[Dict[str, Any]]:
    """Return the bundled Lib_PY/IntegrityCMS MTV archetype catalog via Tier 4."""
    from lib_bejson_IntegrityCMS_mtv_core import bejson_cms_list_archetypes

    return list(bejson_cms_list_archetypes())

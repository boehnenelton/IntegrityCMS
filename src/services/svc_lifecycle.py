"""
Tier 4 Service: CMS Lifecycle, Anti-Regression Schema Blueprint & Protected Factory Reset.
Handles MFDB v1.40 bootstrap, default brand asset seeding (feed_img_light/dark.webp),
live schema snapshotting, 409 Conflict active-operation protection, and reset parity verification.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from PIL import Image, ImageDraw

import src.lib  # noqa: F401
from lib_bejson_Core_bejson_core import bejson_core_atomic_write, bejson_core_transaction

from src.domain.dom_schema_105 import (
    build_schema_blueprint_doc,
    default_archetype_rows,
    default_site_config_rows,
    get_canonical_entities,
    parse_schema_blueprint_doc,
    union_merge_entities,
)
from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths


class OperationConflictError(RuntimeError):
    """Raised when a destructive operation (e.g. Factory Reset) collides with an active build/deploy (HTTP 409)."""

    status_code = 409


# ------------------------------------------------------------------
# Active Operation Lock (409 Conflict Guard)
# ------------------------------------------------------------------
def is_operation_locked(paths: CMSPaths) -> bool:
    """Return True if a build or deploy operation currently holds active_operation.lock."""
    lock_file = paths.build_lock_path
    if not lock_file.exists():
        return False
    try:
        meta = json.loads(lock_file.read_text(encoding="utf-8"))
        pid = int(meta.get("pid", -1))
        if pid > 0:
            try:
                os.kill(pid, 0)
                return True
            except OSError:
                # Stale PID lock
                lock_file.unlink(missing_ok=True)
                return False
        return True
    except (OSError, ValueError, json.JSONDecodeError):
        return True


@contextmanager
def acquire_operation_lock(paths: CMSPaths, operation_name: str = "build") -> Iterator[None]:
    """Atomically acquire non-blocking operation lock via O_CREAT|O_EXCL so Factory Reset refuses with 409."""
    paths.tmp_dir.mkdir(parents=True, exist_ok=True)
    lock_file = paths.build_lock_path
    payload = json.dumps(
        {
            "pid": os.getpid(),
            "operation": operation_name,
            "started_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
    ).encode("utf-8")

    fd = None
    for attempt in range(2):
        try:
            fd = os.open(str(lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.write(fd, payload)
            os.close(fd)
            fd = None
            break
        except FileExistsError:
            if attempt == 0 and not is_operation_locked(paths):
                continue
            raise OperationConflictError(f"Another operation is currently active ({lock_file.name}).")
        except Exception:
            if fd is not None:
                os.close(fd)
            raise

    try:
        yield
    finally:
        lock_file.unlink(missing_ok=True)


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


def _seed_brand_assets_into_storage(paths: CMSPaths, db: DB105Gateway) -> None:
    """Copy default brand assets to storage/mfdb/assets/, build thumbnails, and register MediaAsset rows."""
    sources = ensure_default_brand_asset_files(paths)
    paths.assets_dir.mkdir(parents=True, exist_ok=True)
    paths.thumbs_dir.mkdir(parents=True, exist_ok=True)

    existing_filenames = {asset_row.get("asset_filename") for asset_row in db.load_records("MediaAsset")}
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for src in sources:
        dest = paths.assets_dir / src.name
        shutil.copy2(src, dest)

        from src.services.svc_media import generate_thumbnail

        with Image.open(dest) as opened_image:
            width, height = opened_image.size
            aspect = f"{width}:{height}"
            generate_thumbnail(opened_image, paths.thumbs_dir, src.stem)

        if src.name in existing_filenames:
            continue

        raw_bytes = dest.read_bytes()
        sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
        mime = "image/webp" if src.suffix.lower() == ".webp" else "image/jpeg"
        res = db.add_record(
            "MediaAsset",
            {
                "asset_uuid": "",
                "asset_filename": src.name,
                "asset_original_name": src.name,
                "asset_file_hash": sha256_hex,
                "asset_file_size": len(raw_bytes),
                "asset_mime_type": mime,
                "asset_aspect_ratio": aspect,
                "asset_caption": f"Default brand asset ({src.name})",
                "asset_is_brand_default": True,
                "asset_uploaded_at": now_iso,
            },
        )
        rec_uuid = res["record_uuid"]
        db.update_record("MediaAsset", rec_uuid, {"asset_uuid": rec_uuid})


# ------------------------------------------------------------------
# Anti-Regression Schema Blueprint Snapshot & Parity Check
# ------------------------------------------------------------------
def introspect_live_entities(paths: CMSPaths) -> List[Dict[str, Any]]:
    """Read every live Format 105 entity table currently registered in site_master."""
    if not paths.manifest_path.exists():
        return []
    db = DB105Gateway(paths)
    manifest = db.load_manifest()
    entities: List[Dict[str, Any]] = []
    entries = manifest if isinstance(manifest, list) else manifest.get("Values", [])
    for row in entries:
        if isinstance(row, dict):
            name = row["entity_name"]
            file_path_rel = row.get("file_path", f"data/{name.lower()}.105.bejson")
            desc = row.get("description") or ""
            schema_ver = row.get("schema_version") or "1.0"
            pk = row.get("primary_key") or ""
        else:
            name = row[0]
            file_path_rel = row[1]
            desc = row[2] or ""
            schema_ver = row[4] or "1.0"
            pk = row[5] or ""
        doc = db.get_entity_doc(name)
        entities.append(
            {
                "name": name,
                "file_path": file_path_rel,
                "description": desc,
                "primary_key": pk,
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
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    existing_cfg = {config_row.get("sys_key") for config_row in db.load_records("SiteConfig")}
    for row in default_site_config_rows():
        if row["sys_key"] not in existing_cfg:
            db.add_record(
                "SiteConfig",
                {
                    "sys_key": row["sys_key"],
                    "sys_value": row["sys_value"],
                    "sys_group": row["sys_group"],
                    "sys_updated_at": now_iso,
                },
            )

    existing_arch = {arch_row.get("arch_id") for arch_row in db.load_records("ArchetypeRegistry")}
    for row in default_archetype_rows():
        if row["arch_id"] not in existing_arch:
            db.add_record("ArchetypeRegistry", row)

    _seed_brand_assets_into_storage(paths, db)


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
        _seed_defaults(paths, db)
        if not paths.schema_blueprint_file.exists():
            snapshot_live_schema_to_blueprint(paths)

    errors = db.deep_verify()
    return {
        "manifest_path": str(paths.manifest_path),
        "entity_count": len(entities),
        "verify_errors": errors,
        "schema_blueprint": str(paths.schema_blueprint_file),
    }


def factory_reset(paths: CMSPaths, preview_manager: Optional[Any] = None) -> Dict[str, Any]:
    """Protected Factory Reset:
    1. Refuses with OperationConflictError (409) if a build/deploy is active.
    2. Stops preview_manager if running.
    3. Snapshots live Format 105 schemas into resources/schema_blueprint.105a.bejson.
    4. Wipes storage/mfdb/ and storage/builds/.
    5. Re-bootstraps MFDB v1.40 + FK integrity + default brand assets + thumbnails.
    6. Verifies verify_reset_schema_parity(paths) == [] and deep_verify() == [].
    """
    if is_operation_locked(paths):
        raise OperationConflictError("Cannot execute Factory Reset while a build or deploy is in progress.")

    if preview_manager is not None and hasattr(preview_manager, "stop"):
        try:
            preview_manager.stop()
        except (OSError, RuntimeError):
            pass

    snapshot_live_schema_to_blueprint(paths)

    for wipe_dir in (paths.mfdb_root, paths.builds_dir):
        if wipe_dir.exists():
            shutil.rmtree(wipe_dir)

    boot_info = bootstrap_cms(paths, force_recreate=True)
    parity_diffs = verify_reset_schema_parity(paths)
    if parity_diffs:
        raise RuntimeError(f"Factory Reset schema parity regression detected: {parity_diffs}")

    return {
        "status": "reset_complete",
        "manifest_path": boot_info["manifest_path"],
        "entity_count": boot_info["entity_count"],
        "verify_errors": boot_info["verify_errors"],
        "parity_diffs": parity_diffs,
    }


def get_dashboard_summary(paths: CMSPaths) -> Dict[str, Any]:
    """Compute live dashboard metrics for the Admin shell and CLI."""
    db = DB105Gateway(paths)
    if not paths.manifest_path.exists():
        bootstrap_cms(paths)

    verify_errors = db.deep_verify()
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
        except (OSError, ValueError, KeyError):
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

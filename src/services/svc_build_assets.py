# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service Collaborator: Static Build Asset Materialization, Pruning, Hashing & Atomic Staging.
Extracted from svc_site_builder.py (TDM-01). Zero Flask imports permitted in this module.
"""

from __future__ import annotations
import logging

import hashlib
import json
import os
import secrets
import re
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Set, Tuple

from src.domain.dom_card_renderer import default_backdrop_filename
from src.domain.dom_theme_engine import compose_theme_css
from src.domain.dom_service_payload_contracts import (
    Cms_Static_Site_Build_Theme_Asset_Materialization_Contract,
)
from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import ensure_default_brand_asset_files
from src.services.svc_media import RETAINED_DOMAINS
from src.infra.inf_schema_fields import FIELDS

ASSET_REF_RE = re.compile(r"assets/([A-Za-z0-9._\-/]+)")


LOGGER = logging.getLogger(__name__)

BUILD_MANIFEST_FILENAME = ".build_manifest.json"


def read_build_manifest(build_dir: Path) -> Dict[str, Any]:
    """Read persisted build/.build_manifest.json if present and valid."""
    manifest_file = build_dir / BUILD_MANIFEST_FILENAME
    if not manifest_file.is_file() or manifest_file.is_symlink():
        return {}
    try:
        loaded = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _hash_non_dot_files(target_dir: Path) -> Tuple[str, Dict[str, str]]:
    """Compute overall SHA-256 digest and per-file SHA-256 map in one streaming pass."""
    overall_hasher = hashlib.sha256()
    file_hashes: Dict[str, str] = {}
    all_files = sorted(
        file_path
        for file_path in target_dir.rglob("*")
        if file_path.is_file()
        and not file_path.is_symlink()
        and not any(part.startswith(".") for part in file_path.relative_to(target_dir).parts)
    )
    for file_path in all_files:
        rel_posix = file_path.relative_to(target_dir).as_posix()
        file_hasher = hashlib.sha256()
        overall_hasher.update(rel_posix.encode("utf-8"))
        overall_hasher.update(b"\0")
        with file_path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                overall_hasher.update(chunk)
                file_hasher.update(chunk)
        overall_hasher.update(b"\0")
        file_hashes[rel_posix] = file_hasher.hexdigest()
    return overall_hasher.hexdigest(), file_hashes


def write_build_hash_digest(
    staging_dir: Path,
    log_lines: List[str],
    log_fn: Callable[[List[str], str], None],
) -> str:
    """Compute deterministic SHA-256 digest of all non-dotfile build outputs and write .build_hash.sha256."""
    digest_hex, _ = _hash_non_dot_files(staging_dir)
    (staging_dir / ".build_hash.sha256").write_text(f"{digest_hex}\n", encoding="utf-8")
    log_fn(log_lines, f"Stage 8 OK: Wrote .build_hash.sha256 ({digest_hex[:12]}...)")
    return digest_hex


def write_build_manifest_and_diff(
    staging_dir: Path,
    previous_build_dir: Path,
    log_lines: List[str],
    log_fn: Callable[[List[str], str], None],
    link_check: Dict[str, Any] | None = None,
) -> Tuple[str, Dict[str, Any]]:
    """Write .build_hash.sha256 and .build_manifest.json with exact added/modified/removed diff."""
    digest_hex, current_files = _hash_non_dot_files(staging_dir)
    prev_manifest = read_build_manifest(previous_build_dir)
    prev_files_raw = prev_manifest.get("files") if isinstance(prev_manifest.get("files"), dict) else {}
    prev_files: Dict[str, str] = {
        str(path_key): str(hash_val)
        for path_key, hash_val in prev_files_raw.items()
    }
    is_initial = not bool(prev_files)

    added = sorted(path_key for path_key in current_files if path_key not in prev_files)
    removed = sorted(path_key for path_key in prev_files if path_key not in current_files)
    modified = sorted(
        path_key
        for path_key in current_files
        if path_key in prev_files and current_files[path_key] != prev_files[path_key]
    )
    unchanged_count = len(current_files) - len(added) - len(modified)

    diff_summary: Dict[str, Any] = {
        "is_initial_build": is_initial,
        "added_count": len(added),
        "modified_count": len(modified),
        "removed_count": len(removed),
        "unchanged_count": unchanged_count,
        "added": added,
        "modified": modified,
        "removed": removed,
    }
    manifest_payload: Dict[str, Any] = {
        "version": 1,
        "build_hash": digest_hex,
        "total_files": len(current_files),
        "diff": diff_summary,
        "link_check": link_check or {},
        "files": current_files,
    }
    (staging_dir / ".build_hash.sha256").write_text(f"{digest_hex}\n", encoding="utf-8")
    (staging_dir / BUILD_MANIFEST_FILENAME).write_text(
        json.dumps(manifest_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    log_fn(
        log_lines,
        f"Stage 8 OK: Build manifest diff (+{len(added)} ~{len(modified)} -{len(removed)}, {unchanged_count} "
        f"unchanged) [{digest_hex[:12]}...]",
    )
    return digest_hex, diff_summary


def promote_staging_dir(staging_dir: Path, target_build_dir: Path) -> None:
    """Atomically swap staging_dir into target_build_dir with rollback on failure."""
    target_build_dir.parent.mkdir(parents=True, exist_ok=True)
    prev_dir = target_build_dir.parent / f".build_prev_{os.getpid()}_{secrets.token_hex(4)}"
    if prev_dir.exists():
        shutil.rmtree(prev_dir, ignore_errors=True)
    had_previous = target_build_dir.exists()
    try:
        if had_previous:
            target_build_dir.rename(prev_dir)
        staging_dir.rename(target_build_dir)
    except OSError:
        if had_previous and prev_dir.exists() and not target_build_dir.exists():
            prev_dir.rename(target_build_dir)  # if THIS fails prev_dir is the only copy: it is kept, never deleted
        raise
    if prev_dir.exists():  # reached only after a successful swap
        shutil.rmtree(prev_dir, ignore_errors=True)


def _filter_safe_subdirs(
    cur_path: Path,
    dirnames: List[str],
    is_top_level: bool,
    skip_set: Set[str],
    allowed_top_dirs: Set[str] | None,
) -> List[str]:
    """Return non-hidden, non-symlink subdirectory names matching top-level filter rules."""
    kept: List[str] = []
    for dirname in dirnames:
        if dirname.startswith(".") or (cur_path / dirname).is_symlink():
            continue
        if is_top_level and dirname in skip_set:
            continue
        if is_top_level and allowed_top_dirs is not None and dirname not in allowed_top_dirs:
            continue
        kept.append(dirname)
    return kept


def _copy_single_confined_file(paths: CMSPaths, src_root: Path, dst_root: Path, src_file: Path) -> None:
    """Copy one non-symlink file after verifying both source and destination confinement."""
    if src_file.is_symlink() or not src_file.is_file():
        return
    rel_file = src_file.relative_to(src_root)
    try:
        paths.resolve_confined(str(rel_file), src_root)
        dest_file = paths.resolve_confined(str(rel_file), dst_root)
    except ValueError as exc:
        LOGGER.warning("Skipped unconfined build asset %s: %s", rel_file, exc)
        return
    dest_file.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_file, dest_file)


def _copy_tree_confined_no_symlinks(
    paths: CMSPaths,
    src_root: Path,
    dst_root: Path,
    skip_top_dirs: Set[str] | None = None,
    allowed_top_dirs: Set[str] | None = None,
) -> None:
    """Copy regular files from src_root to dst_root while strictly skipping symlinks and hidden paths."""
    if not src_root.exists() or src_root.is_symlink():
        return
    skip_set = skip_top_dirs or set()
    for current_dir, dirnames, filenames in os.walk(src_root, followlinks=False):
        cur_path = Path(current_dir)
        is_top = cur_path == src_root
        dirnames[:] = _filter_safe_subdirs(cur_path, dirnames, is_top, skip_set, allowed_top_dirs)
        if is_top and allowed_top_dirs is not None:
            continue
        for filename in filenames:
            if not filename.startswith("."):
                _copy_single_confined_file(paths, src_root, dst_root, cur_path / filename)


def copy_storage_assets_and_favicon(
    paths: CMSPaths,
    out_root: Path,
    out_assets: Path,
    assets: List[Dict[str, Any]],
    active_project_slugs: Set[str] | None = None,
) -> None:
    """Copy non-thumbnail storage assets, default branding backdrops, and favicon."""
    _copy_tree_confined_no_symlinks(paths, paths.assets_dir, out_assets, skip_top_dirs={"_thumbs"})
    if paths.images_dir.is_dir():
        _copy_tree_confined_no_symlinks(paths, paths.images_dir, out_assets.parent / "images")

    branding_out = out_assets / "branding"
    branding_out.mkdir(parents=True, exist_ok=True)
    for brand_file in ensure_default_brand_asset_files(paths):
        dest_path = branding_out / brand_file.name
        if not dest_path.exists():
            shutil.copy2(brand_file, dest_path)

    for asset_row in assets:
        if (asset_row.get(FIELDS.ASSET_ROLE) or "") != "favicon" or not asset_row.get(FIELDS.ASSET_FILENAME):
            continue
        try:
            fav_src = paths.resolve_confined(str(asset_row[FIELDS.ASSET_FILENAME]), out_assets)
        except ValueError as exc:
            LOGGER.warning("Skipped unconfined favicon asset %s: %s", asset_row.get(FIELDS.ASSET_FILENAME), exc)
            continue
        if fav_src.is_file() and not fav_src.is_symlink():
            shutil.copy2(fav_src, out_root / "favicon.ico")
            break

    copy_project_media_subdirs(paths, out_root, active_project_slugs=active_project_slugs)


def copy_project_media_subdirs(
    paths: CMSPaths,
    out_root: Path,
    active_project_slugs: Set[str] | None = None,
) -> None:
    """Copy isolated per-project media subdirs for active projects into build/projects/<slug>/media/."""
    _copy_tree_confined_no_symlinks(
        paths,
        paths.projects_media_dir,
        out_root / "projects",
        allowed_top_dirs=active_project_slugs,
    )


def materialize_theme_and_assets_from_contract(
    paths: CMSPaths,
    materialization_contract: Cms_Static_Site_Build_Theme_Asset_Materialization_Contract,
) -> None:
    """Execute Stage 2 theme and asset materialization from a frozen taxonomy contract."""
    materialize_theme_and_assets(
        paths=paths,
        clean=materialization_contract.build_clean_output_directory_flag,
        active_theme=materialization_contract.build_active_theme_mode,
        log_lines=materialization_contract.build_log_lines_buffer,
        log_fn=materialization_contract.build_log_append_callback,
        theme_pack=materialization_contract.build_theme_pack_name,
        apps_enabled=materialization_contract.build_standalone_apps_enabled_flag,
        target_dir=materialization_contract.build_target_output_directory,
        assets=materialization_contract.build_media_asset_records_list,
        active_project_slugs=materialization_contract.build_active_project_slugs_set,
        typography_preset=materialization_contract.build_typography_preset_name,
        font_heading=materialization_contract.build_heading_font_family,
        font_body=materialization_contract.build_body_font_family,
        font_mono=materialization_contract.build_monospace_font_family,
    )


def materialize_theme_and_assets(
    paths: CMSPaths,
    clean: bool,
    active_theme: str,
    log_lines: List[str],
    log_fn: Callable[[List[str], str], None],
    theme_pack: str = "default",
    apps_enabled: bool = True,
    target_dir: Path | None = None,
    assets: List[Dict[str, Any]] | None = None,
    active_project_slugs: Set[str] | None = None,
    typography_preset: str = "default",
    font_heading: str = "default",
    font_body: str = "default",
    font_mono: str = "default",
) -> None:
    """Execute Stage 2: copy storage assets, standalone apps, composed CSS, and site JS."""
    out_root = target_dir or paths.builds_dir
    out_assets = out_root / "assets"
    if clean and out_root.exists():
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    out_assets.mkdir(parents=True, exist_ok=True)

    copy_storage_assets_and_favicon(
        paths,
        out_root,
        out_assets,
        assets or [],
        active_project_slugs=active_project_slugs
    )

    if apps_enabled and paths.standalone_apps_dir.exists():
        dst_apps = out_root / "standalone_apps"
        if dst_apps.exists():
            shutil.rmtree(dst_apps)
        _copy_tree_confined_no_symlinks(paths, paths.standalone_apps_dir, dst_apps)

    css_text = compose_theme_css(
        paths.theme_styles_dir(theme_pack),
        active_theme,
        typography_preset=typography_preset,
        font_heading=font_heading,
        font_body=font_body,
        font_mono=font_mono,
    )
    (out_root / "style.css").write_text(css_text, encoding="utf-8")
    site_js_src = paths.scripts_dir / "becss-site.js"
    if site_js_src.exists():
        shutil.copy2(site_js_src, out_root / "becss-site.js")
    log_fn(
        log_lines,
        (
            f"Stage 2 OK: Materialized assets, style.css "
            f"({theme_pack}/{active_theme}/{typography_preset}; fonts={font_heading}/{font_body}/{font_mono}), "
            "and becss-site.js"
        ),
    )


def collect_protected_assets(
    emitted: Dict[str, str],
    active_theme: str,
    assets: List[Dict[str, Any]],
) -> Set[str]:
    """Identify all build asset paths that must be retained during Stage 6 pruning."""
    protected: Set[str] = {
        default_backdrop_filename(active_theme),
        "branding/feed_img_light.webp",
        "branding/feed_img_dark.webp",
    }
    for html_content in emitted.values():
        protected.update(ASSET_REF_RE.findall(html_content))
    for asset_row in assets:
        fname = asset_row.get(FIELDS.ASSET_FILENAME) or ""
        if not fname:
            continue
        domain_val = (asset_row.get(FIELDS.ASSET_DOMAIN) or "content").strip().lower()
        if (
            asset_row.get(FIELDS.ASSET_IS_BRAND_DEFAULT)
            or asset_row.get(FIELDS.ASSET_KEEP_UNUSED)
            or domain_val in RETAINED_DOMAINS
            or (asset_row.get(FIELDS.ASSET_ASSOC_UUID) or "").strip()
        ):
            protected.add(fname)
    return protected


def prune_unused_assets(
    paths: CMSPaths,
    emitted: Dict[str, str],
    active_theme: str,
    prune_flag: bool,
    log_lines: List[str],
    log_fn: Callable[[List[str], str], None],
    target_dir: Path | None = None,
    assets: List[Dict[str, Any]] | None = None,
) -> List[str]:
    """Execute Stage 6: remove unreferenced build assets outside protected sets."""
    out_assets = (target_dir or paths.builds_dir) / "assets"
    pruned_files: List[str] = []
    if prune_flag and out_assets.exists():
        protected = collect_protected_assets(emitted, active_theme, assets or [])
        for asset_file in list(out_assets.rglob("*")):
            if not asset_file.is_file():
                continue
            rel_key = asset_file.relative_to(out_assets).as_posix()
            if rel_key not in protected:
                asset_file.unlink()
                pruned_files.append(rel_key)
    log_fn(log_lines, f"Stage 6 OK: Pruned {len(pruned_files)} unreferenced build assets")
    return pruned_files


def prune_private_and_disabled_gallery_files(
    paths: CMSPaths,
    out_root: Path,
    private_filenames: Set[str],
    gallery_enabled: bool,
    emitted_html: Dict[str, str],
) -> List[str]:
    """Remove private gallery files from staging and prune unreferenced images/ when gallery is disabled."""
    removed: List[str] = []
    for raw_name in sorted(private_filenames):
        clean_rel = str(raw_name or "").strip().lstrip("/")
        if not clean_rel:
            continue
        try:
            if clean_rel.startswith(("images/", "projects/")):
                candidate = paths.resolve_confined(clean_rel, out_root)
            else:
                candidate = paths.resolve_confined(clean_rel, out_root / "assets")
            if candidate.is_file():
                candidate.unlink()
                removed.append(clean_rel)
        except ValueError:
            continue

    images_out = out_root / "images"
    if not gallery_enabled and images_out.is_dir():
        joined_html = "\n".join(emitted_html.values())
        for img_file in sorted(images_out.rglob("*")):
            if not img_file.is_file() or img_file.is_symlink():
                continue
            rel_posix = img_file.relative_to(out_root).as_posix()
            if rel_posix not in joined_html:
                img_file.unlink()
                removed.append(rel_posix)
        for sub_dir in sorted(images_out.rglob("*"), reverse=True):
            if sub_dir.is_dir() and not any(sub_dir.iterdir()):
                sub_dir.rmdir()
        if images_out.is_dir() and not any(images_out.iterdir()):
            images_out.rmdir()
    return removed

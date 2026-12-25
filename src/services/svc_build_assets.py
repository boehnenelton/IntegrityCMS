# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service Collaborator: Static Build Asset Materialization, Pruning, Hashing & Atomic Staging.
Extracted from svc_site_builder.py (TDM-01). Zero Flask imports permitted in this module.
"""

from __future__ import annotations
import logging

import hashlib
import os
import secrets
import re
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Set

from src.domain.dom_card_renderer import default_backdrop_filename
from src.domain.dom_theme_engine import compose_theme_css
from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import ensure_default_brand_asset_files
from src.services.svc_media import RETAINED_DOMAINS

ASSET_REF_RE = re.compile(r"assets/([A-Za-z0-9._\-/]+)")


LOGGER = logging.getLogger(__name__)

def write_build_hash_digest(
    staging_dir: Path,
    log_lines: List[str],
    log_fn: Callable[[List[str], str], None],
) -> str:
    """Compute deterministic SHA-256 digest of all non-dotfile build outputs and write .build_hash.sha256."""
    hasher = hashlib.sha256()
    all_files = sorted(
        file_path
        for file_path in staging_dir.rglob("*")
        if file_path.is_file() and not any(part.startswith(".") for part in file_path.relative_to(staging_dir).parts)
    )
    for file_path in all_files:
        rel_posix = file_path.relative_to(staging_dir).as_posix()
        hasher.update(rel_posix.encode("utf-8"))
        hasher.update(b"\0")
        with file_path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                hasher.update(chunk)
        hasher.update(b"\0")
    digest_hex = hasher.hexdigest()
    (staging_dir / ".build_hash.sha256").write_text(f"{digest_hex}\n", encoding="utf-8")
    log_fn(log_lines, f"Stage 8 OK: Wrote .build_hash.sha256 ({digest_hex[:12]}...)")
    return digest_hex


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

    branding_out = out_assets / "branding"
    branding_out.mkdir(parents=True, exist_ok=True)
    for brand_file in ensure_default_brand_asset_files(paths):
        dest_path = branding_out / brand_file.name
        if not dest_path.exists():
            shutil.copy2(brand_file, dest_path)

    for asset_row in assets:
        if (asset_row.get("asset_role") or "") != "favicon" or not asset_row.get("asset_filename"):
            continue
        try:
            fav_src = paths.resolve_confined(str(asset_row["asset_filename"]), out_assets)
        except ValueError as exc:
            LOGGER.warning("Skipped unconfined favicon asset %s: %s", asset_row.get("asset_filename"), exc)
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
) -> None:
    """Execute Stage 2: copy storage assets, standalone apps, composed CSS, and site JS."""
    out_root = target_dir or paths.builds_dir
    out_assets = out_root / "assets"
    if clean and out_root.exists():
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    out_assets.mkdir(parents=True, exist_ok=True)

    copy_storage_assets_and_favicon(paths, out_root, out_assets, assets or [], active_project_slugs=active_project_slugs)

    if apps_enabled and paths.standalone_apps_dir.exists():
        dst_apps = out_root / "standalone_apps"
        if dst_apps.exists():
            shutil.rmtree(dst_apps)
        _copy_tree_confined_no_symlinks(paths, paths.standalone_apps_dir, dst_apps)

    css_text = compose_theme_css(paths.theme_styles_dir(theme_pack), active_theme)
    (out_root / "style.css").write_text(css_text, encoding="utf-8")
    site_js_src = paths.scripts_dir / "becss-site.js"
    if site_js_src.exists():
        shutil.copy2(site_js_src, out_root / "becss-site.js")
    log_fn(log_lines, f"Stage 2 OK: Materialized assets, style.css ({theme_pack}/{active_theme}), and becss-site.js")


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
        fname = asset_row.get("asset_filename") or ""
        if not fname:
            continue
        domain_val = (asset_row.get("asset_domain") or "content").strip().lower()
        if (
            asset_row.get("asset_is_brand_default")
            or asset_row.get("asset_keep_unused")
            or domain_val in RETAINED_DOMAINS
            or (asset_row.get("asset_assoc_uuid") or "").strip()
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

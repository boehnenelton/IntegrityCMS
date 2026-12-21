# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service Collaborator: Static Build Asset Materialization, Pruning, Hashing & Atomic Staging.
Extracted from svc_site_builder.py (TDM-01). Zero Flask imports permitted in this module.
"""

from __future__ import annotations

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


def copy_storage_assets_and_favicon(
    paths: CMSPaths,
    out_root: Path,
    out_assets: Path,
    assets: List[Dict[str, Any]],
    active_project_slugs: Set[str] | None = None,
) -> None:
    """Copy non-thumbnail storage assets, default branding backdrops, and favicon."""
    if paths.assets_dir.exists():
        for asset_path in paths.assets_dir.rglob("*"):
            if not asset_path.is_file() or asset_path.is_symlink():
                continue
            rel_path = asset_path.relative_to(paths.assets_dir)
            if any(part.startswith(".") for part in rel_path.parts):
                continue
            if rel_path.parts and rel_path.parts[0] == "_thumbs":
                continue
            dest_file = out_assets / rel_path
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(asset_path, dest_file)

    branding_out = out_assets / "branding"
    branding_out.mkdir(parents=True, exist_ok=True)
    for brand_file in ensure_default_brand_asset_files(paths):
        dest_path = branding_out / brand_file.name
        if not dest_path.exists():
            shutil.copy2(brand_file, dest_path)

    for asset_row in assets:
        if (asset_row.get("asset_role") or "") == "favicon" and asset_row.get("asset_filename"):
            fav_src = out_assets / asset_row["asset_filename"]
            if fav_src.is_file():
                shutil.copy2(fav_src, out_root / "favicon.ico")
                break

    copy_project_media_subdirs(paths, out_root, active_project_slugs=active_project_slugs)


def copy_project_media_subdirs(
    paths: CMSPaths,
    out_root: Path,
    active_project_slugs: Set[str] | None = None,
) -> None:
    """Copy isolated per-project media subdirs for active projects into build/projects/<slug>/media/."""
    projects_src = paths.projects_media_dir
    if not projects_src.exists():
        return
    out_projects = out_root / "projects"
    for media_file in projects_src.rglob("*"):
        if not media_file.is_file() or media_file.is_symlink():
            continue
        rel_path = media_file.relative_to(projects_src)
        if any(part.startswith(".") for part in rel_path.parts):
            continue
        if active_project_slugs is not None and (not rel_path.parts or rel_path.parts[0] not in active_project_slugs):
            continue
        dest_file = out_projects / rel_path
        dest_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(media_file, dest_file)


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
        shutil.copytree(paths.standalone_apps_dir, dst_apps, symlinks=False)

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

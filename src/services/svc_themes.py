# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Theme Pack Cloner & Scaffold Generator.
Duplicates validated theme packs under resources/themes/<name>/ with strict
name validation, symlink rejection, confinement checks, and optional activation.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List

from src.domain.dom_security import sanitize_theme_pack
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService

THEME_PACK_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")


def validate_new_theme_pack_name(raw_name: str) -> str:
    """Strictly validate a new theme pack identifier without silent fallback."""
    cleaned = str(raw_name or "").strip().lower()
    if not cleaned:
        raise ValueError("New theme pack name is required.")
    if not THEME_PACK_NAME_RE.match(cleaned):
        raise ValueError(
            "Theme pack name must be 1-48 lowercase alphanumeric characters, hyphens, or underscores, "
            "starting with a letter or digit."
        )
    return cleaned


def _copy_theme_tree_safe(paths: CMSPaths, source_dir: Path, staging_dir: Path) -> int:
    """Copy non-hidden, non-symlink files from source_dir into staging_dir."""
    copied_count = 0
    for current_dir, dirnames, filenames in os.walk(source_dir, followlinks=False):
        cur_path = Path(current_dir)
        dirnames[:] = [
            sub_name
            for sub_name in dirnames
            if not sub_name.startswith(".") and not (cur_path / sub_name).is_symlink()
        ]
        for filename in filenames:
            if filename.startswith("."):
                continue
            src_file = cur_path / filename
            if src_file.is_symlink() or not src_file.is_file():
                continue
            rel_path = src_file.relative_to(source_dir)
            paths.resolve_confined(str(rel_path), source_dir)
            dest_file = paths.resolve_confined(str(rel_path), staging_dir)
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dest_file)
            copied_count += 1
    return copied_count


def clone_theme_pack(
    paths: CMSPaths,
    source_pack: str,
    new_pack: str,
    activate: bool = False,
) -> Dict[str, Any]:
    """Clone an existing validated theme pack into resources/themes/<new_pack>/."""
    source_name = sanitize_theme_pack(source_pack)
    source_dir = paths.themes_dir / source_name
    if not paths._is_valid_theme_dir(source_dir):
        raise ValueError(f"Source theme pack is missing or invalid: {source_name}")

    target_name = validate_new_theme_pack_name(new_pack)
    if target_name == source_name:
        raise ValueError(f"New theme pack name must differ from source pack '{source_name}'.")

    dest_dir = paths.resolve_confined(target_name, paths.themes_dir)
    if dest_dir.exists() or dest_dir.is_symlink():
        raise ValueError(f"Theme pack already exists: {target_name}")

    paths.themes_dir.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(tempfile.mkdtemp(prefix=".theme_clone_", dir=str(paths.themes_dir)))
    try:
        files_copied = _copy_theme_tree_safe(paths, source_dir, staging_dir)
        if not paths._is_valid_theme_dir(staging_dir):
            raise ValueError(f"Cloned theme pack '{target_name}' failed theme directory validation.")
        staging_dir.rename(dest_dir)
    finally:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)

    activated = False
    if activate:
        EntityCRUDService(paths).set_site_config("theme_pack", target_name, group="theme")
        activated = True

    return {
        "ok": True,
        "source_pack": source_name,
        "new_pack": target_name,
        "files_copied": files_copied,
        "activated": activated,
        "path": str(dest_dir),
    }


def list_theme_packs_info(paths: CMSPaths) -> List[Dict[str, Any]]:
    """Return metadata for all validated theme packs under resources/themes/."""
    crud = EntityCRUDService(paths)
    active_pack = sanitize_theme_pack(crud.get_site_config_map().get("theme_pack", "default"))
    results: List[Dict[str, Any]] = []
    for pack_name in paths.list_theme_packs():
        pack_dir = paths.themes_dir / pack_name
        styles_dir = pack_dir / "styles"
        templates_dir = pack_dir / "templates"
        style_count = sum(1 for item in styles_dir.rglob("*.css") if item.is_file() and not item.is_symlink())
        template_count = sum(1 for item in templates_dir.rglob("*.html") if item.is_file() and not item.is_symlink())
        results.append(
            {
                "name": pack_name,
                "active": pack_name == active_pack,
                "style_files": style_count,
                "template_files": template_count,
                "path": f"resources/themes/{pack_name}/",
            }
        )
    return results

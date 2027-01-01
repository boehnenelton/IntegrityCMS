"""Shared test helpers for fast, isolated resource and golden-slot staging (D5 / TD-02)."""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from src.infra.inf_paths import CMSPaths

_GOLDEN_BOOTSTRAPPED_SLOT_CACHE: dict[str, Path] = {}


def _hardlink_or_copy(src: str, dst: str) -> str:
    """Hardlink file on same filesystem to avoid redundant I/O, falling back to copy2."""
    try:
        os.link(src, dst)
        return dst
    except (OSError, AttributeError):
        return shutil.copy2(src, dst)


def stage_resources(project_root: Path, target_root: Path, *, writable: bool = False) -> Path:
    """Stage project resources into target_root/resources with minimal disk I/O."""
    src_res = project_root / "resources"
    dst_res = target_root / "resources"
    copy_fn = shutil.copy2 if writable else _hardlink_or_copy
    shutil.copytree(src_res, dst_res, copy_function=copy_fn)
    return dst_res


def _cleanup_golden_slot_cache() -> None:
    """Remove process-lifetime golden bootstrapped slot templates at interpreter exit."""
    for cached_dir in list(_GOLDEN_BOOTSTRAPPED_SLOT_CACHE.values()):
        shutil.rmtree(cached_dir, ignore_errors=True)
    _GOLDEN_BOOTSTRAPPED_SLOT_CACHE.clear()


atexit.register(_cleanup_golden_slot_cache)


def stage_bootstrapped_cms_slot(
    project_root: Path,
    target_root: Path,
    *,
    writable_resources: bool = False,
) -> CMSPaths:
    """Stage resources and a freshly isolated copy of a process-cached bootstrapped CMS slot.

    Runs ``bootstrap_cms`` and ``SiteRegistryService.bootstrap_registry`` once per process into
    a private golden template directory, then copies ``storage/`` into ``target_root`` so each
    test receives fully isolated mutable MFDB files in milliseconds.
    """
    cache_key = str(project_root.resolve())
    golden_root: Optional[Path] = _GOLDEN_BOOTSTRAPPED_SLOT_CACHE.get(cache_key)
    if golden_root is None or not (golden_root / "storage" / "internal1" / "data").is_dir():
        from src.services.svc_lifecycle import bootstrap_cms
        from src.services.svc_site_registry import SiteRegistryService

        golden_root = Path(tempfile.mkdtemp(prefix="icms_golden_slot_"))
        stage_resources(project_root, golden_root, writable=False)
        golden_paths = CMSPaths.from_root(golden_root)
        SiteRegistryService(golden_paths).bootstrap_registry()
        bootstrap_cms(golden_paths)
        _GOLDEN_BOOTSTRAPPED_SLOT_CACHE[cache_key] = golden_root

    if not (target_root / "resources").exists():
        stage_resources(project_root, target_root, writable=writable_resources)
    dst_storage = target_root / "storage"
    if dst_storage.exists():
        shutil.rmtree(dst_storage)
    shutil.copytree(golden_root / "storage", dst_storage, copy_function=shutil.copy2)
    return CMSPaths.from_root(target_root)

# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 2 Infrastructure: Portable Path Resolution & Confined Path Guard.
Resolves all IntegrityCMS directories dynamically relative to project root,
splitting CMS-global paths (site_registry, resources, exports) from active
site-slot paths (data/ and build/ under storage/internalN or EXTERNAL_BUILD_ROOT/externalN).
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import hashlib
import os
from pathlib import Path
from typing import Optional, Union

from src.lib import ensure_libraries_105

ensure_libraries_105()
from lib_bejson_IntegrityCMS_mtv_core import bejson_cms_resolve_confined_path


@dataclass(frozen=True)
class CMSPaths:
    """Canonical relative path layout for an IntegrityCMS workspace and active site slot."""

    root: Path
    site_key: str = "internal1"
    build_mode: str = "internal"
    site_data_dir: Optional[Path] = None
    site_build_dir: Optional[Path] = None

    @classmethod
    def from_root(
        cls,
        root: Union[str, Path, None] = None,
        site_key: str = "internal1",
        build_mode: str = "internal",
        site_data_dir: Optional[Union[str, Path]] = None,
        site_build_dir: Optional[Union[str, Path]] = None,
    ) -> "CMSPaths":
        if root is None:
            resolved = Path(__file__).resolve().parents[2]
        else:
            resolved = Path(root).expanduser().resolve()
        data_p = Path(site_data_dir).expanduser().resolve() if site_data_dir is not None else None
        build_p = Path(site_build_dir).expanduser().resolve() if site_build_dir is not None else None
        return cls(
            root=resolved,
            site_key=site_key,
            build_mode=build_mode,
            site_data_dir=data_p,
            site_build_dir=build_p,
        )

    def with_slot(
        self,
        site_key: str,
        build_mode: str,
        data_dir: Union[str, Path],
        build_dir: Union[str, Path],
    ) -> "CMSPaths":
        """Return a new CMSPaths bound to a specific internal or external site slot."""
        return CMSPaths(
            root=self.root,
            site_key=site_key,
            build_mode=build_mode,
            site_data_dir=Path(data_dir).expanduser().resolve(),
            site_build_dir=Path(build_dir).expanduser().resolve(),
        )

    # ------------------------------------------------------------------
    # CMS-Global Paths (Always anchored at project root)
    # ------------------------------------------------------------------
    @property
    def resources_dir(self) -> Path:
        return self.root / "resources"

    @property
    def schema_blueprint_file(self) -> Path:
        return self.resources_dir / "schema_blueprint.105a.bejson"

    @property
    def default_brand_assets_dir(self) -> Path:
        return self.resources_dir / "default_brand_assets"

    @property
    def themes_dir(self) -> Path:
        return self.resources_dir / "themes"

    def _is_valid_theme_dir(self, target: Path) -> bool:
        if target.is_symlink() or not target.is_dir():
            return False
        styles = target / "styles"
        templates = target / "templates"
        if styles.is_symlink() or templates.is_symlink() or not styles.is_dir() or not templates.is_dir():
            return False
        try:
            themes_root = self.themes_dir.resolve()
            return (
                target.resolve().is_relative_to(themes_root)
                and styles.resolve().is_relative_to(themes_root)
                and templates.resolve().is_relative_to(themes_root)
            )
        except OSError:
            return False

    def theme_dir(self, theme_pack: str = "default") -> Path:
        candidate = (theme_pack or "default").strip().lower()
        if not re.match(r"^[a-z0-9][a-z0-9_-]{0,47}$", candidate):
            candidate = "default"
        target = self.themes_dir / candidate
        if candidate != "default" and not self._is_valid_theme_dir(target):
            return self.themes_dir / "default"
        return target

    def theme_styles_dir(self, theme_pack: str = "default") -> Path:
        return self.theme_dir(theme_pack) / "styles"

    def theme_templates_dir(self, theme_pack: str = "default") -> Path:
        return self.theme_dir(theme_pack) / "templates"

    def list_theme_packs(self) -> list[str]:
        if not self.themes_dir.exists() or self.themes_dir.is_symlink():
            return ["default"]
        packs = sorted(
            theme_dir.name
            for theme_dir in self.themes_dir.iterdir()
            if re.match(r"^[a-z0-9][a-z0-9_-]{0,47}$", theme_dir.name) and self._is_valid_theme_dir(theme_dir)
        )
        return packs or ["default"]

    @property
    def styles_dir(self) -> Path:
        return self.theme_styles_dir("default")

    @property
    def scripts_dir(self) -> Path:
        return self.resources_dir / "scripts"

    @property
    def templates_dir(self) -> Path:
        return self.theme_templates_dir("default")

    @property
    def storage_dir(self) -> Path:
        return self.root / "storage"

    @property
    def site_registry_dir(self) -> Path:
        return self.storage_dir / "site_registry"

    @property
    def site_registry_manifest_path(self) -> Path:
        return self.site_registry_dir / "105a.mfdb.bejson"

    @property
    def site_registry_data_dir(self) -> Path:
        return self.site_registry_dir / "data"

    @property
    def global_tmp_dir(self) -> Path:
        return self.storage_dir / "tmp"

    @property
    def site_registry_lock_path(self) -> Path:
        return self.global_tmp_dir / "site_registry.lock"

    @property
    def exports_dir(self) -> Path:
        return self.storage_dir / "exports"

    @property
    def legacy_mfdb_root(self) -> Path:
        return self.storage_dir / "mfdb"

    @property
    def legacy_builds_dir(self) -> Path:
        return self.storage_dir / "builds"

    # ------------------------------------------------------------------
    # Site-Scoped Paths (Routed to active internal or external slot)
    # ------------------------------------------------------------------
    @property
    def active_data_dir(self) -> Path:
        if self.site_data_dir is not None:
            return self.site_data_dir
        return self.storage_dir / self.site_key / "data"

    @property
    def site_master_dir(self) -> Path:
        return self.active_data_dir / "site_master"

    @property
    def manifest_path(self) -> Path:
        return self.site_master_dir / "105a.mfdb.bejson"

    @property
    def site_master_data_dir(self) -> Path:
        return self.site_master_dir / "data"

    @property
    def content_bodies_dir(self) -> Path:
        return self.active_data_dir / "content_bodies"

    @property
    def assets_dir(self) -> Path:
        return self.active_data_dir / "assets"

    @property
    def thumbs_dir(self) -> Path:
        return self.assets_dir / "_thumbs"

    @property
    def branding_assets_dir(self) -> Path:
        return self.assets_dir / "branding"

    def asset_domain_dir(self, domain: str) -> Path:
        cleaned = re.sub(r"[^a-z0-9_-]+", "_", str(domain or "").strip().lower()).strip("_")
        if not cleaned:
            raise ValueError("Asset domain is required for confined asset directory.")
        return self.resolve_confined(cleaned, self.assets_dir)

    @property
    def standalone_apps_dir(self) -> Path:
        return self.active_data_dir / "standalone_apps"

    @property
    def projects_media_dir(self) -> Path:
        return self.active_data_dir / "projects"

    def project_dir(self, project_slug: str) -> Path:
        cleaned = re.sub(r"[^a-z0-9-]+", "-", str(project_slug or "").strip().lower()).strip("-")
        if not cleaned:
            raise ValueError("Project slug is required for isolated project directory.")
        return self.resolve_confined(cleaned, self.projects_media_dir)

    def project_media_dir(self, project_slug: str) -> Path:
        return self.resolve_confined("media", self.project_dir(project_slug))

    @property
    def builds_dir(self) -> Path:
        if self.site_build_dir is not None:
            return self.site_build_dir
        return self.storage_dir / self.site_key / "build"

    @property
    def builds_assets_dir(self) -> Path:
        return self.builds_dir / "assets"

    @property
    def ebook_compiled_dir(self) -> Path:
        return self.builds_dir / "ebook_compiled"

    @property
    def tmp_dir(self) -> Path:
        return self.active_data_dir / "tmp"

    @property
    def ebook_stage_dir(self) -> Path:
        return self.tmp_dir / "ebook_md_stage"

    @property
    def db_lock_path(self) -> Path:
        return self.tmp_dir / "site_master.lock"

    @property
    def build_lock_path(self) -> Path:
        return self.tmp_dir / "active_operation.lock"

    @property
    def build_log_path(self) -> Path:
        return self.tmp_dir / "build.log"

    def ensure_runtime_dirs(self) -> None:
        """Create wipeable runtime storage directories for the active slot if absent."""
        for directory in (
            self.storage_dir,
            self.global_tmp_dir,
            self.exports_dir,
            self.active_data_dir,
            self.site_master_dir,
            self.site_master_data_dir,
            self.content_bodies_dir,
            self.assets_dir,
            self.thumbs_dir,
            self.standalone_apps_dir,
            self.projects_media_dir,
            self.builds_dir,
            self.tmp_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def resolve_confined(self, user_supplied_path: Union[str, Path], confinement_root: Union[str, Path]) -> Path:
        """Delegate path traversal prevention directly to Lib_PY/IntegrityCMS."""
        return Path(bejson_cms_resolve_confined_path(str(user_supplied_path), str(confinement_root)))


ZIP_SPOOL_MAX_BYTES = 8 * 1024 * 1024


def write_bytes_atomic(target_path: Path, raw_bytes: bytes) -> None:
    """Write bytes to a sibling .part file and atomically promote via os.replace."""
    partial_path = target_path.with_name(f".{target_path.name}.{hashlib.sha1(os.urandom(8)).hexdigest()[:8]}.part")
    try:
        partial_path.write_bytes(raw_bytes)
        os.replace(partial_path, target_path)
    except Exception:
        partial_path.unlink(missing_ok=True)
        raise

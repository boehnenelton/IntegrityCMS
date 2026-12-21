# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Dual-Theme BECSS Engine.
Composes style.css from tokens.css + framework_core_layout.css + active theme tokens (light.css/dark.css)
+ modular skeletons/*.css partials + theme-pack components.css overrides.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from pathlib import Path
from typing import List

VALID_THEMES = ("light", "dark")


def normalize_theme(theme_name: str) -> str:
    cleaned = (theme_name or "dark").strip().lower()
    if cleaned.endswith(".css"):
        cleaned = cleaned[:-4]
    return cleaned if cleaned in VALID_THEMES else "dark"


def _collect_skeleton_css(styles_dir: Path, base_dir: Path) -> List[Path]:
    skeletons_dir = styles_dir / "skeletons"
    if not skeletons_dir.exists() or skeletons_dir.is_symlink() or not skeletons_dir.is_dir():
        return []
    if not skeletons_dir.resolve().is_relative_to(base_dir):
        return []
    return sorted(path for path in skeletons_dir.glob("*.css") if path.is_file() and not path.is_symlink())


def compose_theme_css(styles_dir: Path, theme_name: str = "dark") -> str:
    """Concatenate tokens, framework layout, active theme, skeleton partials, and components overrides safely."""
    active_theme = normalize_theme(theme_name)
    base_dir = styles_dir.resolve()
    ordered_files: List[Path] = [
        styles_dir / "tokens.css",
        styles_dir / "framework_core_layout.css",
        styles_dir / f"{active_theme}.css",
    ]
    ordered_files.extend(_collect_skeleton_css(styles_dir, base_dir))
    ordered_files.append(styles_dir / "components.css")

    sections: List[str] = []
    for css_file in ordered_files:
        if not css_file.exists() or css_file.is_symlink():
            continue
        if not css_file.resolve().is_relative_to(base_dir):
            continue
        content = css_file.read_text(encoding="utf-8").strip()
        if content:
            sections.append(content)
    return "\n\n".join(sections) + "\n"

"""
Tier 3 Domain: Dual-Theme BECSS Engine.
Composes style.css from framework_core_layout.css + active theme tokens (light.css/dark.css) + components.css.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from pathlib import Path

VALID_THEMES = ("light", "dark")


def normalize_theme(theme_name: str) -> str:
    cleaned = (theme_name or "dark").strip().lower()
    if cleaned.endswith(".css"):
        cleaned = cleaned[:-4]
    return cleaned if cleaned in VALID_THEMES else "dark"


def compose_theme_css(styles_dir: Path, theme_name: str = "dark") -> str:
    """Concatenate framework_core_layout.css, theme tokens, and shared components.css safely."""
    active_theme = normalize_theme(theme_name)
    base_dir = styles_dir.resolve()
    ordered_files = (
        styles_dir / "framework_core_layout.css",
        styles_dir / f"{active_theme}.css",
        styles_dir / "components.css",
    )
    sections = []
    for css_file in ordered_files:
        if not css_file.exists() or css_file.is_symlink():
            continue
        if not css_file.resolve().is_relative_to(base_dir):
            continue
        sections.append(css_file.read_text(encoding="utf-8"))
    return "\n\n".join(sections) + "\n"

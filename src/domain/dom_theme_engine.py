# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Dual-Theme BECSS Engine.
Composes style.css from tokens.css + framework_core_layout.css + active theme tokens (light.css/dark.css)
+ modular skeletons/*.css partials + theme-pack components.css overrides.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Set, Tuple

VALID_THEMES = ("light", "dark")
VALID_TYPOGRAPHY_PRESETS = ("default", "modern_blog")

_MODERN_BLOG_FONT_IMPORT = (
    "@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700"
    "&family=JetBrains+Mono:wght@400;500;600;700"
    "&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap');"
)

_MODERN_BLOG_TYPOGRAPHY_CSS = """/* ==========================================================================
   Typography Preset: modern_blog (per-site build option; ref: typography.md)
   ========================================================================== */
:root {
  --font-heading: 'Plus Jakarta Sans', system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  --font-sans: 'Inter', 'Plus Jakarta Sans', system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  --font-mono: 'JetBrains Mono', 'Source Code Pro', ui-monospace, SFMono-Regular, Menlo, monospace;

  --text-xs: clamp(0.72rem, 0.70rem + 0.10vw, 0.78rem);
  --text-sm: clamp(0.82rem, 0.80rem + 0.12vw, 0.88rem);
  --text-base: clamp(1.00rem, 0.96rem + 0.18vw, 1.125rem);
  --text-md: clamp(1.125rem, 1.04rem + 0.40vw, 1.35rem);
  --text-lg: clamp(1.30rem, 1.15rem + 0.75vw, 1.75rem);
  --text-xl: clamp(1.55rem, 1.30rem + 1.25vw, 2.25rem);
  --text-2xl: clamp(1.90rem, 1.45rem + 2.20vw, 3.00rem);

  --measure-prose: 65ch;
  --measure-wide: 88ch;
  --leading-heading: 1.18;
  --leading-prose: 1.65;
}

html {
  font-optical-sizing: auto;
}

html[data-theme="dark"] {
  --leading-prose: 1.70;
}

.becss-prose,
.becss-prose__body,
.prose,
.article-body,
.icms-article-body {
  font-family: var(--font-sans);
  font-size: var(--text-base);
  line-height: var(--leading-prose);
  color: var(--fg-secondary);
  max-width: var(--measure-prose);
}

.becss-prose h1,
.becss-prose h2,
.becss-prose h3,
.becss-prose h4,
.becss-prose h5,
.becss-prose h6,
.becss-prose__body h1,
.becss-prose__body h2,
.becss-prose__body h3,
.becss-prose__body h4,
.becss-prose__body h5,
.becss-prose__body h6,
.becss-doc-body h1,
.becss-doc-body h2,
.becss-doc-body h3,
.becss-doc-body h4,
.becss-doc-body h5,
.becss-doc-body h6,
.becss-project-hub h1,
.becss-project-hub h2,
.becss-project-hub h3,
.becss-project-hub h4,
.becss-project-hub h5,
.becss-project-hub h6,
.becss-main h1,
.becss-main h2,
.becss-main h3,
.becss-main h4,
.becss-main h5,
.becss-main h6,
.prose h1,
.prose h2,
.prose h3,
.prose h4,
.prose h5,
.prose h6,
.article-body h1,
.article-body h2,
.article-body h3,
.article-body h4,
.article-body h5,
.article-body h6,
.icms-article-body h1,
.icms-article-body h2,
.icms-article-body h3,
.icms-article-body h4,
.icms-article-body h5,
.icms-article-body h6 {
  font-family: var(--font-heading);
  color: var(--fg-primary);
  line-height: var(--leading-heading);
  text-wrap: balance;
}

html[data-theme="dark"] .becss-prose label,
html[data-theme="dark"] .becss-prose .eyebrow,
html[data-theme="dark"] .becss-prose .badge-label,
html[data-theme="dark"] .becss-prose__body label,
html[data-theme="dark"] .becss-prose__body .eyebrow,
html[data-theme="dark"] .becss-prose__body .badge-label,
html[data-theme="dark"] .becss-doc-body label,
html[data-theme="dark"] .becss-project-hub label,
html[data-theme="dark"] .becss-main label,
html[data-theme="dark"] .prose label,
html[data-theme="dark"] .prose .eyebrow,
html[data-theme="dark"] .prose .badge-label,
html[data-theme="dark"] .article-body label,
html[data-theme="dark"] .article-body .eyebrow,
html[data-theme="dark"] .article-body .badge-label,
html[data-theme="dark"] .icms-article-body label,
html[data-theme="dark"] .icms-article-body .eyebrow,
html[data-theme="dark"] .icms-article-body .badge-label {
  color: var(--accent-red);
}

html[data-theme="light"] .becss-prose strong,
html[data-theme="light"] .becss-prose b,
html[data-theme="light"] .becss-prose label,
html[data-theme="light"] .becss-prose .eyebrow,
html[data-theme="light"] .becss-prose .badge-label,
html[data-theme="light"]
  .becss-prose a:not(.becss-project-link-pill):not(.becss-home-cta__btn):not(.btn):not([role="button"]),
html[data-theme="light"] .becss-prose__body strong,
html[data-theme="light"] .becss-prose__body b,
html[data-theme="light"] .becss-prose__body label,
html[data-theme="light"] .becss-prose__body .eyebrow,
html[data-theme="light"] .becss-prose__body .badge-label,
html[data-theme="light"]
  .becss-prose__body a:not(.becss-project-link-pill):not(.becss-home-cta__btn):not(.btn):not([role="button"]),
html[data-theme="light"] .becss-doc-body strong,
html[data-theme="light"] .becss-doc-body b,
html[data-theme="light"] .becss-doc-body label,
html[data-theme="light"]
  .becss-doc-body a:not(.becss-project-link-pill):not(.becss-home-cta__btn):not(.btn):not([role="button"]),
html[data-theme="light"] .becss-project-hub strong,
html[data-theme="light"] .becss-project-hub b,
html[data-theme="light"] .becss-project-hub label,
html[data-theme="light"]
  .becss-project-hub a:not(.becss-project-link-pill):not(.becss-home-cta__btn):not(.btn):not([role="button"]),
html[data-theme="light"] .becss-main strong,
html[data-theme="light"] .becss-main b,
html[data-theme="light"] .becss-main label,
html[data-theme="light"]
  .becss-main a:not(.becss-project-link-pill):not(.becss-home-cta__btn):not(.btn):not([role="button"]),
html[data-theme="light"] .prose strong,
html[data-theme="light"] .prose b,
html[data-theme="light"] .prose label,
html[data-theme="light"] .prose .eyebrow,
html[data-theme="light"] .prose .badge-label,
html[data-theme="light"]
  .prose a:not(.becss-project-link-pill):not(.becss-home-cta__btn):not(.btn):not([role="button"]),
html[data-theme="light"] .article-body strong,
html[data-theme="light"] .article-body b,
html[data-theme="light"] .article-body label,
html[data-theme="light"] .article-body .eyebrow,
html[data-theme="light"] .article-body .badge-label,
html[data-theme="light"]
  .article-body a:not(.becss-project-link-pill):not(.becss-home-cta__btn):not(.btn):not([role="button"]),
html[data-theme="light"] .icms-article-body strong,
html[data-theme="light"] .icms-article-body b,
html[data-theme="light"] .icms-article-body label,
html[data-theme="light"] .icms-article-body .eyebrow,
html[data-theme="light"] .icms-article-body .badge-label,
html[data-theme="light"]
  .icms-article-body a:not(.becss-project-link-pill):not(.becss-home-cta__btn):not(.btn):not([role="button"]) {
  color: var(--accent-red);
}

.prose h1,
.article-body h1 {
  font-size: var(--text-2xl);
  font-weight: 800;
  letter-spacing: -0.03em;
}

.prose h2,
.article-body h2 {
  font-size: var(--text-xl);
  font-weight: 700;
  letter-spacing: -0.025em;
  margin-top: 2em;
}

.prose h3,
.article-body h3 {
  font-size: var(--text-lg);
  font-weight: 700;
  letter-spacing: -0.015em;
  margin-top: 1.6em;
}

.prose p,
.prose li,
.article-body p,
.article-body li {
  text-wrap: pretty;
  margin-bottom: 1.35em;
}

.prose code,
.prose pre,
.article-body code,
.article-body pre {
  font-family: var(--font-mono);
  font-weight: 400;
  font-size: 0.9em;
}

.prose pre,
.article-body pre {
  max-width: var(--measure-wide);
  overflow-x: auto;
  line-height: 1.55;
}

.post-meta,
time,
.prose table,
.article-body table {
  font-variant-numeric: tabular-nums;
}

.eyebrow,
.badge-label {
  font-size: var(--text-xs);
  letter-spacing: 0.06em;
  text-transform: uppercase;
}"""


def normalize_theme(theme_name: str) -> str:
    """Normalize theme."""
    cleaned = (theme_name or "dark").strip().lower()
    if cleaned.endswith(".css"):
        cleaned = cleaned[:-4]
    return cleaned if cleaned in VALID_THEMES else "dark"


def normalize_typography_preset(preset_name: str) -> str:
    """Normalize typography preset."""
    cleaned = (preset_name or "default").strip().lower()
    return cleaned if cleaned in VALID_TYPOGRAPHY_PRESETS else "default"


FONT_CHOICES_SANS = (
    {"key": "default", "label": "Theme Default", "gf_param": None, "css_stack": None},
    {
        "key": "Plus Jakarta Sans",
        "label": "Plus Jakarta Sans (Geometric Sans)",
        "gf_param": "Plus+Jakarta+Sans:wght@400;500;600;700;800",
        "css_stack": "'Plus Jakarta Sans', system-ui, -apple-system, sans-serif"
    },
    {
        "key": "Inter",
        "label": "Inter (Neutral Sans)",
        "gf_param": "Inter:wght@400;500;600;700;800",
        "css_stack": "'Inter', system-ui, -apple-system, sans-serif"
    },
    {
        "key": "DM Sans",
        "label": "DM Sans (Clean Sans)",
        "gf_param": "DM+Sans:wght@400;500;600;700",
        "css_stack": "'DM Sans', system-ui, -apple-system, sans-serif"
    },
    {
        "key": "Manrope",
        "label": "Manrope (Modern Sans)",
        "gf_param": "Manrope:wght@400;500;600;700;800",
        "css_stack": "'Manrope', system-ui, -apple-system, sans-serif"
    },
    {
        "key": "Space Grotesk",
        "label": "Space Grotesk (Tech Display)",
        "gf_param": "Space+Grotesk:wght@400;500;600;700",
        "css_stack": "'Space Grotesk', system-ui, -apple-system, sans-serif"
    },
    {
        "key": "IBM Plex Sans",
        "label": "IBM Plex Sans (Editorial Sans)",
        "gf_param": "IBM+Plex+Sans:wght@400;500;600;700",
        "css_stack": "'IBM Plex Sans', system-ui, -apple-system, sans-serif"
    },
    {
        "key": "Work Sans",
        "label": "Work Sans (UI Sans)",
        "gf_param": "Work+Sans:wght@400;500;600;700",
        "css_stack": "'Work Sans', system-ui, -apple-system, sans-serif"
    },
    {
        "key": "Lora",
        "label": "Lora (Editorial Serif)",
        "gf_param": "Lora:wght@400;500;600;700",
        "css_stack": "'Lora', Georgia, serif"
    },
    {
        "key": "Source Serif 4",
        "label": "Source Serif 4 (Long-form Serif)",
        "gf_param": "Source+Serif+4:wght@400;500;600;700",
        "css_stack": "'Source Serif 4', Georgia, serif"
    },
    {
        "key": "Merriweather",
        "label": "Merriweather (Reading Serif)",
        "gf_param": "Merriweather:wght@400;700",
        "css_stack": "'Merriweather', Georgia, serif"
    },
    {
        "key": "system",
        "label": "System UI (Zero External Requests)",
        "gf_param": None,
        "css_stack": "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    },
)

FONT_CHOICES_MONO = (
    {"key": "default", "label": "Theme Default", "gf_param": None, "css_stack": None},
    {
        "key": "JetBrains Mono",
        "label": "JetBrains Mono",
        "gf_param": "JetBrains+Mono:wght@400;500;600;700",
        "css_stack": "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace"
    },
    {
        "key": "Fira Code",
        "label": "Fira Code",
        "gf_param": "Fira+Code:wght@400;500;600;700",
        "css_stack": "'Fira Code', ui-monospace, SFMono-Regular, Menlo, monospace"
    },
    {
        "key": "IBM Plex Mono",
        "label": "IBM Plex Mono",
        "gf_param": "IBM+Plex+Mono:wght@400;500;600;700",
        "css_stack": "'IBM Plex Mono', ui-monospace, SFMono-Regular, Menlo, monospace"
    },
    {
        "key": "Source Code Pro",
        "label": "Source Code Pro",
        "gf_param": "Source+Code+Pro:wght@400;500;600;700",
        "css_stack": "'Source Code Pro', ui-monospace, SFMono-Regular, Menlo, monospace"
    },
    {
        "key": "system",
        "label": "System Monospace (Zero External Requests)",
        "gf_param": None,
        "css_stack": "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"
    },
)

_SANS_FONT_MAP = {font_spec["key"]: font_spec for font_spec in FONT_CHOICES_SANS}
_MONO_FONT_MAP = {font_spec["key"]: font_spec for font_spec in FONT_CHOICES_MONO}


def normalize_font_choice(font_name: str | None, kind: str = "sans") -> str:
    """Normalize and allowlist a selected font choice for heading/body (sans) or code (mono)."""
    cleaned_name = (font_name or "default").strip()
    target_font_map = _MONO_FONT_MAP if kind == "mono" else _SANS_FONT_MAP
    if cleaned_name in target_font_map:
        return cleaned_name
    lowered_name = cleaned_name.lower()
    for font_key in target_font_map:
        if font_key.lower() == lowered_name:
            return font_key
    return "default"


def _collect_google_font_family_params(
    typography_preset: str = "default",
    font_heading: str = "default",
    font_body: str = "default",
    font_mono: str = "default",
) -> List[str]:
    """Collect deduplicated Google Fonts CSS2 family= query params for the active preset and font choices."""
    google_font_families: List[str] = []
    seen_font_params: Set[str] = set()

    def _add_param(raw_param: str | None) -> None:
        """Perform add param."""
        if raw_param and raw_param not in seen_font_params:
            seen_font_params.add(raw_param)
            google_font_families.append(f"family={raw_param}")

    if normalize_typography_preset(typography_preset) == "modern_blog":
        _add_param("Inter:wght@400;500;600;700")
        _add_param("JetBrains+Mono:wght@400;500;600;700")
        _add_param("Plus+Jakarta+Sans:wght@600;700;800")

    heading_spec = _SANS_FONT_MAP[normalize_font_choice(font_heading, kind="sans")]
    body_spec = _SANS_FONT_MAP[normalize_font_choice(font_body, kind="sans")]
    mono_spec = _MONO_FONT_MAP[normalize_font_choice(font_mono, kind="mono")]

    for font_spec in (heading_spec, body_spec, mono_spec):
        _add_param(font_spec["gf_param"])
    return google_font_families


def build_font_link_tags(
    typography_preset: str = "default",
    font_heading: str = "default",
    font_body: str = "default",
    font_mono: str = "default",
) -> str:
    """Return HTML <link rel='preconnect'> + <link rel='stylesheet'> tags for Google Fonts, or empty string."""
    family_params = _collect_google_font_family_params(
        typography_preset=typography_preset,
        font_heading=font_heading,
        font_body=font_body,
        font_mono=font_mono,
    )
    if not family_params:
        return ""
    stylesheet_url = f"https://fonts.googleapis.com/css2?{'&'.join(family_params)}&display=swap"
    return (
        '  <link rel="preconnect" href="https://fonts.googleapis.com">\n'
        '  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
        f'  <link rel="stylesheet" href="{stylesheet_url}">'
    )


def build_font_override_imports_and_css(
    font_heading: str = "default",
    font_body: str = "default",
    font_mono: str = "default",
) -> Tuple[str, str]:
    """Return (google_fonts_import_line, override_css_block) for per-site font selections."""
    heading_key = normalize_font_choice(font_heading, kind="sans")
    body_key = normalize_font_choice(font_body, kind="sans")
    mono_key = normalize_font_choice(font_mono, kind="mono")

    google_font_families = _collect_google_font_family_params(
        typography_preset="default",
        font_heading=heading_key,
        font_body=body_key,
        font_mono=mono_key,
    )
    root_css_vars: List[str] = []
    font_css_rules: List[str] = []

    heading_spec = _SANS_FONT_MAP[heading_key]
    body_spec = _SANS_FONT_MAP[body_key]
    mono_spec = _MONO_FONT_MAP[mono_key]

    if heading_spec["css_stack"]:
        root_css_vars.append(f"  --font-heading: {heading_spec['css_stack']};")
        font_css_rules.append(
            "h1, h2, h3, h4, h5, h6, .becss-prose h1, .becss-prose h2, .becss-prose h3, "
            ".becss-prose__body h1, .becss-prose__body h2, .becss-prose__body h3 "
            "{ font-family: var(--font-heading); }"
        )
    if body_spec["css_stack"]:
        root_css_vars.append(f"  --font-sans: {body_spec['css_stack']};")
        font_css_rules.append(
            "body, .becss-prose, .becss-prose__body, .becss-doc-body, .becss-project-hub, .becss-main "
            "{ font-family: var(--font-sans); }"
        )
    if mono_spec["css_stack"]:
        root_css_vars.append(f"  --font-mono: {mono_spec['css_stack']};")
        font_css_rules.append("code, pre, kbd, samp { font-family: var(--font-mono); }")

    import_line = (
        f"@import url('https://fonts.googleapis.com/css2?{'&'.join(google_font_families)}&display=swap');"
        if google_font_families
        else ""
    )
    if not root_css_vars and not font_css_rules:
        return import_line, ""
    css_lines = ["/* Per-Site Font Selection Override */"]
    if root_css_vars:
        css_lines.append(":root {\n" + "\n".join(root_css_vars) + "\n}")
    css_lines.extend(font_css_rules)
    return import_line, "\n".join(css_lines)


def build_typography_preset_css(preset_name: str) -> str:
    """Return optional CSS override block for a selected per-site typography preset."""
    if normalize_typography_preset(preset_name) == "modern_blog":
        return _MODERN_BLOG_TYPOGRAPHY_CSS
    return ""


def _collect_skeleton_css(styles_dir: Path, base_dir: Path) -> List[Path]:
    """Collect skeleton css."""
    skeletons_dir = styles_dir / "skeletons"
    if not skeletons_dir.exists() or skeletons_dir.is_symlink() or not skeletons_dir.is_dir():
        return []
    if not skeletons_dir.resolve().is_relative_to(base_dir):
        return []
    return sorted(path for path in skeletons_dir.glob("*.css") if path.is_file() and not path.is_symlink())


def compose_theme_css(
    styles_dir: Path,
    theme_name: str = "dark",
    typography_preset: str = "default",
    font_heading: str = "default",
    font_body: str = "default",
    font_mono: str = "default",
) -> str:
    """Concatenate tokens, framework layout, active theme, skeleton partials, components, typography preset, and font
    overrides safely (no render-blocking @import).
    """
    active_theme = normalize_theme(theme_name)
    active_typography = normalize_typography_preset(typography_preset)
    _unused_import_line, font_override_css = build_font_override_imports_and_css(
        font_heading=font_heading,
        font_body=font_body,
        font_mono=font_mono,
    )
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
    preset_css = build_typography_preset_css(active_typography)
    if preset_css:
        sections.append(preset_css)
    if font_override_css:
        sections.append(font_override_css)
    return "\n\n".join(sections) + "\n"

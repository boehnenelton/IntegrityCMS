# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Reusable Widget Settings Registry & Page Widget Slots (Wide Thin Post/Page Bar).
Allows configuring each widget once in backend Widget Settings and placing it into page slots
(e.g., `post_below`, `page_below`) with strict URL/HTML sanitization and zero-JS static output.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations
import logging

import json
from typing import Any, Callable, Dict, List, Tuple
from urllib.parse import quote

from src.domain.dom_security import escape_user_text, sanitize_html, sanitize_url
from src.infra.inf_schema_fields import FIELDS

WIDGET_SETTINGS_GROUP = "widget_settings"
WIDGET_SLOTS_GROUP = "widget_slots"
MAX_WIDGET_HTML_LEN = 16384
MAX_WIDGET_TEXT_LEN = 512

SLIM_VARIANT_CLASSES: Dict[str, str] = {
    "surface": "becss-slim-widget--surface",
    "accent-border": "becss-slim-widget--accent-border",
    "high-contrast": "becss-slim-widget--high-contrast",
}


LOGGER = logging.getLogger(__name__)

def widget_config_key(widget_key: str) -> str:
    """Perform widget config key."""
    return f"widget_cfg_{widget_key}"


def slot_enabled_key(slot_key: str) -> str:
    """Perform slot enabled key."""
    return f"widget_slot_{slot_key}_enabled"


def slot_widget_key(slot_key: str) -> str:
    """Perform slot widget key."""
    return f"widget_slot_{slot_key}_widget"


def _is_truthy(raw_value: Any) -> bool:
    """Return whether truthy."""
    return str(raw_value or "").strip().lower() in ("1", "true", "yes", "on")


def _parse_pipe_links(raw_lines: str) -> List[Tuple[str, str]]:
    """Parse pipe links."""
    parsed_links: List[Tuple[str, str]] = []
    for raw_line in (raw_lines or "").splitlines():
        if "|" not in raw_line:
            continue
        label_part, url_part = raw_line.split("|", 1)
        clean_label = label_part.strip()[:80]
        clean_url = sanitize_url(url_part.strip(), allow_relative=True, default="")
        if clean_label and clean_url:
            parsed_links.append((clean_label, clean_url))
    return parsed_links


def _build_share_links(page_title: str, page_rel_path: str, base_url: str) -> List[Tuple[str, str]]:
    """Build share links."""
    clean_base = sanitize_url((base_url or "").strip(), allow_relative=False, default="").rstrip("/")
    clean_rel = (page_rel_path or "").lstrip("/")
    share_target = f"{clean_base}/{clean_rel}" if clean_base and clean_rel else (clean_base or clean_rel)
    encoded_title = quote((page_title or "Post").strip()[:160], safe="")
    encoded_url = quote(share_target, safe="")
    if not share_target:
        return []
    return [
        ("Share on X", f"https://x.com/intent/tweet?text={encoded_title}&url={encoded_url}"),
        ("Hacker News", f"https://news.ycombinator.com/submitlink?u={encoded_url}&t={encoded_title}"),
        ("Reddit", f"https://www.reddit.com/submit?url={encoded_url}&title={encoded_title}"),
        ("LinkedIn", f"https://www.linkedin.com/sharing/share-offsite/?url={encoded_url}"),
        ("Email", f"mailto:?subject={encoded_title}&body={encoded_url}"),
    ]


def _render_pill_link(label: str, url: str, extra_class: str = "") -> str:
    """Render pill link."""
    safe_label = escape_user_text(label)
    safe_url = escape_user_text(url, quote=True)
    is_external = url.startswith("http://") or url.startswith("https://")
    rel_attr = ' target="_blank" rel="noopener noreferrer"' if is_external else ""
    cls = f"becss-slim-widget__pill {extra_class}".strip()
    return f'<a class="{cls}" href="{safe_url}"{rel_attr}>{safe_label}</a>'


def _collect_social_pills(params: Dict[str, str], build_ctx: Any) -> List[str]:
    """Collect social pills."""
    items_html: List[str] = []
    if _is_truthy(params.get("show_site_socials", "true")):
        for link_row in list(getattr(build_ctx, "social_links", []) or []):
            safe_url = sanitize_url(link_row.get(FIELDS.SOCIAL_TARGET_URL) or "", allow_relative=True, default="")
            platform_label = (link_row.get(FIELDS.SOCIAL_PLATFORM_NAME) or "").strip()
            if safe_url and platform_label:
                items_html.append(_render_pill_link(platform_label, safe_url))
    for custom_label, custom_url in _parse_pipe_links(params.get("custom_links_lines") or ""):
        items_html.append(_render_pill_link(custom_label, custom_url))
    return items_html


def _collect_share_pills(params: Dict[str, str], build_ctx: Any, page_title: str, page_rel_path: str) -> List[str]:
    """Collect share pills."""
    if not _is_truthy(params.get("show_share_links", "true")):
        return []
    base_url = str(getattr(build_ctx, "base_url", "") or "")
    return [
        _render_pill_link(share_label, share_url, "becss-slim-widget__pill--share")
        for share_label, share_url in _build_share_links(page_title, page_rel_path, base_url)
    ]


def _render_social_strip(
    slot_key: str,
    params: Dict[str, str],
    build_ctx: Any,
    page_title: str,
    page_rel_path: str,
    _rel_prefix: str,
) -> str:
    """Render social strip."""
    items_html = _collect_social_pills(params, build_ctx)
    share_html = _collect_share_pills(params, build_ctx, page_title, page_rel_path)
    if not items_html and not share_html:
        return ""
    variant_key = (params.get("variant") or "accent-border").strip().lower()
    variant_cls = SLIM_VARIANT_CLASSES.get(variant_key, "becss-slim-widget--accent-border")
    label_text = (params.get("label") or "Follow & Share").strip()
    label_html = f'<span class="becss-slim-widget__label">{escape_user_text(label_text)}</span>' if label_text else ""
    social_group = f'<div class="becss-slim-widget__group">{"".join(items_html)}</div>' if items_html else ""
    share_group = (
        f'<div class="becss-slim-widget__group becss-slim-widget__group--share">{"".join(share_html)}</div>'
        if share_html else ""
    )
    return (
        f'<aside class="becss-slim-widget {variant_cls}" data-widget-slot="{escape_user_text(slot_key, quote=True)}" '
        'data-widget-type="social_strip" '
        f'aria-label="{escape_user_text(label_text or "Social and Share", quote=True)}">'
        f'<div class="becss-slim-widget__lead">{label_html}{social_group}</div>'
        f"{share_group}"
        "</aside>"
    )


def _render_slim_cta_bar(
    slot_key: str,
    params: Dict[str, str],
    _build_ctx: Any,
    _page_title: str,
    _page_rel_path: str,
    _rel_prefix: str,
) -> str:
    """Render slim cta bar."""
    badge = (params.get("badge") or "").strip()
    body_text = (params.get("text") or "").strip()
    btn_text = (params.get("button_text") or "").strip()
    btn_url = sanitize_url(params.get("button_url") or "", allow_relative=True, default="")
    if not body_text and not (btn_text and btn_url):
        return ""

    variant_cls = SLIM_VARIANT_CLASSES.get(
        (params.get("variant") or "surface").strip().lower(),
        "becss-slim-widget--surface"
    )
    badge_html = f'<span class="becss-badge">{escape_user_text(badge)}</span>' if badge else ""
    text_html = f'<span class="becss-slim-widget__text">{escape_user_text(body_text)}</span>' if body_text else ""
    btn_html = _render_pill_link(btn_text, btn_url, "becss-slim-widget__pill--cta") if btn_text and btn_url else ""
    return (
        f'<aside class="becss-slim-widget {variant_cls}" data-widget-slot="{escape_user_text(slot_key, quote=True)}" '
        f'data-widget-type="slim_cta_bar" aria-label="{escape_user_text(badge or "Announcement", quote=True)}">'
        f'<div class="becss-slim-widget__lead">{badge_html}{text_html}</div>'
        f'<div class="becss-slim-widget__group">{btn_html}</div>'
        "</aside>"
    )


def _render_slim_links_bar(
    slot_key: str,
    params: Dict[str, str],
    _build_ctx: Any,
    _page_title: str,
    _page_rel_path: str,
    _rel_prefix: str,
) -> str:
    """Render slim links bar."""
    links = _parse_pipe_links(params.get("links_lines") or "")
    if not links:
        return ""
    variant_cls = SLIM_VARIANT_CLASSES.get(
        (params.get("variant") or "surface").strip().lower(),
        "becss-slim-widget--surface"
    )
    label_text = (params.get("label") or "Resources").strip()
    label_html = f'<span class="becss-slim-widget__label">{escape_user_text(label_text)}</span>' if label_text else ""
    pills_html = "".join(_render_pill_link(lbl, href) for lbl, href in links)
    return (
        f'<aside class="becss-slim-widget {variant_cls}" data-widget-slot="{escape_user_text(slot_key, quote=True)}" '
        f'data-widget-type="slim_links_bar" aria-label="{escape_user_text(label_text or "Links", quote=True)}">'
        f'<div class="becss-slim-widget__lead">{label_html}</div>'
        f'<div class="becss-slim-widget__group">{pills_html}</div>'
        "</aside>"
    )


def _render_slim_custom_html(
    slot_key: str,
    params: Dict[str, str],
    _build_ctx: Any,
    _page_title: str,
    _page_rel_path: str,
    _rel_prefix: str,
) -> str:
    """Render slim custom html."""
    clean_html = sanitize_html((params.get("body_html") or "")[:MAX_WIDGET_HTML_LEN]).strip()
    if not clean_html:
        return ""
    variant_cls = SLIM_VARIANT_CLASSES.get(
        (params.get("variant") or "surface").strip().lower(),
        "becss-slim-widget--surface"
    )
    label_text = (params.get("label") or "").strip()
    label_html = f'<span class="becss-slim-widget__label">{escape_user_text(label_text)}</span>' if label_text else ""
    return (
        f'<aside class="becss-slim-widget {variant_cls}" data-widget-slot="{escape_user_text(slot_key, quote=True)}" '
        'data-widget-type="slim_custom_html" '
        f'aria-label="{escape_user_text(label_text or "Custom Widget", quote=True)}">'
        f'<div class="becss-slim-widget__lead">{label_html}'
        f'<div class="becss-slim-widget__custom">{clean_html}</div></div>'
        "</aside>"
    )


_VARIANT_OPTIONS: List[Tuple[str, str]] = [
    ("surface", "Surface (Neutral)"),
    ("accent-border", "Accent Border (#DE2626)"),
    ("high-contrast", "High Contrast"),
]

REUSABLE_WIDGET_REGISTRY: Dict[str, Dict[str, Any]] = {
    "social_strip": {
        "label": "Social Media & Share Strip",
        "description": (
            "Wide, vertically thin bar showing site social links, custom links, "
            "and zero-JS post share actions."
        ),
        "compatible_slots": ("post_below", "page_below"),
        "params": [
            {"name": "label", "label": "Bar Label", "type": "text", "default": "Follow & Share"},
            {
                "name": "show_site_socials",
                "label": "Include Site Social Links (/social)",
                "type": "checkbox",
                "default": "true"
            },
            {
                "name": "show_share_links",
                "label": "Include Static Share Buttons (X, HN, Reddit, LinkedIn, Email)",
                "type": "checkbox",
                "default": "true"
            },
            {
                "name": "custom_links_lines",
                "label": "Extra Links (Label | URL per line)",
                "type": "textarea",
                "default": ""
            },
            {
                "name": "variant",
                "label": "Style Variant",
                "type": "select",
                "default": "accent-border",
                "options": _VARIANT_OPTIONS
            },
        ],
        "renderer": _render_social_strip,
    },
    "slim_cta_bar": {
        "label": "Slim Banner / CTA Strip",
        "description": "Single-row horizontal callout bar with badge, concise message, and action link.",
        "compatible_slots": ("post_below", "page_below"),
        "params": [
            {"name": "badge", "label": "Badge", "type": "text", "default": "UPDATE"},
            {"name": "text", "label": "Message", "type": "text", "default": ""},
            {"name": "button_text", "label": "Button Label", "type": "text", "default": ""},
            {"name": "button_url", "label": "Button URL", "type": "text", "default": ""},
            {
                "name": "variant",
                "label": "Style Variant",
                "type": "select",
                "default": "surface",
                "options": _VARIANT_OPTIONS
            },
        ],
        "renderer": _render_slim_cta_bar,
    },
    "slim_links_bar": {
        "label": "Inline Resource Links Strip",
        "description": "Wide, thin strip of curated horizontal link pills (Label | URL per line).",
        "compatible_slots": ("post_below", "page_below"),
        "params": [
            {"name": "label", "label": "Bar Label", "type": "text", "default": "Resources"},
            {"name": "links_lines", "label": "Links (Label | URL per line)", "type": "textarea", "default": ""},
            {
                "name": "variant",
                "label": "Style Variant",
                "type": "select",
                "default": "surface",
                "options": _VARIANT_OPTIONS
            },
        ],
        "renderer": _render_slim_links_bar,
    },
    "slim_custom_html": {
        "label": "Custom Sanitized HTML Strip",
        "description": "Wide, vertically thin custom HTML strip (scripts and inline handlers automatically stripped).",
        "compatible_slots": ("post_below", "page_below"),
        "params": [
            {"name": "label", "label": "Optional Bar Label", "type": "text", "default": ""},
            {"name": "body_html", "label": "Strip HTML (Sanitized)", "type": "textarea", "default": ""},
            {
                "name": "variant",
                "label": "Style Variant",
                "type": "select",
                "default": "surface",
                "options": _VARIANT_OPTIONS
            },
        ],
        "renderer": _render_slim_custom_html,
    },
}

PAGE_WIDGET_SLOTS: Dict[str, Dict[str, Any]] = {
    "post_below": {
        "label": "Below Blog Posts (Wide Thin Strip)",
        "description": "Rendered directly beneath every published blog post article body.",
        "default_enabled": True,
        "default_widget": "social_strip",
    },
    "page_below": {
        "label": "Below Static Pages (Wide Thin Strip)",
        "description": "Rendered directly beneath static content pages (opt-in).",
        "default_enabled": False,
        "default_widget": "none",
    },
}


def widgets_for_page_slot(slot_key: str) -> List[Tuple[str, Dict[str, Any]]]:
    """Perform widgets for page slot."""
    return [
        (widget_key, spec)
        for widget_key, spec in REUSABLE_WIDGET_REGISTRY.items()
        if slot_key in spec.get("compatible_slots", ())
    ]


def default_widget_settings(widget_key: str) -> Dict[str, str]:
    """Perform default widget settings."""
    spec = REUSABLE_WIDGET_REGISTRY.get(widget_key)
    if not spec:
        return {}
    return {str(param["name"]): str(param.get("default", "")) for param in spec.get("params", [])}


def parse_widget_settings(site_config: Dict[str, str], widget_key: str) -> Dict[str, str]:
    """Parse widget settings."""
    defaults = default_widget_settings(widget_key)
    if not defaults:
        return {}
    raw_json = site_config.get(widget_config_key(widget_key))
    if not raw_json:
        return defaults
    try:
        parsed = json.loads(raw_json)
    except (TypeError, ValueError) as exc:
        LOGGER.warning("Malformed widget settings JSON for %s (%s); using defaults.", widget_key, exc)
        return defaults
    if not isinstance(parsed, dict):
        return defaults
    for param_name in defaults:
        if param_name in parsed and parsed[param_name] is not None:
            defaults[param_name] = str(parsed[param_name])
    return defaults


def _normalize_single_param(param_spec: Dict[str, Any], raw_val: Any) -> str:
    """Normalize single param."""
    name = str(param_spec["name"])
    ptype = str(param_spec.get("type", "text"))
    default_val = str(param_spec.get("default", ""))
    if ptype == "checkbox":
        return "true" if _is_truthy(raw_val) else "false"
    if ptype == "select":
        allowed = {opt[0] for opt in param_spec.get("options", [])}
        val = str(raw_val or default_val).strip()
        return val if val in allowed else default_val
    if name == "body_html":
        return str(raw_val or "")[:MAX_WIDGET_HTML_LEN].strip()
    if name.endswith("_url"):
        raw_url = str(raw_val or "").strip()
        return sanitize_url(raw_url, allow_relative=True, default="") if raw_url else ""
    max_len = MAX_WIDGET_HTML_LEN if ptype == "textarea" else MAX_WIDGET_TEXT_LEN
    return str(raw_val or "").strip()[:max_len]


def normalize_widget_params(widget_key: str, raw_form: Dict[str, Any]) -> Dict[str, str]:
    """Normalize widget params."""
    spec = REUSABLE_WIDGET_REGISTRY.get(widget_key)
    if not spec:
        raise ValueError(f"Unknown widget key: {widget_key}")
    return {
        str(param_spec["name"]): _normalize_single_param(param_spec, raw_form.get(str(param_spec["name"])))
        for param_spec in spec.get("params", [])
    }


def parse_widget_slots(site_config: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
    """Parse widget slots."""
    resolved: Dict[str, Dict[str, Any]] = {}
    for slot_key, slot_meta in PAGE_WIDGET_SLOTS.items():
        raw_enabled = site_config.get(slot_enabled_key(slot_key))
        enabled = slot_meta["default_enabled"] if raw_enabled is None else _is_truthy(raw_enabled)
        raw_widget = str(site_config.get(slot_widget_key(slot_key)) or slot_meta["default_widget"]).strip()
        if raw_widget != "none":
            spec = REUSABLE_WIDGET_REGISTRY.get(raw_widget)
            if not spec or slot_key not in spec.get("compatible_slots", ()):
                raw_widget = slot_meta["default_widget"]
        resolved[slot_key] = {"enabled": enabled, "widget_key": raw_widget}
    return resolved


def render_page_widget_slot(
    slot_key: str,
    build_ctx: Any,
    page_title: str = "",
    page_rel_path: str = "",
    rel_prefix: str = "",
) -> str:
    """Render the assigned configured widget for a page slot, or empty string if disabled/empty."""
    site_config = dict(getattr(build_ctx, "site_config", None) or {})
    slots = parse_widget_slots(site_config)
    slot_cfg = slots.get(slot_key)
    if not slot_cfg or not slot_cfg["enabled"]:
        return ""
    widget_key = slot_cfg["widget_key"]
    if not widget_key or widget_key == "none":
        return ""
    spec = REUSABLE_WIDGET_REGISTRY.get(widget_key)
    if not spec:
        return ""
    params = parse_widget_settings(site_config, widget_key)
    renderer: Callable[..., str] = spec["renderer"]
    return renderer(slot_key, params, build_ctx, page_title, page_rel_path, rel_prefix)

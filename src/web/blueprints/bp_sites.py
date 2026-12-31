# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Site Manager & Build Configuration
(/sites, /sites/switch, /sites/rename, /build-config, /build-config/taxonomies).
Manages fixed 5-slot Internal (storage/internal1..5) and External (EXTERNAL_BUILD_ROOT/external1..5) routing
plus checkbox-gated Taxonomy Build Inclusions (excluding a taxonomy skips it at build time without deleting data).
"""

from __future__ import annotations

from typing import Any, Dict, List

from src.domain.dom_security import sanitize_theme_pack, sanitize_typography_preset
from src.domain.dom_theme_engine import FONT_CHOICES_MONO, FONT_CHOICES_SANS, normalize_font_choice

import html
import logging
import os
import threading
from urllib.parse import urlparse
from src.infra.inf_logging import configure_logging
from src.infra.inf_paths import write_text_atomic
from flask import Blueprint, current_app, jsonify, request

from src.web.web_admin_shell_renderer import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_themes import clone_theme_pack
from src.services.svc_lifecycle import get_dashboard_summary
from src.services.svc_site_registry import EXTERNAL_SLOT_KEYS, INTERNAL_SLOT_KEYS, SiteRegistryService
from src.web.ui_components import redirect_with_flash, render_section_subnav
from src.infra.inf_schema_fields import FIELDS

bp_sites = Blueprint("bp_sites", __name__)
LOGGER = logging.getLogger(__name__)
_MAX_AGENTS_MD_BYTES = 512 * 1024


def _is_debug_mode() -> bool:
    """Return True when Flask debug mode or INTEGRITY_CMS_DEBUG env toggle is active."""
    if bool(current_app.debug):
        return True
    return os.environ.get("INTEGRITY_CMS_DEBUG", "").strip().lower() in ("1", "true", "yes", "on")


def _safe_next_url(raw_next: str, fallback: str = "/sites") -> str:
    """Perform safe next url."""
    cleaned = str(raw_next or "").strip()
    if not cleaned or "\\" in cleaned or any(ord(char) < 32 for char in cleaned):
        return fallback
    if not cleaned.startswith("/") or cleaned.startswith("//"):
        return fallback
    parsed = urlparse(cleaned)
    if parsed.scheme or parsed.netloc:
        return fallback
    return cleaned


def _get_state_lock() -> threading.RLock:
    """Return state lock."""
    lock = current_app.config.get("CMS_STATE_LOCK")
    if lock is None:
        lock = threading.RLock()
        current_app.config["CMS_STATE_LOCK"] = lock
    return lock


def _get_registry() -> SiteRegistryService:
    """Return registry."""
    registry = current_app.config.get("SITE_REGISTRY")
    if registry is None:
        registry = SiteRegistryService(current_app.config["CMS_PATHS"])
        registry.bootstrap_registry()
        current_app.config["SITE_REGISTRY"] = registry
    return registry


def _render_slot_rows(slots, active_key: str, mode_ready: bool) -> str:
    """Render slot rows."""
    rows = []
    for slot in slots:
        key = str(slot.get(FIELDS.SLOT_KEY, ""))
        label = str(slot.get(FIELDS.SLOT_LABEL, key))
        data_dir = str(slot.get(FIELDS.SLOT_DATA_DIR) or "(configure external root)")
        build_dir = str(slot.get(FIELDS.SLOT_BUILD_DIR) or "(configure external root)")
        is_active = key == active_key
        is_init = bool(slot.get(FIELDS.SLOT_IS_INITIALIZED))
        status_text = "ACTIVE" if is_active else ("READY" if is_init else "EMPTY")
        if is_active:
            action_cell = '<span class="btn btn-red icms-cursor-default">Loaded</span>'
        elif mode_ready:
            action_cell = (
                '<form class="icms-m-0" method="post" action="/sites/switch">'
                + csrf_input()
                + f'<input type="hidden" name="slot_key" value="{html.escape(key)}">'
                + '<input type="hidden" name="next" value="/sites">'
                + '<button class="btn" type="submit">Load Site</button></form>'
            )
        else:
            action_cell = '<a class="btn" href="/build-config">Set Root</a>'

        rename_form = (
            '<form class="icms-inline-row" method="post" action="/sites/rename">'
            + csrf_input()
            + f'<input type="hidden" name="slot_key" value="{html.escape(key)}">'
            + f'<input class="icms-select-compact" type="text" name="slot_label" value="{html.escape(label)}" required>'
            + '<button class="btn" type="submit">Save</button></form>'
        )
        rows.append(
            "<tr>"
            f"<td><div class='row-actions'>{action_cell}</div></td>"
            f"<td><code>{html.escape(key)}</code></td>"
            f"<td>{rename_form}</td>"
            f"<td>{status_text}</td>"
            f"<td><code>{html.escape(data_dir)}</code></td>"
            f"<td><code>{html.escape(build_dir)}</code></td>"
            "</tr>"
        )
    return "".join(rows)


def _render_taxonomy_gates_card(current_paths) -> str:
    """Render taxonomy gates card."""
    crud = EntityCRUDService(current_paths)
    archetypes = crud.list_records("ArchetypeRegistry")
    checkboxes = []
    for arch in archetypes:
        arch_id = str(arch.get(FIELDS.ARCH_ID) or "")
        arch_name = str(arch.get(FIELDS.ARCH_NAME) or arch_id)
        checked_attr = " checked" if bool(arch.get(FIELDS.ARCH_ENABLED, True)) else ""
        checkboxes.append(
            '<label class="icms-check-chip">'
            f'<input type="checkbox" name="enabled_taxonomies" value="{html.escape(arch_id)}"{checked_attr} '
            'class="icms-check-input">'
            f'<span>{html.escape(arch_name)} <code>({html.escape(arch_id)})</code></span>'
            "</label>"
        )
    return (
        '<div class="card"><h2>Taxonomy Build Gates (Include / Exclude in Static Build)</h2>'
        '<p class="icms-help">'
        'Unchecking a taxonomy excludes its pages, feeds, and navigation links from the static '
        'build without removing any database records.</p>'
        '<form method="post" action="/build-config/taxonomies">'
        + csrf_input()
        + f'<div class="icms-row icms-mb-14">{"".join(checkboxes)}</div>'
        + '<button class="btn btn-red" type="submit">Save Taxonomy Build Gates</button>'
        + "</form></div>"
    )




def _render_clone_slot_card(mode_slots: List[Dict[str, Any]], active_key: str) -> str:
    """Render clone slot card."""
    source_options = "".join(
        f'<option value="{html.escape(slot_record[FIELDS.SLOT_KEY])}"'
        f'{" selected" if slot_record[FIELDS.SLOT_KEY] == active_key else ""}>'
        f'{html.escape(slot_record[FIELDS.SLOT_LABEL])} ({html.escape(slot_record[FIELDS.SLOT_KEY])})'
        f'{" - Initialized" if slot_record.get(FIELDS.SLOT_IS_INITIALIZED) else " - Dormant"}</option>'
        for slot_record in mode_slots
    )
    default_target = next(
        (slot_record[FIELDS.SLOT_KEY] for slot_record in mode_slots if slot_record[FIELDS.SLOT_KEY] != active_key),
        active_key,
    )
    target_options = "".join(
        f'<option value="{html.escape(slot_record[FIELDS.SLOT_KEY])}"'
        f'{" selected" if slot_record[FIELDS.SLOT_KEY] == default_target else ""}>'
        f'{html.escape(slot_record[FIELDS.SLOT_LABEL])} ({html.escape(slot_record[FIELDS.SLOT_KEY])})'
        f'{" - Initialized" if slot_record.get(FIELDS.SLOT_IS_INITIALIZED) else " - Dormant"}</option>'
        for slot_record in mode_slots
    )
    return (
        '<div class="card"><h2>Clone Site Slot</h2>'
        '<p class="icms-help">Copy MFDB tables, content bodies, media assets, and standalone apps from one slot '
        'into another (for staging, backups, or cross-slot migration).</p>'
        '<form method="post" action="/sites/clone">'
        + csrf_input()
        + '<div class="icms-row icms-mb-10">'
        + f'<div class="icms-col"><label>Source Slot</label><select name="source_slot">{source_options}</select></div>'
        + f'<div class="icms-col"><label>Target Slot</label><select name="target_slot">{target_options}</select></div>'
        + '</div>'
        + '<label class="icms-row--sm icms-row--center icms-mb-10">'
        + '<input class="icms-check-input" type="checkbox" name="overwrite" value="1"> Overwrite target '
        'slot if already initialized</label>'
        + '<button class="btn" type="submit">Clone Slot Data</button>'
        + '</form></div>'
    )


@bp_sites.route("/sites")
def sites_index() -> Any:
    """Handle GET /sites (sites index)."""
    paths = current_app.config["CMS_PATHS"]
    registry = _get_registry()
    registry_config = registry.get_config()
    build_mode = registry_config.get("build_mode", "internal")
    external_build_root = registry_config.get("external_build_root", "")
    active_key = paths.site_key
    mode_slots = registry.list_slots(mode=build_mode)

    options_html = "".join(
        f'<option value="{html.escape(slot_record[FIELDS.SLOT_KEY])}"'
        f'{" selected" if slot_record[FIELDS.SLOT_KEY] == active_key else ""}>'
        f'{html.escape(slot_record[FIELDS.SLOT_LABEL])} ({html.escape(slot_record[FIELDS.SLOT_KEY])})</option>'
        for slot_record in mode_slots
    )
    rows_html = _render_slot_rows(
        mode_slots, active_key=active_key, mode_ready=(build_mode == "internal" or bool(external_build_root))
    )
    slots_table = render_scroll_table(
        ["Actions", "Slot Key", "Site Label", "Status", "Data Directory", "Build Directory"],
        rows_html,
        empty_message="No site slots configured.",
    )

    body = (
        '<div class="icms-hero">'
        "<div>"
        f'<h2 class="icms-hero-title">Active Slot: {html.escape(active_key)}</h2>'
        f'<p class="icms-hero-sub">MODE: {html.escape(build_mode.upper())} &middot; '
        f'DATA: {html.escape(str(paths.active_data_dir))} &middot; '
        f'BUILD: {html.escape(str(paths.builds_dir))}</p>'
        "</div>"
        '<div class="icms-quick-actions">'
        '<a class="btn" href="/build-config">Build Configuration</a>'
        "</div>"
        "</div>"
        '<div class="card"><h2>Switch Active Site Slot</h2>'
        '<form class="icms-row icms-row--end" method="post" action="/sites/switch">'
        + csrf_input()
        + '<input type="hidden" name="next" value="/sites">'
        + '<div class="icms-col--lg">'
        + f'<label>Select {html.escape(build_mode.title())} Site Slot (Fixed 5 Slots)</label>'
        + f'<select class="icms-mb-0" name="slot_key">{options_html}</select>'
        + "</div>"
        + '<button class="btn btn-red" type="submit">Load Selected Site</button>'
        + "</form></div>"
        '<div class="card">'
        f"<h2>{html.escape(build_mode.title())} Site Slots ({len(mode_slots)})</h2>"
        f"{slots_table}</div>"
        + _render_clone_slot_card(mode_slots, active_key)
    )
    return render_admin_shell(
        "Site Manager",
        body,
        get_dashboard_summary(paths),
        breadcrumb="IntegrityCMS / Site Manager",
        flash_msg=request.args.get("msg", "") or getattr(registry, "recovery_notice", ""),
        flash_level=request.args.get(
            "level",
            "err" if getattr(registry, "recovery_notice", "") and not request.args.get("msg") else "info"
        ),
    )


@bp_sites.route("/sites/switch", methods=["POST"])
def sites_switch() -> Any:
    """Handle POST /sites/switch (sites switch)."""
    registry = _get_registry()
    slot_key = request.form.get(FIELDS.SLOT_KEY, "").strip()
    next_url = _safe_next_url(request.form.get("next", "/sites"), fallback="/sites")

    try:
        with _get_state_lock():
            current_paths = current_app.config["CMS_PATHS"]
            preview_mgr = current_app.config.get("PREVIEW_MANAGER")
            new_paths = registry.switch_active_slot(slot_key, current_paths=current_paths, preview_manager=preview_mgr)
            current_app.config["CMS_PATHS"] = new_paths
            configure_logging(new_paths)
            current_app.config["MTV_OUTPUT_ROOT"] = str((new_paths.exports_dir / new_paths.site_key).resolve())
        return redirect_with_flash(next_url, f"Loaded site slot: {new_paths.site_key}")
    except ValueError as exc:
        return redirect_with_flash(next_url, str(exc), "err")


@bp_sites.route("/sites/clone", methods=["POST"])
def sites_clone() -> Any:
    """Handle POST /sites/clone (sites clone)."""
    registry = _get_registry()
    source_slot = request.form.get("source_slot", "").strip()
    target_slot = request.form.get("target_slot", "").strip()
    overwrite = request.form.get("overwrite") == "1"
    try:
        with _get_state_lock():
            result = registry.clone_slot(source_slot, target_slot, overwrite=overwrite)
        return redirect_with_flash(
            "/sites",
            f"Cloned {result['source_slot']} to {result['target_slot']} ({result['files_copied']} "
            f"file(s), {result['bytes_copied']} B).",
        )
    except (OSError, ValueError) as exc:
        return redirect_with_flash("/sites", str(exc), "err")


@bp_sites.route("/sites/rename", methods=["POST"])
def sites_rename() -> Any:
    """Handle POST /sites/rename (sites rename)."""
    registry = _get_registry()
    slot_key = request.form.get(FIELDS.SLOT_KEY, "").strip()
    slot_label = request.form.get(FIELDS.SLOT_LABEL, "").strip()
    try:
        updated_slot = registry.rename_slot(slot_key, slot_label)
        return redirect_with_flash(
            "/sites",
            f"Updated label for {updated_slot[FIELDS.SLOT_KEY]} to {updated_slot[FIELDS.SLOT_LABEL]}"
        )
    except ValueError as exc:
        return redirect_with_flash("/sites", str(exc), "err")



def _render_font_preview_and_clone_html(
    active_font_heading: str,
    active_font_body: str,
    active_font_mono: str,
    options: str,
) -> str:
    """Render the active slot font preview block and theme-pack clone form."""
    safe_h = html.escape(active_font_heading)
    safe_b = html.escape(active_font_body)
    safe_m = html.escape(active_font_mono)
    return (
        '<div class="icms-mt-12 icms-font-preview">'
        f'<div class="icms-font-preview__meta">'
        f"Active Slot Font Preview &middot; Heading: {safe_h} &middot; "
        f"Body: {safe_b} &middot; Code: {safe_m}</div>"
        f'<div class="icms-font-preview__heading">Heading Sample ({safe_h})</div>'
        f'<div class="icms-font-preview__body">'
        f"Body prose sample rendered with {safe_b} for the active site slot.</div>"
        f'<code class="icms-font-preview__code">code_sample({safe_m}) == "saved"</code>'
        "</div>"
        '<form class="icms-row icms-row--end icms-mt-12" method="post" action="/build-config/theme-pack/clone">'
        + csrf_input()
        + '<div class="icms-col--md">'
        '<label for="clone_source_pack">Clone From Theme</label>'
        f'<select class="icms-mb-0" id="clone_source_pack" name="source_pack">{options}</select>'
        "</div>"
        '<div class="icms-col--md">'
        '<label for="clone_new_pack">New Theme Name</label>'
        '<input class="icms-mb-0" id="clone_new_pack" type="text" name="new_theme_pack" '
        'placeholder="my-custom-theme" required>'
        "</div>"
        '<label class="icms-checkbox-inline">'
        '<input type="checkbox" name="activate_after_clone" value="1"> Activate</label>'
        '<button class="btn" type="submit">Clone Theme</button>'
        "</form></div>"
    )


def _render_theme_pack_card(paths) -> str:
    """Render theme pack card."""
    crud = EntityCRUDService(paths)
    cfg_map = crud.get_site_config_map()
    packs = paths.list_theme_packs()
    active_pack = sanitize_theme_pack(cfg_map.get("theme_pack", "default"))
    if active_pack not in packs:
        active_pack = "default"
    active_typography = sanitize_typography_preset(cfg_map.get("typography_preset", "default"))
    active_font_heading = normalize_font_choice(cfg_map.get("font_heading", "default"), kind="sans")
    active_font_body = normalize_font_choice(cfg_map.get("font_body", "default"), kind="sans")
    active_font_mono = normalize_font_choice(cfg_map.get("font_mono", "default"), kind="mono")
    options = "".join(
        f'<option value="{html.escape(pack_name)}"{" selected" if pack_name == active_pack else ""}>'
        f"{html.escape(pack_name)} (resources/themes/{html.escape(pack_name)}/)</option>"
        for pack_name in packs
    )
    typography_choices = (
        ("default", "Default (theme bundle tokens)"),
        ("modern_blog", "Modern Blog (Plus Jakarta Sans + Inter + JetBrains Mono, fluid clamp, 65ch)"),
    )
    typography_options = "".join(
        f'<option value="{html.escape(preset_key)}"{" selected" if preset_key == active_typography else ""}>'
        f"{html.escape(preset_label)}</option>"
        for preset_key, preset_label in typography_choices
    )
    heading_font_options = "".join(
        f'<option value="{html.escape(font_spec["key"])}"'
        f'{" selected" if font_spec["key"] == active_font_heading else ""}>'
        f"{html.escape(font_spec['label'])}</option>"
        for font_spec in FONT_CHOICES_SANS
    )
    body_font_options = "".join(
        f'<option value="{html.escape(font_spec["key"])}"{" selected" if font_spec["key"] == active_font_body else ""}>'
        f"{html.escape(font_spec['label'])}</option>"
        for font_spec in FONT_CHOICES_SANS
    )
    mono_font_options = "".join(
        f'<option value="{html.escape(font_spec["key"])}"{" selected" if font_spec["key"] == active_font_mono else ""}>'
        f"{html.escape(font_spec['label'])}</option>"
        for font_spec in FONT_CHOICES_MONO
    )
    return (
        '<div class="card"><h2>Theme Bundle (Skeletons + Stylesheets)</h2>'
        '<p class="icms-help">'
        'Each theme bundle lives under <code>resources/themes/&lt;name&gt;/</code> with its own '
        '<code>styles/</code> and <code>templates/</code> folders. Drop a new folder there later to add a theme.</p>'
        '<form class="icms-row icms-row--end" method="post" action="/build-config/theme-pack">'
        + csrf_input()
        + '<div class="icms-col--lg">'
        + '<label for="theme_pack_select">Active Theme Bundle</label>'
        + f'<select class="icms-mb-0" id="theme_pack_select" name="theme_pack">{options}</select>'
        + "</div>"
        + '<button class="btn btn-red" type="submit">Apply Theme Bundle</button>'
        + "</form>"
        + '<form class="icms-row icms-row--end icms-mt-12" method="post" action="/build-config/typography-preset">'
        + csrf_input()
        + '<div class="icms-col--lg">'
        + '<label for="typography_preset_select">Typography Preset (Per Site Build)</label>'
        + '<select class="icms-mb-0" id="typography_preset_select" name="typography_preset">'
        f'{typography_options}</select>'
        + "</div>"
        + '<button class="btn" type="submit">Apply Typography</button>'
        + "</form>"
        + '<form class="icms-row icms-row--end icms-mt-12" method="post" action="/build-config/fonts">'
        + csrf_input()
        + '<div class="icms-col--md"><label for="font_heading_select">Heading Font (Saved Per Slot)</label>'
        + '<select class="icms-mb-0" id="font_heading_select" name="font_heading">'
        + f"{heading_font_options}</select></div>"
        + '<div class="icms-col--md"><label for="font_body_select">Body Font (Saved Per Slot)</label>'
        + f'<select class="icms-mb-0" id="font_body_select" name="font_body">{body_font_options}</select></div>'
        + '<div class="icms-col--md"><label for="font_mono_select">Code Font (Saved Per Slot)</label>'
        + f'<select class="icms-mb-0" id="font_mono_select" name="font_mono">{mono_font_options}</select></div>'
        + '<button class="btn btn-red" type="submit">Save Fonts</button>'
        + "</form>"
        + _render_font_preview_and_clone_html(active_font_heading, active_font_body, active_font_mono, options)
    )

@bp_sites.route("/build-config/theme-pack", methods=["POST"])
def build_config_theme_pack() -> Any:
    """Handle POST /build-config/theme-pack (build config theme pack)."""
    requested = sanitize_theme_pack(request.form.get("theme_pack", "default"))
    with _get_state_lock():
        paths = current_app.config["CMS_PATHS"]
        if requested not in paths.list_theme_packs():
            return redirect_with_flash("/build-config?tab=theme", f"Theme bundle not found: {requested}", "err")
        EntityCRUDService(paths).set_site_config("theme_pack", requested, group="theme")
    return redirect_with_flash("/build-config?tab=theme", f"Active theme bundle set to: {requested}")


@bp_sites.route("/build-config/typography-preset", methods=["POST"])
def build_config_typography_preset() -> Any:
    """Handle POST /build-config/typography-preset (build config typography preset)."""
    requested = sanitize_typography_preset(request.form.get("typography_preset", "default"))
    with _get_state_lock():
        paths = current_app.config["CMS_PATHS"]
        EntityCRUDService(paths).set_site_config("typography_preset", requested, group="theme")
    return redirect_with_flash("/build-config?tab=theme", f"Typography preset set to: {requested}")


@bp_sites.route("/build-config/fonts", methods=["POST"])
def build_config_fonts() -> Any:
    """Handle POST /build-config/fonts (build config fonts)."""
    selected_heading = normalize_font_choice(request.form.get("font_heading", "default"), kind="sans")
    selected_body = normalize_font_choice(request.form.get("font_body", "default"), kind="sans")
    selected_mono = normalize_font_choice(request.form.get("font_mono", "default"), kind="mono")
    with _get_state_lock():
        paths = current_app.config["CMS_PATHS"]
        EntityCRUDService(paths).set_site_configs(
            {
                "font_heading": selected_heading,
                "font_body": selected_body,
                "font_mono": selected_mono,
            },
            group="theme",
        )
    return redirect_with_flash(
        "/build-config?tab=theme",
        f"Fonts saved for this site slot: heading={selected_heading}, body={selected_body}, code={selected_mono}",
    )


@bp_sites.route("/build-config/theme-pack/clone", methods=["POST"])
def build_config_theme_pack_clone() -> Any:
    """Handle POST /build-config/theme-pack/clone (build config theme pack clone)."""
    source_pack = request.form.get("source_pack", "default")
    new_pack = request.form.get("new_theme_pack", "")
    activate = request.form.get("activate_after_clone", "") == "1"
    try:
        with _get_state_lock():
            paths = current_app.config["CMS_PATHS"]
            cloned = clone_theme_pack(paths, source_pack, new_pack, activate=activate)
    except ValueError as exc:
        return redirect_with_flash("/build-config?tab=theme", str(exc), "err")
    suffix = " and activated" if cloned["activated"] else ""
    return redirect_with_flash(
        "/build-config?tab=theme",
        f"Cloned theme '{cloned['source_pack']}' to '{cloned['new_pack']}' ({cloned['files_copied']} files){suffix}.",
    )


@bp_sites.route("/build-config/taxonomies", methods=["POST"])
def build_config_taxonomies() -> Any:
    """Handle POST /build-config/taxonomies (build config taxonomies)."""
    enabled_set = set(request.form.getlist("enabled_taxonomies"))
    with _get_state_lock():
        paths = current_app.config["CMS_PATHS"]
        crud = EntityCRUDService(paths)
        arch_updates = {
            arch[FIELDS.RECORD_UUID]: {"arch_enabled": str(arch.get(FIELDS.ARCH_ID) or "") in enabled_set}
            for arch in crud.list_records("ArchetypeRegistry")
            if bool(arch.get(FIELDS.ARCH_ENABLED, True)) != (str(arch.get(FIELDS.ARCH_ID) or "") in enabled_set)
        }
        if arch_updates:
            crud.db.batch_update_records("ArchetypeRegistry", arch_updates)
    return redirect_with_flash(
        "/build-config?tab=taxonomies",
        f"Updated taxonomy build gates ({len(enabled_set)} enabled).",
    )


def _render_slot_preview_cards(current_paths, external_build_root: str) -> str:
    """Render slot preview cards."""
    internal_rows_html = "".join(
        f"<tr><td><code>{slot_key}</code></td>"
        f"<td><code>{html.escape(str(current_paths.storage_dir / slot_key / 'data'))}</code></td>"
        f"<td><code>{html.escape(str(current_paths.storage_dir / slot_key / 'build'))}</code></td></tr>"
        for slot_key in INTERNAL_SLOT_KEYS
    )
    external_base_label = external_build_root or "<EXTERNAL_BUILD_ROOT>"
    external_rows_html = "".join(
        f"<tr><td><code>{slot_key}</code></td>"
        f"<td><code>{html.escape(external_base_label)}/{slot_key}/data</code></td>"
        f"<td><code>{html.escape(external_base_label)}/{slot_key}/build</code></td></tr>"
        for slot_key in EXTERNAL_SLOT_KEYS
    )
    headers = ["Slot", "Data", "Build"]
    return (
        '<div class="card-grid">'
        '<div class="card"><h3>Internal Slots (storage/internal1..5)</h3>'
        f"{render_scroll_table(headers, internal_rows_html)}</div>"
        '<div class="card"><h3>External Slots (EXTERNAL_BUILD_ROOT/external1..5)</h3>'
        f"{render_scroll_table(headers, external_rows_html)}</div>"
        "</div>"
    )


_BUILD_CONFIG_TABS = (
    ("mode", "/build-config", "Build Target"),
    ("theme", "/build-config?tab=theme", "Theme & Typography"),
    ("taxonomies", "/build-config?tab=taxonomies", "Taxonomy Gates"),
    ("slots", "/build-config?tab=slots", "Slot Paths"),
)
_BUILD_CONFIG_TAB_LABELS = {key: label for key, _, label in _BUILD_CONFIG_TABS}


def _render_build_mode_card(build_mode: str, external_build_root: str) -> str:
    """Render the Build Target Mode (Internal vs External) card."""
    internal_checked = " checked" if build_mode == "internal" else ""
    external_checked = " checked" if build_mode == "external" else ""
    return (
        '<div class="card"><h2>Build Target Mode (Internal vs External)</h2>'
        '<form method="post" action="/build-config">'
        + csrf_input()
        + '<div class="icms-row--lg icms-mb-16">'
        + '<label class="icms-check-label">'
        + f'<input class="icms-check-input" type="radio" name="build_mode" value="internal"{internal_checked}> '
        + "Internal (storage/internal1..5)</label>"
        + '<label class="icms-check-label">'
        + f'<input class="icms-check-input" type="radio" name="build_mode" value="external"{external_checked}> '
        + "External (EXTERNAL_BUILD_ROOT/external1..5)</label>"
        + "</div>"
        + '<label for="external_build_root">External Build Root Directory (Required for External mode)</label>'
        + '<input id="external_build_root" type="text" name="external_build_root" '
        f'value="{html.escape(external_build_root)}" placeholder="/path/to/external_sites_root">'
        + '<button class="btn btn-red" type="submit">Save Build Configuration</button>'
        + "</form></div>"
    )


@bp_sites.route("/build-config", methods=["GET", "POST"])
def build_config() -> Any:
    """Handle GET/POST /build-config (Build Configuration sub-tab workspace)."""
    registry = _get_registry()
    current_paths = current_app.config["CMS_PATHS"]

    if request.method == "POST":
        build_mode = request.form.get("build_mode", "internal").strip().lower()
        external_root = request.form.get("external_build_root", "").strip()
        try:
            with _get_state_lock():
                current_paths = current_app.config["CMS_PATHS"]
                preview_manager = current_app.config.get("PREVIEW_MANAGER")
                new_paths = registry.configure_build_mode(
                    build_mode=build_mode,
                    external_build_root=external_root,
                    current_paths=current_paths,
                    preview_manager=preview_manager,
                )
                current_app.config["CMS_PATHS"] = new_paths
                configure_logging(new_paths)
                current_app.config["MTV_OUTPUT_ROOT"] = str((new_paths.exports_dir / new_paths.site_key).resolve())
            return redirect_with_flash(
                "/build-config",
                f"Build mode set to {new_paths.build_mode.upper()} (active slot: {new_paths.site_key})",
            )
        except ValueError as exc:
            return redirect_with_flash("/build-config", str(exc), "err")

    registry_config = registry.get_config()
    build_mode = registry_config.get("build_mode", "internal")
    external_build_root = registry_config.get("external_build_root", "")
    active_tab = (request.args.get("tab") or "mode").strip().lower()
    if active_tab not in _BUILD_CONFIG_TAB_LABELS:
        active_tab = "mode"
    if active_tab == "theme":
        section_html = _render_theme_pack_card(current_paths)
    elif active_tab == "taxonomies":
        section_html = _render_taxonomy_gates_card(current_paths)
    elif active_tab == "slots":
        section_html = _render_slot_preview_cards(current_paths, external_build_root)
    else:
        section_html = _render_build_mode_card(build_mode, external_build_root)

    subnav = render_section_subnav(
        list(_BUILD_CONFIG_TABS), active_tab, aria_label="Build Configuration Sections"
    )
    body = subnav + section_html + _render_debug_agents_card()
    return render_admin_shell(
        "Build Configuration",
        body,
        get_dashboard_summary(current_paths),
        breadcrumb=f"IntegrityCMS / Build / {_BUILD_CONFIG_TAB_LABELS[active_tab]}",
        flash_msg=request.args.get("msg", "") or getattr(registry, "recovery_notice", ""),
        flash_level=request.args.get(
            "level",
            "err" if getattr(registry, "recovery_notice", "") and not request.args.get("msg") else "info",
        ),
    )


def _render_debug_agents_card() -> str:
    """Render the hidden debug-only AGENTS.md editor trigger and modal dialog on /build-config."""
    if not _is_debug_mode():
        return ""
    return (
        '<div class="card"><h2>Debug Tools</h2>'
        '<p class="icms-help">'
        'Debug mode is active. Edit and save the root CMS <code>AGENTS.md</code> file directly.</p>'
        '<button class="btn" type="button" id="icms-agents-open-btn" '
        'data-icms-agents-modal="open">Edit AGENTS.md (Debug)</button>'
        '<div class="icms-fs-modal" id="icms-agents-modal" role="dialog" aria-modal="true" '
        'aria-label="Edit root AGENTS.md" hidden>'
        '<div class="icms-fs-modal__head">'
        '<h3 class="icms-fs-modal__title">Edit Root AGENTS.md (Debug Mode)</h3>'
        '<button class="btn" type="button" data-icms-agents-close="1">Close</button>'
        "</div>"
        '<div class="icms-fs-modal__body">'
        '<p class="icms-quick-modal__status" id="icms-agents-status" hidden></p>'
        '<form id="icms-agents-form" method="post" action="/build-config/debug/agents-md">'
        + csrf_input()
        + '<label for="icms-agents-textarea">Root AGENTS.md Contents</label>'
        + '<textarea id="icms-agents-textarea" name="content" class="icms-agents-modal__textarea" '
        'rows="20" spellcheck="false"></textarea>'
        + '<div class="icms-fs-modal__foot icms-agents-modal__foot">'
        + '<span class="icms-fs-item__meta" id="icms-agents-meta">AGENTS.md</span>'
        + '<div class="icms-row--sm">'
        + '<button class="btn" type="button" data-icms-agents-close="1">Cancel</button>'
        + '<button class="btn btn-red" type="submit" id="icms-agents-save-btn">Save AGENTS.md</button>'
        + "</div></div></form></div></div></div>"
    )


def _wants_json_payload() -> bool:
    """Return True when the caller prefers a JSON response."""
    accept = request.headers.get("Accept", "")
    return "application/json" in accept or request.is_json


@bp_sites.route("/build-config/debug/agents-md", methods=["GET", "POST"])
def build_config_debug_agents_md() -> Any:
    """Handle GET/POST /build-config/debug/agents-md when debug mode is enabled."""
    if not _is_debug_mode():
        if request.method == "POST" and not _wants_json_payload():
            return redirect_with_flash("/build-config", "Debug mode is disabled.", "err")
        return jsonify({"ok": False, "error": "Debug mode is disabled."}), 403

    current_paths = current_app.config["CMS_PATHS"]
    agents_path = current_paths.resolve_confined("AGENTS.md", current_paths.root)

    if request.method == "GET":
        exists = agents_path.is_file()
        content = agents_path.read_text(encoding="utf-8") if exists else ""
        return jsonify({
            "ok": True,
            "path": "AGENTS.md",
            "exists": exists,
            "content": content,
            "bytes": len(content.encode("utf-8")),
        })

    if request.is_json:
        raw_payload = request.get_json(silent=True) or {}
        content = raw_payload.get("content")
    else:
        content = request.form.get("content")

    if not isinstance(content, str):
        return jsonify({"ok": False, "error": "Missing AGENTS.md content."}), 400
    encoded_len = len(content.encode("utf-8"))
    if encoded_len > _MAX_AGENTS_MD_BYTES:
        return jsonify({"ok": False, "error": "AGENTS.md exceeds 512 KiB size limit."}), 400

    with _get_state_lock():
        write_text_atomic(agents_path, content)
    LOGGER.info("Updated root AGENTS.md via debug editor bytes=%d", encoded_len)
    if _wants_json_payload():
        return jsonify({"ok": True, "path": "AGENTS.md", "bytes": encoded_len})
    return redirect_with_flash("/build-config", f"Saved root AGENTS.md ({encoded_len} bytes).")

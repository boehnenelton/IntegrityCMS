"""
Tier 5 Blueprint: Site Manager & Build Configuration
(/sites, /sites/switch, /sites/rename, /build-config, /build-config/taxonomies).
Manages fixed 5-slot Internal (storage/internal1..5) and External (EXTERNAL_BUILD_ROOT/external1..5) routing
plus checkbox-gated Taxonomy Build Inclusions (excluding a taxonomy skips it at build time without deleting data).
"""

from __future__ import annotations

from src.domain.dom_security import sanitize_theme_pack

import html
import threading
from urllib.parse import quote, urlparse
from flask import Blueprint, current_app, redirect, request

from src.infra.inf_web_shell import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import get_dashboard_summary
from src.services.svc_site_registry import EXTERNAL_SLOT_KEYS, INTERNAL_SLOT_KEYS, SiteRegistryService

bp_sites = Blueprint("bp_sites", __name__)


def _safe_next_url(raw_next: str, fallback: str = "/sites") -> str:
    cleaned = str(raw_next or "").strip()
    if not cleaned or "\\" in cleaned or any(ord(ch) < 32 for ch in cleaned):
        return fallback
    if not cleaned.startswith("/") or cleaned.startswith("//"):
        return fallback
    parsed = urlparse(cleaned)
    if parsed.scheme or parsed.netloc:
        return fallback
    return cleaned


def _get_state_lock() -> threading.RLock:
    lock = current_app.config.get("CMS_STATE_LOCK")
    if lock is None:
        lock = threading.RLock()
        current_app.config["CMS_STATE_LOCK"] = lock
    return lock


def _get_registry() -> SiteRegistryService:
    registry = current_app.config.get("SITE_REGISTRY")
    if registry is None:
        registry = SiteRegistryService(current_app.config["CMS_PATHS"])
        registry.bootstrap_registry()
        current_app.config["SITE_REGISTRY"] = registry
    return registry


def _render_slot_rows(slots, active_key: str, mode_ready: bool) -> str:
    rows = []
    for slot in slots:
        key = str(slot.get("slot_key", ""))
        label = str(slot.get("slot_label", key))
        data_dir = str(slot.get("slot_data_dir") or "(configure external root)")
        build_dir = str(slot.get("slot_build_dir") or "(configure external root)")
        is_active = key == active_key
        is_init = bool(slot.get("slot_is_initialized"))
        status_text = "ACTIVE" if is_active else ("READY" if is_init else "EMPTY")
        if is_active:
            action_cell = '<span class="btn btn-red" style="cursor:default;">Loaded</span>'
        elif mode_ready:
            action_cell = (
                '<form method="post" action="/sites/switch" style="margin:0;">'
                + csrf_input()
                + f'<input type="hidden" name="slot_key" value="{html.escape(key)}">'
                + '<input type="hidden" name="next" value="/sites">'
                + '<button class="btn" type="submit">Load Site</button></form>'
            )
        else:
            action_cell = '<a class="btn" href="/build-config">Set Root</a>'

        rename_form = (
            '<form method="post" action="/sites/rename" style="display:flex;gap:6px;align-items:center;margin:0;">'
            + csrf_input()
            + f'<input type="hidden" name="slot_key" value="{html.escape(key)}">'
            + f'<input type="text" name="slot_label" value="{html.escape(label)}" style="margin:0;min-width:130px;padding:4px 8px;" required>'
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
    crud = EntityCRUDService(current_paths)
    archetypes = crud.list_records("ArchetypeRegistry")
    checkboxes = []
    for arch in archetypes:
        arch_id = str(arch.get("arch_id") or "")
        arch_name = str(arch.get("arch_name") or arch_id)
        checked_attr = " checked" if bool(arch.get("arch_enabled", True)) else ""
        checkboxes.append(
            '<label style="display:inline-flex;align-items:center;gap:8px;cursor:pointer;'
            'padding:6px 10px;border:1px solid var(--bdr-strong);background:var(--elev);'
            'color:var(--fg);font-size:12px;margin:0;">'
            f'<input type="checkbox" name="enabled_taxonomies" value="{html.escape(arch_id)}"{checked_attr} '
            'style="width:auto;margin:0;">'
            f'<span>{html.escape(arch_name)} <code>({html.escape(arch_id)})</code></span>'
            "</label>"
        )
    return (
        '<div class="card"><h2>Taxonomy Build Gates (Include / Exclude in Static Build)</h2>'
        '<p style="color:var(--muted);font-size:12px;margin:0 0 12px;">'
        'Unchecking a taxonomy excludes its pages, feeds, and navigation links from the static build without removing any database records.</p>'
        '<form method="post" action="/build-config/taxonomies">'
        + csrf_input()
        + f'<div style="display:flex;flex-wrap:wrap;gap:10px;margin-bottom:14px;">{"".join(checkboxes)}</div>'
        + '<button class="btn btn-red" type="submit">Save Taxonomy Build Gates</button>'
        + "</form></div>"
    )


@bp_sites.route("/sites")
def sites_index():
    paths = current_app.config["CMS_PATHS"]
    registry = _get_registry()
    registry_config = registry.get_config()
    build_mode = registry_config.get("build_mode", "internal")
    external_build_root = registry_config.get("external_build_root", "")
    active_key = paths.site_key
    mode_slots = registry.list_slots(mode=build_mode)

    options_html = "".join(
        f'<option value="{html.escape(slot_record["slot_key"])}"{" selected" if slot_record["slot_key"] == active_key else ""}>'
        f'{html.escape(slot_record["slot_label"])} ({html.escape(slot_record["slot_key"])})</option>'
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
        '<form method="post" action="/sites/switch" style="display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end;">'
        + csrf_input()
        + '<input type="hidden" name="next" value="/sites">'
        + '<div style="flex:1 1 240px;min-width:0;">'
        + f'<label>Select {html.escape(build_mode.title())} Site Slot (Fixed 5 Slots)</label>'
        + f'<select name="slot_key" style="margin-bottom:0;">{options_html}</select>'
        + "</div>"
        + '<button class="btn btn-red" type="submit">Load Selected Site</button>'
        + "</form></div>"
        '<div class="card">'
        f"<h2>{html.escape(build_mode.title())} Site Slots ({len(mode_slots)})</h2>"
        f"{slots_table}</div>"
    )
    return render_admin_shell(
        "Site Manager",
        body,
        get_dashboard_summary(paths),
        breadcrumb="IntegrityCMS / Site Manager",
        flash_msg=request.args.get("msg", "") or getattr(registry, "recovery_notice", ""),
        flash_level=request.args.get("level", "error" if getattr(registry, "recovery_notice", "") and not request.args.get("msg") else "info"),
    )


@bp_sites.route("/sites/switch", methods=["POST"])
def sites_switch():
    registry = _get_registry()
    slot_key = request.form.get("slot_key", "").strip()
    next_url = _safe_next_url(request.form.get("next", "/sites"), fallback="/sites")

    try:
        with _get_state_lock():
            current_paths = current_app.config["CMS_PATHS"]
            preview_mgr = current_app.config.get("PREVIEW_MANAGER")
            new_paths = registry.switch_active_slot(slot_key, current_paths=current_paths, preview_manager=preview_mgr)
            current_app.config["CMS_PATHS"] = new_paths
            current_app.config["MTV_OUTPUT_ROOT"] = str((new_paths.exports_dir / new_paths.site_key).resolve())
        msg = quote(f"Loaded site slot: {new_paths.site_key}")
        return redirect(f"{next_url}?msg={msg}")
    except ValueError as exc:
        msg = quote(str(exc))
        return redirect(f"{next_url}?msg={msg}&level=error")


@bp_sites.route("/sites/rename", methods=["POST"])
def sites_rename():
    registry = _get_registry()
    slot_key = request.form.get("slot_key", "").strip()
    slot_label = request.form.get("slot_label", "").strip()
    try:
        updated_slot = registry.rename_slot(slot_key, slot_label)
        msg = quote(f"Updated label for {updated_slot['slot_key']} to {updated_slot['slot_label']}")
        return redirect(f"/sites?msg={msg}")
    except ValueError as exc:
        msg = quote(str(exc))
        return redirect(f"/sites?msg={msg}&level=error")



def _render_theme_pack_card(paths) -> str:
    crud = EntityCRUDService(paths)
    cfg_map = crud.get_site_config_map()
    packs = paths.list_theme_packs()
    active_pack = sanitize_theme_pack(cfg_map.get("theme_pack", "default"))
    if active_pack not in packs:
        active_pack = "default"
    options = "".join(
        f'<option value="{html.escape(pack_name)}"{" selected" if pack_name == active_pack else ""}>'
        f"{html.escape(pack_name)} (resources/themes/{html.escape(pack_name)}/)</option>"
        for pack_name in packs
    )
    return (
        '<div class="card"><h2>Theme Bundle (Skeletons + Stylesheets)</h2>'
        '<p style="color:var(--muted);font-size:12px;margin:0 0 12px;">'
        'Each theme bundle lives under <code>resources/themes/&lt;name&gt;/</code> with its own '
        '<code>styles/</code> and <code>templates/</code> folders. Drop a new folder there later to add a theme.</p>'
        '<form method="post" action="/build-config/theme-pack" style="display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end;">'
        + csrf_input()
        + '<div style="flex:1 1 260px;min-width:0;">'
        + '<label for="theme_pack_select">Active Theme Bundle</label>'
        + f'<select id="theme_pack_select" name="theme_pack" style="margin-bottom:0;">{options}</select>'
        + "</div>"
        + '<button class="btn btn-red" type="submit">Apply Theme Bundle</button>'
        + "</form></div>"
    )

@bp_sites.route("/build-config/theme-pack", methods=["POST"])
def build_config_theme_pack():
    requested = sanitize_theme_pack(request.form.get("theme_pack", "default"))
    with _get_state_lock():
        paths = current_app.config["CMS_PATHS"]
        if requested not in paths.list_theme_packs():
            msg = quote(f"Theme bundle not found: {requested}")
            return redirect(f"/build-config?msg={msg}&level=error")
        EntityCRUDService(paths).set_site_config("theme_pack", requested, group="theme")
    msg = quote(f"Active theme bundle set to: {requested}")
    return redirect(f"/build-config?msg={msg}")


@bp_sites.route("/build-config/taxonomies", methods=["POST"])
def build_config_taxonomies():
    enabled_set = set(request.form.getlist("enabled_taxonomies"))
    with _get_state_lock():
        paths = current_app.config["CMS_PATHS"]
        crud = EntityCRUDService(paths)
        for arch in crud.list_records("ArchetypeRegistry"):
            arch_id = str(arch.get("arch_id") or "")
            should_enable = arch_id in enabled_set
            if bool(arch.get("arch_enabled", True)) != should_enable:
                crud.update_record("ArchetypeRegistry", arch["record_uuid"], {"arch_enabled": should_enable})
    msg = quote(f"Updated taxonomy build gates ({len(enabled_set)} enabled).")
    return redirect(f"/build-config?msg={msg}")


def _render_slot_preview_cards(current_paths, external_build_root: str) -> str:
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


@bp_sites.route("/build-config", methods=["GET", "POST"])
def build_config():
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
                current_app.config["MTV_OUTPUT_ROOT"] = str((new_paths.exports_dir / new_paths.site_key).resolve())
            msg = quote(f"Build mode set to {new_paths.build_mode.upper()} (active slot: {new_paths.site_key})")
            return redirect(f"/build-config?msg={msg}")
        except ValueError as exc:
            msg = quote(str(exc))
            return redirect(f"/build-config?msg={msg}&level=error")

    registry_config = registry.get_config()
    build_mode = registry_config.get("build_mode", "internal")
    external_build_root = registry_config.get("external_build_root", "")
    internal_checked = " checked" if build_mode == "internal" else ""
    external_checked = " checked" if build_mode == "external" else ""

    body = (
        '<div class="card"><h2>Build Target Mode (Internal vs External)</h2>'
        '<form method="post" action="/build-config">'
        + csrf_input()
        + '<div style="display:flex;flex-wrap:wrap;gap:16px;margin-bottom:16px;">'
        + '<label style="display:inline-flex;align-items:center;gap:8px;cursor:pointer;color:var(--fg);font-size:13px;">'
        + f'<input type="radio" name="build_mode" value="internal"{internal_checked} style="width:auto;margin:0;"> '
        + "Internal (storage/internal1..5)</label>"
        + '<label style="display:inline-flex;align-items:center;gap:8px;cursor:pointer;color:var(--fg);font-size:13px;">'
        + f'<input type="radio" name="build_mode" value="external"{external_checked} style="width:auto;margin:0;"> '
        + "External (EXTERNAL_BUILD_ROOT/external1..5)</label>"
        + "</div>"
        + '<label for="external_build_root">External Build Root Directory (Required for External mode)</label>'
        + f'<input id="external_build_root" type="text" name="external_build_root" value="{html.escape(external_build_root)}" placeholder="/path/to/external_sites_root">'
        + '<button class="btn btn-red" type="submit">Save Build Configuration</button>'
        + "</form></div>"
        + _render_theme_pack_card(current_paths)
        + _render_taxonomy_gates_card(current_paths)
        + _render_slot_preview_cards(current_paths, external_build_root)
    )
    return render_admin_shell(
        "Build Configuration",
        body,
        get_dashboard_summary(current_paths),
        breadcrumb="IntegrityCMS / Build / Configuration",
        flash_msg=request.args.get("msg", "") or getattr(registry, "recovery_notice", ""),
        flash_level=request.args.get("level", "error" if getattr(registry, "recovery_notice", "") and not request.args.get("msg") else "info"),
    )

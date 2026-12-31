# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Reusable Widget Settings & Page Slot Assignments
(/widgets, /widgets/<widget_key>, /widgets/<widget_key>/save, /widgets/slots/save).
"""

from __future__ import annotations

import html
import json
from typing import Any, Dict, List, Tuple

from flask import Blueprint, abort, current_app, request

from src.domain.dom_widgets import (
    PAGE_WIDGET_SLOTS,
    REUSABLE_WIDGET_REGISTRY,
    WIDGET_SETTINGS_GROUP,
    WIDGET_SLOTS_GROUP,
    normalize_widget_params,
    parse_widget_settings,
    parse_widget_slots,
    slot_enabled_key,
    slot_widget_key,
    widget_config_key,
    widgets_for_page_slot,
)
from src.web.web_admin_shell_renderer import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import get_dashboard_summary
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.ui_components import redirect_with_flash
from src.infra.inf_schema_fields import FIELDS

bp_widgets = Blueprint("bp_widgets", __name__)


def _render_select(name: str, options: List[Tuple[str, str]], selected_value: str) -> str:
    """Render select."""
    opts_html = "".join(
        f'<option value="{html.escape(val, quote=True)}"{" selected" if val == selected_value else ""}>'
        f"{html.escape(lbl)}</option>"
        for val, lbl in options
    )
    return f'<select name="{html.escape(name, quote=True)}">{opts_html}</select>'


def _render_widget_field(param_spec: Dict[str, Any], current_values: Dict[str, str]) -> str:
    """Render widget field."""
    name = str(param_spec["name"])
    label = html.escape(str(param_spec["label"]))
    ptype = str(param_spec.get("type", "text"))
    val = current_values.get(name, str(param_spec.get("default", "")))
    if ptype == "checkbox":
        checked = " checked" if val.strip().lower() in ("1", "true", "yes", "on") else ""
        return (
            '<div class="icms-mb-12"><label>'
            f'<input type="checkbox" name="{html.escape(name, quote=True)}" value="true"{checked}> {label}'
            "</label></div>"
        )
    if ptype == "textarea":
        control = f'<textarea name="{html.escape(name, quote=True)}" rows="4">{html.escape(val)}</textarea>'
    elif ptype == "select":
        control = _render_select(name, list(param_spec.get("options", [])), val)
    else:
        control = f'<input type="text" name="{html.escape(name, quote=True)}" value="{html.escape(val, quote=True)}">'
    return f'<div class="icms-mb-12"><label>{label}</label>{control}</div>'


def _slots_using_widget(slots_cfg: Dict[str, Dict[str, Any]], widget_key: str) -> List[str]:
    """Perform slots using widget."""
    assigned: List[str] = []
    for slot_key, slot_state in slots_cfg.items():
        if slot_state["widget_key"] == widget_key:
            slot_label = PAGE_WIDGET_SLOTS[slot_key]["label"]
            status_tag = "Active" if slot_state["enabled"] else "Paused"
            assigned.append(f"{slot_label} ({status_tag})")
    return assigned


@bp_widgets.route("/widgets")
def widgets_index() -> Any:
    """Handle GET /widgets (widgets index)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    site_config = crud.get_site_config_map()
    slots_cfg = parse_widget_slots(site_config)

    widget_rows: List[str] = []
    for widget_key, spec in REUSABLE_WIDGET_REGISTRY.items():
        used_in = _slots_using_widget(slots_cfg, widget_key)
        used_text = ", ".join(used_in) if used_in else "Not assigned"
        widget_rows.append(
            "<tr>"
            '<td><div class="row-actions"><a class="btn btn-red" '
            f'href="/widgets/{html.escape(widget_key, quote=True)}">Configure Settings</a></div></td>'
            f"<td><strong>{html.escape(spec['label'])}</strong><br><span class=\"muted\">"
            f"{html.escape(spec[FIELDS.DESCRIPTION])}</span></td>"
            f"<td><code>{html.escape(widget_key)}</code></td>"
            f"<td>{html.escape(used_text)}</td>"
            "</tr>"
        )
    library_table = render_scroll_table(
        ["Actions", "Widget", "Key", "Assigned Page Slots"],
        "".join(widget_rows),
    )

    slot_cards: List[str] = []
    for slot_key, slot_meta in PAGE_WIDGET_SLOTS.items():
        slot_state = slots_cfg[slot_key]
        choices: List[Tuple[str, str]] = [("none", "Disabled / None")] + [
            (widget_key, widget_spec["label"]) for widget_key, widget_spec in widgets_for_page_slot(slot_key)
        ]
        checked = " checked" if slot_state["enabled"] else ""
        select_html = _render_select(f"slot_{slot_key}_widget", choices, slot_state["widget_key"])
        config_link = (
            f' <a class="btn" href="/widgets/{html.escape(slot_state["widget_key"], quote=True)}">'
            'Edit Assigned Widget</a>'
            if slot_state["widget_key"] in REUSABLE_WIDGET_REGISTRY
            else ""
        )
        slot_cards.append(
            '<div class="card">'
            f"<h3>{html.escape(slot_meta['label'])}</h3>"
            f'<p class="muted icms-mb-12">{html.escape(slot_meta[FIELDS.DESCRIPTION])}</p>'
            '<div class="icms-mb-12"><label>'
            f'<input type="checkbox" name="slot_{html.escape(slot_key, quote=True)}_enabled" value="true"{checked}>'
            ' Enable this slot on built pages'
            "</label></div>"
            f'<div class="icms-mb-12"><label>Assigned Reusable Widget</label>{select_html}</div>'
            f'<div class="row-actions">{config_link}</div>'
            "</div>"
        )

    body = (
        '<div class="card"><h2>Reusable Widget Library</h2>'
        '<p class="muted icms-mb-12">Configure each widget once in its dedicated settings page, then '
        'assign it to any compatible page slot below. '
        'For homepage 8x3 and 4x4 slots, use the <a href="/home-editor">Home Page Editor</a>; '
        'for site-wide social links, use <a href="/social">Social Links</a>.</p>'
        f"{library_table}</div>"
        '<div class="card"><h2>Page Widget Slot Assignments</h2>'
        '<form method="post" action="/widgets/slots/save">'
        f"{csrf_input()}"
        f'<div class="card-grid">{"".join(slot_cards)}</div>'
        '<div class="row-actions icms-mt-12">'
        '<button class="btn btn-red" type="submit" name="submit_action" value="save">Save Slot Assignments</button>'
        '<button class="btn" type="submit" name="submit_action" value="save_and_build">Save &amp; Run Static '
        'Build</button>'
        "</div></form></div>"
    )
    return render_admin_shell(
        "Widgets",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Widgets",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_widgets.route("/widgets/<widget_key>")
def widget_settings_edit(widget_key: str) -> Any:
    """Handle GET /widgets/<widget_key> (widget settings edit)."""
    spec = REUSABLE_WIDGET_REGISTRY.get(widget_key)
    if not spec:
        abort(404)
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    site_config = crud.get_site_config_map()
    current_values = parse_widget_settings(site_config, widget_key)
    slots_cfg = parse_widget_slots(site_config)
    used_in = _slots_using_widget(slots_cfg, widget_key)
    usage_note = ", ".join(used_in) if used_in else "Not currently assigned to a slot (assign on the Widgets page)."

    fields_html = "".join(_render_widget_field(param, current_values) for param in spec.get("params", []))
    body = (
        f'<div class="card"><h2>{html.escape(spec["label"])} Settings</h2>'
        f'<p class="muted icms-mb-12">{html.escape(spec[FIELDS.DESCRIPTION])}</p>'
        f'<p class="muted icms-mb-12"><strong>Active Slot Usage:</strong> {html.escape(usage_note)}</p>'
        f'<form method="post" action="/widgets/{html.escape(widget_key, quote=True)}/save">'
        f"{csrf_input()}"
        f"{fields_html}"
        '<div class="row-actions icms-mt-12">'
        '<button class="btn btn-red" type="submit" name="submit_action" value="save">Save Widget Settings</button>'
        '<button class="btn" type="submit" name="submit_action" value="save_and_build">Save &amp; Run Static '
        'Build</button>'
        '<a class="btn" href="/widgets">Back to Widgets</a>'
        "</div></form></div>"
    )
    return render_admin_shell(
        f"Widget: {spec['label']}",
        body,
        get_dashboard_summary(paths),
        breadcrumb=f"Dashboard / Widgets / {spec['label']}",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_widgets.route("/widgets/<widget_key>/save", methods=["POST"])
def widget_settings_save(widget_key: str) -> Any:
    """Handle POST /widgets/<widget_key>/save (widget settings save)."""
    if widget_key not in REUSABLE_WIDGET_REGISTRY:
        abort(404)
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    normalized = normalize_widget_params(widget_key, dict(request.form))
    crud.set_site_config(widget_config_key(widget_key), json.dumps(normalized), group=WIDGET_SETTINGS_GROUP)

    if request.form.get("submit_action") == "save_and_build":
        build_res = StaticSiteBuilder(paths).build(clean=False)
        if not build_res.get("ok"):
            return redirect_with_flash(
                f"/widgets/{widget_key}",
                "Widget settings saved, but static build failed.",
                "err"
            )
        return redirect_with_flash(
            f"/widgets/{widget_key}",
            f"Widget settings saved and static build succeeded ({build_res.get('pages_emitted', 0)} pages).",
        )
    return redirect_with_flash(f"/widgets/{widget_key}", "Widget settings saved.")


@bp_widgets.route("/widgets/slots/save", methods=["POST"])
def widget_slots_save() -> Any:
    """Handle POST /widgets/slots/save (widget slots save)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    for slot_key in PAGE_WIDGET_SLOTS:
        enabled_val = "true" if request.form.get(f"slot_{slot_key}_enabled") == "true" else "false"
        raw_widget = request.form.get(f"slot_{slot_key}_widget", "none").strip()
        if raw_widget != "none":
            spec = REUSABLE_WIDGET_REGISTRY.get(raw_widget)
            if not spec or slot_key not in spec.get("compatible_slots", ()):
                return redirect_with_flash("/widgets", f"Invalid widget selection for slot {slot_key}.", "err")
        crud.set_site_config(slot_enabled_key(slot_key), enabled_val, group=WIDGET_SLOTS_GROUP)
        crud.set_site_config(slot_widget_key(slot_key), raw_widget, group=WIDGET_SLOTS_GROUP)

    if request.form.get("submit_action") == "save_and_build":
        build_res = StaticSiteBuilder(paths).build(clean=False)
        if not build_res.get("ok"):
            return redirect_with_flash("/widgets", "Slot assignments saved, but static build failed.", "err")
        return redirect_with_flash(
            "/widgets",
            f"Slot assignments saved and static build succeeded ({build_res.get('pages_emitted', 0)} pages).",
        )
    return redirect_with_flash("/widgets", "Page widget slot assignments saved.")

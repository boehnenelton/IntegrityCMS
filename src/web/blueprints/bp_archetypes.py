# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: MTV Blueprints & Archetype Registry (/blueprints, /blueprints/<id>/toggle, /blueprints/custom/new).
Integrates Lib_PY/IntegrityCMS (bejson_cms_list_archetypes) & Lib_PY/Taxonomies.
"""

from __future__ import annotations

from typing import Any

import html
from flask import Blueprint, current_app, request

from src.web.web_admin_shell_renderer import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import get_dashboard_summary, list_mtv_archetypes
from src.web.ui_components import redirect_with_flash, render_system_subnav
from src.infra.inf_schema_fields import FIELDS

bp_archetypes = Blueprint("bp_archetypes", __name__)


@bp_archetypes.route("/blueprints")
def blueprints_index() -> Any:
    """Handle GET /blueprints (blueprints index)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    installed = crud.list_records("ArchetypeRegistry")
    catalog = list_mtv_archetypes()

    rows_html = "".join(
        "<tr><td><div class='row-actions'><form method='post' "
        f"action='/blueprints/{html.escape(archetype.get(FIELDS.ARCH_ID) or '')}/toggle' class='icms-inline-form'>"
        f"{csrf_input()}"
        f"<button class='btn' type='submit'>Toggle</button></form></div></td>"
        f"<td>{html.escape(archetype.get(FIELDS.ARCH_ID) or '')}</td>"
        f"<td>{html.escape(archetype.get(FIELDS.ARCH_NAME) or '')}</td>"
        f"<td>{'ENABLED' if archetype.get(FIELDS.ARCH_ENABLED) else 'DISABLED'}</td></tr>"
        for archetype in installed
    )
    body = (
        render_system_subnav("blueprints")
        + '<div class="card"><h2>Installed Archetypes</h2>'
        + render_scroll_table(
            ["Actions", "ID", "Name", "Status"], rows_html, empty_message="No archetypes registered."
        )
        + "</div>"
        f'<div class="card"><h3>Lib_PY/IntegrityCMS Archetype Catalog ({len(catalog)})</h3></div>'
    )
    return render_admin_shell(
        "Blueprints (MTV)",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Site Settings / Blueprints",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info")
    )


@bp_archetypes.route("/blueprints/<arch_id>/toggle", methods=["POST"])
def blueprints_toggle(arch_id: str) -> Any:
    """Handle POST /blueprints/<arch_id>/toggle (blueprints toggle)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    for row in crud.list_records("ArchetypeRegistry"):
        if row.get(FIELDS.ARCH_ID) == arch_id:
            crud.update_record(
                "ArchetypeRegistry",
                row[FIELDS.RECORD_UUID],
                {"arch_enabled": not bool(row.get(FIELDS.ARCH_ENABLED))}
            )
            break
    return redirect_with_flash("/blueprints", "Blueprint configuration updated.")


@bp_archetypes.route("/blueprints/custom/new", methods=["GET", "POST"])
def blueprints_custom_new() -> Any:
    """Handle GET/POST /blueprints/custom/new (blueprints custom new)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    if request.method == "POST":
        crud.create_record(
            "ArchetypeRegistry",
            {
                "arch_id": request.form.get(FIELDS.ARCH_ID, "").strip(),
                "arch_name": request.form.get(FIELDS.ARCH_NAME, "").strip(),
                "arch_enabled": True,
                "arch_route_prefix": request.form.get(FIELDS.ARCH_ROUTE_PREFIX, "/custom").strip(),
                "arch_manifest_path": "",
            },
        )
        return redirect_with_flash("/blueprints", "Blueprint configuration updated.")
    body = (
        render_system_subnav("custom_blueprint")
        + '<div class="card"><h2>Register Custom Archetype</h2><form method="post">' + csrf_input() + ''
        '<label>Archetype ID</label><input type="text" name="arch_id" required>'
        '<label>Display Name</label><input type="text" name="arch_name" required>'
        '<label>Route Prefix</label><input type="text" name="arch_route_prefix" value="/custom">'
        '<button class="btn btn-red" type="submit">Register</button></form></div>'
    )
    return render_admin_shell(
        "Custom Blueprint",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Site Settings / Blueprints / New",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info")
    )

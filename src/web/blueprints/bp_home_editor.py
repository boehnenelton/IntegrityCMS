# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Schema-Driven Home Page Editor (/home-editor, /home-editor/save).
Configures the 8x3 top widget zone (default: News / Latest Bulletin Post Feed),
2-column 4x4 widget row (default: Customizable CTA Cards), and Featured Posts feed.
"""

from __future__ import annotations

import html
import json
from typing import Any, Dict, List, Optional, Tuple

from flask import Blueprint, current_app, request

from src.domain.dom_home_widgets import (
    HOME_CUSTOM_SECTION_MODES,
    HOME_LAYOUT_GROUP,
    HOME_WIDGET_REGISTRY,
    MAX_HOME_CUSTOM_HTML_LEN,
    parse_home_layout_config,
    widgets_for_slot_size,
)
from src.domain.dom_security import safe_int, sanitize_slug
from src.web.web_admin_shell_renderer import csrf_input, render_admin_shell
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import get_dashboard_summary
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.ui_components import redirect_with_flash
from src.infra.inf_schema_fields import FIELDS

bp_home_editor = Blueprint("bp_home_editor", __name__)


def _editorial_categories(crud_service: EntityCRUDService) -> List[Dict[str, Any]]:
    """Perform editorial categories."""
    return [
        cat_item
        for cat_item in crud_service.list_records("Category")
        if (cat_item.get(FIELDS.CAT_ARCHETYPE_ID) or "editorial").strip().lower() == "editorial"
    ]

def _editorial_pages(crud_service: EntityCRUDService) -> List[Dict[str, Any]]:
    """Perform editorial pages."""
    pages = list(crud_service.list_records("PageRecord"))
    pages.sort(
        key=lambda page_item: (
            page_item.get(FIELDS.PAGE_TITLE) or page_item.get(FIELDS.PAGE_SLUG) or ""
        ).lower()
    )
    return pages


def _project_records(crud_service: EntityCRUDService) -> List[Dict[str, Any]]:
    """Perform project records."""
    projects = list(crud_service.list_records("ProjectShowcase"))
    projects.sort(key=lambda proj_item: (proj_item.get(FIELDS.PROJECT_TITLE)
        or proj_item.get(FIELDS.PROJECT_SLUG) or "").lower())
    return projects


def _project_select_options(projects: Optional[List[Dict[str, Any]]]) -> List[Tuple[str, str]]:
    """Perform project select options."""
    proj_opts: List[Tuple[str, str]] = [("", "-- All / None --")]
    for proj in projects or []:
        proj_slug = sanitize_slug(proj.get(FIELDS.PROJECT_SLUG), fallback=sanitize_slug(proj[FIELDS.RECORD_UUID]))
        proj_title = proj.get(FIELDS.PROJECT_TITLE) or proj_slug
        proj_status = (proj.get(FIELDS.PROJECT_STATUS) or "published").strip().lower()
        suffix = "" if proj_status in ("", "published") else f" ({proj_status})"
        proj_opts.append((proj_slug, f"{proj_title} ({proj_slug}){suffix}"))
    return proj_opts


def _render_custom_section_card(
    layout_cfg: Dict[str, Any],
    editorial_pages: List[Dict[str, Any]],
) -> str:
    """Render custom section card."""
    mode_select = _render_select_html(
        "home_custom_section_mode",
        [
            ("disabled", "Disabled"),
            ("custom_html", "Custom HTML Only"),
            ("article", "Homepage Article Only"),
            ("both", "Custom HTML + Homepage Article"),
        ],
        layout_cfg["custom_section_mode"],
    )
    page_opts: List[Tuple[str, str]] = [("", "-- Select Published Article --")]
    for page_item in editorial_pages:
        status_val = (page_item.get(FIELDS.PAGE_STATUS) or "published").strip().lower()
        title_val = page_item.get(FIELDS.PAGE_TITLE) or page_item.get(FIELDS.PAGE_SLUG) or page_item[FIELDS.RECORD_UUID]
        suffix = "" if status_val == "published" else f" ({status_val} - hidden on public site)"
        page_opts.append((page_item[FIELDS.RECORD_UUID], f"{title_val}{suffix}"))
    article_select = _render_select_html("home_article_page_uuid", page_opts, layout_cfg["article_page_uuid"])
    return (
        '<div class="card"><h2>Zone 1B: Custom Homepage HTML &amp; Homepage Article</h2>'
        '<p class="muted icms-mb-12">Display sanitized custom HTML and/or a published editorial article directly '
        'on the main page. '
        "Executable scripts, inline event handlers, and template tokens are automatically stripped on build.</p>"
        '<div class="row">'
        f'<div class="icms-col--sm"><label>Display Mode</label>{mode_select}</div>'
        f'<div class="icms-col"><label>Optional Section Heading</label>'
        '<input type="text" name="home_custom_section_heading" '
        f'value="{html.escape(layout_cfg["custom_section_heading"], quote=True)}"></div>'
        f'<div class="icms-col"><label>Homepage Article (Published Only)</label>{article_select}</div>'
        "</div>"
        '<div class="icms-mt-12"><label>Custom Homepage HTML</label>'
        f'<textarea name="home_custom_html" rows="8">{html.escape(layout_cfg["custom_html"])}</textarea></div>'
        "</div>"
    )



def _render_select_html(name: str, options: List[Tuple[str, str]], selected_value: str) -> str:
    """Render select html."""
    option_parts: List[str] = []
    for opt_value, opt_label in options:
        selected_attr = " selected" if opt_value == selected_value else ""
        option_parts.append(
            f'<option value="{html.escape(opt_value, quote=True)}"{selected_attr}>{html.escape(opt_label)}</option>'
        )
    return f'<select name="{html.escape(name, quote=True)}">{"".join(option_parts)}</select>'


def _render_param_control(
    field_name: str,
    field_type: str,
    param_spec: Dict[str, Any],
    current_val: str,
    editorial_cats: List[Dict[str, Any]],
    projects: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Render param control."""
    if field_type == "textarea":
        return f'<textarea name="{html.escape(field_name, quote=True)}" rows="3">{html.escape(current_val)}</textarea>'
    if field_type == "select":
        return _render_select_html(field_name, list(param_spec.get("options", [])), current_val)
    if field_type == "editorial_category":
        cat_opts = [("", "All Editorial Pages")] + [
            (cat[FIELDS.RECORD_UUID], cat.get(FIELDS.CAT_NAME) or cat.get(FIELDS.CAT_SLUG) or "")
            for cat in editorial_cats
        ]
        return _render_select_html(field_name, cat_opts, current_val)
    if field_type == "project_select":
        return _render_select_html(field_name, _project_select_options(projects), current_val)
    if field_type == "number":
        return (
            f'<input type="number" name="{html.escape(field_name, quote=True)}" '
            f'value="{html.escape(current_val, quote=True)}">'
        )
    return (
        f'<input type="text" name="{html.escape(field_name, quote=True)}" '
        f'value="{html.escape(current_val, quote=True)}">'
    )


def _render_param_field(
    prefix: str,
    param_spec: Dict[str, Any],
    current_values: Dict[str, str],
    editorial_cats: List[Dict[str, Any]],
    projects: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Render param field."""
    field_name = f"{prefix}__{param_spec['name']}"
    field_label = html.escape(param_spec["label"])
    field_type = param_spec.get("type", "text")
    current_val = current_values.get(param_spec["name"], param_spec.get("default", ""))
    control = _render_param_control(field_name, field_type, param_spec, current_val, editorial_cats, projects)
    return f'<div class="icms-mb-12"><label>{field_label}</label>{control}</div>'


def _render_slot_editor_card(
    title: str,
    slot_size: str,
    prefix: str,
    selected_type: str,
    current_values: Dict[str, str],
    editorial_cats: List[Dict[str, Any]],
    extra_header_html: str = "",
    projects: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Render slot editor card."""
    widget_choices = [(key, spec["label"]) for key, spec in widgets_for_slot_size(slot_size)]
    type_select = _render_select_html(f"{prefix}_widget_type", widget_choices, selected_type)
    active_spec = HOME_WIDGET_REGISTRY.get(selected_type, {})
    desc_text = html.escape(active_spec.get(FIELDS.DESCRIPTION) or "")
    fields_html = "".join(
        _render_param_field(prefix, param_spec, current_values, editorial_cats, projects=projects)
        for param_spec in active_spec.get("params", [])
    )
    return (
        f'<div class="card"><h2>{html.escape(title)}</h2>'
        f"{extra_header_html}"
        f'<div class="icms-mb-12"><label>Widget Type ({html.escape(slot_size)})</label>{type_select}</div>'
        f'<p class="muted icms-mb-12">{desc_text}</p>'
        f"{fields_html}</div>"
    )


def _extract_slot_params(prefix: str, widget_type: str) -> Dict[str, str]:
    """Extract slot params."""
    spec = HOME_WIDGET_REGISTRY.get(widget_type, {})
    extracted: Dict[str, str] = {}
    for param_spec in spec.get("params", []):
        param_name = param_spec["name"]
        form_key = f"{prefix}__{param_name}"
        if form_key in request.form:
            extracted[param_name] = request.form.get(form_key, "").strip()
        else:
            extracted[param_name] = str(param_spec.get("default", ""))
    return extracted


def _render_featured_feed_card(
    layout_cfg: Dict[str, Any], editorial_cats: List[Dict[str, Any]]
) -> str:
    """Render the Zone 3 Featured Posts Feed configuration card."""
    mode_select = _render_select_html(
        "home_featured_mode",
        [("latest_published", "Latest Published Pages"), ("category_filtered", "Filter by Editorial Category")],
        layout_cfg["featured_mode"],
    )
    cat_opts = [("", "All Editorial Categories")] + [
        (cat[FIELDS.RECORD_UUID], cat.get(FIELDS.CAT_NAME) or cat.get(FIELDS.CAT_SLUG) or "") for cat in editorial_cats
    ]
    cat_select = _render_select_html("home_featured_category_uuid", cat_opts, layout_cfg["featured_category_uuid"])
    dedup_checked = " checked" if layout_cfg["exclude_top_ids"] else ""
    heading_val = html.escape(layout_cfg["featured_heading"], quote=True)
    return (
        '<div class="card"><h2>Zone 3: Featured Posts Feed</h2>'
        '<div class="row">'
        f'<div class="icms-col"><label>Feed Heading</label>'
        f'<input type="text" name="home_featured_heading" value="{heading_val}"></div>'
        f'<div class="icms-col--sm"><label>Feed Mode</label>{mode_select}</div>'
        f'<div class="icms-col--sm"><label>Category Filter</label>{cat_select}</div>'
        f'<div class="icms-col--xs"><label>Max Cards</label>'
        f'<input type="number" name="home_featured_limit" value="{layout_cfg["featured_limit"]}"></div>'
        "</div>"
        '<div class="icms-mt-12"><label>'
        f'<input type="checkbox" name="home_exclude_top_ids" value="true"{dedup_checked}> '
        "Deduplicate 8x3 lead post from Featured Feed"
        "</label></div></div>"
    )


@bp_home_editor.route("/home-editor")
def home_editor_index() -> Any:
    """Handle GET /home-editor (home editor index)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)
    layout_cfg = parse_home_layout_config(crud.get_site_config_map())
    editorial_cats = _editorial_categories(crud)
    editorial_pages = _editorial_pages(crud)
    project_records = _project_records(crud)

    top_checked = " checked" if layout_cfg["top_enabled"] else ""
    top_toggle = (
        '<div class="icms-mb-12"><label>'
        f'<input type="checkbox" name="home_top_enabled" value="true"{top_checked}> Enable Top 8x3 Widget Zone'
        "</label></div>"
    )
    top_card = _render_slot_editor_card(
        "Zone 1: Top 8x3 Widget Space",
        "8x3",
        "home_top",
        layout_cfg["top_type"],
        layout_cfg["top_config"],
        editorial_cats,
        extra_header_html=top_toggle,
        projects=project_records,
    )
    left_card = _render_slot_editor_card(
        "Zone 2A: Left 4x4 Widget Space",
        "4x4",
        "home_mid_left",
        layout_cfg["mid_left_type"],
        layout_cfg["mid_left_config"],
        editorial_cats,
        projects=project_records,
    )
    right_card = _render_slot_editor_card(
        "Zone 2B: Right 4x4 Widget Space",
        "4x4",
        "home_mid_right",
        layout_cfg["mid_right_type"],
        layout_cfg["mid_right_config"],
        editorial_cats,
        projects=project_records,
    )

    featured_card = _render_featured_feed_card(layout_cfg, editorial_cats)

    custom_section_card = _render_custom_section_card(layout_cfg, editorial_pages)

    widgets_notice = (
        '<div class="card"><p class="muted">Looking for reusable post &amp; page widgets (such as the wide '
        'thin social bar below posts)? '
        'Configure them once and assign slots in <a href="/widgets">Widgets</a>.</p></div>'
    )
    body = (
        widgets_notice
        + '<form method="post" action="/home-editor/save">'
        + csrf_input()
        + top_card
        + custom_section_card
        + f'<div class="card-grid">{left_card}{right_card}</div>'
        + featured_card
        + '<div class="row-actions icms-mt-12">'
        '<button class="btn" type="submit" name="submit_action" value="save">Save Home Layout</button>'
        '<button class="btn btn-red" type="submit" name="submit_action" value="save_and_build">Save &amp; Run Static '
        'Build</button>'
        "</div></form>"
    )
    return render_admin_shell(
        "Home Page Editor",
        body,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Home Page Editor",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_home_editor.route("/home-editor/save", methods=["POST"])
def home_editor_save() -> Any:
    """Handle POST /home-editor/save (home editor save)."""
    paths = current_app.config["CMS_PATHS"]
    crud = EntityCRUDService(paths)

    top_enabled = "true" if request.form.get("home_top_enabled") == "true" else "false"
    top_type = request.form.get("home_top_widget_type", "news_latest_bulletin_feed").strip()
    if top_type not in HOME_WIDGET_REGISTRY or "8x3" not in HOME_WIDGET_REGISTRY[top_type]["compatible_slots"]:
        top_type = "news_latest_bulletin_feed"

    left_type = request.form.get("home_mid_left_widget_type", "cta_card").strip()
    if left_type not in HOME_WIDGET_REGISTRY or "4x4" not in HOME_WIDGET_REGISTRY[left_type]["compatible_slots"]:
        left_type = "cta_card"

    right_type = request.form.get("home_mid_right_widget_type", "cta_card").strip()
    if right_type not in HOME_WIDGET_REGISTRY or "4x4" not in HOME_WIDGET_REGISTRY[right_type]["compatible_slots"]:
        right_type = "cta_card"

    custom_mode = request.form.get("home_custom_section_mode", "disabled").strip().lower()
    if custom_mode not in HOME_CUSTOM_SECTION_MODES:
        custom_mode = "disabled"
    article_page_uuid = request.form.get("home_article_page_uuid", "").strip()
    if article_page_uuid and not crud.get_record("PageRecord", article_page_uuid):
        return redirect_with_flash("/home-editor", "Selected homepage article does not exist.", "err")
    custom_html_val = request.form.get("home_custom_html", "")[:MAX_HOME_CUSTOM_HTML_LEN]
    custom_heading_val = request.form.get("home_custom_section_heading", "").strip()

    updates: Dict[str, str] = {
        "home_top_enabled": top_enabled,
        "home_top_widget_type": top_type,
        "home_top_widget_config": json.dumps(_extract_slot_params("home_top", top_type)),
        "home_mid_left_widget_type": left_type,
        "home_mid_left_widget_config": json.dumps(_extract_slot_params("home_mid_left", left_type)),
        "home_mid_right_widget_type": right_type,
        "home_mid_right_widget_config": json.dumps(_extract_slot_params("home_mid_right", right_type)),
        "home_featured_heading": request.form.get(
            "home_featured_heading",
            "Featured Posts"
        ).strip() or "Featured Posts",
        "home_featured_mode": (
            request.form.get("home_featured_mode", "latest_published")
            if request.form.get("home_featured_mode") in ("latest_published", "category_filtered")
            else "latest_published"
        ),
        "home_featured_category_uuid": request.form.get("home_featured_category_uuid", "").strip(),
        "home_featured_limit": str(max(1, min(48, safe_int(request.form.get("home_featured_limit"), 12)))),
        "home_exclude_top_ids": "true" if request.form.get("home_exclude_top_ids") == "true" else "false",
        "home_custom_section_mode": custom_mode,
        "home_custom_section_heading": custom_heading_val,
        "home_custom_html": custom_html_val,
        "home_article_page_uuid": article_page_uuid,
    }
    crud.set_site_configs(updates, group=HOME_LAYOUT_GROUP)

    if request.form.get("submit_action") == "save_and_build":
        build_res = StaticSiteBuilder(paths).build(clean=True, prune_unused_assets=True)
        status_note = (
            "Saved home layout and rebuilt static site."
            if build_res.get("ok") else "Saved layout, but build reported lint issues."
        )
        level = "info" if build_res.get("ok") else "err"
        return redirect_with_flash("/home-editor", status_note, level)
    return redirect_with_flash("/home-editor", "Saved Home Page layout.")

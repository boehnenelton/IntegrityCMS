# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 5 Blueprint: Editorial Category Hierarchy Management.
Extracted from bp_editorial.py (TDM-02).
Routes:
- /editorial/categories (GET/POST)
- /editorial/categories/edit/<record_uuid> (GET/POST)
- /editorial/categories/toggle/<record_uuid> (POST)
- /editorial/categories/delete/<record_uuid> (POST)
"""

from __future__ import annotations

import html
import logging
from typing import Any, Dict, List, Optional, Set, Tuple

from flask import Blueprint, current_app, jsonify, request

from src.domain.dom_security import safe_int, sanitize_slug
from src.web.web_admin_shell_renderer import csrf_input, render_admin_shell, render_scroll_table
from src.services.svc_entity_crud import DEFAULT_EDITORIAL_CATEGORY_SLUG, EntityCRUDService
from src.services.svc_lifecycle import get_dashboard_summary
from src.web.ui_components import redirect_with_flash, render_section_subnav, render_inline_post_button
from src.infra.inf_schema_fields import FIELDS

LOGGER = logging.getLogger(__name__)
bp_editorial_categories = Blueprint("bp_editorial_categories", __name__)


def get_editorial_categories(crud_service: EntityCRUDService) -> List[Dict[str, Any]]:
    """Ensure default Uncategorized exists and return Category records owned by editorial (pages)."""
    crud_service.ensure_default_editorial_category()
    return [
        cat_item
        for cat_item in crud_service.list_records("Category")
        if (cat_item.get(FIELDS.CAT_ARCHETYPE_ID) or "editorial").strip().lower() == "editorial"
    ]


def is_default_uncategorized(category_item: Dict[str, Any]) -> bool:
    """Return True when category_item is the protected editorial Uncategorized category."""
    return (
        (category_item.get(FIELDS.CAT_SLUG) or "").strip().lower() == DEFAULT_EDITORIAL_CATEGORY_SLUG
        and (category_item.get(FIELDS.CAT_ARCHETYPE_ID) or "editorial").strip().lower() == "editorial"
    )


def ensure_unique_category_slug(
    category_records: List[Dict[str, Any]],
    desired_slug: str,
    exclude_uuid: Optional[str] = None,
) -> str:
    """Guarantee a unique category slug within the editorial taxonomy."""
    base_slug = sanitize_slug(desired_slug, fallback="category")
    taken = {
        (cat_item.get(FIELDS.CAT_SLUG) or "").strip().lower()
        for cat_item in category_records
        if cat_item.get(FIELDS.RECORD_UUID) != exclude_uuid
    }
    if base_slug not in taken:
        return base_slug
    suffix = 2
    while f"{base_slug}-{suffix}" in taken:
        suffix += 1
    return f"{base_slug}-{suffix}"


def build_category_tree_rows(category_records: List[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], int]]:
    """Return categories sorted by cat_order and parent hierarchy with nesting depth."""
    sorted_categories = sorted(
        category_records,
        key=lambda category_item: (
            safe_int(category_item.get(FIELDS.CAT_ORDER), 0),
            (category_item.get(FIELDS.CAT_NAME) or "").lower()
        ),
    )
    children_by_parent: Dict[Optional[str], List[Dict[str, Any]]] = {}
    known_uuids = {category_item[FIELDS.RECORD_UUID] for category_item in sorted_categories}
    for category_item in sorted_categories:
        parent_uuid = category_item.get(FIELDS.CAT_PARENT_UUID_FK)
        normalized_parent = parent_uuid if parent_uuid in known_uuids else None
        children_by_parent.setdefault(normalized_parent, []).append(category_item)

    ordered_rows: List[Tuple[Dict[str, Any], int]] = []
    visited_uuids: Set[str] = set()

    def _walk_branch(parent_key: Optional[str], current_depth: int) -> None:
        """Perform walk branch."""
        for branch_item in children_by_parent.get(parent_key, []):
            item_uuid = branch_item[FIELDS.RECORD_UUID]
            if item_uuid in visited_uuids:
                continue
            visited_uuids.add(item_uuid)
            ordered_rows.append((branch_item, current_depth))
            _walk_branch(item_uuid, current_depth + 1)

    _walk_branch(None, 0)
    for orphan_item in sorted_categories:
        if orphan_item[FIELDS.RECORD_UUID] not in visited_uuids:
            ordered_rows.append((orphan_item, 0))
    return ordered_rows


def category_would_cycle(
    category_records: List[Dict[str, Any]],
    target_uuid: str,
    proposed_parent_uuid: Optional[str],
) -> bool:
    """Detect whether setting proposed_parent_uuid on target_uuid introduces a parent cycle."""
    if not proposed_parent_uuid:
        return False
    if proposed_parent_uuid == target_uuid:
        return True
    parent_lookup = {
        category_item[FIELDS.RECORD_UUID]: category_item.get(FIELDS.CAT_PARENT_UUID_FK)
        for category_item in category_records
    }
    cursor_uuid: Optional[str] = proposed_parent_uuid
    seen_uuids: Set[str] = set()
    while cursor_uuid and cursor_uuid not in seen_uuids:
        if cursor_uuid == target_uuid:
            return True
        seen_uuids.add(cursor_uuid)
        cursor_uuid = parent_lookup.get(cursor_uuid)
    return False


def render_category_options(
    category_records: List[Dict[str, Any]],
    selected_uuid: Optional[str] = None,
    exclude_uuid: Optional[str] = None,
) -> str:
    """Render hierarchical <option> elements for category select dropdowns."""
    option_parts: List[str] = []
    for category_item, branch_depth in build_category_tree_rows(category_records):
        item_uuid = category_item[FIELDS.RECORD_UUID]
        if exclude_uuid and item_uuid == exclude_uuid:
            continue
        indent_prefix = "-- " * branch_depth
        selected_attr = " selected" if selected_uuid and item_uuid == selected_uuid else ""
        label_text = html.escape(f"{indent_prefix}{category_item.get(FIELDS.CAT_NAME) or ''}")
        option_parts.append(f'<option value="{html.escape(item_uuid)}"{selected_attr}>{label_text}</option>')
    return "".join(option_parts)


def _render_category_form(
    category_records: List[Dict[str, Any]],
    heading_text: str,
    submit_label: str,
    category_record: Optional[Dict[str, Any]] = None,
) -> str:
    """Render category form."""
    current_category = category_record or {}
    current_uuid = current_category.get(FIELDS.RECORD_UUID)
    parent_options = render_category_options(
        category_records,
        selected_uuid=current_category.get(FIELDS.CAT_PARENT_UUID_FK),
        exclude_uuid=current_uuid,
    )
    locked_archetype = html.escape((current_category.get(FIELDS.CAT_ARCHETYPE_ID) or "editorial").strip().lower())
    active_checked = " checked" if current_category.get(FIELDS.CAT_ACTIVE, True) else ""
    cancel_link = '<a class="btn" href="/editorial/categories">Cancel</a>' if current_uuid else ""
    return (
        f'<div class="card"><h2>{html.escape(heading_text)}</h2><form method="post">{csrf_input()}'
        '<div class="icms-row">'
        '<div class="icms-col"><label>Name</label><input type="text" '
        f'name="cat_name" value="{html.escape(current_category.get(FIELDS.CAT_NAME) or "")}" required></div>'
        '<div class="icms-col--sm"><label>Slug</label><input type="text" '
        f'name="cat_slug" value="{html.escape(current_category.get(FIELDS.CAT_SLUG) or "")}"></div>'
        "</div>"
        '<label>Description</label><input type="text" name="cat_description" '
        f'value="{html.escape(current_category.get(FIELDS.CAT_DESCRIPTION) or "")}">'
        '<div class="icms-row">'
        '<div class="icms-col"><label>Parent Category</label><select name="cat_parent_uuid_fk"><option value="">'
        f'None (Top Level)</option>{parent_options}</select></div>'
        f'<input type="hidden" name="cat_archetype_id" value="{locked_archetype}">'
        '<div class="icms-col--xs"><label>Order</label><input type="number" name="cat_order" '
        f'value="{safe_int(current_category.get(FIELDS.CAT_ORDER), 0)}"></div>'
        "</div>"
        '<input type="hidden" name="_cat_active_present" value="1">'
        '<label class="icms-row--md icms-row--center icms-mb-12"><input type="checkbox" name="cat_active" '
        f'value="1"{active_checked}> Active in Static Category Feeds</label>'
        '<p class="muted">Note: changing a category slug updates public blog/&lt;category&gt;/&lt;slug&gt;/ '
        'URLs on the next build.</p>'
        '<div class="icms-row--md">'
        f'<button class="btn btn-red" type="submit">{html.escape(submit_label)}</button>{cancel_link}</div></form>'
        '</div>'
    )


def _build_category_table_rows(
    all_categories: List[Dict[str, Any]], all_pages: List[Dict[str, Any]]
) -> str:
    """Build category table rows."""
    category_name_map = {
        category_entry[FIELDS.RECORD_UUID]: (category_entry.get(FIELDS.CAT_NAME) or "")
        for category_entry in all_categories
    }
    page_count_by_category: Dict[str, int] = {}
    for page_item in all_pages:
        linked_category = page_item.get(FIELDS.PAGE_CAT_UUID_FK)
        if linked_category:
            page_count_by_category[linked_category] = page_count_by_category.get(linked_category, 0) + 1

    table_rows: List[str] = []
    for category_item, branch_depth in build_category_tree_rows(all_categories):
        record_uuid = category_item[FIELDS.RECORD_UUID]
        indent_prefix = "&mdash; " * branch_depth
        parent_label = html.escape(category_name_map.get(category_item.get(FIELDS.CAT_PARENT_UUID_FK) or "", "-"))
        category_slug = html.escape(category_item.get(FIELDS.CAT_SLUG) or "")
        is_active = bool(category_item.get(FIELDS.CAT_ACTIVE, True))
        status_label = "ACTIVE" if is_active else "HIDDEN"
        toggle_label = "Hide" if is_active else "Activate"
        item_count = page_count_by_category.get(record_uuid, 0)
        is_default = is_default_uncategorized(category_item)
        default_chip = " <span class='chip'>DEFAULT</span>" if is_default else ""
        delete_form = "" if is_default else render_inline_post_button(
            f"/editorial/categories/delete/{record_uuid}",
            "Delete"
        )
        toggle_form = "" if is_default else render_inline_post_button(
            f"/editorial/categories/toggle/{record_uuid}",
            toggle_label
        )
        table_rows.append(
            f"<tr><td><div class='row-actions'>"
            f"<a class='btn' href='/editorial/categories/edit/{html.escape(record_uuid)}'>Edit</a>"
            f"{toggle_form}{delete_form}</div></td>"
            f"<td>{indent_prefix}<strong>{html.escape(category_item.get(FIELDS.CAT_NAME) or '')}</strong>"
            f"{default_chip}</td>"
            f"<td>/{category_slug}</td>"
            f"<td>{parent_label}</td>"
            f"<td>{html.escape(category_item.get(FIELDS.CAT_ARCHETYPE_ID) or 'editorial')}</td>"
            f"<td>{safe_int(category_item.get(FIELDS.CAT_ORDER), 0)}</td>"
            f"<td><span class='chip'>{status_label}</span></td>"
            f"<td>{item_count}</td></tr>"
        )
    return "".join(table_rows)


def _is_editorial_category(record: Optional[Dict[str, Any]]) -> bool:
    """Return True if a Category record belongs to the editorial archetype."""
    if not record:
        return False
    arch_id = str(record.get(FIELDS.CAT_ARCHETYPE_ID) or "editorial").strip().lower()
    return arch_id == "editorial"



def _render_editorial_cat_subnav() -> str:
    """Render the shared Editorial top sub-tab switcher with Categories active."""
    return render_section_subnav(
        [
            ("posts", "/editorial", "Posts & Pages"),
            ("new", "/editorial/new", "New Post"),
            ("categories", "/editorial/categories", "Categories"),
            ("import", "/editorial/import-html", "Batch HTML Import"),
        ],
        active_key="categories",
        aria_label="Editorial Sections",
    )


@bp_editorial_categories.route("/editorial/categories", methods=["GET", "POST"])
def editorial_categories() -> Any:
    """Handle GET/POST /editorial/categories (editorial categories)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    if request.method == "POST":
        category_name = request.form.get(FIELDS.CAT_NAME, "").strip()[:120]
        if not category_name:
            return redirect_with_flash("/editorial/categories", "Category name is required.", "err")
        parent_uuid_value = request.form.get(FIELDS.CAT_PARENT_UUID_FK, "").strip() or None
        raw_slug = request.form.get(FIELDS.CAT_SLUG, "").strip()[:120] or sanitize_slug(category_name)
        cat_active = (
            (request.form.get(FIELDS.CAT_ACTIVE) in ("1", "true", "on", "yes"))
            if "_cat_active_present" in request.form
            else (request.form.get(FIELDS.CAT_ACTIVE) in ("1", "true", "on", "yes") or "cat_active" not in request.form)
        )
        with crud_service.db.write_lock():
            if parent_uuid_value and not _is_editorial_category(crud_service.get_record("Category", parent_uuid_value)):
                return redirect_with_flash("/editorial/categories", "Selected parent category not found.", "err")
            unique_slug = ensure_unique_category_slug(crud_service.list_records("Category"), raw_slug)
            crud_service.create_record(
                "Category",
                {
                    "cat_slug": unique_slug,
                    "cat_name": category_name,
                    "cat_description": request.form.get(FIELDS.CAT_DESCRIPTION, "").strip()[:500],
                    "cat_parent_uuid_fk": parent_uuid_value,
                    "cat_archetype_id": "editorial",
                    "cat_order": safe_int(request.form.get(FIELDS.CAT_ORDER), 0),
                    "cat_active": cat_active,
                },
            )
        return redirect_with_flash("/editorial/categories", f"Created category: {category_name}")

    all_categories = get_editorial_categories(crud_service)
    all_pages = crud_service.list_records("PageRecord")
    rows_html = _build_category_table_rows(all_categories, all_pages)
    table_html = render_scroll_table(
        ["Actions", "Name", "Slug", "Parent", "Archetype", "Order", "Status", "Pages"],
        rows_html,
        empty_message="No categories yet.",
    )
    create_form_html = _render_category_form(all_categories, "Create Category", "Create Category")
    list_card_html = (
        '<div class="card"><div class="icms-row--md icms-mb-12">'
        '<a class="btn" href="/editorial">Back to Editorial</a></div>'
        f"<h2>Category Hierarchy &amp; Feeds</h2>{table_html}</div>"
    )
    return render_admin_shell(
        "Categories",
        _render_editorial_cat_subnav() + create_form_html + list_card_html,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Editorial / Categories",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_editorial_categories.route("/editorial/categories/edit/<record_uuid>", methods=["GET", "POST"])
def editorial_categories_edit(record_uuid: str) -> Any:
    """Handle GET/POST /editorial/categories/edit/<record_uuid> (editorial categories edit)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    if request.method == "POST":
        category_name = request.form.get(FIELDS.CAT_NAME, "").strip()[:120]
        if not category_name:
            return redirect_with_flash(
                f"/editorial/categories/edit/{record_uuid}",
                "Category name is required.",
                "err",
            )
        proposed_parent_uuid = request.form.get(FIELDS.CAT_PARENT_UUID_FK, "").strip() or None
        with crud_service.db.write_lock():
            locked_categories = crud_service.list_records("Category")
            locked_existing = crud_service.get_record("Category", record_uuid)
            if not _is_editorial_category(locked_existing):
                return redirect_with_flash("/editorial/categories", "Category not found.", "err")
            if proposed_parent_uuid and not _is_editorial_category(crud_service.get_record(
                "Category",
                proposed_parent_uuid
            )):
                return redirect_with_flash(
                    f"/editorial/categories/edit/{record_uuid}",
                    "Selected parent category not found.",
                    "err"
                )
            if category_would_cycle(locked_categories, record_uuid, proposed_parent_uuid):
                return redirect_with_flash(
                    f"/editorial/categories/edit/{record_uuid}",
                    "Invalid parent: category cannot be its own ancestor.",
                    "err",
                )
            is_default = is_default_uncategorized(locked_existing)
            raw_slug = (
                DEFAULT_EDITORIAL_CATEGORY_SLUG
                if is_default else (request.form.get(FIELDS.CAT_SLUG, "").strip()[:120] or sanitize_slug(category_name))
            )
            unique_slug = (
                DEFAULT_EDITORIAL_CATEGORY_SLUG
                if is_default
                else ensure_unique_category_slug(locked_categories, raw_slug, exclude_uuid=record_uuid)
            )
            crud_service.update_record(
                "Category",
                record_uuid,
                {
                    "cat_slug": unique_slug,
                    "cat_name": category_name,
                    "cat_description": request.form.get(FIELDS.CAT_DESCRIPTION, "").strip()[:500],
                    "cat_parent_uuid_fk": None if is_default else proposed_parent_uuid,
                    "cat_archetype_id": "editorial",
                    "cat_order": safe_int(request.form.get(FIELDS.CAT_ORDER), 999 if is_default else 0),
                    "cat_active": True if is_default
                        else (request.form.get(FIELDS.CAT_ACTIVE) in ("1", "true", "on", "yes")),
                },
            )
        return redirect_with_flash("/editorial/categories", f"Updated category: {category_name}")

    existing_category = crud_service.get_record("Category", record_uuid)
    if not _is_editorial_category(existing_category):
        return redirect_with_flash("/editorial/categories", "Category not found.", "err")

    form_html = _render_category_form(
        get_editorial_categories(crud_service),
        "Edit Category",
        "Update Category",
        category_record=existing_category,
    )
    return render_admin_shell(
        "Edit Category",
        _render_editorial_cat_subnav() + form_html,
        get_dashboard_summary(paths),
        breadcrumb="Dashboard / Editorial / Categories / Edit",
        flash_msg=request.args.get("msg", ""),
        flash_level=request.args.get("level", "info"),
    )


@bp_editorial_categories.route("/editorial/categories/toggle/<record_uuid>", methods=["POST"])
def editorial_categories_toggle(record_uuid: str) -> Any:
    """Handle POST /editorial/categories/toggle/<record_uuid> (editorial categories toggle)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    with crud_service.db.write_lock():
        existing_category = crud_service.get_record("Category", record_uuid)
        if not _is_editorial_category(existing_category):
            return redirect_with_flash("/editorial/categories", "Category not found.", "err")
        if is_default_uncategorized(existing_category):
            return redirect_with_flash(
                "/editorial/categories",
                "The default Uncategorized category must stay active.",
                "err"
            )
        next_active = not bool(existing_category.get(FIELDS.CAT_ACTIVE, True))
        crud_service.update_record("Category", record_uuid, {"cat_active": next_active})
    state_label = "activated" if next_active else "hidden"
    return redirect_with_flash("/editorial/categories", f"Category {state_label}.")


@bp_editorial_categories.route("/editorial/categories/delete/<record_uuid>", methods=["POST"])
def editorial_categories_delete(record_uuid: str) -> Any:
    """Handle POST /editorial/categories/delete/<record_uuid> (editorial categories delete)."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    with crud_service.db.write_lock():
        target_category = crud_service.get_record("Category", record_uuid)
        if not _is_editorial_category(target_category):
            return redirect_with_flash("/editorial/categories", "Category not found.", "err")
        if is_default_uncategorized(target_category):
            return redirect_with_flash(
                "/editorial/categories",
                "The default Uncategorized category cannot be deleted.",
                "err"
            )
        for ref_entity, ref_field in (
            ("DocumentRecord", "doc_cat_uuid_fk"),
            ("ProjectShowcase", "project_cat_uuid_fk"),
            ("ExternalMedia", "extmedia_cat_uuid_fk"),
        ):
            if any(ref_row.get(ref_field) == record_uuid for ref_row in crud_service.list_records(ref_entity)):
                return redirect_with_flash(
                    "/editorial/categories",
                    f"Cannot delete category while referenced by existing {ref_entity} content.",
                    "err",
                )
        default_category = crud_service.ensure_default_editorial_category()
        page_reassign = {
            page_item[FIELDS.RECORD_UUID]: {"page_cat_uuid_fk": default_category[FIELDS.RECORD_UUID]}
            for page_item in crud_service.list_records("PageRecord")
            if page_item.get(FIELDS.PAGE_CAT_UUID_FK) == record_uuid
        }
        reassigned_count = (
            crud_service.db.batch_update_records("PageRecord", page_reassign) if page_reassign else 0
        )
        child_detach = {
            child_category[FIELDS.RECORD_UUID]: {"cat_parent_uuid_fk": None}
            for child_category in crud_service.list_records("Category")
            if child_category.get(FIELDS.CAT_PARENT_UUID_FK) == record_uuid
        }
        if child_detach:
            crud_service.db.batch_update_records("Category", child_detach)
        try:
            crud_service.delete_record("Category", record_uuid)
        except (ValueError, KeyError, RuntimeError, OSError) as delete_error:
            LOGGER.warning("Category delete blocked for %s: %s", record_uuid, delete_error)
            return redirect_with_flash(
                "/editorial/categories",
                "Cannot delete category while referenced by existing content.",
                "err",
            )
    if reassigned_count:
        return redirect_with_flash(
            "/editorial/categories",
            f"Deleted category and reassigned {reassigned_count} page(s) to Uncategorized.",
        )
    return redirect_with_flash("/editorial/categories", "Deleted category.")


def _serialize_editorial_categories(crud_service: EntityCRUDService) -> List[Dict[str, Any]]:
    """Return ordered editorial categories formatted for quick-create/edit overlay modals."""
    all_categories = get_editorial_categories(crud_service)
    ordered = build_category_tree_rows(all_categories)
    items: List[Dict[str, Any]] = []
    for cat_item, depth in ordered:
        prefix = "-- " * depth if depth else ""
        items.append(
            {
                "record_uuid": cat_item[FIELDS.RECORD_UUID],
                "cat_name": cat_item.get(FIELDS.CAT_NAME) or "",
                "cat_slug": cat_item.get(FIELDS.CAT_SLUG) or "",
                "cat_description": cat_item.get(FIELDS.CAT_DESCRIPTION) or "",
                "cat_parent_uuid_fk": cat_item.get(FIELDS.CAT_PARENT_UUID_FK) or "",
                "cat_order": safe_int(cat_item.get(FIELDS.CAT_ORDER), 0),
                "cat_active": bool(cat_item.get(FIELDS.CAT_ACTIVE, True)),
                "is_default": is_default_uncategorized(cat_item),
                "label": f"{prefix}{cat_item.get(FIELDS.CAT_NAME) or ''}",
            }
        )
    return items


@bp_editorial_categories.route("/editorial/api/categories", methods=["GET", "POST"])
def editorial_api_categories() -> Any:
    """List or create Editorial categories via JSON for the in-editor overlay modal."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    if request.method == "GET":
        return jsonify({"ok": True, "categories": _serialize_editorial_categories(crud_service)})

    category_name = request.form.get(FIELDS.CAT_NAME, "").strip()[:120]
    if not category_name:
        return jsonify({"ok": False, "error": "Category name is required."}), 400
    parent_uuid_value = request.form.get(FIELDS.CAT_PARENT_UUID_FK, "").strip() or None
    raw_slug = request.form.get(FIELDS.CAT_SLUG, "").strip()[:120] or sanitize_slug(category_name)
    cat_active = request.form.get(FIELDS.CAT_ACTIVE, "1") in ("1", "true", "on", "yes")
    with crud_service.db.write_lock():
        if parent_uuid_value and not _is_editorial_category(crud_service.get_record("Category", parent_uuid_value)):
            return jsonify({"ok": False, "error": "Selected parent category not found."}), 400
        unique_slug = ensure_unique_category_slug(crud_service.list_records("Category"), raw_slug)
        created = crud_service.create_record(
            "Category",
            {
                "cat_name": category_name,
                "cat_slug": unique_slug,
                "cat_parent_uuid_fk": parent_uuid_value,
                "cat_description": request.form.get(FIELDS.CAT_DESCRIPTION, "").strip()[:500],
                "cat_archetype_id": "editorial",
                "cat_order": safe_int(request.form.get(FIELDS.CAT_ORDER), 0),
                "cat_active": cat_active,
            },
        )
    return (
        jsonify(
            {
                "ok": True,
                "category": {
                    "record_uuid": created[FIELDS.RECORD_UUID],
                    "cat_name": created.get(FIELDS.CAT_NAME) or category_name,
                    "cat_slug": created.get(FIELDS.CAT_SLUG) or unique_slug,
                },
                "categories": _serialize_editorial_categories(crud_service),
            }
        ),
        201,
    )


@bp_editorial_categories.route("/editorial/api/categories/<record_uuid>", methods=["POST"])
def editorial_api_category_update(record_uuid: str) -> Any:
    """Update an existing Editorial category via JSON for the in-editor overlay modal."""
    paths = current_app.config["CMS_PATHS"]
    crud_service = EntityCRUDService(paths)
    category_name = request.form.get(FIELDS.CAT_NAME, "").strip()[:120]
    if not category_name:
        return jsonify({"ok": False, "error": "Category name is required."}), 400
    proposed_parent = request.form.get(FIELDS.CAT_PARENT_UUID_FK, "").strip() or None
    with crud_service.db.write_lock():
        all_categories = crud_service.list_records("Category")
        existing = crud_service.get_record("Category", record_uuid)
        if not _is_editorial_category(existing):
            return jsonify({"ok": False, "error": "Category not found."}), 404
        if proposed_parent and not _is_editorial_category(crud_service.get_record("Category", proposed_parent)):
            return jsonify({"ok": False, "error": "Selected parent category not found."}), 400
        if category_would_cycle(all_categories, record_uuid, proposed_parent):
            return jsonify({"ok": False, "error": "Invalid parent: category cannot be its own ancestor."}), 400
        is_default = is_default_uncategorized(existing)
        raw_slug = (
            DEFAULT_EDITORIAL_CATEGORY_SLUG
            if is_default else (request.form.get(FIELDS.CAT_SLUG, "").strip()[:120] or sanitize_slug(category_name))
        )
        unique_slug = (
            DEFAULT_EDITORIAL_CATEGORY_SLUG
            if is_default else ensure_unique_category_slug(all_categories, raw_slug, exclude_uuid=record_uuid)
        )
        cat_active = True if is_default else (request.form.get(FIELDS.CAT_ACTIVE, "1") in ("1", "true", "on", "yes"))
        crud_service.update_record(
            "Category",
            record_uuid,
            {
                "cat_name": category_name,
                "cat_slug": unique_slug,
                "cat_parent_uuid_fk": None if is_default else proposed_parent,
                "cat_description": request.form.get(FIELDS.CAT_DESCRIPTION, "").strip()[:500],
                "cat_archetype_id": "editorial",
                "cat_order": safe_int(request.form.get(FIELDS.CAT_ORDER), 999 if is_default else 0),
                "cat_active": cat_active,
            },
        )
    return jsonify(
        {
            "ok": True,
            "category": {"record_uuid": record_uuid, "cat_name": category_name, "cat_slug": unique_slug},
            "categories": _serialize_editorial_categories(crud_service),
        }
    )

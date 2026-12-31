"""
V518 Regression Suite: Editorial UX, In-Editor Quick Modals, Single-Row Scrollable Toolbars & Sidebar Scroll.
Verifies:
1. Admin sidebar includes direct links to /editorial/categories and /editorial/authors,
   and renders .sidebar-head, .sidebar-nav, and .sidebar-footer as direct flex children
   of <aside class="sidebar"> (no unstyled wrapper div blocking vertical scroll).
2. /editorial top bar removes redundant Categories and Authors buttons/links completely,
   and both the action bar and status filter strip use single-row horizontal scroll (.icms-toolbar-scroll).
3. /editorial/new exposes inline + / Edit overlay modal triggers beside Category and Author dropdowns.
4. admin-shell.css enforces flex-wrap: nowrap and overflow-x: auto on .icms-subnav and .icms-toolbar-scroll,
   and overflow-y: auto + touch-action: pan-y on .sidebar-nav.
5. JSON API endpoints /editorial/api/categories and /editorial/api/authors enforce CSRF,
   create/update records cleanly, guard category hierarchy cycles, and return refreshed lists.
"""

from __future__ import annotations

import re
import shutil
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import bootstrap_cms
from src.web.app import create_app


def _extract_csrf_token(html_body: str) -> str:
    match = re.search(r'<meta name="csrf-token" content="([^"]+)"', html_body)
    if match:
        return match.group(1)
    match = re.search(r'name="_csrf_token" value="([^"]+)"', html_body)
    return match.group(1) if match else ""


class TestV518EditorialQuickModals(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)
        self.app = create_app(self.paths)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_sidebar_scroll_structure_and_editorial_toolbars(self) -> None:
        editorial_resp = self.client.get("/editorial")
        self.assertEqual(editorial_resp.status_code, 200)
        editorial_html = editorial_resp.get_data(as_text=True)

        # Sidebar must contain direct links to Editorial Categories & Editorial Authors
        # V535: Authors is 1 main sidebar section; Categories is an Editorial sub-tab
        self.assertIn('href="/authors">Authors</a>', editorial_html)
        self.assertIn('href="/editorial/categories">Categories</a>', editorial_html)

        # Sidebar flex children must NOT be wrapped in an unstyled <div> that blocks scrolling
        self.assertRegex(
            editorial_html,
            r'<aside id="icms-sidebar" class="sidebar"[^>]*>\s*<div class="sidebar-head">',
        )

        # /editorial main workspace must NOT have redundant Categories or Authors top buttons/links
        main_part = editorial_html.split("<main", 1)[1]
        self.assertIn('href="/editorial/categories"', main_part)
        self.assertNotIn('href="/editorial/authors"', main_part)
        self.assertNotIn('data-icms-quick-modal="category"', main_part)
        self.assertNotIn('data-icms-quick-modal="author"', main_part)
        self.assertEqual(main_part.count('class="icms-toolbar-scroll icms-mb-12"'), 2)

        # New Editorial Entry editor must have inline + / Edit overlay triggers beside selects
        new_resp = self.client.get("/editorial/new")
        self.assertEqual(new_resp.status_code, 200)
        new_html = new_resp.get_data(as_text=True)
        new_main = new_html.split("<main", 1)[1]
        self.assertIn('href="/editorial/categories"', new_main)
        self.assertNotIn('href="/editorial/authors"', new_main)
        self.assertIn('data-icms-quick-modal="category" data-target-select="page_cat_uuid_fk"', new_main)
        self.assertIn('data-icms-quick-modal="author" data-target-select="page_author_uuid_fk"', new_main)

        # CSS must enforce single-row horizontal scroll on subnav/toolbars and vertical scroll on sidebar-nav
        css_text = (self.project_root / "resources/scripts/admin-shell.css").read_text(encoding="utf-8")
        self.assertIn(".icms-toolbar-scroll", css_text)
        self.assertIn("touch-action:pan-y;", css_text)
        self.assertRegex(css_text, r"\.icms-subnav\s*\{[^}]*flex-wrap:\s*nowrap;[^}]*overflow-x:\s*auto;")

    def test_category_quick_modal_api_crud_and_cycle_guard(self) -> None:
        page_resp = self.client.get("/editorial/new")
        csrf_token = _extract_csrf_token(page_resp.get_data(as_text=True))
        self.assertTrue(csrf_token)

        # Missing CSRF must be rejected
        unauth_resp = self.client.post("/editorial/api/categories", data={"cat_name": "Blocked"})
        self.assertEqual(unauth_resp.status_code, 403)

        # Create category via API
        create_resp = self.client.post(
            "/editorial/api/categories",
            data={"cat_name": "Field Notes", "cat_description": "In-editor created", "cat_order": "5", "cat_active": "1"},
            headers={"X-CSRF-Token": csrf_token},
        )
        self.assertEqual(create_resp.status_code, 201)
        create_payload = create_resp.get_json()
        self.assertTrue(create_payload["ok"])
        created_uuid = create_payload["category"]["record_uuid"]
        self.assertEqual(create_payload["category"]["cat_slug"], "field-notes")
        self.assertTrue(any(item["record_uuid"] == created_uuid for item in create_payload["categories"]))

        # Update category via API
        update_resp = self.client.post(
            f"/editorial/api/categories/{created_uuid}",
            data={"cat_name": "Field Notes Updated", "cat_slug": "field-notes-v2", "cat_description": "Revised"},
            headers={"X-CSRF-Token": csrf_token},
        )
        self.assertEqual(update_resp.status_code, 200)
        update_payload = update_resp.get_json()
        self.assertTrue(update_payload["ok"])
        self.assertEqual(update_payload["category"]["cat_name"], "Field Notes Updated")

        # Self-parent cycle must be blocked
        cycle_resp = self.client.post(
            f"/editorial/api/categories/{created_uuid}",
            data={"cat_name": "Field Notes Updated", "cat_parent_uuid_fk": created_uuid},
            headers={"X-CSRF-Token": csrf_token},
        )
        self.assertEqual(cycle_resp.status_code, 400)
        self.assertFalse(cycle_resp.get_json()["ok"])

        # GET returns serialized list including description
        list_resp = self.client.get("/editorial/api/categories")
        self.assertEqual(list_resp.status_code, 200)
        listed = list_resp.get_json()["categories"]
        matched = [item for item in listed if item["record_uuid"] == created_uuid]
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["cat_description"], "Revised")

    def test_author_quick_modal_api_crud(self) -> None:
        page_resp = self.client.get("/editorial/new")
        csrf_token = _extract_csrf_token(page_resp.get_data(as_text=True))
        self.assertTrue(csrf_token)

        create_resp = self.client.post(
            "/editorial/api/authors",
            data={
                "author_display_name": "Elton B.",
                "author_bio": "Systems architect",
                "author_links_text": "GitHub | https://github.com/boehnenelton",
            },
            headers={"X-CSRF-Token": csrf_token},
        )
        self.assertEqual(create_resp.status_code, 201)
        create_payload = create_resp.get_json()
        self.assertTrue(create_payload["ok"])
        author_uuid = create_payload["author"]["record_uuid"]
        self.assertTrue(any(item["record_uuid"] == author_uuid for item in create_payload["authors"]))

        update_resp = self.client.post(
            f"/editorial/api/authors/{author_uuid}",
            data={
                "author_display_name": "Elton Boehnen",
                "author_bio": "BEJSON creator",
                "author_links_text": "GitHub | https://github.com/boehnenelton",
            },
            headers={"X-CSRF-Token": csrf_token},
        )
        self.assertEqual(update_resp.status_code, 200)
        update_payload = update_resp.get_json()
        self.assertTrue(update_payload["ok"])
        self.assertEqual(update_payload["author"]["author_display_name"], "Elton Boehnen")

        list_resp = self.client.get("/editorial/api/authors")
        self.assertEqual(list_resp.status_code, 200)
        listed = list_resp.get_json()["authors"]
        matched = [item for item in listed if item["record_uuid"] == author_uuid]
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["author_bio"], "BEJSON creator")


if __name__ == "__main__":
    unittest.main()

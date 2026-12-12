import os
import shutil
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from src.infra.inf_paths import CMSPaths
from src.lib.libraries_105.Lib_PY.IntegrityCMS.scaffold_fluff_linter import audit_template
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_preview_server import PreviewServerManager
from src.services.svc_site_builder import StaticSiteBuilder, TAXONOMY_SKELETONS
from src.services.svc_site_registry import SiteRegistryService
from src.web.app import create_app


class _TableStructureParser(HTMLParser):
    """Parses HTML to verify every <table> is inside .table-scroll and inspects headers/cells."""

    def __init__(self) -> None:
        super().__init__()
        self._scroll_depth = 0
        self._div_stack = []
        self.tables = []
        self._cur_table = None
        self._in_thead = False
        self._in_tbody = False
        self._in_th = False
        self._in_td = False
        self._cur_row_cells = None
        self._cur_cell_text = []
        self._cur_cell_has_action = False

    def handle_starttag(self, tag: str, attrs) -> None:
        attr_map = dict(attrs)
        cls = attr_map.get("class", "")
        if tag == "div":
            is_scroll = "table-scroll" in cls.split()
            self._div_stack.append(is_scroll)
            if is_scroll:
                self._scroll_depth += 1
        elif tag == "table":
            self._cur_table = {
                "inside_scroll": self._scroll_depth > 0,
                "headers": [],
                "rows": [],
            }
            self.tables.append(self._cur_table)
        elif self._cur_table is not None:
            if tag == "thead":
                self._in_thead = True
            elif tag == "tbody":
                self._in_tbody = True
            elif tag == "tr" and self._in_tbody:
                self._cur_row_cells = []
            elif tag == "th":
                self._in_th = True
                self._cur_cell_text = []
            elif tag == "td" and self._cur_row_cells is not None:
                self._in_td = True
                self._cur_cell_text = []
                self._cur_cell_has_action = False
            elif self._in_td and tag in ("button", "form"):
                self._cur_cell_has_action = True
            elif self._in_td and tag == "a" and "btn" in cls.split():
                self._cur_cell_has_action = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "div" and self._div_stack:
            if self._div_stack.pop():
                self._scroll_depth -= 1
        elif tag == "table":
            self._cur_table = None
            self._in_thead = False
            self._in_tbody = False
        elif self._cur_table is not None:
            if tag == "thead":
                self._in_thead = False
            elif tag == "tbody":
                self._in_tbody = False
            elif tag == "th" and self._in_th:
                self._cur_table["headers"].append("".join(self._cur_cell_text).strip())
                self._in_th = False
            elif tag == "td" and self._in_td:
                self._cur_row_cells.append(
                    {"text": "".join(self._cur_cell_text).strip(), "has_action": self._cur_cell_has_action}
                )
                self._in_td = False
            elif tag == "tr" and self._cur_row_cells is not None:
                self._cur_table["rows"].append(self._cur_row_cells)
                self._cur_row_cells = None

    def handle_data(self, data: str) -> None:
        if self._in_th or self._in_td:
            self._cur_cell_text.append(data)


class TestUITablesTaxonomiesBrowser(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="icms_v440_")
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        shutil.copytree(self.project_root / "resources", self.tmp_root / "resources")
        self._old_env = os.environ.get("CMS_ADMIN_TOKEN")
        os.environ.pop("CMS_ADMIN_TOKEN", None)
        self.base_paths = CMSPaths.from_root(self.tmp_root)
        self.app = create_app(self.base_paths)
        self.client = self.app.test_client()
        self.csrf_token = self._authenticate()
        self.active_paths = SiteRegistryService(self.base_paths).resolve_active_paths()

    def tearDown(self) -> None:
        if self._old_env is None:
            os.environ.pop("CMS_ADMIN_TOKEN", None)
        else:
            os.environ["CMS_ADMIN_TOKEN"] = self._old_env
        self._tmp.cleanup()

    def _authenticate(self) -> str:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        with self.client.session_transaction() as sess:
            return sess["_cms_csrf_token"]

    def _post(self, route: str, data: dict):
        payload = dict(data)
        payload["_csrf_token"] = self.csrf_token
        return self.client.post(
            route,
            data=payload,
            headers={"Origin": "http://localhost", "X-CSRF-Token": self.csrf_token},
            follow_redirects=False,
        )

    def test_all_admin_tables_scroll_and_actions_first_left(self) -> None:
        routes = [
            "/",
            "/sites",
            "/build-config",
            "/editorial",
            "/editorial/categories",
            "/editorial/authors",
            "/media",
            "/docs-admin",
            "/projects",
            "/videos",
            "/apps-admin",
            "/nav",
            "/publish",
            "/system",
        ]
        total_tables_checked = 0
        for route in routes:
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 200, f"Route {route} returned {resp.status_code}")
            parser = _TableStructureParser()
            parser.feed(resp.get_data(as_text=True))
            for idx, tbl in enumerate(parser.tables):
                total_tables_checked += 1
                self.assertTrue(
                    tbl["inside_scroll"],
                    f"Table #{idx} on {route} is NOT wrapped in .table-scroll",
                )
                headers_lower = [h.lower() for h in tbl["headers"]]
                if "actions" in headers_lower or "action" in headers_lower:
                    self.assertIn(
                        headers_lower[0],
                        ("actions", "action"),
                        f"Table #{idx} on {route} has headers {tbl['headers']} - Actions must be first on the left",
                    )
                    for row in tbl["rows"]:
                        if len(row) > 1 and any(c["has_action"] for c in row):
                            self.assertTrue(
                                row[0]["has_action"] or row[0]["text"] == "Loaded",
                                f"Table #{idx} on {route} has action buttons not placed in column 0: {row}",
                            )
        self.assertGreaterEqual(total_tables_checked, 10)

    def test_compact_button_and_file_input_css_rules(self) -> None:
        html_doc = self.client.get("/media").get_data(as_text=True)
        self.assertIn('/admin-assets/admin.css', html_doc)
        css_doc = self.client.get("/admin-assets/admin.css").get_data(as_text=True)
        self.assertIn(".table-scroll", css_doc)
        self.assertIn("overflow-x:auto", css_doc)
        self.assertIn(".row-actions", css_doc)
        self.assertIn("td .btn", css_doc)
        self.assertIn("input[type=file]", css_doc)
        self.assertIn("::file-selector-button", css_doc)

    def test_taxonomy_skeleton_subfolders_lint_and_distinct_docs_build(self) -> None:
        tpl_root = self.active_paths.templates_dir
        for tax, mapping in TAXONOMY_SKELETONS.items():
            for kind in ("feed", "page"):
                rel = mapping[kind]
                full_path = tpl_root / rel
                self.assertTrue(full_path.exists(), f"Missing skeleton {rel} for {tax}")
                violations = audit_template(full_path)
                self.assertEqual(violations, [], f"Fluff linter violations in {rel}: {violations}")

        # Seed a documentation category & DocumentRecord and run build
        crud = EntityCRUDService(self.active_paths)
        cat_rec = crud.create_record(
            "Category",
            {
                "cat_name": "Guides",
                "cat_slug": "guides",
                "cat_archetype_id": "documentation",
                "cat_description": "Setup guides",
                "cat_active": True,
                "cat_order": 1,
            },
        )
        crud.create_record(
            "DocumentRecord",
            {
                "doc_slug": "install-manual",
                "doc_title": "Install Manual",
                "doc_format": "markdown",
                "doc_toc_level": 1,
                "doc_toc_order": 1,
                "doc_cat_uuid_fk": cat_rec["record_uuid"],
                "doc_parent_doc_fk": None,
                "doc_status": "published",
            },
            body_markdown="## Step 1\nRun bootstrap.",
        )

        result = StaticSiteBuilder(self.active_paths).build()
        self.assertTrue(result["ok"])
        self.assertGreater(result["pages_emitted"], 0)
        docs_index = (self.active_paths.builds_dir / "docs" / "index.html").read_text(encoding="utf-8")
        self.assertIn("becss-doc-layout", docs_index)
        self.assertIn("becss-table", docs_index)
        self.assertIn("Install Manual", docs_index)
        self.assertNotIn("becss-card__excerpt", docs_index)

        doc_cat_feed = (self.active_paths.builds_dir / "category" / "guides" / "index.html").read_text(encoding="utf-8")
        self.assertIn("becss-doc-layout", doc_cat_feed)
        self.assertIn("becss-table", doc_cat_feed)
        self.assertIn("Install Manual", doc_cat_feed)

    def test_taxonomy_checkbox_gates_exclude_build_without_deleting_data(self) -> None:
        crud = EntityCRUDService(self.active_paths)
        crud.create_record(
            "DocumentRecord",
            {
                "doc_slug": "kept-doc",
                "doc_title": "Kept Doc",
                "doc_format": "markdown",
                "doc_toc_level": 1,
                "doc_toc_order": 1,
                "doc_cat_uuid_fk": None,
                "doc_parent_doc_fk": None,
                "doc_status": "published",
            },
            body_markdown="Persistent content.",
        )
        crud.create_record(
            "ProjectShowcase",
            {
                "project_slug": "kept-project",
                "project_title": "Kept Project",
                "project_sub": "Persistent summary",
                "project_era": "105",
                "project_tech_stack": "Python",
                "project_cat_uuid_fk": None,
                "project_featured_asset_fk": None,
                "project_github_url": "",
                "project_demo_url": "",
                "project_spec_meta_json": "{}",
            },
        )

        # Verify checkboxes render on /build-config
        cfg_html = self.client.get("/build-config").get_data(as_text=True)
        self.assertIn('name="enabled_taxonomies"', cfg_html)
        self.assertIn("Taxonomy Build Gates", cfg_html)

        # Uncheck documentation and portfolio (only keep editorial checked)
        resp = self._post("/build-config/taxonomies", {"enabled_taxonomies": ["editorial"]})
        self.assertEqual(resp.status_code, 302)

        # Verify records are NOT deleted from MFDB
        docs_after = crud.list_records("DocumentRecord")
        projs_after = crud.list_records("ProjectShowcase")
        self.assertTrue(any(r.get("doc_slug") == "kept-doc" for r in docs_after))
        self.assertTrue(any(r.get("project_slug") == "kept-project" for r in projs_after))

        # Build should exclude docs/ and projects/ outputs and nav links
        StaticSiteBuilder(self.active_paths).build()
        self.assertFalse((self.active_paths.builds_dir / "docs" / "index.html").exists())
        self.assertFalse((self.active_paths.builds_dir / "docs" / "general" / "kept-doc" / "index.html").exists())
        self.assertFalse((self.active_paths.builds_dir / "projects" / "index.html").exists())
        home_html = (self.active_paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('href="docs/index.html"', home_html)
        self.assertNotIn('href="projects/index.html"', home_html)

        # Re-enable documentation and verify kept-doc is restored in build
        self._post("/build-config/taxonomies", {"enabled_taxonomies": ["editorial", "documentation"]})
        arch_rows = {
            r.get("arch_id"): bool(r.get("arch_enabled"))
            for r in crud.list_records("ArchetypeRegistry")
        }
        self.assertTrue(arch_rows.get("documentation"))
        self.assertFalse(arch_rows.get("portfolio"))
        StaticSiteBuilder(self.active_paths).build()
        self.assertTrue((self.active_paths.builds_dir / "docs" / "general" / "kept-doc" / "index.html").exists())
        self.assertFalse((self.active_paths.builds_dir / "projects" / "index.html").exists())

    def test_open_browser_am_start_and_publish_route(self) -> None:
        pub_html = self.client.get("/publish").get_data(as_text=True)
        self.assertIn("/publish/preview/open", pub_html)
        self.assertIn("Open Browser", pub_html)

        mgr = PreviewServerManager(self.active_paths, port=0)
        try:
            with patch("shutil.which", return_value="/system/bin/am"), patch("subprocess.Popen") as mock_popen:
                info = mgr.open_in_browser()
                self.assertEqual(info["launcher"], "am_chrome")
                args = mock_popen.call_args[0][0]
                self.assertEqual(args[0], "/system/bin/am")
                self.assertIn("com.android.chrome/com.google.android.apps.chrome.Main", args)
                self.assertTrue(any(a.startswith("http://127.0.0.1:") for a in args))

            with patch("shutil.which", return_value=None), patch("webbrowser.open", return_value=True) as mock_wb:
                info = mgr.open_in_browser()
                self.assertEqual(info["launcher"], "webbrowser")
                mock_wb.assert_called_once()
        finally:
            mgr.stop()

        # Verify POST /publish/preview/open works with CSRF and matches real ok=True/False contract
        with patch.object(
            PreviewServerManager,
            "open_in_browser",
            return_value={"ok": True, "launcher": "am_chrome", "url": "http://127.0.0.1:8787/"},
        ) as mock_open:
            resp = self._post("/publish/preview/open", {})
            self.assertEqual(resp.status_code, 302)
            self.assertNotIn("level=error", resp.headers.get("Location", ""))
            mock_open.assert_called_once()

        with patch.object(
            PreviewServerManager,
            "open_in_browser",
            return_value={"ok": False, "launcher": "am_chrome", "url": "http://127.0.0.1:8787/", "error": "launch failed"},
        ):
            err_resp = self._post("/publish/preview/open", {})
            self.assertEqual(err_resp.status_code, 302)
            self.assertIn("level=error", err_resp.headers.get("Location", ""))


    def test_theme_bundle_default_folder_and_custom_pack_redirection(self) -> None:
        self.assertEqual(self.active_paths.list_theme_packs(), ["default"])
        self.assertTrue((self.active_paths.themes_dir / "default" / "styles" / "dark.css").exists())
        self.assertTrue((self.active_paths.themes_dir / "default" / "templates" / "scaffold_master_index.html").exists())
        self.assertFalse((self.active_paths.resources_dir / "styles").exists())
        self.assertFalse((self.active_paths.resources_dir / "templates").exists())

        cfg_html = self.client.get("/build-config").get_data(as_text=True)
        self.assertIn('name="theme_pack"', cfg_html)
        self.assertIn("default", cfg_html)

        alt_dir = self.active_paths.themes_dir / "custom_alt"
        shutil.copytree(self.active_paths.themes_dir / "default", alt_dir)
        alt_css = alt_dir / "styles" / "components.css"
        alt_css.write_text(alt_css.read_text(encoding="utf-8") + "\n/* CUSTOM_ALT_THEME_MARKER */\n", encoding="utf-8")
        alt_home = alt_dir / "templates" / "scaffold_master_index.html"
        alt_home.write_text(
            alt_home.read_text(encoding="utf-8").replace("</body>", "<!-- CUSTOM_ALT_SKELETON -->\n</body>"),
            encoding="utf-8",
        )
        self.assertEqual(self.active_paths.list_theme_packs(), ["custom_alt", "default"])

        resp = self._post("/build-config/theme-pack", {"theme_pack": "custom_alt"})
        self.assertEqual(resp.status_code, 302)
        res = StaticSiteBuilder(self.active_paths).build()
        self.assertTrue(res["ok"])
        self.assertEqual(res["theme_pack"], "custom_alt")
        self.assertIn("CUSTOM_ALT_THEME_MARKER", (self.active_paths.builds_dir / "style.css").read_text(encoding="utf-8"))
        self.assertIn("CUSTOM_ALT_SKELETON", (self.active_paths.builds_dir / "index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

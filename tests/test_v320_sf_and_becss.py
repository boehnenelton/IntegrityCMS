"""
Verification Suite for libraries_105 v320 Upgrade, 105SF Migration, Policy 10.6 Enforcement, and BECSS Compliance.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import src.lib  # noqa: F401
from lib_bejson_Core_bejson_core import (
    bejson_core_get_field_map,
    sf_core_add_record,
    sf_core_create_document,
    sf_core_define_field,
    sf_core_get_records,
    validate_sf_document,
)
from lib_bejson_Core_mfdb_validator import validate_mfdb_database
from lib_bejson_Standards_core import bejson_standards_core_build_row

from src.domain.dom_schema_105 import get_canonical_entities
from src.domain.dom_theme_engine import compose_theme_css
from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths
from src.infra.inf_web_shell import render_admin_shell
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms, factory_reset
from src.services.svc_migrate_104 import migrate_legacy_104_cms
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app


class TestV320SFAndBECSS(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir_handle = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.temp_root = Path(self.temp_dir_handle.name)
        shutil.copytree(self.project_root / "resources", self.temp_root / "resources")
        self.cms_paths = CMSPaths.from_root(self.temp_root)
        bootstrap_cms(self.cms_paths)

    def tearDown(self) -> None:
        self.temp_dir_handle.cleanup()

    def test_v320_dependencies_and_zero_legacy_db_or_nesting_imports(self) -> None:
        self.assertTrue(callable(bejson_standards_core_build_row))
        self.assertTrue(self.cms_paths.manifest_path.name == "105a.mfdb.bejson")
        self.assertTrue(self.cms_paths.manifest_path.exists())

        forbidden_tokens = (
            "lib_bejson_Core_bejson_upgrade",
            "lib_bejson_Core_bejson_104db_parser",
            "lib_bejson_Core_bejson_core_nesting",
        )
        src_root = self.project_root / "src"
        for py_file in src_root.rglob("*.py"):
            if "libraries_105" in py_file.parts:
                continue
            source_text = py_file.read_text(encoding="utf-8")
            for forbidden in forbidden_tokens:
                self.assertNotIn(forbidden, source_text, f"{py_file} still references {forbidden}")

    def test_105sf_core_and_legacy_db_migration(self) -> None:
        sf_entities = {
            "Category": [sf_core_define_field("cat_slug", "string"), sf_core_define_field("cat_name", "string")],
            "Note": [sf_core_define_field("note_title", "string")],
        }
        sf_doc = sf_core_create_document(sf_entities, format_version="105SF")
        self.assertTrue(validate_sf_document(sf_doc).valid)
        cat_uuid = sf_core_add_record(sf_doc, "Category", {"cat_slug": "core", "cat_name": "Core"})
        self.assertTrue(isinstance(cat_uuid, str) and len(cat_uuid) == 36)
        sf_records = sf_core_get_records(sf_doc, "Category")
        self.assertEqual(len(sf_records), 1)
        first_sf_record = next(iter(sf_records))
        self.assertEqual(first_sf_record["cat_slug"], "core")

        # Verify svc_migrate_104 handles legacy 105db -> 105SF seamlessly
        legacy_dir = self.temp_root / "legacy_105db_site"
        data_dir = legacy_dir / "storage" / "mfdb" / "site_master" / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        legacy_105db_doc = {
            "Format": "BEJSON",
            "Format_Version": "105db",
            "Format_Creator": "Elton Boehnen",
            "Records_Type": ["PageRecord"],
            "Fields": [
                {"name": "page_uuid", "type": "string"},
                {"name": "page_slug", "type": "string"},
                {"name": "page_title", "type": "string"},
                {"name": "page_type", "type": "string"},
                {"name": "page_cat_name", "type": "string"},
                {"name": "page_author_name", "type": "string"},
                {"name": "page_featured_img", "type": "string"},
                {"name": "page_project_uuid", "type": "string"},
                {"name": "page_excerpt", "type": "string"},
                {"name": "page_status", "type": "string"},
            ],
            "Values": [
                [
                    "33333333-3333-4333-8333-333333333333",
                    "33333333-3333-4333-8333-333333333333",
                    "sf-migrated-post",
                    "SF Migrated Post",
                    "blog",
                    "Core",
                    "Elton",
                    "default_page_image.webp",
                    "",
                    "Converted via 105SF",
                    "published",
                ]
            ],
        }
        (data_dir / "pages.bejson").write_text(json.dumps(legacy_105db_doc), encoding="utf-8")
        migration_result = migrate_legacy_104_cms(self.cms_paths, legacy_dir, dry_run=False)
        self.assertTrue(migration_result["ok"])
        self.assertEqual(migration_result["migrated_pages"], 1)

    def test_policy_10_6_five_mandatory_enforcement_gates(self) -> None:
        db_gateway = DB105Gateway(self.cms_paths)
        crud_service = EntityCRUDService(self.cms_paths)

        # 1. Conformance: unknown entity or unregistered field raises
        with self.assertRaises(Exception):
            db_gateway.add_record("NonExistentEntity", {"bogus_field": "x"})
        with self.assertRaises(Exception):
            crud_service.create_category("Test", "test", unregistered_col="bad")

        # 2. Manifest Integrity: 105a.mfdb.bejson passes strict FK & schema validation
        mfdb_result = validate_mfdb_database(str(self.cms_paths.manifest_path), strict_fk=True)
        self.assertTrue(mfdb_result.valid, f"MFDB validation failed: {mfdb_result.errors}")

        # 3. Round-Trip with dynamic field_map
        created_cat = crud_service.create_record(
            "Category",
            {"cat_name": "Enforcement", "cat_slug": "enforcement", "cat_description": "Gate check"},
        )
        cat_doc = db_gateway.get_entity_doc("Category")
        cat_field_map = bejson_core_get_field_map(cat_doc)
        self.assertIn("cat_slug", cat_field_map)
        slug_column_idx = cat_field_map["cat_slug"]
        matching_rows = [
            row_values
            for row_values in cat_doc.get("Values", [])
            if row_values[slug_column_idx] == "enforcement"
        ]
        self.assertEqual(len(matching_rows), 1)
        matched_row = next(iter(matching_rows))
        self.assertEqual(next(iter(matched_row)), created_cat["record_uuid"])

        # 4 & 5. Lifecycle Smoke & Post-Reset parity
        reset_summary = factory_reset(self.cms_paths)
        self.assertEqual(reset_summary["status"], "reset_complete")
        self.assertEqual(reset_summary["verify_errors"], [])
        self.assertEqual(reset_summary["parity_diffs"], [])
        for entity_spec in get_canonical_entities():
            entity_doc = db_gateway.get_entity_doc(entity_spec["name"])
            seen_uuids = set()
            for row_values in entity_doc.get("Values", []):
                row_uuid = next(iter(row_values))
                self.assertTrue(isinstance(row_uuid, str) and len(row_uuid) == 36)
                self.assertNotIn(row_uuid, seen_uuids)
                seen_uuids.add(row_uuid)

    def test_becss_tri_color_contrast_and_overflow_compliance(self) -> None:
        light_css = (self.cms_paths.styles_dir / "light.css").read_text(encoding="utf-8")
        self.assertIn("--fg-primary: #000000;", light_css)
        self.assertIn("--fg-secondary: #000000;", light_css)
        self.assertIn("--fg-muted: #000000;", light_css)
        self.assertIn("--accent-red: #DE2626;", light_css)

        dark_css = compose_theme_css(self.cms_paths.styles_dir, "dark")
        self.assertIn("--fw-accent-red: #DE2626;", dark_css)
        self.assertIn("overflow-x: hidden;", dark_css)

        flask_app = create_app(self.cms_paths)
        with flask_app.test_request_context():
            admin_html = render_admin_shell(
                title="BECSS Audit",
                body_html="<div class='card'>Test</div>",
                summary={"site_title": "IntegrityCMS", "active_theme": "dark", "integrity_ok": True},
            )
        admin_css = flask_app.test_client().get("/admin-assets/admin.css").get_data(as_text=True)
        self.assertNotIn("#2e7d32", admin_html.lower())
        self.assertNotIn("#a5d6a7", admin_html.lower())
        self.assertNotIn("#ff8a80", admin_html.lower())
        self.assertNotIn("#2e7d32", admin_css.lower())
        self.assertIn("overflow-x:hidden", admin_css)
        self.assertIn("#DE2626", admin_html)

        build_result = StaticSiteBuilder(self.cms_paths).build()
        self.assertTrue(build_result["ok"])
        built_css = (self.cms_paths.builds_dir / "style.css").read_text(encoding="utf-8")
        self.assertIn("--accent-red: #DE2626;", built_css)
        for html_file in self.cms_paths.builds_dir.rglob("*.html"):
            content = html_file.read_text(encoding="utf-8")
            self.assertEqual(re.findall(r"\{\{\s*[A-Z0-9_]+\s*\}\}", content), [], f"Unreplaced token in {html_file}")


if __name__ == "__main__":
    unittest.main()

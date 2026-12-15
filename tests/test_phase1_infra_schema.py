"""
Phase 1 Exit Gate Verification Suite: Core 105 Infra & Schema.
Verifies:
- MFDB v1.40 bootstrap & mfdb_core_deep_verify() == 0 errors
- All 16 canonical entities + default brand assets + thumbnails
- Two-tier content_bodies/<uuid>.105a.bejson read/write/SHA-256
- FK on_delete policies: restrict, cascade, null
- Synthetic-entity Factory Reset anti-regression parity == []
- 409 Conflict lock protection during active operations
- SecretVaultResolver ENV: resolution
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from src.infra.inf_db_105 import DB105Gateway, MFDBCoreError
from src.infra.inf_paths import CMSPaths
from src.infra.inf_secrets import SecretVaultResolver
from src.services.svc_lifecycle import (
    OperationConflictError,
    acquire_operation_lock,
    bootstrap_cms,
    factory_reset,
    get_dashboard_summary,
    verify_reset_schema_parity,
)


class TestPhase1InfraSchema(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.paths = CMSPaths.from_root(self._tmp.name)
        self.db = DB105Gateway(self.paths)
        self.boot = bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_bootstrap_deep_verify_zero_errors(self) -> None:
        self.assertEqual(self.boot["entity_count"], 17)
        self.assertEqual(self.boot["verify_errors"], [])
        self.assertEqual(self.db.deep_verify(), [])
        self.assertTrue(self.paths.schema_blueprint_file.exists())
        self.assertTrue((self.paths.assets_dir / "branding/feed_img_light.webp").exists())
        self.assertTrue((self.paths.assets_dir / "branding/feed_img_dark.webp").exists())
        self.assertTrue((self.paths.thumbs_dir / "branding__feed_img_light.webp_thumb.webp").exists())
        self.assertTrue((self.paths.thumbs_dir / "branding__feed_img_dark.webp_thumb.webp").exists())

    def test_two_tier_content_body_roundtrip(self) -> None:
        rec_uuid = "11111111-1111-4111-8111-111111111111"
        written = self.db.write_content_body(rec_uuid, "# Hello", "<h1>Hello</h1>")
        self.assertEqual(len(written["body_checksum_sha256"]), 64)
        loaded = self.db.read_content_body(rec_uuid)
        self.assertEqual(loaded["body_markdown"], "# Hello")
        self.assertEqual(loaded["body_html"], "<h1>Hello</h1>")
        self.assertEqual(loaded["body_checksum_sha256"], written["body_checksum_sha256"])
        self.assertTrue(self.db.delete_content_body(rec_uuid))
        self.assertEqual(self.db.read_content_body(rec_uuid)["body_markdown"], "")

    def test_fk_restrict_cascade_and_null_policies(self) -> None:
        # 1. Create a Category
        cat = self.db.add_record(
            "Category",
            {
                "cat_uuid": "",
                "cat_slug": "engineering",
                "cat_name": "Engineering",
                "cat_description": "Tech articles",
                "cat_parent_uuid_fk": None,
                "cat_archetype_id": "editorial",
                "cat_order": 1,
                "cat_active": True,
            },
        )
        cat_uuid = cat["record_uuid"]
        self.db.update_record("Category", cat_uuid, {"cat_uuid": cat_uuid})

        # 2. Create a MediaAsset & AuthorProfile referencing it (on_delete: null)
        asset = self.db.add_record(
            "MediaAsset",
            {
                "asset_uuid": "",
                "asset_filename": "avatar.webp",
                "asset_original_name": "avatar.webp",
                "asset_file_hash": "abc123",
                "asset_file_size": 100,
                "asset_mime_type": "image/webp",
                "asset_aspect_ratio": "1:1",
                "asset_caption": "Avatar",
                "asset_is_brand_default": False,
                "asset_uploaded_at": "2026-12-05T00:00:00Z",
            },
        )
        asset_uuid = asset["record_uuid"]
        self.db.update_record("MediaAsset", asset_uuid, {"asset_uuid": asset_uuid})

        author = self.db.add_record(
            "AuthorProfile",
            {
                "author_uuid": "",
                "author_display_name": "Elton",
                "author_bio": "Creator",
                "author_avatar_asset_fk": asset_uuid,
                "author_links_json": "[]",
            },
        )
        author_uuid = author["record_uuid"]
        self.db.update_record("AuthorProfile", author_uuid, {"author_uuid": author_uuid})

        # Delete MediaAsset -> AuthorProfile.author_avatar_asset_fk must become None (null policy)
        self.db.delete_record("MediaAsset", asset_uuid)
        refreshed_author = self.db.get_record_by_uuid("AuthorProfile", author_uuid)
        self.assertIsNotNone(refreshed_author)
        self.assertIsNone(refreshed_author["author_avatar_asset_fk"])

        # 3. Create PageRecord referencing Category (on_delete: restrict)
        page = self.db.add_record(
            "PageRecord",
            {
                "page_uuid": "",
                "page_slug": "first-post",
                "page_title": "First Post",
                "page_type": "blog",
                "page_cat_uuid_fk": cat_uuid,
                "page_author_uuid_fk": author_uuid,
                "page_featured_asset_fk": None,
                "page_project_uuid_fk": None,
                "page_template_key": "scaffold_blog_post.html",
                "page_excerpt": "Excerpt",
                "page_topical_links_json": "[]",
                "page_featured_diagram_fk": "",
                "page_status": "published",
                "page_created_at": "2026-12-05T00:00:00Z",
                "page_updated_at": "2026-12-05T00:00:00Z",
            },
        )
        page_uuid = page["record_uuid"]
        self.db.update_record("PageRecord", page_uuid, {"page_uuid": page_uuid})

        # Deleting Category must fail due to restrict
        with self.assertRaises(MFDBCoreError):
            self.db.delete_record("Category", cat_uuid)

        # 4. Create DocumentRecord & SpecificationMetadata (on_delete: cascade)
        doc = self.db.add_record(
            "DocumentRecord",
            {
                "doc_uuid": "",
                "doc_slug": "core-spec",
                "doc_title": "Core Spec",
                "doc_format": "markdown",
                "doc_toc_level": 1,
                "doc_toc_order": 1,
                "doc_cat_uuid_fk": cat_uuid,
                "doc_parent_doc_fk": None,
                "doc_status": "published",
                "doc_created_at": "2026-12-05T00:00:00Z",
            },
        )
        doc_uuid = doc["record_uuid"]
        self.db.update_record("DocumentRecord", doc_uuid, {"doc_uuid": doc_uuid})

        spec = self.db.add_record(
            "SpecificationMetadata",
            {
                "spec_uuid": "",
                "spec_doc_uuid_fk": doc_uuid,
                "spec_version": "1.0.0",
                "spec_relational_id": "REL-001",
                "spec_author": "Elton",
                "spec_release_ver": "310",
            },
        )
        spec_uuid = spec["record_uuid"]
        self.db.update_record("SpecificationMetadata", spec_uuid, {"spec_uuid": spec_uuid})

        # Delete DocumentRecord -> SpecificationMetadata must cascade-delete
        self.db.delete_record("DocumentRecord", doc_uuid)
        self.assertIsNone(self.db.get_record_by_uuid("SpecificationMetadata", spec_uuid))
        self.assertEqual(self.db.deep_verify(), [])

    def test_synthetic_entity_factory_reset_parity(self) -> None:
        # Register a synthetic Format 105 entity at runtime
        synthetic_field_uuid = "99999999-aaaa-4bbb-8ccc-1234567890ab"
        self.db.add_entity_table(
            entity_name="CustomWidget",
            fields=[
                {"name": "widget_slug", "type": "string", "field_uuid": synthetic_field_uuid},
                {"name": "widget_title", "type": "string", "field_uuid": "99999999-aaaa-4bbb-8ccc-1234567890ac"},
            ],
            description="Synthetic custom entity to verify anti-regression reset parity",
            primary_key="widget_slug",
        )

        # Execute Protected Factory Reset
        res = factory_reset(self.paths)
        self.assertEqual(res["status"], "reset_complete")
        self.assertEqual(res["verify_errors"], [])
        self.assertEqual(res["parity_diffs"], [])
        self.assertEqual(verify_reset_schema_parity(self.paths), [])

        # Synthetic entity must survive with identical field_uuid
        widget_doc = self.db.get_entity_doc("CustomWidget")
        self.assertEqual(widget_doc["Fields"][0]["field_uuid"], synthetic_field_uuid)

    def test_factory_reset_refuses_409_when_locked(self) -> None:
        with acquire_operation_lock(self.paths, operation_name="build"):
            with self.assertRaises(OperationConflictError) as ctx:
                factory_reset(self.paths)
            self.assertEqual(ctx.exception.status_code, 409)

    def test_secret_vault_env_pointer_resolution(self) -> None:
        os.environ["TEST_CMS_SECRET_PTR"] = "super_secret_val"
        try:
            resolver = SecretVaultResolver()
            self.assertEqual(resolver.resolve_pointer("ENV:TEST_CMS_SECRET_PTR"), "super_secret_val")
            self.assertEqual(resolver.resolve_pointer("ENV:NON_EXISTENT_VAR_999", default="fallback"), "fallback")
        finally:
            os.environ.pop("TEST_CMS_SECRET_PTR", None)

    def test_dashboard_summary(self) -> None:
        summary = get_dashboard_summary(self.paths)
        self.assertTrue(summary["integrity_ok"])
        self.assertEqual(summary["integrity_error_count"], 0)
        self.assertEqual(summary["active_theme"], "dark")


if __name__ == "__main__":
    unittest.main()

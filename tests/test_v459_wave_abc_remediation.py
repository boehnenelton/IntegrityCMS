"""
V459 / PKG125 Wave A, B, and C Audit & Red-Team Remediation Regression Suite (Q-06).
Covers:
  - C-01 / M-09: Schema drift sync + strict unknown-field rejection
  - C-02 / M-11: Factory reset operation lock (409), tmp/ preservation, confirm_reset gate (400)
  - H-01: DNS-rebinding untrusted Host header rejection (400)
  - H-02 / M-02: Author archive draft exclusion, page/ vs blog/ prefix, slug collision uniquification
  - H-03: {{ TOKEN }} neutralization in sanitized HTML prose
  - H-04: /system/export/db ZIP includes both site_master/ and content_bodies/
  - H-05: Idempotent brand asset seeding preserves existing customized files
  - H-06: Editorial duplicate slug collision handling + page_og_asset_fk copy
  - H-07: RFC-822 RSS 2.0 <pubDate>
  - H-08: Canonical, RSS alternate, OpenGraph, and Twitter Card meta emission
  - H-09: Incremental build stale HTML pruning + symlink/dotfile skip
  - M-01: Unchecked cat_active creates inactive category (False)
  - M-05: Home Zone 3 featured cards remain strictly pages-only
  - M-14: Stage 8 secret scrubbing across emitted files
"""

from __future__ import annotations

import email.utils
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from src.domain.dom_security import sanitize_html
from src.domain.dom_seo_generator import generate_rss_xml
from src.infra.inf_db_105 import DB105Gateway
from src.infra.inf_paths import CMSPaths
from src.services.svc_lifecycle import acquire_operation_lock, bootstrap_cms, factory_reset
from src.services.svc_site_builder import StaticSiteBuilder, _scrub_emitted_secrets
from src.web.app import create_app
from tests._test_env_guard import scrub_admin_token_env


class TestV459WaveABCRemediation(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(self._tmp.name)
        self.repo_root = Path(__file__).resolve().parents[1]
        shutil.copytree(self.repo_root / "resources", self.project_root / "resources")
        self.paths = CMSPaths.from_root(self.project_root)
        bootstrap_cms(self.paths)
        self.db = DB105Gateway(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _make_app_client(self):
        app = create_app(self.paths)
        app.config["TESTING"] = True
        client = app.test_client()
        return app, client

    def _create_page_with_body(self, fields: dict, body_markdown: str = "") -> dict:
        rec = self.db.add_record("PageRecord", fields)
        self.db.write_content_body(rec["record_uuid"], body_markdown=body_markdown)
        return rec

    def _get_csrf_headers(self, client) -> dict:
        client.get("/")
        with client.session_transaction() as sess:
            csrf_tok = sess.get("_cms_csrf_token", "")
        return {"Origin": "http://localhost", "X-CSRF-Token": csrf_tok}

    def test_c01_m09_strict_unknown_field_rejection_and_schema_sync(self) -> None:
        with self.assertRaises(ValueError):
            self.db.add_record(
                "Category",
                {"cat_name": "Bad Cat", "cat_slug": "bad-cat", "cat_nonexistent_ghost": True},
            )
        cat = self.db.add_record("Category", {"cat_name": "Good Cat", "cat_slug": "good-cat"})
        with self.assertRaises(ValueError):
            self.db.update_record("Category", cat["record_uuid"], {"cat_fake_col": "nope"})

        # Simulate schema drift by removing a field from PageRecord on disk and re-bootstrapping
        entity_path = self.paths.site_master_dir / "data" / "pagerecord.105.bejson"
        doc = json.loads(entity_path.read_text(encoding="utf-8"))
        doc["Fields"] = [fld for fld in doc["Fields"] if fld["name"] != "page_og_asset_fk"]
        doc["Values"] = [row[: len(doc["Fields"])] for row in doc["Values"]]
        entity_path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        self.assertTrue(entity_path.exists())

        bootstrap_cms(self.paths)
        synced_doc = json.loads(entity_path.read_text(encoding="utf-8"))
        synced_names = [fld["name"] for fld in synced_doc["Fields"]]
        self.assertIn("page_og_asset_fk", synced_names)
        self.assertEqual(self.db.deep_verify(), [])

    def test_c02_m11_factory_reset_lock_confirm_gate_and_tmp_preservation(self) -> None:
        app, client = self._make_app_client()
        headers = self._get_csrf_headers(client)

        # Missing confirm_reset checkbox must fail with 400
        resp_no_confirm = client.post("/system/reset/confirm", data={}, headers=headers)
        self.assertEqual(resp_no_confirm.status_code, 400)

        # Active operation lock must block factory_reset (409)
        with acquire_operation_lock(self.paths, "build"):
            resp_locked = client.post(
                "/system/reset/confirm",
                data={"confirm_reset": "yes"},
                headers=headers,
            )
            self.assertEqual(resp_locked.status_code, 409)

        # Valid confirmed reset preserves tmp/ directory
        marker = self.paths.tmp_dir / "preserve_check.txt"
        self.paths.tmp_dir.mkdir(parents=True, exist_ok=True)
        marker.write_text("keep-dir", encoding="utf-8")
        result = factory_reset(self.paths)
        self.assertEqual(result["verify_errors"], [])
        self.assertTrue(self.paths.tmp_dir.exists())
        self.assertIsNotNone(app)

    def test_h01_dns_rebinding_untrusted_host_rejected(self) -> None:
        _app, client = self._make_app_client()
        ok_resp = client.get("/health", headers={"Host": "127.0.0.1:5000"})
        self.assertEqual(ok_resp.status_code, 200)

        bad_resp = client.get("/health", headers={"Host": "evil.attacker.example:5000"})
        self.assertEqual(bad_resp.status_code, 400)

    def test_h02_m02_author_archive_excludes_drafts_uses_page_prefix_and_dedupes_slugs(self) -> None:
        author_one = self.db.add_record(
            "AuthorProfile",
            {"author_display_name": "Alex Rivera", "author_bio": "First Alex"},
        )
        author_two = self.db.add_record(
            "AuthorProfile",
            {"author_display_name": "Alex Rivera", "author_bio": "Second Alex"},
        )
        cat = self.db.load_records("Category")[0]
        self._create_page_with_body(
            {
                "page_title": "Secret Draft Post",
                "page_slug": "secret-draft",
                "page_type": "blog",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_author_uuid_fk": author_one["record_uuid"],
                "page_status": "draft",
            },
            body_markdown="Draft content",
        )
        self._create_page_with_body(
            {
                "page_title": "Published Static Page",
                "page_slug": "published-static",
                "page_type": "page",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_author_uuid_fk": author_one["record_uuid"],
                "page_status": "published",
            },
            body_markdown="Published page content",
        )
        self._create_page_with_body(
            {
                "page_title": "Second Author Post",
                "page_slug": "second-author-post",
                "page_type": "blog",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_author_uuid_fk": author_two["record_uuid"],
                "page_status": "published",
            },
            body_markdown="Second author content",
        )

        result = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(result["ok"])
        first_slug = "alex-rivera" if author_one["record_uuid"] < author_two["record_uuid"] else "alex-rivera-2"
        second_slug = "alex-rivera-2" if first_slug == "alex-rivera" else "alex-rivera"
        author_one_html = (self.paths.builds_dir / f"author/{first_slug}/index.html").read_text(encoding="utf-8")
        author_two_html = (self.paths.builds_dir / f"author/{second_slug}/index.html").read_text(encoding="utf-8")
        self.assertNotIn("Secret Draft Post", author_one_html)
        self.assertIn("page/uncategorized/published-static/index.html", author_one_html)
        self.assertIn("Second Author Post", author_two_html)

    def test_h03_h07_h08_prose_tokens_rfc822_rss_and_og_meta_tags(self) -> None:
        self.assertIn("&#123;&#123;", sanitize_html("<p>Use {{ USER_VAR }} in templates</p>"))

        from src.services.svc_entity_crud import EntityCRUDService
        EntityCRUDService(self.paths).set_site_config("base_url", "https://example.com")
        og_asset = self.db.add_record(
            "MediaAsset",
            {
                "asset_filename": "social_card.png",
                "asset_mime_type": "image/png",
                "asset_media_type": "image",
            },
        )
        (self.paths.assets_dir / "social_card.png").write_bytes(b"\x89PNG\r\n\x1a\n")

        cat = self.db.load_records("Category")[0]
        self._create_page_with_body(
            {
                "page_title": "Template Syntax Guide",
                "page_slug": "template-syntax-guide",
                "page_type": "blog",
                "page_excerpt": "Learn safe braces.",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_og_asset_fk": og_asset["record_uuid"],
                "page_status": "published",
            },
            body_markdown="Example token: {{ CUSTOM_TOKEN }} stays safe.",
        )

        result = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(result["ok"])
        post_html = (self.paths.builds_dir / "blog/uncategorized/template-syntax-guide/index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn('<link rel="canonical"', post_html)
        self.assertIn('type="application/rss+xml"', post_html)
        self.assertIn('<meta property="og:type" content="article">', post_html)
        self.assertIn("social_card.png", post_html)
        self.assertIn('<meta name="twitter:card" content="summary_large_image">', post_html)

        rss_xml = generate_rss_xml(
            "https://example.com",
            "IntegrityCMS",
            "Desc",
            [{"title": "Post", "url": "https://example.com/p/", "date": "2026-12-13T10:30:00Z"}],
        )
        pub_match = re.search(r"<pubDate>([^<]+)</pubDate>", rss_xml)
        self.assertIsNotNone(pub_match)
        parsed = email.utils.parsedate_to_datetime(pub_match.group(1))
        self.assertEqual(parsed.year, 2026)

    def test_h04_db_export_includes_site_master_and_content_bodies(self) -> None:
        _app, client = self._make_app_client()
        cat = self.db.load_records("Category")[0]
        self._create_page_with_body(
            {
                "page_title": "Export Body Test",
                "page_slug": "export-body-test",
                "page_type": "blog",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_status": "published",
            },
            body_markdown="Persisted markdown body",
        )
        headers = self._get_csrf_headers(client)
        resp = client.post("/system/export/db", data={}, headers=headers)
        self.assertEqual(resp.status_code, 200)
        raw_zip = resp.data
        resp.close()
        with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as archive:
            names = archive.namelist()
        self.assertTrue(any(name.startswith("site_master/") for name in names))
        self.assertTrue(any(name.startswith("content_bodies/") for name in names))

    def test_h05_brand_asset_seeding_is_idempotent(self) -> None:
        brand_file = self.paths.assets_dir / "branding" / "feed_img_dark.webp"
        self.assertTrue(brand_file.exists())
        sentinel = b"CUSTOM-USER-BRAND-BYTES"
        brand_file.write_bytes(sentinel)
        bootstrap_cms(self.paths)
        self.assertEqual(brand_file.read_bytes(), sentinel)

    def test_h06_m01_duplicate_slug_uniqueness_og_copy_and_inactive_category(self) -> None:
        _app, client = self._make_app_client()
        headers = self._get_csrf_headers(client)

        # M-01: Unchecked cat_active with hidden _cat_active_present=1 creates inactive category
        cat_resp = client.post(
            "/editorial/categories",
            data={
                "cat_name": "Inactive Archive",
                "cat_slug": "inactive-archive",
                "_cat_active_present": "1",
            },
            headers=headers,
        )
        self.assertIn(cat_resp.status_code, (200, 302))
        saved_cats = [rec for rec in self.db.load_records("Category") if rec.get("cat_slug") == "inactive-archive"]
        self.assertEqual(len(saved_cats), 1)
        self.assertFalse(saved_cats[0]["cat_active"])

        # H-06: Duplicate page twice yields unique slugs and preserves page_og_asset_fk
        og_asset = self.db.add_record(
            "MediaAsset",
            {"asset_filename": "og_dup.png", "asset_mime_type": "image/png", "asset_media_type": "image"},
        )
        default_cat = self.db.load_records("Category")[0]
        orig = self._create_page_with_body(
            {
                "page_title": "Original Article",
                "page_slug": "original-article",
                "page_type": "blog",
                "page_cat_uuid_fk": default_cat["record_uuid"],
                "page_og_asset_fk": og_asset["record_uuid"],
                "page_status": "published",
            },
            body_markdown="Original body",
        )
        first_dup = client.post(
            f"/editorial/duplicate/{orig['record_uuid']}",
            data={},
            headers=headers,
        )
        second_dup = client.post(
            f"/editorial/duplicate/{orig['record_uuid']}",
            data={},
            headers=headers,
        )
        self.assertIn(first_dup.status_code, (200, 302))
        self.assertIn(second_dup.status_code, (200, 302))
        all_pages = self.db.load_records("PageRecord")
        slugs = [rec["page_slug"] for rec in all_pages]
        self.assertEqual(len(slugs), len(set(slugs)))
        copies = [rec for rec in all_pages if rec["page_slug"].startswith("original-article-copy")]
        self.assertEqual(len(copies), 2)
        self.assertTrue(all(rec.get("page_og_asset_fk") == og_asset["record_uuid"] for rec in copies))

    def test_h09_m05_m14_incremental_prune_pages_only_home_and_secret_scrub(self) -> None:
        cat = self.db.load_records("Category")[0]
        page_rec = self._create_page_with_body(
            {
                "page_title": "Ephemeral Post",
                "page_slug": "ephemeral-post",
                "page_type": "blog",
                "page_cat_uuid_fk": cat["record_uuid"],
                "page_status": "published",
            },
            body_markdown="Temporary content",
        )
        self.db.add_record(
            "ProjectShowcase",
            {
                "project_title": "Showcase Should Not Leak To Zone 3",
                "project_slug": "showcase-leak-check",
            },
        )
        # Create dotfile and symlink inside assets/ to verify incremental skip
        (self.paths.assets_dir / ".hidden_secret").write_text("hidden", encoding="utf-8")
        symlink_path = self.paths.assets_dir / "link_outside.txt"
        symlink_path.symlink_to(self.paths.site_master_dir)

        builder = StaticSiteBuilder(self.paths)
        first_build = builder.build(clean=True)
        self.assertTrue(first_build["ok"])
        ephemeral_html = self.paths.builds_dir / "blog/uncategorized/ephemeral-post/index.html"
        self.assertTrue(ephemeral_html.exists())

        # M-05: Home Zone 3 must not include ProjectShowcase titles
        home_html = (self.paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("Showcase Should Not Leak To Zone 3", home_html)

        # H-09: Delete page and run incremental build -> stale HTML pruned, dotfiles/symlinks skipped
        self.db.delete_record("PageRecord", page_rec["record_uuid"])
        second_build = builder.build(clean=False)
        self.assertTrue(second_build["ok"])
        self.assertFalse(ephemeral_html.exists())
        self.assertFalse((self.paths.builds_dir / "assets/.hidden_secret").exists())
        self.assertFalse((self.paths.builds_dir / "assets/link_outside.txt").exists())

        # M-14: Secret scrubber redacts vault secrets from emitted HTML/XML/JSON
        fake_secret = "SUPER_SECRET_CLOUDFLARE_TOKEN_987654321"
        with mock.patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": fake_secret}):
            sample_dir = self.project_root / "scrub_test"
            sample_dir.mkdir(parents=True, exist_ok=True)
            sample_file = sample_dir / "leak.html"
            sample_file.write_text(f"<p>Leak: {fake_secret}</p>", encoding="utf-8")
            count = _scrub_emitted_secrets(sample_dir)
            self.assertEqual(count, 1)
            self.assertNotIn(fake_secret, sample_file.read_text(encoding="utf-8"))
            self.assertIn("[REDACTED]", sample_file.read_text(encoding="utf-8"))

    def test_h10_cms_run_refuses_debug_on_non_loopback_host(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(self.repo_root / "cms_run.py"), "--host", "0.0.0.0", "--debug"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()

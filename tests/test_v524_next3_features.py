# Domains: [global, python, data_bejson, branding, libraries_105]
"""V524 / PKG192 tests for the next 3 Tier-1 planned features:
- #8: Unused Media & Orphaned Content Body Garbage Collector (service, /media/gc, CLI media gc)
- #7: Slot Cloning & Cross-Slot Content Migration (service, /sites/clone, CLI sites list|clone)
- #5: Client-Side Static Full-Text Search Index (dom_seo_generator, search-index.json, becss-site.js)
"""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from tests._test_helpers import stage_resources
from pathlib import Path
from PIL import Image

from src.domain.dom_seo_generator import generate_search_index_json
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_media import MediaService
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_site_registry import SiteRegistryService
from src.web.app import create_app

REPO_ROOT = Path(__file__).resolve().parents[1]
def _valid_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color=(222, 38, 38)).save(buf, format="PNG")
    return buf.getvalue()


PNG_1X1 = _valid_png_bytes()


def _make_isolated_root() -> Path:
    tmp_root = Path(tempfile.mkdtemp(prefix="icms_v524_"))
    stage_resources(REPO_ROOT, tmp_root)
    return tmp_root


def _csrf_token(client, page_url: str = "/media") -> str:
    resp = client.get(page_url)
    match = re.search(r'name="_csrf_token"\s+value="([^"]+)"', resp.get_data(as_text=True))
    assert match is not None, f"Missing csrf_token on {page_url}"
    return match.group(1)


class TestV524MediaOrphanGC(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_root = _make_isolated_root()
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)
        self.media_svc = MediaService(self.paths)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def test_audit_and_gc_orphans_service(self) -> None:
        # Plant an unregistered asset, an orphaned content body, and an orphaned thumbnail
        unreg_file = self.paths.assets_dir / "content" / "stray_upload.png"
        unreg_file.parent.mkdir(parents=True, exist_ok=True)
        unreg_file.write_bytes(PNG_1X1)

        orphan_body = self.paths.content_bodies_dir / "00000000-0000-4000-8000-999999999999.105a.bejson"
        orphan_body.write_text("{}", encoding="utf-8")

        orphan_thumb = self.paths.thumbs_dir / "deleted__gone.png_thumb.webp"
        orphan_thumb.parent.mkdir(parents=True, exist_ok=True)
        orphan_thumb.write_bytes(b"RIFF0000WEBP")

        # Upload a real unreferenced content asset to verify unused_records toggle
        uploaded = self.media_svc.upload_bytes("unused_photo.png", PNG_1X1, domain="content", role="unassigned")
        unused_filename = uploaded["asset"]["asset_filename"]

        audit = self.media_svc.audit_orphaned_storage()
        self.assertIn("content/stray_upload.png", audit["unregistered_files"])
        self.assertIn(orphan_body.name, audit["orphaned_bodies"])
        self.assertIn(orphan_thumb.name, audit["orphaned_thumbs"])
        self.assertIn(unused_filename, audit["unused_records"])
        self.assertGreater(audit["reclaimable_bytes"], 0)

        # Dry run must not delete anything
        dry_report = self.media_svc.garbage_collect_orphans(dry_run=True, remove_unused_records=True)
        self.assertTrue(dry_report["dry_run"])
        self.assertGreaterEqual(dry_report["total_removed"], 4)
        self.assertTrue(unreg_file.exists())
        self.assertTrue(orphan_body.exists())
        self.assertTrue(orphan_thumb.exists())

        # Live GC without unused_records keeps the registered MediaAsset row
        live_report = self.media_svc.garbage_collect_orphans(remove_unused_records=False)
        self.assertFalse(live_report["dry_run"])
        self.assertFalse(unreg_file.exists())
        self.assertFalse(orphan_body.exists())
        self.assertFalse(orphan_thumb.exists())
        self.assertEqual(live_report["removed_unused_records"], [])

        # Live GC with unused_records removes the unreferenced content record
        prune_report = self.media_svc.garbage_collect_orphans(remove_unused_records=True)
        self.assertIn(unused_filename, prune_report["removed_unused_records"])

    def test_media_gc_route_and_cli(self) -> None:
        orphan_body = self.paths.content_bodies_dir / "11111111-1111-4111-8111-111111111111.105a.bejson"
        orphan_body.write_text("{}", encoding="utf-8")

        app = create_app(self.paths)
        client = app.test_client()
        token = _csrf_token(client)

        page_resp = client.get("/media")
        self.assertEqual(page_resp.status_code, 200)
        self.assertIn(b"/media/gc", page_resp.data)
        self.assertIn(b"Orphaned bodies: 1", page_resp.data)

        gc_resp = client.post("/media/gc", data={"_csrf_token": token}, follow_redirects=False)
        self.assertEqual(gc_resp.status_code, 302)
        self.assertFalse(orphan_body.exists())

        # CLI dry-run smoke
        cli_proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "cms_cli.py"), "--root", str(self.tmp_root), "media", "gc", "--dry-run"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(cli_proc.returncode, 0, cli_proc.stderr)
        cli_payload = json.loads(cli_proc.stdout)
        self.assertTrue(cli_payload["ok"])
        self.assertTrue(cli_payload["gc"]["dry_run"])


class TestV524SlotCloning(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_root = _make_isolated_root()
        self.base_paths = CMSPaths.from_root(self.tmp_root)
        self.registry = SiteRegistryService(self.base_paths)
        self.registry.bootstrap_registry()
        self.slot1_paths = self.registry.resolve_slot_paths("internal1")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def test_clone_slot_service_overwrite_guard_and_content_parity(self) -> None:
        crud1 = EntityCRUDService(self.slot1_paths)
        created = crud1.create_record(
            "PageRecord",
            {
                "page_title": "Clone Source Page",
                "page_slug": "clone-source-page",
                "page_type": "blog",
                "page_status": "published",
                "page_excerpt": "Migrated from internal1",
            },
            body_markdown="Hello from **internal1**.",
        )

        # Clone internal1 -> internal2
        result = self.registry.clone_slot("internal1", "internal2", overwrite=False)
        self.assertEqual(result["source_slot"], "internal1")
        self.assertEqual(result["target_slot"], "internal2")
        self.assertGreater(result["files_copied"], 0)
        self.assertEqual(result["verify_errors"], 0)

        # Verify cloned page + content body exist in internal2
        slot2_paths = self.registry.resolve_slot_paths("internal2")
        crud2 = EntityCRUDService(slot2_paths)
        cloned_page = crud2.get_record("PageRecord", created["record_uuid"])
        self.assertIsNotNone(cloned_page)
        self.assertEqual(cloned_page["page_title"], "Clone Source Page")
        cloned_body = crud2.read_body(created["record_uuid"])
        self.assertIn("internal1", cloned_body.get("body_markdown", ""))

        # Second clone without overwrite must fail
        with self.assertRaises(ValueError):
            self.registry.clone_slot("internal1", "internal2", overwrite=False)

        # Same source and target must fail
        with self.assertRaises(ValueError):
            self.registry.clone_slot("internal1", "internal1", overwrite=True)

        # Overwrite=True succeeds
        result_overwrite = self.registry.clone_slot("internal1", "internal2", overwrite=True)
        self.assertTrue(result_overwrite["overwrite"])

    def test_sites_clone_route_and_cli(self) -> None:
        app = create_app(self.slot1_paths)
        client = app.test_client()
        token = _csrf_token(client)

        sites_resp = client.get("/sites")
        self.assertEqual(sites_resp.status_code, 200)
        self.assertIn(b"/sites/clone", sites_resp.data)

        clone_resp = client.post(
            "/sites/clone",
            data={"_csrf_token": token, "source_slot": "internal1", "target_slot": "internal3"},
            follow_redirects=False,
        )
        self.assertEqual(clone_resp.status_code, 302)
        slot3_paths = self.registry.resolve_slot_paths("internal3")
        self.assertTrue(slot3_paths.manifest_path.exists())

        # CLI sites list & sites clone
        list_proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "cms_cli.py"), "--root", str(self.tmp_root), "sites", "list", "--mode", "internal"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(list_proc.returncode, 0, list_proc.stderr)
        list_payload = json.loads(list_proc.stdout)
        self.assertTrue(list_payload["ok"])
        self.assertEqual(len(list_payload["slots"]), 5)

        clone_proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "cms_cli.py"), "--root", str(self.tmp_root), "sites", "clone", "internal1", "internal4"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(clone_proc.returncode, 0, clone_proc.stderr)
        clone_payload = json.loads(clone_proc.stdout)
        self.assertTrue(clone_payload["ok"])
        self.assertEqual(clone_payload["target_slot"], "internal4")


class TestV524StaticSearchIndex(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_root = _make_isolated_root()
        self.paths = CMSPaths.from_root(self.tmp_root)
        bootstrap_cms(self.paths)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def test_generate_search_index_json_sanitizes_and_dedups(self) -> None:
        raw = generate_search_index_json(
            [
                {
                    "title": "<b>Alpha</b> Guide",
                    "url": "/blog/general/alpha/index.html",
                    "type": "blog",
                    "category": "General",
                    "summary": "<script>alert(1)</script>Fast static search",
                    "date": "2026-12-27",
                    "tags": ["blog", "General"],
                },
                {
                    "title": "Duplicate URL",
                    "url": "blog/general/alpha/index.html",
                    "type": "blog",
                },
            ],
            site_title="Test Site",
        )
        parsed = json.loads(raw)
        self.assertEqual(parsed["schema"], "integritycms-search-v1")
        self.assertEqual(parsed["count"], 1)
        self.assertEqual(parsed["items"][0]["title"], "Alpha Guide")
        self.assertNotIn("<script>", parsed["items"][0]["summary"])
        self.assertEqual(parsed["items"][0]["url"], "blog/general/alpha/index.html")

    def test_build_emits_search_index_without_draft_leakage(self) -> None:
        crud = EntityCRUDService(self.paths)
        crud.create_record(
            "PageRecord",
            {
                "page_title": "Published Searchable Post",
                "page_slug": "published-searchable-post",
                "page_type": "blog",
                "page_status": "published",
                "page_excerpt": "Indexed excerpt token",
            },
            body_markdown="Published body.",
        )
        crud.create_record(
            "PageRecord",
            {
                "page_title": "Secret Draft Post",
                "page_slug": "secret-draft-post",
                "page_type": "blog",
                "page_status": "draft",
                "page_excerpt": "Must never appear in search-index.json",
            },
            body_markdown="Draft body.",
        )

        result = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(result["ok"], result)

        index_path = self.paths.builds_dir / "search-index.json"
        self.assertTrue(index_path.is_file())
        payload = json.loads(index_path.read_text(encoding="utf-8"))
        titles = [item["title"] for item in payload["items"]]
        self.assertIn("Published Searchable Post", titles)
        self.assertNotIn("Secret Draft Post", titles)

        # Verify frontend script and stylesheet include search modal wiring
        js_text = (self.paths.builds_dir / "becss-site.js").read_text(encoding="utf-8")
        css_text = (self.paths.builds_dir / "style.css").read_text(encoding="utf-8")
        self.assertIn("initSiteSearch", js_text)
        self.assertIn("search-index.json", js_text)
        self.assertIn(".becss-search-modal", css_text)


if __name__ == "__main__":
    unittest.main()

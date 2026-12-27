"""Regression tests for V522 / PKG190 red-team audit remediation (RT-01..RT-07)."""
from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_imgbb import _post_imgbb_payload
from src.services.svc_lifecycle import bootstrap_cms
from src.web.app import create_app


def _csrf_token(client) -> str:
    with client.session_transaction() as sess:
        tok = sess.get("_cms_csrf_token")
        if not tok:
            tok = "v522-test-csrf-token"
            sess["_cms_csrf_token"] = tok
        return tok


class TestV522RedTeamRemediation(unittest.TestCase):
    def test_rt02_md2html_rejects_non_string_and_oversized_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = CMSPaths(Path(tmp_dir)); bootstrap_cms(paths); app = create_app(paths)
            client = app.test_client()
            tok = _csrf_token(client)
            headers = {"X-CSRF-Token": tok}

            resp_list = client.post("/editorial/api/md2html", json=["not", "a", "dict"], headers=headers)
            self.assertEqual(resp_list.status_code, 400)

            resp_int = client.post("/editorial/api/md2html", json={"markdown": 12345}, headers=headers)
            self.assertEqual(resp_int.status_code, 400)

            resp_big = client.post("/editorial/api/md2html", json={"markdown": "a" * 512_001}, headers=headers)
            self.assertEqual(resp_big.status_code, 413)

            resp_ok = client.post("/editorial/api/md2html", json={"markdown": "**safe**"}, headers=headers)
            self.assertEqual(resp_ok.status_code, 200)
            self.assertIn("<strong>safe</strong>", resp_ok.get_json()["html"])

    def test_rt03_blocks_cross_taxonomy_category_hijack_and_parent_pollution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = CMSPaths(Path(tmp_dir)); bootstrap_cms(paths); app = create_app(paths)
            crud = EntityCRUDService(paths)
            video_cat = crud.create_record(
                "Category",
                {
                    "cat_name": "Video Only",
                    "cat_slug": "video-only",
                    "cat_archetype_id": "video_hub",
                    "cat_order": 1,
                    "cat_active": True,
                },
            )
            client = app.test_client()
            tok = _csrf_token(client)

            # Cannot attach editorial category under a video_hub parent
            resp_parent = client.post(
                "/editorial/api/categories",
                data={"_csrf_token": tok, "cat_name": "Child Attempt", "cat_parent_uuid_fk": video_cat["record_uuid"]},
            )
            self.assertEqual(resp_parent.status_code, 400)

            # Cannot hijack/edit a video_hub category via editorial API
            resp_hijack = client.post(
                f"/editorial/api/categories/{video_cat['record_uuid']}",
                data={"_csrf_token": tok, "cat_name": "Hijacked"},
            )
            self.assertEqual(resp_hijack.status_code, 404)
            still_video = crud.get_record("Category", video_cat["record_uuid"])
            self.assertEqual(still_video["cat_archetype_id"], "video_hub")

    def test_rt03_rt07_editorial_delete_blocks_non_editorial_category(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = CMSPaths(Path(tmp_dir)); bootstrap_cms(paths); app = create_app(paths)
            crud = EntityCRUDService(paths)
            doc_cat = crud.create_record(
                "Category",
                {
                    "cat_name": "Docs Only",
                    "cat_slug": "docs-only",
                    "cat_archetype_id": "documentation",
                    "cat_order": 1,
                    "cat_active": True,
                },
            )
            client = app.test_client()
            tok = _csrf_token(client)
            resp = client.post(f"/editorial/categories/delete/{doc_cat['record_uuid']}", data={"_csrf_token": tok})
            self.assertEqual(resp.status_code, 302)
            self.assertIsNotNone(crud.get_record("Category", doc_cat["record_uuid"]))

    def test_rt04_caps_cat_slug_and_author_links_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = CMSPaths(Path(tmp_dir)); bootstrap_cms(paths); app = create_app(paths)
            client = app.test_client()
            tok = _csrf_token(client)

            long_slug = "a" * 250
            resp_cat = client.post(
                "/editorial/api/categories",
                data={"_csrf_token": tok, "cat_name": "Bounded Cat", "cat_slug": long_slug},
            )
            self.assertEqual(resp_cat.status_code, 201)
            self.assertLessEqual(len(resp_cat.get_json()["category"]["cat_slug"]), 120)

            resp_auth = client.post(
                "/editorial/api/authors",
                data={"_csrf_token": tok, "author_display_name": "Bounded Author", "author_links_text": "https://example.com\n" * 500},
            )
            self.assertEqual(resp_auth.status_code, 201)

    def test_rt06_imgbb_rejects_response_over_2mib(self) -> None:
        class _OversizedResp(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        oversized = _OversizedResp(b"x" * (2 * 1024 * 1024 + 5))
        with mock.patch("src.services.svc_imgbb._open_imgbb_request", return_value=oversized):
            with self.assertRaises(ValueError) as ctx:
                _post_imgbb_payload("YWJj", api_key="test-key", name="img", expiration=0, timeout=5)
            self.assertIn("2 MiB", str(ctx.exception))

    def test_rt01_vendored_libraries_105_has_no_orphaned_secureenv_template(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        orphan = repo_root / "src/lib/libraries_105/Lib_PY/AI_Core/templates/secureenv_file.template.json"
        self.assertFalse(orphan.exists())


if __name__ == "__main__":
    unittest.main()

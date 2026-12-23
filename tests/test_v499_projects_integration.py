"""
V499 / PKG167 Regression Gate: Projects Integration Remediation + Copy Clone Repo Command.
Verifies:
1. project_status lifecycle (published/draft/archived) across service, admin UI, build, media, and widgets.
2. Headless CLI parity (`cms_cli.py projects ...` and `cms_cli.py pages ... --project`).
3. Homepage `featured_projects` widget and `project_select` dropdown in `/home-editor`.
4. Relational `doc_project_uuid_fk` and `bulletin_project_uuid_fk` links on project hubs + sitemap `<lastmod>`.
5. CSP-safe Copy Clone Repo Command button in project banners, GitHub widgets, and `becss-site.js`.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest import mock

import cms_cli
from src.domain.dom_home_widgets import HOME_WIDGET_REGISTRY
from src.domain.dom_projects import (
    build_git_clone_command,
    is_project_published,
    normalize_project_status,
    render_clone_repo_bar,
    render_github_repo_widget,
)
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms
from src.services.svc_projects import ProjectService
from src.services.svc_site_builder import StaticSiteBuilder
from src.web.app import create_app
from tests._test_env_guard import scrub_admin_token_env


class TestV499ProjectsIntegration(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmpdir = tempfile.TemporaryDirectory()
        self.work_root = Path(self.tmpdir.name)
        shutil.copytree(self.project_root / "resources", self.work_root / "resources")
        self.paths = CMSPaths.from_root(self.work_root)
        bootstrap_cms(self.paths, force_recreate=True)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _run_cli(self, *args: str) -> tuple[int, dict]:
        buf = StringIO()
        with mock.patch("sys.stdout", buf):
            code = cms_cli.main(["--root", str(self.work_root), *args])
        return code, json.loads(buf.getvalue())

    def test_project_status_lifecycle_filters_build_media_and_widgets(self) -> None:
        svc = ProjectService(self.paths)
        crud = EntityCRUDService(self.paths)
        crud.set_site_configs(
            {
                "base_url": "https://example.org",
                "home_mid_left_widget_type": "featured_projects",
                "home_mid_left_widget_config": json.dumps({"heading": "Active Builds", "max_items": "6"}),
            },
            group="home_layout",
        )

        pub = svc.create_project(
            title="Public Engine",
            slug="public-engine",
            github_url="https://github.com/boehnenelton/public-engine",
            project_status="published",
        )
        draft = svc.create_project(
            title="Secret Draft",
            slug="secret-draft",
            github_url="https://github.com/boehnenelton/secret-draft",
            project_status="draft",
        )
        archived = svc.create_project(
            title="Retired Tool",
            slug="retired-tool",
            project_status="archived",
        )
        self.assertTrue(is_project_published(pub))
        self.assertFalse(is_project_published(draft))
        self.assertFalse(is_project_published(archived))
        self.assertEqual(normalize_project_status("UNKNOWN"), "published")

        # Upload media to draft project to ensure it is NOT copied into public build
        svc.upload_project_media(
            project_uuid=draft["record_uuid"],
            slot_key="project_readme_file",
            original_name="draft-banner.md",
            raw_bytes=b"# Draft media\n",
        )

        res = StaticSiteBuilder(self.paths).build(clean=True)
        self.assertTrue(res["ok"], res)

        projects_index = (self.paths.builds_dir / "projects/index.html").read_text(encoding="utf-8")
        self.assertIn("Public Engine", projects_index)
        self.assertNotIn("Secret Draft", projects_index)
        self.assertNotIn("Retired Tool", projects_index)
        self.assertTrue((self.paths.builds_dir / "projects/public-engine/index.html").is_file())
        self.assertFalse((self.paths.builds_dir / "projects/secret-draft/index.html").exists())
        self.assertFalse((self.paths.builds_dir / "projects/secret-draft/media").exists())

        home_html = (self.paths.builds_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("Active Builds", home_html)
        self.assertIn("Public Engine", home_html)
        self.assertNotIn("Secret Draft", home_html)

    def test_cli_projects_crud_and_pages_project_binding(self) -> None:
        code, created = self._run_cli(
            "projects",
            "create",
            "--title",
            "CLI Project",
            "--slug",
            "cli-project",
            "--repo",
            "https://github.com/boehnenelton/cli-project",
            "--status",
            "draft",
        )
        self.assertEqual(code, 0)
        proj_uuid = created["project"]["record_uuid"]
        self.assertEqual(created["project"]["project_status"], "draft")

        code, listed = self._run_cli("projects", "list", "--status", "draft")
        self.assertEqual(code, 0)
        self.assertEqual(listed["count"], 1)

        code, updated = self._run_cli("projects", "update", "cli-project", "--status", "published")
        self.assertEqual(code, 0)
        self.assertEqual(updated["project"]["project_status"], "published")

        code, page_res = self._run_cli(
            "pages",
            "create",
            "--title",
            "CLI Linked Post",
            "--status",
            "published",
            "--project",
            "cli-project",
        )
        self.assertEqual(code, 0)
        self.assertEqual(page_res["page"]["page_project_uuid_fk"], proj_uuid)

        code, clear_res = self._run_cli("pages", "update", page_res["page"]["record_uuid"], "--project", "")
        self.assertEqual(code, 0)
        self.assertIsNone(clear_res["page"]["page_project_uuid_fk"])

        code, del_refuse = self._run_cli("projects", "delete", "cli-project")
        self.assertEqual(code, 2)
        self.assertFalse(del_refuse["ok"])

        code, del_ok = self._run_cli("projects", "delete", "cli-project", "--confirm")
        self.assertEqual(code, 0)
        self.assertEqual(del_ok["deleted_uuid"], proj_uuid)

    def test_relational_docs_bulletins_sitemap_lastmod_and_home_editor_dropdown(self) -> None:
        app = create_app(self.paths)
        app.config["TESTING"] = True
        client = app.test_client()
        client.get("/")
        with client.session_transaction() as sess:
            csrf_tok = sess.get("_cms_csrf_token", "")
        headers = {"Origin": "http://localhost", "X-CSRF-Token": csrf_tok}

        active_paths = app.config["CMS_PATHS"]
        svc = ProjectService(active_paths)
        crud = EntityCRUDService(active_paths)
        crud.set_site_configs(
            {
                "base_url": "https://example.org",
                "home_top_widget_type": "project_bulletin_feed",
                "home_top_widget_config": json.dumps({"heading": "Updates", "project_slug": "rel-hub", "limit": "5"}),
            },
            group="home_layout",
        )
        proj = svc.create_project(
            title="Relational Hub",
            slug="rel-hub",
            github_url="https://github.com/boehnenelton/rel-hub",
            project_status="published",
        )
        svc.upsert_sub_page(
            project_uuid=proj["record_uuid"],
            title="Architecture",
            sub_slug="architecture",
            order=1,
            body_md="Architecture notes.",
        )

        # Verify /home-editor renders a <select> dropdown for project_slug
        self.assertIn("featured_projects", HOME_WIDGET_REGISTRY)
        editor_html = client.get("/home-editor").get_data(as_text=True)
        self.assertIn('<select name="home_top__project_slug">', editor_html)
        self.assertIn("Relational Hub (rel-hub)", editor_html)

        # Create relational DocumentRecord linked via doc_project_uuid_fk
        resp_doc = client.post(
            "/docs-admin/new",
            data={
                "doc_source_mode": "import",
                "doc_title": "Rel Hub Spec",
                "doc_status": "published",
                "doc_project_uuid_fk": proj["record_uuid"],
                "body_markdown": "# Spec\nDetails.",
            },
            headers=headers,
            follow_redirects=True,
        )
        self.assertEqual(resp_doc.status_code, 200)

        # Create relational BulletinRecord linked via bulletin_project_uuid_fk
        resp_bul = client.post(
            "/bulletins/new",
            data={
                "bulletin_title": "Rel Hub v1.0 Released",
                "bulletin_body": "Initial release announcement.",
                "bulletin_status": "published",
                "bulletin_project_uuid_fk": proj["record_uuid"],
            },
            headers=headers,
            follow_redirects=True,
        )
        self.assertEqual(resp_bul.status_code, 200)

        build_res = StaticSiteBuilder(active_paths).build(clean=True)
        self.assertTrue(build_res["ok"], build_res)

        hub_html = (active_paths.builds_dir / "projects/rel-hub/index.html").read_text(encoding="utf-8")
        self.assertIn("Rel Hub Spec", hub_html)
        self.assertIn("Rel Hub v1.0 Released", hub_html)
        self.assertIn('data-copy-text="git clone https://github.com/boehnenelton/rel-hub.git"', hub_html)
        self.assertIn("becss-copy-clone-btn", hub_html)

        sitemap_xml = (active_paths.builds_dir / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("<loc>https://example.org/projects/rel-hub/index.html</loc>\n    <lastmod>", sitemap_xml)
        self.assertIn("<loc>https://example.org/projects/rel-hub/architecture.html</loc>\n    <lastmod>", sitemap_xml)

    def test_copy_clone_repo_command_helper_widget_and_js_hook(self) -> None:
        self.assertEqual(
            build_git_clone_command("https://github.com/boehnenelton/IntegrityCMS"),
            "git clone https://github.com/boehnenelton/IntegrityCMS.git",
        )
        self.assertEqual(
            build_git_clone_command("https://github.com/boehnenelton/IntegrityCMS.git"),
            "git clone https://github.com/boehnenelton/IntegrityCMS.git",
        )
        self.assertEqual(build_git_clone_command(""), "")
        self.assertEqual(render_clone_repo_bar(""), "")

        bar_html = render_clone_repo_bar("https://github.com/boehnenelton/IntegrityCMS")
        self.assertIn('data-copy-text="git clone https://github.com/boehnenelton/IntegrityCMS.git"', bar_html)
        self.assertNotIn("onclick=", bar_html.lower())
        self.assertNotIn("style=", bar_html.lower())

        widget_html = render_github_repo_widget("https://github.com/boehnenelton/IntegrityCMS", {"stars": 5})
        self.assertIn("becss-copy-clone-btn", widget_html)
        self.assertIn("git clone https://github.com/boehnenelton/IntegrityCMS.git", widget_html)

        js_src = (self.project_root / "resources/scripts/becss-site.js").read_text(encoding="utf-8")
        self.assertIn("function initCopyButtons()", js_src)
        self.assertIn("data-copy-text", js_src)


if __name__ == "__main__":
    unittest.main()

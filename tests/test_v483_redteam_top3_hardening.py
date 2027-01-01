"""
V483 Hostile Red-Team Audit Remediation Suite (Top 3 Weakest Points):
1. HTML Sanitizer DOM breakout, unclosed tag bleeding, duplicate attribute smuggling,
   and reserved CMS ID clobbering (src/domain/dom_security.py).
2. Editorial write-path validation, unsanitized /editorial/api/md2html, slug lock,
   dangling home_article_page_uuid detach on delete, and import-html author label
   (src/web/blueprints/bp_editorial.py).
3. Write-time URL/zone/FK guards on /nav, /social, /ads (src/web/blueprints/bp_dashboard.py)
   and atomic canonical GitHub import with Category FK validation (src/services/svc_github.py).
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import unittest
from tests._test_helpers import stage_bootstrapped_cms_slot, stage_resources
from pathlib import Path

from src.domain.dom_projects import parse_project_meta
from src.domain.dom_security import sanitize_html
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_github import GitHubPortfolioService
from src.services.svc_lifecycle import bootstrap_cms
from src.web.app import create_app


class TestV483RedTeamTop3Hardening(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="icms_v483_redteam_")
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        self.paths = stage_bootstrapped_cms_slot(self.project_root, self.tmp_root)
        self.crud = EntityCRUDService(self.paths)
        self.app = create_app(self.paths)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _csrf(self, path: str = "/editorial") -> str:
        res = self.client.get(path)
        self.assertEqual(res.status_code, 200)
        match = re.search(r'name="_csrf_token" value="([^"]+)"', res.get_data(as_text=True))
        self.assertIsNotNone(match)
        return match.group(1)

    def test_wp1_html_sanitizer_tag_balancing_dedup_and_dom_clobber_guard(self) -> None:
        # 1. Stray closing tags cannot break out of host containers
        self.assertEqual(sanitize_html("</div></div><p>safe</p></div>"), "<p>safe</p>")

        # 2. Unclosed tags are auto-closed in LIFO order
        self.assertEqual(
            sanitize_html('<table><tr><td>cell'),
            '<div class="becss-table-wrap"><table><tr><td>cell</td></tr></table></div>',
        )
        self.assertEqual(
            sanitize_html('<a href="https://example.com">unclosed'),
            '<a href="https://example.com">unclosed</a>',
        )

        # 3. Mismatched inner tags unwind cleanly
        self.assertEqual(sanitize_html("<div><p>hello</div>"), "<div><p>hello</p></div>")

        # 4. Duplicate attributes are deduplicated (first-seen wins)
        deduped = sanitize_html('<a href="https://good.example" href="javascript:alert(1)">link</a>')
        self.assertEqual(deduped.count("href="), 1)
        self.assertIn('href="https://good.example"', deduped)

        # 5. Reserved CMS DOM IDs are stripped while benign IDs remain
        clobber = sanitize_html('<div id="becss-drawer"><p id="ICMS-root"><span id="intro-1">ok</span></p></div>')
        self.assertNotIn("becss-drawer", clobber)
        self.assertNotIn("ICMS-root", clobber)
        self.assertIn('id="intro-1"', clobber)

    def test_wp2_editorial_sanitized_md2html_validation_and_home_article_detach(self) -> None:
        csrf_tok = self._csrf("/editorial")

        # 1. /editorial/api/md2html must strip executable HTML/XSS
        md_res = self.client.post(
            "/editorial/api/md2html",
            json={"markdown": '# Hello\n\n<script>alert("xss")</script><img src="x" onerror="alert(1)">'},
            headers={"X-CSRF-Token": csrf_tok},
        )
        self.assertEqual(md_res.status_code, 200)
        rendered = md_res.get_json()["html"]
        self.assertNotIn("<script", rendered)
        self.assertNotIn("onerror=", rendered)

        # 2. /editorial/new rejects invalid template key and bogus FK
        bad_tpl = self.client.post(
            "/editorial/new",
            data={
                "_csrf_token": csrf_tok,
                "page_title": "Bad Template",
                "page_type": "blog",
                "page_status": "published",
                "page_template_key": "../../etc/passwd",
            },
            follow_redirects=True,
        )
        self.assertEqual(bad_tpl.status_code, 200)
        self.assertIn("Disallowed or unknown template", bad_tpl.get_data(as_text=True))

        bad_fk = self.client.post(
            "/editorial/new",
            data={
                "_csrf_token": csrf_tok,
                "page_title": "Bad FK",
                "page_type": "blog",
                "page_status": "published",
                "page_template_key": "scaffold_blog_post.html",
                "page_author_uuid_fk": "00000000-0000-4000-8000-00000000dead",
            },
            follow_redirects=True,
        )
        self.assertEqual(bad_fk.status_code, 200)
        self.assertIn("Selected author does not exist", bad_fk.get_data(as_text=True))

        # 3. Deleting a page selected as Homepage Article clears SiteConfig cleanly
        author = self.crud.create_record("AuthorProfile", {"author_display_name": "Grace Hopper", "author_bio": ""})
        page = self.crud.create_record(
            "PageRecord",
            {
                "page_title": "Home Article",
                "page_slug": "home-article",
                "page_type": "blog",
                "page_status": "published",
                "page_author_uuid_fk": author["record_uuid"],
            },
        )
        self.crud.set_site_configs(
            {"home_custom_section_mode": "article", "home_article_page_uuid": page["record_uuid"]},
            group="home_layout",
        )
        del_res = self.client.post(
            f"/editorial/delete/{page['record_uuid']}",
            data={"_csrf_token": csrf_tok},
            follow_redirects=True,
        )
        self.assertEqual(del_res.status_code, 200)
        cfg_after = self.crud.get_site_config_map()
        self.assertEqual(cfg_after.get("home_article_page_uuid"), "")
        self.assertEqual(cfg_after.get("home_custom_section_mode"), "disabled")

        # 4. /editorial/import-html renders author_display_name instead of raw UUID
        imp_res = self.client.get("/editorial/import-html")
        self.assertEqual(imp_res.status_code, 200)
        self.assertIn("Grace Hopper", imp_res.get_data(as_text=True))

    def test_wp3_dashboard_url_fk_guards_and_github_canonical_import(self) -> None:
        csrf_tok = self._csrf("/nav")

        # 1. /nav rejects javascript: URL
        nav_bad = self.client.post(
            "/nav",
            data={
                "_csrf_token": csrf_tok,
                "nav_display_label": "Bad Link",
                "nav_target_url": "javascript:alert(1)",
                "nav_zone": "header",
            },
            follow_redirects=True,
        )
        self.assertEqual(nav_bad.status_code, 200)
        self.assertFalse(any(r.get("nav_display_label") == "Bad Link" for r in self.crud.list_records("NavLink")))

        # 2. /social rejects relative/javascript URLs
        soc_bad = self.client.post(
            "/social",
            data={
                "_csrf_token": csrf_tok,
                "social_platform_name": "Evil",
                "social_target_url": "javascript:alert(2)",
            },
            follow_redirects=True,
        )
        self.assertEqual(soc_bad.status_code, 200)
        self.assertFalse(any(r.get("social_platform_name") == "Evil" for r in self.crud.list_records("SocialLink")))

        # 3. /ads rejects bogus banner FK
        ad_bad = self.client.post(
            "/ads",
            data={
                "_csrf_token": csrf_tok,
                "ad_name": "Bad Ad",
                "ad_target_url": "https://example.com",
                "ad_banner_asset_fk": "00000000-0000-4000-8000-00000000dead",
                "ad_zone": "header",
            },
            follow_redirects=True,
        )
        self.assertEqual(ad_bad.status_code, 200)
        self.assertFalse(any(r.get("ad_name") == "Bad Ad" for r in self.crud.list_records("AdUnit")))

        # 4. GitHub import rejects bogus category_uuid and writes canonical dom_projects schema
        gh_svc = GitHubPortfolioService(self.paths)
        fake_repos = [
            {
                "name": "Alpha-Repo",
                "description": "Test repo",
                "language": "Python",
                "html_url": "https://github.com/octocat/Alpha-Repo",
                "homepage": "https://example.com",
                "stargazers_count": 42,
                "forks_count": 7,
                "open_issues_count": 1,
            }
        ]
        bad_cat = gh_svc.import_user_repos(
            "octocat",
            category_uuid="00000000-0000-4000-8000-00000000dead",
            fetcher=lambda _url: fake_repos,
        )
        self.assertFalse(bad_cat["ok"])

        ok_imp = gh_svc.import_user_repos("octocat", fetcher=lambda _url: fake_repos)
        self.assertTrue(ok_imp["ok"])
        imported = [p for p in self.crud.list_records("ProjectShowcase") if p.get("project_slug") == "alpha-repo"]
        self.assertEqual(len(imported), 1)
        meta = parse_project_meta(imported[0]["project_spec_meta_json"])
        self.assertIn("overview_md", meta)
        self.assertIn("external_links", meta)
        self.assertIn("sub_pages", meta)
        self.assertEqual(meta["stats"]["stars"], 42)


if __name__ == "__main__":
    unittest.main()

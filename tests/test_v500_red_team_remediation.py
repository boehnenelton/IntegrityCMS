# Domains: [global, python, security, tests]
"""V500 Red-Team Security Audit & Remediation Regression Tests (RT-01 through RT-05)."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from src.domain.dom_projects import build_git_clone_command, render_clone_repo_bar
from src.domain.dom_security import sanitize_embed_url, sanitize_url
from src.infra.inf_paths import CMSPaths
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_build_assets import copy_storage_assets_and_favicon
from src.services.svc_projects import ProjectService
from src.services.svc_snapshot import create_slot_snapshot_chunked_105
from src.web.app import create_app
from src.web.ui_components import redirect_with_flash


class TestV500RedTeamRemediation(unittest.TestCase):
    """Adversarial exploit tests verifying all V500 red-team remediations."""

    def test_rt01_build_git_clone_command_blocks_shell_injection(self) -> None:
        """RT-01: Reject shell metacharacters, credentials, queries, and traversal in git clone commands."""
        malicious_urls = [
            "https://git.example.com/org/repo;id",
            "https://git.example.com/org/repo$(whoami)",
            "https://git.example.com/org/repo`id`",
            "https://git.example.com/org/repo|cat+/etc/passwd",
            "https://git.example.com/org/repo&echo+pwn",
            "https://git.example.com/org/repo'\"test",
            "https://user:secret@git.example.com/org/repo",
            "https://git.example.com/org/repo?foo=bar",
            "https://git.example.com/org/repo#frag",
            "https://git.example.com/org/../etc/passwd",
            "javascript:alert(1)",
        ]
        for payload in malicious_urls:
            self.assertEqual(build_git_clone_command(payload), "", f"Payload was not rejected: {payload!r}")
            self.assertEqual(render_clone_repo_bar(payload), "", f"Clone bar emitted for payload: {payload!r}")

        self.assertEqual(
            build_git_clone_command("https://github.com/boehnenelton/IntegrityCMS"),
            "git clone https://github.com/boehnenelton/IntegrityCMS.git",
        )
        self.assertEqual(
            build_git_clone_command("https://codeberg.org/elton/demo-repo/"),
            "git clone https://codeberg.org/elton/demo-repo.git",
        )
        self.assertEqual(
            build_git_clone_command("https://git.internal.local:8443/team/project.git"),
            "git clone https://git.internal.local:8443/team/project.git",
        )

    def test_rt02_sanitize_url_and_embed_block_backslash_del_and_credentials(self) -> None:
        """RT-02: Block /\\evil.com protocol-relative redirects, DEL 0x7f, and user:pass@host phishing."""
        self.assertEqual(sanitize_url("/\\evil.com/phish"), "#")
        self.assertEqual(sanitize_url("\\evil.com/phish"), "#")
        self.assertEqual(sanitize_url("foo\\bar"), "#")
        self.assertEqual(sanitize_url("https://example.com/\x7fpath"), "#")
        self.assertEqual(sanitize_url("https://user:pass@evil.com/login"), "#")
        self.assertEqual(sanitize_url("https://example.com/valid/path?x=1"), "https://example.com/valid/path?x=1")
        self.assertEqual(sanitize_url("/projects/demo"), "/projects/demo")

        self.assertEqual(sanitize_embed_url("https://user:pass@youtube.com/embed/abc"), "about:blank")
        self.assertEqual(sanitize_embed_url("https://youtube.com/embed/abc\x7f"), "about:blank")
        self.assertEqual(
            sanitize_embed_url("https://www.youtube.com/embed/dQw4w9WgXcQ"),
            "https://www.youtube.com/embed/dQw4w9WgXcQ",
        )

    def test_rt03_static_build_and_snapshot_block_symlink_escape_and_favicon_traversal(self) -> None:
        """RT-03: Static build skips symlinks in standalone_apps/assets and confines favicon paths."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            secret_file = tmp_root / "outside_secret.txt"
            secret_file.write_text("TOP_SECRET_HOST_DATA", encoding="utf-8")
            secret_dir = tmp_root / "outside_dir"
            secret_dir.mkdir()
            (secret_dir / "leaked.txt").write_text("LEAKED_DIR_DATA", encoding="utf-8")

            repo_root = Path(__file__).resolve().parent.parent
            cms_root = tmp_root / "cms"
            paths = CMSPaths(
                root=repo_root,
                site_key="internal1",
                site_data_dir=cms_root / "data",
                site_build_dir=cms_root / "build",
            )
            create_app(paths)

            # Plant symlinked file and symlinked dir inside standalone_apps
            app_dir = paths.standalone_apps_dir / "demo_app"
            app_dir.mkdir(parents=True, exist_ok=True)
            (app_dir / "index.html").write_text("<h1>Safe App</h1>", encoding="utf-8")
            os.symlink(secret_file, app_dir / "secret_link.txt")
            os.symlink(secret_dir, app_dir / "linked_dir")

            # Plant symlinked dir inside assets
            paths.assets_dir.mkdir(parents=True, exist_ok=True)
            os.symlink(secret_dir, paths.assets_dir / "linked_assets")

            builder = StaticSiteBuilder(paths)
            result = builder.build(clean=True)
            self.assertTrue(result["ok"])

            built_app = paths.builds_dir / "standalone_apps" / "demo_app"
            self.assertTrue((built_app / "index.html").is_file())
            self.assertFalse((built_app / "secret_link.txt").exists())
            self.assertFalse((built_app / "linked_dir").exists())
            self.assertFalse((paths.builds_dir / "assets" / "linked_assets").exists())

            # Confined favicon check: tampered asset_filename escaping out_assets must not copy secret_file
            out_root = tmp_root / "fav_out"
            out_assets = out_root / "assets"
            out_assets.mkdir(parents=True, exist_ok=True)
            tampered_assets = [{"asset_role": "favicon", "asset_filename": "../../outside_secret.txt"}]
            copy_storage_assets_and_favicon(paths, out_root, out_assets, tampered_assets)
            self.assertFalse((out_root / "favicon.ico").exists())

            # Snapshot export must also skip symlinked directories
            snap = create_slot_snapshot_chunked_105(paths)
            snap_paths = [row[6] for row in snap.get("Values", [])]
            self.assertFalse(any("secret_link" in item or "leaked.txt" in item for item in snap_paths))

    def test_rt04_projects_media_serve_forces_download_for_non_allowlisted_files(self) -> None:
        """RT-04: Non-raster/non-readme files in project media dir are served as attachments."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = CMSPaths.from_root(tmp_dir)
            app = create_app(paths)
            client = app.test_client()
            svc = ProjectService(paths)
            created = svc.create_project(title="Sec Test", slug="sec-test")
            media_dir = paths.project_media_dir(created["project_slug"])
            media_dir.mkdir(parents=True, exist_ok=True)
            (media_dir / "evil.html").write_text("<script>alert(1)</script>", encoding="utf-8")
            (media_dir / "notes.md").write_text("# Safe README", encoding="utf-8")

            with client.get("/projects/media/sec-test/evil.html") as resp_html:
                self.assertEqual(resp_html.status_code, 200)
                self.assertIn("attachment", resp_html.headers.get("Content-Disposition", "").lower())
                self.assertEqual(resp_html.headers.get("Content-Security-Policy"), "sandbox")

            with client.get("/projects/media/sec-test/notes.md") as resp_md:
                self.assertEqual(resp_md.status_code, 200)
                self.assertNotIn("attachment", resp_md.headers.get("Content-Disposition", "").lower())
                self.assertIn("text/plain", resp_md.headers.get("Content-Type", ""))

    def test_rt05_redirect_with_flash_blocks_open_redirects(self) -> None:
        """RT-05: redirect_with_flash neutralizes external and protocol-relative redirect targets."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            app = create_app(CMSPaths.from_root(tmp_dir))
            with app.test_request_context("/"):
                for bad_target in (
                    "https://evil.com/phish",
                    "//evil.com/phish",
                    "/\\evil.com/phish",
                    "javascript:alert(1)",
                    "/ok\r\nSet-Cookie: a=1",
                ):
                    resp = redirect_with_flash(bad_target, "Test")
                    location = resp.headers.get("Location", "")
                    self.assertEqual(
                        location,
                        "/",
                        f"Unsafe redirect target not neutralized: {bad_target!r} -> {location!r}",
                    )
                good_resp = redirect_with_flash("/projects?tab=all", "Saved")
                self.assertEqual(good_resp.headers.get("Location", ""), "/projects?tab=all")


if __name__ == "__main__":
    unittest.main()

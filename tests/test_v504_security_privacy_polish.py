# Domains: [global, python, security, tests]
"""V504 Security & Privacy Polish Tests: Browser /login Auth, Session Flash, EXIF Stripping, Video Host Allowlist."""

from __future__ import annotations

import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from src.domain.dom_security import sanitize_embed_url
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_media import MediaService
from src.web.app import create_app


def _extract_csrf(html_text: str) -> str:
    match = re.search(r'name="_csrf_token"\s+value="([^"]+)"', html_text)
    if not match:
        raise AssertionError("CSRF token not found in HTML response")
    return match.group(1)


def _make_exif_jpeg_bytes() -> bytes:
    """Create a 40x20 JPEG with EXIF Orientation=6 (90deg CW) and camera Make/GPS metadata."""
    img = Image.new("RGB", (40, 20), color=(222, 38, 38))
    exif = Image.Exif()
    exif[271] = "TestPhoneMake"
    exif[272] = "PixelTest"
    exif[274] = 6  # Rotate 90 CW -> visual dimensions become 20x40
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


class TestV504SecurityPrivacyPolish(unittest.TestCase):
    """Verify V504 browser login session auth, session flash anti-spoofing, EXIF stripping, and embed allowlist."""

    def test_browser_login_session_auth_and_logout_flow(self) -> None:
        """Browser requests redirect to /login, POST /login mints signed session cookie, and /logout clears it."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = CMSPaths.from_root(tmp_dir)
            with patch.dict(os.environ, {"INTEGRITY_CMS_ADMIN_TOKEN": "super-secret-token-v504"}):
                app = create_app(paths)
                client = app.test_client()

                # API clients without Accept: text/html still receive 401
                api_resp = client.get("/")
                self.assertEqual(api_resp.status_code, 401)

                # Browser clients with Accept: text/html redirect to /login?next=/media
                browser_resp = client.get("/media", headers={"Accept": "text/html"})
                self.assertEqual(browser_resp.status_code, 302)
                self.assertIn("/login?next=", browser_resp.headers.get("Location", ""))

                # GET /login renders sign-in form with CSRF token
                login_page = client.get("/login", headers={"Accept": "text/html"})
                self.assertEqual(login_page.status_code, 200)
                login_html = login_page.get_data(as_text=True)
                self.assertIn("IntegrityCMS Sign In", login_html)
                csrf = _extract_csrf(login_html)

                # Wrong token fails and shows session flash on /login
                bad_post = client.post(
                    "/login",
                    data={"_csrf_token": csrf, "admin_token": "wrong-token", "next": "/media"},
                    follow_redirects=True,
                )
                self.assertEqual(bad_post.status_code, 200)
                self.assertIn("Invalid admin token", bad_post.get_data(as_text=True))

                # Correct token signs in, redirects to /media, and enables authenticated browsing
                csrf_fresh = _extract_csrf(bad_post.get_data(as_text=True))
                good_post = client.post(
                    "/login",
                    data={"_csrf_token": csrf_fresh, "admin_token": "super-secret-token-v504", "next": "/media"},
                    follow_redirects=False,
                )
                self.assertEqual(good_post.status_code, 302)
                self.assertEqual(good_post.headers.get("Location"), "/media")

                authed_media = client.get("/media", headers={"Accept": "text/html"})
                self.assertEqual(authed_media.status_code, 200)
                authed_html = authed_media.get_data(as_text=True)
                self.assertIn("Signed in to IntegrityCMS", authed_html)
                self.assertIn('action="/logout"', authed_html)

                # Logout clears session so subsequent browser GET redirects to /login again
                csrf_authed = _extract_csrf(authed_html)
                logout_resp = client.post("/logout", data={"_csrf_token": csrf_authed}, follow_redirects=False)
                self.assertEqual(logout_resp.status_code, 302)
                self.assertEqual(logout_resp.headers.get("Location"), "/login")

                after_logout = client.get("/media", headers={"Accept": "text/html"})
                self.assertEqual(after_logout.status_code, 302)
                self.assertIn("/login", after_logout.headers.get("Location", ""))

    def test_session_flash_blocks_url_query_string_spoofing(self) -> None:
        """Query-string ?msg= banners are ignored; redirect_with_flash uses signed session storage."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = CMSPaths.from_root(tmp_dir)
            app = create_app(paths)
            client = app.test_client()

            spoof_resp = client.get("/system?msg=FAKE+ADMIN+ALERT&level=err")
            self.assertEqual(spoof_resp.status_code, 200)
            self.assertNotIn("FAKE ADMIN ALERT", spoof_resp.get_data(as_text=True))

            # Genuine POST redirect stores flash in session with clean URL
            csrf = _extract_csrf(spoof_resp.get_data(as_text=True))
            save_resp = client.post(
                "/system/config",
                data={"_csrf_token": csrf, "site_title": "Session Flash Site"},
                follow_redirects=False,
            )
            self.assertEqual(save_resp.status_code, 302)
            self.assertEqual(save_resp.headers.get("Location"), "/system")

            follow_resp = client.get("/system")
            self.assertIn("Saved SiteConfig.", follow_resp.get_data(as_text=True))
            # Second load does not repeat popped flash
            second_resp = client.get("/system")
            self.assertNotIn("Saved SiteConfig.", second_resp.get_data(as_text=True))

    def test_opt_in_exif_stripping_preserves_orientation_and_removes_metadata(self) -> None:
        """Enabling strip_exif_on_upload strips EXIF/GPS tags while keeping orientation-transposed dimensions."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = CMSPaths.from_root(tmp_dir)
            create_app(paths)
            jpeg_bytes = _make_exif_jpeg_bytes()

            # Default (disabled): preserves original EXIF
            res_keep = MediaService(paths).upload_bytes("phone_keep.jpg", jpeg_bytes, domain="content")
            kept_path = paths.assets_dir / res_keep["asset"]["asset_filename"]
            with Image.open(kept_path) as img_kept:
                self.assertEqual(img_kept.getexif().get(271), "TestPhoneMake")
                self.assertEqual(img_kept.size, (40, 20))

            # Opt-in enabled via SiteConfig: strips EXIF and transposes orientation (40x20 -> 20x40)
            EntityCRUDService(paths).set_site_config("strip_exif_on_upload", "true")
            res_strip = MediaService(paths).upload_bytes("phone_strip.jpg", jpeg_bytes, domain="content")
            stripped_path = paths.assets_dir / res_strip["asset"]["asset_filename"]
            with Image.open(stripped_path) as img_stripped:
                self.assertEqual(len(img_stripped.getexif()), 0)
                self.assertEqual(img_stripped.size, (20, 40))

    def test_video_embed_host_allowlist_blocks_arbitrary_origins(self) -> None:
        """sanitize_embed_url restricts iframes to YouTube/Vimeo by default and supports INTEGRITY_CMS_EMBED_HOSTS."""
        self.assertEqual(
            sanitize_embed_url("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"),
            "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
        )
        self.assertEqual(
            sanitize_embed_url("https://player.vimeo.com/video/123456"),
            "https://player.vimeo.com/video/123456",
        )
        self.assertEqual(sanitize_embed_url("https://evil.example/embed/phish"), "about:blank")
        self.assertEqual(sanitize_embed_url("https://youtube.com.evil.example/embed/1"), "about:blank")

        self.assertEqual(
            sanitize_embed_url("https://rumble.com/embed/v12345/"),
            "https://rumble.com/embed/v12345/",
        )
        self.assertEqual(
            sanitize_embed_url("https://odysee.com/$/embed/demo"),
            "https://odysee.com/$/embed/demo",
        )
        self.assertEqual(
            sanitize_embed_url("https://peertube.local.org/videos/embed/1", extra_hosts="peertube.local.org"),
            "https://peertube.local.org/videos/embed/1",
        )
        with patch.dict(os.environ, {"INTEGRITY_CMS_EMBED_HOSTS": "video.myhost.example"}):
            self.assertEqual(
                sanitize_embed_url("https://video.myhost.example/videos/embed/abc"),
                "https://video.myhost.example/videos/embed/abc",
            )
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = CMSPaths.from_root(tmp_dir)
            app = create_app(paths)
            client = app.test_client()
            sys_html = client.get("/system").get_data(as_text=True)
            self.assertIn('name="video_embed_hosts"', sys_html)
            csrf = _extract_csrf(sys_html)
            client.post(
                "/system/config",
                data={"_csrf_token": csrf, "video_embed_hosts": "https://PeerTube.Example.org/foo, bad host!"},
            )
            self.assertEqual(
                EntityCRUDService(paths).get_site_config_map().get("video_embed_hosts"),
                "peertube.example.org",
            )


if __name__ == "__main__":
    unittest.main()

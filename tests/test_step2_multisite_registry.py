"""
Step 2 Verification Suite: Multi-Site Slotted Storage, Site Registry MFDB & Build Configuration.
Verifies:
- SiteRegistry MFDB v1.40 initialization with fixed 5 internal + 5 external slots
- Legacy storage/mfdb + storage/builds auto-migration into storage/internal1/{data,build}
- Isolated internal1..internal5 database & build switching via /sites/switch
- External mode radio + EXTERNAL_BUILD_ROOT path validation and external1..external5 isolation
- Scoped Factory Reset (wipes active slot only; preserves other slots and site_registry)
- Sidebar hierarchy: Site Manager + combo-box at top, Build group with Publish & Deploy at bottom
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from tests._test_helpers import stage_resources
from pathlib import Path

from src.domain.dom_security import validate_external_build_root
from src.infra.inf_paths import CMSPaths
from src.services.svc_entity_crud import EntityCRUDService
from src.services.svc_lifecycle import bootstrap_cms, factory_reset
from src.services.svc_site_builder import StaticSiteBuilder
from src.services.svc_site_registry import EXTERNAL_SLOT_KEYS, INTERNAL_SLOT_KEYS, SiteRegistryService
from tests._test_env_guard import scrub_admin_token_env
from src.web.app import create_app


class TestStep2MultisiteRegistry(unittest.TestCase):
    def setUp(self) -> None:
        scrub_admin_token_env(self)
        self._tmp = tempfile.TemporaryDirectory()
        self._ext_tmp = tempfile.TemporaryDirectory()
        self.project_root = Path(__file__).resolve().parents[1]
        self.tmp_root = Path(self._tmp.name)
        self.ext_root = Path(self._ext_tmp.name) / "external_sites"
        stage_resources(self.project_root, self.tmp_root)
        self.base_paths = CMSPaths.from_root(self.tmp_root)

    def tearDown(self) -> None:
        self._tmp.cleanup()
        self._ext_tmp.cleanup()

    def test_fixed_5_slots_and_legacy_auto_migration(self) -> None:
        # Simulate pre-Step-2 legacy layout under storage/mfdb + storage/builds
        legacy_paths = self.base_paths.with_slot(
            "legacy", "internal", self.base_paths.legacy_mfdb_root, self.base_paths.legacy_builds_dir
        )
        bootstrap_cms(legacy_paths)
        EntityCRUDService(legacy_paths).set_site_config("site_title", "Legacy Migrated Site", group="identity")
        (self.base_paths.legacy_builds_dir / "marker.txt").write_text("legacy-build", encoding="utf-8")

        registry = SiteRegistryService(self.base_paths)
        info = registry.bootstrap_registry()
        self.assertTrue(info["migrated_legacy"])
        self.assertEqual(info["verify_errors"], [])
        self.assertEqual([s["slot_key"] for s in registry.list_slots("internal")], list(INTERNAL_SLOT_KEYS))
        self.assertEqual([s["slot_key"] for s in registry.list_slots("external")], list(EXTERNAL_SLOT_KEYS))

        active = registry.resolve_active_paths()
        self.assertEqual(active.site_key, "internal1")
        self.assertEqual(active.active_data_dir, self.base_paths.storage_dir / "internal1" / "data")
        self.assertEqual(active.builds_dir, self.base_paths.storage_dir / "internal1" / "build")
        self.assertEqual(EntityCRUDService(active).get_site_config_map()["site_title"], "Legacy Migrated Site")
        self.assertTrue((active.builds_dir / "marker.txt").exists())

    def test_internal_slot_isolation_and_scoped_factory_reset(self) -> None:
        registry = SiteRegistryService(self.base_paths)
        registry.bootstrap_registry()

        p1 = registry.resolve_slot_paths("internal1")
        EntityCRUDService(p1).set_site_config("site_title", "Site One", group="identity")

        p2 = registry.switch_active_slot("internal2", current_paths=p1)
        EntityCRUDService(p2).set_site_config("site_title", "Site Two", group="identity")

        # Verify total database isolation between internal1 and internal2
        self.assertEqual(EntityCRUDService(p1).get_site_config_map()["site_title"], "Site One")
        self.assertEqual(EntityCRUDService(p2).get_site_config_map()["site_title"], "Site Two")

        # Scoped factory reset on internal2 leaves internal1 and site_registry untouched
        factory_reset(p2)
        self.assertEqual(EntityCRUDService(p2).get_site_config_map()["site_title"], "IntegrityCMS")
        self.assertEqual(EntityCRUDService(p1).get_site_config_map()["site_title"], "Site One")
        self.assertTrue(self.base_paths.site_registry_manifest_path.exists())

    def test_external_build_root_validation_and_external_slot_routing(self) -> None:
        with self.assertRaises(ValueError):
            validate_external_build_root("relative/path", self.tmp_root)
        with self.assertRaises(ValueError):
            validate_external_build_root("/etc", self.tmp_root)
        with self.assertRaises(ValueError):
            validate_external_build_root(str(self.tmp_root / "resources"), self.tmp_root)

        registry = SiteRegistryService(self.base_paths)
        registry.bootstrap_registry()
        ext1 = registry.configure_build_mode("external", str(self.ext_root))
        self.assertEqual(ext1.build_mode, "external")
        self.assertEqual(ext1.site_key, "external1")
        self.assertEqual(ext1.active_data_dir, self.ext_root.resolve() / "external1" / "data")
        self.assertEqual(ext1.builds_dir, self.ext_root.resolve() / "external1" / "build")

        EntityCRUDService(ext1).set_site_config("site_title", "External Site One", group="identity")
        build_res = StaticSiteBuilder(ext1).build(clean=True)
        self.assertTrue(build_res["ok"])
        self.assertTrue((ext1.builds_dir / "index.html").exists())
        self.assertIn("External Site One", (ext1.builds_dir / "index.html").read_text(encoding="utf-8"))

    def test_sidebar_layout_combo_box_and_build_config_routes(self) -> None:
        app = create_app(self.base_paths)
        client = app.test_client()

        home_html = client.get("/").get_data(as_text=True)
        # Site Manager + combo box at top, Build group with Build Configuration + Publish & Deploy at bottom
        nav_start = home_html.index('<nav class="sidebar-nav">')
        nav_end = home_html.index("</nav>", nav_start)
        nav_html = home_html[nav_start:nav_end]
        pos_sites = nav_html.index('href="/sites"')
        pos_dash = nav_html.index('href="/"')
        pos_build_cfg = nav_html.index('href="/build-config"')
        pos_publish = nav_html.index('href="/publish"')
        self.assertIn('id="icms-slot-select"', home_html)
        self.assertIn("internal1", home_html)
        self.assertIn("internal5", home_html)
        self.assertLess(pos_sites, pos_build_cfg)
        self.assertLess(pos_build_cfg, pos_publish)
        self.assertGreater(pos_dash, 0)

        # Switch to internal3 via POST /sites/switch
        with client.session_transaction() as sess:
            csrf_tok = sess.get("_cms_csrf_token", "")
        origin = {"Origin": "http://localhost", "X-CSRF-Token": csrf_tok}
        resp = client.post("/sites/switch", data={"slot_key": "internal3", "next": "/sites"}, headers=origin)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(app.config["CMS_PATHS"].site_key, "internal3")
        self.assertEqual(app.config["PREVIEW_MANAGER"].paths.site_key, "internal3")

        # Switch to external mode via POST /build-config
        resp_ext = client.post(
            "/build-config",
            data={"build_mode": "external", "external_build_root": str(self.ext_root)},
            headers=origin,
        )
        self.assertEqual(resp_ext.status_code, 302)
        self.assertEqual(app.config["CMS_PATHS"].build_mode, "external")
        self.assertEqual(app.config["CMS_PATHS"].site_key, "external1")

        # Verify /sites and /build-config render cleanly in External mode
        sites_html = client.get("/sites").get_data(as_text=True)
        self.assertIn("external1", sites_html)
        self.assertIn("external5", sites_html)
        cfg_html = client.get("/build-config").get_data(as_text=True)
        self.assertIn('type="radio" name="build_mode" value="internal"', cfg_html)
        self.assertIn('type="radio" name="build_mode" value="external"', cfg_html)


    def test_lazy_slot_dormancy_and_live_disk_state_sync(self) -> None:
        registry = SiteRegistryService(self.base_paths)
        registry.bootstrap_registry()

        slots_by_key = {slot_row["slot_key"]: slot_row for slot_row in registry.list_slots("internal")}
        self.assertTrue(slots_by_key["internal1"]["slot_is_initialized"])
        for dormant_key in ("internal2", "internal3", "internal4", "internal5"):
            self.assertFalse(slots_by_key[dormant_key]["slot_is_initialized"])
            self.assertFalse(
                (self.base_paths.storage_dir / dormant_key / "data" / "site_master" / "105a.mfdb.bejson").exists()
            )

        # Activating internal2 initializes it on disk; manually removing its folder flips list_slots back to False
        slot2_paths = registry.switch_active_slot("internal2")
        self.assertTrue(slot2_paths.manifest_path.exists())
        slots_after_init = {slot_row["slot_key"]: slot_row for slot_row in registry.list_slots("internal")}
        self.assertTrue(slots_after_init["internal2"]["slot_is_initialized"])

        shutil.rmtree(slot2_paths.active_data_dir)
        slots_after_delete = {slot_row["slot_key"]: slot_row for slot_row in registry.list_slots("internal")}
        self.assertFalse(slots_after_delete["internal2"]["slot_is_initialized"])


if __name__ == "__main__":
    unittest.main()

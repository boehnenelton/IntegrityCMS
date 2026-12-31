"""V534 / PKG207 Regression Suite: Full-Scope Audit Remediation (A2-F2)."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import cms_cli
from src.infra.inf_paths import CMSPaths
from src.services.svc_site_builder import StaticSiteBuilder
from tests._test_helpers import stage_resources

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class TestV534FullScopeAuditRemediation(unittest.TestCase):
    """Enforce remediated app and vendored-perimeter invariants (Audit F1)."""

    def test_b1_build_log_rotates_and_continues_recording(self) -> None:
        """StaticSiteBuilder._log must rotate to build.log.1 and keep recording."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            stage_resources(PROJECT_ROOT, root)
            paths = CMSPaths(root)
            builder = StaticSiteBuilder(paths)
            builder.MAX_BUILD_LOG_BYTES = 128
            lines: list[str] = []
            for idx in range(10):
                builder._log(lines, f"entry-{idx} " + ("z" * 40))
            backup = paths.build_log_path.with_name("build.log.1")
            self.assertTrue(backup.is_file())
            active = paths.build_log_path.read_text(encoding="utf-8")
            self.assertIn("[ROTATED]", active)
            self.assertIn("entry-9", active)

    def test_b2_c1_d1_d4_sandbox_fail_closed_bounded_capture_and_rotation(self) -> None:
        """SandboxGuard must fail-closed on corrupt audit, rotate at cap, and bound output/listing."""
        ai_core_dir = str(PROJECT_ROOT / "src/lib/libraries_105/Lib_PY/AI_Core")
        if ai_core_dir not in sys.path:
            sys.path.insert(0, ai_core_dir)
        import lib_bejson_AI_Core_tooling_sandbox as sbx
        from lib_bejson_AI_Core_core_bridge import core_load

        with tempfile.TemporaryDirectory() as tmp_dir:
            sbx_dir = Path(tmp_dir) / "sbx"
            guard = sbx.SandboxGuard(sbx_dir, max_audit_rows=3)
            for idx in range(5):
                guard.record_audit("sandbox_write", "workspace", f"f{idx}.txt", "WRITE", "ok", "")
            archives = list(sbx_dir.glob("audit_archive_*.105a.bejson"))
            self.assertEqual(len(archives), 1)
            self.assertEqual(len(core_load(archives[0])["Values"]), 3)
            self.assertEqual(len(core_load(guard.audit_log_path)["Values"]), 2)

            # D4 bounded list_zone_files
            ws = guard.resolve_zone_root("workspace")
            for idx in range(6):
                (ws / f"item_{idx}.txt").write_text("x", encoding="utf-8")
            self.assertEqual(len(guard.list_zone_files("workspace", limit=3)), 3)

            # B2 fail-closed on corrupt audit
            guard.audit_log_path.write_text("{CORRUPT", encoding="utf-8")
            with self.assertRaises(sbx.SandboxGuardError):
                guard.record_audit("sandbox_run_python", "workspace", "x.py", "EXEC", "start", "")

            # C1 bounded subprocess output capture
            tool_sys = sbx.SandboxToolingSystem(Path(tmp_dir) / "sbx_exec", config_manager=None)
            tool_sys.is_exec_enabled = lambda: True
            ws2 = tool_sys.guard.resolve_zone_root("workspace")
            (ws2 / "flood.py").write_text("while True:\n    print('A' * 65536, flush=True)\n", encoding="utf-8")
            t0 = time.perf_counter()
            res = tool_sys._handle_run_python({"path": "flood.py"})
            self.assertFalse(res["ok"])
            self.assertIn("output exceeded", res.get("error", "").lower())
            self.assertLess(time.perf_counter() - t0, 5.0)

    def test_b3_b4_mfdb_core_non_silent_errors_and_corrupt_discovery(self) -> None:
        """mfdb_core_discover classifies corrupt JSON as 'corrupt' and clear_debug_log raises on failure."""
        core_dir = str(PROJECT_ROOT / "src/lib/libraries_105/Lib_PY/Core")
        if core_dir not in sys.path:
            sys.path.insert(0, core_dir)
        import lib_bejson_Core_mfdb_core as mc

        with tempfile.TemporaryDirectory() as tmp_dir:
            bad = Path(tmp_dir) / "broken.105a.mfdb.bejson"
            bad.write_text("{BROKEN", encoding="utf-8")
            self.assertEqual(mc.mfdb_core_discover(str(bad)), "corrupt")

            manifest = mc.mfdb_core_create_database(tmp_dir, "AuditDB", {})
            mc.mfdb_core_enable_debug(manifest)
            meta_name = mc._mfdb_debug_get_meta_entity_name(manifest)
            meta_path = Path(mc._get_entity_path(manifest, meta_name))
            meta_path.write_text("{BROKEN", encoding="utf-8")
            with self.assertRaises(mc.MFDBCoreError):
                mc.mfdb_core_clear_debug_log(manifest)

    def test_b5_c4_e1_non_vacuous_lint_and_code_based_suppression(self) -> None:
        """cmd_lint must reject missing/empty dirs; linter exposes stable codes and guarded loader."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = CMSPaths(Path(tmp_dir))
            self.assertEqual(cms_cli.cmd_lint(paths, argparse.Namespace(builds=True)), 2)
            paths.builds_dir.mkdir(parents=True)
            self.assertIn(cms_cli.cmd_lint(paths, argparse.Namespace(builds=True)), (1, 2))

            icms_dir = str(PROJECT_ROOT / "src/lib/libraries_105/Lib_PY/IntegrityCMS")
            if icms_dir not in sys.path:
                sys.path.insert(0, icms_dir)
            import lib_bejson_IntegrityCMS_mtv_core as mtvc
            import scaffold_fluff_linter as sfl

            self.assertTrue(callable(mtvc.load_audit_template(icms_dir)))
            sample = Path(tmp_dir) / "sample.html"
            sample.write_text(
                "<html><body><p>" + ("Real content paragraph text " * 5) + "</p><p>Lorem ipsum</p></body></html>",
                encoding="utf-8",
            )
            coded = sfl.audit_template_coded(sample)
            codes = {code for code, _ in coded}
            self.assertIn(sfl.CODE_VERBOSE_TEXT, codes)
            self.assertIn(sfl.CODE_BANNED_FILLER, codes)

    def test_c2_e4_tax_scaffolds_symlink_exclusion_and_atomic_target(self) -> None:
        """Tax_Scaffolds copytree ignore must skip symlinks and _require_empty must remove empty target."""
        ts_dir = str(PROJECT_ROOT / "src/lib/libraries_105/Lib_PY/Tax_Scaffolds")
        if ts_dir not in sys.path:
            sys.path.insert(0, ts_dir)
        import lib_bejson_Tax_Scaffolds_scaffold as tss

        with tempfile.TemporaryDirectory() as tmp_dir:
            secret = Path(tmp_dir) / "outside_secret.txt"
            secret.write_text("SECRET", encoding="utf-8")
            src_dir = Path(tmp_dir) / "src"
            src_dir.mkdir()
            (src_dir / "ok.txt").write_text("ok", encoding="utf-8")
            os.symlink(secret, src_dir / "link.txt")
            dst_dir = Path(tmp_dir) / "dst"
            shutil.copytree(src_dir, dst_dir, ignore=tss._IGNORE, dirs_exist_ok=False)
            self.assertFalse((dst_dir / "link.txt").exists())

            empty_target = Path(tmp_dir) / "empty_target"
            empty_target.mkdir()
            tss._require_empty(str(empty_target))
            self.assertFalse(empty_target.exists())

    def test_d2_b7_e3_a2_a3_f2_governance_and_batch_invariants(self) -> None:
        """Verify Taxonomies single-write stamp_audit, AI_Core family threading, and metadata parity."""
        tax_dir = str(PROJECT_ROOT / "src/lib/libraries_105/Lib_PY/Taxonomies")
        ai_dir = str(PROJECT_ROOT / "src/lib/libraries_105/Lib_PY/AI_Core")
        for path_str in (tax_dir, ai_dir):
            if path_str not in sys.path:
                sys.path.insert(0, path_str)
        import lib_bejson_AI_Core_validator as aiv
        import lib_bejson_Taxonomies_core as txc

        with tempfile.TemporaryDirectory() as tmp_dir:
            manifest = txc.bejson_taxonomies_build_registry_database(tmp_dir)
            txc.bejson_taxonomies_create_taxonomy(manifest, "alpha")
            txc.bejson_taxonomies_create_taxonomy(manifest, "beta")
            with mock.patch.object(txc, "write_doc", wraps=txc.write_doc) as spy_write:
                txc.bejson_taxonomies_stamp_audit(manifest)
                self.assertEqual(spy_write.call_count, 1)

            fam_dir = Path(tmp_dir) / "fam"
            fam_dir.mkdir()
            (fam_dir / "lib_bejson_SampleFam_core.py").write_text("x = 1\n", encoding="utf-8")
            (fam_dir / "lib_bejson_AI_Core_core.py").write_text("y = 2\n", encoding="utf-8")
            self.assertEqual(
                [p.name for p in aiv._frozen_files(fam_dir, family="SampleFam")],
                ["lib_bejson_SampleFam_core.py"],
            )

        # A2/A3 metadata parity
        bp_data = json.loads((PROJECT_ROOT / "bejson_project.json").read_text(encoding="utf-8"))
        self.assertEqual(bp_data["Project_Modified_Date"], bp_data["Last_Updated"])
        for entry in bp_data.get("Change_Log", []):
            self.assertFalse(
                bool(re.search(r"(\b(into|&|and|the|to|of)\.|&\.)$", entry.get("summary", ""))),
                f"Truncated summary found: {entry}",
            )

        # F2 disjoint error range comment
        ai_err_txt = (PROJECT_ROOT / "src/lib/libraries_105/Lib_PY/AI_Core/lib_bejson_AI_Core_errors.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("(220 - 224)", ai_err_txt)


    def test_v535_self_audit_pre_mutation_fail_closed_and_json_error_sanitization(self) -> None:
        """Self-audit gate: B2 blocks write/delete BEFORE disk mutation; C3 sanitizes JSON error."""
        ai_core_dir = str(PROJECT_ROOT / "src/lib/libraries_105/Lib_PY/AI_Core")
        if ai_core_dir not in sys.path:
            sys.path.insert(0, ai_core_dir)
        import lib_bejson_AI_Core_tooling_sandbox as sbx

        with tempfile.TemporaryDirectory() as tmp_dir:
            tool_sys = sbx.SandboxToolingSystem(Path(tmp_dir) / "sbx", config_manager=None)
            ws = tool_sys.guard.resolve_zone_root("workspace")
            keep = ws / "keep.txt"
            keep.write_text("safe", encoding="utf-8")
            tool_sys.guard.audit_log_path.write_text("{CORRUPT", encoding="utf-8")
            with self.assertRaises(sbx.SandboxGuardError):
                tool_sys._handle_write({"zone": "workspace", "path": "blocked.txt", "content": "x"})
            self.assertFalse((ws / "blocked.txt").exists())
            with self.assertRaises(sbx.SandboxGuardError):
                tool_sys._handle_delete({"path": "keep.txt"})
            self.assertTrue(keep.is_file())

        pub_src = (PROJECT_ROOT / "src/web/blueprints/bp_publisher.py").read_text(encoding="utf-8")
        self.assertIn('safe_report["error"] = safe_error', pub_src)


if __name__ == "__main__":
    unittest.main()

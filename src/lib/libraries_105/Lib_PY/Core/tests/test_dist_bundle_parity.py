"""
Library:         test_dist_bundle_parity.py
Family:          Core
Module Purpose:  Verifies dist/bejson_core_bundle.{py,js,ts,sh} artifacts exist, load cleanly, match pinned metadata hashes, and match source behavior (M5 / N6 / P9).
Version:         1.1.0
Release_Version: 320
Date:            2026-12-15
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   f49a12c8-8d19-4c7a-a611-3d2c9e54b102
License:         PolyForm-Noncommercial-1.0.0
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_IS_CENTRAL_REPO = (
    (_REPO_ROOT / "Lib_PY" / "Core").is_dir()
    and (_REPO_ROOT / "BEJSON" / "data" / "metadata.bejson").is_file()
)


@unittest.skipUnless(
    _IS_CENTRAL_REPO,
    "Central libraries_105 dist-bundle parity suite; skipped in vendored consumer tree",
)
class DistBundleParityTests(unittest.TestCase):
    def test_all_four_dist_bundles_present(self) -> None:
        for name in (
            "bejson_core_bundle.py",
            "bejson_core_bundle.js",
            "bejson_core_bundle.ts",
            "bejson_core_bundle.sh",
        ):
            p = _REPO_ROOT / "dist" / name
            self.assertTrue(p.is_file(), f"Missing dist bundle: {p}")
            self.assertGreater(p.stat().st_size, 10000, f"Dist bundle suspiciously small: {p}")

    def test_dist_bundle_hashes_match_metadata_pins(self) -> None:
        meta_path = _REPO_ROOT / "BEJSON" / "data" / "metadata.bejson"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        pinned = {row[4]: row[5] for row in meta.get("Values", []) if row[1] == "DIST_HASH"}
        expected_files = (
            "dist/bejson_core_bundle.py",
            "dist/bejson_core_bundle.js",
            "dist/bejson_core_bundle.ts",
            "dist/bejson_core_bundle.sh",
        )
        for rel in expected_files:
            self.assertIn(rel, pinned, f"Missing DIST_HASH pin in metadata.bejson for {rel}")
            actual = hashlib.sha256((_REPO_ROOT / rel).read_bytes()).hexdigest()
            self.assertEqual(actual, pinned[rel], f"Hash drift detected for {rel}: live={actual} pinned={pinned[rel]}")

    def test_python_dist_bundle_runtime_equivalence(self) -> None:
        bundle_path = _REPO_ROOT / "dist" / "bejson_core_bundle.py"
        spec = importlib.util.spec_from_file_location("bejson_core_bundle_test", str(bundle_path))
        self.assertIsNotNone(spec)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        # Verify Phase 2/3/4/5/6 APIs are present in compiled dist bundle
        self.assertEqual(mod.bejson_core_abs_col({"Format_Version": "105"}, 0), 1)
        self.assertEqual(mod.bejson_core_abs_col({"Format_Version": "105a"}, 2), 3)
        self.assertIsNone(mod.bejson_core_coerce_value(None, "integer"))
        with self.assertRaises(mod.BEJSONCoreError):
            mod.bejson_core_coerce_value("12abc", "integer")
        self.assertTrue(hasattr(mod, "mfdb_core_register_entity"))
        self.assertTrue(hasattr(mod, "bejson_path_guard_is_within_root"))
        self.assertTrue(hasattr(mod, "secure_zip_validate"))

    def test_js_dist_bundle_runtime_equivalence(self) -> None:
        bundle_path = _REPO_ROOT / "dist" / "bejson_core_bundle.js"
        code = (
            f'const b = require({str(bundle_path)!r});'
            'if (b.bejson_core_abs_col({Format_Version:"105"}, 0) !== 1) process.exit(1);'
            'if (b.bejson_core_coerce_value(null, "integer") !== null) process.exit(2);'
            'let threw = false; try { b.bejson_core_coerce_value(Infinity, "number"); } catch { threw = true; }'
            'if (!threw) process.exit(3);'
            'if (typeof b.bejson_path_guard_is_within_root !== "function") process.exit(4);'
        )
        res = subprocess.run(["node", "-e", code], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"JS dist bundle check failed: {res.stderr}")

    def test_ts_dist_bundle_runtime_equivalence(self) -> None:
        tsc = shutil.which("tsc")
        node = shutil.which("node")
        self.assertIsNotNone(tsc, "tsc required for TS dist bundle execution check")
        self.assertIsNotNone(node, "node required for TS dist bundle execution check")
        bundle_path = _REPO_ROOT / "dist" / "bejson_core_bundle.ts"
        node_dts = _REPO_ROOT / "Lib_TS" / "Core" / "node.d.ts"
        with tempfile.TemporaryDirectory(prefix="bejson_ts_dist_") as td:
            td_path = Path(td)
            shutil.copy(bundle_path, td_path / "bejson_core_bundle.ts")
            shutil.copy(node_dts, td_path / "node.d.ts")
            compile_res = subprocess.run(
                [
                    tsc,
                    "--module", "commonjs",
                    "--target", "es2020",
                    "--esModuleInterop",
                    "--skipLibCheck",
                    "--outDir", str(td_path / "out"),
                    str(td_path / "bejson_core_bundle.ts"),
                    str(td_path / "node.d.ts"),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(
                compile_res.returncode,
                0,
                f"TS dist bundle compile failed:\n{compile_res.stdout}\n{compile_res.stderr}",
            )
            compiled_js = td_path / "out" / "bejson_core_bundle.js"
            code = (
                f'const b = require({str(compiled_js)!r});'
                'if (b.absCol({Format:"BEJSON",Format_Version:"105",Format_Creator:"Elton Boehnen",Records_Type:["X"],Fields:[],Values:[]}, 0) !== 1) process.exit(1);'
                'if (b.coerceValue(null, "integer") !== null) process.exit(2);'
                'let threw = false; try { b.coerceValue(Infinity, "number"); } catch { threw = true; }'
                'if (!threw) process.exit(3);'
                'if (typeof b.registerEntity !== "function") process.exit(4);'
                'if (typeof b.bejson_path_guard_is_within_root !== "function") process.exit(5);'
            )
            run_res = subprocess.run([node, "-e", code], capture_output=True, text=True)
            self.assertEqual(run_res.returncode, 0, f"TS dist bundle execution failed: {run_res.stderr}")

    def test_sh_dist_bundle_runtime_equivalence(self) -> None:
        bundle_path = _REPO_ROOT / "dist" / "bejson_core_bundle.sh"
        cmd = (
            f'source "{bundle_path}" && '
            '[[ "$(bejson_core_abs_col \'{"Format_Version":"105"}\' 2)" == "3" ]] && '
            'declare -F mfdb_core_register_entity >/dev/null && '
            'declare -F bejson_secure_zip_validate_entry >/dev/null'
        )
        res = subprocess.run([shutil.which("bash") or "bash", "-c", cmd], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"SH dist bundle check failed: {res.stderr}")


if __name__ == "__main__":
    unittest.main()

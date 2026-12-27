"""
Library:         test_error_governance_and_ledger_parity.py
Family:          Core
Module Purpose:  Regression suite verifying BEJSON/data/errors.bejson and families.bejson (Format 105) stay synchronized with all live family directories and source error registries on disk.
Version:         1.1.0
Release_Version: 320
Date:            2026-11-24
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   b92d4e11-8c3f-4a7b-9d12-3f80a1c5e490
License:         PolyForm-Noncommercial-1.0.0
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_LOCAL_CORE_DIR = Path(__file__).resolve().parent.parent
_CORE_DIR = _REPO_ROOT / "Lib_PY" / "Core"
for _p in (_CORE_DIR, _LOCAL_CORE_DIR):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

_IS_CENTRAL_REPO = (
    _CORE_DIR.is_dir()
    and (_REPO_ROOT / "BEJSON" / "105a.mfdb.bejson").is_file()
)

from lib_bejson_Core_bejson_core import bejson_core_get_field_map  # noqa: E402
from lib_bejson_Core_mfdb_validator import validate_mfdb_database  # noqa: E402


def _extract_source_error_constants(file_path: Path) -> list[tuple[int, str]]:
    text = file_path.read_text(encoding="utf-8")
    items: list[tuple[int, str]] = []
    for line in text.splitlines():
        match = re.match(
            r"^\s*(?:const|let|var|export\s+const)?\s*([A-Z][A-Z0-9_]+)\s*(?::\s*[^=]+)?\s*=\s*(\d+)\b",
            line,
        )
        if match:
            const_name, code_str = match.group(1), match.group(2)
            if const_name in ("VERSION", "RELEASE_VERSION") or const_name.startswith("EXIT_"):
                continue
            items.append((int(code_str), const_name))
    return sorted(items, key=lambda pair: pair[0])


@unittest.skipUnless(
    _IS_CENTRAL_REPO,
    "Central libraries_105 ledger governance suite; skipped in vendored consumer tree",
)
class ErrorGovernanceAndLedgerParityTests(unittest.TestCase):
    def test_mfdb_ledger_valid_and_format_105(self) -> None:
        manifest_path = _REPO_ROOT / "BEJSON" / "105a.mfdb.bejson"
        verdict = validate_mfdb_database(str(manifest_path), strict_fk=True)
        self.assertTrue(verdict.valid, f"MFDB ledger invalid: {verdict.errors}")
        for bf in sorted((_REPO_ROOT / "BEJSON" / "data").glob("*.bejson")):
            doc = json.loads(bf.read_text(encoding="utf-8"))
            self.assertEqual(doc.get("Format_Version"), "105", f"{bf.name} is not Format 105")

    def test_all_disk_families_registered_in_families_bejson(self) -> None:
        families_path = _REPO_ROOT / "BEJSON" / "data" / "families.bejson"
        doc = json.loads(families_path.read_text(encoding="utf-8"))
        fm = bejson_core_get_field_map(doc)
        registered = {(row[fm["LIBRARY_FAMILY"]], row[fm["LANGUAGE"]]) for row in doc["Values"]}

        lang_dirs = [("PY", "Lib_PY"), ("JS", "Lib_JS"), ("TS", "Lib_TS"), ("SH", "Lib_SH")]
        for lang_code, dir_name in lang_dirs:
            base = _REPO_ROOT / dir_name
            if not base.is_dir():
                continue
            for child in sorted(base.iterdir()):
                if not child.is_dir() or child.name.startswith((".", "__")):
                    continue
                self.assertIn(
                    (child.name, lang_code),
                    registered,
                    f"Disk family {dir_name}/{child.name} is missing from BEJSON/data/families.bejson",
                )

    def test_non_core_error_registries_match_source_exact_names_and_numbers(self) -> None:
        errors_path = _REPO_ROOT / "BEJSON" / "data" / "errors.bejson"
        doc = json.loads(errors_path.read_text(encoding="utf-8"))
        fm = bejson_core_get_field_map(doc)

        by_family_lang: dict[tuple[str, str], dict[int, str]] = {}
        for row in doc["Values"]:
            code_num = int(row[fm["ERROR_NUMBER"]])
            code_name = str(row[fm["ERROR_NAME"]])
            family = str(row[fm["LIBRARY_FAMILY"]])
            lang = str(row[fm["LANGUAGE"]])
            by_family_lang.setdefault((family, lang), {})[code_num] = code_name

        sources = [('AI_Core', 'PY', 'Lib_PY/AI_Core/lib_bejson_AI_Core_errors.py'), ('Standards', 'PY', 'Lib_PY/Standards/lib_bejson_Standards_errors.py'), ('BEHTML', 'PY', 'Lib_PY/BEHTML/lib_bejson_BEHTML_bejson_errors.py'), ('Job', 'PY', 'Lib_PY/Job/lib_bejson_Job_bejson_errors.py'), ('EBook', 'PY', 'Lib_PY/EBook/lib_bejson_EBook_bejson_errors.py'), ('Graphics', 'PY', 'Lib_PY/Graphics/lib_bejson_Graphics_graphics_errors.py'), ('Graphics', 'JS', 'Lib_JS/Graphics/lib_bejson_Graphics_graphics_errors.js'), ('Gaming_Editors', 'PY', 'Lib_PY/Gaming_Editors/lib_bejson_Gaming_Editors_errors.py'), ('Gaming_Editors', 'JS', 'Lib_JS/Gaming_Editors/lib_bejson_Gaming_Editors_errors.js'), ('Metrics', 'PY', 'Lib_PY/Metrics/lib_bejson_Metrics_errors.py'), ('Browser', 'PY', 'Lib_PY/Browser/lib_bejson_Browser_browser_errors.py'), ('Canvas', 'PY', 'Lib_PY/Canvas/lib_bejson_Canvas_errors.py'), ('Canvas', 'JS', 'Lib_JS/Canvas/lib_bejson_Canvas_errors.js'), ('Canvas_Flow', 'JS', 'Lib_JS/Canvas_Flow/lib_bejson_Canvas_Flow_errors.js'), ('Automation', 'PY', 'Lib_PY/Automation/lib_bejson_Automation_automation_errors.py'), ('IntegrityCMS', 'PY', 'Lib_PY/IntegrityCMS/lib_bejson_IntegrityCMS_errors.py'), ('Index', 'PY', 'Lib_PY/Index/lib_bejson_Index_errors.py'), ('Modern_Agent', 'PY', 'Lib_PY/Modern_Agent/lib_bejson_Modern_Agent_errors.py'), ('AI_Extensions', 'PY', 'Lib_PY/AI_Extensions/lib_bejson_AI_Extensions_errors.py'), ('Standardized_Entities', 'PY', 'Lib_PY/Standardized_Entities/lib_bejson_Standardized_Entities_errors.py'), ('Taxonomies', 'PY', 'Lib_PY/Taxonomies/lib_bejson_Taxonomies_errors.py'), ('Tax_Scaffolds', 'PY', 'Lib_PY/Tax_Scaffolds/lib_bejson_Tax_Scaffolds_errors.py'), ('Playwright', 'PY', 'Lib_PY/Playwright/lib_bejson_Playwright_playwright_errors.py')]
        for family, lang, rel_path in sources:
            src_items = dict(_extract_source_error_constants(_REPO_ROOT / rel_path))
            ledger_items = by_family_lang.get((family, lang), {})
            self.assertEqual(
                src_items,
                ledger_items,
                f"Ledger mismatch for {family}/{lang} against {rel_path}",
            )

    def test_zero_cross_family_numeric_collisions_above_zero(self) -> None:
        errors_path = _REPO_ROOT / "BEJSON" / "data" / "errors.bejson"
        doc = json.loads(errors_path.read_text(encoding="utf-8"))
        fm = bejson_core_get_field_map(doc)

        code_owners: dict[int, str] = {}
        for row in doc["Values"]:
            num = int(row[fm["ERROR_NUMBER"]])
            family = str(row[fm["LIBRARY_FAMILY"]])
            if num <= 0:
                continue
            owner = code_owners.get(num)
            if owner is not None:
                self.assertEqual(
                    owner,
                    family,
                    f"Error code {num} is claimed by both '{owner}' and '{family}'",
                )
            else:
                code_owners[num] = family


    def test_core_module_matrix_and_parity_contract(self) -> None:
        import subprocess
        res = subprocess.run([sys.executable, str(_REPO_ROOT / "tools" / "module_matrix.py")], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"module_matrix.py failed:\n{res.stdout}\n{res.stderr}")
        contract_path = _REPO_ROOT / "dev" / "conformance" / "parity_contract.105a.bejson"
        self.assertTrue(contract_path.is_file(), "Missing parity_contract.105a.bejson")
        doc = json.loads(contract_path.read_text(encoding="utf-8"))
        from lib_bejson_Core_bejson_validator import validate_bejson
        validate_bejson(doc)
        fnames = [f["name"] for f in doc["Fields"]]
        for row in doc["Values"]:
            rec = dict(zip(fnames, row[1:]))
            if rec.get("in_scope") is False:
                self.assertTrue(rec.get("exclusion_owner"), f"Exclusion missing owner: {rec}")
                self.assertTrue(rec.get("exclusion_expiry"), f"Exclusion missing expiry: {rec}")

    def test_four_language_core_parity_constants_zero_drift(self) -> None:
        import subprocess
        res = subprocess.run(
            [sys.executable, str(_REPO_ROOT / "tools" / "gen_parity_constants.py"), "--check"],
            capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 0, f"gen_parity_constants.py --check failed:\n{res.stdout}\n{res.stderr}")


if __name__ == "__main__":
    unittest.main()

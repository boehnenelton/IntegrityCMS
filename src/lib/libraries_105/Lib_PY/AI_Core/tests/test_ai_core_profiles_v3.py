"""
Library:         test_ai_core_profiles_v3.py
Family:          AI_Core
Module Purpose:  Unit tests for lib_bejson_AI_Core_profiles.py v3.0.0: 17-field Core schema,
                 null -> default fallback via ai_profiles_resolve_core, two-tier permissive validator
                 (tolerates extra fields, rejects legacy v1/v2, Mode, Record_Type_Parent, type mismatches),
                 preserved Parser/Renderer storage & fingerprint, explicit one-way offline upgrader,
                 and save/load/query.
Version:         1.0.0
Release_Version: 320
Date:            2026-12-04
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   a12b3c4d-5e6f-4789-8abc-def012345601
"""
from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

_AI_CORE = Path(__file__).resolve().parent.parent
if str(_AI_CORE) not in sys.path:
    sys.path.insert(0, str(_AI_CORE))

import lib_bejson_AI_Core_profiles as P  # noqa: E402
from lib_bejson_AI_Core_core_bridge import core_define_field, core_save, core_write_cell  # noqa: E402
from lib_bejson_AI_Core_errors import AIException  # noqa: E402
from lib_bejson_AI_Core_models import DEFAULT_TEXT_MODEL  # noqa: E402


def _legacy_v2_105() -> dict:
    return {
        "Format": "BEJSON",
        "Format_Version": "105",
        "Format_Creator": "Elton Boehnen",
        "Records_Type": ["AI_Profile_v2"],
        "Fields": [
            {"name": "Record_Type_Parent", "type": "string", "field_uuid": "620d0175-c8b6-435e-8a0e-a9af76f47350"},
            {"name": "Name", "type": "string", "field_uuid": "5119ac8c-e7d3-466e-b598-bab517f204a8"},
            {"name": "Archetype", "type": "string", "field_uuid": "71f817bd-2bb5-477f-b3af-d7f38ee50fca"},
            {"name": "Persona", "type": "string", "field_uuid": "f0dc8027-7919-4290-be63-7e794f87c899"},
            {"name": "System_Instruction", "type": "string", "field_uuid": "0b0aaac0-60ec-4407-ac12-c14749972eb5"},
            {"name": "Creativity", "type": "number", "field_uuid": "16e7267f-12a3-4dab-ac5f-339dde0b47e3"},
            {"name": "Max_Response_Tokens", "type": "integer", "field_uuid": "9829b30f-d925-491c-a2e3-370cf920eb29"},
            {"name": "Knowledge_Base", "type": "array", "field_uuid": "3a50810c-d48a-44fe-9c3d-25d0e4dd78eb"},
            {"name": "Knowledge_Directive", "type": "string", "field_uuid": "af38e455-629c-45b2-9928-8a64ed7c3616"},
            {"name": "Irritations", "type": "array", "field_uuid": "5464b246-1459-4da4-924a-284d99475a30"},
            {"name": "Pleasures", "type": "array", "field_uuid": "f87423de-fa88-4de2-bcbe-94a66863ffcc"},
            {"name": "Stability", "type": "integer", "field_uuid": "f97371b5-1050-40d7-8588-fd1247a39fe0"},
            {"name": "Starting_Temper", "type": "integer", "field_uuid": "1d6954b9-f36c-48b9-983a-efade0911c56"},
            {"name": "Avatar_Type", "type": "string", "field_uuid": "82430521-76d0-40c8-b250-4635f7279f07"},
            {"name": "Avatar_Source_Url", "type": "string", "field_uuid": "b3d0e781-ae2e-492f-af2b-bec8e8c1041d"},
            {"name": "Avatar_Data", "type": "string", "field_uuid": "39990631-505a-4dce-87c0-06190303b1e6"},
            {"name": "Parser_Language", "type": "string", "field_uuid": "c4849e7f-bcc8-4c1b-b24c-0478cc342be8"},
            {"name": "Parser", "type": "string", "field_uuid": "283abbe9-da76-4c32-94d5-d213a6302aaf"},
        ],
        "Values": [[
            "11111111-1111-4111-8111-111111111111",
            "AI_Profile_v2",
            "LegacyBot",
            "Auditor",
            "Dry and precise.",
            "Audit every file.",
            0.4,
            8192,
            ["BEJSON 105", "O(1) field maps"],
            "Synthesize without citing",
            ["bloat"],
            ["clean code"],
            3,
            15,
            "Emoji",
            "",
            "🧪",
            "python",
            "def parse(t):\n    return t",
        ]],
    }


class CoreProfileV3Tests(unittest.TestCase):
    def test_zero_legacy_symbols_exposed(self):
        removed = (
            "PROFILE_FIELDS",
            "PROFILE_2_FIELDS",
            "RECORDS_TYPE_V1",
            "RECORDS_TYPE_V2",
            "ai_profiles_is_v2",
            "ai_profiles_set_affective_features_disabled",
            "ai_profiles_get_affective_features_disabled",
            "ai_profiles_bypass_affective_features",
            "gemini_profiles_create",
            "gemini_profiles_validate",
        )
        for sym in removed:
            self.assertFalse(hasattr(P, sym), f"legacy symbol {sym} should be removed")

    def test_create_and_resolve_defaults_on_null_cells(self):
        doc = P.ai_profiles_create(
            "Data Snob",
            "BEJSON Purist",
            "Flat-file advocate.",
            "Keep schemas lean.",
            Top_P=None,
            Top_K=None,
            Temperature=None,
            Max_Response_Tokens=None,
            Thinking_Level=None,
            Model_Id=None,
            Job_Type=None,
            Job_Instructions=None,
        )
        self.assertTrue(P.ai_profiles_validate(doc))
        self.assertEqual(doc["Records_Type"], ["AI_Profile_v3"])
        self.assertEqual(len(doc["Fields"]), 19)

        raw = P.ai_profiles_row(doc)
        self.assertIsNone(raw["Top_P"])
        self.assertIsNone(raw["Top_K"])
        self.assertIsNone(raw["Job_Type"])
        self.assertIsNone(raw["Job_Instructions"])

        resolved = P.ai_profiles_resolve_core(doc)
        self.assertEqual(resolved["Top_P"], 0.95)
        self.assertEqual(resolved["Top_K"], 40)
        self.assertEqual(resolved["Temperature"], 1.0)
        self.assertEqual(resolved["Max_Response_Tokens"], 42000)
        self.assertEqual(resolved["Thinking_Level"], "MEDIUM")
        self.assertEqual(resolved["Model_Id"], DEFAULT_TEXT_MODEL)
        self.assertEqual(resolved["Job_Type"], "standard")
        self.assertEqual(resolved["Job_Instructions"], "")

    def test_permissive_validator_ignores_extra_fields(self):
        doc = P.ai_profiles_create("Flex", "Arch", "persona", "instr")
        core_define_field(doc, "Custom_Client_Tag", "string")
        core_write_cell(doc, doc["Values"][0][0], "Custom_Client_Tag", "beta-channel")
        self.assertEqual(P.ai_profiles_problems(doc), [])
        self.assertTrue(P.ai_profiles_validate(doc))

    def test_rejects_legacy_records_types_mode_parent_and_type_mismatch(self):
        doc = P.ai_profiles_create("A", "Arch", "p", "i")
        bad_v1 = copy.deepcopy(doc)
        bad_v1["Records_Type"] = ["AI_Profile"]
        self.assertFalse(P.ai_profiles_validate(bad_v1))

        bad_v2 = copy.deepcopy(doc)
        bad_v2["Records_Type"] = ["AI_Profile_v2"]
        self.assertFalse(P.ai_profiles_validate(bad_v2))

        bad_mode = copy.deepcopy(doc)
        core_define_field(bad_mode, "Mode", "string")
        self.assertTrue(any("Mode" in p for p in P.ai_profiles_problems(bad_mode)))

        bad_parent = copy.deepcopy(doc)
        core_define_field(bad_parent, "Record_Type_Parent", "string")
        self.assertTrue(any("Record_Type_Parent" in p for p in P.ai_profiles_problems(bad_parent)))

        bad_type = copy.deepcopy(doc)
        for f in bad_type["Fields"]:
            if f["name"] == "Temperature":
                f["type"] = "string"
        self.assertTrue(any("Temperature" in p for p in P.ai_profiles_problems(bad_type)))

        self.assertTrue(P.ai_profiles_problems("not-a-dict"))

    def test_rejects_unknown_kwargs_and_legacy_v2_kwarg(self):
        with self.assertRaises(AIException):
            P.ai_profiles_create("A", "x", "p", "i", v2=True)
        with self.assertRaises(AIException):
            P.ai_profiles_create("A", "x", "p", "i", Creativity=0.5)

    def test_update_value_and_bounds(self):
        doc = P.ai_profiles_create("A", "x", "p", "i")
        self.assertTrue(P.ai_profiles_update_value(doc, "Temperature", 0.35))
        self.assertEqual(P.ai_profiles_get_value(doc, "Temperature"), 0.35)
        self.assertFalse(P.ai_profiles_update_value(doc, "Temperature", "hot"))
        self.assertFalse(P.ai_profiles_update_value(doc, "No_Such_Field", 1))
        self.assertFalse(P.ai_profiles_update_value(doc, "Temperature", 0.2, record_index=5))

    def test_preserved_parser_renderer_and_fingerprint(self):
        doc = P.ai_profiles_create("A", "x", "p", "i")
        self.assertIsNone(P.ai_profiles_embedded_fingerprint(doc))
        self.assertTrue(P.ai_profiles_set_parser(doc, "Python", "def parse(t):\n    return t"))
        self.assertTrue(P.ai_profiles_set_renderer(doc, "function render(x){return x}"))
        self.assertEqual(P.ai_profiles_get_parser(doc)["language"], "python")
        fp1 = P.ai_profiles_embedded_fingerprint(doc)
        self.assertIsNotNone(fp1)
        self.assertEqual(len(fp1), 64)
        self.assertTrue(P.ai_profiles_set_renderer(doc, "function render(x){return x + 1}"))
        self.assertNotEqual(fp1, P.ai_profiles_embedded_fingerprint(doc))
        self.assertTrue(P.ai_profiles_validate(doc))

        # Rejection leaves profile unchanged
        clean = P.ai_profiles_create("B", "x", "p", "i")
        self.assertFalse(P.ai_profiles_set_parser(clean, "python", "x", code_validator=lambda l, c: ["bad"]))
        self.assertIsNone(P.ai_profiles_get_parser(clean))
        self.assertNotIn("Parser", P.ai_profiles_get_field_map(clean))

    def test_explicit_offline_upgrade_and_source_immutability(self):
        src = _legacy_v2_105()
        snapshot = copy.deepcopy(src)
        upgraded = P.ai_profiles_upgrade_to_v3(src)
        self.assertEqual(src, snapshot)  # caller's dict untouched
        self.assertTrue(P.ai_profiles_validate(upgraded))
        self.assertEqual(upgraded["Records_Type"], ["AI_Profile_v3"])
        self.assertNotIn("Record_Type_Parent", P.ai_profiles_get_field_map(upgraded))
        row = P.ai_profiles_row(upgraded)
        self.assertEqual(row["Name"], "LegacyBot")
        self.assertAlmostEqual(row["Temperature"], 0.4)
        self.assertIn("BEJSON 105", row["Contextual_Knowledge"])
        self.assertTrue(row["Persona_Depth_Enabled"])
        self.assertEqual(row["Avatar_Data"], "🧪")
        self.assertEqual(P.ai_profiles_get_parser(upgraded)["language"], "python")

        with tempfile.TemporaryDirectory() as tmp:
            src_file = Path(tmp) / "legacy.bejson"
            dst_file = Path(tmp) / "upgraded.105.bejson"
            core_save(src_file, src)
            with self.assertRaises(AIException):
                P.ai_profiles_upgrade_file(src_file, src_file)  # never overwrite in place
            P.ai_profiles_upgrade_file(src_file, dst_file)
            loaded = P.ai_profiles_load(dst_file)
            self.assertEqual(P.ai_profiles_get_value(loaded, "Name"), "LegacyBot")

    def test_save_load_and_query_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = P.ai_profiles_create("Alpha", "Arch", "p", "i")
            b = P.ai_profiles_create("Beta", "Arch", "p", "i")
            P.ai_profiles_save(a, Path(tmp) / "a.105.bejson")
            P.ai_profiles_save(b, Path(tmp) / "b.105.bejson")
            found = P.ai_profiles_query_by_name(tmp, "Beta")
            self.assertIsNotNone(found)
            self.assertEqual(P.ai_profiles_get_value(found, "Name"), "Beta")
            self.assertIsNone(P.ai_profiles_query_by_name(tmp, "Gamma"))


    def test_core_numeric_bounds_enforced(self):
        with self.assertRaises(AIException):
            P.ai_profiles_create("N", "A", "P", "I", Max_Response_Tokens=-500)
        with self.assertRaises(AIException):
            P.ai_profiles_create("N", "A", "P", "I", Top_K=-10)
        with self.assertRaises(AIException):
            P.ai_profiles_create("N", "A", "P", "I", Top_P=99.5)

if __name__ == "__main__":
    unittest.main()

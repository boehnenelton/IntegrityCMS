"""
Library:         test_ai_core_profiles_agents.py
Family:          AI_Core
Module Purpose:  Unit tests for lib_bejson_AI_Core_profiles_agents.py v1.0.0: opt-in subagent
                 attachment, boolean gate isolation, enum/bound validation, model inheritance vs
                 override resolution, and deterministic handoff payload generation.
Version:         1.0.0
Release_Version: 320
Date:            2026-12-04
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   c34d5e6f-7081-49ab-acde-f01234567803
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

_AI_CORE = Path(__file__).resolve().parent.parent
if str(_AI_CORE) not in sys.path:
    sys.path.insert(0, str(_AI_CORE))

import lib_bejson_AI_Core_profiles as P  # noqa: E402
import lib_bejson_AI_Core_profiles_agents as A  # noqa: E402
from lib_bejson_AI_Core_errors import AIException  # noqa: E402


class SubagentProfileTests(unittest.TestCase):
    def _base(self):
        return P.ai_profiles_create(
            "Leethaxor69",
            "Ruthless Code Sentinel",
            "Impatient hacker prodigy.",
            "Tear apart sloppy code.",
            Model_Id="gemini-3.6-flash",
        )

    def test_disabled_by_default_and_gate_isolation(self):
        doc = self._base()
        self.assertFalse(A.ai_profile_agents_is_enabled(doc))
        self.assertIsNone(A.ai_profile_agents_resolve(doc))
        with self.assertRaises(AIException):
            A.ai_profile_agents_build_handoff(doc, "Audit repo")

        A.ai_profile_agents_attach(doc, {
            "Subagents_Enabled": False,
            "Subagent_Role": "Auditor",
            "Max_Turn_Budget": 5,
        })
        self.assertFalse(A.ai_profile_agents_is_enabled(doc))
        self.assertIsNone(A.ai_profile_agents_resolve(doc))

    def test_attach_resolve_and_build_handoff(self):
        doc = self._base()
        A.ai_profile_agents_attach(doc, {
            "Subagents_Enabled": True,
            "Subagent_Role": "Security & Code Teardown Sentinel",
            "Subagent_Description": "Read-only static audit worker.",
            "Workspace_Mode": "branch",
            "Model_Override": "inherit",
            "Tool_Allowlist": ["view_file", "run_command"],
            "Max_Concurrent_Subagents": 2,
            "Max_Turn_Budget": 8,
            "Handoff_Schema": "BEJSON_Audit_Finding_105",
        })
        self.assertEqual(A.ai_profile_agents_validate(doc), [])
        self.assertTrue(A.ai_profile_agents_is_enabled(doc))
        resolved = A.ai_profile_agents_resolve(doc)
        self.assertEqual(resolved["Workspace_Mode"], "branch")
        self.assertEqual(resolved["Max_Turn_Budget"], 8)

        handoff = A.ai_profile_agents_build_handoff(doc, "Audit Chat105 for O(n) loops")
        self.assertEqual(handoff["role"], "Security & Code Teardown Sentinel")
        self.assertEqual(handoff["workspace_mode"], "branch")
        self.assertEqual(handoff["model"], "gemini-3.6-flash")
        self.assertEqual(handoff["tool_allowlist"], ["view_file", "run_command"])
        self.assertEqual(handoff["max_turn_budget"], 8)
        self.assertEqual(handoff["handoff_schema"], "BEJSON_Audit_Finding_105")
        self.assertIn("Name: Leethaxor69", handoff["system_instruction"])

    def test_validation_rejects_bad_workspace_or_bounds(self):
        doc = self._base()
        with self.assertRaises(AIException):
            A.ai_profile_agents_attach(doc, {"Subagents_Enabled": True, "Workspace_Mode": "invalid"})
        with self.assertRaises(AIException):
            A.ai_profile_agents_attach(doc, {"Subagents_Enabled": True, "Max_Concurrent_Subagents": 0})
        with self.assertRaises(AIException):
            A.ai_profile_agents_attach(doc, {"Subagents_Enabled": True, "Max_Turn_Budget": 51})


    def test_partial_reattach_and_atomic_rollback(self):
        doc = self._base()
        A.ai_profile_agents_attach(doc, {
            "Subagents_Enabled": True,
            "Subagent_Role": "Auditor",
            "Tool_Allowlist": ["view_file"],
            "Max_Turn_Budget": 12,
        })
        A.ai_profile_agents_attach(doc, {"Max_Turn_Budget": 6})
        self.assertEqual(P.ai_profiles_get_value(doc, "Subagent_Role"), "Auditor")
        self.assertEqual(P.ai_profiles_get_value(doc, "Tool_Allowlist"), ["view_file"])
        self.assertEqual(P.ai_profiles_get_value(doc, "Max_Turn_Budget"), 6)

        clean = self._base()
        with self.assertRaises(AIException):
            A.ai_profile_agents_attach(clean, {"Subagents_Enabled": True, "Workspace_Mode": "bogus"})
        self.assertNotIn("Workspace_Mode", P.ai_profiles_get_field_map(clean))

if __name__ == "__main__":
    unittest.main()

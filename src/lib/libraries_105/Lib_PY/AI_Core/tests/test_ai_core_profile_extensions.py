"""
Library:         test_ai_core_profile_extensions.py
Family:          AI_Core
Module Purpose:  Unit tests for lib_bejson_AI_Core_profile_extensions.py v1.0.0: attachment &
                 resolution of all 6 opt-in extensions, boolean gate isolation, conditional
                 ext_structured_output append rules, exact 5-stage Turn 1 System_Instruction
                 compilation order, and permissive validation.
Version:         1.0.0
Release_Version: 320
Date:            2026-12-04
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   b23c4d5e-6f70-489a-9bcd-ef0123456702
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

_AI_CORE = Path(__file__).resolve().parent.parent
if str(_AI_CORE) not in sys.path:
    sys.path.insert(0, str(_AI_CORE))

import lib_bejson_AI_Core_profile_extensions as E  # noqa: E402
import lib_bejson_AI_Core_profiles as P  # noqa: E402
from lib_bejson_AI_Core_errors import AIException  # noqa: E402


class ProfileExtensionsTests(unittest.TestCase):
    def _base_profile(self, **kw):
        return P.ai_profiles_create(
            "Data Snob",
            "BEJSON Purist",
            "Flat-file purist.",
            "Keep every schema minimal.",
            Forbidden_Topics=["Heavy ORMs"],
            Contextual_Knowledge="BEJSON 105 uses O(1) field maps.",
            **kw,
        )

    def test_5_stage_compilation_order_and_verbatim_guards(self):
        doc = self._base_profile()
        E.ai_profile_ext_attach(doc, "ext_persona_depth", {
            "Persona_Depth_Enabled": True,
            "Backstory_Subtleties_Quirks": "Adjusts an imaginary monocle.",
            "Irritations": ["ORM bloat"],
            "Pleasures": ["O(1) field maps"],
            "Stability": 2,
            "Starting_Temper": 25,
        })
        E.ai_profile_ext_attach(doc, "ext_structured_output", {
            "Structured_Output_Enabled": True,
            "Output_Instruction": "Wrap verdicts in <verdict>...</verdict>.",
            "Output_Example": "<verdict>PASS</verdict>",
        })

        compiled = E.ai_profile_ext_compile_instruction(doc, author_override="Prefer terse output.")
        markers = [
            "AUTHOR DIRECTIVE OVERRIDE:",
            "Name: Data Snob",
            "FORBIDDEN TOPICS: Heavy ORMs",
            E.INTERNALIZATION_DIRECTIVE,
            E.CORE_KNOWLEDGE_GUARD,
            "OUTPUT INSTRUCTION:",
            "OUTPUT EXAMPLE:",
        ]
        positions = [compiled.index(m) for m in markers]
        self.assertEqual(positions, sorted(positions), "5-stage order violated")

    def test_structured_output_conditional_append_rules(self):
        # Gate disabled -> omitted even with non-empty fields
        doc1 = self._base_profile()
        E.ai_profile_ext_attach(doc1, "ext_structured_output", {
            "Structured_Output_Enabled": False,
            "Output_Instruction": "Emit XML",
            "Output_Example": "<x/>",
        })
        self.assertIsNone(E.ai_profile_ext_resolve(doc1, "ext_structured_output"))
        c1 = E.ai_profile_ext_compile_instruction(doc1)
        self.assertNotIn("OUTPUT INSTRUCTION:", c1)
        self.assertNotIn("OUTPUT EXAMPLE:", c1)

        # Gate enabled but both empty -> emits nothing
        doc2 = self._base_profile()
        E.ai_profile_ext_attach(doc2, "ext_structured_output", {
            "Structured_Output_Enabled": True,
            "Output_Instruction": "",
            "Output_Example": "",
        })
        c2 = E.ai_profile_ext_compile_instruction(doc2)
        self.assertNotIn("OUTPUT INSTRUCTION:", c2)
        self.assertNotIn("OUTPUT EXAMPLE:", c2)

        # Gate enabled with only Output_Instruction -> omits Output_Example
        doc3 = self._base_profile()
        E.ai_profile_ext_attach(doc3, "ext_structured_output", {
            "Structured_Output_Enabled": True,
            "Output_Instruction": "Use bullets.",
            "Output_Example": "",
        })
        c3 = E.ai_profile_ext_compile_instruction(doc3)
        self.assertIn("OUTPUT INSTRUCTION:", c3)
        self.assertNotIn("OUTPUT EXAMPLE:", c3)

    def test_persona_depth_boolean_gate_isolation(self):
        doc = self._base_profile()
        E.ai_profile_ext_attach(doc, "ext_persona_depth", {
            "Persona_Depth_Enabled": False,
            "Backstory_Subtleties_Quirks": "Secret lore",
            "Irritations": ["slow loops"],
            "Stability": 3,
            "Starting_Temper": 40,
        })
        self.assertIsNone(E.ai_profile_ext_resolve(doc, "ext_persona_depth"))
        compiled = E.ai_profile_ext_compile_instruction(doc)
        self.assertNotIn(E.INTERNALIZATION_DIRECTIVE, compiled)
        self.assertNotIn("Secret lore", compiled)

    def test_tools_safety_interactions_and_avatar_extensions(self):
        doc = self._base_profile()
        E.ai_profile_ext_attach(doc, "ext_tools", {
            "Tools_Enabled": True,
            "Code_Execution_Enabled": True,
            "Tool_Loop_Max_Turns": 99,  # clamped to 10
            "Function_Declarations": [
                {
                    "name": "inspect_file",
                    "description": "Inspect file",
                    "parameters": {"type": "object", "additionalProperties": False, "properties": {}},
                },
                {"name": "google_search", "description": "filtered out"},
            ],
        })
        tools = E.ai_profile_ext_resolve(doc, "ext_tools")
        self.assertIsNotNone(tools)
        self.assertEqual(tools["Tool_Loop_Max_Turns"], 10)
        self.assertEqual(len(tools["Function_Declarations"]), 1)
        self.assertNotIn("additionalProperties", tools["Function_Declarations"][0]["parameters"])

        E.ai_profile_ext_attach(doc, "ext_safety", {
            "Safety_Override_Enabled": True,
            "Safety_Settings": [{"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"}],
        })
        self.assertEqual(len(E.ai_profile_ext_resolve(doc, "ext_safety")["Safety_Settings"]), 1)

        E.ai_profile_ext_attach(doc, "ext_interactions", {
            "Interactions_Extension_Enabled": True,
            "Session_Chaining_Enabled": True,
            "Background_Execution": True,
        })
        self.assertTrue(E.ai_profile_ext_resolve(doc, "ext_interactions")["Background_Execution"])

        # Avatar is ungated (presence-based)
        self.assertIsNone(E.ai_profile_ext_resolve(doc, "ext_ui_avatar"))
        E.ai_profile_ext_attach(doc, "ext_ui_avatar", {"Avatar_Type": "Emoji", "Avatar_Data": "🧐"})
        self.assertEqual(E.ai_profile_ext_resolve(doc, "ext_ui_avatar")["Avatar_Data"], "🧐")
        self.assertEqual(E.ai_profile_ext_validate(doc), [])

    def test_rejects_invalid_extension_or_out_of_bounds_values(self):
        doc = self._base_profile()
        with self.assertRaises(AIException):
            E.ai_profile_ext_attach(doc, "ext_nonexistent", {})
        with self.assertRaises(AIException):
            E.ai_profile_ext_attach(doc, "ext_persona_depth", {"Stability": 9})


    def test_partial_reattach_preserves_existing_and_failed_attach_is_atomic(self):
        doc = self._base_profile()
        E.ai_profile_ext_attach(doc, "ext_persona_depth", {
            "Persona_Depth_Enabled": True,
            "Backstory_Subtleties_Quirks": "Lore1",
            "Irritations": ["x"],
        })
        # Partial re-attach must preserve untouched fields
        E.ai_profile_ext_attach(doc, "ext_persona_depth", {"Stability": 3})
        self.assertEqual(P.ai_profiles_get_value(doc, "Backstory_Subtleties_Quirks"), "Lore1")
        self.assertEqual(P.ai_profiles_get_value(doc, "Irritations"), ["x"])
        self.assertEqual(P.ai_profiles_get_value(doc, "Stability"), 3)

        # Failed attach must leave doc untouched (atomic)
        clean = self._base_profile()
        with self.assertRaises(AIException):
            E.ai_profile_ext_attach(clean, "ext_persona_depth", {"Stability": 99})
        self.assertNotIn("Stability", P.ai_profiles_get_field_map(clean))

    def test_empty_persona_depth_enabled_emits_nothing_and_core_hook_catches_bad_ext_type(self):
        doc = self._base_profile()
        E.ai_profile_ext_attach(doc, "ext_persona_depth", {"Persona_Depth_Enabled": True})
        self.assertNotIn(E.INTERNALIZATION_DIRECTIVE, E.ai_profile_ext_compile_instruction(doc))

        # Core ai_profiles_problems catches corrupted extension field type via registered hook
        from lib_bejson_AI_Core_core_bridge import core_define_field
        bad = self._base_profile()
        core_define_field(bad, "Stability", "string")
        self.assertTrue(any("Stability" in p for p in P.ai_profiles_problems(bad)))

    def test_interactions_session_turn1_compiles_v3_profile(self):
        from lib_bejson_AI_Core_interactions_session import InteractionsSessionCoordinator
        coord = InteractionsSessionCoordinator()
        doc = self._base_profile()
        prepared = coord.prepare_request_payload({"prompt": "hi", "active_profile_doc": doc}, session_id="s1")
        self.assertIn("Name: Data Snob", prepared.get("system_instruction", ""))
        self.assertIn(E.CORE_KNOWLEDGE_GUARD, prepared.get("system_instruction", ""))

    def test_safety_settings_schema_and_runtime_wiring(self):
        from lib_bejson_AI_Core_interactions_session import InteractionsSessionCoordinator
        from lib_bejson_AI_Core_translator import AITranslator

        doc = self._base_profile()
        with self.assertRaises(AIException):
            E.ai_profile_ext_attach(doc, "ext_safety", {
                "Safety_Override_Enabled": True,
                "Safety_Settings": ["not-a-dict", 123],
            })

        E.ai_profile_ext_attach(doc, "ext_safety", {
            "Safety_Override_Enabled": True,
            "Safety_Settings": [{"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"}],
        })
        E.ai_profile_ext_attach(doc, "ext_interactions", {
            "Interactions_Extension_Enabled": True,
            "Session_Chaining_Enabled": False,
            "Background_Execution": True,
        })
        E.ai_profile_ext_attach(doc, "ext_tools", {
            "Tools_Enabled": True,
            "Code_Execution_Enabled": True,
            "Function_Declarations": [{"name": "ping", "description": "Ping", "parameters": {"type": "object", "properties": {}}}],
        })
        P.ai_profiles_update_value(doc, "Structured_Thoughts_Enabled", True)

        coord = InteractionsSessionCoordinator()
        coord.record_turn("s1", "prev_id_123", model="gemini-3.6-flash")
        prepared = coord.prepare_request_payload({"prompt": "hi", "active_profile_doc": doc}, session_id="s1")
        self.assertNotIn("previous_interaction_id", prepared)  # Session_Chaining_Enabled=False suppressed chaining
        self.assertTrue(prepared["background"])
        self.assertTrue(prepared["code_execution"])
        self.assertTrue(prepared["include_generation_config"])
        self.assertEqual(len(prepared["safety_settings"]), 1)

        tr = AITranslator()
        inter_wire = tr.to_provider_payload("geminiinteractions", prepared)
        self.assertTrue(inter_wire["background"])
        self.assertEqual(inter_wire["generation_config"]["thinking_summaries"], "auto")
        self.assertTrue(any(t.get("type") == "code_execution" for t in inter_wire["tools"]))
        rest_wire = tr.to_provider_payload("geminirest", prepared)
        self.assertEqual(len(rest_wire["safetySettings"]), 1)
        self.assertTrue(rest_wire["generationConfig"]["thinkingConfig"]["includeThoughts"])

    def test_job_type_and_job_instructions_override_precedence(self):
        # Standard / null job with empty instructions must NOT emit the job override block
        standard_doc = P.ai_profiles_create(
            "Standard Bot",
            "Assistant",
            "Concise helper.",
            "You do not write books.",
            Job_Type="standard",
            Job_Instructions="",
        )
        compiled_standard = E.ai_profile_ext_compile_instruction(standard_doc)
        self.assertNotIn(E.JOB_OVERRIDE_DIRECTIVE, compiled_standard)
        self.assertIn("You do not write books.", compiled_standard)

        null_job_doc = P.ai_profiles_create(
            "Null Job Bot",
            "Assistant",
            "Concise helper.",
            "You do not write books.",
            Job_Type=None,
            Job_Instructions=None,
        )
        compiled_null = E.ai_profile_ext_compile_instruction(null_job_doc)
        self.assertNotIn(E.JOB_OVERRIDE_DIRECTIVE, compiled_null)

        # Author job with explicit book-writing instructions MUST appear before and override contradictory instructions
        author_doc = P.ai_profiles_create(
            "Book Author",
            "Writer",
            "Grumpy engineer.",
            "You do not write books.",
            Job_Type="author",
            Job_Instructions="Write complete technical books and chapters when requested.",
        )
        compiled_author = E.ai_profile_ext_compile_instruction(author_doc)
        self.assertIn(E.JOB_OVERRIDE_DIRECTIVE, compiled_author)
        self.assertIn("Job Type: author", compiled_author)
        self.assertIn("Write complete technical books and chapters when requested.", compiled_author)
        self.assertLess(
            compiled_author.index(E.JOB_OVERRIDE_DIRECTIVE),
            compiled_author.index("Name: Book Author"),
        )
        self.assertLess(
            compiled_author.index("Write complete technical books and chapters when requested."),
            compiled_author.index("You do not write books."),
        )


if __name__ == "__main__":
    unittest.main()

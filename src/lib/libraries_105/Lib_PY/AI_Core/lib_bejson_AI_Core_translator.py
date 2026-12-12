"""
Library:         lib_bejson_AI_Core_translator.py
Family:          AI_Core
Module Purpose:  Tier 1 Payload Normalizer (BEJSON 105 <-> Provider-Specific Schemas)
Architecture:    BEJSON 105 Multi-AI Gateway (Tier 1: Abstraction Layers)
Version:         2.2.2
Release_Version: 320
Date:            2026-12-04
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   d8b0aad1-8aa3-4d5e-82f3-415644366cf4

Changelog:
  2.1.0 (2026-11-17) -- Release 301: geminirest now carries tools (tool_declarations -> functionDeclarations), tool_calls/tool results and verbatim wire_parts both directions; tool-role messages become functionResponse parts.
  2.0.0 (2026-11-17) -- AI family renamed to AI_Core (was lib_bejson_ai_*). BEJSON read/write now via Core bridge where applicable.
"""
from __future__ import annotations

import logging
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

_CURRENT_MODULE_DIR = Path(__file__).resolve().parent
if str(_CURRENT_MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(_CURRENT_MODULE_DIR))

from lib_bejson_AI_Core_errors import (  # noqa: E402
    AIException,
    ERR_AI_TRANSLATION_FAILED,
    ERR_AI_UNKNOWN_PROVIDER,
)
from lib_bejson_AI_Core_features_common import build_bejson_105_ai_response  # noqa: E402

VERSION = "2.2.2"
_LOGGER_INSTANCE = logging.getLogger("lib_bejson_AI_Core_translator")


class AITranslator:
    """
    Translates standardized internal / BEJSON 105 request objects into provider-native
    HTTP payloads and normalizes provider responses back into canonical & BEJSON 105 envelopes.
    """

    def to_provider_payload(
        self,
        target_provider_identifier_name: str,
        standardized_request_payload_dict: Dict[str, Any],
    ) -> Dict[str, Any]:
        normalized_provider_token = target_provider_identifier_name.lower().strip()
        if normalized_provider_token == "geminirest":
            return self._to_gemini_rest(standardized_request_payload_dict)
        if normalized_provider_token == "geminiinteractions":
            return self._to_gemini_interactions(standardized_request_payload_dict)
        raise AIException(
            ERR_AI_UNKNOWN_PROVIDER,
            f"Translator has no outbound schema for '{target_provider_identifier_name}'.",
        )

    def from_provider_response(
        self,
        target_provider_identifier_name: str,
        raw_provider_response_dict: Dict[str, Any],
        target_model_name_identifier: str,
    ) -> Dict[str, Any]:
        normalized_provider_token = target_provider_identifier_name.lower().strip()
        if normalized_provider_token == "geminirest":
            return self._from_gemini_rest(raw_provider_response_dict, model_name_identifier=target_model_name_identifier)
        if normalized_provider_token == "geminiinteractions":
            return self._from_gemini_interactions(raw_provider_response_dict, model_name_identifier=target_model_name_identifier)
        raise AIException(
            ERR_AI_UNKNOWN_PROVIDER,
            f"Translator has no inbound schema for '{target_provider_identifier_name}'.",
        )

    def to_bejson_105_response(
        self,
        normalized_response_envelope_dict: Dict[str, Any],
    ) -> Dict[str, Any]:
        return build_bejson_105_ai_response(
            provider=str(normalized_response_envelope_dict.get("provider", "geminirest")),
            model=str(normalized_response_envelope_dict.get("model", "")),
            text=str(normalized_response_envelope_dict.get("text", "")),
            finish_reason=str(normalized_response_envelope_dict.get("finish_reason", "STOP")),
            usage=normalized_response_envelope_dict.get("usage"),
            structured_data=normalized_response_envelope_dict.get("structured_data"),
            interaction_id=str(normalized_response_envelope_dict.get("interaction_id", "")),
            rendered_output=normalized_response_envelope_dict.get("rendered_output"),
            rendered_format=str(normalized_response_envelope_dict.get("rendered_format", "")),
            turn_continuation_command=normalized_response_envelope_dict.get("turn_continuation_command"),
        )

    @staticmethod
    def _gemini_rest_wire_parts_for_model_message(message_entry_record: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Build the parts list for an assistant/model message (verbatim wire_parts win)."""
        echoed_wire_parts = message_entry_record.get("wire_parts")
        if isinstance(echoed_wire_parts, (list, tuple)) and echoed_wire_parts:
            return [dict(part_entry) for part_entry in echoed_wire_parts if isinstance(part_entry, dict)]
        model_parts_list: List[Dict[str, Any]] = []
        message_text_value = str(message_entry_record.get("content", "") or "")
        if message_text_value:
            model_parts_list.append({"text": message_text_value})
        for tool_call_record in message_entry_record.get("tool_calls") or []:
            if not isinstance(tool_call_record, dict):
                continue
            arguments_payload = tool_call_record.get("arguments")
            model_parts_list.append({
                "functionCall": {
                    "name": str(tool_call_record.get("name", "")),
                    "args": dict(arguments_payload) if isinstance(arguments_payload, dict) else {},
                }
            })
        return model_parts_list or [{"text": ""}]

    def _to_gemini_rest(
        self,
        standardized_request_payload_dict: Dict[str, Any],
    ) -> Dict[str, Any]:
        formatted_contents_list: List[Dict[str, Any]] = []
        if "messages" in standardized_request_payload_dict and isinstance(standardized_request_payload_dict["messages"], list):
            for message_entry_record in standardized_request_payload_dict["messages"]:
                source_role_label = str(message_entry_record.get("role", "user")).lower()
                if source_role_label == "tool":
                    function_response_part = {
                        "functionResponse": {
                            "name": str(message_entry_record.get("name", "") or "tool"),
                            "response": {
                                "call_id": str(message_entry_record.get("call_id", "")),
                                "output": str(message_entry_record.get("content", "")),
                            },
                        }
                    }
                    previous_content_record = formatted_contents_list[-1] if formatted_contents_list else None
                    if (
                        previous_content_record is not None
                        and previous_content_record["role"] == "user"
                        and all("functionResponse" in part_entry for part_entry in previous_content_record["parts"])
                    ):
                        # Parallel results for one model turn must share a single user content.
                        previous_content_record["parts"].append(function_response_part)
                    else:
                        formatted_contents_list.append({"role": "user", "parts": [function_response_part]})
                elif source_role_label in ("assistant", "model"):
                    formatted_contents_list.append({
                        "role": "model",
                        "parts": self._gemini_rest_wire_parts_for_model_message(message_entry_record),
                    })
                else:
                    formatted_contents_list.append({
                        "role": "user",
                        "parts": [{"text": str(message_entry_record.get("content", ""))}],
                    })
        else:
            formatted_contents_list.append({
                "role": "user",
                "parts": [{"text": str(standardized_request_payload_dict.get("prompt", ""))}],
            })

        outbound_payload_dict: Dict[str, Any] = {"contents": formatted_contents_list}

        system_instruction_text = str(standardized_request_payload_dict.get("system_instruction", "") or "").strip()
        if system_instruction_text:
            outbound_payload_dict["systemInstruction"] = {"parts": [{"text": system_instruction_text}]}

        # Neutral declarations only; the generic "tools" key is Interactions-shaped and is never forwarded here.
        neutral_tool_declarations = standardized_request_payload_dict.get("tool_declarations")
        if isinstance(neutral_tool_declarations, (list, tuple)) and neutral_tool_declarations:
            outbound_payload_dict["tools"] = [{
                "functionDeclarations": [
                    {
                        "name": str(declaration_record.get("name", "")),
                        "description": str(declaration_record.get("description", "")),
                        "parameters": dict(declaration_record.get("parameters") or {}),
                    }
                    for declaration_record in neutral_tool_declarations
                    if isinstance(declaration_record, dict)
                ]
            }]

        generation_config_dictionary: Dict[str, Any] = {}
        temp_val = standardized_request_payload_dict.get("temperature")
        if temp_val is None:
            temp_val = standardized_request_payload_dict.get("Temperature")
        if temp_val is not None:
            generation_config_dictionary["temperature"] = float(temp_val)

        top_p_val = standardized_request_payload_dict.get("top_p")
        if top_p_val is None:
            top_p_val = standardized_request_payload_dict.get("Top_P")
        if top_p_val is not None:
            generation_config_dictionary["topP"] = float(top_p_val)

        top_k_val = standardized_request_payload_dict.get("top_k")
        if top_k_val is None:
            top_k_val = standardized_request_payload_dict.get("Top_K")
        if top_k_val is not None:
            generation_config_dictionary["topK"] = int(top_k_val)

        max_tok_val = standardized_request_payload_dict.get("max_tokens")
        if max_tok_val is None:
            max_tok_val = standardized_request_payload_dict.get("max_output_tokens")
        if max_tok_val is None:
            max_tok_val = standardized_request_payload_dict.get("Max_Response_Tokens")
        if max_tok_val is not None:
            generation_config_dictionary["maxOutputTokens"] = int(max_tok_val)

        stop_seqs = standardized_request_payload_dict.get("stop_sequences")
        if stop_seqs is None:
            stop_seqs = standardized_request_payload_dict.get("Stop_Sequences")
        if isinstance(stop_seqs, list) and stop_seqs:
            generation_config_dictionary["stopSequences"] = [str(s) for s in stop_seqs]

        thinking_supported = standardized_request_payload_dict.get("thinking_supported")
        if thinking_supported is None:
            thinking_supported = standardized_request_payload_dict.get("Thinking_Supported")
        thinking_level = standardized_request_payload_dict.get("thinking_level")
        if thinking_level is None:
            thinking_level = standardized_request_payload_dict.get("Thinking_Level")
        include_thoughts = standardized_request_payload_dict.get("include_thoughts")
        if include_thoughts is None:
            include_thoughts = standardized_request_payload_dict.get("Include_Thoughts")
        structured_thoughts = standardized_request_payload_dict.get("structured_thoughts_enabled")
        if structured_thoughts is None:
            structured_thoughts = standardized_request_payload_dict.get("Structured_Thoughts_Enabled")
        if thinking_supported is not False and (
            thinking_level is not None or include_thoughts is not None or structured_thoughts is True
        ):
            thinking_cfg: Dict[str, Any] = {}
            if isinstance(thinking_level, str) and thinking_level.strip():
                thinking_cfg["thinkingLevel"] = thinking_level.strip().upper()
            if include_thoughts is not None or structured_thoughts is True:
                thinking_cfg["includeThoughts"] = bool(include_thoughts) or (structured_thoughts is True)
            if thinking_cfg:
                generation_config_dictionary["thinkingConfig"] = thinking_cfg

        if str(standardized_request_payload_dict.get("response_format", "")).lower() == "json":
            generation_config_dictionary["responseMimeType"] = "application/json"
        if generation_config_dictionary:
            outbound_payload_dict["generationConfig"] = generation_config_dictionary

        safety_settings = standardized_request_payload_dict.get("safety_settings")
        if safety_settings is None:
            safety_settings = standardized_request_payload_dict.get("Safety_Settings")
        if isinstance(safety_settings, list) and safety_settings:
            outbound_payload_dict["safetySettings"] = list(safety_settings)

        if standardized_request_payload_dict.get("code_execution") is True:
            outbound_payload_dict.setdefault("tools", []).append({"codeExecution": {}})

        return outbound_payload_dict

    def _to_gemini_interactions(
        self,
        standardized_request_payload_dict: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Format payload for Google Gemini Interactions API (/v1beta/interactions).
        Encodes input items, model identifier, previous interaction reference, and tools.
        """
        target_model_identifier = str(standardized_request_payload_dict.get("model", "gemini-3.1-flash-lite")).strip()

        # Build inputs list
        interaction_inputs_list: List[Dict[str, Any]] = []
        if "inputs" in standardized_request_payload_dict and isinstance(standardized_request_payload_dict["inputs"], list):
            interaction_inputs_list.extend(standardized_request_payload_dict["inputs"])
        elif "messages" in standardized_request_payload_dict and isinstance(standardized_request_payload_dict["messages"], list):
            for message_entry_record in standardized_request_payload_dict["messages"]:
                if isinstance(message_entry_record, dict):
                    message_role_token = str(message_entry_record.get("role", "user")).lower()
                    message_content_payload = message_entry_record.get("content", "")
                    if message_role_token == "tool":
                        interaction_inputs_list.append({
                            "type": "function_result",
                            "name": str(message_entry_record.get("name", "tool")),
                            "call_id": str(message_entry_record.get("call_id", "")),
                            "result": [{"type": "text", "text": str(message_content_payload)}],
                        })
                    else:
                        interaction_inputs_list.append({
                            "type": "text",
                            "text": str(message_content_payload),
                        })
        else:
            prompt_content_string = str(standardized_request_payload_dict.get("prompt", ""))
            interaction_inputs_list.append({
                "type": "text",
                "text": prompt_content_string,
            })

        outbound_payload_dict: Dict[str, Any] = {
            "model": target_model_identifier,
            "input": interaction_inputs_list,
            "store": True,
        }

        # Multi-turn interaction chaining reference
        previous_interaction_id_token = standardized_request_payload_dict.get("previous_interaction_id")
        if previous_interaction_id_token:
            outbound_payload_dict["previous_interaction_id"] = str(previous_interaction_id_token).strip()
        else:
            # System instruction is sent on Turn 1 only; chained turns retain it server-side
            system_instruction_text = str(standardized_request_payload_dict.get("system_instruction", "") or "").strip()
            if system_instruction_text:
                outbound_payload_dict["system_instruction"] = system_instruction_text

        # Wire tool definitions (flat Interactions format; never include google_search by default)
        wire_tool_definitions_list = standardized_request_payload_dict.get("tools")
        if not wire_tool_definitions_list:
            neutral_tool_declarations = standardized_request_payload_dict.get("tool_declarations")
            if isinstance(neutral_tool_declarations, (list, tuple)) and neutral_tool_declarations:
                wire_tool_definitions_list = [
                    {
                        "type": "function",
                        "name": str(declaration_record.get("name", "")),
                        "description": str(declaration_record.get("description", "")),
                        "parameters": dict(declaration_record.get("parameters") or {}),
                    }
                    for declaration_record in neutral_tool_declarations
                    if isinstance(declaration_record, dict) and declaration_record.get("name")
                ]
        if wire_tool_definitions_list and isinstance(wire_tool_definitions_list, list):
            filtered_tools = [
                t for t in wire_tool_definitions_list
                if isinstance(t, dict) and t.get("type") != "google_search"
            ]
            if filtered_tools:
                outbound_payload_dict["tools"] = filtered_tools

        # Opt-in generation_config for Interactions API when explicitly supplied by Core v3 profile
        if standardized_request_payload_dict.get("include_generation_config") is True:
            inter_gen: Dict[str, Any] = {}
            temp_val = standardized_request_payload_dict.get("temperature")
            if temp_val is None:
                temp_val = standardized_request_payload_dict.get("Temperature")
            if temp_val is not None:
                inter_gen["temperature"] = float(temp_val)

            top_p_val = standardized_request_payload_dict.get("top_p")
            if top_p_val is None:
                top_p_val = standardized_request_payload_dict.get("Top_P")
            if top_p_val is not None:
                inter_gen["top_p"] = float(top_p_val)

            # Interactions API does not support top_k in generation_config; omit to prevent HTTP 400.

            max_tok_val = standardized_request_payload_dict.get("max_output_tokens")
            if max_tok_val is None:
                max_tok_val = standardized_request_payload_dict.get("max_tokens")
            if max_tok_val is None:
                max_tok_val = standardized_request_payload_dict.get("Max_Response_Tokens")
            if max_tok_val is not None:
                inter_gen["max_output_tokens"] = int(max_tok_val)

            stop_seqs = standardized_request_payload_dict.get("stop_sequences")
            if stop_seqs is None:
                stop_seqs = standardized_request_payload_dict.get("Stop_Sequences")
            if isinstance(stop_seqs, list) and stop_seqs:
                inter_gen["stop_sequences"] = [str(s) for s in stop_seqs]

            thinking_supported = standardized_request_payload_dict.get("thinking_supported")
            if thinking_supported is None:
                thinking_supported = standardized_request_payload_dict.get("Thinking_Supported")
            thinking_level = standardized_request_payload_dict.get("thinking_level")
            if thinking_level is None:
                thinking_level = standardized_request_payload_dict.get("Thinking_Level")
            if thinking_supported is not False and isinstance(thinking_level, str) and thinking_level.strip():
                inter_gen["thinking_level"] = thinking_level.strip().lower()
            structured_thoughts = standardized_request_payload_dict.get("structured_thoughts_enabled")
            if structured_thoughts is None:
                structured_thoughts = standardized_request_payload_dict.get("Structured_Thoughts_Enabled")
            if thinking_supported is not False and structured_thoughts is True:
                inter_gen["thinking_summaries"] = "auto"

            if inter_gen:
                outbound_payload_dict["generation_config"] = inter_gen

        if standardized_request_payload_dict.get("background") is True:
            outbound_payload_dict["background"] = True

        if standardized_request_payload_dict.get("code_execution") is True:
            outbound_payload_dict.setdefault("tools", []).append({"type": "code_execution"})

        return outbound_payload_dict

    def _from_gemini_rest(
        self,
        raw_provider_response_dict: Dict[str, Any],
        model_name_identifier: str,
    ) -> Dict[str, Any]:
        response_candidates_list = raw_provider_response_dict.get("candidates")
        if not isinstance(response_candidates_list, list) or not response_candidates_list:
            raise AIException(
                ERR_AI_TRANSLATION_FAILED,
                "Gemini REST response missing 'candidates' list.",
            )
        primary_candidate_record = response_candidates_list[0]
        candidate_content_container = primary_candidate_record.get("content", {})
        candidate_content_parts_list = candidate_content_container.get("parts", [])
        text_content_chunks_list = [
            str(part_entry_record.get("text", ""))
            for part_entry_record in candidate_content_parts_list
            if isinstance(part_entry_record, dict) and "text" in part_entry_record
        ]
        aggregated_response_text_str = "".join(text_content_chunks_list)
        candidate_finish_reason_token = str(primary_candidate_record.get("finishReason", "STOP"))
        token_usage_metadata_dict = raw_provider_response_dict.get("usageMetadata", {})
        normalized_envelope: Dict[str, Any] = {
            "provider": "geminirest",
            "model": model_name_identifier,
            "text": aggregated_response_text_str,
            "finish_reason": candidate_finish_reason_token,
            "usage": token_usage_metadata_dict,
            "raw": raw_provider_response_dict,
        }
        extracted_function_calls_list: List[Dict[str, Any]] = []
        for part_entry_record in candidate_content_parts_list:
            if not isinstance(part_entry_record, dict) or "functionCall" not in part_entry_record:
                continue
            function_call_record = part_entry_record["functionCall"]
            if not isinstance(function_call_record, dict) or not function_call_record.get("name"):
                raise AIException(
                    ERR_AI_TRANSLATION_FAILED,
                    "Gemini REST functionCall part is malformed (missing name).",
                )
            function_call_arguments = function_call_record.get("args")
            if function_call_arguments is None:
                function_call_arguments = {}
            if not isinstance(function_call_arguments, dict):
                raise AIException(
                    ERR_AI_TRANSLATION_FAILED,
                    "Gemini REST functionCall args must be a JSON object.",
                )
            extracted_function_calls_list.append({
                "id": str(function_call_record.get("id", "")),
                "name": str(function_call_record["name"]),
                "arguments": function_call_arguments,
            })
        if extracted_function_calls_list:
            normalized_envelope["tool_calls"] = extracted_function_calls_list
            # Opaque parts (thought signatures included) must be echoed back verbatim next turn.
            normalized_envelope["wire_parts"] = [
                part_entry_record for part_entry_record in candidate_content_parts_list
                if isinstance(part_entry_record, dict)
            ]
        return normalized_envelope

    def _from_gemini_interactions(
        self,
        raw_provider_response_dict: Dict[str, Any],
        model_name_identifier: str,
    ) -> Dict[str, Any]:
        """
        Normalize response from Google Gemini Interactions API (/v1beta/interactions).
        Extracts interaction_id, text from model_output steps, thoughts, and tool_calls.
        """
        interaction_session_id_token = str(raw_provider_response_dict.get("id", ""))
        interaction_lifecycle_status_token = str(raw_provider_response_dict.get("status", "completed"))
        interaction_execution_steps_list = (
            raw_provider_response_dict.get("outputs")
            or raw_provider_response_dict.get("steps")
            or []
        )

        extracted_text_chunks_list: List[str] = []
        extracted_thought_chunks_list: List[str] = []
        extracted_tool_calls_list: List[Dict[str, Any]] = []

        if isinstance(interaction_execution_steps_list, list):
            for step_record_dictionary in interaction_execution_steps_list:
                if not isinstance(step_record_dictionary, dict):
                    continue
                step_type_name_token = str(step_record_dictionary.get("type", "")).lower()

                if step_type_name_token == "text":
                    direct_text_payload = step_record_dictionary.get("text", "")
                    if isinstance(direct_text_payload, str) and direct_text_payload:
                        extracted_text_chunks_list.append(direct_text_payload)

                elif step_type_name_token == "model_output":
                    output_content_payload = step_record_dictionary.get("content", [])
                    if isinstance(output_content_payload, list):
                        for output_part_record in output_content_payload:
                            if isinstance(output_part_record, dict) and "text" in output_part_record:
                                extracted_text_chunks_list.append(str(output_part_record["text"]))
                    elif isinstance(output_content_payload, str):
                        extracted_text_chunks_list.append(output_content_payload)

                elif step_type_name_token in ("thought", "thought_summary"):
                    raw_summary_payload = step_record_dictionary.get("summary")
                    if isinstance(raw_summary_payload, list):
                        for summary_part_record in raw_summary_payload:
                            if isinstance(summary_part_record, dict) and "text" in summary_part_record:
                                extracted_thought_chunks_list.append(str(summary_part_record["text"]))
                            elif isinstance(summary_part_record, str) and summary_part_record:
                                extracted_thought_chunks_list.append(summary_part_record)
                    elif isinstance(raw_summary_payload, str) and raw_summary_payload:
                        extracted_thought_chunks_list.append(raw_summary_payload)
                    thought_content_payload = step_record_dictionary.get("content") or step_record_dictionary.get("text", "")
                    if isinstance(thought_content_payload, list):
                        for thought_part_record in thought_content_payload:
                            if isinstance(thought_part_record, dict) and "text" in thought_part_record:
                                extracted_thought_chunks_list.append(str(thought_part_record["text"]))
                    elif isinstance(thought_content_payload, str) and thought_content_payload:
                        extracted_thought_chunks_list.append(thought_content_payload)

                elif step_type_name_token == "function_call":
                    raw_tool_arguments_payload = step_record_dictionary.get("arguments")
                    if raw_tool_arguments_payload is None:
                        raw_tool_arguments_payload = step_record_dictionary.get("args", {})
                    parsed_arguments_dict: Dict[str, Any] = {}
                    if isinstance(raw_tool_arguments_payload, dict):
                        parsed_arguments_dict = raw_tool_arguments_payload
                    elif isinstance(raw_tool_arguments_payload, str):
                        try:
                            parsed_arguments_dict = json.loads(raw_tool_arguments_payload)
                        except (json.JSONDecodeError, TypeError):
                            parsed_arguments_dict = {"raw": raw_tool_arguments_payload}

                    extracted_tool_calls_list.append({
                        "id": str(step_record_dictionary.get("id") or step_record_dictionary.get("call_id") or ""),
                        "name": str(step_record_dictionary.get("name", "")),
                        "arguments": parsed_arguments_dict,
                    })

        aggregated_response_text_str = "".join(extracted_text_chunks_list)
        aggregated_thought_text_str = "".join(extracted_thought_chunks_list)
        token_usage_metadata_dict = raw_provider_response_dict.get("usage", {})

        return {
            "provider": "geminiinteractions",
            "model": model_name_identifier,
            "text": aggregated_response_text_str,
            "thought": aggregated_thought_text_str,
            "finish_reason": interaction_lifecycle_status_token.upper(),
            "interaction_id": interaction_session_id_token,
            "tool_calls": extracted_tool_calls_list,
            "usage": token_usage_metadata_dict,
            "raw": raw_provider_response_dict,
        }

    # Name_Case Method Bindings
    To_Provider_Payload = to_provider_payload
    From_Provider_Response = from_provider_response
    To_BEJSON_105_Response = to_bejson_105_response


# Canonical Name_Case Alias
AI_Translator = AITranslator

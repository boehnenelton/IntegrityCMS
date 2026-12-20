"""
Library:         lib_bejson_AI_Core_dispatcher.py
Family:          AI_Core
Module Purpose:  Tier 1 Master Ingress & Universal Router for the Multi-AI Provider Gateway
Architecture:    BEJSON 105 Multi-AI Gateway (Tier 1: Abstraction Layers)
Version:         2.2.0
Release_Version: 320
Date:            2026-12-05
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   60be5ba7-3226-40ce-b30b-78807b18b89b

Changelog:
  2.2.0 (2026-12-05) -- Added `paid_only`, `required_flags`, and `excluded_flags` key-selection/rotation parameters across dispatch and tool loops.
  2.1.0 (2026-11-17) -- Release 301: per-call tool_loop_enabled switch (False skips tooling injection and the internal tool loop, so a caller that executes tools itself never has AI_Core run them).
  2.0.0 (2026-11-17) -- AI family renamed to AI_Core (was lib_bejson_ai_*). BEJSON read/write now via Core bridge where applicable.
"""
from __future__ import annotations

import importlib
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

_CURRENT_MODULE_DIR = Path(__file__).resolve().parent
if str(_CURRENT_MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(_CURRENT_MODULE_DIR))

from lib_bejson_AI_Core_errors import (  # noqa: E402
    AIException,
    ERR_AI_HTTP_AUTH_FAILED,
    ERR_AI_HTTP_RATE_LIMITED,
    ERR_AI_HTTP_TIMEOUT,
    ERR_AI_PROVIDER_NOT_REGISTERED,
    ERR_AI_UNKNOWN_PROVIDER,
)
from lib_bejson_AI_Core_canvas_preview import (  # noqa: E402
    extract_canvas_preview_payload,
    inject_canvas_preview_context,
    is_canvas_preview_enabled,
)
from lib_bejson_AI_Core_client_base import BaseAIClient  # noqa: E402
from lib_bejson_AI_Core_client_geminiinteractions import GeminiInteractionsClient  # noqa: E402
from lib_bejson_AI_Core_client_geminirest import GeminiRestClient  # noqa: E402
from lib_bejson_AI_Core_features_common import normalize_inbound_payload  # noqa: E402
from lib_bejson_AI_Core_jit_key_handler import JITKeyHandler  # noqa: E402
from lib_bejson_AI_Core_extension_parser import ExtensionParserRegistry  # noqa: E402
from lib_bejson_AI_Core_models import Resolve_Model_Identifier  # noqa: E402
from lib_bejson_AI_Core_parser_registry import ParserRegistry  # noqa: E402
from lib_bejson_AI_Core_plugin_registry import PluginRegistry  # noqa: E402
from lib_bejson_AI_Core_postprocessor import AIPostprocessor  # noqa: E402
from lib_bejson_AI_Core_preprocessor import AIPreprocessor  # noqa: E402
from lib_bejson_AI_Core_renderer_registry import RendererRegistry  # noqa: E402
from lib_bejson_AI_Core_tooling_interactions import InteractionsToolingSystem  # noqa: E402
from lib_bejson_AI_Core_tooling_registry import ToolingRegistry  # noqa: E402
from lib_bejson_AI_Core_translator import AITranslator  # noqa: E402

_LOGGER_INSTANCE = logging.getLogger("lib_bejson_AI_Core_dispatcher")

VERSION = "2.2.0"


class AIDispatcher:
    """
    Master ingress router coordinating:
      Tier 1: Dispatcher -> Translator
      Tier 2: Preprocessor -> Postprocessor + ToolingRegistry + ParserRegistry + ExtensionParserRegistry + RendererRegistry
      Tier 3: JITKeyHandler + KeyRotator + BaseAIClient drivers (GeminiRestClient, GeminiInteractionsClient)
    """

    def __init__(
        self,
        preprocessor: Optional[AIPreprocessor] = None,
        postprocessor: Optional[AIPostprocessor] = None,
        translator: Optional[AITranslator] = None,
        key_handler: Optional[JITKeyHandler] = None,
        tooling_registry: Optional[ToolingRegistry] = None,
        parser_registry: Optional[ParserRegistry] = None,
        extension_parser_registry: Optional[ExtensionParserRegistry] = None,
        renderer_registry: Optional[RendererRegistry] = None,
        plugin_registry: Optional[PluginRegistry] = None,
        auto_register_defaults: bool = True,
        **extra_keyword_arguments: Any,
    ) -> None:
        self.preprocessor: AIPreprocessor = (
            preprocessor or extra_keyword_arguments.get("preprocessor_instance") or AIPreprocessor()
        )
        self.postprocessor: AIPostprocessor = (
            postprocessor or extra_keyword_arguments.get("postprocessor_instance") or AIPostprocessor()
        )
        self.translator: AITranslator = (
            translator or extra_keyword_arguments.get("translator_instance") or AITranslator()
        )
        self.key_handler: JITKeyHandler = (
            key_handler or extra_keyword_arguments.get("key_handler_instance") or JITKeyHandler()
        )
        self.tooling_registry: ToolingRegistry = (
            tooling_registry or extra_keyword_arguments.get("tooling_registry_instance") or ToolingRegistry()
        )
        self.parser_registry: ParserRegistry = (
            parser_registry
            or extra_keyword_arguments.get("parser_registry_instance")
            or ParserRegistry(config_manager_instance=self.tooling_registry.config_manager)
        )
        self.extension_parser_registry: ExtensionParserRegistry = (
            extension_parser_registry
            or extra_keyword_arguments.get("extension_parser_registry_instance")
            or ExtensionParserRegistry(config_manager_instance=self.tooling_registry.config_manager)
        )
        self.renderer_registry: RendererRegistry = (
            renderer_registry
            or extra_keyword_arguments.get("renderer_registry_instance")
            or RendererRegistry(config_manager_instance=self.tooling_registry.config_manager)
        )
        self.plugin_registry: PluginRegistry = (
            plugin_registry
            or extra_keyword_arguments.get("plugin_registry_instance")
            or PluginRegistry(config_manager_instance=self.tooling_registry.config_manager)
        )
        self._registered_providers_map: Dict[str, BaseAIClient] = {}

        auto_register_flag = (
            auto_register_defaults
            if "auto_register_defaults_flag" not in extra_keyword_arguments
            else bool(extra_keyword_arguments["auto_register_defaults_flag"])
        )
        if auto_register_flag:
            self.register_provider(GeminiRestClient())
            self.register_provider(GeminiInteractionsClient())
            # Ensure interactions tooling system is registered in tooling registry
            if "interactions_tools" not in self.tooling_registry.list_tooling_systems():
                self.tooling_registry.register_tooling_system(InteractionsToolingSystem())

    def register_provider(self, client_driver_instance: BaseAIClient) -> None:
        """Register a `BaseAIClient` driver under its canonical `provider_name`."""
        clean_provider_name_key = client_driver_instance.provider_name.lower().strip()
        self._registered_providers_map[clean_provider_name_key] = client_driver_instance

    def list_providers(self) -> List[str]:
        """Return sorted list of registered provider names."""
        return sorted(self._registered_providers_map.keys())

    def discover_providers(
        self,
        library_target_directory_path: Optional[Path] = None,
        allow_external_directory: bool = False,
    ) -> List[str]:
        """
        Scan directory for `lib_bejson_AI_Core_client_*.py` modules (excluding `base`)
        and return discovered provider names. Importing executes module code, so only the
        gateway's own package directory is scanned unless `allow_external_directory=True`.
        """
        target_directory = Path(library_target_directory_path) if library_target_directory_path else _CURRENT_MODULE_DIR
        if target_directory.resolve() != _CURRENT_MODULE_DIR and not allow_external_directory:
            raise AIException(
                ERR_AI_UNKNOWN_PROVIDER,
                f"Provider discovery outside the gateway package directory is disabled: {target_directory}",
            )
        discovered_provider_names_list: List[str] = []
        for file_candidate_path in sorted(target_directory.glob("lib_bejson_AI_Core_client_*.py")):
            module_file_stem = file_candidate_path.stem
            module_suffix_name = module_file_stem.replace("lib_bejson_AI_Core_client_", "", 1)
            if module_suffix_name == "base":
                continue
            importlib.import_module(module_file_stem)
            discovered_provider_names_list.append(module_suffix_name)
        return discovered_provider_names_list

    def _execute_client_call_with_key_rotation(
        self,
        client_driver_instance: BaseAIClient,
        target_provider_identifier_name: str,
        provider_wire_payload_dictionary: Dict[str, Any],
        resolved_model_identifier_name: str,
        vault_custom_file_path: Optional[Path] = None,
        explicit_api_keys_list: Optional[List[str]] = None,
        maximum_key_rotation_retries: int = 2,
        required_flags: Optional[List[str]] = None,
        excluded_flags: Optional[List[str]] = None,
        paid_only: bool = False,
    ) -> Dict[str, Any]:
        """Execute client call with automated JIT key injection, 429/401/403 rotation, and Interactions 400/503 recovery."""
        key_rotation_attempt_counter = 0
        active_wire_payload = dict(provider_wire_payload_dictionary)
        active_model_name = resolved_model_identifier_name
        tools_stripped = False
        failover_applied = False
        while True:
            key_rotation_attempt_counter += 1
            acquired_api_key_secret = self.key_handler.acquire_key(
                target_provider_identifier_name,
                vault_path=vault_custom_file_path,
                explicit_keys=explicit_api_keys_list,
                required_flags=required_flags,
                excluded_flags=excluded_flags,
                paid_only=paid_only,
            )
            try:
                raw_provider_response_dict = client_driver_instance.execute_call(
                    provider_payload=active_wire_payload,
                    api_key=acquired_api_key_secret,
                    model=active_model_name,
                )
                raw_provider_response_dict["_effective_model"] = active_model_name
                self.key_handler.record_success(acquired_api_key_secret)
                return raw_provider_response_dict
            except AIException as client_call_exception:
                err_msg_lower = str(client_call_exception).lower()
                if (
                    target_provider_identifier_name == "geminiinteractions"
                    and not tools_stripped
                    and active_wire_payload.get("tools")
                    and ("http 400" in err_msg_lower or ("http 429" in err_msg_lower and "quota" in err_msg_lower))
                ):
                    _LOGGER_INSTANCE.warning(
                        "Interactions API rejected tools; stripping tools and retrying."
                    )
                    active_wire_payload.pop("tools", None)
                    tools_stripped = True
                    continue
                if (
                    target_provider_identifier_name == "geminiinteractions"
                    and active_wire_payload.get("previous_interaction_id")
                    and ("404" in err_msg_lower or "not found" in err_msg_lower)
                ):
                    _LOGGER_INSTANCE.warning(
                        "Interactions API reported previous_interaction_id not found (HTTP 404); clearing stale interaction_id and retrying as fresh turn."
                    )
                    active_wire_payload.pop("previous_interaction_id", None)
                    continue
                if (
                    not failover_applied
                    and active_model_name == "gemini-3.8-flash"
                    and (
                        "503" in err_msg_lower
                        or "high demand" in err_msg_lower
                        or "unavailable" in err_msg_lower
                        or "timed out" in err_msg_lower
                        or client_call_exception.code == ERR_AI_HTTP_TIMEOUT
                    )
                ):
                    _LOGGER_INSTANCE.warning(
                        "Model 'gemini-3.8-flash' hit upstream error/timeout; failing over to 'gemini-3.6-flash'."
                    )
                    active_model_name = "gemini-3.6-flash"
                    if "model" in active_wire_payload:
                        active_wire_payload["model"] = "gemini-3.6-flash"
                    failover_applied = True
                    continue
                if client_call_exception.code == ERR_AI_HTTP_RATE_LIMITED and key_rotation_attempt_counter <= maximum_key_rotation_retries:
                    _LOGGER_INSTANCE.warning(
                        "Provider '%s' rate limited (attempt %d); rotating key.",
                        target_provider_identifier_name,
                        key_rotation_attempt_counter,
                    )
                    self.key_handler.mark_rate_limited(acquired_api_key_secret)
                    continue
                if client_call_exception.code == ERR_AI_HTTP_AUTH_FAILED and key_rotation_attempt_counter <= maximum_key_rotation_retries:
                    _LOGGER_INSTANCE.warning(
                        "Provider '%s' auth failure (attempt %d); quarantining key and rotating.",
                        target_provider_identifier_name,
                        key_rotation_attempt_counter,
                    )
                    self.key_handler.quarantine_key(acquired_api_key_secret)
                    continue
                _LOGGER_INSTANCE.error(
                    "Provider '%s' call failed with code %s.",
                    target_provider_identifier_name,
                    client_call_exception.code,
                )
                self.key_handler.record_error(acquired_api_key_secret)
                raise

    def dispatch(
        self,
        payload: Dict[str, Any],
        provider: Optional[str] = None,
        model: Optional[str] = None,
        vault_path: Optional[Path] = None,
        explicit_keys: Optional[List[str]] = None,
        return_bejson_105: bool = False,
        stdout_routing: Optional[bool] = None,
        output_sink: Optional[Any] = None,
        max_key_retries: int = 2,
        tool_loop_enabled: bool = True,
        required_flags: Optional[List[str]] = None,
        excluded_flags: Optional[List[str]] = None,
        paid_only: bool = False,
        **extra_keyword_arguments: Any,
    ) -> Dict[str, Any]:
        """
        Execute the full 3-tier gateway pipeline for an inbound dict or BEJSON 105 AI_Request.
        Supports multi-turn tool loops, dynamic model resolution, and stdout routing.
        """
        normalized_request_payload = normalize_inbound_payload(
            payload or extra_keyword_arguments.get("incoming_request_payload")
        )
        configured_default_provider = str(
            self.tooling_registry.config_manager.get_setting("default_provider", "geminirest")
        )
        target_provider_identifier = (
            provider
            or extra_keyword_arguments.get("provider_name_override")
            or normalized_request_payload.get("provider")
            or configured_default_provider
        ).lower().strip()

        if target_provider_identifier not in self._registered_providers_map:
            raise AIException(
                ERR_AI_PROVIDER_NOT_REGISTERED,
                f"Provider '{target_provider_identifier}' is not registered. Available: {self.list_providers()}",
            )
        provider_client_instance = self._registered_providers_map[target_provider_identifier]
        configured_default_model = str(
            self.tooling_registry.config_manager.get_setting("default_model", provider_client_instance.default_model)
        )
        unresolved_model_token = str(
            model
            or extra_keyword_arguments.get("model_name_override")
            or normalized_request_payload.get("model")
            or configured_default_model
        )
        resolved_model_identifier_name = Resolve_Model_Identifier(unresolved_model_token)

        resolved_vault_file_path = vault_path or extra_keyword_arguments.get("vault_file_path_override")
        resolved_explicit_keys = explicit_keys or extra_keyword_arguments.get("explicit_api_keys_list")
        resolved_return_bejson_105_flag = (
            return_bejson_105
            if "return_bejson_105_flag" not in extra_keyword_arguments
            else bool(extra_keyword_arguments["return_bejson_105_flag"])
        )
        configured_stdout_routing = bool(
            self.tooling_registry.config_manager.get_setting("stdout_routing", False)
        )
        resolved_stdout_routing_flag = (
            bool(extra_keyword_arguments["stdout_routing_flag"])
            if "stdout_routing_flag" in extra_keyword_arguments
            else (bool(stdout_routing) if stdout_routing is not None else configured_stdout_routing)
        )
        resolved_stdout_destination_sink = output_sink or extra_keyword_arguments.get("stdout_destination_sink")
        resolved_maximum_key_retries = (
            max_key_retries
            if "maximum_key_rotation_retries" not in extra_keyword_arguments
            else int(extra_keyword_arguments["maximum_key_rotation_retries"])
        )
        resolved_required_flags = (
            required_flags
            if required_flags is not None
            else (
                extra_keyword_arguments.get("required_flags")
                or normalized_request_payload.get("required_flags")
            )
        )
        resolved_excluded_flags = (
            excluded_flags
            if excluded_flags is not None
            else (
                extra_keyword_arguments.get("excluded_flags")
                or normalized_request_payload.get("excluded_flags")
            )
        )
        resolved_paid_only_flag = bool(
            paid_only
            or extra_keyword_arguments.get("paid_only", False)
            or normalized_request_payload.get("paid_only", False)
        )

        # Tier 2 Inbound Gate (AIPreprocessor + Modular Pre-Parsers + Extension Pre-Parsers)
        preprocessed_request_payload = self.preprocessor.process(normalized_request_payload)
        if self.parser_registry.is_pre_parser_enabled():
            preprocessed_request_payload = self.parser_registry.execute_pre_parsers(preprocessed_request_payload)
        if self.extension_parser_registry.is_enabled():
            preprocessed_request_payload = self.extension_parser_registry.execute_extension_pre_parsers(preprocessed_request_payload)
        preprocessed_request_payload = self.plugin_registry.run_stage("pre", preprocessed_request_payload)

        # Tier 2 Web Preview Canvas Context Injection (when canvas_preview_enabled is True)
        canvas_preview_active_flag = is_canvas_preview_enabled(
            preprocessed_request_payload,
            self.tooling_registry.config_manager,
        )
        if canvas_preview_active_flag:
            preprocessed_request_payload = inject_canvas_preview_context(
                preprocessed_request_payload,
                config_manager=self.tooling_registry.config_manager,
                force=True,
            )

        # Tier 2 Tooling Gate & Injection
        # tool_loop_enabled=False: the caller executes tools itself; AI_Core must neither inject nor run any.
        active_tooling_subsystem = self.tooling_registry.get_active_system() if tool_loop_enabled else None
        if active_tooling_subsystem is not None and "tools" not in preprocessed_request_payload:
            compiled_provider_tools_list = active_tooling_subsystem.build_provider_tools()
            if compiled_provider_tools_list:
                preprocessed_request_payload["tools"] = compiled_provider_tools_list
        elif isinstance(preprocessed_request_payload.get("tools"), list) and not preprocessed_request_payload["tools"]:
            # Caller explicitly disabled tools for this turn (e.g. Direct Mode or all tools unchecked); strip empty array before wire send.
            preprocessed_request_payload.pop("tools", None)

        # Tier 1 Outbound Translation
        outbound_provider_wire_payload = self.translator.to_provider_payload(
            target_provider_identifier,
            preprocessed_request_payload,
        )

        # Tier 3 Initial Provider Execution
        raw_provider_response_dict = self._execute_client_call_with_key_rotation(
            client_driver_instance=provider_client_instance,
            target_provider_identifier_name=target_provider_identifier,
            provider_wire_payload_dictionary=outbound_provider_wire_payload,
            resolved_model_identifier_name=resolved_model_identifier_name,
            vault_custom_file_path=resolved_vault_file_path,
            explicit_api_keys_list=resolved_explicit_keys,
            maximum_key_rotation_retries=resolved_maximum_key_retries,
            required_flags=resolved_required_flags,
            excluded_flags=resolved_excluded_flags,
            paid_only=resolved_paid_only_flag,
        )

        # Tier 1 Initial Inbound Translation
        effective_model_identifier_name = (
            str(raw_provider_response_dict.get("_effective_model") or "")
            or resolved_model_identifier_name
        )
        normalized_response_envelope = self.translator.from_provider_response(
            target_provider_identifier,
            raw_provider_response_dict,
            target_model_name_identifier=effective_model_identifier_name,
        )

        # Multi-Turn Tool Execution Loop (boolean-gated via tool_loop_auto_enabled in ai_global_config.105a.bejson)
        executed_tool_calls_trace: List[Dict[str, Any]] = []
        tool_execution_roundtrip_counter = 0
        tool_loop_auto_enabled_flag = bool(
            self.tooling_registry.config_manager.get_setting("tool_loop_auto_enabled", True)
        )
        tool_trace_enabled_flag = bool(
            self.tooling_registry.config_manager.get_setting("tool_trace_enabled", True)
        )
        if active_tooling_subsystem is not None and tool_loop_auto_enabled_flag:
            maximum_tool_roundtrips_limit = int(
                self.tooling_registry.config_manager.get_setting("max_tool_roundtrips", 5)
            )

            while (
                normalized_response_envelope.get("tool_calls")
                and tool_execution_roundtrip_counter < maximum_tool_roundtrips_limit
            ):
                tool_execution_roundtrip_counter += 1
                pending_tool_calls_list = normalized_response_envelope["tool_calls"]
                interaction_session_id_token = normalized_response_envelope.get("interaction_id")

                tool_feedback_inputs_list: List[Dict[str, Any]] = []
                for single_tool_call_record in pending_tool_calls_list:
                    tool_execution_result_envelope = active_tooling_subsystem.execute_tool_call(
                        single_tool_call_record
                    )
                    result_blocks = tool_execution_result_envelope.get("result", [])
                    result_text_full = ""
                    if isinstance(result_blocks, list) and result_blocks:
                        first_block = result_blocks[0]
                        result_text_full = str(
                            first_block.get("text", "") if isinstance(first_block, dict) else first_block
                        )
                    if tool_trace_enabled_flag:
                        executed_tool_calls_trace.append({
                            "turn": tool_execution_roundtrip_counter,
                            "name": str(tool_execution_result_envelope.get("name", "")),
                            "call_id": str(tool_execution_result_envelope.get("call_id", "")),
                            "arguments": single_tool_call_record.get("arguments", {}),
                            "is_error": bool(tool_execution_result_envelope.get("is_error", False)),
                            "result_preview": result_text_full[:1000],
                            "result_output": result_text_full[:16000],
                        })
                    tool_feedback_inputs_list.append({
                        "type": "function_result",
                        "name": str(tool_execution_result_envelope.get("name", "")),
                        "call_id": str(tool_execution_result_envelope.get("call_id", "")),
                        "result": result_blocks,
                    })

                next_turn_request_payload: Dict[str, Any] = {
                    "model": effective_model_identifier_name,
                    "inputs": tool_feedback_inputs_list,
                }
                if interaction_session_id_token:
                    next_turn_request_payload["previous_interaction_id"] = interaction_session_id_token
                if "tools" in preprocessed_request_payload:
                    next_turn_request_payload["tools"] = preprocessed_request_payload["tools"]

                next_turn_wire_payload = self.translator.to_provider_payload(
                    target_provider_identifier,
                    next_turn_request_payload,
                )

                raw_next_turn_response = self._execute_client_call_with_key_rotation(
                    client_driver_instance=provider_client_instance,
                    target_provider_identifier_name=target_provider_identifier,
                    provider_wire_payload_dictionary=next_turn_wire_payload,
                    resolved_model_identifier_name=effective_model_identifier_name,
                    vault_custom_file_path=resolved_vault_file_path,
                    explicit_api_keys_list=resolved_explicit_keys,
                    maximum_key_rotation_retries=resolved_maximum_key_retries,
                    required_flags=resolved_required_flags,
                    excluded_flags=resolved_excluded_flags,
                    paid_only=resolved_paid_only_flag,
                )
                effective_model_identifier_name = (
                    str(raw_next_turn_response.get("_effective_model") or "")
                    or effective_model_identifier_name
                )

                normalized_response_envelope = self.translator.from_provider_response(
                    target_provider_identifier,
                    raw_next_turn_response,
                    target_model_name_identifier=effective_model_identifier_name,
                )

        if tool_trace_enabled_flag and executed_tool_calls_trace:
            normalized_response_envelope["tool_calls"] = executed_tool_calls_trace
            normalized_response_envelope["tool_loop_turns"] = tool_execution_roundtrip_counter

        # Tier 2 Outbound Modular & Extension Parsers
        if self.parser_registry.is_post_parser_enabled():
            normalized_response_envelope = self.parser_registry.execute_post_parsers(normalized_response_envelope)
        if self.extension_parser_registry.is_enabled():
            normalized_response_envelope = self.extension_parser_registry.execute_extension_post_parsers(normalized_response_envelope)
        normalized_response_envelope = self.plugin_registry.run_stage("post", normalized_response_envelope)

        # Tier 2 Outbound Gate
        expected_response_format_token = str(preprocessed_request_payload.get("response_format", "text"))
        cleaned_response_envelope = self.postprocessor.process(
            normalized_response_envelope,
            expected_format=expected_response_format_token,
        )

        # Tier 2 Outbound Web Preview Canvas Extraction
        cleaned_response_envelope["canvas_preview"] = extract_canvas_preview_payload(
            str(cleaned_response_envelope.get("text", "") or ""),
            enabled=canvas_preview_active_flag,
        )

        # Tier 2 Post-Processing Modular Renderer Gate
        if self.renderer_registry.is_enabled():
            cleaned_response_envelope = self.renderer_registry.execute_renderers(
                cleaned_response_envelope
            )
        cleaned_response_envelope = self.plugin_registry.run_stage("render", cleaned_response_envelope)

        if resolved_stdout_routing_flag:
            rendered_output_value = cleaned_response_envelope.get("rendered_output")
            response_text_content_str = (
                str(rendered_output_value)
                if rendered_output_value is not None
                else str(cleaned_response_envelope.get("text", ""))
            )
            output_target_stream = resolved_stdout_destination_sink if resolved_stdout_destination_sink is not None else sys.stdout
            output_target_stream.write(response_text_content_str + "\n")
            output_target_stream.flush()

        if resolved_return_bejson_105_flag:
            return self.translator.to_bejson_105_response(cleaned_response_envelope)
        return cleaned_response_envelope

    async def dispatch_async(
        self,
        payload: Dict[str, Any],
        provider: Optional[str] = None,
        model: Optional[str] = None,
        vault_path: Optional[Path] = None,
        explicit_keys: Optional[List[str]] = None,
        return_bejson_105: bool = False,
        stdout_routing: Optional[bool] = None,
        output_sink: Optional[Any] = None,
        max_key_retries: int = 2,
        tool_loop_enabled: bool = True,
        required_flags: Optional[List[str]] = None,
        excluded_flags: Optional[List[str]] = None,
        paid_only: bool = False,
        **extra_keyword_arguments: Any,
    ) -> Dict[str, Any]:
        """Asynchronous non-blocking wrapper around dispatch()."""
        import asyncio

        return await asyncio.to_thread(
            self.dispatch,
            payload=payload,
            provider=provider,
            model=model,
            vault_path=vault_path,
            explicit_keys=explicit_keys,
            return_bejson_105=return_bejson_105,
            stdout_routing=stdout_routing,
            output_sink=output_sink,
            max_key_retries=max_key_retries,
            tool_loop_enabled=tool_loop_enabled,
            required_flags=required_flags,
            excluded_flags=excluded_flags,
            paid_only=paid_only,
            **extra_keyword_arguments,
        )

    # Name_Case Method Aliases
    Dispatch = dispatch
    Dispatch_Async = dispatch_async
    Register_Provider = register_provider
    List_Providers = list_providers
    Discover_Providers = discover_providers


def Get_Response_Text(response_payload_dictionary: Dict[str, Any]) -> str:
    """Extract and return text response from a clean response or BEJSON 105 payload."""
    if "text" in response_payload_dictionary:
        return str(response_payload_dictionary["text"])
    if response_payload_dictionary.get("Format") == "BEJSON" and "Values" in response_payload_dictionary:
        bejson_field_names_list = [
            field_spec_dict.get("name") if isinstance(field_spec_dict, dict) else str(field_spec_dict)
            for field_spec_dict in response_payload_dictionary.get("Fields", [])
        ]
        for entity_table_record_row in response_payload_dictionary.get("Values", []):
            table_row_field_mapping = dict(
                zip(
                    bejson_field_names_list,
                    entity_table_record_row[1:]
                    if len(entity_table_record_row) == len(bejson_field_names_list) + 1
                    else entity_table_record_row,
                )
            )
            if "text" in table_row_field_mapping:
                return str(table_row_field_mapping["text"])
    return ""


def Get_Response_JSON(response_payload_dictionary: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Retrieve structured parsed JSON data if present."""
    return response_payload_dictionary.get("structured_data")


def Get_Response_Usage(response_payload_dictionary: Dict[str, Any]) -> Dict[str, int]:
    """Retrieve token usage dictionary."""
    token_usage_metadata_dict = response_payload_dictionary.get("usage")
    return token_usage_metadata_dict if isinstance(token_usage_metadata_dict, dict) else {}


def Get_Interaction_ID(response_payload_dictionary: Dict[str, Any]) -> str:
    """Retrieve Gemini Interactions session ID if present."""
    return str(response_payload_dictionary.get("interaction_id", ""))


def Get_Tool_Calls(response_payload_dictionary: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Retrieve list of tool calls requested by model."""
    tool_calls_payload = response_payload_dictionary.get("tool_calls")
    return tool_calls_payload if isinstance(tool_calls_payload, list) else []


def Get_Turn_Continuation_Command(response_payload_dictionary: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Retrieve turn continuation command details if signaled by a modular parser."""
    turn_command_payload = response_payload_dictionary.get("turn_continuation_command")
    if isinstance(turn_command_payload, dict):
        return turn_command_payload
    if response_payload_dictionary.get("request_turn") or response_payload_dictionary.get("continuation_requested"):
        return {
            "request_turn": True,
            "continuation_prompt": str(response_payload_dictionary.get("continuation_prompt", "")),
        }
    return None


def Get_Canvas_Preview(response_payload_dictionary: Dict[str, Any]) -> Dict[str, Any]:
    """Retrieve structured canvas_preview payload if present."""
    canvas_payload = response_payload_dictionary.get("canvas_preview")
    if isinstance(canvas_payload, dict):
        return canvas_payload
    return {
        "enabled": False,
        "action": "none",
        "html": "",
        "title": "",
        "bytes": 0,
        "commands": [],
        "code_blocks": [],
        "clean_text": Get_Response_Text(response_payload_dictionary),
    }


def Get_Rendered_Output(response_payload_dictionary: Dict[str, Any]) -> str:
    """Retrieve rendered_output if populated by RendererRegistry, else fallback to Get_Response_Text."""
    if response_payload_dictionary.get("rendered_output") is not None:
        return str(response_payload_dictionary["rendered_output"])
    return Get_Response_Text(response_payload_dictionary)



_DEFAULT_DISPATCHER_SINGLETON: Optional[AIDispatcher] = None


def AI_Dispatch(
    payload: Dict[str, Any],
    provider: Optional[str] = None,
    model: Optional[str] = None,
    vault_path: Optional[Path] = None,
    explicit_keys: Optional[List[str]] = None,
    return_bejson_105: bool = False,
    stdout_routing: bool = False,
    output_sink: Optional[Any] = None,
    max_key_retries: int = 2,
    required_flags: Optional[List[str]] = None,
    excluded_flags: Optional[List[str]] = None,
    paid_only: bool = False,
) -> Dict[str, Any]:
    """Top-level Name_Case dispatch entrypoint."""
    global _DEFAULT_DISPATCHER_SINGLETON
    if _DEFAULT_DISPATCHER_SINGLETON is None:
        _DEFAULT_DISPATCHER_SINGLETON = AIDispatcher()
    return _DEFAULT_DISPATCHER_SINGLETON.dispatch(
        incoming_request_payload=payload,
        provider_name_override=provider,
        model_name_override=model,
        vault_file_path_override=vault_path,
        explicit_api_keys_list=explicit_keys,
        return_bejson_105_flag=return_bejson_105,
        stdout_routing_flag=stdout_routing,
        stdout_destination_sink=output_sink,
        maximum_key_rotation_retries=max_key_retries,
        required_flags=required_flags,
        excluded_flags=excluded_flags,
        paid_only=paid_only,
    )


async def AI_Dispatch_Async(
    payload: Dict[str, Any],
    provider: Optional[str] = None,
    model: Optional[str] = None,
    vault_path: Optional[Path] = None,
    explicit_keys: Optional[List[str]] = None,
    return_bejson_105: bool = False,
    stdout_routing: bool = False,
    output_sink: Optional[Any] = None,
    max_key_retries: int = 2,
    required_flags: Optional[List[str]] = None,
    excluded_flags: Optional[List[str]] = None,
    paid_only: bool = False,
) -> Dict[str, Any]:
    """Top-level Name_Case asynchronous dispatch entrypoint."""
    global _DEFAULT_DISPATCHER_SINGLETON
    if _DEFAULT_DISPATCHER_SINGLETON is None:
        _DEFAULT_DISPATCHER_SINGLETON = AIDispatcher()
    return await _DEFAULT_DISPATCHER_SINGLETON.dispatch_async(
        incoming_request_payload=payload,
        provider_name_override=provider,
        model_name_override=model,
        vault_file_path_override=vault_path,
        explicit_api_keys_list=explicit_keys,
        return_bejson_105_flag=return_bejson_105,
        stdout_routing_flag=stdout_routing,
        stdout_destination_sink=output_sink,
        maximum_key_rotation_retries=max_key_retries,
        required_flags=required_flags,
        excluded_flags=excluded_flags,
        paid_only=paid_only,
    )


# Canonical Name_Case Alias
AI_Dispatcher = AIDispatcher

"""
Library:         __init__.py
Family:          AI_Core
Module Purpose:  Package entry point for BEJSON 105 Multi-AI Provider Gateway prototypes.
Architecture:    3-Tier AI Gateway (Dispatcher/Translator -> Pre/Post Gates + Tooling/Parser/Extension Registries -> JIT Key/Rotator/Vault/Clients)
Version:         2.2.2
Release_Version: 320
Date:            2026-12-18
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   fdadd551-96bc-4834-8267-447fb36a0f92
"""
from lib_bejson_AI_Core_errors import (  # noqa: F401
    AIException,
    ERR_AI_HTTP_AUTH_FAILED,
    ERR_AI_HTTP_RATE_LIMITED,
    ERR_AI_KEY_MISSING,
    ERR_AI_PROFILE_INVALID,
    ERR_AI_PROFILE_MIGRATION_FAILED,
    ERR_AI_PROFILE_NOT_FOUND,
    ERR_AI_PROVIDER_NOT_REGISTERED,
    ERR_AI_RENDERER_FAILED,
    ERR_AI_RENDERER_NOT_FOUND,
    ERR_AI_SUCCESS,
    ERR_AI_TOOL_EXECUTION_FAILED,
    ERR_AI_TOOLING_DISABLED,
    ERR_AI_TOOLING_SYSTEM_NOT_FOUND,
)
from lib_bejson_AI_Core_canvas_preview import (  # noqa: F401
    Build_Canvas_Preview_Context,
    CANVAS_CONTEXT_MARKER,
    CANVAS_PREVIEW_CONFIG_KEY,
    Extract_Canvas_Preview_Payload,
    Inject_Canvas_Preview_Context,
    Is_Canvas_Preview_Enabled,
    build_canvas_preview_context,
    extract_canvas_preview_payload,
    inject_canvas_preview_context,
    Strip_Canvas_Directives,
    is_canvas_preview_enabled,
    strip_canvas_directives,
)
from lib_bejson_AI_Core_client_base import BaseAIClient  # noqa: F401
from lib_bejson_AI_Core_client_geminiinteractions import (  # noqa: F401
    Gemini_Interactions_Client,
    GeminiInteractionsClient,
)
from lib_bejson_AI_Core_client_geminiagents import (  # noqa: F401
    AgentEventStream,
    AgentStreamCancelledError,
    Gemini_Agents_Client,
    GeminiAgentsClient,
    SandboxTimeoutError,
    build_agent_payload,
    collect_agent_run,
    parse_agent_event,
    parse_sse_stream,
)
from lib_bejson_AI_Core_client_geminirest import (  # noqa: F401
    Gemini_Rest_Client,
    GeminiRestClient,
)
from lib_bejson_AI_Core_dispatcher import (  # noqa: F401
    AIDispatcher,
    AI_Dispatch,
    AI_Dispatch_Async,
    AI_Dispatcher,
    Get_Canvas_Preview,
    Get_Interaction_ID,
    Get_Rendered_Output,
    Get_Response_JSON,
    Get_Response_Text,
    Get_Response_Usage,
    Get_Tool_Calls,
    Get_Turn_Continuation_Command,
)
from lib_bejson_AI_Core_env_vault import AIEnvVault  # noqa: F401
from lib_bejson_AI_Core_extension_parser import (  # noqa: F401
    Base_Extension_Module_Parser,
    BaseExtensionModuleParser,
    Extension_Parser_Registry,
    ExtensionParserRegistry,
)
from lib_bejson_AI_Core_features_common import (  # noqa: F401
    build_bejson_105_ai_request,
    build_bejson_105_ai_response,
)
from lib_bejson_AI_Core_jit_key_handler import JITKeyHandler, mask_key  # noqa: F401
from lib_bejson_AI_Core_key_rotator import KeyHealthRecord, KeyRotator  # noqa: F401
from lib_bejson_AI_Core_models import (  # noqa: F401
    Antigravity_Preview_Latest,
    DEFAULT_TEXT_MODEL,
    Gemini_3_1_Flash_Lite,
    Gemini_3_5_Flash_Lite,
    Gemini_3_6_Flash,
    Gemini_3_7_Flash,
    Gemini_3_8_Flash,
    Gemini_4_Argon,
    Gemini_4_Hydrogen,
    Gemini_Flash_Latest,
    Gemini_Flash_Lite_Latest,
    Gemini_Pro_Latest,
    Gemma_4_31B,
    List_Active_Gemini_Models,
    Query_Live_Gemini_Models,
    Resolve_Model_Identifier,
)
from lib_bejson_AI_Core_context_bubble import (  # noqa: F401
    BubbleContext,
    BubbleIntegrityError,
    ContextBubblePreParser,
    KEEP_END,
    KEEP_START,
    REFRESH_STABLE,
    REFRESH_TURN,
    ai_bubble_allocate,
    ai_bubble_clear_allotments,
    ai_bubble_config_init,
    ai_bubble_config_load,
    ai_bubble_config_update,
    ai_bubble_destroy,
    ai_bubble_get_state,
    ai_bubble_init,
    ai_bubble_prepare,
    ai_bubble_preview,
    ai_bubble_register_allotment,
    ai_bubble_registered_names,
    ai_bubble_unregister_allotment,
)
from lib_bejson_AI_Core_context_files import (  # noqa: F401
    ai_attachment_files_delete,
    ai_attachment_files_import,
    ai_attachment_files_init,
    ai_attachment_files_list,
    ai_attachment_files_read,
    ai_attachment_files_toggle,
    ai_attachment_files_uncheck_all,
    ai_attachment_files_update_content,
    ai_context_files_build_section,
    ai_context_files_delete,
    ai_context_files_import,
    ai_context_files_init,
    ai_context_files_list,
    ai_context_files_read,
    ai_context_files_toggle,
)
from lib_bejson_AI_Core_bubble_allotments import (  # noqa: F401
    DIRECTIVES,
    register_builtin_allotments,
)
from lib_bejson_AI_Core_interactions_session import (  # noqa: F401
    Interactions_Session_Coordinator,
    InteractionsSessionCoordinator,
    build_interactions_attachments,
    strip_unsupported_schema_keys,
)
from lib_bejson_AI_Core_parser_base import (  # noqa: E402, F401
    Base_Modular_Parser,
    BaseModularParser,
)
from lib_bejson_AI_Core_parser_registry import (  # noqa: F401
    Parser_Registry,
    ParserRegistry,
)
from lib_bejson_AI_Core_plugin_base import Base_Plugin, BasePlugin  # noqa: F401
from lib_bejson_AI_Core_plugin_registry import Plugin_Registry, PluginRegistry  # noqa: F401
from lib_bejson_AI_Core_plugin_schema import (  # noqa: F401
    PLUGIN_API_VERSION,
    PLUGIN_STAGES,
    plugin_manifest_new,
    plugin_manifest_validate,
)
from lib_bejson_AI_Core_postprocessor import AIPostprocessor  # noqa: F401
from lib_bejson_AI_Core_preprocessor import AIPreprocessor  # noqa: F401
from lib_bejson_AI_Core_profiles import (  # noqa: F401
    CORE_PROFILE_DEFAULTS,
    CORE_PROFILE_FIELDS,
    DEFAULT_JOB_TYPE,
    OPTIONAL_PARSER_FIELDS,
    RECORDS_TYPE_V3,
    ai_profiles_create,
    ai_profiles_embedded_fingerprint,
    ai_profiles_get_config_value,
    ai_profiles_get_field_map,
    ai_profiles_get_parser,
    ai_profiles_get_renderer,
    ai_profiles_get_selected,
    ai_profiles_get_value,
    ai_profiles_is_enabled,
    ai_profiles_load,
    ai_profiles_problems,
    ai_profiles_query_by_name,
    ai_profiles_resolve_core,
    ai_profiles_row,
    ai_profiles_save,
    ai_profiles_set_parser,
    ai_profiles_set_renderer,
    ai_profiles_update_value,
    ai_profiles_upgrade_file,
    ai_profiles_upgrade_to_v3,
    ai_profiles_validate,
)
from lib_bejson_AI_Core_profile_extensions import (  # noqa: F401
    CORE_KNOWLEDGE_GUARD,
    EXTENSION_REGISTRY,
    INTERACTIONS_EXTENSION_FIELDS,
    INTERNALIZATION_DIRECTIVE,
    JOB_OVERRIDE_DIRECTIVE,
    PERSONA_DEPTH_FIELDS,
    SAFETY_EXTENSION_FIELDS,
    STRUCTURED_OUTPUT_FIELDS,
    TOOLS_EXTENSION_FIELDS,
    UI_AVATAR_EXTENSION_FIELDS,
    ai_profile_ext_attach,
    ai_profile_ext_compile_instruction,
    ai_profile_ext_resolve,
    ai_profile_ext_validate,
)
from lib_bejson_AI_Core_profiles_agents import (  # noqa: F401
    SUBAGENT_PROFILE_DEFAULTS,
    SUBAGENT_PROFILE_FIELDS,
    VALID_WORKSPACE_MODES,
    ai_profile_agents_attach,
    ai_profile_agents_build_handoff,
    ai_profile_agents_is_enabled,
    ai_profile_agents_resolve,
    ai_profile_agents_validate,
)
from lib_bejson_AI_Core_renderer_base import (  # noqa: F401
    Base_Renderer,
    BaseRenderer,
)
from lib_bejson_AI_Core_renderer_registry import (  # noqa: F401
    Renderer_Registry,
    RendererRegistry,
)
from lib_bejson_AI_Core_tooling_base import (  # noqa: F401
    Base_Tooling_System,
    BaseToolingSystem,
)
from lib_bejson_AI_Core_tooling_interactions import (  # noqa: F401
    Interactions_Tooling_System,
    InteractionsToolingSystem,
)
from lib_bejson_AI_Core_tooling_registry import (  # noqa: F401
    AI_Global_Config_Manager,
    AIGlobalConfigManager,
    Tooling_Registry,
    ToolingRegistry,
)
from lib_bejson_AI_Core_translator import (  # noqa: F401
    AI_Translator,
    AITranslator,
)
from lib_bejson_AI_Core_session_logger import (  # noqa: F401
    CHAT_LOG_RECORDS_TYPE,
    CHAT_LOG_SCHEMA_FIELDS,
    SessionLogExtensionParser,
    append_session_chat_log,
    create_session_chat_log_document,
    list_history_scopes,
    list_history_sessions,
    profile_slug_from_filename,
    read_session_chat_logs,
    resolve_session_dir,
    resolve_session_log_path,
    sanitize_path_segment,
)

# Name_Case Aliases for 3-Library Profile Architecture
AI_Profiles_Create = ai_profiles_create
AI_Profiles_Load = ai_profiles_load
AI_Profiles_Save = ai_profiles_save
AI_Profiles_Validate = ai_profiles_validate
AI_Profiles_Resolve_Core = ai_profiles_resolve_core
AI_Profile_Ext_Attach = ai_profile_ext_attach
AI_Profile_Ext_Resolve = ai_profile_ext_resolve
AI_Profile_Ext_Validate = ai_profile_ext_validate
AI_Profile_Ext_Compile_Instruction = ai_profile_ext_compile_instruction
AI_Profile_Agents_Attach = ai_profile_agents_attach
AI_Profile_Agents_Resolve = ai_profile_agents_resolve
AI_Profile_Agents_Validate = ai_profile_agents_validate
AI_Profile_Agents_Build_Handoff = ai_profile_agents_build_handoff

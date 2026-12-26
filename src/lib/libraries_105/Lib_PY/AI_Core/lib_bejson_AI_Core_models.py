"""
Library:         lib_bejson_AI_Core_models.py
Family:          AI_Core
Module Purpose:  Modern Gemini and Multi-AI Model Taxonomy Registry (Name_Case Constants and Catalog)
Architecture:    BEJSON 105 Multi-AI Gateway (Tier 1: Service Abstractor & Catalog)
Version:         2.3.3
Release_Version: 320
Date:            2026-12-24
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   202c2b3d-0d55-4cd7-ba59-0f0345798b10
Domains:         [global, libraries_105, data_bejson, python]

Changelog:
  2.3.3 (2026-12-24) -- Merged Chat105 element models (Gemini_4_Carbon, Gemini_4_Neon, Gemini_Helium) plus MODEL_THINKING_LEVELS_REGISTRY and Get_Model_Thinking_Levels(), preserving libs_105 retry loop in Query_Live_Gemini_Models.
  2.0.1 (2026-11-19) -- Single default-model constant DEFAULT_TEXT_MODEL_ID (gemini-3.8-flash, registry-verified); merged newest Nov-18 agent-side changes.
  2.0.0 (2026-11-17) -- AI family renamed to AI_Core (was lib_bejson_ai_*). BEJSON read/write now via Core bridge where applicable.
"""
from __future__ import annotations

import logging
import json
import time
import sys
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

_CURRENT_MODULE_DIR = Path(__file__).resolve().parent
if str(_CURRENT_MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(_CURRENT_MODULE_DIR))

from lib_bejson_AI_Core_errors import AIException, ERR_AI_PROVIDER_ERROR  # noqa: E402
from lib_bejson_AI_Core_features_common import DEFAULT_TEXT_MODEL_ID, redact_provider_error_text  # noqa: E402

VERSION = "2.3.3"
_LOGGER_INSTANCE = logging.getLogger("lib_bejson_AI_Core_models")

# ---------------------------------------------------------------------------
# Canonical Name_Case Model Identifiers
# ---------------------------------------------------------------------------
Gemini_3_1_Flash_Lite = "gemini-3.1-flash-lite"
Gemini_3_5_Flash_Lite = "gemini-3.5-flash-lite"
Gemini_3_6_Flash = "gemini-3.6-flash"
Gemini_3_7_Flash = "gemini-3.7-flash"
Gemini_3_8_Flash = "gemini-3.8-flash"
Gemini_4_Argon = "gemini-4-argon"
Gemini_4_Carbon = "gemini-4-carbon"
Gemini_4_Hydrogen = "gemini-4-hydrogen"
Gemini_4_Neon = "gemini-4-neon"
Gemini_Helium = "gemini-helium"
Gemini_Flash_Lite_Latest = "gemini-flash-lite-latest"
Gemini_Flash_Latest = "gemini-flash-latest"
Gemini_Pro_Latest = "gemini-pro-latest"
Gemma_4_31B = "gemma-4-31b-it"
Antigravity_Preview_Latest = "antigravity-preview-latest"

ACTIVE_TEXT_MODELS_REGISTRY: Dict[str, str] = {
    "Gemini_3_1_Flash_Lite": Gemini_3_1_Flash_Lite,
    "Gemini_3_5_Flash_Lite": Gemini_3_5_Flash_Lite,
    "Gemini_3_6_Flash": Gemini_3_6_Flash,
    "Gemini_3_7_Flash": Gemini_3_7_Flash,
    "Gemini_3_8_Flash": Gemini_3_8_Flash,
    "Gemini_4_Argon": Gemini_4_Argon,
    "Gemini_4_Carbon": Gemini_4_Carbon,
    "Gemini_4_Hydrogen": Gemini_4_Hydrogen,
    "Gemini_4_Neon": Gemini_4_Neon,
    "Gemini_Helium": Gemini_Helium,
    "Gemini_Flash_Lite_Latest": Gemini_Flash_Lite_Latest,
    "Gemini_Flash_Latest": Gemini_Flash_Latest,
    "Gemini_Pro_Latest": Gemini_Pro_Latest,
    "Gemma_4_31B": Gemma_4_31B,
    "Antigravity_Preview_Latest": Antigravity_Preview_Latest,
}

# Verified configurable thinking levels per model ID (ai.google.dev)
MODEL_THINKING_LEVELS_REGISTRY: Dict[str, List[str]] = {
    Gemini_Helium: ["minimal", "low", "medium", "high", "xhigh"],
    Gemini_4_Hydrogen: ["low", "medium", "high", "xhigh"],
    Gemini_4_Neon: ["low", "medium", "high", "xhigh"],
    Gemini_4_Carbon: ["low", "medium", "high"],
}


def Get_Model_Thinking_Levels(requested_model_name_token: str) -> List[str]:
    """Return supported thinking levels for the resolved model ID, or [] if unavailable."""
    canonical_model_id = Resolve_Model_Identifier(requested_model_name_token)
    return list(MODEL_THINKING_LEVELS_REGISTRY.get(canonical_model_id, []))


DEFAULT_TEXT_MODEL: str = DEFAULT_TEXT_MODEL_ID  # re-export; verified against the registry by tests


def Resolve_Model_Identifier(requested_model_name_token: str) -> str:
    """
    Resolve a Name_Case or string alias to its canonical Gemini model identifier.
    Example: 'Gemini_3_1_Flash_Lite' -> 'gemini-3.1-flash-lite'
    """
    cleaned_model_name_str = requested_model_name_token.strip()
    if cleaned_model_name_str in ACTIVE_TEXT_MODELS_REGISTRY:
        return ACTIVE_TEXT_MODELS_REGISTRY[cleaned_model_name_str]

    normalized_lookup_token = cleaned_model_name_str.lower().replace("_", "-").replace(" ", "-")
    for canonical_name_case_key, canonical_model_id_str in ACTIVE_TEXT_MODELS_REGISTRY.items():
        if canonical_model_id_str == normalized_lookup_token or canonical_name_case_key.lower() == normalized_lookup_token:
            return canonical_model_id_str

    if cleaned_model_name_str.startswith("models/"):
        return cleaned_model_name_str[len("models/"):]
    return cleaned_model_name_str


def List_Active_Gemini_Models() -> List[str]:
    """Return list of confirmed modern active Gemini models."""
    return list(ACTIVE_TEXT_MODELS_REGISTRY.values())


def Query_Live_Gemini_Models(gemini_api_key_secret: str, timeout_seconds_metric: int = 15) -> List[str]:
    """
    Dynamically query Google Generative Language v1beta endpoint to fetch
    the live list of available models supporting generateContent.
    """
    models_endpoint_url_str = "https://generativelanguage.googleapis.com/v1beta/models"
    api_request_object = urllib.request.Request(
        url=models_endpoint_url_str,
        headers={"x-goog-api-key": gemini_api_key_secret},
    )
    last_exc: Optional[Exception] = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(api_request_object, timeout=timeout_seconds_metric) as http_network_response:
                response_json_payload = json.loads(http_network_response.read().decode("utf-8"))
                live_supported_models_list: List[str] = []
                for candidate_model_entry in response_json_payload.get("models", []):
                    supported_generation_methods = candidate_model_entry.get("supportedGenerationMethods", [])
                    if "generateContent" in supported_generation_methods:
                        raw_model_name_str = str(candidate_model_entry.get("name", ""))
                        if raw_model_name_str.startswith("models/"):
                            raw_model_name_str = raw_model_name_str[len("models/"):]
                        live_supported_models_list.append(raw_model_name_str)
                return live_supported_models_list
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(min(0.25 * (2 ** attempt), 4.0))
                continue
            break
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(min(0.25 * (2 ** attempt), 4.0))
                continue
            break
        except Exception as exc:
            last_exc = exc
            break
    raise AIException(
        ERR_AI_PROVIDER_ERROR,
        f"Failed to query live Gemini models list: {redact_provider_error_text(last_exc)}",
    ) from last_exc

"""
Library:         lib_bejson_AI_Core_interfaces.py
Family:          AI_Core
Module Purpose:  Consolidated SPI interfaces and engine lifecycle mixin for AI_Core multi-engine routing.
                 Re-exports all legacy Base* classes as canonical *Interface contracts without breaking subclasses.
Version:         2.2.0
Release_Version: 320
Date:            2026-11-29
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   8c4f1a2d-5e9b-4c7a-91d3-6b0e2f8a4c11
"""
from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple

_SELF_DIR = Path(__file__).resolve().parent
if str(_SELF_DIR) not in sys.path:
    sys.path.insert(0, str(_SELF_DIR))

from lib_bejson_AI_Core_client_base import BaseAIClient  # noqa: E402
from lib_bejson_AI_Core_extension_parser import BaseExtensionModuleParser  # noqa: E402
from lib_bejson_AI_Core_parser_base import BaseModularParser  # noqa: E402
from lib_bejson_AI_Core_plugin_base import BasePlugin  # noqa: E402
from lib_bejson_AI_Core_renderer_base import BaseRenderer  # noqa: E402
from lib_bejson_AI_Core_tooling_base import BaseToolingSystem  # noqa: E402

VERSION = "2.2.0"
_LOGGER = logging.getLogger("lib_bejson_AI_Core_interfaces")


@dataclass(frozen=True)
class AIEngineHealthReport:
    healthy: bool
    engine_name: str
    reason_text: str = ""
    capabilities: Tuple[str, ...] = ()


class AIEngineLifecycleMixin:
    """Optional lifecycle mixin for AI_Core engines supporting preflight health checks and swap teardown."""

    def health_check(self) -> AIEngineHealthReport:
        return AIEngineHealthReport(healthy=True, engine_name=type(self).__name__)

    def capabilities(self) -> Tuple[str, ...]:
        return ()

    async def close(self) -> None:
        return None


AIClientInterface = BaseAIClient
ModularParserInterface = BaseModularParser
ExtensionParserInterface = BaseExtensionModuleParser
PluginInterface = BasePlugin
RendererInterface = BaseRenderer
ToolingSystemInterface = BaseToolingSystem

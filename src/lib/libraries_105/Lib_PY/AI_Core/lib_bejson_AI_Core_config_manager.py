"""
Library:         lib_bejson_AI_Core_config_manager.py
Family:          AI_Core
Module Purpose:  Clean dedicated module exposing AIGlobalConfigManager decoupled from ToolingRegistry.
Version:         2.2.0
Release_Version: 320
Date:            2026-11-29
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   9d5e2b3f-6a0c-4d8b-82e4-7c1f3a9b5d22
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

_SELF_DIR = Path(__file__).resolve().parent
if str(_SELF_DIR) not in sys.path:
    sys.path.insert(0, str(_SELF_DIR))

from lib_bejson_AI_Core_tooling_registry import AIGlobalConfigManager  # noqa: E402

VERSION = "2.2.0"
_LOGGER = logging.getLogger("lib_bejson_AI_Core_config_manager")

__all__ = ["AIGlobalConfigManager", "VERSION"]

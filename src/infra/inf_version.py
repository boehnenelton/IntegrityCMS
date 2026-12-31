# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 2 Infrastructure: Single Source of Truth for IntegrityCMS Project Version (TDM-03).
Reads Project_Version from bejson_project.json once with a safe integer fallback.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path

LOGGER = logging.getLogger(__name__)
FALLBACK_PROJECT_VERSION = 541


@lru_cache(maxsize=1)
def get_project_version() -> int:
    """Return the canonical integer Project_Version from bejson_project.json."""
    project_json = Path(__file__).resolve().parents[2] / "bejson_project.json"
    if project_json.is_file():
        try:
            payload = json.loads(project_json.read_text(encoding="utf-8"))
            raw_ver = payload.get("Project_Version")
            if isinstance(raw_ver, int) and raw_ver > 0:
                return raw_ver
        except (OSError, ValueError, TypeError) as exc:
            LOGGER.warning(
                "Falling back to default project version %d: %s",
                FALLBACK_PROJECT_VERSION,
                type(exc).__name__
            )
    return FALLBACK_PROJECT_VERSION

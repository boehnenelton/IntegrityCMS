"""
Tier 2 Infrastructure: Secret & Environment Pointer Resolution.
Wraps Lib_PY/AI_Core/lib_bejson_AI_Core_env_vault.py (AIEnvVault) for ENV: and
encrypted secureenv pointers (Cloudflare, GitHub, Admin Auth tokens).
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

from src.lib import ensure_libraries_105

ensure_libraries_105()
from lib_bejson_AI_Core_env_vault import AIEnvVault

LOGGER = logging.getLogger(__name__)


class SecretVaultResolver:
    """Resolves ENV:<VAR> and secureenv vault pointers via Lib_PY/AI_Core."""

    def __init__(self) -> None:
        self._vault = AIEnvVault()

    def resolve_pointer(self, pointer_ref: Optional[str], default: Optional[str] = None) -> Optional[str]:
        """Resolve a pointer such as 'ENV:CLOUDFLARE_API_TOKEN' or a vault key name."""
        if not pointer_ref:
            return default
        ref = pointer_ref.strip()
        if not ref:
            return default

        if ref.startswith("ENV:"):
            env_name = ref[4:].strip()
            if not env_name:
                return default
            env_val = os.environ.get(env_name)
            if env_val:
                return env_val
            vault_val = self._safe_vault_lookup(env_name)
            return vault_val if vault_val is not None else default

        vault_val = self._safe_vault_lookup(ref)
        if vault_val is not None:
            return vault_val
        env_val = os.environ.get(ref)
        return env_val if env_val is not None else default

    def _safe_vault_lookup(self, key_name: str) -> Optional[str]:
        try:
            return self._vault.get_secret(key_name)
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            LOGGER.debug("Vault lookup failed for key=%s (%s)", key_name, type(exc).__name__)
            return None

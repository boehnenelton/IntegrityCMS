# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 2 Infrastructure: Secret & Environment Pointer Resolution.
Wraps Lib_PY/AI_Core/lib_bejson_AI_Core_env_vault.py (AIEnvVault) for ENV: and
encrypted secureenv pointers (Cloudflare, GitHub, Admin Auth tokens).
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path
from typing import Optional

from src.lib import ensure_libraries_105

ensure_libraries_105()
from lib_bejson_AI_Core_env_vault import AIEnvVault

LOGGER = logging.getLogger(__name__)

SESSION_SECRET_FILENAME = ".session_secret"
_SESSION_SECRET_HEX_LEN = 64


def load_or_create_session_secret(storage_dir: Path) -> str:
    """Return a stable per-install Flask session signing key persisted with owner-only permissions.

    A fresh random key per process silently invalidates every open admin form (CSRF tokens live in the
    session) on each restart and breaks multi-worker deployments; persisting one 256-bit key fixes both
    without ever committing the secret (the file is git/archive-ignored).
    """
    storage_dir.mkdir(parents=True, exist_ok=True)
    secret_path = storage_dir / SESSION_SECRET_FILENAME
    for _attempt in range(2):
        try:
            file_descriptor = os.open(str(secret_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            try:
                existing = secret_path.read_text(encoding="utf-8").strip()
            except OSError as exc:
                LOGGER.warning("Session secret unreadable (%s); using ephemeral key.", type(exc).__name__)
                break
            if len(existing) >= _SESSION_SECRET_HEX_LEN:
                return existing
            secret_path.unlink(missing_ok=True)  # truncated/corrupt (crash mid-write): regenerate once
            continue
        except OSError as exc:
            LOGGER.warning("Session secret not persisted (%s); using ephemeral key.", type(exc).__name__)
            break
        try:
            fresh = secrets.token_hex(_SESSION_SECRET_HEX_LEN // 2)
            handle = os.fdopen(file_descriptor, "w", encoding="utf-8")
        except BaseException:
            os.close(file_descriptor)
            raise
        with handle:
            handle.write(fresh)
            handle.flush()
            os.fsync(handle.fileno())
        return fresh
    return secrets.token_hex(_SESSION_SECRET_HEX_LEN // 2)


class SecretVaultResolver:
    """Resolves ENV:<VAR> and secureenv vault pointers via Lib_PY/AI_Core."""

    def __init__(self) -> None:
        """Initialize SecretVaultResolver."""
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
        """Perform safe vault lookup on SecretVaultResolver."""
        try:
            return self._vault.get_secret(key_name)
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            LOGGER.debug("Vault lookup failed for key=%s (%s)", key_name, type(exc).__name__)
            return None

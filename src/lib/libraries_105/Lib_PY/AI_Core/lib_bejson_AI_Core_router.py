"""
Library:         lib_bejson_AI_Core_router.py
Family:          AI_Core
Module Purpose:  Thread-safe multi-engine router for AI_Core supporting allow-listed engine resolution,
                 SPI interface checks, health-checked fallback cascades, decorator wrapper stacking,
                 and turn-boundary engine swapping (ERR_AI_ENGINE_SWITCH_FAILED=245, ERR_AI_NO_HEALTHY_ENGINE=249).
Version:         2.2.0
Release_Version: 320
Date:            2026-11-29
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   3e7a9c14-2d8f-4b65-a01e-4f9c2b8d7e33
"""
from __future__ import annotations

import importlib
import inspect
import logging
import sys
import threading
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple

_SELF_DIR = Path(__file__).resolve().parent
if str(_SELF_DIR) not in sys.path:
    sys.path.insert(0, str(_SELF_DIR))

from lib_bejson_AI_Core_errors import (  # noqa: E402
    AIException,
    ERR_AI_ENGINE_SWITCH_FAILED,
    ERR_AI_NO_HEALTHY_ENGINE,
)

VERSION = "2.2.0"
_LOGGER = logging.getLogger("lib_bejson_AI_Core_router")
DEFAULT_ALLOW_PREFIXES: Tuple[str, ...] = (
    "lib_bejson_AI_Core_",
    "engines.",
)


class AICoreRouter:
    """Resolves, caches, wraps, falls back, and hot-swaps AI_Core engines behind SPI interfaces."""

    def __init__(
        self,
        config_manager: Any,
        allow_prefixes: Sequence[str] = DEFAULT_ALLOW_PREFIXES,
    ) -> None:
        self.config_manager = config_manager
        self.allow_prefixes = tuple(allow_prefixes)
        self._instances: Dict[str, Any] = {}
        self._lock = threading.RLock()

    def _load_validated_class(self, class_path: str, interface: type) -> type:
        if not class_path or "." not in class_path or not class_path.startswith(self.allow_prefixes):
            raise AIException(
                ERR_AI_ENGINE_SWITCH_FAILED,
                f"AI_Core engine path rejected by allow-list: {class_path!r}",
            )
        module_name, _, class_name = class_path.rpartition(".")
        try:
            module = importlib.import_module(module_name)
            candidate_cls = getattr(module, class_name)
        except Exception as exc:
            _LOGGER.warning("Failed importing AI_Core engine %r: %s", class_path, exc)
            raise AIException(
                ERR_AI_ENGINE_SWITCH_FAILED,
                f"Failed importing AI_Core engine {class_path!r}: {exc}",
            ) from exc
        if not (isinstance(candidate_cls, type) and issubclass(candidate_cls, interface)):
            raise AIException(
                ERR_AI_ENGINE_SWITCH_FAILED,
                f"Engine {class_path!r} does not implement {interface.__name__}",
            )
        return candidate_cls

    @staticmethod
    def _is_healthy(instance: Any) -> Tuple[bool, str]:
        health_fn = getattr(instance, "health_check", None)
        if not callable(health_fn):
            return True, ""
        report = health_fn()
        healthy = bool(getattr(report, "healthy", report))
        reason = str(getattr(report, "reason_text", ""))
        return healthy, reason

    def _read_path_list(self, config_key: str) -> Tuple[str, ...]:
        raw = self.config_manager.get_setting(config_key, "")
        if isinstance(raw, (list, tuple)):
            return tuple(str(item).strip() for item in raw if str(item).strip())
        if isinstance(raw, str) and raw.strip():
            return tuple(part.strip() for part in raw.split(",") if part.strip())
        return ()

    def resolve(self, slot_name: str, interface: type, **init_kwargs: Any) -> Any:
        """Resolve singleton engine for slot_name with fallback cascade and decorator wrappers."""
        with self._lock:
            if slot_name in self._instances:
                return self._instances[slot_name]

            primary = str(self.config_manager.get_setting(f"component.{slot_name}.implementation", "") or "").strip()
            fallbacks = self._read_path_list(f"component.{slot_name}.fallbacks")
            candidates = tuple(path for path in (primary, *fallbacks) if path)
            if not candidates:
                raise AIException(
                    ERR_AI_NO_HEALTHY_ENGINE,
                    f"No engine configured for AI_Core slot {slot_name!r}",
                )

            selected = None
            last_reason = ""
            for idx, class_path in enumerate(candidates):
                try:
                    engine_cls = self._load_validated_class(class_path, interface)
                    candidate = engine_cls(**init_kwargs)
                    healthy, reason = self._is_healthy(candidate)
                    if healthy:
                        selected = candidate
                        break
                    last_reason = reason or f"{class_path} reported unhealthy"
                except Exception as exc:  # noqa: BLE001 - any construction or health failure triggers fallback
                    last_reason = str(exc)
                _LOGGER.warning(
                    "AI_Core slot %s candidate %s unavailable (%s); %d fallback(s) remaining.",
                    slot_name,
                    class_path,
                    last_reason,
                    len(candidates) - idx - 1,
                )

            if selected is None:
                raise AIException(
                    ERR_AI_NO_HEALTHY_ENGINE,
                    f"No healthy engine available for AI_Core slot {slot_name!r}: {last_reason}",
                )

            for wrapper_path in self._read_path_list(f"component.{slot_name}.wrappers"):
                wrapper_cls = self._load_validated_class(wrapper_path, interface)
                selected = wrapper_cls(inner=selected, config_manager=self.config_manager)

            self._instances[slot_name] = selected
            return selected

    async def swap(self, slot_name: str, interface: type, new_class_path: str, **init_kwargs: Any) -> Any:
        """Atomically swap an AI_Core slot engine after preflight health_check()."""
        with self._lock:
            previous = self._instances.get(slot_name)
            engine_cls = self._load_validated_class(new_class_path, interface)
            try:
                candidate = engine_cls(**init_kwargs)
                healthy, reason = self._is_healthy(candidate)
                if not healthy:
                    raise AIException(
                        ERR_AI_ENGINE_SWITCH_FAILED,
                        f"Candidate {new_class_path!r} failed health_check: {reason}",
                    )
            except AIException:
                raise
            except Exception as exc:
                _LOGGER.warning("Instantiating candidate %r failed: %s", new_class_path, exc)
                raise AIException(
                    ERR_AI_ENGINE_SWITCH_FAILED,
                    f"Instantiating candidate {new_class_path!r} failed: {exc}",
                ) from exc

            self._instances[slot_name] = candidate

        if previous is not None and previous is not candidate:
            close_fn = getattr(previous, "close", None)
            if callable(close_fn):
                maybe_awaitable = close_fn()
                if inspect.isawaitable(maybe_awaitable):
                    await maybe_awaitable
        return candidate

    def reset(self, slot_name: Optional[str] = None) -> None:
        with self._lock:
            if slot_name is None:
                self._instances.clear()
            else:
                self._instances.pop(slot_name, None)

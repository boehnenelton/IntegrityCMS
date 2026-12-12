"""Unit tests for AICoreRouter (fallback cascade, swap, lock, allow-list) and 12-slot Context Bubble ceiling."""
import asyncio
import sys
import unittest
from pathlib import Path

_AI_CORE_DIR = Path(__file__).resolve().parent.parent
if str(_AI_CORE_DIR) not in sys.path:
    sys.path.insert(0, str(_AI_CORE_DIR))

import lib_bejson_AI_Core_context_bubble as bubble  # noqa: E402
from lib_bejson_AI_Core_errors import (  # noqa: E402
    AIException,
    ERR_AI_ENGINE_SWITCH_FAILED,
    ERR_AI_NO_HEALTHY_ENGINE,
)
from lib_bejson_AI_Core_interfaces import AIClientInterface  # noqa: E402
from lib_bejson_AI_Core_router import AICoreRouter  # noqa: E402


class _FakeConfig:
    def __init__(self, data):
        self._data = dict(data)

    def get_setting(self, key, default=None):
        return self._data.get(key, default)


class AICoreRouterAnd12SlotTests(unittest.TestCase):
    def test_bubble_max_allotments_is_12_and_accepts_9_plus_slots(self) -> None:
        self.assertEqual(bubble.BUBBLE_MAX_ALLOTMENTS, 12)
        existing = list(bubble.ai_bubble_registered_names())
        added = []
        try:
            needed = max(0, 9 - len(existing))
            for idx in range(1, needed + 1):
                name = f"test_slot_{idx}"
                ok = bubble.ai_bubble_register_allotment(
                    name,
                    lambda _ctx, i=idx: f"payload {i}",
                    label=f"Test Slot {idx}",
                    rank=20 + idx,
                    pct=5.0,
                )
                self.assertTrue(ok, f"Failed registering {name}")
                added.append(name)
            self.assertGreaterEqual(len(bubble.ai_bubble_registered_names()), 9)
        finally:
            unreg = getattr(bubble, "ai_bubble_unregister_allotment", None)
            if callable(unreg):
                for name in added:
                    unreg(name)

    def test_router_resolves_real_client_and_falls_back_on_raising_primary(self) -> None:
        cfg = _FakeConfig({
            "component.client.implementation": "lib_bejson_AI_Core_nonexistent.MissingClient",
            "component.client.fallbacks": "lib_bejson_AI_Core_client_geminirest.GeminiRestClient",
        })
        router = AICoreRouter(cfg)
        client = router.resolve("client", AIClientInterface)
        self.assertEqual(type(client).__name__, "GeminiRestClient")

    def test_router_raises_249_when_all_candidates_fail(self) -> None:
        cfg = _FakeConfig({
            "component.client.implementation": "lib_bejson_AI_Core_nonexistent.MissingClient",
        })
        router = AICoreRouter(cfg)
        with self.assertRaises(AIException) as ctx:
            router.resolve("client", AIClientInterface)
        self.assertEqual(ctx.exception.code, ERR_AI_NO_HEALTHY_ENGINE)

    def test_router_swap_and_rejects_disallowed_path_with_245(self) -> None:
        cfg = _FakeConfig({
            "component.client.implementation": "lib_bejson_AI_Core_client_geminirest.GeminiRestClient",
        })
        router = AICoreRouter(cfg)
        orig = router.resolve("client", AIClientInterface)

        with self.assertRaises(AIException) as ctx:
            asyncio.run(router.swap("client", AIClientInterface, "os.path.join"))
        self.assertEqual(ctx.exception.code, ERR_AI_ENGINE_SWITCH_FAILED)
        self.assertIs(router.resolve("client", AIClientInterface), orig)

        swapped = asyncio.run(router.swap(
            "client",
            AIClientInterface,
            "lib_bejson_AI_Core_client_geminiinteractions.GeminiInteractionsClient",
        ))
        self.assertEqual(type(swapped).__name__, "GeminiInteractionsClient")


if __name__ == "__main__":
    unittest.main()

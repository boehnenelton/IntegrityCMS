# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Shared Test Environment Isolation Guard (TCQ-01).
Scrubs host INTEGRITY_CMS_ADMIN_TOKEN during Flask test runs
so host/CI credentials never cause spurious 401 failures across unauthenticated test clients.
"""

from __future__ import annotations

import os
import unittest

_ADMIN_TOKEN_ENV_KEYS = ("INTEGRITY_CMS_ADMIN_TOKEN",)


def scrub_admin_token_env(test_case: unittest.TestCase) -> None:
    """Temporarily unset admin token env vars for the duration of test_case."""
    saved = {key: os.environ.get(key) for key in _ADMIN_TOKEN_ENV_KEYS}
    for key in _ADMIN_TOKEN_ENV_KEYS:
        os.environ.pop(key, None)

    def _restore() -> None:
        for key, prev_val in saved.items():
            if prev_val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev_val

    test_case.addCleanup(_restore)

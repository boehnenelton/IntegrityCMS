#!/usr/bin/env python3
"""
IntegrityCMS Unified Admin Launcher (default port 5001).
Refuses non-loopback host binding unless ENV:INTEGRITY_CMS_ADMIN_TOKEN (or legacy ENV:BEJSON_CMS_ADMIN_TOKEN) is configured.
"""

from __future__ import annotations

# RELATIONAL_ID: ecf03397-63e8-4c8e-946c-859e569d13cb
VERSION = 447

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from src.infra.inf_paths import CMSPaths
from src.infra.inf_secrets import SecretVaultResolver
from src.infra.inf_web_shell import _resolve_admin_token

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def main() -> int:
    parser = argparse.ArgumentParser(description="IntegrityCMS Unified Admin Server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5001, help="Bind port (default: 5001)")
    parser.add_argument("--root", default=str(SCRIPT_DIR), help="Project root directory")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    if args.host not in _LOOPBACK_HOSTS:
        resolver = SecretVaultResolver()
        token = _resolve_admin_token(resolver)
        if not token:
            print(
                "Refusing to bind non-loopback host without INTEGRITY_CMS_ADMIN_TOKEN configured.",
                file=sys.stderr,
            )
            return 2

    from src.web.app import create_app

    app = create_app(CMSPaths.from_root(args.root))
    app.run(host=args.host, port=args.port, debug=args.debug)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

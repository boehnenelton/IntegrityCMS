#!/usr/bin/env python3
# Domains: [global, python, data_bejson, branding, libraries_105]
"""
IntegrityCMS Unified Admin Launcher (default port 5001).
Refuses non-loopback host binding unless ENV:INTEGRITY_CMS_ADMIN_TOKEN is configured.
"""

from __future__ import annotations

# RELATIONAL_ID: 5fe2d852-932f-4f87-a525-434efed99ce0
from src.infra.inf_version import get_project_version

VERSION = get_project_version()

import argparse
import logging
import os
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from src.infra.inf_paths import CMSPaths
from src.infra.inf_secrets import SecretVaultResolver
from src.web.web_admin_shell_renderer import resolve_admin_token

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
LOGGER = logging.getLogger("src.cms_run")


def main() -> int:
    """Perform main."""
    parser = argparse.ArgumentParser(description="IntegrityCMS Unified Admin Server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5001, help="Bind port (default: 5001)")
    parser.add_argument("--root", default=str(SCRIPT_DIR), help="Project root directory")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--version", action="version", version=f"IntegrityCMS V{VERSION}")
    args = parser.parse_args()

    from src.infra.inf_logging import configure_logging

    base_paths = CMSPaths.from_root(args.root)
    configure_logging(base_paths, level="DEBUG" if args.debug else None, enable_stream=False)

    if args.host not in _LOOPBACK_HOSTS:
        if args.debug:
            configure_logging(base_paths, level="ERROR", enable_stream=True)
            LOGGER.error("Refusing to run with --debug on a non-loopback host.")
            return 2
        resolver = SecretVaultResolver()
        token = resolve_admin_token(resolver)
        if not token:
            configure_logging(base_paths, level="ERROR", enable_stream=True)
            LOGGER.error("Refusing to bind non-loopback host without INTEGRITY_CMS_ADMIN_TOKEN configured.")
            return 2

    from src.web.app import create_app

    configure_logging(base_paths, level="DEBUG" if args.debug else None, enable_stream=True)
    if args.host.strip().lower() in ("0.0.0.0", "::", "[::]") and not os.environ.get("INTEGRITY_CMS_TRUSTED_HOSTS"):
        notice = (
            "Notice: Binding wildcard host without INTEGRITY_CMS_TRUSTED_HOSTS; "
            "set INTEGRITY_CMS_TRUSTED_HOSTS=<lan-ip-or-host> for remote requests."
        )
        LOGGER.warning(notice)
    app = create_app(base_paths, bind_host=args.host)
    app.run(host=args.host, port=args.port, debug=args.debug)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

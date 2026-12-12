"""
Tier 4 Service: Cloudflare Pages Deployment Service.
Resolves Cloudflare API token via inf_secrets (Lib_PY/AI_Core env_vault) and
invokes wrangler pages deploy under active_operation.lock.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any, Dict

from src.infra.inf_paths import CMSPaths
from src.infra.inf_secrets import SecretVaultResolver
from src.services.svc_lifecycle import acquire_operation_lock


def deploy_to_cloudflare_pages(
    paths: CMSPaths,
    project_name: str,
    token_pointer_ref: str = "ENV:CLOUDFLARE_API_TOKEN",
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Deploy storage/builds/ to Cloudflare Pages using wrangler CLI."""
    if not project_name or not project_name.strip():
        return {"ok": False, "error": "Cloudflare project name is required."}

    if not paths.builds_dir.exists() or not (paths.builds_dir / "index.html").exists():
        return {"ok": False, "error": "No static build found in storage/builds/. Run build first."}

    resolver = SecretVaultResolver()
    token = resolver.resolve_pointer(token_pointer_ref)
    if not token and not dry_run:
        return {"ok": False, "error": f"Could not resolve Cloudflare token from '{token_pointer_ref}'."}

    cmd = ["wrangler", "pages", "deploy", str(paths.builds_dir), "--project-name", project_name.strip()]
    if dry_run:
        return {"ok": True, "dry_run": True, "command": cmd, "token_resolved": bool(token)}

    if shutil.which("wrangler") is None:
        return {"ok": False, "error": "wrangler CLI not found in PATH.", "command": cmd}

    env = dict(os.environ)
    env["CLOUDFLARE_API_TOKEN"] = token or ""

    with acquire_operation_lock(paths, operation_name="cloudflare_deploy"):
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "command": cmd,
        }

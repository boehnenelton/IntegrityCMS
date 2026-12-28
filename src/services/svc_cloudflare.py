# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 4 Service: Cloudflare Pages Deployment Service.
Resolves Cloudflare API token via inf_secrets (Lib_PY/AI_Core env_vault) and
invokes wrangler pages deploy under active_operation.lock.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from typing import Any, Dict

from src.infra.inf_logging import redact_secret
from src.infra.inf_paths import CMSPaths

LOGGER = logging.getLogger(__name__)
_CF_PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_WRANGLER_ENV_ALLOWLIST = frozenset(
    {
        "PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TERM", "TMPDIR", "TEMP", "TMP", "SHELL", "PREFIX",
        "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE",
        "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy",
        "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "APPDATA", "LOCALAPPDATA", "SYSTEMROOT",
        "CLOUDFLARE_ACCOUNT_ID",
    }
)


def _build_wrangler_env(token: str) -> Dict[str, str]:
    """Least-privilege subprocess environment: wrangler is third-party Node tooling and must never inherit
    the CMS admin token, GitHub token, AI vault keys, or any other unrelated secret from our process."""
    env = {
        key: value for key,
        value in os.environ.items() if key in _WRANGLER_ENV_ALLOWLIST or key.startswith("WRANGLER_")
    }
    env["CLOUDFLARE_API_TOKEN"] = token or ""
    return env
from src.infra.inf_secrets import SecretVaultResolver
from src.services.svc_lifecycle import acquire_operation_lock


def deploy_to_cloudflare_pages(
    paths: CMSPaths,
    project_name: str,
    token_pointer_ref: str = "ENV:CLOUDFLARE_API_TOKEN",
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Deploy storage/builds/ to Cloudflare Pages using wrangler CLI."""
    clean_project = (project_name or "").strip()
    if not clean_project:
        return {"ok": False, "error": "Cloudflare project name is required."}
    if not _CF_PROJECT_RE.match(clean_project):
        return {"ok": False, "error": f"Invalid Cloudflare project name: {clean_project!r}"}

    if not paths.builds_dir.exists() or not (paths.builds_dir / "index.html").exists():
        return {"ok": False, "error": "No static build found in storage/builds/. Run build first."}

    resolver = SecretVaultResolver()
    token = resolver.resolve_pointer(token_pointer_ref)
    if not token and not dry_run:
        return {"ok": False, "error": f"Could not resolve Cloudflare token from '{token_pointer_ref}'."}

    cmd = ["wrangler", "pages", "deploy", str(paths.builds_dir), "--project-name", clean_project]
    if dry_run:
        return {"ok": True, "dry_run": True, "command": cmd, "token_resolved": bool(token)}

    if shutil.which("wrangler") is None:
        return {"ok": False, "error": "wrangler CLI not found in PATH.", "command": cmd}

    env = _build_wrangler_env(token or "")

    with acquire_operation_lock(paths, operation_name="cloudflare_deploy"):
        try:
            proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False, timeout=600)
        except subprocess.TimeoutExpired:
            LOGGER.warning("Cloudflare Pages deploy timed out after 600s project=%s", project_name.strip())
            return {"ok": False, "error": "Cloudflare Pages deploy timed out after 600s.", "command": cmd}
        except OSError as exc:
            LOGGER.warning(
                "Cloudflare Pages deploy failed to launch wrangler project=%s: %s",
                project_name.strip(),
                exc
            )
            return {"ok": False, "error": "Failed to execute wrangler CLI.", "command": cmd}
        safe_stdout = redact_secret(proc.stdout, token)
        safe_stderr = redact_secret(proc.stderr, token)
        if proc.returncode != 0:
            LOGGER.warning(
                "Cloudflare Pages deploy failed project=%s rc=%s stderr=%s",
                project_name.strip(),
                proc.returncode,
                safe_stderr[:300],
            )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": safe_stdout,
            "stderr": safe_stderr,
            "command": cmd,
        }
